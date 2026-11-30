"""Shared helpers for the maintained behavioural tests.

Scratch directories are owned by the test, evidence is never written to, and
native hosts are resolved through the canonical replay implementation so
EU4_GL_HOST / EU4_METAL_HOST are respected.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from tools.replay import executable

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
DIRECT = REPO_ROOT / ".build/arm64/eu4-direct-workload"


def scratch(test, prefix: str = "eu4-test-") -> Path:
    directory = Path(tempfile.mkdtemp(prefix=prefix))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory


def host(test, backend: str) -> Path:
    path = executable(backend)
    if not path.is_file():
        test.skipTest(f"{backend} host is not built: {path}")
    return path


def direct(test) -> Path:
    if not DIRECT.is_file():
        test.skipTest(f"direct-workload control is not built: {DIRECT}")
    return DIRECT


def copy(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy a fixture or evidence workload into a fresh owned directory."""
    from tools.evidence import root

    source = (FIXTURES / "tiny-gl" if name == "tiny-gl"
              else root() / "workloads" / name / "input")
    target = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=destination)) / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())


def write_workload(directory: Path, document: dict) -> None:
    (directory / "workload.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n")


def recompute_resource_hashes(directory: Path, document: dict) -> None:
    for resource in document["resources"]:
        path = directory / resource["blob"]
        resource["bytes"] = path.stat().st_size
        resource["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
