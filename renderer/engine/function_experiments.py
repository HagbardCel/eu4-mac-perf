"""Candidate development function-experiment adapters.

The trusted validator owns `validation/function_compare.py` (the frozen corpus,
the host runner and the compared constants). This module is candidate-admitted:
it supplies the development role mapping, typed protocol construction and effect
comparison for each reconstructed function. A new function adds one REGISTRY
entry; the trusted qualification observation adapter remains validator-owned.

The adapters consume the trusted constants read-only. Pointer-role values are
never compared as absolute architecture-specific addresses.
"""

from __future__ import annotations

from validation import function_compare as fc


class ExperimentError(RuntimeError):
    """The development experiment or one of its executions is not comparable."""


class MissingObservation(ExperimentError):
    """A required empirical region was not observed."""

    def __init__(self, role: str):
        super().__init__(f"the observation did not record the {role} region")
        self.role = role


def _register(experiment: dict, name: str) -> int:
    registers = experiment.get("registers", {})
    if name not in registers:
        if experiment.get("authentic"):
            raise ExperimentError(
                f"the authentic observation did not record register {name}")
        return 0
    value = registers[name]
    if isinstance(value, bool):
        raise ExperimentError(f"register {name} is not an integer")
    return int(value, 0) if isinstance(value, str) else int(value)


def _region_records(experiment: dict, result: dict) -> dict[str, dict]:
    returned = {}
    for record in result["regions"]:
        if not isinstance(record, dict) or not isinstance(record.get("address"), str):
            raise ExperimentError("the emulation result has an invalid region")
        start = int(record["address"], 16)
        for previous in returned.values():
            other = int(previous["address"], 16)
            for phase in ("pre", "post"):
                first = bytes.fromhex(str(previous.get(phase, "")))
                second = bytes.fromhex(str(record.get(phase, "")))
                low = max(start, other)
                high = min(start + len(second), other + len(first))
                if low >= high:
                    continue
                if (first[low - other:high - other] !=
                        second[low - start:high - start]):
                    raise ExperimentError(
                        f"overlapping observed {phase} bytes disagree at {low:#x}")
        # Aliased authentic regions (a handle overlapping its context base) must
        # agree on the bytes both observed before the combined record is used.
        previous = returned.get(record["address"])
        # Keep the larger extent; role-specific slices still read their own bytes.
        if previous is None or len(str(record.get("pre", ""))) > len(
                str(previous.get("pre", ""))):
            returned[record["address"]] = record
    return returned


