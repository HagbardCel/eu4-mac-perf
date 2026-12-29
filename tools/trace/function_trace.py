"""Bounded LLDB trace of one declared original function.

Run by the LLDB command interpreter (`script exec(compile(...))`) from
tools.trace. It launches the pinned executable with the operator-supplied
display environment, stops at one declared function entry, captures the
declared registers and memory before and after the function returns, and writes
one native observation. This is authentic-original evidence only within the
recorded invocation; it is not qualification.
"""

import json
import os
import struct
import sys
import time

import lldb

if os.environ.get("EU4_REPO_ROOT") not in (None, *sys.path):
    sys.path.insert(0, os.environ["EU4_REPO_ROOT"])
from tools.trace import DESTROY_VERTEX_BUFFER_ENTRY, resolve_dispatch
from tools import original_process
from tools.candidate import gl_refusal


def _register_value(frame, name):
    register = frame.FindRegister(name)
    return register.GetValueAsUnsigned() if register.IsValid() else None


def _registers(frame, names):
    return {name: _register_value(frame, name) for name in names}


def _resolve(process, frame, source, indirection, offset, error):
    register = frame.FindRegister(source)
    if not register.IsValid():
        return None
    address = register.GetValueAsUnsigned()
    if indirection:
        data = process.ReadMemory(address, 8, error)
        if not error.Success():
            return None
        address = struct.unpack("<Q", data)[0]
    return address + offset


def _addresses(process, frame, records, phases, error):
    """Resolve the declared regions once per phase; entry identities persist."""
    return {
        record["name"]: _resolve(process, frame, record["source"],
                                 record.get("indirection", False),
                                 record.get("offset", 0), error)
        for record in records
        if record.get("phase", "both") in phases
    }


def _memory(process, addresses, records, error):
    """Read the declared regions at the addresses resolved for this phase."""
    values = {}
    for record in records:
        address = addresses.get(record["name"])
        if address is None:
            values[record["name"]] = {"address": None, "bytes": None}
            continue
        data = process.ReadMemory(address, record["size"], error)
        values[record["name"]] = {
            "address": address,
            "bytes": data.hex() if error.Success() else None,
        }
    return values


def _probe_window(display, process, deadline):
    """Run one window-probe sample and verify placement or pre-window isolation."""
    sample = None
    try:
        repo = os.environ.get("EU4_REPO_ROOT")
        if repo and repo not in sys.path:
            sys.path.insert(0, repo)
        from tools import process as process_owner
        remaining = deadline - time.monotonic()
        command = original_process._display_command(display)
        command[1:1] = ["--pid", str(process.GetProcessID())]
        probed = process_owner.run(
            command, timeout=min(10.0, max(0.1, remaining)))
        if probed.returncode != 0:
            raise ValueError(
                f"window probe exited {probed.returncode}: "
                f"{(probed.stderr or '').strip()[-300:]}")
        sample = json.loads(probed.stdout)
        state = original_process.verify_window_observation(
            sample, process.GetProcessID(), display, allow_pre_window=True)
        return sample, state, None
    except (OSError, TimeoutError, ValueError, KeyError,
            original_process.LaunchError) as exc:
        failure = str(exc)
        annotated = ({**sample, "error": failure}
                     if isinstance(sample, dict) else {"error": failure})
        return annotated, None, failure


def _executable_address(target, address):
    resolved = target.ResolveLoadAddress(address)
    section = resolved.GetSection() if resolved is not None and resolved.IsValid() else None
    return (section is not None and section.IsValid()
            and bool(section.GetPermissions() & lldb.ePermissionsExecutable))


FATAL_SIGNALS = frozenset((4, 6, 8, 10, 11))
DEADLINE_ERROR = "return capture exceeded trace deadline"


def _fatal_stop_detail(process):
    for index in range(process.GetNumThreads()):
        cand = process.GetThreadAtIndex(index)
        reason = cand.GetStopReason()
        if reason == lldb.eStopReasonException or (
                reason == lldb.eStopReasonSignal
                and cand.GetStopReasonDataCount() >= 1
                and cand.GetStopReasonDataAtIndex(0) in FATAL_SIGNALS):
            desc = cand.GetStopDescription(160) or "fatal exception/signal"
            return f"process stopped on exception/signal: {desc}"
    return None


def _is_fatal_error(err):
    return isinstance(err, str) and (
        err.startswith("process stopped on exception/signal:")
        or err.startswith("process crashed"))


