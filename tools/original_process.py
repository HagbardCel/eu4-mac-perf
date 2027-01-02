"""Original-process admission, bounded ownership and cleanup for native observation."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time

from tools import process
from tools.evidence import (EvidenceError, admit_output, admitted_output_file,
                           sha256_bytes, sha256_file)

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "docs/knowledge/target.json"
LLDB = Path("/usr/bin/lldb")
TERMINATION_GRACE = 5.0
TRACE_FLUSH_RESERVE = 5.0
QUALIFIED_DISPLAY = (1920, 1200)
DEFAULT_WINDOW = (1728, 1117)
DEFAULT_MARGIN = 27


class LaunchError(RuntimeError):
    """The original-process launch or its identity prerequisites failed."""


class PrelaunchRefusal(LaunchError):
    """A direct owner refused before any child process could be created."""


def launch_arguments(value: object) -> list[str]:
    """Bounded, NUL-free arguments passed to the pinned executable."""
    if value is None:
        return []
    if not isinstance(value, (list, tuple)) or len(value) > 16:
        raise LaunchError("game arguments must be a list of at most 16 strings")
    arguments = []
    for item in value:
        if (not isinstance(item, str) or not item or "\0" in item
                or len(item) > 512):
            raise LaunchError("a game argument is malformed")
        if "userdir" in item:
            raise LaunchError("the live session owns the game's user directory")
        arguments.append(item)
    if sum(len(item) for item in arguments) > 4096:
        raise LaunchError("game arguments exceed the bounded length")
    return list(arguments)


def game_arguments(request: dict) -> list[str]:
    """The arguments of one launch, which always names its private user directory."""
    directory = request.get("user_directory")
    if not isinstance(directory, str) or not directory or re.search(r'[\s"\0]', directory):
        raise LaunchError("a launch requires a private user directory without spaces")
    return [f'--userdir="{directory}"', *launch_arguments(request.get("arguments"))]


def user_directory_used(directory: Path | str) -> bool:
    """Whether the game wrote its logs to this user directory."""
    return (Path(directory) / "logs").is_dir()


def _library_uuid(path: Path, *, handle_sigterm: bool = True,
                  cancelled=None, deadline: float | None = None) -> str | None:
    """The Mach-O UUID of one supplied library for the executing x86-64 slice.

    A universal artifact has one UUID per slice; the executing identity is the
    x86-64 one. A thin artifact whose output omits the architecture is accepted
    only when it reports a single UUID.
    """
    timeout = 10 if deadline is None else min(10.0, max(0.001, deadline - time.monotonic()))
    try:
        completed = process.run(["dwarfdump", "--uuid", str(path)], timeout=timeout,
                                handle_sigterm=handle_sigterm,
                                cancelled=cancelled)
    except (OSError, TimeoutError):
        return None
    except SystemExit as error:
        if cancelled is not None and cancelled():
            raise TimeoutError("library UUID query cancelled") from error
        raise
    if completed.returncode != 0:
        return None
    candidates = []
    for line in (completed.stdout or "").splitlines():
        match = re.match(r"^UUID:\s*([0-9A-Fa-f-]+)\s*(?:\(([^)]*)\))?", line)
        if match is None:
            continue
        candidates.append((match.group(1), (match.group(2) or "").strip()))
    executing = [value for value, arch in candidates if arch == "x86_64"]
    if executing:
        return executing[0] if len(executing) == 1 else None
    archless = [value for value, arch in candidates if not arch]
    return archless[0] if len(archless) == 1 and len(candidates) == 1 else None


def prepare(*, exe: Path, placement: Path, isolate: Path, window_pos: str,
            display_name: str, display_id: str, window_size: str, margin: str,
            display_origin: str, display_size: str,
            window_probe: Path | None, handle_sigterm: bool = True,
            cancelled=None, deadline: float | None = None,
            main_display_id: str | None = None,
            pixel_width: int | None = None, pixel_height: int | None = None,
            arguments: object = None) -> dict:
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
    placement_uuid = _library_uuid(placement, handle_sigterm=handle_sigterm,
                                   cancelled=cancelled, deadline=deadline)
    isolate_uuid = _library_uuid(isolate, handle_sigterm=handle_sigterm,
                                 cancelled=cancelled, deadline=deadline)
    if not placement_uuid or not isolate_uuid:
        raise LaunchError("display library UUIDs are unavailable")
    if window_probe is not None:
        window_probe = Path(window_probe).expanduser().resolve()
        if not window_probe.is_file():
            raise LaunchError("the window probe is absent")
    environment = {
        "DYLD_INSERT_LIBRARIES": f"{placement.resolve()}:{isolate.resolve()}",
        "SDL_AUDIODRIVER": "dummy",
        "SDL_VIDEO_WINDOW_POS": window_pos,
        "EU4_DISPLAY_MODE": "background",
        "EU4_DISPLAY_NAME": display_name,
        "EU4_DISPLAY_ID": display_id,
        "EU4_DISPLAY_WINDOW_SIZE": window_size,
        "EU4_DISPLAY_MARGIN": margin,
    }
    game_arguments = launch_arguments(arguments)
    return {
        "schema": "native-function-request/v1",
        "executable": str(exe),
        "executable_sha256": digest,
        "environment": environment,
        **({"arguments": game_arguments} if game_arguments else {}),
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
            **({"main_display_id": main_display_id,
                "pixel_width": pixel_width, "pixel_height": pixel_height}
               if main_display_id is not None else {}),
        },
    }


def _process_state(pid: int, *, handle_sigterm: bool = True,
                   timeout: float = 2) -> str | None:
    """The simple process state of an acquired pid, or None when unobservable."""
    try:
        completed = process.run(["ps", "-o", "stat=", "-p", str(pid)], timeout=timeout,
                                handle_sigterm=handle_sigterm)
    except (OSError, TimeoutError):
        return None
    if completed.returncode == 1:
        return ""
    if completed.returncode != 0:
        return None
    state = (completed.stdout or "").strip()
    return state or None


def _alive(pid: int, *, handle_sigterm: bool = True,
           timeout: float = 2) -> bool | None:
    """Whether the acquired pid is running; None when the state is unavailable."""
    state = _process_state(pid, handle_sigterm=handle_sigterm, timeout=timeout)
    if state is None:
        return None
    if not state:
        return False
    return not state.startswith("Z")


def _stop_game(pid: int | None, *, owner_exited: bool, deadline: float,
               handle_sigterm: bool = True) -> dict:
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
    def query():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        return _alive(pid, handle_sigterm=handle_sigterm,
                      timeout=max(0.01, min(2.0, remaining)))

    alive = query()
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
            alive = query()
            if alive is None:
                record["reason"] = "the acquired process state became unavailable"
                return record
            if not alive:
                record["terminated"] = True
                return record
            time.sleep(min(0.1, max(0.0, stop - time.monotonic())))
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


def _display_command(display: dict) -> list[str]:
    """The window-probe command that verifies placement and isolation."""
    command = [display["window_probe"]]
    for flag, key in (("window-pos", "window_pos"), ("window-size", "window_size"),
                      ("display-id", "id"), ("display-origin", "origin"), ("display-size", "size")):
        command += [f"--{flag}", str(display[key])]
    if display.get("main_display_id") is not None:
        command += ["--main-display-id", str(display["main_display_id"])]
    if display.get("pixel_width") is not None and display.get("pixel_height") is not None:
        command += ["--display-pixel-width", str(display["pixel_width"]),
                    "--display-pixel-height", str(display["pixel_height"])]
    return command


def _verify_identities(request: dict, prepared: dict, executable: Path, library: Path,
                       display: dict, protocol: str, candidate: Path | None = None) -> None:
    """The pinned executable, injected libraries and display library identities."""
    actual = {"executable": executable, "library": candidate or library}
    if "observer" in prepared:
        actual["observer"] = library
    for role, path in actual.items():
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


def _pos_int(value) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _display_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError
    result = int(value, 10) if isinstance(value, str) else value
    if result <= 0:
        raise ValueError
    return result


def _display_dimensions(text: object) -> tuple[float, float]:
    parts = str(text).lower().split("x")
    if len(parts) != 2:
        raise ValueError
    values = (float(parts[0]), float(parts[1]))
    if not all(math.isfinite(value) and value > 0 for value in values):
        raise ValueError
    return values


def qualified_display_values(display_id, main_display_id, width, height,
                             pixel_width, pixel_height, origin_x, origin_y,
                             *, mode_width=None, mode_height=None,
                             main=False, hidpi=False, valid=True) -> dict:
    """The one constraint check for qualified logical, mode and pixel extents."""
    try:
        target = _display_int(display_id)
        primary = _display_int(main_display_id)
        if (target == primary or main is not False or hidpi is not False
                or valid is not True):
            raise ValueError
        mode = (width, height) if mode_width is None and mode_height is None else (mode_width, mode_height)
        values = (float(width), float(height), float(mode[0]), float(mode[1]),
                  float(pixel_width), float(pixel_height),
                  float(origin_x), float(origin_y))
        if (not all(math.isfinite(value) for value in values)
                or values[:6] != (*QUALIFIED_DISPLAY,) * 3):
            raise ValueError
    except (TypeError, ValueError, IndexError):
        raise LaunchError("the window probe has no qualified display expectation") from None
    return {"display_id": target, "main_display_id": primary,
            "pixel_width": _display_int(pixel_width),
            "pixel_height": _display_int(pixel_height),
            "main": main, "hidpi": hidpi, "valid": valid,
            "origin_x": values[6], "origin_y": values[7],
            "width": values[0], "height": values[1],
            "mode_width": values[2], "mode_height": values[3]}


def qualified_display_expectation(display: object) -> dict:
    """Parse one request display and apply the single qualification constraints."""
    try:
        if not isinstance(display, dict):
            raise ValueError
        origin = [float(part) for part in str(display["origin"]).split(",")]
        size = _display_dimensions(display["size"])
        if len(origin) != 2:
            raise ValueError
        return qualified_display_values(
            display["id"], display["main_display_id"], size[0], size[1],
            display["pixel_width"], display["pixel_height"], origin[0], origin[1])
    except (KeyError, TypeError, ValueError):
        raise LaunchError("the window probe has no qualified display expectation") from None


def verify_display_observation(observed: object, display: dict) -> None:
    """Require every sample to preserve the qualified display's primary and mode."""
    expected = qualified_display_expectation(display)
    if not isinstance(observed, dict):
        raise LaunchError("the window probe has no display observation")
    for key in ("display_id", "main_display_id", "pixel_width", "pixel_height"):
        if type(observed.get(key)) is not int or observed[key] != expected[key]:
            raise LaunchError("the window probe display continuity changed")
    for key in ("main", "hidpi", "valid"):
        if observed.get(key) is not expected[key]:
            raise LaunchError("the window probe display continuity changed")
    for key in ("origin_x", "origin_y", "width", "height", "mode_width", "mode_height"):
        actual = observed.get(key)
        if (isinstance(actual, bool) or not isinstance(actual, (int, float))
                or not math.isfinite(actual) or abs(actual - expected[key]) > 0.5):
            raise LaunchError("the window probe display continuity changed")


