#!/usr/bin/env python3
"""Portable tests for the L3.2a draw packet and draw capture reader."""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))
sys.path.insert(0, str(ROOT))

import eu4_gfx_draw_packet as packet_builder  # noqa: E402
import eu4_gfx_op_capture as capture  # noqa: E402
import automation.live_gfx as live_gfx  # noqa: E402
from automation import gfx_packet_validation as validation  # noqa: E402

BASE_CAPTURE = ROOT / "analysis" / "gfx-ops" / "v0" / "capture"
DRAW_RVA = "0x15ea789"
CALLER = 0xEDFCD1
DIGEST = "a" * 64
REQUIRED = {"required_inputs": [
    "vertex_buffer_bindings", "vertex_buffer_contents", "matrix_constant",
]}


def _master(mode: int = 5, count: int = 4, shader: int = 0x1234) -> bytes:
    raw = bytearray(0x171)
    struct.pack_into("<i", raw, 0x08, mode)
    struct.pack_into("<i", raw, 0x64, count)
    struct.pack_into("<Q", raw, 0x70, shader)
    struct.pack_into("<i", raw, 0xA0, 800)
    struct.pack_into("<i", raw, 0xA4, 600)
    struct.pack_into("<i", raw, 0xAC, 600)
    struct.pack_into("<i", raw, 0xB0, 800)
    return bytes(raw)


VB_HEADER = 0x60000125A750
VB_HEADER_2 = 0x60000125A760
CB_HEADER = 0x60000125A580
VB_BYTES = bytes(range(96))
CB_BYTES = bytes(range(64))


def _full_master() -> bytes:
    raw = bytearray(_master())
    struct.pack_into("<I", raw, 0xC8, 4)
    struct.pack_into("<Q", raw, 0xD0, CB_HEADER)
    struct.pack_into("<Q", raw, 0x130, VB_HEADER)
    struct.pack_into("<I", raw, 0x150, 0)
    struct.pack_into("<I", raw, 0x160, 24)
    return bytes(raw)


def _resource_row(
    call_id: int, symbol: str, rva: str, **fields
) -> dict:
    row = {
        "schema": "gfx-op/v0",
        "call_id": call_id,
        "completion_seq": call_id - 2,
        "symbol": symbol,
        "rva": rva,
        "thread_id": 7,
        "caller_rva": CALLER,
        "caller_known": True,
        "overlap": False,
        "fields_ok": True,
        "output_base_non_null": False,
        "input_size": 0,
        "output_size": 0,
        "input_hex": "",
        "output_hex": "",
        "return": None,
    }
    row.update(fields)
    return row


def _draw_row(
    call_id: int,
    *,
    mode: int = 5,
    raw_count: int = 0,
    effective: int = 4,
    qualified: bool = True,
    primitive_enum: int = 4,
    payload: str | None = "payloads/4-4.bin",
) -> dict:
    return {
        "schema": "gfx-op/v0",
        "call_id": call_id,
        "completion_seq": 1,
        "symbol": "_GfxDraw",
        "rva": DRAW_RVA,
        "thread_id": 7,
        "caller_rva": CALLER,
        "caller_known": True,
        "overlap": False,
        "fields_ok": True,
        "output_base_non_null": False,
        "input_size": 32,
        "output_size": 0,
        "input_hex": ("00" * 32),
        "output_hex": "",
        "return": None,
        "kind": "draw",
        "contents_known": False,
        "mode": mode,
        "raw_count": raw_count,
        "first": 0,
        "effective_count": effective,
        "count_source": "master" if raw_count <= 0 else "esi",
        "shader_non_null": True,
        "master_complete": True,
        "caller_match": True,
        "qualified": qualified,
        "primitive_enum": primitive_enum,
        "primitive_call_id": 3,
        "payload": {"size": 0x171, "file": payload} if payload else None,
    }