class ReconstructionRefused(Exception):
    pass


def _stopped_at(thread, breakpoint):
    return (thread.IsValid() and thread.GetStopReason() == lldb.eStopReasonBreakpoint
            and any(thread.GetStopReasonDataAtIndex(i) == breakpoint.GetID()
                    for i in range(0, thread.GetStopReasonDataCount(), 2)))


def _wait_for_stop(listener, process, breakpoint, deadline, *,
                   thread_id=None, expected_rsp=None, min_hits=1, refusal=None,
                   observe_stop=None):
    event = lldb.SBEvent()
    while time.monotonic() < deadline:
        if not listener.WaitForEvent(1, event):
            state = process.GetState()
            if state in (lldb.eStateExited, lldb.eStateDetached, lldb.eStateCrashed):
                return None, f"process {lldb.SBDebugger.StateAsCString(state).lower()} before return"
            continue
        if not lldb.SBProcess.EventIsProcessEvent(event):
            continue
        state = lldb.SBProcess.GetStateFromEvent(event)
        if state in (lldb.eStateExited, lldb.eStateDetached, lldb.eStateCrashed):
            return None, f"process {lldb.SBDebugger.StateAsCString(state).lower()} before return"
        if state != lldb.eStateStopped or lldb.SBProcess.GetRestartedFromEvent(event):
            continue
        if refusal:
            refused, observe = refusal
            for thread in process:
                if _stopped_at(thread, refused):
                    observe(thread)
                    raise ReconstructionRefused
        if observe_stop is not None:
            observe_stop()
        if breakpoint.GetHitCount() >= min_hits:
            for index in range(process.GetNumThreads()):
                cand = process.GetThreadAtIndex(index)
                if thread_id is not None and cand.GetThreadID() != thread_id:
                    continue
                if not _stopped_at(cand, breakpoint):
                    continue
                if expected_rsp is not None and _register_value(cand.GetSelectedFrame(), "rsp") != expected_rsp:
                    continue
                return cand, None
        fatal = _fatal_stop_detail(process)
        if fatal is not None:
            return None, fatal
        process.Continue()
    return None, DEADLINE_ERROR


def _wait_for_return(debugger, listener, process, target, thread, entry_bp,
                     return_address, entry_rsp, deadline, refusal=None,
                     observe_stop=None):
    """Wait for the exact entry invocation to return without Rosetta StepOut skips."""
    if (not isinstance(return_address, int) or return_address <= 0
            or not isinstance(entry_rsp, int)):
        if refusal or observe_stop is not None:
            return thread, "exact return address or stack pointer is unavailable"
        debugger.SetAsync(False)
        try:
            step_error = thread.StepOut()
        finally:
            debugger.SetAsync(True)
        return thread, (None if step_error is None or step_error.Success()
                        else str(step_error))
    if not _executable_address(target, return_address):
        return thread, "return address is not executable"
    entry_tid = thread.GetThreadID()
    ret_bp = target.BreakpointCreateByAddress(return_address)
    if ret_bp.GetNumLocations() == 0:
        target.BreakpointDelete(ret_bp.GetID())
        return thread, "return breakpoint did not bind"
    ret_bp.SetThreadID(entry_tid)
    if entry_bp is not None:
        entry_bp.SetEnabled(False)
    try:
        process.Continue()
        matched, err = _wait_for_stop(
            listener, process, ret_bp, deadline,
            thread_id=entry_tid, expected_rsp=entry_rsp + 8, refusal=refusal,
            observe_stop=observe_stop)
        if matched is not None:
            return matched, None
        if err == DEADLINE_ERROR:
            process.Stop()
        return thread, err
    finally:
        target.BreakpointDelete(ret_bp.GetID())
        if entry_bp is not None:
            entry_bp.SetEnabled(True)


def _loaded_display(target, spec):
    loaded = {}
    for role, key in (("placement", "placement_library"),
                      ("isolation", "isolation_library")):
        path = (spec.get("display") or {}).get(key)
        loaded_record = {"path": path, "valid": False, "load_address": None}
        if path:
            library = target.FindModule(lldb.SBFileSpec(path))
            if library.IsValid():
                loaded_record["valid"] = True
                loaded_record["load_address"] = library.GetObjectFileHeaderAddress().GetLoadAddress(target)
                loaded_record["uuid"] = library.GetUUIDString() or ""
        loaded[role] = loaded_record
    return loaded


