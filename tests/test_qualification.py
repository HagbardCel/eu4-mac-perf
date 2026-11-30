"""Independent qualification controls: verdict scope, admission, provenance,
confinement, trusted interfaces and the shared output policy.

The four-case qualification itself is the mandatory acceptance command; this
suite checks the machinery around it without running a second full
qualification.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest import mock

from tests import support
from tools.evidence import EvidenceError, PROTECTED_TREES, admit_output, root
from tools.replay import replay
from validation import qualify
from validation import worker

MANDATORY_IDS = ("constant-buffer", "offscreen", "sprite", "synthetic-gl")


def head() -> str:
    return subprocess.check_output(
        ["git", "-C", str(support.REPO_ROOT), "rev-parse", "HEAD"],
        text=True).strip()


class QualificationTests(unittest.TestCase):
    def output(self) -> Path:
        return support.scratch(self, prefix="qualification-out-")

    def worktrees(self) -> tuple[Path, Path]:
        parent = support.scratch(self, prefix="worktrees-")
        clean, dirty = parent / "clean", parent / "dirty"
        for path in (clean, dirty):
            subprocess.run(
                ["git", "-C", str(support.REPO_ROOT), "worktree", "add", "--detach",
                 str(path), head()], check=True, capture_output=True)
            self.addCleanup(subprocess.run,
                            ["git", "-C", str(support.REPO_ROOT), "worktree", "remove",
                             "--force", str(path)], capture_output=True)
        (dirty / "untracked.txt").write_text("dirty\n")
        return clean, dirty

    def test_verdict_scope(self):
        def entries(statuses=None):
            statuses = statuses or {}
            return [{"id": name, "status": statuses.get(name, "exact")}
                    for name in MANDATORY_IDS]

        table = [
            (entries(), None, False, "pass"),
            (entries({"offscreen": "different"}), None, False, "fail"),
            (entries()[:-1], None, False, "fail"),
            (entries(), None, True, "fail"),
            (entries()[:1], entries()[0]["id"], False, "focused-exact"),
            ([{"id": "synthetic-gl", "status": "different"}], "synthetic-gl",
             False, "focused-fail"),
            ([], "synthetic-gl", False, "focused-fail"),
        ]
        for entries_, selected, self_test, expected in table:
            with self.subTest(selected=selected, self_test=self_test,
                              count=len(entries_), expected=expected):
                self.assertEqual(qualify.verdict_for(entries_, selected, self_test),
                                 expected)

    def test_admission_refusals(self):
        clean, dirty = self.worktrees()
        for name, checkout, commit, reason in (
                ("candidate commit mismatch", clean, "0" * 40, "requested commit"),
                ("dirty candidate", dirty, head(), "dirty")):
            with self.subTest(case=name):
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.materialise(checkout, commit, support.scratch(self))
                self.assertIn(reason, str(refused.exception))
        for name, patch_root, kwargs, reason in (
                ("missing approved validator", None, {"validator_commit": None},
                 "requires an approved"),
                ("wrong approved validator revision", None,
                 {"validator_commit": "0" * 40}, "not the approved"),
                ("dirty validator", dirty, {"validator_commit": head()},
                 "validator worktree is dirty"),
                ("same checkout", clean, {"validator_commit": head()},
                 "same checkout")):
            with self.subTest(case=name), (
                    mock.patch.object(qualify, "REPO_ROOT", patch_root)
                    if patch_root else contextlib.nullcontext()):
                report = qualify.qualify(clean, head(), self.output(),
                                         "synthetic-gl", **kwargs)
                self.assertIn(reason, " ".join(report["cases"][0]["problems"]))

    def test_provenance_controls(self):
        empty = support.scratch(self, prefix="empty-evidence-")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(empty)}):
            with self.assertRaises(qualify.QualificationProblem) as refused:
                qualify.import_binding("synthetic-gl", {"0" * 64})
            self.assertEqual(refused.exception.status, "missing_evidence")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.require_applicable(dict(qualify.CASES["offscreen"],
                                            macos_build="impossible"))
        self.assertEqual(refused.exception.status, "inapplicable_environment")
        source = root() / "workloads/synthetic-gl"
        if not source.is_dir():
            self.skipTest("synthetic evidence is absent")
        tampered = support.scratch(self, prefix="tampered-evidence-")
        shutil.copytree(source, tampered / "workloads/synthetic-gl")
        (tampered / "import").mkdir()
        shutil.copyfile(root() / "import/synthetic-gl.json",
                        tampered / "import/synthetic-gl.json")
        reference = tampered / "workloads/synthetic-gl/reference/expected.bgra"
        body = bytearray(reference.read_bytes())
        body[0] ^= 0xFF
        reference.write_bytes(bytes(body))
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(tampered)}):
            report = qualify.qualify(self.worktrees()[0], head(), self.output(),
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
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 0)
            confined = worker.compile(
                command,
                readable=(workspace / "src", Path(tools["sdk"]),
                          Path(tools["resource"]),
                          Path(tools["clang"]).resolve().parent.parent),
                writable=build, linker=Path(tools["linker"]))
            self.assertNotEqual(confined.returncode, 0)
            self.assertIn("not permitted", confined.stderr.lower())

    def test_trusted_interfaces_cannot_be_redefined(self):
        clean, _dirty = self.worktrees()
        original = head()
        for header in ("renderer/engine/gfx_set_constant_buffer.hpp",
                       "renderer/gl/backend.h", "renderer/metal/backend.h"):
            with self.subTest(interface=header):
                path = clean / header
                path.write_text(path.read_text() + "\n/* candidate redefinition */\n")
                subprocess.run(["git", "-C", str(clean), "add", "-A"], check=True)
                subprocess.run(
                    ["git", "-C", str(clean), "-c", "user.email=test@example.invalid",
                     "-c", "user.name=test", "commit", "-qm", f"redefine {header}"],
                    check=True)
                commit = subprocess.check_output(
                    ["git", "-C", str(clean), "rev-parse", "HEAD"],
                    text=True).strip()
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.materialise(clean, commit, support.scratch(self))
                self.assertIn("trusted interface", str(refused.exception))
                subprocess.run(["git", "-C", str(clean), "reset", "--hard", original],
                               check=True, capture_output=True)

    def test_output_policy(self):
        evidence = support.scratch(self, prefix="evidence-root-")
        for name in PROTECTED_TREES:
            (evidence / name).mkdir()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence)}):
            for destination in (evidence / "workloads",
                                evidence / "workloads/future/out",
                                evidence / "import/out", evidence / "original/out"):
                with self.subTest(case=destination.relative_to(evidence).as_posix()):
                    with self.assertRaises(EvidenceError) as refused:
                        admit_output(destination)
                    self.assertIn("protected evidence", str(refused.exception))
            self.assertEqual(admit_output(evidence / "qualification/out"),
                             (evidence / "qualification/out").resolve())
            with self.assertRaises(qualify.QualificationProblem):
                qualify.qualify(support.REPO_ROOT, head(), evidence / "workloads/out",
                                "synthetic-gl", self_test=True)
            with self.assertRaises(EvidenceError):
                replay("gl", support.FIXTURES / "tiny-gl", evidence / "import/out")
        sentinel = support.scratch(self, prefix="occupied-")
        (sentinel / "sentinel.txt").write_text("keep\n")
        with self.assertRaises(EvidenceError):
            admit_output(sentinel)
        self.assertEqual((sentinel / "sentinel.txt").read_text(), "keep\n")
        not_a_directory = support.scratch(self) / "file"
        not_a_directory.write_text("x\n")
        with self.assertRaises(EvidenceError):
            admit_output(not_a_directory)
