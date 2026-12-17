"""Operator-authorized live launch envelope.

One owner for the bounded launch conditions shared by rendering capture and
function observation: the host-wide lease, the qualified background display,
the pinned display identities, windowed settings, the experiment deadline and
the restoration receipts. The execution mechanism (direct native run or LLDB)
stays with its existing owner.
"""

from __future__ import annotations

from contextlib import contextmanager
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

from tools import original_process, process
from tools.evidence import sha256_bytes

DEFAULT_LEASE_DIR = Path("/tmp") / f"eu4-mac-perf-launch-lease-{os.getuid()}"
DEFAULT_DISPLAY = "EU4 Test"
QUALIFIED_DISPLAY = (1920, 1200)
DEFAULT_WINDOW = (1728, 1117)
DEFAULT_MARGIN = 27


class SessionError(RuntimeError):
    """The bounded launch conditions are not established."""


def restoration_ok(document: object) -> bool:
    """Whether one restoration document records successful primary and alternate restore."""
    return (isinstance(document, dict) and document.get("restored") is True and all(
        isinstance(document.get(role), dict) and document[role].get("restored") is True
        for role in ("primary", "alternate")))


CANCELLED_OUTCOME = "the outer launch envelope was cancelled"


def failure_settlement(session: dict | None, launch_possible: bool
                       ) -> tuple[bool, str, bool]:
    """Shared pre/post-launch failure decision: preserve recovery, outcome, uncertain."""
    uncertain = (isinstance(session, dict) and session.get("settings_owned") is True
                 and session.get("restored") is not True)
    return (launch_possible or uncertain,
            "unsettled" if launch_possible else "not_started", uncertain)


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


def watch_sigterm():
    """Install a SIGTERM cancellation flag; return the flag reader and restorer."""
    state = {"cancelled": False}

    def cancel(_signum, _frame):
        state["cancelled"] = True

    previous = signal.signal(signal.SIGTERM, cancel)
    return lambda: state["cancelled"], lambda: signal.signal(signal.SIGTERM, previous)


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
    try:
        directory.chmod(0o700)
    except OSError:
        pass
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
def acquire(executable: Path | str, *, check_manual: bool = True):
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
        if check_manual:
            check_manual_game(executable)
        yield fd, live_fd
    finally:
        for descriptor in (live_fd, fd):
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass


# ---------------------------------------------------------------------------
# Qualified virtual display
# ---------------------------------------------------------------------------

def _run(command: list, timeout: float = 30, *, cancelled=None):
    try:
        return process.run([str(item) for item in command], timeout=timeout,
                           handle_sigterm=False, cancelled=cancelled)
    except (OSError, TimeoutError) as exc:
        raise SessionError(f"display_probe_failed: {command[0]}: {exc}") from exc
    except SystemExit as exc:
        if cancelled is not None and cancelled():
            raise SessionError(f"display_probe_cancelled: {command[0]}") from exc
        raise


def _identifier(*, cancelled=None) -> int | None:
    executable = shutil.which("betterdisplaycli")
    if not executable:
        raise SessionError(
            "betterdisplay_missing: betterdisplaycli is not installed; "
            "background EU4 mode needs BetterDisplay")
    ran = _run([executable, "get", f"-name={DEFAULT_DISPLAY}", "-identifiers"],
               cancelled=cancelled)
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
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _display(probe: Path, display_id: int, *, cancelled=None) -> dict:
    ran = _run([probe, "display", str(display_id)], 15, cancelled=cancelled)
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
    numeric = ("origin_x", "origin_y", "width", "height")
    integers = ("display_id", "pixel_width", "pixel_height")
    booleans = ("main", "hidpi", "valid")
    if (any(not _number(record.get(key)) for key in numeric)
            or any(type(record.get(key)) is not int for key in integers)
            or any(type(record.get(key)) is not bool for key in booleans)
            or record["display_id"] != display_id):
        raise SessionError("display_observation_incomplete")
    return record


def find_display(probe: Path, *, cancelled=None) -> dict | None:
    display_id = _identifier(cancelled=cancelled)
    if display_id is None:
        return None
    record = _display(probe, display_id, cancelled=cancelled)
    return record if record["valid"] else None