def _system_symbol(target, name, image_prefix):
    for symbol in target.FindSymbols(name, lldb.eSymbolTypeCode):
        image = symbol.GetModule().GetFileSpec().fullpath
        if image and image.startswith(image_prefix):
            address = symbol.GetSymbol().GetStartAddress().GetLoadAddress(target)
            if address not in (0, lldb.LLDB_INVALID_ADDRESS):
                return address
    return None


class _HeaderFree:
    """Observe return from the allocator's free of this header on this thread."""

    def __init__(self, process, target, thread_id, header):
        self.process, self.target = process, target
        self.thread_id, self.header = thread_id, header
        self.entry = self.return_bp = self.return_rsp = self.argument = None
        self.returns = None
        address = _system_symbol(target, "free", "/usr/lib/system/libsystem_malloc.dylib")
        if address is not None:
            self.entry = target.BreakpointCreateByAddress(address)
            self.entry.SetThreadID(thread_id)
            self.entry.SetCondition(f"$rdi == {header:#x}")
            if self.entry.GetNumLocations() == 1:
                self.returns = []

    def observe(self):
        thread = self.process.GetThreadByID(self.thread_id)
        if not thread.IsValid():
            return
        frame = thread.GetFrameAtIndex(0)
        stack = _register_value(frame, "rsp")
        if self.return_bp is not None and _stopped_at(thread, self.return_bp):
            if stack == self.return_rsp:
                if len(self.returns) < 2:
                    self.returns.append({"header": self.argument, "pc": frame.GetPC(),
                                         "rsp": stack, "thread": thread.GetThreadID()})
                self.target.BreakpointDelete(self.return_bp.GetID())
                self.return_bp = None
        if self.returns is not None and self.return_bp is None and _stopped_at(thread, self.entry):
            self.argument = _register_value(frame, "rdi")
            if self.argument != self.header or not stack:
                self.returns = None
                return
            error = lldb.SBError()
            pc = self.process.ReadPointerFromMemory(stack, error)
            if error.Success() and _executable_address(self.target, pc):
                self.return_bp = self.target.BreakpointCreateByAddress(pc)
                self.return_bp.SetThreadID(self.thread_id)
                self.return_rsp = stack + 8
            else:
                self.returns = None

    def close(self):
        pending = self.return_bp is not None
        for breakpoint in (self.entry, self.return_bp):
            if breakpoint is not None:
                self.target.BreakpointDelete(breakpoint.GetID())
        return None if pending else self.returns


def _buffer_liveness_probe(target, module, metal, header, index):
    if metal:
        address = _resolved_symbol(target, module, "eu4_metal_live_vertex_buffer_liveness")
        if address in (None, lldb.LLDB_INVALID_ADDRESS):
            return None
        return (f"((unsigned long long (*)(unsigned long long, unsigned)){address:#x})"
                f"({header}ULL, {index}u)")
    framework = "/System/Library/Frameworks/OpenGL.framework/"
    context = _system_symbol(target, "CGLGetCurrentContext", framework)
    is_buffer = _system_symbol(target, "glIsBuffer", framework)
    if not context or not is_buffer:
        return None
    return ("({ unsigned long long eu4_trace_gl_context = (unsigned long long)"
            f"((void *(*)()){context:#x})(); eu4_trace_gl_context ? eu4_trace_gl_context | "
            f"(((unsigned char (*)(unsigned)){is_buffer:#x})({index}u) != 0) : 0ULL; }})")


def _buffer_liveness(frame, expression, deadline):
    remaining = min(5_000_000, int((deadline - time.monotonic()) * 1_000_000))
    if not expression or remaining <= 0:
        return None
    options = lldb.SBExpressionOptions()
    options.SetLanguage(lldb.eLanguageTypeC_plus_plus)
    options.SetTimeoutInMicroSeconds(remaining)
    options.SetTryAllThreads(False)
    options.SetStopOthers(True)
    options.SetIgnoreBreakpoints(True)
    options.SetUnwindOnError(True)
    value = frame.EvaluateExpression(expression, options)
    return (value.GetValueAsUnsigned() or None) if value.GetError().Success() else None


