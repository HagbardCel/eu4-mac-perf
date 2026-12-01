"""Translate one bounded legacy GLSL program into Metal Shading Language.

The supported subset is deliberately small: a GLSL 1.20 vertex/fragment pair
whose stage interfaces are scalar or vec2/vec3/vec4 attributes and varyings,
one `gl_FragColor` result, and at most one `sampler2D` on its captured unit.
No preprocessor transformation is performed. Anything else is refused with the
construct named, because a translator that silently substitutes a different
program is not a translator.

The original source bytes keep their identity and are hashed exactly as
supplied. Normalization rewrites only the constructs listed in
`docs/workload.md`; the effective compiler input is retained and hashed
separately. Compilation uses glslang and SPIRV-Cross.

The output is a self-contained artifact directory: the effective GLSL, SPIR-V
and MSL for each stage, plus `program.json`, which records the executable
description and the identities of every input and output. It never copies or
amends the workload.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

from tools.evidence import (EvidenceError, admit_output, sha256_bytes,
                            sha256_file, workload_resource)

# Metal's vertex attribute, buffer and varying index domain is 0..30; its
# direct sampler argument table is 0..15.
MAX_LOCATION = 30
MAX_SAMPLER_UNIT = 15
TIMEOUT_SECONDS = 60.0
_TYPES = ("float", "vec2", "vec3", "vec4")
_TYPE_COMPONENTS = {"float": 1, "vec2": 2, "vec3": 3, "vec4": 4}
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
_DECLARATION = re.compile(
    r"^\s*(attribute|varying)\s+(" + "|".join(_TYPES) + r")\s+"
    r"([A-Za-z_]\w*)\s*;\s*$")
_SAMPLER = re.compile(r"^\s*uniform\s+sampler2D\s+([A-Za-z_]\w*)\s*;\s*$")
_VERSION = re.compile(r"^\s*#\s*version\s+120\s*$")
_INTERFACE = re.compile(
    r"^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*|"
    r"in|out|attribute|varying)\b")
_UNSUPPORTED_OUTPUT = re.compile(r"\bgl_FragData\b|\bgl_FragDepth\b")
_UNSUPPORTED_SAMPLING = re.compile(
    r"\b(?:texture2D(?:Lod|Proj|ProjLod|Grad)|shadow2D\w*|textureCube\w*|"
    r"texture3D\w*|texelFetch\w*)\b")
_FRAGMENT_COLOR = re.compile(r"\bgl_FragColor\b")
_TEXTURE2D = re.compile(r"\btexture2D\s*\(")
_DERIVATIVE = re.compile(r"\b(?:dFdx|dFdy|fwidth)(?:Fine|Coarse)?\s*\(")
_COMMENTS = re.compile(r"//[^\n]*|/\*.*?\*/", re.DOTALL)
_BUILTIN = re.compile(r"\bgl_[A-Za-z_]\w*")
_ALLOWED_BUILTINS = {"gl_Position", "gl_FragColor"}


class TranslationError(RuntimeError):
    """The program is outside the supported subset or a tool failed."""


def _decode(source: bytes, stage: str) -> str:
    try:
        return source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise TranslationError(
            f"the {stage} shader is not valid UTF-8") from error


def _without_comments(source: str) -> str:
    """Replace comments with whitespace while retaining line count.

    A block comment becomes a space, never nothing: `a+/**/+b` must stay two
    `+` tokens. Line comments are removed and their newline is retained.
    """
    if source.count("/*") != source.count("*/"):
        raise TranslationError("the shader contains an unterminated comment")
    def replacement(match):
        text = match.group()
        if text.startswith("/*"):
            return " " + "\n" * text.count("\n")
        return ""
    return _COMMENTS.sub(replacement, source)


def _scan(code: str, stage: str) -> tuple[list[tuple[str, str]],
                                          list[tuple[str, str]],
                                          list[str], dict[int, tuple]]:
    """Parse one stage's declarations and refuse unestablished constructs."""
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
    derivative = _DERIVATIVE.search(code)
    if derivative:
        raise TranslationError(
            f"the {stage} stage uses {derivative.group(0).split('(')[0]}, whose "
            "orientation semantics are not established")
    builtins = set(_BUILTIN.findall(code)) - _ALLOWED_BUILTINS
    if builtins:
        raise TranslationError(
            f"the {stage} stage uses {sorted(builtins)[0]}, whose translation "
            "semantics are not established")
    attributes: list[tuple[str, str]] = []
    varyings: list[tuple[str, str]] = []
    samplers: list[str] = []
    records: dict[int, tuple] = {}
    seen: set[str] = set()
    for number, line in enumerate(lines):
        sampler = _SAMPLER.match(line)
        declaration = _DECLARATION.match(line)
        if sampler:
            if stage != "fragment":
                raise TranslationError(
                    "the vertex stage declares a sampled texture")
            kind, type_name, name = "sampler", "", sampler.group(1)
        elif declaration:
            kind, type_name, name = declaration.groups()
            if kind == "attribute" and stage != "vertex":
                raise TranslationError(
                    "the fragment stage declares a vertex attribute")
        else:
            kind = None
        if kind is not None:
            if name in seen:
                raise TranslationError(
                    f"the {stage} stage declares {name} more than once")
            seen.add(name)
            records[number] = (kind, type_name, name)
            if kind == "attribute":
                attributes.append((type_name, name))
            elif kind == "varying":
                varyings.append((type_name, name))
            else:
                samplers.append(name)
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
        if _INTERFACE.match(stripped):
            raise TranslationError(
                f"`{stripped.split()[0]}` declarations are outside the "
                "supported subset")
    return attributes, varyings, samplers, records


