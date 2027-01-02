"""Bounded native trace request and observation admission.

The live launch is operator-authorized and outside the test suite. These tests
exercise the request validation and result admission with a fake LLDB process.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import threading
from pathlib import Path
import time
import unittest
from unittest import mock

from tests import support
from tools import candidate as artifacts, original_process, research, trace
from validation import function_compare as fc


TARGET = json.loads(trace.TARGET.read_text())
MANIFEST = {"schema": "native-function-observation/v3",
            "status": "observed", "image_base": 0x100000000,
            "returned": True, "caller": "caller",
            "thread_id": 7, "return_thread_id": 7,
            "return_address": 0x100000FF0, "return_pc": 0x100000FF0,
            "entry_rsp": 0x700000000, "exit_rsp": 0x700000008,
            "return_matched": True, "stack_matched": True}


def _loaded_window(spec: dict, pid: int) -> tuple[dict, dict]:
    display = spec.get("display") or {}
    loaded = {
        "placement": {"path": display.get("placement_library"),
                      "valid": True, "load_address": 0x1000,
                      "uuid": display.get("placement_library_uuid") or "placement-uuid"},
        "isolation": {"path": display.get("isolation_library"),
                      "valid": True, "load_address": 0x2000,
                      "uuid": display.get("isolation_library_uuid") or "isolation-uuid"}}
    window = {"pid": pid, "ok": True, "on_display": True,
              "frontmost_is_target": False, "frontmost_pid": 1,
              "display": support.display_observation(display),
              "windows": [
                  {"owner_pid": 7, "onscreen": True, "on_display": True,
                   "bounds": [1755, 28, 1728, 1117]}]}
    return loaded, window


def _pre_window_sample(display: dict, pid: int = 51515, **extra) -> dict:
    return {
        "pid": pid, "ok": False, "on_display": False, "contained": False,
        "geometry": False, "frontmost_is_target": False, "frontmost_pid": 1,
        "window_count": 0, "all_layer_window_count": 0,
        "windows": [], "conflicting_windows": [], "game_window": None,
        "display": support.display_observation(display),
        "checks": {"display": True, "foreground": True,
                   "one_window": False, "containment": False, "geometry": False},
        **extra,
    }


def _observation_record(spec: dict, pid: int, *, registers: dict, memory: dict,
                        function: dict) -> dict:
    loaded, window = _loaded_window(spec, pid)
    base = {key: value for key, value in MANIFEST.items()
            if key not in ("schema", "status", "image_base")}
    return dict(base, invocation=1, registers=registers, memory=memory,
                loaded_libraries=loaded, window_observation=window,
                function=function)


def _observation_envelope(spec: dict, record: dict, *, status: str, pid: int,
                          evidence_tier: str, killed: bool = False) -> dict:
    return dict(MANIFEST, status=status, pid=pid, evidence_tier=evidence_tier,
                killed=killed, launch={"executable": spec["exe"], "environment": {}},
                invocations=[record])


def observation(spec: dict, *, status: str = "observed",
                pid: int = 51515) -> dict:
    rva = int(spec["rva"], 16)
    memory = {
        phase: {record["name"]: {"address": 0x2000,
                                 "bytes": "00" * record["size"]}
                for record in spec["memory"]}
        for phase in ("entry", "exit")}
    registers = {
        phase: {name: 0x2000 for name in spec.get("registers", [])}
        for phase in ("entry", "exit")}
    record = _observation_record(
        spec, pid, registers=registers, memory=memory,
        function={"frame": spec["function"], "entry_rva": spec["rva"],
                  "frame_pc": 0x100000000 + rva})
    return _observation_envelope(spec, record, status=status, pid=pid,
                                 evidence_tier="authentic-original")


def _display_fixture(root: Path, *, uuid: str | None = "U") -> dict:
    placement, isolate = root / "placement.dylib", root / "isolate.dylib"
    placement.write_bytes(b"placement")
    isolate.write_bytes(b"isolate")
    return {"placement_library": str(placement), "isolation_library": str(isolate),
            "placement_library_sha256": trace.sha256_file(placement),
            "isolation_library_sha256": trace.sha256_file(isolate),
            "placement_library_uuid": uuid or "placement-uuid",
            "isolation_library_uuid": uuid or "isolation-uuid",
            "window_probe": str(root / "probe"), "id": "8", "origin": "0,0",
            "size": "1920x1200", "main_display_id": "1",
            "pixel_width": 1920, "pixel_height": 1200}


class TraceRequestTests(unittest.TestCase):
    def require_process_state(self) -> None:
        if trace.original_process._process_state(os.getpid()) is None:
            self.skipTest("the host process state is unavailable in this environment")

    def display_fixture(self) -> dict:
        return _display_fixture(support.scratch(self))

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

    def refuses(self, document, request, *, pattern=None, **options):
        context = (self.assertRaisesRegex(trace.TraceError, pattern)
                   if pattern else self.assertRaises(trace.TraceError))
        with context:
            trace._admit(document, request, Path("/tmp"), **options)

    def test_observation_admission(self):
        request, base = self.admission_fixture()

        document = trace._admit(observation(base), request, Path("/tmp"))
        self.assertEqual(document["status"], "observed")
        duplicate = dict(request, memory=list(request["memory"]) * 2)
        self.refuses(observation(base), duplicate, pattern="duplicate memory")
        malformed = observation(base)
        malformed["invocations"][0]["memory"]["entry"]["context"]["bytes"] = "zz"
        self.refuses(malformed, request, pattern="valid hex")
        for name, mutate in (
                ("schema", lambda item: item.update(schema="native-function-observation/v1")),
                ("function frame", lambda item: item["invocations"][0]["function"].update(frame="other")),
                ("function entry", lambda item: item["invocations"][0]["function"].update(
                    entry_rva="0x15ec36b")),
                ("function frame pc", lambda item: item["invocations"][0]["function"].update(frame_pc=0x100000000)),
                ("memory identity", lambda item: item["invocations"][0]["memory"]["exit"]["context"].update(address=0x3000)),
                ("register unavailable", lambda item: item["invocations"][0]["registers"]["exit"].update(rdi=None)),
                ("return pc", lambda item: item["invocations"][0].update(return_pc=0x100000FF1)),
                ("stack", lambda item: item["invocations"][0].update(exit_rsp=0x700000010)),
                ("thread", lambda item: item["invocations"][0].update(return_thread_id=8)),
                ("loaded library", lambda item: item["invocations"][0]["loaded_libraries"]["placement"].update(valid=False)),
                ("loaded uuid", lambda item: item["invocations"][0]["loaded_libraries"]["placement"].update(uuid="other")),
                ("invocation provenance", lambda item: item["invocations"][0].update(pid=1))):
            with self.subTest(name=name):
                refused = observation(base)
                mutate(refused)
                self.refuses(refused, request)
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
            refused["invocations"][0]["window_observation"] = window
            self.refuses(refused, probed)
        for mutate in (lambda item: item["invocations"][0]["window_observation"].update(pid=1),
                       lambda item: item["invocations"][0]["window_observation"].update(frontmost_is_target=True),
                       lambda item: item["invocations"][0].pop("loaded_libraries")):
            document = observation(dict(base, display=probed["display"]))
            mutate(document)
            self.refuses(document, probed)
        no_probe = dict(probed, display={
            key: value for key, value in probed["display"].items()
            if key != "window_probe"})
        self.refuses(observation(dict(base, display=no_probe["display"])), no_probe,
                     pattern="window probe")
        for name, mutate_request, mutate_document in (
                ("missing sample display", lambda display: None,
                 lambda document: document["invocations"][0]["window_observation"].pop("display")),
                ("same primary id", lambda display: display.update(id="1"),
                 lambda document: document["invocations"][0]["window_observation"]["display"].update(
                     display_id=1)),
                ("doubled pixel extent", lambda display: display.update(
                    pixel_width=3840, pixel_height=2400),
                 lambda document: document["invocations"][0]["window_observation"]["display"].update(
                     pixel_width=3840, pixel_height=2400)),
                ("non-finite width", lambda display: None,
                 lambda document: document["invocations"][0]["window_observation"]["display"].update(
                     width=float("nan")))):
            with self.subTest(case=name):
                display = dict(probed["display"])
                mutate_request(display)
                refused = observation(dict(base, display=display))
                mutate_document(refused)
                self.refuses(refused, dict(probed, display=display))
        negative = dict(probed["display"], origin="-100,0")
        self.assertEqual(trace._admit(
            observation(dict(base, display=negative)),
            dict(probed, display=negative), Path("/tmp"))["status"], "observed")
        incomplete = trace._admit(observation(base, status="incomplete"), request,
                                  Path("/tmp"))
        self.assertEqual(incomplete["status"], "incomplete")

    def test_pre_window_isolation_admission_and_exit_controls(self):
        probed, base = self.admission_fixture()
        pre_window = lambda **extra: _pre_window_sample(probed["display"], **extra)
        placed = _loaded_window(base, 51515)[1]
        for label, exit_sample in (("pre_to_pre", pre_window()), ("pre_to_placed", placed)):
            with self.subTest(admit=label):
                doc = observation(base)
                doc["invocations"][0]["window_observation"] = pre_window()
                doc["invocations"][0]["window_observation_exit"] = exit_sample
                admitted = trace._admit(doc, probed, Path("/tmp"))
                self.assertEqual(admitted["status"], "observed")
                self.assertEqual(admitted["window_observation_exit"], exit_sample)

        for label, entry_sample, exit_sample, pattern in (
                ("missing exit", pre_window(), None, "exit window observation"),
                ("non-zero layer window", pre_window(all_layer_window_count=1), pre_window(), "all_layer_window_count=1"),
                ("missing all_layer count", {k: v for k, v in pre_window().items() if k != "all_layer_window_count"}, pre_window(), "window_count=0"),
                ("conflicting window", pre_window(conflicting_windows=[{"layer": 3}]), pre_window(), "failed=containment"),
                ("frontmost pre-window", pre_window(frontmost_is_target=True), pre_window(), "frontmost"),
                ("exit misplaced", pre_window(), pre_window(window_count=1, all_layer_window_count=1), "window_count=1"),
                ("exit frontmost", pre_window(), pre_window(frontmost_is_target=True), "frontmost"),
                ("placed dropped to pre-window", placed, pre_window(), "window_count=0")):
            with self.subTest(refuse=label):
                doc = observation(base)
                doc["invocations"][0]["window_observation"] = entry_sample
                if exit_sample is not None:
                    doc["invocations"][0]["window_observation_exit"] = exit_sample
                self.refuses(doc, probed, pattern=pattern)

        incomplete = observation(base, status="incomplete")
        incomplete["invocations"][0]["window_observation"] = pre_window()
        incomplete["invocations"][0]["window_observation_exit"] = pre_window(
            window_count=1, all_layer_window_count=1)
        operational: list[str] = []
        trace._admit(incomplete, probed, Path("/tmp"), operational=operational)
        self.assertTrue(any("window_count=1" in item for item in operational))

    def test_function_identity_alias_signature_and_corpus_rules(self):
        for observed, expected, want in (
                ("Foo(int)", "Foo", False), ("Foo", "Foo()", False), ("Foo()", "Foo(int)", False),
                ("Foo(int)", "Foo(float)", False), ("Foo(int) const", "Foo(int)", False),
                ("Foo(int) const", "Foo(int) volatile", False), ("NS::Foo(int)", "Other::Foo(int)", False),
                ("NS :: Foo(int)", "NS::Foo(int)", True), ("Foo Bar", "FooBar", False),
                ("Foo(", "Foo(", False), ("__ZN3Foo3BarEv", "Foo::Bar()", False), ("__foo", "_foo", False)):
            self.assertIs(trace.same_function_identity(observed, expected), want, (observed, expected))
        self.assertTrue(trace.same_function_identity("Foo(int)", "Foo", rva="0x15ebc40"))
        corpus_cases = (
            ({"Foo", "SetAll", "SShaderOpenGL::SetAll", "__ZN13SShaderOpenGL6SetAllEv"}, (
                ("Foo(int)", "Foo", True), ("Foo", "Foo(int)", False), ("Foo", "Foo()", False),
                ("Foo()", "Foo", True), ("SetAll", "SShaderOpenGL::SetAll()", False),
                ("SShaderOpenGL::SetAll()", "SetAll", True),
                ("__ZN13SShaderOpenGL6SetAllEv", "SShaderOpenGL::SetAll()", False),
                ("Other::SetAll()", "SShaderOpenGL::SetAll", False),
                ("SetAll(int)", "SShaderOpenGL::SetAll()", False))),
            ({"Foo", "Foo(int)"}, (("Foo", "Foo(int)", True), ("Foo(int)", "Foo", True))),
            ({"Foo", "Foo(float)"}, (("Foo", "Foo(int)", False), ("Foo(int)", "Foo", True))),
            ({"__ZN13SShaderOpenGL6SetAllEv", "SShaderOpenGL::SetAll()"},
             (("__ZN13SShaderOpenGL6SetAllEv", "SShaderOpenGL::SetAll()", True),)),
            ({"NS::Foo()"}, (("NS::Foo", "NS::Foo(int)", False), ("NS::Foo", "NS::Foo()", True))),
            ({"__ZN2NS3FooEv", "NS::Foo()"}, (("NS::Foo(int)", "__ZN2NS3FooEv", False),)),
        )
        for aliases, checks in corpus_cases:
            with mock.patch("tools.research.function_names", return_value=aliases):
                for observed, expected, want in checks:
                    self.assertIs(trace.same_function_identity(observed, expected, rva="0x15ebc40"), want)
        with mock.patch("tools.research.function_names", side_effect=research.ResearchError("corpus unavailable")):
            with self.assertRaisesRegex(trace.TracePrerequisiteError, "required function-identity prerequisite"):
                trace.same_function_identity("SetAll", "SShaderOpenGL::SetAll()", rva="0x15ebc40")
            with self.assertRaisesRegex(trace.TracePrerequisiteError, "corpus unavailable"):
                trace._identity_match("SetAll", "SShaderOpenGL::SetAll()", "0x15ebc40")
        self.assertEqual((trace.normalized_function_name("__foo"), trace.normalized_function_name("_foo")),
                         ("_foo", "foo"))
        for observed, expected, want in (
                ("_replacement", "replacement", True), ("__replacement", "_replacement", False),
                ("short_name", "namespace::full_replacement", False)):
            self.assertIs(trace._exact_replacement_identity(observed, expected), want)

    def test_observed_extraction_is_not_normalized_twice(self):
        self.assertEqual(trace.observed_function_identity(
            {"symbol_name": "__foo", "frame": "ignored"}), "__foo")
        self.assertEqual(trace.observed_function_identity({"frame": "__foo"}), "__foo")
        self.assertIsNone(trace.observed_function_identity({"symbol_name": "", "frame": ""}))
        for extra, observed in (({"function": "__ZN2NS3FooEv"}, "__ZN2NS3FooEv"),
                                ({}, "_GfxSetConstantBuffer")):
            request, base = self.admission_fixture(**extra)
            document = observation(base)
            document["invocations"][0]["function"]["symbol_name"] = observed
            self.assertEqual(trace._admit(document, request, Path("/tmp"))["status"], "observed")
        request, base = self.admission_fixture(function="_foo")
        document = observation(base)
        document["invocations"][0]["function"]["symbol_name"] = "__foo"
        with mock.patch("tools.research.function_names", return_value={"_foo"}):
            self.refuses(document, request, pattern="declared original function")

    def test_original_admission_uses_verified_identity_aliases(self):
        request, base = self.admission_fixture()
        short = "InternalSetTextureAndSamplerState"
        full = ("InternalSetTextureAndSamplerState(unsigned int, STextureOpenGL*, "
                "SSamplerStateOpenGL const*, bool)")
        request = dict(request, function=short, rva="0x15ecce2")
        document = observation(dict(base, function=short, rva="0x15ecce2",
                                    registers=["rdi"], memory=request["memory"]))
        document["invocations"][0]["function"].update(symbol_name=full, frame=full)
        with mock.patch("tools.research.function_names",
                        return_value={short}):
            self.assertEqual(trace._admit(document, request, Path("/tmp"))["status"],
                             "observed")
        with mock.patch.object(trace, "_corpus_aliases",
                               side_effect=trace.TracePrerequisiteError("corpus unavailable")):
            self.assertEqual(trace._admit(document, request, Path("/tmp"))["status"],
                             "observed")
        wrong_request = dict(request, function="InternalSetTextureAndSamplerState(unsigned int)")
        with self.assertRaises(trace.TraceError):
            trace._admit(document, wrong_request, Path("/tmp"))
        with mock.patch("tools.research.function_names",
                        return_value={short}):
            self.refuses(document, dict(request, rva="0x15ecce3"), pattern="entry")
        alias_request, alias_base = self.admission_fixture(
            function="SetAll", rva="0x15ebc40")
        alias_document = observation(dict(
            alias_base, function="SetAll", rva="0x15ebc40", registers=["rdi"],
            memory=alias_request["memory"]))
        alias_document["invocations"][0]["function"].update(
            symbol_name="SShaderOpenGL::SetAll()",
            frame="SShaderOpenGL::SetAll()")
        with mock.patch("tools.trace._corpus_aliases",
                        return_value={"SetAll", "SShaderOpenGL::SetAll"}):
            self.assertEqual(trace._admit(alias_document, alias_request, Path("/tmp"))["status"],
                             "observed")
        with mock.patch.object(trace, "_corpus_aliases",
                               side_effect=trace.TracePrerequisiteError("corpus unavailable")):
            with self.assertRaisesRegex(trace.TracePrerequisiteError, "corpus unavailable"):
                trace._admit(alias_document, alias_request, Path("/tmp"))

    def test_entry_mismatch_precedes_identity_corpus_lookup(self):
        request, base = self.admission_fixture(function="Foo")
        for fields, pattern in (
                ({"symbol_name": "Other::Foo(int)", "frame": "Other::Foo(int)", "entry_rva": "0x15ec36b"}, "resolved function entry"),
                ({"symbol_name": "NS::Foo(int)", "frame": "NS::Foo(int)", "frame_pc": None}, "observed PC"),
                ({"symbol_name": "NS::Foo(int)", "frame": "NS::Foo(int)", "frame_pc": 0x100000000 + int(request["rva"], 16) + 1}, "observed PC")):
            with self.subTest(pattern=pattern, pc=fields.get("frame_pc")):
                document = observation(base)
                document["invocations"][0]["function"].update(fields)
                with mock.patch.object(trace, "_corpus_aliases",
                                       side_effect=AssertionError("corpus consulted")) as corpus:
                    with self.assertRaisesRegex(trace.TraceError, pattern):
                        trace._admit(document, request, Path("/tmp"))
                    corpus.assert_not_called()
        document = observation(base)
        document["invocations"][0]["function"].update(symbol_name="NS::Foo(int)", frame="NS::Foo(int)")
        with mock.patch.object(trace, "_corpus_aliases",
                               side_effect=trace.TracePrerequisiteError("corpus unavailable")):
            with self.assertRaisesRegex(trace.TracePrerequisiteError, "corpus unavailable"):
                trace._admit(document, request, Path("/tmp"))

    def test_current_format_admission_and_selection(self):
        request, base = self.admission_fixture(invocation=1, count=2)
        document = observation(base)
        second = dict(document["invocations"][0], invocation=2)
        document["invocations"].append(second)
        admitted = trace._admit(document, request, Path("/tmp"))
        self.assertTrue(admitted["admission"]["complete"])
        self.assertEqual((admitted["admission"]["captured"],
                          admitted["admission"]["admitted"],
                          admitted["admission"]["selected"]), (2, 2, 1))
        self.assertEqual(trace._admit(document, request, Path("/tmp"),
                                      selected=2)["admission"]["selected"], 2)
        duplicate = json.loads(json.dumps(document))
        duplicate["invocations"][1]["invocation"] = 1
        self.refuses(duplicate, request, pattern="duplicate")
        self.refuses(document, request, pattern="outside the requested",
                     selected=99)
        request, base = self.admission_fixture(invocation=1, count=2)
        display = dict(request["display"], window_probe="probe")
        request = dict(request, display=display)
        document = observation(dict(base, display=display))
        second = dict(document["invocations"][0], invocation=2)
        document["invocations"].append(second)
        document["invocations"][0].pop("registers")
        document["invocations"][1]["window_observation"]["pid"] = 1
        problems: list[str] = []
        self.refuses(document, request, pattern="register", operational=problems)
        self.assertTrue(any("window observation" in problem for problem in problems))
        malformed = observation(dict(base, display=display))
        # T4: caller_rva selector validation and non-contiguous global invocation admission.
        for bad_caller in ("not-hex", "0x100", "0x9000000"):
            with self.assertRaises(trace.TraceError):
                trace._validate_selectors("f", "0x15ec36a", ["rdi"], [], 1, 1, caller_rva=bad_caller)
        creq, cbase = self.admission_fixture(invocation=1, count=2, caller_rva="0x146e986")
        cdoc = observation(cbase)
        for item, inv in zip((cdoc["invocations"][0], dict(cdoc["invocations"][0])), (7, 19)):
            item.update(invocation=inv, return_address=0x10146e986, return_pc=0x10146e986)
        cdoc["invocations"] = [cdoc["invocations"][0], dict(cdoc["invocations"][0], invocation=19)]
        cadmitted = trace._admit(cdoc, creq, Path("/tmp"))
        self.assertEqual((cadmitted["admission"]["selected"], cadmitted["admission"]["caller_rva"],
                          trace._admit(cdoc, creq, Path("/tmp"), selected=19)["admission"]["selected"]),
                         (7, "0x146e986", 19))
        self.assertEqual(trace._selector_summary(creq)["caller_rva"], "0x146e986")
        wrong_caller = json.loads(json.dumps(cdoc))
        wrong_caller["invocations"][1].update(return_address=0x10146e990, return_pc=0x10146e990)
        self.refuses(wrong_caller, creq, pattern="caller_rva")
        reversed_invs = json.loads(json.dumps(cdoc))
        reversed_invs["invocations"].reverse()
        self.refuses(reversed_invs, creq, pattern="bounds")
        malformed["invocations"] = ["not-an-object", dict(malformed["invocations"][0],
            invocation=2, window_observation=dict(
                malformed["invocations"][0]["window_observation"], pid=1))]
        problems = []
        self.refuses(malformed, dict(request, count=2),
                     pattern="not an object", operational=problems)
        self.assertTrue(any("window observation" in problem for problem in problems))
        self.refuses(observation(dict(base, display=display)),
                     dict(request, count=65), pattern="bounds")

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

    def _lifecycle_fixture(self) -> tuple:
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
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        return root, exe, request, dead.pid

    def _launch(self, outcome, root, *, child=None, pid=None):
        real_run = trace.original_process.process.run
        def spawn(command, **options):
            if Path(command[0]).name == "ps":
                return real_run(command, **options)
            spec = json.loads(Path(options["env"]["EU4_TRACE_SPEC"]).read_text())
            self.assertEqual(spec["environment"]["SDL_AUDIODRIVER"], "dummy")
            target_pid = pid if pid is not None else (child.pid if child else None)
            pid_path = Path(spec["out"]).with_name("game.pid")
            if outcome == "cancelled":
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
        root, exe, request, dead = self._lifecycle_fixture()
        def run(outcome, *, child=None, pid=None):
            spawn = self._launch(outcome, root, child=child, pid=pid)
            output = root / ("out-" + outcome + ("-child" if child else ""))
            with (mock.patch.dict(os.environ, {"SDL_AUDIODRIVER": "coreaudio"}),
                  mock.patch.object(trace.original_process.process, "run",
                                    side_effect=spawn)):
                return trace.original_process.run(
                    Path("script"), request, exe=exe, timeout=2, out=output)
        document = run("captured", pid=dead)
        lifecycle = json.loads((root / "out-captured/lifecycle.json").read_text())
        self.assertEqual(lifecycle["cleanup"]["owner"], "emergency")
        self.assertTrue(lifecycle["cleanup"]["terminated"])

        with self.assertRaisesRegex(trace.original_process.LaunchError, "identity"):
            run("missing", pid=dead)
        lifecycle = json.loads((root / "out-missing/lifecycle.json").read_text())
        self.assertFalse(lifecycle["cleanup"]["identity_known"])
        self.assertFalse(lifecycle["cleanup"]["terminated"])

        document, _, _ = run("launch-failed")
        lifecycle = json.loads((root / "out-launch-failed/lifecycle.json").read_text())
        self.assertTrue(lifecycle["launch_failed"])
        self.assertEqual(document.get("status"), "launch-failed")

        for outcome, failure, field in (
                ("cancelled", self.assertRaises(SystemExit), "interrupted"),
                ("timeout", self.assertRaisesRegex(trace.original_process.LaunchError,
                                                  "budget"), "timed_out")):
            child = self.sleeper()
            with failure:
                run(outcome, child=child)
            lifecycle = json.loads(
                (root / f"out-{outcome}-child/lifecycle.json").read_text())
            self.assertTrue(lifecycle[field])
            self.assertTrue(lifecycle["cleanup"]["terminated"])
            child.wait(timeout=5)

        spawn = self._launch("captured", root, pid=dead)
        with mock.patch.object(trace.original_process.process, "run",
                               side_effect=spawn), \
                mock.patch.object(trace.original_process, "_stop_game",
                                  side_effect=RuntimeError("cleanup boom")):
            with self.assertRaises(trace.original_process.LaunchError):
                trace.original_process.run(Path("script"), request, exe=exe,
                                           timeout=2, out=root / "out-exception")
        lifecycle = json.loads((root / "out-exception/lifecycle.json").read_text())
        self.assertIn("cleanup boom", lifecycle["cleanup_error"])
        self.assertNotIn("settings", lifecycle)

        spawn = self._launch("captured", root, pid=dead)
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
        operator, target, primary, display, lease, mocks = (
            support.operator_fixture(root, records["exe"], records["lib"]))
        return root, exe, operator, target, primary, display, mocks

    def test_the_envelope_refuses_before_any_launch(self):
        find_display = trace.live_session.find_display

        def expect(name, prepare, message):
            root, _exe, operator, target, primary, display, mocks = (
                self.envelope())
            evidence = support.scratch(self, prefix="trace-evidence-",
                                       base=support.REPO_ROOT / ".build").resolve()
            (evidence / "research").mkdir()
            lease = mocks.lease.acquire.return_value
            prepare(mocks, display, lease)
            with (support.patch_live(mocks),
                  mock.patch.object(trace.live_session, "_identifier", return_value=None),
                  mock.patch.object(trace.original_process, "TARGET", target),
                  mock.patch.object(trace.original_process, "DEFAULT_SETTINGS", primary),
                  mock.patch.object(trace.original_process, "_library_uuid", return_value="U"),
                  mock.patch.object(trace.artifacts, "evidence_root", return_value=evidence),
                  mock.patch.object(trace.original_process.process, "run",
                                    side_effect=AssertionError("no launch may start"))):
                with self.subTest(case=name):
                    refused = self.observe(operator)
                    assert_settled_refusal(self, refused, message)
                    if name == "no qualified display":
                        observation, = refused["operational"]["display_preflight"]
                        self.assertEqual((observation["reason"], observation["retry"]),
                                         ("display_unavailable", "ineligible"))
            self.assertEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)
            self.assertEqual(list((evidence / "research").iterdir()), [])

        expect("no qualified display", lambda _mocks, display, _lease:
               display.find_display.configure_mock(side_effect=find_display), "display_unavailable")
        expect("lease occupied", lambda mocks, _display, _lease:
               mocks.lease.acquire.configure_mock(
                   side_effect=trace.live_session.SessionError("lease occupied")), "lease occupied")
        expect("manual game", lambda mocks, _display, _lease:
               mocks.check_manual_game.configure_mock(
                   side_effect=trace.live_session.SessionError("manual game detected")),
               "manual game detected")
        with mock.patch.object(trace.artifacts, "retained_root",
                               side_effect=trace.artifacts.Refused("retained root refused")):
            refused = trace.observe(self.envelope()[2], "f", "0x15ec36a", registers=["rdi"],
                                    memory=[{"name": "x", "source": "rdi", "offset": 0, "size": 1}])
            assert_settled_refusal(self, refused, "retained root refused",
                                   request_error=True)
        missing = trace.observe({"files": {"exe": ["/pinned", "0" * 64]}},
                                "GfxSetConstantBuffer", "0x15ec36a", registers=["rdi"],
                                mode="gl", memory=[{"name": "context", "source": "rdi",
                                                    "offset": 0, "size": 4}])
        assert_settled_refusal(self, missing, "workspace boundary",
                               request_error=True)


DESCRIPTOR = support.DEPTH_DESCRIPTOR
DESCRIPTOR_ADDRESS = support.DEPTH_DESCRIPTOR_ADDRESS
OBJECT_ADDRESS = support.OBJECT_ADDRESS
REPLACEMENT = "eu4_gl_live_create_depth_stencil_state"
METAL_REPLACEMENT = "eu4_metal_live_create_depth_stencil_state"
MODULE_UUID = "058C1D58-6688-327C-893B-397CD6993BAE"
depth_effect = support.depth_effect


def simulated_observation(spec: dict, *, effect_offset: int | None = None,
                          entry_padding: int = 0x90, null_return: bool = False,
                          omit_object: bool = False, pid: int = 51515) -> dict:
    """The observation the maintained LLDB script would produce for a request."""
    image_base = 0x100000000
    entry = image_base + int(spec["rva"], 16)
    if spec["function"] == "_GfxSetConstantBuffer":
        handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
        pre = bytes(0x130)
        post = bytearray(pre)
        post[0xC8:0xCC] = (4).to_bytes(4, "little")
        post[0xD0:0xD8] = buffer.to_bytes(8, "little")
        post[0x128] = 1
        handle_bytes = context.to_bytes(8, "little").hex()
        buffer_bytes = (0x10).to_bytes(4, "little").hex() + "00" * 12
        memory = {phase: {
            "handle": {"address": handle, "bytes": handle_bytes},
            "context": {"address": context,
                        "bytes": (pre if phase == "entry" else bytes(post)).hex()},
            "buffer": {"address": buffer, "bytes": buffer_bytes}}
            for phase in ("entry", "exit")}
        base = {"rdi": handle, "rsi": buffer, "rcx": 0, "r9": 0xFFFFFFFF,
                "rbp": 0x306FE0180}
        registers = {"entry": {**base, "rax": 0}, "exit": {**base, "rax": context}}
        record = _observation_record(
            spec, pid, registers=registers, memory=memory,
            function={"declared": spec["function"], "frame": "_GfxSetConstantBuffer",
                      "entry_rva": spec["rva"], "frame_pc": entry,
                      "symbol_name": "_GfxSetConstantBuffer"})
        record.update(return_address=image_base + 0x149AED6,
                      return_pc=image_base + 0x149AED6)
        return _observation_envelope(
            spec, record, status="captured", pid=pid, killed=True,
            evidence_tier="authentic-original")
    effect = bytearray(depth_effect(DESCRIPTOR))
    if effect_offset is not None:
        effect[effect_offset] ^= 0x01
    object_address = 0 if null_return else OBJECT_ADDRESS
    function = {"declared": spec["function"], "entry_rva": spec["rva"],
                "frame_pc": entry, "symbol_name": spec["function"]}
    record = _observation_record(
        spec, pid,
        registers={
            "entry": {"rdi": 0x101DE4000, "rsi": DESCRIPTOR_ADDRESS, "rax": 0},
            "exit": {"rdi": 0, "rsi": DESCRIPTOR_ADDRESS, "rax": object_address}},
        memory={
            "entry": {"description": {"address": DESCRIPTOR_ADDRESS,
                                      "bytes": DESCRIPTOR.hex()}},
            "exit": {"description": {"address": DESCRIPTOR_ADDRESS,
                                     "bytes": DESCRIPTOR.hex()},
                     "object": {"address": object_address,
                                "bytes": (None if null_return or omit_object
                                          else bytes(effect).hex())}}},
        function=function)
    record.update(return_address=image_base + 0x149AED6,
                  return_pc=image_base + 0x149AED6)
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
    return _observation_envelope(
        spec, record, status="captured", pid=pid, killed=True,
        evidence_tier=("authentic-candidate" if "replacement" in spec
                       else "authentic-original"))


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
            prepared_association: Path | None = None,
            registers: list[str] | None = None, memory: list[dict] | None = None,
            settings_change=None, cancel_during_run: bool = False,
            cleanup_cancel: bool = False, site: str | None = None,
            candidate_bytes: bytes | None = None):
    """Run the real acquisition producer and return the admitted reference.

    Only the external OS boundary is simulated: the LLDB subprocess and the
    display/lease envelope. Request construction, artifact admission, the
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
    operator, target, primary, display, lease, mocks = (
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
    fixture.write_bytes(candidate_bytes or b"reconstructed")
    candidate = {"path": str(fixture), "root": str(build),
                 "workspace": str(workspace),
                 "role": role or ("metal" if mode == "metal-live" else "gl"),
                 "symbol": (replacement or (METAL_REPLACEMENT if mode == "metal-live"
                                            else REPLACEMENT))}
    if site is not None:
        candidate["site"] = site

    real_process_run = trace.original_process.process.run

    def spawn(command, **options):
        if Path(command[0]).name != "lldb":
            if Path(command[0]).name in ("nm", "otool"):
                return real_process_run(command, **options)
            if cleanup_cancel and Path(command[0]).name == "ps":
                threading.Timer(0.05, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
                real_process_run(["/bin/sleep", "0.2"], timeout=options["timeout"],
                                 handle_sigterm=options.get("handle_sigterm", True))
                return subprocess.CompletedProcess(command, 0, "S\n", "")
            return subprocess.CompletedProcess(command, 1, "", "")
        spec = json.loads(Path(options["env"]["EU4_TRACE_SPEC"]).read_text())
        if "metal" in spec:
            config_path = Path(spec["environment"]["EU4_METAL_LIVE_CONFIG"])
            config = json.loads(config_path.read_text())
            if not omit_report:
                report = support.clean_metal_report(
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
            if cleanup_cancel:
                document["killed"] = False
            if debuggee_state is not None:
                document["debuggee_state"] = debuggee_state
            Path(spec["out"]).write_text(json.dumps(document))
        if write_pid:
            Path(spec["out"]).with_name("game.pid").write_text(str(dead.pid))
        if settings_change is not None:
            settings_change(primary)
        if request_tamper:
            tail = Path(spec["out"]).with_name("request.json")
            tail.write_text(tail.read_text() + " ")
        if cancel_during_run:
            os.kill(os.getpid(), signal.SIGTERM)
            raise SystemExit(128 + signal.SIGTERM)
        if run_timeout:
            raise TimeoutError("test LLDB timeout")
        return subprocess.CompletedProcess(command, lldb_returncode, "", "")

    verify_snapshot = (contextlib.nullcontext() if candidate_bytes is not None else
                       mock.patch.object(trace.artifacts, "verify_snapshot"))
    with (support.patch_live(mocks),
          mock.patch.object(trace.original_process, "TARGET", target),
          mock.patch.object(trace.original_process, "DEFAULT_SETTINGS", primary),
          mock.patch.object(trace.original_process, "_library_uuid",
                            return_value=MODULE_UUID),
          mock.patch.object(trace.original_process.process, "run", side_effect=spawn),
          mock.patch.object(trace.artifacts, "verify_dependencies"),
          mock.patch.object(trace, "TARGET", target),
          mock.patch.object(trace.artifacts, "evidence_root", return_value=evidence),
          mock.patch.object(trace, "evidence_root", return_value=evidence),
          verify_snapshot,
          patch or contextlib.nullcontext()):
        return trace.observe(
            operator, function, rva,
            registers=registers or ["rdi", "rsi", "rax"],
            memory=memory or [{"name": "description", "source": "rsi", "offset": 0,
                               "size": 0x28, "indirection": False, "phase": "both"},
                              {"name": "object", "source": "rax", "offset": 0,
                               "size": 0x4C, "indirection": False, "phase": "exit"}],
            mode=mode, candidate=(candidate if mode != "gl" else None), count=count,
            prepared_association=prepared_association)


def _acquisition(value) -> Path:
    return Path(value["acquisition"]) if isinstance(value, dict) else Path(value)


def assert_settled_refusal(test, result, message, *, request_error=False):
    test.assertFalse(result["ok"])
    test.assertTrue(result["operational"]["settled"])
    if request_error:
        test.assertNotEqual(result.get("request_error"), True)
    test.assertIn(message, " ".join(result["operational"]["problems"]))


@contextlib.contextmanager
def retained_trace(evidence: Path):
    """Reuse the producer's pinned test target when reopening its observations."""
    with (mock.patch.object(trace, "evidence_root", return_value=evidence),
          mock.patch.object(trace, "TARGET", evidence / "target.json"),
          mock.patch.object(trace.original_process, "_library_uuid", return_value=MODULE_UUID)):
        yield


def compare_acquisitions(original, candidate, evidence: Path) -> dict:
    with retained_trace(evidence):
        return fc.compare_retained(_acquisition(original), _acquisition(candidate))


class ProducerVerifierTests(unittest.TestCase):
    """The real producer's retained output is admitted and compared."""

    def evidence(self):
        return support.scratch(self, prefix="trace-evidence-",
                               base=support.REPO_ROOT / ".build").resolve()

    def assert_reopened(self, evidence, root, result):
        with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                mock.patch.object(trace, "TARGET", evidence / "target.json"):
            reopened = trace.acquisition_report(root)
        self.assertEqual(reopened["ok"], result["ok"])
        self.assertEqual(reopened["scientific"]["status"], result["status"])
        self.assertEqual(reopened["operational"], result["operational"])
        self.assertEqual(reopened["scientific"], result["scientific"])

    def produced(self, mode="gl", **options):
        evidence = self.evidence()
        result = produce(self, mode=mode, evidence=evidence, **options)
        return evidence, result, Path(result["acquisition"])

    def pair(self, **candidate):
        evidence = self.evidence()
        return (evidence, produce(self, mode="gl", evidence=evidence),
                produce(self, mode="gl-live", evidence=evidence, **candidate))

    def test_retained_g_refusal_requires_mode_dispatch_exit_and_restoration(self):
        for mode, marker, restored in (
                ("gl-live", True, True), ("gl-live", False, True),
                ("gl", False, True), ("gl-live", True, False)):
            with self.subTest(mode=mode, marker=marker, restored=restored):
                evidence, _, root = self.produced(mode)
                def stop(record):
                    record.update(debuggee_state="exited", debuggee_exit_status=4)
                    if marker:
                        row = record["invocations"][0]
                        record.update(status="unsupported", reason="domain", gl_refusal="depth_state",
                                      gl_installation="depth_state 015e9d61 _GfxCreateDepthStencilState\n",
                                      refusal_module=row["module"], refusal_dispatch=row["dispatch"],
                                      loaded_libraries=row["loaded_libraries"],
                                      window_observation=row["window_observation"])
                _rewrite_retained(root, "native/observation.json", "observation_sha256", stop)
                _rewrite_retained(root, "native/lifecycle.json", "lifecycle_sha256",
                                  lambda row: row.update(debuggee_state="exited", debuggee_exit_status=4))
                if not restored:
                    _rewrite_retained(root, "display-restoration.json", "restoration_sha256",
                                      lambda row: row.update(restored=False))
                with retained_trace(evidence):
                    result = trace.acquisition_report(root)
                self.assertEqual(result["operational"]["ok"], marker and restored, result)
                self.assertFalse(result["ok"])
                self.assertIsNone(result["admitted"])

    def test_gl_live_exit_3_reports_startup_install_diagnostic_and_prelaunch_checks(self):
        evidence, _, root = self.produced("gl-live")
        _rewrite_retained(root, "native/observation.json", "observation_sha256",
                          lambda row: row.update(debuggee_state="exited", debuggee_exit_status=3,
                                                 status="no-invocation"))
        _rewrite_retained(root, "native/lifecycle.json", "lifecycle_sha256",
                          lambda row: row.update(debuggee_state="exited", debuggee_exit_status=3))
        with retained_trace(evidence):
            result = trace.acquisition_report(root)
        self.assertFalse(result["operational"]["ok"], result)
        self.assertIn("status 3 during startup/install", " ".join(result["operational"]["problems"]))
        gl_lib = support.REPO_ROOT / ".build/x86_64/libeu4-gl-live.dylib"
        metal_lib = support.REPO_ROOT / ".build/x86_64/libeu4-metal-live.dylib"
        if not gl_lib.is_file():
            self.skipTest("x86_64 libeu4-gl-live.dylib not built")
        artifacts.verify_exported_symbol(gl_lib, "eu4_gl_live_create_depth_stencil_state")
        artifacts.verify_gl_live_site(gl_lib, "depth_state")
        artifacts.verify_gl_live_site(gl_lib, None, symbol="eu4_gl_live_create_depth_stencil_state", rva="0x15e9d61")
        artifacts.verify_gl_live_site(gl_lib, "present", symbol="eu4_gl_live_present", rva="0x15ea6cb")
        artifacts.verify_gl_live_site(gl_lib, "all", symbol="eu4_gl_live_present", rva="0x15ea6cb")
        if metal_lib.is_file():
            self.assertIsNone(artifacts.gl_live_sites(metal_lib))
            with self.assertRaisesRegex(ValueError, "no embedded site index"):
                artifacts.verify_gl_live_site(metal_lib, "depth_state")
        with self.assertRaisesRegex(ValueError, "not exported"):
            artifacts.verify_exported_symbol(gl_lib, "eu4_gl_live_missing_symbol")
        with self.assertRaisesRegex(ValueError, "unknown gl-live site"):
            artifacts.verify_gl_live_site(gl_lib, "nonexistent_site")
        with mock.patch.object(artifacts.bounded_run, "run", return_value=subprocess.CompletedProcess(
                [], 1, "", "nm: error: xcrun_db Operation not permitted")):
            with self.assertRaisesRegex(artifacts.Refused, "xcrun_db Operation not permitted"):
                artifacts.verify_exported_symbol(gl_lib, "eu4_gl_live_present")
        for sym, site, needle in (
            ("eu4_gl_live_create_depth_stencil_state", "nonexistent_site", "unknown gl-live site"),
            ("eu4_gl_live_create_depth_stencil_state", "present", "does not match gl-live site"),
            ("eu4_gl_live_present", "present", "does not match gl-live site"),
            ("eu4_gl_live_present", "all", "does not match gl-live site"),
            ("eu4_gl_live_present", None, "does not match gl-live site"),
            ("eu4_gl_live_missing_symbol", "depth_state", "not exported"),
        ):
            with self.subTest(sym=sym, site=site):
                res = produce(
                    self, mode="gl-live", evidence=self.evidence(),
                    function="_GfxCreateDepthStencilState", rva="0x15e9d61",
                    replacement=sym, site=site, registers=["rdi"], memory=[],
                    candidate_bytes=gl_lib.read_bytes())
                self.assertEqual((res["ok"], res["request_error"],
                                  res["operational"]["execution_outcome"],
                                  res["operational"]["settled"]),
                                 (False, True, "not_started", True))
                self.assertIn(needle, " ".join(res["operational"]["problems"]))
        cancelled = lambda: True
        with mock.patch.object(artifacts.bounded_run, "run",
                               side_effect=SystemExit(143)) as run:
            with self.assertRaisesRegex(artifacts.Refused, "cancelled"):
                artifacts.verify_exported_symbol(
                    gl_lib, "eu4_gl_live_create_depth_stencil_state",
                    cancelled=cancelled, deadline=time.monotonic() + 5)
            self.assertIs(run.call_args.kwargs["cancelled"], cancelled)
            self.assertLessEqual(run.call_args.kwargs["timeout"], 5)

    def test_candidate_preflight_inspects_the_retained_snapshot(self):
        gl_lib = support.REPO_ROOT / ".build/x86_64/libeu4-gl-live.dylib"
        if not gl_lib.is_file():
            self.skipTest("x86_64 libeu4-gl-live.dylib not built")
        seen = []
        events = []
        verify_snapshot = artifacts.verify_snapshot
        def capture_snapshot(library, **kwargs):
            seen.append((Path(library), kwargs.get("deadline")))
            return verify_snapshot(library, **kwargs)
        def read_uuid(library, **kwargs):
            if Path(library).name == "libeu4-gl-live.dylib":
                events.append(("uuid", Path(library), kwargs.get("deadline")))
            return MODULE_UUID
        real_run = trace.original_process.run
        def launch(*args, **kwargs):
            events.append(("launch", None))
            return real_run(*args, **kwargs)
        @contextlib.contextmanager
        def patches():
            with mock.patch.object(artifacts, "verify_snapshot",
                                   side_effect=capture_snapshot), \
                 mock.patch.object(trace.original_process, "_library_uuid",
                                   side_effect=read_uuid), \
                 mock.patch.object(trace.original_process, "run",
                                   side_effect=launch):
                yield
        result = produce(
            self, mode="gl-live", evidence=self.evidence(),
            candidate_bytes=gl_lib.read_bytes(), patch=patches())
        snapshot = Path(result["acquisition"]) / "artifacts" / "libeu4-gl-live.dylib"
        self.assertEqual([path for path, _ in seen], [snapshot])
        uuid_events = [event for event in events if event[0] == "uuid"]
        self.assertTrue(uuid_events and events.index(uuid_events[0]) < events.index(("launch", None)))
        self.assertIsNotNone(seen[0][1])
        self.assertEqual(uuid_events[0][2], seen[0][1])
        self.assertTrue(all(event[1] == snapshot for event in uuid_events))

    def test_metal_configuration_and_report_controls(self):
        evidence, original, _ = self.produced()
        produced = produce(self, mode="metal-live", evidence=evidence)
        self.assertEqual(produced["references"]["report"],
                         str(Path(produced["acquisition"]) / "metal-report.json"))
        _rewrite_retained(Path(produced["acquisition"]), "metal-report.json",
                          "metal_report_sha256",
                          lambda report: report.update(status=["initialized"]))
        result = compare_acquisitions(original, produced, evidence)
        self.assertIn(result["disposition"], ("incomplete", "unsupported"), result)
        produced = produce(self, mode="metal-live", evidence=evidence)
        (Path(produced["acquisition"]) / "metal-live-config.json").write_text("{}\n")
        result = compare_acquisitions(original, produced, evidence)
        self.assertEqual(result["disposition"], "incomplete", result)
        produced = produce(self, mode="metal-live", evidence=evidence)
        _rewrite_retained(Path(produced["acquisition"]), "metal-live-config.json",
                          "metal_config_sha256", lambda _: None, suffix=" \n")
        result = compare_acquisitions(original, produced, evidence)
        self.assertNotIn(result["disposition"], ("exact", "divergent"), result)

    def test_structured_negative_acquisition_outcomes(self):
        cases = (
            ("missing metal report", "metal-live", {"omit_report": True}, True, None, "scientific", "Metal report", None),
            ("malformed observation", "gl", {"malformed_observation": True}, True, None, "scientific", "observation", None),
            ("partial invocation", "gl", {"count": 2}, True, None, "scientific", "incomplete", "incomplete"),
            ("timeout", "gl", {"run_timeout": True}, True, "timed_out", "scientific", "exceeded", None),
            ("lldb nonzero", "gl", {"lldb_returncode": 1}, True, "failed", "scientific", "LLDB exited", None),
            ("debuggee crash", "gl", {"debuggee_state": "crashed"}, True, "crashed", "scientific", "crashed", None),
            ("tampered request", "gl", {"request_tamper": True}, False, None, "operational", "request", None),
        )
        for label, mode, options, op_ok, outcome, bucket, problem, status in cases:
            with self.subTest(case=label):
                evidence, result, root = self.produced(mode, **options)
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["operational"]["ok"], op_ok, result)
                if outcome is not None:
                    self.assertEqual(result["operational"]["execution_outcome"], outcome)
                if status is not None:
                    self.assertEqual((result["status"], result["scientific"]["status"]), (status, status))
                self.assertIn(problem, " ".join(result[bucket]["problems"]))
                self.assertTrue((root / "acquisition.json").is_file())
                if label in ("missing metal report", "malformed observation", "debuggee crash"):
                    self.assertTrue((root / "native/observation.json").is_file())
                if label == "missing metal report":
                    with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                            self.assertRaisesRegex(trace.TraceError, "Metal report"):
                        trace.admit_acquisition(root)

    def test_failed_window_isolation_is_operational_when_reopened(self):
        evidence, result, root = self.produced()

        def failed_window(document):
            document["status"] = "incomplete"
            record = document["invocations"][0]
            record["status"] = "incomplete"
            record["window_observation"].update(
                ok=False, error="the window placement checks did not all hold")

        _rewrite_retained(root, "native/observation.json",
                          "observation_sha256", failed_window)
        reopened = _cold_report(evidence, root)
        self.assertFalse(reopened["ok"])
        self.assertFalse(reopened["operational"]["ok"], reopened)
        self.assertTrue(reopened["operational"]["settled"], reopened)
        self.assertEqual(reopened["scientific"]["status"], "incomplete")
        self.assertIn("window placement checks did not all hold",
                      " ".join(reopened["operational"]["problems"]))

    def test_settlement_requires_verified_lifecycle_and_restoration_receipts(self):
        for relative in ("native/lifecycle.json", "display-restoration.json"):
            with self.subTest(receipt=relative):
                evidence, result, root = self.produced()
                self.assertTrue(_cold_report(evidence, root)["operational"]["settled"])
                path = root / relative
                path.write_text(path.read_text() + "\n")
                reopened = _cold_report(evidence, root)
                self.assertFalse(reopened["operational"]["ok"], reopened)
                self.assertFalse(reopened["operational"]["settled"], reopened)

    def test_observation_without_an_invocation_remains_operational(self):
        evidence, result, root = self.produced()

        def no_invocation(document):
            document["status"] = "no-invocation"
            document.pop("invocations")

        _rewrite_retained(root, "native/observation.json",
                          "observation_sha256", no_invocation)
        reopened = _cold_report(evidence, root)
        self.assertTrue(reopened["operational"]["ok"], reopened)
        self.assertFalse(reopened["ok"])
        self.assertFalse(any("window" in problem
                             for problem in reopened["operational"]["problems"]))

    def test_new_metal_boundary_is_admitted_with_diagnostics(self):
        def update(report):
            report.update(
                status="stopped", boundary_kind="expected_unsupported_engine_boundary",
                boundary="_GfxNewBoundary", boundary_rva="0x15ed123",
                boundary_disposition="expected_unsupported_engine_boundary")
        evidence, produced, _ = self.produced("metal-live", report_update=update)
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
        for label, options in (("metal candidate", {"mode": "metal-live", "role": "gl"}),
                               ("gl candidate", {"mode": "gl-live", "role": "metal"})):
            refused = produce(self, evidence=evidence, **options)
            assert_settled_refusal(self, refused, label)
        original = produce(self, mode="gl", evidence=evidence,
                           function="_GfxCreateDepthStencilState", rva="0x15e9d61")
        candidate = produce(
            self, mode="metal-live", evidence=evidence,
            function="_GfxCreateDepthStencilState", rva="0x15e9d61",
            replacement="eu4_metal_live_another_member")
        self.assertEqual(candidate["status"], "observed")
        self.assertEqual(compare_acquisitions(original, candidate, evidence)["disposition"], "exact")
        evidence = self.evidence()
        for mode in ("metal-live", "gl-live"):
            refused = produce(self, mode=mode, evidence=evidence,
                              replacement="bad symbol")
            assert_settled_refusal(self, refused, "replacement export name")

    def test_metal_cold_admission_enforces_scope_and_request_shape(self):
        cases = (
            ("metal-live", "missing environment", lambda r: r.pop("environment"), "Metal|M"),
            ("metal-live", "missing library", lambda r: r.pop("library"), "Metal|M"),
            ("metal-live", "malformed configuration", lambda r: r.update(metal="bad"), "Metal|M"),
            ("gl", "metal configuration", lambda r: r.update(
                metal={"config_path": "/c", "report_path": "/r"}), "candidate-only"),
            ("gl", "candidate library", lambda r: r.update(library={"path": "/l", "sha256": "a" * 64}), "candidate-only"),
            ("gl", "installation site", lambda r: r.update(site="vertex_buffers"), "candidate-only"),
            ("gl", "prepared binding", lambda r: r.update(prepared_programs={"directory": "/d", "association_sha256": "a" * 64}), "candidate-only"),
            ("gl", "replacement", lambda r: r.update(
                replacement={"symbol": "replacement"}), "candidate-only"))
        for mode, name, mutate, pattern in cases:
            with self.subTest(case=name):
                evidence, produced, root = self.produced(mode)
                _rewrite_retained(root, "native/request.json", "request_sha256", mutate)
                with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                        self.assertRaisesRegex(trace.TraceError, pattern):
                    trace.admit_acquisition(root)

    def test_function_differential_cli_uses_admitted_gl_acquisition(self):
        from tools import function_differential as fd
        host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not host.is_file():
            self.skipTest("function host is not built")
        memory = [
            {"name": "handle", "source": "rdi", "offset": 0, "size": 8,
             "indirection": False},
            {"name": "context", "source": "rdi", "offset": 0, "size": 0x130,
             "indirection": True},
            {"name": "buffer", "source": "rsi", "offset": 0, "size": 16,
             "indirection": False}]
        selector = {"function": "_GfxSetConstantBuffer", "rva": "0x15ec36a",
                    "registers": ["rdi", "rsi", "rcx", "r9", "rbp", "rax"],
                    "memory": memory}
        scratch = support.scratch(self)
        experiment = scratch / "experiment.json"
        experiment.write_text(json.dumps(support.set_constant_experiment()))
        evidence, produced, root = self.produced(**selector)

        def run(source, out, patch, *extra):
            argv = ["--function", "gfx_set_constant_buffer", "--experiment", str(experiment),
                    "--host", str(host), "--out", str(out)]
            if source is not None:
                argv += ["--observation", str(source)]
            with (mock.patch.object(trace, "evidence_root", return_value=evidence),
                  mock.patch.object(trace, "TARGET", evidence / "target.json"), patch,
                  contextlib.redirect_stdout(io.StringIO())):
                return fd.main(argv + list(extra))

        def outcome(source, out, patch, *extra):
            self.assertEqual(run(source, out, patch, *extra), 0)
            return json.loads((out / "differential.json").read_text())

        document = outcome(root, scratch / "out", contextlib.nullcontext())
        self.assertEqual((document["verdict"], document["execution"], document["evidence"]["tier"]),
                         ("agree", "completed", "authentic-original"))
        denied = mock.patch.object(fd.fc, "run_host",
                                   side_effect=AssertionError("host ran on incomplete acquisition"))
        for name, options in (("incomplete", {"count": 2}),
                              ("failed", {"lldb_returncode": 1})):
            acquisition = produce(self, mode="gl", evidence=evidence,
                                  **selector, **options)
            document = outcome(acquisition["acquisition"],
                               scratch / f"{name}-out", denied)
            self.assertEqual((document["verdict"], document["execution"]),
                             ("incomplete", "not-run"))
        selected = produce(self, mode="gl", evidence=evidence, count=2, **selector)
        selected_root = Path(selected["acquisition"])

        def append_divergent(observation):
            second = copy.deepcopy(observation["invocations"][0])
            second["invocation"] = 2
            data = bytearray.fromhex(second["memory"]["exit"]["context"]["bytes"])
            data[0] ^= 1
            second["memory"]["exit"]["context"]["bytes"] = data.hex()
            observation["invocations"].append(second)
            observation["status"] = "captured"

        _rewrite_retained(selected_root, "native/observation.json", "observation_sha256",
                          append_divergent, suffix="\n")
        selected_doc = outcome(selected_root, scratch / "selected-out",
                               contextlib.nullcontext(), "--invocation", "2")
        self.assertEqual(selected_doc["verdict"], "differ")
        refused_invocation = mock.patch.object(
            fd.fc, "run_host", side_effect=AssertionError("host ran without observation"))
        self.assertEqual(run(None, scratch / "no-observation",
                             refused_invocation, "--invocation", "2"), 2)
        loose = scratch / "loose/native"
        loose.mkdir(parents=True)
        for name in ("request.json", "observation.json"):
            shutil.copyfile(root / "native" / name, loose / name)
        candidate = produce(self, mode="gl-live", evidence=evidence)
        denied = mock.patch.object(fd.fc, "run_host",
                                   side_effect=AssertionError("unverified host input"))
        for source in (scratch / "loose", Path(candidate["acquisition"])):
            with self.subTest(source=source):
                self.assertEqual(run(source, scratch / "refused-out", denied), 2)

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

    def _expected_references(self, root: Path, *, source=None, artifact=None,
                             submitted: bool = False) -> dict:
        canonical = root.resolve()
        return {
            "acquisition": str(canonical), "source": source, "artifact": artifact, "report": None,
            "request": str((canonical / "native/request.json").resolve()),
            "observation": str((canonical / "native/observation.json").resolve()),
            "receipt": str((canonical / "acquisition.json").resolve()),
            "lifecycle": str((canonical / "native/lifecycle.json").resolve()),
            "restoration": str((canonical / "display-restoration.json").resolve()),
            "submitted_request": str((canonical / "submitted-request.json").resolve()) if submitted else None,
            "artifact_admission": str((canonical / "artifact-admission.json").resolve()) if submitted else None,
        }

    def test_prepared_association_evidence_references_and_result_locations(self):
        evidence = self.evidence()
        research = evidence / "research"
        association = support.prepared_association(
            research / "association", research / "observation", shared=True)
        workspace = evidence / "candidate"
        workspace.mkdir()
        for reference, root in (("evidence:association", workspace),
                                (str(association), workspace),
                                ("association", research)):
            self.assertEqual(trace.capture.authorized_prepared_root(
                reference, root, evidence), (association.resolve(), research.resolve()))
        for bad in ("evidence:", "evidence:../outside", "evidence:/absolute"):
            with self.assertRaises(trace.capture.CaptureError):
                trace.capture.authorized_prepared_root(bad, workspace, evidence)
        library = workspace / "lib"
        library.write_bytes(b"lib")
        with mock.patch.object(trace.artifacts, "evidence_root", return_value=evidence):
            prepared = trace.capture.prepare(
                evidence / "request", executable=Path(sys.executable), library=library,
                metal=True, prepared_programs="evidence:association")
        self.assertEqual(prepared["prepared_programs"]["directory"], str(association.resolve()))
        _, result, retained = self.produced("gl-live")
        refs = result["references"]
        lib_sha = json.loads((retained / "native/request.json").read_text())["library"]["sha256"]
        self.assertEqual(refs, self._expected_references(
            retained, source=refs["source"], submitted=True,
            artifact={"path": str((retained.resolve() / "artifacts/libeu4-gl-live.dylib").resolve()),
                      "sha256": lib_sha}))
        self.assertTrue(all(Path(refs[key]).is_file() for key in
                            ("request", "observation", "receipt", "lifecycle",
                             "restoration", "submitted_request", "artifact_admission")))
        self.assertEqual((result["source"]["build_association"], refs["artifact"]["sha256"]),
                         ("unverified", lib_sha))

    def test_comparison_uses_canonical_identity_across_aliases(self):
        evidence = self.evidence()
        original = produce(self, mode="gl", evidence=evidence)
        candidate = produce(self, mode="gl-live", evidence=evidence,
                            function="GfxCreateDepthStencilState")
        result = compare_acquisitions(original, candidate, evidence)
        self.assertEqual(result["disposition"], "exact", result)
        other = produce(self, mode="gl-live", evidence=evidence,
                        function="_GfxOtherEntry")
        with mock.patch("tools.research.function_names",
                        return_value={"_GfxCreateDepthStencilState"}):
            result = compare_acquisitions(original, other, evidence)
        self.assertEqual(result["disposition"], "incomparable", result)
        wrong_entry = produce(self, mode="gl-live", evidence=evidence,
                              function="GfxCreateDepthStencilState", rva="0x15e9d62")
        result = compare_acquisitions(original, wrong_entry, evidence)
        self.assertEqual(result["disposition"], "incomparable", result)

    def _rewrite_observation_function(self, root: Path, symbol: str) -> None:
        def rename(observation):
            for invocation in observation["invocations"]:
                invocation["function"].update(symbol_name=symbol, frame=symbol)
        _rewrite_retained(root, "native/observation.json", "observation_sha256", rename)

    def test_identity_prerequisite_classification_is_operational(self):
        evidence = self.evidence()
        produced = produce(self, mode="gl", evidence=evidence)
        root = Path(produced["acquisition"])
        self._rewrite_observation_function(root, "_GfxOther")
        with mock.patch.object(trace, "evidence_root", return_value=evidence), \
                mock.patch.object(trace, "TARGET", evidence / "target.json"):
            with mock.patch.object(
                    trace, "_corpus_aliases",
                    side_effect=trace.TracePrerequisiteError(
                        f"{trace.IDENTITY_PREREQUISITE}: corpus unavailable")):
                report = trace.acquisition_report(root)
                self.assertEqual(report["scientific"]["status"], "unavailable")
                self.assertFalse(report["operational"]["ok"])
                self.assertTrue(any(problem.startswith(trace.IDENTITY_PREREQUISITE)
                                    for problem in report["operational"]["problems"]))
                self.assertFalse(any(trace.IDENTITY_PREREQUISITE in problem
                                     for problem in report["scientific"]["problems"]))
                with self.assertRaises(trace.TracePrerequisiteError):
                    trace.admit_acquisition(root)
            with mock.patch("tools.research.function_names",
                            return_value={"_GfxCreateDepthStencilState"}):
                report = trace.acquisition_report(root)
                self.assertTrue(report["operational"]["ok"], report)
                self.assertTrue(report["scientific"]["problems"])
                with self.assertRaises(trace.TraceError) as caught:
                    trace.admit_acquisition(root)
                self.assertNotIsInstance(caught.exception, trace.TracePrerequisiteError)

    def test_trace_references_ignore_unrelated_parent_admission(self):
        evidence, _, root = self.produced()
        (root.parent / "artifact-admission.json").write_text(json.dumps({
            "source": {"head": "UNRELATED", "build_association": "verified"}}))
        (root / "metal-report.json").write_text("{}")
        fresh, reopened = _cold_report(evidence, root), _cold_report(evidence, root)
        self.assertTrue(fresh["operational"]["ok"], fresh)
        expected = self._expected_references(root)
        self.assertEqual((fresh["references"], reopened["references"], fresh["source"]),
                         (expected, expected, None))

    def test_malformed_prepared_reference_is_settled_request_refusal(self):
        evidence = self.evidence()
        researched = evidence / "research"
        researched.mkdir(parents=True, exist_ok=True)
        for reference in (Path("evidence:"), Path("evidence:../outside"),
                          Path("evidence:/absolute"), Path("~eu4_missing_account_99124/work")):
            with self.subTest(reference=str(reference)):
                result = produce(self, mode="metal-live", evidence=evidence,
                                 prepared_association=reference)
                self.assertIs(result.get("request_error"), True)
                self.assertEqual((result["operational"]["settled"],
                                  result["operational"]["execution_outcome"],
                                  result["acquisition"]),
                                 (True, "not_started", None))
                self.assertEqual(list(researched.iterdir()), [])
        association = support.prepared_association(
            researched / "association", researched / "observation", shared=True)
        valid = produce(self, mode="metal-live", evidence=evidence,
                        prepared_association=association)
        self.assertTrue(valid["ok"], valid)
        self.assertNotEqual(valid.get("request_error"), True)
        self.assertTrue(Path(valid["acquisition"]).is_dir())
        unavailable = produce(self, mode="metal-live", evidence=evidence,
                              prepared_association=researched / "missing")
        self.assertIsNot(unavailable.get("request_error"), True)
        self.assertFalse(unavailable["ok"])
        self.assertTrue(unavailable["operational"]["settled"])

    def test_comparison_uses_authentic_observation_and_symmetric_requests(self):
        evidence = self.evidence()
        original = produce(self, mode="gl", evidence=evidence)
        root = Path(original["acquisition"])
        self._rewrite_observation_function(root, "_GfxCreateDepthStencilState(int)")
        candidate = produce(self, mode="gl-live", evidence=evidence,
                            function="_GfxCreateDepthStencilState(int)")
        with mock.patch.object(trace, "_corpus_aliases",
                               side_effect=AssertionError("corpus consulted")):
            result = compare_acquisitions(original, candidate, evidence)
        self.assertEqual(result["disposition"], "exact", result)
        short, full = "_GfxCreateDepthStencilState", "_GfxCreateDepthStencilState(int)"
        def pair_compare(first_name, second_name, rva="0x15e9d61"):
            return compare_acquisitions(
                produce(self, mode="gl-live", evidence=evidence, rva=rva, function=first_name),
                produce(self, mode="metal-live", evidence=evidence, rva=rva, function=second_name),
                evidence)
        for reference_name, candidate_name in ((short, full), (full, short)):
            with self.subTest(reference=reference_name, candidate=candidate_name):
                with mock.patch("tools.research.function_names", return_value={short}):
                    self.assertEqual(pair_compare(reference_name, candidate_name)["disposition"], "incomparable")
                calls = []
                with mock.patch("tools.research.function_names", side_effect=lambda rva: (calls.append(rva), {full})[1]):
                    self.assertEqual(pair_compare(reference_name, candidate_name)["disposition"], "exact")
                self.assertEqual(len(calls), 1)
        signed = ("SetAll(int)", "SShaderOpenGL::SetAll(int)")
        for first_name, second_name in (signed, signed[::-1]):
            for aliases, disposition in (({"SetAll", "SShaderOpenGL::SetAll"}, "incomparable"),
                                         ({"SShaderOpenGL::SetAll(int)"}, "unsupported")):
                with self.subTest(aliases=aliases, reference=first_name):
                    with mock.patch("tools.research.function_names", return_value=aliases):
                        self.assertEqual(pair_compare(first_name, second_name, "0x15ebc40")["disposition"], disposition)

    def test_comparison_prerequisite_is_operational_and_mismatch_scientific(self):
        evidence = self.evidence()
        original = produce(self, mode="gl", evidence=evidence)
        candidate = produce(self, mode="gl-live", evidence=evidence,
                            function="_GfxOtherEntry")
        with retained_trace(evidence):
            with mock.patch("tools.research.function_names",
                            side_effect=research.ResearchError("corpus unavailable")):
                with self.assertRaises(trace.TracePrerequisiteError):
                    fc.compare_retained(original["acquisition"], candidate["acquisition"])
                out = support.scratch(self, prefix="trace-compare-op-") / "out"
                with contextlib.redirect_stdout(stream := io.StringIO()):
                    code = fc.main(["--reference", original["acquisition"],
                                    "--candidate", candidate["acquisition"],
                                    "--out", str(out)])
                self.assertEqual(code, 1)
                document = json.loads(stream.getvalue())
                self.assertEqual(document["status"], "unavailable")
                self.assertFalse(document["operational"]["ok"])
                self.assertTrue(document["operational"]["problems"][0].startswith(
                    trace.IDENTITY_PREREQUISITE))
            with mock.patch("tools.research.function_names",
                            return_value={"_GfxCreateDepthStencilState"}):
                result = fc.compare_retained(original["acquisition"],
                                             candidate["acquisition"])
                self.assertEqual(result["disposition"], "incomparable", result)

    def test_depth_state_semantics_are_compared_from_admitted_states(self):
        evidence, original, candidate = self.pair()
        with retained_trace(evidence):
            first = trace.admit_acquisition(original["acquisition"])
            second = trace.admit_acquisition(candidate["acquisition"])

        def altered(change):
            state = copy.deepcopy(second); change(state); return state
        def desc(state, phase="entry"):
            return state["observation"]["memory"][phase]["description"]
        def flip(state, byte, phase="entry"):
            data = bytearray.fromhex(desc(state, phase)["bytes"]); data[byte] ^= 1
            desc(state, phase)["bytes"] = bytes(data).hex()
        def object_at(state, delta):
            address = desc(state)["address"] + delta
            state["observation"]["registers"]["exit"]["rax"] = address
            state["observation"]["memory"]["exit"]["object"]["address"] = address

        def shift(state):
            for phase in ("entry", "exit"):
                desc(state, phase)["address"] += 0x100000
            observation = state["observation"]
            observation["memory"]["exit"]["object"]["address"] += 0x100000
            observation["registers"]["entry"]["rsi"] += 0x100000
            observation["registers"]["exit"]["rax"] += 0x100000

        cases = (
            ("caller ordinal", first, altered(lambda s: s["observation"].update(
                return_address=s["observation"]["return_address"] + 8)), "incomparable"),
            ("input descriptor", first, altered(lambda s: flip(s, -1)), "incomparable"),
            ("exit descriptor", first, altered(lambda s: flip(s, 0, "exit")), "divergent"),
            ("aliased object", first, altered(lambda s: object_at(s, 0)), "divergent"),
            ("overlap", first, altered(lambda s: object_at(s, 0x10)), "divergent"),
            ("descriptor register", first, altered(
                lambda s: s["observation"]["registers"]["entry"].update(
                    rsi=desc(s)["address"] + 8)), "incomplete"),
            ("relocated roles", first, altered(shift), "exact"),
            ("pair direction", second, first, "unsupported"),
            ("provenance tier", first, altered(lambda s: s["observation"].update(
                evidence_tier="authentic-original")), "unsupported"),
            ("entry rva", first, altered(lambda s: s["request"].update(
                rva="0x15ec36a")), "unsupported"),
        )
        for name, reference_state, candidate_state, disposition in cases:
            self.assertEqual(fc.compare_live(fc.DEPTH_STATE_ENTRY, reference_state, candidate_state)
                             ["disposition"], disposition, name)

    def test_a_candidate_created_directory_is_not_trusted(self):
        evidence, original, candidate = self.pair()
        forged = support.scratch(self) / "forged"
        shutil.copytree(Path(original["acquisition"]), forged)
        with mock.patch.object(trace, "evidence_root", return_value=evidence):
            self.assertIsNone(trace.acquisition_report(forged)["references"])
        result = compare_acquisitions(forged, candidate, evidence)
        self.assertEqual(result["disposition"], "incomplete", result)

    def test_negative_mutations_of_the_produced_acquisition(self):
        mutations = {
            "missing lifecycle receipt": lambda root, _record: (
                (root / "native/lifecycle.json").unlink()),
            "altered restoration receipt": lambda root, _record: (
                (root / "display-restoration.json").write_text(json.dumps(
                    {"restored": False, "primary": {}}))),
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
        self.assertNotEqual(trace.lldb_launch_state({"cleanup": "malformed"}), "terminated")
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
            ("no start", "native/lifecycle.json", "lifecycle_sha256",
             lambda d: d["cleanup"].update(started=False), ("gl",), False,
             "clean process settlement"),
            ("identity mismatch", "native/lifecycle.json", "lifecycle_sha256",
             lambda d: d["cleanup"].update(identity_mismatch=True), ("gl",), False,
             "clean process settlement"),
        )
        for name, relative, field, mutate, modes, operational, reason in cases:
            for mode in modes:
                with self.subTest(case=name, route=mode):
                    evidence, result, root = self.produced(mode)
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

    def test_lldb_cleanup_mutations_refuse_restoration_and_verification(self):
        for name, mutate in (
                ("no start", lambda cleanup: cleanup.update(started=False)),
                ("identity mismatch", lambda cleanup: cleanup.update(
                    identity_mismatch=True))):
            with self.subTest(case=name):
                evidence = self.evidence()
                real_run = trace.original_process.run

                def altered_run(*args, **kwargs):
                    result = real_run(*args, **kwargs)
                    destination = Path(result[2])
                    lifecycle = json.loads(
                        (destination / "lifecycle.json").read_text())
                    mutate(lifecycle["cleanup"])
                    (destination / "lifecycle.json").write_text(
                        json.dumps(lifecycle) + "\n")
                    return result

                with mock.patch.object(trace.original_process, "run",
                                       side_effect=altered_run):
                    result = produce(self, mode="gl", evidence=evidence)
                root = Path(result["acquisition"])
                self.assertFalse(result["ok"])
                restoration = json.loads(
                    (root / "display-restoration.json").read_text())
                self.assertFalse(restoration["restored"])
                primary = Path(restoration["primary"]["path"])
                self.assertNotEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)
                fresh = _cold_report(evidence, root)
                reopened = _cold_report(evidence, root)
                self.assertFalse(fresh["ok"])
                self.assertEqual(fresh["operational"], reopened["operational"])
                self.assertIn("clean process settlement",
                              " ".join(fresh["operational"]["problems"]))

    def test_invalid_prepared_association_is_refused_and_cleaned(self):
        def prepared():
            evidence = self.evidence()
            researched = evidence / "research"
            association = support.prepared_association(
                researched / "association", researched / "observation", shared=True)
            return evidence, researched, association, set(researched.iterdir())

        def nul_observation(root):
            document = json.loads((root / "association.json").read_text())
            document["observation"]["directory"] = "bad\0path"
            (root / "association.json").write_text(json.dumps(document))

        def refusal(evidence, researched, association, before, *,
                    patch=contextlib.nullcontext(), expect=None, probe=False):
            with patch:
                refused = produce(self, mode="metal-live", evidence=evidence,
                                  prepared_association=association)
            self.assertFalse(refused["ok"])
            self.assertTrue(refused["operational"]["settled"])
            problem = " ".join(refused["operational"]["problems"])
            if probe:
                self.assertTrue("association" in problem or "prepared" in problem)
            else:
                self.assertIn(expect, problem)
            self.assertEqual(set(researched.iterdir()), before)

        for name, mutate in (
                ("altered", lambda root: (root / "program-0/shared.metal").write_bytes(
                    b"// altered\n")),
                ("missing", lambda root: (root / "association.json").unlink()),
                ("nul observation", nul_observation)):
            with self.subTest(case=name):
                evidence, researched, association, before = prepared()
                mutate(association)
                refusal(evidence, researched, association, before, probe=True)
        for error in (trace.capture.CaptureError("association refused"), OSError("read failed")):
            with self.subTest(error=type(error).__name__):
                evidence, researched, association, before = prepared()
                refusal(evidence, researched, association, before,
                        patch=mock.patch.object(trace.capture, "prepared_association",
                                                side_effect=error),
                        expect=str(error))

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

    def test_settings_failure_after_replacement_restores_or_retains_recovery(self):
        change = lambda text: text.replace(b"language=english", b"language=german")
        for edit in (None, change):
            with self.subTest(changed=edit is not None):
                with support.settings_readback_failure(edit) as failed:
                    refused = produce(self, mode="gl", evidence=self.evidence())
                assert_settled_refusal(self, refused, "readback failed")
                restored = failed["path"].read_bytes()
                self.assertIn(b"fullScreen=yes", restored)
                if edit is None:
                    self.assertEqual(restored, support.SETTINGS_ORIGINAL)
                else:
                    self.assertIn(b"language=german", restored)

    def test_envelope_owner_controls_lldb_settings_restoration(self):
        for case in ("conflict", "cancelled"):
            with self.subTest(case=case):
                evidence = self.evidence()

                def change(path, case=case):
                    text = path.read_bytes()
                    path.write_bytes(
                        text.replace(b"x=1728", b"x=1280")
                        if case == "conflict" else
                        text.replace(b"language=english", b"language=german"))

                result = produce(self, mode="gl", evidence=evidence,
                                 settings_change=change,
                                 cancel_during_run=case == "cancelled")
                root = Path(result["acquisition"])
                restoration = json.loads(
                    (root / "display-restoration.json").read_text())
                primary = Path(restoration["primary"]["path"])
                if case == "conflict":
                    self.assertFalse(result["ok"])
                    self.assertFalse(restoration["restored"])
                    self.assertTrue(restoration["primary"]["conflict"])
                    self.assertIn(b"x=1280", primary.read_bytes())
                else:
                    lifecycle = json.loads(
                        (root / "native/lifecycle.json").read_text())
                    self.assertTrue(lifecycle["interrupted"])
                    self.assertTrue(restoration["restored"])
                    self.assertTrue(restoration["cancelled"])
                    self.assertIn(b"language=german", primary.read_bytes())
                    self.assertIn(b"fullScreen=yes", primary.read_bytes())
                    self.assertFalse(result["ok"])
                    self.assertIn("cancelled",
                                  " ".join(result["operational"]["problems"]))
                    self.assert_reopened(evidence, root, result)

    def test_sigterm_before_launch_restores_settings(self):
        real_prepare = trace.live_session.prepare_windowed_settings
        real_snapshot = trace.artifacts.snapshot
        real_run = trace.original_process.process.run
        for case in ("mutation", "candidate", "spawn", "spawn_failure"):
            with self.subTest(case=case):
                seen = {"path": None}

                def prepare(*args, _case=case, **kwargs):
                    result = real_prepare(*args, **kwargs)
                    seen["path"] = Path(result["path"])
                    if _case == "mutation":
                        os.kill(os.getpid(), signal.SIGTERM)
                    return result

                def cancel_before_spawn(command, **options):
                    os.kill(os.getpid(), signal.SIGTERM)
                    return real_run(command, **options)

                with contextlib.ExitStack() as stack:
                    stack.enter_context(mock.patch.object(
                        trace.live_session, "prepare_windowed_settings",
                        side_effect=prepare))
                    if case == "candidate":
                        stack.enter_context(mock.patch.object(
                            trace.artifacts, "snapshot",
                            side_effect=support.cancel_on_return(real_snapshot)))
                    refused = produce(
                        self, mode="gl-live" if case == "candidate" else "gl",
                        evidence=self.evidence(),
                        patch=(mock.patch.object(
                            trace.original_process.process, "run",
                            side_effect=cancel_before_spawn)
                               if case == "spawn" else
                               mock.patch.object(
                                   trace.original_process.process, "run",
                                   side_effect=OSError("LLDB spawn failed"))
                               if case == "spawn_failure" else None))
                assert_settled_refusal(
                    self, refused, "LLDB spawn failed" if case == "spawn_failure"
                    else "cancelled before launch")
                if case == "candidate":
                    self.assertIsNone(seen["path"])
                else:
                    self.assertEqual(seen["path"].read_bytes(), support.SETTINGS_ORIGINAL)

    def test_sigterm_during_cleanup_query_preserves_outer_cancellation(self):
        evidence, result, root = self.produced(cleanup_cancel=True)
        restoration = json.loads((root / "display-restoration.json").read_text())
        self.assertTrue(restoration["restored"])
        self.assertTrue(restoration["cancelled"])
        self.assertIn("cancelled", " ".join(result["operational"]["problems"]))

    def test_sigterm_during_restoration_settles_and_is_visible(self):
        evidence = self.evidence()
        with mock.patch.object(
                trace.live_session, "restore_settings",
                side_effect=support.cancel_on_return(
                    trace.live_session.restore_settings)):
            result = produce(self, mode="gl", evidence=evidence)
        root = Path(result["acquisition"])
        restoration = json.loads((root / "display-restoration.json").read_text())
        primary = Path(restoration["primary"]["path"])
        self.assertTrue(restoration["restored"])
        self.assertTrue(restoration["cancelled"])
        self.assertIn(b"fullScreen=yes", primary.read_bytes())
        self.assertFalse(result["ok"])
        self.assertIn("cancelled", " ".join(result["operational"]["problems"]))
        self.assert_reopened(evidence, root, result)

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

    def test_invalid_cli_selectors_are_structured_settled_refusals(self):
        for label, extra, message in (
                ("invalid RVA", ["--rva", "15ec36a",
                                 "--observe-memory", "context=rdi:0:304"],
                 "RVA must be 0x-prefixed hexadecimal"),
                ("invalid memory selector", ["--rva", "0x15ec36a",
                                             "--observe-memory", "bad"],
                 "memory selector must be")):
            with self.subTest(case=label):
                output = io.StringIO()
                with mock.patch.object(
                        trace, "observe",
                        side_effect=AssertionError("acquisition started")), \
                        contextlib.redirect_stdout(output):
                    code = trace.main(["--operator", "{}", "--function",
                                       "GfxSetConstantBuffer", *extra])
                self.assertEqual(code, 1)
                document = json.loads(output.getvalue())
                self.assertFalse(document["ok"])
                self.assertTrue(document["operational"]["settled"])
                self.assertIsNone(document["acquisition"])
                self.assertIs(document.get("request_error"), True)
                self.assertIn(message, " ".join(document["operational"]["problems"]))

    def test_a_closed_session_is_refused_before_preparation(self):
        evidence = self.evidence()
        researched = evidence / "research"
        researched.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(trace.live_session, "acquire",
                               side_effect=AssertionError("lease acquired")), \
                mock.patch.object(trace.live_session, "find_display",
                                  side_effect=AssertionError("display probed")), \
                mock.patch.object(trace.original_process, "prepare",
                                  side_effect=AssertionError("request prepared")):
            refused = produce(self, mode="gl", evidence=evidence,
                              operator_patch={"deadline": time.time() + 5})
        assert_settled_refusal(self, refused, "closed")
        self.assertEqual(list(researched.iterdir()), [])

    def test_progress_proof_enforces_build_freshness_admission_and_controls(self):
        ninja = shutil.which("ninja")
        if ninja is None:
            self.skipTest("ninja is unavailable")
        workspace = support.scratch(self, prefix="trace-ninja-").resolve()
        build = workspace / ".build"
        build.mkdir()
        evidence, original, g_fresh = self.pair()
        g_stale = produce(self, mode="gl-live", evidence=evidence)
        g_bad = produce(self, mode="gl-live", evidence=evidence, effect_offset=0x04)
        for root, current in ((Path(g_fresh["acquisition"]), True), (Path(g_stale["acquisition"]), False)):
            admission = json.loads((root / "artifact-admission.json").read_text())
            admission["source"]["build_current"] = current
            (root / "artifact-admission.json").write_text(json.dumps(admission))
        g_bytes = (Path(g_fresh["acquisition"]) / "artifacts/libeu4-gl-live.dylib").read_bytes()
        g_src, m_src = workspace / "g.c", workspace / "m.c"
        g_src.write_bytes(g_bytes)
        m_src.write_text("m1")
        (build / "build.ninja").write_text(
            "rule cp\n  command = /bin/cp $in $out\n"
            f"build libeu4-gl-live.dylib: cp {g_src}\n"
            f"build libeu4-metal-live.dylib: cp {m_src}\n")
        subprocess.check_call([ninja], cwd=build, stdout=subprocess.DEVNULL)
        g_lib, m_lib = build / "libeu4-gl-live.dylib", build / "libeu4-metal-live.dylib"
        self.assertEqual((artifacts.build_current(g_lib), artifacts.build_current(m_lib)), (True, True))
        cmp_ok = compare_acquisitions(original, g_fresh, evidence)
        cmp_stale = compare_acquisitions(original, g_stale, evidence)
        cmp_neg = compare_acquisitions(original, g_bad, evidence)
        cmp_neg["failed_effects"] = ["depth-stencil-create"]
        cand_contract = workspace / "validation/function_compare.py"
        cand_contract.parent.mkdir()
        cand_contract.write_bytes(b"candidate-comparator")
        cand_sha = trace.sha256_file(cand_contract)
        cmp_neg["identity"]["contract_sha256"] = cand_sha
        control_file = build / "control/live-differential.json"
        control_file.parent.mkdir()
        control_file.write_text(json.dumps(cmp_neg))
        rev = "a" * 40
        reviewed_sha = trace.sha256_file(Path(fc.__file__))
        def rec(rid, cmp_res, reviewed, *, controls=None):
            return {"id": rid, "reviewed": reviewed, "revision": rev,
                    "contract": reviewed_sha if reviewed else cand_sha,
                    "observations": [cmp_res["identity"]["reference"], cmp_res["identity"]["candidate"]],
                    "effects": ["depth-stencil-create"], **({"controls": str(controls)} if controls else {})}
        plan = {"workspace": str(workspace), "revision": rev, "reviewedContract": reviewed_sha,
                "libraries": {"gl-live": str(g_lib), "metal-live": None},
                "records": [rec("rev-ok", cmp_ok, True), rec("stale-acq", cmp_stale, True),
                            rec("cand-ok", cmp_ok, False, controls=control_file),
                            rec("cand-no-ctrl", cmp_ok, False)]}
        with (retained_trace(evidence),
              mock.patch.object(fc.artifacts, "source", return_value={"head": rev}),
              mock.patch.object(fc.artifacts, "_git_observation", return_value="")):
            rejected: dict[str, str] = {}
            self.assertEqual(fc.progress_proof(plan, rejected), ["rev-ok", "cand-ok"])
            self.assertIn("non-current build", rejected["stale-acq"])
            self.assertIn("control is missing", rejected["cand-no-ctrl"])
            # R15: editing Metal-only source invalidates M but leaves G fresh and applicable.
            time.sleep(0.02); m_src.write_text("m2")
            self.assertEqual((artifacts.build_current(g_lib), artifacts.build_current(m_lib)), (True, False))
            self.assertEqual(fc.progress_proof(plan), ["rev-ok", "cand-ok"])
            # R12: editing G source without rebuild reports stale build (not SHA mismatch).
            time.sleep(0.02); g_src.write_bytes(b"v2")
            rejected = {}
            self.assertEqual(fc.progress_proof(plan, rejected), [])
            self.assertIn("build is stale", rejected["rev-ok"])
            # R12: rebuilding G changes binary digest and reports SHA mismatch.
            subprocess.check_call([ninja, g_lib.name], cwd=build, stdout=subprocess.DEVNULL)
            rejected = {}
            self.assertEqual(fc.progress_proof(plan, rejected), [])
            self.assertIn("library SHA differs", rejected["rev-ok"])
            # Missing library reports missing (not SHA mismatch).
            g_lib.unlink()
            rejected = {}
            self.assertEqual(fc.progress_proof(plan, rejected), [])
            self.assertIn("library is missing", rejected["rev-ok"])
            # Restore fresh matching G binary and exercise R13 control rejections.
            g_src.write_bytes(g_bytes)
            subprocess.check_call([ninja, g_lib.name], cwd=build, stdout=subprocess.DEVNULL)
            for mutate in (
                    lambda d: d.update(findings=[]),
                    lambda d: d.update(failed_effects=["other"]),
                    lambda d: d["identity"]["candidate"].update(entry="0x123")):
                mutated = copy.deepcopy(cmp_neg); mutate(mutated)
                control_file.write_text(json.dumps(mutated))
                rejected = {}
                self.assertEqual(fc.progress_proof(plan, rejected), ["rev-ok"])
                self.assertIn("control no longer satisfies", rejected["cand-ok"])
            control_file.write_text(json.dumps(cmp_neg))
            # R13: modified or symlinked candidate comparator refuses provisional while keeping reviewed applicable.
            cand_contract.write_bytes(b"changed-comparator")
            rejected = {}
            self.assertEqual(fc.progress_proof(plan, rejected), ["rev-ok"])
            self.assertIn("contract SHA changed", rejected["cand-ok"])
            cand_contract.unlink(); cand_contract.symlink_to(g_src)
            self.assertEqual(fc.progress_proof(plan), ["rev-ok"])
            cand_contract.unlink(); cand_contract.write_bytes(b"candidate-comparator")
            # R13+R14: tampering with a control's retained lifecycle refuses provisional admission.
            ctrl_life = Path(g_bad["acquisition"]) / "native/lifecycle.json"
            ctrl_life_bytes = ctrl_life.read_bytes()
            ctrl_life.write_text("{}")
            self.assertEqual(fc.progress_proof(plan), ["rev-ok"])
            ctrl_life.write_bytes(ctrl_life_bytes)
            # R14: tampering with credited lifecycle.json invalidates admission with request/observation intact.
            (Path(g_fresh["acquisition"]) / "native/lifecycle.json").write_text("{}")
            self.assertEqual(fc.progress_proof(plan), [])
            # R14: dirty integration tools/validation raises ObservationError.
            with mock.patch.object(fc.artifacts, "_git_observation", return_value=" M tools/trace.py"):
                with self.assertRaises(fc.ObservationError):
                    fc.progress_proof(plan)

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
                primary = Path(restore["primary"]["path"])
                backup = Path(restore["primary"]["backup"])
                self.assertEqual(backup.read_bytes(), support.SETTINGS_ORIGINAL)
                self.assertNotEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)
                with mock.patch.object(trace, "evidence_root", return_value=evidence):
                    cold = trace.acquisition_report(retained[0])
                self.assertFalse(cold["ok"])
                self.assertFalse(cold["operational"]["ok"])
    def test_request_write_failure_restores_settings_before_spawn(self):
        evidence = self.evidence()
        seen = {}
        real_prepare = trace.live_session.prepare_windowed_settings
        real_write = Path.write_text

        def capture_prepare(*args, **kwargs):
            record = real_prepare(*args, **kwargs)
            seen["primary"] = Path(record["path"])
            return record

        def fail_native_request(path, data, *args, **kwargs):
            if path.name == "request.json" and path.parent.name == "native":
                raise OSError("simulated commit request write failure")
            return real_write(path, data, *args, **kwargs)

        @contextlib.contextmanager
        def faults():
            with (mock.patch.object(
                    trace.live_session, "prepare_windowed_settings",
                    side_effect=capture_prepare),
                  mock.patch.object(Path, "write_text", fail_native_request),
                  mock.patch.object(
                      trace.original_process.process, "run",
                      side_effect=AssertionError("LLDB spawned after setup refusal"))):
                yield

        result = produce(self, mode="gl", evidence=evidence, patch=faults())
        assert_settled_refusal(self, result, "simulated commit request")
        self.assertEqual(seen["primary"].read_bytes(), support.SETTINGS_ORIGINAL)
        self.assertEqual(seen["primary"].name, "settings.txt")

    def test_a_pre_launch_failure_retains_nothing(self):
        evidence = self.evidence()
        researched = evidence / "research"
        researched.mkdir(parents=True, exist_ok=True)
        refused = produce(
            self, mode="gl-live", evidence=evidence,
            patch=mock.patch.object(
                trace.artifacts, "verify_dependencies",
                side_effect=trace.artifacts.Refused("unadmitted dependency")))
        assert_settled_refusal(self, refused, "unadmitted dependency")
        self.assertIsNone(refused["acquisition"])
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
    with retained_trace(evidence):
        return trace.acquisition_report(root)