def _capture(debugger, listener, spec, process, target, thread, breakpoint,
             deadline, error, candidate, image_base, refusal=None):
    """Capture one breakpoint invocation as an authentic observation record."""
    record = {}
    module = None
    process.SetSelectedThread(thread)
    frame = thread.GetSelectedFrame()
    record["thread_id"] = thread.GetThreadID()
    record["thread_name"] = thread.GetName()
    record["loaded_libraries"] = _loaded_display(target, spec)
    if candidate:
        module_record = target.FindModule(lldb.SBFileSpec(candidate["library"]))
        symbol = (module_record.FindSymbol(candidate["symbol"])
                  if module_record.IsValid() else None)
        entry_rva = spec["rva"]
    else:
        symbol = frame.GetSymbol()
        resolved_entry = None
        if symbol is not None and symbol.IsValid():
            module_record = target.FindModule(lldb.SBFileSpec(spec["exe"]))
            start = _resolved_symbol(target, module_record, symbol.GetName())
            if start is None:
                address = symbol.GetStartAddress().GetLoadAddress(target)
                start = address if address else None
            if isinstance(start, int) and not isinstance(start, bool) \
                    and start >= image_base:
                resolved_entry = f"0x{start - image_base:x}"
        entry_rva = resolved_entry
    record["function"] = {
        "declared": spec["function"],
        "frame": frame.GetFunctionName(),
        "symbol_name": (symbol.GetName() if symbol is not None and symbol.IsValid()
                        else None),
        "entry_rva": entry_rva,
        "frame_pc": frame.GetPC(),
    }
    if candidate:
        module = target.FindModule(lldb.SBFileSpec(candidate["library"]))
        load_address = module.GetObjectFileHeaderAddress().GetLoadAddress(target)
        entry = _resolved_symbol(target, module, candidate["symbol"])
        record["module"] = {
            "path": module.GetFileSpec().fullpath,
            "uuid": module.GetUUIDString() or "",
            "load_address": load_address,
            "symbol_offset": None if entry is None else entry - load_address,
        }
        def read(address, size):
            data = process.ReadMemory(address, size, error)
            return data if error.Success() else None

        record["dispatch"] = resolve_dispatch(
            read, image_base, int(spec["rva"], 16), frame.GetPC())
    entry_rsp = _register_value(frame, "rsp")
    record["entry_rsp"] = entry_rsp
    if isinstance(entry_rsp, int):
        return_bytes = process.ReadMemory(entry_rsp, 8, error)
        record["return_address"] = (int.from_bytes(return_bytes, "little")
                                    if error.Success() else None)
    record["sequence"] = 1
    record["registers"] = {
        "entry": _registers(frame, spec["registers"]),
    }
    entry_addresses = _addresses(process, frame, spec["memory"],
                                 ("entry", "both"), error)
    record["memory"] = {
        "entry": _memory(process, entry_addresses, spec["memory"], error)}
    display = spec.get("display") or {}
    window_probe = display.get("window_probe")
    entry_window_state = None
    if window_probe:
        sample, entry_window_state, failure = _probe_window(display, process, deadline)
        record["window_observation"] = sample
        if failure is not None:
            record["status"] = "incomplete"
            record["detail"] = failure
            return record, failure
    lifetime = witness = probe = None
    if spec["rva"] == DESTROY_VERTEX_BUFFER_ENTRY:
        header = _register_value(frame, "rdi")
        data = process.ReadMemory(header, 12, error) if header else b""
        if data and len(data) == 12 and error.Success():
            index = struct.unpack_from("<I", data, 8)[0]
            probe = _buffer_liveness_probe(target, module, spec.get("mode") == "metal-live",
                                          header, index)
            lifetime = {"header_address": header, "header": data.hex(),
                        "before": _buffer_liveness(frame, probe, deadline)}
            record["registers"]["entry"]["rdi"] = header
            witness = _HeaderFree(process, target, thread.GetThreadID(), header)
    try:
        thread, step_error = _wait_for_return(
            debugger, listener, process, target, thread, breakpoint,
            record.get("return_address"), entry_rsp, deadline, refusal,
            observe_stop=witness.observe if witness is not None else None)
    finally:
        if witness is not None:
            lifetime["free_returns"] = witness.close()
    process.SetSelectedThread(thread)
    frame = thread.GetSelectedFrame()
    record["registers"]["exit"] = _registers(frame, spec["registers"])
    record["caller"] = frame.GetFunctionName()
    exit_addresses = dict(entry_addresses)
    exit_addresses.update(
        _addresses(process, frame, spec["memory"], ("exit",), error))
    record["memory"]["exit"] = _memory(
        process, exit_addresses, spec["memory"], error)
    record["step_out_error"] = step_error
    record["returned"] = step_error is None
    record["return_pc"] = frame.GetPC()
    record["return_thread_id"] = thread.GetThreadID()
    exit_rsp = _register_value(frame, "rsp")
    record["exit_rsp"] = exit_rsp
    record["return_matched"] = (
        isinstance(record.get("return_address"), int)
        and record["return_address"] == record["return_pc"])
    record["stack_matched"] = (
        isinstance(entry_rsp, int) and isinstance(exit_rsp, int)
        and exit_rsp == entry_rsp + 8)
    if lifetime is not None:
        lifetime["after"] = (_buffer_liveness(frame, probe, deadline)
                             if record["returned"] else None)
        record["vertex_buffer_lifetime"] = lifetime
    if window_probe and entry_window_state == "pre_window":
        exit_sample, _exit_state, exit_failure = _probe_window(display, process, deadline)
        record["window_observation_exit"] = exit_sample
        if exit_failure is not None:
            record["status"] = "incomplete"
            record["detail"] = exit_failure
            return record, exit_failure
    record["status"] = "captured"
    return record, None


