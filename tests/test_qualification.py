"""Independent qualification must accept the faithful candidate and reject bad inputs.

These tests exercise the maintained qualifier itself: immutable candidate
identity, evidence identity, worker confinement, environment applicability and
the mandatory aggregate verdict.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests import support
from validation import qualify
from validation import worker


def commit() -> str:
    return subprocess.check_output(
        ["git", "-C", str(support.REPO_ROOT), "rev-parse", "HEAD"],
        text=True).strip()


class QualificationTest(unittest.TestCase):
    def setUp(self):
        self.saved_root = os.environ.get("EU4_EVIDENCE_ROOT")
        self.addCleanup(self.restore_root)

    def restore_root(self):
        if self.saved_root is None:
            os.environ.pop("EU4_EVIDENCE_ROOT", None)
        else:
            os.environ["EU4_EVIDENCE_ROOT"] = self.saved_root

    def qualify(self, *, case=None, candidate=None, revision=None):
        output = Path(tempfile.mkdtemp(prefix="qualification-test-"))
        report = qualify.qualify(candidate or support.REPO_ROOT, revision or commit(),
                                 output, case)
        self.assertTrue((output / "qualification.json").is_file())
        return report

    def test_mandatory_cases_pass(self):
        if not qualify.evidence_root().is_dir():
            self.skipTest(f"evidence root is absent: {qualify.evidence_root()}")
        report = self.qualify()
        statuses = {entry["id"]: entry["status"] for entry in report["cases"]}
        self.assertEqual(report["verdict"], "pass", json.dumps(report, indent=2)[:4000])
        self.assertEqual(statuses, {name: "exact" for name in qualify.MANDATORY})
        cases = {entry["id"]: entry for entry in report["cases"]}
        self.assertEqual(cases["synthetic-gl"]["statistics"]["post"]["pixels"], 16)
        self.assertEqual(
            cases["offscreen"]["statistics"]["post"]["mismatched_pixels"], 0)
        self.assertEqual(
            cases["offscreen"]["statistics"]["omitted_post_vs_reference"]
            ["mismatched_pixels"], 482112)
        self.assertEqual(
            cases["sprite"]["statistics"]["post"]["mismatched_pixels"], 0)
        self.assertEqual(cases["sprite"]["statistics"]["contribution"], 157254)
        self.assertEqual(cases["constant-buffer"]["statistics"]["passed"], 414)

    def test_mismatched_commit_is_invalid_provenance(self):
        report = self.qualify(case="synthetic-gl", revision="0" * 40)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")

    def test_dirty_candidate_is_invalid_provenance(self):
        if not qualify.evidence_root().is_dir():
            self.skipTest("evidence root is absent")
        directory = Path(tempfile.mkdtemp(prefix="dirty-candidate-")) / "worktree"
        added = subprocess.run(
            ["git", "-C", str(support.REPO_ROOT), "worktree", "add", "--detach",
             str(directory), commit()], capture_output=True, text=True)
        if added.returncode:
            self.skipTest(f"cannot create a candidate worktree: {added.stderr.strip()}")
        self.addCleanup(subprocess.run,
                        ["git", "-C", str(support.REPO_ROOT), "worktree", "remove",
                         "--force", str(directory)], capture_output=True)
        (directory / "uncommitted.txt").write_text("dirty\n")
        report = self.qualify(case="synthetic-gl", candidate=directory)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")

    def test_missing_evidence_is_reported(self):
        os.environ["EU4_EVIDENCE_ROOT"] = tempfile.mkdtemp(prefix="empty-evidence-")
        report = self.qualify(case="synthetic-gl")
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "missing_evidence")

    def test_altered_reference_is_invalid_provenance(self):
        source = qualify.evidence_root() / "workloads/synthetic-gl"
        if not source.is_dir():
            self.skipTest("synthetic evidence is absent")
        root = Path(tempfile.mkdtemp(prefix="tampered-evidence-"))
        shutil.copytree(source, root / "workloads/synthetic-gl")
        (root / "import").mkdir()
        shutil.copyfile(qualify.evidence_root() / "import/synthetic-gl.json",
                        root / "import/synthetic-gl.json")
        reference = root / "workloads/synthetic-gl/reference/expected.bgra"
        body = bytearray(reference.read_bytes())
        body[0] ^= 0xFF
        reference.write_bytes(bytes(body))
        os.environ["EU4_EVIDENCE_ROOT"] = str(root)
        report = self.qualify(case="synthetic-gl")
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")

    def test_confined_worker_cannot_read_protected_evidence(self):
        binary = support.require_executable(self)
        protected = qualify.evidence_root() / "workloads/synthetic-gl/reference"
        if not protected.is_dir():
            self.skipTest("protected reference is absent")
        work = Path(tempfile.mkdtemp(prefix="worker-confinement-"))
        completed = worker.run(
            [str(binary), "--backend", "gl", "--input", str(protected),
             "--out", str(work)], writable=work, readable=())
        self.assertNotEqual(completed.returncode, 0)
        report = json.loads((work / "execution.json").read_text())
        self.assertEqual(report["execution"], "invalid_input")
        self.assertIn("unreadable", report["reason"])
        self.assertFalse((work / "result.bgra").exists())

    def test_inapplicable_environment_is_reported(self):
        if not qualify.evidence_root().is_dir():
            self.skipTest("evidence root is absent")
        case = qualify.CASES["synthetic-gl"]
        saved = dict(case["environment"])
        case["environment"] = {**saved, "version": "0.0 unqualified"}
        self.addCleanup(case.__setitem__, "environment", saved)
        report = self.qualify(case="synthetic-gl")
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "inapplicable_environment")


if __name__ == "__main__":
    unittest.main()
