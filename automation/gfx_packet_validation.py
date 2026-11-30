"""Independent validation of draw-packet evidence against the original capture.

This is the surviving scientific half of the retired v2 draw-acceptance
checker. It verifies that a candidate packet's field claims are bound to
original observations and to a structurally valid selected-draw capture. It
does not build candidates, select captures, accept campaigns, promote contracts
or qualify renderer behavior.

The selected-draw capture validation is scoped to caller ``0xedfcd1`` and its
established draw contract. It does not independently qualify arbitrary EU4
draws, and a passing packet validation does not promote a packet to qualified
renderer behavior.

``validate_capture()`` returns the original-observation context. Static
evidence (``static_table`` and ``static_reconstruction``) additionally needs
trusted inputs that the capture reader does not supply: a caller must set
``ctx["manifest_members"]`` (repo-relative path to pinned SHA-256) and
``ctx["target_metadata"]`` (the pinned executable identity from the protected
verification manifest) before calling ``validate_packet()``.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

import eu4_gfx_draw_packet as trusted_packet  # noqa: E402
import eu4_gfx_op_capture as trusted_capture  # noqa: E402
from automation.gfx_evidence_policy import evidence_relevant  # noqa: E402

CALLER_RVA = 0xEDFCD1
CAPTURE_MASTER_SIZE = 0x171


def emit(verdict: str, diagnostics: str, **extra: object) -> dict:
    value = {"verdict": verdict, "diagnostics": diagnostics}
    value.update(extra)
    return value


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _diagnostic(**value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _selected_draw(artifact: trusted_capture.CaptureArtifact):
    draws = [record for record in artifact.operations if record.symbol == "_GfxDraw"]
    qualifying = [record for record in draws if record.meta.get("qualified") is True]
    return draws, qualifying


def validate_capture(
    capture_dir: Path, candidate_sha: str, request: dict
) -> tuple[dict | None, dict | None]:
    try:
        artifact = trusted_capture.load_capture(capture_dir, require_events=False)
    except trusted_capture.CaptureIncomplete as exc:
        return None, emit("unavailable", _diagnostic(reason=exc.reason, detail=exc.detail))
    summary = artifact.op_summary
    if summary.get("stop_policy") != "target_draw" or summary.get("retention") != "state":
        return None, emit("fail", "capture is not a target-draw state capture")
    if int(summary.get("target_draw_caller", 0)) != CALLER_RVA:
        return None, emit("fail", "capture target caller is not 0xedfcd1")
    if summary.get("target_draw_qualified") is not True:
        draws, qualifying = _selected_draw(artifact)
        return None, emit(
            "inconclusive",
            _diagnostic(
                reason="draw_not_qualified",
                observed=summary.get("draw_observed", len(draws)),
                at_caller=summary.get("draw_at_caller", 0),
                modes=summary.get("draw_modes", []),
                counts=summary.get("draw_counts", {}),
            ),
        )
    draws, qualifying = _selected_draw(artifact)
    if len(qualifying) != 1:
        return None, emit("fail", "capture does not contain exactly one qualifying draw")
    target = qualifying[0]
    if target.call_id != summary.get("target_draw_call_id"):
        return None, emit("fail", "capture target call id disagrees with the summary")
    if target.payload_bytes is None or target.payload_size != CAPTURE_MASTER_SIZE:
        return None, emit("fail", "qualifying draw has no 0x171-byte master payload")
    try:
        master = trusted_packet.parse_master(target.payload_bytes)
    except trusted_packet.PacketError as exc:
        return None, emit("fail", f"draw master payload invalid: {exc}")
    raw_count = target.meta.get("raw_count")
    expected_effective = (
        raw_count if isinstance(raw_count, int) and raw_count > 0
        else master["effective_count"]
    )
    if type(raw_count) is not int or target.meta.get("effective_count") != expected_effective:
        return None, emit("fail", "capture effective-count metadata disagrees with the draw rule")
    if target.caller_rva != CALLER_RVA or master["mode"] != 5 \
            or master["shader"] == 0 or expected_effective < 3:
        return None, emit("fail", "capture draw does not satisfy Decision 0003")
    if str(request.get("library_sha256") or "") != candidate_sha:
        return None, emit("inconclusive", _diagnostic(reason="stale_capture_build"))
    return {
        "artifact": artifact,
        "target": target,
        "master": master,
        "raw_count": raw_count,
        "effective_count": expected_effective,
        "request": request,
    }, None


def _resolve_payload(path_text: str, bases: list[Path]) -> Path | None:
    candidate = Path(path_text)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None
    for base in bases:
        path = (base / candidate).resolve()
        if path.is_file() and _under(path, base):
            return path
    return None


def _evidence_bytes(
    evidence: list, ctx: dict, packet_dir: Path
) -> tuple[list[Path], str | None]:
    artifact = ctx["artifact"]
    target = ctx["target"]
    capture_dir = artifact.root
    payloads: list[Path] = []
    target_payload = target.payload_bytes
    resolved = ctx.setdefault("evidence_paths", {})
    for item in evidence:
        if not isinstance(item, dict):
            return [], "evidence entry is not an object"
        kind = item.get("type")
        if kind == "draw_snapshot":
            if item.get("call_id") != target.call_id:
                return [], "draw snapshot evidence is not the selected draw"
            if target_payload is None:
                return [], "selected draw has no captured master payload"
            offset = item.get("offset", 0)
            length = item.get("length", len(target_payload))
            if type(offset) is not int or type(length) is not int \
                    or offset < 0 or length < 0:
                return [], "draw snapshot offset/length is invalid"
            if offset + length > len(target_payload):
                return [], "draw snapshot slice is outside the selected draw payload"
            payload = _resolve_payload(str(item.get("payload", "")), [capture_dir, packet_dir])
            if payload is None:
                return [], "draw snapshot payload is missing"
            data = payload.read_bytes()
            if hashlib.sha256(data).hexdigest() != item.get("sha256") \
                    or len(data) != item.get("size"):
                return [], "draw snapshot hash/size mismatch"
            if data != target_payload[offset:offset + length]:
                return [], "draw snapshot bytes differ from the selected draw record"
            resolved[str(item.get("payload"))] = payload
            payloads.append(payload)
        elif kind == "resource_observation":
            call_id = item.get("call_id")
            record = next((row for row in artifact.operations if row.call_id == call_id), None)
            if record is None:
                return [], "resource observation call is not in the capture"
            if record.symbol != item.get("symbol") or record.resource_id != item.get("resource_id"):
                return [], "resource observation identity mismatch"
            if not record.fields_ok:
                return [], "resource observation is not structurally valid"
            if record.payload_bytes is None:
                return [], "resource observation has no original payload"
            payload = _resolve_payload(str(item.get("payload", "")), [capture_dir, packet_dir])
            if payload is None:
                return [], "resource observation payload is missing"
            data = payload.read_bytes()
            if hashlib.sha256(data).hexdigest() != item.get("sha256") \
                    or len(data) != item.get("size"):
                return [], "resource observation payload hash/size mismatch"
            if data != record.payload_bytes:
                return [], "resource observation payload differs from the original operation"
            resolved[str(item.get("payload"))] = payload
            payloads.append(payload)
        elif kind == "draw_record":
            record = next(
                (row for row in artifact.operations
                 if row.call_id == item.get("call_id")),
                None,
            )
            if record is None or record.symbol != "_GfxDraw":
                return [], "draw record evidence is not the selected draw"
            if item.get("call_id") != target.call_id:
                return [], "draw record evidence is not the selected draw"
            if item.get("caller_rva") is not None \
                    and int(item["caller_rva"]) != int(record.caller_rva):
                return [], "draw record caller differs from the capture"
            if item.get("thread_id") is not None \
                    and int(item["thread_id"]) != int(record.thread_id):
                return [], "draw record thread differs from the capture"
            if item.get("completion_seq") is not None \
                    and int(item["completion_seq"]) != int(record.completion_seq):
                return [], "draw record completion order differs from the capture"
        elif kind == "primitive_set":
            record = next(
                (row for row in artifact.operations
                 if row.call_id == item.get("call_id")),
                None,
            )
            if record is None or record.symbol != "_GfxSetPrimitiveType":
                return [], "primitive evidence is not a _GfxSetPrimitiveType record"
            if record.call_id >= target.call_id:
                return [], "primitive evidence does not precede the draw"
            observed = record.meta.get("primitive_enum")
            if type(observed) is int and observed != item.get("primitive_enum"):
                return [], "primitive enum differs from the original record"
        elif kind == "static_table":
            rel = item.get("path")
            if not isinstance(rel, str) or not rel:
                return [], "static table evidence has no path"
            candidate = Path(rel)
            if candidate.is_absolute() or ".." in candidate.parts:
                return [], "static table evidence path is invalid"
            path = (ROOT / candidate).resolve()
            try:
                path.relative_to(ROOT.resolve())
            except ValueError:
                return [], "static table evidence path escapes the repository"
            if not path.is_file():
                return [], "static table evidence file is missing"
            expected = ctx.get("manifest_members", {}).get(candidate.as_posix())
            if expected is None:
                return [], "static table evidence is not in the pinned manifest"
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                return [], "static table evidence differs from the manifest"
            ctx.setdefault("frozen_evidence", {})[candidate.as_posix()] = path
        elif kind == "static_reconstruction":
            error = verify_static_span(
                item,
                repo=ROOT,
                target_metadata=ctx.get("target_metadata") or {},
                manifest_members=ctx.get("manifest_members") or {},
            )
            if error:
                return [], error
        elif kind == "unresolved":
            continue
        else:
            return [], f"unsupported evidence type: {kind}"
    return payloads, None


def _effective_buffer(artifact, resource_id: str, draw_call_id: int) -> bytes | None:
    data: bytes | None = None
    for record in artifact.operations:
        if record.call_id >= draw_call_id or record.resource_id != resource_id:
            continue
        if record.symbol == "_GfxCreateVertexBuffer":
            data = record.payload_bytes if record.contents_known else None
        elif record.symbol == "_GfxUpdateVertexBuffer":
            payload = record.payload_bytes
            if payload is None:
                data = None
                continue
            if record.meta.get("partial") == 1:
                offset = record.meta.get("offset")
                if data is None or type(offset) is not int or offset < 0:
                    data = None
                else:
                    data = data[:offset] + payload + data[offset + len(payload):]
            else:
                data = payload
    return data


def _create_for_header(artifact, header: int, draw_call_id: int):
    found = None
    for record in artifact.operations:
        if record.call_id >= draw_call_id:
            continue
        if record.symbol != "_GfxCreateVertexBuffer":
            continue
        if record.meta.get("header") == header:
            found = record
    return found


def _validate_vertex_contents(value: dict, ctx: dict, packet_dir: Path) -> str | None:
    buffers = value.get("buffers")
    if not isinstance(buffers, list) or not buffers:
        return "vertex_buffer_contents has no buffers"
    master = ctx["master"]
    master_slots = {item["slot"]: item for item in master["vertex_buffers"]}
    bound_evidence = {
        entry.get("resource_id")
        for entry in (ctx.get("field_evidence") or [])
        if isinstance(entry, dict)
        and entry.get("type") == "resource_observation"
        and entry.get("symbol") in (
            "_GfxCreateVertexBuffer", "_GfxUpdateVertexBuffer"
        )
        and type(entry.get("call_id")) is int
        and entry["call_id"] < ctx["target"].call_id
    }
    seen = set()
    for item in buffers:
        if not isinstance(item, dict):
            return "vertex buffer entry is not an object"
        slot = item.get("slot")
        resource_id = item.get("resource_id")
        if type(slot) is not int or slot < 0 or slot > 3 or slot in seen:
            return "vertex buffer slot is invalid or duplicated"
        seen.add(slot)
        if not isinstance(resource_id, str) or not resource_id:
            return "vertex buffer resource_id is missing"
        master_slot = master_slots.get(slot)
        if master_slot is None:
            return f"slot {slot} is not bound in the draw master"
        create = _create_for_header(ctx["artifact"], master_slot["header"], ctx["target"].call_id)
        if create is None or not create.resource_id:
            return f"slot {slot} header has no preceding create record"
        if resource_id != create.resource_id:
            return f"slot {slot} resource_id differs from the header's create record"
        if resource_id not in bound_evidence:
            return f"slot {slot} evidence is not bound to resource {resource_id}"
        resource_call_id = item.get("resource_call_id", item.get("first_call_id"))
        if resource_call_id is not None and resource_call_id != create.call_id:
            return f"slot {slot} resource call id differs from the create record"
        stride = item.get("stride")
        offset = item.get("offset")
        count = item.get("count")
        if type(stride) is not int or type(offset) is not int or type(count) is not int:
            return f"slot {slot} stride/offset/count is not an integer"
        if stride != master_slot["stride"] or offset != master_slot["offset"]:
            return f"slot {slot} stride/offset differs from the draw master"
        if slot == 0 and count != ctx["effective_count"]:
            return "slot 0 count differs from the effective draw count"
        size = item.get("contents_size")
        sha = item.get("contents_sha256")
        sidecar = item.get("sidecar")
        method = item.get("method")
        if type(size) is not int or size <= 0 or not isinstance(sha, str) \
                or len(sha) != 64 or not isinstance(sidecar, str):
            return f"slot {slot} contents metadata is incomplete"
        path = _resolve_payload(sidecar, [packet_dir])
        if path is None:
            return f"slot {slot} sidecar is missing from the packet"
        data = path.read_bytes()
        if len(data) != size or _sha(path) != sha:
            return f"slot {slot} sidecar hash/size mismatch"
        if size < offset + count * stride:
            return f"slot {slot} contents do not cover the bound range"
        if method != "resource_lifecycle":
            return f"slot {slot} uses unsupported contents method {method!r}"
        expected = _effective_buffer(ctx["artifact"], resource_id, ctx["target"].call_id)
        if expected is None or expected != data:
            return f"slot {slot} resource bytes do not match the capture lifecycle"
    if 0 not in seen:
        return "slot 0 vertex contents are required"
    return None


def _validate_matrix(value: dict, ctx: dict, packet_dir: Path) -> str | None:
    if value.get("method") != "resource_observation":
        return "matrix_constant must use a resource_observation"
    if value.get("slot") != 0 or value.get("size") != 64:
        return "matrix_constant must be slot 0 and 64 bytes"
    hex_text = value.get("hex")
    sha = value.get("sha256")
    sidecar = value.get("sidecar")
    if not isinstance(hex_text, str) or len(hex_text) != 128 or not isinstance(sha, str):
        return "matrix_constant hex/hash is incomplete"
    try:
        raw = bytes.fromhex(hex_text)
    except ValueError:
        return "matrix_constant hex is invalid"
    if len(raw) != 64 or hashlib.sha256(raw).hexdigest() != sha:
        return "matrix_constant bytes do not match the declared hash"
    path = _resolve_payload(str(sidecar or ""), [packet_dir])
    if path is None or path.read_bytes() != raw:
        return "matrix_constant sidecar is missing or differs"
    constants = [item for item in ctx["master"]["constants"] if item.get("slot") == 0]
    if not constants or int(constants[0].get("vec4_count", 0)) < 4:
        return "draw master has no 64-byte constant slot 0"
    record = next(
        (row for row in ctx["artifact"].operations
         if row.call_id == value.get("last_call_id")),
        None,
    )
    if record is None or record.symbol != "_GfxSetConstantBuffer":
        return "matrix_constant has no original constant-buffer record"
    if not record.fields_ok or not record.contents_known \
            or record.call_id >= ctx["target"].call_id:
        return "matrix_constant record is not a usable preceding observation"
    if record.meta.get("slot") != 0:
        return "matrix_constant record is not slot 0"
    if record.meta.get("header") != constants[0].get("pointer"):
        return "matrix_constant record header differs from the draw master"
    if ctx["target"].meta.get("constant_slot0_match") is not True:
        return "draw did not cross-check constant slot 0 at draw time"
    if ctx["target"].meta.get("constant_slot0_call_id") != record.call_id:
        return "matrix_constant record is not the draw-time-matched call"
    if record.payload_bytes is None or len(record.payload_bytes) < 64 \
            or record.payload_bytes[:64] != raw:
        return "matrix_constant bytes differ from the original constant record"
    return None


def _validate_bindings(value: dict, ctx: dict) -> str | None:
    slots = value.get("slots")
    if not isinstance(slots, list):
        return "vertex_buffer_bindings has no slots"
    master_slots = {item["slot"]: item for item in ctx["master"]["vertex_buffers"]}
    claimed = {}
    for item in slots:
        if not isinstance(item, dict):
            return "vertex_buffer_bindings slot is not an object"
        slot = item.get("slot")
        if type(slot) is not int or slot < 0 or slot > 3 or slot in claimed:
            return "vertex_buffer_bindings slot is invalid or duplicated"
        master_slot = master_slots.get(slot)
        if master_slot is None:
            return f"vertex_buffer_bindings slot {slot} is not bound in the draw master"
        create = _create_for_header(ctx["artifact"], master_slot["header"], ctx["target"].call_id)
        if create is None or not create.resource_id:
            return f"vertex_buffer_bindings slot {slot} header has no create record"
        if item.get("resource_id") != create.resource_id:
            return f"vertex_buffer_bindings slot {slot} resource_id differs from its header"
        if item.get("resource_call_id") != create.call_id:
            return f"vertex_buffer_bindings slot {slot} resource_call_id differs from its header"
        if item.get("stride") != master_slot["stride"] or item.get("offset") != master_slot["offset"]:
            return f"vertex_buffer_bindings slot {slot} differs from the draw master"
        if slot == 0 and item.get("count") != ctx["effective_count"]:
            return "vertex_buffer_bindings slot 0 count differs from the effective count"
        claimed[slot] = item
    if 0 not in claimed:
        return "vertex_buffer_bindings slot 0 is missing"
    for slot in master_slots:
        if slot not in claimed:
            return f"vertex_buffer_bindings omits bound slot {slot}"
    return None


def _validate_draw_invocation(value: dict, ctx: dict) -> str | None:
    target = ctx["target"]
    master = ctx["master"]
    if value.get("call_id") != target.call_id:
        return "draw_invocation call id differs from the selected draw"
    caller = value.get("caller_rva")
    if isinstance(caller, str):
        try:
            caller = int(caller, 0)
        except ValueError:
            return "draw_invocation caller is not an RVA"
    if caller != CALLER_RVA:
        return "draw_invocation caller differs from 0xedfcd1"
    if value.get("mode") != 5 or master.get("mode") != 5:
        return "draw_invocation mode is not GL_TRIANGLE_STRIP"
    if value.get("effective_count") != ctx["effective_count"]:
        return "draw_invocation effective count differs from the capture"
    expected_sha = master.get("sha256")
    if value.get("master_sha256") not in (None, expected_sha):
        return "draw_invocation master hash differs from the capture"
    if value.get("thread_id") is not None and int(value["thread_id"]) != int(target.thread_id):
        return "draw_invocation thread differs from the capture"
    if value.get("completion_seq") is not None \
            and int(value["completion_seq"]) != int(target.completion_seq):
        return "draw_invocation completion order differs from the capture"
    return None


def _validate_primitive_semantics(value: dict, ctx: dict) -> str | None:
    engine = value.get("engine_enum")
    if type(engine) is not int or engine < 0:
        return "primitive_semantics engine enum is not an integer"
    if value.get("gl_mode") != 5 or value.get("draw_mode", 5) != 5:
        return "primitive_semantics does not resolve to GL_TRIANGLE_STRIP"
    call_id = value.get("primitive_call_id", value.get("call_id"))
    record = next(
        (row for row in ctx["artifact"].operations
         if row.call_id == call_id and row.symbol == "_GfxSetPrimitiveType"),
        None,
    )
    if record is None:
        return "primitive_semantics has no preceding _GfxSetPrimitiveType record"
    if record.call_id >= ctx["target"].call_id:
        return "primitive_semantics record does not precede the draw"
    observed = record.meta.get("primitive_enum")
    if type(observed) is int and observed != engine:
        return "primitive_semantics enum differs from the original record"
    table_path = value.get("table_path") or "analysis/qualification/v0/primitive-table.evidence.json"
    table = ctx.get("frozen_evidence", {}).get(table_path)
    if table is None:
        return "primitive_semantics static table is not in the pinned manifest"
    try:
        payload = json.loads(Path(table).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return f"primitive_semantics static table is unreadable: {exc}"
    mapping = (payload.get("output") or {}).get("mapping") or {}
    expected = mapping.get(str(engine))
    if expected != 5:
        return "primitive_semantics static table does not map the enum to GL mode 5"
    return None


def _validate_viewport(value: dict, ctx: dict) -> str | None:
    master = ctx["master"]
    if value.get("words") != master.get("viewport_words"):
        return "viewport words differ from the draw master"
    if value.get("gl_viewport") != master.get("gl_viewport"):
        return "viewport GL rectangle differs from the draw master"
    return None


def _validate_render_target(value: dict, ctx: dict) -> str | None:
    master = ctx["master"]
    observed = value.get("observed")
    if not isinstance(observed, dict):
        return "render_target has no observed properties"
    if observed.get("master_render_target") != master.get("render_target"):
        return "render_target observed target differs from the draw master"
    if observed.get("window") != master.get("window"):
        return "render_target window differs from the draw master"
    if master.get("render_target") == 0 \
            and observed.get("kind") != "default_backbuffer":
        return "render_target does not identify the default backbuffer"
    assumptions = value.get("assumptions")
    if not isinstance(assumptions, list) or not assumptions:
        return "render_target has no declared replay assumptions"
    properties = {
        item.get("property")
        for item in assumptions
        if isinstance(item, dict)
    }
    for required in ("format", "initial_contents"):
        if required not in properties:
            return f"render_target is missing the {required} replay assumption"
    return None


BASE_VALIDATORS = {
    "draw_invocation": _validate_draw_invocation,
    "primitive_semantics": _validate_primitive_semantics,
    "viewport": _validate_viewport,
    "render_target": _validate_render_target,
    "vertex_buffer_bindings": _validate_bindings,
    "vertex_buffer_contents": lambda value, ctx: _validate_vertex_contents(
        value, ctx, ctx["packet_dir"]
    ),
    "matrix_constant": lambda value, ctx: _validate_matrix(
        value, ctx, ctx["packet_dir"]
    ),
}


def validate_packet(
    packet: dict, packet_dir: Path, ctx: dict, config: dict
) -> tuple[dict | None, str | None]:
    if packet.get("schema") != trusted_packet.SCHEMA:
        return None, "packet schema mismatch"
    target = packet.get("target")
    target_call = None
    if isinstance(target, dict):
        target_call = target.get("call_id")
        if target_call is None and isinstance(target.get("invocation"), dict):
            target_call = target["invocation"].get("call_id")
    if not isinstance(target, dict) or target_call != ctx["target"].call_id:
        return None, "packet target call_id differs from the capture"
    if target.get("caller_rva") != "0xedfcd1":
        return None, "packet target caller differs from 0xedfcd1"
    if target.get("effective_count") != ctx["effective_count"] or target.get("mode") != 5:
        return None, "packet target draw parameters differ from the capture"
    provenance = packet.get("provenance") or {}
    for key, value in (
        ("session", ctx["artifact"].session),
        ("pid", ctx["artifact"].pid),
        ("executable_sha256", ctx["artifact"].executable_sha256),
        ("image_base", f"0x{ctx['artifact'].image_base:x}"),
    ):
        if provenance.get(key) != value:
            return None, f"packet provenance {key} differs from the capture"
    inputs = packet.get("inputs")
    if not isinstance(inputs, dict):
        return None, "packet inputs are missing"
    required = [str(item) for item in config["required_inputs"]]
    ctx["packet_dir"] = Path(packet_dir)
    ctx.setdefault("evidence_paths", {})
    states: dict[str, str] = {}
    established: list[str] = []
    missing: list[str] = []
    provisional: list[str] = []
    invalid: list[str] = []
    for name in required:
        item = inputs.get(name)
        if not isinstance(item, dict) or item.get("status") != "established":
            states[name] = "missing"
            missing.append(name)
            continue
        value = item.get("value")
        if not isinstance(value, dict):
            return None, f"{name} has no value"
        evidence = item.get("evidence") or []
        relevant, basis = evidence_relevant(name, evidence, ctx)
        if not relevant:
            return None, f"{name}: established without field-relevant evidence: {basis}"
        _, error = _evidence_bytes(evidence, ctx, packet_dir)
        if error:
            return None, f"{name}: {error}"
        validator = BASE_VALIDATORS.get(name)
        if validator is None:
            states[name] = "provisional"
            provisional.append(name)
            continue
        ctx["field_evidence"] = evidence
        try:
            error = validator(value, ctx)
        except Exception as exc:
            return None, f"{name}: validator_error: {exc}"
        if error:
            return None, f"{name}: {error}"
        states[name] = "validated"
        established.append(name)
    bindings_item = inputs.get("vertex_buffer_bindings") or {}
    contents_item = inputs.get("vertex_buffer_contents") or {}
    if bindings_item.get("status") == "established" \
            and contents_item.get("status") == "established":
        binding_slots = {
            item.get("slot"): item
            for item in (bindings_item.get("value") or {}).get("slots", [])
            if isinstance(item, dict)
        }
        content_slots = {
            item.get("slot"): item
            for item in (contents_item.get("value") or {}).get("buffers", [])
            if isinstance(item, dict)
        }
        if set(binding_slots) != set(content_slots):
            return None, "vertex buffer bindings and contents cover different slots"
        for slot, binding in binding_slots.items():
            content = content_slots[slot]
            if binding.get("resource_id") != content.get("resource_id"):
                return None, f"slot {slot} binding and contents resource ids differ"
            if content.get("resource_call_id", content.get("first_call_id")) \
                    != binding.get("resource_call_id"):
                return None, f"slot {slot} binding and contents creation calls differ"
    if packet.get("packet_ready") is True and (missing or provisional):
        return None, "packet_ready=true while required inputs remain unresolved"
    if config.get("require_packet_ready") and not missing and not provisional \
            and packet.get("packet_ready") is not True:
        return None, "packet_ready must be true when every required input is validated"
    return {
        "established": established,
        "missing": missing,
        "provisional": provisional,
        "invalid": invalid,
        "states": states,
    }, None


def _rva_value(text: object) -> int | None:
    if type(text) is int:
        return text if text > 0 else None
    if isinstance(text, str):
        try:
            value = int(text, 0)
        except ValueError:
            return None
        return value if value > 0 else None
    return None


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _pinned_executable(target_metadata: dict) -> tuple[Path | None, str | None]:
    metadata = target_metadata or {}
    path_text = metadata.get("default_executable")
    expected = metadata.get("sha256")
    if not path_text or not isinstance(expected, str):
        return None, "target metadata lacks a pinned executable identity"
    path = Path(str(path_text))
    if not path.is_file():
        return None, "pinned executable is not available for static verification"
    if _sha256_file(path) != expected:
        return None, "pinned executable hash does not match target metadata"
    return path, None


def verify_static_span(
    span: dict,
    *,
    repo: Path,
    target_metadata: dict,
    manifest_members: dict[str, str],
) -> str | None:
    """Verify an instruction span against the pinned executable.

    A candidate-authored span plus its own hash is not evidence. The executable
    identity, RVA and bytes are all checked. When a frozen span file is named,
    its entry must agree as well.
    """
    if not isinstance(span, dict):
        return "static evidence is not an object"
    executable_sha = span.get("executable_sha256")
    expected_sha = (target_metadata or {}).get("sha256")
    if not isinstance(executable_sha, str) or executable_sha != expected_sha:
        return "static evidence executable identity differs from the pinned target"
    rva = _rva_value(span.get("rva", span.get("entry_rva")))
    if rva is None:
        return "static evidence has no valid RVA"
    hex_text = span.get("instruction_span")
    if not isinstance(hex_text, str):
        return "static evidence has no instruction span"
    try:
        raw = bytes.fromhex(hex_text)
    except ValueError:
        return "static evidence span is not hex"
    if not raw:
        return "static evidence span is empty"
    digest = span.get("span_sha256")
    if not isinstance(digest, str) or hashlib.sha256(raw).hexdigest() != digest:
        return "static evidence span hash does not match its bytes"

    path, error = _pinned_executable(target_metadata)
    if error:
        return error
    try:
        from automation.macho_map import read_rva

        actual = read_rva(path, rva, len(raw))
    except (OSError, ValueError) as exc:
        return f"static evidence cannot be read from the pinned executable: {exc}"
    if actual != raw:
        return "static evidence span differs from the pinned executable"

    frozen_path = span.get("frozen_path")
    if frozen_path:
        candidate = Path(str(frozen_path))
        if candidate.is_absolute() or ".." in candidate.parts:
            return "static evidence frozen path is invalid"
        resolved = (repo / candidate).resolve()
        try:
            resolved.relative_to(repo.resolve())
        except ValueError:
            return "static evidence frozen path escapes the repository"
        if not resolved.is_file():
            return "static evidence frozen span file is missing"
        expected = manifest_members.get(candidate.as_posix())
        if expected is not None and _sha256_file(resolved) != expected:
            return "static evidence frozen span file differs from the manifest"
        try:
            payload = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            return f"static evidence frozen span file is unreadable: {exc}"
        entries = payload.get("spans") if isinstance(payload, dict) else None
        match = None
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if _rva_value(entry.get("rva")) == rva:
                    match = entry
                    break
        if match is None:
            return "static evidence RVA is not in the frozen span file"
        if match.get("span_sha256") != digest:
            return "static evidence frozen span digest differs"
    return None
