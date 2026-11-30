"""Differential tests for the reconstructed `_GfxSetConstantBuffer`.

Scope limitation: the frozen corpus was qualified at capture time by the historical record
validator (executable identity, instruction bytes, execution order, pre-state, declared stores,
repeat-run consistency). That validator is not reimplemented here and the pinned historical
checkout is not required. The maintained comparator instead verifies the pinned scenario and
reference file identities and compares every candidate row with the frozen reference; these
tests exercise that comparator, the trusted host and two near-miss arithmetic mutations.

Evidence lives outside the repository, under `EU4_EVIDENCE_ROOT` (default `$HOME/eu4-science`).
When the corpus is absent the class skips with a message rather than passing silently.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation import function_compare

EVIDENCE_ROOT = Path(os.environ.get("EU4_EVIDENCE_ROOT", str(Path.home() / "eu4-science")))
SCENARIOS = EVIDENCE_ROOT / "workloads" / "constant-buffer" / "input" / "scenarios.json"
REFERENCE = EVIDENCE_ROOT / "workloads" / "constant-buffer" / "reference" / "reference.json"
ENGINE = ROOT / "renderer" / "engine" / "gfx_set_constant_buffer.cpp"
HOST = ROOT / "validation" / "function_host.cpp"

BUILD_FLAGS = (
    "clang++", "-std=c++20", "-O0", "-Wall", "-Wextra", "-Werror",
    "-fsanitize=undefined", "-fno-sanitize-recover=all",
)
BUFFER_SHIFT = "? words_from_buffer(load_first_dword(buffer))"
BUFFER_SIGNED_DIVISION = (
    "? static_cast<std::uint32_t>(static_cast<std::int32_t>(load_first_dword(buffer) + 3u) / 4)"
)
SELECTOR_ADD = ": words_from_selector(selector);"
SELECTOR_NO_ADD = ": static_cast<std::uint32_t>(static_cast<std::int32_t>(selector) / 4);"


def build(candidate: Path, output: Path) -> Path:
    command = [*BUILD_FLAGS, str(HOST), str(candidate), "-o", str(output)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f"build failed: {' '.join(command)}\n{result.stderr}")
    return output


@unittest.skipUnless(
    SCENARIOS.is_file() and REFERENCE.is_file(),
    f"constant-buffer evidence is absent under {EVIDENCE_ROOT}; set EU4_EVIDENCE_ROOT",
)
class FunctionDifferentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="constant-buffer-tests-")
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.host = build(ENGINE, cls.directory / "function_host")
        cls.mutations = {
            "signed-division": cls.build_mutation(
                "signed-division", BUFFER_SHIFT, BUFFER_SIGNED_DIVISION
            ),
            "selector-no-add": cls.build_mutation("selector-no-add", SELECTOR_ADD, SELECTOR_NO_ADD),
        }

    @classmethod
    def build_mutation(cls, name: str, old: str, new: str) -> Path:
        source = ENGINE.read_text()
        if source.count(old) != 1:
            raise AssertionError(f"mutation {name!r} does not match the candidate exactly once")
        directory = cls.directory / "mutations" / name
        directory.mkdir(parents=True)
        shutil.copy(ENGINE.parent / "gfx_set_constant_buffer.hpp", directory)
        candidate = directory / "gfx_set_constant_buffer.cpp"
        candidate.write_text(source.replace(old, new))
        return build(candidate, directory / "function_host")

    def run_corpus(self, host: Path, reference: Path = REFERENCE) -> dict:
        return function_compare.run_corpus(host, SCENARIOS, reference)

    def test_frozen_corpus_passes_414_of_414(self) -> None:
        result = self.run_corpus(self.host)
        self.assertEqual(result["identity_failures"], [])
        self.assertEqual(result["total"], 414)
        self.assertEqual(result["failed"], 0, result["verdicts"])
        self.assertEqual(result["passed"], 414)

    def test_signed_division_on_the_buffer_path_is_rejected(self) -> None:
        result = self.run_corpus(self.mutations["signed-division"])
        self.assertEqual(result["failed"], 48)
        self.assertEqual(result["execution_errors"], [])
        self.assertEqual(result["passed"], 414 - 48)

    def test_selector_path_without_the_wrapped_addition_is_rejected(self) -> None:
        result = self.run_corpus(self.mutations["selector-no-add"])
        self.assertEqual(result["failed"], 168)
        self.assertEqual(result["execution_errors"], [])
        self.assertEqual(result["passed"], 414 - 168)

    def test_corrupted_reference_row_is_rejected(self) -> None:
        reference = json.loads(REFERENCE.read_text())
        row = next(
            result for result in reference["canonical"]["results"] if result["id"] == "d030"
        )
        window = bytearray.fromhex(row["ctx_window_after"])
        window[function_compare.WORD_COUNT_BASE - function_compare.COMMON_START] ^= 0x01
        row["ctx_window_after"] = window.hex()
        corrupted = self.directory / "reference-corrupted.json"
        corrupted.write_text(json.dumps(reference))

        result = self.run_corpus(self.host, corrupted)
        self.assertTrue(result["identity_failures"], "the corrupted reference kept its identity")
        self.assertFalse(result["executed"], "the corrupted corpus was executed")
        self.assertEqual(result["verdicts"], [])
        self.assertEqual(result["total"], 0)

    def test_execution_failure_is_not_a_scientific_mismatch(self):
        """A host that cannot run is an execution failure, not a diverging row."""
        from validation import function_compare, qualify

        scenarios = qualify.evidence_root() / "workloads/constant-buffer/input/scenarios.json"
        reference = qualify.evidence_root() / "workloads/constant-buffer/reference/reference.json"
        if not (scenarios.is_file() and reference.is_file()):
            self.skipTest("frozen corpus is absent")

        result = function_compare.run_corpus(Path("/nonexistent/function-host"),
                                             scenarios, reference)
        self.assertTrue(result["executed"])
        self.assertTrue(result["execution_errors"])
        for verdict in result["execution_errors"]:
            self.assertEqual(verdict["kind"], "execution_error")
        self.assertFalse(any(verdict["kind"] == "mismatch"
                             for verdict in result["verdicts"]))

    def test_malformed_observation_is_an_execution_error(self):
        from validation import function_compare

        workspace = Path(tempfile.mkdtemp(prefix="malformed-host-"))
        host = workspace / "host"
        host.write_text("#!/bin/sh\ncat >/dev/null\necho '[1,2]'\n")
        host.chmod(0o755)
        spec = {"slot": 0, "selector": "00000000", "buffer_first_dword": None,
                "context": "00" * 0x130}
        observed, error = function_compare.run_host(host, spec, workspace)
        self.assertIsNone(observed)
        self.assertIn("not a JSON object", error)


if __name__ == "__main__":
    unittest.main()
