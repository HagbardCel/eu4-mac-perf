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
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from tests import support
from tools import candidate as artifacts, capture, evidence as evidence_tools, live_session, original_process
from tools.compare import compare_observations
from tools.evidence import EvidenceError, sha256_bytes, sha256_file, workload_record

FIXTURE = support.FIXTURES / "tiny-gl"


def all_problems(summary: dict) -> list[str]:
    return (summary.get("operational", {}).get("problems", []) +
            summary.get("scientific", {}).get("problems", []) +
            summary.get("current", {}).get("problems", []))


def verify_problems(verify, *args):
    problems = []
    verify(*args, problems)
    return problems


def assert_refused(case, result, message):
    case.assertFalse(result["ok"])
    case.assertTrue(result["operational"]["settled"], result)
    case.assertIn(message, " ".join(all_problems(result)))


def assert_cancelled_restoration(case, root):
    path = Path(root) / "display-restoration.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "cancelled": True}))
    verdict = capture.verify(root)
    case.assertFalse(verdict["operational"]["ok"], verdict)
    case.assertTrue(verdict["operational"]["settled"], verdict)
    case.assertIn("cancelled", " ".join(verdict["operational"]["problems"]))
    return verdict


def scratch_copy(case, source, name="capture", *, base=None):
    root = support.scratch(case, base=base) / name
    shutil.copytree(source, root)
    return root


def build_scratch(case, prefix):
    return support.scratch(case, prefix=prefix, base=support.REPO_ROOT / ".build").resolve()


def acquisition_receipt(prepared, display, *, request_sha256, **fields):
    return {
        **prepared, "display": display, "pid": 51515,
        "request_sha256": request_sha256, "loaded": True, "isolated": True,
        "observed": True, "failure": None,
        "cleanup": {"started": True, "terminated": True, "reaped": True,
                    "terminated_by_owner": False, "exit_code": 0, "signal": None},
        "window_probes": [{"pid": 51515, "window_count": 1, "ok": True,
                           "display": support.display_observation(display),
                           "checks": {"foreground": True, "display": True,
                                      "containment": True, "one_window": True}}],
        **fields}


