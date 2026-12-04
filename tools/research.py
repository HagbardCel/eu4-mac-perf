"""On-demand static research over the pinned EU4 Ghidra project.

Ghidra is the reverse-engineering database. This module owns project admission,
bounded invocation, identity verification, operation validation and result paging.
Public addresses are RVAs into the pinned executable; decompiled text and types
are Ghidra hypotheses.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

from tools import evidence, process

MAX_OFFSET, MAX_ROWS, MAX_TEXT_CHARS = 2**31 - 1, 256, 16_384
MAX_RESPONSE_BYTES, COLLECTION_LIMIT, DECOMPILE_LIMIT = 256 * 1024, 100, 8_000
MAX_EMULATION_BYTES = 8 * 1024 * 1024
PAGE_FIELDS = {"resolve": "matches", "decompile": "pseudocode",
               "disassemble": "instructions", "callers": "functions",
               "callees": "functions", "xrefs": "references", "pcode": "pcode"}
ADDRESS_OPS = ("address", "xrefs", "pcode")
OPERATIONS = tuple(PAGE_FIELDS) + ("function", "address")
INCOMING = {"present", "absent", "ambiguous", "unmapped", "unavailable", "timeout"}
TARGET_PATH = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
SCRIPT_DIR = Path(__file__).resolve().parent / "ghidra"
SCRIPT = "QueryProgram.java"
EMULATION_SCRIPT = "EmulateFunction.java"
EMULATION_REGISTERS = frozenset({
    "RAX", "RBX", "RCX", "RDX", "RSI", "RDI", "RBP",
    "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15"})
EMULATION_KEYS = frozenset({
    "entry_rva", "end_rva", "max_steps", "registers", "regions", "scope",
    "return_rva"})
_RVA = re.compile(r"0[xX][0-9a-fA-F]+")
_MAX_ADDRESS = 0x7FFF_FFFF_FFFF_FFFF


class ResearchError(RuntimeError):
    """A query prerequisite is missing or invalid."""


def load_target() -> dict:
    return json.loads(TARGET_PATH.read_text(encoding="utf-8"))


def _normalize(query: str, image_base: int) -> tuple[str, str]:
    text = str(query).strip()
    if not text:
        raise ResearchError("empty query")
    if text.lower().startswith("0x"):
        if not _RVA.fullmatch(text):
            raise ResearchError("RVA must be a 0x-prefixed hexadecimal string")
        value = int(text, 16)
        if value + image_base > _MAX_ADDRESS:
            raise ResearchError(f"RVA {text} exceeds the addressable static range")
        return "rva", f"0x{value:x}"
    if "\x00" in text:
        raise ResearchError("symbol name contains NUL")
    return "name", text


def _name(metadata: dict, key: str) -> str:
    value = metadata.get(key)
    if (not isinstance(value, str) or not value.strip() or value.startswith("-")
            or "/" in value or "\\" in value or "\x00" in value):
        raise ResearchError(f"invalid Ghidra {key}: {value!r}")
    return value


def _load_project(path: Path, target: dict) -> dict:
    if not path.is_file():
        raise ResearchError(f"missing Ghidra project metadata: {path}")
    metadata_bytes = path.read_bytes()
    try:
        metadata = json.loads(metadata_bytes)
    except ValueError as exc:
        raise ResearchError(f"malformed Ghidra project metadata: {path}") from exc
    if not isinstance(metadata, dict):
        raise ResearchError("Ghidra project metadata must be an object")
    image_base = metadata.get("image_base")
    if (isinstance(image_base, bool) or not isinstance(image_base, int)
            or image_base != int(target["image_base"])):
        raise ResearchError("Ghidra image base does not match the pinned target")
    project_name = _name(metadata, "project_name")
    program_name = _name(metadata, "program_name")
    project = metadata.get("project_dir")
    if not isinstance(project, str) or not project.strip():
        raise ResearchError("Ghidra project metadata missing project_dir")
    project = Path(project).expanduser()
    if not project.is_absolute():
        raise ResearchError("Ghidra project_dir must be absolute")
    project = project.resolve()
    if any(part.startswith(".") for part in project.parts):
        raise ResearchError(f"Ghidra project path has a dot component: {project}")
    if not (project / f"{project_name}.gpr").is_file():
        raise ResearchError(f"missing {project_name}.gpr in {project}")
    if not (project / f"{project_name}.rep").is_dir():
        raise ResearchError(f"missing {project_name}.rep in {project}")
    return {"dir": project, "name": project_name, "program": program_name,
            "metadata_sha256": evidence.sha256_bytes(metadata_bytes)}


def _headless() -> Path:
    install = os.environ.get("GHIDRA_INSTALL")
    path = (Path(install).expanduser().resolve() / "support/analyzeHeadless"
            if install else None)
    if path is None or not path.is_file():
        raise ResearchError("GHIDRA_INSTALL does not name an analyzeHeadless install")
    return path


def _invoke(project: dict, headless: Path, request: dict, timeout: float,
            script: str = SCRIPT,
            max_bytes: int = MAX_RESPONSE_BYTES) -> dict:
    with tempfile.TemporaryDirectory(prefix="eu4-research-") as temporary:
        folder = Path(temporary)
        ask, answer = folder / "request.json", folder / "response.json"
        ask.write_text(json.dumps(request), encoding="utf-8")
        completed = process.run([
            headless, project["dir"], project["name"], "-process",
            project["program"], "-noanalysis", "-readOnly", "-scriptPath",
            SCRIPT_DIR, "-postScript", script, ask, answer,
        ], timeout=timeout, cwd=folder)
        if completed.returncode != 0:
            tail = (completed.stderr or completed.stdout or "").strip()
            last = tail.splitlines()[-1] if tail else ""
            raise ResearchError(f"Ghidra exited with status {completed.returncode}"
                                + (f": {last[:300]}" if last else ""))
        if not answer.is_file():
            raise ResearchError("Ghidra produced no response")
        if answer.stat().st_size > max_bytes:
            raise ResearchError(
                f"Ghidra response exceeds {max_bytes} bytes; request a smaller page")
        try:
            raw = json.loads(answer.read_bytes())
        except ValueError as exc:
            raise ResearchError("malformed Ghidra response") from exc
    if not isinstance(raw, dict):
        raise ResearchError("malformed Ghidra response")
    return raw


def _verified_identity(raw: dict, target: dict, project: dict) -> dict:
    identity = {key: raw.get(key) for key in
                ("executable_sha256", "image_base", "program_name", "ghidra_version")}
    digest, base = identity["executable_sha256"], identity["image_base"]
    if not isinstance(digest, str) or digest.lower() != target["sha256"].lower():
        raise ResearchError("executable_sha256 mismatch")
    if (isinstance(base, bool) or not isinstance(base, int)
            or base != int(target["image_base"])):
        raise ResearchError("image_base mismatch")
    if identity["program_name"] != project["program"]:
        raise ResearchError("program_name mismatch")
    if not isinstance(identity["ghidra_version"], str) or not identity["ghidra_version"].strip():
        raise ResearchError("ghidra_version missing")
    return identity


def _envelope(operation: str, query: dict) -> dict:
    return {"operation": operation, "query": query, "status": "unavailable",
            "evidence_tier": "static-analysis", "identity": None, "result": None}


def _paginated(raw: dict, value, offset: int, limit: int) -> tuple[int, int] | None:
    total, returned = raw.get("total"), raw.get("returned")
    if (isinstance(total, bool) or not isinstance(total, int) or total < 0
            or isinstance(returned, bool) or not isinstance(returned, int)
            or returned < 0 or returned > limit or offset + returned > total
            or (returned == 0 and offset < total) or len(value) != returned):
        return None
    return total, returned


def _set_page(document: dict, offset: int, limit: int, total: int, returned: int) -> None:
    document.update(offset=offset, limit=limit, returned=returned, total=total,
                    next_offset=(offset + returned if offset + returned < total else None))


def _match(row) -> bool:
    return (isinstance(row, dict) and isinstance(row.get("entry_rva"), str)
            and isinstance(row.get("name"), str))


def _admit(document: dict, raw: dict, offset: int, limit: int) -> dict:
    def fail(detail: str) -> dict:
        document.update(status="unavailable", detail=detail, result=None)
        return document

    state = raw.get("status")
    if not isinstance(state, str) or state not in INCOMING:
        return fail("malformed Ghidra status")
    if state in ("timeout", "unavailable"):
        document.update(status=state, detail=raw.get("detail") or state)
        return document
    op, query = document["operation"], document["query"]
    by_rva, address_op = query["kind"] == "rva", op in ADDRESS_OPS
    result = raw.get("result")
    if op != "resolve" and state != "present":
        if state == "unmapped" and address_op:
            document["status"] = state
            return document
        count = raw.get("match_count")
        if (address_op or type(count) is not int
                or not ((state == "absent" and count == 0)
                        or (state == "ambiguous" and count > 1 and not by_rva))):
            return fail("inconsistent resolution status")
        document.update(status=state, match_count=count)
        if state == "ambiguous":
            document["detail"] = "Use resolve to enumerate matching functions."
        return document
    if not isinstance(result, dict):
        return fail("malformed Ghidra result")
    if op == "resolve":
        matches = result.get("matches")
        if not isinstance(matches, list) or not all(_match(row) for row in matches):
            return fail("malformed match result")
        bounds = _paginated(raw, matches, offset, limit)
        if bounds is None:
            return fail("malformed Ghidra pagination")
        total, returned = bounds
        expected = "absent" if total == 0 else "present" if total == 1 else "ambiguous"
        if state != expected or (by_rva and total > 1):
            return fail("inconsistent resolution status")
        if by_rva and any(row["entry_rva"] != query["value"] for row in matches):
            return fail("Ghidra match does not answer the requested RVA")
        document.update(status=state, result=result)
        _set_page(document, offset, limit, total, returned)
        return document
    field = PAGE_FIELDS.get(op)
    required = (("rva",) if address_op else ("entry_rva", "name")) + ((field,) if field else ())
    for key in required:
        expected = str if key in ("rva", "entry_rva", "name", "pseudocode") else list
        if key not in result or not isinstance(result[key], expected):
            return fail("malformed Ghidra result")
    if op == "decompile" and result.get("decompile_status") != "success":
        return fail("malformed Ghidra result")
    if by_rva and result.get("rva" if address_op else "entry_rva") != query["value"]:
        return fail("Ghidra result does not answer the requested RVA")
    if field:
        bounds = _paginated(raw, result[field], offset, limit)
        if bounds is None:
            return fail("malformed Ghidra pagination")
        total, returned = bounds
    document.update(status="present", result=result)
    if field:
        _set_page(document, offset, limit, total, returned)
    return document


def query(operation: str, target: str, *, project_metadata: Path | None = None,
          offset: int = 0, limit: int | None = None, timeout: float = 180) -> dict:
    """Answer one static query; invalid requests raise, everything else is a result."""
    if operation not in OPERATIONS:
        raise ValueError(f"unknown operation: {operation}")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise ValueError(f"offset must be an integer from 0 to {MAX_OFFSET}")
    if limit is None:
        limit = DECOMPILE_LIMIT if operation == "decompile" else COLLECTION_LIMIT
    maximum = MAX_TEXT_CHARS if operation == "decompile" else MAX_ROWS
    if isinstance(limit, bool) or not isinstance(limit, int) or not 0 < limit <= maximum:
        raise ValueError(f"limit must be from 1 to {maximum} for {operation}")
    if (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
            or not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be finite and positive")
    try:
        target_document = load_target()
        image_base = int(target_document["image_base"])
    except (OSError, KeyError, json.JSONDecodeError, TypeError, ValueError) as exc:
        document = _envelope(operation, {"kind": "raw", "value": str(target)})
        document.update(detail=str(exc))
        return document
    kind, normalized = _normalize(target, image_base)
    query_document = {"kind": kind, "value": normalized}
    if operation in ADDRESS_OPS and kind != "rva":
        raise ResearchError(f"{operation} requires an RVA")
    document = _envelope(operation, query_document)
    metadata = (Path(project_metadata).expanduser().resolve() if project_metadata
                else evidence.root() / "original" / "ghidra_project.json")
    document["project_metadata"] = str(metadata)
    request = {"op": operation, "query": query_document, "offset": offset,
               "limit": limit, "decompile_timeout": max(1, min(60, int(timeout)))}
    try:
        project = _load_project(metadata, target_document)
        document["project_metadata_sha256"] = project["metadata_sha256"]
        raw = _invoke(project, _headless(), request, timeout)
    except TimeoutError:
        document.update(status="timeout", detail=f"Ghidra exceeded {timeout}s")
        return document
    except (OSError, ValueError, ResearchError) as exc:
        document["detail"] = str(exc)
        return document
    try:
        document["identity"] = _verified_identity(raw, target_document, project)
    except ResearchError as exc:
        document.update(status="identity_mismatch",
                        detail=f"Ghidra identity does not match: {exc}")
        return document
    return _admit(document, raw, offset, limit)


def _emulation_request(request: object) -> dict:
    """Validate one bounded original-function experiment request."""
    if not isinstance(request, dict):
        raise ResearchError("emulation request must be an object")
    unknown = sorted(set(request) - EMULATION_KEYS)
    if unknown:
        raise ResearchError(f"unknown emulation request field: {unknown[0]}")
    normalized = {}
    for key in ("entry_rva", "end_rva"):
        value = request.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"0[xX][0-9a-fA-F]{1,12}", value.strip()):
            raise ResearchError(f"{key} must be a 0x-prefixed RVA")
        normalized[key] = f"0x{int(value, 16):x}"
    if int(normalized["end_rva"], 16) <= int(normalized["entry_rva"], 16):
        raise ResearchError("end_rva must follow entry_rva")
    if int(normalized["end_rva"], 16) - int(normalized["entry_rva"], 16) > 0x10000:
        raise ResearchError("the emulation window exceeds 0x10000 bytes")
    value = request.get("max_steps")
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4096:
        raise ResearchError("max_steps must be an integer from 1 to 4096")
    normalized["max_steps"] = value
    scope = request.get("scope", "instruction_window")
    if scope not in ("instruction_window", "function_invocation"):
        raise ResearchError(
            "scope must be instruction_window or function_invocation")
    normalized["scope"] = scope
    if scope == "function_invocation":
        value = request.get("return_rva")
        if (not isinstance(value, str) or
                not re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", value.strip())):
            raise ResearchError(
                "function_invocation requires a 0x-prefixed return_rva")
        return_rva = int(value, 16)
        if int(normalized["entry_rva"], 16) <= return_rva < int(normalized["end_rva"], 16):
            raise ResearchError(
                "return_rva must lie outside the instruction window")
        normalized["return_rva"] = f"0x{return_rva:x}"
    elif "return_rva" in request:
        raise ResearchError("return_rva requires function_invocation")
    registers = request.get("registers", {})
    if not isinstance(registers, dict):
        raise ResearchError("registers must be an object")
    normalized_registers = {}
    for name, value in registers.items():
        if name not in EMULATION_REGISTERS:
            raise ResearchError(f"unsupported or engine-established register {name}")
        if isinstance(value, bool):
            raise ResearchError(f"register {name} has an invalid value")
        if isinstance(value, int):
            if not 0 <= value <= 2**64 - 1:
                raise ResearchError(f"register {name} is outside the 64-bit domain")
        elif isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20}", value):
            if int(value, 0) > 2**64 - 1:
                raise ResearchError(f"register {name} is outside the 64-bit domain")
        else:
            raise ResearchError(f"register {name} has an invalid value")
        normalized_registers[name] = value
    normalized["registers"] = normalized_registers
    records = request.get("regions", [])
    if not isinstance(records, list) or len(records) > 16:
        raise ResearchError("regions must be an array of at most 16 records")
    normalized_regions = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ResearchError(f"region {index} must be an object")
        unknown = sorted(set(record) - {"address", "bytes", "size", "fill", "access"})
        if unknown:
            raise ResearchError(f"unknown region {index} field: {unknown[0]}")
        address = record.get("address")
        if (not isinstance(address, str) or
                not re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", address.strip()) or
                int(address, 16) > _MAX_ADDRESS):
            raise ResearchError(f"region {index} address is invalid")
        has_bytes = "bytes" in record
        has_size = "size" in record
        if has_bytes == has_size:
            raise ResearchError(
                f"region {index} must provide exactly one of bytes or size")
        entry = {"address": f"0x{int(address, 16):x}"}
        if has_bytes:
            if "fill" in record:
                raise ResearchError(f"region {index} cannot combine bytes and fill")
            payload = record["bytes"]
            if (not isinstance(payload, str) or not payload or
                    len(payload) % 2 != 0 or len(payload) // 2 > 0x10000 or
                    not re.fullmatch(r"[0-9a-fA-F]+", payload)):
                raise ResearchError(f"region {index} payload is invalid")
            entry["bytes"] = payload.lower()
        else:
            size = record["size"]
            if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= 0x10000:
                raise ResearchError(f"region {index} size is invalid")
            fill = record.get("fill", 0)
            if isinstance(fill, bool) or not isinstance(fill, int) or not 0 <= fill <= 255:
                raise ResearchError(f"region {index} fill is invalid")
            entry["size"] = size
            entry["fill"] = fill
        access = record.get("access")
        if access not in ("read", "read_write", "write"):
            raise ResearchError(f"region {index} access is invalid")
        entry["access"] = access
        normalized_regions.append(entry)
    normalized_regions.sort(key=lambda record: int(record["address"], 16))
    normalized["regions"] = normalized_regions
    return normalized


def _admit_emulation(raw: dict, request: dict) -> dict:
    result = raw.get("result")
    if not isinstance(result, dict):
        raise ResearchError("emulation response has no result object")
    status = result.get("status")
    if status not in ("completed", "step_limit", "unsupported", "execution_error"):
        raise ResearchError(f"emulation produced unknown status {status!r}")
    if (result.get("entry_rva") != request["entry_rva"] or
            result.get("end_rva") != request["end_rva"] or
            result.get("max_steps") != request["max_steps"]):
        raise ResearchError("emulation result does not describe the requested experiment")
    executed = result.get("executed_instructions")
    if (isinstance(executed, bool) or not isinstance(executed, int) or
            not 0 <= executed <= request["max_steps"]):
        raise ResearchError("emulation result has an invalid instruction count")
    scope = request["scope"]
    if result.get("scope") != scope:
        raise ResearchError("emulation result does not describe the requested scope")
    completion = result.get("completion")
    normal_return = result.get("normal_return")
    if not isinstance(normal_return, bool):
        raise ResearchError("emulation result does not declare its return status")
    if scope == "function_invocation":
        if (status != "completed" or completion != "function_invocation" or
                not normal_return):
            raise ResearchError(
                "the function invocation did not complete a normal return")
        image_base = raw.get("image_base")
        if isinstance(image_base, bool) or not isinstance(image_base, int):
            raise ResearchError("emulation result has no image base")
        expected_return = image_base + int(request["return_rva"], 16)
        return_pc = result.get("return_pc")
        entry_rsp = result.get("entry_rsp")
        exit_rsp = result.get("exit_rsp")
        try:
            return_ok = int(return_pc, 16) == expected_return
            stack_ok = int(exit_rsp, 16) == int(entry_rsp, 16) + 8
        except (TypeError, ValueError):
            raise ResearchError("emulation result has no return or stack observation") from None
        if not return_ok or not stack_ok:
            raise ResearchError(
                "the function invocation return PC or stack invariant does not hold")
    else:
        if completion != "instruction_window":
            raise ResearchError(
                "the result claims a function invocation outside a function experiment")
        if status == "completed" and result.get("termination") not in (
                "boundary", "return"):
            raise ResearchError(
                "the result claims completion without reaching the window boundary "
                "or a normal return")
    returned_regions = result.get("regions")
    if (not isinstance(returned_regions, list) or
            len(returned_regions) != len(request["regions"])):
        raise ResearchError("emulation result does not describe the declared regions")
    returned_by_address = {}
    for returned in returned_regions:
        if not isinstance(returned, dict):
            raise ResearchError("a returned region is not an object")
        address = returned.get("address")
        if not isinstance(address, str) or address in returned_by_address:
            raise ResearchError("a returned region has no unique address")
        returned_by_address[address] = returned
    regions = []
    for requested in sorted(request["regions"],
                            key=lambda record: int(record["address"], 16)):
        returned = returned_by_address.get(requested["address"])
        if returned is None:
            raise ResearchError("the result omits a requested region")
        requested_size = requested.get("size", len(requested.get("bytes", "")) // 2)
        if (returned.get("size") != requested_size or
                returned.get("access") != requested["access"]):
            raise ResearchError("a returned region does not match the request")
        try:
            pre = bytes.fromhex(returned["pre"])
            post = bytes.fromhex(returned["post"])
        except (KeyError, TypeError, ValueError):
            raise ResearchError("a region payload is not valid hex") from None
        if len(pre) != requested_size or len(post) != requested_size:
            raise ResearchError("a region payload is not the declared extent")
        if "bytes" in requested:
            requested_pre = bytes.fromhex(requested["bytes"])
        else:
            requested_pre = bytes([requested["fill"]]) * requested_size
        if pre != requested_pre:
            raise ResearchError(
                "the returned pre-state does not match the requested initial memory")
        regions.append({"address": requested["address"], "size": requested_size,
                        "access": requested["access"], "pre": pre.hex(),
                        "post": post.hex()})
    stack = result.get("stack")
    if not isinstance(stack, dict):
        raise ResearchError("emulation result has no stack observation")
    try:
        stack_pre = bytes.fromhex(stack["pre"])
        stack_post = bytes.fromhex(stack["post"])
    except (KeyError, TypeError, ValueError):
        raise ResearchError("the stack payload is not valid hex") from None
    if (not isinstance(stack.get("address"), str) or
            isinstance(stack.get("size"), bool) or
            not isinstance(stack.get("size"), int) or
            not 1 <= stack["size"] <= 0x20000 or
            len(stack_pre) != stack["size"] or len(stack_post) != stack["size"] or
            stack.get("access") != "read_write"):
        raise ResearchError("the stack observation is malformed")
    writable = result.get("writable_block")
    if (not isinstance(writable, dict) or not isinstance(writable.get("name"), str) or
            not isinstance(writable.get("address"), str) or
            isinstance(writable.get("size"), bool) or
            not isinstance(writable.get("size"), int) or writable["size"] <= 0):
        raise ResearchError("emulation result has no writable block identity")
    access = result.get("access")
    access_keys = ("reads", "writes", "code_reads", "code_writes",
                   "stack_reads", "stack_writes", "declared_reads",
                   "declared_writes", "undeclared", "undeclared_reads",
                   "undeclared_writes", "executable_writes")
    if (not isinstance(access, dict) or
            any(isinstance(access.get(key), bool) or
                not isinstance(access.get(key), int) or access[key] < 0
                for key in access_keys)):
        raise ResearchError("emulation result has an invalid access summary")
    if access["reads"] != (access["code_reads"] + access["stack_reads"] +
                           access["declared_reads"] + access["undeclared_reads"]):
        raise ResearchError("the read access summary does not reconcile")
    if access["writes"] != (access["code_writes"] + access["stack_writes"] +
                            access["declared_writes"] + access["undeclared_writes"]):
        raise ResearchError("the write access summary does not reconcile")
    if access["undeclared"] != (access["undeclared_reads"] +
                                access["undeclared_writes"]):
        raise ResearchError("the undeclared access summary does not reconcile")
    undeclared = result.get("undeclared", [])
    if not isinstance(undeclared, list) or len(undeclared) > access["undeclared"]:
        raise ResearchError("emulation result has an invalid undeclared-access sample")
    violations = result.get("violations", [])
    if not isinstance(violations, list) or len(violations) > 16:
        raise ResearchError("emulation result has an invalid violation sample")
    for item in violations:
        if (not isinstance(item, dict) or item.get("kind") not in ("read", "write") or
                item.get("classification") not in ("undeclared", "executable_write") or
                not isinstance(item.get("address"), str) or
                isinstance(item.get("size"), bool) or
                not isinstance(item.get("size"), int)):
            raise ResearchError("a violation record is malformed")
    if access["executable_writes"] > 0:
        raise ResearchError(
            "the function wrote executable memory, which the experiment refuses")
    if "completed" == {"step_limit": "incomplete"}.get(status, status) and (
            access["undeclared"] > 0):
        raise ResearchError(
            "a completed experiment reported undeclared memory accesses")
    registers = result.get("registers")
    initial_registers = result.get("initial_registers")
    if not isinstance(registers, dict) or not isinstance(initial_registers, dict):
        raise ResearchError("emulation result has no register observations")
    for observations in (registers, initial_registers):
        for name in ("RDI", "RSP", "RIP"):
            if not isinstance(observations.get(name), str):
                raise ResearchError(f"emulation result has no {name} observation")
    for name, requested_value in request["registers"].items():
        observed = initial_registers.get(name)
        if not isinstance(observed, str):
            raise ResearchError(f"the result omits requested initial register {name}")
        try:
            expected = (int(requested_value, 0)
                        if isinstance(requested_value, str) else int(requested_value))
            actual = int(observed, 16)
        except (TypeError, ValueError):
            raise ResearchError(f"initial register {name} is not comparable") from None
        if actual != expected:
            raise ResearchError(
                f"the observed initial register {name} does not match the request")
    supported = result.get("supported")
    if (not isinstance(supported, dict) or
            not isinstance(supported.get("registers"), list) or
            not set(request["registers"]) <= set(supported["registers"]) or
            not isinstance(supported.get("excluded_state"), list)):
        raise ResearchError("the result does not declare the supported register domain")
    tool = result.get("tool")
    if (not isinstance(tool, dict) or tool.get("name") != "ghidra-pcode-emulator" or
            not isinstance(tool.get("version"), str)):
        raise ResearchError("emulation result has no emulator identity")
    unsupported = result.get("unsupported", [])
    if not isinstance(unsupported, list):
        raise ResearchError("emulation result has an invalid unsupported list")
    return {
        "status": {"step_limit": "incomplete"}.get(status, status),
        "scope": scope,
        "completion": completion,
        "normal_return": normal_return,
        "return_pc": result.get("return_pc"),
        "entry_rsp": result.get("entry_rsp"),
        "exit_rsp": result.get("exit_rsp"),
        "supported": supported,
        "termination": result.get("termination"),
        "entry_rva": result["entry_rva"], "end_rva": result["end_rva"],
        "executed_instructions": executed,
        "max_steps": request["max_steps"],
        "writable_block": writable,
        "regions": regions,
        "stack": {"address": stack["address"], "size": stack["size"],
                  "access": "read_write", "pre": stack_pre.hex(),
                  "post": stack_post.hex()},
        "initial_registers": initial_registers,
        "registers": registers,
        "access": access,
        "undeclared": undeclared,
        "violations": violations,
        "tool": tool,
        "unsupported": unsupported,
        "detail": result.get("detail"),
    }


def emulate(request: object, *, project_metadata: Path | None = None,
            timeout: float = 180) -> dict:
    """Run one bounded emulated-original function experiment through Ghidra."""
    document = {"operation": "emulate", "evidence_tier": "emulated-original"}
    try:
        normalized = _emulation_request(request)
    except (ResearchError, ValueError) as exc:
        document.update(status="invalid", detail=str(exc))
        return document
    try:
        target_document = load_target()
        image_base = int(target_document["image_base"])
    except (OSError, KeyError, json.JSONDecodeError, TypeError, ValueError) as exc:
        document.update(status="unavailable", detail=str(exc))
        return document
    metadata = (Path(project_metadata).expanduser().resolve() if project_metadata
                else evidence.root() / "original" / "ghidra_project.json")
    document["project_metadata"] = str(metadata)
    try:
        project = _load_project(metadata, target_document)
        document["project_metadata_sha256"] = project["metadata_sha256"]
        raw = _invoke(project, _headless(), normalized, timeout,
                      script=EMULATION_SCRIPT, max_bytes=MAX_EMULATION_BYTES)
    except TimeoutError:
        document.update(status="timeout",
                        detail=f"Ghidra exceeded {timeout}s")
        return document
    except (OSError, ValueError, ResearchError) as exc:
        document.update(status="unavailable", detail=str(exc))
        return document
    try:
        document["identity"] = _verified_identity(raw, target_document, project)
    except ResearchError as exc:
        document.update(status="identity_mismatch",
                        detail=f"Ghidra identity does not match: {exc}")
        return document
    try:
        document["result"] = _admit_emulation(raw, normalized)
    except ResearchError as exc:
        document.update(status="invalid", detail=str(exc))
        return document
    document["status"] = document["result"]["status"]
    document["image_base"] = image_base
    document["request"] = normalized
    return document


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tools.research",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("target")
    parser.add_argument("--project-metadata", type=Path)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--out", type=Path, help="fresh directory admitted by tools.evidence")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    destination = None
    if args.out is not None:
        try:
            destination = evidence.admit_output(args.out)
        except evidence.EvidenceError as exc:
            print(f"research: {exc}", file=sys.stderr)
            return 2
    try:
        document = query(args.operation, args.target,
                         project_metadata=args.project_metadata,
                         offset=args.offset, limit=args.limit, timeout=args.timeout)
    except (ResearchError, ValueError) as exc:
        print(f"research: {exc}", file=sys.stderr)
        return 2
    if destination is not None:
        try:
            destination = evidence.admit_output(destination)
            destination.mkdir(parents=True, exist_ok=True)
            with (destination / "query.json").open("x", encoding="utf-8") as file:
                json.dump(document, file, indent=2, sort_keys=True)
                file.write("\n")
        except (evidence.EvidenceError, OSError) as exc:
            print(f"research: retained output is no longer fresh: {exc}", file=sys.stderr)
            return 2
    sys.stdout.write(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
