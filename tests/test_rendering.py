"""Rendering behaviour of the maintained backends against retained evidence.

Each execution writes into a directory this test owns. Comparisons are exact;
a failing image, an unsupported state and a missing prerequisite stay
distinguishable.
"""

from __future__ import annotations

import unittest

import numpy as np

from tests import support
from tools import evidence
from tools.compare import compare_pixels, changed_pixels


class RenderingTest(support.EvidenceUntouched):
    def setUp(self):
        super().setUp()
        self.binary = support.require_executable(self)

    def replay(self, workload: str, backend: str, *, typed: bool = False):
        input_dir = support.require_workload(self, workload)
        out = support.scratch(self, prefix=f"{workload}-{backend}-")
        report = support.run_replay(self.binary, backend, input_dir, out,
                                    typed=typed)
        self.assertEqual(report.get("execution"), "completed", report)
        return out / "result.bgra", report

    def reference(self, workload: str, member: str) -> dict:
        return evidence.reference(workload, member)

    def assert_exact(self, reference: dict, actual: bytes, *, actual_origin: str):
        statistics = compare_pixels(
            reference["data"], actual, width=reference["width"],
            height=reference["height"], reference_layout=reference["layout"],
            reference_origin=reference["origin"], actual_layout="BGRA8",
            actual_origin=actual_origin)
        self.assertTrue(statistics["exact"], statistics)
        return statistics

    def test_synthetic_gl_is_exact(self):
        result, _report = self.replay("synthetic-gl", "gl")
        statistics = self.assert_exact(self.reference("synthetic-gl", "expected.bgra"),
                                       result.read_bytes(), actual_origin="lower_left")
        self.assertEqual(statistics["pixels"], 16)

    def test_authentic_offscreen_gl_is_exact(self):
        result, report = self.replay("offscreen", "gl")
        reference = self.reference("offscreen", "post.bgra")
        statistics = self.assert_exact(reference, result.read_bytes(),
                                       actual_origin="lower_left")
        self.assertEqual(statistics["pixels"], 482112)
        self.assertEqual(report["driver"]["vendor"], "Apple")
        seed = self.reference("offscreen", "pre.bgra")
        self.assertEqual(
            changed_pixels(seed["data"], result.read_bytes(),
                           width=seed["width"], height=seed["height"],
                           layout=seed["layout"], origin=seed["origin"]),
            482112)

    def test_authentic_sprite_metal_is_exact_and_deterministic(self):
        first, _report = self.replay("sprite", "metal")
        second, _report = self.replay("sprite", "metal")
        # Distinct directories: this compares two independently retained outputs.
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        reference = self.reference("sprite", "post.bgra")
        seed = self.reference("sprite", "pre.bgra")
        self.assert_exact(reference, first.read_bytes(), actual_origin="top_left")
        expected = seed["data"]
        actual = first.read_bytes()
        before = compare_pixels(expected, actual, width=seed["width"],
                                height=seed["height"],
                                reference_layout=seed["layout"],
                                reference_origin=seed["origin"],
                                actual_layout="BGRA8", actual_origin="top_left")
        self.assertEqual(before["mismatched_pixels"], 157254)

    def test_typed_workload_matches_loaded_workload(self):
        loaded, _report = self.replay("synthetic-gl", "gl")
        typed, report = self.replay("synthetic-gl", "gl", typed=True)
        self.assertTrue(report.get("typed"), report)
        self.assertEqual(loaded.read_bytes(), typed.read_bytes())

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
            "sRGB target": ("metal", "sprite",
                            lambda document: document["target"].__setitem__(
                                "srgb", True)),
            "alpha test": ("metal", "sprite",
                           lambda document: document["state"].__setitem__(
                               "gl_state", {
                                   "polygon": {"mode": [6914, 6914],
                                               "offset_fill": False,
                                               "offset_factor": 0.0,
                                               "offset_units": 0.0},
                                   "alpha_test": {"enabled": True, "func": 518,
                                                  "ref": 1.0},
                                   "dither": True, "multisample": True,
                                   "framebuffer_srgb": False,
                                   "logic_op": {"enabled": False, "mode": 0},
                                   "cull": {"mode": 1029, "front": 2304},
                                   "depth": {"near": 0.0, "far": 1.0},
                                   "stencil": {"func": 519, "ref": 0,
                                               "value_mask": 4294967295,
                                               "write_mask": 4294967295,
                                               "fail": 7680, "zfail": 7680,
                                               "zpass": 7680},
                               })),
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
