"""The serialized workload contract rejects malformed and unsupported input.

Every case mutates a copy of one verified input and asks the real loader, so
these are behavioural checks of the maintained implementation rather than of a
Python re-implementation.
"""

from __future__ import annotations

import copy
import unittest

from tests import support


class WorkloadContractTest(unittest.TestCase):
    def setUp(self):
        self.binary = support.require_executable(self)
        support.require_workload(self, "synthetic-gl")

    def load(self, mutate):
        directory, document = support.copy_workload("synthetic-gl")
        mutate(document)
        support.write_workload(directory, document)
        return support.run_replay(self.binary, "gl", directory,
                                  directory.parent / "out")

    def assert_rejected(self, mutate, *, status="invalid_input"):
        report = self.load(mutate)
        self.assertEqual(report.get("execution"), status, report)
        self.assertNotEqual(report.get("exit_code"), 0, report)

    def test_unmodified_input_is_accepted(self):
        report = self.load(lambda document: None)
        self.assertEqual(report.get("execution"), "completed", report)

    def test_absolute_blob_path_is_rejected(self):
        def mutate(document):
            document["resources"][0]["blob"] = "/etc/passwd"
        self.assert_rejected(mutate)

    def test_directory_traversal_is_rejected(self):
        def mutate(document):
            document["resources"][0]["blob"] = "../outside.bgra"
        self.assert_rejected(mutate)

    def test_missing_state_field_is_rejected(self):
        def mutate(document):
            del document["state"]["viewport"]
        self.assert_rejected(mutate)

    def test_missing_captured_gl_state_is_unsupported(self):
        def mutate(document):
            del document["state"]["gl_state"]
        self.assert_rejected(mutate, status="unsupported")

    def test_wrong_digest_is_rejected(self):
        def mutate(document):
            document["resources"][0]["sha256"] = "0" * 64
        self.assert_rejected(mutate)

    def test_wrong_byte_count_is_rejected(self):
        def mutate(document):
            document["resources"][0]["bytes"] += 4
        self.assert_rejected(mutate)

    def test_duplicate_resource_identity_is_rejected(self):
        def mutate(document):
            document["resources"][1]["id"] = document["resources"][0]["id"]
        self.assert_rejected(mutate)

    def test_attribute_span_outside_its_buffer_is_rejected(self):
        def mutate(document):
            document["attributes"][0]["stride"] = 4096
        self.assert_rejected(mutate)

    def test_unknown_layout_is_rejected(self):
        def mutate(document):
            document["target"]["initial_color"]["layout"] = "RGB565"
        self.assert_rejected(mutate)

    def test_integer_attribute_is_unsupported(self):
        def mutate(document):
            document["attributes"][0]["integer"] = True
        self.assert_rejected(mutate, status="unsupported")

    def test_inconsistent_uniform_payload_is_rejected(self):
        def mutate(document):
            document["uniforms"][0]["elements"] = 4
        self.assert_rejected(mutate)

    def test_inconsistent_texture_stride_is_rejected(self):
        support.require_workload(self, "offscreen")

        def mutate(document):
            document["textures"][0]["levels"][0]["row_stride"] += 4

        directory, document = support.copy_workload("offscreen")
        mutate(document)
        support.write_workload(directory, document)
        report = support.run_replay(self.binary, "gl", directory,
                                    directory.parent / "out")
        self.assertEqual(report.get("execution"), "invalid_input", report)


if __name__ == "__main__":
    unittest.main()
