import json
import math
import os
from pathlib import Path
import subprocess
import unittest
from unittest import mock
from tests import support
from tools import evidence, research

TARGET = research.load_target()
SHA = TARGET["sha256"]
BASE = int(TARGET["image_base"])
ENTRY = "0x15ec36a"


def _response(status="present", result=None, total=None, returned=None, **fields):
    raw = {"program_name": "eu4", "image_base": BASE, "executable_sha256": SHA,
           "ghidra_version": "12.2", "status": status, "result": result}
    if total is not None: raw["total"] = total
    if returned is not None: raw["returned"] = returned
    raw.update(fields)
    return raw


def _function(name="f", rva=ENTRY):
    return {"entry_rva": rva, "name": name}


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.root = support.scratch(self)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "EU4_test.gpr").write_text("")
        (self.project / "EU4_test.rep").mkdir()
        self.metadata = self.root / "ghidra_project.json"
        self._metadata()
        self.enterContext(mock.patch.object(
            research, "_headless", return_value=Path("/fake/analyzeHeadless")))
        self.runner = self.enterContext(mock.patch.object(research.process, "run"))
        self.request = None

    def _metadata(self, **changes):
        document = {"project_dir": str(self.project), "project_name": "EU4_test",
                    "program_name": "eu4", "image_base": BASE} | changes
        self.metadata.write_text(json.dumps(document), encoding="utf-8")

    def _run(self, operation, target, raw=None, *, exit_code=0, raise_timeout=False, **kwargs):
        self.runner.reset_mock()
        self.request = None
        def fake(command, **_):
            self.request = json.loads(Path(command[-2]).read_text())
            if raise_timeout:
                raise TimeoutError("late")
            if raw is not None:
                Path(command[-1]).write_text(raw if isinstance(raw, str) else json.dumps(raw))
            return subprocess.CompletedProcess(
                [str(argument) for argument in command], exit_code, "", "")
        self.runner.side_effect = fake
        return research.query(operation, target, project_metadata=self.metadata, **kwargs)

    def _run_emulate(self, request, raw=None, *, exit_code=0,
                     raise_timeout=False, **kwargs):
        self.runner.reset_mock()
        self.request = None
        def fake(command, **_):
            self.request = json.loads(Path(command[-2]).read_text())
            if raise_timeout:
                raise TimeoutError("late")
            if raw is not None:
                Path(command[-1]).write_text(
                    raw if isinstance(raw, str) else json.dumps(raw))
            return subprocess.CompletedProcess(
                [str(argument) for argument in command], exit_code, "", "")
        self.runner.side_effect = fake
        return research.emulate(request, project_metadata=self.metadata, **kwargs)

    def _emulation_response(self, **changes):
        result = {
            "scope": "instruction_window", "completion": "instruction_window",
            "normal_return": False, "return_pc": None,
            "entry_rsp": "0x101de4ff8", "exit_rsp": "0x101de4ff8",
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "executed_instructions": 5, "max_steps": 64,
            "termination": "boundary", "status": "completed",
            "writable_block": {"name": "ram", "address": "0x101de4000",
                               "size": 0x10000},
            "regions": [{"address": "0x101de4000", "size": 16,
                         "access": "read_write", "pre": "00" * 16,
                         "post": "00" * 16}],
            "stack": {"address": "0x101de5000", "size": 0x2000,
                      "access": "read_write", "pre": "cc" * 0x2000,
                      "post": "cc" * 0x2000},
            "access": {"reads": 3, "writes": 1, "code_reads": 2,
                       "code_writes": 0, "stack_reads": 1,
                       "stack_writes": 0, "declared_reads": 0,
                       "declared_writes": 1, "undeclared": 0,
                       "undeclared_reads": 0, "undeclared_writes": 0,
                       "executable_writes": 0},
            "undeclared": [], "violations": [],
            "initial_registers": {"RDI": "0x101de4000", "RSI": "0x7f",
                                  "RSP": "0x101de4ff8",
                                  "RIP": "0x1015ed175", "RAX": "0xdeadbeef"},
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f",
                          "RSP": "0x1015ed4ff8",
                          "RIP": "0x1015ed182", "RAX": "0xdeadbeef"},
            "supported": {"registers": ["RAX", "RBX", "RCX", "RDX", "RSI",
                                        "RDI", "RBP", "R8", "R9", "R10", "R11",
                                        "R12", "R13", "R14", "R15"],
                          "engine_registers": ["RSP", "RIP"],
                          "excluded_state": ["RFLAGS", "XMM"]},
            "tool": {"name": "ghidra-pcode-emulator", "version": "12.2"},
            "unsupported": []}
        result.update(changes)
        return _response(status=result["status"], result=result)

    def test_emulation_requests_are_bounded_and_forwarded(self):
        request = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                   "max_steps": 64,
                   "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                                "access": "read_write"}],
                   "registers": {"RSI": "0x7f", "RAX": "0xdeadbeef"}}
        document = self._run_emulate(request, self._emulation_response())
        self.assertEqual(document["status"], "completed")
        self.assertEqual(document["evidence_tier"], "emulated-original")
        self.assertEqual(document["result"]["executed_instructions"], 5)
        command = [str(argument) for argument in self.runner.call_args.args[0]]
        self.assertIn("EmulateFunction.java", command)
        self.assertEqual(self.request["entry_rva"], "0x15ed175")
        self.assertEqual(self.request["regions"][0]["address"], "0x101de4000")
        self.assertEqual(len(self.request["regions"][0]["bytes"]) // 2, 16)
        self.assertEqual(self.request["regions"][0]["access"], "read_write")
        self.assertEqual(self.request["registers"], request["registers"])
        self.assertEqual(document["project_metadata_sha256"],
                         evidence.sha256_bytes(self.metadata.read_bytes()))

    def test_emulation_state_and_regions_are_reconciled(self):
        base = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                "max_steps": 64,
                "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                             "access": "read_write"}],
                "registers": {"RSI": "0x7f"}}
        document = self._run_emulate(base, self._emulation_response())
        self.assertEqual(document["status"], "completed")
        # Inconsistent requested pre-state is refused, not accepted as observed.
        pre = self._emulation_response()
        pre["result"]["regions"][0]["pre"] = "ff" * 16
        document = self._run_emulate(base, pre)
        self.assertEqual(document["status"], "invalid")
        self.assertIn("pre-state", document["detail"])
        # Inconsistent initial registers are refused.
        bad_register = self._emulation_response()
        bad_register["result"]["initial_registers"]["RSI"] = "0x0"
        document = self._run_emulate(base, bad_register)
        self.assertEqual(document["status"], "invalid")
        self.assertIn("initial register", document["detail"])
        # Independently ordered region tables are matched by address.
        swapped = self._emulation_response()
        swapped["result"]["regions"].append(
            {"address": "0x101de4100", "size": 4, "access": "read",
             "pre": "00" * 4, "post": "00" * 4})
        swapped["result"]["regions"].reverse()
        request = dict(base, regions=[
            {"address": "0x101de4000", "bytes": "00" * 16,
             "access": "read_write"},
            {"address": "0x101de4100", "bytes": "00" * 4, "access": "read"}])
        document = self._run_emulate(request, swapped)
        self.assertEqual(document["status"], "completed", document)
        self.assertEqual([region["address"] for region in document["result"]["regions"]],
                         ["0x101de4000", "0x101de4100"])
        # A write to executable memory is refused.
        executable = self._emulation_response()
        executable["result"]["access"]["code_writes"] = 1
        executable["result"]["access"]["writes"] = 2
        executable["result"]["access"]["executable_writes"] = 1
        executable["result"]["violations"] = [{
            "kind": "write", "classification": "executable_write",
            "address": "0x1015ed175", "size": 1}]
        document = self._run_emulate(base, executable)
        self.assertEqual(document["status"], "invalid")
        self.assertIn("executable memory", document["detail"])
        # Completion cannot be claimed without the corresponding termination.
        inconsistent = self._emulation_response(termination="step_limit")
        document = self._run_emulate(base, inconsistent)
        self.assertEqual(document["status"], "invalid")
        self.assertIn("claims completion", document["detail"])

    def test_emulation_scope_and_completion_are_admitted(self):
        base = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                "max_steps": 64,
                "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                             "access": "read_write"}]}
        window = self._run_emulate(base, self._emulation_response())
        self.assertEqual(window["status"], "completed")
        self.assertEqual(window["result"]["completion"], "instruction_window")
        self.assertFalse(window["result"]["normal_return"])

        request = dict(base, scope="function_invocation",
                       return_rva="0x15ed190")
        returned = hex(BASE + 0x15ED190)
        invocation = self._run_emulate(request, self._emulation_response(
            scope="function_invocation", completion="function_invocation",
            normal_return=True, return_pc=returned, termination="return",
            exit_rsp=hex(0x101DE4FF8 + 8)))
        self.assertEqual(invocation["status"], "completed")
        self.assertEqual(invocation["result"]["scope"], "function_invocation")
        for change, message in (
                ({"return_pc": "0x0"}, "return PC or stack"),
                ({"exit_rsp": "0x101de4ff8"}, "return PC or stack"),
                ({"normal_return": False}, "normal return"),
                ({"completion": "instruction_window"}, "normal return")):
            with self.subTest(change=change):
                response = {"scope": "function_invocation",
                            "completion": "function_invocation",
                            "normal_return": True, "return_pc": returned,
                            "termination": "return",
                            "exit_rsp": hex(0x101DE4FF8 + 8)}
                response.update(change)
                document = self._run_emulate(
                    request, self._emulation_response(**response))
                self.assertEqual(document["status"], "invalid")
                self.assertIn(message, document["detail"])

    def test_emulation_request_refusals_do_not_invoke_ghidra(self):
        base = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                "max_steps": 64,
                "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                             "access": "read_write"}]}
        for change, message in (
                ({"entry_rva": "15ed175"}, "0x-prefixed RVA"),
                ({"end_rva": "0x15ed175"}, "must follow"),
                ({"end_rva": "0x15fd176"}, "exceeds 0x10000"),
                ({"max_steps": 0}, "max_steps"),
                ({"unknown": 1}, "unknown emulation request field"),
                ({"regions": [{"address": "0x101de4000", "bytes": "00",
                               "size": 16, "access": "read"}]},
                 "exactly one of bytes or size"),
                ({"regions": [{"address": "0x101de4000", "size": 16,
                               "access": "execute"}]}, "access is invalid"),
                ({"regions": [{"address": "0x101de4000", "size": 16,
                               "fill": 300, "access": "read"}]}, "fill is invalid"),
                ({"registers": {"RSP": "0x1"}}, "engine-established"),
                ({"registers": {"RAX": True}}, "invalid value"),
                ({"scope": "full"}, "scope must"),
                ({"scope": "function_invocation"}, "return_rva"),
                ({"return_rva": "0x15ed190"}, "requires function_invocation")):
            with self.subTest(change=change):
                document = self._run_emulate(dict(base, **change),
                                             self._emulation_response())
                self.assertEqual(document["status"], "invalid")
                self.assertIn(message, document["detail"])
                self.assertEqual(self.runner.call_count, 0)

    def test_emulate_cli_returns_structured_results(self):
        import subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as directory:
            request = Path(directory) / "request.json"
            request.write_text('{"entry_rva": "not-an-rva"}')
            completed = subprocess.run(
                [sys.executable, "-m", "tools.emulate", "--request",
                 str(request), "--out", str(Path(directory) / "out")],
                capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads(completed.stdout)
        self.assertEqual(document["status"], "invalid")
        self.assertTrue(document["artifact"]["path"].endswith("emulation.json"))
        self.assertEqual(len(document["artifact"]["sha256"]), 64)

    def test_emulation_summary_is_bounded(self):
        from tools import emulate as emulator
        document = {
            "operation": "emulate", "status": "completed",
            "evidence_tier": "emulated-original",
            "result": {
                "status": "completed", "scope": "instruction_window",
                "completion": "instruction_window", "termination": "return",
                "normal_return": True, "executed_instructions": 3,
                "max_steps": 64,
                "access": {"reads": 3, "writes": 1, "undeclared": 0},
                "unsupported": [],
                "regions": [{"address": "0x101de4000", "size": 0x10000,
                             "pre": "00" * 0x10000, "post": "00" * 0x10000}],
            }}
        bounded = emulator.summary(document, {"path": "/tmp/e.json",
                                               "sha256": "a" * 64})
        self.assertEqual(bounded["result"]["regions"], 1)
        self.assertLess(len(json.dumps(bounded)), 4096)
        self.assertNotIn("00" * 0x100, json.dumps(bounded))

    def test_emulation_result_classification(self):
        request = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                   "max_steps": 1,
                   "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                                "access": "read_write"}]}
        limited = self._run_emulate(
            request, self._emulation_response(
                status="step_limit", termination="step_limit",
                executed_instructions=1, max_steps=1))
        self.assertEqual((limited["status"], limited["result"]["termination"]),
                         ("incomplete", "step_limit"))
        failed = self._run_emulate(
            request, self._emulation_response(
                status="execution_error", termination="memory_fault",
                executed_instructions=0, max_steps=1))
        self.assertEqual(failed["status"], "execution_error")
        timeout = self._run_emulate(request, raise_timeout=True)
        self.assertEqual(timeout["status"], "timeout")
        wrong = self._run_emulate(
            request, self._emulation_response(executed_instructions=99,
                                              max_steps=1))
        self.assertEqual(wrong["status"], "invalid")
        identity = self._run_emulate(
            request, dict(self._emulation_response(max_steps=1),
                          executable_sha256="0" * 64))
        self.assertEqual(identity["status"], "identity_mismatch")

    def test_command_construction_is_read_only(self):
        document = self._run("function", "_GfxSetConstantBuffer",
                             _response(result=_function("_GfxSetConstantBuffer")))
        self.assertEqual(document["status"], "present")
        command = [str(argument) for argument in self.runner.call_args.args[0]]
        prefix = ["/fake/analyzeHeadless", str(self.project.resolve()), "EU4_test",
                  "-process", "eu4", "-noanalysis", "-readOnly",
                  "-scriptPath", str(research.SCRIPT_DIR),
                  "-postScript", "QueryProgram.java"]
        self.assertEqual(command[:len(prefix)], prefix)
        self.assertEqual(len(command), len(prefix) + 2)
        self.assertEqual(self.request["query"],
                         {"kind": "name", "value": "_GfxSetConstantBuffer"})
        self.assertEqual(document["project_metadata_sha256"],
                         evidence.sha256_bytes(self.metadata.read_bytes()))

    def test_project_admission(self):
        def reject():
            document = self._run("function", ENTRY)
            self.assertEqual((document["status"], document["result"]), ("unavailable", None))
            self.runner.assert_not_called()
        with self.subTest(case="metadata"):
            self.metadata.unlink(); reject()
        (self.project / "-process.gpr").write_text("")
        (self.project / "-process.rep").mkdir()
        for changes in ({"image_base": 1},
                        {"project_dir": os.path.relpath(self.project, Path.cwd())},
                        {"project_name": "-process"},
                        {"program_name": "--deleteProject"}):
            with self.subTest(changes=changes):
                self._metadata(**changes); reject()
        with self.subTest(case="gpr"):
            self._metadata(); (self.project / "EU4_test.gpr").unlink(); reject()
            (self.project / "EU4_test.gpr").write_text("")
        with self.subTest(case="rep"):
            self._metadata(); (self.project / "EU4_test.rep").rmdir(); reject()
            (self.project / "EU4_test.rep").mkdir()
        with self.subTest(case="dot"):
            hidden = self.root / ".hidden/project"
            hidden.mkdir(parents=True)
            (hidden / "EU4_test.gpr").write_text("")
            (hidden / "EU4_test.rep").mkdir()
            self._metadata(project_dir=str(hidden)); reject()

    def test_identity_mismatch_discards_result(self):
        for name, fields in {"digest": {"executable_sha256": "ab" * 32},
                             "base": {"image_base": BASE + 1},
                             "program": {"program_name": "other"},
                             "version": {"ghidra_version": ""}}.items():
            with self.subTest(case=name):
                document = self._run("decompile", ENTRY, _response(
                    result={"entry_rva": ENTRY, "name": "f", "decompile_status": "success",
                            "pseudocode": "SECRET"}, total=6, returned=6, **fields))
                self.assertEqual(document["status"], "identity_mismatch")
                self.assertIsNone(document["result"])
                self.assertNotIn("SECRET", json.dumps(document))

    def test_request_admission(self):
        document = self._run("callers", "0X15EC36A", _response(
            result={**_function(), "functions": []}, total=0, returned=0))
        self.assertEqual(document["query"], {"kind": "rva", "value": ENTRY})
        self.assertEqual(self.request["query"], {"kind": "rva", "value": ENTRY})
        self.assertEqual(self.request["limit"], 100)
        self._run("decompile", ENTRY, _response(
            result={**_function(), "decompile_status": "success", "pseudocode": "x"},
            total=1, returned=1))
        self.assertEqual(self.request["limit"], 8000)
        for value in ("0x-1", "0x10000000000000000"):
            with self.subTest(value=value), self.assertRaises(research.ResearchError):
                self._run("address", value)
        with self.assertRaises(research.ResearchError):
            self._run("address", "_GfxDraw")
        for kwargs in ({"offset": -1}, {"offset": research.MAX_OFFSET + 1},
                       {"limit": 0}, {"limit": research.MAX_ROWS + 1},
                       {"timeout": 0}, {"timeout": math.inf}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                self._run("callers", ENTRY, **kwargs)
        with self.assertRaises(ValueError):
            self._run("decompile", ENTRY, limit=research.MAX_TEXT_CHARS + 1)

    def test_result_classification(self):
        absent = self._run("resolve", "_Missing", _response("absent", {"matches": []},
                                                            total=0, returned=0))
        self.assertEqual((absent["status"], absent["result"]["matches"]), ("absent", []))
        present = self._run("resolve", "_Only", _response(
            result={"matches": [_function("a")]}, total=1, returned=1))
        self.assertEqual(present["status"], "present")
        ambiguous = self._run("resolve", "_Dup", _response(
            "ambiguous", {"matches": [_function("a")]}, total=2, returned=1), limit=1)
        self.assertEqual((ambiguous["status"], ambiguous["next_offset"]), ("ambiguous", 1))
        multiple = self._run("function", "_Dup", _response("ambiguous", match_count=3))
        self.assertEqual((multiple["status"], multiple["result"], multiple["match_count"]),
                         ("ambiguous", None, 3))
        self.assertEqual(self._run("address", "0x1", _response("unmapped"))["status"],
                         "unmapped")
        rejected = {
            "present without match": ("resolve", "_Missing", _response(
                result={"matches": []}, total=0, returned=0)),
            "malformed match": ("resolve", "_Dup", _response(
                result={"matches": [None]}, total=1, returned=1)),
            "ambiguous by RVA": ("resolve", ENTRY, _response(
                "ambiguous", {"matches": [_function("a")]}, total=2, returned=1)),
            "wrong address RVA": ("address", ENTRY, _response(result={"rva": "0x1234"})),
            "wrong resolve RVA": ("resolve", ENTRY, _response(
                result={"matches": [_function(rva="0x1234")]}, total=1, returned=1)),
            "ambiguous function by RVA": ("function", ENTRY,
                                          _response("ambiguous", match_count=2)),
        }
        for name, (operation, target, raw) in rejected.items():
            with self.subTest(case=name):
                self.assertEqual(self._run(operation, target, raw, limit=1)["status"],
                                 "unavailable")
        with self.subTest(case="wrong function RVA"):
            document = self._run("callers", ENTRY, _response(
                result={**_function(rva="0x1234"), "functions": [_function()]},
                total=2, returned=1), limit=1)
            self.assertEqual(document["status"], "unavailable")
            self.assertIsNone(document["result"])
            self.assertNotIn("next_offset", document)

    def test_pagination_contract(self):
        cases = ((2, 2, 5, 2, 2, 4), (4, 2, 5, 1, 1, None), (5, 2, 5, 0, 0, None),
                 (0, 2, 5, 0, 0, "bad"), (4, 2, 5, 2, 2, "bad"),
                 (0, 1, 5, 2, 2, "bad"), (0, 2, 5, 2, 1, "bad"))
        for offset, limit, total, returned, actual, expected in cases:
            with self.subTest(offset=offset, limit=limit, returned=returned):
                rows = [_function(str(i)) for i in range(actual)]
                document = self._run("callers", ENTRY, _response(
                    result={**_function(), "functions": rows},
                    total=total, returned=returned), offset=offset, limit=limit)
                if expected == "bad":
                    self.assertEqual(document["status"], "unavailable")
                else:
                    self.assertEqual((document["status"], document["next_offset"]),
                                     ("present", expected))

    def test_execution_failure_is_not_scientific(self):
        cases = {"missing": (None, 0), "json": ("{", 0),
                 "exit": (_response(result=_function()), 1),
                 "status": (_response(status=["present"], result=_function()), 0),
                 "identity": (_response(status="identity_mismatch", result=_function()), 0),
                 "oversize": (_response(result={**_function(),
                                                "padding": "x" * research.MAX_RESPONSE_BYTES}), 0)}
        for name, (raw, code) in cases.items():
            with self.subTest(case=name):
                document = self._run("function", ENTRY, raw, exit_code=code)
                self.assertEqual(document["status"], "unavailable")
                self.assertIsNone(document["result"])
                if name == "oversize":
                    self.assertIn("smaller page", document["detail"])
        with self.subTest(case="timeout"):
            self.assertEqual(self._run("function", ENTRY, raise_timeout=True)["status"],
                             "timeout")

    def test_retained_output_uses_admission(self):
        document = {"operation": "resolve", "query": {"kind": "name", "value": "f"},
                    "status": "present", "identity": {"program_name": "eu4"},
                    "result": {"matches": [_function()]}}
        def invoke(destination):
            return research.main(["resolve", "f", "--out", str(destination)])
        with mock.patch.object(research, "query", return_value=document) as query, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            allowed = self.root / "retained"
            self.assertEqual(invoke(allowed), 0)
            self.assertEqual(json.loads((allowed / "query.json").read_text()), document)
            evidence_root = self.root / "evidence"
            (evidence_root / "original").mkdir(parents=True)
            query.reset_mock()
            with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence_root)}):
                self.assertEqual(invoke(evidence_root / "original/x"), 2)
                query.assert_not_called()
            self.assertFalse((evidence_root / "original/x").exists())
            destination = self.root / "race"
            def create(*args, **kwargs):
                destination.mkdir()
                (destination / "query.json").write_text("existing")
                return document
            query.side_effect = create
            self.assertEqual(invoke(destination), 2)
            self.assertEqual((destination / "query.json").read_text(), "existing")