def _write_capture(
    directory: Path,
    *,
    rows: list[dict],
    summary_overrides: dict | None = None,
    payload: bytes | None = None,
    payload_path: str = "payloads/4-4.bin",
    payloads: dict[str, bytes] | None = None,
    targets: list[dict] | None = None,
) -> Path:
    target = directory / "capture"
    shutil.copytree(BASE_CAPTURE, target)
    for name in ("operations.jsonl", "operations-summary.json"):
        (target / name).unlink(missing_ok=True)
    payload_dir = target / "payloads"
    if payload_dir.exists():
        shutil.rmtree(payload_dir)
    payload_dir.mkdir()
    metadata = json.loads((target / "metadata.json").read_text())
    if payload is not None:
        (target / payload_path).write_bytes(payload)
    for name, data in (payloads or {}).items():
        (target / name).write_bytes(data)
    (target / "operations.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows)
    )
    init_call_id = 2
    for line in (target / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        if event.get("site") == "init" and event.get("phase") == "exit":
            init_call_id = event["call_id"]
    summary = {
        "schema": "gfx-op-summary/v0",
        "recorder_version": "1",
        "session": metadata["session"],
        "pid": metadata["pid"],
        "executable_sha256": metadata["executable_sha256"],
        "image_base": metadata["image_base"],
        "enabled": True,
        "targets": targets or [
            {"symbol": "_GfxDraw", "rva": DRAW_RVA, "length": 6,
             "relocation": "safe"},
            {"symbol": "_GfxSetPrimitiveType", "rva": "0x15ea76f", "length": 5,
             "relocation": "safe"},
        ],
        "max_events": 1024,
        "capacity": 1024,
        "duration_ms": 10000,
        "retention": "state",
        "stop_policy": "target_draw",
        "observed": max(3, len(rows)),
        "state": "sealed",
        "events": len(rows),
        "integrity_ok": True,
        "records_copied": True,
        "overlaps": 0,
        "refused": 0,
        "unmatched": 0,
        "unavailable": 0,
        "overflow": 0,
        "in_flight": 0,
        "init_seen": True,
        "init_call_id": init_call_id,
        "target_draw_caller": CALLER,
        "target_draw_qualified": True,
        "target_draw_call_id": 4,
        "draw_observed": 3,
        "draw_at_caller": 2,
        "draw_qualified": 1,
        "retention_budget_exhausted": False,
        "payload_gaps": 0,
        "primitive_sets": 2,
        "draw_caller_overflow": 0,
        "first_event_ms": 0,
        "last_event_ms": 10,
        "draw_modes": [0, 0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        "draw_counts": {"zero": 1, "one": 0, "two": 1, "at_least_three": 1},
        "draw_callers": [{"rva": CALLER, "count": 2}],
        "coverage": {"events": len(rows), "observed": 3, "overlaps": 0},
        "reason": "",
    }
    if summary_overrides:
        summary.update(summary_overrides)
    (target / "operations-summary.json").write_text(json.dumps(summary) + "\n")
    return target


class DrawPacketTests(unittest.TestCase):
    def test_qualified_skeleton_is_incomplete_with_real_parameters(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            capture_dir = _write_capture(
                directory, rows=[_draw_row(4)], payload=_master()
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "incomplete")
            self.assertFalse(packet["packet_ready"])
            self.assertTrue(packet["target"]["qualified"])
            self.assertEqual(packet["target"]["mode"], 5)
            self.assertEqual(packet["target"]["effective_count"], 4)
            self.assertEqual(packet["target"]["caller_rva"], "0xedfcd1")
            self.assertEqual(packet["target"]["primitive_enum"], 4)
            self.assertIn("shader_identity", packet["missing"])
            self.assertIn("texture_slot_0_contents", packet["missing"])
            self.assertIn("matrix_constant", packet["missing"])
            self.assertEqual(
                packet["inputs"]["primitive_semantics"]["status"], "established"
            )
            self.assertEqual(
                packet["inputs"]["viewport"]["value"]["gl_viewport"],
                {"x": 0, "y": 0, "width": 800, "height": 600},
            )
            self.assertEqual(packet["provenance"]["session"],
                             capture.load_capture(capture_dir).session)

    def test_no_qualifying_draw_reports_observed_callsites(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4, mode=4, effective=2, qualified=False)],
                payload=_master(mode=4, count=2),
                summary_overrides={
                    "target_draw_qualified": False,
                    "draw_qualified": 0,
                    "draw_modes": [0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                    "draw_counts": {"zero": 0, "one": 0, "two": 3,
                                    "at_least_three": 0},
                },
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "draw_not_qualified")
            self.assertFalse(packet["packet_ready"])
            self.assertEqual(packet["diagnostics"]["observed_draws"], 3)
            self.assertEqual(packet["diagnostics"]["modes"], {"4": 3})
            self.assertEqual(packet["diagnostics"]["callers"][0]["rva"], CALLER)
            self.assertIn("draw_invocation", packet["missing"])

    def test_zero_retained_draws_is_draw_not_qualified(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[],
                summary_overrides={
                    "events": 0,
                    "observed": 4,
                    "target_draw_qualified": False,
                    "target_draw_call_id": 0,
                    "draw_observed": 4,
                    "draw_at_caller": 2,
                    "draw_qualified": 0,
                    "draw_modes": [0, 0, 0, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                    "draw_counts": {"zero": 0, "one": 0, "two": 0,
                                    "at_least_three": 4},
                },
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "draw_not_qualified")
            self.assertEqual(packet["target"]["qualified"], False)
            self.assertEqual(packet["diagnostics"]["retained_draws"], 0)
            self.assertEqual(packet["diagnostics"]["observed_draws"], 4)

    def test_retention_budget_is_unavailable_not_nonqualified(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4, qualified=False, effective=2)],
                payload=_master(count=2),
                summary_overrides={
                    "target_draw_qualified": False,
                    "retention_budget_exhausted": True,
                },
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "retention_budget")

    def test_primitive_mapping_mismatch_is_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4, primitive_enum=3)],
                payload=_master(),
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unsupported")
            self.assertEqual(packet["reason"], "primitive_table_mismatch")
            self.assertEqual(
                packet["inputs"]["primitive_semantics"]["status"], "unsupported"
            )

    def test_positive_incoming_count_overrides_master_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4, raw_count=3, effective=3)],
                payload=_master(count=4),
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "incomplete")
            self.assertEqual(packet["target"]["effective_count"], 3)
            self.assertEqual(packet["target"]["raw_count"], 3)
            self.assertEqual(packet["target"]["count_source"], "esi")

    def test_nonpositive_incoming_count_uses_master_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4, raw_count=-1, effective=4)],
                payload=_master(count=4),
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "incomplete")
            self.assertEqual(packet["target"]["effective_count"], 4)
            self.assertEqual(packet["target"]["count_source"], "master")

    def test_inconsistent_count_source_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = _draw_row(4, raw_count=3, effective=3)
            row["count_source"] = "master"
            capture_dir = _write_capture(
                Path(tmp), rows=[row], payload=_master(count=4)
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "draw_meta_mismatch")

    def test_qualified_record_without_summary_target_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4)],
                payload=_master(),
                summary_overrides={
                    "target_draw_qualified": False,
                    "target_draw_call_id": 0,
                },
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "op_draw_qualified_without_target")
            with self.assertRaises(capture.CaptureIncomplete) as caught:
                capture.load_capture(capture_dir)
            self.assertEqual(
                caught.exception.reason, "op_draw_qualified_without_target"
            )

    def test_summary_target_call_id_mismatch_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4)],
                payload=_master(),
                summary_overrides={"target_draw_call_id": 99},
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "op_draw_qualified_call_id")

    def test_meta_master_contradiction_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = _draw_row(4)
            row["effective_count"] = 9
            capture_dir = _write_capture(
                Path(tmp), rows=[row], payload=_master()
            )
            packet = packet_builder.build_packet(capture_dir)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "draw_meta_mismatch")

    def test_wrong_caller_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp), rows=[_draw_row(4)], payload=_master()
            )
            packet = packet_builder.build_packet(capture_dir, expected_caller=0x1234)
            self.assertEqual(packet["status"], "unavailable")
            self.assertEqual(packet["reason"], "caller_mismatch")

    def test_packet_cli_writes_incomplete_packet_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            capture_dir = _write_capture(
                directory, rows=[_draw_row(4)], payload=_master()
            )
            output = directory / "packet"
            result = live_gfx.main(
                [
                    "packet",
                    "--capture",
                    str(capture_dir),
                    "--output",
                    str(output),
                    "--caller-rva",
                    "0xedfcd1",
                ]
            )
            self.assertEqual(result, live_gfx.EXIT_INCOMPLETE)
            packet = json.loads((output / "draw-packet.json").read_text())
            self.assertEqual(packet["status"], "incomplete")
            self.assertTrue((output / "payloads" / "4-draw.bin").is_file())
            self.assertIn(
                "payloads/4-draw.bin", packet["provenance"]["source_hashes"]
            )
            with self.assertRaises(packet_builder.PacketError):
                packet_builder.write_packet(capture_dir, output)

    def _full_capture(self, directory: Path) -> Path:
        draw = _draw_row(6, payload="payloads/6-6.bin")
        draw.update({"completion_seq": 4, "primitive_call_id": 5,
                     "constant_slot0_vec4": 4, "constant_slot0_header": CB_HEADER,
                     "constant_slot0_match": True, "constant_slot0_call_id": 4})
        def vb(call, resource_id, header, path, seq=1):
            return _resource_row(
                call, "_GfxCreateVertexBuffer", "0x15ebcb3",
                kind="vertex_buffer_create", resource_id=resource_id,
                completion_seq=seq, contents_known=True, count=4, stride=24,
                usage=0, header_non_null=True, header=header,
                payload={"size": len(VB_BYTES), "file": path},
            )

        rows = [
            vb(3, "vb_1", VB_HEADER, "payloads/3-1.bin"),
            _resource_row(
                4,
                "_GfxSetConstantBuffer",
                "0x15ec36a",
                kind="constant_set",
                resource_id="cb_1",
                contents_known=True,
                slot=0,
                selector=16,
                header=CB_HEADER,
                data_ptr=0x60000125A5C0,
                data_size=64,
                vec4_count=4,
                payload={"size": len(CB_BYTES), "file": "payloads/4-1.bin"},
            ),
            _resource_row(
                5,
                "_GfxSetPrimitiveType",
                "0x15ea76f",
                kind="primitive_set",
                primitive_enum=4,
            ),
            draw,
            vb(7, "vb_2", VB_HEADER_2, "payloads/7-1.bin", 5),
            _resource_row(
                8, "_GfxUpdateVertexBuffer", "0x15ebd00",
                kind="vertex_buffer_update", resource_id="vb_1",
                completion_seq=6, contents_known=True, partial=0, offset=0,
                payload={"size": len(VB_BYTES), "file": "payloads/8-1.bin"},
            ),
        ]
        return _write_capture(
            directory,
            rows=rows,
            payload=_full_master(),
            payload_path="payloads/6-6.bin",
            payloads={
                "payloads/3-1.bin": VB_BYTES,
                "payloads/4-1.bin": CB_BYTES,
                "payloads/7-1.bin": VB_BYTES,
                "payloads/8-1.bin": VB_BYTES,
            },
            targets=[
                {"symbol": "_GfxDraw", "rva": DRAW_RVA, "length": 6,
                 "relocation": "safe"},
                {"symbol": "_GfxSetPrimitiveType", "rva": "0x15ea76f",
                 "length": 5, "relocation": "safe"},
                {"symbol": "_GfxCreateVertexBuffer", "rva": "0x15ebcb3",
                 "length": 6, "relocation": "safe"},
                {"symbol": "_GfxSetConstantBuffer", "rva": "0x15ec36a",
                 "length": 9, "relocation": "safe"},
                {"symbol": "_GfxUpdateVertexBuffer", "rva": "0x15ebd00",
                 "length": 6, "relocation": "safe"},
            ],
            summary_overrides={
                "target_draw_call_id": 6,
                "draw_observed": len(rows),
                "draw_qualified": 1,
            },
        )

    def test_packet_round_trip_covers_all_seven_validators(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            capture_dir = self._full_capture(directory)
            output = directory / "packet"
            packet_builder.write_packet(capture_dir, output)
            packet = json.loads((output / "draw-packet.json").read_text())
            self.assertEqual((output / "payloads" / "vb_1.bin").read_bytes(),
                             VB_BYTES)
            self.assertEqual((output / "payloads" / "matrix.bin").read_bytes(),
                             CB_BYTES)
            for name in ("vertex_buffer_bindings", "vertex_buffer_contents",
                         "matrix_constant"):
                self.assertEqual(packet["inputs"][name]["status"],
                                 "established", name)
            self.assertNotIn("matrix_constant", packet["missing"])
            buffer = packet["inputs"]["vertex_buffer_contents"]["value"][
                "buffers"
            ][0]
            self.assertEqual(buffer["resource_id"], "vb_1")
            self.assertEqual(buffer["count"], 4)
            self.assertEqual(buffer["stride"], 24)
            self.assertEqual(buffer["sidecar"], "payloads/vb_1.bin")
            matrix = packet["inputs"]["matrix_constant"]["value"]
            self.assertEqual(matrix["hex"], CB_BYTES.hex())
            self.assertTrue(matrix["draw_time_match"])
            self.assertEqual(matrix["last_call_id"], 4)
            hashes = packet["provenance"]["source_hashes"]
            self.assertIn("payloads/vb_1.bin", hashes)
            self.assertIn("payloads/matrix.bin", hashes)
            ctx, error = validation.validate_capture(
                capture_dir, DIGEST, {"library_sha256": DIGEST}
            )
            self.assertIsNone(error, error)
            table = "analysis/qualification/v0/primitive-table.evidence.json"
            ctx["manifest_members"] = {
                table: hashlib.sha256((ROOT / table).read_bytes()).hexdigest()
            }
            required = [
                "draw_invocation", "primitive_semantics", "viewport",
                "render_target", "vertex_buffer_bindings",
                "vertex_buffer_contents", "matrix_constant",
            ]
            validated, error = validation.validate_packet(
                packet, output, ctx, {"required_inputs": required}
            )
            self.assertIsNone(error, error)
            self.assertEqual(set(validated["established"]), set(required))
            self.assertEqual(validated["missing"], [])
            self.assertEqual(validated["provisional"], [])

    def test_semantic_binding_mutations_are_rejected(self) -> None:
        table = "analysis/qualification/v0/primitive-table.evidence.json"
        ctx_extra = {"manifest_members": {
            table: hashlib.sha256((ROOT / table).read_bytes()).hexdigest()}}

        def primitive_enum(packet, _output):
            packet["inputs"]["primitive_semantics"]["value"]["engine_enum"] = 3

        def primitive_identity(packet, _output):
            next(item for item in packet["inputs"]["primitive_semantics"]
                 ["evidence"] if item["type"] == "primitive_set")["call_id"] = 6

        def viewport(packet, _output):
            packet["inputs"]["viewport"]["value"]["gl_viewport"]["x"] = 1

        def render_target(packet, _output):
            packet["inputs"]["render_target"]["value"]["observed"][
                "master_render_target"] = 1

        def draw_invocation(packet, _output):
            packet["inputs"]["draw_invocation"]["value"]["call_id"] = 5

        cases = [
            ("primitive_enum", primitive_enum, "primitive_semantics",
             "enum differs"),
            ("primitive_identity", primitive_identity, "primitive_semantics",
             "not a _GfxSetPrimitiveType record"),
            ("viewport", viewport, "viewport", "GL rectangle differs"),
            ("render_target", render_target, "render_target",
             "observed target differs"),
            ("draw_invocation", draw_invocation, "draw_invocation",
             "call id differs"),
        ]
        for label, mutate, field, expected in cases:
            with self.subTest(label):
                validated, error = self._validate_mutation(
                    mutate, required={"required_inputs": [field]},
                    ctx_extra=ctx_extra)
                self.assertIsNone(validated)
                self.assertIn(expected, error or "")

    def _validate_mutation(self, mutate, *, packet_ready: bool = False,
                           required: dict | None = None,
                           ctx_extra: dict | None = None):
        """Apply *mutate* to a fresh packet built from synthetic original
        observations, then validate it."""
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            capture_dir = self._full_capture(directory)
            output = directory / "packet"
            result = packet_builder.write_packet(capture_dir, output)
            result["packet"]["packet_ready"] = packet_ready
            mutate(result["packet"], output)
            ctx, error = validation.validate_capture(
                capture_dir, DIGEST, {"library_sha256": DIGEST}
            )
            self.assertIsNone(error, error)
            if ctx_extra:
                ctx.update(ctx_extra)
            return validation.validate_packet(
                result["packet"], output, ctx, required or REQUIRED
            )

    def test_draw_packet_rejects_unbound_original_observations(self):
        def matrix_value(packet):
            return packet["inputs"]["matrix_constant"]["value"]

        def forged_matrix(packet, output):
            forged = b"\xff" * 64
            (output / "payloads" / "matrix.bin").write_bytes(forged)
            matrix_value(packet)["hex"] = forged.hex()
            matrix_value(packet)["sha256"] = hashlib.sha256(forged).hexdigest()

        def wrong_constant_call(packet, _output):
            matrix_value(packet)["last_call_id"] = 3

        def draw_time_contents(packet, _output):
            packet["inputs"]["vertex_buffer_contents"]["value"]["buffers"][0][
                "method"
            ] = "draw_time"

        def unknown_binding(packet, _output):
            packet["inputs"]["vertex_buffer_bindings"]["value"]["slots"][0][
                "resource_id"
            ] = "vb_missing"

        def foreign_contents(packet, _output):
            packet["inputs"]["vertex_buffer_contents"]["value"]["buffers"][0][
                "resource_id"
            ] = "vb_2"

        def unrelated_original_record(packet, output):
            forged = b"\x11" * len(VB_BYTES)
            (output / "payloads" / "unrelated.bin").write_bytes(forged)
            evidence = next(
                item
                for item in packet["inputs"]["vertex_buffer_contents"]["evidence"]
                if item["type"] == "resource_observation"
            )
            evidence["payload"] = "payloads/unrelated.bin"
            evidence["sha256"] = hashlib.sha256(forged).hexdigest()
            evidence["size"] = len(forged)

        def only_draw_record_contents(packet, _output):
            packet["inputs"]["vertex_buffer_contents"]["evidence"] = [
                {"type": "draw_record", "call_id": 6}]

        def post_draw_contents(packet, _output):
            evidence = next(
                item
                for item in packet["inputs"]["vertex_buffer_contents"]["evidence"]
                if item["type"] == "resource_observation"
            )
            evidence.update({"call_id": 8, "symbol": "_GfxUpdateVertexBuffer",
                             "resource_id": "vb_1",
                             "payload": "payloads/8-1.bin"})

        def cross_resource_contents(packet, _output):
            evidence = next(
                item
                for item in packet["inputs"]["vertex_buffer_contents"]["evidence"]
                if item["type"] == "resource_observation"
            )
            evidence["call_id"] = 7
            evidence["resource_id"] = "vb_2"

        def modified_draw_snapshot(packet, output):
            altered = bytearray(_full_master())
            altered[0x08] = 4
            (output / "payloads" / "6-draw.bin").write_bytes(bytes(altered))
            evidence = next(
                item
                for item in packet["inputs"]["vertex_buffer_bindings"]["evidence"]
                if item["type"] == "draw_snapshot"
            )
            evidence["payload"] = "payloads/6-draw.bin"
            evidence["sha256"] = hashlib.sha256(bytes(altered)).hexdigest()
            evidence["size"] = len(altered)

        def snapshot_evidence(packet) -> dict:
            return next(
                item
                for item in packet["inputs"]["vertex_buffer_bindings"]["evidence"]
                if item["type"] == "draw_snapshot"
            )

        def incorrect_payload_range(packet, _output):
            evidence = snapshot_evidence(packet)
            evidence["offset"] = 0
            evidence["length"] = 0x172

        def invalid_packet_snapshot(packet, _output):
            snapshot_evidence(packet)["sha256"] = "0" * 64

        def absolute_payload_path(packet, _output):
            snapshot_evidence(packet)["payload"] = "/tmp/escape.bin"

        def escaping_payload_path(packet, _output):
            snapshot_evidence(packet)["payload"] = "../escape.bin"

        with self.subTest("missing_matrix"):
            def omit_matrix(packet, _output):
                packet["inputs"]["matrix_constant"]["status"] = "missing"
            validated, error = self._validate_mutation(omit_matrix)
            self.assertIsNone(error, error)
            self.assertEqual(validated["missing"], ["matrix_constant"])
            self.assertEqual(
                set(validated["established"]),
                {"vertex_buffer_bindings", "vertex_buffer_contents"},
            )
        for name, mutate, expected in [
            ("forged_matrix", forged_matrix, "original constant record"),
            ("wrong_constant_call", wrong_constant_call,
             "no original constant-buffer record"),
            ("draw_time_contents", draw_time_contents,
             "unsupported contents method"),
            ("unknown_binding", unknown_binding,
             "resource_id differs from its header"),
            ("foreign_contents", foreign_contents,
             "resource_id differs from the header's create record"),
            ("cross_resource_contents", cross_resource_contents,
             "evidence is not bound to resource vb_1"),
            ("only_draw_record_contents", only_draw_record_contents,
             "evidence is not bound to resource vb_1"),
            ("post_draw_contents", post_draw_contents,
             "evidence is not bound to resource vb_1"),
            ("unrelated_original_record", unrelated_original_record,
             "differs from the original operation"),
            ("modified_draw_snapshot", modified_draw_snapshot,
             "selected draw record"),
            ("incorrect_payload_range", incorrect_payload_range,
             "outside the selected draw payload"),
            ("invalid_packet_snapshot", invalid_packet_snapshot,
             "hash/size mismatch"),
            ("absolute_payload_path", absolute_payload_path,
             "payload is missing"),
            ("escaping_payload_path", escaping_payload_path,
             "payload is missing"),
        ]:
            with self.subTest(name):
                validated, error = self._validate_mutation(mutate)
                self.assertIsNone(validated)
                self.assertIn(expected, error or "")

SRC_BYTES = b"#version 150\n// captured shader source\n"
OBJ_BYTES = b"shader-object"
TEX_BYTES = b"texture-bytes"


class PacketValidationPolicyTests(unittest.TestCase):
    """Field evidence, semantic binding and false readiness.

    These consolidate the retired frozen-infrastructure suite against the
    maintained validator; there is no contract loading or campaign promotion.
    """

    def _fixture(self, directory: Path):
        specs = [
            (3, "_GfxInitializeTexture", "0x15ec100", "texture_1", TEX_BYTES, "texture_init"),
            (4, "_GfxAddVertexShader", "0x15ec200", "shader_1", SRC_BYTES, "shader_source"),
            (5, "_GfxAddVertexShader", "0x15ec200", "shader_2", SRC_BYTES, "shader_source"),
            (6, "_GfxSetShader", "0x15ec300", "shader_1", OBJ_BYTES, "shader_set"),
        ]
        rows = [
            _resource_row(call, symbol, rva, kind=kind, resource_id=resource_id,
                          completion_seq=index, contents_known=True,
                          payload={"size": len(data),
                                   "file": f"payloads/{call}-1.bin"})
            for index, (call, symbol, rva, resource_id, data, kind)
            in enumerate(specs, 1)
        ]
        draw = _draw_row(7, payload="payloads/7-7.bin")
        draw["completion_seq"] = 5
        rows.append(draw)
        capture = _write_capture(
            directory, rows=rows, payload=_master(),
            payload_path="payloads/7-7.bin",
            payloads={f"payloads/{call}-1.bin": data
                      for call, _, _, _, data, _ in specs},
            targets=[{"symbol": "_GfxDraw", "rva": DRAW_RVA, "length": 6,
                      "relocation": "safe"}] + [
                {"symbol": symbol, "rva": rva, "length": 6,
                 "relocation": "safe"}
                for symbol, rva in {s: r for _, s, r, *_ in specs}.items()],
            summary_overrides={"target_draw_call_id": 7, "draw_observed": len(rows), "draw_qualified": 1},
        )
        self._capture = capture
        output = directory / "packet"
        packet = packet_builder.write_packet(capture, output)["packet"]
        ctx, error = validation.validate_capture(
            capture, DIGEST, {"library_sha256": DIGEST})
        self.assertIsNone(error, error)
        return packet, output, ctx

    def _resource(self, call_id: int, symbol: str, resource_id: str) -> dict:
        data = {"_GfxInitializeTexture": TEX_BYTES,
                "_GfxAddVertexShader": SRC_BYTES,
                "_GfxSetShader": OBJ_BYTES}[symbol]
        return {"type": "resource_observation", "call_id": call_id,
                "symbol": symbol, "resource_id": resource_id,
                "payload": f"payloads/{call_id}-1.bin",
                "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}

    def _classify(self, packet, output, ctx, field, evidence):
        packet["inputs"][field] = {"status": "established", "value": {},
                                   "evidence": evidence}
        return validation.validate_packet(
            packet, output, dict(ctx), {"required_inputs": [field]})

    def test_field_evidence_classification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            packet, output, ctx = self._fixture(Path(tmp))
            payload = (self._capture / "payloads/7-7.bin").read_bytes()

            def snapshot(offset: int, length: int) -> dict:
                data = payload[offset:offset + length]
                name = f"payloads/snapshot-{offset:02x}-{length:02x}.bin"
                (self._capture / name).write_bytes(data)
                return {"type": "draw_snapshot", "call_id": 7, "payload": name,
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "size": len(data), "offset": offset, "length": length}

            draw = {"type": "draw_record", "call_id": 7}
            cases = [
                ("shader_identity", [draw, self._resource(6, "_GfxSetShader", "shader_1")], "provisional", None),
                ("shader_stage_sources", [self._resource(4, "_GfxAddVertexShader", "shader_1")], "provisional", None),
                ("texture_slot_0_contents", [self._resource(3, "_GfxInitializeTexture", "texture_1")], "provisional", None),
                ("render_state_blend", [snapshot(0x0C, 0x24)], "provisional", None),
                ("render_state_depth_stencil", [snapshot(0x30, 0x24)], "provisional", None),
                ("shader_identity", [], "rejected", "field-relevant evidence"),
                ("shader_identity", [{"type": "unresolved"}], "rejected", "field-relevant evidence"),
                ("shader_stage_sources", [draw], "rejected", "field-relevant evidence"),
                ("texture_slot_0_contents", [{"type": "static_reconstruction", "symbol": "_GfxInitializeTexture"}], "rejected", "field-relevant evidence"),
                ("shader_stage_sources", [{"type": "static_reconstruction", "symbol": "_GfxAddVertexShader"}], "rejected", "field-relevant evidence"),
                ("shader_identity", [draw, self._resource(6, "_GfxSetShader", "shader_missing")], "rejected", "identity mismatch"),
                ("render_state_blend", [snapshot(0x30, 0x24)], "rejected", "field-relevant evidence"),
                ("render_state_depth_stencil", [snapshot(0x0C, 0x24)], "rejected", "field-relevant evidence"),
                ("sampler_state", [{"type": "draw_snapshot", "call_id": 999, "sampler": {"filter": "linear"}}], "rejected", "field-relevant evidence"),
            ]
            for field, evidence, outcome, expected in cases:
                with self.subTest(field=field, outcome=outcome):
                    validated, error = self._classify(packet, output, ctx, field, evidence)
                    if outcome == "provisional":
                        self.assertIsNone(error, error)
                        self.assertEqual(validated["provisional"], [field])
                    else:
                        self.assertIsNone(validated)
                        self.assertIn(expected, error or "")
            packet["inputs"]["shader_identity"] = {"status": "missing"}
            validated, error = validation.validate_packet(
                packet, output, dict(ctx), {"required_inputs": ["shader_identity"]})
            self.assertIsNone(error, error)
            self.assertEqual(validated["missing"], ["shader_identity"])

    def test_identical_shader_bytes_do_not_establish_resource_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            packet, output, ctx = self._fixture(Path(tmp))
            for call_id, resource_id in ((4, "shader_1"), (5, "shader_2")):
                validated, error = self._classify(
                    packet, output, ctx, "shader_stage_sources",
                    [self._resource(call_id, "_GfxAddVertexShader", resource_id)])
                self.assertIsNone(error, error)
                self.assertEqual(validated["provisional"], ["shader_stage_sources"])
            packet["packet_ready"] = True
            validated, error = validation.validate_packet(
                packet, output, dict(ctx),
                {"required_inputs": ["shader_stage_sources"]})
            self.assertIsNone(validated)
            self.assertIn("packet_ready=true", error or "")

    def test_static_span_verification_and_content_policy(self) -> None:
        from automation import gfx_packet_validation as validator
        from automation.gfx_evidence_policy import evidence_relevant
        from reverse_engineering.macho_rva import build_synthetic_macho_64

        with tempfile.TemporaryDirectory() as tmp:
            executable = Path(tmp) / "synthetic.macho"
            code = b"\x90" * 4
            executable.write_bytes(build_synthetic_macho_64(
                image_base=0x100000000, segment_fileoff=0x100,
                code_bytes=code, vmaddr=0x100000000 + 0x10))
            metadata = {"sha256": hashlib.sha256(executable.read_bytes()).hexdigest(), "default_executable": str(executable)}
            span = {"executable_sha256": metadata["sha256"], "rva": "0x10",
                    "instruction_span": code.hex(),
                    "span_sha256": hashlib.sha256(code).hexdigest()}

            def verify(candidate: dict) -> str | None:
                return validator.verify_static_span(
                    candidate, repo=ROOT, target_metadata=metadata,
                    manifest_members={})

            self.assertIsNone(verify(span))
            for candidate, expected in (
                (dict(span, executable_sha256="b" * 64), "executable identity"),
                (dict(span, span_sha256="c" * 64), "hash"),
                (dict(span, instruction_span="91" * 4,
                      span_sha256=hashlib.sha256(b"\x91" * 4).hexdigest()),
                 "differs from the pinned executable"),
            ):
                with self.subTest(expected):
                    self.assertIn(expected, verify(candidate) or "")
            policy_ctx = {"target": type("Target", (), {"call_id": 7})()}
            for field, symbol in (("shader_stage_sources", "_GfxAddVertexShader"), ("texture_slot_0_contents", "_GfxInitializeTexture")):
                with self.subTest(field=field):
                    relevant, basis = evidence_relevant(
                        field, [dict(span, type="static_reconstruction",
                                     symbol=symbol)], policy_ctx)
                    self.assertFalse(relevant)
                    self.assertIn("static span", basis)

    def test_false_readiness_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            packet, output, ctx = self._fixture(Path(tmp))
            self._classify(
                packet, output, ctx, "shader_identity",
                [{"type": "draw_record", "call_id": 7},
                 self._resource(6, "_GfxSetShader", "shader_1")])
            packet["packet_ready"] = True
            for state in ("established", "missing"):
                packet["inputs"]["shader_identity"]["status"] = state
                validated, error = validation.validate_packet(
                    packet, output, dict(ctx),
                    {"required_inputs": ["shader_identity"]})
                self.assertIsNone(validated)
                self.assertIn("packet_ready=true", error or "")

        def forged_matrix(packet, output):
            forged = b"\xff" * 64
            (output / "payloads" / "matrix.bin").write_bytes(forged)
            value = packet["inputs"]["matrix_constant"]["value"]
            value["hex"] = forged.hex()
            value["sha256"] = hashlib.sha256(forged).hexdigest()

        validated, error = DrawPacketTests()._validate_mutation(
            forged_matrix, packet_ready=True)
        self.assertIsNone(validated)
        self.assertIn("original constant record", error or "")


class DrawCaptureStatusTests(unittest.TestCase):
    def _report(self, **operations):
        base = {
            "state": "sealed",
            "integrity_ok": True,
            "records_copied": True,
            "target_draw_qualified": False,
            "retention_budget_exhausted": False,
            "draw_observed": 0,
            "events": 0,
            "reason": "",
        }
        base.update(operations)
        return {
            "status": {"state": "installed"},
            "operations": base,
        }

    def test_qualified_status(self):
        report = self._report(target_draw_qualified=True, events=1)
        self.assertEqual(
            live_gfx._capture_status(report, until_target_draw=True),
            ("complete", ""),
        )

    def test_nonqualified_and_budget_and_integrity_are_distinct(self):
        self.assertEqual(
            live_gfx._capture_status(self._report(), until_target_draw=True),
            ("draw_not_qualified", "no_target_draw"),
        )
        self.assertEqual(
            live_gfx._capture_status(
                self._report(retention_budget_exhausted=True),
                until_target_draw=True,
            ),
            ("budget_exhausted", "retention_budget"),
        )
        self.assertEqual(
            live_gfx._capture_status(
                self._report(integrity_ok=False), until_target_draw=True
            ),
            ("unavailable", "integrity"),
        )

    def test_legacy_status_unchanged(self):
        report = self._report(events=1)
        self.assertEqual(live_gfx._capture_status(report), ("complete", ""))
        self.assertEqual(
            live_gfx._capture_status(self._report(events=0)),
            ("empty", "no matching operation was observed"),
        )


class DrawReaderTests(unittest.TestCase):
    def test_reader_accepts_zero_events_only_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp),
                rows=[],
                summary_overrides={
                    "events": 0,
                    "observed": 1,
                    "target_draw_qualified": False,
                    "target_draw_call_id": 0,
                    "draw_observed": 1,
                    "draw_at_caller": 0,
                    "draw_qualified": 0,
                    "draw_modes": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                    "draw_counts": {"zero": 1, "one": 0, "two": 0,
                                    "at_least_three": 0},
                },
            )
            with self.assertRaises(capture.CaptureIncomplete) as caught:
                capture.load_capture(capture_dir)
            self.assertEqual(caught.exception.reason, "op_no_events")
            artifact = capture.load_capture(capture_dir, require_events=False)
            self.assertEqual(artifact.operations, ())
            self.assertEqual(artifact.op_summary["retention"], "state")

    def test_legacy_capture_allows_multiple_qualifying_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            second = _draw_row(5)
            second["completion_seq"] = 2
            capture_dir = _write_capture(
                Path(tmp),
                rows=[_draw_row(4), second],
                payload=_master(),
                summary_overrides={
                    "stop_policy": "quota",
                    "retention": "legacy",
                    "events": 2,
                    "observed": 2,
                    "target_draw_qualified": False,
                    "target_draw_call_id": 0,
                    "draw_observed": 2,
                    "draw_qualified": 2,
                },
            )
            artifact = capture.load_capture(capture_dir)
            self.assertEqual(len(artifact.operations), 2)
            self.assertEqual(artifact.op_summary["stop_policy"], "quota")

    def test_reader_rejects_draw_payload_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            capture_dir = _write_capture(
                Path(tmp), rows=[_draw_row(4)], payload=_master()[:-1]
            )
            row = json.loads((capture_dir / "operations.jsonl").read_text())
            row["payload"]["size"] = 0x170
            (capture_dir / "operations.jsonl").write_text(json.dumps(row) + "\n")
            with self.assertRaises(capture.CaptureIncomplete) as caught:
                capture.load_capture(capture_dir)
            self.assertEqual(caught.exception.reason, "op_draw_payload")


if __name__ == "__main__":
    unittest.main()
