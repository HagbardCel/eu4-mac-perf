"""Original-versus-candidate function differential: role normalisation and
falsification of a deliberately altered candidate observation."""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from renderer.engine import function_experiments as fe
from tests import support
from tools import function_differential as fd
from validation import function_compare as fc

SONAME = "eu4-function-host"


def _candidate_set_constant() -> dict:
    pre = bytes(0x130)
    post = bytearray(pre)
    post[0xC8:0xCC] = (4).to_bytes(4, "little")
    post[0xD0:0xD8] = (0xDEAD0000).to_bytes(8, "little")
    post[0x128] = 1
    return {"function": "gfx_set_constant_buffer",
            "context_size": 0x130, "pre": pre.hex(), "post": bytes(post).hex(),
            "returned_context": True, "stored_buffer": "argument",
            "handle_preserved": True, "buffer_preserved": True}


def _set_experiment() -> dict:
    return support.set_constant_experiment()


def _authentic_observation() -> dict:
    pre = bytes(0x130)
    post = bytearray(pre)
    post[0xC8:0xCC] = (4).to_bytes(4, "little")
    post[0xD0:0xD8] = (0x101DE4300).to_bytes(8, "little")
    post[0x128] = 1
    handle = {"address": 0x101DE4000,
              "bytes": (0x101DE4100).to_bytes(8, "little").hex()}
    context_pre = {"address": 0x101DE4100, "bytes": pre.hex()}
    context_post = {"address": 0x101DE4100, "bytes": bytes(post).hex()}
    buffer = {"address": 0x101DE4300,
              "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12}
    return {
        "status": "observed", "returned": True,
        "evidence_tier": "authentic-original",
        "function": {"frame": "_GfxSetConstantBuffer", "entry_rva": "0x15ec36a"},
        "registers": {
            "entry": {"RDI": 0x101DE4000, "RSI": 0x101DE4300, "RCX": 0,
                      "R9": 0xFFFFFFFF, "RBP": 0x306FE0180},
            "exit": {"RAX": 0x101DE4100, "RBP": 0x306FE0180}},
        "memory": {"entry": {"handle": handle, "context": context_pre,
                             "buffer": buffer},
                   "exit": {"handle": handle, "context": context_post,
                            "buffer": buffer}},
        "launch": {"executable": "/original", "executable_sha256": "a" * 64},
    }


def _authentic_result() -> dict:
    result, _, incomplete = fd._authentic_original(
        _set_experiment(), _authentic_observation())
    assert incomplete is None
    return result


class FunctionDifferentialTests(unittest.TestCase):
    def _evaluate(self, experiment, *, function="gfx_set_constant_buffer",
                  candidate=None, error=None, observation=None):
        if candidate is None:
            candidate = _candidate_set_constant()
        if observation is None:
            observation = _authentic_observation()
        with mock.patch.object(fd.fc, "run_host", return_value=(candidate, error)):
            return fd.evaluate(function, experiment, Path(SONAME), Path("/tmp"),
                               observation=observation,
                               observation_source=Path("/tmp/observation"))

    def test_set_constant_roles_and_matching_candidate(self):
        document = self._evaluate(_set_experiment())
        self.assertEqual(document["verdict"], "agree")
        self.assertEqual(document["identity"]["build_association"], "unverified")
        self.assertTrue(document["identity"]["workspace"])
        self.assertTrue(document["diagnostic"])
        self.assertEqual(document["normalised_roles"]["slot"], 0)
        self.assertEqual(document["normalised_roles"]["selector"], 0xFFFFFFFF)
        self.assertEqual(document["evidence"]["tier"], "authentic-original")
        self.assertEqual(document["identity"]["original_executable_sha256"],
                         "a" * 64)
        self.assertEqual([entry["name"] for entry in document["unobservable"]],
                         ["RAX", "RBP"])

    def test_set_constant_mutation_matrix(self):
        for name, offset, value, fragment in (
                ("word count", 0xC8, 9, "0xc8"),
                ("outside the common window", 0x20, 0xFF, "0x20")):
            with self.subTest(name=name):
                candidate = _candidate_set_constant()
                post = bytearray.fromhex(candidate["post"])
                post[offset] = value
                candidate["post"] = bytes(post).hex()
                document = self._evaluate(_set_experiment(), candidate=candidate)
                self.assertEqual(document["verdict"], "differ")
                self.assertTrue(any(fragment in failure
                                    for failure in document["failures"]))

    def test_incomplete_authentic_observation_is_not_run(self):
        observation = _authentic_observation()
        observation["status"] = "incomplete"
        document = self._evaluate(_set_experiment(), observation=observation)
        self.assertEqual((document["verdict"], document["execution"]),
                         ("incomplete", "not-run"))
        self.assertEqual(document["missing_observation"]["status"], "incomplete")

    def test_authentic_observation_is_required(self):
        with mock.patch.object(fd.fc, "run_host") as host:
            with self.assertRaisesRegex(fd.DifferentialError,
                                        "authentic original observation is required"):
                fd.evaluate("gfx_set_constant_buffer", _set_experiment(),
                            Path(SONAME), Path("/tmp"))
        host.assert_not_called()

    def test_uncompared_declared_region_is_incomplete(self):
        experiment = _set_experiment()
        experiment["regions"].append(
            {"address": "0x101de4400", "bytes": "00" * 4, "access": "read"})
        document = self._evaluate(experiment)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["uncompared_regions"], ["0x101de4400"])

    def test_scope_and_execution_dimensions(self):
        experiment = _set_experiment()
        experiment["original"]["scope"] = "instruction_window"
        with self.assertRaisesRegex(fd.DifferentialError, "whole-function invocation"):
            self._evaluate(experiment)
        document = self._evaluate(_set_experiment(), error="host failed")
        self.assertEqual((document["execution"], document["observed"],
                          document["completeness"], document["verdict"]),
                         ("failed", "unobserved", "complete", "error"))
        self.assertIn("host failed", document["failures"])

    def test_pointer_role_is_normalised_and_checked(self):
        candidate = _candidate_set_constant()
        post = bytearray.fromhex(candidate["post"])
        post[0xD0:0xD8] = (0x123456789).to_bytes(8, "little")
        candidate["post"] = bytes(post).hex()
        self.assertEqual(self._evaluate(_set_experiment(),
                                        candidate=candidate)["verdict"], "agree")
        candidate = _candidate_set_constant()
        candidate["stored_buffer"] = "foreign"
        self.assertEqual(self._evaluate(_set_experiment(),
                                        candidate=candidate)["verdict"], "differ")

    def test_original_scope_and_frame_binding(self):
        document = self._evaluate(_set_experiment())
        self.assertEqual(document["identity"]["original_scope"], "function")
        observation = _authentic_observation()
        observation["function"]["frame"] = "_Other"
        with self.assertRaisesRegex(fd.DifferentialError,
                                    "declared original function"):
            self._evaluate(_set_experiment(), observation=observation)
        experiment = _set_experiment()
        experiment["entry_rva"] = "0x15ed175"
        experiment["original"] = {"name": "_GfxForceWireframe",
                                  "scope": "function"}
        observation = _authentic_observation()
        observation["function"] = {"frame": "_GfxForceWireframe",
                                   "entry_rva": "0x15ed175"}
        with self.assertRaisesRegex(fd.DifferentialError, "incomparable"):
            self._evaluate(experiment, observation=observation)

    def test_wireframe_interior_pointer_scope_and_host_input(self):
        size, offset, value = 0x1B0, 0x10, 0x7F
        pattern = bytes((index * 13 + 5) & 0xFF for index in range(size))
        post = bytearray(pattern)
        post[offset + fc.FORCE_WIREFRAME_OFFSET] = value
        base = 0x101DE4000
        original = {
            "regions": [{"address": base, "pre": pattern, "post": bytes(post)}],
            "registers": {"RDI": base + offset, "RSI": value, "RBP": 0xFEEDFACE},
            "exit_registers": {"RBP": 0xFEEDFACE},
        }
        spec = fe.force_wireframe_observation(original)
        self.assertEqual((spec["extent"], spec["host"]),
                         (0x1A0, {"value": value, "size": 0x1A0}))
        self.assertEqual(spec["pre"], pattern[offset:])
        self.assertEqual(spec["post"], bytes(post)[offset:])
        self.assertEqual(spec["compared"], (
            {"region": base, "offset": offset, "length": 0x1A0, "kind": "object"},))
        self.assertEqual(spec["guards"], [{
            "region": hex(base), "offset": 0, "length": offset,
            "kind": "original-only unchanged"}])
        self.assertEqual(spec["unaccounted_effects"], [])
        lines = fc.protocol_text(spec).splitlines()
        self.assertEqual(lines[:3], ["gfx_force_wireframe", "7f", "416"])
        self.assertEqual(lines[3], pattern[offset:].hex())

    def test_registry_adapter_declares_only_roles(self):
        for name, adapter in fd.experiments.REGISTRY.items():
            with self.subTest(function=name):
                self.assertEqual(
                    set(adapter),
                    {"original", "scope", "entry_registers",
                     "exit_registers", "observe"},
                    "a function adapter declares observation roles only; it "
                    "must not own serialization or comparison")


