"""Operator-authorized live launch envelope.

One owner for the bounded launch conditions shared by rendering capture and
function observation: the host-wide lease, the qualified background display,
the pinned display identities, the private user directory, the experiment
deadline and the restoration receipts. The execution mechanism (direct native run or LLDB)
stays with its existing owner.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
import ctypes
import errno
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import sys
import time
import zipfile

from tools import original_process, process
from tools.evidence import sha256_bytes, sha256_file

DEFAULT_LEASE_DIR = Path("/tmp") / f"eu4-mac-perf-launch-lease-{os.getuid()}"
DEFAULT_DISPLAY = "EU4 Test"
QUALIFIED_DISPLAY = original_process.QUALIFIED_DISPLAY
DEFAULT_WINDOW = original_process.DEFAULT_WINDOW
DEFAULT_MARGIN = original_process.DEFAULT_MARGIN
# The operator's user directory. A launch reads mods and the flag cache from it
# and writes nothing there: the game gets a private one.
USER_DATA = Path.home() / "Documents/Paradox Interactive/Europa Universalis IV GOG"
# The settings every launch starts from, and the blocks a situation may change
# except for the values the display isolation depends on.
BASELINE = Path(__file__).resolve().parents[1] / "dsh/live-settings.txt"
GRAPHICS_BLOCKS = ("graphics", "mapRenderingOptions")
ISOLATION_SETTINGS = ("fullScreen", "borderless")
DEFAULT_MODS = ("Proper 2K UI Enhanced",)
# The console commands of a running situation and its save, in that directory.
COMMANDS = "eu4_scenario_commands.txt"
SAVE = "save games/situation.eu4"


class SessionError(RuntimeError):
    """The bounded launch conditions are not established."""


class _DisplayUnavailable(SessionError):
    """The bound virtual display observation is eligible for one retry."""


def restoration_ok(document: object) -> bool:
    """Whether one restoration document records the operator's files as they were."""
    return (isinstance(document, dict) and document.get("restored") is True
            and isinstance(document.get("primary"), dict)
            and document["primary"].get("restored") is True)


def user_directory_problems(document: dict) -> list[str]:
    """Why a launch did not run with the settings its situation asked for."""
    record = document.get("user_directory")
    if not isinstance(record, dict):
        return []
    problems = [f"the game replaced the requested graphics value of {name} with {value}"
                for name, value in (record.get("overridden") or {}).items()]
    problems += [f"the game did not write the requested graphics value of {name}"
                 for name in record.get("unwritten") or []]
    if record.get("used") is not True:
        problems.append("the game did not use its private user directory")
    return problems


CANCELLED_OUTCOME = "the outer launch envelope was cancelled"
UNVERIFIED_RESTORATION = "display or settings restoration was not verified"


def json_bytes(document: object) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


def failure_settlement(session: dict | None) -> tuple[bool, str, bool, bool]:
    """Shared failure decision, settlement and user-directory uncertainty."""
    if not isinstance(session, dict):
        return False, "not_started", False, False
    launch_possible = session.get("launch_state", "not_started") != "not_started"
    uncertain = "user_directory" in session and session.get("restored") is not True
    return (launch_possible or uncertain,
            "unsettled" if launch_possible else "not_started",
            session_settled(session), uncertain)


def session_settled(session: dict | None) -> bool:
    """Whether the process and user-directory facts establish live settlement."""
    if not isinstance(session, dict):
        return False
    state = session.get("launch_state")
    owned = "user_directory" in session
    restored = session.get("restored") is True
    return ((state == "terminated" and owned and restored)
            or (state == "not_started" and (not owned or restored)))


def budget(deadline: float, limit: float) -> tuple[float, float]:
    """The remaining experiment seconds and its absolute monotonic deadline.

    The operator session deadline is wall-clock; the execution owners use the
    monotonic clock, so the remaining session time is converted once here. The
    experiment never outlives the session.
    """
    remaining = min(float(limit), float(deadline) - time.time())
    return remaining, time.monotonic() + max(0.0, remaining)


