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

SAMPLE_VERTEX = (b"#version 120\nattribute vec2 in_POSITION;\n"
                 b"varying vec2 v_uv;\nvoid main() { v_uv = in_POSITION * 0.5 + 0.5;\n"
                 b" gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
SAMPLE_FRAGMENT = (b"#version 120\nuniform sampler2D MapSampler;\n"
                   b"varying vec2 v_uv;\n"
                   b"void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n")
FILL_VERTEX = (b"#version 120\nattribute vec2 in_POSITION;\n"
               b"void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n")
FILL_FRAGMENT = (b"#version 120\nuniform vec4 u_Color;\n"
                 b"void main() { gl_FragColor = u_Color; }\n")


def build(architecture: str = "arm64") -> Path:
    return REPO_ROOT / f".build/{architecture}"


def scratch(test, prefix: str = "eu4-test-") -> Path:
    directory = Path(tempfile.mkdtemp(prefix=prefix))
    test.addCleanup(shutil.rmtree, directory, ignore_errors=True)
    return directory


def host(test, backend: str) -> Path:
    path = executable(backend)
    if not path.is_file():
        test.skipTest(f"{backend} host is not built: {path}")
    return path


def direct(test, architecture: str = "arm64") -> Path:
    path = build(architecture) / "eu4-direct-workload"
    if not path.is_file():
        test.skipTest(f"direct-workload control is not built: {path}")
    return path


def capture_library(test, architecture: str = "x86_64") -> Path:
    path = build(architecture) / "libeu4-gl-capture.dylib"
    if not path.is_file():
        test.skipTest(f"capture library is not built: {path}")
    return path


def copy(name: str, destination: Path) -> tuple[Path, dict]:
    """Copy a fixture or evidence workload into a fresh owned directory."""
    from tools.evidence import root

    source = (FIXTURES / "tiny-gl" if name == "tiny-gl"
              else root() / "workloads" / name / "input")
    target = destination / "input"
    shutil.copytree(source, target)
    return target, json.loads((target / "workload.json").read_text())


def add_resource(directory: Path, document: dict, identity: str,
                 body: bytes) -> str:
    """Declare and write one fixture blob, returning its relative path."""
    from tools.evidence import sha256_bytes

    blob = f"blobs/{identity}.bin"
    (directory / blob).write_bytes(body)
    document["resources"].append({"id": identity, "blob": blob,
                                  "bytes": len(body),
                                  "sha256": sha256_bytes(body)})
    return blob


def replay_observed(test, directory, draw_count):
    """Replay and return the output plus post observations by transition."""
    import json

    from tools.replay import replay

    out = scratch(test)
    report = replay("gl", directory, out)
    test.assertTrue(report["ok"], report)
    posts = [row for row in
             (json.loads(line) for line in report["stdout"].splitlines()
              if line.strip()) if row["phase"] == "post"]
    test.assertEqual([row["transition"] for row in posts],
                     list(range(draw_count)))
    return out, {row["transition"]: row for row in posts}


def attribute(name: str = "in_POSITION", location: int = 0,
              buffer: str = "vertex-buffer", components: int = 2,
              stride: int = 8, offset: int = 0) -> dict:
    return {"location": location, "name": name, "enabled": True,
            "components": components, "gl_type": 5126, "normalized": False,
            "integer": False, "stride": stride, "offset": offset, "divisor": 0,
            "buffer": buffer}


def quad_geometry(x0: float = -1.0, y0: float = -1.0,
                  x1: float = 1.0, y1: float = 1.0) -> bytes:
    import struct

    return struct.pack("<12f", x0, y0, x1, y0, x0, y1,
                       x0, y1, x1, y0, x1, y1)


def nearest_sampler() -> dict:
    return {"min_filter": 9728, "mag_filter": 9728,
            "wrap_s": 33071, "wrap_t": 33071,
            "gl_sampler": {"wrap_r": 33071, "min_lod": -1000.0,
                           "max_lod": 1000.0, "lod_bias": 0.0,
                           "compare_mode": 0, "compare_func": 515,
                           "anisotropy": 1.0}}


def as_ordered(document: dict, target: str = "t", program: str = "p") -> dict:
    """Convert one single-draw document into the one-operation ordered form."""
    document["programs"] = [dict(document.pop("program"), id=program)]
    document["targets"] = [dict(document.pop("target"), id=target)]
    document["operations"] = [{
        "kind": "draw", "target": target, "program": program,
        "state": document.pop("state"), "draw": document.pop("draw"),
        "attributes": document.pop("attributes"),
        "uniforms": document.pop("uniforms", []),
        "samplers": document.pop("samplers", []),
        "texture_bindings": document.pop("texture_bindings", [])}]
    document["output"] = target
    return document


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
            prepare=None, *, program=None) -> dict:
    """Mutate one fixture copy, then require the canonical refusal."""
    directory, document = copy(fixture, scratch(test))
    if prepare is not None:
        prepare(directory)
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
