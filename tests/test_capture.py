"""Native capture controls: Darwin interposition, one-shot selection,
exactly-once forwarding, GL-state preservation and acquisition admission.

The injected fixture is mandatory in x86-64 because the pinned original
executable runs in that architecture under Rosetta. The existing direct native
host supplies the execution path; no second rendering host exists.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest import mock

from tests import support
from tools import capture
from tools.evidence import EvidenceError


class CaptureTests(unittest.TestCase):
    def prepare(self, architecture: str = "x86_64", **selectors) -> tuple[Path, dict]:
        binary = support.direct(self, architecture)
        library = support.capture_library(self, architecture)
        directory = support.scratch(self, prefix="capture-")
        request = capture.prepare(directory, executable=binary, library=library,
                                  **(selectors or {"mode": 4, "first": 0,
                                                   "count": 3, "width": 4,
                                                   "height": 4}))
        return directory, request

    def render(self, architecture: str = "x86_64", *, depth: bool = False,
               environment: dict | None = None) -> Path:
        binary = support.direct(self, architecture)
        output = support.scratch(self, prefix="capture-render-")
        command = [str(binary), "--capture", "--out", str(output)]
        if depth:
            command.append("--depth")
        completed = subprocess.run(
            command, env=dict(os.environ, **(environment or {})),
            capture_output=True, text=True)
        # The native controls also assert that observation restored the state
        # it temporarily modifies.
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return output

    def observation(self, directory: Path) -> dict:
        return json.loads((directory / "observation.json").read_text())

    def images(self, directory: Path) -> tuple[bytes, bytes, bytes]:
        return ((directory / "unselected.bgra").read_bytes(),
                (directory / "selected.bgra").read_bytes(),
                (directory / "final.bgra").read_bytes())

    def test_selected_draw_is_observed_forwarded_and_distinct(self):
        directory, request = self.prepare()
        plain = self.render()
        injected = self.render(environment=capture.runtime_environment(request))
        report = self.observation(directory)
        self.assertEqual(report["status"], "complete", report)
        self.assertEqual(report["evidence_tier"], "synthetic", report)
        self.assertEqual(report["submission_count"], 1, report)
        self.assertEqual(report["draw"], {"mode": 4, "first": 0, "count": 3})
        self.assertTrue(report["continuity"]["established"], report)
        self.assertEqual(report["process"]["architecture"], "x86_64")
        self.assertTrue(report["process"]["main_image_matched"], report)
        summary = capture.verify(directory)
        self.assertTrue(summary["ok"], summary)
        declared = {artifact["path"] for artifact in report["artifacts"]}
        self.assertTrue({"observed-0-restore.bgra", "observed-0-post.bgra",
                         "observed-context.txt", "blobs/shader-vertex.bin",
                         "blobs/shader-fragment.bin"} <= declared, declared)

        unselected, selected, final = self.images(plain)
        injected_final = (injected / "final.bgra").read_bytes()
        # The retained observations describe exactly the selected submission.
        self.assertEqual((directory / "observed-0-restore.bgra").read_bytes(),
                         unselected)
        self.assertEqual((directory / "observed-0-post.bgra").read_bytes(), selected)
        # Forwarding is exactly once: the injected execution ends byte-identical
        # to the uninjected one, and the captured boundary is a distinct state.
        self.assertEqual(injected_final, final)
        # Loading the library with capture disabled leaves rendering unchanged.
        library = support.capture_library(self, "x86_64")
        disabled = self.render(environment={"DYLD_INSERT_LIBRARIES": str(library)})
        self.assertEqual((disabled / "final.bgra").read_bytes(), final)
        self.assertNotEqual(unselected, selected)
        self.assertNotEqual(selected, final)
        self.assertEqual(unselected[0] * 2, selected[0])
        self.assertEqual(unselected[0] * 3, final[0])

    def test_unsupported_target_still_forwards_the_draw(self):
        directory, request = self.prepare()
        plain = self.render(depth=True)
        injected = self.render(depth=True,
                               environment=capture.runtime_environment(request))
        report = self.observation(directory)
        self.assertEqual(report["status"], "unsupported", report)
        self.assertIn("depth_attachment_present", report["reason"])
        self.assertEqual(report["submission_count"], 1, report)
        self.assertEqual(report["artifacts"], [])
        self.assertFalse(capture.verify(directory)["ok"])
        # The selected draw was still submitted exactly once: the final image
        # matches the uninjected execution, so it was neither omitted nor
        # duplicated.
        self.assertEqual((injected / "final.bgra").read_bytes(),
                         (plain / "final.bgra").read_bytes())

    def test_existing_artifact_is_never_replaced(self):
        directory, request = self.prepare()
        retained = directory / "observed-0-restore.bgra"
        retained.write_bytes(b"retained\n")
        self.render(environment=capture.runtime_environment(request))
        report = self.observation(directory)
        self.assertEqual(report["status"], "failed", report)
        self.assertIn("payload_write_failed", report["reason"])
        self.assertEqual(retained.read_bytes(), b"retained\n")
        self.assertFalse(capture.verify(directory)["ok"])

    def test_output_admission_and_configuration_bounds(self):
        binary = support.direct(self, "x86_64")
        library = support.capture_library(self, "x86_64")
        evidence = support.scratch(self, prefix="capture-evidence-")
        for name in ("workloads", "import", "original"):
            (evidence / name).mkdir()
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence)}):
            with self.assertRaises(EvidenceError):
                capture.prepare(evidence / "workloads/out", executable=binary,
                                library=library)
            self.assertEqual(list((evidence / "workloads").iterdir()), [])
        occupied = support.scratch(self, prefix="capture-occupied-")
        (occupied / "sentinel.txt").write_text("keep\n")
        with self.assertRaises(EvidenceError):
            capture.prepare(occupied, executable=binary, library=library)
        self.assertEqual((occupied / "sentinel.txt").read_text(), "keep\n")
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=binary,
                            library=library, width=0)
        with self.assertRaises(capture.CaptureError):
            capture.prepare(support.scratch(self), executable=binary,
                            library=library, require_target=True)
        directory, request = self.prepare(mode=4)
        self.assertEqual(request["capture"]["selection"], {"mode": 4})
        environment = capture.runtime_environment(request)
        self.assertEqual(environment["EU4_GL_CAPTURE_MODE"], "4")
        self.assertNotIn("EU4_GL_CAPTURE_COUNT", environment)
        self.assertEqual(environment["EU4_GL_CAPTURE_EXPECTED_SHA256"],
                         capture.target()["sha256"])
        self.assertEqual(environment["EU4_GL_CAPTURE_TIER"], "synthetic")
        self.assertTrue((directory / "request.json").is_file())


if __name__ == "__main__":
    unittest.main()