def close_to(deadline: float, limit: float, reserve: float) -> bool:
    """Whether the session or experiment budget is within the reserve."""
    return budget(deadline, limit)[0] < reserve


def watch_cancellation():
    """Turn SIGINT and SIGTERM into a flag, so a launch is settled and not unwound.

    Returns the flag reader and the function that restores the former handlers.
    """
    state = {"cancelled": False}
    previous = {number: signal.signal(
        number, lambda _signum, _frame: state.update(cancelled=True))
        for number in (signal.SIGINT, signal.SIGTERM)}

    def restore():
        for number, handler in previous.items():
            signal.signal(number, handler)
    return lambda: state["cancelled"], restore


# ---------------------------------------------------------------------------
# Host-wide installation lease and offline-window admission
# ---------------------------------------------------------------------------

def marker_path() -> Path:
    home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return home / ".local/state/eu4-mac-perf/native-window.json"


def legacy_markers() -> tuple[Path, Path]:
    return (marker_path().with_name("active-campaign.json"),
            DEFAULT_LEASE_DIR / "active-campaign.json")


def require_live_campaign() -> None:
    if marker_path().exists() or any(path.exists() for path in legacy_markers()):
        raise SessionError("live_capture_disabled: an offline window owns the host")


def lease_identity(executable: Path | str) -> dict:
    path = Path(executable).expanduser().resolve(strict=False)
    try:
        status = path.stat()
        device, inode = status.st_dev, status.st_ino
    except OSError:
        device, inode = 0, 0
    return {"path": str(path), "device": int(device), "inode": int(inode)}


def lease_path(executable: Path | str) -> Path:
    directory = DEFAULT_LEASE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    with suppress(OSError):
        directory.chmod(0o700)
    identity = lease_identity(executable)
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", Path(identity["path"]).name)
    key = f"{identity['device']}-{identity['inode']}-{identity['path']}"
    return directory / f"eu4-{safe or 'game'}-{sha256_bytes(key.encode())[:24]}.lease"


