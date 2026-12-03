"""Translate one bounded legacy GLSL program into Metal Shading Language.

The supported subset is deliberately small: a GLSL 1.20 vertex/fragment pair
whose stage interfaces are scalar or vec2/vec3/vec4 attributes and varyings,
ordinary floating-point scalar/vector uniforms, one `gl_FragColor` result, and
one or more `sampler2D` bindings on their captured units. No preprocessor
transformation is performed. Anything else is refused with the construct named,
because a translator that silently substitutes a different program is not a
translator.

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
# One deterministic derived memory layout: every ordinary uniform occupies one
# 16-byte slot, independent of its original width, and the translated program's
# uniform block is bound at one fixed Metal buffer index.
UNIFORM_BINDING = 30
UNIFORM_SLOT = 16
TIMEOUT_SECONDS = 60.0
_TYPES = ("float", "vec2", "vec3", "vec4")
_TYPE_COMPONENTS = dict(zip(_TYPES, range(1, len(_TYPES) + 1)))
_TYPE_NAMES = {components: name for name, components in _TYPE_COMPONENTS.items()}
EU4_STAGE_VERTEX = 1
EU4_STAGE_FRAGMENT = 2
_IDENTIFIER = re.compile(r"[A-Za-z_]\w*")
_DECLARATION = re.compile(
    r"^\s*(attribute|varying)\s+(" + "|".join(_TYPES) + r")\s+"
    r"([A-Za-z_]\w*)\s*;\s*$")
_SAMPLER = re.compile(r"^\s*uniform\s+sampler2D\s+([A-Za-z_]\w*)\s*;\s*$")
_UNIFORM = re.compile(
    r"^\s*uniform\s+(" + "|".join(_TYPES) + r")\s+([A-Za-z_]\w*)\s*;\s*$")
_VERSION = re.compile(r"^\s*#\s*version\s+120\s*$")
_INTERFACE = re.compile(
    r"^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*|"
    r"in|out|attribute|varying)\b")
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
    def replacement(match):
        text = match.group()
        if text.startswith("/*"):
            return " " + "\n" * text.count("\n")
        return ""
    return _COMMENTS.sub(replacement, source)


def _scan(code: str, stage: str) -> dict[int, tuple]:
    """Parse one stage's declarations once and refuse unestablished constructs."""
    lines = code.splitlines()
    first = next((line.strip() for line in lines if line.strip()), "")
    if not _VERSION.match(first):
        raise TranslationError(
            "only an exact `#version 120` line is supported for translation")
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
    records: dict[int, tuple] = {}
    seen: set[str] = set()
    for number, line in enumerate(lines):
        sampler = _SAMPLER.match(line)
        uniform = _UNIFORM.match(line)
        declaration = _DECLARATION.match(line)
        if sampler:
            if stage != "fragment":
                raise TranslationError(
                    "the vertex stage declares a sampled texture")
            kind, type_name, name = "sampler", "", sampler.group(1)
        elif uniform:
            kind, type_name, name = "uniform", uniform.group(1), uniform.group(2)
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
    return records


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


def _referenced_identifiers(code: str, records: dict[int, tuple]) -> set[str]:
    """Identifiers outside declarations, conservatively required."""
    body = "\n".join(line for number, line in enumerate(code.splitlines())
                      if number not in records)
    return set(_IDENTIFIER.findall(body))


def _unique_identifier(code: str, stem: str) -> str:
    """Choose a generated identifier that does not collide with the source."""
    identifiers = set(_IDENTIFIER.findall(code))
    name = stem
    while name in identifiers:
        name += "_"
    return name


def _link_uniforms(vertex: list[tuple[str, str]], vertex_referenced: set[str],
                   fragment: list[tuple[str, str]],
                   fragment_referenced: set[str],
                   observed: dict[str, int]) -> dict[str, dict]:
    """Merge both stages' ordinary uniforms and fix one derived layout.

    A uniform declared in both stages must have one identical original type.
    A stage requires a member only when it declares and references it; an
    unreferenced declaration receives no stage bit and is not emitted. Layout
    is deterministic: ordered by name, one 16-byte slot each. The translator
    reads captured interface metadata only, never captured values.
    """
    declared: dict[str, str] = {}
    required: dict[str, int] = {}
    for mask, records, referenced in (
            (EU4_STAGE_VERTEX, vertex, vertex_referenced),
            (EU4_STAGE_FRAGMENT, fragment, fragment_referenced)):
        for type_name, name in records:
            previous = declared.get(name)
            if previous is not None and previous != type_name:
                raise TranslationError(
                    f"uniform {name} is {previous} in the vertex stage and "
                    f"{type_name} in the fragment stage")
            declared[name] = type_name
            if name in referenced:
                required[name] = required.get(name, 0) | mask
    missing = sorted(set(declared) - set(observed))
    extra = sorted(set(observed) - set(declared))
    if missing or extra:
        raise TranslationError(
            "the captured uniforms do not match the shader"
            + (f"; missing {missing}" if missing else "")
            + (f"; unexpected {extra}" if extra else ""))
    layout = {}
    for index, name in enumerate(sorted(declared)):
        type_name = declared[name]
        stages = required.get(name, 0)
        if stages == 0:
            raise TranslationError(
                f"uniform {name} is not referenced by any translated stage")
        components = _TYPE_COMPONENTS[type_name]
        if type(observed[name]) is not int or observed[name] != components:
            raise TranslationError(
                f"uniform {name} is {type_name} in the shader but the captured "
                f"uniform has {observed[name]} components")
        layout[name] = {"components": components, "stages": stages,
                        "offset": index * UNIFORM_SLOT}
    return layout


