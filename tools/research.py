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
OPERATIONS = ("resolve", "function", "decompile", "disassemble", "callers",
              "callees", "address", "xrefs", "pcode")
ADDRESS_OPS = ("address", "xrefs", "pcode")
FUNCTION_OPS = ("resolve", "function", "decompile", "disassemble", "callers", "callees")
COLLECTIONS = {"resolve": "matches", "disassemble": "instructions",
               "callers": "functions", "callees": "functions",
               "xrefs": "references", "pcode": "pcode"}
PRESENT = {"function": {"entry_rva": str, "name": str},
           "address": {"rva": str},
           "resolve": {"matches": list},
           "decompile": {"entry_rva": str, "name": str, "pseudocode": str},
           "disassemble": {"entry_rva": str, "name": str, "instructions": list},
           "callers": {"entry_rva": str, "name": str, "functions": list},
           "callees": {"entry_rva": str, "name": str, "functions": list},
           "xrefs": {"rva": str, "references": list},
           "pcode": {"rva": str, "pcode": list}}
STATUSES = {"present", "absent", "ambiguous", "unmapped", "unavailable",
            "identity_mismatch", "timeout"}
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
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ResearchError(f"malformed Ghidra project metadata: {path}") from exc
    if not isinstance(metadata, dict):
        raise ResearchError("Ghidra project metadata must be an object")
    image_base = metadata.get("image_base")
    if (isinstance(image_base, bool) or not isinstance(image_base, int)
            or image_base != int(target["image_base"])):
        raise ResearchError("Ghidra image base does not match the pinned target")
    project_name, program_name = _name(metadata, "project_name"), _name(metadata, "program_name")
    project = metadata.get("project_dir")
    if not isinstance(project, str) or not project.strip():
        raise ResearchError("Ghidra project metadata missing project_dir")
    project = Path(project).expanduser()
    if not project.is_absolute():
        raise ResearchError("Ghidra project_dir must be absolute")
    project = project.resolve()
    if any(part.startswith(".") for part in project.parts):
        raise ResearchError(f"Ghidra project path has a dot component: {project}")
    if not project.is_dir():
        raise ResearchError(f"recorded Ghidra project is missing: {project}")
    if not (project / f"{project_name}.gpr").is_file():
        raise ResearchError(f"missing {project_name}.gpr in {project}")
    if not (project / f"{project_name}.rep").is_dir():
        raise ResearchError(f"missing {project_name}.rep in {project}")
    return {"dir": project, "name": project_name, "program": program_name,
            "image_base": image_base, "metadata": path,
            "metadata_sha256": evidence.sha256_file(path)}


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
        except (OSError, json.JSONDecodeError) as exc:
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
            or base != project["image_base"] or base != int(target["image_base"])):
        raise ResearchError("image_base mismatch")
    if identity["program_name"] != project["program"]:
        raise ResearchError("program_name mismatch")
    if not isinstance(identity["ghidra_version"], str) or not identity["ghidra_version"].strip():
        raise ResearchError("ghidra_version missing")
    return identity


def _document(operation: str, query: dict, status: str, *, identity=None,
              result=None, offset=None, limit=None, returned=None, total=None,
              detail=None, project=None, metadata_path=None) -> dict:
    document = {"operation": operation, "query": query, "status": status,
                "evidence_tier": "static-analysis", "identity": identity,
                "result": result}
    if offset is not None:
        document.update(offset=offset, limit=limit, returned=returned, total=total,
                        next_offset=(offset + returned
                                     if offset + returned < total else None))
    if detail:
        document["detail"] = detail
    if project is not None:
        document["project_metadata"] = str(project["metadata"])
        document["project_metadata_sha256"] = project["metadata_sha256"]
    elif metadata_path is not None:
        document["project_metadata"] = str(metadata_path)
    return document


def _paginated(raw: dict, value, offset: int, limit: int) -> tuple[int, int] | None:
    total, returned = raw.get("total"), raw.get("returned")
    if (isinstance(total, bool) or not isinstance(total, int) or total < 0
            or isinstance(returned, bool) or not isinstance(returned, int)
            or returned < 0 or returned > limit or offset > total
            or offset + returned > total
            or (returned == 0 and offset < total) or len(value) != returned):
        return None
    return total, returned