def _resolved_symbol(target, module, name):
    """The exact resolved symbol entry inside the admitted module."""
    if module is None or not module.IsValid():
        return None
    symbol = module.FindSymbol(name)
    if not symbol.IsValid():
        return None
    address = symbol.GetStartAddress().GetLoadAddress(target)
    return address if address else None


def _observe_refusal(target, process, module, thread, spec, observation, deadline):
    error = lldb.SBError()
    frame = thread.GetFrameAtIndex(0)
    caller = thread.GetFrameAtIndex(1)
    observation["gl_refusal"] = process.ReadCStringFromMemory(_register_value(frame, "rdi"), 64, error)
    observation["reason"] = process.ReadCStringFromMemory(_register_value(frame, "rsi"), 512, error)
    observation["status"] = "incomplete"
    if caller.IsValid() and caller.GetModule() == module and caller.GetSymbol().IsValid():
        def read(address, size):
            data = process.ReadMemory(address, size, error)
            return data if error.Success() else None

        replacement = caller.GetSymbol().GetStartAddress().GetLoadAddress(target)
        try:
            rva = gl_refusal(observation, spec.get("site"))
        except ValueError:
            return
        observation["refusal_dispatch"] = resolve_dispatch(read, observation["image_base"], rva, replacement)
        observation["refusal_module"] = {"path": module.GetFileSpec().fullpath, "uuid": module.GetUUIDString()}
        sample, state, failure = _probe_window(spec["display"], process, deadline)
        observation["window_observation"] = sample
        observation["loaded_libraries"] = _loaded_display(target, spec)
        if failure is None and state == "placed" and observation["refusal_dispatch"]["target"]:
            observation["status"] = "unsupported"


def _direct_callsite(process, image_base, caller_rva, target_rva, error):
    """Return callsite address if caller_rva-5 is a direct `E8 rel32` call to target_rva."""
    if not isinstance(caller_rva, int) or caller_rva < 5:
        return None
    callsite = image_base + caller_rva - 5
    code = process.ReadMemory(callsite, 5, error)
    if not code or len(code) != 5 or not error.Success() or code[0] != 0xE8:
        return None
    rel = struct.unpack("<i", code[1:5])[0]
    return callsite if (caller_rva + rel) == target_rva else None


