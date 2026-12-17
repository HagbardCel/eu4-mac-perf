import io
import json
import os
from pathlib import Path
import sqlite3
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import support
from tools import evidence, research

TARGET = research.load_target()
SHA = TARGET["sha256"]

SCHEMA = """
CREATE TABLE provenance (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE functions (
  entry_rva TEXT PRIMARY KEY, entry_rva_int INTEGER NOT NULL, kind TEXT NOT NULL,
  name_mangled TEXT, name_demangled TEXT, namespace TEXT,
  instruction_count INTEGER, decoded_instruction_bytes INTEGER,
  decompile_status TEXT, primary_subsystem TEXT, confidence TEXT, tags_json TEXT);
CREATE TABLE pseudocode (entry_rva TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE VIRTUAL TABLE pseudocode_fts USING fts5(entry_rva UNINDEXED, body);
CREATE TABLE call_edges (
  id INTEGER PRIMARY KEY, callsite_rva TEXT NOT NULL, caller_rva TEXT,
  callee_internal_rva TEXT, callee_external_symbol TEXT,
  ultimate_external_symbol TEXT, resolution TEXT NOT NULL);
CREATE INDEX idx_functions_mangled ON functions(name_mangled);
CREATE INDEX idx_functions_demangled ON functions(name_demangled);
CREATE INDEX idx_edges_caller ON call_edges(caller_rva);
CREATE INDEX idx_edges_callee ON call_edges(callee_internal_rva);
"""


def _function(rva, name, demangled=None, *, kind="internal", status="success",
              instructions=2, decoded=4):
    return (rva, kind, name, demangled or name, "Global", instructions, decoded, status)


FUNCTIONS = [
    _function("0x1000", "_Exact", "Exact::Name()", instructions=21, decoded=75),
    _function("0x1200", "_SharedA", "Shared::Name()"),
    _function("0x1300", "_SharedB", "Shared::Name()"),
    _function("0x1400", "Foo_Bar"), _function("0x1500", "FooXBar"),
    _function("0x1600", "rate100%"), _function("0x1700", "rate100X"),
    _function("0x1800", "Part"), _function("0x1900", "Part0"),
    _function("0x2100", "_Caller", "Caller::Run()"),
    _function("0x3000", "_Target", "Target::Run()"),
    _function("0x9000", "_LongToken"),
    _function("0x5000", "_Failed", "Failed::Decompile()", status="failed"),
    _function("0x6000", "_Thunk", kind="thunk", status=None),
]
BODIES = {
    "0x1000": "void Exact::Name() {\n  _glBindTexture(0xde1, 0);\n}\n",
    "0x3000": "void Target::Run() { glBindTexture(0xde1, 0); "
              "glTexParameteri(0xde1, 0x2801, 1); }",
    "0x9000": "void _LongToken() { glBindTexture(" + "A" * 2000 + "); }",
}
EDGES = [
    ("0x2101", "0x2100", "0x3000", None, None, "direct_internal"),
    ("0x2102", "0x2100", "0x3000", None, None, "direct_internal"),
    ("0x3001", "0x3000", "0x2100", None, None, "direct_internal"),
    ("0x3002", "0x3000", None, "_glBindTexture", "_glBindTexture", "thunk"),
    ("0x3003", "0x3000", None, "_glBindTextureThunk", "_glBindTexture", "thunk"),
    ("0x3004", "0x3000", None, None, None, "unresolved_other"),
]


def _stored(rva):
    return f"0x{int(rva, 16):016x}"


