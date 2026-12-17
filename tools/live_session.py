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
import math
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
QUALIFIED_DISPLAY = original_process.QUALIFIED_DISPLAY
DEFAULT_WINDOW = original_process.DEFAULT_WINDOW
DEFAULT_MARGIN = original_process.DEFAULT_MARGIN


class SessionError(RuntimeError):
    """The bounded launch conditions are not established."""


class _SettingsChanged(SessionError):
    """The expected settings bytes changed before replacement occurred."""


def restoration_ok(document: object) -> bool:
    """Whether one restoration document records successful primary and alternate restore."""
    return (isinstance(document, dict) and document.get("restored") is True and all(
        isinstance(document.get(role), dict) and document[role].get("restored") is True
        for role in ("primary", "alternate")))


CANCELLED_OUTCOME = "the outer launch envelope was cancelled"


def failure_settlement(session: dict | None) -> tuple[bool, str, bool]:
    """Shared failure decision, deriving launch possibility once from the session."""
    if not isinstance(session, dict):
        return False, "not_started", False
    launch_possible = session.get("launch_state", "not_started") != "not_started"
    owned = (session.get("settings_owned") is True
             and isinstance(session.get("settings"), dict))
    uncertain = owned and session.get("restored") is not True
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
                try:
                    os.close(descriptor)
                except OSError:
                    pass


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
            and math.isfinite(value))


def _display(probe: Path, display_id: int, *, cancelled=None, deadline=None) -> dict:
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
    if (any(not _number(record.get(key)) for key in numeric)
            or any(type(record.get(key)) is not int for key in integers)
            or any(type(record.get(key)) is not bool for key in booleans)
            or record["display_id"] != display_id):
        raise SessionError("display_observation_incomplete")
    try:
        original_process.qualified_display_values(
            record["display_id"], record["main_display_id"], record["width"],
            record["height"], record["pixel_width"], record["pixel_height"],
            record["origin_x"], record["origin_y"], mode_width=record["mode_width"],
            mode_height=record["mode_height"], main=record["main"],
            hidpi=record["hidpi"], valid=record["valid"])
    except original_process.LaunchError:
        raise SessionError("display_observation_incomplete") from None
    return record


def find_display(probe: Path, *, cancelled=None, deadline=None) -> dict | None:
    display_id = _identifier(cancelled=cancelled, deadline=deadline)
    if display_id is None:
        return None
    record = _display(probe, display_id, cancelled=cancelled, deadline=deadline)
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
                raise _SettingsChanged("settings_changed: source changed before replacement")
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


_CONTROLLED = {
    "fullscreen": ("fullScreen", ("graphics",), "no"),
    "x": ("x", ("graphics", "size"), str(DEFAULT_WINDOW[0])),
    "y": ("y", ("graphics", "size"), str(DEFAULT_WINDOW[1])),
}
_BLOCKS = {"graphics": (), "size": ("graphics",)}


def _scan_graphics(text: str) -> tuple[list[str], dict[str, tuple[int, int, int, str]]]:
    """Locate the controlled fields and their value spans in one settings scan."""
    lines = text.splitlines(keepends=True)
    fields: dict[str, tuple[int, int, int, str]] = {}
    stack: list[str] = []
    pending = None
    blocks = {"graphics": 0, "size": 0}

    def count_block(key):
        scope = _BLOCKS.get(key)
        if scope is not None and tuple(stack) == scope:
            blocks[key] += 1
            if blocks[key] > 1:
                raise SessionError(f"settings_malformed: duplicate {key} block")

    for index, line in enumerate(lines):
        before = line.partition("#")[0]
        content = before.strip()
        if not content:
            continue
        if pending is not None:
            if content != "{":
                raise SessionError("settings_malformed: incomplete block opening")
            count_block(pending)
            stack.append(pending)
            pending = None
            continue
        if content.startswith("}"):
            if any(character != "}" for character in content):
                raise SessionError("settings_malformed: trailing closing-brace content")
            for _ in content:
                if not stack:
                    raise SessionError("settings_malformed: unbalanced closing brace")
                stack.pop()
            continue
        match = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.*)$", content)
        if match is None:
            raise SessionError("settings_malformed: unrecognised line")
        key, raw_value = match.group(1).casefold(), match.group(2)
        value = raw_value.strip()
        value_start = line.index(content) + match.start(2) + (
            len(raw_value) - len(raw_value.lstrip()))
        value_end = value_start + len(value)
        block_scope = _BLOCKS.get(key)
        if block_scope is not None and tuple(stack) == block_scope:
            if value == "":
                pending = key
                continue
            if value not in ("{", "{}"):
                raise SessionError(f"settings_malformed: invalid {key} block")
            count_block(key)
            if value == "{":
                stack.append(key)
            continue
        control = _CONTROLLED.get(key)
        if control is not None:
            name, scope, _ = control
            if tuple(stack) == scope:
                if (name in fields or not value or "{" in value or "}" in value
                        or (name == "fullScreen" and value not in ("yes", "no"))
                        or (name != "fullScreen"
                            and re.fullmatch(r"\d+", value) is None)):
                    raise SessionError(f"settings_malformed: invalid {name} field")
                fields[name] = (index, value_start, value_end, value)
                continue
            if "graphics" in stack:
                raise SessionError(
                    f"settings_malformed: improperly nested {name}")
        if value == "":
            pending = key
            continue
        if value == "{":
            stack.append(key)
            continue
        if value == "{}":
            continue
        if "{" in value or "}" in value:
            raise SessionError("settings_malformed: unsupported block syntax")
    if pending is not None or stack:
        raise SessionError("settings_malformed: unbalanced graphics block")
    missing = [name for name, _, _ in _CONTROLLED.values() if name not in fields]
    if missing:
        raise SessionError("settings_malformed: missing " + ", ".join(missing))
    return lines, fields


