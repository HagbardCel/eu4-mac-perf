"""Agent-facing experiment surface: authorization, probe refusal, PNG preview."""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from automation import live_gfx

ROOT = Path(__file__).resolve().parents[1]


class ProbeSurfaceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.exe = self.root / "eu4"
        self.exe.write_bytes(b"pinned stub")
        self.run_root = self.root / "run"
        self.run_root.mkdir()
        self.output_root = self.run_root / "experiments"


    def test_png_preview_is_a_real_png(self) -> None:
        width = height = 2
        bgra = bytes([0, 0, 255, 255] * width * height)
        path = self.root / "preview.png"
        live_gfx._write_png(path, bgra, width, height)
        payload = path.read_bytes()
        self.assertTrue(payload.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn(b"IHDR", payload[:32])

    def test_status_levels_are_not_collapsed(self) -> None:
        output = self.root / "experiment"
        output.mkdir()
        raw = output / "checkpoint-after-draw-1.bgra"
        raw.write_bytes(b"\x00" * (4 * 4 * 4))
        checkpoint = {
            "checkpoint": "after-draw",
            "target": {"width": 4, "height": 4},
            "capture": {"raw_file": raw.name},
            "status": {
                "draw_reached": 1,
                "draw_encoded": 1,
                "gpu_completed": 1,
                "pixels_captured": 1,
                "presented": 0,
            },
        }
        (output / "checkpoint-after-draw-1.json").write_text(json.dumps(checkpoint))
        (output / "draw-route.json").write_text(json.dumps({"route": "live"}))
        status = live_gfx._read_status(output)
        self.assertTrue(status["draw_reached"])
        self.assertTrue(status["draw_encoded"])
        self.assertTrue(status["gpu_completed"])
        self.assertTrue(status["pixels_captured"])
        self.assertFalse(status["presented"])
        inspected = live_gfx._inspect(output)
        self.assertEqual(inspected["checkpoints"][0]["checkpoint"], "after-draw")


class ScreenshotRetryTests(unittest.TestCase):
    def test_over_threshold_capture_does_not_stop_discovery(self) -> None:
        self.assertFalse(live_gfx._window_retry_should_stop(
            {"status": "captured", "qualified": False}
        ))
        self.assertFalse(live_gfx._window_retry_should_stop({"status": "missing"}))
        self.assertTrue(live_gfx._window_retry_should_stop(
            {"status": "captured", "qualified": True}
        ))

    def test_similarity_threshold_is_explicit(self) -> None:
        self.assertTrue(live_gfx._similarity_ok(
            {"status": "compared", "mean_abs_error": 1.9}, 2.0
        ))
        self.assertFalse(live_gfx._similarity_ok(
            {"status": "compared", "mean_abs_error": 2.1}, 2.0
        ))
        self.assertFalse(live_gfx._similarity_ok(
            {"status": "unavailable", "mean_abs_error": 0.0}, 2.0
        ))


class ProbeLaunchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.exe = self.root / "eu4"
        self.exe.write_bytes(b"pinned stub")
        self.sha = hashlib.sha256(self.exe.read_bytes()).hexdigest()
        self.run_root = self.root / "run"
        self.run_root.mkdir()
        self.output_root = self.run_root / "experiments"


    def test_probe_rejects_invalid_timeout_before_spawn(self) -> None:

        output = self.output_root / "invalid-timeout"
        for value in (math.nan, math.inf, -math.inf, 0, -1):
            stderr = io.StringIO()
            with patch("sys.stderr", stderr), patch("subprocess.Popen") as popen:
                code = live_gfx.main([
                    "probe", "--backend", "metal", "--checkpoint", "after-draw",
                    f"--timeout={value}", "--output", str(output),

                ])
            self.assertEqual(code, live_gfx.EXIT_INCOMPLETE)
            self.assertIn("--timeout", stderr.getvalue())
            popen.assert_not_called()
            self.assertFalse(output.exists())


    def test_probe_rejects_invalid_occurrence(self) -> None:
        for value in ("0", "-1", "2147483648"):
            stderr = io.StringIO()
            with patch("sys.stderr", stderr):
                code = live_gfx.main([
                    "probe", "--backend", "metal", "--checkpoint", "after-draw",
                    "--occurrence", value, "--output", str(self.output_root / "bad"),

                ])
            self.assertEqual(code, live_gfx.EXIT_INCOMPLETE)
            self.assertIn("--occurrence", stderr.getvalue())

    def test_probe_passes_executable_identity_and_caller_to_launcher(self) -> None:

        identity = {"executable": str(self.exe), "executable_sha256": self.sha}
        library = self.root / "libeu4_metal_boot.dylib"
        library.write_bytes(b"library")
        launched = []
        envs = []

        def fake_launch(output, **kwargs):
            launched.append(output)
            envs.append(dict(kwargs.get("env_overrides") or {}))
            output.mkdir(parents=True, exist_ok=True)
            raw = output / "checkpoint-after-draw-1.bgra"
            raw.write_bytes(b"\x00\x00\x00\xff")
            (output / "checkpoint-after-draw-1.json").write_text(json.dumps({
                "schema": "gfx-checkpoint/v1",
                "checkpoint": "after-draw",
                "target": {"width": 1, "height": 1},
                "capture": {"raw_file": raw.name},
                "status": {
                    "draw_reached": 1, "draw_encoded": 1, "gpu_completed": 1,
                    "pixels_captured": 1, "presented": 0,
                },
            }))
            return {"pid": 1234}

        import types
        bench = types.SimpleNamespace(
            gog_identity=lambda: identity, sha256=lambda path: "library-sha"
        )
        import sys
        benchmark = self.root / "benchmark"
        benchmark.mkdir()
        with patch("automation.test_profiles.live_allowed", return_value=True), \
             patch.dict(sys.modules, {
            "eu4_benchmark": bench,
            "eu4_metal_boot": types.SimpleNamespace(
                build_library=lambda arch="x86_64": library,
                launch_session=fake_launch,
            ),
        }):
            code = live_gfx.main([
                "probe", "--backend", "metal", "--checkpoint", "after-draw",
                "--occurrence", "1", "--timeout", "30",
                "--output", str(self.output_root / "probe"),

            ])
        self.assertEqual(code, live_gfx.EXIT_COMPLETE)
        self.assertEqual(len(launched), 1)
        self.assertEqual(envs[0]["EU4_GFX_CHECKPOINT_CALLER_RVA"], "0")
        with patch("automation.test_profiles.live_allowed", return_value=True), \
             patch.dict(sys.modules, {
            "eu4_benchmark": bench,
            "eu4_metal_boot": types.SimpleNamespace(
                build_library=lambda arch="x86_64": library,
                launch_session=fake_launch,
            ),
        }):
            second = live_gfx.main([
                "probe", "--backend", "metal", "--checkpoint", "after-draw",
                "--caller-rva", "0x1234", "--occurrence", "1", "--timeout", "30",
                "--output", str(self.output_root / "probe2"),

            ])
        self.assertEqual(second, live_gfx.EXIT_COMPLETE)
        self.assertEqual(envs[1]["EU4_GFX_CHECKPOINT_CALLER_RVA"], "0x1234")
        result = json.loads((self.output_root / "probe" / "probe-result.json").read_text())
        self.assertTrue(result["status"]["pixels_captured"])
        self.assertIsNone(result["status"]["reference_matched"])
        self.assertEqual(envs[0]["EU4_GFX_EXECUTABLE_SHA256"], self.sha)


    def test_probe_after_present_uses_launch_identity(self) -> None:
        import types

        identity = {"executable": str(self.exe), "executable_sha256": self.sha}
        library = self.root / "libeu4_metal_boot.dylib"
        library.write_bytes(b"library")
        references = {}
        for width, height in ((2, 2), (4, 4)):
            path = self.root / f"reference-{width}x{height}.png"
            live_gfx._write_png(path, bytes((0, 0, 255, 255)) * width * height,
                                width, height)
            references[(width, height)] = path

        def launcher(overrides):
            def fake(output, **kwargs):
                env = kwargs.get("env_overrides") or {}
                output.mkdir(parents=True, exist_ok=True)
                if overrides is None:
                    return {"pid": 1234}
                payload = bytes((0, 0, 255, 255)) * 4
                (output / "checkpoint-after-present-1.bgra").write_bytes(payload)
                descriptor = {
                    "schema": "gfx-checkpoint/v1", "checkpoint": "after-present",
                    "occurrence": 1, "caller": {"pid": 1234},
                    "executable_sha256": env["EU4_GFX_EXECUTABLE_SHA256"],
                    "library_sha256": env["EU4_GFX_LIBRARY_SHA256"],
                    "session": env["EU4_GFX_STARTUP_ID"],
                    "target": {"width": 2, "height": 2},
                    "capture": {"raw_file": "checkpoint-after-present-1.bgra",
                                "raw_bytes": len(payload),
                                "raw_sha256": hashlib.sha256(payload).hexdigest()},
                    "gpu": {"completed": True, "command_status": 4},
                    "presentation": {"shown": True, "drawable_readback": True},
                }
                descriptor.update(overrides)
                (output / "checkpoint-after-present-1.json").write_text(
                    json.dumps(descriptor))
                (output / "presented.json").write_text(json.dumps({
                    "shown": True, "occurrence": 1,
                    "checkpoint_file": "checkpoint-after-present-1.json"}))
                return {"pid": 1234}
            return fake

        bench = types.SimpleNamespace(
            gog_identity=lambda: identity, sha256=lambda path: "library-sha")
        cases = [
            ("valid", {}, True, (2, 2)),
            ("session", {"session": "synthetic"}, False, (2, 2)),
            ("library", {"library_sha256": "wrong"}, False, (2, 2)),
            ("pid", {"caller": {"pid": 99}}, False, (2, 2)),
            ("reference", {}, True, (4, 4)),
            ("missing", None, False, (2, 2)),
        ]
        for label, overrides, presented, extent in cases:
            with self.subTest(label):
                output = self.output_root / f"after-present-{label}"
                with patch("automation.test_profiles.live_allowed",
                           return_value=True), patch.dict(sys.modules, {
                    "eu4_benchmark": bench,
                    "eu4_metal_boot": types.SimpleNamespace(
                        build_library=lambda arch="x86_64": library,
                        launch_session=launcher(overrides)),
                }):
                    code = live_gfx.main([
                        "probe", "--backend", "metal", "--checkpoint",
                        "after-present", "--occurrence", "1", "--timeout", "30",
                        "--reference", str(references[extent]),
                        "--output", str(output)])
                self.assertIn(code, (live_gfx.EXIT_INCOMPLETE,
                                     live_gfx.EXIT_UNAVAILABLE))
                result = json.loads((output / "probe-result.json").read_text())
                self.assertEqual(result["presentation"]["presented"], presented,
                                 result["presentation"].get("reason"))
                self.assertEqual(result["status"]["presented"], presented)
                if label == "reference":
                    self.assertEqual(result["reference"]["status"], "incomparable")
                if not presented:
                    self.assertNotEqual(result["overall"], "presented")


class ReferenceEqualityTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            from PIL import Image  # noqa: F401
        except Exception:  # noqa: BLE001
            self.skipTest("PIL is not installed")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.width = 4
        self.height = 4
        self.bgra = bytes([0, 0, 255, 255] * self.width * self.height)
        self.raw = self.root / "checkpoint-after-draw-1.bgra"
        self.raw.write_bytes(self.bgra)
        self.checkpoint = {
            "checkpoint": "after-draw",
            "target": {"width": self.width, "height": self.height},
            "capture": {"raw_file": self.raw.name},
        }

    def test_pixel_equality_is_not_opengl_equivalence(self) -> None:
        reference = self.root / "identical.png"
        live_gfx._write_png(reference, self.bgra, self.width, self.height)
        result = live_gfx._compare_reference(reference, self.checkpoint, self.root)
        self.assertEqual(result["status"], "compared")
        self.assertTrue(result["comparable"])
        self.assertTrue(result["pixels_identical"])
        self.assertFalse(result["authenticated_opengl"])
        self.assertEqual(result["mismatched_pixels"], 0)
        self.assertNotIn("reference_matched", result)

    def test_alpha_only_difference_is_not_identical(self) -> None:
        from PIL import Image
        reference = self.root / "alpha-different.png"
        image = Image.frombytes(
            "RGBA", (self.width, self.height),
            live_gfx._bgra_to_rgba(self.bgra),
        )
        pixels = list(image.getdata())
        pixels[0] = (pixels[0][0], pixels[0][1], pixels[0][2], 0)
        image.putdata(pixels)
        image.save(reference)
        result = live_gfx._compare_reference(reference, self.checkpoint, self.root)
        self.assertEqual(result["status"], "compared")
        self.assertFalse(result["pixels_identical"])
        self.assertEqual(result["mismatched_pixels"], 1)
        self.assertEqual(result["maximum_channel_error"], 255)
        self.assertFalse(result["authenticated_opengl"])
        diff = Image.open(result["difference_image"]).convert("RGBA")
        diff_pixels = list(diff.getdata())
        self.assertIn((255, 0, 255, 255), diff_pixels)
        self.assertNotEqual(diff_pixels[0], (0, 0, 0, 255))

    def test_differing_reference_reports_metrics(self) -> None:
        from PIL import Image
        reference = self.root / "different.png"
        image = Image.frombytes(
            "RGBA", (self.width, self.height),
            live_gfx._bgra_to_rgba(self.bgra),
        )
        pixels = list(image.getdata())
        pixels[0] = (0, 255, 0, 255)
        image.putdata(pixels)
        image.save(reference)
        result = live_gfx._compare_reference(reference, self.checkpoint, self.root)
        self.assertEqual(result["status"], "compared")
        self.assertFalse(result["pixels_identical"])
        self.assertGreater(result["mismatched_pixels"], 0)
        self.assertGreater(result["maximum_channel_error"], 0)
        self.assertTrue(Path(result["difference_image"]).is_file())


class PresentationValidationTests(unittest.TestCase):
    """After-present identity, extent, payload and screenshot correspondence.

    Consolidated from the retired M4 campaign checker. The maintained owners are
    ``live_gfx._presentation_block`` and ``similarity_to_drawable``.
    """

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run = Path(self.tmp.name) / "run"
        self.run.mkdir()
        self.width = self.height = 8
        self.raw = bytes((0, 0, 255, 255)) * (self.width * self.height)
        (self.run / "drawable.bgra").write_bytes(self.raw)
        self.identity = {"executable_sha256": "a" * 64, "library_sha256": "b" * 64,
                         "session": "session-1", "pid": 7}
        self.descriptor = {
            "schema": "gfx-checkpoint/v1", "checkpoint": "after-present",
            "occurrence": 1, **self.identity, "caller": {"pid": 7},
            "target": {"width": self.width, "height": self.height},
            "capture": {"raw_file": "drawable.bgra", "raw_bytes": len(self.raw),
                        "raw_sha256": hashlib.sha256(self.raw).hexdigest()},
            "gpu": {"completed": True, "command_status": 4},
            "presentation": {"shown": True, "drawable_readback": True},
        }
        self.write_descriptor()

    def write_descriptor(self, occurrence: int = 1,
                         descriptor: dict | None = None) -> None:
        (self.run / f"checkpoint-after-present-{occurrence}.json").write_text(
            json.dumps(descriptor or self.descriptor))
        (self.run / "presented.json").write_text(json.dumps({
            "shown": True, "occurrence": occurrence,
            "checkpoint_file": f"checkpoint-after-present-{occurrence}.json"}))

    def block(self, **kwargs):
        return live_gfx._presentation_block(self.run, 1, **kwargs)

    def test_valid_presentation_and_missing_descriptor(self) -> None:
        block = self.block(identity=self.identity,
                           expected_extent=(self.width, self.height))
        self.assertTrue(block["presented"], block.get("reason"))
        self.assertEqual(block["occurrence"], 1)
        (self.run / "checkpoint-after-present-1.json").unlink()
        block = self.block()
        self.assertEqual(block["status"], "missing")
        self.assertFalse(block["presented"])

    def test_identity_and_extent_mismatches_are_refused(self) -> None:
        for label, identity, reason in (
            ("library", dict(self.identity, library_sha256="c" * 64),
             "library identity"),
            ("session", dict(self.identity, session="other"), "session"),
            ("pid", dict(self.identity, pid=8), "pid"),
            ("executable", dict(self.identity, executable_sha256="d" * 64),
             "executable identity"),
        ):
            with self.subTest(label):
                block = self.block(identity=identity)
                self.assertFalse(block["presented"])
                self.assertIn(reason, block["reason"])
        block = self.block(expected_extent=(self.width * 2, self.height * 2))
        self.assertFalse(block["presented"])
        self.assertIn("extent", block["reason"])

    def test_occurrence_two_is_resolved_from_its_own_descriptor(self) -> None:
        self.descriptor["occurrence"] = 2
        self.write_descriptor(2)
        self.assertTrue(live_gfx._presentation_block(self.run, 2)["presented"])
        self.assertFalse(live_gfx._presentation_block(self.run, 1)["presented"])

    def test_screenshot_drawable_correspondence(self) -> None:
        try:
            from PIL import Image
        except Exception:  # noqa: BLE001
            self.skipTest("PIL is not installed")
        window = self.run / "window.png"
        for color, similar in (((255, 0, 0), True), ((0, 255, 0), False)):
            Image.new("RGB", (self.width * 2, self.height * 2), color).save(window)
            result = live_gfx.similarity_to_drawable(
                window, self.run / "drawable.bgra", self.width, self.height)
            self.assertEqual(result["status"], "compared")
            self.assertEqual(result["mean_abs_error"] < 2.0, similar)
        window.unlink()
        self.assertEqual(live_gfx.similarity_to_drawable(
            window, self.run / "drawable.bgra", self.width, self.height
        )["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
