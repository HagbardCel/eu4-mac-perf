"""Sensitivity of the frozen function comparison and its admission rules.

The full 414-row corpus is established by mandatory qualification; here one
genuine observation per arithmetic path is altered field by field, and
unexecutable rows are kept from being read as divergence.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from tests import support
from validation import function_compare
from validation import qualify

CORPUS = "workloads/constant-buffer"


class FunctionComparisonTests(unittest.TestCase):
    def setUp(self):
        root = qualify.evidence_root()
        self.scenarios_path = root / CORPUS / "input/scenarios.json"
        self.reference_path = root / CORPUS / "reference/reference.json"
        if not (self.scenarios_path.is_file() and self.reference_path.is_file()):
            self.skipTest("frozen corpus is absent")
        self.host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not self.host.is_file():
            self.skipTest(f"function host is not built: {self.host}")
        self.corpus = json.loads(self.scenarios_path.read_text())
        self.context = function_compare.fill_pattern(self.corpus)
        self.recorded = {row["id"]: row for row in
                         json.loads(self.reference_path.read_text())
                         ["canonical"]["results"]}

    def observe(self, scenario: dict) -> dict:
        dword = scenario["buffer_first_dword"]
        observed, error = function_compare.run_host(self.host, {
            "slot": scenario["slot"],
            "selector": f"{function_compare.hexint(scenario['r9d']):08x}",
            "buffer_first_dword": None if dword is None
            else f"{function_compare.hexint(dword):08x}",
            "context": self.context.hex()}, support.scratch(self))
        self.assertIsNone(error)
        return observed

    def test_observation_sensitivity_for_both_arithmetic_paths(self):
        for label in ("length_from_buffer", "explicit_length"):
            with self.subTest(path=label):
                scenario = next(
                    item for item in self.corpus["scenarios"]
                    if function_compare.path_label(
                        function_compare.hexint(item["r9d"])) == label)
                expected = self.recorded[scenario["id"]]
                observed = self.observe(scenario)
                compare = lambda entry: function_compare.compare_case(  # noqa: E731
                    scenario, expected, self.corpus, self.context, entry)
                self.assertEqual(compare(observed), [])
                slot = int(scenario["slot"])

                def word_count(entry):
                    post = bytearray.fromhex(entry["post"])
                    post[function_compare.WORD_COUNT_BASE
                         + slot * function_compare.SLOT_STRIDE] ^= 0x01
                    entry["post"] = post.hex()

                def undeclared_byte(entry):
                    post = bytearray.fromhex(entry["post"])
                    post[function_compare.COMMON_START + 1] ^= 0x01
                    entry["post"] = post.hex()

                def stored_role(entry):
                    entry["stored_buffer"] = "handle"

                for name, mutate in (("word count", word_count),
                                     ("stored buffer role", stored_role),
                                     ("undeclared byte", undeclared_byte)):
                    altered = json.loads(json.dumps(observed))
                    mutate(altered)
                    self.assertTrue(compare(altered), name)

    def test_unverified_reference_is_refused_before_execution(self):
        reference = support.scratch(self) / "reference.json"
        document = json.loads(self.reference_path.read_text())
        document["canonical"]["results"][0]["slot"] = 99
        reference.write_text(json.dumps(document))

        def forbidden(*_args, **_kwargs):
            raise AssertionError("the corpus must not be executed")

        result = function_compare.run_corpus(self.host, self.scenarios_path,
                                             reference, runner=forbidden)
        self.assertFalse(result["executed"])
        self.assertEqual(result["verdicts"], [])
        self.assertTrue(result["identity_failures"])

    def test_unexecutable_rows_are_not_scientific_mismatches(self):
        runners = {
            "nonzero exit": lambda command, workdir, stdin_text=None:
                subprocess.CompletedProcess(command, 1, "", "host refused"),
            "non-object observation": lambda command, workdir, stdin_text=None:
                subprocess.CompletedProcess(command, 0, "[1,2]", ""),
        }
        for name, runner in runners.items():
            with self.subTest(case=name):
                result = function_compare.run_corpus(
                    self.host, self.scenarios_path, self.reference_path,
                    runner=runner)
                self.assertTrue(result["execution_errors"])
                self.assertFalse(any(verdict["kind"] == "mismatch"
                                     for verdict in result["verdicts"]))
