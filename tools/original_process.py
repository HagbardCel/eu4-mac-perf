"""Original-process admission, bounded ownership and cleanup for native observation."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

from tools import process
from tools.evidence import admit_output, admitted_output_file, sha256_bytes, sha256_file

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


TERMINATION_GRACE = 5.0


def _process_state(pid: int) -> str | None:
    """The simple process state of an acquired pid, or None when unobservable."""
    try:
        completed = process.run(["ps", "-o", "stat=", "-p", str(pid)], timeout=2)
    except (OSError, TimeoutError):
        return None
    if completed.returncode == 1:
        return ""
    if completed.returncode != 0:
        return None
    state = (completed.stdout or "").strip()
    return state or None


def _alive(pid: int) -> bool | None:
    """Whether the acquired pid is running; None when the state is unavailable."""
    state = _process_state(pid)
    if state is None:
        return None
    if not state:
        return False
    return not state.startswith("Z")


def _stop_game(pid: int | None, *, owner_exited: bool, deadline: float) -> dict:
    """The one termination owner: the debugger, or bounded emergency cleanup.

    A completed debugger has already killed the debuggee; the owner is not
    signalled again. Only an interrupted or timed-out launch is terminated here
    by the positive acquired pid, within the cleanup budget.
    """
    record = {"started": pid is not None,
              "owner": "debugger" if owner_exited else "emergency",
              "identity_known": True, "terminated": pid is None,
              "alive_before": False, "sigterm": False, "sigkill": False,
              "state": None, "reaped": False, "owner_terminated": owner_exited,
              "reason": None}
    if pid is None:
        return record
    if owner_exited:
        # The owning debugger killed the debuggee as it exited; do not signal again.
        record["terminated"] = True
        return record
    alive = _alive(pid)
    if alive is None:
        record["reason"] = "the acquired process state is unavailable"
        return record
    record["state"] = "alive" if alive else ""
    record["alive_before"] = alive
    if not alive:
        record["terminated"] = True
        return record
    try:
        os.kill(pid, signal.SIGTERM)
        record["sigterm"] = True
    except ProcessLookupError:
        record["terminated"] = True
        return record
    for forced in (False, True):
        stop = min(time.monotonic() + TERMINATION_GRACE, deadline)
        while time.monotonic() < stop:
            alive = _alive(pid)
            if alive is None:
                record["reason"] = "the acquired process state became unavailable"
                return record
            if not alive:
                record["terminated"] = True
                return record
            time.sleep(0.1)
        if forced:
            break
        try:
            os.kill(pid, signal.SIGKILL)
            record["sigkill"] = True
        except ProcessLookupError:
            record["terminated"] = True
            return record
    record["reason"] = "the acquired process did not exit within the cleanup budget"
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


def _display_command(display: dict) -> list[str]:
    """The window-probe command that verifies placement and isolation."""
    command = [display["window_probe"]]
    for flag, key in (("window-pos", "window_pos"), ("window-size", "window_size"),
                      ("display-id", "id"), ("display-origin", "origin"), ("display-size", "size")):
        command += [f"--{flag}", str(display[key])]
    return command


def _verify_identities(request: dict, prepared: dict, executable: Path, library: Path,
                       display: dict, protocol: str) -> None:
    """The pinned executable, injected library and display library identities."""
    for role, path in (("executable", executable), ("library", library)):
        expected = prepared.get(role, {})
        if expected != {"path": str(path), "sha256": sha256_file(path)}:
            raise LaunchError(f"{protocol} request {role} identity changed")
    if prepared["executable"]["sha256"] != request["executable_sha256"] or \
            request["executable_sha256"] != json.loads(TARGET.read_text())["sha256"]:
        raise LaunchError(f"{protocol} executable is outside the pinned target")
    for role in ("placement", "isolation", "window_probe"):
        path = display.get(role if role == "window_probe" else f"{role}_library")
        key = f"{role}_sha256" if role == "window_probe" else f"{role}_library_sha256"
        if not path or sha256_file(Path(path)) != display.get(key):
            raise LaunchError(f"{protocol} {role} identity changed")


def _probe_loop(game, command: list[str], receipt: dict, deadline: float, stopped,
                loaded_paths: list[str], complete) -> bool:
    """The shared window-isolation monitoring loop. Every iteration samples the
    actual window placement; the protocol-specific `complete` callback decides
    whether the bounded run has settled (GL observation file or Metal milestone
    report). External termination and deadline expiry are observed by the
    caller, never conflated with in-process settlement."""
    placed = False
    while not stopped() and game.poll() is None and (remaining := deadline - time.monotonic()) > 10:
        result = process.run(command + ["--pid", str(game.pid)], timeout=min(remaining - 10, 2),
                             handle_sigterm=False)
        sample = json.loads(result.stdout)
        receipt["window_probes"].append(sample)
        checks = sample.get("checks", {})
        # A contained window can still be resizing on its first appearance.
        if checks.get("foreground") is not True or checks.get("display") is not True or \
                (sample.get("window_count") and (checks.get("containment") is not True or
                                                 checks.get("one_window") is not True)) or \
                (placed and sample.get("ok") is not True):
            raise LaunchError("actual game window isolation failed")
        placed = sample.get("ok") is True
        if not receipt["loaded"] and not stopped() and (remaining := deadline - time.monotonic()) > 10:
            maps = process.run(["/usr/sbin/lsof", "-a", "-p", str(game.pid), "-d", "txt", "-Fn"],
                               timeout=min(remaining - 10, 2), handle_sigterm=False)
            receipt["loaded"] = all("n" + path in maps.stdout.splitlines() for path in loaded_paths)
        if complete():
            return True
        time.sleep(0.25)
    # The process may have settled just before its exit or cancellation was
    # observed; settlement identity comes from the protocol file, not the
    # window placement.
    return complete()


def _settle(directory: Path, game, settings: Path, before: bytes | None, receipt: dict,
            stopped, failure: str | None, deadline: float, protocol: str) -> dict:
    """The one cleanup owner: terminate, reap, restore settings and write the
    launch receipt. Cleanup failure is reported even when the protocol passed."""
    cleanup = {"started": game is not None, "terminated": False, "reaped": False}
    try:
        if game and game.poll() is None:
            game.terminate()
            try:
                game.wait(timeout=max(0, min(TERMINATION_GRACE, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                game.kill()
                game.wait(timeout=max(0, min(2, deadline - time.monotonic())))
        cleanup["terminated"] = game is None or game.poll() is not None
        cleanup["reaped"] = game is not None and cleanup["terminated"]
        if cleanup["terminated"]:
            receipt["settings"] = _restore_settings(settings, before)
    except (OSError, subprocess.TimeoutExpired) as error:
        cleanup["reason"] = str(error)
    receipt.update(cleanup=cleanup,
                   failure=f"{protocol} cancelled" if stopped() else failure)
    receipt["ok"] = (receipt.get("observed", True) and cleanup["reaped"] and
                     (receipt["settings"] or {}).get("restored") is True and
                     receipt["failure"] is None)
    with (directory / "launch-receipt.json").open("x", encoding="utf-8") as file:
        json.dump(receipt, file, indent=2, sort_keys=True)
    return receipt


def run_capture(request: dict, directory: Path, *, executable: Path, library: Path,
                duration: float, lease_fds: tuple[int, ...], display_env: dict, cancelled=None) -> dict:
    """Run one prepared rendering acquisition inside an operator-held display lease."""
    deadline = time.monotonic() + duration
    directory = Path(directory).resolve(strict=True)
    admit_output(directory / "launch-receipt.json")
    blobs = directory / "blobs"
    if {member.name for member in directory.iterdir()} != {"request.json", "blobs"} or \
            blobs.is_symlink() or not blobs.is_dir() or any(blobs.iterdir()):
        raise LaunchError("capture requires a fresh prepared request directory")
    executable = executable.resolve()
    library = library.resolve()
    request_bytes = admitted_output_file(directory / "request.json", directory).read_bytes()
    prepared = json.loads(request_bytes)
    display = request["display"]
    if not lease_fds or not 1 <= duration <= 120 or display_env.get("EU4_DISPLAY_MODE") != "background":
        raise LaunchError("capture requires the bounded background display session")
    _verify_identities(request, prepared, executable, library, display, "capture")
    command = _display_command(display)
    env = dict(os.environ, **display_env)
    env.update(request["environment"])
    env["DYLD_INSERT_LIBRARIES"] += ":" + str(library)
    env["EU4_GL_CAPTURE_REQUEST"] = str(directory / "request.json")
    settings = Path(request["settings_path"])
    before = settings.read_bytes() if settings.is_file() else None
    receipt = dict(prepared, request_sha256=sha256_bytes(request_bytes), window_probes=[],
                   settings=None, observed=False, loaded=False)
    stopping = False

    def cancel(_signum, _frame):
        nonlocal stopping
        stopping = True

    previous = signal.signal(signal.SIGTERM, cancel) if cancelled is None else None
    stopped = cancelled if cancelled is not None else lambda: stopping
    game = None
    failure = None
    try:
        with (directory / "game.stdout").open("xb") as stdout, \
                (directory / "game.stderr").open("xb") as stderr:
            if stopped() or deadline - time.monotonic() <= 10:
                raise LaunchError("capture cancelled or expired before launch")
            game = subprocess.Popen([str(executable)], cwd=executable.parent, env=env,
                                    stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                    pass_fds=lease_fds, start_new_session=True)
        receipt["pid"] = game.pid
        observation = directory / "observation.json"

        def complete() -> bool:
            if not observation.is_file():
                return False
            try:
                native = json.loads(observation.read_bytes())
            except ValueError:
                return False
            identity = native.get("process", {})
            if native.get("pid") == game.pid and identity.get("library_sha256") == \
                    prepared["library"]["sha256"]:
                receipt["observed"] = True
                return True
            return False

        if not _probe_loop(game, command, receipt, deadline, stopped,
                           [str(library), display["placement_library"], display["isolation_library"]],
                           complete):
            raise LaunchError("capture did not finalize with verified isolation and loaded libraries")
    except (OSError, ValueError, TimeoutError, LaunchError) as error:
        failure = str(error)
    finally:
        try:
            _settle(directory, game, settings, before, receipt, stopped, failure,
                    deadline, "capture")
        finally:
            if previous is not None:
                signal.signal(signal.SIGTERM, previous)
    return receipt


def _metal_live_config(report_path: Path, prepared: dict) -> dict:
    """The EU4_METAL_LIVE_CONFIG request the live shim parses. E.3a admits no
    shader-dependent path and no checkpoint: every checkpoint field stays at
    its disabled value (plan §2.1)."""
    return {
        "schema": "eu4-metal-live/v1",
        "report_path": str(report_path),
        "executable_sha256": prepared["executable"]["sha256"],
        "library_sha256": prepared["library"]["sha256"],
        "prepared_program_dir": "",
        "checkpoint_enabled": False,
        "omit_selected_op": False,
        "checkpoint_op_kind": 0,
        "checkpoint_target_role": 0,
        "match_ordinal": 0,
        "present_drain_timeout_ms": 0,
    }

def run_metal_live(prepared: dict, request: dict, directory: Path, *, executable: Path,
                   library: Path, duration: float, lease_fds: tuple[int, ...],
                   display_env: dict, cancelled=None) -> dict:
    """Run one bounded exclusive-Metal live session (E.3a). The owner writes the
    EU4_METAL_LIVE_CONFIG request, launches the pinned executable with the live
    dylib injected, verifies window isolation, and settles. The milestone report
    distinguishes engine shutdown, guard stop and shim failure; external
    termination and deadline expiry are reported as distinct outcomes and never
    claimed as in-process settlement."""
    deadline = time.monotonic() + duration
    directory = Path(directory).resolve(strict=True)
    admit_output(directory / "launch-receipt.json")
    if any(directory.iterdir()):
        raise LaunchError("metal live requires a fresh empty output directory")
    executable = executable.resolve()
    library = library.resolve()
    display = request["display"]
    if not lease_fds or not 1 <= duration <= 120 or display_env.get("EU4_DISPLAY_MODE") != "background":
        raise LaunchError("metal live requires the bounded background display session")
    _verify_identities(request, prepared, executable, library, display, "metal live")
    command = _display_command(display)
    report_path = directory / "milestone-report.json"
    config = _metal_live_config(report_path, prepared)
    config_path = directory / "metal-live-config.json"
    with config_path.open("x", encoding="utf-8") as file:
        json.dump(config, file, indent=2, sort_keys=True)
    env = dict(os.environ, **display_env)
    env.update(request["environment"])
    env["DYLD_INSERT_LIBRARIES"] += ":" + str(library)
    env["EU4_METAL_LIVE_CONFIG"] = str(config_path)
    settings = Path(request["settings_path"])
    before = settings.read_bytes() if settings.is_file() else None
    receipt = dict(prepared, request_sha256=sha256_bytes(json.dumps(config).encode()),
                   window_probes=[], settings=None, loaded=False,
                   protocol_outcome=None)
    stopping = False

    def cancel(_signum, _frame):
        nonlocal stopping
        stopping = True

    previous = signal.signal(signal.SIGTERM, cancel) if cancelled is None else None
    stopped = cancelled if cancelled is not None else lambda: stopping
    game = None
    failure = None
    try:
        with (directory / "game.stdout").open("xb") as stdout, \
                (directory / "game.stderr").open("xb") as stderr:
            if stopped() or deadline - time.monotonic() <= 10:
                raise LaunchError("metal live cancelled or expired before launch")
            game = subprocess.Popen([str(executable)], cwd=executable.parent, env=env,
                                    stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                    pass_fds=lease_fds, start_new_session=True)
        receipt["pid"] = game.pid

        def complete() -> bool:
            if not report_path.is_file():
                return False
            try:
                native = json.loads(report_path.read_bytes())
            except ValueError:
                return False
            if native.get("pid") != game.pid:
                return False
            if native.get("library_sha256") != prepared["library"]["sha256"]:
                return False
            status = native.get("status", "")
            if status in ("stopped", "shutdown", "failed"):
                receipt["protocol_outcome"] = status
                receipt["report"] = native
                return True
            return False

        if not _probe_loop(game, command, receipt, deadline, stopped,
                           [str(library), display["placement_library"], display["isolation_library"]],
                           complete):
            # No terminal milestone: the interval ended by cancellation,
            # deadline or external termination. Reachability beyond the last
            # observed event remains unknown (plan §4.2).
            receipt["protocol_outcome"] = "cancelled" if stopped() else "external"
    except (OSError, ValueError, TimeoutError, LaunchError) as error:
        failure = str(error)
    finally:
        try:
            _settle(directory, game, settings, before, receipt, stopped, failure,
                    deadline, "metal live")
        finally:
            if previous is not None:
                signal.signal(signal.SIGTERM, previous)
    return receipt


def _launch_evidence(pid_path: Path, observation_path: Path) -> tuple:
    pid = None
    source = None
    if pid_path.is_file():
        try:
            value = int(pid_path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            value = None
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            pid = value
            source = "pid-file"
    observation = None
    if observation_path.is_file():
        try:
            observation = json.loads(observation_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            observation = None
    declared = observation.get("pid") if isinstance(observation, dict) else None
    if not (isinstance(declared, int) and not isinstance(declared, bool)
            and declared > 0):
        declared = None
    status = observation.get("status") if isinstance(observation, dict) else None
    launch_failed = status == "launch-failed"
    conflict = None
    if pid is not None and declared is not None and pid != declared:
        conflict = "the retained pid records disagree"
    if pid is None and declared is not None:
        pid = declared
        source = "observation"
    return pid, source, not launch_failed, launch_failed, observation, conflict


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
        pid, source, possible, launch_failed, observation, conflict = (
            _launch_evidence(pid_path, observation_path))
        owner_exited = isinstance(observation, dict) and (
            observation.get("killed") is True)
        cleanup_error = None
        try:
            cleanup = _stop_game(
                None if conflict is not None else pid,
                owner_exited=owner_exited, deadline=deadline)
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
                     "pid": pid, "pid_source": source,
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
