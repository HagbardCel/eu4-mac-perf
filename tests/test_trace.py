"""Bounded native trace request and observation admission.

The live launch is operator-authorized and outside the test suite. These tests
exercise the request validation and result admission with a fake LLDB process.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path
import time
import unittest
from types import SimpleNamespace
from unittest import mock

from tests import support
from tools import candidate as artifacts, original_process, trace
from validation import function_compare as fc


TARGET = json.loads(trace.TARGET.read_text())
MANIFEST = {"schema": "native-function-observation/v3",
            "status": "observed", "image_base": 0x100000000,
            "returned": True, "caller": "caller",
            "thread_id": 7, "return_thread_id": 7,
            "return_address": 0x100000FF0, "return_pc": 0x100000FF0,
            "entry_rsp": 0x700000000, "exit_rsp": 0x700000008,
            "return_matched": True, "stack_matched": True}


def observation(spec: dict, *, status: str = "observed",
                current: bool = False, pid: int = 51515) -> dict:
    rva = int(spec["rva"], 16)
    memory = {
        phase: {record["name"]: {"address": 0x2000,
                                 "bytes": "00" * record["size"]}
                for record in spec["memory"]}
        for phase in ("entry", "exit")}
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
            "pid": pid, "ok": True, "on_display": True,
            "frontmost_is_target": False, "frontmost_pid": 1, "windows": [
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
        return dict(MANIFEST, status=status, pid=pid, invocation=1,
                    evidence_tier="authentic-original",
                    invocations=[record], launch={"executable": spec["exe"]})
    document = dict(MANIFEST, status=status, pid=pid, invocation=1,
                    evidence_tier="authentic-original",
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
    def require_process_state(self) -> None:
        if trace.original_process._process_state(os.getpid()) is None:
            self.skipTest("the host process state is unavailable in this environment")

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

    def admission_fixture(self, **extra):
        display = self.display_fixture()
        request = {"executable": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                   "rva": "0x15ec36a", "registers": ["rdi"],
                   "memory": [{"name": "context", "size": 304}],
                   "display": display, **extra}
        base = {"exe": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                "rva": "0x15ec36a", "registers": ["rdi"],
                "memory": request["memory"], "display": display}
        return request, base

    def test_observation_admission(self):
        request, base = self.admission_fixture()
        document = trace._admit(observation(base), request, Path("/tmp"))
        self.assertEqual(document["status"], "observed")
        duplicate = dict(request, memory=list(request["memory"]) * 2)
        with self.assertRaisesRegex(trace.TraceError, "duplicate memory"):
            trace._admit(observation(base), duplicate, Path("/tmp"))
        malformed = observation(base)
        malformed["memory"]["entry"]["context"]["bytes"] = "zz"
        with self.assertRaisesRegex(trace.TraceError, "valid hex"):
            trace._admit(malformed, request, Path("/tmp"))
        for name, mutate in (
                ("schema", lambda item: item.update(schema="native-function-observation/v1")),
                ("function frame", lambda item: item["function"].update(frame="other")),
                ("function frame pc", lambda item: item["function"].update(frame_pc=0x100000000)),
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
                    if name.startswith("loaded"):
                        trace._admit_display(refused, request, 51515)
                    else:
                        trace._admit(refused, request, Path("/tmp"))
        probed = dict(request, display=dict(
            request["display"],
            window_probe=str(Path(request["display"]["placement_library"]).parent / "probe")))
        self.assertEqual(trace._admit(
            observation(dict(base, display=probed["display"])), probed,
            Path("/tmp"))["status"], "observed")
        for window in ({"pid": 51515, "ok": True, "on_display": True,
                        "frontmost_is_target": True},
                       {"pid": 51515, "ok": True, "on_display": False,
                        "frontmost_is_target": False},
                       {"pid": 1, "ok": True, "on_display": True,
                        "frontmost_is_target": False}):
            refused = observation(dict(base, display=probed["display"]))
            refused["window_observation"] = window
            with self.assertRaises(trace.TraceError):
                trace._admit_display(refused, probed, 51515)
        incomplete = trace._admit(observation(base, status="incomplete"), request,
                                  Path("/tmp"))
        self.assertEqual(incomplete["status"], "incomplete")

    def test_current_format_admission_and_selection(self):
        import copy
        request, base = self.admission_fixture(invocation=1, count=2)
        document = observation(base, current=True)
        second = copy.deepcopy(document["invocations"][0])
        second["invocation"] = 2
        document["invocations"].append(second)
        admitted = trace._admit(document, request, Path("/tmp"))
        self.assertTrue(admitted["admission"]["complete"])
        self.assertEqual((admitted["admission"]["captured"],
                          admitted["admission"]["admitted"],
                          admitted["admission"]["selected"]), (2, 2, 1))
        self.assertEqual(trace._admit(document, request, Path("/tmp"),
                                      selected=2)["admission"]["selected"], 2)
        duplicate = copy.deepcopy(document)
        duplicate["invocations"][1]["invocation"] = 1
        with self.assertRaisesRegex(trace.TraceError, "duplicate"):
            trace._admit(duplicate, request, Path("/tmp"))
        with self.assertRaisesRegex(trace.TraceError, "outside the requested"):
            trace._admit(document, request, Path("/tmp"), selected=99)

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
        self.require_process_state()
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
        self.require_process_state()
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
            document = (observation(spec, pid=target_pid)
                        if outcome != "launch-failed" else {"status": "launch-failed"})
            if outcome == "missing":
                document.pop("pid", None)
            Path(spec["out"]).write_text(json.dumps(document))
            if outcome == "captured":
                pid_path.write_text(str(target_pid))
            return subprocess.CompletedProcess(command, 0, "", "")
        return spawn

    def test_acquisition_lifecycle(self):
        self.require_process_state()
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

    def observe(self, binding, *, memory=(), mode="gl", candidate=None):
        return trace.observe(
            binding, "GfxSetConstantBuffer", "0x15ec36a", registers=["rdi"],
            memory=list(memory), mode=mode, candidate=candidate)

    def envelope(self):
        root = support.scratch(self).resolve()
        exe, lib = root / "eu4", root / "lib.dylib"
        exe.write_bytes(b"pinned")
        lib.write_bytes(b"library")
        records = {name: {"path": str(path), "sha256": trace.sha256_file(path)}
                   for name, path in (("exe", exe), ("lib", lib))}
        operator, target, primary, alternate, display, lease, automation = (
            support.operator_fixture(root, records["exe"], records["lib"]))
        return root, exe, operator, target, primary, alternate, display, automation

    def test_the_envelope_refuses_before_any_launch(self):
        root, _exe, operator, target, _primary, alternate, display, automation = (
            self.envelope())
        evidence = support.scratch(self, prefix="trace-evidence-",
                                   base=support.REPO_ROOT / ".build").resolve()
        (evidence / "research").mkdir()
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()

        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return subprocess.CompletedProcess(command, 1, "", "")
            raise AssertionError("no launch may start")

        with (mock.patch.dict(sys.modules, {"automation": automation}),
              mock.patch.object(trace.original_process, "TARGET", target),
              mock.patch.object(trace.original_process, "DEFAULT_SETTINGS", alternate),
              mock.patch.object(trace.original_process, "_library_uuid", return_value="U"),
              mock.patch.object(trace.artifacts, "evidence_root", return_value=evidence),
              mock.patch.object(trace.original_process.process, "run",
                                side_effect=spawn) as spawned):
            display.find_display.return_value = SimpleNamespace(
                main=True, hidpi=False, width=1920, height=1200,
                pixel_width=1920, pixel_height=1200, name="Primary",
                display_id=1, origin_x=0, origin_y=0)
            with self.assertRaisesRegex(trace.TraceError, "background display"):
                self.observe(operator)
            spawned.assert_not_called()

_descriptor = bytearray(0x28)
_descriptor[0x00] = 1
_descriptor[0x04:0x08] = (1).to_bytes(4, "little")
_descriptor[0x08:0x0C] = (3).to_bytes(4, "little")
_descriptor[0x0C] = 1
_descriptor[0x10:0x14] = (0xFF).to_bytes(4, "little")
_descriptor[0x14:0x18] = (0x0F).to_bytes(4, "little")
_descriptor[0x18:0x1C] = (1).to_bytes(4, "little")
_descriptor[0x1C:0x20] = (7).to_bytes(4, "little")
_descriptor[0x20:0x24] = (3).to_bytes(4, "little")
_descriptor[0x24:0x28] = (5).to_bytes(4, "little")
DESCRIPTOR = bytes(_descriptor)
DESCRIPTOR_ADDRESS = 0x7FFFE0001200
OBJECT_ADDRESS = 0x7F0000001000
REPLACEMENT = "eu4_gl_live_create_depth_stencil_state"
METAL_REPLACEMENT = "eu4_metal_live_create_depth_stencil_state"
MODULE_UUID = "058C1D58-6688-327C-893B-397CD6993BAE"


def depth_effect(descriptor: bytes) -> bytes:
    """The verified original effect for one descriptor, as the CPU contract."""
    effect = bytearray(0x4C)
    effect[0x24:0x4C] = descriptor
    effect[0x00] = descriptor[0x00]
    effect[0x01] = 1 if int.from_bytes(descriptor[0x04:0x08], "little") == 1 else 0
    effect[0x04:0x08] = (0x200 + int.from_bytes(descriptor[0x08:0x0C], "little")).to_bytes(4, "little")
    effect[0x08] = descriptor[0x0C]
    effect[0x0C:0x10] = descriptor[0x10:0x14]
    effect[0x10:0x14] = descriptor[0x14:0x18]
    effect[0x14:0x18] = (0x200 + int.from_bytes(descriptor[0x24:0x28], "little")).to_bytes(4, "little")
    for target, source in ((0x18, 0x18), (0x1C, 0x1C), (0x20, 0x20)):
        op = int.from_bytes(descriptor[source:source + 4], "little")
        table = (0, 1, 0x8507, 0x8508, 0x150A, 0x1E02, 0x1E03)
        effect[target:target + 4] = (table[op - 1] if 1 <= op <= 7 else 0x1E00).to_bytes(4, "little")
    return bytes(effect)


def simulated_observation(spec: dict, *, effect_offset: int | None = None,
                          entry_padding: int = 0x90, null_return: bool = False,
                          omit_object: bool = False, pid: int = 51515) -> dict:
    """The observation the maintained LLDB script would produce for a request."""
    image_base = 0x100000000
    entry = image_base + int(spec["rva"], 16)
    effect = bytearray(depth_effect(DESCRIPTOR))
    if effect_offset is not None:
        effect[effect_offset] ^= 0x01
    object_address = 0 if null_return else OBJECT_ADDRESS
    record = {"function": {"declared": spec["function"],
                           "entry_rva": spec["rva"], "frame_pc": entry,
                           "symbol_name": spec["function"]}}
    if isinstance(spec.get("replacement"), dict):
        load, offset = 0x7FFF00000000, 0x1000
        replacement_pc = load + offset
        relay = image_base + 0x02000000
        encoded = b"\xe9" + (relay - (entry + 5)).to_bytes(4, "little", signed=True)
        encoded += bytes([entry_padding])
        record["function"].update(frame_pc=replacement_pc,
                                  symbol_name=spec["replacement"]["symbol"])
        record["module"] = {"path": spec["library"]["path"],
                            "uuid": spec["replacement"]["uuid"],
                            "load_address": load, "symbol_offset": offset}
        record["dispatch"] = {
            "entry_bytes": encoded.hex(),
            "relay_bytes": (b"\xff\x25\x00\x00\x00\x00"
                            + replacement_pc.to_bytes(8, "little")).hex(),
            "hops": [entry, relay, replacement_pc],
            "target": replacement_pc}
    record.update({
        "invocation": 1, "thread_id": 7, "return_thread_id": 7,
        "returned": True, "return_address": image_base + 0x149AED6,
        "return_pc": image_base + 0x149AED6,
        "entry_rsp": 0x700000000, "exit_rsp": 0x700000008,
        "registers": {"entry": {"rdi": 0x101DE4000, "rsi": DESCRIPTOR_ADDRESS,
                                "rax": 0},
                      "exit": {"rdi": 0, "rsi": DESCRIPTOR_ADDRESS,
                               "rax": object_address}},
        "memory": {
            "entry": {"description": {"address": DESCRIPTOR_ADDRESS,
                                      "bytes": DESCRIPTOR.hex()}},
            "exit": {"description": {"address": DESCRIPTOR_ADDRESS,
                                     "bytes": DESCRIPTOR.hex()},
                     "object": {"address": object_address,
                                "bytes": (None if null_return or omit_object
                                          else bytes(effect).hex())}}},
        "loaded_libraries": {
            "placement": {"path": spec["display"]["placement_library"],
                          "valid": True, "load_address": 0x1000,
                          "uuid": spec["display"]["placement_library_uuid"]},
            "isolation": {"path": spec["display"]["isolation_library"],
                          "valid": True, "load_address": 0x2000,
                          "uuid": spec["display"]["isolation_library_uuid"]}},
        "window_observation": {"pid": pid, "ok": True, "on_display": True,
                               "frontmost_is_target": False, "frontmost_pid": 1,
                               "windows": [{"owner_pid": 7, "onscreen": True,
                                            "on_display": True,
                                            "bounds": [1755, 28, 1728, 1117]}]},
    })
    return {"schema": "native-function-observation/v3",
            "evidence_tier": ("authentic-candidate" if "replacement" in spec
                              else "authentic-original"),
            "status": "captured", "pid": pid, "killed": True,
            "image_base": image_base,
            "launch": {"executable": spec["exe"], "environment": {}},
            "invocations": [record]}


def produce(testcase, *, mode: str, effect_offset: int | None = None,
            entry_padding: int = 0x90, evidence=None, null_return: bool = False,
            omit_object: bool = False, patch=None, operator_patch=None,
            write_pid: bool = True, role: str | None = None,
            function: str = "_GfxCreateDepthStencilState",
            rva: str = "0x15e9d61", replacement: str | None = None,
            omit_report: bool = False, report_update=None,
            malformed_observation: bool = False, request_tamper: bool = False,
            run_timeout: bool = False, lldb_returncode: int = 0,
            debuggee_state: str | None = None, count: int = 1,
            prepared_association: Path | None = None):
    """Run the real acquisition producer and return the admitted reference.

    Only the external OS boundary is simulated: the LLDB subprocess and the
    display/lease procedure. Request construction, artifact admission, the
    process owner, the lifecycle and restoration receipts, retention and
    admission are the maintained implementation.
    """
    root = support.scratch(testcase, prefix="trace-producer-",
                           base=support.REPO_ROOT / ".build").resolve()
    evidence = Path(evidence) if evidence else root / "evidence"
    (evidence / "research").mkdir(parents=True, exist_ok=True)
    exe, lib = root / "eu4", root / "lib.dylib"
    exe.write_bytes(b"pinned")
    lib.write_bytes(b"library")
    records = {name: {"path": str(path), "sha256": trace.sha256_file(path)}
               for name, path in (("exe", exe), ("lib", lib))}
    operator, target, _primary, alternate, display, lease, automation = (
        support.operator_fixture(root, records["exe"], records["lib"]))
    (evidence / "target.json").write_bytes(target.read_bytes())
    if operator_patch:
        operator.update(operator_patch)
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    workspace = Path(operator["workspace"])
    build = workspace / ".build"
    build.mkdir(parents=True, exist_ok=True)
    fixture = build / ("libeu4-metal-live.dylib" if mode == "metal-live"
                       else "libeu4-gl-live.dylib")
    fixture.write_bytes(b"reconstructed")
    candidate = {"path": str(fixture), "root": str(build),
                 "workspace": str(workspace),
                 "role": role or ("metal" if mode == "metal-live" else "gl"),
                 "symbol": (replacement or (METAL_REPLACEMENT if mode == "metal-live"
                                            else REPLACEMENT))}

    def spawn(command, **options):
        if Path(command[0]).name != "lldb":
            return subprocess.CompletedProcess(command, 1, "", "")
        spec = json.loads(Path(options["env"]["EU4_TRACE_SPEC"]).read_text())
        if "metal" in spec:
            from tests.test_live import _clean_report
            config_path = Path(spec["environment"]["EU4_METAL_LIVE_CONFIG"])
            config = json.loads(config_path.read_text())
            if not omit_report:
                report = _clean_report(
                    status="initialized", boundary_kind=None,
                    boundary_disposition=None, boundary=None, boundary_rva=None,
                    request_sha256=trace.sha256_file(config_path),
                    executable_sha256=spec["executable_sha256"],
                    library_sha256=spec["library"]["sha256"], pid=dead.pid)
                if report_update is not None:
                    report_update(report)
                Path(config["report_path"]).write_text(json.dumps(report))
        if malformed_observation:
            Path(spec["out"]).write_text("{")
        else:
            document = simulated_observation(
                spec, effect_offset=effect_offset, entry_padding=entry_padding,
                null_return=null_return, omit_object=omit_object, pid=dead.pid)
            if debuggee_state is not None:
                document["debuggee_state"] = debuggee_state
            Path(spec["out"]).write_text(json.dumps(document))
        if write_pid:
            Path(spec["out"]).with_name("game.pid").write_text(str(dead.pid))
        if request_tamper:
            tail = Path(spec["out"]).with_name("request.json")
            tail.write_text(tail.read_text() + " ")
        if run_timeout:
            raise TimeoutError("test LLDB timeout")
        return subprocess.CompletedProcess(command, lldb_returncode, "", "")

    with (mock.patch.dict(sys.modules, {"automation": automation}),
          mock.patch.object(trace.original_process, "TARGET", target),
          mock.patch.object(trace.original_process, "DEFAULT_SETTINGS", alternate),
          mock.patch.object(trace.original_process, "_library_uuid",
                            return_value=MODULE_UUID),
          mock.patch.object(trace.original_process.process, "run", side_effect=spawn),
          mock.patch.object(trace.artifacts, "verify_dependencies"),
          mock.patch.object(trace, "TARGET", target),
          mock.patch.object(trace.artifacts, "evidence_root", return_value=evidence),
          mock.patch.object(trace, "evidence_root", return_value=evidence),
          patch or contextlib.nullcontext()):
        return trace.observe(
            operator, function, rva,
            registers=["rdi", "rsi", "rax"],
            memory=[{"name": "description", "source": "rsi", "offset": 0,
                     "size": 0x28, "indirection": False, "phase": "both"},
                    {"name": "object", "source": "rax", "offset": 0,
                     "size": 0x4C, "indirection": False, "phase": "exit"}],
            mode=mode, candidate=(candidate if mode != "gl" else None), count=count,
            prepared_association=prepared_association)


def _acquisition(value) -> Path:
    return Path(value["acquisition"]) if isinstance(value, dict) else Path(value)


def compare_acquisitions(original, candidate, evidence: Path) -> dict:
    """Compare two produced acquisitions through the trusted admission."""
    from validation import function_compare as fc

    request = json.loads((_acquisition(original) / "native/request.json").read_text())
    target = Path(evidence) / "target.json"
    target.write_text(json.dumps({"sha256": request["executable_sha256"],
        "text_rva": {"start": "0x0", "end": "0x100000000"}}))
    with mock.patch.object(trace, "evidence_root", return_value=evidence), \
            mock.patch.object(trace, "TARGET", target), \
            mock.patch.object(trace.original_process, "_library_uuid",
                              return_value=MODULE_UUID):
        return fc.compare_retained(str(_acquisition(original)),
                                   str(_acquisition(candidate)))


class ProducerVerifierTests(unittest.TestCase):
    """The real producer's retained output is admitted and compared."""

    def evidence(self):
        return support.scratch(self, prefix="trace-evidence-",
                               base=support.REPO_ROOT / ".build").resolve()

    def pair(self, **candidate):
        evidence = self.evidence()
        return (evidence, produce(self, mode="gl", evidence=evidence),
                produce(self, mode="gl-live", evidence=evidence, **candidate))

    def test_metal_configuration_and_report_controls(self):
        blocking = {
            "wrong report pid": lambda report: report.update(pid=7),
            "prohibited gl": lambda report: report.update(prohibited_gl_count=1),
            "missing gl counter": lambda report: report.pop("gl_trap_count"),
            "malformed prohibited counter": lambda report: report.update(
                prohibited_gl_count="0"),
            "contradictory terminal state": lambda report: report.update(
                status="shutdown", shutdown_entered=True, shutdown_completed=False),
            "failed execution": lambda report: report.update(status="failed", terminal_failure=True),
            "execution failure boundary": lambda report: report.update(boundary_kind="execution_failed"),
            "missing status": lambda report: report.pop("status"),
            "unverified executable identity": lambda report: report.update(
                executable_identity_verified=False),
            "shutdown failure boundary": lambda report: report.update(
                status="shutdown", shutdown_entered=True, shutdown_completed=True,
                boundary_kind="execution_failed"),
            "guard execution disposition": lambda report: report.update(
                status="stopped", boundary_kind="expected_unsupported_engine_boundary",
                boundary_disposition="execution_failed", boundary="_GfxSetPrimitiveType"),
            "shutdown active context": lambda report: report.update(status="shutdown", shutdown_entered=True, shutdown_completed=True),
            "initialized execution disposition": lambda report: report.update(boundary_disposition="execution_failed"),
            "stopped completed shutdown": lambda report: report.update(
                status="stopped", boundary_kind="expected_unsupported_engine_boundary",
                boundary_disposition="expected_unsupported_engine_boundary",
                boundary="_GfxSetPrimitiveType", shutdown_entered=True, shutdown_completed=True),
            "malformed status": lambda report: report.update(status=["initialized"]),
            "missing shutdown flags": lambda report: (report.pop("shutdown_entered"), report.pop("shutdown_completed")),
            "malformed shutdown flags": lambda report: report.update(shutdown_entered=0, shutdown_completed="false"),
        }
        evidence = self.evidence()
        original = produce(self, mode="gl", evidence=evidence)
        for name, mutate in blocking.items():
            with self.subTest(case=name):
                produced = produce(self, mode="metal-live", evidence=evidence)
                _rewrite_retained(Path(produced["acquisition"]), "metal-report.json",
                                  "metal_report_sha256", mutate)
                result = compare_acquisitions(original, produced, evidence)
                self.assertIn(result["disposition"], ("incomplete", "unsupported"), result)
        produced = produce(self, mode="metal-live", evidence=evidence)
        (Path(produced["acquisition"]) / "metal-live-config.json").write_text("{}\n")
        result = compare_acquisitions(original, produced, evidence)
        self.assertEqual(result["disposition"], "incomplete", result)

    def test_missing_metal_report_is_a_structured_scientific_result(self):
        evidence = self.evidence()
        result = produce(self, mode="metal-live", evidence=evidence, omit_report=True)
        self.assertFalse(result["ok"])
        self.assertTrue(result["acquisition"])
        self.assertTrue(any("Metal report" in problem
                            for problem in result["scientific"]["problems"]), result)
        root = Path(result["acquisition"])
        self.assertTrue((root / "acquisition.json").is_file())
        self.assertTrue((root / "native/observation.json").is_file())
        with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                self.assertRaisesRegex(trace.TraceError, "Metal report"):
            trace.admit_acquisition(root)

    def test_malformed_observation_is_a_structured_negative_result(self):
        evidence = self.evidence()
        result = produce(self, mode="gl", evidence=evidence,
                         malformed_observation=True)
        self.assertFalse(result["ok"])
        self.assertTrue(result["acquisition"])
        self.assertTrue(any("observation" in problem
                            for problem in result["scientific"]["problems"]), result)
        root = Path(result["acquisition"])
        self.assertTrue((root / "native/observation.json").is_file())
        self.assertTrue((root / "acquisition.json").is_file())

    def test_partial_invocation_sequence_is_incomplete(self):
        result = produce(self, mode="gl", count=2)
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["scientific"]["status"], "incomplete")
        self.assertEqual(result["status"], "incomplete")
        self.assertIn("incomplete", " ".join(result["scientific"]["problems"]))
        self.assertTrue(Path(result["acquisition"]).is_dir())

    def test_new_metal_boundary_is_admitted_with_diagnostics(self):
        evidence = self.evidence()
        def update(report):
            report.update(
                status="stopped", boundary_kind="expected_unsupported_engine_boundary",
                boundary="_GfxNewBoundary", boundary_rva="0x15ed123",
                boundary_disposition="expected_unsupported_engine_boundary")
        produced = produce(self, mode="metal-live", evidence=evidence,
                           report_update=update)
        self.assertTrue(produced["ok"], produced)
        self.assertFalse(produced["scientific"]["problems"], produced)
        self.assertEqual(produced["scientific"]["metal"]["boundary"],
                         "_GfxNewBoundary")
        original = produce(self, mode="gl", evidence=evidence)
        self.assertEqual(compare_acquisitions(original, produced, evidence)
                         ["disposition"], "exact")

    def test_trace_summary_is_bounded_with_full_evidence_retained(self):
        huge = {"entry": {"big": {"address": 1, "bytes": "00" * (1 << 20)}},
                "exit": {"big": {"address": 1, "bytes": "00" * (1 << 20)}}}
        report = {
            "ok": True, "mode": "gl", "request": {
                "function": "f", "rva": "0x15ec36a", "registers": ["rdi"],
                "memory": [{"name": "big", "source": "rsi", "offset": 0,
                            "size": 1 << 20, "indirection": False, "phase": "both"}]},
            "operational": {"ok": True, "problems": [], "process_outcome": "exited"},
            "scientific": {"status": "observed", "problems": [], "diagnostics": []},
            "admitted": {"status": "observed", "evidence_tier": "authentic-original",
                         "memory": huge, "invocations": [{"huge": "x" * (1 << 20)}]},
        }
        summary = trace._public_summary(report, Path("/tmp/acq"), "gl",
                                        report["request"])
        serialized = json.dumps(summary)
        self.assertLess(len(serialized), 512000)
        self.assertNotIn("invocations", summary["observation"])
        self.assertEqual(summary["observation"]["memory_regions"], ["big"])

    def test_candidate_observation_scope_is_explicit_not_milestone_bound(self):
        evidence = self.evidence()
        with self.assertRaisesRegex(trace.TraceError, "metal candidate"):
            produce(self, mode="metal-live", evidence=evidence, role="gl")
        with self.assertRaisesRegex(trace.TraceError, "gl candidate"):
            produce(self, mode="gl-live", evidence=evidence, role="metal")
        original = produce(self, mode="gl", evidence=evidence,
                           function="_GfxCreateDepthStencilState", rva="0x15e9d61")
        candidate = produce(
            self, mode="metal-live", evidence=evidence,
            function="_GfxCreateDepthStencilState", rva="0x15e9d61",
            replacement="eu4_metal_live_another_member")
        self.assertEqual(candidate["status"], "observed")
        self.assertEqual(compare_acquisitions(original, candidate, evidence)["disposition"], "exact")
        evidence = self.evidence()
        with self.assertRaisesRegex(trace.TraceError, "replacement export name"):
            produce(self, mode="metal-live", evidence=evidence,
                    replacement="bad symbol")
        with self.assertRaisesRegex(trace.TraceError, "replacement export name"):
            produce(self, mode="gl-live", evidence=evidence,
                    replacement="bad symbol")

    def test_metal_cold_admission_enforces_scope_and_request_shape(self):
        for name, mutate in (
                ("missing environment", lambda request: request.pop("environment")),
                ("missing library", lambda request: request.pop("library")),
                ("malformed configuration", lambda request: request.update(
                    metal="not-an-object"))):
            with self.subTest(case=name):
                evidence = self.evidence()
                produced = produce(self, mode="metal-live", evidence=evidence)
                root = Path(produced["acquisition"])
                request_path = root / "native/request.json"
                request = json.loads(request_path.read_text())
                mutate(request)
                request_path.write_text(json.dumps(request))
                record = json.loads((root / "acquisition.json").read_text())
                record["request_sha256"] = trace.sha256_bytes(request_path.read_bytes())
                (root / "acquisition.json").write_text(json.dumps(record))
                with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                        self.assertRaisesRegex(trace.TraceError, "Metal|M request"):
                    trace.admit_acquisition(root)

    def test_produced_acquisitions_compose(self):
        evidence, original, candidate = self.pair()
        result = compare_acquisitions(original, candidate, evidence)
        self.assertEqual(result["disposition"], "exact", result)
        self.assertEqual(result["identity"]["comparator_source"]["workspace"],
                         str(support.REPO_ROOT))
        root = Path(candidate["acquisition"])
        submitted = json.loads((root / "submitted-request.json").read_text())
        Path(submitted["library"]["path"]).write_bytes(b"rebuilt-after-admission")
        self.assertEqual(compare_acquisitions(original, candidate, evidence)["disposition"], "exact")
        metal = produce(self, mode="metal-live", evidence=evidence)
        self.assertEqual([compare_acquisitions(reference, metal, evidence)
                          ["disposition"] for reference in (original, candidate)],
                         ["exact", "exact"])

    def test_effect_dispositions(self):
        cases = (
            ({"effect_offset": 0x04}, "divergent", "0x4"),
            ({"null_return": True}, "divergent", "return status"),
            ({"omit_object": True}, "incomplete", "object"),
        )
        for candidate, disposition, finding in cases:
            with self.subTest(case=finding):
                evidence, original, produced = self.pair(**candidate)
                result = compare_acquisitions(original, produced, evidence)
                self.assertEqual(result["disposition"], disposition, result)
                self.assertTrue(any(finding in item for item in result["findings"]),
                                result)
                metal = produce(self, mode="metal-live", evidence=evidence,
                                **candidate)
                metal_result = compare_acquisitions(original, metal, evidence)
                self.assertEqual(metal_result["disposition"], disposition,
                                 metal_result)
                self.assertTrue(any(finding in item for item
                                    in metal_result["findings"]), metal_result)

    def test_a_candidate_created_directory_is_not_trusted(self):
        evidence, original, candidate = self.pair()
        forged = support.scratch(self) / "forged"
        shutil.copytree(Path(original["acquisition"]), forged)
        result = compare_acquisitions(forged, candidate, evidence)
        self.assertEqual(result["disposition"], "incomplete", result)

    def test_negative_mutations_of_the_produced_acquisition(self):
        mutations = {
            "missing lifecycle receipt": lambda root, _record: (
                (root / "native/lifecycle.json").unlink()),
            "altered restoration receipt": lambda root, _record: (
                (root / "display-restoration.json").write_text(json.dumps(
                    {"restored": False, "primary": {}, "alternate": {}}))),
            "incorrect dispatch bytes": lambda root, _record: mutate_dispatch(root),
        }
        for name, mutate in mutations.items():
            with self.subTest(case=name):
                evidence, original, candidate = self.pair()
                root = Path(candidate["acquisition"])
                mutate(root, None)
                result = compare_acquisitions(original, candidate, evidence)
                self.assertNotIn(result["disposition"], ("exact", "divergent"), result)

    def test_retained_process_and_execution_identity_controls(self):
        self.assertFalse(trace._settled({"cleanup": "malformed"}))
        cases = (
            ("window", "native/observation.json", "observation_sha256",
             lambda d: d["invocations"][0]["window_observation"].update(pid=1),
             ("gl", "gl-live", "metal-live"), False, "window observation"),
            ("lifecycle", "native/lifecycle.json", "lifecycle_sha256",
             lambda d: d.update(pid=1), ("gl",), False, "disagree on the process"),
            ("crash", "native/observation.json", "observation_sha256",
             lambda d: d.update(debuggee_state="crashed"), ("gl",), False,
             "disagree on debuggee_state"),
            ("exit", "native/observation.json", "observation_sha256",
             lambda d: d.update(debuggee_exit_status=5), ("gl",), False,
             "disagree on debuggee_exit_status"),
            ("no lldb", "native/lifecycle.json", "lifecycle_sha256",
             lambda d: d.pop("lldb_return_code"), ("gl",), True, "LLDB return code"),
        )
        for name, relative, field, mutate, modes, operational, reason in cases:
            for mode in modes:
                with self.subTest(case=name, route=mode):
                    evidence = self.evidence()
                    result = produce(self, mode=mode, evidence=evidence)
                    root = Path(result["acquisition"])
                    self.assertTrue(_cold_report(evidence, root)["ok"])
                    _rewrite_retained(root, relative, field, mutate)
                    cold = _cold_report(evidence, root)
                    self.assertFalse(cold["ok"], cold)
                    self.assertEqual(cold["operational"]["ok"], operational)
                    self.assertIn(reason, " ".join(
                        cold["operational"]["problems"] + cold["scientific"]["problems"]))
                    if mode == "gl":
                        comparison = compare_acquisitions(
                            result, produce(self, mode="gl-live", evidence=evidence),
                            evidence)
                    else:
                        comparison = compare_acquisitions(
                            produce(self, mode="gl", evidence=evidence), result, evidence)
                    self.assertNotEqual(comparison["disposition"], "exact")

    def test_invalid_prepared_association_is_refused_and_cleaned(self):
        for name, mutate in (
                ("altered", lambda root: (root / "program-0/shared.metal").write_bytes(
                    b"// altered\n")),
                ("missing", lambda root: (root / "association.json").unlink())):
            with self.subTest(case=name):
                evidence = self.evidence()
                researched = evidence / "research"
                association = support.prepared_association(
                    researched / "association", researched / "observation", shared=True)
                mutate(association)
                before = set(researched.iterdir())
                with self.assertRaisesRegex(trace.TraceError, "association|prepared"):
                    produce(self, mode="metal-live", evidence=evidence,
                            prepared_association=association)
                self.assertEqual(set(researched.iterdir()), before)
        for error in (trace.capture.CaptureError("association refused"),
                      OSError("read failed")):
            for restore_failure in (False, True):
                with self.subTest(error=type(error).__name__,
                                  restore_failure=restore_failure):
                    evidence = self.evidence()
                    researched = evidence / "research"
                    association = support.prepared_association(
                        researched / "association", researched / "observation", shared=True)
                    before = set(researched.iterdir())
                    patches = [mock.patch.object(trace.capture, "prepared_association",
                                                 side_effect=error)]
                    if restore_failure:
                        patches.append(mock.patch.object(trace.live_session, "sha256_file",
                                                         return_value="0" * 64))
                    with contextlib.ExitStack() as stack:
                        for patch in patches:
                            stack.enter_context(patch)
                        if restore_failure:
                            result = produce(self, mode="metal-live", evidence=evidence,
                                             prepared_association=association)
                        else:
                            with self.assertRaisesRegex(trace.TraceError, str(error)):
                                produce(self, mode="metal-live", evidence=evidence,
                                        prepared_association=association)
                    if restore_failure:
                        retained = set(researched.iterdir()) - before
                        self.assertEqual(len(retained), 1)
                        self.assertEqual(Path(result["acquisition"]), next(iter(retained)))
                        self.assertTrue(
                            (Path(result["acquisition"]) / "display-restoration.json").is_file())
                        self.assertFalse(result["operational"]["ok"])
                        self.assertIn(str(error), " ".join(result["operational"]["problems"]))
                        self.assertIn("restoration", " ".join(result["operational"]["problems"]))
                    else:
                        self.assertEqual(set(researched.iterdir()), before)

        evidence = self.evidence()
        real_write = Path.write_text
        def fail_restoration(path, *args, **kwargs):
            if path.name == "display-restoration.json":
                raise OSError("restoration record failed")
            return real_write(path, *args, **kwargs)
        with mock.patch.object(Path, "write_text", fail_restoration):
            result = produce(self, mode="gl", evidence=evidence)
        self.assertFalse(result["ok"])
        self.assertFalse(result["operational"]["ok"])
        self.assertTrue(Path(result["acquisition"]).is_dir())
        self.assertIn("restoration record failed",
                      " ".join(result["operational"]["problems"]))

    def test_the_session_bounds_the_experiment(self):
        deadline = time.time() + 20
        evidence = self.evidence()
        observation = produce(self, mode="gl", evidence=evidence,
                              operator_patch={"deadline": deadline})
        acquisition = Path(observation["acquisition"])
        lifecycle = json.loads((acquisition / "native/lifecycle.json").read_text())
        self.assertLessEqual(lifecycle["deadline_s"], 21)
        request = json.loads((acquisition / "native/request.json").read_text())
        self.assertEqual(request["timeout"], 30,
                         "the request records the configured launch limit")
        from tools import live_session
        now = time.monotonic()
        remaining, converted = live_session.budget(time.time() + 20, 120)
        self.assertTrue(19 <= remaining <= 20.5 and now + 19 <= converted <= now + 21)
        self.assertLess(live_session.budget(time.time() - 5, 120)[0], 0)

    def test_a_closed_session_is_refused_before_preparation(self):
        evidence = self.evidence()
        researched = evidence / "research"
        researched.mkdir(parents=True, exist_ok=True)
        with self.assertRaisesRegex(trace.TraceError, "closed"):
            produce(self, mode="gl", evidence=evidence,
                    operator_patch={"deadline": time.time() + 5})
        self.assertEqual(list(researched.iterdir()), [])

    def test_failed_execution_with_cleanup_is_structured(self):
        evidence = self.evidence()
        result = produce(self, mode="gl", evidence=evidence, run_timeout=True)
        self.assertFalse(result["ok"])
        self.assertTrue(result["operational"]["ok"], result)
        self.assertEqual(result["operational"]["execution_outcome"], "timed_out")
        self.assertTrue(any("exceeded" in problem
                            for problem in result["scientific"]["problems"]), result)
        self.assertTrue(Path(result["acquisition"]).is_dir())

    def test_lldb_nonzero_and_debuggee_crash_are_failed_experiments(self):
        evidence = self.evidence()
        failed = produce(self, mode="gl", evidence=evidence, lldb_returncode=1)
        self.assertEqual((failed["ok"], failed["operational"]["execution_outcome"]),
                         (False, "failed"))
        self.assertTrue(any("LLDB exited" in problem
                            for problem in failed["scientific"]["problems"]), failed)
        crashed = produce(self, mode="gl", evidence=evidence, debuggee_state="crashed")
        self.assertEqual((crashed["ok"], crashed["operational"]["execution_outcome"]),
                         (False, "crashed"))
        self.assertTrue(any("crashed" in problem
                            for problem in crashed["scientific"]["problems"]), crashed)
        self.assertTrue((Path(crashed["acquisition"]) / "native/observation.json").is_file())

    def test_altered_effective_original_request_is_operational(self):
        evidence = self.evidence()
        result = produce(self, mode="gl", evidence=evidence, request_tamper=True)
        self.assertFalse(result["ok"])
        self.assertFalse(result["operational"]["ok"], result)
        self.assertTrue(any("request" in problem
                            for problem in result["operational"]["problems"]), result)
        self.assertTrue(Path(result["acquisition"]).is_dir())

    def test_unknown_settlement_preserves_evidence(self):
        cases = (
            ("missing receipt, pid retained", None, True),
            ("missing receipt, no pid", None, False),
            ("incomplete receipt", {}, True),
            ("contradictory receipt", {"launch_possible": True,
                                       "launch_failed": True}, True),
            ("unverified pre-launch", {"launch_possible": False,
                                       "launch_failed": True, "pid": 7}, True),
        )
        for label, document, write_pid in cases:
            with self.subTest(case=label):
                evidence = self.evidence()
                researched = evidence / "research"
                researched.mkdir(parents=True, exist_ok=True)
                result = produce(self, mode="gl", evidence=evidence,
                                 write_pid=write_pid,
                                 patch=mock.patch.object(trace, "_document",
                                                         return_value=document))
                self.assertFalse(result["ok"])
                self.assertFalse(result["operational"]["ok"])
                retained = list(researched.iterdir())
                self.assertEqual(len(retained), 1)
                self.assertEqual(Path(result["acquisition"]), retained[0])
                record = json.loads((retained[0] / "acquisition.json").read_text())
                self.assertNotIn("observation_sha256", record)
                restore = json.loads(
                    (retained[0] / "display-restoration.json").read_text())
                self.assertIs(restore["restored"], False)
                with mock.patch.object(trace, "evidence_root", return_value=evidence):
                    cold = trace.acquisition_report(retained[0])
                self.assertFalse(cold["ok"])
                self.assertFalse(cold["operational"]["ok"])
    def test_a_pre_launch_failure_retains_nothing(self):
        evidence = self.evidence()
        researched = evidence / "research"
        researched.mkdir(parents=True, exist_ok=True)
        with self.assertRaises(trace.TraceError):
            produce(
                self, mode="gl-live", evidence=evidence,
                patch=mock.patch.object(
                    trace.artifacts, "verify_dependencies",
                    side_effect=trace.artifacts.Refused("unadmitted dependency")))
        self.assertEqual(list(researched.iterdir()), [])

    def test_post_launch_failure_preserves_the_acquisition(self):
        evidence = self.evidence()
        cleaned = {"started": True, "identity_known": True, "terminated": False,
                   "reaped": False, "state": "alive", "reason": "unestablished"}
        result = produce(self, mode="gl", evidence=evidence,
                         patch=mock.patch.object(trace.original_process, "_stop_game",
                                                 return_value=cleaned))
        self.assertFalse(result["ok"])
        self.assertFalse(result["operational"]["ok"])
        retained = list((evidence / "research").iterdir())
        self.assertEqual(len(retained), 1)
        self.assertEqual(Path(result["acquisition"]), retained[0])
        record = json.loads((retained[0] / "acquisition.json").read_text())
        self.assertTrue("lifecycle_sha256" in record and "observation_sha256" not in record)



