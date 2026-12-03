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
from tools.evidence import sha256_bytes, workload_record
from tools.replay import replay

FIXTURE = support.FIXTURES / "tiny-gl"


class CaptureTests(unittest.TestCase):
    def prepare(self, **selectors) -> tuple[Path, dict]:
        binary = support.direct(self, "x86_64")
        library = support.capture_library(self)
        directory = support.scratch(self, prefix="capture-")
        request = capture.prepare(
            directory, executable=binary, library=library,
            **(selectors or {"mode": 4, "first": 0, "count": 3,
                             "expected_width": 4, "expected_height": 4}))
        return directory, request

    def render(self, *, depth: bool = False, rgb_texture: bool = False,
               environment: dict | None = None) -> Path:
        binary = support.direct(self, "x86_64")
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

    def report(self, directory: Path) -> dict:
        return json.loads((directory / "observation.json").read_text())

    def test_native_acquisition_controls(self):
        directory, _ = self.prepare()
        injected = self.render(environment=capture.runtime_environment(directory))
        plain = self.render()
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

        workload = json.loads((directory / "workload.json").read_text())
        self.assertEqual(workload["state"]["blend"], {
            "enabled": True, "src_rgb": 1, "dst_rgb": 1, "src_alpha": 1, "dst_alpha": 1,
            "eq_rgb": 0x8006, "eq_alpha": 0x8006})
        self.assertEqual(workload["target"]["color_bits"], [8, 8, 8, 8])
        self.assertEqual(workload["draw"]["count"], 3)
        self.assertEqual({a["buffer"] for a in workload["attributes"]}, {"buffer-0"})
        texture, = workload["textures"]
        self.assertEqual({b["unit"]: b["texture"] for b in workload["texture_bindings"]},
                         {0: texture["id"], 1: texture["id"]})
        self.assertEqual({s["name"]: s["unit"] for s in workload["samplers"]},
                         {"MapSampler": 0, "OtherSampler": 1})
        payload = workload_record(workload, texture["levels"][0]["data"])["blob"]
        self.assertEqual((directory / payload).read_bytes(),
                         (FIXTURE / "blobs/capture-texture.rgba").read_bytes())
        self.assertEqual((directory / "blobs/buffer-0.bin").read_bytes(),
                         (FIXTURE / "blobs/vertex.bin").read_bytes())
        self.assertEqual((directory / "blobs/uniform-0.bin").read_bytes(),
                         struct.pack("<f", 0.1))
        variant = support.scratch(self) / "distinct"
        shutil.copytree(directory, variant)
        workload["textures"].append(dict(texture, id="distinct-image"))
        next(b for b in workload["texture_bindings"] if b["unit"] == 1)["texture"] = "distinct-image"
        support.write_workload(variant, workload)
        for source, resource_count in [(directory, 1), (variant, 2)]:
            output = support.scratch(self)
            result = replay("gl", source, output)
            self.assertTrue(result["ok"], result)
            post = json.loads(result["stdout"].splitlines()[-1])["rendering"]
            self.assertEqual(len(post["textures"]), resource_count)
            self.assertEqual(len({b["texture"] for b in post["texture_bindings"]}), resource_count)
            self.assertEqual((output / "result.bgra").read_bytes(),
                             (plain / "selected.bgra").read_bytes())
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
        def rehash(record, body):
            record.update(bytes=len(body), sha256=sha256_bytes(body))

        def truncate_vertex(report, root):
            path = root / "workload.json"
            workload = json.loads(path.read_text())
            record = workload_record(workload, "buffer-0")
            payload = root / record["blob"]
            body = payload.read_bytes()[:20]
            payload.write_bytes(body)
            rehash(record, body)
            path.write_text(json.dumps(workload))
            rehash(next(a for a in report["artifacts"] if a["path"] == path.name),
                   path.read_bytes())

        def truncate_post(report, root):
            path = root / "observed-0-post.bgra"
            path.write_bytes(b"short")
            rehash(next(a for a in report["artifacts"] if a["path"] == path.name), b"short")

        for mutate, fragment in [
            (truncate_vertex, "runs past"),
            (truncate_post, "wrong semantic extent"),
            (lambda r, d: (d / "request.json").write_text((d / "request.json").read_text() + "\n"),
             "not bound to the retained request"),
            (lambda r, d: r["process"].update(sha256=capture.target()["sha256"]),
             "not the requested executable"),
            (lambda r, d: r["after"].update(attachment_name=0), "continuity failed"),
            (lambda r, d: r["continuity"].update(established=1), "did not establish continuity"),
            (lambda r, d: r.update(continuity=[]), "continuity is missing or malformed"),
            (lambda r, d: (r["before"].update(samples=True), r["after"].update(samples=True)),
             "sample count is invalid"),
        ]:
            with self.subTest(problem=fragment):
                root = support.scratch(self) / "capture"
                shutil.copytree(directory, root)
                report = self.report(root)
                mutate(report, root)
                (root / "observation.json").write_text(json.dumps(report))
                summary = capture.verify(root)
                self.assertFalse(summary["ok"], summary)
                self.assertIn(fragment, " ".join(summary["problems"]))

    def _assert_current_verification(self, directory: Path):
        scratch = support.scratch(self)
        retained = scratch / "capture"
        shutil.copytree(directory, retained)
        request_path = retained / "request.json"
        request = capture.load_request(retained)
        copy = scratch / "executable"
        shutil.copyfile(request["executable"]["path"], copy)
        request["executable"]["path"] = str(copy)
        request_path.write_text(json.dumps(request))
        report_path = retained / "observation.json"
        report = self.report(retained)
        report["request_sha256"] = sha256_bytes(request_path.read_bytes())
        report_path.write_text(json.dumps(report))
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
