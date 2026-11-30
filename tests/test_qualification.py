"""Independent qualification: trust boundaries, negative controls and verdicts.

These tests exercise the maintained qualifier: immutable and distinct
checkouts, evidence identity, worker confinement for both compilation and
execution, environment applicability, and the difference between a focused
diagnostic and an aggregate pass.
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


def head() -> str:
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

    def require_evidence(self):
        if not qualify.evidence_root().is_dir():
            self.skipTest(f"evidence root is absent: {qualify.evidence_root()}")

    def test_mandatory_cases_pass_from_a_distinct_checkout(self):
        self.require_evidence()
        candidate = self.candidate_worktree()
        report = qualify.qualify(candidate, head(), self.output(), None,
                                 validator_commit=head())
        self.assertEqual(report["verdict"], "pass",
                         json.dumps(report, indent=2)[:4000])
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
            self.assertTrue(entry["executable_sha256"])
            self.assertTrue(entry["observations"])

    def test_self_test_never_reports_an_aggregate_pass(self):
        self.require_evidence()
        report = qualify.qualify(support.REPO_ROOT, head(), self.output(), None,
                                 self_test=True)
        self.assertFalse(report["independent"])
        self.assertEqual(report["verdict"], "fail")

    def test_focused_result_is_not_an_aggregate_pass(self):
        self.require_evidence()
        candidate = self.candidate_worktree()
        report = qualify.qualify(candidate, head(), self.output(), "synthetic-gl",
                                 validator_commit=head())
        self.assertEqual(report["verdict"], "focused-exact")
        self.assertTrue(report["focused"])
        self.assertEqual(len(report["cases"]), 1)

    def test_dirty_validator_is_rejected(self):
        validator = self.candidate_worktree()
        (validator / "uncommitted.txt").write_text("dirty\n")
        output = self.output()
        completed = subprocess.run(
            ["python3.14", "-m", "validation.qualify", "--candidate",
             str(support.REPO_ROOT), "--commit", head(), "--out", str(output),
             "--validator-commit", head(), "--case", "synthetic-gl"],
            cwd=validator, capture_output=True, text=True,
            env={**os.environ, "PYTHONPATH": str(validator)})
        self.assertNotEqual(completed.returncode, 0)
        report = json.loads((output / "qualification.json").read_text())
        statuses = {entry["status"] for entry in report["cases"]}
        self.assertIn("invalid_provenance", statuses)
        self.assertIn("dirty", json.dumps(report))

    def test_refusals_are_reported_with_their_cause(self):
        def mismatched_commit():
            return qualify.qualify(self.candidate_worktree(), "0" * 40,
                                   self.output(), "synthetic-gl", self_test=True)

        def no_approved_validator():
            return qualify.qualify(support.REPO_ROOT, head(), self.output(),
                                   "synthetic-gl")

        def same_checkout():
            return qualify.qualify(support.REPO_ROOT, head(), self.output(),
                                   "synthetic-gl", validator_commit=head())

        cases = {
            "mismatched commit": (mismatched_commit, "invalid_provenance"),
            "no approved validator": (no_approved_validator, "invalid_provenance"),
            "same checkout": (same_checkout, "invalid_provenance"),
        }
        for name, (run, expected) in cases.items():
            with self.subTest(case=name):
                report = run()
                self.assertEqual(report["verdict"], "fail")
                self.assertIn(expected,
                              {entry["status"] for entry in report["cases"]})

    def test_missing_evidence_is_reported(self):
        candidate = self.candidate_worktree()
        os.environ["EU4_EVIDENCE_ROOT"] = str(
            support.scratch(self, prefix="empty-evidence-"))
        report = qualify.qualify(candidate, head(), self.output(),
                                 "synthetic-gl", self_test=True)
        self.assertEqual(report["verdict"], "focused-fail")
        self.assertEqual(report["cases"][0]["status"], "missing_evidence")

    def test_altered_reference_is_invalid_provenance(self):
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

    def test_wrong_macos_build_is_inapplicable(self):
        self.require_evidence()
        saved = qualify.CASES["offscreen"]["macos_build"]
        qualify.CASES["offscreen"]["macos_build"] = "0"
        self.addCleanup(qualify.CASES["offscreen"].__setitem__, "macos_build", saved)
        report = qualify.qualify(self.candidate_worktree(), head(), self.output(),
                                 "offscreen", self_test=True)
        self.assertEqual(report["verdict"], "focused-fail")
        self.assertEqual(report["cases"][0]["status"], "inapplicable_environment")

    def test_confinement_denies_protected_inputs(self):
        protected = qualify.evidence_root() / "workloads/synthetic-gl/reference/expected.bgra"
        if not protected.is_file():
            self.skipTest("protected reference is absent")
        work = support.scratch(self, prefix="worker-confinement-")
        with self.subTest(case="runtime"):
            self.assertEqual(
                subprocess.run(["/bin/cat", str(protected)],
                               capture_output=True).returncode, 0)
            denied = worker.run(["/bin/cat", str(protected)], writable=work,
                                readable=())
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
            command = [tools["clang"], "-isysroot", tools["sdk"], "-c", str(source),
                       "-o", str(build / "probe.o")]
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

    def test_candidate_redefining_a_trusted_interface_is_refused(self):
        repository = support.scratch(self, prefix="abi-candidate-")
        for relative in qualify.ALLOWLIST:
            target = repository / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(support.REPO_ROOT / relative, target)
        identity = ["-c", "user.email=test@example.invalid", "-c", "user.name=test"]
        subprocess.run(["git", "-C", str(repository), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(repository), *identity, "commit", "-qm", "base"],
                       check=True)
        for relative in qualify.TRUSTED_ABI:
            with self.subTest(interface=relative):
                target = repository / relative
                original = target.read_text()
                target.write_text(original + "\n/* candidate redefinition */\n")
                subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
                subprocess.run(["git", "-C", str(repository), *identity, "commit", "-qm",
                                f"redefine {relative}"], check=True)
                commit = subprocess.check_output(
                    ["git", "-C", str(repository), "rev-parse", "HEAD"],
                    text=True).strip()
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.materialise(repository, commit,
                                        support.scratch(self, prefix="abi-stage-"))
                self.assertIn("trusted interface", str(refused.exception))
                target.write_text(original)
                subprocess.run(["git", "-C", str(repository), "add", "-A"], check=True)
                subprocess.run(["git", "-C", str(repository), *identity, "commit", "-qm",
                                "restore"], check=True)

    def test_compiler_cannot_read_protected_evidence(self):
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
        command = [tools["clang"], "-isysroot", tools["sdk"], "-c", str(source),
                   "-o", str(build / "probe.o")]
        # Positive control: the source itself is valid and its include compiles.
        outside = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(outside.returncode, 0, outside.stderr[-800:])
        # Inside the fence the include is not among the declared inputs.
        confined = worker.compile(
            command,
            readable=(workspace / "src", Path(tools["sdk"]), Path(tools["resource"]),
                      Path(tools["clang"]).resolve().parent.parent),
            writable=build, linker=Path(tools["linker"]))
        self.assertNotEqual(confined.returncode, 0)
        self.assertIn("not permitted", confined.stderr.lower())

    def test_dirty_candidate_is_invalid_provenance(self):
        candidate = self.candidate_worktree()
        (candidate / "untracked.txt").write_text("dirty\n")
        report = qualify.qualify(candidate, head(), self.output(), "synthetic-gl",
                                 self_test=True)
        self.assertEqual(report["verdict"], "fail")
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")
        self.assertIn("dirty", report["cases"][0]["problems"][0])

    def test_existing_output_is_refused_and_untouched(self):
        output = self.output()
        sentinel = output / "sentinel.txt"
        sentinel.write_text("keep\n")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.qualify(support.REPO_ROOT, head(), output, None, self_test=True)
        self.assertIn("fresh", str(refused.exception))
        self.assertEqual(sentinel.read_text(), "keep\n")
        self.assertEqual(sorted(path.name for path in output.iterdir()),
                         ["sentinel.txt"])

    def test_protected_output_destinations_are_refused(self):
        root = support.scratch(self, prefix="evidence-root-")
        for name in qualify.PROTECTED_ROOTS:
            (root / name).mkdir()
        (root / "workloads" / "existing").mkdir()
        os.environ["EU4_EVIDENCE_ROOT"] = str(root)
        refused = {
            "workloads root": root / "workloads",
            "existing workload descendant": root / "workloads" / "existing" / "out",
            "not-yet-created descendant": root / "workloads" / "future" / "out",
            "import descendant": root / "import" / "out",
            "original descendant": root / "original" / "out",
        }
        for name, destination in refused.items():
            with self.subTest(case=name):
                with self.assertRaises(qualify.QualificationProblem) as refused_by:
                    qualify.qualify(support.REPO_ROOT, head(), destination,
                                    "synthetic-gl", self_test=True)
                self.assertIn("protected evidence", str(refused_by.exception))
        permitted = root / "qualification" / "out"
        report = qualify.qualify(self.candidate_worktree(), head(), permitted,
                                 "synthetic-gl", self_test=True)
        self.assertEqual(report["cases"][0]["status"], "missing_evidence")


if __name__ == "__main__":
    unittest.main()
