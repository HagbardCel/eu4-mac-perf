"""Independent qualification controls: verdict scope, admission, provenance,
confinement, trusted interfaces and the shared output policy.

The mandatory qualification itself is the separate acceptance command; this
suite checks the machinery around it without running a second qualification.
"""

from __future__ import annotations

import hashlib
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
                            admitted_output_file, root, sha256_bytes,
                            verified_file)
from tools.replay import replay
from validation import qualify
from validation import worker

MANDATORY_IDS = ("constant-buffer", "offscreen", "offscreen-isolated-capture",
                 "offscreen-metal-translated", "ordered-gl", "ordered-metal",
                 "sprite", "synthetic-gl", "translated-bindings",
                 "translated-geometry")


class QualificationTests(unittest.TestCase):
    def worktree(self) -> Path:
        path = support.scratch(self, prefix="worktree-") / "candidate"
        qualify.git(support.REPO_ROOT, "worktree", "add", "--detach", str(path),
                    qualify.git(support.REPO_ROOT, "rev-parse", "HEAD").strip())
        self.addCleanup(subprocess.run,
                        ["git", "-C", str(support.REPO_ROOT), "worktree", "remove",
                         "--force", str(path)], capture_output=True)
        return path

    def test_verdict_scope(self):
        full = [{"id": name, "status": "exact"} for name in MANDATORY_IDS]
        one = full[:1]
        different = [dict(one[0], status="different")]
        for cases, selected, self_test, verdict in [
            (full, None, False, "pass"),
            (different + full[1:], None, False, "fail"),
            (full[:-1], None, False, "fail"),
            (full + one, None, False, "fail"),
            (full, None, True, "fail"),
            (one, one[0]["id"], False, "focused-exact"),
            (different, one[0]["id"], False, "focused-fail"),
            (one, "offscreen", False, "focused-fail"),
            ([], "synthetic-gl", False, "focused-fail"),
        ]:
            with self.subTest(selected=selected, verdict=verdict):
                self.assertEqual(qualify.verdict_for(cases, selected, self_test), verdict)

    def test_resource_label_canonicalization(self):
        workload = json.loads((support.FIXTURES / "tiny-gl/workload.json").read_text())
        texture = {"id": "tex-a", "target": 3553, "base_level": 0, "max_level": 0,
                   "levels": [{"data": "pre-color"}]}
        workload["textures"] = [texture]
        workload["texture_bindings"] = [{"unit": unit, "texture": "tex-a", "sampler": {}}
                                        for unit in (0, 1)]
        shared = qualify.canonical_rendering(workload)
        for binding in workload["texture_bindings"]:
            binding["texture"] = "tex-b"
        texture["id"] = "tex-b"
        buffer = next(r for r in workload["resources"] if r["id"] == "vertex-buffer")
        buffer["id"] = "another-buffer"
        for attribute in workload["attributes"]:
            attribute["buffer"] = buffer["id"]
        self.assertEqual(qualify.canonical_rendering(workload), shared)
        workload["textures"].append(dict(texture, id="tex-c"))
        workload["texture_bindings"][1]["texture"] = "tex-c"
        workload["resources"].append(dict(buffer, id="duplicate-bytes"))
        workload["attributes"][1]["buffer"] = "duplicate-bytes"
        separate = qualify.canonical_rendering(workload)
        for field in ("attributes", "textures", "texture_bindings"):
            self.assertNotEqual(separate[field], shared[field])
        workload["attributes"][1]["buffer"] = "missing"
        with self.assertRaises(EvidenceError):
            qualify.canonical_rendering(workload)

    def test_expected_state_and_omission(self):
        fixture = support.FIXTURES / "tiny-gl"
        expected = json.loads((fixture / "workload.json").read_text())
        expected["state"]["blend"]["enabled"] = True
        expected["state"]["depth"]["test"] = False
        expected["texture_bindings"] = []
        expected["target"]["stencil_bits"] = 8
        expected["state"]["stencil"]["test"] = True
        expected["state"]["gl_state"]["stencil"]["ref"] = 511
        expected["attributes"].append({
            "name": "in_CONST", "location": 2, "enabled": False,
            "components": 4, "constant_value": [1.0, 0.0, 0.0, 1.0]})
        attachment = {"framebuffer_status": 0x8CD5, "draw_buffer": 0x8CE0,
                      "read_buffer": 0x8CE0, "format": 0x8058, "width": 4,
                      "height": 4, "samples": 0, "attachment_type": 0x1702,
                      "attachment_level": 0, "depth_type": 0, "stencil_type": 0x8D41}

        def observed(mode, phase):
            workload = json.loads(json.dumps(expected))
            workload["state"]["gl_state"]["stencil"].update(value_mask=255, write_mask=255, ref=255)
            workload["state"]["depth"]["func"] = 0x0207
            identity = 1 if mode == "draw" else 7
            witness = dict(attachment, context=hex(identity), draw_framebuffer=identity,
                           read_framebuffer=identity, attachment_name=identity)
            return {"phase": phase, "submitted": int(mode == "draw" and phase == "post"),
                    "rendering": workload, "continuity": witness}

        def problems(rows):
            with mock.patch.object(qualify, "blob_bytes", side_effect=lambda w, i:
                                   qualify.workload_resource(w, fixture, i)):
                return qualify.compare_gl_rows(rows, expected)

        for mutate, error in [
            (lambda r: None, ""),
            (lambda r: r["rendering"]["state"]["blend"].update(src_rgb=0), "blend.src_rgb"),
            (lambda r: r["rendering"]["state"]["blend"].pop("eq_alpha"), "blend.eq_alpha"),
            (lambda r: r["rendering"]["state"]["gl_state"]["stencil"].update(value_mask=127),
             "stencil.value_mask"),
            (lambda r: r["rendering"]["attributes"].pop(), "attributes"),
            (lambda r: r["rendering"]["attributes"].append(
                dict(r["rendering"]["attributes"][0], name="unexpected")), "attributes"),
            (lambda r: r["rendering"]["attributes"][2].update(
                constant_value=[0.0, 1.0, 0.0, 1.0]), "attributes"),
        ]:
            with self.subTest(error=error):
                rows = {mode: [observed(mode, phase) for phase in ("restore", "post")]
                        for mode in ("draw", "omit")}
                rows["omit"][1]["rendering"]["state"]["depth"]["func"] = 0x0201
                for row in rows["draw"] + rows["omit"]:
                    mutate(row)
                result = problems(rows)
                if error:
                    self.assertTrue(any(error in item for item in result), result)
                else:
                    self.assertEqual(result, [])
                    rows["omit"][1]["submitted"] = 1
                    rows["omit"][1]["continuity"].update(attachment_type=0x8D41, attachment_name=8)
                    failures = " ".join(problems(rows))
                    for failure in ("submission witness", "different attachment", "continuity failed on attachment_name"):
                        self.assertIn(failure, failures)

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
        head = qualify.git(clean, "rev-parse", "HEAD").strip()
        for checkout, commit, reason in [(clean, "0" * 40, "requested commit"),
                                         (dirty, head, "dirty")]:
            with self.assertRaisesRegex(qualify.QualificationProblem, reason):
                qualify.materialise(checkout, commit, support.scratch(self))
        for validator, approved, reason in [
            (support.REPO_ROOT, None, "requires an approved"),
            (support.REPO_ROOT, "0" * 40, "not the approved"),
            (dirty, head, "validator worktree is dirty"),
            (clean, head, "same checkout"),
        ]:
            with self.subTest(reason=reason), mock.patch.object(qualify, "REPO_ROOT", validator):
                report = qualify.qualify(clean, head, support.scratch(self), "synthetic-gl",
                                         validator_commit=approved)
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
        identity_root = support.scratch(self, prefix="identity-evidence-")
        (identity_root / "import").mkdir()
        observed = {"reference_members": [{"sha256": "a" * 64}],
                    "source_members": [], "verified": True,
                    "evidence_tier": "original-eu4",
                    "source_revision": "b" * 40}
        path = identity_root / "import/offscreen-native-capture.json"
        path.write_text(json.dumps(observed))
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(identity_root)}):
            def bind(**options):
                return qualify.import_binding("offscreen-native-capture",
                                              {"a" * 64}, **options)
            identity = qualify.sha256_bytes(path.read_bytes())
            binding = bind(expected_sha256=identity, evidence_tier="original-eu4")
            self.assertEqual(binding["sha256"], identity)
            for record, tier in [(observed, "synthetic"),
                                 (dict(observed, source_revision="c" * 40),
                                  "original-eu4")]:
                path.write_text(json.dumps(record))
                with self.assertRaises(qualify.QualificationProblem) as refused:
                    bind(expected_sha256=identity, evidence_tier=tier)
                self.assertEqual(refused.exception.status, "invalid_provenance")
        source = root() / "workloads/synthetic-gl"
        if not source.is_dir():
            self.skipTest("synthetic evidence is absent")
        candidate = self.worktree()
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
            report = qualify.qualify(candidate, qualify.git(
                candidate, "rev-parse", "HEAD").strip(), support.scratch(self),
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
        output = support.scratch(self)
        for extra, expected, code in (
                ([], {"verdict": "pass", "focused": False,
                      "cases": [{"id": "synthetic-gl", "status": "exact"}]}, 0),
                (["--case", "synthetic-gl"], {"verdict": "focused-fail", "focused": True,
                                              "cases": [{"id": "synthetic-gl", "status": "different"}]}, 1)):
            report = {"candidate_commit": "c" * 40, "validator_commit": "v" * 40,
                      "independent": True, **expected}
            with mock.patch.object(qualify, "qualify", return_value=report), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(qualify.main([
                    "--candidate", str(support.REPO_ROOT), "--commit", "c" * 40,
                    "--out", str(output), "--validator-commit", "v" * 40,
                    "--json-summary", *extra]), code)
            self.assertEqual(json.loads(stdout.getvalue()), {
                **expected, "candidate_commit": "c" * 40, "validator_commit": "v" * 40,
                "independent": True,
                "report": str((output / "qualification.json").resolve())})

    def test_output_policy(self):
        evidence = support.scratch(self, prefix="evidence-root-")
        for name in ("workloads", "import", "original"):
            (evidence / name).mkdir()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence)}):
            for tree in ("workloads", "import", "original"):
                with self.assertRaisesRegex(EvidenceError, "protected evidence"):
                    admit_output(evidence / tree / "future/out")
            self.assertEqual(admit_output(evidence / "qualification/out"),
                             (evidence / "qualification/out").resolve())
            with self.assertRaisesRegex(qualify.QualificationProblem, "protected evidence"):
                qualify.qualify(support.REPO_ROOT, "", evidence / "workloads/out",
                                "synthetic-gl", self_test=True)
            with self.assertRaisesRegex(EvidenceError, "protected evidence"):
                replay("gl", support.FIXTURES / "tiny-gl", evidence / "import/out")
            with self.assertRaisesRegex(EvidenceError, "protected evidence"):
                capture.prepare(evidence / "original/out")

        sentinel = support.scratch(self, prefix="occupied-")
        (sentinel / "sentinel.txt").write_text("keep\n")
        with self.assertRaises(EvidenceError):
            admit_output(sentinel)
        self.assertEqual((sentinel / "sentinel.txt").read_text(), "keep\n")
        not_a_directory = support.scratch(self) / "file"
        not_a_directory.write_text("x\n")
        with self.assertRaises(EvidenceError):
            admit_output(not_a_directory)

    def test_evidence_read_failure_is_an_evidence_error(self):
        directory = support.scratch(self)
        (directory / "payload.bgra").write_bytes(b"1234")
        with mock.patch.object(Path, "read_bytes",
                               side_effect=OSError("permission denied")):
            with self.assertRaisesRegex(EvidenceError, "cannot be read"):
                verified_file(directory, "payload.bgra", 4,
                              sha256_bytes(b"1234"))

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


