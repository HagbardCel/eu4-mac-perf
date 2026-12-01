"""Capture preparation and raw-acquisition verification for one GL draw.

Operator-side only: validate a bounded request, retain executable and library
identity, establish a fresh output destination, and verify that a completed
acquisition retains every consumed resource and corresponds to its request.
This is raw-acquisition verification, not independent rendering qualification.

The canonical target identity is read from docs/knowledge/target.json. The
injected library receives only the path of the prepared request.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from tools.evidence import EvidenceError, admit_output, sha256_bytes, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/arm64/libeu4-gl-capture.dylib"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
STATE_FIELDS = (
    "blend", "blend_src_rgb", "blend_dst_rgb", "blend_src_alpha",
    "blend_dst_alpha", "blend_eq_rgb", "blend_eq_alpha", "depth_test",
    "depth_func", "depth_write", "depth_range", "stencil_test", "stencil_func",
    "stencil_ref", "stencil_value_mask", "stencil_fail", "stencil_zfail",
    "stencil_zpass", "stencil_write_mask", "polygon_offset_factor",
    "polygon_offset_units", "alpha_func", "alpha_ref",
)
CONTINUITY_FIELDS = (
    "draw_framebuffer", "read_framebuffer", "draw_buffer", "read_buffer",
    "attachment_type", "attachment_level", "attachment_name", "format", "width",
    "height", "samples", "depth_type", "stencil_type", "framebuffer_status",
)


class CaptureError(RuntimeError):
    """The capture request is not admissible."""


def target() -> dict:
    return json.loads(TARGET_PATH.read_text())


def _bounded(name: str, value: int, low: int, high: int) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise CaptureError(f"{name} {value!r} is outside [{low}, {high}]")
    return value


def prepare(out: Path | str, *, executable: Path | str | None = None,
            library: Path | str | None = None, caller_rva: int | None = None,
            mode: int | None = None, first: int | None = None,
            count: int | None = None, expected_width: int | None = None,
            expected_height: int | None = None,
            require_target: bool = False) -> dict:
    """Validate one bounded request and write its retained identity."""
    destination = admit_output(out)
    pinned = target()
    binary = Path(executable or pinned["default_executable"]).expanduser().resolve()
    if not binary.is_file():
        raise CaptureError(f"executable {binary} is not a file")
    interposer = Path(library or DEFAULT_LIBRARY).expanduser().resolve()
    if not interposer.is_file():
        raise CaptureError(f"interception library {interposer} is not a file")
    executable_digest = sha256_file(binary)
    if require_target and executable_digest != pinned["sha256"]:
        raise CaptureError(f"executable {binary} is not the pinned {pinned['target']}")
    selection: dict[str, int] = {}
    for name, value, low, high in (
            ("caller_rva", caller_rva, 0, 0xFFFFFFFFFFFFFFFF),
            ("mode", mode, 0, 0xFFFF),
            ("first", first, 0, 0x7FFFFFFF),
            ("count", count, 1, 0x7FFFFFFF),
            ("expected_width", expected_width, 1, 8192),
            ("expected_height", expected_height, 1, 8192)):
        if value is not None:
            selection[name] = _bounded(name, value, low, high)
    request = {
        "format": 1,
        "directory": str(destination),
        "executable": {"path": str(binary), "sha256": executable_digest},
        "library": {"path": str(interposer), "sha256": sha256_file(interposer)},
        "selection": selection,
    }
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "blobs").mkdir()
    with (destination / "request.json").open("x") as file:
        file.write(json.dumps(request, indent=2, sort_keys=True) + "\n")
    return request


def load_request(directory: Path | str) -> dict:
    return json.loads((Path(directory) / "request.json").read_text())


def request_sha256(directory: Path | str) -> str:
    return sha256_file(Path(directory) / "request.json")


def runtime_environment(directory: Path | str) -> dict:
    """The prepared request plus Darwin's injection mechanism."""
    request = load_request(directory)
    return {"DYLD_INSERT_LIBRARIES": request["library"]["path"],
            "EU4_GL_CAPTURE_REQUEST":
                str((Path(directory) / "request.json").resolve())}