def _containing(experiment: dict, address: int, size: int,
                role: str = "required") -> tuple[dict, int]:
    for region in experiment.get("regions", []):
        start = int(region["address"], 16)
        extent = region.get("size", len(region.get("bytes", "")) // 2)
        if start <= address and address + size <= start + extent:
            return region, start
    raise MissingObservation(role)


def _bytes(record: dict) -> bytes:
    try:
        return bytes.fromhex(record["pre"]), bytes.fromhex(record["post"])
    except (KeyError, TypeError, ValueError):
        raise ExperimentError("the emulation region payload is not valid hex") from None


def set_constant_roles(experiment: dict, result: dict) -> dict:
    returned = _region_records(experiment, result)
    handle_address = _register(experiment, "RDI")
    buffer_address = _register(experiment, "RSI")
    handle_region, handle_start = _containing(experiment, handle_address, 8, "handle")
    handle_pre, handle_post = _bytes(returned[handle_region["address"]])
    offset = handle_address - handle_start
    if len(handle_pre) < offset + 8 or len(handle_post) < offset + 8:
        raise ExperimentError("the handle region does not contain the pointer")
    # Select the role's eight-byte payload at its declared offset; an authentic
    # invocation may alias the handle region with the context base.
    handle_pre = handle_pre[offset:offset + 8]
    handle_post = handle_post[offset:offset + 8]
    context_address = int.from_bytes(handle_pre, "little")
    context_region, context_start = _containing(
        experiment, context_address, fc.CONTEXT_SIZE, "context")
    context_pre, context_post = _bytes(returned[context_region["address"]])
    context_offset = context_address - context_start
    if len(context_pre) < context_offset + fc.CONTEXT_SIZE:
        raise ExperimentError("the context region does not contain the object")
    buffer_region, buffer_start = _containing(experiment, buffer_address, 4, "buffer")
    buffer_pre, buffer_post = _bytes(returned[buffer_region["address"]])
    buffer_offset = buffer_address - buffer_start
    if len(buffer_pre) < buffer_offset + 4:
        raise ExperimentError("the buffer region does not contain the pointer")
    compared = {handle_region["address"], context_region["address"],
                buffer_region["address"]}
    context_end = context_offset + fc.CONTEXT_SIZE
    guard_ranges = []
    if context_offset:
        guard_ranges.append((0, context_offset))
    if context_end < len(context_pre):
        guard_ranges.append((context_end, len(context_pre) - context_end))
    pointer = fc.BUFFER_BASE + (_register(experiment, "RCX") & 0xFFFFFFFF) * fc.SLOT_STRIDE
    unaccounted = [
        {"region": context_region["address"], "offset": start, "length": length,
         "reason": "original-only guard bytes changed"}
        for start, length in guard_ranges
        if context_pre[start:start + length] != context_post[start:start + length]
    ]
    unobserved = [
        {"region": region["address"], "reason": "not compared by this adapter"}
        for region in experiment.get("regions", [])
        if region["address"] not in compared
    ]
    accounting = {
        "compared": [
            {"region": handle_region["address"], "offset": offset,
             "length": len(handle_pre), "kind": "preservation"},
            {"region": buffer_region["address"], "offset": 0,
             "length": len(buffer_pre), "kind": "preservation"},
            {"region": context_region["address"], "offset": context_offset,
             "length": fc.CONTEXT_SIZE, "kind": "candidate-observed object"},
        ],
        "pointer_roles": [
            {"region": context_region["address"],
             "offset": context_offset + pointer, "length": 8,
             "role": "stored_buffer"},
        ],
        "guards": [
            {"region": context_region["address"], "offset": start,
             "length": length, "kind": "original-only unchanged"}
            for start, length in guard_ranges
        ],
        "unobserved": unobserved,
    }
    return {
        "slot": _register(experiment, "RCX") & 0xFFFFFFFF,
        "selector": _register(experiment, "R9") & 0xFFFFFFFF,
        "buffer_first_dword": int.from_bytes(
            buffer_pre[buffer_offset:buffer_offset + 4], "little"),
        "context_address": context_address,
        "buffer_address": buffer_address,
        "context_pre": context_pre[context_offset:context_offset + fc.CONTEXT_SIZE],
        "context_post": context_post[context_offset:context_offset + fc.CONTEXT_SIZE],
        "handle_preserved": handle_pre == handle_post,
        "buffer_preserved": buffer_pre == buffer_post,
        "rax": int(result["registers"]["RAX"], 16),
        "rbp": int(result["registers"]["RBP"], 16),
        "rbp_initial": int(result["initial_registers"]["RBP"], 16),
        "compared_regions": sorted(compared),
        "uncompared_regions": sorted(record["region"] for record in unobserved),
        "unaccounted_effects": unaccounted,
        "accounting": accounting,
        "original_only_context_bytes": sum(length for _start, length in guard_ranges),
    }


def force_wireframe_roles(experiment: dict, result: dict) -> dict:
    returned = _region_records(experiment, result)
    object_address = _register(experiment, "RDI")
    value = _register(experiment, "RSI") & 0xFF
    region, start = _containing(experiment, object_address, 1, "object")
    pre, post = _bytes(returned[region["address"]])
    offset = object_address - start
    if offset >= len(pre):
        raise ExperimentError("the object pointer is outside the declared region")
    object_pre, object_post = pre[offset:], post[offset:]
    if len(object_pre) < 0x195:
        raise ExperimentError(
            "the object from the declared interior pointer is too small")
    guard_changed = offset > 0 and pre[:offset] != post[:offset]
    unobserved = [
        {"region": other["address"], "reason": "not compared by this adapter"}
        for other in experiment.get("regions", [])
        if other["address"] != region["address"]
    ]
    accounting = {
        "compared": [{"region": region["address"], "offset": offset,
                      "length": len(object_pre), "kind": "object"}],
        "pointer_roles": [],
        "guards": ([{"region": region["address"], "offset": 0,
                     "length": offset, "kind": "original-only unchanged"}]
                   if offset else []),
        "unobserved": unobserved,
    }
    return {
        "value": value,
        "size": len(object_pre),
        "pre": object_pre,
        "post": object_post,
        "rax": int(result["registers"]["RAX"], 16),
        "rbp": int(result["registers"]["RBP"], 16),
        "rbp_initial": int(result["initial_registers"]["RBP"], 16),
        "compared_regions": [region["address"]],
        "uncompared_regions": sorted(record["region"] for record in unobserved),
        "unaccounted_effects": ([{"region": region["address"], "offset": 0,
                                  "length": offset,
                                  "reason": "original-only guard bytes changed"}]
                                if guard_changed else []),
        "accounting": accounting,
    }


def set_constant_protocol(roles: dict) -> str:
    """Candidate development serialization for the constant-buffer host input."""
    first = roles["buffer_first_dword"]
    return "\n".join((
        "gfx_set_constant_buffer", str(roles["slot"]),
        f"{roles['selector']:08x}",
        "absent" if first is None else f"{first:08x}",
        roles["context_pre"].hex(),
    )) + "\n"


def force_wireframe_protocol(roles: dict) -> str:
    """Candidate development serialization for the force-wireframe host input."""
    return "\n".join((
        "gfx_force_wireframe", f"{roles['value']:02x}", str(roles["size"]),
        roles["pre"].hex(),
    )) + "\n"


def compare_set_constant(roles: dict, observed: dict | None,
                         error: str | None) -> list[str]:
    failures: list[str] = []
    if error is not None:
        return [error]
    if observed is None:
        return ["no candidate observation"]
    if observed.get("function") not in (None, "gfx_set_constant_buffer"):
        return ["the candidate observation is for a different function"]
    if observed.get("context_size") != fc.CONTEXT_SIZE:
        failures.append("the candidate context size is not 0x130")
    if observed.get("returned_context") is not True:
        failures.append("the candidate did not return the context")
    if observed.get("stored_buffer") != "argument":
        failures.append("the candidate did not store the buffer argument")
    if observed.get("handle_preserved") is not roles["handle_preserved"]:
        failures.append("the original and candidate handle-preservation effects differ")
    if observed.get("buffer_preserved") is not roles["buffer_preserved"]:
        failures.append("the original and candidate buffer-preservation effects differ")
    try:
        pre = bytes.fromhex(observed["pre"])
        post = bytes.fromhex(observed["post"])
    except (KeyError, TypeError, ValueError):
        return failures + ["the candidate payloads are not valid hex"]
    if len(pre) != fc.CONTEXT_SIZE or len(post) != fc.CONTEXT_SIZE:
        return failures + ["the candidate context payloads are not 0x130"]
    if pre != roles["context_pre"]:
        failures.append("the candidate did not start from the experiment context pre-state")
    pointer = fc.BUFFER_BASE + roles["slot"] * fc.SLOT_STRIDE
    for offset in range(fc.CONTEXT_SIZE):
        if pointer <= offset < pointer + 8:
            continue
        if post[offset] != roles["context_post"][offset]:
            failures.append(
                f"the candidate context differs at {offset:#x} "
                f"({post[offset]:#04x} vs {roles['context_post'][offset]:#04x})")
            break
    stored = int.from_bytes(roles["context_post"][pointer:pointer + 8], "little")
    if stored != roles["buffer_address"]:
        failures.append(
            f"the original stored {stored:#x}, not the buffer region "
            f"{roles['buffer_address']:#x}")
    if roles["rax"] != roles["context_address"]:
        failures.append("the original did not leave the context base in RAX")
    if roles["rbp"] != roles["rbp_initial"]:
        failures.append("the original did not preserve RBP")
    return failures


def compare_force_wireframe(roles: dict, observed: dict | None,
                            error: str | None) -> list[str]:
    failures: list[str] = []
    if error is not None:
        return [error]
    if observed is None:
        return ["no candidate observation"]
    if observed.get("function") != "gfx_force_wireframe":
        return ["the candidate observation is for a different function"]
    if observed.get("object_size") != roles["size"]:
        failures.append("the candidate object extent differs")
    if observed.get("value") != roles["value"]:
        failures.append("the candidate value differs")
    try:
        pre = bytes.fromhex(observed["pre"])
        post = bytes.fromhex(observed["post"])
    except (KeyError, TypeError, ValueError):
        return failures + ["the candidate payloads are not valid hex"]
    if len(pre) != roles["size"] or len(post) != roles["size"]:
        return failures + ["the candidate object payloads have the wrong extent"]
    if pre != roles["pre"]:
        failures.append("the candidate did not start from the experiment pre-state")
    if post != roles["post"]:
        failures.append("the candidate object post-state differs from the original")
    if roles["rbp"] != roles["rbp_initial"]:
        failures.append("the original did not preserve RBP")
    return failures


REGISTRY = {
    "gfx_set_constant_buffer": {
        "original": "_GfxSetConstantBuffer",
        "scope": "function",
        "entry_registers": ["RDI", "RSI", "RCX", "R9", "RBP"],
        "exit_registers": ["RAX", "RBP"],
        "roles": set_constant_roles,
        "protocol": set_constant_protocol,
        "compare": compare_set_constant,
    },
    "gfx_force_wireframe": {
        "original": "_GfxForceWireframe",
        "scope": "function",
        "entry_registers": ["RDI", "RSI", "RBP"],
        "exit_registers": ["RAX", "RBP"],
        "roles": force_wireframe_roles,
        "protocol": force_wireframe_protocol,
        "compare": compare_force_wireframe,
    },
}
FUNCTIONS = tuple(REGISTRY)