def _rewrite_retained(root: Path, relative: str, field: str, mutate, *,
                      suffix: str = "") -> None:
    path = root / relative
    document = json.loads(path.read_text())
    mutate(document)
    path.write_text(json.dumps(document) + suffix)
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
            "display": _display_fixture(root, uuid=None),
        }
        document = simulated_observation({
            "exe": request["executable"], "rva": request["rva"],
            "function": request["function"], "library": request["library"],
            "replacement": request["replacement"], "display": request["display"]})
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
        document["invocations"][0]["function"]["symbol_name"] = "_" + REPLACEMENT
        self.assertEqual(self.admit(request, document, root)["status"], "observed")
        document["invocations"][0]["function"]["symbol_name"] = "__" + REPLACEMENT
        with self.assertRaisesRegex(trace.TraceError, "replacement symbol"):
            self.admit(request, document, root)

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

    def test_five_byte_jump_without_nop_padding_resolves(self):
        for relay, wrapper in ((True, 0x7FFF00001000), (False, 0x1015E9D61 - 0x04000000)):
            pages = self.pages(relay=relay)
            pages[0x1015E9D61] = pages[0x1015E9D61][:5] + b"\x55"
            read = lambda address, size, p=pages: p.get(address, b"")[:size]
            self.assertEqual(
                trace.resolve_dispatch(read, 0x100000000, 0x15E9D61, wrapper)["target"], wrapper)
        bad = {0x1015E9D61: b"\x55" + self.pages(relay=False)[0x1015E9D61][1:6]}
        self.assertIsNone(
            trace.resolve_dispatch(lambda a, s: bad.get(a, b"")[:s],
                                   0x100000000, 0x15E9D61, 0x1015E9D61 - 0x04000000)["target"])


