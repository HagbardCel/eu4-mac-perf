"""The serialized workload contract rejects malformed and unsupported input.

Every case mutates a copy of the checked-in public fixture and asks the real
loader, so these are behavioural checks of the maintained implementation.
"""

from __future__ import annotations

import unittest

from tests import support


class WorkloadContractTests(unittest.TestCase):
    def setUp(self):
        support.require_hosts(self)

    def load(self, mutate, *, source=None):
        workspace = support.scratch(self)
        directory, document = (support.copy_workload(source, workspace)
                               if source else support.copy_fixture(workspace))
        mutate(document)
        support.write_workload(directory, document)
        return support.run_replay("gl", directory, support.scratch(self))

    def assert_refused(self, mutate, status, reason):
        report = self.load(mutate)
        expected_exit = {"invalid_input": 2, "unsupported": 3}[status]
        self.assertEqual(report.get("execution"), status, report)
        self.assertEqual(report["exit_code"], expected_exit, report)
        self.assertIn(reason, report.get("reason", "").lower())

    def test_malformed_inputs_are_rejected(self):
        cases = {
            "mistyped uniforms collection": (lambda document: document.__setitem__(
                "uniforms", {}), "array"),
            "missing viewport": (lambda document: document["state"].pop("viewport"), "viewport"),
            "incorrect resource digest": (lambda document: document["resources"][0].__setitem__(
                "sha256", "0" * 64), "sha256"),
            "incorrect resource byte count": (lambda document: document["resources"][0].__setitem__(
                "bytes", document["resources"][0]["bytes"] + 4), "bytes"),
            "duplicate resource declaration": (lambda document: document["resources"].append(
                dict(document["resources"][0])), "duplicate"),
            "attribute span beyond its buffer": (lambda document: document["attributes"][0].__setitem__(
                "stride", 4096), "span"),
            "invalid image layout": (lambda document: document["target"]["initial_color"].__setitem__(
                "layout", "RGB565"), "layout"),
            "inconsistent uniform payload size": (lambda document: document["uniforms"].append(
                {"name": "COLOR", "type": "float", "components": 4, "elements": 2,
                 "buffer": "vertex-buffer"}), "payload size"),
            "depth attachment without a captured seed": (
                lambda document: document["target"].__setitem__("depth_bits", 32),
                "depth seed"),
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
                            "internal_format": internal_format,
                            "layout": "RGBA8", "compressed": compressed,
                            "row_stride": 8, "data": "vertex-buffer"}]}]

        cases = {
            "missing captured gl state": (lambda document: document["state"].pop("gl_state"),
                                          "captured gl render state"),
            "integer attribute": (lambda document: document["attributes"][0].__setitem__(
                "integer", True), "integer"),
            "indexed draw": (lambda document: document["draw"].__setitem__("indexed", True),
                             "indexed"),
            "instanced draw": (lambda document: document["draw"].__setitem__(
                "instance_count", 2), "instance"),
            "floating-point texture": (lambda document: texture(document, 0x881A),
                                       "internal format"),
            "compressed texture": (lambda document: texture(document, 0x8058, True),
                                   "compressed"),
        }
        for name, (mutate, reason) in cases.items():
            with self.subTest(case=name):
                self.assert_refused(mutate, "unsupported", reason)

    def test_resource_path_must_stay_inside_the_input(self):
        external = support.scratch(self, prefix="outside-") / "seed-copy.bgra"
        external.write_bytes((support.FIXTURES / "tiny-gl/blobs/seed.bgra").read_bytes())

        def absolute(document):
            document["resources"][0]["blob"] = str(external)

        def traversal(document):
            document["resources"][0]["blob"] = f"../{external.name}"

        for name, mutate in (("absolute path", absolute),
                             ("parent traversal", traversal)):
            with self.subTest(case=name):
                self.assert_refused(mutate, "invalid_input", "unconfined")

    def test_uniform_declaration_errors_are_reported(self):
        def unsupported_type(document):
            document["uniforms"].append(
                {"name": "COLOR", "type": "vec4", "components": 4, "elements": 1,
                 "buffer": "vertex-buffer"})

        def undeclared_buffer(document):
            document["uniforms"].append(
                {"name": "COLOR", "type": "float", "components": 4, "elements": 1,
                 "buffer": "not-a-resource"})

        with self.subTest(case="unsupported type"):
            self.assert_refused(unsupported_type, "unsupported", "uniform 0")
        with self.subTest(case="undeclared buffer"):
            self.assert_refused(undeclared_buffer, "invalid_input", "uniform 0")


if __name__ == "__main__":
    unittest.main()