def _process_executables() -> list[tuple[int, str]]:
    if sys.platform != "darwin":
        raise SessionError("process_enumeration_unavailable: libproc requires macOS")
    try:
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
        libproc.proc_listpids.argtypes = [ctypes.c_uint32, ctypes.c_uint32,
                                          ctypes.c_void_p, ctypes.c_int]
        libproc.proc_listpids.restype = ctypes.c_int
        libproc.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        libproc.proc_pidpath.restype = ctypes.c_int
        buffer = (ctypes.c_int * 8192)()
        used = libproc.proc_listpids(1, 0, buffer, ctypes.sizeof(buffer))
    except (AttributeError, OSError) as error:
        raise SessionError(f"process_enumeration_failed: {error}") from error
    if used <= 0 or used > ctypes.sizeof(buffer):
        raise SessionError("process_enumeration_failed: libproc returned no bounded list")
    found = []
    for pid in list(buffer)[: used // ctypes.sizeof(ctypes.c_int)]:
        if pid <= 0:
            continue
        path = ctypes.create_string_buffer(4096)
        if libproc.proc_pidpath(pid, path, len(path)) > 0:
            found.append((pid, path.value.decode(errors="replace")))
    if not found:
        raise SessionError("process_enumeration_failed: no executable paths were readable")
    return found


def manual_game_pids(executable: Path | str) -> list[int]:
    wanted = str(Path(executable).expanduser().resolve(strict=False))
    return [pid for pid, path in _process_executables()
            if str(Path(path).resolve(strict=False)) == wanted]


def check_manual_game(executable: Path | str) -> None:
    pids = manual_game_pids(executable)
    if pids:
        raise SessionError(
            "manual: an EU4 process is already running (pid "
            + ", ".join(map(str, pids)) + ")")


@contextmanager
def acquire(executable: Path | str):
    """Acquire the host-wide installation lease and shared native-window lock."""
    require_live_campaign()
    path = lease_path(executable)
    fd = live_fd = None
    try:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
                raise SessionError("busy: another launcher holds the EU4 lease") from exc
            raise SessionError(f"unavailable: {exc}") from exc
        host_lock = marker_path().with_suffix(".lock")
        host_lock.parent.mkdir(parents=True, exist_ok=True)
        live_fd = os.open(host_lock, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(live_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise SessionError("live_capture_disabled: an offline window owns the host") from exc
        require_live_campaign()
        check_manual_game(executable)
        yield fd, live_fd
    finally:
        for descriptor in (live_fd, fd):
            if descriptor is not None:
                with suppress(OSError):
                    os.close(descriptor)


# ---------------------------------------------------------------------------
# Qualified virtual display
# ---------------------------------------------------------------------------

def _run(command: list, timeout: float = 30, *, cancelled=None, deadline=None):
    timeout = timeout if deadline is None else min(timeout, max(0.001, deadline - time.monotonic()))
    try:
        return process.run([str(item) for item in command], timeout=timeout,
                           handle_sigterm=False, cancelled=cancelled)
    except (OSError, TimeoutError) as exc:
        raise SessionError(f"display_probe_failed: {command[0]}: {exc}") from exc
    except SystemExit as exc:
        if cancelled is not None and cancelled():
            raise SessionError(f"display_probe_cancelled: {command[0]}") from exc
        raise


def _identifier(*, cancelled=None, deadline=None) -> int | None:
    executable = shutil.which("betterdisplaycli")
    if not executable:
        raise SessionError(
            "betterdisplay_missing: betterdisplaycli is not installed; "
            "background EU4 mode needs BetterDisplay")
    ran = _run([executable, "get", f"-name={DEFAULT_DISPLAY}", "-identifiers"],
               cancelled=cancelled, deadline=deadline)
    output = (ran.stdout or "").strip()
    error = (ran.stderr or "").strip()
    if ran.returncode != 0 or "Failed." in output or "Failed." in error:
        return None
    try:
        value = json.loads(output)
    except json.JSONDecodeError as exc:
        raise SessionError(f"betterdisplay_output: unreadable identifier: {exc}") from exc
    if not isinstance(value, dict):
        raise SessionError("betterdisplay_output: identified screen is not an object")
    if (str(value.get("deviceType") or "").casefold() != "virtualscreen"
            or str(value.get("name") or "").strip().casefold()
            != DEFAULT_DISPLAY.casefold()):
        return None
    try:
        display_id = int(value.get("displayID"))
    except (TypeError, ValueError):
        return None
    return display_id if display_id > 0 else None


def _number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and -sys.float_info.max <= value <= sys.float_info.max)


def _display(probe: Path, display_id: int, attempt: dict, *, cancelled, deadline) -> dict:
    ran = _run([probe, "display", str(display_id)], 15, cancelled=cancelled,
               deadline=deadline)
    if ran.returncode != 0:
        raise SessionError(
            f"probe_failed: display exited {ran.returncode}: "
            f"{(ran.stderr or '').strip()[-500:]}")
    try:
        record = json.loads(ran.stdout or "")
    except json.JSONDecodeError as exc:
        raise SessionError(f"probe_output: invalid JSON: {exc}") from exc
    if not isinstance(record, dict):
        raise SessionError("probe_output: display observation is not an object")
    numeric = ("origin_x", "origin_y", "width", "height", "mode_width", "mode_height")
    integers = ("display_id", "main_display_id", "pixel_width", "pixel_height")
    booleans = ("main", "hidpi", "valid")
    invalid = [key for key in numeric if not _number(record.get(key))]
    invalid += [key for key in integers if type(record.get(key)) is not int]
    invalid += [key for key in booleans if type(record.get(key)) is not bool]
    attempt["observed"] = {key: record[key] for key in numeric + integers + booleans
                           if key not in invalid}
    if invalid:
        raise SessionError(f"display_probe_contract: invalid fields {', '.join(invalid)}")
    if record["display_id"] != display_id:
        raise SessionError(f"display_probe_contract: expected display ID {display_id}")
    try:
        original_process.qualified_display_values(
            record["display_id"], record["main_display_id"], record["width"],
            record["height"], record["pixel_width"], record["pixel_height"],
            record["origin_x"], record["origin_y"], mode_width=record["mode_width"],
            mode_height=record["mode_height"], main=record["main"],
            hidpi=record["hidpi"], valid=record["valid"])
    except original_process.LaunchError:
        primary = record["main_display_id"]
        mode = (record["mode_width"], record["mode_height"],
                record["pixel_width"], record["pixel_height"])
        if (primary > 0 and primary != display_id and not record["main"]
                and not record["hidpi"] and (record["width"], record["height"]) == QUALIFIED_DISPLAY):
            if mode == (0, 0, 0, 0):
                raise _DisplayUnavailable("display_mode_unavailable: CoreGraphics returned no current mode") from None
            if mode == QUALIFIED_DISPLAY * 2 and not record["valid"]:
                raise _DisplayUnavailable("display_inactive: the virtual display is inactive, offline or asleep") from None
        raise SessionError("display_unqualified: expected a valid non-primary 1920×1200 display with HiDPI off") from None
    return record


def find_display(probe: Path, attempts: list[dict], *, cancelled, deadline) -> dict:
    for number in (1, 2):
        attempt = {}
        attempts.append(attempt)
        try:
            display_id = _identifier(cancelled=cancelled, deadline=deadline)
            attempt["requested_id"] = display_id
            if display_id is None:
                raise SessionError("display_unavailable: BetterDisplay did not identify EU4 Test")
            record = _display(probe, display_id, attempt, cancelled=cancelled, deadline=deadline)
            attempt["qualified"] = True
            return record
        except SessionError as error:
            reason, _, detail = str(error).partition(": ")
            attempt.update(reason=reason, detail=detail)
            transient = isinstance(error, _DisplayUnavailable)
            if transient and number == 1 and not cancelled() and deadline - time.monotonic() >= 15:
                attempt["retry"] = "started"
                continue
            if reason == "display_probe_cancelled":
                attempt["retry"] = "cancelled"
                action = "The observation needs a new admitted run."
            else:
                if transient and number == 1:
                    attempt["retry"] = "skipped because of cancellation or remaining time"
                else:
                    attempt["retry"] = "exhausted" if number == 2 else "ineligible"
                target = "the bound display probe" if attempt.get("requested_id") else "BetterDisplay and its CLI"
                if transient or reason == "display_unqualified":
                    target = "the qualified display"
                action = f"Check {target} before starting a new admitted run."
            raise SessionError(
                f"Display preflight: {error}. Retry {attempt['retry']}. "
                f"Observed {attempt.get('observed', {})}. EU4 did not start and settings were untouched. "
                f"{action}") from error


def display_result(result: dict, session: dict) -> dict:
    attempts = session.get("display_preflight", [])
    if len(attempts) == 2 and attempts[-1].get("qualified") is True:
        reason = attempts[0]["reason"]
        result["notice"] = f"Display preflight recovered on its only retry ({reason})."
    if attempts and "reason" in attempts[0] and not result["operational"]["ok"]:
        result["operational"]["display_preflight"] = attempts
    return result


# ---------------------------------------------------------------------------
# The launch's private user directory
# ---------------------------------------------------------------------------

def _graphics(text: str) -> dict[str, tuple[int, str]]:
    """The graphics values of one settings file by name, with their line."""
    values: dict[str, tuple[int, str]] = {}
    blocks: list[str] = []
    for number, line in enumerate(text.splitlines()):
        name, _, value = (part.strip() for part in line.partition("="))
        if value == "{":
            blocks.append(name)
        elif name == "}":
            del blocks[-1:]
        elif value and len(blocks) == 1 and blocks[0] in GRAPHICS_BLOCKS:
            values[name] = (number, value)
    return values


def settings_text(changes: dict) -> str:
    """The baseline settings with one situation's graphics values."""
    if not isinstance(changes, dict):
        raise SessionError("graphics_refused: graphics is an object")
    text = BASELINE.read_text(encoding="utf-8")
    lines, known = text.splitlines(keepends=True), _graphics(text)
    for name, value in dict(changes).items():
        if name not in known or name in ISOLATION_SETTINGS:
            raise SessionError(f"graphics_refused: a situation cannot set {name}")
        number, former = known[name]
        kind = "yes|no" if former in ("yes", "no") else r"\d+(\.\d+)?"
        if re.fullmatch(kind, str(value)) is None:
            raise SessionError(f"graphics_refused: {name} cannot be {value!r}")
        lines[number] = lines[number].replace(f"={former}", f"={value}")
    return "".join(lines)


def _overridden(requested: dict, effective: dict) -> dict:
    """The requested graphics values that the game replaced."""
    def same(name: str) -> bool:
        wanted, found = str(requested[name]), effective.get(name)
        with suppress(TypeError, ValueError):
            return float(wanted) == float(found)
        return wanted == found
    return {name: effective.get(name) for name in requested if not same(name)}


def find_mods(names) -> dict[str, Path]:
    """The descriptor of each named mod in the operator's user directory."""
    if not isinstance(names, (list, tuple)) or not all(isinstance(n, str) for n in names):
        raise SessionError("mod_unavailable: mods is a list of names")
    found: dict[str, list[Path]] = {}
    for path in sorted((USER_DATA / "mod").glob("*.mod")):
        fields = dict(re.findall(r'(?m)^(name|path)="([^"\n]*)"',
                                 path.read_text(encoding="utf-8", errors="replace")))
        # A relative path would resolve in the private directory and load nothing.
        content = Path(fields.get("path", ""))
        if content.is_absolute() and content.is_dir():
            found.setdefault(fields.get("name", ""), []).append(path)
    for name in names:
        if len(found.get(name, [])) != 1:
            raise SessionError(f"mod_unavailable: {name!r} names "
                               f"{len(found.get(name, []))} installed mods with an absolute content directory")
    return {name: found[name][0] for name in names}


def _save_metadata(path: Path) -> tuple[str, str]:
    """The date and display title recorded in one EU4 save's metadata."""
    try:
        with zipfile.ZipFile(path) as archive:
            text = archive.read("meta").decode("utf-8", errors="replace")
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        text = path.read_bytes()[:8192].decode("utf-8", errors="replace")
    def field(name: str) -> str:
        match = re.search(rf'(?m)^{name}="?([^"\n]*)"?', text)
        return match.group(1).strip() if match else ""
    date = field("date")
    country = field("displayed_country_name") or field("player")
    return date, f"{country} {date}".strip()


def _prepare_user_directory(directory: Path, binding: dict) -> None:
    """Write everything one launch reads from its user directory."""
    directory.mkdir(parents=True)
    (directory / "settings.txt").write_text(settings_text(binding.get("graphics", {})),
                                            encoding="utf-8")
    mods = find_mods(binding.get("mods", DEFAULT_MODS))
    (directory / "mod").mkdir()
    for path in mods.values():
        shutil.copyfile(path, directory / "mod" / path.name)
    (directory / "dlc_load.json").write_text(json.dumps(
        {"enabled_mods": [f"mod/{path.name}" for path in mods.values()], "disabled_dlcs": []}))
    # Without its flag cache the game builds one through functions the shadow
    # cannot attribute.
    flags = USER_DATA / "gfx/flags"
    if not flags.is_dir():
        raise SessionError(f"flag_cache_missing: start the game once to create {flags}")
    shutil.copytree(flags, directory / "gfx/flags")
    if binding.get("speed") is not None:
        # `speed` unpauses, so no input is sent to the game.
        (directory / COMMANDS).write_text(f"speed {binding['speed']}\n")
    if binding.get("continueSave") is not None:
        source, save = Path(binding["continueSave"]["path"]).expanduser(), directory / SAVE
        save.parent.mkdir()
        shutil.copyfile(source, save)
        if sha256_file(save) != binding["continueSave"]["sha256"]:
            raise SessionError("scenario_save_changed: the pinned save differs from its digest")
        date, title = _save_metadata(save)
        (directory / "continue_game.json").write_text(json.dumps(
            {"title": title or source.stem, "desc": "Pinned migration scenario",
             "date": date, "filename": SAVE}))


def _operator_files() -> dict[str, str | None]:
    """The digests of the operator's files that the game would rewrite."""
    return {name: sha256_file(path) if (path := USER_DATA / name).is_file() else None
            for name in ("settings.txt", "continue_game.json")}


@contextmanager
def user_directory(session: dict, *, cancelled=lambda: False,
                   receipt_root: Path | None = None):
    """Own the launch's private user directory and verify the operator's stayed untouched."""
    root = Path(session["root"])
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    check_manual_game(session["launch_request"]["executable"])
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    directory, before = Path(session["launch_request"]["user_directory"]), _operator_files()
    session.update(launch_state="not_started", user_directory=directory)
    written = None
    try:
        _prepare_user_directory(directory, session["binding"])
        written = (directory / "settings.txt").stat().st_mtime_ns
        if cancelled():
            raise SessionError("the bounded session was cancelled before launch")
        yield session
    finally:
        state = session.get("launch_state", "uncertain")
        ended = state in ("terminated", "not_started")
        changed = [name for name, digest in _operator_files().items() if digest != before[name]]
        receipt = dict(
            restored=ended and not changed,
            primary={"path": str(USER_DATA), "restored": ended and not changed,
                     "reason": "the operator's files changed during the launch" if changed
                     else "untouched" if ended else "termination unestablished",
                     **({"changed": changed} if changed else {})})
        if state == "terminated":
            settings = directory / "settings.txt"
            effective = {name: value for name, (_, value) in _graphics(
                settings.read_text(encoding="utf-8", errors="replace")
                if settings.is_file() else "").items()}
            requested = session["binding"].get("graphics", {})
            untouched = settings.is_file() and settings.stat().st_mtime_ns == written
            receipt["user_directory"] = {
                "used": original_process.user_directory_used(directory), "graphics": effective,
                "overridden": _overridden(requested, effective),
                **({"unwritten": sorted(requested)} if requested and untouched else {})}
            if settings.is_file():
                os.replace(settings, root / "settings.txt")
        if ended:
            shutil.rmtree(directory, ignore_errors=True)
        if len(session.get("display_preflight", [])) == 2:
            receipt["display_preflight"] = session["display_preflight"]
        receipt["cancelled"] = bool(cancelled())
        destination = Path(receipt_root) if receipt_root is not None else root
        (destination / "display-restoration.json").write_text(json.dumps(receipt))
        session["restored"] = receipt["restored"]


# ---------------------------------------------------------------------------
# One bounded launch
# ---------------------------------------------------------------------------

def capture_binding(*, deadline: float, limit: float, workspace: Path, files: dict,
                    mode: str, game_arguments: list,
                    continue_save: Path | None, speed: int | None = None,
                    graphics: dict | None = None, mods: list | None = None) -> dict:
    """The operator binding of one launch: every bound file is pinned by digest.

    A loaded save starts paused; `speed` (1..5) starts it running instead.
    `graphics` changes values of the baseline settings and `mods` replaces the
    default mods.
    """
    arguments = list(game_arguments)
    if speed is not None:
        arguments.append(f"--auto_run={COMMANDS}")
    if continue_save is not None and "--continuelastsave" not in arguments:
        arguments.append("--continuelastsave")
    arguments = original_process.launch_arguments(arguments)
    return {"deadline": deadline, "limit": limit, "workspace": str(workspace),
            "files": {key: [str(path), sha256_file(path)] for key, path in files.items()},
            "mode": mode,
            **({"gameArguments": arguments} if arguments else {}),
            **({"speed": speed} if speed is not None else {}),
            **({"graphics": graphics} if graphics else {}),
            **({"mods": mods} if mods is not None else {}),
            **({"continueSave": {"path": str(continue_save),
                                 "sha256": sha256_file(continue_save)}}
               if continue_save is not None else {})}


def scenario_metadata(binding: dict) -> dict:
    """The effective settings, mod, save and argument identity of one binding."""
    graphics = binding.get("graphics", {})
    scenario = {"settings_sha256": sha256_bytes(settings_text(graphics).encode()),
                "mods": {name: sha256_file(path) for name, path in
                         find_mods(binding.get("mods", DEFAULT_MODS)).items()},
                **({"graphics": graphics} if graphics else {})}
    arguments = original_process.launch_arguments(binding.get("gameArguments"))
    if arguments:
        scenario["arguments"] = arguments
    if binding.get("continueSave") is not None:
        continue_save = binding["continueSave"]
        if not isinstance(continue_save, dict) or \
                not isinstance(continue_save.get("sha256"), str) or \
                re.fullmatch(r"[0-9a-f]{64}", continue_save["sha256"]) is None:
            raise SessionError("scenario_save_malformed: the pinned save binding is invalid")
        scenario["save_sha256"] = continue_save["sha256"]
    if binding.get("speed") is not None:
        scenario["speed"] = binding["speed"]
    return scenario


@contextmanager
def bounded(binding: dict, *, root: Path, cancelled=lambda: False,
            state: dict | None = None):
    """Acquire the lease, qualified display and verified launch request."""
    deadline, limit = binding["deadline"], min(120, binding["limit"])
    paths = {key: Path(pair[0]) for key, pair in binding["files"].items()}
    session = state if state is not None else {}
    session.update(deadline=deadline, limit=limit, root=Path(root), restored=False,
                   launch_state="not_started", binding=binding)
    remaining, helper_deadline = budget(deadline, limit)
    if cancelled() or remaining < 15:
        raise SessionError("the bounded session closed before preparation")
    with acquire(paths["exe"]) as (lease_fd, live_fd):
        try:
            probe_digest = sha256_bytes(paths["window_probe"].read_bytes())
        except OSError as error:
            raise SessionError(f"display probe identity unavailable: {error}") from error
        if probe_digest != binding["files"]["window_probe"][1]:
            raise SessionError("the display probe differs from the operator binding")
        session["display_preflight"] = []
        screen = find_display(paths["window_probe"], session["display_preflight"],
                              cancelled=cancelled, deadline=helper_deadline)
        launch_request = original_process.prepare(
            **{key: value for key, value in paths.items() if key != "library"},
            window_pos=f"{int(screen['origin_x'] + DEFAULT_MARGIN)},"
                       f"{int(screen['origin_y'] + DEFAULT_MARGIN)}",
            display_name=DEFAULT_DISPLAY, display_id=str(screen["display_id"]),
            window_size=f"{DEFAULT_WINDOW[0]}x{DEFAULT_WINDOW[1]}",
            margin=str(DEFAULT_MARGIN),
            display_origin=f"{int(screen['origin_x'])},{int(screen['origin_y'])}",
            display_size=f"{QUALIFIED_DISPLAY[0]}x{QUALIFIED_DISPLAY[1]}",
            main_display_id=str(screen["main_display_id"]),
            pixel_width=int(screen["pixel_width"]),
            pixel_height=int(screen["pixel_height"]),
            arguments=binding.get("gameArguments"),
            handle_sigterm=False, cancelled=cancelled, deadline=helper_deadline)
        launch_request.update(scenario=scenario_metadata(binding),
                              user_directory=str(Path(root).resolve() / "user"))
        if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
               for key, role in (("placement_library", "placement"),
                                 ("isolation_library", "isolate"),
                                 ("window_probe", "window_probe"))):
            raise SessionError("the display launch identities differ from the operator binding")
        if cancelled() or close_to(deadline, limit, 15):
            raise SessionError("the bounded session closed before settings preparation")
        session.update(lease_fds=(lease_fd, live_fd), launch_request=launch_request)
        yield session
