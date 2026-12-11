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
MIRRORED_NATIVE_KEYS = {
    "protocol_completed", "init_ok", "executable_identity_verified", "init_succeeded",
    "handoff_verified", "context_active", "shutdown_entered", "shutdown_completed",
    "boundary_kind", "boundary_disposition", "boundary", "report",
}


def _init_witness() -> dict:
    return {
        "master_ptr": "0x1000", "master_self_ptr": "0x1000", "global_master_ptr": "0x1000",
        "adapter_ptr": "0x2000", "owner_ptr": "0x2000", "native_depth_ptr": "0x3000",
        "layer_device_ptr": "0x4000", "backend_device_ptr": "0x4000", "queue_device_ptr": "0x4000",
        "fallback_ptr": "0x5000", "fallback_index": 0, "fallback_texture": [4, 4, 1, 80],
        "caps_hex": "0040000001010100000000",
        "descriptors_hex": original_process._DEFAULT_DESCRIPTORS,
        "snapshots_hex": original_process._DEFAULT_SNAPSHOTS,
    }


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
        "events": events, "init_witness": _init_witness(),
    }
    doc.update(overrides)
    return doc


def _restoration_doc(ok: bool = True, *, primary: bool = True, alternate: bool = True) -> str:
    return json.dumps({"restored": ok, "primary": {"restored": primary}, "alternate": {"restored": alternate}})


def _checkpoint_fixture(directory: Path, *, pid: int, request_sha256: str,
                        executable_sha256: str, library_sha256: str,
                        ops_executed: int = 2, corrupt: bool = False,
                        color: str = "corrected") -> dict:
    """Write one integration-checkpoint image/witness and return report fields.

    ``color`` selects the declared/image combination: corrected black, a
    historical blue, or a corrected declaration with a mismatched blue image.
    """
    image_name = "checkpoint-clear.bgra"
    blue = bytes([255, 0, 0, 0] * 32)
    black = bytes([0, 0, 0, 255] * 32)
    if color == "blue":
        image, declared = blue, [0, 0, 1, 0]
    elif color == "mismatch":
        image, declared = blue, [0, 0, 0, 1]
    else:
        image, declared = black, [0, 0, 0, 1]
    (directory / image_name).write_bytes(image)
    image_digest = sha256_file(directory / image_name)
    witness = {
        "schema": "eu4-metal-live-checkpoint/v1", "pid": pid,
        "request_sha256": request_sha256,
        "executable_sha256": executable_sha256,
        "library_sha256": library_sha256,
        "boundary": {"symbol": "_GfxClear", "rva": "0x15ea552",
                     "op_kind": "clear",
                     "target_role": "default_backbuffer",
                     "kind": "integration"},
        "operation": {"mask": 0x4500, "color": declared, "depth": 1,
                      "stencil": 0, "scissor": [0, 0, 8, 4]},
        "target": {"engine_ptr": None, "width": 8, "height": 4,
                   "internal_format": "0x8058", "samples": 1,
                   "depth_bits": 32, "stencil_bits": 8,
                   "prior_color": "undefined", "prior_depth": "undefined",
                   "prior_stencil": "undefined"},
        "image": {"file": image_name, "sha256": image_digest,
                  "bytes": len(image), "width": 8, "height": 4,
                  "layout": "BGRA8", "origin": "top_left"},
        "counters": {"ops_executed": ops_executed},
    }
    witness_name = "checkpoint-clear.json"
    (directory / witness_name).write_text(json.dumps(witness, sort_keys=True))
    if corrupt:
        (directory / image_name).write_bytes(b"tampered")
    return {
        "pid": pid, "request_sha256": request_sha256,
        "executable_sha256": executable_sha256,
        "library_sha256": library_sha256,
        "checkpoint_reached": True, "terminal_failure": False,
        "ops_executed": ops_executed,
        "checkpoint_image": image_name,
        "checkpoint_image_sha256": image_digest,
        "checkpoint_witness": witness_name,
        "checkpoint_witness_sha256": sha256_file(directory / witness_name),
    }