class EffectAccountingTests(unittest.TestCase):
    def test_buffer_preservation_uses_the_candidate_range(self):
        raw = _authentic_result()
        original = fc.original_observation(raw)
        unchanged = fe.set_constant_observation(original)
        self.assertTrue(unchanged["fields"]["buffer_preserved"])
        self.assertEqual(unchanged["unaccounted_effects"], [])
        self.assertTrue(any(guard["length"] == 12
                            for guard in unchanged["guards"]))

        changed = fc.original_observation(raw)
        changed["regions"][2]["post"] = (
            changed["regions"][2]["post"][:4] +
            b"\xAA" * 12)
        observed = fe.set_constant_observation(changed)
        self.assertTrue(observed["fields"]["buffer_preserved"])
        self.assertEqual(len(observed["unaccounted_effects"]), 1)
        compared = [entry for entry in observed["compared"]
                    if entry["region"] == changed["regions"][2]["address"]]
        self.assertEqual(compared[0]["length"], 4)


class ObservationTypeTests(unittest.TestCase):
    """The shared parser refuses values the previous comparators did not."""

    def test_observed_integers_are_strict(self):
        for value in (True, 1.5, "42", "0x", -1, 2**64, None):
            with self.subTest(value=value), self.assertRaises(fc.ObservationError):
                fc.integer(value)
        self.assertEqual(fc.integer("0x10"), 16)
        self.assertEqual(fc.integer(16), 16)

    def test_boolean_and_missing_fields_are_strict(self):
        base = {"function": "gfx_force_wireframe", "pre": "00", "post": "00"}
        spec = {"function": "gfx_force_wireframe", "extent": 1,
                "pre": b"\x00", "post": b"\x00", "fields": {"value": True}}
        self.assertTrue(fc.compare_observation(
            spec, {**base, "value": 1}, None))
        self.assertEqual(fc.compare_observation(
            spec, {**base, "value": True}, None), [])
        absent = {"function": "gfx_force_wireframe", "extent": 1,
                  "pre": b"\x00", "post": b"\x00", "fields": {"value": None}}
        self.assertTrue(fc.compare_observation(absent, base, None))
        self.assertEqual(fc.compare_observation(
            absent, {**base, "value": None}, None), [])
        integer = {"function": "gfx_force_wireframe", "extent": 1,
                   "pre": b"\x00", "post": b"\x00",
                   "fields": {"object_size": 416}}
        self.assertTrue(fc.compare_observation(
            integer, {**base, "object_size": 416.0}, None))
        self.assertTrue(fc.compare_observation(
            integer, {**base, "object_size": True}, None))
        self.assertEqual(fc.compare_observation(
            integer, {**base, "object_size": 416}, None), [])


