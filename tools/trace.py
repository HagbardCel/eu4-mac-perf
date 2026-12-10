"""Bounded native observation of one function through LLDB.

Operator-authorized live tool. The caller supplies the pinned executable, the
LLDB function symbol, its RVA, the display isolation libraries and the
observation selectors. The result is an authentic-original observation of one
invocation, not qualification. A candidate binding observes the declared
replacement inside an admitted reconstructed library snapshot instead; that is
candidate evidence, and the patched original entry must independently resolve
to the observed replacement.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

from tools import candidate as artifacts
from tools import live_session
from tools import original_process
from tools.evidence import (EvidenceError, root as evidence_root, sha256_bytes,
                            sha256_file)

TARGET = original_process.TARGET
SCRIPT = Path(__file__).resolve().parent / "trace/function_trace.py"
DEFAULT_REGISTERS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbp",
                     "rsp", "rip")


class TraceError(RuntimeError):
    """The live request is invalid or a prerequisite is missing."""


def _memory_spec(value: str) -> dict:
    """Parse `name[@exit]=source:offset:size[:indirect]`.

    A region is resolved from the entry registers and read before and after the
    call. `@exit` instead resolves it from the return registers, for an object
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


def observe(binding: dict, function: str, rva: str, *, registers: list[str],
            memory: list[dict], mode: str = "gl", candidate: dict | None = None,
            invocation: int = 1, count: int = 1, out: Path | None = None) -> dict:
    """Run one operator-enveloped authentic launch and observe one invocation.

    The acquisition is retained under the external research destination. With
    ``mode == "gl-live"`` the operator-bound candidate output is admitted as the
    immutable snapshot the process executes, and the observation is taken at
    the declared replacement symbol in that module. ``out`` names a diagnostic
    destination instead and is not a trusted acquisition.
    """
    exe = Path(binding["files"]["exe"][0])
    if mode not in ("gl", "gl-live"):
        raise TraceError(f"mode {mode!r} is not an admitted trace configuration")
    if (mode == "gl-live") != (candidate is not None):
        raise TraceError("gl-live requires exactly one operator-bound candidate output")
    symbol = (candidate or {}).get("symbol")
    retained = out is None
    root = (artifacts.retained_root("dsh-trace-", candidate) if retained
            else Path(out).expanduser().resolve())
    native = root / "native"
    launched = False
    state = {"terminated": False}
    try:
        with live_session.bounded(binding, root=root,
                                  terminated=lambda: state["terminated"]) as session:
            request = dict(session["launch_request"])
            if candidate is not None:
                source = Path(candidate["path"]).expanduser().resolve()
                if not source.is_file():
                    raise TraceError("the candidate library is not a file")
                submitted = {**request,
                             "library": {"path": str(source),
                                         "sha256": sha256_file(source)}}
                submitted_bytes = _request_bytes(submitted)
                library, record = artifacts.snapshot(
                    candidate, submitted, submitted_bytes, root, mode=mode)
                request = {**submitted, "library": library}
                effective_bytes = _request_bytes(request)
                record = artifacts.finalize(record, effective_bytes)
                (root / "submitted-request.json").write_bytes(submitted_bytes)
                (root / "artifact-admission.json").write_text(
                    json.dumps(record, indent=2, sort_keys=True) + "\n")
                request["environment"]["DYLD_INSERT_LIBRARIES"] += f":{library['path']}"
                # The reconstructed library activates only for the admitted executable.
                request["environment"]["EU4_GL_LIVE_EXECUTABLE_SHA256"] = \
                    request["executable_sha256"]
                request["candidate"] = {
                    "library": library["path"], "sha256": library["sha256"],
                    "symbol": symbol,
                    "uuid": original_process._library_uuid(Path(library["path"]))}
            request.update({"function": function, "rva": rva,
                            "registers": registers, "memory": memory,
                            "timeout": session["limit"],
                            "invocation": max(1, int(invocation)),
                            "count": min(64, max(1, int(count)))})
            observation, request, destination = original_process.run(
                SCRIPT, request, exe=exe, timeout=session["limit"], out=native)
            launched = True
            state["terminated"] = observation.get("killed") is True
            admitted = _admit(observation, request, root)
        if retained:
            _retain_acquisition(root, request, state, session)
    except live_session.SessionError as error:
        raise TraceError(str(error)) from None
    except original_process.LaunchError as error:
        raise TraceError(str(error)) from None
    finally:
        if not launched:
            shutil.rmtree(root, ignore_errors=True)
    return admitted


