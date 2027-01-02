"""E.3a exclusive-Metal controls covering host invariants, x86-64 interpose
traps, semantic stop dispositions, process-owner settlement, and cold verify."""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import signal
import stat
import struct
import subprocess
import sys
import unittest
import zipfile
from unittest import mock

from tests import support
from tests.test_capture import (acquisition_patches, acquisition_receipt,
                                assert_cancelled_restoration,
                                assert_refused as _refused, build_scratch, scratch_copy,
                                verify_problems)
from tools import candidate as artifacts, capture, live_session, original_process
from tools.compare import compare_observations, compare_pixels
from tools.evidence import EvidenceError, sha256_bytes, sha256_file

HOST_CONTROLS = ("adapter_and_fallback_lifecycle", "init_abi_witness_and_state_refusals",
                 "partial_failure_and_retry", "settings_walk",
                 "default_target_and_resource_registries",
                 "engine_resource_creation", "first_engine_clear_checkpoint",
                 "site_table_guards_and_hardening", "patch_transaction")


_clean_report = support.clean_metal_report
_restoration_doc = support.restoration_document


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
    report_bytes = json.dumps(report).encode()
    (raw / "milestone-report.json").write_bytes(report_bytes)
    receipt = acquisition_receipt(
        prepared, _launch_request["display"], request_sha256=request_sha,
        config_sha256=config_sha, metal_report_sha256=sha256_bytes(report_bytes),
        ok=True, problems=[])
    (raw / "launch-receipt.json").write_text(json.dumps(receipt))
    return receipt


def _update_json(path, **fields):
    path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))


@contextmanager
def _acquire_context(scratch, evidence, target, mocks, runner=_fake_metal_runner):
    live = mock.patch.object(original_process, "run_metal_live", side_effect=runner)
    with acquisition_patches(target, evidence, mocks.primary, mocks, live) as entered:
        yield entered[0]


