"""Independent qualification: one end-to-end integration run, plus the verdict,
admission, provenance, confinement, trusted-interface and output controls.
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

TRUSTED_HEADERS = (
    "renderer/engine/gfx_set_constant_buffer.hpp",
    "renderer/gl/backend.h",
    "renderer/metal/backend.h",
)


def head() -> str:
    return subprocess.check_output(
        ["git", "-C", str(support.REPO_ROOT), "rev-parse", "HEAD"],
        text=True).strip()


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.saved_root = os.environ.get("EU4_EVIDENCE_ROOT")
        self.addCleanup(self.restore_root)

    def restore_root(self):
        if self.saved_root is None:
            os.environ.pop("EU4_EVIDENCE_ROOT", None)
        else:
            os.environ["EU4_EVIDENCE_ROOT"] = self.saved_root

    def output(self) -> Path:
        return support.scratch(self, prefix="qualification-out-")

    def candidate_worktree(self) -> Path:
        directory = support.scratch(self, prefix="candidate-") / "worktree"
        added = subprocess.run(
            ["git", "-C", str(support.REPO_ROOT), "worktree", "add", "--detach",
             str(directory), head()], capture_output=True, text=True)
        if added.returncode:
            self.skipTest(f"cannot create a candidate worktree: {added.stderr.strip()}")
        self.addCleanup(subprocess.run,
                        ["git", "-C", str(support.REPO_ROOT), "worktree", "remove",
                         "--force", str(directory)], capture_output=True)
        return directory

    def use_validator(self, path: Path) -> None:
        saved = qualify.REPO_ROOT
        qualify.REPO_ROOT = path
        self.addCleanup(setattr, qualify, "REPO_ROOT", saved)

    def require_evidence(self) -> None:
        if not qualify.evidence_root().is_dir():
            self.skipTest(f"evidence root is absent: {qualify.evidence_root()}")

    def test_mandatory_cases_pass_from_a_distinct_checkout(self):
        self.require_evidence()
        candidate = self.candidate_worktree()
        report = qualify.qualify(candidate, head(), self.output(), None,
                                 validator_commit=head())
        self.assertEqual(report["verdict"], "pass", json.dumps(report)[:3000])
        self.assertTrue(report["independent"])
        self.assertNotEqual(report["candidate_checkout"], report["validator_checkout"])
        cases = {entry["id"]: entry for entry in report["cases"]}
        self.assertEqual(set(cases), set(qualify.MANDATORY))
        self.assertEqual(cases["synthetic-gl"]["statistics"]["pixels"], 16)
        self.assertEqual(
            cases["offscreen"]["statistics"]["post_vs_reference"]["mismatched_pixels"], 0)
        self.assertEqual(
            cases["offscreen"]["statistics"]["omitted_post_vs_reference"]
            ["mismatched_pixels"], 482112)
        self.assertEqual(
            cases["sprite"]["statistics"]["post_vs_reference"]["mismatched_pixels"], 0)
        self.assertEqual(cases["sprite"]["statistics"]["contribution"], 157254)
        self.assertEqual(cases["constant-buffer"]["statistics"]["passed"], 414)
        for entry in report["cases"]:
            self.assertTrue(entry["recipe"])
            self.assertTrue(entry["observations"])

    def test_verdict_is_a_pure_function(self):
        def entries(statuses):
            return [{"id": name, "status": statuses.get(name, "exact")}
                    for name in qualify.MANDATORY]

        cases = {
            "aggregate exact": (entries({}), None, False, "pass"),
            "one case differs": (entries({"offscreen": "different"}), None,
                                 False, "fail"),
            "mandatory case absent": (entries({})[:-1], None, False, "fail"),
            "self test": (entries({}), None, True, "fail"),
            "focused exact": (entries({})[:1], "synthetic-gl", False, "focused-exact"),
            "focused differs": ([{"id": "synthetic-gl", "status": "different"}],
                                "synthetic-gl", False, "focused-fail"),
        }
        for name, (case_entries, selected, self_test, expected) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(qualify.verdict_for(case_entries, selected,
                                                     self_test), expected)

    def test_admission_refusals(self):
        candidate = self.candidate_worktree()
        with self.subTest(case="candidate commit mismatch"):
            with self.assertRaises(qualify.QualificationProblem) as refused:
                qualify.materialise(candidate, "0" * 40, support.scratch(self))
            self.assertIn("requested commit", str(refused.exception))
        dirty = self.candidate_worktree()
        (dirty / "untracked.txt").write_text("dirty\n")
        with self.subTest(case="dirty candidate"):
            with self.assertRaises(qualify.QualificationProblem) as refused:
                qualify.materialise(dirty, head(), support.scratch(self))
            self.assertIn("dirty", str(refused.exception))
        for name, kwargs, reason in (
                ("missing approved validator", {"validator_commit": None},
                 "requires an approved"),
                ("wrong approved validator revision",
                 {"validator_commit": "0" * 40}, "not the approved")):
            with self.subTest(case=name):
                report = qualify.qualify(self.candidate_worktree(), head(),
                                         self.output(), "synthetic-gl", **kwargs)
                self.assertEqual(report["verdict"], "fail")
                self.assertIn(reason, report["cases"][0]["problems"][0])
        validator = self.candidate_worktree()
        (validator / "dirty.txt").write_text("x\n")
        self.use_validator(validator)
        with self.subTest(case="dirty validator"):
            report = qualify.qualify(self.candidate_worktree(), head(),
                                     self.output(), "synthetic-gl",
                                     validator_commit=head())
            self.assertIn("validator worktree is dirty",
                          report["cases"][0]["problems"][0])
        same = self.candidate_worktree()
        self.use_validator(same)
        with self.subTest(case="same checkout"):
            report = qualify.qualify(same, head(), self.output(), "synthetic-gl",
                                     validator_commit=head())
            self.assertIn("same checkout", report["cases"][0]["problems"][0])

    def test_provenance_controls(self):
        os.environ["EU4_EVIDENCE_ROOT"] = str(
            support.scratch(self, prefix="empty-evidence-"))
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.import_binding("synthetic-gl", {"0" * 64})
        self.assertEqual(refused.exception.status, "missing_evidence")
        self.restore_root()
        case = dict(qualify.CASES["offscreen"], macos_build="impossible")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.require_applicable(case)
        self.assertEqual(refused.exception.status, "inapplicable_environment")
        source = qualify.evidence_root() / "workloads/synthetic-gl"
        if not source.is_dir():
            self.skipTest("synthetic evidence is absent")
        root = support.scratch(self, prefix="tampered-evidence-")
        shutil.copytree(source, root / "workloads/synthetic-gl")
        (root / "import").mkdir()
        shutil.copyfile(qualify.evidence_root() / "import/synthetic-gl.json",
                        root / "import/synthetic-gl.json")
        reference = root / "workloads/synthetic-gl/reference/expected.bgra"
        body = bytearray(reference.read_bytes())
        body[0] ^= 0xFF
        reference.write_bytes(bytes(body))
        os.environ["EU4_EVIDENCE_ROOT"] = str(root)
        report = qualify.qualify(self.candidate_worktree(), head(), self.output(),
                                 "synthetic-gl", self_test=True)
        self.assertEqual(report["verdict"], "focused-fail")
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")

    def test_confinement_denies_protected_inputs(self):
        protected = support.scratch(self, prefix="protected-") / "secret.txt"
        protected.write_text("protected\n")
        with self.subTest(case="runtime"):
            self.assertEqual(
                subprocess.run(["/bin/cat", str(protected)],
                               capture_output=True).returncode, 0)
            denied = worker.run(["/bin/cat", str(protected)],
                                writable=support.scratch(self), readable=())
            self.assertNotEqual(denied.returncode, 0)
            self.assertIn("not permitted", denied.stderr.lower())
            self.assertEqual(denied.stdout, "")
        with self.subTest(case="compiler"):
            workspace = support.scratch(self, prefix="compiler-confinement-")
            (workspace / "protected").mkdir()
            (workspace / "protected/probe.h").write_text("#define PROBE_VALUE 42\n")
            (workspace / "src").mkdir()
            source = workspace / "src/probe.c"
            source.write_text('#include "../protected/probe.h"\n'
                              "int probe(void) { return PROBE_VALUE; }\n")
            build = workspace / "build"
            build.mkdir()
            tools = qualify.toolchain()
            command = [tools["clang"], "-isysroot", tools["sdk"], "-c",
                       str(source), "-o", str(build / "probe.o")]
            outside = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(outside.returncode, 0, outside.stderr[-800:])
            confined = worker.compile(
                command,
                readable=(workspace / "src", Path(tools["sdk"]),
                          Path(tools["resource"]),
                          Path(tools["clang"]).resolve().parent.parent),
                writable=build, linker=Path(tools["linker"]))
            self.assertNotEqual(confined.returncode, 0)
            self.assertIn("not permitted", confined.stderr.lower())

    def test_trusted_interfaces_cannot_be_redefined(self):
        candidate = self.candidate_worktree()
        original = head()
        for header in TRUSTED_HEADERS:
            with self.subTest(interface=header):
                path = candidate / header
                path.write_text(path.read_text() + "\n/* candidate redefinition */\n")
                subprocess.run(["git", "-C", str(candidate), "add", "-A"], check=True)
                subprocess.run(
                    ["git", "-C", str(candidate), "-c", "user.email=test@example.invalid",
                     "-c", "user.name=test", "commit", "-qm", f"redefine {header}"],
                    check=True)
                commit = subprocess.check_output(
                    ["git", "-C", str(candidate), "rev-parse", "HEAD"],
                    text=True).strip()
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.materialise(candidate, commit, support.scratch(self))
                self.assertIn("trusted interface", str(refused.exception))
                subprocess.run(["git", "-C", str(candidate), "reset", "--hard",
                                original], check=True, capture_output=True)

    def test_output_refusals(self):
        output = self.output()
        sentinel = output / "sentinel.txt"
        sentinel.write_text("keep\n")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.qualify(support.REPO_ROOT, head(), output, None, self_test=True)
        self.assertIn("fresh", str(refused.exception))
        self.assertEqual(sentinel.read_text(), "keep\n")
        self.assertEqual(sorted(path.name for path in output.iterdir()),
                         ["sentinel.txt"])
        root = support.scratch(self, prefix="evidence-root-")
        for name in qualify.PROTECTED_ROOTS:
            (root / name).mkdir()
        os.environ["EU4_EVIDENCE_ROOT"] = str(root)
        for name, destination in {
                "workloads directory": root / "workloads",
                "future workloads descendant": root / "workloads" / "future" / "out",
                "import descendant": root / "import" / "out",
                "original descendant": root / "original" / "out"}.items():
            with self.subTest(case=name):
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.refuse_protected_output(destination)
                self.assertIn("protected evidence", str(refused.exception))
        qualify.refuse_protected_output(root / "qualification" / "out")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.qualify(support.REPO_ROOT, head(), root / "workloads" / "out",
                            "synthetic-gl", self_test=True)
        self.assertIn("protected evidence", str(refused.exception))


if __name__ == "__main__":
    unittest.main()
