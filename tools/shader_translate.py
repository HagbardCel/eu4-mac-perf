"""Translate one bounded legacy GLSL program into Metal Shading Language.

The supported subset is deliberately small: a GLSL 1.20 vertex/fragment pair
whose stage interfaces are scalar or vec2/vec3/vec4 attributes and varyings,
one `gl_FragColor` result, optional one `sampler2D` on a captured unit, and no
preprocessor transformation. Anything else is refused with the construct
named, because a translator that silently substitutes a different program is
not a translator.

The original source bytes keep their identity and are hashed exactly as
supplied. Normalization rewrites only the constructs listed in
`docs/workload.md`; the effective compiler input is itself retained and hashed
separately. Compilation uses glslang and SPIRV-Cross, and translation never
falls back to a different source variant.

The output is a self-contained artifact directory: the effective GLSL, SPIR-V
and MSL for each stage, plus `program.json`, which records the executable
description (sources, entry points, attribute locations, sampler bindings) and
the identities of every input and output. It deliberately does not copy or
amend the workload: captured original state and a candidate executable
implementation stay distinct.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

from tools.evidence import EvidenceError, admit_output, sha256_bytes, sha256_file

# Metal's vertex attribute and user-varying index domain is 0..30.
MAX_LOCATION = 30
MAX_SAMPLERS = 1
TIMEOUT_SECONDS = 60.0
_TYPES = ("float", "vec2", "vec3", "vec4")
_DECLARATION = re.compile(
    r"^\s*(attribute|varying)\s+(" + "|".join(_TYPES) + r")\s+([A-Za-z_]\w*)\s*;\s*$")
_SAMPLER = re.compile(r"^\s*uniform\s+sampler2D\s+([A-Za-z_]\w*)\s*;\s*$")
_VERSION = re.compile(r"^\s*#\s*version\s+120\s*$")
_KEYWORD_DECLARATION = re.compile(
    r"^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*)\b")
_UNSUPPORTED_OUTPUT = re.compile(r"\bgl_FragData\b|\bgl_FragDepth\b")
_UNSUPPORTED_SAMPLING = re.compile(
    r"\b(?:texture2D(?:Lod|Proj|ProjLod|Grad)|shadow2D\w*|textureCube\w*|"
    r"texture3D\w*|texelFetch\w*)\b")
_FRAGMENT_COLOR = re.compile(r"\bgl_FragColor\b")
_TEXTURE2D = re.compile(r"\btexture2D\s*\(")
_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)


class TranslationError(RuntimeError):
    """The program is outside the supported subset or a tool failed."""


def _decode(source: bytes, stage: str) -> str:
    try:
        return source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise TranslationError(f"the {stage} shader is not valid UTF-8") from error


def _without_comments(source: str) -> str:
    """Remove comments, preserving the line count for readable diagnostics."""
    if source.count("/*") != source.count("*/"):
        raise TranslationError("the shader contains an unterminated comment")
    return _COMMENTS.sub(
        lambda match: "\n" * match.group().count("\n"), source)


def _scan(code: str, stage: str) -> tuple[
        list[tuple[str, str]], list[tuple[str, str]], list[str]]:
    """Parse the stage's attribute, varying and sampler declarations."""
    lines = code.splitlines()
    first = next((line.strip() for line in lines if line.strip()), "")
    if not _VERSION.match(first):
        raise TranslationError(
            "only an exact `#version 120` line is supported for translation")
    if _UNSUPPORTED_OUTPUT.search(code):
        raise TranslationError(
            f"the {stage} stage writes gl_FragData or gl_FragDepth, which the "
            "supported subset does not translate")
    if _UNSUPPORTED_SAMPLING.search(code):
        raise TranslationError(
            f"the {stage} stage uses a sampling operation outside the "
            "supported subset")
    attributes: list[tuple[str, str]] = []
    varyings: list[tuple[str, str]] = []
    samplers: list[str] = []
    seen: set[str] = set()
    for line in lines:
        match = _SAMPLER.match(line)
        if match:
            if stage != "fragment":
                raise TranslationError(
                    "the vertex stage declares a sampled texture")
            name = match.group(1)
            if name in seen:
                raise TranslationError(
                    f"the {stage} stage declares {name} more than once")
            seen.add(name)
            samplers.append(name)
            continue
        match = _DECLARATION.match(line)
        if match:
            kind, type_name, name = match.groups()
            if name in seen:
                raise TranslationError(
                    f"the {stage} stage declares {name} more than once")
            seen.add(name)
            if kind == "attribute":
                if stage != "vertex":
                    raise TranslationError(
                        "the fragment stage declares a vertex attribute")
                attributes.append((type_name, name))
            else:
                varyings.append((type_name, name))
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if _VERSION.match(stripped):
                continue
            raise TranslationError(
                "preprocessor directive "
                f"`{stripped.split()[0]}` is outside the supported subset")
        if _KEYWORD_DECLARATION.match(stripped):
            raise TranslationError(
                f"`{stripped.split()[0]}` declarations are outside the supported subset")
        if re.match(r"(attribute|varying)\b", stripped):
            raise TranslationError(
                f"unsupported {stage} declaration form: {stripped}")
    return attributes, varyings, samplers


