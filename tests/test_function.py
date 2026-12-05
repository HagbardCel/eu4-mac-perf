"""Sensitivity of the frozen function comparison and its admission rules.

The full corpus is qualified separately; here one genuine observation and three
targeted alterations are checked, and unexecutable rows are not read as
divergence.
"""

from __future__ import annotations

import json
import subprocess
import unittest

from tests import support
from tools.evidence import root
from validation import function_compare as fc


def _wireframe(host, value, size, workdir, pre=None):
    """Build, serialize and execute one force-wireframe host input."""
    spec = fc.force_wireframe_spec(
        value, size, fc.wireframe_pattern(size) if pre is None else pre)
    observed, error = fc.run_host(host, fc.protocol_text(spec), workdir)
    return spec, observed, error


class FunctionComparisonTests(unittest.TestCase):
    def corpus(self) -> tuple[object, object]:
        base = root() / "workloads/constant-buffer"
        scenarios, reference = base / "input/scenarios.json", base / "reference/reference.json"
        if not (scenarios.is_file() and reference.is_file()):
            self.skipTest("frozen corpus is absent")
        return scenarios, reference

    def test_observation_sensitivity(self):
        scenarios, reference = self.corpus()
        host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not host.is_file():
            self.skipTest(f"function host is not built: {host}")
        corpus = json.loads(scenarios.read_text())
        recorded = {row["id"]: row for row in json.loads(
            reference.read_text())["canonical"]["results"]}
        context = fc.fill_pattern(corpus)
        scenario = next(
            item for item in corpus["scenarios"]
            if fc.path_label(fc.hexint(item["r9d"])) == "explicit_length"
            and item["buffer_first_dword"] is None)
        observed, error = fc.run_host(
            host, fc.protocol_text(fc.scenario_protocol(scenario, context)),
            support.scratch(self))
        self.assertIsNone(error)
        expected = recorded[scenario["id"]]
        slot = int(scenario["slot"])

        def compare(entry):
            return fc.compare_case(scenario, expected, corpus, context, entry)

        def flip(entry, offset):
            post = bytearray.fromhex(entry["post"])
            post[offset] ^= 0x01
            entry["post"] = post.hex()

        self.assertEqual(compare(observed), [])
        mutations = {
            "word count": lambda e: flip(e, fc.WORD_COUNT_BASE + slot * fc.SLOT_STRIDE),
            "stored buffer role": lambda e: e.__setitem__("stored_buffer", "handle"),
            "candidate write outside declared fields": lambda e: flip(
                e, fc.COMMON_START - 1),
        }
        for name, mutate in mutations.items():
            altered = dict(observed)
            mutate(altered)
            self.assertTrue(compare(altered), name)

    def test_force_wireframe_second_function(self):
        host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not host.is_file():
            self.skipTest(f"function host is not built: {host}")
        size = fc.FORCE_WIREFRAME_SIZE
        workdir = support.scratch(self)
        observations = {}
        for value in (0, 1, 0x7F, 0xFF):
            sp, observed, error = _wireframe(host, value, size, workdir)
            self.assertIsNone(error)
            self.assertEqual(fc.compare_observation(sp, observed, None), [], value)
            observations[value] = observed

        observed = observations[0x7F]
        # The host receives its initial object bytes explicitly, including when
        # they differ from the historical synthetic pattern.
        custom = bytes((index * 3 + 1) & 0xFF for index in range(size))
        sp, explicit, error = _wireframe(host, 0x7F, size, workdir, custom)
        self.assertIsNone(error)
        self.assertEqual(bytes.fromhex(explicit["pre"]), custom)
        self.assertEqual(
            bytes.fromhex(explicit["post"]),
            custom[:fc.FORCE_WIREFRAME_OFFSET] + b"\x7f"
            + custom[fc.FORCE_WIREFRAME_OFFSET + 1:])
        sp = fc.force_wireframe_spec(0x7F, size)
        post = bytearray.fromhex(observed["post"])
        post[fc.FORCE_WIREFRAME_OFFSET] ^= 0x01
        self.assertTrue(fc.compare_observation(
            sp, dict(observed, post=post.hex()), None))
        post = bytearray.fromhex(observed["post"])
        post[0] ^= 0x01
        self.assertTrue(fc.compare_observation(
            sp, dict(observed, post=post.hex()), None))
        self.assertTrue(fc.compare_observation(
            sp, dict(observed, value=0x7E), None))
        pre = bytearray.fromhex(observed["pre"])
        pre[1] ^= 0x01
        self.assertTrue(fc.compare_observation(
            sp, dict(observed, pre=pre.hex()), None))

    def test_force_wireframe_protocol_refusals(self):
        host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        if not host.is_file():
            self.skipTest(f"function host is not built: {host}")
        workdir = support.scratch(self)
        for value, size, message in (
                (0, 0x100, "bad-force-wireframe-extent"),
                (0x100, fc.FORCE_WIREFRAME_SIZE, "bad-force-wireframe-value")):
            with self.subTest(value=value, size=size):
                _, observed, error = _wireframe(host, value, size, workdir)
                self.assertIsNone(observed)
                self.assertIn(message, error)
        completed = subprocess.run(
            [str(host)], input="unknown-function\n", capture_output=True,
            text=True)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("unknown-function", completed.stderr)

    def test_unverified_reference_is_refused_before_execution(self):
        scenarios, reference = self.corpus()
        tampered = support.scratch(self) / "reference.json"
        # Semantically identical JSON, different bytes: only the pinned identity differs.
        tampered.write_bytes(reference.read_bytes() + b"\n")

        def forbidden(*_args, **_kwargs):
            raise AssertionError("the corpus must not be executed")

        result = fc.run_corpus(support.REPO_ROOT / ".build/arm64/eu4-function-host",
                               scenarios, tampered, runner=forbidden)
        self.assertFalse(result["executed"])
        self.assertEqual(result["verdicts"], [])
        self.assertTrue(result["identity_failures"])

    def test_unexecutable_rows_are_not_scientific_mismatches(self):
        scenarios, reference = self.corpus()
        host = support.REPO_ROOT / ".build/arm64/eu4-function-host"
        runners = {
            "nonzero exit": lambda command, workdir, stdin_text=None:
                subprocess.CompletedProcess(command, 1, "", "host refused"),
            "non-object observation": lambda command, workdir, stdin_text=None:
                subprocess.CompletedProcess(command, 0, "[1,2]", ""),
            "mistyped context payload": lambda command, workdir, stdin_text=None:
                subprocess.CompletedProcess(
                    command, 0, json.dumps({"pre": "00", "post": 7}), ""),
        }
        for name, runner in runners.items():
            with self.subTest(case=name):
                result = fc.run_corpus(host, scenarios, reference, runner=runner)
                self.assertTrue(result["execution_errors"])
                self.assertEqual(
                    [verdict["kind"] for verdict in result["verdicts"]],
                    ["execution_error"] * len(result["verdicts"]))
