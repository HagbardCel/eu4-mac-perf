"""Evidence discovery reads the root's existing records and invents nothing.

The tests build a synthetic evidence root: no retained evidence is required and
protected trees are never read by the discovery path.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest import mock

from tests import support
from tools import evidence


def write(path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


class InventoryTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("EU4_AGENT_EVIDENCE", None)

    def test_inventory_reports_records_without_reading_payloads(self):
        root = support.scratch(self, prefix="evidence-")
        shutil.copytree(support.FIXTURES / "tiny-gl",
                        root / "workloads/demo/input")
        (root / "workloads/demo/reference").mkdir()
        write(root / "import/demo.json", {
            "evidence_tier": "original-eu4",
            "reference_members": [{"file": "post.bgra"}]})
        write(root / "original/functions/f/verification.json", {
            "evidence_tier": "emulated-original", "result": "verified",
            "files": 2, "bytes": 3, "scientific_scope": "scope",
            "known_limitations": ["transcripts unavailable"]})
        write(root / "qualification/q/qualification.json", {
            "verdict": "pass", "candidate_commit": "a" * 40,
            "validator_commit": "b" * 40, "independent": True, "focused": False,
            "cases": [{"case": "synthetic-gl"}], "mandatory": ["synthetic-gl"]})
        (root / "research/diag/input").mkdir(parents=True)
        write(root / "research/diag/translation-inventory.json", {})

        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(result["evidence_root"], str(root.resolve()))
        workload = result["workloads"]["entries"][0]
        self.assertEqual((workload["name"], workload["tier"],
                          workload["operations"], workload["programs"]),
                         ("demo", "original-eu4", 1, 1))
        self.assertTrue(workload["reference"])
        self.assertTrue(workload["import_record"])
        self.assertEqual(workload["tier_source"], "import-record")
        self.assertEqual(result["functions"]["entries"][0]["tier"],
                         "emulated-original")
        self.assertEqual(result["functions"]["entries"][0]["limitations"],
                         ["transcripts unavailable"])
        self.assertEqual(result["qualification"]["entries"][0]["verdict"], "pass")
        self.assertEqual(result["qualification"]["entries"][0]["cases"], 1)
        self.assertIn({"path": "research/diag", "kind": "directory"},
                      result["research"]["entries"])
        self.assertTrue(result["collections"]["workloads"])
        self.assertTrue(result["collections"]["original"])
        self.assertFalse(result["limits"]["payloads_read"])
        source = root / "workloads/demo/input"
        stream = io.StringIO()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}), \
                contextlib.redirect_stdout(stream):
            code = evidence.main(["--input", str(source)])
        document = json.loads(stream.getvalue())
        self.assertEqual((code, document["diagnostic"], document["input"],
                          document["selected"], document["source"]["workspace"]),
                         (0, True, str(source), None, str(support.REPO_ROOT)))

    def test_inventory_summarizes_retained_function_observation(self):
        root = support.scratch(self, prefix="evidence-trace-")
        directory = root / "research/dsh-trace-demo"
        (directory / "native").mkdir(parents=True)
        write(directory / "acquisition.json", {"kind": "native-trace", "mode": "gl-live"})
        write(directory / "native/request.json", {
            "function": "_GfxSetViewPort", "rva": "0x15ea4f8",
            "replacement": {"symbol": "eu4_gl_live_set_viewport"}})
        write(directory / "native/lifecycle.json", {"observation_status": "observed"})
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            entry = evidence.inventory()["research"]["entries"][0]
        self.assertEqual(entry["function_observation"], {
            "acquisition": str(directory.resolve()), "mode": "gl-live",
            "function": "_GfxSetViewPort", "rva": "0x15ea4f8",
            "replacement": "eu4_gl_live_set_viewport", "status": "observed",
            "evidence_tier": "authentic-candidate"})

    def test_inventory_paginates_before_trace_metadata(self):
        root = support.scratch(self, prefix="evidence-paged-traces-")
        for name in ("a-trace", "b-trace"):
            directory = root / f"research/{name}"
            (directory / "native").mkdir(parents=True)
            write(directory / "acquisition.json", {"kind": "native-trace", "mode": "gl"})
            write(directory / "native/request.json", {
                "function": "_GfxCreateDepthStencilState", "rva": "0x15e9d61"})
            write(directory / "native/lifecycle.json", {"observation_status": "captured"})
            write(directory / "native/observation.json", {"status": "captured"})
        reads, real = [], evidence.admitted_output_file
        def spy(path, directory):
            reads.append(Path(path))
            return real(path, directory)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}), \
                mock.patch.object(evidence, "admitted_output_file", side_effect=spy):
            result = evidence.inventory(limit=1, offset=0)
        entries = result["research"]["entries"]
        self.assertEqual([entry["path"] for entry in entries], ["research/a-trace"])
        self.assertIn("function_observation", entries[0])
        self.assertTrue(reads)
        self.assertFalse(any(path.name == "observation.json" for path in reads))
        self.assertFalse(any(path.parent.parent.name == "b-trace" for path in reads))

    def test_inventory_omits_unbounded_or_redirected_trace_metadata(self):
        root = support.scratch(self, prefix="evidence-trace-bounds-")
        directory = root / "research/trace"
        write(directory / "acquisition.json", {"kind": "native-trace", "mode": "gl"})
        native = directory / "native"
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            for size in (257, 512_000):
                write(native / "request.json", {"function": "x" * size, "rva": "0x1"})
                item = evidence.inventory()["research"]["entries"][0]
                self.assertNotIn("function_observation", item)
            write(native / "request.json", {"function": "other", "rva": "0x1"})
            native.rename(directory / "other")
            native.symlink_to("other", target_is_directory=True)
            self.assertNotIn("function_observation", evidence.inventory()["research"]["entries"][0])

    def test_oversized_inspection_page_is_a_correctable_request(self):
        page = {"entries": [{"function": "\U0001F600" * 256}] * 200}
        with mock.patch.object(evidence, "inventory", return_value={"research": page}), \
                contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(evidence.main(["--limit", "200"]), 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("smaller page", error.getvalue())

    def test_inventory_isolates_malformed_contradictory_and_linked_traces(self):
        root = support.scratch(self, prefix="evidence-isolated-traces-")
        for name, mode in (("a-valid", "gl-live"),):
            directory = root / f"research/{name}"
            (directory / "native").mkdir(parents=True)
            write(directory / "acquisition.json", {"kind": "native-trace", "mode": mode})
            write(directory / "native/request.json", {
                "function": "_GfxCreateDepthStencilState", "rva": "0x15e9d61",
                "replacement": {"symbol": "eu4_gl_live_create_depth_stencil_state"}})
            write(directory / "native/lifecycle.json", {"observation_status": "captured"})
            write(directory / "native/observation.json", {"payload": "x" * 4096})
        malformed = root / "research/b-malformed"
        (malformed / "native").mkdir(parents=True)
        write(malformed / "acquisition.json", {"kind": "native-trace", "mode": []})
        write(malformed / "native/request.json", {})
        write(malformed / "native/observation.json", {})
        contradictory = root / "research/c-contradictory"
        (contradictory / "native").mkdir(parents=True)
        write(contradictory / "acquisition.json", {"kind": "native-trace", "mode": "gl"})
        write(contradictory / "native/request.json", {
            "mode": "gl-live", "function": "_GfxCreateDepthStencilState",
            "replacement": {"symbol": "eu4_gl_live_create_depth_stencil_state"}})
        write(contradictory / "native/lifecycle.json", {"observation_status": "captured"})
        write(contradictory / "native/observation.json", {})
        outside = support.scratch(self, prefix="evidence-outside-")
        write(outside / "acquisition.json", {"kind": "native-trace", "mode": "gl-live"})
        write(outside / "native/request.json", {"function": "_GfxOther", "rva": "0x1"})
        write(outside / "native/lifecycle.json", {"observation_status": "captured"})
        write(outside / "native/observation.json", {})
        (root / "research/d-linked").symlink_to(outside, target_is_directory=True)
        unselected = root / "research/z-unselected"
        (unselected / "native").mkdir(parents=True)
        write(unselected / "acquisition.json", {"kind": "native-trace", "mode": "gl"})
        write(unselected / "native/request.json", {"function": "_GfxUnselected", "rva": "0x2"})
        write(unselected / "native/lifecycle.json", {"observation_status": "captured"})
        write(unselected / "native/observation.json", {"payload": "y" * 4096})
        reads, real = [], evidence.admitted_output_file
        def spy(path, directory):
            reads.append(Path(path))
            return real(path, directory)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}), \
                mock.patch.object(evidence, "admitted_output_file", side_effect=spy):
            result = evidence.inventory(limit=4, offset=0)
        entries = result["research"]["entries"]
        self.assertEqual([entry["path"] for entry in entries], [
            "research/a-valid", "research/b-malformed",
            "research/c-contradictory", "research/d-linked"])
        self.assertIn("function_observation", entries[0])
        self.assertEqual(entries[0]["function_observation"]["evidence_tier"],
                         "authentic-candidate")
        for entry in entries[1:]:
            self.assertNotIn("function_observation", entry)
        self.assertEqual(entries[3]["kind"], "symlink")
        self.assertTrue(reads)
        self.assertFalse(any(path.name == "observation.json" for path in reads))
        self.assertFalse(any(outside in path.parents for path in reads))
        self.assertFalse(any(unselected in path.parents for path in reads))
        linked_root = support.scratch(self, prefix="evidence-linked-root-")
        (linked_root / "research").symlink_to(outside, target_is_directory=True)
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(linked_root)}):
            with self.assertRaises(evidence.EvidenceError):
                evidence.inventory()

    def test_inventory_shapes_and_pages(self):
        empty = support.scratch(self, prefix="empty-evidence-")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(empty)}):
            result = evidence.inventory()
        self.assertEqual(
            (result["workloads"]["entries"], result["functions"]["entries"],
             result["rendering"]["entries"], result["research"]["entries"],
             result["qualification"]["entries"]),
            ([], [], [], [], []))
        self.assertFalse(any(result["collections"].values()))
        self.assertEqual(result["diagnostic_root"],
                         str((empty / "research").resolve()))

        root = support.scratch(self, prefix="paged-evidence-")
        for name in ("one", "two"):
            shutil.copytree(support.FIXTURES / "tiny-gl",
                            root / f"workloads/{name}/input")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            first = evidence.inventory(limit=1, offset=0)
            second = evidence.inventory(limit=1, offset=1)
        self.assertEqual([entry["name"] for entry in first["workloads"]["entries"]],
                         ["one"])
        self.assertEqual(first["workloads"]["next"], 1)
        self.assertEqual([entry["name"] for entry in second["workloads"]["entries"]],
                         ["two"])
        self.assertIsNone(second["workloads"]["next"])
        self.assertFalse(first["collections"]["qualification"])
        with self.assertRaises(ValueError):
            evidence.inventory(limit=0)

    def test_invalid_workload_record_is_reported_per_entry(self):
        root = support.scratch(self, prefix="broken-evidence-")
        input_dir = root / "workloads/broken/input"
        input_dir.mkdir(parents=True)
        (input_dir / "workload.json").write_text("{")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            result = evidence.inventory()
        self.assertEqual(result["workloads"]["entries"][0]["name"], "broken")
        self.assertIn("error", result["workloads"]["entries"][0])

    def test_confined_inventory_hides_protected_collections_and_sorts_newest_first(self):
        root = support.scratch(self, prefix="confined-evidence-")
        shutil.copytree(support.FIXTURES / "tiny-gl", root / "workloads/demo/input")
        (root / "original/functions/f").mkdir(parents=True)
        for name, mtime in (("dsh-trace-aaaaaaaa", 1000.0), ("dsh-trace-zzzzzzzz", 2000.0),
                            ("old-worktree", 3000.0)):
            directory = root / "research" / name
            directory.mkdir(parents=True)
            os.utime(directory, (mtime, mtime))
        binding = json.dumps([r"dsh-(trace|metal)-[a-z0-9_]{8}"])
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root),
                                          "EU4_AGENT_EVIDENCE": binding}):
            result = evidence.inventory()
        self.assertEqual(result["collections"], {
            "workloads": False, "import": False, "original": False,
            "qualification": False, "research": True})
        self.assertEqual(result["workloads"]["entries"], [])
        self.assertEqual([entry["path"] for entry in result["research"]["entries"]],
                         ["research/dsh-trace-zzzzzzzz", "research/dsh-trace-aaaaaaaa"])

    def test_capture_workload_metadata_uses_separate_eight_mib_bound(self):
        root = support.scratch(self, prefix="evidence-workload-bound-")
        capture_dir = root / "research/dsh-metal-workload"
        write(capture_dir / "metal-live/request.json", {"mode": "metal-live"})
        write(capture_dir / "metal-live/milestone-report.json", {"status": "initialized"})
        workload = json.loads((support.FIXTURES / "tiny-gl/workload.json").read_text())
        def write_workload(padding):
            workload["padding"] = "x" * padding
            (capture_dir / "metal-live/workload.json").write_text(json.dumps(workload))
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            write_workload(evidence.RECEIPT_MAX_BYTES)
            self.assertGreater(
                (capture_dir / "metal-live/workload.json").stat().st_size,
                evidence.RECEIPT_MAX_BYTES)
            admitted = evidence.inspect_metal_capture(capture_dir)
            self.assertEqual((admitted["workload"]["declared"], admitted["workload"]["operations"]),
                             (True, 1))
            write_workload(evidence.WORKLOAD_METADATA_BYTES)
            omitted = evidence.inspect_metal_capture(capture_dir)
            self.assertTrue(omitted["workload"]["declared"])
            self.assertIn("omitted", omitted["workload"])

    def test_gl_live_and_pre_observation_capture_inspection(self):
        root = support.scratch(self, prefix="evidence-gl-live-")
        gl_live = root / "research/dsh-gl-7b5q8dv0"
        write(gl_live / "artifact-admission.json", {"mode": "gl-live", "source": {}, "library": {"sha256": "a" * 64}})
        write(gl_live / "gl-live/request.json", {"mode": "gl-live", "site": "present", "selection": {"frames": 1}})
        write(gl_live / "gl-live/observation.json", {"status": "unsupported", "reason": "depth_attachment_present",
                                                     "submission_count": 315, "frame_count": 1, "submissions": []})
        aborted = root / "research/dsh-capture-9j6mbq2q"
        write(aborted / "acquisition/request.json", {"selection": {"mode": 4, "caller_rva": 0x150d6eb}})
        write(aborted / "acquisition/launch-receipt.json", {"ok": False, "cleanup": {"exit_code": 1}, "problems": ["cancelled"]})
        failed_metal = root / "research/dsh-metal-ko2muhjx"
        write(failed_metal / "metal-live/request.json", {"mode": "metal-live", "selection": {"start_clear": 1, "caller_rva": "0x150d6eb"}})
        write(failed_metal / "metal-live/milestone-report.json", {
            "status": "initialized", "ops_executed": 12, "direct_failed": False, "events": [],
            "direct_observation": {"operation": 11, "width": 4, "height": 4},
            "direct_window": {"start": 11, "submissions": 1, "caller_rva": "0x150d6eb"}})
        workload_doc = json.loads((support.FIXTURES / "tiny-gl/workload.json").read_text())
        for wl_target in (gl_live / "gl-live/workload.json", failed_metal / "metal-live/workload.json", root / "outside-workload.json"):
            write(wl_target, workload_doc)
        bad_wl, sym_wl = root / "research/dsh-capture-badwl123", root / "research/dsh-capture-symwl123"
        for bad_dir in (bad_wl, sym_wl):
            write(bad_dir / "acquisition/request.json", {"selection": {"start_clear": 1}})
        (bad_wl / "acquisition/workload.json").write_text("{not-json")
        (sym_wl / "acquisition/workload.json").symlink_to(root / "outside-workload.json")
        trace = root / "research/dsh-trace-aaaaaaaa"
        write(trace / "acquisition.json", {"format": 1, "kind": "native-trace", "mode": "gl"})
        write(trace / "native/request.json", {"mode": "gl", "function": "_GfxClear", "rva": "0x15ea552", "caller_rva": "0x146e986"})
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(root)}):
            with mock.patch.object(evidence, "_optional_workload_summary",
                                   side_effect=AssertionError("inventory must not read workload.json")):
                entries = {e["path"]: e for e in evidence.inventory()["research"]["entries"]}
            self.assertEqual(entries["research/dsh-gl-7b5q8dv0"]["gl_capture"]["mode"], "gl-live")
            self.assertNotIn("status", entries["research/dsh-gl-7b5q8dv0"]["gl_capture"])
            self.assertEqual(entries["research/dsh-gl-7b5q8dv0"]["gl_capture"]["observed"]["status"], "unsupported")
            self.assertEqual(entries["research/dsh-capture-9j6mbq2q"]["gl_capture"]["observed"], None)
            self.assertEqual(entries["research/dsh-capture-9j6mbq2q"]["gl_capture"]["requested"]["selection"]["caller_rva"], 0x150d6eb)
            self.assertEqual(entries["research/dsh-metal-ko2muhjx"]["metal_capture"]["observed"]["status"], "initialized")
            # R03: raw gl-live request.json never misclassifies as metal-capture; outer/raw dirs agree.
            for target, expect_kind in ((gl_live / "gl-live", "gl-capture"), (aborted / "acquisition", "gl-capture"),
                                        (failed_metal, "metal-capture"), (failed_metal / "metal-live", "metal-capture")):
                self.assertEqual(evidence._classify_capture(target)[0], expect_kind, target)
            self.assertEqual([e["path"] for e in evidence.inventory(kind="gl-capture", caller_rva="0x150d6eb")["research"]["entries"]],
                             ["research/dsh-capture-9j6mbq2q"])
            self.assertEqual([e["path"] for e in evidence.inventory(mode="metal-live", caller_rva=str(0x150d6eb))["research"]["entries"]],
                             ["research/dsh-metal-ko2muhjx"])
            self.assertEqual([e["path"] for e in evidence.inventory(kind="trace", function="_gfxclear")["research"]["entries"]],
                             ["research/dsh-trace-aaaaaaaa"])
            with self.assertRaises(ValueError):
                evidence.inventory(kind="unknown")
            with self.assertRaises(ValueError):
                evidence.inventory(caller_rva="not-an-rva")
            for target, expect_adm in ((gl_live, True), (gl_live / "gl-live", False)):
                rep = evidence.inspect_gl_capture(target)
                self.assertEqual((rep["kind"], rep["mode"], rep["observation"]["status"], bool(rep["admission"])),
                                 ("gl-capture", "gl-live", "unsupported", expect_adm))
                self.assertEqual((rep["workload"]["declared"], rep["workload"]["operations"]), (True, 1))
            mrep = evidence.inspect_metal_capture(failed_metal)
            self.assertEqual((mrep["report"]["direct_observation"]["operation"],
                              mrep["report"]["direct_window"]["caller_rva"],
                              mrep["report"]["direct_failed"],
                              mrep["workload"]["declared"], mrep["workload"]["operations"]),
                             (11, "0x150d6eb", False, True, 1))
            for bad_dir in (bad_wl, sym_wl):
                brep = evidence.inspect_gl_capture(bad_dir)
                self.assertTrue(brep["workload"]["declared"])
                self.assertIn("omitted", brep["workload"])
            self.assertIn("omitted", evidence._optional_workload_summary(gl_live / "gl-live", gl_live, max_bytes=10))
            pre = evidence.inspect_gl_capture(aborted)
            self.assertEqual((pre["kind"], pre["mode"], pre["observation"], pre["receipt"]["ok"], pre["receipt"]["cleanup"]),
                             ("gl-capture", "gl", None, False, {"exit_code": 1}))
            self.assertNotIn("workload", pre)
            # Retained evidence CLI emits inspector_source rather than top-level source.
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(evidence.main(["--input", str(gl_live)]), 0)
            cli = json.loads(buf.getvalue())
            self.assertIn("inspector_source", cli)
            self.assertNotIn("source", cli)


class CorpusLocationTests(unittest.TestCase):
    def test_default_corpus_resolves_primary_checkout_from_linked_worktree(self):
        root = support.scratch(self, prefix="corpus-location-")
        main = root / "main"
        main.mkdir()

        def git(*arguments):
            subprocess.run([shutil.which("git") or "/usr/bin/git", "-C", str(main), *arguments],
                           check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        git("init", "-q")
        (main / "tracked").write_text("x")
        git("add", "tracked")
        git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
            "commit", "-qm", "init")
        worktree = root / "worktree"
        git("worktree", "add", "-q", "-b", "linked", str(worktree))
        (main / "static-research").mkdir()
        with mock.patch.object(evidence, "REPO_ROOT", worktree), \
                mock.patch("tools.process.run", side_effect=AssertionError("unexpected subprocess")), \
                mock.patch.dict(os.environ, {}):
            os.environ.pop("EU4_RESEARCH_CORPUS", None)
            self.assertEqual(evidence.research_corpus(),
                             (main / "static-research").resolve())
