"""Translate one bounded legacy GLSL program into Metal Shading Language.

The supported subset is deliberately small: a GLSL 1.20 vertex/fragment pair
whose stage interfaces are scalar or vec2/vec3/vec4 attributes and varyings,
ordinary floating-point scalar/vector uniforms and one-dimensional float
uniform arrays, one `gl_FragColor` result, and one or more `sampler2D` bindings
on their captured units. The original stages are compiled and preprocessed by
glslang before scanning, so engine macros and conditional compilation are
admitted exactly as the original compiler expands them. Anything else is
refused with the construct named, because a translator that silently
substitutes a different program is not a translator.

The original source bytes keep their identity and are hashed exactly as
supplied. Normalization rewrites only the constructs listed in
`docs/workload.md`; the effective compiler input is retained and hashed
separately. Compilation uses glslang and SPIRV-Cross.

A declared ordinary uniform that the captured active interface omits is
inactive in the original program. Its declaration becomes private storage so
unreachable helper code stays compilable; it never enters the derived interface
and no value is claimed. The compiled stage refuses the program if that name
turns out to be read by executable code.

The output is a self-contained artifact directory: the original and preprocessed
GLSL, the effective GLSL, SPIR-V and MSL for each stage, plus `program.json`,
which records the executable description and the identities of every input and
output. It never copies or amends the workload.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
from typing import NamedTuple

from tools.evidence import (EvidenceError, admit_output, sha256_bytes,
                            sha256_file, workload_resource)

# Metal's vertex attribute, buffer and varying index domain is 0..30; its
# direct sampler argument table is 0..15.
MAX_LOCATION = 30
MAX_SAMPLER_UNIT = 15
# One deterministic derived memory layout: every ordinary uniform and every
# array element occupies one 16-byte slot, independent of its original width,
# and the translated program's uniform block is bound at one fixed Metal buffer
# index. The capture contract bounds one array at 512 elements.
UNIFORM_BINDING = 30
UNIFORM_SLOT = 16
MAX_ARRAY_ELEMENTS = 512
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
    r"^\s*uniform\s+(" + "|".join(_TYPES) + r")\s+([A-Za-z_]\w*)\s*"
    r"(?:\[\s*([0-9]+)\s*\])?\s*;\s*$")
_VERSION = re.compile(r"^\s*#\s*version\s+120\s*$")
_EXTENSION = re.compile(
    r"^\s*#\s*extension\s+GL_ARB_shader_texture_lod\s*:\s*"
    r"(?:require|enable|warn|disable)\s*$")
_INCLUDE = re.compile(r"^\s*#\s*include\b", re.MULTILINE)
_INTERFACE = re.compile(
    r"^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*|"
    r"in|out|attribute|varying)\b")
_FRAGMENT_COLOR = re.compile(r"\bgl_FragColor\b")
_DERIVATIVE = re.compile(r"\b(?:dFdx|dFdy|fwidth)(?:Fine|Coarse)?\s*\(")
_BUILTIN = re.compile(r"\bgl_[A-Za-z_]\w*")
_ALLOWED_BUILTINS = {"gl_Position", "gl_FragColor"}
# Modern GLSL 450 spellings of the legacy sampler functions. Each rewrite keeps
# the sampled operation and its arguments; the compiler then decides whether
# the operation is active, and `_refuse_active_sampling` refuses the ones
# outside the admitted subset.
_LEGACY_TEXTURE = {
    "texture2DProjLod": "textureProjLod",
    "texture2DProj": "textureProj",
    "texture2DLod": "textureLod",
    "texture2DGrad": "textureGrad",
    "textureCubeLod": "textureLod",
    "textureCube": "texture",
    "texture2D": "texture",
}
_LEGACY_TEXTURE_CALL = re.compile(
    r"\b(?:" + "|".join(_LEGACY_TEXTURE) + r")\b")
# OpImageSampleImplicitLod is the one image operation the admitted subset
# establishes for a 2D texture with no explicit LOD. Explicit LOD, projection,
# depth comparison, fetch, gather and read/write are refused.
_UNSUPPORTED_SAMPLING_OPCODES = frozenset(range(88, 100))


class TranslationError(RuntimeError):
    """The program is outside the supported subset or a tool failed."""


class Uniform(NamedTuple):
    """One captured ordinary uniform, with no captured values.

    `array` is true only when the captured name carried the terminal "[0]"
    array alias; `elements` is the captured complete-array extent.
    """
    components: int
    elements: int
    array: bool



def _decode(source: bytes, stage: str) -> str:
    try:
        return source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise TranslationError(
            f"the {stage} shader is not valid UTF-8") from error


def _scan(code: str, stage: str) -> dict[int, tuple]:
    """Parse one preprocessed stage once and refuse unestablished constructs."""
    lines = code.splitlines()
    first = next((line.strip() for line in lines if line.strip()), "")
    if not _VERSION.match(first):
        raise TranslationError(
            "only an exact `#version 120` line is supported for translation")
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
            kind, type_name, name, array_length = "sampler", "", sampler.group(1), 0
        elif uniform:
            kind, type_name, name, extent = "uniform", *uniform.groups()
            if extent is None:
                array_length = 0
            else:
                array_length = int(extent)
                if array_length > MAX_ARRAY_ELEMENTS:
                    raise TranslationError(
                        f"uniform array {name} exceeds {MAX_ARRAY_ELEMENTS} "
                        "elements")
        elif declaration:
            kind, type_name, name = declaration.groups()
            array_length = 0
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
            records[number] = (kind, type_name, name, array_length)
            continue
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            if _VERSION.match(stripped) or _EXTENSION.match(stripped):
                continue
            if re.match(r"#\s*line\b", stripped):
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


def _link_uniforms(vertex: list[tuple[str, str, int]],
                   vertex_referenced: set[str],
                   fragment: list[tuple[str, str, int]],
                   fragment_referenced: set[str],
                   observed: dict[str, Uniform]) -> dict[str, dict]:
    """Merge both stages' ordinary uniforms and fix one derived layout.

    A uniform declared in both stages must have one identical original type and
    extent. Only a captured uniform is part of the executable interface: a
    stage requires a member when it declares and references it, and an
    unreferenced member that the captured interface reports is refused. A
    declared uniform the captured active interface omits is inactive; it is not
    emitted and its declaration becomes private storage. Layout is
    deterministic: ordered by name, one 16-byte slot per element. The
    translator reads captured interface metadata only, never captured values.
    """
    declared: dict[str, tuple[str, int]] = {}
    required: dict[str, int] = {}
    for mask, records, referenced in (
            (EU4_STAGE_VERTEX, vertex, vertex_referenced),
            (EU4_STAGE_FRAGMENT, fragment, fragment_referenced)):
        for type_name, name, array_length in records:
            previous = declared.get(name)
            if previous is not None and previous != (type_name, array_length):
                raise TranslationError(
                    f"uniform {name} is declared inconsistently in the vertex "
                    "and fragment stages")
            declared[name] = (type_name, array_length)
            if name in referenced:
                required[name] = required.get(name, 0) | mask
    unexpected = sorted(set(observed) - set(declared))
    if unexpected:
        raise TranslationError(
            "the captured uniforms do not match the shader"
            + f"; unexpected {unexpected}")
    layout = {}
    extent = 0
    for name in sorted(observed):
        type_name, array_length = declared[name]
        record = observed[name]
        if (type(record) is not Uniform or type(record.components) is not int or
                not 1 <= record.components <= 4 or
                type(record.elements) is not int or
                not 1 <= record.elements <= MAX_ARRAY_ELEMENTS or
                type(record.array) is not bool):
            raise TranslationError(
                f"captured uniform {name} has an invalid component width or "
                "extent")
        components = _TYPE_COMPONENTS[type_name]
        if components != record.components:
            raise TranslationError(
                f"uniform {name} is {type_name} in the shader but the captured "
                f"uniform has {record.components} components")
        if record.array:
            if array_length == 0:
                raise TranslationError(
                    f"uniform {name} is an array in the captured interface and a "
                    "scalar in the shader")
            if array_length != record.elements:
                raise TranslationError(
                    f"uniform {name} declares {array_length} elements but the "
                    f"captured array has {record.elements}")
        elif array_length != 0:
            raise TranslationError(
                f"uniform {name} is an array in the shader and a scalar in the "
                "captured interface")
        stages = required.get(name, 0)
        if stages == 0:
            raise TranslationError(
                f"uniform {name} is not referenced by any translated stage")
        layout[name] = {
            "components": components,
            "stages": stages,
            "offset": extent,
            "array_length": record.elements if record.array else 0,
        }
        extent += UNIFORM_SLOT * max(1, record.elements)
    return layout


def _uniform_block(stage_members: list[str], uniforms: dict[str, dict],
                   block_name: str) -> list[str]:
    members = sorted(stage_members, key=lambda name: uniforms[name]["offset"])
    lines = [f"layout(std140, binding = {UNIFORM_BINDING}) uniform {block_name} {{"]
    for name in members:
        member = uniforms[name]
        suffix = (f"[{member['array_length']}]"
                  if member["array_length"] > 0 else "")
        lines.append(f"    layout(offset = {member['offset']}) "
                     f"{_TYPE_NAMES[member['components']]} {name}{suffix};")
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
            kind, type_name, name, array_length = record
            if kind == "sampler":
                output.append(
                    f"layout(binding = {samplers[name]}) uniform sampler2D "
                    f"{name};")
            elif kind == "attribute":
                output.append(
                    f"layout(location = {attributes[name]}) in {type_name} {name};")
            elif kind == "uniform":
                if name in uniforms:
                    if uniforms[name]["stages"] & stage_mask:
                        members.append(name)
                else:
                    # Declared but absent from the captured active interface:
                    # private zero storage keeps unreachable code compilable
                    # without entering the executable interface.
                    suffix = f"[{array_length}]" if array_length else ""
                    output.append(f"{type_name} {name}{suffix};")
            else:
                qualifier = "out" if stage == "vertex" else "in"
                output.append(
                    f"layout(location = {varyings[name]}) {qualifier} "
                    f"{type_name} {name};")
            continue
        if (_VERSION.match(line.strip()) or _EXTENSION.match(line.strip()) or
                re.match(r"#\s*line\b", line.strip())):
            continue
        output.append(line)
    if members:
        output[1:1] = _uniform_block(members, uniforms, uniform_block)
    text = "\n".join(output) + "\n"
    text = _LEGACY_TEXTURE_CALL.sub(
        lambda match: _LEGACY_TEXTURE[match.group(0)], text)
    if stage == "fragment":
        text = _FRAGMENT_COLOR.sub(fragment_output, text)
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


def _run(arguments: list[str], label: str) -> str:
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
    return completed.stdout


def _refuse_active_sampling(path: Path, stage: str) -> None:
    """Refuse image operations the admitted subset does not establish.

    The textual source is not the executable: a helper function that no entry
    point reaches is eliminated by the compiler. Scan the generated SPIR-V
    instruction stream instead, so the refusal applies to the operations the
    translated program can actually execute.
    """
    data = path.read_bytes()
    if len(data) < 20 or len(data) % 4 != 0:
        raise TranslationError(f"the generated {stage} SPIR-V is malformed")
    words = struct.unpack(f"<{len(data) // 4}I", data)
    index = 5
    while index < len(words):
        opcode, count = words[index] & 0xFFFF, words[index] >> 16
        if count == 0 or index + count > len(words):
            raise TranslationError(f"the generated {stage} SPIR-V is malformed")
        if opcode in _UNSUPPORTED_SAMPLING_OPCODES:
            raise TranslationError(
                f"the {stage} stage uses a sampling operation outside the "
                "supported subset")
        index += count


def translate_program(vertex: bytes, fragment: bytes,
                      attribute_locations: dict[str, int],
                      sampler_units: dict[str, int] | None,
                      output: Path, compilers: dict[str, str] | None = None,
                      uniforms: dict[str, Uniform] | None = None) -> dict:
    """Translate one original program and retain the artifact and its report.

    `uniforms` is the captured ordinary-uniform interface metadata: canonical
    GLSL name to `Uniform`. It carries no captured values, so the derived
    executable is independent of them.
    """
    output = admit_output(output)
    originals = {"vertex": vertex, "fragment": fragment}
    for stage, source in originals.items():
        code = _decode(source, stage)
        first = next((line.strip() for line in code.splitlines() if line.strip()),
                     "")
        if not _VERSION.match(first):
            raise TranslationError(
                "only an exact `#version 120` line is supported for translation")
        if _INCLUDE.search(code):
            raise TranslationError(
                f"the {stage} stage includes an external shader file")
    # Compiler resolution follows basic source admission: an invalid source is
    # refused without depending on an installed toolchain.
    compilers = compilers or {}
    tools = _resolve_tools(compilers.get("glslangValidator"),
                           compilers.get("spirv-cross"))
    output.mkdir(parents=True, exist_ok=True)

    commands: dict[str, list[dict]] = {"vertex": [], "fragment": []}
    preprocessed = {}
    for stage, source in originals.items():
        suffix = "vert" if stage == "vertex" else "frag"
        original_path = output / f"original.{suffix}"
        original_path.write_bytes(source)
        validate = [tools["glslangValidator"]["path"], "-S", suffix,
                    str(original_path)]
        _run(validate, f"glslangValidator (original {stage})")
        commands[stage].append(
            {"stage": stage, "tool": "glslangValidator",
             "arguments": validate})
        preprocess = [tools["glslangValidator"]["path"], "-E", "-S", suffix,
                      str(original_path)]
        text = _run(preprocess, f"glslangValidator (preprocess {stage})")
        commands[stage].append(
            {"stage": stage, "tool": "glslangValidator",
             "arguments": preprocess})
        (output / f"{stage}.preprocessed.glsl").write_bytes(
            text.encode("utf-8"))
        preprocessed[stage] = text

    vertex_code = preprocessed["vertex"]
    fragment_code = preprocessed["fragment"]
    vertex_records = _scan(vertex_code, "vertex")
    fragment_records = _scan(fragment_code, "fragment")

    def declarations(records: dict[int, tuple], kind: str) -> list[tuple]:
        return [(type_name, name, array_length)
                for record_kind, type_name, name, array_length
                in records.values() if record_kind == kind]

    vertex_attributes = declarations(vertex_records, "attribute")
    vertex_varyings = declarations(vertex_records, "varying")
    fragment_varyings = declarations(fragment_records, "varying")
    fragment_samplers = [name for _type, name, _array
                         in declarations(fragment_records, "sampler")]
    if _FRAGMENT_COLOR.search(fragment_code) is None:
        raise TranslationError("the fragment stage does not write gl_FragColor")
    attributes = _link_names([name for _type, name, _array in vertex_attributes],
                             attribute_locations, "attribute locations")
    components = dict((name, _TYPE_COMPONENTS[type_name])
                      for type_name, name, _array in vertex_attributes)
    varyings = _link_varyings(
        [(type_name, name) for type_name, name, _array in vertex_varyings],
        [(type_name, name) for type_name, name, _array in fragment_varyings])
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

    report = {
        "format_version": 2,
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
    for stage, entry_point, records, stage_attributes in (
            ("vertex", "vertex_main", vertex_records, attributes),
            ("fragment", "fragment_main", fragment_records, {})):
        effective = _rewrite(preprocessed[stage], stage, records,
                             stage_attributes, varyings, samplers,
                             uniform_layout, uniform_block, fragment_output)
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
        commands[stage].extend([
            {"stage": stage, "tool": "glslangValidator", "arguments": glslang},
            {"stage": stage, "tool": "spirv-cross", "arguments": cross},
        ])
        _refuse_active_sampling(spirv_path, stage)
        metal = metal_path.read_text()
        for kind, _type, name, _array in records.values():
            if kind != "uniform" or name in uniform_layout:
                continue
            if len(re.findall(rf"\b{re.escape(name)}\b", metal)) > 1:
                raise TranslationError(
                    f"declared uniform {name} is read by the translated {stage} "
                    "executable but was not captured")
        report["stages"][stage] = {
            "stage": stage,
            "source": f"{stage}.metal",
            "entry_point": entry_point,
            "original_sha256": sha256_bytes(originals[stage]),
            "preprocessed_sha256": sha256_bytes(
                preprocessed[stage].encode("utf-8")),
            "effective_sha256": sha256_bytes(effective.encode("utf-8")),
            "spirv_sha256": sha256_file(spirv_path),
            "msl_sha256": sha256_file(metal_path),
        }
    report["commands"] = [command for stage in ("vertex", "fragment")
                          for command in commands[stage]]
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


_CAPTURED_NAME = re.compile(r"([A-Za-z_]\w*)(\[[^\]]*\])?")


def _captured_name(name: object) -> tuple[str, bool]:
    """One captured uniform's canonical GLSL name and array-alias flag.

    The admitted forms are one identifier and, for an array, its terminal
    "[0]" alias. Nonzero indices, nested members, malformed brackets and other
    structures are not complete-array bindings.
    """
    if not isinstance(name, str):
        raise TranslationError("an observed uniform name is missing")
    match = _CAPTURED_NAME.fullmatch(name)
    if match is None:
        raise TranslationError(
            f"captured uniform name {name!r} is not a supported GLSL identifier")
    base, index = match.group(1), match.group(2)
    if index is None:
        return base, False
    if index != "[0]":
        raise TranslationError(
            f"captured uniform {name} is not a complete-array binding")
    return base, True


def _observed_uniforms(records: list[dict]) -> dict[str, Uniform]:
    """The captured ordinary-uniform interface, never its values.

    The canonical serialized contract represents a scalar or vector either as
    `components` or as `rows` with one column, and a one-dimensional array as
    that element description plus `elements`. Read that metadata exactly: no
    defaults for missing fields and no mixed dimensional descriptions.
    """
    observed: dict[str, Uniform] = {}
    for record in records:
        name, array = _captured_name(record.get("name"))
        if name in observed:
            raise TranslationError(
                f"more than one captured binding normalizes to uniform {name}")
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
                not 1 <= elements <= MAX_ARRAY_ELEMENTS or
                type(components) is not int or not 1 <= components <= 4):
            raise TranslationError(
                f"captured uniform {name} has an incomplete or unsupported "
                "floating-point scalar/vector description")
        if not array and elements != 1:
            raise TranslationError(
                f"captured uniform {name} declares an array extent without the "
                "terminal [0] alias")
        observed[name] = Uniform(components, elements, array)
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
