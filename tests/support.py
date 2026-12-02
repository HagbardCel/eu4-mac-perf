"""Shared helpers for the maintained behavioural tests.

Scratch directories are owned by the test, evidence is never written to, and
native hosts are resolved through the canonical replay implementation so
EU4_GL_HOST / EU4_METAL_HOST are respected.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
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
    target = destination / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())


def write_workload(directory: Path, document: dict) -> None:
    (directory / "workload.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n")


def assert_refusal(test, backend: str, directory: Path, program, status: str,
                   reason: str) -> dict:
    """Require a discriminating refusal and no rendered result."""
    from tools.replay import replay

    out = scratch(test)
    report = replay(backend, directory, out, program=program)
    detail = report.get("reason", "").lower()
    test.assertEqual((report.get("execution"), report["exit_code"]),
                     (status, {"invalid_input": 2, "unsupported": 3}[status]),
                     detail)
    test.assertIn(reason, detail)
    test.assertFalse((out / "result.bgra").exists(), report)
    return report


def refused(test, fixture: str, backend: str, mutate, status: str, reason: str,
            prepare=None, *, directory=None, program=None) -> dict:
    """Run one mutated workload and require a discriminating refusal."""
    if directory is None:
        directory, document = copy(fixture, scratch(test))
    else:
        document = json.loads((directory / "workload.json").read_text())
    if prepare is not None:
        prepare(directory)
    if mutate is not None:
        mutate(document)
        write_workload(directory, document)
    return assert_refusal(test, backend, directory, program, status, reason)


def translate(test, directory: Path) -> Path:
    """Translate one workload and return its derived program artifact."""
    if not all(shutil.which(tool) for tool in ("glslangValidator", "spirv-cross")):
        test.skipTest("glslangValidator and spirv-cross are not installed")
    destination = scratch(test, prefix="eu4-translation-")
    completed = subprocess.run(
        [sys.executable, "-m", "tools.shader_translate", "--input",
         str(directory), "--out", str(destination)],
        cwd=REPO_ROOT, capture_output=True, text=True)
    test.assertEqual(completed.returncode, 0,
                     completed.stdout + completed.stderr)
    return destination / "program.json"