def verify_window_observation(sample: object, pid: int, display: dict, *,
                              allow_pre_window: bool = False) -> str:
    """Require one acquired window sample to satisfy placement or pre-window isolation."""
    if not isinstance(sample, dict):
        raise LaunchError("the window observation is missing")
    if sample.get("pid") != pid:
        raise LaunchError("the window observation does not establish the acquired process")
    if sample.get("frontmost_is_target") is not False:
        raise LaunchError("the game window is frontmost during acquisition")
    verify_display_observation(sample.get("display"), display)
    if sample.get("ok") is True:
        if sample.get("on_display") is not True:
            raise LaunchError("the game window is not on the qualified display")
        return "placed"
    checks = sample.get("checks")
    count = sample.get("window_count")
    all_layers = sample.get("all_layer_window_count")
    if (allow_pre_window and sample.get("ok") is False and isinstance(checks, dict)
            and checks.get("display") is True and checks.get("foreground") is True
            and type(count) is int and count == 0
            and type(all_layers) is int and all_layers == 0
            and sample.get("windows") == []
            and sample.get("conflicting_windows") == []
            and sample.get("game_window") is None):
        return "pre_window"
    failed = (",".join(sorted(key for key, value in checks.items() if value is not True))
              if isinstance(checks, dict) else "")
    detail = ", ".join(part for part in (
        f"window_count={count}" if type(count) is int else "",
        f"all_layer_window_count={all_layers}" if type(all_layers) is int else "",
        f"failed={failed}" if failed else "") if part)
    raise LaunchError(f"the window placement checks did not all hold ({detail})"
                      if detail else "the window placement checks did not all hold")