class LiveMetalTests(unittest.TestCase):
    def _assert_host_passes(self, cmd: list[str], architecture: str, *, env=None) -> None:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120, env=env)
        code = result.returncode
        status = f"signal {-code}" if code < 0 else str(code)
        message = f"{architecture} host {cmd[0]} exited {status}\n{result.stdout}{result.stderr}"
        self.assertEqual(code, 0, message)
        for control in HOST_CONTROLS:
            self.assertIn(f"PASS {control}", result.stdout, message)
        self.assertIn("0 failures", result.stdout, message)

    def _host_controls(self, architecture: str) -> None:
        host = support.build(architecture) / "eu4-live-host"
        if not host.is_file():
            self.skipTest(f"{architecture} live host is not built: {host}")
        directory = support.scratch(self) / "acquired"
        self._assert_host_passes([str(host)], architecture,
                                 env={**os.environ, "EU4_TEST_LIVE_WORKLOAD_DIR": str(directory)})
        if architecture == "arm64":
            support.hosts(self)
            live = json.loads((directory / "observations.json").read_text())
            schedule = [(record["operation"], record["target"])
                        for record in live["observations"]]
            g_dir, _, gl = support.replay_run(self, "gl", directory, observations=schedule)
            program = support.translate(self, directory)
            m_dir, _, metal = support.replay_run(
                self, "metal", directory, program=program, observations=schedule)
            for label, out_dir, replay in (("gl", g_dir, gl), ("metal", m_dir, metal)):
                result = compare_observations(
                    live, replay, reference_dir=directory, candidate_dir=out_dir)
                self.assertEqual(result["status"], "exact", (label, result))
            result = compare_observations(gl, metal, reference_dir=g_dir, candidate_dir=m_dir)
            self.assertEqual(result["status"], "exact", result)

            # Every consequential staged operation must affect the captured
            # live observation. Removing it shifts later indices but must
            # produce a detectably different replay image.
            live_record = live["observations"][-1]
            live_image = (directory / live_record["file"]).read_bytes()

            def check_mutation(label, mutate, *, removed=None):
                scratch = support.scratch(self, prefix=f"live-mutate-{label}-") / "workload"
                shutil.copytree(directory, scratch)
                document = json.loads((scratch / "workload.json").read_text())
                mutate(document, scratch)
                support.write_workload(scratch, document)
                operation = live_record["operation"] - (1 if removed is not None and
                                                         removed <= live_record["operation"] else 0)
                target = live_record["target"]
                out, _, manifest = support.replay_run(
                    self, "gl", scratch, observations=[(operation, target)])
                replay = next(item for item in manifest["observations"]
                              if item["operation"] == operation)
                replay_image = (out / replay["file"]).read_bytes()
                comparison = compare_pixels(
                    live_image, replay_image, width=live_record["width"],
                    height=live_record["height"], reference_layout=live_record["layout"],
                    reference_origin=live_record["origin"],
                    actual_layout=replay["layout"], actual_origin=replay["origin"])
                self.assertFalse(comparison["exact"], (label, comparison))

            def replace_blob(document, root, resource_id, payload):
                record = next(item for item in document["resources"]
                              if item["id"] == resource_id)
                (root / record["blob"]).write_bytes(payload)
                record["bytes"] = len(payload)
                record["sha256"] = sha256_bytes(payload)

            def replace_update(label, resource_index, payload):
                def mutate(document, root):
                    identifier = document["operations"][resource_index]["data"]
                    replace_blob(document, root, identifier, payload)
                return mutate

            def remove_operation(index, *, resource=False, program=None):
                def mutate(document, root):
                    operation = document["operations"].pop(index)
                    if resource:
                        identifier = operation.get("data")
                        document["resources"] = [item for item in document["resources"]
                                                 if item["id"] != identifier]
                    if program is not None:
                        document["programs"] = [item for item in document["programs"]
                                                if item["id"] != program]
                return mutate

            check_mutation("texture-update",
                           replace_update("texture-update", 3, bytes(16)))
            changed = struct.pack("<12f", -1.0, 0.0, 1.0, 0.0, -1.0, 1.0,
                                  -1.0, 1.0, 1.0, 0.0, 1.0, 1.0)
            check_mutation("buffer-update",
                           replace_update("buffer-update", 4, changed))
            check_mutation("remove-texture-update",
                           remove_operation(3, resource=True), removed=3)
            check_mutation("remove-buffer-update",
                           remove_operation(4, resource=True), removed=4)
            check_mutation("remove-pattern-draw", remove_operation(6), removed=6)
            check_mutation("remove-oriented-draw",
                           remove_operation(8, program="program-1"), removed=8)
            check_mutation("remove-resolve", remove_operation(9), removed=9)
            check_mutation("remove-destination-draw", remove_operation(10), removed=10)

    def test_host_controls_arm64(self):
        self._host_controls("arm64")

    def test_host_controls_x86_64(self):
        self._host_controls("x86_64")

    def test_host_control_failure_reports_architecture(self):
        failed = subprocess.CompletedProcess(
            [], -11, "PASS default_target_and_resource_registries\n", "")
        with mock.patch.object(subprocess, "run", return_value=failed), \
                self.assertRaisesRegex(AssertionError,
                                       "x86_64 host /tmp/eu4-live-host exited signal 11"):
            self._assert_host_passes(["/tmp/eu4-live-host"], "x86_64")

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
        def run(env):
            return subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin", **env},
                                  capture_output=True, text=True, timeout=30)

        base = run({"EU4_CALL_GL": "1"})
        self.assertEqual((base.returncode, base.stdout), (42, "BEFORE\nAFTER\n"))
        trapped = run({"EU4_CALL_GL": "1", "DYLD_INSERT_LIBRARIES": str(dylib)})
        self.assertEqual((trapped.returncode, trapped.stdout), (0, "BEFORE\n"),
                         trapped.stderr)
        cfg, report = scratch / "req.json", scratch / "rep.json"
        cfg.write_text(json.dumps({
            "schema": "eu4-metal-live/v1", "report_path": str(report),
            "executable_sha256": "0" * 64, "library_sha256": lib_sha}))
        rejected = run({"DYLD_INSERT_LIBRARIES": str(dylib),
                        "EU4_METAL_LIVE_CONFIG": str(cfg)})
        self.assertEqual(rejected.returncode, 1)
        doc = json.loads(report.read_text())
        self.assertEqual((doc["status"], doc["boundary_kind"], doc["executable_identity_verified"]),
                         ("failed", "shim_failed", False))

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

        def on_init():
            if payload is not None:
                doc = dict(payload)
                doc.setdefault("request_sha256", sha256_file(out / "metal-live-config.json"))
                doc.setdefault("executable_sha256", exe_sha)
                doc.setdefault("library_sha256", lib_sha)
                (out / "milestone-report.json").write_text(json.dumps(doc))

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
              mock.patch.object(original_process.os, "kill", side_effect=support.fake_signal),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn_game),
              mock.patch.object(original_process.process, "run", side_effect=base_run),
              mock.patch.object(original_process.time, "monotonic", side_effect=lambda: clock[0]),
              mock.patch.object(original_process.time, "sleep")):
            receipt = original_process.run_metal_live(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), cancelled=(lambda: True) if cancelled else None)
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
        def shutdown_report(**overrides):
            return _clean_report(**{
                "status": "shutdown", "context_active": False,
                "shutdown_entered": True, "shutdown_completed": True,
                "boundary_kind": None, "boundary_disposition": None,
                "boundary": None, "boundary_rva": None, **overrides})

        def initialized_report(**overrides):
            return _clean_report(**{
                "status": "initialized", "boundary_kind": None,
                "boundary_disposition": None, "boundary": None, **overrides})

        missing_counter = shutdown_report()
        missing_counter.pop("gl_trap_count")
        malformed_status = _clean_report(status=["initialized"], boundary_kind=None, boundary_disposition=None, boundary=None)
        cases = [
            ("shutdown", shutdown_report(), {}, True, True, "shutdown", "exited"),
            ("missing_counter", missing_counter, {}, True, False, "shutdown", "exited"),
            ("malformed_counter", shutdown_report(prohibited_gl_count="0"),
             {}, True, False, "shutdown", "exited"),
            ("contradictory", shutdown_report(shutdown_completed=False),
             {}, True, False, "incomplete", "exited"),
            ("guard", _clean_report(), {}, True, False, "unsupported", "exited"),
            ("missing_report", None, dict(exit_after_polls=2), True, False,
             "missing_report", "exited"),
            ("bad_identity", shutdown_report(executable_sha256="wrong"),
             dict(exit_after_polls=2), False, False, "malformed_report", "exited"),
            ("wrong_pid", shutdown_report(pid=7), {}, False, False,
             "malformed_report", "exited"),
            ("unverified_identity", shutdown_report(executable_identity_verified=False),
             {}, False, False, "malformed_report", "exited"),
            ("crash", None, dict(exit_on_start=-signal.SIGSEGV), False, False,
             "missing_report", "crash"),
            ("unplaced", shutdown_report(), dict(placed=False, exit_after_polls=2),
             False, False, "shutdown", "exited"),
            ("prohibited_gl", _clean_report(prohibited_gl_count=1), {}, True, False,
             "unsupported", "exited"),
            ("deadline", initialized_report(boundary_rva=None),
             dict(expire_deadline=True), True, False, "incomplete", "terminated"),
            ("malformed_status", malformed_status, dict(exit_after_polls=2), True, False, "unknown", "exited"),
            ("initialized_shutdown_flags", initialized_report(
                shutdown_entered=None, shutdown_completed=None),
             dict(exit_after_polls=2), True, False, "incomplete", "exited"),
            ("stopped_shutdown_flags", _clean_report(shutdown_completed="false"), {}, True, False, "incomplete", "exited"),
            ("contradictory_guard", _clean_report(boundary_disposition="execution_failed"), {}, True, False, "incomplete", "exited"),
            ("initialized_execution_disposition", initialized_report(
                boundary_disposition="execution_failed", boundary_rva=None),
             dict(exit_after_polls=2), True, False, "incomplete", "exited"),
            ("shutdown_active_context", shutdown_report(context_active=True), {},
             True, False, "incomplete", "exited"),
            ("stopped_completed_shutdown", _clean_report(shutdown_entered=True,
                shutdown_completed=True), {}, True, False, "incomplete", "exited"),
        ]
        for name, payload, kw, want_operational, want_ok, want_status, want_process in cases:
            with self.subTest(case=name):
                out, exe, receipt, _prepared = self._run_metal_mock(name, payload, **kw)
                self.assertEqual((receipt["ok"], receipt["scientific"]["status"]),
                                 (want_operational, want_status))
                self.assertEqual(receipt["operational"]["process_outcome"], want_process)
                if name == "crash":
                    self.assertEqual((receipt["cleanup"]["signal"],
                                      receipt["cleanup"]["terminated_by_owner"]),
                                     (signal.SIGSEGV, False))
                    self.assertTrue(receipt["cleanup"]["reaped"])
                if name == "unplaced":
                    self.assertEqual((receipt["operational"]["ok"], receipt["scientific"]["status"]),
                                     (False, "shutdown"))
                self.assertTrue((out / "launch-receipt.json").is_file() and
                                capture.verify(out)["ok"] == want_ok)

        valid_out, valid_exe, valid_receipt, valid_prep = self._run_metal_mock(
            "valid", shutdown_report(), exit_after_polls=2)
        self.assertTrue(capture.verify(valid_out, current=True)["ok"])
        report_path = valid_out / "milestone-report.json"
        valid_report = json.loads(report_path.read_text())
        report_path.write_text("[]")
        malformed = capture.verify(valid_out)
        self.assertFalse(malformed["ok"])
        self.assertTrue(any("not an object" in problem
                            for problem in malformed["scientific"]["problems"]), malformed)
        report_path.write_text(json.dumps(valid_report))
        report_path.write_text(json.dumps(dict(valid_report, boundary_rva="0x1234")))
        self.assertFalse(capture.verify(valid_out)["ok"])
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

        for name, relative, content in (
                ("unrestored", "display-restoration.json", _restoration_doc(False)),
                ("primary", "display-restoration.json", _restoration_doc(primary=False)),
                ("primary-malformed", "display-restoration.json", json.dumps(
                    {"restored": True, "primary": "bad"})),
                ("receipt", "launch-receipt.json", "[]"),
                ("cleanup", "launch-receipt.json", json.dumps({**valid_receipt, "cleanup": "bad"})),
                ("observer", "request.json", json.dumps({**json.loads(
                    (valid_out / "request.json").read_text()), "observer": {}}))):
            target = scratch_copy(self, valid_out.parent, "x") / valid_out.name
            (target / relative).write_text(content)
            self.assertFalse(capture.verify(target, current=True)["ok"], name)
        (valid_out / "display-restoration.json").unlink()
        self.assertFalse(capture.verify(valid_out)["ok"])
        (valid_out / "display-restoration.json").write_text(_restoration_doc())

        with mock.patch.object(capture, "TARGET_PATH", valid_out.parent / "target.json"):
            valid_exe.write_bytes(b"tampered")
            self.assertFalse(capture.verify(valid_out, current=True)["ok"])
            (valid_out / "launch-receipt.json").write_text(
                json.dumps(dict(valid_receipt, config_sha256="0" * 64)))
            self.assertFalse(capture.verify(valid_out)["ok"])

        cancelled_out, _, receipt, _ = self._run_metal_mock(
            "cancelled", initialized_report(boundary_rva=None), cancelled=True)
        self.assertFalse(receipt["ok"])
        assert_cancelled_restoration(self, cancelled_out)

    def test_metal_live_preconditions_and_acquire_authorization(self):
        scratch = build_scratch(self, "metal-acquire-")
        exe, lib = scratch / "eu4", scratch / "libeu4-metal-live.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        stale = support.scratch(self, prefix="metal-live-")
        (stale / "stale.json").write_text("{}")
        for message, out, prepared, request, lease_fds in (
                ("fresh", stale, {}, {}, (1,)),
                ("bounded background", support.scratch(self, prefix="metal-live-empty-"),
                 {}, {"display": {}}, ()),
                ("executable identity changed",
                 support.scratch(self, prefix="metal-bad-id-"),
                 {"executable": {"path": str(exe), "sha256": "w"},
                  "library": {"path": str(lib), "sha256": "w"}},
                 {"executable_sha256": "w", "display": {},
                  "environment": {"EU4_DISPLAY_MODE": "background"}}, (1,))):
            with self.assertRaisesRegex(original_process.LaunchError, message):
                original_process.run_metal_live(
                    prepared, request, out, executable=exe, library=lib,
                    duration=30, lease_fds=lease_fds)
        req_dir, gl_dir = scratch / "req", scratch / "gl-req"
        candidate = scratch / "candidate"
        candidate.mkdir(exist_ok=True)
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        self.assertEqual((req["mode"], "selection" in req, "checkpoint" in req),
                         ("metal-live", False, False))
        direct = capture.prepare(scratch / "direct-sel", executable=exe, library=lib,
                                 metal=True, mode=4, first=0, count=3)
        self.assertEqual(direct["selection"], {"mode": 4, "first": 0, "count": 3})
        capture.prepare(gl_dir, executable=exe, library=lib, mode=4)
        operator, target_file, _pri, _disp, lease, mocks = (
            support.operator_fixture(scratch, req["executable"], req["library"]))

        (scratch / "research").mkdir()
        with _acquire_context(scratch, scratch, target_file, mocks) as runner:
            _refused(self, capture._acquire(req_dir, operator),
                     "does not authorize metal-live")
            lease.__enter__.assert_not_called()

            operator["mode"] = "metal-live"
            _refused(self, capture._acquire(gl_dir, operator),
                     "does not authorize GL capture")

            association = scratch / "candidate/association"
            support.prepared_association(association, scratch / "research/association-observation",
                                         shared=True)
            prepared_request = scratch / "req-prepared"
            with mock.patch.object(artifacts, "evidence_root", return_value=scratch), \
                    mock.patch.object(Path, "cwd", return_value=candidate):
                capture.prepare(prepared_request, executable=exe, library=lib, metal=True,
                                prepared_programs=association)
            shutil.copytree(association, scratch / "external-association")
            external_request = scratch / "req-external"
            shutil.copytree(prepared_request, external_request)
            request_path = external_request / "request.json"
            request_document = json.loads(request_path.read_text())
            request_document["prepared_programs"]["directory"] = str(
                scratch / "external-association")
            request_path.write_text(json.dumps(request_document))
            _refused(self, capture._acquire(external_request, operator),
                     "not authorized")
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
        scratch = build_scratch(self, "metal-candidates-")
        (scratch / "research").mkdir()
        candidate_workspace = scratch / "candidate"
        candidate_workspace.mkdir()
        (candidate_workspace / ".gitignore").write_text(".build/\n")
        git_bin = shutil.which("git") or "/usr/bin/git"
        for args in (["init", "-q"], ["-c", "user.name=T", "-c", "user.email=t@t",
                     "add", ".gitignore"], ["-c", "user.name=T", "-c", "user.email=t@t",
                     "commit", "-qm", "start"]):
            subprocess.run([git_bin, "-C", str(candidate_workspace), *args], check=True)
        head = subprocess.check_output([git_bin, "-C", str(candidate_workspace),
                                        "rev-parse", "HEAD"]).decode().strip()
        exe, gl = scratch / "eu4", scratch / "libeu4-gl-capture.dylib"
        exe.write_bytes(b"exe")
        gl.write_bytes(b"gl")
        build = scratch / "candidate/.build"
        output = build / "x86_64/libeu4-metal-live.dylib"
        output.parent.mkdir(parents=True)

        def prepare(name, data=None, **selectors):
            if data is not None:
                output.write_bytes(data)
            directory = scratch / name
            return directory, capture.prepare(
                directory, executable=exe, library=output, **{"metal": True, **selectors})

        request_dir, request = prepare("req-a", b"candidate-a")
        operator, target_file, primary, _display, _lease, mocks = (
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

        with _acquire_context(scratch, scratch, target_file, mocks) as runner:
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
                                                   "build_association": "unverified", "build_current": False})
            self.assertEqual(admission["submitted_request_sha256"], sha256_file(request_dir / "request.json"))
            self.assertEqual(admission["effective_request_sha256"], sha256_file(raw_a / "request.json"))
            self.assertEqual(runner.call_args.kwargs["library"], snapshot_a)
            (raw_a / "observation.json").write_text("{}")
            self.assertIsNone(capture.verify(raw_a)["references"]["observation"])
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            request_b, _ = prepare("req-b", b"candidate-b")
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

            for name, relative, mutate, phrase in (
                    ("mutated-a", "submitted-request.json",
                     lambda p: p.write_bytes(p.read_bytes() + b" "), "submitted request"),
                    ("mutated-admission", "artifact-admission.json",
                     lambda p: _update_json(p, effective_request_sha256="0" * 64),
                     "effective request")):
                mutated = scratch_copy(self, raw_a.parent, name, base=scratch)
                mutate(mutated / relative)
                verdict = capture.verify(mutated / "metal-live")
                self.assertFalse(verdict["ok"])
                self.assertTrue(any(phrase in problem for problem in
                    verdict["operational"]["problems"] + verdict["scientific"]["problems"]))
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            gl_request, _ = prepare("req-misclassified", metal=False, mode=4)
            _refused(self, capture._acquire(gl_request, operator), "library")
            unknown = scratch / "req-unknown"
            unknown.mkdir()
            (unknown / "request.json").write_text(json.dumps(
                {**request, "mode": "g"}, indent=2, sort_keys=True) + "\n")
            _refused(self, capture._acquire(unknown, operator),
                     "mode is not supported")

            cancel_request, _ = prepare("req-cancel", b"candidate-cancel")
            real_copy = capture.shutil.copyfile
            before_settings = primary.read_bytes()

            def cancel_copy(source, destination):
                os.kill(os.getpid(), signal.SIGTERM)
                return real_copy(source, destination)

            with mock.patch.object(capture.shutil, "copyfile", side_effect=cancel_copy):
                _refused(self, capture._acquire(cancel_request, operator),
                         "closed before preparation")
            self.assertEqual(primary.read_bytes(), before_settings)
            self.assertEqual(runner.call_count, 2)

            orphan = scratch_copy(self, raw_a.parent, "orphan-admission", base=scratch)
            orphan_request = json.loads((raw_a / "request.json").read_text())
            orphan_request["library"]["path"] = str(
                orphan / "artifacts/libeu4-metal-live.dylib")
            orphan_bytes = (json.dumps(orphan_request, indent=2, sort_keys=True) + "\n").encode()
            (orphan / "metal-live/request.json").write_bytes(orphan_bytes)
            (orphan / "artifact-admission.json").unlink()
            (orphan / "submitted-request.json").unlink()
            problems = verify_problems(capture._verify_admission, orphan / "metal-live",
                                       orphan_request, sha256_bytes(orphan_bytes))
            self.assertTrue(any("admission record is missing" in problem
                                for problem in problems))
            malformed = scratch / "req-array"
            malformed.mkdir()
            (malformed / "request.json").write_text("[]")
            _refused(self, capture._acquire(malformed, operator), "not an object")
            error_request, _ = prepare("req-copy-error", b"candidate-copy-error")
            before = set((scratch / "research").iterdir())
            with mock.patch.object(capture.shutil, "copyfile",
                                   side_effect=OSError("copy failed")):
                _refused(self, capture._acquire(error_request, operator), "copy failed")
            self.assertEqual(set((scratch / "research").iterdir()), before)
            self.assertEqual(runner.call_count, 2)

            stale, _ = prepare("req-stale", b"candidate-d")
            output.write_bytes(b"candidate-e")
            _refused(self, capture._acquire(stale, operator),
                     "does not match the submitted request")

            _refused(self, capture._acquire(request_dir, dict(operator, modes=["gl"])),
                     "does not authorize metal-live")
            self.assertTrue(capture.verify(raw_a, current=True)["ok"])

            output.unlink()
            outside = scratch / "outside.dylib"
            outside.write_bytes(b"outside")
            output.symlink_to(outside)
            _refused(self, capture._acquire(
                submit("req-link", output, sha256_file(outside)), operator),
                "not the authorized regular file")
            output.unlink()
            output.mkdir()
            _refused(self, capture._acquire(
                submit("req-directory", output, "0" * 64), operator),
                "not the authorized regular file")
            output.rmdir()
            _refused(self, capture._acquire(
                submit("req-missing", output, "0" * 64), operator), "unavailable")
            self.assertEqual(runner.call_count, 2)

            self.assertFalse(verify_problems(capture._verify_installed, effective_a))
            snapshot_a.write_bytes(b"tampered")
            self.assertIn("the installed library does not match its retained digest",
                          verify_problems(capture._verify_installed, effective_a))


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
        for dependency in ("/tmp/evil.dylib", "@rpath/evil.dylib"):
            with self.assertRaises(artifacts.Refused):
                artifacts.dependency_closure([dependency])

    def test_research_destination_is_protected(self):
        scratch = build_scratch(self, "metal-research-")
        (scratch / "candidate/.build").mkdir(parents=True)
        (scratch / "real").mkdir()
        (scratch / "research").symlink_to(scratch / "real")
        with (mock.patch.object(artifacts, "evidence_root", return_value=scratch),
              self.assertRaisesRegex(artifacts.Refused, "retained research destination")):
            artifacts.retained_root("dsh-metal-", scratch / "candidate/.build")
        (scratch / "research").unlink()
        (scratch / "candidate/.build/research").mkdir()
        with (mock.patch.object(artifacts, "evidence_root",
                                return_value=scratch / "candidate/.build"),
              self.assertRaisesRegex(artifacts.Refused, "candidate-controlled")):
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
        scratch = build_scratch(self, "metal-prepared-")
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
        prepare_context = (
            mock.patch.object(artifacts, "evidence_root", return_value=evidence),
            mock.patch.object(Path, "cwd", return_value=scratch / "candidate"))
        with prepare_context[0], prepare_context[1]:
            prepared = capture.prepare(request_dir, executable=exe, library=output,
                                       metal=True, prepared_programs=association_root)
        binding = {"path": str(output.resolve()), "root": str(build.resolve()),
                   "workspace": str((scratch / "candidate").resolve())}
        association_bytes = (association_root / "association.json").read_bytes()
        (association_root / "association.json").write_bytes(association_bytes + b" ")
        with self.assertRaisesRegex(capture.CaptureError, "missing or differs"):
            capture._association_closure(association_root, association_sha)
        (association_root / "association.json").write_bytes(association_bytes)
        for label, mutate in (
                ("document", lambda r: (r / "program-0/program.json").write_bytes(
                    (r / "program-0/program.json").read_bytes() + b"\n")),
                ("stage", lambda r: (r / "program-0/shared.metal").write_bytes(b"// changed\n")),
                ("report", lambda r: _update_json(r / "association.json", observation={
                    "directory": str(r / "absent"), "report_sha256": "0" * 64})),
                ("synthetic", lambda r: _update_json(r / "association.json", synthetic=True)),
                ("artifact", lambda r: _update_json(r / "association.json", programs=[{
                    **json.loads((r / "association.json").read_text())["programs"][0],
                    "artifact": "/tmp/program.json"}])),
                ("uniform", lambda r: _update_json(r / "association.json", programs=[{
                    **json.loads((r / "association.json").read_text())["programs"][0],
                    "storage_uniform_bound": True}]))):
            mutation = scratch_copy(self, association_root, f"closure-{label}", base=scratch)
            mutate(mutation)
            with self.assertRaises(capture.CaptureError):
                capture._association_closure(mutation, sha256_file(mutation / "association.json"))
        operator, target_file, _pri, _disp, _lease, mocks = (
            support.operator_fixture(scratch, prepared["executable"], prepared["library"]))
        operator.update(modes=["metal-live"], candidate=binding)
        with _acquire_context(scratch, evidence, target_file, mocks):
            result = capture._acquire(request_dir, operator)
        raw = Path(result["acquisition"])
        root = raw.parent
        effective_bytes = (raw / "request.json").read_bytes()
        effective = json.loads(effective_bytes)
        admission = json.loads((root / "artifact-admission.json").read_text())
        retained = Path(effective["prepared_programs"]["directory"])
        self.assertEqual(effective["prepared_programs"]["association_sha256"], association_sha)
        self.assertEqual(admission["prepared_programs"], {
            "directory": str(retained), "association_sha256": association_sha, "reused": False})
        reused_root = evidence / "research/association-reused"
        shutil.copytree(association_root, reused_root)
        reused_request = scratch / "req-reused"
        with mock.patch.object(artifacts, "evidence_root", return_value=evidence), \
                mock.patch.object(Path, "cwd", return_value=scratch / "candidate"):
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

        def retain_refused(association, message):
            request = {**prepared, "prepared_programs": {
                "directory": str(association),
                "association_sha256": sha256_file(association / "association.json")}}
            with (mock.patch.object(artifacts, "evidence_root", return_value=evidence),
                  self.assertRaisesRegex(capture.CaptureError, message)):
                capture._retain_prepared(request, binding, evidence, scratch / "external-acq")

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
        retain_refused(external_association, "not retained evidence")

        self.assertTrue((retained / "program-0/shared.metal").is_file())
        self.assertFalse(verify_problems(
            capture._verify_admission, raw, effective, sha256_bytes(effective_bytes)))
        changed = json.loads((root / "artifact-admission.json").read_text())
        changed["prepared_programs"]["association_sha256"] = "0" * 64
        (root / "artifact-admission.json").write_text(json.dumps(changed))
        problems = verify_problems(capture._verify_admission, raw, effective,
                                   sha256_bytes(effective_bytes))
        self.assertTrue(any("prepared association" in problem for problem in problems))
        linked = scratch_copy(self, reused_root, "linked-association", base=scratch)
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
        self.assertFalse(verify_problems(capture._verify_request, effective))

        external = scratch_copy(self, reused_root, "external-association", base=scratch)
        retain_refused(external, "not authorized")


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
        problems = verify_problems(capture._verify_admission, root / "metal-live", request,
                                   sha256_bytes(effective_bytes))
        self.assertTrue(any("outside the acquisition artifacts" in problem
                            for problem in problems))

    def test_direct_metal_capture_builds_request_and_enforces_boundaries(self):
        scratch = support.scratch(self, prefix="metal-direct-").resolve()
        workspace = scratch / "candidate"
        (workspace / ".build").mkdir(parents=True)
        lib = workspace / ".build/libeu4-metal-live.dylib"
        lib.write_bytes(b"metal-dylib")
        assoc = support.prepared_association(
            scratch / "evidence/research/e3b", scratch / "evidence/research/obs")
        operator = {
            "modes": ["gl", "metal-live"], "workspace": str(workspace),
            "candidate": {"path": str(lib), "root": str(workspace / ".build"), "workspace": str(workspace)},
            "files": {"exe": ["/exe", "e" * 64], "library": ["/obs", "o" * 64]},
        }
        seen = {}

        def fake_acquire(req_dir, op):
            seen["request"] = json.loads((req_dir / "request.json").read_text())
            seen["operator"] = op
            return {"ok": True, "mode": "metal-live", "operational": {"ok": True, "settled": True, "problems": []}}

        with (mock.patch.object(capture.artifacts, "evidence_root", return_value=scratch / "evidence"),
              mock.patch.object(capture, "_acquire", side_effect=fake_acquire)):
            res = capture._acquire_direct(operator, "metal-live", prepared_association="evidence:e3b")
            self.assertTrue(res["ok"])
            self.assertEqual((seen["request"]["mode"], seen["request"]["library"]["path"]), ("metal-live", str(lib)))
            self.assertEqual(seen["request"]["prepared_programs"]["directory"], str(assoc))
            bad_ref = capture._acquire_direct(operator, "metal-live", prepared_association="evidence:../outside")
            self.assertEqual((bad_ref["request_error"], bad_ref["operational"]["settled"]), (True, True))
        lib.unlink()
        missing = capture._acquire_direct(operator, "metal-live")
        self.assertEqual((missing["request_error"], missing["operational"]["settled"]), (True, True))
        denied = capture._acquire_direct({**operator, "modes": ["gl"]}, "metal-live")
        self.assertEqual((denied["request_error"], denied["operational"]["settled"]), (True, True))
        with mock.patch.object(capture, "_acquire", side_effect=fake_acquire):
            gl_res = capture._acquire_direct(operator, "gl", selection={"frames": 1, "skip_presentations": 300})
            self.assertTrue(gl_res["ok"])
            self.assertNotIn("mode", seen["request"])
            self.assertEqual(seen["request"]["library"], {"path": "/obs", "sha256": "o" * 64})
            self.assertEqual(seen["request"]["selection"], {"frames": 1, "skip_presentations": 300})
            hex_res = capture._acquire_direct(operator, "gl", selection={"caller_rva": "0xed7ba9", "submissions": 1})
            self.assertEqual((hex_res["ok"], seen["request"]["selection"]["caller_rva"]), (True, 0xed7ba9))
            for bad_sel in (["frames"], {"unknown": 1}, {"frames": 0}, {"frames": True},
                            {"skip_presentations": 1}, {"frames": 1, "submissions": 1}):
                bad = capture._acquire_direct(operator, "gl", selection=bad_sel)
                self.assertEqual((bad["request_error"], bad["operational"]["settled"]), (True, True), bad_sel)
        gl_denied = capture._acquire_direct({**operator, "modes": ["metal-live"]}, "gl")
        self.assertEqual((gl_denied["request_error"], gl_denied["operational"]["settled"]), (True, True))
        malformed = capture._acquire_direct({**operator, "files": {"exe": ["/exe", "e" * 64]}}, "gl")
        self.assertEqual((malformed.get("request_error"), malformed["operational"]["settled"]), (None, True))


