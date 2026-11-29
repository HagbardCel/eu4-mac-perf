#!/usr/bin/env python3
"""Frozen acceptance tests for the L3.2b infrastructure bootstrap.

These tests are run by ``automation.gfx_infra_accept`` from the trusted
checkout against the candidate workspace. They fail on the #178 baseline
because the v2 checker, checkpoint, ledger and coordinator do not exist there.
"""

from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

# The candidate workspace is first on PYTHONPATH. Do not put the trusted
# checkout ahead of it: these tests must exercise the candidate modules.
import eu4_gfx_draw_packet as packet_mod  # noqa: E402

EXE_SHA = "b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d"


def _master() -> bytes:
    raw = bytearray(0x171)
    struct.pack_into("<i", raw, 0x08, 5)
    struct.pack_into("<i", raw, 0x64, 4)
    struct.pack_into("<Q", raw, 0x70, 0x1234)
    struct.pack_into("<I", raw, 0xC8, 4)
    struct.pack_into("<Q", raw, 0xD0, 0x1000)
    struct.pack_into("<Q", raw, 0x130, 0x2000)
    struct.pack_into("<I", raw, 0x150, 0)
    struct.pack_into("<I", raw, 0x160, 24)
    return bytes(raw)


def _record(call_id, symbol, resource_id, payload, *, caller=0, thread=7, seq=0):
    return SimpleNamespace(
        call_id=call_id,
        symbol=symbol,
        caller_rva=caller,
        thread_id=thread,
        completion_seq=seq,
        payload_bytes=payload,
        payload_file=f"payloads/{call_id}.bin",
        payload_sha256=hashlib.sha256(payload).hexdigest(),
        payload_size=len(payload),
        meta={},
        fields_ok=True,
        resource_id=resource_id,
        contents_known=True,
    )


def _artifact(capture_dir: Path, master: bytes):
    draw = _record(11, "_GfxDraw", "", master, caller=0xEDFCD1, seq=3)
    draw.meta = {"qualified": True, "raw_count": 4, "effective_count": 4}
    shader = _record(9, "_GfxSetShader", "shader_1", b"shader-object", seq=2)
    source = _record(8, "_GfxAddVertexShader", "shader_1", b"shader-source", seq=1)
    texture = _record(7, "_GfxInitializeTexture", "texture_1", b"texture-bytes", seq=0)
    return SimpleNamespace(
        session="session",
        pid=123,
        executable_sha256=EXE_SHA,
        image_base=0x100000000,
        root=capture_dir,
        operations=[texture, source, shader, draw],
    ), draw


def _packet(master: bytes) -> dict:
    return {
        "schema": packet_mod.SCHEMA,
        "status": "incomplete",
        "packet_ready": False,
        "target": {
            "call_id": 11,
            "caller_rva": "0xedfcd1",
            "effective_count": 4,
            "mode": 5,
        },
        "provenance": {
            "session": "session",
            "pid": 123,
            "executable_sha256": EXE_SHA,
            "image_base": "0x100000000",
        },
        "inputs": {},
    }


def _shader_evidence(packet_dir: Path, master: bytes) -> list[dict]:
    (packet_dir / "draw.bin").write_bytes(master)
    (packet_dir / "shader.bin").write_bytes(b"shader-object")
    return [
        {
            "type": "draw_snapshot",
            "call_id": 11,
            "payload": "draw.bin",
            "sha256": hashlib.sha256(master).hexdigest(),
            "size": len(master),
            "offset": 0,
            "length": len(master),
        },
        {
            "type": "resource_observation",
            "call_id": 9,
            "symbol": "_GfxSetShader",
            "resource_id": "shader_1",
            "payload": "shader.bin",
            "sha256": hashlib.sha256(b"shader-object").hexdigest(),
            "size": len(b"shader-object"),
        },
    ]


