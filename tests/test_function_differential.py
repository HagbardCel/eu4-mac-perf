"""Original-versus-candidate function differential: role normalisation and
falsification of a deliberately altered candidate observation."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from tests import support
from tools import function_differential as fd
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
        "initial_registers": {"RBP": "0x306fe0180"}}}


def _candidate_set_constant() -> dict:
    pre = bytes(0x130)
    post = bytearray(pre)
    post[0xC8:0xCC] = (4).to_bytes(4, "little")
    post[0xD0:0xD8] = (0xDEAD0000).to_bytes(8, "little")
    post[0x128] = 1
    return {"context_size": 0x130, "pre": pre.hex(), "post": bytes(post).hex(),
            "returned_context": True, "stored_buffer": "argument",
            "handle_preserved": True, "buffer_preserved": True}


def _set_experiment() -> dict:
    return {
        "function": "gfx_set_constant_buffer",
        "entry_rva": "0x15ec36a", "end_rva": "0x15ec3b5",
        "scope": "function_invocation", "return_rva": "0x15ec3b5",
        "original": {"name": "_GfxSetConstantBuffer",
                     "scope": "function"},
        "regions": [
            {"address": "0x101de4000", "bytes": "0041de0101000000",
             "access": "read"},
            {"address": "0x101de4100", "size": 0x200, "fill": 0,
             "access": "read_write"},
            {"address": "0x101de4300", "bytes": "10000000" + "00" * 12,
             "access": "read"}],
        "registers": {"RDI": "0x101de4000", "RSI": "0x101de4300",
                      "RCX": "0x0", "R9": "0xffffffff"}}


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

    def test_force_wireframe_roles_and_matching_candidate(self):
        size = 0x1A0
        pattern = bytes((index * 13 + 5) & 0xFF for index in range(size))
        post = bytearray(pattern)
        post[fc.FORCE_WIREFRAME_OFFSET] = 0x7F
        experiment = {
            "function": "gfx_force_wireframe",
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "scope": "function_invocation", "return_rva": "0x15ed182",
            "original": {"name": "_GfxForceWireframe",
                         "scope": "function"},
            "regions": [
                {"address": "0x101de4000", "bytes": pattern.hex(),
                 "access": "read_write"}],
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f"}}
        emulated = {"status": "completed", "result": {
            "status": "completed", "regions": [
                {"address": "0x101de4000", "size": size,
                 "access": "read_write", "pre": pattern.hex(),
                 "post": bytes(post).hex()}],
            "registers": {"RAX": "0xdeadbeef", "RBP": "0xfeedface"},
            "initial_registers": {"RBP": "0xfeedface"}}}
        candidate = {"function": "gfx_force_wireframe", "object_size": size,
                     "value": 0x7F, "pre": pattern.hex(), "post": bytes(post).hex()}
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxForceWireframe",
                                                     "0x15ed175", "0x15ed182")), \
                mock.patch.object(fd.research, "emulate", return_value=emulated), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(candidate, None)) as host_run:
            document = fd.evaluate("gfx_force_wireframe", experiment,
                                   Path(SONAME), Path("/tmp"))
        self.assertEqual(document["verdict"], "agree")
        self.assertIn(pattern.hex(), host_run.call_args.args[1])


    def test_original_scope_binding(self):
        experiment = _set_experiment()
        experiment["original"] = {"name": "_GfxSetConstantBuffer",
                                  "scope": "function"}
        experiment["scope"] = "function_invocation"
        experiment["return_rva"] = "0x15ec3c0"
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxSetConstantBuffer",
                                                     "0x15ec36a", "0x15ec3b5")), \
                mock.patch.object(fd.research, "emulate",
                                  return_value=_emulation_set_constant()), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=(_candidate_set_constant(), None)):
            document = fd.evaluate("gfx_set_constant_buffer", experiment,
                                   Path(SONAME), Path("/tmp"))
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

    def test_interior_force_wireframe_pointer_is_scoped(self):
        size = 0x1B0
        offset = 0x10
        pattern = bytes((index * 11 + 7) & 0xFF for index in range(size))
        post = bytearray(pattern)
        post[offset + fc.FORCE_WIREFRAME_OFFSET] = 0x7F
        experiment = {
            "function": "gfx_force_wireframe",
            "entry_rva": "0x15ed175", "end_rva": "0x15ed182",
            "scope": "function_invocation", "return_rva": "0x15ed182",
            "original": {"name": "_GfxForceWireframe",
                         "scope": "function"},
            "regions": [{"address": "0x101de4000", "bytes": pattern.hex(),
                         "access": "read_write"}],
            "registers": {"RDI": hex(0x101de4000 + offset), "RSI": "0x7f"}}
        emulated = {"status": "completed", "result": {
            "status": "completed", "regions": [
                {"address": "0x101de4000", "size": size,
                 "access": "read_write", "pre": pattern.hex(),
                 "post": bytes(post).hex()}],
            "registers": {"RAX": "0xdeadbeef", "RBP": "0xfeedface"},
            "initial_registers": {"RBP": "0xfeedface"}}}
        candidate = {"function": "gfx_force_wireframe",
                     "object_size": size - offset, "value": 0x7F,
                     "pre": pattern[offset:].hex(), "post": bytes(post)[offset:].hex()}
        with mock.patch.object(fd.research, "query",
                               return_value=_address("_GfxForceWireframe",
                                                     "0x15ed175", "0x15ed182")), \
                mock.patch.object(fd.research, "emulate", return_value=emulated), \
                mock.patch.object(fd.fc, "run_host", return_value=(candidate, None)):
            document = fd.evaluate("gfx_force_wireframe", experiment,
                                   Path(SONAME), Path("/tmp"))
        self.assertEqual(document["verdict"], "agree", document["failures"])
        self.assertEqual(document["comparison"]["accounting"]["compared"][0]["offset"],
                         offset)
        self.assertEqual(document["normalised_roles"]["size"], size - offset)

    def test_registry_adapter_reaches_shared_runner(self):
        adapter = {
            "original": "_GfxSetConstantBuffer",
            "scope": "function",
            "roles": lambda experiment, result: {"value": 1},
            "protocol": lambda roles: "test_function\n1\n",
            "compare": lambda roles, observed, error: (
                [] if error is None else [error]),
        }
        experiment = _set_experiment()
        experiment["function"] = "test_function"
        with mock.patch.dict(fd.experiments.REGISTRY,
                             {"test_function": adapter}), \
                mock.patch.object(fd.research, "query",
                                  return_value=_address("_GfxSetConstantBuffer",
                                                        "0x15ec36a", "0x15ec3b5")), \
                mock.patch.object(fd.research, "emulate",
                                  return_value=_emulation_set_constant()), \
                mock.patch.object(fd.fc, "run_host",
                                  return_value=({"function": "test_function"},
                                                None)) as host_run:
            document = fd.evaluate("test_function", experiment,
                                   Path(SONAME), Path("/tmp"))
        self.assertEqual(host_run.call_args.args[1], "test_function\n1\n")
        self.assertEqual(document["verdict"], "agree")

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

    def test_cli_summary_reports_dimensions_and_artifact(self):
        import contextlib
        import io
        import tempfile
        document = {"format": fd.FORMAT, "function": "gfx_set_constant_buffer",
                    "verdict": "differ", "execution": "completed",
                    "observed": "diverge", "completeness": "incomplete",
                    "failures": ["x"]}
        with tempfile.TemporaryDirectory() as directory:
            experiment = Path(directory) / "experiment.json"
            experiment.write_text("{}")
            output = Path(directory) / "out"
            with mock.patch.object(fd, "evaluate", return_value=document), \
                    contextlib.redirect_stdout(io.StringIO()) as stdout:
                code = fd.main(["--function", "gfx_set_constant_buffer",
                                "--experiment", str(experiment),
                                "--out", str(output)])
            summary = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual((summary["execution"], summary["observed"],
                          summary["completeness"]),
                         ("completed", "diverge", "incomplete"))
        self.assertTrue(summary["artifact"].endswith("differential.json"))

class DifferentialIntegrationTests(unittest.TestCase):
    def host(self) -> Path:
        host = support.REPO_ROOT / f".build/arm64/{SONAME}"
        if not host.is_file():
            self.skipTest(f"function host is not built: {host}")
        return host

    def require_ghidra(self):
        if not os.environ.get("GHIDRA_INSTALL") or not os.environ.get("JAVA_HOME"):
            self.skipTest("GHIDRA_INSTALL and JAVA_HOME are not provisioned")
        if not (Path("/Users/fabian/eu4-science") / "original/ghidra_project.json").is_file():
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
                         "bytes": fc._wireframe_pattern(size).hex(),
                         "access": "read_write"}],
            "registers": {"RDI": "0x101de4000", "RSI": "0x7f",
                          "RAX": "0xdeadbeef", "RBP": "0xfeedface"}}
        document = fd.evaluate("gfx_force_wireframe", experiment,
                               self.host(), support.scratch(self))
        self.assertEqual(document["verdict"], "agree", document["failures"])


if __name__ == "__main__":
    unittest.main()