# ---------------------------------------------------------------------------
# Windowed settings preparation and restoration
# ---------------------------------------------------------------------------

_UNCHECKED = object()


def _atomic_write(path: Path, payload: bytes, *, expected=_UNCHECKED) -> None:
    temporary = path.with_name(path.name + ".harness-tmp")
    try:
        with temporary.open("wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if expected is not _UNCHECKED:
            try:
                current = path.read_bytes()
            except FileNotFoundError:
                current = None
            if current != expected:
                raise SessionError("settings_changed: source changed before replacement")
        os.replace(temporary, path)
    except BaseException:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    try:
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError:
        pass


_CONTROLLED = ("fullScreen", "x", "y")
_CONTROL_KEYS = {"fullscreen": "fullScreen", "x": "x", "y": "y"}
_FIELD_SCOPE = {"fullScreen": ("graphics",), "x": ("graphics", "size"),
                "y": ("graphics", "size")}


def _scan_graphics(text: str) -> tuple[list[str], dict[str, tuple[int, str]]]:
    """Locate the controlled fields within one scanned settings document."""
    lines = text.splitlines(keepends=True)
    fields: dict[str, tuple[int, str]] = {}
    stack: list[str] = []
    pending = None
    blocks = {"graphics": 0, "size": 0}

    def count_block(key):
        if ((key == "graphics" and not stack)
                or (key == "size" and stack == ["graphics"])):
            blocks[key] += 1
            if blocks[key] > 1:
                raise SessionError(f"settings_malformed: duplicate {key} block")

    for index, line in enumerate(lines):
        body = line.partition("#")[0].strip()
        if not body:
            continue
        if pending is not None:
            if body != "{":
                raise SessionError("settings_malformed: incomplete block opening")
            count_block(pending)
            stack.append(pending)
            pending = None
            continue
        if body.startswith("}"):
            if any(character != "}" for character in body):
                raise SessionError("settings_malformed: trailing closing-brace content")
            for _ in body:
                if not stack:
                    raise SessionError("settings_malformed: unbalanced closing brace")
                stack.pop()
            continue
        match = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.*)$", body)
        if match is None:
            raise SessionError("settings_malformed: unrecognised line")
        key, value = match.group(1).casefold(), match.group(2).strip()
        if value == "":
            pending = key
            continue
        if value == "{":
            count_block(key)
            stack.append(key)
            continue
        if value == "{}":
            count_block(key)
            continue
        if "{" in value or "}" in value:
            raise SessionError("settings_malformed: unsupported block syntax")
        controlled = _CONTROL_KEYS.get(key)
        if controlled:
            if tuple(stack) == _FIELD_SCOPE[controlled]:
                if controlled in fields:
                    raise SessionError(f"settings_malformed: duplicate {controlled}")
                if controlled == "fullScreen" and value not in ("yes", "no"):
                    raise SessionError("settings_malformed: invalid fullScreen")
                if controlled in ("x", "y") and re.fullmatch(r"\d+", value) is None:
                    raise SessionError(f"settings_malformed: invalid {controlled}")
                fields[controlled] = (index, value)
            elif "graphics" in stack:
                raise SessionError(
                    f"settings_malformed: improperly nested {controlled}")
    if pending is not None or stack:
        raise SessionError("settings_malformed: unbalanced graphics block")
    missing = [key for key in _CONTROLLED if key not in fields]
    if missing:
        raise SessionError("settings_malformed: missing " + ", ".join(missing))
    return lines, fields


def _values(fields: dict[str, tuple[int, str]]) -> dict[str, str]:
    return {key: fields[key][1] for key in _CONTROLLED}


def _windowed() -> dict[str, str]:
    return {"fullScreen": "no", "x": str(DEFAULT_WINDOW[0]), "y": str(DEFAULT_WINDOW[1])}