def _link_attributes(attributes: list[tuple[str, str]],
                     locations: dict[str, int]) -> dict[str, int]:
    declared = [name for _type, name in attributes]
    missing = sorted(set(declared) - set(locations))
    extra = sorted(set(locations) - set(declared))
    if missing or extra:
        raise TranslationError(
            "the captured attribute locations do not match the vertex shader"
            + (f"; missing {missing}" if missing else "")
            + (f"; unexpected {extra}" if extra else ""))
    if any(not isinstance(location, int) or isinstance(location, bool)
           or not 0 <= location <= MAX_LOCATION for location in locations.values()):
        raise TranslationError(
            f"an attribute location is outside 0..{MAX_LOCATION}")
    if len(set(locations.values())) != len(locations):
        raise TranslationError("two attributes share one location")
    return dict(locations)


def _link_varyings(vertex: list[tuple[str, str]],
                   fragment: list[tuple[str, str]]) -> dict[str, int]:
    outputs = {}
    for type_name, name in vertex:
        if name in outputs and outputs[name] != type_name:
            raise TranslationError(
                f"the vertex stage declares varying {name} with two types")
        outputs[name] = type_name
    for type_name, name in fragment:
        if name not in outputs:
            raise TranslationError(
                f"the fragment stage reads varying {name}, which the vertex "
                "stage does not write")
        if outputs[name] != type_name:
            raise TranslationError(
                f"varying {name} is {outputs[name]} in the vertex stage and "
                f"{type_name} in the fragment stage")
    names = sorted(outputs)
    if len(names) > MAX_LOCATION + 1:
        raise TranslationError(f"more than {MAX_LOCATION + 1} varyings are declared")
    return {name: location for location, name in enumerate(names)}


def _link_samplers(declared: list[str], units: dict[str, int]) -> dict[str, int]:
    """Bind each declared sampler to its captured texture unit.

    Units are preserved exactly: a non-contiguous captured unit must not be
    compressed into declaration order, which would bind a different texture.
    """
    if len(declared) > MAX_SAMPLERS:
        raise TranslationError(
            f"more than {MAX_SAMPLERS} sampled texture is outside the translated subset")
    missing = sorted(set(declared) - set(units))
    extra = sorted(set(units) - set(declared))
    if missing or extra:
        raise TranslationError(
            "the captured sampler bindings do not match the fragment shader"
            + (f"; missing {missing}" if missing else "")
            + (f"; unexpected {extra}" if extra else ""))
    bindings = {}
    for name in declared:
        unit = units[name]
        if not isinstance(unit, int) or isinstance(unit, bool) or \
                not 0 <= unit <= MAX_LOCATION:
            raise TranslationError(
                f"sampler {name} has a texture unit outside 0..{MAX_LOCATION}")
        bindings[name] = unit
    if len(set(bindings.values())) != len(bindings):
        raise TranslationError("two samplers share one texture unit")
    return bindings


