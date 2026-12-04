"""One maintained original-process launch, observation and cleanup owner.

Function tracing uses this owner today; future rendering acquisition and live
differential execution must use the same path rather than adding another
launcher. It admits the pinned executable, the supplied display libraries and
the placement probe, runs one LLDB script under the shared process-group
deadline/cleanup owner, retains the request, observation and LLDB log, and
returns the raw observation for the caller's scientific admission.
"""

from __future__ import annotations

import ctypes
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


def _library_uuid(path: Path) -> str | None:
    """The approved Mach-O UUID of one supplied display library."""
    try:
        completed = process.run(["dwarfdump", "--uuid", str(path)], timeout=10)
    except (OSError, TimeoutError):
        return None
    if completed.returncode != 0:
        return None
    for line in (completed.stdout or "").splitlines():
        if "UUID:" in line:
            token = line.split("UUID:", 1)[1].strip().split()
            if token:
                return token[0]
    return None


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
    placement_uuid = _library_uuid(placement)
    isolate_uuid = _library_uuid(isolate)
    if not placement_uuid or not isolate_uuid:
        raise LaunchError("display library UUIDs are unavailable")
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
            "placement_library_uuid": placement_uuid,
            "isolation_library": str(isolate.resolve()),
            "isolation_library_sha256": sha256_file(isolate),
            "isolation_library_uuid": isolate_uuid,
            "window_probe": str(window_probe) if window_probe else None,
            "window_probe_sha256": (sha256_file(window_probe)
                                    if window_probe else None),
            "origin": display_origin, "size": display_size,
        },
    }


def _executable_path(pid: int) -> str | None:
    """The executable path of a live process through libproc."""
    try:
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        libproc.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_char_p,
                                         ctypes.c_uint32]
        libproc.proc_pidpath.restype = ctypes.c_int
    except (OSError, AttributeError):
        return None
    buffer = ctypes.create_string_buffer(4096)
    if libproc.proc_pidpath(pid, buffer, len(buffer)) <= 0:
        return None
    return buffer.value.decode("utf-8", "replace")


def _process_identity(pid: int, budget: float) -> dict | str | None:
    """State, generation start and executable path, or absence/failure.

    Returns a mapping for an observed process, "" for confirmed absence, and
    None when the process state could not be observed.
    """
    try:
        completed = process.run(
            ["ps", "-o", "stat=,lstart=", "-p", str(pid)],
            timeout=max(0.1, budget))
    except (OSError, TimeoutError):
        return None
    if completed.returncode == 1:
        return ""
    if completed.returncode != 0:
        return None
    text = (completed.stdout or "").strip()
    if not text:
        return None
    state, _, start = text.partition(" ")
    start = start.strip()
    if not state or not start:
        return None
    if state.startswith("Z"):
        return {"state": state, "start": start, "path": None}
    path = _executable_path(pid)
    if not path:
        return None
    return {"state": state, "start": start, "path": path}


def _remaining(deadline: float) -> float:
    return max(0.0, deadline - time.monotonic())


