"""Shared helpers for the maintained behavioural tests."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXECUTABLE = REPO_ROOT / ".build/arm64/eu4-replay"


def evidence_root() -> Path:
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", Path.home() / "eu4-science"))


def executable() -> Path:
    configured = os.environ.get("EU4_REPLAY_EXECUTABLE")
    return Path(configured) if configured else DEFAULT_EXECUTABLE


def require_workload(test, name: str) -> Path:
    path = evidence_root() / "workloads" / name / "input"
    if not path.is_dir():
        test.skipTest(f"evidence workload {name!r} is not available under {evidence_root()}")
    return path


def require_executable(test) -> Path:
    path = executable()
    if not path.is_file():
        test.skipTest(f"native replay executable is not built: {path}")
    return path


def run_replay(binary: Path, backend: str, input_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    completed = subprocess.run(
        [str(binary), "--backend", backend, "--input", str(input_dir),
         "--out", str(out_dir)], capture_output=True, text=True)
    report = {}
    path = out_dir / "execution.json"
    if path.is_file():
        report = json.loads(path.read_text())
    report["exit_code"] = completed.returncode
    report["stderr"] = completed.stderr.strip()
    return report


def copy_workload(name: str) -> tuple[Path, dict]:
    """Copy one workload input into a scratch directory and return its document."""
    source = evidence_root() / "workloads" / name / "input"
    destination = Path(tempfile.mkdtemp(prefix=f"{name}-input-")) / "input"
    shutil.copytree(source, destination)
    document = json.loads((destination / "workload.json").read_text())
    return destination, document


def write_workload(directory: Path, document: dict) -> None:
    (directory / "workload.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n")


def recompute_resource_hashes(directory: Path, document: dict) -> None:
    """Re-declare every blob identity after a deliberate mutation."""
    import hashlib

    for resource in document["resources"]:
        path = directory / resource["blob"]
        resource["bytes"] = path.stat().st_size
        resource["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
