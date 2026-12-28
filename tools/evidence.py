"""Evidence root, hashing and output admission.

The evidence root is external and is selected by EU4_EVIDENCE_ROOT (default
~/eu4-science). This module is the one owner of that resolution, of the file
hashing used for evidence identities, and of the output-directory policy shared
by replay and qualification.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

DEFAULT_ROOT = Path.home() / "eu4-science"
REPO_ROOT = Path(__file__).resolve().parent.parent
PROTECTED_TREES = ("workloads", "import", "original")
# The agent-readable diagnostic class is the research tree. Original evidence,
# import records, workloads and qualification references remain protected.
DIAGNOSTIC_TREE = "research"
DISCOVERY_LIMIT = 40
TRACE_METADATA_BYTES = 64 * 1024
TRACE_OBSERVATION_BYTES = 256 * 1024
RECEIPT_MAX_BYTES = 4 * 1024 * 1024


class EvidenceError(RuntimeError):
    """Requested evidence or output location is not admissible."""


def root() -> Path:
    """The one canonical resolution of the external evidence root."""
    return Path(os.environ.get("EU4_EVIDENCE_ROOT", DEFAULT_ROOT)).expanduser().resolve()


def _primary_checkout() -> Path:
    """Root of the primary checkout, shared by all branches and worktrees."""
    root = REPO_ROOT
    marker = root / ".git"
    if not marker.is_file():
        return root
    try:
        line = marker.read_text(encoding="utf-8").splitlines()[0].strip()
        if not line.startswith("gitdir:"):
            return root
        raw_dir = Path(line.removeprefix("gitdir:").strip())
        gitdir = raw_dir if raw_dir.is_absolute() else (root / raw_dir)
        common_raw = Path((gitdir / "commondir").read_text(encoding="utf-8").strip())
        common = (common_raw if common_raw.is_absolute() else (gitdir / common_raw)).resolve()
    except (OSError, UnicodeError, IndexError):
        return root
    return common.parent if common.name == ".git" and common.parent.is_dir() else root


def research_corpus() -> Path:
    """Canonical resolution of the retained static research corpus."""
    configured = os.environ.get("EU4_RESEARCH_CORPUS")
    path = Path(configured if configured is not None else
                _primary_checkout() / "static-research").expanduser()
    if not path.is_absolute(): raise EvidenceError("EU4_RESEARCH_CORPUS must be an absolute path")
    return path.resolve()


def diagnostic_root() -> Path:
    """The one agent-readable diagnostic reference class."""
    return root() / DIAGNOSTIC_TREE


def _read_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def page(entries: list, limit: int = DISCOVERY_LIMIT, offset: int = 0, *,
         maximum: int = 200) -> dict:
    """The one validated bounded page used by discovery and inspection."""
    if type(limit) is not int or not 1 <= limit <= maximum:
        raise ValueError(f"limit must be an integer from 1 to {maximum}")
    if type(offset) is not int or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    selected = entries[offset:offset + limit]
    following = offset + limit
    if following >= len(entries):
        following = None
    if following is not None and following <= offset:
        raise ValueError("a page continuation must advance")
    return {"entries": selected, "count": len(entries), "offset": offset,
            "limit": limit, "next": following}


def unavailable(detail: object) -> int:
    """Report one operational unavailability result and its CLI status."""
    print(json.dumps({"status": "unavailable", "detail": str(detail)}))
    return 1


def _workload_summary(input_dir: Path) -> dict:
    """Declared counts of one admitted workload; payloads are never read."""
    from tools.workload_view import summary

    payload = (input_dir / "workload.json").read_bytes()
    try:
        record = json.loads(payload)
    except ValueError as error:
        raise ValueError(f"workload.json is not valid JSON: {error}") from None
    if not isinstance(record, dict):
        raise ValueError("workload.json is not an object")
    declared = summary(record, payload)
    return {
        "sha256": declared["sha256"],
        **declared["counts"],
        "output": declared["output"],
        "extent": declared["extent"],
        "operation_kinds": declared["operation_kinds"],
    }


def _verification(path: Path) -> dict:
    record = _read_json(path)
    if not isinstance(record, dict):
        raise ValueError(f"{path} is not an object")
    return {
        "tier": record.get("evidence_tier"),
        "result": record.get("result"),
        "files": record.get("files"),
        "bytes": record.get("bytes"),
        "scope": record.get("scientific_scope"),
        "limitations": record.get("known_limitations", []),
    }


def _admitted_json(path: Path, directory: Path, max_bytes: int = TRACE_METADATA_BYTES) -> tuple[bytes, dict]:
    with admitted_output_file(path, directory).open("rb") as stream:
        data = stream.read(max_bytes + 1)
    if len(data) > max_bytes or not isinstance(document := json.loads(data), dict):
        raise EvidenceError(f"invalid or oversized metadata: {path.name}")
    return data, document


def _optional_fields(path: Path, directory: Path, keys: tuple[str, ...], *,
                     max_bytes: int = TRACE_METADATA_BYTES) -> dict | None:
    if not (path.exists() or path.is_symlink()):
        return None
    _, document = _admitted_json(path, directory, max_bytes)
    return {k: document[k] for k in keys if k in document}


def _trace_header(directory: Path) -> tuple[bytes, str, dict]:
    if directory.is_symlink() or not directory.is_dir():
        raise EvidenceError(f"trace directory is not admitted: {directory}")
    native = directory / "native"
    if native.is_symlink() or not native.is_dir():
        raise EvidenceError("trace acquisition has no native directory")
    raw, record = _admitted_json(directory / "acquisition.json", directory)
    mode = record.get("mode")
    if record.get("format", 1) != 1 or record.get("kind") != "native-trace" or mode not in ("gl", "gl-live", "metal-live"):
        raise EvidenceError("acquisition is not a supported native-trace record")
    _, request = _admitted_json(native / "request.json", directory)
    return raw, mode, request


def _trace_summary(directory: Path) -> dict | None:
    """Concise retained trace metadata from declared acquisition metadata only."""
    try:
        _, mode, request = _trace_header(directory)
        lifecycle = _optional_fields(directory / "native/lifecycle.json", directory, ("observation_status",))
    except (EvidenceError, OSError, ValueError, RecursionError):
        return None
    status = None if lifecycle is None else lifecycle.get("observation_status")
    if request.get("mode", mode) != mode or (mode == "gl" and "replacement" in request):
        return None
    replacement = request.get("replacement", {})
    if not isinstance(replacement, dict):
        return None
    function, rva, symbol = request.get("function"), request.get("rva"), replacement.get("symbol")
    if (not isinstance(function, str) or not 1 <= len(function) <= 256
            or not isinstance(rva, str) or not 1 <= len(rva) <= 14
            or (symbol is not None and (not isinstance(symbol, str) or len(symbol) > 256))
            or (status is not None and (not isinstance(status, str) or len(status) > 64))):
        return None
    return {
        "acquisition": str(directory), "mode": mode, "function": function,
        "rva": rva, "replacement": symbol, "status": status,
        "evidence_tier": "authentic-original" if mode == "gl" else "authentic-candidate",
    }


def _memory_selector(item: object) -> str | None:
    if not isinstance(item, dict):
        return None
    name, source, offset, size = (item.get(k) for k in ("name", "source", "offset", "size"))
    if not (isinstance(name, str) and isinstance(source, str) and type(offset) is int and type(size) is int):
        return None
    return f"{name}{'@exit' if item.get('phase') == 'exit' else ''}={source}:{offset}:{size}{':indirect' if item.get('indirection') else ''}"


def inspect_trace(directory: Path | str, *, limit: int = DISCOVERY_LIMIT, offset: int = 0) -> dict:
    """Summarize one retained native-trace acquisition with bounded observations."""
    input_dir = Path(directory)
    raw, mode, request = _trace_header(input_dir)
    replacement = request.get("replacement") if isinstance(request.get("replacement"), dict) else {}
    prepared = request.get("prepared_programs") if isinstance(request.get("prepared_programs"), dict) else {}
    obs_path, observation = input_dir / "native/observation.json", None
    if obs_path.exists() or obs_path.is_symlink():
        if admitted_output_file(obs_path, input_dir).stat().st_size > TRACE_OBSERVATION_BYTES:
            observation = {"omitted": f"observation exceeds {TRACE_OBSERVATION_BYTES}-byte bound"}
        else:
            _, obs = _admitted_json(obs_path, input_dir, TRACE_OBSERVATION_BYTES)
            paged = page(obs.get("invocations") if isinstance(obs.get("invocations"), list) else [], limit, offset)
            compact = [{**{k: inv[k] for k in ("invocation", "status", "detail", "caller", "return_address", "registers", "memory") if k in inv},
                        **({"dispatch": {k: inv["dispatch"][k] for k in ("matched", "target", "entry_bytes") if k in inv["dispatch"]}}
                           if isinstance(inv.get("dispatch"), dict) else {})}
                       for inv in paged["entries"] if isinstance(inv, dict)]
            observation = {"status": obs.get("status"), "detail": obs.get("detail"), "image_base": obs.get("image_base"),
                           "invocations": {**paged, "entries": compact}}
    metal_report = None
    metal_path = input_dir / "metal-report.json"
    if metal_path.exists() or metal_path.is_symlink():
        _, rep = _admitted_json(metal_path, input_dir, TRACE_OBSERVATION_BYTES)
        metal_events = rep.get("events") if isinstance(rep.get("events"), list) else []
        metal_report = {
            **{k: rep[k] for k in ("status", "boundary_kind", "boundary_disposition",
                                   "boundary", "boundary_rva", "caller_rva",
                                   "checkpoint_reached", "checkpoint_image_sha256",
                                   "present_count", "presented_frames", "destination",
                                   "workload_sha256", "workload_operations",
                                   "deadline_exceeded", "ops_executed") if k in rep},
            "events_count": len(metal_events),
            "tail_events": metal_events[-10:],
        }
    return {
        "input": str(input_dir), "sha256": sha256_bytes(raw), "kind": "native-trace", "mode": mode,
        "evidence_tier": "authentic-original" if mode == "gl" else "authentic-candidate",
        "admission": _optional_fields(input_dir / "artifact-admission.json", input_dir,
                                      ("mode", "source", "library")),
        "request": {
            "function": request.get("function"), "rva": request.get("rva"), "mode": request.get("mode", mode),
            "replacement": replacement.get("symbol"), "site": request.get("site"),
            "invocation": request.get("invocation", 1), "count": request.get("count", 1),
            "registers": request.get("registers", []),
            "memory": [sel for item in (request.get("memory") if isinstance(request.get("memory"), list) else [])
                       if (sel := _memory_selector(item)) is not None],
            "prepared_association_sha256": prepared.get("association_sha256"),
        },
        "lifecycle": _optional_fields(input_dir / "native/lifecycle.json", input_dir, (
            "observation_status", "debuggee_state", "debuggee_exit_status", "lldb_return_code", "timed_out", "interrupted")),
        "metal_report": metal_report,
        "observation": observation,
        "limits": {"listing_limit": limit, "offset": offset, "observation_max_bytes": TRACE_OBSERVATION_BYTES},
    }


METAL_REPORT_FIELDS = (
    "status", "phase", "boundary", "boundary_kind", "boundary_disposition",
    "boundary_rva", "caller_rva", "ops_executed", "checkpoint_reached",
    "checkpoint_image_sha256", "present_count", "presented_frames", "destination",
    "workload_sha256", "workload_operations", "deadline_exceeded",
    "gl_trap_count", "prohibited_gl_count",
    "invariant_failure_count", "premature_stop_count", "init_attempted",
    "init_succeeded", "handoff_verified", "context_active", "shutdown_entered",
    "shutdown_completed", "terminal_failure", "init_witness")


def _has_entry(directory: Path, *names: str) -> bool:
    return any((directory / n).exists() or (directory / n).is_symlink() for n in names)


def _capture_dirs(directory: Path, subdirs: tuple[str, ...],
                  any_of: tuple[str, ...]) -> tuple[Path, Path] | None:
    if directory.is_symlink() or not directory.is_dir():
        return None
    for root_dir, raw_dir in (*((directory, directory / s) for s in subdirs), (directory, directory)):
        if not raw_dir.is_symlink() and raw_dir.is_dir() and _has_entry(raw_dir, *any_of):
            return root_dir, raw_dir
    return None


def _metal_capture_dirs(directory: Path) -> tuple[Path, Path] | None:
    return _capture_dirs(directory, ("metal-live",), ("milestone-report.json", "metal-live-config.json", "request.json"))


def _gl_capture_dirs(directory: Path) -> tuple[Path, Path] | None:
    return _capture_dirs(directory, ("acquisition", "gl-live"),
                         ("observation.json", "launch-receipt.json", "request.json"))


def _selection_meta(request: dict | None) -> dict | None:
    if not isinstance(request, dict):
        return None
    meta = {k: request[k] for k in ("mode", "site", "function", "caller_rva") if k in request}
    selection = request.get("selection")
    if isinstance(selection, dict):
        meta["selection"] = {k: selection[k] for k in (
            "function", "caller_rva", "start_clear", "present_indices", "submissions", "occurrence")
            if k in selection}
    return meta or None


def _normalize_rva(value: object) -> str | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = value if isinstance(value, int) else (
            int(value.strip(), 16 if value.strip().lower().startswith("0x") else 10)
            if isinstance(value, str) else -1)
    except ValueError:
        return None
    return f"0x{parsed:x}" if parsed >= 0 else None


def _request_meta(directory: Path) -> tuple[str | None, dict | None]:
    if directory.is_symlink() or not directory.is_dir():
        return None, None
    try:
        if (directory / "acquisition.json").is_file():
            _, mode, req = _trace_header(directory)
            return "trace", {"mode": mode, **{k: req.get(k) for k in ("function", "caller_rva", "rva")}}
        for entry_kind, dirs_fn, extra in (("metal-capture", _metal_capture_dirs, ("mode", "selection")),
                                           ("gl-capture", _gl_capture_dirs, ("mode", "site", "selection"))):
            if (pair := dirs_fn(directory)) is not None:
                root_dir, raw_dir = pair
                req = (_optional_fields(raw_dir / "request.json", root_dir, extra)
                       or _optional_fields(root_dir / "submitted-request.json", root_dir, extra))
                mode = ((req or {}).get("mode") or ("metal-live" if entry_kind == "metal-capture"
                        else "gl-live" if raw_dir.name == "gl-live" else "gl"))
                return entry_kind, {"mode": mode, **(req or {})}
    except (EvidenceError, OSError, ValueError, RecursionError):
        return None, None
    return None, None


def _prefix_matches(name: str, kind: str | None, mode: str | None) -> bool:
    prefixes = {"trace": ("dsh-trace-",), "metal-capture": ("dsh-metal-",),
                "gl-capture": ("dsh-gl-", "dsh-capture-")}
    mode_prefixes = {"metal-live": ("dsh-metal-", "dsh-trace-"),
                     "gl-live": ("dsh-gl-", "dsh-trace-"), "gl": ("dsh-capture-", "dsh-trace-")}
    return ((kind is None or name.startswith(prefixes[kind]))
            and (mode is None or name.startswith(mode_prefixes[mode])))


def _capture_summary(directory: Path, dirs_fn, filename: str, keys: tuple[str, ...], extra: dict) -> dict | None:
    try:
        pair = dirs_fn(directory)
        if pair is None:
            return None
        root_dir, raw_dir = pair
        observed = _optional_fields(raw_dir / filename, root_dir, keys, max_bytes=TRACE_OBSERVATION_BYTES)
        req_doc = _optional_fields(raw_dir / "request.json", root_dir, ("mode", "site", "selection"))
        if req_doc is None and root_dir != raw_dir:
            req_doc = _optional_fields(root_dir / "submitted-request.json", root_dir, ("mode", "site", "selection"))
    except (EvidenceError, OSError, ValueError, RecursionError):
        return None
    if observed is None and req_doc is None:
        return None
    requested = _selection_meta(req_doc)
    return {"acquisition": str(directory), **extra, **(observed or {}),
            "requested": requested, "observed": observed}


def _metal_capture_summary(directory: Path) -> dict | None:
    return _capture_summary(
        directory, _metal_capture_dirs, "milestone-report.json",
        ("status", "boundary", "boundary_kind", "ops_executed", "checkpoint_reached"),
        {"mode": "metal-live", "evidence_tier": "authentic-candidate"})


def _gl_capture_summary(directory: Path) -> dict | None:
    pair = _gl_capture_dirs(directory)
    return None if pair is None else _capture_summary(
        directory, lambda _: pair, "observation.json",
        ("status", "submission_count", "frame_count"),
        {"mode": "gl-live" if pair[1].name == "gl-live" else "gl"})


def _optional_receipt(raw_dir: Path, root_dir: Path, keys: tuple[str, ...]) -> dict | None:
    path = raw_dir / "launch-receipt.json"
    if not _has_entry(raw_dir, "launch-receipt.json"):
        return None
    if admitted_output_file(path, root_dir).stat().st_size > RECEIPT_MAX_BYTES:
        return {"omitted": f"launch-receipt.json exceeds {RECEIPT_MAX_BYTES}-byte bound"}
    return _optional_fields(path, root_dir, keys, max_bytes=RECEIPT_MAX_BYTES)


def inspect_metal_capture(directory: Path | str, *, limit: int = DISCOVERY_LIMIT,
                          offset: int = 0) -> dict:
    """Summarize one retained exclusive-Metal capture with bounded paged events."""
    pair = _metal_capture_dirs(Path(directory))
    if pair is None:
        raise EvidenceError("directory is not a supported metal-live capture")
    root_dir, raw_dir = pair
    req_raw, req = _admitted_json(raw_dir / "request.json", root_dir) if _has_entry(raw_dir, "request.json") else (None, {})
    rep_raw, rep = _admitted_json(raw_dir / "milestone-report.json", root_dir, TRACE_OBSERVATION_BYTES) if _has_entry(raw_dir, "milestone-report.json") else (None, None)
    if req_raw is None and rep_raw is None:
        raise EvidenceError("metal capture has no request or milestone report")
    receipt = _optional_receipt(
        raw_dir, root_dir, ("ok", "pid", "stopping_reason", "isolated", "loaded", "cleanup", "problems"))
    admission = (_optional_fields(root_dir / "artifact-admission.json", root_dir, ("mode", "source", "library"))
                 if root_dir != raw_dir else None)
    report_summary = {k: rep[k] for k in METAL_REPORT_FIELDS if k in rep} if isinstance(rep, dict) else None
    raw_events = rep.get("events") if isinstance(rep, dict) and isinstance(rep.get("events"), list) else []
    if report_summary is not None:
        report_summary["tail_events"] = raw_events[-5:]
    ev_offset = max(0, len(raw_events) + offset) if offset < 0 else offset
    return {
        "input": str(directory), "sha256": sha256_bytes(rep_raw if rep_raw is not None else req_raw),
        "kind": "metal-capture", "mode": "metal-live", "evidence_tier": "authentic-candidate",
        "request": {k: req[k] for k in ("mode", "executable", "library", "selection",
                                         "prepared_programs") if k in req},
        "admission": admission, "receipt": receipt, "report": report_summary,
        "events": page(raw_events, limit, ev_offset),
        "limits": {"listing_limit": limit, "offset": ev_offset, "observation_max_bytes": TRACE_OBSERVATION_BYTES},
    }


def inspect_gl_capture(directory: Path | str, *, limit: int = DISCOVERY_LIMIT,
                       offset: int = 0) -> dict:
    """Summarize one retained GL rendering capture from declared metadata."""
    pair = _gl_capture_dirs(Path(directory))
    if pair is None:
        raise EvidenceError("directory is not a supported GL capture")
    root_dir, raw_dir = pair
    obs_raw, obs = (_admitted_json(raw_dir / "observation.json", root_dir, RECEIPT_MAX_BYTES)
                    if _has_entry(raw_dir, "observation.json") else (None, None))
    req_raw, req = (_admitted_json(raw_dir / "request.json", root_dir)
                    if _has_entry(raw_dir, "request.json") else (None, {}))
    receipt = _optional_receipt(
        raw_dir, root_dir, ("ok", "pid", "stopping_reason", "isolated", "loaded", "audio_driver", "cleanup", "problems"))
    if obs_raw is None and req_raw is None and receipt is None:
        raise EvidenceError("GL capture has no observation, request or launch receipt")
    admission = (_optional_fields(root_dir / "artifact-admission.json", root_dir, ("mode", "source", "library"))
                 if root_dir != raw_dir else None)
    subs = obs.get("submissions") if isinstance(obs, dict) and isinstance(obs.get("submissions"), list) else []
    paged = page([{k: s[k] for k in ("index", "kind", "caller_rva", "mode", "count",
                                     "native_program", "before", "after") if k in s}
                  for s in subs if isinstance(s, dict)], limit, offset)
    digest = (sha256_bytes(obs_raw) if obs_raw is not None else
              sha256_bytes(req_raw) if req_raw is not None else
              sha256_file(admitted_output_file(raw_dir / "launch-receipt.json", root_dir)))
    return {
        "input": str(directory), "sha256": digest,
        "kind": "gl-capture", "mode": req.get("mode", "gl-live" if raw_dir.name == "gl-live" else "gl"),
        "request": {k: req[k] for k in ("mode", "executable", "library", "site", "selection") if k in req},
        "admission": admission, "receipt": receipt,
        "observation": ({k: obs[k] for k in ("status", "reason", "submission_count", "frame_count",
                                             "context", "process", "frames", "artifacts") if k in obs}
                        if isinstance(obs, dict) else None),
        "submissions": paged,
        "limits": {"listing_limit": limit, "offset": offset, "observation_max_bytes": RECEIPT_MAX_BYTES},
    }


def inspect_prepared_association(directory: Path | str, *, limit: int = DISCOVERY_LIMIT,
                                 offset: int = 0) -> dict:
    """Summarize one prepared program association and its confined program metadata."""
    input_dir = Path(directory)
    if input_dir.is_symlink() or not input_dir.is_dir():
        raise EvidenceError(f"prepared association directory is not admitted: {input_dir}")
    raw, assoc = _admitted_json(input_dir / "association.json", input_dir, TRACE_OBSERVATION_BYTES)
    programs = assoc.get("programs")
    if not isinstance(programs, list):
        raise EvidenceError("prepared association declares no programs list")
    paged = page(programs, limit, offset)
    entries = []
    for entry in paged["entries"]:
        if not isinstance(entry, dict):
            continue
        item = {k: entry[k] for k in ("program", "artifact", "document_sha256", "vertex_sha256",
                                      "fragment_sha256", "engine_attributes_sha256",
                                      "storage_uniform_bound") if k in entry}
        artifact = entry.get("artifact")
        if isinstance(artifact, str) and artifact:
            rel = Path(artifact)
            if rel.is_absolute() or ".." in rel.parts:
                raise EvidenceError(f"prepared program artifact has an unconfined path: {artifact}")
            _, doc = _admitted_json(input_dir / rel, input_dir, TRACE_METADATA_BYTES)
            item["stages"] = {
                stage: {k: info[k] for k in ("entry_point", "original_sha256", "msl_sha256") if k in info}
                for stage, info in (doc.get("stages") if isinstance(doc.get("stages"), dict) else {}).items()
                if isinstance(info, dict)
            }
            for key in ("attributes", "uniforms", "samplers"):
                if key in doc:
                    item[key] = doc[key]
        entries.append(item)
    return {
        "input": str(input_dir), "sha256": sha256_bytes(raw),
        "kind": "prepared-association",
        "format_version": assoc.get("format_version"),
        "synthetic": assoc.get("synthetic"),
        "observation": assoc.get("observation"),
        "programs": {**paged, "entries": entries},
        "limits": {"listing_limit": limit, "offset": offset, "metadata_max_bytes": TRACE_METADATA_BYTES},
    }


def inventory(*, limit: int = DISCOVERY_LIMIT, offset: int = 0,
              kind: str | None = None, mode: str | None = None,
              function: str | None = None, caller_rva: str | None = None) -> dict:
    """Enumerate declared evidence metadata; filter via prefix/request before paging."""
    if kind is not None and kind not in ("trace", "gl-capture", "metal-capture"):
        raise ValueError(f"unsupported kind filter {kind!r}")
    if mode is not None and mode not in ("gl", "gl-live", "metal-live"):
        raise ValueError(f"unsupported mode filter {mode!r}")
    norm_caller = None if caller_rva is None else _normalize_rva(caller_rva)
    if caller_rva is not None and norm_caller is None:
        raise ValueError(f"invalid caller_rva filter {caller_rva!r}")
    fn_query = function.strip().lower() if isinstance(function, str) and function.strip() else None
    if function is not None and fn_query is None:
        raise ValueError("function filter must be non-empty")
    filtered = any(v is not None for v in (kind, mode, fn_query, norm_caller))
    evidence = root()
    binding = os.environ.get("EU4_AGENT_EVIDENCE")

    workloads, functions, rendering, requests = [], [], [], []
    if not binding:
        for entry in sorted((evidence / "workloads").glob("*/input/workload.json")):
            name = entry.parent.parent.name
            record = {"name": name, "tier": None, "tier_source": None,
                      "reference": False, "import_record": False}
            import_path = evidence / "import" / f"{name}.json"
            if import_path.is_file():
                try:
                    imported = _read_json(import_path)
                    record["import_record"] = True
                    record["tier"] = imported.get("evidence_tier")
                    record["tier_source"] = "import-record"
                    record["reference"] = bool(imported.get("reference_members"))
                except (OSError, ValueError):
                    record["import_record"] = "invalid"
            try:
                record.update(_workload_summary(entry.parent))
            except (OSError, ValueError, KeyError, TypeError) as error:
                record["error"] = str(error)
            workloads.append(record)
        for section, target in (("functions", functions), ("rendering", rendering)):
            for manifest in sorted((evidence / "original" / section).glob(
                    "*/verification.json")):
                item = {"name": manifest.parent.name,
                        "manifest": str(manifest.relative_to(evidence))}
                try:
                    item.update(_verification(manifest))
                except (OSError, ValueError) as error:
                    item["error"] = str(error)
                target.append(item)
        for manifest in sorted((evidence / "qualification").glob(
                "*/qualification.json"), key=lambda path: path.stat().st_mtime,
                reverse=True):
            try:
                record = _read_json(manifest)
                requests.append({
                    "path": str(manifest.relative_to(evidence)),
                    "verdict": record.get("verdict"),
                    "candidate_commit": record.get("candidate_commit"),
                    "validator_commit": record.get("validator_commit"),
                    "independent": record.get("independent"),
                    "focused": record.get("focused"),
                    "cases": len(record.get("cases", [])),
                    "mandatory": record.get("mandatory"),
                })
            except (OSError, ValueError, AttributeError):
                continue
    research = evidence / DIAGNOSTIC_TREE
    if research.is_symlink():
        raise EvidenceError("the retained research root is a symlink")
    research_entries = sorted(research.iterdir()) if research.is_dir() else []
    if binding:
        pattern, *allowed_collections = json.loads(binding)
        roots = {name.split("/")[0] for name in allowed_collections}
        research_entries = [entry for entry in research_entries
                            if entry.name in roots or re.fullmatch(pattern, entry.name)]
        def _mtime_key(entry: Path) -> tuple[float, str]:
            try:
                return (-entry.lstat().st_mtime, entry.name)
            except OSError:
                return (0.0, entry.name)
        research_entries.sort(key=_mtime_key)
    if filtered:
        need_meta = fn_query is not None or norm_caller is not None or (
            mode is not None and kind in (None, "trace"))
        def _matches(entry: Path) -> bool:
            if not _prefix_matches(entry.name, kind, mode):
                return False
            if not need_meta:
                return True
            ekind, meta = _request_meta(entry)
            if ekind is None or meta is None or (kind and ekind != kind) or (mode and meta.get("mode") != mode):
                return False
            sel = meta.get("selection") if isinstance(meta.get("selection"), dict) else {}
            found_fn = meta.get("function") or sel.get("function")
            if fn_query and (not isinstance(found_fn, str) or found_fn.lower() != fn_query):
                return False
            return norm_caller is None or _normalize_rva(meta.get("caller_rva") or sel.get("caller_rva")) == norm_caller
        research_entries = [entry for entry in research_entries if _matches(entry)]
    diagnostics = [
        {"path": str(entry.relative_to(evidence)),
         "kind": ("symlink" if entry.is_symlink() else
                  "directory" if entry.is_dir() else "file")}
        for entry in research_entries]
    research_page = page(diagnostics, limit, offset)
    for item in research_page["entries"]:
        if item["kind"] != "directory":
            continue
        directory = evidence / item["path"]
        if not directory.is_symlink() and (directory / "acquisition.json").is_file():
            if summary := _trace_summary(directory):
                item["function_observation"] = summary
        elif not directory.is_symlink():
            if summary := _metal_capture_summary(directory):
                item["metal_capture"] = summary
            elif summary := _gl_capture_summary(directory):
                item["gl_capture"] = summary
    collections = {
        name: (False if binding and name != DIAGNOSTIC_TREE else (evidence / name).is_dir())
        for name in ("workloads", "import", "original", "qualification",
                     DIAGNOSTIC_TREE)}
    return {
        "evidence_root": str(evidence),
        "diagnostic_root": str(diagnostic_root()),
        "collections": collections,
        "workloads": page(workloads, limit, offset),
        "functions": page(functions, limit, offset),
        "rendering": page(rendering, limit, offset),
        "research": research_page,
        "qualification": page(requests),
        "limits": {"payloads_read": False, "trace_metadata_read": True,
                   "listing_limit": limit, "offset": offset,
                   **({"filters": {k: v for k, v in (
                       ("kind", kind), ("mode", mode), ("function", function),
                       ("caller_rva", norm_caller)) if v is not None}} if filtered else {})},
    }


def legacy_gl_context(record: object) -> dict:
    keys = ("vendor", "renderer", "version")
    if (not isinstance(record, dict) or type(record.get("profile")) is not int
            or record["profile"] != 4096 or
            any(not isinstance(record.get(key), str) or not record[key].strip() or "\0" in record[key]
                for key in keys)):
        raise EvidenceError("invalid legacy GL context identity")
    return {**{key: record[key] for key in keys}, "context_profile": str(record["profile"])}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verified_file(directory: Path, relative: str, size: int,
                  sha256: str) -> bytes:
    """Read one confined relative file and verify its extent and identity.

    The one Python implementation of regular-file admission, confinement and
    resource identity verification, shared by workload loading and capture
    verification. Callers own any additional semantic checks.
    """
    candidate = Path(relative)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise EvidenceError(f"resource {relative} has an unconfined path")
    if type(size) is not int or size < 0:
        raise EvidenceError(f"resource {relative} declares no byte extent")
    if not isinstance(sha256, str):
        raise EvidenceError(f"resource {relative} declares no identity")
    path = admitted_output_file(directory / candidate, directory)
    try:
        data = path.read_bytes()
    except OSError as error:
        raise EvidenceError(
            f"resource {relative} cannot be read: {error}") from error
    if len(data) != size:
        raise EvidenceError(
            f"resource {relative} is {len(data)} bytes, declared {size}")
    if sha256_bytes(data) != sha256:
        raise EvidenceError(
            f"resource {relative} does not match its declared sha256")
    return data


def workload_record(document: dict, identity: str) -> dict:
    """Resolve exactly one declared workload resource identity."""
    matches = [record for record in document["resources"]
               if record["id"] == identity]
    if len(matches) != 1:
        raise EvidenceError(
            f"expected exactly one resource {identity}, found {len(matches)}")
    return matches[0]


def workload_resource(document: dict, directory: Path, identity: str) -> bytes:
    """Read one declared workload resource, verifying confinement and identity."""
    record = workload_record(document, identity)
    return verified_file(directory, record["blob"], record["bytes"],
                         record["sha256"])


def admitted_output_file(path: Path, directory: Path) -> Path:
    """Admit a regular output file confined to its generated directory."""
    try:
        if path.is_symlink() or not path.is_file():
            raise EvidenceError(f"not a regular output file: {path}")
        resolved = path.resolve(strict=True)
        root = directory.resolve(strict=True)
    except OSError as error:
        raise EvidenceError(f"cannot admit output file {path}: {error}") from error
    if root not in resolved.parents:
        raise EvidenceError(f"output file resolves outside its directory: {path}")
    return resolved


def admit_output(path: Path | str) -> Path:
    """Validate a fresh output destination and return its absolute path.

    Rejects protected evidence trees (existing or future descendants), an
    existing non-directory, and an existing nonempty directory. Unrelated fresh
    directories and the qualification-results area are permitted.
    """
    resolved = Path(path).expanduser().resolve()
    evidence = root()
    for protected in (*((evidence / name).resolve() for name in PROTECTED_TREES),
                      research_corpus()):
        try:
            same = any(ancestor.exists() and ancestor.samefile(protected) for ancestor in (resolved, *resolved.parents))
        except OSError:
            same = False
        if resolved == protected or protected in resolved.parents or same:
            raise EvidenceError(
                f"output {resolved} is inside protected evidence {protected}")
    if resolved.exists():
        if not resolved.is_dir():
            raise EvidenceError(f"output {resolved} is not a directory")
        if any(resolved.iterdir()):
            raise EvidenceError(f"output {resolved} is not fresh")
    return resolved


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Enumerate declared evidence metadata or inspect one workload or native trace.")
    parser.add_argument("--input", type=Path,
                        help="inspect one workload or native-trace acquisition instead of enumerating evidence")
    parser.add_argument("--operation", type=int)
    parser.add_argument("--resource")
    parser.add_argument("--program")
    parser.add_argument("--kind")
    parser.add_argument("--mode")
    parser.add_argument("--function")
    parser.add_argument("--caller-rva")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--offset", type=int, default=0)
    arguments = parser.parse_args(argv)
    from tools import candidate as artifacts
    source = artifacts.source(str(Path(__file__).resolve().parent.parent))
    retained_source = False
    try:
        if arguments.input is None:
            if any(value is not None for value in
                   (arguments.operation, arguments.resource, arguments.program)):
                raise ValueError("inspection selectors require input")
            retained_source = bool(os.environ.get("EU4_AGENT_EVIDENCE"))
            result = inventory(limit=DISCOVERY_LIMIT if arguments.limit is None else arguments.limit,
                               offset=arguments.offset, kind=arguments.kind, mode=arguments.mode,
                               function=arguments.function, caller_rva=arguments.caller_rva)
        elif not (arguments.input / "workload.json").exists() and (
                (arguments.input / "acquisition.json").exists()
                or (arguments.input / "acquisition.json").is_symlink()
                or _metal_capture_dirs(arguments.input) is not None
                or _gl_capture_dirs(arguments.input) is not None
                or (arguments.input / "association.json").exists()
                or (arguments.input / "association.json").is_symlink()):
            if any(value is not None for value in
                   (arguments.operation, arguments.resource, arguments.program,
                    arguments.kind, arguments.mode, arguments.function, arguments.caller_rva)):
                raise ValueError("workload selectors and discovery filters do not apply here")
            retained_source = True
            limit = DISCOVERY_LIMIT if arguments.limit is None else arguments.limit
            if ((arguments.input / "acquisition.json").exists()
                    or (arguments.input / "acquisition.json").is_symlink()):
                result = inspect_trace(arguments.input, limit=limit, offset=arguments.offset)
            elif _metal_capture_dirs(arguments.input) is not None:
                result = inspect_metal_capture(arguments.input, limit=limit, offset=arguments.offset)
            elif _gl_capture_dirs(arguments.input) is not None:
                result = inspect_gl_capture(arguments.input, limit=limit, offset=arguments.offset)
            else:
                result = inspect_prepared_association(arguments.input, limit=limit, offset=arguments.offset)
        else:
            if any(value is not None for value in
                   (arguments.kind, arguments.mode, arguments.function, arguments.caller_rva)):
                raise ValueError("discovery filters apply only when input is omitted")
            from tools.workload_view import MAX_REFERENCES, inspect as inspect_workload
            result = inspect_workload(
                arguments.input, operation=arguments.operation,
                resource=arguments.resource, program=arguments.program,
                limit=MAX_REFERENCES if arguments.limit is None else arguments.limit,
                offset=arguments.offset)
        source_key = "inspector_source" if retained_source else "source"
        payload = json.dumps({**result, "diagnostic": True, source_key: source},
                             indent=2, sort_keys=True)
        # ASCII JSON and the trailing newline must fit the DSH worker's stdout buffer.
        if len(payload) >= 512_000:
            raise ValueError("inspection exceeds the response limit, request a smaller page")
        print(payload)
        return 0
    except (EvidenceError, ValueError, FileNotFoundError, IsADirectoryError,
            NotADirectoryError) as error:
        hint = ("; for retained evidence under research/, prefix with evidence: "
                "(e.g. evidence:dsh-trace-<id>)"
                if arguments.input is not None and not arguments.input.exists()
                and arguments.input.name.startswith(("dsh-", "e3b-", "g2")) else "")
        print(f"evidence: {error}{hint}", file=sys.stderr)
        return 2
    except OSError as error:
        return unavailable(error)


if __name__ == "__main__":
    sys.modules.setdefault("tools.evidence", sys.modules[__name__])
    raise SystemExit(main(sys.argv[1:]))