def _write_corpus(root, *, executable_sha=SHA, bundle="bundle-digest",
                  stored_bundle=None):
    directory = root / "corpus"
    directory.mkdir(parents=True)
    connection = sqlite3.connect(directory / "index.sqlite")
    connection.executescript(SCHEMA)
    for rva, kind, mangled, demangled, namespace, instructions, decoded, status in FUNCTIONS:
        stored = _stored(rva)
        connection.execute(
            "INSERT INTO functions VALUES (?,?,?,?,?,?,?,?,?,NULL,NULL,NULL)",
            (stored, int(rva, 16), kind, mangled, demangled, namespace,
             instructions, decoded, status))
        if status == "success":
            body = BODIES.get(rva, f"void {mangled}() {{ return; }}")
            connection.execute("INSERT INTO pseudocode VALUES (?,?)", (stored, body))
            connection.execute("INSERT INTO pseudocode_fts VALUES (?,?)", (stored, body))
    connection.executemany(
        "INSERT INTO call_edges (callsite_rva, caller_rva, callee_internal_rva, "
        "callee_external_symbol, ultimate_external_symbol, resolution) VALUES (?,?,?,?,?,?)",
        [(_stored(site), _stored(caller), _stored(callee) if callee else None,
          external, ultimate, resolution)
         for site, caller, callee, external, ultimate, resolution in EDGES])
    provenance = {"binary_sha256": executable_sha, "baseline_revision": "fixture",
                  "inventory_digest": "inventory-digest",
                  "inventory_bundle_digest": stored_bundle or bundle}
    connection.executemany("INSERT INTO provenance VALUES (?,?)", provenance.items())
    connection.commit()
    connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    connection.close()
    (directory / "provenance.json").write_text(json.dumps({
        **provenance, "inventory_bundle_digest": bundle}), encoding="utf-8")
    for name in ("index.sqlite-wal", "index.sqlite-shm"):
        (directory / name).unlink(missing_ok=True)
    return directory


class ResearchRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.root = support.scratch(self)
        self.corpus = _write_corpus(self.root)
        self.enterContext(mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(self.corpus)}))

    def _q(self, operation, target, **kwargs):
        return research.query(operation, target, **kwargs)

    def _rvas(self, document):
        return [row["entry_rva"] for row in document["result"]["matches"]]

    def test_resolution_modes_and_canonical_rvas(self):
        exact = self._q("resolve", "Exact::Name()")
        row = exact["result"]["matches"][0]
        self.assertEqual((exact["status"], exact["query"], exact["identity"]["executable_sha256"],
                          exact["result"]["match"], row["entry_rva"], row["name_mangled"],
                          row["name_demangled"], row["decompile_status"], row["has_pseudocode"]),
                         ("present", {"kind": "name", "value": "Exact::Name()"}, SHA, "exact",
                          "0x1000", "_Exact", "Exact::Name()", "success", True))
        for target, status, match, rvas in (
                ("_Exact", "present", "exact", ["0x1000"]),
                ("0X0000000000001000", "present", "rva", ["0x1000"]),
                ("Shared::Name()", "ambiguous", "exact", ["0x1200", "0x1300"]),
                ("Foo_B", "ambiguous", "partial", ["0x1400"]), ("100%", "ambiguous", "partial", ["0x1600"]),
                ("Exact::N", "ambiguous", "partial", ["0x1000"]),
                ("Part", "present", "exact", ["0x1800"]), ("_Missing", "absent", "none", [])):
            with self.subTest(target=target):
                document = self._q("resolve", target)
                self.assertEqual((document["status"], document["result"]["match"],
                                  self._rvas(document)), (status, match, rvas))

    def test_function_metadata_and_decompile_states(self):
        self.assertEqual(self._q("function", "Exact::Name()")["result"], {
            "entry_rva": "0x1000", "name_mangled": "_Exact", "name_demangled": "Exact::Name()",
            "namespace": "Global", "kind": "internal", "instruction_count": 21,
            "decoded_instruction_bytes": 75, "decompile_status": "success", "has_pseudocode": True})
        failed = self._q("function", "0x5000")["result"]
        self.assertEqual((failed["decompile_status"], failed["has_pseudocode"]), ("failed", False))
        for target, status, count in (("Shared::Name()", "ambiguous", 2), ("0x9999", "absent", 0)):
            with self.subTest(target=target):
                document = self._q("function", target)
                self.assertEqual((document["status"], document["result"], document["match_count"]),
                                 (status, None, count))
        body = BODIES["0x1000"]
        full = self._q("decompile", "Exact::Name()")
        self.assertEqual((full["status"], full["result"]["pseudocode"], full["result"]["entry_rva"],
                          full["result"]["decompile_status"], full["limit"], full["returned"],
                          full["total"], full["next_offset"]),
                         ("present", body, "0x1000", "success", 8000, len(body), len(body), None))
        page = self._q("decompile", "0x1000", offset=5, limit=6)
        self.assertEqual((page["result"]["pseudocode"], page["returned"], page["next_offset"],
                          page["total"]), (body[5:11], 6, 11, len(body)))
        end = self._q("decompile", "0x1000", offset=len(body))
        beyond = self._q("decompile", "0x1000", offset=len(body) + 1)
        self.assertEqual((end["status"], end["result"]["pseudocode"], end["returned"], end["next_offset"],
                          beyond["status"]), ("present", "", 0, None, "invalid"))
        for target, status, decompile_status in (("0x5000", "not_decompiled", "failed"),
                ("0x6000", "not_decompiled", None), ("Shared::Name()", "ambiguous", None),
                ("_Missing", "absent", None)):
            with self.subTest(target=target):
                document = self._q("decompile", target)
                self.assertEqual(document["status"], status)
                if status == "not_decompiled":
                    self.assertEqual((document["result"]["decompile_status"],
                                      document["result"]["has_pseudocode"],
                                      "pseudocode" in document["result"]),
                                     (decompile_status, False, False))

    def test_search_text_is_bounded_and_handles_malformed_fts(self):
        found = self._q("search_text", "glBindTexture")
        self.assertEqual((found["status"], found["limit"]), ("present", 20))
        self.assertTrue(found["result"]["matches"])
        for row in found["result"]["matches"]:
            self.assertEqual(set(row), {"entry_rva", "name_mangled", "name_demangled", "excerpt"})
            self.assertIn("glBindTexture", row["excerpt"])
            self.assertLessEqual(len(row["excerpt"]), research.MAX_EXCERPT_CHARS)
        self.assertEqual(self._rvas(self._q("search_text", "glBindTexture AND glTexParameteri")),
                         ["0x3000"])
        for expression in ("glBindTexture AND", "Exact::Name", "foo-bar", '"unterminated', "*",
                           '"x.y":hello', '"x.y" : hello', '{"x.y" body}:hello'):
            with self.subTest(expression=expression):
                malformed = self._q("search_text", expression)
                self.assertEqual((malformed["status"], malformed["result"],
                                  "FTS5" in malformed["detail"]), ("invalid", None, True))
        self.assertEqual(self._q("search_text", "unlikelytoken")["status"], "absent")
        self.assertEqual(self._q("search_text", "x" * 513)["status"], "invalid")
        with mock.patch.object(research, "MAX_RESPONSE_BYTES",
                               len(json.dumps(self._q("resolve", "Exact::Name()"), separators=(",", ":")))), \
                redirect_stdout(buffer := io.StringIO()):
            self.assertEqual(research.main(["resolve", "Exact::Name()"]), 0)
        self.assertEqual(json.loads(buffer.getvalue())["status"], "invalid")
        with mock.patch.object(research, "_search_text",
                               side_effect=sqlite3.OperationalError("database disk image is malformed")):
            document = self._q("search_text", "glBindTexture")
        self.assertEqual((document["status"], document["result"]), ("unavailable", None))

    def test_call_edges_preserve_callsites_and_resolution(self):
        callers = self._q("callers", "Target::Run()")
        self.assertEqual((callers["status"], callers["result"]["entry_rva"], callers["result"]["name"],
                          callers["result"]["granularity"]),
                         ("present", "0x3000", "Target::Run()", "callsite"))
        self.assertEqual([(r["callsite_rva"], r["caller_rva"], r["caller_name"],
                           r["resolution"]) for r in callers["result"]["callers"]],
                         [("0x2101", "0x2100", "Caller::Run()", "direct_internal"),
                          ("0x2102", "0x2100", "Caller::Run()", "direct_internal")])
        callees = self._q("callees", "0x3000")
        self.assertEqual(callees["result"]["granularity"], "callsite")
        edges = {row["callsite_rva"]: row for row in callees["result"]["callees"]}
        internal = edges["0x3001"]
        self.assertEqual((internal["callee_rva"], internal["callee_name"], internal["external_symbol"],
                          internal["ultimate_external_symbol"], internal["resolution"]),
                         ("0x2100", "Caller::Run()", None, None, "direct_internal"))
        self.assertEqual(tuple(edges[key][field] for key, field in (
            ("0x3002", "external_symbol"), ("0x3002", "ultimate_external_symbol"),
            ("0x3003", "external_symbol"), ("0x3003", "ultimate_external_symbol"),
            ("0x3004", "resolution"), ("0x3004", "callee_rva"), ("0x3004", "external_symbol"))),
            ("_glBindTexture", "_glBindTexture", "_glBindTextureThunk", "_glBindTexture",
             "unresolved_other", None, None))
        self.assertEqual(self._q("callers", "0x5000")["result"]["callers"], [])
        self.assertEqual(self._q("callers", "0x9999")["status"], "absent")

    def test_pagination_is_stable_and_complete(self):
        first = self._q("resolve", "rate100", limit=1)
        second = self._q("resolve", "rate100", offset=first["next_offset"], limit=1)
        self.assertEqual((first["status"], first["result"]["match"], first["returned"],
                          first["next_offset"], second["returned"], second["next_offset"],
                          self._rvas(first) + self._rvas(second)),
                         ("ambiguous", "partial", 1, 1, 1, None, ["0x1600", "0x1700"]))
        self.assertEqual(self._q("resolve", "rate100", limit=1), first)
        exact = self._q("resolve", "Shared::Name()", offset=1, limit=1)
        self.assertEqual((exact["status"], exact["total"], exact["returned"], exact["next_offset"],
                          self._rvas(exact)), ("ambiguous", 2, 1, None, ["0x1300"]))
        callers = self._q("callers", "0x3000", limit=1)
        callers_next = self._q("callers", "0x3000", offset=1, limit=1)
        self.assertEqual([callers["returned"], callers["next_offset"],
                          callers["result"]["callers"][0]["callsite_rva"],
                          callers_next["result"]["callers"][0]["callsite_rva"],
                          callers_next["next_offset"]], [1, 1, "0x2101", "0x2102", None])
        body, parts, offset = BODIES["0x1000"], [], 0
        while offset is not None:
            page = self._q("decompile", "0x1000", offset=offset, limit=7)
            parts.append(page["result"]["pseudocode"])
            offset = page["next_offset"]
        self.assertEqual("".join(parts), body)
        search = self._q("search_text", "glBindTexture", limit=1)
        search_next = self._q("search_text", "glBindTexture", offset=1, limit=1)
        self.assertEqual((search["returned"], search["next_offset"]), (1, 1))
        self.assertNotEqual(self._rvas(search), self._rvas(search_next))
        self.assertEqual(search, self._q("search_text", "glBindTexture", limit=1))

    def test_corpus_binding_identity_and_read_only(self):
        self.assertEqual((self._q("callers", "0x3000")["limit"], self._q("resolve", "x")["limit"]),
                         (100, 20))
        before = {path.name: path.read_bytes() for path in self.corpus.iterdir()}
        for operation, target in (("resolve", "Exact::Name()"), ("decompile", "0x1000"),
                                  ("search_text", "glBindTexture"), ("callers", "0x3000")):
            self._q(operation, target)
        after = {path.name: path.read_bytes() for path in self.corpus.iterdir()}
        self.assertEqual((after, {"index.sqlite-wal", "index.sqlite-shm"} & set(after)),
                         (before, set()))
        with self.assertRaises(evidence.EvidenceError): evidence.admit_output(self.corpus / "retained")
        if (alias := self.corpus.parent / self.corpus.name.upper()).exists() and alias.samefile(self.corpus):
            with self.assertRaises(evidence.EvidenceError): evidence.admit_output(alias / "retained")
        connection, identity = research._open_corpus(TARGET)
        self.assertEqual(identity["inventory_bundle_digest"], "bundle-digest")
        with self.assertRaises(sqlite3.OperationalError):
            connection.execute("CREATE TABLE injected (id INTEGER)")
        connection.close()
        for configured, detail in ((str(self.root / "missing"), "unavailable"),
                                   ("", "absolute"), ("relative/corpus", "absolute")):
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": configured}):
                document = self._q("resolve", "Exact::Name()")
            self.assertEqual((document["status"], detail in document["detail"]), ("unavailable", True))
        self.assertFalse((self.root / "missing").exists())
        for name, wal, status in (("wal", b"pending", "unavailable"), ("zero", b"", "present")):
            directory = _write_corpus(self.root / name)
            (directory / "index.sqlite-wal").write_bytes(wal)
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
                document = self._q("resolve", "Exact::Name()")
            self.assertEqual((document["status"], bool(wal) and "WAL" in document["detail"]),
                             (status, bool(wal)))
        for name in ("index.sqlite", "provenance.json"):
            (directory / name).unlink()
            (directory / name).symlink_to(self.root / "wal" / name)
        with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
            self.assertEqual(self._q("resolve", "Exact::Name()")["status"], "unavailable")
        for name, options, detail in (("wrong", {"executable_sha": "0" * 64}, "executable identity"),
                                      ("stale", {"bundle": "new", "stored_bundle": "old"},
                                       "inventory_bundle_digest")):
            directory = _write_corpus(self.root / name, **options)
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
                document = self._q("resolve", "Exact::Name()")
            self.assertEqual((document["status"], document["result"]), ("identity_mismatch", None))
            self.assertIn(detail, document["detail"])
        evidence_root = self.root / "evidence"
        (evidence_root / "original").mkdir(parents=True)
        self.corpus.rename(evidence_root / "original" / "static-research")
        with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence_root)}):
            os.environ.pop("EU4_RESEARCH_CORPUS", None)
            self.assertEqual(self._q("resolve", "Exact::Name()")["status"], "present")

    def test_invalid_queries_and_cli_are_structured(self):
        for value in ("", "0x-1", "0x10000000000000000"):
            with self.subTest(value=value):
                document = self._q("resolve", value)
                self.assertEqual((document["status"], document["result"]), ("invalid", None))
        for kwargs in ({"offset": -1}, {"offset": research.MAX_OFFSET + 1},
                       {"limit": 0}, {"limit": research.MAX_ROWS + 1}):
            with self.subTest(**kwargs):
                self.assertEqual(self._q("callers", "0x3000", **kwargs)["status"], "invalid")
        self.assertEqual((self._q("decompile", "0x1000", limit=research.MAX_TEXT_CHARS + 1)["status"],
                          self._q("resolve", "_Missing", offset=2)["status"]), ("invalid", "invalid"))
        self.assertEqual(self._q("resolve", "é" * 1984)["status"], "absent")
        oversized = self._q("resolve", "é" * 300_000)
        self.assertEqual((oversized["status"], oversized["result"],
                          len(json.dumps(oversized)) < research.MAX_RESPONSE_BYTES), ("invalid", None, True))
        with self.assertRaises(ValueError):
            self._q("unknown", "x")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = research.main(["search_text", "glBindTexture AND"])
        document = json.loads(buffer.getvalue())
        self.assertEqual((code, document["status"], document["diagnostic"],
                          document["source"]["workspace"]), (0, "invalid", True, str(support.REPO_ROOT)))


    def test_retained_output(self):
        document = {"operation": "resolve", "query": {"kind": "name", "value": "f"},
                    "status": "present", "identity": {"program_name": "eu4"},
                    "result": {"matches": []}}
        invoke = lambda d: research.main(["resolve", "f", "--out", str(d)])
        with mock.patch.object(research, "_query", return_value=document) as query, \
                mock.patch("sys.stdout"), mock.patch("sys.stderr"):
            allowed = self.root / "retained"
            self.assertEqual(invoke(allowed), 0)
            retained = json.loads((allowed / "query.json").read_text())
            self.assertEqual(retained.pop("source")["workspace"], str(support.REPO_ROOT))
            self.assertEqual(retained, {**document, "diagnostic": True})
            evidence_root = self.root / "evidence"
            (evidence_root / "original").mkdir(parents=True)
            query.reset_mock()
            with mock.patch.dict(os.environ, {"EU4_EVIDENCE_ROOT": str(evidence_root)}):
                self.assertEqual(invoke(evidence_root / "original/x"), 2)
                query.assert_not_called()
            self.assertFalse((evidence_root / "original/x").exists())
            destination = self.root / "race"
            def create(*args, **kwargs):
                destination.mkdir()
                (destination / "query.json").write_text("existing")
                return document
            query.side_effect = create
            self.assertEqual(invoke(destination), 2)
            self.assertEqual((destination / "query.json").read_text(), "existing")

