"""The serialized workload contract rejects malformed and unsupported input.

Every case mutates a copy of the checked-in public fixture and asks the real
loader.
"""

from __future__ import annotations

import unittest

from tests import support


class WorkloadContractTests(unittest.TestCase):
    def setUp(self):
        support.require_tools(self, hosts=True)

    def assert_refused(self, mutate, status, reason):
        directory, document = support.copy_fixture(support.scratch(self))
        mutate(document)
        support.write_workload(directory, document)
        report = support.run_replay("gl", directory, support.scratch(self))
        detail = report.get("reason", "").lower()
        self.assertEqual((report.get("execution"), report["exit_code"]),
                         (status, {"invalid_input": 2, "unsupported": 3}[status]),
                         detail)
        self.assertIn(reason, detail)

    def test_malformed_inputs_are_rejected(self):
        external = support.scratch(self, prefix="outside-") / "seed-copy.bgra"
        external.write_bytes((support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())

        def uniform_payload(document):
            document["uniforms"].append({"name": "COLOR", "type": "float",
                                         "components": 4, "elements": 2,
                                         "buffer": "vertex-buffer"})

        cases = {
            "mistyped uniforms collection": (lambda d: d.__setitem__("uniforms", {}),
                                             "array"),
            "missing viewport": (lambda d: d["state"].pop("viewport"), "viewport"),
            "incorrect resource digest": (
                lambda d: d["resources"][0].__setitem__("sha256", "0" * 64), "sha256"),
            "incorrect resource byte count": (
                lambda d: d["resources"][0].__setitem__(
                    "bytes", d["resources"][0]["bytes"] + 4), "bytes"),
            "duplicate resource declaration": (
                lambda d: d["resources"].append(dict(d["resources"][0])), "duplicate"),
            "attribute span beyond its buffer": (
                lambda d: d["attributes"][0].__setitem__("stride", 4096), "span"),
            "invalid image layout": (
                lambda d: d["target"]["initial_color"].__setitem__(
                    "layout", "RGB565"), "layout"),
            "inconsistent uniform payload size": (uniform_payload, "payload size"),
            "depth attachment without a captured seed": (
                lambda d: d["target"].__setitem__("depth_bits", 32), "depth seed"),
            "resource path outside the input": (
                lambda d: d["resources"][0].__setitem__("blob", str(external)),
                "unconfined"),
            "undeclared uniform buffer": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "float", "components": 4,
                     "elements": 1, "buffer": "not-a-resource"}), "uniform 0"),
        }
        for name, (mutate, reason) in cases.items():
            with self.subTest(case=name):
                self.assert_refused(mutate, "invalid_input", reason)

    def test_unsupported_operations_are_refused(self):
        def texture(document, internal_format, compressed=False):
            document["textures"] = [{
                "unit": 0, "target": 0x0DE1, "target_name": "2D",
                "min_filter": 9729, "mag_filter": 9729,
                "wrap_s": 33071, "wrap_t": 33071,
                "levels": [{"level": 0, "width": 2, "height": 2,
                            "internal_format": internal_format, "layout": "RGBA8",
                            "compressed": compressed, "row_stride": 8,
                            "data": "vertex-buffer"}]}]

        cases = {
            "missing captured gl state": (lambda d: d["state"].pop("gl_state"),
                                          "captured gl render state"),
            "integer attribute": (
                lambda d: d["attributes"][0].__setitem__("integer", True), "integer"),
            "indexed draw": (lambda d: d["draw"].__setitem__("indexed", True),
                             "indexed"),
            "instanced draw": (lambda d: d["draw"].__setitem__("instance_count", 2),
                               "instance"),
            "floating-point texture": (lambda d: texture(d, 0x881A), "internal format"),
            "compressed texture": (lambda d: texture(d, 0x8058, True), "compressed"),
            "unsupported uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "vec4", "components": 4,
                     "elements": 1, "buffer": "vertex-buffer"}), "uniform 0"),
        }
        for name, (mutate, reason) in cases.items():
            with self.subTest(case=name):
                self.assert_refused(mutate, "unsupported", reason)