def _checkpoint(
    tmp: Path,
    *,
    field: str = "draw_invocation",
    evidence: list | None = None,
    basis: str = "generic substantive evidence",
) -> dict:
    from automation.gfx_checkpoint import write_checkpoint

    capture = tmp / "capture"
    capture.mkdir()
    (capture / "marker").write_text("x")
    packet_dir = tmp / "packet"
    packet_dir.mkdir()
    master = _master()
    packet = _packet(master)
    if evidence is None:
        evidence = [{"type": "draw_record", "call_id": 11}]
    packet["inputs"][field] = {
        "status": "established",
        "value": {},
        "evidence": evidence,
    }
    (packet_dir / "draw-packet.json").write_text(
        json.dumps(packet, indent=2), encoding="utf-8"
    )
    return write_checkpoint(
        tmp,
        campaign_id="c1",
        candidate_base_commit="a" * 40,
        trusted_contract_commit="t1",
        checker_sha256="c" * 64,
        contract_version="v0",
        contract_sha256=None,
        manifest_sha256="d" * 64,
        candidate_digest="e" * 64,
        observer_library_sha256="f" * 64,
        capture={
            "session": "session",
            "pid": 123,
            "executable_sha256": EXE_SHA,
            "library_sha256": "f" * 64,
        },
        packet=packet,
        packet_dir=packet_dir,
        capture_dir=capture,
        target={"call_id": 11, "caller_rva": "0xedfcd1", "mode": 5, "effective_count": 4},
        fields=[
            {
                "name": field,
                "status": "established",
                "state": "provisional",
                "evidence_relevant": True,
                "evidence_basis": basis,
            }
        ],
        contract_gaps=[{"name": field}],
        checkpoint_kind="partial",
        blocked_reason="unsupported_evidence_contract",
    )


