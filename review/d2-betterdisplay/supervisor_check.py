#!/usr/bin/env python3.14
"""Offline mocked exercise of the one-time BetterDisplay supervisor.

No EU4 process, display change or protected evidence is touched.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SUPERVISOR = Path("/Users/fabian/eu4-science/research/betterdisplay-procedure-20261203T190424Z/acquire_isolated.py")
spec = importlib.util.spec_from_file_location("supervisor", SUPERVISOR)
sup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sup)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Clock:
    def __init__(self):
        self.now = 1000.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(float(seconds), 5.0)


class Process:
    pid = 4242

    def __init__(self, ignore_signals=False):
        self.returncode = None
        self.ignore_signals = ignore_signals
        self.signals = []

    def poll(self):
        return self.returncode

    def send_signal(self, number):
        self.signals.append(number)
        if not self.ignore_signals:
            self.returncode = -int(number)


class Identity:
    pid = 4242
    pgid = 4242

    def matches(self):
        return True

    def as_dict(self):
        return {"pid": self.pid, "pgid": self.pgid}


class Display:
    display_id = 8
    origin_x = 1728.0
    origin_y = 0.0
    width = 1920.0
    height = 1200.0
    pixel_width = 1920
    pixel_height = 1200
    hidpi = False
    main = False

    def as_dict(self):
        return {"display_id": self.display_id, "name": "EU4 Test",
                "origin_x": self.origin_x, "origin_y": self.origin_y,
                "width": self.width, "height": self.height,
                "pixel_width": self.pixel_width,
                "pixel_height": self.pixel_height,
                "hidpi": False, "main": False}

    def contains(self, rect):
        x, y, w, h = rect
        return x >= self.origin_x and y >= self.origin_y \
            and x + w <= self.origin_x + self.width \
            and y + h <= self.origin_y + self.height


PHYSICAL = {"display_id": 1, "main": True, "active": True, "online": True,
            "asleep": False, "origin_x": 0.0, "origin_y": 0.0,
            "width": 1728.0, "height": 1117.0, "pixel_width": 3456,
            "pixel_height": 2234, "hidpi": True}
VIRTUAL = {"display_id": 8, "main": False, "active": True, "online": True,
           "asleep": False, "origin_x": 1728.0, "origin_y": 0.0,
           "width": 1920.0, "height": 1200.0, "pixel_width": 1920,
           "pixel_height": 1200, "hidpi": False}


def payload(frontmost=9, window=True, onscreen=True, origin_y=0.0):
    windows = []
    if window:
        windows.append({"owner_pid": 4242, "onscreen": onscreen,
                        "x": 1755, "y": 27, "width": 1728, "height": 1117})
    virtual = dict(VIRTUAL); virtual["origin_y"] = origin_y
    return {"main_display_id": 1, "displays": [dict(PHYSICAL), virtual],
            "frontmost_pid": frontmost, "windows": windows}


class Lease:
    def __init__(self):
        self.path = Path("/tmp/fake-lease")
        self.identity = {}
        self.release_error = None
        self.released = False

    def child_fds(self):
        return (1, 2)

    def release(self):
        self.released = True


class Session:
    def __init__(self, restore_result, placement, isolation):
        self.placement_library = placement
        self.isolation_library = isolation
        self.env = {"EU4_DISPLAY_MODE": "background", "EU4_DISPLAY_NAME": "EU4 Test",
                    "EU4_DISPLAY_ID": "8", "EU4_DISPLAY_WINDOW_SIZE": "1728x1117",
                    "EU4_DISPLAY_MARGIN": "27", "SDL_VIDEO_WINDOW_POS": "1755,27",
                    "EU4_DISPLAY_WINDOW_TRACE": "/tmp/window-trace.jsonl",
                    "EU4_DISPLAY_TRACE": "/tmp/appkit-trace.jsonl"}
        self.restore_result = restore_result
        self.restored = False
        self.prepared = False

    def prepare_settings(self, _user_data, _run_dir):
        self.prepared = True

    def as_dict(self):
        return {"display": Display().as_dict()}

    def restore(self):
        self.restored = True
        if isinstance(self.restore_result, Exception):
            raise self.restore_result
        return self.restore_result


def write_traces(run_dir, mode="normal"):
    directory = run_dir / "display"
    directory.mkdir(parents=True, exist_ok=True)
    if mode == "missing":
        return
    if mode == "invalid":
        (directory / "window-trace.jsonl").write_text("")
        (directory / "appkit-trace.jsonl").write_text("")
        return
    (directory / "window-trace.jsonl").write_text(
        json.dumps({"placed": True, "x": 1755, "y": 27, "w": 1728,
                    "h": 1117, "flags": 2}) + "\n")
    events = [{"event": "installed", "detail": ""}]
    if mode == "yield":
        events.append({"event": "yieldFocus", "detail": ""})
    (directory / "appkit-trace.jsonl").write_text(
        "".join(json.dumps(event) + "\n" for event in events))


def make_case(tmp, *, request_digest_ok=True, scenario="normal"):
    capture = tmp / "capture"
    run = tmp / "run"
    capture.parent.mkdir(parents=True, exist_ok=True)
    capture.mkdir()
    user = tmp / "user"
    user.mkdir()
    (user / "settings.txt").write_text("original-settings\n")
    library = tmp / "libeu4-gl-capture.dylib"
    library.write_bytes(b"capture")
    executable = tmp / "eu4"
    executable.write_bytes(b"executable")
    sup.APPROVED_EXECUTABLE = sha(executable.read_bytes())
    request = {"format": 1,
               "executable": {"path": str(executable),
                              "sha256": sup.APPROVED_EXECUTABLE},
               "library": {"path": str(library),
                           "sha256": sha(library.read_bytes())},
               "selection": {"caller_rva": 15563689, "count": 4,
                             "expected_height": 558, "expected_width": 864,
                             "first": 0, "mode": 5}}
    data = json.dumps(request).encode()
    (capture / "request.json").write_bytes(data)
    sup.APPROVED_CAPTURE = sha(library.read_bytes())
    sup.APPROVED_REQUEST = sha(data) if request_digest_ok else "0" * 64
    sup.USER_DATA = user
    sup.EXECUTABLE = executable
    return capture, run


def base_ops(tmp, *, capture_dir=None, scenario="normal", clock=None, process=None,
             session_restore=None, identity_raises=False, spawn_called=None,
             snapshot_impl=None, verify=None, write_receipt=None):
    clock = clock or Clock()
    process = process or Process()
    session_restore = (session_restore if session_restore is not None
                       else {"restored": True, "reason": "restored"})
    placement = tmp / "placement.dylib"; placement.write_bytes(b"placement")
    isolation = tmp / "isolation.dylib"; isolation.write_bytes(b"isolation")
    sup.APPROVED_PLACEMENT = sha(placement.read_bytes())
    sup.APPROVED_ISOLATION = sha(isolation.read_bytes())
    session = Session(session_restore, placement, isolation)
    lease = Lease()
    capture_ref = {"spawn": False}
    samples = {"count": 0}

    def display():
        return Display(), dict(PHYSICAL)


    def spawn(executable, environment, run_dir, lease_arg):
        capture_ref["spawn"] = True
        if spawn_called is not None:
            spawn_called.append(True)
        mode = {"missing_traces": "missing", "invalid_traces": "invalid",
                "yield_focus": "yield"}.get(scenario, "normal")
        write_traces(run_dir, mode)
        return process

    def snapshot(pid=None, deadline=None):
        if pid is None:
            if scenario == "display_changed_before_spawn":
                changed = payload()
                changed["displays"][1]["width"] = 1600.0
                return changed
            if scenario == "display_changed_origin":
                return payload(origin_y=50.0)
            return payload()
        samples["count"] += 1
        if scenario == "probe_failure" and samples["count"] == 1:
            raise subprocess.TimeoutExpired("probe", 5)
        if scenario == "activation_and_capture":
            (capture_path() / "observation.json").write_text("{}")
            return payload(frontmost=4242)
        if scenario == "not_onscreen":
            (capture_path() / "observation.json").write_text("{}")
            return payload(window=True, onscreen=False)
        if scenario == "foreground_unavailable":
            return payload(frontmost=0)
        if scenario == "termination_activation" and process.signals:
            return payload(frontmost=4242)
        if scenario == "window_absent" and samples["count"] >= 2:
            (capture_path() / "observation.json").write_text("{}")
            return payload(window=False)
        if scenario not in ("deadline", "not_onscreen") and samples["count"] >= 2:
            (capture_path() / "observation.json").write_text("{}")
        return payload()

    capture_box = {"dir": capture_dir}

    def capture_path():
        return capture_box["dir"]

    def identity(pid):
        if identity_raises:
            raise RuntimeError("identity unavailable")
        return Identity()

    def signal_child(process_arg, identity_arg, number):
        process_arg.send_signal(number)

    return {
        "request": sup.admit_request,
        "dependencies": lambda: None,
        "display": display,
        "lease": lambda exe, run_dir: lease,
        "session": lambda display_arg: session,
        "snapshot": snapshot,
        "spawn": spawn,
        "identity": identity,
        "signal": signal_child,
        "sleep": clock.sleep,
        "clock": clock.clock,
        "verify": verify or (
            (lambda capture_dir, run_dir: (clock.sleep(120), {
                "admitted": True, "exact": True})[1])
            if scenario == "normal" else
            (lambda capture_dir, run_dir: {
                "admitted": True,
                "exact": scenario != "scientific_failure"})),
        "write_receipt": write_receipt or (
            lambda run_dir, record: (Path(run_dir) / "launch-receipt.json").write_text(
                json.dumps(record, indent=2, sort_keys=True) + "\n")),
    }, session, lease, process, capture_ref


def run_case(tmp, **kwargs):
    capture, run = make_case(tmp, request_digest_ok=kwargs.pop("request_digest_ok", True),
                             scenario=kwargs.get("scenario", "normal"))
    ops, session, lease, process, spawned = base_ops(tmp, capture_dir=capture, **kwargs)
    receipt = sup.run(capture, run, ops)
    return receipt, session, lease, process, spawned, capture


def check(name, condition, receipt):
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        print(json.dumps(receipt.get("problems"), indent=1))
        raise SystemExit(1)


def main():
    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, spawned, _ = run_case(tmp / "normal")
        check("normal success", receipt["success"] is True, receipt)
        check("normal admitted", receipt["capture_admitted"] is True, receipt)
        check("normal exact", receipt["scientific_exact"] is True, receipt)
        check("normal traces", receipt["traces"]["ok"] is True, receipt)
        check("normal lease released", lease.released, receipt)
        check("offline verification does not count toward game lifetime",
              receipt["game_lifetime_seconds"] is not None
              and receipt["game_lifetime_seconds"] <= 90, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "activation_capture",
                               scenario="activation_and_capture")
        check("capture cannot mask activation", receipt["success"] is False, receipt)
        check("activation recorded", "unexpected_activation" in receipt["problems"], receipt)
        check("observation still recorded", receipt["observation_present"] is True, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, *_ = run_case(
            tmp / "identity_failure", identity_raises=True)
        check("identity failure fails", receipt["success"] is False, receipt)
        check("identity failure cleaned child", receipt["terminated"] is True, receipt)
        check("identity failure restored settings", session.restored, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, *_ = run_case(
            tmp / "term_failure", process=Process(ignore_signals=True))
        check("termination failure fails", receipt["success"] is False, receipt)
        check("termination failure skipped restore", session.restored is False, receipt)
        check("termination failure recorded", receipt["terminated"] is False, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(
            tmp / "unchanged", session_restore={"restored": False, "reason": "unchanged"})
        check("unchanged settings accepted", receipt["settings_verdict"]["ok"] is True, receipt)
        check("unchanged experiment succeeds", receipt["success"] is True, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "missing_traces", scenario="missing_traces")
        check("missing traces fail", receipt["success"] is False, receipt)
        check("trace failure recorded",
              "window_trace_invalid" in receipt["problems"]
              or "appkit_trace_invalid" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "invalid_traces", scenario="invalid_traces")
        check("invalid traces fail", receipt["success"] is False, receipt)
        check("invalid trace recorded", "window_trace_invalid" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "probe_failure", scenario="probe_failure")
        check("probe failure fails", receipt["success"] is False, receipt)
        check("probe failure cleaned", receipt["terminated"] is True, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "deadline", scenario="deadline")
        check("deadline fails", receipt["success"] is False, receipt)
        check("deadline recorded", "acquisition_deadline" in receipt["problems"], receipt)
        check("deadline cleaned", receipt["terminated"] is True, receipt)
        check("deadline game lifetime bounded",
              receipt["game_lifetime_seconds"] is not None
              and receipt["game_lifetime_seconds"] <= 90, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, *_ = run_case(
            tmp / "restore_raises", session_restore=RuntimeError("restore failed"))
        check("restore exception fails", receipt["success"] is False, receipt)
        check("restore exception recorded",
              any("settings_restore_failed" in item for item in receipt["problems"]), receipt)
        check("restore exception still releases", lease.released, receipt)
        check("restore exception still writes receipt",
              (tmp / "restore_raises" / "run" / "launch-receipt.json").is_file(), receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "yield_focus", scenario="yield_focus")
        check("yieldFocus fails", receipt["success"] is False, receipt)
        check("yieldFocus recorded",
              "focus_recovery_attempted" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "not_onscreen", scenario="not_onscreen")
        check("offscreen window fails", receipt["success"] is False, receipt)
        check("offscreen window recorded",
              "window_not_onscreen" in receipt["problems"], receipt)

    source = SUPERVISOR.read_text()
    check("no provisioning calls",
          not any(token in source for token in
                  ("activate_background", "ensure_display", "prepare_background")),
          {})
    check("direct BackgroundSession reuse", "BackgroundSession(" in source, {})

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, spawned, *_ = run_case(
            tmp / "identity_immediate", identity_raises=True)
        check("identity failure stops acquisition immediately",
              receipt["samples"] == 0, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "termination_activation",
                               scenario="termination_activation",
                               process=Process(ignore_signals=True))
        check("termination activation fails", receipt["success"] is False, receipt)
        check("termination activation recorded",
              "unexpected_activation" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "display_changed_origin",
                               scenario="display_changed_origin")
        check("origin change refuses launch", receipt["success"] is False, receipt)
        check("origin change recorded",
              "virtual_display_changed" in " ".join(receipt["problems"]), receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, *_ = run_case(
            tmp / "scientific_failure", scenario="scientific_failure")
        check("operational pass with scientific failure", receipt["success"] is False, receipt)
        check("operational verdict independent",
              receipt["operational_success"] is True, receipt)
        check("scientific verdict separate",
              receipt["scientific_success"] is False, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        def broken_receipt(run_dir, record):
            raise OSError("receipt path unavailable")
        receipt, *_ = run_case(tmp / "receipt_failure",
                               write_receipt=broken_receipt)
        check("receipt failure nonzero result", receipt["success"] is False, receipt)
        check("receipt failure recorded", receipt["receipt_written"] is False, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "foreground_unavailable",
                               scenario="foreground_unavailable")
        check("missing foreground fails",
              "foreground_unavailable" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "window_absent", scenario="window_absent")
        check("window disappearance fails",
              "window_absent" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        spawned = []
        receipt, session, lease, process, spawned_flags, *_ = run_case(
            tmp / "display_changed_before_spawn",
            scenario="display_changed_before_spawn", spawn_called=spawned)
        check("changed display refuses launch", receipt["success"] is False, receipt)
        check("changed display records refusal",
              "virtual_display_changed" in " ".join(receipt["problems"]), receipt)
        check("changed display no spawn", not spawned, receipt)
        check("changed display restores settings", session.restored, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, spawned, *_ = run_case(
            tmp / "identity_immediate", identity_raises=True)
        check("identity failure stops acquisition immediately",
              receipt["samples"] == 0, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "termination_activation",
                               scenario="termination_activation",
                               process=Process(ignore_signals=True))
        check("termination activation fails", receipt["success"] is False, receipt)
        check("termination activation recorded",
              "unexpected_activation" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "display_changed_origin",
                               scenario="display_changed_origin")
        check("origin change refuses launch", receipt["success"] is False, receipt)
        check("origin change recorded",
              "virtual_display_changed" in " ".join(receipt["problems"]), receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, session, lease, process, *_ = run_case(
            tmp / "scientific_failure", scenario="scientific_failure")
        check("operational pass with scientific failure", receipt["success"] is False, receipt)
        check("operational verdict independent",
              receipt["operational_success"] is True, receipt)
        check("scientific verdict separate",
              receipt["scientific_success"] is False, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        def broken_receipt(run_dir, record):
            raise OSError("receipt path unavailable")
        receipt, *_ = run_case(tmp / "receipt_failure",
                               write_receipt=broken_receipt)
        check("receipt failure nonzero result", receipt["success"] is False, receipt)
        check("receipt failure recorded", receipt["receipt_written"] is False, receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "foreground_unavailable",
                               scenario="foreground_unavailable")
        check("missing foreground fails",
              "foreground_unavailable" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        receipt, *_ = run_case(tmp / "window_absent", scenario="window_absent")
        check("window disappearance fails",
              "window_absent" in receipt["problems"], receipt)

    with tempfile.TemporaryDirectory() as raw:
        tmp = Path(raw)
        spawned = []
        receipt, *_ = run_case(tmp / "request_mismatch", request_digest_ok=False,
                               spawn_called=spawned)
        check("request mismatch refused", receipt["success"] is False, receipt)
        check("request mismatch before spawn", not spawned, receipt)
        check("request mismatch recorded",
              any("request identity" in item for item in receipt["problems"]), receipt)

    print("all supervisor scenarios passed")


if __name__ == "__main__":
    main()