def _cold_report(evidence: Path, root: Path) -> dict:
    with (mock.patch.object(trace, "evidence_root", return_value=evidence),
          mock.patch.object(trace, "TARGET", evidence / "target.json"),
          mock.patch.object(trace.original_process, "_library_uuid",
                            return_value=MODULE_UUID)):
        return trace.acquisition_report(root)


def _rewrite_retained(root: Path, relative: str, field: str, mutate) -> None:
    path = root / relative
    document = json.loads(path.read_text())
    mutate(document)
    path.write_text(json.dumps(document))
    record = json.loads((root / "acquisition.json").read_text())
    record[field] = trace.sha256_file(path)
    (root / "acquisition.json").write_text(json.dumps(record))


def mutate_dispatch(root: Path) -> None:
    """One retained entry byte contradicts the observed replacement."""
    path = root / "native/observation.json"
    observation = json.loads(path.read_text())
    dispatch = observation["invocations"][0]["dispatch"]
    dispatch["entry_bytes"] = "e9" + "00" * 4 + "90"
    path.write_text(json.dumps(observation))


class CandidateObservationTests(unittest.TestCase):
    """One admitted invocation of the depth-state contract."""

    def fixture(self):
        root = support.scratch(self)
        artifact = root / "artifacts/libeu4-gl-live.dylib"
        artifact.parent.mkdir()
        artifact.write_bytes(b"reconstructed")
        library = artifact.resolve()
        request = {
            "executable": "/pinned/eu4", "rva": "0x15e9d61",
            "function": "_GfxCreateDepthStencilState",
            "registers": ["rdi", "rsi", "rax"],
            "memory": [{"name": "description", "source": "rsi", "offset": 0,
                        "size": 0x28, "indirection": False, "phase": "both"},
                       {"name": "object", "source": "rax", "offset": 0,
                        "size": 0x4C, "indirection": False, "phase": "exit"}],
            "library": {"path": str(library), "sha256": trace.sha256_file(library)},
            "replacement": {"symbol": REPLACEMENT, "uuid": MODULE_UUID},
            "display": {"placement_library": str(root / "placement.dylib"),
                        "isolation_library": str(root / "isolate.dylib")},
        }
        for role, path in (("placement", root / "placement.dylib"),
                           ("isolation", root / "isolate.dylib")):
            path.write_bytes(role.encode())
            request["display"][f"{role}_library_sha256"] = trace.sha256_file(path)
            request["display"][f"{role}_library_uuid"] = f"{role}-uuid"
        document = simulated_observation({
            "exe": request["executable"], "rva": request["rva"],
            "function": request["function"], "library": request["library"],
            "replacement": request["replacement"], "display": request["display"]})
        document["invocations"][0]["window_observation"] = None
        return request, document, root

    def admit(self, request, document, root):
        with mock.patch.object(trace.original_process, "_library_uuid",
                               return_value=MODULE_UUID):
            return trace._admit(document, request, root)

    def test_admitted_invocation(self):
        request, document, root = self.fixture()
        admitted = self.admit(request, document, root)
        self.assertEqual(admitted["status"], "observed")
        self.assertEqual(admitted["evidence_tier"], "authentic-candidate")
        self.assertEqual(admitted["function"]["symbol_name"], REPLACEMENT)
        Path(request["display"]["placement_library"]).write_bytes(b"changed")
        self.assertEqual(self.admit(request, document, root)["status"], "observed")

    def test_candidate_negative_controls(self):
        cases = {
            "wrong tier": lambda d, r: d.update(evidence_tier="authentic-original"),
            "wrong module": lambda d, r: d["invocations"][0]["module"].update(
                path="/tampered/libeu4-gl-live.dylib"),
            "wrong module identity": lambda d, r: d["invocations"][0]["module"].update(
                uuid="00000000-0000-0000-0000-000000000000"),
            "missing dispatch": lambda d, r: d["invocations"][0].pop("dispatch"),
            "inconsistent dispatch hops": lambda d, r: d["invocations"][0]["dispatch"].update(
                hops=[d["invocations"][0]["dispatch"]["hops"][0], 0x7FFF00002000,
                      0x7FFF00003000]),
            "altered entry bytes": lambda d, r: d["invocations"][0]["dispatch"].update(
                entry_bytes="e900000000" + "00"),
            "unsupported entry opcode": lambda d, r: d["invocations"][0]["dispatch"].update(
                entry_bytes="e8" + d["invocations"][0]["dispatch"]["entry_bytes"][2:]),
            "wrong frame": lambda d, r: d["invocations"][0]["function"].update(
                symbol_name="gfx_create_depth_state"),
            "missing exit object": lambda d, r: d["invocations"][0]["memory"]["exit"].pop("object"),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                request, document, root = self.fixture()
                mutate(document, request)
                with self.assertRaises(trace.TraceError):
                    self.admit(request, document, root)

    def test_a_replaced_artifact_is_refused(self):
        request, document, root = self.fixture()
        (root / "artifacts/libeu4-gl-live.dylib").write_bytes(b"rebuilt")
        with self.assertRaisesRegex(trace.TraceError, "retained candidate"):
            self.admit(request, document, root)

    def test_null_return_is_a_complete_observation(self):
        request, document, root = self.fixture()
        record = document["invocations"][0]
        record["registers"]["exit"]["rax"] = 0
        record["memory"]["exit"]["object"] = {"address": 0, "bytes": None}
        admitted = self.admit(request, document, root)
        self.assertEqual(admitted["status"], "observed")

    def test_original_observation_requires_original_tier(self):
        request, document, root = self.fixture()
        request = {key: value for key, value in request.items()
                   if key not in ("replacement", "library")}
        record = document["invocations"][0]
        record["function"]["frame_pc"] = 0x100000000 + int(request["rva"], 16)
        record["function"]["symbol_name"] = "_GfxCreateDepthStencilState"
        record.pop("module")
        record.pop("dispatch")
        document["evidence_tier"] = "authentic-candidate"
        with self.assertRaisesRegex(trace.TraceError, "original evidence"):
            trace._admit(document, request, root)
        document["evidence_tier"] = "authentic-original"
        self.assertEqual(trace._admit(document, request, root)["status"], "observed")


class LibraryUuidTests(unittest.TestCase):
    """The executing x86-64 UUID is selected from the architecture field."""

    def select(self, output):
        completed = subprocess.CompletedProcess([], 0, output, "")
        with mock.patch.object(original_process.process, "run",
                               return_value=completed):
            return original_process._library_uuid(Path("/tmp/lib.dylib"))

    def test_architecture_selection(self):
        base = "/repo/.build/x86_64/lib.dylib"
        cases = (
            ("thin x86-64", f"UUID: AAAA (x86_64) {base}\n", "AAAA"),
            ("universal, arm64 first",
             f"UUID: BBBB (arm64) {base}\nUUID: AAAA (x86_64) {base}\n", "AAAA"),
            ("x86_64 path, arm64 slice",
             f"UUID: BBBB (arm64) {base}\nUUID: AAAA (x86_64) {base}\n", "AAAA"),
            ("explicitly arm64 only", f"UUID: BBBB (arm64) {base}\n", None),
            ("ambiguous", f"UUID: AAAA (x86_64) {base}\nUUID: CCCC (x86_64) {base}\n",
             None),
            ("architecture omitted", f"UUID: AAAA {base}\n", "AAAA"),
        )
        for label, output, expected in cases:
            with self.subTest(case=label):
                self.assertEqual(self.select(output), expected)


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


class NativeObserverTests(unittest.TestCase):
    """The maintained LLDB observer runs against the native control host.

    This exercises the real debugger contract the authentic session depends on:
    a pending replacement breakpoint that resolves when the inserted module
    loads, the exact symbol entry, the installed-entry dispatch, and an
    exit-phase read of the returned object. It does not observe EU4.
    """

    def observe(self, *, candidate: bool, variant: str = ""):
        if trace.original_process._process_state(os.getpid()) is None:
            self.skipTest("the host process state is unavailable in this environment")
        build = support.build("x86_64")
        host = build / f"eu4-trace-host{variant}"
        fixture = build / f"libeu4-trace-fixture{variant}.dylib"
        display = build / "libeu4-trace-display.dylib"
        if not host.is_file() or not display.is_file() or (candidate and not fixture.is_file()):
            self.skipTest(f"the native trace control is not built in {build}")
        rva = subprocess.run([str(host), "--print-rva"], capture_output=True,
                             text=True, check=True).stdout.strip()
        root = support.scratch(self).resolve()
        out = root / "out"
        settings = root / "settings.txt"
        settings.write_bytes(b"x")
        if candidate:
            (root / "artifacts").mkdir()
            retained = root / "artifacts" / fixture.name
            shutil.copyfile(fixture, retained)
            fixture = retained
        display_record = {
            "placement_library": str(display),
            "placement_library_sha256": trace.sha256_file(display),
            "placement_library_uuid": trace.original_process._library_uuid(display),
            "isolation_library": str(display),
            "isolation_library_sha256": trace.sha256_file(display),
            "isolation_library_uuid": trace.original_process._library_uuid(display),
            "window_probe": None}
        memory = [{"name": "description", "source": "rsi", "offset": 0, "size": 0x28,
                   "indirection": False, "phase": "both"}]
        if candidate:
            memory.append({"name": "object", "source": "rax", "offset": 0,
                           "size": 0x4C, "indirection": False, "phase": "exit"})
        environment = {"DYLD_INSERT_LIBRARIES": (f"{fixture}:{display}" if candidate
                                                 else str(display))}
        request = {"executable": str(host),
                   "executable_sha256": trace.sha256_file(host),
                   "environment": environment, "settings_path": str(settings),
                   "display": display_record,
                   "function": "eu4_trace_fixture_entry", "rva": f"0x{int(rva, 16):x}",
                   "registers": ["rdi", "rsi", "rax"], "memory": memory,
                   "timeout": 90, "invocation": 1, "count": 1}
        if candidate:
            environment["EU4_TRACE_FIXTURE_ACTIVE"] = "1"
            request["library"] = {"path": str(fixture),
                                  "sha256": trace.sha256_file(fixture)}
            request["replacement"] = {
                "symbol": "eu4_trace_fixture_replacement",
                "uuid": trace.original_process._library_uuid(fixture)}
        observation, request, destination = trace.original_process.run(
            trace.SCRIPT, request, exe=host, timeout=90, out=out)
        return observation, request, root

    def test_candidate_observation_is_admitted(self):
        for variant in ("", "-debug"):
            with self.subTest(variant=variant or "release"):
                observation, request, destination = self.observe(
                    candidate=True, variant=variant)
                admitted = trace._admit(observation, request, destination)
                self.assertEqual(admitted["status"], "observed")
                self.assertEqual(admitted["evidence_tier"], "authentic-candidate")
                self.assertEqual(admitted["function"]["symbol_name"],
                                 "eu4_trace_fixture_replacement")
                self.assertEqual(admitted["dispatch"]["target"],
                                 admitted["function"]["frame_pc"])
                self.assertEqual(admitted["module"]["path"], request["library"]["path"])
                self.assertIsNotNone(admitted["memory"]["exit"]["object"]["bytes"])

    def test_original_observation_is_admitted(self):
        observation, request, destination = self.observe(candidate=False)
        admitted = trace._admit(observation, request, destination)
        self.assertEqual(admitted["status"], "observed")
        self.assertEqual(admitted["evidence_tier"], "authentic-original")
        self.assertEqual(admitted["function"]["symbol_name"], "eu4_trace_fixture_entry")
        self.assertEqual(admitted["function"]["frame_pc"] - admitted["image_base"],
                         int(request["rva"], 16))


class SetterTrustedPathTests(unittest.TestCase):
    """Selected-domain, preservation and continuation-admission controls."""

    HANDLE, ELEMENT, HEADER = 0x1000, 0x2000, 0x3000

    @classmethod
    def _regions(cls, exit_phase: bool, identity: int = 3) -> dict:
        master = bytearray(0x10D)
        if exit_phase:
            struct.pack_into("<I", master, 0x00, 4)
            struct.pack_into("<I", master, 0x08, 24)
            struct.pack_into("<Q", master, 0xCC, cls.HEADER)
            struct.pack_into("<I", master, 0xFC, 24)
            master[0x10C] = 1
        return {
            "handle": {"address": cls.HANDLE,
                       "bytes": struct.pack("<Q", cls.HANDLE).hex()},
            "buffer_element": {"address": cls.ELEMENT,
                               "bytes": struct.pack("<Q", cls.HEADER).hex()},
            "buffer_header": {"address": cls.HEADER,
                              "bytes": struct.pack("<III", 24, 4, identity).hex()},
            "master": {"address": cls.HANDLE + 0x64, "bytes": bytes(master).hex()},
        }

    @classmethod
    def _state(cls, mode: str, *, candidate: bool, mutate=None) -> dict:
        identity = 0 if mode == "metal-live" else 3
        observation = {
            "status": "observed",
            "evidence_tier": ("authentic-original" if mode == "gl"
                              else "authentic-candidate"),
            "image_base": 0x100000000, "return_address": 0x100000000 + 0xEDFC83,
            "invocation": 1, "admission": {"complete": True},
            "registers": {"entry": {"rdi": cls.HANDLE, "rsi": 1, "rdx": cls.ELEMENT,
                                    "rcx": 0, "r8": 0, "r9": 0}},
            "memory": {"entry": cls._regions(False, identity),
                       "exit": cls._regions(True, identity)}}
        if mutate:
            mutate(observation)
        symbol = ("eu4_gl_live_set_vertex_buffers" if mode == "gl-live"
                  else "eu4_metal_live_set_vertex_buffers")
        return {"request": {"function": "_GfxSetVertexBuffers", "rva": "0x15ebf41",
                            "executable_sha256": "a" * 64,
                            "replacement": ({"symbol": symbol} if candidate else None)},
                "observation": observation, "record": {"mode": mode}}

    @staticmethod
    def _patch(observation, region: str, offset: int, value: int, size: int = 4):
        data = bytearray(bytes.fromhex(
            observation["memory"]["exit"][region]["bytes"]))
        data[offset:offset + size] = value.to_bytes(size, "little")
        observation["memory"]["exit"][region]["bytes"] = bytes(data).hex()

    def compare(self, original, candidate):
        return fc.compare_set_vertex_buffers(original, candidate)

    def test_candidate_effective_request_selection_is_explicit(self):
        base = {"function": "_GfxCreateDepthStencilState", "rva": "0x15e9d61",
                "replacement": {"symbol": "eu4_gl_live_create_depth_stencil_state"},
                "environment": {"DYLD_INSERT_LIBRARIES": "x"},
                "executable_sha256": "a" * 64,
                "library": {"path": "p", "sha256": "b" * 64}}
        effective = trace._derive_effective(
            base, {"library": {"snapshot_path": "s", "sha256": "b" * 64}})
        self.assertNotIn("EU4_GL_LIVE_SITE", effective["environment"])
        explicit = dict(base, site="chosen_site")
        effective = trace._derive_effective(
            explicit, {"library": {"snapshot_path": "s", "sha256": "b" * 64}})
        self.assertEqual(effective["environment"]["EU4_GL_LIVE_SITE"], "chosen_site")
        self.assertEqual(trace._candidate_problems(
            dict(explicit, site="bad site", mode="gl-live"), "gl-live"),
            ["the installation site selector is malformed"])

    def test_selected_domain_and_preservation(self):
        original = self._state("gl", candidate=False)
        self.assertEqual(self.compare(original, self._state("gl-live", candidate=True))
                         ["disposition"], "exact")
        self.assertEqual(self.compare(original, self._state("metal-live", candidate=True))
                         ["disposition"], "exact")
        cases = (
            (lambda o: self._patch(o, "master", 0x00, 0), "divergent"),
            (lambda o: self._patch(o, "master", 0xCC, 0x9999, 8), "divergent"),
            (lambda o: self._patch(o, "buffer_header", 0x04, 5), "divergent"),
            (lambda o: o["registers"]["entry"].update(rsi=2), "unsupported"),
            (lambda o: [self._patch(o, "master", 0x0C, 0x5000, 8) for _ in (0, 1)],
             "unsupported"))
        for mutate, kind in cases:
            with self.subTest(kind=kind):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(self.compare(original, candidate)["disposition"], kind)

    def test_prepared_association_is_independent_of_setter_identity(self):
        request = {"function": "_GfxOtherEntry", "rva": "0x15ed123",
                   "metal": {"config_path": "/tmp/c", "config_sha256": "b" * 64,
                             "report_path": "/tmp/r"},
                   "environment": {"EU4_METAL_LIVE_CONFIG": "/tmp/c"},
                   "library": {"sha256": "l" * 64},
                   "replacement": {"symbol": "any_replacement"}}
        self.assertEqual(trace._candidate_problems(request, "metal-live"), [])
        request["prepared_programs"] = {"directory": "/d",
                                        "association_sha256": "a" * 64}
        self.assertEqual(trace._candidate_problems(request, "metal-live"), [])
        self.assertTrue(trace._candidate_problems(
            {**request, "mode": "gl-live"}, "gl-live"))