def _probe_placement(sample: dict, pid: int | None, placed: bool,
                     display: dict | None = None) -> bool:
    """Return the next placement state or reject the observation."""
    expected = _pos_int(pid)
    if display is not None:
        verify_display_observation(sample.get("display") if isinstance(sample, dict) else None,
                                   display)
    if isinstance(sample, dict) and expected is not None and \
            _pos_int(sample.get("pid")) == expected:
        checks = sample.get("checks")
        count, ok = sample.get("window_count"), sample.get("ok")
        if isinstance(checks, dict) and checks.get("foreground") is True and checks.get("display") is True:
            if type(count) is int and count == 0 and ok is False and not placed:
                return False
            if type(count) is int and count == 1 and checks.get("containment") is True and \
                    checks.get("one_window") is True and (ok is True or (ok is False and not placed)):
                return ok
    raise LaunchError("actual game window isolation failed")


def _probe_key(sample: object) -> tuple:
    """State/geometry key for compacting consecutive steady-state window probes."""
    if not isinstance(sample, dict):
        return (None,)
    gw = sample.get("game_window")
    gw_key = ((gw.get("window_id"), gw.get("x"), gw.get("y"),
               gw.get("width"), gw.get("height"))
              if isinstance(gw, dict) else None)
    checks = sample.get("checks")
    disp = sample.get("display")
    return (sample.get("pid"), sample.get("ok"), sample.get("on_display"),
            sample.get("frontmost_is_target"), sample.get("window_count"),
            sample.get("all_layer_window_count"), gw_key,
            tuple(sorted(checks.items())) if isinstance(checks, dict) else None,
            tuple(sorted(disp.items())) if isinstance(disp, dict) else None)


def _record_probe(receipt: dict, sample: object) -> None:
    """Retain every state transition plus the latest sample of each steady run."""
    receipt["window_probe_count"] = receipt.get("window_probe_count", 0) + 1
    probes = receipt["window_probes"]
    key = _probe_key(sample)
    if len(probes) >= 2 and _probe_key(probes[-1]) == key and _probe_key(probes[-2]) == key:
        probes[-1] = sample
    else:
        probes.append(sample)


def _probe_loop(game, command: list[str], receipt: dict, deadline: float, stopped,
                loaded_paths: list[str], complete, display: dict, user_directory: str, *,
                require_placement_for_lsof: bool = True) -> tuple[bool, str]:
    """Shared window-isolation monitoring loop."""
    placed = False
    while not stopped() and game.poll() is None and (remaining := deadline - time.monotonic()) > 12:
        result = process.run(command + ["--pid", str(game.pid)], timeout=2,
                             handle_sigterm=False)
        sample = json.loads(result.stdout)
        # A completed or exiting process can tear down its window during shutdown.
        if placed and isinstance(sample, dict) and sample.get("window_count") == 0 and \
                sample.get("all_layer_window_count", 0) == 0:
            exited = game.poll() is not None
            if not exited and not complete(placed):
                try:
                    game.wait(timeout=min(0.5, max(0.0, remaining - 10)))
                except subprocess.TimeoutExpired:
                    pass
                exited = game.poll() is not None
            if exited or complete(placed):
                _probe_placement(sample, game.pid, False, display)
                break
        _record_probe(receipt, sample)
        placed = _probe_placement(sample, game.pid, placed, display)
        receipt["isolated"] = placed
        # Without it the game would run with the operator's settings and files.
        if sample["window_count"] and not user_directory_used(user_directory):
            raise LaunchError("the game does not use its private user directory")
        if (placed or not require_placement_for_lsof) and not receipt["loaded"] and \
                not stopped() and (remaining := deadline - time.monotonic()) > 12:
            maps = process.run(["/usr/sbin/lsof", "-a", "-p", str(game.pid), "-d", "txt", "-Fn"],
                               timeout=2, handle_sigterm=False)
            lines = set(maps.stdout.splitlines())
            receipt["loaded"] = all("n" + path in lines for path in loaded_paths)
            if receipt["loaded"]:
                receipt["loaded_paths"] = list(loaded_paths)
        if complete(placed):
            return True, "complete"
        time.sleep(0.25)
    if stopped():
        return False, "cancelled"
    if complete(placed):
        return True, "complete"
    return False, "exited" if game.poll() is not None else "deadline"


def _verify_probe_samples(probes: list, pid: int, problems: list[str],
                          display: dict | None = None) -> None:
    """Shared window-isolation probe witness check across GL and Metal receipts."""
    if not isinstance(probes, list) or not probes:
        problems.append("the launch receipt contains no window isolation probes")
        return
    placed = False
    try:
        for sample in probes:
            placed = _probe_placement(sample, pid, placed, display)
    except LaunchError as error:
        problems.append(str(error))
        return
    if not placed:
        problems.append("the final window probe did not establish containment")


