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
    def display_fixture(self) -> dict:
        libs = support.scratch(self)
        placement, isolate = libs / "placement.dylib", libs / "isolate.dylib"
        placement.write_bytes(b"placement")
        isolate.write_bytes(b"isolate")
        return {"placement_library": str(placement),
                "isolation_library": str(isolate),
                "placement_library_sha256": trace.sha256_file(placement),
                "isolation_library_sha256": trace.sha256_file(isolate),
                "placement_library_uuid": "U",
                "isolation_library_uuid": "U"}

    def test_memory_selector_parsing(self):
        self.assertEqual(trace._memory_spec("context=rdi:0:304:indirect"),
                         {"name": "context", "source": "rdi", "offset": 0,
                          "size": 304, "indirection": True, "phase": "both"})
        self.assertEqual(trace._memory_spec("buffer=rsi:0:8"),
                         {"name": "buffer", "source": "rsi", "offset": 0,
                          "size": 8, "indirection": False, "phase": "both"})
        for value in ("context", "context=rdi", "context=rdi:x:8",
                      "context=rdi:0:0", "=rdi:0:8"):
            with self.subTest(value=value), self.assertRaises(Exception):
                trace._memory_spec(value)

    def test_observation_admission(self):
        display = self.display_fixture()
        request = {"executable": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                   "rva": "0x15ec36a", "registers": ["rdi"],
                   "memory": [{"name": "context", "size": 304}],
                   "display": display}
        base = {"exe": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                "rva": "0x15ec36a", "registers": ["rdi"],
                "memory": request["memory"], "display": display}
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
        probed = dict(request, display=dict(
            request["display"],
            window_probe=str(Path(display["placement_library"]).parent / "probe")))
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
        display = self.display_fixture()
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

    def sleeper(self):
        child = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(30)"])

        def reap():
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)

        self.addCleanup(reap)
        return child

    def test_owned_child_is_terminated_and_waited(self):
        child = self.sleeper()
        record = trace.original_process._stop_game(
            child.pid, owner_exited=False, deadline=time.monotonic() + 10)
        self.assertTrue(record["terminated"], record)
        self.assertTrue(record["sigterm"], record)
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

    def test_termination_owner_precedence(self):
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        for name, pid, owner_exited, owner in (
                ("completed debugger owns the child", 424242, True, "debugger"),
                ("already exited process needs no signal", dead.pid, False,
                 "emergency")):
            with self.subTest(case=name), \
                    mock.patch.object(trace.original_process.os,
                                      "kill") as kill:
                record = trace.original_process._stop_game(
                    pid, owner_exited=owner_exited,
                    deadline=time.monotonic() + 10)
                self.assertTrue(record["terminated"])
                self.assertEqual(record.get("owner"), owner)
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

        child = self.sleeper()
        with self.assertRaises(SystemExit):
            run("cancelled", child=child)
        lifecycle = json.loads((root / "out-cancelled-child/lifecycle.json").read_text())
        self.assertTrue(lifecycle["interrupted"])
        self.assertTrue(lifecycle["cleanup"]["terminated"])
        self.assertTrue(lifecycle["settings"]["restored"])
        self.assertEqual(settings.read_bytes(), b"before")
        child.wait(timeout=5)

        child = self.sleeper()
        with self.assertRaisesRegex(trace.original_process.LaunchError,
                                    "budget"):
            run("timeout", child=child)
        lifecycle = json.loads((root / "out-timeout-child/lifecycle.json").read_text())
        self.assertTrue(lifecycle["timed_out"])
        self.assertTrue(lifecycle["cleanup"]["terminated"])
        self.assertTrue(lifecycle["settings"]["restored"])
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

    DISPLAY = dict(window_pos="1755,27", display_name="EU4 Test",
                   display_id="8", window_size="1728x1117", margin="27",
                   display_origin="1728,0", display_size="1920x1200")

    def placement_fixture(self, executable=b"pinned"):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(executable)
        placement, isolate = root / "placement.dylib", root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        return root, exe, placement, isolate

    def observe(self, exe, placement, isolate, *, memory=(), timeout=1,
                probe=None, out=None):
        return trace.observe(
            exe, "GfxSetConstantBuffer", "0x15ec36a", registers=["rdi"],
            memory=list(memory), placement=placement, isolate=isolate,
            window_probe=probe, timeout=timeout,
            out=out or support.scratch(self) / "out", **self.DISPLAY)

    def test_prerequisites_are_refused_before_launch(self):
        for name, executable, forged, reason in (
                ("placement probe", b"pinned", False, "placement probe"),
                ("identity", b"not the pinned image", True, "identity")):
            with self.subTest(case=name):
                root, exe, placement, isolate = self.placement_fixture(executable)

                def digest(path):
                    return ("0" * 64 if forged else TARGET["sha256"]
                            if Path(path).resolve() == exe.resolve() else "a" * 64)

                with mock.patch.object(trace.original_process, "sha256_file",
                                       side_effect=digest), \
                        mock.patch.object(trace.original_process, "_library_uuid",
                                          return_value="U"), \
                        mock.patch.object(trace, "sha256_file",
                                          side_effect=digest), \
                        mock.patch.object(trace.original_process.process,
                                          "run") as spawned:
                    with self.assertRaisesRegex(trace.TraceError, reason):
                        self.observe(exe, placement, isolate)
                    spawned.assert_not_called()

    def test_a_bounded_launch_writes_only_the_observation(self):
        root, exe, placement, isolate = self.placement_fixture()

        def digest(path):
            return (TARGET["sha256"] if Path(path).resolve() == exe.resolve()
                    else "a" * 64)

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
            document = self.observe(
                exe, placement, isolate,
                memory=[{"name": "context", "source": "rdi", "offset": 0,
                         "size": 304, "indirection": True}],
                probe=probe, timeout=5, out=root / "out")
        self.assertEqual(document["status"], "observed")
        self.assertTrue((root / "out/request.json").is_file())
        self.assertTrue((root / "out/observation.json").is_file())
        request = json.loads((root / "out/request.json").read_text())
        self.assertIn("SDL_VIDEO_WINDOW_POS", request["environment"])
        self.assertEqual(request["executable_sha256"], TARGET["sha256"])