def _link_names(declared: list[str], observed: dict[str, int], what: str,
                limit: int = MAX_LOCATION) -> dict[str, int]:
    """Require exactly the observed name-to-index mapping."""
    missing = sorted(set(declared) - set(observed))
    extra = sorted(set(observed) - set(declared))
    if missing or extra:
        raise TranslationError(
            f"the captured {what} do not match the shader"
            + (f"; missing {missing}" if missing else "")
            + (f"; unexpected {extra}" if extra else ""))
    for name, index in observed.items():
        if (not isinstance(index, int) or isinstance(index, bool) or
                not 0 <= index <= limit):
            raise TranslationError(
                f"{what[:-1]} {name} has an index outside 0..{limit}")
    if len(set(observed.values())) != len(observed):
        raise TranslationError(f"two {what} share one index")
    return dict(observed)


def _link_varyings(vertex: list[tuple[str, str]],
                   fragment: list[tuple[str, str]]) -> dict[str, int]:
    outputs = dict((name, type_name) for type_name, name in vertex)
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
        raise TranslationError(
            f"more than {MAX_LOCATION + 1} varyings are declared")
    return {name: index for index, name in enumerate(names)}


def _output_name(code: str) -> str:
    """Choose an injected fragment-output name that does not collide."""
    identifiers = set(_IDENTIFIER.findall(code))
    name = "eu4_fragColor"
    while name in identifiers:
        name += "_"
    return name


def _rewrite(code: str, stage: str, records: dict[int, tuple],
             attributes: dict[str, int], varyings: dict[str, int],
             samplers: dict[str, int], fragment_output: str) -> str:
    output = ["#version 450"]
    if stage == "fragment":
        output.append(f"layout(location = 0) out vec4 {fragment_output};")
    for number, line in enumerate(code.splitlines()):
        record = records.get(number)
        if record is not None:
            kind, type_name, name = record
            if kind == "sampler":
                output.append(
                    f"layout(binding = {samplers[name]}) uniform sampler2D "
                    f"{name};")
            elif kind == "attribute":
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
        text = _FRAGMENT_COLOR.sub(fragment_output, text)
        text = _TEXTURE2D.sub("texture(", text)
    return text


def _tool_identity(path: Path) -> dict[str, str]:
    identity = {"path": str(path), "sha256": sha256_file(path), "version": ""}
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


