"""Independent qualification controls: verdict scope, admission, provenance,
confinement, trusted interfaces and the shared output policy.

The five-case qualification itself is the separate mandatory acceptance command;
this suite checks the machinery around it without running a second
qualification.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from tests import support
from tools.evidence import (EvidenceError, admit_output,
                            admitted_output_file, root)
from tools.replay import replay
from validation import qualify
from validation import worker

MANDATORY_IDS = ("constant-buffer", "offscreen", "sprite", "synthetic-gl",
                 "translated-geometry")


class QualificationTests(unittest.TestCase):
    def output(self) -> Path:
        return support.scratch(self, prefix="qualification-out-")

    def worktree(self) -> Path:
        path = support.scratch(self, prefix="worktree-") / "candidate"
        qualify.git(support.REPO_ROOT, "worktree", "add", "--detach", str(path),
                    qualify.git(support.REPO_ROOT, "rev-parse", "HEAD").strip())
        self.addCleanup(subprocess.run,
                        ["git", "-C", str(support.REPO_ROOT), "worktree", "remove",
                         "--force", str(path)], capture_output=True)
        return path

    def test_verdict_scope(self):
        def entries(statuses=None):
            statuses = statuses or {}
            return [{"id": name, "status": statuses.get(name, "exact")}
                    for name in MANDATORY_IDS]

        table = [
            (entries(), None, False, "pass"),
            (entries({"offscreen": "different"}), None, False, "fail"),
            (entries()[:-1], None, False, "fail"),
            (entries() + [{"id": "synthetic-gl", "status": "exact"}], None,
             False, "fail"),
            (entries(), None, True, "fail"),
            (entries()[:1], entries()[0]["id"], False, "focused-exact"),
            ([{"id": "synthetic-gl", "status": "different"}], "synthetic-gl",
             False, "focused-fail"),
            ([{"id": "offscreen", "status": "exact"}], "synthetic-gl",
             False, "focused-fail"),
            ([], "synthetic-gl", False, "focused-fail"),
        ]
        for entries_, selected, self_test, expected in table:
            with self.subTest(selected=selected, self_test=self_test,
                              count=len(entries_), expected=expected):
                self.assertEqual(qualify.verdict_for(entries_, selected, self_test),
                                 expected)

    def test_resource_label_canonicalization(self):
        def view(position, texcoord):
            return qualify.canonical_rows([{
                "attributes": {
                    "in_POSITION": {"buffer": position, "location": 0},
                    "in_TINT": {"buffer": texcoord, "location": 1}}}])

        self.assertEqual(view(7, 7), view(19, 19))
        self.assertNotEqual(view(7, 7), view(7, 8))
        self.assertNotEqual(view(7, 7), view(0, 0))
        self.assertEqual(qualify.resource_labels({"a": "x", "b": "x"}),
                         {"a": "a", "b": "a"})
        raw = [{"attributes": {"in_POSITION": {"buffer": 7}}}]
        qualify.canonical_rows(raw)
        self.assertEqual(raw[0]["attributes"]["in_POSITION"]["buffer"], 7)
        with self.assertRaises(ValueError):
            qualify.canonical_rows([{"attributes": {"in_POSITION": {}}}])
        with self.assertRaises(ValueError):
            qualify.canonical_rows([{"attributes": {
                "in_POSITION": {"buffer": True}}}])

    def test_native_status_pairs(self):
        cases = [
            ({"execution": "completed"}, 0, None),
            ({"execution": "unsupported", "reason": "refused"}, 3, "unsupported"),
            ({"execution": "unsupported"}, 0, "execution_error"),
            ({"execution": "invalid_input", "reason": "bad workload"}, 2,
             "execution_error"),
            ({"execution": "completed"}, 1, "execution_error"),
        ]
        for status, code, expected in cases:
            with self.subTest(status=status["execution"], code=code):
                if expected is None:
                    qualify.check_native_status(status, code, "control")
                    continue
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.check_native_status(status, code, "control")
                self.assertEqual(refused.exception.status, expected)

    def test_admission_refusals(self):
        clean, dirty = self.worktree(), self.worktree()
        (dirty / "untracked.txt").write_text("dirty\n")
        for name, checkout, commit, reason in (
                ("candidate commit mismatch", clean, "0" * 40, "requested commit"),
                ("dirty candidate", dirty,
                 qualify.git(support.REPO_ROOT, "rev-parse", "HEAD").strip(),
                 "dirty")):
            with self.subTest(case=name):
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    qualify.materialise(checkout, commit, support.scratch(self))
                self.assertIn(reason, str(refused.exception))
        head = qualify.git(support.REPO_ROOT, "rev-parse", "HEAD").strip()
        for name, patch_root, kwargs, reason in (
                ("missing approved validator", None, {"validator_commit": None},
                 "requires an approved"),
                ("wrong approved validator revision", None,
                 {"validator_commit": "0" * 40}, "not the approved"),
                ("dirty validator", dirty, {"validator_commit": head},
                 "validator worktree is dirty"),
                ("same checkout", clean, {"validator_commit": head},
                 "same checkout")):
            with self.subTest(case=name), (
                    mock.patch.object(qualify, "REPO_ROOT", patch_root)
                    if patch_root else contextlib.nullcontext()):
                report = qualify.qualify(clean, head, self.output(), "synthetic-gl",
                                         **kwargs)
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
        if qualify.git(support.REPO_ROOT, "status", "--porcelain").strip():
            self.skipTest("the candidate worktree must be clean for this refusal")
        tampered = support.scratch(self, prefix="tampered-evidence-")
        shutil.copytree(source, tampered / "workloads/synthetic-gl")
        (tampered / "import").mkdir()
        shutil.copyfile(root() / "import/synthetic-gl.json",
                        tampered / "import/synthetic-gl.json")
        reference = tampered / "workloads/synthetic-gl/reference/expected.bgra"
        body = bytearray(reference.read_bytes())
        body[0] ^= 0xFF
        reference.write_bytes(bytes(body))
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(tampered)}), \
                mock.patch.object(qualify, "toolchain",
                                  side_effect=AssertionError(
                                      "invalid evidence must be refused before compilation")):
            report = qualify.qualify(support.REPO_ROOT, qualify.git(
                support.REPO_ROOT, "rev-parse", "HEAD").strip(), self.output(),
                "synthetic-gl", self_test=True)
        self.assertEqual(report["verdict"], "focused-fail")
        self.assertEqual(report["cases"][0]["id"], "synthetic-gl")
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
        with self.subTest(case="interpreted"):
            allowed_dir = support.scratch(self, prefix="interpreted-allowed-")
            (allowed_dir / "allowed.txt").write_text("allowed\n")
            outside = support.scratch(self, prefix="interpreted-outside-") / "denied.txt"
            outside.write_text("denied\n")
            writable = support.scratch(self, prefix="interpreted-writable-")
            toolchain = qualify.translator_toolchain()
            glslang = Path(toolchain["glslangValidator"])
            runtime = qualify.checked_runtime_inputs(toolchain)
            script = f"""
