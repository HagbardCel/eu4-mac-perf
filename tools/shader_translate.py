"""Translate one bounded legacy GLSL program into Metal Shading Language.

The supported subset is a GLSL 1.20 vertex/fragment pair whose stage interfaces
are scalar or vec2/vec3/vec4 attributes and varyings, ordinary floating-point
scalar/vector uniforms and literal one-dimensional float arrays, one
`gl_FragColor` result, and `sampler2D` bindings on their captured units. The
original source bytes are retained and hashed unchanged; glslang validates and
preprocesses them, and every later scan and rewrite operates on that effective
source. Exact rendering of the captured workloads demonstrates equivalence for
those programs, not universal preprocessor equivalence.

A declared uniform the captured active interface omits stays an external input
in a block at an unadmitted binding. It receives no synthesised data; the
generated interface and native Metal reflection establish whether the executable
consumes it. Anything else is refused with the construct named.

The output is one artifact directory with the original, preprocessed and
effective GLSL, SPIR-V and MSL per stage, and `program.json`, recording the
executable description and every input and output identity.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
from typing import NamedTuple

if importlib.util.find_spec("tools.candidate") is not None:
    from tools import candidate as artifacts
else:
    artifacts = None
from tools.evidence import (EvidenceError, admit_output, sha256_bytes,
                            sha256_file, workload_resource)
from tools.workload_view import view as workload_view

REPO_ROOT = Path(__file__).resolve().parent.parent

# Metal's vertex attribute, buffer and varying index domain is 0..30; its
# direct sampler argument table is 0..15.
MAX_LOCATION = 30
MAX_SAMPLER_UNIT = 15
# One deterministic derived memory layout: every ordinary uniform and every
# array element occupies one 16-byte slot, independent of its original width,
# and the translated program's uniform block is bound at one fixed Metal buffer
# index. The capture contract bounds one array at 512 elements.
UNIFORM_BINDING = 30
# Declared-but-uncaptured uniforms stay external at a binding the executable
# description never admits. The compiler decides whether the executable reads
# them; if it does, the generated interface binds this index and translation is
# refused. The Metal backend independently refuses the unexpected argument.
INACTIVE_UNIFORM_BINDING = 29
INACTIVE_SAMPLER_BINDING = 28
TARGET_SAMPLING_BINDING = 27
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
_SAMPLER = re.compile(
    r"^\s*uniform\s+(sampler2D|samplerCube)\s+([A-Za-z_]\w*)\s*;\s*$")
_UNIFORM = re.compile(
    r"^\s*uniform\s+(" + "|".join(_TYPES) + r")\s+([A-Za-z_]\w*)\s*"
    r"(?:\[\s*([0-9]+)\s*\])?\s*;\s*$")
_VERSION = re.compile(r"^\s*#\s*version\s+120\s*$")
_EXTENSION = re.compile(
    r"^\s*#\s*extension\s+GL_ARB_shader_texture_lod\s*:\s*"
    r"(?:require|enable|warn|disable)\s*$")
_DIRECTIVE = re.compile(r"^\s*#\s*([A-Za-z_]\w*)\b")
_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.DOTALL)
_INTERFACE = re.compile(
    r"^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*|"
    r"in|out|attribute|varying)\b")
_FRAGMENT_COLOR = re.compile(r"\bgl_FragColor\b")
_SPECIALIZED_DERIVATIVE = re.compile(
    r"\b(?:dFdx|dFdy|fwidth)(?:Fine|Coarse)\b")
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
# SPIR-V image operations. OpImageSampleImplicitLod (87) is the one admitted
# operation, and only in its four-operand form with no optional image operands
# (bias, LOD, gradient, offset, sample). 88-90 are explicit-LOD and
# depth-comparison sampling, 91-94 are projective forms, 95-99 are fetch,
# gather, read and write.
_IMPLICIT_SAMPLE_OPCODE = 87
_EXPLICIT_LOD_OPCODE = 88
_LEVEL_IMAGE_OPERAND = 0x2
_UNSUPPORTED_SAMPLING_OPCODES = frozenset(range(89, 100))

class TranslationError(RuntimeError):
    """The program is outside the supported subset or a tool failed."""


class TranslatorUnavailable(TranslationError): pass

class Uniform(NamedTuple):
    """One captured ordinary uniform, with no captured values.

    `array_alias` is true only when the captured name carried the terminal
    "[0]" alias. It describes the captured spelling, not the declaration: the
    original shader declaration establishes whether the uniform is an array.
    `elements` is the captured complete extent.
    """
    components: int
    elements: int
    array_alias: bool

def _valid_uniform(components, elements, array_alias) -> bool:
    return (type(components) is int and 1 <= components <= 4 and
            type(elements) is int and 1 <= elements <= MAX_ARRAY_ELEMENTS and
            type(array_alias) is bool)

def _decode(source: bytes, stage: str) -> str:
    try:
        return source.decode("utf-8")
    except UnicodeDecodeError as error:
        raise TranslationError(
            f"the {stage} shader is not valid UTF-8") from error

def _admit_directives(code: str, stage: str) -> str:
    """Refuse external includes and unadmitted extensions before compilation.

    Normalize endings, comments and splices; the post-preprocessing scan is the
    second check.
    """
    text = code.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\\n", "")

    text = _COMMENT.sub(
        lambda match: (" " + "\n" * match.group(0).count("\n")
                       if match.group(0).startswith("/*") else ""),
        text)
    for line in text.splitlines():
        match = _DIRECTIVE.match(line)
        if match is None:
            continue
        if match.group(1) == "include":
            raise TranslationError(
                f"the {stage} stage includes an external shader file")
        if match.group(1) == "extension" and not _EXTENSION.match(line):
            raise TranslationError(
                f"the {stage} stage enables an extension outside the "
                "supported subset")
    return text

def _require_version(code: str) -> None:
    first = next((line.strip() for line in code.splitlines() if line.strip()), "")
    if not _VERSION.match(first):
        raise TranslationError(
            "only an exact `#version 120` line is supported for translation")


def _scan(code: str, stage: str) -> dict[int, tuple]:
    """Parse one preprocessed stage once and refuse unestablished constructs."""
    _require_version(code)
    lines = code.splitlines()
    specialized = _SPECIALIZED_DERIVATIVE.search(code)
    if specialized:
        raise TranslationError(
            f"the {stage} stage uses {specialized.group(0).split('(')[0]}, "
            "whose semantics are not established")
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
            kind, type_name, name, array_length = (
                "sampler", sampler.group(1), sampler.group(2), 0)
        elif uniform:
            kind, type_name, name, extent = "uniform", *uniform.groups()
            array_length = 0 if extent is None else int(extent)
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
            if (_VERSION.match(stripped) or _EXTENSION.match(stripped)
                    or re.match(r"#\s*line\b", stripped)):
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
        if type(index) is not int or not 0 <= index <= limit:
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

def _call_arity(body: str, open_paren: int) -> int | None:
    """Top-level argument count of one call, or None when it cannot be bounded.

    A comma inside a brace initializer is outside this lightweight scanner;
    returning None makes callers keep every overload conservatively.
    """
    try:
        spans, close = _argument_spans(body, open_paren)
    except TranslationError:
        return None
    if any(character in body[open_paren:close + 1]
           for character in "{}"):
        return None
    return len(spans)


def _reachable_definitions(code: str) -> tuple[set[int] | None,
                                                list[dict]]:
    """Definitions reachable from `main` by arity-aware overload resolution.

    A call may only enter a definition with the same parameter count. When
    several same-name definitions share that count (or the call arguments
    cannot be bounded), every one is retained conservatively; an unmatched
    arity also retains every overload rather than claiming reachability.
    """
    _signatures, functions = _functions(code)
    definitions: dict[str, list[dict]] = {}
    for function in functions:
        if function["body_start"] is not None:
            definitions.setdefault(function["name"], []).append(function)
    if "main" not in definitions:
        return None, functions
    reachable: set[int] = set()
    pending: list[dict] = list(definitions["main"])
    while pending:
        function = pending.pop()
        header = function["header_start"]
        if header in reachable:
            continue
        reachable.add(header)
        body = code[function["body_start"]:function["body_end"] + 1]
        for call in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", body):
            candidates = definitions.get(call.group(1))
            if not candidates:
                continue
            chosen = candidates
            if len(candidates) > 1:
                arity = _call_arity(body, call.end() - 1)
                if arity is not None:
                    matching = [candidate for candidate in candidates
                                if candidate["parameter_count"] == arity]
                    if matching:
                        chosen = matching
            pending.extend(chosen)
    return reachable, functions


def _reachable_functions(code: str) -> set[int] | None:
    """Reachable definition header positions; None when `main` is absent."""
    reachable, _functions_list = _reachable_definitions(code)
    return reachable


def _remove_unreachable_functions(code: str) -> tuple[str, list[str]]:
    """Remove function definitions unreachable from `main`.

    A function no reachable call can enter cannot affect the executable. An
    uncalled overload of a called function is itself unreachable; overloads
    sharing its parameter count stay conservative. Removing dead definitions
    before the array-extent reconciliation lets a captured prefix extent be
    applied without retaining dead out-of-prefix accesses; it is not a way to
    accept a live access outside the captured interface.
    """
    reachable, functions = _reachable_definitions(code)
    if reachable is None:
        return code, []
    spans = []
    removed = []
    for function in functions:
        if (function["body_start"] is None or
                function["header_start"] in reachable):
            continue
        spans.append((function["header_start"], function["body_end"] + 1))
        removed.append(function["name"])
    for start, end in sorted(spans, reverse=True):
        code = code[:start] + code[end:]
    return code, sorted(set(removed))


def _array_accesses(code: str, name: str,
                    reachable: set[int] | None) -> tuple[set[int], bool]:
    """Constant indices used by reachable functions to read one declared array.

    Accesses in functions unreachable from `main` cannot affect the executable
    and are not used to reconcile a captured prefix extent. A missing entry
    point keeps the whole source conservative.
    """
    _signatures, functions = _functions(code)
    bodies = [code[function["body_start"]:function["body_end"]]
              for function in functions
              if function["body_start"] is not None
              and (reachable is None or
                   function["header_start"] in reachable)]
    indexes: set[int] = set()
    dynamic = False
    pattern = re.compile(r"\b" + re.escape(name) + r"\s*\[\s*([^\]]+)\s*\]")
    for body in bodies:
        for match in pattern.finditer(body):
            item = match.group(1).strip()
            if re.fullmatch(r"[0-9]+", item):
                indexes.add(int(item))
            else:
                dynamic = True
        # Any remaining use of the whole array -- a whole-array argument, an
        # alias or an assignment -- can hide an access this scan cannot prove.
        if re.search(r"\b" + re.escape(name) + r"\b", pattern.sub(" ", body)):
            dynamic = True
    return indexes, dynamic


def _unique_identifier(code: str, stem: str) -> str:
    """Choose a generated identifier that does not collide with the source."""
    identifiers = set(_IDENTIFIER.findall(code))
    name = stem
    while name in identifiers:
        name += "_"
    return name

def _link_samplers(declared: list[str],
                   observed: dict[str, int]) -> tuple[dict[str, int], set[str]]:
    """Active sampler name-to-unit map and declared-but-uncaptured names."""
    active: dict[str, int] = {}
    inactive: set[str] = set()
    used_units: dict[int, str] = {}
    for name in declared:
        if name not in observed:
            inactive.add(name)
            continue
        unit = observed[name]
        if type(unit) is not int or not 0 <= unit <= MAX_SAMPLER_UNIT:
            raise TranslationError(
                f"sampler {name} binds unit {unit!r} outside the 0..15 Metal "
                "domain")
        if unit in used_units:
            raise TranslationError(
                f"samplers {used_units[unit]} and {name} share one unit")
        used_units[unit] = name
        active[name] = unit
    extra = sorted(set(observed) - set(declared))
    if extra:
        raise TranslationError(
            "the captured sampler bindings do not match the shader; the shader "
            f"does not declare {extra}")
    return active, inactive


def _link_uniforms(vertex: list[tuple[str, str, int]],
                   vertex_referenced: set[str],
                   fragment: list[tuple[str, str, int]],
                   fragment_referenced: set[str],
                   observed: dict[str, Uniform],
                   accesses: dict[str, tuple[set[int], bool]]) -> dict[str, dict]:
    """Merge both stages' ordinary uniforms and fix one derived layout.

    A cross-stage declaration must agree on type and extent. The original
    declaration establishes array shape; the captured spelling may be the
    canonical name or a complete array's terminal "[0]" alias. Layout is one
    16-byte slot per element, ordered by name; captured values are never read.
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
        if (type(record) is not Uniform or
                not _valid_uniform(record.components, record.elements,
                                   record.array_alias)):
            raise TranslationError(
                f"captured uniform {name} has an invalid component width or "
                "extent")
        components = _TYPE_COMPONENTS[type_name]
        if components != record.components:
            raise TranslationError(
                f"uniform {name} is {type_name} in the shader but the captured "
                f"uniform has {record.components} components")
        expected_elements = max(1, array_length)
        # A live engine binding may carry vec4 padding beyond a declared array.
        # The declaration bounds every executable access, so the derived block
        # reserves the declared extent and packs only the captured prefix.
        if array_length == 0 and record.elements != 1:
            raise TranslationError(
                f"uniform {name} is not an array but the captured uniform has "
                f"{record.elements} elements")
        if record.elements < expected_elements:
            indexes, dynamic = accesses.get(name, (set(), True))
            if dynamic or not indexes or max(indexes) >= record.elements:
                raise TranslationError(
                    f"uniform {name} declares {expected_elements} elements but "
                    f"the captured array has {record.elements}; its executable "
                    "accesses are not proven within that prefix")
        if record.elements > expected_elements:
            indexes, _ = accesses.get(name, (set(), True))
            if any(index >= expected_elements for index in indexes):
                raise TranslationError(
                    f"uniform {name} accesses beyond its declared "
                    f"{expected_elements}-element extent")
        if record.array_alias and array_length == 0:
            raise TranslationError(
                f"captured uniform {name}[0] names an array but the shader "
                "declares a scalar")
        stages = required.get(name, 0)
        if stages == 0:
            raise TranslationError(
                f"uniform {name} is not referenced by any translated stage")
        layout[name] = {
            "components": components,
            "stages": stages,
            "offset": extent,
            "array_length": array_length,
            "captured_elements": min(record.elements, expected_elements),
        }
        extent += UNIFORM_SLOT * expected_elements
    return layout

