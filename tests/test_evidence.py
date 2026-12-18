"""Evidence discovery reads the root's existing records and invents nothing.

The tests build a synthetic evidence root: no retained evidence is required and
protected trees are never read by the discovery path.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import unittest
from unittest import mock

from tests import support
from tools import evidence


def write(path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


class InventoryTests(unittest.TestCase):
    def test_inventory_reports_records_without_reading_payloads(self):
        root = support.scratch(self, prefix="evidence-")
        shutil.copytree(support.FIXTURES / "tiny-gl",
                        root / "workloads/demo/input")
        (root / "workloads/demo/reference").mkdir()
        write(root / "import/demo.json", {
            "evidence_tier": "original-eu4",
            "reference_members": [{"file": "post.bgra"}]})
        write(root / "original/functions/f/verification.json", {
            "evidence_tier": "emulated-original", "result": "verified",
            "files": 2, "bytes": 3, "scientific_scope": "scope",
            "known_limitations": ["transcripts unavailable"]})
        write(root / "qualification/q/qualification.json", {
            "verdict": "pass", "candidate_commit": "a" * 40,
            "validator_commit": "b" * 40, "independent": True, "focused": False,
            "cases": [{"case": "synthetic-gl"}], "mandatory": ["synthetic-gl"]})
        (root / "research/diag/input").mkdir(parents=True)
        write(root / "research/diag/translation-inventory.json", {})

        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(result["evidence_root"], str(root.resolve()))
        workload = result["workloads"]["entries"][0]
        self.assertEqual((workload["name"], workload["tier"],
                          workload["operations"], workload["programs"]),
                         ("demo", "original-eu4", 1, 1))
        self.assertTrue(workload["reference"])
        self.assertTrue(workload["import_record"])
        self.assertEqual(workload["tier_source"], "import-record")
        self.assertEqual(result["functions"]["entries"][0]["tier"],
                         "emulated-original")
        self.assertEqual(result["functions"]["entries"][0]["limitations"],
                         ["transcripts unavailable"])
        self.assertEqual(result["qualification"]["entries"][0]["verdict"], "pass")
        self.assertEqual(result["qualification"]["entries"][0]["cases"], 1)
        self.assertIn({"path": "research/diag", "kind": "directory"},
                      result["research"]["entries"])
        self.assertTrue(result["collections"]["workloads"])
        self.assertTrue(result["collections"]["original"])
        self.assertFalse(result["limits"]["payloads_read"])
        source = root / "workloads/demo/input"
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}), \
                contextlib.redirect_stdout(stream):
            code = evidence.main(["--input", str(source)])
        document = json.loads(stream.getvalue())
        self.assertEqual((code, document["diagnostic"], document["input"],
                          document["selected"], document["source"]["workspace"]),
                         (0, True, str(source), None, str(support.REPO_ROOT)))

    def test_inventory_summarizes_retained_function_observation(self):
        root = support.scratch(self, prefix="evidence-trace-")
        directory = root / "research/dsh-trace-demo"
        (directory / "native").mkdir(parents=True)
        write(directory / "acquisition.json", {"kind": "native-trace", "mode": "gl-live"})
        write(directory / "native/request.json", {
            "function": "_GfxSetViewPort", "rva": "0x15ea4f8",
            "replacement": {"symbol": "eu4_gl_live_set_viewport"}})
        write(directory / "native/lifecycle.json", {"observation_status": "observed"})
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            entry = evidence.inventory()["research"]["entries"][0]
        self.assertEqual(entry["function_observation"], {
            "acquisition": str(directory.resolve()), "mode": "gl-live",
            "function": "_GfxSetViewPort", "rva": "0x15ea4f8",
            "replacement": "eu4_gl_live_set_viewport", "status": "observed",
            "evidence_tier": "authentic-candidate"})

    def test_inventory_paginates_before_trace_metadata(self):
        root = support.scratch(self, prefix="evidence-paged-traces-")
        for name in ("a-trace", "b-trace"):
            directory = root / f"research/{name}"
            (directory / "native").mkdir(parents=True)
            write(directory / "acquisition.json", {"kind": "native-trace", "mode": "gl"})
            write(directory / "native/request.json", {
                "function": "_GfxCreateDepthStencilState", "rva": "0x15e9d61"})
            write(directory / "native/lifecycle.json", {"observation_status": "captured"})
            write(directory / "native/observation.json", {"status": "captured"})
        reads, real = [], evidence.admitted_output_file
        def spy(path, directory):
            reads.append(Path(path))
            return real(path, directory)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}), \
                mock.patch.object(evidence, "admitted_output_file", side_effect=spy):
            result = evidence.inventory(limit=1, offset=0)
        entries = result["research"]["entries"]
        self.assertEqual([entry["path"] for entry in entries], ["research/a-trace"])
        self.assertIn("function_observation", entries[0])
        self.assertTrue(reads)
        self.assertFalse(any(path.name == "observation.json" for path in reads))
        self.assertFalse(any(path.parent.parent.name == "b-trace" for path in reads))

    def test_inventory_shapes_and_pages(self):
        empty = support.scratch(self, prefix="empty-evidence-")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(empty)}):
            result = evidence.inventory()
        self.assertEqual(
            (result["workloads"]["entries"], result["functions"]["entries"],
             result["rendering"]["entries"], result["research"]["entries"],
             result["qualification"]["entries"]),
            ([], [], [], [], []))
        self.assertFalse(any(result["collections"].values()))
        self.assertEqual(result["diagnostic_root"],
                         str((empty / "research").resolve()))

        root = support.scratch(self, prefix="paged-evidence-")
        for name in ("one", "two"):
            shutil.copytree(support.FIXTURES / "tiny-gl",
                            root / f"workloads/{name}/input")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            first = evidence.inventory(limit=1, offset=0)
            second = evidence.inventory(limit=1, offset=1)
        self.assertEqual([entry["name"] for entry in first["workloads"]["entries"]],
                         ["one"])
        self.assertEqual(first["workloads"]["next"], 1)
        self.assertEqual([entry["name"] for entry in second["workloads"]["entries"]],
                         ["two"])
        self.assertIsNone(second["workloads"]["next"])
        self.assertFalse(first["collections"]["qualification"])
        with self.assertRaises(ValueError):
            evidence.inventory(limit=0)

    def test_invalid_workload_record_is_reported_per_entry(self):
        root = support.scratch(self, prefix="broken-evidence-")
        input_dir = root / "workloads/broken/input"
        input_dir.mkdir(parents=True)
        (input_dir / "workload.json").write_text("{")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(result["workloads"]["entries"][0]["name"], "broken")
        self.assertIn("error", result["workloads"]["entries"][0])
