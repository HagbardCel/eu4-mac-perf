"""Capture preparation and raw-acquisition verification for one GL draw.

Operator-side only: validate a bounded request, retain executable and library
identity, establish a fresh output destination, and verify that a completed
acquisition retains every consumed resource and corresponds to its request.
This is raw-acquisition verification, not independent rendering qualification.

The canonical target identity is read from docs/knowledge/target.json; no
digest is duplicated here. The injected library receives only the path of the
prepared request through its subprocess environment.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from tools.evidence import EvidenceError, admit_output, sha256_bytes, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/arm64/libeu4-gl-capture.dylib"
SELECTORS = ("caller_rva", "mode", "first", "count", "expected_width",
             "expected_height")


class CaptureError(RuntimeError):
    """The capture request or its completed artifacts are not admissible."""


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


def _problem(problems: list[str], message: str) -> None:
    problems.append(message)


def _expect_mapping(value, name: str, problems: list[str]) -> dict:
    if not isinstance(value, dict):
        _problem(problems, f"{name} is missing or malformed")
        return {}
    return value


def _required_artifacts(before: dict, problems: list[str]) -> dict[str, str]:
    """Deterministic payload references derived from the observed resources."""
    required: dict[str, str] = {
        "observed-0-restore.bgra": None,
        "observed-0-post.bgra": None,
        "observed-context.txt": None,
    }
    shaders = _expect_mapping(before.get("shader_sha256"), "shader identities",
                              problems)
    required["blobs/shader-vertex.bin"] = shaders.get("vertex")
    required["blobs/shader-fragment.bin"] = shaders.get("pixel")
    attributes = _expect_mapping(before.get("attributes"), "attributes", problems)
    for name, record in attributes.items():
        if not isinstance(record, dict):
            _problem(problems, f"attribute {name} is malformed")
            continue
        buffer = record.get("buffer")
        if not isinstance(buffer, int) or isinstance(buffer, bool) or buffer < 1:
            _problem(problems, f"attribute {name} has no buffer observation")
            continue
        required[f"blobs/buffer-{buffer - 1}.bin"] = record.get("sha256")
    uniforms = _expect_mapping(before.get("uniforms"), "uniforms", problems)
    for name, record in uniforms.items():
        if not isinstance(record, dict):
            _problem(problems, f"uniform {name} is malformed")
            continue
        if "unit" in record:
            unit = record.get("unit")
            if not isinstance(unit, int):
                _problem(problems, f"sampler {name} has no unit")
                continue
            required[f"blobs/texture-{unit}.bin"] = record.get("sha256")
        else:
            required[f"blobs/uniform-{name}.bin"] = record.get("sha256")
    return {path: digest for path, digest in required.items()}


def verify(directory: Path | str) -> dict:
    """Validate one completed raw acquisition against its own request."""
    directory = Path(directory).resolve()
    problems: list[str] = []
    try:
        request = load_request(directory)
        retained_sha = request_sha256(directory)
        observation = json.loads((directory / "observation.json").read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaptureError(f"capture evidence is unreadable: {error}") from error
    if not isinstance(request, dict) or not isinstance(observation, dict):
        raise CaptureError("capture evidence is not an object")
    pinned = target()
    process = _expect_mapping(observation.get("process"), "process", problems)
    executable = _expect_mapping(request.get("executable"), "request executable",
                                 problems)
    library = _expect_mapping(request.get("library"), "request library", problems)
    selection = _expect_mapping(request.get("selection"), "request selection",
                                problems)
    if observation.get("request_sha256") != retained_sha:
        _problem(problems, "the observation is not bound to the retained request")
    if process.get("sha256") != executable.get("sha256"):
        _problem(problems, "the observed executable is not the requested executable")
    if process.get("library_sha256") != library.get("sha256"):
        _problem(problems, "the observed library is not the requested library")
    for role, entry in (("executable", executable), ("library", library)):
        path = Path(entry.get("path", ""))
        if not path.is_file() or sha256_file(path) != entry.get("sha256"):
            _problem(problems, f"the requested {role} does not match its retained digest")
    observed_digest = process.get("sha256")
    evidence_tier = ("original-eu4" if observed_digest == pinned["sha256"]
                     else "synthetic")
    if evidence_tier == "original-eu4" and process.get("architecture") != "x86_64":
        _problem(problems, "the pinned original executable must be observed as x86_64")
    if observation.get("status") != "complete":
        _problem(problems, f"status is {observation.get('status')!r}: "
                           f"{observation.get('reason', '')}")
    if observation.get("submission_count") != 1:
        _problem(problems, "the transaction does not record exactly one submission")
    draw = _expect_mapping(observation.get("draw"), "draw", problems)
    for key, expected in (("mode", selection.get("mode")),
                          ("first", selection.get("first")),
                          ("count", selection.get("count"))):
        if expected is not None and draw.get(key) != expected:
            _problem(problems, f"the observed {key} does not satisfy the request")
    if selection.get("caller_rva") is not None:
        expected = selection["caller_rva"]
        if process.get("caller_rva") != f"0x{expected:x}":
            _problem(problems, "the observed caller does not satisfy the request")
    before = _expect_mapping(observation.get("before"), "before observation",
                             problems)
    after = _expect_mapping(observation.get("after"), "after observation", problems)
    before_attachments = _expect_mapping(before.get("attachments"),
                                         "before attachments", problems)
    after_attachments = _expect_mapping(after.get("attachments"),
                                        "after attachments", problems)
    width = before_attachments.get("width")
    height = before_attachments.get("height")
    if not isinstance(width, int) or not isinstance(height, int) or width < 1 or height < 1:
        _problem(problems, "the observed attachment has no usable extent")
        width = height = 0
    for key in ("expected_width", "expected_height"):
        expected = selection.get(key)
        observed = width if key == "expected_width" else height
        if expected is not None and observed != expected:
            _problem(problems, f"the observed {key} does not satisfy the request")
    attachment_fields = ("color_type", "color_level", "depth_type", "stencil_type",
                         "format", "width", "height", "samples")
    for field in attachment_fields:
        if before_attachments.get(field) != after_attachments.get(field):
            _problem(problems, f"attachment continuity failed on {field}")
    for field in ("draw_framebuffer", "read_framebuffer", "draw_buffer",
                  "read_buffer"):
        if before.get(field) != after.get(field):
            _problem(problems, f"framebuffer continuity failed on {field}")
    if not isinstance(observation.get("continuity"), dict) or \
            not observation["continuity"].get("established"):
        _problem(problems, "attachment continuity was not established")
    state_fields = ("blend_src_rgb", "blend_dst_rgb", "blend_src_alpha",
                    "blend_dst_alpha", "blend_eq_rgb", "blend_eq_alpha",
                    "depth_func", "depth_write", "stencil_func", "stencil_ref",
                    "stencil_value_mask", "stencil_fail", "stencil_zfail",
                    "stencil_zpass", "stencil_write_mask",
                    "polygon_offset_factor", "polygon_offset_units",
                    "alpha_func", "alpha_ref")
    for field in state_fields:
        if not isinstance(before.get(field), (int, float)):
            _problem(problems, f"the effective state has no {field}")
    color_bits = before.get("color_bits")
    if not isinstance(color_bits, list) or len(color_bits) != 4:
        _problem(problems, "the attachment colour precision is missing")
    wrap_r = before.get("texture_wrap_r")
    if not isinstance(wrap_r, dict):
        _problem(problems, "texture wrap state is missing")
        wrap_r = {}
    for name, record in _expect_mapping(before.get("uniforms"), "uniforms",
                                        problems).items():
        if isinstance(record, dict) and "unit" in record:
            if str(record["unit"]) not in wrap_r:
                _problem(problems, f"sampler {name} has no wrap_r observation")

    required = _required_artifacts(before, problems)
    artifacts = observation.get("artifacts")
    if not isinstance(artifacts, list):
        _problem(problems, "no retained artifacts are declared")
        artifacts = []
    declared: dict[str, dict] = {}
    for artifact in artifacts:
        if not isinstance(artifact, dict) or not isinstance(artifact.get("path"), str):
            _problem(problems, "an artifact has no relative path")
            continue
        relative = artifact["path"]
        if relative in declared:
            _problem(problems, f"artifact {relative} is declared twice")
            continue
        declared[relative] = artifact
    if set(declared) != set(required):
        missing = sorted(set(required) - set(declared))
        extra = sorted(set(declared) - set(required))
        if missing:
            _problem(problems, "required artifacts are missing: " +
                     ", ".join(missing))
        if extra:
            _problem(problems, "unexpected artifacts are declared: " +
                     ", ".join(extra))
    for relative, digest in required.items():
        artifact = declared.get(relative)
        if artifact is None:
            continue
        candidate = (directory / relative).resolve()
        if directory not in candidate.parents:
            _problem(problems, f"artifact {relative} escapes the capture directory")
            continue
        if not candidate.is_file():
            _problem(problems, f"artifact {relative} is missing")
            continue
        if digest is not None and artifact.get("sha256") != digest:
            _problem(problems, f"artifact {relative} is not bound to the observation")
        if artifact.get("bytes") != candidate.stat().st_size:
            _problem(problems, f"artifact {relative} has an unexpected size")
        if sha256_file(candidate) != artifact.get("sha256"):
            _problem(problems, f"artifact {relative} does not match its digest")
    for name, limit in (("observed-0-restore.bgra", 0),
                        ("observed-0-post.bgra", 0)):
        artifact = declared.get(name)
        if artifact is not None and width and height and \
                artifact.get("bytes") != width * height * 4:
            _problem(problems, f"{name} is not a {width}x{height} BGRA image")
    return {"ok": not problems, "status": observation.get("status"),
            "evidence_tier": evidence_tier,
            "artifacts": len(artifacts), "problems": problems}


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
