"""Bounded emulated-original function experimentation through the pinned project.

The complete observation is retained in an admitted candidate artifact; stdout
carries the bounded classification so a multi-region experiment cannot exceed a
tool result limit. The result remains emulated-original evidence, not native or
live observation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tools import candidate as artifacts, evidence, research


def summary(document: dict, artifact: dict) -> dict:
    """Project the admitted classification, dropping the bulky observations."""
    result = document.get("result")
    bounded = {key: document.get(key) for key in
               ("operation", "status", "evidence_tier", "detail", "source")}
    bounded["artifact"] = artifact
    bounded["diagnostic"] = True
    if isinstance(result, dict):
        bounded["result"] = {key: value for key, value in result.items()
                             if key not in ("regions", "initial_registers", "registers")}
        bounded["result"]["regions"] = len(result.get("regions") or [])
    return bounded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one bounded original-function emulation experiment.")
    parser.add_argument("--request", required=True, type=Path,
                        help="JSON request describing the declared experiment")
    parser.add_argument("--out", type=Path, required=True,
                        help="fresh directory for the complete observation")
    parser.add_argument("--timeout", type=float, default=180)
    arguments = parser.parse_args(argv)
    try:
        request = json.loads(arguments.request.read_text(encoding="utf-8"))
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError, ValueError) as exc:
        print(f"emulate: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(json.dumps({"status": "unavailable", "detail": str(exc)}))
        return 1
    document = {**research.emulate(request, timeout=arguments.timeout),
                "diagnostic": True,
                "source": artifacts.source(str(research.REPO_ROOT))}
    try:
        destination = evidence.admit_output(arguments.out.expanduser().resolve())
    except evidence.EvidenceError as exc:
        print(f"emulate: {exc}", file=sys.stderr)
        return 2
    path = destination / "emulation.json"
    try:
        destination.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n",
                        encoding="utf-8")
    except OSError as exc:
        print(json.dumps({"status": "unavailable", "detail": str(exc)}))
        return 1
    print(json.dumps(summary(document, {"path": str(path),
                                        "sha256": evidence.sha256_file(path)}),
                     indent=2, sort_keys=True))
    # Every structured scientific result is a successful tool invocation; only a
    # malformed request or failed subprocess is an execution error.
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
