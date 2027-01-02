"""A recorded first issue reproduces offline and shows whether a body fixes it."""
import functools
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import unittest
from unittest import mock

from tests import support
from tools import candidate, process, replay, scenario, shadow_evidence
from tools.evidence import EvidenceError


def records(stream: bytes):
    """(tag, offset, size) of each record after the magic."""
    offset = 8
    while offset < len(stream):
        tag = stream[offset:offset + 1]
        if tag == b"K":
            size = 37 + struct.unpack_from("<I", stream, offset + 1)[0]
        elif tag == b"B":
            size = 9 + 4 * struct.unpack_from("<I", stream, offset + 5)[0]
        else:
            size = 6 + 8 * stream[offset + 1]
        yield tag, offset, size
        offset += size


def without_call(stream: bytes, index: int) -> bytes:
    """Drop one call's records, keeping the payloads later records refer to."""
    kept, call, inside = bytearray(stream[:8]), -1, False
    for tag, offset, size in records(stream):
        if tag == b"C":
            call, inside = call + 1, True
        if tag in (b"K", b"B") or not (inside and call == index):
            kept += stream[offset:offset + size]
        if tag == b"E":
            inside = False
    return bytes(kept)


def with_words(stream: bytes, changes: dict) -> bytes:
    """Overwrite (call index, word) values; word 0 also names the call's end."""
    out, call = bytearray(stream), -1
    for tag, offset, _ in records(stream):
        call += tag == b"C"
        for (index, word), value in changes.items():
            if index == call and (tag == b"C" or (tag == b"E" and word == 0)):
                struct.pack_into("<Q", out, offset + 6 + 8 * word, value)
    return bytes(out)


def with_values(stream: bytes, kind: int, copies: int) -> bytes:
    """Repeat, or with no copies drop, every recorded observation of one kind."""
    return stream[:8] + b"".join(
        stream[offset:offset + size] * (copies if tag == b"v" and struct.unpack_from(
            "<Q", stream, offset + 6)[0] == kind else 1)
        for tag, offset, size in records(stream))


def acquisition(directory: Path, issue: dict, stream: bytes, calls: list,
                executable: Path) -> Path:
    directory.mkdir(exist_ok=True)
    (directory / scenario.FILE).write_bytes(stream)
    (directory / "observation.json").write_text(json.dumps({
        "gl_shadow": {"issue": issue, "top_level_sha256": hashlib.sha256(b"".join(
            struct.pack("<QQ", call.invocation, call.site) for call in calls)).hexdigest()},
        "artifacts": [{"path": scenario.FILE, "bytes": len(stream),
                       "sha256": hashlib.sha256(stream).hexdigest()}]}))
    (directory / "request.json").write_text(json.dumps({"executable": {
        "path": str(executable),
        "sha256": hashlib.sha256(executable.read_bytes()).hexdigest()}}))
    return directory


def record(tag: str, blob: int, *words: int) -> bytes:
    return struct.pack(f"<BBI{len(words)}Q", ord(tag), len(words), blob, *words)