def _replace_graphics_fields(lines: list[str], fields: dict[str, tuple[int, str]],
                             values: dict[str, str]) -> str:
    output = list(lines)
    for key in _CONTROLLED:
        index, _ = fields[key]
        line = output[index]
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        raw = line[:-len(ending)] if ending else line
        body, marker, comment = raw.partition("#")
        match = re.match(r"^(\s*[^=]*=\s*)(.*?)(\s*)$", body)
        if match is None:
            raise SessionError(f"settings_malformed: invalid {key} line")
        output[index] = match.group(1) + values[key] + match.group(3) + marker + comment + ending
    return "".join(output)


def prepare_windowed_settings(user_data: Path | str, *, run_dir: Path | str,
                              state: dict | None = None) -> dict:
    """Scan, back up and apply the windowed controls without a second parse."""
    path = Path(user_data) / "settings.txt"
    if not path.is_file():
        raise SessionError(f"settings_missing: no settings.txt under {user_data}")
    original = path.read_bytes()
    text = original.decode("utf-8", errors="surrogateescape")
    lines, fields = _scan_graphics(text)
    original_values = _values(fields)
    wanted = _windowed()
    changed = original_values != wanted
    rewritten = original
    if changed:
        rewritten = _replace_graphics_fields(
            lines, fields, wanted).encode("utf-8", errors="surrogateescape")
    backup = Path(run_dir) / "display" / "settings.txt.original"
    backup.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(backup, original)
    record = {"changed": changed, "written": False, "path": str(path),
              "backup": str(backup), "original_sha256": sha256_bytes(original),
              "prepared_sha256": sha256_bytes(rewritten),
              "original_values": original_values}
    if state is not None:
        state["settings"] = record
        state["settings_owned"] = True
    if changed:
        try:
            _atomic_write(path, rewritten, expected=original)
        except BaseException:
            if state is not None:
                try:
                    replaced = path.read_bytes() == rewritten
                except OSError:
                    replaced = True
                if replaced:
                    record["written"] = True
                else:
                    state["settings_owned"] = False
                    state.pop("settings", None)
            raise
        record["written"] = True
        try:
            actual = path.read_bytes()
        except OSError as error:
            raise SessionError(f"settings_apply_failed: {error}") from error
        if actual != rewritten:
            raise SessionError("settings_apply_failed: replacement bytes were not retained")
    return record


def _conflict(record: dict, path: Path, backup: Path, original: bytes,
              current: bytes) -> dict:
    return {"restored": False, "conflict": True, "path": str(path),
            "backup": str(backup),
            "expected_sha256": record.get("prepared_sha256"),
            "current_sha256": sha256_bytes(current),
            "original_sha256": sha256_bytes(original)}


def restore_settings(record: dict) -> dict:
    """Restore the controlled settings once, parsing only a modified current file."""
    path = Path(record["path"])
    backup = Path(record["backup"])
    if not backup.is_file():
        raise SessionError(f"settings_backup_missing: cannot restore {path}")
    original = backup.read_bytes()
    if sha256_bytes(original) != record.get("original_sha256"):
        raise SessionError(f"settings_backup_corrupt: backup digest mismatch for {path}")
    original_values = record.get("original_values")
    if not isinstance(original_values, dict):
        _, fields = _scan_graphics(original.decode("utf-8", errors="surrogateescape"))
        original_values = _values(fields)
    try:
        current = path.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError as exc:
        raise SessionError(f"settings_unreadable: {exc}") from exc
    if current == original:
        return {"restored": True, "reason": "already_original", "path": str(path),
                "sha256": sha256_bytes(original)}
    if current is None:
        expected = original
    elif sha256_bytes(current) == record.get("prepared_sha256"):
        expected = original
    else:
        wanted = _windowed()
        try:
            lines, fields = _scan_graphics(
                current.decode("utf-8", errors="surrogateescape"))
            current_values = _values(fields)
        except (SessionError, UnicodeError):
            return _conflict(record, path, backup, original, current)
        if current_values == original_values:
            return {"restored": True, "reason": "controlled_fields_already_original",
                    "preserved_unrelated_changes": current != original,
                    "path": str(path), "sha256": sha256_bytes(current),
                    "original_sha256": sha256_bytes(original)}
        if current_values != wanted:
            return _conflict(record, path, backup, original, current)
        expected = (original if sha256_bytes(current) == record.get("prepared_sha256")
                    else _replace_graphics_fields(
                        lines, fields, original_values).encode("utf-8",
                                                               errors="surrogateescape"))
    try:
        _atomic_write(path, expected, expected=current)
        actual = path.read_bytes()
    except (OSError, SessionError) as error:
        return {"restored": False, "reason": "restore_unverified",
                "blocked": str(error), "path": str(path), "backup": str(backup),
                "original_sha256": sha256_bytes(original)}
    verified = actual == expected
    return {"restored": verified,
            "reason": ("restored" if expected == original else "controlled_fields_restored")
                      if verified else "restore_unverified",
            "preserved_unrelated_changes": expected != original and actual != original,
            "path": str(path), "sha256": sha256_bytes(actual),
            "original_sha256": sha256_bytes(original)}


