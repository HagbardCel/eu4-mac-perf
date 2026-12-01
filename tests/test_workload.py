"""The serialized workload contract rejects malformed and unsupported input.

Each case mutates a copy of the public fixture and asks the loader. The table
distinguishes a malformed representation (invalid input) from a valid operation
the current backend cannot execute (unsupported).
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

    def assert_accepted(self, mutate):
        directory, document = support.copy("tiny-gl", support.scratch(self))
        mutate(document)
        support.write_workload(directory, document)
        report = replay("gl", directory, support.scratch(self))
        self.assertTrue(report["ok"], report)

    def test_invalid_and_unsupported_input_is_refused(self):
        external = support.scratch(self, prefix="outside-") / "seed-copy.bgra"
        external.write_bytes((support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())

        def symlinked_directory(directory):
            (directory / "linkdir").symlink_to(external.parent)

        def texture(document, internal_format, compressed, width=2, height=2,
                    row_stride=16):
            document["textures"] = [{
                "unit": 0, "target": 0x0DE1, "target_name": "2D",
                "min_filter": 9729, "mag_filter": 9729,
                "wrap_s": 33071, "wrap_t": 33071,
                "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                               "max_lod": 1000.0, "lod_bias": 0.0,
                               "base_level": 0, "max_level": 1000,
                               "compare_mode": 0, "compare_func": 515,
                               "anisotropy": 1.0},
                "levels": [{"level": 0, "width": width, "height": height,
                            "internal_format": internal_format, "layout": "RGBA8",
                            "compressed": compressed, "row_stride": row_stride,
                            "data": "pre-color"}]}]

        def indexed(document):
            seed = next(item for item in document["resources"]
                        if item["id"] == "pre-color")
            document["resources"].append(dict(seed, id="index-buffer"))
            document["draw"].update({"indexed": True, "index_type": 5123,
                                     "index_buffer": "index-buffer",
                                     "index_offset": 0, "base_vertex": 0})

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
            "unknown uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "vec4", "components": 4,
                     "elements": 1, "buffer": "vertex-buffer"}),
                "invalid_input", "unknown type"),
            "depth attachment without a captured seed": (
                lambda d: d["target"].__setitem__("depth_bits", 32),
                "invalid_input", "depth seed"),
            "missing seed in seed mode": (
                lambda d: d["target"].pop("initial_color"),
                "invalid_input", "initial colour"),
            "resource path outside the input": (
                lambda d: d["resources"][0].__setitem__("blob", str(external)),
                "invalid_input", "unconfined"),
            "resource reached through a symlinked directory": (
                lambda d: d["resources"][0].__setitem__(
                    "blob", f"linkdir/{external.name}"),
                "invalid_input", "resolves outside", symlinked_directory),
            "boolean supplied as an integer field": (
                lambda d: d["target"].__setitem__("width", True),
                "invalid_input", "required field"),
            "indexed draw without index data": (
                lambda d: d["draw"].__setitem__("indexed", True),
                "invalid_input", "index"),
            "missing captured gl state": (lambda d: d["state"].pop("gl_state"),
                                          "unsupported", "captured gl render state"),
            "integer attribute": (
                lambda d: d["attributes"][0].__setitem__("integer", True),
                "unsupported", "integer"),
            "valid indexed draw reaching the backend": (indexed, "unsupported",
                                                        "indexed"),
            "instanced draw": (lambda d: d["draw"].__setitem__("instance_count", 2),
                               "unsupported", "instanced"),
            "floating-point texture": (lambda d: texture(d, 0x881A, False),
                                       "unsupported", "format"),
            "compressed texture": (lambda d: texture(d, 0x83F3, True, 4, 4, 16),
                                   "unsupported", "format"),
            "known but unimplemented uniform type": (
                lambda d: d["uniforms"].append(
                    {"name": "COLOR", "type": "int", "components": 4,
                     "elements": 4, "buffer": "pre-color"}),
                "unsupported", "uniform"),
            "existing attachment without a CPU seed": (
                lambda d: (d["target"].__setitem__("initialization", "existing"),
                           d["target"].pop("initial_color")),
                "unsupported", "seeded"),
        }
        for name, entry in cases.items():
            with self.subTest(case=name):
                self.assert_refused(entry[0], entry[1], entry[2],
                                    entry[3] if len(entry) > 3 else None)

    def test_additive_and_legacy_forms_are_accepted(self):
        def legacy_constants(document):
            document["program"]["constants"] = {
                "blob": "shader-vertex", "binding": 1, "consumed_bytes": 1}

        def array_constants(document):
            document["program"]["constants"] = [
                {"blob": "shader-vertex", "binding": 1, "consumed_bytes": 1,
                 "stages": 1},
                {"blob": "shader-pixel", "binding": 1, "consumed_bytes": 1,
                 "stages": 2},
            ]

        def distinct_identical_buffers(document):
            vertex = next(item for item in document["resources"]
                          if item["id"] == "vertex-buffer")
            document["resources"].append(dict(vertex, id="vertex-buffer-copy"))
            document["attributes"][1]["buffer"] = "vertex-buffer-copy"

        def clear_attachment(document):
            document["target"]["initialization"] = "clear"
            document["target"].pop("initial_color")
            document["target"]["clear_color"] = [0.0, 0.0, 0.0, 1.0]

        for name, mutate in (
                ("legacy constants object", legacy_constants),
                ("constant binding array", array_constants),
                ("distinct buffers with identical payloads",
                 distinct_identical_buffers)):
            with self.subTest(case=name):
                self.assert_accepted(mutate)

        # A clear attachment is representable, but the current backends refuse
        # it rather than inventing contents.
        self.assert_refused(clear_attachment, "unsupported", "seeded")