class NativeObserverTests(unittest.TestCase):
    """The maintained LLDB observer runs against the native control host.

    This exercises the real debugger contract the authentic session depends on:
    a pending replacement breakpoint that resolves when the inserted module
    loads, the exact symbol entry, the installed-entry dispatch, and an
    exit-phase read of the returned object. It does not observe EU4.
    """

    def observe(self, *, candidate: bool, variant: str = "", window_probe: bool = False,
                count: int = 1, interior: bool = False, probe_body: str | None = None,
                caller_rva: str | None = None, refusal: bool = False, invocation: int = 1):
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
        probe = root / "window-probe"
        body = probe_body or "printf '{\"pid\": %s, \"window_count\": 0, \"ok\": false}\\n' \"$pid\"\n"
        probe.write_text("#!/bin/sh\npid=0\nwhile [ $# -gt 0 ]; do case \"$1\" in "
                         "--pid) pid=$2; shift 2;; *) shift;; esac; done\n" + body)
        probe.chmod(0o755)
        display_record = {
            "placement_library": str(display),
            "placement_library_sha256": trace.sha256_file(display),
            "placement_library_uuid": trace.original_process._library_uuid(display),
            "isolation_library": str(display),
            "isolation_library_sha256": trace.sha256_file(display),
            "isolation_library_uuid": trace.original_process._library_uuid(display),
            "window_probe": str(probe) if window_probe else None}
        if window_probe:
            display_record.update({
                "id": "8", "origin": "0,0", "size": "1920x1200",
                "main_display_id": "1", "pixel_width": 1920, "pixel_height": 1200,
                "window_pos": "1755,27", "window_size": "1728x1117", "margin": "27"})
        memory = [{"name": "description", "source": "rsi", "offset": 0, "size": 0x28,
                   "indirection": False, "phase": "both"}]
        if candidate:
            memory.append({"name": "object", "source": "rax", "offset": 0,
                           "size": 0x4C, "indirection": False, "phase": "exit"})
        environment = {"DYLD_INSERT_LIBRARIES": (f"{fixture}:{display}" if candidate
                                                 else str(display))}
        requested = int(rva, 16) + (0x12 if interior else 0)
        request = {"executable": str(host),
                   "executable_sha256": trace.sha256_file(host),
                   "environment": environment,
                   "display": display_record,
                   "function": "eu4_trace_fixture_entry", "rva": f"0x{requested:x}",
                   "registers": ["rdi", "rsi", "rax"], "memory": memory,
                   "timeout": 90, "invocation": invocation, "count": count}
        if caller_rva is not None:
            request["caller_rva"] = caller_rva
        if candidate:
            environment["EU4_TRACE_FIXTURE_ACTIVE"] = "1"
            request["library"] = {"path": str(fixture),
                                  "sha256": trace.sha256_file(fixture)}
            request["replacement"] = {
                "symbol": "eu4_trace_fixture_replacement",
                "uuid": trace.original_process._library_uuid(fixture)}
        if refusal:
            request.update(mode="gl-live", site="all")
            environment["EU4_TRACE_FIXTURE_REFUSE"] = "trace"
        observation, request, destination = trace.original_process.run(
            trace.SCRIPT, request, exe=host, timeout=90, out=out)
        return observation, request, root

    def test_native_g_refusal_reaches_natural_exit(self):
        display = {"id": "8", "size": "1920x1200", "main_display_id": "1"}
        placed = {"pid": 0, "display": support.display_observation(display), "ok": True,
                  "frontmost_is_target": False, "on_display": True}
        body = json.dumps(placed).replace('"pid": 0', '"pid": %s')
        for invocation in (1, 2):
            observation, _, root = self.observe(
                candidate=True, refusal=True, window_probe=True,
                probe_body=f"""printf '{body}\n' "$pid"
""", invocation=invocation)
            self.assertEqual(observation["status"], "unsupported", observation)
            self.assertEqual(observation["debuggee_exit_status"], 4)
            self.assertEqual(observation["gl_refusal"], "fixture")
            self.assertIsNotNone(observation["refusal_dispatch"]["target"], observation)
            self.assertEqual(trace.lldb_launch_state(
                trace._document(root / "out/lifecycle.json")), "terminated")

    def test_candidate_observation_is_admitted(self):
        for variant in ("", "-debug"):
            with self.subTest(variant=variant or "release"):
                observation, request, destination = self.observe(
                    candidate=True, variant=variant)
                trace._admit_provenance(observation, request, destination,
                                        verified_artifact=True)
                admitted = trace._admit_invocation(
                    observation["invocations"][0], request, observation["image_base"])
                self.assertEqual(observation["status"], "captured")
                self.assertEqual(observation["evidence_tier"], "authentic-candidate")
                self.assertEqual(admitted["function"]["symbol_name"],
                                 "eu4_trace_fixture_replacement")
                self.assertEqual(admitted["dispatch"]["target"],
                                 admitted["function"]["frame_pc"])
                self.assertEqual(admitted["module"]["path"], request["library"]["path"])
                self.assertIsNotNone(admitted["memory"]["exit"]["object"]["bytes"])

    def test_original_observation_is_admitted(self):
        observation, request, destination = self.observe(candidate=False)
        trace._admit_provenance(observation, request, destination,
                                verified_artifact=True)
        admitted = trace._admit_invocation(
            observation["invocations"][0], request, observation["image_base"])
        self.assertEqual(observation["status"], "captured")
        self.assertEqual(observation["evidence_tier"], "authentic-original")
        self.assertEqual(admitted["function"]["symbol_name"], "eu4_trace_fixture_entry")
        self.assertEqual(admitted["function"]["frame_pc"] - observation["image_base"],
                         int(request["rva"], 16))
        # T1: direct E8 callsite gating works on both original and patched candidate targets.
        caller_rva = f"0x{admitted['return_address'] - observation['image_base']:x}"
        for is_cand in (False, True):
            with self.subTest(caller_gated_candidate=is_cand):
                gated, greq, gdest = self.observe(candidate=is_cand, caller_rva=caller_rva)
                trace._admit_provenance(gated, greq, gdest, verified_artifact=True)
                gadmitted = trace._admit_invocation(
                    gated["invocations"][0], greq, gated["image_base"])
                self.assertEqual(
                    (gated["status"], gated["breakpoint_hit_count"],
                     gated["caller_match_count"],
                     gadmitted["return_address"] - gated["image_base"]),
                    ("captured", 1, 1, int(caller_rva, 16)))
                self.assertTrue(gadmitted["returned"] and gadmitted["return_matched"]
                                and gadmitted["stack_matched"])

    def test_interior_breakpoint_cannot_satisfy_whole_function_entry(self):
        observation, request, destination = self.observe(candidate=False, interior=True)
        self.assertEqual(observation["status"], "captured")
        record = observation["invocations"][0]
        self.assertTrue(record.get("returned"))
        self.assertTrue(record.get("return_matched"))
        self.assertTrue(record.get("stack_matched"))
        entry = int(record["function"]["entry_rva"], 16)
        self.assertNotEqual(record["function"]["frame_pc"] - observation["image_base"],
                            entry)
        with self.assertRaisesRegex(trace.TraceError, "resolved function entry"):
            trace._admit_provenance(observation, request, destination,
                                    verified_artifact=True)
            trace._admit_invocation(record, request, observation["image_base"])

    def test_failed_window_isolation_stops_before_return_or_second_invocation(self):
        observation, request, _destination = self.observe(
            candidate=False, window_probe=True, count=2)
        self.assertEqual(observation["status"], "incomplete")
        self.assertEqual(len(observation["invocations"]), 1)
        record = observation["invocations"][0]
        self.assertEqual(record["status"], "incomplete")
        self.assertFalse(record["window_observation"]["ok"])
        self.assertIn("error", record["window_observation"])
        for key in ("returned", "return_pc", "exit_rsp", "step_out_error",
                    "return_matched", "stack_matched"):
            self.assertNotIn(key, record)

    def test_pre_window_entry_probes_exit_and_stops_on_exit_failure(self):
        pre = json.dumps(_pre_window_sample(
            {"id": "8", "origin": "0,0", "size": "1920x1200",
             "main_display_id": "1", "pixel_width": 1920, "pixel_height": 1200},
            pid=0)).replace('"pid": 0', '"pid": %s', 1)
        obs, req, dest = self.observe(
            candidate=False, window_probe=True,
            probe_body=f"printf '{pre}\\n' \"$pid\"\n")
        self.assertEqual(obs["status"], "captured")
        admitted = trace._admit(obs, req, dest, verified_artifact=True)
        self.assertEqual(admitted["status"], "observed")
        self.assertIn("window_observation_exit", admitted)

        fail_body = (
            "flag=$(dirname \"$0\")/seen\n"
            f"if [ ! -f \"$flag\" ]; then : > \"$flag\"; printf '{pre}\\n' \"$pid\"; "
            "else printf '{\"pid\": %s, \"window_count\": 1, \"ok\": false, "
            "\"frontmost_is_target\": true}\\n' \"$pid\"; fi\n")
        bad_obs, bad_req, bad_dest = self.observe(
            candidate=False, window_probe=True, count=2, probe_body=fail_body)
        self.assertEqual(bad_obs["status"], "incomplete")
        self.assertEqual(len(bad_obs["invocations"]), 1)
        self.assertIn("error", bad_obs["invocations"][0]["window_observation_exit"])
        operational: list[str] = []
        trace._admit(bad_obs, bad_req, bad_dest, verified_artifact=True, operational=operational)
        self.assertTrue(any("frontmost" in item for item in operational))

    def test_wait_for_return_filters_stale_other_thread_and_recursive_stops(self):
        import importlib.util, types
        ns = types.SimpleNamespace
        fake_lldb = ns(
            debugger=None, eStateExited=1, eStateDetached=2, eStateCrashed=3,
            eStateStopped=4, eStateRunning=5, eStopReasonBreakpoint=6,
            eStopReasonSignal=7, eStopReasonException=8,
            ePermissionsExecutable=4, SBEvent=ns,
            SBProcess=ns(EventIsProcessEvent=lambda _: True,
                         GetStateFromEvent=lambda ev: ev.state,
                         GetRestartedFromEvent=lambda ev: ev.restarted),
            SBDebugger=ns(StateAsCString=lambda s: {1: "Exited"}.get(s, "Stopped")))
        spec = importlib.util.spec_from_file_location("eu4_fn_trace_unit", trace.SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {"EU4_REPO_ROOT": str(support.REPO_ROOT)}), \
                mock.patch.dict(sys.modules, {"lldb": fake_lldb}):
            spec.loader.exec_module(mod)

        def mk_thread(tid, reason, bp_id, rsp):
            reg = ns(IsValid=lambda: rsp is not None, GetValueAsUnsigned=lambda: rsp)
            frame = ns(FindRegister=lambda n: reg if n == "rsp" else ns(IsValid=lambda: False))
            breakpoint_ids = bp_id if isinstance(bp_id, tuple) else (bp_id,)
            stop_data = tuple(value for identity in breakpoint_ids for value in (identity, 1))
            return ns(IsValid=lambda: True, GetThreadID=lambda: tid, GetStopReason=lambda: reason,
                      GetStopReasonDataCount=lambda: len(stop_data),
                      GetStopReasonDataAtIndex=stop_data.__getitem__,
                      GetStopDescription=lambda _: "EXC_BAD_ACCESS",
                      GetSelectedFrame=lambda: frame)

        def mk_bp(bid, box=None):
            bp = ns(bid=bid, enabled=True, tid=None)
            bp.GetID, bp.GetNumLocations = (lambda: bid), (lambda: 1)
            bp.GetHitCount = (lambda: box[1]) if box is not None else (lambda: 1)
            bp.SetThreadID = lambda t: setattr(bp, "tid", t)
            bp.SetEnabled = lambda f: setattr(bp, "enabled", f)
            return bp

        def mk_harness(events):
            pos, box, conts = [0], [[], 1], [0]
            def wait(_s, ev):
                if pos[0] >= len(events): return False
                ev.state, ev.restarted, box[1], box[0] = events[pos[0]]
                pos[0] += 1
                return True
            proc = ns(GetState=lambda: 4, GetNumThreads=lambda: len(box[0]),
                      GetThreadAtIndex=lambda i: box[0][i],
                      Continue=lambda: conts.__setitem__(0, conts[0] + 1), Stop=lambda: None)
            return ns(WaitForEvent=wait), proc, box, conts

        def run_case(events, entry_t, *, executable=True):
            listener, proc, box, conts = mk_harness(events)
            entry_bp, ret_bp, deleted, created = mk_bp(7), mk_bp(99, box), [], []
            sec = ns(IsValid=lambda: executable, GetPermissions=lambda: 6 if executable else 0)
            target = ns(ResolveLoadAddress=lambda _: ns(IsValid=lambda: True, GetSection=lambda: sec),
                        BreakpointCreateByAddress=lambda a: (created.append(a), ret_bp)[1],
                        BreakpointDelete=deleted.append)
            out = mod._wait_for_return(ns(SetAsync=lambda _: None), listener, proc, target, entry_t,
                                       entry_bp, 0x10100, 0x2000, mod.time.monotonic() + 5.0)
            return out, entry_bp, ret_bp, deleted, created, conts[0]

        entry_t = mk_thread(10, 6, 7, 0x2000)
        (out_t, err), bp, ret_bp, deleted, created, conts = run_case([
            (4, True, 0, [entry_t]), (4, False, 1, [mk_thread(11, 6, 99, 0x2008)]),
            (4, False, 1, [mk_thread(10, 6, 99, 0x1FF0)]),
            (4, False, 1, [mk_thread(10, 6, (101, 99), 0x2008)]),
        ], entry_t)
        self.assertEqual((err, out_t.GetThreadID(), ret_bp.tid, deleted, created, bp.enabled, conts),
                         (None, 10, 10, [99], [0x10100], True, 3))
        (_, bad_err), bp_bad, _, del_bad, created_bad, conts_bad = run_case([], entry_t, executable=False)
        self.assertEqual(("not executable" in bad_err, del_bad, created_bad, bp_bad.enabled, conts_bad),
                         (True, [], [], True, 0))
        (_, exit_err), bp2, _, deleted2, _, _ = run_case([(1, False, 0, [])], entry_t)
        self.assertEqual(("exited before return" in exit_err, deleted2, bp2.enabled), (True, [99], True))
        l3, p3, box3, conts3 = mk_harness([
            (4, True, 1, [entry_t]), (4, False, 2, [entry_t]), (4, False, 8, [entry_t])])
        eb = mk_bp(7, box3)
        found, _ = mod._wait_for_stop(l3, p3, eb, mod.time.monotonic() + 5.0, min_hits=8)
        self.assertEqual((found.GetThreadID(), eb.GetHitCount(), conts3[0]), (10, 8, 1))
        for reason, sig, expect_abort in ((8, 0, True), (7, 11, True), (7, 20, False)):
            lf, pf, bf, cf = mk_harness([(4, False, 0, [mk_thread(10, reason, sig, 0x2000)])])
            with mock.patch.object(mod.time, "monotonic", side_effect=(0.0, 0.1, 2.0)):
                hit_t, stop_err = mod._wait_for_stop(lf, pf, mk_bp(7, bf), 1.0)
            self.assertIsNone(hit_t)
            self.assertEqual((bool(cf[0]), mod._is_fatal_error(stop_err)),
                             (not expect_abort, expect_abort))


