"""Deterministic next-blocker selection from an existing Metal-only run.

This module also owns the read-only diagnostic for recorded Metal-only runs; it does not launch
EU4, trace, or modify the run directory. A different terminal is not treated
as progress: the result says whether the evidence supports an actionable
reconstruction, a bounded original capture, a later milestone, or nothing.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))

import eu4_metal_boot as boot  # noqa: E402

EVIDENCE_FILES = (
    "metadata.json",
    "init.json",
    "stop.json",
    "blocked_at.json",
    "create.json",
    "draw_invocation.json",
    "draw_executed.json",
    "checkpoints.jsonl",
)


def _evidence(root: Path) -> dict[str, str]:
    return {
        name: str(root / name)
        for name in EVIDENCE_FILES
        if (root / name).is_file()
    }


def _load(root: Path, name: str) -> dict | None:
    path = root / name
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text())
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _checkpoints(root: Path) -> list[dict]:
    path = root / "checkpoints.jsonl"
    if not path.is_file():
        return []
    rows: list[dict] = []
    try:
        lines = path.read_text().splitlines()
    except (OSError, UnicodeError):
        return []
    for line in lines[:256]:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            rows.append(value)
    return rows


def _owner(rva: int | None) -> dict | None:
    """Name the replaced body containing the call byte, never a guessed symbol."""
    if rva is None:
        return None
    call = rva - 1
    for name, entry, end, _fn, _prefix in boot.GFX_ENTRIES:
        if entry <= call < end:
            return {
                "name": name,
                "entry_rva": f"0x{entry:x}",
                "end_rva": f"0x{end:x}",
            }
    return None


def _attribution(diag: dict) -> dict:
    return {
        "process": diag.get("process"),
        "pinned_image": diag.get("pinned_image"),
        "pinned_sha256": diag.get("pinned_sha256"),
        "threads_agree": diag.get("threads_agree"),
        "inside_replaced_body": diag.get("inside_replaced_body"),
        "init_success": diag.get("init_success"),
        "d1": diag.get("d1"),
    }


DRAW_SYMBOLS = {"_GfxDraw", "_GfxDrawIndexed", "_GfxDrawIndexedInstanced"}
_PIXEL_GATES = (
    "draw_reached",
    "packet_ready",
    "draw_executed",
    "metal_completed",
    "engine_path_complete",
    "non_clear",
)


def _result(
    root: Path,
    diag: dict,
    status: str,
    kind: str,
    *,
    session: dict | None = None,
    **fields,
) -> dict:
    result = {
        "schema": "gfx-next-blocker/v0",
        "status": status,
        "kind": kind,
        "run": str(root),
        "evidence": _evidence(root),
        "attribution": _attribution(diag),
    }
    if session is not None:
        result["attribution"].update(session)
    result.update(fields)
    checkpoints = _checkpoints(root)
    if checkpoints:
        result["checkpoints"] = checkpoints[-16:]
    return result


def _provenance_ok(diag: dict) -> bool:
    return (
        type(diag.get("process")) is int
        and diag["process"] > 0
        and diag.get("pinned_image") is True
        and diag.get("pinned_sha256") is True
    )


def _session_attribution(
    meta: dict, caller_rva: int | None, owner: dict | None
) -> dict:
    ranges = session_ranges(meta)
    result: dict = {
        "session_ranges_known": ranges is not None,
        "installed_in_session": None,
    }
    if ranges is None or caller_rva is None:
        return result
    call = caller_rva - 1
    containing = next(
        ((start, end) for start, end in ranges if start <= call < end), None
    )
    if containing is None:
        result["installed_in_session"] = False
        return result
    result["installed_in_session"] = True
    result["session_range"] = {
        "entry_rva": f"0x{containing[0]:x}",
        "end_rva": f"0x{containing[1]:x}",
    }
    if owner is not None:
        owner_range = (int(owner["entry_rva"], 16), int(owner["end_rva"], 16))
        result["matches_current_owner"] = owner_range == containing
    else:
        result["matches_current_owner"] = False
    return result


def _terminal_blocker(
    root: Path,
    diag: dict,
    meta: dict,
    symbol: str | None,
    caller_rva: int | None,
) -> dict:
    if not _provenance_ok(diag):
        return _result(
            root,
            diag,
            "unavailable",
            "provenance_unavailable",
            symbol=symbol,
            caller_rva=None if caller_rva is None else f"0x{caller_rva:x}",
            reason="pid/image/sha provenance is not established",
            next_step="stop",
        )
    if not symbol or caller_rva is None:
        return _result(
            root,
            diag,
            "needs_evidence",
            "attribution_ambiguous",
            reason="stop has no symbol or caller RVA",
            next_step="ghidra_research",
        )
    owner = _owner(caller_rva)
    session = _session_attribution(meta, caller_rva, owner)
    if not session["session_ranges_known"]:
        return _result(
            root,
            diag,
            "needs_evidence",
            "replacement_inventory_unknown",
            symbol=symbol,
            caller_rva=f"0x{caller_rva:x}",
            owner=owner,
            session=session,
            reason="the run's installed replacement intervals are unknown",
            next_step="ghidra_research",
        )
    if session.get("installed_in_session") and not session.get(
        "matches_current_owner", False
    ):
        return _result(
            root,
            diag,
            "needs_evidence",
            "stale_replacement_inventory",
            symbol=symbol,
            caller_rva=f"0x{caller_rva:x}",
            owner=owner,
            session=session,
            reason="the session interval does not match the current containing body",
            next_step="ghidra_research",
        )
    if owner is None:
        return _result(
            root,
            diag,
            "needs_evidence",
            "caller_outside_replaced_body",
            symbol=symbol,
            caller_rva=f"0x{caller_rva:x}",
            session=session,
            reason="stop caller is outside every current replaced body",
            next_step="ghidra_research",
        )
    action_kind = (
        "missing_metal_operation"
        if symbol.startswith("_Gfx")
        else "unsupported_gl_dependency"
    )
    return _result(
        root,
        diag,
        "actionable",
        action_kind,
        symbol=symbol,
        caller_rva=f"0x{caller_rva:x}",
        owner=owner,
        session=session,
        next_step="reconstruct",
    )


def _draw_symbol(diag: dict, draw: dict) -> str | None:
    symbol = draw.get("symbol")
    if not isinstance(symbol, str) or not symbol:
        symbol = diag.get("stop_symbol")
    return symbol if symbol in DRAW_SYMBOLS else None


def _valid_draw_receipt(
    root: Path, diag: dict, meta: dict, draw: dict
) -> tuple[dict | None, dict]:
    receipt = _load(root, "draw_executed.json")
    if not isinstance(receipt, dict):
        return None, {"reason": "draw_executed.json is absent or malformed"}
    errors: list[str] = []
    pid = receipt.get("pid")
    if type(pid) is not int or pid <= 0 or pid != diag.get("process"):
        errors.append("pid")
    image = receipt.get("image")
    if not boot.same_pinned_executable(image):
        errors.append("image")
    pinned = (meta.get("gog") or {}).get("executable_sha256")
    allowed_sha = {x for x in (boot.PINNED_SHA256, pinned) if isinstance(x, str)}
    if receipt.get("executable_sha256") not in allowed_sha:
        errors.append("executable_sha256")
    if receipt.get("provenance") != "game":
        errors.append("provenance")
    symbol = receipt.get("symbol")
    if symbol not in DRAW_SYMBOLS:
        errors.append("symbol")
    if not draw or draw.get("symbol") != symbol:
        errors.append("symbol_invocation")
    if boot.parse_rva(receipt.get("caller_rva")) != boot.parse_rva(
        draw.get("caller_rva")
    ):
        errors.append("caller_rva")
    if receipt.get("thread") != draw.get("thread"):
        errors.append("thread")
    if (
        receipt.get("invocation_id") is not None
        and draw.get("invocation_id") is not None
        and receipt.get("invocation_id") != draw.get("invocation_id")
    ):
        errors.append("invocation_id")
    count = receipt.get("effective_count")
    if type(count) is not int or count < 3:
        errors.append("effective_count")
    if draw.get("effective_count") is not None and draw.get(
        "effective_count"
    ) != count:
        errors.append("effective_count_invocation")
    if receipt.get("mode") != 5:
        errors.append("mode")
    if receipt.get("shader_non_null") is not True:
        errors.append("shader")
    for key in _PIXEL_GATES:
        if receipt.get(key) is not True:
            errors.append(key)
    size = receipt.get("pixels_size")
    digest = receipt.get("pixels_sha256")
    if type(size) is not int or size <= 0:
        errors.append("pixels_size")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(ch not in "0123456789abcdef" for ch in digest.lower())
    ):
        errors.append("pixels_sha256")
    pixel_file = receipt.get("pixels_file")
    if isinstance(pixel_file, str) and pixel_file:
        relative = Path(pixel_file)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or not pixel_file.startswith("pixels/")
        ):
            errors.append("pixels_file_path")
        else:
            path = (root / relative).resolve()
            if not str(path).startswith(str(root) + "/") or not path.is_file():
                errors.append("pixels_file_missing")
            else:
                data = path.read_bytes()
                if type(size) is int and len(data) != size:
                    errors.append("pixels_file_size")
                if isinstance(digest, str) and hashlib.sha256(data).hexdigest() != digest.lower():
                    errors.append("pixels_file_sha256")
    if errors:
        return None, {"reason": "receipt validation failed", "fields": errors}
    return receipt, {}


_PRIMARY = ("metadata.json", "init.json", "stop.json")
_FILES = _PRIMARY + ("create.json", "draw_invocation.json", "blocked_at.json")
_DRAW_SYMBOLS = {"_GfxDraw", "_GfxDrawIndexed", "_GfxDrawIndexedInstanced"}
# Bodies installed before the draw and texture entries. Sessions without
# gfx_entry_ranges are classified by probe_sha256, never by the current file.
_PRE_DRAW_RANGES = (
    (0x15ED388, 0x15ED9FC),
    (0x15E8EA0, 0x15E9D11),
    (0x15EA0BF, 0x15EA261),
    (0x15EA261, 0x15EA35A),
    (0x15EA35A, 0x15EA42C),
    (0x15EA42C, 0x15EA460),
    (0x15EA46B, 0x15EA49B),
    (0x15EA49B, 0x15EA4F2),
    (0x15EBCB3, 0x15EBD4C),
    (0x15EBD4C, 0x15EBD81),
    (0x15EBD81, 0x15EBE5F),
    (0x15EA4F8, 0x15EA52C),
)
_PR8_RANGES = _PRE_DRAW_RANGES + (
    (0x15EA789, 0x15EAA77),
    (0x15EAA77, 0x15EAC96),
    (0x15EAC9C, 0x15EAD87),
    (0x15EC43B, 0x15EC61D),
)
_PROBE_RANGES = {
    "40911df531832b0450ae5584b5ff850d3e81bd69aec2ef5ecb5e6b3d960fadfb": _PRE_DRAW_RANGES,
    "96b1e40d6ab4a98ede7c7ff354fa5c9bf00abf7b5cc8a33a111da0619bd94020": _PRE_DRAW_RANGES,
    "9d88806aa662cecf63cebeb7e909f6111bec7b7a27babb1e4aae6c9a110eb507": _PR8_RANGES,
}
_BACKEND = {"unsupported", "reentry", "unresolved_forward"}
_DISCLAIMER = (
    "A diagnostic stop does not show that a replacement ran or that a frame was drawn."
)


def _load_events(path: Path) -> tuple[dict[str, bool], dict[str, dict | None]]:
    exists: dict[str, bool] = {}
    loaded: dict[str, dict | None] = {}
    for name in _FILES:
        file = path / name
        exists[name] = file.is_file()
        loaded[name] = boot.read_event(file) if exists[name] else None
    return exists, loaded


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _bad_pid(event: dict) -> bool:
    if "pid" not in event:
        return False
    pid = event["pid"]
    return isinstance(pid, bool) or not isinstance(pid, int)


def _pids(loaded: dict[str, dict | None]) -> list[int] | None:
    found = []
    for event in loaded.values():
        if event is None:
            continue
        if _bad_pid(event):
            return None
        if "pid" in event:
            found.append(event["pid"])
    return found


def _kind(exists: dict[str, bool], loaded: dict[str, dict | None]) -> str:
    if not any(exists[name] for name in _PRIMARY):
        return "missing"
    malformed = any(exists[name] and loaded[name] is None for name in _FILES)
    pids = None if malformed else _pids(loaded)
    if malformed or pids is None or len(set(pids)) > 1:
        return "incomplete"
    stop = loaded["stop.json"]
    meta = loaded["metadata.json"]
    init = loaded["init.json"]
    if stop is not None and stop.get("reason") in _BACKEND:
        return "unsupported"
    why = None if meta is None else meta.get("stop_reason")
    code = None if meta is None else meta.get("exit_code")
    if why == "deadline":
        return "timeout"
    if type(code) is int and code < 0 and meta is not None and meta.get("launcher_signaled") is False:
        return "crash"
    if meta is not None and init is not None and stop is not None:
        create = loaded["create.json"]
        pids = [meta.get("pid"), init.get("pid"), stop.get("pid")]
        gog = meta.get("gog")
        sha_ok = (
            not isinstance(gog, dict)
            or "executable_sha256" not in gog
            or gog["executable_sha256"] == boot.PINNED_SHA256
        )
        identity_ok = (
            all(_positive_int(pid) for pid in pids)
            and len(set(pids)) == 1
            and (create is None or create.get("pid") == pids[0])
            and _positive_int(init.get("thread"))
            and _positive_int(stop.get("thread"))
            and init["thread"] == stop["thread"]
            and sha_ok
        )
        if identity_ok:
            # A missing flag is not evidence the launcher stayed quiet.
            ranges = session_ranges(meta)
            outcome = _outcome(loaded, () if ranges is None else ranges)
            if outcome["status"] == "complete":
                return "gl_diagnostic"
            if outcome["status"] == "blocked_at" and blocked_session(exists, loaded):
                return "blocked_at"
            if outcome["status"] == "draw_reached" and draw_session(exists, loaded):
                return "draw_reached"
    if (
        why == "exit"
        and isinstance(code, int)
        and not isinstance(code, bool)
        and code == 0
        and init is not None
        and init.get("success") == 1
    ):
        return "clean_exit"
    return "incomplete"


def _receipt(create: dict | None, present: bool, pid: int | None) -> str:
    if not present:
        return "absent"
    if (
        create is not None
        and create.get("success") == 1
        and create.get("symbol") == "_GfxCreateVertexBuffer"
        and isinstance(pid, int)
        and not isinstance(pid, bool)
        and create.get("pid") == pid
    ):
        return "validated"
    return "unvalidated"


def _parse_ranges(raw: object) -> tuple | None:
    if not isinstance(raw, list) or not raw:
        return None
    spans = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return None
        start, end = item
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            return None
        spans.append((start, end))
    return tuple(spans)


def session_ranges(meta: dict | None) -> tuple | None:
    """Ranges installed for this run. None means the inventory is unknown."""
    if not isinstance(meta, dict):
        return None
    if "gfx_entry_ranges" in meta:
        return _parse_ranges(meta.get("gfx_entry_ranges"))
    probe = meta.get("probe_sha256")
    if not isinstance(probe, str):
        return None
    return _PROBE_RANGES.get(probe)


def _outcome(loaded: dict[str, dict | None], ranges: tuple):
    meta = loaded["metadata.json"]
    init = loaded["init.json"]
    stop = loaded["stop.json"]
    assert meta is not None and init is not None and stop is not None
    signaled = meta.get("launcher_signaled")
    return boot.metal_init_outcome(
        init.get("success") == 1,
        stop.get("phase"),
        meta.get("stop_reason"),
        meta.get("exit_code"),
        init.get("thread") if _positive_int(init.get("thread")) else None,
        stop.get("thread") if _positive_int(stop.get("thread")) else None,
        signaled if isinstance(signaled, bool) else True,
        stop.get("reason"),
        stop.get("image"),
        stop.get("rva"),
        ranges,
    )


def create_pid_matches(exists: dict[str, bool], loaded: dict[str, dict | None], pid: int) -> bool:
    if not exists["create.json"]:
        return True
    create = loaded["create.json"]
    return create is not None and _positive_int(create.get("pid")) and create["pid"] == pid


def draw_session(exists: dict[str, bool], loaded: dict[str, dict | None]) -> bool:
    """One live execution: terminal launcher stop plus a matching game draw receipt."""
    names = ("metadata.json", "init.json", "stop.json", "draw_invocation.json")
    if any(not exists.get(name) or loaded.get(name) is None for name in names):
        return False
    meta = loaded["metadata.json"]
    init = loaded["init.json"]
    stop = loaded["stop.json"]
    draw = loaded["draw_invocation.json"]
    assert meta is not None and init is not None and stop is not None and draw is not None
    ranges = session_ranges(meta)
    if ranges is None or _outcome(loaded, ranges)["status"] != "draw_reached":
        return False
    if stop.get("symbol") not in _DRAW_SYMBOLS or stop.get("symbol") != draw.get("symbol"):
        return False
    if draw.get("provenance") != "game":
        return False
    invocation = draw.get("invocation_id")
    if type(invocation) is not int or invocation <= 0:
        return False
    caller = boot.parse_rva(draw.get("caller_rva"))
    chain = draw.get("call_chain")
    if caller is None or boot.parse_rva(stop.get("rva")) != caller:
        return False
    if not isinstance(chain, list) or not chain or boot.parse_rva(chain[0]) != caller:
        return False
    if not boot.same_pinned_executable(draw.get("image")):
        return False
    complete = draw.get("context_complete")
    want = draw.get("context_want")
    got = draw.get("context_got")
    if type(complete) is not bool or type(want) is not int or type(got) is not int:
        return False
    if want < 0 or got < 0 or got > want or (complete and got != want):
        return False
    pid = draw.get("pid")
    if not _positive_int(pid):
        return False
    for event in (meta, init, stop):
        if not _positive_int(event.get("pid")) or event.get("pid") != pid:
            return False
    thread = init.get("thread")
    if not _positive_int(thread) or stop.get("thread") != thread or draw.get("thread") != thread:
        return False
    gog = meta.get("gog")
    if not isinstance(gog, dict) or gog.get("executable_sha256") != boot.PINNED_SHA256:
        return False
    return create_pid_matches(exists, loaded, pid)


def blocked_session(exists: dict[str, bool], loaded: dict[str, dict | None]) -> bool:
    """A blocked_at stop and its receipt are one terminal session."""
    names = ("metadata.json", "init.json", "stop.json", "blocked_at.json")
    if any(not exists.get(name) or loaded.get(name) is None for name in names):
        return False
    meta = loaded["metadata.json"]
    init = loaded["init.json"]
    stop = loaded["stop.json"]
    blocked = loaded["blocked_at.json"]
    assert meta is not None and init is not None and stop is not None and blocked is not None
    ranges = session_ranges(meta)
    if ranges is None or _outcome(loaded, ranges)["status"] != "blocked_at":
        return False
    if stop.get("symbol") != blocked.get("symbol") or not isinstance(stop.get("symbol"), str):
        return False
    caller = boot.parse_rva(stop.get("rva"))
    if caller is None or boot.parse_rva(blocked.get("caller_rva")) != caller:
        return False
    pid = stop.get("pid")
    if not _positive_int(pid):
        return False
    for event in (meta, init, blocked):
        if not _positive_int(event.get("pid")) or event.get("pid") != pid:
            return False
    thread = init.get("thread")
    if not _positive_int(thread) or stop.get("thread") != thread or blocked.get("thread") != thread:
        return False
    gog = meta.get("gog")
    if not isinstance(gog, dict) or gog.get("executable_sha256") != boot.PINNED_SHA256:
        return False
    return create_pid_matches(exists, loaded, pid)


def d1_state(exists: dict[str, bool], loaded: dict[str, dict | None]) -> str:
    """D1 progress. Independent of the init-loop kind."""
    name = "draw_invocation.json"
    if exists.get(name) and loaded.get(name) is None:
        return "error"
    draw = loaded.get(name)
    stop = loaded.get("stop.json")
    if draw is not None or (stop is not None and stop.get("reason") == "draw"):
        return "draw_reached" if draw_session(exists, loaded) else "error"
    if exists.get("blocked_at.json") and loaded.get("blocked_at.json") is None:
        return "error"
    blocked = loaded.get("blocked_at.json")
    if blocked is not None or (stop is not None and stop.get("reason") == "blocked_at"):
        return "blocked_at" if blocked_session(exists, loaded) else "error"
    return "not_started"


def diagnose(path: Path) -> dict:
    """Interpret recorded files. Does not create, rename, or delete anything."""
    exists, loaded = _load_events(path)
    meta = loaded["metadata.json"]
    init = loaded["init.json"]
    stop = loaded["stop.json"]
    create = loaded["create.json"]
    pids = _pids(loaded)
    agreed = pids[0] if pids and len(set(pids)) == 1 else None
    rva = boot.parse_rva(None if stop is None else stop.get("rva"))
    ranges = session_ranges(meta)
    inside = None if rva is None or ranges is None else not boot.caller_outside_replacements(rva, ranges)
    threads = [event["thread"] for event in loaded.values() if event and "thread" in event]
    image = None if stop is None or "image" not in stop else boot.same_pinned_executable(stop.get("image"))
    sha = None
    if meta is not None and isinstance(meta.get("gog"), dict) and "executable_sha256" in meta["gog"]:
        sha = meta["gog"]["executable_sha256"] == boot.PINNED_SHA256
    signaled = None if meta is None else meta.get("launcher_signaled")
    code = None if meta is None else meta.get("exit_code")
    return {
        "kind": _kind(exists, loaded),
        "process": agreed,
        "init_success": None if init is None else init.get("success") == 1,
        "vertex_buffer_receipt": _receipt(create, exists["create.json"], agreed),
        "stop_symbol": None if stop is None else stop.get("symbol"),
        "stop_reason": None if stop is None else stop.get("reason"),
        "return_rva": rva,
        "preceding_byte_rva": None if rva is None else rva - 1,
        "inside_replaced_body": inside,
        "threads_agree": None if not threads else all(item == threads[0] for item in threads),
        "pinned_image": image,
        "pinned_sha256": sha,
        "launcher_signaled": signaled if isinstance(signaled, bool) else None,
        "exit_code": code if isinstance(code, int) and not isinstance(code, bool) else None,
        "d1": d1_state(exists, loaded),
    }


def format_diagnosis(diag: dict) -> str:
    lines = ["Metal migration diagnostic", f"kind: {diag['kind']}", f"d1: {diag['d1']}"]
    if diag["process"] is not None:
        lines.append(f"process: {diag['process']}")
    if diag["init_success"] is not None:
        lines.append("metal_init: " + ("success" if diag["init_success"] else "failed"))
    receipt = diag["vertex_buffer_receipt"]
    if receipt == "validated":
        lines.append("Validated _GfxCreateVertexBuffer success receipt, recorded from this process.")
        lines.append("The receipt shows the replacement reached its success-reporting point.")
    elif receipt == "absent":
        lines.append("No vertex-buffer receipt was recorded.")
    else:
        lines.append("vertex_buffer_receipt: unvalidated")
    for key in ("stop_symbol", "stop_reason"):
        if diag[key]:
            lines.append(f"{key}: {diag[key]}")
    for key in ("return_rva", "preceding_byte_rva"):
        if diag[key] is not None:
            lines.append(f"{key}: {diag[key]:#x}")
    flags = (
        "inside_replaced_body", "threads_agree", "pinned_image", "pinned_sha256", "launcher_signaled",
    )
    for key in flags:
        if diag[key] is not None:
            lines.append(f"{key}: {'yes' if diag[key] else 'no'}")
    if diag["exit_code"] is not None:
        lines.append(f"exit_code: {diag['exit_code']}")
    lines.append(_DISCLAIMER)
    return "\n".join(lines)


_INDEX_SYMBOLS = {
    "_GfxCreateIndexBuffer",
    "_GfxDestroyIndexBuffer",
    "_GfxUpdateIndexBuffer",
    "_GfxSetIndexBuffer",
}
_INDEX_CALLER = "0x14bfa60"


def _nonnegative_int(value: object) -> bool:
    return type(value) is int and value >= 0


def _resource_pointer(value: object) -> bool:
    if not isinstance(value, str) or not value.startswith("0x"):
        return False
    try:
        return int(value, 16) > 0
    except ValueError:
        return False


def index_buffer_receipt(index_create: dict | None, stop: dict | None, init: dict | None, *,
                         image_ok: bool) -> str:
    """A create log alone is unvalidated. A later same-process stop is the observation.

    unrelated_gl means that later stop is an original GL call outside the index replacements.
    """
    if not isinstance(index_create, dict):
        return "absent"
    created = (
        index_create.get("success") == 1
        and index_create.get("symbol") == "_GfxCreateIndexBuffer"
        and index_create.get("rva") == _INDEX_CALLER
        and _positive_int(index_create.get("pid"))
        and _positive_int(index_create.get("thread"))
        and _resource_pointer(index_create.get("resource"))
        and _nonnegative_int(index_create.get("bytes"))
        and _nonnegative_int(index_create.get("count"))
        and image_ok
        and isinstance(init, dict)
        and _positive_int(init.get("pid"))
        and init.get("pid") == index_create.get("pid")
        and _positive_int(init.get("thread"))
        and init.get("thread") == index_create.get("thread")
    )
    if not created:
        return "unvalidated"
    if not isinstance(stop, dict) or stop.get("pid") != index_create.get("pid"):
        return "unvalidated"
    if stop.get("reason") == "gl" and stop.get("symbol") not in _INDEX_SYMBOLS:
        return "unrelated_gl"
    return "returned"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only Metal migration diagnostic.")
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args(argv)
    if not args.run_dir.is_dir():
        print("not a directory", file=sys.stderr)
        return 1
    print(format_diagnosis(diagnose(args.run_dir)))
    return 0


def classify(run_dir: Path | str) -> dict:
    root = Path(run_dir).expanduser().resolve()
    if not root.is_dir():
        return {
            "schema": "gfx-next-blocker/v0",
            "status": "unavailable",
            "kind": "missing_run",
            "reason": "run directory is absent",
            "run": str(root),
            "evidence": {},
        }
    try:
        diag = diagnose(root)
    except Exception as exc:  # noqa: BLE001 - a diagnostic must not become a guess
        return {
            "schema": "gfx-next-blocker/v0",
            "status": "unavailable",
            "kind": "diagnosis_failed",
            "reason": str(exc),
            "run": str(root),
            "evidence": _evidence(root),
        }

    meta = _load(root, "metadata.json") or {}
    draw = _load(root, "draw_invocation.json") or {}
    kind = diag.get("kind")
    symbol = diag.get("stop_symbol")
    caller_rva = diag.get("return_rva")
    receipt, receipt_error = _valid_draw_receipt(root, diag, meta, draw)
    receipt_exists = (root / "draw_executed.json").is_file()

    if receipt is not None:
        next_blocker = None
        if kind in ("blocked_at", "gl_diagnostic", "unsupported"):
            next_blocker = _terminal_blocker(
                root, diag, meta, symbol, caller_rva
            )
        return _result(
            root,
            diag,
            "advanced",
            "draw_executed",
            symbol=receipt["symbol"],
            caller_rva=receipt.get("caller_rva"),
            milestone="draw_executed",
            draw={
                "symbol": draw.get("symbol"),
                "invocation_id": draw.get("invocation_id"),
                "caller_rva": draw.get("caller_rva"),
                "pid": draw.get("pid"),
                "thread": draw.get("thread"),
                "effective_count": draw.get("effective_count"),
            },
            draw_receipt={
                "effective_count": receipt.get("effective_count"),
                "mode": receipt.get("mode"),
                "non_clear": receipt.get("non_clear"),
                "pixels_size": receipt.get("pixels_size"),
                "pixels_sha256": receipt.get("pixels_sha256"),
            },
            next_blocker=next_blocker,
            next_step="continue",
        )

    if kind == "missing":
        return _result(root, diag, "unavailable", "missing_evidence",
                       reason="metadata/init/stop are absent", next_step="stop")
    if kind == "incomplete":
        if symbol and caller_rva is not None and _provenance_ok(diag):
            blocker = _terminal_blocker(root, diag, meta, symbol, caller_rva)
            if receipt_exists:
                blocker["draw_receipt_error"] = receipt_error
            return blocker
        return _result(root, diag, "unavailable", "incomplete_run",
                       reason="diagnostic identity is incomplete", next_step="stop")
    if kind == "error":
        return _result(root, diag, "unavailable", "incomplete_run",
                       reason="diagnostic identity is incomplete", next_step="stop")
    if kind in ("timeout", "crash"):
        return _result(
            root,
            diag,
            "needs_evidence",
            "attribution_ambiguous",
            symbol=symbol,
            caller_rva=None if caller_rva is None else f"0x{caller_rva:x}",
            reason=f"{kind} is not attributed to a renderer operation",
            next_step="ghidra_research",
            draw_receipt_error=receipt_error if receipt_exists else None,
        )
    if kind in ("blocked_at", "gl_diagnostic", "unsupported"):
        blocker = _terminal_blocker(root, diag, meta, symbol, caller_rva)
        if receipt_exists:
            blocker["draw_receipt_error"] = receipt_error
        return blocker
    if kind == "draw_reached":
        draw_symbol = _draw_symbol(diag, draw)
        if draw_symbol is None:
            return _result(
                root,
                diag,
                "needs_evidence",
                "draw_symbol_unknown",
                reason="the draw symbol is not one of the recorded draw entries",
                draw_receipt_error=receipt_error if receipt_exists else None,
                next_step="ghidra_research",
            )
        if receipt_exists:
            return _result(
                root,
                diag,
                "needs_evidence",
                "invalid_draw_receipt",
                symbol=draw_symbol,
                caller_rva=draw.get("caller_rva"),
                draw_receipt_error=receipt_error,
                reason="a draw receipt is present but does not validate",
                next_step="investigate",
            )
        count = draw.get("effective_count")
        if type(count) is int and count <= 2:
            return _result(
                root,
                diag,
                "needs_evidence",
                "draw_nonvisible",
                symbol=draw_symbol,
                caller_rva=draw.get("caller_rva"),
                reason="the selected draw has no triangle-strip primitives",
                next_step="investigate",
            )
        return _result(
            root,
            diag,
            "needs_evidence",
            "draw_packet_missing",
            symbol=draw_symbol,
            caller_rva=draw.get("caller_rva"),
            reason="the draw was reached but its packet is not captured",
            next_step="capture_original",
        )
    if kind == "clean_exit":
        if receipt_exists:
            return _result(
                root,
                diag,
                "needs_evidence",
                "invalid_draw_receipt",
                draw_receipt_error=receipt_error,
                reason="a draw receipt is present but does not validate",
                next_step="investigate",
            )
        return _result(
            root,
            diag,
            "needs_evidence",
            "no_rendering_milestone",
            reason="the process exited without a qualified draw milestone",
            next_step="investigate",
        )
    return _result(
        root,
        diag,
        "unavailable",
        "unclassified",
        reason=f"triage kind {kind!r} has no safe action",
        next_step="stop",
    )