def _page(operation: str, query: dict, raw: dict, target: dict, project: dict,
          offset: int, limit: int) -> dict:
    def fail(status: str, detail: str, identity=None) -> dict:
        return _document(operation, query, status, identity=identity,
                         detail=detail, project=project)

    try:
        identity = _verified_identity(raw, target, project)
    except ResearchError as exc:
        return fail("identity_mismatch", f"Ghidra identity does not match: {exc}")
    state = raw.get("status")
    if not isinstance(state, str) or state not in STATUSES:
        return fail("unavailable", "malformed Ghidra status", identity)
    if state in ("timeout", "unavailable"):
        return _document(operation, query, state, identity=identity,
                         detail=raw.get("detail") or state, project=project)
    result = raw.get("result")
    if state == "unmapped":
        if operation not in ADDRESS_OPS:
            return fail("unavailable", "unmapped result for non-address operation", identity)
        return _document(operation, query, state, identity=identity, project=project)
    if not isinstance(result, dict):
        return fail("unavailable", "malformed Ghidra result", identity)
    if state in ("absent", "ambiguous"):
        matches = result.get("matches")
        if operation not in FUNCTION_OPS or not isinstance(matches, list):
            return fail("unavailable", "malformed match result", identity)
        bounds = _paginated(raw, matches, offset, limit)
        if bounds is None:
            return fail("unavailable", "malformed Ghidra pagination", identity)
        if (state == "absent" and bounds[0] != 0) or (state == "ambiguous" and bounds[0] <= 1):
            return fail("unavailable", "inconsistent negative result", identity)
        return _document(operation, query, state, identity=identity, result=result,
                         offset=offset, limit=limit, returned=bounds[1], total=bounds[0],
                         project=project)
    expected = PRESENT.get(operation)
    if expected is None or not all(
            key in result and isinstance(result[key], kind)
            for key, kind in expected.items()):
        return fail("unavailable", "malformed Ghidra result", identity)
    if operation == "decompile" and result.get("decompile_status") != "success":
        return fail("unavailable", "malformed Ghidra result", identity)
    key = COLLECTIONS.get(operation)
    if key is None and operation != "decompile":
        return _document(operation, query, "present", identity=identity, result=result,
                         project=project)
    value = result["pseudocode"] if operation == "decompile" else result[key]
    bounds = _paginated(raw, value, offset, limit)
    if bounds is None:
        return fail("unavailable", "malformed Ghidra pagination", identity)
    return _document(operation, query, "present", identity=identity, result=result,
                     offset=offset, limit=limit, returned=bounds[1], total=bounds[0],
                     project=project)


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
        return _document(operation, {"kind": "raw", "value": str(target)},
                         "unavailable", detail=str(exc))
    kind, normalized = _normalize(target, image_base)
    query_document = {"kind": kind, "value": normalized}
    if operation in ADDRESS_OPS and kind != "rva":
        raise ResearchError(f"{operation} requires an RVA")
    metadata = (Path(project_metadata).expanduser().resolve() if project_metadata
                else evidence.root() / "original" / "ghidra_project.json")
    try:
        project = _load_project(metadata, target_document)
    except (OSError, KeyError, ValueError, ResearchError) as exc:
        return _document(operation, query_document, "unavailable", detail=str(exc),
                         metadata_path=metadata)
    try:
        headless = _headless()
    except ResearchError as exc:
        return _document(operation, query_document, "unavailable", detail=str(exc),
                         project=project)
    request = {"op": operation, "query": query_document, "offset": offset,
               "limit": limit, "decompile_timeout": max(1, min(60, int(timeout)))}
    try:
        raw = _invoke(project, headless, request, timeout)
    except TimeoutError:
        return _document(operation, query_document, "timeout",
                         detail=f"Ghidra exceeded {timeout}s", project=project)
    except (OSError, ResearchError) as exc:
        return _document(operation, query_document, "unavailable", detail=str(exc),
                         project=project)
    return _page(operation, query_document, raw, target_document, project, offset, limit)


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
        (destination / "query.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
