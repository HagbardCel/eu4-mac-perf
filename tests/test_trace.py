"""Bounded native trace request and observation admission.

The live launch is operator-authorized and outside the test suite. These tests
exercise the request validation and result admission with a fake LLDB process.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import unittest
from unittest import mock

from tests import support
from tools import trace


TARGET = json.loads(trace.TARGET.read_text())
MANIFEST = {"status": "observed", "image_base": 0x100000000,
            "returned": True, "caller": "caller",
            "registers": {"entry": {"rdi": 1}, "exit": {"rdi": 1}}}


def observation(spec: dict, *, status: str = "observed") -> dict:
    rva = int(spec["rva"], 16)
    memory = {
        phase: {record["name"]: {"bytes": "00" * record["size"]}
                for record in spec["memory"]}
        for phase in ("entry", "exit")}
    return dict(MANIFEST, status=status,
                launch={"executable": spec["exe"]},
                function={"frame": spec["function"], "entry_rva": spec["rva"],
                          "frame_pc": 0x100000000 + rva},
                memory=memory)


class TraceRequestTests(unittest.TestCase):
    def test_memory_selector_parsing(self):
        self.assertEqual(trace._memory_spec("context=rdi:0:304:indirect"),
                         {"name": "context", "source": "rdi", "offset": 0,
                          "size": 304, "indirection": True})
        self.assertEqual(trace._memory_spec("buffer=rsi:0:8"),
                         {"name": "buffer", "source": "rsi", "offset": 0,
                          "size": 8, "indirection": False})
        for value in ("context", "context=rdi", "context=rdi:x:8",
                      "context=rdi:0:0", "=rdi:0:8"):
            with self.subTest(value=value), self.assertRaises(Exception):
                trace._memory_spec(value)

    def test_observation_admission(self):
        request = {"executable": "/pinned/eu4", "function": "GfxSetConstantBuffer",
                   "rva": "0x15ec36a",
                   "memory": [{"name": "context", "size": 304}]}
        document = trace._admit(observation({"exe": "/pinned/eu4",
                                             "function": "GfxSetConstantBuffer",
                                             "rva": "0x15ec36a",
                                             "memory": request["memory"]}),
                                request, Path("/tmp"))
        self.assertEqual(document["status"], "observed")
        refused = observation({"exe": "/pinned/eu4",
                               "function": "GfxSetConstantBuffer",
                               "rva": "0x15ec36a",
                               "memory": request["memory"]})
        refused["function"]["frame"] = "other"
        with self.assertRaises(trace.TraceError):
            trace._admit(refused, request, Path("/tmp"))
        refused = observation({"exe": "/pinned/eu4",
                               "function": "GfxSetConstantBuffer",
                               "rva": "0x15ec36a",
                               "memory": request["memory"]})
        refused["function"]["frame_pc"] = 0x100000000
        with self.assertRaises(trace.TraceError):
            trace._admit(refused, request, Path("/tmp"))

    def test_identity_and_isolation_are_refused_before_launch(self):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(b"not the pinned image")
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        with mock.patch.object(trace.subprocess, "Popen") as spawned, \
                mock.patch.object(trace, "sha256_file", return_value="0" * 64):
            with self.assertRaisesRegex(trace.TraceError, "identity"):
                trace.observe(exe, "GfxSetConstantBuffer", "0x15ec36a",
                              registers=["rdi"], memory=[],
                              placement=placement, isolate=isolate,
                              window_pos="1755,27", display_name="EU4 Test",
                              display_id="8", window_size="1728x1117",
                              margin="27", timeout=1, out=root / "out")
            spawned.assert_not_called()

    def test_a_bounded_launch_writes_only_the_observation(self):
        root = support.scratch(self)
        exe = root / "eu4"
        exe.write_bytes(b"pinned")
        placement = root / "placement.dylib"
        isolate = root / "isolate.dylib"
        for path in (placement, isolate):
            path.write_bytes(b"library")
        def digest(path):
            return TARGET["sha256"] if Path(path).resolve() == exe.resolve() else "a" * 64
        class Fake:
            pid = 123
            def communicate(self, timeout=None):
                spec = json.loads(Path(environment["EU4_TRACE_SPEC"]).read_text())
                Path(spec["out"]).write_text(json.dumps(observation(spec)))
                return "", ""
        environment = {}
        def spawn(command, **options):
            environment.update(options["env"])
            return Fake()
        with mock.patch.object(trace, "sha256_file", side_effect=digest), \
                mock.patch.object(trace.subprocess, "Popen", side_effect=spawn):
            document = trace.observe(
                exe, "GfxSetConstantBuffer", "0x15ec36a", registers=["rdi"],
                memory=[{"name": "context", "source": "rdi", "offset": 0,
                         "size": 304, "indirection": True}],
                placement=placement, isolate=isolate, window_pos="1755,27",
                display_name="EU4 Test", display_id="8",
                window_size="1728x1117", margin="27", timeout=5,
                out=root / "out")
        self.assertEqual(document["status"], "observed")
        self.assertTrue((root / "out/request.json").is_file())
        self.assertTrue((root / "out/observation.json").is_file())
        request = json.loads((root / "out/request.json").read_text())
        self.assertIn("SDL_VIDEO_WINDOW_POS", request["environment"])
        self.assertEqual(request["executable_sha256"], TARGET["sha256"])


if __name__ == "__main__":
    unittest.main()