LIVE_IMAGE_BASE = 0x100000000


def memory_region(address, data):
    return {"address": address, "bytes": bytes(data).hex()}


def patch_memory(observation, region="master", phase="exit", offset=0,
                 value=None, size=4, *, data=None):
    """Patch one observed region in place; `data` supplies an exact byte payload."""
    record = observation["memory"][phase][region]
    raw = bytearray.fromhex(record["bytes"])
    if data is not None:
        raw[offset:offset + len(data)] = data
    elif value is None:
        raise ValueError("patch_memory requires a value or data payload")
    else:
        raw[offset:offset + size] = value.to_bytes(
            size, "little", signed=value < 0)
    record["bytes"] = raw.hex()


def make_live_state(function, rva, *, caller_rva, invocation=1, mode="gl",
                    candidate=False, registers=None, memory=None,
                    replacement_symbol=None, executable_sha256="a" * 64,
                    image_base=LIVE_IMAGE_BASE, tier=None, complete=True,
                    status="observed", return_address=None,
                    request_extra=None, observation_extra=None,
                    record_extra=None):
    """Build one live comparison state without constraining invalid provenance."""
    request = {
        "function": function,
        "rva": rva,
        "mode": mode,
        "executable_sha256": executable_sha256,
        "replacement": (
            {"symbol": replacement_symbol or
             f"eu4_live_{function.lstrip('_').lower()}"} if candidate else None),
    }
    if request_extra:
        request.update(request_extra)
    observation = {
        "status": status,
        "evidence_tier": (
            tier if tier is not None else
            "authentic-original" if mode == "gl" else "authentic-candidate"),
        "image_base": image_base,
        "return_address": (
            return_address if return_address is not None
            else image_base + caller_rva),
        "invocation": invocation,
        "admission": {"complete": complete},
        "registers": copy.deepcopy(registers or {"entry": {}, "exit": {}}),
        "memory": copy.deepcopy(memory or {"entry": {}, "exit": {}}),
    }
    if observation_extra:
        observation.update(observation_extra)
    record = {"mode": mode}
    if record_extra:
        record.update(record_extra)
    return {"request": request, "observation": observation, "record": record}


def assert_exact(test, entry, reference, candidate, excluded=None):
    result = fc.compare_live(entry, reference, candidate)
    test.assertEqual(result["disposition"], "exact", result)
    if excluded is not None:
        expected = [hex(offset) if isinstance(offset, int) else offset
                    for offset in excluded]
        test.assertEqual(result["excluded_offsets"], expected, result)
    return result


class SetShaderContractTests(unittest.TestCase):
    """Scoped `_GfxSetShader` CPU transition and preservation contract."""

    HANDLE = 0x1000
    SHADER = 0x2000

    @classmethod
    def _state(cls, mode, *, candidate, entry_shader=0, exit_shader=SHADER,
               dirty_entry=0, dirty_exit=1, mutate=None):
        def master(exit_phase):
            data = bytearray(b"\xA5" * 0x110)
            struct.pack_into("<Q", data, 0x00,
                             exit_shader if exit_phase else entry_shader)
            value = dirty_exit if exit_phase else dirty_entry
            data[0xB8] = value
            data[0x100] = value
            return memory_region(cls.HANDLE + 0x70, data)

        header = bytearray(b"\xFF" * 0x78)
        struct.pack_into("<III", header, 0x00, 1, 2, 3)
        struct.pack_into("<I", header, 0x18, 3)
        state = make_live_state(
            "_GfxSetShader", "0x15ebbb0", caller_rva=0xEDFC9B, mode=mode,
            candidate=candidate,
            registers={"entry": {"rdi": cls.HANDLE, "rsi": cls.SHADER, "rax": 5},
                       "exit": {"rdi": 0, "rsi": 259, "rax": 0}},
            memory={
                "entry": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": master(False),
                    "shader_header": memory_region(cls.SHADER, header),
                },
                "exit": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": master(True),
                    "shader_header": memory_region(cls.SHADER, header),
                },
            })
        if mutate:
            mutate(state["observation"])
        return state

    def test_same_shader_is_an_exact_noop(self):
        original = self._state("gl", candidate=False, entry_shader=self.SHADER,
                               exit_shader=self.SHADER, dirty_entry=0,
                               dirty_exit=0)
        candidate = self._state(
            "gl-live", candidate=True, entry_shader=self.SHADER,
            exit_shader=self.SHADER, dirty_entry=0, dirty_exit=0)
        assert_exact(self, fc.SET_SHADER_ENTRY, original, candidate)

    def test_preserved_header_differences_are_input_diagnostics(self):
        original = self._state("gl", candidate=False)
        candidate = self._state("metal-live", candidate=True)
        for phase in ("entry", "exit"):
            patch_memory(candidate["observation"], region="shader_header",
                         phase=phase, offset=0x04, value=1, size=4)
            patch_memory(candidate["observation"], region="shader_header",
                         phase=phase, offset=0x08, value=1, size=4)
        assert_exact(self, fc.SET_SHADER_ENTRY, original, candidate)

    def test_effect_and_preservation_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="master", offset=0x00,
                                   value=0, size=8),
            lambda o: patch_memory(o, region="master", offset=0xB8,
                                   value=0, size=1),
            lambda o: patch_memory(o, region="master", offset=0x100,
                                   value=0, size=1),
            lambda o: patch_memory(o, region="master", offset=0x08,
                                   value=0x7F, size=1),
            lambda o: patch_memory(o, region="shader_header", offset=0x08,
                                   value=0x7F, size=1),
            lambda o: patch_memory(o, region="shader_header", phase="entry",
                                   offset=0x04, value=4, size=4),
            lambda o: patch_memory(o, region="handle", offset=0x00,
                                   value=0x9999, size=8),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.SET_SHADER_ENTRY, original,
                                    candidate)["disposition"], "divergent")


class SetTexturesContractTests(unittest.TestCase):
    """Scoped `_GfxSetTextures` single-texture cache-signature contract."""

    HANDLE = 0x1000
    TEXTURES = 0x4000
    SAMPLERS = 0x4100
    TEXTURE = 0x5000
    SAMPLER = 0x6000
    FALLBACK = 0x3000

    @classmethod
    def _state(cls, mode, *, candidate, texture_signature_entry=0,
               texture_signature_exit=1, sampler_signature=1,
               master_anisotropy=4, sampler_anisotropy=4.0, mutate=None):
        master = bytearray(b"\xA5" * 0xF0)
        struct.pack_into("<Q", master, 0x00, cls.FALLBACK)
        struct.pack_into("<I", master, 0x10, master_anisotropy)
        textures = struct.pack("<QQ", cls.TEXTURE, 0)
        samplers = struct.pack("<QQ", cls.SAMPLER, 0)

        def texture(exit_phase):
            data = bytearray(b"\x5A" * 0x44)
            struct.pack_into(
                "<II", data, 0x00,
                texture_signature_exit if exit_phase
                else texture_signature_entry, 2)
            data[0x18] = 0
            struct.pack_into("<I", data, 0x40, 1)
            return memory_region(cls.TEXTURE, data)

        sampler = bytearray(b"\x00" * 0x2C)
        struct.pack_into("<IIII", sampler, 0x00, sampler_signature, 0, 0, 0x400)
        struct.pack_into("<I", sampler, 0x10, 0)
        struct.pack_into("<f", sampler, 0x14, sampler_anisotropy)
        struct.pack_into("<IIIII", sampler, 0x18, 0x2901, 0x2901,
                         0x2601, 0x2601, 0x2701)
        state = make_live_state(
            "_GfxSetTextures", "0x15ecbf2", caller_rva=0xEDFCC5, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": 1, "rdx": cls.TEXTURES,
                          "rcx": 1, "r8": 0, "r9": cls.SAMPLERS, "rax": 5},
                "exit": {"rdi": 0, "rsi": 1, "rdx": 0, "rcx": 0,
                         "r8": 0, "r9": 0, "rax": 0},
            },
            memory={
                "entry": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": memory_region(cls.HANDLE + 0x98, master),
                    "textures": memory_region(cls.TEXTURES, textures),
                    "samplers": memory_region(cls.SAMPLERS, samplers),
                    "texture_header": texture(False),
                    "sampler_header": memory_region(cls.SAMPLER, sampler),
                },
                "exit": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": memory_region(cls.HANDLE + 0x98, master),
                    "textures": memory_region(cls.TEXTURES, textures),
                    "samplers": memory_region(cls.SAMPLERS, samplers),
                    "texture_header": texture(True),
                    "sampler_header": memory_region(cls.SAMPLER, sampler),
                },
            })
        if mutate:
            mutate(state["observation"])
        return state

    def test_cached_texture_signature_rebind_is_exact_across_modes(self):
        original = self._state("gl", candidate=False, texture_signature_entry=3,
                               texture_signature_exit=3, sampler_signature=3)
        for mode in ("gl-live", "metal-live"):
            assert_exact(
                self, fc.SET_TEXTURES_ENTRY, original,
                self._state(mode, candidate=True, texture_signature_entry=3,
                            texture_signature_exit=3, sampler_signature=3))

    def test_cached_texture_signature_transition_errors_diverge(self):
        original = self._state("gl", candidate=False, texture_signature_entry=3,
                               texture_signature_exit=3, sampler_signature=3)
        cases = (
            lambda o: patch_memory(o, region="texture_header", offset=0x00,
                                   value=0),
            lambda o: patch_memory(o, region="texture_header", offset=0x00,
                                   value=4),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state(
                    "gl-live", candidate=True, texture_signature_entry=3,
                    texture_signature_exit=3, sampler_signature=3,
                    mutate=mutate)
                result = fc.compare_live(fc.SET_TEXTURES_ENTRY, original,
                                         candidate)
                self.assertEqual(result["disposition"], "divergent")
                self.assertEqual(result["failed_effects"],
                                 ["single-texture-binding-state"])

    def test_preserved_anisotropy_input_differences_are_diagnostics(self):
        original = self._state("gl", candidate=False)
        candidate = self._state(
            "metal-live", candidate=True, master_anisotropy=1,
            sampler_anisotropy=1.0)
        assert_exact(self, fc.SET_TEXTURES_ENTRY, original, candidate)

    def test_effect_and_preservation_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="texture_header", offset=0x00,
                                   value=0),
            lambda o: patch_memory(o, region="texture_header", offset=0x00,
                                   value=2),
            lambda o: patch_memory(o, region="texture_header", offset=0x1C,
                                   value=0x7F, size=1),
            lambda o: patch_memory(o, region="sampler_header", offset=0x14,
                                   value=0x3F800000),
            lambda o: patch_memory(o, region="master", offset=0x10, value=7),
            lambda o: patch_memory(o, region="master", offset=0x00,
                                   value=0, size=8),
            lambda o: patch_memory(o, region="handle", offset=0x00,
                                   value=0x9999, size=8),
            lambda o: patch_memory(o, region="textures", offset=0x08,
                                   value=self.TEXTURE, size=8),
            lambda o: patch_memory(o, region="samplers", offset=0x08,
                                   value=self.SAMPLER, size=8),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.SET_TEXTURES_ENTRY, original,
                                    candidate)["disposition"], "divergent")

    def test_outside_single_texture_domain_is_unsupported(self):
        original = self._state("gl", candidate=False)
        for changes in ({"count": 2}, {"flags": 3}, {"base_unit": 1}):
            with self.subTest(changes=changes):
                def mutate(o, changes=changes):
                    key, value = next(iter(changes.items()))
                    register = {"count": "rsi", "flags": "rcx",
                                "base_unit": "r8"}[key]
                    o["registers"]["entry"][register] = value
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.SET_TEXTURES_ENTRY, original,
                                    candidate)["disposition"], "unsupported")


class SetDepthStateContractTests(unittest.TestCase):
    """Scoped `_GfxSetDepthStencilState` snapshot copy and preservation contract."""

    HANDLE = 0x1000
    STATE = 0x2000

    @classmethod
    def _state(cls, mode, *, candidate, depth_test=0, depth_write=0,
               padding=(0, 0, 0, 0, 0), mutate=None):
        state = bytearray(0x24)
        state[0] = depth_test
        state[1] = depth_write
        struct.pack_into("<I", state, 0x04, 0x0203)
        state[8] = 0
        for offset, value in zip(fc.SET_DEPTH_STATE_PADDING, padding):
            state[offset] = value
        struct.pack_into("<II", state, 0x0C, 0xFFFFFFFF, 0xFFFFFFFF)
        struct.pack_into("<I", state, 0x14, 0x0207)
        struct.pack_into("<III", state, 0x18, 0x1E00, 0x1E00, 0x1E00)

        def master(exit_phase):
            data = bytearray(b"\xA5" * fc.SET_DEPTH_STATE_MASTER_SIZE)
            struct.pack_into("<Q", data, 0x00, cls.HANDLE)
            snapshot = (bytes(state) if exit_phase else bytes.fromhex(
                "010100000302000000000000ffffffffffffffff07020000"
                "1e0000001e0000001e000000"))
            data[fc.SET_DEPTH_STATE_SNAPSHOT_OFFSET:
                 fc.SET_DEPTH_STATE_SNAPSHOT_OFFSET + 0x24] = snapshot
            return memory_region(cls.HANDLE, data)

        state_record = memory_region(cls.STATE, state)
        live = make_live_state(
            "_GfxSetDepthStencilState", "0x15ea261", caller_rva=0x149D061,
            invocation=3, mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": cls.STATE, "rax": cls.HANDLE},
                "exit": {"rdi": 0x1E00, "rsi": 0x1E00, "rax": 0x84},
            },
            memory={
                "entry": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": master(False),
                    "state": dict(state_record),
                },
                "exit": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
                    "master": master(True),
                    "state": dict(state_record),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_copied_constructor_padding_is_excluded(self):
        original = self._state("gl", candidate=False)
        candidate = self._state(
            "metal-live", candidate=True, padding=(0xA, 0xB, 0xC, 0xD, 0xE))
        assert_exact(self, fc.SET_DEPTH_STATE_ENTRY, original, candidate,
                     excluded=fc.SET_DEPTH_STATE_EXCLUDED)
        corrupted = self._state(
            "gl-live", candidate=True, padding=(0xA, 0xB, 0xC, 0xD, 0xE),
            mutate=lambda o: patch_memory(
                o, region="master", offset=(
                    fc.SET_DEPTH_STATE_SNAPSHOT_OFFSET +
                    fc.SET_DEPTH_STATE_PADDING[0]), value=0, size=1))
        self.assertEqual(
            fc.compare_live(fc.SET_DEPTH_STATE_ENTRY, original,
                            corrupted)["disposition"], "divergent")

    def test_explicit_post_init_invocation_shift_is_admitted(self):
        original = {**self._state("gl", candidate=False),
                    "allow_invocation_shift": True}
        candidate = self._state("metal-live", candidate=True)
        candidate["observation"]["invocation"] = 1
        candidate["allow_invocation_shift"] = True
        assert_exact(self, fc.SET_DEPTH_STATE_ENTRY, original, candidate,
                     excluded=fc.SET_DEPTH_STATE_EXCLUDED)

    def test_effect_and_preservation_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="state", offset=0x04,
                                   value=0x0202),
            lambda o: patch_memory(o, region="master", offset=0x00,
                                   value=0x9999, size=8),
            lambda o: patch_memory(o, region="master", offset=0x30,
                                   value=0x01, size=1),
            lambda o: patch_memory(o, region="master", offset=0x80,
                                   value=0x7F, size=1),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.SET_DEPTH_STATE_ENTRY, original,
                                    candidate)["disposition"], "divergent")
        changed = self._state("gl-live", candidate=True, depth_test=1,
                              depth_write=1)
        self.assertEqual(
            fc.compare_live(fc.SET_DEPTH_STATE_ENTRY, original,
                            changed)["disposition"], "divergent")


class PresentContractTests(unittest.TestCase):
    """Scoped `_GfxPresent` master preservation, window read and return contract."""

    MASTER = 0x1000
    WINDOW = 0x5000

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        data = bytearray(b"\xA5" * fc.PRESENT_MASTER_SIZE)
        struct.pack_into("<Q", data, 0x00, cls.MASTER)
        struct.pack_into("<Q", data, fc.PRESENT_WINDOW_OFFSET, cls.WINDOW)
        master = memory_region(cls.MASTER, data)
        live = make_live_state(
            "_GfxPresent", "0x15ea6cb", caller_rva=0x149DB0E, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rax": 0x55},
                "exit": {"rdi": 0, "rax": 1},
            },
            memory={"entry": {"master": dict(master)},
                    "exit": {"master": dict(master)}})
        if mutate:
            mutate(live["observation"])
        return live

    def test_window_preservation_and_return_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: (patch_memory(o, region="master", phase="entry",
                                    offset=fc.PRESENT_WINDOW_OFFSET,
                                    value=0, size=8),
                       patch_memory(o, region="master", offset=(
                           fc.PRESENT_WINDOW_OFFSET), value=0, size=8)),
            lambda o: patch_memory(o, region="master", offset=0x180,
                                   value=0x7F, size=1),
            lambda o: (patch_memory(o, region="master", phase="entry",
                                    offset=0x00, value=0x9999, size=8),
                       patch_memory(o, region="master", offset=0x00,
                                    value=0x9999, size=8)),
            lambda o: o["registers"]["exit"].__setitem__("rax", 0),
            lambda o: o["registers"]["entry"].__setitem__(
                "rdi", self.MASTER + 8),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.PRESENT_ENTRY, original,
                                    candidate)["disposition"], "divergent")


