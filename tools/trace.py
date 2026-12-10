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
from tempfile import mkdtemp
import re
import shutil
import sys

from tools import original_process
from tools.evidence import EvidenceError, root, sha256_file

TARGET = original_process.TARGET
SCRIPT = Path(__file__).resolve().parent / "trace/function_trace.py"
DEFAULT_REGISTERS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbp",
                     "rsp", "rip")
_SHA = re.compile(r"[0-9a-f]{64}")


class TraceError(RuntimeError):
    """The live request is invalid or a prerequisite is missing."""


def _memory_spec(value: str) -> dict:
    """Parse `name[@entry|@exit]=source:offset:size[:indirect]`.

    The phase selects where the region is resolved: `entry` and `both` read the
    declared registers at function entry, `exit` resolves from the return
    registers (a newly allocated object only exists there).
    """
    if "=" not in value:
        raise argparse.ArgumentTypeError("memory selector must be name=source:offset:size[:indirect]")
    name, selector = value.split("=", 1)
    phase = "both"
    if "@" in name:
        name, phase = name.split("@", 1)
        if phase not in ("entry", "exit"):
            raise argparse.ArgumentTypeError("memory selector phase must be @entry or @exit")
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


def observe(exe: Path, function: str, rva: str, *, registers: list[str],
            memory: list[dict], placement: Path, isolate: Path,
            window_pos: str, display_name: str, display_id: str,
            window_size: str, margin: str, display_origin: str,
            display_size: str, window_probe: Path | None, timeout: float,
            out: Path, invocation: int = 1, count: int = 1,
            candidate: dict | None = None) -> dict:
    """Launch the original through the shared owner and capture one invocation.

    With a candidate binding the same launch inserts the admitted reconstructed
    library snapshot, and the observation is taken at the declared replacement
    symbol in that module instead of at the original entry.
    """
    snapshot_root = None
    try:
        request = original_process.prepare(
            exe=exe, placement=placement, isolate=isolate,
            window_pos=window_pos, display_name=display_name,
            display_id=display_id, window_size=window_size, margin=margin,
            display_origin=display_origin, display_size=display_size,
            window_probe=window_probe)
        if window_probe is None:
            raise TraceError(
                "the trace requires the placement probe for verified isolation")
        if candidate is not None:
            request["candidate"], snapshot_root = _candidate_binding(request, candidate)
        request.update({"function": function, "rva": rva,
                        "registers": registers, "memory": memory,
                        "timeout": timeout, "invocation": max(1, int(invocation)),
                        "count": min(64, max(1, int(count)))})
        observation, request, destination = original_process.run(
            SCRIPT, request, exe=exe, timeout=timeout, out=out)
        binding = request.get("candidate")
        if binding is not None:
            retained = destination / binding["retained"]
            retained.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(binding["library"], retained)
            if sha256_file(retained) != binding["sha256"]:
                raise TraceError(
                    "the retained candidate artifact is not the executed snapshot")
    except original_process.LaunchError as error:
        raise TraceError(str(error)) from None
    finally:
        if snapshot_root is not None:
            shutil.rmtree(snapshot_root, ignore_errors=True)
    try:
        return _admit(observation, request, destination)
    except TraceError as error:
        raise TraceError(
            f"{error}; LLDB diagnostics in {destination / 'lldb.log'}") from None


def _candidate_binding(request: dict, candidate: dict) -> tuple[dict, Path]:
    """Admit one reconstructed candidate library as an immutable run snapshot."""
    library = Path(candidate["library"]).expanduser().resolve()
    symbol = candidate.get("symbol")
    if not library.is_file():
        raise TraceError("the candidate library is not a file")
    if not isinstance(symbol, str) or not symbol:
        raise TraceError("the replacement symbol is absent")
    sources = {
        (request.get("display") or {}).get("placement_library"),
        (request.get("display") or {}).get("isolation_library"),
        request["executable"],
    }
    if str(library) in sources:
        raise TraceError("the candidate library is not a distinct executable input")
    root = Path(mkdtemp(prefix="eu4-live-candidate-")).resolve()
    snapshot = root / library.name
    shutil.copyfile(library, snapshot)
    digest = sha256_file(snapshot)
    if digest != sha256_file(library):
        raise TraceError("the candidate library snapshot is not identical")
    request["environment"]["DYLD_INSERT_LIBRARIES"] += f":{snapshot}"
    request["environment"].update(candidate.get("environment") or {})
    # The reconstructed library activates only for the admitted executable.
    request["environment"]["EU4_GL_LIVE_EXECUTABLE_SHA256"] = request["executable_sha256"]
    binding = {"library": str(snapshot), "sha256": digest, "symbol": symbol,
               "retained": f"artifacts/{library.name}"}
    return binding, root


def resolve_dispatch(read, image_base: int, rva: int, replacement: int,
                     limit: int = 4) -> dict:
    """Follow the installed original-entry jump chain to the replacement.

    ``read(address, size)`` returns the mapped bytes or None. A replacement
    further than a rel32 reaches is entered through an absolute near relay, so
    the observed replacement may be two hops from the patched entry.
    """
    address = image_base + rva
    hops, entry = [address], None
    for _ in range(limit):
        data = read(address, 14)
        if not data or len(data) < 6:
            break
        if entry is None:
            entry = data[:6].hex()
        if data[0] in (0xE8, 0xE9):
            address += 5 + int.from_bytes(data[1:5], "little", signed=True)
        elif data[0] == 0xFF and data[1] == 0x25 and len(data) == 14:
            address = int.from_bytes(data[6:14], "little")
        else:
            break
        hops.append(address)
        if address == replacement:
            return {"entry_bytes": entry, "hops": hops, "target": address}
    return {"entry_bytes": entry, "hops": hops, "target": None}


