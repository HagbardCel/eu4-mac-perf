"""Independent qualification controls: verdict scope, admission, provenance,
confinement, trusted interfaces and the shared output policy.

The mandatory qualification itself is the separate acceptance command; this
suite checks the machinery around it without running a second qualification.
"""

from __future__ import annotations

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
                            root, sha256_bytes, verified_file)
from tools.replay import replay
from validation import qualify
from validation import function_compare as fc
from validation import worker

MANDATORY_IDS = ("constant-buffer", "engine-seam-gfx-draw",
                 "incremental-metal-draw-arm64", "incremental-metal-draw-x86_64",
                 "incremental-metal-lifecycle", "offscreen",
                 "offscreen-isolated-capture", "offscreen-metal-translated",
                 "ordered-gl", "ordered-metal", "sprite", "synthetic-gl",
                 "translated-bindings", "translated-geometry")


def _worker_sandbox_available() -> bool:
    completed = subprocess.run(["/usr/bin/sandbox-exec", "-p",
        "(version 1)(allow default)", "/usr/bin/true"], capture_output=True, timeout=10)
    diagnostic = (completed.stderr + completed.stdout).decode("utf-8", "replace")
    if completed.returncode == 0:
        return True
    if "sandbox_apply: Operation not permitted" in diagnostic:
        return False
    raise RuntimeError(f"worker sandbox probe failed unexpectedly: {diagnostic.strip()}")


WORKER_SANDBOX = _worker_sandbox_available()


