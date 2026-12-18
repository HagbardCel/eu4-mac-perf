"""Native capture controls: Darwin interposition, bounded selection,
exactly-once forwarding, retained effective state, GL-state preservation and
raw-acquisition verification.

The injected fixture is mandatory in x86-64 because the pinned original runs in
that architecture under Rosetta. The existing direct native host supplies the
execution path; no second rendering host exists.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import support
from tools import candidate as artifacts, capture, live_session, original_process
from tools.compare import compare_observations
from tools.evidence import EvidenceError, sha256_bytes, sha256_file, workload_record
from tools.replay import replay

FIXTURE = support.FIXTURES / "tiny-gl"


def all_problems(summary: dict) -> list[str]:
    return (summary.get("operational", {}).get("problems", []) +
            summary.get("scientific", {}).get("problems", []) +
            summary.get("current", {}).get("problems", []))


class CaptureTests(unittest.TestCase):
    def prepare(self, **selectors) -> Path:
        directory = support.scratch(self, prefix="capture-")
        capture.prepare(directory, executable=support.direct(self, "x86_64"),
                        library=support.capture_library(self),
                        **(selectors or {"mode": 4, "first": 0, "count": 3,
                                         "expected_width": 4, "expected_height": 4}))
        return directory

    def render(self, *, depth: bool = False, rgb_texture: bool = False,
               continuous=False, control=None, environment: dict | None = None) -> Path:
        binary = support.direct(self, "x86_64")
        output = support.scratch(self, prefix="capture-render-")
        command = [str(binary), "--capture", "--input", str(FIXTURE),
                   "--out", str(output)]
        if continuous:
            command.append("--continuous")
        if control:
            command.append(f"--{control}")
        if depth:
            command.append("--depth")
        if rgb_texture:
            command.append("--rgb-texture")
        completed = subprocess.run(
            command, env=dict(os.environ, **(environment or {})),
            capture_output=True, text=True, timeout=40)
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
        self._assert_staging(directory)
        broken = support.scratch(self) / "broken-receipt"
        shutil.copytree(directory, broken)
        report = self.report(broken)
        report["submissions"] = "malformed"
        report["process"]["sha256"] = capture.target()["sha256"]
        (broken / "observation.json").write_text(json.dumps(report))
        request = json.loads((broken / "request.json").read_text())
        request["executable"]["sha256"] = capture.target()["sha256"]
        (broken / "request.json").write_text(json.dumps(request))
        (broken / "launch-receipt.json").unlink(missing_ok=True)
        verdict = capture.verify(broken)
        self.assertFalse(verdict["operational"]["ok"], verdict)
        self.assertIn("launch receipt is missing", " ".join(verdict["operational"]["problems"]))
        absent = support.scratch(self) / "absent-records"
        shutil.copytree(directory, absent)
        request = json.loads((absent / "request.json").read_text())
        request["executable"]["sha256"] = capture.target()["sha256"]
        (absent / "request.json").write_text(json.dumps(request))
        for name in ("observation.json", "launch-receipt.json", "display-restoration.json"):
            (absent / name).unlink(missing_ok=True)
        verdict = capture.verify(absent)
        self.assertFalse(verdict["operational"]["ok"], verdict)
        self.assertIn("launch receipt is missing", " ".join(verdict["operational"]["problems"]))
        self.assertTrue(any("observation is missing" in problem
                            for problem in verdict["scientific"]["problems"]), verdict)
        for field, value in (("count", 3.9), ("first", False), ("count", 2**32 + 3),
                             ("extra", 1)):
            with self.subTest(field=field, value=value):
                staged = self.prepare()
                path = staged / "request.json"
                request = json.loads(path.read_text())
                request["selection"][field] = value
                path.write_text(json.dumps(request))
                injected = self.render(
                    environment=capture.runtime_environment(staged))
                self.assertFalse((staged / "observation.json").exists())
                self.assertEqual((injected / "final.bgra").read_bytes(),
                                 (plain / "final.bgra").read_bytes())

    def test_continuous_indexed_mutation_and_clear(self):
        directory = self.prepare(mode=4, count=3, submissions=3, max_operations=5)
        plain = self.render(continuous=True)
        injected = self.render(continuous=True, environment=capture.runtime_environment(directory))
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        workload = json.loads((directory / "workload.json").read_text())
        first, update, indexed, clear = workload["operations"]
        self.assertTrue(any(event["action"] == "content" and event["resolved"]
                            for event in self.report(directory)["lifecycle"]))
        self.assertEqual([row["kind"] for row in workload["operations"]],
                         ["draw", "buffer_update", "draw", "clear"])
        vertex = next(a["buffer"] for a in first["attributes"] if a["enabled"])
        self.assertEqual(vertex, update["buffer"])
        self.assertEqual({vertex}, {a["buffer"] for a in indexed["attributes"] if a["enabled"]})
        index = workload_record(workload, indexed["draw"]["index_buffer"])
        self.assertEqual((directory / index["blob"]).read_bytes(), struct.pack("<3H", 0, 1, 2))
        self.assertEqual(clear["state"]["color_mask"], [True, False, False, False])
        self.assertEqual(clear["state"]["scissor"]["box"], [0, 0, 1, 1])
        selected = (plain / "selected.bgra").read_bytes()
        after_indices = (plain / "indexed.bgra").read_bytes()
        self.assertEqual(after_indices[0::4], selected[0::4])
        self.assertEqual(after_indices[1::4], selected[1::4])
        self.assertEqual(after_indices[2::4], selected[2::4])
        self.assertNotEqual(after_indices[3::4], selected[3::4])
        expected = after_indices[:2] + bytes([255]) + after_indices[3:]
        self.assertEqual((injected / "final.bgra").read_bytes(), expected)
        self.assertEqual((directory / "observed-3-post.bgra").read_bytes(), expected)
        native = support.scratch(self)
        result = replay("gl", directory, native, observations=[(3, 0)])
        self.assertTrue(result["ok"], result)
        self.assertEqual((native / "result.bgra").read_bytes(), expected)
        variant = support.scratch(self) / "missing-update"
        shutil.copytree(directory, variant)
        del workload["operations"][1]
        support.write_workload(variant, workload)
        output = support.scratch(self)
        result = replay("gl", variant, output)
        self.assertTrue(result["ok"], result)
        self.assertNotEqual((output / "result.bgra").read_bytes(), expected)

        prefix = self.prepare(mode=4, count=3, submissions=4, max_operations=5)
        self.render(continuous=True, environment=capture.runtime_environment(prefix))
        verdict = capture.verify(prefix)
        self.assertTrue(verdict["prefix_admitted"], verdict)
        self.assertFalse(verdict["ok"])

        for bounds, reason in (({"max_operations": 2}, "operation_limit"),
                               ({"max_bytes": 100}, "byte_limit")):
            with self.subTest(reason=reason):
                limited = self.prepare(mode=4, count=3, submissions=3, **bounds)
                rendered = self.render(continuous=True, environment=capture.runtime_environment(limited))
                report = self.report(limited)
                self.assertEqual((report["status"], report["reason"]), ("incomplete", reason))
                self.assertEqual((rendered / "final.bgra").read_bytes(), expected)
                self.assertFalse(capture.verify(limited)["ok"])

    def test_native_texture_upload_and_metadata_refusals(self):
        for control, status, reason in (
                ("unpack", "unsupported", "target_texture_mutation_unrepresented"),
                ("metadata", "incomplete", "metadata_limit")):
            with self.subTest(control=control):
                directory = self.prepare(mode=4, count=3, submissions=4, max_operations=5)
                host = self.render(control=control, environment=capture.runtime_environment(directory))
                report = self.report(directory)
                self.assertEqual((report["status"], report["reason"]), (status, reason))
                self.assertEqual((host / "after-boundary.bgra").read_bytes()[:4], bytes((255, 0, 0, 255)))
                verdict = capture.verify(directory)
                self.assertFalse(verdict["ok"], verdict)
                self.assertEqual(verdict["prefix_admitted"], control == "unpack")
                if control == "unpack":
                    for field in ("sequence", "first_operation", "operation_end", "thread"):
                        boundary = report["submissions"][-1]
                        boundary[field] += 1
                        (directory / "observation.json").write_text(json.dumps(report))
                        self.assertFalse(capture.verify(directory)["prefix_admitted"], field)
                        boundary[field] -= 1
                    mutation = report["lifecycle"][-1]
                    self.assertEqual(mutation["action"], "opaque")
                    mutation["before_submission"] -= 1
                    (directory / "observation.json").write_text(json.dumps(report))
                    self.assertIn("mutation of an established target", " ".join(all_problems(capture.verify(directory))))
                else:
                    report["lifecycle"][0]["extra"] = "x" * (16 * 2**20)
                    (directory / "observation.json").write_text(json.dumps(report))
                    self.assertIn("metadata exceeds its limit", " ".join(all_problems(capture.verify(directory))))

    def test_native_consecutive_presentations(self):
        directory = self.prepare(frames=2, skip_presentations=1, max_operations=8)
        self.render(control="drawable", environment=capture.runtime_environment(directory))
        verdict = capture.verify(directory)
        self.assertTrue(verdict["ok"], verdict)
        self.assertEqual(self.report(directory)["start_presentation"], 2)
        manifest = json.loads((directory / "observations.json").read_bytes())
        workload = json.loads((directory / "workload.json").read_bytes())
        ops = workload["operations"]
        self.assertEqual([op["kind"] for op in ops], ["clear", "clear", "frame", "clear", "draw", "frame"])
        offscreen = next(t for t in workload["targets"] if t["id"] == ops[1]["target"])
        self.assertEqual(ops[4]["texture_bindings"][0]["texture"], offscreen["color_texture"])
        schedule = [(i["operation"], i["target"]) for i in manifest["observations"]]
        self.assertEqual(schedule, [(1, 0), (4, 0)])
        for image, pixel in zip(manifest["observations"], (b"\x00\x00\xff\xff", b"\xff\x00\x00\xff"), strict=True):
            self.assertEqual((directory / image["file"]).read_bytes(), pixel * 16)
        output = support.scratch(self)
        result = replay("gl", directory, output, observations=schedule)
        self.assertTrue(result["ok"], result)
        actual = json.loads((output / "observations.json").read_bytes())
        comparison = compare_observations(manifest, actual, reference_dir=directory, candidate_dir=output)
        self.assertTrue(comparison["exact"], comparison)

        diagnostic = ("missing_image", "context", "missing_witness", "count",
                      "missing_context", "submission_thread", "submission_context",
                      "unexplained_absence", "readback_failure")
        for variant, reason in (
                ("draw", "post-swap drawable"), ("scissor", "post-swap drawable"),
                ("mask", "post-swap drawable"), ("association", "wrong operation or target"),
                ("offscreen", "presentation witness"), ("ordinal", "starting presentation"),
                ("drawable_target", "canonical drawable target changed"),
                ("missing_image", "image attribution"), ("context", "boundary or context"),
                ("missing_witness", "image attribution"), ("count", "boundary or context"),
                ("swapped", "image identity"), ("missing_context", "boundary or context"),
                ("submission_thread", "boundary or context"), ("submission_context", "boundary or context"),
                ("unexplained_absence", "observation failure"), ("readback_failure", None)):
            with self.subTest(variant=variant):
                scratch = support.scratch(self) / "capture"
                shutil.copytree(directory, scratch)
                report = self.report(scratch)
                malformed = json.loads((scratch / "workload.json").read_bytes())
                second = malformed["operations"][3]
                if variant == "draw":
                    malformed["operations"][3] = malformed["operations"][4]
                    event = report["submissions"][3]
                    report["submissions"][3] = dict(report["submissions"][4],
                        **{k: event[k] for k in ("sequence", "first_operation", "operation_end")})
                elif variant == "scissor":
                    second["state"]["scissor"].update(enabled=True, box=[0, 0, 1, 1])
                elif variant == "mask":
                    second["state"]["color_mask"][3] = 0
                elif variant == "offscreen":
                    for i in (3, 4):
                        malformed["operations"][i] = malformed["operations"][1]
                        event = report["submissions"][i]
                        report["submissions"][i] = dict(report["submissions"][1],
                            **{k: event[k] for k in ("sequence", "first_operation", "operation_end")})
                elif variant == "drawable_target":
                    malformed["targets"].append(dict(malformed["targets"][0], id="other-drawable"))
                    for i in (3, 4):
                        malformed["operations"][i]["target"] = "other-drawable"
                        report["submissions"][i]["target"] = "other-drawable"
                elif variant == "ordinal":
                    report["start_presentation"] = 1
                elif variant in ("association", "swapped"):
                    images = scratch / "observations.json"
                    document = json.loads(images.read_bytes())
                    first, last = document["observations"]
                    if variant == "association":
                        first["operation"] = 0
                    else:
                        for field in ("file", "sha256"):
                            first[field], last[field] = last[field], first[field]
                    images.write_text(json.dumps(document))
                if variant in diagnostic:
                    report.update(status="unsupported", projection="unavailable")
                    report["artifacts"] = [r for r in report["artifacts"] if r["path"].startswith("frame-")]
                    last_event = report["submissions"][-1]
                    if variant == "context":
                        last_event["before"]["context"] = "0xabc"
                    elif variant == "submission_context":
                        report["submissions"][0]["before"]["context"] = "0xabc"
                    elif variant == "submission_thread":
                        report["submissions"][0]["thread"] += 1
                    elif variant == "count":
                        report["frame_count"] = 1
                    else:
                        report["artifacts"].pop()
                        if variant != "missing_image":
                            last_event.pop("image")
                        if variant in ("missing_context", "unexplained_absence", "readback_failure"):
                            last_event.pop("before")
                        if variant == "missing_context":
                            last_event.pop("context")
                        if variant in ("missing_context", "readback_failure"):
                            last_event["image_failure"] = "readback_failed"
                else:
                    support.write_workload(scratch, malformed)
                    self._rebind_workload(scratch, report)
                (scratch / "observation.json").write_text(json.dumps(report))
                problems = all_problems(capture.verify(scratch))
                if reason:
                    self.assertIn(reason, " ".join(problems))
                else:
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn("status is 'unsupported'", problems[0])

    def _assert_positive(self, directory: Path, plain: Path, injected: Path):
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        self.assertEqual(summary["evidence_tier"], "synthetic")
        self.assertEqual(self.report(directory)["process"]["architecture"], "x86_64")

        workload = json.loads((directory / "workload.json").read_text())
        operation, = workload["operations"]
        self.assertEqual(operation["state"]["blend"], {
            "enabled": True, "src_rgb": 1, "dst_rgb": 1, "src_alpha": 1, "dst_alpha": 1,
            "eq_rgb": 0x8006, "eq_alpha": 0x8006})
        self.assertEqual({a["buffer"] for a in operation["attributes"]
                          if a.get("enabled")}, {"buffer-0"})
        constant, = (a for a in operation["attributes"]
                     if not a.get("enabled"))
        self.assertEqual(constant["name"], "in_CONST")
        self.assertNotIn("buffer", constant)
        self.assertEqual(constant["constant_value"], [1.0, 1.0, 1.0, 1.0])
        texture, = (t for t in workload["textures"] if t["levels"])
        # The native texture carries an unused allocated level; acquisition
        # retains the level-zero content only.
        self.assertEqual([level["level"] for level in texture["levels"]], [0])
        self.assertEqual({b["unit"]: b["texture"] for b in operation["texture_bindings"]},
                         {0: texture["id"], 1: texture["id"]})
        self.assertEqual({s["name"]: s["unit"] for s in operation["samplers"]},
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
        next(b for b in operation["texture_bindings"] if b["unit"] == 1)["texture"] = "distinct-image"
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
                support.write_workload(root, workload)
                self._rebind_workload(root, report)
            return apply

        def resize(workload, root, identity, extent):
            record = workload_record(workload, identity)
            path = root / record["blob"]
            retain(path, path.read_bytes()[:extent].ljust(extent, b"\0"), record)

        def drop_uniform(workload, root):
            record = workload_record(workload, workload["operations"][0]["uniforms"].pop()["buffer"])
            workload["resources"].remove(record)
            (root / record["blob"]).unlink()

        def extra_resource(workload, root):
            support.add_resource(root, workload, "extra", b"unconsumed")

        for mutate, fragment in [
            (manifest(lambda w, d: resize(w, d, "buffer-0", 20)), "runs past"),
            (manifest(drop_uniform), "active_uniforms disagrees"),
            (manifest(lambda w, _: w["targets"][0]["color_bits"].__setitem__(3, 4)), "unsupported_captured_color_precision"),
            (manifest(lambda w, _: w["operations"][0]["uniforms"][0].update(type="int")), "unsupported_captured_uniform"),
            (manifest(lambda w, d: w["operations"][0]["state"].pop("gl_state")), "incomplete_captured_gl_state"),
            (manifest(lambda w, d: w["operations"][0]["texture_bindings"][0]["sampler"].pop("gl_sampler")),
             "incomplete_captured_sampler_state"),
            (manifest(lambda w, d: resize(w, d, w["textures"][0]["levels"][0]["data"], 17)),
             "captured_texture_payload_extent"),
            (manifest(extra_resource),
             "declarations differ from consumed resources"),
            (manifest(lambda w, d: w["operations"][0]["texture_bindings"].append(dict(w["operations"][0]["texture_bindings"][0], unit=2))),
             "bindings and sampler units disagree"),
            (lambda r, d: r["context"].update(vendor=""), "invalid legacy GL context"),
            (lambda r, d: artifact(r, d, "observed-0-post.bgra", b"short"), "wrong semantic extent"),
            (lambda r, d: (d / "request.json").write_text((d / "request.json").read_text() + "\n"),
             "not bound to the retained request"),
            (lambda r, d: r["process"].update(sha256=capture.target()["sha256"]),
             "not the requested executable"),
            (lambda r, d: r["submissions"][0]["after"].update(attachment_name=0), "continuity failed"),
            (lambda r, d: r["submissions"][0]["interface"].update(vertex_sha256="0" * 64),
             "shader identities disagree"),
            (lambda r, d: r["submissions"][0]["interface"].update(native_program=r["submissions"][0]["native_program"] + 1),
             "shader identities disagree"),
            (lambda r, d: r["submissions"][0]["interface"]["uniforms"][0].update(extent=22),
             "active uniform interface disagrees"),
            (lambda r, d: next(u for u in r["submissions"][0]["interface"]["uniforms"]
                               if u["name"] == "MapSampler").update(unit=1),
             "active uniform interface disagrees"),
            (lambda r, d: next(u for u in r["submissions"][0]["interface"]["uniforms"]
                               if u["name"] == "MapSampler").pop("unit"),
             "active uniform interface disagrees"),
            (lambda r, d: r.update(submissions=[]), "submission sequence"),
            (lambda r, d: r["submissions"][0]["native_buffers"].__setitem__(0, "buffer/1/9"),
             "conflicting native allocation"),
            (lambda r, d: (r["submissions"][0]["before"].update(samples=True), r["submissions"][0]["after"].update(samples=True)),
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
                self.assertIn(fragment, " ".join(all_problems(summary)))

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
        self.assertTrue(summary["operational"]["ok"])
        self.assertFalse(summary["current"]["ok"])
        self.assertIn("installed executable", " ".join(summary["current"]["problems"]))

    def _tree(self, directory: Path) -> dict:
        return {str(path.relative_to(directory)): sha256_bytes(path.read_bytes())
                for path in sorted(directory.rglob("*")) if path.is_file()}

    def _rebind_workload(self, directory: Path, report: dict | None = None):
        report = report or self.report(directory)
        data = (directory / "workload.json").read_bytes()
        next(item for item in report["artifacts"]
             if item["path"] == "workload.json").update(
            bytes=len(data), sha256=sha256_bytes(data))
        path = directory / "observations.json"
        observations = json.loads(path.read_text())
        observations["input_sha256"] = sha256_bytes(data)
        path.write_text(json.dumps(observations))
        body = path.read_bytes()
        next(item for item in report["artifacts"] if item["path"] == path.name).update(
            bytes=len(body), sha256=sha256_bytes(body))
        report["retained_bytes"] = sum(row["bytes"] for row in report["artifacts"]) + sum(
            row["bytes"] for row in json.loads(data)["resources"])
        return report

    def test_authentic_process_predicates(self):
        base = {"architecture": "x86_64", "main_image_matched": True,
                "image_base": "0x100000000", "caller_rva": "0xed7ba9"}
        no_caller = {key: value for key, value in base.items() if key != "caller_rva"}
        no_base = {key: value for key, value in base.items() if key != "image_base"}
        for process, fragment in [
            (base, None), (no_caller, None),
            (dict(base, main_image_matched=False), "does not identify"),
            (dict(base, image_base="0x0"), "records no image base"),
            (no_base, "records no image base"),
            (dict(base, image_base="0x10000000000000000"), "records no image base"),
            (dict(base, caller_rva="0xzz"), "malformed caller"),
            (dict(base, architecture="arm64"), "observed as x86_64"),
        ]:
            problems = []
            capture._verify_original_process(process, problems)
            self.assertEqual(problems == [], fragment is None, process)
            if fragment:
                self.assertIn(fragment, " ".join(problems))

    def _assert_staging(self, directory: Path):
        before = self._tree(directory)
        post = (directory / "observed-0-post.bgra").read_bytes()
        arguments = {"name": "offscreen-native-capture",
                     "acquisition_revision": "b" * 40}
        out = support.scratch(self) / "staging"
        capture._stage(directory, capture.admit_output(out), evidence_tier="synthetic",
                       observation=(directory / "observation.json").read_bytes(),
                       **arguments)
        staged = out / "workloads/offscreen-native-capture"
        manifest = (directory / "workload.json").read_bytes()
        workload = json.loads(manifest)
        expected = {"workload.json": sha256_bytes(manifest)} | {
            item["blob"]: item["sha256"] for item in workload["resources"]}
        record = json.loads((out / "import/offscreen-native-capture.json").read_text())
        self.assertEqual(self._tree(staged / "input"), expected)
        self.assertEqual(self._tree(staged / "reference"),
                         {"post.bgra": sha256_bytes(post)})
        self.assertEqual(self._tree(directory), before)
        self.assertEqual((record["verified"], record["evidence_tier"],
                          record["source_revision"]),
                         (False, "synthetic", "b" * 40))
        self.assertEqual(record["source_manifest_sha256"], sha256_bytes(manifest))
        self.assertEqual(record["source_members"],
                         [{"id": item["id"], "path": item["blob"],
                           "bytes": item["bytes"], "sha256": item["sha256"]}
                          for item in workload["resources"]])
        observation = (directory / "observation.json").read_bytes()
        retained = json.loads(observation)
        self.assertEqual((record["request_sha256"], record["observation_sha256"]),
                         (retained["request_sha256"], sha256_bytes(observation)))
        self.assertEqual((record["reference_members"][0]["sha256"],
                          record["reference_members"][0]["bytes"],
                          record["reference_members"][0]["layout"],
                          record["reference_members"][0]["origin"]),
                         (sha256_bytes(post), len(post), "BGRA8", "lower_left"))
        self.assertEqual((record["executable_sha256"], record["library_sha256"]),
                         (retained["process"]["sha256"],
                          retained["process"]["library_sha256"]))
        for target, error, fragment in [
            (out, EvidenceError, None),
            (directory / "nested", capture.CaptureError, "overlaps"),
            (support.scratch(self) / "refused", capture.CaptureError,
             "only an original-EU4"),
        ]:
            with self.assertRaisesRegex(error, fragment) if fragment else \
                    self.assertRaises(error):
                capture.stage_evidence(directory, target, **arguments)
        invalid = support.scratch(self) / "inadmissible"
        shutil.copytree(directory, invalid)
        (invalid / "observation.json").unlink()
        with self.assertRaisesRegex(capture.CaptureError, "not admissible"):
            capture.stage_evidence(invalid, support.scratch(self) / "refused-invalid",
                                   **arguments)
        empty_root = support.scratch(self)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(empty_root)}), \
                mock.patch.object(capture, "_verify",
                                  side_effect=AssertionError(
                                      "verification must follow admission")), \
                self.assertRaisesRegex(capture.CaptureError, "evidence root"):
            capture.stage_evidence(directory, empty_root, **arguments)
        self.assertEqual(list(empty_root.iterdir()), [])
        admitted = {"ok": True, "problems": [], "evidence_tier": "original-eu4"}
        with mock.patch.object(capture, "_verify",
                               return_value=(admitted, {"selection": {}}, b"")), \
                self.assertRaisesRegex(capture.CaptureError, "explicit caller"):
            capture.stage_evidence(directory, support.scratch(self) / "out",
                                   **arguments)

        def refusal(mutate, fragment):
            root = support.scratch(self) / "copy"
            shutil.copytree(directory, root)
            document = json.loads((root / "workload.json").read_text())
            mutate(document, root)
            support.write_workload(root, document)
            report = self._rebind_workload(root)
            (root / "observation.json").write_text(json.dumps(report))
            with self.assertRaisesRegex(capture.CaptureError, fragment):
                capture._stage(root, capture.admit_output(
                    support.scratch(self) / "out"), evidence_tier="synthetic",
                    observation=(root / "observation.json").read_bytes(),
                    **arguments)

        def renamed(document, root):
            item = document["resources"][1]
            (root / "blobs/renamed.bin").write_bytes(
                (root / item["blob"]).read_bytes())
            item["blob"] = "blobs/renamed.bin"

        refusal(renamed, "native acquisition path")

        def seed_alias(document, root):
            seed = next(item for item in document["resources"]
                        if item["id"] == document["targets"][0]["initial_color"]["blob"])
            (root / seed["blob"]).unlink()
            os.link(root / "observed-0-post.bgra", root / seed["blob"])
            self.assertTrue(os.path.samefile(root / seed["blob"],
                                             root / "observed-0-post.bgra"))
            seed.update(bytes=len(post), sha256=sha256_bytes(post))

        refusal(seed_alias, "aliases a control artifact")

    def test_preparation_controls_without_native_builds(self):
        scratch = support.scratch(self, prefix="capture-prepare-",
                                  base=support.REPO_ROOT / ".build")
        executable = scratch / "executable"
        executable.write_bytes(b"executable")
        library = scratch / "library"
        library.write_bytes(b"library")
        directory = support.scratch(self, prefix="capture-request-")
        request = capture.prepare(directory, executable=executable,
                                  library=library, mode=4)
        self.assertEqual(request["selection"], {"mode": 4})
        self._assert_worker_controls(scratch, directory, request)

        def attempt_launch():
            original_process.run_capture(
                {"display": {}}, directory, executable=executable, library=library,
                duration=20, lease_fds=())

        with self.assertRaisesRegex(original_process.LaunchError, "bounded background"):
            attempt_launch()
        (directory / "observation.json").write_text("{}")
        with self.assertRaisesRegex(original_process.LaunchError, "fresh prepared"):
            attempt_launch()
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=executable,
                            library=library, expected_width=0)
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=executable,
                            library=library, require_target=True)

    def _assert_worker_controls(self, scratch, directory, request):
        exe = [request["executable"]["path"], request["executable"]["sha256"]]
        operator, target, primary, display, lease, mocks = (
            support.operator_fixture(scratch, request["executable"], request["library"]))
        owner = original_process.run_capture

        def handoff(*args, **kwargs):
            os.kill(os.getpid(), signal.SIGTERM)
            return owner(*args, **kwargs)

        with (support.patch_live(mocks),
              mock.patch.object(capture, "replay_executable", return_value=Path(exe[0])),
              mock.patch.object(original_process, "TARGET", target),
              mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
              mock.patch.object(original_process, "_library_uuid", return_value="qualified"),
              mock.patch.object(original_process, "run_capture", side_effect=handoff),
              mock.patch.object(original_process.subprocess, "Popen") as spawn):
            for bad, refusal in ((dict(operator, deadline=0), "deadline"),
                                 (dict(operator, files=dict(operator["files"], library=exe)), "operator binding")):
                refused = capture._acquire(directory, bad)
                self.assertFalse(refused["ok"])
                self.assertTrue(refused["operational"]["settled"])
                self.assertIn(refusal, " ".join(all_problems(refused)))
            mocks.lease.acquire.assert_not_called()
            for phase in ("preparation", "handoff", "restore_failure"):
                with self.subTest(phase=phase):
                    owned = scratch / phase
                    (owned / "research").mkdir(parents=True)
                    primary.write_bytes(support.SETTINGS_ORIGINAL)
                    mocks.check_manual_game.side_effect = (
                        lambda *_args: os.kill(os.getpid(), signal.SIGTERM)) if phase == "preparation" else None
                    with mock.patch.object(artifacts, "evidence_root", return_value=owned):
                        if phase == "preparation":
                            result = capture._acquire(directory, operator)
                            self.assertFalse(result["ok"])
                            self.assertTrue(result["operational"]["settled"])
                            self.assertIn("closed before settings",
                                          " ".join(all_problems(result)))
                            self.assertEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)
                            continue
                        if phase == "restore_failure":
                            with mock.patch.object(capture.live_session, "restore_settings",
                                                   side_effect=OSError("restore failed")):
                                result = capture._acquire(directory, operator)
                        else:
                            result = capture._acquire(directory, operator)
                    self.assertIn("capture cancelled", " ".join(all_problems(result)))
                    self.assertEqual(result["operational"]["settled"],
                                     phase == "handoff")
                    raw = Path(result["acquisition"])
                    launch = json.loads((raw / "launch-receipt.json").read_bytes())
                    restored = json.loads((raw / "display-restoration.json").read_bytes())
                    self.assertEqual(launch["cleanup"], dict(started=False, identity_mismatch=False,
                                                             terminated=True, reaped=False))
                    self.assertEqual(restored["primary"]["restored"], phase == "handoff")
                    if phase == "handoff":
                        self.assertEqual(primary.read_bytes(), support.SETTINGS_ORIGINAL)
            self.assertEqual(lease.__exit__.call_count, 3)
            spawn.assert_not_called()

    def test_gl_process_owner_lifecycle_controls(self):
        """E3-11: run_capture preserves strict placement + loaded-library gates."""
        for scenario in ("before_placement", "missing_lsof", "early_exit",
                         "cancelled", "clean_success", "report_not_object",
                         "process_not_object", "substituted",
                         "crash_after_observation", "exit5_after_observation"):
            with self.subTest(scenario=scenario):
                scratch = support.scratch(self, prefix=f"gl-owner-{scenario}-").resolve()
                exe, lib, place, iso, target, out, _settings, prepared, request = (
                    support.mock_process_fixture(scratch, library_name="libcapture.dylib", blobs=True))
                lib_sha = prepared["library"]["sha256"]

                def make_game(*_a, **_kw):
                    def on_poll(game):
                        if scenario == "early_exit":
                            return 0
                        if scenario in ("before_placement", "missing_lsof") and game.polls >= 3:
                            return 0
                        if scenario in ("crash_after_observation",
                                        "exit5_after_observation"):
                            return None if game.polls < 2 else (
                                -signal.SIGSEGV if scenario.startswith("crash") else 5)
                        return game.code
                    def on_init():
                        body = {"pid": 42424, "process": {"library_sha256": lib_sha}}
                        if scenario == "substituted":
                            body["status"] = "unsupported"
                        if scenario == "report_not_object":
                            body = []
                        elif scenario == "process_not_object":
                            body = {"pid": 42424, "process": "malformed"}
                        (out / "observation.json").write_text(json.dumps(body))
                    return support.FakeGame(42424, on_poll=on_poll, on_init=on_init)

                fake_run = support.fake_process_run(
                    lib, place, iso, placed=(scenario != "before_placement"),
                    loaded=(scenario != "missing_lsof"))

                with (mock.patch.object(original_process, "TARGET", target),
                      mock.patch.object(original_process.subprocess, "Popen", side_effect=make_game),
                      mock.patch.object(original_process.process, "run", side_effect=fake_run),
                      mock.patch.object(original_process.time, "sleep")):
                    receipt = original_process.run_capture(
                        request, out, executable=exe, library=lib, duration=30,
                        lease_fds=(1,),
                        cancelled=(lambda: True) if scenario == "cancelled" else None)

                if scenario == "substituted":
                    self.assertEqual(receipt["observation_sha256"],
                                     sha256_file(out / "observation.json"))
                    (out / "observation.json").write_text(json.dumps(
                        {"pid": 42424, "process": {"library_sha256": lib_sha},
                         "status": "complete"}))
                    verdict = capture.verify(out)
                    self.assertFalse(verdict["ok"])
                    self.assertTrue(any("does not match its launch receipt" in problem
                        for problem in verdict["operational"]["problems"]), verdict)
                if scenario in ("clean_success", "substituted"):
                    self.assertNotIn("settings", receipt)
                    self.assertEqual(original_process.direct_launch_state(receipt),
                                     "terminated")
                    self.assertTrue(receipt["ok"])
                    self.assertTrue(receipt["isolated"])
                    self.assertTrue(receipt["loaded"])
                    self.assertTrue(receipt["observed"])
                elif scenario in ("crash_after_observation", "exit5_after_observation"):
                    self.assertTrue(receipt["observed"])
                    self.assertFalse(receipt["ok"])
                    verdict = capture.verify(out)
                    self.assertFalse(verdict["ok"])
                    self.assertFalse(verdict["operational"]["ok"])
                    expected = "signal 11" if scenario.startswith("crash") else "exit 5"
                    self.assertIn(expected, " ".join(verdict["operational"]["problems"]))
                else:
                    self.assertFalse(receipt["ok"])
                    self.assertFalse(receipt["observed"])
                    if scenario == "before_placement":
                        self.assertFalse(receipt["isolated"])
                    elif scenario == "missing_lsof":
                        self.assertFalse(receipt["loaded"])
                    elif scenario == "cancelled":
                        self.assertEqual(receipt["failure"], "capture cancelled")


class CaptureRoleRoutingTests(unittest.TestCase):
    """O/G/M capture routing, activation, snapshots and operator identities."""

    def fixture(self, *, gl_live: bool):
        scratch = support.scratch(self, prefix="capture-route-",
                                  base=support.REPO_ROOT / ".build").resolve()
        evidence = scratch / "evidence"
        (evidence / "research").mkdir(parents=True)
        workspace = scratch / "candidate"
        build = workspace / ".build"
        build.mkdir(parents=True)
        exe, observer = scratch / "eu4", scratch / "libeu4-gl-capture.dylib"
        exe.write_bytes(b"pinned")
        observer.write_bytes(b"observer")
        candidate = build / "x86_64/libeu4-gl-live.dylib"
        candidate.parent.mkdir()
        candidate.write_bytes(b"candidate-a")
        operator, target, primary, _display, _lease, mocks = support.operator_fixture(
            scratch, {"path": str(exe), "sha256": sha256_file(exe)},
            {"path": str(observer), "sha256": sha256_file(observer)})
        operator.update(workspace=str(workspace), modes=["gl", "gl-live", "metal-live"],
                        candidateGl={"path": str(candidate.resolve()),
                                     "root": str(build.resolve()),
                                     "workspace": str(workspace.resolve())})
        request_dir = scratch / ("gl-live" if gl_live else "original")
        request = capture.prepare(
            request_dir, executable=exe, library=candidate if gl_live else observer,
            gl_live=gl_live, mode=4,
            **({"site": "vertex_buffers"} if gl_live else {}))
        host = scratch / "eu4-gl-host"
        host.write_bytes(b"host")
        return SimpleNamespace(
            scratch=scratch, evidence=evidence, workspace=workspace, build=build,
            exe=exe, observer=observer, candidate=candidate, operator=operator,
            target=target, request_dir=request_dir, request=request,
            primary=primary, mocks=mocks, host=host)

    @contextlib.contextmanager
    def patched(self, fixture, *, popen=None, runner=None):
        patches = [
            support.patch_live(fixture.mocks),
            mock.patch.object(capture, "TARGET_PATH", fixture.target),
            mock.patch.object(original_process, "TARGET", fixture.target),
            mock.patch.object(artifacts, "evidence_root", return_value=fixture.evidence),
            mock.patch.object(artifacts, "verify_dependencies"),
            mock.patch.object(original_process, "DEFAULT_SETTINGS", fixture.primary),
            mock.patch.object(original_process, "_library_uuid", return_value="uuid"),
            mock.patch.object(capture, "replay_executable", return_value=fixture.host),
        ]
        if popen is not None:
            patches.append(mock.patch.object(original_process.subprocess, "Popen",
                                             side_effect=popen))
        if runner is not None:
            patches.append(mock.patch.object(original_process, "run_capture",
                                             side_effect=runner))
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            yield

    def run_acquire(self, fixture, *, mutate_operator=None, mutate_request=None):
        if mutate_operator:
            mutate_operator(fixture.operator)
        if mutate_request:
            mutate_request(fixture.request_dir)
        seen = {}

        def runner(_launch, raw, *, executable, library, candidate=None, **_kwargs):
            raw = Path(raw)
            effective = json.loads((raw / "request.json").read_text())
            seen.update(raw=raw, executable=Path(executable), library=Path(library),
                        candidate=Path(candidate) if candidate else None,
                        effective=effective)
            digest = sha256_file(raw / "request.json")
            observation = {
                "request_sha256": digest, "status": "incomplete", "pid": 51515,
                "artifacts": [], "process": {
                    "architecture": "x86_64", "macos_build": "test",
                    "main_image_matched": True, "image_base": "0x100000000",
                    "sha256": sha256_file(fixture.exe),
                    "library_sha256": sha256_file(fixture.observer),
                    "candidate_library_sha256": effective["library"]["sha256"],
                    "candidate_loaded": True}}
            (raw / "observation.json").write_text(json.dumps(observation) + "\n")
            receipt = {
                **effective, "display": _launch["display"], "pid": 51515,
                "request_sha256": digest,
                "observation_sha256": sha256_file(raw / "observation.json"),
                "loaded": True,
                "loaded_paths": [effective["library"]["path"],
                                 effective["observer"]["path"]],
                "isolated": True, "observed": True, "failure": None,
                "cleanup": {"started": True, "terminated": True, "reaped": True,
                            "terminated_by_owner": False, "exit_code": 0,
                            "signal": None},
                "window_probes": [{"pid": 51515, "window_count": 1, "ok": True,
                    "display": support.display_observation(_launch["display"]),
                    "checks": {"foreground": True, "display": True,
                               "containment": True, "one_window": True}}]}
            (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
            return receipt

        with self.patched(fixture, runner=runner):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        return result, seen

    def test_gl_live_capture_binds_observer_and_candidate_separately(self):
        fixture = self.fixture(gl_live=True)
        result, seen = self.run_acquire(fixture)
        raw, effective = seen["raw"], seen["effective"]
        snapshot = raw.parent / "artifacts/libeu4-gl-live.dylib"
        self.assertEqual((seen["library"], seen["candidate"]),
                         (fixture.observer.resolve(), snapshot))
        self.assertEqual(effective["mode"], "gl-live")
        self.assertEqual(effective["site"], "vertex_buffers")
        self.assertEqual(effective["library"],
                         {"path": str(snapshot), "sha256": sha256_file(snapshot)})
        self.assertEqual(effective["observer"],
                         {"path": str(fixture.observer.resolve()),
                          "sha256": sha256_file(fixture.observer)})
        admission = json.loads((raw.parent / "artifact-admission.json").read_text())
        self.assertEqual((admission["mode"], admission["observer"]),
                         ("gl-live", effective["observer"]))
        self.assertEqual((raw.parent / "submitted-request.json").read_bytes(),
                         (fixture.request_dir / "request.json").read_bytes())
        self.assertEqual(result["submitted_request"],
                         str(raw.parent / "submitted-request.json"))
        self.assertTrue((raw / "display-restoration.json").is_file())
        fixture.candidate.write_bytes(b"candidate-b")
        self.assertEqual(snapshot.read_bytes(), b"candidate-a")
        problems: list[str] = []
        capture._verify_admission(raw, effective,
                                  sha256_bytes((raw / "request.json").read_bytes()),
                                  problems)
        self.assertFalse(problems)

    def test_gl_live_capture_refuses_absent_or_conflicting_bindings(self):
        for mutate, message in (
                (lambda op, f: op.pop("candidateGl"), "reconstructed-GL candidate"),
                (lambda op, f: op.update(modes=["gl"]), "does not authorize gl-live"),
                (lambda op, f: op["candidateGl"].update(path=str(f.observer)),
                 "authorized GL candidate")):
            fixture = self.fixture(gl_live=True)
            refused, _ = self.run_acquire(
                fixture, mutate_operator=lambda op: mutate(op, fixture))
            self.assertFalse(refused["ok"])
            self.assertTrue(refused["operational"]["settled"])
            self.assertIn(message, " ".join(all_problems(refused)))
        fixture = self.fixture(gl_live=True)
        refused, _ = self.run_acquire(fixture, mutate_request=lambda directory: (
            directory / "request.json").write_text(json.dumps(
                {**json.loads((directory / "request.json").read_text()),
                 "library": {"path": str(fixture.candidate), "sha256": "0" * 64}})))
        self.assertFalse(refused["ok"])
        self.assertTrue(refused["operational"]["settled"])
        self.assertIn("does not match the submitted", " ".join(all_problems(refused)))
        fixture = self.fixture(gl_live=True)
        for error, fragment in (
                (artifacts.Refused("retained root refused"), "retained root refused"),
                (PermissionError("retained root denied"), "retained root denied")):
            with mock.patch.object(artifacts, "retained_root", side_effect=error), \
                    self.patched(fixture):
                refused = capture._acquire(fixture.request_dir, fixture.operator)
            self.assertEqual((refused["ok"], refused["operational"]["settled"],
                              refused.get("request_error")), (False, True, None))
            self.assertIn(fragment, " ".join(all_problems(refused)))
        for content in (None, "{", "[]"):
            directory = support.scratch(self)
            if content is not None:
                (directory / "request.json").write_text(content)
            with self.patched(fixture):
                result = capture._acquire(directory, fixture.operator)
            self.assertEqual((result["ok"], result["request_error"],
                              result["operational"]["settled"], result["acquisition"]),
                             (False, True, True, None))
        fixture = self.fixture(gl_live=True)
        fixture.observer.unlink()
        with self.patched(fixture):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        self.assertEqual((result["ok"], result["operational"]["settled"],
                          result.get("request_error")), (False, True, None))
        self.assertIn("approved file identity", " ".join(result["operational"]["problems"]))
        request = json.loads((fixture.request_dir / "request.json").read_text())
        with mock.patch.object(capture, "_verify",
                               return_value=({"ok": True}, request, b"")), \
                self.assertRaisesRegex(capture.CaptureError, "excluded from protected"):
            capture.stage_evidence(fixture.request_dir, fixture.scratch / "stage",
                                   name="gl-live", acquisition_revision="a" * 40)

    def test_gl_live_capture_identity_mismatch_is_operational(self):
        fixture = self.fixture(gl_live=True)
        _result, seen = self.run_acquire(fixture)
        raw = seen["raw"]
        observation = json.loads((raw / "observation.json").read_text())
        summary = capture.verify(raw)
        self.assertEqual((summary["evidence_tier"], summary["evidence_class"]),
                         ("candidate", "candidate"))
        self.assertTrue(summary["operational"]["ok"], summary)
        self.assertTrue(summary["operational"]["settled"], summary)
        self.assertFalse(summary["ok"])
        for mutate, fragment in (
                (lambda item: item["process"].update(library_sha256="0" * 64),
                 "GL observer"),
                (lambda item: item["process"].update(
                    candidate_library_sha256="0" * 64), "reconstructed GL candidate")):
            broken = json.loads(json.dumps(observation))
            mutate(broken)
            (raw / "observation.json").write_text(json.dumps(broken) + "\n")
            verdict = capture.verify(raw)
            self.assertFalse(verdict["operational"]["ok"], verdict)
            self.assertTrue(any(fragment in problem
                                for problem in verdict["operational"]["problems"]), verdict)
            self.assertFalse(any(fragment in problem
                                 for problem in verdict["scientific"]["problems"]), verdict)
        receipt = json.loads((raw / "launch-receipt.json").read_text())
        for name, document, mutate, fragment in (
                ("observation.json", observation,
                 lambda item: item.pop("pid"),
                 "observation has no positive process identity"),
                ("launch-receipt.json", receipt, lambda item: item.pop("pid"),
                 "launch receipt has no positive process identity"),
                ("launch-receipt.json", receipt,
                 lambda item: item["window_probes"][0].update(pid=7),
                 "actual game window isolation failed"),
                ("launch-receipt.json", receipt,
                 lambda item: item["window_probes"][0]["display"].update(main_display_id=9),
                 "display continuity"),
                ("launch-receipt.json", receipt,
                 lambda item: item["window_probes"][0]["display"].update(
                     pixel_width=3840, pixel_height=2400),
                 "display continuity"),
                ("launch-receipt.json", receipt,
                 lambda item: (item.pop("display"),
                               item["window_probes"][0].pop("display")),
                 "display"),
                ("launch-receipt.json", receipt,
                 lambda item: (item["display"].update(id="1"),
                               item["window_probes"][0]["display"].update(display_id=1)),
                 "qualified display expectation"),
                ("launch-receipt.json", receipt,
                 lambda item: (item["display"].update(pixel_width=3840, pixel_height=2400),
                               item["window_probes"][0]["display"].update(
                                   pixel_width=3840, pixel_height=2400)),
                 "qualified display expectation"),
                ("launch-receipt.json", receipt,
                 lambda item: item["window_probes"][0]["display"].update(width=float("nan")),
                 "display continuity"),
                ("launch-receipt.json", receipt, lambda item: item.update(pid=7),
                 "disagrees with the observed process")):
            (raw / "observation.json").write_text(json.dumps(observation) + "\n")
            (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
            broken = json.loads(json.dumps(document))
            mutate(broken)
            (raw / name).write_text(json.dumps(broken) + "\n")
            verdict = capture.verify(raw)
            self.assertFalse(verdict["operational"]["ok"], verdict)
            self.assertIn(fragment, " ".join(verdict["operational"]["problems"]))
        restoration_path = raw / "display-restoration.json"
        restoration = json.loads(restoration_path.read_text())
        restoration["cancelled"] = True
        restoration_path.write_text(json.dumps(restoration) + "\n")
        cancelled = capture.verify(raw)
        self.assertFalse(cancelled["operational"]["ok"], cancelled)
        self.assertTrue(cancelled["operational"]["settled"], cancelled)
        self.assertIn("cancelled", " ".join(cancelled["operational"]["problems"]))

    def test_direct_display_negative_desktop_origin_is_qualified(self):
        fixture = self.fixture(gl_live=True)
        _result, seen = self.run_acquire(fixture)
        raw = seen["raw"]
        receipt = json.loads((raw / "launch-receipt.json").read_text())
        receipt["display"].update(origin="-100,0")
        receipt["window_probes"][0]["display"].update(origin_x=-100.0, origin_y=0)
        (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
        verdict = capture.verify(raw)
        self.assertTrue(verdict["operational"]["ok"], verdict)

    def test_settings_failure_after_replacement(self):
        for restore_failure in (False, True):
            with self.subTest(restore_failure=restore_failure):
                fixture = self.fixture(gl_live=True)
                with contextlib.ExitStack() as stack:
                    stack.enter_context(self.patched(
                        fixture, runner=lambda *a, **k: self.fail("launch ran")))
                    failed = stack.enter_context(
                        support.settings_readback_failure())
                    if restore_failure:
                        stack.enter_context(mock.patch.object(
                            live_session, "restore_settings",
                            side_effect=OSError("restore unavailable")))
                        result = capture._acquire(fixture.request_dir, fixture.operator)
                    else:
                        result = capture._acquire(fixture.request_dir, fixture.operator)
                self.assertTrue(failed["path"])
                if not restore_failure:
                    self.assertFalse(result["ok"])
                    self.assertTrue(result["operational"]["settled"])
                    self.assertIn("readback failed", " ".join(all_problems(result)))
                    continue
                self.assertFalse(result["ok"])
                self.assertFalse(result["operational"]["settled"])
                acquisition = Path(result["acquisition"])
                root = acquisition if (acquisition / "display").is_dir() else acquisition.parent
                self.assertTrue((root / "display/settings.txt.original").is_file())
                self.assertTrue((acquisition / "display-restoration.json").is_file())
                restoration = json.loads(
                    (acquisition / "display-restoration.json").read_text())
                self.assertFalse(restoration["restored"])
                problems = " ".join(all_problems(result))
                self.assertIn("readback failed", problems)
                self.assertIn("restoration", problems)

    def test_sigterm_during_restoration_settles_and_is_visible(self):
        fixture = self.fixture(gl_live=True)
        with self.patched(fixture, runner=lambda *a, **k: {
                "pid": 51515,
                "cleanup": {"started": True, "terminated": True, "reaped": True}}), \
                mock.patch.object(
                    live_session, "restore_settings",
                    side_effect=support.cancel_on_return(
                        live_session.restore_settings)):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        self.assertFalse(result["ok"])
        self.assertIn("outer launch envelope was cancelled",
                      " ".join(all_problems(result)))
        reopened = capture.verify(result["acquisition"])
        self.assertEqual(reopened["ok"], result["ok"])
        self.assertEqual(reopened["operational"], result["operational"])
        self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)
        acquisition = Path(result["acquisition"])
        restoration = json.loads((acquisition / "display-restoration.json").read_text())
        self.assertTrue(restoration["restored"])

    def test_direct_launch_classification_controls_settings_restoration(self):
        cases = (
            ("no spawn", {"cleanup": {"started": False, "terminated": True, "reaped": False},
                          "failure": "spawn failed"}, True),
            ("confirmed exit", {"pid": 51515, "cleanup": {
                "started": True, "terminated": True, "reaped": True}}, True),
            ("uncertain exit", {"pid": 51515, "cleanup": {
                "started": True, "terminated": True, "reaped": False}}, False),
            ("contradictory cleanup", {"pid": 51515, "cleanup": {
                "started": False, "terminated": True, "reaped": True}}, False),
        )
        for name, receipt, restored in cases:
            with self.subTest(case=name):
                fixture = self.fixture(gl_live=True)
                before = {}
                def runner(_launch, raw, **kwargs):
                    before.update(primary=fixture.primary.read_bytes())
                    return receipt
                with self.patched(fixture, runner=runner):
                    result = capture._acquire(fixture.request_dir, fixture.operator)
                acquisition = Path(result["acquisition"])
                display, restoration = acquisition.parent / "display", json.loads(
                    (acquisition / "display-restoration.json").read_text())
                self.assertEqual(restoration["restored"], restored)
                self.assertEqual((display / "settings.txt.original").read_bytes(),
                                 support.SETTINGS_ORIGINAL)
                if restored:
                    self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)
                else:
                    self.assertEqual(fixture.primary.read_bytes(), before["primary"])
                    self.assertEqual(restoration["primary"]["reason"],
                                     "termination unestablished")

    def test_ordinary_prelaunch_validation_refusal_is_settled(self):
        fixture = self.fixture(gl_live=True)
        request_path = fixture.request_dir / "request.json"
        request = json.loads(request_path.read_text())
        request["mode"] = "unsupported"
        request_path.write_text(json.dumps(request) + "\n")
        with self.patched(fixture, popen=AssertionError("process launched")):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        self.assertFalse(result["ok"])
        self.assertTrue(result["operational"]["settled"])
        self.assertIsNone(result["acquisition"])
        self.assertIn("mode is not supported", " ".join(all_problems(result)))
        self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)

    def test_direct_cleanup_mutation_is_refused_on_fresh_and_reopened_verify(self):
        fixture = self.fixture(gl_live=True)
        _result, seen = self.run_acquire(fixture)
        raw = seen["raw"]
        receipt = json.loads((raw / "launch-receipt.json").read_text())
        receipt["cleanup"].update(started=False)
        (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
        fresh = capture.verify(raw)
        reopened = capture.verify(raw)
        self.assertFalse(fresh["operational"]["ok"], fresh)
        self.assertFalse(fresh["operational"]["settled"], fresh)
        self.assertEqual(fresh["operational"], reopened["operational"])
        self.assertIn("consistent owned termination",
                      " ".join(fresh["operational"]["problems"]))

    def test_direct_pre_launch_refusal_restores_settings(self):
        fixture = self.fixture(gl_live=True)
        observed = {}

        def refuse(*_args, **_kwargs):
            observed["primary"] = fixture.primary.read_bytes()
            popen = mock.patch.object(original_process.subprocess, "Popen",
                                      side_effect=AssertionError("process launched"))
            popen.start()
            self.addCleanup(popen.stop)
            raise original_process.LaunchError("executable identity changed")

        with mock.patch.object(original_process, "_verify_identities", side_effect=refuse), \
                self.patched(fixture):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        self.assertFalse(result["ok"])
        self.assertTrue(result["operational"]["settled"])
        self.assertIsNone(result["acquisition"])
        self.assertIn("executable identity changed",
                      " ".join(result["operational"]["problems"]))
        self.assertNotEqual(observed["primary"], support.SETTINGS_ORIGINAL)
        self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)

    def test_post_launch_verification_failure_is_unsettled_structured(self):
        fixture, seen = self.fixture(gl_live=True), {}

        def runner(_launch, raw, **_kwargs):
            seen["raw"] = Path(raw)
            (seen["raw"] / "request.json").write_text("{not-json")
            return {}

        with self.patched(fixture, runner=runner), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = capture.main(
                ["acquire", str(fixture.request_dir), json.dumps(fixture.operator)])
        result = json.loads(output.getvalue())
        self.assertEqual((code, result["ok"], result["operational"]["settled"],
                          result["acquisition"]), (1, False, False, str(seen["raw"])))
        self.assertNotEqual(result.get("request_error"), True)
        restoration = json.loads(
            (seen["raw"] / "display-restoration.json").read_text())
        self.assertFalse(restoration["restored"])
        self.assertTrue((seen["raw"].parent / "display/settings.txt.original").is_file())

    def test_gl_live_capture_activation_and_failed_verification(self):
        for gl_live in (True, False):
            with self.subTest(gl_live=gl_live):
                fixture = self.fixture(gl_live=gl_live)
                seen = {}

                def refused(command, **options):
                    seen["env"] = options["env"]
                    raise OSError("launch refused")

                with self.patched(fixture, popen=refused):
                    result = capture._acquire(fixture.request_dir, fixture.operator)
                    raw = Path(result["acquisition"])
                    cold = capture.verify(raw, current=True)
                environment = seen["env"]
                insert = environment["DYLD_INSERT_LIBRARIES"].split(":")
                if gl_live:
                    snapshot = raw.parent / "artifacts/libeu4-gl-live.dylib"
                    self.assertEqual(insert[-2:], [str(fixture.observer.resolve()),
                                                   str(snapshot.resolve())])
                    self.assertEqual(environment["EU4_GL_LIVE_EXECUTABLE_SHA256"],
                                     sha256_file(fixture.exe))
                    self.assertEqual(environment["EU4_GL_LIVE_SITE"], "vertex_buffers")
                else:
                    self.assertEqual(insert[-1], str(fixture.observer.resolve()))
                    self.assertNotIn("EU4_GL_LIVE_EXECUTABLE_SHA256", environment)
                    self.assertNotIn("EU4_GL_LIVE_SITE", environment)
                self.assertFalse(result["ok"])
                self.assertFalse(result["operational"]["ok"])
                self.assertTrue(any("observation is missing" in problem
                                    for problem in result["scientific"]["problems"]))
                self.assertEqual(result["ok"], cold["ok"])
                self.assertEqual(result["operational"], cold["operational"])
                self.assertEqual(result["scientific"], cold["scientific"])
