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
PAGE_FIELDS = {"resolve": "matches", "decompile": "pseudocode",
               "disassemble": "instructions", "callers": "functions",
               "callees": "functions", "xrefs": "references", "pcode": "pcode"}
ADDRESS_OPS = ("address", "xrefs", "pcode")
FUNCTION_OPS = ("resolve", "function", "decompile", "disassemble", "callers", "callees")
OPERATIONS = tuple(PAGE_FIELDS) + ("function", "address")
INCOMING = {"present", "absent", "ambiguous", "unmapped", "unavailable", "timeout"}
TARGET_PATH = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
SCRIPT_DIR = Path(__file__).resolve().parent / "ghidra"
SCRIPT = "QueryProgram.java"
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
    except json.JSONDecodeError as exc:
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
            "metadata": path, "metadata_sha256": evidence.sha256_bytes(metadata_bytes)}


def _headless() -> Path:
    install = os.environ.get("GHIDRA_INSTALL")
    path = (Path(install).expanduser().resolve() / "support/analyzeHeadless"
            if install else None)
    if path is None or not path.is_file():
        raise ResearchError("GHIDRA_INSTALL does not name an analyzeHeadless install")
    return path


def _invoke(project: dict, headless: Path, request: dict, timeout: float) -> dict:
    with tempfile.TemporaryDirectory(prefix="eu4-research-") as temporary:
        folder = Path(temporary)
        ask, answer = folder / "request.json", folder / "response.json"
        ask.write_text(json.dumps(request), encoding="utf-8")
        completed = process.run([
            headless, project["dir"], project["name"], "-process",
            project["program"], "-noanalysis", "-readOnly", "-scriptPath",
            SCRIPT_DIR, "-postScript", SCRIPT, ask, answer,
        ], timeout=timeout, cwd=folder)
        if completed.returncode != 0:
            tail = (completed.stderr or completed.stdout or "").strip()
            last = tail.splitlines()[-1] if tail else ""
            raise ResearchError(f"Ghidra exited with status {completed.returncode}"
                                + (f": {last[:300]}" if last else ""))
        if not answer.is_file():
            raise ResearchError("Ghidra produced no response")
        if answer.stat().st_size > MAX_RESPONSE_BYTES:
            raise ResearchError(f"Ghidra response exceeds {MAX_RESPONSE_BYTES} bytes; request a smaller page")
        try:
            raw = json.loads(answer.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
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
            or returned < 0 or returned > limit or offset > total
            or offset + returned > total
            or (returned == 0 and offset < total) or len(value) != returned):
        return None
    return total, returned


def _set_page(document: dict, offset: int, limit: int, total: int, returned: int) -> None:
    document.update(offset=offset, limit=limit, returned=returned, total=total,
                    next_offset=(offset + returned if offset + returned < total else None))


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
    operation, query = document["operation"], document["query"]
    value = query["value"]
    result = raw.get("result")
    if state == "unmapped":
        if query["kind"] != "rva" or operation not in ADDRESS_OPS:
            return fail("unmapped result for non-address operation")
        document["status"] = "unmapped"
        return document
    if state in ("absent", "ambiguous"):
        if operation not in FUNCTION_OPS:
            return fail("negative result for non-function operation")
        if operation == "resolve":
            matches = result.get("matches") if isinstance(result, dict) else None
            if not isinstance(matches, list):
                return fail("malformed match result")
            bounds = _paginated(raw, matches, offset, limit)
            if bounds is None:
                return fail("malformed Ghidra pagination")
            total, returned = bounds
            expected = "absent" if total == 0 else "present" if total == 1 else "ambiguous"
            if state != expected:
                return fail("inconsistent resolution status")
            document.update(status=state, result=result)
            _set_page(document, offset, limit, total, returned)
            return document
        count = raw.get("match_count")
        if (isinstance(count, bool) or not isinstance(count, int) or count < 0):
            return fail("malformed match count")
        if (state == "absent" and count != 0) or (state == "ambiguous" and count <= 1):
            return fail("inconsistent resolution status")
        document.update(status=state, match_count=count)
        if state == "ambiguous":
            document["detail"] = "Use resolve to enumerate matching functions."
        return document
    if state != "present" or not isinstance(result, dict):
        return fail("malformed Ghidra result")
    if operation == "function":
        fields = ("entry_rva", "name")
    elif operation == "address":
        fields = ("rva",)
    elif operation in ADDRESS_OPS:
        fields = ("rva", PAGE_FIELDS[operation])
    elif operation == "resolve":
        fields = (PAGE_FIELDS[operation],)
    else:
        fields = ("entry_rva", "name", PAGE_FIELDS[operation])
    for field in fields:
        expected = str if field in ("entry_rva", "name", "rva", "pseudocode") else list
        if field not in result or not isinstance(result[field], expected):
            return fail("malformed Ghidra result")
    if operation == "decompile" and result.get("decompile_status") != "success":
        return fail("malformed Ghidra result")
    field = PAGE_FIELDS.get(operation)
    if field:
        bounds = _paginated(raw, result[field], offset, limit)
        if bounds is None:
            return fail("malformed Ghidra pagination")
        total, returned = bounds
        if operation == "resolve" and total != 1:
            return fail("inconsistent resolution status")
        _set_page(document, offset, limit, total, returned)
    if query["kind"] == "rva":
        if operation in ADDRESS_OPS and result.get("rva") != value:
            return fail("Ghidra result does not answer the requested RVA")
        if operation == "resolve":
            if any(row.get("entry_rva") != value for row in result["matches"]):
                return fail("Ghidra match does not answer the requested RVA")
        elif operation not in ADDRESS_OPS and result.get("entry_rva") != value:
            return fail("Ghidra result does not answer the requested RVA")
    document.update(status="present", result=result)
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
    try:
        project = _load_project(metadata, target_document)
    except (OSError, KeyError, ValueError, ResearchError) as exc:
        document.update(detail=str(exc), project_metadata=str(metadata))
        return document
    document["project_metadata"] = str(project["metadata"])
    document["project_metadata_sha256"] = project["metadata_sha256"]
    try:
        headless = _headless()
    except ResearchError as exc:
        document["detail"] = str(exc)
        return document
    request = {"op": operation, "query": query_document, "offset": offset,
               "limit": limit, "decompile_timeout": max(1, min(60, int(timeout)))}
    try:
        raw = _invoke(project, headless, request, timeout)
    except TimeoutError:
        document.update(status="timeout", detail=f"Ghidra exceeded {timeout}s")
        return document
    except (OSError, ResearchError) as exc:
        document["detail"] = str(exc)
        return document
    try:
        document["identity"] = _verified_identity(raw, target_document, project)
    except ResearchError as exc:
        document.update(status="identity_mismatch",
                        detail=f"Ghidra identity does not match: {exc}")
        return document
    return _admit(document, raw, offset, limit)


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
        destination.mkdir(parents=True, exist_ok=True)
        try:
            evidence.admit_output(destination)
            with (destination / "query.json").open("x", encoding="utf-8") as file:
                json.dump(document, file, indent=2, sort_keys=True)
                file.write("\n")
        except (evidence.EvidenceError, FileExistsError) as exc:
            print(f"research: retained output is no longer fresh: {exc}", file=sys.stderr)
            return 2
    sys.stdout.write(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
