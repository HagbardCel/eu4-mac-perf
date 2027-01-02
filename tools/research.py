"""Read-only static research over the retained EU4 corpus and bounded emulation.

Routine operations read the retained SQLite index and verified provenance. They
never launch Ghidra, Java or EU4, and never write the corpus. Ghidra remains
only for bounded P-code emulation and the exact function-body check required by
that supplementary path.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time

from tools import candidate as artifacts, evidence, process
from tools.evidence import sha256_file

MAX_OFFSET, MAX_ROWS, MAX_TEXT_CHARS = 2**31 - 1, 256, 16_384
MAX_RESPONSE_BYTES = 256 * 1024
MAX_EXCERPT_CHARS = 512
COLLECTION_LIMIT, DECOMPILE_LIMIT, RESOLVE_SEARCH_LIMIT = 100, 8_000, 20
MAX_EMULATION_BYTES = 8 * 1024 * 1024
MAX_QUERY_CHARS, MAX_SYMBOL_CHARS = 512, 4096
OPERATIONS = ("resolve", "search_text", "function", "decompile", "callers", "callees",
              "disassemble")
DISASSEMBLY_BYTES, MAX_DISASSEMBLY_BYTES = 512, 4096
TARGET_PATH = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_DIR = Path(__file__).resolve().parent / "ghidra"
EMULATION_SCRIPT = "EmulateFunction.java"
EMULATION_REGISTERS = frozenset({
    "RAX", "RBX", "RCX", "RDX", "RSI", "RDI", "RBP",
    "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15"})
EMULATION_KEYS = frozenset({
    "entry_rva", "end_rva", "max_steps", "registers", "regions", "scope",
    "return_rva", "original"})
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
# An instruction or symbol line of llvm-objdump output.
_LISTING = re.compile(r"\s*[0-9a-f]{6,}(:| <)")
_OPERAND = re.compile(r"## 0x([0-9a-f]+)\b.*")
_EMULATION_RVA = re.compile(r"0[xX][0-9a-fA-F]{1,12}")
_ADDRESS_TEXT = re.compile(r"0[xX][0-9a-fA-F]{1,16}")
_REGISTER_TEXT = re.compile(r"0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20}")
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


def open_corpus(target: dict, directory: Path | None = None) -> tuple[sqlite3.Connection, dict]:
    """Open the bound read-only corpus and verify its provenance. Caller closes it."""
    if directory is None:
        try:
            directory = evidence.research_corpus()
        except evidence.EvidenceError as exc:
            raise _Unavailable(str(exc)) from None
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


def function_names(entry_rva: int) -> set[str]:
    """Return retained corpus aliases for one exact entry; raise if unavailable."""
    try:
        connection, _ = open_corpus(_target()[0])
    except (ResearchError, evidence.EvidenceError, OSError, ValueError, TypeError) as error:
        raise ResearchError(f"static corpus identity is unavailable: {error}") from None
    try:
        rows = connection.execute(
            "SELECT name_mangled, name_demangled FROM functions WHERE entry_rva_int = ?",
            (entry_rva,)).fetchall()
    except sqlite3.Error as error:
        raise ResearchError(f"static corpus identity lookup failed: {error}") from None
    finally:
        connection.close()
    return {name for row in rows for name in row if isinstance(name, str) and name}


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


def _complete_signature(value: str) -> bool:
    if "(" not in value:
        return False
    depth = 0
    for character in value:
        if character == "(":
            depth += 1
        elif character == ")" and depth:
            depth -= 1
            if depth == 0:
                return True
    return False


def _incomplete_name_rows(connection: sqlite3.Connection, value: str) -> list[sqlite3.Row]:
    """Name-only candidates when the query has a signature the corpus lacks.

    Only exact base-name records with no signature text in either retained alias
    qualify; an explicit incompatible corpus signature is never a potential match.
    """
    if "(" not in value:
        return []
    base = value.split("(", 1)[0].strip()
    if not base:
        return []
    rows = list(connection.execute(
        f"SELECT {_COLUMNS} FROM functions f WHERE f.name_mangled = ? OR f.name_demangled = ? "
        "ORDER BY f.entry_rva_int, f.entry_rva", (base, base)))
    return [row for row in rows
            if all(not isinstance(row[key], str) or "(" not in row[key]
                   for key in ("name_mangled", "name_demangled"))]


def _one(connection: sqlite3.Connection, kind: str,
         value: str) -> tuple[sqlite3.Row | None, str, int]:
    rows = _exact_rows(connection, kind, value, 2)
    if not rows:
        if kind == "name":
            potential = _incomplete_name_rows(connection, value)
            if potential:
                return None, "ambiguous", len(potential)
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
    if kind == "name":
        potential = _incomplete_name_rows(connection, value)
        if potential:
            total = len(potential)
            if offset > total:
                return _status(document, "invalid", "offset exceeds result size")
            page = potential[offset:offset + limit]
            document.update(
                status="ambiguous",
                detail=("the retained corpus has no signature information for this name; "
                        "matches are potential name-only correspondence, not verified exact identities"),
                result={"match": "name-only",
                        "matches": [_resolve_row(r) for r in page]})
            _set_page(document, offset, limit, len(page), offset + len(page) < total, total)
            return document
    if kind == "rva" and offset == 0:
        rows = list(connection.execute(
            f"SELECT DISTINCT {_COLUMNS} FROM call_edges e JOIN functions f "
            "ON f.entry_rva = e.caller_rva WHERE e.callsite_rva = ?",
            (f"0x{int(value, 16):016x}",)))
        if len(rows) == 1:
            row = rows[0]
            document.update(status="present", result={"match": "interior", "requested_rva": value,
                "actual_entry_rva": _rva(row["entry_rva_int"]), "relation": "interior-callsite",
                "matches": [_resolve_row(row)]})
            _set_page(document, offset, limit, 1, False, 1)
            return document
        if len(rows) > 1:
            return _status(document, "ambiguous", "multiple recorded callsite owners match")
    if kind == "rva":
        return _status(document, "absent",
                       f"no exact function entry or recorded callsite for {value}")
    if not _complete_signature(value):
        pattern = f"%{value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')}%"
        rows = list(connection.execute(
            f"SELECT {_COLUMNS} FROM functions f WHERE f.name_mangled LIKE ? ESCAPE '\\' "
            "OR f.name_demangled LIKE ? ESCAPE '\\' "
            "ORDER BY f.entry_rva_int, f.entry_rva LIMIT ? OFFSET ?",
            (pattern, pattern, limit + 1, offset)))
        more, page = len(rows) > limit, rows[:limit]
        if page or more:
            document.update(status="ambiguous",
                            result={"match": "partial", "matches": [_resolve_row(r) for r in page]})
            _set_page(document, offset, limit, len(page), more)
            return document
    if offset:
        return _status(document, "invalid", "offset exceeds result size")
    document.update(status="absent", result={"match": "none", "matches": []})
    _set_page(document, offset, limit, 0, False, 0)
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
    if "::" in query and '"' not in query:
        query = f'"{query}"'  # a qualified name, not a column filter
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


def _disassemble(connection: sqlite3.Connection, document: dict, kind: str,
                 value: str, offset: int, limit: int, target: dict) -> dict:
    """Instructions of the pinned executable: one function, or from an address.

    `offset` and `limit` are bytes from the function entry or the address. A page
    ends before the first instruction past `limit`, where the next one continues.
    """
    row, state, count = _one(connection, kind, value)
    if row is None and (kind != "rva" or state == "ambiguous"):
        return _missing(document, state, kind, value, count)
    text_end = int(target["text_rva"]["end"], 16)
    start = row["entry_rva_int"] if row is not None else int(value, 16)
    end = text_end
    if row is not None:
        following = connection.execute(
            "SELECT MIN(entry_rva_int) FROM functions WHERE entry_rva_int > ?",
            (start,)).fetchone()[0]
        end = min(end, following or end)
    if not int(target["text_rva"]["start"], 16) <= start + offset < end:
        return _status(document, "invalid", "the address is outside the code of this target")
    executable = Path(target["default_executable"])
    if not executable.is_file() or sha256_file(executable) != target["sha256"]:
        return _status(document, "unavailable", "the pinned executable is not installed")
    # Enough for the longest instruction that starts inside the page.
    low, high = start + offset, min(start + offset + limit + 15, end)
    base = int(target["image_base"])
    try:
        completed = process.run(
            ["/usr/bin/xcrun", "llvm-objdump", "-d", "--no-show-raw-insn",
             f"--start-address={base + low:#x}",
             f"--stop-address={base + high:#x}", executable], timeout=60)
    except (OSError, TimeoutError) as error:
        return _status(document, "unavailable", f"disassembly failed: {error}")
    if completed.returncode != 0:
        return _status(document, "unavailable",
                       f"disassembly failed: {completed.stderr.strip()[:MAX_EXCERPT_CHARS]}")
    lines = [line for line in completed.stdout.splitlines() if _LISTING.match(line)]
    addresses = [int(line.split()[0].rstrip(":"), 16) - base for line in lines]
    high = next((rva for rva in addresses if rva >= low + limit), high)
    lines = [line for rva, line in zip(addresses, lines) if rva < high]
    with executable.open("rb") as image:
        def constant(match: re.Match) -> str:
            # Code and constants lie at their RVA in the file; writable data is left out.
            rva = int(match[1], 16) - base
            if not text_end <= rva < int(target["constants_end_rva"], 16):
                return match[0]
            image.seek(rva)
            return f"{match[0]} = {image.read(16).hex(' ')}"
        lines = [_OPERAND.sub(constant, line) for line in lines]
    document.update(status="present", result={
        "start_rva": _rva(low), "end_rva": _rva(high),
        "name": (row["name_demangled"] or row["name_mangled"]) if row is not None else None,
        "instructions": "\n".join(" ".join(line.split()) for line in lines)})
    _set_page(document, offset, limit, high - low, high < end, end - start)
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
    if type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
        return _status(document, "invalid", f"offset must be an integer from 0 to {MAX_OFFSET}")
    if limit is None:
        limit = (DISASSEMBLY_BYTES if operation == "disassemble" else
                 DECOMPILE_LIMIT if operation == "decompile" else
                 RESOLVE_SEARCH_LIMIT if operation in ("resolve", "search_text")
                 else COLLECTION_LIMIT)
    maximum = (MAX_DISASSEMBLY_BYTES if operation == "disassemble" else
               MAX_TEXT_CHARS if operation == "decompile" else MAX_ROWS)
    if type(limit) is not int or not 0 < limit <= maximum:
        return _status(document, "invalid", f"limit must be from 1 to {maximum} for {operation}")
    try:
        connection, identity = open_corpus(target_document)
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
        elif operation == "disassemble":
            document = _disassemble(connection, document, kind, value, offset, limit,
                                    target_document)
        else:
            document = _edges(connection, document, kind, value, offset, limit,
                              operation == "callees")
        return document
    except sqlite3.Error as exc:
        return _status(document, "unavailable", f"static corpus query failed: {exc}")
    finally:
        connection.close()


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
    if type(image_base) is not int or image_base != int(target["image_base"]):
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


def _diagnostic(completed) -> str:
    """One short useful line from a failed Ghidra invocation."""
    lines = [line.strip() for text in (completed.stderr, completed.stdout)
             for line in (text or "").splitlines() if line.strip()]
    for line in lines:
        lowered = line.lower()
        if ("error" in lowered or "could not" in lowered or "unable to" in lowered
                or "exception:" in lowered or "read-only" in lowered
                or "refused" in lowered):
            return line[:300]
    return lines[-1][:300] if lines else ""


def _remaining(deadline: float, timeout: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError(f"Ghidra exceeded {timeout}s")
    return remaining


def _invoke(project: dict, headless: Path, request: dict, timeout: float,
            max_bytes: int) -> dict:
    stage_root = os.environ.get("EU4_GHIDRA_TMP") or None
    with tempfile.TemporaryDirectory(prefix="eu4-research-", dir=stage_root) as temporary:
        folder = Path(temporary)
        deadline = time.monotonic() + timeout
        ask, answer = folder / "request.json", folder / "response.json"
        ask.write_text(json.dumps(request), encoding="utf-8")
        staged = folder / "project"
        staged.mkdir()
        for suffix in (".gpr", ".rep"):
            source = project["dir"] / f"{project['name']}{suffix}"
            copied = process.run(
                ["/bin/cp", "-cR", str(source), str(staged / source.name)],
                timeout=_remaining(deadline, timeout), cwd=folder)
            if copied.returncode != 0:
                raise ResearchError(
                    f"could not stage Ghidra project: {_diagnostic(copied)}")
        home, scratch = folder / "home", folder / "tmp"
        home.mkdir()
        scratch.mkdir()
        child_env = dict(os.environ)
        options = child_env.get("JAVA_TOOL_OPTIONS", "").strip()
        options = (options + " " if options else "") + (
            f"-Duser.home={home} -Djava.io.tmpdir={scratch}")
        child_env["JAVA_TOOL_OPTIONS"] = options
        completed = process.run([
            headless, staged, project["name"], "-process",
            project["program"], "-noanalysis", "-readOnly", "-scriptPath",
            SCRIPT_DIR, "-postScript", EMULATION_SCRIPT, ask, answer,
        ], timeout=_remaining(deadline, timeout), cwd=folder, env=child_env)
        if completed.returncode != 0:
            detail = _diagnostic(completed)
            raise ResearchError(f"Ghidra exited with status {completed.returncode}"
                                + (f": {detail}" if detail else ""))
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
    if type(base) is not int or base != int(target["image_base"]):
        raise ResearchError("image_base mismatch")
    if identity["program_name"] != project["program"]:
        raise ResearchError("program_name mismatch")
    if not isinstance(identity["ghidra_version"], str) or not identity["ghidra_version"].strip():
        raise ResearchError("ghidra_version missing")
    return identity


def _metadata_path(project_metadata: Path | None) -> Path:
    return (Path(project_metadata).expanduser().resolve() if project_metadata
            else evidence.root() / "original" / "ghidra_project.json")


def _execute(document: dict, request: dict, target: dict, metadata: Path,
             timeout: float, *, max_bytes: int) -> dict | None:
    """Invoke the pinned Ghidra project and verify the response identity."""
    document["project_metadata"] = str(metadata)
    try:
        project = _load_project(metadata, target)
        document["project_metadata_sha256"] = project["metadata_sha256"]
        raw = _invoke(project, _headless(), request, timeout, max_bytes)
    except TimeoutError:
        document.update(status="timeout", detail=f"Ghidra exceeded {timeout}s")
        return None
    except (OSError, ValueError, ResearchError) as exc:
        document.update(status="unavailable", detail=str(exc))
        return None
    try:
        document["identity"] = _verified_identity(raw, target, project)
    except ResearchError as exc:
        document.update(status="identity_mismatch",
                        detail=f"Ghidra identity does not match: {exc}")
        return None
    return raw


def _emulation_rva(value: object, key: str, pattern: re.Pattern) -> int:
    if not isinstance(value, str) or not pattern.fullmatch(value.strip()):
        raise ResearchError(f"{key} must be a 0x-prefixed RVA")
    return int(value, 16)


def _emulation_request(request: object) -> dict:
    """Admit one bounded original-function experiment request."""
    if not isinstance(request, dict):
        raise ResearchError("emulation request must be an object")
    unknown = sorted(set(request) - EMULATION_KEYS)
    if unknown:
        raise ResearchError(f"unknown emulation request field: {unknown[0]}")
    entry = _emulation_rva(request.get("entry_rva"), "entry_rva", _EMULATION_RVA)
    end = _emulation_rva(request.get("end_rva"), "end_rva", _EMULATION_RVA)
    if end <= entry:
        raise ResearchError("end_rva must follow entry_rva")
    if end - entry > 0x10000:
        raise ResearchError("the emulation window exceeds 0x10000 bytes")
    max_steps = request.get("max_steps")
    if type(max_steps) is not int or not 1 <= max_steps <= 4096:
        raise ResearchError("max_steps must be an integer from 1 to 4096")
    scope = request.get("scope", "instruction_window")
    if scope not in ("instruction_window", "function_invocation"):
        raise ResearchError("scope must be instruction_window or function_invocation")
    normalized = {"entry_rva": f"0x{entry:x}", "end_rva": f"0x{end:x}",
                  "max_steps": max_steps, "scope": scope}
    if scope == "function_invocation":
        return_rva = _emulation_rva(request.get("return_rva"), "return_rva", _ADDRESS_TEXT)
        if entry <= return_rva < end:
            raise ResearchError("return_rva must lie outside the instruction window")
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
        if isinstance(value, str) and _REGISTER_TEXT.fullmatch(value):
            value = int(value[2:], 16) if value[:2].lower() == "0x" else int(value)
        if type(value) is not int or not 0 <= value < 2**64:
            raise ResearchError(f"register {name} has an invalid value")
        normalized_registers[name] = value
    normalized["registers"] = normalized_registers
    records = request.get("regions", [])
    if not isinstance(records, list) or len(records) > 16:
        raise ResearchError("regions must be an array of at most 16 records")
    regions = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ResearchError(f"region {index} must be an object")
        unknown = sorted(set(record) - {"address", "bytes", "size", "fill", "access"})
        if unknown:
            raise ResearchError(f"unknown region {index} field: {unknown[0]}")
        address = record.get("address")
        if (not isinstance(address, str) or not _ADDRESS_TEXT.fullmatch(address.strip())
                or int(address, 16) > _MAX_ADDRESS):
            raise ResearchError(f"region {index} address is invalid")
        entry_record = {"address": f"0x{int(address, 16):x}"}
        has_bytes, has_size = "bytes" in record, "size" in record
        if has_bytes == has_size:
            raise ResearchError(f"region {index} must provide exactly one of bytes or size")
        if has_bytes:
            if "fill" in record:
                raise ResearchError(f"region {index} cannot combine bytes and fill")
            payload = record["bytes"]
            if (not isinstance(payload, str) or not payload or len(payload) % 2
                    or len(payload) // 2 > 0x10000
                    or not re.fullmatch(r"[0-9a-fA-F]+", payload)):
                raise ResearchError(f"region {index} payload is invalid")
            entry_record["bytes"] = payload.lower()
        else:
            size = record["size"]
            if type(size) is not int or not 1 <= size <= 0x10000:
                raise ResearchError(f"region {index} size is invalid")
            fill = record.get("fill", 0)
            if type(fill) is not int or not 0 <= fill <= 255:
                raise ResearchError(f"region {index} fill is invalid")
            entry_record.update(size=size, fill=fill)
        access = record.get("access")
        if access not in ("read", "read_write", "write"):
            raise ResearchError(f"region {index} access is invalid")
        entry_record["access"] = access
        regions.append(entry_record)
    regions.sort(key=lambda record: int(record["address"], 16))
    normalized["regions"] = regions
    if "original" in request:
        original = request["original"]
        if not isinstance(original, dict) or set(original) != {"name", "scope"}:
            raise ResearchError("original must declare exactly name and scope")
        if not isinstance(original.get("name"), str) or not original["name"]:
            raise ResearchError("original.name must be non-empty")
        if original.get("scope") not in ("function", "instruction_window"):
            raise ResearchError("original.scope must be function or instruction_window")
        if original["scope"] == "function" and scope != "function_invocation":
            raise ResearchError("whole-function comparison requires function_invocation scope")
        if original["scope"] == "instruction_window" and scope != "instruction_window":
            raise ResearchError("instruction-window comparison requires instruction_window scope")
        normalized["original"] = {"name": original["name"], "scope": original["scope"]}
    return normalized


def _hex_bytes(value: object, size: int, what: str) -> bytes:
    try:
        data = bytes.fromhex(value)
    except (TypeError, ValueError):
        raise ResearchError(f"the {what} is not valid hex") from None
    if len(data) != size:
        raise ResearchError(f"the {what} is not the declared extent")
    return data


def _admit_emulation(raw: dict, request: dict) -> dict:
    """Admit the requested experiment identity, observations and completion."""
    result = raw.get("result")
    if not isinstance(result, dict):
        raise ResearchError("emulation response has no result object")
    status = result.get("status")
    if status not in ("completed", "step_limit", "unsupported", "execution_error"):
        raise ResearchError(f"emulation produced unknown status {status!r}")
    scope = request["scope"]
    if (result.get("entry_rva"), result.get("end_rva"), result.get("max_steps"),
            result.get("scope")) != (request["entry_rva"], request["end_rva"],
                                     request["max_steps"], scope):
        raise ResearchError("emulation result does not describe the requested experiment")
    executed = result.get("executed_instructions")
    if type(executed) is not int or not 0 <= executed <= request["max_steps"]:
        raise ResearchError("emulation result has an invalid instruction count")
    normal_return = result.get("normal_return")
    if not isinstance(normal_return, bool):
        raise ResearchError("emulation result does not declare its return status")
    if scope == "function_invocation":
        if status == "completed":
            if (result.get("completion") != "function_invocation"
                    or not normal_return):
                raise ResearchError(
                    "the completed function invocation did not report a normal return")
            image_base = raw.get("image_base")
            if type(image_base) is not int:
                raise ResearchError("emulation result has no image base")
            try:
                return_ok = (int(result["return_pc"], 16)
                             == image_base + int(request["return_rva"], 16))
                stack_ok = int(result["exit_rsp"], 16) == int(result["entry_rsp"], 16) + 8
            except (KeyError, TypeError, ValueError):
                raise ResearchError(
                    "emulation result has no return or stack observation") from None
            if not (return_ok and stack_ok):
                raise ResearchError(
                    "the function invocation return PC or stack invariant does not hold")
        elif result.get("completion") != "incomplete":
            raise ResearchError(
                "the incomplete function invocation has an invalid completion")
    elif result.get("completion") != "instruction_window":
        raise ResearchError(
            "the result claims a function invocation outside a function experiment")
    elif status == "completed" and result.get("termination") not in ("boundary", "return"):
        raise ResearchError(
            "the result claims completion without reaching the window boundary "
            "or a normal return")
    access = result.get("access")
    if not isinstance(access, dict) or any(
            type(access.get(key)) is not int for key in ("undeclared", "executable_writes")):
        raise ResearchError("emulation result has an invalid access classification")
    if status == "completed" and access["executable_writes"]:
        raise ResearchError("the function wrote executable memory")
    if status == "completed" and access["undeclared"]:
        raise ResearchError("a completed experiment reported undeclared memory accesses")
    returned_regions = result.get("regions")
    if (not isinstance(returned_regions, list)
            or len(returned_regions) != len(request["regions"])):
        raise ResearchError("emulation result does not describe the declared regions")
    by_address = {}
    for region in returned_regions:
        if (not isinstance(region, dict) or not isinstance(region.get("address"), str)
                or region["address"] in by_address):
            raise ResearchError("a returned region has no unique address")
        by_address[region["address"]] = region
    regions = []
    for requested in request["regions"]:
        region = by_address.pop(requested["address"], None)
        if region is None:
            raise ResearchError("the result omits a requested region")
        size = requested.get("size", len(requested.get("bytes", "")) // 2)
        if region.get("size") != size or region.get("access") != requested["access"]:
            raise ResearchError("a returned region does not match the request")
        pre = _hex_bytes(region.get("pre"), size, "region pre-state")
        _hex_bytes(region.get("post"), size, "region post-state")
        expected = (bytes.fromhex(requested["bytes"]) if "bytes" in requested
                    else bytes([requested["fill"]]) * size)
        if pre != expected:
            raise ResearchError(
                "the returned pre-state does not match the requested initial memory")
        regions.append(region)
    initial_registers = result.get("initial_registers")
    registers = result.get("registers")
    if not isinstance(initial_registers, dict) or not isinstance(registers, dict):
        raise ResearchError("emulation result has no register observations")
    for observations in (initial_registers, registers):
        for name in ("RDI", "RSP", "RIP"):
            if not isinstance(observations.get(name), str):
                raise ResearchError(f"emulation result has no {name} observation")
    for name, expected in request["registers"].items():
        observed = initial_registers.get(name)
        if not isinstance(observed, str):
            raise ResearchError(f"the result omits requested initial register {name}")
        try:
            actual = int(observed, 16)
        except ValueError:
            raise ResearchError(f"initial register {name} is not comparable") from None
        if actual != expected:
            raise ResearchError(
                f"the observed initial register {name} does not match the request")
    tool = result.get("tool")
    if not isinstance(tool, dict) or tool.get("name") != "ghidra-pcode-emulator":
        raise ResearchError("emulation result has no emulator identity")
    unsupported = result.get("unsupported", [])
    if not isinstance(unsupported, list):
        raise ResearchError("emulation result has an invalid unsupported list")
    if "original" in request:
        witness = result.get("function")
        expected = request["original"]
        if not isinstance(witness, dict) or witness.get("name") != expected["name"]:
            raise ResearchError("the declared original function identity does not match the resolved function")
        if witness.get("entry_rva") != request["entry_rva"]:
            raise ResearchError("the resolved original function does not match the declared entry")
        body = witness.get("body")
        if not isinstance(body, list) or not body:
            raise ResearchError("the resolved original function has no body")
        try:
            ranges = [(int(item["start_rva"], 16), int(item["end_rva"], 16)) for item in body]
        except (KeyError, TypeError, ValueError):
            raise ResearchError("the resolved original function body is malformed") from None
        entry, end = int(request["entry_rva"], 16), int(request["end_rva"], 16)
        if not any(start <= entry and end <= stop for start, stop in ranges):
            raise ResearchError("the declared window is not inside the resolved original function")
        if expected["scope"] == "function" and ranges != [(entry, end)]:
            raise ResearchError("the declared window is not the whole resolved function")
        admitted_function = {"name": witness["name"], "entry_rva": witness["entry_rva"],
                             "body": [{"start_rva": f"0x{start:x}", "end_rva": f"0x{stop:x}"}
                                      for start, stop in ranges]}
    else:
        admitted_function = None
    admitted = dict(result)
    if admitted_function is not None:
        admitted["function"] = admitted_function
    admitted["status"] = {"step_limit": "incomplete"}.get(status, status)
    admitted["regions"] = regions
    return admitted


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
        target_document, image_base = _target()
    except ResearchError as exc:
        document.update(status="unavailable", detail=str(exc))
        return document
    raw = _execute(document, normalized, target_document,
                   _metadata_path(project_metadata), timeout,
                   max_bytes=MAX_EMULATION_BYTES)
    if raw is None:
        return document
    if raw.get("status") in ("invalid_request", "unavailable") and isinstance(raw.get("detail"), str):
        document.update(status="invalid" if raw["status"] == "invalid_request" else "unavailable",
                        detail=raw["detail"])
        return document
    try:
        document["result"] = _admit_emulation(raw, normalized)
    except ResearchError as exc:
        document.update(status="unavailable", detail=str(exc))
        return document
    document.update(status=document["result"]["status"], image_base=image_base,
                    request=normalized)
    return document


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
        except evidence.EvidenceError as exc:
            print(f"research: {exc}", file=sys.stderr)
            return 2
        try:
            destination.mkdir(parents=True, exist_ok=True)
            with (destination / "query.json").open("x", encoding="utf-8") as file:
                file.write(payload + "\n")
        except FileExistsError as exc:
            print(f"research: retained output is no longer fresh: {exc}", file=sys.stderr)
            return 2
        except OSError as exc:
            return evidence.unavailable(f"retained output is unavailable: {exc}")
    sys.stdout.write(payload + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