def _integer(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _digest(value) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _mapping(value, name: str, problems: list[str]) -> dict:
    if not isinstance(value, dict):
        problems.append(f"{name} is missing or malformed")
        return {}
    return value


def verify(directory: Path | str) -> dict:
    """Validate one completed raw acquisition against its own request."""
    directory = Path(directory).resolve()
    problems: list[str] = []
    try:
        request = load_request(directory)
        retained = request_sha256(directory)
        observation = json.loads((directory / "observation.json").read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaptureError(f"capture evidence is unreadable: {error}") from error
    if not isinstance(request, dict) or not isinstance(observation, dict):
        raise CaptureError("capture evidence is not an object")
    pinned = target()
    evidence_tier = "synthetic"
    try:
        _verify_request(directory, request, retained, problems)
        _verify_observation(directory, request, observation, retained, problems)
        process = _mapping(observation.get("process"), "process", problems)
        if process.get("sha256") == pinned["sha256"]:
            evidence_tier = "original-eu4"
            if process.get("architecture") != "x86_64":
                problems.append("the pinned original must be observed as x86_64")
    except (KeyError, TypeError, ValueError, IndexError) as error:
        problems.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    return {"ok": not problems, "status": observation.get("status"),
            "evidence_tier": evidence_tier,
            "artifacts": len(observation.get("artifacts", []))
            if isinstance(observation.get("artifacts"), list) else 0,
            "problems": problems}


def _verify_request(directory: Path, request: dict, retained: str,
                    problems: list[str]) -> None:
    if request.get("format") != 1:
        problems.append("the request format is not supported")
    if not isinstance(request.get("directory"), str) or \
            Path(request["directory"]).resolve() != directory:
        problems.append("the request names a different acquisition directory")
    for role in ("executable", "library"):
        entry = _mapping(request.get(role), f"request {role}", problems)
        path = entry.get("path")
        digest = entry.get("sha256")
        if not isinstance(path, str) or not path or not _digest(digest):
            problems.append(f"the request {role} identity is malformed")
            continue
        try:
            actual = sha256_file(Path(path))
        except OSError:
            actual = None
        if actual != digest:
            problems.append(f"the requested {role} does not match its retained digest")
    selection = _mapping(request.get("selection"), "request selection", problems)
    domains = {"caller_rva": (0, 2**64 - 1), "mode": (0, 0xFFFF),
               "first": (0, 0x7FFFFFFF), "count": (1, 0x7FFFFFFF),
               "expected_width": (1, 8192), "expected_height": (1, 8192)}
    for key, value in selection.items():
        if key not in domains or not _integer(value) or \
                not domains[key][0] <= value <= domains[key][1]:
            problems.append(f"the request selector {key} is malformed")


def _verify_observation(directory: Path, request: dict, observation: dict,
                        retained: str, problems: list[str]) -> None:
    if observation.get("request_sha256") != retained:
        problems.append("the observation is not bound to the retained request")
    if observation.get("status") != "complete":
        problems.append(f"status is {observation.get('status')!r}: "
                        f"{observation.get('reason', '')}")
    if observation.get("submission_count") != 1:
        problems.append("the transaction does not record exactly one submission")
    process = _mapping(observation.get("process"), "process", problems)
    for role in ("executable", "library"):
        entry = _mapping(request.get(role), f"request {role}", problems)
        if process.get("sha256" if role == "executable" else "library_sha256") != \
                entry.get("sha256"):
            problems.append(f"the observed {role} is not the requested {role}")
    if not isinstance(process.get("architecture"), str) or \
            not isinstance(process.get("macos_build"), str) or \
            not process.get("macos_build"):
        problems.append("the process provenance is incomplete")
    selection = request.get("selection") or {}
    draw = _mapping(observation.get("draw"), "draw", problems)
    for key in ("mode", "first", "count"):
        if key in selection and (not _integer(draw.get(key)) or
                                 draw.get(key) != selection[key]):
            problems.append(f"the observed {key} does not satisfy the request")
    if "caller_rva" in selection:
        expected = selection["caller_rva"]
        if not _integer(expected) or \
                process.get("caller_rva") != f"0x{expected:x}":
            problems.append("the observed caller does not satisfy the request")

    before = _mapping(observation.get("before"), "before observation", problems)
    after = _mapping(observation.get("after"), "after observation", problems)
    before_continuity = _mapping(before.get("continuity"),
                                 "before continuity", problems)
    for field in CONTINUITY_FIELDS:
        if field not in before_continuity or field not in after:
            problems.append(f"continuity field {field} is missing")
        elif before_continuity[field] != after[field]:
            problems.append(f"continuity failed on {field}")
    if before_continuity.get("context") != after.get("context"):
        problems.append("continuity failed on the context witness")

    width = before_continuity.get("width")
    height = before_continuity.get("height")
    if not _integer(width) or not _integer(height) or width < 1 or height < 1:
        problems.append("the observed attachment has no usable extent")
        width = height = 0
    for key, value in (("expected_width", width), ("expected_height", height)):
        if key in selection and selection[key] != value:
            problems.append(f"the observed {key} does not satisfy the request")
    boolean_fields = {"blend", "depth_test", "depth_write", "stencil_test"}
    for field in STATE_FIELDS:
        value = before.get(field)
        if field == "depth_range":
            valid = isinstance(value, list) and len(value) == 2 and \
                all(_number(item) for item in value)
        elif field in boolean_fields:
            valid = isinstance(value, bool) or (_integer(value) and value in (0, 1))
        else:
            valid = _number(value)
        if not valid:
            problems.append(f"the effective state has no valid {field}")
    color_bits = before.get("color_bits")
    if not isinstance(color_bits, list) or len(color_bits) != 4 or \
            not all(_integer(value) and 0 <= value <= 32 for value in color_bits):
        problems.append("the attachment colour precision is malformed")

    shaders = _mapping(before.get("shader_sha256"), "shader identities", problems)
    required: dict[str, tuple[str | None, int | None]] = {
        "observed-0-restore.bgra": (None, width * height * 4 if width and height else None),
        "observed-0-post.bgra": (None, width * height * 4 if width and height else None),
        "observed-context.txt": (None, None),
        "blobs/shader-vertex.bin": (shaders.get("vertex"), None),
        "blobs/shader-fragment.bin": (shaders.get("pixel"), None),
    }
    for stage, digest in (("vertex", shaders.get("vertex")),
                          ("pixel", shaders.get("pixel"))):
        if not _digest(digest):
            problems.append(f"the {stage} shader has no valid identity")

    attributes = _mapping(before.get("attributes"), "attributes", problems)
    active_attributes = before.get("active_attributes")
    if not _integer(active_attributes) or len(attributes) != active_attributes:
        problems.append("the attribute observation count does not match the active count")
    sizes = _mapping(before.get("buffer_sizes"), "buffer sizes", problems)
    for name, record in attributes.items():
        record = _mapping(record, f"attribute {name}", problems)
        buffer = record.get("buffer")
        digest = record.get("sha256")
        if not _integer(buffer) or buffer < 1 or not _digest(digest):
            problems.append(f"attribute {name} has no valid buffer reference")
            continue
        size = sizes.get(str(buffer - 1))
        if not _integer(size) or size < 1:
            problems.append(f"attribute {name} has no buffer extent")
        required[f"blobs/buffer-{buffer - 1}.bin"] = (digest, size)

    resources = before.get("texture_resources")
    bindings = before.get("texture_bindings")
    if not isinstance(resources, list) or not isinstance(bindings, list):
        problems.append("texture resources or bindings are missing")
        resources, bindings = [], []
    by_index = {}
    for resource in resources:
        resource = _mapping(resource, "texture resource", problems)
        index = resource.get("index")
        digest = resource.get("sha256")
        extent = None
        if _integer(resource.get("row_stride")) and _integer(resource.get("height")):
            extent = resource["row_stride"] * resource["height"]
        if not _integer(index) or index in by_index or not _digest(digest) or \
                not _integer(extent) or extent < 1:
            problems.append("a texture resource is malformed")
            continue
        by_index[index] = extents = (digest, extent)
        required[f"blobs/texture-{index}.bin"] = extents
    used = set()
    units = set()
    for binding in bindings:
        binding = _mapping(binding, "texture binding", problems)
        unit = binding.get("unit")
        index = binding.get("texture_index")
        sampler = _mapping(binding.get("sampler"), "sampler state", problems)
        if not _integer(unit) or unit in units or not _integer(index) or \
                index not in by_index or not _number(sampler.get("wrap_r")):
            problems.append("a texture binding is malformed")
            continue
        units.add(unit)
        used.add(index)
    if set(by_index) != used:
        problems.append("a texture resource is not referenced by a binding")

    uniforms = _mapping(before.get("uniforms"), "uniforms", problems)
    active_uniforms = before.get("active_uniforms")
    if not _integer(active_uniforms) or len(uniforms) != active_uniforms:
        problems.append("the uniform observation count does not match the active count")
    for name, record in uniforms.items():
        record = _mapping(record, f"uniform {name}", problems)
        digest = record.get("sha256")
        if not _digest(digest):
            problems.append(f"uniform {name} has no valid identity")
            continue
        if "unit" in record:
            if record.get("unit") not in units:
                problems.append(f"sampler {name} has no texture binding")
            continue
        components = record.get("components")
        elements = record.get("elements")
        if not _integer(components) or not 1 <= components <= 4 or \
                not _integer(elements) or elements < 1:
            problems.append(f"uniform {name} has malformed dimensions")
            continue
        required[f"blobs/uniform-{name}.bin"] = (digest, components * elements * 4)

    artifacts = observation.get("artifacts")
    if not isinstance(artifacts, list):
        problems.append("no retained artifacts are declared")
        artifacts = []
    declared = {}
    for artifact in artifacts:
        artifact = _mapping(artifact, "artifact", problems)
        relative = artifact.get("path")
        if not isinstance(relative, str) or not relative or relative in declared:
            problems.append("an artifact path is missing or duplicated")
            continue
        declared[relative] = artifact
    if set(declared) != set(required):
        missing = sorted(set(required) - set(declared))
        extra = sorted(set(declared) - set(required))
        if missing:
            problems.append("required artifacts are missing: " + ", ".join(missing))
        if extra:
            problems.append("unexpected artifacts are declared: " + ", ".join(extra))
    for relative, (digest, extent) in required.items():
        artifact = declared.get(relative)
        if artifact is None:
            continue
        candidate = (directory / relative).resolve()
        if directory not in candidate.parents:
            problems.append(f"artifact {relative} escapes the capture directory")
            continue
        if not candidate.is_file():
            problems.append(f"artifact {relative} is missing")
            continue
        if not _digest(artifact.get("sha256")):
            problems.append(f"artifact {relative} has no valid digest")
        elif digest is not None and artifact.get("sha256") != digest:
            problems.append(f"artifact {relative} is not bound to the observation")
        if sha256_file(candidate) != artifact.get("sha256"):
            problems.append(f"artifact {relative} does not match its digest")
        if artifact.get("bytes") != candidate.stat().st_size:
            problems.append(f"artifact {relative} has an unexpected size")
        if _integer(extent) and candidate.stat().st_size != extent:
            problems.append(f"artifact {relative} has the wrong semantic extent")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("prepare", help="write a bounded request")
    prepare_parser.add_argument("--out", required=True, type=Path)
    prepare_parser.add_argument("--executable", type=Path)
    prepare_parser.add_argument("--library", type=Path)
    prepare_parser.add_argument("--caller-rva", type=lambda text: int(text, 0))
    prepare_parser.add_argument("--mode", type=int)
    prepare_parser.add_argument("--first", type=int)
    prepare_parser.add_argument("--count", type=int)
    prepare_parser.add_argument("--expected-width", type=int)
    prepare_parser.add_argument("--expected-height", type=int)
    prepare_parser.add_argument("--require-target", action="store_true")
    verify_parser = commands.add_parser("verify", help="validate a completed capture")
    verify_parser.add_argument("--out", required=True, type=Path)
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "prepare":
            result = prepare(
                arguments.out, executable=arguments.executable,
                library=arguments.library, caller_rva=arguments.caller_rva,
                mode=arguments.mode, first=arguments.first, count=arguments.count,
                expected_width=arguments.expected_width,
                expected_height=arguments.expected_height,
                require_target=arguments.require_target)
        else:
            result = verify(arguments.out)
    except (CaptureError, EvidenceError) as refused:
        print(f"capture refused: {refused}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if arguments.command == "prepare" or result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