def _request_bytes(request: dict) -> bytes:
    return (json.dumps(request, indent=2, sort_keys=True) + "\n").encode()


def _retain_acquisition(root: Path, request: dict, state: dict,
                        session: dict) -> None:
    """Retain the per-run record the trusted comparator admits."""
    native = root / "native"
    restoration = root / "display-restoration.json"
    record = {
        "format": 1, "kind": "native-trace",
        "mode": "gl-live" if request.get("candidate") is not None else "gl",
        "evidence_class": "candidate" if request.get("candidate") is not None else "original",
        "executable": {"path": request["executable"],
                       "sha256": request["executable_sha256"]},
        "request_sha256": sha256_file(native / "request.json"),
        "observation_sha256": sha256_file(native / "observation.json"),
        "invocation": request["invocation"], "count": request["count"],
        "candidate": request.get("candidate"),
        "restored": session.get("restored") is True,
        "restoration_sha256": sha256_file(restoration) if restoration.is_file() else None,
    }
    (root / "acquisition.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n")
    del state


def resolve_dispatch(read, image_base: int, rva: int, replacement: int) -> dict:
    """Follow the installed entry jump through the maintained relay encoding.

    The maintained patcher rewrites the original entry with ``E9 rel32`` and,
    when the replacement is beyond a rel32, encodes an absolute near relay as
    ``FF 25 00000000 <address>``. Only those two forms are decoded.
    """
    address = image_base + rva
    entry = read(address, 6) or b""
    record = {"entry_bytes": entry.hex() if len(entry) == 6 else None,
              "relay_bytes": None, "hops": [address], "target": None}
    if len(entry) != 6 or entry[0] != 0xE9 or not isinstance(replacement, int) \
            or replacement <= 0:
        return record
    target = address + 5 + int.from_bytes(entry[1:5], "little", signed=True)
    record["hops"].append(target)
    if target == replacement:
        record["target"] = target
        return record
    relay = read(target, 14) or b""
    if len(relay) != 14 or relay[0] != 0xFF or relay[1] != 0x25 or relay[2:6] != b"\x00" * 4:
        return record
    record["relay_bytes"] = relay.hex()
    target = int.from_bytes(relay[6:14], "little")
    record["hops"].append(target)
    if target == replacement:
        record["target"] = target
    return record


def admit_observation(directory: Path, *, invocation: int | None = None
                      ) -> tuple[dict, dict]:
    """Load and admit one retained observation document for diagnostics.

    This is the observation-format admission, not the trusted acquisition
    admission used for a scientific correspondence.
    """
    directory = Path(directory)
    request = json.loads((directory / "request.json").read_text(encoding="utf-8"))
    observation = json.loads((directory / "observation.json").read_text(encoding="utf-8"))
    root = directory.parent if (directory.parent / "artifacts").is_dir() else directory
    return _admit(observation, request, root, selected=invocation), request


