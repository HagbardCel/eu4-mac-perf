import json
import math
import os
from pathlib import Path
import shlex
import signal
import subprocess
import time
import unittest
from unittest import mock
from tests import support
from tools import evidence, process, research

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

    def _metadata(self, **changes):
        document = {"project_dir": str(self.project), "project_name": "EU4_test",
                    "program_name": "eu4", "image_base": BASE} | changes
        self.metadata.write_text(json.dumps(document), encoding="utf-8")

    def _run(self, operation, target, raw=None, *, exit_code=0, raise_timeout=False, **kwargs):
        self.commands, self.request = [], {}
        def fake(command, **_):
            command = [str(argument) for argument in command]
            self.commands.append(command)
            self.request = json.loads(Path(command[-2]).read_text())
            if raise_timeout:
                raise TimeoutError("late")
            if raw is not None:
                Path(command[-1]).write_text(raw if isinstance(raw, str) else json.dumps(raw))
            return subprocess.CompletedProcess(command, exit_code, "", "")
        with mock.patch.object(research, "_headless",
                               return_value=Path("/fake/analyzeHeadless")), \
                mock.patch.object(research.process, "run", side_effect=fake):
            return research.query(operation, target, project_metadata=self.metadata, **kwargs)

    def test_command_construction_is_read_only(self):
        document = self._run("function", "_GfxSetConstantBuffer",
                             _response(result=_function("_GfxSetConstantBuffer")))
        self.assertEqual(document["status"], "present")
        command = self.commands[0]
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
            self.assertEqual(self.commands, [])
        with self.subTest(case="metadata"):
            self.metadata.unlink(); reject()
        with self.subTest(case="image base"):
            self._metadata(image_base=1); reject()
        with self.subTest(case="relative"):
            self._metadata(project_dir=os.path.relpath(self.project, Path.cwd())); reject()
        with self.subTest(case="project name"):
            (self.project / "-process.gpr").write_text("")
            (self.project / "-process.rep").mkdir()
            self._metadata(project_name="-process"); reject()
        with self.subTest(case="program name"):
            self._metadata(program_name="--deleteProject"); reject()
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
        }
        for name, (operation, target, raw) in rejected.items():
            with self.subTest(case=name):
                self.assertEqual(self._run(operation, target, raw, limit=1)["status"],
                                 "unavailable")
        with self.subTest(case="wrong function RVA"):
            document = self._run("callers", ENTRY, _response(
                result={**_function(rva="0x1234"), "functions": []}, total=0, returned=0))
            self.assertEqual(document["status"], "unavailable")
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
        with self.subTest(case="allowed"):
            with mock.patch.object(research, "query", return_value=document), \
                    mock.patch("sys.stdout"):
                self.assertEqual(research.main(
                    ["resolve", "f", "--out", str(self.root / "retained")]), 0)
            self.assertEqual(json.loads((self.root / "retained/query.json").read_text()),
                             document)
        evidence_root = self.root / "evidence"
        (evidence_root / "original").mkdir(parents=True)
        with self.subTest(case="protected"):
            with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence_root)}), \
                    mock.patch.object(research, "query") as query, mock.patch("sys.stderr"):
                self.assertEqual(research.main(
                    ["resolve", "f", "--out", str(evidence_root / "original/x")]), 2)
                query.assert_not_called()
            self.assertFalse((evidence_root / "original/x").exists())
        with self.subTest(case="concurrent"):
            destination = self.root / "race"
            def create(*args, **kwargs):
                destination.mkdir()
                (destination / "query.json").write_text("existing")
                return document
            with mock.patch.object(research, "query", side_effect=create), \
                    mock.patch("sys.stdout"), mock.patch("sys.stderr"):
                self.assertEqual(research.main(["resolve", "f", "--out", str(destination)]), 2)
            self.assertEqual((destination / "query.json").read_text(), "existing")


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
                except AssertionError:
                    try:
                        os.kill(child, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    raise


if __name__ == "__main__":
    unittest.main()
