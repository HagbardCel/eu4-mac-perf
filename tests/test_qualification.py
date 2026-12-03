"""Independent qualification controls: verdict scope, admission, provenance,
confinement, trusted interfaces and the shared output policy.

The five-case qualification itself is the separate mandatory acceptance command;
this suite checks the machinery around it without running a second
qualification.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest import mock

from tests import support
from tools import capture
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
        def record(position, texcoord):
            return {
                "resources": {
                    "buffer-0": {"sha256": "a", "bytes": 120},
                    "buffer-1": {"sha256": "a", "bytes": 120},
                },
                "attributes": {
                    "in_POSITION": {
                        "buffer": position, "location": 0, "enabled": 1,
                        "components": 2, "gl_type": 5126, "stride": 20,
                        "offset": 0, "normalized": 0, "integer": 0,
                        "divisor": 0},
                    "in_TINT": {
                        "buffer": texcoord, "location": 1, "enabled": 1,
                        "components": 3, "gl_type": 5126, "stride": 20,
                        "offset": 8, "normalized": 0, "integer": 0,
                        "divisor": 0},
                },
            }

        shared = qualify.normalized_attributes(
            record("buffer-0", "buffer-0"))
        self.assertEqual(shared["in_POSITION"]["resource"],
                         shared["in_TINT"]["resource"])
        self.assertEqual(shared, qualify.normalized_attributes(
            record("buffer-1", "buffer-1")))
        # Identical bytes under distinct resource identities stay distinct.
        separate = qualify.normalized_attributes(
            record("buffer-0", "buffer-1"))
        self.assertNotEqual(separate["in_POSITION"]["resource"],
                            separate["in_TINT"]["resource"])
        with self.assertRaises(ValueError):
            qualify.normalized_attributes({
                **record("buffer-0", "buffer-0"),
                "attributes": {"in_POSITION": {"buffer": "missing"}}})


    def test_expected_subset_and_omission_state(self):
        def rows(state=None, attributes=None, attachment=None,
                 submitted=(0, 1)):
            base = {
                "state": state if state is not None else {"blend": True},
                "attributes": attributes if attributes is not None else
                    {"position": {"location": 0}},
                "attachment": attachment if attachment is not None else
                    {"depth_type": 0},
            }
            return ([dict(base, submitted=submitted[0]),
                     dict(base, submitted=submitted[1])],
                    [dict(base, submitted=0), dict(base, submitted=0)])

        expectations = {
            "restore": {"state": {"blend": True},
                        "attributes": {"position": {"location": 0}},
                        "attachment": {"depth_type": 0}, "submitted": 0},
            "post": {"state": {"blend": True},
                     "attributes": {"position": {"location": 0}},
                     "attachment": {"depth_type": 0}, "submitted": 1},
        }
        draw, omit = rows(state={"blend": True, "blend_src_rgb": 1})
        self.assertEqual(qualify.compare_gl_rows(
            {"draw": draw, "omit": omit}, expectations), [])
        draw, omit = rows(attachment={"depth_type": 1})
        problems = qualify.compare_gl_rows({"draw": draw, "omit": omit},
                                           expectations)
        self.assertTrue(any("attachment" in item for item in problems))
        draw, omit = rows(attributes={})
        problems = qualify.compare_gl_rows({"draw": draw, "omit": omit},
                                           expectations)
        self.assertTrue(any("attributes" in item for item in problems))
        extra = {"position": {"location": 0}, "unexpected": {"location": 2}}
        draw, omit = rows(attributes=extra)
        problems = qualify.compare_gl_rows({"draw": draw, "omit": omit},
                                           expectations)
        self.assertTrue(any("attributes" in item for item in problems))
        draw, omit = rows(state={"blend": True, "blend_src_rgb": 1})
        omit[0]["state"] = {"blend": True, "blend_src_rgb": 0}
        omit[1]["state"] = {"blend": True, "blend_src_rgb": 0}
        problems = qualify.compare_gl_rows({"draw": draw, "omit": omit},
                                           expectations)
        self.assertTrue(any("omission control" in item for item in problems))
        draw, omit = rows()
        omit[1]["submitted"] = 1
        problems = qualify.compare_gl_rows({"draw": draw, "omit": omit},
                                           expectations)
        self.assertTrue(any("omission control" in item for item in problems))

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
            allowed = support.scratch(self, prefix="interpreted-allowed-")
            (allowed / "allowed.txt").write_text("allowed\n")
            outside = support.scratch(self, prefix="interpreted-outside-") / "denied.txt"
            outside.write_text("denied\n")
            toolchain = qualify.translator_toolchain()
            glslang = Path(toolchain["glslangValidator"])
            script = f"""
