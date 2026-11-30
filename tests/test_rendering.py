"""Rendering behaviour: the direct-native control, texture sensitivity, Metal
refusals, and the exact comparison contract.

Retained reference comparisons themselves are established by mandatory
independent qualification; these tests cover the interfaces around them.
"""

from __future__ import annotations

import subprocess
import unittest

from tests import support
from tools import evidence
from tools.compare import compare_pixels


class RenderingTests(unittest.TestCase):
    def test_direct_native_workload_matches_serialized_execution(self):
        support.require_hosts(self)
        direct = support.require_direct(self)
        fixture = support.REPO_ROOT / "tests/fixtures/tiny-gl"
        serialized_dir = support.scratch(self)
        serialized = support.run_replay("gl", fixture, serialized_dir)
        self.assertEqual(serialized["exit_code"], 0, serialized)
        self.assertEqual(serialized["execution"], "completed", serialized)
        direct_dir = support.scratch(self)
        completed = subprocess.run(
            [str(direct), "--input", str(fixture), "--out", str(direct_dir)],
            capture_output=True, text=True)
        # The host also executes its validation-only refusal controls.
        self.assertEqual(completed.returncode, 0, completed.stderr)
        expected = bytes([0, 0, 255, 255]) * 16
        self.assertEqual((serialized_dir / "result.bgra").read_bytes(), expected)
        self.assertEqual((direct_dir / "result.bgra").read_bytes(), expected)

    def test_corrupted_sampled_texture_is_detected(self):
        support.require_hosts(self)
        support.require_workload(self, "sprite")
        workspace = support.scratch(self)
        directory, document = support.copy_workload("sprite", workspace)
        texture = document["textures"][0]["levels"][0]
        blob = directory / next(resource["blob"] for resource in document["resources"]
                                if resource["id"] == texture["data"])
        body = bytearray(blob.read_bytes())
        for index in range(0, len(body), 4):
            body[index] ^= 0xFF
        blob.write_bytes(bytes(body))
        support.recompute_resource_hashes(directory, document)
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = support.run_replay("metal", directory, out)
        self.assertEqual(report["exit_code"], 0, report)
        reference = evidence.reference("sprite", "post.bgra")
        statistics = compare_pixels(
            reference["data"], (out / "result.bgra").read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"],
            reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="top_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_metal_refuses_unsupported_state(self):
        support.require_hosts(self)
        support.require_workload(self, "sprite")
        cases = {
            "depth testing": (lambda document: document["state"]["depth"].__setitem__(
                "test", True), "depth"),
            "scissor beyond the target": (
                lambda document: document["state"].__setitem__(
                    "scissor", {"enabled": True, "box": [0, 0, 2000, 100]}),
                "scissor"),
            "sRGB target": (lambda document: document["target"].__setitem__(
                "srgb", True), "srgb"),
            "culling without the admitted assumption": (
                lambda document: document["state"]["cull"].pop("effect_unobserved"),
                "cull"),
        }
        for name, (mutate, fragment) in cases.items():
            with self.subTest(case=name):
                workspace = support.scratch(self)
                directory, document = support.copy_workload("sprite", workspace)
                mutate(document)
                support.write_workload(directory, document)
                report = support.run_replay("metal", directory,
                                            support.scratch(self))
                self.assertEqual(report["exit_code"], 3, report)
                self.assertIn(fragment, report.get("reason", "").lower())

    def test_comparator_is_exact_and_preserves_alpha(self):
        rgba = bytes([10, 20, 30, 40, 50, 60, 70, 80,
                      90, 100, 110, 120, 130, 140, 150, 160])
        bgra = bytes([110, 100, 90, 120, 150, 140, 130, 160,
                      30, 20, 10, 40, 70, 60, 50, 80])
        statistics = compare_pixels(
            rgba, bgra, width=2, height=2, reference_layout="RGBA8",
            reference_origin="lower_left", actual_layout="BGRA8",
            actual_origin="lower_left")
        self.assertTrue(statistics["exact"], statistics)
        perturbed = bytearray(bgra)
        perturbed[3] ^= 0x01
        statistics = compare_pixels(
            rgba, bytes(perturbed), width=2, height=2, reference_layout="RGBA8",
            reference_origin="lower_left", actual_layout="BGRA8",
            actual_origin="lower_left")
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["mismatched_channels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)
        self.assertEqual(statistics["max_channel_error"], 1)


if __name__ == "__main__":
    unittest.main()