def _uniform_block(binding: int, block_name: str, members: list[tuple]) -> list[str]:
    """Emit one std140 block. `offset` is None for uncaptured declarations."""
    lines = [f"layout(std140, binding = {binding}) uniform {block_name} {{"]
    for type_name, name, array_length, offset in members:
        prefix = "" if offset is None else f"layout(offset = {offset}) "
        suffix = f"[{array_length}]" if array_length else ""
        lines.append(f"    {prefix}{type_name} {name}{suffix};")
    lines.append("};")
    return lines

def _argument_spans(code: str, open_paren: int) -> tuple[list[tuple[int, int]], int]:
    """Top-level argument spans of one call, and its closing-paren index."""
    spans: list[tuple[int, int]] = []
    depth = 0
    start = open_paren + 1
    for index in range(start, len(code)):
        character = code[index]
        if character == "(":
            depth += 1
        elif character == ")":
            if depth == 0:
                if code[start:index].strip():
                    spans.append((start, index))
                return spans, index
            depth -= 1
        elif character == "," and depth == 0:
            spans.append((start, index))
            start = index + 1
    raise TranslationError("unbalanced call in the fragment stage")


_FUNCTION_HEADER = re.compile(
    r"(?m)^[ \t]*(?!(?:if|for|while|switch|return|else|do|discard|break|"
    r"continue)\b)([A-Za-z_]\w*)[ \t]+([A-Za-z_]\w*)[ \t]*"
    r"\(([^()]*)\)\s*([;{])")


