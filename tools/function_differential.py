"""One original-versus-candidate function experiment through the shared host.

The experiment declares the original function identity and scope, the emulation
window and explicit inputs. An admitted authentic observation is the primary
original reference; the supplementary emulated-original result is used only when
none is supplied. Both are normalized by the shared parser, so acquisition never
changes candidate execution or comparison. The one host-input serializer,
observation parser and effect comparator live in validation/function_compare.py;
this tool admits the original, executes the candidate, invokes the comparator and
retains the result. This is a development diagnostic, not qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from renderer.engine import function_experiments as experiments
from tools import candidate as artifacts, research, trace
from tools.evidence import EvidenceError, admit_output, sha256_file
from validation import function_compare as fc

FORMAT = "eu4-function-differential/v2"
FUNCTIONS = experiments.FUNCTIONS
DEFAULT_HOST = Path(".build/arm64/eu4-function-host")
REPO_ROOT = Path(__file__).resolve().parent.parent


class DifferentialError(RuntimeError):
    """The experiment or one of its executions is not comparable."""


class DifferentialUnavailable(DifferentialError):
    """A required original or candidate execution prerequisite is unavailable."""

    def __init__(self, status: str, detail: str):
        super().__init__(detail)
        self.status = status


def _observed_identity_matches(observation: dict, name: str,
                               mismatch: str = "the observed frame is not the declared original function") -> bool:
    frame = observation.get("function") or {}
    try:
        shown = trace.observed_function_identity(frame)
        return trace.same_function_identity(
            shown, name, rva=frame.get("entry_rva"))
    except trace.TracePrerequisiteError as error:
        raise DifferentialUnavailable(
            "unavailable", f"{mismatch}: {error}") from None


def _original_scope(experiment: dict, observation: dict | None = None) -> dict:
    """Resolve and verify the declared original identity and comparison scope.

    An admitted authentic observation identifies its own invoked function and is
    therefore primary; only the supplementary emulated path consults the static
    Ghidra project, and does so inside the same invocation as emulation.
    """
    original = experiment.get("original")
    if (not isinstance(original, dict) or not isinstance(original.get("name"), str)
            or original.get("scope") not in ("instruction_window", "function")):
        raise DifferentialError(
            "the experiment must declare original.name and original.scope")
    entry_text = experiment.get("entry_rva")
    if not isinstance(entry_text, str):
        raise DifferentialError("the experiment must declare entry_rva")
    entry = int(entry_text, 16)
    if observation is not None:
        if original["scope"] != "function":
            raise DifferentialError(
                "an authentic observation compares a whole-function invocation")
        if observation.get("status") in ("observed", "captured"):
            frame = observation.get("function") or {}
            if (not isinstance(frame.get("entry_rva"), str)
                    or entry != int(frame["entry_rva"], 16)):
                raise DifferentialError(
                    "the observation does not describe the declared entry")
            if not _observed_identity_matches(observation, original["name"]):
                raise DifferentialError(
                    "the observed frame is not the declared original function")
            if observation.get("returned") is not True:
                raise DifferentialError(
                    "the authentic observation has no verified return boundary")
        # The authentic reference is the observed invocation: its symbol, RVA
        # and verified return boundary, not an emulation instruction window.
        return {"name": original["name"], "scope": original["scope"],
                "entry_rva": f"0x{entry:x}", "end_rva": None,
                "emulation_scope": None, "body": [], "authentic": True}
    end_text = experiment.get("end_rva")
    if not isinstance(end_text, str):
        raise DifferentialError("the experiment must declare end_rva")
    end = int(end_text, 16)
    if end <= entry:
        raise DifferentialError("the experiment window is empty")
    emulation_scope = experiment.get("scope", "instruction_window")
    if original["scope"] == "function":
        if emulation_scope != "function_invocation":
            raise DifferentialError(
                "whole-function comparison requires the function_invocation "
                "emulation scope")
    elif emulation_scope != "instruction_window":
        raise DifferentialError(
            "an instruction-window comparison cannot use the function_invocation "
            "emulation scope")
    return {"name": original["name"], "scope": original["scope"],
            "entry_rva": f"0x{entry:x}", "end_rva": f"0x{end:x}",
            "emulation_scope": emulation_scope, "body": [], "authentic": False}


def _authentic_reference(authentic: tuple[Path, dict] | None) -> dict | None:
    """Derive the authentic reference from one retained report and path."""
    if authentic is None:
        return None
    try:
        source, report = authentic
    except (TypeError, ValueError):
        raise DifferentialError("the authentic reference requires one report and path") from None
    source = Path(source).expanduser().resolve()
    if not isinstance(report, dict):
        raise DifferentialError("the authentic acquisition report is not an object")
    if report.get("mode") != "gl":
        raise DifferentialError(
            "the observation must be an admitted original GL acquisition")
    operational = report.get("operational")
    if not isinstance(operational, dict) or operational.get("ok") is not True:
        problems = operational.get("problems") if isinstance(operational, dict) else ()
        detail = ("the observation acquisition failed operational admission: "
                  + "; ".join(str(problem) for problem in (problems or ())))
        if trace.identity_prerequisite_problem(problems) is not None:
            raise DifferentialUnavailable("unavailable", detail)
        raise DifferentialError(detail)
    observation = report.get("admitted")
    if observation is None:
        raise DifferentialError(
            "the observation acquisition was not admitted: "
            + "; ".join(report.get("scientific", {}).get("problems") or ()))
    if report.get("acquisition") != str(source):
        raise DifferentialError(
            "the authentic acquisition report does not describe the supplied path")
    tier = observation.get("evidence_tier")
    if not isinstance(tier, str) or not tier:
        raise DifferentialError("the admitted observation has no evidence tier")
    return {"source": source, "report": report, "observation": observation,
            "request": report.get("request"), "tier": tier}
def _emulated_original(experiment: dict, original: dict
                       ) -> tuple[dict, list, dict]:
    """Acquire the supplementary emulated-original observation."""
    request = {key: experiment[key] for key in research.EMULATION_KEYS
               if key in experiment}
    emulated = research.emulate(request, timeout=300)
    if emulated.get("status") != "completed":
        detail = emulated.get("detail")
        message = (f"the original experiment did not complete: {emulated.get('status')}"
                   + (f": {detail}" if detail else ""))
        if emulated.get("status") in ("unavailable", "identity_mismatch", "timeout"):
            raise DifferentialUnavailable(emulated["status"], message)
        raise DifferentialError(message)
    result = emulated["result"]
    try:
        original["body"] = result["function"]["body"]
    except (KeyError, TypeError):
        raise DifferentialError("the admitted emulation result has no function witness") from None
    declared = [record["address"] for record in experiment.get("regions", [])]
    return result, declared, emulated
def _authentic_original(experiment: dict, observation: dict) -> tuple:
    """Translate an admitted authentic observation into the shared result shape.

    Returns (result, declared_addresses, incomplete). The observation's entry
    registers and entry-pinned memory are the original authority; a missing
    register or memory effect yields an incomplete classification instead of a
    substituted default.
    """
    def incomplete(reason: str, **fields) -> tuple:
        return None, None, {"reason": reason, **fields}, []

    status = observation.get("status")
    if status not in ("observed", "captured"):
        return incomplete("the admitted authentic observation is incomplete",
                          status=status, detail=observation.get("detail"))
    registers = observation.get("registers") or {}
    entry_regs = registers.get("entry") or {}
    exit_regs = registers.get("exit") or {}
    memory = observation.get("memory") or {}
    entry_mem = memory.get("entry") or {}
    exit_mem = memory.get("exit") or {}
    if not entry_regs or not exit_regs or not entry_mem:
        return incomplete("the observation has no complete register or memory effect")
    adapter = experiments.REGISTRY[experiment["function"]]
    observed = {name.upper() for name in entry_regs}
    observed_exit = {name.upper() for name in exit_regs}
    missing_entry = [name for name in adapter.get("entry_registers", ())
                     if name not in observed]
    missing_exit = [name for name in adapter.get("exit_registers", ())
                    if name not in observed_exit]
    if missing_entry or missing_exit:
        return incomplete("the observation is missing required registers",
                          missing_entry_registers=missing_entry,
                          missing_exit_registers=missing_exit)
    missing_memory = [name for name in entry_mem if name not in exit_mem]
    if missing_memory:
        return incomplete("the observation is missing a required memory effect",
                          missing_memory_roles=missing_memory)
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
        unaccounted = []
        for name in sorted(set(exit_mem) - set(entry_mem)):
            record = exit_mem[name]
            if not isinstance(record, dict):
                raise DifferentialError(
                    f"the exit-only memory observation {name!r} is malformed")
            entry = {"name": name,
                     "reason": "exit-only memory observation is not compared"}
            address = record.get("address")
            if isinstance(address, int) and not isinstance(address, bool):
                entry["address"] = hex(address)
            payload = record.get("bytes")
            if isinstance(payload, str):
                try:
                    entry["length"] = len(bytes.fromhex(payload))
                except ValueError:
                    raise DifferentialError(
                        f"the exit-only memory observation {name!r} is malformed") from None
            elif payload is not None:
                raise DifferentialError(
                    f"the exit-only memory observation {name!r} is malformed")
            unaccounted.append(entry)
    except (KeyError, TypeError, AttributeError):
        raise DifferentialError(
            "the authentic observation's register or memory effect is malformed") from None
    return result, declared, None, unaccounted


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
              observation: dict | None, emulated: dict | None) -> dict:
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
        "original_observation": observation,
        "emulated": emulated, "candidate": None,
    }


def _incomplete_document(identity: dict, function: str, original: dict,
                         incomplete: dict, evidence: dict,
                         observation: dict | None,
                         emulated: dict | None = None) -> dict:
    """The one explicit incomplete result; no unobserved value is substituted."""
    result = _envelope(function, identity, original, evidence, observation,
                       emulated)
    result.update(verdict="incomplete", execution="not-run",
                  missing_observation=incomplete)
    return result


def evaluate(function: str, experiment: dict, host: Path,
             scratch: Path, *, authentic: tuple[Path, dict] | None = None) -> dict:
    """Run the original and candidate experiments and return the differential."""
    if function not in experiments.REGISTRY:
        raise DifferentialError(f"unknown function {function!r}")
    if experiment.get("function") != function:
        raise DifferentialError(
            "the declared experiment function does not match the requested function")
    authentic_data = _authentic_reference(authentic)
    observation = authentic_data["observation"] if authentic_data else None
    original = _original_scope(experiment, observation)
    adapter = experiments.REGISTRY[function]
    complete_observation = (observation is not None
                            and observation.get("status") in ("observed", "captured"))
    if complete_observation:
        adapter_original = adapter.get("original", "")
        if not _observed_identity_matches(
                observation, adapter_original,
                "the admitted original function is incomparable with the candidate adapter"):
            raise DifferentialError(
                "the admitted original function is incomparable with the candidate adapter")
    elif adapter.get("original") != original["name"]:
        raise DifferentialError(
            "the declared original function is incomparable with the candidate adapter")
    if adapter.get("scope") != original["scope"]:
        raise DifferentialError(
            "the admitted original semantic scope is not supported by the "
            "candidate adapter")

    emulated = None
    incomplete = None
    authentic_unaccounted = []
    if authentic_data is None:
        result, declared, emulated = _emulated_original(experiment, original)
        evidence = {"tier": "emulated-original",
                    "emulation_scope": experiment.get("scope", "instruction_window")}
        executable_sha256 = (emulated.get("identity") or {}).get("executable_sha256")
    else:
        result, declared, incomplete, authentic_unaccounted = _authentic_original(
            experiment, observation)
        executable_sha256 = (
            (authentic_data["request"] or {}).get("executable_sha256")
            or (observation.get("launch") or {}).get("executable_sha256"))
        evidence = {"tier": authentic_data["tier"],
                    "source": str(authentic_data["source"]),
                    "status": observation.get("status"),
                    "returned": observation.get("returned")}

    identity = _build_identity(host)
    if emulated is not None:
        identity["emulated"] = emulated.get("identity")
    identity.update({
        "candidate_function": function,
        "original_executable_sha256": executable_sha256,
        "original_function": original["name"],
        "original_scope": original["scope"],
        "original_entry_rva": original["entry_rva"],
        "emulation_window": [experiment.get("entry_rva"),
                             experiment.get("end_rva")],
    })
    report = authentic_data["report"] if authentic_data else None
    if incomplete is None and report is not None and (
            report.get("ok") is not True
            or report.get("scientific", {}).get("status") not in ("observed", "captured")):
        science = report.get("scientific", {})
        incomplete = {
            "status": science.get("status"),
            "reason": "the admitted acquisition is incomplete or failed",
            "problems": list(science.get("problems") or []),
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
             "role": error.role}, evidence, observation, emulated)
    except fc.ObservationError as error:
        return _incomplete_document(
            identity, function, original,
            {"reason": "the observation is missing a required memory role",
             "detail": str(error)}, evidence, observation, emulated)
    except (experiments.ExperimentError, ValueError) as error:
        raise DifferentialError(str(error)) from None
    try:
        observed, error = fc.run_host(host, protocol, scratch)
        failures = fc.compare_observation(spec, observed, error)
    except fc.HostUnavailable as exc:
        raise DifferentialUnavailable("unavailable", str(exc)) from None
    except fc.ObservationError as exc:
        raise DifferentialUnavailable(
            "unavailable", f"host observation is malformed: {exc}") from None
    compared = {entry["region"] for entry in spec.get("compared", ())}
    uncompared = sorted(hex(address) for address in original_state["declared"]
                        if address not in compared)
    unaccounted = list(authentic_unaccounted) + list(
        spec.get("unaccounted_effects") or [])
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
    result = _envelope(function, identity, original, evidence, observation,
                       emulated)
    result.update(
        verdict=verdict, execution=execution, observed=observed_state,
        completeness=completeness, failures=failures,
        uncompared_regions=uncompared, unaccounted_effects=unaccounted,
        comparison=comparisons, normalised_roles=spec["host"],
        unobservable=spec.get("unobservable", ()), candidate=observed)
    return result


def main(argv: list[str] | None = None) -> int:
    def emit(document: dict, code: int) -> int:
        print(json.dumps({"format": FORMAT, **document}, indent=2, sort_keys=True))
        return code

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
        if arguments.invocation is not None and arguments.observation is None:
            raise DifferentialError("--invocation requires --observation")
        try:
            experiment = json.loads(arguments.experiment.read_text(encoding="utf-8"))
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError, ValueError) as exc:
            raise DifferentialError(str(exc)) from exc
        except OSError as exc:
            raise DifferentialUnavailable(
                "unavailable", f"the experiment input is unavailable: {exc}") from exc
        destination = admit_output(arguments.out.expanduser().resolve())
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise DifferentialUnavailable(
                "unavailable", f"the output destination is unavailable: {exc}") from exc
        authentic = None
        if arguments.observation is not None:
            source = arguments.observation.expanduser().resolve()
            try:
                report = trace.acquisition_report(source, selected=arguments.invocation)
            except trace.TracePrerequisiteError as error:
                raise DifferentialUnavailable("unavailable", str(error)) from None
            except trace.TraceError as error:
                raise DifferentialError(str(error)) from None
            authentic = (source, report)
        document = evaluate(arguments.function, experiment,
                            arguments.host.expanduser().resolve(), destination,
                            authentic=authentic)
    except DifferentialUnavailable as exc:
        return emit({"status": exc.status, "detail": str(exc)}, 1)
    except (EvidenceError, ValueError, DifferentialError, research.ResearchError,
            trace.TraceError) as exc:
        return emit({"verdict": "error", "detail": str(exc)}, 2)
    except OSError as exc:
        return emit({"status": "unavailable", "detail": str(exc)}, 1)
    (destination / "differential.json").write_text(
        json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {"diagnostic": True, "format": FORMAT,
               "artifact": str(destination / "differential.json")}
    summary.update({key: document[key] for key in
                    ("function", "verdict", "execution", "observed",
                     "completeness", "failures")})
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