@contextlib.contextmanager
def acquisition_patches(target, evidence, primary, mocks, *extra):
    real_verify_snapshot = artifacts.verify_snapshot

    def verify_snapshot(path, **kwargs):
        magic = Path(path).read_bytes()[:4]
        if magic in (b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf",
                     b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"):
            return real_verify_snapshot(path, **kwargs)
        return None

    with contextlib.ExitStack() as stack:
        for patch in (
                support.patch_live(mocks),
                mock.patch.object(capture, "TARGET_PATH", target),
                mock.patch.object(original_process, "TARGET", target),
                mock.patch.object(artifacts, "evidence_root", return_value=evidence),
                mock.patch.object(artifacts, "verify_dependencies"),
                mock.patch.object(artifacts, "verify_snapshot", side_effect=verify_snapshot),
                mock.patch.object(original_process, "DEFAULT_SETTINGS", primary),
                mock.patch.object(original_process, "_library_uuid", return_value="uuid")):
            stack.enter_context(patch)
        yield [stack.enter_context(patch) for patch in extra]


def run_metal_host(case, prefix, sequence, *, caller="0x1234",
                   extra_env=None, config=None, **selectors):
    host_binary = support.build("x86_64") / "eu4-live-host"
    if not host_binary.is_file():
        case.skipTest("native x86_64 live host is not built")
    native = host_binary.resolve()
    raw = support.scratch(case, prefix=prefix)
    cfg = raw / "metal-live-config.json"
    if config is None:
        req = capture.prepare(raw, executable=native, library=native,
                              metal=True, **selectors)
        cfg.write_text(json.dumps(original_process._metal_live_config(
            raw / "milestone-report.json", req)))
    else:
        req = None
        cfg.write_text(json.dumps(config(raw) if callable(config) else config))
    env = dict(os.environ, EU4_TEST_METAL_CONFIG=str(cfg),
               EU4_TEST_METAL_SEQUENCE=sequence, EU4_TEST_METAL_CALLER=caller,
               **(extra_env or {}))
    done = subprocess.run([str(native)], env=env, capture_output=True, text=True, timeout=60)
    return raw, done, req


class CaptureTests(unittest.TestCase):
    def prepare(self, **selectors) -> Path:
        directory = support.scratch(self, prefix="capture-")
        capture.prepare(directory, executable=support.direct(self, "x86_64"),
                        library=support.capture_library(self),
                        **(selectors or {"mode": 4, "first": 0, "count": 3,
                                         "expected_width": 4, "expected_height": 4}))
        return directory

    def render(self, *, depth: bool = False, rgb_texture: bool = False,
               continuous=False, control=None, provenance=None,
               environment: dict | None = None) -> Path:
        binary = support.direct(self, "x86_64")
        output = support.scratch(self, prefix="capture-render-")
        command = [str(binary), "--capture", "--input", str(FIXTURE),
                   "--out", str(output)]
        if continuous:
            command.append("--continuous")
        if control:
            command.append(f"--{control}")
        if provenance:
            command.extend(["--provenance", provenance])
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
        broken = scratch_copy(self, directory, "broken-receipt")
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
        absent = scratch_copy(self, directory, "absent-records")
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
        self.assertEqual(indexed["draw"]["index_offset"], 2)
        self.assertEqual(indexed["draw"]["base_vertex"], -3)
        index = workload_record(workload, indexed["draw"]["index_buffer"])
        self.assertEqual((directory / index["blob"]).read_bytes(), struct.pack("<4H", 0xffff, 3, 4, 5))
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
        native, _, _ = support.replay_run(self, "gl", directory, observations=[(3, 0)])
        self.assertEqual((native / "result.bgra").read_bytes(), expected)
        variant = scratch_copy(self, directory, "missing-update")
        del workload["operations"][1]
        support.write_workload(variant, workload)
        output, _, _ = support.replay_run(self, "gl", variant)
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
                    boundary = report["submissions"][-1]
                    for field in ("sequence", "first_operation", "operation_end", "thread"):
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
        output, _, _ = support.replay_run(self, "gl", directory, observations=schedule)
        actual = json.loads((output / "observations.json").read_bytes())
        comparison = compare_observations(manifest, actual, reference_dir=directory, candidate_dir=output)
        self.assertTrue(comparison["exact"], comparison)
        diagnostic = ("missing_image", "context", "missing_witness", "count",
                      "missing_context", "submission_thread", "submission_context",
                      "unexplained_absence", "readback_failure")
        for variant, reason in (
                ("draw", "undefined colour contents"), ("scissor", "partial colour clear"),
                ("mask", "partial colour clear"), ("association", "wrong operation or target"),
                ("offscreen", "undefined colour contents"), ("ordinal", "starting presentation"),
                ("drawable_target", "at most one drawable target"),
                ("missing_image", "image attribution"), ("context", "boundary or context"),
                ("missing_witness", "image attribution"), ("count", "boundary or context"),
                ("swapped", "image identity"), ("missing_context", "boundary or context"),
                ("submission_thread", "boundary or context"), ("submission_context", "boundary or context"),
                ("unexplained_absence", "observation failure"), ("readback_failure", None)):
            with self.subTest(variant=variant):
                scratch = scratch_copy(self, directory)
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

    def test_startup_skips_empty_probe_and_reads_multisampled_present(self):
        directory = self.prepare(frames=1, startup=1, max_operations=8)
        self.render(control="startup-msaa", environment=capture.runtime_environment(directory))
        report = self.report(directory)
        self.assertEqual(report.get("skipped_startup_contexts"), 1)
        self.assertEqual((report["status"], report["projection"], report["frame_count"]),
                         ("complete", "complete", 1))
        present = report["submissions"][-1]
        self.assertEqual((present["kind"], present["image"]),
                         ("NSOpenGLContext.flushBuffer", "frame-0-pre.bgra"))
        self.assertGreater(present["before"]["samples"], 1)
        self.assertEqual((directory / "frame-0-pre.bgra").read_bytes(), b"\x00\xff\x00\xff" * 16)
        verdict = capture.verify(directory)
        self.assertTrue(verdict["ok"], verdict)
        manifest = json.loads((directory / "observations.json").read_bytes())
        schedule = [(i["operation"], i["target"]) for i in manifest["observations"]]
        output, _, _ = support.replay_run(self, "gl", directory, observations=schedule)
        actual = json.loads((output / "observations.json").read_bytes())
        comparison = compare_observations(manifest, actual, reference_dir=directory, candidate_dir=output)
        self.assertTrue(comparison["exact"], comparison)

        switched = self.prepare(frames=2, startup=1, max_operations=8)
        self.render(control="startup-msaa", environment=capture.runtime_environment(switched))
        failed = self.report(switched)
        self.assertEqual((failed["status"], failed["reason"], failed["frame_count"]),
                         ("incomplete", "presentation_continuity_unestablished", 1))

        # A non-empty startup probe in a distinct CGL share group reanchors
        # only after invalidating the drawable; shared-share-group probes fail
        # closed and a missing defining clear remains unsupported.
        probe_glend = self.prepare(frames=1, startup=1, max_operations=8)
        self.render(control="startup-msaa", environment={
            **capture.runtime_environment(probe_glend), "EU4_TEST_STARTUP_PROBE": "glend"})
        reanchored = self.report(probe_glend)
        self.assertEqual((reanchored["status"], reanchored["projection"], reanchored["frame_count"]),
                         ("complete", "complete", 1))
        self.assertEqual(reanchored.get("skipped_startup_contexts"), 1)
        self.assertEqual(reanchored.get("skipped_startup_probe_submissions"), 1)
        self.assertTrue(reanchored.get("skipped_startup_drawable_invalidated"))
        self.assertTrue(capture.verify(probe_glend)["ok"])

        for mode, expected_status, expected_reason in (
            ("shared-glend", "incomplete", "context_or_thread_changed"),
            ("noclear-glend", "unsupported", "drawable_continuity_unrepresented"),
        ):
            with self.subTest(probe_mode=mode):
                probe_bad = self.prepare(frames=1, startup=1, max_operations=8)
                self.render(control="startup-msaa", environment={
                    **capture.runtime_environment(probe_bad), "EU4_TEST_STARTUP_PROBE": mode})
                rejected = self.report(probe_bad)
                self.assertEqual(rejected["status"], expected_status, rejected)
                self.assertIn(expected_reason, rejected["reason"], rejected)
                self.assertFalse(capture.verify(probe_bad)["ok"])

    def test_startup_resource_failure_discards_partial_canonical_state(self):
        def acquire(probe=None):
            directory = self.prepare(frames=1, startup=1, max_operations=8)
            environment = capture.runtime_environment(directory)
            if probe is not None:
                environment = {**environment, "EU4_TEST_STARTUP_PROBE": probe}
            self.render(control="startup-msaa", environment=environment)
            return directory

        baseline = acquire()
        failed = acquire("resource-fail")
        report = self.report(failed)
        self.assertEqual((report["status"], report["projection"], report["frame_count"]),
                         ("complete", "complete", 1))
        self.assertEqual(report.get("skipped_startup_contexts"), 1)
        self.assertEqual(report.get("skipped_startup_probe_submissions"), 1)
        self.assertTrue(report.get("skipped_startup_drawable_invalidated"))
        self.assertTrue(capture.verify(failed)["ok"])
        self.assertEqual(json.loads((failed / "workload.json").read_text()),
                         json.loads((baseline / "workload.json").read_text()))

    def test_native_immediate_lines_and_unsupported_input_refusals(self):
        def acquire(mode):
            directory = self.prepare(frames=1, startup=1)
            self.render(control="startup-msaa", environment={
                **capture.runtime_environment(directory), "EU4_TEST_STARTUP_PROBE": mode})
            return directory

        directory = acquire("lines")
        verdict = capture.verify(directory)
        self.assertTrue(verdict["ok"], verdict)
        event = self.report(directory)["submissions"][1]
        self.assertEqual(event["kind"], "glEnd")
        self.assertEqual(event["immediate_lines"]["count"], 2)
        manifest = json.loads((directory / "observations.json").read_bytes())
        schedule = [(i["operation"], i["target"]) for i in manifest["observations"]]
        output, _, _ = support.replay_run(self, "gl", directory, observations=schedule)
        actual = json.loads((output / "observations.json").read_bytes())
        comparison = compare_observations(manifest, actual, reference_dir=directory, candidate_dir=output)
        self.assertTrue(comparison["exact"], comparison)
        aliased = scratch_copy(self, directory)
        workload = json.loads((aliased / "workload.json").read_text())
        observation = self.report(aliased)
        manifest = json.loads((aliased / "observations.json").read_bytes())
        line = observation["submissions"][1]["buffers"][0]
        body = (aliased / "blobs" / f"{line}.bin").read_bytes()
        (aliased / "blobs/line-update.bin").write_bytes(body)
        workload["resources"].append({"id": "line-update",
            "blob": "blobs/line-update.bin", "bytes": len(body),
            "sha256": sha256_bytes(body)})
        update = {"kind": "buffer_update", "buffer": line,
                  "offset": 0, "data": "line-update"}
        workload["operations"].insert(0, update)
        observation["submissions"][0].update(operation_end=2, updates=[update])
        observation["submissions"][1].update(first_operation=2, operation_end=3)
        observation["submissions"][2].update(first_operation=3, operation_end=4)
        observation["operation_count"] = 4
        manifest["observations"][0]["operation"] = 2
        encoded = json.dumps(workload).encode()
        manifest["input_sha256"] = sha256_bytes(encoded)
        manifest_bytes = json.dumps(manifest).encode()
        (aliased / "workload.json").write_bytes(encoded)
        (aliased / "observations.json").write_bytes(manifest_bytes)
        for row in observation["artifacts"]:
            if row["path"] == "workload.json":
                row.update(bytes=len(encoded), sha256=sha256_bytes(encoded))
            elif row["path"] == "observations.json":
                row.update(bytes=len(manifest_bytes),
                           sha256=sha256_bytes(manifest_bytes))
        observation["retained_bytes"] = (
            sum(r["bytes"] for r in observation["artifacts"]) +
            sum(r["bytes"] for r in workload["resources"]))
        (aliased / "observation.json").write_text(json.dumps(observation))
        self.assertIn("immediate-line buffer aliases",
                      " ".join(all_problems(capture.verify(aliased))))
        report = self.report(directory)
        report["submissions"][1]["immediate_lines"]["vertices_sha256"] = "0" * 64
        (directory / "observation.json").write_text(json.dumps(report))
        self.assertIn("immediate-line data", " ".join(all_problems(capture.verify(directory))))

        for mode, reason in (("lines-wide", "unsupported_immediate_line_state"),
                             ("lines-mixed", "unsupported_immediate_line_vertices"),
                             ("lines-odd", "unsupported_immediate_line_vertices"),
                             ("lines-color", "unsupported_immediate_line_vertices"),
                             ("lines-attrib", "unsupported_immediate_line_vertices")):
            with self.subTest(mode=mode):
                refused = acquire(mode)
                summary = capture.verify(refused)
                self.assertFalse(summary["ok"], summary)
                self.assertEqual(self.report(refused)["reason"], reason)
        failed = acquire("lines-error")
        self.assertEqual(self.report(failed)["status"], "failed")
        self.assertEqual(self.report(failed)["projection"], "unavailable")
        self.assertIn("preexisting_gl_error",
                      " ".join(all_problems(capture.verify(failed))))

    def test_native_unselected_startup_swap_retains_both_requested_engine_frames(self):
        binary = support.direct(self, "x86_64")
        observer = support.capture_library(self)
        if shutil.which("clang++") is None:
            self.skipTest("clang++ is unavailable")
        root = support.scratch(self, prefix="capture-engine-present-")
        source = root / "present.mm"
        source.write_text(
            '#import <AppKit/AppKit.h>\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'char eu4_gl_live_installed[8192] = "present 015ea6cb _GfxPresent\\n";\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'void eu4_gl_live_present(NSOpenGLContext *context) { [context flushBuffer]; }\n')
        candidate = root / "libeu4-gl-live-test.dylib"
        subprocess.run(["clang++", "-x", "objective-c++", "-std=c++17", "-dynamiclib",
                        "-arch", "x86_64", "-framework", "AppKit",
                        str(source), "-o", str(candidate)], check=True)
        def run(selection, *, expected_presentations, expected_images,
                expected_kinds, expected_selected, expected_frames):
            name = "-".join(str(index) for index in selection["present_indices"])
            request_dir = root / f"acquisition-{name}"
            (request_dir / "blobs").mkdir(parents=True)
            request = {
                "format": 1,
                "executable": {"path": str(binary), "sha256": sha256_file(binary)},
                "library": {"path": str(candidate), "sha256": sha256_file(candidate)},
                "observer": {"path": str(observer), "sha256": sha256_file(observer)},
                "mode": "gl-live", "site": "present", "selection": selection,
            }
            (request_dir / "request.json").write_text(json.dumps(request))
            output = root / f"render-{name}"
            completed = subprocess.run(
                [str(binary), "--capture", "--engine-present", "--input", str(FIXTURE),
                 "--out", str(output)],
                env=dict(os.environ, EU4_GL_CAPTURE_REQUEST=str(request_dir / "request.json"),
                         DYLD_INSERT_LIBRARIES=f"{observer}:{candidate}"),
                capture_output=True, text=True, timeout=60)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            report = self.report(request_dir)
            self.assertEqual((report["status"], report["frame_count"]),
                             ("complete", len(expected_images)), report)
            presentations = [event for event in report["submissions"]
                             if event["kind"] == "NSOpenGLContext.flushBuffer"]
            selected = [event for event in presentations if event.get("selected", True)]
            self.assertEqual(len(presentations), expected_presentations, presentations)
            self.assertEqual([event["engine_present_index"] for event in selected],
                             expected_selected)
            preserved = [event for event in presentations if not event.get("selected", True)]
            self.assertTrue(all("image" not in event and "image_failure" not in event
                                for event in preserved))
            self.assertEqual([event["image"] for event in selected], expected_images)
            workload = json.loads((request_dir / "workload.json").read_text())
            self.assertEqual([operation["kind"] for operation in workload["operations"]],
                             expected_kinds)
            scientific = []
            capture._verify_observation(request, report,
                                        sha256_file(request_dir / "request.json"),
                                        [], scientific)
            self.assertEqual(scientific, [])
            problems = []
            capture._verify_workload(request_dir, request, report, problems)
            self.assertEqual(problems, [], problems)
            manifest = json.loads((request_dir / "observations.json").read_text())
            self.assertEqual([item["operation"] for item in manifest["observations"]],
                             expected_frames)
            schedule = [(item["operation"], item["target"])
                        for item in manifest["observations"]]
            replay_out, _, actual = support.replay_run(
                self, "gl", request_dir, observations=schedule)
            comparison = compare_observations(
                manifest, actual, reference_dir=request_dir, candidate_dir=replay_out)
            self.assertTrue(comparison["exact"], comparison)

        run({"present_indices": [1, 2], "intent": "workload"},
            expected_presentations=3,
            expected_images=["frame-0-pre.bgra", "frame-1-pre.bgra"],
            expected_kinds=["clear", "frame", "clear", "frame", "clear", "frame"],
            expected_selected=[1, 2], expected_frames=[2, 4])
        # A later window retains predecessors and does not require presentation 1.
        run({"present_indices": [2], "intent": "workload"},
            expected_presentations=3, expected_images=["frame-0-pre.bgra"],
            expected_kinds=["clear", "frame", "clear", "frame", "clear", "frame"],
            expected_selected=[2], expected_frames=[4])

        # An unselected swap whose observation fails after populated drawable
        # contents must refuse the workload projection rather than discard the
        # boundary and keep stale continuity.
        failed_dir = root / "acquisition-failure"
        (failed_dir / "blobs").mkdir(parents=True)
        failed_request = {
            "format": 1,
            "executable": {"path": str(binary), "sha256": sha256_file(binary)},
            "library": {"path": str(candidate), "sha256": sha256_file(candidate)},
            "observer": {"path": str(observer), "sha256": sha256_file(observer)},
            "mode": "gl-live", "site": "present",
            "selection": {"present_indices": [1, 2], "intent": "workload"},
        }
        (failed_dir / "request.json").write_text(json.dumps(failed_request))
        failed = subprocess.run(
            [str(binary), "--capture", "--engine-present-failure",
             "--input", str(FIXTURE), "--out", str(root / "render-failure")],
            env=dict(os.environ,
                     EU4_GL_CAPTURE_REQUEST=str(failed_dir / "request.json"),
                     DYLD_INSERT_LIBRARIES=f"{observer}:{candidate}"),
            capture_output=True, text=True, timeout=60)
        self.assertEqual(failed.returncode, 0, failed.stderr)
        report = json.loads((failed_dir / "observation.json").read_text())
        self.assertEqual(report["status"], "unsupported", report)
        self.assertIn("presentation_drawable_not_bound", report["reason"])
        self.assertEqual(report["frame_count"], 0)
        self.assertEqual(report["projection"], "prefix")

    def test_native_msaa_depth_transfer_capture_and_tamper_refusals(self):
        directory = self.prepare(frames=1, max_operations=16)
        self.render(control="transfer-chain", environment=capture.runtime_environment(directory))
        verdict = capture.verify(directory)
        self.assertTrue(verdict["ok"], verdict)
        workload = json.loads((directory / "workload.json").read_bytes())
        self.assertEqual(
            [op["kind"] for op in workload["operations"]],
            ["clear", "draw", "draw", "transfer", "transfer", "clear", "draw", "frame"])
        drawable = next(t for t in workload["targets"] if t.get("drawable"))
        self.assertEqual((drawable["samples"], drawable["depth_bits"]), (4, 32))
        manifest = json.loads((directory / "observations.json").read_bytes())
        schedule = [(i["operation"], i["target"]) for i in manifest["observations"]]
        output, _, _ = support.replay_run(self, "gl", directory, observations=schedule)
        actual = json.loads((output / "observations.json").read_bytes())
        comparison = compare_observations(manifest, actual, reference_dir=directory, candidate_dir=output)
        self.assertTrue(comparison["exact"], comparison)
        green, blue = b"\x00\xff\x00\xff", b"\xff\x00\x00\xff"
        self.assertEqual((directory / "frame-0-pre.bgra").read_bytes(),
                         (green * 2 + blue * 2) * 2 + blue * 8)

        yellow, red = b"\x00\xff\xff\xff", b"\x00\x00\xff\xff"
        for selector, provenance, expected in (
                (1, None, (green * 2 + blue * 2) * 2 + blue * 8),
                (2, None, (green * 2 + yellow * 2) * 2 + yellow * 8),
                (3, "copy-tex-image", red * 16),
                (3, "copy-tex-image-alloc", red * 16),
                (1, "gpu-then-cpu", red * 16)):
            with self.subTest(destination=selector, provenance=provenance):
                post = self.prepare(transfer=selector)
                self.render(control=None if provenance else "transfer-chain", provenance=provenance,
                            environment=capture.runtime_environment(post))
                result = capture.verify(post)
                self.assertTrue(result["ok"], result)
                image = Path(result["destination"])
                self.assertEqual(image.read_bytes(), expected)
                report = self.report(post)
                witness = capture._gl_resolve_witness(report, report["submissions"][0])
                self.assertIsNotNone(witness)
                self.assertRegex(witness["source"]["content_sha256"], r"^[0-9a-f]{64}$")
                if witness["destination"]["fully_overwritten"]:
                    self.assertIsNone(witness["destination"]["previous_sha256"], witness)
                else:
                    self.assertRegex(witness["destination"]["previous_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(len(witness["source_region"]), 4)
                self.assertEqual(len(witness["destination_region"]), 4)
                if selector == 2:
                    self.assertEqual(witness["source"]["samples"], 4)
                after = report["submissions"][0]["dst_after"]
                self.assertEqual((after["format"], after["width"], after["height"], after["samples"]),
                                 (0x8058, 4, 4, 0))
                self.assertEqual(report["operation_count"], 0)
                image.write_bytes(blue * 16)
                self.assertIn("sha256", " ".join(all_problems(capture.verify(post))))
                image.write_bytes(expected)
                report["submissions"][0]["side"] = "before_transfer"
                (post / "observation.json").write_text(json.dumps(report))
                self.assertIn("post-transfer witness", " ".join(all_problems(capture.verify(post))))

        # Control 11: tampered transfer witnesses and sample counts must be refused.
        for variant, fragment in (
                ("src_rect", "copy transfer witness disagrees"),
                ("dst_rect", "copy transfer witness disagrees"),
                ("mask", "transfers depth to a target without depth"),
                ("filter", "blit transfer witness disagrees"),
                ("dst_texture", "copy transfer destination texture witness disagrees"),
                ("dst_before_extent",
                 "copy transfer destination continuity disagrees with its selected texture level"),
                ("dst_before_level",
                 "copy transfer destination continuity disagrees with its selected texture level"),
                ("drawable_flag", "target format, samples or attachments disagree"),
                ("samples", "target format, samples or attachments disagree")):
            with self.subTest(variant=variant):
                scratch = scratch_copy(self, directory)
                report = self.report(scratch)
                doc = json.loads((scratch / "workload.json").read_bytes())
                copy_op = doc["operations"][3]
                if variant == "src_rect":
                    copy_op["src_rect"] = [0, 0, 3, 3]
                    copy_op["dst_rect"] = [0, 0, 3, 3]
                elif variant == "dst_rect":
                    copy_op["dst_rect"] = [1, 1, 3, 3]
                elif variant == "mask":
                    doc["operations"][4]["mask"] = 16640
                elif variant == "filter":
                    doc["operations"][4]["filter"] = 9729
                elif variant == "dst_texture":
                    report["submissions"][3]["native_destination_texture"] = "texture/999/0"
                elif variant == "dst_before_extent":
                    report["submissions"][3]["dst_before"]["width"] += 1
                elif variant == "dst_before_level":
                    report["submissions"][3]["dst_before"]["attachment_level"] = 1
                elif variant == "drawable_flag":
                    doc["targets"][0]["drawable"] = False
                elif variant == "samples":
                    doc["targets"][0]["samples"] = 1
                    report["submissions"][0]["before"]["samples"] = 0
                    report["submissions"][0]["after"]["samples"] = 0
                support.write_workload(scratch, doc)
                self._rebind_workload(scratch, report)
                (scratch / "observation.json").write_text(json.dumps(report))
                problems = all_problems(capture.verify(scratch))
                self.assertIn(fragment, " ".join(problems))

    def test_metal_direct_destination_observation_contract(self):
        def generate(sequence, **selectors):
            extra = {"EU4_TEST_METAL_DEST_EXTENT": "8x2"} if sequence == "C,R" else None
            raw, completed, request = run_metal_host(
                self, "metal-destination-", sequence, extra_env=extra,
                max_bytes=100000, **selectors)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            for name in ("launch-receipt.json", "display-restoration.json"):
                (raw / name).write_text("{}")
            return raw, json.loads((raw / "milestone-report.json").read_text()), request

        def rebind(raw, report, record, *, file=None, payload=None):
            image = raw / record["file"]
            if payload is not None:
                image.write_bytes(payload)
            from tools.evidence import sha256_bytes
            digest = sha256_bytes(image.read_bytes())
            record["sha256"] = digest
            record["width"] = len(payload) // (4 * record["height"]) if payload is not None else record["width"]
            if payload is not None:
                record.setdefault("height", record["height"])
            observations = json.loads((raw / "observations.json").read_text())
            observations["observations"][0] = dict(record)
            (raw / "observations.json").write_text(json.dumps(observations))
            report["direct_observation"] = dict(record)
            report["workload_operations"] = report.get("workload_operations", 1)

        def verify(raw, report, request):
            return capture._verify_metal_workload(
                raw, report, request["selection"], [], direct=True)

        raw, report, request = generate("C,R", start_clear=1, submissions=2)
        self.assertEqual(verify(raw, report, request), str(raw))

        # The obsolete source-target representation must not stand in for the
        # texture destination of a transfer observation.
        legacy = json.loads(json.dumps(report))
        record = legacy["direct_observation"]
        record.pop("texture"); record.pop("level")
        record["target"] = 0
        record["width"], record["height"] = 4, 2
        rebind(raw, legacy, record, payload=bytes(4 * 2 * 4))
        with self.assertRaisesRegex(EvidenceError, "selected destination"):
            verify(raw, legacy, request)

        # An observation cannot name a texture or mip level the operation did
        # not select.
        for change, message in (
                (lambda r: r.update(texture=9), "invalid texture"),
                (lambda r: r.update(level=1), "defined level extent")):
            raw, report, request = generate("C,R", start_clear=1, submissions=2)
            broken = json.loads(json.dumps(report))
            record = broken["direct_observation"]
            change(record)
            broken["direct_observation"] = dict(record)
            observations = json.loads((raw / "observations.json").read_text())
            observations["observations"][0] = dict(record)
            (raw / "observations.json").write_text(json.dumps(observations))
            with self.assertRaisesRegex(EvidenceError, message):
                verify(raw, broken, request)

        # Dimensions and image hash may be internally consistent while still
        # disagreeing with the target descriptor.
        raw, report, request = generate("C", start_clear=1)
        broken = json.loads(json.dumps(report))
        record = broken["direct_observation"]
        record["width"], record["height"] = 8, 2
        rebind(raw, broken, record, payload=bytes(8 * 2 * 4))
        with self.assertRaisesRegex(EvidenceError, "declared extent"):
            verify(raw, broken, request)

    def test_r1_attachment_identity_and_r2_texture_provenance_controls(self):
        red, green, blue = b"\x00\x00\xff\xff", b"\x00\xff\x00\xff", b"\xff\x00\x00\xff"

        # R1 positive: repeated use of unchanged depth attachment succeeds and replays exact.
        unchanged = self.prepare(start_clear=1, submissions=3, max_operations=8)
        self.render(provenance="unchanged-depth", environment=capture.runtime_environment(unchanged))
        self.assertTrue(capture.verify(unchanged)["ok"], capture.verify(unchanged))
        out, _, _ = support.replay_run(self, "gl", unchanged, observations=[(2, 0)])
        self.assertEqual((out / "result.bgra").read_bytes(), green * 16)
        self.assertEqual((unchanged / "observed-2-post.bgra").read_bytes(), green * 16)

        # R1/R2/R5 native refusals: depth identity/sharing/mutation, opaque texture & first-use GPU copies.
        for mode, reason in (
                ("replace-depth", "target_attachment_identity_changed"),
                ("share-depth", "shared_depth_attachment_unrepresented"),
                ("mutate-depth-rb", "target_renderbuffer_mutation_unrepresented"),
                ("mip-mutate", "opaque_texture_mutation_unrepresented"),
                ("cube-mutate", "opaque_texture_mutation_unrepresented"),
                ("pbo-opaque", "opaque_texture_mutation_unrepresented"),
                ("gpu-then-cpu", "cpu_update_after_gpu_transfer_unrepresented"),
                ("copy-tex-image", "copy_tex_image_unrepresented"),
                ("copy-gen-mipmap", "copy_destination_generate_mipmap_unsupported")):
            with self.subTest(refusal=mode):
                directory = self.prepare(start_clear=1, submissions=3, max_operations=8)
                self.render(provenance=mode, environment=capture.runtime_environment(directory))
                report = self.report(directory)
                self.assertEqual((report["status"], report["reason"]), ("unsupported", reason), report)
                self.assertFalse(capture.verify(directory)["ok"])

        def assert_receipt_tamper(base, label, mutate, fragment):
            with self.subTest(tamper=label):
                scratch = scratch_copy(self, base)
                report = self.report(scratch)
                mutate(report)
                (scratch / "observation.json").write_text(json.dumps(report))
                self.assertIn(fragment, " ".join(all_problems(capture.verify(scratch))))

        def strip_depth_identity(report, *, zero=False):
            for sub in report["submissions"]:
                for phase in (sub["before"], sub["after"]):
                    phase["depth_type"] = 0
                    if zero:
                        phase.update(depth_name=0, depth_format=0)
                    else:
                        phase.pop("depth_name", None)

        # R1/R5/R6 retained-receipt tamper controls on valid unchanged-depth acquisition.
        for label, mutate, fragment in (
                ("depth_name", lambda r: (
                    r["submissions"][2]["before"].update(depth_name=r["submissions"][2]["before"]["depth_name"] + 99),
                    r["submissions"][2]["after"].update(depth_name=r["submissions"][2]["after"]["depth_name"] + 99)),
                 "attachment identity changed"),
                ("color_bits", lambda r: (
                    r["submissions"][0]["before"]["color_bits"].__setitem__(0, 4),
                    r["submissions"][0]["after"]["color_bits"].__setitem__(0, 4)),
                 "target format, samples or attachments disagree"),
                ("r6_depth_none_removed_name", lambda r: strip_depth_identity(r, zero=False),
                 "depth attachment witness is incomplete"),
                ("r6_depth_none_zero_name", lambda r: strip_depth_identity(r, zero=True),
                 "depth attachment witness is inconsistent"),
                ("r6_absent_stencil_nonzero_name", lambda r: (
                    r["submissions"][0]["before"].update(stencil_name=7),
                    r["submissions"][0]["after"].update(stencil_name=7)),
                 "stencil attachment witness is inconsistent"),
                ("r5_copy_tex_image_kind", lambda r: r["submissions"][1].update(kind="glCopyTexImage2D"),
                 "unsupported native submission")):
            assert_receipt_tamper(unchanged, label, mutate, fragment)

        # R2 positive: repeated sampling of unchanged mipmapped texture + Python opaque-tamper refusal.
        mip = self.prepare(start_clear=1, submissions=3, max_operations=8)
        self.render(provenance="mip-unchanged", environment=capture.runtime_environment(mip))
        self.assertTrue(capture.verify(mip)["ok"], capture.verify(mip))
        mip_doc = json.loads((mip / "workload.json").read_bytes())
        sampled = next(t for t in mip_doc["textures"] if t["levels"])
        self.assertEqual([lv["level"] for lv in sampled["levels"]], [0, 1, 2])
        self.assertFalse(any(op["kind"] == "texture_update" for op in mip_doc["operations"]))
        mip_out, _, _ = support.replay_run(self, "gl", mip, observations=[(2, 0)])
        self.assertEqual((mip_out / "result.bgra").read_bytes(), (mip / "observed-2-post.bgra").read_bytes())
        assert_receipt_tamper(
            mip, "mip_opaque", lambda r: r["lifecycle"].append({
                "before_submission": 2, "kind": "texture",
                "name": int(r["submissions"][1]["native_textures"][0].split("/")[1]),
                "generation": 0, "action": "opaque", "resolved": False}),
            "opaque texture mutation")

        # R2 GPU-transfer causal provenance: replay exact, omission diverges, Python refuses post-transfer CPU write.
        gpu = self.prepare(start_clear=1, submissions=3, max_operations=8)
        self.render(provenance="gpu-transfer-only", environment=capture.runtime_environment(gpu))
        self.assertTrue(capture.verify(gpu)["ok"], capture.verify(gpu))
        gpu_out, _, _ = support.replay_run(self, "gl", gpu, observations=[(2, 0)])
        self.assertEqual((gpu_out / "result.bgra").read_bytes(), red * 16)
        omit = scratch_copy(self, gpu)
        omit_doc = json.loads((omit / "workload.json").read_bytes())
        del omit_doc["operations"][1]
        support.write_workload(omit, omit_doc)
        omit_out, _, _ = support.replay_run(self, "gl", omit)
        self.assertEqual((omit_out / "result.bgra").read_bytes(), blue * 16)
        assert_receipt_tamper(
            gpu, "gpu_then_cpu", lambda r: r["lifecycle"].append({
                "before_submission": 2, "kind": "texture",
                "name": int(r["submissions"][1]["native_destination_texture"].split("/")[1]),
                "generation": 0, "action": "content", "resolved": False}),
            "after GPU transfer")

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
        for path, expected in (
                (workload_record(workload, texture["levels"][0]["data"])["blob"],
                 (FIXTURE / "blobs/capture-texture.rgba").read_bytes()),
                ("blobs/buffer-0.bin", (FIXTURE / "blobs/vertex.bin").read_bytes()),
                ("blobs/uniform-0.bin", struct.pack("<f", 0.1)),
                ("blobs/shader-vertex.bin", (FIXTURE / "blobs/capture.vert").read_bytes()),
                ("blobs/shader-fragment.bin", (FIXTURE / "blobs/capture.frag").read_bytes())):
            self.assertEqual((directory / path).read_bytes(), expected)
        variant = scratch_copy(self, directory, "distinct")
        workload["textures"].append(dict(texture, id="distinct-image"))
        next(b for b in operation["texture_bindings"] if b["unit"] == 1)["texture"] = "distinct-image"
        support.write_workload(variant, workload)
        for source, resource_count in [(directory, 1), (variant, 2)]:
            output, result, _ = support.replay_run(self, "gl", source)
            post = json.loads(support.replay_stdout(result).splitlines()[-1])["rendering"]
            self.assertEqual(len(post["textures"]), resource_count)
            self.assertEqual(len({b["texture"] for b in post["texture_bindings"]}), resource_count)
            self.assertEqual((output / "result.bgra").read_bytes(),
                             (plain / "selected.bgra").read_bytes())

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
            "depth attachment": ({"depth": True}, "unknown_attachment_initialization"),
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

        def sampler_uniform(report):
            return next(u for u in report["submissions"][0]["interface"]["uniforms"]
                        if u["name"] == "MapSampler")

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
            (lambda r, d: sampler_uniform(r).update(unit=1), "active uniform interface disagrees"),
            (lambda r, d: sampler_uniform(r).pop("unit"), "active uniform interface disagrees"),
            (lambda r, d: r.update(submissions=[]), "submission sequence"),
            (lambda r, d: r["submissions"][0]["native_buffers"].__setitem__(0, "buffer/1/9"),
             "conflicting native allocation"),
            (lambda r, d: (r["submissions"][0]["before"].update(samples=True), r["submissions"][0]["after"].update(samples=True)),
             "sample count is invalid"),
        ]:
            with self.subTest(problem=fragment):
                root = scratch_copy(self, directory)
                report = self.report(root)
                mutate(report, root)
                (root / "observation.json").write_text(json.dumps(report))
                summary = capture.verify(root)
                self.assertFalse(summary["ok"], summary)
                self.assertIn(fragment, " ".join(all_problems(summary)))

    def _assert_current_verification(self, directory: Path):
        retained = scratch_copy(self, directory)
        request_path = retained / "request.json"
        request = capture.load_request(retained)
        copy = retained.parent / "executable"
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
            problems = verify_problems(capture._verify_original_process, process)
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
        invalid = scratch_copy(self, directory, "inadmissible")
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
            root = scratch_copy(self, directory, "copy")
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

    def test_metal_direct_draw_clear_selectors_share_schema(self):
        for raw, expected in (
                ({"start_clear": 1}, {"start_clear": 1, "workload_operations": 4096}),
                ({"mode": 4, "first": 2, "count": 3, "caller_rva": "0x1234"},
                 {"mode": 4, "first": 2, "count": 3, "caller_rva": 0x1234,
                  "workload_operations": 4096}),
                ({"mode": 4, "submissions": 2},
                 {"mode": 4, "submissions": 2, "workload_operations": 4096}),
                ({"submissions": 100000},
                 {"submissions": 100000, "workload_operations": 100000})):
            selection = {key: (int(value, 0) if key == "caller_rva" else value)
                         for key, value in raw.items()}
            self.assertIsNone(capture._selection_problem(selection, metal=True))
            prepared = {"selection": selection,
                        "executable": {"sha256": "a" * 64},
                        "library": {"sha256": "b" * 64}}
            config = original_process._metal_live_config(Path("/tmp/report.json"), prepared)
            for key, value in expected.items():
                self.assertEqual(config.get(key), value, key)
            self.assertNotIn("present_indices", config)
        resolve = {"function": "_GfxResolve", "caller_rva": 0x1234, "occurrence": 1,
                   "resource": "destination", "phase": "after"}
        self.assertIsNone(capture._selection_problem(resolve, metal=True))
        prepared = {"selection": resolve, "executable": {"sha256": "a" * 64},
                    "library": {"sha256": "b" * 64}}
        config = original_process._metal_live_config(Path("/tmp/report.json"), prepared)
        self.assertNotIn("caller_rva", config)
        self.assertEqual(config["effect"], resolve)
        for selection in ({"start_clear": 1, "mode": 4},
                          {"frames": 2}, {"frames": 2, "mode": 4},
                          {**resolve, "submissions": 2}, {"duration_ms": 1000}):
            parsed = {key: (int(value, 0) if key == "caller_rva" and isinstance(value, str)
                            else value) for key, value in selection.items()}
            self.assertIsNotNone(capture._selection_problem(parsed, metal=True), selection)

    def test_semantic_prefix_preserves_mutable_buffer_allocations(self):
        import copy
        payload = sha256_bytes(b"initial")
        update = sha256_bytes(b"updated")
        recreate = sha256_bytes(b"recreated")

        def resource(identity, data, digest):
            return {"id": identity, "blob": f"blobs/{identity}.bin",
                    "bytes": len(data), "sha256": digest}

        def document(*operations):
            return {
                "format_version": 1,
                "resources": [
                    resource("shader-v", b"v", sha256_bytes(b"v")),
                    resource("shader-f", b"f", sha256_bytes(b"f")),
                    resource("buffer-a", b"initial", payload),
                    resource("buffer-b", b"initial", payload),
                    resource("write-y", b"updated", update),
                    resource("write-z", b"recreated", recreate),
                ],
                "programs": [{"id": "program-0",
                              "vertex": {"source": "shader-v"},
                              "fragment": {"source": "shader-f"}}],
                "targets": [{"id": "target-0", "width": 4, "height": 4,
                             "internal_format": 0x8058, "samples": 1,
                             "depth_bits": 0, "stencil_bits": 0,
                             "color_bits": [8, 8, 8, 8], "drawable": True}],
                "textures": [],
                "output": "target-0",
                "operations": [*operations, {"kind": "frame"}],
            }

        def update_buffer(buffer, data="write-y"):
            return {"kind": "buffer_update", "buffer": buffer,
                    "offset": 0, "data": data}

        def draw(buffer):
            return {"kind": "draw", "target": "target-0",
                    "program": "program-0",
                    "draw": {"indexed": False, "mode": 4, "count": 6,
                             "first": 0, "base_vertex": 0, "instance_count": 1},
                    "attributes": [{"buffer": buffer, "components": 2,
                                    "location": 0, "enabled": True}],
                    "uniforms": [], "texture_bindings": [], "samplers": [],
                    "state": {"blend": {"enabled": False},
                              "color_mask": [1, 1, 1, 1],
                              "depth": {"test": False, "write": False},
                              "stencil": {"test": False},
                              "cull": {"enabled": False},
                              "scissor": {"enabled": False},
                              "viewport": [0, 0, 4, 4]}}

        def prefix(operations):
            value = document(*operations)
            return capture._semantic_prefix_sha256(value, len(value["operations"]) - 1)

        # Two allocations with identical initial contents are not the same
        # buffer: updating A then drawing A differs from drawing untouched B.
        updated_a = [update_buffer("buffer-a"), draw("buffer-a")]
        updated_other = [update_buffer("buffer-a"), draw("buffer-b")]
        self.assertNotEqual(prefix(updated_a), prefix(updated_other))
        # Backend-local allocation names/order are not semantic identities.
        renamed = document(*[
            {**operation, "buffer": "buffer-b"} if operation.get("buffer") == "buffer-a"
            else {**operation, "attributes": [
                {**item, "buffer": "buffer-b"} for item in operation.get("attributes", [])],
                **({"buffer": "buffer-a"} if operation.get("buffer") == "buffer-b" else {})}
            for operation in copy.deepcopy(updated_a)])
        self.assertEqual(prefix(updated_a),
                         capture._semantic_prefix_sha256(
                             renamed, len(renamed["operations"]) - 1))

        # Retirement and recreation keep the same allocation identity while
        # preserving which allocation was retired and its initial contents.
        retire_b = [update_buffer("buffer-a"), draw("buffer-a"),
                    {"kind": "buffer_destroy", "buffer": "buffer-b"},
                    {"kind": "buffer_recreate", "buffer": "buffer-b",
                     "data": "write-z"},
                    draw("buffer-b")]
        retire_a = [update_buffer("buffer-a"), draw("buffer-a"),
                    {"kind": "buffer_destroy", "buffer": "buffer-a"},
                    {"kind": "buffer_recreate", "buffer": "buffer-a",
                     "data": "write-z"},
                    draw("buffer-a")]
        self.assertNotEqual(prefix(retire_b), prefix(retire_a))
        same = document(*retire_b)
        for resource_row in same["resources"]:
            if resource_row["id"] == "buffer-a":
                resource_row["id"] = "buffer-b"
            elif resource_row["id"] == "buffer-b":
                resource_row["id"] = "buffer-a"
        def swap(value):
            if isinstance(value, dict):
                return {key: swap(item) for key, item in value.items()}
            if isinstance(value, list):
                return [swap(item) for item in value]
            if value == "buffer-a":
                return "buffer-b"
            if value == "buffer-b":
                return "buffer-a"
            return value
        self.assertEqual(prefix(retire_b),
                         capture._semantic_prefix_sha256(
                             swap(same), len(same["operations"]) - 1))

        # A later mutable-buffer reference cannot change the identity of an
        # immutable payload already consumed by an earlier operation prefix.
        prefix_doc = document(
            {"kind": "draw", "target": "target-0", "program": "program-0",
             "draw": {"indexed": False, "mode": 4, "count": 6, "first": 0,
                      "base_vertex": 0, "instance_count": 1},
             "attributes": [{"buffer": "buffer-a", "components": 2,
                             "location": 0, "enabled": True}],
             "uniforms": [{"name": "UNIFORM0", "type": "float", "rows": 1,
                           "columns": 1, "elements": 1, "buffer": "shader-v"}],
             "texture_bindings": [], "samplers": [], "state": {}})
        prefix_doc["operations"].pop()
        early = capture._semantic_prefix_sha256(prefix_doc, 0)
        extended = copy.deepcopy(prefix_doc)
        extended["operations"].append(
            {"kind": "buffer_update", "buffer": "shader-v", "offset": 0,
             "data": "write-y"})
        extended["operations"].append({"kind": "frame"})
        self.assertEqual(capture._semantic_prefix_sha256(extended, 0), early)

    def test_native_producer_semantic_normalization(self):
        import copy
        host = support.build("x86_64") / "eu4-live-host"
        if not host.is_file():
            self.skipTest("native live host is not built")
        directory = support.scratch(self, prefix="native-semantic-")
        completed = subprocess.run(
            [str(host)], env=dict(os.environ, EU4_TEST_LIVE_WORKLOAD_DIR=str(directory)),
            capture_output=True, text=True, timeout=120)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        document = json.loads((directory / "workload.json").read_text())
        last = len(document["operations"]) - 1
        prefix = capture._semantic_prefix_sha256(document, last)
        self.assertRegex(prefix, r"^[0-9a-f]{64}$")

        programs = {program["id"]: program for program in document["programs"]}
        self.assertEqual(programs["program-0"]["vertex"]["source"] !=
                         programs["program-1"]["vertex"]["source"], True)
        resources = {resource["id"]: resource for resource in document["resources"]}
        self.assertEqual(resources[programs["program-0"]["vertex"]["source"]]["sha256"],
                         resources[programs["program-1"]["vertex"]["source"]]["sha256"])
        variants = copy.deepcopy(document)
        for operation in variants["operations"]:
            if operation.get("kind") == "draw" and operation["program"] == "program-1":
                operation["program"] = "program-0"
        self.assertEqual(capture._semantic_prefix_sha256(variants, last), prefix)

        clear_blend = copy.deepcopy(document)
        for operation in clear_blend["operations"]:
            if operation["kind"] == "clear":
                operation["state"]["blend"].update(
                    enabled=True, src_rgb=999, dst_rgb=888)
                break
        self.assertEqual(capture._semantic_prefix_sha256(clear_blend, last), prefix)
        clear_color = copy.deepcopy(document)
        for operation in clear_color["operations"]:
            if operation["kind"] == "clear":
                operation["color"][0] = 0.5
                break
        self.assertNotEqual(capture._semantic_prefix_sha256(clear_color, last), prefix)

        inactive_blend = copy.deepcopy(document)
        active_blend = copy.deepcopy(document)
        for operation in inactive_blend["operations"]:
            if operation["kind"] == "draw" and not operation["state"]["blend"]["enabled"]:
                operation["state"]["blend"]["src_rgb"] = 777
                break
        for operation in active_blend["operations"]:
            if operation["kind"] == "draw":
                operation["state"]["blend"].update(
                    enabled=True, src_rgb=777, src_alpha=777)
                break
        self.assertEqual(capture._semantic_prefix_sha256(inactive_blend, last), prefix)
        self.assertNotEqual(capture._semantic_prefix_sha256(active_blend, last), prefix)

    def test_gpu_prefix_witness_normalizes_backend_serialization(self):
        import copy
        from tools.workload_view import view
        document = view(json.loads((FIXTURE / "workload.json").read_text()))
        document["operations"].append({"kind": "frame"})
        semantic = capture._semantic_prefix_sha256(document, 1)
        self.assertRegex(semantic, r"^[0-9a-f]{64}$")
        renamed = copy.deepcopy(document)
        identities = {}
        for table in ("resources", "programs", "targets", "textures"):
            for index, row in enumerate(renamed.get(table, [])):
                identities[row["id"]] = f"{table}-renamed-{index}"
        def walk(value):
            if isinstance(value, dict):
                return {key: walk(item) for key, item in value.items()}
            if isinstance(value, list):
                return [walk(item) for item in value]
            return identities.get(value, value) if isinstance(value, str) else value
        for table in ("resources", "programs", "targets", "textures", "operations"):
            renamed[table] = walk(renamed[table])
        renamed["output"] = identities.get(renamed["output"], renamed["output"])
        for table in ("resources", "programs", "targets", "textures"):
            renamed[table].reverse()
        renamed["programs"][0]["translation"] = {
            "attributes": [{"name": "in_POSITION", "location": 0, "components": 2}],
            "samplers": []}
        self.assertEqual(capture._semantic_prefix_sha256(renamed, 1), semantic)
        variant = copy.deepcopy(renamed)
        program = copy.deepcopy(variant["programs"][0])
        program["id"] = "program-variant"
        program["translation"] = {"attributes": [], "samplers": [{"name": "tex0", "unit": 0}]}
        variant["programs"].append(program)
        for operation in variant["operations"]:
            if operation["kind"] == "draw":
                operation["program"] = "program-variant"
                break
        self.assertEqual(capture._semantic_prefix_sha256(variant, 1), semantic)
        depth_only = copy.deepcopy(document)
        depth_only["targets"][0].update(depth_bits=32, stencil_bits=8)
        self.assertEqual(capture._semantic_prefix_sha256(depth_only, 1), semantic)
        depth_used = copy.deepcopy(depth_only)
        depth_used["operations"][0]["mask"] = 0x4100
        self.assertNotEqual(capture._semantic_prefix_sha256(depth_used, 1), semantic)
        changed = copy.deepcopy(document)
        changed["operations"][0]["state"]["color_mask"] = [0, 1, 1, 1]
        self.assertNotEqual(capture._semantic_prefix_sha256(changed, 1), semantic)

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
        for selectors in ({"expected_width": 0}, {"require_target": True}):
            with self.assertRaises(capture.CaptureError):
                capture.prepare(support.scratch(self), executable=executable,
                                library=library, **selectors)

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
                result = capture._acquire(directory, bad)
                assert_refused(self, result, refusal)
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
                            assert_refused(self, result, "closed before settings")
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
        exits = {"before_placement": (3, 0), "missing_lsof": (3, 0),
                 "early_exit": (1, 0), "cancelled": None, "clean_success": None,
                 "report_not_object": None, "process_not_object": None,
                 "substituted": None, "crash_after_observation": (2, -signal.SIGSEGV),
                 "exit5_after_observation": (2, 5), "exit4_after_observation": (2, 4)}
        for scenario, exit in exits.items():
            with self.subTest(scenario=scenario):
                scratch = support.scratch(self, prefix=f"gl-owner-{scenario}-").resolve()
                exe, lib, place, iso, target, out, _settings, prepared, request = (
                    support.mock_process_fixture(scratch, library_name="libcapture.dylib", blobs=True))
                lib_sha = prepared["library"]["sha256"]

                def make_game(*_a, **_kw):
                    def on_poll(game):
                        return exit[1] if exit and game.polls >= exit[0] else game.code
                    def on_init():
                        body = {"pid": 42424, "process": {"library_sha256": lib_sha}}
                        if scenario == "substituted":
                            body["status"] = "unsupported"
                        body = {"report_not_object": [], "process_not_object": {
                            "pid": 42424, "process": "malformed"}}.get(scenario, body)
                        (out / "observation.json").write_text(json.dumps(body))
                    return support.FakeGame(42424, on_poll=on_poll, on_init=on_init)

                fake_run = support.fake_process_run(
                    lib, place, iso, placed=(scenario != "before_placement"),
                    loaded=(scenario != "missing_lsof"))

                with (mock.patch.object(original_process, "TARGET", target),
                      mock.patch.object(original_process.os, "kill", side_effect=support.fake_signal),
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
                    self.assertEqual((receipt["ok"], receipt["isolated"], receipt["loaded"],
                                      receipt["observed"]), (True, True, True, True))
                elif scenario in ("crash_after_observation", "exit5_after_observation", "exit4_after_observation"):
                    self.assertEqual((receipt["observed"], receipt["ok"]), (True, False))
                    verdict = capture.verify(out)
                    self.assertFalse(verdict["ok"])
                    self.assertFalse(verdict["operational"]["ok"])
                    expected = "signal 11" if scenario.startswith("crash") else f"exit {exit[1]}"
                    self.assertIn(expected, " ".join(verdict["operational"]["problems"]))
                else:
                    self.assertEqual((receipt["ok"], receipt["observed"]), (False, False))
                    failed = {"before_placement": "isolated", "missing_lsof": "loaded"}
                    if scenario in failed:
                        self.assertFalse(receipt[failed[scenario]])
                    elif scenario == "cancelled":
                        self.assertEqual(receipt["failure"], "capture cancelled")

    def test_gl_capture_verified_incomplete_vs_operational(self):
        """Verified GL/G deadline or clean exit is scientific incomplete; failures stay operational."""
        # name -> (poll_rc, placed, loaded, cancelled, obs_body)
        bad_id = json.dumps({"pid": 99999, "request_sha256": "0" * 64,
                             "status": "complete", "process": {"library_sha256": "0" * 64}})
        cases = {
            "deadline_sigterm": (None, True, True, False, None),
            "deadline_exit0": (0, True, True, False, None),
            "deadline_owner_sigkill": (None, True, True, False, None),
            "clean_exit0": (0, True, True, False, None),
            "deadline_no_isolation": (None, False, True, False, None),
            "deadline_no_loaded": (None, True, False, False, None),
            "natural_crash": (-signal.SIGSEGV, True, True, False, None),
            "nonzero_exit": (5, True, True, False, None),
            "cancelled": (None, True, True, True, None),
            "uncertain_reaping": (None, True, True, False, None),
            "failed_restoration": (None, True, True, False, None),
            "malformed_observation": (None, True, True, False, "{bad"),
            "non_regular_observation": (None, True, True, False, None),
            "unsettled_deadline": (None, True, True, False, None),
            "identity_inconsistent_observation": (None, True, True, False, bad_id),
        }
        positive = {"deadline_sigterm", "deadline_exit0", "deadline_owner_sigkill", "clean_exit0"}
        for mode in ("gl", "gl-live"):
            for name, (poll_rc, placed, loaded, is_cancel, obs_body) in cases.items():
                with self.subTest(mode=mode, scenario=name):
                    scratch = support.scratch(self, prefix=f"gl-inc-{mode}-{name}-").resolve()
                    exe, lib, place, iso, target, out, _settings, prepared, request = (
                        support.mock_process_fixture(scratch, library_name="libcapture.dylib", blobs=True))
                    cand = None
                    prepared.update(format=1, selection={"start_clear": 1, "caller_rva": 0x15ea552})
                    if mode == "gl-live":
                        cand = scratch / "libeu4-gl-live.dylib"
                        cand.write_bytes(b"candidate-gl")
                        prepared.update(mode="gl-live", observer=prepared["library"], site="clear",
                                        library={"path": str(cand), "sha256": sha256_file(cand)})
                    (out / "request.json").write_text(json.dumps(prepared))
                    clock = [0.0]
                    base_run = support.fake_process_run(lib, place, iso, placed=placed, loaded=loaded)
                    fake_run = lambda cmd, **kw: (
                        (res := base_run(cmd, **kw)),
                        setattr(res, "stdout", res.stdout + (
                            f"n{cand}\n" if cmd[0] == "/usr/sbin/lsof" and cand and loaded else "")),
                        res)[2]
                    fake_kill = lambda p, s: None if (name == "deadline_owner_sigkill" and s == signal.SIGTERM) else support.fake_signal(p, s)
                    spawn = lambda *a, **k: support.FakeGame(
                        42424,
                        on_poll=lambda g: poll_rc if (poll_rc is not None and g.polls >= 2) else g.code,
                        on_init=(lambda: (out / "observation.json").write_text(obs_body)) if obs_body else None)
                    with (mock.patch.object(original_process, "TARGET", target),
                          mock.patch.object(original_process.os, "kill", side_effect=fake_kill),
                          mock.patch.object(original_process.subprocess, "Popen", side_effect=spawn),
                          mock.patch.object(original_process.process, "run", side_effect=fake_run),
                          mock.patch.object(original_process.time, "monotonic", side_effect=lambda: clock[0]),
                          mock.patch.object(original_process.time, "sleep", side_effect=lambda _s=None: clock.__setitem__(0, clock[0] + 10.0))):
                        receipt = original_process.run_capture(
                            request, out, executable=exe, library=lib, candidate=cand, duration=30,
                            lease_fds=(1,), cancelled=(lambda: True) if is_cancel else None)
                    if name == "non_regular_observation":
                        (out / "observation.json").mkdir()
                    if name == "uncertain_reaping":
                        receipt["cleanup"]["reaped"] = False
                        (out / "launch-receipt.json").write_text(json.dumps(receipt))
                    if name != "unsettled_deadline":
                        restored = name != "failed_restoration"
                        (out / "display-restoration.json").write_text(json.dumps(
                            {"restored": restored, "primary": {"restored": restored}, "cancelled": False}))
                    if name == "unsettled_deadline":
                        with mock.patch.object(capture, "target", return_value={
                                **json.loads(target.read_text()), "sha256": "0" * 64}):
                            verdict = capture.verify(out)
                    else:
                        verdict = capture.verify(out)
                    self.assertFalse(verdict["ok"], verdict)
                    if name in positive:
                        expected = "exited" if name in ("clean_exit0", "deadline_exit0") else "deadline"
                        self.assertEqual((receipt["failure"], receipt["stopping_reason"], receipt["ok"]),
                                         (None, expected, False), receipt)
                        self.assertEqual((verdict["operational"]["ok"], verdict["operational"]["settled"],
                                          verdict["scientific"]["status"]), (True, True, "incomplete"), verdict)
                        self.assertTrue(any("boundary was not reached" in p for p in verdict["scientific"]["problems"]))
                    else:
                        self.assertFalse(any("boundary was not reached" in p for p in verdict["scientific"]["problems"]))
                        if name in ("malformed_observation", "non_regular_observation"):
                            self.assertEqual((verdict["operational"]["ok"], verdict["operational"]["settled"],
                                              verdict["scientific"]["status"]),
                                             (True, True, "missing"), verdict)
                            self.assertTrue(any("unreadable" in p for p in verdict["scientific"]["problems"]))
                        elif name == "unsettled_deadline":
                            self.assertEqual((verdict["operational"]["ok"], verdict["operational"]["settled"],
                                              verdict["scientific"]["status"]),
                                             (mode == "gl", False, "missing"), verdict)
                            self.assertTrue(any("observation is missing" in p for p in verdict["scientific"]["problems"]))
                        else:
                            self.assertFalse(verdict["operational"]["ok"], verdict)
                        if name in ("deadline_no_isolation", "deadline_no_loaded"):
                            self.assertIn("did not finalize", receipt["failure"] or "")
                        elif name == "cancelled":
                            self.assertEqual(receipt["failure"], "capture cancelled")
                        elif name == "failed_restoration":
                            self.assertFalse(verdict["operational"]["settled"], verdict)


class CaptureRoleRoutingTests(unittest.TestCase):
    """O/G/M capture routing, activation, snapshots and operator identities."""

    def fixture(self, *, gl_live: bool):
        scratch = build_scratch(self, "capture-route-")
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
        capture.prepare(
            request_dir, executable=exe, library=candidate if gl_live else observer,
            gl_live=gl_live, mode=4,
            **({"site": "vertex_buffers"} if gl_live else {}))
        host = scratch / "eu4-gl-host"
        host.write_bytes(b"host")
        return SimpleNamespace(
            scratch=scratch, evidence=evidence, exe=exe, observer=observer,
            candidate=candidate, operator=operator, target=target,
            request_dir=request_dir, primary=primary, mocks=mocks, host=host)

    @contextlib.contextmanager
    def patched(self, fixture, *, popen=None, runner=None):
        extra = [mock.patch.object(capture, "replay_executable", return_value=fixture.host)]
        if popen is not None:
            extra.append(mock.patch.object(original_process.subprocess, "Popen",
                                           side_effect=popen))
        if runner is not None:
            extra.append(mock.patch.object(original_process, "run_capture",
                                           side_effect=runner))
        with acquisition_patches(fixture.target, fixture.evidence, fixture.primary,
                                 fixture.mocks, *extra):
            yield

    def acquire(self, fixture, **options):
        with self.patched(fixture, **options):
            return capture._acquire(fixture.request_dir, fixture.operator)

    def run_acquire(self, fixture, *, mutate_operator=None, mutate_request=None):
        if mutate_operator:
            mutate_operator(fixture.operator)
        if mutate_request:
            mutate_request(fixture.request_dir)
        seen = {}

        def runner(_launch, raw, *, executable, library, candidate=None, **kwargs):
            raw = Path(raw)
            effective = json.loads((raw / "request.json").read_text())
            seen.update(raw=raw, executable=Path(executable), library=Path(library),
                        candidate=Path(candidate) if candidate else None,
                        effective=effective, duration=kwargs.get("duration"))
            return self._write_gl_observation(
                fixture, _launch, raw, observation={"status": "incomplete", "artifacts": []},
                process_extra={"candidate_library_sha256": effective["library"]["sha256"],
                               "candidate_loaded": True},
                loaded_paths=[effective["library"]["path"], effective["observer"]["path"]])

        with self.patched(fixture, runner=runner):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        return result, seen

    def _write_gl_observation(self, fixture, launch, raw, *, observation, pid=51515,
                              window_id=None, candidate=None, gl_installation=None,
                              process_extra=None, loaded_paths=None):
        effective = capture.load_request(raw)
        digest = sha256_file(raw / "request.json")
        process = dict(architecture="x86_64", macos_build="test", main_image_matched=True,
                       image_base="0x100000000", sha256=sha256_file(fixture.exe),
                       library_sha256=sha256_file(fixture.observer), **(process_extra or {}))
        loaded = list(loaded_paths) if loaded_paths is not None else [str(fixture.observer)]
        if candidate:
            if gl_installation is not None:
                observation["gl_installation"] = gl_installation
            process.update(candidate_loaded=True, candidate_library_sha256=sha256_file(candidate))
            if loaded_paths is None:
                loaded.append(str(candidate))
        observation.update(pid=pid, request_sha256=digest, process=process)
        report = raw / "observation.json"
        report.write_text(json.dumps(observation) + "\n")
        receipt = acquisition_receipt(effective, launch["display"], request_sha256=digest, pid=pid,
                                      observation_sha256=sha256_file(report), loaded_paths=loaded)
        if window_id is not None:
            receipt["window_probes"][0].update(pid=pid, game_window={"window_id": window_id})
        (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
        return receipt

    def test_clear_boundary_invocations_are_ordered_per_caller(self):
        seen = {}
        first = dict(entry="_GfxClear", implementation="original",
                     caller="0x146e986", invocation=7)
        second = dict(first, caller="0x1486ad9")
        repeat = dict(first, invocation=8)
        capture._admit_clear_boundary(first, "clear", seen)
        capture._admit_clear_boundary(second, "clear", seen)
        capture._admit_clear_boundary(repeat, "clear", seen)
        self.assertEqual(seen, {0x146e986: 8, 0x1486ad9: 7})
        with self.assertRaises(EvidenceError):
            capture._admit_clear_boundary(dict(first, invocation=8), "clear", seen)
        with self.assertRaises(EvidenceError):
            capture._admit_clear_boundary(dict(first, implementation="fixture"), "clear", seen)

    def test_reviewed_frames_admit_unsupported_projection_and_detect_difference(self):
        from tools.compare import _reviewed_frames
        fixture = self.fixture(gl_live=True)
        frame_name = "frame-0-pre.bgra"
        pixels = bytes((0, 0, 0, 255)) * 2
        pid, window_id = 50, 90
        ordinal = 613

        def run(launch, raw, *, candidate=None, **_kwargs):
            nonlocal window_id
            effective = capture.load_request(raw)
            window_id += 1
            (raw / frame_name).write_bytes(pixels)
            before = dict(width=2, height=1, samples=4, context="0x1", draw_framebuffer=0,
                          read_framebuffer=0, draw_buffer=0x405, format=0x8058, framebuffer_status=0x8cd5)
            observation = dict(status="unsupported", projection="unavailable", reason="depth_attachment_present",
                               frame_count=1, requested_boundary_reached=True, start="after_present",
                               start_presentation=1, thread=1,
                               submissions=[dict(kind="NSOpenGLContext.flushBuffer", image=frame_name, frame=0,
                                                 side="before_swap", forwarded=True, sequence=0, thread=1,
                                                 context="0x1", before=before, engine_present_index=ordinal,
                                                 engine_caller_rva="0x1234")],
                               artifacts=[dict(path=frame_name, bytes=8, sha256=sha256_bytes(pixels))])
            if "present_indices" in effective["selection"]:
                observation.update(start="engine_present", status="complete", reason="",
                    context=dict(profile=0x1000, vendor="test", renderer="test", version="test"))
            return self._write_gl_observation(
                fixture, launch, raw, pid=pid, window_id=window_id, observation=observation,
                candidate=candidate, gl_installation="present 015ea6cb _GfxPresent\n")

        with self.patched(fixture, runner=run):
            original = capture._acquire_direct(fixture.operator, "gl", selection={"frames": 1})
            candidate = capture._acquire_direct(fixture.operator, "gl-live", site="all", selection={"frames": 1})
            paths = [Path(row["acquisition"]) / frame_name for row in (original, candidate)]
            args = SimpleNamespace(reference=paths[0], actual=paths[1], width=2, height=1,
                                   reference_layout=None, reference_origin=None, actual_layout=None, actual_origin=None)
            self.assertEqual(_reviewed_frames(args)["correspondence"], {
                "acquisition": "verified", "execution_boundary": "matched",
                "boundary": {"entry": "_GfxPresent", "caller": "0x1234", "invocation": 613},
                "scene_inputs": "unestablished"})
            pixels = bytes((1, 0, 0, 255, 0, 0, 0, 255))
            changed = capture._acquire_direct(fixture.operator, "gl-live", site="all", selection={"frames": 1})
            args.actual = Path(changed["acquisition"]) / frame_name
            self.assertEqual(_reviewed_frames(args)["mismatched_pixels"], 1)
            self.assertFalse(capture.verify(paths[1].parent)["ok"])
            def original_frame():
                row = capture._acquire_direct(fixture.operator, "gl",
                                              selection={"present_indices": [ordinal]})
                self.assertTrue(row["ok"], row)
                return Path(row["frame"])

            args.stability_reference = [original_frame()]
            args.held_out = original_frame()
            result = _reviewed_frames(args)
            self.assertFalse(result["exact"])
            self.assertEqual(result["stability"]["stable_percent"], 50)
            self.assertEqual(result["stability"]["status"], "exact_within_stable_region")
            self.assertEqual(result["mismatched_pixels"], 1)
            args.actual = paths[1]
            result = _reviewed_frames(args)
            self.assertTrue(result["exact"])
            self.assertFalse(result["ensemble_exact"])
            self.assertTrue(result["stability"]["candidate"]["exact"])
            args.minimum_stable_percent = 75
            self.assertEqual(_reviewed_frames(args)["stability"]["status"], "insufficient_reference")
            args.minimum_stable_percent = 10
            args.actual = Path(changed["acquisition"]) / frame_name
            pixels = bytes((0, 0, 0, 255, 1, 0, 0, 255))
            args.held_out = original_frame()
            self.assertEqual(_reviewed_frames(args)["stability"]["status"], "unstable_held_out")
            pixels = bytes((1, 0, 0, 255)) * 2
            args.stability_reference = [original_frame()]
            self.assertEqual(_reviewed_frames(args)["stability"]["stable_pixels"], 0)
            args.stability_reference = [args.actual]
            with self.assertRaisesRegex(EvidenceError, "selected role"):
                _reviewed_frames(args)
            copied = fixture.evidence / "research/dsh-capture-copy/acquisition"
            shutil.copytree(args.reference.parent, copied)
            args.stability_reference = [copied / frame_name]
            with self.assertRaisesRegex(EvidenceError, "independent"):
                _reviewed_frames(args)
            ordinal += 1
            args.stability_reference = [original_frame()]
            with self.assertRaisesRegex(EvidenceError, "rendering situation"):
                _reviewed_frames(args)
            args.actual.write_bytes(b"bad-data")
            with self.assertRaisesRegex(EvidenceError, "sha256"):
                _reviewed_frames(args)

    def test_reviewed_destination_uses_selected_transfer_and_caller(self):
        from tools.compare import _reviewed_frames
        fixture = self.fixture(gl_live=True)
        dst_name = capture.DESTINATION_IMAGE
        region = [0, 0, 2, 1]

        def run(launch, raw, *, candidate=None, **_kwargs):
            pixels = bytes((0, 0, int(bool(candidate)), 255)) * 2
            (raw / dst_name).write_bytes(pixels)
            witness = dict(context="0x1", width=2, height=1, samples=0, format=0x8058,
                           draw_framebuffer=0, draw_buffer=0, attachment_type=0x1702,
                           attachment_level=0, attachment_name=3 if candidate else 2)
            event = dict(kind="glCopyTexSubImage2D", transfer_index=1, sequence=0, thread=1,
                         side="after_transfer", forwarded=True, image=dst_name,
                         dst_before=dict(witness, phase="before"), dst_after=dict(witness, phase="after"),
                         native=dict(read_framebuffer=0, read_buffer=0x405, texture_target=0x0DE1,
                                     level=0, source_region=region, destination_offset=[0, 0],
                                     destination_texture=witness["attachment_name"]))
            observation = dict(status="complete", projection="unavailable", start="selected_transfer",
                               stop="transfer_index", requested_boundary_reached=True,
                               submission_count=1, frame_count=0, operation_count=0, thread=1,
                               retained_bytes=8, submissions=[event],
                               context=dict(profile=0x1000, vendor="test", renderer="test", version="test"),
                               artifacts=[dict(path=dst_name, bytes=8, sha256=sha256_bytes(pixels))])
            return self._write_gl_observation(
                fixture, launch, raw, pid=61 if candidate else 62, window_id=91,
                observation=observation, candidate=candidate,
                gl_installation="resolve 015ece13 _GfxResolve\n",
                process_extra={"caller_rva": "0xed7926"})

        with self.patched(fixture, runner=run):
            selection = {"transfer": 1, "caller_rva": "0xed7926"}
            original = capture._acquire_direct(fixture.operator, "gl", selection=selection)
            candidate = capture._acquire_direct(fixture.operator, "gl-live", site="resolve", selection=selection)
            self.assertTrue(original["ok"], original)
            self.assertTrue(candidate["ok"], candidate)
            args = SimpleNamespace(reference=Path(original["destination"]), actual=Path(candidate["destination"]),
                                   width=None, height=None, reference_layout=None, reference_origin=None,
                                   actual_layout=None, actual_origin=None)
            compared = _reviewed_frames(args)
            self.assertEqual(compared["mismatched_pixels"], 2)
            self.assertEqual(compared["reference"]["destination"]["attachment_name"], 2)
            self.assertEqual(compared["actual"]["destination"]["attachment_name"], 3)
            region[0] = 1
            candidate = capture._acquire_direct(fixture.operator, "gl-live", site="resolve", selection=selection)
            args.actual = Path(candidate["destination"])
            with self.assertRaisesRegex(EvidenceError, "rendering situation"):
                _reviewed_frames(args)

    def test_metal_live_config_retains_the_shared_capture_duration(self):
        prepared = {
            "executable": {"sha256": "e" * 64},
            "library": {"sha256": "l" * 64},
            "selection": {"present_indices": [2], "duration_ms": 1000},
        }
        config = original_process._metal_live_config(Path("/tmp/report.json"), prepared)
        self.assertEqual(config["present_indices"], [2])
        self.assertEqual(config["duration_ms"], 1000)

    def test_live_selection_contract_is_shared(self):
        requests = [
            ({"present_indices": [1, 302, 613]}, True),
            ({"present_indices": [1, 2], "intent": "workload", "max_operations": 4}, True),
            ({"present_indices": [1, 3], "intent": "workload"}, True),
            ({"present_indices": [2], "intent": "workload"}, True),
            ({"present_indices": [2, 1]}, False),
            ({"present_indices": [True]}, False),
            ({"present_indices": [1], "max_operations": 4}, False),
            ({"present_indices": [1], "duration_ms": 999}, False),
            ({"function": "_GfxResolve", "caller_rva": "0xed7926", "occurrence": 2,
              "resource": "destination", "phase": "after"}, True),
            ({"function": "_GfxResolve", "caller_rva": "0xed7926", "occurrence": 2,
              "resource": "destination", "phase": "before"}, False),
        ]
        for selection, admitted in requests:
            with self.subTest(selection=selection):
                if admitted:
                    self.assertEqual(capture._direct_selection(selection, metal=False),
                                     capture._direct_selection(selection, metal=True))
                else:
                    for metal in (False, True):
                        with self.assertRaises(capture.CaptureRequestError):
                            capture._direct_selection(selection, metal=metal)

    def test_metal_workload_preflights_the_gl_admission_host(self):
        fixture = self.fixture(gl_live=True)
        missing = fixture.scratch / "missing-gl-host"
        for selectors in ({"present_indices": [1], "intent": "workload"},
                          {"start_clear": 1, "submissions": 2}):
            with self.subTest(selectors=selectors):
                with self.patched(fixture), \
                        mock.patch.object(capture, "replay_executable", return_value=missing):
                    result = capture._acquire_direct(fixture.operator, "metal-live", selection=selectors)
                self.assertFalse(result["ok"])
                self.assertTrue(result["operational"]["settled"])
                self.assertIn("trusted GL host", " ".join(all_problems(result)))
                self.assertFalse(missing.exists())

    def test_workload_replay_unavailable_is_operational_across_modes(self):
        # Metal workload admission host failure -> operational.
        raw = support.scratch(self, prefix="metal-replay-unavail-")
        request = {"executable": {"path": "/exe", "sha256": "a" * 64},
                   "library": {"path": "/lib", "sha256": "b" * 64},
                   "mode": "metal-live", "selection": {"caller_rva": 1, "max_bytes": 1024}}
        report_file = raw / "milestone-report.json"
        report_file.write_text(json.dumps({"handoff_verified": True, "status": "initialized"}))
        (raw / "metal-live-config.json").write_text(json.dumps(
            original_process._metal_live_config(report_file, request)))
        launch = {"pid": 7, "exited": True, "exit_code": 0, "metal_report_sha256": sha256_file(report_file)}
        evaluation = {"ok": True, "operational": {"problems": [], "process_outcome": "terminated"},
                      "scientific": {"status": "initialized", "problems": [], "diagnostics": []}, "observed": {}}
        with (mock.patch.object(capture, "_launch_document", return_value=(launch, None)),
              mock.patch.object(capture, "_restoration_state", return_value=(True, [])),
              mock.patch.object(original_process, "evaluate_metal_observation", return_value=evaluation)):
            with mock.patch.object(capture, "_verify_metal_workload",
                                   side_effect=capture.ReplayUnavailable("no report (exit -11)")):
                result = capture._verify_metal(raw, request, "a" * 64, [])
            self.assertEqual((result["ok"], result["operational"]["ok"], result["scientific"]["problems"]), (False, False, []))
            self.assertIn("exit -11", " ".join(result["operational"]["problems"]))
            with mock.patch.object(capture, "_verify_metal_workload", return_value=str(raw)):
                verified = capture._verify_metal(raw, request, "a" * 64, [])
            self.assertEqual((verified["ok"], verified["artifacts"]), (True, 1), verified)
        # Original / reconstructed GL capture admission host failure -> operational.
        gl_raw = support.scratch(self, prefix="gl-replay-unavail-")
        gl_req = {"format": 1, "executable": {"path": "/exe", "sha256": "c" * 64},
                  "library": {"path": "/obs", "sha256": "d" * 64},
                  "selection": {"caller_rva": 1, "max_bytes": 1024}}
        (gl_raw / "request.json").write_text(json.dumps(gl_req))
        (gl_raw / "observation.json").write_text(json.dumps(
            {"format": 1, "status": "complete", "projection": "complete",
             "request_sha256": sha256_file(gl_raw / "request.json"), "artifacts": [], "submissions": []}))
        with (mock.patch.object(capture, "_verify_observation"),
              mock.patch.object(capture, "_verify_workload",
                                side_effect=capture.ReplayUnavailable("no report (exit -11)"))):
            gl_result = capture.verify(gl_raw)
        self.assertEqual((gl_result["ok"], gl_result["operational"]["ok"], gl_result["scientific"]["problems"]),
                         (False, False, []))
        self.assertIn("exit -11", " ".join(gl_result["operational"]["problems"]))

    def test_metal_direct_large_submission_window_is_safe(self):
        raw, completed, _ = run_metal_host(
            self, "metal-direct-large-", ",".join("C" * 9), submissions=100000)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        report = json.loads((raw / "milestone-report.json").read_text())
        self.assertEqual(report.get("ops_executed"), 9)
        self.assertNotIn("direct_observation", report)

    def test_metal_direct_retained_byte_boundary(self):
        raw, completed, _ = run_metal_host(
            self, "metal-direct-budget-", "C,D", mode=4, submissions=1, max_bytes=330)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("byte limit", completed.stderr)
        self.assertFalse((raw / "workload.json").exists())
        self.assertFalse((raw / "observations.json").exists())
        self.assertFalse((raw / "observed-1-post.bgra").exists())

        # Full-color single clears project a minimal replayable workload across
        # buffer, texture, target-after-overflow, and predecessor-op overflows;
        # partial, masked, and multi-submission requests must still fail closed.
        cases = (
            ("history-budget-2000", "D,C", 1, None, {"EU4_TEST_METAL_HISTORY_BYTES": "2000"}, None),
            ("full-buffer-over-budget", "D,C", 1, None, {"EU4_TEST_METAL_HISTORY_BYTES": "4000"}, None),
            ("full-texture-over-budget", "D,C", 1, None, {"EU4_TEST_METAL_TEXTURE_BYTES": "4000"}, None),
            ("full-program-over-budget", "D,C", 1, None, {"EU4_TEST_METAL_PROGRAM_BYTES": "4000"}, None),
            ("target-after-overflow", "D,C", 1, None,
             {"EU4_TEST_METAL_TEXTURE_BYTES": "4000", "EU4_TEST_METAL_CLEAR_TARGET_AFTER_OVERFLOW": "1"}, None),
            ("predecessor-op-limit", "C", 1, None, {"EU4_TEST_METAL_HISTORY_FRAMES": "100000"}, None),
            ("partial-clear-over-budget", "L,D,S", 1, 0x1234, {"EU4_TEST_METAL_HISTORY_BYTES": "4000"}, "byte_limit"),
            ("masked-clear-over-budget", "L,D,M", 1, 0x1234, {"EU4_TEST_METAL_HISTORY_BYTES": "4000"}, "byte_limit"),
            ("multi-submission-over-budget", "D,C,D", 2, None, {"EU4_TEST_METAL_HISTORY_BYTES": "4000"}, "byte_limit"),
        )
        for label, seq, subs, caller_sel, extra_env, err_text in cases:
            with self.subTest(case=label):
                kw = {"caller_rva": caller_sel} if caller_sel is not None else {}
                out, res, _ = run_metal_host(
                    self, f"metal-direct-{label}-", seq, extra_env=extra_env,
                    start_clear=1, submissions=subs, max_bytes=2340, **kw)
                if err_text is not None:
                    if res.returncode != 0:
                        self.assertIn(err_text, res.stderr)
                    else:
                        rep = json.loads((out / "milestone-report.json").read_text())
                        self.assertTrue(rep.get("direct_failed"), rep)
                        self.assertEqual(rep.get("workload_problem"), err_text, rep)
                    self.assertFalse((out / "workload.json").exists())
                    self.assertFalse((out / "observations.json").exists())
                    self.assertEqual(list(out.glob("observed-*.bgra")), [])
                    continue
                self.assertEqual(res.returncode, 0, res.stderr)
                rep = json.loads((out / "milestone-report.json").read_text())
                self.assertFalse(rep.get("direct_failed"), rep)
                workload = json.loads((out / "workload.json").read_text())
                self.assertEqual([op["kind"] for op in workload["operations"]], ["clear"])
                self.assertEqual(workload["resources"], [])
                self.assertTrue((out / "observed-0-post.bgra").is_file())
                obs = json.loads((out / "observations.json").read_text())
                for backend in ("gl", "metal"):
                    replayed, _, _ = support.replay_run(self, backend, out, observations=[(0, 0)])
                    actual = json.loads((replayed / "observations.json").read_text())
                    diff = compare_observations(obs, actual, reference_dir=out, candidate_dir=replayed)
                    self.assertTrue(diff["exact"], (label, backend, diff))

    def test_metal_direct_rejects_non_array_uniform_padding(self):
        raw, completed, _ = run_metal_host(
            self, "metal-scalar-uniform-", "C,D",
            extra_env={"EU4_TEST_METAL_SCALAR_UNIFORM": "1"},
            mode=4, submissions=1, max_bytes=2**20)
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("captured uniform UNIFORM0 has 7 elements", completed.stderr)
        self.assertFalse((raw / "workload.json").exists())
        self.assertFalse((raw / "observations.json").exists())

    def test_metal_direct_production_pipeline_acceptance(self):
        host_binary = support.build("x86_64") / "eu4-live-host"
        if not host_binary.is_file():
            self.skipTest("native x86_64 live host is not built")
        native = host_binary.resolve()
        scenarios = (
            ("single-clear", {"start_clear": 1}, "C", 0, 0, True),
            ("clear-draw", {"start_clear": 1, "submissions": 2}, "C,D", 0, 1, True),
            ("draw-clear", {"mode": 4, "count": 3, "submissions": 2, "caller_rva": 0x1234},
             "C,D,C", 1, 2, True),
            ("clear-window", {"start_clear": 1, "submissions": 3, "caller_rva": 0x1234},
             "C,D,D,C,D,C", 0, 2, True),
            ("nine-window", {"mode": 4, "submissions": 9, "caller_rva": 0x1234},
             "C," + ",".join("D" * 9), 1, 9, True),
            ("submissions-only", {"submissions": 1}, "C,D", 1, 1, True),
            ("indexed-first-skip", {"mode": 4, "first": 0, "count": 3, "caller_rva": 0x1234},
             "C,I,D", 2, 2, True),
            ("after-presentation", {"mode": 4, "count": 3, "caller_rva": 0x1234},
             "C,P,C,D", 3, 3, True),
            ("late-clear", {"start_clear": 1, "caller_rva": 0x1234},
             "L,C", 0, 0, True),
            ("clear-resolve-draw", {"start_clear": 1, "submissions": 3, "caller_rva": 0x1234},
             "C,R,D", 0, 2, True),
            ("clear-resolve-final", {"start_clear": 1, "submissions": 2, "caller_rva": 0x1234},
             "C,R,D", 0, 1, True),
            ("clear-presentation", {"start_clear": 1, "submissions": 2, "caller_rva": 0x1234},
             "C,P,D", None, None, False),
            ("presentation-clear-draw", {"start_clear": 1, "submissions": 2, "caller_rva": 0x1234},
             "P,C,D", 2, 3, True),
            ("budget-window", {"mode": 4, "submissions": 1, "max_operations": 1,
                               "caller_rva": 0x1234}, "C,D", 1, 1, True),
            ("resolve", {"function": "_GfxResolve", "caller_rva": 0x1234, "occurrence": 1,
                         "resource": "destination", "phase": "after"}, "C,R", None, None, True),
        )
        for name, selection, sequence, window_start, operation, accepted in scenarios:
            with self.subTest(scenario=name):
                scratch = support.scratch(self, prefix=f"metal-direct-{name}-").resolve()
                exe, lib, place, iso, target, out, _settings, prepared, request = (
                    support.mock_process_fixture(scratch, library_name="lib.dylib"))
                prepared.update({"format": 1, "mode": "metal-live", "selection": selection})
                clock = [0.0]
                base_run = support.fake_process_run(lib, place, iso)
                real_popen = subprocess.Popen

                def on_init():
                    config_path = out / "metal-live-config.json"
                    report_path = out / "milestone-report.json"
                    env = dict(os.environ, EU4_TEST_METAL_CONFIG=str(config_path),
                               EU4_TEST_METAL_SEQUENCE=sequence,
                               EU4_TEST_METAL_CALLER="0x1234")
                    if name == "clear-resolve-final":
                        env["EU4_TEST_METAL_DEST_EXTENT"] = "8x2"
                    with mock.patch.object(original_process.subprocess, "Popen", real_popen):
                        completed = subprocess.run([str(native)], env=env, capture_output=True,
                                                   text=True, timeout=60)
                    self.assertEqual(completed.returncode, 0, completed.stderr)
                    document = json.loads(report_path.read_text())
                    document["pid"] = 51515
                    report_path.write_text(json.dumps(document))

                def on_poll(game):
                    return game.code if game.code is not None else None

                def spawn_game(*_args, **_kwargs):
                    return support.FakeGame(51515, on_poll=on_poll, on_init=on_init)

                with (mock.patch.object(original_process, "TARGET", target),
                      mock.patch.object(capture, "TARGET_PATH", target)):
                    with (mock.patch.object(original_process.subprocess, "Popen",
                                            side_effect=spawn_game),
                          mock.patch.object(original_process.os, "kill",
                                            side_effect=support.fake_signal),
                          mock.patch.object(original_process.process, "run",
                                            side_effect=base_run),
                          mock.patch.object(original_process.time, "monotonic",
                                            side_effect=lambda: clock[0]),
                          mock.patch.object(original_process.time, "sleep")):
                        receipt = original_process.run_metal_live(
                            prepared, request, out, executable=exe, library=lib,
                            duration=30, lease_fds=(1,))
                    (out / "display-restoration.json").write_text(
                        support.restoration_document())
                    verdict = capture.verify(out)
                self.assertEqual((receipt["stopping_reason"],
                                  receipt["operational"]["process_outcome"]),
                                 ("complete", "terminated"))
                report = json.loads((out / "milestone-report.json").read_text())
                if not accepted:
                    self.assertFalse(verdict["ok"], verdict)
                    self.assertTrue(report.get("direct_failed"), report)
                    self.assertNotIn("direct_observation", report)
                    continue
                self.assertTrue(verdict["ok"], verdict)
                config = json.loads((out / "metal-live-config.json").read_text())
                if "function" in selection:
                    self.assertEqual(config["effect"]["function"], "_GfxResolve")
                    self.assertNotIn("caller_rva", config)
                    self.assertEqual(verdict["scientific"]["status"], "destination_observed")
                    continue
                self.assertEqual(verdict["scientific"]["status"], "workload_observed")
                observation = report["direct_observation"]
                window = report["direct_window"]
                self.assertEqual((observation["operation"], observation["caller_rva"]),
                                 (operation, "0x1234"))
                self.assertEqual((window["start"], window["submissions"]), (window_start, selection.get("submissions", 1)))
                manifest = json.loads((out / "workload.json").read_text())
                self.assertEqual(len(manifest["operations"]), operation + 1)
                if name in ("single-clear", "late-clear"):
                    self.assertEqual([row["id"] for row in manifest["targets"]],
                                     ["target-0"])
                    self.assertEqual(manifest["programs"], [])
                    self.assertEqual(manifest["resources"], [])
                    self.assertEqual(manifest["textures"], [])
                if name == "clear-resolve-final":
                    transfer = manifest["operations"][-1]
                    destination = next(row for row in manifest["textures"]
                                       if row["id"] == transfer["destination_texture"])
                    level = destination["levels"][0]
                    source_target = next(row for row in manifest["targets"]
                                         if row["id"] == transfer["source_target"])
                    self.assertEqual((source_target["width"], source_target["height"]),
                                     (4, 2))
                    self.assertEqual((level["width"], level["height"]), (8, 2))
                for draw in (row.get("draw") for row in manifest["operations"]
                             if row.get("kind") == "draw"):
                    for uniform in draw.get("uniforms", []):
                        if uniform["name"] == "UNIFORM0[0]":
                            self.assertEqual(uniform["elements"], 6)
                            payload = (out / "blobs" / f'{uniform["buffer"]}.bin').read_bytes()
                            self.assertEqual(len(payload), 96)
                            self.assertNotIn(struct.pack("<4f", 0.25, 0.5, 0.75, 1.0),
                                             payload)
                observations_doc = json.loads((out / "observations.json").read_text())
                observations = observations_doc["observations"]
                self.assertEqual(len(observations), 1)
                if "texture" in observation:
                    self.assertNotIn("target", observation)
                    self.assertEqual(observations[0].get("texture"),
                                     observation["texture"])
                    self.assertEqual(observations[0].get("level"),
                                     observation["level"])
                else:
                    self.assertEqual(observations[0].get("target"),
                                     observation["target"])
                if manifest["operations"][operation]["kind"] == "transfer":
                    from tools.compare import compare_observations
                    if "texture" in observation:
                        replay_observation = (observation["operation"], "texture",
                                              observation["texture"], observation["level"])
                    else:
                        replay_observation = (observation["operation"], "destination")
                    for backend in ("gl", "metal"):
                        artifact = (support.translate(self, out)
                                    if backend == "metal" and "texture" in observation
                                    else None)
                        replay_out, _, replay_manifest = support.replay_run(
                            self, backend, out, program=artifact,
                            observations=[replay_observation])
                        comparison = compare_observations(
                            observations_doc, replay_manifest,
                            reference_dir=out, candidate_dir=replay_out)
                        self.assertEqual(comparison["status"], "exact", (backend, comparison))
                else:
                    replay_out, _, _ = support.replay_run(
                        self, "gl", out, observations=[(observation["operation"], observation["target"])])
                    self.assertEqual((replay_out / "result.bgra").read_bytes(),
                                     (out / observation["file"]).read_bytes())
                if name == "clear-window":
                    tampered = scratch_copy(self, out, "wrong-caller")
                    report_path = tampered / "milestone-report.json"
                    report["direct_window"]["caller_rva"] = "0x9999"
                    report_path.write_text(json.dumps(report))
                    launch_path = tampered / "launch-receipt.json"
                    launch = json.loads(launch_path.read_text())
                    launch["metal_report_sha256"] = sha256_file(report_path)
                    launch_path.write_text(json.dumps(launch))
                    refused = capture.verify(tampered)
                    self.assertFalse(refused["ok"])
                    self.assertIn("direct observation window",
                                  " ".join(refused["scientific"]["problems"]))

    def test_native_o_g_m_progression_acceptance(self):
        from tools.compare import compare_pixels
        from validation import function_compare as fc

        host_binary = support.build("x86_64") / "eu4-live-host"
        capture_library = support.capture_library(self, "x86_64")
        if not host_binary.is_file() or not capture_library.is_file():
            self.skipTest("native x86_64 live host is not built")
        fixture = self.fixture(gl_live=True)
        native_exe = fixture.scratch / "native-eu4-live-host"
        shutil.copyfile(host_binary, native_exe)
        native_exe.chmod(0o755)
        fixture.exe = native_exe
        shutil.copyfile(capture_library, fixture.observer)
        candidate_source = fixture.scratch / "native_candidate.mm"
        candidate_source.write_text(
            '#import <AppKit/AppKit.h>\n#import <OpenGL/gl.h>\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'char eu4_gl_live_installed[8192] = "present 015ea6cb _GfxPresent\\nclear 015ea552 _GfxClear\\n";\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'void eu4_gl_live_present(NSOpenGLContext *context) { [context flushBuffer]; }\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'int eu4_gl_live_resolve(void) { '
            'const char *full = getenv("EU4_TEST_GL_TRANSFER_FULL_HEIGHT"); '
            'glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, 2, full ? 4 : 2); return 0; }\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'void eu4_gl_live_clear(void *handle, unsigned int flags, const float *color) {\n'
            '  (void)handle; (void)flags; (void)color; glClearColor(1.0f, 0.0f, 0.0f, 1.0f);\n'
            '  glClear(GL_COLOR_BUFFER_BIT); }\n'
            'extern "C" __attribute__((visibility("default")))\n'
            'void eu4_gl_live_draw(void *handle, int count, int first) {\n'
            '  (void)handle; (void)count; (void)first; glDrawArrays(GL_TRIANGLES, 0, 3); }\n')
        built = subprocess.run(
            ["clang++", "-x", "objective-c++", "-std=c++17", "-dynamiclib",
             "-arch", "x86_64", "-framework", "AppKit", "-framework", "OpenGL",
             str(candidate_source), "-o", str(fixture.candidate)],
            capture_output=True, text=True, timeout=120)
        self.assertEqual(built.returncode, 0, built.stderr)
        for key, pair in fixture.operator["files"].items():
            path = fixture.exe if key == "exe" else Path(pair[0])
            fixture.operator["files"][key] = [str(path), sha256_file(path)]
        target = json.loads(fixture.target.read_text())
        target["path"] = str(fixture.exe)
        target["sha256"] = sha256_file(fixture.exe)
        fixture.target.write_text(json.dumps(target))
        fixture.operator["candidate"] = {
            **fixture.operator["candidateGl"], "path": str(fixture.candidate)}

        probe = subprocess.run(
            [str(fixture.exe)], capture_output=True, text=True, timeout=60,
            env=dict(os.environ, EU4_TEST_GL_FIXTURE="resolve-probe"))
        self.assertEqual(probe.returncode, 0, probe.stderr)
        resolve_caller = int(probe.stdout.strip(), 0)

        def run_gl(msaa=False, *, call_candidate=True):
            def runner(launch, raw, *, executable, library, candidate=None, **_kwargs):
                raw = Path(raw)
                effective = json.loads((raw / "request.json").read_text())
                gl_live = effective.get("mode") == "gl-live"
                if gl_live:
                    observer_path = effective["observer"]["path"]
                    candidate_path = effective["library"]["path"]
                else:
                    observer_path = effective["library"]["path"]
                    candidate_path = str(fixture.candidate)
                selection = effective.get("selection", {})
                resolve = "function" in selection
                clear = "start_clear" in selection
                fixture_mode = ("clear" if clear else
                                "resolve-msaa" if msaa and resolve else
                                "resolve" if resolve else "present")
                env = dict(os.environ,
                           EU4_GL_CAPTURE_REQUEST=str((raw / "request.json").resolve()),
                           EU4_TEST_GL_FIXTURE=fixture_mode,
                           DYLD_INSERT_LIBRARIES=":".join([observer_path, candidate_path]))
                if gl_live and clear and call_candidate:
                    env["EU4_TEST_GL_CLEAR_CANDIDATE"] = "1"
                completed = subprocess.run([str(executable)], env=env, capture_output=True,
                                           text=True, timeout=60)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                observation = json.loads((raw / "observation.json").read_text())
                pid = observation["pid"]
                loaded = [observer_path] + ([candidate_path] if gl_live else [])
                receipt = acquisition_receipt(
                    effective, launch["display"],
                    request_sha256=sha256_file(raw / "request.json"),
                    pid=pid, observation_sha256=sha256_file(raw / "observation.json"),
                    loaded_paths=loaded)
                receipt["window_probes"][0].update(pid=pid, game_window={"window_id": 90})
                (raw / "launch-receipt.json").write_text(json.dumps(receipt))
                return receipt
            return runner

        selection_present = {"present_indices": [1, 2], "intent": "workload"}
        selection_resolve = {"function": "_GfxResolve", "caller_rva": resolve_caller,
                             "occurrence": 1, "resource": "destination", "phase": "after"}
        with self.patched(fixture, runner=run_gl()):
            original_present = capture._acquire_direct(
                fixture.operator, "gl", selection=selection_present)
            generated_present = capture._acquire_direct(
                fixture.operator, "gl-live", site="all", selection=selection_present)
            original_resolve = capture._acquire_direct(
                fixture.operator, "gl", selection=selection_resolve)
            generated_resolve = capture._acquire_direct(
                fixture.operator, "gl-live", site="all", selection=selection_resolve)
        for result in (original_present, generated_present,
                       original_resolve, generated_resolve):
            self.assertTrue(result["ok"], result)
        with self.patched(fixture, runner=run_gl(True)):
            original_resolve_msaa = capture._acquire_direct(
                fixture.operator, "gl", selection=selection_resolve)
            generated_resolve_msaa = capture._acquire_direct(
                fixture.operator, "gl-live", site="all", selection=selection_resolve)
        for result in (original_resolve_msaa, generated_resolve_msaa):
            self.assertTrue(result["ok"], result)

        with self.patched(fixture, runner=run_gl()):
            clear_probe = capture._acquire_direct(
                fixture.operator, "gl", selection={"start_clear": 1})
        self.assertTrue(clear_probe["ok"], clear_probe)
        clear_probe_observation = json.loads(
            (Path(clear_probe["acquisition"]) / "observation.json").read_text())
        clear_caller = int(clear_probe_observation["process"]["caller_rva"], 16)
        selection_clear = {"start_clear": 1, "caller_rva": clear_caller}
        with self.patched(fixture, runner=run_gl()):
            original_clear = capture._acquire_direct(
                fixture.operator, "gl", selection=selection_clear)
            generated_clear = capture._acquire_direct(
                fixture.operator, "gl-live", site="all", selection=selection_clear)
        self.assertTrue(original_clear["ok"], original_clear)
        self.assertTrue(generated_clear["ok"], generated_clear)
        with self.patched(fixture, runner=run_gl(call_candidate=False)):
            original_dispatch_g = capture._acquire_direct(
                fixture.operator, "gl-live", site="all", selection=selection_clear)
        self.assertTrue(original_dispatch_g["ok"], original_dispatch_g)
        diagnostic_clear = clear_probe

        original_observation = json.loads(
            (Path(original_present["acquisition"]) / "observation.json").read_text())
        presentation_caller = next(
            int(event["engine_caller_rva"], 16)
            for event in original_observation["submissions"] if "image" in event)

        def run_metal(msaa=False, sequence=None):
            def runner(effective, launch, raw, **_kwargs):
                raw = Path(raw)
                env = dict(os.environ, DYLD_INSERT_LIBRARIES=effective["library"]["path"])
                selection = effective.get("selection", {})
                report_path = raw / "milestone-report.json"
                config_path = raw / "metal-live-config.json"
                config = original_process._metal_live_config(report_path, effective)
                config_path.write_text(json.dumps(config))
                if "function" in selection:
                    env.update(EU4_TEST_SIMPLE_RESOLVE_DIR=str(raw),
                               EU4_TEST_SIMPLE_RESOLVE_CALLER=hex(int(selection["caller_rva"])),
                               EU4_TEST_SIMPLE_RESOLVE_OCCURRENCE=str(selection["occurrence"]))
                    if msaa:
                        env["EU4_TEST_SIMPLE_RESOLVE_MSAA"] = "1"
                elif "start_clear" in selection:
                    env.update(EU4_TEST_METAL_CONFIG=str(config_path),
                               EU4_TEST_METAL_SEQUENCE=sequence or "C",
                               EU4_TEST_METAL_CLEAR_TARGET="1")
                    if sequence in ("C,D", "C,R"):
                        env["EU4_TEST_METAL_BACKBUFFER"] = "4x4"
                    if sequence == "C,R":
                        env["EU4_TEST_METAL_DEST_EXTENT"] = "8x4"
                    if "caller_rva" in selection:
                        env["EU4_TEST_METAL_CALLER"] = hex(int(selection["caller_rva"]))
                else:
                    env.update(EU4_TEST_SIMPLE_PRESENTATION_DIR=str(raw),
                               EU4_TEST_SIMPLE_FRAME_CALLER=hex(presentation_caller))
                completed = subprocess.run([str(fixture.exe)], env=env, capture_output=True,
                                           text=True, timeout=60)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                if "function" in selection:
                    destination = json.loads((raw / "native-destination.json").read_text())
                    (raw / "native-destination.json").unlink()
                    report = support.clean_metal_report(
                        status="initialized", boundary=None, boundary_kind=None,
                        boundary_disposition=None, boundary_rva=None,
                        request_sha256=sha256_file(config_path),
                        executable_sha256=config["executable_sha256"],
                        library_sha256=config["library_sha256"])
                    report["destination"] = destination
                elif "start_clear" in selection:
                    report = json.loads(report_path.read_text())
                    report["pid"] = 51515
                else:
                    manifest = json.loads((raw / "observations.json").read_text())
                    frames = [dict(index=index, file=record["file"],
                                   width=record["width"], height=record["height"],
                                   layout="BGRA8", origin="top_left",
                                   caller_rva=hex(presentation_caller),
                                   sha256=record["sha256"])
                              for index, record in enumerate(manifest["observations"], 1)]
                    report = support.clean_metal_report(
                        status="initialized", boundary=None, boundary_kind=None,
                        boundary_disposition=None, boundary_rva=None,
                        request_sha256=sha256_file(config_path),
                        executable_sha256=config["executable_sha256"],
                        library_sha256=config["library_sha256"],
                        present_count=len(frames), presented_frames=frames,
                        workload_operations=len(json.loads(
                            (raw / "workload.json").read_text())["operations"]),
                        workload_sha256=sha256_file(raw / "workload.json"))
                report_path.write_text(json.dumps(report))
                receipt = acquisition_receipt(
                    effective, launch["display"],
                    request_sha256=sha256_file(raw / "request.json"),
                    config_sha256=sha256_file(config_path),
                    metal_report_sha256=sha256_file(report_path),
                    stopping_reason="complete")
                (raw / "launch-receipt.json").write_text(json.dumps(receipt))
                return receipt
            return runner

        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live", side_effect=run_metal()):
            metal_present = capture._acquire_direct(
                fixture.operator, "metal-live",
                selection={**selection_present, "max_operations": 16})
            metal_resolve = capture._acquire_direct(
                fixture.operator, "metal-live", selection=selection_resolve)
        self.assertTrue(metal_present["ok"], metal_present)
        self.assertTrue(metal_resolve["ok"], metal_resolve)
        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live", side_effect=run_metal(True)):
            metal_resolve_msaa = capture._acquire_direct(
                fixture.operator, "metal-live", selection=selection_resolve)
        self.assertTrue(metal_resolve_msaa["ok"], metal_resolve_msaa)
        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live", side_effect=run_metal()):
            metal_clear = capture._acquire_direct(
                fixture.operator, "metal-live", selection=selection_clear)
        self.assertTrue(metal_clear["ok"], metal_clear)
        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live", side_effect=run_metal()):
            diagnostic_metal = capture._acquire_direct(
                fixture.operator, "metal-live", selection={"start_clear": 1})
        self.assertTrue(diagnostic_metal["ok"], diagnostic_metal)

        def run_gl_sequence(sequence, gl_live):
            def runner(launch, raw, *, executable, library, candidate=None, **_kwargs):
                raw = Path(raw)
                effective = json.loads((raw / "request.json").read_text())
                if gl_live:
                    observer_path = effective["observer"]["path"]
                    candidate_path = effective["library"]["path"]
                else:
                    observer_path = effective["library"]["path"]
                    candidate_path = str(fixture.candidate)
                env = dict(os.environ,
                           EU4_GL_CAPTURE_REQUEST=str((raw / "request.json").resolve()),
                           EU4_TEST_GL_SEQUENCE=sequence,
                           EU4_TEST_GL_TRANSFER_FULL_HEIGHT="1",
                           DYLD_INSERT_LIBRARIES=":".join([observer_path, candidate_path]))
                if gl_live:
                    env["EU4_TEST_GL_CANDIDATE_SEQUENCE"] = "1"
                completed = subprocess.run([str(executable)], env=env, capture_output=True,
                                           text=True, timeout=60)
                self.assertEqual(completed.returncode, 0, completed.stderr)
                observation_path = raw / "observation.json"
                observation = json.loads(observation_path.read_text())
                pid = observation["pid"]
                receipt = acquisition_receipt(
                    effective, launch["display"],
                    request_sha256=sha256_file(raw / "request.json"), pid=pid,
                    observation_sha256=sha256_file(observation_path),
                    loaded_paths=[observer_path, candidate_path])
                receipt["window_probes"][0].update(pid=pid, game_window={"window_id": 90})
                (raw / "launch-receipt.json").write_text(json.dumps(receipt))
                return receipt
            return runner

        gl_sequences = {}
        for mode in ("gl", "gl-live"):
            site = "all" if mode == "gl-live" else None
            for sequence, selection, kinds, accepted in (
                    ("C,D", {"start_clear": 1, "submissions": 2}, ["clear", "draw"], True),
                    ("C,D,C", {"mode": 4, "count": 3, "submissions": 2}, ["draw", "clear"], True),
                    ("C,R,D", {"start_clear": 1, "submissions": 3},
                     ["clear", "transfer", "draw"], True),
                    ("C,R", {"start_clear": 1, "submissions": 2},
                     ["clear", "transfer"], True),
                    ("C,P,D", {"start_clear": 1, "submissions": 2}, None, False),
                    ("P,C,D", {"start_clear": 1, "submissions": 2}, ["clear", "draw"], True)):
                with self.subTest(mode=mode, sequence=sequence):
                    with self.patched(fixture, runner=run_gl_sequence(sequence, mode == "gl-live")):
                        result = capture._acquire_direct(
                            fixture.operator, mode, site=site, selection=selection)
                    if not accepted:
                        self.assertFalse(result["ok"], result)
                        self.assertNotEqual(result["scientific"]["status"], "workload_observed")
                        continue
                    self.assertTrue(result["ok"], result)
                    acquisition = Path(result["acquisition"])
                    if sequence in ("C,D", "C,R"):
                        gl_sequences[(mode, sequence)] = acquisition
                    workload = json.loads((acquisition / "workload.json").read_text())
                    self.assertEqual([row["kind"] for row in workload["operations"]], kinds)
                    if sequence == "C,R":
                        from tools.compare import compare_observations
                        observations_doc = json.loads(
                            (acquisition / "observations.json").read_text())
                        image = observations_doc["observations"][0]
                        transfer = workload["operations"][-1]
                        texture_index = next(index for index, item in enumerate(
                            workload["textures"]) if item["id"] == transfer["destination_texture"])
                        self.assertEqual((image["texture"], image["level"],
                                          image["width"], image["height"]),
                                         (texture_index, transfer["destination_level"], 8, 4))
                        self.assertNotIn("target", image)
                        for backend in ("gl", "metal"):
                            artifact = (support.translate(self, acquisition)
                                        if backend == "metal" else None)
                            replay_out, _, replay_manifest = support.replay_run(
                                self, backend, acquisition, program=artifact,
                                observations=[(image["operation"], "texture",
                                               texture_index, image["level"])])
                            comparison = compare_observations(
                                observations_doc, replay_manifest,
                                reference_dir=acquisition, candidate_dir=replay_out)
                            self.assertEqual(comparison["status"], "exact",
                                             (mode, backend, comparison))
                    if sequence == "C,D":
                        observation = json.loads((acquisition / "observation.json").read_text())
                        caller = observation["process"].get("caller_rva")
                        self.assertIsNotNone(caller, observation["process"])
                        bound_sequence = run_gl_sequence(sequence, mode == "gl-live")
                        with self.patched(fixture, runner=bound_sequence):
                            bound = capture._acquire_direct(
                                fixture.operator, mode, site=site,
                                selection={**selection, "caller_rva": int(caller, 16)})
                        self.assertTrue(bound["ok"], bound)

        metal_sequences = {}
        for sequence, selection in (
                ("C,D", {"start_clear": 1, "submissions": 2}),
                ("C,R", {"start_clear": 1, "submissions": 2})):
            with self.patched(fixture), mock.patch.object(
                    original_process, "run_metal_live",
                    side_effect=run_metal(sequence=sequence)):
                result = capture._acquire_direct(
                    fixture.operator, "metal-live", selection=selection)
            self.assertTrue(result["ok"], result)
            metal_sequences[sequence] = Path(result["acquisition"])

        for result in (original_present, metal_present):
            document = json.loads(
                (Path(result["acquisition"]) / "workload.json").read_text())
            last = len(document["operations"]) - 1
            prefix = capture._semantic_prefix_sha256(document, last)
            inactive = json.loads(json.dumps(document))
            for operation in inactive["operations"]:
                if operation["kind"] == "clear":
                    operation["state"]["blend"].update(
                        enabled=True, src_rgb=999, dst_rgb=888)
                    break
            self.assertEqual(capture._semantic_prefix_sha256(inactive, last), prefix)
            recolored = json.loads(json.dumps(document))
            for operation in recolored["operations"]:
                if operation["kind"] == "clear":
                    operation["color"][0] = 0.0
                    break
            self.assertNotEqual(capture._semantic_prefix_sha256(recolored, last), prefix)

        original_dir = Path(original_present["acquisition"])
        generated_dir = Path(generated_present["acquisition"])
        metal_dir = Path(metal_present["acquisition"])
        frames = [
            ("gl", original_dir / "frame-0-pre.bgra", "original"),
            ("gl-live", generated_dir / "frame-0-pre.bgra", "reference"),
            ("metal-live", metal_dir / "checkpoint-present.bgra", "actual"),
        ]
        destinations = [
            ("gl", Path(original_resolve["acquisition"]) / "destination-post.bgra", "original"),
            ("gl-live", Path(generated_resolve["acquisition"]) / "destination-post.bgra", "reference"),
            ("metal-live", Path(metal_resolve["acquisition"]) / "destination-post.bgra", "actual"),
        ]
        destinations_msaa = [
            ("gl", Path(original_resolve_msaa["acquisition"]) / "destination-post.bgra", "original"),
            ("gl-live", Path(generated_resolve_msaa["acquisition"]) / "destination-post.bgra", "reference"),
            ("metal-live", Path(metal_resolve_msaa["acquisition"]) / "destination-post.bgra", "actual"),
        ]
        clear_images = [
            ("gl", Path(original_clear["acquisition"]) / "observed-0-post.bgra", "original"),
            ("gl-live", Path(generated_clear["acquisition"]) / "observed-0-post.bgra", "reference"),
            ("metal-live", Path(metal_clear["acquisition"]) / "observed-0-post.bgra", "actual"),
        ]
        with acquisition_patches(fixture.target, fixture.evidence, fixture.primary,
                                 fixture.mocks):
            admitted_frames = {
                mode: (path, ) + capture.verified_frame(path, role=role)
                for mode, path, role in frames}
            admitted_destinations = {
                mode: (path, ) + capture.verified_frame(path, role=role)
                for mode, path, role in destinations}
            admitted_destinations_msaa = {
                mode: (path, ) + capture.verified_frame(path, role=role)
                for mode, path, role in destinations_msaa}
            admitted_clear = {
                mode: (path, ) + capture.verified_frame(path, role=role)
                for mode, path, role in clear_images}
            self.assertTrue(all(item[2].get("kind") == "clear"
                                for item in admitted_clear.values()), admitted_clear)
            self.assertEqual(admitted_clear["gl"][2]["anchor"],
                             admitted_clear["gl-live"][2]["anchor"])
            self.assertEqual(admitted_clear["gl"][2]["anchor"],
                             admitted_clear["metal-live"][2]["anchor"])
            self.assertEqual(admitted_clear["gl"][2]["clear_witness"],
                             admitted_clear["gl-live"][2]["clear_witness"])
            self.assertEqual(admitted_clear["gl"][2]["clear_witness"],
                             admitted_clear["metal-live"][2]["clear_witness"])
            for path, role in (
                    (Path(diagnostic_clear["acquisition"]) / "observed-0-post.bgra", "reference"),
                    (Path(diagnostic_metal["acquisition"]) / "observed-0-post.bgra", "actual"),
                    (Path(original_dispatch_g["acquisition"]) / "observed-0-post.bgra", "reference")):
                diagnostic_frame = capture.verified_frame(path, role=role)
                self.assertNotIn("kind", diagnostic_frame[1])
                self.assertNotIn("anchor", diagnostic_frame[1])
                self.assertNotIn("clear_witness", diagnostic_frame[1])
            from tools.compare import _reviewed_frames
            required = {"width", "height", "layout", "origin", "sha256",
                        "format", "operation"}
            for sequence in ("C,D", "C,R"):
                admitted_sequence = {}
                for mode, role, acquisition in (
                        ("gl", "original", gl_sequences[("gl", sequence)]),
                        ("gl-live", "reference", gl_sequences[("gl-live", sequence)]),
                        ("metal-live", "actual", metal_sequences[sequence])):
                    observation = json.loads(
                        (acquisition / "observations.json").read_text())["observations"][0]
                    image_path = acquisition / observation["file"]
                    data, frame = capture.verified_frame(image_path, role=role)
                    self.assertTrue(required <= frame.keys(), (sequence, mode))
                    self.assertTrue("target" in frame or "level" in frame)
                    self.assertFalse({"kind", "anchor"} & frame.keys())
                    admitted_sequence[mode] = (image_path, data, frame)
                for left, right in (("gl", "gl-live"), ("gl", "metal-live"),
                                    ("gl-live", "metal-live")):
                    args = SimpleNamespace(
                        reference=admitted_sequence[left][0],
                        actual=admitted_sequence[right][0],
                        width=None, height=None, reference_layout=None,
                        reference_origin=None, actual_layout=None, actual_origin=None)
                    comparison = _reviewed_frames(args)
                    self.assertEqual(
                        comparison["correspondence"]["execution_boundary"],
                        "unestablished", (sequence, left, right))
                    self.assertNotIn("gpu_effect", comparison,
                                     (sequence, left, right))
                    self.assertTrue(comparison["exact"], (sequence, left, right, comparison))
            self.assertEqual(
                admitted_frames["gl"][2]["prefix_sha256"],
                admitted_frames["gl-live"][2]["prefix_sha256"])
            self.assertEqual(
                admitted_frames["gl"][2]["prefix_sha256"],
                admitted_frames["metal-live"][2]["prefix_sha256"])
            self.assertEqual(
                admitted_destinations["gl"][2]["resolve_witness"],
                admitted_destinations["gl-live"][2]["resolve_witness"])
            self.assertEqual(
                admitted_destinations["gl"][2]["resolve_witness"],
                admitted_destinations["metal-live"][2]["resolve_witness"],
                json.dumps({"gl": admitted_destinations["gl"][2]["resolve_witness"],
                            "metal": admitted_destinations["metal-live"][2]["resolve_witness"]},
                           indent=1))
            witness = admitted_destinations["gl"][2]["resolve_witness"]
            self.assertFalse(witness["destination"]["fully_overwritten"])
            self.assertRegex(witness["destination"]["previous_sha256"], r"^[0-9a-f]{64}$")
            self.assertEqual(witness["source_region"], [0, 0, 2, 2])
            self.assertEqual(witness["destination_region"], [0, 0, 2, 2])
            for mode in ("gl", "metal-live"):
                post = admitted_destinations[mode][1]
                self.assertEqual(len(post), 4 * 2 * 4)
                for y in range(2):
                    for x in range(4):
                        expected = (bytes((0, 0, 255, 255)) if x < 2 else bytes((
                            200 - x * 30, 220 if y else 30, 20 + x * 60, 255)))
                        offset = (y * 4 + x) * 4
                        self.assertEqual(post[offset:offset + 4], expected, (mode, x, y))
            self.assertEqual(admitted_destinations_msaa["gl"][2]["resolve_witness"],
                             admitted_destinations_msaa["gl-live"][2]["resolve_witness"])
            self.assertEqual(admitted_destinations_msaa["gl"][2]["resolve_witness"],
                             admitted_destinations_msaa["metal-live"][2]["resolve_witness"])
            for mode in ("gl", "gl-live", "metal-live"):
                witness = admitted_destinations_msaa[mode][2]["resolve_witness"]
                self.assertEqual(witness["source"]["samples"], 4, mode)
                self.assertTrue(witness["source"]["content_sha256"], mode)
                self.assertRegex(witness["destination"]["previous_sha256"],
                                 r"^[0-9a-f]{64}$", mode)

            def effect(pair, admitted, effect_name):
                left_path, left_bytes, left = admitted[pair[0]]
                right_path, right_bytes, right = admitted[pair[1]]
                pixels = compare_pixels(
                    left_bytes, right_bytes, width=left["width"], height=left["height"],
                    reference_layout=left["layout"], reference_origin=left["origin"],
                    actual_layout=right["layout"], actual_origin=right["origin"])
                result = fc.gpu_effect_record(
                    left_path, right_path, left, right, pixel_exact=pixels["exact"])
                self.assertIsNotNone(result)
                self.assertEqual(result["disposition"], "exact", result)
                self.assertEqual(result["effects"], [effect_name])
                return {"pair": "/".join(pair), "reference": str(left_path),
                        "candidate": str(right_path), "result": result}

            plan = {
                "revision": fc.artifacts.source(str(support.REPO_ROOT))["head"],
                "reviewedContract": sha256_bytes(Path(fc.__file__).read_bytes()),
                "libraries": {"gl-live": str(fixture.candidate),
                              "metal-live": str(fixture.candidate)},
            }
            questions = []
            for label, effect_name, admitted in (
                    ("presentation", "presented-frame-pixels", admitted_frames),
                    ("resolve", "resolve-destination-pixels", admitted_destinations),
                    ("resolve-msaa", "resolve-destination-pixels",
                     admitted_destinations_msaa),
                    ("clear", "clear-target-pixels", admitted_clear)):
                items = [
                    effect(pair, admitted, effect_name)
                    for pair in (("gl", "gl-live"), ("gl", "metal-live"),
                                 ("gl-live", "metal-live"))
                ]
                identity = items[0]["result"]["identity"]
                reference = identity["reference"]
                occurrence = reference["effect_occurrence"]
                questions.append({
                    "question": f"Does the {label} correspond across O, G and M?",
                    "dossier": f"{label}-acceptance",
                    "effect": effect_name,
                    "scope": {
                        "entry": reference["entry"], "caller": reference["caller"],
                        "effect_occurrences": {"gl": occurrence, "gl-live": occurrence,
                                               "metal-live": occurrence},
                    },
                    "items": items,
                })
                for item in items:
                    record = {
                        "id": item["pair"], "pair": item["pair"], "reviewed": True,
                        "revision": plan["revision"],
                        "contract": plan["reviewedContract"],
                        "input_differences": {}, "disposition": "exact",
                        "effects": [effect_name], "findings": [],
                        "observations": [item["result"]["identity"]["reference"],
                                         item["result"]["identity"]["candidate"]],
                    }
                    with mock.patch.object(fc.artifacts, "build_current",
                                           return_value=True):
                        self.assertIsNone(fc._gpu_progress_rejection(record, plan),
                                          (label, item["pair"]))
                if label == "clear":
                    contract_sha = fc.sha256_bytes(Path(fc.__file__).read_bytes())
                    gm_rec = {
                        "id": "gpu-gm", "pair": "gl-live/metal-live", "reviewed": True,
                        "revision": plan["revision"], "contract": contract_sha,
                        "input_differences": {}, "disposition": "exact",
                        "effects": [effect_name], "findings": [],
                        "observations": [items[2]["result"]["identity"][k] for k in ("reference", "candidate")],
                    }
                    base_plan = {**plan, "workspace": str(fixture.scratch), "reviewedContract": contract_sha}
                    wrong_lib = fixture.scratch / "wrong-gl-live.dylib"
                    wrong_lib.write_bytes(b"different-gl-live")
                    for name, rec, cplan, current, expected in (
                        ("valid", gm_rec, base_plan, True, None),
                        ("contract", {**gm_rec, "contract": "0" * 64}, base_plan, True, "reviewed comparator contract SHA changed"),
                        ("revision", {**gm_rec, "revision": "1" * 40}, base_plan, True, "reviewed comparator revision changed"),
                        ("missing-lib", gm_rec, {**base_plan, "libraries": {}}, True, "gl-live library binding is missing"),
                        ("stale-lib", gm_rec, base_plan, False, "gl-live library build is stale"),
                        ("sha-mismatch", gm_rec, {**base_plan, "libraries": {**plan["libraries"], "gl-live": str(wrong_lib)}}, True, "gl-live library SHA differs from current build"),
                    ):
                        full = {**cplan, "records": [rec]}
                        with (self.subTest(gpu_proof=name),
                              mock.patch.object(fc.artifacts, "build_current", return_value=current),
                              mock.patch.object(fc.artifacts, "source", return_value={"head": plan["revision"]}),
                              mock.patch.object(fc.artifacts, "_git_observation", return_value="")):
                            self.assertEqual(fc._gpu_progress_rejection(rec, full), expected)
                            rejected = {}
                            got = fc.progress_proof(full, rejected)
                            self.assertEqual((got, rejected), ([rec["id"]], {}) if expected is None else ([], {rec["id"]: expected}))

            proof_code = (
                "import json, sys\n"
                "from pathlib import Path\n"
                "from unittest import mock\n"
                "from tools import capture, original_process\n"
                "from validation import function_compare as fc\n"
                "data = json.load(sys.stdin)\n"
                "with mock.patch.object(capture, 'TARGET_PATH', Path(data['target'])), "
                "mock.patch.object(original_process, 'TARGET', Path(data['target'])), "
                "mock.patch.object(fc.artifacts, 'build_current', return_value=True):\n"
                "    print('1' if fc._gpu_progress_rejection(data['record'], data['plan']) is None else '0')\n")
            node_source = fixture.scratch / "progression.mjs"
            node_source.write_text(
                "import { readFileSync } from 'node:fs'\n"
                "import { execFileSync } from 'node:child_process'\n"
                "import { pathToFileURL } from 'node:url'\n"
                "const payload = JSON.parse(readFileSync(process.argv[2], 'utf8'))\n"
                "const { scientificProgress } = await import(pathToFileURL(payload.progress).href)\n"
                "for (const q of payload.questions) {\n"
                "  const progress = scientificProgress(null, () => {})\n"
                "  const proof = record => {\n"
                "    const out = execFileSync('python3.14', ['-c', payload.proof_code], {\n"
                "      cwd: payload.repo, encoding: 'utf8',\n"
                "      env: { ...process.env, EU4_EVIDENCE_ROOT: payload.evidence },\n"
                "      input: JSON.stringify({ record, plan: payload.plan, target: payload.target }) })\n"
                "    return out.trim() === '1'\n"
                "  }\n"
                "  const opened = progress.progress({ action: 'open', question: q.question,\n"
                "    scope: q.scope, effects: [q.effect] })\n"
                "  if (!opened.ok) throw new Error('open ' + JSON.stringify(opened))\n"
                "  const id = opened.active.id\n"
                "  const og = q.items.find(item => item.pair === 'gl/gl-live')\n"
                "  progress.observe(id, { reference: og.reference, candidate: og.candidate },\n"
                "    og.result, true)\n"
                "  const advanced = progress.progress({ action: 'advance', id }, proof)\n"
                "  if (!advanced.ok || advanced.active.stage !== 'metal')\n"
                "    throw new Error('advance ' + JSON.stringify(advanced))\n"
                "  for (const item of q.items.filter(item => item.pair !== 'gl/gl-live'))\n"
                "    progress.observe(id, { reference: item.reference, candidate: item.candidate },\n"
                "      item.result, true)\n"
                "  const settled = progress.progress({ action: 'settle', id,\n"
                "    dossier: q.dossier }, proof)\n"
                "  if (!settled.ok || settled.settlement?.provenance !== 'reviewed')\n"
                "    throw new Error('settle ' + JSON.stringify(settled))\n"
                "}\n"
                "process.stdout.write('OK')\n")
            payload = {
                "progress": str((support.REPO_ROOT / "dsh/plugin/progress.js").resolve()),
                "repo": str(support.REPO_ROOT), "proof_code": proof_code,
                "target": str(fixture.target), "evidence": str(fixture.evidence),
                "plan": plan, "questions": questions,
            }
            payload_path = fixture.scratch / "progression.json"
            payload_path.write_text(json.dumps(payload))
            completed = subprocess.run(
                ["node", str(node_source), str(payload_path)],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertEqual(completed.stdout.strip(), "OK")

    def test_selected_metal_image_is_receipt_bound(self):
        fixture = self.fixture(gl_live=True)
        library = fixture.candidate.with_name("libeu4-metal-live.dylib")
        library.write_bytes(b"metal-candidate")
        fixture.operator["candidate"] = {**fixture.operator["candidateGl"], "path": str(library)}
        selected = 613
        pixels = bytes((0, 0, 255, 255)) * 2
        reached = True

        def run(effective, launch, raw, **_kwargs):
            report_path = raw / "milestone-report.json"
            config_path = raw / "metal-live-config.json"
            config = original_process._metal_live_config(report_path, effective)
            effect = config.get("effect")
            if effect is None:
                self.assertEqual(config["present_indices"], [1, selected])
            config_path.write_text(json.dumps(config))
            frames = [] if effect else [
                dict(index=index, file=name, width=2, height=1, layout="BGRA8", origin="top_left",
                     caller_rva="0x1234", sha256=sha256_bytes(pixels))
                for index, name in zip((1, selected) if reached else (1,),
                                       (capture.METAL_IMAGES[0], f"frame-{selected}-present.bgra"))
            ]
            for frame in frames:
                (raw / frame["file"]).write_bytes(pixels)
            report = support.clean_metal_report(
                status="initialized", boundary=None, boundary_kind=None, boundary_disposition=None,
                boundary_rva=None, request_sha256=sha256_file(config_path),
                executable_sha256=config["executable_sha256"], library_sha256=config["library_sha256"],
                present_count=selected if reached else 1, presented_frames=frames)
            if effect:
                (raw / capture.DESTINATION_IMAGE).write_bytes(pixels)
                report["destination"] = dict(effect, file=capture.DESTINATION_IMAGE, width=2, height=1,
                                             format=0x8058, samples=1, texture=0, level=0, layout="BGRA8",
                                             native="metal_incremental_resolve_texture", target_backed=False,
                                             origin="lower_left", sha256=sha256_bytes(pixels))
            report_path.write_text(json.dumps(report))
            receipt = acquisition_receipt(effective, launch["display"],
                request_sha256=sha256_file(raw / "request.json"),
                config_sha256=sha256_file(config_path), metal_report_sha256=sha256_file(report_path),
                stopping_reason="complete")
            (raw / "launch-receipt.json").write_text(json.dumps(receipt))
            return receipt

        with self.patched(fixture), mock.patch.object(original_process, "run_metal_live", side_effect=run):
            refused = capture._acquire_direct(fixture.operator, "metal-live", selection={"present_indices": [True]})
            self.assertTrue(refused["request_error"], refused)
            result = capture._acquire_direct(fixture.operator, "metal-live", selection={"present_indices": [1, selected]})
            self.assertTrue(result["ok"], result)
            raw = Path(result["acquisition"])
            image = raw / f"frame-{selected}-present.bgra"
            data, record = capture.verified_frame(image, role="actual")
            self.assertEqual(data, pixels)
            self.assertEqual(record["anchor"], dict(entry="_GfxPresent", caller="0x1234", invocation=613))
            self.assertEqual(record["origin"], "top_left")
            image.write_bytes(b"bad-data")
            self.assertIn("sha256", " ".join(all_problems(capture.verify(raw))))
            image.write_bytes(pixels)
            (raw / "milestone-report.json").write_text("{}")
            self.assertFalse(capture.verify(raw)["operational"]["ok"])
            effect = {"function": "_GfxResolve", "caller_rva": "0xed7926", "occurrence": 1,
                      "resource": "destination", "phase": "after"}
            result = capture._acquire_direct(fixture.operator, "metal-live", selection=effect)
            self.assertTrue(result["ok"], result)
            destination = Path(result["destination"])
            data, record = capture.verified_frame(destination, role="actual")
            self.assertEqual(data, pixels)
            self.assertEqual(record["anchor"], dict(entry="_GfxResolve", caller="0xed7926",
                                                    occurrence=1, resource="destination", phase="after"))
            self.assertEqual(record["origin"], "lower_left")
            destination.unlink()
            self.assertFalse(capture.verify(destination.parent)["ok"])
            reached = False
            missed = capture._acquire_direct(fixture.operator, "metal-live", selection={"present_indices": [1, selected]})
            self.assertEqual(missed["scientific"]["status"], "incomplete")
            self.assertIn("were not retained", " ".join(all_problems(missed)))

    def test_replay_preserved_unselected_swap_does_not_count_as_requested_engine_presentation(self):
        selection = {"present_indices": [1, 2], "intent": "workload"}
        request = {
            "format": 1,
            "executable": {"path": "/pin/eu4", "sha256": "e" * 64},
            "library": {"path": "/pin/lib.dylib", "sha256": "l" * 64},
            "selection": selection,
        }
        retained = "a" * 64
        process = {"architecture": "x86_64", "macos_build": "test",
                   "main_image_matched": True, "image_base": "0x100000000",
                   "sha256": "e" * 64, "library_sha256": "l" * 64}
        continuity = {"width": 2, "height": 1, "samples": 0, "context": "0x1",
                      "draw_framebuffer": 0, "read_framebuffer": 0,
                      "draw_buffer": 0x405, "format": 0x8058,
                      "framebuffer_status": 0x8cd5, "thread": 1}
        def event(sequence, frame, *, selected, image=None, engine=None):
            item = {"sequence": sequence, "frame": frame, "thread": 1,
                    "kind": "NSOpenGLContext.flushBuffer", "side": "before_swap",
                    "forwarded": True, "context": "0x1", "before": continuity,
                    "selected": selected}
            if selected:
                item.update(image=image, engine_present_index=engine, engine_caller_rva="0x1234")
            return item
        observation = {
            "status": "complete", "projection": "complete", "start": "context_activation",
            "thread": 1, "frame_count": 2, "requested_boundary_reached": True,
            "process": process, "request_sha256": retained,
            "context": {"profile": 0x1000, "vendor": "test", "renderer": "test",
                        "version": "test"},
            "submissions": [
                event(0, 0, selected=False),
                event(1, 0, selected=True, image="frame-0-pre.bgra", engine=1),
                event(2, 1, selected=True, image="frame-1-pre.bgra", engine=2),
            ],
            "artifacts": [
                {"path": "frame-0-pre.bgra", "bytes": 8, "sha256": "c" * 64},
                {"path": "frame-1-pre.bgra", "bytes": 8, "sha256": "d" * 64},
            ],
        }
        self.assertEqual(verify_problems(capture._verify_observation, request, observation, retained, []), [])
        for mutate, fragment in (
            (lambda doc: doc["submissions"][0].__setitem__("image", "frame-0-pre.bgra"),
             "unselected presentation retained"),
            (lambda doc: doc.__setitem__("frame_count", 1),
             "observed presentations disagree"),
        ):
            malformed = json.loads(json.dumps(observation))
            mutate(malformed)
            self.assertIn(fragment, " ".join(
                verify_problems(capture._verify_observation, request, malformed, retained, [])))

    def test_duration_does_not_shrink_the_launch_budget_and_infeasible_requests_refuse(self):
        fixture = self.fixture(gl_live=False)
        def use_duration(duration_ms):
            def mutate(directory):
                path = directory / "request.json"
                request = json.loads(path.read_text())
                request["selection"] = {"present_indices": [1, 2],
                                        "intent": "workload",
                                        "duration_ms": duration_ms}
                path.write_text(json.dumps(request))
            return mutate

        result, seen = self.run_acquire(
            fixture, mutate_request=use_duration(1000))
        self.assertEqual(seen["duration"], fixture.operator["limit"])
        self.assertNotIn("capture duration", " ".join(all_problems(result)))

        fixture = self.fixture(gl_live=False)
        fixture.operator["limit"] = 20
        result, seen = self.run_acquire(
            fixture, mutate_request=use_duration(10000))
        self.assertTrue(result["request_error"], result)
        self.assertIsNone(seen.get("duration"))
        self.assertIn("capture duration", " ".join(all_problems(result)))

    def test_native_g_refusal_before_frame_with_real_process_settlement(self):
        fixture = self.fixture(gl_live=True)
        build = support.build("x86_64")
        for native, destination in (
                ("eu4-trace-host", fixture.exe), ("libeu4-gl-capture.dylib", fixture.observer),
                ("libeu4-trace-fixture.dylib", fixture.candidate)):
            if not (build / native).is_file():
                self.skipTest(f"native control is missing {native}")
            shutil.copy2(build / native, destination)
        target = json.loads(fixture.target.read_bytes())
        target["sha256"] = sha256_file(fixture.exe)
        fixture.target.write_text(json.dumps(target))
        for binding in fixture.operator["files"].values():
            binding[1] = sha256_file(Path(binding[0]))
        lease = os.open(os.devnull, os.O_RDONLY)
        self.addCleanup(os.close, lease)
        fixture.mocks.lease.acquire.return_value.__enter__.return_value = (lease, lease)
        owner = original_process.run_capture

        def run(launch, raw, *, executable, library, candidate, **kwargs):
            probe = support.fake_process_run(library, candidate, library)

            def monitor(command, **options):
                pid = int(command[command.index("-p" if "lsof" in command[0] else "--pid") + 1])
                if "lsof" in command[0]:
                    stopped = os.waitid(os.P_PID, pid, os.WSTOPPED | os.WEXITED | os.WNOWAIT)
                    if stopped.si_code == os.CLD_STOPPED:
                        os.kill(pid, signal.SIGCONT)
                return probe(command, **options)

            with mock.patch.object(original_process.process, "run", side_effect=monitor):
                return owner(launch, raw, executable=executable, library=library, candidate=candidate, **kwargs)

        with (mock.patch.dict(os.environ, {"EU4_TRACE_FIXTURE_ACTIVE": "1",
                                          "EU4_TRACE_FIXTURE_REFUSE": "capture"}),
              self.patched(fixture, runner=run)):
            result = capture._acquire_direct(fixture.operator, "gl-live", site="all", selection={"frames": 1})
            self.assertEqual(result["operational"]["process_outcome"], "reconstruction_refused", result)
            self.assertTrue(result["operational"]["ok"], result)
            self.assertTrue(result["operational"]["settled"], result)
            self.assertEqual(result["scientific"]["refusing_site"], "fixture")
            self.assertFalse(result["ok"])
            raw = Path(result["acquisition"])
            self.assertFalse((raw / "frame-0-pre.bgra").exists())
            receipt = raw / "launch-receipt.json"
            original = receipt.read_bytes()
            for mutate in (
                lambda r: r.update(isolated=False),
                lambda r: r.update(loaded=False),
                lambda r: r.update(gl_refusal=False),
                lambda r: r["cleanup"].update(terminated_by_owner=True),
                lambda r: r["cleanup"].update(exit_code=3),
            ):
                changed = json.loads(original)
                mutate(changed)
                receipt.write_text(json.dumps(changed))
                self.assertFalse(capture.verify(raw)["operational"]["ok"], changed)
            receipt.write_bytes(original)
            (raw / "display-restoration.json").write_text(support.restoration_document(False))
            self.assertFalse(capture.verify(raw)["operational"]["ok"])

    def test_gl_live_capture_binds_observer_and_candidate_separately(self):
        fixture = self.fixture(gl_live=True)
        display = fixture.mocks.display.find_display
        record = display.return_value
        inactive = dict(record, valid=False)
        display.side_effect = live_session.find_display
        outputs = [mock.Mock(returncode=0, stdout=json.dumps(sample)) for sample in (inactive, record)]
        with (mock.patch.object(live_session, "_identifier", return_value=record["display_id"]),
              mock.patch.object(live_session, "_run", side_effect=outputs)):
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
        self.assertIn("recovered on its only retry (display_inactive)", result["notice"])
        receipt = json.loads((raw / "display-restoration.json").read_text())
        self.assertEqual([attempt["observed"]["valid"] for attempt in receipt["display_preflight"]], [False, True])
        (raw / "native").mkdir()
        (raw / "artifact-admission.json").write_text(json.dumps({
            "source": {"head": "UNRELATED", "build_association": "verified"}}))
        (raw / "native/request.json").write_text("{}")
        (raw / "native/observation.json").write_text("{}")
        (raw / "milestone-report.json").write_text("{}")
        fresh = capture.verify(raw)
        reopened = capture.verify(raw)
        admission = json.loads((raw.parent / "artifact-admission.json").read_text())
        canonical = raw.resolve()
        expected = {
            "acquisition": str(canonical),
            "source": admission["source"],
            "artifact": {"path": str(snapshot.resolve()), "sha256": sha256_file(snapshot)},
            "request": str((canonical / "request.json").resolve()),
            "observation": str((canonical / "observation.json").resolve()),
            "report": None,
            "receipt": str((canonical / "launch-receipt.json").resolve()),
            "lifecycle": None,
            "restoration": str((canonical / "display-restoration.json").resolve()),
            "submitted_request": str((canonical.parent / "submitted-request.json").resolve()),
            "artifact_admission": str(
                (canonical.parent / "artifact-admission.json").resolve()),
        }
        for summary in (result, fresh, reopened):
            self.assertEqual(summary["references"], expected)
            self.assertEqual(summary["source"], admission["source"])
            self.assertEqual(summary["source"]["build_association"], "unverified")
        self.assertEqual(fresh["references"], reopened["references"])
        fixture.candidate.write_bytes(b"candidate-b")
        self.assertEqual(snapshot.read_bytes(), b"candidate-a")
        problems = verify_problems(capture._verify_admission, raw, effective,
                                   sha256_bytes((raw / "request.json").read_bytes()))
        self.assertFalse(problems)
        for invalid in ({"head": "UNRELATED"}, {"verified": True}):
            with self.subTest(invalid=invalid):
                record = {**admission, "source": {**admission["source"], **invalid}}
                (raw.parent / "artifact-admission.json").write_text(json.dumps(record))
                summary = capture.verify(raw)
                self.assertIsNone(summary["source"])
                self.assertIsNone(summary["references"]["artifact_admission"])

    def test_candidate_inspection_failure_is_operational(self):
        fixture = self.fixture(gl_live=True)
        with self.patched(fixture, runner=AssertionError("process launched")), \
                mock.patch.object(artifacts, "verify_dependencies",
                                  side_effect=artifacts.InspectionError(
                                      "the candidate dependency closure inspection failed: simulated otool")):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        self.assertEqual((result["ok"], result["operational"]["settled"],
                          result.get("request_error")), (False, True, None))
        self.assertIn("simulated otool", " ".join(result["operational"]["problems"]))

    def test_capture_ignores_prepared_scenario_without_operator_binding(self):
        fixture = self.fixture(gl_live=True)
        def forge(directory):
            path = directory / "request.json"
            request = json.loads(path.read_text())
            request["scenario"] = {"arguments": ["--continuelastsave"],
                                   "save_sha256": "b" * 64}
            path.write_text(json.dumps(request))
        result, seen = self.run_acquire(fixture, mutate_request=forge)
        self.assertTrue(result["operational"]["ok"], result)
        self.assertNotIn("scenario", seen["effective"])
        request = json.loads((seen["raw"] / "request.json").read_text())
        self.assertNotIn("scenario", request)
        admission = json.loads((seen["raw"].parent / "artifact-admission.json").read_text())
        self.assertNotIn("scenario", admission)

    def test_original_capture_retains_sanitized_request(self):
        fixture = self.fixture(gl_live=False)
        def forge(directory):
            path = directory / "request.json"
            request = json.loads(path.read_text())
            request["scenario"] = {"arguments": ["--continuelastsave"],
                                   "save_sha256": "b" * 64}
            path.write_text(json.dumps(request))
        forge(fixture.request_dir)
        seen = {}
        def runner(_launch, raw, **kwargs):
            seen["raw"] = Path(raw)
            return {"cleanup": {"started": False, "terminated": True, "reaped": False}}
        with self.patched(fixture, runner=runner):
            capture._acquire(fixture.request_dir, fixture.operator)
        request = json.loads((seen["raw"] / "request.json").read_text())
        self.assertNotIn("scenario", request)

    def test_capture_retains_effective_scenario_in_request_and_receipt(self):
        fixture = self.fixture(gl_live=True)
        fixture.operator["gameArguments"] = ["--continuelastsave"]
        result, seen = self.run_acquire(fixture)
        self.assertTrue(result["operational"]["ok"], result)
        self.assertEqual(seen["effective"]["scenario"],
                         {"arguments": ["--continuelastsave"]})
        request = json.loads((seen["raw"] / "request.json").read_text())
        self.assertEqual(request["scenario"], {"arguments": ["--continuelastsave"]})
        admission = json.loads((seen["raw"].parent / "artifact-admission.json").read_text())
        self.assertEqual(admission["scenario"], {"arguments": ["--continuelastsave"]})

    def test_gl_live_capture_refuses_absent_or_conflicting_bindings(self):
        for mutate, message in (
                (lambda op, f: op.pop("candidateGl"), "reconstructed-GL candidate"),
                (lambda op, f: op.update(modes=["gl"]), "does not authorize gl-live"),
                (lambda op, f: op["candidateGl"].update(path=str(f.observer)),
                 "authorized GL candidate")):
            fixture = self.fixture(gl_live=True)
            refused, _ = self.run_acquire(
                fixture, mutate_operator=lambda op: mutate(op, fixture))
            assert_refused(self, refused, message)
        fixture = self.fixture(gl_live=True)
        gl_lib = support.REPO_ROOT / ".build/x86_64/libeu4-gl-live.dylib"
        if gl_lib.is_file():
            fixture.candidate.write_bytes(gl_lib.read_bytes())
            with self.patched(fixture, runner=AssertionError("process launched")):
                bad_site = capture._acquire_direct(
                    fixture.operator, "gl-live", site="nonexistent_site", selection={"frames": 1})
            self.assertEqual((bad_site["ok"], bad_site["request_error"],
                              bad_site["operational"]["process_outcome"],
                              bad_site["operational"]["settled"]),
                             (False, True, "not_started", True))
            self.assertIn("unknown gl-live site", " ".join(bad_site["operational"]["problems"]))
            fixture.request_dir = fixture.scratch / "bad-site"
            capture.prepare(fixture.request_dir, executable=fixture.exe, library=fixture.candidate,
                            gl_live=True, site="nonexistent_site", frames=1)
            result, seen = self.run_acquire(fixture)
            self.assertEqual((result["request_error"], seen), (True, {}))
            self.assertIn("unknown gl-live site", " ".join(result["operational"]["problems"]))
        fixture = self.fixture(gl_live=True)
        refused, _ = self.run_acquire(fixture, mutate_request=lambda directory: (
            directory / "request.json").write_text(json.dumps(
                {**json.loads((directory / "request.json").read_text()),
                 "library": {"path": str(fixture.candidate), "sha256": "0" * 64}})))
        assert_refused(self, refused, "does not match the submitted")
        fixture = self.fixture(gl_live=True)
        for error in (artifacts.Refused("retained root refused"),
                      PermissionError("retained root denied")):
            with mock.patch.object(artifacts, "retained_root", side_effect=error):
                refused = self.acquire(fixture)
            self.assertEqual((refused["ok"], refused["operational"]["settled"],
                              refused.get("request_error")), (False, True, None))
            self.assertIn(str(error), " ".join(all_problems(refused)))
        fixture = self.fixture(gl_live=True)
        fixture.observer.unlink()
        result = self.acquire(fixture)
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
        _result, seen = self.run_acquire(self.fixture(gl_live=True))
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
        receipt["display"]["origin"] = "-100,0"
        receipt["window_probes"][0]["display"].update(origin_x=-100.0, origin_y=0)
        (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n")
        self.assertTrue(capture.verify(raw)["operational"]["ok"])
        assert_cancelled_restoration(self, raw)

    def test_probe_loop_shutdown_teardown_race_and_live_window_loss_refusal(self):
        from tools import original_process as op
        display = {"id": "7", "main_display_id": "1", "origin": "1728,0", "size": "1920x1200",
                   "pixel_width": 1920, "pixel_height": 1200}
        disp_obs = {"display_id": 7, "main_display_id": 1, "origin_x": 1728, "origin_y": 0,
                    "width": 1920, "height": 1200, "mode_width": 1920, "mode_height": 1200,
                    "pixel_width": 1920, "pixel_height": 1200, "main": False, "hidpi": False, "valid": True}
        ok_sample = {"pid": 99, "ok": True, "window_count": 1, "all_layer_window_count": 1,
                     "display": disp_obs, "checks": {"display": True, "foreground": True,
                     "containment": True, "one_window": True, "geometry": True}}
        gone_sample = {**ok_sample, "ok": False, "window_count": 0, "all_layer_window_count": 0,
                       "checks": {"display": True, "foreground": True, "containment": False,
                                  "one_window": False, "geometry": False}}

        class FakeGame:
            pid = 99
            def __init__(self, exits_on_wait: bool):
                self._rc = None
                self._exits = exits_on_wait
            def poll(self): return self._rc
            def wait(self, timeout=None):
                if self._exits:
                    self._rc = 0
                    return 0
                raise subprocess.TimeoutExpired("eu4", timeout)

        def run_case(*, done_on_second: bool, exits_on_wait: bool):
            calls = iter([ok_sample, gone_sample])
            receipt = {"window_probes": [], "isolated": False, "loaded": True}
            comp_calls = [0]
            def complete(_placed):
                comp_calls[0] += 1
                return done_on_second and comp_calls[0] >= 2
            with mock.patch.object(op.process, "run", side_effect=lambda *a, **k: mock.Mock(
                    stdout=json.dumps(next(calls)))), mock.patch.object(op.time, "sleep"):
                return op._probe_loop(FakeGame(exits_on_wait), ["probe"], receipt,
                                      op.time.monotonic() + 30, lambda: False, [], complete, display), receipt

        (ok, reason), rec = run_case(done_on_second=True, exits_on_wait=False)
        self.assertEqual((ok, reason, len(rec["window_probes"])), (True, "complete", 1))
        (ok, reason), rec = run_case(done_on_second=False, exits_on_wait=True)
        self.assertEqual((ok, reason, len(rec["window_probes"])), (False, "exited", 1))
        with self.assertRaisesRegex(op.LaunchError, "actual game window isolation failed"):
            run_case(done_on_second=False, exits_on_wait=False)
        # T3: steady-state placed probes compact while retaining transitions, latest sample, and failures.
        pre = dict(gone_sample)
        moved = dict(ok_sample, game_window={"window_id": 7, "x": 1756, "y": 27, "width": 1728, "height": 1117})
        steady = [dict(ok_sample, game_window={"window_id": 7, "x": 1755, "y": 27, "width": 1728, "height": 1117},
                       seq=i) for i in range(6)]
        samples = iter([dict(pre, seq=0), dict(pre, seq=1), dict(pre, seq=2), *steady, moved])
        rec_t3 = {"window_probes": [], "isolated": False, "loaded": True}
        seen = [0]
        def done_after_10(_placed):
            seen[0] += 1
            return seen[0] >= 10
        with mock.patch.object(op.process, "run", side_effect=lambda *a, **k: mock.Mock(
                stdout=json.dumps(next(samples)))), mock.patch.object(op.time, "sleep"):
            ok3, reason3 = op._probe_loop(FakeGame(False), ["probe"], rec_t3,
                                          op.time.monotonic() + 30, lambda: False, [], done_after_10, display)
        self.assertEqual((ok3, reason3, rec_t3["window_probe_count"], len(rec_t3["window_probes"])),
                         (True, "complete", 10, 5))
        self.assertEqual([p.get("seq") for p in rec_t3["window_probes"]], [0, 2, 0, 5, None])
        problems: list[str] = []
        op._verify_probe_samples(rec_t3["window_probes"], 99, problems, display)
        self.assertEqual(problems, [])
        # W8-H1: <=12s tail exits as deadline without clipped probes; >12s uses timeout=2 and propagates TimeoutError.
        rec_tail = {"window_probes": [], "isolated": False, "loaded": False}
        with mock.patch.object(op.process, "run", side_effect=AssertionError("clipped")):
            self.assertEqual(op._probe_loop(FakeGame(False), ["probe"], rec_tail, op.time.monotonic() + 10.02,
                             lambda: False, ["lib"], lambda _p: False, display), (False, "deadline"))
        with mock.patch.object(op.process, "run", side_effect=TimeoutError("process exceeded 2s")) as hang:
            with self.assertRaisesRegex(TimeoutError, "process exceeded 2s"):
                op._probe_loop(FakeGame(False), ["probe"], rec_tail, op.time.monotonic() + 30,
                               lambda: False, ["lib"], lambda _p: False, display)
        self.assertEqual(hang.call_args.kwargs["timeout"], 2)

    def test_settings_failure_after_replacement(self):
        for restore_failure in (False, True):
            with self.subTest(restore_failure=restore_failure):
                fixture = self.fixture(gl_live=True)
                with support.settings_readback_failure() as failed:
                    restore = (mock.patch.object(
                        live_session, "restore_settings",
                        side_effect=OSError("restore unavailable"))
                        if restore_failure else contextlib.nullcontext())
                    with restore:
                        result = self.acquire(
                            fixture, runner=lambda *a, **k: self.fail("launch ran"))
                self.assertTrue(failed["path"])
                if not restore_failure:
                    assert_refused(self, result, "readback failed")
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
        self.assertEqual((reopened["ok"], reopened["operational"]),
                         (result["ok"], result["operational"]))
        self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)
        restoration = json.loads(
            (Path(result["acquisition"]) / "display-restoration.json").read_text())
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
                result = self.acquire(fixture, runner=runner)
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
        result = self.acquire(fixture, popen=AssertionError("process launched"))
        assert_refused(self, result, "mode is not supported")
        self.assertIsNone(result["acquisition"])
        self.assertEqual(fixture.primary.read_bytes(), support.SETTINGS_ORIGINAL)

    def test_scientific_constraint_refuses_prepared_metal_before_launch(self):
        fixture = self.fixture(gl_live=True)
        request_dir = support.scratch(self, prefix="metal-prepared-")
        capture.prepare(request_dir, executable=fixture.exe, library=fixture.observer,
                        metal=True, **{"function": "_GfxResolve", "caller_rva": 0xed7926,
                                      "occurrence": 1, "resource": "destination",
                                      "phase": "after"})
        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live",
                side_effect=AssertionError("prepared Metal must not launch")):
            result = capture._acquire(request_dir, {**fixture.operator, "scientificMetal": False})
        assert_refused(self, result, "direct request interface")
        self.assertIn("exploratory question", " ".join(all_problems(result)))
        self.assertTrue(result["request_error"])
        self.assertIsNone(result["acquisition"])
        launched = []
        def launch(*_args, **_kwargs):
            launched.append(True)
            raise RuntimeError("admission reached the launch")
        with self.patched(fixture), mock.patch.object(
                original_process, "run_metal_live", side_effect=launch):
            with self.assertRaisesRegex(RuntimeError, "admission reached the launch"):
                capture._acquire(request_dir, {**fixture.operator, "scientificMetal": True})
        self.assertEqual(launched, [True])

    def test_direct_cleanup_mutation_is_refused_on_fresh_and_reopened_verify(self):
        _result, seen = self.run_acquire(self.fixture(gl_live=True))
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

        with mock.patch.object(original_process, "_verify_identities", side_effect=refuse):
            result = self.acquire(fixture)
        assert_refused(self, result, "executable identity changed")
        self.assertIsNone(result["acquisition"])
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
        self.assertFalse(json.loads(
            (seen["raw"] / "display-restoration.json").read_text())["restored"])

    def test_gl_live_capture_activation_and_failed_verification(self):
        for gl_live in (True, False):
            with self.subTest(gl_live=gl_live):
                fixture = self.fixture(gl_live=gl_live)
                seen = {}

                def refused(command, **options):
                    seen["env"] = options["env"]
                    raise OSError("launch refused")

                with (mock.patch.dict(os.environ, {"SDL_AUDIODRIVER": "coreaudio"}),
                      self.patched(fixture, popen=refused)):
                    result = capture._acquire(fixture.request_dir, fixture.operator)
                    raw = Path(result["acquisition"])
                    cold = capture.verify(raw, current=True)
                environment = seen["env"]
                self.assertEqual(environment["SDL_AUDIODRIVER"], "dummy")
                receipt = json.loads((raw / "launch-receipt.json").read_text())
                self.assertEqual(receipt["audio_driver"], "dummy")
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


def finalize_shadow_retained(observation: dict) -> None:
    """Set self-consistent retained bytes for a synthetic shadow observation."""
    payload = sum(row.get("bytes", 0) for row in observation.get("artifacts", [])
                  if isinstance(row, dict))
    retained = payload
    shadow = observation.get("gl_shadow")
    if not isinstance(shadow, dict):
        return
    limits = shadow.get("limits")
    if not isinstance(limits, dict):
        return
    for _ in range(12):
        observation["retained_bytes"] = retained
        limits["retained_bytes"] = retained
        encoded = (json.dumps(observation) + "\n").encode("utf-8")
        total = payload + len(encoded)
        if total == retained:
            return
        retained = total
    observation["retained_bytes"] = retained
    limits["retained_bytes"] = retained


class ShadowCaptureTests(unittest.TestCase):
    def fixture(self, library_name="libeu4-gl-live.dylib"):
        library = support.build("x86_64") / library_name
        if not library.is_file():
            self.skipTest("x86_64 reconstructed-GL library is not built")
        scratch = build_scratch(self, "capture-shadow-")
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
        candidate.write_bytes(library.read_bytes())
        operator, target, primary, _display, _lease, mocks = support.operator_fixture(
            scratch, {"path": str(exe), "sha256": sha256_file(exe)},
            {"path": str(observer), "sha256": sha256_file(observer)})
        operator.update(workspace=str(workspace),
                        modes=["gl", "gl-live", "gl-shadow", "metal-live"],
                        candidateGl={"path": str(candidate.resolve()),
                                     "root": str(build.resolve()),
                                     "workspace": str(workspace.resolve())})
        request_dir = scratch / "shadow-request"
        capture.prepare(request_dir, executable=exe, library=candidate,
                        gl_shadow=True, duration_ms=1000)
        host = scratch / "eu4-gl-host"
        host.write_bytes(b"host")
        return SimpleNamespace(
            scratch=scratch, evidence=evidence, exe=exe, observer=observer,
            candidate=candidate, operator=operator, target=target,
            request_dir=request_dir, primary=primary, mocks=mocks, host=host)

    @contextlib.contextmanager
    def patched(self, fixture, runner):
        with acquisition_patches(fixture.target, fixture.evidence, fixture.primary,
                                 fixture.mocks,
                                 mock.patch.object(capture, "replay_executable",
                                                   return_value=fixture.host),
                                 mock.patch.object(original_process, "run_capture",
                                                   side_effect=runner)):
            yield

    def records(self, fixture):
        compiled = artifacts.gl_shadow_sites(fixture.candidate)
        live = artifacts.gl_live_sites(fixture.candidate)
        self.assertIsNotNone(compiled)
        self.assertIsNotNone(live)
        self.assertTrue(set(live) <= set(compiled))
        for selector in live:
            self.assertEqual(live[selector][1], compiled[selector]["entry"])
        installed_text = "".join(
            f"{selector} {row['entry']:08x} {row['symbol']}\n"
            for selector, row in compiled.items())
        hooks = "".join(
            f"{selector} {row['wrapper']} {row['entry']:08x} {row['hook']:08x} {row['symbol']}\n"
            for selector, row in compiled.items())
        return compiled, installed_text, hooks

    def site_id(self, compiled, selector):
        return list(compiled).index(selector)

    def invocation(self, compiled, selector, outcome="dispatched", *,
                   parent=0, thread=1, caller="0x1234", comparison=None,
                   delegated=False):
        record = {
            "site": self.site_id(compiled, selector), "parent": parent,
            "thread": thread, "caller_rva": caller, "outcome": outcome,
            "disposition": "delegated" if delegated else "independent",
        }
        if delegated:
            record["parent_owned"] = True
            record["delegated"] = True
        if comparison is not None:
            record["comparison"] = comparison
        return record

    def post_record(self, compiled, selector="present", *, parent=0,
                    thread=1, caller="0x1234"):
        return {
            "site": self.site_id(compiled, selector), "parent": parent,
            "thread": thread, "caller_rva": caller,
        }

    def pixels(self):
        return b"\x00\x00\x00\xff"

    def issue_detail(self, args_types, inputs, expected=None, actual=None, args=None):
        if args is None:
            args = "0x1,0x2,0x3,0x4,0x5,0x6"
            if any(kind == "float" for kind in args_types):
                args = "0x1,0x2,0x3,0x4,0x3fc00000,0x6"
        text = f"args={args};arg_types={','.join(args_types)};inputs={inputs}"
        if expected is not None:
            text += f";expected={expected}"
        if actual is not None:
            text += f";actual={actual}"
        return text

    def report(self, fixture, *, kind="resource_divergence", frame_pixels=None,
               candidate_pixels=None):
        compiled, _installed_text, hooks = self.records(fixture)
        pixels = self.pixels() if frame_pixels is None else frame_pixels
        input_digest = f"4:{sha256_bytes(pixels)}"
        if kind == "frame_divergence":
            selector = "present"
            invocations = [self.invocation(compiled, selector, "dispatch_failed",
                                           comparison="mismatched")]
            post = []
            frame_invocation = 1
            site_presentation = 1
            expected_frame = f"completed frame: frame 1x1 sha256 {sha256_bytes(pixels)}"
            actual_frame = (f"frame 1x1 sha256 {sha256_bytes(candidate_pixels)}"
                            if candidate_pixels is not None
                            else "frame 1x1 sha256 unavailable")
            detail = self.issue_detail(("ptr", "none", "none", "none", "none", "none"),
                                       input_digest, expected_frame, actual_frame)
        else:
            if kind == "missing_producer":
                other, selector = "shader", "set_blend_state"
                outcome = "missing_producer"
                detail = self.issue_detail(
                    ("ptr", "ptr", "none", "none", "none", "none"), input_digest,
                    "state producer: state object created by the reconstructed state producer",
                    "no mapped reconstructed state object")
            elif kind == "missing_implementation":
                other, selector = "shader", "destroy_index_buffer"
                outcome = "unimplemented"
                args = "0x1,0x0,0x0,0x0,0x0,0x0"
                detail = self.issue_detail(
                    ("ptr", "none", "none", "none", "none", "none"),
                    f"8:{sha256_bytes(bytes(8))}", args=args,
                    expected="implementation: reconstructed G function",
                    actual="missing callable boundary for _GfxDestroyIndexBuffer")
            else:
                other, selector = "shader", "create_shader"
                outcome = "dispatch_failed"
                detail = self.issue_detail(
                    ("ptr", "none", "none", "none", "none", "none"), input_digest,
                    "original", "candidate")
            invocations = [self.invocation(compiled, other),
                           self.invocation(compiled, selector, outcome)]
            post = [self.post_record(compiled, "present")]
            frame_invocation = 3
            site_presentation = 0
        reason = {
            "frame_divergence": "completed G frame differs from O",
            "missing_producer": "missing producer state-object creation",
            "missing_implementation": "missing reconstructed implementation",
        }.get(kind, "uploaded texture contents differ")
        report = {
            "installed": hooks,
            "engine_context": "0x2000",
            "invocations": invocations,
            "invocation_truncated": False,
            "outcome": "discrepancy",
            "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                       "elapsed_ms": 500,
                       "retained_bytes": 4 + (4 if candidate_pixels else 0)},
            "issue": {
                "kind": kind, "selector": selector,
                "entry_rva": f"0x{compiled[selector]['entry']:x}",
                "invocation": len(invocations), "parent": 0, "thread": 1,
                "caller_rva": "0x1234", "reason": reason, "detail": detail,
                "site_presentation": site_presentation, "issue_ms": 5,
                "frame": True,
            },
            "frame": {
                "file": "frame-0-pre.bgra", "sha256": sha256_bytes(pixels),
                "width": 1, "height": 1, "layout": "BGRA8",
                "origin": "lower_left",
                "presentation_invocation": frame_invocation,
            },
        }
        if post:
            report["post_issue"] = post
        if candidate_pixels is not None:
            report["frame"]["candidate_file"] = "frame-0-g.bgra"
            report["frame"]["candidate_sha256"] = sha256_bytes(candidate_pixels)
        return report, pixels

    def clean_report(self, fixture):
        compiled, _installed_text, hooks = self.records(fixture)
        invocations = [self.invocation(compiled, "present", comparison="matched"),
                       self.invocation(compiled, "present", comparison="matched")]
        return {
            "installed": hooks,
            "engine_context": "0x2000",
            "invocations": invocations,
            "invocation_truncated": False,
            "outcome": "clean_coverage",
            "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                       "elapsed_ms": 1000, "retained_bytes": 0},
        }

    def incomplete_present_report(self, fixture):
        compiled, _installed_text, hooks = self.records(fixture)
        pixels = self.pixels()
        invocations = [self.invocation(compiled, "present", "dispatch_failed")]
        row = compiled["present"]
        return {
            "installed": hooks,
            "engine_context": "0x2000",
            "invocations": invocations,
            "invocation_truncated": False,
            "outcome": "incomplete",
            "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                       "elapsed_ms": 500, "retained_bytes": 4},
            "issue": {
                "kind": "missing_harness_input", "selector": "present",
                "entry_rva": f"0x{row['entry']:x}", "invocation": 1,
                "parent": 0, "thread": 1, "caller_rva": "0x1234",
                "reason": "shadow presentation readback failed",
                "detail": self.issue_detail(
                    ("ptr", "none", "none", "none", "none", "none"),
                    f"408:{sha256_bytes(bytes(408))}"),
                "site_presentation": 1, "issue_ms": 5, "frame": True,
            },
            "frame": {
                "file": "frame-0-pre.bgra", "sha256": sha256_bytes(pixels),
                "width": 1, "height": 1, "layout": "BGRA8",
                "origin": "lower_left", "presentation_invocation": 1,
            },
        }, pixels

    def presentation_report(self, fixture, comparisons=("matched", "matched")):
        compiled, _installed_text, hooks = self.records(fixture)
        invocations = [self.invocation(compiled, "present", comparison=value)
                       for value in comparisons]
        invocations.append(self.invocation(compiled, "create_shader", "dispatch_failed"))
        post = [self.post_record(compiled, "present")]
        pixel = self.pixels()
        detail = self.issue_detail(
            ("ptr", "none", "none", "none", "none", "none"),
            f"4:{sha256_bytes(pixel)}", "original", "candidate")
        report = {
            "installed": hooks, "engine_context": "0x2000",
            "invocations": invocations, "invocation_truncated": False,
            "outcome": "discrepancy",
            "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                       "elapsed_ms": 500, "retained_bytes": 4},
            "issue": {
                "kind": "resource_divergence", "selector": "create_shader",
                "entry_rva": f"0x{compiled['create_shader']['entry']:x}",
                "invocation": len(invocations), "parent": 0, "thread": 1,
                "caller_rva": "0x1234", "reason": "resource divergence",
                "detail": detail, "site_presentation": len(comparisons),
                "issue_ms": 5, "frame": True,
            },
            "frame": {
                "file": "frame-0-pre.bgra", "sha256": sha256_bytes(pixel),
                "width": 1, "height": 1, "layout": "BGRA8",
                "origin": "lower_left",
                "presentation_invocation": len(invocations) + 1,
            },
            "post_issue": post,
        }
        return report, pixel

    def acquire(self, fixture, *, report, pixels, candidate_pixels=None,
                mutate=None, mutate_receipt=None):
        seen = {}

        def runner(_launch, raw, *, executable, library, candidate=None, **kwargs):
            raw = Path(raw)
            effective = capture.load_request(raw)
            _compiled, installed_text, _hooks = self.records(fixture)
            artifacts_list = []
            if pixels is not None:
                (raw / "frame-0-pre.bgra").write_bytes(pixels)
                artifacts_list.append({"path": "frame-0-pre.bgra", "bytes": len(pixels),
                                       "sha256": sha256_bytes(pixels)})
            if candidate_pixels is not None:
                (raw / "frame-0-g.bgra").write_bytes(candidate_pixels)
                artifacts_list.append({"path": "frame-0-g.bgra", "bytes": len(candidate_pixels),
                                       "sha256": sha256_bytes(candidate_pixels)})
            observation = {
                "status": "complete", "projection": "not_requested",
                "stop": ("shadow_issue" if report.get("issue") else "shadow_duration"),
                "start": "shadow_start", "artifacts": artifacts_list,
                "submissions": [], "lifecycle": [], "frame_count": 0,
                "requested_boundary_reached": True,
                "retained_bytes": sum(row["bytes"] for row in artifacts_list),
                "gl_installation": installed_text, "gl_shadow": report,
            }
            shadow = observation.get("gl_shadow")
            initial_limits = (shadow.get("limits", {}).get("retained_bytes")
                              if isinstance(shadow, dict) else None)
            initial_top = observation.get("retained_bytes")
            if mutate:
                mutate(observation)
            finalize = True
            if isinstance(shadow, dict) and isinstance(shadow.get("limits"), dict):
                if shadow["limits"].get("retained_bytes") != initial_limits or \
                        observation.get("retained_bytes") != initial_top:
                    finalize = False
            seen["raw"] = raw
            seen["effective"] = effective
            return self._write_gl_observation(
                fixture, _launch, raw, observation=observation,
                candidate=candidate,
                loaded_paths=[effective["observer"]["path"],
                              effective["library"]["path"]],
                mutate_receipt=mutate_receipt, finalize_shadow=finalize)
        with self.patched(fixture, runner):
            result = capture._acquire(fixture.request_dir, fixture.operator)
        return result, seen

    def _write_gl_observation(self, fixture, launch, raw, *, observation,
                              candidate=None, loaded_paths=None, pid=51515,
                              mutate_receipt=None, finalize_shadow=True):
        effective = capture.load_request(raw)
        digest = sha256_file(raw / "request.json")
        process = dict(architecture="x86_64", macos_build="test",
                       main_image_matched=True, image_base="0x100000000",
                       sha256=sha256_file(fixture.exe),
                       library_sha256=sha256_file(fixture.observer))
        if candidate:
            process.update(candidate_loaded=True,
                           candidate_library_sha256=sha256_file(candidate))
        observation.update(pid=pid, request_sha256=digest, process=process)
        if finalize_shadow:
            finalize_shadow_retained(observation)
        report = raw / "observation.json"
        report.write_text(json.dumps(observation) + "\n", encoding="utf-8")
        receipt = acquisition_receipt(
            effective, launch["display"], request_sha256=digest, pid=pid,
            observation_sha256=sha256_file(report), loaded_paths=loaded_paths or [])
        if mutate_receipt:
            mutate_receipt(receipt)
        (raw / "launch-receipt.json").write_text(json.dumps(receipt) + "\n",
                                                 encoding="utf-8")
        return receipt

    def test_shadow_request_shape_authorization_and_environment(self):
        fixture = self.fixture()
        request = capture.load_request(fixture.request_dir)
        self.assertEqual((request["mode"], request["site"]),
                         ("gl-shadow", "all"))
        self.assertEqual(request["selection"]["duration_ms"], 1000)
        self.assertIn("max_bytes", request["selection"])
        self.assertNotIn("observer", request)
        with self.assertRaises(capture.CaptureError):
            capture.prepare(fixture.scratch / "bad-site", executable=fixture.exe,
                            library=fixture.candidate, gl_shadow=True, site="present")
        with self.assertRaises(capture.CaptureError):
            capture.prepare(fixture.scratch / "bad-selection", executable=fixture.exe,
                            library=fixture.candidate, gl_shadow=True,
                            present_indices=[1])
        with self.assertRaises(capture.CaptureError):
            capture.prepare(fixture.scratch / "short", executable=fixture.exe,
                            library=fixture.candidate, gl_shadow=True,
                            duration_ms=500)
        with self.assertRaises(ValueError):
            artifacts.gl_live_environment("a" * 64, "present", shadow=True)
        self.assertEqual(artifacts.gl_live_environment("a" * 64, "all", shadow=True),
                         {"EU4_GL_LIVE_EXECUTABLE_SHA256": "a" * 64,
                          "EU4_GL_LIVE_SITE": "all", "EU4_GL_SHADOW": "1"})
        report, pixels = self.report(fixture)
        operator = {**fixture.operator, "modes": ["gl", "gl-live", "metal-live"]}
        with self.patched(fixture, runner=lambda *a, **k: self.fail("launched")):
            refused = capture._acquire(fixture.request_dir, operator)
        self.assertEqual((refused["ok"], refused["request_error"]), (False, True))
        self.assertIn("does not authorize gl-shadow", " ".join(all_problems(refused)))
        result, seen = self.acquire(fixture, report=report, pixels=pixels)
        self.assertTrue(result["ok"], result)
        self.assertEqual(seen["effective"]["mode"], "gl-shadow")
        self.assertEqual(seen["effective"]["site"], "all")
        self.assertEqual(result["shadow"]["outcome"], "discrepancy")
        self.assertEqual(result["shadow"]["issue"]["selector"], "create_shader")
        broken = fixture.scratch / "replacement-only.dylib"
        payload = fixture.candidate.read_bytes()
        name = b"depth_state eu4_gl_shadow_create_depth_stencil_state"
        at = payload.find(name)
        self.assertGreater(at, 0)
        broken.write_bytes(payload[:at] + b"\0" * len(name) + payload[at + len(name):])
        with self.assertRaises((ValueError, artifacts.InspectionError)):
            artifacts.verify_snapshot(broken, mode="gl-shadow", site="all")
        inspection = evidence_tools.inspect_gl_capture(result["acquisition"])
        self.assertEqual(inspection["mode"], "gl-shadow")
        self.assertIn("gl_shadow", inspection["observation"])
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(fixture.evidence)}):
            listing = evidence_tools.inventory(mode="gl-shadow")
        self.assertTrue(any(Path(entry.get("path", "")).name ==
                            Path(result["acquisition"]).parent.name
                            for entry in listing["research"]["entries"]))

    def test_shadow_preflight_rejects_boundary_and_wrapper_tampering(self):
        fixture = self.fixture()
        compiled = artifacts.gl_shadow_sites(fixture.candidate)
        live = artifacts.gl_live_sites(fixture.candidate)
        with mock.patch.object(artifacts, "gl_shadow_sites",
                               return_value={key: value for key, value in compiled.items()
                                             if not key.startswith(("missing_", "uncertain_"))}):
            with self.assertRaisesRegex(ValueError, "authoritative inventory"):
                artifacts.verify_snapshot(fixture.candidate, mode="gl-shadow", site="all")
        tampered = {key: dict(value) for key, value in compiled.items()}
        tampered["present"]["wrapper"] = "eu4_gl_shadow_present_x"
        with mock.patch.object(artifacts, "gl_shadow_sites", return_value=tampered):
            with self.assertRaisesRegex(ValueError, "authoritative registration"):
                artifacts.verify_snapshot(fixture.candidate, mode="gl-shadow", site="all")
        boundary = {key: dict(value) for key, value in compiled.items()}
        boundary["draw_2d_lines"]["hook"] = 0x15ead88
        with mock.patch.object(artifacts, "gl_shadow_sites", return_value=boundary):
            with self.assertRaisesRegex(ValueError, "authoritative registration"):
                artifacts.verify_snapshot(fixture.candidate, mode="gl-shadow", site="all")
        payload = fixture.candidate.read_bytes()
        name = b"present eu4_gl_shadow_present"
        at = payload.find(name)
        self.assertGreater(at, 0)
        replacement = b"present eu4_gl_shadow_draw___"
        self.assertEqual(len(replacement), len(name))
        broken = fixture.scratch / "wrapper-tampered.dylib"
        broken.write_bytes(payload[:at] + replacement + payload[at + len(name):])
        with self.assertRaises((ValueError, artifacts.InspectionError)):
            artifacts.verify_snapshot(broken, mode="gl-shadow", site="all")

    def test_shadow_verification_requires_compiled_inventory_and_consistent_results(self):
        fixture = self.fixture()
        report, pixels = self.report(fixture)
        result, seen = self.acquire(fixture, report=report, pixels=pixels)
        raw = seen["raw"]
        self.assertTrue(result["ok"], result)
        base = json.loads((raw / "observation.json").read_text())

        def mutate_observation(mutate):
            observation = json.loads(json.dumps(base))
            limits = observation["gl_shadow"]["limits"]
            before_limits = limits.get("retained_bytes")
            before_top = observation.get("retained_bytes")
            mutate(observation)
            if limits.get("retained_bytes") == before_limits and \
                    observation.get("retained_bytes") == before_top:
                finalize_shadow_retained(observation)
            (raw / "observation.json").write_text(
                json.dumps(observation) + "\n", encoding="utf-8")
            return capture.verify(raw)

        for mutate, fragment in (
                (lambda obs: obs.update(gl_installation=""),
                 "G installation record"),
                (lambda obs: obs.update(gl_installation="\n".join(
                    obs["gl_installation"].splitlines()[:-1]) + "\n"),
                 "compiled shadow inventory"),
                (lambda obs: obs["gl_shadow"].update(installed="bad\n"),
                 "shadow hook record"),
                (lambda obs: obs["gl_shadow"]["invocations"].pop(),
                 "issue attribution is malformed"),
                (lambda obs: obs["gl_shadow"].update(outcome="clean_coverage"),
                 "shadow issue is present"),
                (lambda obs: obs["gl_shadow"]["limits"].update(retained_bytes=10**12),
                 "retained bytes"),
                (lambda obs: obs["gl_shadow"]["limits"].update(duration_ms=1001),
                 "limits report disagrees"),
                (lambda obs: obs["gl_shadow"]["issue"].update(frame=False),
                 "no completed O frame"),
                (lambda obs: obs["gl_shadow"]["issue"].update(
                    detail="args=0x1,0x2,0x3,0x4,0x5,0x6"),
                 "input or effect evidence"),
                (lambda obs: obs["gl_shadow"]["issue"].update(invocation=4),
                 "issue attribution is malformed"),
                (lambda obs: obs["gl_shadow"]["issue"].update(caller_rva="0x5678"),
                 "contradicts its invocation record"),
                (lambda obs: obs["gl_shadow"]["invocations"][0].update(thread=0),
                 "attribution is malformed"),
                (lambda obs: obs["gl_shadow"]["invocations"][0].update(
                    selector="create_shader"),
                 "unexpected format")):
            verdict = mutate_observation(mutate)
            self.assertFalse(verdict["ok"], verdict)
            self.assertIn(fragment, " ".join(all_problems(verdict)))
        (raw / "observation.json").write_text(json.dumps(base) + "\n", encoding="utf-8")
        (raw / "frame-0-pre.bgra").write_bytes(b"tampered")
        verdict = capture.verify(raw)
        self.assertFalse(verdict["ok"], verdict)
        self.assertIn("frame", " ".join(all_problems(verdict)))

        fixture = self.fixture()
        clean = self.clean_report(fixture)
        result, seen = self.acquire(fixture, report=clean, pixels=None)
        raw = seen["raw"]
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["shadow"]["outcome"], "clean_coverage")
        clean_base = json.loads((raw / "observation.json").read_text())

        def mutate_clean(mutate):
            observation = json.loads(json.dumps(clean_base))
            limits = observation["gl_shadow"]["limits"]
            before_limits = limits.get("retained_bytes")
            before_top = observation.get("retained_bytes")
            mutate(observation)
            if limits.get("retained_bytes") == before_limits and \
                    observation.get("retained_bytes") == before_top:
                finalize_shadow_retained(observation)
            (raw / "observation.json").write_text(
                json.dumps(observation) + "\n", encoding="utf-8")
            return capture.verify(raw)

        for mutate, fragment in (
                (lambda obs: obs["gl_shadow"]["invocations"][0].pop("comparison"),
                 "clean coverage presentation lacks a matching O/G comparison"),
                (lambda obs: obs["gl_shadow"]["invocations"][1].update(
                    comparison="missing"),
                 "clean coverage presentation lacks a matching O/G comparison"),
                (lambda obs: obs["gl_shadow"]["limits"].update(elapsed_ms=500),
                 "clean bounded run"),
                (lambda obs: obs["gl_shadow"].update(post_issue=[
                    self.post_record(self.records(fixture)[0], "present")]),
                 "post-issue shadow coverage is malformed")):
            verdict = mutate_clean(mutate)
            self.assertFalse(verdict["ok"], verdict)
            self.assertIn(fragment, " ".join(all_problems(verdict)))

        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        zero = self.clean_report(fixture)
        zero["invocations"] = [self.invocation(compiled, "shader")]
        result, _ = self.acquire(fixture, report=zero, pixels=None)
        self.assertFalse(result["ok"], result)
        self.assertIn("the clean coverage has no compared presentation",
                      " ".join(all_problems(result)))

        fixture = self.fixture()
        report, pixels = self.report(fixture)
        result, _ = self.acquire(
            fixture, report=report, pixels=pixels,
            mutate=lambda obs: obs["gl_shadow"]["limits"].update(retained_bytes=8))
        self.assertFalse(result["ok"], result)
        self.assertIn("retained bytes", " ".join(all_problems(result)))

        for kind in ("missing_producer", "missing_implementation"):
            fixture = self.fixture()
            report, pixels = self.report(fixture, kind=kind)
            result, _ = self.acquire(fixture, report=report, pixels=pixels)
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["shadow"]["outcome"], "discrepancy")

        fixture = self.fixture()
        report, pixels = self.report(fixture, kind="missing_producer")
        report["invocations"][1]["outcome"] = "preparation_failed"
        result, _ = self.acquire(fixture, report=report, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("issue outcome contradicts its invocation",
                      " ".join(all_problems(result)))

    def test_shadow_frame_discrepancy_native_report_contract(self):
        for candidate_pixels, expected_ok in (
                (b"\x00\x00\x01\xff", True), (b"\x00\x00\x00\xff", False)):
            fixture = self.fixture()
            report, pixels = self.report(
                fixture, kind="frame_divergence", candidate_pixels=candidate_pixels)
            self.assertNotIn("presentation_invocation", report)
            self.assertNotIn("presentation_invocation", report["issue"])
            result, _ = self.acquire(fixture, report=report, pixels=pixels,
                                     candidate_pixels=candidate_pixels)
            self.assertEqual(result["ok"], expected_ok, result)
            if not expected_ok:
                self.assertIn("compares exact", " ".join(all_problems(result)))
        fixture = self.fixture()
        report, pixels = self.report(fixture, kind="frame_divergence")
        del report["frame"]
        result, _ = self.acquire(fixture, report=report, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("the first shadow issue has no completed O frame", " ".join(all_problems(result)))

    def test_shadow_acquisition_rejects_unrelated_or_ambiguous_presentations(self):
        fixture = self.fixture()
        report, pixels = self.presentation_report(fixture)
        result, _ = self.acquire(fixture, report=report, pixels=pixels)
        self.assertTrue(result["ok"], result)

        def acquire_mutated(mutate):
            item, image = self.presentation_report(fixture)
            mutate(item)
            return self.acquire(fixture, report=item, pixels=image)[0]

        result = acquire_mutated(lambda item: item["invocations"][0].update(
            comparison="missing"))
        self.assertFalse(result["ok"], result)
        self.assertIn("presentation before the first issue lacks its matching comparison",
                      " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["invocations"][1].update(
            comparison="mismatched"))
        self.assertFalse(result["ok"], result)
        self.assertIn("presentation before the first issue lacks its matching comparison",
                      " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["frame"].update(
            presentation_invocation=3))
        self.assertFalse(result["ok"], result)
        self.assertIn("does not name a present invocation", " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["post_issue"].append(
            self.post_record(self.records(fixture)[0], "present")))
        self.assertFalse(result["ok"], result)
        self.assertIn("next completed presentation", " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["frame"].update(
            presentation_invocation=1))
        self.assertFalse(result["ok"], result)
        self.assertIn("not the issue invocation", " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["frame"].update(
            presentation_invocation=0))
        self.assertFalse(result["ok"], result)
        self.assertIn("no authoritative presentation identity", " ".join(all_problems(result)))
        result = acquire_mutated(lambda item: item["issue"].update(
            site_presentation=99))
        self.assertFalse(result["ok"], result)
        self.assertIn("issue presentation count disagrees", " ".join(all_problems(result)))

    def test_shadow_verifier_rejects_broken_prefix_and_unsupported_work(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        report, pixels = self.report(fixture)

        def acquire_report(mutate_report=None, mutate_observation=None):
            item, image = self.report(fixture)
            if mutate_report:
                mutate_report(item)
            result, _ = self.acquire(
                fixture, report=item, pixels=image, mutate=mutate_observation)
            return result

        def failed_prefix(item):
            item["invocations"][0]["outcome"] = "dispatch_failed"

        result = acquire_report(failed_prefix)
        self.assertFalse(result["ok"], result)
        self.assertIn("pre-issue top-level invocation did not complete successfully",
                      " ".join(all_problems(result)))

        def trailing_nested(item):
            item["invocations"].append(self.invocation(compiled, "shader"))
            item["frame"]["presentation_invocation"] = 4

        result = acquire_report(trailing_nested)
        self.assertFalse(result["ok"], result)
        self.assertIn("does not end the invocation prefix",
                      " ".join(all_problems(result)))

        def deleted_startup(item):
            item["invocations"].pop(0)

        result = acquire_report(deleted_startup)
        self.assertFalse(result["ok"], result)
        self.assertIn("issue attribution is malformed", " ".join(all_problems(result)))

        def self_parent(item):
            item["invocations"][0]["parent"] = 1

        result = acquire_report(self_parent)
        self.assertFalse(result["ok"], result)
        self.assertIn("attribution is malformed", " ".join(all_problems(result)))

        def nested_parent_report(mutate):
            pixel = self.pixels()
            invocations = [
                self.invocation(compiled, "shader"),
                self.invocation(compiled, "begin_scene"),
                self.invocation(compiled, "set_blend_state", "nested", parent=2,
                                delegated=True),
                self.invocation(compiled, "create_shader", "dispatch_failed"),
            ]
            post = [self.post_record(compiled, "present")]
            detail = self.issue_detail(
                ("ptr", "none", "none", "none", "none", "none"),
                f"4:{sha256_bytes(pixel)}", "original", "candidate")
            item = {
                "installed": self.records(fixture)[2],
                "engine_context": "0x2000",
                "invocations": invocations, "invocation_truncated": False,
                "outcome": "discrepancy",
                "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                           "elapsed_ms": 500, "retained_bytes": 4},
                "issue": {"kind": "resource_divergence", "selector": "create_shader",
                          "entry_rva": f"0x{compiled['create_shader']['entry']:x}",
                          "invocation": 4, "parent": 0, "thread": 1,
                          "caller_rva": "0x1234", "reason": "resource divergence",
                          "detail": detail, "site_presentation": 0,
                          "issue_ms": 5, "frame": True},
                "frame": {"file": "frame-0-pre.bgra", "sha256": sha256_bytes(pixel),
                          "width": 1, "height": 1, "layout": "BGRA8",
                          "origin": "lower_left", "presentation_invocation": 5},
                "post_issue": post,
            }
            mutate(item)
            return item, pixel

        valid_nested, nested_pixels = nested_parent_report(lambda _item: None)
        result, _ = self.acquire(fixture, report=valid_nested, pixels=nested_pixels)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["shadow"]["sites"]["set_blend_state"]["delegated"], 1)

        other_thread, pixels = nested_parent_report(
            lambda item: item["invocations"][2].update(thread=2))
        result, _ = self.acquire(fixture, report=other_thread, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("active same-thread parent", " ".join(all_problems(result)))

        undelegated, pixels = nested_parent_report(
            lambda item: item["invocations"][2].update(
                disposition="independent", parent_owned=False, delegated=False))
        result, _ = self.acquire(fixture, report=undelegated, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("not explicitly parent-owned", " ".join(all_problems(result)))

        completed_parent, pixels = nested_parent_report(
            lambda item: (
                item["invocations"][0].update(site=self.site_id(compiled, "begin_scene")),
                item["invocations"][1].update(site=self.site_id(compiled, "shader")),
                item["invocations"][2].update(parent=1)))
        result, _ = self.acquire(fixture, report=completed_parent, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("parent is not the active call", " ".join(all_problems(result)))

        def unsupported_submission(observation):
            observation["submissions"].append({
                "sequence": 0, "kind": "glEnd", "caller_rva": "0x12edafb",
                "context": "0x3000", "forwarded": True, "thread": 1,
                "invocation": 0,
                "startup_unobserved": "immediate_mode_unrepresented",
                "startup_path": "sdl_gl_splash",
            })

        result = acquire_report(mutate_observation=unsupported_submission)
        self.assertTrue(result["ok"], result)

        def arbitrary_startup(observation):
            observation["submissions"].append({
                "sequence": 0, "kind": "glEnd", "caller_rva": "0xdeadbeef",
                "context": "0x3000", "forwarded": True, "thread": 1,
                "invocation": 0,
                "startup_unobserved": "immediate_mode_unrepresented",
                "startup_path": "sdl_gl_splash",
            })

        result = acquire_report(mutate_observation=arbitrary_startup)
        self.assertFalse(result["ok"], result)
        self.assertIn("no documented startup path", " ".join(all_problems(result)))

        def same_context_startup(observation):
            observation["submissions"].append({
                "sequence": 0, "kind": "glEnd", "caller_rva": "0x12edafb",
                "context": "0x2000", "forwarded": True, "thread": 1,
                "invocation": 0,
                "startup_unobserved": "immediate_mode_unrepresented",
                "startup_path": "sdl_gl_splash",
            })

        result = acquire_report(mutate_observation=same_context_startup)
        self.assertFalse(result["ok"], result)
        self.assertIn("startup effect is bound to the engine context",
                      " ".join(all_problems(result)))

        def consequential_unsupported(observation):
            observation["submissions"].append({
                "sequence": 0, "kind": "glDrawArrays", "caller_rva": "0x1234",
                "context": "0x2000", "forwarded": True, "thread": 1,
                "invocation": 1, "unsupported": "raw_draw",
            })

        result = acquire_report(mutate_observation=consequential_unsupported)
        self.assertFalse(result["ok"], result)
        self.assertIn("unsupported O work", " ".join(all_problems(result)))

    def test_shadow_verifier_binds_frame_effects_and_incomplete_readback(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        candidate = b"\x00\x00\x01\xff"
        report, pixels = self.report(
            fixture, kind="frame_divergence", candidate_pixels=candidate)
        result, _ = self.acquire(fixture, report=report, pixels=pixels,
                                 candidate_pixels=candidate)
        self.assertTrue(result["ok"], result)

        def frame_detail(item):
            return item["issue"]["detail"]

        def inputs_none(item):
            detail = frame_detail(item)
            start = detail.index(";inputs=") + len(";inputs=")
            end = detail.index(";expected=", start)
            item["issue"]["detail"] = detail[:start] + "none" + detail[end:]

        result, _ = self.acquire(fixture, report=json.loads(json.dumps(report)),
                                 pixels=pixels, candidate_pixels=candidate,
                                 mutate=lambda _obs: None)
        # The unmodified fixture remains accepted; the next case removes input evidence.
        self.assertTrue(result["ok"], result)
        mutated = json.loads(json.dumps(report))
        inputs_none(mutated)
        result, _ = self.acquire(fixture, report=mutated, pixels=pixels,
                                 candidate_pixels=candidate)
        self.assertFalse(result["ok"], result)
        self.assertIn("no retained input evidence", " ".join(all_problems(result)))

        mutated = json.loads(json.dumps(report))
        detail = frame_detail(mutated)
        start = detail.index(";expected=") + len(";expected=")
        end = detail.index(";actual=", start)
        mutated["issue"]["detail"] = (detail[:start] + "original" + detail[end:])
        result, _ = self.acquire(fixture, report=mutated, pixels=pixels,
                                 candidate_pixels=candidate)
        self.assertFalse(result["ok"], result)
        self.assertIn("does not use its verified frame records",
                      " ".join(all_problems(result)))

        fixture = self.fixture()
        incomplete, incomplete_pixels = self.incomplete_present_report(fixture)
        result, _ = self.acquire(fixture, report=incomplete, pixels=incomplete_pixels)
        self.assertTrue(result["operational"]["ok"], result)
        self.assertIn("shadow acquisition outcome is incomplete",
                      " ".join(result["scientific"]["problems"]))
        self.assertNotIn("does not correspond", " ".join(all_problems(result)))

    def test_shadow_boundary_inventory_derives_types_from_declarations(self):
        header = (
            '#define EU4_GL_LIVE_SITES(X) \\\n'
            '    X(types, TYPES, 0x1, 0x1, "types", p, p, void, live, shadow, '
            '(void *uint_name, int float_name, unsigned double_name, GLboolean int_flag, '
            'bool uint_flag, GLenum short_mode), '
            '(uint_name, float_name, double_name, int_flag, uint_flag, short_mode))\n'
            '#define EU4_GL_OPTIONAL_SITES(X) \\\n'
            '    X(boundary, BOUNDARY, 0x2, 0x2, "boundary", p, p, body, wrapper, '
            '(const void *const *uint_buffers, double float_gain, std::int64_t int_count, '
            'GLint size_point, GLuint uint_size, _Bool ok), (), '
            'EU4_BOUNDARY_SPANS(EU4_BOUNDARY_HEADER(0, 8)))\n'
            '#define EU4_GL_SHADOW_UNCERTAIN_SITES(X) \\\n'
            '    X(uncertain, UNCERTAIN, 0x3, 0x3, "uncertain", p, wrapper)\n'
        )
        with mock.patch.object(Path, "read_text", return_value=header):
            artifacts.gl_live_registration_inventory.cache_clear()
            try:
                inventory = artifacts.gl_live_registration_inventory()
            finally:
                artifacts.gl_live_registration_inventory.cache_clear()
        self.assertEqual(
            inventory["live"]["types"]["arguments"],
            ["ptr", "signed", "unsigned", "unsigned", "unsigned", "unsigned"])
        self.assertEqual(
            inventory["boundaries"]["boundary"]["arguments"],
            ["ptr", "float", "signed", "signed", "unsigned", "unsigned"])
        for invalid, message in (
                (header.replace("GLuint uint_size", "NSUInteger uint_size"), "unsupported"),
                (header.replace("EU4_BOUNDARY_HEADER(0, 8)",
                                "EU4_BOUNDARY_HEADER(x, 8)"), "span")):
            with mock.patch.object(Path, "read_text", return_value=invalid):
                artifacts.gl_live_registration_inventory.cache_clear()
                try:
                    with self.assertRaisesRegex(artifacts.InspectionError, message):
                        artifacts.gl_live_registration_inventory()
                finally:
                    artifacts.gl_live_registration_inventory.cache_clear()

    def test_shadow_verifier_preserves_typed_missing_boundary_inputs(self):
        fixture = self.fixture()
        compiled, _installed_text, hooks = self.records(fixture)

        def boundary_report(selector, *, arg_types, args, inputs):
            invocations = [
                self.invocation(compiled, "shader"),
                self.invocation(compiled, selector, "unimplemented"),
            ]
            post = [self.post_record(compiled, "present")]
            pixels = self.pixels()
            symbol = compiled[selector]["symbol"]
            detail = (f"args={args};arg_types={arg_types};inputs={inputs};"
                      "expected=implementation: reconstructed G function;"
                      f"actual=missing callable boundary for {symbol}")
            report = {
                "installed": hooks, "engine_context": "0x2000",
                "invocations": invocations, "invocation_truncated": False,
                "outcome": "discrepancy",
                "limits": {"duration_ms": 1000, "max_bytes": 256 * 2**20,
                           "elapsed_ms": 500, "retained_bytes": 4},
                "issue": {
                    "kind": "missing_implementation", "selector": selector,
                    "entry_rva": f"0x{compiled[selector]['entry']:x}",
                    "invocation": 2, "parent": 0, "thread": 1,
                    "caller_rva": "0x1234",
                    "reason": "missing reconstructed implementation",
                    "detail": detail, "site_presentation": 0, "issue_ms": 5,
                    "frame": True,
                },
                "frame": {
                    "file": "frame-0-pre.bgra", "sha256": sha256_bytes(pixels),
                    "width": 1, "height": 1, "layout": "BGRA8",
                    "origin": "lower_left", "presentation_invocation": 3,
                },
                "post_issue": post,
            }
            return report, pixels

        line_args = "0x1,0x5,0x2,0x3,0x3fc00000,0x0"
        line_input = f"16:{sha256_bytes(bytes(16))},40:{sha256_bytes(bytes(40))}"
        def acquire_boundary(report, pixels):
            return self.acquire(fixture, report=report, pixels=pixels)

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args=line_args, inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertTrue(result["ok"], result)

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args=line_args, inputs=f"1:{sha256_bytes(b'x')}")
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks its complete typed input evidence",
                      " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,unsigned,none",
            args=line_args, inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("argument types disagree with its ABI", " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args=line_args, inputs="none")
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks its complete typed input evidence",
                      " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args=line_args, inputs=f"0:{sha256_bytes(b'')}")
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks its complete typed input evidence",
                      " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args="0x1,0x100000005,0x2,0x3,0x3fc00000,0x0", inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("argument widths or unused slots disagree with its ABI",
                      " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args="0x1,0x5,0x2,0x3,0x3fc00000,0x1", inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("argument widths or unused slots disagree with its ABI",
                      " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,long,none",
            args=line_args, inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks input or effect evidence", " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args="0x1,0x5,0x2,0x3,0x100000000,0x0", inputs=line_input)
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks input or effect evidence", " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "draw_2d_lines", arg_types="ptr,signed,ptr,ptr,float,none",
            args=line_args, inputs=line_input)
        report["invocations"][-1] = self.invocation(
            compiled, "draw", "unimplemented")
        report["issue"].update(
            selector="draw",
            entry_rva=f"0x{compiled['draw']['entry']:x}",
            detail=(report["issue"]["detail"].replace(
                "missing callable boundary for _GfxDraw2dLines",
                "missing callable boundary for _GfxDraw")))
        result, _ = acquire_boundary(report, pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("no callable missing boundary", " ".join(all_problems(result)))

        report, pixels = boundary_report(
            "destroy_index_buffer", arg_types="ptr,none,none,none,none,none",
            args="0x1,0x0,0x0,0x0,0x0,0x0",
            inputs=f"8:{sha256_bytes(bytes(8))}")
        result, _ = acquire_boundary(report, pixels)
        self.assertTrue(result["ok"], result)

    def test_shadow_compacted_frames_account_for_every_invocation(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        report = self.clean_report(fixture)
        report["invocations"][0]["id"] = 3
        report["invocations"][1]["id"] = 5
        counters = {"site": self.site_id(compiled, "draw"), "reached": 3,
                    "nested": 0, "first_invocation": 1, "first_thread": 1,
                    "first_caller_rva": "0x1234", "first_parent": 0}
        report["compacted"] = {"count": 3, "sites": [counters]}
        result, _ = self.acquire(fixture, report=report, pixels=None)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["shadow"]["sites"]["draw"]["dispatched"], 3)
        self.assertEqual(result["shadow"]["sites"]["draw"]["first_invocation"], 1)
        counters["reached"] = 2
        result, _ = self.acquire(fixture, report=report, pixels=None)
        self.assertFalse(result["ok"], result)
        self.assertIn("do not account for the missing invocations",
                      " ".join(all_problems(result)))

    def test_shadow_admits_a_library_that_implements_an_optional_site(self):
        fixture = self.fixture("libeu4-gl-live-control.dylib")
        self.assertIn("draw_2d_lines", artifacts.gl_live_sites(fixture.candidate))
        report = self.clean_report(fixture)
        result, seen = self.acquire(fixture, report=report, pixels=None)
        self.assertTrue(result["ok"], result)
        # An entry the rows do not name is still refused.
        live = {**artifacts.gl_live_sites(fixture.candidate), "set_scissor": ("other", 1)}
        with mock.patch.object(artifacts, "gl_live_sites", return_value=live):
            self.assertIn("compiled replacement inventory", " ".join(
                all_problems(capture.verify(seen["raw"]))))

    def test_shadow_verified_coverage_and_owned_effects(self):
        fixture = self.fixture()
        report = self.clean_report(fixture)
        owned = {"sequence": 0, "kind": "glDrawArrays", "thread": 1,
                 "context": "0x2000", "invocation": 1, "forwarded": True}
        result, _ = self.acquire(
            fixture, report=report, pixels=None,
            mutate=lambda obs: obs["submissions"].append(owned))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["shadow"]["presentations"],
                         {"observed": 2, "compared": 2, "matched": 2,
                          "mismatched": 0, "missing": 0,
                          "observed_invocations": [1, 2]})
        self.assertEqual(result["shadow"]["sites"]["present"]["reached"], 2)
        self.assertEqual(result["shadow"]["sites"]["present"]["dispatched"], 2)

        unowned = dict(owned, invocation=0)
        result, _ = self.acquire(
            fixture, report=report, pixels=None,
            mutate=lambda obs: obs["submissions"].append(unowned))
        self.assertFalse(result["ok"], result)
        self.assertIn("unowned pre-issue O effect", " ".join(all_problems(result)))

        lifecycle = {"before_submission": 0, "order": 0, "kind": "buffer",
                     "name": 1, "action": "storage", "thread": 1,
                     "context": "0x2000", "invocation": 0, "resolved": True}
        result, _ = self.acquire(
            fixture, report=report, pixels=None,
            mutate=lambda obs: obs["lifecycle"].append(lifecycle))
        self.assertFalse(result["ok"], result)
        self.assertIn("unowned pre-issue O effect", " ".join(all_problems(result)))

    def test_shadow_truncated_receipt_is_retained(self):
        fixture = self.fixture()
        report = self.clean_report(fixture)

        def truncate(observation):
            observation["status"] = "incomplete"
            observation["reason"] = "byte_limit"
            observation["gl_shadow"]["outcome"] = "incomplete"
            observation["gl_shadow"]["receipt_truncated"] = True

        result, _ = self.acquire(fixture, report=report, pixels=None,
                                 mutate=truncate)
        self.assertFalse(result["ok"], result)
        self.assertTrue(result["operational"]["ok"], result)
        self.assertIn("shadow receipt was truncated by its byte limit",
                      " ".join(all_problems(result)))

    def test_shadow_appkit_independent_startup_context(self):
        fixture = self.fixture()
        report = self.clean_report(fixture)

        def appkit(image):
            return {"before_submission": 0, "order": 0, "kind": "texture",
                    "name": 1, "action": "delete", "thread": 1,
                    "context": "0x3000", "invocation": 0, "resolved": False,
                    "startup_path": "appkit_independent_context",
                    "startup_image": image}

        result, _ = self.acquire(
            fixture, report=report, pixels=None,
            mutate=lambda obs: obs["lifecycle"].append(
                appkit("/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit")))
        self.assertTrue(result["ok"], result)
        result, _ = self.acquire(
            fixture, report=report, pixels=None,
            mutate=lambda obs: obs["lifecycle"].append(
                appkit("/Library/NotAppKit/Image")))
        self.assertFalse(result["ok"], result)
        self.assertIn("no documented startup path", " ".join(all_problems(result)))

    def test_shadow_clear_effect_divergence_stops_overwritten_work(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)

        def effect(role, context, color, order):
            return {
                "role": role, "kind": "clear", "invocation": 1, "thread": 1,
                "context": context, "order": order, "occurrence": 0,
                "operation": {"kind": "clear", "mask": 0x4000, "color": color,
                              "depth": 1.0, "stencil": 0,
                              "state": {"scissor": False}},
                "target": {"width": 1, "height": 1, "format": 0x8058,
                           "samples": 1, "default_drawable": True},
            }

        def effects(different):
            def mutate(observation):
                shadow = observation["gl_shadow"]
                shadow["invocations"][0] = self.invocation(compiled, "clear")
                shadow["effects"] = [
                    effect("O", "0x2000", [0, 0, 0, 1], 0),
                    effect("G", "0x3000", [1, 0, 0, 1] if different else [0, 0, 0, 1], 1),
                ]
            return mutate

        report, pixels = self.report(fixture)
        result, _ = self.acquire(fixture, report=report, pixels=pixels,
                                 mutate=effects(False))
        self.assertTrue(result["ok"], result)
        result, _ = self.acquire(fixture, report=report, pixels=pixels,
                                 mutate=effects(True))
        self.assertFalse(result["ok"], result)
        self.assertIn("clear or transfer operation differs between O and G",
                      " ".join(all_problems(result)))

    def test_shadow_render_target_contract_evidence(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        base, pixels = self.report(fixture)
        args = "0x1,0x4,0x4,0x1908,0x1,0x1"
        arg_types = "ptr,unsigned,unsigned,unsigned,unsigned,unsigned"
        input_bytes = b"".join(value.to_bytes(4, "little")
                               for value in (4, 4, 0x1908, 1, 1))
        inputs = f"20:{sha256_bytes(input_bytes)}"
        good = (f"args={args};arg_types={arg_types};inputs={inputs};"
                "contract=create_render_target_texture;"
                "expected=render-target header: field=width original=4;"
                "actual=candidate=5")

        def with_detail(detail):
            def mutate(observation):
                shadow = observation["gl_shadow"]
                shadow["invocations"][1] = self.invocation(
                    compiled, "create_render_target_texture", "dispatch_failed")
                shadow["issue"].update(
                    selector="create_render_target_texture",
                    entry_rva=f"0x{compiled['create_render_target_texture']['entry']:x}",
                    detail=detail)
            return mutate

        result, _ = self.acquire(fixture, report=base, pixels=pixels,
                                 mutate=with_detail(good))
        self.assertTrue(result["ok"], result)
        for detail, message in (
                (good.replace(inputs, f"1:{sha256_bytes(b'x')}"),
                 "lacks its named input snapshot"),
                (good.replace("candidate=5", "candidate=4"),
                 "identical placeholder effects"),
                (good.replace("render-target header: field=width original=4", "original"),
                 "does not use its contract projection")):
            result, _ = self.acquire(fixture, report=base, pixels=pixels,
                                     mutate=with_detail(detail))
            self.assertFalse(result["ok"], result)
            self.assertIn(message, " ".join(all_problems(result)))

    def test_shadow_upload_contract_evidence(self):
        fixture = self.fixture()
        compiled, _installed_text, _hooks = self.records(fixture)
        base, pixels = self.report(fixture)
        inputs = (f"80:{sha256_bytes(bytes(80))},12:{sha256_bytes(bytes(12))},"
                  f"408:{sha256_bytes(bytes(408))}")
        detail = ("args=0x1,0x2,0x3,0x5,0x0,0x0;"
                  "arg_types=ptr,ptr,ptr,signed,unsigned,signed;"
                  f"inputs={inputs};contract=update_vertex_buffer;"
                  "byte_count=80;effective_count=5;stride=16;"
                  "expected=uploaded vertex buffer contents differ at byte 0;"
                  "actual=candidate byte 0x01")

        def mutate(observation):
            shadow = observation["gl_shadow"]
            shadow["invocations"][1] = self.invocation(
                compiled, "update_vertex_buffer", "dispatch_failed")
            shadow["issue"].update(
                selector="update_vertex_buffer",
                entry_rva=f"0x{compiled['update_vertex_buffer']['entry']:x}",
                detail=detail)

        result, _ = self.acquire(fixture, report=base, pixels=pixels, mutate=mutate)
        self.assertTrue(result["ok"], result)

        def mutate_short(observation):
            mutate(observation)
            observation["gl_shadow"]["issue"]["detail"] = detail.replace(
                f"80:{sha256_bytes(bytes(80))}", f"1:{sha256_bytes(b'x')}")

        result, _ = self.acquire(fixture, report=base, pixels=pixels,
                                 mutate=mutate_short)
        self.assertFalse(result["ok"], result)
        self.assertIn("lacks its named input snapshot", " ".join(all_problems(result)))

    def test_shadow_request_byte_and_session_bounds(self):
        fixture = self.fixture()
        small = SimpleNamespace(**vars(fixture))
        small.request_dir = fixture.scratch / "shadow-small"
        capture.prepare(small.request_dir, executable=fixture.exe,
                        library=fixture.candidate, gl_shadow=True,
                        duration_ms=1000, max_bytes=4)
        report, pixels = self.report(small)
        report["limits"]["max_bytes"] = 4
        result, _ = self.acquire(small, report=report, pixels=pixels)
        self.assertFalse(result["ok"], result)
        self.assertIn("exceed the requested byte limit", " ".join(all_problems(result)))

        timed = SimpleNamespace(**vars(fixture))
        timed.request_dir = fixture.scratch / "shadow-timed"
        capture.prepare(timed.request_dir, executable=fixture.exe,
                        library=fixture.candidate, gl_shadow=True,
                        duration_ms=5000)
        operator = {**fixture.operator, "deadline": time.time() + 16,
                    "limit": 120}
        with self.patched(timed, runner=lambda *a, **k: self.fail("launched")):
            result = capture._acquire(timed.request_dir, operator)
        self.assertFalse(result["ok"], result)
        self.assertIn("remaining session budget", " ".join(all_problems(result)))

    def test_shadow_request_native_identity_receipt(self):
        fixture = self.fixture()
        report, pixels = self.report(fixture)
        result, _ = self.acquire(fixture, report=report, pixels=pixels,
                                 mutate_receipt=lambda receipt: receipt.update(mode="gl-live"))
        self.assertFalse(result["ok"], result)
        self.assertIn("launch receipt mode", " ".join(all_problems(result)))


class PreparedReferenceResolverTests(unittest.TestCase):
    def fixture(self):
        root = support.scratch(self, prefix="prepared-resolver-").resolve()
        workspace = (root / "candidate").resolve()
        workspace.mkdir()
        evidence = (root / "evidence").resolve()
        research = (evidence / "research").resolve()
        research.mkdir(parents=True)
        observation = research / "observation"
        workspace_assoc = support.prepared_association(
            workspace / "programs", observation, shared=True).resolve()
        research_assoc = support.prepared_association(
            research / "programs", observation, shared=True).resolve()
        protected = support.prepared_association(
            evidence / "original/association", observation, shared=True).resolve()
        external = support.prepared_association(
            workspace / "external-association", root / "outside-observation",
            shared=True).resolve()
        exe, library = root / "eu4", workspace / "lib.dylib"
        exe.write_bytes(b"exe")
        library.write_bytes(b"lib")
        return SimpleNamespace(root=root, workspace=workspace, evidence=evidence,
                               research=research, workspace_assoc=workspace_assoc,
                               research_assoc=research_assoc, protected=protected,
                               external=external, exe=exe, library=library)

    def test_root_resolution_and_preparation_preserve_selected_root(self):
        f = self.fixture()
        valid = (
            ("programs", f.workspace_assoc),
            (str(f.workspace_assoc), f.workspace_assoc),
            ("evidence:programs", f.research_assoc),
            (str(f.research_assoc), f.research_assoc),
        )
        for reference, expected in valid:
            with self.subTest(reference=str(reference)):
                self.assertEqual(
                    capture.authorized_prepared_root(reference, f.workspace, f.evidence),
                    (expected, f.research))
                out = f.root / f"out-{len(list(f.root.glob('out-*')))}"
                with mock.patch.object(Path, "cwd", return_value=f.workspace), \
                        mock.patch.object(artifacts, "evidence_root", return_value=f.evidence):
                    request = capture.prepare(
                        out, executable=f.exe, library=f.library, metal=True,
                        prepared_programs=reference)
                self.assertEqual(request["prepared_programs"]["directory"], str(expected))
                self.assertTrue((out / "request.json").is_file())

    def test_symlink_crossings_traversal_and_protected_tree_are_refused(self):
        f = self.fixture()
        (f.workspace / "link").symlink_to(f.workspace_assoc, target_is_directory=True)
        (f.research / "link").symlink_to(f.research_assoc, target_is_directory=True)
        (f.workspace / "to_research").symlink_to(f.research, target_is_directory=True)
        (f.research / "to_workspace").symlink_to(f.workspace, target_is_directory=True)
        refused = (
            "link", str(f.workspace / "link"),
            "to_research/programs",
            "evidence:link", str(f.research / "link"),
            "evidence:to_workspace/programs",
            "evidence:", "evidence:/absolute", "evidence:../outside",
            "~eu4_missing_account_99124/work", "evidence:bad\0path",
            "../outside", str(f.workspace / "x" / ".." / "programs"),
            str(f.protected), "evidence:../original/association",
        )
        for index, reference in enumerate(refused):
            with self.subTest(reference=str(reference)):
                with self.assertRaises(capture.CaptureRequestError):
                    capture.authorized_prepared_root(reference, f.workspace, f.evidence)
                out = f.root / f"refused-{index}"
                with mock.patch.object(Path, "cwd", return_value=f.workspace), \
                        mock.patch.object(artifacts, "evidence_root", return_value=f.evidence):
                    with self.assertRaises(capture.CaptureError):
                        capture.prepare(out, executable=f.exe, library=f.library,
                                        metal=True, prepared_programs=reference)
                self.assertFalse(out.exists())
        out = f.root / "prepare-outside"
        with mock.patch.object(Path, "cwd", return_value=f.workspace), \
                mock.patch.object(artifacts, "evidence_root", return_value=f.evidence):
            with self.assertRaisesRegex(capture.CaptureError, "not retained evidence"):
                capture.prepare(out, executable=f.exe, library=f.library,
                                metal=True, prepared_programs=f.external)
            self.assertFalse(out.exists())
            with self.assertRaises(capture.CaptureError):
                capture.prepare(out, executable=f.exe, library=f.library,
                                metal=True, prepared_programs="missing")
            self.assertFalse(out.exists())

    def test_owner_sigkill_and_byte_limit_hint(self):
        base = {"pid": 1234, "cleanup": {"started": True, "identity_mismatch": False,
                                         "terminated": True, "reaped": True}}
        for label, extra, expected in (
            ("owner-sigterm", {"terminated_by_owner": True, "sigkill": False, "exit_code": -15, "signal": 15}, "terminated"),
            ("owner-sigkill", {"terminated_by_owner": True, "sigkill": True, "exit_code": -9, "signal": 9}, "terminated"),
            ("external-sigkill-unowned", {"terminated_by_owner": False, "sigkill": False, "exit_code": -9, "signal": 9}, "crash"),
            ("external-sigkill-unflagged", {"terminated_by_owner": True, "sigkill": False, "exit_code": -9, "signal": 9}, "crash"),
            ("external-sigkill-legacy", {"terminated_by_owner": True, "exit_code": -9, "signal": 9}, "crash"),
            ("owner-sigsegv", {"terminated_by_owner": True, "sigkill": True, "exit_code": -11, "signal": 11}, "crash"),
        ):
            with self.subTest(case=label):
                outcome, problems = original_process.launch_process_outcome(
                    {**base, "cleanup": {**base["cleanup"], **extra}})
                self.assertEqual(outcome, expected, problems)
                self.assertEqual(bool(problems), expected != "terminated")
        with self.assertRaisesRegex(capture.EvidenceError, r"byte_limit.*selection\.max_bytes"):
            capture._verify_metal_workload(
                support.scratch(self), {"workload_problem": "byte_limit"}, {}, [])

        # Mocked signal delivery plus a real escalation cover the race and failure paths.
        class StubGame:
            def __init__(self, code=None, *, external_at_wait=None):
                self.pid, self.code, self._waits, self._external = 424242, code, 0, external_at_wait
            def poll(self):
                return self.code
            def wait(self, timeout=None):
                self._waits += 1
                if self._waits == 1:
                    if self._external is not None:
                        self.code = self._external
                    raise subprocess.TimeoutExpired("stub", timeout)
                return self.code

        def settle_game(game):
            out = support.scratch(self, prefix="settle-sigkill-")
            receipt = original_process._settle(
                out, game, {"pid": game.pid}, lambda: False, None,
                time.monotonic() + 10.0, "test", finalize=lambda _: None)
            return receipt["cleanup"], original_process.launch_process_outcome(receipt)

        raced = StubGame(external_at_wait=-9)
        with mock.patch.object(original_process.os, "kill", return_value=None) as signal_kill:
            cleanup, (outcome, problems) = settle_game(raced)
        self.assertEqual([call.args[1] for call in signal_kill.call_args_list], [signal.SIGTERM])
        self.assertEqual((cleanup["sigkill"], outcome), (False, "crash"), (cleanup, problems))

        lost_kill = StubGame()
        def kill_failed(_, sig):
            if sig == signal.SIGTERM:
                return None
            lost_kill.code = -9
            raise ProcessLookupError()
        with mock.patch.object(original_process.os, "kill", side_effect=kill_failed) as signal_kill:
            cleanup, (outcome, problems) = settle_game(lost_kill)
        self.assertEqual([call.args[1] for call in signal_kill.call_args_list],
                         [signal.SIGTERM, signal.SIGKILL])
        self.assertEqual((cleanup["sigkill"], outcome), (False, "crash"), (cleanup, problems))

        with subprocess.Popen(
            [sys.executable, "-c",
             "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
             "print('r', flush=True); time.sleep(30)"],
            stdout=subprocess.PIPE, text=True) as escalated:
            try:
                self.assertEqual(escalated.stdout.readline().strip(), "r")
                with mock.patch.object(original_process, "TERMINATION_GRACE", 0.2), \
                        mock.patch.object(original_process.os, "kill", wraps=os.kill) as signal_kill:
                    cleanup, (outcome, problems) = settle_game(escalated)
            finally:
                if escalated.poll() is None:
                    escalated.kill()
                    escalated.wait()
        self.assertEqual([call.args[1] for call in signal_kill.call_args_list],
                         [signal.SIGTERM, signal.SIGKILL])
        self.assertEqual((cleanup["terminated_by_owner"], cleanup["sigkill"], cleanup["signal"], outcome),
                         (True, True, 9, "terminated"), (cleanup, problems))

    def test_metal_config_accepts_full_key_sets_and_rejects_extra_key(self):
        def base(raw):
            return {
                "schema": "eu4-metal-live/v1",
                "report_path": str(raw / "milestone-report.json"),
                "executable_sha256": "a" * 64, "library_sha256": "b" * 64,
                "max_bytes": 2**31, "duration_ms": 120000, "workload_operations": 4096,
            }
        cases = (
            ("direct-clear-10", lambda _r: {"start_clear": 1, "caller_rva": 0x150d6eb, "submissions": 1}, "C", 0),
            ("direct-draw-14", lambda r: {"mode": 4, "first": 0, "count": 3, "caller_rva": 0x1234,
                                          "submissions": 1, "prepared_programs_dir": str(r),
                                          "prepared_association_sha256": "c" * 64}, "D", 0),
            ("extra-key-11", lambda _r: {"start_clear": 1, "caller_rva": 0x150d6eb, "submissions": 1,
                                         "unexpected": 1}, "C", 2),
        )
        for name, extra, sequence, expected in cases:
            with self.subTest(case=name):
                _, done, _ = run_metal_host(
                    self, f"metal-config-{name}-", sequence, caller="0x150d6eb",
                    extra_env={"EU4_TEST_METAL_CLEAR_TARGET": "1"},
                    config=lambda raw, extra=extra: {**base(raw), **extra(raw)})
                self.assertEqual(done.returncode, expected, done.stderr)

    def test_clear_witness_samples_and_stderr_preview(self):
        def wl(samples=4, scissor_enabled=False, box=None, color_mask=None):
            return {"targets": [{"id": "t0", "drawable": True, "width": 4, "height": 2,
                                 "internal_format": 0x8058, "samples": samples, "srgb": False,
                                 "depth_bits": 32, "stencil_bits": 8, "color_bits": [8, 8, 8, 8]}],
                    "operations": [{"kind": "clear", "target": "t0", "mask": 0x4500,
                                    "color": [0, 0, 0, 1], "depth": 1.0, "stencil": 0,
                                    "state": {"color_mask": color_mask or [1, 1, 1, 1],
                                              "depth": {"write": True},
                                              "scissor": {"enabled": scissor_enabled,
                                                          "box": box or [0, 0, 4, 2]}}}]}
        w4, r4 = capture._clear_effect_witness_detail(wl(4), 0, 0)
        self.assertEqual((r4, w4["target"]["samples"]), (None, 4))
        bad_cases = (
            (wl(2), "unsupported_sample_count:2"),
            (wl(4, True, [0, 0, 2, 2]), "color_not_fully_cleared"),
            (wl(4, color_mask=[1, 1, 1, 0]), "color_not_fully_cleared"),
        )
        for bad, reason in bad_cases:
            self.assertEqual(capture._clear_effect_witness_detail(bad, 0, 0), (None, reason))
        raw = support.scratch(self, prefix="stderr-preview-")
        link_dir = support.scratch(self, prefix="stderr-symlink-")
        (raw / "game.stderr").write_text("line1\n  eu4_metal_live: invalid live request\n")
        (link_dir / "game.stderr").symlink_to(raw / "game.stderr")
        self.assertEqual(capture._stderr_preview(raw), "line1 eu4_metal_live: invalid live request")
        self.assertIsNone(capture._stderr_preview(link_dir))