class QualificationTests(unittest.TestCase):
    def worktree(self) -> Path:
        path = support.scratch(self, prefix="worktree-") / "candidate"
        subprocess.run(["git", "clone", "--shared", "--quiet",
                        str(support.REPO_ROOT), str(path)], check=True,
                       capture_output=True)
        return path

    def head(self, checkout: Path) -> str:
        return qualify.git(checkout, "rev-parse", "HEAD").strip()

    def commit(self, candidate: Path, message: str) -> str:
        qualify.git(candidate, "add", "-A")
        qualify.git(candidate, "-c", "user.email=test@example.invalid",
                    "-c", "user.name=test", "commit", "-qm", message)
        return self.head(candidate)

    def test_verdict_scope_and_final_output(self):
        self.assertTrue(qualify.final_output_applies({"pinned": False}, {}))
        self.assertFalse(qualify.final_output_applies({"pinned": True}, {}))
        self.assertTrue(qualify.final_output_applies(
            {"pinned": True}, {"ends_with_output": True}))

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
                    "submitted_draws": int(mode == "draw" and phase == "post"),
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
        head = self.head(clean)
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

        def prepare_with_wrong_source(*args):
            return prepare(*args)._replace(source_sha256="0" * 64)

        prepare = qualify.prepare_workload
        output = support.scratch(self)
        if not WORKER_SANDBOX:
            self.skipTest("trusted validator confinement cannot nest in the candidate sandbox")
        with mock.patch.object(qualify, "MANDATORY", ("synthetic-gl", "constant-buffer")), \
                mock.patch.object(qualify, "prepare_workload", prepare_with_wrong_source):
            qualify.qualify(candidate, self.head(candidate), output, None, self_test=True)
        report = json.loads((output / "qualification.json").read_text())
        self.assertEqual(report["verdict"], "fail")
        failed, subsequent = report["cases"]
        self.assertEqual((failed["id"], failed["status"], failed["execution"]),
                         ("synthetic-gl", "invalid_provenance", "failed"))
        self.assertIn("prepared workload source identity", failed["problems"][0])
        self.assertEqual((subsequent["id"], subsequent["status"]),
                         ("constant-buffer", "exact"))

    @unittest.skipUnless(WORKER_SANDBOX, "trusted validator confinement cannot nest in the candidate sandbox")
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

    def test_candidate_development_adapter_cannot_enter_trusted_observation(self):
        scenarios = root() / "workloads/constant-buffer/input/scenarios.json"
        reference = root() / "workloads/constant-buffer/reference/reference.json"
        if not (scenarios.is_file() and reference.is_file()):
            self.skipTest("frozen constant-buffer corpus is absent")
        candidate = self.worktree()
        adapter = candidate / "renderer/engine/function_adapters.cpp"
        source = adapter.read_text()
        tampered = source.replace("hex_bytes(post, kContextSize)",
                                  "hex_bytes(pre, kContextSize)")
        self.assertNotEqual(tampered, source)
        adapter.write_text(tampered)
        commit = self.commit(candidate, "tamper the candidate development observation adapter")
        scratch = support.scratch(self)
        sources = scratch / "sources"
        qualify.materialise(candidate, commit, sources)
        self.assertFalse(
            (sources / "renderer/engine/function_adapters.cpp").exists(),
            "the candidate development adapter entered the qualification closure")
        self.assertNotIn("renderer/engine/function_adapters.cpp", qualify.ALLOWLIST)
        self.assertIn("renderer/engine/function_adapters.hpp", qualify.TRUSTED_ABI)
        if not WORKER_SANDBOX:
            self.skipTest("trusted validator confinement cannot nest in the candidate sandbox")
        tools = qualify.toolchain()
        build_dir = scratch / "build"
        build_dir.mkdir()
        executable, _ = qualify.compile_function(
            sources, build_dir, "arm64", tools)
        report = fc.run_corpus(executable, scenarios, reference)
        self.assertTrue(report["executed"], report)
        self.assertEqual(report["failed"], 0, report)
        self.assertGreaterEqual(report["total"], 1)

    def test_trusted_interfaces_cannot_be_redefined(self):
        interfaces = ("renderer/engine/gfx_draw.hpp",
                      "renderer/engine/gfx_set_constant_buffer.hpp",
                      "renderer/gl/backend.h", "renderer/metal/backend.h")
        self.assertTrue(set(interfaces) <= set(qualify.TRUSTED_ABI))
        candidate = self.worktree()
        for header in interfaces[:2]:
            with self.subTest(header=header):
                path = candidate / header
                original = path.read_text()
                path.write_text(original + "\n/* candidate redefinition */\n")
                commit = self.commit(candidate, f"redefine {header}")
                with self.assertRaisesRegex(qualify.QualificationProblem,
                                            "trusted interface"):
                    qualify.materialise(candidate, commit, support.scratch(self))
                path.write_text(original)
        for header in interfaces[:2]:
            (candidate / header).write_text(
                (candidate / header).read_text() + "\n/* multi */\n")
        commit = self.commit(candidate, "redefine multiple trusted interfaces")
        with self.assertRaises(qualify.QualificationProblem) as multi:
            qualify.materialise(candidate, commit, support.scratch(self))
        for header in interfaces[:2]:
            self.assertIn(header, str(multi.exception))

    def test_json_summary_cli_contract(self):
        output = support.scratch(self)
        for extra, verdict, code in (
                ([], "pass", 0),
                (["--case", "synthetic-gl"], "focused-fail", 1)):
            report = {"candidate_commit": "c" * 40,
                      "validator_commit": "v" * 40, "independent": True,
                      "verdict": verdict, "focused": verdict != "pass",
                      "cases": []}
            with mock.patch.object(qualify, "qualify", return_value=report), \
                    mock.patch("sys.stdout", new_callable=io.StringIO) as stdout:
                self.assertEqual(qualify.main([
                    "--candidate", str(support.REPO_ROOT), "--commit", "c" * 40,
                    "--out", str(output), "--validator-commit", "v" * 40,
                    "--json-summary", *extra]), code)
            self.assertEqual(json.loads(stdout.getvalue()), {
                **report,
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
        with self.assertRaisesRegex(qualify.QualificationProblem, "regular output file"):
            qualify.read_status(run)
        (run / "execution.json").unlink()
        (run / "execution.json").write_text('{"execution": "completed"}')

        (run / "stdout.txt").write_text("candidate")
        completed = subprocess.CompletedProcess(["host"], 0, "trusted", "")
        with self.assertRaisesRegex(qualify.QualificationProblem, "pre-exists"):
            qualify.native_status(run, completed, "control", jsonl=False)
        self.assertEqual((run / "stdout.txt").read_text(), "candidate")

        observations = workspace / "observations"
        observations.mkdir()
        real = workspace / "real"
        real.mkdir()
        (observations / "linkdir").symlink_to(real, target_is_directory=True)
        with self.assertRaisesRegex(qualify.QualificationProblem, "symlink"):
            qualify.collect_observations(observations, workspace)

        root_link = workspace / "root-link"
        root_link.symlink_to(run, target_is_directory=True)
        with self.assertRaisesRegex(qualify.QualificationProblem, "symlink"):
            qualify.admit_qualification_output(root_link)

    def test_synthetic_typed_fixture_provenance_and_controls(self):
        self.assertEqual(set(MANDATORY_IDS), set(qualify.MANDATORY))
        for case_id in ("incremental-metal-lifecycle", "engine-seam-gfx-draw"):
            imp, prep = qualify.case_evidence(qualify.CASES[case_id])
            self.assertIsNone(imp)
            canonical = json.dumps(prep["references"], sort_keys=True,
                                   separators=(",", ":")).encode()
            self.assertEqual(prep["reference_sha256"], sha256_bytes(canonical))
            self.assertIn("sources", prep["digests"])
            self.assertIn("shaders", prep["digests"])
        self.assertEqual(
            {ref["phase"] for ref in qualify.case_evidence(
                qualify.CASES["engine-seam-gfx-draw"])[1]["references"]},
            {"after-refusal.bgra", "result.bgra"})

        # Malformed shader declarations fail with invalid_provenance (E1-R13, E1-S07).
        for snippet in (
            "static const char eu4_lifecycle_vertex_glsl[] = unquoted;",
            "static const char eu4_lifecycle_vertex_glsl[] = 123;\n\n",
            'static const char eu4_lifecycle_vertex_msl[] = R"MSL(unterminated;',
        ):
            with self.assertRaises(qualify.QualificationProblem) as malformed:
                qualify._extract_c_shader(
                    snippet, snippet.split("char ")[1].split("[")[0])
            self.assertEqual(malformed.exception.status, "invalid_provenance")

        # Tampered fixture source triggers invalid_provenance before compilation.
        tampered = self.worktree()
        (tampered / "validation/lifecycle_fixture.h").write_text("// tampered\n")
        candidate = self.worktree()
        commit = qualify.git(candidate, "rev-parse", "HEAD").strip()
        with mock.patch.object(qualify, "REPO_ROOT", tampered), \
                mock.patch.object(qualify, "toolchain",
                                  side_effect=AssertionError("built despite tampered fixture")):
            report = qualify.qualify(candidate, commit, support.scratch(self),
                                     "incremental-metal-lifecycle", self_test=True)
        self.assertEqual(report["cases"][0]["status"], "invalid_provenance")

        # Synthetic host must match expected submission and encoded draw counts (E1-R12).
        _, engine_prep = qualify.case_evidence(qualify.CASES["engine-seam-gfx-draw"])
        fake_program = support.scratch(self) / "program.metallib"
        fake_program.write_bytes(b"MTLB")
        with mock.patch.object(qualify, "translate_case",
                               return_value=(fake_program, {"mock": True})), \
                mock.patch.object(worker, "run",
                                  return_value=subprocess.CompletedProcess([], 0, "", "")), \
                mock.patch.object(qualify, "native_status", return_value={
                    "execution": "completed",
                    "gpu": {"mode": "engine-draw", "prepared": True,
                            "completed": True, "controls_passed": True,
                            "submissions": 1, "encoded_draws": 4}}):
            with self.assertRaises(qualify.QualificationProblem) as bad_counts:
                qualify.run_metal_typed(qualify.CASES["engine-seam-gfx-draw"],
                                        Path("/bin/true"), support.scratch(self),
                                        {"translator": None}, engine_prep)
        self.assertIn("submissions or draw counts", str(bad_counts.exception))

        # Incremental replay modes require a derived program artifact (E1-R14).
        metal_host = support.host(self, "metal")
        tiny_dir = support.prepared(self, support.FIXTURES / "tiny-gl")
        for mode in ("incremental-draw", "incremental-omit"):
            refused = subprocess.run(
                [str(metal_host), "--input", str(tiny_dir),
                 "--out", str(support.scratch(self)), "--mode", mode],
                capture_output=True, text=True)
            self.assertEqual(refused.returncode, 2, refused.stderr)

        # Incremental omit rejects uncompleted buffer or nonzero draw count.
        out = support.scratch(self)
        input_dir = qualify.canonical_input(
            support.FIXTURES / "tiny-gl", out,
            qualify.sha256_file(support.FIXTURES / "tiny-gl/workload.json"))
        for bad_gpu in (
            {"mode": "incremental-omit", "prepared": True,
             "completed": False, "submissions": 1, "encoded_draws": 0},
            {"mode": "incremental-omit", "prepared": True,
             "completed": True, "submissions": 1, "encoded_draws": 1},
        ):
            with mock.patch.object(worker, "run",
                                   return_value=subprocess.CompletedProcess([], 0, "", "")), \
                    mock.patch.object(qualify, "native_status", return_value={
                        "execution": "completed", "gpu": bad_gpu}):
                with self.assertRaises(qualify.QualificationProblem):
                    qualify.execute_metal(
                        {"architecture": "arm64"}, Path("/bin/true"),
                        support.scratch(self), {}, support.FIXTURES / "tiny-gl",
                        ["incremental-omit"], input_dir)
