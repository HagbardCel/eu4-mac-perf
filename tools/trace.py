"""Bounded native observation of one original function through LLDB.

Operator-authorized live tool. The caller supplies the pinned executable, the
LLDB function symbol, its RVA, the display isolation libraries and the
observation selectors. The result is an authentic-original observation of one
invocation, not qualification.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

from tools.evidence import EvidenceError, admit_output, root, sha256_file

TARGET = Path(__file__).resolve().parent.parent / "docs/knowledge/target.json"
SCRIPT = Path(__file__).resolve().parent / "trace/function_trace.py"
LLDB = Path("/usr/bin/lldb")
DEFAULT_REGISTERS = ("rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbp",
                     "rsp", "rip")
_SHA = re.compile(r"[0-9a-f]{64}")


class TraceError(RuntimeError):
    """The live request is invalid or a prerequisite is missing."""


def _memory_spec(value: str) -> dict:
    """Parse `name=source:offset:size[:indirect]`."""
    if "=" not in value:
        raise argparse.ArgumentTypeError("memory selector must be name=source:offset:size[:indirect]")
    name, selector = value.split("=", 1)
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
            "indirection": len(parts) == 4 and parts[3] == "indirect"}


def _hex_rva(value: str) -> str:
    if not re.fullmatch(r"0[xX][0-9a-fA-F]{1,12}", value):
        raise argparse.ArgumentTypeError("RVA must be 0x-prefixed hexadecimal")
    return f"0x{int(value, 16):x}"


def observe(exe: Path, function: str, rva: str, *, registers: list[str],
            memory: list[dict], placement: Path, isolate: Path,
            window_pos: str, display_name: str, display_id: str,
            window_size: str, margin: str, timeout: float,
            out: Path) -> dict:
    """Launch the original under LLDB and capture one invocation."""
    exe = Path(exe).expanduser().resolve()
    if not exe.is_file():
        raise TraceError(f"executable is absent: {exe}")
    target = json.loads(TARGET.read_text(encoding="utf-8"))
    digest = sha256_file(exe)
    if digest != target.get("sha256"):
        raise TraceError("executable identity does not match the pinned target")
    if not placement.is_file() or not isolate.is_file():
        raise TraceError("display isolation libraries are absent")
    destination = admit_output(out)
    destination.mkdir(parents=True, exist_ok=True)
    environment = {
        "DYLD_INSERT_LIBRARIES": f"{placement.resolve()}:{isolate.resolve()}",
        "SDL_VIDEO_WINDOW_POS": window_pos,
        "EU4_DISPLAY_MODE": "background",
        "EU4_DISPLAY_NAME": display_name,
        "EU4_DISPLAY_ID": display_id,
        "EU4_DISPLAY_WINDOW_SIZE": window_size,
        "EU4_DISPLAY_MARGIN": margin,
    }
    request = {
        "schema": "native-function-request/v1",
        "executable": str(exe),
        "executable_sha256": digest,
        "function": function,
        "rva": rva,
        "registers": registers,
        "memory": memory,
        "timeout": timeout,
        "environment": environment,
        "display": {
            "name": display_name, "id": display_id, "window_pos": window_pos,
            "window_size": window_size, "margin": margin,
            "placement_library": str(placement.resolve()),
            "placement_library_sha256": sha256_file(placement),
            "isolation_library": str(isolate.resolve()),
            "isolation_library_sha256": sha256_file(isolate),
        },
    }
    (destination / "request.json").write_text(
        json.dumps(request, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="eu4-trace-") as temporary:
        spec_path = Path(temporary) / "spec.json"
        observation_path = destination / "observation.json"
        spec = dict(request, exe=str(exe), out=str(observation_path))
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        environment = dict(os.environ, EU4_TRACE_SPEC=str(spec_path))
        command = [str(LLDB), "-b", "-o",
                   f"script exec(compile(open({str(SCRIPT)!r}).read(), "
                   f"{str(SCRIPT)!r}, 'exec'))"]
        process = subprocess.Popen(command, env=environment, cwd=str(exe.parent),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   text=True, start_new_session=True)
        try:
            stdout, stderr = process.communicate(timeout=timeout + 60)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            raise TraceError("LLDB exceeded the bounded trace budget") from None
        (destination / "lldb.log").write_text(
            (stdout or "") + "\n" + (stderr or ""), encoding="utf-8")
    if not observation_path.is_file():
        raise TraceError(
            "LLDB produced no observation: " + (stderr or stdout).strip()[-2000:])
    observation = json.loads(observation_path.read_text(encoding="utf-8"))
    try:
        return _admit(observation, request, destination)
    except TraceError as error:
        raise TraceError(
            f"{error}; LLDB diagnostics in {destination / 'lldb.log'}") from None


def _admit(observation: dict, request: dict, destination: Path) -> dict:
    status = observation.get("status")
    if status not in ("observed", "incomplete", "no-invocation",
                      "unknown-function", "launch-failed"):
        raise TraceError(f"trace produced an unknown status {status!r}")
    if observation.get("launch", {}).get("executable") != request["executable"]:
        raise TraceError("trace observation does not name the requested executable")
    if observation.get("schema") != "native-function-observation/v2":
        raise TraceError("the trace observation schema is not supported")
    if status != "observed":
        return observation
    function = observation.get("function") or {}
    if function.get("frame") != request["function"]:
        raise TraceError("the observed frame is not the declared function")
    if function.get("entry_rva") != request["rva"]:
        raise TraceError("the observation does not describe the declared RVA")
    image_base = observation.get("image_base")
    if not isinstance(image_base, int):
        raise TraceError("the trace has no loaded image base")
    if function.get("frame_pc", -1) - image_base != int(request["rva"], 16):
        raise TraceError("the observed entry does not match the declared RVA")
    registers = observation.get("registers") or {}
    if not isinstance(registers.get("entry"), dict) or not isinstance(registers.get("exit"), dict):
        raise TraceError("the trace has no register observations")
    for selector in request.get("registers", ()):
        for phase in ("entry", "exit"):
            value = registers[phase].get(selector)
            if not isinstance(value, int) or isinstance(value, bool):
                raise TraceError(
                    f"the {selector} {phase} register was not observed")
    if observation.get("returned") is not True:
        raise TraceError("the function did not return to the caller")
    return_address = observation.get("return_address")
    return_pc = observation.get("return_pc")
    if (not isinstance(return_address, int) or not isinstance(return_pc, int)
            or return_address != return_pc):
        raise TraceError("the traced invocation did not return to the expected boundary")
    thread_id = observation.get("thread_id")
    return_thread_id = observation.get("return_thread_id")
    if (not isinstance(thread_id, int) or not isinstance(return_thread_id, int)
            or thread_id != return_thread_id):
        raise TraceError("the return was observed on a different thread")
    entry_rsp = observation.get("entry_rsp")
    exit_rsp = observation.get("exit_rsp")
    if (not isinstance(entry_rsp, int) or not isinstance(exit_rsp, int)
            or exit_rsp != entry_rsp + 8):
        raise TraceError("the traced invocation has no normal stack relationship")
    memory = observation.get("memory") or {}
    for phase in ("entry", "exit"):
        values = memory.get(phase)
        if not isinstance(values, dict):
            raise TraceError(f"the trace has no {phase} memory observations")
        for selector in request["memory"]:
            record = values.get(selector["name"])
            if (not isinstance(record, dict) or
                    not isinstance(record.get("address"), int) or
                    not isinstance(record.get("bytes"), str)):
                raise TraceError(f"the trace has no {selector['name']} {phase} memory")
            if len(record["bytes"]) != 2 * selector["size"]:
                raise TraceError(f"the {selector['name']} {phase} payload has the wrong extent")
    for selector in request["memory"]:
        if (memory["entry"][selector["name"]]["address"] !=
                memory["exit"][selector["name"]]["address"]):
            raise TraceError(
                f"the {selector['name']} memory identity changed between entry and exit")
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
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--out", required=True, type=Path,
                        help="fresh observation directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    if not arguments.observe_memory:
        print("trace: at least one --observe-memory selector is required",
              file=sys.stderr)
        return 2
    try:
        observation = observe(
            arguments.exe, arguments.function, arguments.rva,
            registers=arguments.registers or list(DEFAULT_REGISTERS),
            memory=arguments.observe_memory,
            placement=arguments.placement_lib, isolate=arguments.isolate_lib,
            window_pos=arguments.window_pos, display_name=arguments.display_name,
            display_id=arguments.display_id, window_size=arguments.window_size,
            margin=arguments.margin, timeout=arguments.timeout, out=arguments.out)
    except (TraceError, EvidenceError, OSError, ValueError) as error:
        print(f"trace: {error}", file=sys.stderr)
        return 2
    print(json.dumps(observation, indent=2, sort_keys=True))
    return 0 if observation["status"] == "observed" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
