import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest import mock

from tests import support
from tools import emulate, evidence, research

TARGET = research.load_target()
SHA = TARGET["sha256"]
UNUSABLE = (evidence.EvidenceError, research.ResearchError)
BASE = int(TARGET["image_base"])
ENTRY = "0x15ec36a"
EMULATION = {"entry_rva": "0x15ed175", "end_rva": "0x15ed182", "max_steps": 64,
             "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                          "access": "read_write"}]}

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
    _function("0x7000", "_OverloadInt", "Overload::Foo(int)"),
    _function("0x7100", "_OverloadEmpty", "Overload::Foo()"),
    _function("0x7200", "_OnlyEmpty", "OnlyEmpty::Foo()"),
    _function("0x7300", "_IncompleteCall", "Incomplete::Call"),
    _function("0x7400", "_QualifiedConst", "Qualified::Run() const"),
    _function("0x7500", "_QualifiedPlain", "Qualified::Run()"),
    _function("0x7600", "SetAll", "SShaderOpenGL::SetAll"),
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
                  stored_bundle=None, functions=None):
    directory = root / "corpus"
    directory.mkdir(parents=True)
    connection = sqlite3.connect(directory / "index.sqlite")
    connection.executescript(SCHEMA)
    for rva, kind, mangled, demangled, namespace, instructions, decoded, status in (
            FUNCTIONS if functions is None else functions):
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
        self.enterContext(mock.patch.object(
            research, "_headless", side_effect=AssertionError("static retrieval launched Ghidra")))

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
        self.assertEqual(self._rvas(self._q("search_text", "Exact::Name")), ["0x1000"])
        for expression in ("glBindTexture AND", "foo-bar", '"unterminated', "*",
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

    def test_interior_callsite_resolution_and_signature_forms(self):
        interior = self._q("resolve", "0x2101")
        self.assertEqual(interior["status"], "present")
        result = interior["result"]
        self.assertEqual(
            (result["match"], result["requested_rva"], result["actual_entry_rva"],
             result["relation"], result["matches"][0]["entry_rva"]),
            ("interior", "0x2101", "0x2100", "interior-callsite", "0x2100"))
        self.assertEqual(self._q("resolve", "0x1005")["status"], "absent")
        self.assertEqual(self._q("resolve", "0x2101", offset=1)["status"], "absent")
        for target in ("Exact::Name(int)", "Shared::Name(int)"):
            with self.subTest(target=target):
                document = self._q("resolve", target)
                self.assertEqual((document["status"], document["result"]["match"],
                                  self._rvas(document)), ("absent", "none", []))

    def test_overload_precedence_incomplete_names_and_qualifiers(self):
        for target, status, match, rvas in (
                ("Overload::Foo(int)", "present", "exact", ["0x7000"]),
                ("Overload::Foo()", "present", "exact", ["0x7100"]),
                ("OnlyEmpty::Foo(int)", "absent", "none", []),
                ("Incomplete::Call", "present", "exact", ["0x7300"]),
                ("Incomplete::Call(int)", "ambiguous", "name-only", ["0x7300"]),
                ("Qualified::Run() const", "present", "exact", ["0x7400"]),
                ("Qualified::Run()", "present", "exact", ["0x7500"]),
                ("Qualified::Run() volatile", "absent", "none", []),
                ("SetAll", "present", "exact", ["0x7600"]),
                ("SShaderOpenGL::SetAll", "present", "exact", ["0x7600"]),
                ("SShaderOpenGL::SetAll(int)", "ambiguous", "name-only", ["0x7600"])):
            with self.subTest(target=target):
                document = self._q("resolve", target)
                self.assertEqual((document["status"], document["result"]["match"],
                                  self._rvas(document)), (status, match, rvas))
        name_only = self._q("resolve", "Incomplete::Call(int)")
        self.assertIn("not verified exact identities", name_only["detail"])
        potential = self._q("function", "Incomplete::Call(int)")
        self.assertEqual((potential["status"], potential["result"]), ("ambiguous", None))
        despite = self._q("decompile", "OnlyEmpty::Foo(int)")
        self.assertEqual((despite["status"], despite["result"]), ("absent", None))
        selected = self._q("resolve", "Overload::Foo(int)")
        self.assertEqual([row["name_demangled"] for row in selected["result"]["matches"]],
                         ["Overload::Foo(int)"])

    def test_qualifier_mismatch_does_not_fall_back_to_partial_match(self):
        root = support.scratch(self)
        rows = [row for row in FUNCTIONS if row[0] != "0x7500"]
        corpus = _write_corpus(root, functions=rows)
        with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(corpus)}):
            self.assertEqual(self._q("resolve", "Qualified::Run()")["status"], "absent")
            exact = self._q("resolve", "Qualified::Run() const")
            self.assertEqual((exact["status"], exact["result"]["match"],
                              self._rvas(exact)), ("present", "exact", ["0x7400"]))
            fragment = self._q("resolve", "Qualified::Run")
            self.assertEqual((fragment["status"], fragment["result"]["match"],
                              self._rvas(fragment)),
                             ("ambiguous", "partial", ["0x7400"]))

    def test_disassembly_stays_inside_the_function_of_the_pinned_executable(self):
        executable = self.root / "eu4"
        # A double constant right after the code, and a writable value after it.
        image = bytes(0x9800) + struct.pack("<2d", 1.0, 2.0) + b"writable"
        executable.write_bytes(image)
        target = {**TARGET, "default_executable": str(executable),
                  "sha256": hashlib.sha256(image).hexdigest(),
                  "text_rva": {"start": "0x1000", "end": "0x9800"},
                  "constants_end_rva": "0x9810"}
        corpus = _write_corpus(self.root / "pinned", executable_sha=target["sha256"])
        commands = []

        def objdump(command, **_):
            commands.append(command)
            return subprocess.CompletedProcess(command, 0, "eu4:\tfile format\n" + "".join(
                f"{BASE + rva:x}:\t{text}\n" for rva, text in (
                    (0x1000, "pushq\t%rbp"),
                    (0x1004, "movsd\t0x1(%rip), %xmm5  ## 0x100009800 <_s>"),
                    (0x100b, "leaq\t0x1(%rip), %rax  ## 0x100009810 <_g>"),
                    (0x100d, "popq\t%rbp"))
                if f"--start-address={BASE + rva:#x}" >= command[-3]), "")

        with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(corpus)}), \
                mock.patch.object(research, "load_target", return_value=target), \
                mock.patch.object(research.process, "run", objdump):
            whole = self._q("disassemble", "Exact::Name()", limit=4096)
            # The next function entry ends the range, whatever was asked for.
            self.assertEqual((whole["result"]["start_rva"], whole["result"]["end_rva"],
                              whole["result"]["instructions"]),
                             ("0x1000", "0x1200", "100001000: pushq %rbp\n"
                              "100001004: movsd 0x1(%rip), %xmm5 ## 0x100009800 <_s>"
                              " = 00 00 00 00 00 00 f0 3f 00 00 00 00 00 00 00 40\n"
                              "10000100b: leaq 0x1(%rip), %rax ## 0x100009810 <_g>\n"
                              "10000100d: popq %rbp"))
            self.assertIn(f"--stop-address={BASE + 0x1200:#x}", commands[-1])
            # A page never ends, and the next never starts, inside an instruction.
            inside = self._q("disassemble", "0x1004", limit=8)
            self.assertEqual((inside["result"]["end_rva"], inside["next_offset"],
                              len(inside["result"]["instructions"].splitlines())),
                             ("0x100d", 9, 2))
            self.assertEqual(self._q("disassemble", "0x400")["status"], "invalid")
            self.assertEqual(self._q("disassemble", "0x1000", limit=4097)["status"], "invalid")
            executable.write_bytes(b"patched")
            self.assertEqual(self._q("disassemble", "0x1000")["status"], "unavailable")
            self.assertEqual(len(commands), 2)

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
        def preflight():
            corpus = evidence.research_corpus()
            connection, _ = research.open_corpus(TARGET, corpus)
            connection.close()
            return corpus

        self.assertEqual((self._q("callers", "0x3000")["limit"], self._q("resolve", "x")["limit"]),
                         (100, 20))
        before = {path.name: path.read_bytes() for path in self.corpus.iterdir()}
        self.assertEqual(preflight(), self.corpus.resolve())
        with mock.patch.object(research.process, "run",
                               side_effect=AssertionError("static retrieval launched a process")):
            for operation, target in (("resolve", "Exact::Name()"), ("decompile", "0x1000"),
                                      ("search_text", "glBindTexture"), ("callers", "0x3000")):
                self._q(operation, target)
        after = {path.name: path.read_bytes() for path in self.corpus.iterdir()}
        self.assertEqual((after, {"index.sqlite-wal", "index.sqlite-shm"} & set(after)),
                         (before, set()))
        with self.assertRaises(evidence.EvidenceError): evidence.admit_output(self.corpus / "retained")
        if (alias := self.corpus.parent / self.corpus.name.upper()).exists() and alias.samefile(self.corpus):
            with self.assertRaises(evidence.EvidenceError): evidence.admit_output(alias / "retained")
        connection, identity = research.open_corpus(TARGET)
        self.assertEqual(identity["inventory_bundle_digest"], "bundle-digest")
        with self.assertRaises(sqlite3.OperationalError):
            connection.execute("CREATE TABLE injected (id INTEGER)")
        connection.close()
        for configured, detail in ((str(self.root / "missing"), "unavailable"),
                                   ("", "absolute"), ("relative/corpus", "absolute")):
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": configured}):
                document = self._q("resolve", "Exact::Name()")
                with self.assertRaisesRegex(UNUSABLE, detail):
                    preflight()
            self.assertEqual((document["status"], detail in document["detail"]), ("unavailable", True))
        self.assertFalse((self.root / "missing").exists())
        for name, wal, status in (("wal", b"pending", "unavailable"), ("zero", b"", "present")):
            directory = _write_corpus(self.root / name)
            (directory / "index.sqlite-wal").write_bytes(wal)
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
                document = self._q("resolve", "Exact::Name()")
                if wal:
                    with self.assertRaisesRegex(UNUSABLE, "WAL"):
                        preflight()
            self.assertEqual((document["status"], bool(wal) and "WAL" in document["detail"]),
                             (status, bool(wal)))
        for name in ("index.sqlite", "provenance.json"):
            (directory / name).unlink()
            (directory / name).symlink_to(self.root / "wal" / name)
        with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
            self.assertEqual(self._q("resolve", "Exact::Name()")["status"], "unavailable")
            with self.assertRaisesRegex(UNUSABLE, "regular files required"):
                preflight()
        for name, options, detail in (("wrong", {"executable_sha": "0" * 64}, "executable identity"),
                                      ("stale", {"bundle": "new", "stored_bundle": "old"},
                                       "inventory_bundle_digest")):
            directory = _write_corpus(self.root / name, **options)
            with mock.patch.dict(os.environ, {"EU4_RESEARCH_CORPUS": str(directory)}):
                document = self._q("resolve", "Exact::Name()")
                with self.assertRaisesRegex(UNUSABLE, detail):
                    preflight()
            self.assertEqual((document["status"], document["result"]), ("identity_mismatch", None))
            self.assertIn(detail, document["detail"])
        checkout = self.root / "checkout"
        checkout.mkdir()
        os.environ.pop("EU4_RESEARCH_CORPUS", None)
        with mock.patch.object(evidence, "REPO_ROOT", checkout):
            with self.assertRaisesRegex(UNUSABLE, "unavailable"):
                preflight()
            self.corpus.rename(checkout / "static-research")
            self.assertEqual(preflight(), (checkout / "static-research").resolve())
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


