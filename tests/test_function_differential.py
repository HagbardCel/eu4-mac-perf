"""Original-versus-candidate function differential: role normalisation and
falsification of a deliberately altered candidate observation."""

from __future__ import annotations

import contextlib
import io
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
                              "RBP": "0x306fe0180"},
        "function": {"name": "_GfxSetConstantBuffer", "entry_rva": "0x15ec36a",
                     "body": [{"start_rva": "0x15ec36a", "end_rva": "0x15ec3b5"}]}}}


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


def _authentic_acquisition(observation: dict) -> tuple[Path, dict]:
    status = observation.get("status")
    source = Path("/tmp/observation").resolve()
    return source, {
        "mode": "gl", "acquisition": str(source),
        "operational": {"ok": True, "problems": []},
        "scientific": {"status": status, "problems": []},
        "ok": status in ("observed", "captured"),
        "request": {"executable_sha256": "a" * 64},
        "admitted": observation}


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
                              "RSI": "0x7f", "RBP": "0xfeedface"},
        "function": {"name": "_GfxForceWireframe", "entry_rva": "0x15ed175",
                     "body": [{"start_rva": "0x15ed175", "end_rva": "0x15ed182"}]}}}
    candidate = {"function": "gfx_force_wireframe", "object_size": size - offset,
                 "value": 0x7F, "pre": pattern[offset:].hex(),
                 "post": bytes(post)[offset:].hex()}
    return experiment, emulated, candidate, pattern


