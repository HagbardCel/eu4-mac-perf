"""Bounded native observation of one function through LLDB.

Operator-authorized live tool. One invocation of a declared function is recorded
against the admitted executable and retained as one acquisition under the
external research destination; the trusted comparison admits only those
acquisitions. With ``gl-live`` the admitted reconstructed library snapshot is
executed and the observation is taken at the declared replacement, with the
patched original entry independently resolved to that address. This is candidate
evidence, never qualification.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

from tools import candidate as artifacts
from tools import live_session
from tools import original_process
from tools.evidence import (EvidenceError, admitted_output_file,
                            root as evidence_root, sha256_bytes, sha256_file)

TARGET = original_process.TARGET
SCRIPT = Path(__file__).resolve().parent / "trace/function_trace.py"
DEFAULT_REGISTERS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbp",
                     "rsp", "rip")
MODES = ("gl", "gl-live", "metal-live")
CANDIDATE_ROLES = {"gl-live": "gl", "metal-live": "metal"}
METAL_FUNCTION = "_GfxCreateDepthStencilState"
METAL_RVA = "0x15e9d61"
METAL_REPLACEMENT = "eu4_metal_live_create_depth_stencil_state"
SETTER_FUNCTION = "_GfxSetVertexBuffers"
SETTER_RVA = "0x15ebf41"
SETTER_REPLACEMENT = "eu4_metal_live_set_vertex_buffers"
# The one admitted (function, rva, replacement) triple set for Metal observation.
METAL_SCOPES = {
    (METAL_FUNCTION, 0x15E9D61, METAL_REPLACEMENT): "initialization",
    (SETTER_FUNCTION, 0x15EBF41, SETTER_REPLACEMENT): "continuation",
}
# Admitted reconstructed-GL triples and their installer selection.
GL_SCOPES = {
    (METAL_FUNCTION, METAL_RVA, "eu4_gl_live_create_depth_stencil_state"):
        "depth_state",
    (SETTER_FUNCTION, SETTER_RVA, "eu4_gl_live_set_vertex_buffers"):
        "vertex_buffers",
}


class TraceError(RuntimeError):
    """The live request is invalid or a prerequisite is missing."""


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
    if len(parts) not in (3, 4) or not name:
        raise argparse.ArgumentTypeError("memory selector must be name=source:offset:size[:indirect]")
    try:
        offset = int(parts[1], 0)
        size = int(parts[2], 0)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid memory selector: {error}") from error
    if size <= 0 or size > 0x100000:
        raise argparse.ArgumentTypeError("memory selector size is outside 1..0x100000")
    return {"name": name, "source": parts[0], "offset": offset, "size": size,
            "indirection": len(parts) == 4 and parts[3] == "indirect",
            "phase": phase}


def _hex_rva(value: str) -> str:
    if not re.fullmatch(r"0[xX][0-9a-fA-F]{1,12}", value):
        raise argparse.ArgumentTypeError("RVA must be 0x-prefixed hexadecimal")
    return f"0x{int(value, 16):x}"


def _request_bytes(request: dict) -> bytes:
    return (json.dumps(request, indent=2, sort_keys=True) + "\n").encode()


def _metal_config(submitted: dict, admission: dict) -> dict:
    """The one native Metal configuration derived from an admitted request."""
    metal = submitted.get("metal")
    if not isinstance(metal, dict):
        raise TraceError("a Metal request has no configuration binding")
    report_path = Path(metal["report_path"])
    try:
        rva = int(submitted.get("rva"), 16)
    except (TypeError, ValueError):
        rva = None
    scope = METAL_SCOPES.get((submitted.get("function"), rva,
                              (submitted.get("replacement") or {}).get("symbol")))
    continuation = scope == "continuation"
    prepared = {
        "executable": {"sha256": submitted["executable_sha256"]},
        "library": {"sha256": admission["library"]["sha256"]},
        "selection": ({"checkpoint": True, "continue": True} if continuation
                      else {"initialization_only": True}),
    }
    if continuation and isinstance(submitted.get("prepared_programs"), dict):
        prepared["prepared_programs"] = submitted["prepared_programs"]
    return original_process._metal_live_config(report_path, prepared,
                                               report_path.parent)


def _derive_effective(submitted: dict, admission: dict,
                      metal_config_bytes: bytes | None = None) -> dict:
    """The one permitted reconstructed-execution transformation of a request."""
    library = admission["library"]
    snapshot = {"path": library["snapshot_path"], "sha256": library["sha256"]}
    effective = {**submitted, "library": snapshot}
    if "replacement" in submitted:
        environment = dict(submitted["environment"])
        environment["DYLD_INSERT_LIBRARIES"] = (
            f"{submitted['environment']['DYLD_INSERT_LIBRARIES']}:{snapshot['path']}")
        if "metal" in submitted:
            # The Metal library activates only through its admitted native
            # configuration; the report stays inside this acquisition.
            if metal_config_bytes is None:
                metal_config_bytes = _request_bytes(_metal_config(submitted, admission))
            environment["EU4_METAL_LIVE_CONFIG"] = submitted["metal"]["config_path"]
            effective["metal"] = {
                "config_path": submitted["metal"]["config_path"],
                "config_sha256": sha256_bytes(metal_config_bytes),
                "report_path": submitted["metal"]["report_path"]}
        else:
            # The reconstructed GL library activates only for the admitted executable
            # and installs exactly the selected admitted replacement.
            environment["EU4_GL_LIVE_EXECUTABLE_SHA256"] = submitted["executable_sha256"]
            symbol = (submitted.get("replacement") or {}).get("symbol")
            site = GL_SCOPES.get(
                (submitted.get("function"), submitted.get("rva"), symbol))
            # Historical depth-state requests carry no site variable; the installer
            # defaults to depth_state. Only the new intervention is explicit.
            if site == "vertex_buffers":
                environment["EU4_GL_LIVE_SITE"] = site
        effective["environment"] = environment
    return effective


def _metal_scope_problems(request: dict) -> list[str]:
    """The admitted Metal replacement triple and its required association."""
    replacement = request.get("replacement")
    try:
        rva = int(request.get("rva"), 16)
    except (TypeError, ValueError):
        rva = None
    symbol = replacement.get("symbol") if isinstance(replacement, dict) else None
    scope = METAL_SCOPES.get((request.get("function"), rva, symbol))
    if scope is None:
        return ["the Metal observation scope is limited to the admitted "
                "depth-state and vertex-buffer replacements"]
    if scope == "continuation" and "metal" in request:
        prepared = request.get("prepared_programs")
        if not isinstance(prepared, dict) or \
                not isinstance(prepared.get("directory"), str) or \
                not prepared["directory"] or \
                not isinstance(prepared.get("association_sha256"), str) or \
                not re.fullmatch(r"[0-9a-f]{64}", prepared["association_sha256"]):
            return ["the vertex-buffer Metal observation requires an admitted "
                    "prepared program association"]
    return []

def _metal_admission_problems(request: dict) -> list[str]:
    """The admitted Metal replacements and the effective M request shape."""
    problems = _metal_scope_problems(request)
    if problems:
        return problems
    if "metal" not in request:
        return []
    metal = request["metal"]
    if not isinstance(metal, dict):
        return ["the M request has no Metal configuration binding"]
    if any(not isinstance(metal.get(key), str) or not metal[key]
           for key in ("config_path", "config_sha256", "report_path")):
        return ["the M request Metal configuration is missing or malformed"]
    environment = request.get("environment")
    if not isinstance(environment, dict) or \
            not isinstance(environment.get("EU4_METAL_LIVE_CONFIG"), str):
        return ["the M request does not name its Metal configuration"]
    library = request.get("library")
    if not isinstance(library, dict) or not isinstance(library.get("sha256"), str):
        return ["the M request has no admitted snapshot identity"]
    return []


def _gl_admission_problems(request: dict) -> list[str]:
    """The admitted reconstructed-GL replacements and their entry scopes."""
    replacement = request.get("replacement")
    symbol = replacement.get("symbol") if isinstance(replacement, dict) else None
    key = (request.get("function"), request.get("rva"), symbol)
    if key not in GL_SCOPES:
        return ["the reconstructed GL observation is limited to the admitted "
                "depth-state and vertex-buffer replacements"]
    return []


def candidate_binding(request: dict) -> dict | None:
    """The reconstructed-execution identity of one request, or None for O."""
    replacement = request.get("replacement")
    if not isinstance(replacement, dict):
        return None
    library = request.get("library") if isinstance(request.get("library"), dict) else {}
    return {"library": library.get("path"), "sha256": library.get("sha256"),
            "symbol": replacement.get("symbol"), "uuid": replacement.get("uuid")}


def observe(binding: dict, function: str, rva: str, *, registers: list[str],
            memory: list[dict], mode: str = "gl", candidate: dict | None = None,
            invocation: int = 1, count: int = 1, out: Path | None = None,
            prepared_association: Path | None = None) -> dict:
    """Run one operator-enveloped authentic launch and retain one observation."""
    exe = Path(binding["files"]["exe"][0])
    workspace = binding.get("workspace")
    if not workspace:
        raise TraceError("the operator envelope names no candidate workspace boundary")
    if mode not in MODES:
        raise TraceError(f"mode {mode!r} is not an admitted trace configuration")
    if prepared_association is not None and not (
            mode == "metal-live" and function == SETTER_FUNCTION):
        raise TraceError("--prepared-association is only admitted for the "
                         "vertex-buffer Metal setter observation")
    if mode == "gl":
        if candidate is not None:
            raise TraceError("an original observation carries no candidate binding")
    else:
        if candidate is None:
            raise TraceError(f"{mode} requires exactly one operator-bound candidate output")
        if candidate.get("role") != CANDIDATE_ROLES[mode]:
            raise TraceError(f"{mode} requires the operator-bound {CANDIDATE_ROLES[mode]} candidate")
        if mode == "metal-live" and (problems := _metal_admission_problems({
                "function": function, "rva": rva,
                "replacement": {"symbol": candidate["symbol"]}})):
            raise TraceError(", ".join(problems))
        if mode == "gl-live" and (problems := _gl_admission_problems({
                "function": function, "rva": rva,
                "replacement": {"symbol": candidate["symbol"]}})):
            raise TraceError(", ".join(problems))
    trusted = out is None
    if trusted:
        root = artifacts.retained_root("dsh-trace-", workspace)
    else:
        root = Path(out).expanduser().resolve()
        if root.exists() and any(root.iterdir()):
            raise TraceError("a diagnostic destination must be fresh")
        root.mkdir(parents=True, exist_ok=True)
    native = root / "native"
    state = {"started": False, "settled": True}
    observation = None
    try:
        with live_session.bounded(binding, root=root,
                                  terminated=lambda: state["settled"]) as session:
            remaining, _ = live_session.budget(session["deadline"],
                                               session["limit"])
            if remaining < 15:
                raise TraceError("the bounded session closed before preparation")
            selectors = {"function": function, "rva": rva, "registers": registers,
                         "memory": memory, "timeout": session["limit"],
                         "invocation": max(1, int(invocation)),
                         "count": min(64, max(1, int(count)))}
            if mode in ("gl-live", "metal-live"):
                source = Path(candidate["path"]).expanduser().resolve()
                if not source.is_file():
                    raise TraceError("the candidate library is not a file")
                uuid = original_process._library_uuid(source)
                if not uuid:
                    raise TraceError(
                        "the candidate artifact has no executable-architecture UUID")
                submitted = {**session["launch_request"], **selectors,
                             "library": {"path": str(source),
                                         "sha256": sha256_file(source)},
                             "replacement": {"symbol": candidate["symbol"],
                                             "uuid": uuid}}
                if mode == "metal-live":
                    submitted["metal"] = {
                        "config_path": str(root / "metal-live-config.json"),
                        "report_path": str(root / "metal-report.json")}
                    if prepared_association is not None:
                        from tools import capture
                        info = capture.prepared_association(
                            prepared_association, destination=root / "prepared",
                            report_root=evidence_root() / "research")
                        submitted["prepared_programs"] = {
                            "directory": str(root / "prepared"),
                            "association_sha256": info["association_sha256"]}
                    elif function == SETTER_FUNCTION:
                        raise TraceError(
                            "the vertex-buffer Metal observation requires "
                            "--prepared-association")
                    if problems := _metal_scope_problems(submitted):
                        raise TraceError(", ".join(problems))
                elif mode == "gl-live" and (problems := _gl_admission_problems(submitted)):
                    raise TraceError(", ".join(problems))
                submitted_bytes = _request_bytes(submitted)
                _, admission = artifacts.snapshot(
                    candidate, submitted, submitted_bytes, root, mode=mode)
                config_bytes = None
                if mode == "metal-live":
                    config_bytes = _request_bytes(_metal_config(submitted, admission))
                effective = _derive_effective(submitted, admission, config_bytes)
                effective_bytes = _request_bytes(effective)
                admission = artifacts.finalize(admission, effective_bytes)
                if mode == "metal-live":
                    (root / "metal-live-config.json").write_bytes(config_bytes)
                (root / "submitted-request.json").write_bytes(submitted_bytes)
                (root / "artifact-admission.json").write_text(
                    json.dumps(admission, indent=2, sort_keys=True) + "\n")
            else:
                effective = {**session["launch_request"], **selectors}
                effective_bytes = _request_bytes(effective)
            remaining, deadline = live_session.budget(session["deadline"],
                                                      session["limit"])
            if remaining < 15:
                raise TraceError("the bounded session closed during preparation")
            # The execution owner is about to be invoked: attempt is established
            # and settlement is unknown until an authoritative receipt refines it.
            state["started"] = True
            state["settled"] = False
            try:
                observation, request, destination = original_process.run(
                    SCRIPT, effective, exe=exe, timeout=remaining,
                    out=native, deadline=deadline,
                    lease_fds=session["lease_fds"])
            finally:
                _settlement(native, state)
            if not state["started"]:
                raise TraceError("the launch did not start")
            if not state["settled"]:
                raise TraceError(
                    "the original process could not be verified as settled")
            if (native / "request.json").read_bytes() != effective_bytes:
                raise TraceError("the executed request is not the retained effective request")
        if trusted:
            _retain_acquisition(root, mode)
            # The trusted boundary is the same admission cold comparison uses.
            admitted = admit_acquisition(root)["observation"]
        else:
            admitted = _admit(observation, request, root)
            if mode == "metal-live":
                # A diagnostic observation is still checked against the same
                # retained report semantics; it is never elevated to evidence.
                lifecycle = _document(native / "lifecycle.json") or {}
                record = {
                    "metal_config_sha256": sha256_file(root / "metal-live-config.json"),
                    "metal_report_sha256": sha256_file(root / "metal-report.json")}
                problems: list[str] = []
                _admit_metal(root, request, record, lifecycle, observation, problems)
                if problems:
                    raise TraceError(", ".join(problems))
        admitted["acquisition"] = str(root)
        return admitted
    except (live_session.SessionError, original_process.LaunchError,
            artifacts.Refused, TraceError) as error:
        if not state["started"] and trusted:
            shutil.rmtree(root, ignore_errors=True)
        if isinstance(error, (live_session.SessionError,
                              original_process.LaunchError,
                              artifacts.Refused)):
            raise TraceError(str(error)) from None
        raise


def _document(path: Path) -> dict | None:
    try:
        document = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return document if isinstance(document, dict) else None


def _settlement(native: Path, state: dict) -> None:
    """Refine an attempted launch from the authoritative lifecycle receipt.

    The attempt is already recorded conservatively. Only an explicit
    pre-launch result establishes that no process ran; a missing, malformed or
    incomplete receipt leaves settlement unestablished, which preserves the
    evidence and forbids settings restoration.
    """
    lifecycle = _document(native / "lifecycle.json")
    if lifecycle is None:
        return
    possible = lifecycle.get("launch_possible")
    failed = lifecycle.get("launch_failed")
    if possible is True and failed is False:
        state["settled"] = _settled(lifecycle)
    elif (possible is False and failed is True
          and lifecycle.get("pid") is None and _settled(lifecycle)):
        state["started"] = False
        state["settled"] = True


def _settled(lifecycle: dict | None) -> bool:
    cleanup = (lifecycle or {}).get("cleanup") or {}
    # The debugger owns the child in this route; the process owner establishes
    # the acquired identity and verified termination (it does not reap).
    return (cleanup.get("identity_known") is True
            and cleanup.get("terminated") is True)


def _metal_report_problems(report: dict | None, request: dict, pid: int) -> list[str]:
    """Exclusive-Metal initialization evidence at the observed boundary."""
    identity = original_process.metal_report_identity(
        report, pid,
        {"executable": {"sha256": request["executable_sha256"]},
         "library": {"sha256": request["library"]["sha256"]}},
        request["metal"]["config_sha256"])
    if identity is not None:
        return [identity]
    problems = []
    if (report.get("status"), report.get("phase")) != ("initialized", "after_init"):
        problems.append("the native Metal report did not establish initialization")
    for key in ("executable_identity_verified", "init_attempted", "init_succeeded",
                "handoff_verified", "context_active"):
        if report.get(key) is not True:
            problems.append(f"native Metal {key} is not established")
    if report.get("shutdown_entered") is not False or \
            report.get("shutdown_completed") is not False or \
            report.get("terminal_failure") is not False:
        problems.append("the native Metal report contains a contradictory terminal state")
    if report.get("boundary_kind") is not None or report.get("boundary") is not None:
        problems.append("the native Metal session stopped before the observed invocation")
    for key in ("gl_trap_count", "prohibited_gl_count", "invariant_failure_count",
                "premature_stop_count"):
        if type(report.get(key)) is not int or report[key] != 0:
            problems.append(f"native Metal {key} is not zero")
    if not original_process._metal_events_ok(report, "initialized", None, None):
        problems.append("native Metal milestone order does not witness initialization")
    if not original_process._init_witness_ok(report.get("init_witness")):
        problems.append("the native Metal initialization witness is missing or invalid")
    try:
        rva = int(request.get("rva"), 16)
    except (TypeError, ValueError):
        rva = None
    scope = METAL_SCOPES.get(
        (request.get("function"), rva,
         (request.get("replacement") or {}).get("symbol")))
    if scope == "continuation":
        # The function observer kills the process after the selected return, so
        # the report is the committed-clear state, not a terminal guard. Verify
        # the integration clear with the existing evidence predicate.
        if report.get("checkpoint_reached") is not True:
            problems.append("the Metal setter observation has no committed clear")
        else:
            original_process._checkpoint_evidence(
                report, Path(request["metal"]["config_path"]).parent, problems,
                allow_historical=False)
        events = report.get("events") or []
        kinds = [event.get("kind") for event in events if isinstance(event, dict)]
        init = next((i for i, kind in enumerate(kinds) if kind == "init_success"), None)
        committed = next((i for i, event in enumerate(events)
                          if isinstance(event, dict) and init is not None and i > init
                          and event.get("kind") == "checkpoint_committed"
                          and event.get("symbol") == "_GfxClear"
                          and event.get("rva") == 0x15EA552), None)
        if committed is None:
            problems.append("the Metal setter observation has no committed clear "
                            "after initialization")
    return problems


def _retain_acquisition(root: Path, mode: str) -> None:
    """Bind the documents this acquisition retained to one identity."""
    native = root / "native"
    restoration = root / "display-restoration.json"
    record = {
        "format": 1, "kind": "native-trace", "mode": mode,
        "request_sha256": sha256_bytes((native / "request.json").read_bytes()),
        "observation_sha256": sha256_file(native / "observation.json"),
        "lifecycle_sha256": sha256_file(native / "lifecycle.json"),
        "restoration_sha256": sha256_file(restoration),
    }
    if mode == "metal-live":
        record["metal_config_sha256"] = sha256_file(root / "metal-live-config.json")
        record["metal_report_sha256"] = sha256_file(root / "metal-report.json")
    (root / "acquisition.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n")


def resolve_dispatch(read, image_base: int, rva: int, replacement: int) -> dict:
    """Follow the installed entry jump through the maintained relay encoding.

    The maintained patcher rewrites the original entry with ``E9 rel32`` plus
    NOP padding and, when the replacement is beyond a rel32, encodes an absolute
    near relay as ``FF 25 00000000 <address>``. Only those two forms decode.
    """
    address = image_base + rva
    entry = read(address, 6) or b""
    record = {"entry_bytes": entry.hex() if len(entry) == 6 else None,
              "relay_bytes": None, "hops": [address], "target": None}
    if (len(entry) != 6 or entry[0] != 0xE9 or entry[5] != 0x90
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


def admit_observation(directory: Path, *, invocation: int | None = None
                      ) -> tuple[dict, dict]:
    """Load and admit one retained observation document for diagnostics."""
    directory = Path(directory)
    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    observation = json.loads((directory / "observation.json").read_text(encoding="utf-8"))
    root = directory.parent if (directory.parent / "artifacts").is_dir() else directory
    return _admit(observation, request, root, selected=invocation), request


def _admit_metal(directory: Path, request: dict, record: dict, lifecycle: dict,
                 observation: dict, problems: list[str]) -> None:
    """The retained native Metal configuration, report and initialization state."""
    pid = lifecycle.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        problems.append("the M acquisition has no retained process identity")
        return
    if observation.get("pid") != pid:
        problems.append("the M observation and lifecycle disagree on the process")
        return
    config_path = Path(request["metal"]["config_path"])
    report_path = Path(request["metal"]["report_path"])
    config_bytes = _admitted_bytes(config_path, directory)
    report_bytes = _admitted_bytes(report_path, directory)
    if sha256_bytes(config_bytes) != request["metal"]["config_sha256"] or \
            sha256_bytes(config_bytes) != record.get("metal_config_sha256"):
        problems.append("the retained Metal configuration does not match its identity")
    if sha256_bytes(report_bytes) != record.get("metal_report_sha256"):
        problems.append("the retained Metal report does not match its acquisition digest")
    config = _parse(config_bytes, "Metal configuration")
    if config != _metal_config(request, {"library": request["library"]}) or \
            request["environment"].get("EU4_METAL_LIVE_CONFIG") != str(config_path):
        problems.append("the retained Metal configuration is not the executed one")
    prepared = request.get("prepared_programs")
    if prepared is not None:
        from tools import capture
        try:
            prepared_dir = Path(prepared["directory"]).resolve(strict=True)
            if directory not in prepared_dir.parents:
                problems.append("the prepared association snapshot is outside the acquisition")
            elif (info := capture.prepared_association(
                    prepared_dir, report_root=evidence_root() / "research")
                  )["association_sha256"] != prepared["association_sha256"]:
                problems.append("the prepared association snapshot identity differs")
        except (capture.CaptureError, KeyError, OSError, EvidenceError) as error:
            problems.append(f"the prepared association snapshot is inadmissible: {error}")
    report = _parse(report_bytes, "Metal report")
    problems.extend(_metal_report_problems(report, request, pid))


def admit_acquisition(directory: Path | str) -> dict:
    """Admit one retained acquisition as a trusted live observation."""
    research = evidence_root() / "research"
    if research.is_symlink() or not research.is_dir():
        raise TraceError("the retained research destination is not a directory")
    research = research.resolve(strict=True)
    directory = Path(directory)
    if directory.is_symlink():
        raise TraceError("a retained acquisition is not a symlink")
    try:
        directory = directory.resolve(strict=True)
    except OSError as error:
        raise TraceError(f"the retained acquisition is unavailable: {error}") from None
    if not directory.is_dir() or research not in directory.parents:
        raise TraceError("the acquisition is not retained evidence")
    record = _admitted_json(directory / "acquisition.json", directory)
    if (not isinstance(record, dict) or record.get("format") != 1
            or record.get("kind") != "native-trace" or record.get("mode") not in MODES):
        raise TraceError("the acquisition record is not a supported native trace")
    native = directory / "native"
    documents = {
        "request_sha256": _admitted_bytes(native / "request.json", directory),
        "observation_sha256": _admitted_bytes(native / "observation.json", directory),
        "lifecycle_sha256": _admitted_bytes(native / "lifecycle.json", directory),
        "restoration_sha256": _admitted_bytes(directory / "display-restoration.json",
                                              directory),
    }
    for name, data in documents.items():
        if sha256_bytes(data) != record.get(name):
            raise TraceError(f"the retained {name[:-7]} does not match its acquisition digest")
    request = _parse(documents["request_sha256"], "request")
    observation = _parse(documents["observation_sha256"], "observation")
    lifecycle = _parse(documents["lifecycle_sha256"], "lifecycle")
    restoration = _parse(documents["restoration_sha256"], "restoration")
    mode = ("metal-live" if "metal" in request
            else "gl-live" if candidate_binding(request) is not None else "gl")
    if record.get("mode") != mode:
        raise TraceError("the acquisition record mode disagrees with its request")
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    if request.get("executable_sha256") != target.get("sha256"):
        raise TraceError("the acquisition did not execute the pinned original executable")
    expected_tier = ("authentic-candidate" if mode != "gl"
                     else "authentic-original")
    if observation.get("evidence_tier") != expected_tier:
        raise TraceError(f"the observation is not {expected_tier} evidence")
    problems: list[str] = []
    if mode == "metal-live":
        scope = _metal_admission_problems(request)
        if scope:
            raise TraceError(", ".join(scope))
    elif mode == "gl-live":
        scope = _gl_admission_problems(request)
        if scope:
            raise TraceError(", ".join(scope))
    if mode in ("gl-live", "metal-live"):
        if artifacts.verify(directory, request, record.get("request_sha256"), problems,
                            modes=(mode,), derive=_derive_effective) is None \
                and not problems:
            problems.append("the candidate admission record is missing")
        if mode == "metal-live":
            _admit_metal(directory, request, record, lifecycle, observation, problems)
    elif (directory / "artifact-admission.json").exists():
        problems.append("an original acquisition carries a candidate admission record")
    if not _settled(lifecycle) or lifecycle.get("launch_possible") is not True \
            or lifecycle.get("launch_failed") is not False:
        problems.append("the acquisition did not establish clean process settlement")
    settings = (lifecycle or {}).get("settings") or {}
    if settings.get("restored") is not True:
        problems.append("the acquisition did not restore the original settings")
    if not isinstance(restoration, dict) or restoration.get("restored") is not True \
            or (restoration.get("primary") or {}).get("restored") is not True \
            or (restoration.get("alternate") or {}).get("restored") is not True:
        problems.append("the acquisition did not establish display restoration")
    if problems:
        raise TraceError(", ".join(problems))
    return {"observation": _admit(observation, request, directory,
                                  verified_artifact=True),
            "request": request, "record": record, "path": str(directory)}


def _admitted_bytes(path: Path, directory: Path) -> bytes:
    try:
        return admitted_output_file(path, directory).read_bytes()
    except (EvidenceError, OSError) as error:
        raise TraceError(f"the required document is inadmissible: {error}") from None


def _admitted_json(path: Path, directory: Path) -> dict:
    return _parse(_admitted_bytes(path, directory), path.name)


def _parse(data: bytes, name: str) -> dict:
    try:
        document = json.loads(data)
    except ValueError as error:
        raise TraceError(f"the retained {name} is not valid JSON: {error}") from None
    if not isinstance(document, dict):
        raise TraceError(f"the retained {name} is not an object")
    return document


def _admit_invocation(record: dict, request: dict, image_base: int) -> dict:
    """Admission checks for one retained invocation of one acquisition."""
    function = record.get("function") or {}
    candidate = candidate_binding(request)
    expected_frame = candidate["symbol"] if candidate else request["function"]

    def same_symbol(observed, expected):
        # LLDB reports a Mach-O symbol without its leading underscore.
        return (isinstance(observed, str) and isinstance(expected, str)
                and observed.lstrip("_") == expected.lstrip("_"))

    observed_frame = function.get("symbol_name") or function.get("frame")
    if not same_symbol(observed_frame, expected_frame):
        raise TraceError("the observed frame is not the declared function")
    if function.get("entry_rva") != request["rva"]:
        raise TraceError("the observation does not describe the declared RVA")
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
        load = module.get("load_address")
        offset = module.get("symbol_offset")
        if (not isinstance(load, int) or not isinstance(offset, int)
                or frame_pc - load != offset):
            raise TraceError("the observed frame is not the resolved replacement entry")
        dispatch = record.get("dispatch") or {}
        read = _retained_reader(dispatch)
        if read is None:
            raise TraceError("the installed entry bytes were not retained")
        resolved = resolve_dispatch(read, image_base, int(request["rva"], 16), frame_pc)
        if (resolved["target"] != frame_pc
                or resolved["hops"] != dispatch.get("hops")
                or resolved["entry_bytes"] != dispatch.get("entry_bytes")
                or resolved["relay_bytes"] != dispatch.get("relay_bytes")):
            raise TraceError(
                "the retained entry bytes do not resolve to the observed replacement")
    elif (not isinstance(function.get("frame_pc"), int)
          or function["frame_pc"] - image_base != int(request["rva"], 16)):
        raise TraceError("the observed entry does not match the declared RVA")
    registers = record.get("registers") or {}
    if (not isinstance(registers.get("entry"), dict)
            or not isinstance(registers.get("exit"), dict)):
        raise TraceError("the trace has no register observations")
    for selector in request.get("registers", ()):
        for phase in ("entry", "exit"):
            value = registers[phase].get(selector)
            if not isinstance(value, int) or isinstance(value, bool):
                raise TraceError(
                    f"the {selector} {phase} register was not observed")
    if record.get("returned") is not True:
        raise TraceError("the function did not return to the caller")
    return_address = record.get("return_address")
    return_pc = record.get("return_pc")
    if (not isinstance(return_address, int) or not isinstance(return_pc, int)
            or return_address != return_pc):
        raise TraceError("the traced invocation did not return to the expected boundary")
    thread_id = record.get("thread_id")
    return_thread_id = record.get("return_thread_id")
    if (not isinstance(thread_id, int) or not isinstance(return_thread_id, int)
            or thread_id != return_thread_id):
        raise TraceError("the return was observed on a different thread")
    entry_rsp = record.get("entry_rsp")
    exit_rsp = record.get("exit_rsp")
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
            if observed.get("bytes") is None:
                # An exit-phase region whose payload was not readable is a
                # complete observation of the *absence*; the function contract
                # classifies it (a null return is consequential, a non-null
                # return without its payload is incomplete).
                if selector.get("phase") == "exit" and phase == "exit":
                    if not isinstance(observed.get("address"), int):
                        raise TraceError(
                            f"the {selector['name']} {phase} payload has no identity")
                    continue
                raise TraceError(
                    f"the {selector['name']} {phase} payload was not observed")
            if not isinstance(observed.get("address"), int):
                raise TraceError(
                    f"the {selector['name']} {phase} payload has no identity")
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
    _admit_display(record, request)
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
    if original_process._library_uuid(retained) != candidate.get("uuid"):
        raise TraceError("the retained artifact is not the observed module")


def _admit_display(record: dict, request: dict) -> None:
    """Display isolation and placement observations for one admitted record."""
    display = request.get("display") or {}
    loaded = record.get("loaded_libraries")
    if not isinstance(loaded, dict):
        raise TraceError("the trace did not observe the loaded isolation libraries")
    for role, expected, digest, uuid in (
            ("placement", display.get("placement_library"),
             display.get("placement_library_sha256"),
             display.get("placement_library_uuid")),
            ("isolation", display.get("isolation_library"),
             display.get("isolation_library_sha256"),
             display.get("isolation_library_uuid"))):
        library = loaded.get(role)
        if (not isinstance(library, dict) or library.get("valid") is not True or
                library.get("path") != expected or
                not isinstance(library.get("uuid"), str) or not library["uuid"]):
            raise TraceError(f"the {role} library was not observed as loaded")
        if uuid is not None and library["uuid"] != uuid:
            raise TraceError(
                f"the loaded {role} library UUID does not match the approved library")
        try:
            observed_digest = sha256_file(Path(library["path"]))
        except OSError:
            raise TraceError(
                f"the loaded {role} library cannot be re-identified") from None
        if digest is not None and observed_digest != digest:
            raise TraceError(
                f"the loaded {role} library does not match the supplied library")
    if display.get("window_probe") is not None:
        window = record.get("window_observation")
        if not isinstance(window, dict):
            raise TraceError("the trace did not observe the window placement")
        if window.get("ok") is not True:
            raise TraceError("the window placement checks did not all hold")
        if window.get("on_display") is not True:
            raise TraceError("the game window is not on the qualified display")
        if window.get("frontmost_is_target") is not False:
            raise TraceError("the game window is frontmost during acquisition")


def _admit(observation: dict, request: dict, destination: Path,
           selected: int | None = None, verified_artifact: bool = False) -> dict:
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
    _admit_provenance(observation, request, destination, verified_artifact)
    if status in ("incomplete", "no-invocation", "unknown-function",
                  "launch-failed"):
        return observation
    retained = observation.get("invocations")
    if not isinstance(retained, list) or not retained:
        if isinstance(retained, list):
            retained = [observation]
        else:
            raise TraceError("the trace retains no invocation list")
    elif (len(retained) == 1 and isinstance(retained[0], dict)
          and "function" not in retained[0] and "registers" not in retained[0]):
        retained = [observation]
    image_base = observation.get("image_base")
    if not isinstance(image_base, int):
        raise TraceError("the trace has no loaded image base")
    admitted = [_admit_invocation(record, request, image_base)
                for record in retained]
    identities = [record.get("invocation") for record in admitted]
    for identity in identities:
        if (not isinstance(identity, int) or isinstance(identity, bool)
                or identity <= 0):
            raise TraceError("a retained invocation has no positive identity")
    if len(identities) != len(set(identities)):
        raise TraceError("the retained invocations have duplicate identities")
    requested_first = request.get("invocation", 1)
    requested_count = request.get("count", 1)
    interval = set(range(requested_first, requested_first + requested_count))
    for identity in identities:
        if identity not in interval:
            raise TraceError(
                f"invocation {identity} is outside the requested interval")
    requested = selected if selected is not None else requested_first
    if requested not in interval:
        raise TraceError("the selected invocation is outside the requested interval")
    chosen = next((record for record in admitted
                   if record.get("invocation") == requested), None)
    if chosen is None:
        raise TraceError(
            "the requested invocation was not captured or admitted; "
            f"available: {sorted(identities)}")
    observation.update(chosen)
    observation["invocations"] = [dict(record) for record in admitted]
    admitted_identities = {record.get("invocation") for record in admitted}
    observation["admission"] = {
        "requested_invocation": requested_first,
        "requested_count": requested_count,
        "captured": len(retained),
        "admitted": len(admitted),
        "selected": chosen.get("invocation"),
        "complete": interval <= admitted_identities,
    }
    observation["status"] = "observed"
    observation["image_base"] = image_base
    observation["return_address"] = observation.get("return_address")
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
    parser.add_argument("--prepared-association", type=Path,
                        help="admitted prepared program association for the Metal setter")
    parser.add_argument("--invocation", type=int, default=1,
                        help="1-based matching invocation to capture")
    parser.add_argument("--count", type=int, default=1,
                        help="bounded number of consecutive invocations to capture")
    parser.add_argument("--out", type=Path,
                        help="fresh diagnostic destination instead of retained evidence")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if not arguments.observe_memory:
        print("trace: at least one --observe-memory selector is required",
              file=sys.stderr)
        return 2
    try:
        binding = json.loads(arguments.operator)
    except ValueError as error:
        print(f"trace: the operator envelope is not valid JSON: {error}",
              file=sys.stderr)
        return 2
    if not isinstance(binding, dict):
        print("trace: the operator envelope is not an object", file=sys.stderr)
        return 2
    bound = binding.get("candidate")
    candidate = None
    if arguments.mode in ("gl-live", "metal-live"):
        symbol = arguments.replacement_symbol
        if not isinstance(bound, dict) or not isinstance(symbol, str) or not symbol:
            print(f"trace: {arguments.mode} requires the operator-bound candidate "
                  "output and --replacement-symbol", file=sys.stderr)
            return 2
        candidate = {**bound, "symbol": symbol,
                     "role": binding.get("candidateRole")}
    elif bound is not None or arguments.replacement_symbol is not None:
        print("trace: a candidate binding requires a candidate mode", file=sys.stderr)
        return 2
    try:
        observation = observe(
            binding, arguments.function, arguments.rva,
            registers=arguments.registers or list(DEFAULT_REGISTERS),
            memory=arguments.observe_memory, mode=arguments.mode,
            candidate=candidate, invocation=arguments.invocation,
            count=arguments.count, out=arguments.out,
            prepared_association=arguments.prepared_association)
    except (TraceError, EvidenceError, OSError, ValueError) as error:
        print(f"trace: {error}", file=sys.stderr)
        return 2
    print(json.dumps(observation, indent=2, sort_keys=True))
    return 0 if observation["status"] == "observed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
