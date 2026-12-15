"""E.3a exclusive-Metal controls covering host invariants, x86-64 interpose
traps, semantic stop dispositions, process-owner settlement, and cold verify."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import support
from tools import candidate as artifacts
from tools import capture, original_process
from tools.evidence import EvidenceError, sha256_bytes, sha256_file

HOST_CONTROLS = ("adapter_and_fallback_lifecycle", "init_abi_witness_and_state_refusals",
                 "partial_failure_and_retry", "settings_walk",
                 "default_target_and_resource_registries",
                 "engine_resource_creation", "first_engine_clear_checkpoint",
                 "site_table_guards_and_hardening", "patch_transaction")


def _clean_report(**overrides) -> dict:
    status = overrides.get("status", "stopped")
    boundary = overrides.get("boundary", "_GfxBuildAndAddVertexShader")
    boundary_rva = overrides.get("boundary_rva", "0x15eb352")
    events = [
        {"kind": "shim_installed", "symbol": "eu4_metal_live", "rva": 0},
        {"kind": "window_created", "symbol": "_SDL_CreateWindow", "rva": 0x12cadf0},
        {"kind": "handoff_ok", "symbol": "_GfxInit", "rva": 0x15e8ea0},
        {"kind": "init_success", "symbol": "_GfxInit", "rva": 0x15e8ea0},
    ]
    if status == "stopped":
        rva_int = int(boundary_rva, 16) if isinstance(boundary_rva, str) else 0
        events.append({"kind": "expected_unsupported_engine_boundary", "symbol": boundary, "rva": rva_int})
    elif status == "shutdown":
        events.extend([
            {"kind": "shutdown_entered", "symbol": "_GfxShutdown", "rva": 0x15ea42c},
            {"kind": "shutdown_completed", "symbol": "_GfxShutdown", "rva": 0x15ea42c},
        ])
    doc = {
        "schema": "eu4-metal-live-report/v1", "pid": 51515,
        "executable_identity_verified": True, "status": status,
        "init_attempted": True, "init_succeeded": True, "handoff_verified": True,
        "context_active": True, "shutdown_entered": False, "shutdown_completed": False,
        "phase": "after_init", "boundary_kind": "expected_unsupported_engine_boundary",
        "boundary_disposition": "expected_unsupported_engine_boundary",
        "boundary": boundary, "boundary_rva": boundary_rva,
        "gl_trap_count": 0, "prohibited_gl_count": 0,
        "invariant_failure_count": 0, "premature_stop_count": 0,
        "terminal_failure": False,
        "events": events,
    }
    doc.update(overrides)
    return doc


def _restoration_doc(ok: bool = True, *, primary: bool = True, alternate: bool = True) -> str:
    return json.dumps({"restored": ok, "primary": {"restored": primary}, "alternate": {"restored": alternate}})


def _fake_metal_runner(prepared, _launch_request, raw, **_kwargs):
    """Write one identity-bound shutdown acquisition for mocked _acquire controls."""
    config = original_process._metal_live_config(raw / "milestone-report.json", prepared)
    (raw / "metal-live-config.json").write_text(json.dumps(config))
    config_sha = sha256_file(raw / "metal-live-config.json")
    request_sha = sha256_file(raw / "request.json")
    report = _clean_report(
        status="shutdown", context_active=False, shutdown_entered=True, shutdown_completed=True,
        boundary_kind=None, boundary_disposition=None, boundary=None, boundary_rva=None,
        request_sha256=config_sha, executable_sha256=prepared["executable"]["sha256"],
        library_sha256=prepared["library"]["sha256"])
    (raw / "milestone-report.json").write_text(json.dumps(report))
    receipt = {
        **prepared, "pid": 51515, "request_sha256": request_sha, "config_sha256": config_sha,
        "loaded": True, "isolated": True, "observed": True, "failure": None,
        "settings": {"restored": True}, "ok": True, "problems": [],
        "cleanup": {"started": True, "terminated": True, "reaped": True,
                    "terminated_by_owner": False, "exit_code": 0, "signal": None},
        "window_probes": [{"pid": 51515, "window_count": 1, "ok": True,
                           "checks": {"foreground": True, "display": True,
                                      "containment": True, "one_window": True}}],
    }
    (raw / "launch-receipt.json").write_text(json.dumps(receipt))
    return receipt


class LiveMetalTests(unittest.TestCase):
    def _assert_host_passes(self, cmd: list[str]) -> None:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for control in HOST_CONTROLS:
            self.assertIn(f"PASS {control}", result.stdout)
        self.assertIn("0 failures", result.stdout)

    def test_host_controls(self):
        host = support.build("arm64") / "eu4-live-host"
        if not host.is_file():
            self.skipTest(f"live host is not built: {host}")
        self._assert_host_passes([str(host)])
        x86_host = support.build("x86_64") / "eu4-live-host"
        if x86_host.is_file():
            self._assert_host_passes([str(x86_host)])

    def test_metal_shim_identity_and_trap_x86_64(self):
        dylib = capture.DEFAULT_METAL_LIBRARY
        if not dylib.is_file():
            self.skipTest(f"live dylib is not built: {dylib}")
        lib_sha = sha256_file(dylib)
        scratch = support.scratch(self, prefix="live-interpose-")
        src, exe = scratch / "probe.cpp", scratch / "probe"
        src.write_text(
            "#include <cstdio>\n#include <cstdlib>\n#include <OpenGL/OpenGL.h>\n"
            "#include <OpenGL/gl.h>\n"
            "int main(){if(std::getenv(\"EU4_CALL_GL\")){\n"
            "CGLPixelFormatAttribute a[]={kCGLPFARendererID,(CGLPixelFormatAttribute)0x20400,(CGLPixelFormatAttribute)0};\n"
            "CGLPixelFormatObj pf=nullptr;GLint np=0;CGLContextObj ctx=nullptr;\n"
            "if(CGLChoosePixelFormat(a,&pf,&np)==kCGLNoError&&pf&&CGLCreateContext(pf,nullptr,&ctx)==kCGLNoError&&ctx)CGLSetCurrentContext(ctx);\n"
            "std::puts(\"BEFORE\");std::fflush(stdout);(void)glGetString(0x1f02);std::puts(\"AFTER\");}\n"
            "return 42;}\n")
        subprocess.run(["clang++", "-DGL_SILENCE_DEPRECATION", "-arch", "x86_64",
                        "-I", str(support.REPO_ROOT / "renderer"),
                        str(src), "-o", str(exe), "-framework", "OpenGL"], check=True)
        base = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin",
                                               "EU4_CALL_GL": "1"},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((base.returncode, base.stdout), (42, "BEFORE\nAFTER\n"))
        trapped = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin",
                                                  "EU4_CALL_GL": "1",
                                                  "DYLD_INSERT_LIBRARIES": str(dylib)},
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual((trapped.returncode, trapped.stdout), (0, "BEFORE\n"),
                         trapped.stderr)
        cfg, report = scratch / "req.json", scratch / "rep.json"
        cfg.write_text(json.dumps({
            "schema": "eu4-metal-live/v1", "report_path": str(report),
            "executable_sha256": "0" * 64, "library_sha256": lib_sha}))
        rejected = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin",
                                                   "DYLD_INSERT_LIBRARIES": str(dylib),
                                                   "EU4_METAL_LIVE_CONFIG": str(cfg)},
                                  capture_output=True, text=True, timeout=30)
        self.assertEqual(rejected.returncode, 1)
        doc = json.loads(report.read_text())
        self.assertEqual((doc["status"], doc["boundary_kind"],
                          doc["executable_identity_verified"]),
                         ("failed", "shim_failed", False))

    def test_metal_config_and_request_contracts(self):
        scratch = support.scratch(self, prefix="metal-req-").resolve()
        exe, lib = scratch / "eu4", scratch / "lib.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        req = capture.prepare(scratch / "req", executable=exe, library=lib, metal=True)
        self.assertEqual((req["mode"], "selection" in req, "checkpoint" in req),
                         ("metal-live", False, False))
        with self.assertRaisesRegex(capture.CaptureError, "no GL selectors"):
            capture.prepare(scratch / "bad-sel", executable=exe, library=lib, metal=True, mode=4)

    def _run_metal_mock(self, name: str, payload: dict | None, *, placed: bool = True,
                        loaded: bool = True, cancelled: bool = False,
                        exit_on_start: int | None = None, exit_after_polls: int | None = None,
                        exit_code: int = 0, expire_deadline: bool = False):
        scratch = support.scratch(self, prefix=f"metal-mock-{name}-").resolve()
        exe, lib, place, iso, target, out, _settings, prepared, request = (
            support.mock_process_fixture(scratch, library_name="lib.dylib"))
        prepared.update({"format": 1, "mode": "metal-live"})
        exe_sha, lib_sha = prepared["executable"]["sha256"], prepared["library"]["sha256"]
        clock = [0.0]
        if exit_on_start is None and exit_after_polls is None and not expire_deadline and \
                payload is not None and payload.get("status") in ("stopped", "shutdown"):
            exit_after_polls = 2
        base_run = support.fake_process_run(lib, place, iso, placed=placed, loaded=loaded)

        def publish(doc):
            doc = dict(doc)
            doc.setdefault("request_sha256", sha256_file(out / "metal-live-config.json"))
            doc.setdefault("executable_sha256", exe_sha)
            doc.setdefault("library_sha256", lib_sha)
            (out / "milestone-report.json").write_text(json.dumps(doc))

        def on_init():
            if payload is not None:
                publish(payload)

        def on_poll(game):
            if exit_on_start is not None:
                return exit_on_start
            if exit_after_polls is not None and game.polls >= exit_after_polls:
                return exit_code
            if expire_deadline and game.polls >= 2:
                clock[0] = 25.0
            return game.code

        def spawn_game(*_a, **_kw):
            return support.FakeGame(51515, on_poll=on_poll, on_init=on_init)

        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(capture, "TARGET_PATH", target),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn_game),
              mock.patch.object(original_process.process, "run", side_effect=base_run),
              mock.patch.object(original_process.time, "monotonic", side_effect=lambda: clock[0]),
              mock.patch.object(original_process.time, "sleep")):
            receipt = original_process.run_metal_live(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"},
                cancelled=(lambda: True) if cancelled else None)
            (out / "display-restoration.json").write_text(_restoration_doc())
            cold = capture.verify(out)
        self.assertEqual((receipt["request_sha256"], receipt["config_sha256"]),
                         (sha256_file(out / "request.json"),
                          sha256_file(out / "metal-live-config.json")))
        self.assertEqual(receipt["ok"], cold["operational"]["ok"])
        self.assertEqual(receipt["scientific"]["status"], cold["scientific"]["status"])
        self.assertEqual(receipt["operational"]["process_outcome"],
                         cold["operational"]["process_outcome"])
        return out, exe, receipt, prepared

    def test_metal_operational_settlement_and_cold_verify(self):
        shutdown = dict(status="shutdown", context_active=False,
                        shutdown_entered=True, shutdown_completed=True,
                        boundary_kind=None, boundary_disposition=None,
                        boundary=None, boundary_rva=None)
        missing_counter = _clean_report(**shutdown)
        missing_counter.pop("gl_trap_count")
        contradictory = _clean_report(
            status="shutdown", context_active=False, shutdown_entered=True,
            shutdown_completed=False, boundary_kind=None, boundary_disposition=None,
            boundary=None, boundary_rva=None)
        cases = [
            ("shutdown", _clean_report(**shutdown), {}, True, True, "shutdown", "exited"),
            ("missing_counter", missing_counter, {}, True, False, "shutdown", "exited"),
            ("malformed_counter", _clean_report(**shutdown, prohibited_gl_count="0"),
             {}, True, False, "shutdown", "exited"),
            ("contradictory", contradictory, {}, True, False, "incomplete", "exited"),
            ("guard", _clean_report(), {}, True, False, "unsupported", "exited"),
            ("missing_report", None, dict(exit_after_polls=2), True, False,
             "missing_report", "exited"),
            ("bad_identity", _clean_report(executable_sha256="wrong", **shutdown),
             dict(exit_after_polls=2), False, False, "malformed_report", "exited"),
            ("unverified_identity", _clean_report(executable_identity_verified=False,
                                                  **shutdown),
             {}, False, False, "malformed_report", "exited"),
            ("crash", None, dict(exit_on_start=-signal.SIGSEGV), False, False,
             "missing_report", "crash"),
            ("unplaced", _clean_report(**shutdown), dict(placed=False, exit_after_polls=2),
             False, False, "shutdown", "exited"),
            ("prohibited_gl", _clean_report(prohibited_gl_count=1), {}, True, False,
             "unsupported", "exited"),
            ("deadline", _clean_report(status="initialized", boundary_kind=None,
                                       boundary_disposition=None, boundary=None,
                                       boundary_rva=None), dict(expire_deadline=True),
             True, False, "incomplete", "terminated"),
        ]
        for name, payload, kw, want_operational, want_ok, want_status, want_process in cases:
            with self.subTest(case=name):
                out, exe, receipt, _prepared = self._run_metal_mock(name, payload, **kw)
                self.assertEqual(receipt["ok"], want_operational)
                self.assertEqual(receipt["scientific"]["status"], want_status)
                self.assertEqual(receipt["operational"]["process_outcome"], want_process)
                if name == "crash":
                    self.assertEqual((receipt["cleanup"]["signal"],
                                      receipt["cleanup"]["terminated_by_owner"]),
                                     (signal.SIGSEGV, False))
                    self.assertTrue(receipt["cleanup"]["reaped"])
                if name == "unplaced":
                    self.assertFalse(receipt["operational"]["ok"])
                    self.assertTrue(receipt["scientific"]["status"] == "shutdown")
                self.assertTrue(capture.verify(out)["ok"] == want_ok)

        valid_out, valid_exe, valid_receipt, valid_prep = self._run_metal_mock(
            "valid", _clean_report(**shutdown), exit_after_polls=2)
        self.assertTrue(capture.verify(valid_out, current=True)["ok"])
        report_path = valid_out / "milestone-report.json"
        valid_report = json.loads(report_path.read_text())
        report_path.write_text("[]")
        malformed = capture.verify(valid_out)
        self.assertFalse(malformed["ok"])
        self.assertTrue(any("not an object" in problem
                            for problem in malformed["scientific"]["problems"]), malformed)
        report_path.write_text(json.dumps(valid_report))
        report = dict(valid_report, status="failed", boundary_kind="shim_failed",
                      init_succeeded=False)
        result = original_process.evaluate_metal_observation(
            valid_prep, valid_receipt, report)
        self.assertTrue(result["operational"]["ok"], result)
        self.assertTrue(result["scientific"]["diagnostics"], result)
        self.assertTrue(any("not an admitted observation state" in problem
                            for problem in result["scientific"]["problems"]), result)
        self.assertEqual(result["scientific"]["status"], "failed")
        self.assertFalse(result["ok"])

        for doc_str in (_restoration_doc(False), _restoration_doc(primary=False),
                        _restoration_doc(alternate=False)):
            restored = support.scratch(self)
            shutil.copytree(valid_out.parent, restored / "x")
            target = restored / "x" / valid_out.name
            (target / "display-restoration.json").write_text(doc_str)
            self.assertFalse(capture.verify(target, current=True)["ok"])
        (valid_out / "display-restoration.json").unlink()
        self.assertFalse(capture.verify(valid_out)["ok"])
        (valid_out / "display-restoration.json").write_text(_restoration_doc())

        with mock.patch.object(capture, "TARGET_PATH", valid_out.parent / "target.json"):
            valid_exe.write_bytes(b"tampered")
            self.assertFalse(capture.verify(valid_out, current=True)["ok"])
            (valid_out / "launch-receipt.json").write_text(
                json.dumps(dict(valid_receipt, config_sha256="0" * 64)))
            self.assertFalse(capture.verify(valid_out)["ok"])

        _, _, receipt, _ = self._run_metal_mock(
            "cancelled", _clean_report(status="initialized",
                                       boundary_kind=None, boundary_disposition=None,
                                       boundary=None, boundary_rva=None),
            cancelled=True)
        self.assertFalse(receipt["ok"])

    def test_metal_live_preconditions_and_acquire_authorization(self):
        directory = support.scratch(self, prefix="metal-live-")
        (directory / "stale.json").write_text("{}")
        with self.assertRaisesRegex(original_process.LaunchError, "fresh"):
            original_process.run_metal_live(
                {}, {}, directory, executable=Path("/bin/ls"), library=Path("/bin/ls"),
                duration=30, lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"})
        with self.assertRaisesRegex(original_process.LaunchError, "bounded background"):
            original_process.run_metal_live(
                {}, {"display": {}}, support.scratch(self, prefix="metal-live-empty-"),
                executable=Path("/bin/ls"), library=Path("/bin/ls"),
                duration=30, lease_fds=(), display_env={"EU4_DISPLAY_MODE": "background"})

        scratch = support.scratch(self, prefix="metal-acquire-",
                                  base=support.REPO_ROOT / ".build").resolve()
        exe, lib = scratch / "eu4", scratch / "libeu4-metal-live.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        req_dir, gl_dir = scratch / "req", scratch / "gl-req"
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        capture.prepare(gl_dir, executable=exe, library=lib, mode=4)
        operator, target_file, _pri, _alt, _disp, lease, automation = (
            support.operator_fixture(scratch, req["executable"], req["library"]))
        with self.assertRaisesRegex(original_process.LaunchError, "executable identity changed"):
            original_process.run_metal_live(
                {"executable": {"path": str(exe), "sha256": "w"},
                 "library": {"path": str(lib), "sha256": "w"}},
                {"executable_sha256": "w", "display": {}, "environment": {},
                 "settings_path": str(scratch / "s.txt")},
                support.scratch(self, prefix="metal-bad-id-"), executable=exe,
                library=lib, duration=30, lease_fds=(1,),
                display_env={"EU4_DISPLAY_MODE": "background"})

        (scratch / "research").mkdir()
        with (mock.patch.object(sys, "path", sys.path.copy()),
              mock.patch.dict(sys.modules, {"automation": automation})):
            with self.assertRaisesRegex(capture.CaptureError, "does not authorize metal-live"):
                capture._acquire(req_dir, operator)
            lease.__enter__.assert_not_called()

            operator["mode"] = "metal-live"
            with self.assertRaisesRegex(capture.CaptureError, "does not authorize GL capture"):
                capture._acquire(gl_dir, operator)

            association = scratch / "candidate/association"
            support.prepared_association(association, scratch / "research/association-observation",
                                         shared=True)
            prepared_request = scratch / "req-prepared"
            capture.prepare(prepared_request, executable=exe, library=lib, metal=True,
                            prepared_programs=association)
            shutil.copytree(association, scratch / "external-association")
            external_request = scratch / "req-external"
            capture.prepare(external_request, executable=exe, library=lib, metal=True,
                            prepared_programs=scratch / "external-association")

            with (mock.patch.object(capture, "TARGET_PATH", target_file),
                  mock.patch.object(artifacts, "evidence_root", return_value=scratch),
                  mock.patch.object(original_process, "TARGET", target_file),
                  mock.patch.object(original_process, "DEFAULT_SETTINGS", scratch / "alternate"),
                  mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
                  mock.patch.object(original_process, "run_metal_live",
                                    side_effect=_fake_metal_runner) as runner):
                with self.assertRaisesRegex(capture.CaptureError, "not authorized"):
                    capture._acquire(external_request, operator)
                res = capture._acquire(req_dir, operator)
                prepared_result = capture._acquire(prepared_request, operator)
            raw = Path(res["acquisition"])
            self.assertEqual((res["ok"], res["scientific"]["status"]), (True, "shutdown"))
            self.assertEqual(runner.call_count, 2)
            self.assertTrue(capture.verify(
                Path(prepared_result["acquisition"]), current=True)["ok"])
            self.assertTrue((raw / "request.json").is_file())
            self.assertTrue(json.loads((raw / "display-restoration.json").read_text())["restored"])
            self.assertTrue(capture.verify(raw, current=True)["ok"])
            with self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
                capture.stage_evidence(raw, scratch / "stage-metal", name="metal-no", acquisition_revision="a" * 40)


class CandidateMetalAdmissionTests(unittest.TestCase):
    """A1: evolving candidate artifacts are admitted as immutable per-run snapshots."""

    def test_evolving_candidates_are_admitted_as_retained_snapshots(self):
        scratch = support.scratch(self, prefix="metal-candidates-",
                                  base=support.REPO_ROOT / ".build").resolve()
        (scratch / "research").mkdir()
        candidate_workspace = scratch / "candidate"
        candidate_workspace.mkdir()
        subprocess.run(["/usr/bin/git", "-C", str(candidate_workspace), "init", "-q"], check=True)
        (candidate_workspace / ".gitignore").write_text(".build/\n")
        subprocess.run(["/usr/bin/git", "-C", str(candidate_workspace), "-c", "user.name=T",
                        "-c", "user.email=t@t", "add", ".gitignore"], check=True)
        subprocess.run(["/usr/bin/git", "-C", str(candidate_workspace), "-c", "user.name=T",
                        "-c", "user.email=t@t", "commit", "-qm", "start"], check=True)
        head = subprocess.check_output(["/usr/bin/git", "-C", str(candidate_workspace),
                                        "rev-parse", "HEAD"]).decode().strip()
        exe, gl = scratch / "eu4", scratch / "libeu4-gl-capture.dylib"
        exe.write_bytes(b"exe")
        gl.write_bytes(b"gl")
        build = scratch / "candidate/.build"
        output = build / "x86_64/libeu4-metal-live.dylib"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"candidate-a")
        request_dir = scratch / "req-a"
        request = capture.prepare(request_dir, executable=exe, library=output, metal=True)
        operator, target_file, _primary, _alternate, _display, _lease, automation = (
            support.operator_fixture(scratch, request["executable"],
                                     {"path": str(gl), "sha256": sha256_file(gl)}))
        operator.update(modes=["gl", "metal-live"],
                        candidate={"path": str(output.resolve()), "root": str(build.resolve()),
                                   "workspace": str(candidate_workspace.resolve())})

        def submit(name, path, digest):
            directory = scratch / name
            directory.mkdir()
            (directory / "request.json").write_text(json.dumps(
                {**request, "library": {"path": str(path), "sha256": digest}},
                indent=2, sort_keys=True) + "\n")
            return directory

        with (mock.patch.object(sys, "path", sys.path.copy()),
              mock.patch.dict(sys.modules, {"automation": automation}),
              mock.patch.object(capture, "TARGET_PATH", target_file),
              mock.patch.object(artifacts, "evidence_root", return_value=scratch),
              mock.patch.object(original_process, "TARGET", target_file),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", scratch / "alternate"),
              mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
              mock.patch.object(artifacts, "verify_dependencies"),
              mock.patch.object(original_process, "run_metal_live",
                                side_effect=_fake_metal_runner) as runner):
            first = capture._acquire(request_dir, operator)
            raw_a = Path(first["acquisition"])
            snapshot_a = raw_a.parent / "artifacts/libeu4-metal-live.dylib"
            effective_a = json.loads((raw_a / "request.json").read_text())
            self.assertEqual(effective_a["library"], {"path": str(snapshot_a),
                                                      "sha256": sha256_file(snapshot_a)})
            self.assertEqual(snapshot_a.read_bytes(), b"candidate-a")
            self.assertEqual((raw_a.parent / "submitted-request.json").read_bytes(),
                             (request_dir / "request.json").read_bytes())
            admission = json.loads((raw_a.parent / "artifact-admission.json").read_text())
            self.assertEqual(admission["evidence_class"], "candidate")
            self.assertEqual(admission["library"]["submitted_path"], str(output))
            self.assertEqual(admission["source"], {"workspace": str(candidate_workspace.resolve()),
                                                   "head": head, "worktree_dirty": False,
                                                   "build_association": "unverified"})
            self.assertEqual(admission["submitted_request_sha256"], sha256_file(request_dir / "request.json"))
            self.assertEqual(admission["effective_request_sha256"], sha256_file(raw_a / "request.json"))
            self.assertEqual(runner.call_args.kwargs["library"], snapshot_a)
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            output.write_bytes(b"candidate-b")
            request_b = scratch / "req-b"
            capture.prepare(request_b, executable=exe, library=output, metal=True)
            second = capture._acquire(request_b, operator)
            raw_b = Path(second["acquisition"])
            snapshot_b = raw_b.parent / "artifacts/libeu4-metal-live.dylib"
            self.assertNotEqual(sha256_file(snapshot_a), sha256_file(snapshot_b))
            self.assertEqual(snapshot_a.read_bytes(), b"candidate-a")
            self.assertEqual(snapshot_b.read_bytes(), b"candidate-b")
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])
            self.assertTrue(capture.verify(raw_b, current=True)["ok"])
            with self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
                capture.stage_evidence(raw_b, scratch / "stage-candidate",
                                       name="candidate", acquisition_revision="a" * 40)

            mutated = scratch / "mutated-a"
            shutil.copytree(raw_a.parent, mutated)
            (mutated / "submitted-request.json").write_bytes(
                (mutated / "submitted-request.json").read_bytes() + b" ")
            verdict = capture.verify(mutated / "metal-live")
            self.assertFalse(verdict["ok"])
            self.assertTrue(any("submitted request" in problem for problem in
                                verdict["operational"]["problems"] + verdict["scientific"]["problems"]))
            mutated = scratch / "mutated-admission"
            shutil.copytree(raw_a.parent, mutated)
            document = json.loads((mutated / "artifact-admission.json").read_text())
            document["effective_request_sha256"] = "0" * 64
            (mutated / "artifact-admission.json").write_text(json.dumps(document))
            verdict = capture.verify(mutated / "metal-live")
            self.assertFalse(verdict["ok"])
            self.assertTrue(any("effective request" in problem for problem in
                                verdict["operational"]["problems"] + verdict["scientific"]["problems"]))
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            gl_request = scratch / "req-misclassified"
            capture.prepare(gl_request, executable=exe, library=output, mode=4)
            with self.assertRaisesRegex(capture.CaptureError, "library"):
                capture._acquire(gl_request, operator)
            unknown = scratch / "req-unknown"
            unknown.mkdir()
            (unknown / "request.json").write_text(json.dumps(
                {**request, "mode": "g"}, indent=2, sort_keys=True) + "\n")
            with self.assertRaisesRegex(capture.CaptureError, "mode is not supported"):
                capture._acquire(unknown, operator)

            output.write_bytes(b"candidate-cancel")
            cancel_request = scratch / "req-cancel"
            capture.prepare(cancel_request, executable=exe, library=output, metal=True)
            real_copy = capture.shutil.copyfile
            settings_calls = _display.prepare_windowed_settings.call_count

            def cancel_copy(source, destination):
                os.kill(os.getpid(), signal.SIGTERM)
                return real_copy(source, destination)

            with mock.patch.object(capture.shutil, "copyfile", side_effect=cancel_copy):
                with self.assertRaisesRegex(capture.CaptureError,
                                            "closed during artifact preparation"):
                    capture._acquire(cancel_request, operator)
            self.assertEqual(_display.prepare_windowed_settings.call_count, settings_calls)
            self.assertEqual(runner.call_count, 2)

            orphan = scratch / "orphan-admission"
            shutil.copytree(raw_a.parent, orphan)
            orphan_request = json.loads((raw_a / "request.json").read_text())
            orphan_request["library"]["path"] = str(
                orphan / "artifacts/libeu4-metal-live.dylib")
            orphan_bytes = (json.dumps(orphan_request, indent=2, sort_keys=True) + "\n").encode()
            (orphan / "metal-live/request.json").write_bytes(orphan_bytes)
            (orphan / "artifact-admission.json").unlink()
            (orphan / "submitted-request.json").unlink()
            problems = []
            capture._verify_admission(orphan / "metal-live", orphan_request,
                                      sha256_bytes(orphan_bytes), problems)
            self.assertTrue(any("admission record is missing" in problem
                                for problem in problems))
            malformed = scratch / "req-array"
            malformed.mkdir()
            (malformed / "request.json").write_text("[]")
            with self.assertRaisesRegex(capture.CaptureError, "not an object"):
                capture._acquire(malformed, operator)
            output.write_bytes(b"candidate-copy-error")
            error_request = scratch / "req-copy-error"
            capture.prepare(error_request, executable=exe, library=output, metal=True)
            before = set((scratch / "research").iterdir())
            with mock.patch.object(capture.shutil, "copyfile",
                                   side_effect=OSError("copy failed")):
                with self.assertRaises(OSError):
                    capture._acquire(error_request, operator)
            self.assertEqual(set((scratch / "research").iterdir()), before)
            self.assertEqual(runner.call_count, 2)

            output.write_bytes(b"candidate-d")
            stale = scratch / "req-stale"
            capture.prepare(stale, executable=exe, library=output, metal=True)
            output.write_bytes(b"candidate-e")
            with self.assertRaisesRegex(capture.CaptureError, "does not match the submitted request"):
                capture._acquire(stale, operator)

            with self.assertRaisesRegex(capture.CaptureError, "does not authorize metal-live"):
                capture._acquire(request_dir, dict(operator, modes=["gl"]))
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            output.unlink()
            outside = scratch / "outside.dylib"
            outside.write_bytes(b"outside")
            output.symlink_to(outside)
            with self.assertRaisesRegex(capture.CaptureError, "not the authorized regular file"):
                capture._acquire(submit("req-link", output, sha256_file(outside)), operator)
            output.unlink()
            output.mkdir()
            with self.assertRaisesRegex(capture.CaptureError, "not the authorized regular file"):
                capture._acquire(submit("req-directory", output, "0" * 64), operator)
            output.rmdir()
            with self.assertRaisesRegex(capture.CaptureError, "unavailable"):
                capture._acquire(submit("req-missing", output, "0" * 64), operator)
            self.assertEqual(runner.call_count, 2)

            problems: list[str] = []
            capture._verify_installed(effective_a, problems)
            self.assertFalse(problems)
            snapshot_a.write_bytes(b"tampered")
            problems = []
            capture._verify_installed(effective_a, problems)
            self.assertIn("the installed library does not match its retained digest", problems)


    def test_candidate_dependency_policy(self):
        artifacts.dependency_closure(["/usr/lib/libSystem.B.dylib"])
        for dependency in ("/tmp/evil.dylib", "@rpath/evil.dylib"):
            with self.assertRaisesRegex(artifacts.Refused, "unadmitted executable dependency"):
                artifacts.dependency_closure([dependency])

    def test_dependency_inspection_fails_closed(self):
        snapshot = Path("/tmp/libeu4-metal-live.dylib")
        install = "file:\n@rpath/libeu4-metal-live.dylib\n"
        listing = ("file:\n@rpath/libeu4-metal-live.dylib (compatibility version 0.0.0)\n"
                   "/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\n")

        def result(command, code, output):
            return subprocess.CompletedProcess(command, code, output, "")

        def fake(command, **_):
            return result(command, 0, install if "-D" in command else listing)

        with mock.patch.object(artifacts.bounded_run, "run", side_effect=fake):
            artifacts.verify_dependencies(snapshot)
        for code, install_output, listing_output in (
                (1, install, listing),
                (0, "", listing),
                (0, install, "file:\n"),
                (0, install.replace("libeu4-metal-live", "other"), listing)):
            def bad(command, code=code, install_output=install_output,
                    listing_output=listing_output, **_):
                return result(command, code,
                              install_output if "-D" in command else listing_output)
            with mock.patch.object(artifacts.bounded_run, "run", side_effect=bad):
                with self.assertRaises(artifacts.Refused):
                    artifacts.verify_dependencies(snapshot)

    def test_research_destination_is_protected(self):
        scratch = support.scratch(self, prefix="metal-research-",
                                  base=support.REPO_ROOT / ".build").resolve()
        (scratch / "candidate/.build").mkdir(parents=True)
        (scratch / "real").mkdir()
        (scratch / "research").symlink_to(scratch / "real")
        with mock.patch.object(artifacts, "evidence_root", return_value=scratch):
            with self.assertRaisesRegex(artifacts.Refused, "retained research destination"):
                artifacts.retained_root("dsh-metal-", scratch / "candidate/.build")
        (scratch / "research").unlink()
        (scratch / "candidate/.build/research").mkdir()
        with mock.patch.object(artifacts, "evidence_root",
                               return_value=scratch / "candidate/.build"):
            with self.assertRaisesRegex(artifacts.Refused, "candidate-controlled"):
                artifacts.retained_root("dsh-metal-", scratch / "candidate/.build")

    def test_launch_rechecks_snapshot_identity(self):
        scratch = support.scratch(self, prefix="metal-identity-").resolve()
        exe, lib, _place, _iso, target, _out, _settings, prepared, request = (
            support.mock_process_fixture(scratch, library_name="libeu4-metal-live.dylib"))
        snapshot = scratch / "snapshot.dylib"
        shutil.copyfile(lib, snapshot)
        effective = {"executable": prepared["executable"],
                     "library": {"path": str(snapshot), "sha256": sha256_file(snapshot)}}
        with mock.patch.object(original_process, "TARGET", target):
            original_process._verify_identities(request, effective, exe, snapshot,
                                                request["display"], "metal live")
            snapshot.write_bytes(b"tampered")
            with self.assertRaisesRegex(original_process.LaunchError, "library identity changed"):
                original_process._verify_identities(request, effective, exe, snapshot,
                                                    request["display"], "metal live")

    def test_prepared_association_is_retained(self):
        scratch = support.scratch(self, prefix="metal-prepared-",
                                  base=support.REPO_ROOT / ".build").resolve()
        evidence = scratch / "evidence"
        observation = evidence / "research/observation"
        build = scratch / "candidate/.build"
        association_root = build / "association"
        support.prepared_association(association_root, observation, shared=True)
        program, msl = association_root / "program-0", b"// msl\n"
        association_sha = sha256_file(association_root / "association.json")
        exe = scratch / "eu4"
        exe.write_bytes(b"exe")
        output = build / "x86_64/libeu4-metal-live.dylib"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"lib")
        request_dir = scratch / "req"
        prepared = capture.prepare(request_dir, executable=exe, library=output, metal=True,
                                   prepared_programs=association_root)
        binding = {"path": str(output.resolve()), "root": str(build.resolve()),
                   "workspace": str((scratch / "candidate").resolve())}
        submitted = (request_dir / "request.json").read_bytes()
        association_bytes = (association_root / "association.json").read_bytes()
        (association_root / "association.json").write_bytes(association_bytes + b" ")
        with self.assertRaisesRegex(capture.CaptureError, "missing or differs"):
            capture._association_closure(association_root, association_sha)
        (association_root / "association.json").write_bytes(association_bytes)
        for label, mutate in (
                ("document", lambda r: (r / "program-0/program.json").write_bytes(
                    (r / "program-0/program.json").read_bytes() + b"\n")),
                ("stage", lambda r: (r / "program-0/shared.metal").write_bytes(b"// changed\n")),
                ("report", lambda r: (r / "association.json").write_text(json.dumps(
                    {**json.loads((r / "association.json").read_text()),
                     "observation": {"directory": str(r / "absent"),
                                     "report_sha256": "0" * 64}}))),
                ("synthetic", lambda r: (r / "association.json").write_text(json.dumps(
                    {**json.loads((r / "association.json").read_text()), "synthetic": True}))),
                ("artifact", lambda r: (r / "association.json").write_text(json.dumps(
                    {**json.loads((r / "association.json").read_text()),
                     "programs": [{**json.loads(
                         (r / "association.json").read_text())["programs"][0],
                         "artifact": "/tmp/program.json"}]}))),
                ("uniform", lambda r: (r / "association.json").write_text(json.dumps(
                    {**json.loads((r / "association.json").read_text()),
                     "programs": [{**json.loads(
                         (r / "association.json").read_text())["programs"][0],
                         "storage_uniform_bound": True}]})))):
            mutation = scratch / f"closure-{label}"
            shutil.copytree(association_root, mutation)
            mutate(mutation)
            with self.assertRaises(capture.CaptureError):
                capture._association_closure(mutation, sha256_file(mutation / "association.json"))
        root = scratch / "acquisition"
        root.mkdir()
        with (mock.patch.object(artifacts, "evidence_root", return_value=evidence),
              mock.patch.object(artifacts, "verify_dependencies")):
            effective, effective_bytes, admission = capture._candidate_snapshot(
                prepared, binding, submitted, root, "metal-live")
        retained = Path(effective["prepared_programs"]["directory"])
        self.assertEqual(effective["prepared_programs"]["association_sha256"], association_sha)
        self.assertEqual(admission["prepared_programs"], {
            "directory": str(retained), "association_sha256": association_sha, "reused": False})
        reused_root = evidence / "research/association-reused"
        shutil.copytree(association_root, reused_root)
        reused_request = scratch / "req-reused"
        reused = capture.prepare(reused_request, executable=exe, library=output, metal=True,
                                 prepared_programs=reused_root)
        reused_acquisition = scratch / "acquisition-reused"
        reused_acquisition.mkdir()
        with (mock.patch.object(artifacts, "evidence_root", return_value=evidence),
              mock.patch.object(artifacts, "verify_dependencies")):
            effective_reused, _bytes, admission_reused = capture._candidate_snapshot(
                reused, binding, (reused_request / "request.json").read_bytes(),
                reused_acquisition, "metal-live")
        self.assertEqual(admission_reused["prepared_programs"]["reused"], True)
        self.assertEqual(effective_reused["prepared_programs"]["directory"], str(reused_root))

        external_observation = scratch / "external-observation"
        external_observation.mkdir()
        (external_observation / "milestone-report.json").write_text("{}")
        external_association = build / "association-external"
        shutil.copytree(reused_root, external_association)
        document = json.loads((external_association / "association.json").read_text())
        document["observation"] = {
            "directory": str(external_observation),
            "report_sha256": sha256_file(external_observation / "milestone-report.json")}
        (external_association / "association.json").write_text(json.dumps(document))
        external_request = {
            **prepared, "prepared_programs": {
                "directory": str(external_association),
                "association_sha256": sha256_file(external_association / "association.json")}}
        with mock.patch.object(artifacts, "evidence_root", return_value=evidence):
            with self.assertRaisesRegex(capture.CaptureError, "not retained evidence"):
                capture._retain_prepared(external_request, binding, evidence, scratch / "external-acq")

        self.assertTrue((retained / "program-0/shared.metal").is_file())
        raw = root / "metal-live"
        raw.mkdir()
        (raw / "request.json").write_bytes(effective_bytes)
        (root / "submitted-request.json").write_bytes(submitted)
        (root / "artifact-admission.json").write_text(json.dumps(admission))
        problems = []
        capture._verify_admission(raw, effective, sha256_bytes(effective_bytes), problems)
        self.assertFalse(problems)
        changed = json.loads((root / "artifact-admission.json").read_text())
        changed["prepared_programs"]["association_sha256"] = "0" * 64
        (root / "artifact-admission.json").write_text(json.dumps(changed))
        problems = []
        capture._verify_admission(raw, effective, sha256_bytes(effective_bytes), problems)
        self.assertTrue(any("prepared association" in problem for problem in problems))
        linked = scratch / "linked-association"
        shutil.copytree(reused_root, linked)
        (linked / "outside").mkdir()
        (linked / "outside/msl").write_bytes(msl)
        (linked / "program-0/sub").symlink_to("../outside")
        linked_document = json.loads((linked / "program-0/program.json").read_text())
        linked_document["stages"]["vertex"]["source"] = "sub/msl"
        (linked / "program-0/program.json").write_text(json.dumps(linked_document))
        linked_association = json.loads((linked / "association.json").read_text())
        linked_association["programs"][0]["document_sha256"] = sha256_file(
            linked / "program-0/program.json")
        (linked / "association.json").write_text(json.dumps(linked_association))
        with self.assertRaisesRegex((capture.CaptureError, EvidenceError),
                                    "outside its directory"):
            capture._association_closure(
                linked, sha256_file(linked / "association.json"))

        (program / "shared.metal").write_bytes(b"mutated")
        with self.assertRaises(capture.CaptureError):
            capture._association_closure(association_root, association_sha)
        capture._association_closure(retained, association_sha)
        shutil.rmtree(association_root)
        capture._association_closure(retained, association_sha)
        problems = []
        capture._verify_request(effective, problems)
        self.assertFalse(problems)

        external = scratch / "external-association"
        shutil.copytree(reused_root, external)
        external_request = {
            **prepared, "prepared_programs": {
                "directory": str(external), "association_sha256": association_sha}}
        with mock.patch.object(artifacts, "evidence_root", return_value=evidence):
            with self.assertRaisesRegex(capture.CaptureError, "not authorized"):
                capture._retain_prepared(external_request, binding, evidence, scratch / "external-acq")


    def test_snapshot_layout_is_enforced(self):
        scratch = support.scratch(self, prefix="metal-layout-").resolve()
        root = scratch / "acquisition"
        (root / "metal-live").mkdir(parents=True)
        (root / "artifacts").mkdir()
        (root / "lib").mkdir()
        data = b"dylib"
        (root / "lib/libeu4-metal-live.dylib").write_bytes(data)
        digest = sha256_bytes(data)
        library = {"path": str(root / "lib/libeu4-metal-live.dylib"), "sha256": digest}
        request = {"format": 1, "mode": "metal-live",
                   "executable": {"path": "/exe", "sha256": "0" * 64},
                   "library": library}
        effective_bytes = (json.dumps(request, indent=2, sort_keys=True) + "\n").encode()
        (root / "metal-live/request.json").write_bytes(effective_bytes)
        submitted = {**request, "library": {
            "path": str(scratch / "build/libeu4-metal-live.dylib"), "sha256": digest}}
        submitted_bytes = (json.dumps(submitted, indent=2, sort_keys=True) + "\n").encode()
        (root / "submitted-request.json").write_bytes(submitted_bytes)
        admission = {
            "format": 1, "mode": "metal-live", "evidence_class": "candidate",
            "submitted_request_sha256": sha256_bytes(submitted_bytes),
            "effective_request_sha256": sha256_bytes(effective_bytes),
            "library": {"submitted_path": submitted["library"]["path"],
                        "snapshot_path": library["path"], "sha256": digest}}
        (root / "artifact-admission.json").write_text(json.dumps(admission))
        problems: list[str] = []
        capture._verify_admission(root / "metal-live", request,
                                  sha256_bytes(effective_bytes), problems)
        self.assertTrue(any("outside the acquisition artifacts" in problem
                            for problem in problems))


if __name__ == "__main__":
    unittest.main()