class ResearchEmulationTests(unittest.TestCase):
    def setUp(self):
        self.root = support.scratch(self)
        self.project = self.root / "project"
        self.project.mkdir()
        (self.project / "EU4_test.gpr").write_text("")
        (self.project / "EU4_test.rep").mkdir()
        self.metadata = self.root / "ghidra_project.json"
        self._metadata()
        self.enterContext(mock.patch.object(
            research, "_headless", return_value=Path("/fake/analyzeHeadless")))
        self.runner = self.enterContext(mock.patch.object(research.process, "run"))
        self.request = None

    def _metadata(self, **changes):
        self.metadata.write_text(json.dumps({
            "project_dir": str(self.project), "project_name": "EU4_test",
            "program_name": "eu4", "image_base": BASE} | changes), encoding="utf-8")

    def _response(self, status="present", result=None, **fields):
        return {"program_name": "eu4", "image_base": BASE, "executable_sha256": SHA,
                "ghidra_version": "12.2", "status": status, "result": result} | fields

    def _invoke(self, call, raw, *, exit_code=0, raise_timeout=False,
                stdout="", stderr=""):
        self.runner.reset_mock()
        self.request = None
        self.analyze = None

        def fake(command, **options):
            command = [str(argument) for argument in command]
            if command[0] == "/bin/cp":
                return subprocess.CompletedProcess(command, 0, "", "")
            self.analyze = (command, options)
            self.request = json.loads(Path(command[-2]).read_text())
            if raise_timeout:
                raise TimeoutError("late")
            if raw is not None:
                Path(command[-1]).write_text(raw if isinstance(raw, str) else json.dumps(raw))
            return subprocess.CompletedProcess(command, exit_code, stdout, stderr)

        self.runner.side_effect = fake
        return call()

    def _run_emulate(self, request, raw=None, *, exit_code=0, raise_timeout=False,
                     stdout="", stderr=""):
        return self._invoke(lambda: research.emulate(request, project_metadata=self.metadata),
                            raw, exit_code=exit_code, raise_timeout=raise_timeout,
                            stdout=stdout, stderr=stderr)

    def _unavailable(self, request, response, message, *, status="unavailable"):
        document = self._run_emulate(request, response)
        self.assertEqual((document["status"], message in document["detail"]),
                         (status, True))

    def _emulation_response(self, **changes):
        result = {
            "scope": "instruction_window", "completion": "instruction_window",
            "normal_return": False, "return_pc": None, "entry_rsp": "0x101de4ff8",
            "exit_rsp": "0x101de4ff8", "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "executed_instructions": 5, "max_steps": 64, "termination": "boundary",
            "status": "completed",
            "regions": [{"address": "0x101de4000", "size": 16, "access": "read_write",
                         "pre": "00" * 16, "post": "00" * 16}],
            "access": {"undeclared": 0, "executable_writes": 0},
            "initial_registers": {"RDI": "0x101de4000", "RSI": "0x7f", "RSP": "0x101de4ff8",
                                  "RIP": "0x1015ed175", "RAX": "0xdeadbeef"},
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f", "RSP": "0x1015ed4ff8",
                          "RIP": "0x1015ed182", "RAX": "0xdeadbeef"},
            "tool": {"name": "ghidra-pcode-emulator"}, "unsupported": []}
        result.update(changes)
        return self._response(status=result["status"], result=result)

    def test_emulation_request_and_body_command_are_read_only(self):
        request = dict(EMULATION, registers={"RSI": "0x7f", "RAX": "0xdeadbeef"})
        document = self._run_emulate(request, self._emulation_response())
        self.assertEqual((document["status"], document["evidence_tier"],
                          document["result"]["executed_instructions"]),
                         ("completed", "emulated-original", 5))
        self.assertEqual((self.request["entry_rva"], self.request["regions"][0]["address"],
                          len(self.request["regions"][0]["bytes"]) // 2,
                          self.request["regions"][0]["access"], self.request["registers"]),
                         ("0x15ed175", "0x101de4000", 16, "read_write",
                          {name: int(value, 0) for name, value in request["registers"].items()}))
        self.assertEqual(document["project_metadata_sha256"], evidence.sha256_bytes(self.metadata.read_bytes()))
        copies = [(call.args[0][1], Path(call.args[0][2]).name, Path(call.args[0][3]).name)
                  for call in self.runner.call_args_list if call.args[0][0] == "/bin/cp"]
        self.assertEqual(copies, [("-cR", "EU4_test.gpr", "EU4_test.gpr"),
                                  ("-cR", "EU4_test.rep", "EU4_test.rep")])
        command, options = self.analyze
        staged = Path(command[1])
        self.assertNotEqual(staged, self.project.resolve())
        self.assertEqual(staged.name, "project")
        self.assertEqual(command[2:], ["EU4_test", "-process", "eu4", "-noanalysis",
                                       "-readOnly", "-scriptPath", str(research.SCRIPT_DIR),
                                       "-postScript", "EmulateFunction.java",
                                       command[-2], command[-1]])
        environment = options["env"]["JAVA_TOOL_OPTIONS"]
        self.assertIn(f"-Duser.home={staged.parent / 'home'}", environment)
        self.assertIn(f"-Djava.io.tmpdir={staged.parent / 'tmp'}", environment)
        self.assertEqual(options["cwd"], staged.parent)
        # Combined function witness
        with_original = dict(request, original={"name": "_GfxSetConstantBuffer",
                                                "scope": "function"},
                             scope="function_invocation", return_rva="0x15ed190")
        response = self._emulation_response()
        response["result"].update(
            scope="function_invocation", completion="function_invocation",
            normal_return=True, return_pc=hex(BASE + 0x15ED190),
            entry_rsp="0x101de4ff8", exit_rsp="0x101de5000", termination="return",
            function={"name": "_GfxSetConstantBuffer", "entry_rva": "0x15ed175",
                      "body": [{"start_rva": "0x15ed175", "end_rva": "0x15ed182"}]})
        document = self._run_emulate(with_original, response)
        self.assertEqual(document["status"], "completed")
        self.assertEqual(document["result"]["function"]["name"], "_GfxSetConstantBuffer")
        self.assertEqual(self.request["original"], {"name": "_GfxSetConstantBuffer",
                                                     "scope": "function"})
        for name, witness, detail in (
                ("function identity", {"name": "_Other", "entry_rva": "0x15ed175",
                  "body": [{"start_rva": "0x15ed175", "end_rva": "0x15ed182"}]},
                 "identity does not match"),
                ("function entry", {"name": "_GfxSetConstantBuffer",
                  "entry_rva": "0x15ed176",
                  "body": [{"start_rva": "0x15ed175", "end_rva": "0x15ed182"}]},
                 "declared entry"),
                ("body outside window", {"name": "_GfxSetConstantBuffer",
                  "entry_rva": "0x15ed175",
                  "body": [{"start_rva": "0x15ed176", "end_rva": "0x15ed182"}]},
                 "not inside"),
                ("partial whole-function body", {"name": "_GfxSetConstantBuffer",
                  "entry_rva": "0x15ed175",
                  "body": [{"start_rva": "0x15ed174", "end_rva": "0x15ed183"}]},
                 "whole resolved function"),
                ("empty body", {"name": "_GfxSetConstantBuffer",
                  "entry_rva": "0x15ed175", "body": []}, "has no body"),
                ("malformed body", {"name": "_GfxSetConstantBuffer",
                  "entry_rva": "0x15ed175",
                  "body": [{"start_rva": "not-an-rva", "end_rva": "0x15ed182"}]},
                 "body is malformed")):
            with self.subTest(case=name):
                bad = self._emulation_response()
                bad["result"].update(response["result"])
                bad["result"]["function"] = witness
                self._unavailable(with_original, bad, detail)
        diagnostic = self._run_emulate(
            EMULATION, exit_code=1,
            stdout="ERROR: Could not open project read-only\n",
            stderr="Picked up JAVA_TOOL_OPTIONS\njava version 25\n")
        self.assertEqual(diagnostic["status"], "unavailable")
        self.assertIn("Could not open project read-only", diagnostic["detail"])
        for raw, code in ((None, 0), ("{", 0), (self._emulation_response(), 1)):
            with self.subTest(raw=raw, code=code):
                document = self._run_emulate(EMULATION, raw, exit_code=code)
                self.assertEqual((document["status"], document.get("result")),
                                 ("unavailable", None))
        for fields in ({"executable_sha256": "ab" * 32}, {"image_base": BASE + 1},
                       {"program_name": "other"}, {"ghidra_version": ""}):
            with self.subTest(fields=fields):
                base = self._emulation_response()
                response = self._response(status=base["status"], result=base["result"], **fields)
                document = self._run_emulate(EMULATION, response)
                self.assertEqual((document["status"], document.get("result")),
                                 ("identity_mismatch", None))
    def test_project_admission_refuses_before_invocation(self):
        def reject():
            document = self._run_emulate(EMULATION)
            self.assertEqual((document["status"], document.get("result")), ("unavailable", None))
            self.runner.assert_not_called()
        self.metadata.unlink()
        reject()
        self._metadata()
        (self.project / "-process.gpr").write_text("")
        (self.project / "-process.rep").mkdir()
        for changes in ({"image_base": 1}, {"project_dir": os.path.relpath(self.project, Path.cwd())},
                        {"project_name": "-process"}, {"program_name": "--deleteProject"}):
            with self.subTest(changes=changes):
                self._metadata(**changes)
                reject()
        self._metadata()
        for name, corrupt, restore in (
                ("EU4_test.gpr", lambda path: path.unlink(), lambda path: path.write_text("")),
                ("EU4_test.rep", lambda path: path.rmdir(), lambda path: path.mkdir())):
            path = self.project / name
            corrupt(path)
            reject()
            restore(path)
        (self.root / ".hidden").mkdir()
        self.project.rename(self.root / ".hidden/project")
        self._metadata(project_dir=str(self.root / ".hidden/project"))
        reject()

    def test_emulation_admission_and_classification(self):
        base = dict(EMULATION, registers={"RSI": "0x7f"})
        window = self._run_emulate(base, self._emulation_response())
        self.assertEqual((window["status"], window["result"]["completion"],
                          window["result"]["normal_return"]),
                         ("completed", "instruction_window", False))
        pre = self._emulation_response()
        pre["result"]["regions"][0]["pre"] = "ff" * 16
        bad_register = self._emulation_response()
        bad_register["result"]["initial_registers"]["RSI"] = "0x0"
        executable = self._emulation_response()
        executable["result"]["access"]["executable_writes"] = 1
        inconsistent = self._emulation_response(termination="step_limit")
        for response, message in ((pre, "pre-state"), (bad_register, "initial register"),
                                  (executable, "executable memory"), (inconsistent, "claims completion")):
            with self.subTest(message=message):
                self._unavailable(base, response, message)
        swapped = self._emulation_response()
        swapped["result"]["regions"].append({"address": "0x101de4100", "size": 4,
                                              "access": "read", "pre": "00" * 4, "post": "00" * 4})
        swapped["result"]["regions"].reverse()
        request = dict(base, regions=[
            {"address": "0x101de4000", "bytes": "00" * 16, "access": "read_write"},
            {"address": "0x101de4100", "bytes": "00" * 4, "access": "read"}])
        document = self._run_emulate(request, swapped)
        self.assertEqual((document["status"], [r["address"] for r in document["result"]["regions"]]),
                         ("completed", ["0x101de4000", "0x101de4100"]))
        request = dict(EMULATION, scope="function_invocation", return_rva="0x15ed190")
        returned = hex(BASE + 0x15ED190)
        response = {"scope": "function_invocation", "completion": "function_invocation",
                    "normal_return": True, "return_pc": returned,
                    "termination": "return", "exit_rsp": hex(0x101DE4FF8 + 8)}
        invocation = self._run_emulate(request, self._emulation_response(**response))
        self.assertEqual(invocation["status"], "completed")
        for change, message in (({"return_pc": "0x0"}, "return PC or stack"),
                                ({"exit_rsp": "0x101de4ff8"}, "return PC or stack"),
                                ({"normal_return": False}, "normal return"),
                                ({"completion": "instruction_window"}, "normal return")):
            with self.subTest(change=change):
                self._unavailable(request, self._emulation_response(**(response | change)),
                                  message)
        one = dict(EMULATION, max_steps=1)
        limited = self._run_emulate(one, self._emulation_response(
            status="step_limit", termination="step_limit", executed_instructions=1, max_steps=1))
        failed = self._run_emulate(one, self._emulation_response(
            status="execution_error", termination="memory_fault", executed_instructions=0, max_steps=1))
        timeout = self._run_emulate(one, raise_timeout=True)
        wrong = self._run_emulate(one, self._emulation_response(executed_instructions=99, max_steps=1))
        identity = self._run_emulate(one,
            dict(self._emulation_response(max_steps=1), executable_sha256="0" * 64))
        self.assertEqual((limited["status"], limited["result"]["termination"], failed["status"],
                          timeout["status"], wrong["status"], identity["status"]),
                         ("incomplete", "step_limit", "execution_error", "timeout",
                          "unavailable", "identity_mismatch"))
        incomplete_invocation = self._run_emulate(request, self._emulation_response(
            scope="function_invocation", status="unsupported",
            termination="unsupported_control_flow", completion="incomplete",
            normal_return=False, return_pc=None, exit_rsp=None))
        self.assertEqual(incomplete_invocation["status"], "unsupported")
        for raw, message in ((self._response(result=None), "no result object"),
                             (self._emulation_response(status="unknown"), "unknown status")):
            with self.subTest(message=message):
                self._unavailable(EMULATION, raw, message)

    def test_emulation_request_refusals_do_not_invoke_ghidra(self):
        region = {"address": "0x101de4000", "size": 16, "access": "read"}
        for change, message in (
                ({"entry_rva": "15ed175"}, "0x-prefixed RVA"),
                ({"end_rva": "0x15ed175"}, "must follow"),
                ({"end_rva": "0x15fd176"}, "exceeds 0x10000"),
                ({"max_steps": 0}, "max_steps"),
                ({"unknown": 1}, "unknown emulation request field"),
                ({"regions": [dict(region, bytes="00")]}, "exactly one of bytes or size"),
                ({"regions": [dict(region, access="execute")]}, "access is invalid"),
                ({"regions": [dict(region, fill=300)]}, "fill is invalid"),
                ({"registers": {"RSP": "0x1"}}, "engine-established"),
                ({"registers": {"RAX": True}}, "invalid value"),
                ({"scope": "full"}, "scope must"),
                ({"scope": "function_invocation"}, "return_rva"),
                ({"return_rva": "0x15ed190"}, "requires function_invocation")):
            with self.subTest(change=change):
                document = self._run_emulate(dict(EMULATION, **change), self._emulation_response())
                self.assertEqual((document["status"], message in document["detail"],
                                  self.runner.call_count), ("invalid", True, 0))

    def test_emulation_summary_and_retained_output(self):
        summary = emulate.summary(self._emulation_response(), {"path": "e", "sha256": "a" * 64})
        self.assertEqual((summary["result"]["regions"], len(json.dumps(summary)) < 4096, '"pre"' in json.dumps(summary)), (1, True, False))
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


