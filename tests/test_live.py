"""E.3a exclusive-Metal controls covering host invariants, x86-64 interpose
traps, semantic stop dispositions, process-owner settlement, and cold verify."""

from __future__ import annotations

import json
from pathlib import Path
import signal
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import support
from tools import capture, original_process
from tools.evidence import sha256_file

HOST_CONTROLS = ("seed_lifetime", "nil_layer", "fallback_gpu_payload_and_reuse",
                 "initialization_and_poisoned_headers", "partial_failure_and_retry",
                 "unsupported_state_refusal", "settings_walk",
                 "site_table_and_guards", "patch_transaction")


def _clean_report(**overrides) -> dict:
    doc = {
        "schema": "eu4-metal-live-report/v1", "pid": 51515,
        "executable_identity_verified": True, "status": "stopped",
        "init_attempted": True, "init_succeeded": True, "handoff_verified": True,
        "context_active": True, "shutdown_entered": False, "shutdown_completed": False,
        "phase": "after_init", "boundary_kind": "expected_unsupported_engine_boundary",
        "boundary_disposition": "expected_unsupported_engine_boundary",
        "boundary": "_GfxCreateVertexBuffer",
        "gl_trap_count": 0, "prohibited_gl_count": 0,
        "invariant_failure_count": 0, "premature_stop_count": 0,
    }
    doc.update(overrides)
    return doc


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

    def test_gl_interpose_and_identity_gate_x86_64(self):
        dylib = support.build("arm64") / "libeu4-metal-live.dylib"
        if not dylib.is_file():
            self.skipTest(f"live dylib is not built: {dylib}")
        scratch = support.scratch(self, prefix="live-interpose-")
        src, exe = scratch / "gl_probe.c", scratch / "gl_probe"
        src.write_text(
            "#include <stdio.h>\n#include <stdlib.h>\n"
            "#include <OpenGL/OpenGL.h>\n#include <OpenGL/gl.h>\n"
            "int main(void) {\n"
            "  if (getenv(\"EU4_CALL_GL\")) {\n"
            "    CGLPixelFormatAttribute a[] = {kCGLPFARendererID, (CGLPixelFormatAttribute)0x20400, 0};\n"
            "    CGLPixelFormatObj pf = NULL; GLint np = 0; CGLContextObj ctx = NULL;\n"
            "    if (CGLChoosePixelFormat(a, &pf, &np) == kCGLNoError && pf &&\n"
            "        CGLCreateContext(pf, NULL, &ctx) == kCGLNoError && ctx) CGLSetCurrentContext(ctx);\n"
            "    puts(\"BEFORE\"); fflush(stdout);\n"
            "    (void)glGetString(0x1f02);\n"
            "    puts(\"AFTER\");\n"
            "  }\n  return 42;\n}\n")
        subprocess.run(["clang", "-DGL_SILENCE_DEPRECATION", "-arch", "x86_64",
                        str(src), "-o", str(exe), "-framework", "OpenGL"], check=True)

        base = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1"},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((base.returncode, base.stdout), (42, "BEFORE\nAFTER\n"))

        trapped = subprocess.run(
            [str(exe)], env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1",
                             "DYLD_INSERT_LIBRARIES": str(dylib)},
            capture_output=True, text=True, timeout=30)
        self.assertEqual((trapped.returncode, trapped.stdout), (0, "BEFORE\n"), trapped.stderr)

        cfg, rep = scratch / "req.json", scratch / "rep.json"
        exe_sha, lib_sha = sha256_file(exe), sha256_file(dylib)
        for rep_path, expect_exe, msg_frag in (
                (rep, exe_sha, ""),
                (scratch / "rep2.json", "0" * 64, "executable_identity_mismatch")):
            cfg.write_text(json.dumps({
                "schema": "eu4-metal-live/v1", "report_path": str(rep_path),
                "executable_sha256": expect_exe, "library_sha256": lib_sha}))
            rejected = subprocess.run(
                [str(exe)], env={"PATH": "/usr/bin:/bin", "DYLD_INSERT_LIBRARIES": str(dylib),
                                 "EU4_METAL_LIVE_CONFIG": str(cfg)},
                capture_output=True, text=True, timeout=30)
            self.assertEqual(rejected.returncode, 1)
            doc = json.loads(rep_path.read_text())
            self.assertEqual((doc["schema"], doc["status"], doc["boundary_kind"]),
                             ("eu4-metal-live-report/v1", "failed", "shim_failed"))
            self.assertEqual((doc["executable_sha256"], doc["library_sha256"]), (exe_sha, lib_sha))
            self.assertFalse(doc["executable_identity_verified"])
            if msg_frag:
                self.assertIn(msg_frag, rejected.stderr)

    def test_metal_config_and_request_contracts(self):
        scratch = support.scratch(self, prefix="metal-req-").resolve()
        exe, lib = scratch / "eu4", scratch / "lib.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        self.assertEqual(
            original_process._metal_live_config(Path("/tmp/r.json"), {
                "executable": {"sha256": "e"}, "library": {"sha256": "l"}}),
            {"schema": "eu4-metal-live/v1", "report_path": "/tmp/r.json",
             "executable_sha256": "e", "library_sha256": "l"})

        req_dir = scratch / "req"
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        self.assertEqual(req["mode"], "metal-live")
        self.assertEqual(req["selection"], {"initialization_only": True})
        with self.assertRaisesRegex(capture.CaptureError, "no GL selectors"):
            capture.prepare(scratch / "bad-sel", executable=exe, library=lib, metal=True, mode=4)
        with self.assertRaisesRegex(capture.CaptureError, "not runtime_environment"):
            capture.runtime_environment(req_dir)
        with self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
            capture.stage_evidence(req_dir, scratch / "stage", name="metal-bad",
                                   acquisition_revision="a" * 40)
        problems: list[str] = []
        capture._verify_request(dict(req, mode="metal-live-e3a"), problems, False)
        self.assertIn("mode is not supported", " ".join(problems))

    def _run_metal_mock(self, name: str, payload: dict | None, *, placed: bool = True,
                        loaded: bool = True, cancelled: bool = False,
                        exit_on_start: int | None = None, exit_after_polls: int | None = None,
                        exit_code: int = 0, expire_deadline: bool = False):
        scratch = support.scratch(self, prefix=f"metal-mock-{name}-").resolve()
        exe, lib, place, iso, target, out, _settings, prepared, request = (
            support.mock_process_fixture(scratch, library_name="lib.dylib"))
        prepared.update({"format": 1, "mode": "metal-live",
                         "selection": {"initialization_only": True}})
        exe_sha, lib_sha = prepared["executable"]["sha256"], prepared["library"]["sha256"]
        clock = [0.0]

        class FakeGame:
            pid = 51515
            def __init__(self):
                self.polls = 0
                self.code = None
                if payload is not None:
                    doc = dict(payload)
                    doc.setdefault("request_sha256", sha256_file(out / "metal-live-config.json"))
                    doc.setdefault("executable_sha256", exe_sha)
                    doc.setdefault("library_sha256", lib_sha)
                    (out / "milestone-report.json").write_text(json.dumps(doc))
            def poll(self):
                self.polls += 1
                if exit_on_start is not None:
                    return exit_on_start
                if exit_after_polls is not None and self.polls >= exit_after_polls:
                    return exit_code
                if expire_deadline and self.polls >= 2:
                    clock[0] = 25.0
                return self.code
            def terminate(self):
                self.code = -signal.SIGTERM
            def wait(self, timeout=None):
                return self.code or 0

        fake_run = support.fake_process_run(lib, place, iso, placed=placed, loaded=loaded)
        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(capture, "TARGET_PATH", target),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=lambda *a, **kw: FakeGame()),
              mock.patch.object(original_process.process, "run", side_effect=fake_run),
              mock.patch.object(original_process.time, "monotonic", side_effect=lambda: clock[0]),
              mock.patch.object(original_process.time, "sleep")):
            receipt = original_process.run_metal_live(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"},
                cancelled=(lambda: True) if cancelled else None)
            cold = capture.verify(out)
        self.assertEqual(receipt["request_sha256"], sha256_file(out / "request.json"))
        self.assertEqual(receipt["config_sha256"], sha256_file(out / "metal-live-config.json"))
        self.assertEqual(cold["ok"], receipt["ok"], (name, cold, receipt))
        self.assertEqual(cold["protocol_outcome"], receipt["protocol_outcome"], (name, cold, receipt))
        return out, exe, receipt

    def test_metal_settlement_and_cold_verify(self):
        cases = [
            ("pre_window_stop", _clean_report(
                status="stopped", init_succeeded=False, handoff_verified=False,
                context_active=False, phase="before_init",
                boundary_kind="gl_trap", boundary="glGetString", gl_trap_count=1),
             dict(placed=False, exit_after_polls=2, exit_code=2),
             False, "pre_window_diagnostic_stop", True),
            ("bad_exe_hash", _clean_report(executable_sha256="wrong", status="shutdown",
                                           context_active=False, shutdown_entered=True, shutdown_completed=True),
             dict(exit_after_polls=2), False, "missing_report", False),
            ("bad_req_hash", _clean_report(request_sha256="0" * 64, status="shutdown",
                                           context_active=False, shutdown_entered=True, shutdown_completed=True),
             dict(exit_after_polls=2), False, "missing_report", False),
            ("unexpected_exit", _clean_report(status="initialized"),
             dict(exit_after_polls=2, exit_code=0), False, "unexpected_exit", False),
            ("crash_sigsegv", None,
             dict(exit_on_start=-signal.SIGSEGV), False, "crash", False),
            ("post_init_gl_guard", _clean_report(
                boundary_kind="prohibited_gl_dependency", boundary="_SDL_GL_SwapWindow_REAL",
                prohibited_gl_count=1),
             {}, False, "prohibited_gl_dependency", True),
            ("post_init_gl_trap", _clean_report(
                boundary_kind="gl_trap", boundary="glClear", gl_trap_count=1),
             {}, False, "prohibited_gl_dependency", True),
            ("engine_invariant_failure", _clean_report(
                boundary_kind="engine_invariant_failure", boundary="_GfxShutdown",
                invariant_failure_count=1),
             {}, False, "engine_invariant_failure", True),
            ("premature_stop", _clean_report(
                init_succeeded=False, handoff_verified=False, context_active=False,
                phase="before_init", boundary_kind="premature_stop", premature_stop_count=1),
             {}, False, "premature_stop", True),
            ("cancelled", _clean_report(status="initialized"),
             dict(cancelled=True), False, "cancelled", False),
            ("accepted_continuation", _clean_report(),
             {}, True, "accepted_continuation", True),
            ("accepted_bounded_init", _clean_report(status="initialized"),
             dict(expire_deadline=True), True, "accepted_bounded_init", False),
            ("accepted_shutdown", _clean_report(
                status="shutdown", context_active=False,
                shutdown_entered=True, shutdown_completed=True,
                boundary_kind=None, boundary_disposition=None, boundary=None),
             {}, True, "accepted_shutdown", True),
        ]
        last_valid = None
        for name, payload, kw, want_ok, want_outcome, want_done in cases:
            with self.subTest(case=name):
                out, exe, receipt = self._run_metal_mock(name, payload, **kw)
                self.assertEqual(receipt["ok"], want_ok)
                self.assertEqual(receipt["protocol_outcome"], want_outcome)
                self.assertEqual(receipt["protocol_completed"], want_done)
                if name == "crash_sigsegv":
                    self.assertEqual(receipt["cleanup"]["signal"], signal.SIGSEGV)
                    self.assertFalse(receipt["cleanup"]["terminated_by_owner"])
                if name == "accepted_bounded_init":
                    self.assertTrue(receipt["cleanup"]["terminated_by_owner"])
                if want_ok:
                    last_valid = (out, exe)

        # Cold tampering & restoration refusals on an accepted artifact directory.
        valid_out, valid_exe = last_valid
        with mock.patch.object(capture, "TARGET_PATH", valid_out.parent / "target.json"):
            self.assertTrue(capture.verify(valid_out, current=True)["ok"])
            valid_exe.write_bytes(b"tampered")
            self.assertFalse(capture.verify(valid_out, current=True)["ok"])
            (valid_out / "display-restoration.json").write_text(json.dumps({"restored": False}))
            self.assertFalse(capture.verify(valid_out)["ok"])
            (valid_out / "display-restoration.json").unlink()
            receipt_doc = json.loads((valid_out / "launch-receipt.json").read_text())
            receipt_doc["config_sha256"] = "0" * 64
            (valid_out / "launch-receipt.json").write_text(json.dumps(receipt_doc))
            self.assertFalse(capture.verify(valid_out)["ok"])

        # Post-exit probe race (window_count=0 after game exited) preserves last placed probe,
        # whereas window disappearance while still running fails isolation.
        for exited in (True, False):
            with self.subTest(post_exit_race=exited):
                scratch = support.scratch(self, prefix=f"probe-race-{exited}-").resolve()
                exe, lib, place, iso, target, out, _st, prepared, request = (
                    support.mock_process_fixture(scratch, library_name="lib.dylib"))
                prepared.update({"format": 1, "mode": "metal-live",
                                 "selection": {"initialization_only": True}})
                state = {"calls": 0, "code": None}

                class RaceGame:
                    pid = 51515
                    def poll(self):
                        return state["code"]
                    def terminate(self):
                        state["code"] = -signal.SIGTERM
                    def wait(self, timeout=None):
                        return state["code"] or 0

                def race_run(cmd, **_kw):
                    if cmd[0] == "/usr/sbin/lsof":
                        return SimpleNamespace(stdout=f"n{lib}\nn{place}\nn{iso}\n")
                    state["calls"] += 1
                    if state["calls"] == 1:
                        return SimpleNamespace(stdout=json.dumps({
                            "ok": True, "pid": 51515, "window_count": 1,
                            "checks": {"foreground": True, "display": True,
                                       "containment": True, "one_window": True}}))
                    doc = _clean_report(
                        request_sha256=sha256_file(out / "metal-live-config.json"),
                        executable_sha256=prepared["executable"]["sha256"],
                        library_sha256=prepared["library"]["sha256"])
                    (out / "milestone-report.json").write_text(json.dumps(doc))
                    if exited:
                        state["code"] = 0
                    return SimpleNamespace(stdout=json.dumps({
                        "ok": False, "pid": 51515, "window_count": 0,
                        "checks": {"foreground": True, "display": True}}))

                with (mock.patch.object(original_process, "TARGET", target),
                      mock.patch.object(capture, "TARGET_PATH", target),
                      mock.patch.object(original_process.subprocess, "Popen", return_value=RaceGame()),
                      mock.patch.object(original_process.process, "run", side_effect=race_run),
                      mock.patch.object(original_process.time, "sleep")):
                    receipt = original_process.run_metal_live(
                        prepared, request, out, executable=exe, library=lib, duration=30,
                        lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"})
                    cold = capture.verify(out)
                self.assertEqual((receipt["ok"], cold["ok"]), (exited, exited))
                self.assertEqual(len(receipt["window_probes"]), 1 if exited else 2)

    def test_metal_live_preconditions_and_acquire_authorization(self):
        directory = support.scratch(self, prefix="metal-live-")
        (directory / "stale.json").write_text("{}")
        with self.assertRaisesRegex(original_process.LaunchError, "fresh"):
            original_process.run_metal_live(
                {}, {}, directory, executable=Path("/bin/ls"),
                library=Path("/bin/ls"), duration=30, lease_fds=(1,),
                display_env={"EU4_DISPLAY_MODE": "background"})

        empty_dir = support.scratch(self, prefix="metal-live-empty-")
        with self.assertRaisesRegex(original_process.LaunchError, "bounded background"):
            original_process.run_metal_live(
                {}, {"display": {}}, empty_dir, executable=Path("/bin/ls"),
                library=Path("/bin/ls"), duration=30, lease_fds=(),
                display_env={"EU4_DISPLAY_MODE": "background"})

        scratch = support.scratch(self, prefix="metal-acquire-").resolve()
        exe, lib = scratch / "eu4", scratch / "libeu4-metal-live.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        req_dir = scratch / "req"
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        operator, target_file, _pri, _alt, _disp, lease, automation = (
            support.operator_fixture(scratch, req["executable"], req["library"]))
        bad_prepared = {"executable": {"path": str(exe), "sha256": "wrong"},
                        "library": {"path": str(lib), "sha256": "wrong"}}
        with self.assertRaisesRegex(original_process.LaunchError, "executable identity changed"):
            original_process.run_metal_live(
                bad_prepared, {"executable_sha256": "wrong", "display": {}, "environment": {},
                               "settings_path": str(scratch / "s.txt")},
                support.scratch(self, prefix="metal-bad-id-"), executable=exe,
                library=lib, duration=30, lease_fds=(1,),
                display_env={"EU4_DISPLAY_MODE": "background"})

        (scratch / "research").mkdir()
        with (mock.patch.object(sys, "path", sys.path.copy()),
              mock.patch.dict(sys.modules, {"automation": automation})):
            # GL operator binding without explicit metal-live mode must be refused before lease acquisition.
            with self.assertRaisesRegex(capture.CaptureError, "does not authorize metal-live"):
                capture._acquire(req_dir, operator)
            lease.__enter__.assert_not_called()

            operator["mode"] = "metal-live"

            def fake_run_metal(prepared, _lreq, raw, **_kw):
                cfg = original_process._metal_live_config(raw / "milestone-report.json", prepared)
                (raw / "metal-live-config.json").write_text(json.dumps(cfg))
                cfg_sha = sha256_file(raw / "metal-live-config.json")
                req_sha = sha256_file(raw / "request.json")
                report = _clean_report(
                    status="shutdown", context_active=False, shutdown_entered=True,
                    shutdown_completed=True, boundary_kind=None, boundary_disposition=None,
                    boundary=None, request_sha256=cfg_sha,
                    executable_sha256=prepared["executable"]["sha256"],
                    library_sha256=prepared["library"]["sha256"])
                (raw / "milestone-report.json").write_text(json.dumps(report))
                receipt = {
                    **prepared, "pid": 51515, "request_sha256": req_sha, "config_sha256": cfg_sha,
                    "loaded": True, "isolated": True, "observed": True, "failure": None,
                    "settings": {"restored": True},
                    "cleanup": {"started": True, "terminated": True, "reaped": True,
                                "terminated_by_owner": False, "exit_code": 0, "signal": None},
                    "window_probes": [{"pid": 51515, "window_count": 1, "ok": True,
                                       "checks": {"foreground": True, "display": True,
                                                  "containment": True, "one_window": True}}],
                    "report": report, "ok": True, "accepted": True,
                    "protocol_completed": True, "protocol_outcome": "accepted_shutdown", "problems": [],
                }
                (raw / "launch-receipt.json").write_text(json.dumps(receipt))
                return receipt

            with (mock.patch.object(capture, "TARGET_PATH", target_file),
                  mock.patch.object(capture, "evidence_root", return_value=scratch),
                  mock.patch.object(original_process, "TARGET", target_file),
                  mock.patch.object(original_process, "DEFAULT_SETTINGS", scratch / "alternate"),
                  mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
                  mock.patch.object(original_process, "run_metal_live", side_effect=fake_run_metal) as runner):
                res = capture._acquire(req_dir, operator)
            raw = Path(res["acquisition"])
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["protocol_outcome"], "accepted_shutdown")
            runner.assert_called_once()
            self.assertTrue((raw / "request.json").is_file())
            self.assertTrue(json.loads((raw / "display-restoration.json").read_text())["restored"])
            self.assertTrue(capture.verify(raw, current=True)["ok"])
            with self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
                capture.stage_evidence(raw, scratch / "stage-metal", name="metal-no",
                                       acquisition_revision="a" * 40)


if __name__ == "__main__":
    unittest.main()
