#!/usr/bin/env python3.14
"""One-time operator-side BetterDisplay-isolated authentic acquisition.

Prepared, not authorized for execution. Reuses the pinned historical display,
lease and process-ownership implementations. It refuses before spawning unless
the request, executable, capture library, pinned checkout, helper binaries and
existing qualified virtual display all match their approved identities. It is a
one-time D2 experimental artifact, not maintained repository or census code.

ponytail: polling at 250 ms cannot prove the absence of arbitrarily brief focus
changes; the receipt reports the observed scope instead. A permanent launcher
would need continuous AppKit-level enforcement.
"""

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

PINNED = Path("/private/tmp/eu4-pinned")
REPO = Path("/Users/fabian/Projects/MiniProjects/eu4-mac-perf/eu4-authentic-acquisition")
sys.path.insert(0, str(PINNED))
sys.path.insert(0, str(REPO))

from automation import gfx_display, launch_lease
from automation.gfx_session import ProcessIdentity
from tools import capture, compare, replay
from tools.evidence import PROTECTED_TREES, root as evidence_root

EXECUTABLE = Path("/Applications/EuropaUniversalisIV/eu4.app/Contents/MacOS/eu4")
USER_DATA = Path.home() / "Documents/Paradox Interactive/Europa Universalis IV"
VIRTUAL_NAME = "EU4 Test"
MODE = (1920, 1200)
WINDOW_SIZE = (1728, 1117)
MARGIN = 27
TOTAL_SECONDS = 90.0
ACQUISITION_SECONDS = 70.0
SAMPLE_SECONDS = 0.25
PROBE_TIMEOUT = 5.0

APPROVED_REQUEST = "37e45b7dcf3b63151157b887b65892ef5f091e7d2653b4505fc1ee753b068138"
APPROVED_EXECUTABLE = "b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d"
APPROVED_CAPTURE = "a92ed17830ba0ce8d8c5f64a0f50754261b0810e6ab1bfe6be9e5de9ebf3e89a"
APPROVED_PLACEMENT = "e039b4a822b0f595e6bc6302d91820dcb8d1b579914389e37ab0638681104f15"
APPROVED_ISOLATION = "6431077b485ef5f010223fce2ee9701437892f187a65092045c2378607911d61"
PINNED_REVISION = "23e8b99c79231fe5b9de7844d152edcbfd51bc9a"
PROBE = PINNED / "benchmark/.build/eu4_display_probe"
APPROVED_CAPTURE_DIR = Path(
    "/Users/fabian/eu4-science/acquisitions/offscreen-betterdisplay-integrated-20261203T214122Z")
APPROVED_PROBE = "c5d1562540d5c805488731d9c92831d484bd7e244e3cf065b32cf176a0f75c95"
DEPENDENCIES = {
    "automation/gfx_display.py": "27e36b54ffbbb3d95d57c89d5ff8fafcafaa42099fe0f45fb7f1bf193254f135",
    "automation/launch_lease.py": "89bb7347be70c87b04f6f6deec72bd6971db8d27da92934da197613d74c5966f",
    "automation/gfx_session.py": "5e48cecafa9cee8ea0d0c4f1a4b7c240ca89450865fd722e1ab0a0f4e6d6fbc7",
    "automation/campaign_guard.py": "afbf7c0f636c591c7d18f6356ea55d15c7d45d5bb03d96de4a04e57bca3d0f0c",
    "benchmark/eu4_display_placement.c": "8013296787a0d616c146bf4cc216cf3481abef02399366d0d5ec1be2aff61a82",
    "benchmark/eu4_display_isolate.m": "26d4aa510e6994ff156d91ddb74cc40f95a074cab090010707d0df905a871f34",
    "benchmark/eu4_display_probe.m": "7fa1f9c5c4d64ce101b2c023099c7079bdef6ae4642f2b4347211f84b93e7042",
    "renderer/integration/eu4_metal_boot_patch.c": "50721a7151fc39eba49ba818a320d3c303f170faedf06fb1f512d8f8ec85fa97",
}