import subprocess
print('read', open({str(allowed / "allowed.txt")!r}).read().strip())
try: open({str(outside)!r}).read(); print('outside-allowed')
except PermissionError: print('outside-denied')
print('compiler', subprocess.run([{str(glslang)!r}, '--version'], capture_output=True).returncode)
try: subprocess.run(['/bin/cat', '--version'], capture_output=True); print('child-allowed')
except PermissionError: print('child-denied')
"""
            completed = worker.run(
                [sys.executable, "-c", script],
                writable=support.scratch(self, prefix="interpreted-writable-"),
                readable=(allowed, *qualify.checked_runtime_inputs(toolchain)),
                executables=(*qualify.python_executables(), glslang),
                tools=True, interpreted=True, timeout=60)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            for marker in ("read allowed", "outside-denied",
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

    def test_json_summary_cli_contract(self):
        report = {"candidate_commit": "c" * 40, "validator_commit": "v" * 40,
                  "independent": True, "focused": False, "verdict": "pass",
                  "cases": [{"id": "synthetic-gl", "status": "exact"}]}
        output = self.output()
        for verdict, focused, status, expected_code in (
                ("pass", False, "exact", 0),
                ("focused-fail", True, "different", 1)):
            with self.subTest(verdict=verdict):
                report.update(verdict=verdict, focused=focused)
                report["cases"][0]["status"] = status
                with mock.patch.object(qualify, "qualify", return_value=report), \
                        mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                    code = qualify.main([
                        "--candidate", str(support.REPO_ROOT), "--commit", "c" * 40,
                        "--out", str(output), "--validator-commit", "v" * 40,
                        "--json-summary"])
                self.assertEqual(code, expected_code)
                lines = stdout.getvalue().strip().splitlines()
                self.assertEqual(len(lines), 1)
                document = json.loads(lines[0])
                self.assertEqual(document["verdict"], verdict)
                self.assertEqual(document["focused"], focused)
                self.assertEqual(document["independent"], True)
                self.assertEqual(document["candidate_commit"], "c" * 40)
                self.assertEqual(document["validator_commit"], "v" * 40)
                self.assertEqual(document["cases"][0]["status"], status)
                self.assertEqual(document["report"], str((output / "qualification.json").resolve()))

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
            executable = support.scratch(self) / "executable"
            executable.write_bytes(b"executable")
            library = support.scratch(self) / "library"
            library.write_bytes(b"library")
            with self.assertRaises(EvidenceError) as refused:
                capture.prepare(evidence / "original/out", executable=executable,
                                library=library)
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
        run = workspace / "run"
        run.mkdir()
        outside = workspace / "external.json"
        outside.write_text('{"execution": "completed"}')
        (run / "execution.json").symlink_to(outside)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.read_status(run)
        self.assertIn("regular output file", str(refused.exception))
        (run / "execution.json").unlink()
        (run / "execution.json").write_text('{"execution": "completed"}')

        (run / "stdout.txt").write_text("candidate")
        completed = subprocess.CompletedProcess(["host"], 0, "trusted", "")
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.native_status(run, completed, "control", jsonl=False)
        self.assertIn("pre-exists", str(refused.exception))
        self.assertEqual((run / "stdout.txt").read_text(), "candidate")

        observations = workspace / "observations"
        observations.mkdir()
        real = workspace / "real"
        real.mkdir()
        (observations / "linkdir").symlink_to(real, target_is_directory=True)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.collect_observations(observations, workspace)
        self.assertIn("symlink", str(refused.exception))

        root_link = workspace / "root-link"
        root_link.symlink_to(run, target_is_directory=True)
        with self.assertRaises(qualify.QualificationProblem) as refused:
            qualify.admit_qualification_output(root_link)
        self.assertIn("symlink", str(refused.exception))
