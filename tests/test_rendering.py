"""Rendering behaviour around the retained qualification reference comparisons:
fixture execution, sampled-texture sensitivity, backend refusals, and the exact
comparison contract.
"""

from __future__ import annotations

import json
import subprocess
import unittest

from tests import support
from tools.compare import compare_pixels
from tools.evidence import root, sha256_file
from tools.replay import replay


class RenderingTests(unittest.TestCase):
    def test_public_fixture_rendering_contract(self):
        support.host(self, "gl")
        direct = support.direct(self)
        fixture = support.REPO_ROOT / "tests/fixtures/tiny-gl"
        expected = bytes([255, 255, 0, 255]) * 16
        digest = sha256_file(fixture / "blobs/vertex.bin")

        def execute(input_dir, out):
            report = replay("gl", input_dir, out)
            self.assertEqual(report["exit_code"], 0, report)
            rows = [json.loads(line) for line in report["stdout"].splitlines()
                    if line.strip()]
            post = [row for row in rows
                    if row["phase"] == "post" and row["transition"] == 0]
            self.assertEqual(len(post), 1, rows)
            return post[0]

        serialized_dir = support.scratch(self)
        post = execute(fixture, serialized_dir)
        self.assertEqual((serialized_dir / "result.bgra").read_bytes(), expected)
        self.assertEqual(post["submitted"], 1)
        attributes = post["attributes"]
        self.assertEqual(set(attributes), {"in_POSITION", "in_TINT"})
        for record in attributes.values():
            self.assertEqual(record["sha256"], digest)
        # Interleaved attributes over one declared resource share one GL buffer.
        shared = {record["buffer"] for record in attributes.values()}
        self.assertEqual(len(shared), 1, attributes)
        self.assertNotEqual(shared.pop(), 0)

        # The direct-native host must produce the same bytes.
        direct_dir = support.scratch(self)
        completed = subprocess.run(
            [str(direct), "--input", str(fixture), "--out", str(direct_dir)],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((direct_dir / "result.bgra").read_bytes(), expected)

        # Distinct declared identities stay distinct even with identical bytes.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        vertex = next(item for item in document["resources"]
                      if item["id"] == "vertex-buffer")
        document["resources"].append(dict(vertex, id="vertex-buffer-copy"))
        document["attributes"][1]["buffer"] = "vertex-buffer-copy"
        support.write_workload(directory, document)
        distinct_dir = support.scratch(self)
        distinct = execute(directory, distinct_dir)
        self.assertEqual((distinct_dir / "result.bgra").read_bytes(), expected)
        identities = {record["buffer"]
                      for record in distinct["attributes"].values()}
        self.assertEqual(len(identities), 2, distinct["attributes"])
        self.assertNotIn(0, identities)

        # Attachment storage format and framebuffer conversion are independent.
        directory, document = support.copy("tiny-gl", support.scratch(self))
        document["target"]["srgb"] = True
        document["target"]["internal_format"] = 0x8C43
        support.write_workload(directory, document)
        srgb = execute(directory, support.scratch(self))
        self.assertEqual(srgb["attachments"]["format"], 0x8C43)
        self.assertEqual(srgb["framebuffer_srgb"], 0)

    def test_corrupted_sampled_texture_is_detected(self):
        support.host(self, "metal")
        from validation import qualify

        if not (root() / "workloads/sprite/input").is_dir():
            self.skipTest("sprite evidence is absent")
        workload, _directory, reference, _seed, _identity = \
            qualify.verified_case_inputs(qualify.CASES["sprite"])
        width, height = workload["target"]["width"], workload["target"]["height"]
        directory, document = support.copy("sprite", support.scratch(self))
        texture = document["textures"][0]["levels"][0]
        resource = next(item for item in document["resources"]
                        if item["id"] == texture["data"])
        blob = directory / resource["blob"]
        body = bytearray(blob.read_bytes())
        for index in range(0, len(body), 4):
            body[index] ^= 0xFF
        blob.write_bytes(bytes(body))
        resource["sha256"] = sha256_file(blob)
        support.write_workload(directory, document)
        out = support.scratch(self)
        report = replay("metal", directory, out)
        self.assertTrue(report["ok"], report)
        expected = qualify.CASES["sprite"]["reference"]
        statistics = compare_pixels(
            reference, (out / "result.bgra").read_bytes(), width=width,
            height=height, reference_layout=expected["layout"],
            reference_origin=expected["origin"], actual_layout="BGRA8",
            actual_origin="top_left")
        self.assertFalse(statistics["exact"], statistics)
        self.assertGreater(statistics["mismatched_pixels"], 1000)

    def test_metal_refuses_unsupported_state(self):
        support.host(self, "metal")
        if not (root() / "workloads/sprite/input").is_dir():
            self.skipTest("sprite evidence is absent")
        cases = {
            "depth testing": (lambda d: d["state"]["depth"].__setitem__("test", True), "depth"),
            "scissor beyond the target": (lambda d: d["state"].__setitem__("scissor", {"enabled": True, "box": [0, 0, 2000, 100]}), "scissor"),
            "sRGB target": (lambda d: (d["target"].__setitem__("srgb", True),
                                       d["target"].__setitem__("internal_format", 35907)),
                            "srgb"),
            "culling without the assumption": (lambda d: d["state"]["cull"].pop("effect_unobserved"), "cull"),
            "texcoord interface mismatch": (lambda d: d["attributes"][1].__setitem__(
                "offset", 8), "sprite shader"),
            "position stride mismatch": (lambda d: d["attributes"][0].__setitem__(
                "stride", 16), "stride-20"),
            "unsupported blend factor": (
                lambda d: d["state"]["blend"].__setitem__("src_rgb", 0x8001),
                "blend state"),
            "additional uniform binding": (lambda d: d["uniforms"].append(
                {"name": "UNIFORM0[0]", "type": "float", "components": 4,
                 "elements": 7, "buffer": "constants"}), "individual uniform"),
            "additional named sampler": (lambda d: d["samplers"].append(
                {"name": "ExtraSampler", "unit": 0}), "exactly one sampler"),
            "incorrect sampler name": (lambda d: d["samplers"][0].__setitem__(
                "name", "OtherSampler"), "samples mapsampler"),
            "multisample target": (lambda d: d["target"].__setitem__(
                "samples", 4), "single-sample"),
        }
        for name, (mutate, fragment) in cases.items():
            with self.subTest(case=name):
                support.refused(self, "sprite", "metal", mutate, "unsupported",
                                fragment)

    def test_comparator_is_exact_and_preserves_alpha(self):
        rgba = bytes([10, 20, 30, 40, 50, 60, 70, 80,
                      90, 100, 110, 120, 130, 140, 150, 160])
        bgra = bytes([110, 100, 90, 120, 150, 140, 130, 160,
                      30, 20, 10, 40, 70, 60, 50, 80])

        def compare(actual: bytes) -> dict:
            return compare_pixels(
                rgba, actual, width=2, height=2, reference_layout="RGBA8",
                reference_origin="top_left", actual_layout="BGRA8",
                actual_origin="lower_left")

        self.assertTrue(compare(bgra)["exact"])
        perturbed = bytearray(bgra)
        perturbed[3] ^= 0x01
        statistics = compare(bytes(perturbed))
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["mismatched_channels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)
        self.assertEqual(statistics["max_channel_error"], 1)