def _list_spans(text: str) -> list[tuple[int, int]]:
    """Top-level comma-separated spans of a standalone argument list."""
    spans: list[tuple[int, int]] = []
    depth = 0
    start = 0
    for index, character in enumerate(text):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            spans.append((start, index))
            start = index + 1
    if text.strip():
        spans.append((start, len(text)))
    return spans


def _parameter_name(parameter: str, kind: str) -> str | None:
    found = re.search(rf"\b{kind}\s+([A-Za-z_]\w*)", parameter)
    return found.group(1) if found else None


def _functions(code: str) -> tuple[dict[str, list[tuple[str | None, ...]]],
                                   list[dict]]:
    """Collect sampler-typed signatures and every function body.

    This inspects the preprocessed stage text for one rewrite; it is not a GLSL
    front end. Only parameter positions, spans and bodies are retained.
    """
    signatures: dict[str, list[tuple[str | None, ...]]] = {}
    functions: list[dict] = []
    for match in _FUNCTION_HEADER.finditer(code):
        text = match.group(3)
        pieces = _list_spans(text)
        parameters = tuple(_parameter_name(text[start:end], "sampler2D")
                           for start, end in pieces)
        if any(parameter is not None for parameter in parameters):
            known = signatures.setdefault(match.group(2), [])
            if parameters not in known:
                known.append(parameters)
        body_start = body_end = None
        if match.group(4) == "{":
            body_start = match.end() - 1
            depth = 0
            for index in range(body_start, len(code)):
                if code[index] == "{":
                    depth += 1
                elif code[index] == "}":
                    depth -= 1
                    if depth == 0:
                        body_end = index
                        break
            if body_end is None:
                raise TranslationError(
                    "unbalanced function body in the fragment stage")
        parameter_count = len(_list_spans(text)) if text.strip() else 0
        functions.append({
            "name": match.group(2), "parameters": parameters,
            "parameter_count": parameter_count,
            "header_start": match.start(), "params_start": match.start(3),
            "params_end": match.end(3),
            "body_start": body_start, "body_end": body_end,
            "cube": [name for name in (_parameter_name(text[start:end], "samplerCube")
                                       for start, end in pieces) if name],
        })
    return signatures, functions


