"""One original-versus-candidate function experiment through the shared host.

The experiment declares the original function identity, whole-function scope and
explicit inputs. An admitted authentic observation is the original reference; it
is normalized by the shared parser without changing candidate execution or
comparison. The one host-input serializer, observation parser and effect
comparator live in validation/function_compare.py; this tool admits the original,
executes the candidate, invokes the comparator and retains the result. This is a
development diagnostic, not qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from renderer.engine import function_experiments as experiments
from tools import candidate as artifacts, trace
from tools.evidence import admit_output, sha256_file
from validation import function_compare as fc

FORMAT = "eu4-function-differential/v2"
FUNCTIONS = experiments.FUNCTIONS
DEFAULT_HOST = Path(".build/arm64/eu4-function-host")
REPO_ROOT = Path(__file__).resolve().parent.parent


class DifferentialError(RuntimeError):
    """The experiment or one of its executions is not comparable."""


def _original_scope(experiment: dict, observation: dict) -> dict:
    """Resolve and verify the declared original identity and comparison scope."""
    original = experiment.get("original")
    if (not isinstance(original, dict) or not isinstance(original.get("name"), str)
            or original.get("scope") not in ("instruction_window", "function")):
        raise DifferentialError(
            "the experiment must declare original.name and original.scope")
    entry_text = experiment.get("entry_rva")
    if not isinstance(entry_text, str):
        raise DifferentialError("the experiment must declare entry_rva")
    entry = int(entry_text, 16)
    if original["scope"] != "function":
        raise DifferentialError(
            "an authentic observation compares a whole-function invocation")
    if not isinstance(observation, dict):
        raise DifferentialError("an admitted authentic original observation is required")
    if observation.get("status") in ("observed", "captured"):
        frame = observation.get("function") or {}
        # The LLDB frame symbol omits the Mach-O leading underscore.
        shown = frame.get("frame") if isinstance(frame.get("frame"), str) else frame.get("symbol_name")
        if (not isinstance(shown, str)
                or shown.lstrip("_") != original["name"].lstrip("_")):
            raise DifferentialError(
                "the observed frame is not the declared original function")
        if (not isinstance(frame.get("entry_rva"), str)
                or entry != int(frame["entry_rva"], 16)):
            raise DifferentialError(
                "the observation does not describe the declared entry")
        if observation.get("returned") is not True:
            raise DifferentialError(
                "the authentic observation has no verified return boundary")
    return {"name": original["name"], "scope": original["scope"],
            "entry_rva": f"0x{entry:x}", "authentic": True}

def _authentic_original(experiment: dict, observation: dict) -> tuple:
    """Translate an admitted authentic observation into the shared result shape.

    Returns (result, declared_addresses, incomplete). The observation's entry
    registers and entry-pinned memory are the original authority; a missing
    register or memory effect yields an incomplete classification instead of a
    substituted default.
    """
    status = observation.get("status")
    if status not in ("observed", "captured"):
        return None, None, {"status": status,
                            "detail": observation.get("detail"),
                            "reason": "the admitted authentic observation is incomplete"}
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
    missing_memory = [name for name in entry_mem if name not in exit_mem]
    if missing_memory:
        return None, None, {
            "reason": "the observation is missing a required memory effect",
            "missing_memory_roles": missing_memory}
    try:
        result = {
            "regions": [{"address": hex(record["address"]),
                         "pre": record["bytes"],
                         "post": exit_mem[name]["bytes"]}
                        for name, record in entry_mem.items()],
            "initial_registers": {name.upper(): hex(value)
                                  for name, value in entry_regs.items()},
            "registers": {name.upper(): hex(value)
                          for name, value in exit_regs.items()},
        }
        declared = [record["address"] for record in entry_mem.values()]
        declared += [int(record["address"], 16)
                     for record in experiment.get("regions", [])]
        declared = sorted(set(declared))
    except (KeyError, TypeError, AttributeError, ValueError):
        raise DifferentialError(
            "the authentic observation's register or memory effect is malformed") from None
    return result, declared, None


def _build_identity(host: Path) -> dict:
    identity = {"candidate_host": str(host), "candidate_host_sha256": None}
    try:
        if host.is_file():
            identity["candidate_host_sha256"] = sha256_file(host)
    except OSError:
        pass
    identity.update(artifacts.source(str(REPO_ROOT)))
    return identity


def _envelope(function: str, identity: dict, original: dict, evidence: dict,
              observation: dict | None) -> dict:
    """The one result contract; callers fill the fields execution establishes."""
    return {
        "diagnostic": True, "format": FORMAT, "function": function,
        "verdict": "error", "execution": "failed",
        "observed": "unobserved", "completeness": "incomplete",
        "failures": [], "uncompared_regions": [],
        "unaccounted_effects": [],
        "identity": identity, "original": original, "comparison": {},
        "normalised_roles": {}, "unobservable": [],
        "evidence": evidence,
        "original_observation": observation, "candidate": None,
    }


def _incomplete_document(identity: dict, function: str, original: dict,
                         incomplete: dict, evidence: dict,
                         observation: dict | None) -> dict:
    """The one explicit incomplete result; no unobserved value is substituted."""
    result = _envelope(function, identity, original, evidence, observation)
    result.update(verdict="incomplete", execution="not-run",
                  missing_observation=incomplete)
    return result


def evaluate(function: str, experiment: dict, host: Path,
             scratch: Path, *, observation: dict | None = None,
             observation_source: Path | None = None,
             observation_request: dict | None = None,
             acquisition: dict | None = None) -> dict:
    """Run the original and candidate experiments and return the differential."""
    if function not in experiments.REGISTRY:
        raise DifferentialError(f"unknown function {function!r}")
    if experiment.get("function") != function:
        raise DifferentialError(
            "the declared experiment function does not match the requested function")
    original = _original_scope(experiment, observation)
    adapter = experiments.REGISTRY[function]
    if adapter.get("original") != original["name"]:
        raise DifferentialError(
            "the declared original function is incomparable with the candidate adapter")
    if adapter.get("scope") != original["scope"]:
        raise DifferentialError(
            "the admitted original semantic scope is not supported by the "
            "candidate adapter")

    if observation is None:
        raise DifferentialError("an admitted authentic original observation is required")
    result, declared, incomplete = _authentic_original(experiment, observation)
    executable_sha256 = (
        (observation_request or {}).get("executable_sha256")
        or (observation.get("launch") or {}).get("executable_sha256"))
    tier = observation.get("evidence_tier")
    if not isinstance(tier, str) or not tier:
        raise DifferentialError("the admitted observation has no evidence tier")
    evidence = {"tier": tier,
                "source": (str(observation_source) if observation_source else None),
                "status": observation.get("status"),
                "returned": observation.get("returned")}

    identity = _build_identity(host)
    identity.update({
        "candidate_function": function,
        "original_executable_sha256": executable_sha256,
        "original_function": original["name"],
        "original_scope": original["scope"],
        "original_entry_rva": original["entry_rva"],
    })
    if incomplete is None and acquisition is not None and (
            acquisition.get("ok") is not True
            or acquisition.get("scientific", {}).get("status") not in ("observed", "captured")):
        incomplete = {
            "status": acquisition.get("scientific", {}).get("status"),
            "reason": "the admitted acquisition is incomplete or failed",
            "problems": list(acquisition.get("scientific", {}).get("problems") or []),
        }
    if incomplete is not None:
        return _incomplete_document(identity, function, original, incomplete,
                                    evidence, observation)

    try:
        original_state = fc.original_observation(result, declared)
    except (fc.ObservationError, experiments.ExperimentError, ValueError) as error:
        raise DifferentialError(str(error)) from None
    try:
        spec = adapter["observe"](original_state)
        protocol = fc.protocol_text(spec)
    except experiments.MissingObservation as error:
        return _incomplete_document(
            identity, function, original,
            {"reason": "the required observation region is missing",
             "role": error.role}, evidence, observation)
    except fc.ObservationError as error:
        return _incomplete_document(
            identity, function, original,
            {"reason": "the observation is missing a required memory role",
             "detail": str(error)}, evidence, observation)
    except (experiments.ExperimentError, ValueError) as error:
        raise DifferentialError(str(error)) from None
    observed, error = fc.run_host(host, protocol, scratch)
    try:
        failures = fc.compare_observation(spec, observed, error)
    except fc.ObservationError as exc:
        observed, error, failures = None, str(exc), [str(exc)]
    compared = {entry["region"] for entry in spec.get("compared", ())}
    uncompared = sorted(hex(address) for address in original_state["declared"]
                        if address not in compared)
    unaccounted = spec.get("unaccounted_effects") or []
    execution = "failed" if error is not None or observed is None else "completed"
    observed_state = ("unobserved" if execution == "failed"
                      else "agree" if not failures else "diverge")
    completeness = ("incomplete" if (uncompared or unaccounted)
                    else "complete")
    verdict = ("error" if execution == "failed"
               else "incomplete" if completeness == "incomplete"
               else "agree" if observed_state == "agree" else "differ")
    comparisons = {
        "regions": sorted(hex(entry["region"])
                          for entry in spec.get("compared", ())),
        "accounting": fc.accounting(spec, uncompared),
    }
    result = _envelope(function, identity, original, evidence, observation)
    result.update(
        verdict=verdict, execution=execution, observed=observed_state,
        completeness=completeness, failures=failures,
        uncompared_regions=uncompared, unaccounted_effects=unaccounted,
        comparison=comparisons, normalised_roles=spec["host"],
        unobservable=spec.get("unobservable", ()), candidate=observed)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run one original-versus-candidate function differential.")
    parser.add_argument("--function", required=True, choices=FUNCTIONS)
    parser.add_argument("--experiment", required=True, type=Path)
    parser.add_argument("--host", type=Path, default=DEFAULT_HOST)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--observation", type=Path, required=True,
                        help="retained authentic acquisition directory")
    parser.add_argument("--invocation", type=int, default=None,
                        help="select one retained authentic invocation")
    arguments = parser.parse_args(argv)
    try:
        experiment = json.loads(arguments.experiment.read_text(encoding="utf-8"))
        destination = admit_output(arguments.out.expanduser().resolve())
        destination.mkdir(parents=True, exist_ok=True)
        source = arguments.observation.expanduser().resolve()
        try:
            report = trace.acquisition_report(source, selected=arguments.invocation)
        except trace.TraceError as error:
            raise DifferentialError(str(error)) from None
        if report.get("mode") != "gl":
            raise DifferentialError(
                "the observation must be an admitted original GL acquisition")
        if report["operational"].get("ok") is not True:
            raise DifferentialError(
                "the observation acquisition failed operational admission: "
                + "; ".join(report["operational"].get("problems") or ()))
        observation = report.get("admitted")
        if observation is None:
            raise DifferentialError(
                "the observation acquisition was not admitted: "
                + "; ".join(report["scientific"].get("problems") or ()))
        document = evaluate(arguments.function, experiment,
                            arguments.host.expanduser().resolve(), destination,
                            observation=observation, observation_source=source,
                            observation_request=report.get("request"),
                            acquisition=report)
    except (OSError, ValueError, DifferentialError, trace.TraceError) as exc:
        print(json.dumps({"format": FORMAT, "verdict": "error",
                          "detail": str(exc)}, indent=2, sort_keys=True))
        return 2
    (destination / "differential.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"diagnostic": True,
                      "format": FORMAT, "function": document["function"],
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