import subprocess
print('started')
print('read', open({str(allowed_dir / "allowed.txt")!r}).read().strip())
try: open({str(outside)!r}).read(); print('outside-allowed')
except PermissionError: print('outside-denied')
print('compiler', subprocess.run([{str(glslang)!r}, '--version'], capture_output=True).returncode)
try: subprocess.run(['/bin/cat', '--version'], capture_output=True); print('child-allowed')
except PermissionError: print('child-denied')
"""
            completed = worker.run(
                [sys.executable, "-c", script], writable=writable,
                readable=(allowed_dir, *runtime),
                executables=(*qualify.python_executables(), glslang),
                tools=True, interpreted=True, timeout=60)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            for marker in ("started", "read allowed", "outside-denied",
                           "compiler 0", "child-denied"):
                self.assertIn(marker, completed.stdout)

    def test_trusted_interfaces_cannot_be_redefined(self):
        interfaces = ("renderer/engine/gfx_set_constant_buffer.hpp",
                      "renderer/gl/backend.h", "renderer/metal/backend.h")
        self.assertTrue(set(interfaces) <= set(qualify.TRUSTED_ABI))
        candidate = self.worktree()
        header = interfaces[0]
        path = candidate / header
        path.write_text(path.read_text() + "\n/* candidate redefinition */\n")
        qualify.git(candidate, "add", "-A")
        qualify.git(candidate, "-c", "user.email=test@example.invalid",
                    "-c", "user.name=test", "commit", "-qm", f"redefine {header}")
        commit = qualify.git(candidate, "rev-parse", "HEAD").strip()
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.materialise(candidate, commit, support.scratch(self))
        self.assertIn("trusted interface", str(refused.exception))

    def test_output_policy(self):
        evidence = support.scratch(self, prefix="evidence-root-")
        for name in ("workloads", "import", "original"):
            (evidence / name).mkdir()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence)}):
            for destination in (evidence / "workloads", evidence / "import",
                                evidence / "original",
                                evidence / "workloads/future/out"):
                with self.subTest(case=destination.relative_to(evidence).as_posix()):
                    with self.assertRaises(EvidenceError) as refused:
                        admit_output(destination)
                    self.assertIn("protected evidence", str(refused.exception))
            self.assertEqual(admit_output(evidence / "qualification/out"),
                             (evidence / "qualification/out").resolve())
            with self.assertRaises(qualify.QualificationProblem) as refused:
                qualify.qualify(support.REPO_ROOT, qualify.git(
                    support.REPO_ROOT, "rev-parse", "HEAD").strip(),
                    evidence / "workloads/out", "synthetic-gl", self_test=True)
            self.assertIn("protected evidence", str(refused.exception))
            with self.assertRaises(EvidenceError) as refused:
                replay("gl", support.FIXTURES / "tiny-gl", evidence / "import/out")
            self.assertIn("protected evidence", str(refused.exception))
        sentinel = support.scratch(self, prefix="occupied-")
        (sentinel / "sentinel.txt").write_text("keep\n")
        with self.assertRaises(EvidenceError):
            admit_output(sentinel)
        self.assertEqual((sentinel / "sentinel.txt").read_text(), "keep\n")
        not_a_directory = support.scratch(self) / "file"
        not_a_directory.write_text("x\n")
        with self.assertRaises(EvidenceError):
            admit_output(not_a_directory)

    def test_generated_output_file_admission(self):
        workspace = support.scratch(self, prefix="output-admission-")
        directory = workspace / "out"
        directory.mkdir()
        (directory / "program.json").write_bytes(b"{}\n")
        outside = workspace / "outside.bin"
        outside.write_bytes(b"external\n")
        nested = directory / "nested"
        nested.mkdir()
        (nested / "observation.bin").write_bytes(b"ok\n")
        self.assertEqual(admitted_output_file(nested / "observation.bin", directory),
                         (nested / "observation.bin").resolve())
        link = directory / "linked.json"
        link.symlink_to(outside)
        with self.assertRaises(EvidenceError) as refused:
            admitted_output_file(link, directory)
        self.assertIn("regular output file", str(refused.exception))

        # The actual status reader admits the report before reading it.
        run = workspace / "run"
        run.mkdir()
        external_status = workspace / "external.json"
        external_status.write_text('{"execution": "completed"}')
        (run / "execution.json").symlink_to(external_status)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.read_status(run)
        self.assertIn("regular output file", str(refused.exception))
        (run / "execution.json").unlink()
        (run / "execution.json").write_text('{"execution": "completed"}')
        self.assertEqual(qualify.read_status(run)["execution"], "completed")

        # Validator-owned diagnostics use exclusive creation.
        (run / "stdout.txt").write_text("candidate")
        completed = subprocess.CompletedProcess(["host"], 0, "trusted", "")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.native_status(run, completed, "control", jsonl=False)
        self.assertIn("pre-exists", str(refused.exception))

        # A symlinked observation directory refuses the case.
        observations = workspace / "observations"
        observations.mkdir()
        real = workspace / "real"
        real.mkdir()
        (real / "log.txt").write_text("outside\n")
        (observations / "linkdir").symlink_to(real, target_is_directory=True)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.collect_observations(observations, workspace)
        self.assertIn("symlink", str(refused.exception))

        # A symlinked report root is never followed.
        root_link = workspace / "root-link"
        root_link.symlink_to(directory, target_is_directory=True)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.admit_qualification_output(root_link)
        self.assertIn("symlink", str(refused.exception))