def _stripped_span(text: str, span: tuple[int, int]) -> tuple[int, int]:
    start, end = span
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _sampler_orientation(argument: str, scope: dict[str, tuple[str, str]]) -> tuple[str, str]:
    """The proven orientation of one sampler argument and its expression."""
    name = argument.strip()
    if not re.fullmatch(r"[A-Za-z_]\w*", name):
        raise TranslationError(
            "a target-backed program must pass a sampler by its declared name, "
            f"not {name!r}")
    if name not in scope:
        raise TranslationError(
            "a target-backed program samples through a sampler that is not "
            "declared in the fragment interface")
    return scope[name]


def _rewrite_sampling(code: str, flipped: set[str],
                      declared: set[str], helper: str | None,
                      sampling_state: str | None, samplers: dict[str, int]) -> str:
    """Rewrite texture calls and sampler-typed parameters for orientation.

    A coordinate expression is wrapped exactly once. A target-backed global is
    flipped using the corresponding draw parameters. Sampler-typed parameters
    pass these parameters onward at every call site.
    """
    if not flipped:
        return code
    if helper is None or sampling_state is None:
        raise TranslationError(
            "target-backed orientation requires generated helpers")
    signatures, functions = _functions(code)
    edits: list[tuple[int, str]] = []
    for function in functions:
        sampler_names = [name for name in function["parameters"]
                         if name is not None]
        scope = {
            name: ("constant", f"{sampling_state}[{samplers[name]}].xyz"
                   if name in flipped else "vec3(0.0)") for name in declared}
        scope.update({name: ("cube", "") for name in function["cube"]})
        parameter_names: dict[str, str] = {}
        for name in sampler_names:
            if name not in parameter_names:
                parameter_names[name] = _unique_identifier(code, f"{name}_sampling")
                scope[name] = ("parameter", parameter_names[name])
        if function["body_start"] is not None:
            body = code[function["body_start"]:function["body_end"]]
            body_edits: list[tuple[int, str]] = []
            for call in re.finditer(r"\b([A-Za-z_]\w*)\s*\(", body):
                name = call.group(1)
                spans, _close = _argument_spans(body, call.end() - 1)
                arguments = [body[start:end] for start, end in spans]
                if name in signatures:
                    candidates = [parameters for parameters in signatures[name]
                                  if len(parameters) == len(arguments)]
                    if not candidates:
                        continue
                    matches: list[tuple[list, list]] = []
                    for parameters in candidates:
                        try:
                            flips = [_sampler_orientation(arguments[index], scope)
                                     for index, parameter in enumerate(parameters)
                                     if parameter is not None]
                        except TranslationError:
                            continue
                        matches.append((parameters, flips))
                    if len(matches) != 1:
                        raise TranslationError(
                            f"cannot establish the sampler provenance of call {name}")
                    parameters, flips = matches[0]
                    sampler_positions = [
                        index for index, parameter in enumerate(parameters)
                        if parameter is not None]
                    for index, flip in zip(sampler_positions, flips):
                        body_edits.append((spans[index][1], f", {flip[1]}"))
                    continue
                if name not in _LEGACY_TEXTURE or not arguments:
                    continue
                orientation, expression = _sampler_orientation(arguments[0], scope)
                if orientation == "cube":
                    continue
                if orientation == "constant" and expression == "vec3(0.0)":
                    continue
                if ((name == "texture2D" and len(arguments) in (2, 3))
                        or (name == "texture2DLod" and len(arguments) == 3)):
                    coordinate = _stripped_span(body, spans[1])
                else:
                    raise TranslationError(
                        f"{name} is outside the supported target-backed sampling forms")
                body_edits.append((coordinate[0], f"{helper}("))
                body_edits.append((coordinate[1], f", {expression})"))
            edits.extend((function["body_start"] + position, insertion)
                         for position, insertion in body_edits)
        parameter_spans = _list_spans(
            code[function["params_start"]:function["params_end"]])
        for (start, end), parameter in zip(parameter_spans,
                                           function["parameters"]):
            if parameter is not None:
                edits.append((function["params_start"] + end,
                              f", vec3 {parameter_names[parameter]}"))
    for position, insertion in sorted(edits, reverse=True):
        code = code[:position] + insertion + code[position:]
    return code