if __name__ == "__main__":
    unittest.main()


class EmulationIntegrationTests(unittest.TestCase):
    """Real Ghidra P-code execution; skipped unless explicitly provisioned."""

    def test_force_wireframe_emulated_original(self):
        install = os.environ.get("GHIDRA_INSTALL")
        if not install or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        project = evidence.root() / "original/ghidra_project.json"
        if not project.is_file():
            self.skipTest("the pinned Ghidra project is absent")
        request = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182",
                   "max_steps": 64,
                   "regions": [{"address": "0x101de4000", "size": 0x1A0,
                                "fill": 0, "access": "read_write"}],
                   "registers": {"RDI": "0x101de4000", "RSI": "0x7f",
                                 "RAX": "0xdeadbeef", "RBP": "0xfeedface"}}
        document = research.emulate(request, timeout=300)
        self.assertEqual(document["status"], "completed", document)
        result = document["result"]
        self.assertEqual(result["executed_instructions"], 5)
        self.assertEqual(result["termination"], "return")
        self.assertTrue(result["normal_return"])
        self.assertEqual(result["completion"], "instruction_window")
        self.assertEqual(result["tool"]["name"], "ghidra-pcode-emulator")
        self.assertEqual(result["access"]["undeclared"], 0)
        region, = result["regions"]
        self.assertEqual((region["address"], region["size"], region["access"]),
                         ("0x101de4000", 0x1A0, "read_write"))
        pre = bytes.fromhex(region["pre"])
        post = bytes.fromhex(region["post"])
        self.assertEqual(pre[:0x194], post[:0x194])
        self.assertEqual(post[0x194], 0x7F)
        self.assertEqual(pre[0x195:], post[0x195:])
        self.assertEqual(result["initial_registers"]["RDI"], "0x101de4000")
        self.assertEqual(result["initial_registers"]["RAX"], "0xdeadbeef")
        self.assertEqual(result["initial_registers"]["RBP"], "0xfeedface")
        self.assertEqual(result["registers"]["RIP"], "0x0")

        limited = research.emulate(dict(request, max_steps=1), timeout=300)
        self.assertEqual(limited["status"], "incomplete")
        self.assertEqual(limited["result"]["executed_instructions"], 1)
        self.assertEqual(bytes.fromhex(limited["result"]["regions"][0]["post"]),
                         bytes.fromhex(limited["result"]["regions"][0]["pre"]))

    def test_function_invocation_emulated_original(self):
        install = os.environ.get("GHIDRA_INSTALL")
        if not install or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        project = evidence.root() / "original/ghidra_project.json"
        if not project.is_file():
            self.skipTest("the pinned Ghidra project is absent")
        handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
        request = {
            "entry_rva": "0x15ec36a", "end_rva": "0x15ec3b5",
            "scope": "function_invocation", "return_rva": "0x15ec3b5",
            "max_steps": 64,
            "regions": [
                {"address": hex(handle), "bytes": context.to_bytes(8, "little").hex(),
                 "access": "read"},
                {"address": hex(context), "size": 0x200, "fill": 0,
                 "access": "read_write"},
                {"address": hex(buffer),
                 "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
                 "access": "read"}],
            "registers": {"RDI": hex(handle), "RSI": hex(buffer),
                          "RCX": "0x0", "R9": "0xffffffff", "RDX": "0x2",
                          "RAX": "0x6000007c7140", "RBP": "0x306fe0180"}}
        document = research.emulate(request, timeout=300)
        self.assertEqual(document["status"], "completed", document)
        result = document["result"]
        self.assertEqual(result["scope"], "function_invocation")
        self.assertEqual(result["completion"], "function_invocation")
        self.assertTrue(result["normal_return"])
        self.assertEqual(result["return_pc"], hex(BASE + 0x15EC3B5))
        self.assertEqual(int(result["exit_rsp"], 16),
                         int(result["entry_rsp"], 16) + 8)
        self.assertEqual(result["supported"]["equivalence"],
                         "conditional on the declared experiment state")

    def test_set_constant_buffer_emulated_original(self):
        install = os.environ.get("GHIDRA_INSTALL")
        if not install or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        project = evidence.root() / "original/ghidra_project.json"
        if not project.is_file():
            self.skipTest("the pinned Ghidra project is absent")
        handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
        request = {
            "entry_rva": "0x15ec36a", "end_rva": "0x15ec3b5",
            "max_steps": 64,
            "regions": [
                {"address": hex(handle), "bytes": context.to_bytes(8, "little").hex(),
                 "access": "read"},
                {"address": hex(context), "size": 0x200, "fill": 0,
                 "access": "read_write"},
                {"address": hex(buffer),
                 "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
                 "access": "read"}],
            "registers": {"RDI": hex(handle), "RSI": hex(buffer),
                          "RCX": "0x0", "R9": "0xffffffff", "RDX": "0x2",
                          "RAX": "0x6000007c7140", "RBP": "0x306fe0180"}}
        document = research.emulate(request, timeout=300)
        self.assertEqual(document["status"], "completed", document)
        result = document["result"]
        self.assertEqual(result["executed_instructions"], 15)
        self.assertEqual(result["access"]["undeclared"], 0)
        handle_region, context_region, buffer_region = result["regions"]
        self.assertEqual(handle_region["post"], handle_region["pre"])
        self.assertEqual(buffer_region["post"], buffer_region["pre"])
        pre = bytes.fromhex(context_region["pre"])
        post = bytes.fromhex(context_region["post"])
        self.assertEqual(post[0xC8:0xCC], (4).to_bytes(4, "little"))
        self.assertEqual(post[0xD0:0xD8], buffer.to_bytes(8, "little"))
        self.assertEqual(post[0x128], 1)
        for start, end in ((0, 0xC8), (0xCC, 0xD0), (0xD8, 0x128),
                           (0x129, 0x200)):
            self.assertEqual(pre[start:end], post[start:end])
        self.assertEqual(result["registers"]["RAX"], hex(context))
        self.assertEqual(result["registers"]["RBP"], "0x306fe0180")
        self.assertEqual(result["registers"]["R9"][-1], "4")
        # Undeclared memory effects are classified, not silently accepted.
        for name, regions, kind in (
                ("write outside", [
                    {"address": hex(handle), "bytes": context.to_bytes(8, "little").hex(),
                     "access": "read"},
                    {"address": hex(context), "size": 0x100, "fill": 0,
                     "access": "read_write"},
                    {"address": hex(buffer),
                     "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
                     "access": "read"}], "write"),
                ("read outside", [
                    {"address": hex(handle),
                     "bytes": context.to_bytes(8, "little").hex()[:8],
                     "access": "read"},
                    {"address": hex(context), "size": 0x200, "fill": 0,
                     "access": "read_write"},
                    {"address": hex(buffer),
                     "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
                     "access": "read"}], "read")):
            with self.subTest(name=name):
                document = research.emulate(dict(request, regions=regions),
                                            timeout=300)
                self.assertEqual(document["status"], "unsupported", document)
                self.assertGreaterEqual(
                    document["result"]["access"]["undeclared"], 1)
                self.assertTrue(any(item["kind"] == kind
                                    for item in document["result"]["undeclared"]))

