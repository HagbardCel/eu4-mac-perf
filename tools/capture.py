"""Capture preparation and raw-acquisition verification for one GL draw.

Operator-side only: validate a bounded request, retain executable and library
identity, establish a fresh output destination, and verify that a completed
acquisition retains every consumed resource and corresponds to its request.
This is raw-acquisition verification, not independent rendering qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from tools.evidence import EvidenceError, admit_output, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/arm64/libeu4-gl-capture.dylib"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
SELECTORS = {"caller_rva": (0, 2**63 - 1), "mode": (0, 0xFFFF),
             "first": (0, 0x7FFFFFFF), "count": (1, 0x7FFFFFFF),
             "expected_width": (1, 8192), "expected_height": (1, 8192)}
CONTINUITY_FIELDS = (
    "draw_framebuffer", "read_framebuffer", "draw_buffer", "read_buffer",
    "attachment_type", "attachment_level", "attachment_name", "format", "width",
    "height", "samples", "depth_type", "stencil_type", "framebuffer_status",
    "context",
)
STATE_FIELDS = (
    "blend", "blend_src_rgb", "blend_dst_rgb", "blend_src_alpha",
    "blend_dst_alpha", "blend_eq_rgb", "blend_eq_alpha", "color_mask",
    "depth_test", "depth_func", "depth_write", "depth_range", "stencil_test",
    "stencil_func", "stencil_ref", "stencil_value_mask", "stencil_fail",
    "stencil_zfail", "stencil_zpass", "stencil_write_mask", "cull", "cull_mode",
    "front_face", "polygon_mode", "polygon_offset_fill",
    "polygon_offset_factor", "polygon_offset_units", "alpha_test", "alpha_func",
    "alpha_ref", "scissor", "scissor_box", "viewport", "dither", "multisample",
    "framebuffer_srgb", "logic_op", "logic_mode",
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
    for name, value in (("caller_rva", caller_rva), ("mode", mode), ("first", first),
                        ("count", count), ("expected_width", expected_width),
                        ("expected_height", expected_height)):
        if value is not None:
            low, high = SELECTORS[name]
            selection[name] = _bounded(name, value, low, high)
    request = {
        "format": 1,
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
    tier = "synthetic"
    try:
        _verify_request(request, problems)
        _verify_observation(directory, request, observation, retained, problems)
        process = _mapping(observation.get("process"), "process", problems)
        if process.get("sha256") == pinned["sha256"]:
            tier = "original-eu4"
            if process.get("architecture") != "x86_64":
                problems.append("the pinned original must be observed as x86_64")
    except (KeyError, TypeError, ValueError, IndexError) as error:
        problems.append(f"malformed acquisition record: {type(error).__name__}: {error}")
    return {"ok": not problems, "status": observation.get("status"),
            "evidence_tier": tier,
            "artifacts": len(observation.get("artifacts", []))
            if isinstance(observation.get("artifacts"), list) else 0,
            "problems": problems}


def _verify_request(request: dict, problems: list[str]) -> None:
    if request.get("format") != 1 or not _integer(request.get("format")):
        problems.append("the request format is not supported")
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
    for key, value in selection.items():
        if key not in SELECTORS:
            problems.append(f"the request selector {key} is unknown")
        elif not _integer(value) or \
                not SELECTORS[key][0] <= value <= SELECTORS[key][1]:
            problems.append(f"the request selector {key} is malformed")


def _verify_observation(directory: Path, request: dict, observation: dict,
                        retained: str, problems: list[str]) -> None:
    if observation.get("request_sha256") != retained:
        problems.append("the observation is not bound to the retained request")
    if observation.get("status") != "complete":
        problems.append(f"status is {observation.get('status')!r}: "
                        f"{observation.get('reason', '')}")
    counter = observation.get("submission_count")
    if not _integer(counter) or counter != 1:
        problems.append("the transaction does not record exactly one submission")
    process = _mapping(observation.get("process"), "process", problems)
    for role, key in (("executable", "sha256"), ("library", "library_sha256")):
        entry = _mapping(request.get(role), f"request {role}", problems)
        if process.get(key) != entry.get("sha256"):
            problems.append(f"the observed {role} is not the requested {role}")
    if not isinstance(process.get("architecture"), str) or \
            not isinstance(process.get("macos_build"), str) or \
            not process.get("macos_build"):
        problems.append("the process provenance is incomplete")
    selection = request.get("selection") or {}
    if "caller_rva" in selection and _integer(selection["caller_rva"]):
        if process.get("caller_rva") != f"0x{selection['caller_rva']:x}":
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
    if before_continuity.get("context") in (None, "", "0x0"):
        problems.append("the context witness is invalid")
    if not _integer(before_continuity.get("attachment_name")) or \
            before_continuity.get("attachment_name") == 0:
        problems.append("the attachment witness is invalid")
    if before_continuity.get("framebuffer_status") != 0x8CD5:
        problems.append("the observed framebuffer is not complete")
    if before_continuity.get("format") != 0x8058:
        problems.append("the observed target is not RGBA8")
    if before_continuity.get("attachment_level") != 0:
        problems.append("the observed attachment level is not zero")
    if not _integer(before_continuity.get("samples")) or \
            before_continuity["samples"] > 1:
        problems.append("the observed target is multisampled")
    if before_continuity.get("depth_type") != 0 or \
            before_continuity.get("stencil_type") != 0:
        problems.append("the observed target has a depth or stencil attachment")
    width = before_continuity.get("width")
    height = before_continuity.get("height")
    if not _integer(width) or not _integer(height) or width < 1 or height < 1:
        problems.append("the observed attachment has no usable extent")
        width = height = 0
    for key, value in (("expected_width", width), ("expected_height", height)):
        if key in selection and selection[key] != value:
            problems.append(f"the observed {key} does not satisfy the request")

    draw = _mapping(before.get("draw"), "draw", problems)
    for key in ("mode", "first", "count"):
        if not _integer(draw.get(key)):
            problems.append(f"the observed draw has no valid {key}")
        elif key in selection and selection[key] != draw[key]:
            problems.append(f"the observed {key} does not satisfy the request")

    state = _mapping(before.get("state"), "state", problems)
    for field in STATE_FIELDS:
        if field not in state:
            problems.append(f"the effective state has no {field}")
    if not isinstance(state.get("color_mask"), list) or \
            len(state.get("color_mask")) != 4 or \
            not all(_integer(item) and item in (0, 1) for item in state["color_mask"]):
        problems.append("the colour mask is malformed")
    if not isinstance(state.get("depth_range"), list) or \
            len(state.get("depth_range")) != 2 or \
            not all(_number(item) for item in state["depth_range"]):
        problems.append("the depth range is malformed")
    target_record = _mapping(before.get("target"), "target", problems)
    if target_record.get("width") != width or target_record.get("height") != height:
        problems.append("the target declaration disagrees with the attachment")
    color_bits = target_record.get("color_bits")
    if not isinstance(color_bits, list) or len(color_bits) != 4 or \
            not all(_integer(item) and 0 <= item <= 32 for item in color_bits):
        problems.append("the attachment colour precision is malformed")

    resources = _mapping(before.get("resources"), "resources", problems)
    for identity, record in resources.items():
        record = _mapping(record, f"resource {identity}", problems)
        if not _integer(record.get("bytes")) or record["bytes"] < 1:
            problems.append(f"resource {identity} has no byte extent")
        if not _digest(record.get("sha256")):
            problems.append(f"resource {identity} has no valid identity")
    counts = _mapping(before.get("counts"), "counts", problems)
    attributes = _mapping(before.get("attributes"), "attributes", problems)
    uniforms = _mapping(before.get("uniforms"), "uniforms", problems)
    samplers = _mapping(before.get("samplers"), "samplers", problems)
    if not _integer(counts.get("attributes")) or \
            counts["attributes"] != len(attributes):
        problems.append("the attribute observation count does not match")
    if not _integer(counts.get("uniforms")) or \
            counts["uniforms"] != len(uniforms) + len(samplers):
        problems.append("the uniform observation count does not match")
    for identity in ("shader-vertex", "shader-fragment"):
        if identity not in resources:
            problems.append(f"the {identity} resource is missing")
    for name, attribute in attributes.items():
        attribute = _mapping(attribute, f"attribute {name}", problems)
        if attribute.get("buffer") not in resources:
            problems.append(f"attribute {name} has no retained buffer")
        if not _integer(attribute.get("components")) or \
                not 1 <= attribute["components"] <= 4:
            problems.append(f"attribute {name} has malformed components")
    for name, uniform in uniforms.items():
        uniform = _mapping(uniform, f"uniform {name}", problems)
        identity = uniform.get("resource")
        if identity not in resources:
            problems.append(f"uniform {name} has no retained payload")
            continue
        if not _integer(uniform.get("components")) or \
                not 1 <= uniform["components"] <= 4 or \
                not _integer(uniform.get("elements")) or uniform["elements"] < 1:
            problems.append(f"uniform {name} has malformed dimensions")
            continue
        extent = uniform["components"] * uniform["elements"] * 4
        if resources[identity]["bytes"] != extent:
            problems.append(f"uniform {name} has the wrong payload extent")
    textures = _mapping(before.get("textures"), "textures", problems)
    bindings = _mapping(before.get("texture_bindings"), "texture bindings",
                        problems)
    used = set()
    units = set()
    for unit, binding in bindings.items():
        binding = _mapping(binding, f"texture binding {unit}", problems)
        identity = binding.get("texture")
        sampler = _mapping(binding.get("sampler"), "sampler state", problems)
        if identity not in textures or identity not in resources:
            problems.append(f"texture binding {unit} has no retained texture")
            continue
        texture = _mapping(textures[identity], f"texture {identity}", problems)
        if texture.get("width") != texture.get("height"):
            pass
        if not _integer(texture.get("width")) or texture["width"] < 1 or \
                not _integer(texture.get("height")) or texture["height"] < 1:
            problems.append(f"texture {identity} has a malformed extent")
            continue
        if texture.get("internal_format") != 0x8058:
            problems.append(f"texture {identity} is not RGBA8")
        if texture.get("row_stride") != texture["width"] * 4:
            problems.append(f"texture {identity} has an inconsistent row stride")
        if resources[identity]["bytes"] != texture["row_stride"] * texture["height"]:
            problems.append(f"texture {identity} has the wrong payload extent")
        if not _number(sampler.get("wrap_r")):
            problems.append(f"texture binding {unit} has no wrap_r state")
        used.add(identity)
        units.add(unit)
    if used != set(textures):
        problems.append("a texture resource is not referenced by a binding")
    for name, unit in samplers.items():
        if not _integer(unit) or str(unit) not in bindings:
            problems.append(f"sampler {name} has no texture binding")
    for name, record in uniforms.items():
        if isinstance(record, dict) and "unit" in record:
            problems.append(f"uniform {name} is a duplicated sampler projection")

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
    required = {
        "observed-0-restore.bgra": (None, width * height * 4 if width and height else None),
        "observed-0-post.bgra": (None, width * height * 4 if width and height else None),
        "observed-context.txt": (None, None),
    }
    for identity, record in resources.items():
        required[f"blobs/{identity}.bin"] = (record.get("sha256"),
                                             record.get("bytes"))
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
            problems.append(f"artifact {relative} is not bound to the resource table")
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
