"""Operator-authorized live launch envelope.

One owner for the bounded launch conditions shared by rendering capture and
function observation: the host-wide lease, the qualified background display,
the pinned display identities, windowed settings, the experiment deadline and
the restoration receipts. The execution mechanism (direct native run or LLDB)
stays with its existing owner.
"""

from __future__ import annotations

from contextlib import contextmanager, suppress
import ctypes
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import stat
import sys
import tempfile
import time
import uuid
import zipfile

from tools import original_process, process
from tools.evidence import sha256_bytes, sha256_file

DEFAULT_LEASE_DIR = Path("/tmp") / f"eu4-mac-perf-launch-lease-{os.getuid()}"
DEFAULT_DISPLAY = "EU4 Test"
QUALIFIED_DISPLAY = original_process.QUALIFIED_DISPLAY
DEFAULT_WINDOW = original_process.DEFAULT_WINDOW
DEFAULT_MARGIN = original_process.DEFAULT_MARGIN
# Console commands of a running situation, relative to the user data directory.
COMMANDS = "eu4_scenario_commands.txt"


class SessionError(RuntimeError):
    """The bounded launch conditions are not established."""


class _DisplayUnavailable(SessionError):
    """The bound virtual display observation is eligible for one retry."""


class _SettingsChanged(SessionError):
    """The expected settings bytes changed before replacement occurred."""


def restoration_ok(document: object) -> bool:
    """Whether one restoration document records successful settings restore."""
    return (isinstance(document, dict) and document.get("restored") is True
            and isinstance(document.get("primary"), dict)
            and document["primary"].get("restored") is True)


CANCELLED_OUTCOME = "the outer launch envelope was cancelled"
UNVERIFIED_RESTORATION = "display or settings restoration was not verified"


def json_bytes(document: object) -> bytes:
    return (json.dumps(document, indent=2, sort_keys=True) + "\n").encode()


def failure_settlement(session: dict | None) -> tuple[bool, str, bool, bool]:
    """Shared failure decision, settlement and owned-settings uncertainty."""
    if not isinstance(session, dict):
        return False, "not_started", False, False
    launch_possible = session.get("launch_state", "not_started") != "not_started"
    owned = (session.get("settings_owned") is True
             and isinstance(session.get("settings"), dict))
    uncertain = owned and session.get("restored") is not True
    return (launch_possible or uncertain,
            "unsettled" if launch_possible else "not_started",
            session_settled(session), uncertain)


def session_settled(session: dict | None) -> bool:
    """Whether the owned process and settings facts establish live settlement."""
    if not isinstance(session, dict):
        return False
    state = session.get("launch_state")
    owned = (session.get("settings_owned") is True
             and isinstance(session.get("settings"), dict))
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
# Windowed settings preparation and restoration
# ---------------------------------------------------------------------------

_UNCHECKED = object()


def _atomic_write(path: Path, payload: bytes, *, expected=_UNCHECKED,
                  reader=None) -> None:
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if expected is not _UNCHECKED:
            if reader is None:
                current = None
                with suppress(FileNotFoundError):
                    current = path.read_bytes()
            else:
                current = reader(path)
            if current != expected:
                raise _SettingsChanged("settings_changed: source changed before replacement")
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise
    with suppress(OSError):
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


_CONTROLLED = {
    "fullscreen": ("fullScreen", ("graphics",), "no"),
    "borderless": ("borderless", ("graphics",), "no"),
    "x": ("x", ("graphics", "size"), str(DEFAULT_WINDOW[0])),
    "y": ("y", ("graphics", "size"), str(DEFAULT_WINDOW[1])),
    # A running game would otherwise rotate the operator's autosaves.
    "autosave": ("autosave", (), '"NEVER"'),
}
_BLOCKS = {"graphics": (), "size": ("graphics",)}


