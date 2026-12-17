"""Read-only static research over the retained EU4 corpus.

Operations read the verified SQLite index and provenance. They never launch
Ghidra, Java or EU4, and never write the corpus.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

from tools import candidate as artifacts, evidence

MAX_OFFSET, MAX_ROWS, MAX_TEXT_CHARS = 2**31 - 1, 256, 16_384
MAX_RESPONSE_BYTES = 256 * 1024
MAX_EXCERPT_CHARS = 512
COLLECTION_LIMIT, DECOMPILE_LIMIT, RESOLVE_SEARCH_LIMIT = 100, 8_000, 20
MAX_QUERY_CHARS, MAX_SYMBOL_CHARS = 512, 4096
OPERATIONS = ("resolve", "search_text", "function", "decompile", "callers", "callees")
TARGET_PATH = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
PROVENANCE_KEYS = ("binary_sha256", "baseline_revision", "inventory_digest",
                   "inventory_bundle_digest")
REQUIRED_TABLES = frozenset({
    "provenance", "functions", "pseudocode", "pseudocode_fts", "call_edges"})
_COLUMNS = ("f.entry_rva, f.entry_rva_int, f.kind, f.name_mangled, "
            "f.name_demangled, f.namespace, f.instruction_count, "
            "f.decoded_instruction_bytes, f.decompile_status, "
            "EXISTS(SELECT 1 FROM pseudocode p WHERE p.entry_rva = f.entry_rva) "
            "AS has_pseudocode")
_RVA = re.compile(r"0[xX][0-9a-fA-F]+")
_MAX_ADDRESS = 0x7FFF_FFFF_FFFF_FFFF


class ResearchError(RuntimeError):
    """A query prerequisite is missing or invalid."""


class _Unavailable(ResearchError):
    pass


class _Mismatch(ResearchError):
    pass


def load_target() -> dict:
    return json.loads(TARGET_PATH.read_text(encoding="utf-8"))


def _normalize(query: str, image_base: int) -> tuple[str, str]:
    text = str(query).strip()
    if not text:
        raise ResearchError("empty query")
    if len(text) > MAX_SYMBOL_CHARS:
        raise ResearchError(f"query must be at most {MAX_SYMBOL_CHARS} characters")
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


def _rva(value: int) -> str:
    return f"0x{value:x}"


def _rva_text(value: str | None) -> str | None:
    return None if not value else _rva(int(value, 16))


def _open_corpus(target: dict) -> tuple[sqlite3.Connection, dict]:
    try: directory = evidence.research_corpus()
    except evidence.EvidenceError as exc: raise _Unavailable(str(exc)) from None
    database, declared_path = directory / "index.sqlite", directory / "provenance.json"
    if any(path.is_symlink() or not path.is_file() for path in (database, declared_path)):
        raise _Unavailable(f"static corpus files unavailable (regular files required): {directory}")
    wal = database.with_name(database.name + "-wal")
    if wal.is_file() and wal.stat().st_size:
        raise _Unavailable(
            f"static corpus has an uncheckpointed WAL ({wal.stat().st_size} bytes); "
            "prepare a fully checkpointed immutable corpus outside routine retrieval")
    try:
        declared = json.loads(declared_path.read_text(encoding="utf-8"))
        expected = ({key: declared.get(key) for key in PROVENANCE_KEYS}
                    if isinstance(declared, dict) else {})
    except OSError as exc:
        raise _Unavailable(f"static corpus provenance unavailable: {exc}") from None
    except ValueError:
        raise _Mismatch("static corpus provenance.json is malformed") from None
    if not expected or any(not isinstance(value, str) or not value.strip()
                           for value in expected.values()):
        raise _Mismatch("static corpus provenance.json is incomplete")
    if expected["binary_sha256"].lower() != str(target.get("sha256", "")).lower():
        raise _Mismatch("static corpus executable identity does not match the pinned target")
    connection = None
    try:
        connection = sqlite3.connect(
            f"{database.as_uri()}?mode=ro&immutable=1", uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
        stored = dict(connection.execute("SELECT key, value FROM provenance"))
        if not REQUIRED_TABLES <= tables:
            raise _Mismatch("static corpus index has an incomplete schema")
        key = next((key for key, value in expected.items()
                    if stored.get(key) != value), None)
        if key:
            raise _Mismatch(f"static corpus provenance does not match index.sqlite ({key})")
    except (sqlite3.Error, OSError, _Mismatch) as exc:
        if connection is not None:
            connection.close()
        if isinstance(exc, _Mismatch):
            raise
        raise _Mismatch(f"static corpus index is inconsistent: {exc}") from None
    return connection, {
        "executable_sha256": expected["binary_sha256"],
        "baseline_revision": expected["baseline_revision"],
        "inventory_digest": expected["inventory_digest"],
        "inventory_bundle_digest": expected["inventory_bundle_digest"]}


def _status(document: dict, status: str, detail: str) -> dict:
    document.update(status=status, detail=detail, result=None)
    return document


def _finalize(document: dict, *, cli: bool = False) -> tuple[dict, str]:
    if cli:
        document = {**document, "diagnostic": True, "source": artifacts.source(str(REPO_ROOT))}
    payload = json.dumps(document, sort_keys=True, separators=(",", ":"))
    if len(payload) > MAX_RESPONSE_BYTES:
        document = _status(document, "invalid", f"result exceeds {MAX_RESPONSE_BYTES} bytes; request a smaller page")
        payload = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return document, payload


def _set_page(document: dict, offset: int, limit: int, returned: int, more: bool,
              total: int | None = None) -> None:
    document.update(offset=offset, limit=limit, returned=returned)
    if total is not None:
        document["total"] = total
    document["next_offset"] = offset + returned if more else None


def _resolve_row(row: sqlite3.Row) -> dict:
    return {
        "entry_rva": _rva(row["entry_rva_int"]),
        "name_mangled": row["name_mangled"],
        "name_demangled": row["name_demangled"],
        "kind": row["kind"],
        "decompile_status": row["decompile_status"],
        "has_pseudocode": bool(row["has_pseudocode"]),
    }


def _exact_rows(connection: sqlite3.Connection, kind: str, value: str,
                limit: int, offset: int = 0) -> list[sqlite3.Row]:
    if kind == "rva":
        condition, params = "f.entry_rva = ?", (f"0x{int(value, 16):016x}",)
    else:
        condition, params = "f.name_mangled = ? OR f.name_demangled = ?", (value, value)
    return list(connection.execute(
        f"SELECT {_COLUMNS} FROM functions f WHERE {condition} "
        "ORDER BY f.entry_rva_int, f.entry_rva LIMIT ? OFFSET ?",
        (*params, limit, offset)))


def _exact_count(connection: sqlite3.Connection, value: str) -> int:
    return connection.execute(
        "SELECT count(*) FROM functions WHERE name_mangled = ? OR name_demangled = ?",
        (value, value)).fetchone()[0]


def _one(connection: sqlite3.Connection, kind: str,
         value: str) -> tuple[sqlite3.Row | None, str, int]:
    rows = _exact_rows(connection, kind, value, 2)
    if not rows:
        return None, "absent", 0
    if len(rows) == 1:
        return rows[0], "present", 1
    return None, "ambiguous", _exact_count(connection, value)


def _missing(document: dict, state: str, kind: str, value: str,
             count: int) -> dict:
    detail = ("Use resolve to enumerate matching functions."
              if state == "ambiguous" else
              f"no function at {value}" if kind == "rva" else
              f"no exact symbol named {value}")
    document.update(status=state, match_count=count, result=None, detail=detail)
    return document


def _resolve(connection: sqlite3.Connection, document: dict, kind: str,
             value: str, offset: int, limit: int) -> dict:
    if kind == "rva":
        rows = _exact_rows(connection, kind, value, 1)
        total = len(rows)
    else:
        total = _exact_count(connection, value)
    if total:
        if offset > total:
            return _status(document, "invalid", "offset exceeds result size")
        page = (rows[offset:offset + limit] if kind == "rva"
                else _exact_rows(connection, kind, value, limit, offset))
        document.update(status="present" if total == 1 else "ambiguous",
                        result={"match": "rva" if kind == "rva" else "exact",
                                "matches": [_resolve_row(r) for r in page]})
        _set_page(document, offset, limit, len(page), offset + len(page) < total, total)
        return document
    if kind == "rva":
        document.update(status="absent", result={"match": "rva", "matches": []})
        _set_page(document, offset, limit, 0, False, 0)
        return document
    pattern = f"%{value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
    rows = list(connection.execute(
        f"SELECT {_COLUMNS} FROM functions f WHERE f.name_mangled LIKE ? ESCAPE '\\' "
        "OR f.name_demangled LIKE ? ESCAPE '\\' "
        "ORDER BY f.entry_rva_int, f.entry_rva LIMIT ? OFFSET ?",
        (pattern, pattern, limit + 1, offset)))
    more, page = len(rows) > limit, rows[:limit]
    if not page and not more:
        if offset:
            return _status(document, "invalid", "offset exceeds result size")
        document.update(status="absent", result={"match": "none", "matches": []})
        _set_page(document, offset, limit, 0, False, 0)
        return document
    document.update(status="ambiguous",
                    result={"match": "partial", "matches": [_resolve_row(r) for r in page]})
    _set_page(document, offset, limit, len(page), more)
    return document


def _search_text(connection: sqlite3.Connection, document: dict, query: str,
                 offset: int, limit: int) -> dict:
    statement = (
        "SELECT f.entry_rva_int, f.name_mangled, f.name_demangled, "
        "substr(snippet(pseudocode_fts, 1, '>>>', '<<<', '…', 24), 1, ?) AS excerpt "
        "FROM pseudocode_fts JOIN functions f "
        "ON f.entry_rva = pseudocode_fts.entry_rva "
        "WHERE pseudocode_fts MATCH ? "
        "ORDER BY bm25(pseudocode_fts), f.entry_rva_int LIMIT ? OFFSET ?")
    params = (MAX_EXCERPT_CHARS, query, limit + 1, offset)
    try:
        rows = list(connection.execute(statement, params))
    except sqlite3.OperationalError as exc:
        if not str(exc).strip().lower().startswith((
                "fts5:", "unterminated string", "unknown special query",
                "malformed match expression", "no such column: ")):
            raise
        try:
            connection.execute("EXPLAIN " + statement, params)
        except sqlite3.Error:
            raise exc from None
        return _status(document, "invalid", (
            f"malformed FTS5 query: {exc}. Use quoted phrases or AND/OR/NOT "
            "terms; punctuation and 0x literals are tokenized."))
    more = len(rows) > limit
    matches = [{
        "entry_rva": _rva(row["entry_rva_int"]),
        "name_mangled": row["name_mangled"],
        "name_demangled": row["name_demangled"],
        "excerpt": row["excerpt"],
    } for row in rows[:limit]]
    document.update(status="present" if matches else "absent",
                    result={"matches": matches})
    _set_page(document, offset, limit, len(matches), more)
    return document


def _function(connection: sqlite3.Connection, document: dict, kind: str,
              value: str) -> dict:
    row, state, count = _one(connection, kind, value)
    if row is None:
        return _missing(document, state, kind, value, count)
    result = _resolve_row(row)
    result.update(namespace=row["namespace"], instruction_count=row["instruction_count"],
                  decoded_instruction_bytes=row["decoded_instruction_bytes"])
    document.update(status="present", result=result)
    return document


def _decompile(connection: sqlite3.Connection, document: dict, kind: str,
               value: str, offset: int, limit: int) -> dict:
    row, state, count = _one(connection, kind, value)
    if row is None:
        return _missing(document, state, kind, value, count)
    name = row["name_demangled"] or row["name_mangled"] or ""
    if row["decompile_status"] != "success" or not row["has_pseudocode"]:
        document.update(status="not_decompiled", result={
            "entry_rva": _rva(row["entry_rva_int"]), "name": name,
            "decompile_status": row["decompile_status"], "has_pseudocode": False},
            detail="function is present in the inventory but has no retained pseudocode")
        return document
    total, page = connection.execute(
        "SELECT length(body), substr(body, ?, ?) FROM pseudocode WHERE entry_rva = ?",
        (offset + 1, limit, row["entry_rva"])).fetchone()
    if offset > total:
        return _status(document, "invalid", f"offset {offset} exceeds pseudocode length {total}")
    page = page or ""
    document.update(status="present", result={
        "entry_rva": _rva(row["entry_rva_int"]), "name": name,
        "decompile_status": "success", "pseudocode": page})
    _set_page(document, offset, limit, len(page), offset + len(page) < total, total)
    return document


def _edges(connection: sqlite3.Connection, document: dict, kind: str,
           value: str, offset: int, limit: int, outgoing: bool) -> dict:
    row, state, count = _one(connection, kind, value)
    if row is None:
        return _missing(document, state, kind, value, count)
    if outgoing:
        rows = list(connection.execute(
            "SELECT e.callsite_rva, e.callee_internal_rva, e.callee_external_symbol, "
            "e.ultimate_external_symbol, e.resolution, f.name_mangled AS mangled, "
            "f.name_demangled AS demangled FROM call_edges e LEFT JOIN functions f "
            "ON f.entry_rva = e.callee_internal_rva WHERE e.caller_rva = ? "
            "ORDER BY e.callsite_rva, e.id LIMIT ? OFFSET ?",
            (row["entry_rva"], limit + 1, offset)))
        entries = [{
            "callsite_rva": _rva_text(edge["callsite_rva"]),
            "callee_rva": _rva_text(edge["callee_internal_rva"]),
            "callee_name": edge["demangled"] or edge["mangled"],
            "external_symbol": edge["callee_external_symbol"],
            "ultimate_external_symbol": edge["ultimate_external_symbol"],
            "resolution": edge["resolution"],
        } for edge in rows[:limit]]
        field = "callees"
    else:
        rows = list(connection.execute(
            "SELECT e.callsite_rva, e.caller_rva, e.resolution, "
            "f.name_mangled AS mangled, f.name_demangled AS demangled "
            "FROM call_edges e LEFT JOIN functions f ON f.entry_rva = e.caller_rva "
            "WHERE e.callee_internal_rva = ? "
            "ORDER BY e.callsite_rva, e.id LIMIT ? OFFSET ?",
            (row["entry_rva"], limit + 1, offset)))
        entries = [{
            "callsite_rva": _rva_text(edge["callsite_rva"]),
            "caller_rva": _rva_text(edge["caller_rva"]),
            "caller_name": edge["demangled"] or edge["mangled"],
            "resolution": edge["resolution"],
        } for edge in rows[:limit]]
        field = "callers"
    document.update(status="present", result={
        "entry_rva": _rva(row["entry_rva_int"]),
        "name": row["name_demangled"] or row["name_mangled"] or "",
        "granularity": "callsite", field: entries})
    _set_page(document, offset, limit, len(entries), len(rows) > limit)
    return document


def _target() -> tuple[dict, int]:
    try:
        target = load_target()
        return target, int(target["image_base"])
    except (OSError, KeyError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ResearchError(str(exc)) from None


def query(operation: str, target: str, *, offset: int = 0,
          limit: int | None = None) -> dict:
    """Answer one read-only static retrieval query from the retained corpus."""
    return _finalize(_query(operation, target, offset=offset, limit=limit))[0]


def _query(operation: str, target: str, *, offset: int = 0,
           limit: int | None = None) -> dict:
    if operation not in OPERATIONS:
        raise ValueError(f"unknown operation: {operation}")
    document = {"operation": operation, "query": None, "status": "unavailable",
                "evidence_tier": "static-analysis", "identity": None,
                "result": None}
    try:
        target_document, image_base = _target()
    except ResearchError as exc:
        return _status(document, "unavailable", str(exc))
    value = None
    kind = None
    if operation == "search_text":
        text = target.strip() if isinstance(target, str) else ""
        if not text or "\x00" in text or len(text) > MAX_QUERY_CHARS:
            return _status(document, "invalid",
                           f"search target must be 1 to {MAX_QUERY_CHARS} non-NUL characters")
        value, kind = text, None
    else:
        try:
            kind, value = _normalize(target, image_base)
        except ResearchError as exc:
            return _status(document, "invalid", str(exc))
    document["query"] = {"kind": "fts5" if kind is None else kind, "value": value}
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        return _status(document, "invalid", f"offset must be an integer from 0 to {MAX_OFFSET}")
    if limit is None:
        limit = (DECOMPILE_LIMIT if operation == "decompile" else
                 RESOLVE_SEARCH_LIMIT if operation in ("resolve", "search_text")
                 else COLLECTION_LIMIT)
    maximum = MAX_TEXT_CHARS if operation == "decompile" else MAX_ROWS
    if isinstance(limit, bool) or not isinstance(limit, int) or not 0 < limit <= maximum:
        return _status(document, "invalid", f"limit must be from 1 to {maximum} for {operation}")
    try:
        connection, identity = _open_corpus(target_document)
    except _Unavailable as exc:
        return _status(document, "unavailable", str(exc))
    except _Mismatch as exc:
        return _status(document, "identity_mismatch", str(exc))
    document["identity"] = identity
    try:
        if operation == "resolve":
            document = _resolve(connection, document, kind, value, offset, limit)
        elif operation == "search_text":
            document = _search_text(connection, document, value, offset, limit)
        elif operation == "function":
            document = _function(connection, document, kind, value)
        elif operation == "decompile":
            document = _decompile(connection, document, kind, value, offset, limit)
        else:
            document = _edges(connection, document, kind, value, offset, limit,
                              operation == "callees")
        return document
    except sqlite3.Error as exc:
        return _status(document, "unavailable", f"static corpus query failed: {exc}")
    finally:
        connection.close()


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tools.research",
                                     description=__doc__.splitlines()[0])
    parser.add_argument("operation", choices=OPERATIONS)
    parser.add_argument("target")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int)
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
    payload = _finalize(_query(args.operation, args.target, offset=args.offset, limit=args.limit), cli=True)[1]
    if destination is not None:
        try:
            destination = evidence.admit_output(destination)
            destination.mkdir(parents=True, exist_ok=True)
            with (destination / "query.json").open("x", encoding="utf-8") as file:
                file.write(payload + "\n")
        except (evidence.EvidenceError, OSError) as exc:
            print(f"research: retained output is no longer fresh: {exc}", file=sys.stderr)
            return 2
    sys.stdout.write(payload + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
