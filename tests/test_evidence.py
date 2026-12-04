"""Evidence discovery reads the root's existing records and invents nothing.

The tests build a synthetic evidence root: no retained evidence is required and
protected trees are never read by the discovery path.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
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
        workload = result["workloads"][0]
        self.assertEqual((workload["name"], workload["tier"],
                          workload["operations"], workload["programs"]),
                         ("demo", "original-eu4", 1, 1))
        self.assertTrue(workload["reference"])
        self.assertTrue(workload["import_record"])
        self.assertEqual(result["functions"][0]["tier"], "emulated-original")
        self.assertEqual(result["functions"][0]["limitations"],
                         ["transcripts unavailable"])
        self.assertEqual(result["qualification"][0]["verdict"], "pass")
        self.assertEqual(result["qualification"][0]["cases"], 1)
        self.assertIn({"path": "research/diag/input", "kind": "input"},
                      result["research"])
        self.assertFalse(result["limits"]["payloads_read"])

        completed = subprocess.run(
            [sys.executable, "-m", "tools.evidence"],
            cwd=support.REPO_ROOT, capture_output=True, text=True,
            env={**os.environ, "EU4_EVIDENCE_ROOT": str(root)})
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["workloads"][0]["name"],
                         "demo")

    def test_absent_sections_are_empty_not_errors(self):
        root = support.scratch(self, prefix="empty-evidence-")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(
            (result["workloads"], result["functions"], result["rendering"],
             result["research"], result["qualification"]),
            ([], [], [], [], []))
        self.assertEqual(result["diagnostic_root"],
                         str((root / "research").resolve()))

    def test_invalid_workload_record_is_reported_per_entry(self):
        root = support.scratch(self, prefix="broken-evidence-")
        input_dir = root / "workloads/broken/input"
        input_dir.mkdir(parents=True)
        (input_dir / "workload.json").write_text("{")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(result["workloads"][0]["name"], "broken")
        self.assertIn("error", result["workloads"][0])


if __name__ == "__main__":
    unittest.main()
