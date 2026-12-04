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
import time

import lldb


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


def _memory(process, frame, records, error):
    values = {}
    for record in records:
        address = _resolve(process, frame, record["source"],
                           record.get("indirection", False),
                           record.get("offset", 0), error)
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
        "schema": "native-function-observation/v1",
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
        observation["memory"] = {"entry": _memory(process, frame, spec["memory"], error)}
        step_error = thread.StepOut()
        frame = thread.GetSelectedFrame()
        observation["registers"]["exit"] = _registers(frame, spec["registers"])
        observation["caller"] = frame.GetFunctionName()
        observation["memory"]["exit"] = _memory(process, frame, spec["memory"], error)
        observation["step_out_error"] = (None if step_error is None
                                         or step_error.Success()
                                         else str(step_error))
        observation["returned"] = observation["step_out_error"] is None
        observation["status"] = "observed"
    finally:
        process.Kill()
        _write(spec, observation)


def _write(spec, observation):
    with open(spec["out"], "w", encoding="utf-8") as file:
        json.dump(observation, file, indent=2, sort_keys=True)
        file.write("\n")


main(lldb.debugger)
