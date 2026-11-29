"""Restricted replay evidence and diagnostic selected-draw comparison."""

from __future__ import annotations

import copy
import hashlib
import tempfile
import unittest
from pathlib import Path

from automation import agent_tools, gfx_gl_control_qualification
from automation import gfx_gl_replay_input as replay_input


def _sha_bytes(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class EvidenceDerivationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.output_temporary = tempfile.TemporaryDirectory()
        self.output_root = Path(self.output_temporary.name)
        self.addCleanup(self.output_temporary.cleanup)
        self.frame = self.root / "frame"
        (self.frame / "blobs").mkdir(parents=True)
        (self.frame / "blobs" / "seed.bin").write_bytes(b"\x00" * 64)
        (self.frame / "blobs" / "reference.bin").write_bytes(b"\x01" * 64)
        self.seed_sha = _sha_bytes(b"\x00" * 64)
        self.reference_sha = _sha_bytes(b"\x01" * 64)
        self.events = [
            {"kind": "clear", "index": 7, "flags": 7, "color": [0, 0, 0, 1],
             "depth": 1, "stencil": 0,
             "target": {"framebuffer": 0, "draw_buffer": "0x405",
                        "read_buffer": "0x405", "width": 4, "height": 4},
             "state": {"scissor": {"enabled": False, "box": [0, 0, 4, 4]},
                       "color_mask": [1, 1, 1, 1], "depth_mask": True,
                       "stencil_mask": -1}},
            {"kind": "draw", "index": 14,
             "state": {
                 "blend": {"enabled": False, "src_rgb": "0x1",
                           "dst_rgb": "0x0", "src_alpha": "0x1",
                           "dst_alpha": "0x0", "equation_rgb": "0x8006",
                           "equation_alpha": "0x8006"},
                 "color_mask": [1, 1, 1, 1],
                 "depth": {"test": True, "write": True, "func": "0x203",
                           "range": [0.0, 1.0]},
                 "stencil": {"test": True, "func": "0x207", "ref": 0,
                             "value_mask": -1, "fail": "0x1e00",
                             "zfail": "0x1e00", "zpass": "0x1e00",
                             "write_mask": -1},
                 "cull": {"enabled": False, "mode": "0x405",
                          "front": "0x901"},
                 "polygon": {"mode": ["0x1b02", "0x1b02"],
                             "offset_fill": False, "offset_factor": 0,
                             "offset_units": 0},
                 "alpha_test": {"enabled": False, "func": "0x206", "ref": 1},
                 "scissor": {"enabled": False, "box": [0, 0, 4, 4]},
                 "framebuffer_srgb": False, "dither": True,
                 "multisample": True,
                 "logic_op": {"enabled": False, "mode": "0x0"},
                 "viewport": [0, 0, 4, 4]},
             "target": {"framebuffer": 0, "draw_buffer": "0x405",
                        "read_buffer": "0x405", "width": 4, "height": 4},
             "draw": {"mode": 4, "count": 6, "indexed": True},
             "default_checkpoint": {
                 "schema": "gfx-default-framebuffer-checkpoint/v1",
                 "event": 14, "target": "0", "resource": "fb:0",
                 "timing": "pre_event",
                 "status": "captured", "file": "seed.bin",
                 "sha256": self.seed_sha, "width": 4,
                 "height": 4, "session_id": "s", "bytes": 64,
                 "pixel_format": "BGRA8", "origin": "lower_left"}},
            {"kind": "draw", "index": 15,
             "target": {"framebuffer": 0, "width": 4, "height": 4},
             "draw": {"mode": 4, "count": 6, "indexed": True},
             "default_checkpoint": {
                 "schema": "gfx-default-framebuffer-checkpoint/v1",
                 "event": 15, "target": "0", "resource": "fb:0",
                 "timing": "pre_event",
                 "status": "captured", "file": "reference.bin",
                 "sha256": self.reference_sha, "width": 4,
                 "height": 4, "session_id": "s", "bytes": 64,
                 "pixel_format": "BGRA8", "origin": "lower_left"}},
        ]

    def tearDown(self):
        self.temporary.cleanup()

    def _derive(self, *, drawable=None, events=None):
        trace = {
            "gl": ({"drawable_observed": True, "drawable": drawable}
                   if drawable is not None else {"drawable_observed": False}),
            "_events": events if events is not None else self.events,
        }
        seal = {"session_id": "s", "capture_frame_id": 1, "present_index": 904,
                "event_stream_sha256": "0" * 64}
        return replay_input.derive_evidence(
            trace, seal, checkpoint_event=15, draw_event=14,
            resource="fb:0", width=4, height=4)

    def test_a_complete_clear_history_proves_depth_and_stencil(self):
        evidence = self._derive(drawable=self._drawable())
        self.assertEqual(evidence["status"], "proven", evidence)
        self.assertEqual(evidence["prestate"]["depth"]["source"],
                         "clear_history")
        self.assertEqual(evidence["prestate"]["stencil"]["source"],
                         "clear_history")

    def test_a_foreign_pre_draw_seed_is_refused(self):
        for field, value in (("session_id", "foreign-session"),
                             ("capture_frame_id", 99)):
            with self.subTest(field=field):
                events = copy.deepcopy(self.events)
                events[1]["default_checkpoint"][field] = value
                evidence = self._derive(drawable=self._drawable(),
                                        events=events)
                self.assertEqual(evidence["status"], "missing", evidence)
                self.assertTrue(
                    any(field.split("_")[0] in item or "identity differs" in item
                        for item in evidence["missing"]),
                    evidence["missing"])

    def test_a_later_writer_breaks_the_clear_history(self):
        events = list(self.events)
        events.insert(1, {
            "kind": "draw", "index": 10,
            "target": {"framebuffer": 0, "width": 4, "height": 4},
            "draw": {"mode": 4, "count": 6, "indexed": True},
        })
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("depth" in item
                            for item in evidence["missing"]))

    def test_a_scissored_clear_does_not_prove_full_coverage(self):
        events = copy.deepcopy(self.events)
        events[0]["state"]["scissor"] = {"enabled": True,
                                         "box": [0, 0, 2, 2]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("scissor" in item
                            for item in evidence["missing"]))

    def test_a_negative_scissor_origin_that_shortens_the_far_edge_is_partial(self):
        # Width equals the target extent, but the right edge stops at 2 of 4.
        events = copy.deepcopy(self.events)
        events[0]["state"]["scissor"] = {"enabled": True,
                                         "box": [-2, 0, 4, 4]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing", evidence)
        self.assertIsNone(evidence["prestate"]["depth"])
        self.assertIsNone(evidence["prestate"]["stencil"])
        self.assertTrue(any("scissor" in item
                            for item in evidence["missing"]))

    def test_a_negative_scissor_origin_that_reaches_the_far_edge_covers(self):
        events = copy.deepcopy(self.events)
        events[0]["state"]["scissor"] = {"enabled": True,
                                         "box": [-2, -2, 6, 6]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "proven", evidence)

    def test_a_positive_scissor_offset_is_partial(self):
        events = copy.deepcopy(self.events)
        events[0]["state"]["scissor"] = {"enabled": True,
                                         "box": [1, 0, 4, 4]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing", evidence)

    def test_a_partial_depth_stencil_clear_cannot_authorize_uniform_state(self):
        events = copy.deepcopy(self.events)
        events[0]["flags"] = 0x2 | 0x4  # GL_DEPTH_BUFFER_BIT | STENCIL
        events[0]["state"]["scissor"] = {"enabled": True,
                                         "box": [0, 0, 2, 2]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing", evidence)
        self.assertIsNone(evidence["prestate"]["depth"])
        self.assertIsNone(evidence["prestate"]["stencil"])
        self.assertFalse(any((record or {}).get("source") == "clear_history"
                             for record in (evidence["prestate"]["depth"],
                                            evidence["prestate"]["stencil"])))

    def test_an_unscissored_full_clear_covers(self):
        events = copy.deepcopy(self.events)
        events[0]["state"]["scissor"] = {"enabled": False,
                                         "box": [0, 0, 1, 1]}
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "proven", evidence)
        self.assertEqual(evidence["prestate"]["depth"]["source"],
                         "clear_history")

    def test_an_unrecorded_clear_mask_is_not_assumed(self):
        events = copy.deepcopy(self.events)
        events[0].pop("state")
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("mask state was not recorded" in item
                            for item in evidence["missing"]))

    def _captured_depth_stencil(self, events, *, width=4, height=4):
        import struct
        depth = struct.pack("<%df" % (width * height),
                            *([0.5] * (width * height)))
        stencil = bytes([0x5A]) * (width * height)
        (self.frame / "blobs" / "depth.bin").write_bytes(depth)
        (self.frame / "blobs" / "stencil.bin").write_bytes(stencil)
        events[1]["default_checkpoint"]["depth"] = {
            "file": "depth.bin", "sha256": _sha_bytes(depth),
            "bytes": len(depth), "format": "f32", "width": width,
            "height": height}
        events[1]["default_checkpoint"]["stencil"] = {
            "file": "stencil.bin", "sha256": _sha_bytes(stencil),
            "bytes": len(stencil), "format": "u8", "width": width,
            "height": height}
        return events

    def test_a_captured_depth_stencil_seed_is_proven(self):
        events = self._captured_depth_stencil(copy.deepcopy(self.events))
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "proven", evidence)
        self.assertEqual(evidence["prestate"]["depth"]["source"],
                         "checkpoint")
        self.assertEqual(evidence["prestate"]["stencil"]["source"],
                         "checkpoint")
        self.assertEqual(evidence["prestate"]["depth"]["format"], "f32")
        self.assertEqual(evidence["prestate"]["stencil"]["format"], "u8")

    def test_a_resolved_multisample_depth_seed_is_unsupported(self):
        events = self._captured_depth_stencil(copy.deepcopy(self.events))
        evidence = self._derive(drawable=self._drawable(samples=4),
                                events=events)
        self.assertEqual(evidence["status"], "unsupported_state")
        self.assertTrue(any("multisampled" in item
                            for item in evidence["unsupported"]))

    def test_a_non_back_read_buffer_is_unsupported(self):
        events = copy.deepcopy(self.events)
        events[1]["target"]["read_buffer"] = "0x404"
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "unsupported_state")
        self.assertTrue(any("read buffer" in item
                            for item in evidence["unsupported"]))

    def test_an_absent_depth_record_on_a_depth_using_draw_is_unsupported(self):
        events = copy.deepcopy(self.events)
        events[1]["default_checkpoint"]["depth"] = {
            "status": "absent", "bits": 0}
        evidence = self._derive(
            drawable=self._drawable(depth_bits=0), events=events)
        self.assertEqual(evidence["status"], "unsupported_state")
        self.assertTrue(any("no depth buffer" in item
                            for item in evidence["unsupported"]))

    def test_a_captured_seed_of_the_wrong_extent_is_missing(self):
        events = self._captured_depth_stencil(copy.deepcopy(self.events),
                                             width=8, height=8)
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("depth seed is unproven" in item
                            for item in evidence["missing"]))

    def test_the_target_checkpoint_cannot_be_a_prestate_seed(self):
        events = copy.deepcopy(self.events)
        events[1]["default_checkpoint"]["file"] = "reference.bin"
        events[1]["default_checkpoint"]["sha256"] = self.reference_sha
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "unsupported_state")
        self.assertTrue(any("reference output" in item
                            for item in evidence["unsupported"]))


    def _drawable(self, **overrides):
        value = {
            "samples": 0, "sample_buffers": 0, "depth_bits": 32,
            "stencil_bits": 8, "red_bits": 8, "green_bits": 8,
            "blue_bits": 8, "alpha_bits": 8, "double_buffer": True,
            "stereo": False, "drawn_framebuffer_binding": 0,
            "format_identity": {
                "source": "test-cgl-pixel-format-query",
                "color_format": "RGBA8",
                "depth_format": "DEPTH_COMPONENT32",
                "stencil_format": "STENCIL_INDEX8",
                "render_target_path": "default-double-buffered-back",
                "samples": 0,
                "sample_buffers": 0,
            },
        }
        value.update(overrides)
        return value

    def test_a_captured_drawable_without_a_format_identity_is_unproven(self):
        drawable = self._drawable()
        drawable.pop("format_identity")
        evidence = self._derive(drawable=drawable)
        self.assertEqual(evidence["status"], "missing", evidence)
        self.assertEqual(evidence["drawable_equivalence"], "unproven")
        self.assertTrue(any("internal pixel/depth/stencil" in item
                            for item in evidence["missing"]))

    def test_a_draw_without_logic_op_state_is_refused(self):
        events = copy.deepcopy(self.events)
        events[1]["state"].pop("logic_op", None)
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("logic_op" in item
                            for item in evidence["missing"]))

    def test_a_clear_without_a_scissor_record_is_not_proven(self):
        events = copy.deepcopy(self.events)
        events[0]["state"].pop("scissor")
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("scissor" in item
                            for item in evidence["missing"]))

    def test_a_clear_with_depth_mask_zero_is_not_proven(self):
        events = copy.deepcopy(self.events)
        events[0]["state"]["depth_mask"] = 0
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("depth" in item and "unproven" in item
                            for item in evidence["missing"]))

    def test_a_clear_cannot_substitute_for_the_colour_seed(self):
        events = copy.deepcopy(self.events)
        events[1].pop("default_checkpoint")
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("pre-draw colour seed was not captured" in item
                            for item in evidence["missing"]))

    def test_a_targetless_writer_is_not_ignored(self):
        events = copy.deepcopy(self.events)
        events.insert(1, {"kind": "draw", "index": 10,
                          "draw": {"mode": 4, "count": 6, "indexed": True}})
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("no recorded target" in item
                            for item in evidence["missing"]))

    def test_an_unsupported_copy_is_not_ignored(self):
        events = copy.deepcopy(self.events)
        events.insert(1, {"kind": "resolve",
                          "operation": "glCopyTexSubImage2D",
                          "source_framebuffer": 0})
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("unsupported" in item
                            for item in evidence["missing"]))

    def test_a_non_finite_clear_depth_value_is_refused_without_raising(self):
        events = copy.deepcopy(self.events)
        events[0]["depth"] = 10 ** 1000
        events[1]["default_checkpoint"].pop("depth", None)
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("clear depth value" in item
                            for item in evidence["missing"]))

    def test_a_clear_without_a_depth_value_is_not_proven(self):
        events = copy.deepcopy(self.events)
        events[0].pop("depth")
        events[1]["default_checkpoint"].pop("depth", None)
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("clear depth value" in item
                            for item in evidence["missing"]))

    def test_a_clear_without_a_stencil_value_is_not_proven(self):
        events = copy.deepcopy(self.events)
        events[0].pop("stencil")
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "missing")
        self.assertTrue(any("clear stencil value" in item
                            for item in evidence["missing"]))

    def test_an_unclassified_event_kind_is_not_ignored(self):
        events = copy.deepcopy(self.events)
        events.insert(1, {"kind": "scene_entry", "seq": 1})
        with self.assertRaises(replay_input.ReplayInputError):
            self._derive(drawable=self._drawable(), events=events)

    def test_a_v2_checkpoint_record_is_accepted(self):
        events = copy.deepcopy(self.events)
        events[1]["default_checkpoint"]["schema"] = \
            "gfx-default-framebuffer-checkpoint/v2"
        evidence = self._derive(drawable=self._drawable(), events=events)
        self.assertEqual(evidence["status"], "proven", evidence)