def _rewrite(code: str, stage: str, attributes: dict[str, int],
             varyings: dict[str, int], samplers: dict[str, int]) -> str:
    lines = code.splitlines()
    output = ["#version 450"]
    if stage == "fragment":
        output.append("layout(location = 0) out vec4 fragColor;")
    for line in lines:
        match = _SAMPLER.match(line)
        if match:
            name = match.group(1)
            output.append(
                f"layout(binding = {samplers[name]}) uniform sampler2D {name};")
            continue
        match = _DECLARATION.match(line)
        if match:
            kind, type_name, name = match.groups()
            if kind == "attribute":
                output.append(
                    f"layout(location = {attributes[name]}) in {type_name} {name};")
            else:
                qualifier = "out" if stage == "vertex" else "in"
                output.append(
                    f"layout(location = {varyings[name]}) {qualifier} "
                    f"{type_name} {name};")
            continue
        if _VERSION.match(line.strip()):
            continue
        output.append(line)
    text = "\n".join(output) + "\n"
    if stage == "fragment":
        text = _FRAGMENT_COLOR.sub("fragColor", text)
        text = _TEXTURE2D.sub("texture(", text)
    return text


def _tool_identity(path: Path) -> dict[str, str]:
    identity = {"path": str(path), "sha256": sha256_file(path),
                "version": ""}
    try:
        completed = subprocess.run([str(path), "--version"], capture_output=True,
                                   text=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return identity
    lines = (completed.stdout or completed.stderr).strip().splitlines()
    if lines:
        identity["version"] = lines[0].strip()
    return identity


def _resolve_tools() -> dict[str, dict[str, str]]:
    resolved = {}
    for name in ("glslangValidator", "spirv-cross"):
        path = shutil.which(name)
        if path is None:
            raise TranslationError(
                f"{name} is required for shader translation but was not found "
                "on PATH")
        resolved[name] = _tool_identity(Path(path))
    return resolved


def _run(arguments: list[str], label: str) -> None:
    try:
        completed = subprocess.run(
            [str(argument) for argument in arguments],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as expired:
        raise TranslationError(
            f"{label} exceeded {TIMEOUT_SECONDS:g} seconds") from expired
    if completed.returncode != 0:
        diagnostics = (completed.stderr or completed.stdout).strip()
        raise TranslationError(f"{label} failed: {diagnostics[-2000:]}")


def translate_program(vertex: bytes, fragment: bytes,
                      attribute_locations: dict[str, int],
                      sampler_units: dict[str, int] | None,
                      output: Path) -> dict:
    """Translate one original program and retain the artifact and its report."""
    output = admit_output(output)
    sampler_units = sampler_units or {}
    tools = _resolve_tools()
    vertex_text = _decode(vertex, "vertex")
    fragment_text = _decode(fragment, "fragment")
    vertex_code = _without_comments(vertex_text)
    fragment_code = _without_comments(fragment_text)
    vertex_attributes, vertex_varyings, _vertex_samplers = _scan(vertex_code,
                                                                 "vertex")
    _fragment_attributes, fragment_varyings, fragment_samplers = _scan(
        fragment_code, "fragment")
    if _FRAGMENT_COLOR.search(fragment_code) is None:
        raise TranslationError(
            "the fragment stage does not write gl_FragColor")
    attributes = _link_attributes(vertex_attributes, attribute_locations)
    varyings = _link_varyings(vertex_varyings, fragment_varyings)
    samplers = _link_samplers(fragment_samplers, sampler_units)
    effective = {
        "vertex": _rewrite(vertex_code, "vertex", attributes, varyings, samplers),
        "fragment": _rewrite(fragment_code, "fragment", {}, varyings, samplers),
    }
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "attributes": dict(sorted(attributes.items())),
        "attribute_locations": sorted(attributes.values()),
        "varyings": dict(sorted(varyings.items())),
        "samplers": [{"name": name, "unit": unit, "index": unit}
                     for name, unit in sorted(samplers.items())],
        "constants": None,
        "fragment_output": {"name": "fragColor", "location": 0},
        "stages": {},
        "tools": tools,
        "commands": [],
    }
    for stage, entry_point in (("vertex", "vertex_main"),
                               ("fragment", "fragment_main")):
        source_path = output / f"{stage}.glsl"
        source_path.write_bytes(effective[stage].encode("utf-8"))
        spirv_path = output / f"{stage}.spv"
        metal_path = output / f"{stage}.metal"
        spirv_stage = "vert" if stage == "vertex" else "frag"
        glslang = [
            tools["glslangValidator"]["path"], "-V", "-S", spirv_stage,
            str(source_path), "-o", str(spirv_path)]
        cross = [
            tools["spirv-cross"]["path"], str(spirv_path), "--msl",
            "--msl-version", "20100"]
        # OpenGL clip space is [-w, w] in depth and Metal's is [0, w]. The
        # transformation belongs to the translated implementation once, not to
        # the already qualified manually reconstructed Sprite program.
        if stage == "vertex":
            cross.append("--fixup-clipspace")
        # Preserve captured sampler units as Metal texture and sampler indices
        # instead of compressing them into declaration order.
        if samplers:
            cross.append("--msl-decoration-binding")
        cross += ["--rename-entry-point", "main", entry_point, spirv_stage,
                  "--output", str(metal_path)]
        _run(glslang, f"glslangValidator ({stage})")
        _run(cross, f"spirv-cross ({stage})")
        report["stages"][stage] = {
            "stage": stage,
            "source": f"{stage}.metal",
            "entry_point": entry_point,
            "original_sha256": sha256_bytes(
                vertex if stage == "vertex" else fragment),
            "effective_sha256": sha256_bytes(effective[stage].encode("utf-8")),
            "glsl_sha256": sha256_file(source_path),
            "spirv_sha256": sha256_file(spirv_path),
            "msl_sha256": sha256_file(metal_path),
        }
        report["commands"].extend([
            {"stage": stage, "tool": "glslangValidator", "arguments": glslang},
            {"stage": stage, "tool": "spirv-cross", "arguments": cross},
        ])
    (output / "program.json").write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n")
    return report


def _resource(directory: Path, document: dict, identity: str) -> bytes:
    for record in document["resources"]:
        if record["id"] != identity:
            continue
        relative = Path(record["blob"])
        if relative.is_absolute() or ".." in relative.parts:
            raise TranslationError(f"resource {identity} has an unconfined path")
        data = (directory / relative).read_bytes()
        if (len(data) != record["bytes"] or
                sha256_bytes(data) != record["sha256"]):
            raise TranslationError(
                f"resource {identity} does not match its declared identity")
        return data
    raise TranslationError(f"the workload has no resource {identity}")


def _attribute_locations(document: dict) -> dict[str, int]:
    locations = {}
    for attribute in document["attributes"]:
        name = attribute["name"]
        if not name:
            raise TranslationError("an attribute has no name to translate")
        locations[name] = attribute["location"]
    return locations


def _sampler_units(document: dict) -> dict[str, int]:
    return {sampler["name"]: sampler["unit"] for sampler in document["samplers"]}


def _prepare(arguments: argparse.Namespace) -> dict:
    destination = admit_output(arguments.out)
    source = arguments.input.expanduser().resolve()
    if source == destination:
        raise TranslationError("the output directory must differ from the input")
    document = json.loads((source / "workload.json").read_text())
    program = document["program"]
    vertex = _resource(source, document, program["vertex"]["source"])
    fragment = _resource(source, document, program["fragment"]["source"])
    return translate_program(vertex, fragment, _attribute_locations(document),
                             _sampler_units(document), destination)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Translate one serialized workload's original GLSL program "
                    "to Metal Shading Language and write a derived program "
                    "artifact.")
    parser.add_argument("--input", required=True, type=Path,
                        help="workload input directory")
    parser.add_argument("--out", required=True, type=Path,
                        help="fresh output directory for the artifact")
    arguments = parser.parse_args(argv)
    try:
        report = _prepare(arguments)
    except (TranslationError, EvidenceError, OSError, KeyError, TypeError,
            ValueError) as refused:
        print(f"translation refused: {refused}")
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
