"""Native capture controls: Darwin interposition, one-shot selection,
exactly-once forwarding, retained effective state, GL-state preservation and
raw-acquisition verification.

The injected fixture is mandatory in x86-64 because the pinned original runs in
that architecture under Rosetta. The existing direct native host supplies the
execution path; no second rendering host exists.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import unittest

from tests import support
from tools import capture
from tools.evidence import sha256_file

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

    def test_selected_draw_is_observed_forwarded_and_retained(self):
        directory, plain, injected = self.valid_capture()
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
        self.assertEqual(set(before["samplers"]), {"MapSampler", "OtherSampler"})

        declared = {item["path"] for item in report["artifacts"]}
        self.assertEqual(declared, {"observed-0-restore.bgra",
                                    "observed-0-post.bgra",
                                    "observed-context.txt"})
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

    def test_caller_rva_selection(self):
        directory, plain, _injected = self.valid_capture()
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

    def test_acquisition_verification_mutations(self):
        directory, _injected = self.capture_only()
        self.assertTrue(capture.verify(directory)["ok"])

        def copied() -> Path:
            target = support.scratch(self, prefix="capture-mutation-") / "capture"
            shutil.copytree(directory, target)
            self.assertTrue(capture.verify(target)["ok"])
            return target

        def load(root: Path) -> dict:
            return json.loads((root / "observation.json").read_text())

        def save(root: Path, report: dict) -> None:
            (root / "observation.json").write_text(json.dumps(report))

        def rehash_image(root: Path, report: dict, relative: str,
                         data: bytes) -> None:
            (root / relative).write_bytes(data)
            for artifact in report["artifacts"]:
                if artifact["path"] == relative:
                    artifact["bytes"] = len(data)
                    artifact["sha256"] = hashlib.sha256(data).hexdigest()

        def rehash_resource(root: Path, report: dict, identity: str,
                            data: bytes) -> None:
            (root / f"blobs/{identity}.bin").write_bytes(data)
            report["before"]["resources"][identity] = {
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }

        def drop_resource(root: Path) -> None:
            report = load(root)
            report["before"]["uniforms"].pop("u_Scale")
            report["before"]["resources"].pop("uniform-0")
            (root / "blobs/uniform-0.bin").unlink()
            save(root, report)

        def alter_digest(root: Path) -> None:
            body = bytearray((root / "blobs/buffer-0.bin").read_bytes())
            body[0] ^= 0xFF
            (root / "blobs/buffer-0.bin").write_bytes(bytes(body))

        def truncate_image(root: Path) -> None:
            report = load(root)
            rehash_image(root, report, "observed-0-restore.bgra", b"x" * 8)
            save(root, report)

        def truncate_uniform(root: Path) -> None:
            report = load(root)
            rehash_resource(root, report, "uniform-0", b"\x00\x01")
            save(root, report)

        def rebind_request(root: Path) -> None:
            path = root / "request.json"
            request = json.loads(path.read_text())
            request["selection"]["count"] = 4
            path.write_text(json.dumps(request))

        def relabel(root: Path) -> None:
            report = load(root)
            report["process"]["sha256"] = capture.target()["sha256"]
            save(root, report)

        def break_attachment(root: Path) -> None:
            report = load(root)
            report["after"]["attachment_name"] = 0
            save(root, report)

        def remove_digest(root: Path) -> None:
            report = load(root)
            report["before"]["resources"]["shader-vertex"].pop("sha256")
            save(root, report)

        def missing_sampler_field(root: Path) -> None:
            report = load(root)
            report["before"]["texture_bindings"]["0"]["sampler"].pop("wrap_r")
            save(root, report)

        def malformed(root: Path) -> None:
            report = load(root)
            report["before"]["resources"] = []
            save(root, report)

        mutations = {
            "resource omitted with counts unchanged": (drop_resource,
                                                       "active count" if False else "uniform observation count"),
            "digest changed without size change": (alter_digest,
                                                   "does not match its declared identity"),
            "image truncated consistently": (truncate_image, "semantic extent"),
            "uniform truncated consistently": (truncate_uniform,
                                               "wrong payload extent"),
            "request rebound": (rebind_request,
                                "not bound to the retained request"),
            "synthetic relabelled original": (relabel,
                                              "not the requested executable"),
            "attachment identity changed": (break_attachment,
                                            "continuity failed on attachment_name"),
            "required digest removed": (remove_digest, "valid identity"),
            "missing sampler field": (missing_sampler_field,
                                      "no effective wrap_r"),
            "malformed typed field": (malformed, "resources is missing or malformed"),
        }
        for name, (mutate, fragment) in mutations.items():
            with self.subTest(case=name):
                root = copied()
                mutate(root)
                summary = capture.verify(root)
                self.assertFalse(summary["ok"], summary)
                self.assertIn(fragment, " ".join(summary["problems"]))
        self.assertTrue(capture.verify(directory)["ok"])

    def test_malformed_native_request_disables_capture(self):
        baseline = self.render()
        for name, mutate in (
                ("fractional", lambda r: r["selection"].__setitem__("count", 3.9)),
                ("boolean", lambda r: r["selection"].__setitem__("count", True)),
                ("overflow", lambda r: r["selection"].__setitem__("first", 2**63)),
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
