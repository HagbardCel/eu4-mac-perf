"""Native capture controls: Darwin interposition, one-shot selection,
exactly-once forwarding, retained effective state, GL-state preservation and
raw-acquisition verification.

The injected fixture is mandatory in x86-64 because the pinned original
executable runs in that architecture under Rosetta. The existing direct native
host supplies the execution path; no second rendering host exists.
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
from tools.evidence import EvidenceError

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
        request = capture.prepare(directory, executable=binary, library=library,
                                  **(selectors or {"mode": 4, "first": 0,
                                                   "count": 3,
                                                   "expected_width": 4,
                                                   "expected_height": 4}))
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
        # The native control also asserts that observation restored every state
        # value it temporarily modifies.
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return output

    def report(self, directory: Path) -> dict:
        return json.loads((directory / "observation.json").read_text())

    def images(self, directory: Path) -> tuple[bytes, bytes, bytes]:
        return ((directory / "unselected.bgra").read_bytes(),
                (directory / "selected.bgra").read_bytes(),
                (directory / "final.bgra").read_bytes())

    def test_selected_draw_is_observed_forwarded_and_retained(self):
        directory, _request = self.prepare()
        plain = self.render()
        injected = self.render(environment=capture.runtime_environment(directory))
        report = self.report(directory)
        self.assertEqual(report["status"], "complete", report)
        self.assertEqual(report["submission_count"], 1, report)
        self.assertEqual(report["draw"], {"mode": 4, "first": 0, "count": 3})
        self.assertTrue(report["continuity"]["established"], report)
        self.assertEqual(report["process"]["architecture"], "x86_64")
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["evidence_tier"], "synthetic")

        before = report["before"]
        self.assertEqual(before["state"]["blend"], True)
        self.assertEqual(before["state"]["blend_src_rgb"], GL_ONE)
        self.assertEqual(before["state"]["blend_dst_rgb"], GL_ONE)
        self.assertEqual(before["state"]["blend_eq_rgb"], GL_FUNC_ADD)
        self.assertEqual(before["state"]["blend_src_alpha"], GL_ONE)
        self.assertEqual(before["state"]["blend_dst_alpha"], GL_ONE)
        self.assertEqual(before["state"]["blend_eq_alpha"], GL_FUNC_ADD)
        self.assertEqual(before["target"]["color_bits"], [8, 8, 8, 8])
        self.assertEqual(before["textures"][0]["sampler"]["wrap_r"], GL_REPEAT)
        self.assertEqual(before["textures"][0]["sampler"]["wrap_s"],
                         GL_CLAMP_TO_EDGE)
        self.assertEqual(before["draw_full"]["indexed"], False)

        # Both active attributes name the same retained buffer resource.
        buffers = {record["buffer"] for record in before["attributes"].values()}
        self.assertEqual(len(buffers), 1)
        declared = {item["path"] for item in report["artifacts"]}
        self.assertEqual(
            {path for path in declared if path.startswith("blobs/buffer-")},
            {f"blobs/buffer-{buffers.pop() - 1}.bin"})
        self.assertEqual((directory / "blobs/buffer-0.bin").read_bytes(),
                         (FIXTURE / "blobs/vertex.bin").read_bytes())
        self.assertEqual((directory / "blobs/uniform-u_Scale.bin").read_bytes(),
                         struct.pack("<f", 0.1))
        self.assertEqual((directory / "blobs/texture-0.bin").read_bytes(),
                         b"\xff\xff\xff\xff")
        shaders = before["shader_sha256"]
        from tools.evidence import sha256_file
        self.assertEqual(sha256_file(directory / "blobs/shader-vertex.bin"),
                         shaders["vertex"])
        self.assertEqual(sha256_file(directory / "blobs/shader-fragment.bin"),
                         shaders["pixel"])

        unselected, selected, final = self.images(plain)
        self.assertEqual((directory / "observed-0-restore.bgra").read_bytes(),
                         unselected)
        self.assertEqual((directory / "observed-0-post.bgra").read_bytes(), selected)
        self.assertEqual((injected / "final.bgra").read_bytes(), final)
        self.assertNotEqual(unselected, selected)
        self.assertNotEqual(selected, final)
        # Loading the library with capture disabled leaves rendering unchanged.
        disabled = self.render(environment={
            "DYLD_INSERT_LIBRARIES": str(support.capture_library(self, "x86_64"))})
        self.assertEqual((disabled / "final.bgra").read_bytes(), final)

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
                self.assertEqual(report["artifacts"], [])
                self.assertFalse(capture.verify(directory)["ok"])
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (plain / "final.bgra").read_bytes())
        with self.subTest(case="occupied artifact"):
            directory, _request = self.prepare()
            retained = directory / "observed-0-restore.bgra"
            retained.write_bytes(b"retained\n")
            plain = self.render()
            injected = self.render(environment=capture.runtime_environment(directory))
            report = self.report(directory)
            self.assertEqual(report["status"], "failed", report)
            self.assertIn("payload_write_failed", report["reason"])
            self.assertEqual(retained.read_bytes(), b"retained\n")
            self.assertFalse(capture.verify(directory)["ok"])
            self.assertEqual((injected / "final.bgra").read_bytes(),
                             (plain / "final.bgra").read_bytes())

    def test_acquisition_verification_mutations(self):
        directory, _request = self.prepare()
        injected = self.render(environment=capture.runtime_environment(directory))
        self.assertTrue(capture.verify(directory)["ok"])

        def copy() -> Path:
            target = support.scratch(self, prefix="capture-mutation-") / "capture"
            shutil.copytree(directory, target)
            return target

        def drop_artifact(root: Path, name: str) -> None:
            (root / name).unlink()
            report = json.loads((root / "observation.json").read_text())
            report["artifacts"] = [item for item in report["artifacts"]
                                   if item["path"] != name]
            (root / "observation.json").write_text(json.dumps(report))

        mutations = {
            "shader payload omitted": (
                lambda root: drop_artifact(root, "blobs/shader-vertex.bin"),
                "required artifacts are missing"),
            "vertex payload omitted": (
                lambda root: drop_artifact(root, "blobs/buffer-0.bin"),
                "required artifacts are missing"),
            "payload altered": (
                lambda root: (root / "blobs/buffer-0.bin").write_bytes(b"altered"),
                "does not match its digest"),
            "image truncated": (
                lambda root: (root / "observed-0-restore.bgra").write_bytes(b"x"),
                "unexpected size"),
            "request rebound": (
                lambda root: self._rewrite_request(root, {"count": 4}),
                "not bound to the retained request"),
            "synthetic relabelled original": (
                lambda root: self._relabel_original(root),
                "not the requested executable"),
        }
        for name, (mutate, fragment) in mutations.items():
            with self.subTest(case=name):
                root = copy()
                mutate(root)
                summary = capture.verify(root)
                self.assertFalse(summary["ok"], summary)
                self.assertIn(fragment, " ".join(summary["problems"]))
        self.assertTrue(capture.verify(directory)["ok"])
        self.assertEqual((injected / "final.bgra").read_bytes(),
                         (self.render() / "final.bgra").read_bytes())

    @staticmethod
    def _rewrite_request(root: Path, selection: dict) -> None:
        path = root / "request.json"
        request = json.loads(path.read_text())
        request["selection"].update(selection)
        path.write_text(json.dumps(request, indent=2, sort_keys=True) + "\n")

    @staticmethod
    def _relabel_original(root: Path) -> None:
        path = root / "observation.json"
        report = json.loads(path.read_text())
        report["process"]["sha256"] = capture.target()["sha256"]
        path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")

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
                         capture.sha256_file(executable))
        self.assertEqual(request["library"]["sha256"],
                         capture.sha256_file(library))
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
        with self.assertRaises(EvidenceError):
            occupancy = support.scratch(self, prefix="capture-occupied-")
            (occupancy / "sentinel.txt").write_text("keep\n")
            capture.prepare(occupancy, executable=executable, library=library)


if __name__ == "__main__":
    unittest.main()
