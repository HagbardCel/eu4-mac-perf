"""Bounded native trace request and observation admission.

The live launch is operator-authorized and outside the test suite. These tests
exercise the request validation and result admission with a fake LLDB process.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
import time
import unittest
from unittest import mock

from tests import support
from tools import trace


TARGET = json.loads(trace.TARGET.read_text())
MANIFEST = {"schema": "native-function-observation/v3",
            "status": "observed", "image_base": 0x100000000,
            "returned": True, "caller": "caller",
            "thread_id": 7, "return_thread_id": 7,
            "return_address": 0x100000FF0, "return_pc": 0x100000FF0,
            "entry_rsp": 0x700000000, "exit_rsp": 0x700000008,
            "return_matched": True, "stack_matched": True}


def observation(spec: dict, *, status: str = "observed",
                current: bool = False) -> dict:
    rva = int(spec["rva"], 16)
    memory = {
        phase: {record["name"]: {"address": 0x2000,
                                 "bytes": "00" * record["size"]}
                for record in spec["memory"]}
        for phase in ("entry", "exit")}
    memory["exit_resolved"] = {
        record["name"]: 0x2000 for record in spec["memory"]}
    registers = {
        phase: {name: 0x2000 for name in spec.get("registers", [])}
        for phase in ("entry", "exit")}
    display = spec.get("display") or {}
    loaded = {
        "placement": {"path": display.get("placement_library"),
                      "valid": True, "load_address": 0x1000,
                      "uuid": display.get("placement_library_uuid")
                      or "placement-uuid"},
        "isolation": {"path": display.get("isolation_library"),
                      "valid": True, "load_address": 0x2000,
                      "uuid": display.get("isolation_library_uuid")
                      or "isolation-uuid"}}
    window = None
    if display.get("window_probe"):
        window = {
            "ok": True, "on_display": True, "frontmost_is_target": False,
            "frontmost_pid": 1, "windows": [
                {"owner_pid": 7, "onscreen": True, "on_display": True,
                 "bounds": [1755, 28, 1728, 1117]}]}
    if current:
        record = dict(MANIFEST, invocation=1, registers=registers, memory=memory,
                      loaded_libraries=loaded,
                      function={"frame": spec["function"],
                                "entry_rva": spec["rva"],
                                "frame_pc": 0x100000000 + rva})
        if window is not None:
            record["window_observation"] = window
        return dict(MANIFEST, status=status, invocation=1,
                    invocations=[record], launch={"executable": spec["exe"]})
    document = dict(MANIFEST, status=status, invocation=1,
                    invocations=[{"invocation": 1}],
                    launch={"executable": spec["exe"]},
                    function={"frame": spec["function"], "entry_rva": spec["rva"],
                              "frame_pc": 0x100000000 + rva},
                    registers=registers, memory=memory,
                    loaded_libraries=loaded)
    if window is not None:
        document["window_observation"] = window
    return document


class TraceRequestTests(unittest.TestCase):
    def test_memory_selector_parsing(self):
        self.assertEqual(trace._memory_spec("context=rdi:0:304:indirect"),
                         {"name": "context", "source": "rdi", "offset": 0,
                          "size": 304, "indirection": True})
        self.assertEqual(trace._memory_spec("buffer=rsi:0:8"),
                         {"name": "buffer", "source": "rsi", "offset": 0,
                          "size": 8, "indirection": False})
        for value in ("context", "context=rdi", "context=rdi:x:8",
                      "context=rdi:0:0", "=rdi:0:8"):
            with self.subTest(value=value), self.assertRaises(Exception):
                trace._memory_spec(value)

    def test_observation_admission(self):
        libs = support.scratch(self)
        placement = libs / "placement.dylib"
        isolate = libs / "isolate.dylib"
        placement.write_bytes(b"placement")
        isolate.write_bytes(b"isolate")
        request = {"executable": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                   "rva": "0x15ec36a", "registers": ["rdi"],
                   "memory": [{"name": "context", "size": 304}],
                   "display": {"placement_library": str(placement),
                               "isolation_library": str(isolate),
                               "placement_library_sha256": trace.sha256_file(placement),
                               "isolation_library_sha256": trace.sha256_file(isolate),
                               "placement_library_uuid": "U",
                               "isolation_library_uuid": "U"}}
        base = {"exe": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                "rva": "0x15ec36a", "registers": ["rdi"],
                "memory": request["memory"], "display": request["display"]}
        document = trace._admit(observation(base), request, Path("/tmp"))
        self.assertEqual(document["status"], "observed")
        refused = observation(base)
        refused["function"]["frame"] = "other"
        with self.assertRaises(trace.TraceError):
            trace._admit(refused, request, Path("/tmp"))
        refused = observation(base)
        refused["function"]["frame_pc"] = 0x100000000
        with self.assertRaises(trace.TraceError):
            trace._admit(refused, request, Path("/tmp"))
        duplicate = dict(request, memory=list(request["memory"]) * 2)
        with self.assertRaisesRegex(trace.TraceError, "duplicate memory"):
            trace._admit(observation(base), duplicate, Path("/tmp"))
        malformed = observation(base)
        malformed["memory"]["entry"]["context"]["bytes"] = "zz"
        with self.assertRaisesRegex(trace.TraceError, "valid hex"):
            trace._admit(malformed, request, Path("/tmp"))
        for name, mutate in (
                ("schema", lambda item: item.update(schema="native-function-observation/v1")),
                ("memory identity", lambda item: item["memory"]["exit"]["context"].update(address=0x3000)),
                ("register unavailable", lambda item: item["registers"]["exit"].update(rdi=None)),
                ("return pc", lambda item: item.update(return_pc=0x100000FF1)),
                ("stack", lambda item: item.update(exit_rsp=0x700000010)),
                ("thread", lambda item: item.update(return_thread_id=8)),
                ("loaded library", lambda item: item["loaded_libraries"]["placement"].update(valid=False)),
                ("loaded uuid", lambda item: item["loaded_libraries"]["placement"].update(uuid="other"))):
            with self.subTest(name=name):
                refused = observation(base)
                mutate(refused)
                with self.assertRaises(trace.TraceError):
                    trace._admit(refused, request, Path("/tmp"))
        probed = dict(request, display=dict(request["display"],
                                            window_probe=str(libs / "probe")))
        document = trace._admit(observation(dict(base, display=probed["display"])),
                                probed, Path("/tmp"))
        self.assertEqual(document["status"], "observed")
        for name, mutate in (
                ("window frontmost", lambda item: item.update(
                    window_observation={"on_display": True,
                                        "frontmost_is_target": True})),
                ("window display", lambda item: item.update(
                    window_observation={"on_display": False,
                                        "frontmost_is_target": False}))):
            with self.subTest(name=name):
                refused = observation(dict(base, display=probed["display"]))
                mutate(refused)
                with self.assertRaises(trace.TraceError):
                    trace._admit(refused, probed, Path("/tmp"))
        incomplete = trace._admit(observation(base, status="incomplete"), request,
                                  Path("/tmp"))
        self.assertEqual(incomplete["status"], "incomplete")

    def test_current_format_admission_and_selection(self):
        import copy
        libs = support.scratch(self)
        placement = libs / "placement.dylib"
        isolate = libs / "isolate.dylib"
        placement.write_bytes(b"placement")
        isolate.write_bytes(b"isolate")
        display = {"placement_library": str(placement),
                   "isolation_library": str(isolate),
                   "placement_library_sha256": trace.sha256_file(placement),
                   "isolation_library_sha256": trace.sha256_file(isolate),
                   "placement_library_uuid": "U",
                   "isolation_library_uuid": "U"}
        request = {"executable": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                   "rva": "0x15ec36a", "registers": ["rdi"],
                   "memory": [{"name": "context", "size": 304}],
                   "invocation": 1, "count": 2, "display": display}
        base = {"exe": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                "rva": "0x15ec36a", "registers": ["rdi"],
                "memory": request["memory"], "display": display}
        document = observation(base, current=True)
        second = copy.deepcopy(document["invocations"][0])
        second["invocation"] = 2
        document["invocations"].append(second)
        admitted = trace._admit(document, request, Path("/tmp"))
        self.assertTrue(admitted["admission"]["complete"])
        self.assertEqual((admitted["admission"]["captured"],
                          admitted["admission"]["admitted"],
                          admitted["admission"]["selected"]), (2, 2, 1))
        selected = trace._admit(document, request, Path("/tmp"), selected=2)
        self.assertEqual(selected["admission"]["selected"], 2)
        later = copy.deepcopy(document)
        later["invocations"][0]["invocation"] = 5
        later["invocations"][1]["invocation"] = 6
        admitted = trace._admit(later, dict(request, invocation=5), Path("/tmp"))
        self.assertTrue(admitted["admission"]["complete"])
        self.assertEqual(admitted["admission"]["selected"], 5)
        duplicate = copy.deepcopy(document)
        duplicate["invocations"][1]["invocation"] = 1
        with self.assertRaisesRegex(trace.TraceError, "duplicate"):
            trace._admit(duplicate, request, Path("/tmp"))
        with self.assertRaisesRegex(trace.TraceError, "outside the requested"):
            trace._admit(document, request, Path("/tmp"), selected=99)
        outside = copy.deepcopy(document)
        outside["invocations"][0]["invocation"] = 7
        with self.assertRaisesRegex(trace.TraceError, "outside the requested"):
            trace._admit(outside, request, Path("/tmp"))

    def test_owned_child_is_terminated_and_waited(self):
        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(30)"])
        try:
            record = trace.original_process._stop_game(
                child.pid, owner_exited=False, deadline=time.monotonic() + 10)
            self.assertTrue(record["terminated"], record)
            self.assertTrue(record["sigterm"], record)
            child.wait(timeout=5)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
        root = support.scratch(self)
        settings = root / "settings.txt"
        settings.write_bytes(b"before")
        settings.write_bytes(b"after")
        record = trace.original_process._restore_settings(settings, b"before")
        self.assertTrue(record["restored"], record)
        self.assertEqual(settings.read_bytes(), b"before")
        settings.unlink()
        record = trace.original_process._restore_settings(settings, b"before")
        self.assertTrue(record["restored"], record)
        self.assertEqual(settings.read_bytes(), b"before")
        settings.unlink()
        settings.write_bytes(b"created")
        record = trace.original_process._restore_settings(settings, None)
        self.assertTrue(record["restored"], record)
        self.assertFalse(settings.exists())

    def test_completed_debugger_is_the_termination_owner(self):
        with mock.patch.object(trace.original_process.os, "kill") as kill:
            record = trace.original_process._stop_game(
                424242, owner_exited=True, deadline=time.monotonic() + 10)
        self.assertTrue(record["terminated"])
        self.assertEqual(record["owner"], "debugger")
        self.assertEqual(kill.call_count, 0)

    def test_already_exited_process_requires_no_signal(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        with mock.patch.object(trace.original_process.os, "kill") as kill:
            record = trace.original_process._stop_game(
                dead.pid, owner_exited=False, deadline=time.monotonic() + 10)
        self.assertTrue(record["terminated"])
        self.assertEqual(kill.call_count, 0)

    def _lifecycle_fixture(self, settings: bool = True) -> tuple:
        root = support.scratch(self)
        exe = Path(sys.executable).resolve()
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        def digest(path):
            return (TARGET["sha256"] if Path(path).resolve() == exe.resolve()
                    else "a" * 64)
        with mock.patch.object(trace.original_process, "sha256_file",
                               side_effect=digest), \
                mock.patch.object(trace.original_process, "_library_uuid",
                                  return_value="U"):
            request = trace.original_process.prepare(
                exe=exe, placement=placement, isolate=isolate,
                window_pos="1755,27", display_name="EU4 Test", display_id="8",
                window_size="1728x1117", margin="27", display_origin="1728,0",
                display_size="1920x1200", window_probe=None)
        request.update(function="GfxSetConstantBuffer", rva="0x15ec36a",
                       registers=["rdi"], memory=[{"name": "context", "size": 304}])
        settings_path = root / "settings.txt"
        if settings:
            settings_path.write_bytes(b"before")
        request["settings_path"] = str(settings_path)
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        return root, exe, request, settings_path, dead.pid

    def _launch(self, outcome, root, settings, *, child=None, pid=None):
        real_run = trace.original_process.process.run
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return real_run(command, **options)
            spec = json.loads(Path(options["env"]["EU4_TRACE_SPEC"]).read_text())
            target_pid = pid if pid is not None else (child.pid if child else None)
            pid_path = Path(spec["out"]).with_name("game.pid")
            if outcome == "cancelled":
                settings.write_bytes(b"mutated")
                pid_path.write_text(str(target_pid))
                raise SystemExit(143)
            if outcome == "timeout":
                pid_path.write_text(str(target_pid))
                raise TimeoutError("trace budget exceeded")
            Path(spec["out"]).write_text(json.dumps(
                {"status": "launch-failed"} if outcome == "launch-failed"
                else observation(spec)))
            if outcome == "captured":
                pid_path.write_text(str(target_pid))
            return subprocess.CompletedProcess(command, 0, "", "")
        return spawn

    def test_acquisition_lifecycle(self):
        root, exe, request, settings, dead = self._lifecycle_fixture()
        def run(outcome, *, child=None, pid=None):
            spawn = self._launch(outcome, root, settings, child=child, pid=pid)
            output = root / ("out-" + outcome + ("-child" if child else ""))
            with mock.patch.object(trace.original_process.process, "run",
                                   side_effect=spawn):
                return trace.original_process.run(
                    Path("script"), request, exe=exe, timeout=2, out=output)
        document = run("captured", pid=dead)
        lifecycle = json.loads((root / "out-captured/lifecycle.json").read_text())
        self.assertEqual(lifecycle["cleanup"]["owner"], "emergency")
        self.assertTrue(lifecycle["cleanup"]["terminated"])
        self.assertTrue(lifecycle["settings"]["restored"])

        with self.assertRaisesRegex(trace.original_process.LaunchError, "identity"):
            run("missing", pid=dead)
        lifecycle = json.loads((root / "out-missing/lifecycle.json").read_text())
        self.assertFalse(lifecycle["cleanup"]["identity_known"])
        self.assertFalse(lifecycle["cleanup"]["terminated"])

        document, _, _ = run("launch-failed")
        lifecycle = json.loads((root / "out-launch-failed/lifecycle.json").read_text())
        self.assertTrue(lifecycle["launch_failed"])
        self.assertEqual(document.get("status"), "launch-failed")

        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(30)"])
        try:
            with self.assertRaises(SystemExit):
                run("cancelled", child=child)
            lifecycle = json.loads((root / "out-cancelled-child/lifecycle.json").read_text())
            self.assertTrue(lifecycle["interrupted"])
            self.assertTrue(lifecycle["cleanup"]["terminated"])
            self.assertTrue(lifecycle["settings"]["restored"])
            self.assertEqual(settings.read_bytes(), b"before")
            child.wait(timeout=5)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(30)"])
        try:
            with self.assertRaisesRegex(trace.original_process.LaunchError,
                                        "budget"):
                run("timeout", child=child)
            lifecycle = json.loads((root / "out-timeout-child/lifecycle.json").read_text())
            self.assertTrue(lifecycle["timed_out"])
            self.assertTrue(lifecycle["cleanup"]["terminated"])
            self.assertTrue(lifecycle["settings"]["restored"])
            child.wait(timeout=5)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

        spawn = self._launch("captured", root, settings, pid=dead)
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(trace.original_process, "_stop_game",
                                  side_effect=RuntimeError("cleanup boom")):
            with self.assertRaises(trace.original_process.LaunchError):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=2, out=root / "out-exception")
        lifecycle = json.loads((root / "out-exception/lifecycle.json").read_text())
        self.assertIn("cleanup boom", lifecycle["cleanup_error"])
        self.assertFalse(lifecycle["settings"]["restored"])

        spawn = self._launch("captured", root, settings, pid=dead)
        real_write = Path.write_text
        def write(self, *args, **kwargs):
            if self.name in ("lifecycle.json", "lldb.log"):
                raise OSError("receipt unavailable")
            return real_write(self, *args, **kwargs)
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(Path, "write_text", write):
            with self.assertRaisesRegex(trace.original_process.LaunchError,
                                        "receipt"):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=2, out=root / "out-receipt")

    def test_trace_requires_the_placement_probe(self):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(b"pinned")
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        def digest(path):
            return (TARGET["sha256"] if Path(path).resolve() == exe.resolve()
                    else "a" * 64)
        with mock.patch.object(trace.original_process, "sha256_file",
                               side_effect=digest), \
                mock.patch.object(trace.original_process, "_library_uuid",
                                  return_value="U"), \
                mock.patch.object(trace.original_process.process, "run") as spawned:
            with self.assertRaisesRegex(trace.TraceError, "placement probe"):
                trace.observe(exe, "GfxSetConstantBuffer", "0x15ec36a",
                              registers=["rdi"], memory=[],
                              placement=placement, isolate=isolate,
                              window_pos="1755,27", display_name="EU4 Test",
                              display_id="8", window_size="1728x1117",
                              margin="27", display_origin="1728,0",
                              display_size="1920x1200", window_probe=None,
                              timeout=1, out=root / "out")
            spawned.assert_not_called()

    def test_identity_and_isolation_are_refused_before_launch(self):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(b"not the pinned image")
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        with mock.patch.object(trace.original_process.process, "run") as spawned, \
                mock.patch.object(trace.original_process, "sha256_file",
                                  return_value="0" * 64):
            with self.assertRaisesRegex(trace.TraceError, "identity"):
                trace.observe(exe, "GfxSetConstantBuffer", "0x15ec36a",
                              registers=["rdi"], memory=[],
                              placement=placement, isolate=isolate,
                              window_pos="1755,27", display_name="EU4 Test",
                              display_id="8", window_size="1728x1117",
                              margin="27", display_origin="1728,0",
                              display_size="1920x1200", window_probe=None,
                              timeout=1, out=root / "out")
            spawned.assert_not_called()

    def test_a_bounded_launch_writes_only_the_observation(self):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(b"pinned")
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        def digest(path):
            return TARGET["sha256"] if Path(path).resolve() == exe.resolve() else "a" * 64
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        probe = root / "probe"
        probe.write_bytes(b"probe")
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return subprocess.CompletedProcess(command, 1, "", "")
            spec = json.loads(Path(options["env"]["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            Path(spec["out"]).with_name("game.pid").write_text(str(dead.pid))
            return subprocess.CompletedProcess(command, 0, "", "")
        with mock.patch.object(trace.original_process, "sha256_file",
                               side_effect=digest), \
                mock.patch.object(trace.original_process, "_library_uuid",
                                  return_value="U"), \
                mock.patch.object(trace, "sha256_file", side_effect=digest), \
                mock.patch.object(trace.original_process.process, "run",
                                  side_effect=spawn):
            document = trace.observe(
                exe, "GfxSetConstantBuffer", "0x15ec36a", registers=["rdi"],
                memory=[{"name": "context", "source": "rdi", "offset": 0,
                         "size": 304, "indirection": True}],
                placement=placement, isolate=isolate, window_pos="1755,27",
                display_name="EU4 Test", display_id="8",
                window_size="1728x1117", margin="27",
                display_origin="1728,0", display_size="1920x1200",
                window_probe=probe, timeout=5, out=root / "out")
        self.assertEqual(document["status"], "observed")
        self.assertTrue((root / "out/request.json").is_file())
        self.assertTrue((root / "out/observation.json").is_file())
        request = json.loads((root / "out/request.json").read_text())
        self.assertIn("SDL_VIDEO_WINDOW_POS", request["environment"])
        self.assertEqual(request["executable_sha256"], TARGET["sha256"])


if __name__ == "__main__":
    unittest.main()