def verify_launch_receipt(launch: dict, request: dict, request_sha256: str,
                          pid: int | None, problems: list[str], *,
                          require_observed: bool,
                          config_sha256: str | None = None) -> None:
    """Shared launch-receipt validation across GL capture and Metal live."""
    if launch.get("request_sha256") != request_sha256:
        problems.append("the launch receipt is not bound to request.json")
    if config_sha256 is not None and launch.get("config_sha256") != config_sha256:
        problems.append("the launch receipt is not bound to metal-live-config.json")
    if launch.get("scenario") != request.get("scenario") and (
            launch.get("scenario") is not None or request.get("scenario") is not None):
        problems.append("the launch receipt scenario differs from the request")
    if launch.get("mode") != request.get("mode"):
        problems.append("the launch receipt mode differs from the request")
    if request.get("mode") == "gl-shadow" and \
            launch.get("selection") != request.get("selection"):
        problems.append("the launch receipt shadow limits differ from the request")
    launch_pid = _pos_int(launch.get("pid"))
    if launch_pid is None:
        problems.append("the launch receipt has no positive process identity")
    observed_pid = _pos_int(pid)
    if require_observed and observed_pid is None:
        problems.append("the observation has no positive process identity")
    elif pid is not None and observed_pid is None:
        problems.append("the observed process identity is not positive")
    elif launch_pid is not None and observed_pid is not None and launch_pid != observed_pid:
        problems.append("the launch receipt pid disagrees with the observed process")
    roles = ["executable", "library"] + (["observer"] if "observer" in request else [])
    if any(launch.get(role) != request.get(role) for role in roles):
        problems.append("the launch receipt executable or library differs from the request")
    if launch.get("loaded") is not True:
        problems.append("required injected libraries were not verified as loaded")
    if request.get("observer") is not None:
        loaded = launch.get("loaded_paths")
        entries = [request[role] if isinstance(request.get(role), dict) else {}
                   for role in ("library", "observer")]
        required = [entry.get("path") for entry in entries
                    if isinstance(entry.get("path"), str) and entry["path"]]
        if len(required) != 2 or not isinstance(loaded, list) or \
                any(path not in loaded for path in required):
            problems.append("both injected libraries were not retained as loaded")
    if require_observed and launch.get("observed") is not True:
        problems.append("the launch receipt did not record a verified observation")
    if launch.get("failure") is not None:
        problems.append(f"launch failure recorded: {launch['failure']}")
    if direct_launch_state(launch) != "terminated":
        problems.append("the direct launch did not establish consistent owned termination")
    if launch.get("isolated") is not True:
        problems.append("window placement/isolation was not established")
    expected_display = request.get("display")
    carried_display = launch.get("display")
    if (isinstance(expected_display, dict) and isinstance(carried_display, dict)
            and expected_display != carried_display):
        problems.append("the launch receipt display expectation differs")
    display = expected_display if isinstance(expected_display, dict) else carried_display
    if not isinstance(display, dict):
        problems.append("the launch receipt has no qualified display expectation")
    elif launch_pid is not None:
        _verify_probe_samples(launch.get("window_probes") or [], launch_pid, problems,
                              display)


def direct_launch_state(receipt: dict | None) -> str:
    """Classify the direct child from one consistent receipt fact set."""
    cleanup = receipt.get("cleanup") if isinstance(receipt, dict) else None
    if not isinstance(cleanup, dict):
        return "uncertain"
    started = cleanup.get("started")
    terminated = cleanup.get("terminated")
    reaped = cleanup.get("reaped")
    pid = _pos_int(receipt.get("pid"))
    if (type(started) is not bool or type(terminated) is not bool
            or type(reaped) is not bool or cleanup.get("identity_mismatch") is True):
        return "uncertain"
    if started is False:
        return "not_started" if pid is None and terminated is True and reaped is False else "uncertain"
    if pid is not None and terminated is True and reaped is True:
        return "terminated"
    return "uncertain"