def _restore_exact(path: Path, before: bytes | None) -> dict:
    record = {"path": str(path), "existed": before is not None,
              "created": False, "changed": False, "restored": True}
    try:
        current = path.read_bytes() if path.is_file() else None
        if before is None:
            if current is None:
                return record
            path.unlink()
            record["changed"] = record["created"] = True
            record["restored"] = not path.exists()
            return record
        if current == before:
            return record
        record["changed"] = True
        _atomic_write(path, before, expected=current)
        record["restored"] = path.read_bytes() == before
        return record
    except (OSError, SessionError) as error:
        record["restored"] = False
        record["blocked"] = str(error)
        return record


def _snapshot_alternate(path: Path, run_dir: Path | str) -> dict:
    """Retain the alternate GOG settings bytes or prior absence before launch."""
    directory = Path(run_dir) / "display"
    directory.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        original = path.read_bytes()
        backup = directory / "settings.txt.alternate.original"
        _atomic_write(backup, original)
        return {"path": str(path), "existed": True, "backup": str(backup),
                "absence_marker": None, "original_sha256": sha256_bytes(original)}
    marker = directory / "settings.txt.alternate.absent"
    _atomic_write(marker, b"")
    return {"path": str(path), "existed": False, "backup": None,
            "absence_marker": str(marker), "original_sha256": None}


def _restore_alternate(snapshot: dict) -> dict:
    try:
        if snapshot.get("existed"):
            original = Path(snapshot["backup"]).read_bytes()
            if sha256_bytes(original) != snapshot.get("original_sha256"):
                return {**snapshot, "restored": False,
                        "blocked": "the alternate settings backup is corrupt"}
        else:
            if not Path(snapshot["absence_marker"]).is_file():
                return {**snapshot, "restored": False,
                        "blocked": "the alternate settings absence record is missing"}
            original = None
        return {**snapshot, **_restore_exact(Path(snapshot["path"]), original)}
    except OSError as error:
        return {**snapshot, "restored": False,
                "blocked": f"the alternate settings restoration failed: {error}"}


def _alternate_not_started(snapshot: dict) -> dict:
    path = Path(snapshot["path"])
    if snapshot.get("existed"):
        original = Path(snapshot["backup"]).read_bytes()
        if sha256_bytes(original) != snapshot.get("original_sha256"):
            return {**snapshot, "restored": False,
                    "blocked": "the alternate settings backup is corrupt"}
        current = path.read_bytes() if path.is_file() else None
        if current == original:
            return {**snapshot, "restored": True, "reason": "not_started"}
        return {**snapshot, "restored": False, "conflict": True,
                "reason": "concurrent_change"}
    if not path.exists():
        return {**snapshot, "restored": True, "reason": "not_started"}
    return {**snapshot, "restored": False, "conflict": True,
            "reason": "concurrent_change"}


