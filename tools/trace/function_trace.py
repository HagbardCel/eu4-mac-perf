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
import subprocess
import time

import lldb


def _register_value(frame, name):
    register = frame.FindRegister(name)
    return register.GetValueAsUnsigned() if register.IsValid() else None


def _registers(frame, names):
    values = {}
    for name in names:
        register = frame.FindRegister(name)
        values[name] = register.GetValueAsUnsigned() if register.IsValid() else None
    return values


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


def _resolved(process, frame, records, error):
    """Resolve the declared memory addresses once; they identify the regions."""
    return {
        record["name"]: _resolve(process, frame, record["source"],
                                 record.get("indirection", False),
                                 record.get("offset", 0), error)
        for record in records
    }


def _memory(process, addresses, records, error):
    """Read the declared regions at the addresses resolved at function entry."""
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


def main(debugger):
    spec = json.loads(open(os.environ["EU4_TRACE_SPEC"], encoding="utf-8").read())
    observation = {
        "schema": "native-function-observation/v3",
        "evidence_tier": "authentic-original",
        "status": "started",
        "launch": {
            "executable": spec["exe"],
            "environment": spec.get("environment", {}),
        },
    }
    target = debugger.CreateTarget(spec["exe"])
    if target is None:
        observation["status"] = "launch-failed"
        observation["detail"] = "LLDB could not create the target"
        _write(spec, observation)
        return
    launch = lldb.SBLaunchInfo([])
    environment = spec.get("environment", {})
    launch.SetEnvironmentEntries([f"{key}={value}" for key, value in environment.items()],
                                 True)
    launch.SetWorkingDirectory(os.path.dirname(spec["exe"]))
    error = lldb.SBError()
    debugger.SetAsync(True)
    process = target.Launch(launch, error)
    if not error.Success():
        observation["status"] = "launch-failed"
        observation["detail"] = str(error)
        _write(spec, observation)
        return
    observation["pid"] = process.GetProcessID()
    try:
        module = target.FindModule(lldb.SBFileSpec(spec["exe"]))
        if module.IsValid():
            observation["image_base"] = module.GetObjectFileHeaderAddress().GetLoadAddress(target)
        breakpoint = target.BreakpointCreateByName(spec["function"])
        observation["breakpoint_locations"] = breakpoint.GetNumLocations()
        if breakpoint.GetNumLocations() == 0:
            observation["status"] = "unknown-function"
            return
        process.Continue()
        deadline = time.time() + float(spec["timeout"])
        thread = None
        while time.time() < deadline:
            state = process.GetState()
            if state in (lldb.eStateExited, lldb.eStateDetached, lldb.eStateCrashed):
                observation["final_state"] = str(state)
                break
            if state == lldb.eStateStopped:
                for index in range(process.GetNumThreads()):
                    candidate = process.GetThreadAtIndex(index)
                    if candidate.GetStopReason() == lldb.eStopReasonBreakpoint:
                        thread = candidate
                        break
                if thread is not None:
                    break
                process.Continue()
            time.sleep(0.1)
        if thread is None:
            observation["status"] = "no-invocation"
            return
        debugger.SetAsync(False)
        process.SetSelectedThread(thread)
        frame = thread.GetSelectedFrame()
        observation["thread_id"] = thread.GetThreadID()
        observation["thread_name"] = thread.GetName()
        loaded = {}
        for role, key in (("placement", "placement_library"),
                          ("isolation", "isolation_library")):
            path = (spec.get("display") or {}).get(key)
            record = {"path": path, "valid": False, "load_address": None}
            if path:
                module = target.FindModule(lldb.SBFileSpec(path))
                if module.IsValid():
                    record["valid"] = True
                    record["load_address"] = module.GetObjectFileHeaderAddress().GetLoadAddress(target)
            loaded[role] = record
        observation["loaded_libraries"] = loaded
        observation["function"] = {
            "declared": spec["function"],
            "frame": frame.GetFunctionName(),
            "entry_rva": spec["rva"],
            "frame_pc": frame.GetPC(),
        }
        stack_pointer = frame.FindRegister("rsp")
        if stack_pointer.IsValid():
            return_bytes = process.ReadMemory(stack_pointer.GetValueAsUnsigned(), 8,
                                              error)
            observation["return_address"] = (int.from_bytes(return_bytes, "little")
                                             if error.Success() else None)
        observation["sequence"] = 1
        observation["registers"] = {
            "entry": _registers(frame, spec["registers"]),
        }
        display = spec.get("display") or {}
        window_probe = display.get("window_probe")
        if window_probe:
            try:
                probed = subprocess.run(
                    [window_probe, "--pid", str(process.GetProcessID()),
                     "--window-pos", display.get("window_pos", ""),
                     "--window-size", display.get("window_size", ""),
                     "--display-origin", display.get("origin", ""),
                     "--display-size", display.get("size", "")],
                    capture_output=True, text=True, timeout=10)
                if probed.returncode == 0:
                    observation["window_observation"] = json.loads(probed.stdout)
                else:
                    observation["window_observation"] = {
                        "error": f"window probe exited {probed.returncode}",
                        "stderr": probed.stderr[-500:]}
            except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
                observation["window_observation"] = {"error": str(exc)}
        entry_addresses = _resolved(process, frame, spec["memory"], error)
        observation["memory"] = {
            "entry": _memory(process, entry_addresses, spec["memory"], error)}
        entry_rsp = _register_value(frame, "rsp")
        observation["entry_rsp"] = entry_rsp
        step_error = thread.StepOut()
        frame = thread.GetSelectedFrame()
        observation["registers"]["exit"] = _registers(frame, spec["registers"])
        observation["caller"] = frame.GetFunctionName()
        observation["memory"]["exit"] = _memory(
            process, entry_addresses, spec["memory"], error)
        observation["memory"]["exit_resolved"] = _resolved(
            process, frame, spec["memory"], error)
        observation["step_out_error"] = (None if step_error is None
                                         or step_error.Success()
                                         else str(step_error))
        observation["returned"] = observation["step_out_error"] is None
        observation["return_pc"] = frame.GetPC()
        observation["return_thread_id"] = thread.GetThreadID()
        exit_rsp = observation["registers"]["exit"].get("rsp")
        observation["exit_rsp"] = exit_rsp
        observation["return_matched"] = (
            isinstance(observation.get("return_address"), int)
            and observation["return_address"] == observation["return_pc"])
        observation["stack_matched"] = (
            isinstance(entry_rsp, int) and isinstance(exit_rsp, int)
            and exit_rsp == entry_rsp + 8)
        loaded_ok = all(record.get("valid") for record in loaded.values())
        window = observation.get("window_observation")
        window_ok = (window is None or
                     (isinstance(window, dict) and
                      window.get("on_display") is True and
                      window.get("frontmost_is_target") is False))
        complete = (
            observation["returned"] and observation["return_matched"]
            and observation["stack_matched"] and loaded_ok and window_ok
            and all(value is not None
                    for phase in ("entry", "exit")
                    for value in observation["registers"][phase].values())
            and all(record.get("address") is not None
                    and record.get("bytes") is not None
                    for phase in ("entry", "exit")
                    for record in observation["memory"][phase].values()))
        observation["status"] = "observed" if complete else "incomplete"
    finally:
        process.Kill()
        _write(spec, observation)


def _write(spec, observation):
    with open(spec["out"], "w", encoding="utf-8") as file:
        json.dump(observation, file, indent=2, sort_keys=True)
        file.write("\n")


main(lldb.debugger)
