"""Bounded emulated-original function experimentation through the pinned Ghidra project.

One request describes an original instruction window, initial registers,
explicit memory regions with access modes, execution limits and the observations.
The result is an
emulated-original evidence tier, not a native or live observation.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tools import research


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one bounded original-function emulation experiment.")
    parser.add_argument("--request", required=True, type=Path,
                        help="JSON request describing the declared experiment")
    parser.add_argument("--timeout", type=float, default=180)
    arguments = parser.parse_args(argv)
    try:
        request = json.loads(arguments.request.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"emulate: {exc}", file=sys.stderr)
        return 2
    document = research.emulate(request, timeout=arguments.timeout)
    print(json.dumps(document, indent=2, sort_keys=True))
    # Every structured scientific result is a successful tool invocation; only a
    # malformed request or failed subprocess is an execution error.
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