def main(debugger):
    started = time.monotonic()
    spec = json.loads(open(os.environ["EU4_TRACE_SPEC"], encoding="utf-8").read())
    candidate = ({"library": spec["library"]["path"],
                  "symbol": spec["replacement"]["symbol"]}
                 if isinstance(spec.get("replacement"), dict) else None)
    observation = {
        "schema": "native-function-observation/v3",
        "evidence_tier": "authentic-candidate" if candidate else "authentic-original",
        "status": "started",
        "launch": {
            "executable": spec["exe"],
            "environment": spec.get("environment", {}),
        },
    }
    arguments = spec.get("arguments", [])
    if not isinstance(arguments, list) or any(
            not isinstance(item, str) or not item or "\0" in item
            for item in arguments):
        observation["status"] = "launch-failed"
        observation["detail"] = "the trace launch arguments are malformed"
        _write(spec, observation)
        return
    target = debugger.CreateTarget(spec["exe"])
    if target is None:
        observation["status"] = "launch-failed"
        observation["detail"] = "LLDB could not create the target"
        _write(spec, observation)
        return
    launch = lldb.SBLaunchInfo([spec["exe"], *arguments])
    listener = debugger.GetListener()
    launch.SetEnvironmentEntries([f"{key}={value}"
                                  for key, value in spec.get("environment", {}).items()],
                                 True)
    launch.SetWorkingDirectory(os.path.dirname(spec["exe"]))
    invocation = max(1, int(spec.get("invocation", 1)))
    count = min(64, max(1, int(spec.get("count", 1))))
    # The only breakpoint created before the launch is the post-load gate on
    # the executable's `main`: the process is already running when an
    # asynchronous Launch returns, but `main` runs after dyld has loaded every
    # inserted module. The exact entry breakpoint is created at that stop.
    gate = target.BreakpointCreateByName("main", os.path.basename(spec["exe"]))
    observation["breakpoint_locations"] = gate.GetNumLocations()
    error = lldb.SBError()
    debugger.SetAsync(True)
    process = target.Launch(launch, error)
    if not error.Success():
        observation["status"] = "launch-failed"
        observation["detail"] = str(error)
        _write(spec, observation)
        return
    observation["pid"] = process.GetProcessID()
    pid_path = os.path.join(os.path.dirname(spec["out"]), "game.pid")
    try:
        with open(pid_path, "w", encoding="utf-8") as handle:
            handle.write(str(observation["pid"]))
    except OSError as error:
        observation["pid_capture_error"] = str(error)
    captured = []
    breakpoint = refusal = None
    matched = 0
    caller_rva = spec.get("caller_rva")
    target_caller = int(caller_rva, 16) if isinstance(caller_rva, str) else None
    try:
        executable = target.FindModule(lldb.SBFileSpec(spec["exe"]))
        image_base = (executable.GetObjectFileHeaderAddress().GetLoadAddress(target)
                      if executable.IsValid() else 0)
        if not image_base or image_base >= 2 ** 64 - 4096:
            observation["status"] = "unknown-function"
            observation["detail"] = "the loaded image base is absent"
            return
        observation["image_base"] = image_base
        budget = spec.get("inner_budget")
        if isinstance(budget, (int, float)) and not isinstance(budget, bool) and budget > 0:
            deadline = started + float(budget)
        else:
            deadline = started + float(spec["timeout"])
        if gate.GetNumLocations() == 0:
            observation["status"] = "unknown-function"
            observation["detail"] = "the post-load observation gate did not bind"
            return
        thread, err = _wait_for_stop(listener, process, gate, deadline)
        if thread is None:
            if _is_fatal_error(err):
                observation["status"] = "incomplete"
                observation["detail"] = err
            else:
                observation["status"] = "no-invocation"
            return
        entry_rva = int(spec["rva"], 16)
        if candidate:
            module = target.FindModule(lldb.SBFileSpec(candidate["library"]))
            if spec.get("mode") == "gl-live":
                installed = _resolved_symbol(target, module, "eu4_gl_live_installed")
                if installed:
                    observation["gl_installation"] = process.ReadCStringFromMemory(installed, 8192, error)
                address = _resolved_symbol(target, module, "eu4_gl_live_refuse_domain")
                if address:
                    refusal = (target.BreakpointCreateByAddress(address),
                               lambda thread: _observe_refusal(target, process, module,
                                                               thread, spec, observation, deadline))
            address = _resolved_symbol(target, module, candidate["symbol"])
            if not address:
                observation["status"] = "unknown-function"
                observation["detail"] = "the replacement entry could not be resolved"
                return
            breakpoint = target.BreakpointCreateByAddress(address)
        else:
            breakpoint = target.BreakpointCreateByAddress(image_base + entry_rva)
        if breakpoint.GetNumLocations() == 0:
            observation["status"] = "unknown-function"
            observation["detail"] = "the declared entry address did not bind"
            return
        gate.SetEnabled(False)
        call_gate = None
        if target_caller is not None:
            callsite = _direct_callsite(process, image_base, target_caller,
                                        entry_rva, error)
            if callsite is not None:
                call_gate = target.BreakpointCreateByAddress(callsite)
                if call_gate.GetNumLocations() == 0:
                    target.BreakpointDelete(call_gate.GetID())
                    call_gate = None
        if call_gate is not None:
            breakpoint.SetEnabled(False)
            call_gate.SetIgnoreCount(invocation - 1)
        elif target_caller is None:
            breakpoint.SetIgnoreCount(invocation - 1)
        aborted = err = None
        min_hits = invocation if (target_caller is None and call_gate is None) else 1
        gate_min_hits = invocation
        while len(captured) < count:
            tid = None
            if call_gate is not None:
                process.Continue()
                gthread, err = _wait_for_stop(listener, process, call_gate,
                                              deadline, min_hits=gate_min_hits, refusal=refusal)
                if gthread is None:
                    break
                matched = call_gate.GetHitCount()
                gate_min_hits = matched + 1
                call_gate.SetIgnoreCount(0)
                call_gate.SetEnabled(False)
                tid = gthread.GetThreadID()
                breakpoint.SetThreadID(tid)
                breakpoint.SetEnabled(True)
            process.Continue()
            thread, err = _wait_for_stop(listener, process, breakpoint, deadline,
                                         thread_id=tid, min_hits=min_hits, refusal=refusal)
            if call_gate is not None:
                breakpoint.SetEnabled(False)
            if thread is None:
                break
            hit = breakpoint.GetHitCount()
            min_hits = hit + 1
            if target_caller is not None:
                entry_rsp = _register_value(thread.GetSelectedFrame(), "rsp")
                ret_bytes = (process.ReadMemory(entry_rsp, 8, error)
                             if isinstance(entry_rsp, int) else None)
                ret_addr = (int.from_bytes(ret_bytes, "little")
                            if ret_bytes is not None and error.Success() else None)
                if ret_addr is None or (ret_addr - image_base) != target_caller:
                    if call_gate is not None:
                        call_gate.SetEnabled(True)
                    continue
                if call_gate is None:
                    matched += 1
                    if matched < invocation:
                        continue
            record, failure = _capture(
                debugger, listener, spec, process, target, thread,
                None if call_gate is not None else breakpoint,
                deadline, error, candidate, image_base, refusal)
            record["invocation"] = matched if call_gate is not None else hit
            captured.append(record)
            if failure is not None:
                aborted = failure
                break
            if call_gate is not None:
                call_gate.SetEnabled(True)
        if aborted is None and len(captured) < count and _is_fatal_error(err):
            aborted = err
        if aborted is not None:
            observation["status"] = "incomplete"
            observation["detail"] = aborted
        elif not captured:
            observation["status"] = "no-invocation"
    except ReconstructionRefused:
        target.DisableAllBreakpoints()
        process.Continue()
        _wait_for_stop(listener, process, refusal[0], deadline)
    finally:
        if breakpoint is not None:
            try:
                observation["breakpoint_hit_count"] = breakpoint.GetHitCount()
            except Exception:
                pass
        if target_caller is not None:
            observation["caller_match_count"] = matched
        killed = False
        try:
            state = process.GetState()
            observation["debuggee_state"] = lldb.SBDebugger.StateAsCString(state).lower()
            if state == lldb.eStateExited:
                observation["debuggee_exit_status"] = process.GetExitStatus()
        except Exception:
            observation["debuggee_state"] = "unknown"
        try:
            result = process.Kill() if state != lldb.eStateExited else None
            state = process.GetState()
            # The debugger owns a verified exit. Other states use PID-based settlement.
            killed = (result is None or result.Success()) and state == lldb.eStateExited
        except Exception:
            killed = False
        observation["killed"] = killed
        observation["invocations"] = captured
        observation["requested_count"] = count
        observation["captured_count"] = len(captured)
        if 0 < len(captured) < count and observation.get("status") not in ("incomplete", "unknown-function", "unsupported"):
            observation["detail"] = (
                f"captured {len(captured)} of {count} requested invocations before trace budget")
        if captured and observation.get("status") not in ("incomplete", "unknown-function", "unsupported"):
            observation["status"] = "captured"
        _write(spec, observation)


def _write(spec, observation):
    with open(spec["out"], "w", encoding="utf-8") as file:
        json.dump(observation, file, indent=2, sort_keys=True)
        file.write("\n")


if getattr(lldb, "debugger", None) is not None:
    private = lldb.SBDebugger.Create()
    try:
        main(private)
    finally:
        lldb.SBDebugger.Destroy(private)