class Refusal(RuntimeError):
    """The one-time experiment is not admissible."""


def digest(path: Path) -> str:
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


DISPLAY_FIELDS = ("display_id", "main", "origin_x", "origin_y", "width",
                  "height", "pixel_width", "pixel_height", "hidpi")


def signature(record: dict) -> dict:
    return {key: record.get(key) for key in DISPLAY_FIELDS}


def probe_snapshot(pid: int | None = None, deadline: float | None = None) -> dict:
    """One bounded call to the verified historical probe; never rebuilds it."""
    remaining = PROBE_TIMEOUT if deadline is None else deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("observation deadline expired")
    argv = [str(PROBE), "snapshot"]
    if pid is not None:
        argv += ["--pid", str(pid)]
    completed = subprocess.run(argv, capture_output=True, text=True,
                               timeout=min(PROBE_TIMEOUT, remaining))
    if completed.returncode != 0:
        raise Refusal(f"probe failed: {(completed.stderr or '').strip()[-300:]}")
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise Refusal(f"probe output is malformed: {error}") from error
    if not isinstance(payload, dict):
        raise Refusal("probe output is not an object")
    return payload


def main_display_record(payload: dict) -> dict | None:
    main_id = payload.get("main_display_id")
    for record in payload.get("displays") or []:
        if int(record.get("display_id") or 0) == int(main_id or 0):
            return record
    return None


def sample_problems(payload: dict, context: dict) -> list[str]:
    """Operational failures visible in one probe snapshot."""
    problems = []
    frontmost = payload.get("frontmost_pid")
    if context["pid"]:
        if frontmost is None or int(frontmost or 0) == 0:
            problems.append("foreground_unavailable")
        elif int(frontmost) == context["pid"]:
            problems.append("unexpected_activation")
    displays = {int(item.get("display_id") or 0): item
                for item in payload.get("displays") or []}
    virtual = displays.get(context["virtual_id"])
    if (virtual is None or not virtual.get("active")
            or not virtual.get("online") or virtual.get("asleep")):
        problems.append("display_disconnected")
    elif virtual.get("main"):
        problems.append("virtual_display_primary")
    elif signature(virtual) != context["virtual"]:
        problems.append("virtual_display_changed")
    physical = displays.get(context["physical_id"])
    if (physical is None or not physical.get("active")
            or not physical.get("online") or physical.get("asleep")):
        problems.append("physical_display_unavailable")
    elif signature(physical) != context["physical"]:
        problems.append("physical_display_changed")
    return problems


def window_observation(payload: dict, pid: int, display, window_size) -> tuple:
    """Return the first valid on-screen owned window and any placement failures."""
    observed = None
    problems = []
    for window in payload.get("windows") or []:
        if int(window.get("owner_pid") or 0) != pid:
            continue
        width = float(window.get("width") or 0)
        height = float(window.get("height") or 0)
        if width < 100 or height < 100:
            continue
        if window.get("onscreen") is not True:
            problems.append("window_not_onscreen")
            continue
        rect = (float(window.get("x") or 0), float(window.get("y") or 0),
                width, height)
        if not display.contains(rect):
            problems.append("window_outside_display")
        elif abs(width - window_size[0]) > 64 or not (
                window_size[1] <= height <= window_size[1] + 120):
            problems.append("window_dimension_changed")
        elif observed is None:
            observed = rect
    return observed, problems


def observe_process(payload: dict, process, context: dict, phase: str) -> list[str]:
    """One classification path for acquisition and termination sampling."""
    problems = sample_problems(payload, context)
    placement, window_problems = window_observation(
        payload, process.pid, context["display"], context["window_size"])
    if placement is not None:
        context["seen_window"] = True
        context["placement"] = placement
    if phase == "acquisition":
        problems += window_problems
        if placement is None and context["seen_window"]:
            problems.append("window_absent")
    else:
        problems += [item for item in window_problems
                     if item in ("window_outside_display",
                                 "window_dimension_changed")]
    return problems


