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
import signal
import tempfile
import time

from tools import process
from tools.evidence import admit_output, sha256_file

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "docs/knowledge/target.json"
LLDB = Path("/usr/bin/lldb")
DEFAULT_SETTINGS = (Path.home() / "Documents/Paradox Interactive/Europa Universalis IV GOG"
                    / "settings.txt")
TERMINATION_GRACE = 5.0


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
        "settings_path": str(DEFAULT_SETTINGS),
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


def _process_identity(pid: int, budget: float) -> tuple[str | None, str | None]:
    """The process state and command line, or (None, None) when unavailable."""
    try:
        completed = process.run(
            ["ps", "-o", "stat=,command=", "-p", str(pid)],
            timeout=max(0.1, budget))
    except (OSError, TimeoutError):
        return None, None
    if completed.returncode != 0:
        return "", ""
    text = (completed.stdout or "").strip()
    if not text:
        return "", ""
    state, _, command = text.partition(" ")
    return state, command.strip()


def _process_state(pid: int) -> str | None:
    state, _command = _process_identity(pid, 5.0)
    return state


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    state = _process_state(pid)
    if state is None:
        return True
    if state == "":
        return False
    # A zombie has terminated; its parent owns the reaping.
    return not state.startswith("Z")


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _stop_game(pid: int | None, expected_exe: Path, deadline: float) -> dict:
    """Terminate the debuggee and bind the cleanup to its acquired identity."""
    record = {"started": pid is not None, "alive_before": False,
              "sigterm": False, "sigkill": False, "state": None,
              "identity_known": pid is None, "identity_mismatch": False,
              "terminated": pid is None, "reaped": pid is None,
              "zombie": False, "reason": None}
    if pid is None:
        return record
    state, command = _process_identity(pid, min(5.0, _remaining(deadline)))
    record["state"] = state
    if state is None:
        record["reason"] = "the process state is unavailable"
        return record
    if state == "":
        # The acquired process has exited and been reaped.
        record["identity_known"] = True
        record["terminated"] = True
        record["reaped"] = True
        return record
    if state.startswith("Z"):
        # A zombie cannot be repurposed; it has terminated, not been reaped.
        record["identity_known"] = True
        record["zombie"] = True
        record["terminated"] = True
        record["reaped"] = False
        return record
    expected = str(expected_exe)
    record["identity_known"] = bool(command) and (
        expected in command or Path(expected).name in command)
    if not record["identity_known"]:
        record["identity_mismatch"] = True
        record["reason"] = (
            "the numeric pid does not identify the acquired executable")
        return record
    record["alive_before"] = True
    try:
        os.kill(pid, signal.SIGTERM)
        record["sigterm"] = True
    except ProcessLookupError:
        record["terminated"] = True
        record["reaped"] = True
        return record

    def wait() -> bool:
        stop = min(time.monotonic() + TERMINATION_GRACE, deadline)
        while time.monotonic() < stop:
            current, _ = _process_identity(
                pid, min(1.0, _remaining(deadline)))
            if current == "":
                record["state"] = ""
                record["terminated"] = True
                record["reaped"] = True
                return True
            if current and current.startswith("Z"):
                record["state"] = current
                record["zombie"] = True
                record["terminated"] = True
                record["reaped"] = False
                return True
            time.sleep(0.1)
        return False

    if wait():
        return record
    try:
        os.kill(pid, signal.SIGKILL)
        record["sigkill"] = True
    except ProcessLookupError:
        record["terminated"] = True
        record["reaped"] = True
        return record
    if wait():
        return record
    state, _command = _process_identity(pid, min(1.0, _remaining(deadline)))
    record["state"] = state
    record["terminated"] = state == ""
    return record


def _restore_settings(path: Path, before: bytes | None) -> dict:
    record = {"path": str(path), "existed": before is not None,
              "created": False, "changed": False, "restored": True}
    try:
        after = path.read_bytes() if path.is_file() else None
        if before is None:
            if after is None:
                return record
            record["changed"] = record["created"] = True
            path.unlink()
            record["restored"] = not path.exists()
            return record
        if after == before:
            return record
        record["changed"] = True
        path.write_bytes(before)
        record["restored"] = path.is_file() and path.read_bytes() == before
        return record
    except OSError:
        record["restored"] = False
        return record


