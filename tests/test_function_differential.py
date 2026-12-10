"""Original-versus-candidate function differential: role normalisation and
falsification of a deliberately altered candidate observation."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from renderer.engine import function_experiments as fe
from tests import support
from tools import function_differential as fd
from tools import research
from tools.evidence import root
from validation import function_compare as fc

SONAME = "eu4-function-host"


def _address(name: str, entry: str, end: str) -> dict:
    return {"status": "present", "result": {
        "name": name, "entry_rva": entry, "external": False, "no_body": False,
        "body": [{"start_rva": entry, "end_rva": end}]}}


def _emulation_set_constant() -> dict:
    handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
    pre = bytes(0x200)
    post = bytearray(pre)
    post[0xC8:0xCC] = (4).to_bytes(4, "little")
    post[0xD0:0xD8] = buffer.to_bytes(8, "little")
    post[0x128] = 1
    return {"status": "completed", "result": {
        "status": "completed", "regions": [
            {"address": hex(handle), "size": 8, "access": "read",
             "pre": context.to_bytes(8, "little").hex(),
             "post": context.to_bytes(8, "little").hex()},
            {"address": hex(context), "size": 0x200, "access": "read_write",
             "pre": pre.hex(), "post": bytes(post).hex()},
            {"address": hex(buffer), "size": 16, "access": "read",
             "pre": (0x10).to_bytes(4, "little").hex() + "00" * 12,
             "post": (0x10).to_bytes(4, "little").hex() + "00" * 12}],
        "registers": {"RAX": hex(context), "RBP": "0x306fe0180"},
        "initial_registers": {"RDI": hex(handle), "RSI": hex(buffer),
                              "RCX": "0x0", "R9": "0xffffffff",
                              "RBP": "0x306fe0180"}}}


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


def _wireframe_case(*, offset: int = 0, size: int = 0x1A0,
                    pattern_byte: int = 13) -> tuple[dict, dict, dict, bytes]:
    pattern = bytes((index * pattern_byte + 5) & 0xFF for index in range(size))
    post = bytearray(pattern)
    post[offset + fc.FORCE_WIREFRAME_OFFSET] = 0x7F
    experiment = {
        "function": "gfx_force_wireframe",
        "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
        "scope": "function_invocation", "return_rva": "0x15ed182",
        "original": {"name": "_GfxForceWireframe", "scope": "function"},
        "regions": [{"address": "0x101de4000", "bytes": pattern.hex(),
                     "access": "read_write"}],
        "registers": {"RDI": hex(0x101de4000 + offset), "RSI": "0x7f"}}
    emulated = {"status": "completed", "result": {
        "status": "completed", "regions": [
            {"address": "0x101de4000", "size": size, "access": "read_write",
             "pre": pattern.hex(), "post": bytes(post).hex()}],
        "registers": {"RAX": "0xdeadbeef", "RBP": "0xfeedface"},
        "initial_registers": {"RDI": hex(0x101de4000 + offset),
                              "RSI": "0x7f", "RBP": "0xfeedface"}}}
    candidate = {"function": "gfx_force_wireframe", "object_size": size - offset,
                 "value": 0x7F, "pre": pattern[offset:].hex(),
                 "post": bytes(post)[offset:].hex()}
    return experiment, emulated, candidate, pattern


class FunctionDifferentialTests(unittest.TestCase):
    def _evaluate(self, experiment, *, function="gfx_set_constant_buffer",
                  emulated=None, candidate=None, error=None, query=None,
                  observation=None):
        if emulated is None:
            emulated = _emulation_set_constant()
        if candidate is None:
            candidate = _candidate_set_constant()
        if query is None:
            query = _address(experiment["original"]["name"],
                             experiment["entry_rva"], experiment["end_rva"])
        with mock.patch.object(fd.research, "query", return_value=query), \
                mock.patch.object(fd.research, "emulate", return_value=emulated), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(candidate, error)):
            return fd.evaluate(function, experiment, Path(SONAME), Path("/tmp"),
                               observation=observation,
                               observation_source=(Path("/tmp/observation")
                                                   if observation else None))

    def test_set_constant_roles_and_matching_candidate(self):
        document = self._evaluate(_set_experiment())
        self.assertEqual(document["verdict"], "agree")
        self.assertEqual(document["identity"]["candidate_build_association"],
                         "unverified")
        self.assertEqual(document["normalised_roles"]["slot"], 0)
        self.assertEqual(document["normalised_roles"]["selector"], 0xFFFFFFFF)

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
        emulated = _emulation_set_constant()
        post = bytearray.fromhex(emulated["result"]["regions"][1]["post"])
        post[0x180] = 0x5A
        emulated["result"]["regions"][1]["post"] = bytes(post).hex()
        document = self._evaluate(_set_experiment(), emulated=emulated)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["unaccounted_effects"][0]["offset"], 0x130)
        self.assertEqual(document["unaccounted_effects"][0]["length"], 0xD0)

    def test_scope_and_execution_dimensions(self):
        experiment = _set_experiment()
        experiment["end_rva"] = "0x15ec38c"
        with self.assertRaisesRegex(fd.DifferentialError,
                                    "whole resolved function"):
            self._evaluate(experiment, query=_address(
                "_GfxSetConstantBuffer", "0x15ec36a", "0x15ec3b5"))
        experiment = _set_experiment()
        experiment["scope"] = "instruction_window"
        experiment.pop("return_rva")
        experiment["original"]["scope"] = "instruction_window"
        with self.assertRaisesRegex(fd.DifferentialError, "semantic scope"):
            self._evaluate(experiment, query=_address(
                "_GfxSetConstantBuffer", "0x15ec36a", "0x15ec3b5"))
        document = self._evaluate(_set_experiment(), error="host failed")
        self.assertEqual((document["execution"], document["observed"],
                          document["completeness"], document["verdict"]),
                         ("failed", "unobserved", "complete", "error"))
        self.assertIn("host failed", document["failures"])
        experiment = _set_experiment()
        experiment["regions"].append(
            {"address": "0x101de4400", "bytes": "00" * 4, "access": "read"})
        candidate = _candidate_set_constant()
        post = bytearray.fromhex(candidate["post"])
        post[0xC8] = 9
        candidate["post"] = bytes(post).hex()
        document = self._evaluate(experiment, candidate=candidate)
        self.assertEqual((document["observed"], document["completeness"],
                          document["verdict"]),
                         ("diverge", "incomplete", "incomplete"))
        self.assertTrue(any("0xc8" in failure
                            for failure in document["failures"]))

    def _authentic_observation(self) -> dict:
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
            "function": {"frame": "_GfxSetConstantBuffer",
                         "entry_rva": "0x15ec36a"},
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

    def test_authentic_observation_is_the_original_reference(self):
        document = self._evaluate(_set_experiment(),
                                  observation=self._authentic_observation())
        self.assertEqual(document["verdict"], "agree", document["failures"])
        self.assertEqual(document["evidence"]["tier"], "authentic-original")
        self.assertIsNone(document["emulated"])
        self.assertEqual(document["identity"]["original_executable_sha256"],
                         "a" * 64)
        self.assertEqual(document["original_observation"]["status"], "observed")
        self.assertEqual([entry["name"] for entry in document["unobservable"]],
                         ["RAX", "RBP"])

    def test_authentic_reference_needs_no_ghidra_emulation(self):
        with mock.patch.object(fd.research, "query") as query, \
                mock.patch.object(fd.research, "emulate") as emulate, \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(_candidate_set_constant(), None)):
            document = fd.evaluate(
                "gfx_set_constant_buffer", _set_experiment(), Path(SONAME),
                Path("/tmp"), observation=self._authentic_observation())
        self.assertEqual(document["verdict"], "agree", document["failures"])
        query.assert_not_called()
        emulate.assert_not_called()

    def test_incomplete_authentic_observation_is_not_run(self):
        observation = self._authentic_observation()
        observation["status"] = "incomplete"
        document = self._evaluate(_set_experiment(), observation=observation)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["execution"], "not-run")
        self.assertEqual(document["missing_observation"]["status"], "incomplete")

    def test_uncompared_declared_region_is_incomplete(self):
        experiment = _set_experiment()
        experiment["regions"].append(
            {"address": "0x101de4400", "bytes": "00" * 4, "access": "read"})
        document = self._evaluate(experiment)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["uncompared_regions"], ["0x101de4400"])

    def _evaluate_force(self, **case):
        experiment, emulated, candidate, pattern = _wireframe_case(**case)
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxForceWireframe",
                                                     "0x15ed175", "0x15ed182")), \
                mock.patch.object(fd.research, "emulate", return_value=emulated), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(candidate, None)) as host_run:
            document = fd.evaluate("gfx_force_wireframe", experiment,
                                   Path(SONAME), Path("/tmp"))
        return document, pattern, host_run

    def test_force_wireframe_roles_and_matching_candidate(self):
        document, pattern, host_run = self._evaluate_force()
        self.assertEqual(document["verdict"], "agree")
        self.assertIn(pattern.hex(), host_run.call_args.args[1])

    def test_interior_force_wireframe_pointer_is_scoped(self):
        document, _, _ = self._evaluate_force(size=0x1B0, offset=0x10)
        self.assertEqual(document["verdict"], "agree", document["failures"])
        self.assertEqual(document["comparison"]["accounting"]["compared"][0]["offset"],
                         0x10)
        self.assertEqual(document["normalised_roles"]["size"], 0x1A0)

    def test_original_scope_binding(self):
        experiment = _set_experiment()
        experiment["original"] = {"name": "_GfxSetConstantBuffer",
                                  "scope": "function"}
        experiment["scope"] = "function_invocation"
        experiment["return_rva"] = "0x15ec3c0"
        document = self._evaluate(experiment)
        self.assertEqual(document["verdict"], "agree")
        self.assertEqual(document["identity"]["original_scope"], "function")
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxSetConstantBuffer",
                                                     "0x15ec36a", "0x15ec3b5")), \
                mock.patch.object(fd.research, "emulate",
                                  return_value=_emulation_set_constant()), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(_candidate_set_constant(), None)):
            for change, message in (
                    ({"original": {"name": "_GfxSetConstantBuffer",
                                   "scope": "instruction_window"}},
                     "instruction-window comparison"),
                    ({"original": {"name": "_Other",
                                   "scope": "instruction_window"}},
                     "identity does not match"),
                    ({"original": {"name": "_GfxSetConstantBuffer",
                                   "scope": "function"},
                      "scope": "instruction_window"},
                     "whole-function comparison")):
                with self.subTest(change=change):
                    with self.assertRaises(fd.DifferentialError) as refused:
                        fd.evaluate("gfx_set_constant_buffer",
                                    dict(experiment, **change),
                                    Path(SONAME), Path("/tmp"))
                    self.assertIn(message, str(refused.exception))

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

    def test_registry_adapter_declares_only_roles(self):
        for name, adapter in fd.experiments.REGISTRY.items():
            with self.subTest(function=name):
                self.assertEqual(
                    set(adapter),
                    {"original", "scope", "entry_registers",
                     "exit_registers", "observe"},
                    "a function adapter declares observation roles only; it "
                    "must not own serialization or comparison")

    def test_original_function_must_match_the_candidate_adapter(self):
        experiment = _set_experiment()
        experiment["original"] = {"name": "_GfxForceWireframe",
                                  "scope": "function"}
        experiment["entry_rva"] = "0x15ed175"
        experiment["end_rva"] = "0x15ed182"
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxForceWireframe",
                                                     "0x15ed175", "0x15ed182")), \
                mock.patch.object(fd.research, "emulate") as emulated, \
                mock.patch.object(fd.fc, "run_host") as host_run:
            with self.assertRaises(fd.DifferentialError) as refused:
                fd.evaluate("gfx_set_constant_buffer", experiment,
                            Path(SONAME), Path("/tmp"))
        self.assertIn("incomparable", str(refused.exception))
        emulated.assert_not_called()
        host_run.assert_not_called()

class EffectAccountingTests(unittest.TestCase):
    def test_buffer_preservation_uses_the_candidate_range(self):
        raw = _emulation_set_constant()["result"]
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


class DifferentialIntegrationTests(unittest.TestCase):
    def host(self) -> Path:
        host = support.REPO_ROOT / f".build/arm64/{SONAME}"
        if not host.is_file():
            self.skipTest(f"function host is not built: {host}")
        return host

    def require_ghidra(self):
        if not os.environ.get("GHIDRA_INSTALL") or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        if not (root() / "original/ghidra_project.json").is_file():
            self.skipTest("the pinned Ghidra project is absent")

    def test_set_constant_original_versus_candidate(self):
        self.require_ghidra()
        handle, context, buffer = 0x101DE4000, 0x101DE4100, 0x101DE4300
        experiment = {
            "function": "gfx_set_constant_buffer",
            "entry_rva": "0x15ec36a", "end_rva": "0x15ec3b5",
            "scope": "function_invocation", "return_rva": "0x15ec3b5",
            "original": {"name": "_GfxSetConstantBuffer",
                         "scope": "function"},
            "max_steps": 64,
            "regions": [
                {"address": hex(handle),
                 "bytes": context.to_bytes(8, "little").hex(), "access": "read"},
                {"address": hex(context), "size": 0x200, "fill": 0,
                 "access": "read_write"},
                {"address": hex(buffer),
                 "bytes": (0x10).to_bytes(4, "little").hex() + "00" * 12,
                 "access": "read"}],
            "registers": {"RDI": hex(handle), "RSI": hex(buffer),
                          "RCX": "0x0", "R9": "0xffffffff", "RDX": "0x2",
                          "RAX": "0x6000007c7140", "RBP": "0x306fe0180"}}
        document = fd.evaluate("gfx_set_constant_buffer", experiment,
                               self.host(), support.scratch(self))
        self.assertEqual(document["verdict"], "agree", document["failures"])

        # The same execution is the emulated-original reference: the
        # whole-function return, stack, instruction and register effects are
        # reconstructed by the original emulator, not the candidate.
        result = document["emulated"]["result"]
        self.assertEqual(
            (result["scope"], result["completion"], result["normal_return"],
             result["executed_instructions"], result["supported"]["equivalence"]),
            ("function_invocation", "function_invocation", True, 15,
             "conditional on the declared experiment state"))
        image_base = int(research.load_target()["image_base"])
        self.assertEqual(result["return_pc"], hex(image_base + 0x15EC3B5))
        self.assertEqual(int(result["exit_rsp"], 16),
                         int(result["entry_rsp"], 16) + 8)
        self.assertEqual(result["access"]["undeclared"], 0)
        handle_region, context_region, buffer_region = result["regions"]
        self.assertEqual(handle_region["post"], handle_region["pre"])
        self.assertEqual(buffer_region["post"], buffer_region["pre"])
        pre = bytes.fromhex(context_region["pre"])
        post = bytes.fromhex(context_region["post"])
        self.assertEqual(post[0xC8:0xCC], (4).to_bytes(4, "little"))
        self.assertEqual(post[0xD0:0xD8], buffer.to_bytes(8, "little"))
        self.assertEqual(post[0x128], 1)
        for start, end in ((0, 0xC8), (0xCC, 0xD0), (0xD8, 0x128),
                           (0x129, 0x200)):
            self.assertEqual(pre[start:end], post[start:end])
        self.assertEqual(result["registers"]["RAX"], hex(context))
        self.assertEqual(result["registers"]["RBP"], "0x306fe0180")
        self.assertEqual(result["registers"]["R9"][-1], "4")

    def test_mismatched_original_function_is_incomparable(self):
        self.require_ghidra()
        experiment = {
            "function": "gfx_set_constant_buffer",
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "scope": "function_invocation", "return_rva": "0x15ed182",
            "original": {"name": "_GfxForceWireframe",
                         "scope": "function"},
            "regions": [{"address": "0x101de4000", "bytes": "00" * 16,
                         "access": "read_write"}],
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f"}}
        with mock.patch.object(fd.research, "emulate") as emulated:
            with self.assertRaises(fd.DifferentialError) as refused:
                fd.evaluate("gfx_set_constant_buffer", experiment,
                            self.host(), support.scratch(self))
        self.assertIn("incomparable", str(refused.exception))
        emulated.assert_not_called()

    def test_force_wireframe_original_versus_candidate(self):
        self.require_ghidra()
        size = 0x1A0
        experiment = {
            "function": "gfx_force_wireframe",
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "scope": "function_invocation", "return_rva": "0x15ed182",
            "original": {"name": "_GfxForceWireframe",
                         "scope": "function"},
            "max_steps": 64,
            "regions": [{"address": "0x101de4000",
                         "bytes": fc.wireframe_pattern(size).hex(),
                         "access": "read_write"}],
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f",
                          "RAX": "0xdeadbeef", "RBP": "0xfeedface"}}
        document = fd.evaluate("gfx_force_wireframe", experiment,
                               self.host(), support.scratch(self))
        self.assertEqual(document["verdict"], "agree", document["failures"])

        # The emulated original wrote exactly the one byte at the declared
        # offset and preserved every other byte and initial register.
        result = document["emulated"]["result"]
        self.assertEqual(
            (result["executed_instructions"], result["termination"],
             result["normal_return"], result["completion"],
             result["tool"]["name"], result["access"]["undeclared"]),
            (5, "return", True, "function_invocation",
             "ghidra-pcode-emulator", 0))
        region, = result["regions"]
        self.assertEqual((region["address"], region["size"], region["access"]),
                         ("0x101de4000", size, "read_write"))
        pre = bytes.fromhex(region["pre"])
        post = bytes.fromhex(region["post"])
        self.assertEqual(pre[:0x194], post[:0x194])
        self.assertEqual(post[0x194], 0x7F)
        self.assertEqual(pre[0x195:], post[0x195:])
        self.assertEqual(
            (result["initial_registers"]["RDI"], result["initial_registers"]["RAX"],
             result["initial_registers"]["RBP"], result["registers"]["RIP"]),
            ("0x101de4000", "0xdeadbeef", "0xfeedface",
             hex(int(research.load_target()["image_base"]) + 0x15ED182)))


# --- Live reconstructed depth-state differential ------------------------------

REPLACEMENT = "eu4_gl_live_create_depth_stencil_state"
CANDIDATE = {"library": "/admitted/libeu4-gl-live.dylib", "sha256": "c" * 64,
             "symbol": REPLACEMENT, "retained": "artifacts/libeu4-gl-live.dylib"}
DESCRIPTOR_ADDRESS = 0x7FFFE0001200
OBJECT_ADDRESS = 0x7F0000001000


def _depth_effect(descriptor: bytes) -> bytes:
    """The verified original effect for one descriptor, as the CPU contract."""
    effect = bytearray(0x4C)
    effect[0x24:0x4C] = descriptor
    effect[0x00] = descriptor[0x00]
    effect[0x01] = 1 if int.from_bytes(descriptor[0x04:0x08], "little") == 1 else 0
    effect[0x04:0x08] = (0x200 + int.from_bytes(descriptor[0x08:0x0C], "little")).to_bytes(4, "little")
    effect[0x08] = descriptor[0x0C]
    effect[0x0C:0x10] = descriptor[0x10:0x14]
    effect[0x10:0x14] = descriptor[0x14:0x18]
    effect[0x14:0x18] = (0x200 + int.from_bytes(descriptor[0x24:0x28], "little")).to_bytes(4, "little")
    for target, source in ((0x18, 0x18), (0x1C, 0x1C), (0x20, 0x20)):
        op = int.from_bytes(descriptor[source:source + 4], "little")
        table = (0, 1, 0x8507, 0x8508, 0x150A, 0x1E02, 0x1E03)
        effect[target:target + 4] = (table[op - 1] if 1 <= op <= 7 else 0x1E00).to_bytes(4, "little")
    return bytes(effect)


def _descriptor() -> bytes:
    descriptor = bytearray(0x28)
    descriptor[0x00] = 1
    descriptor[0x04:0x08] = (1).to_bytes(4, "little")
    descriptor[0x08:0x0C] = (3).to_bytes(4, "little")
    descriptor[0x0C] = 1
    descriptor[0x10:0x14] = (0xFF).to_bytes(4, "little")
    descriptor[0x14:0x18] = (0x0F).to_bytes(4, "little")
    descriptor[0x18:0x1C] = (1).to_bytes(4, "little")
    descriptor[0x1C:0x20] = (7).to_bytes(4, "little")
    descriptor[0x20:0x24] = (3).to_bytes(4, "little")
    descriptor[0x24:0x28] = (5).to_bytes(4, "little")
    return bytes(descriptor)


def _live_state(*, descriptor: bytes | None = None, effect: bytes | None = None,
                caller_rva: int = 0x149AED6, invocation: int = 1,
                candidate: bool = True, returned: int | None = None,
                tier: str | None = None, preserved: bool = True,
                descriptor_address: int = DESCRIPTOR_ADDRESS,
                object_address: int = OBJECT_ADDRESS,
                rva: str = "0x15e9d61", mode: str | None = None,
                path: str | None = None):
    descriptor = _descriptor() if descriptor is None else descriptor
    effect = _depth_effect(descriptor) if effect is None else effect
    returned = object_address if returned is None else returned
    mutated = bytearray(descriptor)
    mutated[0x0C] = 0
    exit_descriptor = descriptor if preserved else bytes(mutated)
    memory = {
        "entry": {"description": {"address": descriptor_address,
                                  "bytes": descriptor.hex()}},
        "exit": {"description": {"address": descriptor_address,
                                 "bytes": exit_descriptor.hex()},
                 "object": {"address": returned or None,
                            "bytes": effect.hex() if returned else None}},
    }
    observation = {
        "status": "observed",
        "evidence_tier": tier or ("authentic-candidate" if candidate else "authentic-original"),
        "admission": {"complete": True, "selected": invocation},
        "image_base": 0x100000000,
        "return_address": 0x100000000 + caller_rva,
        "invocation": invocation,
        "registers": {"entry": {"rdi": 0x101DE4000, "rsi": descriptor_address},
                      "exit": {"rax": returned}},
        "memory": memory,
        "function": {"frame": REPLACEMENT if candidate else "_GfxCreateDepthStencilState",
                     "entry_rva": rva, "frame_pc": 0x7FFF00001000},
    }
    request = {"function": "_GfxCreateDepthStencilState", "rva": rva,
               "executable_sha256": "b" * 64,
               "replacement": ({"symbol": REPLACEMENT, "uuid": "c" * 32}
                               if candidate else None)}
    mode = mode or ("gl-live" if candidate else "gl")
    record = {"mode": mode,
              "request_sha256": (mode + "r" * 64)[:64],
              "observation_sha256": (mode + "o" * 64)[:64]}
    return {"observation": observation, "request": request, "record": record,
            "path": path or f"/evidence/{mode}-{invocation}"}


class LiveDepthStateDifferentialTests(unittest.TestCase):
    """Correspondence precedes effects; no candidate assertion is consulted.

    Execution provenance and replacement dispatch are admitted before this
    comparison (controls A08-A10 in `test_trace`); this suite covers the
    semantic contract and the dispositions it can produce.
    """

    def test_c01_corresponding_inputs_and_effects_are_exact(self):
        result = fc.compare_depth_state(_live_state(candidate=False), _live_state())
        self.assertEqual(result["disposition"], "exact", result)
        self.assertEqual(result["excluded_offsets"],
                         ["0x2", "0x3", "0x9", "0xa", "0xb"])

    def test_c02_equal_effects_different_descriptor_are_incomparable(self):
        other = bytearray(_descriptor())
        other[0x08:0x0C] = (4).to_bytes(4, "little")
        result = fc.compare_depth_state(
            _live_state(candidate=False),
            _live_state(descriptor=bytes(other), effect=_depth_effect(_descriptor())))
        self.assertEqual(result["disposition"], "incomparable", result)

    def test_c03_same_ordinal_different_context_is_incomparable(self):
        result = fc.compare_depth_state(_live_state(candidate=False),
                                        _live_state(caller_rva=0x149AEEF))
        self.assertEqual(result["disposition"], "incomparable", result)

    def test_c04_distinct_addresses_with_equal_roles_are_comparable(self):
        moved = _live_state(object_address=0x7F0000099000)
        result = fc.compare_depth_state(_live_state(candidate=False), moved)
        self.assertEqual(result["disposition"], "exact", result)

    def test_c05_wrong_return_identity_is_divergent(self):
        null = _live_state(returned=0)
        self.assertEqual(fc.compare_depth_state(_live_state(candidate=False), null)
                         ["disposition"], "divergent")
        aliased = _live_state(object_address=DESCRIPTOR_ADDRESS)
        self.assertEqual(fc.compare_depth_state(_live_state(candidate=False), aliased)
                         ["disposition"], "divergent")

    def test_c06_missing_output_region_is_incomplete(self):
        missing = _live_state()
        missing["observation"]["memory"]["exit"].pop("object")
        self.assertEqual(fc.compare_depth_state(_live_state(candidate=False), missing)
                         ["disposition"], "incomplete")

    def test_c07_one_incorrect_field_is_divergent(self):
        effect = bytearray(_depth_effect(_descriptor()))
        effect[0x04] ^= 0x02        # depth comparison function
        result = fc.compare_depth_state(
            _live_state(candidate=False), _live_state(effect=bytes(effect)))
        self.assertEqual(result["disposition"], "divergent", result)
        self.assertTrue(any("0x4" in finding for finding in result["findings"]), result)

    def test_c07b_descriptor_mutation_is_divergent(self):
        mutated = _live_state(preserved=False)
        result = fc.compare_depth_state(_live_state(candidate=False), mutated)
        self.assertEqual(result["disposition"], "divergent", result)
        self.assertIn("descriptor", " ".join(result["findings"]))

    def test_c07c_partial_overlap_is_divergent(self):
        overlapping = _live_state(object_address=DESCRIPTOR_ADDRESS + 0x10)
        self.assertEqual(fc.compare_depth_state(_live_state(candidate=False), overlapping)
                         ["disposition"], "divergent")

    def test_c08_wrong_descriptor_register_is_incomplete(self):
        wrong = _live_state()
        wrong["observation"]["registers"]["entry"]["rsi"] = DESCRIPTOR_ADDRESS + 0x8
        self.assertEqual(fc.compare_depth_state(_live_state(candidate=False), wrong)
                         ["disposition"], "incomplete")

    def test_c09_candidate_provenance_is_required_for_the_pair(self):
        unlabelled = _live_state(tier="authentic-original")
        result = fc.compare_depth_state(_live_state(candidate=False), unlabelled)
        self.assertEqual(result["disposition"], "unsupported", result)

    def test_g10_reconstructed_gl_reference_is_admitted_against_metal(self):
        result = fc.compare_depth_state(_live_state(mode="gl-live"),
                                        _live_state(mode="metal-live"))
        self.assertEqual(result["disposition"], "exact", result)

    def test_g12_supported_comparison_pairs_are_explicit(self):
        allowed = (("gl", "gl-live"), ("gl", "metal-live"), ("gl-live", "metal-live"))
        refused = (("gl", "gl"), ("gl-live", "gl"), ("metal-live", "gl"),
                   ("metal-live", "gl-live"), ("gl-live", "gl-live"),
                   ("metal-live", "metal-live"))
        for pair in allowed + refused:
            with self.subTest(pair=pair):
                def state(mode):
                    return (_live_state(candidate=False) if mode == "gl"
                            else _live_state(mode=mode))
                result = fc.compare_depth_state(state(pair[0]), state(pair[1]))
                self.assertEqual(
                    result["disposition"],
                    "exact" if pair in allowed else "unsupported", result)

    def test_g13_mode_and_evidence_tier_must_agree(self):
        candidate = _live_state(mode="metal-live")
        for reference in (_live_state(mode="gl-live", tier="authentic-original"),
                          _live_state(candidate=False, tier="authentic-candidate")):
            with self.subTest(reference=reference["record"]["mode"]):
                result = fc.compare_depth_state(reference, candidate)
                self.assertEqual(result["disposition"], "unsupported", result)

    def test_a_different_semantic_entry_is_unsupported(self):
        result = fc.compare_depth_state(_live_state(candidate=False),
                                        _live_state(rva="0x15ec36a"))
        self.assertEqual(result["disposition"], "unsupported", result)