def _uniform_block(stage_members: list[str], uniforms: dict[str, dict],
                   block_name: str) -> list[str]:
    members = sorted(stage_members, key=lambda name: uniforms[name]["offset"])
    lines = [f"layout(std140, binding = {UNIFORM_BINDING}) uniform {block_name} {{"]
    for name in members:
        member = uniforms[name]
        lines.append(f"    layout(offset = {member['offset']}) "
                     f"{_TYPE_NAMES[member['components']]} {name};")
    lines.append("};")
    return lines


def _rewrite(code: str, stage: str, records: dict[int, tuple],
             attributes: dict[str, int], varyings: dict[str, int],
             samplers: dict[str, int], uniforms: dict[str, dict],
             uniform_block: str | None,
             fragment_output: str) -> str:
    output = ["#version 450"]
    stage_mask = EU4_STAGE_FRAGMENT if stage == "fragment" else EU4_STAGE_VERTEX
    if stage == "fragment":
        output.append(f"layout(location = 0) out vec4 {fragment_output};")
    members = []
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
            elif kind == "uniform":
                if uniforms[name]["stages"] & stage_mask:
                    members.append(name)
            else:
                qualifier = "out" if stage == "vertex" else "in"
                output.append(
                    f"layout(location = {varyings[name]}) {qualifier} "
                    f"{type_name} {name};")
            continue
        if _VERSION.match(line.strip()):
            continue
        output.append(line)
    if members:
        output[1:1] = _uniform_block(members, uniforms, uniform_block)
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


