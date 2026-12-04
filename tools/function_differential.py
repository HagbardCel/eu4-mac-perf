"""One original-versus-candidate function experiment through the shared host.

The operator supplies one experiment: a declared function, instruction window,
initial registers and explicit memory regions. The original instruction window
is executed through the emulated-original adapter; the reconstructed function is
executed through the existing trusted function host with a function-specific
typed scenario. Pointer roles are normalised; register and memory effects are
compared; the result is retained as a candidate development diagnostic.

This is not independent qualification. The trusted generic host consumes the
candidate-owned typed adapter in renderer/engine/function_adapters.cpp read-only;
the comparison constants remain in the trusted validator. A new function adds
its execution adapter there and its role mapping here, not a new harness.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from tools import research
from tools.evidence import admit_output
from validation import function_compare as fc

FORMAT = "eu4-function-differential/v1"
FUNCTIONS = ("gfx_set_constant_buffer", "gfx_force_wireframe")
DEFAULT_HOST = Path(".build/arm64/eu4-function-host")


class DifferentialError(RuntimeError):
    """The experiment or one of its executions is not comparable."""


def _register(experiment: dict, name: str) -> int:
    value = experiment.get("registers", {}).get(name, 0)
    if isinstance(value, bool):
        raise DifferentialError(f"register {name} is not an integer")
    return int(value, 0) if isinstance(value, str) else int(value)


def _region_at(experiment: dict, address: int, size: int) -> dict:
    for region in experiment.get("regions", []):
        start = int(region["address"], 16)
        end = start + (region.get("size", len(region.get("bytes", "")) // 2))
        if start <= address and address + size <= end:
            return region
    raise DifferentialError(f"no declared region contains {address:#x}+{size}")


def _region_bytes(region: dict) -> bytes:
    if "bytes" in region:
        return bytes.fromhex(region["bytes"])
    return bytes([region.get("fill", 0)]) * region["size"]


def _set_constant_roles(experiment: dict, result: dict) -> dict:
    regions = experiment["regions"]
    returned = result["regions"]
    handle_address = _register(experiment, "RDI")
    buffer_address = _register(experiment, "RSI")
    handle = _region_at(experiment, handle_address, 8)
    handle_result = returned[regions.index(handle)]
    handle_bytes = bytes.fromhex(handle_result["pre"])
    context_address = int.from_bytes(handle_bytes[:8], "little")
    context = _region_at(experiment, context_address, fc.CONTEXT_SIZE)
    context_result = returned[regions.index(context)]
    buffer = _region_at(experiment, buffer_address, 4)
    buffer_result = returned[regions.index(buffer)]
    buffer_pre = bytes.fromhex(buffer_result["pre"])
    return {
        "slot": _register(experiment, "RCX") & 0xFFFFFFFF,
        "selector": _register(experiment, "R9") & 0xFFFFFFFF,
        "buffer_first_dword": int.from_bytes(buffer_pre[:4], "little"),
        "context_address": context_address,
        "buffer_address": buffer_address,
        "context_pre": bytes.fromhex(context_result["pre"]),
        "context_post": bytes.fromhex(context_result["post"]),
        "rax": int(result["registers"]["RAX"], 16),
        "rbp": int(result["registers"]["RBP"], 16),
        "rbp_initial": int(result["initial_registers"]["RBP"], 16),
    }


def _force_wireframe_roles(experiment: dict, result: dict) -> dict:
    regions = experiment["regions"]
    returned = result["regions"]
    object_address = _register(experiment, "RDI")
    value = _register(experiment, "RSI") & 0xFF
    region = _region_at(experiment, object_address, 1)
    observed = returned[regions.index(region)]
    return {
        "value": value,
        "size": observed["size"],
        "pre": bytes.fromhex(observed["pre"]),
        "post": bytes.fromhex(observed["post"]),
        "rax": int(result["registers"]["RAX"], 16),
        "rbp": int(result["registers"]["RBP"], 16),
        "rbp_initial": int(result["initial_registers"]["RBP"], 16),
    }


def _compare_set_constant(roles: dict, observed: dict | None,
                          error: str | None) -> list[str]:
    failures: list[str] = []
    if error is not None:
        return [error]
    if observed is None:
        return ["no candidate observation"]
    if observed.get("context_size") != fc.CONTEXT_SIZE:
        failures.append("the candidate context size is not 0x130")
    if observed.get("returned_context") is not True:
        failures.append("the candidate did not return the context")
    if observed.get("stored_buffer") != "argument":
        failures.append("the candidate did not store the buffer argument")
    if observed.get("handle_preserved") is not True:
        failures.append("the candidate modified the input handle")
    if observed.get("buffer_preserved") is not True:
        failures.append("the candidate modified the input buffer")
    try:
        pre = bytes.fromhex(observed["pre"])
        post = bytes.fromhex(observed["post"])
    except (KeyError, TypeError, ValueError):
        return failures + ["the candidate payloads are not valid hex"]
    if pre != roles["context_pre"][:fc.CONTEXT_SIZE]:
        failures.append("the candidate did not start from the experiment context pre-state")
    pointer = fc.BUFFER_BASE + roles["slot"] * fc.SLOT_STRIDE
    for offset in range(fc.COMMON_START, fc.COMMON_END):
        if pointer <= offset < pointer + 8:
            continue
        if post[offset] != roles["context_post"][offset]:
            failures.append(
                f"the candidate context differs at {offset:#x} "
                f"({post[offset]:#04x} vs {roles['context_post'][offset]:#04x})")
            break
    stored = int.from_bytes(roles["context_post"][pointer:pointer + 8], "little")
    if stored != roles["buffer_address"]:
        failures.append(
            f"the original stored {stored:#x}, not the buffer region "
            f"{roles['buffer_address']:#x}")
    if roles["rax"] != roles["context_address"]:
        failures.append("the original did not leave the context base in RAX")
    if roles["rbp"] != roles["rbp_initial"]:
        failures.append("the original did not preserve RBP")
    return failures


def _compare_force_wireframe(roles: dict, observed: dict | None,
                             error: str | None) -> list[str]:
    failures: list[str] = []
    if error is not None:
        return [error]
    if observed is None:
        return ["no candidate observation"]
    if observed.get("function") != "gfx_force_wireframe":
        return ["the candidate observation is for a different function"]
    if observed.get("object_size") != roles["size"]:
        failures.append("the candidate object extent differs")
    if observed.get("value") != roles["value"]:
        failures.append("the candidate value differs")
    try:
        pre = bytes.fromhex(observed["pre"])
        post = bytes.fromhex(observed["post"])
    except (KeyError, TypeError, ValueError):
        return failures + ["the candidate payloads are not valid hex"]
    if pre != roles["pre"]:
        failures.append("the candidate did not start from the experiment pre-state")
    if post != roles["post"]:
        failures.append("the candidate object post-state differs from the original")
    if roles["rbp"] != roles["rbp_initial"]:
        failures.append("the original did not preserve RBP")
    return failures


def evaluate(function: str, experiment: dict, host: Path,
             scratch: Path) -> dict:
    """Run the original and candidate experiments and return the differential."""
    if function not in FUNCTIONS:
        raise DifferentialError(f"unknown function {function!r}")
    emulated = research.emulate(experiment, timeout=300)
    if emulated.get("status") != "completed":
        raise DifferentialError(
            f"the original experiment did not complete: {emulated.get('status')}")
    result = emulated["result"]
    if function == "gfx_set_constant_buffer":
        roles = _set_constant_roles(experiment, result)
        scenario = {"slot": roles["slot"], "r9d": roles["selector"],
                    "buffer_first_dword": roles["buffer_first_dword"]}
        protocol = fc.scenario_protocol(
            scenario, roles["context_pre"][:fc.CONTEXT_SIZE])
        observed, error = fc.run_host(host, protocol, scratch)
        failures = _compare_set_constant(roles, observed, error)
    else:
        roles = _force_wireframe_roles(experiment, result)
        if roles["pre"] != fc._wireframe_pattern(roles["size"]):
            raise DifferentialError(
                "the experiment pre-state is not the candidate object pattern")
        observed, error = fc.run_host(
            host, fc.force_wireframe_protocol(roles["value"], roles["size"]),
            scratch)
        failures = _compare_force_wireframe(roles, observed, error)
    return {
        "format": FORMAT,
        "function": function,
        "verdict": "agree" if not failures else "differ",
        "failures": failures,
        "normalised_roles": {
            key: value if not isinstance(value, bytes) else value.hex()
            for key, value in roles.items()},
        "original": emulated,
        "candidate": observed,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one original-versus-candidate function differential.")
    parser.add_argument("--function", required=True, choices=FUNCTIONS)
    parser.add_argument("--experiment", required=True, type=Path)
    parser.add_argument("--host", type=Path, default=DEFAULT_HOST)
    parser.add_argument("--out", required=True, type=Path)
    arguments = parser.parse_args(argv)
    try:
        experiment = json.loads(arguments.experiment.read_text(encoding="utf-8"))
        destination = admit_output(arguments.out.expanduser().resolve())
        destination.mkdir(parents=True, exist_ok=True)
        document = evaluate(arguments.function, experiment,
                            arguments.host.expanduser().resolve(), destination)
    except (OSError, ValueError, DifferentialError, research.ResearchError) as exc:
        print(json.dumps({"format": FORMAT, "verdict": "error",
                          "detail": str(exc)}, indent=2, sort_keys=True))
        return 2
    (destination / "differential.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"format": FORMAT, "function": document["function"],
                      "verdict": document["verdict"],
                      "failures": document["failures"]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