def parse_jsonl(path: Path) -> list[dict]:
    records = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise Refusal(f"malformed trace {path.name}: {error}") from error
        if not isinstance(record, dict):
            raise Refusal(f"malformed trace {path.name}")
        records.append(record)
    if not records:
        raise Refusal(f"empty trace {path.name}")
    return records


def trace_verdict(run_dir: Path, display, window_size: tuple) -> dict:
    """Parse the two expected native traces and require positive evidence."""
    problems = []
    directory = run_dir / "display"
    expected_origin = gfx_display.window_origin(display, window_size,
                                                margin=MARGIN)
    detail = {"expected_origin": list(expected_origin),
              "window_size": list(window_size)}
    try:
        window_records = parse_jsonl(directory / "window-trace.jsonl")
        placed = [record for record in window_records
                  if record.get("placed") is True]
        valid = [record for record in placed
                 if (record.get("x"), record.get("y"), record.get("w"),
                     record.get("h")) == (*expected_origin, *window_size)]
        detail["window_records"] = len(window_records)
        detail["placed_records"] = len(placed)
        detail["placed_valid"] = bool(valid)
        detail["window_trace_sha256"] = digest(directory / "window-trace.jsonl")
        if not valid:
            problems.append("window_placement_not_established")
    except (OSError, Refusal) as error:
        problems.append("window_trace_invalid")
        detail["window_trace_error"] = str(error)
    try:
        appkit_records = parse_jsonl(directory / "appkit-trace.jsonl")
        events = [record.get("event") for record in appkit_records]
        detail["appkit_events"] = len(events)
        detail["installed"] = "installed" in events
        detail["yield_focus"] = "yieldFocus" in events
        detail["appkit_trace_sha256"] = digest(directory / "appkit-trace.jsonl")
        if "installed" not in events:
            problems.append("focus_guard_not_installed")
        if "yieldFocus" in events:
            problems.append("focus_recovery_attempted")
    except (OSError, Refusal) as error:
        problems.append("appkit_trace_invalid")
        detail["appkit_trace_error"] = str(error)
    return {"ok": not problems, "problems": problems, "detail": detail}


def settings_verdict(result: dict, path: Path, original: bytes | None) -> dict:
    """Classify the historical restore record without hiding user changes."""
    if result.get("restored") is True:
        return {"ok": True, "reason": result.get("reason") or "restored",
                "preserved_unrelated_changes":
                    bool(result.get("preserved_unrelated_changes"))}
    if result.get("reason") == "unchanged":
        try:
            current = path.read_bytes()
        except OSError as error:
            return {"ok": False, "reason": "settings_unreadable", "error": str(error)}
        if original is not None and current == original:
            return {"ok": True, "reason": "unchanged_verified"}
        return {"ok": False, "reason": "unchanged_but_modified"}
    if result.get("conflict"):
        return {"ok": False, "reason": "settings_conflict"}
    return {"ok": False, "reason": result.get("reason") or "not_restored"}


def signal_child(process, identity, number: int) -> None:
    """Signal only a child whose identity was verified, or the owned child."""
    if identity is not None and identity.matches():
        if identity.pgid == identity.pid:
            os.killpg(identity.pgid, number)
        else:
            os.kill(identity.pid, number)
    else:
        process.send_signal(number)


