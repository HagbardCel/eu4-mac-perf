"""The serialized workload contract rejects malformed and unsupported input.

These use the checked-in public fixture, so structural correctness is testable
without private evidence. Every case mutates a copy and asks the real loader.
"""

from __future__ import annotations

import unittest

from tests import support


class WorkloadContractTest(unittest.TestCase):
    def setUp(self):
        self.hosts = support.require_hosts(self)
        self.workspace = support.scratch(self)

    def load(self, mutate):
        directory, document = support.copy_fixture(self.workspace)
        mutate(document)
        support.write_workload(directory, document)
        return support.run_replay(self.hosts, "gl", directory,
                                  self.workspace / "out")

    def assert_status(self, mutate, status):
        report = self.load(mutate)
        self.assertEqual(report.get("execution"), status, report)
        if status != "completed":
            self.assertNotEqual(report.get("exit_code"), 0, report)

    def test_public_fixture_is_accepted_and_renders(self):
        report = self.load(lambda document: None)
        self.assertEqual(report.get("execution"), "completed", report)
        pixels = (self.workspace / "out/result.bgra").read_bytes()
        self.assertEqual(len(pixels), 64)
        self.assertTrue(all(pixels[i:i + 3] == bytes([0, 0, 255]) and
                            pixels[i + 3] == 255 for i in range(0, 64, 4)))

    def test_malformed_inputs_are_rejected(self):
        cases = {
            "mistyped uniforms collection":
                lambda document: document.__setitem__("uniforms", {}),
            "mistyped textures collection":
                lambda document: document.__setitem__("textures", "none"),
            "absolute blob path":
                lambda document: document["resources"][0].__setitem__(
                    "blob", "/etc/passwd"),
            "directory traversal":
                lambda document: document["resources"][0].__setitem__(
                    "blob", "../outside.bgra"),
            "missing viewport":
                lambda document: document["state"].pop("viewport"),
            "wrong digest":
                lambda document: document["resources"][0].__setitem__(
                    "sha256", "0" * 64),
            "wrong byte count":
                lambda document: document["resources"][0].__setitem__(
                    "bytes", document["resources"][0]["bytes"] + 4),
            "duplicate resource identity":
                lambda document: document["resources"][1].__setitem__(
                    "id", document["resources"][0]["id"]),
            "duplicate attribute location":
                lambda document: document["attributes"].append(
                    dict(document["attributes"][0])),
            "attribute span outside its buffer":
                lambda document: document["attributes"][0].__setitem__("stride", 4096),
            "unknown layout":
                lambda document: document["target"]["initial_color"].__setitem__(
                    "layout", "RGB565"),
            "inconsistent uniform payload":
                lambda document: document["uniforms"].append(
                    {"name": "TINT", "type": "float", "components": 4,
                     "elements": 4, "buffer": "vertex-buffer"}),
            "depth attachment without a captured seed":
                lambda document: document["target"].__setitem__("depth_bits", 32),
            "no draw description":
                lambda document: document.pop("draw"),
            "empty viewport":
                lambda document: document["state"].__setitem__(
                    "viewport", [0, 0, 0, 0]),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                self.assert_status(mutate, "invalid_input")

    def test_unsupported_operations_are_refused(self):
        def texture(document, internal_format):
            document["textures"] = [{
                "unit": 0, "target": 0x0DE1, "target_name": "2D",
                "min_filter": 9729, "mag_filter": 9729,
                "wrap_s": 33071, "wrap_t": 33071,
                "levels": [{"level": 0, "width": 2, "height": 2,
                            "internal_format": internal_format,
                            "layout": "RGBA8", "compressed": False,
                            "row_stride": 8, "data": "vertex-buffer"}],
            }]
            document["samplers"] = [{"name": "MapTexture", "unit": 0}]

        cases = {
            "missing captured gl state":
                lambda document: document["state"].pop("gl_state"),
            "integer attribute":
                lambda document: document["attributes"][0].__setitem__("integer", True),
            "indexed draw":
                lambda document: document["draw"].__setitem__("indexed", True),
            "instanced draw":
                lambda document: document["draw"].__setitem__("instance_count", 2),
            "unvalidated float texture":
                lambda document: texture(document, 0x881A),
            "compressed texture level":
                lambda document: (texture(document, 0x8058),
                                  document["textures"][0]["levels"][0].__setitem__(
                                      "compressed", True)),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                self.assert_status(mutate, "unsupported")


if __name__ == "__main__":
    unittest.main()