def _scan_graphics(text: str) -> tuple[list[str], dict[str, tuple[int, int, int, str]]]:
    """Locate the controlled fields and their value spans in one settings scan."""
    lines = text.splitlines(keepends=True)
    fields: dict[str, tuple[int, int, int, str]] = {}
    stack: list[str] = []
    blocks = {"graphics": 0, "size": 0}
    pending = None

    def check_block(key):
        scope = _BLOCKS.get(key)
        if scope is None or tuple(stack) != scope:
            return
        blocks[key] += 1
        if blocks[key] > 1:
            raise SessionError(f"settings_malformed: duplicate {key} block")

    def apply_braces(key, value):
        first = True
        for character in value:
            if character == "{":
                stack.append(key if first else "")
                first = False
            elif character == "}":
                if not stack:
                    raise SessionError("settings_malformed: unbalanced closing brace")
                stack.pop()

    for index, line in enumerate(lines):
        content = line.partition("#")[0].strip()
        if not content:
            continue
        if pending is not None:
            if content != "{":
                raise SessionError("settings_malformed: incomplete block opening")
            if pending == "graphics" and stack or pending == "size" and \
                    "graphics" in stack and tuple(stack) != _BLOCKS[pending]:
                raise SessionError(f"settings_malformed: improperly nested {pending}")
            check_block(pending)
            stack.append(pending)
            pending = None
            continue
        if content.startswith("}"):
            count = content.count("}")
            if content.replace("}", "").strip() or count > len(stack):
                raise SessionError("settings_malformed: unbalanced closing brace")
            del stack[-count:]
            continue
        match = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.*)$", content)
        if match is None:
            if "graphics" in stack:
                raise SessionError("settings_malformed: unrecognised line")
            apply_braces("", content)
            continue
        key, raw = match.group(1).casefold(), match.group(2)
        value = raw.strip()
        start = line.index(content) + match.start(2) + len(raw) - len(raw.lstrip())
        if re.search(r"(?:^|\s)[A-Za-z0-9_]+\s*=", value):
            raise SessionError("settings_malformed: multiple assignments on one line")
        scope = _BLOCKS.get(key)
        if (key == "graphics" and stack) or (key == "size" and
                "graphics" in stack and tuple(stack) != scope):
            raise SessionError(f"settings_malformed: improperly nested {key}")
        if scope is not None and tuple(stack) == scope:
            if value == "":
                pending = key
                continue
            if value not in ("{", "{}"):
                raise SessionError(f"settings_malformed: invalid {key} block")
            check_block(key)
            if value == "{":
                stack.append(key)
            continue
        control = _CONTROLLED.get(key)
        if control is not None:
            name, wanted_scope, _ = control
            if tuple(stack) == wanted_scope:
                pattern = ("yes|no" if name in ("fullScreen", "borderless")
                           else '"[A-Z_]+"' if name == "autosave" else r"\d+")
                if name in fields or re.fullmatch(pattern, value) is None:
                    raise SessionError(f"settings_malformed: invalid {name} field")
                fields[name] = (index, start, start + len(value), value)
                continue
            if tuple(stack) in (("graphics",), ("graphics", "size")):
                raise SessionError(f"settings_malformed: improperly nested {name}")
        if value == "":
            pending = key
            continue
        if value == "{}":
            continue
        apply_braces(key, value)
    if pending is not None or stack:
        raise SessionError("settings_malformed: unbalanced graphics block")
    missing = [name for name, _, _ in _CONTROLLED.values() if name not in fields]
    if missing:
        raise SessionError("settings_malformed: missing " + ", ".join(missing))
    return lines, fields


def _controlled(fields: dict[str, tuple[int, int, int, str]] | None = None) -> dict[str, str]:
    return {name: fields[name][3] if fields is not None else value
            for name, _, value in _CONTROLLED.values()}


def _replace_graphics_fields(lines: list[str],
                             fields: dict[str, tuple[int, int, int, str]],
                             values: dict[str, str]) -> str:
    output = list(lines)
    for name, _, _ in _CONTROLLED.values():
        index, start, end, _ = fields[name]
        line = output[index]
        output[index] = line[:start] + values[name] + line[end:]
    return "".join(output)


def _read_settings(path: Path) -> tuple[bytes, list[str], dict[str, tuple[int, int, int, str]]]:
    """Read and scan the one configured settings file, naming it in every refusal."""
    if not path.is_file():
        raise SessionError(
            f"settings_missing: no settings.txt under {path.parent} (expected {path})")
    try:
        original = path.read_bytes()
    except OSError as error:
        raise SessionError(f"settings_unreadable: {path}: {error}") from error
    try:
        lines, fields = _scan_graphics(
            original.decode("utf-8", errors="surrogateescape"))
    except SessionError as error:
        raise SessionError(f"{error}: {path}") from error
    return original, lines, fields