@contextmanager
def bounded(binding: dict, *, root: Path, cancelled=lambda: False,
            state: dict | None = None):
    """Acquire the lease, qualified display and verified launch request."""
    deadline, limit = binding["deadline"], min(120, binding["limit"])
    paths = {key: Path(pair[0]) for key, pair in binding["files"].items()}
    session = state if state is not None else {}
    session.update(deadline=deadline, limit=limit, root=Path(root), restored=False,
                   settings_owned=False, launch_state="not_started")
    with acquire(paths["exe"], check_manual=False) as (lease_fd, live_fd):
        try:
            probe_digest = sha256_bytes(paths["window_probe"].read_bytes())
        except OSError as error:
            raise SessionError(f"display probe identity unavailable: {error}") from error
        if probe_digest != binding["files"]["window_probe"][1]:
            raise SessionError("the display probe differs from the operator binding")
        screen = find_display(paths["window_probe"], cancelled=cancelled)
        if (not screen or screen["main"] or screen["hidpi"]
                or screen["valid"] is not True
                or (screen["width"], screen["height"], screen["pixel_width"],
                    screen["pixel_height"]) != (*QUALIFIED_DISPLAY, *QUALIFIED_DISPLAY)):
            raise SessionError("the qualified background display is unavailable")
        launch_request = original_process.prepare(
            **{key: value for key, value in paths.items() if key != "library"},
            window_pos=f"{int(screen['origin_x'] + DEFAULT_MARGIN)},"
                       f"{int(screen['origin_y'] + DEFAULT_MARGIN)}",
            display_name=DEFAULT_DISPLAY, display_id=str(screen["display_id"]),
            window_size=f"{DEFAULT_WINDOW[0]}x{DEFAULT_WINDOW[1]}",
            margin=str(DEFAULT_MARGIN),
            display_origin=f"{int(screen['origin_x'])},{int(screen['origin_y'])}",
            display_size=f"{QUALIFIED_DISPLAY[0]}x{QUALIFIED_DISPLAY[1]}",
            handle_sigterm=False, cancelled=cancelled)
        if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
               for key, role in (("placement_library", "placement"),
                                 ("isolation_library", "isolate"),
                                 ("window_probe", "window_probe"))):
            raise SessionError("the display launch identities differ from the operator binding")
        check_manual_game(paths["exe"])
        if cancelled() or close_to(deadline, limit, 15):
            raise SessionError("the bounded session closed before settings preparation")
        session.update(lease_fds=(lease_fd, live_fd), launch_request=launch_request)
        yield session


@contextmanager
def settings(session: dict, *, cancelled=lambda: False):
    """Own shared settings for the short launch interval and retain restoration."""
    root = Path(session["root"])
    alternate = original_process.DEFAULT_SETTINGS
    user_data = alternate.parent.with_name("Europa Universalis IV")
    if cancelled():
        raise SessionError("the bounded session was cancelled before settings")
    alternate_snapshot = _snapshot_alternate(alternate, root)
    session["launch_state"] = "not_started"
    try:
        record = prepare_windowed_settings(user_data, run_dir=root, state=session)
        if cancelled():
            raise SessionError("the bounded session was cancelled before launch")
        yield session
    finally:
        record = session.get("settings")
        if record:
            launch_state = session.get("launch_state", "uncertain")
            primary = {"restored": False, "reason": "termination unestablished",
                       "path": record["path"], "backup": record["backup"]}
            secondary = {**alternate_snapshot, "restored": False,
                         "reason": "termination unestablished"}
            if launch_state == "not_started":
                if record.get("written"):
                    try:
                        primary = restore_settings(record)
                    except (OSError, SessionError) as error:
                        primary = {"restored": False, "error": str(error),
                                   "path": record["path"], "backup": record["backup"]}
                else:
                    primary = {"restored": True, "reason": "not_started",
                               "path": record["path"]}
                try:
                    secondary = _alternate_not_started(alternate_snapshot)
                except OSError as error:
                    secondary = {**alternate_snapshot, "restored": False,
                                 "blocked": str(error)}
            elif launch_state == "terminated":
                try:
                    primary = restore_settings(record)
                except (OSError, SessionError) as error:
                    primary = {"restored": False, "error": str(error),
                               "path": record["path"], "backup": record["backup"]}
                secondary = _restore_alternate(alternate_snapshot)
            restored = bool(primary.get("restored") is True
                            and secondary.get("restored") is True)
            payload = json.dumps(dict(restored=restored, primary=primary,
                                      alternate=secondary,
                                      cancelled=bool(cancelled())))
            (root / "display-restoration.json").write_text(payload)
            session.update(restored=restored, restoration=payload)

