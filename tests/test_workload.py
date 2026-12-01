"""The serialized workload contract rejects malformed and unsupported input.

Each case mutates a copy of the public fixture and asks the loader.
"""

from __future__ import annotations

import unittest

from tests import support
from tools.replay import replay


class WorkloadContractTests(unittest.TestCase):
    def setUp(self):
        support.host(self, "gl")

    def assert_refused(self, mutate, status, reason, prepare=None):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        if prepare is not None:
            prepare(directory)
        mutate(document)
        support.write_workload(directory, document)
        report = replay("gl", directory, support.scratch(self))
        detail = report.get("reason", "").lower()
        self.assertEqual((report.get("execution"), report["exit_code"]),
                         (status, {"invalid_input": 2, "unsupported": 3}[status]),
                         detail)
        self.assertIn(reason, detail)

    def test_invalid_and_unsupported_input_is_refused(self):
        external = support.scratch(self, prefix="outside-") / "seed-copy.bgra"
        external.write_bytes((support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())

        def symlinked_resource(directory):
            external = support.scratch(self, prefix="external-") / "seed.bgra"
            external.write_bytes(
                (support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())
            (directory / "blobs/link.bgra").symlink_to(external)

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
            "mistyped uniforms collection": (lambda d: d.__setitem__("uniforms", {}),
                                             "invalid_input", "array"),
            "missing viewport": (lambda d: d["state"].pop("viewport"),
                                 "invalid_input", "viewport"),
            "incorrect resource digest": (
                lambda d: d["resources"][0].__setitem__("sha256", "0" * 64),
                "invalid_input", "sha256"),
            "incorrect resource byte count": (
                lambda d: d["resources"][0].__setitem__(
                    "bytes", d["resources"][0]["bytes"] + 4), "invalid_input", "bytes"),
            "duplicate resource identity": (
                lambda d: d["resources"].append(dict(d["resources"][0])),
                "invalid_input", "duplicate"),
            "duplicate attribute location": (
                lambda d: d["attributes"].append(dict(d["attributes"][0])),
                "invalid_input", "duplicate attribute"),
            "attribute span beyond its buffer": (
                lambda d: d["attributes"][0].__setitem__("stride", 4096),
                "invalid_input", "span"),
            "invalid image layout": (
                lambda d: d["target"]["initial_color"].__setitem__("layout", "RGB565"),
                "invalid_input", "layout"),
            "inconsistent uniform payload size": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "float", "components": 4,
                     "elements": 2, "buffer": "vertex-buffer"}),
                "invalid_input", "payload size"),
            "depth attachment without a captured seed": (
                lambda d: d["target"].__setitem__("depth_bits", 32),
                "invalid_input", "depth seed"),
            "resource path outside the input": (
                lambda d: d["resources"][0].__setitem__("blob", str(external)),
                "invalid_input", "unconfined"),
            "missing captured gl state": (lambda d: d["state"].pop("gl_state"),
                                          "unsupported", "captured gl render state"),
            "integer attribute": (
                lambda d: d["attributes"][0].__setitem__("integer", True),
                "unsupported", "integer"),
            "indexed draw": (lambda d: d["draw"].__setitem__("indexed", True),
                             "unsupported", "indexed"),
            "instanced draw": (lambda d: d["draw"].__setitem__("instance_count", 2),
                               "unsupported", "instanced"),
            "floating-point texture": (lambda d: texture(d, 0x881A),
                                       "unsupported", "internal format"),
            "compressed texture": (lambda d: texture(d, 0x8058, True),
                                   "unsupported", "compressed"),
            "boolean supplied as an integer field": (
                lambda d: d["target"].__setitem__("width", True),
                "invalid_input", "required field"),
            "resource reached through a symlink": (
                lambda d: d["resources"][0].__setitem__("blob", "blobs/link.bgra"),
                "invalid_input", "symlink", symlinked_resource),
            "unsupported uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "vec4", "components": 4,
                     "elements": 1, "buffer": "vertex-buffer"}),
                "unsupported", "uniform 0"),
        }
        for name, entry in cases.items():
            with self.subTest(case=name):
                self.assert_refused(entry[0], entry[1], entry[2],
                                    entry[3] if len(entry) > 3 else None)
