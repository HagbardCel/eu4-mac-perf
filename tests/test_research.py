import json
import os
from pathlib import Path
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
           "status": status, "result": result}
    if total is not None:
        raw["total"] = total
    if returned is not None:
        raw["returned"] = returned
    raw.update(fields)
    return raw


class GhidraQueryTests(unittest.TestCase):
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
                    "program_name": "eu4", "image_base": BASE}
        document.update(changes)
        self.metadata.write_text(json.dumps(document), encoding="utf-8")

    def _run(self, operation, target, raw, **kwargs):
        self.commands, self.request = [], {}

        def fake(command, **_):
            command = [str(argument) for argument in command]
            self.commands.append(command)
            self.request = json.loads(Path(command[-2]).read_text())
            if raw is not None:
                Path(command[-1]).write_text(json.dumps(raw))
            return subprocess.CompletedProcess(command, 0, "", "")

        with mock.patch.object(research, "_headless",
                               return_value=Path("/fake/analyzeHeadless")), \
                mock.patch.object(research.process, "run", side_effect=fake):
            return research.query(operation, target,
                                  project_metadata=self.metadata, **kwargs)

    def test_command_construction_is_read_only(self):
        document = self._run("function", "_GfxSetConstantBuffer", _response(
            result={"entry_rva": ENTRY, "name": "_GfxSetConstantBuffer", "body": [],
                    "thunk": False, "no_body": False,
                    "hypothesis": {"source": "ghidra"}}))
        self.assertEqual(document["status"], "present")
        command = self.commands[0]
        self.assertEqual(command[1], str(self.project.resolve()))
        self.assertEqual(command[2], "EU4_test")
        for token in ("-process", "-noanalysis", "-readOnly", "-scriptPath",
                      "-postScript", "QueryProgram.java"):
            self.assertIn(token, command)
        self.assertEqual(command[command.index("-process") + 1], "eu4")
        self.assertFalse({"-import", "-deleteProject", "-analysis"} & set(command))
        self.assertEqual(self.request["query"],
                         {"kind": "name", "value": "_GfxSetConstantBuffer"})

    def test_project_admission(self):
        cases = {"missing metadata": None, "image base mismatch": {"image_base": 1},
                 "relative project": {"project_dir": "project"},
                 "option project": {"project_name": "-process"},
                 "option program": {"program_name": "--deleteProject"}}
        for name, changes in cases.items():
            with self.subTest(case=name):
                if changes is None:
                    self.metadata.unlink()
                else:
                    self._metadata(**changes)
                self.assertEqual(self._run("function", ENTRY, None)["status"],
                                 "unavailable")
                self.assertEqual(self.commands, [])
        with self.subTest(case="missing gpr"):
            self._metadata()
            (self.project / "EU4_test.gpr").unlink()
            self.assertEqual(self._run("function", ENTRY, None)["status"],
                             "unavailable")
        with self.subTest(case="dot component"):
            hidden = self.root / ".hidden/project"
            hidden.mkdir(parents=True)
            (hidden / "EU4_test.gpr").write_text("")
            (hidden / "EU4_test.rep").mkdir()
            self._metadata(project_dir=str(hidden))
            self.assertEqual(self._run("function", ENTRY, None)["status"],
                             "unavailable")

    def test_identity_mismatch_discards_result(self):
        for name, fields in {"digest": {"executable_sha256": "ab" * 32},
                             "image base": {"image_base": BASE + 1},
                             "program": {"program_name": "other"}}.items():
            with self.subTest(case=name):
                document = self._run("decompile", ENTRY, _response(
                    result={"pseudocode": "SECRET_PSEUDO"}, total=13, returned=13,
                    **fields))
                self.assertEqual(document["status"], "identity_mismatch")
                self.assertIsNone(document["result"])
                self.assertNotIn("SECRET_PSEUDO", json.dumps(document))

    def test_rva_semantics_and_invalid_input(self):
        page = {"rva": ENTRY, "bytes": "55", "mnemonic": "PUSH",
                "text": "PUSH RBP", "references": []}
        document = self._run("disassemble", "0X15EC36A", _response(
            result={"entry_rva": ENTRY, "name": "f", "instructions": [page]},
            total=1, returned=1))
        self.assertEqual(self.request["query"], {"kind": "rva", "value": ENTRY})
        self.assertEqual(document["result"]["instructions"][0]["rva"], ENTRY)
        for value in ("0x-1", "0x10000000000000000", "15ec36a"):
            with self.subTest(value=value):
                with self.assertRaises(research.ResearchError):
                    self._run("address", value, None)
        with self.assertRaises(research.ResearchError):
            self._run("address", "_GfxDraw", None)
        with self.assertRaises(ValueError):
            self._run("function", ENTRY, None, offset=-1)
        with self.assertRaises(ValueError):
            self._run("function", ENTRY, None, limit=0)

    def test_result_classification(self):
        absent = self._run("resolve", "_NoSuchSymbol",
                           _response("absent", {"matches": []}, total=0, returned=0))
        self.assertEqual((absent["status"], absent["result"]["matches"]), ("absent", []))
        ambiguous = self._run("function", "_Duplicate", _response(
            "ambiguous", {"matches": [{"entry_rva": "0x10"}]},
            total=2, returned=1), limit=1)
        self.assertEqual((ambiguous["status"], ambiguous["next_offset"]),
                         ("ambiguous", 1))
        unmapped = self._run("address", "0x1", _response("unmapped"))
        self.assertEqual((unmapped["status"], unmapped["result"]), ("unmapped", None))
        empty = self._run("callers", ENTRY, _response(
            result={"entry_rva": ENTRY, "name": "f", "functions": []},
            total=0, returned=0))
        self.assertEqual((empty["status"], empty["returned"]), ("present", 0))
        self.assertIsNone(empty["next_offset"])

    def test_pagination_pages_are_contiguous(self):
        rows = [{"rva": f"0x{i:x}"} for i in range(5)]

        def fake(command, **_):
            command = [str(argument) for argument in command]
            request = json.loads(Path(command[-2]).read_text())
            page = rows[request["offset"]:request["offset"] + request["limit"]]
            Path(command[-1]).write_text(json.dumps(_response(
                result={"entry_rva": ENTRY, "name": "f", "instructions": page},
                total=len(rows), returned=len(page))))
            return subprocess.CompletedProcess(command, 0, "", "")

        seen, offsets = [], []
        with mock.patch.object(research, "_headless",
                               return_value=Path("/fake/analyzeHeadless")), \
                mock.patch.object(research.process, "run", side_effect=fake):
            offset = 0
            while offset is not None:
                document = research.query("disassemble", ENTRY,
                                          project_metadata=self.metadata,
                                          offset=offset, limit=2)
                offsets.append(document["next_offset"])
                seen.extend(row["rva"] for row in document["result"]["instructions"])
                offset = document["next_offset"]
        self.assertEqual(seen, [row["rva"] for row in rows])
        self.assertEqual(offsets, [2, 4, None])

    def test_execution_failure_is_not_scientific(self):
        with self.subTest(case="no response"):
            document = self._run("function", ENTRY, None)
            self.assertEqual(document["status"], "unavailable")
            self.assertIn("no response", document["detail"])
        with self.subTest(case="malformed"):
            def malformed(command, **_):
                Path(str(command[-1])).write_text("{")
                return subprocess.CompletedProcess(command, 0, "", "")

            with mock.patch.object(research, "_headless",
                                   return_value=Path("/fake/analyzeHeadless")), \
                    mock.patch.object(research.process, "run", side_effect=malformed):
                document = research.query("function", ENTRY,
                                          project_metadata=self.metadata)
            self.assertEqual(document["status"], "unavailable")
            self.assertIn("malformed", document["detail"].lower())
        with self.subTest(case="timeout"):
            with mock.patch.object(research, "_headless",
                                   return_value=Path("/fake/analyzeHeadless")), \
                    mock.patch.object(research.process, "run",
                                      side_effect=TimeoutError("late")):
                document = research.query("function", ENTRY,
                                          project_metadata=self.metadata)
            self.assertEqual(document["status"], "timeout")

    def test_retained_output_uses_admission(self):
        with mock.patch.object(research, "query", return_value={"status": "present"}), \
                mock.patch("sys.stdout"):
            self.assertEqual(research.main(
                ["function", ENTRY, "--out", str(self.root / "retained")]), 0)
        self.assertTrue((self.root / "retained" / "query.json").is_file())


class ProcessCleanupTests(unittest.TestCase):
    def test_no_child_survives_completion_or_timeout(self):
        for mode in ("completion", "timeout"):
            with self.subTest(mode=mode):
                marker = support.scratch(self) / "child.pid"
                command = ["/bin/sh", "-c",
                           f"sleep 30 >/dev/null 2>&1 & echo $! > {marker}"]
                if mode == "completion":
                    process.run(command, timeout=5)
                else:
                    with self.assertRaises(TimeoutError):
                        process.run([*command[:-1], command[-1] + "; wait"], timeout=0.5)
                child = int(marker.read_text())
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    try:
                        os.kill(child, 0)
                    except ProcessLookupError:
                        break
                    time.sleep(0.02)
                else:
                    self.fail(f"child {child} survived group termination")


if __name__ == "__main__":
    unittest.main()