def stop_owned(process, identity, context, ops, absolute_deadline):
    """Terminate the owned child while sampling; return (stopped, problems, record)."""
    problems = []
    if process is None:
        return False, problems, {"outcome": "no_process"}
    if process.poll() is not None:
        return True, problems, {"outcome": "already_exited",
                                "returncode": process.returncode}
    record = {"signals": []}
    term_deadline = min(absolute_deadline, ops["clock"]() + 3.0)
    try:
        ops["signal"](process, identity, signal.SIGTERM)
        record["signals"].append("SIGTERM")
    except Exception as error:  # noqa: BLE001 - exact owned child remains
        record["signal_error"] = f"{type(error).__name__}: {error}"
    while process.poll() is None and ops["clock"]() < term_deadline:
        try:
            payload = ops["snapshot"](
                process.pid,
                min(term_deadline, ops["clock"]() + PROBE_TIMEOUT))
            problems += observe_process(payload, process, context, "termination")
        except Exception as error:  # noqa: BLE001 - probe failure is operational
            if process.poll() is None:
                problems.append(f"probe_failed:{type(error).__name__}")
        ops["sleep"](max(0.0, min(0.2, term_deadline - ops["clock"]())))
    if process.poll() is None:
        try:
            ops["signal"](process, identity, signal.SIGKILL)
            record["signals"].append("SIGKILL")
        except Exception as error:  # noqa: BLE001
            record["signal_error"] = f"{type(error).__name__}: {error}"
    while process.poll() is None and ops["clock"]() < absolute_deadline:
        try:
            payload = ops["snapshot"](
                process.pid,
                min(absolute_deadline, ops["clock"]() + PROBE_TIMEOUT))
            problems += observe_process(payload, process, context, "termination")
        except Exception as error:  # noqa: BLE001
            if process.poll() is None:
                problems.append(f"probe_failed:{type(error).__name__}")
        ops["sleep"](max(0.0, min(0.1, absolute_deadline - ops["clock"]())))
    stopped = process.poll() is not None
    record.update(outcome="exited" if stopped else "unreaped",
                  returncode=process.returncode)
    if not stopped:
        problems.append("process_unreaped")
    return stopped, problems, record


def verify_capture(capture_dir: Path, run_dir: Path) -> dict:
    """Run existing acquisition admission and exact development replay."""
    os.environ["EU4_GL_HOST"] = str(REPO / ".build/x86_64/eu4-gl-host")
    summary = capture.verify(capture_dir, current=True)
    result = {"admission": summary, "admitted": False, "exact": False}
    result["admitted"] = (summary.get("ok") is True
                          and summary.get("status") == "complete"
                          and summary.get("evidence_tier") == "original-eu4")
    if not result["admitted"]:
        return result
    output = run_dir / "replay"
    report = replay.replay("gl", capture_dir, output, timeout=60)
    result["replay"] = {key: report.get(key)
                        for key in ("ok", "execution", "exit_code", "reason")}
    if not report.get("ok"):
        return result
    workload = json.loads((capture_dir / "workload.json").read_text())
    width = workload["target"]["width"]
    height = workload["target"]["height"]
    comparison = compare.compare_files(
        capture_dir / "observed-0-post.bgra", output / "result.bgra",
        width=width, height=height,
        reference_layout="BGRA8", reference_origin="lower_left",
        actual_layout="BGRA8", actual_origin="lower_left")
    result["comparison"] = comparison
    result["exact"] = comparison["exact"]
    return result


def admit_destinations(capture_dir: Path, run_dir: Path) -> None:
    if capture_dir != APPROVED_CAPTURE_DIR:
        raise Refusal("capture directory is not the prepared destination")
    blobs = capture_dir / "blobs"
    if not blobs.is_dir() or any(blobs.iterdir()):
        raise Refusal("capture blob directory is not a fresh native directory")
    evidence = evidence_root()
    if run_dir == evidence:
        raise Refusal("run directory must not be the evidence root")
    for tree in PROTECTED_TREES:
        protected = (evidence / tree).resolve()
        if run_dir == protected or protected in run_dir.parents:
            raise Refusal("run directory is inside protected evidence")
    if (run_dir == capture_dir or capture_dir in run_dir.parents
            or run_dir in capture_dir.parents):
        raise Refusal("run directory overlaps the capture directory")