def _resolve_tools(glslang: str | None = None,
                   spirv_cross: str | None = None) -> dict[str, dict[str, str]]:
    resolved = {}
    explicit = {"glslangValidator": glslang, "spirv-cross": spirv_cross}
    for name in ("glslangValidator", "spirv-cross"):
        path = explicit[name] or shutil.which(name)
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
                      output: Path, compilers: dict[str, str] | None = None,
                      uniforms: dict[str, int] | None = None) -> dict:
    """Translate one original program and retain the artifact and its report.

    `uniforms` is the captured ordinary-uniform interface metadata: a mapping
    from uniform name to its captured float component count. It carries no
    captured values, so the derived executable is independent of them.
    """
    output = admit_output(output)
    vertex_code = _without_comments(_decode(vertex, "vertex"))
    fragment_code = _without_comments(_decode(fragment, "fragment"))
    vertex_records = _scan(vertex_code, "vertex")
    fragment_records = _scan(fragment_code, "fragment")

    def declarations(records: dict[int, tuple], kind: str) -> list[tuple[str, str]]:
        return [(type_name, name) for record_kind, type_name, name
                in records.values() if record_kind == kind]

    vertex_attributes = declarations(vertex_records, "attribute")
    vertex_varyings = declarations(vertex_records, "varying")
    fragment_varyings = declarations(fragment_records, "varying")
    fragment_samplers = [name for _type, name
                         in declarations(fragment_records, "sampler")]
    if _FRAGMENT_COLOR.search(fragment_code) is None:
        raise TranslationError("the fragment stage does not write gl_FragColor")
    attributes = _link_names([name for _type, name in vertex_attributes],
                             attribute_locations, "attribute locations")
    components = dict((name, _TYPE_COMPONENTS[type_name])
                      for type_name, name in vertex_attributes)
    varyings = _link_varyings(vertex_varyings, fragment_varyings)
    samplers = _link_names(fragment_samplers, sampler_units or {},
                           "sampler bindings", MAX_SAMPLER_UNIT)
    uniform_layout = _link_uniforms(
        declarations(vertex_records, "uniform"),
        _referenced_identifiers(vertex_code, vertex_records),
        declarations(fragment_records, "uniform"),
        _referenced_identifiers(fragment_code, fragment_records),
        uniforms or {})
    uniform_block = (_unique_identifier(vertex_code + "\n" + fragment_code,
                                        "EU4UniformBlock")
                     if uniform_layout else None)
    fragment_output = _unique_identifier(fragment_code, "eu4_fragColor")
    # Compiler resolution follows source admission: an invalid program is
    # refused without depending on an installed toolchain.
    compilers = compilers or {}
    tools = _resolve_tools(compilers.get("glslangValidator"),
                           compilers.get("spirv-cross"))

    output.mkdir(parents=True, exist_ok=True)
    report = {
        "format_version": 1,
        "attributes": {
            name: {"location": location, "components": components[name]}
            for name, location in sorted(attributes.items())},
        "varyings": dict(sorted(varyings.items())),
        "samplers": [{"name": name, "unit": unit}
                     for name, unit in sorted(samplers.items())],
        "uniforms": None if not uniform_layout else {
            "binding": UNIFORM_BINDING,
            "members": [{"name": name, **uniform_layout[name]}
                        for name in sorted(uniform_layout)]},
        "constants": None,
        "fragment_output": {"name": fragment_output, "location": 0},
        "stages": {},
        "tools": tools,
        "commands": [],
    }
    for stage, source, entry_point, records, stage_attributes in (
            ("vertex", vertex, "vertex_main", vertex_records, attributes),
            ("fragment", fragment, "fragment_main", fragment_records, {})):
        original_path = output / f"original.{'vert' if stage == 'vertex' else 'frag'}"
        original_path.write_bytes(source)
        validate = [tools["glslangValidator"]["path"], "-S",
                    "vert" if stage == "vertex" else "frag", str(original_path)]
        _run(validate, f"glslangValidator (original {stage})")
        report["commands"].append(
            {"stage": stage, "tool": "glslangValidator", "arguments": validate})

        effective = _rewrite(vertex_code if stage == "vertex" else fragment_code,
                             stage, records, stage_attributes, varyings,
                             samplers, uniform_layout, uniform_block,
                             fragment_output)
        source_path = output / f"{stage}.glsl"
        source_path.write_bytes(effective.encode("utf-8"))
        spirv_path = output / f"{stage}.spv"
        metal_path = output / f"{stage}.metal"
        spirv_stage = "vert" if stage == "vertex" else "frag"
        glslang = [
            tools["glslangValidator"]["path"], "-V", "-S", spirv_stage,
            str(source_path), "-o", str(spirv_path)]
        cross = [
            tools["spirv-cross"]["path"], str(spirv_path), "--msl",
            "--msl-version", "20100"]
        if stage == "vertex":
            cross.append("--fixup-clipspace")
        if samplers or uniform_layout:
            cross.append("--msl-decoration-binding")
        cross += ["--rename-entry-point", "main", entry_point, spirv_stage,
                  "--output", str(metal_path)]
        _run(glslang, f"glslangValidator ({stage})")
        _run(cross, f"spirv-cross ({stage})")
        report["stages"][stage] = {
            "stage": stage,
            "source": f"{stage}.metal",
            "entry_point": entry_point,
            "original_sha256": sha256_bytes(source),
            "effective_sha256": sha256_bytes(effective.encode("utf-8")),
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


def _observed_uniforms(records: list[dict]) -> dict[str, int]:
    """The captured ordinary-uniform interface, never its values.

    The canonical serialized contract represents a scalar or vector either as
    `components` or as `rows` with one column. Read that metadata exactly: no
    defaults for missing fields and no mixed dimensional descriptions.
    """
    observed = {}
    for record in records:
        name = record.get("name")
        if not isinstance(name, str) or not name or name in observed:
            raise TranslationError(
                "an observed uniform name is missing, empty or duplicated")
        if "components" in record:
            components = (record["components"]
                          if "rows" not in record and "columns" not in record
                          else None)
        else:
            columns = record.get("columns")
            components = (record.get("rows")
                          if type(columns) is int and columns == 1 else None)
        elements = record.get("elements")
        if (record.get("type") != "float" or type(elements) is not int or
                elements != 1 or type(components) is not int or
                not 1 <= components <= 4):
            raise TranslationError(
                f"captured uniform {name} has an incomplete or unsupported "
                "floating-point scalar/vector description")
        observed[name] = components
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
        _observed(document["samplers"], "unit"), destination,
        {"glslangValidator": arguments.glslang,
         "spirv-cross": arguments.spirv_cross},
        _observed_uniforms(document["uniforms"]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Translate one serialized workload's original GLSL program "
                    "to Metal Shading Language and write a derived program "
                    "artifact.")
    parser.add_argument("--input", required=True, type=Path,
                        help="workload input directory")
    parser.add_argument("--out", required=True, type=Path,
                        help="fresh output directory for the artifact")
    parser.add_argument("--glslang-path", dest="glslang", type=str,
                        help="explicit glslangValidator executable")
    parser.add_argument("--spirv-cross-path", dest="spirv_cross", type=str,
                        help="explicit spirv-cross executable")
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
