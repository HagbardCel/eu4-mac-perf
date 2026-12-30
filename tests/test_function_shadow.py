"""Native GL shadow and stop-and-replay controls."""
import base64
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import socket
import struct
import sys
import time
import unittest

from tests import support
from tools import process
from tools.evidence import EvidenceError
from validation import function_shadow as shadow


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _region(size, *fields):
    data = bytearray(size)
    for offset, kind, value in fields:
        struct.pack_into("<" + kind, data, offset, value)
    return _b64(data)


def _seed(test):
    root = support.scratch(test)
    seed, doc = support.ordered_fixture(root / "source")
    resources = {
        "vertices": bytes(48),
        "indices": struct.pack("<3H", 0, 1, 2),
        "vertex-source": support.FILL_VERTEX,
        "fragment-source": b"#version 120\nvoid main() { gl_FragColor = vec4(1,0,0,1); }\n",
    }
    for key, data in resources.items():
        support.add_resource(seed, doc, key, data)
    doc["targets"] = [support.ordered_target("out")]
    doc["programs"] = [{"id": "fill", "vertex": {"source": "vertex-source"},
                        "fragment": {"source": "fragment-source"}}]
    doc["operations"] = [support.draw_operation(
        "out", "fill", attributes=[support.attribute(buffer="vertices")],
        draw={"mode": 4, "first": 0, "count": 3, "indexed": True, "base_vertex": 3,
              "index_type": 5123, "index_buffer": "indices", "index_offset": 0,
              "instance_count": 1})]
    doc["output"] = "out"
    support.write_workload(seed, doc)
    return root, seed


def _calls():
    return [
        {"sequence": 0, "call": "begin", "engine": {
            "master": _region(0x171, (8, "I", 4), (0x68, "I", 3), (0x70, "Q", 1),
                              (0x130, "Q", 1), (0x160, "I", 8), (0x128, "B", 1),
                              (0x34, "I", 0x12345678)),
            "shader": _region(0x34, (0x10, "Q", 1), (0x18, "I", 1)),
            "vertex": _region(12, (0, "I", 8), (4, "I", 6), (8, "I", 1)),
            "attribute": _region(0x28, (0x10, "I", 2), (0x14, "I", 5126)),
        }},
        {"sequence": 1, "call": "_GfxUpdateVertexBuffer", "count": 3, "mode": 1, "offset": 24,
         "data": _b64(struct.pack("<6f", -1, -1, 3, -1, -1, 3))},
        {"sequence": 2, "call": "_GfxDrawIndexed", "count": 3, "base_vertex": 3},
        {"sequence": 3, "call": "_GfxPresent"},
        {"sequence": 4, "call": "_GfxDrawIndexed", "count": 0, "base_vertex": 3},
        {"sequence": 5, "call": "_GfxPresent"},
    ]


