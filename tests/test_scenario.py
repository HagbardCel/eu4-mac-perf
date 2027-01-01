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


def observed(calls: list) -> list:
    return [{"id": call.invocation, "site": call.site, "parent": 0} for call in calls]


def without_call(stream: bytes, index: int) -> bytes:
    """Drop one call's records, keeping the payloads later records refer to."""
    offset, kept, call = 8, bytearray(stream[:8]), -1
    inside = False
    while offset < len(stream):
        tag = stream[offset:offset + 1]
        if tag == b"K":
            size = 37 + struct.unpack_from("<I", stream, offset + 1)[0]
        elif tag == b"B":
            size = 9 + 4 * struct.unpack_from("<I", stream, offset + 5)[0]
        else:
            size = 6 + 8 * stream[offset + 1]
        if tag == b"C":
            call, inside = call + 1, True
        if tag in (b"K", b"B") or not (inside and call == index):
            kept += stream[offset:offset + size]
        if tag == b"E":
            inside = False
        offset += size
    return bytes(kept)


def acquisition(directory: Path, issue: dict, stream: bytes, rows: list) -> Path:
    directory.mkdir(exist_ok=True)
    (directory / scenario.FILE).write_bytes(stream)
    (directory / "observation.json").write_text(json.dumps({
        "gl_shadow": {"issue": issue, "invocations": rows},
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
        self.calls = scenario.parse(self.stream)
        self.rows = observed(self.calls)

    def run_replay(self, name, source, library, body="right"):
        with mock.patch.dict(os.environ, {"EU4_SCENARIO_BODY": body}):
            return replay.replay_scenario(source, library, self.scratch / name)

    def acquired(self, name, stream=None, issue=None, rows=None):
        return acquisition(self.scratch / name, issue or self.issue,
                           stream or self.stream, self.rows if rows is None else rows)

    def test_recorded_issue_reproduces_and_checks_a_body(self):
        source = self.acquired("acquired")
        for name, library, body, result in (
                ("first", self.library, "right", "reproduced"),
                ("second", self.library, "right", "reproduced"),
                ("fixed", self.substitute, "right", "passed"),
                ("wrong", self.substitute, "wrong", "different")):
            with self.subTest(name):
                report = self.run_replay(name, source, library, body)
                self.assertEqual(report["result"], result, report["replay"])
        self.assertEqual(report["replay"]["issue"]["kind"], "resource_divergence")
        # The same pixels at another extent are not the original presentation.
        offset = next(at for at in range(8, len(self.stream))
                      if self.stream[at:at + 5] == b"K" + struct.pack("<I", 72)
                      and self.stream[at + 45:at + 109].isalnum())
        payload = bytearray(self.stream[offset + 37:offset + 109])
        struct.pack_into("<I", payload, 0, 8)
        stretched = (self.stream[:offset + 5] + hashlib.sha256(payload).digest() +
                     bytes(payload) + self.stream[offset + 109:])
        report = self.run_replay("stretched-out", self.acquired("stretched", stretched),
                                 self.library)
        self.assertEqual((report["result"], report["replay"]["issue"]["kind"]),
                         ("different", "frame_divergence"))

    def test_damaged_or_unplaceable_input_is_not_a_result(self):
        self.assertEqual(self.calls[-1].invocation, self.issue["invocation"])
        flipped = bytearray(self.stream)
        blob = 8 + len(record("C", 0xFFFFFFFF, *[0] * 10))
        self.assertEqual(self.stream[blob:blob + 1], b"K")
        flipped[blob + 37] ^= 1  # the first byte of the first payload
        end = len(record("E", 0xFFFFFFFF, 0))
        for name, stream in (("corrupt", bytes(flipped)), ("cut", self.stream[:-end])):
            with self.subTest(name), self.assertRaises(EvidenceError):
                source = self.acquired(name, stream)
                self.run_replay(name + "-out", source, self.library)
        # A stream that stops before the issue call cannot explain the issue.
        shorter = dict(self.issue, invocation=self.issue["invocation"] + 1)
        # Neither may a stream that lost a call, whichever reader checks it.
        for name, stream, issue, expected in (
                ("short", self.stream, shorter, "does not end at the first issue"),
                ("no-last", without_call(self.stream, len(self.calls) - 1), self.issue,
                 "does not end at the first issue"),
                ("no-earlier", without_call(self.stream, 1), self.issue,
                 "does not hold every observed call")):
            with self.subTest(name):
                source = self.acquired(name, stream, issue)
                observation = json.loads((source / "observation.json").read_text())
                integrity, scientific = [], []
                capture._verify_shadow_scenario(
                    observation["artifacts"], observation["gl_shadow"], source,
                    integrity, scientific)
                self.assertEqual((integrity, scientific),
                                 ([f"the replay scenario {expected}"], []))
                with self.assertRaisesRegex(EvidenceError, expected):
                    self.run_replay(name + "-out", source, self.library)
        # The engine constants must come from the executable that was recorded.
        source = self.acquired("moved")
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
        source = self.acquired("occupied", stream, dict(self.issue, invocation=1),
                               [{"id": 1, "site": 0, "parent": 0}])
        report = self.run_replay("occupied-out", source, self.library)
        self.assertEqual(report["result"], "incomplete")
        self.assertIn("occupied", report["replay"]["reason"])


if __name__ == "__main__":
    unittest.main()