class CandidateObservationTests(unittest.TestCase):
    """A reconstruction is observed in its own admitted module, and its dispatch
    from the patched original entry is established independently."""

    SYMBOL = "eu4_gl_live_create_depth_stencil_state"

    def fixture(self, *, phase="exit") -> tuple[dict, dict, Path]:
        libraries = support.scratch(self)
        placement, isolate = libraries / "placement.dylib", libraries / "isolate.dylib"
        placement.write_bytes(b"placement")
        isolate.write_bytes(b"isolate")
        display = {"placement_library": str(placement),
                   "isolation_library": str(isolate),
                   "placement_library_sha256": trace.sha256_file(placement),
                   "isolation_library_sha256": trace.sha256_file(isolate),
                   "placement_library_uuid": "U",
                   "isolation_library_uuid": "U"}
        destination = support.scratch(self)
        artifact = destination / "artifacts/libeu4-gl-live.dylib"
        artifact.parent.mkdir(parents=True)
        artifact.write_bytes(b"reconstructed")
        snapshot = libraries / "eu4-live-candidate" / "libeu4-gl-live.dylib"
        snapshot.parent.mkdir()
        snapshot.write_bytes(b"reconstructed")
        request = {"executable": "/pinned/eu4", "function": "_GfxCreateDepthStencilState",
                   "rva": "0x15e9d61", "registers": ["rdi", "rsi", "rax"],
                   "memory": [{"name": "description", "size": 0x28, "phase": "entry"},
                              {"name": "object", "size": 0x4c, "phase": phase}],
                   "display": display,
                   "candidate": {"library": str(snapshot),
                                 "sha256": trace.sha256_file(snapshot),
                                 "symbol": self.SYMBOL,
                                 "retained": "artifacts/libeu4-gl-live.dylib"}}
        spec = {"exe": "/pinned/eu4", "function": "_GfxCreateDepthStencilState",
                "rva": "0x15e9d61", "registers": request["registers"],
                "memory": request["memory"], "display": display,
                "candidate": request["candidate"]}
        return request, spec, destination

    def document(self, spec: dict) -> dict:
        document = observation(spec, current=True)
        record = document["invocations"][0]
        record["function"] = {"frame": self.SYMBOL, "entry_rva": spec["rva"],
                             "frame_pc": 0x7FFF00001000}
        record["module"] = {"path": spec["candidate"]["library"],
                            "uuid": "candidate-uuid",
                            "load_address": 0x7FFF00000000}
        record["dispatch"] = {"entry_bytes": "e90000000090",
                              "hops": [0x100000000 + int(spec["rva"], 16), 0x7FFF00001000],
                              "target": 0x7FFF00001000}
        record["memory"]["entry"].pop("object", None)
        document["evidence_tier"] = "authentic-candidate"
        return document

    def test_candidate_observation_is_admitted(self):
        request, spec, destination = self.fixture()
        admitted = trace._admit(self.document(spec), request, destination)
        self.assertEqual(admitted["status"], "observed")
        self.assertEqual(admitted["evidence_tier"], "authentic-candidate")

    def test_candidate_negative_controls(self):
        cases = {
            "unchanged original tier": lambda d: d.update(
                evidence_tier="authentic-original"),
            "wrong module": lambda d: d["invocations"][0]["module"].update(
                path="/tampered/libeu4-gl-live.dylib"),
            "missing dispatch": lambda d: d["invocations"][0].pop("dispatch"),
            "different dispatch target": lambda d: d["invocations"][0]["dispatch"].update(
                target=0x7FFF00002000),
            "original entry executed": lambda d: d["invocations"][0]["dispatch"].update(
                target=None),
            "wrong frame": lambda d: d["invocations"][0]["function"].update(
                frame="gfx_create_depth_state"),
            "entry-only object": lambda d: d["invocations"][0]["memory"]["exit"].pop("object"),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                request, spec, destination = self.fixture()
                document = self.document(spec)
                mutate(document)
                with self.assertRaises(trace.TraceError):
                    trace._admit(document, request, destination)

    def test_retained_artifact_is_the_executing_identity(self):
        request, spec, destination = self.fixture()
        artifact = destination / request["candidate"]["retained"]
        artifact.write_bytes(b"rebuilt")
        with self.assertRaisesRegex(trace.TraceError, "retained candidate"):
            trace._admit(self.document(spec), request, destination)

    def test_original_request_cannot_claim_candidate_provenance(self):
        request, spec, destination = self.fixture()
        document = self.document(spec)
        request = {key: value for key, value in request.items() if key != "candidate"}
        document["invocations"][0].pop("module")
        document["invocations"][0].pop("dispatch")
        with self.assertRaisesRegex(trace.TraceError, "candidate provenance"):
            trace._admit(document, request, destination)

    def test_candidate_binding_snapshots_the_library(self):
        libraries = support.scratch(self)
        source = libraries / "libeu4-gl-live.dylib"
        source.write_bytes(b"built-candidate")
        request = {"executable": "/pinned/eu4", "executable_sha256": "a" * 64,
                   "environment": {"DYLD_INSERT_LIBRARIES": "/approved/placement:/approved/isolate"},
                   "display": {"placement_library": "/approved/placement",
                               "isolation_library": "/approved/isolate"}}
        binding, root = trace._candidate_binding(
            request, {"library": source, "symbol": self.SYMBOL})
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        snapshot = Path(binding["library"])
        self.assertEqual(trace.sha256_file(snapshot), binding["sha256"])
        self.assertEqual(request["environment"]["EU4_GL_LIVE_EXECUTABLE_SHA256"], "a" * 64)
        self.assertTrue(request["environment"]["DYLD_INSERT_LIBRARIES"].endswith(
            f":{snapshot}"))
        source.write_bytes(b"rebuilt-after-admission")
        self.assertEqual(trace.sha256_file(snapshot), binding["sha256"])
        placement = libraries / "placement.dylib"
        placement.write_bytes(b"placement")
        with self.assertRaisesRegex(trace.TraceError, "distinct executable input"):
            trace._candidate_binding(
                dict(request, display={**request["display"],
                                       "placement_library": str(placement.resolve())}),
                {"library": placement, "symbol": self.SYMBOL})

    def test_memory_selector_phases(self):
        self.assertEqual(trace._memory_spec("object@exit=rax:0:76"),
                         {"name": "object", "source": "rax", "offset": 0, "size": 76,
                          "indirection": False, "phase": "exit"})
        self.assertEqual(trace._memory_spec("description=rsi:0:40")["phase"], "both")
        with self.assertRaises(Exception):
            trace._memory_spec("object@return=rax:0:76")


class DispatchResolutionTests(unittest.TestCase):
    """The observed replacement is reached from the patched entry, not assumed."""

    def pages(self, *, relay: bool) -> dict:
        entry, wrapper = 0x1015E9D61, 0x7FFF00001000
        pages = {}
        if relay:
            hop = entry + 0x04000000
            encoded = b"\xe9" + ((hop - (entry + 5)) & 0xFFFFFFFF).to_bytes(4, "little")
            pages[hop] = b"\xff\x25" + b"\x00" * 4 + wrapper.to_bytes(8, "little")
        else:
            hop = entry - 0x04000000
            encoded = b"\xe9" + ((hop - (entry + 5)) & 0xFFFFFFFF).to_bytes(4, "little")
        pages[entry] = encoded + b"\x90" * 9
        return pages

    def test_relay_chain_resolves(self):
        pages = self.pages(relay=True)
        read = lambda address, size: pages.get(address, b"")[:size]
        resolved = trace.resolve_dispatch(read, 0x100000000, 0x15E9D61, 0x7FFF00001000)
        self.assertEqual(resolved["target"], 0x7FFF00001000)
        self.assertEqual(len(resolved["hops"]), 3)
        self.assertEqual(resolved["entry_bytes"], pages[0x1015E9D61][:6].hex())

    def test_direct_jump_resolves(self):
        pages = self.pages(relay=False)
        read = lambda address, size: pages.get(address, b"")[:size]
        self.assertEqual(trace.resolve_dispatch(read, 0x100000000, 0x15E9D61,
                                                0x1015E9D61 - 0x04000000)["target"],
                         0x1015E9D61 - 0x04000000)

    def test_unpatched_entry_establishes_no_dispatch(self):
        pages = {0x1015E9D61: b"\x55\x48\x89\xe5\x41\x56" + b"\x90" * 9}
        read = lambda address, size: pages.get(address, b"")[:size]
        self.assertIsNone(trace.resolve_dispatch(read, 0x100000000, 0x15E9D61,
                                                 0x7FFF00001000)["target"])

    def test_a_jump_away_from_the_replacement_is_not_establishment(self):
        pages = self.pages(relay=False)
        read = lambda address, size: pages.get(address, b"")[:size]
        self.assertIsNone(trace.resolve_dispatch(read, 0x100000000, 0x15E9D61,
                                                 0x1020000800)["target"])


class RetainedLiveComparisonTests(unittest.TestCase):
    """The trusted comparison consumes two retained acquisitions end to end."""

    def test_retained_pair_composes_through_admission(self):
        import json
        from validation import function_compare as fc
        def separated(document):
            record = document["invocations"][0]
            record["memory"]["exit"]["object"] = {"address": 0x3000,
                                                  "bytes": "00" * 0x4C}
            record["registers"]["exit"]["rax"] = 0x3000
            return document

        owner = CandidateObservationTests()
        request, spec, candidate_dir = owner.fixture()
        document = separated(owner.document(spec))
        (candidate_dir / "request.json").write_text(json.dumps(request))
        (candidate_dir / "observation.json").write_text(json.dumps(document))
        original_dir = support.scratch(self) / "original"
        original_dir.mkdir()
        original_request = {key: value for key, value in request.items()
                            if key != "candidate"}
        original_document = separated(observation(spec, current=True))
        original_document["invocations"][0]["function"]["frame"] = "_GfxCreateDepthStencilState"
        (original_dir / "request.json").write_text(json.dumps(original_request))
        (original_dir / "observation.json").write_text(json.dumps(original_document))
        result = fc.compare_retained(original_dir, candidate_dir)
        self.assertEqual(result["disposition"], "exact", result)
        swapped = fc.compare_retained(candidate_dir, candidate_dir)
        self.assertEqual(swapped["disposition"], "unsupported", swapped)