def _samplers(declared: list[str], units: dict[str, int]) -> dict[str, int]:
    if len(declared) > 1:
        raise TranslationError(
            "more than one sampled texture is outside the translated subset")
    return _link_names(declared, units, "sampler bindings", MAX_SAMPLER_UNIT)


def translate_program(vertex: bytes, fragment: bytes,
                      attribute_locations: dict[str, int],
                      sampler_units: dict[str, int] | None,
                      output: Path) -> dict:
    """Translate one original program and retain the artifact and its report."""
    output = admit_output(output)
    vertex_code = _without_comments(_decode(vertex, "vertex"))
    fragment_code = _without_comments(_decode(fragment, "fragment"))
    vertex_attributes, vertex_varyings, _, vertex_records = _scan(
        vertex_code, "vertex")
    _, fragment_varyings, fragment_samplers, fragment_records = _scan(
        fragment_code, "fragment")
    if _FRAGMENT_COLOR.search(fragment_code) is None:
        raise TranslationError("the fragment stage does not write gl_FragColor")
    attributes = _link_names([name for _type, name in vertex_attributes],
                             attribute_locations, "attribute locations")
    components = dict((name, _TYPE_COMPONENTS[type_name])
                      for type_name, name in vertex_attributes)
    varyings = _link_varyings(vertex_varyings, fragment_varyings)
    samplers = _samplers(fragment_samplers, sampler_units or {})
    fragment_output = _output_name(fragment_code)
    # Compiler resolution follows source admission: an invalid program is
    # refused without depending on an installed toolchain.
    tools = _resolve_tools()

    output.mkdir(parents=True, exist_ok=True)
    # Validate the original program as GLSL 1.20 before rewriting it. A source
    # that only becomes valid after normalization is not the original program.
    original_paths = {
        "vertex": output / "original.vert",
        "fragment": output / "original.frag",
    }
    original_paths["vertex"].write_bytes(vertex)
    original_paths["fragment"].write_bytes(fragment)
    original_commands = []
    for stage, path in original_paths.items():
        arguments = [tools["glslangValidator"]["path"], "-S",
                     "vert" if stage == "vertex" else "frag", str(path)]
        _run(arguments, f"glslangValidator (original {stage})")
        original_commands.append(
            {"stage": stage, "tool": "glslangValidator", "arguments": arguments})

    effective = {
        "vertex": _rewrite(vertex_code, "vertex", vertex_records, attributes,
                           varyings, samplers, fragment_output),
        "fragment": _rewrite(fragment_code, "fragment", fragment_records, {},
                             varyings, samplers, fragment_output),
    }
    report = {
        "format_version": 1,
        "attributes": {
            name: {"location": location, "components": components[name]}
            for name, location in sorted(attributes.items())},
        "varyings": dict(sorted(varyings.items())),
        "samplers": [{"name": name, "unit": unit, "index": unit}
                     for name, unit in sorted(samplers.items())],
        "constants": None,
        "fragment_output": {"name": fragment_output, "location": 0},
        "stages": {},
        "tools": tools,
        "commands": original_commands,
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
        # the qualified manually reconstructed Sprite program.
        if stage == "vertex":
            cross.append("--fixup-clipspace")
        # Preserve captured sampler units as Metal indices instead of
        # compressing them into declaration order.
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


def _observed(records: list[dict], value: str) -> dict[str, int]:
    observed = {}
    for record in records:
        name = record["name"]
        if not name or name in observed:
            raise TranslationError("an observed binding name is empty or duplicated")
        observed[name] = record[value]
    return observed


def _prepare(arguments: argparse.Namespace) -> dict:
    destination = Path(arguments.out).expanduser().resolve()
    source = arguments.input.expanduser().resolve()
    if source == destination:
        raise TranslationError("the output directory must differ from the input")
    document = json.loads((source / "workload.json").read_text())
    program = document["program"]
    vertex = workload_resource(document, source, program["vertex"]["source"])
    fragment = workload_resource(document, source, program["fragment"]["source"])
    return translate_program(
        vertex, fragment, _observed(document["attributes"], "location"),
        _observed(document["samplers"], "unit"), destination)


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
