import json
import math
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import time
import unittest
from unittest import mock
from tests import support
from tools import process, research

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


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.root = support.scratch(self)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "EU4_test.gpr").write_text("")
        (self.project / "EU4_test.rep").mkdir()
        self.metadata = self.root / "ghidra_project.json"
        self._metadata()

    def _metadata(self, **changes):
        document = {"project_dir": str(self.project), "project_name": "EU4_test",
                    "program_name": "eu4", "image_base": BASE} | changes
        self.metadata.write_text(json.dumps(document), encoding="utf-8")

    def _run(self, operation, target, raw=None, *, exit_code=0, **kwargs):
        self.commands, self.request = [], {}
        def fake(command, **_):
            command = [str(argument) for argument in command]
            self.commands.append(command)
            self.request = json.loads(Path(command[-2]).read_text())
            if raw is not None:
                Path(command[-1]).write_text(raw if isinstance(raw, str) else json.dumps(raw))
            return subprocess.CompletedProcess(command, exit_code, "", "")
        with mock.patch.object(research, "_headless",
                               return_value=Path("/fake/analyzeHeadless")), \
                mock.patch.object(research.process, "run", side_effect=fake):
            return research.query(operation, target, project_metadata=self.metadata, **kwargs)

    def test_command_construction_is_read_only(self):
        document = self._run("function", "_GfxSetConstantBuffer", _response(
            result={"entry_rva": ENTRY, "name": "_GfxSetConstantBuffer"}))
        self.assertEqual(document["status"], "present")
        command = self.commands[0]
        self.assertEqual(command[:3], ["/fake/analyzeHeadless",
                                       str(self.project.resolve()), "EU4_test"])
        self.assertEqual(command[3:7], ["-process", "eu4", "-noanalysis", "-readOnly"])
        self.assertEqual(command[7:9], ["-scriptPath", str(research.SCRIPT_DIR)])
        self.assertEqual(command[9:11], ["-postScript", "QueryProgram.java"])
        self.assertEqual(len(command), 13)

    def test_project_admission(self):
        cases = {"metadata": None, "base": {"image_base": 1},
                 "relative": {"project_dir": "project"},
                 "project name": {"project_name": "-process"},
                 "program name": {"program_name": "--deleteProject"}}
        for name, changes in cases.items():
            with self.subTest(case=name):
                self.metadata.unlink() if changes is None else self._metadata(**changes)
                self.assertEqual(self._run("function", ENTRY)["status"], "unavailable")
                self.assertEqual(self.commands, [])
        for missing in ("EU4_test.gpr", "EU4_test.rep"):
            with self.subTest(case=missing):
                self._metadata()
                path = self.project / missing
                shutil.rmtree(path) if path.is_dir() else path.unlink()
                self.assertEqual(self._run("function", ENTRY)["status"], "unavailable")
                self.assertEqual(self.commands, [])
        with self.subTest(case="dot"):
            hidden = self.root / ".hidden/project"
            hidden.mkdir(parents=True)
            (hidden / "EU4_test.gpr").write_text("")
            (hidden / "EU4_test.rep").mkdir()
            self._metadata(project_dir=str(hidden))
            self.assertEqual(self._run("function", ENTRY)["status"], "unavailable")
            self.assertEqual(self.commands, [])

    def test_identity_mismatch_discards_result(self):
        for name, fields in {"digest": {"executable_sha256": "ab" * 32},
                             "base": {"image_base": BASE + 1},
                             "program": {"program_name": "other"},
                             "version": {"ghidra_version": ""}}.items():
            with self.subTest(case=name):
                document = self._run("decompile", ENTRY, _response(
                    result={"entry_rva": ENTRY, "name": "f",
                            "decompile_status": "success", "pseudocode": "SECRET"},
                    total=6, returned=6, **fields))
                self.assertEqual(document["status"], "identity_mismatch")
                self.assertIsNone(document["result"])
                self.assertNotIn("SECRET", json.dumps(document))

    def test_request_admission(self):
        document = self._run("callers", "0X15EC36A", _response(
            result={"entry_rva": ENTRY, "name": "f", "functions": []},
            total=0, returned=0))
        self.assertEqual(document["query"], {"kind": "rva", "value": ENTRY})
        for value in ("0x-1", "0x10000000000000000", "15ec36a"):
            with self.subTest(value=value), self.assertRaises(research.ResearchError):
                self._run("address", value)
        with self.assertRaises(research.ResearchError):
            self._run("address", "_GfxDraw")
        for kwargs in ({"offset": -1}, {"offset": research.MAX_OFFSET + 1},
                       {"limit": 0}, {"limit": research.MAX_ROWS + 1},
                       {"timeout": 0}, {"timeout": math.inf}, {"timeout": math.nan}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                self._run("callers", ENTRY, **kwargs)
        with self.assertRaises(ValueError):
            self._run("decompile", ENTRY, limit=research.MAX_TEXT_CHARS + 1)

    def test_result_classification(self):
        absent = self._run("resolve", "_Missing", _response("absent", {"matches": []},
                                                            total=0, returned=0))
        self.assertEqual((absent["status"], absent["result"]["matches"]), ("absent", []))
        ambiguous = self._run("callers", "_Duplicate", _response(
            "ambiguous", {"matches": [{"entry_rva": "0x10", "name": "a"}]},
            total=2, returned=1), limit=1)
        self.assertEqual((ambiguous["status"], ambiguous["next_offset"]), ("ambiguous", 1))
        empty = self._run("callers", ENTRY, _response(
            result={"entry_rva": ENTRY, "name": "f", "functions": []},
            total=0, returned=0))
        self.assertEqual((empty["status"], empty["returned"]), ("present", 0))
        self.assertEqual(self._run("address", "0x1", _response("unmapped"))["status"],
                         "unmapped")
        for operation, target, raw in (
                ("function", ENTRY, _response(result={})),
                ("function", "_Dup", _response("ambiguous", {"matches": [{"entry_rva": "0x10", "name": "a"}]}, total=1, returned=1)),
                ("resolve", "_Missing", _response("absent", {"matches": [{"entry_rva": "0x10", "name": "a"}]}, total=1, returned=1))):
            with self.subTest(operation=operation):
                self.assertEqual(self._run(operation, target, raw)["status"], "unavailable")

    def test_pagination_contract(self):
        rows = [{"entry_rva": f"0x{i:x}", "name": f"f{i}"} for i in range(5)]
        cases = ((0, 2, 2, 5, 2), (2, 2, 2, 5, 4), (4, 1, 1, 5, None), (5, 0, 0, 5, None),
                 (0, 0, 0, 0, None), (0, 0, 0, 5, "bad"),
                 (4, 2, 2, 5, "bad"), (6, 0, 0, 5, "bad"))
        for offset, count, returned, total, expected in cases:
            with self.subTest(offset=offset, returned=returned, total=total):
                document = self._run("callers", ENTRY, _response(
                    result={"entry_rva": ENTRY, "name": "f",
                            "functions": rows[offset:offset + count]},
                    total=total, returned=returned), offset=offset)
                if expected == "bad":
                    self.assertEqual(document["status"], "unavailable")
                else:
                    self.assertEqual(document["next_offset"], expected)
        with self.subTest(case="length"):
            document = self._run("callers", ENTRY, _response(
                result={"entry_rva": ENTRY, "name": "f", "functions": rows[:1]},
                total=5, returned=2))
            self.assertEqual(document["status"], "unavailable")

    def test_execution_failure_is_not_scientific(self):
        cases = {"missing": (None, 0), "json": ("{", 0),
                 "exit": (_response(result={"entry_rva": ENTRY, "name": "f"}), 1),
                 "status": (_response(status=3), 0),
                 "oversize": ("x" * (research.MAX_RESPONSE_BYTES + 1), 0)}
        for name, (raw, code) in cases.items():
            with self.subTest(case=name):
                document = self._run("function", ENTRY, raw, exit_code=code)
                self.assertEqual(document["status"], "unavailable")
                self.assertIsNone(document["result"])
        with self.subTest(case="timeout"):
            with mock.patch.object(research, "_headless",
                                   return_value=Path("/fake/analyzeHeadless")), \
                    mock.patch.object(research.process, "run",
                                      side_effect=TimeoutError("late")):
                document = research.query("function", ENTRY,
                                          project_metadata=self.metadata)
            self.assertEqual(document["status"], "timeout")
            self.assertIsNone(document["result"])

    def test_retained_output_uses_admission(self):
        document = {"operation": "resolve", "query": {"kind": "name", "value": "f"},
                    "status": "present", "result": {"matches": []}}
        with mock.patch.object(research, "query", return_value=document), \
                mock.patch("sys.stdout"):
            self.assertEqual(research.main(
                ["resolve", "f", "--out", str(self.root / "retained")]), 0)
        stored = json.loads((self.root / "retained/query.json").read_text())
        self.assertEqual(stored["query"], {"kind": "name", "value": "f"})
        self.assertEqual(stored["result"], {"matches": []})
        evidence_root = self.root / "evidence"
        (evidence_root / "original").mkdir(parents=True)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence_root)}), \
                mock.patch.object(research, "query") as query, mock.patch("sys.stderr"):
            self.assertEqual(research.main(
                ["resolve", "f", "--out", str(evidence_root / "original/x")]), 2)
            query.assert_not_called()
        self.assertFalse((evidence_root / "original/x").exists())


class ProcessCleanupTests(unittest.TestCase):
    def test_no_child_survives_completion_or_timeout(self):
        for mode in ("completion", "timeout"):
            with self.subTest(mode=mode):
                marker = support.scratch(self) / "child.pid"
                command = ["/bin/sh", "-c",
                           f"sleep 30 >/dev/null 2>&1 & echo $! > {shlex.quote(str(marker))}"]
                if mode == "completion":
                    process.run(command, timeout=5)
                else:
                    with self.assertRaises(TimeoutError):
                        process.run([*command[:-1], command[-1] + "; wait"], timeout=0.5)
                child = int(marker.read_text())
                try:
                    deadline = time.monotonic() + 2
                    while time.monotonic() < deadline:
                        try:
                            os.kill(child, 0)
                        except ProcessLookupError:
                            break
                        time.sleep(0.02)
                    else:
                        self.fail(f"child {child} survived group termination")
                finally:
                    try:
                        os.kill(child, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


if __name__ == "__main__":
    unittest.main()
