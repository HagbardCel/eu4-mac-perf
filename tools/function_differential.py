"""One original-versus-candidate function experiment through the shared host.

The experiment declares the candidate function identity, the original function
identity and comparison scope, the emulation window, registers and explicit
memory regions. The original is executed through the emulated-original adapter;
the reconstructed function is executed through the trusted generic host with a
candidate-owned typed development adapter. The result records the resolved
original function, executed window, comparison scope and candidate build
identity.

This is not independent qualification. The trusted comparison constants and
host runner remain in validation/function_compare.py; the development role
mapping, protocol construction and effect comparison live in the
candidate-admitted renderer/engine/function_experiments.py. A new function adds
one registry entry there, not a new harness or tool.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from renderer.engine import function_experiments as experiments
from tools import process, research, trace
from tools.evidence import admit_output, sha256_file
from validation import function_compare as fc

FORMAT = "eu4-function-differential/v2"
FUNCTIONS = experiments.FUNCTIONS
DEFAULT_HOST = Path(".build/arm64/eu4-function-host")
REPO_ROOT = Path(__file__).resolve().parent.parent


class DifferentialError(RuntimeError):
    """The experiment or one of its executions is not comparable."""


def _emulation_request(experiment: dict) -> dict:
    return {key: experiment[key] for key in research.EMULATION_KEYS
            if key in experiment}


def _original_scope(experiment: dict) -> dict:
    original = experiment.get("original")
    if (not isinstance(original, dict) or
            not isinstance(original.get("name"), str) or
            original.get("scope") not in ("instruction_window", "function")):
        raise DifferentialError(
            "the experiment must declare original.name and original.scope")
    entry_text, end_text = experiment.get("entry_rva"), experiment.get("end_rva")
    if not isinstance(entry_text, str) or not isinstance(end_text, str):
        raise DifferentialError("the experiment must declare entry_rva and end_rva")
    entry, end = int(entry_text, 16), int(end_text, 16)
    if end <= entry:
        raise DifferentialError("the experiment window is empty")
    document = research.query("function", f"0x{entry:x}")
    if document.get("status") != "present":
        raise DifferentialError(
            f"the original function at 0x{entry:x} is not resolved: "
            f"{document.get('status')}")
    function = document.get("result")
    if not isinstance(function, dict) or function.get("name") != original["name"]:
        raise DifferentialError(
            "the declared original function identity does not match the resolved "
            "function")
    body = function.get("body")
    if not isinstance(body, list) or not body:
        raise DifferentialError("the resolved original function has no body")
    try:
        ranges = [(int(item["start_rva"], 16), int(item["end_rva"], 16))
                  for item in body]
    except (KeyError, TypeError, ValueError):
        raise DifferentialError("the resolved original function body is malformed") from None
    if not any(start <= entry and end <= stop for start, stop in ranges):
        raise DifferentialError(
            "the declared window is not inside the resolved original function")
    emulation_scope = experiment.get("scope", "instruction_window")
    if original["scope"] == "function":
        if emulation_scope != "function_invocation":
            raise DifferentialError(
                "whole-function comparison requires the function_invocation "
                "emulation scope")
        if ranges != [(entry, end)]:
            raise DifferentialError(
                "the declared window is not the whole resolved function")
    elif emulation_scope != "instruction_window":
        raise DifferentialError(
            "an instruction-window comparison cannot use the function_invocation "
            "emulation scope")
    return {"name": original["name"], "scope": original["scope"],
            "entry_rva": f"0x{entry:x}", "end_rva": f"0x{end:x}",
            "emulation_scope": emulation_scope,
            "body": [{"start_rva": f"0x{start:x}", "end_rva": f"0x{stop:x}"}
                     for start, stop in ranges]}


def _authentic_scope(experiment: dict) -> dict:
    """The whole-function scope of an authentic observation, without Ghidra."""
    original = experiment.get("original")
    if (not isinstance(original, dict)
            or not isinstance(original.get("name"), str)
            or original.get("scope") != "function"):
        raise DifferentialError(
            "an authentic observation compares a whole-function invocation")
    entry_text = experiment.get("entry_rva")
    if not isinstance(entry_text, str):
        raise DifferentialError("the experiment must declare entry_rva")
    entry = int(entry_text, 16)
    # The authentic reference is the observed invocation: its symbol, RVA and
    # verified return boundary, not an emulation-oriented instruction window.
    return {"name": original["name"], "scope": "function",
            "entry_rva": f"0x{entry:x}", "end_rva": None,
            "emulation_scope": None, "body": [], "authentic": True}


def _authentic_original(experiment: dict, observation: dict) -> tuple:
    """Translate an admitted authentic observation into adapter inputs.

    Returns (adapter_experiment, result, incomplete). The observation's entry
    registers and entry-pinned memory are the original authority; a missing
    register or memory effect yields an incomplete classification instead of a
    substituted default.
    """
    status = observation.get("status")
    if status not in ("observed", "captured"):
        return None, None, {"status": status,
                            "detail": observation.get("detail"),
                            "reason": "the admitted authentic observation is incomplete"}
    frame = observation.get("function") or {}
    original = experiment["original"]
    # The LLDB frame symbol omits the Mach-O leading underscore of the static name.
    def identity(name):
        return name.lstrip("_") if isinstance(name, str) else name
    if identity(frame.get("frame")) != identity(original["name"]):
        raise DifferentialError(
            "the observed frame is not the declared original function")
    entry = frame.get("entry_rva")
    if (not isinstance(entry, str)
            or int(experiment["entry_rva"], 16) != int(entry, 16)):
        raise DifferentialError(
            "the observation does not describe the declared entry")
    if observation.get("returned") is not True:
        raise DifferentialError(
            "the authentic observation has no verified return boundary")
    registers = observation.get("registers") or {}
    entry_regs = registers.get("entry") or {}
    exit_regs = registers.get("exit") or {}
    memory = observation.get("memory") or {}
    entry_mem = memory.get("entry") or {}
    exit_mem = memory.get("exit") or {}
    if not entry_regs or not exit_regs or not entry_mem:
        return None, None, {
            "reason": "the observation has no complete register or memory effect"}
    adapter = experiments.REGISTRY[experiment["function"]]
    observed = {name.upper() for name in entry_regs}
    observed_exit = {name.upper() for name in exit_regs}
    missing_entry = [name for name in adapter.get("entry_registers", ())
                     if name not in observed]
    missing_exit = [name for name in adapter.get("exit_registers", ())
                    if name not in observed_exit]
    if missing_entry or missing_exit:
        return None, None, {
            "reason": "the observation is missing required registers",
            "missing_entry_registers": missing_entry,
            "missing_exit_registers": missing_exit}
    for name, record in entry_mem.items():
        if (not isinstance(record, dict)
                or not isinstance(record.get("address"), int)
                or not isinstance(record.get("bytes"), str)):
            raise DifferentialError(f"the {name} entry memory is malformed")
        exit_record = exit_mem.get(name)
        if not isinstance(exit_record, dict) or not isinstance(exit_record.get("bytes"), str):
            return None, None, {
                "reason": "the observation is missing a required memory effect",
                "missing_memory_roles": [name]}
        if len(bytes.fromhex(exit_record["bytes"])) != len(bytes.fromhex(record["bytes"])):
            raise DifferentialError(f"the {name} memory effect changed extent")
    adapter_experiment = dict(
        experiment, authentic=True,
        registers={name.upper(): hex(value) for name, value in entry_regs.items()},
        regions=[{"address": hex(record["address"]), "bytes": record["bytes"]}
                 for record in entry_mem.values()])
    result = {
        "regions": [{"address": hex(entry_mem[name]["address"]),
                     "pre": entry_mem[name]["bytes"],
                     "post": exit_mem[name]["bytes"]} for name in entry_mem],
        "registers": {name.upper(): hex(value)
                      for name, value in exit_regs.items()},
        "initial_registers": {name.upper(): hex(value)
                              for name, value in entry_regs.items()},
    }
    return adapter_experiment, result, None


def _build_identity(host: Path) -> dict:
    identity = {"candidate_host": str(host),
                "candidate_host_sha256": None,
                "candidate_commit": None,
                "candidate_worktree_dirty": None,
                "candidate_build_association": "unverified",
                "candidate_build_note": "the host digest and worktree commit are "
                                        "recorded independently; no build receipt "
                                        "binds the binary to that source revision"}
    try:
        if host.is_file():
            identity["candidate_host_sha256"] = sha256_file(host)
    except OSError:
        pass
    for key, command in (
            ("candidate_commit", ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"]),
            ("candidate_worktree_dirty",
             ["git", "-C", str(REPO_ROOT), "status", "--porcelain"])):
        try:
            completed = process.run(command, timeout=10)
        except (OSError, TimeoutError):
            continue
        if completed.returncode != 0:
            continue
        text = (completed.stdout or "").strip()
        identity[key] = bool(text) if key.endswith("dirty") else text
    return identity


def _incomplete_document(function: str, host: Path, original: dict,
                         incomplete: dict, observation: dict | None,
                         observation_source: Path | None,
                         tier: str = "authentic-original",
                         emulated: dict | None = None) -> dict:
    identity = _build_identity(host)
    if emulated is not None:
        identity["emulated"] = emulated.get("identity")
    identity.update({
        "original_function": original["name"],
        "original_scope": original["scope"],
        "original_entry_rva": original["entry_rva"],
        "candidate_function": function,
    })
    return {
        "format": FORMAT, "function": function,
        "verdict": "incomplete", "execution": "not-run",
        "observed": "unobserved", "completeness": "incomplete",
        "failures": [], "uncompared_regions": [],
        "unaccounted_effects": [],
        "missing_observation": incomplete,
        "identity": identity, "original": original,
        "comparison": {},
        "normalised_roles": {},
        "evidence": {"tier": tier,
                     "source": (str(observation_source)
                                if observation_source else None)},
        "original_observation": observation,
        "emulated": emulated, "candidate": None,
    }


def evaluate(function: str, experiment: dict, host: Path,
             scratch: Path, *, observation: dict | None = None,
             observation_source: Path | None = None,
             observation_request: dict | None = None) -> dict:
    """Run the original and candidate experiments and return the differential.

    With an admitted authentic observation the observation is the original-side
    reference; otherwise the original is executed through the emulator.
    """
    if function not in experiments.REGISTRY:
        raise DifferentialError(f"unknown function {function!r}")
    if experiment.get("function") != function:
        raise DifferentialError(
            "the declared experiment function does not match the requested function")
    original = _authentic_scope(experiment) if observation is not None \
        else _original_scope(experiment)
    adapter = experiments.REGISTRY[function]
    if adapter.get("original") != original["name"]:
        raise DifferentialError(
            "the declared original function is incomparable with the "
            "candidate adapter")
    if adapter.get("scope") != original["scope"]:
        raise DifferentialError(
            "the admitted original semantic scope is not supported by the "
            "candidate adapter")
    emulated = None
    if observation is None:
        emulated = research.emulate(_emulation_request(experiment), timeout=300)
        if emulated.get("status") != "completed":
            raise DifferentialError(
                f"the original experiment did not complete: {emulated.get('status')}")
        result = emulated["result"]
        adapter_experiment = experiment
        evidence = {"tier": "emulated-original",
                    "emulation_scope": experiment.get("scope", "instruction_window")}
    else:
        if original["scope"] != "function":
            raise DifferentialError(
                "an authentic observation compares a whole-function invocation")
        adapter_experiment, result, incomplete = _authentic_original(
            experiment, observation)
        if incomplete is not None:
            return _incomplete_document(function, host, original, incomplete,
                                        observation, observation_source)
        evidence = {"tier": "authentic-original",
                    "source": (str(observation_source)
                               if observation_source else None),
                    "status": observation.get("status"),
                    "returned": observation.get("returned")}
    try:
        roles = adapter["roles"](adapter_experiment, result)
        protocol = adapter["protocol"](roles)
        observed, error = fc.run_host(host, protocol, scratch)
        failures = adapter["compare"](roles, observed, error)
    except experiments.MissingObservation as error:
        return _incomplete_document(
            function, host, original,
            {"reason": "the required observation region is missing",
             "role": error.role},
            observation, observation_source,
            tier=("emulated-original" if observation is None
                  else "authentic-original"),
            emulated=emulated)
    except experiments.ExperimentError as error:
        raise DifferentialError(str(error)) from None
    uncompared = roles.get("uncompared_regions") or []
    unaccounted = roles.get("unaccounted_effects") or []
    execution = "failed" if error is not None or observed is None else "completed"
    observed_state = ("unobserved" if execution == "failed"
                      else "agree" if not failures else "diverge")
    completeness = ("incomplete" if (uncompared or unaccounted)
                    else "complete")
    verdict = ("error" if execution == "failed"
               else "incomplete" if completeness == "incomplete"
               else "agree" if observed_state == "agree" else "differ")
    identity = _build_identity(host)
    identity.update({
        "original_executable_sha256": (
            (emulated.get("identity") or {}).get("executable_sha256")
            if emulated is not None else (
                (observation_request or {}).get("executable_sha256")
                or (observation.get("launch") or {}).get("executable_sha256"))),
        "original_function": original["name"],
        "original_scope": original["scope"],
        "original_entry_rva": original["entry_rva"],
        "emulation_window": [experiment.get("entry_rva"),
                             experiment.get("end_rva")],
        "candidate_function": function,
    })
    comparisons = {
        "regions": roles.get("compared_regions"),
        "accounting": roles.get("accounting"),
        "unaccounted_effects": unaccounted,
        "uncompared_regions": uncompared,
    }
    return {
        "format": FORMAT,
        "function": function,
        "verdict": verdict,
        "execution": execution,
        "observed": observed_state,
        "completeness": completeness,
        "failures": failures,
        "uncompared_regions": uncompared,
        "unaccounted_effects": unaccounted,
        "identity": identity,
        "original": original,
        "comparison": comparisons,
        "normalised_roles": {
            key: value if not isinstance(value, bytes) else value.hex()
            for key, value in roles.items()
            if key not in ("context_pre", "context_post", "pre", "post")},
        "evidence": evidence,
        "original_observation": observation,
        "emulated": emulated,
        "candidate": observed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one original-versus-candidate function differential.")
    parser.add_argument("--function", required=True, choices=FUNCTIONS)
    parser.add_argument("--experiment", required=True, type=Path)
    parser.add_argument("--host", type=Path, default=DEFAULT_HOST)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--observation", type=Path, default=None,
                        help="retained authentic acquisition directory")
    parser.add_argument("--invocation", type=int, default=None,
                        help="select one retained authentic invocation")
    arguments = parser.parse_args(argv)
    try:
        experiment = json.loads(arguments.experiment.read_text(encoding="utf-8"))
        destination = admit_output(arguments.out.expanduser().resolve())
        destination.mkdir(parents=True, exist_ok=True)
        observation = request = None
        source = None
        if arguments.observation is not None:
            source = arguments.observation.expanduser().resolve()
            observation, request = trace.admit_observation(
                source, invocation=arguments.invocation)
        document = evaluate(arguments.function, experiment,
                            arguments.host.expanduser().resolve(), destination,
                            observation=observation, observation_source=source,
                            observation_request=request)
    except (OSError, ValueError, DifferentialError, research.ResearchError,
            trace.TraceError) as exc:
        print(json.dumps({"format": FORMAT, "verdict": "error",
                          "detail": str(exc)}, indent=2, sort_keys=True))
        return 2
    (destination / "differential.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"format": FORMAT, "function": document["function"],
                      "verdict": document["verdict"],
                      "execution": document["execution"],
                      "observed": document["observed"],
                      "completeness": document["completeness"],
                      "failures": document["failures"],
                      "artifact": str(destination / "differential.json")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
