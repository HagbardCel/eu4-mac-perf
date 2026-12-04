"""Bounded native trace request and observation admission.

The live launch is operator-authorized and outside the test suite. These tests
exercise the request validation and result admission with a fake LLDB process.
"""

from __future__ import annotations

import json
import os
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


def observation(spec: dict, *, status: str = "observed") -> dict:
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
    document = dict(MANIFEST, status=status,
                    launch={"executable": spec["exe"]},
                    function={"frame": spec["function"], "entry_rva": spec["rva"],
                              "frame_pc": 0x100000000 + rva},
                    registers=registers, memory=memory,
                    loaded_libraries=loaded)
    if display.get("window_probe"):
        document["window_observation"] = {
            "ok": True, "on_display": True, "frontmost_is_target": False,
            "frontmost_pid": 1, "windows": [
                {"owner_pid": 7, "onscreen": True, "on_display": True,
                 "bounds": [1755, 28, 1728, 1117]}]}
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

    def test_original_process_terminates_and_restores(self):
        import subprocess
        import sys
        import time
        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(30)"])
        try:
            identity = trace.original_process._process_identity(child.pid, 5)
            record = trace.original_process._stop_game(
                child.pid, Path(identity["path"]), identity["start"],
                time.monotonic() + 10)
            self.assertTrue(record["terminated"], record)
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

    def _lifecycle_fixture(self, settings: bool = True) -> tuple:
        import subprocess
        import sys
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
                       registers=["rdi"],
                       memory=[{"name": "context", "size": 304}])
        settings_path = root / "settings.txt"
        if settings:
            settings_path.write_bytes(b"before")
        request["settings_path"] = str(settings_path)
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        return root, exe, request, settings_path, dead.pid

    def test_cancellation_finalizes_ownership(self):
        import subprocess
        import sys
        root, exe, request, settings, _pid = self._lifecycle_fixture()
        child = subprocess.Popen([str(exe), "-c", "import time; time.sleep(30)"])
        try:
            identity = trace.original_process._process_identity(child.pid, 5)
            exe = Path(identity["path"])
            real_run = trace.original_process.process.run
            def spawn(command, **options):
                if Path(command[0]).name == "ps":
                    return real_run(command, **options)
                environment = options["env"]
                spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
                settings.write_bytes(b"mutated")
                Path(spec["out"]).with_name("game.pid").write_text(
                    json.dumps({"pid": child.pid, "start": identity["start"]}))
                raise SystemExit(143)
            with mock.patch.object(trace.original_process.process, "run",
                                   side_effect=spawn):
                with self.assertRaises(SystemExit):
                    trace.original_process.run(Path("script"), request, exe=exe,
                                               timeout=5, out=root / "out")
            lifecycle = json.loads((root / "out/lifecycle.json").read_text())
            self.assertTrue(lifecycle["interrupted"])
            self.assertTrue(lifecycle["cleanup"]["terminated"])
            self.assertTrue(lifecycle["settings"]["restored"])
            self.assertEqual(settings.read_bytes(), b"before")
            child.wait(timeout=5)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def test_identity_mismatch_never_signals(self):
        import subprocess
        root, exe, request, settings, _pid = self._lifecycle_fixture()
        child = subprocess.Popen(["/bin/sleep", "30"])
        try:
            identity = trace.original_process._process_identity(child.pid, 5)
            record = trace.original_process._stop_game(
                child.pid, exe, identity["start"], time.monotonic() + 10)
            self.assertFalse(record["identity_known"])
            self.assertFalse(record["terminated"])
            self.assertIsNone(child.poll())
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

    def test_process_query_failure_is_unverified(self):
        with mock.patch.object(trace.original_process, "_process_identity",
                               return_value=None):
            record = trace.original_process._stop_game(
                424242, Path("/x"), "start", time.monotonic() + 10)
        self.assertFalse(record["identity_known"])
        self.assertFalse(record["terminated"])

    def test_pid_reuse_before_forced_signal_is_refused(self):
        first = {"state": "S", "start": "start", "path": "/p"}
        changed = {"state": "S", "start": "other", "path": "/p"}
        with mock.patch.object(trace.original_process, "_process_identity",
                               side_effect=[first, changed]), \
                mock.patch.object(trace.original_process.time, "sleep"), \
                mock.patch.object(trace.original_process.os, "kill") as kill:
            record = trace.original_process._stop_game(
                424242, Path("/p"), "start", time.monotonic() + 10)
        self.assertTrue(record["identity_mismatch"])
        self.assertEqual(record["state"], "S")
        self.assertFalse(record["sigkill"])
        self.assertFalse(record["terminated"])
        self.assertEqual(kill.call_count, 1)

    def test_receipt_failure_is_a_lifecycle_failure(self):
        root, exe, request, settings, pid = self._lifecycle_fixture()
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return __import__("subprocess").CompletedProcess(command, 1, "", "")
            environment = options["env"]
            spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            Path(spec["out"]).with_name("game.pid").write_text(
                json.dumps({"pid": pid, "start": "dead"}))
            return __import__("subprocess").CompletedProcess(command, 0, "", "")
        real_write = Path.write_text
        def write(self, *args, **kwargs):
            if self.name in ("lifecycle.json", "lldb.log"):
                raise OSError("receipt unavailable")
            return real_write(self, *args, **kwargs)
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(Path, "write_text", write):
            with self.assertRaisesRegex(
                    trace.original_process.LaunchError, "receipt"):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=1, out=root / "out")

    def test_cleanup_exception_preserves_obligations(self):
        root, exe, request, settings, pid = self._lifecycle_fixture()
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return __import__("subprocess").CompletedProcess(command, 1, "", "")
            environment = options["env"]
            spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            Path(spec["out"]).with_name("game.pid").write_text(
                json.dumps({"pid": pid, "start": "dead"}))
            return __import__("subprocess").CompletedProcess(command, 0, "", "")
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(trace.original_process, "_stop_game",
                                  side_effect=RuntimeError("cleanup boom")):
            with self.assertRaises(trace.original_process.LaunchError):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=1, out=root / "out")
        lifecycle = json.loads((root / "out/lifecycle.json").read_text())
        self.assertIn("cleanup boom", lifecycle["cleanup_error"])
        self.assertFalse(lifecycle["settings"]["restored"])
        self.assertIn("blocked", lifecycle["settings"])

    def test_missing_process_identity_is_unverified(self):
        root, exe, request, settings, _pid = self._lifecycle_fixture()
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return __import__("subprocess").CompletedProcess(command, 1, "", "")
            environment = options["env"]
            spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            return __import__("subprocess").CompletedProcess(command, 0, "", "")
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn):
            with self.assertRaisesRegex(
                    trace.original_process.LaunchError, "identity"):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=1, out=root / "out")
        lifecycle = json.loads((root / "out/lifecycle.json").read_text())
        self.assertFalse(lifecycle["cleanup"]["identity_known"])
        self.assertFalse(lifecycle["cleanup"]["terminated"])

    def test_failed_settings_restoration_fails(self):
        root, exe, request, settings, pid = self._lifecycle_fixture()
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return __import__("subprocess").CompletedProcess(command, 1, "", "")
            environment = options["env"]
            spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            Path(spec["out"]).with_name("game.pid").write_text(
                json.dumps({"pid": pid, "start": "dead"}))
            return __import__("subprocess").CompletedProcess(command, 0, "", "")
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(trace.original_process, "_restore_settings",
                                  return_value={"restored": False}):
            with self.assertRaisesRegex(
                    trace.original_process.LaunchError, "settings"):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=1, out=root / "out")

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
        import subprocess
        import sys
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        probe = root / "probe"
        probe.write_bytes(b"probe")
        environment = {}
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return subprocess.CompletedProcess(command, 1, "", "")
            environment.update(options["env"])
            spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
            Path(spec["out"]).write_text(json.dumps(observation(spec)))
            Path(spec["out"]).with_name("game.pid").write_text(
                json.dumps({"pid": dead.pid, "start": "dead"}))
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