def _launch_evidence(pid_path: Path, observation_path: Path) -> tuple:
    pid = None
    source = None
    try:
        if pid_path.is_file():
            pid = int(pid_path.read_text().strip())
            source = "pid-file"
    except (OSError, ValueError):
        pid = None
    observation = None
    if observation_path.is_file():
        try:
            observation = json.loads(observation_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            observation = None
    status = observation.get("status") if isinstance(observation, dict) else None
    if pid is None and isinstance(observation, dict):
        candidate = observation.get("pid")
        if (isinstance(candidate, int) and not isinstance(candidate, bool)
                and candidate > 0):
            pid = candidate
            source = "observation"
    launch_failed = status == "launch-failed"
    return pid, not launch_failed, launch_failed, source, observation


def run(script: Path, request: dict, *, exe: Path, timeout: float,
        out: Path) -> tuple[dict, dict, Path]:
    """Run one LLDB script under the single deadline and unconditional owner."""
    destination = admit_output(out)
    destination.mkdir(parents=True, exist_ok=True)
    request = dict(request)
    (destination / "request.json").write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    observation_path = destination / "observation.json"
    pid_path = destination / "game.pid"
    settings_path = Path(request.get("settings_path") or DEFAULT_SETTINGS).expanduser()
    settings_before = settings_path.read_bytes() if settings_path.is_file() else None
    deadline = time.monotonic() + timeout + 60
    cleanup_reserve = min(2.0 * TERMINATION_GRACE, 15.0)
    completed = None
    failure = None
    timed_out = False
    interrupted = None
    try:
        with tempfile.TemporaryDirectory(prefix="eu4-original-") as temporary:
            spec_path = Path(temporary) / "spec.json"
            spec = dict(request, exe=str(Path(exe).resolve()),
                        out=str(observation_path))
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path),
                               EU4_REPO_ROOT=str(REPO_ROOT))
            command = [str(LLDB), "-b", "-o",
                       f"script exec(compile(open({str(script)!r}).read(), "
                       f"{str(script)!r}, 'exec'))"]
            try:
                budget = max(1.0, deadline - time.monotonic() - cleanup_reserve)
                completed = process.run(
                    command, timeout=budget,
                    cwd=str(Path(exe).resolve().parent), env=environment)
            except TimeoutError:
                timed_out = True
                failure = "LLDB exceeded the bounded trace budget"
            except OSError as error:
                failure = f"LLDB invocation failed: {error}"
    except BaseException as error:  # cancellation and unexpected interruption
        interrupted = error
    finally:
        stdout, stderr = ((completed.stdout or "", completed.stderr or "")
                          if completed else ("", ""))
        pid, possible, launch_failed, source, observation = _launch_evidence(
            pid_path, observation_path)
        cleanup = _stop_game(pid, Path(exe).resolve(), deadline)
        if possible and not launch_failed and pid is None:
            cleanup["identity_known"] = False
            cleanup["terminated"] = False
            cleanup["reason"] = (
                "a launch was possible but no process identity was captured")
        settings = _restore_settings(settings_path, settings_before)
        lifecycle = {"deadline_s": timeout + 60,
                     "cleanup_reserve_s": cleanup_reserve,
                     "timed_out": timed_out, "interrupted": interrupted is not None,
                     "launch_possible": possible, "launch_failed": launch_failed,
                     "pid": pid, "pid_source": source,
                     "observation_status": (observation.get("status")
                                            if isinstance(observation, dict) else None),
                     "cleanup": cleanup, "settings": settings}
        try:
            (destination / "lifecycle.json").write_text(
                json.dumps(lifecycle, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            (destination / "lldb.log").write_text(
                stdout + "\n" + stderr, encoding="utf-8")
        except OSError:
            pass
    if interrupted is not None:
        raise interrupted
    if failure is not None:
        raise LaunchError(
            f"{failure}; lifecycle cleanup "
            + ("verified" if cleanup["terminated"] else "UNVERIFIED"))
    if not cleanup["identity_known"]:
        raise LaunchError(cleanup["reason"] or
                          "the original game process identity is unverified")
    if not cleanup["terminated"]:
        raise LaunchError(
            "the original game process could not be verified as terminated")
    if not settings["restored"]:
        raise LaunchError(
            "the original process changed settings that could not be restored")
    if not observation_path.is_file():
        raise LaunchError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    return json.loads(observation_path.read_text(encoding="utf-8")), request, destination