def _fake_metal_runner(prepared, _launch_request, raw, **_kwargs):
    """Write one identity-bound shutdown acquisition for mocked _acquire controls."""
    config = original_process._metal_live_config(raw / "milestone-report.json", prepared, raw)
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
        "settings": {"restored": True}, "ok": True, "accepted": True,
        "protocol_outcome": "accepted_shutdown", "problems": [],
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

    def test_gl_interpose_identity_and_inventory_x86_64(self):
        dylib = capture.DEFAULT_METAL_LIBRARY
        if not dylib.is_file():
            self.skipTest(f"live dylib is not built: {dylib}")
        lib_sha = sha256_file(dylib)
        scratch = support.scratch(self, prefix="live-interpose-")
        src, exe = scratch / "live_probe.cpp", scratch / "live_probe"
        src.write_text(
            "#include <cstdio>\n#include <cstdlib>\n#include <cstring>\n#include <dlfcn.h>\n"
            "#include <OpenGL/OpenGL.h>\n#include <OpenGL/gl.h>\n"
            "#include \"live/live_patch.h\"\n"
            "int main(int argc, char **argv) {\n"
            "  if (argc == 3 && std::strcmp(argv[1], \"--inventory\") == 0) {\n"
            "    void *lib = dlopen(argv[2], RTLD_NOW | RTLD_LOCAL);\n"
            "    if (lib == nullptr) { std::fprintf(stderr, \"%s\\n\", dlerror()); return 1; }\n"
            "    auto sites = reinterpret_cast<const Eu4LiveSite *(*)(int *)>("
            "dlsym(lib, \"eu4_live_sites\"));\n"
            "    if (sites == nullptr) return 2;\n"
            "    int count = 0, binary = 0, traps = 0, bad = 0;\n"
            "    const Eu4LiveSite *table = sites(&count);\n"
            "    void *depth = dlsym(lib, \"eu4_metal_live_create_depth_stencil_state\");\n"
            "    int depth_site = 0;\n"
            "    for (int i = 0; i < count; ++i) {\n"
            "      const bool trap = std::strcmp(table[i].kind, \"gl_trap\") == 0;\n"
            "      if (trap) ++traps; else ++binary;\n"
            "      if ((table[i].rva == 0) != trap || table[i].wrapper == nullptr) ++bad;\n"
            "      if (table[i].rva == 0x15e9d61 && depth != nullptr &&\n"
            "          table[i].wrapper == reinterpret_cast<void (*)(void)>(depth)) depth_site = 1;\n"
            "    }\n"
            "    std::printf(\"%d %d %d %d %d\\n\", count, binary, traps, bad, depth_site);\n"
            "    return 0;\n  }\n"
            "  if (std::getenv(\"EU4_CALL_GL\")) {\n"
            "    CGLPixelFormatAttribute a[] = {kCGLPFARendererID, (CGLPixelFormatAttribute)0x20400, (CGLPixelFormatAttribute)0};\n"
            "    CGLPixelFormatObj pf = NULL; GLint np = 0; CGLContextObj ctx = NULL;\n"
            "    if (CGLChoosePixelFormat(a, &pf, &np) == kCGLNoError && pf &&\n"
            "        CGLCreateContext(pf, NULL, &ctx) == kCGLNoError && ctx) CGLSetCurrentContext(ctx);\n"
            "    std::puts(\"BEFORE\"); std::fflush(stdout); (void)glGetString(0x1f02); std::puts(\"AFTER\");\n"
            "  }\n  return 42;\n}\n")
        subprocess.run(["clang++", "-DGL_SILENCE_DEPRECATION", "-arch", "x86_64",
                        "-I", str(support.REPO_ROOT / "renderer"),
                        str(src), "-o", str(exe), "-framework", "OpenGL"], check=True)
        base = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1"},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual((base.returncode, base.stdout), (42, "BEFORE\nAFTER\n"))
        trapped = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin", "EU4_CALL_GL": "1",
                                                  "DYLD_INSERT_LIBRARIES": str(dylib)},
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual((trapped.returncode, trapped.stdout), (0, "BEFORE\n"), trapped.stderr)

        inventory = subprocess.run([str(exe), "--inventory", str(dylib)],
                                   capture_output=True, text=True, timeout=30)
        self.assertEqual((inventory.returncode, inventory.stdout), (0, "112 68 44 0 1\n"),
                         inventory.stderr)

        cfg, exe_sha = scratch / "req.json", sha256_file(exe)
        for rep_path, expect_exe, msg_frag in (
                (scratch / "rep.json", exe_sha, ""),
                (scratch / "rep2.json", "0" * 64, "executable_identity_mismatch")):
            cfg.write_text(json.dumps({
                "schema": "eu4-metal-live/v1", "report_path": str(rep_path),
                "executable_sha256": expect_exe, "library_sha256": lib_sha}))
            rejected = subprocess.run([str(exe)], env={"PATH": "/usr/bin:/bin",
                                                       "DYLD_INSERT_LIBRARIES": str(dylib),
                                                       "EU4_METAL_LIVE_CONFIG": str(cfg)},
                                      capture_output=True, text=True, timeout=30)
            self.assertEqual(rejected.returncode, 1)
            doc = json.loads(rep_path.read_text())
            self.assertEqual((doc["schema"], doc["status"], doc["boundary_kind"],
                              doc["executable_sha256"], doc["library_sha256"],
                              doc["executable_identity_verified"]),
                             ("eu4-metal-live-report/v1", "failed", "shim_failed", exe_sha, lib_sha, False))
            if msg_frag:
                self.assertIn(msg_frag, rejected.stderr)
        self.assertEqual(sha256_file(dylib), lib_sha)

    def test_metal_checkpoint_settlement(self):
        cases = [
            ("valid_checkpoint", dict(checkpoint=True), True, "accepted_checkpoint"),
            ("before_checkpoint", dict(checkpoint=True, payload=_clean_report()), False,
             "checkpoint_not_reached"),
            ("shutdown_before_checkpoint", dict(checkpoint=True, payload=_clean_report(
                status="shutdown", context_active=False, shutdown_entered=True,
                shutdown_completed=True, boundary_kind=None,
                boundary_disposition=None, boundary=None, boundary_rva=None)), False,
             "checkpoint_not_reached"),
            ("timeout_before_checkpoint", dict(checkpoint=True, payload=_clean_report(
                status="initialized", boundary_kind=None, boundary_disposition=None,
                boundary=None, boundary_rva=None), expire_deadline=True), False,
             "checkpoint_not_reached"),
            ("corrupt_checkpoint", dict(checkpoint=True, corrupt_checkpoint=True), False,
             "checkpoint_evidence_failed"),
        ]
        for name, kw, want_ok, want_outcome in cases:
            with self.subTest(case=name):
                payload = kw.pop("payload", None)
                _out, _exe, receipt, _prepared = self._run_metal_mock(
                    name, payload, **kw)
                self.assertEqual((receipt["ok"], receipt["protocol_outcome"]),
                                 (want_ok, want_outcome))

    def test_metal_config_and_request_contracts(self):
        scratch = support.scratch(self, prefix="metal-req-").resolve()
        exe, lib = scratch / "eu4", scratch / "lib.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        self.assertEqual(
            original_process._metal_live_config(Path("/tmp/r.json"), {
                "executable": {"sha256": "e"}, "library": {"sha256": "l"},
                "selection": {"initialization_only": True}}, Path("/tmp/out")),
            {"schema": "eu4-metal-live/v1", "report_path": "/tmp/r.json",
             "executable_sha256": "e", "library_sha256": "l"})
        req_dir = scratch / "req"
        req = capture.prepare(req_dir, executable=exe, library=lib, metal=True)
        self.assertEqual((req["mode"], req["selection"]), ("metal-live", {"initialization_only": True}))
        cp_dir = scratch / "cp"
        cp_req = capture.prepare(cp_dir, executable=exe, library=lib, metal=True,
                                 checkpoint=True)
        self.assertEqual(cp_req["selection"], {"checkpoint": True})
        cp_config = original_process._metal_live_config(
            cp_dir / "milestone-report.json", cp_req, cp_dir)
        self.assertEqual(cp_config["checkpoint"], True)
        self.assertEqual(cp_config["checkpoint_out_dir"], str(cp_dir))
        cp_problems: list[str] = []
        capture._verify_request(cp_req, cp_problems, False)
        self.assertFalse([p for p in cp_problems if "selection" in p])
        cont_dir = scratch / "cont"
        cont_req = capture.prepare(cont_dir, executable=exe, library=lib, metal=True,
                                   checkpoint=True, continue_after_clear=True)
        self.assertEqual(cont_req["selection"], {"checkpoint": True, "continue": True})
        cont_config = original_process._metal_live_config(
            cont_dir / "milestone-report.json", cont_req, cont_dir)
        self.assertIs(cont_config["checkpoint"], True)
        self.assertIs(cont_config["continue_after_clear"], True)
        cont_problems: list[str] = []
        capture._verify_request(cont_req, cont_problems, False)
        self.assertFalse([p for p in cont_problems
                          if "selection" in p or "continuation" in p])
        with self.assertRaisesRegex(capture.CaptureError, "continuation requires"):
            capture.prepare(scratch / "bad-cont", executable=exe, library=lib, metal=True,
                            continue_after_clear=True)
        with self.assertRaisesRegex(capture.CaptureError, "no GL selectors"):
            capture.prepare(scratch / "bad-sel", executable=exe, library=lib, metal=True, mode=4)
        with self.assertRaisesRegex(capture.CaptureError, "not runtime_environment"):
            capture.runtime_environment(req_dir)
        with self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
            capture.stage_evidence(req_dir, scratch / "stage", name="metal-bad", acquisition_revision="a" * 40)
        problems: list[str] = []
        capture._verify_request(dict(req, mode="metal-live-e3a"), problems, False)
        self.assertIn("mode is not supported", " ".join(problems))

    def test_checkpoint_evidence_binding(self):
        scratch = support.scratch(self, prefix="metal-checkpoint-").resolve()
        report = _checkpoint_fixture(
            scratch, pid=51515, request_sha256="r" * 64,
            executable_sha256="e" * 64, library_sha256="l" * 64, ops_executed=3)
        problems: list[str] = []
        self.assertTrue(original_process._checkpoint_evidence(
            report, scratch, problems), problems)
        for broken, fragment in (
                (dict(report, checkpoint_reached=False), "complete successfully"),
                (dict(report, ops_executed=0), "operation count"),
                (dict(report, checkpoint_image="../escape"), "malformed")):
            problems = []
            self.assertFalse(original_process._checkpoint_evidence(
                broken, scratch, problems))
            self.assertIn(fragment, " ".join(problems))
        zero_ops = _checkpoint_fixture(
            scratch, pid=51515, request_sha256="r" * 64,
            executable_sha256="e" * 64, library_sha256="l" * 64, ops_executed=0)
        problems = []
        self.assertFalse(original_process._checkpoint_evidence(
            zero_ops, scratch, problems))
        self.assertIn("operation count", " ".join(problems))
        corrupt = _checkpoint_fixture(
            scratch, pid=51515, request_sha256="r" * 64,
            executable_sha256="e" * 64, library_sha256="l" * 64, corrupt=True)
        problems = []
        self.assertFalse(original_process._checkpoint_evidence(
            corrupt, scratch, problems))
        self.assertIn("digest", " ".join(problems))

    def test_checkpoint_corrected_semantics(self):
        scratch = support.scratch(self, prefix="metal-clear-color-").resolve()
        base = dict(pid=51515, request_sha256="r" * 64,
                    executable_sha256="e" * 64, library_sha256="l" * 64)
        problems: list[str] = []
        self.assertTrue(original_process._checkpoint_evidence(
            _checkpoint_fixture(scratch, **base), scratch, problems), problems)
        for color, fragment in (("blue", "corrected full clear"),
                                ("mismatch", "uniform clear colour")):
            problems = []
            self.assertFalse(original_process._checkpoint_evidence(
                _checkpoint_fixture(scratch, **base, color=color), scratch, problems))
            self.assertIn(fragment, " ".join(problems))

    def test_historical_exception_is_checkpoint_only(self):
        scratch = support.scratch(self, prefix="metal-historical-").resolve()
        report = _checkpoint_fixture(
            scratch, pid=51515, request_sha256="r" * 64,
            executable_sha256="e" * 64, library_sha256="l" * 64, color="blue")
        with mock.patch.object(original_process, "HISTORICAL_CHECKPOINT_WITNESSES",
                               {report["checkpoint_witness_sha256"]}):
            problems: list[str] = []
            self.assertTrue(original_process._checkpoint_evidence(
                report, scratch, problems, allow_historical=True), problems)
            problems = []
            self.assertFalse(original_process._checkpoint_evidence(
                report, scratch, problems, allow_historical=False))
            self.assertIn("corrected full clear", " ".join(problems))

    def test_metal_selection_is_strict(self):
        good = {
            "initialization": {"initialization_only": True},
            "checkpoint": {"checkpoint": True},
            "continuation": {"checkpoint": True, "continue": True},
        }
        for expected, selection in good.items():
            self.assertEqual(original_process.metal_selection_kind(selection), expected)
        for bad in (
                {"checkpoint": True, "continue": None},
                {"checkpoint": True, "continue": 1},
                {"checkpoint": 1},
                {"checkpoint": True, "continue": False},
                {"checkpoint": True, "continue": True, "extra": True},
                {"initialization_only": 1},
                {"checkpoint": True, "extra": True},
                {}, None, ["checkpoint"]):
            self.assertIsNone(original_process.metal_selection_kind(bad), bad)
        scratch = support.scratch(self, prefix="metal-selection-").resolve()
        exe, lib = scratch / "eu4", scratch / "lib.dylib"
        exe.write_bytes(b"exe")
        lib.write_bytes(b"lib")
        request = capture.prepare(scratch / "req", executable=exe, library=lib, metal=True,
                                  checkpoint=True, continue_after_clear=True)
        for bad in ({"checkpoint": True, "continue": None},
                    {"checkpoint": True, "continue": 1},
                    {"checkpoint": 1},
                    {"checkpoint": True, "continue": False}):
            problems: list[str] = []
            capture._verify_request(dict(request, selection=bad), problems, False)
            self.assertTrue(any("selection" in p for p in problems), (bad, problems))

    def test_historical_exception_is_checkpoint_only(self):
        scratch = support.scratch(self, prefix="metal-historical-").resolve()
        base = dict(pid=51515, request_sha256="r" * 64,
                    executable_sha256="e" * 64, library_sha256="l" * 64)
        report = _checkpoint_fixture(scratch, **base)
        image_path = scratch / report["checkpoint_image"]
        image_path.write_bytes(bytes([255, 0, 0, 0] * 32))
        image_sha = sha256_file(image_path)
        witness_path = scratch / report["checkpoint_witness"]
        witness = json.loads(witness_path.read_text())
        witness["operation"]["color"] = [0, 0, 1, 0]
        witness["image"]["sha256"] = image_sha
        witness_path.write_text(json.dumps(witness, sort_keys=True))
        report["checkpoint_image_sha256"] = image_sha
        report["checkpoint_witness_sha256"] = sha256_file(witness_path)
        with mock.patch.object(original_process, "HISTORICAL_CHECKPOINT_WITNESSES",
                               {report["checkpoint_witness_sha256"]}):
            problems: list[str] = []
            self.assertTrue(original_process._checkpoint_evidence(
                report, scratch, problems, allow_historical=True), problems)
            problems = []
            self.assertFalse(original_process._checkpoint_evidence(
                report, scratch, problems, allow_historical=False))
            self.assertIn("corrected full clear", " ".join(problems))

    def test_metal_continuation_settlement(self):
        out, _exe, receipt, prepared = self._run_metal_mock(
            "continuation-valid", None, continue_after_clear=True, exit_after_polls=2)
        self.assertEqual((receipt["ok"], receipt["protocol_outcome"]),
                         (True, "accepted_continuation"))
        report = json.loads((out / "milestone-report.json").read_text())
        events = report["events"]
        committed = next(e for e in events if e["kind"] == "checkpoint_committed")
        guard = next(e for e in events if e["kind"] == "expected_unsupported_engine_boundary")
        earlier = {"kind": "expected_unsupported_engine_boundary",
                   "symbol": "_GfxSetPrimitiveType", "rva": 0x15ea76f}
        planned = {"kind": "planned_checkpoint", "symbol": "_GfxClear",
                   "rva": 0x15ea552}

        def check(name, *, events=None, **fields):
            mutated = {**report, **fields}
            if events is not None:
                mutated["events"] = events
            accepted, outcome, problems = original_process.evaluate_metal_acceptance(
                prepared, receipt, mutated, checkpoint_dir=out)
            self.assertFalse(accepted, (name, outcome, problems))
            self.assertEqual(outcome, "rejected_continuation", (name, problems))

        for name, changes in (
                ("missing_commit", {"events": [e for e in events if e is not committed]}),
                ("commit_after_guard", {"events": [
                    e for e in events if e is not committed and e is not guard] + [guard, committed]}),
                ("earlier_guard", {"events": [
                    e for e in events if e is not committed and e is not guard] +
                    [earlier, committed, guard]}),
                ("planned_stop", {"events": [
                    e for e in events if e is not committed and e is not guard] +
                    [planned, committed, guard]}),
                ("wrong_rva", {"boundary_rva": "0x15ebf40",
                               "events": [e for e in events
                                          if e is not committed and e is not guard] +
                               [committed, dict(guard, rva=0x15ebf40)]}),
                ("unknown_guard", {"boundary": "_GfxNotAdmitted", "boundary_rva": "0xdead",
                                   "events": [e for e in events
                                              if e is not committed and e is not guard] +
                                   [committed, dict(guard, symbol="_GfxNotAdmitted",
                                                    rva=0xdead)]}),
                ("report_event_disagreement", {"events": [
                    e for e in events if e is not committed and e is not guard] +
                    [committed, dict(guard, symbol="_GfxSetPrimitiveType", rva=0x15ea76f)]}),
        ):
            with self.subTest(case=name):
                check(name, **changes)

        for name, doc, cleanup in (
                ("shutdown", _clean_report(
                    status="shutdown", context_active=False, shutdown_entered=True,
                    shutdown_completed=True, boundary_kind=None,
                    boundary_disposition=None, boundary=None, boundary_rva=None),
                 receipt["cleanup"]),
                ("bounded_init", _clean_report(
                    status="initialized", boundary_kind=None,
                    boundary_disposition=None, boundary=None, boundary_rva=None),
                 {**receipt["cleanup"], "terminated_by_owner": True,
                  "exit_code": -signal.SIGTERM, "signal": signal.SIGTERM})):
            with self.subTest(case=name):
                mutated = {**doc, "pid": receipt["pid"],
                           "request_sha256": receipt["config_sha256"],
                           "executable_sha256": receipt["executable"]["sha256"],
                           "library_sha256": receipt["library"]["sha256"]}
                accepted, outcome, problems = original_process.evaluate_metal_acceptance(
                    prepared, {**receipt, "cleanup": cleanup}, mutated, checkpoint_dir=out)
                self.assertFalse(accepted, (name, outcome, problems))
                self.assertEqual(outcome, "continuation_not_reached", (name, problems))

        _out, _exe, corrupt, _prepared = self._run_metal_mock(
            "continuation-corrupt", None, continue_after_clear=True,
            corrupt_checkpoint=True, exit_after_polls=2)
        self.assertEqual((corrupt["ok"], corrupt["protocol_outcome"]),
                         (False, "checkpoint_evidence_failed"))

    def test_metal_config_mismatch(self):
        directory = Path("/tmp/a41b-config")
        req = {"selection": {"checkpoint": True, "continue": True},
               "prepared_programs": {"directory": "/a", "association_sha256": "a" * 64}}
        base = {"schema": "eu4-metal-live/v1", "checkpoint": True,
                "checkpoint_out_dir": str(directory), "continue_after_clear": True,
                "prepared_programs_dir": "/a", "prepared_association_sha256": "a" * 64}
        self.assertEqual(capture._metal_config_problems(req, base, directory), [])
        self.assertTrue(capture._metal_config_problems(
            req, {**base, "continue_after_clear": None}, directory))
        self.assertTrue(capture._metal_config_problems(
            {"selection": {"checkpoint": True}}, base, directory))
        self.assertTrue(capture._metal_config_problems(
            {"selection": {"initialization_only": True}}, base, directory))

    def _run_metal_mock(self, name: str, payload: dict | None, *, placed: bool = True,
                        loaded: bool = True, cancelled: bool = False,
                        exit_on_start: int | None = None, exit_after_polls: int | None = None,
                        exit_code: int = 0, expire_deadline: bool = False,
                        second_probe_drop: bool | None = None, retry_init: bool = False,
                        checkpoint: bool = False, corrupt_checkpoint: bool = False,
                        continue_after_clear: bool = False):
        scratch = support.scratch(self, prefix=f"metal-mock-{name}-").resolve()
        exe, lib, place, iso, target, out, _settings, prepared, request = (
            support.mock_process_fixture(scratch, library_name="lib.dylib"))
        selection = ({"checkpoint": True, "continue": True} if continue_after_clear
                     else {"checkpoint": True} if checkpoint
                     else {"initialization_only": True})
        prepared.update({"format": 1, "mode": "metal-live", "selection": selection})
        checkpointed = checkpoint or continue_after_clear
        exe_sha, lib_sha = prepared["executable"]["sha256"], prepared["library"]["sha256"]
        clock = [0.0]
        if exit_on_start is None and exit_after_polls is None and not expire_deadline and \
                second_probe_drop is None and (checkpointed or (
                    payload is not None and payload.get("status") in ("stopped", "shutdown"))):
            exit_after_polls = 2
        base_run = support.fake_process_run(lib, place, iso, placed=placed, loaded=loaded)
        probe_calls, holder = [0], []

        def checkpoint_payload(doc):
            config_sha = sha256_file(out / "metal-live-config.json")
            report = _checkpoint_fixture(
                out, pid=51515, request_sha256=config_sha,
                executable_sha256=exe_sha, library_sha256=lib_sha,
                corrupt=corrupt_checkpoint)
            doc = dict(doc)
            doc.update(report)
            base = [e for e in doc["events"]
                    if e["kind"] != "expected_unsupported_engine_boundary"]
            if not continue_after_clear:
                doc.update({"status": "stopped", "phase": "after_init",
                            "context_active": True,
                            "boundary_kind": "planned_checkpoint",
                            "boundary_disposition": "planned_checkpoint",
                            "boundary": "_GfxClear", "boundary_rva": "0x15ea552"})
                doc["events"] = base + [
                    {"kind": "checkpoint_committed", "symbol": "_GfxClear", "rva": 0x15ea552},
                    {"kind": "planned_checkpoint", "symbol": "_GfxClear", "rva": 0x15ea552},
                ]
                return doc
            committed = {"kind": "checkpoint_committed", "symbol": "_GfxClear",
                         "rva": 0x15ea552}
            guard = {"kind": "expected_unsupported_engine_boundary",
                     "symbol": "_GfxSetVertexBuffers", "rva": 0x15ebf41}
            doc.update({"status": "stopped", "phase": "after_init",
                        "context_active": True,
                        "boundary_kind": "expected_unsupported_engine_boundary",
                        "boundary_disposition": "expected_unsupported_engine_boundary",
                        "boundary": "_GfxSetVertexBuffers",
                        "boundary_rva": "0x15ebf41"})
            doc["events"] = base + [committed, guard]
            return doc

        def publish(doc):
            doc = dict(doc)
            if checkpointed and payload is None and doc.get("status") == "stopped":
                doc = checkpoint_payload(doc)
            doc.setdefault("request_sha256", sha256_file(out / "metal-live-config.json"))
            doc.setdefault("executable_sha256", exe_sha)
            doc.setdefault("library_sha256", lib_sha)
            (out / "milestone-report.json").write_text(json.dumps(doc))

        def on_init():
            if retry_init:
                publish(dict(payload, status="failed", boundary_kind=None, init_succeeded=False,
                             context_active=False, events=payload["events"][:2] + [{"kind": "init_failed"}]))
            elif checkpointed and payload is None and second_probe_drop is None:
                publish(_clean_report())
            elif payload is not None and second_probe_drop is None:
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
            game = support.FakeGame(51515, on_poll=on_poll, on_init=on_init)
            holder.append(game)
            return game

        def wrapped_run(cmd, **kw):
            if (retry_init or second_probe_drop is not None) and cmd[0] != "/usr/sbin/lsof":
                probe_calls[0] += 1
                if probe_calls[0] >= 2:
                    if retry_init:
                        events = payload["events"]
                        publish(dict(payload, events=events[:2] + [{"kind": "init_failed"}] + events[2:]))
                        return base_run(cmd, **kw)
                    publish(payload)
                    if second_probe_drop:
                        holder[0].code = 0
                    return SimpleNamespace(stdout=json.dumps({
                        "ok": False, "pid": 51515, "window_count": 0,
                        "checks": {"foreground": True, "display": True}}))
            return base_run(cmd, **kw)

        with (mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(capture, "TARGET_PATH", target),
              mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn_game),
              mock.patch.object(original_process.process, "run", side_effect=wrapped_run),
              mock.patch.object(original_process.time, "monotonic", side_effect=lambda: clock[0]),
              mock.patch.object(original_process.time, "sleep")):
            receipt = original_process.run_metal_live(
                prepared, request, out, executable=exe, library=lib, duration=30,
                lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"},
                cancelled=(lambda: True) if cancelled else None)
            self.assertFalse(capture.verify(out)["ok"])
            (out / "display-restoration.json").write_text(_restoration_doc())
            cold = capture.verify(out)
        self.assertFalse(receipt.keys() & MIRRORED_NATIVE_KEYS)
        self.assertEqual((receipt["request_sha256"], receipt["config_sha256"]),
                         (sha256_file(out / "request.json"), sha256_file(out / "metal-live-config.json")))
        self.assertEqual((cold["ok"], cold["protocol_outcome"]),
                         (receipt["ok"], receipt["protocol_outcome"]), (name, cold, receipt))
        return out, exe, receipt, prepared

    def test_metal_settlement_and_cold_verify(self):
        cases = [
            ("pre_window_stop", _clean_report(
                status="stopped", init_succeeded=False, handoff_verified=False, context_active=False,
                phase="before_init", boundary_kind="gl_trap", boundary="glGetString", gl_trap_count=1),
             dict(placed=False, exit_after_polls=2, exit_code=2), False, "pre_window_diagnostic_stop"),
            ("bad_exe_hash", _clean_report(executable_sha256="wrong", status="shutdown", context_active=False,
                                           shutdown_entered=True, shutdown_completed=True),
             dict(exit_after_polls=2), False, "missing_report"),
            ("bad_req_hash", _clean_report(status="shutdown", context_active=False,
                                           shutdown_entered=True, shutdown_completed=True),
             dict(exit_after_polls=2), False, "missing_report"),
            ("unexpected_exit", _clean_report(status="initialized"),
             dict(exit_after_polls=2, exit_code=0), False, "unexpected_exit"),
            ("crash_sigsegv", None, dict(exit_on_start=-signal.SIGSEGV), False, "crash"),
            ("post_init_gl_guard", _clean_report(
                boundary_kind="prohibited_gl_dependency", boundary="_SDL_GL_SwapWindow_REAL",
                prohibited_gl_count=1), {}, False, "prohibited_gl_dependency"),
            ("post_init_gl_trap", _clean_report(
                boundary_kind="gl_trap", boundary="glClear", gl_trap_count=1),
             {}, False, "prohibited_gl_dependency"),
            ("engine_invariant_failure", _clean_report(
                boundary_kind="engine_invariant_failure", boundary="_GfxShutdown", invariant_failure_count=1),
             {}, False, "engine_invariant_failure"),
            ("premature_stop", _clean_report(
                init_succeeded=False, handoff_verified=False, context_active=False,
                phase="before_init", boundary_kind="premature_stop", premature_stop_count=1),
             {}, False, "premature_stop"),
            ("cancelled", _clean_report(status="initialized"), dict(cancelled=True), False, "cancelled"),
            ("accepted_continuation", _clean_report(), dict(exit_after_polls=3), True, "accepted_continuation"),
            ("recoverable_init_retry", _clean_report(), dict(retry_init=True, exit_after_polls=4),
             True, "accepted_continuation"),
            ("fatal_patch_failure", _clean_report(status="failed", boundary_kind="patch_failed", init_succeeded=False),
             {}, False, "patch_failed"),
            ("terminal_report_then_crash", _clean_report(), dict(exit_after_polls=3, exit_code=-signal.SIGSEGV),
             False, "crash"),
            ("accepted_bounded_init", _clean_report(
                status="initialized", boundary_kind=None, boundary_disposition=None,
                boundary=None, boundary_rva=None), dict(expire_deadline=True), True, "accepted_bounded_init"),
            ("accepted_shutdown", _clean_report(
                status="shutdown", context_active=False, shutdown_entered=True, shutdown_completed=True,
                boundary_kind=None, boundary_disposition=None, boundary=None, boundary_rva=None),
             {}, True, "accepted_shutdown"),
        ]
        last_valid = None
        for name, payload, kw, want_ok, want_outcome in cases:
            if name == "bad_req_hash":
                payload = dict(payload)
            with self.subTest(case=name):
                if name == "bad_req_hash":
                    # Inject wrong request_sha256 after mock setup writes default config digest
                    out, exe, receipt, prep = self._run_metal_mock(name, {**payload, "request_sha256": "0" * 64}, **kw)
                else:
                    out, exe, receipt, prep = self._run_metal_mock(name, payload, **kw)
                self.assertEqual((receipt["ok"], receipt["protocol_outcome"]), (want_ok, want_outcome))
                if name == "crash_sigsegv":
                    self.assertEqual((receipt["cleanup"]["signal"], receipt["cleanup"]["terminated_by_owner"]),
                                     (signal.SIGSEGV, False))
                if name == "accepted_bounded_init":
                    self.assertTrue(receipt["cleanup"]["terminated_by_owner"])
                if name in ("recoverable_init_retry", "fatal_patch_failure"):
                    self.assertEqual(len(receipt["window_probes"]), 2 if name == "recoverable_init_retry" else 1)
                if name == "accepted_continuation":
                    self.assertFalse(receipt["cleanup"]["terminated_by_owner"])
                    self.assertEqual(receipt["cleanup"]["exit_code"], 0)
                    last_valid = (out, exe, receipt, prep)

        valid_out, valid_exe, valid_receipt, valid_prep = last_valid
        valid_report = json.loads((valid_out / "milestone-report.json").read_text())
        for doc_str in (_restoration_doc(False), _restoration_doc(primary=False), _restoration_doc(alternate=False)):
            (valid_out / "display-restoration.json").write_text(doc_str)
            self.assertFalse(capture.verify(valid_out)["ok"])
        (valid_out / "display-restoration.json").unlink()
        self.assertFalse(capture.verify(valid_out)["ok"])
        (valid_out / "display-restoration.json").write_text(_restoration_doc())

        r5_bad = [
            ("none_exit_code", dict(cleanup={**valid_receipt["cleanup"], "exit_code": None}), {}, "unexpected_exit"),
            ("owner_sigsegv", dict(cleanup={**valid_receipt["cleanup"], "terminated_by_owner": True,
                                            "exit_code": -signal.SIGSEGV, "signal": signal.SIGSEGV}), {}, "crash"),
            ("null_pid", dict(pid=None), {}, "rejected_continuation"),
            ("mismatched_pid", {}, dict(pid=99999), "rejected_continuation"),
            ("bad_boundary_name", {}, dict(boundary="_FakeFn"), "rejected_continuation"),
            ("bad_boundary_rva", {}, dict(boundary_rva="0xdeadbeef"), "rejected_continuation"),
            ("bad_disposition", {}, dict(boundary_disposition="replacement"), "rejected_continuation"),
            ("init_not_attempted", {}, dict(init_attempted=False), "rejected_continuation"),
            ("bad_event_order", {}, dict(events=list(reversed(valid_report["events"]))), "rejected_continuation"),
            ("missing_witness", {}, dict(init_witness=None), "rejected_continuation"),
        ]
        for label, l_upd, r_upd, want_out in r5_bad:
            with self.subTest(r5=label):
                self.assertEqual(original_process.evaluate_metal_acceptance(
                    valid_prep, {**valid_receipt, **l_upd}, {**valid_report, **r_upd})[:2], (False, want_out))

        for change in ({"master_ptr": "0x0"}, {"global_master_ptr": "0x1234"}, {"owner_ptr": "0x1234"},
                       {"queue_device_ptr": "0x1234"}, {"native_depth_ptr": "xyz"},
                       {"fallback_texture": [4, 4, 2, 80]}, {"caps_hex": "abc"},
                       {"snapshots_hex": original_process._DEFAULT_SNAPSHOTS.replace("01010101", "0f0f0f0f")},
                       {"descriptors_hex": [_init_witness()["descriptors_hex"][0].replace("0f000000", "00000000"),
                                            *_init_witness()["descriptors_hex"][1:]]}):
            with self.subTest(witness=change):
                report = dict(valid_report, init_witness={**valid_report["init_witness"], **change})
                self.assertFalse(original_process.evaluate_metal_acceptance(valid_prep, valid_receipt, report)[0])

        placed = valid_receipt["window_probes"][-1]
        absent = dict(placed, window_count=0, ok=False)
        for history in ([dict(absent, ok=True)], [placed, absent, placed]):
            with self.subTest(probes=history):
                launch = dict(valid_receipt, window_probes=history)
                self.assertFalse(original_process.evaluate_metal_acceptance(valid_prep, launch, valid_report)[0])

        with mock.patch.object(capture, "TARGET_PATH", valid_out.parent / "target.json"):
            self.assertTrue(capture.verify(valid_out, current=True)["ok"])
            valid_exe.write_bytes(b"tampered")
            self.assertFalse(capture.verify(valid_out, current=True)["ok"])
            (valid_out / "launch-receipt.json").write_text(json.dumps(dict(valid_receipt, config_sha256="0" * 64)))
            self.assertFalse(capture.verify(valid_out)["ok"])

        for exited in (True, False):
            with self.subTest(post_exit_race=exited):
                _, _, receipt, _ = self._run_metal_mock(f"race-{exited}", _clean_report(), second_probe_drop=exited)
                self.assertEqual((receipt["ok"], len(receipt["window_probes"])), (exited, 1 if exited else 2))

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
                 "library": {"path": str(lib), "sha256": "w"},
                 "selection": {"initialization_only": True}},
                {"executable_sha256": "w", "display": {}, "environment": {}, "settings_path": str(scratch / "s.txt")},
                support.scratch(self, prefix="metal-bad-id-"), executable=exe,
                library=lib, duration=30, lease_fds=(1,), display_env={"EU4_DISPLAY_MODE": "background"})

        (scratch / "research").mkdir()
        with (mock.patch.object(sys, "path", sys.path.copy()),
              mock.patch.dict(sys.modules, {"automation": automation})):
            with self.assertRaisesRegex(capture.CaptureError, "does not authorize metal-live"):
                capture._acquire(req_dir, operator)
            lease.__enter__.assert_not_called()

            operator["mode"] = "metal-live"
            with self.assertRaisesRegex(capture.CaptureError, "does not authorize GL capture"):
                capture._acquire(gl_dir, operator)

            with (mock.patch.object(capture, "TARGET_PATH", target_file),
                  mock.patch.object(artifacts, "evidence_root", return_value=scratch),
                  mock.patch.object(original_process, "TARGET", target_file),
                  mock.patch.object(original_process, "DEFAULT_SETTINGS", scratch / "alternate"),
                  mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
                  mock.patch.object(original_process, "run_metal_live",
                                    side_effect=_fake_metal_runner) as runner):
                res = capture._acquire(req_dir, operator)
            raw = Path(res["acquisition"])
            self.assertEqual((res["ok"], res["protocol_outcome"]), (True, "accepted_shutdown"))
            runner.assert_called_once()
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
            self.assertTrue(any("submitted request" in problem for problem in verdict["problems"]))
            mutated = scratch / "mutated-admission"
            shutil.copytree(raw_a.parent, mutated)
            document = json.loads((mutated / "artifact-admission.json").read_text())
            document["effective_request_sha256"] = "0" * 64
            (mutated / "artifact-admission.json").write_text(json.dumps(document))
            verdict = capture.verify(mutated / "metal-live")
            self.assertFalse(verdict["ok"])
            self.assertTrue(any("effective request" in problem for problem in verdict["problems"]))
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
            (orphan / "metal-live").mkdir(parents=True)
            (orphan / "artifacts").mkdir()
            shutil.copyfile(snapshot_a, orphan / "artifacts/libeu4-metal-live.dylib")
            orphan_request = json.loads((raw_a / "request.json").read_text())
            orphan_request["library"]["path"] = str(
                orphan / "artifacts/libeu4-metal-live.dylib")
            orphan_bytes = (json.dumps(orphan_request, indent=2, sort_keys=True) + "\n").encode()
            (orphan / "metal-live/request.json").write_bytes(orphan_bytes)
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
            malformed_library = scratch / "req-bad-library"
            malformed_library.mkdir()
            (malformed_library / "request.json").write_text(json.dumps(
                {**request, "library": []}, indent=2, sort_keys=True) + "\n")
            with self.assertRaisesRegex(capture.CaptureError, "library"):
                capture._acquire(malformed_library, operator)

            output.write_bytes(b"candidate-copy-error")
            error_request = scratch / "req-copy-error"
            capture.prepare(error_request, executable=exe, library=output, metal=True)
            real_root = artifacts.retained_root
            roots: list[Path] = []

            def tracked_root(*args, **kwargs):
                value = real_root(*args, **kwargs)
                roots.append(value)
                return value

            with mock.patch.object(artifacts, "retained_root", side_effect=tracked_root), \
                    mock.patch.object(capture.shutil, "copyfile",
                                      side_effect=OSError("copy failed")):
                with self.assertRaises(OSError):
                    capture._acquire(error_request, operator)
            self.assertTrue(roots and not roots[0].exists())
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
            capture._verify_request(effective_a, problems, current=True)
            self.assertFalse(problems)
            snapshot_a.write_bytes(b"tampered")
            problems = []
            capture._verify_request(effective_a, problems, current=True)
            self.assertIn("the installed library does not match its retained digest", problems)


    def test_candidate_dependency_policy(self):
        artifacts.dependency_closure(
            ["/System/Library/Frameworks/Metal.framework/Versions/A/Metal",
             "/usr/lib/libSystem.B.dylib"])
        for dependency in ("/tmp/evil.dylib", "@rpath/evil.dylib"):
            with self.assertRaisesRegex(artifacts.Refused,
                                        "unadmitted executable dependency"):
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
        observation.mkdir(parents=True)
        (observation / "milestone-report.json").write_text("{}")
        build = scratch / "candidate/.build"
        association_root = build / "association"
        program = association_root / "program-0"
        program.mkdir(parents=True)
        msl = b"// msl\n"
        (program / "shared.metal").write_bytes(msl)
        document = {
            "format_version": 2,
            "stages": {
                "vertex": {"source": "shared.metal", "entry_point": "vertex_main",
                           "original_sha256": sha256_bytes(b"vertex-source"),
                           "msl_sha256": sha256_bytes(msl)},
                "fragment": {"source": "shared.metal", "entry_point": "fragment_main",
                             "original_sha256": sha256_bytes(b"fragment-source"),
                             "msl_sha256": sha256_bytes(msl)},
            },
            "attributes": {"in_POSITION": {"location": 0, "components": 3}},
            "samplers": [],
        }
        (program / "program.json").write_text(json.dumps(document))
        association = {
            "format_version": 1, "synthetic": False,
            "observation": {"directory": str(observation),
                            "report_sha256": sha256_file(observation / "milestone-report.json")},
            "programs": [{
                "program": 0, "artifact": "program-0/program.json",
                "document_sha256": sha256_file(program / "program.json"),
                "vertex_sha256": sha256_bytes(b"vertex-source"),
                "fragment_sha256": sha256_bytes(b"fragment-source"),
                "engine_attributes_sha256": sha256_bytes(b"interface"),
                "storage_uniform_bound": 0,
            }],
        }
        (association_root / "association.json").write_text(json.dumps(association))
        association_sha = sha256_file(association_root / "association.json")
        exe = scratch / "eu4"
        exe.write_bytes(b"exe")
        output = build / "x86_64/libeu4-metal-live.dylib"
        output.parent.mkdir(parents=True)
        output.write_bytes(b"lib")
        request_dir = scratch / "req"
        prepared = capture.prepare(request_dir, executable=exe, library=output, metal=True,
                                   checkpoint=True, prepared_programs=association_root)
        binding = {"path": str(output.resolve()), "root": str(build.resolve()),
                   "workspace": str((scratch / "candidate").resolve())}
        submitted = (request_dir / "request.json").read_bytes()
        association_bytes = (association_root / "association.json").read_bytes()
        (association_root / "association.json").write_bytes(association_bytes + b" ")
        with self.assertRaisesRegex(capture.CaptureError, "missing or differs"):
            capture._association_closure(association_root, association_sha)
        (association_root / "association.json").write_bytes(association_bytes)
        root = scratch / "acquisition"
        root.mkdir()
        with (mock.patch.object(artifacts, "evidence_root", return_value=evidence),
              mock.patch.object(artifacts, "verify_dependencies")):
            effective, effective_bytes, admission = capture._candidate_snapshot(
                prepared, binding, submitted, root)
        retained = Path(effective["prepared_programs"]["directory"])
        self.assertEqual(effective["prepared_programs"]["association_sha256"], association_sha)
        self.assertEqual(admission["prepared_programs"], {
            "directory": str(retained), "association_sha256": association_sha, "reused": False})
        reused_root = evidence / "research/association-reused"
        shutil.copytree(association_root, reused_root)
        reused_request = scratch / "req-reused"
        reused = capture.prepare(reused_request, executable=exe, library=output, metal=True,
                                 checkpoint=True, prepared_programs=reused_root)
        reused_acquisition = scratch / "acquisition-reused"
        reused_acquisition.mkdir()
        with (mock.patch.object(artifacts, "evidence_root", return_value=evidence),
              mock.patch.object(artifacts, "verify_dependencies")):
            effective_reused, _bytes, admission_reused = capture._candidate_snapshot(
                reused, binding, (reused_request / "request.json").read_bytes(),
                reused_acquisition)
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
        capture._verify_request(effective, problems, current=False)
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
                   "library": library, "selection": {"initialization_only": True}}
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