class FunctionDifferentialTests(unittest.TestCase):
    def _evaluate(self, experiment, *, function="gfx_set_constant_buffer",
                  emulated=None, candidate=None, error=None,
                  observation=None):
        if emulated is None:
            emulated = _emulation_set_constant()
        if candidate is None:
            candidate = _candidate_set_constant()
        authentic = _authentic_acquisition(observation) if observation is not None else None
        with mock.patch.object(fd.research, "emulate", return_value=emulated), \
                mock.patch.object(fd.fc, "run_host", return_value=(candidate, error)):
            return fd.evaluate(function, experiment, Path(SONAME), Path("/tmp"),
                               authentic=authentic)

    def _candidate_with(self, offset, value):
        candidate = _candidate_set_constant()
        post = bytearray.fromhex(candidate["post"])
        post[offset] = value
        candidate["post"] = bytes(post).hex()
        return candidate

    def test_set_constant_roles_and_matching_candidate(self):
        document = self._evaluate(_set_experiment())
        self.assertEqual(document["verdict"], "agree")
        self.assertEqual(document["identity"]["build_association"], "unverified")
        self.assertTrue(document["identity"]["workspace"])
        self.assertTrue(document["diagnostic"])
        self.assertEqual(document["normalised_roles"]["slot"], 0)
        self.assertEqual(document["normalised_roles"]["selector"], 0xFFFFFFFF)

    def test_set_constant_mutation_matrix(self):
        for name, offset, value, fragment in (
                ("word count", 0xC8, 9, "0xc8"),
                ("outside the common window", 0x20, 0xFF, "0x20")):
            with self.subTest(name=name):
                document = self._evaluate(_set_experiment(),
                                          candidate=self._candidate_with(offset, value))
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
        experiment["scope"] = "instruction_window"
        experiment.pop("return_rva")
        experiment["original"]["scope"] = "instruction_window"
        with self.assertRaisesRegex(fd.DifferentialError, "semantic scope"):
            self._evaluate(experiment)
        document = self._evaluate(_set_experiment(), error="host failed")
        self.assertEqual((document["execution"], document["observed"],
                          document["completeness"], document["verdict"]),
                         ("failed", "unobserved", "complete", "error"))
        self.assertIn("host failed", document["failures"])
        experiment = _set_experiment()
        experiment["regions"].append(
            {"address": "0x101de4400", "bytes": "00" * 4, "access": "read"})
        document = self._evaluate(experiment, candidate=self._candidate_with(0xC8, 9))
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
            "evidence_tier": "authentic-original",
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

    def test_unavailable_original_and_missing_host_are_unavailable(self):
        experiment = support.scratch(self) / "experiment.json"
        experiment.write_text(json.dumps(_set_experiment()))

        def run(host, emulated):
            stream = io.StringIO()
            with mock.patch.object(fd.research, "emulate", return_value=emulated), \
                    contextlib.redirect_stdout(stream):
                code = fd.main(["--function", "gfx_set_constant_buffer",
                    "--experiment", str(experiment), "--host", str(host),
                    "--out", str(support.scratch(self) / "out")])
            return code, json.loads(stream.getvalue())

        for emulated, status in (
                ({"status": "unavailable", "detail": "ghidra missing"}, "unavailable"),
                ({"status": "identity_mismatch", "detail": "changed"}, "identity_mismatch"),
                ({"status": "timeout", "detail": "Ghidra exceeded 300s"}, "timeout")):
            code, document = run(Path(SONAME), emulated)
            self.assertEqual((code, document["status"]), (1, status))
        code, document = run(support.scratch(self) / "absent-host", _emulation_set_constant())
        self.assertEqual((code, document["status"]), (1, "unavailable"))
        with mock.patch.object(fd.research, "emulate", return_value=_emulation_set_constant()), \
                mock.patch.object(fd.fc, "run_host",
                                  side_effect=fc.HostUnavailable("host protocol failed")), \
                self.assertRaisesRegex(fd.DifferentialUnavailable, "host protocol failed"):
            fd.evaluate("gfx_set_constant_buffer", _set_experiment(), Path(SONAME), Path("/tmp"))

    def _evaluate_authentic(self, observation):
        with mock.patch.object(fd.research, "emulate") as emulate, \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(_candidate_set_constant(), None)):
            document = fd.evaluate(
                "gfx_set_constant_buffer", _set_experiment(), Path(SONAME),
                Path("/tmp"), authentic=_authentic_acquisition(observation))
        return document, emulate

    def test_authentic_observation_is_the_original_reference(self):
        document, emulate = self._evaluate_authentic(self._authentic_observation())
        self.assertEqual(document["verdict"], "agree", document["failures"])
        self.assertEqual(document["evidence"]["tier"], "authentic-original")
        self.assertIsNone(document["emulated"])
        self.assertEqual(document["identity"]["original_executable_sha256"],
                         "a" * 64)
        self.assertEqual(document["original_observation"]["status"], "observed")
        self.assertEqual([entry["name"] for entry in document["unobservable"]],
                         ["RAX", "RBP"])
        emulate.assert_not_called()

    def test_incomplete_authentic_observation_is_not_run(self):
        observation = self._authentic_observation()
        observation["status"] = "incomplete"
        document = self._evaluate(_set_experiment(), observation=observation)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["execution"], "not-run")
        self.assertEqual(document["missing_observation"]["status"], "incomplete")

    def test_authentic_exit_only_region_is_unaccounted(self):
        for name, address, size in (
                ("created", 0x101DE4400, 0x10),
                ("extended", 0x101DE4100, 0x200)):
            with self.subTest(name=name):
                observation = self._authentic_observation()
                observation["memory"]["exit"][name] = {
                    "address": address, "bytes": "00" * size}
                document, emulate = self._evaluate_authentic(observation)
                self.assertNotEqual(document["verdict"], "agree")
                self.assertEqual((document["verdict"], document["completeness"]),
                                 ("incomplete", "incomplete"))
                effects = [item for item in document["unaccounted_effects"]
                           if item.get("name") == name]
                self.assertEqual(len(effects), 1, document["unaccounted_effects"])
                self.assertEqual((effects[0].get("address"), effects[0].get("length")),
                                 (hex(address), size))
                self.assertNotIn(name,
                                 document["original_observation"]["memory"]["entry"])
                emulate.assert_not_called()

    def test_uncompared_declared_region_is_incomplete(self):
        experiment = _set_experiment()
        experiment["regions"].append(
            {"address": "0x101de4400", "bytes": "00" * 4, "access": "read"})
        document = self._evaluate(experiment)
        self.assertEqual(document["verdict"], "incomplete")
        self.assertEqual(document["uncompared_regions"], ["0x101de4400"])

    def _evaluate_force(self, **case):
        experiment, emulated, candidate, pattern = _wireframe_case(**case)
        with mock.patch.object(fd.research, "emulate", return_value=emulated), \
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
        experiment["original"] = {"name": "_GfxSetConstantBuffer", "scope": "function"}
        experiment["scope"] = "function_invocation"
        experiment["return_rva"] = "0x15ec3c0"
        document = self._evaluate(experiment)
        self.assertEqual(document["verdict"], "agree")
        self.assertEqual(document["identity"]["original_scope"], "function")
        self.assertEqual(document["original"]["body"],
                         [{"start_rva": "0x15ec36a", "end_rva": "0x15ec3b5"}])
        for change, message in (
                ({"original": {"name": "_GfxSetConstantBuffer",
                               "scope": "instruction_window"}},
                 "instruction-window comparison"),
                ({"original": {"name": "_Other", "scope": "function"}},
                 "incomparable"),
                ({"original": {"name": "_GfxSetConstantBuffer", "scope": "function"},
                  "scope": "instruction_window"},
                 "whole-function comparison")):
            with self.subTest(change=change), \
                    self.assertRaisesRegex(fd.DifferentialError, message):
                self._evaluate(dict(experiment, **change))

    def test_original_scope_and_frame_binding(self):
        observation = self._authentic_observation()
        observation["function"]["frame"] = "_Other"
        with self.assertRaisesRegex(fd.DifferentialError,
                                    "declared original function"):
            self._evaluate(_set_experiment(), observation=observation)
        experiment = _set_experiment()
        experiment["entry_rva"] = "0x15ed175"
        experiment["original"] = {"name": "_GfxForceWireframe",
                                  "scope": "function"}
        observation = self._authentic_observation()
        observation["function"] = {"frame": "_GfxForceWireframe",
                                   "entry_rva": "0x15ed175"}
        with self.assertRaisesRegex(fd.DifferentialError, "incomparable"):
            self._evaluate(experiment, observation=observation)

    def test_authentic_mangled_symbol_normalized_once(self):
        experiment = _set_experiment()
        experiment["original"] = {"name": "__ZN2NS3FooEv", "scope": "function"}
        observation = self._authentic_observation()
        observation["function"] = {
            "symbol_name": "__ZN2NS3FooEv", "frame": "legacy-display-name",
            "entry_rva": experiment["entry_rva"]}
        scope = fd._original_scope(experiment, observation)
        self.assertTrue(scope["authentic"])
        self.assertEqual(scope["name"], "__ZN2NS3FooEv")
        self.assertEqual(fd.trace.observed_function_identity(observation["function"]),
                         "__ZN2NS3FooEv")
        wrong = self._authentic_observation()
        wrong["function"] = {
            "symbol_name": "__GfxSetConstantBuffer", "frame": "_GfxSetConstantBuffer",
            "entry_rva": experiment["entry_rva"]}
        with self.assertRaisesRegex(fd.DifferentialError, "declared original function"):
            fd._original_scope(_set_experiment(), wrong)

    def test_authentic_original_and_adapter_identity_binding(self):
        for name in ("_GfxSetConstantBuffer", "GfxSetConstantBuffer"):
            with self.subTest(original=name):
                experiment = _set_experiment()
                experiment["original"] = {"name": name, "scope": "function"}
                observation = self._authentic_observation()
                with mock.patch.object(fd.research, "emulate") as emulate, \
                        mock.patch.object(fd.fc, "run_host",
                                          return_value=(_candidate_set_constant(), None)) as host:
                    document = fd.evaluate(
                        "gfx_set_constant_buffer", experiment, Path(SONAME),
                        Path("/tmp"), authentic=_authentic_acquisition(observation))
                self.assertEqual(document["verdict"], "agree", document["failures"])
                host.assert_called_once()
                emulate.assert_not_called()
        experiment = _set_experiment()
        experiment["function"] = "gfx_force_wireframe"
        experiment["original"] = {"name": "_GfxSetConstantBuffer", "scope": "function"}
        observation = self._authentic_observation()
        with mock.patch.object(fd.fc, "run_host") as host:
            with self.assertRaisesRegex(fd.DifferentialError,
                                        "incomparable with the candidate adapter"):
                fd.evaluate("gfx_force_wireframe", experiment, Path(SONAME),
                            Path("/tmp"), authentic=_authentic_acquisition(observation))
            host.assert_not_called()
        experiment = _set_experiment()
        experiment["entry_rva"] = "0x15ec36b"
        with mock.patch.object(fd.fc, "run_host") as host:
            with self.assertRaisesRegex(fd.DifferentialError, "declared entry"):
                fd.evaluate("gfx_set_constant_buffer", experiment, Path(SONAME),
                            Path("/tmp"), authentic=_authentic_acquisition(observation))
            host.assert_not_called()

    def test_wrong_entry_precedes_identity_resolution(self):
        experiment = _set_experiment()
        observation = self._authentic_observation()
        observation["function"] = {
            "symbol_name": "Other::Foo(int)", "frame": "Other::Foo(int)",
            "entry_rva": hex(int(experiment["entry_rva"], 16) + 1)}
        with mock.patch.object(fd.trace, "_corpus_aliases",
                               side_effect=AssertionError("corpus consulted")) as corpus:
            with self.assertRaisesRegex(fd.DifferentialError, "declared entry"):
                fd._original_scope(experiment, observation)
            corpus.assert_not_called()

    def test_authentic_identity_prerequisite_cli_is_unavailable(self):
        scratch = support.scratch(self)
        experiment_path = scratch / "experiment.json"
        experiment_path.write_text(json.dumps(_set_experiment()))
        source = scratch / "observation"
        source.mkdir()
        report = {
            "mode": "gl", "acquisition": str(source.resolve()),
            "operational": {"ok": False, "problems": [
                f"{fd.trace.IDENTITY_PREREQUISITE}: corpus unavailable"]},
            "scientific": {"status": "unavailable", "problems": []},
            "admitted": None}
        argv = ["--function", "gfx_set_constant_buffer",
                "--experiment", str(experiment_path), "--host", str(scratch / "host"),
                "--observation", str(source)]
        with mock.patch.object(fd.trace, "acquisition_report", return_value=report), \
                contextlib.redirect_stdout(stream := io.StringIO()):
            code = fd.main([*argv, "--out", str(scratch / "out")])
        self.assertEqual(code, 1)
        document = json.loads(stream.getvalue())
        self.assertEqual(document["status"], "unavailable")
        self.assertIn(fd.trace.IDENTITY_PREREQUISITE, document["detail"])
        report = {**report, "operational": {
            "ok": False, "problems": ["display restoration failed"]}}
        with mock.patch.object(fd.trace, "acquisition_report", return_value=report), \
                contextlib.redirect_stdout(stream := io.StringIO()):
            code = fd.main([*argv, "--out", str(scratch / "out-ordinary")])
        self.assertEqual(code, 2)
        document = json.loads(stream.getvalue())
        self.assertEqual(document["verdict"], "error")
        self.assertNotIn("status", document)

    def test_wireframe_interior_pointer_scope_and_host_input(self):
        size, offset, value = 0x1B0, 0x10, 0x7F
        pattern = bytes((index * 13 + 5) & 0xFF for index in range(size))
        post = bytearray(pattern)
        post[offset + fc.FORCE_WIREFRAME_OFFSET] = value
        base = 0x101DE4000
        spec = fe.force_wireframe_observation({
            "regions": [{"address": base, "pre": pattern, "post": bytes(post)}],
            "registers": {"RDI": base + offset, "RSI": value, "RBP": 0xFEEDFACE},
            "exit_registers": {"RBP": 0xFEEDFACE}})
        self.assertEqual((spec["extent"], spec["host"], spec["unaccounted_effects"]),
                         (0x1A0, {"value": value, "size": 0x1A0}, []))
        self.assertEqual((spec["pre"], spec["post"]),
                         (pattern[offset:], bytes(post)[offset:]))
        self.assertEqual(spec["compared"], (
            {"region": base, "offset": offset, "length": 0x1A0, "kind": "object"},))
        self.assertEqual(spec["guards"], [{"region": hex(base), "offset": 0,
                                           "length": offset,
                                           "kind": "original-only unchanged"}])
        lines = fc.protocol_text(spec).splitlines()
        self.assertEqual(lines[:3], ["gfx_force_wireframe", "7f", "416"])
        self.assertEqual(lines[3], pattern[offset:].hex())

    def test_pointer_role_is_normalised_and_checked(self):
        candidate = self._candidate_with(
            slice(0xD0, 0xD8), (0x123456789).to_bytes(8, "little"))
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
        with mock.patch.object(fd.research, "emulate") as emulated, \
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

        def check(spec_fields, observed, differs):
            spec = {"function": "gfx_force_wireframe", "extent": 1,
                    "pre": b"\x00", "post": b"\x00", "fields": spec_fields}
            result = fc.compare_observation(spec, {**base, **observed}, None)
            if differs:
                self.assertTrue(result)
            else:
                self.assertEqual(result, [])

        check({"value": True}, {"value": 1}, True)
        check({"value": True}, {"value": True}, False)
        check({"value": None}, {}, True)
        check({"value": None}, {"value": None}, False)
        check({"object_size": 416}, {"object_size": 416.0}, True)
        check({"object_size": 416}, {"object_size": True}, True)
        check({"object_size": 416}, {"object_size": 416}, False)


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
