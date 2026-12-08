"""E.3a live-Metal controls: the native host exercises the shim, live adapter
and pure-C++ init seam without launching EU4; the process-owner tests cover
the Metal admission paths reachable without a launch. The monitoring and
settlement lifecycle is shared with the GL capture path whose tests live in
tests/test_capture.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import support
from tools import capture, original_process
from tools.evidence import sha256_bytes, sha256_file

HOST_CONTROLS = ("seed_lifetime", "nil_layer", "fallback_gpu_payload_and_reuse",
                 "initialization_and_poisoned_headers", "partial_failure_and_retry",
                 "unsupported_state_refusal", "settings_walk",
                 "site_table_and_guards", "patch_transaction")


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
            "        CGLCreateContext(pf, NULL, &ctx) == kCGLNoError && ctx) {\n"
            "      CGLSetCurrentContext(ctx);\n"
            "    }\n"
            "    puts(\"BEFORE\"); fflush(stdout);\n"
            "    (void)glGetString(0x1f02);\n"
            "    puts(\"AFTER\");\n"
            "  }\n  return 42;\n}\n")
        subprocess.run(["clang", "-DGL_SILENCE_DEPRECATION", "-arch", "x86_64",
                        str(src), "-o", str(exe), "-framework", "OpenGL"], check=True)

        base = subprocess.run([str(exe)],
                              env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1"},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(base.returncode, 42)
        self.assertEqual(base.stdout, "BEFORE\nAFTER\n")

        trapped = subprocess.run(
            [str(exe)],
            env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1",
                 "DYLD_INSERT_LIBRARIES": str(dylib)},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(trapped.returncode, 0, trapped.stdout + trapped.stderr)
        self.assertEqual(trapped.stdout, "BEFORE\n")

        cfg, rep = scratch / "req.json", scratch / "rep.json"
        exe_sha, lib_sha = sha256_file(exe), sha256_file(dylib)
        cfg.write_text(json.dumps({
            "schema": "eu4-metal-live/v1",
            "report_path": str(rep),
            "executable_sha256": exe_sha,
            "library_sha256": lib_sha,
        }))
        rejected = subprocess.run(
            [str(exe)],
            env={"PATH": "/usr/bin:/bin", "DYLD_INSERT_LIBRARIES": str(dylib),
                 "EU4_METAL_LIVE_CONFIG": str(cfg)},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(rejected.returncode, 1)
        self.assertEqual(rejected.stdout, "")
        report = json.loads(rep.read_text())
        self.assertEqual(report["schema"], "eu4-metal-live-report/v1")
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["boundary_kind"], "shim_failed")
        self.assertEqual(report["request_sha256"], sha256_file(cfg))
        self.assertEqual(report["executable_sha256"], exe_sha)
        self.assertEqual(report["library_sha256"], lib_sha)
        self.assertFalse(report["executable_identity_verified"])

        # Mismatched request executable hash still reports actual measured executable digest.
        rep2 = scratch / "rep2.json"
        cfg.write_text(json.dumps({
            "schema": "eu4-metal-live/v1",
            "report_path": str(rep2),
            "executable_sha256": "0" * 64,
            "library_sha256": lib_sha,
        }))
        mismatch = subprocess.run(
            [str(exe)],
            env={"PATH": "/usr/bin:/bin", "DYLD_INSERT_LIBRARIES": str(dylib),
                 "EU4_METAL_LIVE_CONFIG": str(cfg)},
            capture_output=True, text=True, timeout=30)
        self.assertEqual(mismatch.returncode, 1)
        rep2_doc = json.loads(rep2.read_text())
        self.assertEqual(rep2_doc["boundary_kind"], "shim_failed")
        self.assertEqual(rep2_doc["executable_sha256"], exe_sha)
        self.assertIn("executable_identity_mismatch", mismatch.stderr)

    def test_metal_config_contract(self):
        prepared = {"executable": {"sha256": "exe-sha"},
                    "library": {"sha256": "lib-sha"}}
        config = original_process._metal_live_config(Path("/tmp/report.json"),
                                                     prepared)
        self.assertEqual(config, {
            "schema": "eu4-metal-live/v1",
            "report_path": "/tmp/report.json",
            "executable_sha256": "exe-sha",
            "library_sha256": "lib-sha",
        })

    def _run_metal_mock(self, scenario: str, report_payload: dict | None,
                        *, placed: bool, loaded: bool, cancelled: bool = False) -> dict:
        scratch = support.scratch(self, prefix=f"metal-mock-{scenario}-").resolve()
        exe, lib, place, iso, probe = (scratch / n for n in ("eu4", "lib.dylib", "place.dylib", "iso.dylib", "probe"))
        for p in (exe, lib, place, iso, probe):
            p.write_bytes(p.name.encode())
        target = scratch / "target.json"
        exe_sha, lib_sha = sha256_file(exe), sha256_file(lib)
        target.write_text(json.dumps({"sha256": exe_sha}))
        out = scratch / "out"
        out.mkdir()
        settings = scratch / "settings.txt"
        settings.write_bytes(b"orig")
        prepared = {"executable": {"path": str(exe), "sha256": exe_sha},
                    "library": {"path": str(lib), "sha256": lib_sha}}
        display = {
            "window_probe": str(probe), "window_probe_sha256": sha256_file(probe),
            "placement_library": str(place), "placement_library_sha256": sha256_file(place),
            "isolation_library": str(iso), "isolation_library_sha256": sha256_file(iso),
            "window_pos": "0,0", "window_size": "800x600",
            "id": 1, "origin": "0,0", "size": "1920x1080",
        }
        request = {"executable_sha256": exe_sha, "display": display,
                   "environment": {"DYLD_INSERT_LIBRARIES": str(place)},
                   "settings_path": str(settings)}
        class FakeGame:
            pid = 51515
            def __init__(self):
                self.polls = 0
                self.code = None
                if report_payload is not None:
                    payload = dict(report_payload)
                    payload.setdefault("request_sha256", sha256_file(out / "metal-live-config.json"))
                    payload.setdefault("executable_sha256", exe_sha)
                    payload.setdefault("library_sha256", lib_sha)
                    (out / "milestone-report.json").write_text(json.dumps(payload))
            def poll(self):
                self.polls += 1
                if scenario in ("pre_window_stop", "external_after_init", "bad_hash") and self.polls >= 3:
                    return 2 if scenario == "pre_window_stop" else 0
                return self.code
            def terminate(self):
                self.code = -15
            def wait(self, timeout=None):
                return self.code or 0

        def fake_run(cmd, **_kwargs):
            if cmd[0] == "/usr/sbin/lsof":
                if not loaded:
                    return SimpleNamespace(stdout=f"n{place}\n")
                return SimpleNamespace(stdout=f"n{lib}\nn{place}\nn{iso}\n")
            if placed:
                return SimpleNamespace(stdout=json.dumps({
                    "ok": True, "window_count": 1,
                    "checks": {"foreground": True, "display": True,
                               "containment": True, "one_window": True}}))
            return SimpleNamespace(stdout=json.dumps({
                "ok": False, "window_count": 0,
                "checks": {"foreground": True, "display": True}}))

        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(original_process.subprocess, "Popen",
                                side_effect=lambda *a, **kw: FakeGame()),
              mock.patch.object(original_process.process, "run", side_effect=fake_run),
              mock.patch.object(original_process.time, "sleep")):
            receipt = original_process.run_metal_live(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"},
                cancelled=(lambda: True) if cancelled else None)
        self.assertEqual(receipt["request_sha256"], sha256_file(out / "metal-live-config.json"))
        return receipt

    def test_metal_settlement_distinguishes_diagnostic_and_acceptance(self):
        # E3-11/E3-12: pre-window diagnostic stop settles cleanly without ok=True.
        pre = self._run_metal_mock("pre_window_stop", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "executable_identity_verified": True, "status": "stopped",
            "init_succeeded": False, "handoff_verified": False,
            "boundary_kind": "gl_trap", "boundary": "glGetString",
            "phase": "before_init", "gl_trap_count": 1, "pre_init_guard_count": 0,
        }, placed=False, loaded=True)
        self.assertTrue(pre["protocol_completed"])
        self.assertTrue(pre["cleanup"]["reaped"])
        self.assertEqual(pre["protocol_outcome"], "pre_window_diagnostic_stop")
        self.assertFalse(pre["accepted"])
        self.assertFalse(pre["ok"])

        # E3-12/E3-13: bad schema or executable hash never completes protocol.
        bad = self._run_metal_mock("bad_hash", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "executable_sha256": "wrong", "status": "shutdown",
            "init_succeeded": True, "handoff_verified": True,
            "executable_identity_verified": True, "shutdown_completed": True,
            "gl_trap_count": 0, "pre_init_guard_count": 0,
        }, placed=True, loaded=True)
        self.assertFalse(bad["protocol_completed"])
        self.assertFalse(bad["ok"])
        bad_req = self._run_metal_mock("bad_hash", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "request_sha256": "0" * 64, "status": "shutdown",
            "init_succeeded": True, "handoff_verified": True,
            "executable_identity_verified": True, "shutdown_completed": True,
            "gl_trap_count": 0, "pre_init_guard_count": 0,
        }, placed=True, loaded=True)
        self.assertFalse(bad_req["protocol_completed"])
        self.assertFalse(bad_req["ok"])

        # E3-12: external exit after valid init retains nonterminal report and passes.
        ext = self._run_metal_mock("external_after_init", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "executable_identity_verified": True, "status": "initialized",
            "init_succeeded": True, "handoff_verified": True,
            "gl_trap_count": 0, "pre_init_guard_count": 0,
        }, placed=True, loaded=True)
        self.assertEqual(ext["protocol_outcome"], "external_after_init")
        self.assertTrue(ext["init_ok"])
        self.assertEqual(ext["report"]["status"], "initialized")
        self.assertTrue(ext["accepted"])
        self.assertTrue(ext["ok"])

        # E3-12: accepted continuation guard and clean shutdown both accept cleanly.
        cont = self._run_metal_mock("cont", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "executable_identity_verified": True, "status": "stopped",
            "init_succeeded": True, "handoff_verified": True,
            "boundary_kind": "continuation_guard", "boundary": "_GfxCreateVertexBuffer",
            "phase": "after_init", "gl_trap_count": 0, "pre_init_guard_count": 0,
        }, placed=True, loaded=True)
        self.assertEqual(cont["protocol_outcome"], "accepted_continuation")
        self.assertTrue(cont["accepted"])
        self.assertTrue(cont["ok"])

        shut = self._run_metal_mock("shut", {
            "schema": "eu4-metal-live-report/v1", "pid": 51515,
            "executable_identity_verified": True, "status": "shutdown",
            "init_succeeded": True, "handoff_verified": True,
            "shutdown_entered": True, "shutdown_completed": True,
            "gl_trap_count": 0, "pre_init_guard_count": 0,
        }, placed=True, loaded=True)
        self.assertEqual(shut["protocol_outcome"], "shutdown")
        self.assertTrue(shut["accepted"])
        self.assertTrue(shut["ok"])

    def test_metal_live_requires_fresh_directory(self):
        directory = support.scratch(self, prefix="metal-live-")
        (directory / "stale.json").write_text("{}")
        with self.assertRaisesRegex(original_process.LaunchError, "fresh empty"):
            original_process.run_metal_live(
                {}, {}, directory, executable=Path("/bin/ls"),
                library=Path("/bin/ls"), duration=30, lease_fds=(1,),
                display_env={"EU4_DISPLAY_MODE": "background"})

    def test_metal_live_requires_bounded_session(self):
        directory = support.scratch(self, prefix="metal-live-")
        with self.assertRaisesRegex(original_process.LaunchError,
                                    "bounded background"):
            original_process.run_metal_live(
                {}, {"display": {}}, directory, executable=Path("/bin/ls"),
                library=Path("/bin/ls"), duration=30, lease_fds=(),
                display_env={"EU4_DISPLAY_MODE": "background"})

    def test_metal_live_verifies_identities(self):
        scratch = support.scratch(self, prefix="metal-live-id-")
        executable = scratch / "executable"
        executable.write_bytes(b"executable")
        library = scratch / "library"
        library.write_bytes(b"library")
        directory = support.scratch(self, prefix="metal-live-out-")
        prepared = {"executable": {"path": str(executable), "sha256": "wrong"},
                    "library": {"path": str(library), "sha256": "wrong"}}
        request = {"executable_sha256": "wrong", "display": {},
                   "environment": {},
                   "settings_path": str(scratch / "settings.txt")}
        with self.assertRaisesRegex(original_process.LaunchError,
                                    "metal live request executable identity changed"):
            original_process.run_metal_live(
                prepared, request, directory, executable=executable,
                library=library, duration=30, lease_fds=(1,),
                display_env={"EU4_DISPLAY_MODE": "background"})

    def test_capture_metal_acquire_handoff(self):
        """E3-22: maintained tools.capture prepare --metal / _acquire entrypoint."""
        scratch = support.scratch(self, prefix="metal-acquire-").resolve()
        exe, lib = scratch / "eu4", scratch / "libeu4-metal-live.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        target_file = scratch / "target.json"
        target_file.write_text(json.dumps({"sha256": sha256_file(exe), "default_executable": str(exe)}))
        req_dir = scratch / "req"
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        self.assertEqual(req["mode"], "metal-live-e3a")

        primary, alternate = scratch / "primary", scratch / "alternate"
        primary.write_bytes(b"settings")
        alternate.write_bytes(b"original")
        display = mock.Mock()
        display.find_display.return_value = SimpleNamespace(
            main=False, hidpi=False, width=1920, height=1200, pixel_width=1920, pixel_height=1200,
            name="EU4 Test", display_id=8, origin_x=1728, origin_y=0)
        display.launch_environment.return_value = {"SDL_VIDEO_WINDOW_POS": "1755,27", "EU4_DISPLAY_MODE": "background"}
        display.prepare_windowed_settings.return_value = dict(path=str(primary), original_sha256=sha256_bytes(b"settings"))
        display.restore_settings.return_value = {"restored": True}
        display.DisplayError = RuntimeError
        lease = mock.MagicMock()
        lease.__enter__.return_value = lease
        lease.child_fds.return_value = (1,)
        automation = SimpleNamespace(
            gfx_display=display, campaign_guard=SimpleNamespace(CampaignRefusal=RuntimeError),
            launch_lease=SimpleNamespace(acquire=mock.Mock(return_value=lease), LeaseError=RuntimeError))
        operator = dict(
            procedure=str(scratch), deadline=time.time() + 100, limit=30,
            files=dict(exe=[str(exe), sha256_file(exe)], library=[str(lib), sha256_file(lib)],
                       placement=[str(lib), sha256_file(lib)], isolate=[str(lib), sha256_file(lib)],
                       window_probe=[str(lib), sha256_file(lib)]))
        (scratch / "research").mkdir()
        fake_launch = {"ok": True, "protocol_outcome": "shutdown", "failure": None,
                       "cleanup": {"started": True, "terminated": True, "reaped": True}}
        with (mock.patch.object(sys, "path", sys.path.copy()),
              mock.patch.dict(sys.modules, {"automation": automation}),
              mock.patch.object(capture, "TARGET_PATH", target_file),
              mock.patch.object(capture, "evidence_root", return_value=scratch),
              mock.patch.object(original_process, "TARGET", target_file),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", alternate),
              mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
              mock.patch.object(original_process, "run_metal_live", return_value=fake_launch) as runner):
            res = capture._acquire(req_dir, operator)
        self.assertTrue(res["ok"])
        self.assertEqual(res["protocol_outcome"], "shutdown")
        runner.assert_called_once()
        restored = json.loads((Path(res["acquisition"]).parent / "display-restoration.json").read_text())
        self.assertTrue(restored["restored"])


if __name__ == "__main__":
    unittest.main()