class LiveLaunchEnvelopeTests(unittest.TestCase):
    """Host lease, display and settings contract without an external procedure."""

    def _hold(self, path, mode):
        code = ("import fcntl, os, sys, time; "
                "f = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600); "
                "fcntl.flock(f, getattr(fcntl, 'LOCK_' + sys.argv[2])); "
                "print('held', flush=True); time.sleep(60)")
        process = subprocess.Popen([sys.executable, "-c", code, str(path), mode],
                                   stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (process.kill(), process.wait(timeout=5), process.stdout.close()))
        self.assertEqual(process.stdout.readline().strip(), "held")
        return process

    def _lock(self, path, mode):
        code = ("import fcntl, os, sys; "
                "f = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600); "
                "fcntl.flock(f, getattr(fcntl, 'LOCK_' + sys.argv[2]) | fcntl.LOCK_NB)")
        return subprocess.run([sys.executable, "-c", code, str(path), mode],
                              timeout=5, stderr=subprocess.DEVNULL).returncode == 0

    @unittest.skipUnless(sys.platform == "darwin", "macOS process enumeration")
    def test_process_enumeration_identifies_the_current_python(self):
        entries = dict(live_session._process_executables())
        self.assertIn(os.getpid(), entries)
        self.assertIn(os.getpid(), live_session.manual_game_pids(Path(entries[os.getpid()])))
        with mock.patch.object(live_session.sys, "platform", "linux"):
            with self.assertRaisesRegex(live_session.SessionError,
                                        "process_enumeration_unavailable"):
                live_session.manual_game_pids("/eu4")

    def test_lease_mutual_exclusion_manual_game_and_inherited_descriptors(self):
        root = support.scratch(self, prefix="lease-").resolve()
        exe = root / "eu4"
        exe.write_bytes(b"exe")
        lease_dir, marker = root / "lease", root / "state/native-window.json"
        with (mock.patch.object(live_session, "DEFAULT_LEASE_DIR", lease_dir),
              mock.patch.object(live_session, "marker_path", return_value=marker)):
            path = live_session.lease_path(exe)
            identity = live_session.lease_identity(exe)
            key = f"{identity['device']}-{identity['inode']}-{identity['path']}"
            self.assertEqual(path.name, "eu4-eu4-" + hashlib.sha256(key.encode()).hexdigest()[:24]
                             + ".lease")
            def refused(message):
                with self.assertRaisesRegex(live_session.SessionError, message), \
                        live_session.acquire(exe):
                    pass

            old = self._hold(path, "EX")
            refused("busy")
            old.kill(); old.wait(timeout=5)
            with live_session.acquire(exe) as descriptors:
                child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                         pass_fds=descriptors)
                self.addCleanup(lambda: (child.kill(), child.wait(timeout=5)))
            self.assertFalse(self._lock(path, "EX"))
            self.assertFalse(self._lock(marker.with_suffix(".lock"), "EX"))
            refused("busy")
            child.kill(); child.wait(timeout=5)
            for pause in (marker, marker.with_name("active-campaign.json"),
                          lease_dir / "active-campaign.json"):
                pause.parent.mkdir(parents=True, exist_ok=True)
                pause.write_text("{}")
                refused("offline window")
                pause.unlink()
            offline = self._hold(marker.with_suffix(".lock"), "EX")
            refused("offline window")
            offline.kill(); offline.wait(timeout=5)
            with mock.patch.object(live_session, "_process_executables",
                                   return_value=[(4242, str(exe))]):
                refused("manual")
            with live_session.acquire(exe) as descriptors:
                self.assertEqual(len(descriptors), 2)

    def test_display_selection(self):
        root, operator, primary, mocks, prepared = self._bounded_fixture("display-")
        record = mocks.display.find_display.return_value
        mocks.display.find_display.side_effect = live_session.find_display
        no_mode = dict(mode_width=0, mode_height=0, pixel_width=0, pixel_height=0)
        cases = (
            ("qualified", [{}], None), ("recovered", [no_mode, {}], None),
            ("exhausted", [no_mode, {"valid": False}], "exhausted"),
            ("cancelled", [no_mode], "skipped"), ("deadline", [no_mode], "skipped"),
            ("probe-cancelled", [no_mode, {}], "Retry cancelled.*needs a new admitted run"),
            ("malformed", [{}], "probe_output"),
            ("identifier-failed", [], "betterdisplay_output.*Check BetterDisplay"),
            *(("contract", [change], "display_probe_contract") for change in (
                {"display_id": 7}, {"origin_x": float("nan")}, {"height": None})),
            *(("unsafe", [change], "display_unqualified") for change in (
                {"main": True, **no_mode}, {"hidpi": True, **no_mode}, {"main_display_id": 8},
                {"width": 3840}, {"mode_height": 1080}, {"pixel_height": 2400})),
        )
        for name, changes, error in cases:
            outputs = [mock.Mock(returncode=0, stdout=json.dumps(dict(record, **change)))
                       for change in changes]
            if name == "malformed":
                outputs[0].stdout = "{"
            if name == "probe-cancelled":
                outputs[-1] = SystemExit()
            state = {}
            cancelled = (mock.Mock(side_effect=[False] * len(changes) + [True])
                         if name in ("cancelled", "probe-cancelled") else lambda: False)
            with (self.subTest(case=name, changes=changes), support.patch_live(mocks),
                  mock.patch.object(live_session, "_identifier", return_value=8, side_effect=None if changes
                                    else live_session.SessionError("betterdisplay_output: unreadable identifier")) as identify,
                  mock.patch.object(live_session.process, "run", side_effect=outputs) as probe,
                  mock.patch.object(live_session.time, "monotonic",
                                    side_effect=lambda: 120 if name == "deadline" and probe.called else 100),
                  mock.patch.object(original_process, "prepare", return_value=prepared) as prepare,
                  mock.patch.object(original_process, "DEFAULT_SETTINGS", primary)):
                run = root / name
                envelope = live_session.bounded(operator, root=run, cancelled=cancelled, state=state)
                if error:
                    with self.assertRaisesRegex(live_session.SessionError, error), envelope:
                        self.fail("launch reached after a refused display")
                    prepare.assert_not_called()
                    self.assertFalse(state["settings_owned"])
                    self.assertTrue(live_session.session_settled(state))
                    result = live_session.display_result({"operational": {"ok": False}}, state)
                    self.assertEqual(result["operational"]["display_preflight"], state["display_preflight"])
                    self.assertEqual(len(result["operational"]["display_preflight"]), identify.call_count)
                    self.assertNotIn("notice", result)
                else:
                    with envelope as session, live_session.settings(session):
                        prepare.assert_called_once()
                    result = live_session.display_result({"operational": {"ok": True}}, state)
                    receipt = json.loads((run / "display-restoration.json").read_text())
                    if name == "recovered":
                        self.assertEqual(result["notice"].splitlines(), [
                            "Display preflight recovered on its only retry (display_mode_unavailable)."])
                        self.assertEqual(receipt["display_preflight"], state["display_preflight"])
                        self.assertEqual([a["observed"]["pixel_width"] for a in receipt["display_preflight"]], [0, 1920])
                        failed = live_session.display_result({"operational": {"ok": False}}, state)
                        self.assertEqual(failed["operational"]["display_preflight"], receipt["display_preflight"])
                    else:
                        self.assertNotIn("notice", result)
                        self.assertNotIn("display_preflight", receipt)
                self.assertEqual((identify.call_count, probe.call_count), (max(1, len(changes)), len(changes)))
                self.assertEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)

    def test_windowed_settings_parser_and_restoration_contract(self):
        root = support.scratch(self, prefix="settings-").resolve()
        user = root / "Europa Universalis IV"
        user.mkdir()
        settings = user / "settings.txt"
        inline = support.SETTINGS_ORIGINAL
        newline = (b"graphics=\n{\n    fullScreen=yes\n    borderless=no\n    size=\n    {\n"
                   b"        x=0\n        y=0\n    }\n}\nlanguage=english\nx=9\n"
                   b"autosave=\"MONTHLY\"\n")
        split = inline + b"outliner=\n{\n 2 3 4\n}\nlanguage=english\n"
        for index, original in enumerate((inline, newline, split)):
            with self.subTest(format=index):
                settings.write_bytes(original)
                record = live_session.prepare_windowed_settings(
                    user, run_dir=root / f"run-{index}")
                self.assertTrue(record["changed"])
                self.assertEqual(Path(record["backup"]).read_bytes(), original)
                self.assertIn(b"fullScreen=no", settings.read_bytes())
                self.assertIn(b"x=1728", settings.read_bytes())
                self.assertIn(b'autosave="NEVER"', settings.read_bytes())
                settings.write_bytes(settings.read_bytes().replace(
                    b"language=english", b"language=german"))
                restored = live_session.restore_settings(record)
                self.assertEqual((restored["reason"], restored["preserved_unrelated_changes"]),
                                 ("controlled_fields_restored", True))
                self.assertIn(b"fullScreen=yes", settings.read_bytes())
                self.assertIn(b"language=german", settings.read_bytes())
        self.assertIn(b"outliner=\n{\n 2 3 4\n}\n", settings.read_bytes())
        commented = (b"graphics={\r\n\tfullScreen = yes # keep\r\n"
                     b"\tborderless=no\r\n\tsize={\r\n"
                     b"\t\tx = 0\t# x\r\n\t\ty=0\r\n\t}\r\n}\r\nautosave=\"YEARLY\"\r\n")
        settings.write_bytes(commented)
        record = live_session.prepare_windowed_settings(user, run_dir=root / "comment-run")
        self.assertIn(b"fullScreen = no # keep\r\n", settings.read_bytes())
        self.assertIn(b"x = 1728\t# x\r\n", settings.read_bytes())
        self.assertTrue(live_session.restore_settings(record)["restored"])
        self.assertEqual(settings.read_bytes(), commented)
        settings.write_bytes(
            b"graphics={\r\n\tsize={\r\n\t\tx=1728\r\n\t\ty=1117\r\n\t}\r\n"
            b"\tmin_gui={\r\n\t\tx=1280\r\n\t\ty=720\r\n\t}\r\n\tfullScreen=no\r\n"
            b"\tborderless=yes\r\n}\r\noutliner={\r\n\t2 3 4 5 \r\n}\r\n"
            b"primary_mapmode_names={\r\n\t{ GFX_mapmode_terrain }\r\n}\r\nautosave=\"NEVER\"\r\n")
        self.assertTrue(live_session.restore_settings(record, game_normalized=True)["restored"])
        for line in (b"fullScreen=yes", b"borderless=no", b"x=0", b"y=0", b"x=1280", b"outliner={",
                     b'autosave="YEARLY"'):
            self.assertIn(line, settings.read_bytes())
        malformed = (
            ("missing", b"graphics={\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("nested", b"graphics={\n    size={\n        x=1\n        y=2\n        fullScreen=no\n    }\n}\n"),
            ("unbalanced", b"graphics={\n    fullScreen=yes\n    size={\n        x=1\n        y=2\n    }\n"),
            ("duplicate size", b"graphics={\n    fullScreen=yes\n    size={\n        x=1920\n    }\n    size={\n        y=1200\n    }\n}\n"),
            ("duplicate graphics", b"graphics={\n    fullScreen=yes\n}\ngraphics={\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("fullScreen block", b"graphics={\n    fullScreen={}\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("x block", b"graphics={\n    fullScreen=yes\n    size={\n        x={\n        }\n        y=2\n    }\n}\n"),
            ("size scalar", b"graphics={\n    fullScreen=yes\n    size=invalid\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("split controlled block", b"graphics={\n    fullScreen=yes\n    size={\n        x=\n        {\n        }\n        y=2\n    }\n}\n"),
            ("invalid borderless", b"graphics={\n    fullScreen=yes\n    borderless=maybe\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("duplicate fullScreen", b"graphics={\n    fullScreen=yes\n    fullScreen=no\n    borderless=no\n    size={\n        x=1\n        y=2\n    }\n}\n"),
            ("ambiguous braces", b"graphics={\n    fullScreen=yes\n    borderless=no\n    size={\n        x=1\n        y=2\n    }\n}\nother=}{\n"),
            ("hidden assignment", b"graphics={\n    fullScreen=yes\n    borderless=no\n    size={\n        x=1\n        y=2\n    }\n    shadows=no fullScreen=no\n}\n"),
        )
        for name, document in malformed:
            with self.subTest(malformed=name):
                document += b'autosave="NEVER"\n'
                settings.write_bytes(document)
                with self.assertRaisesRegex(live_session.SessionError, "settings_malformed"):
                    live_session.prepare_windowed_settings(user, run_dir=root / name)
                self.assertEqual(settings.read_bytes(), document)
        settings.unlink()
        with self.assertRaisesRegex(live_session.SessionError, "settings_missing"):
            live_session.require_settings(settings)

    def _bounded_fixture(self, prefix):
        root = support.scratch(self, prefix=prefix).resolve()
        exe, lib = root / "eu4", root / "lib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        records = {name: {"path": str(path), "sha256": sha256_file(path)}
                   for name, path in (("exe", exe), ("lib", lib))}
        operator, _target, primary, _display, _lease, mocks = (
            support.operator_fixture(root, records["exe"], records["lib"]))
        prepared = {"executable": str(exe), "display": {
            f"{role}_sha256": records["lib"]["sha256"] for role in
            ("placement_library", "isolation_library", "window_probe")}}
        return root, operator, primary, mocks, prepared

    def test_pinned_save_route_retains_identity_and_restores_user_data(self):
        root, operator, primary, mocks, prepared = self._bounded_fixture("scenario-")
        user = primary.parent
        (user / "save games").mkdir(parents=True, exist_ok=True)
        save = root / "pinned.eu4"
        with zipfile.ZipFile(save, "w") as archive:
            archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
        digest = sha256_file(save)
        original_continue = b'{"filename": "save games/other.eu4"}\n'
        (user / "continue_game.json").write_bytes(original_continue)
        prepared["arguments"] = ["--start_tag=VEN"]
        operator.update(gameArguments=["--start_tag=VEN"],
                        continueSave={"path": str(save), "sha256": digest})
        with (support.patch_live(mocks),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
              mock.patch.object(original_process, "prepare", return_value=prepared) as prepare,
              live_session.bounded(operator, root=root / "run") as session):
            self.assertEqual(prepare.call_args.kwargs["arguments"], ["--start_tag=VEN"])
            self.assertEqual(session["launch_request"]["scenario"],
                             {"arguments": ["--start_tag=VEN"], "save_sha256": digest})
            with live_session.settings(session):
                working = Path(session["continuation"]["save_path"])
                self.assertEqual(sha256_file(working), digest)
                continuation = json.loads((user / "continue_game.json").read_text())
                self.assertEqual(continuation["filename"], f"save games/{working.name}")
                self.assertEqual(continuation["title"], "Venice 1444.11.11")
                working.write_bytes(b"game wrote a save")
                copied = working.with_name(f"{working.stem}_Backup.eu4")
                copied.write_bytes(save.read_bytes())
                session["launch_state"] = "terminated"
        self.assertEqual((user / "continue_game.json").read_bytes(), original_continue)
        self.assertFalse(working.exists() or copied.exists())
        receipt = json.loads((root / "run/display-restoration.json").read_text())
        self.assertTrue(receipt["restored"], receipt)
        self.assertTrue(receipt["continuation"]["save_changed"], receipt)
        self.assertEqual(Path(receipt["continuation"]["save_backup"]).read_bytes(),
                         b"game wrote a save")

    def test_launch_handoff_rechecks_staged_save(self):
        save = support.scratch(self, prefix="pinned-save-").resolve() / "pinned.eu4"
        with zipfile.ZipFile(save, "w") as archive:
            archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
        digest = sha256_file(save)
        def symlink(path):
            path.unlink()
            path.symlink_to(save)
        def fifo(path):
            path.unlink()
            os.mkfifo(path)
        for name, mutate in (
                ("deleted", lambda path: path.unlink()),
                ("rewritten", lambda path: path.write_bytes(b"changed")),
                ("symlink", symlink), ("fifo", fifo)):
            with self.subTest(case=name):
                root, operator, primary, mocks, prepared = (
                    self._bounded_fixture(f"scenario-handoff-{name}-"))
                user = primary.parent
                (user / "save games").mkdir(parents=True, exist_ok=True)
                original_continue = b'{"filename": "save games/other.eu4"}\n'
                (user / "continue_game.json").write_bytes(original_continue)
                prepared["arguments"] = ["--continuelastsave"]
                operator.update(gameArguments=["--continuelastsave"],
                                continueSave={"path": str(save), "sha256": digest})
                real_prepare = live_session.prepare_continuation
                def stage(user_data, binding, *, run_dir, state=None):
                    record = real_prepare(user_data, binding, run_dir=run_dir, state=state)
                    mutate(Path(record["save_path"]))
                    return record
                with (support.patch_live(mocks),
                      mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
                      mock.patch.object(original_process, "prepare", return_value=prepared),
                      mock.patch.object(live_session, "prepare_continuation", side_effect=stage),
                      live_session.bounded(operator, root=root / "run") as session):
                    with self.assertRaisesRegex(live_session.SessionError, "scenario_changed"):
                        with live_session.settings(session):
                            self.fail("launch reached after staged save change")
                self.assertEqual((user / "continue_game.json").read_bytes(), original_continue)
                receipt = json.loads((root / "run/display-restoration.json").read_text())
                self.assertFalse(receipt["restored"])
                entries = list((user / "save games").glob("EU4Scenario_*"))
                if name in ("deleted", "rewritten"):
                    self.assertEqual(entries, [])
                else:
                    self.assertEqual(len(entries), 1)
                    if name == "symlink":
                        self.assertTrue(entries[0].is_symlink())
                    else:
                        self.assertTrue(stat.S_ISFIFO(entries[0].lstat().st_mode))
                    self.assertTrue(receipt["continuation"]["conflict"])
                    self.assertIn("save_conflict", receipt["continuation"])
                    entries[0].unlink()

    def test_continuation_handoff_refuses_non_regular_entries(self):
        save = support.scratch(self, prefix="pinned-cont-").resolve() / "pinned.eu4"
        with zipfile.ZipFile(save, "w") as archive:
            archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
        digest = sha256_file(save)
        for name in ("symlink", "fifo"):
            with self.subTest(entry=name):
                root, operator, primary, mocks, prepared = (
                    self._bounded_fixture(f"scenario-cont-{name}-"))
                user = primary.parent
                (user / "save games").mkdir(parents=True, exist_ok=True)
                continue_path = user / "continue_game.json"
                continue_path.write_bytes(b'{"filename": "save games/other.eu4"}\n')
                prepared["arguments"] = ["--continuelastsave"]
                operator.update(gameArguments=["--continuelastsave"],
                                continueSave={"path": str(save), "sha256": digest})
                real_prepare = live_session.prepare_continuation
                def stage(user_data, binding, *, run_dir, state=None):
                    record = real_prepare(user_data, binding, run_dir=run_dir, state=state)
                    path = Path(record["path"])
                    target = Path(record["backup"]).with_name("continuation-target.json")
                    target.write_bytes(path.read_bytes())
                    path.unlink()
                    if name == "symlink":
                        path.symlink_to(target)
                    else:
                        os.mkfifo(path)
                    return record
                with (support.patch_live(mocks),
                      mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
                      mock.patch.object(original_process, "prepare", return_value=prepared),
                      mock.patch.object(live_session, "prepare_continuation", side_effect=stage),
                      live_session.bounded(operator, root=root / "run") as session):
                    with self.assertRaisesRegex(live_session.SessionError, "scenario_changed"):
                        with live_session.settings(session):
                            self.fail("launch reached after continuation entry change")
                self.assertTrue(continue_path.is_symlink() if name == "symlink"
                                else stat.S_ISFIFO(continue_path.lstat().st_mode))
                receipt = json.loads((root / "run/display-restoration.json").read_text())
                self.assertFalse(receipt["restored"])
                self.assertTrue(receipt["continuation"]["conflict"])
                self.assertIn("continuation_conflict", receipt["continuation"])
                continue_path.unlink()
                entries = list((user / "save games").glob("EU4Scenario_*"))
                for entry in entries:
                    entry.unlink()

    def test_cleanup_keeps_changed_save_when_backup_check_fails(self):
        root = support.scratch(self, prefix="scenario-backup-fail-").resolve()
        user = root / "Europa Universalis IV"
        (user / "save games").mkdir(parents=True)
        save = root / "pinned.eu4"
        with zipfile.ZipFile(save, "w") as archive:
            archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
        digest = sha256_file(save)
        (user / "continue_game.json").write_bytes(b'{"filename": "save games/other.eu4"}\n')
        record = live_session.prepare_continuation(
            user, {"path": str(save), "sha256": digest}, run_dir=root / "run")
        working = Path(record["save_path"])
        working.write_bytes(b"game wrote a save")
        with mock.patch.object(live_session, "_staged_save_unchanged",
                               side_effect=[True, False, True]):
            restored = live_session.restore_continuation(record)
        self.assertFalse(restored["restored"])
        self.assertTrue(restored["conflict"])
        self.assertTrue(restored["save_kept"])
        self.assertEqual(working.read_bytes(), b"game wrote a save")
        self.assertFalse(Path(record["save_backup"]).exists())
        working.unlink()

    def test_atomic_write_uses_fresh_exclusive_temp(self):
        root = support.scratch(self, prefix="atomic-temp-").resolve()
        path = root / "continue_game.json"
        path.write_bytes(b"old")
        victim = root / "victim"
        victim.write_bytes(b"sentinel")
        predictable = root / "continue_game.json.harness-tmp"
        predictable.symlink_to(victim)
        live_session._atomic_write(path, b"new", expected=b"old")
        self.assertEqual(path.read_bytes(), b"new")
        self.assertEqual(victim.read_bytes(), b"sentinel")
        self.assertTrue(predictable.is_symlink())

    def test_cleanup_treats_replaced_or_rewritten_staged_save_as_conflict(self):
        for name, action in (
                ("replaced", lambda path: (path.unlink(), path.write_bytes(b"replacement"))),
                ("rewritten", lambda path: path.write_bytes(b"rewritten"))):
            with self.subTest(case=name):
                root = support.scratch(self, prefix=f"scenario-{name}-").resolve()
                user = root / "Europa Universalis IV"
                (user / "save games").mkdir(parents=True)
                save = root / "pinned.eu4"
                with zipfile.ZipFile(save, "w") as archive:
                    archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
                digest = sha256_file(save)
                (user / "continue_game.json").write_bytes(
                    b'{"filename": "save games/other.eu4"}\n')
                record = live_session.prepare_continuation(
                    user, {"path": str(save), "sha256": digest}, run_dir=root / "run")
                working = Path(record["save_path"])
                working.write_bytes(b"game wrote a save")
                real_digest = live_session._digest_descriptor
                mutated = [False]
                def digest(descriptor):
                    value = real_digest(descriptor)
                    if not mutated[0]:
                        mutated[0] = True
                        action(working)
                    return value
                with mock.patch.object(live_session, "_digest_descriptor", side_effect=digest):
                    restored = live_session.restore_continuation(record)
                self.assertFalse(restored["restored"])
                self.assertTrue(restored["conflict"])
                self.assertIn("replaced or changed", restored["save_conflict"])
                self.assertEqual(working.read_bytes(),
                                 b"replacement" if name == "replaced" else b"rewritten")
                working.unlink()

    def test_continuation_restoration_guards_final_replacement_read(self):
        for name in ("symlink", "fifo"):
            with self.subTest(case=name):
                root = support.scratch(self, prefix=f"scenario-final-{name}-").resolve()
                user = root / "Europa Universalis IV"
                (user / "save games").mkdir(parents=True)
                save = root / "pinned.eu4"
                with zipfile.ZipFile(save, "w") as archive:
                    archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
                digest = sha256_file(save)
                continue_path = user / "continue_game.json"
                continue_path.write_bytes(b'{"filename": "save games/other.eu4"}\n')
                record = live_session.prepare_continuation(
                    user, {"path": str(save), "sha256": digest}, run_dir=root / "run")
                target = root / "prepared.json"
                target.write_bytes(record["prepared"])
                real_read = live_session._read_continuation
                replaced = [False]
                def read(path):
                    data = real_read(path)
                    if not replaced[0]:
                        replaced[0] = True
                        if name == "symlink":
                            begin = Path(path)
                            begin.unlink()
                            begin.symlink_to(target)
                        else:
                            Path(path).unlink()
                            os.mkfifo(path)
                    return data
                with mock.patch.object(live_session, "_read_continuation", side_effect=read):
                    restored = live_session.restore_continuation(record)
                self.assertFalse(restored["restored"])
                self.assertTrue(restored["conflict"])
                self.assertIn("continuation_conflict", restored)
                if name == "symlink":
                    self.assertTrue(continue_path.is_symlink())
                else:
                    self.assertTrue(stat.S_ISFIFO(continue_path.lstat().st_mode))
                continue_path.unlink()
                Path(record["save_path"]).unlink()

    def test_direct_launch_receipt_ignores_prepared_scenario(self):
        root = support.scratch(self, prefix="launch-forged-").resolve()
        exe, lib, place, iso, target, out, _settings, prepared, request = (
            support.mock_process_fixture(root, library_name="lib.dylib"))
        prepared["scenario"] = {"arguments": ["--continuelastsave"],
                                "save_sha256": "b" * 64}
        def spawn(command, **kwargs):
            raise OSError("captured")
        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", root / "settings.txt"),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn),
              mock.patch.object(original_process, "_library_uuid", return_value="qualified")):
            receipt = original_process._run_monitored(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), cancelled=None, protocol="capture",
                env_var=("EU4_TEST", "1"), receipt_extra={},
                require_placement_for_lsof=True, complete_fn=lambda *_: False,
                finalize=lambda _receipt: None)
        self.assertNotIn("scenario", receipt)

    def test_continuation_preserves_edits_and_requires_verified_termination(self):
        root = support.scratch(self, prefix="scenario-guards-").resolve()
        user = root / "Europa Universalis IV"
        (user / "save games").mkdir(parents=True)
        save = root / "pinned.eu4"
        with zipfile.ZipFile(save, "w") as archive:
            archive.writestr("meta", 'EU4txt\ndate=1444.11.11\ndisplayed_country_name="Venice"\n')
        digest = sha256_file(save)
        original = b'{"filename": "save games/other.eu4"}\n'
        continue_path = user / "continue_game.json"
        continue_path.write_bytes(original)
        record = live_session.prepare_continuation(
            user, {"path": str(save), "sha256": digest}, run_dir=root / "conflict")
        working = Path(record["save_path"])
        reformatted = json.dumps(json.loads(continue_path.read_text()), separators=(",", ":"))
        continue_path.write_text(reformatted)
        restored = live_session.restore_continuation(record)
        self.assertFalse(restored["restored"])
        self.assertTrue(restored["conflict"])
        self.assertEqual(continue_path.read_text(), reformatted)
        self.assertTrue(working.exists())
        self.assertTrue(restored["save_kept"])
        working.unlink()

        # An unexpected continuation entry refuses before creating the working copy.
        continue_path.unlink()
        for name, replace in (
                ("directory", lambda: continue_path.mkdir()),
                ("symlink", lambda: continue_path.symlink_to(save)),
                ("fifo", lambda: os.mkfifo(continue_path))):
            with self.subTest(entry=name):
                replace()
                with self.assertRaisesRegex(live_session.SessionError,
                                            "scenario_continuation_unsafe"):
                    live_session.prepare_continuation(
                        user, {"path": str(save), "sha256": digest}, run_dir=root / name)
                self.assertEqual(list((user / "save games").glob("EU4Scenario_*")), [])
                if continue_path.is_dir() and not continue_path.is_symlink():
                    continue_path.rmdir()
                else:
                    continue_path.unlink()

        # Uncertain termination leaves both the continuation file and working copy untouched.
        root2, operator, primary, mocks, prepared = self._bounded_fixture("scenario-uncertain-")
        user2 = primary.parent
        (user2 / "save games").mkdir(parents=True, exist_ok=True)
        prepared["arguments"] = ["--start_tag=VEN"]
        operator.update(gameArguments=["--start_tag=VEN"],
                        continueSave={"path": str(save), "sha256": digest})
        with (support.patch_live(mocks),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
              mock.patch.object(original_process, "prepare", return_value=prepared),
              live_session.bounded(operator, root=root2 / "run") as session):
            with live_session.settings(session):
                working2 = Path(session["continuation"]["save_path"])
                prepared_continue = (user2 / "continue_game.json").read_bytes()
                session["launch_state"] = "uncertain"
        self.assertEqual((user2 / "continue_game.json").read_bytes(), prepared_continue)
        self.assertTrue(working2.is_file())
        receipt = json.loads((root2 / "run/display-restoration.json").read_text())
        self.assertFalse(receipt["restored"])
        self.assertEqual(receipt["continuation"]["reason"], "termination unestablished")

    def test_running_situation_owns_its_command_file(self):
        def replaced(path):
            path.write_bytes(b"speed 5\n\xff")

        for name, edit, kept in (("removed", lambda path: None, False),
                                 ("replaced", replaced, True)):
            with self.subTest(name):
                root, operator, primary, mocks, prepared = self._bounded_fixture("speed-")
                operator["speed"] = 3
                commands = primary.parent / live_session.COMMANDS
                with (support.patch_live(mocks),
                      mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
                      mock.patch.object(original_process, "prepare", return_value=prepared),
                      live_session.bounded(operator, root=root / "run") as session):
                    with live_session.settings(session):
                        self.assertEqual(commands.read_text(), "speed 3\n")
                        edit(commands)
                        session["launch_state"] = "terminated"
                receipt = json.loads((root / "run/display-restoration.json").read_text())
                self.assertEqual((commands.exists(), receipt["restored"]), (kept, not kept))
        # A file that was there before is neither used nor removed.
        with (support.patch_live(mocks),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
              mock.patch.object(original_process, "prepare", return_value=prepared),
              live_session.bounded(operator, root=root / "again") as session,
              self.assertRaisesRegex(live_session.SessionError, "scenario_commands_exist"),
              live_session.settings(session)):
            self.fail("the launch proceeded")
        self.assertEqual(commands.read_bytes(), b"speed 5\n\xff")

    def test_direct_launch_forwards_game_arguments(self):
        root = support.scratch(self, prefix="launch-args-").resolve()
        exe, lib, place, iso, target, out, _settings, prepared, request = (
            support.mock_process_fixture(root, library_name="lib.dylib"))
        request["arguments"] = ["--continuelastsave", "--start_tag=VEN"]
        request["scenario"] = {"arguments": request["arguments"],
                               "save_sha256": "a" * 64}
        seen = {}
        def spawn(command, **kwargs):
            seen["command"] = command
            raise OSError("captured")
        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", root / "settings.txt"),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn),
              mock.patch.object(original_process, "_library_uuid", return_value="qualified")):
            receipt = original_process._run_monitored(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), cancelled=None, protocol="capture",
                env_var=("EU4_TEST", "1"), receipt_extra={},
                require_placement_for_lsof=True, complete_fn=lambda *_: False,
                finalize=lambda _receipt: None)
        self.assertEqual(seen["command"],
                         [str(exe.resolve()), "--continuelastsave", "--start_tag=VEN"])
        self.assertEqual(receipt["scenario"], request["scenario"])
        for refused in (["--a"] * 17, ["a\0b"], [""], ["x" * 513]):
            with self.assertRaises(original_process.LaunchError):
                original_process.launch_arguments(refused)

    def test_settings_handoff_conflicts_preserve_edits_and_recovery(self):
        real_write = live_session._atomic_write
        windowed = (b"graphics={\n    fullScreen=no\n    borderless=no\n    size={\n"
                    b"        x=1728\n        y=1117\n    }\n}\nlanguage=english\n"
                    b"autosave=\"NEVER\"\n")
        cases = (
            ("pre-replacement", support.SETTINGS_ORIGINAL,
             lambda p, _name: p.write_bytes(support.SETTINGS_ORIGINAL.replace(
                 b"language=english", b"language=german"))),
            ("after-backup", windowed,
             lambda p, _name: p.write_bytes(windowed.replace(
                 b"fullScreen=no", b"fullScreen=yes"))),
            ("post-write", support.SETTINGS_ORIGINAL,
             lambda p, name: p.write_bytes(p.read_bytes().replace(
                 b"borderless=no", b"borderless=yes"))
             if name == "settings.txt" else None),
        )
        for name, initial, edit in cases:
            with self.subTest(case=name):
                root, operator, primary, mocks, prepared = (
                    self._bounded_fixture(f"settings-handoff-{name}-"))
                primary.write_bytes(initial)

                def race(path, payload, **options):
                    real_write(path, payload, **options)
                    edit(primary, Path(path).name)

                with (support.patch_live(mocks),
                      mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
                      mock.patch.object(original_process, "prepare", return_value=prepared),
                      mock.patch.object(live_session, "_atomic_write", side_effect=race),
                      live_session.bounded(operator, root=root / "run") as session):
                    with self.assertRaisesRegex(live_session.SessionError,
                                                "settings_changed"):
                        with live_session.settings(session):
                            self.fail("launch reached after settings conflict")
                display = root / "run/display"
                restoration = json.loads((root / "run/display-restoration.json").read_text())
                self.assertFalse(restoration["restored"])
                self.assertTrue(restoration["primary"].get("conflict", False))
                self.assertEqual((display / "settings.txt.original").read_bytes(),
                                 initial)
                self.assertNotEqual(primary.read_bytes(), initial)

if __name__ == "__main__":
    unittest.main()
