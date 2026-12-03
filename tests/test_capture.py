"""Native capture controls: Darwin interposition, one-shot selection,
exactly-once forwarding, retained effective state, GL-state preservation and
raw-acquisition verification.

The injected fixture is mandatory in x86-64 because the pinned original runs in
that architecture under Rosetta. The existing direct native host supplies the
execution path; no second rendering host exists.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import unittest

from tests import support
from tools import capture
from tools.evidence import sha256_bytes, sha256_file

FIXTURE = support.FIXTURES / "tiny-gl"
GL_ONE = 1
GL_FUNC_ADD = 0x8006
GL_CLAMP_TO_EDGE = 0x812F
GL_REPEAT = 0x2901


class CaptureTests(unittest.TestCase):
    def prepare(self, architecture: str = "x86_64", **selectors) -> tuple[Path, dict]:
        binary = support.direct(self, architecture)
        library = support.capture_library(self, architecture)
        directory = support.scratch(self, prefix="capture-")
        request = capture.prepare(
            directory, executable=binary, library=library,
            **(selectors or {"mode": 4, "first": 0, "count": 3,
                             "expected_width": 4, "expected_height": 4}))
        return directory, request

    def render(self, architecture: str = "x86_64", *, depth: bool = False,
               rgb_texture: bool = False,
               environment: dict | None = None) -> Path:
        binary = support.direct(self, architecture)
        output = support.scratch(self, prefix="capture-render-")
        command = [str(binary), "--capture", "--input", str(FIXTURE),
                   "--out", str(output)]
        if depth:
            command.append("--depth")
        if rgb_texture:
            command.append("--rgb-texture")
        completed = subprocess.run(
            command, env=dict(os.environ, **(environment or {})),
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return output

    def capture_only(self) -> tuple[Path, Path]:
        directory, _request = self.prepare()
        injected = self.render(environment=capture.runtime_environment(directory))
        return directory, injected

    def valid_capture(self) -> tuple[Path, Path, Path]:
        directory, injected = self.capture_only()
        plain = self.render()
        return directory, plain, injected

    def report(self, directory: Path) -> dict:
        return json.loads((directory / "observation.json").read_text())

    def test_native_acquisition_controls(self):
        directory, plain, injected = self.valid_capture()
        self._assert_positive(directory, plain, injected)
        self._assert_caller(directory, plain)
        self._assert_mutations(directory)
        self._assert_current_verification(directory)

    def _assert_positive(self, directory: Path, plain: Path, injected: Path):
        report = self.report(directory)
        self.assertEqual(report["status"], "complete", report)
        self.assertEqual(report["submission_count"], 1, report)
        self.assertEqual(report["process"]["architecture"], "x86_64")
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["evidence_tier"], "synthetic")

        before = report["before"]
        state = before["state"]
        self.assertEqual(state["blend"], True)
        self.assertEqual(state["blend_src_rgb"], GL_ONE)
        self.assertEqual(state["blend_dst_rgb"], GL_ONE)
        self.assertEqual(state["blend_eq_rgb"], GL_FUNC_ADD)
        self.assertEqual(state["blend_src_alpha"], GL_ONE)
        self.assertEqual(state["blend_dst_alpha"], GL_ONE)
        self.assertEqual(state["blend_eq_alpha"], GL_FUNC_ADD)
        self.assertEqual(before["target"]["color_bits"], [8, 8, 8, 8])
        self.assertEqual(before["draw"]["count"], 3)

        # One buffer shared by both attributes; one texture shared by two units.
        self.assertEqual(len(before["resources"]), 5)
        buffers = {record["buffer"] for record in before["attributes"].values()}
        self.assertEqual(buffers, {"buffer-0"})
        self.assertEqual(set(before["textures"]), {"texture-0"})
        self.assertEqual(set(before["texture_bindings"]), {"0", "1"})
        self.assertEqual(before["samplers"],
                         {"MapSampler": 0, "OtherSampler": 1})

        self.assertEqual((directory / "blobs/buffer-0.bin").read_bytes(),
                         (FIXTURE / "blobs/vertex.bin").read_bytes())
        self.assertEqual((directory / "blobs/texture-0.bin").read_bytes(),
                         (FIXTURE / "blobs/capture-texture.rgba").read_bytes())
        self.assertEqual((directory / "blobs/uniform-0.bin").read_bytes(),
                         struct.pack("<f", 0.1))
        for stage, blob in (("vertex", "capture.vert"), ("fragment", "capture.frag")):
            self.assertEqual((directory / f"blobs/shader-{stage}.bin").read_bytes(),
                             (FIXTURE / f"blobs/{blob}").read_bytes())

        unselected = (plain / "unselected.bgra").read_bytes()
        selected = (plain / "selected.bgra").read_bytes()
        final = (plain / "final.bgra").read_bytes()
        self.assertEqual((directory / "observed-0-restore.bgra").read_bytes(),
                         unselected)
        self.assertEqual((directory / "observed-0-post.bgra").read_bytes(), selected)
        self.assertEqual((injected / "final.bgra").read_bytes(), final)
        self.assertNotEqual(unselected, selected)
        self.assertNotEqual(selected, final)
        disabled = self.render(environment={
            "DYLD_INSERT_LIBRARIES": str(support.capture_library(self, "x86_64"))})
        self.assertEqual((disabled / "final.bgra").read_bytes(), final)

    def _assert_caller(self, directory: Path, plain: Path):
        caller = int(self.report(directory)["process"]["caller_rva"], 16)
        second, _request = self.prepare(mode=4, first=0, caller_rva=caller,
                                        expected_width=4, expected_height=4)
        injected = self.render(environment=capture.runtime_environment(second))
        report = self.report(second)
        self.assertEqual(report["status"], "complete", report)
        self.assertTrue(capture.verify(second)["ok"], report)
        self.assertEqual((second / "observed-0-restore.bgra").read_bytes(),
                         (plain / "unselected.bgra").read_bytes())
        self.assertEqual((second / "observed-0-post.bgra").read_bytes(),
                         (plain / "selected.bgra").read_bytes())
        self.assertEqual((injected / "final.bgra").read_bytes(),
                         (plain / "final.bgra").read_bytes())

    def test_observation_failure_table_still_forwards(self):
        cases = {
            "depth attachment": ({"depth": True}, "depth_attachment_present"),
            "unsupported sampled texture": ({"rgb_texture": True},
                                            "unsupported_texture_format"),
        }
        for name, (options, fragment) in cases.items():
            with self.subTest(case=name):
                directory, _request = self.prepare()
                plain = self.render(**options)
                injected = self.render(environment=capture.runtime_environment(
                    directory), **options)
                report = self.report(directory)
                self.assertEqual(report["status"], "unsupported", report)
                self.assertIn(fragment, report["reason"])
                self.assertEqual(report["submission_count"], 1, report)
                self.assertFalse(capture.verify(directory)["ok"])
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (plain / "final.bgra").read_bytes())
        baseline = self.render()
        for name in ("occupied artifact", "substituted payload directory"):
            with self.subTest(case=name):
                directory, _request = self.prepare()
                target = None
                if name == "occupied artifact":
                    (directory / "observed-0-restore.bgra").write_bytes(b"retained\n")
                else:
                    target = support.scratch(self, prefix="capture-symlink-")
                    (target / "sentinel.txt").write_text("keep\n")
                    shutil.rmtree(directory / "blobs")
                    (directory / "blobs").symlink_to(target)
                injected = self.render(
                    environment=capture.runtime_environment(directory))
                report = self.report(directory)
                self.assertEqual(report["status"], "failed", report)
                self.assertIn("payload_write_failed", report["reason"])
                if target is None:
                    self.assertEqual(
                        (directory / "observed-0-restore.bgra").read_bytes(),
                        b"retained\n")
                else:
                    self.assertEqual(sorted(item.name for item in target.iterdir()),
                                     ["sentinel.txt"])
                    self.assertEqual((target / "sentinel.txt").read_text(), "keep\n")
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (baseline / "final.bgra").read_bytes())

    def _assert_mutations(self, directory: Path):
        self.assertTrue(capture.verify(directory)["ok"])

        def copied() -> Path:
            target = support.scratch(self, prefix="capture-mutation-") / "capture"
            shutil.copytree(directory, target)
            self.assertTrue(capture.verify(target)["ok"])
            return target

        def replace(root: Path, report: dict, relative: str, data: bytes,
                    resource: str | None = None) -> None:
            (root / relative).write_bytes(data)
            record = report["before"]["resources"][resource] if resource else \
                next(item for item in report["artifacts"]
                     if item["path"] == relative)
            record["bytes"] = len(data)
            record["sha256"] = sha256_bytes(data)

        def drop_resource(report: dict, root: Path) -> None:
            report["before"]["uniforms"].pop("u_Scale")
            report["before"]["resources"].pop("uniform-0")
            (root / "blobs/uniform-0.bin").unlink()

        def alter_digest(report: dict, root: Path) -> None:
            body = bytearray((root / "blobs/buffer-0.bin").read_bytes())
            body[0] ^= 0xFF
            (root / "blobs/buffer-0.bin").write_bytes(bytes(body))

        def truncate_image(report: dict, root: Path) -> None:
            replace(root, report, "observed-0-restore.bgra", b"x" * 8)

        def truncate_uniform(report: dict, root: Path) -> None:
            replace(root, report, "blobs/uniform-0.bin", b"\x00\x01",
                    "uniform-0")

        def rebind_request(report: dict, root: Path) -> None:
            path = root / "request.json"
            request = json.loads(path.read_text())
            request["selection"]["count"] = 4
            path.write_text(json.dumps(request))

        def relabel(report: dict, root: Path) -> None:
            report["process"]["sha256"] = capture.target()["sha256"]

        def break_attachment(report: dict, root: Path) -> None:
            report["after"]["attachment_name"] = 0

        def missing_shader(report: dict, root: Path) -> None:
            report["before"]["resources"].pop("shader-vertex")
            (root / "blobs/shader-vertex.bin").unlink()

        def unsupported_draw_without_selectors(report: dict, root: Path) -> None:
            path = root / "request.json"
            request = json.loads(path.read_text())
            request["selection"] = {"expected_width": 4, "expected_height": 4}
            path.write_text(json.dumps(request))
            report["request_sha256"] = sha256_bytes(path.read_bytes())
            report["before"]["draw"]["count"] = 2**31

        def malformed_continuity(report: dict, root: Path) -> None:
            report["continuity"] = ["malformed"]

        def boolean_sample_count(report: dict, root: Path) -> None:
            report["before"]["continuity"]["samples"] = True
            report["after"]["samples"] = True

        mutations = {
            "resource omitted with counts unchanged": (
                drop_resource, "uniform observation count"),
            "missing shader resource": (missing_shader, "no retained resource"),
            "missing attribute field": (
                lambda report, root: report["before"]["attributes"][
                    "in_POSITION"].pop("enabled"),
                "no valid enabled"),
            "missing texture layout": (
                lambda report, root: report["before"]["textures"][
                    "texture-0"].pop("layout"),
                "no valid layout"),
            "invalid non-indexed draw": (
                lambda report, root: report["before"]["draw"].__setitem__(
                    "indexed", True),
                "not a supported non-indexed draw"),
            "unsupported draw without selectors": (
                unsupported_draw_without_selectors,
                "outside the supported domain"),
            "digest changed without size change": (
                alter_digest, "does not match its declared identity"),
            "image truncated consistently": (truncate_image, "semantic extent"),
            "uniform truncated consistently": (
                truncate_uniform, "wrong payload extent"),
            "request rebound": (
                rebind_request, "not bound to the retained request"),
            "synthetic relabelled original": (
                relabel, "not the requested executable"),
            "attachment identity changed": (
                break_attachment, "continuity failed on attachment_name"),
            "missing sampler field": (
                lambda report, root: report["before"]["texture_bindings"]["0"][
                    "sampler"].pop("wrap_r"),
                "no valid wrap_r"),
            "nonfinite sampler state": (
                lambda report, root: report["before"]["texture_bindings"]["0"][
                    "sampler"].__setitem__("lod_bias", float("inf")),
                "no valid lod_bias"),
            "truthy continuity verdict": (
                lambda report, root: report["continuity"].__setitem__(
                    "established", 1),
                "did not establish continuity"),
            "malformed continuity object": (
                malformed_continuity, "continuity is missing or malformed"),
            "unreferenced texture binding": (
                lambda report, root: report["before"]["texture_bindings"].__setitem__(
                    "2", dict(report["before"]["texture_bindings"]["0"])),
                "texture bindings and sampler units disagree"),
            "boolean sample count": (
                boolean_sample_count, "sample count is invalid"),
        }
        for name, (mutate, fragment) in mutations.items():
            with self.subTest(case=name):
                root = copied()
                report = json.loads((root / "observation.json").read_text())
                mutate(report, root)
                (root / "observation.json").write_text(json.dumps(report))
                summary = capture.verify(root)
                self.assertFalse(summary["ok"], summary)
                self.assertIn(fragment, " ".join(summary["problems"]))
        self.assertTrue(capture.verify(directory)["ok"])

    def _assert_current_verification(self, directory: Path):
        executable = Path(capture.load_request(directory)["executable"]["path"])
        copy = support.scratch(self, prefix="capture-current-") / "executable"
        shutil.copyfile(executable, copy)
        retained = support.scratch(self, prefix="capture-current-") / "capture"
        shutil.copytree(directory, retained)
        request_path = retained / "request.json"
        request = json.loads(request_path.read_text())
        request["executable"] = {"path": str(copy),
                                 "sha256": sha256_file(copy)}
        request_path.write_text(json.dumps(request))
        report_path = retained / "observation.json"
        report = json.loads(report_path.read_text())
        report["request_sha256"] = sha256_bytes(request_path.read_bytes())
        report_path.write_text(json.dumps(report))
        self.assertTrue(capture.verify(retained)["ok"])
        self.assertTrue(capture.verify(retained, current=True)["ok"])
        copy.write_bytes(b"changed")
        self.assertTrue(capture.verify(retained)["ok"])
        summary = capture.verify(retained, current=True)
        self.assertFalse(summary["ok"])
        self.assertTrue(any("installed executable" in item
                            for item in summary["problems"]))

    def test_malformed_native_request_disables_capture(self):
        baseline = self.render()
        for name, mutate in (
                ("fractional", lambda r: r["selection"].__setitem__("count", 3.9)),
                ("boolean", lambda r: r["selection"].__setitem__("first", False)),
                ("overflow", lambda r: r["selection"].__setitem__("count", 2**32 + 3)),
                ("unknown", lambda r: r["selection"].__setitem__("extra", 1))):
            with self.subTest(case=name):
                directory, _request = self.prepare()
                path = directory / "request.json"
                request = json.loads(path.read_text())
                mutate(request)
                path.write_text(json.dumps(request))
                injected = self.render(
                    environment=capture.runtime_environment(directory))
                self.assertFalse((directory / "observation.json").exists())
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (baseline / "final.bgra").read_bytes())

    def test_preparation_controls_without_native_builds(self):
        scratch = support.scratch(self, prefix="capture-prepare-")
        executable = scratch / "executable"
        executable.write_bytes(b"executable")
        library = scratch / "library"
        library.write_bytes(b"library")
        directory = support.scratch(self, prefix="capture-request-")
        request = capture.prepare(directory, executable=executable,
                                  library=library, mode=4)
        self.assertEqual(request["selection"], {"mode": 4})
        self.assertEqual(request["executable"]["sha256"],
                         sha256_file(executable))
        self.assertEqual(request["library"]["sha256"], sha256_file(library))
        environment = capture.runtime_environment(directory)
        self.assertEqual(environment["EU4_GL_CAPTURE_REQUEST"],
                         str((directory / "request.json").resolve()))
        self.assertEqual(environment["DYLD_INSERT_LIBRARIES"],
                         str(library.resolve()))
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=executable,
                            library=library, expected_width=0)
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=executable,
                            library=library, require_target=True)


if __name__ == "__main__":
    unittest.main()