class SamplerBindingValidationTests(unittest.TestCase):
    def test_two_samplers_may_share_one_captured_unit(self):
        replay_input._validate_sampler_bindings(
            [{"name": "texA", "type": "sampler", "unit": 1},
             {"name": "texB", "type": "sampler", "unit": 1}],
            [{"unit": 1}])

    def test_an_uncaptured_unit_is_refused(self):
        with self.assertRaises(replay_input.ReplayInputError):
            replay_input._validate_sampler_bindings(
                [{"name": "texA", "type": "sampler", "unit": 2}],
                [{"unit": 1}])

    def test_a_contradictory_binding_is_refused(self):
        with self.assertRaises(replay_input.ReplayInputError):
            replay_input._validate_sampler_bindings(
                [{"name": "texA", "type": "sampler", "unit": 1},
                 {"name": "texA", "type": "sampler", "unit": 2}],
                [{"unit": 1}, {"unit": 2}])

    def test_a_sampler_array_is_refused(self):
        with self.assertRaises(replay_input.ReplayInputError) as caught:
            replay_input._validate_sampler_bindings(
                [{"name": "tex[0]", "type": "sampler", "unit": 1}],
                [{"unit": 1}])
        self.assertEqual(caught.exception.kind, "sampler_array_unsupported")

    def test_a_sampler_without_a_unit_is_refused(self):
        with self.assertRaises(replay_input.ReplayInputError):
            replay_input._validate_sampler_bindings(
                [{"name": "texA", "type": "sampler"}], [{"unit": 1}])