def admit_acquisition(directory: Path | str) -> dict:
    """Admit one retained acquisition as a trusted live observation.

    Establishes the pinned executable, the execution configuration, the
    evidence tier, the executing candidate artifact, the launch lifecycle, the
    restoration and the observation itself. A candidate-writable directory
    without this record is not a trusted acquisition.
    """
    research = (evidence_root() / "research")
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
    if directory.is_dir() is False or research not in directory.parents:
        raise TraceError("the acquisition is not retained evidence")
    try:
        record = json.loads((directory / "acquisition.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise TraceError(f"the acquisition record is unavailable: {error}") from None
    if not isinstance(record, dict) or record.get("format") != 1 or \
            record.get("kind") != "native-trace" or \
            record.get("mode") not in ("gl", "gl-live"):
        raise TraceError("the acquisition record is not a supported native trace")
    native = directory / "native"
    try:
        request_bytes = (native / "request.json").read_bytes()
        observation_bytes = (native / "observation.json").read_bytes()
        request = json.loads(request_bytes)
        observation = json.loads(observation_bytes)
    except (OSError, ValueError) as error:
        raise TraceError(f"the acquisition documents are unavailable: {error}") from None
    if sha256_bytes(request_bytes) != record.get("request_sha256"):
        raise TraceError("the retained request does not match its acquisition digest")
    if sha256_bytes(observation_bytes) != record.get("observation_sha256"):
        raise TraceError("the retained observation does not match its acquisition digest")
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    executable = request.get("executable_sha256")
    if executable != target.get("sha256"):
        raise TraceError("the acquisition did not execute the pinned original executable")
    if record.get("restored") is not True or record.get("restoration_sha256") is None:
        raise TraceError("the acquisition did not establish display and settings restoration")
    lifecycle = observation.get("cleanup") or {}
    if observation.get("killed") is not True or lifecycle.get("terminated") is not True \
            or lifecycle.get("reaped") is not True:
        raise TraceError("the acquisition did not establish clean process settlement")
    problems: list[str] = []
    if request.get("candidate") is None:
        if record.get("evidence_class") != "original":
            problems.append("an original acquisition is labelled candidate evidence")
    else:
        if record.get("evidence_class") != "candidate":
            problems.append("a candidate acquisition is labelled original evidence")
        admitted = artifacts.verify(directory, request, record.get("request_sha256"),
                                    problems, modes=("gl-live",),
                                    transformed=("library",))
        if admitted is None and not problems:
            problems.append("the candidate admission record is missing")
    if problems:
        raise TraceError(", ".join(problems))
    admitted_observation = _admit(observation, request, directory)
    return {"observation": admitted_observation, "request": request,
            "record": record, "path": str(directory)}


def _admit_invocation(record: dict, request: dict, image_base: int) -> dict:
    """Admission checks for one retained invocation of one acquisition."""
    function = record.get("function") or {}
    candidate = request.get("candidate")
    expected_frame = candidate["symbol"] if candidate else request["function"]
    # The resolved symbol name is exact; LLDB's display name carries the
    # signature and parameter list for unoptimised code.
    observed_frame = function.get("symbol_name") or function.get("frame")
    if observed_frame != expected_frame:
        raise TraceError("the observed frame is not the declared function")
    if function.get("entry_rva") != request["rva"]:
        raise TraceError("the observation does not describe the declared RVA")
    if candidate is not None:
        # A replacement is observed in its own module; the patched original
        # entry must independently resolve to that exact observed address.
        module = record.get("module") or {}
        frame_pc = function.get("frame_pc")
        if not isinstance(frame_pc, int) or isinstance(frame_pc, bool) or frame_pc <= 0:
            raise TraceError("the observed replacement address is not a native address")
        if module.get("path") != candidate["library"]:
            raise TraceError(
                "the observed replacement is not in the admitted candidate module")
        if not isinstance(module.get("uuid"), str) or not module["uuid"]:
            raise TraceError("the observed replacement module has no identity")
        if candidate.get("uuid") is not None and module["uuid"] != candidate["uuid"]:
            raise TraceError("the observed module is not the admitted artifact")
        if (not isinstance(module.get("load_address"), int)
                or not isinstance(module.get("symbol_offset"), int)
                or frame_pc - module["load_address"] != module["symbol_offset"]):
            raise TraceError("the observed frame is not the resolved replacement entry")
        dispatch = record.get("dispatch") or {}
        target = dispatch.get("target")
        if not isinstance(target, int) or isinstance(target, bool) or target <= 0:
            raise TraceError("the installation dispatch target was not observed")
        if target != frame_pc:
            raise TraceError(
                "the patched original entry does not dispatch to the observed replacement")
        if not isinstance(dispatch.get("entry_bytes"), str) or \
                len(dispatch["entry_bytes"]) != 12:
            raise TraceError("the installed entry bytes were not retained")
    elif function.get("frame_pc", -1) - image_base != int(request["rva"], 16):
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
            if selector.get("phase") == "exit" and phase == "entry":
                continue
            observed = values.get(selector["name"])
            if (not isinstance(observed, dict) or
                    not isinstance(observed.get("address"), int) or
                    not isinstance(observed.get("bytes"), str)):
                raise TraceError(
                    f"the trace has no {selector['name']} {phase} memory")
            try:
                payload = bytes.fromhex(observed["bytes"])
            except ValueError:
                raise TraceError(
                    f"the {selector['name']} {phase} payload is not valid hex") from None
            if len(payload) != selector["size"]:
                raise TraceError(
                    f"the {selector['name']} {phase} payload has the wrong extent")
    for selector in request["memory"]:
        # Only a region resolved at entry keeps one identity across the call.
        if selector.get("phase") == "exit":
            continue
        if (memory["entry"][selector["name"]]["address"] !=
                memory["exit"][selector["name"]]["address"]):
            raise TraceError(
                f"the {selector['name']} memory identity changed between entry and exit")
    _admit_display(record, request)
    return record


def _admit_provenance(observation: dict, request: dict, destination: Path) -> None:
    """Original and candidate evidence never substitute for one another.

    A candidate acquisition binds the bytes it executed: the immutable per-run
    snapshot is retained with the observation and re-hashed here. Source context
    alone never establishes that the snapshot was built from it.
    """
    candidate = request.get("candidate")
    tier = observation.get("evidence_tier")
    if candidate is None:
        if tier == "authentic-candidate":
            raise TraceError("candidate provenance on an original request")
        return
    if tier != "authentic-candidate":
        raise TraceError("the replacement observation is not candidate evidence")
    for key in ("library", "sha256", "symbol", "retained"):
        if not isinstance(candidate.get(key), str) or not candidate[key]:
            raise TraceError("the candidate binding is incomplete")
    retained = destination / candidate["retained"]
    if not retained.is_file() or sha256_file(retained) != candidate["sha256"]:
        raise TraceError("the retained candidate artifact is not the admitted snapshot")
    if candidate.get("uuid") is not None and \
            original_process._library_uuid(retained) != candidate["uuid"]:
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
           selected: int | None = None) -> dict:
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
    _admit_provenance(observation, request, destination)
    if status in ("incomplete", "no-invocation", "unknown-function",
                  "launch-failed"):
        return observation
    retained = observation.get("invocations")
    if not isinstance(retained, list) or not retained:
        # The historical single-invocation representation projects the one
        # record at the top level and retains an index-only list.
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
    parser.add_argument("--mode", choices=("gl", "gl-live"), default="gl",
                        help="execution configuration under observation")
    parser.add_argument("--observe-register", action="append", dest="registers",
                        help="register name; defaults to the ABI register set")
    parser.add_argument("--observe-memory", action="append", type=_memory_spec,
                        default=[], metavar="NAME[@exit]=SOURCE:OFFSET:SIZE[:indirect]")
    parser.add_argument("--replacement-symbol",
                        help="replacement symbol in the operator-bound candidate")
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
        print(f"trace: the operator envelope is not valid JSON: {error}", file=sys.stderr)
        return 2
    if not isinstance(binding, dict):
        print("trace: the operator envelope is not an object", file=sys.stderr)
        return 2
    bound = binding.get("candidate")
    candidate = None
    if arguments.mode == "gl-live":
        symbol = arguments.replacement_symbol
        if not isinstance(bound, dict) or not isinstance(symbol, str) or not symbol:
            print("trace: gl-live requires the operator-bound candidate output and "
                  "--replacement-symbol", file=sys.stderr)
            return 2
        candidate = {**bound, "symbol": symbol}
    elif bound is not None or arguments.replacement_symbol is not None:
        print("trace: a candidate binding requires mode gl-live", file=sys.stderr)
        return 2
    try:
        observation = observe(
            binding, arguments.function, arguments.rva,
            registers=arguments.registers or list(DEFAULT_REGISTERS),
            memory=arguments.observe_memory, mode=arguments.mode,
            candidate=candidate, invocation=arguments.invocation,
            count=arguments.count, out=arguments.out)
    except (TraceError, EvidenceError, OSError, ValueError) as error:
        print(f"trace: {error}", file=sys.stderr)
        return 2
    print(json.dumps(observation, indent=2, sort_keys=True))
    return 0 if observation["status"] == "observed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