class LinkShaderContractTests(unittest.TestCase):
    """Scoped `_GfxLinkShader` metadata, location and return contract."""

    SHADER = 0x7000
    PROGRAM = 22
    VERTEX = 23
    FRAGMENT = 24
    ATTRIBUTES = 0x8000
    ATTRIBUTE_COUNT = 2
    UNIFORM_LOCATIONS = (1, -1, -1, -1, -1, -1)
    TEXTURE_LOCATIONS = (0, *([-1] * 15))
    VERTEX_SAMPLER = -1

    @classmethod
    def _header(cls, *, linked):
        data = bytearray(fc.SHADER_HEADER_SIZE)
        struct.pack_into("<IIII", data, 0x00, cls.PROGRAM, cls.VERTEX,
                         cls.FRAGMENT, 0)
        struct.pack_into("<Q", data, 0x10, cls.ATTRIBUTES)
        struct.pack_into("<i", data, 0x18, cls.ATTRIBUTE_COUNT)
        if linked:
            for index, location in enumerate(cls.UNIFORM_LOCATIONS):
                struct.pack_into("<i", data,
                                 fc.SHADER_UNIFORM_BASE_OFFSET + 4 * index,
                                 location)
            for index, location in enumerate(cls.TEXTURE_LOCATIONS):
                struct.pack_into("<i", data,
                                 fc.SHADER_TEXTURE_BASE_OFFSET + 4 * index,
                                 location)
            struct.pack_into("<i", data, fc.SHADER_VERTEX_SAMPLER_OFFSET,
                             cls.VERTEX_SAMPLER)
        return bytes(data)

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        entry_header = cls._header(linked=False)
        exit_header = cls._header(linked=True)
        live = make_live_state(
            "_GfxLinkShader", "0x15eb884", caller_rva=0x1511F76, invocation=8,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x6000, "rsi": cls.SHADER, "rax": 0x55},
                "exit": {"rdi": 0x6008, "rsi": 259, "rax": 1},
            },
            memory={
                "entry": {"shader": memory_region(cls.SHADER, entry_header)},
                "exit": {"shader": memory_region(cls.SHADER, exit_header)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    @classmethod
    def _metal_state(cls, mutate=None):
        live = cls._state("metal-live", candidate=True)
        entry = bytearray(cls._header(linked=False))
        struct.pack_into("<II", entry, 0x04, 0, 0)
        exit_header = bytearray(cls._header(linked=True))
        struct.pack_into("<II", exit_header, 0x04, 1, 1)
        struct.pack_into("<i", exit_header, fc.SHADER_UNIFORM_BASE_OFFSET, 0)
        live["observation"]["memory"]["entry"]["shader"]["bytes"] = (
            bytes(entry).hex())
        live["observation"]["memory"]["exit"]["shader"]["bytes"] = (
            exit_header.hex())
        if mutate:
            mutate(live["observation"])
        return live

    def test_location_metadata_and_return_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="shader",
                                   offset=fc.SHADER_UNIFORM_BASE_OFFSET,
                                   value=0),
            lambda o: patch_memory(o, region="shader",
                                   offset=fc.SHADER_TEXTURE_BASE_OFFSET,
                                   value=0xFFFFFFFF),
            lambda o: patch_memory(o, region="shader",
                                   offset=fc.SHADER_VERTEX_SAMPLER_OFFSET,
                                   value=0),
            lambda o: patch_memory(o, region="shader", offset=0x00, value=99),
            lambda o: o["registers"]["exit"].__setitem__("rax", 0),
            lambda o: o["registers"]["entry"].__setitem__("rdi", 0),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.LINK_SHADER_ENTRY, original,
                                    candidate)["disposition"], "divergent")

    def test_metal_representation_matches_original_activity(self):
        original = self._state("gl", candidate=False)
        result = fc.compare_live(fc.LINK_SHADER_ENTRY, original,
                                 self._metal_state())
        self.assertEqual(result["disposition"], "exact", result)
        cases = (
            lambda o: patch_memory(o, region="shader",
                                   offset=fc.SHADER_UNIFORM_BASE_OFFSET,
                                   value=0xFFFFFFFF),
            lambda o: patch_memory(o, region="shader",
                                   offset=fc.SHADER_TEXTURE_BASE_OFFSET,
                                   value=0xFFFFFFFF),
            lambda o: patch_memory(o, region="shader", offset=0x04, value=0),
            lambda o: o["registers"]["exit"].__setitem__("rax", 0),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._metal_state(mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.LINK_SHADER_ENTRY, original,
                                    candidate)["disposition"], "divergent")

    def test_different_location_numbers_with_equal_activity_are_equivalent(self):
        original = self._state("gl", candidate=False)
        candidate = self._metal_state()
        patch_memory(candidate["observation"], region="shader",
                     offset=fc.SHADER_UNIFORM_BASE_OFFSET, value=5)
        assert_exact(self, fc.LINK_SHADER_ENTRY, original, candidate)


class InitializeTextureContractTests(unittest.TestCase):
    """Scoped `_GfxInitializeTexture` header, input and allocation contract."""

    HEADER = 0x7000
    DESCRIPTION = 0x7100
    IMAGE = 0x7200
    WIDTH = 4
    HEIGHT = 4
    THIRD = 1
    FORMAT = 0xB

    @classmethod
    def _description(cls):
        return struct.pack("<IIIII", cls.WIDTH, cls.HEIGHT, cls.THIRD,
                           cls.FORMAT, 0)

    @classmethod
    def _header_exit(cls):
        data = bytearray(fc.INITIALIZE_TEXTURE_HEADER_SIZE)
        struct.pack_into("<I", data, 0x04, 1)
        struct.pack_into("<I", data, 0x1C, 0x8058)
        struct.pack_into("<I", data, 0x20, 0x80E1)
        struct.pack_into("<I", data, 0x24, 0x1401)
        struct.pack_into("<I", data, 0x28, cls.WIDTH)
        struct.pack_into("<I", data, 0x2C, cls.HEIGHT)
        struct.pack_into("<I", data, 0x30, cls.FORMAT)
        struct.pack_into("<I", data, 0x34, 4)
        struct.pack_into("<I", data, 0x38, cls.WIDTH)
        struct.pack_into("<I", data, 0x3C, cls.HEIGHT)
        struct.pack_into("<I", data, 0x40, cls.THIRD)
        return bytes(data)

    @classmethod
    def _image(cls):
        return struct.pack("<IIIII", 0, 0, cls.WIDTH, cls.HEIGHT, 0x40) + \
            b"\0" * 4 + struct.pack("<Q", 0x9000)

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        entry_header = bytes(fc.INITIALIZE_TEXTURE_HEADER_SIZE)
        exit_header = cls._header_exit()
        description = cls._description()
        image = cls._image()
        live = make_live_state(
            "_GfxInitializeTexture", "0x15ec43b", caller_rva=0x15EC663,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x6000, "rsi": cls.HEADER,
                          "rdx": cls.DESCRIPTION, "rcx": cls.IMAGE, "r8": 1},
                "exit": {"rdi": 0x6008, "rsi": 5, "rdx": 4, "rcx": 0x100,
                         "r8": 0x200},
            },
            memory={
                "entry": {
                    "header": memory_region(cls.HEADER, entry_header),
                    "description": memory_region(cls.DESCRIPTION, description),
                    "image0": memory_region(cls.IMAGE, image),
                },
                "exit": {
                    "header": memory_region(cls.HEADER, exit_header),
                    "description": memory_region(cls.DESCRIPTION, description),
                    "image0": memory_region(cls.IMAGE, image),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_texture_index_is_not_a_gl_name(self):
        original = self._state("gl", candidate=False)
        indexed = self._state(
            "metal-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="header", offset=0x04,
                                          value=124))
        assert_exact(self, fc.INITIALIZE_TEXTURE_ENTRY, original, indexed,
                     excluded=["0x4", "0x5", "0x6", "0x7"])
        zero_index = self._state(
            "metal-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="header", offset=0x04,
                                          value=0))
        self.assertEqual(
            fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                            zero_index)["disposition"], "divergent")
        renamed_gl = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="header", offset=0x04,
                                          value=124))
        self.assertEqual(
            fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                            renamed_gl)["disposition"], "divergent")
        changed_payload = self._state(
            "metal-live", candidate=True,
            mutate=lambda o: (
                patch_memory(o, region="header", offset=0x04, value=124),
                patch_memory(o, region="header", offset=0x30, value=6)))
        self.assertEqual(
            fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                            changed_payload)["disposition"], "divergent")

    def test_compressed_format5_bc3_preserves_entry_pixel_fields(self):
        def make_bc3(o):
            patch_memory(o, region="header", phase="entry", offset=0x20,
                         value=0x11223344)
            patch_memory(o, region="header", phase="entry", offset=0x24,
                         value=0x55667788)
            for phase in ("entry", "exit"):
                patch_memory(o, region="description", phase=phase,
                             offset=0x0C, value=5)
                patch_memory(o, region="image0", phase=phase, offset=0x10,
                             value=16)
            patch_memory(o, region="header", offset=0x1C, value=0x83F3)
            patch_memory(o, region="header", offset=0x20, value=0x11223344)
            patch_memory(o, region="header", offset=0x24, value=0x55667788)
            patch_memory(o, region="header", offset=0x30, value=5)
            patch_memory(o, region="header", offset=0x34, value=1)

        original = self._state("gl", candidate=False, mutate=make_bc3)
        candidate = self._state("gl-live", candidate=True, mutate=make_bc3)
        assert_exact(self, fc.INITIALIZE_TEXTURE_ENTRY, original, candidate)

    def test_compressed_mip_chain_records_are_compared(self):
        def make_mip_chain(o):
            patch_memory(o, region="description", phase="entry", offset=0x08,
                         value=8)
            patch_memory(o, region="description", offset=0x08, value=8)
            patch_memory(o, region="description", phase="entry", offset=0x0C,
                         value=5)
            patch_memory(o, region="description", offset=0x0C, value=5)
            patch_memory(o, region="header", offset=0x1C, value=0x83F3)
            patch_memory(o, region="header", offset=0x30, value=5)
            patch_memory(o, region="header", offset=0x34, value=1)
            patch_memory(o, region="header", offset=0x40, value=8)
            o["registers"]["entry"]["r8"] = 8
            records = []
            for level in range(8):
                size = 128 >> level
                payload_size = max(16, (size // 4) * (size // 4) * 16)
                records.append(struct.pack(
                    "<IIIIIIQ", level, 0, size, size, payload_size, 0,
                    0x9000 + level * 0x100))
            raw = b"".join(records)
            for phase in ("entry", "exit"):
                del o["memory"][phase]["image0"]
                o["memory"][phase]["images"] = memory_region(self.IMAGE, raw)

        original = self._state("gl", candidate=False, mutate=make_mip_chain)
        for mode in ("gl-live", "metal-live"):
            candidate = self._state(mode, candidate=True, mutate=make_mip_chain)
            assert_exact(self, fc.INITIALIZE_TEXTURE_ENTRY, original, candidate)
        changed = self._state("gl-live", candidate=True, mutate=make_mip_chain)
        patch_memory(changed["observation"], region="images",
                     offset=6 * 32 + 0x08, value=4, size=4)
        self.assertEqual(
            fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                            changed)["disposition"], "divergent")

    def test_header_description_image_and_count_mutations_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="header", offset=0x1C,
                                   value=0x83F3),
            lambda o: patch_memory(o, region="header", offset=0x0C,
                                   value=0xFF),
            lambda o: patch_memory(o, region="header", offset=0x34, value=7),
            lambda o: patch_memory(o, region="description", offset=0,
                                   value=8),
            lambda o: patch_memory(o, region="image0", offset=0x10,
                                   value=0x10),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True,
                                        mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                                    candidate)["disposition"], "divergent")
        unsupported = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: o["registers"]["entry"].__setitem__("r8", 2))
        self.assertEqual(
            fc.compare_live(fc.INITIALIZE_TEXTURE_ENTRY, original,
                            unsupported)["disposition"], "unsupported")


class UpdateVertexBufferContractTests(unittest.TestCase):
    """Scoped `_GfxUpdateVertexBuffer` upload, attribute and dirty contract."""

    HANDLE = 0x1000
    MASTER = 0x2000
    BUFFER = 0x3000
    DATA = 0x4000
    SHADER = 0x5000
    STRIDE = 8
    COUNT = 240
    NAME = 0x7E

    @classmethod
    def _master(cls, *, dirty):
        data = bytearray(b"\xA5" * fc.UPDATE_VERTEX_BUFFER_MASTER_SIZE)
        struct.pack_into("<Q", data, 0x00, cls.HANDLE)
        struct.pack_into("<Q", data, 0x70, cls.SHADER)
        data[0x170] = dirty
        return bytes(data)

    @classmethod
    def _state(cls, mode, *, candidate, name=None, dirty_exit=1, mutate=None):
        if name is None:
            name = cls.NAME
        buffer = struct.pack("<III", cls.STRIDE, cls.COUNT, name)
        live = make_live_state(
            "_GfxUpdateVertexBuffer", "0x15ebd81", caller_rva=0x14D2BFA,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": cls.BUFFER,
                          "rdx": cls.DATA, "rcx": 0xFFFFFFFF,
                          "r8": 0, "r9": 0},
                "exit": {"rdi": 0, "rsi": 0, "rdx": 0, "rcx": 0,
                         "r8": 0, "r9": 0},
            },
            memory={
                "entry": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.MASTER)),
                    "master": memory_region(
                        cls.MASTER, cls._master(dirty=0)),
                    "buffer": memory_region(cls.BUFFER, buffer),
                },
                "exit": {
                    "handle": memory_region(
                        cls.HANDLE, struct.pack("<Q", cls.MASTER)),
                    "master": memory_region(
                        cls.MASTER, cls._master(dirty=dirty_exit)),
                    "buffer": memory_region(cls.BUFFER, buffer),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_indices_are_identity_roles(self):
        original = self._state("gl", candidate=False)
        for index in (0, 7):
            assert_exact(self, fc.UPDATE_VERTEX_BUFFER_ENTRY, original,
                         self._state("metal-live", candidate=True, name=index))

    def test_dirty_byte_must_be_set_and_other_state_preserved(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="master", offset=0x170,
                                   value=0, size=1),
            lambda o: patch_memory(o, region="master", offset=0x70,
                                   value=0x6000, size=8),
            lambda o: patch_memory(o, region="master", offset=0x08, value=9),
            lambda o: patch_memory(o, region="buffer", offset=0, value=16),
            lambda o: patch_memory(o, region="handle", offset=0,
                                   value=self.HANDLE, size=8),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                self.assertEqual(
                    fc.compare_live(fc.UPDATE_VERTEX_BUFFER_ENTRY, original,
                                    candidate)["disposition"], "divergent")

    def test_upload_inputs_and_domain_are_checked(self):
        original = self._state("gl", candidate=False)
        for field, value in (("rcx", 120), ("rcx", 0), ("r8", 16),
                             ("r9", 1), ("rdx", 0)):
            with self.subTest(field=field, value=value):
                candidate = self._state(
                    "gl-live", candidate=True,
                    mutate=lambda o, field=field, value=value:
                    o["registers"]["entry"].__setitem__(field, value))
                result = fc.compare_live(fc.UPDATE_VERTEX_BUFFER_ENTRY,
                                         original, candidate)
                expected = ("unsupported" if value == 0 and field == "rdx"
                            else "divergent")
                self.assertEqual(result["disposition"], expected, result)
        no_name = self._state("gl-live", candidate=True, name=0)
        self.assertEqual(
            fc.compare_live(fc.UPDATE_VERTEX_BUFFER_ENTRY, original,
                            no_name)["disposition"], "unsupported")


class UpdateIndexBufferContractTests(unittest.TestCase):
    """Scoped `_GfxUpdateIndexBuffer` count fallback and header contract."""

    BUFFER = 0x4000
    DATA = 0x8000

    @classmethod
    def _state(cls, mode, *, candidate, count_arg=0xFFFFFFFF, buffer_count=636,
               name=0xC5F, mutate=None):
        buffer = struct.pack("<II", buffer_count, name)
        live = make_live_state(
            "_GfxUpdateIndexBuffer", "0x15ec23c", caller_rva=0x11A2A9F,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x1000, "rsi": cls.BUFFER,
                          "rdx": cls.DATA, "rcx": count_arg},
                "exit": {"rdi": 0, "rsi": 0, "rdx": 0, "rcx": 0},
            },
            memory={
                "entry": {"buffer": memory_region(cls.BUFFER, buffer)},
                "exit": {"buffer": memory_region(cls.BUFFER, buffer)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_count_selection_and_fallback_are_compared(self):
        original = self._state("gl", candidate=False)
        for count_arg in (0, 1, 636):
            candidate = self._state("gl-live", candidate=True,
                                    count_arg=count_arg)
            self.assertEqual(
                fc.compare_live(fc.UPDATE_INDEX_BUFFER_ENTRY, original,
                                candidate)["disposition"], "divergent")

    def test_index_buffer_header_and_domain_are_checked(self):
        original = self._state("gl", candidate=False)
        for mutate, expected in (
                (lambda o: o["registers"]["entry"].__setitem__("rcx", 10),
                 "divergent"),
                (lambda o: o["registers"]["entry"].__setitem__("rdx", 0),
                 "unsupported"),
                (lambda o: patch_memory(o, region="buffer", offset=0,
                                        value=635), "divergent"),
                (lambda o: patch_memory(o, region="buffer", offset=4,
                                        value=0xC60), "divergent")):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.UPDATE_INDEX_BUFFER_ENTRY, original,
                                candidate)["disposition"], expected)
        no_name = self._state("gl-live", candidate=True, name=0)
        self.assertEqual(
            fc.compare_live(fc.UPDATE_INDEX_BUFFER_ENTRY, original,
                            no_name)["disposition"], "unsupported")
        empty = self._state("gl-live", candidate=True, buffer_count=0)
        self.assertEqual(
            fc.compare_live(fc.UPDATE_INDEX_BUFFER_ENTRY, original,
                            empty)["disposition"], "unsupported")


class OnResetMasterContextContractTests(unittest.TestCase):
    """Scoped `_GfxOnResetMasterContext` master snapshot contract."""

    MASTER = 0x6000

    @staticmethod
    def _state(mode, *, candidate, blend=None, depth=None, raster=None,
               slots=None, exit_slots=None, other=b"\x00" * 0x10):
        master = bytearray(0x198)
        struct.pack_into("<Q", master, 0, OnResetMasterContextContractTests.MASTER)
        if blend is None:
            blend = bytes(range(0x24))
        if depth is None:
            depth = bytes((i + 1) & 0xFF for i in range(0x24))
        if raster is None:
            raster = bytes((0x80 + i) & 0xFF for i in range(0x10))
        master[0x0C:0x30] = blend
        master[0x30:0x54] = depth
        master[0x54:0x64] = raster
        if slots is None:
            slots = (0x7000, 0x7100, 0x7200)
        if exit_slots is None:
            exit_slots = slots
        for offset, pointer in zip((0x80, 0x88, 0x90), slots):
            struct.pack_into("<Q", master, offset, pointer)
        master[0x64:0x74] = other
        leaving = bytearray(master)
        for offset, pointer in zip((0x80, 0x88, 0x90), exit_slots):
            struct.pack_into("<Q", leaving, offset, pointer)
        live = make_live_state(
            "_GfxOnResetMasterContext", "0x15ea49b", caller_rva=0x149B444,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": OnResetMasterContextContractTests.MASTER},
                "exit": {"rdi": 2304},
            },
            memory={
                "entry": {
                    "master": memory_region(
                        OnResetMasterContextContractTests.MASTER, bytes(master))},
                "exit": {
                    "master": memory_region(
                        OnResetMasterContextContractTests.MASTER, bytes(leaving))},
            })
        return live

    def test_reset_master_snapshots_are_exact(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.ON_RESET_MASTER_CONTEXT_ENTRY, original,
            self._state("gl-live", candidate=True))
        assert_exact(
            self, fc.ON_RESET_MASTER_CONTEXT_ENTRY, original,
            self._state("metal-live", candidate=True))

    def test_reset_master_checks_snapshots_and_preservation(self):
        original = self._state("gl", candidate=False)
        changed = self._state(
            "gl-live", candidate=True, raster=bytes(0x10))
        result = fc.compare_live(
            fc.ON_RESET_MASTER_CONTEXT_ENTRY, original, changed)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ON_RESET_MASTER_EFFECTS))
        slot_moved = self._state(
            "gl-live", candidate=True,
            slots=(0x7000, 0x7100, 0x7200),
            exit_slots=(0x7000, 0x7100, 0x7300))
        result = fc.compare_live(
            fc.ON_RESET_MASTER_CONTEXT_ENTRY, original, slot_moved)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ON_RESET_MASTER_EFFECTS))


class DestroyVertexBufferContractTests(unittest.TestCase):
    FREE_RETURN = {"header": 0x5000, "pc": 0x100000300, "rsp": 0x8000, "thread": 7}

    @staticmethod
    def _state(mode, candidate):
        header = struct.pack("<III", 1, 36000, {"gl": 7, "gl-live": 9, "metal-live": 0}[mode])
        return make_live_state(
            "_GfxDestroyVertexBuffer", fc.DESTROY_VERTEX_BUFFER_ENTRY,
            caller_rva=0x14d443b, mode=mode, candidate=candidate,
            registers={"entry": {"rdi": 0x5000}, "exit": {}},
            memory={"entry": {"header": memory_region(0x5000, header)},
                    "exit": {"header": memory_region(0x5000, bytes(12))}},
            observation_extra={"thread_id": 7, "exit_rsp": 0x8100, "vertex_buffer_lifetime": {
                "header_address": 0x5000, "header": header.hex(),
                "free_returns": [DestroyVertexBufferContractTests.FREE_RETURN.copy()],
                "before": 0x7001, "after": 0x7000}})

    def test_free_and_retirement_require_independent_direct_evidence(self):
        original = self._state("gl", False)
        for change, expected, finding in (
            (None, "incomplete", "direct vertex-buffer lifetime"),
            ({"free_returns": None}, "incomplete", "allocator free"),
            ({"free_returns": []}, "divergent", "free of the input header"),
            ({"free_returns": [self.FREE_RETURN] * 2}, "divergent", "free of the input header"),
            ({"free_returns": [dict(self.FREE_RETURN, header=0x6000)]},
             "incomplete", "does not match the header"),
            ({"free_returns": [dict(self.FREE_RETURN, thread=8)]},
             "incomplete", "does not match the header"),
            ({"header_address": 0x6000}, "incomplete", "identity is not RDI"),
            ({"after": None}, "incomplete", "slot liveness"),
            ({"after": 0x8000}, "incomplete", "one context"),
            ({"after": 0x7001}, "divergent", "remained live"),
            ({"before": 0x7000}, "incomparable", "not live at entry"),
            ({"header": struct.pack("<III", 2, 36000, 9).hex()}, "divergent", "headers differ"),
            ({"header": struct.pack("<III", 1, 36001, 9).hex()}, "divergent", "headers differ"),
        ):
            for mode in ("gl-live", "metal-live"):
                with self.subTest(change=change, mode=mode):
                    candidate = self._state(mode, True)
                    observation = candidate["observation"]
                    if change is None:
                        del observation["vertex_buffer_lifetime"]
                        observation["memory"]["exit"]["header"]["bytes"] = None
                    else:
                        observation["vertex_buffer_lifetime"].update(change)
                    result = fc.compare_live(fc.DESTROY_VERTEX_BUFFER_ENTRY, original, candidate)
                    self.assertEqual(result["disposition"], expected)
                    self.assertIn(finding, " ".join(result["findings"]))
                    if expected == "divergent":
                        self.assertEqual(result["failed_effects"], ["vertex-buffer-release"])

    def test_settlement_rechecks_previously_credited_release(self):
        root = support.scratch(self).resolve()
        reviewed_sha = trace.sha256_file(Path(fc.__file__))
        revision = "a" * 40
        states = {}

        def add(acquisition, mode, candidate):
            item = {"entry": fc.DESTROY_VERTEX_BUFFER_ENTRY, "mode": mode,
                    "acquisition": acquisition, "invocation": 1,
                    "library_sha256": "b" * 64, "request_sha256": "c" * 64,
                    "observation_sha256": "d" * 64}
            state = self._state(mode, candidate)
            state["record"] = item
            state["request"]["library"] = {"sha256": item["library_sha256"]}
            state["source"] = {"build_current": True}
            states[acquisition] = state
            return item

        release = [add("release-gl", "gl", False), add("release-gl-live", "gl-live", True)]
        candidate_contract = root / "validation/function_compare.py"
        candidate_contract.parent.mkdir(parents=True)
        candidate_contract.write_bytes(b"candidate comparator")
        candidate_sha = trace.sha256_file(candidate_contract)

        def provisional(name, reference_item, candidate_item):
            path = root / f"{name}.json"
            path.write_text(json.dumps({
                "disposition": "divergent", "findings": ["negative control"],
                "failed_effects": ["vertex-buffer-release"],
                "identity": {"contract_sha256": candidate_sha,
                             "reference": reference_item,
                             "candidate": candidate_item,
                             "reference_invocation": reference_item["invocation"],
                             "candidate_invocation": candidate_item["invocation"],
                             "invocation_correspondence": "explicit_shift"
                                 if reference_item["invocation"] != candidate_item["invocation"]
                                 else "equal"}}))
            return {"id": name, "reviewed": False, "revision": revision,
                    "contract": candidate_sha, "observations": release,
                    "effects": ["vertex-buffer-release"], "controls": str(path)}

        def plan(*records):
            return {"workspace": str(root), "revision": revision,
                    "reviewedContract": reviewed_sha,
                    "libraries": {"gl-live": "gl"}, "records": list(records)}

        name_reference = add("name-gl", "gl", False)
        name_candidate = add("name-gl-live", "gl-live", True)
        states["name-gl-live"]["observation"]["vertex_buffer_lifetime"]["header"] = struct.pack(
            "<III", 1, 36000, 99).hex()
        stale = provisional("stale-control", name_reference, name_candidate)
        live_reference = add("live-gl", "gl", False)
        live_candidate = add("live-gl-live", "gl-live", True)
        witness = states["live-gl-live"]["observation"]["vertex_buffer_lifetime"]
        witness["after"] = witness["before"]
        live_control = provisional("live-control", live_reference, live_candidate)
        reviewed = {"id": "release", "reviewed": True, "revision": revision,
                    "contract": reviewed_sha, "observations": release,
                    "effects": ["vertex-buffer-release"]}
        release_plan = plan(reviewed)
        with (mock.patch.object(fc.artifacts, "source", return_value={"head": revision}),
              mock.patch.object(fc.artifacts, "_git_observation", return_value=""),
              mock.patch.object(fc, "_library_state", return_value=("b" * 64, None)),
              mock.patch.object(trace, "admit_acquisition",
                                side_effect=lambda acquisition, **_: states[acquisition])):
            self.assertEqual(fc.progress_proof(release_plan), ["release"])
            rejected = {}
            self.assertEqual(fc.progress_proof(plan(reviewed, stale), rejected), ["release"])
            self.assertIn("negative control no longer satisfies", rejected["stale-control"])
            self.assertEqual(fc.progress_proof(plan(reviewed, live_control)), ["release", "live-control"])
            live_candidate["invocation"] = states["live-gl-live"]["observation"]["invocation"] = 2
            shifted = provisional("shifted-control", live_reference, live_candidate)
            self.assertEqual(fc.progress_proof(plan(reviewed, shifted)), ["release", "shifted-control"])
            witness = states["release-gl-live"]["observation"].pop("vertex_buffer_lifetime")
            rejected = {}
            self.assertEqual(fc.progress_proof(release_plan, rejected), [])
            self.assertIn("direct vertex-buffer lifetime", rejected["release"])
            witness["after"] = witness["before"]
            states["release-gl-live"]["observation"]["vertex_buffer_lifetime"] = witness
            self.assertEqual(fc.progress_proof(release_plan, rejected), [])
            self.assertIn("remained live", rejected["release"])


class AddVertexShaderContractTests(unittest.TestCase):
    """Scoped `_GfxAddVertexShader` stage-slot transition contract."""

    HEADER = 0x5000
    PROGRAM = 1
    STAGE = 2

    @staticmethod
    def _state(mode, *, candidate, stage=None, other=0, returned=1,
               initial_stage=0):
        if stage is None:
            stage = AddVertexShaderContractTests.STAGE
        head = struct.pack("<II", AddVertexShaderContractTests.PROGRAM,
                           initial_stage)
        opening = head + struct.pack("<I", 0)
        closing = struct.pack("<II", AddVertexShaderContractTests.PROGRAM,
                              stage) + struct.pack("<I", other)
        live = make_live_state(
            "_GfxAddVertexShader", "0x15eafae", caller_rva=0x15EB3E5,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x2000, "rsi": AddVertexShaderContractTests.HEADER,
                          "rdx": 0x7000, "rax": 0},
                "exit": {"rax": returned, "rdi": 0},
            },
            memory={
                "entry": {
                    "header": memory_region(AddVertexShaderContractTests.HEADER,
                                            opening)},
                "exit": {
                    "header": memory_region(AddVertexShaderContractTests.HEADER,
                                            closing)},
            })
        return live

    def test_vertex_shader_stage_transition_is_exact(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.ADD_VERTEX_SHADER_ENTRY, original,
            self._state("gl-live", candidate=True))
        assert_exact(
            self, fc.ADD_VERTEX_SHADER_ENTRY, original,
            self._state("metal-live", candidate=True, stage=0),
            excluded=[hex(i) for i in range(4, 8)])

    def test_vertex_shader_stage_checks_slot_and_return(self):
        original = self._state("gl", candidate=False)
        wrong_slot = self._state("gl-live", candidate=True, stage=3, other=3)
        result = fc.compare_live(fc.ADD_VERTEX_SHADER_ENTRY, original,
                                 wrong_slot)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ADD_VERTEX_SHADER_EFFECTS))
        failed = self._state("gl-live", candidate=True, stage=0, returned=0)
        result = fc.compare_live(fc.ADD_VERTEX_SHADER_ENTRY, original, failed)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ADD_VERTEX_SHADER_EFFECTS))


class AddPixelShaderContractTests(unittest.TestCase):
    """Scoped `_GfxAddPixelShader` stage-slot transition contract."""

    HEADER = 0x5000
    PROGRAM = 1
    STAGE = 3

    @staticmethod
    def _state(mode, *, candidate, stage=None, vertex=0, vertex_entry=0,
               returned=1):
        if stage is None:
            stage = AddPixelShaderContractTests.STAGE
        opening = struct.pack(
            "<III", AddPixelShaderContractTests.PROGRAM, vertex_entry, 0)
        closing = struct.pack(
            "<III", AddPixelShaderContractTests.PROGRAM, vertex, stage)
        live = make_live_state(
            "_GfxAddPixelShader", "0x15eb425", caller_rva=0x15EB844,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x2000,
                          "rsi": AddPixelShaderContractTests.HEADER,
                          "rdx": 0x7000, "rax": 0},
                "exit": {"rax": returned, "rdi": 0},
            },
            memory={
                "entry": {
                    "header": memory_region(
                        AddPixelShaderContractTests.HEADER, opening)},
                "exit": {
                    "header": memory_region(
                        AddPixelShaderContractTests.HEADER, closing)},
            })
        return live

    def test_pixel_shader_stage_transition_is_exact(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.ADD_PIXEL_SHADER_ENTRY, original,
            self._state("gl-live", candidate=True))
        assert_exact(
            self, fc.ADD_PIXEL_SHADER_ENTRY, original,
            self._state("metal-live", candidate=True, stage=0),
            excluded=[hex(i) for i in range(12)])

    def test_pixel_shader_metal_cli_backend_identity_projection(self):
        # Real startup sequence: original already stored the vertex GL shader
        # name 2 at +0x04; Metal keeps its stage in the backend record and its
        # header still has zero at +0x04 when the pixel stage is added.
        original = self._state(
            "gl", candidate=False, vertex_entry=2, vertex=2)
        assert_exact(
            self, fc.ADD_PIXEL_SHADER_ENTRY, original,
            self._state("gl-live", candidate=True, vertex_entry=2, vertex=2))
        metal = self._state(
            "metal-live", candidate=True, stage=0, vertex_entry=0, vertex=0)
        assert_exact(
            self, fc.ADD_PIXEL_SHADER_ENTRY, original, metal,
            excluded=[hex(i) for i in range(12)])
        failed = self._state(
            "metal-live", candidate=True, stage=0, vertex_entry=0, vertex=0,
            returned=0)
        result = fc.compare_live(fc.ADD_PIXEL_SHADER_ENTRY, original, failed)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ADD_PIXEL_SHADER_EFFECTS))

    def test_pixel_shader_stage_checks_slot_and_return(self):
        original = self._state("gl", candidate=False)
        wrong_slot = self._state(
            "gl-live", candidate=True, stage=0, vertex=3)
        result = fc.compare_live(fc.ADD_PIXEL_SHADER_ENTRY, original,
                                 wrong_slot)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ADD_PIXEL_SHADER_EFFECTS))
        failed = self._state(
            "gl-live", candidate=True, stage=0, returned=0)
        result = fc.compare_live(fc.ADD_PIXEL_SHADER_ENTRY, original, failed)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.ADD_PIXEL_SHADER_EFFECTS))


