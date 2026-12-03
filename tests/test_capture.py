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
from tools.evidence import EvidenceError, sha256_bytes, workload_record
from tools.replay import replay

FIXTURE = support.FIXTURES / "tiny-gl"


class CaptureTests(unittest.TestCase):
    def prepare(self, **selectors) -> Path:
        directory = support.scratch(self, prefix="capture-")
        capture.prepare(directory, executable=support.direct(self, "x86_64"),
                        library=support.capture_library(self),
                        **(selectors or {"mode": 4, "first": 0, "count": 3,
                                         "expected_width": 4, "expected_height": 4}))
        return directory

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
        directory = self.prepare()
        injected = self.render(environment=capture.runtime_environment(directory))
        plain = self.render()
        self._assert_positive(directory, plain, injected)
        self._assert_caller(directory, plain)
        self._assert_mutations(directory)
        self._assert_current_verification(directory)

    def _assert_positive(self, directory: Path, plain: Path, injected: Path):
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["evidence_tier"], "synthetic")
        self.assertEqual(self.report(directory)["process"]["architecture"], "x86_64")

        workload = json.loads((directory / "workload.json").read_text())
        self.assertEqual(workload["state"]["blend"], {
            "enabled": True, "src_rgb": 1, "dst_rgb": 1, "src_alpha": 1, "dst_alpha": 1,
            "eq_rgb": 0x8006, "eq_alpha": 0x8006})
        self.assertEqual({a["buffer"] for a in workload["attributes"]}, {"buffer-0"})
        texture, = workload["textures"]
        # The native texture carries an unused allocated level; acquisition
        # retains the level-zero content only.
        self.assertEqual([level["level"] for level in texture["levels"]], [0])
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
        second = self.prepare(mode=4, first=0, caller_rva=caller,
                                        expected_width=4, expected_height=4)
        injected = self.render(environment=capture.runtime_environment(second))
        summary = capture.verify(second)
        self.assertTrue(summary["ok"], summary)
        for directory, observed, reference in [
            (second, "observed-0-restore.bgra", "unselected.bgra"),
            (second, "observed-0-post.bgra", "selected.bgra"),
            (injected, "final.bgra", "final.bgra"),
        ]:
            self.assertEqual((directory / observed).read_bytes(), (plain / reference).read_bytes())

    def test_observation_failure_table_still_forwards(self):
        cases = {
            "depth attachment": ({"depth": True}, "depth_attachment_present"),
            "unsupported sampled texture": ({"rgb_texture": True},
                                            "unsupported_texture_format"),
        }
        for name, (options, fragment) in cases.items():
            with self.subTest(case=name):
                directory = self.prepare()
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
        for symlink in (False, True):
            with self.subTest(symlink=symlink):
                directory = self.prepare()
                sentinel = directory / "observed-0-restore.bgra"
                if symlink:
                    target = support.scratch(self, prefix="capture-symlink-")
                    sentinel = target / "sentinel.txt"
                    (directory / "blobs").rmdir()
                    (directory / "blobs").symlink_to(target)
                sentinel.write_bytes(b"retained")
                injected = self.render(environment=capture.runtime_environment(directory))
                report = self.report(directory)
                self.assertEqual(report["status"], "failed", report)
                self.assertIn("payload_write_failed", report["reason"])
                self.assertEqual(sentinel.read_bytes(), b"retained")
                if symlink:
                    self.assertEqual(list(target.iterdir()), [sentinel])
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (baseline / "final.bgra").read_bytes())

    def _assert_mutations(self, directory: Path):
        def retain(path, data, record):
            path.write_bytes(data)
            record.update(bytes=len(data), sha256=sha256_bytes(data))

        def artifact(report, root, name, data):
            retain(root / name, data, next(a for a in report["artifacts"] if a["path"] == name))

        def manifest(mutate):
            def apply(report, root):
                workload = json.loads((root / "workload.json").read_text())
                mutate(workload, root)
                artifact(report, root, "workload.json", json.dumps(workload).encode())
            return apply

        def resize(workload, root, identity, extent):
            record = workload_record(workload, identity)
            path = root / record["blob"]
            retain(path, path.read_bytes()[:extent].ljust(extent, b"\0"), record)

        def drop_uniform(workload, root):
            record = workload_record(workload, workload["uniforms"].pop()["buffer"])
            workload["resources"].remove(record)
            (root / record["blob"]).unlink()

        for mutate, fragment in [
            (manifest(lambda w, d: resize(w, d, "buffer-0", 20)), "runs past"),
            (manifest(drop_uniform), "active_uniforms disagrees"),
            (manifest(lambda w, _: w["target"]["color_bits"].__setitem__(3, 4)), "unsupported_captured_color_precision"),
            (manifest(lambda w, _: w["uniforms"][0].update(type="int")), "unsupported_captured_uniform"),
            (manifest(lambda w, d: w["state"].pop("gl_state")), "incomplete_captured_gl_state"),
            (manifest(lambda w, d: w["texture_bindings"][0]["sampler"].pop("gl_sampler")),
             "incomplete_captured_sampler_state"),
            (manifest(lambda w, d: resize(w, d, w["textures"][0]["levels"][0]["data"], 17)),
             "captured_texture_payload_extent"),
            (manifest(lambda w, d: w["resources"].append(dict(w["resources"][0], id="extra"))),
             "declarations differ from consumed resources"),
            (manifest(lambda w, d: w["texture_bindings"].append(dict(w["texture_bindings"][0], unit=2))),
             "bindings and sampler units disagree"),
            (lambda r, d: r["context"].update(vendor=""), "invalid legacy GL context"),
            (lambda r, d: artifact(r, d, "observed-0-post.bgra", b"short"), "wrong semantic extent"),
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
        self.assertIn("installed executable", " ".join(summary["problems"]))

    def _tree(self, directory: Path) -> dict:
        return {str(path.relative_to(directory)): sha256_bytes(path.read_bytes())
                for path in sorted(directory.rglob("*")) if path.is_file()}

    def _authentic_copy(self, directory: Path) -> Path:
        """Relabel a synthetic record as the pinned original for predicate tests.

        This is a controlled test of admission-from-record, not evidence of
        original execution: only the two process digests are rewritten.
        """
        root = support.scratch(self) / "capture"
        shutil.copytree(directory, root)
        pinned = capture.target()["sha256"]
        request = capture.load_request(root)
        request["executable"]["sha256"] = pinned
        (root / "request.json").write_text(json.dumps(request))
        report = self.report(root)
        report["request_sha256"] = sha256_bytes((root / "request.json").read_bytes())
        report["process"]["sha256"] = pinned
        (root / "observation.json").write_text(json.dumps(report))
        return root

    def _rebind_workload(self, directory: Path):
        report = self.report(directory)
        data = (directory / "workload.json").read_bytes()
        next(record for record in report["artifacts"]
             if record["path"] == "workload.json").update(
            bytes=len(data), sha256=sha256_bytes(data))
        (directory / "observation.json").write_text(json.dumps(report))

    def test_authentic_record_admission_predicates(self):
        directory = self.prepare()
        self.render(environment=capture.runtime_environment(directory))
        authentic = self._authentic_copy(directory)
        summary = capture.verify(authentic)
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["evidence_tier"], "original-eu4")
        for mutate, fragment in [
            (lambda report: report["process"].update(main_image_matched=False),
             "does not identify its main executable image"),
            (lambda report: report["process"].update(image_base="0x0"),
             "records no image base"),
            (lambda report: report["process"].pop("caller_rva"),
             "records no selected caller identity"),
            (lambda report: report["process"].update(caller_rva="unknown"),
             "records no selected caller identity"),
        ]:
            with self.subTest(fragment=fragment):
                root = support.scratch(self) / "capture"
                shutil.copytree(authentic, root)
                report = self.report(root)
                mutate(report)
                (root / "observation.json").write_text(json.dumps(report))
                refused = capture.verify(root)
                self.assertFalse(refused["ok"], refused)
                self.assertIn(fragment, " ".join(refused["problems"]))
        with self.assertRaisesRegex(capture.CaptureError,
                                    "only an original-EU4"):
            capture.stage_evidence(directory, support.scratch(self) / "staging",
                                   name="offscreen-native-capture",
                                   acquisition_revision="a" * 40)

    def test_staging_preserves_input_and_isolates_reference(self):
        directory = self.prepare()
        self.render(environment=capture.runtime_environment(directory))
        before = self._tree(directory)
        workload = json.loads((directory / "workload.json").read_text())
        observation = (directory / "observation.json").read_bytes()
        out = support.scratch(self) / "staging"
        capture._stage(directory, out, name="offscreen-native-capture",
                       acquisition_revision="b" * 40, observation=observation)
        staged = out / "workloads/offscreen-native-capture"
        self.assertEqual((staged / "input/workload.json").read_bytes(),
                         (directory / "workload.json").read_bytes())
        for record in workload["resources"]:
            self.assertEqual((staged / "input" / record["blob"]).read_bytes(),
                             (directory / record["blob"]).read_bytes())
        self.assertEqual((staged / "reference/post.bgra").read_bytes(),
                         (directory / "observed-0-post.bgra").read_bytes())
        for control in ("observation.json", "request.json", "observed-0-post.bgra"):
            self.assertFalse((staged / "input" / control).exists(), control)
        self.assertEqual(self._tree(directory), before)
        record = json.loads((out / "import/offscreen-native-capture.json").read_text())
        self.assertFalse(record["verified"])
        self.assertEqual(record["source_revision"], "b" * 40)
        self.assertEqual(record["source_manifest_sha256"],
                         sha256_bytes((directory / "workload.json").read_bytes()))
        self.assertEqual({item["sha256"] for item in record["source_members"]},
                         {item["sha256"] for item in workload["resources"]})
        self.assertEqual(record["reference_members"][0]["sha256"],
                         sha256_bytes((directory / "observed-0-post.bgra").read_bytes()))
        with self.assertRaises((capture.CaptureError, EvidenceError)):
            capture._stage(directory, out, name="offscreen-native-capture",
                           acquisition_revision="b" * 40, observation=observation)
        with self.assertRaisesRegex(capture.CaptureError, "overlaps"):
            capture._stage(directory, directory / "nested",
                           name="offscreen-native-capture",
                           acquisition_revision="b" * 40, observation=observation)
        conflicting = support.scratch(self) / "conflicting"
        shutil.copytree(directory, conflicting)
        document = json.loads((conflicting / "workload.json").read_text())
        document["resources"].append(dict(document["resources"][0], id="duplicate"))
        support.write_workload(conflicting, document)
        self._rebind_workload(conflicting)
        with self.assertRaisesRegex(capture.CaptureError, "same destination"):
            capture._stage(conflicting, support.scratch(self) / "conflicting-out",
                           name="offscreen-native-capture",
                           acquisition_revision="b" * 40,
                           observation=(conflicting / "observation.json").read_bytes())
        leaked = support.scratch(self) / "leaked"
        shutil.copytree(directory, leaked)
        document = json.loads((leaked / "workload.json").read_text())
        document["resources"][0]["blob"] = "observed-0-post.bgra"
        support.write_workload(leaked, document)
        self._rebind_workload(leaked)
        with self.assertRaisesRegex(capture.CaptureError,
                                    "not an admissible input path"):
            capture._stage(leaked, support.scratch(self) / "leaked-out",
                           name="offscreen-native-capture",
                           acquisition_revision="b" * 40,
                           observation=(leaked / "observation.json").read_bytes())

    def test_malformed_native_request_disables_capture(self):
        baseline = self.render()
        for field, value in (("count", 3.9), ("first", False), ("count", 2**32 + 3), ("extra", 1)):
            with self.subTest(field=field, value=value):
                directory = self.prepare()
                path = directory / "request.json"
                request = capture.load_request(directory)
                request["selection"][field] = value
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