class ScenarioReplayTests(unittest.TestCase):
    def setUp(self):
        build = support.build("x86_64")
        self.recorder = build / "eu4-live-host"
        self.library = build / "libeu4-gl-live.dylib"
        self.substitute = build / "libeu4-gl-live-control.dylib"
        self.metal = build / "libeu4-metal-shadow.dylib"
        if not all(path.is_file() for path in (self.recorder, self.library, self.substitute,
                                               self.metal, replay.SCENARIO_HOST)):
            self.skipTest("the x86-64 replay artifacts are not built")
        self.scratch = support.scratch(self)
        recording = self.scratch / "recording"
        recording.mkdir()
        subprocess.run([str(self.recorder)], check=True, timeout=120,
                       env={**os.environ, "EU4_TEST_SCENARIO_DIR": str(recording)})
        self.issue = json.loads((recording / "recorded.json").read_text())
        self.stream = (recording / scenario.FILE).read_bytes()
        self.calls = scenario.parse(self.stream)

    def run_replay(self, name, source, library, body="right", **options):
        with mock.patch.dict(os.environ, {"EU4_SCENARIO_BODY": body}):
            return replay.replay_scenario(source, library, self.scratch / name, **options)

    def acquired(self, name, stream=None, issue=None, calls=None):
        return acquisition(self.scratch / name, issue or self.issue,
                           stream or self.stream, calls or self.calls, self.recorder)

    def test_recorded_issue_reproduces_and_checks_a_body(self):
        source = self.acquired("acquired")
        for name, library, body, result in (
                ("first", self.substitute, "absent", "reproduced"),
                ("second", self.substitute, "absent", "reproduced"),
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
        # The verdict names what ran, whatever replaces it meanwhile, and a
        # library may share the host's file name.
        rebuilt = Path(shutil.copy2(self.substitute, self.scratch / replay.SCENARIO_HOST.name))
        run = process.run

        def replaced(command, **options):
            if Path(command[0]).name in ("host", replay.SCENARIO_HOST.name):
                shutil.copyfile(self.library, rebuilt)
                (source / scenario.FILE).write_bytes(
                    without_call(self.stream, len(self.calls) - 1))
            return run(command, **options)

        with mock.patch.object(process, "run", replaced):
            report = self.run_replay("rebuilt-out", source, rebuilt, "absent")
        self.assertEqual((report["result"], report["library"]["sha256"]),
                         ("reproduced",
                          hashlib.sha256(self.substitute.read_bytes()).hexdigest()))
        # A missing observation cannot pass, nor an unused one reproduce.
        for kind, copies in ((1, 0), (2, 0), (3, 0), (4, 0), (7, 0), (8, 0), (2, 2), (7, 2)):
            with self.subTest(kind=kind, copies=copies):
                source = self.acquired(f"v{kind}{copies}", with_values(self.stream, kind, copies))
                report = self.run_replay(f"v{kind}{copies}-out", source, self.substitute,
                                         "absent" if copies else "right")
                self.assertEqual(report["result"], "incomplete", report["replay"])
        # A draw target that is not its extent's pixels is no observation.
        target = next(offset for tag, offset, _ in records(self.stream)
                      if tag == b"v" and struct.unpack_from("<Q", self.stream, offset + 6)[0] == 7)
        malformed = bytearray(self.stream)
        struct.pack_into("<I", malformed, target + 2, 0)  # the first payload
        report = self.run_replay("malformed-out",
                                 self.acquired("malformed", bytes(malformed)), self.library)
        self.assertEqual((report["result"], report["replay"]["reason"]),
                         ("incomplete", "a recorded draw target is malformed"))

    def test_recorded_calls_are_inspected_in_bounded_views(self):
        sites = candidate.gl_live_selectors()
        calls = scenario.view(self.calls, sites, {"view": "calls", "limit": 2})
        self.assertEqual((calls["total"], len(calls["calls"])), (len(self.calls), 2))
        issue = scenario.view(self.calls, sites, {
            "view": "call", "invocation": self.issue["invocation"], "bytes": 4})["call"]
        self.assertEqual(issue["selector"], self.issue["selector"])
        self.assertTrue(issue["pre"])
        self.assertTrue(all(len(item["words"]) <= 1 for item in issue["pre"] if "words" in item))
        handle = issue["args"][0]
        users = scenario.view(self.calls, sites, {"view": "object", "address": handle})["calls"]
        self.assertIn(issue["invocation"], [call["invocation"] for call in users])
        for request in ({"view": "calls", "limit": 51}, {"view": "call", "invocation": -1},
                        {"view": "object", "address": "handle"}, {"view": "memory"}):
            with self.subTest(request), self.assertRaises(ValueError):
                scenario.view(self.calls, sites, request)

    def test_a_divergence_names_the_first_draw_that_left_the_original(self):
        # The host runs the candidate, then the original's own drawing functions.
        source, host = self.acquired("drawn"), self.scratch / "drawing-host"
        verdict = {"status": "issue", "replayed": len(self.calls), "matched_presents": 0,
                   "issue": {**self.issue, "kind": "frame_divergence"}}
        first, second = (call.invocation for call in self.calls[:2])
        drawn = {str(first): {"gl": {"viewport": [0, 0, 4, 4]}, "changed": 3, "digest": "a"},
                 str(second): {"gl": {"viewport": [0, 0, 4, 4]}, "changed": 3, "digest": "b"}}
        wrong = json.loads(json.dumps(drawn))
        wrong[str(second)] = {"gl": {"viewport": [0, 0, 4, 2]}, "changed": 2, "digest": "c"}
        pixels = self.scratch / "pixels"
        pixels.mkdir()
        target = bytes(range(8)) + struct.pack("<II", 1, 2)
        (pixels / "other").write_bytes(target)
        (pixels / "candidate").write_bytes(target[:6] + b"\x09" + target[7:])
        answer = lambda status: (f"""echo '{json.dumps(drawn)}' > "$5"; """
                                 f"""cp {pixels}/other "$5.pixels"; """
                                 f"""echo '{{"status": "{status}", "reason": ""}}'""")
        for name, original, expected in (
                ("clean", answer("clean"), {"viewport": 1, "pixels_changed": 1}),
                ("unusable", answer("incomplete"), None),
                ("endless", "sleep 60", None)):
            with self.subTest(name):
                host.write_text(f"""#!/bin/sh
if [ "$6" = original ]; then
  {original}
else
  [ -z "$5" ] || {{ echo '{json.dumps(wrong)}' > "$5"; cp {pixels}/candidate "$5.pixels"; }}
  echo '{json.dumps(verdict)}'
fi
""")
                host.chmod(0o755)
                scratch = self.scratch / f"{name}-scratch"
                scratch.mkdir()
                report = self.run_replay(name + "-drawn", source, self.library, binary=host,
                                         scratch=scratch, timeout=10)
                self.assertEqual(report["replay"], verdict)  # whatever the reference does
                if expected is None:
                    self.assertEqual(report["draws"]["unavailable"]["status"], "incomplete")
                    continue
                self.assertEqual(report["draws"]["first"]["invocation"], second)
                self.assertEqual(report["draws"]["differing"], expected)
                self.assertEqual(report["draws"]["first"]["pixels"], {
                    "differing": 1, "box": [0, 1, 0, 1], "largest_rgba": [3, 0, 0, 0],
                    "examples": [{"at": [0, 1], "candidate": [9, 5, 4, 7],
                                  "original": [6, 5, 4, 7]}]})

    def test_metal_is_judged_by_the_original_and_located_by_g(self):
        source = self.acquired("metal")
        present = candidate.gl_live_selectors().index("present")
        presented = next(call.invocation for call in self.calls if call.site == present)
        # Metal lacks the same body. G has to replay that frame before it is a reference.
        for name, body, refused in (("usable", "right", False), ("gap", "absent", True)):
            with self.subTest(name):
                report = self.run_replay(name, source, self.metal, body,
                                         reference=self.substitute)
                self.assertEqual((report["result"], report["frame_end"]),
                                 ("reproduced", self.issue["invocation"]), report["replay"])
                self.assertEqual("reference_failed" in report, refused)
        report = self.run_replay("presented", source, self.metal, until=presented)
        self.assertEqual((report["result"], report["replay"]["matched_presents"]),
                         ("passed", 1), report["replay"])
        # One other pixel in the original's frame is a Metal difference.
        offset = next(at for at in range(8, len(self.stream))
                      if self.stream[at:at + 5] == b"K" + struct.pack("<I", 72)
                      and self.stream[at + 45:at + 109].isalnum())
        payload = bytearray(self.stream[offset + 37:offset + 109])
        payload[8] ^= 1  # the frame digest that follows the extent
        other = (self.stream[:offset + 5] + hashlib.sha256(payload).digest() + bytes(payload) +
                 self.stream[offset + 109:])
        report = self.run_replay("frame", self.acquired("frame-in", other), self.metal)
        self.assertEqual((report["result"], report["replay"]["issue"]["kind"],
                          report["frame_end"]), ("different", "frame_divergence", presented))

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
        last, unordered = len(self.calls) - 1, "does not hold the observed calls in order"
        other = next(at for at, call in enumerate(self.calls)
                     if call.site != self.calls[0].site)
        renumbered = self.calls[-1].invocation + 1
        for name, stream, issue, expected in (
                ("short", self.stream, shorter, "does not end at the first issue"),
                ("no-last", without_call(self.stream, len(self.calls) - 1), self.issue,
                 "does not end at the first issue"),
                ("no-earlier", without_call(self.stream, 1), self.issue, unordered),
                ("swapped", with_words(self.stream, {
                    (0, 1): self.calls[other].site, (other, 1): self.calls[0].site}),
                 self.issue, unordered),
                # Another call of the same site in place of the last one.
                ("other-call", with_words(self.stream, {(last, 0): renumbered}),
                 dict(self.issue, invocation=renumbered), unordered),
                ("old-format", b"EU4SCN1\n" + self.stream[8:], self.issue, None)):
            with self.subTest(name):
                source = self.acquired(name, stream, issue)
                observation = json.loads((source / "observation.json").read_text())
                check = functools.partial(
                    shadow_evidence.check_scenario, observation["artifacts"],
                    observation["gl_shadow"], source)
                if expected is None:
                    expected, unreadable = "recorded in format EU4SCN1; record it again", []
                    check(unreadable)
                    self.assertEqual(unreadable,
                                     [f"the replay scenario is unreadable: {expected}"])
                else:
                    with self.assertRaisesRegex(shadow_evidence.Rejected, expected):
                        check([])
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
        stream = (b"EU4SCN2\n" + b"K" +
                  struct.pack("<I32s", 8, hashlib.sha256(payload).digest()) + payload +
                  b"B" + struct.pack("<III", 8, 1, 0) +
                  record("C", 0xFFFFFFFF, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0) +
                  record("m", 0, 0x1000) + record("E", 0xFFFFFFFF, 1))
        source = self.acquired("occupied", stream, dict(self.issue, invocation=1),
                               scenario.parse(stream))
        report = self.run_replay("occupied-out", source, self.library)
        self.assertEqual((report["result"], report["placements"]), ("incomplete", 8))
        self.assertIn("occupied", report["replay"]["reason"])
        # Only a report on every verified call and presentation passes, only an
        # occupied address is tried again, and all attempts share one deadline.
        source, host = self.acquired("scripted"), self.scratch / "scripted-host"
        clean = """echo '{"status": "clean", "replayed": %d, "matched_presents": %d}'"""
        for script, result in ((clean % (6, 1), "passed"), (clean % (5, 1), "incomplete"),
                               (clean % (6, 0), "incomplete"), ("exit 3", "incomplete"),
                               ("sleep 1; exit 75", "late")):
            with self.subTest(script):
                host.write_text(f"#!/bin/sh\n{script}\n")
                host.chmod(0o755)
                run = (hashlib.sha256(script.encode()).hexdigest(), source, self.library)
                if result == "late":
                    with self.assertRaises(TimeoutError):
                        self.run_replay(*run, binary=host, timeout=1.5)
                    continue
                report = self.run_replay(*run, binary=host)
                self.assertEqual((report["result"], report["placements"]), (result, 1))


if __name__ == "__main__":
    unittest.main()