class ComparisonTests(unittest.TestCase):
    def test_caller_images_only_produce_diagnostic_results(self):
        with tempfile.TemporaryDirectory() as temporary:
            image = Path(temporary) / "output.bgra"
            control = image.with_name("control.bgra")
            image.write_bytes(bytes((1, 2, 3, 4)))
            with self.assertRaises(SystemExit) as retired:
                agent_tools._parser().parse_args(["eu4_capture", "gl-control-qualify"])
            self.assertEqual(retired.exception.code, 2)

            args = agent_tools._parser().parse_args([
                "eu4_capture", "gl-control-compare", "--live-image", str(image),
                "--control-image", str(control), "--width", "1", "--height", "1",
            ])
            for payload, status, verdict in (
                    (bytes((1, 2, 3, 4)), "ok", "equal"),
                    (bytes((1, 2, 3, 5)), "ok", "different"),
                    (bytes(3), "invalid", None)):
                with self.subTest(verdict=verdict):
                    control.write_bytes(payload)
                    result = agent_tools.eu4_capture(args)
                    self.assertEqual(result["status"], status)
                    self.assertEqual(result["outcome"].get("verdict"), verdict)
                    self.assertFalse(result["outcome"]["qualified"])
                    self.assertNotIn("attribution", result["result"])
                    self.assertNotIn("metal_blame_allowed", result["result"])
                    if status == "invalid":
                        self.assertEqual(result["result"]["kind"], "invalid_payload")

    def test_alpha_difference_and_truncated_payload_are_visible(self):
        compare = gfx_gl_control_qualification.compare_payloads
        self.assertFalse(compare(b"\x01\x02\x03\x04", b"\x01\x02\x03\xff", 1, 1)["exact"])
        with self.assertRaisesRegex(gfx_gl_control_qualification.QualificationError, "invalid_payload"):
            compare(bytes(4), bytes(3), 1, 1)