def admit_request(capture_dir: Path) -> dict:
    data = (capture_dir / "request.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != APPROVED_REQUEST:
        raise Refusal("request identity does not match the approved request")
    request = json.loads(data)
    if request["executable"]["path"] != str(EXECUTABLE):
        raise Refusal("request executable path is not the pinned installation")
    if request["executable"]["sha256"] != APPROVED_EXECUTABLE:
        raise Refusal("request executable digest is not the approved original")
    if digest(EXECUTABLE) != APPROVED_EXECUTABLE:
        raise Refusal("installed executable is not the approved original")
    if digest(Path(request["library"]["path"])) != APPROVED_CAPTURE:
        raise Refusal("capture library digest is not the approved binary")
    unexpected = sorted(path.name for path in capture_dir.iterdir()
                        if path.name not in ("request.json", "blobs"))
    if unexpected:
        raise Refusal(f"capture directory already contains {unexpected}")
    return request


def admit_dependencies() -> None:
    head = subprocess.check_output(["git", "-C", str(PINNED), "rev-parse", "HEAD"],
                                   text=True).strip()
    if head != PINNED_REVISION:
        raise Refusal(f"pinned checkout is {head}, not {PINNED_REVISION}")
    for relative, expected in DEPENDENCIES.items():
        if digest(PINNED / relative) != expected:
            raise Refusal(f"dependency {relative} does not match its approved digest")
    helpers = {
        "placement": PINNED / "benchmark/.build/libeu4_display_placement.dylib",
        "isolation": PINNED / "benchmark/.build/libeu4_display_isolate.dylib",
    }
    for name, expected in (("placement", APPROVED_PLACEMENT),
                           ("isolation", APPROVED_ISOLATION)):
        if digest(helpers[name]) != expected:
            raise Refusal(f"display {name} helper does not match its approved digest")
    if digest(PROBE) != APPROVED_PROBE:
        raise Refusal("display probe does not match its approved digest")


def admit_display():
    try:
        display = gfx_display.find_display(VIRTUAL_NAME)
        payload = gfx_display.snapshot()
    except Exception as error:  # noqa: BLE001 - display service is a precondition
        raise Refusal(f"display service unavailable: {error}") from error
    if display is None:
        raise Refusal("the qualified EU4 Test virtual display is not connected")
    if ((float(display.width), float(display.height)) != (float(MODE[0]), float(MODE[1]))
            or (int(display.pixel_width), int(display.pixel_height)) != MODE):
        raise Refusal(f"EU4 Test geometry is {display.width}x{display.height} "
                      f"pixels {display.pixel_width}x{display.pixel_height}")
    if display.hidpi or display.main:
        raise Refusal("EU4 Test must be non-HiDPI and not primary")
    record = next((item for item in payload.get("displays") or []
                   if int(item.get("display_id") or 0) == display.display_id), None)
    if (record is None or not record.get("active") or not record.get("online")
            or record.get("asleep")):
        raise Refusal("EU4 Test is not an active connected display")
    origin = gfx_display.window_origin(display, WINDOW_SIZE, margin=MARGIN)
    if not display.contains((*origin, *WINDOW_SIZE)):
        raise Refusal("the game window does not fit EU4 Test")
    physical = main_display_record(payload)
    if physical is None or not physical.get("main"):
        raise Refusal("the physical primary display is unavailable")
    if int(physical.get("display_id") or 0) == display.display_id:
        raise Refusal("the virtual display must not be primary")
    return display, physical


def compose_environment(session, request: dict, capture_dir: Path) -> dict:
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("EU4_") and key != "DYLD_INSERT_LIBRARIES"}
    environment.update(session.env)
    environment["EU4_GL_CAPTURE_REQUEST"] = str(
        (Path(capture_dir) / "request.json").resolve())
    environment["DYLD_INSERT_LIBRARIES"] = ":".join([
        str(session.placement_library), str(session.isolation_library),
        request["library"]["path"]])
    return environment


