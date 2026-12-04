"""One maintained original-process launch, observation and cleanup owner.

Function tracing uses this owner today; future rendering acquisition and live
differential execution must use the same path rather than adding another
launcher. It admits the pinned executable, the supplied display libraries and
the placement probe, runs one LLDB script under the shared process-group
deadline/cleanup owner, retains the request, observation and LLDB log, and
returns the raw observation for the caller's scientific admission.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from tools import process
from tools.evidence import admit_output, sha256_file

TARGET = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
LLDB = Path("/usr/bin/lldb")


class LaunchError(RuntimeError):
    """The original-process launch or its identity prerequisites failed."""


def prepare(*, exe: Path, placement: Path, isolate: Path, window_pos: str,
            display_name: str, display_id: str, window_size: str, margin: str,
            display_origin: str, display_size: str,
            window_probe: Path | None) -> dict:
    """Admit the identities and build the shared launch request."""
    exe = Path(exe).expanduser().resolve()
    if not exe.is_file():
        raise LaunchError(f"executable is absent: {exe}")
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    digest = sha256_file(exe)
    if digest != target.get("sha256"):
        raise LaunchError("executable identity does not match the pinned target")
    if not placement.is_file() or not isolate.is_file():
        raise LaunchError("display isolation libraries are absent")
    if window_probe is not None:
        window_probe = Path(window_probe).expanduser().resolve()
        if not window_probe.is_file():
            raise LaunchError("the window probe is absent")
    environment = {
        "DYLD_INSERT_LIBRARIES": f"{placement.resolve()}:{isolate.resolve()}",
        "SDL_VIDEO_WINDOW_POS": window_pos,
        "EU4_DISPLAY_MODE": "background",
        "EU4_DISPLAY_NAME": display_name,
        "EU4_DISPLAY_ID": display_id,
        "EU4_DISPLAY_WINDOW_SIZE": window_size,
        "EU4_DISPLAY_MARGIN": margin,
    }
    return {
        "schema": "native-function-request/v1",
        "executable": str(exe),
        "executable_sha256": digest,
        "environment": environment,
        "display": {
            "name": display_name, "id": display_id, "window_pos": window_pos,
            "window_size": window_size, "margin": margin,
            "placement_library": str(placement.resolve()),
            "placement_library_sha256": sha256_file(placement),
            "isolation_library": str(isolate.resolve()),
            "isolation_library_sha256": sha256_file(isolate),
            "window_probe": str(window_probe) if window_probe else None,
            "window_probe_sha256": (sha256_file(window_probe)
                                    if window_probe else None),
            "origin": display_origin, "size": display_size,
        },
    }


def run(script: Path, request: dict, *, exe: Path, timeout: float,
        out: Path) -> tuple[dict, dict, Path]:
    """Run one LLDB script under the single deadline/cleanup owner."""
    destination = admit_output(out)
    destination.mkdir(parents=True, exist_ok=True)
    request = dict(request)
    (destination / "request.json").write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    observation_path = destination / "observation.json"
    with tempfile.TemporaryDirectory(prefix="eu4-original-") as temporary:
        spec_path = Path(temporary) / "spec.json"
        spec = dict(request, exe=str(Path(exe).resolve()), out=str(observation_path))
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path))
        command = [str(LLDB), "-b", "-o",
                   f"script exec(compile(open({str(script)!r}).read(), "
                   f"{str(script)!r}, 'exec'))"]
        try:
            completed = process.run(command, timeout=timeout + 60,
                                    cwd=str(Path(exe).resolve().parent),
                                    env=environment)
        except TimeoutError:
            raise LaunchError("LLDB exceeded the bounded trace budget") from None
        stdout, stderr = completed.stdout or "", completed.stderr or ""
        (destination / "lldb.log").write_text(
            stdout + "\n" + stderr, encoding="utf-8")
    if not observation_path.is_file():
        raise LaunchError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    return json.loads(observation_path.read_text(encoding="utf-8")), request, destination