def _values(fields: dict[str, tuple[int, int, int, str]]) -> dict[str, str]:
    return {name: fields[name][3] for name, _, _ in _CONTROLLED.values()}


def _windowed() -> dict[str, str]:
    return {name: value for name, _, value in _CONTROLLED.values()}


def _replace_graphics_fields(lines: list[str],
                             fields: dict[str, tuple[int, int, int, str]],
                             values: dict[str, str]) -> str:
    output = list(lines)
    for name, _, _ in _CONTROLLED.values():
        index, start, end, _ = fields[name]
        line = output[index]
        output[index] = line[:start] + values[name] + line[end:]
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


def _settings_state(path: Path, backup: Path, original: bytes, restored: bool,
                    **extra) -> dict:
    return {"path": str(path), "backup": str(backup), "restored": restored,
            "original_sha256": sha256_bytes(original), **extra}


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
        raise SessionError(f"settings_record_malformed: no original values for {path}")
    try:
        current = path.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError as exc:
        raise SessionError(f"settings_unreadable: {exc}") from exc
    if current == original:
        return _settings_state(path, backup, original, True,
                               reason="already_original", sha256=sha256_bytes(original))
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
            return _settings_state(
                path, backup, original, True, reason="controlled_fields_already_original",
                preserved_unrelated_changes=current != original,
                sha256=sha256_bytes(current))
        if current_values != wanted:
            return _conflict(record, path, backup, original, current)
        expected = _replace_graphics_fields(
            lines, fields, original_values).encode("utf-8", errors="surrogateescape")
    try:
        _atomic_write(path, expected, expected=current)
        actual = path.read_bytes()
    except (OSError, SessionError) as error:
        return _settings_state(path, backup, original, False,
                               reason="restore_unverified", blocked=str(error))
    verified = actual == expected
    return _settings_state(
        path, backup, original, verified,
        reason=("restored" if expected == original else "controlled_fields_restored")
        if verified else "restore_unverified",
        preserved_unrelated_changes=expected != original and actual != original,
        sha256=sha256_bytes(actual))


def _read_optional(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _restore_exact(path: Path, before: bytes | None, *,
                   current: object = _UNCHECKED) -> dict:
    record = {"path": str(path), "existed": before is not None,
              "created": False, "changed": False, "restored": True}
    try:
        if current is _UNCHECKED:
            current = _read_optional(path)
        if current == before:
            if _read_optional(path) != current:
                record.update(restored=False, conflict=True,
                              reason="concurrent_change")
            return record
        if before is None:
            if _read_optional(path) != current:
                record.update(restored=False, conflict=True,
                              reason="concurrent_change")
                return record
            path.unlink()
            record["changed"] = record["created"] = True
            record["restored"] = not path.exists()
        else:
            record["changed"] = True
            _atomic_write(path, before, expected=current)
            record["restored"] = path.read_bytes() == before
    except _SettingsChanged:
        record.update(restored=False, conflict=True, reason="concurrent_change")
    except (OSError, SessionError) as error:
        record["restored"], record["blocked"] = False, str(error)
    return record

def _snapshot_alternate(path: Path, run_dir: Path | str) -> dict:
    """Retain the alternate GOG settings bytes or prior absence before launch."""
    directory = Path(run_dir) / "display"
    directory.mkdir(parents=True, exist_ok=True)
    original = _read_optional(path)
    if original is not None:
        backup = directory / "settings.txt.alternate.original"
        _atomic_write(backup, original)
        return {"path": str(path), "existed": True, "backup": str(backup),
                "absence_marker": None, "original_sha256": sha256_bytes(original)}
    marker = directory / "settings.txt.alternate.absent"
    _atomic_write(marker, b"")
    return {"path": str(path), "existed": False, "backup": None,
            "absence_marker": str(marker), "original_sha256": None}

def _alternate_original(snapshot: dict) -> bytes | None:
    if not snapshot.get("existed"):
        if not Path(snapshot["absence_marker"]).is_file():
            raise SessionError("the alternate settings absence record is missing")
        return None
    original = Path(snapshot["backup"]).read_bytes()
    if sha256_bytes(original) != snapshot.get("original_sha256"):
        raise SessionError("the alternate settings backup is corrupt")
    return original


def _settle_alternate(snapshot: dict, before_launch: bool) -> dict:
    path = Path(snapshot["path"])
    try:
        original = _alternate_original(snapshot)
        current = _read_optional(path)
    except (OSError, SessionError) as error:
        return {**snapshot, "restored": False, "blocked": str(error)}
    if current == original:
        return {**snapshot, "restored": True,
                **({"reason": "not_started"} if before_launch else {})}
    if before_launch:
        return {**snapshot, "restored": False, "conflict": True,
                "reason": "concurrent_change"}
    return {**snapshot, **_restore_exact(path, original, current=current)}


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
        screen = find_display(paths["window_probe"], cancelled=cancelled,
                              deadline=helper_deadline)
        if not screen:
            raise SessionError("the qualified background display is unavailable")
        try:
            original_process.qualified_display_values(
                screen.get("display_id"), screen.get("main_display_id"),
                screen.get("width"), screen.get("height"),
                screen.get("pixel_width"), screen.get("pixel_height"),
                screen.get("origin_x"), screen.get("origin_y"),
                mode_width=screen.get("mode_width"), mode_height=screen.get("mode_height"),
                main=screen.get("main"), hidpi=screen.get("hidpi"),
                valid=screen.get("valid"))
        except (KeyError, TypeError, original_process.LaunchError):
            raise SessionError("the qualified background display is unavailable") from None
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
            handle_sigterm=False, cancelled=cancelled, deadline=helper_deadline)
        if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
               for key, role in (("placement_library", "placement"),
                                 ("isolation_library", "isolate"),
                                 ("window_probe", "window_probe"))):
            raise SessionError("the display launch identities differ from the operator binding")
        if cancelled() or close_to(deadline, limit, 15):
            raise SessionError("the bounded session closed before settings preparation")
        session.update(lease_fds=(lease_fd, live_fd), launch_request=launch_request)
        yield session


