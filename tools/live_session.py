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
from dataclasses import dataclass
import errno
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time

from tools import original_process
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
        return []
    libproc = ctypes.CDLL("/usr/lib/libproc.dylib")
    libproc.proc_listpids.argtypes = [ctypes.c_uint32, ctypes.c_uint32,
                                      ctypes.c_void_p, ctypes.c_int]
    libproc.proc_listpids.restype = ctypes.c_int
    libproc.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    libproc.proc_pidpath.restype = ctypes.c_int
    buffer = (ctypes.c_int * 8192)()
    used = libproc.proc_listpids(1, 0, buffer, ctypes.sizeof(buffer))
    if used <= 0:
        return []
    found = []
    for pid in list(buffer)[: used // ctypes.sizeof(ctypes.c_int)]:
        if pid <= 0:
            continue
        path = ctypes.create_string_buffer(4096)
        if libproc.proc_pidpath(pid, path, len(path)) > 0:
            found.append((pid, path.value.decode(errors="replace")))
    return found


def manual_game_pids(executable: Path | str) -> list[int]:
    wanted = str(Path(executable).expanduser().resolve(strict=False))
    return [pid for pid, path in _process_executables()
            if str(Path(path).resolve(strict=False)) == wanted]


class Lease:
    """One acquired host-wide lease with inherited installation and window descriptors."""

    def __init__(self, executable: Path | str, fd: int, live_fd: int):
        self.executable = Path(executable).expanduser().resolve(strict=False)
        self._fd: int | None = fd
        self._live_fd: int | None = live_fd

    def child_fds(self) -> tuple[int, ...]:
        if self._fd is None or self._live_fd is None:
            raise SessionError("released: lease descriptor is closed")
        return self._fd, self._live_fd

    def check_manual_game(self) -> None:
        pids = manual_game_pids(self.executable)
        if pids:
            raise SessionError(
                "manual: an EU4 process is already running (pid "
                + ", ".join(map(str, pids)) + ")")

    def release(self) -> None:
        descriptors, self._fd, self._live_fd = (self._fd, self._live_fd), None, None
        # Never unlock: the child inherited the same open file descriptions.
        for descriptor in descriptors:
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass

    def __enter__(self) -> "Lease":
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


def acquire(executable: Path | str, *, check_manual: bool = True) -> Lease:
    """Acquire the host-wide installation lease and shared native-window lock."""
    require_live_campaign()
    path = lease_path(executable)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
            raise SessionError("busy: another launcher holds the EU4 lease") from exc
        raise SessionError(f"unavailable: {exc}") from exc
    live_fd = None
    try:
        host_lock = marker_path().with_suffix(".lock")
        host_lock.parent.mkdir(parents=True, exist_ok=True)
        live_fd = os.open(host_lock, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(live_fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise SessionError("live_capture_disabled: an offline window owns the host") from exc
        require_live_campaign()
        lease = Lease(executable, fd, live_fd)
    except BaseException:
        if live_fd is not None:
            os.close(live_fd)
        os.close(fd)
        raise
    try:
        if check_manual:
            lease.check_manual_game()
    except BaseException:
        lease.release()
        raise
    return lease


# ---------------------------------------------------------------------------
# Qualified virtual display
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Display:
    display_id: int
    name: str
    origin_x: float
    origin_y: float
    width: float
    height: float
    pixel_width: int
    pixel_height: int
    hidpi: bool
    main: bool


def _run(command: list, timeout: float = 30) -> subprocess.CompletedProcess:
    try:
        return subprocess.run([str(item) for item in command], capture_output=True,
                              text=True, check=False, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SessionError(f"display_probe_failed: {command[0]}: {exc}") from exc


def _identifiers() -> list[dict]:
    executable = shutil.which("betterdisplaycli")
    if not executable:
        raise SessionError(
            "betterdisplay_missing: betterdisplaycli is not installed; "
            "background EU4 mode needs BetterDisplay")
    ran = _run([executable, "get", "-identifiers"])
    output, error = (ran.stdout or "").strip(), (ran.stderr or "").strip()
    if ran.returncode != 0 or "Failed." in output or "Failed." in error:
        raise SessionError(
            f"betterdisplay_failed: get -identifiers: {(error or output)[-600:]}")
    try:
        value = json.loads(output)
    except json.JSONDecodeError:
        try:
            value = json.loads("[" + output + "]")
        except json.JSONDecodeError as exc:
            raise SessionError(f"betterdisplay_output: unreadable identifiers: {exc}") from exc
    if isinstance(value, dict):
        value = [value]
    if not isinstance(value, list):
        raise SessionError("betterdisplay_output: identifiers are not a list")
    return [item for item in value if isinstance(item, dict)]


def _displays(probe: Path) -> list[dict]:
    ran = _run([probe, "displays"], 15)
    if ran.returncode != 0:
        raise SessionError(
            f"probe_failed: displays exited {ran.returncode}: "
            f"{(ran.stderr or '').strip()[-500:]}")
    try:
        value = json.loads(ran.stdout or "")
    except json.JSONDecodeError as exc:
        raise SessionError(f"probe_output: invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise SessionError("probe_output: probe did not return an object")
    return [item for item in value.get("displays") or [] if isinstance(item, dict)]


def find_display(probe: Path) -> Display | None:
    wanted = DEFAULT_DISPLAY.casefold()
    identifier = next((item for item in _identifiers()
                       if str(item.get("deviceType") or "").casefold() == "virtualscreen"
                       and str(item.get("name") or "").strip().casefold() == wanted), None)
    if identifier is None:
        return None
    try:
        display_id = int(identifier.get("displayID"))
    except (TypeError, ValueError):
        return None
    record = next((item for item in _displays(probe)
                   if int(item.get("display_id") or 0) == display_id), None)
    if record is None:
        return None
    return Display(
        display_id=display_id, name=DEFAULT_DISPLAY,
        origin_x=float(record.get("origin_x") or 0), origin_y=float(record.get("origin_y") or 0),
        width=float(record.get("width") or 0), height=float(record.get("height") or 0),
        pixel_width=int(record.get("pixel_width") or 0),
        pixel_height=int(record.get("pixel_height") or 0),
        hidpi=bool(record.get("hidpi")), main=bool(record.get("main")))


# ---------------------------------------------------------------------------
# Windowed settings preparation and restoration
# ---------------------------------------------------------------------------

def _atomic_write(path: Path, payload: bytes) -> None:
    temporary = path.with_name(path.name + ".harness-tmp")
    with temporary.open("wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)
    try:
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError:
        pass


_CONTROLLED = ("fullScreen", "x", "y")
_FIELD_SCOPE = {"fullScreen": ("graphics",), "x": ("graphics", "size"),
                "y": ("graphics", "size")}


def _graphics_fields(text: str) -> tuple[list[str], dict[str, tuple[int, str]]]:
    """Locate the controlled fields within the graphics and size blocks."""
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
        key, value = match.group(1), match.group(2).strip()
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
        if key in _CONTROLLED:
            if tuple(stack) == _FIELD_SCOPE[key]:
                if key in fields:
                    raise SessionError(f"settings_malformed: duplicate {key}")
                if key == "fullScreen" and value not in ("yes", "no"):
                    raise SessionError("settings_malformed: invalid fullScreen")
                if key in ("x", "y") and re.fullmatch(r"\d+", value) is None:
                    raise SessionError(f"settings_malformed: invalid {key}")
                fields[key] = (index, value)
            elif "graphics" in stack:
                raise SessionError(f"settings_malformed: improperly nested {key}")
    if pending is not None or stack:
        raise SessionError("settings_malformed: unbalanced graphics block")
    missing = [key for key in _CONTROLLED if key not in fields]
    if missing:
        raise SessionError("settings_malformed: missing " + ", ".join(missing))
    return lines, fields


def _graphics_values(text: str) -> dict[str, str]:
    _, fields = _graphics_fields(text)
    return {key: fields[key][1] for key in _CONTROLLED}


def _windowed() -> dict[str, str]:
    return {"fullScreen": "no", "x": str(DEFAULT_WINDOW[0]), "y": str(DEFAULT_WINDOW[1])}


def _set_graphics_fields(text: str, values: dict[str, str]) -> str:
    lines, fields = _graphics_fields(text)
    for key in _CONTROLLED:
        index, _ = fields[key]
        line = lines[index]
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        raw = line[:-len(ending)] if ending else line
        body, marker, comment = raw.partition("#")
        body = re.sub(rf"^(\s*{re.escape(key)}\s*=\s*).*$",
                      lambda match, key=key: match.group(1) + values[key], body)
        lines[index] = body + marker + comment + ending
    return "".join(lines)


def prepare_windowed_settings(user_data: Path | str, *, run_dir: Path | str,
                              state: dict | None = None) -> dict:
    """Snapshot the owned settings, then apply and verify the windowed controls."""
    path = Path(user_data) / "settings.txt"
    if not path.is_file():
        raise SessionError(f"settings_missing: no settings.txt under {user_data}")
    original = path.read_bytes()
    text = original.decode("utf-8", errors="surrogateescape")
    values = _graphics_values(text)
    wanted = _windowed()
    changed = values != wanted
    rewritten = original
    if changed:
        rewritten_text = _set_graphics_fields(text, wanted)
        if _graphics_values(rewritten_text) != wanted:
            raise SessionError("settings_malformed: controlled fields were not applied")
        rewritten = rewritten_text.encode("utf-8", errors="surrogateescape")
    backup = Path(run_dir) / "display" / "settings.txt.original"
    backup.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(backup, original)
    record = {"changed": changed, "path": str(path), "backup": str(backup),
              "original_sha256": sha256_bytes(original),
              "prepared_sha256": sha256_bytes(rewritten)}
    if state is not None:
        state["settings"] = record
        state["settings_owned"] = True
    if changed:
        _atomic_write(path, rewritten)
        try:
            actual = path.read_bytes()
            applied = _graphics_values(actual.decode("utf-8", errors="surrogateescape"))
        except (OSError, SessionError, UnicodeError) as error:
            raise SessionError(f"settings_apply_failed: {error}") from error
        if actual != rewritten or applied != wanted:
            raise SessionError("settings_apply_failed: controlled fields were not applied")
    return record


def restore_settings(record: dict) -> dict:
    """Restore the controlled settings once, verifying the resulting file."""
    path = Path(record["path"])
    backup = Path(record["backup"])
    if not backup.is_file():
        raise SessionError(f"settings_backup_missing: cannot restore {path}")
    original = backup.read_bytes()
    if sha256_bytes(original) != record.get("original_sha256"):
        raise SessionError(f"settings_backup_corrupt: backup digest mismatch for {path}")
    try:
        current = path.read_bytes()
    except FileNotFoundError:
        current = None
    except OSError as exc:
        raise SessionError(f"settings_unreadable: {exc}") from exc
    if current == original:
        return {"restored": True, "reason": "already_original", "path": str(path),
                "sha256": sha256_bytes(original)}
    original_values = _graphics_values(original.decode("utf-8", errors="surrogateescape"))
    if current is None:
        _atomic_write(path, original)
        actual = path.read_bytes()
        return {"restored": actual == original,
                "reason": "restored" if actual == original else "restore_unverified",
                "path": str(path), "sha256": sha256_bytes(actual)}
    try:
        current_values = _graphics_values(current.decode("utf-8", errors="surrogateescape"))
    except (SessionError, UnicodeError):
        current_values = None
    if current_values is None:
        return {"restored": False, "conflict": True, "path": str(path),
                "backup": str(backup), "expected_sha256": record.get("prepared_sha256"),
                "current_sha256": sha256_bytes(current),
                "original_sha256": sha256_bytes(original)}
    if current_values == original_values:
        return {"restored": True, "reason": "controlled_fields_already_original",
                "preserved_unrelated_changes": current != original, "path": str(path),
                "sha256": sha256_bytes(current), "original_sha256": sha256_bytes(original)}
    if current_values == _windowed():
        if sha256_bytes(current) == record.get("prepared_sha256"):
            _atomic_write(path, original)
            actual = path.read_bytes()
            return {"restored": actual == original,
                    "reason": "restored" if actual == original else "restore_unverified",
                    "preserved_unrelated_changes": False, "path": str(path),
                    "sha256": sha256_bytes(actual)}
        expected = _set_graphics_fields(
            current.decode("utf-8", errors="surrogateescape"),
            original_values).encode("utf-8", errors="surrogateescape")
        _atomic_write(path, expected)
        actual = path.read_bytes()
        verified = actual == expected
        return {"restored": verified,
                "reason": "controlled_fields_restored" if verified else "restore_unverified",
                "preserved_unrelated_changes": actual != original, "path": str(path),
                "sha256": sha256_bytes(actual), "original_sha256": sha256_bytes(original)}
    return {"restored": False, "conflict": True, "path": str(path), "backup": str(backup),
            "expected_sha256": record.get("prepared_sha256"),
            "current_sha256": sha256_bytes(current),
            "original_sha256": sha256_bytes(original)}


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
    """Restore one alternate settings snapshot through the process-owner helper."""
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
        return {**snapshot, **original_process._restore_settings(
            Path(snapshot["path"]), original)}
    except OSError as error:
        return {**snapshot, "restored": False,
                "blocked": f"the alternate settings restoration failed: {error}"}


@contextmanager
def bounded(binding: dict, *, root: Path, terminated, cancelled=lambda: False,
            state: dict | None = None):
    """Yield the verified launch request while owning shared settings and restoration."""
    deadline, limit = binding["deadline"], min(120, binding["limit"])
    paths = {key: Path(pair[0]) for key, pair in binding["files"].items()}
    session = state if state is not None else {}
    session.update(deadline=deadline, limit=limit, restored=False, settings_owned=False)
    with acquire(paths["exe"]) as lease:
        try:
            probe_digest = sha256_bytes(paths["window_probe"].read_bytes())
        except OSError as error:
            raise SessionError(f"display probe identity unavailable: {error}") from error
        if probe_digest != binding["files"]["window_probe"][1]:
            raise SessionError("the display probe differs from the operator binding")
        screen = find_display(paths["window_probe"])
        if not screen or screen.main or screen.hidpi or (
                screen.width, screen.height, screen.pixel_width,
                screen.pixel_height) != (*QUALIFIED_DISPLAY, *QUALIFIED_DISPLAY):
            raise SessionError("the qualified background display is unavailable")
        launch_request = original_process.prepare(
            **{key: value for key, value in paths.items() if key != "library"},
            window_pos=f"{int(screen.origin_x + DEFAULT_MARGIN)},"
                       f"{int(screen.origin_y + DEFAULT_MARGIN)}",
            display_name=screen.name, display_id=str(screen.display_id),
            window_size=f"{DEFAULT_WINDOW[0]}x{DEFAULT_WINDOW[1]}",
            margin=str(DEFAULT_MARGIN),
            display_origin=f"{int(screen.origin_x)},{int(screen.origin_y)}",
            display_size=f"{QUALIFIED_DISPLAY[0]}x{QUALIFIED_DISPLAY[1]}")
        if any(launch_request["display"][f"{key}_sha256"] != binding["files"][role][1]
               for key, role in (("placement_library", "placement"),
                                 ("isolation_library", "isolate"),
                                 ("window_probe", "window_probe"))):
            raise SessionError("the display launch identities differ from the operator binding")
        lease.check_manual_game()
        alternate = original_process.DEFAULT_SETTINGS
        if cancelled() or close_to(deadline, limit, 15):
            raise SessionError("the bounded session closed before settings preparation")
        user_data = alternate.parent.with_name("Europa Universalis IV")
        alternate_snapshot = _snapshot_alternate(alternate, root)
        try:
            settings = prepare_windowed_settings(user_data, run_dir=root, state=session)
            launch_request["settings_path"] = settings["path"]
            session.update(lease_fds=lease.child_fds(), launch_request=launch_request)
            if cancelled():
                raise SessionError("the bounded session was cancelled before launch")
            yield session
        finally:
            if session.get("settings_owned"):
                safe = bool(terminated())
                primary = {"restored": False, "reason": "termination unestablished"}
                secondary = {**alternate_snapshot, "restored": False,
                             "reason": "termination unestablished"}
                if safe:
                    try:
                        primary = restore_settings(session["settings"])
                    except (OSError, SessionError) as error:
                        primary = {"restored": False, "error": str(error)}
                    secondary = _restore_alternate(alternate_snapshot)
                restored = bool(primary.get("restored") is True
                                and secondary.get("restored") is True)
                payload = json.dumps(dict(restored=restored, primary=primary,
                                          alternate=secondary,
                                          cancelled=bool(cancelled())))
                (Path(root) / "display-restoration.json").write_text(payload)
                session.update(restored=restored, restoration=payload)
