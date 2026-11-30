"""Sensitivity of the frozen function comparison and its admission rules.

The full 414-row corpus is established by mandatory qualification; these tests
establish that a genuine observation is compared, that altered declared fields
are detected, and that unexecutable rows are not mistaken for divergence.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from tests import support
from validation import function_compare
from validation import qualify


def corpus_paths() -> tuple[Path, Path]:
    root = qualify.evidence_root()
    return (root / "workloads/constant-buffer/input/scenarios.json",
            root / "workloads/constant-buffer/reference/reference.json")


class FunctionComparisonTests(unittest.TestCase):
    def setUp(self):
        self.scenarios_path, self.reference_path = corpus_paths()
        if not (self.scenarios_path.is_file() and self.reference_path.is_file()):
            self.skipTest("frozen corpus is absent")
        self.host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not self.host.is_file():
            self.skipTest(f"function host is not built: {self.host}")
        self.corpus = json.loads(self.scenarios_path.read_text())
        self.context = function_compare.fill_pattern(self.corpus)
        self.recorded = {
            row["id"]: row
            for row in json.loads(self.reference_path.read_text())["canonical"]["results"]}

    def observe(self, scenario: dict) -> dict:
        dword = scenario["buffer_first_dword"]
        spec = {
            "slot": scenario["slot"],
            "selector": f"{function_compare.hexint(scenario['r9d']):08x}",
            "buffer_first_dword": None if dword is None
            else f"{function_compare.hexint(dword):08x}",
            "context": self.context.hex(),
        }
        observed, error = function_compare.run_host(self.host, spec,
                                                    support.scratch(self))
        self.assertIsNone(error)
        return observed

    def select(self, label: str) -> dict:
        return next(scenario for scenario in self.corpus["scenarios"]
                    if function_compare.path_label(
                        function_compare.hexint(scenario["r9d"])) == label)

    def test_observation_sensitivity_for_both_arithmetic_paths(self):
        for label in ("length_from_buffer", "explicit_length"):
            with self.subTest(path=label):
                scenario = self.select(label)
                expected = self.recorded[scenario["id"]]
                observed = self.observe(scenario)
                self.assertEqual(function_compare.compare_case(
                    scenario, expected, self.corpus, self.context, observed), [])
                slot = int(scenario["slot"])

                def word_count(entry):
                    post = bytearray.fromhex(entry["post"])
                    post[function_compare.WORD_COUNT_BASE
                         + slot * function_compare.SLOT_STRIDE] ^= 0x01
                    entry["post"] = post.hex()

                def stored_role(entry):
                    entry["stored_buffer"] = "handle"

                def undeclared_byte(entry):
                    post = bytearray.fromhex(entry["post"])
                    post[function_compare.COMMON_START + 1] ^= 0x01
                    entry["post"] = post.hex()

                for name, mutate in (("word count", word_count),
                                     ("stored buffer role", stored_role),
                                     ("undeclared byte", undeclared_byte)):
                    altered = json.loads(json.dumps(observed))
                    mutate(altered)
                    self.assertTrue(
                        function_compare.compare_case(scenario, expected, self.corpus,
                                                      self.context, altered),
                        name)

    def test_unverified_reference_is_refused_before_execution(self):
        reference = support.scratch(self) / "reference.json"
        document = json.loads(self.reference_path.read_text())
        document["canonical"]["results"][0]["slot"] = 99
        reference.write_text(json.dumps(document))

        def forbidden(*_args, **_kwargs):
            raise AssertionError("the corpus must not be executed")

        result = function_compare.run_corpus(self.host, self.scenarios_path, reference,
                                             runner=forbidden)
        self.assertFalse(result["executed"])
        self.assertEqual(result["verdicts"], [])
        self.assertTrue(result["identity_failures"])

    def test_unexecutable_rows_are_not_scientific_mismatches(self):
        def failing(command, workdir, stdin_text=None):
            return subprocess.CompletedProcess(command, 1, "", "host refused")

        def malformed(command, workdir, stdin_text=None):
            return subprocess.CompletedProcess(command, 0, "[1,2]", "")

        for runner in (failing, malformed):
            with self.subTest(runner=runner.__name__):
                result = function_compare.run_corpus(
                    self.host, self.scenarios_path, self.reference_path, runner=runner)
                self.assertTrue(result["execution_errors"])
                self.assertFalse(any(verdict["kind"] == "mismatch"
                                     for verdict in result["verdicts"]))


if __name__ == "__main__":
    unittest.main()
