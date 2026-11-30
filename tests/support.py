"""Shared helpers for the maintained behavioural tests.

Output always goes to a directory this module owns, never into the evidence
root, so test results cannot pollute retained scientific data.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

REPO_ROOT = Path(__file__).resolve().parent.parent
HOSTS = {"gl": REPO_ROOT / ".build/arm64/eu4-gl-host",
         "metal": REPO_ROOT / ".build/arm64/eu4-metal-host"}
DIRECT_EXECUTABLE = REPO_ROOT / ".build/arm64/eu4-direct-workload"
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def evidence_root() -> Path:
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", Path.home() / "eu4-science"))


def executable(backend: str = "gl") -> Path:
    configured = os.environ.get(f"EU4_{backend.upper()}_HOST")
    return Path(configured) if configured else HOSTS[backend]


def require_workload(test, name: str) -> Path:
    path = evidence_root() / "workloads" / name / "input"
    if not path.is_dir():
        test.skipTest(f"evidence workload {name!r} is not available under {evidence_root()}")
    return path


def require_hosts(test) -> dict:
    missing = [str(path) for path in HOSTS.values() if not path.is_file()]
    if missing:
        test.skipTest(f"native hosts are not built: {', '.join(missing)}")
    return dict(HOSTS)


def scratch(test, prefix: str = "eu4-test-") -> Path:
    directory = Path(tempfile.mkdtemp(prefix=prefix))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory


def require_direct(test) -> Path:
    if not DIRECT_EXECUTABLE.is_file():
        test.skipTest(f"native direct-workload control is not built: {DIRECT_EXECUTABLE}")
    return DIRECT_EXECUTABLE


def run_replay(hosts: dict, backend: str, input_dir: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    command = [str(hosts[backend]), "--input", str(input_dir), "--out", str(out_dir)]
    if backend == "gl":
        command += ["--mode", "draw"]
    completed = subprocess.run(command, capture_output=True, text=True)
    report = {}
    path = out_dir / "execution.json"
    if path.is_file():
        report = json.loads(path.read_text())
    report["exit_code"] = completed.returncode
    report["stderr"] = completed.stderr.strip()
    return report


def copy_workload(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy one evidence workload input so mutations never touch the original."""
    source = evidence_root() / "workloads" / name / "input"
    target = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=destination)) / "input"
    shutil.copytree(source, target)
    document = json.loads((target / "workload.json").read_text())
    return target, document


def fixture_gl_state() -> dict:
    """The fixture's captured GL restore extras, reused by state-refusal controls."""
    return json.loads((FIXTURES / "tiny-gl/workload.json").read_text())["state"]["gl_state"]


def copy_fixture(destination: Path) -> tuple[Path, dict]:
    """Copy the checked-in public fixture: 4x4 red quad, no private evidence."""
    target = Path(tempfile.mkdtemp(prefix="tiny-gl-", dir=destination)) / "tiny-gl"
    shutil.copytree(FIXTURES / "tiny-gl", target)
    document = json.loads((target / "workload.json").read_text())
    return target, document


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


def evidence_listing() -> dict:
    """A cheap fingerprint of the evidence root used to prove it was untouched."""
    root = evidence_root()
    if not root.is_dir():
        return {}
    return {path.relative_to(root).as_posix(): path.stat().st_mtime_ns
            for path in root.rglob("*") if path.is_file()}

