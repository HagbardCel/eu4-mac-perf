"""On-demand static research over the pinned EU4 Ghidra project.

Ghidra is the reverse-engineering database. This module owns only project
admission, invocation, identity verification, operation validation and
deterministic result handling.

Public addresses are RVAs into the pinned executable; a Ghidra program address
is the target image base plus that RVA. Runtime ASLR addresses are not
represented. Decompiled text and recovered types are Ghidra hypotheses.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from tools import evidence, process

TARGET_PATH = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
SCRIPT_DIR = Path(__file__).resolve().parent / "ghidra"
SCRIPT = "QueryProgram.java"
OPERATIONS = ("resolve", "function", "decompile", "disassemble", "callers",
              "callees", "address", "xrefs", "pcode")
ADDRESS_ONLY = ("address", "xrefs", "pcode")
COLLECTIONS = {"resolve": "matches", "disassemble": "instructions",
               "callers": "functions", "callees": "functions",
               "xrefs": "references", "pcode": "pcode"}
STATUSES = {"present", "absent", "ambiguous", "unmapped", "unavailable",
            "identity_mismatch", "timeout"}
_RVA = re.compile(r"0[xX][0-9a-fA-F]+")
_MAX_ADDRESS = 0x7FFF_FFFF_FFFF_FFFF


class ResearchError(RuntimeError):
    """A query prerequisite is missing or invalid."""


def load_target() -> dict:
    """The pinned target descriptor; the sole authority for binary identity."""
    return json.loads(TARGET_PATH.read_text(encoding="utf-8"))


def _metadata_path(project_metadata: Path | None) -> Path:
    if project_metadata is not None:
        return Path(project_metadata).expanduser().resolve()
    return evidence.root() / "original" / "ghidra_project.json"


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
    values = {}
    for key in ("project_name", "program_name"):
        value = metadata.get(key)
        if (not isinstance(value, str) or not value.strip() or value.startswith("-")
                or "/" in value or "\\" in value or "\x00" in value):
            raise ResearchError(f"invalid Ghidra {key}: {value!r}")
        values[key] = value
    project = metadata.get("project_dir")
    if not isinstance(project, str) or not project.strip():
        raise ResearchError("Ghidra project metadata missing project_dir")
    project = Path(project).expanduser()
    if not project.is_absolute():
        raise ResearchError("Ghidra project_dir must be absolute")
    project = project.resolve()
    if any(part.startswith(".") for part in project.parts):
        raise ResearchError(f"Ghidra project path has a dot component: {project}")
    name = values["project_name"]
    if not project.is_dir():
        raise ResearchError(f"recorded Ghidra project is missing: {project}")
    if not (project / f"{name}.gpr").is_file():
        raise ResearchError(f"missing {name}.gpr in {project}")
    if not (project / f"{name}.rep").is_dir():
        raise ResearchError(f"missing {name}.rep in {project}")
    return {"dir": project, "name": name, "program": values["program_name"],
            "image_base": image_base, "metadata": path}


def _parse_rva(text: str, image_base: int) -> int:
    if not _RVA.fullmatch(text):
        raise ResearchError("RVA must be a 0x-prefixed hexadecimal string")
    value = int(text, 16)
    if value + image_base > _MAX_ADDRESS:
        raise ResearchError(f"RVA {text} exceeds the addressable static range")
    return value


def _classify(query: str, image_base: int) -> tuple[str, str]:
    text = str(query).strip()
    if not text:
        raise ResearchError("empty query")
    if text.lower().startswith("0x"):
        return "rva", f"0x{_parse_rva(text, image_base):x}"
    if "\x00" in text:
        raise ResearchError("symbol name contains NUL")
    return "name", text


def _headless() -> Path:
    install = os.environ.get("GHIDRA_INSTALL")
    path = Path(install).expanduser() / "support/analyzeHeadless" if install else None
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
        if not answer.is_file():
            tail = (completed.stderr or completed.stdout or "").strip()
            last = tail.splitlines()[-1] if tail else ""
            raise ResearchError(f"Ghidra produced no response (exit "
                                f"{completed.returncode})" + (f": {last}" if last else ""))
        try:
            raw = json.loads(answer.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ResearchError("malformed Ghidra response") from exc
    if not isinstance(raw, dict):
        raise ResearchError("malformed Ghidra response")
    return raw


def _identity(raw: dict) -> dict:
    return {key: raw.get(key) for key in
            ("executable_sha256", "image_base", "program_name")}


def _identity_problem(raw: dict, target: dict, project: dict) -> str | None:
    digest = raw.get("executable_sha256")
    if not isinstance(digest, str) or digest.lower() != target["sha256"].lower():
        return "executable_sha256"
    base = raw.get("image_base")
    if (isinstance(base, bool) or not isinstance(base, int)
            or base != project["image_base"] or base != int(target["image_base"])):
        return "image_base"
    return None if raw.get("program_name") == project["program"] else "program_name"


def _document(operation: str, status: str, *, identity=None, result=None,
              offset=None, returned=None, total=None, detail=None,
              metadata: Path | None = None) -> dict:
    document = {"operation": operation, "status": status,
                "evidence_tier": "static-analysis", "identity": identity,
                "result": result}
    if offset is not None:
        document.update(offset=offset, returned=returned, total=total,
                        next_offset=(offset + returned
                                     if offset + returned < total else None))
    if detail:
        document["detail"] = detail
    if metadata is not None:
        document["project_metadata"] = str(metadata)
    return document


def _page(operation: str, raw: dict, target: dict, project: dict,
          offset: int, limit: int) -> dict:
    identity = _identity(raw)

    def fail(status: str, detail: str, *, keep: bool = True) -> dict:
        return _document(operation, status, identity=identity if keep else None,
                         detail=detail, metadata=project["metadata"])

    problem = _identity_problem(raw, target, project)
    if problem:
        return fail("identity_mismatch",
                    f"Ghidra {problem} does not match the pinned target", keep=False)
    state = raw.get("status")
    result = raw.get("result")
    if state not in STATUSES:
        return fail("unavailable", "malformed Ghidra response")
    if state == "identity_mismatch":
        return fail("identity_mismatch", "Ghidra reported an identity mismatch",
                    keep=False)
    if state == "timeout":
        return fail("timeout", raw.get("detail") or "decompiler timed out")
    if state == "unavailable":
        return _document(operation, state, identity=identity, result=result,
                         detail=raw.get("detail") or "static information unavailable",
                         metadata=project["metadata"])
    if state == "unmapped":
        return _document(operation, state, identity=identity,
                         metadata=project["metadata"])
    if not isinstance(result, dict):
        return fail("unavailable", "malformed Ghidra response")
    paginated = (state in ("absent", "ambiguous") or operation in COLLECTIONS
                 or (operation == "decompile" and state == "present"))
    if not paginated:
        return _document(operation, state, identity=identity, result=result,
                         metadata=project["metadata"])
    total, returned = raw.get("total"), raw.get("returned")
    if (isinstance(total, bool) or not isinstance(total, int) or total < 0
            or isinstance(returned, bool) or not isinstance(returned, int)
            or returned < 0 or returned > limit or offset + returned > total
            or (returned == 0 and offset < total)):
        return fail("unavailable", "malformed Ghidra pagination")
    key = "matches" if state in ("absent", "ambiguous") else COLLECTIONS.get(operation)
    value = result.get("pseudocode") if key is None else result.get(key)
    valid = (isinstance(value, str) and len(value) == returned if key is None
             else isinstance(value, list) and len(value) == returned)
    if not valid:
        return fail("unavailable", "malformed Ghidra response")
    return _document(operation, state, identity=identity, result=result,
                     offset=offset, returned=returned, total=total,
                     metadata=project["metadata"])


def query(operation: str, target: str, *, project_metadata: Path | None = None,
          offset: int = 0, limit: int = 100, timeout: float = 180) -> dict:
    """Answer one static query against the pinned executable.

    Raises ValueError for an invalid request and ResearchError for an invalid
    target address. Every other outcome is a structured result whose status
    distinguishes a negative finding from an infrastructure failure.
    """
    if operation not in OPERATIONS:
        raise ValueError(f"unknown operation: {operation}")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError("offset must be a non-negative integer")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout must be positive")
    metadata = _metadata_path(project_metadata)
    try:
        target_document = load_target()
        project = _load_project(metadata, target_document)
    except (OSError, KeyError, json.JSONDecodeError, ResearchError) as exc:
        return _document(operation, "unavailable", detail=str(exc), metadata=metadata)
    kind, normalized = _classify(target, project["image_base"])
    if operation in ADDRESS_ONLY and kind != "rva":
        raise ResearchError(f"{operation} requires an RVA")
    try:
        headless = _headless()
    except ResearchError as exc:
        return _document(operation, "unavailable", detail=str(exc), metadata=metadata)
    request = {"op": operation, "query": {"kind": kind, "value": normalized},
               "offset": offset, "limit": limit,
               "decompile_timeout": max(1, min(60, int(timeout)))}
    try:
        raw = _invoke(project, headless, request, timeout)
    except TimeoutError:
        return _document(operation, "timeout", detail=f"Ghidra exceeded {timeout}s",
                         metadata=metadata)
    except (OSError, ResearchError) as exc:
        return _document(operation, "unavailable", detail=str(exc), metadata=metadata)
    return _page(operation, raw, target_document, project, offset, limit)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tools.research",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("target")
    parser.add_argument("--project-metadata", type=Path)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--timeout", type=float, default=180)
    parser.add_argument("--out", type=Path,
                        help="fresh output directory admitted by tools.evidence")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        document = query(args.operation, args.target,
                         project_metadata=args.project_metadata,
                         offset=args.offset, limit=args.limit, timeout=args.timeout)
    except (ResearchError, ValueError) as exc:
        print(f"research: {exc}", file=sys.stderr)
        return 2
    if args.out is not None:
        try:
            destination = evidence.admit_output(args.out)
        except evidence.EvidenceError as exc:
            print(f"research: {exc}", file=sys.stderr)
            return 2
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "query.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