def _settle(directory: Path, game, receipt: dict, stopped, failure: str | None,
            deadline: float, protocol: str, *, finalize,
            wait_for_native_exit: bool = False) -> dict:
    """The one cleanup owner: terminate, reap, record exit status, run the
    protocol evaluator (if supplied) and write launch-receipt.json."""
    cleanup = {"started": game is not None, "identity_mismatch": False,
               "terminated": False, "reaped": False}
    try:
        if game:
            rc = game.poll()
            terminated_by_owner = False
            sigkill = False
            if rc is None and wait_for_native_exit and not stopped():
                try:
                    rc = game.wait(timeout=max(0, min(0.5, deadline - time.monotonic())))
                except subprocess.TimeoutExpired:
                    rc = game.poll()
            def wait_for(timeout):
                try:
                    return game.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    return game.poll()

            if rc is None:
                try:
                    os.kill(game.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    rc = game.poll()
                else:
                    terminated_by_owner = True
                if rc is None:
                    rc = wait_for(max(0, min(TERMINATION_GRACE, deadline - time.monotonic())))
                    if rc is None and terminated_by_owner:
                        # Recheck before escalating so an external kill racing with
                        # grace expiry is not attributed to owner escalation.
                        try:
                            os.kill(game.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            rc = game.poll()
                        else:
                            sigkill = True
                        if rc is None:
                            rc = wait_for(max(0, min(2, deadline - time.monotonic())))
            cleanup["terminated_by_owner"] = terminated_by_owner
            cleanup["sigkill"] = sigkill
            cleanup["exit_code"] = rc
            cleanup["signal"] = (-rc if isinstance(rc, int) and rc < 0 else None)
            cleanup["terminated"] = game.poll() is not None
            cleanup["reaped"] = cleanup["terminated"]
        else:
            cleanup["terminated"] = True
    except (OSError, subprocess.TimeoutExpired) as error:
        cleanup["reason"] = str(error)
    receipt.update(cleanup=cleanup,
                   failure=f"{protocol} cancelled" if stopped() else failure)
    finalize(receipt)
    with (directory / "launch-receipt.json").open("x", encoding="utf-8") as file:
        json.dump(receipt, file, indent=2, sort_keys=True)
    return receipt


def _run_monitored(prepared: dict, request: dict, directory: Path, *,
                   executable: Path, library: Path, duration: float,
                   lease_fds: tuple[int, ...], cancelled, protocol: str,
                   env_var: tuple[str, str], receipt_extra: dict,
                   require_placement_for_lsof: bool, complete_fn,
                   on_incomplete=None, finalize, native_exit: bool = False,
                   candidate: Path | None = None) -> dict:
    """Shared direct-launch monitor/cleanup lifecycle for GL capture & Metal live."""
    try:
        deadline = time.monotonic() + duration
        executable = executable.resolve()
        library = library.resolve()
        candidate = candidate.resolve() if candidate is not None else None
        display = request["display"]
        environment = request.get("environment")
        if (not lease_fds or not 1 <= duration <= 120
                or not isinstance(environment, dict)
                or environment.get("EU4_DISPLAY_MODE") != "background"):
            raise LaunchError(f"{protocol} requires the bounded background display session")
        _verify_identities(request, prepared, executable, library, display, protocol, candidate)
        qualified_display_expectation(display)
        command = _display_command(display)
        env = dict(os.environ)
        env.update(environment)
        if prepared.get("mode") in ("gl-live", "gl-shadow"):
            from tools import candidate as artifacts
            env.update(artifacts.gl_live_environment(
                prepared["executable"]["sha256"], prepared.get("site"),
                shadow=prepared.get("mode") == "gl-shadow"))
        libraries = [library] + ([candidate] if candidate is not None else [])
        env["DYLD_INSERT_LIBRARIES"] += ":" + ":".join(str(path) for path in libraries)
        env[env_var[0]] = env_var[1]
        scenario = {}
        if isinstance(request.get("scenario"), dict):
            scenario.update(request["scenario"])
        if request.get("arguments"):
            scenario["arguments"] = list(request["arguments"])
        receipt = {key: value for key, value in prepared.items() if key != "scenario"}
        receipt.update(display=display, window_probes=[], isolated=False,
                       loaded=False, stopping_reason="not_started",
                       audio_driver=env.get("SDL_AUDIODRIVER"),
                       **({"scenario": scenario} if scenario else {}), **receipt_extra)
        complete = lambda placed: complete_fn(receipt, placed)
        stopping = False

        def cancel(_signum, _frame):
            nonlocal stopping
            stopping = True

        previous = signal.signal(signal.SIGTERM, cancel) if cancelled is None else None
        stopped = cancelled if cancelled is not None else lambda: stopping
    except Exception as error:
        raise PrelaunchRefusal(str(error)) from error
    game = None
    failure, done = None, False
    try:
        with (directory / "game.stdout").open("xb") as stdout, \
                (directory / "game.stderr").open("xb") as stderr:
            if stopped() or deadline - time.monotonic() <= 12:
                raise LaunchError(f"{protocol} cancelled or expired before launch")
            game = subprocess.Popen(
                [str(executable), *game_arguments(request)],
                cwd=executable.parent, env=env,
                stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                pass_fds=lease_fds, start_new_session=True)
        receipt["pid"] = game.pid
        done, receipt["stopping_reason"] = _probe_loop(
            game, command, receipt, deadline, stopped,
            [str(path) for path in libraries] +
            [display["placement_library"], display["isolation_library"]],
            complete, display, request["user_directory"],
            require_placement_for_lsof=require_placement_for_lsof)
        if not done and on_incomplete is not None:
            on_incomplete(receipt, stopped())
    except (OSError, ValueError, TimeoutError, LaunchError) as error:
        failure = str(error)
        receipt["stopping_reason"] = "failed"
    finally:
        try:
            _settle(directory, game, receipt, stopped, failure,
                    deadline, protocol, finalize=finalize,
                    wait_for_native_exit=(native_exit or receipt.get("gl_refusal") is True)
                    and done and failure is None)
        finally:
            if previous is not None:
                signal.signal(signal.SIGTERM, previous)
    return receipt


def run_capture(request: dict, directory: Path, *, executable: Path, library: Path,
                candidate: Path | None = None, duration: float,
                lease_fds: tuple[int, ...], cancelled=None) -> dict:
    """Run one prepared rendering acquisition inside an operator-held display lease."""
    try:
        directory = Path(directory).resolve(strict=True)
        admit_output(directory / "launch-receipt.json")
        blobs = directory / "blobs"
        if {member.name for member in directory.iterdir()} != {"request.json", "blobs"} or \
                blobs.is_symlink() or not blobs.is_dir() or any(blobs.iterdir()):
            raise LaunchError("capture requires a fresh prepared request directory")
        request_bytes = admitted_output_file(directory / "request.json", directory).read_bytes()
        prepared = json.loads(request_bytes)
        if not isinstance(prepared, dict):
            raise LaunchError("capture request is not an object")
    except Exception as error:
        raise PrelaunchRefusal(str(error)) from error
    observation = directory / "observation.json"

    def complete(receipt: dict, placed: bool) -> bool:
        if not (placed and receipt["loaded"] and observation.is_file()):
            return False
        try:
            native = json.loads(observation.read_bytes())
        except ValueError:
            return False
        if not isinstance(native, dict):
            return False
        identity = native.get("process")
        if not isinstance(identity, dict):
            return False
        if prepared.get("mode") in ("gl-live", "gl-shadow"):
            matched = (identity.get("library_sha256") == prepared["observer"]["sha256"] and
                       identity.get("candidate_library_sha256") == prepared["library"]["sha256"] and
                       identity.get("candidate_loaded") is True)
        else:
            matched = identity.get("library_sha256") == prepared["library"]["sha256"]
        if native.get("pid") == receipt["pid"] and matched:
            if "gl_refusal" in native:
                from tools.candidate import gl_refusal
                try:
                    if prepared.get("mode") != "gl-live":
                        return False
                    gl_refusal(native, prepared.get("site"))
                except ValueError:
                    return False
                receipt["gl_refusal"] = True
            receipt["observed"] = True
            return True
        return False

    def on_incomplete(receipt: dict, is_stopped: bool) -> None:
        if (not is_stopped and receipt.get("isolated") is True
                and receipt.get("loaded") is True
                and receipt.get("stopping_reason") in ("deadline", "exited")):
            return
        raise LaunchError("capture did not finalize with verified isolation and loaded libraries")

    def finalize(receipt: dict) -> None:
        digest = None
        if observation.is_file():
            try:
                digest = sha256_bytes(
                    admitted_output_file(observation, directory).read_bytes())
            except (EvidenceError, OSError):
                digest = None
            if digest is not None:
                receipt["observation_sha256"] = digest
        _, outcome_problems = launch_process_outcome(receipt, gl_refused=receipt.get("gl_refusal") is True)
        receipt["ok"] = bool(
            receipt.get("observed") is True and digest is not None
            and not outcome_problems and receipt.get("failure") is None)

    return _run_monitored(
        prepared, request, directory, executable=executable, library=library,
        candidate=candidate,
        duration=duration, lease_fds=lease_fds,
        cancelled=cancelled, protocol="capture",
        env_var=("EU4_GL_CAPTURE_REQUEST", str(directory / "request.json")),
        receipt_extra={"request_sha256": sha256_bytes(request_bytes), "observed": False},
        require_placement_for_lsof=True, complete_fn=complete, on_incomplete=on_incomplete,
        finalize=finalize)


DIRECT_SELECTORS = ("start_clear", "mode", "first", "count", "caller_rva", "submissions")


def metal_experiment(selection: object) -> str | None:
    """The single mutually exclusive classification of a Metal selection."""
    if not isinstance(selection, dict):
        return None
    if "function" in selection:
        return "resolve" if not selection.keys() & {
            "present_indices", "start_clear", "mode", "first", "count",
            "submissions"} else None
    if "present_indices" in selection:
        return "presentation" if not selection.keys() & {
            "start_clear", "mode", "first", "count", "caller_rva",
            "submissions"} else None
    if selection.keys() & set(DIRECT_SELECTORS):
        return "direct"
    return "ordinary" if not selection else None


def _metal_live_config(report_path: Path, prepared: dict) -> dict:
    """The one native Metal configuration derived from an admitted request."""
    config = {
        "schema": "eu4-metal-live/v1",
        "report_path": str(report_path),
        "executable_sha256": prepared["executable"]["sha256"],
        "library_sha256": prepared["library"]["sha256"],
    }
    selection = prepared.get("selection", {})
    experiment = metal_experiment(selection)
    if experiment is None:
        raise ValueError("the Metal selection mixes or omits an experiment type")
    for key in ("max_bytes", "duration_ms"):
        if key in selection:
            config[key] = selection[key]
    if experiment == "presentation":
        config["present_indices"] = selection["present_indices"]
        if selection.get("intent") == "workload":
            config["workload_operations"] = selection.get("max_operations", 4096)
    elif experiment == "resolve":
        config["effect"] = {key: selection[key] for key in
                            ("function", "caller_rva", "occurrence", "resource", "phase")}
    elif experiment == "direct":
        for key in DIRECT_SELECTORS:
            if key in selection:
                config[key] = selection[key]
        config["workload_operations"] = selection.get(
            "max_operations", max(4096, selection.get("submissions", 1)))
    binding = prepared.get("prepared_programs")
    if isinstance(binding, dict):
        config["prepared_programs_dir"] = binding["directory"]
        config["prepared_association_sha256"] = binding["association_sha256"]
    return config


def metal_report_identity(report, pid: int | None, prepared: dict,
                          config_sha256: str) -> str | None:
    """Why a parsed native report is not the identity-bound report, or None."""
    if not isinstance(report, dict):
        return "the native report is not an object"
    if report.get("executable_identity_verified") is not True:
        return "the native report does not verify executable identity"
    expected = (
        ("schema", "eu4-metal-live-report/v1"),
        ("request_sha256", config_sha256),
        ("executable_sha256", prepared["executable"]["sha256"]),
        ("library_sha256", prepared["library"]["sha256"]),
    )
    for key, value in expected:
        if report.get(key) != value:
            return f"the native report {key} differs"
    if pid is not None and report.get("pid") != pid:
        return "the native report does not name the acquired process"
    return None


def read_metal_report(report_path: Path, pid: int | None, prepared: dict,
                      config_sha256: str) -> dict | None:
    if not report_path.is_file():
        return None
    try:
        native = json.loads(report_path.read_bytes())
    except ValueError:
        return None
    if not isinstance(native, dict):
        return None
    if metal_report_identity(native, pid, prepared, config_sha256) is not None:
        return None
    return native


EXCLUSIVE_METAL_COUNTERS = ("gl_trap_count", "prohibited_gl_count",
                            "invariant_failure_count", "premature_stop_count")


def metal_evidence_problems(report: dict) -> tuple[list[str], list[str]]:
    """Exclusive-Metal proof and terminal consistency shared by trace and capture."""
    evidence: list[str] = []
    for key in EXCLUSIVE_METAL_COUNTERS:
        value = report.get(key)
        if type(value) is not int:
            evidence.append(f"native Metal {key} is missing or malformed")
        elif value != 0:
            evidence.append(f"native Metal {key} is nonzero")
    if report.get("terminal_failure") is not False:
        evidence.append("the native Metal report records a terminal failure")
    terminal: list[str] = []
    status = report.get("status")
    boundary, disposition = report.get("boundary_kind"), report.get("boundary_disposition")
    entered, completed = report.get("shutdown_entered"), report.get("shutdown_completed")
    guard_ok = (boundary == disposition == "expected_unsupported_engine_boundary" and
                isinstance(report.get("boundary"), str) and bool(report["boundary"]))
    state_ok = None
    if status == "shutdown":
        state_ok = (boundary is None and disposition is None and
                    report.get("context_active") is False and
                    entered is True and completed is True)
    elif status == "initialized":
        state_ok = (boundary is None and disposition is None and
                    report.get("context_active") is True and
                    entered is False and completed is False)
    elif status == "stopped":
        state_ok = (guard_ok and report.get("context_active") is True and
                    entered is False and completed is False)
    else:
        evidence.append(f"native Metal report status {status!r} is not an admitted observation state")
    if state_ok is False or (
            state_ok is not None and report.get("init_succeeded") is not True):
        terminal.append("the native Metal report terminal state is incomplete or contradictory")
    return evidence, terminal


def metal_report_observation(report: dict | None) -> tuple[dict, list[str]]:
    """Report the observed native Metal boundary separately from acceptance."""
    if not isinstance(report, dict):
        return {}, ["the native Metal report is missing or unreadable"]
    events = report.get("events") if isinstance(report.get("events"), list) else None
    kind = report.get("boundary_kind")
    terminal = (next((item for item in reversed(events)
                      if isinstance(item, dict) and item.get("kind") == kind), None)
                if events and isinstance(kind, str) else None)
    if terminal is None and events and isinstance(events[-1], dict) and kind is not None:
        terminal = events[-1]
    summary = {
        "status": report.get("status"), "phase": report.get("phase"),
        "boundary_kind": kind,
        "boundary_disposition": report.get("boundary_disposition"),
        "boundary": report.get("boundary"), "boundary_rva": report.get("boundary_rva"),
        "caller_rva": report.get("caller_rva"),
        "ops_executed": report.get("ops_executed"),
        "boundary_reason": terminal.get("reason") if isinstance(terminal, dict) else None,
        "init_attempted": report.get("init_attempted") is True,
        "init_succeeded": report.get("init_succeeded") is True,
        "handoff_verified": report.get("handoff_verified") is True,
        "context_active": report.get("context_active") is True,
        "shutdown_entered": report.get("shutdown_entered") is True,
        "shutdown_completed": report.get("shutdown_completed") is True,
        "events": len(events) if events is not None else None,
    }
    issues: list[str] = []
    if report.get("init_attempted") is not True:
        issues.append("initialization attempt was not recorded")
    if report.get("init_succeeded") is not True:
        issues.append("initialization did not succeed")
    if report.get("handoff_verified") is not True:
        issues.append("window CAMetalLayer handoff was not verified")
    return summary, issues


def launch_process_outcome(launch: dict, *, gl_refused: bool = False) -> tuple[str, list[str]]:
    """Classify one bounded launch's process outcome separately from cleanup."""
    cleanup = launch.get("cleanup")
    if not isinstance(cleanup, dict):
        return "failed", ["the launch cleanup record is missing or malformed"]
    if direct_launch_state(launch) != "terminated":
        return "failed", ["the launch termination record is not consistent"]
    if cleanup.get("terminated") is not True or cleanup.get("reaped") is not True:
        return "failed", ["process termination or reaping was not verified"]
    by_owner = cleanup.get("terminated_by_owner") is True
    rc, sig = cleanup.get("exit_code"), cleanup.get("signal")
    if gl_refused:
        if launch.get("mode") == "gl-live" and cleanup.get("terminated_by_owner") is False and rc == 4 and sig is None:
            return "reconstruction_refused", []
        return "failed", ["G refusal did not establish natural exit 4"]
    owner_sigkill = by_owner and cleanup.get("sigkill") is True
    allowed_owner_signals = {signal.SIGTERM, *((signal.SIGKILL,) if owner_sigkill else ())}
    if sig is not None and (not by_owner or sig not in allowed_owner_signals):
        return "crash", [f"subprocess crashed with signal {sig}"]
    if by_owner and type(rc) is int and (
        (rc, sig) in ((0, None), (-signal.SIGTERM, signal.SIGTERM))
        or (owner_sigkill and (rc, sig) == (-signal.SIGKILL, signal.SIGKILL))
    ):
        return "terminated", []
    if sig is None and type(rc) is int and rc == 0:
        return "exited", []
    return "failed", [f"unexpected process outcome (exit {rc!r})"]


def evaluate_metal_observation(prepared: dict, launch: dict,
                               report: dict | None, *,
                               request_sha256: str | None = None,
                               config_sha256: str | None = None) -> dict:
    """One operational and scientific evaluation shared by live settlement
    and cold inspection. Operational integrity never inherits a scientific
    expectation about the observed boundary."""
    integrity: list[str] = []
    process_outcome, outcome_problems = launch_process_outcome(launch)
    integrity.extend(outcome_problems)
    pid = _pos_int(launch.get("pid"))
    if pid is None or (isinstance(report, dict) and report.get("pid") != pid):
        integrity.append(
            "launch receipt and report do not establish a matching positive integer pid")
    verify_launch_receipt(
        launch, prepared,
        request_sha256 if request_sha256 is not None else launch.get("request_sha256", ""),
        pid, integrity, require_observed=False,
        config_sha256=config_sha256 if config_sha256 is not None else launch.get("config_sha256"))
    summary: dict = {}
    diagnostics: list[str] = []
    scientific_issues: list[str] = []
    scientific_status = "missing_report"
    if not isinstance(report, dict):
        scientific_issues.append("no valid identity-bound native report was observed")
    else:
        identity = metal_report_identity(
            report, pid, prepared,
            config_sha256 if config_sha256 is not None else launch.get("config_sha256"))
        if identity is not None:
            integrity.append(identity)
            scientific_status = "malformed_report"
        else:
            summary, issues = metal_report_observation(report)
            diagnostics.extend(issues)
            evidence, terminal = metal_evidence_problems(report)
            scientific_issues.extend(evidence)
            scientific_issues.extend(terminal)
            status, boundary = report.get("status"), report.get("boundary_kind")
            if status in ("failed", "installed") or boundary in ("shim_failed", "patch_failed"):
                scientific_status = "failed"
            elif terminal:
                scientific_status = "incomplete"
            else:
                scientific_status = (
                    status if isinstance(status, str) and status in ("shutdown", "initialized")
                    else "unsupported" if boundary is not None
                    else status if isinstance(status, str) and status else "unknown")
    if launch.get("stopping_reason") in ("deadline", "exited"):
        scientific_issues.append(
            "the native Metal experiment stopped before completion: "
            + str(launch["stopping_reason"]))
        if scientific_status in ("initialized", "stopped", "shutdown", "unsupported"):
            scientific_status = "incomplete"
    return {
        "operational": {"ok": not integrity, "problems": integrity,
                        "process_outcome": process_outcome},
        "observed": summary,
        "scientific": {"status": scientific_status, "problems": scientific_issues,
                       "diagnostics": diagnostics},
        "ok": (not integrity and not scientific_issues and
               scientific_status in ("initialized", "shutdown")),
    }


def run_metal_live(prepared: dict, request: dict, directory: Path, *, executable: Path,
                   library: Path, duration: float, lease_fds: tuple[int, ...],
                   cancelled=None) -> dict:
    """Run one bounded exclusive-Metal live session (`mode == 'metal-live'`),
    retaining request, native config, report, and launch receipt."""
    try:
        directory = Path(directory).resolve(strict=True)
        admit_output(directory / "launch-receipt.json")
        existing = {m.name for m in directory.iterdir()}
        if not existing.issubset({"request.json"}):
            raise LaunchError("metal live requires a fresh output directory")
        environment = request.get("environment")
        if (not lease_fds or not 1 <= duration <= 120
                or not isinstance(environment, dict)
                or environment.get("EU4_DISPLAY_MODE") != "background"):
            raise LaunchError("metal live requires the bounded background display session")
        req_path = directory / "request.json"
        if req_path.is_file():
            request_bytes = admitted_output_file(req_path, directory).read_bytes()
        else:
            request_bytes = (json.dumps(prepared, indent=2, sort_keys=True) + "\n").encode("utf-8")
            with req_path.open("xb") as file:
                file.write(request_bytes)
        req_sha = sha256_bytes(request_bytes)
        report_path = directory / "milestone-report.json"
        config = _metal_live_config(report_path, prepared)
        config_bytes = (json.dumps(config, indent=2, sort_keys=True) + "\n").encode("utf-8")
        config_path = directory / "metal-live-config.json"
        with config_path.open("xb") as file:
            file.write(config_bytes)
        config_sha = sha256_bytes(config_bytes)
    except Exception as error:
        raise PrelaunchRefusal(str(error)) from error

    selection = prepared.get("selection", {})
    experiment = metal_experiment(selection)
    indices = selection.get("present_indices") if experiment == "presentation" else None

    def complete(receipt: dict, placed: bool) -> bool:
        native = read_metal_report(report_path, receipt.get("pid"), prepared, config_sha)
        if native is None:
            return False
        if native.get("status") in ("stopped", "shutdown") or \
                native.get("boundary_kind") in ("shim_failed", "patch_failed"):
            return True
        if not (placed and receipt["loaded"]):
            return False
        if experiment == "resolve" and "effect" in config:
            destination = native.get("destination")
            if isinstance(destination, dict) and all(destination.get(k) == v
                                                     for k, v in config["effect"].items()):
                return True
        if experiment == "direct":
            if native.get("direct_failed") is True:
                return True
            observation = native.get("direct_observation")
            window = native.get("direct_window")
            if (isinstance(observation, dict) and isinstance(window, dict) and
                    isinstance(native.get("workload_sha256"), str) and
                    window.get("submissions") == selection.get("submissions", 1)):
                if "caller_rva" not in selection:
                    return True
                caller = window.get("caller_rva")
                try:
                    if isinstance(caller, str) and int(caller, 16) == selection["caller_rva"]:
                        return True
                except ValueError:
                    pass
        frames = native.get("presented_frames")
        if bool(indices and isinstance(frames, list) and
                [frame.get("index") for frame in frames if isinstance(frame, dict)] == indices):
            return True
        return native.get("deadline_exceeded") is True

    def settle_metal(receipt: dict) -> None:
        native, report_sha = None, None
        if report_path.is_file():
            try:
                report_bytes = report_path.read_bytes()
                report_sha = sha256_bytes(report_bytes)
                native = json.loads(report_bytes)
            except (OSError, ValueError):
                native = None
        evaluation = evaluate_metal_observation(
            prepared, receipt, native,
            request_sha256=receipt.get("request_sha256"),
            config_sha256=config_sha)
        receipt.update(ok=evaluation["operational"]["ok"],
                       operational=evaluation["operational"],
                       scientific=evaluation["scientific"],
                       observed_boundary=evaluation["observed"],
                       metal_report_sha256=report_sha,
                       problems=evaluation["operational"]["problems"] +
                                evaluation["scientific"]["problems"])

    return _run_monitored(
        prepared, request, directory, executable=executable, library=library,
        duration=duration, lease_fds=lease_fds,
        cancelled=cancelled, protocol="metal live",
        env_var=("EU4_METAL_LIVE_CONFIG", str(config_path)),
        receipt_extra={"request_sha256": req_sha, "config_sha256": config_sha,
                       "operational": {"ok": False, "problems": []},
                       "scientific": {"status": "unavailable", "problems": []},
                       "observed_boundary": {},
                       "problems": []},
        require_placement_for_lsof=False, complete_fn=complete, finalize=settle_metal,
        native_exit=True)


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
        out: Path, deadline: float | None = None,
        lease_fds: tuple[int, ...] = (), cancelled=None) -> tuple[dict, dict, Path]:
    """Run one LLDB script under the single deadline and unconditional owner.

    ``deadline`` is an absolute monotonic bound for the whole operation when the
    caller owns the experiment budget; otherwise the historical timeout plus a
    fixed reserve is used.
    """
    try:
        destination = admit_output(out)
        destination.mkdir(parents=True, exist_ok=True)
        request = dict(request)
        (destination / "request.json").write_text(
            json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        observation_path = destination / "observation.json"
        pid_path = destination / "game.pid"
    except Exception as error:
        raise PrelaunchRefusal(str(error)) from error
    started = time.monotonic()
    deadline = (time.monotonic() + timeout + 60 if deadline is None
                else float(deadline))
    cleanup_reserve = min(2.0 * TERMINATION_GRACE, 15.0)
    completed = None
    failure = None
    timed_out = False
    interrupted = None
    receipt_error = None
    spawned = [False]
    try:
        with tempfile.TemporaryDirectory(prefix="eu4-original-") as temporary:
            spec_path = Path(temporary) / "spec.json"
            budget = max(1.0, deadline - time.monotonic() - cleanup_reserve)
            inner_budget = max(1.0, budget - min(TRACE_FLUSH_RESERVE, budget / 4.0))
            spec = dict(request, exe=str(Path(exe).resolve()),
                        out=str(observation_path),
                        inner_budget=inner_budget, arguments=game_arguments(request))
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path),
                               EU4_REPO_ROOT=str(REPO_ROOT))
            command = [str(LLDB), "-b", "-o",
                       f"script exec(compile(open({str(script)!r}).read(), "
                       f"{str(script)!r}, 'exec'))"]
            try:
                completed = process.run(
                    command, timeout=budget,
                    cwd=str(Path(exe).resolve().parent), env=environment,
                    pass_fds=lease_fds, handle_sigterm=cancelled is None,
                    cancelled=cancelled,
                    on_spawn=lambda: spawned.__setitem__(0, True))
            except TimeoutError:
                timed_out = True
                failure = "LLDB exceeded the bounded trace budget"
            except OSError as error:
                failure = f"LLDB invocation failed: {error}"
            if completed is not None and completed.returncode != 0 and failure is None:
                failure = f"LLDB exited with status {completed.returncode}"
    except BaseException as error:  # cancellation and unexpected interruption
        interrupted = error
    finally:
        stdout, stderr = ((completed.stdout or "", completed.stderr or "")
                          if completed else ("", ""))
        pid, source, possible, launch_failed, observation, conflict = (
            _launch_evidence(pid_path, observation_path))
        if (completed is None and not spawned[0] and pid is None
                and observation is None and conflict is None
                and (interrupted is not None or failure is not None)):
            possible, launch_failed = False, True
        observed = observation if isinstance(observation, dict) else {}
        owner_exited = observed.get("killed") is True
        cleanup_error = None
        try:
            cleanup = _stop_game(
                None if conflict is not None else pid,
                owner_exited=owner_exited, deadline=deadline,
                handle_sigterm=cancelled is None)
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
        lifecycle = {"deadline_s": round(max(0.0, deadline - started), 3),
                     "cleanup_reserve_s": cleanup_reserve,
                     "failure": failure,
                     "lldb_return_code": completed.returncode if completed else None,
                     "debuggee_state": observed.get("debuggee_state"),
                     "debuggee_exit_status": observed.get("debuggee_exit_status"),
                     "timed_out": timed_out, "interrupted": interrupted is not None,
                     "launch_possible": possible, "launch_failed": launch_failed,
                     "pid": pid, "pid_source": source,
                     "cleanup_error": cleanup_error,
                     "observation_status": observed.get("status"),
                     "cleanup": cleanup}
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
    if receipt_error is not None:
        raise LaunchError(
            f"lifecycle receipt retention failed: {receipt_error}")
    if not observation_path.is_file():
        raise LaunchError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    return json.loads(observation_path.read_text(encoding="utf-8")), request, destination
