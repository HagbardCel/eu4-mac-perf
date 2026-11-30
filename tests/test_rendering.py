"""Rendering behaviour of the maintained backends against retained evidence."""

from __future__ import annotations

import unittest

import numpy as np

from tests import support
from tools.compare import compare_pixels
from tools import evidence


class RenderingTest(unittest.TestCase):
    def setUp(self):
        self.binary = support.require_executable(self)

    def replay(self, workload: str, backend: str):
        input_dir = support.require_workload(self, workload)
        out = input_dir.parent / f"out-{backend}"
        report = support.run_replay(self.binary, backend, input_dir, out)
        self.assertEqual(report.get("execution"), "completed", report)
        return out / "result.bgra", report

    def reference(self, workload: str, member: str) -> dict:
        return evidence.reference(workload, member)

    def test_synthetic_gl_is_exact(self):
        result, _report = self.replay("synthetic-gl", "gl")
        reference = self.reference("synthetic-gl", "expected.bgra")
        statistics = compare_pixels(
            reference["data"], result.read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"], reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="lower_left")
        self.assertTrue(statistics["exact"], statistics)
        self.assertEqual(statistics["pixels"], 16)

    def test_authentic_offscreen_gl_is_exact(self):
        result, report = self.replay("offscreen", "gl")
        reference = self.reference("offscreen", "post.bgra")
        seed = self.reference("offscreen", "pre.bgra")
        statistics = compare_pixels(
            reference["data"], result.read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"], reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="lower_left")
        self.assertTrue(statistics["exact"], statistics)
        self.assertEqual(statistics["pixels"], 482112)
        self.assertEqual(report["driver"]["vendor"], "Apple")
        changed = compare_pixels(
            seed["data"], result.read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=seed["layout"], reference_origin=seed["origin"],
            actual_layout="BGRA8", actual_origin="lower_left")
        self.assertEqual(changed["mismatched_pixels"], 482112)

    def test_authentic_sprite_metal_is_exact_and_deterministic(self):
        first, _report = self.replay("sprite", "metal")
        second, _report = self.replay("sprite", "metal")
        self.assertEqual(first.read_bytes(), second.read_bytes())
        reference = self.reference("sprite", "post.bgra")
        seed = self.reference("sprite", "pre.bgra")
        statistics = compare_pixels(
            reference["data"], first.read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"], reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="top_left")
        self.assertTrue(statistics["exact"], statistics)
        self.assertEqual(statistics["pixels"], 1930176)
        changed = compare_pixels(
            seed["data"], first.read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=seed["layout"], reference_origin=seed["origin"],
            actual_layout="BGRA8", actual_origin="top_left")
        self.assertEqual(changed["mismatched_pixels"], 157254)

    def test_corrupted_sampled_texture_is_detected(self):
        directory, document = support.copy_workload("sprite")
        texture = document["textures"][0]["levels"][0]
        blob = directory / next(resource["blob"] for resource in document["resources"]
                                if resource["id"] == texture["data"])
        body = bytearray(blob.read_bytes())
        for index in range(0, len(body), 4):
            body[index] ^= 0xFF
        blob.write_bytes(bytes(body))
        support.recompute_resource_hashes(directory, document)
        support.write_workload(directory, document)
        report = support.run_replay(self.binary, "metal", directory,
                                    directory.parent / "corrupted")
        self.assertEqual(report.get("execution"), "completed", report)
        reference = self.reference("sprite", "post.bgra")
        statistics = compare_pixels(
            reference["data"], (directory.parent / "corrupted/result.bgra").read_bytes(),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"], reference_origin=reference["origin"],
            actual_layout="BGRA8", actual_origin="top_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_unimplemented_render_state_is_unsupported(self):
        directory, document = support.copy_workload("sprite")
        document["state"]["depth"]["test"] = True
        support.write_workload(directory, document)
        report = support.run_replay(self.binary, "metal", directory,
                                    directory.parent / "unsupported")
        self.assertEqual(report.get("execution"), "unsupported", report)
        self.assertNotEqual(report.get("exit_code"), 0)

    def test_comparison_detects_one_alpha_byte(self):
        directory, _document = support.copy_workload("sprite")
        reference = self.reference("sprite", "post.bgra")
        actual = bytearray(reference["data"])
        actual[3] ^= 0x01
        statistics = compare_pixels(
            reference["data"], bytes(actual),
            width=reference["width"], height=reference["height"],
            reference_layout=reference["layout"], reference_origin=reference["origin"],
            actual_layout=reference["layout"], actual_origin=reference["origin"])
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)

    def test_canonicalisation_is_not_a_difference(self):
        reference = self.reference("sprite", "post.bgra")
        body = reference["data"]
        width, height = reference["width"], reference["height"]
        pixels = np.frombuffer(body, dtype=np.uint8).reshape(height, width, 4)
        swizzled = pixels[:, :, [2, 1, 0, 3]][::-1]
        statistics = compare_pixels(
            body, swizzled.tobytes(), width=width, height=height,
            reference_layout="BGRA8", reference_origin="lower_left",
            actual_layout="RGBA8", actual_origin="top_left")
        self.assertTrue(statistics["exact"], statistics)


if __name__ == "__main__":
    unittest.main()
