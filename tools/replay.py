"""Offline replay: load one workload and run one backend.

Development tool. Its result is not independent qualification; qualification
compiles the same backend sources into its own trusted host.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS = {"gl": REPO_ROOT / ".build/arm64/eu4-gl-host",
         "metal": REPO_ROOT / ".build/arm64/eu4-metal-host"}


class StaleOutput(RuntimeError):
    """The requested output directory already holds another run's artifacts."""


def executable(backend: str) -> Path:
    configured = os.environ.get(f"EU4_{backend.upper()}_HOST")
    path = Path(configured) if configured else HOSTS[backend]
    if not path.is_file():
        raise SystemExit(f"host executable not found: {path}")
    return path


def replay(backend: str, input_dir: Path, out_dir: Path,
           binary: Path | None = None) -> dict:
    """Run one fresh execution and return its report with the process status."""
    binary = binary or executable(backend)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise StaleOutput(f"replay output directory is not fresh: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [str(binary), "--input", str(input_dir), "--out", str(out_dir)]
    if backend == "gl":
        command += ["--mode", "draw"]
    completed = subprocess.run(command, capture_output=True, text=True)
    report_path = out_dir / "execution.json"
    report = json.loads(report_path.read_text()) if report_path.is_file() else {}
    report["exit_code"] = completed.returncode
    report["stderr"] = completed.stderr.strip()
    report["ok"] = completed.returncode == 0 and report.get("execution") == "completed"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replay one serialized workload.")
    parser.add_argument("--backend", required=True, choices=("gl", "metal"))
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    arguments = parser.parse_args(argv)
    try:
        report = replay(arguments.backend, arguments.input, arguments.out)
    except StaleOutput as stale:
        print(stale, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
