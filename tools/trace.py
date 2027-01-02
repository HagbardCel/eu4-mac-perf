"""Bounded native observation of one function through LLDB.

Operator-authorized live tool. One invocation of a declared function is recorded
against the admitted executable and retained as one acquisition under the
external research destination; the diagnostic comparison admits only those
acquisitions. With ``gl-live`` the admitted reconstructed library snapshot is
executed and the observation is taken at the declared replacement, with the
patched original entry independently resolved to that address. This is candidate
evidence, never qualification.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys

from tools import candidate as artifacts, capture
from tools import live_session
from tools import original_process
from tools.evidence import (EvidenceError, admitted_output_file,
                            root as evidence_root, sha256_bytes, sha256_file)

TARGET = original_process.TARGET
SCRIPT = Path(__file__).resolve().parent / "trace/function_trace.py"
DEFAULT_REGISTERS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbp",
                     "rsp", "rip")
MODES = ("gl", "gl-live", "metal-live")
FAILED_OUTCOMES = ("failed", "timed_out", "interrupted", "launch_failed", "crashed")
CANDIDATE_ROLES = {"gl-live": "gl", "metal-live": "metal"}
MAX_REGISTERS = 32
MAX_SELECTORS = 32
MAX_INVOCATION = 1000000
MAX_COUNT = 64
DESTROY_VERTEX_BUFFER_ENTRY = "0x15ebd4c"
SELECTOR_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,63}")
REGISTER_NAME = re.compile(r"[a-z][a-z0-9]{0,15}")
SYMBOL_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_.$]{0,255}")


class TraceError(RuntimeError):
    """The live request is invalid or a prerequisite is missing."""


class TracePrerequisiteError(TraceError):
    """A required identity-resolution prerequisite is unavailable or broken."""


IDENTITY_PREREQUISITE = "required function-identity prerequisite"


def identity_prerequisite_problem(problems: object) -> str | None:
    """Return the first operational identity-prerequisite problem, if any."""
    if not isinstance(problems, (list, tuple)):
        return None
    for problem in problems:
        if isinstance(problem, str) and problem.startswith(IDENTITY_PREREQUISITE):
            return problem
    return None


def _memory_selector(selector: object, names: set[str]) -> dict:
    """Validate one parsed memory selector and its unique identity."""
    if not isinstance(selector, dict):
        raise TraceError("a memory selector is malformed")
    name, source = selector.get("name"), selector.get("source")
    offset, size = selector.get("offset", 0), selector.get("size")
    phase = selector.get("phase", "both")
    if (not isinstance(name, str) or not SELECTOR_NAME.fullmatch(name) or
            name in names or not isinstance(source, str) or
            not REGISTER_NAME.fullmatch(source) or
            not capture._integer(offset) or not -(1 << 31) <= offset < (1 << 31) or
            not capture._integer(size) or not 1 <= size <= 0x100000 or
            phase not in ("both", "exit") or
            not isinstance(selector.get("indirection", False), bool)):
        raise TraceError("a memory selector is malformed or out of bounds")
    names.add(name)
    return selector


def _memory_spec(value: str) -> dict:
    """Parse `name[@exit]=source:offset:size[:indirect]`.

    A region is resolved from the entry registers and read before and after the
    call. `@exit` resolves it from the return registers instead, for an object
    that only exists once the function has returned.
    """
    if "=" not in value:
        raise argparse.ArgumentTypeError("memory selector must be name=source:offset:size[:indirect]")
    name, selector = value.split("=", 1)
    phase = "both"
    if "@" in name:
        name, phase = name.split("@", 1)
        if phase != "exit":
            raise argparse.ArgumentTypeError("memory selector phase must be @exit")
    parts = selector.split(":")
    if len(parts) not in (3, 4) or not name or (len(parts) == 4 and parts[3] != "indirect"):
        raise argparse.ArgumentTypeError("memory selector must be name=source:offset:size[:indirect]")
    try:
        return _memory_selector({"name": name, "source": parts[0],
                                 "offset": int(parts[1], 0), "size": int(parts[2], 0),
                                 "indirection": len(parts) == 4, "phase": phase}, set())
    except (ValueError, TraceError) as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _hex_rva(value: str) -> str:
    if not re.fullmatch(r"0[xX][0-9a-fA-F]{1,12}", value):
        raise argparse.ArgumentTypeError("RVA must be 0x-prefixed hexadecimal")
    return f"0x{int(value, 16):x}"


def _metal_config(submitted: dict, admission: dict) -> dict:
    """The one native Metal configuration derived from an admitted request."""
    metal = submitted.get("metal")
    if not isinstance(metal, dict):
        raise TraceError("a Metal request has no configuration binding")
    prepared = {
        "executable": {"sha256": submitted["executable_sha256"]},
        "library": {"sha256": admission["library"]["sha256"]},
    }
    if isinstance(submitted.get("prepared_programs"), dict):
        prepared["prepared_programs"] = submitted["prepared_programs"]
    return original_process._metal_live_config(Path(metal["report_path"]), prepared)


def _derive_effective(submitted: dict, admission: dict,
                      metal_config_bytes: bytes | None = None) -> dict:
    """The one permitted reconstructed-execution transformation of a request."""
    library = admission["library"]
    snapshot = {"path": library["snapshot_path"], "sha256": library["sha256"]}
    effective = {**submitted, "library": snapshot}
    if "replacement" in submitted:
        environment = dict(submitted["environment"])
        environment["DYLD_INSERT_LIBRARIES"] = f"{environment['DYLD_INSERT_LIBRARIES']}:{snapshot['path']}"
        if "metal" in submitted:
            if metal_config_bytes is None:
                metal_config_bytes = live_session.json_bytes(_metal_config(submitted, admission))
            environment["EU4_METAL_LIVE_CONFIG"] = submitted["metal"]["config_path"]
            effective["metal"] = {
                "config_path": submitted["metal"]["config_path"],
                "config_sha256": sha256_bytes(metal_config_bytes),
                "report_path": submitted["metal"]["report_path"]}
        else:
            environment.update(artifacts.gl_live_environment(
                submitted["executable_sha256"], submitted.get("site")))
        effective["environment"] = environment
    return effective


def _candidate_problems(request: dict, mode: str, *,
                        effective: bool = False) -> list[str]:
    """The mode, replacement, selector and prepared-input shape of one request."""
    if mode not in MODES:
        return [f"mode {mode!r} is not a supported execution configuration"]
    if "mode" in request and request.get("mode") != mode:
        return ["the request execution mode conflicts with its observation mode"]
    if mode == "gl":
        forbidden = [key for key in ("library", "replacement", "site", "metal",
                                     "prepared_programs") if key in request]
        return [f"an original GL observation carries candidate-only fields: {', '.join(forbidden)}"] if forbidden else []
    replacement = request.get("replacement")
    symbol = replacement.get("symbol") if isinstance(replacement, dict) else None
    if not isinstance(symbol, str) or not SYMBOL_NAME.fullmatch(symbol):
        return ["the replacement export name is missing or malformed"]
    if "site" in request:
        if mode != "gl-live":
            return ["the installation site selector applies only to reconstructed-GL execution"]
        if not isinstance(request["site"], str) or artifacts.SITE_SELECTOR.fullmatch(request["site"]) is None:
            return ["the installation site selector is malformed"]
    if "prepared_programs" in request:
        prepared = request["prepared_programs"]
        if not isinstance(prepared, dict) or \
                not isinstance(prepared.get("directory"), str) or \
                not prepared["directory"] or \
                not capture._digest(prepared.get("association_sha256")):
            return ["the prepared program association binding is malformed"]
    if mode == "gl-live":
        if "metal" in request:
            return ["a reconstructed-GL observation carries no Metal configuration"]
    elif "metal" in request:
        metal = request["metal"]
        if not isinstance(metal, dict):
            return ["the M request has no Metal configuration binding"]
        if any(not isinstance(metal.get(key), str) or not metal[key]
               for key in ("config_path", "report_path")):
            return ["the M request Metal configuration is missing or malformed"]
        if "config_sha256" in metal and (not isinstance(metal["config_sha256"], str) or
                                         not metal["config_sha256"]):
            return ["the M request Metal configuration digest is malformed"]
        environment = request.get("environment")
        if environment is not None and (not isinstance(environment, dict) or
                ("EU4_METAL_LIVE_CONFIG" in environment and
                 not isinstance(environment["EU4_METAL_LIVE_CONFIG"], str))):
            return ["the M request does not name its Metal configuration"]
    if "prepared_programs" in request and mode != "metal-live":
        return ["prepared program associations apply only to Metal execution"]
    library = request.get("library")
    if library is not None and (not isinstance(library, dict) or
                                not isinstance(library.get("sha256"), str)):
        return ["the candidate request has no admitted snapshot identity"]
    if effective and mode == "metal-live":
        metal = request.get("metal")
        if not isinstance(metal, dict) or not isinstance(metal.get("config_sha256"), str):
            return ["the M request Metal configuration is missing or malformed"]
        environment = request.get("environment")
        if not isinstance(environment, dict) or \
                not isinstance(environment.get("EU4_METAL_LIVE_CONFIG"), str):
            return ["the M request does not name its Metal configuration"]
    return []


def candidate_binding(request: dict) -> dict | None:
    """The reconstructed-execution identity of one request, or None for O."""
    replacement = request.get("replacement")
    if not isinstance(replacement, dict):
        return None
    library = request.get("library") if isinstance(request.get("library"), dict) else {}
    return {"library": library.get("path"), "sha256": library.get("sha256"),
            "symbol": replacement.get("symbol"), "uuid": replacement.get("uuid")}


def _validate_selectors(function: str, rva: str, registers: list[str],
                        memory: list[dict], invocation: int, count: int,
                        caller_rva: str | None = None) -> None:
    if not isinstance(function, str) or not function or len(function) > 256:
        raise TraceError("the observation function name is missing or unbounded")
    try:
        _hex_rva(rva)
    except argparse.ArgumentTypeError as error:
        raise TraceError(str(error)) from None
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    extent = target.get("text_rva")
    try:
        low, high = int(extent["start"], 16), int(extent["end"], 16)
    except (TypeError, KeyError, ValueError):
        raise TraceError("the pinned target has no admitted text extent") from None
    if not 0 <= low < high or not low <= int(rva, 16) < high:
        raise TraceError("the observation RVA is outside the pinned image text")
    if caller_rva is not None:
        if not isinstance(caller_rva, str):
            raise TraceError("caller_rva must be 0x-prefixed hexadecimal")
        try:
            _hex_rva(caller_rva)
        except argparse.ArgumentTypeError as error:
            raise TraceError(f"caller_rva: {error}") from None
        if not low <= int(caller_rva, 16) < high:
            raise TraceError("the caller RVA is outside the pinned image text")
    if not isinstance(registers, list) or not 0 < len(registers) <= MAX_REGISTERS or \
            any(not isinstance(name, str) or not REGISTER_NAME.fullmatch(name)
                for name in registers) or len(set(registers)) != len(registers):
        raise TraceError("the register selectors are missing, duplicated or out of bounds")
    if not isinstance(memory, list) or len(memory) > MAX_SELECTORS:
        raise TraceError("the memory selectors are absent or exceed their bound")
    names = set()
    for selector in memory:
        _memory_selector(selector, names)
    if not capture._integer(invocation) or not 1 <= invocation <= MAX_INVOCATION:
        raise TraceError("the invocation selector is outside its bounds")
    if not capture._integer(count) or not 1 <= count <= MAX_COUNT:
        raise TraceError("the invocation count is outside its bounds")


def _failure_result(root: Path | None, mode: str, request: dict | None,
                    problems: list[str], *, outcome: str = "unsettled",
                    settled: bool = False,
                    scientific_problems: tuple[str, ...] = (),
                    request_error: bool = False) -> dict:
    result = capture._capture_failure(
        root, mode, problems, outcome=outcome, settled=settled,
        request_error=request_error)
    result["mode"] = mode
    result["selectors"] = _selector_summary(request)
    result["operational"]["execution_outcome"] = result["operational"].pop("process_outcome")
    result["scientific"]["problems"] = list(scientific_problems)
    del result["current"], result["artifacts"]
    return result


def observe(binding: dict, function: str, rva: str, *, registers: list[str],
            memory: list[dict], mode: str = "gl", candidate: dict | None = None,
            invocation: int = 1, count: int = 1,
            caller_rva: str | None = None,
            prepared_association: Path | None = None) -> dict:
    """Run one operator-enveloped authentic launch and retain one observation."""
    workspace = None
    prepared_root = prepared_research = None
    try:
        exe = Path(binding["files"]["exe"][0])
        workspace = binding.get("workspace")
        if not workspace:
            raise TraceError("the operator envelope names no candidate workspace boundary")
        if mode in ("gl-live", "metal-live"):
            if candidate is None:
                raise TraceError(f"{mode} requires exactly one operator-bound candidate output")
            if candidate.get("role") != CANDIDATE_ROLES[mode]:
                raise TraceError(f"{mode} requires the operator-bound {CANDIDATE_ROLES[mode]} candidate")
    except (TraceError, ValueError, TypeError, KeyError, OSError) as error:
        return _failure_result(
            None, mode if isinstance(mode, str) else "gl",
            None, [str(error)], outcome="not_started", settled=True)
    try:
        if mode not in MODES:
            raise TraceError(f"mode {mode!r} is not an admitted trace configuration")
        if prepared_association is not None and mode != "metal-live":
            raise TraceError("--prepared-association applies only to Metal execution")
        if mode == "gl" and candidate is not None:
            raise TraceError("an original observation carries no candidate binding")
        _validate_selectors(function, rva, list(registers or []), list(memory or []),
                            invocation, count, caller_rva=caller_rva)
        if caller_rva is not None:
            caller_rva = f"0x{int(caller_rva, 16):x}"
        if prepared_association is not None:
            try:
                prepared_root, prepared_research = capture.authorized_prepared_root(
                    str(prepared_association), workspace, evidence_root())
            except capture.CaptureRequestError as error:
                raise TraceError(str(error)) from None
        if mode != "gl":
            shape = {"mode": mode, "function": function, "rva": rva,
                     "replacement": {"symbol": candidate.get("symbol")}}
            if candidate.get("site") is not None:
                shape["site"] = candidate["site"]
            if problems := _candidate_problems(shape, mode):
                raise TraceError(", ".join(problems))
    except capture.CaptureError as error:
        return _failure_result(
            None, mode if isinstance(mode, str) else "gl",
            None, [str(error)], outcome="not_started", settled=True)
    except (TraceError, ValueError, TypeError, KeyError) as error:
        return _failure_result(
            None, mode if isinstance(mode, str) else "gl",
            None, [str(error)], outcome="not_started", settled=True,
            request_error=True)
    cancelled, restore_signal = live_session.watch_cancellation()
    effective, effective_bytes, run_error = None, None, None
    session = {"launch_state": "not_started", "restored": False,
               "settings_owned": False}
    root = None
    try:
        root = artifacts.retained_root("dsh-trace-", workspace)
        native = root / "native"
        with live_session.bounded(binding, root=root,
                                  cancelled=cancelled, state=session):
            remaining, _ = live_session.budget(session["deadline"],
                                               session["limit"])
            if cancelled() or remaining < 15:
                raise TraceError("the bounded session closed before preparation")
            selectors = {"function": function, "rva": rva, "registers": registers,
                         "memory": memory, "timeout": session["limit"],
                         "invocation": invocation, "count": count, "mode": mode}
            if caller_rva is not None:
                selectors["caller_rva"] = caller_rva
            if mode in ("gl-live", "metal-live"):
                source = Path(candidate["path"]).expanduser().resolve()
                if not source.is_file():
                    raise TraceError("the candidate library is not a file")
                source_library = {"path": str(source), "sha256": sha256_file(source)}
                _, admission = artifacts.snapshot(
                    candidate, {"library": source_library},
                    live_session.json_bytes({"library": source_library}),
                    root, mode=mode, cancelled=cancelled)
                snapshot_path = Path(admission["library"]["snapshot_path"])
                _, probe_deadline = live_session.budget(session["deadline"], session["limit"])
                try:
                    artifacts.verify_snapshot(
                        snapshot_path, mode=mode, symbol=candidate["symbol"],
                        site=candidate.get("site"), rva=rva,
                        cancelled=cancelled, deadline=probe_deadline)
                except ValueError as error:
                    raise capture.CaptureRequestError(str(error)) from None
                uuid = original_process._library_uuid(
                    snapshot_path, handle_sigterm=False, cancelled=cancelled,
                    deadline=probe_deadline)
                if not uuid:
                    raise TraceError(
                        "the candidate artifact has no executable-architecture UUID")
                submitted = {**session["launch_request"], **selectors,
                             "library": source_library,
                             "replacement": {"symbol": candidate["symbol"],
                                             "uuid": uuid}}
                if candidate.get("site") is not None:
                    submitted["site"] = candidate["site"]
                if mode == "metal-live":
                    submitted["metal"] = {
                        "config_path": str(root / "metal-live-config.json"),
                        "report_path": str(root / "metal-report.json")}
                    if prepared_association is not None:
                        info = capture.prepared_association(
                            prepared_root, destination=root / "prepared",
                            report_root=prepared_research)
                        submitted["prepared_programs"] = {
                            "directory": str(root / "prepared"),
                            "association_sha256": info["association_sha256"]}
                submitted_bytes = live_session.json_bytes(submitted)
                admission["submitted_request_sha256"] = sha256_bytes(submitted_bytes)
                config_bytes = (live_session.json_bytes(_metal_config(submitted, admission))
                                if mode == "metal-live" else None)
                effective = _derive_effective(submitted, admission, config_bytes)
                effective_bytes = live_session.json_bytes(effective)
                admission = artifacts.finalize(admission, effective_bytes)
                if mode == "metal-live":
                    (root / "metal-live-config.json").write_bytes(config_bytes)
                (root / "submitted-request.json").write_bytes(submitted_bytes)
                (root / "artifact-admission.json").write_bytes(
                    live_session.json_bytes(admission))
            else:
                effective = {**session["launch_request"], **selectors}
                effective_bytes = live_session.json_bytes(effective)
            remaining, _ = live_session.budget(session["deadline"], session["limit"])
            if cancelled() or remaining < 15:
                raise TraceError("the bounded session was cancelled before launch"
                                 if cancelled() else
                                 "the bounded session closed during preparation")
            with live_session.settings(session, cancelled=cancelled):
                remaining, deadline = live_session.budget(session["deadline"],
                                                          session["limit"])
                if cancelled() or remaining < 15:
                    raise TraceError("the bounded session closed before launch")
                session["launch_state"] = "uncertain"
                try:
                    original_process.run(
                        SCRIPT, effective, exe=exe, timeout=remaining,
                        out=native, deadline=deadline,
                        lease_fds=session["lease_fds"], cancelled=cancelled)
                except original_process.PrelaunchRefusal as error:
                    session["launch_state"] = "not_started"
                    run_error = error
                    raise
                except SystemExit as error:
                    run_error = error
                except Exception as error:
                    run_error = error
                finally:
                    if session["launch_state"] != "not_started":
                        session["launch_state"] = _launch_state(native)
        if session["launch_state"] == "not_started":
            raise TraceError(
                "the bounded session was cancelled before launch" if cancelled()
                else str(run_error) if run_error else "the launch did not start")
        try:
            _retain_acquisition(root, mode, effective_bytes,
                                scientific=session["launch_state"] == "terminated")
        except OSError as error:
            reason = str(run_error) if run_error else \
                f"the acquisition record could not be retained: {error}"
            result = _failure_result(root, mode, effective, [reason],
                                     settled=live_session.session_settled(session),
                                     scientific_problems=(reason,))
            return live_session.display_result(result, session)
        report = acquisition_report(root)
        return live_session.display_result(_public_summary(report, root, mode, effective), session)
    except (live_session.SessionError, original_process.LaunchError,
            artifacts.Refused, TraceError, capture.CaptureError,
            EvidenceError, OSError) as error:
        attempted = session.get("launch_state", "not_started") != "not_started"
        extra = ([str(run_error)] if attempted and run_error is not None and
                 str(run_error) != str(error) else [])
        preserve, outcome, settled, uncertain = live_session.failure_settlement(session)
        if preserve or settled:
            problems = [str(error), *extra, *(
                [live_session.UNVERIFIED_RESTORATION] if uncertain else [])]
            retained = root if preserve else None
            result = _failure_result(
                retained, mode, effective, problems,
                outcome=outcome, settled=settled,
                request_error=isinstance(error, capture.CaptureRequestError))
            if root is not None and settled and not preserve:
                shutil.rmtree(root, ignore_errors=True)
            return live_session.display_result(result, session)
        if root is not None:
            shutil.rmtree(root, ignore_errors=True)
        raise TraceError(str(error)) from None
    finally:
        restore_signal()


def _selector_summary(request: dict | None) -> dict:
    if not isinstance(request, dict):
        return {}
    return {key: request[key] for key in
            ("function", "rva", "registers", "memory", "invocation", "count",
             "caller_rva", "replacement", "site") if key in request}


def _public_summary(report: dict, root: Path, mode: str,
                    request: dict | None) -> dict:
    admitted = report.get("admitted")
    raw = report.get("observation") if isinstance(report.get("observation"), dict) else {}
    observed = admitted or raw
    status = report["scientific"].get("status") or "missing"
    result = {
        "ok": report["ok"], "mode": report.get("mode", mode), "status": status,
        "evidence_tier": observed.get("evidence_tier"),
        "acquisition": str(root),
        "selectors": _selector_summary(report.get("request") or request),
        "operational": report["operational"],
        "scientific": report["scientific"],
    }
    if admitted:
        summary = {key: admitted.get(key) for key in
                   ("function", "module", "dispatch", "invocation", "returned",
                    "caller", "return_address", "return_pc", "registers",
                    "image_base") if key in admitted}
        summary["admission"] = admitted.get("admission")
        if isinstance(admitted.get("memory"), dict):
            summary["memory_regions"] = sorted(
                set(admitted["memory"].get("entry") or {}) |
                set(admitted["memory"].get("exit") or {}))
        witness = admitted.get("vertex_buffer_lifetime")
        if isinstance(witness, dict):
            before, after = witness.get("before"), witness.get("after")
            frees = witness.get("free_returns")
            summary["vertex_buffer_lifetime"] = {
                "completed_frees": len(frees) if isinstance(frees, list) else None,
                "backend_live_at_entry": bool(before & 1) if type(before) is int else None,
                "backend_live_at_exit": bool(after & 1) if type(after) is int else None,
                "same_backend_owner": (before >> 1 == after >> 1
                                       if type(before) is int and type(after) is int else None),
            }
        result["observation"] = summary
    if report["operational"]["ok"] and raw.get("gl_installation"):
        result["gl_installation"] = raw["gl_installation"]
        if raw.get("gl_refusal"):
            result["scientific"]["refusing_site"] = raw["gl_refusal"]
    raw_invocations = raw.get("invocations") if isinstance(raw.get("invocations"), list) else None
    if raw_invocations and (len(raw_invocations) > 1
                            or (report.get("request") or request or {}).get("count", 1) > 1):
        base = observed.get("image_base")
        result["invocations_summary"] = [
            {
                "invocation": item.get("invocation"),
                "status": item.get("status"),
                "caller": item.get("caller"),
                **({"caller_rva": hex(item["return_address"] - base)}
                   if isinstance(base, int) and isinstance(item.get("return_address"), int) else {}),
                "returned": item.get("returned"),
            }
            for item in raw_invocations[:MAX_COUNT] if isinstance(item, dict)
        ]
    result["references"] = report.get("references")
    result["source"] = report.get("source")
    return result


def _document(path: Path) -> dict | None:
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def lldb_launch_state(lifecycle: dict | None) -> str:
    """Classify an LLDB launch from one consistent lifecycle fact set."""
    if not isinstance(lifecycle, dict):
        return "uncertain"
    cleanup = lifecycle.get("cleanup")
    possible = lifecycle.get("launch_possible")
    failed = lifecycle.get("launch_failed")
    if (not isinstance(cleanup, dict) or type(possible) is not bool
            or type(failed) is not bool or cleanup.get("identity_mismatch") is True
            or cleanup.get("identity_known") is not True
            or type(cleanup.get("started")) is not bool
            or type(cleanup.get("terminated")) is not bool):
        return "uncertain"
    pid = original_process._pos_int(lifecycle.get("pid"))
    if possible is False and failed is True and pid is None:
        return "not_started" if cleanup["started"] is False and cleanup["terminated"] is True else "uncertain"
    if possible is True and failed is False and pid is not None:
        return "terminated" if cleanup["started"] is True and cleanup["terminated"] is True else "uncertain"
    return "uncertain"


def _launch_state(native: Path) -> str:
    return lldb_launch_state(_document(native / "lifecycle.json"))


def _settled(lifecycle: dict | None) -> bool:
    return lldb_launch_state(lifecycle) == "terminated"


def _retain_acquisition(root: Path, mode: str, effective_request: bytes,
                        *, scientific: bool = True) -> None:
    """Bind operational records, and scientific outputs only after settlement."""
    native = root / "native"
    record = {"format": 1, "kind": "native-trace", "mode": mode,
              "request_sha256": sha256_bytes(effective_request)}
    paths = [("lifecycle_sha256", native / "lifecycle.json"),
             ("restoration_sha256", root / "display-restoration.json")]
    if scientific:
        paths.extend((
            ("observation_sha256", native / "observation.json"),
            ("metal_config_sha256", root / "metal-live-config.json"),
            ("metal_report_sha256", root / "metal-report.json")))
    for key, path in paths:
        if path.is_file():
            record[key] = sha256_file(path)
    (root / "acquisition.json").write_bytes(live_session.json_bytes(record))


def resolve_dispatch(read, image_base: int, rva: int, replacement: int) -> dict:
    """Follow the installed entry jump through the maintained relay encoding.

    The maintained patcher rewrites the original entry with ``E9 rel32`` (with
    optional NOP padding when the replaced prologue exceeds 5 bytes) and, when
    the replacement is beyond a rel32, encodes an absolute near relay as
    ``FF 25 00000000 <address>``. Only those two forms decode.
    """
    address = image_base + rva
    entry = read(address, 6) or b""
    record = {"entry_bytes": entry.hex() if len(entry) == 6 else None,
              "relay_bytes": None, "hops": [address], "target": None}
    if (len(entry) != 6 or entry[0] != 0xE9
            or not isinstance(replacement, int) or replacement <= 0):
        return record
    target = address + 5 + int.from_bytes(entry[1:5], "little", signed=True)
    record["hops"].append(target)
    if target == replacement:
        record["target"] = target
        return record
    relay = read(target, 14) or b""
    if (len(relay) != 14 or relay[0] != 0xFF or relay[1] != 0x25
            or relay[2:6] != b"\x00" * 4):
        return record
    record["relay_bytes"] = relay.hex()
    target = int.from_bytes(relay[6:14], "little")
    record["hops"].append(target)
    if target == replacement:
        record["target"] = target
    return record


def _retained_reader(dispatch: dict):
    """A read function backed only by the retained dispatch bytes."""
    hops = dispatch.get("hops")
    entry, relay = dispatch.get("entry_bytes"), dispatch.get("relay_bytes")
    if not isinstance(hops, list) or not hops or not isinstance(entry, str):
        return None
    try:
        entry_bytes = bytes.fromhex(entry)
        relay_bytes = bytes.fromhex(relay) if isinstance(relay, str) else None
    except ValueError:
        return None
    first = hops[0]
    second = hops[1] if len(hops) > 1 else None

    def read(address, size):
        if address == first and size == 6:
            return entry_bytes
        if second is not None and address == second and size == 14:
            return relay_bytes
        return None

    return read


def _admitted_document(path: Path, directory: Path, record: dict, key: str, *,
                       required: bool, integrity: list[str],
                       scientific: list[str], label: str
                       ) -> tuple[bytes | None, dict | None, str | None]:
    """Read, bind and parse one retained document once."""
    if not path.is_file():
        (integrity if required or record.get(key) is not None else scientific).append(
            f"the retained {label} is missing")
        return None, None, None
    try:
        data = admitted_output_file(path, directory).read_bytes()
    except (EvidenceError, OSError) as error:
        (integrity if required else scientific).append(
            f"the retained {label} is unreadable: {error}")
        return None, None, None
    if record.get(key) is None:
        integrity.append(f"the acquisition record does not bind the retained {label}")
        return None, None, None
    digest = sha256_bytes(data)
    if digest != record.get(key):
        integrity.append(f"the retained {label} does not match its acquisition digest")
    try:
        return data, _parse(data, label), digest
    except TraceError as error:
        (integrity if required else scientific).append(str(error))
        return data, None, digest


def _process_identity(lifecycle: dict | None, observation: dict | None,
                      integrity: list[str]) -> int | None:
    pid = original_process._pos_int(lifecycle.get("pid")) \
        if isinstance(lifecycle, dict) else None
    if pid is None:
        integrity.append("the acquisition has no positive process identity")
    if isinstance(observation, dict):
        observed = original_process._pos_int(observation.get("pid"))
        if observed is None:
            integrity.append("the native observation has no positive process identity")
        elif pid is not None and observed != pid:
            integrity.append("the native observation and lifecycle disagree on the process")
    return pid


def _admit_metal(directory: Path, request: dict, record: dict, pid: int | None,
                 integrity: list[str], scientific: list[str], diagnostics: list[str]) -> dict:
    """Verify retained Metal identity/integrity and report its observed boundary."""
    metal = request.get("metal") if isinstance(request.get("metal"), dict) else {}
    config_path = Path(str(metal.get("config_path", "")))
    report_path = Path(str(metal.get("report_path", "")))
    config_bytes, config, config_digest = _admitted_document(
        config_path, directory, record, "metal_config_sha256", required=True,
        integrity=integrity, scientific=scientific, label="Metal configuration")
    report_bytes, report, _ = _admitted_document(
        report_path, directory, record, "metal_report_sha256", required=False,
        integrity=integrity, scientific=scientific, label="Metal report")
    if config_bytes is None or config_digest is None:
        return {}
    if metal.get("config_sha256") != config_digest:
        integrity.append("the effective request does not bind the retained Metal configuration")
    if config is not None:
        try:
            if config != _metal_config(request, {"library": request["library"]}) or \
                    (request.get("environment") or {}).get("EU4_METAL_LIVE_CONFIG") != str(config_path):
                integrity.append("the retained Metal configuration is not the executed one")
        except (TraceError, KeyError, TypeError, AttributeError) as error:
            integrity.append(f"the retained Metal configuration is inadmissible: {error}")
    prepared = request.get("prepared_programs")
    if prepared is not None:
        try:
            prepared_dir = Path(prepared["directory"]).resolve(strict=True)
            if directory not in prepared_dir.parents:
                integrity.append("the prepared association snapshot is outside the acquisition")
            elif (info := capture.prepared_association(
                    prepared_dir, report_root=evidence_root() / "research")
                  )["association_sha256"] != prepared["association_sha256"]:
                integrity.append("the prepared association snapshot identity differs")
        except (capture.CaptureError, KeyError, OSError, EvidenceError, TypeError) as error:
            integrity.append(f"the prepared association snapshot is inadmissible: {error}")
    if report_bytes is None or report is None:
        return {}
    try:
        identity = original_process.metal_report_identity(
            report, pid,
            {"executable": {"sha256": request["executable_sha256"]},
             "library": {"sha256": request["library"]["sha256"]}},
            config_digest)
    except (KeyError, TypeError, AttributeError) as error:
        integrity.append(f"the retained Metal report identity inputs are incomplete: {error}")
        return {}
    if identity is not None:
        integrity.append(identity)
        return {}
    summary, issues = original_process.metal_report_observation(report)
    diagnostics.extend(issues)
    evidence, terminal = original_process.metal_evidence_problems(report)
    scientific.extend(evidence)
    scientific.extend(terminal)
    return summary


def acquisition_report(directory: Path | str, *, selected: int | None = None) -> dict:
    """Apply one set of checks to a retained acquisition on first return and reread."""
    directory = Path(directory)
    result = {
        "ok": False, "acquisition": str(directory), "mode": None,
        "operational": {"ok": False, "problems": []},
        "scientific": {"status": "unavailable", "problems": [], "diagnostics": []},
    }
    integrity: list[str] = []
    scientific: list[str] = []
    diagnostics: list[str] = []
    execution_outcome = "unavailable"
    settled = False
    identity_prerequisite = False
    retained = request = observation = None
    admission = None
    try:
        research = evidence_root() / "research"
        if research.is_symlink() or not research.is_dir():
            raise TraceError("the retained research destination is not a directory")
        research = research.resolve(strict=True)
        if directory.is_symlink():
            raise TraceError("a retained acquisition is not a symlink")
        try:
            directory = directory.resolve(strict=True)
        except OSError as error:
            raise TraceError(f"the retained acquisition is unavailable: {error}") from None
        if not directory.is_dir() or research not in directory.parents:
            raise TraceError("the acquisition is not retained evidence")
        retained = directory
        result["acquisition"] = str(directory)
        record = _admitted_json(directory / "acquisition.json", directory)
        if (not isinstance(record, dict) or record.get("format") != 1
                or record.get("kind") != "native-trace" or record.get("mode") not in MODES):
            raise TraceError("the acquisition record is not a supported native trace")
        native = directory / "native"
        _, request, _ = _admitted_document(
            native / "request.json", directory, record, "request_sha256",
            required=True, integrity=integrity, scientific=scientific, label="request")
        _, lifecycle, lifecycle_digest = _admitted_document(
            native / "lifecycle.json", directory, record, "lifecycle_sha256",
            required=True, integrity=integrity, scientific=scientific, label="lifecycle")
        _, restoration, restoration_digest = _admitted_document(
            directory / "display-restoration.json", directory, record,
            "restoration_sha256", required=True, integrity=integrity,
            scientific=scientific, label="display-restoration.json")
        _, observation, _ = _admitted_document(
            native / "observation.json", directory, record, "observation_sha256",
            required=False, integrity=integrity, scientific=scientific, label="observation")
        declared = request.get("mode") if isinstance(request, dict) else None
        mode = declared if declared in MODES else record.get("mode")
        if request is not None and declared not in MODES:
            integrity.append("the request has no supported execution mode")
        elif request is not None and record.get("mode") != declared:
            integrity.append("the acquisition record mode disagrees with its request")
        result["mode"] = mode
        pid = _process_identity(lifecycle, observation, integrity)
        if isinstance(request, dict):
            try:
                target = json.loads(TARGET.read_text(encoding="utf-8"))
                if request.get("executable_sha256") != target.get("sha256"):
                    integrity.append(
                        "the acquisition did not execute the pinned original executable")
            except (OSError, ValueError):
                integrity.append("the pinned target identity is unavailable")
            if isinstance(observation, dict):
                expected_tier = ("authentic-candidate" if mode != "gl"
                                 else "authentic-original")
                if observation.get("evidence_tier") != expected_tier:
                    integrity.append(f"the observation is not {expected_tier} evidence")
            try:
                _validate_selectors(
                    request.get("function"), request.get("rva"),
                    request.get("registers", []), request.get("memory", []),
                    request.get("invocation", 1), request.get("count", 1),
                    caller_rva=request.get("caller_rva"))
            except (TraceError, ValueError, TypeError, KeyError, AttributeError) as error:
                integrity.append(str(error))
            metal_summary: dict = {}
            if problems := _candidate_problems(request, mode, effective=True):
                integrity.extend(problems)
            if mode in ("gl-live", "metal-live"):
                before = len(integrity)
                try:
                    verified = artifacts.verify(directory, request, record.get("request_sha256"),
                                                integrity, modes=(mode,),
                                                derive=_derive_effective)
                    if verified is None and not integrity:
                        integrity.append("the candidate admission record is missing")
                    elif verified is not None and len(integrity) == before:
                        admission = verified[0]
                except Exception as error:
                    integrity.append(f"the candidate admission record is inadmissible: {error}")
            elif (directory / "artifact-admission.json").exists():
                integrity.append("an original acquisition carries a candidate admission record")
            if mode == "gl-live" and isinstance(observation, dict) and (
                    request.get("site") == "all" or "gl_installation" in observation):
                try:
                    installed = artifacts.gl_installation(observation.get("gl_installation"), request.get("site"))
                    if "gl_refusal" not in observation and int(request["rva"], 16) not in installed.values():
                        integrity.append("the traced entry is absent from the G installation")
                except (KeyError, ValueError, TypeError) as error:
                    integrity.append(str(error))
            metal = request.get("metal")
            if (mode == "metal-live" and isinstance(metal, dict) and
                    isinstance(metal.get("config_path"), str) and
                    isinstance(metal.get("report_path"), str) and
                    isinstance(metal.get("config_sha256"), str)):
                try:
                    metal_summary = _admit_metal(
                        directory, request, record, pid, integrity, scientific, diagnostics)
                except Exception as error:
                    integrity.append(f"the retained Metal record is inadmissible: {error}")
            if metal_summary:
                result["scientific"]["metal"] = metal_summary
        if isinstance(lifecycle, dict):
            disagreement = [key for key in ("debuggee_state", "debuggee_exit_status")
                            if isinstance(observation, dict) and
                            lifecycle.get(key) != observation.get(key)]
            if disagreement:
                integrity.append("the lifecycle and native observation disagree on " +
                                 ", ".join(disagreement))
            debuggee_state = lifecycle.get("debuggee_state")
            debuggee_exit = lifecycle.get("debuggee_exit_status")
            lldb_return_code = lifecycle.get("lldb_return_code")
            outcome, message = next((
                (outcome, message) for matched, outcome, message in (
                    (lifecycle.get("interrupted") is True, "interrupted",
                     "the original execution was interrupted"),
                    (lifecycle.get("timed_out") is True, "timed_out",
                     "the original execution exceeded the bounded trace budget"),
                    (bool(lifecycle.get("failure")), "failed",
                     f"the original execution failed: {lifecycle.get('failure')}"),
                    (type(lldb_return_code) is int and lldb_return_code != 0,
                     "failed", f"LLDB exited with status {lldb_return_code}"),
                    (type(lldb_return_code) is not int,
                     "failed", "the trace has no successful LLDB return code"),
                    (lifecycle.get("launch_failed") is True, "launch_failed",
                     "the original launch failed"),
                    (debuggee_state == "crashed", "crashed", "the debuggee crashed"),
                    (type(debuggee_exit) is int and debuggee_exit != 0, "failed",
                     f"the debuggee exited with status {debuggee_exit}"),
                ) if matched), (
                "completed" if lifecycle.get("launch_possible") is True
                else "not_started", None))
            execution_outcome = outcome
            if message:
                scientific.append(message)
            if lldb_launch_state(lifecycle) != "terminated":
                integrity.append("the acquisition did not establish clean process settlement")
            if debuggee_exit == 4 and not isinstance(observation, dict):
                integrity.append("exit 4 has no G refusal observation")
        if isinstance(restoration, dict):
            if not live_session.restoration_ok(restoration):
                integrity.append("the acquisition did not establish display restoration")
            if restoration.get("cancelled") is True:
                integrity.append(live_session.CANCELLED_OUTCOME)
        lifecycle_bound = (isinstance(lifecycle, dict)
                           and lifecycle_digest is not None
                           and lifecycle_digest == record.get("lifecycle_sha256"))
        restoration_bound = (isinstance(restoration, dict)
                             and restoration_digest is not None
                             and restoration_digest == record.get("restoration_sha256"))
        settled = (lifecycle_bound and restoration_bound
                   and lldb_launch_state(lifecycle) in ("terminated", "not_started")
                   and live_session.restoration_ok(restoration))
        admitted = None
        if isinstance(observation, dict) and isinstance(request, dict):
            try:
                if "gl_refusal" in observation or (isinstance(lifecycle, dict) and
                                                   lifecycle.get("debuggee_exit_status") == 4):
                    try:
                        if (mode != "gl-live" or observation.get("status") != "unsupported" or
                                observation.get("schema") != "native-function-observation/v3" or
                                observation.get("launch", {}).get("executable") != request["executable"] or
                                admission is None or integrity or not settled or execution_outcome != "failed" or
                                lifecycle.get("failure") or lifecycle.get("lldb_return_code") != 0 or
                                lifecycle.get("timed_out") or lifecycle.get("interrupted") or
                                lifecycle.get("debuggee_exit_status") != 4 or
                                lifecycle.get("debuggee_state") != "exited" or
                                observation.get("killed") is not True):
                            raise TraceError("the trace did not establish an admitted natural G refusal")
                        _admit_provenance(observation, request, directory, True)
                        rva = artifacts.gl_refusal(observation, request.get("site"))
                        module = observation["refusal_module"]
                        if (module["path"] != request["library"]["path"] or
                                module["uuid"] != request["replacement"]["uuid"]):
                            raise TraceError("the refusal is outside the admitted G module")
                        dispatch = observation["refusal_dispatch"]
                        _admit_dispatch(dispatch, observation["image_base"], rva, dispatch["target"])
                        _admit_display(observation, request, pid, allow_pre_window=False)
                        execution_outcome = "reconstruction_refused"
                    except (TraceError, original_process.LaunchError, ValueError, KeyError, TypeError,
                            OSError, AttributeError) as error:
                        integrity.append(str(error))
                    scientific.append(str(observation.get("reason") or "G refusal unverified"))
                elif (mode == "gl-live" and isinstance(lifecycle, dict)
                      and lifecycle.get("debuggee_exit_status") == 3):
                    integrity.append(
                        "G library exited with status 3 during startup/install "
                        "(check site selector, executable identity, or patch prologue)")
                    scientific.append(str(observation.get("reason") or "G startup/install refused"))
                else:
                    admitted = _admit(observation, request, directory,
                                      selected=selected, verified_artifact=True,
                                      operational=integrity)
            except TracePrerequisiteError as error:
                integrity.append(str(error))
                identity_prerequisite = True
            except (TraceError, KeyError, TypeError, ValueError, AttributeError,
                    IndexError, OSError) as error:
                scientific.append(str(error) if isinstance(error, TraceError)
                                   else f"the retained observation is inadmissible: {error}")
        elif isinstance(observation, dict):
            scientific.append("the retained observation cannot be admitted without its request")
        result.update(observation=admitted or observation, admitted=admitted,
                      request=request, record=record, path=str(directory))
        status = (admitted or observation or {}).get("status", "missing")
        if identity_prerequisite:
            status = "unavailable"
        incomplete = (admitted is not None and
                      admitted.get("admission", {}).get("complete") is not True)
        if incomplete:
            scientific.append("the retained invocation sequence is incomplete")
        if execution_outcome in FAILED_OUTCOMES:
            if status in ("observed", "captured"):
                status = execution_outcome
        elif incomplete:
            status = "incomplete"
        result["scientific"]["status"] = status
    except (TraceError, ValueError, TypeError, KeyError, AttributeError,
            IndexError, OSError) as error:
        integrity.append(str(error))
        status = result["scientific"].get("status", "unavailable")
    if (isinstance(observation, dict) and isinstance(observation.get("detail"), str)
            and observation["detail"] and status not in ("observed", "captured")
            and observation["detail"] not in diagnostics):
        diagnostics.append(observation["detail"])
    result["operational"] = {"ok": not integrity, "problems": integrity,
                             "execution_outcome": execution_outcome,
                             "settled": settled}
    result["scientific"] = {
        "status": status, "problems": scientific, "diagnostics": diagnostics,
        **({"metal": result["scientific"]["metal"]}
           if "metal" in result.get("scientific", {}) else {}),
        **({"breakpoint_hit_count": observation["breakpoint_hit_count"]}
           if isinstance(observation, dict) and
           type(observation.get("breakpoint_hit_count")) is int else {}),
        **({"caller_match_count": observation["caller_match_count"]}
           if isinstance(observation, dict) and
           type(observation.get("caller_match_count")) is int else {}),
    }
    result["references"] = (capture.acquisition_references(
        retained, request, trace=True, admission=admission) if retained else None)
    result["source"] = admission.get("source") if admission is not None else None
    result["ok"] = (not integrity and not scientific and
                    status in ("observed", "captured"))
    return result


def admit_acquisition(directory: Path | str, *, selected: int | None = None) -> dict:
    """Admit one retained acquisition as a live observation for comparison."""
    report = acquisition_report(directory, selected=selected)
    operational = report["operational"]["problems"]
    if identity_prerequisite_problem(operational) is not None:
        raise TracePrerequisiteError(", ".join(operational))
    problems = operational + report["scientific"]["problems"]
    if problems:
        raise TraceError(", ".join(problems))
    if report.get("admitted") is None:
        raise TraceError("the retained observation is not admitted")
    return {"observation": report["admitted"],
            "request": report["request"], "record": report["record"],
            "path": report["path"], "source": report["source"]}


def _admitted_json(path: Path, directory: Path) -> dict:
    try:
        data = admitted_output_file(path, directory).read_bytes()
    except (EvidenceError, OSError) as error:
        raise TraceError(f"the required document is inadmissible: {error}") from None
    return _parse(data, path.name)


def _parse(data: bytes, name: str) -> dict:
    try:
        document = json.loads(data)
    except ValueError as error:
        raise TraceError(f"the retained {name} is not valid JSON: {error}") from None
    if not isinstance(document, dict):
        raise TraceError(f"the retained {name} is not an object")
    return document


def normalized_function_name(value: object) -> str | None:
    """Normalize one Mach-O leading underscore for identity checks."""
    if not isinstance(value, str) or not value:
        return None
    return value[1:] if value.startswith("_") else value


def observed_function_identity(function: object) -> str | None:
    """The raw LLDB symbol spelling; frame display text is only a legacy fallback."""
    if not isinstance(function, dict):
        return None
    for key in ("symbol_name", "frame"):
        value = function.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _spelling(value: object) -> tuple[str, str, tuple[str, str] | None] | None:
    """Split one spelling into qualified base and an explicit signature, if present."""
    text = normalized_function_name(value)
    if text is None:
        return None
    text = " ".join(text.strip().split())
    if not text:
        return None
    signature = None
    base_text = text
    if "(" in text:
        opening = text.index("(")
        depth = 0
        closing = None
        for index in range(opening, len(text)):
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
                if depth == 0:
                    closing = index
                    break
        if closing is None:
            return None
        base_text = text[:opening]
        params = " ".join(text[opening + 1:closing].replace(" ,", ",").split())
        suffix = " ".join(text[closing + 1:].split())
        signature = (params, suffix)
    base = re.sub(r"\s*::\s*", "::", base_text.strip()).removeprefix("::")
    if not base:
        return None
    return base, base.rsplit("::", 1)[-1], signature


def _corpus_aliases(rva: str) -> set[str]:
    try:
        from tools import research
        aliases = research.function_names(int(rva, 16))
        if not isinstance(aliases, set) or not all(isinstance(name, str) for name in aliases):
            raise ValueError("corpus alias lookup returned a malformed result")
        return aliases
    except Exception as error:
        raise TracePrerequisiteError(
            f"{IDENTITY_PREREQUISITE}: function identity alias resolution is unavailable: {error}"
        ) from None


def _identity_match(observed: object, expected: object,
                    rva: str | None, *, declared: bool = False,
                    corpus=None) -> bool:
    one, two = _spelling(observed), _spelling(expected)
    if one is None or two is None:
        return False
    if (one[2] is not None and two[2] is not None and one[2] != two[2]):
        return False
    if one == two and (not declared or one[2] is None):
        return True
    if rva is None:
        return False
    if (not declared and one[0] == two[0]
            and one[2] is not None and two[2] is None):
        return True
    aliases = corpus(rva) if corpus is not None else _corpus_aliases(rva)
    forms = [form for alias in aliases if (form := _spelling(alias)) is not None]
    if not forms:
        return False

    def covered(form: tuple[str, str, tuple[str, str] | None],
                established: bool) -> bool:
        matching = [alias for alias in forms
                    if form[0] == alias[0] or
                    ("::" not in form[0] and form[0] == alias[1])]
        if not matching:
            return False
        if form[2] is None:
            return True
        explicit = [alias for alias in matching if alias[2] is not None]
        if any(alias[2] != form[2] for alias in explicit):
            return False
        return bool(explicit) or established

    observed_explicit = one[2] is not None
    expected_explicit = two[2] is not None
    if declared:
        return covered(one, False) and covered(two, False)
    return (covered(one, observed_explicit) and
            covered(two, observed_explicit and expected_explicit
                    and one[2] == two[2]))


def same_function_identity(observed: object, expected: object, *,
                           rva: str | None = None, declared: bool = False,
                           corpus=None) -> bool:
    """Whether two spellings name the same function at the verified entry."""
    return _identity_match(observed, expected, rva, declared=declared, corpus=corpus)


def _exact_replacement_identity(observed: object, expected: object) -> bool:
    left, right = normalized_function_name(observed), normalized_function_name(expected)
    return left is not None and right is not None and left == right


def _admit_dispatch(dispatch: dict, image_base: int, rva: int, frame_pc: int) -> None:
    if type(frame_pc) is not int or frame_pc <= 0 or type(image_base) is not int or image_base <= 0:
        raise TraceError("replacement dispatch lacks a native entry or image base")
    read = _retained_reader(dispatch)
    if read is None:
        raise TraceError("the installed entry bytes were not retained")
    resolved = resolve_dispatch(read, image_base, rva, frame_pc)
    if (resolved["target"] != frame_pc
            or resolved["hops"] != dispatch.get("hops")
            or resolved["entry_bytes"] != dispatch.get("entry_bytes")
            or resolved["relay_bytes"] != dispatch.get("relay_bytes")):
        raise TraceError(
            "the retained entry bytes do not resolve to the observed replacement")


def _admit_invocation(record: dict, request: dict, image_base: int) -> dict:
    """Admission checks for one retained invocation of one acquisition."""
    if not isinstance(record, dict):
        raise TraceError("a retained invocation is not an object")
    function = record.get("function") or {}
    candidate = candidate_binding(request)
    try:
        requested_entry = int(request["rva"], 16)
        observed_entry = int(function.get("entry_rva"), 16) \
            if isinstance(function.get("entry_rva"), str) else None
    except ValueError:
        raise TraceError("the resolved function entry is not an RVA") from None
    if observed_entry is None or observed_entry != requested_entry:
        raise TraceError(
            "the resolved function entry does not match the declared RVA")
    expected_frame = candidate["symbol"] if candidate else request["function"]
    observed = observed_function_identity(function)
    if candidate is not None:
        if not _exact_replacement_identity(observed, expected_frame):
            raise TraceError("the observed frame is not the declared replacement symbol")
    else:
        frame_pc = function.get("frame_pc")
        if (not isinstance(frame_pc, int) or frame_pc - image_base != observed_entry):
            raise TraceError(
                "the observed PC does not match the resolved function entry")
        if not _identity_match(observed, expected_frame, request["rva"]):
            raise TraceError("the observed frame is not the declared original function")
    if candidate is not None:
        # The replacement is observed in its own module, and the retained
        # patched-entry bytes must independently resolve to that address.
        module = record.get("module") or {}
        frame_pc = function.get("frame_pc")
        if not isinstance(frame_pc, int) or isinstance(frame_pc, bool) or frame_pc <= 0:
            raise TraceError("the observed replacement address is not a native address")
        if module.get("path") != candidate["library"]:
            raise TraceError(
                "the observed replacement is not in the admitted candidate module")
        if not candidate.get("uuid") or module.get("uuid") != candidate["uuid"]:
            raise TraceError("the observed module is not the admitted artifact")
        load, offset = module.get("load_address"), module.get("symbol_offset")
        if (not isinstance(load, int) or not isinstance(offset, int)
                or frame_pc - load != offset):
            raise TraceError("the observed frame is not the resolved replacement entry")
        _admit_dispatch(record.get("dispatch") or {}, image_base, int(request["rva"], 16), frame_pc)
    registers = record.get("registers") or {}
    if (not isinstance(registers.get("entry"), dict)
            or not isinstance(registers.get("exit"), dict)):
        raise TraceError("the trace has no register observations")
    for selector in request.get("registers", ()):
        for phase in ("entry", "exit"):
            if not capture._integer(registers[phase].get(selector)):
                raise TraceError(
                    f"the {selector} {phase} register was not observed")
    if record.get("returned") is not True:
        raise TraceError("the function did not return to the caller")
    return_address, return_pc = record.get("return_address"), record.get("return_pc")
    if (not isinstance(return_address, int) or not isinstance(return_pc, int)
            or return_address != return_pc):
        raise TraceError("the traced invocation did not return to the expected boundary")
    thread_id, return_thread_id = record.get("thread_id"), record.get("return_thread_id")
    if (not isinstance(thread_id, int) or not isinstance(return_thread_id, int)
            or thread_id != return_thread_id):
        raise TraceError("the return was observed on a different thread")
    entry_rsp, exit_rsp = record.get("entry_rsp"), record.get("exit_rsp")
    if (not isinstance(entry_rsp, int) or not isinstance(exit_rsp, int)
            or exit_rsp != entry_rsp + 8):
        raise TraceError("the traced invocation has no normal stack relationship")
    memory = record.get("memory") or {}
    for phase in ("entry", "exit"):
        values = memory.get(phase)
        if not isinstance(values, dict):
            raise TraceError(f"the trace has no {phase} memory observations")
        for selector in request["memory"]:
            if phase == "entry" and selector.get("phase") == "exit":
                continue
            observed = values.get(selector["name"])
            if not isinstance(observed, dict):
                raise TraceError(
                    f"the trace has no {selector['name']} {phase} memory")
            # An exit-phase region whose payload was not readable is a complete
            # observation of the *absence*; the function contract classifies it
            # (a null return is consequential, a non-null return without its
            # payload is incomplete).
            absent = observed.get("bytes") is None
            if absent and not (selector.get("phase") == "exit" and phase == "exit"):
                raise TraceError(
                    f"the {selector['name']} {phase} payload was not observed")
            if not isinstance(observed.get("address"), int):
                raise TraceError(
                    f"the {selector['name']} {phase} payload has no identity")
            if absent:
                continue
            try:
                payload = bytes.fromhex(observed["bytes"])
            except ValueError:
                raise TraceError(
                    f"the {selector['name']} {phase} payload is not valid hex") from None
            if len(payload) != selector["size"]:
                raise TraceError(
                    f"the {selector['name']} {phase} payload has the wrong extent")
    for selector in request["memory"]:
        if selector.get("phase") == "exit":
            continue
        if (memory["entry"][selector["name"]]["address"] !=
                memory["exit"][selector["name"]]["address"]):
            raise TraceError(
                f"the {selector['name']} memory identity changed between entry and exit")
    return record


def _admit_provenance(observation: dict, request: dict, root: Path,
                      verified_artifact: bool) -> None:
    """Original and candidate evidence never substitute for one another.

    When trusted acquisition admission already established the artifact
    identity through the shared candidate owner, only the trace-specific
    artifact-to-module relationship is re-checked here.
    """
    candidate = candidate_binding(request)
    tier = observation.get("evidence_tier")
    if candidate is None:
        if tier != "authentic-original":
            raise TraceError("the original observation is not original evidence")
        return
    if tier != "authentic-candidate":
        raise TraceError("the replacement observation is not candidate evidence")
    if not isinstance(candidate.get("symbol"), str) or not candidate["symbol"]:
        raise TraceError("the candidate binding is incomplete")
    retained = Path(str(candidate["library"]))
    try:
        retained = retained.resolve(strict=True)
    except OSError as error:
        raise TraceError(f"the retained candidate artifact is unavailable: {error}") from None
    if not verified_artifact:
        artifacts_root = (Path(root) / "artifacts").resolve()
        if (artifacts_root not in retained.parents
                or sha256_file(retained) != candidate["sha256"]):
            raise TraceError("the retained candidate artifact is not the admitted snapshot")
    if original_process._library_uuid(retained, handle_sigterm=False) != candidate.get("uuid"):
        raise TraceError("the retained artifact is not the observed module")


def _admit_display(record: dict, request: dict, pid: int, *, allow_pre_window: bool = True) -> None:
    """Display isolation and placement observations for one admitted record."""
    display = request.get("display")
    if not isinstance(display, dict):
        raise TraceError("the trace did not retain the required display expectation")
    loaded = record.get("loaded_libraries")
    if not isinstance(loaded, dict):
        raise TraceError("the trace did not observe the loaded isolation libraries")
    for role, expected, uuid in (
            ("placement", display.get("placement_library"),
             display.get("placement_library_uuid")),
            ("isolation", display.get("isolation_library"),
             display.get("isolation_library_uuid"))):
        library = loaded.get(role)
        if (not isinstance(library, dict) or library.get("valid") is not True or
                library.get("path") != expected or
                not isinstance(library.get("uuid"), str) or not library["uuid"]):
            raise TraceError(f"the {role} library was not observed as loaded")
        if uuid is not None and library["uuid"] != uuid:
            raise TraceError(
                f"the loaded {role} library UUID does not match the approved library")
    if not isinstance(display.get("window_probe"), str) or not display["window_probe"]:
        raise TraceError("the trace did not retain the required window probe")
    try:
        state = original_process.verify_window_observation(
            record.get("window_observation"), pid, display, allow_pre_window=allow_pre_window)
        exit_sample = record.get("window_observation_exit")
        if state == "pre_window":
            if exit_sample is None:
                raise original_process.LaunchError(
                    "the pre-window trace did not retain an exit window observation")
            original_process.verify_window_observation(
                exit_sample, pid, display, allow_pre_window=True)
        elif exit_sample is not None:
            original_process.verify_window_observation(
                exit_sample, pid, display, allow_pre_window=False)
    except original_process.LaunchError as error:
        raise TraceError(str(error)) from None


def _admit(observation: dict, request: dict, destination: Path,
           selected: int | None = None, verified_artifact: bool = False,
           operational: list[str] | None = None) -> dict:
    names = [selector["name"] for selector in request["memory"]]
    if len(names) != len(set(names)):
        raise TraceError("the trace declares duplicate memory selector identities")
    status = observation.get("status")
    if status not in ("captured", "observed", "incomplete", "no-invocation",
                      "unknown-function", "launch-failed"):
        raise TraceError(f"trace produced an unknown status {status!r}")
    if observation.get("launch", {}).get("executable") != request["executable"]:
        raise TraceError("trace observation does not name the requested executable")
    if observation.get("schema") != "native-function-observation/v3":
        raise TraceError("the trace observation schema is not supported")
    pid = original_process._pos_int(observation.get("pid"))
    if pid is None:
        raise TraceError("the trace observation has no positive process identity")
    _admit_provenance(observation, request, destination, verified_artifact)
    if status in ("incomplete", "no-invocation", "unknown-function",
                  "launch-failed"):
        retained = observation.get("invocations")
        if isinstance(retained, list):
            for record in retained:
                if not isinstance(record, dict):
                    continue
                for key in ("window_observation", "window_observation_exit"):
                    sample = record.get(key)
                    if sample is None:
                        continue
                    try:
                        original_process.verify_window_observation(
                            sample, pid, request.get("display"),
                            allow_pre_window=True)
                    except original_process.LaunchError as error:
                        if operational is None:
                            raise TraceError(str(error)) from None
                        operational.append(str(error))
        return observation
    retained = observation.get("invocations")
    if not isinstance(retained, list) or not retained:
        raise TraceError("the trace retains no invocation list")
    image_base = observation.get("image_base")
    if not isinstance(image_base, int):
        raise TraceError("the trace has no loaded image base")
    requested_first, requested_count = request.get("invocation", 1), request.get("count", 1)
    if not (type(requested_first) is int and type(requested_count) is int and
            1 <= requested_first <= MAX_INVOCATION and 1 <= requested_count <= MAX_COUNT):
        raise TraceError("the invocation selector is outside its bounds")
    for record in retained:
        if not isinstance(record, dict):
            continue
        try:
            _admit_display(record, request, pid)
        except TraceError as error:
            if operational is None:
                raise
            operational.append(str(error))
    admitted = [_admit_invocation(record, request, image_base)
                for record in retained]
    identities = [record.get("invocation") for record in admitted]
    for identity in identities:
        if original_process._pos_int(identity) is None:
            raise TraceError("a retained invocation has no positive identity")
    if len(identities) != len(set(identities)):
        raise TraceError("the retained invocations have duplicate identities")
    caller_rva = request.get("caller_rva")
    if caller_rva is None:
        interval = range(requested_first, requested_first + requested_count)
        for identity in identities:
            if identity not in interval:
                raise TraceError(
                    f"invocation {identity} is outside the requested interval")
        requested = selected if selected is not None else requested_first
        if requested not in interval:
            raise TraceError("the selected invocation is outside the requested interval")
    else:
        expected_caller = int(caller_rva, 16)
        if (len(identities) > requested_count or identities != sorted(identities)
                or identities[0] < requested_first):
            raise TraceError("caller-filtered invocations are outside the requested bounds")
        for record in admitted:
            if record["return_address"] - image_base != expected_caller:
                raise TraceError(
                    "a retained invocation does not match the requested caller_rva")
        requested = selected if selected is not None else identities[0]
    chosen = next((record for record in admitted
                   if record.get("invocation") == requested), None)
    if chosen is None:
        raise TraceError(
            "the requested invocation was not captured or admitted; "
            f"available: {sorted(identities)}")
    for key in ("schema", "pid", "killed", "evidence_tier", "launch",
                "image_base", "debuggee_state", "debuggee_exit_status", "status"):
        if key in chosen and chosen[key] != observation.get(key):
            raise TraceError(f"the selected invocation contradicts the enclosing {key}")
    observation.pop("vertex_buffer_lifetime", None)
    for key in ("function", "module", "dispatch", "invocation", "returned",
                "caller", "return_address", "return_pc", "thread_id",
                "return_thread_id", "entry_rsp", "exit_rsp", "registers",
                "memory", "vertex_buffer_lifetime", "loaded_libraries", "window_observation",
                "window_observation_exit",
                "thread_name", "step_out_error", "return_matched", "stack_matched"):
        if key in chosen:
            observation[key] = chosen[key]
    observation["invocations"] = [dict(record) for record in admitted]
    observation["admission"] = {
        "requested_invocation": requested_first,
        "requested_count": requested_count,
        **({"caller_rva": caller_rva} if caller_rva is not None else {}),
        "captured": len(retained),
        "admitted": len(admitted),
        "selected": chosen.get("invocation"),
        "complete": len(identities) == requested_count,
    }
    observation["status"] = "observed"
    return observation


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Capture one bounded authentic function observation.")
    parser.add_argument("--operator", required=True,
                        help="operator-bound live envelope (JSON)")
    parser.add_argument("--function", required=True,
                        help="LLDB symbol name, e.g. GfxSetConstantBuffer")
    parser.add_argument("--rva", required=True, type=_hex_rva)
    parser.add_argument("--mode", choices=MODES, default="gl",
                        help="execution configuration under observation")
    parser.add_argument("--observe-register", action="append", dest="registers",
                        help="register name; defaults to the ABI register set")
    parser.add_argument("--observe-memory", action="append", type=_memory_spec,
                        default=[], metavar="NAME[@exit]=SOURCE:OFFSET:SIZE[:indirect]")
    parser.add_argument("--replacement-symbol",
                        help="replacement symbol in the operator-bound candidate")
    parser.add_argument("--site",
                        help="bounded installation selector forwarded in EU4_GL_LIVE_SITE")
    parser.add_argument("--prepared-association", type=Path,
                        help="admitted prepared program association for Metal execution")
    parser.add_argument("--invocation", type=int, default=1,
                        help="1-based matching invocation to capture")
    parser.add_argument("--count", type=int, default=1,
                        help="bounded number of consecutive invocations to capture")
    parser.add_argument("--caller-rva", type=_hex_rva,
                        help="filter hits to one 0x-prefixed caller return RVA")
    return parser


def _cli_refusal(mode: str, message: str, *, request_error: bool = True) -> int:
    result = _failure_result(
        None, mode if isinstance(mode, str) else "gl", None, [message],
        outcome="not_started", settled=True, request_error=request_error)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    parser.exit_on_error = False
    try:
        arguments = parser.parse_args(argv)
    except argparse.ArgumentError as error:
        raw = list(sys.argv[1:] if argv is None else argv)
        mode = raw[raw.index("--mode") + 1] if "--mode" in raw[:-1] else "gl"
        return _cli_refusal(mode, str(error))
    if not arguments.observe_memory:
        return _cli_refusal(arguments.mode,
                            "at least one --observe-memory selector is required")
    try:
        binding = json.loads(arguments.operator)
    except ValueError as error:
        return _cli_refusal(arguments.mode,
                            f"the operator envelope is not valid JSON: {error}",
                            request_error=False)
    if not isinstance(binding, dict):
        return _cli_refusal(arguments.mode,
                            "the operator envelope is not an object",
                            request_error=False)
    bound = binding.get("candidate")
    candidate = None
    if arguments.mode in ("gl-live", "metal-live"):
        symbol = arguments.replacement_symbol
        if not isinstance(bound, dict):
            return _cli_refusal(
                arguments.mode,
                f"{arguments.mode} requires the operator-bound candidate output",
                request_error=False)
        if not isinstance(symbol, str) or not symbol:
            return _cli_refusal(
                arguments.mode,
                f"{arguments.mode} requires --replacement-symbol")
        candidate = {**bound, "symbol": symbol,
                     "role": binding.get("candidateRole")}
        if arguments.site is not None:
            candidate["site"] = arguments.site
    elif bound is not None or arguments.replacement_symbol is not None or \
            arguments.site is not None:
        return _cli_refusal(arguments.mode,
                            "a candidate binding requires a candidate mode")
    try:
        observation = observe(
            binding, arguments.function, arguments.rva,
            registers=arguments.registers or list(DEFAULT_REGISTERS),
            memory=arguments.observe_memory, mode=arguments.mode,
            candidate=candidate, invocation=arguments.invocation,
            count=arguments.count, caller_rva=arguments.caller_rva,
            prepared_association=arguments.prepared_association)
    except (TraceError, EvidenceError, OSError, ValueError) as error:
        result = _failure_result(
            None, arguments.mode, None, [str(error)],
            outcome="unsettled", settled=False)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 1
    print(json.dumps(observation, indent=2, sort_keys=True))
    return 0 if observation.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