def _stop_game(pid: int | None, expected_exe: Path, expected_start: str | None,
               deadline: float) -> dict:
    """Terminate only the acquired process generation, verified before signals."""
    record = {"started": pid is not None, "alive_before": False,
              "sigterm": False, "sigkill": False, "state": None,
              "identity_known": pid is None, "identity_mismatch": False,
              "expected_start": expected_start, "observed_start": None,
              "observed_path": None, "terminated": pid is None,
              "reaped": pid is None, "zombie": False, "reason": None}
    if pid is None:
        return record
    identity = _process_identity(pid, min(5.0, _remaining(deadline)))
    record["state"] = identity.get("state") if isinstance(identity, dict) else identity
    if identity is None:
        record["reason"] = "the process state is unavailable"
        return record
    if identity == "":
        record["identity_known"] = True
        record["terminated"] = True
        record["reaped"] = True
        return record
    record["observed_start"] = identity["start"]
    record["observed_path"] = identity["path"]
    if identity["state"].startswith("Z"):
        record["identity_known"] = True
        record["zombie"] = True
        record["terminated"] = True
        record["reaped"] = False
        return record
    expected = str(expected_exe)
    record["identity_known"] = (
        expected_start is not None and identity["start"] == expected_start
        and identity["path"] == expected)
    if not record["identity_known"]:
        record["identity_mismatch"] = True
        record["reason"] = (
            "the pid does not match the acquired executable generation")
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
            current = _process_identity(pid, min(1.0, _remaining(deadline)))
            if current == "":
                record["state"] = ""
                record["terminated"] = True
                record["reaped"] = True
                return True
            if isinstance(current, dict):
                record["state"] = current["state"]
                if current["state"].startswith("Z"):
                    record["state"] = current["state"]
                    record["zombie"] = True
                    record["terminated"] = True
                    record["reaped"] = False
                    return True
                if (current["start"] != expected_start
                        or current["path"] != expected):
                    record["identity_mismatch"] = True
                    record["reason"] = (
                        "the pid was reused while the process was being cleaned up")
                    return True
            time.sleep(0.1)
        return False

    if wait():
        return record
    # Revalidate immediately before the forced signal.
    current = _process_identity(pid, min(1.0, _remaining(deadline)))
    if current == "":
        record["terminated"] = True
        record["reaped"] = True
        return record
    if not isinstance(current, dict) or current["start"] != expected_start or             current["path"] != expected:
        record["identity_mismatch"] = True
        record["reason"] = "the process identity changed before forced termination"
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
    current = _process_identity(pid, min(1.0, _remaining(deadline)))
    record["state"] = current.get("state") if isinstance(current, dict) else current
    record["terminated"] = current == ""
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
    file_pid = file_start = None
    source = None
    if pid_path.is_file():
        try:
            record = json.loads(pid_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = None
        if isinstance(record, dict):
            value, start = record.get("pid"), record.get("start")
            if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                file_pid = value
                source = "pid-file"
                if isinstance(start, str) and start:
                    file_start = start
    observation = None
    if observation_path.is_file():
        try:
            observation = json.loads(observation_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            observation = None
    observation_pid = observation_start = None
    if isinstance(observation, dict):
        value, start = observation.get("pid"), observation.get("process_start")
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            observation_pid = value
            if isinstance(start, str) and start:
                observation_start = start
    status = observation.get("status") if isinstance(observation, dict) else None
    launch_failed = status == "launch-failed"
    conflict = None
    if (file_pid is not None and observation_pid is not None
            and file_pid != observation_pid):
        conflict = "the retained pid records disagree"
    elif (file_pid is not None and observation_pid == file_pid
            and file_start is not None and observation_start is not None
            and file_start != observation_start):
        conflict = "the retained process-generation records disagree"
    pid = file_pid if file_pid is not None else observation_pid
    start = file_start if file_pid is not None else observation_start
    if source is None and observation_pid is not None:
        source = "observation"
    return pid, start, source, not launch_failed, launch_failed, observation, conflict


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
    receipt_error = None
    try:
        with tempfile.TemporaryDirectory(prefix="eu4-original-") as temporary:
            spec_path = Path(temporary) / "spec.json"
            budget = max(1.0, deadline - time.monotonic() - cleanup_reserve)
            spec = dict(request, exe=str(Path(exe).resolve()),
                        out=str(observation_path),
                        deadline_monotonic=time.monotonic() + budget)
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path),
                               EU4_REPO_ROOT=str(REPO_ROOT))
            command = [str(LLDB), "-b", "-o",
                       f"script exec(compile(open({str(script)!r}).read(), "
                       f"{str(script)!r}, 'exec'))"]
            try:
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
        pid, start, source, possible, launch_failed, observation, conflict = (
            _launch_evidence(pid_path, observation_path))
        cleanup_error = None
        try:
            cleanup = _stop_game(
                None if conflict is not None else pid,
                Path(exe).resolve(), start, deadline)
        except BaseException as error:
            cleanup_error = str(error)
            cleanup = {"started": pid is not None, "identity_known": False,
                       "identity_mismatch": False, "terminated": False,
                       "reaped": False, "state": None,
                       "reason": f"cleanup raised: {error}"}
        if conflict is not None:
            cleanup.update(identity_known=False, terminated=False,
                           reason=conflict)
        if possible and not launch_failed and pid is None:
            cleanup.update(identity_known=False, terminated=False,
                           reason="a launch was possible but no process "
                                  "identity was captured")
        if cleanup.get("terminated"):
            try:
                settings = _restore_settings(settings_path, settings_before)
            except BaseException as error:
                settings = {"path": str(settings_path), "restored": False,
                            "blocked": f"settings restoration raised: {error}"}
        else:
            settings = {"path": str(settings_path),
                        "existed": settings_before is not None,
                        "restored": False,
                        "blocked": "the acquired process may still be using "
                                   "the settings"}
        lifecycle = {"deadline_s": timeout + 60,
                     "cleanup_reserve_s": cleanup_reserve,
                     "timed_out": timed_out, "interrupted": interrupted is not None,
                     "launch_possible": possible, "launch_failed": launch_failed,
                     "pid": pid, "pid_source": source, "process_start": start,
                     "cleanup_error": cleanup_error,
                     "observation_status": (observation.get("status")
                                            if isinstance(observation, dict) else None),
                     "cleanup": cleanup, "settings": settings}
        try:
            (destination / "lifecycle.json").write_text(
                json.dumps(lifecycle, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
            (destination / "lldb.log").write_text(
                stdout + "\n" + stderr, encoding="utf-8")
        except OSError as error:
            receipt_error = str(error)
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
    if receipt_error is not None:
        raise LaunchError(
            f"lifecycle receipt retention failed: {receipt_error}")
    if not observation_path.is_file():
        raise LaunchError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    return json.loads(observation_path.read_text(encoding="utf-8")), request, destination