def _handoff_conflict(record: dict, snapshot: dict) -> dict:
    conflict = {}
    for name, path, expected in (("primary", record["path"], record.get("prepared")),
                                 ("alternate", snapshot["path"], None)):
        try:
            if name == "alternate":
                expected = _alternate_original(snapshot)
            if _read_optional(Path(path)) != expected:
                conflict[name] = f"{name} settings changed before launch"
        except (OSError, SessionError) as error:
            conflict[name] = f"settings_unreadable: {error}"
    return conflict


@contextmanager
def settings(session: dict, *, cancelled=lambda: False,
             receipt_root: Path | None = None):
    """Own shared settings for the short launch interval and retain restoration."""
    root = Path(session["root"])
    destination = Path(receipt_root) if receipt_root is not None else root
    alternate = original_process.DEFAULT_SETTINGS
    user_data = alternate.parent.with_name("Europa Universalis IV")
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    check_manual_game(session["launch_request"]["executable"])
    if cancelled():
        raise SessionError("the bounded session closed before settings")
    alternate_snapshot = _snapshot_alternate(alternate, root)
    session["launch_state"] = "not_started"
    try:
        record = prepare_windowed_settings(user_data, run_dir=root, state=session)
        if cancelled():
            raise SessionError("the bounded session was cancelled before launch")
        if conflict := _handoff_conflict(record, alternate_snapshot):
            record["conflict"] = {**(record.get("conflict") or {}), **conflict}
            raise SessionError("settings_changed: shared settings changed before launch")
        yield session
    finally:
        record = session.get("settings")
        if record:
            launch_state = session.get("launch_state", "uncertain")
            conflict = record.get("conflict") if isinstance(record.get("conflict"), dict) else {}
            primary = {"restored": False, "reason": "termination unestablished"}
            secondary = {**alternate_snapshot, "restored": False,
                         "reason": "termination unestablished"}
            if launch_state in ("terminated", "not_started") and (
                    launch_state == "terminated" or record.get("written")):
                try:
                    primary = restore_settings(record)
                except (OSError, SessionError) as error:
                    primary = {"restored": False, "error": str(error)}
            elif launch_state == "not_started":
                primary = {"restored": True, "reason": "not_started"}
            if launch_state in ("terminated", "not_started"):
                secondary = _settle_alternate(alternate_snapshot,
                                              launch_state == "not_started")
            if launch_state == "not_started":
                if conflict.get("primary"):
                    primary = {**primary, "restored": False, "conflict": True,
                               "reason": "settings_changed_before_launch"}
                if conflict.get("alternate"):
                    secondary = {**secondary, "restored": False, "conflict": True,
                                 "reason": "settings_changed_before_launch"}
            primary.update(path=record["path"], backup=record["backup"])
            restored = bool(primary.get("restored") is True and
                            secondary.get("restored") is True and not conflict)
            (destination / "display-restoration.json").write_text(json.dumps(
                dict(restored=restored, primary=primary, alternate=secondary,
                     cancelled=bool(cancelled()))))
            session["restored"] = restored