class ObservationComparisonTests(unittest.TestCase):
    """The ordered observation comparator's fail-closed contract."""

    @staticmethod
    def pixel(rgba, width: int, height: int, layout: str) -> bytes:
        pixel = bytes(rgba) if layout == "RGBA8" else bytes(
            [rgba[2], rgba[1], rgba[0], rgba[3]])
        return pixel * (width * height)

    def manifest(self, directory: Path, entries, execution: str) -> dict:
        observations = []
        for operation, target, rgba, width, height, layout in entries:
            body = self.pixel(rgba, width, height, layout)
            name = f"observation-{operation}-{target}.bgra"
            (directory / name).write_bytes(body)
            observations.append({
                "operation": operation, "target": target,
                "width": width, "height": height, "layout": layout,
                "origin": "lower_left",
                "sha256": hashlib.sha256(body).hexdigest(),
                "file": name})
        return {"format_version": 1, "execution": execution,
                "observations": observations}

    def compare(self, reference_entries, candidate_entries, *,
                candidate_execution="completed", first_operation=0,
                operation_count=None):
        from tools.compare import compare_observations
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        reference = self.manifest(reference_dir, reference_entries, "reference")
        candidate = self.manifest(candidate_dir, candidate_entries,
                                  candidate_execution)
        return compare_observations(
            reference, candidate, reference_dir=reference_dir,
            candidate_dir=candidate_dir, first_operation=first_operation,
            operation_count=operation_count)

    def test_ordered_observation_failure_modes(self):
        a = (10, 20, 30, 255)
        b = (40, 50, 60, 255)
        c = (70, 80, 90, 255)
        exact = [(0, 0, a, 2, 2, "RGBA8"), (1, 0, b, 2, 2, "RGBA8")]
        cases = [
            ("exact", exact,
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8")],
             "exact", None, 1),
            ("earliest-divergence",
             [(0, 0, a, 2, 2, "RGBA8"), (2, 0, b, 2, 2, "RGBA8")],
             [(0, 0, c, 2, 2, "BGRA8"), (2, 0, b, 2, 2, "BGRA8")],
             "divergent", 0, None),
            ("missing", exact, [(0, 0, a, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("incompatible", exact,
             [(0, 0, a, 3, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("unexpected", exact,
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8"),
              (2, 0, c, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("verified-prefix",
             [(0, 0, a, 2, 2, "RGBA8"), (1, 0, b, 2, 2, "RGBA8"),
              (2, 0, c, 2, 2, "RGBA8")],
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8"),
              (2, 0, a, 2, 2, "BGRA8")],
             "divergent", 2, 1),
        ]
        for name, reference, candidate, status, operation, verified in cases:
            with self.subTest(name=name):
                report = self.compare(reference, candidate)
                self.assertEqual(report["status"], status)
                self.assertEqual(report["exact"], status == "exact")
                if operation is not None:
                    self.assertEqual(
                        report["first_observed_divergence"]["operation"],
                        operation)
                if verified is not None:
                    self.assertEqual(report["verified_prefix"]["last_operation"],
                                     verified)

        outside = self.compare(
            [(0, 0, a, 2, 2, "RGBA8"), (2, 0, a, 2, 2, "RGBA8")],
            [(0, 0, a, 2, 2, "BGRA8"), (2, 0, a, 2, 2, "BGRA8")],
            operation_count=2)
        self.assertEqual(outside["status"], "incomplete")
        self.assertIsNone(outside["verified_prefix"])
        self.assertIn("outside the declared reconstruction domain",
                      str(outside["duplicate_or_malformed"]))

        failed_match = self.compare([(0, 0, a, 2, 2, "RGBA8")],
                                    [(0, 0, a, 2, 2, "BGRA8")],
                                    candidate_execution="failed")
        self.assertEqual(failed_match["status"], "incomplete")
        self.assertEqual(failed_match["matched_observations"],
                         [{"operation": 0, "target": 0}])
        self.assertIsNone(failed_match["verified_prefix"])

        sparse = self.compare(
            [(1, 0, a, 2, 2, "RGBA8"), (5, 0, a, 2, 2, "RGBA8")],
            [(1, 0, a, 2, 2, "BGRA8"), (5, 0, a, 2, 2, "BGRA8")],
            operation_count=8)
        self.assertEqual(sparse["status"], "exact")
        self.assertIsNone(sparse["verified_prefix"])
        self.assertEqual(sparse["unobserved_intervals"],
                         [{"first_operation": 0, "last_operation": 0},
                          {"first_operation": 2, "last_operation": 4},
                          {"first_operation": 6, "last_operation": 7}])

        empty = self.compare([], [], first_operation=0)
        self.assertEqual(empty["status"], "incomplete")
        self.assertFalse(empty["exact"])
        self.assertIn("empty", str(empty["duplicate_or_malformed"]))

        failed = self.compare([(0, 0, a, 2, 2, "RGBA8")],
                              [(0, 0, a, 2, 2, "BGRA8")],
                              candidate_execution="failed")
        self.assertEqual(failed["status"], "incomplete")
        self.assertFalse(failed["exact"])
        self.assertIn("did not complete", str(failed["duplicate_or_malformed"]))

    def test_observation_manifest_identity_and_order_are_enforced(self):
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        from tools.compare import compare_observations
        reference = self.manifest(
            reference_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "reference")
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        path = candidate_dir / candidate["observations"][0]["file"]
        body = bytearray(path.read_bytes())
        body[0] ^= 0xFF
        path.write_bytes(bytes(body))
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")

        # Two distinct targets at one operation are valid; a repeated
        # identity or a decreasing one is not.
        candidate = self.manifest(
            candidate_dir,
            [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 1, (1, 2, 3, 255), 2, 2, "RGBA8")], "completed")
        reference = self.manifest(
            reference_dir,
            [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 1, (1, 2, 3, 255), 2, 2, "RGBA8")], "reference")
        self.assertEqual(compare_observations(
            reference, candidate, reference_dir=reference_dir,
            candidate_dir=candidate_dir)["status"], "exact")
        candidate = self.manifest(
            candidate_dir,
            [(1, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")], "completed")
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertTrue(any("out of order" in item
                            for item in report["duplicate_or_malformed"]))

        # A payload path outside the evidence directory is refused; a missing
        # admitted payload is an evidence gap, not an exact comparison.
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        candidate["observations"][0]["file"] = "../outside.bgra"
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        (candidate_dir / candidate["observations"][0]["file"]).unlink()
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")