class CreateShaderContractTests(unittest.TestCase):
    """Scoped `_GfxCreateShader` initial program and stage-flag contract."""

    HANDLE = 0x2000
    OBJECT = 0x5000
    PROGRAM = 1

    @staticmethod
    def _state(mode, *, candidate, program=None, flags=None, mutate=None):
        if program is None:
            program = CreateShaderContractTests.PROGRAM
        if flags is None:
            flags = bytes(8)
        header = struct.pack("<I", program) + flags
        live = make_live_state(
            "_GfxCreateShader", "0x15eae97", caller_rva=0x1511E8D,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": CreateShaderContractTests.HANDLE, "rax": 0},
                "exit": {"rax": CreateShaderContractTests.OBJECT, "rdi": 0},
            },
            memory={"exit": {
                "object": memory_region(
                    CreateShaderContractTests.OBJECT, header)}})
        if mutate:
            mutate(live["observation"])
        return live

    def test_shader_initial_header_is_exact_and_identity_projected(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.CREATE_SHADER_ENTRY, original,
            self._state("gl-live", candidate=True))
        for program in (0, 7):
            assert_exact(
                self, fc.CREATE_SHADER_ENTRY, original,
                self._state("metal-live", candidate=True, program=program),
                excluded=["0x0", "0x1", "0x2", "0x3"])

    def test_shader_initial_header_checks_identity_and_flags(self):
        original = self._state("gl", candidate=False)
        no_program = self._state("gl-live", candidate=True, program=0)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SHADER_ENTRY, original,
                            no_program)["disposition"], "unsupported")
        other_program = self._state("gl-live", candidate=True, program=2)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SHADER_ENTRY, original,
                            other_program)["disposition"], "divergent")
        nonzero_flags = self._state(
            "gl-live", candidate=True, flags=b"\x00\x00\x00\x00\x01\x00\x00\x00")
        result = fc.compare_live(fc.CREATE_SHADER_ENTRY, original,
                                 nonzero_flags)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"],
                         list(fc.CREATE_SHADER_EFFECTS))


class DestroyShaderContractTests(unittest.TestCase):
    """Scoped `_GfxDestroyShader` linked-header release contract."""

    HEADER = 0x4000
    ATTRIBUTES = 0x8000

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        metal = mode == "metal-live"
        header = bytearray(fc.SHADER_HEADER_SIZE)
        struct.pack_into("<I", header, 0x00, 101 if metal else 301)
        struct.pack_into("<I", header, 0x04, 1 if metal else 302)
        struct.pack_into("<I", header, 0x08, 1 if metal else 303)
        struct.pack_into("<Q", header, 0x10, cls.ATTRIBUTES)
        struct.pack_into("<I", header, 0x18, 2)
        uniform = [1, 30, -1, -1, -1, -1]
        sampler = [0, 45, 38, 40, 25, 43, -1, 26, 39, 24, 41, 29,
                   28, 44, 27, 42]
        for index, location in enumerate(uniform):
            stored = (0 if metal else location) if location >= 0 else -1
            struct.pack_into("<i", header, 0x1C + 4 * index, stored)
        for index, location in enumerate(sampler):
            stored = (0 if metal else location) if location >= 0 else -1
            struct.pack_into("<i", header, 0x34 + 4 * index, stored)
        struct.pack_into("<i", header, 0x74, -1)
        exit_header = bytes([0xA5 if metal else 0x5A]) * fc.SHADER_HEADER_SIZE
        live = make_live_state(
            "_GfxDestroyShader", "0x15ebb1c", caller_rva=0x1511E7D,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HEADER},
                "exit": {"rdi": 128, "rax": 0},
            },
            memory={
                "entry": {"header": memory_region(cls.HEADER, header)},
                "exit": {"header": memory_region(cls.HEADER, exit_header)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_destroy_shader_checks_entry_header_and_domain(self):
        original = self._state("gl", candidate=False)

        def patch(offset, value, size=4):
            return lambda o: patch_memory(
                o, region="header", phase="entry", offset=offset,
                value=value, size=size)

        for mutate in (
                patch(0x18, 1),
                patch(0x10, 0, 8),
                patch(0x1C, -1),
                patch(0x34, -1),
                patch(0x0C, 7),
                patch(0x18, -1)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.DESTROY_SHADER_ENTRY, original,
                                candidate)["disposition"], "divergent")
        no_program = self._state("gl-live", candidate=True,
                                 mutate=patch(0, 0))
        self.assertEqual(
            fc.compare_live(fc.DESTROY_SHADER_ENTRY, original,
                            no_program)["disposition"], "unsupported")


class BeginSceneContractTests(unittest.TestCase):
    """Scoped `_GfxBeginScene` shader clearing, attribute and blend contract."""

    MASTER = 0x2000
    SHADER = 0x6000

    @staticmethod
    def _master(*, shader, shadow):
        data = bytearray(0x198)
        struct.pack_into("<Q", data, 0, BeginSceneContractTests.MASTER)
        data[0x0C:0x30] = shadow
        struct.pack_into("<Q", data, 0x70, shader)
        return bytes(data)

    @classmethod
    def _state(cls, mode, *, candidate, shader=None, exit_shader=0,
               entry_shadow=None, exit_shadow=None, mutate=None):
        if shader is None:
            shader = cls.SHADER
        if entry_shadow is None:
            entry_shadow = bytes(range(0x0C, 0x30))
        if exit_shadow is None:
            exit_shadow = bytes(range(0x0C, 0x30))
        live = make_live_state(
            "_GfxBeginScene", "0x15ea6df", caller_rva=0x149D229, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rax": 0},
                "exit": {"rdi": 0, "rax": 1},
            },
            memory={
                "entry": {"master": memory_region(
                    cls.MASTER, cls._master(shader=shader,
                                            shadow=entry_shadow))},
                "exit": {"master": memory_region(
                    cls.MASTER, cls._master(shader=exit_shader,
                                            shadow=exit_shadow))},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_empty_shader_scene_is_exact(self):
        original = self._state("gl", candidate=False, shader=0, exit_shader=0)
        for mode in ("gl-live", "metal-live"):
            assert_exact(
                self, fc.BEGIN_SCENE_ENTRY, original,
                self._state(mode, candidate=True, shader=0, exit_shader=0))

    def test_begin_scene_requires_clearing_shader_and_preserving_master(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="master", offset=0x70,
                                   data=struct.pack("<Q", self.SHADER)),
            lambda o: patch_memory(o, region="master", offset=0x0C,
                                   data=b"\xAA" * 0x24),
            lambda o: patch_memory(o, region="master", offset=0x180,
                                   data=b"\x01"),
            lambda o: patch_memory(o, region="master", offset=0x00,
                                   data=struct.pack("<Q", self.MASTER + 8)),
        )
        for mutate in cases:
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.BEGIN_SCENE_ENTRY, original,
                                candidate)["disposition"], "divergent")


class CreateVertexBufferContractTests(unittest.TestCase):
    """Scoped `_GfxCreateVertexBuffer` header and GL/backend identity contract."""

    DATA = 0x4000
    HEADER = 0x5000
    STRIDE = 12
    COUNT = 64
    USAGE = 1
    NAME = 0xBE

    @staticmethod
    def _state(mode, *, candidate, name=None, count=None, stride=None,
               usage=None, header_count=None, header_stride=None,
               mutate=None):
        if name is None:
            name = CreateVertexBufferContractTests.NAME
        if count is None:
            count = CreateVertexBufferContractTests.COUNT
        if stride is None:
            stride = CreateVertexBufferContractTests.STRIDE
        if usage is None:
            usage = CreateVertexBufferContractTests.USAGE
        if header_count is None:
            header_count = count
        if header_stride is None:
            header_stride = stride
        header = struct.pack("<III", header_stride, header_count, name)
        live = make_live_state(
            "_GfxCreateVertexBuffer", "0x15ebcb3", caller_rva=0x14D44E4,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x2000, "rsi": 0x4000, "rdx": count,
                          "rcx": stride, "r8": usage, "r9": 0, "rax": 0},
                "exit": {"rax": 0x5000, "rdi": 0, "rsi": 0, "rdx": 0,
                         "rcx": 0, "r8": 0, "r9": 0},
            },
            memory={"exit": {
                "header": memory_region(0x5000, header)}})
        if mutate:
            mutate(live["observation"])
        return live

    def test_vertex_buffer_exact_and_metal_identity_roles(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.CREATE_VERTEX_BUFFER_ENTRY, original,
            self._state("gl-live", candidate=True))
        for index in (0, 7):
            assert_exact(
                self, fc.CREATE_VERTEX_BUFFER_ENTRY, original,
                self._state("metal-live", candidate=True, name=index),
                excluded=["0x8", "0x9", "0xa", "0xb"])

    def test_vertex_buffer_checks_arguments_header_and_domain(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: o["registers"]["entry"].__setitem__("rdi", 0),
                lambda o: o["registers"]["entry"].__setitem__("rsi", 0),
                lambda o: patch_memory(o, region="header", phase="exit",
                                       offset=0, value=11),
                lambda o: patch_memory(o, region="header", phase="exit",
                                       offset=4, value=65),
                lambda o: o["registers"]["entry"].__setitem__("r8", 0)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            result = fc.compare_live(fc.CREATE_VERTEX_BUFFER_ENTRY, original,
                                     candidate)
            self.assertEqual(result["disposition"], "divergent", result)
            self.assertEqual(result["failed_effects"],
                             list(fc.CREATE_VERTEX_BUFFER_EFFECTS))
        mismatch = self._state("gl-live", candidate=True, header_count=1)
        self.assertEqual(
            fc.compare_live(fc.CREATE_VERTEX_BUFFER_ENTRY, original,
                            mismatch)["disposition"], "divergent")
        no_name = self._state("gl-live", candidate=True, name=0)
        self.assertEqual(
            fc.compare_live(fc.CREATE_VERTEX_BUFFER_ENTRY, original,
                            no_name)["disposition"], "unsupported")


class CreateIndexBufferContractTests(unittest.TestCase):
    """Scoped `_GfxCreateIndexBuffer` header and GL/backend identity contract."""

    HANDLE = 0x1000
    DATA = 0x4000
    HEADER = 0x5000
    COUNT = 8922
    NAME = 0xAE

    @staticmethod
    def _state(mode, *, candidate, name=None, count=None, header_count=None,
               mutate=None):
        if name is None:
            name = CreateIndexBufferContractTests.NAME
        if count is None:
            count = CreateIndexBufferContractTests.COUNT
        if header_count is None:
            header_count = count
        header = struct.pack("<II", header_count, name)
        live = make_live_state(
            "_GfxCreateIndexBuffer", "0x15ec154", caller_rva=0x14BFA60,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": 0x2000, "rsi": 0x4000, "rdx": count,
                          "rcx": 0, "rax": count},
                "exit": {"rax": 0x5000, "rdi": 0, "rsi": 0, "rdx": 0,
                         "rcx": 0},
            },
            memory={"exit": {
                "header": memory_region(0x5000, header)}})
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_indices_are_identity_roles(self):
        original = self._state("gl", candidate=False)
        for index in (0, 7):
            assert_exact(
                self, fc.CREATE_INDEX_BUFFER_ENTRY, original,
                self._state("metal-live", candidate=True, name=index),
                excluded=["0x4", "0x5", "0x6", "0x7"])

    def test_create_index_buffer_checks_count_identity_and_domain(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: o["registers"]["entry"].__setitem__("rsi", 0),
                lambda o: o["registers"]["entry"].__setitem__("rdi", 0)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.CREATE_INDEX_BUFFER_ENTRY, original,
                                candidate)["disposition"], "divergent")
        mismatch = self._state("gl-live", candidate=True, header_count=1)
        self.assertEqual(
            fc.compare_live(fc.CREATE_INDEX_BUFFER_ENTRY, original,
                            mismatch)["disposition"], "divergent")
        no_name = self._state("gl-live", candidate=True, name=0)
        self.assertEqual(
            fc.compare_live(fc.CREATE_INDEX_BUFFER_ENTRY, original,
                            no_name)["disposition"], "unsupported")


class ClearTextureContractTests(unittest.TestCase):
    """Scoped `_GfxClearTexture` header cleanup and GL/backend identity contract."""

    HEADER = 0x6000
    NAME = 0x02

    @staticmethod
    def _state(mode, *, candidate, name=None, tail=None, exit_bytes=None,
               mutate=None):
        if name is None:
            name = ClearTextureContractTests.NAME
        if tail is None:
            tail = b"\0" * 20
        entry_data = bytearray(struct.pack("<II", 1, name) + tail)
        if exit_bytes is None:
            exit_data = bytearray(entry_data)
            exit_data[4:8] = b"\0" * 4
            exit_data[0x0C:0x10] = b"\0" * 4
        else:
            exit_data = bytearray(exit_bytes)
        live = make_live_state(
            "_GfxClearTexture", "0x15ec836", caller_rva=0x15EC827, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": ClearTextureContractTests.HEADER, "rax": 0},
                "exit": {"rdi": 0, "rax": 0},
            },
            memory={
                "entry": {"header": memory_region(
                    ClearTextureContractTests.HEADER, entry_data)},
                "exit": {"header": memory_region(
                    ClearTextureContractTests.HEADER, exit_data)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_texture_index_is_an_identity_role(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.CLEAR_TEXTURE_ENTRY, original,
            self._state("metal-live", candidate=True, name=0x155),
            excluded=[hex(i) for i in range(0x04, 0x18)])

    def test_clear_texture_checks_transform_and_identity(self):
        original = self._state("gl", candidate=False)
        bad_exit = bytearray(struct.pack("<II", 1, 0) + b"\0" * 20)
        bad_exit[4:8] = struct.pack("<I", 2)
        candidate = self._state("gl-live", candidate=True,
                                exit_bytes=bytes(bad_exit))
        self.assertEqual(
            fc.compare_live(fc.CLEAR_TEXTURE_ENTRY, original,
                            candidate)["disposition"], "divergent")
        flag_tail = bytearray(20)
        flag_tail[0x11] = 1
        flagged = self._state("gl-live", candidate=True,
                              tail=bytes(flag_tail))
        self.assertEqual(
            fc.compare_live(fc.CLEAR_TEXTURE_ENTRY, original,
                            flagged)["disposition"], "divergent")
        no_name = self._state("gl-live", candidate=True, name=0)
        self.assertEqual(
            fc.compare_live(fc.CLEAR_TEXTURE_ENTRY, original,
                            no_name)["disposition"], "unsupported")


class ClearContractTests(unittest.TestCase):
    """Scoped `_GfxClear` input and master-preservation contract."""

    HANDLE = 0x1000
    MASTER = 0x2000
    COLOR = 0x7000

    @classmethod
    def _state(cls, mode, *, candidate, flags=7, color_pointer=0,
               color_bytes=None, mutate=None):
        master = bytearray(0x130)
        struct.pack_into("<Q", master, 0, cls.MASTER)
        struct.pack_into("<I", master, 0xA0, 1728)
        struct.pack_into("<I", master, 0xA4, 1117)
        struct.pack_into("<I", master, 0xAC, 1117)
        struct.pack_into("<I", master, 0xB0, 1728)
        master[0x2C:0x30] = b"\x01\x01\x01\x01"
        struct.pack_into("<I", master, 0x40, 0)
        master[0x60] = 0
        entry_memory = {"master": memory_region(cls.MASTER, master)}
        exit_memory = {"master": memory_region(cls.MASTER, master)}
        if color_pointer != 0:
            payload = b"\0" * 16 if color_bytes is None else color_bytes
            entry_memory["color"] = memory_region(color_pointer, payload)
            exit_memory["color"] = memory_region(color_pointer, payload)
        live = make_live_state(
            "_GfxClear", "0x15ea552", caller_rva=0x146E986, invocation=2,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": flags,
                          "rdx": color_pointer},
                "exit": {"rdi": 0, "rsi": 0, "rdx": 0},
            },
            memory={"entry": entry_memory, "exit": exit_memory})
        if mutate:
            mutate(live["observation"])
        return live

    def test_clear_and_caller_colour_region_are_exact(self):
        colour_original = self._state(
            "gl", candidate=False, flags=1, color_pointer=self.COLOR,
            color_bytes=b"\0" * 16)
        colour_candidate = self._state(
            "gl-live", candidate=True, flags=1, color_pointer=self.COLOR,
            color_bytes=b"\0" * 16)
        assert_exact(self, fc.CLEAR_ENTRY, colour_original, colour_candidate)

    def test_clear_checks_master_and_colour_preservation(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: patch_memory(
                    o, region="master", phase="exit",
                    offset=0x60, value=1, size=1),
                lambda o: o["registers"]["entry"].__setitem__("rsi", 1)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.CLEAR_ENTRY, original,
                                candidate)["disposition"], "divergent")
        colour_original = self._state(
            "gl", candidate=False, flags=1, color_pointer=self.COLOR,
            color_bytes=b"\0" * 16)
        colour_candidate = self._state(
            "gl-live", candidate=True, flags=1, color_pointer=self.COLOR,
            color_bytes=b"\0" * 16)
        patch_memory(colour_candidate["observation"], region="color",
                     offset=0x00, data=b"\0\x80\0\0" + b"\0" * 12)
        self.assertEqual(
            fc.compare_live(fc.CLEAR_ENTRY, colour_original,
                            colour_candidate)["disposition"], "divergent")
        missing_color = self._state(
            "gl-live", candidate=True, flags=1, color_pointer=self.COLOR,
            mutate=lambda o: (o["memory"]["entry"].pop("color"),
                              o["memory"]["exit"].pop("color")))
        self.assertEqual(
            fc.compare_live(fc.CLEAR_ENTRY, colour_original,
                            missing_color)["disposition"], "incomplete")


class SetIndexBufferContractTests(unittest.TestCase):
    """Scoped `_GfxSetIndexBuffer` bind and master index-count contract."""

    MASTER = 0x2000
    BUFFER = 0x6000

    @classmethod
    def _state(cls, mode, *, candidate, identity=0x55, mutate=None):
        entry_master = bytearray(0x198)
        struct.pack_into("<Q", entry_master, 0, cls.MASTER)
        struct.pack_into("<I", entry_master, 0x68, 0)
        exit_master = bytearray(entry_master)
        struct.pack_into("<I", exit_master, 0x68, 12)
        buffer = struct.pack("<II", 12, identity)
        live = make_live_state(
            "_GfxSetIndexBuffer", "0x15ec28e", caller_rva=0x10D4B7C,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rsi": cls.BUFFER},
                "exit": {"rdi": cls.MASTER, "rsi": cls.BUFFER},
            },
            memory={
                "entry": {
                    "master": memory_region(cls.MASTER, entry_master),
                    "buffer": memory_region(cls.BUFFER, buffer),
                },
                "exit": {
                    "master": memory_region(cls.MASTER, exit_master),
                    "buffer": memory_region(cls.BUFFER, buffer),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_set_index_buffer_normalizes_identity_across_metal(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.SET_INDEX_BUFFER_ENTRY, original,
            self._state("metal-live", candidate=True, identity=0x99),
            excluded=["0x4", "0x5", "0x6", "0x7"])

    def test_set_index_buffer_checks_bind_and_master_contract(self):
        original = self._state("gl", candidate=False)

        candidate = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="master", offset=0x30,
                                          value=1, size=1))
        self.assertEqual(
            fc.compare_live(fc.SET_INDEX_BUFFER_ENTRY, original,
                            candidate)["disposition"], "divergent")
        mismatch = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="master", offset=0x68,
                                          value=13))
        self.assertEqual(
            fc.compare_live(fc.SET_INDEX_BUFFER_ENTRY, original,
                            mismatch)["disposition"], "divergent")
        changed_buffer = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: o["memory"]["exit"]["buffer"].update(
                bytes=struct.pack("<II", 12, 0x56).hex()))
        self.assertEqual(
            fc.compare_live(fc.SET_INDEX_BUFFER_ENTRY, original,
                            changed_buffer)["disposition"], "divergent")
        other_count = self._state("gl-live", candidate=True)
        other_count["observation"]["memory"]["entry"]["buffer"]["bytes"] = \
            struct.pack("<II", 11, 0x55).hex()
        self.assertEqual(
            fc.compare_live(fc.SET_INDEX_BUFFER_ENTRY, original,
                            other_count)["disposition"], "divergent")


class UpdateTextureContractTests(unittest.TestCase):
    """Scoped `_GfxUpdateTexture` header and argument contract."""

    HEADER = 0x8000

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        header = bytearray(0x28)
        struct.pack_into("<I", header, 0x04, 0x123)
        struct.pack_into("<III", header, 0x1C, 0x8058, 0x1908, 0x1401)
        live = make_live_state(
            "_GfxUpdateTexture", "0x15ec66f", caller_rva=0xED94BD, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": 0x9000, "rsi": 0x7000, "rdx": 256,
                          "rcx": 40, "r8": 4, "r9": cls.HEADER},
                "exit": {"rdi": 0x9000, "rsi": 0x7001, "rdx": 257,
                         "rcx": 41, "r8": 5, "r9": cls.HEADER},
            },
            memory={
                "entry": {"header": memory_region(cls.HEADER, header)},
                "exit": {"header": memory_region(cls.HEADER, header)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_identity_exclusion_and_gl_name_equality(self):
        original = self._state("gl", candidate=False)

        def rename(o):
            for phase in ("entry", "exit"):
                patch_memory(o, region="header", phase=phase, offset=0x04,
                             value=0x263)

        assert_exact(
            self, fc.UPDATE_TEXTURE_ENTRY, original,
            self._state("metal-live", candidate=True, mutate=rename),
            excluded=["0x4", "0x5", "0x6", "0x7"])
        self.assertEqual(
            fc.compare_live(
                fc.UPDATE_TEXTURE_ENTRY, original,
                self._state("gl-live", candidate=True,
                            mutate=rename))["disposition"], "divergent")

    def test_update_texture_checks_header_and_arguments(self):
        original = self._state("gl", candidate=False)
        candidate = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="header", offset=0x20,
                                          value=1, size=1))
        self.assertEqual(
            fc.compare_live(fc.UPDATE_TEXTURE_ENTRY, original,
                            candidate)["disposition"], "divergent")
        other_width = self._state("gl-live", candidate=True)
        other_width["observation"]["registers"]["entry"]["rdx"] = 128
        self.assertEqual(
            fc.compare_live(fc.UPDATE_TEXTURE_ENTRY, original,
                            other_width)["disposition"], "divergent")
        null_data = self._state("gl-live", candidate=True)
        null_data["observation"]["registers"]["entry"]["rsi"] = 0
        self.assertEqual(
            fc.compare_live(fc.UPDATE_TEXTURE_ENTRY, original,
                            null_data)["disposition"], "divergent")


class SetRasterizerStateContractTests(unittest.TestCase):
    """Scoped `_GfxSetRasterizerState` master raster-snapshot contract."""

    HANDLE = 0x1000
    MASTER = 0x2000
    STATE = 0x5000

    @classmethod
    def _state(cls, mode, *, candidate, wireframe=False, state_bytes=None,
               mutate=None):
        if state_bytes is None:
            state_bytes = struct.pack("<IIII", 0x405, 0x1B02, 0x900, 0x100) + \
                b"\0" * 0x1C
        entry_master = bytearray(0x198)
        struct.pack_into("<Q", entry_master, 0, cls.MASTER)
        entry_master[0x54:0x64] = state_bytes[:16]
        entry_master[0x194] = 1 if wireframe else 0
        exit_master = bytearray(entry_master)
        exit_master[0x54:0x64] = state_bytes[:16]
        if wireframe:
            struct.pack_into("<I", exit_master, 0x58, 0x1B01)
        live = make_live_state(
            "_GfxSetRasterizerState", "0x15ea35a", caller_rva=0x149B444,
            invocation=2, mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": cls.STATE},
                "exit": {"rdi": 2304, "rsi": 6914},
            },
            memory={
                "entry": {
                    "master": memory_region(cls.MASTER, entry_master),
                    "state": memory_region(cls.STATE, state_bytes),
                },
                "exit": {
                    "master": memory_region(cls.MASTER, exit_master),
                    "state": memory_region(cls.STATE, state_bytes),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_padding_and_wireframe_semantics(self):
        original = self._state("gl", candidate=False)
        padded = bytearray(struct.pack(
            "<IIII", 0x405, 0x1B02, 0x900, 0x100) + b"\0" * 0x1C)
        for offset in (0x19, 0x1A, 0x1B, 0x2A, 0x2B):
            padded[offset] = 0xFE
        assert_exact(
            self, fc.SET_RASTERIZER_STATE_ENTRY, original,
            self._state("gl-live", candidate=True,
                        state_bytes=bytes(padded)),
            excluded=[hex(offset) for offset in fc.SET_RASTERIZER_STATE_PADDING])
        for offset in (0x10, 0x28):
            diff = bytearray(struct.pack(
                "<IIII", 0x405, 0x1B02, 0x900, 0x100) + b"\0" * 0x1C)
            diff[offset] = 1
            self.assertEqual(
                fc.compare_live(
                    fc.SET_RASTERIZER_STATE_ENTRY, original,
                    self._state("gl-live", candidate=True,
                                state_bytes=bytes(diff)))["disposition"],
                "divergent")
        assert_exact(
            self, fc.SET_RASTERIZER_STATE_ENTRY,
            self._state("gl", candidate=False, wireframe=True),
            self._state("gl-live", candidate=True, wireframe=True),
            excluded=[hex(offset) for offset in fc.SET_RASTERIZER_STATE_PADDING])

    def test_set_rasterizer_state_checks_snapshot_and_preservation(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0x40, value=1, size=1),
            lambda o: patch_memory(o, region="master", offset=0x54,
                                   value=0x404),
            lambda o: patch_memory(o, region="state", offset=0, value=0,
                                   size=1),
        )
        for mutate in cases:
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.SET_RASTERIZER_STATE_ENTRY, original,
                                candidate)["disposition"], "divergent")
        other_front = self._state(
            "gl-live", candidate=True,
            state_bytes=struct.pack("<IIII", 0x405, 0x1B02, 0x901, 0x100) +
            b"\0" * 0x1C)
        self.assertEqual(
            fc.compare_live(fc.SET_RASTERIZER_STATE_ENTRY, original,
                            other_front)["disposition"], "divergent")


class SetViewportContractTests(unittest.TestCase):
    """Scoped `_GfxSetViewPort` master rectangle transition contract."""

    MASTER = 0x2000
    VIEWPORT = 0x6000
    RECTANGLE = struct.pack("<IIIIII", 1117, 1728, 0x11223344, 0x55667788,
                            100, 200)

    @classmethod
    def _state(cls, mode, *, candidate, rectangle=None,
               exit_rectangle=None, mutate=None):
        if rectangle is None:
            rectangle = cls.RECTANGLE
        entry_master = bytearray(0x198)
        struct.pack_into("<Q", entry_master, 0, cls.MASTER)
        struct.pack_into("<I", entry_master, 0xA0, 1728)
        struct.pack_into("<I", entry_master, 0xA4, 1117)
        exit_master = bytearray(entry_master)
        if exit_rectangle is None:
            exit_rectangle = rectangle
        exit_master[0xAC:0xC4] = exit_rectangle
        live = make_live_state(
            "_GfxSetViewPort", "0x15ea4f8", caller_rva=0x149B21F, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rsi": cls.VIEWPORT},
                "exit": {"rdi": cls.MASTER, "rsi": cls.VIEWPORT},
            },
            memory={
                "entry": {
                    "master": memory_region(cls.MASTER, entry_master),
                    "viewport": memory_region(cls.VIEWPORT, rectangle),
                },
                "exit": {
                    "master": memory_region(cls.MASTER, exit_master),
                    "viewport": memory_region(cls.VIEWPORT, rectangle),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_viewport_transition_is_exact(self):
        original = self._state("gl", candidate=False)
        assert_exact(self, fc.SET_VIEWPORT_ENTRY, original,
                     self._state("gl-live", candidate=True))
        assert_exact(self, fc.SET_VIEWPORT_ENTRY, original,
                     self._state("metal-live", candidate=True))

    def test_viewport_checks_master_transition_and_preservation(self):
        original = self._state("gl", candidate=False)
        wrong_store = self._state(
            "gl-live", candidate=True,
            exit_rectangle=struct.pack("<IIIIII", 1117, 1728, 0x11223344,
                                       0x55667788, 101, 200))
        self.assertEqual(
            fc.compare_live(fc.SET_VIEWPORT_ENTRY, original,
                            wrong_store)["disposition"], "divergent")
        outside_change = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="master", phase="exit",
                                          offset=0x40, value=1, size=1))
        self.assertEqual(
            fc.compare_live(fc.SET_VIEWPORT_ENTRY, original,
                            outside_change)["disposition"], "divergent")
        changed_input = self._state(
            "gl-live", candidate=True,
            rectangle=struct.pack("<IIIIII", 1117, 1728, 0x11223344,
                                  0x55667788, 101, 200))
        self.assertEqual(
            fc.compare_live(fc.SET_VIEWPORT_ENTRY, original,
                            changed_input)["disposition"], "incomparable")
        mutated_input = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: patch_memory(o, region="viewport", phase="exit",
                                          offset=0, value=1))
        self.assertEqual(
            fc.compare_live(fc.SET_VIEWPORT_ENTRY, original,
                            mutated_input)["disposition"], "divergent")


