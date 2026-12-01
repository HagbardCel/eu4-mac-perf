"""Capture preparation and verification for original GL draw acquisition.

Operator-side only: this module validates a bounded request, verifies the
selected executable and interception library, establishes a fresh output
destination, and validates completed observation artifacts. It does not launch
an application and it never writes into protected evidence.

The canonical target identity is read from docs/knowledge/target.json; no
digest is duplicated here. Runtime configuration is supplied to the injected
library through its subprocess environment.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from tools.evidence import EvidenceError, admit_output, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET_PATH = REPO_ROOT / "docs/knowledge/target.json"
DEFAULT_LIBRARY = REPO_ROOT / ".build/arm64/libeu4-gl-capture.dylib"

SELECTORS = {
    "caller_rva": ("EU4_GL_CAPTURE_CALLER_RVA", "0x%x"),
    "mode": ("EU4_GL_CAPTURE_MODE", "%d"),
    "first": ("EU4_GL_CAPTURE_FIRST", "%d"),
    "count": ("EU4_GL_CAPTURE_COUNT", "%d"),
    "width": ("EU4_GL_CAPTURE_WIDTH", "%d"),
    "height": ("EU4_GL_CAPTURE_HEIGHT", "%d"),
}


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
            count: int | None = None, width: int | None = None,
            height: int | None = None,
            require_target: bool = False) -> dict:
    """Validate one bounded capture request and write request.json."""
    destination = admit_output(out)
    pinned = target()
    binary = Path(executable or pinned["default_executable"]).expanduser().resolve()
    if not binary.is_file():
        raise CaptureError(f"executable {binary} is not a file")
    interposer = Path(library or DEFAULT_LIBRARY).expanduser().resolve()
    if not interposer.is_file():
        raise CaptureError(f"interception library {interposer} is not a file")
    digest = sha256_file(binary)
    original = digest == pinned["sha256"]
    if require_target and not original:
        raise CaptureError(
            f"executable {binary} is not the pinned target {pinned['target']}")
    selection: dict[str, int] = {}
    for name, value, low, high in (
            ("caller_rva", caller_rva, 0, 0xFFFFFFFFFFFFFFFF),
            ("mode", mode, 0, 0xFFFF),
            ("first", first, 0, 0x7FFFFFFF),
            ("count", count, 1, 0x7FFFFFFF),
            ("width", width, 1, 8192),
            ("height", height, 1, 8192)):
        if value is not None:
            selection[name] = _bounded(name, value, low, high)
    request = {
        "capture": {
            "directory": str(destination),
            "library": str(interposer),
            "executable": str(binary),
            "expected_executable_sha256": pinned["sha256"],
            "evidence_tier": "original-eu4" if original else "synthetic",
            "selection": selection,
        }
    }
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "request.json").open("x") as file:
        file.write(json.dumps(request, indent=2, sort_keys=True) + "\n")
    return request


def load_request(out: Path | str) -> dict:
    return json.loads((Path(out) / "request.json").read_text())


def runtime_environment(request: dict) -> dict:
    """The injected library's configuration, derived from request.json."""
    capture = request["capture"]
    environment = {
        "DYLD_INSERT_LIBRARIES": capture["library"],
        "EU4_GL_CAPTURE_DIR": capture["directory"],
        "EU4_GL_CAPTURE_EXPECTED_SHA256": capture["expected_executable_sha256"],
        "EU4_GL_CAPTURE_TIER": capture["evidence_tier"],
    }
    for name, value in capture.get("selection", {}).items():
        if name not in SELECTORS:
            raise CaptureError(f"unknown selector {name}")
        variable, template = SELECTORS[name]
        environment[variable] = template % value
    return environment


def verify(out: Path | str) -> dict:
    """Validate a completed observation directory against its own report."""
    directory = Path(out).resolve()
    path = directory / "observation.json"
    try:
        observation = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        raise CaptureError(f"observation.json is unreadable: {error}") from error
    if not isinstance(observation, dict):
        raise CaptureError("observation.json is not an object")
    problems: list[str] = []
    status = observation.get("status")
    if status != "complete":
        problems.append(f"status is {status!r}: {observation.get('reason', '')}")
    if observation.get("submission_count") != 1:
        problems.append("the transaction does not record exactly one submission")
    if not (observation.get("continuity") or {}).get("established"):
        problems.append("attachment continuity was not established")
    for phase in ("before", "after"):
        if not isinstance(observation.get(phase), dict):
            problems.append(f"the {phase} observation is missing")
    artifacts = observation.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        problems.append("no retained artifacts are declared")
        artifacts = []
    declared = set()
    for artifact in artifacts:
        relative = artifact.get("path") if isinstance(artifact, dict) else None
        if not isinstance(relative, str) or not relative:
            problems.append("an artifact has no relative path")
            continue
        candidate = (directory / relative).resolve()
        if directory not in candidate.parents:
            problems.append(f"artifact {relative} escapes the capture directory")
            continue
        declared.add(relative)
        if not candidate.is_file():
            problems.append(f"artifact {relative} is missing")
            continue
        if candidate.stat().st_size != artifact.get("bytes"):
            problems.append(f"artifact {relative} has an unexpected size")
        if sha256_file(candidate) != artifact.get("sha256"):
            problems.append(f"artifact {relative} does not match its hash")
    for required in ("observed-0-restore.bgra", "observed-0-post.bgra",
                     "observed-context.txt"):
        if required not in declared:
            problems.append(f"{required} is not a declared artifact")
    return {"ok": not problems, "status": status,
            "evidence_tier": observation.get("evidence_tier"),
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
    prepare_parser.add_argument("--width", type=int)
    prepare_parser.add_argument("--height", type=int)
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
                width=arguments.width, height=arguments.height,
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