class FunctionShadowTests(unittest.TestCase):
    def setUp(self):
        self.host = support.build("x86_64") / "eu4-live-host"
        if not self.host.is_file():
            self.skipTest("build the x86-64 native live host")
        self.root, self.seed = _seed(self)

    def source(self, invoke, *, mutation=None, seen=None):
        before = None
        presentation = 3000
        for call in _calls():
            issued = copy.deepcopy(call)
            if mutation == "upload" and call["sequence"] == 1:
                issued["data"] = _b64(bytes(24))
            if mutation == "draw" and call["sequence"] == 2:
                issued["base_vertex"] = 0
            result = invoke(issued)
            self.assertEqual(result["status"], "observed", result)
            after = result["observation"]
            if mutation == "cpu" and call["sequence"] == 1:
                data = bytearray(base64.b64decode(after["engine"]["master"]))
                data[0x34] ^= 0x10
                after["engine"]["master"] = _b64(data)
            if seen is not None:
                seen.append(call["sequence"])
            if call["call"] == "_GfxPresent":
                presentation += 1
            yield {"input": call, "before": before, "after": after,
                   "boundary": {"thread": 1, "owner": "native-control",
                                "presentation": presentation}}
            before = after

    def test_native_source_and_shadow_share_one_call_stream(self):
        with shadow.worker(self.host, self.seed, time.monotonic() + 30, control=True) as original:
            result = shadow.compare(self.seed, self.source(original), self.root / "match",
                                    host=self.host)
        self.assertEqual(result, {"status": "compared", "calls": 5})
        self.assertFalse((self.root / "match/case.json").exists())

    def test_first_native_mismatch_stops_admission_and_replays(self):
        for mutation, sequence, region, field in (
                ("cpu", 1, "engine", "master"),
                ("upload", 1, "resources", "vertices"),
                ("draw", 2, "resources", "color_bgra")):
            with self.subTest(mutation=mutation):
                seen = []
                with shadow.worker(self.host, self.seed, time.monotonic() + 30,
                                   control=True) as original:
                    result = shadow.compare(self.seed, self.source(original, mutation=mutation,
                                                                    seen=seen),
                                            self.root / mutation, host=self.host)
                self.assertEqual(result["status"], "mismatch", result)
                self.assertEqual(result["sequence"], sequence)
                self.assertEqual(result["difference"]["region"], region)
                self.assertEqual(result["difference"]["field"], field)
                self.assertEqual(seen, list(range(sequence + 1)))
                case_path = self.root / mutation / "case.json"
                case = json.loads(case_path.read_bytes())
                self.assertEqual(len(case["calls"]), sequence + 1)
                replay = shadow.replay(case_path, host=self.host)
                self.assertTrue(replay["reproduced"], replay)
                case["provenance"]["host_sha256"] = "0" * 64
                case_path.write_text(json.dumps(case))
                with self.assertRaisesRegex(EvidenceError, "worker digest differs"):
                    shadow.replay(case_path, host=self.host)

    def test_unmatched_entry_does_not_execute_the_call(self):
        with shadow.worker(self.host, self.seed, time.monotonic() + 30, control=True) as original:
            rows = iter(self.source(original))
            def unpaired():
                yield next(rows)
                row = next(rows)
                row["before"] = copy.deepcopy(row["before"])
                row["before"]["state"]["attribute_enabled"] = False
                yield row
                self.fail("source advanced after the unpaired input")

            result = shadow.compare(self.seed, unpaired(), self.root / "unpaired", host=self.host)
        self.assertEqual(result["status"], "incomparable", result)
        self.assertEqual(result["sequence"], 1)
        self.assertFalse((self.root / "unpaired/case.json").exists())

    def test_duplex_source_gets_stop_after_case_is_available(self):
        source, supervisor = socket.socketpair()
        destination = self.root / "duplex"
        with source, supervisor, ThreadPoolExecutor(max_workers=1) as pool:
            channel = supervisor.fileno()
            command = [sys.executable, "-m", "validation.function_shadow", "compare",
                       "--source-fd", channel, "--seed", self.seed, "--out", destination,
                       "--host", self.host, "--timeout", "20"]
            job = pool.submit(process.run, command, timeout=30, handle_sigterm=False,
                              pass_fds=(channel,), on_spawn=supervisor.close)
            source.settimeout(20)
            with source.makefile("rb") as receipts, shadow.worker(
                    self.host, self.seed, time.monotonic() + 30, control=True) as original:
                for row in self.source(original, mutation="draw"):
                    sequence = row["input"]["sequence"]
                    source.sendall(json.dumps(row).encode() + b"\n")
                    reply = json.loads(receipts.readline())
                    if sequence == 2:
                        self.assertEqual(reply, {"sequence": 2, "status": "stop"})
                        self.assertTrue((destination / "case.json").is_file())
                        break
                    self.assertEqual(reply, {"sequence": sequence, "status": "continue"})
            result = job.result(timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "mismatch")

    def test_vertex_upload_uses_the_captured_buffer_seed(self):
        begin, update, *_ = _calls()
        def upload_scope(record):
            return {"engine": record["engine"], "resources": {"vertices": record["resources"]["vertices"]},
                    "state": {"array_buffer": int(record["state"]["array_buffer"]),
                              "attribute_enabled": [record["state"]["attribute_enabled"]],
                              "vertex_usage": record["state"]["vertex_usage"]}}

        with shadow.worker(self.host, self.seed, time.monotonic() + 30, control=True) as original:
            initial = upload_scope(original(begin)["observation"])
            updated = upload_scope(original(update)["observation"])
        boundary = {"thread": 1, "owner": "native-control", "presentation": 3001}
        rows = [{"input": {"sequence": 0, "call": "begin", "upload": initial},
                 "before": None, "after": initial, "boundary": boundary},
                {"input": update, "before": initial, "after": updated, "boundary": boundary}]
        result = shadow.compare(None, rows, self.root / "upload-scope", host=self.host)
        self.assertEqual(result, {"status": "compared", "calls": 1})
        control = shadow.compare(None, rows, self.root / "upload-control",
                                 host=self.host, perturb_upload=True)
        self.assertEqual(control["status"], "mismatch", control)
        self.assertEqual(control["difference"]["offset"], update["offset"])
        self.assertTrue(shadow.replay(self.root / "upload-control/case.json", host=self.host)["reproduced"])