class SetBlendStateContractTests(unittest.TestCase):
    """Scoped `_GfxSetBlendState` master snapshot copy contract."""

    HANDLE = 0x1000
    MASTER = 0x2000
    STATE = 0x7000
    SNAPSHOT = struct.pack("<9I", 1, 0x302, 0x303, 0x8006, 1, 0, 0x8006,
                           0x206, 0x01010101)

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None, null=False):
        state_bytes = cls.SNAPSHOT + b"\x11" * (0x4C - len(cls.SNAPSHOT))
        entry_master = bytearray(b"\0" * 0x198)
        struct.pack_into("<Q", entry_master, 0, cls.MASTER)
        exit_master = bytearray(entry_master)
        exit_master[0x0C:0x30] = cls.SNAPSHOT
        handle = memory_region(cls.HANDLE, struct.pack("<Q", cls.MASTER))
        entry_memory = {
            "handle": dict(handle),
            "master": memory_region(cls.MASTER, entry_master),
        }
        exit_memory = {
            "handle": dict(handle),
            "master": memory_region(cls.MASTER, exit_master),
        }
        if not null:
            entry_memory["state"] = memory_region(cls.STATE, state_bytes)
            exit_memory["state"] = memory_region(cls.STATE, state_bytes)
        live = make_live_state(
            "_GfxSetBlendState", "0x15ea0bf", caller_rva=0x14F6BB4,
            invocation=6, mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE,
                          "rsi": 0 if null else cls.STATE, "rax": 0},
                "exit": {"rdi": 0, "rsi": 0, "rax": 0},
            },
            memory={"entry": entry_memory, "exit": exit_memory})
        if mutate:
            mutate(live["observation"])
        return live

    def test_set_blend_state_checks_snapshot_and_preservation(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: o["memory"]["exit"]["master"].__setitem__(
                    "bytes", o["memory"]["entry"]["master"]["bytes"]),
                lambda o: o["memory"]["exit"]["state"].__setitem__(
                    "bytes", "00" * 0x4C)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.SET_BLEND_STATE_ENTRY, original,
                                candidate)["disposition"], "divergent")

    def test_null_blend_state_descriptor_snapshot_is_exact_across_modes(self):
        original = self._state("gl", candidate=False, null=True)
        for mode in ("gl-live", "metal-live"):
            assert_exact(
                self, fc.SET_BLEND_STATE_ENTRY, original,
                self._state(mode, candidate=True, null=True))

    def test_zero_handle_is_incomplete_with_zero_address_regions(self):
        def zero_handle(live):
            observation = live["observation"]
            observation["registers"]["entry"]["rdi"] = 0
            for phase in ("entry", "exit"):
                observation["memory"][phase]["handle"]["address"] = 0
            return live

        original = zero_handle(self._state("gl", candidate=False, null=True))
        for mode in ("gl-live", "metal-live"):
            with self.subTest(mode=mode):
                candidate = zero_handle(
                    self._state(mode, candidate=True, null=True))
                result = fc.compare_live(
                    fc.SET_BLEND_STATE_ENTRY, original, candidate)
                self.assertEqual(result["disposition"], "incomplete", result)

    def test_null_blend_state_descriptor_snapshot_mutations_diverge(self):
        original = self._state("gl", candidate=False, null=True)

        candidate = self._state(
            "gl-live", candidate=True, null=True,
            mutate=lambda o: patch_memory(o, region="master", offset=0x0C,
                                          value=0xFE, size=1))
        result = fc.compare_live(fc.SET_BLEND_STATE_ENTRY, original, candidate)
        self.assertEqual(result["disposition"], "divergent")
        self.assertEqual(result["failed_effects"], ["blend-snapshot"])
        resolved = self._state("gl-live", candidate=True, null=True)
        resolved["observation"]["memory"]["entry"]["state"] = memory_region(
            0x7000, b"\0" * 0x4C)
        self.assertEqual(
            fc.compare_live(fc.SET_BLEND_STATE_ENTRY, original,
                            resolved)["disposition"], "incomplete")


class SetRenderTargetContractTests(unittest.TestCase):
    """Scoped `_GfxSetRenderTarget` header/master transition contract."""

    HANDLE = 0x1000
    MASTER = 0x2000
    TARGET = 0x5000

    @classmethod
    def _state(cls, mode, *, candidate, mutate=None):
        entry_master = bytearray(b"\0" * 0x130)
        struct.pack_into("<Q", entry_master, 0, cls.MASTER)
        struct.pack_into("<I", entry_master, 0xA0, 1728)
        struct.pack_into("<I", entry_master, 0xA4, 1117)
        struct.pack_into("<I", entry_master, 0xB4, 3)
        struct.pack_into("<I", entry_master, 0xB8, 4)
        target = bytearray(b"\0" * 0x44)
        struct.pack_into("<I", target, 0x0C, 7)
        struct.pack_into("<I", target, 0x28, 1024)
        struct.pack_into("<I", target, 0x2C, 768)
        exit_master = bytearray(entry_master)
        struct.pack_into("<I", exit_master, 0xAC, 768)
        struct.pack_into("<I", exit_master, 0xB0, 1024)
        struct.pack_into("<Q", exit_master, 0xBC, 0)
        struct.pack_into("<Q", exit_master, 0x78, cls.TARGET)
        handle = memory_region(cls.HANDLE, struct.pack("<Q", cls.MASTER))
        target_record = memory_region(cls.TARGET, target)
        live = make_live_state(
            "_GfxSetRenderTarget", "0x15ed004", caller_rva=0x146E94A,
            mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.HANDLE, "rsi": cls.TARGET},
                "exit": {"rdi": 0, "rsi": 0},
            },
            memory={
                "entry": {
                    "handle": dict(handle),
                    "master": memory_region(cls.MASTER, entry_master),
                    "target": dict(target_record),
                },
                "exit": {
                    "handle": dict(handle),
                    "master": memory_region(cls.MASTER, exit_master),
                    "target": dict(target_record),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_set_render_target_checks_transition_and_header(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: o["memory"]["exit"]["master"].__setitem__(
                    "bytes", o["memory"]["entry"]["master"]["bytes"]),
                lambda o: o["memory"]["exit"]["target"].__setitem__(
                    "bytes", "00" * 0x44)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.SET_RENDER_TARGET_ENTRY, original,
                                candidate)["disposition"], "divergent")


class CreateRenderTargetTextureContractTests(unittest.TestCase):
    """Scoped `_GfxCreateRenderTargetTexture` header creation contract."""

    MASTER = 0x2000
    HEADER = 0x8000

    @classmethod
    def _state(cls, mode, *, candidate, name=430, mutate=None):
        master = bytearray(0x198)
        master[0] = 0x11
        header = bytearray(0x44)
        struct.pack_into("<I", header, 0x04, name)
        struct.pack_into("<I", header, 0x08, 1)
        struct.pack_into("<I", header, 0x0C, 1)
        struct.pack_into("<I", header, 0x10, 1)
        header[0x19] = 1
        header[0x1A] = 1
        struct.pack_into("<I", header, 0x28, 2048)
        struct.pack_into("<I", header, 0x2C, 2048)
        struct.pack_into("<I", header, 0x30, 20)
        struct.pack_into("<I", header, 0x34, 4)
        live = make_live_state(
            "_GfxCreateRenderTargetTexture", "0x15ecb7f",
            caller_rva=0x150BF95, mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rsi": 2048, "rdx": 2048,
                          "rcx": 20, "r8": 2, "r9": 0, "rax": 0},
                "exit": {"rdi": 0, "rsi": 0, "rdx": 0, "rcx": 0, "r8": 0,
                         "r9": 0, "rax": cls.HEADER},
            },
            memory={
                "entry": {"master": memory_region(cls.MASTER, master)},
                "exit": {
                    "master": memory_region(cls.MASTER, master),
                    "header": memory_region(cls.HEADER, header),
                },
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_metal_identity_range_is_excluded(self):
        original = self._state("gl", candidate=False)
        assert_exact(
            self, fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY, original,
            self._state("metal-live", candidate=True, name=0x155),
            excluded=[hex(i) for i in range(0x04, 0x18)])

    def test_create_render_target_checks_header_identity(self):
        original = self._state("gl", candidate=False)
        for mutate in (
                lambda o: patch_memory(o, region="header", offset=0x40,
                                       value=1),
                lambda o: o["memory"]["exit"]["master"].__setitem__(
                    "bytes", "00" * 0x198)):
            candidate = self._state("gl-live", candidate=True, mutate=mutate)
            self.assertEqual(
                fc.compare_live(fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY,
                                original, candidate)["disposition"],
                "divergent")

        def no_identity(o):
            patch_memory(o, region="header", offset=0x04, data=b"\0" * 0x10)

        candidate = self._state("gl-live", candidate=True, mutate=no_identity)
        self.assertEqual(
            fc.compare_live(fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY, original,
                            candidate)["disposition"], "unsupported")


class SetVertexBuffersContractTests(unittest.TestCase):
    """Scoped `_GfxSetVertexBuffers` single-buffer slot-0 binding contract."""

    HANDLE, ELEMENT, HEADER = 0x1000, 0x2000, 0x3000

    @classmethod
    def _regions(cls, exit_phase, identity=3):
        master = bytearray(0x10D)
        if exit_phase:
            struct.pack_into("<I", master, 0x00, 4)
            struct.pack_into("<I", master, 0x08, 24)
            struct.pack_into("<Q", master, 0xCC, cls.HEADER)
            struct.pack_into("<I", master, 0xFC, 24)
            master[0x10C] = 1
        return {
            "handle": memory_region(
                cls.HANDLE, struct.pack("<Q", cls.HANDLE)),
            "buffer_element": memory_region(
                cls.ELEMENT, struct.pack("<Q", cls.HEADER)),
            "buffer_header": memory_region(
                cls.HEADER, struct.pack("<III", 24, 4, identity)),
            "master": memory_region(cls.HANDLE + 0x64, master),
        }

    @classmethod
    def _state(cls, mode, *, candidate, identity=None, mutate=None):
        if identity is None:
            identity = 0 if mode == "metal-live" else 3
        live = make_live_state(
            "_GfxSetVertexBuffers", "0x15ebf41", caller_rva=0xEDFC83,
            mode=mode, candidate=candidate,
            registers={"entry": {"rdi": cls.HANDLE, "rsi": 1,
                                 "rdx": cls.ELEMENT, "rcx": 0,
                                 "r8": 0, "r9": 0}},
            memory={"entry": cls._regions(False, identity),
                    "exit": cls._regions(True, identity)})
        if mutate:
            mutate(live["observation"])
        return live

    def test_selected_domain_and_preservation(self):
        original = self._state("gl", candidate=False)
        cases = (
            (lambda o: patch_memory(o, region="master", offset=0x00,
                                    value=0), "divergent"),
            (lambda o: patch_memory(o, region="master", offset=0xCC,
                                    value=0x9999, size=8), "divergent"),
            (lambda o: patch_memory(o, region="buffer_header", offset=0x04,
                                    value=5), "divergent"),
            (lambda o: o["registers"]["entry"].update(rsi=2), "unsupported"),
            (lambda o: o["registers"]["entry"].update(rcx=1), "unsupported"),
            (lambda o: [patch_memory(o, region="master", phase="entry",
                                     offset=0x0C, value=0x5000, size=8)
                        for _ in (0, 1)], "divergent"),
        )
        for mutate, kind in cases:
            with self.subTest(kind=kind):
                candidate = self._state("gl-live", candidate=True, mutate=mutate)
                result = fc.compare_live(fc.SETTER_ENTRY, original, candidate)
                self.assertEqual(result["disposition"], kind)
                if kind == "divergent":
                    self.assertEqual(result["failed_effects"],
                                     ["vertex-binding-state"])
                    self.assertTrue(result["findings"])
                else:
                    self.assertNotIn("failed_effects", result)

    def test_shader_present_domain_and_binding_roles(self):
        def present(observation):
            for phase in ("entry", "exit"):
                patch_memory(observation, region="master", phase=phase,
                             offset=0x0C, value=0x7000, size=8)
            patch_memory(observation, region="master", phase="entry",
                         offset=0x00, value=6, size=1)
            patch_memory(observation, region="master", phase="entry",
                         offset=0x08, value=8, size=1)
            patch_memory(observation, region="master", phase="entry",
                         offset=0xCC, value=0x8888, size=8)

        original = self._state("gl", candidate=False, mutate=present)
        for mode in ("gl-live", "metal-live"):
            assert_exact(
                self, fc.SETTER_ENTRY, original,
                self._state(mode, candidate=True, mutate=present))
        self.assertEqual(
            fc.compare_live(
                fc.SETTER_ENTRY, self._state("gl", candidate=False),
                self._state("gl-live", candidate=True, mutate=present)
            )["disposition"], "divergent")
        cases = (
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0x0C, value=0x8000, size=8),
            lambda o: patch_memory(o, region="master", phase="entry",
                                   offset=0xCC, value=0, size=8),
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0xCC, value=0x9999, size=8),
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0x00, value=7, size=1),
            lambda o: patch_memory(o, region="master", phase="entry",
                                   offset=0x00, value=5, size=1),
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0xEC, value=4, size=4),
            lambda o: patch_memory(o, region="master", phase="exit",
                                   offset=0x10C, value=0, size=1),
        )
        for mutate in cases:
            candidate = self._state(
                "gl-live", candidate=True,
                mutate=lambda o, mutate=mutate: (present(o), mutate(o)))
            self.assertEqual(
                fc.compare_live(fc.SETTER_ENTRY, original,
                                candidate)["disposition"], "divergent")


DRAW_CASES = {
    "draw": {
        "function": "_GfxDraw", "rva": "0x15ea789", "caller_rva": 0xEDFCD1,
        "secondary_register": "rdx", "secondary_field": "first_arg",
        "fallback_offset": 0x64, "fallback": 4, "draw_mode": 5,
        "entry_rax": 1,
        "exit": {"rdi": 0, "rsi": 105553138778304, "rdx": 0, "rax": 1},
    },
    "indexed": {
        "function": "_GfxDrawIndexed", "rva": "0x15eaa77",
        "caller_rva": 0x10D4E50, "secondary_register": "rcx",
        "secondary_field": "base_vertex", "fallback_offset": 0x68,
        "fallback": 24576, "draw_mode": 4, "entry_rax": 8192,
        "exit": {"rdi": 0, "rsi": 105553138778304, "rdx": 0,
                 "rcx": 0, "rax": 85},
    },
}


class DrawContractTests(unittest.TestCase):
    """Scoped draw and indexed-draw dirty-state, argument and preservation contract."""

    HANDLE = 0x1000
    SHADER = 0x7000
    TARGET = 0x8000
    CB = 0x9000
    VERTEX_BUFFER = 0xA000

    @classmethod
    def _state(cls, case, mode, *, candidate, count_arg=0, secondary_arg=0,
               fallback=None, dirty_cb_entry=1, dirty_vb_entry=1,
               dirty_cb_exit=0, dirty_vb_exit=0, mutate=None):
        spec = DRAW_CASES[case]
        if fallback is None:
            fallback = spec["fallback"]

        def master(exit_phase):
            data = bytearray(b"\xA5" * 0x171)
            struct.pack_into("<Q", data, 0x00, cls.HANDLE)
            struct.pack_into("<I", data, 0x08, spec["draw_mode"])
            struct.pack_into("<i", data, 0x64,
                             fallback if spec["fallback_offset"] == 0x64
                             else 4225)
            if spec["fallback_offset"] == 0x68:
                struct.pack_into("<i", data, 0x68, fallback)
            struct.pack_into("<Q", data, 0x70, cls.SHADER)
            struct.pack_into("<Q", data, 0x78, cls.TARGET)
            struct.pack_into("<I", data, 0xD8, 9)
            struct.pack_into("<Q", data, 0xE0, cls.CB)
            struct.pack_into("<Q", data, 0x130, cls.VERTEX_BUFFER)
            struct.pack_into("<I", data, 0x150, 0)
            struct.pack_into("<I", data, 0x160, 8)
            data[0x128] = dirty_cb_exit if exit_phase else dirty_cb_entry
            data[0x170] = dirty_vb_exit if exit_phase else dirty_vb_entry
            return memory_region(cls.HANDLE, data)

        entry = {"rdi": cls.HANDLE, "rsi": count_arg,
                 "rax": spec["entry_rax"]}
        entry[spec["secondary_register"]] = secondary_arg
        if case == "indexed":
            entry.setdefault("rdx", 0)
        handle = memory_region(cls.HANDLE, struct.pack("<Q", cls.HANDLE))
        live = make_live_state(
            spec["function"], spec["rva"], caller_rva=spec["caller_rva"],
            mode=mode, candidate=candidate,
            registers={"entry": entry, "exit": dict(spec["exit"])},
            memory={
                "entry": {"handle": dict(handle), "master": master(False)},
                "exit": {"handle": dict(handle), "master": master(True)},
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_explicit_count_and_secondary_arguments_are_compared(self):
        for case in DRAW_CASES:
            with self.subTest(case=case):
                spec = DRAW_CASES[case]
                entry = spec["rva"]
                original = self._state(case, "gl", candidate=False,
                                       count_arg=7, secondary_arg=3)
                assert_exact(self, entry, original,
                             self._state(case, "gl-live", candidate=True,
                                         count_arg=7, secondary_arg=3))
                mismatch = self._state(case, "metal-live", candidate=True,
                                       count_arg=8, secondary_arg=3)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    mismatch)["disposition"], "divergent")
                secondary = self._state(case, "metal-live", candidate=True,
                                        count_arg=7, secondary_arg=4)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    secondary)["disposition"], "divergent")
                fallback = self._state(case, "metal-live", candidate=True,
                                       count_arg=0, secondary_arg=3,
                                       fallback=spec["fallback"] + 1)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    fallback)["disposition"], "divergent")

    def test_effect_and_preservation_mutations_diverge(self):
        for case in DRAW_CASES:
            spec = DRAW_CASES[case]
            entry = spec["rva"]
            original = self._state(case, "gl", candidate=False)
            cases = (
                lambda o: patch_memory(o, region="master", offset=0x128,
                                       value=1, size=1),
                lambda o: patch_memory(o, region="master", offset=0x170,
                                       value=1, size=1),
                lambda o: patch_memory(o, region="master", offset=0x70,
                                       value=0x7100, size=8),
                lambda o: patch_memory(o, region="master", offset=0x08,
                                       value=spec["draw_mode"] + 1),
                lambda o: patch_memory(o, region="master", offset=0x00,
                                       value=0, size=8),
                lambda o: patch_memory(o, region="master", offset=0x10,
                                       value=0x7F, size=1),
                lambda o: patch_memory(o, region="master", phase="entry",
                                       offset=0x78, value=0, size=8),
                lambda o: patch_memory(o, region="handle", offset=0x00,
                                       value=0x9999, size=8),
                lambda o: o["registers"]["entry"].__setitem__("rsi", 2),
                lambda o: o["registers"]["entry"].__setitem__(
                    spec["secondary_register"], 9),
                lambda o: patch_memory(o, region="master", phase="entry",
                                       offset=spec["fallback_offset"],
                                       value=5, size=4),
                lambda o: patch_memory(o, region="master", phase="entry",
                                       offset=0x70, value=0, size=8),
            )
            for mutate in cases:
                with self.subTest(case=case, mutant=mutate):
                    candidate = self._state(case, "gl-live", candidate=True,
                                            mutate=mutate)
                    self.assertEqual(
                        fc.compare_live(entry, original,
                                        candidate)["disposition"],
                        "divergent")


class ResolveContractTests(unittest.TestCase):
    HANDLE, TEXTURE = 0x1000, 0x2000

    def _state(self, mode, *, candidate=False, texture_name=42, width=1728,
               height=1117, caps10=1, bound_target=0, texture_framebuffer=7,
               render_framebuffer=7, framebuffer_flag=1, multisample_flag=0,
               mutate=None):
        entry = bytearray(0x30)
        struct.pack_into("<I", entry, 0x04, texture_name)
        struct.pack_into("<I", entry, 0x08, texture_framebuffer)
        struct.pack_into("<I", entry, 0x0C, render_framebuffer)
        entry[0x19] = framebuffer_flag
        entry[0x1B] = multisample_flag
        struct.pack_into("<I", entry, 0x28, width)
        struct.pack_into("<I", entry, 0x2C, height)
        master_entry = bytearray(0x198)
        struct.pack_into("<Q", master_entry, 0x78, bound_target)
        master_entry[0x192] = caps10
        live = make_live_state(
            "_GfxResolve", "0x15ece13", caller_rva=0xED7926, mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": self.HANDLE, "rsi": self.TEXTURE},
                "exit": {"rdi": self.HANDLE, "rsi": self.TEXTURE}},
            memory={
                "entry": {"texture": memory_region(self.TEXTURE, entry),
                          "master": memory_region(0x5000, master_entry)},
                "exit": {"texture": memory_region(self.TEXTURE, entry),
                         "master": memory_region(0x5000, master_entry)}})
        if mutate is not None:
            mutate(live["observation"])
        return live

    def test_resolve_exact_and_divergent_controls(self):
        entry = fc.RESOLVE_ENTRY
        original = self._state("gl", texture_name=42)
        gl_live = self._state("gl-live", candidate=True, texture_name=42)
        og = fc.compare_live(entry, original, gl_live)
        self.assertEqual((og["disposition"], og["findings"],
                          og["excluded_offsets"]), ("exact", [], []))
        with mock.patch.object(trace, "admit_acquisition", side_effect=[
                {**original, "path": "o"}, {**gl_live, "path": "g"}]):
            retained = fc.compare_retained("o", "g")
        self.assertEqual(retained["effects"], list(fc.RESOLVE_EFFECTS))
        self.assertNotIn("resolve-destination-pixels", retained["effects"])
        self.assertEqual(retained["identity"]["candidate"]["caller"], "0xed7926")
        metal = self._state("metal-live", candidate=True, texture_name=622)
        for pair in ((original, metal), (gl_live, metal)):
            res = fc.compare_live(entry, *pair)
            self.assertEqual(
                (res["disposition"], res["findings"], res["excluded_offsets"]),
                ("exact", [], ["0x4", "0x5", "0x6", "0x7"]))
        gl_diff_name = self._state("gl-live", candidate=True, texture_name=99)
        self.assertEqual(
            fc.compare_live(entry, original, gl_diff_name)["disposition"],
            "divergent")
        self.assertEqual(
            fc.compare_live(entry, original,
                            self._state("metal-live", candidate=True,
                                        width=800))["disposition"],
            "divergent")
        self.assertEqual(
            fc.compare_live(entry, self._state("gl", width=0),
                            self._state("gl-live", candidate=True, width=0)
                            )["disposition"], "divergent")
        self.assertEqual(
            fc.compare_live(
                entry,
                self._state("gl", mutate=lambda o: o["registers"]["entry"].
                            __setitem__("rdi", 0)),
                self._state("gl-live", candidate=True,
                            mutate=lambda o: o["registers"]["entry"].
                            __setitem__("rdi", 0)))["disposition"],
            "divergent")

        def mutate_exit(obs):
            patch_memory(obs, region="texture", offset=0x10, value=0x10 ^ 0xFF,
                         size=1)

        mutated = self._state("metal-live", candidate=True, mutate=mutate_exit)
        res = fc.compare_live(entry, original, mutated)
        self.assertEqual(res["disposition"], "divergent")
        self.assertEqual(res["failed_effects"], list(fc.RESOLVE_EFFECTS))
        caps = fc.compare_live(
            entry, original,
            self._state("metal-live", candidate=True, caps10=0))
        self.assertEqual(caps["disposition"], "divergent")
        self.assertTrue(any("caps[10]=0" in finding for finding in caps["findings"]))
        self.assertEqual(caps["failed_effects"], list(fc.RESOLVE_EFFECTS))
        bound = fc.compare_live(
            entry, original,
            self._state("metal-live", candidate=True, bound_target=0x3000))
        self.assertEqual(bound["disposition"], "divergent")
        self.assertTrue(any("bound render target" in finding for finding in bound["findings"]))
        flags = fc.compare_live(
            entry, original,
            self._state("metal-live", candidate=True, multisample_flag=1))
        self.assertEqual(flags["disposition"], "divergent")
        no_fbo = fc.compare_live(
            entry, original,
            self._state("metal-live", candidate=True, render_framebuffer=0))
        self.assertEqual(no_fbo["disposition"], "divergent")
        def mutate_master_exit(obs):
            patch_memory(obs, region="master", offset=0x10, value=0xFF, size=1)
        self.assertEqual(
            fc.compare_live(
                entry, original,
                self._state("metal-live", candidate=True,
                            mutate=mutate_master_exit)
            )["disposition"], "divergent")
        missing_master = self._state(
            "gl-live", candidate=True,
            mutate=lambda o: [o["memory"][phase].pop("master")
                              for phase in ("entry", "exit")])
        self.assertEqual(
            fc.compare_live(entry, original, missing_master)["disposition"],
            "incomplete")


STATE_CREATE_CASES = {
    fc.DEPTH_STATE_ENTRY: {
        "function": fc.DEPTH_STATE_FUNCTION,
        "descriptor_size": fc.DEPTH_DESCRIPTOR_SIZE,
        "descriptor_offset": fc.STATE_DESCRIPTOR_OFFSET,
        "object_size": fc.DEPTH_STATE_SIZE,
        "unwritten": fc.DEPTH_STATE_UNWRITTEN,
        "label": "depth-state",
        "caller_rva": 0x149AED6,
    },
    fc.BLEND_STATE_ENTRY: {
        "function": fc.BLEND_STATE_FUNCTION,
        "descriptor_size": fc.BLEND_DESCRIPTOR_SIZE,
        "descriptor_offset": fc.STATE_DESCRIPTOR_OFFSET,
        "object_size": fc.BLEND_STATE_SIZE,
        "unwritten": fc.BLEND_STATE_UNWRITTEN,
        "label": "blend-state",
        "caller_rva": 0x100,
    },
    fc.RASTER_STATE_ENTRY: {
        "function": fc.RASTER_STATE_FUNCTION,
        "descriptor_size": fc.RASTER_DESCRIPTOR_SIZE,
        "descriptor_offset": fc.RASTER_STATE_DESCRIPTOR_OFFSET,
        "object_size": fc.RASTER_STATE_SIZE,
        "unwritten": fc.RASTER_STATE_UNWRITTEN,
        "label": "rasterizer-state",
        "caller_rva": 0x149AF9B,
    },
}


class CreateStateContractTests(unittest.TestCase):
    """Shared depth-state and blend-state creation contract controls."""

    @staticmethod
    def _state(entry, mode, *, candidate, descriptor=None, exit_descriptor=None,
               object_bytes=None, returned=True, object_address=None,
               mutate=None):
        spec = STATE_CREATE_CASES[entry]
        descriptor_size = spec["descriptor_size"]
        object_size = spec["object_size"]
        if descriptor is None:
            descriptor = bytes(range(descriptor_size))
        if exit_descriptor is None:
            exit_descriptor = descriptor
        if object_bytes is None:
            object = bytearray(object_size)
            offset = spec["descriptor_offset"]
            object[offset:offset + descriptor_size] = descriptor
            object[spec["unwritten"][0]] = 0x5A
            object_bytes = bytes(object)
        if object_address is None:
            object_address = 0x4000
        exit_rax = object_address if returned else 0
        exit_memory = {"description": memory_region(0x3000, exit_descriptor)}
        if returned:
            exit_memory["object"] = memory_region(object_address, object_bytes)
        live = make_live_state(
            spec["function"], entry, caller_rva=spec["caller_rva"], mode=mode,
            candidate=candidate,
            registers={
                "entry": {"rdi": 0x2000, "rsi": 0x3000, "rax": 0},
                "exit": {"rdi": 0x2000, "rsi": 0x3000, "rax": exit_rax},
            },
            memory={
                "entry": {"description": memory_region(0x3000, descriptor)},
                "exit": exit_memory,
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_wrong_function_identity_is_incomparable(self):
        for entry, spec in STATE_CREATE_CASES.items():
            with self.subTest(entry=entry):
                original = self._state(entry, "gl", candidate=False)
                unrelated = self._state(entry, "gl-live", candidate=True)
                unrelated["request"]["function"] = spec["function"] + "X"
                with mock.patch("tools.research.function_names",
                                return_value={spec["function"]}):
                    self.assertEqual(
                        fc.compare_live(entry, original,
                                        unrelated)["disposition"],
                        "incomparable")

    def test_object_padding_copied_descriptor_and_identity(self):
        for entry, spec in STATE_CREATE_CASES.items():
            with self.subTest(entry=entry):
                original = self._state(entry, "gl", candidate=False)
                object_size = spec["object_size"]
                descriptor_size = spec["descriptor_size"]
                descriptor_offset = spec["descriptor_offset"]
                base_object = bytearray(object_size)
                base_object[descriptor_offset:
                            descriptor_offset + descriptor_size] = bytes(
                    range(descriptor_size))
                base_object[spec["unwritten"][0]] = 0x5A
                padded = bytearray(base_object)
                for offset in spec["unwritten"]:
                    padded[offset] = 0xFE
                assert_exact(
                    self, entry, original,
                    self._state(entry, "metal-live", candidate=True,
                                object_bytes=bytes(padded)),
                    excluded=[hex(offset) for offset in spec["unwritten"]])
                different = bytearray(base_object)
                different[0x04] ^= 1
                different_result = fc.compare_live(
                    entry, original,
                    self._state(entry, "gl-live", candidate=True,
                                object_bytes=bytes(different)))
                self.assertEqual(different_result["disposition"], "divergent")
                self.assertEqual(
                    different_result["failed_effects"],
                    list(fc.LIVE_CONTRACTS[entry].effects))
                wrong_copy = bytearray(base_object)
                wrong_copy[descriptor_offset] ^= 1
                self.assertEqual(
                    fc.compare_live(
                        entry, original,
                        self._state(entry, "gl-live", candidate=True,
                                    object_bytes=bytes(wrong_copy))
                    )["disposition"], "divergent")
                changed_exit = bytes(
                    [byte ^ 1 for byte in range(descriptor_size)])
                self.assertEqual(
                    fc.compare_live(
                        entry, original,
                        self._state(entry, "gl-live", candidate=True,
                                    exit_descriptor=changed_exit)
                    )["disposition"], "divergent")
                self.assertEqual(
                    fc.compare_live(
                        entry, original,
                        self._state(entry, "gl-live", candidate=True,
                                    descriptor=changed_exit)
                    )["disposition"], "incomparable")

    def test_descriptor_preservation_aliasing_and_return_status(self):
        for entry, spec in STATE_CREATE_CASES.items():
            with self.subTest(entry=entry):
                original = self._state(entry, "gl", candidate=False)
                original_preserved = self._state(
                    entry, "gl", candidate=False,
                    exit_descriptor=bytes(
                        [byte ^ 1 for byte in range(spec["descriptor_size"])]))
                candidate = self._state(entry, "gl-live", candidate=True)
                self.assertEqual(
                    fc.compare_live(entry, original_preserved,
                                    candidate)["disposition"], "unsupported")
                aliased = self._state(
                    entry, "gl-live", candidate=True, object_address=0x3000)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    aliased)["disposition"], "divergent")
                overlapping = self._state(
                    entry, "gl-live", candidate=True, object_address=0x3010)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    overlapping)["disposition"], "divergent")
                original_alias = self._state(
                    entry, "gl", candidate=False, object_address=0x3000)
                self.assertEqual(
                    fc.compare_live(entry, original_alias,
                                    candidate)["disposition"], "unsupported")
                no_candidate_object = self._state(
                    entry, "gl-live", candidate=True, returned=False)
                self.assertEqual(
                    fc.compare_live(entry, original,
                                    no_candidate_object)["disposition"],
                    "divergent")
                no_original_object = self._state(
                    entry, "gl", candidate=False, returned=False)
                self.assertEqual(
                    fc.compare_live(entry, no_original_object,
                                    no_candidate_object)["disposition"],
                    "incomplete")