class FailClosedTests(unittest.TestCase):
    def test_unknown_validator_is_provisional_not_pass(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["shader_identity"] = {
                "status": "established",
                "value": {},
                "evidence": _shader_evidence(tmp, master),
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_identity"]}
            )
            self.assertIsNone(error)
            self.assertEqual(validated["provisional"], ["shader_identity"])
            self.assertEqual(validated["established"], [])

    def test_empty_evidence_is_not_provisional(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["shader_identity"] = {
                "status": "established", "value": {}, "evidence": []
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_identity"]}
            )
            self.assertIsNone(validated)
            self.assertIn("field-relevant evidence", error or "")

    def test_unresolved_only_evidence_is_not_provisional(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["shader_identity"] = {
                "status": "established",
                "value": {},
                "evidence": [{"type": "unresolved", "reason_code": "x"}],
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_identity"]}
            )
            self.assertIsNone(validated)
            self.assertIn("field-relevant evidence", error or "")

    def test_shader_source_backed_only_by_draw_record_is_rejected(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["shader_stage_sources"] = {
                "status": "established",
                "value": {},
                "evidence": [{"type": "draw_record", "call_id": 11}],
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_stage_sources"]}
            )
            self.assertIsNone(validated)
            self.assertIn("shader source", error or "")

    def test_captured_shader_source_payload_is_provisional(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            (tmp / "source.bin").write_bytes(b"shader-source")
            packet = _packet(master)
            packet["inputs"]["shader_stage_sources"] = {
                "status": "established",
                "value": {},
                "evidence": [
                    {
                        "type": "resource_observation",
                        "call_id": 8,
                        "symbol": "_GfxAddVertexShader",
                        "resource_id": "shader_1",
                        "payload": "source.bin",
                        "sha256": hashlib.sha256(b"shader-source").hexdigest(),
                        "size": len(b"shader-source"),
                    }
                ],
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_stage_sources"]}
            )
            self.assertIsNone(error)
            self.assertEqual(validated["provisional"], ["shader_stage_sources"])

    def test_captured_texture_contents_payload_is_provisional(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            (tmp / "texture.bin").write_bytes(b"texture-bytes")
            packet = _packet(master)
            packet["inputs"]["texture_slot_0_contents"] = {
                "status": "established",
                "value": {},
                "evidence": [
                    {
                        "type": "resource_observation",
                        "call_id": 7,
                        "symbol": "_GfxInitializeTexture",
                        "resource_id": "texture_1",
                        "payload": "texture.bin",
                        "sha256": hashlib.sha256(b"texture-bytes").hexdigest(),
                        "size": len(b"texture-bytes"),
                    }
                ],
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["texture_slot_0_contents"]}
            )
            self.assertIsNone(error)
            self.assertEqual(validated["provisional"], ["texture_slot_0_contents"])

    def test_base_draw_invocation_validator_accepts_authentic_shape(self):
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["draw_invocation"] = {
                "status": "established",
                "value": {
                    "call_id": 11,
                    "caller_rva": "0xedfcd1",
                    "mode": 5,
                    "effective_count": 4,
                    "master_sha256": hashlib.sha256(master).hexdigest(),
                    "thread_id": 7,
                    "completion_seq": 3,
                },
                "evidence": [
                    {
                        "type": "draw_record",
                        "call_id": 11,
                        "caller_rva": 0xEDFCD1,
                        "thread_id": 7,
                        "completion_seq": 3,
                    }
                ],
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["draw_invocation"]}
            )
            self.assertIsNone(error)
            self.assertEqual(validated["established"], ["draw_invocation"])

    def test_validator_sees_resolved_evidence_paths(self):
        import automation.gfx_draw_accept_v2 as accept
        from automation.gfx_contracts import Contract

        def validator(value, ctx):
            path = ctx.field_evidence_paths.get("draw.bin")
            if path is None or not path.is_file():
                return "shader_identity: resolved evidence path is missing"
            if path.read_bytes() != _master():
                return "shader_identity: resolved evidence bytes differ"
            return None

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            packet = _packet(master)
            packet["inputs"]["shader_identity"] = {
                "status": "established",
                "value": {},
                "evidence": _shader_evidence(tmp, master),
            }
            ctx = {
                "artifact": artifact,
                "target": draw,
                "master": packet_mod.parse_master(master),
                "effective_count": 4,
                "contract": Contract("v1", {"shader_identity": validator}),
            }
            validated, error = accept.validate_packet(
                packet, tmp, ctx, {"required_inputs": ["shader_identity"]}
            )
            self.assertIsNone(error)
            self.assertEqual(validated["established"], ["shader_identity"])


class CheckpointTests(unittest.TestCase):
    def test_bundle_survives_temporary_packet_cleanup(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(tmp)
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            self.assertTrue(Path(checkpoint["path"]).is_file())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                expected_campaign_id="c1",
                expected_candidate_base="a" * 40,
                artifact_loader=lambda _path: artifact,
            )
            self.assertEqual(errors, [])
            import shutil

            shutil.rmtree(tmp / "packet")
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertEqual(errors, [])

    def test_unrelated_evidence_is_rejected_by_checkpoint(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(
                tmp,
                field="shader_stage_sources",
                evidence=[{"type": "draw_record", "call_id": 11}],
                basis="captured shader source bytes",
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(any("field-relevant evidence" in error for error in errors))


class CheckpointPolicyTests(unittest.TestCase):
    def test_unrelated_draw_snapshot_is_rejected_for_render_state(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(
                tmp,
                field="render_state_blend",
                evidence=[
                    {
                        "type": "draw_snapshot",
                        "call_id": 999,
                        "offset": 4,
                        "length": 8,
                    }
                ],
                basis="draw-master state bytes",
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(any("field-relevant evidence" in error for error in errors))


class CheckpointPolicyTests2(unittest.TestCase):
    def test_unrelated_draw_snapshot_is_rejected_for_sampler(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(
                tmp,
                field="sampler_state",
                evidence=[
                    {"type": "draw_snapshot", "call_id": 999, "sampler": {"filter": "linear"}}
                ],
                basis="draw-time sampler state",
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(any("field-relevant evidence" in error for error in errors))


class CheckpointContentPolicyTests(unittest.TestCase):
    def test_static_only_shader_source_is_rejected_by_checkpoint(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(
                tmp,
                field="shader_stage_sources",
                evidence=[
                    {"type": "static_reconstruction", "symbol": "_GfxAddVertexShader"}
                ],
                basis="captured shader source bytes",
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(any("field-relevant evidence" in error for error in errors))

    def test_selected_draw_wrong_range_is_rejected_by_checkpoint(self):
        from automation.gfx_checkpoint import validate_checkpoint

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(
                tmp,
                field="render_state_blend",
                evidence=[
                    {"type": "draw_snapshot", "call_id": 11, "offset": 0x30, "length": 0x24}
                ],
                basis="draw-master state bytes",
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            errors = validate_checkpoint(
                Path(checkpoint["path"]),
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(any("field-relevant evidence" in error for error in errors))


class EvidencePolicyTests(unittest.TestCase):
    def test_shader_source_static_only_is_rejected(self):
        from automation.gfx_evidence_policy import evidence_relevant

        ctx = {"target": SimpleNamespace(call_id=11)}
        relevant, _basis = evidence_relevant(
            "shader_stage_sources",
            [{"type": "static_reconstruction", "symbol": "_GfxAddVertexShader"}],
            ctx,
        )
        self.assertFalse(relevant)

    def test_texture_contents_static_only_is_rejected(self):
        from automation.gfx_evidence_policy import evidence_relevant

        ctx = {"target": SimpleNamespace(call_id=11)}
        relevant, _basis = evidence_relevant(
            "texture_slot_0_contents",
            [{"type": "static_reconstruction", "symbol": "_GfxInitializeTexture"}],
            ctx,
        )
        self.assertFalse(relevant)

    def test_shader_source_requires_resource_identity(self):
        from automation.gfx_evidence_policy import evidence_relevant

        ctx = {"target": SimpleNamespace(call_id=11)}
        without = [
            {"type": "resource_observation", "symbol": "_GfxAddVertexShader", "payload": "p"}
        ]
        with_id = [
            {
                "type": "resource_observation",
                "symbol": "_GfxAddVertexShader",
                "payload": "p",
                "resource_id": "shader_1",
            }
        ]
        self.assertFalse(evidence_relevant("shader_stage_sources", without, ctx)[0])
        self.assertTrue(evidence_relevant("shader_stage_sources", with_id, ctx)[0])

    def test_render_state_requires_the_field_range(self):
        from automation.gfx_evidence_policy import evidence_relevant

        ctx = {"target": SimpleNamespace(call_id=11)}
        wrong = [
            {"type": "draw_snapshot", "call_id": 11, "offset": 0x30, "length": 0x24}
        ]
        right = [
            {"type": "draw_snapshot", "call_id": 11, "offset": 0x0C, "length": 0x24}
        ]
        self.assertFalse(evidence_relevant("render_state_blend", wrong, ctx)[0])
        self.assertTrue(evidence_relevant("render_state_blend", right, ctx)[0])
        self.assertFalse(
            evidence_relevant("render_state_depth_stencil", right, ctx)[0]
        )
        self.assertTrue(
            evidence_relevant(
                "render_state_depth_stencil",
                [{"type": "draw_snapshot", "call_id": 11, "offset": 0x30, "length": 0x24}],
                ctx,
            )[0]
        )


class LedgerTests(unittest.TestCase):
    def test_global_ledger_cannot_be_reset(self):
        from automation import launch_ledger

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            ledger = tmp / "ledger.json"
            launch_ledger.create_ledger(
                ledger, workflow_id="wf", limit=6, deadline_seconds=120
            )
            for index in range(6):
                launch_ledger.claim(
                    ledger,
                    campaign_id=f"campaign-{index}",
                    run_root=tmp / f"campaign-{index}",
                    output=tmp / f"out-{index}",
                    targets=["_GfxDraw"],
                    requested_timeout=120,
                )
            with self.assertRaises(launch_ledger.LedgerError):
                launch_ledger.claim(
                    ledger,
                    campaign_id="campaign-7",
                    run_root=tmp / "campaign-7",
                    output=tmp / "out-7",
                    targets=["_GfxDraw"],
                    requested_timeout=120,
                )
            value = launch_ledger.load_ledger(ledger)
            self.assertEqual(value["used"], 6)
            self.assertEqual(len(value["launches"]), 6)


class LedgerSelectionTests(unittest.TestCase):
    def test_completed_capture_is_found_without_the_campaign_mirror(self):
        from automation import launch_ledger
        import automation.gfx_draw_accept_v2 as accept

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            run_root = tmp / "campaign"
            capture = run_root / "captures" / "c1"
            capture.mkdir(parents=True)
            (run_root / "capture-plans").mkdir(parents=True)
            (run_root / "capture-plans" / "c1.json").write_text(
                json.dumps({"question": "q", "expected_observation": "e"})
            )
            (capture / "capture-request.json").write_text(
                json.dumps({"library_sha256": "a" * 64})
            )
            ledger = tmp / "ledger.json"
            launch_ledger.create_ledger(
                ledger, workflow_id="wf", limit=6, deadline_seconds=120
            )
            token = launch_ledger.claim(
                ledger,
                campaign_id="campaign",
                run_root=run_root,
                output=capture,
                targets=["_GfxDraw"],
                requested_timeout=120,
            )
            launch_ledger.start(ledger, token, 123)
            launch_ledger.finish(ledger, token, pid=123, status="completed")
            launch_ledger.write_pointer(
                run_root, workflow_id="wf", ledger_path=ledger, limit=6
            )
            config = {
                "capture_root": "captures",
                "capture_plans": "capture-plans",
            }
            launch, error = accept.read_launch(run_root, 3, config)
            self.assertIsNone(error)
            self.assertEqual(launch["used"], 1)
            selected, metadata, error = accept.select_capture(
                run_root, config, "a" * 64, launch
            )
            self.assertIsNone(error)
            self.assertEqual(selected, capture.resolve())
            self.assertEqual(metadata["plan"]["question"], "q")


class ContractRunnerTests(unittest.TestCase):
    def test_weak_validator_is_rejected_by_an_adversarial_case(self):
        from automation.gfx_contract_runner import run

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(tmp, field="draw_invocation")
            workspace = tmp / "candidate"
            (workspace / "automation" / "gfx_contracts").mkdir(parents=True)
            (workspace / "automation" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "v1.py").write_text(
                "VALIDATORS = {'draw_invocation': lambda value, ctx: None}\n"
            )
            cases = tmp / "cases.json"
            cases.write_text(
                json.dumps(
                    {
                        "schema": "eu4-gfx-adversarial-cases/v1",
                        "candidate_commit": "c" * 40,
                        "contract_version": "v1",
                        "checkpoint_sha256": hashlib.sha256(
                            Path(checkpoint["path"]).read_bytes()
                        ).hexdigest(),
                        "fields": [
                            {
                                "field": "draw_invocation",
                                "mutation_class": "wrong_selected_object",
                                "structural_validity": "valid",
                                "forged_value": {},
                                "forged_evidence": [
                                    {"type": "draw_record", "call_id": 11}
                                ],
                                "why_semantically_wrong": "not the selected draw",
                                "expected_error_prefix": "draw_invocation",
                            }
                        ],
                    }
                )
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            result = run(
                workspace,
                "v1",
                Path(checkpoint["path"]),
                cases_path=cases,
                artifact_loader=lambda _path: artifact,
            )
            self.assertFalse(result["ok"])
            self.assertEqual(result["cases"][0]["outcome"], "false_pass")

    def test_nonexistent_forged_resource_is_an_invalid_test(self):
        from automation.gfx_contract_runner import run

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            checkpoint = _checkpoint(tmp, field="draw_invocation")
            workspace = tmp / "candidate"
            (workspace / "automation" / "gfx_contracts").mkdir(parents=True)
            (workspace / "automation" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "v1.py").write_text(
                "VALIDATORS = {'draw_invocation': lambda value, ctx: None}\n"
            )
            cases = tmp / "cases.json"
            cases.write_text(
                json.dumps(
                    {
                        "schema": "eu4-gfx-adversarial-cases/v1",
                        "candidate_commit": "c" * 40,
                        "contract_version": "v1",
                        "checkpoint_sha256": hashlib.sha256(
                            Path(checkpoint["path"]).read_bytes()
                        ).hexdigest(),
                        "fields": [
                            {
                                "field": "draw_invocation",
                                "mutation_class": "wrong_selected_object",
                                "structural_validity": "valid",
                                "forged_value": {},
                                "forged_evidence": [
                                    {"type": "draw_record", "call_id": 999}
                                ],
                                "why_semantically_wrong": "nonexistent record",
                                "expected_error_prefix": "draw_invocation",
                            }
                        ],
                    }
                )
            )
            capture = tmp / "capture"
            artifact, _draw = _artifact(capture, _master())
            result = run(
                workspace,
                "v1",
                Path(checkpoint["path"]),
                cases_path=cases,
                artifact_loader=lambda _path: artifact,
            )
            self.assertFalse(result["ok"])
            self.assertEqual(result["cases"][0]["outcome"], "invalid_test")

    def test_evidence_only_association_mutation_is_rejected_by_real_runner(self):
        from automation.gfx_checkpoint import write_checkpoint
        from automation.gfx_contract_runner import run

        with tempfile.TemporaryDirectory() as raw:
            tmp = Path(raw)
            capture = tmp / "capture"
            capture.mkdir()
            master = _master()
            artifact, draw = _artifact(capture, master)
            payload = b"same source bytes"
            shader_a = _record(7, "_GfxAddVertexShader", "shader_a", payload)
            shader_b = _record(8, "_GfxAddVertexShader", "shader_b", payload)
            artifact.operations = [shader_a, shader_b, draw]
            packet_dir = tmp / "packet"
            (packet_dir / "payloads").mkdir(parents=True)
            (packet_dir / "payloads" / "7.bin").write_bytes(payload)
            (packet_dir / "payloads" / "8.bin").write_bytes(payload)
            packet = _packet(master)
            packet["inputs"]["shader_stage_sources"] = {
                "status": "established",
                "value": {"resource_id": "shader_a", "sha256": hashlib.sha256(payload).hexdigest()},
                "evidence": [
                    {
                        "type": "resource_observation",
                        "call_id": 7,
                        "symbol": "_GfxAddVertexShader",
                        "resource_id": "shader_a",
                        "payload": "payloads/7.bin",
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "size": len(payload),
                    }
                ],
            }
            (packet_dir / "draw-packet.json").write_text(json.dumps(packet), encoding="utf-8")
            checkpoint = write_checkpoint(
                tmp,
                campaign_id="c1",
                candidate_base_commit="a" * 40,
                trusted_contract_commit="b" * 40,
                checker_sha256="c" * 64,
                contract_version="v1",
                contract_sha256=None,
                manifest_sha256="d" * 64,
                candidate_digest="e" * 64,
                observer_library_sha256="f" * 64,
                capture={
                    "session": "session",
                    "pid": 123,
                    "executable_sha256": EXE_SHA,
                    "library_sha256": "f" * 64,
                },
                packet=packet,
                packet_dir=packet_dir,
                capture_dir=capture,
                target={"call_id": 11, "caller_rva": "0xedfcd1", "mode": 5, "effective_count": 4},
                fields=[
                    {
                        "name": "shader_stage_sources",
                        "status": "established",
                        "state": "provisional",
                        "evidence_relevant": True,
                        "evidence_basis": "captured shader source bytes",
                    }
                ],
                contract_gaps=[{"name": "shader_stage_sources"}],
                checkpoint_kind="partial",
                blocked_reason="unsupported_evidence_contract",
            )
            workspace = tmp / "candidate"
            (workspace / "automation" / "gfx_contracts").mkdir(parents=True)
            (workspace / "automation" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "__init__.py").write_text("")
            (workspace / "automation" / "gfx_contracts" / "v1.py").write_text(
                "def validate(value, ctx):\n"
                "    evidence = ctx.field_evidence or []\n"
                "    if not evidence:\n"
                "        return 'shader_stage_sources: no evidence'\n"
                "    if evidence[0].get('resource_id') != value.get('resource_id'):\n"
                "        return 'shader_stage_sources: association differs'\n"
                "    return None\n"
                "VALIDATORS = {'shader_stage_sources': validate}\n"
            )
            cases = tmp / "cases.json"
            cases.write_text(
                json.dumps(
                    {
                        "schema": "eu4-gfx-adversarial-cases/v1",
                        "candidate_commit": "c" * 40,
                        "contract_version": "v1",
                        "checkpoint_sha256": hashlib.sha256(
                            Path(checkpoint["path"]).read_bytes()
                        ).hexdigest(),
                        "fields": [
                            {
                                "field": "shader_stage_sources",
                                "mutation_class": "cross_resource",
                                "structural_validity": "valid",
                                "forged_value": {
                                    "resource_id": "shader_a",
                                    "sha256": hashlib.sha256(payload).hexdigest(),
                                },
                                "forged_evidence": [
                                    {
                                        "type": "resource_observation",
                                        "call_id": 8,
                                        "symbol": "_GfxAddVertexShader",
                                        "resource_id": "shader_b",
                                        "payload": "payloads/8.bin",
                                        "sha256": hashlib.sha256(payload).hexdigest(),
                                        "size": len(payload),
                                    }
                                ],
                                "why_semantically_wrong": "source bytes belong to another shader object",
                                "expected_error_prefix": "shader_stage_sources",
                            }
                        ],
                    }
                )
            )
            result = run(
                workspace,
                "v1",
                Path(checkpoint["path"]),
                cases_path=cases,
                artifact_loader=lambda _path: artifact,
            )
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["cases"][0]["outcome"], "semantic_rejection")


@unittest.skipUnless(
    (ROOT / ".local/automation/eu4-l32b-effective-state/workspace").is_dir(),
    "authentic L3.2b-I capture/worktree is not available",
)
class LegacyRequalificationTests(unittest.TestCase):
    def test_v2_accepts_the_existing_l3_2b_i_capture(self):
        import automation.gfx_draw_accept_v2 as accept

        result = accept.check(
            ROOT / ".local/automation/eu4-l32b-effective-state/workspace",
            ROOT / "campaigns/eu4-l32b-effective-state",
        )
        self.assertEqual(result["verdict"], "pass", result["diagnostics"])


if __name__ == "__main__":
    unittest.main()
