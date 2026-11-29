"""Public Python and command-line access to EU4 scientific operations."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation import (gfx_align, gfx_case, gfx_diagnostics, gfx_dual_run,
                        gfx_event_evidence, gfx_frame_graph,
                        gfx_independent_replay, gfx_replay_case,
                        gfx_scenario)  # noqa: E402
from automation import evidence_index, gfx_frame_compare, gfx_session, launch_lease  # noqa: E402

SCHEMA = "eu4-agent-tool/v2"
COMPACT_OUTPUT_CAP = 8192


def _envelope(tool: str, status: str, result=None, *, reason: str = "",
              verdict: str | None = None, diagnostic: str | None = None,
              evidence: str | None = None, qualified: bool | None = None) -> dict:
    value = {"schema": SCHEMA, "tool": tool, "status": status,
             "ok": status in ("ok", "pass", "complete", "completed", "partial", "match", "stopped"),
             "result": result if result is not None else {}}
    if reason:
        value["reason"] = str(reason)[:768]
    outcome = {key: item for key, item in (
        ("verdict", verdict), ("diagnostic", diagnostic),
        ("evidence", evidence), ("qualified", qualified),
    ) if item is not None}
    if outcome:
        value["outcome"] = outcome
    return value


def _emit_text(value: dict) -> str:
    return json.dumps(value, ensure_ascii=False) + "\n"


def _save_report(value: dict, name: str, *, encoded: str | None = None) -> Path:
    from tempfile import mkdtemp

    directory = Path(".local/agent-tools").resolve()
    directory.mkdir(parents=True, exist_ok=True)
    path = Path(mkdtemp(dir=directory)) / name
    path.write_text(encoded if encoded is not None else _emit_text(value), encoding="utf-8")
    return path


def _scalars(row, keys) -> dict:
    if not isinstance(row, dict):
        return {}
    return {key: item[:160] if isinstance(item, str) else item
            for key in keys if type(item := row.get(key)) in (str, int, float)}


def _summary(value: dict, essentials: dict, *, save: bool = False) -> dict:
    """Omit display details without changing the scientific result."""
    encoded = _emit_text(value)
    if len(encoded.encode()) <= COMPACT_OUTPUT_CAP:
        return value
    result = value["result"]
    findings = _scalars(result, ("classification", "health", "stop_reason",
                                 "first_pixel_divergent_frame", "first_checkpoint_divergent_frame"))
    for key, fields in (
        ("first_divergence", ("event", "frame", "resource", "target", "kind", "confidence")),
        ("first_difference", ("event", "frame", "resource", "target", "kind", "confidence", "classification")),
        ("first_discrepancy", ("reference_frame", "candidate_frame")),
        ("divergence", ("event", "frame", "resource", "target", "kind", "confidence", "status")),
        ("terminal_failure", ("frame", "event", "kind", "detail")),
    ):
        if finding := _scalars(result.get(key), fields):
            findings[key] = finding
    missing = result.get("missing_evidence")
    if isinstance(missing, list) and missing:
        first = missing[0]
        if isinstance(first, dict):
            first = first.get("reason")
        if isinstance(first, str):
            findings["limitation"] = first[:160]
    if save:
        report = value
        saved_text = encoded
        if result.get("temporal_report"):
            report = {**value, "result": {key: item for key, item in result.items()
                                         if key != "temporal"}}
            saved_text = None
        essentials = {**essentials, "report": str(_save_report(
            report, "public-result.json", encoded=saved_text))}
    compact = {**value, "result": {**essentials, **findings, "details_omitted": True}}
    if len(_emit_text(compact).encode()) > COMPACT_OUTPUT_CAP:
        # Keep the authoritative report path even when optional locators are verbose.
        report = {key: essentials[key] for key in ("report", "receipt", "revision", "mode", "qualified")
                  if key in essentials}
        compact["result"] = {**report, **findings, "details_omitted": True}
    return compact


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path}: not an object")
    return value


def _run_module(module: str, args: list[str], *, timeout: float = 600.0) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", module, *args],
        cwd=ROOT, capture_output=True, text=True, check=False, timeout=timeout,
    )
    text = completed.stdout.strip()
    parsed = None
    parse_error = ""
    if not text:
        parse_error = completed.stderr.strip() or "tool produced no output"
    else:
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            parse_error = f"tool output is not JSON: {exc}"
    return {"module": module, "exit_code": completed.returncode,
            "value": parsed if isinstance(parsed, dict) else None,
            "stderr": completed.stderr[-4000:], "parse_error": parse_error}


def _subprocess_failure(tool: str, run: dict) -> dict:
    report = run["value"] or {}
    detail = run["parse_error"] or report.get("reason") or report.get("stderr") or run["stderr"]
    result = {"exit_code": run["exit_code"]}
    if (returncode := report.get("returncode")) is not None:
        result["worker_exit_code"] = returncode
        detail = detail or f"worker exited with status {returncode}"
    return _envelope(tool, "failed", result, reason=f"{run['module']}: {detail or 'execution failed'}")


def _session_dirs(path: Path) -> list[Path]:
    """Resolve a session directory or every session under a campaign root."""
    path = Path(path)
    if (path / "result.json").is_file() or (path / "session.json").is_file():
        return [path]
    if path.is_dir():
        found = [
            child for child in sorted(path.glob("session-*"))
            if child.is_dir() and (child / "result.json").is_file()
        ]
        if found:
            return found
    return []


def _optional_json(path: Path) -> dict:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _max_frames(result: dict) -> int:
    value = (result.get("qualification") or {}).get("requested_frames")
    if type(value) is int and value > 0:
        return value
    scenario = result.get("scenario") or {}
    value = (scenario.get("observation") or {}).get("max_frames")
    return value if type(value) is int and value > 0 else 1


def _recompute_classification(result: dict) -> tuple[dict | None, str]:
    if not result:
        return None, "no result.json"
    try:
        value = gfx_dual_run.classify_campaign(
            result, result.get("scenario") or {}, max_frames=_max_frames(result))
        return value, ""
    except Exception as exc:  # noqa: BLE001 - a recorded schema may be older
        return None, f"{type(exc).__name__}: {exc}"


def _staticity(run: Path, result: dict) -> dict:
    """Pair-local staticity from the recorded campaign dumps.

    This uses the same predicate as campaign classification.  A recorded
    session whose dumps predate the collector's ``valid`` marker stays
    unverified rather than being inferred from its digests.
    """
    required = int(((result.get("scenario") or {}).get("settle") or {}).get(
        "stable_frames", 1) or 1)
    comparison = (result.get("frames") or {}).get("comparison") or {}
    pair = comparison.get("first_failure") or (
        result.get("frames") or {}).get("last_pair") or {}
    frames = {
        "reference": pair.get("frame_index"),
        "candidate": pair.get("candidate_frame_index", pair.get("frame_index")),
    }
    session = result.get("session_id") or (
        (result.get("session") or {}).get("session_id")
        if isinstance(result.get("session"), dict) else None)
    value = gfx_align.scene_staticity(
        result.get("dumps"), required=required, frames=frames,
        session=session)
    value["source"] = "result.dumps"
    return value


def _compact_pair(pair: dict | None) -> dict | None:
    if not isinstance(pair, dict):
        return None
    comparison = pair.get("comparison") or {}
    statistics = comparison.get("statistics") or {}
    return {
        "reference_frame": pair.get("frame_index"),
        "candidate_frame": pair.get("candidate_frame_index"),
        "alignment_status": (comparison.get("alignment") or {}).get("status"),
        "alignment_evidence": (comparison.get("alignment") or {}).get("evidence"),
        "reference": {
            "game_day": (pair.get("reference") or {}).get("game_day"),
            "update_identity": (pair.get("reference") or {}).get("update_identity"),
            "caller_signature": (pair.get("reference") or {}).get("caller_signature"),
            "draws": (pair.get("reference") or {}).get("draws"),
            "sha256": (pair.get("reference") or {}).get("sha256"),
        },
        "candidate": {
            "game_day": (pair.get("candidate") or {}).get("game_day"),
            "update_identity": (pair.get("candidate") or {}).get("update_identity"),
            "caller_signature": (pair.get("candidate") or {}).get("caller_signature"),
            "draws": (pair.get("candidate") or {}).get("draws"),
            "sha256": (pair.get("candidate") or {}).get("sha256"),
        },
        "comparison": {
            "status": comparison.get("status"),
            "reasons": (comparison.get("reasons") or [])[:6],
            "statistics": {
                key: statistics.get(key) for key in (
                    "pixels", "mismatched_pixels", "mismatched_fraction",
                    "max_channel_error", "mean_abs_error", "difference_bbox")
            },
        },
    }


def _missing_evidence(result: dict, pair: dict | None, staticity: dict,
                      health: dict) -> list[str]:
    missing: list[str] = []
    if pair is None:
        missing.append("a paired frame with preserved raw payloads")
        return missing
    dumps = pair.get("dumps") or {}
    for role in ("reference", "candidate"):
        if not ((dumps.get(role) or {}).get("found") or {}):
            missing.append(f"{role} raw frame payload for the compared index")
    if not staticity.get("verified"):
        missing.append(
            "consecutive identical full-resolution frame digests on both sides "
            "(staticity is unverified)")
    comparison = pair.get("comparison") or {}
    if comparison.get("status") in (gfx_frame_compare.UNVERIFIED, "not_compared", None):
        missing.append("an aligned pixel comparison with valid raw payloads")
    if health.get("verdict") == "unknown":
        missing.append("a diagnostic event that establishes GPU execution health")
    if not result.get("semantic"):
        missing.append(
            "per-draw semantic operation prefix for the failing frame "
            "(only needed once staticity and correspondence are established)")
    return missing


def eu4_re_query(args: argparse.Namespace) -> dict:
    from reverse_engineering import re_query

    if args.re_op == "provenance":
        value = re_query.query_provenance(index=args.index)
    elif args.re_op == "struct":
        value = re_query.query_struct(args.target, limit=args.limit)
    elif args.re_op == "resolve":
        value = re_query.query_resolve(args.target, index=args.index, limit=args.limit)
    elif args.re_op in ("function", "decompile"):
        value = re_query.query_function(args.target, index=args.index,
                                        max_bytes=args.max_bytes)
        if args.re_op == "decompile":
            value["operation"] = "decompile"
    elif args.re_op in ("callers", "callees"):
        value = re_query.query_edges(args.target, direction=args.re_op, index=args.index)
    elif args.re_op == "xrefs":
        value = re_query.query_xrefs(args.target, index=args.index)
    elif args.re_op == "abi":
        value = re_query.query_abi(args.target, index=args.index)
    else:
        raise ValueError(f"unknown re operation: {args.re_op}")
    status = value.get("status", "unavailable")
    result = dict(value.get("result") or {})
    result["truncated"] = bool(value.get("truncated"))
    return _envelope("eu4_re_query", status, result,
                     reason=value.get("reason", ""))


def eu4_research(args: argparse.Namespace) -> dict:
    """Translate the typed request to the sealed-snapshot research CLI.

    The CLI owns corpus validation, statuses and bounds; this adapter only
    validates the arguments it forwards and maps the document into the shared
    envelope.
    """
    from reverse_engineering import research

    operation = args.research_op
    if operation != "status" and not args.target:
        return _envelope("eu4_research", "error",
                         reason=f"{operation} requires a target RVA or symbol")
    argv = [operation]
    if operation != "status":
        argv.append(args.target)
    if operation == "resolve":
        if args.limit is not None:
            argv += ["--limit", str(args.limit)]
    elif operation == "function":
        argv += ["--view", args.view,
                 "--static-offset", str(args.static_offset),
                 "--decompile-offset", str(args.decompile_offset)]
        if args.limit is not None:
            argv += ["--limit", str(args.limit)]
    elif operation == "xrefs":
        argv += ["--incoming-offset", str(args.incoming_offset),
                 "--outgoing-offset", str(args.outgoing_offset),
                 "--callsite-offset", str(args.callsite_offset)]
    if args.baseline_revision:
        argv += ["--baseline-revision", args.baseline_revision]
    argv += ["--max-bytes", str(args.max_bytes)]

    buffer = io.StringIO()
    errors = io.StringIO()
    with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(errors):
        try:
            code = research.main(argv)
        except SystemExit as exc:
            return _envelope("eu4_research", "error", reason=errors.getvalue().strip() or f"sealed research rejected arguments (exit {exc.code})")
    text = buffer.getvalue().strip()
    if not text:
        return _envelope(
            "eu4_research", "error",
            reason=(f"sealed-snapshot research rejected the request "
                    f"(exit {code}): {errors.getvalue().strip()}"))
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        return _envelope("eu4_research", "failed",
                         reason=f"research output is not JSON: {exc}")
    if not isinstance(document, dict):
        return _envelope("eu4_research", "failed",
                         reason="research output is not an object")
    status = str(document.get("status") or "unavailable")
    return _envelope("eu4_research", status, document,
                     reason=str(document.get("reason") or ""))


def discover_evidence(*, roots, query=None, classification=None, since=None,
                      limit=20, offset=0, locator_limit=None,
                      locator_offset=0) -> dict:
    return evidence_index.discover(
        configured_roots=roots,
        query=query,
        classification=classification,
        since=since,
        limit=limit,
        offset=offset,
        locator_limit=locator_limit,
        locator_offset=locator_offset,
    )


def eu4_session(args: argparse.Namespace) -> dict:
    if args.session_op == "list":
        return _envelope("eu4_session", "ok", gfx_session.list_sessions(
            include_history=args.include_history, status=args.status,
            limit=args.limit, offset=args.offset))
    if args.session_op == "lease":
        executable = Path(args.executable).expanduser() if args.executable else None
        if executable is None:
            from reverse_engineering import paths
            executable = paths.executable_path()
        return _envelope("eu4_session", "ok",
                         launch_lease.inspect(executable))
    if args.session_op == "discover":
        discovery = discover_evidence(
            roots=args.evidence_root,
            query=args.query,
            classification=args.classification,
            since=args.since,
            limit=int(getattr(args, "limit", 20) or 20),
            offset=int(getattr(args, "offset", 0) or 0),
            locator_limit=getattr(args, "locator_limit", None),
            locator_offset=int(
                getattr(args, "locator_offset", 0) or 0),
        )
        return _envelope("eu4_session", "ok", discovery)
    if not args.run:
        return _envelope("eu4_session", "error", reason="inspect and terminate require --run")
    run = Path(args.run).expanduser().resolve()
    if args.session_op == "inspect":
        return _envelope("eu4_session", "ok", gfx_session.Session.load(run))
    if args.session_op == "terminate":
        state = _read_json(run / "session.json")
        worktree = Path(str(state.get("worktree", ""))).expanduser().resolve()
        if not getattr(args, "force", False) and worktree != ROOT.resolve():
            return _envelope(
                "eu4_session", "refused", reason=(
                    "session belongs to another worktree; pass --force only if "
                    "you own it"))
        processes = state.get("processes") or []
        results = []
        for row in processes:
            identity = gfx_session.ProcessIdentity.from_dict(row)
            results.append(gfx_session.terminate_owned(
                identity, grace_seconds=args.grace).as_dict())
        return _envelope("eu4_session", "ok", {
            "session_id": state.get("session_id"),
            "terminations": results,
        })
    raise ValueError(f"unknown session operation: {args.session_op}")


FRAME_STREAM_LIMIT = 200000
_FRAME_COMPACT_FIELDS = (
    "frame_index", "backend", "pid", "game_day", "update_identity",
    "caller_signature", "draws", "distinct_callers", "width", "height",
    "origin", "pixel_format", "sha256", "preview_sha256", "capture_valid",
    "gpu_completed", "skipped_before", "ts_ms", "error",
)


def _compact_frame(row: dict, role: str) -> dict:
    value = {name: row.get(name) for name in _FRAME_COMPACT_FIELDS}
    value["role"] = role
    return value


def _observation_streams(run: Path, role: str | None) -> list[tuple[str, Path]]:
    roles = [role] if role else ["reference", "candidate"]
    streams: list[tuple[str, Path]] = []
    seen: set[Path] = set()
    for name in roles:
        path = run / name / "observe" / "frame-observe.jsonl"
        if not path.is_file():
            path = run / "observe" / "frame-observe.jsonl"
        if not path.is_file() or path in seen:
            continue
        seen.add(path)
        streams.append((name, path))
    return streams


def _read_frames(run: Path, *, role: str | None, requested: list[int],
                 around: int, limit: int, offset: int,
                 full: bool) -> dict:
    if limit < 1:
        raise ValueError("frame limit must be >= 1")
    if offset < 0:
        raise ValueError("frame offset must be >= 0")
    if around < 0:
        raise ValueError("frame neighbour radius must be >= 0")
    wanted: set[int] = set()
    for index in requested:
        wanted.update(range(max(0, index - around), index + around + 1))
    streams = _observation_streams(run, role)
    if not streams:
        return {
            "run_dir": str(run), "streams": [], "frames": [], "count": 0,
            "matched": 0, "requested_frames": requested, "around": around,
            "offset": offset, "limit": limit, "truncated": False,
            "next_offset": None, "missing_frames": sorted(set(requested)),
            "missing_by_role": {}, "available_by_role": {},
            "counts": {"observations_scanned": 0, "matched": 0, "returned": 0,
                       "omitted": 0},
            "scan_truncated": False,
            "reason": f"no frame-observation stream in {run}",
        }
    matched: list[tuple[str, int, dict]] = []
    available: dict[str, list[int]] = {}
    found: set[int] = set()
    found_by_role: dict[str, set[int]] = {name: set() for name, _ in streams}
    stream_reports = []
    scanned = 0
    scan_truncated = False
    for name, path in streams:
        indices: list[int] = []
        try:
            with path.open("r", encoding="utf-8", errors="replace") as source:
                for line in source:
                    if scanned >= FRAME_STREAM_LIMIT:
                        scan_truncated = True
                        break
                    scanned += 1
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        value = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(value, dict):
                        continue
                    index = value.get("frame_index")
                    if type(index) is not int:
                        continue
                    indices.append(index)
                    found_by_role[name].add(index)
                    if wanted and index not in wanted:
                        continue
                    found.add(index)
                    matched.append((name, index, value))
        except OSError:
            continue
        available[name] = indices
        stream_reports.append({
            "role": name, "path": str(path), "observations": len(indices),
            "frame_range": [min(indices), max(indices)] if indices else None,
        })
    matched.sort(key=lambda item: (item[0], item[1]))
    page = matched[offset:offset + limit]
    rows = [
        value if full else _compact_frame(value, name)
        for name, _index, value in page
    ]
    missing = sorted(set(requested) - found) if requested else []
    missing_by_role = {
        name: sorted(set(requested) - indices)
        for name, indices in found_by_role.items() if requested
    }
    return {
        "run_dir": str(run),
        "streams": stream_reports,
        "requested_frames": requested,
        "around": around,
        "roles": [name for name, _ in streams],
        "frames": rows,
        "count": len(rows),
        "returned": len(rows),
        "matched": len(matched),
        "offset": offset,
        "limit": limit,
        "truncated": offset + len(rows) < len(matched),
        "next_offset": (offset + len(rows)) if offset + len(rows) < len(matched) else None,
        "omitted": max(0, len(matched) - offset - len(rows)),
        "missing_frames": missing,
        "missing_by_role": {name: value for name, value in missing_by_role.items() if value},
        "available_by_role": {name: len(indices) for name, indices in available.items()},
        "counts": {
            "observations_scanned": scanned,
            "matched": len(matched),
            "returned": len(rows),
            "omitted": max(0, len(matched) - offset - len(rows)),
        },
        "scan_truncated": scan_truncated,
        "raw": bool(full),
    }


def eu4_capture(args: argparse.Namespace) -> dict:
    if args.capture_op == "gl-control":
        from automation import gfx_gl_control

        run = Path(args.run).resolve() if args.run else None
        frames = [Path(args.frame_dir)] if args.frame_dir else (
            sorted((run / "frames").glob("frame-*")) if run else [])
        if not frames and run and (run / "frame-events.jsonl").is_file():
            frames = [run]
        if not frames:
            return _envelope("eu4_capture", "error", reason="gl-control requires --frame-dir or a run with frames")
        reports = []
        try:
            for frame in frames:
                reports.append(gfx_gl_control.control_frame(frame))
        except gfx_gl_control.ControlError as exc:
            return _envelope("eu4_capture", "invalid", {"frame": str(frame), "kind": exc.kind},
                             evidence="invalid", reason=str(exc))
        statuses = {report["status"] for report in reports}
        status = ("match" if statuses == {"match"} else
                  next((state for state in ("invalid", "different") if state in statuses), "incomplete"))
        summary = {"frame_dir": str(args.frame_dir or run), "scope": "captured_transfer",
                   "frame_count": len(reports)}
        result = {**summary, "reports": reports}
        value = _envelope("eu4_capture", "ok" if status in ("match", "different") else status,
                          result, verdict="equal" if status == "match" else status,
                          evidence={"invalid": "invalid", "incomplete": "unverified"}.get(status, "valid"))
        return value if args.full else _summary(value, summary, save=True)

    if args.capture_op == "gl-control-compare":
        from automation import gfx_gl_control_qualification as control_qualification

        if None in (args.live_image, args.control_image, args.width, args.height):
            return _envelope(
                "eu4_capture", "error",
                reason="gl-control-compare requires --live-image, --control-image, --width and --height")
        try:
            value = control_qualification.compare(
                args.live_image, args.control_image, args.width, args.height)
        except control_qualification.QualificationError as exc:
            return _envelope(
                "eu4_capture", "invalid", {"kind": exc.kind, "detail": exc.detail},
                 verdict=None, evidence="invalid", qualified=False,
                reason=str(exc))
        return _envelope(
            "eu4_capture", "ok", value,
            verdict="equal" if value["exact"] else "different",
            evidence="valid", qualified=False, reason="BGRA comparison only")

    if args.capture_op == "graph":
        if not args.frame_dir:
            return _envelope("eu4_capture", "error", reason="graph requires --frame-dir")
        from automation import gfx_prefix_check

        frame = Path(args.frame_dir)
        trusted = gfx_prefix_check.verify_adjacent_trusted_evidence(frame)
        graph = gfx_frame_graph.build(frame, trusted_evidence=trusted)
        request = gfx_frame_graph.checkpoint_request(graph)
        result = {"frame_dir": str(args.frame_dir), "counts": graph.get("counts"),
                  "boundary": graph.get("boundary"), "reasons": graph.get("reasons"),
                  "checkpoints": gfx_frame_graph.provenance_matrix(graph, request.get("checkpoints") or [])}
        status = {"complete": "ok", "partial": "partial"}.get(graph["status"], "invalid")
        if args.full:
            return _envelope("eu4_capture", status, graph)
        path = _save_report(graph, "dependency-graph.json")
        result["report"] = str(path)
        return _summary(_envelope("eu4_capture", status, result),
                        {"report": str(path), "counts": result["counts"]})
    run = Path(args.run).expanduser().resolve() if args.run else None
    if args.capture_op == "health":
        if run is None:
            return _envelope("eu4_capture", "error", reason="health requires --run")
        sessions = _session_dirs(run) or [run]
        def inspect(directory):
            recorded = _optional_json(directory / "result.json")
            health = gfx_diagnostics.session_health(directory, recorded)
            gate = gfx_diagnostics.health_gate(health, result_requires_pixels=args.require_pixels)
            return {"run_dir": str(directory), "health": health, "gate": gate}

        if len(sessions) == 1:
            result = inspect(sessions[0])
            gate = result["gate"]
            return _envelope("eu4_capture", "ok", result, reason=gate.get("reason") or "",
                             verdict=result["health"]["verdict"],
                             evidence="invalid" if gate.get("status") == "failed" else gate.get("status"))
        limit = max(1, min(args.limit, 50))
        offset = max(0, args.offset)
        end = offset + limit
        rows = [inspect(directory) for directory in sessions[offset:end]]
        return _envelope("eu4_capture", "ok", {
            "sessions": [{"run_dir": row["run_dir"], "health": row["health"]["verdict"],
                          "gate": row["gate"]["status"]} for row in rows],
            "next_offset": end if end < len(sessions) else None,
        })
    if args.capture_op == "frames":
        if run is None:
            return _envelope("eu4_capture", "error",
                             reason="frames requires --run")
        frames = _read_frames(
            run,
            role=getattr(args, "role", None),
            requested=sorted({int(value) for value in (args.frame or [])}),
            around=int(getattr(args, "around", 0) or 0),
            limit=int(getattr(args, "limit", 20) or 20),
            offset=int(getattr(args, "offset", 0) or 0),
            full=bool(getattr(args, "full", False)),
        )
        if not frames["streams"]:
            return _envelope("eu4_capture", "unavailable", frames,
                             reason=frames["reason"])
        if frames["missing_frames"]:
            return _envelope(
                "eu4_capture", "incomplete", frames,
                reason=(f"requested frame(s) {frames['missing_frames']} are "
                        f"absent from the available streams; lower --around or "
                        f"inspect --full observations"))
        if frames["scan_truncated"]:
            return _envelope(
                "eu4_capture", "partial", frames,
                reason=(f"stream scan stopped at {FRAME_STREAM_LIMIT} "
                        "observation lines; raise the bound or use --frame"))
        return _envelope("eu4_capture", "ok", frames)
    if args.capture_op == "request":
        if run is None:
            return _envelope("eu4_capture", "error",
                             reason="request requires --run")
        if not args.role:
            return _envelope("eu4_capture", "error",
                             reason="request requires --role")
        role_dir = run / args.role
        observe = role_dir / "observe"
        if not observe.is_dir():
            return _envelope("eu4_capture", "unavailable",
                             reason=f"no observation directory: {observe}")
        frames = [int(value) for value in args.frame]
        try:
            request_id = gfx_dual_run._request_dumps(
                {"observe_dir": observe}, frames)
        except gfx_dual_run.RequestError as exc:
            return _envelope("eu4_capture", "refused", reason=str(exc))
        request = observe / "capture-request.json"
        return _envelope("eu4_capture", "ok", {
            "request": str(request),
            "frames": sorted(set(frames)),
            "request_id": request_id,
            "capacity": gfx_dual_run.NATIVE_REQUEST_CAPACITY,
        })
    if args.capture_op == "probe":
        if not args.output:
            return _envelope("eu4_capture", "error", reason="probe requires --output")
        argv = ["automation.live_gfx", "probe", "--backend", "metal",
                "--checkpoint", args.checkpoint, "--occurrence", str(args.occurrence),
                "--output", args.output]
        if args.caller_rva:
            argv += ["--caller-rva", args.caller_rva]
        if args.shader_cache:
            argv += ["--shader-cache", args.shader_cache]
        if args.timeout:
            argv += ["--timeout", str(args.timeout)]
        run = _run_module("automation.live_gfx", argv[1:],
                          timeout=(args.timeout or 300) + 120)
        value = run["value"]
        if value is None:
            return _subprocess_failure("eu4_capture", run)
        overall = value.get("overall")
        complete = (run["exit_code"] == 0 and overall in ("presented", "captured")
                    and (value.get("status") or {}).get("pixels_captured") is True)
        return _envelope("eu4_capture", "ok" if complete else "incomplete" if run["exit_code"] in (0, 2, 3)
                         else "failed", value, verdict=overall,
                         evidence="valid" if complete else "unverified",
                         reason="" if complete else run["stderr"] or "no accepted pixel result")
    raise ValueError(f"unknown capture operation: {args.capture_op}")


def eu4_diff_run(args: argparse.Namespace) -> dict:
    scenario = gfx_scenario.load(Path(args.scenario))
    result = gfx_dual_run.run_campaign(
        scenario,
        run_root=Path(args.run_root),
        shader_cache=Path(args.shader_cache) if args.shader_cache else None,
        qualified_sources=(Path(args.qualified_sources) if args.qualified_sources
                           else ROOT / "analysis" / "gfx-shader" / "v0" / "qualified-sources.json"),
        mode=args.mode,
        max_frames=args.max_frames,
        profile=args.profile,
        staggered=bool(getattr(args, "staggered", False)),
        stagger_wait_seconds=float(getattr(args, "stagger_wait", 600.0)),
        background=bool(getattr(args, "background", False)),
        display_name=getattr(args, "display_name", "EU4 Test"),
    )
    qualification = result.get("qualification")
    if qualification is None:
        qualification = gfx_dual_run.classify_campaign(
            result, scenario,
            max_frames=int(args.max_frames or scenario["observation"]["max_frames"]),
        )
    return _envelope("eu4_diff_run", "failed" if result.get("error") else "ok", {
        "run_dir": result.get("run_dir"),
        "classification": qualification["status"],
        "stop": result.get("stop"),
    }, reason=result.get("error") or "",
        verdict=_verdict_from_status(((result.get("frames") or {}).get("comparison") or {}).get("status")))


def _verdict_from_status(status: str | None) -> str | None:
    return {
        gfx_frame_compare.PASS: "equal",
        gfx_frame_compare.FAIL: "different",
        gfx_frame_compare.UNVERIFIED: "unverified",
    }.get(str(status or ""), None)


def eu4_diff_inspect(args: argparse.Namespace) -> dict:
    run = Path(args.run).expanduser().resolve()
    sessions = _session_dirs(run)
    if args.limit < 1 or args.offset < 0:
        raise ValueError("limit must be positive and offset must be non-negative")
    if not sessions:
        for name in ("diagnostic-report.json", "replay-report.json"):
            if (path := run / name).is_file():
                return _diagnosis_result(_read_json(path), path, full=args.full, tool="eu4_diff_inspect")
        return _envelope("eu4_diff_inspect", "not_found", {"run_dir": str(run)},
                         reason="no retained result, replay or diagnostic report")
    if len(sessions) > 1:
        page = sessions[args.offset:args.offset + min(args.limit, 50)]
        end = args.offset + len(page)
        return _envelope("eu4_diff_inspect", "ok", {
            "sessions": [str(directory) for directory in page],
            "next_offset": end if end < len(sessions) else None,
        })
    directory = sessions[0]
    path = directory / "result.json"
    result = _read_json(path)
    frames = result.get("frames") or {}
    comparison = frames.get("comparison") or {}
    pair = comparison.get("first_failure") or frames.get("last_pair")
    recomputed, error = _recompute_classification(result)
    classification = (recomputed or {}).get("status") or result.get("classification")
    health = gfx_diagnostics.session_health(directory, result)
    staticity = _staticity(directory, result)
    report = {
        "report": str(path), "run_dir": str(directory),
        "classification": classification, "first_discrepancy": _compact_pair(pair),
        "staticity": {key: staticity.get(key) for key in ("status", "verified", "reasons")},
        "health": health["verdict"],
        "missing_evidence": _missing_evidence(result, pair, staticity, health),
    }
    if error:
        report["reclassification_unavailable"] = error
    if args.build_case:
        report["case"] = gfx_case.build_case(directory)
    status, reason = "ok", ""
    if args.temporal:
        report["temporal"] = temporal = gfx_frame_compare.inspect_temporal(
            directory, pair, window=args.temporal_window,
            reference_frame=args.reference_frame, candidate_frame=args.candidate_frame,
            write_artifacts=args.temporal_artifacts, artifact_dir=args.temporal_artifact_dir)
        status = {"error": "refused", "incomplete": "incomplete",
                  "partial": "partial"}.get(temporal.get("status"), "ok")
        reason = temporal.get("reason") or ""
        report["temporal_report"] = str(_save_report(temporal, "temporal-report.json"))
    if args.full:
        report["recorded"] = result
    evidence = "unverified" if report["missing_evidence"] else "valid"
    if classification in ("gpu_execution_failure", "process_failure", "infrastructure_failure"):
        evidence = "invalid"
    return _envelope("eu4_diff_inspect", status, report, evidence=evidence, reason=reason,
                     verdict=_verdict_from_status(comparison.get("status")))


def _dependency_failure(tool: str, path: Path | None = None) -> dict | None:
    """Return an actionable unavailable envelope when NumPy is absent."""
    if gfx_frame_compare.np is not None:
        return None
    return _envelope(tool, "unavailable", {"path": str(path)},
                     reason="numpy is not importable by " + sys.executable + "; "
                            "run python -m automation.python_runtime resolve")


def _case_replay_outcome(result: dict) -> tuple[str, str, str | None, str | None]:
    """Map a case-repro status to (status, diagnostic, verdict, evidence)."""
    replay_status = str(result.get("status") or "unavailable")
    reason = str(result.get("reason") or "")
    verdict = _verdict_from_status(replay_status)
    if verdict is not None:
        return "ok", "complete", verdict, "valid"
    if "numpy" in reason.lower() or "unavailable" in replay_status:
        return "unavailable", "unavailable", None, None
    return "incomplete", "incomplete", None, "unverified"


def _case_verification_outcome(verification: dict) -> tuple[str, str]:
    if verification.get("ok"):
        return "ok", "valid"
    problems = [str(item) for item in verification.get("problems") or []]
    expected_incomplete = [item for item in problems
                           if item == "reproduction is explicitly incomplete"]
    additional = [item for item in problems
                  if item not in expected_incomplete]
    if (verification.get("reproduction_status") == "incomplete"
            and expected_incomplete and not additional):
        return "incomplete", "unverified"
    return "invalid", "invalid"


def _diagnosis_report(case_path: Path, manifest: dict) -> dict:
    """Load the existing diagnostic report; never synthesize one."""
    relative = (manifest.get("diagnostic_report")
                or manifest.get("report"))
    names = [relative] if isinstance(relative, str) and relative else [
        "diagnostic-report.json", "report.json"]
    for name in names:
        path = case_path / str(name)
        if path.is_file():
            value = _optional_json(path)
            if value:
                inner = value.get("diagnosis")
                if isinstance(inner, dict) and ("pixels" in inner
                                                or "classification" in inner):
                    return inner
                return value
    return {}


def _strategy_b_verify(case_path: Path) -> dict:
    try:
        return gfx_replay_case.verify(case_path)
    except (RuntimeError, OSError, ValueError) as exc:
        return {"ok": False, "problems": [f"{type(exc).__name__}: {exc}"]}


def _strategy_b_verify_result(case_path: Path, schema: str, manifest: dict,
                              verification: dict, *, compact: bool = True,
                              tool: str = "eu4_replay") -> dict:
    status, evidence = _case_verification_outcome(verification)
    diagnosis = _diagnosis_report(case_path, manifest)
    locator = manifest.get("diagnostic_report") or manifest.get("report")
    result = {
        "case": str(case_path), "schema": schema, "case_id": manifest.get("case_id"),
        "classification": diagnosis.get("classification") or manifest.get("classification"),
        "first_divergence": diagnosis.get("first_divergence"),
        "reproduction_status": verification.get("reproduction_status"),
    }
    if locator or diagnosis:
        result["report"] = str(case_path / (locator or (
            "diagnostic-report.json" if (case_path / "diagnostic-report.json").is_file()
            else "report.json")))
    if not compact:
        result.update(verification=verification, manifest=manifest, diagnosis=diagnosis)
    value = _envelope(tool, status, result, evidence=evidence,
                      reason="; ".join(map(str, verification.get("problems") or [])))
    return _summary(value, {key: result[key] for key in
                            ("case", "case_id", "report", "classification") if key in result}
                    ) if compact else value


def _case_invalid_envelope(tool: str, path: Path, kind: str,
                           schema: str, detail: str) -> dict:
    return _envelope(tool, "invalid", {"case": str(path), "kind": kind, "schema": schema},
                     reason=detail or "unsupported retained case", evidence="invalid")


def _diagnosis_result(report: dict, path: Path, *, full: bool,
                      case: Path | None = None, tool: str = "eu4_replay") -> dict:
    diagnosis = report.get("diagnosis") or report
    outcome = gfx_independent_replay.classification_outcome(report)
    reproduction = report.get("reproduction") or {}
    if reproduction.get("status") == "incomplete":
        outcome = {"status": "incomplete", "diagnostic": "incomplete",
                   "verdict": None, "evidence": "unverified"}
    result = {"report": str(path), "classification": diagnosis.get("classification")}
    if case is not None:
        result.update(case=str(case), case_id=(report.get("case_verification") or {}).get("case_id"))
    summary = {**result, "first_divergence": diagnosis.get("first_divergence")}
    if diagnosis.get("final"):
        summary["final"] = diagnosis["final"]
    reason = ((diagnosis.get("capture") or {}).get("error") or report.get("receipt_error")
              or "; ".join((diagnosis.get("identity") or {}).get("problems") or [])
              or "; ".join((diagnosis.get("evaluation") or {}).get("reasons") or []))
    value = _envelope(tool, outcome["status"],
                      {**report, **result} if full else summary,
                      reason=reason, verdict=outcome["verdict"], evidence=outcome["evidence"],
                      diagnostic=outcome["diagnostic"])
    if full:
        return value
    return _summary(value, result)


def eu4_qualify(args: argparse.Namespace) -> dict:
    from automation import gfx_revision

    if args.workspace is None or args.commit is None:
        return _envelope("eu4_qualify", "refused", reason="qualification requires --workspace and --commit")
    try:
        report = gfx_revision.qualify(args.workspace, args.commit, args.case)
    except (gfx_revision.QualificationError, OSError, RuntimeError, ValueError,
            subprocess.SubprocessError) as exc:
        return _envelope("eu4_qualify", "refused", reason=str(exc))
    focused = report["mode"] == "focused"
    verdict = (report["cases"][0]["verdict"] if focused
               else "qualified" if report["qualified"] else "not_qualified")
    required = ("revision", "mode", "receipt", "qualified")
    summary = {key: report[key] for key in required}
    rows = report["cases"]
    problems = [row for row in rows if not row.get("requirement_satisfied")]
    reason = ""
    if problems:
        row = problems[0]
        detail = next(iter(row.get("problems") or []), row["verdict"])
        reason = f"{row['case_id']}: {detail}"
    if not reason and not focused and not report["qualified"]:
        reason = "mandatory policy requirements were not satisfied; see the receipt"
    complete = report["qualified"] or (focused and verdict in ("exact", "different", "diagnostic"))
    result = dict(summary, cases=[
        {key: row[key] for key in ("case_id", "verdict", "requirement_satisfied") if key in row}
        for row in rows
    ], details_in_receipt=True)
    value = _envelope("eu4_qualify", "ok" if complete else "incomplete",
                      report if args.full else result, verdict=verdict, reason=reason)
    return value if args.full else _summary(value, summary)


def eu4_replay(args: argparse.Namespace) -> dict:
    if args.replay_op == "independent":
        if not args.frame or not args.replay_out:
            return _envelope("eu4_replay", "error",
                             reason="independent replay requires --frame and --replay-out")
        faults: dict = {}
        if getattr(args, "disable_render_target_vflip", False):
            faults["disable_render_target_vflip"] = True
        if getattr(args, "sampler_shift", None) is not None:
            faults["sampler_shift"] = args.sampler_shift
            faults["sampler_shift_min"] = args.sampler_shift_min
        report = gfx_independent_replay.replay(
            Path(args.frame), Path(args.replay_out), shaders=args.shaders,
            faults=faults, policy=getattr(args, "policy", None))
        return _diagnosis_result(report, Path(args.replay_out) / "replay-report.json",
                                          full=bool(getattr(args, "full", False)))
    if args.replay_op == "verify":
        if not args.case:
            return _envelope("eu4_replay", "error",
                             reason="case verification requires --case")
        case_path = Path(args.case)
        if not case_path.is_dir():
            return _envelope("eu4_replay", "not_found", {
                "case": str(case_path), "exists": False,
            },
               reason=f"case directory does not exist: {case_path}")
        kind, schema, manifest, detail = gfx_replay_case.case_schema(case_path)
        if kind != gfx_replay_case.CASE_KIND_STRATEGY_B:
            if kind == gfx_replay_case.CASE_KIND_LEGACY:
                return _envelope(
                    "eu4_replay", "refused", {
                        "case": str(case_path), "kind": kind,
                    },  evidence="invalid",
                    reason="legacy image-comparison case; use "
                           "`eu4_replay case`, not `verify`")
            return _case_invalid_envelope(
                "eu4_replay", case_path, kind, schema, detail)
        verification = _strategy_b_verify(case_path)
        return _strategy_b_verify_result(
            case_path, schema, manifest, verification,
            compact=not bool(getattr(args, "full", False)))
    if args.replay_op == "diagnose":
        if not args.frame or not args.metal or not args.replay_out:
            return _envelope(
                "eu4_replay", "error",
                reason="M7 diagnosis requires --frame, --metal and --replay-out/--out")
        try:
            report = gfx_independent_replay.diagnose_frame(
                Path(args.frame), Path(args.metal),
                Path(args.replay_out),
                getattr(args, "policy", None),
                require_seal=bool(getattr(args, "require_seal", False)),
                shaders=getattr(args, "shaders", None))
        except (RuntimeError, OSError, ValueError) as exc:
            return _envelope(
                "eu4_replay", "failed", {"frame": str(args.frame)},
                 evidence="invalid",
                reason=f"M7 diagnosis did not complete: {exc}")
        return _diagnosis_result(report, Path(args.replay_out) / "diagnostic-report.json",
                                          full=bool(getattr(args, "full", False)))
    if args.replay_op == "sequence":
        from automation import m7_continuous

        frame_dirs = [Path(item) for item in
                      (getattr(args, "frame_dir", None) or [])]
        if not frame_dirs:
            return _envelope("eu4_replay", "error",
                             reason="sequence replay requires at least one --frame-dir")
        if not args.replay_out:
            return _envelope("eu4_replay", "error",
                             reason="sequence replay requires --replay-out/--out")
        shaders = getattr(args, "shaders", None)
        if shaders is None:
            try:
                shaders = gfx_independent_replay._shader_dir(frame_dirs[0], None)
            except (RuntimeError, OSError) as exc:
                return _envelope(
                    "eu4_replay", "refused", {"frames": [str(item) for item in frame_dirs]},
                     evidence="invalid",
                    reason=f"no translated shader directory: {exc}")
        max_frames = getattr(args, "max_frames", None) or len(frame_dirs)
        if max_frames > 64:
            return _envelope("eu4_replay", "refused",
                             reason="--max-frames is bounded to 64")
        fault = None
        fault_frame = getattr(args, "fault_frame", None)
        if fault_frame is not None:
            if fault_frame < 1 or fault_frame > max_frames:
                return _envelope(
                    "eu4_replay", "refused",
                    reason="--fault-frame must select an executed frame")
            fault = {"frame": int(fault_frame), "kind": "sampler_shift",
                     "sampler_shift": int(getattr(args, "sampler_shift", 1)
                                          or 1),
                     "sampler_shift_min": int(
                         getattr(args, "sampler_shift_min", 7))}
            if getattr(args, "fault_event", None) is not None:
                fault["event"] = int(args.fault_event)
        from automation import campaign_guard

        try:
            # Replays are not budgeted; a safety stop still ends the campaign.
            campaign_guard.require_active_from_env()
            report = m7_continuous.run_campaign(
                frame_dirs, Path(args.replay_out), shaders=shaders,
                policy=getattr(args, "policy", None),
                max_frames=max_frames,
                max_bytes=int(getattr(args, "max_bytes", 0) or 0),
                max_seconds=float(getattr(args, "max_seconds", 0.0)
                                  or 0.0),
                stop_on_difference=not bool(
                    getattr(args, "continue_on_difference", False)),
                package_dir=getattr(args, "package_dir", None),
                timeout=float(getattr(args, "timeout", 3600.0) or 3600.0),
                frame_timeout=float(getattr(args, "frame_timeout", 180.0)
                                    or 180.0),
                case_max_bytes=int(getattr(args, "case_max_bytes", 0)
                                   or 0),
                require_engine_identity=bool(
                    getattr(args, "require_engine_identity", False)),
                fault=fault,
            )
        except campaign_guard.CampaignRefusal as exc:
            return _envelope(
                "eu4_replay", "refused",
                {"frames": [str(item) for item in frame_dirs],
                 "kind": exc.kind},
                 evidence="invalid",
                reason=f"campaign refused: {exc.kind}: {exc.detail}")
        except m7_continuous.ContinuousError as exc:
            policy_failure = exc.kind in ("policy_unavailable", "policy_invalid")
            return _envelope(
                "eu4_replay", "refused" if policy_failure else "failed",
                {"frames": [str(item) for item in frame_dirs],
                 "kind": exc.kind},

                evidence="invalid",
                reason=f"M7 sequence execution did not complete: {exc}")
        except (RuntimeError, OSError, ValueError) as exc:
            return _envelope(
                "eu4_replay", "failed",
                {"frames": [str(item) for item in frame_dirs]},
                 evidence="invalid",
                reason=f"M7 sequence execution did not complete: {exc}")
        status, diagnostic, verdict, evidence, _, details = m7_continuous.sequence_outcome(report)
        result = {
            "report": str(Path(args.replay_out) / "campaign-report.json"),
            "stop_reason": report.get("stop_reason"),
            "first_pixel_divergent_frame": details["first_pixel_divergent_frame"],
            "first_difference": details["first_difference"],
            "first_checkpoint_divergent_frame": details["first_checkpoint_divergent_frame"],
            "terminal_failure": details["terminal_failure"],
            "fault_experiment": details.get("fault_experiment"),
        }
        if args.full:
            result.update(report)
        value = _envelope("eu4_replay", status, result, verdict=verdict, evidence=evidence,
                          diagnostic=diagnostic, reason=report.get("error") or report.get("stop_reason") or "")
        return value if args.full else _summary(value, {"report": result["report"]})
    if args.replay_op == "case":
        if not args.case:
            return _envelope("eu4_replay", "error", reason="case replay requires --case")
        case_path = Path(args.case)
        if not case_path.is_dir():
            return _envelope("eu4_replay", "not_found", {
                "case": str(case_path), "exists": False,
            },
               reason=f"case directory does not exist: {case_path}")
        kind, schema, manifest, detail = gfx_replay_case.case_schema(case_path)
        if kind == gfx_replay_case.CASE_KIND_STRATEGY_B:
            if not args.replay_out:
                return _strategy_b_verify_result(
                    case_path, schema, manifest, _strategy_b_verify(case_path), compact=not args.full)
            try:
                report = gfx_replay_case.replay_case(case_path, Path(args.replay_out))
            except gfx_replay_case.CaseError as exc:
                if exc.kind != "verification":
                    return _envelope("eu4_replay", "failed", {"case": str(case_path)}, reason=str(exc))
                return _strategy_b_verify_result(
                    case_path, schema, manifest, exc.verification, compact=not args.full)
            destination = Path(args.replay_out) / "replay-report.json"
            if schema == gfx_replay_case.SEQUENCE_SCHEMA:
                destination = _save_report(report, "sequence-replay.json")
            return _diagnosis_result(report, destination, full=args.full, case=case_path)
        if kind != gfx_replay_case.CASE_KIND_LEGACY:
            return _case_invalid_envelope(
                "eu4_replay", case_path, kind, schema, detail)
        # The legacy image-comparison case needs NumPy; Strategy B replay above
        # does not, so the dependency gate is scoped to this path only.
        dependency = _dependency_failure("eu4_replay", case_path)
        if dependency is not None:
            return dependency
        result = dict(gfx_replay_case.compare_legacy_case(case_path, write=False))
        replay_status = str(result.get("status") or "unavailable")
        status, diagnostic, verdict, evidence = _case_replay_outcome(result)
        result["case_id"] = manifest.get("case_id")
        result["replay_status"] = replay_status
        result["reproduced"] = replay_status == "fail"
        result["verified"] = replay_status == "pass"
        return _envelope("eu4_replay", status, result,
                         reason=str(result.get("reason") or ""),
                          verdict=verdict,
                         evidence=evidence, qualified=False)
    if args.replay_op == "frame":
        if not args.frame or not args.replay_out:
            return _envelope(
                "eu4_replay", "error",
                reason="frame replay requires --frame and --replay-out/--out")
        argv = ["automation.gfx_frame", "replay", "--frame", args.frame,
                "--out", str(args.replay_out)]
        # ``gfx_frame`` resolves ``<frame>/shaders`` when no explicit
        # translation is supplied.  Passing an empty ``--shaders`` value here
        # would crash argv construction before that fallback can run.
        if args.shaders:
            argv += ["--shaders", args.shaders]
        if args.only_event is not None:
            argv += ["--only-event", str(args.only_event)]
            argv += ["--capture-pre", "--capture-post"]
        run = _run_module("automation.gfx_frame", argv[1:])
        report = run["value"]
        if report is None or run["exit_code"] not in (0, 2):
            return _subprocess_failure("eu4_replay", run)
        verdict = _verdict_from_status(report.get("status"))
        result = {"report": str(Path(args.replay_out) / "replay.json")}
        completed = report.get("status") == "ok" or verdict in ("equal", "different")
        return _envelope("eu4_replay", "ok" if completed else "incomplete",
                         {**report, **result} if args.full else result, verdict=verdict,
                         evidence="valid" if verdict in ("equal", "different") else "unverified",
                         reason=report.get("reason") or "")
    raise ValueError(f"unknown replay operation: {args.replay_op}")


def _parse_pixel(value: str | None) -> tuple[int, int] | None:
    if value is None:
        return None
    try:
        x, y = (int(part) for part in str(value).split(","))
    except (TypeError, ValueError) as exc:
        raise ValueError("--pixel requires two integers X,Y") from exc
    if x < 0 or y < 0:
        raise ValueError("--pixel coordinates must be non-negative")
    return x, y


def _event_case_inspect(args: argparse.Namespace, path: Path) -> dict:
    try:
        pixel = _parse_pixel(getattr(args, "pixel", None))
    except ValueError as exc:
        return _envelope("eu4_case_inspect", "invalid",
                         reason=str(exc))
    kind, schema, _manifest, detail = gfx_replay_case.case_schema(path)
    verification = None
    if kind == gfx_replay_case.CASE_KIND_STRATEGY_B:
        verification = _strategy_b_verify(path)
    elif kind != gfx_replay_case.CASE_KIND_MISSING and not (
            path / "frame-trace.json").is_file():
        return _case_invalid_envelope(
            "eu4_case_inspect", path, kind, schema, detail)
    try:
        value = gfx_event_evidence.inspect_event(
            path, args.event,
            frame_index=getattr(args, "inspect_frame", None),
            metal=getattr(args, "metal", None),
            shaders=getattr(args, "shaders", None),
            pixel=pixel, full=bool(getattr(args, "full", False)),
            verification=verification)
    except gfx_event_evidence.EventEvidenceError as exc:
        status = ("not_found" if exc.kind in (
            "not_found", "event_not_found", "frame_not_found") else "invalid")
        return _envelope(
            "eu4_case_inspect", status,
            {"case": str(path), "event": args.event},
            reason=str(exc),

            evidence=None if status == "not_found" else "invalid")
    status, evidence = _case_verification_outcome(verification) if verification is not None else ("ok", "valid")
    capture = value.get("capture") or {}
    if evidence == "valid" and not (
            capture.get("sealed") is True
            and capture.get("authority") == "authentic"):
        evidence = "unverified"
    divergence = value.get("divergence") or {}
    verdict = {
        "match": "equal", "exact": "equal",
        "divergent": "different", "divergent_diagnostic": "different",
    }.get(str(divergence.get("status") or ""))
    envelope = _envelope(
        "eu4_case_inspect", status, value,
        reason="; ".join(str(item) for item in
                         (verification or {}).get("problems") or []),
         verdict=verdict, evidence=evidence,
        qualified=False)
    if args.full:
        return envelope
    essentials = {"case": str(path), "event": args.event,
                  **_scalars(value.get("event"), ("target", "kind"))}
    return _summary(envelope, essentials, save=True)


def eu4_case_inspect(args: argparse.Namespace) -> dict:
    path = Path(args.case)
    if args.event is None and any(
            value is not None for value in
            (getattr(args, "pixel", None), getattr(args, "inspect_frame", None),
             getattr(args, "metal", None), getattr(args, "shaders", None))):
        return _envelope(
            "eu4_case_inspect", "invalid",
            reason="--pixel, --frame, --metal and --shaders require --event")
    if args.event is not None:
        if (path / "trusted-evidence.json").is_file():
            path = path / "frame"
        if not path.is_dir():
            return _envelope("eu4_case_inspect", "not_found", {
                "case": str(path), "exists": False,
            },
               reason=f"case directory does not exist: {path}")
        return _event_case_inspect(args, path)
    if not path.is_dir():
        return _envelope("eu4_case_inspect", "not_found", {
            "case": str(path), "exists": False,
        },
           reason=f"case directory does not exist: {path}")
    kind, schema, manifest, detail = gfx_replay_case.case_schema(path)
    if kind == gfx_replay_case.CASE_KIND_STRATEGY_B:
        return _strategy_b_verify_result(
            path, schema, manifest, _strategy_b_verify(path),
            compact=not bool(getattr(args, "full", False)), tool="eu4_case_inspect")
    if kind == gfx_replay_case.CASE_KIND_MISSING:
        trace_path = path / "frame-trace.json"
        frame = path
        if (path / "trusted-evidence.json").is_file():
            frame = path / "frame"
            trace_path = frame / "frame-trace.json"
        if not trace_path.is_file():
            return _envelope("eu4_case_inspect", "not_found", {"case": str(path)}, reason=detail)
        seal_path = frame / "frame-seal.json"
        seal = _optional_json(seal_path)
        capture = {key: seal[key] for key in ("session_id", "capture_frame_id",
                                              "present_index", "event_count") if key in seal}
        return _envelope("eu4_case_inspect", "ok", {"frame_dir": str(frame), "capture": capture,
                                          "report": str(trace_path),
                                          "seal": str(seal_path) if seal else None})
    if kind != gfx_replay_case.CASE_KIND_LEGACY:
        return _case_invalid_envelope("eu4_case_inspect", path, kind, schema, detail)
    value = gfx_replay_case.inspect_legacy_case(path)
    return _envelope("eu4_case_inspect", "ok", value,
                     verdict=_verdict_from_status(value.get("comparison_status")),
                     evidence="unverified", qualified=False)


# ---------------------------------------------------------------------------
# CLI


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", "--envelope-out", dest="out", type=Path,
                        default=None,
                        help="also write the JSON envelope to this file; "
                             "after a subcommand --out belongs to that tool")
    sub = parser.add_subparsers(dest="tool", required=True)

    re_query = sub.add_parser("eu4_re_query")
    re_query.add_argument("re_op", choices=(
        "resolve", "function", "callers", "callees", "decompile", "xrefs",
        "abi", "struct", "provenance"))
    re_query.add_argument("target", nargs="?", default=None)
    re_query.add_argument("--index", type=Path, default=None)
    re_query.add_argument("--limit", type=int, default=10)
    re_query.add_argument("--max-bytes", type=int, default=24000)

    research = sub.add_parser("eu4_research")
    research.add_argument("research_op", choices=(
        "status", "resolve", "function", "xrefs"))
    research.add_argument("target", nargs="?", default=None)
    research.add_argument("--view", choices=("static", "decompiled", "all"),
                          default="all")
    research.add_argument("--baseline-revision", default=None)
    research.add_argument("--max-bytes", type=int, default=24000)
    research.add_argument("--limit", type=int, default=None)
    research.add_argument("--static-offset", type=int, default=0)
    research.add_argument("--decompile-offset", type=int, default=0)
    research.add_argument("--incoming-offset", type=int, default=0)
    research.add_argument("--outgoing-offset", type=int, default=0)
    research.add_argument("--callsite-offset", type=int, default=0)

    session = sub.add_parser("eu4_session")
    session.add_argument("session_op", choices=(
        "list", "inspect", "terminate", "lease", "discover"))
    session.add_argument("--executable", default=None)
    session.add_argument("--run", type=Path, default=None)
    session.add_argument("--grace", type=float, default=6.0)
    session.add_argument("--force", action="store_true")
    session.add_argument("--include-history", "--all", dest="include_history",
                         action="store_true",
                         help="include closed and stale session records")
    session.add_argument("--status", choices=(
        "active", "closed", "stale", "all"), default=None)
    session.add_argument("--limit", type=int, default=20)
    session.add_argument("--offset", type=int, default=0)
    session.add_argument("--locator-limit", type=int, default=None,
                         help="locator page size (defaults to --limit)")
    session.add_argument("--locator-offset", type=int, default=0,
                         help="locator page offset")
    session.add_argument("--evidence-root", default=None,
                         help="pathsep-separated evidence roots (default EU4_EVIDENCE_ROOT)")
    session.add_argument("--query", default=None)
    session.add_argument("--classification", default=None)
    session.add_argument("--since", default=None,
                         help="ISO-8601 lower bound on the recorded finish time")

    capture = sub.add_parser("eu4_capture")
    capture.add_argument("capture_op", choices=(
        "health", "frames", "request", "probe", "graph", "gl-control",
        "gl-control-compare"))
    capture.add_argument("--live-image", type=Path, default=None)
    capture.add_argument("--control-image", type=Path, default=None)
    capture.add_argument("--width", type=int, default=None)
    capture.add_argument("--height", type=int, default=None)
    capture.add_argument("--frame-dir", type=Path, help="retained frame directory for graph or GL control")
    capture.add_argument("--run", type=Path, help="retained run directory for health, frames and multi-frame GL control")
    capture.add_argument("--role", choices=("reference", "candidate"), default=None)
    capture.add_argument("--frame", action="append", type=int, default=[])
    capture.add_argument("--around", type=int, default=0,
                         help="include at most this many neighbouring frames")
    capture.add_argument("--offset", type=int, default=0)
    capture.add_argument("--full", action="store_true",
                         help="return raw observation records instead of the compact view")
    capture.add_argument("--limit", type=int, default=20)
    capture.add_argument("--require-pixels", action="store_true")
    capture.add_argument("--checkpoint", default="after-present")
    capture.add_argument("--occurrence", type=int, default=1)
    capture.add_argument("--output", default=None)
    capture.add_argument("--caller-rva", default=None)
    capture.add_argument("--shader-cache", default=None)
    capture.add_argument("--timeout", type=float, default=None)

    diff_run = sub.add_parser("eu4_diff_run")
    diff_run.add_argument("--scenario", required=True)
    diff_run.add_argument("--run-root", required=True)
    diff_run.add_argument("--shader-cache", default=None)
    diff_run.add_argument("--qualified-sources", default=None)
    diff_run.add_argument("--mode", choices=("streaming", "lockstep"), default=None)
    diff_run.add_argument("--max-frames", type=int, default=None)
    diff_run.add_argument("--profile", choices=("early", "targeted", "qualification"),
                          default=None)
    diff_run.add_argument("--staggered", action="store_true")
    diff_run.add_argument("--stagger-wait", type=float, default=600.0)
    diff_run.add_argument("--background", action="store_true")
    diff_run.add_argument("--display-name", default="EU4 Test")

    inspect = sub.add_parser("eu4_diff_inspect")
    inspect.add_argument("--run", required=True, type=Path)
    inspect.add_argument("--build-case", action="store_true")
    inspect.add_argument("--limit", type=int, default=20)
    inspect.add_argument("--offset", type=int, default=0)
    inspect.add_argument("--temporal", action="store_true",
                         help="compare preserved consecutive frames and the cross-process pair")
    inspect.add_argument("--reference-frame", type=int, default=None)
    inspect.add_argument("--candidate-frame", type=int, default=None)
    inspect.add_argument("--temporal-window", type=int, default=1)
    inspect.add_argument("--temporal-artifacts", action="store_true",
                         help="write bounded difference PNGs (off by default)")
    inspect.add_argument("--temporal-artifact-dir", type=Path, default=None)
    inspect.add_argument("--full", action="store_true",
                         help="include the raw recorded comparison and first pair")

    replay = sub.add_parser("eu4_replay")
    replay.add_argument(
        "replay_op",
        choices=("case", "frame", "independent", "sequence", "diagnose", "verify"),
        help="case/frame/independent replay, diagnosis or verification")
    replay.add_argument("--case", type=Path, help="retained case directory for case and verify")
    replay.add_argument("--frame", default=None)
    replay.add_argument("--frame-dir", action="append", default=[],
                        help="one ordered M7 frame directory (repeatable)")
    replay.add_argument("--metal", default=None,
                        help="already-produced Metal result directory for diagnose")
    replay.add_argument("--shaders", default=None)
    replay.add_argument("--replay-out", "--out", dest="replay_out",
                        type=Path, default=None)
    replay.add_argument("--policy", default=None,
                        help="comparison/state policy for M7 diagnosis")
    replay.add_argument("--require-seal", action="store_true",
                        help="require an authoritative frame seal for M7 diagnosis")
    replay.add_argument("--max-frames", type=int, default=None,
                        help="bounded M7 sequence length")
    replay.add_argument("--max-bytes", type=int, default=0,
                        help="bounded captured-sequence input budget (0 = unbounded)")
    replay.add_argument("--case-max-bytes", type=int, default=0,
                        help="bounded reproduction-case budget (0 = default)")
    replay.add_argument("--max-seconds", type=float, default=0.0,
                        help="bounded M7 overall wall-clock budget")
    replay.add_argument("--frame-timeout", type=float, default=180.0,
                        help="bounded M7 per-frame deadline")
    replay.add_argument("--timeout", type=float, default=3600.0,
                        help="bounded M7 overall deadline")
    replay.add_argument("--continue-on-difference", action="store_true",
                        help="keep executing after a nonqualified M7 frame")
    replay.add_argument("--package-dir", type=Path, default=None,
                        help="explicit reproduction case destination")
    replay.add_argument("--only-event", type=int, default=None)
    replay.add_argument("--full", action="store_true",
                        help="return the complete replay report instead of the "
                             "bounded agent projection")
    replay.add_argument("--disable-render-target-vflip", action="store_true")
    replay.add_argument("--sampler-shift", type=int, default=None)
    replay.add_argument("--sampler-shift-min", type=int, default=7)
    replay.add_argument(
        "--require-engine-identity", action="store_true",
        help="refuse an M7 sequence without consecutive engine present/scene "
             "frame indices")
    replay.add_argument(
        "--fault-frame", type=int, default=None,
        help="controlled divergence: apply the sampler fault in this 1-based "
             "frame only (diagnostic experiment, never qualified)")
    replay.add_argument(
        "--fault-event", type=int, default=None,
        help="controlled divergence: restrict the fault to this event index")

    case = sub.add_parser("eu4_case_inspect")
    case.add_argument("--case", required=True, type=Path)
    case.add_argument("--event", type=int, default=None,
                      help="inspect one captured event by its stream index")
    case.add_argument("--pixel", default=None, metavar="X,Y",
                      help="also read one pixel from the selected event's "
                           "original and Metal observations")
    case.add_argument("--frame", dest="inspect_frame", type=int, default=None,
                      help="1-based sequence index for a multi-frame case; "
                           "required when more than one frame is recorded")
    case.add_argument("--metal", type=Path, default=None,
                      help="already-produced Metal result directory for a "
                           "sealed frame without a packaged replay")
    case.add_argument("--shaders", default=None,
                      help="translated shader directory for a sealed frame")
    case.add_argument("--full", action="store_true",
                      help="return the complete selected-event view instead "
                           "of the bounded agent projection")
    qualify = sub.add_parser("eu4_qualify")
    qualify.add_argument("--workspace", required=True, type=Path,
                         help="candidate linked worktree with a clean index and no pending edits")
    qualify.add_argument("--commit", required=True, help="full immutable candidate Git commit")
    qualify.add_argument("--case", help="optional protected case ID for a focused diagnostic")
    qualify.add_argument("--full", action="store_true", help="include the complete qualification record")
    return parser


def _execute(args: argparse.Namespace) -> tuple[dict, int]:
    implementations = {
        "eu4_re_query": eu4_re_query,
        "eu4_research": eu4_research,
        "eu4_session": eu4_session,
        "eu4_capture": eu4_capture,
        "eu4_diff_run": eu4_diff_run,
        "eu4_diff_inspect": eu4_diff_inspect,
        "eu4_replay": eu4_replay,
        "eu4_qualify": eu4_qualify,
        "eu4_case_inspect": eu4_case_inspect,
    }
    try:
        value = implementations[args.tool](args)
        code = 0 if value.get("ok") else 2
    except Exception as exc:  # noqa: BLE001 - one JSON envelope, always
        value = _envelope(args.tool, "error", reason=f"{type(exc).__name__}: {exc}")
        code = 3
    return value, code


# These entries explain when to use each operation. The CLI parser owns
# argument names, types, required fields and defaults.
NATIVE_TOOLS = {
    "eu4_re_query": "Look up known original-engine functions, callers, ABI, layouts and provenance. Use before repeating reverse engineering.",
    "eu4_research": "Investigate unresolved original behavior with sealed instructions, decompilation and static cross-references.",
    "eu4_session": "Discover retained evidence or inspect a known session. Use to locate previous observations and replay artifacts before collecting more.",
    "eu4_capture": "Inspect retained capture health and frames (run), build a rendering dependency graph (frame_dir), run offline GL transfer control (frame_dir or run), or compare raw BGRA pixels (live_image, control_image, width and height).",
    "eu4_case_inspect": "Inspect a sealed frame or retained replay case. Choose an event to see original GL state, resources, uniforms and missing observations.",
    "eu4_diff_inspect": "Localize a rendering discrepancy from a retained session or offline replay directory (run). Returns the first discrepancy, evidence gaps and the report path.",
    "eu4_replay": "Verify a retained case (case), or run it (case plus replay_out). Frame and independent replay need frame and replay_out. Sequence needs frame_dirs and replay_out. Diagnose needs frame, metal and replay_out. Matches apply to the measured scope. Use independent qualification to evaluate revision policy.",
    "eu4_qualify": "Independently evaluate a clean immutable worktree checkpoint with protected reference selection. Omit case to run all mandatory requirements. A focused check does not advance the qualified ref.",
}

_NATIVE_HIDDEN = {
    "eu4_session": {"force", "grace", "executable"},
    "eu4_qualify": {"workspace", "full"},
    "eu4_capture": {"checkpoint", "occurrence", "output", "caller_rva", "shader_cache", "timeout", "full"},
    "eu4_replay": {"full"},
    "eu4_case_inspect": {"full"},
    "eu4_diff_inspect": {"full"},
}
_NATIVE_CHOICES = {
    "eu4_session": {"list", "inspect", "discover"},
    "eu4_capture": {"health", "frames", "graph", "gl-control", "gl-control-compare"},
}
_OP_NAMES = {"re_op", "research_op", "session_op", "replay_op", "capture_op"}
_PARAMETER_NAMES = {"inspect_frame": "frame"}
_TYPE_NAMES = {None: "string", str: "string", Path: "string", int: "integer", float: "number"}


def _native_parameters(tool: str):
    parser = next(action.choices[tool] for action in _parser()._actions
                  if isinstance(action, argparse._SubParsersAction))
    for action in parser._actions:
        if action.dest == "help" or action.dest in _NATIVE_HIDDEN.get(tool, ()):
            continue
        name = "op" if action.dest in _OP_NAMES else action.dest
        if action.dest == "frame_dir" and tool == "eu4_replay":
            name = "frame_dirs"
        yield _PARAMETER_NAMES.get(action.dest, name), action


def _parameter_schema(tool: str, name: str, action: argparse.Action) -> dict:
    if isinstance(action, argparse._StoreTrueAction):
        spec = {"type": "boolean"}
    elif isinstance(action, argparse._AppendAction):
        spec = {"type": "array", "items": {"type": _TYPE_NAMES[action.type]}}
    else:
        spec = {"type": _TYPE_NAMES[action.type]}
    if action.choices:
        choices = _NATIVE_CHOICES.get(tool, action.choices) if name == "op" else action.choices
        spec["enum"] = [choice for choice in action.choices if choice in choices]
    spec["description"] = action.help or name.replace("_", " ")
    if action.default is not None:
        spec["default"] = action.default
    return spec


def describe() -> list[dict]:
    catalog = []
    for tool, description in NATIVE_TOOLS.items():
        actions = dict(_native_parameters(tool))
        catalog.append({
            "name": tool,
            "description": description,
            "parameters": {
                "type": "object", "additionalProperties": False,
                "properties": {name: _parameter_schema(tool, name, action)
                               for name, action in actions.items()},
                "required": [name for name, action in actions.items() if action.required],
            },
        })
    return catalog


def invoke(tool: str, arguments: dict, *, workspace: str | None = None) -> dict:
    """Parse structured arguments using the same types and defaults as the CLI."""
    if tool not in NATIVE_TOOLS or not isinstance(arguments, dict):
        raise ValueError("expected a scientific tool name and a JSON argument object")
    actions = dict(_native_parameters(tool))
    if unknown := arguments.keys() - actions.keys():
        raise ValueError(f"unexpected arguments for {tool}: {sorted(unknown)}")
    options = []
    positional = []
    for name, action in actions.items():
        if name not in arguments:
            if action.required:
                raise ValueError(f"{tool} requires {name}")
            continue
        value = arguments[name]
        spec = _parameter_schema(tool, name, action)
        kind = spec["type"]
        types = {"string": (str,), "integer": (int,), "number": (float, int),
                 "boolean": (bool,), "array": (list,)}
        if type(value) not in types[kind] or ("enum" in spec and value not in spec["enum"]):
            raise ValueError(f"invalid {name} for {tool}: {spec.get('enum', kind)}")
        if kind == "array" and any(type(item) not in types[spec["items"]["type"]] for item in value):
            raise ValueError(f"invalid item type in {name}")
        if not action.option_strings:
            positional.append(value)
        elif kind == "boolean":
            if value:
                options.append(action.option_strings[0])
        else:
            values = value if kind == "array" else [value]
            options.extend(f"{action.option_strings[0]}={item}" for item in values)
    if tool == "eu4_qualify":
        if not workspace:
            raise ValueError("qualification requires a bound candidate worktree")
        options.append(f"--workspace={workspace}")
    args = _parser().parse_args([tool, *options, *(["--", *positional] if positional else [])])
    value, _ = _execute(args)
    if tool in {"eu4_capture", "eu4_diff_inspect", "eu4_replay", "eu4_case_inspect", "eu4_session"}:
        result = value["result"]
        locators = {key: result[key] for key in ("case", "case_id", "run_dir", "report",
                                                 "temporal_report", "next_offset") if isinstance(result.get(key), (str, int))}
        # Session inspection recomputes findings from the recorded result.
        save = "report" not in locators or (tool == "eu4_diff_inspect" and "health" in result)
        return _summary(value, locators, save=save)
    return value


def main(argv: list[str] | None = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw == ["describe"]:
        print(json.dumps(describe()))
        return 0
    if raw and raw[0] == "invoke":
        try:
            if len(raw) not in (3, 4):
                raise ValueError("invoke requires TOOL JSON [WORKSPACE]")
            value = invoke(raw[1], json.loads(raw[2]),
                           workspace=raw[3] if len(raw) == 4 else None)
        except (ValueError, SystemExit) as exc:
            value = _envelope(raw[1] if len(raw) > 1 else "invoke", "error", reason=str(exc))
        print(_emit_text(value), end="")
        return 0 if value["ok"] else 2
    # ``--envelope-out`` is unambiguous in any position and must not be
    # confused with a subcommand's own ``--out`` (the replay output directory).
    envelope_out = None
    cleaned: list[str] = []
    index = 0
    while index < len(raw):
        token = raw[index]
        if token == "--envelope-out":
            if index + 1 >= len(raw):
                print(json.dumps({
                    "schema": SCHEMA, "tool": "agent_tools", "ok": False,
                    "status": "error",
                    "reason": "--envelope-out requires a file path",
                }, indent=2))
                return 3
            envelope_out = Path(raw[index + 1])
            index += 2
            continue
        cleaned.append(token)
        index += 1
    args = _parser().parse_args(cleaned)
    if envelope_out is not None:
        args.out = envelope_out
    value, code = _execute(args)
    text = _emit_text(value)
    if args.out is not None:
        envelope_path = Path(args.out)
        if envelope_path.exists() and envelope_path.is_dir():
            code = 3
            value = _envelope(
                args.tool, "error",
                reason=(f"envelope destination is a directory, not a file: "
                        f"{envelope_path}"))
            text = _emit_text(value)
        else:
            envelope_path.parent.mkdir(parents=True, exist_ok=True)
            envelope_path.write_text(text, encoding="utf-8")
    print(text, end="")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