def capture_binding(*, deadline: float, limit: float, workspace: Path, files: dict,
                    mode: str, game_arguments: list,
                    continue_save: Path | None, speed: int | None = None) -> dict:
    """The operator binding of one launch: every bound file is pinned by digest.

    A loaded save starts paused; `speed` (1..5) starts it running instead.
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
            **({"continueSave": {"path": str(continue_save),
                                 "sha256": sha256_file(continue_save)}}
               if continue_save is not None else {})}


def require_settings(path: Path | str | None = None) -> Path:
    """The configured executable's user-data settings prerequisite."""
    path = Path(path) if path is not None else original_process.DEFAULT_SETTINGS
    _read_settings(path)
    return path


def prepare_windowed_settings(user_data: Path | str, *, run_dir: Path | str,
                              state: dict | None = None) -> dict:
    """Scan, back up and apply the windowed controls without a second parse."""
    path = Path(user_data) / "settings.txt"
    original, lines, fields = _read_settings(path)
    original_values = _controlled(fields)
    wanted = _controlled()
    changed = original_values != wanted
    rewritten = original
    if changed:
        rewritten = _replace_graphics_fields(
            lines, fields, wanted).encode("utf-8", errors="surrogateescape")
    backup = Path(run_dir) / "display" / "settings.txt.original"
    backup.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(backup, original)
    record = {"changed": changed, "written": False, "path": str(path),
              "backup": str(backup), "prepared": rewritten,
              "original_sha256": sha256_bytes(original),
              "prepared_sha256": sha256_bytes(rewritten),
              "original_values": original_values}
    if state is not None:
        state["settings"] = record
        state["settings_owned"] = True
    if changed:
        try:
            _atomic_write(path, rewritten, expected=original)
        except _SettingsChanged:
            record["conflict"] = {"primary": "changed before replacement"}
            raise
        except BaseException:
            # The replacement boundary may have been crossed before this error.
            record["written"] = True
            raise
        record["written"] = True
    return record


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


def prepare_continuation(user_data: Path | str, binding: object, *,
                         run_dir: Path | str, state: dict | None = None) -> dict:
    """Install one pinned save and its continuation file, recording restoration."""
    try:
        path = Path(binding["path"]).expanduser()
        digest = binding["sha256"]
    except (KeyError, TypeError) as error:
        raise SessionError(f"scenario_save_malformed: {error}") from error
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise SessionError("scenario_save_malformed: the pinned save digest is invalid")
    if path.is_symlink() or not path.is_file():
        raise SessionError(f"scenario_save_missing: {path}")
    path = path.resolve()
    if sha256_file(path) != digest:
        raise SessionError("scenario_save_changed: the pinned save differs from its digest")
    user_data = Path(user_data)
    continue_path = user_data / "continue_game.json"
    backup = Path(run_dir) / "display" / "continue_game.json.original"
    original = _read_continuation(continue_path)
    date, title = _save_metadata(path)
    save_dir = user_data / "save games"
    working = save_dir / f"EU4Scenario_{digest[:16]}_{uuid.uuid4().hex[:8]}.eu4"
    prepared = json.dumps({
        "title": title or path.stem,
        "desc": "Pinned migration scenario",
        "date": date,
        "filename": f"save games/{working.name}",
    }, indent=2).encode("utf-8") + b"\n"
    record = {"path": str(continue_path), "backup": str(backup),
              "original_sha256": None if original is None else sha256_bytes(original),
              "existed": original is not None, "prepared": prepared,
              "save_path": str(working), "save_sha256": digest,
              "save_backup": str(Path(run_dir) / "display" / "scenario-working-save.changed.eu4")}
    if state is not None:
        state["continuation"] = record
    try:
        backup.parent.mkdir(parents=True, exist_ok=True)
        if original is not None:
            _atomic_write(backup, original)
        save_dir.mkdir(parents=True, exist_ok=True)
        temporary = working.with_name(f".{working.name}.harness-tmp")
        try:
            shutil.copyfile(path, temporary)
            if sha256_file(temporary) != digest:
                raise SessionError("scenario_save_copy_failed: digest mismatch")
            os.chmod(temporary, 0o600)
            os.replace(temporary, working)
        finally:
            with suppress(OSError):
                temporary.unlink()
        if original != prepared:
            try:
                _atomic_write(continue_path, prepared, expected=original,
                              reader=_read_continuation)
            except _SettingsChanged as error:
                raise SessionError(f"scenario_changed: {continue_path}") from error
    except BaseException:
        with suppress(OSError):
            if working.is_file() and not working.is_symlink():
                working.unlink()
        raise
    return record