def _rewrite(code: str, stage: str, records: dict[int, tuple],
             attributes: dict[str, int], varyings: dict[str, int],
             samplers: dict[str, int], uniforms: dict[str, dict],
             uniform_block: str | None, inactive_block: str | None,
             fragment_output: str, flipped_samplers: set[str],
             inactive_samplers: set[str],
             attribute_components: dict[str, int] | None = None,
             unused_attributes: set[str] | None = None) -> str:
    output = ["#version 450"]
    stage_mask = EU4_STAGE_FRAGMENT if stage == "fragment" else EU4_STAGE_VERTEX
    if stage == "fragment":
        output.append(f"layout(location = 0) out vec4 {fragment_output};")
    attribute_replacements: list[tuple[str, str]] = []
    stage_samplers = {name for kind, _type, name, _array
                      in records.values() if kind == "sampler"}
    stage_flipped = flipped_samplers & stage_samplers
    helper = sampling_state = None
    if stage_flipped:
        helper = _unique_identifier(code + "\n" + "\n".join(output),
                                    "eu4_target_uv")
        sampling_state = _unique_identifier(code, "eu4_target_sampling")
        block = _unique_identifier(code, "EU4TargetSamplingBlock")
        output[1:1] = [
            f"layout(std140, binding = {TARGET_SAMPLING_BINDING}) uniform {block} "
            f"{{ vec4 {sampling_state}[16]; }};",
            f"vec2 {helper}(vec2 uv, vec3 state) {{",
            "  float height = state.x, period = state.y;",
            "  if (height == 0.0) return uv;",
            "  if (state.z == 0.0) return vec2(uv.x, period == 1.0 ? -uv.y : 1.0 - uv.y);",
            "  precise float v = period == 0.0 ? clamp(uv.y, 0.0, 1.0)",
            "                                  : uv.y - trunc(uv.y / period) * period;",
            "  precise float row = floor(v * height);",
            "  if (period == 1.0 && row < 0.0) row += height;",
            "  if (period == 2.0) {",
            "    if (row < 0.0) row = -row - 1.0;",
            "    if (row >= height) row = 2.0 * height - 1.0 - row;",
            "  }",
            "  return vec2(uv.x, (height - 0.5 - clamp(row, 0.0, height - 1.0)) / height);",
            "}",
        ]
    members = []
    inactive = set()
    for number, line in enumerate(code.splitlines()):
        record = records.get(number)
        if record is not None:
            kind, type_name, name, array_length = record
            if kind == "sampler":
                binding = (INACTIVE_SAMPLER_BINDING if name in inactive_samplers
                           else samplers[name])
                output.append(
                    f"layout(binding = {binding}) uniform {type_name} {name};")
            elif kind == "attribute":
                if name not in attributes:
                    if unused_attributes and name in unused_attributes:
                        continue
                    raise TranslationError(
                        f"attribute {name} is declared but has no captured location")
                target = (attribute_components or {}).get(name,
                                                           _TYPE_COMPONENTS[type_name])
                declared = _TYPE_COMPONENTS[type_name]
                if target < declared:
                    raw = _unique_identifier(code, f"{name}_raw")
                    output.append(
                        f"layout(location = {attributes[name]}) in "
                        f"{_TYPE_NAMES[target]} {raw};")
                    defaults = ["1.0" if component == 3 else "0.0"
                                for component in range(target, declared)]
                    replacement = (f"({type_name}({raw}, "
                                   f"{', '.join(defaults)}))")
                    attribute_replacements.append((name, replacement))
                else:
                    output.append(
                        f"layout(location = {attributes[name]}) in {type_name} {name};")
            elif kind == "uniform":
                if name in uniforms:
                    if uniforms[name]["stages"] & stage_mask:
                        members.append(name)
                else:
                    inactive.add((type_name, name, array_length))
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
    if inactive:
        output[1:1] = _uniform_block(
            INACTIVE_UNIFORM_BINDING, inactive_block,
            [(type_name, name, array_length, None)
             for type_name, name, array_length in sorted(inactive)])
    if members:
        output[1:1] = _uniform_block(
            UNIFORM_BINDING, uniform_block,
            [(_TYPE_NAMES[uniforms[name]["components"]], name,
              uniforms[name]["array_length"], uniforms[name]["offset"])
             for name in sorted(members, key=lambda item: uniforms[item]["offset"])])
    text = "\n".join(output) + "\n"
    for name, replacement in attribute_replacements:
        text = re.sub(r"\b" + re.escape(name) + r"\b", replacement, text)
    if stage == "fragment" and re.search(r"\bdFdy\s*\(", text):
        helper_name = _unique_identifier(code, "eu4_dFdy")
        text = re.sub(r"\bdFdy\s*\(", helper_name + "(", text)
        helpers = ("\n".join(
            f"{type_name} {helper_name}({type_name} x) {{ "
            f"return -dFdy(x); }}" for type_name in
            ("float", "vec2", "vec3", "vec4")) + "\n")
        text = text.replace("#version 450\n", "#version 450\n" + helpers, 1)
    if stage_flipped:
        text = _rewrite_sampling(text, stage_flipped,
                                 stage_samplers, helper, sampling_state, samplers)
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
    for name, configured in (("glslangValidator", glslang),
                             ("spirv-cross", spirv_cross)):
        path = configured or shutil.which(name)
        if path is None:
            raise TranslatorUnavailable(
                f"{name} is required for shader translation but was not found "
                "on PATH")
        resolved[name] = _tool_identity(Path(path))
    return resolved

