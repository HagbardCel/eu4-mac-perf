"""Shared helpers for the maintained behavioural tests: scratch directories,
fixture copies, workload mutation and native execution with a fresh output
directory. Evidence is never written to.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from tools.replay import HOSTS, replay

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
DIRECT_EXECUTABLE = REPO_ROOT / ".build/arm64/eu4-direct-workload"


def evidence_root() -> Path:
    from tools.evidence import root

    return root()


def scratch(test, prefix: str = "eu4-test-") -> Path:
    directory = Path(tempfile.mkdtemp(prefix=prefix))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory


def require_workload(test, name: str) -> Path:
    path = evidence_root() / "workloads" / name / "input"
    if not path.is_dir():
        test.skipTest(f"evidence workload {name!r} is not available under {evidence_root()}")
    return path


def require_tools(test, *, hosts: bool = False, direct: bool = False) -> None:
    needed = ([path for path in HOSTS.values()] if hosts else []) + (
        [DIRECT_EXECUTABLE] if direct else [])
    missing = [str(path) for path in needed if not path.is_file()]
    if missing:
        test.skipTest(f"native tools are not built: {', '.join(missing)}")
    return DIRECT_EXECUTABLE if direct else None


def run_replay(backend: str, input_dir: Path, out_dir: Path) -> dict:
    """One fresh native execution; the report carries exit code and completion."""
    return replay(backend, input_dir, out_dir)


def _copy(source: Path, destination: Path, prefix: str) -> tuple[Path, dict]:
    target = Path(tempfile.mkdtemp(prefix=prefix, dir=destination)) / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())


def copy_workload(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy one evidence workload input so mutations never touch the original."""
    return _copy(evidence_root() / "workloads" / name / "input", destination,
                 f"{name}-")


def copy_fixture(destination: Path) -> tuple[Path, dict]:
    """Copy the checked-in public fixture: 4x4 red quad, no private evidence."""
    return _copy(FIXTURES / "tiny-gl", destination, "tiny-gl-")


def write_workload(directory: Path, document: dict) -> None:
    (directory / "workload.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n")


def recompute_resource_hashes(directory: Path, document: dict) -> None:
    """Re-declare every blob identity after a deliberate mutation."""
    for resource in document["resources"]:
        path = directory / resource["blob"]
        resource["bytes"] = path.stat().st_size
        resource["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
