"""Candidate function-experiment role adapters.

The trusted validator owns validation/function_compare.py: the frozen corpus,
host runner, one host-input serializer, one observation parser and one effect
comparator. This module declares, per reconstructed function, which registers
and memory extents carry the compared roles and what the typed host input is.
It contains no second serializer, parser or generic memory comparator. Pointer
values are normalised into declared roles; a candidate-unobservable register is
recorded as unobservable instead of being counted as compared.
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


def _region(original: dict, address: int, size: int,
            role: str = "required") -> tuple[dict, int]:
    try:
        return fc.region_at(original["regions"], address, size)
    except fc.ObservationError:
        raise MissingObservation(role) from None


def _guards(region: dict, ranges: list[tuple[int, int]]) -> tuple[list[dict], list[dict]]:
    """Split the original-only guard ranges into unchanged and changed effects."""
    unchanged, changed = [], []
    for start, length in ranges:
        entry = {"region": hex(region["address"]), "offset": start,
                 "length": length}
        if region["pre"][start:start + length] == region["post"][start:start + length]:
            unchanged.append(dict(entry, kind="original-only unchanged"))
        else:
            changed.append(dict(entry, reason="original-only guard bytes changed"))
    return unchanged, changed


def _candidate_unobservable(*names: str) -> tuple[dict, ...]:
    return tuple({"name": name,
                  "reason": "the candidate host does not expose this register"}
                 for name in names)


def set_constant_observation(original: dict) -> dict:
    """The normalized roles of one `_GfxSetConstantBuffer` invocation."""
    registers = original["registers"]
    handle_address = registers["RDI"]
    buffer_address = registers["RSI"]
    slot = registers["RCX"] & 0xFFFFFFFF
    selector = registers["R9"] & 0xFFFFFFFF
    handle_region, handle_offset = _region(original, handle_address, 8, "handle")
    handle_pre = handle_region["pre"][handle_offset:handle_offset + 8]
    handle_post = handle_region["post"][handle_offset:handle_offset + 8]
    context_address = int.from_bytes(handle_pre, "little")
    context_region, context_offset = _region(
        original, context_address, fc.CONTEXT_SIZE, "context")
    buffer_region, buffer_offset = _region(original, buffer_address, 4, "buffer")
    context_end = context_offset + fc.CONTEXT_SIZE
    context_pre = context_region["pre"][context_offset:context_end]
    context_post = context_region["post"][context_offset:context_end]
    buffer_pre = buffer_region["pre"]
    buffer_post = buffer_region["post"]
    ranges = []
    if context_offset:
        ranges.append((0, context_offset))
    if context_end < len(context_region["pre"]):
        ranges.append((context_end, len(context_region["pre"]) - context_end))
    guards, unaccounted = _guards(context_region, ranges)
    pointer = fc.BUFFER_BASE + slot * fc.SLOT_STRIDE
    handle_preserved = handle_pre == handle_post
    # The candidate host represents exactly the four-byte input value; any
    # additional original buffer bytes are original-only effects.
    buffer_four_pre = buffer_pre[buffer_offset:buffer_offset + 4]
    buffer_four_post = buffer_post[buffer_offset:buffer_offset + 4]
    buffer_preserved = buffer_four_pre == buffer_four_post
    buffer_ranges = []
    if buffer_offset:
        buffer_ranges.append((0, buffer_offset))
    if buffer_offset + 4 < len(buffer_pre):
        buffer_ranges.append(
            (buffer_offset + 4, len(buffer_pre) - buffer_offset - 4))
    buffer_guards, buffer_unaccounted = _guards(buffer_region, buffer_ranges)
    return {
        "function": "gfx_set_constant_buffer",
        "extent": fc.CONTEXT_SIZE,
        "pre": context_pre,
        "post": context_post,
        "host": {
            "slot": slot, "selector": selector,
            "buffer_first_dword": int.from_bytes(buffer_four_pre, "little")},
        "fields": {"context_size": fc.CONTEXT_SIZE, "returned_context": True,
                   "stored_buffer": "argument",
                   "handle_preserved": handle_preserved,
                   "buffer_preserved": buffer_preserved},
        "pointer_roles": ({
            "offset": pointer, "length": 8, "address": buffer_address,
            "role": "the original stored buffer pointer",
            "region": context_region["address"],
            "region_offset": context_offset + pointer},),
        "registers": (
            {"name": "RAX", "value": original["exit_registers"]["RAX"],
             "expected": context_address,
             "role": "the original returned context base in RAX"},
            {"name": "RBP", "value": original["exit_registers"]["RBP"],
             "expected": registers["RBP"],
             "role": "the original preserved RBP"},
        ),
        "unobservable": _candidate_unobservable("RAX", "RBP"),
        "compared": (
            {"region": handle_region["address"], "offset": handle_offset,
             "length": 8, "kind": "preservation"},
            {"region": buffer_region["address"], "offset": buffer_offset,
             "length": 4, "kind": "preservation"},
            {"region": context_region["address"], "offset": context_offset,
             "length": fc.CONTEXT_SIZE, "kind": "candidate-observed object"},
        ),
        "guards": guards + buffer_guards,
        "unaccounted_effects": unaccounted + buffer_unaccounted,
    }


def force_wireframe_observation(original: dict) -> dict:
    """The normalized roles of one `_GfxForceWireframe` invocation."""
    registers = original["registers"]
    object_address = registers["RDI"]
    value = registers["RSI"] & 0xFF
    region, offset = _region(original, object_address, 1, "object")
    object_pre = region["pre"][offset:]
    object_post = region["post"][offset:]
    if len(object_pre) < 0x195:
        raise ExperimentError(
            "the object from the declared interior pointer is too small")
    guards, unaccounted = _guards(
        region, [(0, offset)] if offset else [])
    return {
        "function": "gfx_force_wireframe",
        "extent": len(object_pre),
        "pre": object_pre,
        "post": object_post,
        "host": {"value": value, "size": len(object_pre)},
        "fields": {"object_size": len(object_pre), "value": value},
        "registers": (
            {"name": "RBP", "value": original["exit_registers"]["RBP"],
             "expected": registers["RBP"],
             "role": "the original preserved RBP"},
        ),
        "unobservable": _candidate_unobservable("RBP"),
        "compared": ({"region": region["address"], "offset": offset,
                      "length": len(object_pre), "kind": "object"},),
        "guards": guards,
        "unaccounted_effects": unaccounted,
    }


REGISTRY = {
    "gfx_set_constant_buffer": {
        "original": "_GfxSetConstantBuffer",
        "scope": "function",
        "entry_registers": ["RDI", "RSI", "RCX", "R9", "RBP"],
        "exit_registers": ["RAX", "RBP"],
        "observe": set_constant_observation,
    },
    "gfx_force_wireframe": {
        "original": "_GfxForceWireframe",
        "scope": "function",
        "entry_registers": ["RDI", "RSI", "RBP"],
        "exit_registers": ["RAX", "RBP"],
        "observe": force_wireframe_observation,
    },
}
FUNCTIONS = tuple(REGISTRY)