def _run(arguments: list[str], label: str) -> str:
    try:
        completed = subprocess.run(
            [str(argument) for argument in arguments],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TranslatorUnavailable(
            f"{label} could not be invoked: {error}") from error
    if completed.returncode < 0:
        raise TranslatorUnavailable(
            f"{label} was terminated by signal {-completed.returncode}")
    if completed.returncode != 0:
        diagnostics = (completed.stderr or completed.stdout).strip()
        raise TranslationError(f"{label} failed: {diagnostics[-2000:]}")
    return completed.stdout

def _refuse_active_sampling(path: Path, stage: str) -> None:
    """Refuse image operations outside the admitted SPIR-V instruction set."""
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
        if opcode == _IMPLICIT_SAMPLE_OPCODE and count != 5:
            raise TranslationError(
                f"the {stage} stage uses implicit sampling with image operands "
                "outside the supported subset")
        if opcode == _EXPLICIT_LOD_OPCODE and (
                count != 7 or words[index + 5] != _LEVEL_IMAGE_OPERAND):
            raise TranslationError(
                f"the {stage} stage uses explicit sampling outside the "
                "supported LOD-only form")
        index += count

def translate_program(vertex: bytes, fragment: bytes,
                      attribute_locations: dict[str, int],
                      sampler_units: dict[str, int] | None,
                      output: Path, compilers: dict[str, str] | None = None,
                      uniforms: dict[str, Uniform] | None = None,
                      flipped_samplers: set[str] | None = None,
                      attribute_components: dict[str, int] | None = None,
                      source_context: dict | None = None) -> dict:
    """Translate one program; `uniforms` carries captured metadata only."""
    output = admit_output(output)
    stages = (("vertex", "vert", "vertex_main", vertex),
              ("fragment", "frag", "fragment_main", fragment))
    for stage, _suffix, _entry, source in stages:
        _require_version(_admit_directives(_decode(source, stage), stage))
    # Compiler resolution follows basic source admission: an invalid source is
    # refused without depending on an installed toolchain.
    compilers = compilers or {}
    tools = _resolve_tools(compilers.get("glslangValidator"),
                           compilers.get("spirv-cross"))
    output.mkdir(parents=True, exist_ok=True)

    commands: dict[str, list[dict]] = {"vertex": [], "fragment": []}

    def invoke(stage: str, tool: str, arguments: list[str], label: str) -> str:
        command = [tools[tool]["path"], *arguments]
        stdout = _run(command, label)
        commands[stage].append(
            {"stage": stage, "tool": tool, "arguments": command})
        return stdout
    preprocessed = {}
    for stage, suffix, _entry, source in stages:
        original_path = output / f"original.{suffix}"
        original_path.write_bytes(source)
        invoke(stage, "glslangValidator", ["-S", suffix, str(original_path)],
               f"glslangValidator (original {stage})")
        text = invoke(stage, "glslangValidator",
                      ["-E", "-S", suffix, str(original_path)],
                      f"glslangValidator (preprocess {stage})")
        (output / f"{stage}.preprocessed.glsl").write_bytes(
            text.encode("utf-8"))
        preprocessed[stage] = text

    vertex_code, vertex_dead = _remove_unreachable_functions(preprocessed["vertex"])
    fragment_code, fragment_dead = _remove_unreachable_functions(preprocessed["fragment"])
    vertex_records = _scan(vertex_code, "vertex")
    fragment_records = _scan(fragment_code, "fragment")

    def declarations(records: dict[int, tuple], kind: str) -> list[tuple]:
        return [(type_name, name, array_length)
                for record_kind, type_name, name, array_length
                in records.values() if record_kind == kind]

    vertex_attributes = declarations(vertex_records, "attribute")
    vertex_varyings = declarations(vertex_records, "varying")
    fragment_varyings = declarations(fragment_records, "varying")
    vertex_samplers = declarations(vertex_records, "sampler")
    fragment_samplers = declarations(fragment_records, "sampler")
    vertex_uniforms = declarations(vertex_records, "uniform")
    fragment_uniforms = declarations(fragment_records, "uniform")
    vertex_sampler_names = [name for _type, name, _array in vertex_samplers]
    fragment_sampler_names = [name for _type, name, _array in fragment_samplers]
    sampler_types: dict[str, str] = {}
    for type_name, name, _array in vertex_samplers + fragment_samplers:
        previous = sampler_types.get(name)
        if previous is not None and previous != type_name:
            raise TranslationError(
                f"sampler {name} is declared with conflicting sampler types")
        sampler_types[name] = type_name
    if _FRAGMENT_COLOR.search(fragment_code) is None:
        raise TranslationError("the fragment stage does not write gl_FragColor")
    declared_attributes = [name for _type, name, _array in vertex_attributes]
    extra_attributes = sorted(set(attribute_locations) - set(declared_attributes))
    if extra_attributes:
        raise TranslationError(
            f"the captured attribute locations do not match the shader; "
            f"unexpected {extra_attributes}")
    if any(type(attribute_locations[name]) is not int or
           not 0 <= attribute_locations[name] <= MAX_LOCATION
           for name in attribute_locations):
        raise TranslationError("an attribute location has an invalid index")
    if len(set(attribute_locations.values())) != len(attribute_locations):
        raise TranslationError("two attribute locations share one index")
    attributes = dict(attribute_locations)
    active_attributes = {
        name for name in declared_attributes
        if name in _referenced_identifiers(vertex_code, vertex_records)}
    missing_attributes = sorted(active_attributes - set(attributes))
    if missing_attributes:
        raise TranslationError(
            "the captured attributes omit active shader input(s): "
            f"{missing_attributes}")
    unused_attributes = set(declared_attributes) - active_attributes - set(attributes)
    components = dict((name, _TYPE_COMPONENTS[type_name])
                      for type_name, name, _array in vertex_attributes)
    widths = dict(attribute_components or {})
    for name, width in widths.items():
        if name not in components:
            raise TranslationError(
                f"captured attribute width {name} is not declared")
        if type(width) is not int or not 1 <= width <= 4:
            raise TranslationError(
                f"captured attribute {name} has an invalid component width")
    report_components = dict(components)
    for name, width in widths.items():
        report_components[name] = min(width, components[name])
    varyings = _link_varyings(
        [(type_name, name) for type_name, name, _array in vertex_varyings],
        [(type_name, name) for type_name, name, _array in fragment_varyings])
    declared_samplers = sorted(set(vertex_sampler_names) |
                               set(fragment_sampler_names))
    samplers, inactive_samplers = _link_samplers(
        declared_samplers, sampler_units or {})
    sampler_stages = {name: 0 for name in declared_samplers}
    for name in vertex_sampler_names:
        sampler_stages[name] |= EU4_STAGE_VERTEX
    for name in fragment_sampler_names:
        sampler_stages[name] |= EU4_STAGE_FRAGMENT
    flipped_samplers = set(flipped_samplers or ())
    unknown = flipped_samplers - set(samplers)
    if unknown:
        raise TranslationError(
            "target-backed orientation requested for undeclared sampler "
            f"{sorted(unknown)[0]}")
    uniform_names = {name for _type, name, _array
                     in vertex_uniforms + fragment_uniforms}
    accesses: dict[str, tuple[set[int], bool]] = {}
    for name in uniform_names:
        indexes: set[int] = set()
        dynamic = False
        for code in (vertex_code, fragment_code):
            current, current_dynamic = _array_accesses(code, name, None)
            indexes.update(current)
            dynamic = dynamic or current_dynamic
        accesses[name] = (indexes, dynamic)
    uniform_layout = _link_uniforms(
        vertex_uniforms,
        _referenced_identifiers(vertex_code, vertex_records),
        fragment_uniforms,
        _referenced_identifiers(fragment_code, fragment_records),
        uniforms or {}, accesses)
    combined = vertex_code + "\n" + fragment_code
    uniform_block = (_unique_identifier(combined, "EU4UniformBlock")
                     if uniform_layout else None)
    inactive_block = _unique_identifier(combined, "EU4InactiveUniformBlock")
    fragment_output = _unique_identifier(fragment_code, "eu4_fragColor")

    report = {
        "format_version": 2,
        "attributes": {
            name: {"location": location, "components": report_components[name]}
            for name, location in sorted(attributes.items())},
        "varyings": dict(sorted(varyings.items())),
        "samplers": [{"name": name, "unit": unit,
                      "stages": sampler_stages[name],
                      **({"cube": True}
                         if sampler_types.get(name) == "samplerCube" else {}),
                      **({"flip_v": True} if name in flipped_samplers else {})}
                     for name, unit in sorted(samplers.items())],
        "inactive_samplers": sorted(inactive_samplers),
        "uniforms": None if not uniform_layout else {
            "binding": UNIFORM_BINDING,
            "members": [{"name": name, **uniform_layout[name]}
                        for name in sorted(uniform_layout)]},
        "constants": None,
        "dead_functions": {"vertex": vertex_dead, "fragment": fragment_dead},
        "fragment_output": {"name": fragment_output, "location": 0},
        "stages": {},
        "tools": tools,
        "commands": [],
        "source": source_context or (artifacts.source(str(REPO_ROOT)) if artifacts else None),
    }
    for stage, suffix, entry_point, source in stages:
        records = vertex_records if stage == "vertex" else fragment_records
        stage_attributes = attributes if stage == "vertex" else {}
        effective = _rewrite(vertex_code if stage == "vertex" else fragment_code,
                             stage, records, stage_attributes, varyings,
                             samplers, uniform_layout, uniform_block,
                             inactive_block, fragment_output, flipped_samplers,
                             inactive_samplers, widths, unused_attributes)
        source_path = output / f"{stage}.glsl"
        source_path.write_bytes(effective.encode("utf-8"))
        spirv_path = output / f"{stage}.spv"
        metal_path = output / f"{stage}.metal"
        glslang = ["-V", "-S", suffix, str(source_path), "-o", str(spirv_path)]
        cross = [str(spirv_path), "--msl", "--msl-version", "20100"]
        if stage == "vertex":
            cross.append("--fixup-clipspace")
        cross.append("--msl-decoration-binding")
        cross += ["--rename-entry-point", "main", entry_point, suffix,
                  "--output", str(metal_path)]
        invoke(stage, "glslangValidator", glslang,
               f"glslangValidator ({stage})")
        _refuse_active_sampling(spirv_path, stage)
        invoke(stage, "spirv-cross", cross, f"spirv-cross ({stage})")
        metal = metal_path.read_text()
        if f"[[buffer({INACTIVE_UNIFORM_BINDING})]]" in metal:
            raise TranslationError(
                f"the translated {stage} executable consumes a declared uniform "
                "that was not captured")
        if f"[[texture({INACTIVE_SAMPLER_BINDING})]]" in metal:
            raise TranslationError(
                f"the translated {stage} executable samples a declared sampler "
                "that was not captured")
        report["stages"][stage] = {
            "stage": stage,
            "source": f"{stage}.metal",
            "entry_point": entry_point,
            "original_sha256": sha256_bytes(source),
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
    """Canonical name and array-alias flag; malformed or indexed forms fail."""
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
    """The captured uniform interface, never its values; no field defaults."""
    observed: dict[str, Uniform] = {}
    for record in records:
        name, array_alias = _captured_name(record.get("name"))
        if name in observed:
            raise TranslationError(
                f"more than one captured binding normalizes to uniform {name}")
        columns = record.get("columns")
        components = record.get("components")
        if "components" not in record:
            components = (record.get("rows")
                          if type(columns) is int and columns == 1 else None)
        elif "rows" in record or "columns" in record:
            components = None
        elements = record.get("elements")
        if (record.get("type") != "float" or
                not _valid_uniform(components, elements, array_alias)):
            raise TranslationError(
                f"captured uniform {name} has an incomplete or unsupported "
                "floating-point scalar/vector description")
        observed[name] = Uniform(components, elements, array_alias)
    return observed

def _observed_attributes(records: list[dict]) -> dict[str, tuple[int, int]]:
    observed = {}
    for record in records:
        name = record.get("name")
        location = record.get("location")
        components = record.get("components")
        if record.get("enabled") is False and "constant_value" in record:
            constant = record.get("constant_value")
            if (not isinstance(constant, list) or len(constant) != 4 or
                    not all(isinstance(value, (int, float))
                            for value in constant)):
                raise TranslationError(
                    "a captured constant attribute is not a four-component value")
            components = 4
        if (not isinstance(name, str) or not name or name in observed or
                type(location) is not int or not 0 <= location <= MAX_LOCATION or
                type(components) is not int or not 1 <= components <= 4):
            raise TranslationError(
                "a captured attribute has an incomplete or invalid linkage")
        observed[name] = (location, components)
    return observed

def _recorded_translation(program: dict) -> tuple[dict, dict] | None:
    """One live Metal program's captured translation identity, or none.

    The workload stores the derived executable interface for programs emitted
    from a live Metal translation variant. The offline translator verifies its
    own deterministic derivation against this retained identity; a missing or
    contradictory identity is refused rather than silently replaced.
    """
    translation = program.get("translation")
    if translation is None:
        return None
    if (not isinstance(translation, dict) or
            set(translation) != {"attributes", "samplers"}):
        raise TranslationError(
            "a live Metal program has an incomplete translation identity")
    if not isinstance(translation["attributes"], list):
        raise TranslationError(
            "a live Metal program has an invalid translation attribute list")
    attributes: dict[str, tuple[int, int]] = {}
    for item in translation["attributes"]:
        if (not isinstance(item, dict) or set(item) != {"name", "location", "components"} or
                not isinstance(item["name"], str) or not item["name"] or
                item["name"] in attributes or
                type(item["location"]) is not int or not 0 <= item["location"] <= MAX_LOCATION or
                type(item["components"]) is not int or not 1 <= item["components"] <= 4):
            raise TranslationError(
                "a live Metal program has an invalid translation attribute")
        attributes[item["name"]] = (item["location"], item["components"])
    samplers: dict[str, tuple[int, bool]] = {}
    seen_units: set[int] = set()
    if not isinstance(translation["samplers"], list):
        raise TranslationError(
            "a live Metal program has an invalid translation sampler list")
    for item in translation["samplers"]:
        if (not isinstance(item, dict) or set(item) != {"name", "unit", "flip_v"} or
                not isinstance(item["name"], str) or not item["name"] or
                item["name"] in samplers or type(item["unit"]) is not int or
                not 0 <= item["unit"] <= MAX_SAMPLER_UNIT or
                type(item["flip_v"]) is not bool or item["unit"] in seen_units):
            raise TranslationError(
                "a live Metal program has an invalid translation sampler")
        samplers[item["name"]] = (item["unit"], item["flip_v"])
        seen_units.add(item["unit"])
    return attributes, samplers


def _validate_recorded_translation(program: dict, interface: tuple, *,
                                  required: bool = False) -> dict[str, bool]:
    """Check a captured translation identity against the derived interface.

    Returns the sampler orientation that translation must use. A missing
    identity is allowed for older captures unless the live contract requires
    it; any malformed or contradictory identity is refused.
    """
    attributes, samplers, _uniforms, flipped = interface
    recorded = _recorded_translation(program)
    if recorded is None:
        if required:
            raise TranslationError("a live Metal program lacks its translation identity")
        return flipped
    recorded_attributes, recorded_samplers = recorded
    if ({name: location for name, (location, _width) in attributes.items()} !=
            {name: location for name, (location, _width) in recorded_attributes.items()}):
        raise TranslationError(
            "the live Metal program attribute locations disagree with its captured draws")
    if ({name: unit for name, unit in samplers.items()} !=
            {name: unit for name, (unit, _flip) in recorded_samplers.items()}):
        raise TranslationError(
            "the live Metal program sampler units disagree with its captured draws")
    recorded_flipped = {name for name, (_unit, flip) in recorded_samplers.items() if flip}
    if recorded_flipped != flipped:
        raise TranslationError(
            "the live Metal program orientation disagrees with its captured target bindings")
    return recorded_flipped


def _program_interface(document: dict, operations: list[dict]) -> tuple:
    """One executable interface shared by every draw using a program."""
    if not operations:
        return None
    textures = {item["id"]: item for item in document.get("textures", [])}
    target_backed = {target["color_texture"] for target in document.get("targets", [])
                     if "color_texture" in target}
    attributes = samplers = uniforms = None
    orientation: dict[str, bool] = {}
    for operation in operations:
        current_attributes = _observed_attributes(operation.get("attributes", []))
        current_samplers = _observed(operation.get("samplers", []), "unit")
        current_uniforms = _observed_uniforms(operation.get("uniforms", []))
        current = (current_attributes, current_samplers, current_uniforms)
        if attributes is None:
            attributes, samplers, uniforms = current
        elif current != (attributes, samplers, uniforms):
            raise TranslationError(
                "draws sharing a program disagree on the captured executable "
                "interface")
        bindings = {}
        for binding in operation.get("texture_bindings", []):
            unit = binding.get("unit")
            texture = binding.get("texture")
            if type(unit) is not int or unit in bindings or not isinstance(texture, str):
                raise TranslationError(
                    "a captured texture binding is incomplete or duplicated")
            bindings[unit] = texture
        if set(bindings) != set(samplers.values()):
            raise TranslationError(
                "the captured texture bindings do not match the program's samplers")
        for name, unit in samplers.items():
            texture = bindings[unit]
            if texture not in textures:
                raise TranslationError(
                    f"sampler {name} binds an undeclared texture resource")
            backed = texture in target_backed
            if name in orientation and orientation[name] != backed:
                raise TranslationError(
                    f"sampler {name} switches between render-target and uploaded "
                    "texture origins, which the derived interface cannot express")
            orientation[name] = backed
    return (attributes, samplers, uniforms,
            {name for name, backed in orientation.items() if backed})

def _prepare(arguments: argparse.Namespace) -> dict:
    """Translate every used program once, including a one-draw workload."""
    destination = Path(arguments.out).expanduser().resolve()
    source = arguments.input.expanduser().resolve()
    if source == destination:
        raise TranslationError("the output directory must differ from the input")
    try:
        document = json.loads((source / "workload.json").read_text())
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError) as error:
        raise TranslationError(f"the workload input is unavailable: {error}") from error
    view = workload_view(document)
    programs = view.get("programs")
    operations = view.get("operations")
    if not isinstance(programs, list) or not isinstance(operations, list):
        raise TranslationError("a workload has no program or operation table")
    indices = {}
    for index, program in enumerate(programs):
        identifier = program.get("id") if isinstance(program, dict) else None
        if (not isinstance(identifier, str) or not identifier or
                identifier in indices):
            raise TranslationError("a program identity is missing or duplicated")
        indices[identifier] = index
    by_program: dict[int, list[dict]] = {index: [] for index in range(len(programs))}
    for operation in operations:
        if not isinstance(operation, dict):
            raise TranslationError("an operation is not an object")
        if operation.get("kind") != "draw":
            continue
        identifier = operation.get("program")
        if not isinstance(identifier, str) or identifier not in indices:
            raise TranslationError("a draw references an unknown program")
        by_program[indices[identifier]].append(operation)
    compilers = {"glslangValidator": arguments.glslang,
                 "spirv-cross": arguments.spirv_cross}
    destination = admit_output(destination)
    destination.mkdir(parents=True, exist_ok=True)
    source_context = artifacts.source(str(REPO_ROOT)) if artifacts else None
    entries = []
    for index, program in enumerate(programs):
        interface = _program_interface(view, by_program[index])
        if interface is None:
            continue
        attributes, samplers, uniforms, flipped = interface
        recorded = _recorded_translation(program)
        flipped = _validate_recorded_translation(program, interface)
        vertex = workload_resource(document, source, program["vertex"]["source"])
        fragment = workload_resource(document, source, program["fragment"]["source"])
        artifact = destination / f"program-{index}"
        report = translate_program(
            vertex, fragment,
            {name: location for name, (location, _width) in attributes.items()},
            samplers, artifact, compilers, uniforms, flipped,
            attribute_components={name: width
                                  for name, (_location, width) in attributes.items()},
            source_context=source_context)
        if recorded is not None:
            recorded_attributes, recorded_samplers = recorded
            expected_attributes = {
                name: {"location": location, "components": components}
                for name, (location, components) in recorded_attributes.items()}
            if report.get("attributes") != expected_attributes:
                raise TranslationError(
                    "the live Metal program attribute interface was not reproduced")
            report_samplers = {
                item["name"]: (item["unit"], bool(item.get("flip_v", False)))
                for item in report.get("samplers", [])}
            if report_samplers != recorded_samplers:
                raise TranslationError(
                    "the live Metal program sampler interface was not reproduced")
        entries.append({"program": index,
                        "artifact": f"program-{index}/program.json"})
    index_document = {"format_version": 1, "programs": entries,
                      "source": source_context}
    (destination / "program.json").write_text(
        json.dumps(index_document, indent=2, sort_keys=True) + "\n")
    return index_document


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
    except TranslatorUnavailable as refused:
        print(json.dumps({"status": "unavailable", "detail": str(refused)}))
        return 1
    except (TranslationError, EvidenceError, KeyError, TypeError, ValueError) as refused:
        print(f"translation refused: {refused}")
        return 2
    except OSError as error:
        print(json.dumps({"status": "unavailable", "detail": str(error)}))
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
