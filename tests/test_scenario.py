"""A recorded first issue reproduces offline and shows whether a body fixes it."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import unittest
from unittest import mock

from tests import support
from tools import capture, replay, scenario
from tools.evidence import EvidenceError


def acquisition(directory: Path, issue: dict, stream: bytes) -> Path:
    directory.mkdir(exist_ok=True)
    (directory / scenario.FILE).write_bytes(stream)
    (directory / "observation.json").write_text(json.dumps({
        "gl_shadow": {"issue": issue},
        "artifacts": [{"path": scenario.FILE, "bytes": len(stream),
                       "sha256": hashlib.sha256(stream).hexdigest()}]}))
    return directory


def record(tag: str, blob: int, *words: int) -> bytes:
    return struct.pack(f"<BBI{len(words)}Q", ord(tag), len(words), blob, *words)


class ScenarioReplayTests(unittest.TestCase):
    def setUp(self):
        build = support.build("x86_64")
        self.recorder = build / "eu4-live-host"
        self.library = build / "libeu4-gl-live.dylib"
        self.substitute = build / "libeu4-gl-live-control.dylib"
        if not all(path.is_file() for path in
                   (self.recorder, self.library, self.substitute, replay.SCENARIO_HOST)):
            self.skipTest("the x86-64 replay artifacts are not built")
        self.scratch = support.scratch(self)
        recording = self.scratch / "recording"
        recording.mkdir()
        subprocess.run([str(self.recorder)], check=True, timeout=120,
                       env={**os.environ, "EU4_TEST_SCENARIO_DIR": str(recording)})
        self.issue = json.loads((recording / "recorded.json").read_text())
        self.stream = (recording / scenario.FILE).read_bytes()

    def run_replay(self, name, source, library, body="right"):
        with mock.patch.dict(os.environ, {"EU4_SCENARIO_BODY": body}):
            return replay.replay_scenario(source, library, self.scratch / name)

    def test_recorded_issue_reproduces_and_checks_a_body(self):
        source = acquisition(self.scratch / "acquired", self.issue, self.stream)
        for name, library, body, result in (
                ("first", self.library, "right", "reproduced"),
                ("second", self.library, "right", "reproduced"),
                ("fixed", self.substitute, "right", "passed"),
                ("wrong", self.substitute, "wrong", "different")):
            with self.subTest(name):
                report = self.run_replay(name, source, library, body)
                self.assertEqual(report["result"], result, report["replay"])
        self.assertEqual(report["replay"]["issue"]["kind"], "resource_divergence")

    def test_damaged_or_unplaceable_input_is_not_a_result(self):
        calls = scenario.parse(self.stream)
        self.assertEqual(calls[-1].invocation, self.issue["invocation"])
        flipped = bytearray(self.stream)
        blob = 8 + len(record("C", 0xFFFFFFFF, *[0] * 10))
        self.assertEqual(self.stream[blob:blob + 1], b"K")
        flipped[blob + 37] ^= 1  # the first byte of the first payload
        end = len(record("E", 0xFFFFFFFF, 0))
        for name, stream in (("corrupt", bytes(flipped)), ("cut", self.stream[:-end])):
            with self.subTest(name), self.assertRaises(EvidenceError):
                source = acquisition(self.scratch / name, self.issue, stream)
                self.run_replay(name + "-out", source, self.library)
        # A stream that stops before the issue call cannot explain the issue.
        integrity, scientific = [], []
        shorter = dict(self.issue, invocation=self.issue["invocation"] + 1)
        source = acquisition(self.scratch / "short", shorter, self.stream)
        rows = json.loads((source / "observation.json").read_text())["artifacts"]
        capture._verify_shadow_scenario(rows, shorter, [], source, integrity, scientific)
        self.assertEqual(integrity,
                         ["the replay scenario does not end at the first issue"])
        # The engine constants must come from the executable that was recorded.
        source = acquisition(self.scratch / "moved", self.issue, self.stream)
        (source / "request.json").write_text(json.dumps(
            {"executable": {"path": str(self.library), "sha256": "0" * 64}}))
        with self.assertRaises(EvidenceError):
            self.run_replay("moved-out", source, self.library)
        # An address no process can provide is refused rather than replayed.
        payload = b"x" * 8
        stream = (b"EU4SCN1\n" + b"K" +
                  struct.pack("<I32s", 8, hashlib.sha256(payload).digest()) + payload +
                  b"B" + struct.pack("<III", 8, 1, 0) +
                  record("C", 0xFFFFFFFF, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0) +
                  record("m", 0, 0x1000) + record("E", 0xFFFFFFFF, 1))
        source = acquisition(self.scratch / "occupied", self.issue, stream)
        report = self.run_replay("occupied-out", source, self.library)
        self.assertEqual(report["result"], "incomplete")
        self.assertIn("occupied", report["replay"]["reason"])


if __name__ == "__main__":
    unittest.main()
