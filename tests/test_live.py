"""E.3a live-Metal controls: the native host exercises the shim, live adapter
and pure-C++ init seam without launching EU4; the process-owner tests cover
the Metal admission paths reachable without a launch. The monitoring and
settlement lifecycle is shared with the GL capture path whose tests live in
tests/test_capture.py."""

from __future__ import annotations

from pathlib import Path
import subprocess
import unittest

from tests import support
from tools import original_process

HOST_CONTROLS = ("site_table", "nil_layer", "adopt_shutdown", "fallback_reserve",
                 "fill_postconditions", "cleanup_once", "depth_record_b1",
                 "settings_walk", "guards")


class LiveMetalTests(unittest.TestCase):
    def test_host_controls(self):
        host = support.build("arm64") / "eu4-live-host"
        if not host.is_file():
            self.skipTest(f"live host is not built: {host}")
        result = subprocess.run([str(host)], capture_output=True, text=True,
                                timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for control in HOST_CONTROLS:
            self.assertIn(f"PASS {control}", result.stdout)
        self.assertIn("0 failures", result.stdout)

    def test_metal_config_contract(self):
        prepared = {"executable": {"sha256": "exe-sha"},
                    "library": {"sha256": "lib-sha"}}
        config = original_process._metal_live_config(Path("/tmp/report.json"),
                                                     prepared)
        self.assertEqual(config["schema"], "eu4-metal-live/v1")
        self.assertEqual(config["report_path"], "/tmp/report.json")
        self.assertEqual(config["executable_sha256"], "exe-sha")
        self.assertEqual(config["library_sha256"], "lib-sha")
        # E.3a admits no shader-dependent path and no checkpoint: every
        # checkpoint field stays at its disabled value.
        self.assertEqual(config["prepared_program_dir"], "")
        self.assertFalse(config["checkpoint_enabled"])
        self.assertFalse(config["omit_selected_op"])
        self.assertEqual(config["checkpoint_op_kind"], 0)
        self.assertEqual(config["checkpoint_target_role"], 0)
        self.assertEqual(config["match_ordinal"], 0)
        self.assertEqual(config["present_drain_timeout_ms"], 0)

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


if __name__ == "__main__":
    unittest.main()