def default_ops() -> dict:
    def spawn(executable, environment, run_dir, lease):
        with (run_dir / "game.stdout").open("wb") as out, \
                (run_dir / "game.stderr").open("wb") as err:
            return subprocess.Popen(
                [str(executable)], cwd=str(executable.parent), env=environment,
                stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                start_new_session=True, pass_fds=lease.child_fds())

    return {
        "request": admit_request,
        "dependencies": admit_dependencies,
        "display": admit_display,
        "lease": lambda executable, run_dir: launch_lease.acquire(
            executable, output=run_dir, wait=0.0),
        "session": lambda display: gfx_display.BackgroundSession(
            display, window_size=WINDOW_SIZE, focus_guard=True),
        "snapshot": probe_snapshot,
        "spawn": spawn,
        "identity": lambda pid: ProcessIdentity.capture(pid, role="reference"),
        "signal": signal_child,
        "sleep": time.sleep,
        "clock": time.monotonic,
        "verify": verify_capture,
        "write_receipt": lambda run_dir, receipt: (
            run_dir / "launch-receipt.json").write_text(
                json.dumps(receipt, indent=2, sort_keys=True) + "\n"),
    }


def run(capture_dir: Path, run_dir: Path, ops: dict) -> dict:
    capture_dir = Path(capture_dir).resolve()
    run_dir = Path(run_dir).resolve()
    admit_destinations(capture_dir, run_dir)
    run_dir.mkdir(parents=True, exist_ok=False)
    receipt = {"schema": "eu4-betterdisplay-launch/v1",
               "capture": str(capture_dir), "run": str(run_dir),
               "total_seconds": TOTAL_SECONDS,
               "acquisition_seconds": ACQUISITION_SECONDS,
               "problems": [], "success": False}
    process = identity = lease = session = None
    display = physical = None
    placement = None
    observation = False
    samples = 0
    stopped = False
    context = {}
    original_settings = None
    interrupted = {"requested": False}
    previous_handlers = {}

    def interrupt(_signum, _frame):
        interrupted["requested"] = True

    def checkpoint() -> None:
        if interrupted["requested"]:
            raise Refusal("interrupted")

    for number in (signal.SIGINT, signal.SIGTERM):
        previous_handlers[number] = signal.signal(number, interrupt)
    try:
        request = ops["request"](capture_dir)
        checkpoint()
        ops["dependencies"]()
        display, physical = ops["display"]()
        context = {"pid": 0, "virtual_id": display.display_id,
                   "virtual": signature(display.as_dict()),
                   "physical_id": int(physical.get("display_id") or 0),
                   "physical": signature(physical),
                   "display": display, "window_size": WINDOW_SIZE,
                   "seen_window": False, "placement": None}
        receipt["display"] = display.as_dict()
        lease = ops["lease"](EXECUTABLE, run_dir)
        receipt["lease"] = {"path": str(lease.path), "identity": lease.identity}
        settings_path = USER_DATA / "settings.txt"
        original_settings = settings_path.read_bytes() if settings_path.is_file() else None
        session = ops["session"](display)
        if (digest(session.placement_library) != APPROVED_PLACEMENT
                or digest(session.isolation_library) != APPROVED_ISOLATION):
            raise Refusal("constructed session resolved unapproved helper binaries")
        if digest(PROBE) != APPROVED_PROBE:
            raise Refusal("display probe changed during session construction")
        display_dir = run_dir / "display"
        display_dir.mkdir(parents=True, exist_ok=True)
        session.env["EU4_DISPLAY_WINDOW_TRACE"] = str(
            display_dir / "window-trace.jsonl")
        session.env["EU4_DISPLAY_TRACE"] = str(
            display_dir / "appkit-trace.jsonl")
        session.prepare_settings(USER_DATA, run_dir)
        receipt["display_session"] = session.as_dict()
        pre_spawn = ops["snapshot"](deadline=ops["clock"]() + PROBE_TIMEOUT)
        pre_spawn_problems = sample_problems(pre_spawn, context)
        if pre_spawn_problems:
            raise Refusal("display changed before spawn: " +
                          ", ".join(pre_spawn_problems))
        checkpoint()
        environment = compose_environment(session, request, capture_dir)
        receipt["environment"] = {key: value for key, value in environment.items()
                                  if key.startswith(("EU4_", "SDL_VIDEO_"))
                                  or key == "DYLD_INSERT_LIBRARIES"}
        receipt["libraries"] = {
            "placement": {"path": str(session.placement_library),
                          "sha256": digest(session.placement_library)},
            "isolation": {"path": str(session.isolation_library),
                          "sha256": digest(session.isolation_library)},
            "capture": {"path": request["library"]["path"],
                        "sha256": APPROVED_CAPTURE}}
        process = ops["spawn"](EXECUTABLE, environment, run_dir, lease)
        launched = ops["clock"]()
        receipt["launched"] = launched
        context["pid"] = process.pid
        receipt["samples"] = 0
        receipt["process"] = {"pid": process.pid}
        try:
            identity = ops["identity"](process.pid)
            receipt["process"]["identity"] = identity.as_dict()
        except Exception as error:  # noqa: BLE001 - owned child still known
            receipt["problems"].append("identity_capture_failed")
            receipt["process"]["identity_error"] = f"{type(error).__name__}: {error}"
            raise Refusal("identity capture failed")

        while True:
            checkpoint()
            now = ops["clock"]()
            if now >= launched + ACQUISITION_SECONDS:
                receipt["problems"].append("acquisition_deadline")
                break
            try:
                payload = ops["snapshot"](process.pid,
                                          launched + ACQUISITION_SECONDS)
            except Exception as error:  # noqa: BLE001 - monitoring failure
                receipt["problems"].append(
                    f"probe_failed:{type(error).__name__}: {error}")
                break
            samples += 1
            problems = observe_process(payload, process, context, "acquisition")
            placement = context["placement"]
            receipt["problems"].extend(problems)
            if problems:
                break
            if (capture_dir / "observation.json").is_file():
                observation = True
                break
            if process.poll() is not None:
                break
            ops["sleep"](max(0.0, min(SAMPLE_SECONDS,
                                      launched + ACQUISITION_SECONDS
                                      - ops["clock"]())))
        if not observation and (capture_dir / "observation.json").is_file():
            observation = True
        receipt["samples"] = samples
        receipt["observation_present"] = observation
        receipt["placement"] = list(placement) if placement else None
        if observation and placement is None:
            receipt["problems"].append("placement_not_observed")
    except BaseException as error:
        receipt["problems"].append(f"{type(error).__name__}: {error}")
    finally:
        for number in previous_handlers:
            signal.signal(number, lambda *_args: None)
        start = receipt.get("launched")
        absolute_deadline = (start if start is not None else ops["clock"]()) + TOTAL_SECONDS
        try:
            stopped, stop_problems, death = stop_owned(
                process, identity, context, ops, absolute_deadline)
        except Exception as error:  # noqa: BLE001 - cleanup must continue
            stopped, stop_problems = False, [f"termination_failed:{type(error).__name__}"]
            death = {"outcome": "exception", "error": str(error)}
        receipt["problems"].extend(stop_problems)
        receipt["termination"] = death
        receipt["terminated"] = stopped
        if stopped:
            reaped_at = ops["clock"]()
            receipt["reaped_at"] = reaped_at
            if start is not None:
                receipt["game_lifetime_seconds"] = reaped_at - start
                receipt["deadline_violation"] = (
                    reaped_at - start > TOTAL_SECONDS)
            else:
                receipt["game_lifetime_seconds"] = None
                receipt["deadline_violation"] = False
        else:
            receipt["reaped_at"] = None
            receipt["game_lifetime_seconds"] = None
            receipt["deadline_violation"] = process is not None
        if session is not None and (process is None or stopped):
            try:
                restore = session.restore()
                receipt["settings_restore"] = restore
                verdict = settings_verdict(restore, USER_DATA / "settings.txt",
                                           original_settings)
                receipt["settings_verdict"] = verdict
                if not verdict["ok"]:
                    receipt["problems"].append("settings_restore_failed")
            except Exception as error:  # noqa: BLE001 - independent cleanup step
                receipt["problems"].append(
                    f"settings_restore_failed:{type(error).__name__}: {error}")
        elif session is not None:
            receipt["settings_restore_skipped"] = True
            receipt["problems"].append("settings_not_restored_process_alive")
        if display is not None and stopped:
            try:
                final_payload = ops["snapshot"](
                    deadline=ops["clock"]() + PROBE_TIMEOUT)
                final_problems = sample_problems(final_payload, context)
                receipt["post_cleanup_problems"] = final_problems
                receipt["problems"].extend(final_problems)
            except Exception as error:  # noqa: BLE001 - final observation required
                receipt["problems"].append(
                    f"post_cleanup_probe_failed:{type(error).__name__}: {error}")
        if lease is not None:
            try:
                lease.release()
                receipt["lease_release_error"] = (
                    str(lease.release_error) if lease.release_error else None)
                if lease.release_error:
                    receipt["problems"].append("lease_release_failed")
            except Exception as error:  # noqa: BLE001
                receipt["problems"].append(
                    f"lease_release_failed:{type(error).__name__}: {error}")
        if display is not None:
            try:
                traces = trace_verdict(run_dir, display, WINDOW_SIZE)
                receipt["traces"] = traces
                receipt["problems"].extend(traces["problems"])
            except Exception as error:  # noqa: BLE001
                receipt["problems"].append(
                    f"trace_validation_failed:{type(error).__name__}: {error}")
        if stopped and receipt.get("observation_present"):
            try:
                verification = ops["verify"](capture_dir, run_dir)
                receipt["capture_verification"] = verification
                receipt["capture_admitted"] = verification.get("admitted") is True
                receipt["scientific_exact"] = verification.get("exact") is True
                if not receipt["capture_admitted"]:
                    receipt["problems"].append("capture_not_admitted")
                if not receipt["scientific_exact"]:
                    receipt["problems"].append("development_replay_not_exact")
            except Exception as error:  # noqa: BLE001
                receipt["problems"].append(
                    f"capture_verification_failed:{type(error).__name__}: {error}")
        else:
            receipt["capture_admitted"] = False
            receipt["scientific_exact"] = False
        if receipt["deadline_violation"]:
            receipt["problems"].append("deadline_violation")
        scientific = [item for item in receipt["problems"]
                      if item.startswith(("capture_not_admitted",
                                          "development_replay_not_exact",
                                          "capture_verification_failed"))]
        operational_problems = [item for item in receipt["problems"]
                                if item not in scientific]
        receipt["operational_problems"] = operational_problems
        receipt["scientific_problems"] = scientific
        operational = (not operational_problems and stopped
                       and receipt.get("placement") is not None
                       and receipt.get("traces", {}).get("ok") is True)
        receipt["operational_success"] = operational
        receipt["scientific_success"] = bool(
            receipt.get("capture_admitted") and receipt.get("scientific_exact"))
        receipt["success"] = bool(operational and receipt["scientific_success"])
        try:
            ops["write_receipt"](run_dir, receipt)
            receipt["receipt_written"] = True
        except OSError as error:
            receipt["receipt_written"] = False
            receipt["success"] = False
            print(f"receipt write failed: {error}", file=sys.stderr)
        for number, handler in previous_handlers.items():
            signal.signal(number, handler)
    return receipt


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[3] != "--authorized-launch":
        raise SystemExit(
            "usage: acquire_isolated.py <capture-dir> <fresh-run-dir> "
            "--authorized-launch (single attempt, 90 s total, 70 s acquisition)")
    receipt = run(Path(sys.argv[1]), Path(sys.argv[2]), default_ops())
    return 0 if receipt["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
