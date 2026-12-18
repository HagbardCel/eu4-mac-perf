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
    """Whether one restoration document records successful settings restore."""
    return (isinstance(document, dict) and document.get("restored") is True
            and isinstance(document.get("primary"), dict)
            and document["primary"].get("restored") is True)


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


def session_settled(session: dict | None) -> bool:
    """Whether the owned process and settings facts establish live settlement."""
    if not isinstance(session, dict):
        return False
    state = session.get("launch_state")
    owned = (session.get("settings_owned") is True
             and isinstance(session.get("settings"), dict))
    restored = session.get("restored") is True
    if state == "terminated":
        return owned and restored
    if state == "not_started":
        return not owned or restored
    return False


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
    "borderless": ("borderless", ("graphics",), "no"),
    "x": ("x", ("graphics", "size"), str(DEFAULT_WINDOW[0])),
    "y": ("y", ("graphics", "size"), str(DEFAULT_WINDOW[1])),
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
            if content.replace("}", "").strip():
                raise SessionError("settings_malformed: trailing closing-brace content")
            count = content.count("}")
            if count > len(stack):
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
                boolean = name in ("fullScreen", "borderless")
                if (name in fields or not value or "{" in value or "}" in value
                        or (value not in ("yes", "no") if boolean
                            else re.fullmatch(r"\d+", value) is None)):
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

    def state(restored: bool, **extra) -> dict:
        return {"path": str(path), "backup": str(backup), "restored": restored,
                "original_sha256": sha256_bytes(original), **extra}

    def conflict() -> dict:
        return {"restored": False, "conflict": True, "path": str(path),
                "backup": str(backup), "expected_sha256": record.get("prepared_sha256"),
                "current_sha256": None if current is None else sha256_bytes(current),
                "original_sha256": sha256_bytes(original)}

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
        if cancelled():
            raise SessionError("the bounded session was cancelled before launch")
        try:
            conflict = {"primary": "primary settings changed before launch"} \
                if Path(record["path"]).read_bytes() != record.get("prepared") else {}
        except OSError as error:
            conflict = {"primary": f"settings_unreadable: {error}"}
        if conflict:
            record["conflict"] = {**(record.get("conflict") or {}), **conflict}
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
            restored = bool(primary.get("restored") is True and not conflict)
            (destination / "display-restoration.json").write_text(json.dumps(
                dict(restored=restored, primary=primary, cancelled=bool(cancelled()))))
            session["restored"] = restored