class EmulationIntegrationTests(unittest.TestCase):
    """Real Ghidra P-code boundaries; skipped unless explicitly provisioned."""

    def _require_project(self):
        if not os.environ.get("GHIDRA_INSTALL") or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        if not (evidence.root() / "original/ghidra_project.json").is_file():
            self.skipTest("the pinned Ghidra project is absent")

    def test_emulated_original_boundaries(self):
        self._require_project()
        handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
        base = [
            {"address": hex(handle), "bytes": context.to_bytes(8, "little").hex(), "access": "read"},
            {"address": hex(context), "size": 0x100, "fill": 0, "access": "read_write"},
            {"address": hex(buffer), "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
             "access": "read"}]
        for name, regions, kind in (
                ("write outside", base, "write"),
                ("read outside", [dict(base[0], bytes=base[0]["bytes"][:8]),
                                  dict(base[1], size=0x200), base[2]], "read")):
            with self.subTest(name=name):
                document = research.emulate(
                    dict(support.set_constant_request(), regions=regions), timeout=300)
                self.assertEqual(document["status"], "unsupported", document)
                self.assertGreaterEqual(document["result"]["access"]["undeclared"], 1)
                self.assertTrue(any(i["kind"] == kind for i in document["result"]["violations"]))
        limited = research.emulate({
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182", "max_steps": 1,
            "regions": [{"address": "0x101de4000", "size": 0x1A0, "fill": 0,
                         "access": "read_write"}],
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f"}}, timeout=300)
        self.assertEqual(limited["status"], "incomplete")
        self.assertEqual(limited["result"]["executed_instructions"], 1)
        self.assertEqual(bytes.fromhex(limited["result"]["regions"][0]["post"]),
                         bytes.fromhex(limited["result"]["regions"][0]["pre"]))