def admit_observation(directory: Path, *, invocation: int | None = None
                      ) -> tuple[dict, dict]:
    """Load and admit one retained authentic acquisition artifact.

    An explicit ``invocation`` selects one of the retained invocations; the
    request's own selection is used otherwise.
    """
    destination = Path(directory)
    request = json.loads((destination / "request.json").read_text(encoding="utf-8"))
    observation = json.loads((destination / "observation.json").read_text(encoding="utf-8"))
    # The original request is retained; an explicit selector is admission-time.
    return _admit(observation, request, destination, selected=invocation), request


def _admit_invocation(record: dict, request: dict, image_base: int) -> dict:
    """Admission checks for one retained invocation of one acquisition."""
    function = record.get("function") or {}
    candidate = request.get("candidate")
    expected_frame = candidate["symbol"] if candidate else request["function"]
    if function.get("frame") != expected_frame:
        raise TraceError("the observed frame is not the declared function")
    if function.get("entry_rva") != request["rva"]:
        raise TraceError("the observation does not describe the declared RVA")
    if candidate is not None:
        # A replacement is observed in its own module; the patched original
        # entry must independently resolve to that exact observed address.
        module = record.get("module") or {}
        if module.get("path") != candidate["library"]:
            raise TraceError(
                "the observed replacement is not in the admitted candidate module")
        if (record.get("dispatch") or {}).get("target") != function.get("frame_pc"):
            raise TraceError(
                "the patched original entry does not dispatch to the observed replacement")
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
        description="Capture one bounded authentic original-function observation.")
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--function", required=True,
                        help="LLDB symbol name, e.g. GfxSetConstantBuffer")
    parser.add_argument("--rva", required=True, type=_hex_rva)
    parser.add_argument("--observe-register", action="append", dest="registers",
                        help="register name; defaults to the ABI register set")
    parser.add_argument("--observe-memory", action="append", type=_memory_spec,
                        default=[], metavar="NAME=SOURCE:OFFSET:SIZE[:indirect]")
    parser.add_argument("--placement-lib", required=True, type=Path)
    parser.add_argument("--isolate-lib", required=True, type=Path)
    parser.add_argument("--window-pos", required=True)
    parser.add_argument("--display-name", default="EU4 Test")
    parser.add_argument("--display-id", default="8")
    parser.add_argument("--window-size", default="1728x1117")
    parser.add_argument("--margin", default="27")
    parser.add_argument("--display-origin", default="1728,0")
    parser.add_argument("--display-size", default="1920x1200")
    parser.add_argument("--window-probe", type=Path,
                        help="operator-built placement probe (eu4-window-probe)")
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--invocation", type=int, default=1,
                        help="1-based matching invocation to capture")
    parser.add_argument("--count", type=int, default=1,
                        help="bounded number of consecutive invocations to capture")
    parser.add_argument("--out", required=True, type=Path,
                        help="fresh observation directory")
    parser.add_argument("--candidate-lib", type=Path,
                        help="reconstructed live library observed instead of the original")
    parser.add_argument("--replacement-symbol",
                        help="replacement symbol in the candidate library")
    parser.add_argument("--candidate-env", action="append", default=[],
                        metavar="KEY=VALUE",
                        help="environment entry for the candidate configuration")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if not arguments.observe_memory:
        print("trace: at least one --observe-memory selector is required",
              file=sys.stderr)
        return 2
    candidate = None
    if arguments.candidate_lib is not None or arguments.replacement_symbol is not None:
        if arguments.candidate_lib is None or arguments.replacement_symbol is None:
            print("trace: a candidate needs both --candidate-lib and "
                  "--replacement-symbol", file=sys.stderr)
            return 2
        environment = {}
        for entry in arguments.candidate_env:
            key, separator, value = entry.partition("=")
            if not key or not separator:
                print(f"trace: invalid --candidate-env {entry!r}", file=sys.stderr)
                return 2
            environment[key] = value
        candidate = {"library": arguments.candidate_lib,
                     "symbol": arguments.replacement_symbol,
                     "environment": environment}
    try:
        observation = observe(
            arguments.exe, arguments.function, arguments.rva,
            registers=arguments.registers or list(DEFAULT_REGISTERS),
            memory=arguments.observe_memory,
            placement=arguments.placement_lib, isolate=arguments.isolate_lib,
            window_pos=arguments.window_pos, display_name=arguments.display_name,
            display_id=arguments.display_id, window_size=arguments.window_size,
            margin=arguments.margin, display_origin=arguments.display_origin,
            display_size=arguments.display_size,
            window_probe=arguments.window_probe, timeout=arguments.timeout,
            out=arguments.out, invocation=arguments.invocation,
            count=arguments.count, candidate=candidate)
    except (TraceError, EvidenceError, OSError, ValueError) as error:
        print(f"trace: {error}", file=sys.stderr)
        return 2
    print(json.dumps(observation, indent=2, sort_keys=True))
    return 0 if observation["status"] == "observed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
