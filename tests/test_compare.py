"""Exact image and ordered observation comparison."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

from tests import support
from tools.compare import compare_observations, compare_pixels
from tools.evidence import EvidenceError
from tools.workload_view import attribute_manifest, prepare

REPO_ROOT = Path(__file__).resolve().parent.parent


class ObservationComparisonTests(unittest.TestCase):
    """The ordered observation comparator's fail-closed contract."""

    @staticmethod
    def pixel(rgba, width: int, height: int, layout: str) -> bytes:
        pixel = bytes(rgba) if layout == "RGBA8" else bytes(
            [rgba[2], rgba[1], rgba[0], rgba[3]])
        return pixel * (width * height)

    def manifest(self, directory: Path, entries, execution: str) -> dict:
        observations = []
        for operation, target, rgba, width, height, layout in entries:
            body = self.pixel(rgba, width, height, layout)
            name = f"observation-{operation}-{target}.bgra"
            (directory / name).write_bytes(body)
            observations.append({
                "operation": operation, "target": target,
                "width": width, "height": height, "layout": layout,
                "origin": "lower_left",
                "sha256": hashlib.sha256(body).hexdigest(),
                "file": name})
        return {"format_version": 1, "execution": execution,
                "observations": observations}

    def compare(self, reference_entries, candidate_entries, *,
                candidate_execution="completed", first_operation=0,
                operation_count=None):
        from tools.compare import compare_observations
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        reference = self.manifest(reference_dir, reference_entries, "reference")
        candidate = self.manifest(candidate_dir, candidate_entries,
                                  candidate_execution)
        reference["input_sha256"] = candidate["input_sha256"] = "f" * 64
        return compare_observations(
            reference, candidate, reference_dir=reference_dir,
            candidate_dir=candidate_dir, first_operation=first_operation,
            operation_count=operation_count, established=True)

    def test_ordered_observation_failure_modes(self):
        a = (10, 20, 30, 255)
        b = (40, 50, 60, 255)
        c = (70, 80, 90, 255)
        exact = [(0, 0, a, 2, 2, "RGBA8"), (1, 0, b, 2, 2, "RGBA8")]
        cases = [
            ("exact", exact,
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8")],
             "exact", None, 1),
            ("earliest-divergence",
             [(0, 0, a, 2, 2, "RGBA8"), (2, 0, b, 2, 2, "RGBA8")],
             [(0, 0, c, 2, 2, "BGRA8"), (2, 0, b, 2, 2, "BGRA8")],
             "divergent", 0, None),
            ("missing", exact, [(0, 0, a, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("incompatible", exact,
             [(0, 0, a, 3, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("unexpected", exact,
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8"),
              (2, 0, c, 2, 2, "BGRA8")],
             "incomplete", None, None),
            ("verified-prefix",
             [(0, 0, a, 2, 2, "RGBA8"), (1, 0, b, 2, 2, "RGBA8"),
              (2, 0, c, 2, 2, "RGBA8")],
             [(0, 0, a, 2, 2, "BGRA8"), (1, 0, b, 2, 2, "BGRA8"),
              (2, 0, a, 2, 2, "BGRA8")],
             "divergent", 2, 1),
        ]
        for name, reference, candidate, status, operation, verified in cases:
            with self.subTest(name=name):
                report = self.compare(reference, candidate)
                self.assertEqual(report["status"], status)
                self.assertEqual(report["exact"], status == "exact")
                if operation is not None:
                    self.assertEqual(
                        report["first_observed_divergence"]["operation"],
                        operation)
                if verified is not None:
                    self.assertEqual(report["verified_prefix"]["last_operation"],
                                     verified)

        outside = self.compare(
            [(0, 0, a, 2, 2, "RGBA8"), (2, 0, a, 2, 2, "RGBA8")],
            [(0, 0, a, 2, 2, "BGRA8"), (2, 0, a, 2, 2, "BGRA8")],
            operation_count=2)
        self.assertEqual(outside["status"], "incomplete")
        self.assertIsNone(outside["verified_prefix"])
        self.assertIn("outside the declared reconstruction domain",
                      str(outside["duplicate_or_malformed"]))

        failed_match = self.compare([(0, 0, a, 2, 2, "RGBA8")],
                                    [(0, 0, a, 2, 2, "BGRA8")],
                                    candidate_execution="failed")
        self.assertEqual(failed_match["status"], "incomplete")
        self.assertEqual(failed_match["matched_observations"],
                         [{"operation": 0, "target": 0}])
        self.assertIsNone(failed_match["verified_prefix"])
        self.assertIn("did not complete",
                      str(failed_match["duplicate_or_malformed"]))

        sparse = self.compare(
            [(1, 0, a, 2, 2, "RGBA8"), (5, 0, a, 2, 2, "RGBA8")],
            [(1, 0, a, 2, 2, "BGRA8"), (5, 0, a, 2, 2, "BGRA8")],
            operation_count=8)
        self.assertEqual(sparse["status"], "exact")
        self.assertIsNone(sparse["verified_prefix"])
        self.assertEqual(sparse["unobserved_intervals"],
                         [{"first_operation": 0, "last_operation": 0},
                          {"first_operation": 2, "last_operation": 4},
                          {"first_operation": 6, "last_operation": 7}])

        empty = self.compare([], [], first_operation=0)
        self.assertEqual(empty["status"], "incomplete")
        self.assertFalse(empty["exact"])
        self.assertIn("empty", str(empty["duplicate_or_malformed"]))

    def test_observation_manifest_identity_and_order_are_enforced(self):
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        from tools.compare import compare_observations
        reference = self.manifest(
            reference_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "reference")
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        path = candidate_dir / candidate["observations"][0]["file"]
        body = bytearray(path.read_bytes())
        body[0] ^= 0xFF
        path.write_bytes(bytes(body))
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")

        # Two distinct targets at one operation are valid; a repeated
        # identity or a decreasing one is not.
        candidate = self.manifest(
            candidate_dir,
            [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 1, (1, 2, 3, 255), 2, 2, "RGBA8")], "completed")
        reference = self.manifest(
            reference_dir,
            [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 1, (1, 2, 3, 255), 2, 2, "RGBA8")], "reference")
        self.assertEqual(compare_observations(
            reference, candidate, reference_dir=reference_dir,
            candidate_dir=candidate_dir)["status"], "exact")
        candidate = self.manifest(
            candidate_dir,
            [(1, 0, (1, 2, 3, 255), 2, 2, "RGBA8"),
             (0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")], "completed")
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertTrue(any("out of order" in item
                            for item in report["duplicate_or_malformed"]))

        # A payload path outside the evidence directory is refused; a missing
        # admitted payload is an evidence gap, not an exact comparison.
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        candidate["observations"][0]["file"] = "../outside.bgra"
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")
        candidate = self.manifest(
            candidate_dir, [(0, 0, (1, 2, 3, 255), 2, 2, "RGBA8")],
            "completed")
        (candidate_dir / candidate["observations"][0]["file"]).unlink()
        report = compare_observations(reference, candidate,
                                      reference_dir=reference_dir,
                                      candidate_dir=candidate_dir)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["first_evidence_gap"]["kind"], "invalid")

    def test_manifest_workload_correspondence(self):
        from tools.compare import compare_observations
        a = (10, 20, 30, 255)
        entries = [(0, 0, a, 2, 2, "RGBA8")]
        def run(reference_hash, candidate_hash):
            reference_dir = support.scratch(self, prefix="reference-")
            candidate_dir = support.scratch(self, prefix="candidate-")
            reference = self.manifest(reference_dir, entries, "reference")
            candidate = self.manifest(candidate_dir, entries, "completed")
            if reference_hash is not None:
                reference["input_sha256"] = reference_hash
            if candidate_hash is not None:
                candidate["input_sha256"] = candidate_hash
            return compare_observations(
                reference, candidate, reference_dir=reference_dir,
                candidate_dir=candidate_dir, first_operation=0)
        matching = run("a" * 64, "a" * 64)
        self.assertEqual(matching["correspondence"]["workload"], "matched")
        self.assertEqual(matching["correspondence"]["provenance"], "declared")
        self.assertIsNone(matching["verified_prefix"])
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        reference = self.manifest(reference_dir, entries, "reference")
        candidate = self.manifest(candidate_dir, entries, "completed")
        reference["input_sha256"] = candidate["input_sha256"] = "a" * 64
        established = compare_observations(
            reference, candidate, reference_dir=reference_dir,
            candidate_dir=candidate_dir, first_operation=0, established=True)
        self.assertEqual(established["correspondence"]["provenance"],
                         "established")
        self.assertIsNotNone(established["verified_prefix"])
        mismatched = run("a" * 64, "b" * 64)
        self.assertEqual(mismatched["correspondence"]["workload"], "mismatched")
        self.assertEqual(mismatched["status"], "incomplete")
        self.assertIn("different workloads",
                      " ".join(mismatched["duplicate_or_malformed"]))
        declared = run("a" * 64, None)
        self.assertEqual(declared["correspondence"]["workload"], "declared-only")
        self.assertIsNone(declared["verified_prefix"])
        undeclared = run(None, None)
        self.assertEqual(undeclared["correspondence"]["workload"], "undeclared")
        self.assertIsNone(undeclared["verified_prefix"])
        malformed = run(7, None)
        self.assertEqual(malformed["correspondence"]["workload"], "malformed")
        self.assertEqual(malformed["status"], "incomplete")
        self.assertIsNone(malformed["verified_prefix"])
        same_invalid = run("z" * 64, "z" * 64)
        self.assertEqual(same_invalid["correspondence"]["workload"], "malformed")
        self.assertIsNone(same_invalid["verified_prefix"])

    def test_replay_manifest_binds_workload_identity(self):
        support.host(self, "gl")
        support.host(self, "metal")
        directory, _ = support.copy("tiny-gl", support.scratch(self))
        first_out, _report, first = support.replay_run(
            self, "gl", directory, observations=[(0, 0)])
        second_out, _report, second = support.replay_run(
            self, "gl", directory, observations=[(0, 0)])
        source_digest = hashlib.sha256(
            (directory / "workload.json").read_bytes()).hexdigest()
        for manifest in (first, second):
            self.assertEqual(Path(manifest["input"]).resolve(), directory.resolve())
            self.assertEqual(manifest["input_sha256"], source_digest)
            self.assertEqual(len(manifest["effective_input_sha256"]), 64)
            self.assertNotIn("effective_input", manifest)
            self.assertEqual(manifest["workload_derivation"], {
                "converter": "tools.workload_view.view:1",
                "source_workload_sha256": source_digest,
                "canonical_workload_sha256": manifest["effective_input_sha256"]})
        self.assertEqual(first["effective_input_sha256"],
                         second["effective_input_sha256"])
        # Synthetic source-identity reference with the fixture's specified pixels.
        expected = support.TINY_GL_EXPECTED_BGRA
        reference_dir = support.scratch(self)
        (reference_dir / "expected.bgra").write_bytes(expected)
        reference = {"format_version": 1, "execution": "reference",
                     "input_sha256": source_digest, "observations": [{
                         "operation": 0, "target": 0, "width": 4, "height": 4,
                         "layout": "BGRA8", "origin": "top_left",
                         "file": "expected.bgra",
                         "sha256": hashlib.sha256(expected).hexdigest()}]}
        metal_out, _report, metal = support.replay_run(
            self, "metal", directory, program=support.translate(self, directory),
            observations=[(0, 0)])
        self.assertEqual(metal["input_sha256"], source_digest)
        self.assertEqual(metal["effective_input_sha256"],
                         first["effective_input_sha256"])
        for manifest, out_dir in ((first, first_out), (second, second_out),
                                  (metal, metal_out)):
            report = compare_observations(
                reference, manifest, reference_dir=reference_dir,
                candidate_dir=out_dir, operation_count=1)
            self.assertEqual(report["correspondence"]["workload"], "matched")
            self.assertTrue(report["exact"], report)

        # A native identity that does not name the prepared artifact is refused.
        prepared = prepare(directory, support.scratch(self) / "prepared")
        for manifest in ({"input_sha256": "0" * 64}, {},
                         {"input_sha256": first["effective_input_sha256"]}):
            if len(manifest) == 1 and manifest.get("input_sha256") == \
                    first["effective_input_sha256"]:
                attributed = attribute_manifest(manifest, directory, prepared)
                self.assertEqual(attributed["input_sha256"], source_digest)
                continue
            with self.assertRaises(EvidenceError):
                attribute_manifest(manifest, directory, prepared)
        receipt = json.loads(
            (prepared.path / "preparation.json").read_text())
        receipt["canonical_workload_sha256"] = "0" * 64
        (prepared.path / "preparation.json").write_text(json.dumps(receipt))
        with self.assertRaises(EvidenceError):
            attribute_manifest(
                {"input_sha256": prepared.effective_sha256}, directory,
                prepared)

        other, document = support.copy("tiny-gl", support.scratch(self))
        support.add_resource(other, document, "unrelated", b"unused")
        support.write_workload(other, document)
        other_out, _report, unrelated = support.replay_run(
            self, "gl", other, observations=[(0, 0)])
        self.assertEqual(compare_observations(
            first, unrelated, reference_dir=first_out,
            candidate_dir=other_out,
            operation_count=1)["correspondence"]["workload"], "mismatched")

    def test_image_comparison_detects_channel_and_alpha_changes(self):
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
        self.assertNotIn("diagnostic", compare(bgra))
        perturbed = bytearray(bgra)
        perturbed[3] ^= 0x01
        statistics = compare(bytes(perturbed))
        self.assertFalse(statistics["exact"])
        self.assertEqual(statistics["mismatched_pixels"], 1)
        self.assertEqual(statistics["mismatched_channels"], 1)
        self.assertEqual(statistics["alpha_mismatches"], 1)
        self.assertEqual(statistics["max_channel_error"], 1)
        self.assertEqual(statistics["extent"],
                         {"x": 0, "y": 1, "width": 1, "height": 1})
        self.assertEqual([entry for entry in statistics["channel_errors"]
                          if entry["mismatched_pixels"]],
                         [{"channel": "alpha", "mismatched_pixels": 1,
                           "max_error": 1}])
        self.assertEqual(statistics["selected_pixels"], [{
            "x": 0, "y": 1, "reference": [90, 100, 110, 120],
            "actual": [90, 100, 110, 121]}])

    def test_cli_exit_codes(self):
        root = support.scratch(self)
        a = (10, 20, 30, 255)
        b = (40, 50, 60, 255)

        def write(name, entries, execution):
            directory = root / name
            directory.mkdir()
            document = self.manifest(directory, entries, execution)
            (directory / "observations.json").write_text(json.dumps(document))
            return directory

        reference = write("reference", [(0, 0, a, 2, 2, "RGBA8")], "reference")
        def run(candidate):
            return subprocess.run(
                [sys.executable, "-m", "tools.compare",
                 "--reference-manifest", str(reference / "observations.json"),
                 "--actual-manifest", str(candidate / "observations.json")],
                cwd=REPO_ROOT, capture_output=True, text=True).returncode

        self.assertEqual(run(write("exact", [(0, 0, a, 2, 2, "BGRA8")],
                                   "completed")), 0)
        self.assertEqual(run(write("divergent", [(0, 0, b, 2, 2, "BGRA8")],
                                   "completed")), 1)
        missing = write("missing", [(0, 0, a, 2, 2, "BGRA8")], "completed")
        document = json.loads((missing / "observations.json").read_text())
        (missing / document["observations"][0]["file"]).unlink()
        self.assertEqual(run(missing), 2)

        for arguments in (
                ["--reference-manifest", str(reference / "observations.json"),
                 "--actual-manifest", str(reference / "observations.json"),
                 "--width", "2"],
                ["--reference", str(reference / "observations.json"),
                 "--actual", str(reference / "observations.json"),
                 "--actual-manifest", str(reference / "observations.json")],
                ["--reference", str(reference / "observations.json"),
                 "--actual", str(reference / "observations.json"),
                 "--first-operation", "0"]):
            with self.subTest(arguments=arguments):
                completed = subprocess.run(
                    [sys.executable, "-m", "tools.compare", *arguments],
                    cwd=REPO_ROOT, capture_output=True, text=True)
                self.assertEqual(completed.returncode, 2, completed.stderr)
