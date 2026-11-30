"""Rendering behaviour of the maintained backends against retained evidence.

Each execution writes into a directory this test owns. Comparisons are exact;
a failing image, an unsupported state and a missing prerequisite stay
distinguishable.
"""

from __future__ import annotations

import subprocess
import unittest

import numpy as np

from tests import support
from tools import evidence
from tools.compare import compare_pixels


class RenderingTest(unittest.TestCase):
    def setUp(self):
        self.binary = support.require_executable(self)

    def replay(self, workload: str, backend: str):
        input_dir = support.require_workload(self, workload)
        out = support.scratch(self, prefix=f"{workload}-{backend}-")
        report = support.run_replay(self.binary, backend, input_dir, out)
        self.assertEqual(report.get("execution"), "completed", report)
        return out / "result.bgra", report

    def reference(self, workload: str, member: str) -> dict:
        return evidence.reference(workload, member)

    def test_evidence_root_is_preserved_by_execution(self):
        before = support.evidence_listing()
        self.replay("synthetic-gl", "gl")
        self.replay("offscreen", "gl")
        self.assertEqual(support.evidence_listing(), before)

    def assert_exact(self, reference: dict, actual: bytes, *, actual_origin: str):
        statistics = compare_pixels(
            reference["data"], actual, width=reference["width"],
            height=reference["height"], reference_layout=reference["layout"],
            reference_origin=reference["origin"], actual_layout="BGRA8",
            actual_origin=actual_origin)
        self.assertTrue(statistics["exact"], statistics)
        return statistics

    def test_retained_references_are_reproduced_exactly(self):
        cases = {
            "synthetic-gl": ("gl", "expected.bgra", "lower_left", 16, None),
            "offscreen": ("gl", "post.bgra", "lower_left", 482112, 482112),
            "sprite": ("metal", "post.bgra", "top_left", 1930176, 157254),
        }
        for workload, (backend, member, origin, pixels, contribution) in cases.items():
            with self.subTest(workload=workload):
                result, report = self.replay(workload, backend)
                reference = self.reference(workload, member)
                statistics = self.assert_exact(reference, result.read_bytes(),
                                               actual_origin=origin)
                self.assertEqual(statistics["pixels"], pixels)
                if contribution is None:
                    continue
                seed = self.reference(workload, "pre.bgra")
                before = compare_pixels(
                    seed["data"], result.read_bytes(), width=seed["width"],
                    height=seed["height"], reference_layout=seed["layout"],
                    reference_origin=seed["origin"], actual_layout="BGRA8",
                    actual_origin=origin)
                self.assertEqual(before["mismatched_pixels"], contribution)
                if backend == "gl":
                    self.assertEqual(report["driver"]["vendor"], "Apple")

    def test_metal_execution_is_deterministic(self):
        first, _report = self.replay("sprite", "metal")
        second, _report = self.replay("sprite", "metal")
        # Distinct directories: this compares two independently retained outputs.
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_direct_native_workload_matches_serialized_execution(self):
        direct = support.require_direct(self)
        fixture = support.REPO_ROOT / "tests/fixtures/tiny-gl"
        serialized = support.scratch(self, prefix="serialized-")
        direct_out = support.scratch(self, prefix="direct-")
        report = support.run_replay(self.binary, "gl", fixture, serialized)
        self.assertEqual(report.get("execution"), "completed", report)
        completed = subprocess.run(
            [str(direct), "--input", str(fixture), "--out", str(direct_out)],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((serialized / "result.bgra").read_bytes(),
                         (direct_out / "result.bgra").read_bytes())

    def test_corrupted_sampled_texture_is_detected(self):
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
        out = workspace / "corrupted"
        report = support.run_replay(self.binary, "metal", directory, out)
        self.assertEqual(report.get("execution"), "completed", report)
        reference = self.reference("sprite", "post.bgra")
        statistics = compare_pixels(
            reference["data"], (out / "result.bgra").read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"],
            reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="top_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_unsupported_render_state_is_refused(self):
        cases = {
            "depth test": ("metal", "sprite",
                           lambda document: document["state"]["depth"].__setitem__(
                               "test", True)),
            "scissor outside the target": ("metal", "sprite",
                                           lambda document: document["state"].__setitem__(
                                               "scissor", {"enabled": True,
                                                           "box": [0, 0, 2000, 100]})),
            "sRGB target": ("metal", "sprite",
                            lambda document: document["target"].__setitem__(
                                "srgb", True)),
            "alpha test": ("metal", "sprite",
                           lambda document: document["state"].__setitem__(
                               "gl_state", {**support.fixture_gl_state(),
                                            "alpha_test": {"enabled": True,
                                                           "func": 518, "ref": 1.0}})),
        }
        for name, (backend, workload, mutate) in cases.items():
            with self.subTest(case=name):
                workspace = support.scratch(self)
                directory, document = support.copy_workload(workload, workspace)
                mutate(document)
                support.write_workload(directory, document)
                report = support.run_replay(self.binary, backend, directory,
                                            workspace / "out")
                self.assertEqual(report.get("execution"), "unsupported", report)

    def test_metal_refuses_culling_without_the_recorded_assumption(self):
        workspace = support.scratch(self)
        directory, document = support.copy_workload("sprite", workspace)
        document["state"]["cull"].pop("effect_unobserved")
        support.write_workload(directory, document)
        report = support.run_replay(self.binary, "metal", directory,
                                    workspace / "out")
        self.assertEqual(report.get("execution"), "unsupported", report)

    def test_comparison_detects_one_alpha_byte(self):
        reference = self.reference("sprite", "post.bgra")
        actual = bytearray(reference["data"])
        actual[3] ^= 0x01
        statistics = compare_pixels(
            reference["data"], bytes(actual), width=reference["width"],
            height=reference["height"], reference_layout=reference["layout"],
            reference_origin=reference["origin"],
            actual_layout=reference["layout"], actual_origin=reference["origin"])
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)

    def test_canonicalisation_is_not_a_difference(self):
        reference = self.reference("sprite", "post.bgra")
        width, height = reference["width"], reference["height"]
        pixels = np.frombuffer(reference["data"], dtype=np.uint8).reshape(
            height, width, 4)
        swizzled = pixels[:, :, [2, 1, 0, 3]][::-1]
        statistics = compare_pixels(
            reference["data"], swizzled.tobytes(), width=width, height=height,
            reference_layout="BGRA8", reference_origin="lower_left",
            actual_layout="RGBA8", actual_origin="top_left")
        self.assertTrue(statistics["exact"], statistics)


if __name__ == "__main__":
    unittest.main()
