"""Exact image and ordered observation comparison."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from tests import support
from tools.compare import compare_observations, compare_pixels
from tools.evidence import EvidenceError
from tools.workload_view import attribute_manifest, prepare
from validation import function_compare as fc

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
        def entry(op, rgba, layout="RGBA8", target=0, width=2):
            return (op, target, rgba, width, 2, layout)
        exact = [entry(0, a), entry(1, b)]
        cases = [
            ("exact", exact, [entry(0, a, "BGRA8"), entry(1, b, "BGRA8")],
             "exact", None, 1),
            ("earliest-divergence", [entry(0, a), entry(2, b)],
             [entry(0, c, "BGRA8"), entry(2, b, "BGRA8")],
             "divergent", 0, None),
            ("missing", exact, [entry(0, a, "BGRA8")],
             "incomplete", None, None),
            ("incompatible", exact,
             [entry(0, a, "BGRA8", width=3), entry(1, b, "BGRA8")],
             "incomplete", None, None),
            ("unexpected", exact,
             [entry(0, a, "BGRA8"), entry(1, b, "BGRA8"), entry(2, c, "BGRA8")],
             "incomplete", None, None),
            ("verified-prefix", [entry(0, a), entry(1, b), entry(2, c)],
             [entry(0, a, "BGRA8"), entry(1, b, "BGRA8"), entry(2, a, "BGRA8")],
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

    def test_replay_bounds_are_validated_and_bounded_reference_domains_supported(self):
        a = (10, 20, 30, 255)
        full = [0, 1, 2, 3]
        def entry(op):
            return (op, 0, a, 2, 2, "RGBA8")

        def run(reference_entries, candidate_entries, *, reference_stop=None,
                candidate_stop=None, operation_count=None, first_operation=0):
            reference_dir = support.scratch(self, prefix="reference-")
            candidate_dir = support.scratch(self, prefix="candidate-")
            reference = self.manifest(reference_dir, reference_entries, "reference")
            candidate = self.manifest(candidate_dir, candidate_entries, "completed")
            reference["input_sha256"] = candidate["input_sha256"] = "a" * 64
            if reference_stop is not None:
                reference["stop_after"] = reference_stop
            if candidate_stop is not None:
                candidate["stop_after"] = candidate_stop
            return compare_observations(
                reference, candidate, reference_dir=reference_dir,
                candidate_dir=candidate_dir, first_operation=first_operation,
                operation_count=operation_count, established=True)

        for stop in (-1, True, "3", 1.5):
            with self.subTest(invalid_stop=stop):
                report = run([entry(0)], [entry(0)], candidate_stop=stop)
                self.assertEqual(report["status"], "incomplete")
                self.assertIn("invalid replay bound",
                              " ".join(report["duplicate_or_malformed"]))

        beyond = run([entry(0), entry(2)], [entry(0), entry(2)],
                     reference_stop=1, candidate_stop=1)
        self.assertEqual(beyond["status"], "incomplete")
        self.assertIn("beyond the declared replay bound",
                      " ".join(beyond["duplicate_or_malformed"]))

        bounded = run([entry(op) for op in full], [entry(0), entry(1)],
                      candidate_stop=1, operation_count=2)
        self.assertEqual(bounded["status"], "exact", bounded)
        self.assertEqual(bounded["verified_prefix"]["last_operation"], 1)

        missing_domain = run([entry(op) for op in full], [entry(0), entry(1)],
                             candidate_stop=1)
        self.assertEqual(missing_domain["status"], "incomplete")
        self.assertIn("requires an explicit operation count",
                      " ".join(missing_domain["duplicate_or_malformed"]))

        too_wide = run([entry(op) for op in full], [entry(0), entry(1)],
                       candidate_stop=1, operation_count=3)
        self.assertEqual(too_wide["status"], "incomplete")
        self.assertIn("exceeds the candidate replay bound",
                      " ".join(too_wide["duplicate_or_malformed"]))

        reversed_bound = run([entry(0), entry(1)], [entry(0), entry(1), entry(2)],
                             reference_stop=1, candidate_stop=2, operation_count=2)
        self.assertEqual(reversed_bound["status"], "incomplete")
        self.assertIn("different replay bounds",
                      " ".join(reversed_bound["duplicate_or_malformed"]))

        bounded_ignores_unobserved_full_tail = run(
            [entry(0), entry(1), entry(2)], [entry(0), entry(1)],
            candidate_stop=1, operation_count=2, first_operation=0)
        self.assertEqual(bounded_ignores_unobserved_full_tail["status"], "exact")

        # Candidate evidence outside the explicitly selected domain still fails.
        candidate_tail = run([entry(0)], [entry(0), entry(2)],
                             reference_stop=2, candidate_stop=2,
                             operation_count=1)
        self.assertEqual(candidate_tail["status"], "incomplete")
        self.assertIn("outside the declared reconstruction domain",
                      " ".join(candidate_tail["duplicate_or_malformed"]))

    def test_effective_empty_domain_and_identical_bounds_are_rejected(self):
        a = (10, 20, 30, 255)
        def entry(op):
            return (op, 0, a, 2, 2, "RGBA8")

        def run(reference_entries, candidate_entries, *, reference_stop=None,
                candidate_stop=None, operation_count=None):
            reference_dir = support.scratch(self, prefix="reference-")
            candidate_dir = support.scratch(self, prefix="candidate-")
            reference = self.manifest(reference_dir, reference_entries, "reference")
            candidate = self.manifest(candidate_dir, candidate_entries, "completed")
            reference["input_sha256"] = candidate["input_sha256"] = "a" * 64
            if reference_stop is not None:
                reference["stop_after"] = reference_stop
            if candidate_stop is not None:
                candidate["stop_after"] = candidate_stop
            return compare_observations(
                reference, candidate, reference_dir=reference_dir,
                candidate_dir=candidate_dir, operation_count=operation_count)

        empty = run([entry(5)], [], candidate_stop=2, operation_count=3)
        self.assertEqual(empty["status"], "incomplete")
        self.assertFalse(empty["exact"])
        self.assertEqual(empty["observations"], 0)
        self.assertIsNone(empty["verified_prefix"])
        self.assertIn("empty in the declared comparison domain",
                      " ".join(empty["duplicate_or_malformed"]))

        identical = run([entry(0)], [entry(0)], reference_stop=0,
                        candidate_stop=0, operation_count=2)
        self.assertEqual(identical["status"], "incomplete")
        self.assertIn("exceeds the reference replay bound",
                      " ".join(identical["duplicate_or_malformed"]))
        self.assertIn("exceeds the candidate replay bound",
                      " ".join(identical["duplicate_or_malformed"]))

        bounded = run([entry(0), entry(1)], [entry(0)],
                      reference_stop=1, candidate_stop=0, operation_count=1)
        self.assertEqual(bounded["status"], "exact", bounded)

    def test_observation_manifest_identity_and_order_are_enforced(self):
        reference_dir = support.scratch(self, prefix="reference-")
        candidate_dir = support.scratch(self, prefix="candidate-")
        pixel = (1, 2, 3, 255)
        entry = (0, 0, pixel, 2, 2, "RGBA8")

        def manifests(reference_entries, candidate_entries):
            return (self.manifest(reference_dir, reference_entries, "reference"),
                    self.manifest(candidate_dir, candidate_entries, "completed"))

        def report(reference, candidate):
            return compare_observations(
                reference, candidate, reference_dir=reference_dir,
                candidate_dir=candidate_dir)

        reference, candidate = manifests([entry], [entry])
        path = candidate_dir / candidate["observations"][0]["file"]
        body = bytearray(path.read_bytes())
        body[0] ^= 0xFF
        path.write_bytes(bytes(body))
        tampered = report(reference, candidate)
        self.assertEqual(tampered["status"], "incomplete")
        self.assertEqual(tampered["first_evidence_gap"]["kind"], "invalid")

        # Two distinct targets at one operation are valid; a repeated
        # identity or a decreasing one is not.
        paired = [entry, (0, 1, pixel, 2, 2, "RGBA8")]
        reference, candidate = manifests(paired, paired)
        self.assertEqual(report(reference, candidate)["status"], "exact")
        reference, candidate = manifests(paired, [paired[1], paired[0]])
        out_of_order = report(reference, candidate)
        self.assertEqual(out_of_order["status"], "incomplete")
        self.assertTrue(any("out of order" in item
                            for item in out_of_order["duplicate_or_malformed"]))

        # A payload path outside the evidence directory is refused; a missing
        # admitted payload is an evidence gap, not an exact comparison.
        for mutate in (
                lambda c: c["observations"][0].__setitem__("file", "../outside.bgra"),
                lambda c: (candidate_dir / c["observations"][0]["file"]).unlink()):
            reference, candidate = manifests(paired, [entry])
            mutate(candidate)
            gap = report(reference, candidate)
            self.assertEqual(gap["status"], "incomplete")
            self.assertEqual(gap["first_evidence_gap"]["kind"], "invalid")

    def test_manifest_workload_correspondence(self):
        a = (10, 20, 30, 255)
        entries = [(0, 0, a, 2, 2, "RGBA8")]
        def run(reference_hash, candidate_hash, **options):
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
                candidate_dir=candidate_dir, first_operation=0, **options)
        matching = run("a" * 64, "a" * 64)
        self.assertEqual(matching["correspondence"]["workload"], "matched")
        self.assertEqual(matching["correspondence"]["provenance"], "declared")
        self.assertIsNone(matching["verified_prefix"])
        established = run("a" * 64, "a" * 64, established=True)
        self.assertEqual(established["correspondence"]["provenance"], "established")
        self.assertIsNotNone(established["verified_prefix"])
        mismatched = run("a" * 64, "b" * 64)
        self.assertEqual(mismatched["correspondence"]["workload"], "mismatched")
        self.assertEqual(mismatched["status"], "incomplete")
        self.assertIn("different workloads", " ".join(mismatched["duplicate_or_malformed"]))
        for hashes, workload, status in (
                (("a" * 64, None), "declared-only", None),
                ((None, None), "undeclared", None),
                ((7, None), "malformed", "incomplete"),
                (("z" * 64, "z" * 64), "malformed", None)):
            report = run(*hashes)
            self.assertEqual(report["correspondence"]["workload"], workload)
            if status is not None:
                self.assertEqual(report["status"], status)
            self.assertIsNone(report["verified_prefix"])

    def test_replay_manifest_binds_workload_identity(self):
        support.hosts(self)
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

    def test_gpu_clear_effect_requires_full_color_witness(self):
        witness = {
            "format": "eu4-clear-witness/v1", "operation": "full-color-clear",
            "target": {"role": "render-target", "width": 4, "height": 2,
                       "internal_format": 0x8058,
                       "samples": 1, "srgb": False, "depth_bits": 32,
                       "stencil_bits": 8, "color_bits": [8, 8, 8, 8]},
            "affected_channels": ["red", "green", "blue", "alpha"],
            "color": [1.0, 0.5, 0.25, 1.0], "color_mask": [1, 1, 1, 1],
            "mask": 0x4000, "depth": None, "stencil": None,
            "scissor": {"enabled": True, "box": [0, 0, 4, 2]},
            "framebuffer_srgb": False,
        }
        def clear(mode, data):
            return {
                "mode": mode, "kind": "clear",
                "anchor": {"entry": "_GfxClear", "caller": "0x1234",
                           "invocation": 1},
                "executable_sha256": "e" * 64,
                "observation_sha256": ("a" if mode == "gl" else "b") * 64,
                "library_sha256": ("l" if mode == "gl" else "m") * 64,
                "input_sha256": "i" * 64, "clear_witness": data,
                "width": 4, "height": 2, "layout": "BGRA8",
                "origin": "lower_left",
            }
        exact = fc.gpu_effect_record(
            "/tmp/observed-0-post.bgra", "/tmp/observed-0-post-2.bgra",
            clear("gl", witness), clear("gl-live", witness), pixel_exact=True)
        self.assertEqual(exact["disposition"], "exact", exact)
        self.assertEqual(exact["effects"], ["clear-target-pixels"])
        self.assertEqual(exact["contract"]["kind"], "clear")
        changed_color = json.loads(json.dumps(witness))
        changed_color["color"][0] = 0.0
        self.assertEqual(fc.gpu_effect_record(
            "/tmp/observed-0-post.bgra", "/tmp/observed-0-post-2.bgra",
            clear("gl", witness), clear("gl-live", changed_color),
            pixel_exact=True)["disposition"], "incomparable")
        changed_scope = json.loads(json.dumps(witness))
        changed_scope["affected_channels"] = ["red", "green", "blue"]
        changed_scope["color"] = changed_scope["color"][:3]
        changed_scope["color_mask"] = changed_scope["color_mask"][:3]
        self.assertEqual(fc.gpu_effect_record(
            "/tmp/observed-0-post.bgra", "/tmp/observed-0-post-2.bgra",
            clear("gl", changed_scope), clear("gl-live", changed_scope),
            pixel_exact=True)["disposition"], "incomparable")
        divergent = fc.gpu_effect_record(
            "/tmp/observed-0-post.bgra", "/tmp/observed-0-post-2.bgra",
            clear("gl", witness), clear("gl-live", witness),
            pixel_exact=False)
        self.assertEqual(divergent["disposition"], "divergent")
        self.assertEqual(divergent["effects"], [])

        # Identical pixels never establish a different function, caller,
        # invocation or logical target role.
        def mismatched(change):
            candidate = clear("gl-live",
                              json.loads(json.dumps(witness)))
            change(candidate)
            return fc.gpu_effect_record(
                "/tmp/observed-0-post.bgra", "/tmp/observed-0-post-2.bgra",
                clear("gl", witness), candidate, pixel_exact=True)
        self.assertEqual(mismatched(lambda c: c["anchor"].update(
            entry="0x15ea6cb"))["disposition"], "incomparable")
        self.assertEqual(mismatched(lambda c: c["anchor"].update(
            caller="0x9999"))["disposition"], "incomparable")
        self.assertEqual(mismatched(lambda c: c["anchor"].update(
            invocation=2))["disposition"], "incomparable")
        self.assertEqual(mismatched(lambda c: c["clear_witness"]["target"].update(
            role="drawable"))["disposition"], "incomparable")
        for samples, pixel_exact, expected_disp in ((4, True, "exact"), (4, False, "divergent")):
            w = json.loads(json.dumps(witness))
            w["target"]["samples"] = samples
            res = fc.gpu_effect_record("/tmp/o.bgra", "/tmp/g.bgra",
                                       clear("gl", w), clear("gl-live", w), pixel_exact=pixel_exact)
            self.assertEqual(res["disposition"], expected_disp, res)
        w1, w2, w4 = (json.loads(json.dumps(witness)) for _ in range(3))
        w2["target"]["samples"], w4["target"]["samples"] = 2, 4
        for left, right in ((w4, w1), (w2, w2)):
            self.assertEqual(fc.gpu_effect_record("/tmp/o.bgra", "/tmp/g.bgra",
                clear("gl", left), clear("gl-live", right), pixel_exact=True)["disposition"], "incomparable")

    def test_unqualified_diagnostic_frames_compare_without_gpu_effect(self):
        from types import SimpleNamespace
        from tools.compare import _reviewed_frames

        def frame(mode, origin):
            return (bytes((0, 0, 255, 255)), {
                "width": 1, "height": 1, "layout": "BGRA8", "origin": origin,
                "mode": mode, "acquisition": mode + "-acquisition",
                "launch_sha256": mode + "-launch", "observation_sha256": None,
                "request_sha256": None, "prefix_sha256": None,
                "executable_sha256": "e" * 64, "library_sha256": "l" * 64})
        frames = {"o": frame("gl", "lower_left"),
                  "g": frame("gl-live", "lower_left"),
                  "m": frame("metal-live", "top_left")}
        with mock.patch("tools.capture.verified_frame",
                        side_effect=lambda path, role: frames[path.name]):
            for left, right in (("o", "g"), ("o", "m"), ("g", "m")):
                with self.subTest(pair=(left, right)):
                    args = SimpleNamespace(
                        reference=Path(left), actual=Path(right), width=None,
                        height=None, reference_layout=None, reference_origin=None,
                        actual_layout=None, actual_origin=None)
                    result = _reviewed_frames(args)
                    self.assertTrue(result["exact"])
                    self.assertNotIn("gpu_effect", result)
                    self.assertEqual(result["correspondence"]["execution_boundary"],
                                     "unestablished")
                    self.assertEqual(result["correspondence"]["scene_inputs"],
                                     "unestablished")
            frames["o"][1]["clear_witness_rejection"] = "unsupported_sample_count:2"
            diag = _reviewed_frames(SimpleNamespace(
                reference=Path("o"), actual=Path("g"), width=None, height=None,
                reference_layout=None, reference_origin=None, actual_layout=None, actual_origin=None))
            self.assertEqual(diag["clear_witness_rejection"],
                             {"reference": "unsupported_sample_count:2", "actual": None})
            frames["g"][1]["anchor"] = {"entry": "_GfxClear", "caller": "0x1", "invocation": 1}
            with self.assertRaisesRegex(EvidenceError, "reference clear witness rejected: unsupported_sample_count:2"):
                _reviewed_frames(SimpleNamespace(
                    reference=Path("o"), actual=Path("g"), width=None, height=None,
                    reference_layout=None, reference_origin=None, actual_layout=None, actual_origin=None))
            del frames["g"][1]["anchor"], frames["o"][1]["clear_witness_rejection"]
            for name in ("o2", "o3"):
                data, record = frame("gl", "lower_left")
                record.update(acquisition=name + "-acquisition",
                              launch_sha256=name + "-launch")
                frames[name] = (data, record)
            args = SimpleNamespace(
                reference=Path("o"), actual=Path("g"), width=None, height=None,
                reference_layout=None, reference_origin=None, actual_layout=None,
                actual_origin=None, stability_reference=[Path("o2")],
                held_out=Path("o3"), minimum_stable_percent=10)
            with self.assertRaisesRegex(EvidenceError, "matching anchored"):
                _reviewed_frames(args)

    def test_gpu_effect_requires_witnesses_not_serialization_identity(self):
        from tools.evidence import sha256_bytes

        def frame(mode, *, prefix_sha="1" * 64, caller="0x1234", occurrence=1,
                  kind="frame", witness=None, input_sha="i" * 64):
            item = {
                "mode": mode, "kind": kind,
                "anchor": {"entry": "_GfxPresent", "caller": caller,
                           "invocation": occurrence},
                "executable_sha256": "e" * 64,
                "observation_sha256": ("a" if mode == "gl" else "b") * 64,
                "library_sha256": ("l" if mode == "gl" else "m") * 64,
                "input_sha256": input_sha, "prefix_sha256": prefix_sha,
                "width": 2, "height": 1, "layout": "BGRA8", "origin": "top_left",
            }
            if witness is not None:
                item["resolve_witness"] = witness
            return item

        reference = frame("gl")
        actual = frame("gl-live", input_sha="different" * 7)
        exact = fc.gpu_effect_record(
            "/tmp/frame-0-pre.bgra", "/tmp/frame-1-present.bgra",
            reference, actual, pixel_exact=True)
        self.assertEqual(exact["disposition"], "exact", exact)
        self.assertEqual(exact["effects"], ["presented-frame-pixels"])
        self.assertEqual(exact["input_correspondence"], "matched")
        self.assertEqual(exact["identity"]["reference"]["entry"], fc.PRESENT_ENTRY)
        self.assertEqual(exact["identity"]["reference"]["caller"], "0x1234")
        self.assertEqual(exact["identity"]["reference"]["effect_occurrence"], 1)
        self.assertIsNone(exact["identity"]["reference"]["invocation"])
        self.assertEqual(exact["identity"]["reference"]["invocation_kind"], "effect")

        mismatched = fc.gpu_effect_record(
            "/tmp/frame-0-pre.bgra", "/tmp/frame-1-present.bgra",
            reference, frame("gl-live", prefix_sha="2" * 64),
            pixel_exact=True)
        self.assertEqual(mismatched["disposition"], "incomparable")
        self.assertEqual(mismatched["effects"], [])
        self.assertIn("rendering inputs", " ".join(mismatched["findings"]))
        different_pixel = fc.gpu_effect_record(
            "/tmp/frame-0-pre.bgra", "/tmp/frame-1-present.bgra",
            reference, actual, pixel_exact=False)
        self.assertEqual(different_pixel["disposition"], "divergent")
        self.assertEqual(different_pixel["effects"], [])
        wrong_anchor = fc.gpu_effect_record(
            "/tmp/frame-0-pre.bgra", "/tmp/frame-1-present.bgra",
            reference, frame("gl-live", occurrence=2),
            pixel_exact=True)
        self.assertEqual(wrong_anchor["disposition"], "incomparable")

        witness = {
            "format": "eu4-resolve-witness/v1", "operation": "resolve-destination",
            "source": {"kind": "render-target", "width": 4, "height": 2,
                       "format": 0x8058, "samples": 1,
                       "content_sha256": "1" * 64},
            "destination": {"kind": "texture-level", "level": 0, "width": 4,
                            "height": 2, "format": 0x8058, "samples": 1,
                            "previous_sha256": "2" * 64,
                            "fully_overwritten": False},
            "source_region": [0, 0, 4, 2],
            "destination_region": [0, 0, 4, 2],
            "mask": 0x4000, "filter": 0x2600,
            "effect": {"caller": "0x1234", "occurrence": 1,
                       "resource": "destination", "phase": "after"},
        }
        def resolve(mode, data, *, input_sha="x" * 64):
            return {
                "mode": mode, "kind": "destination",
                "anchor": {"entry": "_GfxResolve", "caller": "0x1234",
                           "occurrence": 1, "resource": "destination",
                           "phase": "after"},
                "executable_sha256": "e" * 64,
                "observation_sha256": ("c" if mode == "gl" else "d") * 64,
                "library_sha256": ("l" if mode == "gl" else "m") * 64,
                "input_sha256": input_sha, "resolve_witness": data,
                "width": 4, "height": 2, "layout": "BGRA8",
                "origin": "lower_left",
            }
        resolved = fc.gpu_effect_record(
            "/tmp/destination-post.bgra", "/tmp/destination-post-2.bgra",
            resolve("gl", witness, input_sha="a" * 64),
            resolve("gl-live", witness, input_sha="b" * 64),
            pixel_exact=True)
        self.assertEqual(resolved["disposition"], "exact", resolved)
        self.assertEqual(resolved["effects"], ["resolve-destination-pixels"])
        changed = json.loads(json.dumps(witness))
        changed["source"]["content_sha256"] = "3" * 64
        mismatch = fc.gpu_effect_record(
            "/tmp/destination-post.bgra", "/tmp/destination-post-2.bgra",
            resolve("gl", witness), resolve("gl-live", changed),
            pixel_exact=True)
        self.assertEqual(mismatch["disposition"], "incomparable")
        incomplete = json.loads(json.dumps(witness))
        incomplete["source"]["content_sha256"] = None
        incomplete_result = fc.gpu_effect_record(
            "/tmp/destination-post.bgra", "/tmp/destination-post-2.bgra",
            resolve("gl", incomplete), resolve("gl-live", incomplete),
            pixel_exact=True)
        self.assertEqual(incomplete_result["disposition"], "incomparable")

        # Re-admission recomputes every identity and the exact pixel bytes.
        lib = support.scratch(self, prefix="gpu-lib-").resolve() / "libeu4-gl-live.dylib"
        lib.write_bytes(b"candidate-library")
        actual["library_sha256"] = sha256_bytes(lib.read_bytes())
        exact = fc.gpu_effect_record(
            "/tmp/frame-0-pre.bgra", "/tmp/frame-3-present.bgra",
            reference, actual, pixel_exact=True)
        record = {
            "id": "gpu-1", "pair": "gl/gl-live", "reviewed": True,
            "revision": "a" * 40,
            "contract": sha256_bytes(Path(fc.__file__).read_bytes()),
            "input_differences": {}, "disposition": "exact",
            "effects": ["presented-frame-pixels"], "findings": [],
            "observations": [exact["identity"]["reference"],
                             exact["identity"]["candidate"]],
        }
        plan = {"revision": record["revision"],
                "reviewedContract": record["contract"],
                "libraries": {"gl-live": str(lib), "metal-live": None}}
        pixels = b"P" * 8

        def verified(path, *, role):
            if path.name == "frame-0-pre.bgra":
                return pixels, reference
            return pixels, actual

        with mock.patch.object(fc.artifacts, "build_current", return_value=True), \
                mock.patch("tools.capture.verified_frame", side_effect=verified):
            self.assertIsNone(fc._gpu_progress_rejection(record, plan))
            tampered = json.loads(json.dumps(record))
            tampered["observations"][1]["prefix_sha256"] = "2" * 64
            self.assertIsNotNone(fc._gpu_progress_rejection(tampered, plan))
            tampered = json.loads(json.dumps(record))
            tampered["observations"][1]["input_sha256"] = "ignored-workload-digest"
            self.assertIsNone(fc._gpu_progress_rejection(tampered, plan))
            tampered = json.loads(json.dumps(record))
            tampered["observations"][0]["executable_sha256"] = "different"
            self.assertIsNotNone(fc._gpu_progress_rejection(tampered, plan))
            tampered = json.loads(json.dumps(record))
            tampered["effects"] = ["other-effect"]
            self.assertIsNotNone(fc._gpu_progress_rejection(tampered, plan))
            tampered = json.loads(json.dumps(record))
            tampered["reviewed"] = False
            self.assertIsNotNone(fc._gpu_progress_rejection(tampered, plan))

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

        def cli(*arguments):
            return subprocess.run([sys.executable, "-m", "tools.compare", *arguments],
                                  cwd=REPO_ROOT, capture_output=True, text=True)

        reference = write("reference", [(0, 0, a, 2, 2, "RGBA8")], "reference")
        manifest = str(reference / "observations.json")
        def run(candidate):
            return cli("--reference-manifest", manifest,
                       "--actual-manifest", str(candidate / "observations.json"))

        self.assertEqual(run(write("exact", [(0, 0, a, 2, 2, "BGRA8")],
                                   "completed")).returncode, 0)
        self.assertEqual(run(write("divergent", [(0, 0, b, 2, 2, "BGRA8")],
                                   "completed")).returncode, 1)
        missing = write("missing", [(0, 0, a, 2, 2, "BGRA8")], "completed")
        document = json.loads((missing / "observations.json").read_text())
        (missing / document["observations"][0]["file"]).unlink()
        incomplete = run(missing)
        self.assertEqual(incomplete.returncode, 1)
        self.assertEqual(json.loads(incomplete.stdout)["status"], "incomplete")

        for arguments in (
                ["--reference-manifest", manifest, "--actual-manifest", manifest,
                 "--width", "2"],
                ["--reference", manifest, "--actual", manifest,
                 "--actual-manifest", manifest],
                ["--reference", manifest, "--actual", manifest,
                 "--first-operation", "0"]):
            with self.subTest(arguments=arguments):
                completed = cli(*arguments)
                self.assertEqual(completed.returncode, 2, completed.stderr)
