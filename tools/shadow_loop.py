#!/usr/bin/env python3
"""Deterministic outer loop: build the candidate, shadow it against the original.

No agent takes part. The loop runs the configured situations in order while
they are clean and stops at the first discrepancy or incomplete run. Exit
status is 0 for clean coverage, 1 for a discrepancy and 2 otherwise.

    python3 -m tools.shadow_loop loop.json

loop.json names executable, capture_library, placement_library, isolate_library,
window_probe and candidate (the checkout to build), deadline_seconds and a list
of situations, each with name, duration_ms, max_bytes and limit_seconds (15..120)
and optionally continue_save and game_arguments. The launch needs the same
display isolation and settings as every live acquisition. A candidate checkout
that differs from this one in a harness source is refused before it is built.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

from tools import candidate as artifacts, capture, live_session, original_process, process
from tools.evidence import sha256_file

LIBRARY = Path(".build/x86_64/libeu4-gl-live.dylib")
TRUSTED = Path(__file__).resolve().parents[1]
# What observes and judges the candidate is compiled from its checkout, so it
# must equal the trusted one. Reconstructed bodies and engine rules may differ.
# eu4_gl_live.cpp holds those bodies and also installs and reports the hooks, so
# this does not cover installation: run a pinned, reviewed build.
HARNESS = ("CMakeLists.txt", "renderer/gl/context.h", "renderer/gl/drawable.*",
           "renderer/gl/readback.h", "renderer/engine/gfx_state_contract.h",
           "renderer/live/*shadow*", "renderer/live/gl_live_runtime.h",
           "renderer/live/gl_live_sites.h", "renderer/live/live_patch.*",
           "validation/scenario_host.mm", "tools/scenario.py", "tools/replay.py",
           "renderer/live/readable_range.h", "renderer/sha256.h",
           "tools/capture/*", "tools/process_identity.h")
# configuration key -> operator binding role
FILES = {"executable": "exe", "capture_library": "library",
         "placement_library": "placement", "isolate_library": "isolate",
         "window_probe": "window_probe"}
EXIT = {"clean_coverage": 0, "discrepancy": 1}


def load(path: Path) -> dict:
    """Read the loop configuration and refuse anything it does not name."""
    config = json.loads(path.read_text())
    required = {*FILES, "candidate", "situations", "deadline_seconds"}
    if set(config) != required or not config["situations"]:
        raise ValueError(f"the configuration requires exactly: {', '.join(sorted(required))}")
    for situation in config["situations"]:
        if not {"name", "duration_ms", "max_bytes", "limit_seconds"} <= set(situation) \
                <= {"name", "duration_ms", "max_bytes", "limit_seconds",
                    "continue_save", "game_arguments"}:
            raise ValueError("a situation names unknown or missing fields")
    return config


def check_harness(candidate: Path, trusted: Path = TRUSTED) -> None:
    """Refuse a candidate whose harness sources differ from the trusted ones."""
    names = {path.relative_to(root) for root in (trusted, candidate)
             for pattern in HARNESS for path in root.glob(pattern) if path.is_file()}
    changed = sorted(
        str(name) for name in names
        if not (trusted / name).is_file() or not (candidate / name).is_file()
        or (trusted / name).read_bytes() != (candidate / name).read_bytes())
    if changed:
        raise ValueError(f"the candidate changes the harness: {', '.join(changed)}")


def build(candidate: Path, deadline: float) -> None:
    for command in (["cmake", "-S", ".", "-B", ".build/x86_64", "-G", "Ninja",
                     "-DCMAKE_OSX_ARCHITECTURES=x86_64", "-DCMAKE_BUILD_TYPE=Release"],
                    ["cmake", "--build", ".build/x86_64", "--target", "eu4-gl-live"]):
        completed = process.run(command, cwd=candidate, timeout=deadline - time.time())
        if completed.returncode != 0:
            raise RuntimeError(f"the candidate build failed:\n{completed.stdout}{completed.stderr}")


def operator(config: dict, situation: dict, deadline: float) -> dict:
    candidate = Path(config["candidate"]).resolve()
    save = situation.get("continue_save")
    binding = live_session.capture_binding(
        deadline=deadline, limit=situation["limit_seconds"], workspace=candidate,
        files={role: Path(config[key]).resolve() for key, role in FILES.items()},
        mode="gl-shadow", game_arguments=situation.get("game_arguments", []),
        continue_save=None if save is None else Path(save).resolve())
    binding["candidateGl"] = {"path": str(candidate / LIBRARY),
                              "root": str(candidate / ".build"),
                              "workspace": str(candidate)}
    return binding


def run(config: dict, deadline: float, *,
        acquire=capture._acquire_direct) -> tuple[str, list[dict]]:
    """Return the loop outcome and one summary per started situation."""
    results: list[dict] = []
    for situation in config["situations"]:
        if deadline - time.time() < situation["limit_seconds"]:
            return "deadline", results
        result = acquire(
            operator(config, situation, deadline), "gl-shadow",
            selection={key: situation[key] for key in ("duration_ms", "max_bytes")})
        shadow = result.get("shadow") or {}
        outcome = shadow.get("outcome") if result.get("ok") else None
        outcome = outcome or "incomplete"
        results.append({"situation": situation["name"], "outcome": outcome,
                        "issue": shadow.get("issue"),
                        "problems": [*result.get("operational", {}).get("problems", []),
                                     *result.get("scientific", {}).get("problems", [])],
                        "evidence": result.get("acquisition")})
        if outcome != "clean_coverage":
            return outcome, results
    return "clean_coverage", results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("config", type=Path, help="JSON configuration of the loop")
    arguments = parser.parse_args(argv)
    try:
        config = load(arguments.config)
        pinned = json.loads(original_process.TARGET.read_text())["sha256"]
        if sha256_file(Path(config["executable"])) != pinned:
            raise ValueError("the executable is not the pinned original")
        live_session.require_settings()
        deadline = time.time() + config["deadline_seconds"]
        check_harness(Path(config["candidate"]).resolve())
        build(Path(config["candidate"]), deadline)
        outcome, results = run(config, deadline)
    except (OSError, ValueError, RuntimeError, artifacts.InspectionError,
            original_process.LaunchError, live_session.SessionError) as error:
        print(f"shadow_loop: {error}", file=sys.stderr)
        return 2
    print(json.dumps({"outcome": outcome, "situations": results}, indent=2))
    return EXIT.get(outcome, 2)


if __name__ == "__main__":
    raise SystemExit(main())