class CreateSamplerContractTests(unittest.TestCase):
    """Scoped `_GfxCreateSampler` sampler-header contract."""

    MASTER = 0x1000
    DESCRIPTOR = 0x2000
    OBJECT = 0x4000
    DESCRIPTOR_SIZE = fc.CREATE_SAMPLER_DESCRIPTOR_SIZE
    OBJECT_SIZE = fc.CREATE_SAMPLER_SIZE

    @classmethod
    def _descriptor(cls):
        return struct.pack(
            "<10I", 3, 1, 0, 0x400, 2, 2, 2, 1, 2, 3)

    @staticmethod
    def _header(descriptor, max_anisotropy, identity=1):
        header = bytearray(b"\xA5" * CreateSamplerContractTests.OBJECT_SIZE)
        struct.pack_into("<I", header, 0x00, identity)
        fields = struct.unpack("<10I", descriptor)
        struct.pack_into("<IIII", header, 0x04,
                         fields[0], fields[1], fields[3], fields[2])
        raw, = struct.unpack_from("<i", descriptor, 0x10)
        anisotropy = max_anisotropy if raw < 0 else raw
        if anisotropy == 0:
            anisotropy = 1
        if max_anisotropy < anisotropy:
            anisotropy = max_anisotropy
        struct.pack_into("<f", header, 0x14, float(anisotropy))
        wraps = {1: 0x8370, 2: 0x812F, 3: 0x812D, 4: 0x8370}
        filters = {0: 0x2601, 1: 0x2600, 2: 0x2601, 3: 0x2601}
        wrap = lambda value: wraps.get(value, 0x2901)
        filt = lambda value: filters.get(value, 0x2600)
        mag, minimum = filt(fields[5]), filt(fields[6])
        struct.pack_into(
            "<IIIII", header, 0x18, wrap(fields[8]), wrap(fields[9]),
            mag, minimum,
            0x2701 if minimum == 0x2601 and fields[7] < 4 else 0x2700)
        return bytes(header)

    @classmethod
    def _state(cls, mode, *, candidate, descriptor=None, max_anisotropy=4,
               object_bytes=None, returned=True, object_address=None,
               exit_descriptor=None, exit_master_anisotropy=None, mutate=None):
        if descriptor is None:
            descriptor = cls._descriptor()
        if object_bytes is None:
            object_bytes = cls._header(descriptor, max_anisotropy)
        if object_address is None:
            object_address = cls.OBJECT
        if exit_descriptor is None:
            exit_descriptor = descriptor
        if exit_master_anisotropy is None:
            exit_master_anisotropy = max_anisotropy
        master = lambda value: (
            struct.pack("<B", 0xA5) * 0xA8 +
            struct.pack("<I", value) + b"\xA5" * 4)
        exit_memory = {
            "description": memory_region(cls.DESCRIPTOR, exit_descriptor),
            "master": memory_region(cls.MASTER, master(exit_master_anisotropy)),
        }
        exit_rax = object_address if returned else 0
        if returned:
            exit_memory["object"] = memory_region(object_address,
                                                  object_bytes)
        live = make_live_state(
            fc.CREATE_SAMPLER_FUNCTION, fc.CREATE_SAMPLER_ENTRY,
            caller_rva=0x10C815F, mode=mode, candidate=candidate,
            registers={
                "entry": {"rdi": cls.MASTER, "rsi": cls.DESCRIPTOR, "rax": 0},
                "exit": {"rdi": cls.MASTER, "rsi": cls.DESCRIPTOR,
                         "rax": exit_rax},
            },
            memory={
                "entry": {
                    "description": memory_region(cls.DESCRIPTOR, descriptor),
                    "master": memory_region(cls.MASTER,
                                            master(max_anisotropy)),
                },
                "exit": exit_memory,
            })
        if mutate:
            mutate(live["observation"])
        return live

    def test_sampler_header_is_exact_across_modes(self):
        original = self._state("gl", candidate=False)
        for mode in ("gl-live", "metal-live"):
            assert_exact(
                self, fc.CREATE_SAMPLER_ENTRY, original,
                self._state(mode, candidate=True))

    def test_sampler_input_differences_are_incomparable(self):
        original = self._state("gl", candidate=False)
        other_descriptor = bytearray(self._descriptor())
        other_descriptor[0x04] = 9
        for field, candidate in (
                ("descriptor", self._state(
                    "gl-live", candidate=True,
                    descriptor=bytes(other_descriptor))),
                ("anisotropy", self._state(
                    "gl-live", candidate=True, max_anisotropy=8))):
            with self.subTest(field=field):
                self.assertEqual(
                    fc.compare_live(fc.CREATE_SAMPLER_ENTRY, original,
                                    candidate)["disposition"],
                    "incomparable")

    def test_sampler_object_and_preservation_defects_diverge(self):
        original = self._state("gl", candidate=False)
        cases = (
            lambda o: patch_memory(o, region="object", offset=0x14,
                                   value=0x42, size=1),
            lambda o: patch_memory(o, region="description", offset=0x08,
                                   value=9, size=4),
            lambda o: patch_memory(o, region="master", offset=0x10,
                                   value=9, size=1),
        )
        for mutate in cases:
            with self.subTest(mutant=mutate):
                candidate = self._state("gl-live", candidate=True,
                                        mutate=mutate)
                result = fc.compare_live(fc.CREATE_SAMPLER_ENTRY, original,
                                         candidate)
                self.assertEqual(result["disposition"], "divergent", result)
                self.assertEqual(result["failed_effects"],
                                 list(fc.CREATE_SAMPLER_EFFECTS))

    def test_sampler_identity_alias_and_return_controls(self):
        original = self._state("gl", candidate=False)
        candidate = self._state("gl-live", candidate=True)
        aliased = self._state("gl-live", candidate=True,
                              object_address=self.DESCRIPTOR)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SAMPLER_ENTRY, original,
                            aliased)["disposition"], "divergent")
        original_alias = self._state("gl", candidate=False,
                                     object_address=self.DESCRIPTOR)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SAMPLER_ENTRY, original_alias,
                            candidate)["disposition"], "unsupported")
        no_candidate_object = self._state("gl-live", candidate=True,
                                          returned=False)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SAMPLER_ENTRY, original,
                            no_candidate_object)["disposition"], "divergent")
        no_original_object = self._state("gl", candidate=False, returned=False)
        self.assertEqual(
            fc.compare_live(fc.CREATE_SAMPLER_ENTRY, no_original_object,
                            no_candidate_object)["disposition"], "incomplete")


LIVE_CONTRACT_INVENTORY = {
    fc.DEPTH_STATE_ENTRY: ("_GfxCreateDepthStencilState",
                           ("depth-state-create-abi",), None),
    fc.BLEND_STATE_ENTRY: ("_GfxCreateBlendState",
                           ("blend-state-create-abi",), None),
    fc.RASTER_STATE_ENTRY: ("_GfxCreateRasterizerState",
                            ("rasterizer-state-create-abi",), None),
    fc.CREATE_SAMPLER_ENTRY: ("_GfxCreateSampler",
                              ("sampler-create-abi",), None),
    fc.SET_DEPTH_STATE_ENTRY: ("_GfxSetDepthStencilState",
                               ("depth-state-transition",), None),
    fc.SET_BLEND_STATE_ENTRY: ("_GfxSetBlendState", ("blend-snapshot",), None),
    fc.SET_RASTERIZER_STATE_ENTRY: ("_GfxSetRasterizerState",
                                    ("rasterizer-snapshot",), None),
    fc.SET_VIEWPORT_ENTRY: ("_GfxSetViewPort", ("viewport-state",), None),
    fc.SETTER_ENTRY: ("_GfxSetVertexBuffers", ("vertex-binding-state",), None),
    fc.SET_SHADER_ENTRY: ("_GfxSetShader", ("shader-selection-state",), None),
    fc.SET_TEXTURES_ENTRY: ("_GfxSetTextures",
                            ("single-texture-binding-state",), None),
    fc.SET_INDEX_BUFFER_ENTRY: ("_GfxSetIndexBuffer",
                                ("index-bind-and-count-state",), None),
    fc.SET_RENDER_TARGET_ENTRY: ("_GfxSetRenderTarget",
                                 ("render-target-master-and-header",), None),
    fc.DRAW_ENTRY: ("_GfxDraw", ("draw-cpu-state",), None),
    fc.DRAW_INDEXED_ENTRY: ("_GfxDrawIndexed",
                            ("indexed-draw-cpu-state",), None),
    fc.CREATE_VERTEX_BUFFER_ENTRY: ("_GfxCreateVertexBuffer",
                                    ("vertex-create-header",), None),
    fc.CREATE_INDEX_BUFFER_ENTRY: ("_GfxCreateIndexBuffer",
                                   ("index-create-header",), None),
    fc.UPDATE_VERTEX_BUFFER_ENTRY: ("_GfxUpdateVertexBuffer",
                                    ("vertex-update-state",), None),
    fc.UPDATE_INDEX_BUFFER_ENTRY: ("_GfxUpdateIndexBuffer",
                                   ("index-update-state",), None),
    fc.LINK_SHADER_ENTRY: ("_GfxLinkShader",
                           ("shader-link-cpu-transition",), None),
    fc.ON_RESET_MASTER_CONTEXT_ENTRY: (
        "_GfxOnResetMasterContext", ("master-context-reset",), None),
    fc.DESTROY_VERTEX_BUFFER_ENTRY: ("_GfxDestroyVertexBuffer",
                                     ("vertex-buffer-release",), None),
    fc.ADD_VERTEX_SHADER_ENTRY: ("_GfxAddVertexShader",
                                 ("vertex-shader-stage",), None),
    fc.ADD_PIXEL_SHADER_ENTRY: ("_GfxAddPixelShader",
                                ("pixel-shader-stage",), None),
    fc.CREATE_SHADER_ENTRY: ("_GfxCreateShader",
                             ("shader-create-header",), None),
    fc.DESTROY_SHADER_ENTRY: ("_GfxDestroyShader",
                              ("shader-destroy-header",), None),
    fc.INITIALIZE_TEXTURE_ENTRY: (
        "_GfxInitializeTexture",
        ("texture-init-header", "texture-init-image-descriptors"), None),
    fc.UPDATE_TEXTURE_ENTRY: ("_GfxUpdateTexture",
                              ("texture-update-header-and-arguments",), None),
    fc.CLEAR_TEXTURE_ENTRY: ("_GfxClearTexture",
                             ("clear-texture-header-cleanup",), None),
    fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY: (
        "_GfxCreateRenderTargetTexture", ("render-target-create-header",), None),
    fc.BEGIN_SCENE_ENTRY: ("_GfxBeginScene", ("begin-scene-state",), None),
    fc.PRESENT_ENTRY: ("_GfxPresent", ("present-cpu-transition",),
                       ("frame", "presented-frame-pixels")),
    fc.CLEAR_ENTRY: ("_GfxClear", ("clear-input-and-preservation",),
                     ("clear", "clear-target-pixels")),
    fc.RESOLVE_ENTRY: ("_GfxResolve", fc.RESOLVE_EFFECTS,
                       ("destination", "resolve-destination-pixels")),
}


def _state_fixture(entry):
    if entry in STATE_CREATE_CASES:
        return lambda mode, candidate: CreateStateContractTests._state(
            entry, mode, candidate=candidate)
    table = {
        fc.SET_DEPTH_STATE_ENTRY: SetDepthStateContractTests._state,
        fc.SET_BLEND_STATE_ENTRY: SetBlendStateContractTests._state,
        fc.SET_RASTERIZER_STATE_ENTRY: SetRasterizerStateContractTests._state,
        fc.SET_VIEWPORT_ENTRY: SetViewportContractTests._state,
        fc.CREATE_SAMPLER_ENTRY: CreateSamplerContractTests._state,
        fc.SETTER_ENTRY: SetVertexBuffersContractTests._state,
        fc.SET_SHADER_ENTRY: SetShaderContractTests._state,
        fc.SET_TEXTURES_ENTRY: SetTexturesContractTests._state,
        fc.SET_INDEX_BUFFER_ENTRY: SetIndexBufferContractTests._state,
        fc.SET_RENDER_TARGET_ENTRY: SetRenderTargetContractTests._state,
        fc.DRAW_ENTRY: lambda mode, candidate: DrawContractTests._state(
            "draw", mode, candidate=candidate),
        fc.DRAW_INDEXED_ENTRY: lambda mode, candidate: DrawContractTests._state(
            "indexed", mode, candidate=candidate),
        fc.CREATE_VERTEX_BUFFER_ENTRY: CreateVertexBufferContractTests._state,
        fc.CREATE_INDEX_BUFFER_ENTRY: CreateIndexBufferContractTests._state,
        fc.UPDATE_VERTEX_BUFFER_ENTRY: UpdateVertexBufferContractTests._state,
        fc.UPDATE_INDEX_BUFFER_ENTRY: UpdateIndexBufferContractTests._state,
        fc.LINK_SHADER_ENTRY: LinkShaderContractTests._state,
        fc.ON_RESET_MASTER_CONTEXT_ENTRY:
            OnResetMasterContextContractTests._state,
        fc.DESTROY_VERTEX_BUFFER_ENTRY:
            DestroyVertexBufferContractTests._state,
        fc.ADD_VERTEX_SHADER_ENTRY: AddVertexShaderContractTests._state,
        fc.ADD_PIXEL_SHADER_ENTRY: AddPixelShaderContractTests._state,
        fc.CREATE_SHADER_ENTRY: CreateShaderContractTests._state,
        fc.DESTROY_SHADER_ENTRY: DestroyShaderContractTests._state,
        fc.INITIALIZE_TEXTURE_ENTRY: InitializeTextureContractTests._state,
        fc.UPDATE_TEXTURE_ENTRY: UpdateTextureContractTests._state,
        fc.CLEAR_TEXTURE_ENTRY: ClearTextureContractTests._state,
        fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY:
            CreateRenderTargetTextureContractTests._state,
        fc.BEGIN_SCENE_ENTRY: BeginSceneContractTests._state,
        fc.PRESENT_ENTRY: PresentContractTests._state,
        fc.CLEAR_ENTRY: ClearContractTests._state,
        fc.RESOLVE_ENTRY: lambda mode, candidate: ResolveContractTests()._state(
            mode, candidate=candidate),
    }
    return lambda mode, candidate: table[entry](mode, candidate=candidate)


def _expected_excluded(entry, left_mode, right_mode):
    if entry in STATE_CREATE_CASES:
        return [hex(offset) for offset in STATE_CREATE_CASES[entry]["unwritten"]]
    if entry == fc.SET_DEPTH_STATE_ENTRY:
        return [hex(offset) for offset in fc.SET_DEPTH_STATE_EXCLUDED]
    if entry == fc.SET_RASTERIZER_STATE_ENTRY:
        return [hex(offset) for offset in fc.SET_RASTERIZER_STATE_PADDING]
    metal = "metal-live" in (left_mode, right_mode)
    if entry == fc.DESTROY_VERTEX_BUFFER_ENTRY:
        return [hex(i) for i in range(8, 12)]
    if entry == fc.CREATE_VERTEX_BUFFER_ENTRY:
        return ["0x8", "0x9", "0xa", "0xb"] if metal else []
    if entry == fc.CREATE_SHADER_ENTRY:
        return ["0x0", "0x1", "0x2", "0x3"] if metal else []
    if entry == fc.ADD_VERTEX_SHADER_ENTRY:
        return ["0x4", "0x5", "0x6", "0x7"] if metal else []
    if entry == fc.ADD_PIXEL_SHADER_ENTRY:
        return [hex(offset) for offset in range(12)] if metal else []
    if entry in (fc.INITIALIZE_TEXTURE_ENTRY, fc.CREATE_INDEX_BUFFER_ENTRY,
                 fc.UPDATE_TEXTURE_ENTRY, fc.SET_INDEX_BUFFER_ENTRY,
                 fc.RESOLVE_ENTRY):
        return ["0x4", "0x5", "0x6", "0x7"] if metal else []
    if entry in (fc.CLEAR_TEXTURE_ENTRY,
                 fc.CREATE_RENDER_TARGET_TEXTURE_ENTRY):
        return [hex(i) for i in range(0x04, 0x18)] if metal else []
    return []


class LiveContractRegistryTests(unittest.TestCase):
    def test_registry_matches_reviewed_inventory(self):
        self.assertEqual(set(fc.LIVE_CONTRACTS), set(LIVE_CONTRACT_INVENTORY))
        for entry, (function, effects, gpu) in LIVE_CONTRACT_INVENTORY.items():
            contract = fc.LIVE_CONTRACTS[entry]
            with self.subTest(entry=entry):
                self.assertEqual(contract.function, function)
                self.assertEqual(contract.effects, effects)
                self.assertEqual(contract.gpu_effect, gpu)
                self.assertTrue(contract.effects)
        self.assertEqual(
            fc.GPU_EFFECTS,
            {function: {"entry": entry, "kind": gpu[0], "effect": gpu[1]}
             for entry, (function, _effects, gpu) in LIVE_CONTRACT_INVENTORY.items()
             if gpu is not None})

    def test_all_contracts_exact_across_comparison_directions(self):
        for entry in LIVE_CONTRACT_INVENTORY:
            fixture = _state_fixture(entry)
            original = fixture("gl", False)
            gl_live = fixture("gl-live", True)
            metal_live = fixture("metal-live", True)
            for left, right in ((original, gl_live), (gl_live, metal_live),
                                (original, metal_live)):
                left_mode = left["record"]["mode"]
                right_mode = right["record"]["mode"]
                with self.subTest(entry=entry, left=left_mode,
                                  right=right_mode):
                    assert_exact(
                        self, entry, left, right,
                        excluded=_expected_excluded(entry, left_mode,
                                                    right_mode))

    def test_common_admission_and_identity_controls(self):
        entry = fc.SET_DEPTH_STATE_ENTRY
        original = SetDepthStateContractTests._state("gl", candidate=False)
        candidate = SetDepthStateContractTests._state("gl-live", candidate=True)

        def compare(change):
            altered = copy.deepcopy(candidate)
            change(altered)
            return fc.compare_live(entry, original, altered)

        controls = (
            ("entry rva",
             lambda s: s["request"].update(rva="0x15ec36a"), "unsupported"),
            ("executable",
             lambda s: s["request"].update(executable_sha256="b" * 64),
             "unsupported"),
            ("invalid mode",
             lambda s: s["record"].update(mode="gl"), "unsupported"),
            ("original provenance",
             lambda s: s["observation"].update(
                 evidence_tier="authentic-candidate"), "unsupported"),
            ("candidate provenance",
             lambda s: s["observation"].update(
                 evidence_tier="authentic-original"), "unsupported"),
            ("caller",
             lambda s: s["observation"].update(
                 return_address=s["observation"]["return_address"] + 8),
             "incomparable"),
            ("invocation",
             lambda s: s["observation"].update(invocation=2), "incomparable"),
            ("incomplete",
             lambda s: s["observation"]["admission"].update(complete=False),
             "incomplete"),
            ("missing region",
             lambda s: s["observation"]["memory"]["entry"].pop("master"),
             "incomplete"),
            ("malformed extent",
             lambda s: s["observation"]["memory"]["entry"]["master"].update(
                 bytes="00" * 8), "incomplete"),
            ("exit region identity",
             lambda s: s["observation"]["memory"]["exit"]["master"].update(
                 address=s["observation"]["memory"]["exit"]["master"]["address"] + 8),
             "incomplete"),
        )
        for name, change, expected in controls:
            with self.subTest(control=name):
                if name == "original provenance":
                    mutated = copy.deepcopy(original)
                    change(mutated)
                    result = fc.compare_live(entry, mutated, candidate)
                else:
                    result = compare(change)
                self.assertEqual(result["disposition"], expected, result)
        unrelated = copy.deepcopy(candidate)
        unrelated["request"]["function"] = "_GfxOtherDepthState"
        with mock.patch("tools.research.function_names",
                        return_value={"_GfxSetDepthStencilState"}):
            self.assertEqual(
                fc.compare_live(entry, original, unrelated)["disposition"],
                "incomparable")

    def test_shifted_invocations_require_explicit_selection(self):
        entry = fc.SET_DEPTH_STATE_ENTRY
        original = SetDepthStateContractTests._state("gl", candidate=False)
        candidate = SetDepthStateContractTests._state("metal-live", candidate=True)
        original["observation"]["invocation"] = 3
        candidate["observation"]["invocation"] = 1
        self.assertEqual(
            fc.compare_live(entry, original, candidate)["disposition"],
            "incomparable")
        for state in (original, candidate):
            state["allow_invocation_shift"] = True
        assert_exact(self, entry, original, candidate,
                     excluded=fc.SET_DEPTH_STATE_EXCLUDED)

    def test_rendering_cpu_effects_do_not_credit_gpu_effects(self):
        for entry, fixture, cpu_effects, gpu_effect in (
                (fc.PRESENT_ENTRY,
                 lambda mode, candidate: PresentContractTests._state(
                     mode, candidate=candidate),
                 ("present-cpu-transition",), "presented-frame-pixels"),
                (fc.RESOLVE_ENTRY,
                 lambda mode, candidate: ResolveContractTests()._state(
                     mode, candidate=candidate),
                 fc.RESOLVE_EFFECTS, "resolve-destination-pixels"),
                (fc.CLEAR_ENTRY,
                 lambda mode, candidate: ClearContractTests._state(
                     mode, candidate=candidate),
                 ("clear-input-and-preservation",), "clear-target-pixels")):
            original = fixture("gl", False)
            candidate = fixture("gl-live", True)
            with self.subTest(entry=entry):
                with mock.patch.object(trace, "admit_acquisition",
                                       side_effect=[
                                           {**original, "path": "o"},
                                           {**candidate, "path": "g"}]):
                    result = fc.compare_retained("o", "g")
                self.assertEqual(result["disposition"], "exact", result)
                self.assertEqual(result["effects"], list(cpu_effects))
                self.assertNotIn(gpu_effect, result["effects"])
                self.assertIn(
                    gpu_effect, {item["effect"] for item in fc.GPU_EFFECTS.values()})

    def test_contract_fixture_inventory_is_complete(self):
        fixtures = {entry: _state_fixture(entry)
                    for entry in fc.LIVE_CONTRACTS}
        self.assertEqual(set(fixtures), set(fc.LIVE_CONTRACTS))


class SetterTrustedPathTests(unittest.TestCase):
    """Input diagnostics and continuation-admission controls."""

    HANDLE, ELEMENT, HEADER = 0x1000, 0x2000, 0x3000

    def test_incoming_binding_differences_are_diagnostic_only(self):
        original = SetVertexBuffersContractTests._state("gl", candidate=False)
        metal = SetVertexBuffersContractTests._state(
            "metal-live", candidate=True)

        def compare():
            with mock.patch.object(trace, "admit_acquisition",
                                   side_effect=[original, metal]):
                return fc.compare_retained("original", "metal")

        for state, value in ((original, 4), (metal, 1)):
            state["path"] = state["record"]["mode"]
            observation = state["observation"]
            entry = observation["memory"]["entry"]
            entry["samplers"] = entry["buffer_element"]
            entry["sampler_header"] = {
                "address": self.HEADER,
                "bytes": (bytes(20) + struct.pack("<f", value)).hex()}
            state["request"].update(
                registers=["rdi", "r9"],
                memory=[{"name": key} for key in entry])
            for phase in ("entry", "exit"):
                patch_memory(observation, phase=phase,
                             offset=0xA8 - 0x64, value=value, size=4)
        result = compare()
        self.assertEqual(result["disposition"], "exact")
        self.assertEqual(result["input_differences"], {"master+0xa8": [4, 1]})
        for state in (original, metal):
            state["observation"]["registers"]["entry"]["r9"] = self.ELEMENT
            state["request"].update(rva="0x15ecbf2", function="_GfxSetTextures")
        result = compare()
        self.assertEqual(result["disposition"], "incomplete")
        self.assertEqual(result["input_differences"]["sampler+0x14"],
                         [4.0, 1.0])
        metal["observation"]["invocation"] = 2
        self.assertNotIn("input_differences", compare())
        metal["observation"]["invocation"] = 1
        metal["observation"]["memory"]["entry"]["sampler_header"]["address"] += 1
        metal["request"]["memory"] = [
            {"name": "samplers"}, {"name": "sampler_header"}]
        self.assertNotIn("input_differences", compare())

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

    def test_explicit_invocation_selection_and_shift_correspondence(self):
        original = SetVertexBuffersContractTests._state("gl", candidate=False)
        metal = SetVertexBuffersContractTests._state(
            "metal-live", candidate=True)
        original["path"], metal["path"] = "ref", "cand"
        original["observation"]["invocation"] = 3
        metal["observation"]["invocation"] = 1

        def run_compare(**kwargs):
            with mock.patch.object(trace, "admit_acquisition", side_effect=[original, metal]) as admit:
                return fc.compare_retained("ref", "cand", **kwargs), admit.call_args_list

        default, _ = run_compare()
        self.assertEqual(default["disposition"], "incomparable")
        one_sided, _ = run_compare(reference_invocation=3)
        self.assertEqual(one_sided["disposition"], "incomparable")
        paired, calls = run_compare(reference_invocation=3, candidate_invocation=1)
        self.assertEqual(paired["disposition"], "exact")
        self.assertEqual(
            (paired["identity"]["reference_invocation"], paired["identity"]["candidate_invocation"],
             paired["identity"]["invocation_correspondence"]), (3, 1, "explicit_shift"))
        self.assertEqual([c.kwargs["selected"] for c in calls], [3, 1])
        metal["observation"]["return_address"] += 4
        mismatched_caller, _ = run_compare(reference_invocation=3, candidate_invocation=1)
        self.assertEqual(mismatched_caller["disposition"], "incomparable")
        for bad in ({"reference_invocation": 0}, {"candidate_invocation": trace.MAX_INVOCATION + 1}):
            with self.assertRaises(ValueError):
                fc.compare_retained("ref", "cand", **bad)

    def test_trace_flush_reserve_and_boundary_summary_fields(self):
        report = {
            "status": "stopped", "phase": "after_init", "boundary": "_GfxPresent",
            "boundary_kind": "expected_unsupported_engine_boundary",
            "boundary_disposition": "expected_unsupported_engine_boundary",
            "boundary_rva": "0x15ea6cb", "caller_rva": "0x149db0e", "ops_executed": 2,
            "init_attempted": True, "init_succeeded": True, "handoff_verified": True,
            "context_active": True, "events": [
                {"kind": "init_success", "reason": ""},
                {"kind": "expected_unsupported_engine_boundary", "reason": "guarded entry"}],
        }
        summary, issues = original_process.metal_report_observation(report)
        self.assertEqual(issues, [])
        self.assertEqual((summary["ops_executed"], summary["caller_rva"], summary["boundary_reason"]),
                         (2, "0x149db0e", "guarded entry"))

        captured_spec = {}
        out = support.scratch(self) / "trace-out"
        exe = support.scratch(self) / "eu4"
        exe.write_bytes(b"exe")
        fake_obs = {"status": "no-invocation", "killed": True, "pid": 123, "debuggee_state": "exited"}

        def fake_run(cmd, *, timeout, env, **kwargs):
            captured_spec["timeout"] = timeout
            captured_spec["spec"] = json.loads(Path(env["EU4_TRACE_SPEC"]).read_text())
            captured_spec["now"] = time.monotonic()
            (out / "observation.json").write_text(json.dumps(fake_obs))
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with (mock.patch.object(original_process.process, "run", side_effect=fake_run),
              mock.patch.object(original_process, "_stop_game", return_value={
                  "started": True, "identity_known": True, "terminated": True, "reaped": True})):
            original_process.run(Path("/tmp/script.py"), {"function": "f"}, exe=exe, timeout=40.0,
                                 out=out, deadline=time.monotonic() + 50.0)
        self.assertNotIn("deadline_monotonic", captured_spec["spec"])
        self.assertGreater(captured_spec["spec"]["inner_budget"], 0.0)
        self.assertLess(captured_spec["spec"]["inner_budget"],
                        captured_spec["timeout"] - 3.5)

        multi = trace._public_summary({
            "ok": False, "mode": "gl",
            "operational": {"ok": True, "problems": [], "execution_outcome": "completed", "settled": True},
            "scientific": {"status": "incomplete", "problems": ["partial"], "diagnostics": [],
                           "breakpoint_hit_count": 12, "caller_match_count": 2},
            "request": {"function": "_GfxSetDepthStencilState", "rva": "0x15ea261", "count": 4},
            "observation": {
                "status": "captured", "image_base": 0x100000000, "evidence_tier": "authentic-original",
                "invocations": [
                    {"invocation": 1, "status": "captured", "caller": "GfxInit",
                     "return_address": 0x1015ea4dd, "returned": True},
                    {"invocation": 2, "status": "captured", "caller": "Setup2d",
                     "return_address": 0x10149aa10, "returned": True}],
            },
        }, Path("/tmp/r"), "gl", None)
        self.assertEqual(
            [(e["invocation"], e["caller"], e["caller_rva"]) for e in multi["invocations_summary"]],
            [(1, "GfxInit", "0x15ea4dd"), (2, "Setup2d", "0x149aa10")])
        self.assertEqual((multi["scientific"]["breakpoint_hit_count"],
                          multi["scientific"]["caller_match_count"]), (12, 2))

    def test_function_trace_forwards_launch_arguments(self):
        import importlib.util
        captured = {}
        fake_lldb = mock.MagicMock(debugger=None)
        def launch_info(argv):
            captured["argv"] = argv
            return mock.MagicMock()
        fake_lldb.SBLaunchInfo.side_effect = launch_info
        error = mock.MagicMock()
        error.Success.return_value = False
        fake_lldb.SBError.return_value = error
        debugger = mock.MagicMock()
        target = mock.MagicMock()
        debugger.CreateTarget.return_value = target
        target.BreakpointCreateByName.return_value.GetNumLocations.return_value = 0
        out = support.scratch(self) / "trace-args"
        out.mkdir()
        exe = support.scratch(self) / "eu4"
        exe.write_bytes(b"exe")
        for arguments in (["--continuelastsave"], []):
            captured.clear()
            spec_doc = {"exe": str(exe), "out": str(out / "observation.json"),
                        "environment": {}, "arguments": arguments}
            spec_path = out / "spec.json"
            spec_path.write_text(json.dumps(spec_doc))
            with mock.patch.dict(sys.modules, {"lldb": fake_lldb}), \
                    mock.patch.dict(os.environ, {"EU4_TRACE_SPEC": str(spec_path)}):
                spec = importlib.util.spec_from_file_location(
                    f"eu4_function_trace_args_{len(arguments)}", trace.SCRIPT)
                ft = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(ft)
                ft.main(debugger)
            self.assertEqual(captured["argv"], arguments)
            self.assertEqual(json.loads((out / "observation.json").read_text())["status"],
                             "launch-failed")

    def test_direct_callsite_decoder_and_fallback(self):
        """T1: _direct_callsite recognizes direct E8 rel32 calls and falls back otherwise."""
        import importlib.util
        fake_lldb = mock.MagicMock(debugger=None)
        with mock.patch.dict(sys.modules, {"lldb": fake_lldb}):
            spec = importlib.util.spec_from_file_location("eu4_function_trace_test", trace.SCRIPT)
            ft = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(ft)
        base = 0x100000000
        err = mock.MagicMock()
        err.Success.return_value = True
        proc = mock.MagicMock()
        # Positive and negative rel32 targeting 0x15ea789 from caller_rva 0x150d8bb / 0x1600000.
        for caller, target in ((0x150d8bb, 0x15ea789), (0x1600000, 0x15ea789)):
            proc.ReadMemory.return_value = b"\xe8" + struct.pack("<i", target - caller)
            self.assertEqual(ft._direct_callsite(proc, base, caller, target, err),
                             base + caller - 5)
        # Wrong target, non-E8 indirect call, short caller_rva, or failed read fall back to None.
        proc.ReadMemory.return_value = b"\xe8" + struct.pack("<i", 0x1234)
        self.assertIsNone(ft._direct_callsite(proc, base, 0x150d8bb, 0x15ea789, err))
        proc.ReadMemory.return_value = b"\xff\xd0\x90\x90\x90"
        self.assertIsNone(ft._direct_callsite(proc, base, 0x150d8bb, 0x15ea789, err))
        self.assertIsNone(ft._direct_callsite(proc, base, 4, 0x15ea789, err))
        err.Success.return_value = False
        self.assertIsNone(ft._direct_callsite(proc, base, 0x150d8bb, 0x15ea789, err))