def _open_regular(path: Path, label: str) -> tuple[int, os.stat_result]:
    """Open one regular, non-symlink file without following or blocking."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise
    except OSError as error:
        raise SessionError(f"{label}_unavailable: {error}") from error
    if not stat.S_ISREG(info.st_mode):
        raise SessionError(f"{label}_unsafe: the file is not a regular file")
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                             | getattr(os, "O_NONBLOCK", 0))
    except OSError as error:
        raise SessionError(f"{label}_unreadable: {error}") from error
    try:
        opened = os.fstat(descriptor)
        if not stat.S_ISREG(opened.st_mode) or \
                (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            raise SessionError(f"{label}_unsafe: the file is not a regular file")
        return descriptor, opened
    except BaseException:
        os.close(descriptor)
        raise


def _read_regular(path: Path, label: str) -> tuple[bytes, os.stat_result]:
    descriptor, opened = _open_regular(path, label)
    try:
        data = bytearray()
        while chunk := os.read(descriptor, 1 << 20):
            data.extend(chunk)
        return bytes(data), opened
    except OSError as error:
        raise SessionError(f"{label}_unreadable: {error}") from error
    finally:
        os.close(descriptor)


def _digest_descriptor(descriptor: int) -> str:
    os.lseek(descriptor, 0, os.SEEK_SET)
    digest = hashlib.sha256()
    while chunk := os.read(descriptor, 1 << 20):
        digest.update(chunk)
    return digest.hexdigest()


def _copy_descriptor_temp(descriptor: int, destination: Path) -> Path:
    """Copy a verified descriptor into a fresh file in the destination directory."""
    os.lseek(descriptor, 0, os.SEEK_SET)
    output, name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    temporary = Path(name)
    try:
        with os.fdopen(output, "wb") as target:
            while chunk := os.read(descriptor, 1 << 20):
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        return temporary
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise


def _staged_save_unchanged(path: Path, opened: os.stat_result, digest: str) -> bool:
    try:
        current, current_info = _open_regular(path, "scenario_staged_save")
    except (OSError, SessionError):
        return False
    try:
        current_digest = _digest_descriptor(current)
    except OSError:
        return False
    finally:
        os.close(current)
    return ((current_info.st_dev, current_info.st_ino) == (opened.st_dev, opened.st_ino)
            and current_digest == digest)


def _read_continuation(path: Path) -> bytes | None:
    try:
        return _read_regular(path, "scenario_continuation")[0]
    except FileNotFoundError:
        return None


def _staged_save_digest(path: Path) -> str:
    try:
        descriptor, _ = _open_regular(path, "scenario_staged_save")
    except FileNotFoundError as error:
        raise SessionError(f"scenario_staged_save_unavailable: {error}") from error
    try:
        return _digest_descriptor(descriptor)
    except OSError as error:
        raise SessionError(f"scenario_staged_save_unreadable: {error}") from error
    finally:
        os.close(descriptor)


def prepare_commands(user_data: Path, speed: int, *, state: dict) -> None:
    """Install the console commands the original runs when its map view starts.

    `speed` unpauses, so no input is sent to the game.
    """
    path, payload = user_data / COMMANDS, f"speed {speed}\n".encode()
    try:
        with path.open("xb") as stream:
            state["commands"] = (path, payload)
            stream.write(payload)
    except FileExistsError as error:
        raise SessionError(f"scenario_commands_exist: {path}") from error


def remove_commands(path: Path, payload: bytes) -> dict:
    """Remove the owned command file unless something else replaced it."""
    try:
        if path.is_symlink() or path.read_bytes() != payload:
            return {"path": str(path), "restored": False, "conflict": True}
        path.unlink()
    except OSError as error:
        return {"path": str(path), "restored": False, "error": str(error)}
    return {"path": str(path), "restored": True}


def restore_continuation(record: dict) -> dict:
    """Restore an unchanged continuation file and remove the owned working save."""
    path, backup = Path(record["path"]), Path(record["backup"])
    if record.get("existed") is True:
        if not backup.is_file():
            raise SessionError(f"scenario_backup_missing: cannot restore {path}")
        original = backup.read_bytes()
        if sha256_bytes(original) != record.get("original_sha256"):
            raise SessionError(f"scenario_backup_corrupt: backup digest mismatch for {path}")
    else:
        original = None
    base = {"path": str(path), "backup": str(backup),
            "save_path": record["save_path"]}
    result = {"restored": False, "reason": "termination unestablished"}
    try:
        current = _read_continuation(path)
    except SessionError as error:
        result.update(reason="conflict", conflict=True,
                      continuation_conflict=str(error))
    else:
        prepared = record.get("prepared")
        if current == original:
            result.update(restored=True, reason="already_original")
        elif current == prepared:
            try:
                if original is None:
                    if _read_continuation(path) != current:
                        raise SessionError(
                            "scenario_continuation_changed: the continuation file changed")
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, original, expected=current,
                                  reader=_read_continuation)
            except SessionError as error:
                result.update(reason="conflict", conflict=True,
                              continuation_conflict=str(error))
            except OSError as error:
                result.update(reason="restore_unverified", error=str(error))
            else:
                try:
                    actual = _read_continuation(path)
                except SessionError as error:
                    result.update(reason="conflict", conflict=True,
                                  continuation_conflict=str(error))
                else:
                    verified = actual == original
                    result.update(restored=verified,
                                  reason="restored" if verified else "restore_unverified")
        else:
            result.update(reason="conflict", conflict=True)
    working = Path(record["save_path"])
    try:
        info = working.lstat()
    except FileNotFoundError:
        info = None
    except OSError as error:
        result.update(restored=False, save_error=str(error))
    else:
        if info is not None and not stat.S_ISREG(info.st_mode):
            result.update(restored=False, reason="conflict", conflict=True,
                          save_conflict="the staged save is not a regular file")
        elif info is not None:
            try:
                descriptor, opened = _open_regular(working, "scenario_staged_save")
            except (OSError, SessionError) as error:
                result.update(restored=False, reason="conflict", conflict=True,
                              save_conflict=str(error))
            else:
                try:
                    digest = _digest_descriptor(descriptor)
                    if not _staged_save_unchanged(working, opened, digest):
                        result.update(restored=False, reason="conflict", conflict=True,
                                      save_conflict="the staged save was replaced or changed during cleanup")
                    else:
                        try:
                            changed = digest != record.get("save_sha256")
                            if changed:
                                result["save_changed"] = True
                            if result.get("restored") is True:
                                if changed:
                                    temporary = _copy_descriptor_temp(
                                        descriptor, Path(record["save_backup"]))
                                    if not _staged_save_unchanged(working, opened, digest):
                                        with suppress(OSError):
                                            temporary.unlink()
                                        result.update(restored=False, reason="conflict",
                                                      conflict=True, save_kept=True,
                                                      save_conflict="the staged save was replaced or changed during cleanup")
                                    else:
                                        try:
                                            os.replace(temporary, record["save_backup"])
                                        except OSError:
                                            with suppress(OSError):
                                                temporary.unlink()
                                            raise
                                        result["save_backup"] = record["save_backup"]
                                        if not _staged_save_unchanged(working, opened, digest):
                                            result.update(restored=False, reason="conflict",
                                                          conflict=True, save_kept=True,
                                                          save_conflict="the staged save was replaced or changed during cleanup")
                                        else:
                                            working.unlink()
                                            result["save_removed"] = True
                                elif not _staged_save_unchanged(working, opened, digest):
                                    result.update(restored=False, reason="conflict",
                                                  conflict=True, save_kept=True,
                                                  save_conflict="the staged save was replaced or changed during cleanup")
                                else:
                                    working.unlink()
                                    result["save_removed"] = True
                            else:
                                result["save_kept"] = True
                        except OSError as error:
                            result.update(restored=False, save_error=str(error), save_kept=True)
                except OSError as error:
                    result.update(restored=False, reason="conflict", conflict=True,
                                  save_conflict=str(error))
                finally:
                    os.close(descriptor)
    # The game copies an ironman save before rewriting it; the name is unique to the run.
    copied = working.with_name(f"{working.stem}_Backup{working.suffix}")
    if result.get("restored") is True and copied.is_file() and not copied.is_symlink():
        try:
            copied.unlink()
        except OSError as error:
            result.update(restored=False, save_error=str(error))
    return {**base, **result}


def restore_settings(record: dict, *, game_normalized: bool = False) -> dict:
    """Restore controlled values; borderless tolerance only after verified termination."""
    path, backup = Path(record["path"]), Path(record["backup"])
    if not backup.is_file():
        raise SessionError(f"settings_backup_missing: cannot restore {path}")
    original = backup.read_bytes()
    if sha256_bytes(original) != record.get("original_sha256"):
        raise SessionError(f"settings_backup_corrupt: backup digest mismatch for {path}")
    original_values = record.get("original_values")
    if not isinstance(original_values, dict):
        raise SessionError(f"settings_record_malformed: no original values for {path}")
    try:
        current = path.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError as exc:
        raise SessionError(f"settings_unreadable: {exc}") from exc

    base = {"path": str(path), "backup": str(backup),
            "original_sha256": sha256_bytes(original)}

    def state(restored: bool, **extra) -> dict:
        return {**base, "restored": restored, **extra}

    def conflict() -> dict:
        return {**base, "restored": False, "conflict": True,
                "expected_sha256": record.get("prepared_sha256"),
                "current_sha256": None if current is None else sha256_bytes(current)}

    if current == original:
        return state(True, reason="already_original", sha256=sha256_bytes(original))
    if current is None or sha256_bytes(current) == record.get("prepared_sha256"):
        expected = original
    else:
        try:
            lines, fields = _scan_graphics(
                current.decode("utf-8", errors="surrogateescape"))
        except (SessionError, UnicodeError):
            return conflict()
        values = _controlled(fields)
        if values == original_values:
            return state(True, reason="controlled_fields_already_original",
                         preserved_unrelated_changes=current != original,
                         sha256=sha256_bytes(current))
        wanted = _controlled()
        if any(values.get(name) != wanted[name]
               for name in wanted if name != "borderless" or not game_normalized):
            return conflict()
        expected = _replace_graphics_fields(
            lines, fields, original_values).encode("utf-8", errors="surrogateescape")
    try:
        _atomic_write(path, expected, expected=current)
        actual = path.read_bytes()
    except (OSError, SessionError) as error:
        return state(False, reason="restore_unverified", blocked=str(error))
    verified = actual == expected
    return state(
        verified,
        reason=("restored" if expected == original else "controlled_fields_restored")
        if verified else "restore_unverified",
        preserved_unrelated_changes=expected != original and actual != original,
        sha256=sha256_bytes(actual))


def scenario_metadata(binding: dict) -> dict:
    """The effective pinned-save and game-argument identity of one binding."""
    scenario = {}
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
                   settings_owned=False, launch_state="not_started")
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
        scenario = scenario_metadata(binding)
        if scenario:
            launch_request["scenario"] = scenario
        if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
               for key, role in (("placement_library", "placement"),
                                 ("isolation_library", "isolate"),
                                 ("window_probe", "window_probe"))):
            raise SessionError("the display launch identities differ from the operator binding")
        if cancelled() or close_to(deadline, limit, 15):
            raise SessionError("the bounded session closed before settings preparation")
        session.update(lease_fds=(lease_fd, live_fd), launch_request=launch_request)
        if binding.get("continueSave") is not None:
            session["continue_save"] = binding["continueSave"]
        session["speed"] = binding.get("speed")
        yield session


@contextmanager
def settings(session: dict, *, cancelled=lambda: False,
             receipt_root: Path | None = None):
    """Own the configured executable's settings for the launch interval and restore them."""
    root = Path(session["root"])
    destination = Path(receipt_root) if receipt_root is not None else root
    user_data = original_process.DEFAULT_SETTINGS.parent
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    check_manual_game(session["launch_request"]["executable"])
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    session["launch_state"] = "not_started"
    try:
        record = prepare_windowed_settings(user_data, run_dir=root, state=session)
        continuation = None
        if session.get("continue_save") is not None:
            continuation = prepare_continuation(
                user_data, session["continue_save"], run_dir=root, state=session)
        if session.get("speed") is not None:
            prepare_commands(user_data, session["speed"], state=session)
        if cancelled():
            raise SessionError("the bounded session was cancelled before launch")
        try:
            conflict = {"primary": "primary settings changed before launch"} \
                if Path(record["path"]).read_bytes() != record.get("prepared") else {}
        except OSError as error:
            conflict = {"primary": f"settings_unreadable: {error}"}
        if continuation is not None:
            try:
                current = _read_continuation(Path(continuation["path"]))
            except SessionError as error:
                conflict["continuation"] = str(error)
            else:
                if current != continuation["prepared"]:
                    conflict["continuation"] = "scenario continuation changed before launch"
            try:
                staged = _staged_save_digest(Path(continuation["save_path"]))
            except SessionError as error:
                conflict["save"] = str(error)
            else:
                if staged != continuation["save_sha256"]:
                    conflict["save"] = "scenario staged save differs from its digest"
        if conflict:
            record["conflict"] = {**(record.get("conflict") or {}), **conflict}
            if "continuation" in conflict or "save" in conflict:
                raise SessionError("scenario_changed: shared scenario state changed before launch")
            raise SessionError("settings_changed: shared settings changed before launch")
        yield session
    finally:
        record = session.get("settings")
        if record:
            launch_state = session.get("launch_state", "uncertain")
            conflict = record.get("conflict") if isinstance(record.get("conflict"), dict) else {}
            primary = {"restored": False, "reason": "termination unestablished"}
            if launch_state == "not_started" and conflict.get("primary"):
                primary = {"restored": False, "conflict": True,
                           "reason": "settings_changed_before_launch"}
            elif launch_state == "not_started" and not record.get("written"):
                primary = {"restored": True, "reason": "not_started"}
            elif launch_state in ("terminated", "not_started"):
                try:
                    primary = restore_settings(
                        record, game_normalized=launch_state == "terminated")
                except (OSError, SessionError) as error:
                    primary = {"restored": False, "error": str(error)}
            primary.update(path=record["path"], backup=record["backup"])
            continuation = session.get("continuation")
            continuation_result = None
            if continuation:
                if launch_state in ("terminated", "not_started"):
                    try:
                        continuation_result = restore_continuation(continuation)
                    except (OSError, SessionError) as error:
                        continuation_result = {
                            "restored": False, "error": str(error),
                            "path": continuation.get("path"),
                            "backup": continuation.get("backup"),
                            "save_path": continuation.get("save_path")}
                else:
                    continuation_result = {
                        "restored": False, "reason": "termination unestablished",
                        "path": continuation.get("path"),
                        "backup": continuation.get("backup"),
                        "save_path": continuation.get("save_path")}
            commands = None
            if session.get("commands"):
                commands = remove_commands(*session["commands"]) \
                    if launch_state in ("terminated", "not_started") else \
                    {"restored": False, "reason": "termination unestablished"}
            restored = bool(primary.get("restored") is True and not conflict and
                            all(part is None or part.get("restored") is True
                                for part in (continuation_result, commands)))
            receipt = dict(restored=restored, primary=primary, cancelled=bool(cancelled()))
            if commands is not None:
                receipt["commands"] = commands
            if continuation_result is not None:
                receipt["continuation"] = continuation_result
            if len(session.get("display_preflight", [])) == 2:
                receipt["display_preflight"] = session["display_preflight"]
            (destination / "display-restoration.json").write_text(json.dumps(receipt))
            session["restored"] = restored

