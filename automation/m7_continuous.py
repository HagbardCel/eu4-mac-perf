"""Bounded continuous single-process dual-render campaign supervisor.

The capture side writes one immutable ``gfx-frame-trace/v1`` directory per
successive frame plus a ``gfx-frame-sequence/v1`` record.  This module validates
that ordered sequence, executes it through one persistent Metal session
(``gfx_metal_replay_cli --sequence``), diagnoses every produced frame with the
PR3 contract, and stops on the first non-qualified frame while preserving a
portable case.

This is the synchronous stage: all captured frames are already on disk before
the Metal worker starts.  It deliberately does not claim live asynchronous
capture; the queue/bounds here are the exact limits the live bridge must obey.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import queue
import shutil
import statistics
import subprocess
import threading
import time
from pathlib import Path

from automation import gfx_frame_graph, gfx_independent_replay, gfx_replay_case, gfx_frame
from automation.gfx_artifacts import sha256_file as _sha

SCHEMA = "m7-continuous-campaign/v1"
OUTPUT_MARKER = ".m7-continuous-output.json"
STOP_CLASSIFICATIONS = {
    "qualified_difference",
    "difference_with_partial_state_coverage",
    "incomplete_capture",
    "invalid_provenance",
    "unsupported_state",
    "gpu_execution_failure",
    "incomplete_diagnostics",
    "fault_experiment",
}


class ContinuousError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(kind if not detail else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ContinuousError("unreadable", f"{path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ContinuousError("unreadable", f"{path} is not an object")
    return value


def prepare_output(out_dir: Path, inputs: list[Path]) -> Path:
    out_dir = out_dir.expanduser().resolve()
    if gfx_independent_replay._protected_output(out_dir):
        raise ContinuousError("output_protected", str(out_dir))
    for source in inputs:
        if gfx_independent_replay._path_overlap(
                out_dir, source.expanduser().resolve()):
            raise ContinuousError("output_overlap",
                                  f"{out_dir} overlaps {source}")
    if out_dir.exists():
        if not out_dir.is_dir():
            raise ContinuousError("output_conflict", str(out_dir))
        if any(out_dir.iterdir()):
            marker = out_dir / OUTPUT_MARKER
            owned = False
            try:
                value = json.loads(marker.read_text(encoding="utf-8"))
                owned = value.get("schema") == "m7-continuous-output/v1"
            except (OSError, UnicodeError, json.JSONDecodeError):
                owned = False
            if not owned:
                raise ContinuousError(
                    "output_not_owned",
                    f"{out_dir} is nonempty and not a prior campaign output")
            shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / OUTPUT_MARKER).write_text(json.dumps({
        "schema": "m7-continuous-output/v1",
        "created_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }) + "\n")
    return out_dir


def validate_sequence(frames: list[Path], *, max_frames: int = 64,
                      max_bytes: int = 0,
                      require_engine_identity: bool = False) -> dict:
    """Validate ordered identity without executing Metal."""
    if not frames:
        raise ContinuousError("empty_sequence")
    if len(frames) > max_frames:
        raise ContinuousError(
            "too_many_frames", f"{len(frames)} > {max_frames}")
    records = []
    sealed_frames: list[bool] = []
    previous_identity = None
    session_id = None
    pid = None
    total_bytes = 0
    engine_frames: list[dict] = []
    expected_present = None
    for index, frame in enumerate(frames, start=1):
        frame = frame.expanduser().resolve()
        if not (frame / "frame-trace.json").is_file():
            raise ContinuousError("missing_frame", str(frame))
        if not (frame / "frame-events.jsonl").is_file():
            raise ContinuousError("missing_event_stream", str(frame))
        sequence_path = frame / "frame-sequence.json"
        if not sequence_path.is_file():
            raise ContinuousError("missing_sequence", str(frame))
        sequence = _read_json(sequence_path)
        if sequence.get("schema") != "gfx-frame-sequence/v1":
            raise ContinuousError("sequence_schema", str(sequence_path))
        if index == 1 and sequence.get("previous") is not None:
            raise ContinuousError(
                "first_frame_previous",
                f"the first frame declares a previous identity: {frame}")
        if int(sequence.get("sequence_index") or 0) != index:
            raise ContinuousError(
                "sequence_index",
                f"{frame} declares {sequence.get('sequence_index')} not {index}")
        if sequence.get("complete") is not True:
            raise ContinuousError("incomplete_frame", str(frame))
        if session_id is None:
            session_id = sequence.get("session_id")
            pid = sequence.get("pid")
        elif sequence.get("session_id") != session_id:
            raise ContinuousError("session_identity", str(frame))
        if not session_id or not pid:
            raise ContinuousError("session_identity_missing", str(frame))
        manifest_sha = _sha(frame / "frame-trace.json")
        events_sha = _sha(frame / "frame-events.jsonl")
        if sequence.get("manifest_sha256") != manifest_sha:
            raise ContinuousError("manifest_digest", str(frame))
        if sequence.get("event_stream_sha256") != events_sha:
            raise ContinuousError("event_digest", str(frame))
        capture_id = sequence.get("capture_frame_id")
        if not isinstance(capture_id, int) or capture_id <= 0:
            raise ContinuousError("capture_id", str(frame))
        reference = frame / "frame-reference.bgra"
        if not reference.is_file():
            raise ContinuousError("missing_reference", str(frame))
        if sequence.get("reference_sha256") != _sha(reference):
            raise ContinuousError("reference_digest", str(frame))
        seal_path = frame / "frame-seal.json"
        sealed_frames.append(seal_path.is_file())
        seal = None
        if seal_path.is_file():
            try:
                seal = gfx_frame.load_seal(frame)
            except gfx_frame.FrameError as exc:
                raise ContinuousError(
                    "invalid_seal", f"{frame}: {exc}") from exc
            if seal.get("capture_frame_id") != capture_id:
                raise ContinuousError("seal_capture_id", str(frame))
            if seal.get("manifest_sha256") != manifest_sha:
                raise ContinuousError("seal_manifest", str(frame))
            if seal.get("reference_sha256") != sequence.get(
                    "reference_sha256"):
                raise ContinuousError("seal_reference", str(frame))
        present_index = sequence.get("present_index")
        scene_index = sequence.get("scene_index")
        if (present_index is None) != (scene_index is None):
            raise ContinuousError(
                "engine_identity_partial",
                f"{frame} declares only one of present_index/scene_index")
        if present_index is not None:
            if (not isinstance(present_index, int)
                    or isinstance(present_index, bool)
                    or present_index <= 0
                    or not isinstance(scene_index, int)
                    or isinstance(scene_index, bool)
                    or scene_index <= 0):
                raise ContinuousError(
                    "engine_identity_invalid",
                    f"{frame} has an invalid engine frame identity")
            if seal is not None:
                for field in ("present_index", "scene_index"):
                    if seal.get(field) != sequence.get(field):
                        raise ContinuousError(
                            "engine_identity_seal_mismatch",
                            f"{frame} {field} disagrees with the seal")
            if expected_present is not None and present_index != expected_present + 1:
                raise ContinuousError(
                    "engine_frame_gap",
                    f"{frame} present_index {present_index} does not follow "
                    f"{expected_present}; the captured engine frames are not "
                    "gap-free")
            expected_present = present_index
            engine_frames.append({
                "sequence": index,
                "present_index": present_index,
                "scene_index": scene_index,
            })
        if previous_identity is not None:
            previous = sequence.get("previous")
            if not isinstance(previous, dict):
                raise ContinuousError("previous_identity", str(frame))
            if previous.get("capture_frame_id") != previous_identity[
                    "capture_frame_id"]:
                raise ContinuousError("previous_capture_id", str(frame))
            if previous.get("manifest_sha256") != previous_identity[
                    "manifest_sha256"]:
                raise ContinuousError("previous_manifest", str(frame))
            if previous.get("event_stream_sha256") != previous_identity[
                    "event_stream_sha256"]:
                raise ContinuousError("previous_events", str(frame))
        size = sum(path.stat().st_size for path in frame.rglob("*")
                   if path.is_file())
        total_bytes += size
        records.append({
            "sequence": index,
            "frame_dir": str(frame),
            "capture_frame_id": capture_id,
            "present_index": sequence.get("present_index"),
            "scene_index": sequence.get("scene_index"),
            "manifest_sha256": manifest_sha,
            "event_stream_sha256": events_sha,
            "reference_sha256": sequence.get("reference_sha256"),
            "carried_renderer_outputs":
                sequence.get("carried_renderer_outputs") or [],
            "bytes": size,
        })
        previous_identity = {
            "capture_frame_id": capture_id,
            "manifest_sha256": manifest_sha,
            "event_stream_sha256": events_sha,
        }
    if any(sealed_frames) and not all(sealed_frames):
        raise ContinuousError(
            "mixed_seals",
            "some frames are sealed and others are not; a continuous "
            "campaign must be uniformly sealed or explicitly synthetic")
    engine_status = (
        "gap_free" if len(engine_frames) == len(frames)
        else "unavailable" if not engine_frames
        else "partial")
    if require_engine_identity and engine_status != "gap_free":
        raise ContinuousError(
            "engine_identity_required",
            "the sequence does not carry consecutive engine present/scene "
            "frame indices, so gap-free monitoring cannot be claimed")
    if engine_status == "partial":
        raise ContinuousError(
            "engine_identity_partial",
            "some frames carry engine present/scene indices and others do "
            "not; the ordered sequence is not uniformly identified")
    if max_bytes > 0 and total_bytes > max_bytes:
        raise ContinuousError(
            "byte_budget", f"{total_bytes} > {max_bytes}")
    return {
        "schema": "gfx-frame-sequence-validation/v1",
        "status": "ok",
        "session_id": session_id,
        "pid": pid,
        "frames": records,
        "bytes": total_bytes,
        "sealed": bool(sealed_frames) and all(sealed_frames),
        "engine_identity": {
            "status": engine_status,
            "gap_free": engine_status == "gap_free",
            "present_indices": [item["present_index"]
                                for item in engine_frames],
            "scene_indices": [item["scene_index"]
                              for item in engine_frames],
            "frames": engine_frames,
            "note": (
                "consecutive engine present indices prove no captured frame "
                "was skipped; a missing identity is reported as unavailable, "
                "never inferred"),
        },
    }


def diagnostic_evidence(diagnosis: dict | None) -> dict:
    """Report whether a diagnostic executed and carries required evidence.

    A populated report path is a locator, never proof that the analysis ran.
    Completion requires the diagnosis schema, a classification, the
    qualification axes, the pixel-comparison verdict and statistics, checkpoint
    validation and a localized first divergence.
    """
    if not isinstance(diagnosis, dict) or not diagnosis:
        return {
            "completed": False,
            "missing": ["diagnosis"],
            "reason": "the diagnostic did not execute",
        }
    missing: list[str] = []
    if diagnosis.get("schema") != gfx_independent_replay.DIAGNOSIS_SCHEMA:
        missing.append("schema")
    classification = diagnosis.get("classification")
    if not isinstance(classification, str) or not classification:
        missing.append("classification")
    qualification = diagnosis.get("qualification")
    axes = qualification.get("axes") if isinstance(qualification, dict) else None
    if not isinstance(axes, dict) or not axes:
        missing.append("qualification.axes")
    pixels = diagnosis.get("pixels")
    pixel_status = pixels.get("status") if isinstance(pixels, dict) else None
    if pixel_status not in ("match", "divergent"):
        missing.append("pixels.status")
    statistics = pixels.get("statistics") if isinstance(pixels, dict) else None
    statistics_ok = False
    if isinstance(statistics, dict):
        total = statistics.get("pixels")
        mismatched = statistics.get("mismatched_pixels")
        if (isinstance(total, int) and not isinstance(total, bool)
                and total > 0
                and isinstance(mismatched, int)
                and not isinstance(mismatched, bool)
                and 0 <= mismatched <= total):
            statistics_ok = True
    if not statistics_ok:
        missing.append("pixels.statistics")
    checkpoints = diagnosis.get("checkpoint_validation")
    if (not isinstance(checkpoints, dict)
            or checkpoints.get("status") != "ok"):
        missing.append("checkpoint_validation.status")
    divergence = diagnosis.get("first_divergence")
    if not isinstance(divergence, dict) or not divergence.get("kind"):
        missing.append("first_divergence.kind")
    return {
        "completed": not missing,
        "missing": missing,
        "classification": classification,
        "pixels": pixel_status,
        "checkpoint_status": (
            checkpoints.get("status") if isinstance(checkpoints, dict) else None),
        "mismatched_pixels": (
            int(statistics.get("mismatched_pixels") or 0)
            if statistics_ok else 0),
    }


def prepare_sequence_checkpoints(frames: list[Path], out_dir: Path,
                                  validation: dict,
                                  shaders: Path | str | None = None) -> dict:
    """Publish one bound checkpoint request and receipt per sequence frame.

    The request is derived from the validated capture graph (not from the
    replay result), and the receipt binds its digest to the exact sealed
    frame/session identity.  The native sequence CLI copies both into the
    frame's output directory and passes the request to the Metal core, so the
    same PR3 reconciliation contract applies to offline sequence replay.
    """
    base = out_dir / "checkpoints"
    base.mkdir(parents=True, exist_ok=True)
    records = []
    validated = {int(row["sequence"]): row
                 for row in validation.get("frames") or []}
    for index, frame in enumerate(frames, start=1):
        row = validated.get(index)
        if row is None:
            raise ContinuousError("sequence_validation",
                                  f"frame {index} has no validation record")
        try:
            graph = gfx_frame_graph.build(frame)
        except Exception as exc:  # noqa: BLE001 - explicit campaign failure
            raise ContinuousError(
                "checkpoint_graph", f"{frame}: {exc}") from exc
        if graph.get("status") == "invalid":
            raise ContinuousError(
                "checkpoint_graph",
                f"{frame}: " + "; ".join(graph.get("reasons") or ["invalid"]))
        directory = base / f"frame-{index:03d}"
        directory.mkdir(parents=True, exist_ok=True)
        request_path = directory / "checkpoint-request.json"
        request = gfx_frame_graph.write_checkpoint_request(graph, request_path)
        request_sha = _sha(request_path)
        seal = None
        if (frame / "frame-seal.json").is_file():
            try:
                seal = gfx_frame.load_seal(frame)
            except gfx_frame.FrameError as exc:
                raise ContinuousError(
                    "invalid_seal", f"{frame}: {exc}") from exc
        sequence = _read_json(frame / "frame-sequence.json")
        identity = {
            "capture_frame_id": sequence.get("capture_frame_id"),
            "pid": sequence.get("pid"),
            "session_id": sequence.get("session_id"),
            "trace_manifest_sha256": sequence.get("manifest_sha256"),
            "event_stream_sha256": sequence.get("event_stream_sha256"),
            "event_stream_bytes": (frame / "frame-events.jsonl").stat().st_size,
        }
        if seal is not None:
            identity.update({
                "capture_frame_id": seal.get("capture_frame_id"),
                "pid": seal.get("pid"),
                "session_id": seal.get("session_id"),
                "trace_manifest_sha256": seal.get("manifest_sha256"),
                "event_stream_sha256": seal.get("event_stream_sha256"),
                "event_stream_bytes": seal.get("event_stream_bytes"),
            })
        shader_dir = (_effective_frame_shaders(frame, shaders)
                      if shaders is not None else frame / "shaders")
        receipt = {
            "schema": "m7-shadow-shader-receipt/v1",
            **identity,
            **gfx_frame.shader_receipt_identity(shader_dir),
            "checkpoint_request_file": request_path.name,
            "checkpoint_request_sha256": request_sha,
            "checkpoint_count": len(request.get("checkpoints") or []),
            "sequence": index,
            "graph_status": graph.get("status"),
        }
        (directory / "shader-receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        records.append({
            "sequence": index,
            "frame_dir": str(frame),
            "directory": str(directory),
            "request_file": str(request_path),
            "request_sha256": request_sha,
            "checkpoints": len(request.get("checkpoints") or []),
            "graph_status": graph.get("status"),
        })
    return {
        "schema": "m7-sequence-checkpoints/v1",
        "directory": str(base),
        "frames": records,
    }


def _terminate_process(process: subprocess.Popen, grace: float = 5.0) -> None:
    """Bounded termination: terminate, then kill, then stop waiting."""
    if process.poll() is not None:
        return
    try:
        process.terminate()
    except OSError:
        pass
    try:
        process.wait(timeout=grace)
        return
    except subprocess.TimeoutExpired:
        pass
    try:
        process.kill()
    except OSError:
        pass
    try:
        process.wait(timeout=grace)
    except subprocess.TimeoutExpired:
        pass


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1,
                max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def _effective_frame_shaders(frame: Path, fallback: Path | str) -> Path:
    """Resolve the translation directory the sequence CLI uses for a frame.

    The native sequence host prefers ``<frame>/shaders`` and falls back to its
    single ``--shaders`` argument.  Diagnosis must inspect the same translation
    that produced the frame, not the target's directory for every frame.
    """
    local = frame / "shaders"
    if (local / "shaders.json").is_file():
        return local.resolve()
    return Path(fallback).expanduser().resolve()


def run_campaign(frames: list[Path], out_dir: Path, *,
                 shaders: Path | str,
                 policy: Path | str | None = None,
                 max_pending: int = 4,
                 max_frames: int = 64,
                 max_bytes: int = 0,
                 max_seconds: float = 0.0,
                 host: Path | str | None = None,
                 stop_on_difference: bool = True,
                 package_dir: Path | str | None = None,
                 cancel=None,
                 timeout: float = 3600.0,
                 frame_timeout: float = 120.0,
                 case_max_bytes: int = 0,
                 require_engine_identity: bool = False,
                 fault: dict | None = None,
                 stderr_limit: int = 1_000_000) -> dict:
    """Execute, diagnose and supervise one bounded ordered frame sequence."""
    if max_pending < 1:
        raise ContinuousError("max_pending", "must be positive")
    if frame_timeout <= 0 or timeout <= 0:
        raise ContinuousError(
            "timeout", "frame_timeout and timeout must be positive")
    started = time.monotonic()
    frames = [Path(frame).expanduser().resolve() for frame in frames]
    try:
        _policy_value, policy_evidence = gfx_independent_replay.load_policy(
            policy)
    except gfx_independent_replay.ReplayError as exc:
        raise ContinuousError(exc.kind, exc.detail) from exc
    out_dir = prepare_output(Path(out_dir), frames)
    validation = validate_sequence(
        frames, max_frames=max_frames, max_bytes=max_bytes,
        require_engine_identity=require_engine_identity)
    host_path = Path(host).expanduser() if host else gfx_frame.build_replay_host()
    control_dir = out_dir / "control"
    control_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_setup = prepare_sequence_checkpoints(
        frames, out_dir, validation, shaders=shaders)
    shader_dir = Path(shaders).expanduser().resolve()
    command = gfx_frame.replay_host_command(
        host_path, frames=frames, shaders=shader_dir, out=out_dir)
    command += [
        "--control-dir", str(control_dir),
        "--control-timeout-ms", "120000",
        "--sequence-checkpoints", checkpoint_setup["directory"],
        "--frame-timeout-ms", str(int(frame_timeout * 1000)),
    ]
    result: dict = {
        "schema": SCHEMA,
        "status": "running",
        "host": str(host_path),
        "out_dir": str(out_dir),
        "shaders": str(shader_dir),
        "max_pending": max_pending,
        "max_frames": max_frames,
        "max_bytes": max_bytes,
        "stop_on_difference": stop_on_difference,
        "policy": policy_evidence,
        "validation": validation,
        "engine_identity": validation.get("engine_identity"),
        "fault_injection": dict(fault or {}) or None,
        "fault_evidence": {
            "schema": "gfx-fault-campaign-evidence/v1",
            "requested": dict(fault or {}) or None,
            "fired": False,
            "frames": [],
        },
        "frames": [],
        "stop_reason": None,
        "returncode": None,
        "stderr": "",
    }
    replay_times = []
    diagnosis_times = []
    env = None
    if fault:
        env = dict(os.environ)
        if fault.get("sampler_shift") is not None:
            env["EU4_FRAME_REPLAY_SAMPLER_SHIFT"] = str(
                fault["sampler_shift"])
            if fault.get("sampler_shift_min") is not None:
                env["EU4_FRAME_REPLAY_SAMPLER_SHIFT_MIN"] = str(
                    fault["sampler_shift_min"])
        if fault.get("frame") is not None:
            env["EU4_FRAME_REPLAY_FAULT_FRAME"] = str(fault["frame"])
        if fault.get("event") is not None:
            env["EU4_FRAME_REPLAY_FAULT_EVENT"] = str(fault["event"])
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        env=env)
    stopped_during_execution = False

    def decide(continue_running: bool, reason: str, sequence: int) -> None:
        (control_dir / "decision.tmp").write_text(json.dumps({
            "continue": continue_running,
            "reason": reason,
            "sequence": sequence,
        }) + "\n")
        os.replace(control_dir / "decision.tmp", control_dir / "decision")

    def process_row(row: dict) -> bool:
        nonlocal stopped_during_execution
        if cancel is not None and cancel.is_set():
            result["status"] = "cancelled"
            result["stop_reason"] = "cancelled"
            stopped_during_execution = True
            return False
        if max_seconds > 0 and time.monotonic() - started > max_seconds:
            result["status"] = "incomplete"
            result["stop_reason"] = "time_budget"
            stopped_during_execution = True
            return False
        sequence = int(row.get("sequence") or 0)
        expected = len(result["frames"]) + 1
        executed = {int(item.get("sequence") or 0)
                    for item in result["frames"]}
        order_failure = None
        if sequence < 1 or sequence > len(frames):
            order_failure = "out_of_range"
        elif sequence < expected:
            order_failure = ("duplicate" if sequence in executed
                             else "reversed")
        elif sequence > expected:
            order_failure = "skipped"
        if order_failure is not None:
            # Reject duplicate, missing, skipped, reversed and out-of-range
            # results before diagnosis.  Every input frame must be executed
            # exactly once and in order before any result can be qualified.
            result["status"] = "failed"
            result["stop_reason"] = "sequence_order"
            result["stopped_at"] = expected
            result["sequence_order"] = {
                "status": "failed",
                "kind": order_failure,
                "expected": expected,
                "received": sequence,
                "executed": sorted(executed),
                "input_frames": len(frames),
                "detail": (
                    f"expected frame {expected}, received {sequence} "
                    f"({order_failure}); refusing to diagnose an out-of-order "
                    "result"),
            }
            stopped_during_execution = True
            return False
        frame = frames[sequence - 1]
        output = Path(str(row.get("output_dir") or
                          out_dir / f"out-{sequence:03d}")).resolve()
        diagnosis_started = time.monotonic()
        effective_shaders = _effective_frame_shaders(frame, shaders)
        applied_fault = None
        if not row.get("ok"):
            diagnosis = {
                "classification": "gpu_execution_failure",
                "qualification": {"axes": {"gpu_execution": "failed"}},
                "first_divergence": {
                    "kind": "incomplete",
                    "reason": row.get("error") or "Metal execution failed",
                },
                "pixels": {"statistics": None},
                "checkpoint_validation": {"status": "incomplete"},
            }
            evidence = diagnostic_evidence(None)
            evidence["reason"] = str(
                row.get("error") or "Metal execution failed")
            report_path = None
        else:
            applied_fault = (
                fault if fault and fault.get("frame") == sequence else None)
            diagnosis = gfx_independent_replay.diagnose_frame(
                frame, output, output, policy,
                shaders=effective_shaders,
                require_seal=bool(validation.get("sealed")),
                faults=applied_fault)
            diagnosis["campaign_policy"] = policy_evidence
            diagnosis["policy"] = policy_evidence
            evidence = diagnostic_evidence(diagnosis)
            report_path = output / "diagnostic-report.json"
        diagnosis_seconds = time.monotonic() - diagnosis_started
        diagnosis_times.append(diagnosis_seconds)
        replay_times.append(float(row.get("duration_ns") or 0) / 1e9)
        classification = diagnosis.get("classification")
        sequence_record = _read_json(frame / "frame-sequence.json")
        entry = {
            "sequence": sequence,
            "frame_dir": str(frame),
            "present_index": sequence_record.get("present_index"),
            "scene_index": sequence_record.get("scene_index"),
            "output_dir": str(output),
            "ok": bool(row.get("ok")),
            "events": row.get("events"),
            "encoded": row.get("encoded"),
            "failed": row.get("failed"),
            "history_status": row.get("history_status"),
            "carried_bindings": row.get("carried_bindings"),
            "missing_history": row.get("missing_history"),
            "stale_history": row.get("stale_history"),
            "stage": row.get("stage"),
            "error": row.get("error"),
            "classification": classification,
            "axes": (diagnosis.get("qualification") or {}).get("axes"),
            "first_divergence": diagnosis.get("first_divergence"),
            "pixels": (diagnosis.get("pixels") or {}).get("statistics"),
            "checkpoint_validation": diagnosis.get("checkpoint_validation"),
            "diagnostic_report": (str(report_path)
                                  if report_path is not None else None),
            "diagnostic_completed": bool(evidence.get("completed")),
            "fault_injection": (dict(applied_fault)
                                if applied_fault else None),
            "fault_evidence": diagnosis.get("fault_evidence"),
            "diagnostic_evidence": evidence,
            "shader_dir": str(effective_shaders),
            "diagnosis_seconds": diagnosis_seconds,
        }
        result["frames"].append(entry)
        # Only an execution/identity failure is terminal for a diagnostic
        # sequence.  Incomplete capture remains a non-qualifying result that
        # stops the default difference policy, but an explicit diagnostic run
        # (stop_on_difference=False) may continue and report every frame.
        fault_fired = bool(
            (diagnosis.get("fault_evidence") or {}).get("fired"))
        terminal_classification = (
            classification == "gpu_execution_failure"
            or (classification == "invalid_provenance" and not fault_fired))
        hard_stop = (not row.get("ok")
                     or row.get("history_status") not in (1, None)
                     or terminal_classification)
        soft_stop = (classification in STOP_CLASSIFICATIONS
                     or classification != "qualified_match")
        stop = hard_stop or (stop_on_difference and soft_stop)
        if stop:
            result["status"] = "stopped"
            result["stop_reason"] = (
                "gpu_execution_failure" if not row.get("ok")
                else "history_invalid"
                if row.get("history_status") not in (1, None)
                else classification)
            result["stopped_at"] = sequence
            try:
                case = Path(package_dir) if package_dir else (out_dir / "case")
                package_kwargs = {
                    "shaders": Path(shaders).expanduser().resolve(),
                    "case_id": f"m7-continuous-frame-{sequence:06d}",
                    "checkpoint_sources": [
                        out_dir / "checkpoints" / f"frame-{index:03d}"
                        for index in range(1, sequence + 1)],
                }
                if case_max_bytes > 0:
                    package_kwargs["max_bytes"] = case_max_bytes
                manifest = gfx_replay_case.package_sequence_diagnosis(
                    frames[:sequence], output, case, diagnosis,
                    **package_kwargs)
                reproduction = manifest.get("reproduction") or {}
                entry["case"] = {
                    "case_id": manifest.get("case_id"),
                    "files": len(manifest.get("files") or []),
                    "bytes": sum(item["bytes"]
                                 for item in manifest.get("files") or []),
                    "reproduction": reproduction,
                    "independently_reproducible": reproduction.get(
                        "independently_reproducible"),
                }
            except (gfx_replay_case.CaseError, OSError) as exc:
                entry["case_error"] = str(exc)
            stopped_during_execution = True
            return False
        return True

    stderr_chunks: list[str] = []
    stderr_total = 0
    events: "queue.Queue[tuple[str, str | None]]" = queue.Queue()

    def reader(stream, name: str) -> None:
        try:
            for line in stream:
                events.put((name, line))
        except (OSError, ValueError):
            pass
        finally:
            events.put((name, None))

    threads: list[threading.Thread] = []
    stdout_open = process.stdout is not None
    stderr_open = process.stderr is not None
    for stream, name in ((process.stdout, "stdout"),
                         (process.stderr, "stderr")):
        if stream is None:
            continue
        thread = threading.Thread(target=reader, args=(stream, name),
                                  daemon=True)
        thread.start()
        threads.append(thread)
    overall_deadline = (started + max_seconds
                        if max_seconds > 0 else started + timeout)
    frame_deadline = time.monotonic() + frame_timeout
    stop_loop = False

    def consume_row(line: str) -> bool | None:
        """Process one JSON result line; return False to stop the campaign."""
        nonlocal frame_deadline
        line = line.strip()
        if not line.startswith("{"):
            return None
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            return None
        keep_going = process_row(row)
        decide(keep_going, result.get("stop_reason") or "continue",
               int(row.get("sequence") or 0))
        frame_deadline = time.monotonic() + frame_timeout
        return keep_going

    try:
        while not stop_loop:
            now = time.monotonic()
            if cancel is not None and cancel.is_set():
                result["status"] = "cancelled"
                result["stop_reason"] = "cancelled"
                break
            if now >= overall_deadline:
                result["status"] = "failed"
                result["stop_reason"] = "overall_timeout"
                result["error"] = (
                    f"campaign exceeded its {timeout:.1f}s overall deadline")
                break
            if now >= frame_deadline:
                result["status"] = "failed"
                result["stop_reason"] = "frame_timeout"
                result["error"] = (
                    f"worker published no frame result within "
                    f"{frame_timeout:.1f}s")
                break
            wait = min(0.2, overall_deadline - now, frame_deadline - now)
            try:
                name, line = events.get(timeout=max(0.0, wait))
            except queue.Empty:
                if (not stdout_open and not stderr_open
                        and process.poll() is not None):
                    break
                continue
            if line is None:
                if name == "stdout":
                    stdout_open = False
                else:
                    stderr_open = False
                if (not stdout_open and not stderr_open
                        and process.poll() is not None):
                    break
                continue
            if name == "stderr":
                # Bounded concurrent drain: a full pipe can never deadlock
                # the worker, and diagnostics stay available.
                if stderr_total < stderr_limit:
                    keep = line[:stderr_limit - stderr_total]
                    stderr_chunks.append(keep)
                    stderr_total += len(keep)
                continue
            if consume_row(line) is False:
                stop_loop = True
                break
    finally:
        # Mark readers done, then bound process teardown.  Stop decisions ask
        # the worker to exit; a worker that ignores them is terminated.
        if result.get("status") in ("stopped", "cancelled"):
            try:
                process.wait(timeout=min(10.0, frame_timeout))
            except subprocess.TimeoutExpired:
                _terminate_process(process)
        else:
            try:
                process.wait(timeout=min(10.0, frame_timeout))
            except subprocess.TimeoutExpired:
                _terminate_process(process)
        if process.poll() is None:
            _terminate_process(process)
        # Never diagnose a frame after a stop: queued output is reported as
        # unexecuted evidence, not promoted into the campaign result.
        while True:
            try:
                name, line = events.get_nowait()
            except queue.Empty:
                break
            if line is not None and name == "stderr" and (
                    stderr_total < stderr_limit):
                keep = line[:stderr_limit - stderr_total]
                stderr_chunks.append(keep)
                stderr_total += len(keep)
        for thread in threads:
            thread.join(timeout=2.0)
        result["returncode"] = process.returncode
        result["stderr"] = "".join(stderr_chunks)
        if process.stdout is not None:
            process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()
        unexecuted = max(0, len(frames) - len(result["frames"]))
        if unexecuted:
            pending = [
                {"sequence": index + 1, "frame_dir": str(frames[index])}
                for index in range(len(result["frames"]), len(frames))
            ]
            result["unexecuted_frames"] = pending
            result["queued_frames"] = pending
        result["queue"] = {
            "depth": 0,
            "high_water": 1,
            "unexecuted": unexecuted,
            "max_pending": max_pending,
        }
    if result["status"] == "running":
        if result["returncode"] not in (0, None):
            result["status"] = "failed"
            result["stop_reason"] = "host_failure"
        elif len(result["frames"]) != len(frames):
            result["status"] = "incomplete"
            result["stop_reason"] = "frame_count"
            result["missing_frames"] = len(frames) - len(result["frames"])
        else:
            result["status"] = "complete"
            result["stop_reason"] = "frame_limit"
    fault_records = [
        item.get("fault_evidence") for item in result["frames"]
        if isinstance(item.get("fault_evidence"), dict)]
    result["fault_evidence"]["frames"] = fault_records
    result["fault_evidence"]["fired"] = any(
        record.get("fired") is True for record in fault_records)
    result["fault_evidence"]["reason"] = (
        "no fault was requested" if not fault else
        "the selected fault fired in at least one frame"
        if result["fault_evidence"]["fired"] else
        "the selected fault did not fire; the campaign is still a fault "
        "experiment and cannot be qualified")
    result["qualified"] = bool(
        result["status"] == "complete"
        and not fault
        and len(result["frames"]) == len(frames)
        and all(item.get("classification") == "qualified_match"
                and item.get("diagnostic_completed") is True
                for item in result["frames"]))
    result["metrics"] = {
        "frames": len(result["frames"]),
        "replay_seconds": {
            "average": statistics.mean(replay_times) if replay_times else 0.0,
            "median": statistics.median(replay_times) if replay_times else 0.0,
            "p95": _percentile(replay_times, 0.95),
            "worst": max(replay_times) if replay_times else 0.0,
        },
        "diagnosis_seconds": {
            "average": statistics.mean(diagnosis_times)
            if diagnosis_times else 0.0,
            "median": statistics.median(diagnosis_times)
            if diagnosis_times else 0.0,
            "p95": _percentile(diagnosis_times, 0.95),
            "worst": max(diagnosis_times) if diagnosis_times else 0.0,
        },
        "queue_high_water": 1,
        "max_pending": max_pending,
        "bytes_written": sum(
            path.stat().st_size for path in out_dir.rglob("*")
            if path.is_file()),
        "wall_seconds": time.monotonic() - started,
    }
    (out_dir / "campaign-report.json").write_text(
        json.dumps(result, indent=2) + "\n")
    (out_dir / "metrics.json").write_text(
        json.dumps(result["metrics"], indent=2) + "\n")
    result["metrics"]["bytes_written"] = sum(
        path.stat().st_size for path in out_dir.rglob("*")
        if path.is_file())
    (out_dir / "campaign-report.json").write_text(
        json.dumps(result, indent=2) + "\n")
    (out_dir / "metrics.json").write_text(
        json.dumps(result["metrics"], indent=2) + "\n")
    return result


_CAMPAIGN_TERMINAL_CLASSIFICATIONS = {
    "gpu_execution_failure", "invalid_provenance", "incomplete_capture",
    "incomplete_diagnostics",
}
_CAMPAIGN_TERMINAL_REASONS = {
    "gpu_execution_failure", "history_invalid", "host_failure",
    "frame_timeout", "overall_timeout", "frame_identity", "sequence_order",
    "tool_failure",
}
_CAMPAIGN_PIXEL_CLASSIFICATIONS = {
    "qualified_difference", "difference_with_partial_state_coverage",
    "unsupported_state",
}
_CAMPAIGN_PIXEL_AXIS = "divergent"


def _campaign_terminal_failure(report: dict) -> dict | None:
    """Return the first terminal execution/history/infrastructure failure.

    A terminal failure outranks every pixel result, including an earlier
    qualified difference.  A completed prefix that matched must never make a
    failed campaign look successful.
    """
    for row in report.get("frames") or []:
        if not isinstance(row, dict):
            continue
        sequence = row.get("sequence")
        if row.get("ok") is False:
            return {
                "kind": "gpu_execution_failure",
                "frame": sequence,
                "sequence": sequence,
                "detail": str(row.get("error") or row.get("stage")
                              or "Metal execution failed"),
            }
        if row.get("history_status") not in (1, None):
            return {
                "kind": "resource_history_failure",
                "frame": sequence,
                "sequence": sequence,
                "detail": f"history_status={row.get('history_status')}"
                          + (f": {row.get('error')}" if row.get("error") else ""),
            }
        classification = row.get("classification")
        if classification in _CAMPAIGN_TERMINAL_CLASSIFICATIONS:
            return {
                "kind": str(classification),
                "frame": sequence,
                "sequence": sequence,
                "detail": str((row.get("first_divergence") or {}).get("reason")
                              or row.get("error") or classification),
            }
    status = report.get("status")
    stop_reason = report.get("stop_reason")
    if status == "failed":
        return {
            "kind": str(stop_reason or "campaign_failure"),
            "frame": report.get("stopped_at"),
            "sequence": report.get("stopped_at"),
            "detail": str(report.get("error") or stop_reason
                          or "campaign failed"),
        }
    if stop_reason in _CAMPAIGN_TERMINAL_REASONS:
        return {
            "kind": str(stop_reason),
            "frame": report.get("stopped_at"),
            "sequence": report.get("stopped_at"),
            "detail": str(report.get("error") or stop_reason),
        }
    return None


def _campaign_row_trusted(row: dict) -> bool:
    """True when a row's pixel/checkpoint evidence is trustworthy.

    Only a frame whose diagnostic actually completed can supply pixel,
    checkpoint or classification evidence.  A terminal row (GPU failure,
    invalid provenance, incomplete capture or diagnostics), a failed history,
    or an explicitly invalid capture/provenance axis must never be promoted
    into a verified first-divergence claim.  Missing axes remain compatible
    with older synthetic reports; a missing diagnostic-completion marker does
    not.
    """
    if row.get("diagnostic_completed") is not True:
        return False
    if row.get("ok") is False:
        return False
    if row.get("history_status") not in (1, None):
        return False
    if row.get("classification") in _CAMPAIGN_TERMINAL_CLASSIFICATIONS:
        return False
    axes = row.get("axes") if isinstance(row.get("axes"), dict) else {}
    if axes.get("capture_validity") not in (None, "valid"):
        return False
    if axes.get("resource_provenance") not in (None, "verified"):
        return False
    if axes.get("gpu_execution") not in (None, "ok"):
        return False
    return True


def _campaign_pixel_divergence(row: dict) -> bool:
    """True only for a verified divergent final-pixel comparison.

    The classification alone is not enough: ``unsupported_state`` and some
    ``qualified_difference`` rows can be caused by intermediate or semantic
    mismatches while the final image matches.  Pixel divergence requires the
    authoritative ``pixel_comparison`` qualification axis to be ``divergent``
    and at least one mismatched final pixel, on a trustworthy frame.
    """
    if not _campaign_row_trusted(row):
        return False
    axes = row.get("axes") if isinstance(row.get("axes"), dict) else {}
    statistics = row.get("pixels") if isinstance(row.get("pixels"), dict) else {}
    try:
        mismatched = int(statistics.get("mismatched_pixels") or 0)
    except (TypeError, ValueError):
        mismatched = 0
    return (axes.get("pixel_comparison") == _CAMPAIGN_PIXEL_AXIS
            and mismatched > 0)


def _campaign_checkpoint_divergence(row: dict) -> bool:
    """True only for a confirmed authoritative intermediate checkpoint diff."""
    if not _campaign_row_trusted(row):
        return False
    validation = row.get("checkpoint_validation")
    if not isinstance(validation, dict) or validation.get("status") != "ok":
        return False
    try:
        return int(validation.get("divergent") or 0) > 0
    except (TypeError, ValueError):
        return False


def sequence_outcome(report: dict) -> tuple[str, str, str | None, str | None,
                                              bool, dict]:
    """Apply terminal-first campaign precedence.

    Returns ``(status, diagnostic, verdict, evidence, qualified, details)``.
    Rendering differences remain visible in ``details`` even when a later
    terminal failure supplies the overall verdict.

    ``first_difference`` is retained for v1 consumers as the earliest frame
    whose classification is any non-equivalence (including ``unsupported_state``
    and semantic/intermediate mismatches).  It is *not* necessarily a pixel
    difference.  The aggregate verdict, however, is derived from confirmed
    evidence across all trusted, diagnosed frames: any verified final-pixel or
    authoritative checkpoint difference makes the verdict ``different`` even
    when an earlier frame only observed unsupported state.  Terminal failures
    still outrank every rendering verdict.  Consumers that need the individual
    evidence should use:

    * ``first_pixel_divergent_frame`` -- first frame whose final pixel axis is
      ``divergent`` with mismatched-pixel statistics.
    * ``first_checkpoint_divergent_frame`` -- first frame with an authoritative
      intermediate checkpoint difference.
    * ``first_unqualified_frame`` -- first frame not classified
      ``qualified_match``.
    * ``terminal_failure`` -- first terminal execution/history/provenance
      failure, which outranks every pixel result.
    """
    rows = [row for row in report.get("frames") or []
            if isinstance(row, dict)]
    differences = [row for row in rows
                   if row.get("classification")
                   in _CAMPAIGN_PIXEL_CLASSIFICATIONS]
    first_difference = None
    if differences:
        row = differences[0]
        first_difference = {
            "frame": row.get("sequence"),
            "sequence": row.get("sequence"),
            "classification": row.get("classification"),
            "event": (row.get("first_divergence") or {}).get("event"),
            "operation": (row.get("first_divergence") or {}).get("operation"),
            "pixels": row.get("pixels"),
            "pixel_divergent": _campaign_pixel_divergence(row),
            "checkpoint_divergent": _campaign_checkpoint_divergence(row),
            "meaning": (
                "earliest classified non-equivalence; not necessarily a "
                "divergent final image"),
        }
    first_pixel = next(
        (row.get("sequence") for row in rows
         if _campaign_pixel_divergence(row)), None)
    first_checkpoint = next(
        (row.get("sequence") for row in rows
         if _campaign_checkpoint_divergence(row)), None)
    first_unqualified = next(
        (row.get("sequence") for row in rows
         if row.get("classification") != "qualified_match"), None)
    terminal = _campaign_terminal_failure(report)
    identities = {
        int(row.get("sequence")): {
            "present_index": row.get("present_index"),
            "scene_index": row.get("scene_index"),
        }
        for row in rows
        if isinstance(row.get("sequence"), int)
    }

    def identity_for(sequence):
        return identities.get(sequence) if sequence is not None else None

    details = {
        "campaign_status": report.get("status"),
        "campaign_execution": "ok",
        "stop_reason": report.get("stop_reason"),
        "stopped_at": report.get("stopped_at"),
        "first_difference": first_difference,
        "first_pixel_divergent_frame": first_pixel,
        "first_pixel_divergent_frame_identity": identity_for(first_pixel),
        "first_checkpoint_divergent_frame": first_checkpoint,
        "first_checkpoint_divergent_frame_identity": identity_for(
            first_checkpoint),
        "first_unqualified_frame": first_unqualified,
        "first_unqualified_frame_identity": identity_for(first_unqualified),
        "frame_identities": identities,
        "engine_identity": report.get("engine_identity"),
        "terminal_failure": terminal,
        "sequence_order": report.get("sequence_order"),
        "qualified": False,
    }
    if terminal is not None:
        status = ("failed" if terminal["kind"] in (
            "gpu_execution_failure", "host_failure", "frame_timeout",
            "overall_timeout", "tool_failure", "frame_identity",
            "sequence_order")
            else "invalid")
        details["campaign_execution"] = "failed"
        details["qualified"] = False
        return status, ("failed" if status == "failed" else "invalid"), None, \
            "invalid", False, details
    if report.get("status") == "cancelled":
        details["campaign_execution"] = "cancelled"
        return "refused", "refused", None, "unverified", False, details
    if report.get("status") == "incomplete":
        details["campaign_execution"] = "incomplete"
        return "incomplete", "incomplete", None, "unverified", False, details
    trusted = [row for row in rows if _campaign_row_trusted(row)]
    trusted_classifications = {
        row.get("classification") for row in trusted
        if row.get("classification") in (
            "qualified_difference", "difference_with_partial_state_coverage")
    }
    fault_experiment = report.get("fault_injection")
    if fault_experiment:
        evidence = report.get("fault_evidence") or {}
        fired = evidence.get("fired") is True
        details["fault_experiment"] = {
            "request": fault_experiment,
            "fired": fired,
            "evidence": evidence,
            "qualified": False,
            "note": (
                "a selected fault experiment is never a qualified campaign, "
                "even when the fault is pixel-neutral or did not fire"),
        }
        details["qualified"] = False
        if first_pixel is not None or first_checkpoint is not None                 or trusted_classifications:
            diagnostic = ("complete"
                          if "qualified_difference" in trusted_classifications
                          else "partial")
            return "ok", diagnostic, "different", "valid", False, details
        if fired:
            return "ok", "complete", "unverified", "valid", False, details
        return "incomplete", "incomplete", None, "valid", False, details
    # Aggregate from confirmed evidence across every diagnosed frame, not from
    # the earliest classified non-equivalence.  A later verified pixel or
    # checkpoint difference therefore outranks an earlier unsupported state.
    if first_pixel is not None or first_checkpoint is not None \
            or trusted_classifications:
        diagnostic = ("complete"
                      if "qualified_difference" in trusted_classifications
                      else "partial")
        return "ok", diagnostic, "different", "valid", False, details
    if any(row.get("classification") == "unsupported_state"
           for row in trusted):
        # Unsupported state prevents an equivalence claim, but with no
        # verified pixel or checkpoint difference the verdict is unverified.
        return "ok", "partial", "unverified", "valid", False, details
    if (report.get("qualified")
            and first_unqualified is None
            and all(row.get("classification") == "qualified_match"
                    and row.get("diagnostic_completed") is True
                    for row in rows)):
        details["qualified"] = True
        return "ok", "complete", "equal", "valid", True, details
    return "incomplete", "incomplete", None, "unverified", False, details
