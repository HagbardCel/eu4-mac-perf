"""Differential comparison of a reconstructed engine function with the frozen reference.

One implementation owns the shared mechanisms: `protocol_text` serializes host
input, `host_observation`/`original_observation` parse candidate and original
evidence into one normalized shape, and `compare_observation` compares
normalized pre-state, post-state, register values and pointer roles. A function
adapter only declares which registers and memory extents carry those roles.

The frozen corpus is executed only after its pinned identities and layout are
verified; an unverified corpus is refused rather than compared. This verifies the
reference identity, not the historical capture-time qualification.
"""

from __future__ import annotations

import json
import math
import re
import struct
import subprocess
import tempfile
from functools import cache
from pathlib import Path

from tools import candidate as artifacts
from tools.evidence import EvidenceError, admit_output, admitted_output_file, sha256_bytes

REPO_ROOT = Path(__file__).resolve().parent.parent

PINNED_SCENARIOS_SHA256 = "c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88"
PINNED_REFERENCE_SHA256 = "34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e"

CONTEXT_SIZE = 0x130
SLOT_STRIDE = 0x10
WORD_COUNT_BASE = 0xC8
BUFFER_BASE = 0xD0
DIRTY_OFFSET = 0x128
COMMON_START = 0xB8
COMMON_END = CONTEXT_SIZE
BUFFER_MARKER = 0xFFFFFFFF
FORCE_WIREFRAME_OFFSET = 0x194
FORCE_WIREFRAME_SIZE = 0x1A0
HOST_TIMEOUT = 60

# The function-host input line order and encoding. This is the one serializer;
# the frozen corpus and a live-derived observation share it.
PROTOCOLS = {
    "gfx_set_constant_buffer": (("slot", "dec"), ("selector", "hex8"),
                                ("buffer_first_dword", "hex8_absent"),
                                ("pre", "bytes")),
    "gfx_force_wireframe": (("value", "hex2"), ("size", "dec"), ("pre", "bytes")),
}


class ObservationError(RuntimeError):
    """The host observation itself is malformed, so there is no result to compare."""


class HostUnavailable(RuntimeError):
    """The required function host could not be invoked."""


def hexint(value: str | int) -> int:
    return int(value, 16) if isinstance(value, str) else int(value)


def integer(value: str | int) -> int:
    """Decode one observed integer in the 64-bit address/register domain."""
    if isinstance(value, bool):
        raise ObservationError("an observed integer is a boolean")
    if isinstance(value, int):
        decoded = value
    elif (isinstance(value, str) and
          re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", value)):
        decoded = int(value, 16)
    else:
        raise ObservationError(f"{value!r} is not an observed integer")
    if not 0 <= decoded < 2**64:
        raise ObservationError(f"{value!r} is outside the 64-bit domain")
    return decoded


def _payload(record: dict, field: str) -> bytes:
    text = record.get(field)
    if not isinstance(text, str):
        raise ObservationError(f"the observed {field} payload is not a hex string")
    try:
        return bytes.fromhex(text)
    except ValueError:
        raise ObservationError(f"the observed {field} payload is not valid hex") from None


def protocol_text(spec: dict) -> str:
    """Serialize one function-host input from its declared typed fields."""
    function = spec["function"]
    schema = PROTOCOLS.get(function)
    if schema is None:
        raise ValueError(f"no function-host protocol for {function!r}")
    lines = [function]
    for name, encoding in schema:
        value = spec["pre"] if encoding == "bytes" else spec["host"].get(name)
        if encoding == "bytes":
            lines.append(value.hex())
        elif encoding == "dec":
            lines.append(str(int(value)))
        elif encoding == "hex2":
            lines.append(f"{value:02x}")
        elif encoding == "hex8":
            lines.append(f"{value:08x}")
        else:
            lines.append("absent" if value is None else f"{value:08x}")
    return "\n".join(lines) + "\n"


def fill_pattern(corpus: dict) -> bytes:
    """The corpus's declared context pre-state, interpreted from its own description."""
    pattern = corpus["memory"]["fill_pattern"]
    if pattern["kind"] != "linear_byte_pattern":
        raise ValueError(f"unsupported fill pattern {pattern['kind']!r}")
    return bytes(
        ((index * pattern["multiplier"]) + pattern["increment"]) & 0xFF
        for index in range(CONTEXT_SIZE)
    )


def path_label(selector: int) -> str:
    return "length_from_buffer" if selector == BUFFER_MARKER else "explicit_length"


def scenario_protocol(scenario: dict, context: bytes) -> dict:
    """The host input for one frozen scenario; shared with the tests."""
    first = scenario["buffer_first_dword"]
    return {"function": "gfx_set_constant_buffer", "pre": context,
            "host": {"slot": int(scenario["slot"]),
                     "selector": hexint(scenario["r9d"]),
                     "buffer_first_dword": None if first is None else hexint(first)}}


def wireframe_pattern(size: int) -> bytes:
    return bytes((index * 7 + 3) & 0xFF for index in range(size))


def layout_failures(corpus: dict) -> list[str]:
    """The documented offsets are part of the compared contract, not a free input."""
    layout = corpus["layout"]
    expected = {"word_count_base": WORD_COUNT_BASE, "pointer_base": BUFFER_BASE,
                "dirty": DIRTY_OFFSET, "slot_stride": SLOT_STRIDE,
                "canary_before_start": COMMON_START, "canary_after_end": 0x139}
    return [f"corpus layout {key}={layout.get(key)!r}, expected {value:#x}"
            for key, value in expected.items()
            if hexint(layout.get(key, -1)) != value]


def identity_failures(scenarios_data: bytes, reference_data: bytes) -> list[str]:
    """Pinned identities of the two corpus files, verified from their bytes once."""
    failures = []
    for name, data, pinned in (
            ("scenarios.json", scenarios_data, PINNED_SCENARIOS_SHA256),
            ("reference.json", reference_data, PINNED_REFERENCE_SHA256)):
        digest = sha256_bytes(data)
        if digest != pinned:
            failures.append(
                f"{name} sha256 {digest} is not the pinned identity {pinned}")
    return failures


def host_observation(observed: dict | None, function: str, extent: int) -> dict:
    """Decode one candidate-host observation once, with the common completion checks."""
    if not isinstance(observed, dict):
        raise ObservationError("the host observation is not a JSON object")
    if observed.get("function") != function:
        raise ObservationError("the host observation is for a different function")
    pre, post = _payload(observed, "pre"), _payload(observed, "post")
    if len(pre) != extent or len(post) != extent:
        raise ObservationError(
            f"the host observed {len(pre)}/{len(post)} bytes, expected {extent}")
    return {"pre": pre, "post": post,
            "fields": {name: value for name, value in observed.items()
                       if name not in ("function", "pre", "post")}}


def original_observation(result: dict, declared=()) -> dict:
    """Decode one admitted original result once, for every evidence source."""
    if not isinstance(result, dict):
        raise ObservationError("the original result is not an object")
    try:
        records = result["regions"]
        initial, final = result["initial_registers"], result["registers"]
    except (KeyError, TypeError):
        raise ObservationError("the original result has no regions or registers") from None
    if (not isinstance(records, list) or not isinstance(initial, dict)
            or not isinstance(final, dict)):
        raise ObservationError("the original result is malformed")
    collected = []
    for record in records:
        if not isinstance(record, dict):
            raise ObservationError("an original result region is not an object")
        address = integer(record.get("address"))
        pre, post = _payload(record, "pre"), _payload(record, "post")
        if len(pre) != len(post):
            raise ObservationError("an original region changed extent")
        for previous in collected:
            other = previous["address"]
            for phase, body in (("pre", pre), ("post", post)):
                low = max(address, other)
                high = min(address + len(body),
                           other + len(previous[phase]))
                if low >= high:
                    continue
                if (previous[phase][low - other:high - other] !=
                        body[low - address:high - address]):
                    raise ObservationError(
                        f"overlapping observed {phase} bytes disagree at {low:#x}")
        collected.append({"address": address, "pre": pre, "post": post})
    regions = {}
    for item in collected:
        # Keep the larger extent; role-specific slices still read their own bytes.
        previous = regions.get(item["address"])
        if previous is None or len(item["pre"]) > len(previous["pre"]):
            regions[item["address"]] = item
    return {
        "regions": list(regions.values()),
        "declared": sorted({integer(address) for address in declared}),
        "registers": {name.upper(): integer(value) for name, value in initial.items()},
        "exit_registers": {name.upper(): integer(value) for name, value in final.items()}}


def region_at(regions: list[dict], address: int, size: int) -> tuple[dict, int]:
    """The declared original region containing `address + size`, and its offset."""
    for region in regions:
        if (region["address"] <= address
                and address + size <= region["address"] + len(region["pre"])):
            return region, address - region["address"]
    raise ObservationError(f"no original region contains {address:#x}+{size}")


def compare_observation(spec: dict, observed: dict | None,
                        error: str | None) -> list[str]:
    """Compare one normalized original expectation with one candidate observation."""
    if error is not None:
        return [error]
    observation = host_observation(observed, spec["function"], spec["extent"])
    fields = observation["fields"]
    def same_field(name: str, expected: object) -> bool:
        if name not in fields:
            return False
        value = fields[name]
        if isinstance(expected, (bool, int)):
            return type(value) is type(expected) and value == expected
        return value == expected

    failures = [
        f"the candidate {name.replace('_', ' ')} is {fields.get(name)!r}, "
        f"expected {expected!r}"
        for name, expected in spec["fields"].items()
        if not same_field(name, expected)]
    pre, post = observation["pre"], observation["post"]
    if pre != spec["pre"]:
        failures.append("the candidate did not start from the original pre-state")
    start, stop = spec.get("window", (0, spec["extent"]))
    roles = spec.get("pointer_roles", ())
    shown = {offset for role in roles
             for offset in range(role["offset"], role["offset"] + role["length"])}
    differing = [offset for offset in range(start, stop)
                 if offset not in shown and post[offset] != spec["post"][offset - start]]
    if differing:
        failures.append(
            "the candidate post-state differs at "
            + ", ".join(f"{offset:#x}" for offset in differing[:8])
            + (" ..." if len(differing) > 8 else ""))
    for role in roles:
        stored = int.from_bytes(
            spec["post"][role["offset"] - start:
                         role["offset"] - start + role["length"]], "little")
        if stored != role["address"]:
            failures.append(
                f"{role['role']}: {stored:#x}, expected {role['address']:#x}")
    for register in spec.get("registers", ()):
        if register["value"] != register["expected"]:
            failures.append(
                f"{register['role']}: {register['value']:#x}, "
                f"expected {register['expected']:#x}")
    declared = spec.get("declared")
    if declared is not None:
        changed = {index for index in range(spec["extent"]) if pre[index] != post[index]}
        extra = sorted(changed - declared)
        if extra:
            failures.append(
                "the candidate changed bytes outside the declared fields: "
                + ", ".join(f"{offset:#x}" for offset in extra[:8]))
    return failures


def accounting(spec: dict, uncompared: list[str]) -> dict:
    """The declared effect accounting of one comparison."""
    return {
        "compared": [
            dict(entry, region=hex(entry["region"]))
            for entry in spec.get("compared", ())],
        "pointer_roles": [
            {"region": hex(role["region"]),
             "offset": role.get("region_offset", role["offset"]),
             "length": role["length"], "role": role["role"]}
            for role in spec.get("pointer_roles", ())],
        "guards": spec.get("guards", []),
        "unobserved": [{"region": address, "reason": "not compared by this adapter"}
                       for address in uncompared],
    }


def run_host(host: Path, stdin_text: str, workdir: Path,
             runner=None) -> tuple[dict | None, str | None]:
    """Execute one already serialized experiment input through the shared host."""
    if not isinstance(stdin_text, str) or not stdin_text:
        return None, "the host input is not serialized experiment text"
    command = [str(host)]
    try:
        if runner is None:
            process = subprocess.run(
                command, input=stdin_text, capture_output=True, text=True, timeout=HOST_TIMEOUT
            )
        else:
            process = runner(command, workdir, stdin_text=stdin_text)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise HostUnavailable(f"host invocation failed: {exc}") from exc
    if process.returncode == 2 and (process.stderr or "").startswith("error="):
        raise HostUnavailable(
            f"host refused the serialized experiment: {process.stderr.strip()}")
    if process.returncode != 0:
        return None, f"host exited {process.returncode}: {process.stderr.strip()}"
    try:
        observation = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise HostUnavailable(f"host result unreadable: {exc}") from exc
    if not isinstance(observation, dict):
        raise HostUnavailable("host observation is not a JSON object")
    return observation, None


def force_wireframe_spec(value: int, size: int, pre: bytes | None = None) -> dict:
    """The host input and static contract of one `_GfxForceWireframe` observation."""
    if pre is None:
        pre = wireframe_pattern(size)
    if len(pre) != size:
        raise ValueError("the declared object pre-state is not `size` bytes")
    post = bytearray(pre)
    if FORCE_WIREFRAME_OFFSET < size:
        post[FORCE_WIREFRAME_OFFSET] = value & 0xFF
    return {"function": "gfx_force_wireframe", "extent": size, "pre": pre,
            "post": bytes(post), "host": {"value": value, "size": size},
            "fields": {"object_size": size, "value": value}}


def compare_case(scenario: dict, expected: dict | None, corpus: dict, context: bytes,
                 observed: dict | None) -> list[str]:
    """Reconcile one row; returns every disagreement, with the row id as the prefix."""
    tag = scenario["id"]
    if expected is None:
        return [f"{tag}: the reference has no row for this scenario input"]
    if observed is None:
        return [f"{tag}: no observation"]
    selector, slot = hexint(scenario["r9d"]), int(scenario["slot"])
    checks = (
        (slot == expected.get("slot"),
         "the reference row's slot is not the scenario's"),
        (hexint(expected.get("r9d", "0xdeadbeef")) == selector,
         "the reference row's selector is not the scenario's"),
        (expected.get("path") == path_label(selector),
         f"the reference row's path is not what selector {selector:#x} selects"),
        (expected.get("qualified") is True,
         "the frozen reference row is not qualified"),
        (expected.get("uninitialized_reads") == [],
         "the frozen reference row read uninitialized constructed state"),
    )
    failures = [f"{tag}: {message}" for ok, message in checks if not ok]
    try:
        window_before = bytes.fromhex(expected.get("ctx_window_before", ""))
        window_after = bytes.fromhex(expected.get("ctx_window_after", ""))
    except ValueError:
        return failures + [f"{tag}: the reference row has malformed context bytes"]
    length = COMMON_END - COMMON_START
    if len(window_before) < length or len(window_after) < length:
        return failures + [f"{tag}: the reference row's compared window is too short"]
    reference_before, reference_after = window_before[:length], window_after[:length]
    context_base = hexint(corpus["memory"]["ctx"])
    buffer_base = hexint(corpus["memory"]["buffer"])
    word_count = WORD_COUNT_BASE + slot * SLOT_STRIDE
    pointer = BUFFER_BASE + slot * SLOT_STRIDE
    declared = (set(range(word_count, word_count + 4))
                | set(range(pointer, pointer + 8)) | {DIRTY_OFFSET})
    checks = (
        (hexint(expected.get("ctx_window_base", "0x0")) == context_base + COMMON_START,
         "the reference row's window is not the declared common region"),
        (reference_before == context[COMMON_START:COMMON_END],
         "the frozen reference began from a different context pre-state"),
    )
    failures += [f"{tag}: {message}" for ok, message in checks if not ok]
    reference_changed = {COMMON_START + index for index in range(length)
                         if reference_before[index] != reference_after[index]}
    if not reference_changed <= declared:
        failures.append(
            f"{tag}: the frozen reference changed bytes outside the declared fields: "
            f"{sorted(reference_changed - declared)}")
    buffer_absent = scenario["buffer_first_dword"] is None
    spec = {
        "function": "gfx_set_constant_buffer", "extent": CONTEXT_SIZE,
        "pre": context, "post": reference_after,
        "window": (COMMON_START, COMMON_END),
        "pointer_roles": ({"offset": pointer, "length": 8, "address": buffer_base,
                           "role": "the reference row's stored buffer pointer"},),
        "fields": {"context_size": CONTEXT_SIZE, "returned_context": True,
                   "stored_buffer": "argument", "handle_preserved": True,
                   "buffer_absent": buffer_absent,
                   "buffer_preserved": None if buffer_absent else True},
        "registers": ({"name": "RAX", "value": hexint(
            expected.get("final_registers", {}).get("RAX", "0xdeadbeef")),
            "expected": context_base,
            "role": "the reference row's final RAX"},),
        "declared": declared,
    }
    return failures + compare_observation(spec, observed, None)


def _refused(failures: list[str]) -> dict:
    """An unverified corpus establishes nothing; refuse before executing."""
    return {"executed": False, "total": 0, "passed": 0, "failed": 0,
            "identity_failures": failures, "verdicts": []}


def run_corpus(host: Path, scenarios_path: Path, reference_path: Path,
               runner=None) -> dict:
    """Run every frozen row through the host and return per-case verdicts and counts."""
    # One read per file; identities are verified before either document is decoded.
    scenarios_data = Path(scenarios_path).read_bytes()
    reference_data = Path(reference_path).read_bytes()
    failures = identity_failures(scenarios_data, reference_data)
    if failures:
        return _refused(failures)
    corpus = json.loads(scenarios_data)
    reference = json.loads(reference_data)
    if reference.get("canonical", {}).get("scenarios_sha256") != PINNED_SCENARIOS_SHA256:
        failures = ["the reference is not bound to the pinned scenarios.json digest"]
    failures += layout_failures(corpus)
    if failures:
        return _refused(failures)
    context = fill_pattern(corpus)
    recorded = {
        result.get("id"): result
        for result in reference.get("canonical", {}).get("results", [])
    }

    verdicts = []
    with tempfile.TemporaryDirectory(prefix="constant-buffer-") as temporary:
        workdir = Path(temporary)
        for scenario in corpus["scenarios"]:
            observed, error = run_host(
                Path(host), protocol_text(scenario_protocol(scenario, context)),
                workdir, runner=runner)
            if error is not None:
                case_failures, kind = [f"{scenario['id']}: {error}"], "execution_error"
            else:
                try:
                    case_failures = compare_case(
                        scenario, recorded.get(scenario["id"]), corpus, context, observed)
                except ObservationError as exc:
                    raise HostUnavailable(
                        f"host observation is malformed: {exc}") from None
                kind = "mismatch" if case_failures else "match"
            verdicts.append(
                {"id": scenario["id"], "ok": not case_failures, "kind": kind,
                 "failures": case_failures, "observation": observed})
    passed = sum(1 for verdict in verdicts if verdict["ok"])
    return {
        "total": len(verdicts), "passed": passed, "failed": len(verdicts) - passed,
        "executed": True,
        "execution_errors": [verdict for verdict in verdicts
                             if verdict["kind"] == "execution_error"],
        "identity_failures": failures, "verdicts": verdicts,
    }


# --- Live native differential -------------------------------------------------
#
# One reconstructed `_GfxCreateDepthStencilState` invocation is compared between
# two admitted authentic acquisitions: the original entry and the installed
# replacement. The contract is the verified original body (0x15e9d61): a
# 0x4c-byte header, the 0x28-byte descriptor supplied in RSI and copied to
# +0x24, and the converted depth, stencil and compare fields written by
# `SOpenGLDepthStencilState::Init`. The five bytes no original instruction
# writes are allocator memory, not effects. Execution provenance, dispatch and
# lifecycle admission belong to `tools.trace.admit_acquisition`; this module
# owns semantic correspondence and effect comparison only.

DEPTH_STATE_FUNCTION = "_GfxCreateDepthStencilState"
DEPTH_STATE_ENTRY = "0x15e9d61"
DEPTH_STATE_SIZE = 0x4C
DEPTH_DESCRIPTOR_SIZE = 0x28
DEPTH_STATE_UNWRITTEN = (0x02, 0x03, 0x09, 0x0A, 0x0B)


def _native_region(record: dict, phase: str, name: str, size: int) -> tuple[int, bytes]:
    """One declared native memory region, admitted by extent and identity."""
    values = (record.get("memory") or {}).get(phase)
    observed = (values or {}).get(name)
    if (not isinstance(observed, dict) or not isinstance(observed.get("address"), int)
            or not isinstance(observed.get("bytes"), str)):
        raise ObservationError(f"the {phase} {name} region was not observed")
    try:
        payload = bytes.fromhex(observed["bytes"])
    except ValueError:
        raise ObservationError(f"the {phase} {name} payload is not valid hex") from None
    if len(payload) != size:
        raise ObservationError(f"the {phase} {name} region has the wrong extent")
    return observed["address"], payload


def _overlaps(first: int, first_size: int, second: int, second_size: int) -> bool:
    return first < second + second_size and second < first + first_size


def _admitted_invocation(observation: dict) -> tuple:
    if not isinstance(observation, dict) or observation.get("status") != "observed":
        raise ObservationError("the observation is not a complete admitted invocation")
    if (observation.get("admission") or {}).get("complete") is not True:
        raise ObservationError("the retained invocations are incomplete")
    registers = observation.get("registers") or {}
    entry, final = registers.get("entry") or {}, registers.get("exit") or {}
    image_base = observation.get("image_base")
    return_address = observation.get("return_address")
    if not isinstance(image_base, int) or not isinstance(return_address, int):
        raise ObservationError("the observation has no image base or return boundary")
    return image_base, return_address, entry, final


def native_create_state(observation: dict, request: dict, descriptor_size: int,
                        object_size: int) -> dict:
    """Normalize one admitted live create-state invocation at the recovered ABI."""
    image_base, return_address, entry, final = _admitted_invocation(observation)
    returned = final.get("rax")
    descriptor_register = entry.get("rsi")
    if not isinstance(returned, int) or not isinstance(descriptor_register, int):
        raise ObservationError("the declared ABI registers were not observed")
    entry_address, descriptor = _native_region(
        observation, "entry", "description", descriptor_size)
    exit_address, exit_descriptor = _native_region(
        observation, "exit", "description", descriptor_size)
    if entry_address != descriptor_register:
        raise ObservationError("the observed descriptor is not the RSI argument")
    if exit_address != entry_address:
        raise ObservationError("the descriptor identity changed between entry and exit")
    object_address, effect = None, None
    if returned != 0:
        object_address, effect = _native_region(
            observation, "exit", "object", object_size)
        if object_address != returned:
            raise ObservationError("the observed object is not the returned pointer")
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "rva": request.get("rva"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "descriptor": descriptor,
        "preserved": descriptor == exit_descriptor,
        "returned": returned != 0,
        "aliased": returned == descriptor_register,
        "overlaps": returned != 0 and _overlaps(
            object_address, object_size, entry_address, descriptor_size),
        "object": effect,
    }


def _disposition(findings: list[str], kind: str,
                 excluded: tuple[int, ...] = ()) -> dict:
    return {"disposition": kind, "findings": findings,
            "excluded_offsets": [hex(offset) for offset in excluded]}


def _execution_mode(state: dict) -> str | None:
    record = state.get("record")
    mode = record.get("mode") if isinstance(record, dict) else None
    return mode if mode in ("gl", "gl-live", "metal-live") else None


# Only these pairs are scientific comparisons. The reversed directions and
# same-configuration pairs are not required and are refused.
ALLOWED_PAIRS = (("gl", "gl-live"), ("gl", "metal-live"), ("gl-live", "metal-live"))


SET_SHADER_ENTRY = "0x15ebbb0"
SET_TEXTURES_ENTRY = "0x15ecbf2"
SETTER_ENTRY = "0x15ebf41"
SETTER_FUNCTION = "_GfxSetVertexBuffers"
SETTER_EFFECTS = ("vertex-binding-state",)
SETTER_REGION_SIZE = 0x10D
SETTER_MASTER_BASE = 0x64
# Region-relative fields the setter may change; the rest must be preserved.
SETTER_CHANGED = ((0x00, 4), (0x08, 4), (0xCC, 8), (0xEC, 4), (0xFC, 4), (0x10C, 1))
SETTER_COMPARE = ("header_stride", "header_count", "pre_count", "pre_stride",
                  "post_count", "post_stride", "slot0_offset", "slot0_stride",
                  "shader_state", "slot0_entry_present", "dirty")


def _setter_u32(region: bytes, relative: int) -> int:
    return int.from_bytes(region[relative:relative + 4], "little")

def _setter_u64(region: bytes, relative: int) -> int:
    return int.from_bytes(region[relative:relative + 8], "little")


def native_set_vertex_buffers(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetVertexBuffers` observation.

    Only the vertex-binding contract is normalized: ABI arguments, the supplied
    buffer/header by role, master pre/post mutations, input preservation and the
    preservation of the rest of the captured region. Backend resource identity is
    never compared numerically across configurations.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    regions = {}
    for name, size in (("handle", 8), ("buffer_element", 8), ("buffer_header", 12)):
        regions[name] = (_native_region(observation, "entry", name, size),
                         _native_region(observation, "exit", name, size))
    (handle_address, handle), (handle_exit_address, handle_exit) = regions["handle"]
    (element_address, element), (element_exit_address, element_exit) = regions["buffer_element"]
    (header_address, header), (header_exit_address, header_exit) = regions["buffer_header"]
    master_address, master_entry = _native_region(
        observation, "entry", "master", SETTER_REGION_SIZE)
    exit_address, master_exit = _native_region(
        observation, "exit", "master", SETTER_REGION_SIZE)
    if handle_address != entry["rdi"] or _setter_u64(handle, 0) != handle_address:
        raise ObservationError("the handle is not the RDI master self-pointer")
    if master_address != _setter_u64(handle, 0) + SETTER_MASTER_BASE or \
            exit_address != master_address:
        raise ObservationError("the master region identity is not the handle's master")
    if element_address != entry["rdx"] or _setter_u64(element, 0) != header_address:
        raise ObservationError("the header is not the supplied buffer element")
    allowed = {offset for start, size in SETTER_CHANGED
               for offset in range(start, start + size)}
    unexpected = [offset for offset, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after and offset not in allowed]
    preserved = (handle == handle_exit and handle_exit_address == handle_address and
                 element == element_exit and element_exit_address == element_address and
                 header == header_exit and header_exit_address == header_address)
    shader_entry = _setter_u64(master_entry, 0x0C)
    shader_exit = _setter_u64(master_exit, 0x0C)
    if shader_entry == 0 and shader_exit == 0:
        shader_state = "null"
    elif shader_entry != 0 and shader_exit == shader_entry:
        shader_state = "present"
    else:
        shader_state = "changed"
    element_pointer = _setter_u64(element, 0)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        # The ABI reads the count and first slot as 32-bit values.
        "count": entry["rsi"] & 0xFFFFFFFF,
        "first_slot": entry["rcx"] & 0xFFFFFFFF,
        "offsets_present": entry["r8"] != 0,
        "strides_present": entry["r9"] != 0,
        "element_nonzero": element_pointer != 0,
        "shader_state": shader_state,
        "header_stride": _setter_u32(header, 0),
        "header_count": _setter_u32(header, 4),
        "header_identity_nonzero": _setter_u32(header, 8) != 0,
        "pre_count": _setter_u32(master_entry, 0x00),
        "pre_stride": _setter_u32(master_entry, 0x08),
        "post_count": _setter_u32(master_exit, 0x00),
        "post_stride": _setter_u32(master_exit, 0x08),
        "slot0_offset": _setter_u32(master_exit, 0xEC),
        "slot0_stride": _setter_u32(master_exit, 0xFC),
        "slot0_entry_present": _setter_u64(master_entry, 0xCC) != 0,
        "slot0_exit_is_supplied": (element_pointer != 0 and
                                   _setter_u64(master_exit, 0xCC) ==
                                   element_pointer),
        "dirty": master_exit[0x10C],
        "preserved": not unexpected,
        "inputs_preserved": preserved,
        "unexpected_changes": unexpected,
    }


SET_SHADER_FUNCTION = "_GfxSetShader"
SET_SHADER_MASTER_SIZE = 0x110
SET_SHADER_HEADER_SIZE = 0x78
SET_SHADER_CURRENT_OFFSET = 0x70
# Region-relative fields the shader setter may change: the current-shader
# pointer and the two dirty bytes. The rest must be preserved.
SET_SHADER_CHANGED = ((0x00, 8), (0xB8, 1), (0x100, 1))
SHADER_COMPARE = ("entry_pointer_role", "exit_pointer_role", "new_shader_nonzero",
                  "dirty_128_entry", "dirty_170_entry",
                  "dirty_128_exit", "dirty_170_exit")


def _shader_pointer_role(pointer: int, entry_pointer: int, new_pointer: int,
                         *, at_entry: bool) -> str:
    if pointer == 0:
        return "null"
    if pointer == new_pointer:
        return "new"
    if not at_entry and pointer == entry_pointer:
        return "entry"
    return "other"


def native_set_shader(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetShader` observation.

    The contract observes the original CPU transition: the current-shader
    pointer at `master + 0x70`, the two dirty bytes at `+0x128` / `+0x170`,
    input preservation and the absence of unexpected master changes. GL calls
    are not captured by this observation and remain a separate continuation
    boundary.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", SET_SHADER_MASTER_SIZE),
        _native_region(observation, "exit", "master", SET_SHADER_MASTER_SIZE))
    (header_address, header_entry), (header_exit_address, header_exit) = (
        _native_region(observation, "entry", "shader_header", SET_SHADER_HEADER_SIZE),
        _native_region(observation, "exit", "shader_header", SET_SHADER_HEADER_SIZE))
    if handle_address != entry["rdi"] or _setter_u64(handle, 0) != handle_address:
        raise ObservationError("the handle is not the RDI master self-pointer")
    if master_address != handle_address + SET_SHADER_CURRENT_OFFSET or \
            master_exit_address != master_address:
        raise ObservationError("the master region identity is not the handle's current-shader slot")
    if header_address != entry["rsi"] or header_exit_address != header_address:
        raise ObservationError("the shader header identity is not the RSI argument")
    allowed = {offset for start, size in SET_SHADER_CHANGED
               for offset in range(start, start + size)}
    unexpected = [offset for offset, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after and offset not in allowed]
    entry_pointer = _setter_u64(master_entry, 0x00)
    new_pointer = entry["rsi"]
    exit_pointer = _setter_u64(master_exit, 0x00)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "new_shader_nonzero": new_pointer != 0,
        "entry_pointer_role": _shader_pointer_role(
            entry_pointer, entry_pointer, new_pointer, at_entry=True),
        "exit_pointer_role": _shader_pointer_role(
            exit_pointer, entry_pointer, new_pointer, at_entry=False),
        "header_stages": (_setter_u32(header_entry, 0x04),
                          _setter_u32(header_entry, 0x08)),
        "header_attribute_count": _setter_u32(header_entry, 0x18),
        "dirty_128_entry": master_entry[0xB8],
        "dirty_170_entry": master_entry[0x100],
        "dirty_128_exit": master_exit[0xB8],
        "dirty_170_exit": master_exit[0x100],
        "master_preserved": not unexpected,
        "shader_header_preserved": header_entry == header_exit,
        "inputs_preserved": (handle == handle_exit and
                             handle_exit_address == handle_address and
                             header_entry == header_exit and
                             header_exit_address == header_address),
        "unexpected_changes": unexpected,
    }


def _admitted_provenance(normalized: dict, mode: str | None) -> bool:
    if mode == "gl":
        return (normalized["tier"] == "authentic-original"
                and normalized["candidate"] is None)
    return (mode in ("gl-live", "metal-live")
            and normalized["tier"] == "authentic-candidate"
            and isinstance(normalized["candidate"], dict))


def _authentic_observed_identity(state: dict) -> str | None:
    from tools import trace
    observation = state.get("observation")
    record = state.get("record")
    if (not isinstance(observation, dict) or not isinstance(record, dict)
            or record.get("mode") != "gl"
            or observation.get("evidence_tier") != "authentic-original"):
        return None
    return trace.observed_function_identity(observation.get("function"))


def _identity_problem(first: dict, second: dict, function: str | None = None,
                      entry: str | None = None) -> dict | None:
    """Check correspondence before applying a live contract, including direct calls."""
    from tools import trace
    left, right = first["request"], second["request"]
    rva = left.get("rva")
    if entry is not None and (rva != entry or right.get("rva") != entry):
        return _disposition([f"the observations are not of {function} at {entry}"],
                            "unsupported", ())
    observed_left = _authentic_observed_identity(first)
    observed_right = _authentic_observed_identity(second)
    observed = observed_left or observed_right
    corpus = cache(trace._corpus_aliases)

    def matches(one, two):
        return trace.same_function_identity(
            one, two, rva=rva, declared=observed is None, corpus=corpus)

    one = observed_left or left.get("function")
    two = observed_right or right.get("function")
    if observed_right and not observed_left:
        one, two = two, one
    if rva is None or rva != right.get("rva") or not matches(one, two):
        return _disposition(["the acquisitions are not of the same function and entry"],
                            "incomparable", ())
    if function is None:
        return _disposition(
            [f"no comparison contract covers {left.get('function')!r} "
             f"at {rva!r}; the observed effects are unsupported"], "unsupported", ())
    identities = (observed,) if observed else (one, two)
    if not all(matches(name, function) for name in identities):
        return _disposition([f"the observations are not of {function} at {entry}"],
                            "unsupported", ())
    return None


def _normalized_live_pair(reference: dict, candidate: dict, function: str, entry: str,
                          normalize, *sizes):
    if problem := _identity_problem(reference, candidate, function, entry):
        return None, problem
    modes = (_execution_mode(reference), _execution_mode(candidate))
    if modes not in ALLOWED_PAIRS:
        return None, _disposition(
            ["the execution configurations are not an admitted comparison pair"],
            "unsupported", ())
    try:
        original, replacement = (
            {**normalize(state["observation"], state["request"], *sizes), "mode": mode}
            for state, mode in zip((reference, candidate), modes))
    except ObservationError as error:
        return None, _disposition([str(error)], "incomplete", ())
    if not _admitted_provenance(original, modes[0]):
        return None, _disposition(
            ["the original reference has candidate provenance"
             if modes[0] == "gl"
             else "the reconstructed reference has no candidate provenance"],
            "unsupported", ())
    if not _admitted_provenance(replacement, modes[1]):
        return None, _disposition(["the candidate observation has no candidate provenance"],
                                  "unsupported", ())
    if original["executable_sha256"] != replacement["executable_sha256"]:
        return None, _disposition(["the two executions are not the same game build"],
                                  "unsupported", ())
    problems = []
    allow_shift = bool(reference.get("allow_invocation_shift")
                       and candidate.get("allow_invocation_shift"))
    if not allow_shift and original["invocation"] != replacement["invocation"]:
        problems.append(f"the invocation differs ({original['invocation']} vs "
                        f"{replacement['invocation']})")
    if original["caller_rva"] != replacement["caller_rva"]:
        problems.append(f"the calling context differs ({original['caller_rva']:#x} vs "
                        f"{replacement['caller_rva']:#x})")
    if problems:
        return None, _disposition(problems, "incomparable", ())
    return (original, replacement), None


def compare_set_vertex_buffers(reference: dict, candidate: dict) -> dict:
    """Compare the scoped vertex-binding contract of two admitted acquisitions."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SETTER_FUNCTION, SETTER_ENTRY, native_set_vertex_buffers)
    if problem:
        return problem
    original, replacement = pair
    domain = (1, 0, False, False, True)
    for label, state in (("original", original), ("reconstructed", replacement)):
        observed = (state["count"], state["first_slot"], state["offsets_present"],
                    state["strides_present"], state["element_nonzero"])
        if observed != domain:
            return _disposition(
                [f"the {label} observation is outside the admitted single-buffer "
                 "slot-0 domain"], "unsupported", ())
        if state["mode"] in ("gl", "gl-live") and not state["header_identity_nonzero"]:
            return _disposition(
                [f"the {label} observation has no allocated GL buffer identity"],
                "unsupported", ())
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in SETTER_COMPARE if original[field] != replacement[field]]
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["slot0_exit_is_supplied"]:
            findings.append(f"the {label} slot-0 pointer is not the supplied resource")
        if state["shader_state"] == "changed":
            findings.append(f"the {label} changed the current-shader pointer")
        if not state["preserved"]:
            findings.append(f"the {label} changed unexpected master offsets "
                            f"{[hex(o) for o in state['unexpected_changes']]}")
        if not state["inputs_preserved"]:
            findings.append(f"the {label} modified the supplied handle/element/header")
    result = _disposition(findings, "exact" if not findings else "divergent", ())
    if findings:
        result["failed_effects"] = list(SETTER_EFFECTS)
    return result


SET_TEXTURES_FUNCTION = "_GfxSetTextures"
SET_TEXTURES_MASTER_START = 0x98
SET_TEXTURES_MASTER_SIZE = 0xF0
SET_TEXTURES_TEXTURE_HEADER_SIZE = 0x44
SET_TEXTURES_SAMPLER_HEADER_SIZE = 0x2C
TEXTURES_EFFECTS = ("single-texture-binding-state",)
TEXTURES_COMPARE = ("count", "flags", "base_unit", "texture_array_nonzero",
                    "sampler_array_nonzero", "fallback_texture_nonzero",
                    "texture_name_nonzero", "sampler_signature_nonzero",
                    "texture_signature_initial_mismatch",
                    "texture_signature_changed",
                    "texture_signature_matches_sampler")


def native_set_textures(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetTextures` observation.

    The contract observes the original pointer walks, resolved single-texture
    arguments, preserved handle/master/arrays/sampler, and the texture cache
    signature becoming the sampler signature. Backend GL calls are outside this
    trace's memory observation and remain a separate continuation boundary.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", SET_TEXTURES_MASTER_SIZE),
        _native_region(observation, "exit", "master", SET_TEXTURES_MASTER_SIZE))
    (textures_address, textures), (textures_exit_address, textures_exit) = (
        _native_region(observation, "entry", "textures", 16),
        _native_region(observation, "exit", "textures", 16))
    (samplers_address, samplers), (samplers_exit_address, samplers_exit) = (
        _native_region(observation, "entry", "samplers", 16),
        _native_region(observation, "exit", "samplers", 16))
    (texture_address, texture_entry), (texture_exit_address, texture_exit) = (
        _native_region(observation, "entry", "texture_header",
                       SET_TEXTURES_TEXTURE_HEADER_SIZE),
        _native_region(observation, "exit", "texture_header",
                       SET_TEXTURES_TEXTURE_HEADER_SIZE))
    (sampler_address, sampler_entry), (sampler_exit_address, sampler_exit) = (
        _native_region(observation, "entry", "sampler_header",
                       SET_TEXTURES_SAMPLER_HEADER_SIZE),
        _native_region(observation, "exit", "sampler_header",
                       SET_TEXTURES_SAMPLER_HEADER_SIZE))
    if handle_address != entry["rdi"] or _setter_u64(handle, 0) != handle_address:
        raise ObservationError("the handle is not the RDI master self-pointer")
    if master_address != handle_address + SET_TEXTURES_MASTER_START or \
            master_exit_address != master_address:
        raise ObservationError(
            "the master region identity is not the handle's fallback slot")
    if textures_address != entry["rdx"] or textures_exit_address != textures_address:
        raise ObservationError("the texture array identity is not the RDX argument")
    if samplers_address != entry["r9"] or samplers_exit_address != samplers_address:
        raise ObservationError("the sampler array identity is not the R9 argument")
    texture_pointer = _setter_u64(textures, 0)
    sampler_pointer = _setter_u64(samplers, 0)
    if texture_pointer == 0 or texture_address != texture_pointer or \
            texture_exit_address != texture_address:
        raise ObservationError(
            "the texture header identity is not the first texture element")
    if sampler_pointer == 0 or sampler_address != sampler_pointer or \
            sampler_exit_address != sampler_address:
        raise ObservationError(
            "the sampler header identity is not the first sampler element")
    unexpected = [offset for offset, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after]
    fallback = _setter_u64(master_entry, 0)
    texture_signature_entry = _setter_u32(texture_entry, 0x00)
    texture_signature_exit = _setter_u32(texture_exit, 0x00)
    sampler_signature = _setter_u32(sampler_entry, 0x00)
    handle_preserved = (handle == handle_exit and
                        handle_exit_address == handle_address)
    arrays_preserved = (textures == textures_exit and
                        textures_exit_address == textures_address and
                        samplers == samplers_exit and
                        samplers_exit_address == samplers_address)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count": entry["rsi"] & 0xFFFFFFFF,
        "flags": entry["rcx"] & 0xFFFFFFFF,
        "base_unit": entry["r8"] & 0xFFFFFFFF,
        "texture_array_nonzero": entry["rdx"] != 0,
        "sampler_array_nonzero": entry["r9"] != 0,
        "fallback_texture_nonzero": fallback != 0,
        "texture_name_nonzero": _setter_u32(texture_entry, 0x04) != 0,
        "sampler_signature_nonzero": sampler_signature != 0,
        "master_anisotropy_entry": _setter_u32(master_entry, 0x10),
        "master_anisotropy_exit": _setter_u32(master_exit, 0x10),
        "texture_signature_entry": texture_signature_entry,
        "texture_signature_exit": texture_signature_exit,
        "texture_signature_initial_mismatch":
            texture_signature_entry != sampler_signature,
        "texture_signature_changed":
            texture_signature_exit != texture_signature_entry,
        "texture_signature_matches_sampler":
            texture_signature_exit == sampler_signature,
        "master_preserved": not unexpected,
        "texture_header_preserved": texture_entry[4:] == texture_exit[4:],
        "sampler_preserved": sampler_entry == sampler_exit,
        "handle_preserved": handle_preserved,
        "arrays_preserved": arrays_preserved,
        "inputs_preserved": handle_preserved and arrays_preserved,
        "unexpected_changes": unexpected,
    }


def compare_set_textures(reference: dict, candidate: dict) -> dict:
    """Compare the scoped single-texture binding contract of two acquisitions."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_TEXTURES_FUNCTION, SET_TEXTURES_ENTRY,
        native_set_textures)
    if problem:
        return problem
    original, replacement = pair
    domain = (1, 1, 0, True, True, True, True, True)
    for label, state in (("original", original), ("reconstructed", replacement)):
        observed = (state["count"], state["flags"], state["base_unit"],
                    state["texture_array_nonzero"], state["sampler_array_nonzero"],
                    state["fallback_texture_nonzero"],
                    state["texture_name_nonzero"], state["sampler_signature_nonzero"])
        if observed != domain:
            return _disposition(
                [f"the {label} observation is outside the admitted single-texture "
                 "base-unit sampled domain"], "unsupported", ())
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in TEXTURES_COMPARE if original[field] != replacement[field]]
    for label, state in (("original", original), ("reconstructed", replacement)):
        if state["unexpected_changes"]:
            findings.append(f"the {label} changed unexpected master offsets "
                            f"{[hex(o) for o in state['unexpected_changes']]}")
        if not state["texture_header_preserved"]:
            findings.append(f"the {label} modified texture header bytes outside "
                            "the cache signature")
        if not state["sampler_preserved"]:
            findings.append(f"the {label} modified the sampler header")
        if not state["inputs_preserved"]:
            findings.append(f"the {label} modified the supplied handle or arrays")
        if not state["texture_signature_matches_sampler"]:
            findings.append(f"the {label} texture cache signature does not match "
                            "the sampler signature")
        if state["texture_signature_changed"] != \
                state["texture_signature_initial_mismatch"]:
            findings.append(f"the {label} texture cache signature transition "
                            "does not match the entry signature state")
    result = _disposition(findings, "exact" if not findings else "divergent", ())
    if findings:
        result["failed_effects"] = list(TEXTURES_EFFECTS)
    return result


DRAW_FUNCTION = "_GfxDraw"
DRAW_ENTRY = "0x15ea789"
DRAW_MASTER_SIZE = 0x171
DRAW_ALLOWED_CHANGES = (0x128, 0x170)
DRAW_COMPARE = ("count_arg", "first_arg", "effective_count", "fallback_count",
                "draw_mode", "shader_nonzero", "shader_pointer_preserved",
                "target_nonzero", "cb_slot1_present", "cb_slot1_word_count",
                "vertex_buffer0_present", "vertex_offset0", "vertex_stride0",
                "dirty_cb_entry", "dirty_vb_entry", "dirty_cb_exit",
                "dirty_vb_exit")


def _draw_s32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def native_draw(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxDraw` loading-screen invocation.

    The observation covers the ABI arguments, effective count selection, draw
    mode, non-null shader/target/buffer roles, dirty-byte clearing and
    preservation of every other master byte. Direct GL call effects and GPU
    submission remain outside this memory trace.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", DRAW_MASTER_SIZE),
        _native_region(observation, "exit", "master", DRAW_MASTER_SIZE))
    if handle_address != entry["rdi"] or _setter_u64(handle, 0) != handle_address:
        raise ObservationError("the handle is not the RDI master self-pointer")
    if master_address != handle_address or master_exit_address != master_address:
        raise ObservationError("the master region identity is not the handle's master")
    unexpected = [offset for offset, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after and offset not in DRAW_ALLOWED_CHANGES]
    count_arg = _draw_s32(entry["rsi"])
    first_arg = _draw_s32(entry["rdx"])
    fallback_count = _draw_s32(_setter_u32(master_entry, 0x64))
    shader = _setter_u64(master_entry, 0x70)
    target = _setter_u64(master_entry, 0x78)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count_arg": count_arg,
        "first_arg": first_arg,
        "fallback_count": fallback_count,
        "effective_count": count_arg if count_arg >= 1 else fallback_count,
        "draw_mode": _setter_u32(master_entry, 0x08),
        "shader_nonzero": shader != 0,
        "shader_pointer_preserved": master_entry[0x70:0x78] == master_exit[0x70:0x78],
        "target_nonzero": target != 0,
        "cb_slot1_present": _setter_u64(master_entry, 0xE0) != 0,
        "cb_slot1_word_count": _setter_u32(master_entry, 0xD8),
        "vertex_buffer0_present": _setter_u64(master_entry, 0x130) != 0,
        "vertex_offset0": _setter_u32(master_entry, 0x150),
        "vertex_stride0": _setter_u32(master_entry, 0x160),
        "dirty_cb_entry": master_entry[0x128],
        "dirty_vb_entry": master_entry[0x170],
        "dirty_cb_exit": master_exit[0x128],
        "dirty_vb_exit": master_exit[0x170],
        "master_preserved": not unexpected,
        "handle_preserved": (handle == handle_exit and
                             handle_exit_address == handle_address),
        "inputs_preserved": (handle == handle_exit and
                             handle_exit_address == handle_address and
                             master_exit_address == master_address),
        "unexpected_changes": unexpected,
    }


def compare_draw(reference: dict, candidate: dict) -> dict:
    """Compare the scoped loading-screen `_GfxDraw` CPU-state contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, DRAW_FUNCTION, DRAW_ENTRY, native_draw)
    if problem:
        return problem
    original, replacement = pair
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in DRAW_COMPARE if original[field] != replacement[field]]
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["shader_nonzero"]:
            findings.append(f"the {label} draw has no current shader")
        if not state["shader_pointer_preserved"]:
            findings.append(f"the {label} draw modified the current shader pointer")
        if state["dirty_cb_exit"] != 0:
            findings.append(f"the {label} draw left the dirty constant-buffer byte set")
        if state["dirty_vb_exit"] != 0:
            findings.append(f"the {label} draw left the dirty vertex byte set")
        if not state["master_preserved"]:
            findings.append(f"the {label} draw changed unexpected master offsets "
                            f"{[hex(offset) for offset in state['unexpected_changes']]}")
        if not state["inputs_preserved"]:
            findings.append(f"the {label} draw modified the supplied handle or master identity")
    return _disposition(findings, "exact" if not findings else "divergent", ())


DRAW_INDEXED_FUNCTION = "_GfxDrawIndexed"
DRAW_INDEXED_ENTRY = "0x15eaa77"
DRAW_INDEXED_MASTER_SIZE = 0x171
DRAW_INDEXED_ALLOWED_CHANGES = (0x128, 0x170)
DRAW_INDEXED_COMPARE = (
    "count_arg", "base_vertex", "effective_count", "fallback_count",
    "draw_mode", "shader_nonzero", "shader_pointer_preserved",
    "target_nonzero", "cb_slot1_present", "cb_slot1_word_count",
    "vertex_buffer0_present", "vertex_offset0", "vertex_stride0",
    "dirty_cb_entry", "dirty_vb_entry", "dirty_cb_exit",
    "dirty_vb_exit")


def native_draw_indexed(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxDrawIndexed` invocation.

    The observation covers the ABI arguments, indexed fallback count at
    `master+0x68`, base vertex, draw mode, non-null shader/target/buffer roles,
    dirty-byte clearing and preservation of every other master byte. Direct GL
    call effects and GPU submission remain outside this memory trace.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rcx"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", DRAW_INDEXED_MASTER_SIZE),
        _native_region(observation, "exit", "master", DRAW_INDEXED_MASTER_SIZE))
    if handle_address != entry["rdi"] or _setter_u64(handle, 0) != handle_address:
        raise ObservationError("the handle is not the RDI master self-pointer")
    if master_address != handle_address or master_exit_address != master_address:
        raise ObservationError("the master region identity is not the handle's master")
    unexpected = [offset for offset, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after and offset not in DRAW_INDEXED_ALLOWED_CHANGES]
    count_arg = _draw_s32(entry["rsi"])
    base_vertex = _draw_s32(entry["rcx"])
    fallback_count = _draw_s32(_setter_u32(master_entry, 0x68))
    shader = _setter_u64(master_entry, 0x70)
    target = _setter_u64(master_entry, 0x78)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count_arg": count_arg,
        "base_vertex": base_vertex,
        "fallback_count": fallback_count,
        "effective_count": count_arg if count_arg >= 1 else fallback_count,
        "draw_mode": _setter_u32(master_entry, 0x08),
        "shader_nonzero": shader != 0,
        "shader_pointer_preserved": master_entry[0x70:0x78] == master_exit[0x70:0x78],
        "target_nonzero": target != 0,
        "cb_slot1_present": _setter_u64(master_entry, 0xE0) != 0,
        "cb_slot1_word_count": _setter_u32(master_entry, 0xD8),
        "vertex_buffer0_present": _setter_u64(master_entry, 0x130) != 0,
        "vertex_offset0": _setter_u32(master_entry, 0x150),
        "vertex_stride0": _setter_u32(master_entry, 0x160),
        "dirty_cb_entry": master_entry[0x128],
        "dirty_vb_entry": master_entry[0x170],
        "dirty_cb_exit": master_exit[0x128],
        "dirty_vb_exit": master_exit[0x170],
        "master_preserved": not unexpected,
        "handle_preserved": (handle == handle_exit and
                             handle_exit_address == handle_address),
        "inputs_preserved": (handle == handle_exit and
                             handle_exit_address == handle_address and
                             master_exit_address == master_address),
        "unexpected_changes": unexpected,
    }


def compare_draw_indexed(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxDrawIndexed` CPU-state contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, DRAW_INDEXED_FUNCTION, DRAW_INDEXED_ENTRY,
        native_draw_indexed)
    if problem:
        return problem
    original, replacement = pair
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in DRAW_INDEXED_COMPARE
                if original[field] != replacement[field]]
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["shader_nonzero"]:
            findings.append(f"the {label} indexed draw has no current shader")
        if not state["shader_pointer_preserved"]:
            findings.append(
                f"the {label} indexed draw modified the current shader pointer")
        if state["dirty_cb_exit"] != 0:
            findings.append(
                f"the {label} indexed draw left the dirty constant-buffer byte set")
        if state["dirty_vb_exit"] != 0:
            findings.append(
                f"the {label} indexed draw left the dirty vertex byte set")
        if not state["master_preserved"]:
            findings.append(
                f"the {label} indexed draw changed unexpected master offsets "
                f"{[hex(offset) for offset in state['unexpected_changes']]}")
        if not state["inputs_preserved"]:
            findings.append(
                f"the {label} indexed draw modified the supplied handle or master identity")
    return _disposition(findings, "exact" if not findings else "divergent", ())


def compare_set_shader(reference: dict, candidate: dict) -> dict:
    """Compare the scoped shader-selection contract of two admitted acquisitions."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_SHADER_FUNCTION, SET_SHADER_ENTRY, native_set_shader)
    if problem:
        return problem
    original, replacement = pair
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in SHADER_COMPARE if original[field] != replacement[field]]
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["new_shader_nonzero"]:
            findings.append(f"the {label} observation supplied no replacement shader")
        if not state["master_preserved"]:
            findings.append(f"the {label} changed unexpected master offsets "
                            f"{[hex(o) for o in state['unexpected_changes']]}")
        if not state["shader_header_preserved"]:
            findings.append(f"the {label} modified the supplied shader header")
        if not state["inputs_preserved"]:
            findings.append(f"the {label} modified the supplied handle or header identity")
    return _disposition(findings, "exact" if not findings else "divergent", ())


BLEND_STATE_FUNCTION = "_GfxCreateBlendState"
BLEND_STATE_ENTRY = "0x15e9d11"
BLEND_STATE_SIZE = 0x48
BLEND_DESCRIPTOR_OFFSET = 0x24
BLEND_DESCRIPTOR_SIZE = 0x24
BLEND_STATE_UNWRITTEN = (0x03,)


def _compare_create_state(reference: dict, candidate: dict, function: str, entry: str,
                          descriptor_size: int, object_size: int, descriptor_offset: int,
                          unwritten: tuple[int, ...], label: str) -> dict:
    pair, problem = _normalized_live_pair(
        reference, candidate, function, entry, native_create_state, descriptor_size, object_size)
    if problem:
        return problem
    original, replacement = pair
    if original["descriptor"] != replacement["descriptor"]:
        return _disposition(["the effective descriptors differ"], "incomparable")
    if not original["preserved"]:
        return _disposition([f"the original modified the caller's {label} descriptor"],
                            "unsupported")
    if not replacement["preserved"]:
        return _disposition([f"the reconstructed function modified the caller's "
                             f"{label} descriptor"], "divergent")
    if original["aliased"] or original["overlaps"]:
        return _disposition(["the original returned object aliases its input"],
                            "unsupported")
    if replacement["aliased"] or replacement["overlaps"]:
        return _disposition(["the reconstructed return aliases the input descriptor"],
                            "divergent")
    if original["returned"] != replacement["returned"]:
        return _disposition(
            [f"the return status differs (object={original['returned']} vs "
             f"{replacement['returned']})"], "divergent")
    if not replacement["returned"]:
        return _disposition(
            ["both executions created no object; no effect was admitted"], "incomplete")
    findings = []
    if replacement["object"][descriptor_offset:] != replacement["descriptor"]:
        findings.append("the reconstructed object did not copy the admitted descriptor")
    findings += [
        f"the consequential object byte {offset:#x} differs "
        f"({original['object'][offset]:#04x} vs {replacement['object'][offset]:#04x})"
        for offset in range(object_size)
        if offset not in unwritten
        and original["object"][offset] != replacement["object"][offset]]
    return _disposition(findings, "divergent" if findings else "exact", unwritten)


def compare_depth_state(reference: dict, candidate: dict) -> dict:
    """Compare one admitted reference with one admitted reconstructed run.

    Correspondence precedes effects: the same executable, semantic entry,
    invocation, calling context and declared descriptor. The descriptor must be
    preserved by both executions; a reconstructed mutation is divergent even
    when the returned object is identical. A reconstructed GL reference is
    admitted only against exclusive Metal, so the complete O/G/M set is three
    ordinary pairwise receipts.
    """
    return _compare_create_state(
        reference, candidate, DEPTH_STATE_FUNCTION, DEPTH_STATE_ENTRY,
        DEPTH_DESCRIPTOR_SIZE, DEPTH_STATE_SIZE, 0x24, DEPTH_STATE_UNWRITTEN,
        "depth-state")


def compare_blend_state(reference: dict, candidate: dict) -> dict:
    """Compare admitted blend-state creation through the shared state contract."""
    return _compare_create_state(
        reference, candidate, BLEND_STATE_FUNCTION, BLEND_STATE_ENTRY,
        BLEND_DESCRIPTOR_SIZE, BLEND_STATE_SIZE, BLEND_DESCRIPTOR_OFFSET,
        BLEND_STATE_UNWRITTEN, "blend-state")


SET_DEPTH_STATE_FUNCTION = "_GfxSetDepthStencilState"
SET_DEPTH_STATE_ENTRY = "0x15ea261"
SET_DEPTH_STATE_MASTER_SIZE = 0x8C
SET_DEPTH_STATE_STATE_SIZE = 0x24
SET_DEPTH_STATE_SNAPSHOT_OFFSET = 0x30
# The five constructor padding bytes copied verbatim by the original snapshot copy.
SET_DEPTH_STATE_PADDING = (0x02, 0x03, 0x09, 0x0A, 0x0B)
SET_DEPTH_STATE_EXCLUDED = tuple(SET_DEPTH_STATE_SNAPSHOT_OFFSET + offset
                                 for offset in SET_DEPTH_STATE_PADDING)


def _depth_consequential(payload: bytes) -> bytes:
    return bytes(value for offset, value in enumerate(payload)
                 if offset not in SET_DEPTH_STATE_PADDING)


def native_set_depth_state(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetDepthStencilState` observation.

    The contract covers the verified original body: the supplied state header
    is preserved, each field is compared with the master snapshot to skip
    unchanged GL setters, and all 0x24 state bytes are copied to master+0x30.
    The five constructor padding bytes are indeterminate across executions and
    are excluded from cross-run comparison only.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", SET_DEPTH_STATE_MASTER_SIZE),
        _native_region(observation, "exit", "master", SET_DEPTH_STATE_MASTER_SIZE))
    (state_address, state_entry), (state_exit_address, state_exit) = (
        _native_region(observation, "entry", "state", SET_DEPTH_STATE_STATE_SIZE),
        _native_region(observation, "exit", "state", SET_DEPTH_STATE_STATE_SIZE))
    if handle_address != entry["rdi"] or handle_exit_address != handle_address:
        raise ObservationError("the handle identity is not the RDI argument")
    if _setter_u64(handle, 0) != master_address or master_exit_address != master_address:
        raise ObservationError("the master identity is not the handle master pointer")
    if state_address != entry["rsi"] or state_exit_address != state_address:
        raise ObservationError("the depth-state identity is not the RSI argument")
    snapshot_entry = master_entry[SET_DEPTH_STATE_SNAPSHOT_OFFSET:
                                  SET_DEPTH_STATE_SNAPSHOT_OFFSET + SET_DEPTH_STATE_STATE_SIZE]
    snapshot_exit = master_exit[SET_DEPTH_STATE_SNAPSHOT_OFFSET:
                                SET_DEPTH_STATE_SNAPSHOT_OFFSET + SET_DEPTH_STATE_STATE_SIZE]
    outside_preserved = (
        master_entry[:SET_DEPTH_STATE_SNAPSHOT_OFFSET] ==
        master_exit[:SET_DEPTH_STATE_SNAPSHOT_OFFSET] and
        master_entry[SET_DEPTH_STATE_SNAPSHOT_OFFSET + SET_DEPTH_STATE_STATE_SIZE:] ==
        master_exit[SET_DEPTH_STATE_SNAPSHOT_OFFSET + SET_DEPTH_STATE_STATE_SIZE:])
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "handle_preserved": handle == handle_exit,
        "state_preserved": state_entry == state_exit,
        "state_consequential": _depth_consequential(state_entry),
        "snapshot_copied": snapshot_exit == state_entry,
        "snapshot_entry": _depth_consequential(snapshot_entry),
        "snapshot_exit": _depth_consequential(snapshot_exit),
        "outside_preserved": outside_preserved,
    }


def compare_set_depth_state(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxSetDepthStencilState` transition contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_DEPTH_STATE_FUNCTION, SET_DEPTH_STATE_ENTRY,
        native_set_depth_state)
    if problem:
        return problem
    original, replacement = pair
    findings = []
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["handle_preserved"]:
            findings.append(f"{label} modified the handle slot")
        if not state["state_preserved"]:
            findings.append(f"{label} modified the supplied depth-state header")
        if not state["outside_preserved"]:
            findings.append(f"{label} changed master bytes outside the depth snapshot")
        if not state["snapshot_copied"]:
            findings.append(f"{label} did not copy the 0x24-byte depth state into the master")
    for field, label in (("state_consequential", "supplied depth-state header"),
                         ("snapshot_entry", "entry master depth snapshot"),
                         ("snapshot_exit", "exit master depth snapshot")):
        if original[field] != replacement[field]:
            findings.append(f"the {label} consequential bytes differ")
    return _disposition(findings, "exact" if not findings else "divergent",
                        SET_DEPTH_STATE_EXCLUDED)


PRESENT_FUNCTION = "_GfxPresent"
PRESENT_ENTRY = "0x15ea6cb"
PRESENT_MASTER_SIZE = 0x198
PRESENT_WINDOW_OFFSET = 0x178
PRESENT_COMPARE = ("argument_is_master", "self_pointer_matches",
                   "window_nonzero", "master_preserved", "exit_return")


def native_present(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxPresent` observation.

    The verified original body reads the window pointer at master+0x178,
    calls the real SDL swap, preserves the master and returns 1. The direct
    master argument is in RDI and its self-pointer is at offset zero.
    """
    image_base, return_address, entry, final = _admitted_invocation(observation)
    master_argument = entry.get("rdi")
    returned = final.get("rax")
    if not isinstance(master_argument, int) or not isinstance(returned, int):
        raise ObservationError("the declared ABI registers were not observed")
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master", PRESENT_MASTER_SIZE),
        _native_region(observation, "exit", "master", PRESENT_MASTER_SIZE))
    if master_exit_address != master_address:
        raise ObservationError("the master identity changed between entry and exit")
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "argument_is_master": master_address == master_argument,
        "self_pointer_matches": _setter_u64(master_entry, 0) == master_address,
        "window_nonzero": _setter_u64(master_entry, PRESENT_WINDOW_OFFSET) != 0,
        "master_preserved": master_entry == master_exit,
        "exit_return": returned,
    }


def compare_present(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxPresent` CPU transition and preservation contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, PRESENT_FUNCTION, PRESENT_ENTRY, native_present)
    if problem:
        return problem
    original, replacement = pair
    findings = [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
                for field in PRESENT_COMPARE
                if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


LINK_SHADER_FUNCTION = "_GfxLinkShader"
LINK_SHADER_ENTRY = "0x15eb884"
LINK_SHADER_HEADER_SIZE = 0x78
LINK_SHADER_METADATA_SIZE = 0x1C
LINK_SHADER_ATTRIBUTE_BASE_OFFSET = 0x10
LINK_SHADER_ATTRIBUTE_COUNT_OFFSET = 0x18
LINK_SHADER_UNIFORM_BASE_OFFSET = 0x1C
LINK_SHADER_UNIFORM_COUNT = 6
LINK_SHADER_TEXTURE_BASE_OFFSET = 0x34
LINK_SHADER_TEXTURE_COUNT = 16
LINK_SHADER_VERTEX_SAMPLER_OFFSET = 0x74
LINK_SHADER_COMPARE = (
    "first_argument_nonzero", "program_nonzero",
    "vertex_stage_nonzero", "fragment_stage_nonzero",
    "attribute_base_nonzero", "attribute_count", "metadata_preserved",
    "uniform_locations", "texture_locations", "vertex_sampler_location",
    "exit_return_true")


def _link_shader_i32(region: bytes, offset: int) -> int:
    return struct.unpack_from("<i", region, offset)[0]


def native_link_shader(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxLinkShader` observation.

    The original tail-jumps to `SShaderOpenGL::LinkProgram` with the shader
    pointer from RSI. The contract covers the shader header metadata
    preservation and the exit uniform/sampler locations written after a
    successful link; the boolean return is the caller-visible low byte in AL.
    """
    image_base, return_address, entry, final = _admitted_invocation(observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    returned = final.get("rax")
    if not isinstance(returned, int):
        raise ObservationError("the returned register was not observed")
    (shader_address, shader_entry), (shader_exit_address, shader_exit) = (
        _native_region(observation, "entry", "shader", LINK_SHADER_HEADER_SIZE),
        _native_region(observation, "exit", "shader", LINK_SHADER_HEADER_SIZE))
    if shader_address != entry["rsi"] or shader_exit_address != shader_address:
        raise ObservationError("the shader header identity is not the RSI argument")
    mode = request.get("mode")
    if not isinstance(mode, str):
        mode = "gl" if request.get("replacement") is None else "gl-live"
    vertex_stage_nonzero = _setter_u32(shader_exit, 0x04) != 0
    fragment_stage_nonzero = _setter_u32(shader_exit, 0x08) != 0
    core_preserved = (
        shader_entry[:0x04] == shader_exit[:0x04] and
        shader_entry[0x0C:LINK_SHADER_METADATA_SIZE] ==
        shader_exit[0x0C:LINK_SHADER_METADATA_SIZE])
    stage_preserved = shader_entry[0x04:0x0C] == shader_exit[0x04:0x0C]
    metadata_preserved = core_preserved and (
        stage_preserved if mode in ("gl", "gl-live") else
        vertex_stage_nonzero and fragment_stage_nonzero)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "first_argument_nonzero": entry["rdi"] != 0,
        "program_nonzero": _setter_u32(shader_entry, 0x00) != 0,
        "vertex_stage_nonzero": vertex_stage_nonzero,
        "fragment_stage_nonzero": fragment_stage_nonzero,
        "attribute_base_nonzero": _setter_u64(
            shader_entry, LINK_SHADER_ATTRIBUTE_BASE_OFFSET) != 0,
        "attribute_count": _link_shader_i32(
            shader_entry, LINK_SHADER_ATTRIBUTE_COUNT_OFFSET),
        "metadata_preserved": metadata_preserved,
        "uniform_locations": tuple(
            _link_shader_i32(shader_exit,
                             LINK_SHADER_UNIFORM_BASE_OFFSET + 4 * index)
            for index in range(LINK_SHADER_UNIFORM_COUNT)),
        "texture_locations": tuple(
            _link_shader_i32(shader_exit,
                             LINK_SHADER_TEXTURE_BASE_OFFSET + 4 * index)
            for index in range(LINK_SHADER_TEXTURE_COUNT)),
        "vertex_sampler_location": _link_shader_i32(
            shader_exit, LINK_SHADER_VERTEX_SAMPLER_OFFSET),
        "exit_return_true": (returned & 0xFF) != 0,
    }


def compare_link_shader(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxLinkShader` CPU transition contract.

    Reconstructed-GL and original observations must preserve exact numeric GL
    locations and stage names. The admitted Metal replacement uses program and
    stage readiness plus active/absent location markers; cross-Metal pairs
    compare that activity while same-interface GL pairs retain numeric equality.
    """
    pair, problem = _normalized_live_pair(
        reference, candidate, LINK_SHADER_FUNCTION, LINK_SHADER_ENTRY,
        native_link_shader)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    location_fields = ("uniform_locations", "texture_locations",
                       "vertex_sampler_location")
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in LINK_SHADER_COMPARE
        if (both_gl or field not in location_fields) and
        original[field] != replacement[field]]
    if not both_gl:
        def activity(value):
            if isinstance(value, tuple):
                return tuple(location >= 0 for location in value)
            return value >= 0

        for field in location_fields:
            original_activity, replacement_activity = (
                activity(original[field]), activity(replacement[field]))
            if original_activity != replacement_activity:
                findings.append(
                    f"{field} activity differs "
                    f"({original_activity!r} vs {replacement_activity!r})")
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["metadata_preserved"]:
            findings.append(f"the {label} observation changed shader metadata")
        if state["attribute_count"] > 0 and not state["attribute_base_nonzero"]:
            findings.append(f"the {label} observation has attributes with no base pointer")
    return _disposition(findings, "exact" if not findings else "divergent", ())


UPDATE_VERTEX_BUFFER_FUNCTION = "_GfxUpdateVertexBuffer"
UPDATE_VERTEX_BUFFER_ENTRY = "0x15ebd81"
UPDATE_VERTEX_BUFFER_MASTER_SIZE = 0x178
UPDATE_VERTEX_BUFFER_HEADER_SIZE = 12
UPDATE_VERTEX_BUFFER_COMPARE = (
    "count_arg", "signed_count_arg", "offset", "upload_mode", "stride",
    "fallback_count", "effective_count", "byte_count",
    "data_pointer_nonzero", "shader_entry_nonzero", "shader_exit_nonzero",
    "shader_preserved", "dirty_entry", "dirty_exit", "handle_preserved",
    "master_preserved", "buffer_preserved", "inputs_preserved")


def native_update_vertex_buffer(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxUpdateVertexBuffer` state transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (handle_address, handle_entry), (handle_exit_address, handle_exit) = (
        _native_region(observation, "entry", "handle", 8),
        _native_region(observation, "exit", "handle", 8))
    (master_address, master_entry), (master_exit_address, master_exit) = (
        _native_region(observation, "entry", "master",
                       UPDATE_VERTEX_BUFFER_MASTER_SIZE),
        _native_region(observation, "exit", "master",
                       UPDATE_VERTEX_BUFFER_MASTER_SIZE))
    (buffer_address, buffer_entry), (buffer_exit_address, buffer_exit) = (
        _native_region(observation, "entry", "buffer",
                       UPDATE_VERTEX_BUFFER_HEADER_SIZE),
        _native_region(observation, "exit", "buffer",
                       UPDATE_VERTEX_BUFFER_HEADER_SIZE))
    if handle_address != entry["rdi"] or handle_exit_address != handle_address:
        raise ObservationError("the handle identity is not the RDI argument")
    master_pointer = _setter_u64(handle_entry, 0)
    if master_pointer == 0 or master_address != master_pointer or \
            master_exit_address != master_address:
        raise ObservationError(
            "the master region identity is not the handle's master pointer")
    if buffer_address != entry["rsi"] or buffer_exit_address != buffer_address:
        raise ObservationError("the buffer identity is not the RSI argument")
    count_arg = entry["rcx"] & 0xFFFFFFFF
    signed_count_arg = (count_arg - (1 << 32)
                        if count_arg & 0x80000000 else count_arg)
    offset = entry["r8"] & 0xFFFFFFFF
    mode = entry["r9"] & 0xFFFFFFFF
    stride = _setter_u32(buffer_entry, 0)
    fallback_count = _setter_u32(buffer_entry, 4)
    header_name = _setter_u32(buffer_entry, 8)
    effective_count = (fallback_count if signed_count_arg < 1
                       else count_arg)
    byte_count = stride * effective_count
    unexpected = [position for position, (before, after)
                  in enumerate(zip(master_entry, master_exit))
                  if before != after and position != 0x170]
    shader_entry = _setter_u64(master_entry, 0x70)
    shader_exit = _setter_u64(master_exit, 0x70)
    master_preserved = not unexpected
    handle_preserved = (handle_entry == handle_exit and
                        handle_exit_address == handle_address)
    buffer_preserved = (buffer_entry == buffer_exit and
                        buffer_exit_address == buffer_address)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count_arg": count_arg,
        "signed_count_arg": signed_count_arg,
        "offset": offset,
        "upload_mode": mode,
        "stride": stride,
        "fallback_count": fallback_count,
        "header_name_nonzero": header_name != 0,
        "effective_count": effective_count,
        "byte_count": byte_count,
        "data_pointer_nonzero": entry["rdx"] != 0,
        "shader_entry_nonzero": shader_entry != 0,
        "shader_exit_nonzero": shader_exit != 0,
        "shader_preserved": shader_entry == shader_exit,
        "dirty_entry": master_entry[0x170],
        "dirty_exit": master_exit[0x170],
        "handle_preserved": handle_preserved,
        "master_preserved": master_preserved,
        "buffer_preserved": buffer_preserved,
        "inputs_preserved": (handle_preserved and buffer_preserved and
                             master_preserved),
        "unexpected_changes": unexpected,
    }


def compare_update_vertex_buffer(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxUpdateVertexBuffer` upload and dirty contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, UPDATE_VERTEX_BUFFER_FUNCTION,
        UPDATE_VERTEX_BUFFER_ENTRY, native_update_vertex_buffer)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if (state["mode"] in ("gl", "gl-live") and
                not state["header_name_nonzero"]):
            return _disposition(
                [f"the {label} observation has no allocated GL buffer identity"],
                "unsupported", ())
        if (state["stride"] == 0 or state["effective_count"] == 0 or
                state["byte_count"] == 0 or not state["data_pointer_nonzero"]):
            return _disposition(
                [f"the {label} observation is outside the admitted nonempty "
                 "vertex-buffer upload domain"], "unsupported", ())
        if not state["master_preserved"]:
            return _disposition(
                [f"the {label} observation changed unexpected master offsets "
                 f"{[hex(offset) for offset in state['unexpected_changes']]}"],
                "divergent", ())
        if not state["inputs_preserved"]:
            return _disposition(
                [f"the {label} observation modified the supplied handle, "
                 "buffer header or master inputs"], "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in UPDATE_VERTEX_BUFFER_COMPARE
        if original[field] != replacement[field]]
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["dirty_exit"] != 1:
            findings.append(
                f"the {label} observation did not set the vertex dirty byte")
        if not state["shader_preserved"]:
            findings.append(
                f"the {label} observation changed the current shader pointer")
    return _disposition(findings, "exact" if not findings else "divergent", ())


UPDATE_INDEX_BUFFER_FUNCTION = "_GfxUpdateIndexBuffer"
UPDATE_INDEX_BUFFER_ENTRY = "0x15ec23c"
UPDATE_INDEX_BUFFER_HEADER_SIZE = 8
UPDATE_INDEX_BUFFER_COMPARE = (
    "count_arg", "signed_count_arg", "buffer_count", "effective_count",
    "byte_count", "buffer_identity_nonzero", "data_pointer_nonzero",
    "buffer_preserved")


def native_update_index_buffer(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxUpdateIndexBuffer` upload contract."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx", "rcx"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    (buffer_address, buffer_entry), (buffer_exit_address, buffer_exit) = (
        _native_region(observation, "entry", "buffer",
                       UPDATE_INDEX_BUFFER_HEADER_SIZE),
        _native_region(observation, "exit", "buffer",
                       UPDATE_INDEX_BUFFER_HEADER_SIZE))
    if buffer_address != entry["rsi"] or buffer_exit_address != buffer_address:
        raise ObservationError("the buffer identity is not the RSI argument")
    count_arg = entry["rcx"] & 0xFFFFFFFF
    signed_count_arg = (count_arg - (1 << 32)
                        if count_arg & 0x80000000 else count_arg)
    buffer_count = _setter_u32(buffer_entry, 0)
    buffer_identity = _setter_u32(buffer_entry, 4)
    effective_count = (buffer_count if signed_count_arg < 1 else count_arg)
    byte_count = effective_count * 2
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count_arg": count_arg,
        "signed_count_arg": signed_count_arg,
        "buffer_count": buffer_count,
        "buffer_identity": buffer_identity,
        "buffer_identity_nonzero": buffer_identity != 0,
        "effective_count": effective_count,
        "byte_count": byte_count,
        "data_pointer_nonzero": entry["rdx"] != 0,
        "buffer_preserved": (buffer_entry == buffer_exit and
                             buffer_exit_address == buffer_address),
    }


def compare_update_index_buffer(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxUpdateIndexBuffer` upload and header contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, UPDATE_INDEX_BUFFER_FUNCTION,
        UPDATE_INDEX_BUFFER_ENTRY, native_update_index_buffer)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if (state["mode"] in ("gl", "gl-live") and
                not state["buffer_identity_nonzero"]):
            return _disposition(
                [f"the {label} observation has no allocated GL buffer identity"],
                "unsupported", ())
        if (state["effective_count"] <= 0 or state["byte_count"] <= 0 or
                not state["data_pointer_nonzero"]):
            return _disposition(
                [f"the {label} observation is outside the admitted nonempty "
                 "index-buffer upload domain"], "unsupported", ())
        if not state["buffer_preserved"]:
            return _disposition(
                [f"the {label} observation modified the supplied buffer header"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in UPDATE_INDEX_BUFFER_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


DESTROY_SHADER_FUNCTION = "_GfxDestroyShader"
DESTROY_SHADER_ENTRY = "0x15ebb1c"
DESTROY_SHADER_HEADER_SIZE = 0x78
DESTROY_SHADER_COMPARE = (
    "program_nonzero", "vertex_stage_nonzero", "fragment_stage_nonzero",
    "reserved_word", "attribute_count", "attribute_base_nonzero",
    "uniform_active", "sampler_active", "vertex_sampler_active")


def _shader_location_active(data: bytes, offset: int) -> bool:
    return _setter_u32(data, offset) < 0x80000000


def native_destroy_shader(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxDestroyShader` pre-release header contract."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    if not isinstance(entry.get("rdi"), int):
        raise ObservationError("the rdi entry register was not observed")
    (header_address, header_entry), (header_exit_address, header_exit) = (
        _native_region(observation, "entry", "header",
                       DESTROY_SHADER_HEADER_SIZE),
        _native_region(observation, "exit", "header",
                       DESTROY_SHADER_HEADER_SIZE))
    if header_address != entry["rdi"] or header_exit_address != header_address:
        raise ObservationError("the header identity is not the RDI argument")
    del header_exit
    program = _setter_u32(header_entry, 0)
    vertex = _setter_u32(header_entry, 4)
    fragment = _setter_u32(header_entry, 8)
    attribute_base = _setter_u64(header_entry, 0x10)
    attribute_count = _setter_u32(header_entry, 0x18)
    uniform_active = tuple(
        _shader_location_active(header_entry, 0x1C + 4 * i)
        for i in range(6))
    sampler_active = tuple(
        _shader_location_active(header_entry, 0x34 + 4 * i)
        for i in range(16))
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "program_nonzero": program != 0,
        "vertex_stage_nonzero": vertex != 0,
        "fragment_stage_nonzero": fragment != 0,
        "reserved_word": _setter_u32(header_entry, 0x0C),
        "attribute_count": attribute_count,
        "attribute_base_nonzero": attribute_base != 0,
        "attribute_base_consistent": (attribute_count == 0 or
                                      attribute_base != 0),
        "uniform_active": uniform_active,
        "sampler_active": sampler_active,
        "vertex_sampler_active": _shader_location_active(header_entry, 0x74),
    }


def compare_destroy_shader(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxDestroyShader` linked-header destroy contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, DESTROY_SHADER_FUNCTION,
        DESTROY_SHADER_ENTRY, native_destroy_shader)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not (state["program_nonzero"] and state["vertex_stage_nonzero"] and
                state["fragment_stage_nonzero"]):
            return _disposition(
                [f"the {label} observation has no linked shader identity"],
                "unsupported", ())
        if state["attribute_count"] >= 0x80000000:
            return _disposition(
                [f"the {label} observation has a negative attribute count"],
                "divergent", ())
        if not state["attribute_base_consistent"]:
            return _disposition(
                [f"the {label} observation has attributes with no base pointer"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in DESTROY_SHADER_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


INITIALIZE_TEXTURE_FUNCTION = "_GfxInitializeTexture"
INITIALIZE_TEXTURE_ENTRY = "0x15ec43b"
INITIALIZE_TEXTURE_HEADER_SIZE = 0x44
INITIALIZE_TEXTURE_DESCRIPTION_SIZE = 0x14
INITIALIZE_TEXTURE_IMAGE_SIZE = 0x20
INITIALIZE_TEXTURE_WRITTEN = (
    (0x04, 4), (0x18, 1), (0x19, 2), (0x1C, 0x28))
INITIALIZE_TEXTURE_COMPARE = (
    "count", "description", "image_fields", "image_records",
    "image_data_nonzero", "image_data_nonzero_each",
    "header_preserved", "description_preserved", "image_preserved",
    "padding_zero", "description_header_consistent", "texture_name_nonzero",
    "cube", "internal_format", "pixel_format", "pixel_type", "header_width",
    "header_height", "header_format", "header_bpp", "clone_width",
    "clone_height", "clone_third", "input_width", "input_height",
    "input_third", "input_format", "input_cube")


def _initialize_texture_u32(region: bytes, offset: int) -> int:
    return struct.unpack_from("<I", region, offset)[0]


def native_initialize_texture(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxInitializeTexture` header transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    count = entry.get("r8")
    if not isinstance(count, int):
        raise ObservationError("the count register R8 was not observed")
    count &= 0xFFFFFFFF
    header_address, header_entry = _native_region(
        observation, "entry", "header", INITIALIZE_TEXTURE_HEADER_SIZE)
    exit_header_address, header_exit = _native_region(
        observation, "exit", "header", INITIALIZE_TEXTURE_HEADER_SIZE)
    description_address, description_entry = _native_region(
        observation, "entry", "description",
        INITIALIZE_TEXTURE_DESCRIPTION_SIZE)
    exit_description_address, description_exit = _native_region(
        observation, "exit", "description",
        INITIALIZE_TEXTURE_DESCRIPTION_SIZE)
    memory = observation.get("memory") or {}
    images_observed = (
        "images" in (memory.get("entry") or {}) and
        "images" in (memory.get("exit") or {}))
    if images_observed:
        if count == 0 or count > 256:
            raise ObservationError(
                "the image array count is outside the observed extent")
        image_region_size = count * INITIALIZE_TEXTURE_IMAGE_SIZE
        image_region_name = "images"
    else:
        image_region_size = INITIALIZE_TEXTURE_IMAGE_SIZE
        image_region_name = "image0"
    image_address, image_entry = _native_region(
        observation, "entry", image_region_name, image_region_size)
    exit_image_address, image_exit = _native_region(
        observation, "exit", image_region_name, image_region_size)
    if header_address != entry.get("rsi") or exit_header_address != header_address:
        raise ObservationError("the header identity is not the RSI argument")
    if (description_address != entry.get("rdx") or
            exit_description_address != description_address):
        raise ObservationError("the description identity is not the RDX argument")
    if image_address != entry.get("rcx") or exit_image_address != image_address:
        raise ObservationError("the image identity is not the RCX argument")
    image_records = []
    image_data_nonzero_each = True
    for index in range(count if images_observed else 1):
        record = image_entry[index * INITIALIZE_TEXTURE_IMAGE_SIZE:
                             (index + 1) * INITIALIZE_TEXTURE_IMAGE_SIZE]
        data_pointer = _setter_u64(record, 0x18)
        image_records.append(
            record[:0x18].hex() + ":" + ("1" if data_pointer != 0 else "0"))
        if data_pointer == 0:
            image_data_nonzero_each = False
    written = {offset for start, size in INITIALIZE_TEXTURE_WRITTEN
               for offset in range(start, start + size)}
    input_width = _initialize_texture_u32(description_entry, 0)
    input_height = _initialize_texture_u32(description_entry, 4)
    input_third = _initialize_texture_u32(description_entry, 8)
    input_format = _initialize_texture_u32(description_entry, 0xC)
    input_cube = _initialize_texture_u32(description_entry, 0x10)
    header_cube = header_exit[0x18]
    header_width = _initialize_texture_u32(header_exit, 0x28)
    header_height = _initialize_texture_u32(header_exit, 0x2C)
    header_format = _initialize_texture_u32(header_exit, 0x30)
    clone_width = _initialize_texture_u32(header_exit, 0x38)
    clone_height = _initialize_texture_u32(header_exit, 0x3C)
    clone_third = _initialize_texture_u32(header_exit, 0x40)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "count": count,
        "header_entry": header_entry.hex(),
        "header_exit": header_exit.hex(),
        "description": description_entry.hex(),
        "image_fields": image_entry[:0x18].hex(),
        "image_records": image_records,
        "image_data_nonzero": _setter_u64(image_entry, 0x18) != 0,
        "image_data_nonzero_each": image_data_nonzero_each,
        "images_complete": images_observed or count == 1,
        "header_preserved": all(
            header_entry[offset] == header_exit[offset]
            for offset in range(INITIALIZE_TEXTURE_HEADER_SIZE)
            if offset not in written),
        "description_preserved": description_entry == description_exit,
        "image_preserved": image_entry == image_exit,
        "padding_zero": header_exit[0x19] == 0 and header_exit[0x1A] == 0,
        "description_header_consistent": (
            header_cube == (1 if input_cube == 1 else 0) and
            header_width == input_width and header_height == input_height and
            header_format == input_format and clone_width == input_width and
            clone_height == input_height and clone_third == input_third),
        "texture_name_nonzero": _initialize_texture_u32(header_exit, 0x04) != 0,
        "cube": header_cube,
        "internal_format": _initialize_texture_u32(header_exit, 0x1C),
        "pixel_format": _initialize_texture_u32(header_exit, 0x20),
        "pixel_type": _initialize_texture_u32(header_exit, 0x24),
        "header_width": header_width,
        "header_height": header_height,
        "header_format": header_format,
        "header_bpp": _initialize_texture_u32(header_exit, 0x34),
        "clone_width": clone_width,
        "clone_height": clone_height,
        "clone_third": clone_third,
        "input_width": input_width,
        "input_height": input_height,
        "input_third": input_third,
        "input_format": input_format,
        "input_cube": input_cube,
    }


def compare_initialize_texture(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxInitializeTexture` header and input contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, INITIALIZE_TEXTURE_FUNCTION,
        INITIALIZE_TEXTURE_ENTRY, native_initialize_texture)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["count"] == 0:
            return _disposition(
                [f"the {label} observation has no texture images"],
                "unsupported", ())
        if not state["images_complete"]:
            return _disposition(
                [f"the {label} observation does not cover every declared image "
                 "record"], "unsupported", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in INITIALIZE_TEXTURE_COMPARE
        if original[field] != replacement[field]]
    if original["header_entry"] != replacement["header_entry"]:
        findings.append("header_entry differs "
                        f"({original['header_entry']!r} vs "
                        f"{replacement['header_entry']!r})")
    excluded = ()
    if "metal-live" in (original["mode"], replacement["mode"]):
        # A Metal texture index is a backend-local identity, not a GL name.
        # Keep the identity nonzero check above while comparing every other
        # exit header byte across the GL/Metal boundary.
        excluded = (0x04, 0x05, 0x06, 0x07)
        left = bytearray.fromhex(original["header_exit"])
        right = bytearray.fromhex(replacement["header_exit"])
        left[4:8] = b"\0" * 4
        right[4:8] = b"\0" * 4
        if bytes(left) != bytes(right):
            findings.append("header_exit differs outside the backend texture "
                            "identity")
    elif original["header_exit"] != replacement["header_exit"]:
        findings.append(f"header_exit differs ({original['header_exit']!r} vs "
                        f"{replacement['header_exit']!r})")
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["header_preserved"]:
            findings.append(
                f"the {label} observation changed header offsets outside the "
                "original write set")
        if not state["description_preserved"]:
            findings.append(
                f"the {label} observation changed the texture description")
        if not state["image_preserved"]:
            findings.append(
                f"the {label} observation changed the image record")
        if not state["padding_zero"]:
            findings.append(
                f"the {label} observation left nonzero header padding at 0x19/0x1a")
        if not state["description_header_consistent"]:
            findings.append(
                f"the {label} header fields do not match the description")
        if not state["texture_name_nonzero"]:
            findings.append(
                f"the {label} observation has no allocated texture name")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


BEGIN_SCENE_FUNCTION = "_GfxBeginScene"
BEGIN_SCENE_ENTRY = "0x15ea6df"
BEGIN_SCENE_MASTER_SIZE = 0x198
BEGIN_SCENE_COMPARE = (
    "master_self_preserved", "shader_entry_nonzero", "shader_exit_zero",
    "blend_shadow_entry", "blend_shadow_exit", "other_preserved")


def native_begin_scene(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxBeginScene` master transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    master_arg = entry.get("rdi")
    if not isinstance(master_arg, int) or master_arg == 0:
        raise ObservationError("the RDI master pointer was not observed")
    master_address, master_entry = _native_region(
        observation, "entry", "master", BEGIN_SCENE_MASTER_SIZE)
    exit_address, master_exit = _native_region(
        observation, "exit", "master", BEGIN_SCENE_MASTER_SIZE)
    if master_address != master_arg or exit_address != master_address:
        raise ObservationError("the master region identity is not the RDI argument")
    allowed = set(range(0x0C, 0x30)) | set(range(0x70, 0x78))
    unexpected = [index for index in range(BEGIN_SCENE_MASTER_SIZE)
                  if index not in allowed and
                  master_entry[index] != master_exit[index]]
    shader_entry = _setter_u64(master_entry, 0x70)
    shader_exit = _setter_u64(master_exit, 0x70)
    self_entry = _setter_u64(master_entry, 0)
    self_exit = _setter_u64(master_exit, 0)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "shader_entry_nonzero": shader_entry != 0,
        "shader_exit_zero": shader_exit == 0,
        "blend_shadow_entry": master_entry[0x0C:0x30].hex(),
        "blend_shadow_exit": master_exit[0x0C:0x30].hex(),
        "master_self_preserved": (
            self_entry == master_address and self_exit == master_address),
        "other_preserved": not unexpected,
        "unexpected_changes": unexpected,
    }


def compare_begin_scene(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxBeginScene` shader/attribute and blend transition."""
    pair, problem = _normalized_live_pair(
        reference, candidate, BEGIN_SCENE_FUNCTION, BEGIN_SCENE_ENTRY,
        native_begin_scene)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["master_self_preserved"]:
            return _disposition(
                [f"the {label} observation changed the master self pointer"],
                "divergent", ())
        if not state["shader_exit_zero"]:
            return _disposition(
                [f"the {label} observation did not clear the current shader"],
                "divergent", ())
        if not state["other_preserved"]:
            return _disposition(
                [f"the {label} observation changed unexpected master offsets "
                 f"{[hex(offset) for offset in state['unexpected_changes']]}"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in BEGIN_SCENE_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


CREATE_INDEX_BUFFER_FUNCTION = "_GfxCreateIndexBuffer"
CREATE_INDEX_BUFFER_ENTRY = "0x15ec154"
CREATE_INDEX_BUFFER_HEADER_SIZE = 8
CREATE_INDEX_BUFFER_COMPARE = (
    "first_argument_nonzero", "argument_count", "header_count",
    "header_identity_nonzero", "data_pointer_nonzero", "returned_header_nonzero",
    "header_count_matches_argument")


def native_create_index_buffer(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxCreateIndexBuffer` header transition."""
    image_base, return_address, entry, final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    returned = final.get("rax")
    if not isinstance(returned, int) or returned == 0:
        raise ObservationError("the returned header register was not observed")
    header_address, header_exit = _native_region(
        observation, "exit", "header", CREATE_INDEX_BUFFER_HEADER_SIZE)
    if header_address != returned:
        raise ObservationError(
            "the exit header identity is not the returned RAX argument")
    argument_count = entry["rdx"] & 0xFFFFFFFF
    header_count = _setter_u32(header_exit, 0)
    header_identity = _setter_u32(header_exit, 4)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "first_argument_nonzero": entry["rdi"] != 0,
        "data_pointer_nonzero": entry["rsi"] != 0,
        "argument_count": argument_count,
        "header_count": header_count,
        "header_identity": header_identity,
        "header_identity_nonzero": header_identity != 0,
        "header_exit": header_exit.hex(),
        "returned_header_nonzero": returned != 0,
        "header_count_matches_argument": header_count == argument_count,
    }


def compare_create_index_buffer(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxCreateIndexBuffer` header and identity contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, CREATE_INDEX_BUFFER_FUNCTION,
        CREATE_INDEX_BUFFER_ENTRY, native_create_index_buffer)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and \
                not state["header_identity_nonzero"]:
            return _disposition(
                [f"the {label} observation has no allocated GL buffer identity"],
                "unsupported", ())
        if not state["header_count_matches_argument"]:
            return _disposition(
                [f"the {label} observation wrote a count that differs from EDX"],
                "divergent", ())
        if not state["returned_header_nonzero"]:
            return _disposition(
                [f"the {label} observation returned no header"], "divergent", ())
    compare_fields = [
        field for field in CREATE_INDEX_BUFFER_COMPARE
        if both_gl or field != "header_identity_nonzero"
    ]
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in compare_fields
        if original[field] != replacement[field]]
    excluded = ()
    if both_gl:
        if original["header_identity"] != replacement["header_identity"]:
            findings.append(
                "header_identity differs "
                f"({original['header_identity']!r} vs "
                f"{replacement['header_identity']!r})")
        if original["header_exit"] != replacement["header_exit"]:
            findings.append(
                f"header_exit differs ({original['header_exit']!r} vs "
                f"{replacement['header_exit']!r})")
    elif "metal-live" in (original["mode"], replacement["mode"]):
        # A Metal buffer index is a backend-local identity, not a GL name.
        excluded = (0x04, 0x05, 0x06, 0x07)
        left = bytearray.fromhex(original["header_exit"])
        right = bytearray.fromhex(replacement["header_exit"])
        left[4:8] = b"\0" * 4
        right[4:8] = b"\0" * 4
        if bytes(left) != bytes(right):
            findings.append(
                "header_exit differs outside the backend buffer identity")
    elif original["header_exit"] != replacement["header_exit"]:
        findings.append(
            f"header_exit differs ({original['header_exit']!r} vs "
            f"{replacement['header_exit']!r})")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


CLEAR_TEXTURE_FUNCTION = "_GfxClearTexture"
CLEAR_TEXTURE_ENTRY = "0x15ec836"
CLEAR_TEXTURE_HEADER_SIZE = 0x1C


def native_clear_texture(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxClearTexture` header cleanup transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    header_arg = entry.get("rdi")
    if not isinstance(header_arg, int) or header_arg == 0:
        raise ObservationError("the RDI header pointer was not observed")
    header_address, entry_bytes = _native_region(
        observation, "entry", "header", CLEAR_TEXTURE_HEADER_SIZE)
    exit_address, exit_bytes = _native_region(
        observation, "exit", "header", CLEAR_TEXTURE_HEADER_SIZE)
    if header_address != header_arg or exit_address != header_address:
        raise ObservationError(
            "the header region identity is not the RDI argument")
    flags = entry_bytes[0x19:0x1C]
    problems = []
    for offset in list(range(0, 4)) + [0x18]:
        if entry_bytes[offset] != exit_bytes[offset]:
            problems.append(offset)
    if _setter_u32(exit_bytes, 0x04) != 0:
        problems.append(0x04)
    if _setter_u32(exit_bytes, 0x0C) != 0:
        problems.append(0x0C)
    for flag_index, slot_offset in ((0, 0x08), (1, 0x10), (2, 0x14)):
        flag_offset = 0x19 + flag_index
        if flags[flag_index] == 0:
            for byte in range(slot_offset, slot_offset + 4):
                if entry_bytes[byte] != exit_bytes[byte]:
                    problems.append(byte)
            if entry_bytes[flag_offset] != exit_bytes[flag_offset]:
                problems.append(flag_offset)
        else:
            if _setter_u32(exit_bytes, slot_offset) != 0:
                problems.append(slot_offset)
            if exit_bytes[flag_offset] != 0:
                problems.append(flag_offset)
    changed = [index for index in range(CLEAR_TEXTURE_HEADER_SIZE)
               if entry_bytes[index] != exit_bytes[index]]
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "entry_header": entry_bytes.hex(),
        "exit_header": exit_bytes.hex(),
        "entry_identity": _setter_u32(entry_bytes, 0x04),
        "entry_flags": flags.hex(),
        "exit_identity_zero": _setter_u32(exit_bytes, 0x04) == 0,
        "exit_flags_zero": exit_bytes[0x19:0x1C] == b"\0\0\0",
        "transformation_valid": not problems,
        "unexpected_changes": problems,
        "changed_offsets": changed,
    }


def compare_clear_texture(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxClearTexture` header cleanup contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, CLEAR_TEXTURE_FUNCTION, CLEAR_TEXTURE_ENTRY,
        native_clear_texture)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and \
                state["entry_identity"] == 0:
            return _disposition(
                [f"the {label} observation has no allocated GL texture name"],
                "unsupported", ())
        if not state["transformation_valid"]:
            return _disposition(
                [f"the {label} observation left unexpected header changes at "
                 f"{[hex(offset) for offset in state['unexpected_changes']]}"],
                "divergent", ())
        if not state["exit_identity_zero"]:
            return _disposition(
                [f"the {label} observation did not clear the texture slot"],
                "divergent", ())
        if not state["exit_flags_zero"]:
            return _disposition(
                [f"the {label} observation left renderbuffer/framebuffer flags "
                 "set"], "divergent", ())
    findings = []
    if original["exit_header"] != replacement["exit_header"]:
        findings.append(
            f"exit_header differs ({original['exit_header']!r} vs "
            f"{replacement['exit_header']!r})")
    left = bytearray.fromhex(original["entry_header"])
    right = bytearray.fromhex(replacement["entry_header"])
    excluded = ()
    if not both_gl:
        excluded = tuple(range(0x04, 0x18))
        for offset in range(4, 0x18, 4):
            left[offset:offset + 4] = (
                b"\1\0\0\0" if any(left[offset:offset + 4]) else b"\0" * 4)
            right[offset:offset + 4] = (
                b"\1\0\0\0" if any(right[offset:offset + 4]) else b"\0" * 4)
    if bytes(left) != bytes(right):
        findings.append(
            f"entry_header differs ({original['entry_header']!r} vs "
            f"{replacement['entry_header']!r})")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


SET_INDEX_BUFFER_FUNCTION = "_GfxSetIndexBuffer"
SET_INDEX_BUFFER_ENTRY = "0x15ec28e"
SET_INDEX_BUFFER_MASTER_SIZE = 0x198
SET_INDEX_BUFFER_COMPARE = (
    "buffer_count", "buffer_identity_nonzero", "buffer_preserved",
    "master_count", "master_count_matches", "master_other_preserved")


def native_set_index_buffer(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetIndexBuffer` bind/count transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    buffer_address, buffer_entry = _native_region(
        observation, "entry", "buffer", 8)
    buffer_exit_address, buffer_exit = _native_region(
        observation, "exit", "buffer", 8)
    if buffer_address != entry["rsi"] or buffer_address == 0 or \
            buffer_exit_address != buffer_address:
        raise ObservationError(
            "the buffer region identity is not the RSI argument")
    master_address, master_entry = _native_region(
        observation, "entry", "master", SET_INDEX_BUFFER_MASTER_SIZE)
    master_exit_address, master_exit = _native_region(
        observation, "exit", "master", SET_INDEX_BUFFER_MASTER_SIZE)
    if master_address != entry["rdi"] or master_address == 0 or \
            master_exit_address != master_address:
        raise ObservationError(
            "the master region identity is not the RDI argument")
    count = _setter_u32(buffer_entry, 0x00)
    identity = _setter_u32(buffer_entry, 0x04)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "buffer_count": count,
        "buffer_identity": identity,
        "buffer_identity_nonzero": identity != 0,
        "buffer_preserved": buffer_entry == buffer_exit,
        "master_count": _setter_u32(master_exit, 0x68),
        "master_count_matches": _setter_u32(master_exit, 0x68) == count,
        "master_other_preserved": (
            master_entry[:0x68] == master_exit[:0x68] and
            master_entry[0x6C:] == master_exit[0x6C:]),
    }


def compare_set_index_buffer(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxSetIndexBuffer` bind and count contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_INDEX_BUFFER_FUNCTION,
        SET_INDEX_BUFFER_ENTRY, native_set_index_buffer)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in SET_INDEX_BUFFER_COMPARE
        if original[field] != replacement[field]]
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    if both_gl and original["buffer_identity"] != replacement["buffer_identity"]:
        findings.append(
            f"buffer_identity differs ({original['buffer_identity']!r} vs "
            f"{replacement['buffer_identity']!r})")
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["buffer_preserved"]:
            findings.append(f"the {label} observation modified the index buffer header")
        if not state["master_count_matches"]:
            findings.append(f"the {label} master count is not the index buffer count")
        if not state["master_other_preserved"]:
            findings.append(f"the {label} observation modified unrelated master state")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


UPDATE_TEXTURE_FUNCTION = "_GfxUpdateTexture"
UPDATE_TEXTURE_ENTRY = "0x15ec66f"
UPDATE_TEXTURE_HEADER_SIZE = 0x28
UPDATE_TEXTURE_COMPARE = (
    "data_nonzero", "width", "height", "texture_name_nonzero",
    "header_fields", "header_preserved")


def native_update_texture(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxUpdateTexture` full-level upload."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rsi", "rdx", "rcx", "r9"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    header_address, entry_bytes = _native_region(
        observation, "entry", "header", UPDATE_TEXTURE_HEADER_SIZE)
    exit_address, exit_bytes = _native_region(
        observation, "exit", "header", UPDATE_TEXTURE_HEADER_SIZE)
    if header_address != entry["r9"] or header_address == 0 or \
            exit_address != header_address:
        raise ObservationError(
            "the header region identity is not the R9 argument")
    width = entry["rdx"] & 0xFFFFFFFF
    height = entry["rcx"] & 0xFFFFFFFF
    if width & 0x80000000:
        width -= 0x100000000
    if height & 0x80000000:
        height -= 0x100000000
    texture_name = _setter_u32(entry_bytes, 0x04)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "data_nonzero": entry["rsi"] != 0,
        "width": width,
        "height": height,
        "texture_name": texture_name,
        "texture_name_nonzero": texture_name != 0,
        "header_fields": entry_bytes[0x18:0x28].hex(),
        "header_preserved": entry_bytes == exit_bytes,
    }


def compare_update_texture(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxUpdateTexture` header and argument contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, UPDATE_TEXTURE_FUNCTION, UPDATE_TEXTURE_ENTRY,
        native_update_texture)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in UPDATE_TEXTURE_COMPARE
        if original[field] != replacement[field]]
    if both_gl and original["texture_name"] != replacement["texture_name"]:
        findings.append(
            f"texture_name differs ({original['texture_name']!r} vs "
            f"{replacement['texture_name']!r})")
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["header_preserved"]:
            findings.append(f"the {label} observation modified the texture header")
        if not state["texture_name_nonzero"]:
            findings.append(f"the {label} texture header has no bound name")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


SET_RASTERIZER_STATE_FUNCTION = "_GfxSetRasterizerState"
SET_RASTERIZER_STATE_ENTRY = "0x15ea35a"
SET_RASTERIZER_MASTER_SIZE = 0x198
SET_RASTERIZER_STATE_SIZE = 0x2C
# Struct alignment padding after bool front_ccw (+0x19..+0x1b) and trailing
# allocation bytes past the 0x1a-byte SRasterizerDescription (+0x2a..+0x2b).
SET_RASTERIZER_STATE_PADDING = (0x19, 0x1A, 0x1B, 0x2A, 0x2B)
SET_RASTERIZER_COMPARE = (
    "wireframe", "state_pointer_nonzero", "state_header",
    "state_descriptor_consequential", "state_preserved",
    "master_self_preserved", "master_raster_entry", "master_raster_exit",
    "master_raster_expected", "master_raster_consistent",
    "other_master_preserved")


def native_set_rasterizer_state(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetRasterizerState` master transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    handle_arg = entry.get("rdi")
    state_arg = entry.get("rsi")
    if not isinstance(handle_arg, int) or handle_arg == 0:
        raise ObservationError("the RDI handle pointer was not observed")
    if not isinstance(state_arg, int):
        raise ObservationError("the RSI rasterizer-state argument was not observed")
    master_address, master_entry = _native_region(
        observation, "entry", "master", SET_RASTERIZER_MASTER_SIZE)
    exit_master_address, master_exit = _native_region(
        observation, "exit", "master", SET_RASTERIZER_MASTER_SIZE)
    state_address, state_entry = _native_region(
        observation, "entry", "state", SET_RASTERIZER_STATE_SIZE)
    exit_state_address, state_exit = _native_region(
        observation, "exit", "state", SET_RASTERIZER_STATE_SIZE)
    if master_address == 0 or exit_master_address != master_address:
        raise ObservationError("the master region identity changed")
    expected_state = state_arg if state_arg != 0 else _setter_u64(master_entry, 0x90)
    if expected_state == 0 or state_address != expected_state or \
            exit_state_address != state_address:
        raise ObservationError(
            "the rasterizer state identity is neither RSI nor the master slot")
    wireframe = master_entry[0x194] != 0
    expected = bytearray(state_entry[:16])
    if wireframe:
        expected[4:8] = (0x1b01).to_bytes(4, "little")
    unexpected = [
        index for index in range(SET_RASTERIZER_MASTER_SIZE)
        if not (0x54 <= index < 0x64) and
        master_entry[index] != master_exit[index]]
    self_entry = _setter_u64(master_entry, 0)
    self_exit = _setter_u64(master_exit, 0)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "wireframe": wireframe,
        "state_pointer_nonzero": expected_state != 0,
        "state_header": state_entry[:16].hex(),
        "state_descriptor": state_entry[16:].hex(),
        "state_descriptor_consequential": bytes(
            value for offset, value in enumerate(state_entry[16:], start=16)
            if offset not in SET_RASTERIZER_STATE_PADDING).hex(),
        "state_preserved": state_entry == state_exit,
        "master_self_preserved": (
            self_entry == master_address and self_exit == master_address),
        "master_raster_entry": master_entry[0x54:0x64].hex(),
        "master_raster_exit": master_exit[0x54:0x64].hex(),
        "master_raster_expected": bytes(expected).hex(),
        "master_raster_consistent": master_exit[0x54:0x64] == bytes(expected),
        "other_master_preserved": not unexpected,
        "unexpected_master_changes": unexpected,
    }


def compare_set_rasterizer_state(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxSetRasterizerState` raster-snapshot contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_RASTERIZER_STATE_FUNCTION,
        SET_RASTERIZER_STATE_ENTRY, native_set_rasterizer_state)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["state_preserved"]:
            return _disposition(
                [f"the {label} observation changed the rasterizer state object"],
                "divergent", ())
        if not state["master_self_preserved"]:
            return _disposition(
                [f"the {label} observation changed the master self pointer"],
                "divergent", ())
        if not state["master_raster_consistent"]:
            return _disposition(
                [f"the {label} master raster snapshot does not match the state"],
                "divergent", ())
        if not state["other_master_preserved"]:
            return _disposition(
                [f"the {label} observation changed unexpected master offsets "
                 f"{[hex(offset) for offset in state['unexpected_master_changes']]}"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in SET_RASTERIZER_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent",
                        SET_RASTERIZER_STATE_PADDING)


CLEAR_FUNCTION = "_GfxClear"
CLEAR_ENTRY = "0x15ea552"
CLEAR_MASTER_SIZE = 0x130
CLEAR_COMPARE = (
    "flags", "color_pointer_nonzero", "color_entry", "color_preserved",
    "scissor_box", "scissor_flag", "color_mask", "depth_write_flag",
    "stencil_mask", "target_bound", "viewport_width", "viewport_height",
    "window_width", "window_height", "master_preserved")


def native_clear(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxClear` master-state transition.

    `_GfxClear` writes no master fields; its effects are transient GL state and
    the clear itself. The contract records the inputs that select those effects
    and requires the captured master bytes to be preserved. A colour region is
    compared when the observation explicitly captured the caller colour.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    if entry["rdi"] == 0:
        raise ObservationError("the RDI handle pointer was not observed")
    master_address, master_entry = _native_region(
        observation, "entry", "master", CLEAR_MASTER_SIZE)
    exit_address, master_exit = _native_region(
        observation, "exit", "master", CLEAR_MASTER_SIZE)
    if master_address == 0 or exit_address != master_address:
        raise ObservationError("the master region identity changed")
    flags = entry["rsi"] & 0xFFFFFFFF
    color_pointer = entry["rdx"]
    color_entry = b""
    color_preserved = True
    entry_memory = (observation.get("memory") or {}).get("entry") or {}
    if "color" in entry_memory:
        color_address, color_entry = _native_region(
            observation, "entry", "color", 16)
        exit_color_address, color_exit = _native_region(
            observation, "exit", "color", 16)
        if (color_pointer == 0 or color_address != color_pointer or
                exit_color_address != color_address):
            raise ObservationError("the colour region identity is not the RDX argument")
        color_preserved = color_entry == color_exit
    elif color_pointer != 0:
        raise ObservationError(
            "the clear colour argument was non-null but no color region was captured")
    scissor_box = [
        struct.unpack_from("<i", master_entry, 0xBC)[0],
        struct.unpack_from("<i", master_entry, 0xC0)[0],
        struct.unpack_from("<i", master_entry, 0xB0)[0],
        struct.unpack_from("<i", master_entry, 0xAC)[0],
    ]
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "flags": flags,
        "color_pointer_nonzero": color_pointer != 0,
        "color_entry": color_entry.hex(),
        "color_preserved": color_preserved,
        "scissor_box": scissor_box,
        "scissor_flag": master_entry[0x60],
        "color_mask": master_entry[0x2C:0x30].hex(),
        "depth_write_flag": master_entry[0x31],
        "stencil_mask": _setter_u32(master_entry, 0x40),
        "target_bound": _setter_u64(master_entry, 0x78) != 0,
        "viewport_width": _setter_u32(master_entry, 0xB0),
        "viewport_height": _setter_u32(master_entry, 0xAC),
        "window_width": _setter_u32(master_entry, 0xA0),
        "window_height": _setter_u32(master_entry, 0xA4),
        "master_preserved": master_entry == master_exit,
    }


def compare_clear(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxClear` input/preservation contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, CLEAR_FUNCTION, CLEAR_ENTRY, native_clear)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["master_preserved"]:
            return _disposition(
                [f"the {label} observation changed the master object"],
                "divergent", ())
        if not state["color_preserved"]:
            return _disposition(
                [f"the {label} observation changed caller colour memory"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in CLEAR_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


SET_BLEND_STATE_FUNCTION = "_GfxSetBlendState"
SET_BLEND_STATE_ENTRY = "0x15ea0bf"
SET_BLEND_STATE_MASTER_SIZE = 0x198
SET_BLEND_STATE_STATE_SIZE = 0x4C
SET_BLEND_STATE_SNAPSHOT_SIZE = 0x24
SET_BLEND_STATE_COMPARE = (
    "state_header", "state_preserved", "handle_preserved",
    "master_self_preserved", "snapshot_entry", "snapshot_exit",
    "snapshot_matches_state", "other_preserved", "state_pointer_nonzero",
    "state_snapshot", "state_descriptor", "null_state")
BLEND_STATE_EFFECTS = ("blend-snapshot",)


def native_set_blend_state(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetBlendState` master snapshot transition.

    The original body resolves a null RSI descriptor through `master+0x80`
    before copying the 0x24-byte blend snapshot. The null-descriptor shape is
    admitted with the state region absent or explicitly unresolved at address
    zero; snapshot bytes and all preservation checks remain required.
    """
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    handle_arg = entry.get("rdi")
    state_arg = entry.get("rsi")
    if not isinstance(handle_arg, int) or handle_arg == 0:
        raise ObservationError("the RDI handle pointer was not observed")
    if not isinstance(state_arg, int):
        raise ObservationError("the RSI blend-state pointer was not observed")
    null_state = state_arg == 0
    handle_address, handle_entry = _native_region(
        observation, "entry", "handle", 8)
    exit_handle_address, handle_exit = _native_region(
        observation, "exit", "handle", 8)
    master_address, master_entry = _native_region(
        observation, "entry", "master", SET_BLEND_STATE_MASTER_SIZE)
    exit_master_address, master_exit = _native_region(
        observation, "exit", "master", SET_BLEND_STATE_MASTER_SIZE)
    if handle_address != handle_arg or exit_handle_address != handle_address:
        raise ObservationError("the handle identity is not the RDI argument")
    master_pointer = _setter_u64(handle_entry, 0)
    if master_pointer == 0 or master_address != master_pointer or \
            exit_master_address != master_address:
        raise ObservationError(
            "the master region identity is not the handle's master pointer")
    if null_state:
        for phase in ("entry", "exit"):
            region = (((observation.get("memory") or {}).get(phase) or {})
                      .get("state"))
            if region is not None and (
                    region.get("address") != 0 or
                    region.get("bytes") is not None):
                raise ObservationError(
                    "the null blend-state descriptor unexpectedly resolved")
        state_header = "null"
        state_snapshot = "null"
        state_descriptor = "null"
        state_preserved = True
        snapshot_matches_state = None
    else:
        state_address, state_entry = _native_region(
            observation, "entry", "state", SET_BLEND_STATE_STATE_SIZE)
        exit_state_address, state_exit = _native_region(
            observation, "exit", "state", SET_BLEND_STATE_STATE_SIZE)
        if state_address != state_arg or exit_state_address != state_address:
            raise ObservationError(
                "the blend-state identity is not the RSI argument")
        state_header = state_entry.hex()
        state_snapshot = state_entry[:SET_BLEND_STATE_SNAPSHOT_SIZE].hex()
        state_descriptor = state_entry[SET_BLEND_STATE_SNAPSHOT_SIZE:].hex()
        state_preserved = state_entry == state_exit
        snapshot_matches_state = (
            master_exit[0x0C:0x30] == state_entry[:SET_BLEND_STATE_SNAPSHOT_SIZE])
    allowed = set(range(0x0C, 0x30))
    unexpected = [index for index in range(SET_BLEND_STATE_MASTER_SIZE)
                  if index not in allowed and
                  master_entry[index] != master_exit[index]]
    snapshot_entry = master_entry[0x0C:0x30]
    snapshot_exit = master_exit[0x0C:0x30]
    self_entry = _setter_u64(master_entry, 0)
    self_exit = _setter_u64(master_exit, 0)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "state_header": state_header,
        "state_snapshot": state_snapshot,
        "state_descriptor": state_descriptor,
        "state_pointer_nonzero": not null_state,
        "null_state": null_state,
        "state_preserved": state_preserved,
        "handle_preserved": (handle_entry == handle_exit and
                             exit_handle_address == handle_address),
        "master_self_preserved": (
            self_entry == master_address and self_exit == master_address),
        "snapshot_entry": snapshot_entry.hex(),
        "snapshot_exit": snapshot_exit.hex(),
        "snapshot_matches_state": snapshot_matches_state,
        "other_preserved": not unexpected,
        "unexpected_changes": unexpected,
    }


def compare_set_blend_state(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxSetBlendState` GL/CPU snapshot transition."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_BLEND_STATE_FUNCTION,
        SET_BLEND_STATE_ENTRY, native_set_blend_state)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["state_preserved"]:
            return _divergent_with_effect(
                f"the {label} observation modified the blend-state header")
        if not state["handle_preserved"]:
            return _divergent_with_effect(
                f"the {label} observation modified the engine handle")
        if not state["master_self_preserved"]:
            return _divergent_with_effect(
                f"the {label} observation changed the master self pointer")
        if not state["other_preserved"]:
            return _divergent_with_effect(
                f"the {label} observation changed unexpected master offsets "
                f"{[hex(offset) for offset in state['unexpected_changes']]}")
        if not state["null_state"] and not state["snapshot_matches_state"]:
            return _divergent_with_effect(
                f"the {label} observation did not copy the blend snapshot "
                "into the master")
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in SET_BLEND_STATE_COMPARE
        if original[field] != replacement[field]]
    if not findings:
        return _disposition(findings, "exact", ())
    result = _disposition(findings, "divergent", ())
    result["failed_effects"] = list(BLEND_STATE_EFFECTS)
    return result


def _divergent_with_effect(message: str, effects=BLEND_STATE_EFFECTS) -> dict:
    result = _disposition([message], "divergent", ())
    result["failed_effects"] = list(effects)
    return result


CREATE_RENDER_TARGET_TEXTURE_FUNCTION = "_GfxCreateRenderTargetTexture"
CREATE_RENDER_TARGET_TEXTURE_ENTRY = "0x15ecb7f"
CREATE_RENDER_TARGET_TEXTURE_HEADER_SIZE = 0x44
CREATE_RENDER_TARGET_TEXTURE_MASTER_SIZE = 0x198
CREATE_RENDER_TARGET_TEXTURE_WRITTEN = (
    (0x04, 0x18),
    (0x28, 0x10),
    (0x40, 4),
)
CREATE_RENDER_TARGET_TEXTURE_COMPARE = (
    "input_width", "input_height", "input_format", "input_depth_flag",
    "input_samples", "returned_header", "texture_name_nonzero",
    "framebuffer_nonzero", "alias_framebuffer_nonzero",
    "depth_renderbuffer_present", "color_renderbuffer_present",
    "cube_flag", "framebuffer_flag", "depth_flag", "multisample_flag",
    "width", "height", "format", "bytes_per_pixel", "mip_count",
    "width_matches_input", "height_matches_input", "format_matches_input",
    "depth_flag_matches_input", "depth_renderbuffer_matches_input",
    "color_renderbuffer_matches_multisample",
    "multisample_matches_input", "alias_matches_framebuffer",
)


def native_create_render_target_texture(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxCreateRenderTargetTexture` header transition."""
    image_base, return_address, entry, final = _admitted_invocation(observation)
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    returned = final.get("rax")
    if not isinstance(returned, int) or returned == 0:
        raise ObservationError("the returned header register was not observed")
    header_address, header_exit = _native_region(
        observation, "exit", "header",
        CREATE_RENDER_TARGET_TEXTURE_HEADER_SIZE)
    if header_address != returned:
        raise ObservationError(
            "the exit header identity is not the returned RAX argument")
    master_address, master_entry = _native_region(
        observation, "entry", "master",
        CREATE_RENDER_TARGET_TEXTURE_MASTER_SIZE)
    master_exit_address, master_exit = _native_region(
        observation, "exit", "master",
        CREATE_RENDER_TARGET_TEXTURE_MASTER_SIZE)
    if master_address != entry["rdi"] or master_exit_address != master_address:
        raise ObservationError("the master identity is not the RDI argument")
    input_width = entry["rsi"] & 0xFFFFFFFF
    input_height = entry["rdx"] & 0xFFFFFFFF
    input_format = entry["rcx"] & 0xFFFFFFFF
    input_depth_flag = entry["r8"] & 0xFFFFFFFF
    input_samples = entry["r9"] & 0xFFFFFFFF
    texture_name = _setter_u32(header_exit, 0x04)
    framebuffer = _setter_u32(header_exit, 0x08)
    alias_framebuffer = _setter_u32(header_exit, 0x0C)
    depth_renderbuffer = _setter_u32(header_exit, 0x10)
    color_renderbuffer = _setter_u32(header_exit, 0x14)
    width = _setter_u32(header_exit, 0x28)
    height = _setter_u32(header_exit, 0x2C)
    format = _setter_u32(header_exit, 0x30)
    bytes_per_pixel = _setter_u32(header_exit, 0x34)
    mip_count = _setter_u32(header_exit, 0x40)
    master_multisample = master_entry[0x192] != 0
    expected_multisample = input_samples >= 2 and master_multisample
    written = b"".join(
        header_exit[offset:offset + size]
        for offset, size in CREATE_RENDER_TARGET_TEXTURE_WRITTEN)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "input_width": input_width,
        "input_height": input_height,
        "input_format": input_format,
        "input_depth_flag": input_depth_flag,
        "input_samples": input_samples,
        "returned_header": True,
        "header_written": written.hex(),
        "master_preserved": master_entry == master_exit,
        "texture_name_nonzero": texture_name != 0,
        "framebuffer_nonzero": framebuffer != 0,
        "alias_framebuffer_nonzero": alias_framebuffer != 0,
        "depth_renderbuffer_present": depth_renderbuffer != 0,
        "color_renderbuffer_present": color_renderbuffer != 0,
        "cube_flag": header_exit[0x18],
        "framebuffer_flag": header_exit[0x19],
        "depth_flag": header_exit[0x1A],
        "multisample_flag": header_exit[0x1B],
        "width": width,
        "height": height,
        "format": format,
        "bytes_per_pixel": bytes_per_pixel,
        "mip_count": mip_count,
        "width_matches_input": width == input_width,
        "height_matches_input": height == input_height,
        "format_matches_input": format == input_format,
        "depth_flag_matches_input": (header_exit[0x1A] != 0) == (
            input_depth_flag != 0),
        "depth_renderbuffer_matches_input": (depth_renderbuffer != 0) == (
            input_depth_flag != 0),
        "color_renderbuffer_matches_multisample": (color_renderbuffer != 0) == (
            header_exit[0x1B] != 0),
        "multisample_matches_input": (header_exit[0x1B] != 0) == (
            expected_multisample),
        "alias_matches_framebuffer": (
            alias_framebuffer == framebuffer and alias_framebuffer != 0),
    }


def compare_create_render_target_texture(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxCreateRenderTargetTexture` header contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, CREATE_RENDER_TARGET_TEXTURE_FUNCTION,
        CREATE_RENDER_TARGET_TEXTURE_ENTRY,
        native_create_render_target_texture)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["master_preserved"]:
            return _disposition(
                [f"the {label} observation modified the engine master"],
                "divergent", ())
        if not (state["texture_name_nonzero"] and
                state["framebuffer_nonzero"] and
                state["alias_framebuffer_nonzero"]):
            return _disposition(
                [f"the {label} observation has no drawable target identity"],
                "unsupported", ())
        for field in (
                "width_matches_input", "height_matches_input",
                "format_matches_input", "depth_flag_matches_input",
                "depth_renderbuffer_matches_input",
                "color_renderbuffer_matches_multisample",
                "multisample_matches_input", "alias_matches_framebuffer"):
            if not state[field]:
                return _disposition(
                    [f"the {label} observation violates {field}"],
                    "divergent", ())
        if state["mip_count"] != 0:
            return _disposition(
                [f"the {label} observation stored a nonzero render-target mip count"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in CREATE_RENDER_TARGET_TEXTURE_COMPARE
        if original[field] != replacement[field]]
    excluded = () if both_gl else tuple(range(0x04, 0x18))
    if both_gl and original["header_written"] != replacement["header_written"]:
        findings.append(
            "header_written differs "
            f"({original['header_written']!r} vs "
            f"{replacement['header_written']!r})")
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


SET_RENDER_TARGET_FUNCTION = "_GfxSetRenderTarget"
SET_RENDER_TARGET_ENTRY = "0x15ed004"
SET_RENDER_TARGET_MASTER_SIZE = 0x130
SET_RENDER_TARGET_TARGET_SIZE = 0x44
SET_RENDER_TARGET_COMPARE = (
    "target_nonzero", "target_framebuffer_nonzero", "source_width",
    "source_height", "stored_width", "stored_height", "old_viewport_x",
    "old_viewport_y", "viewport_x", "viewport_y", "reserved_zero",
    "handle_preserved", "target_preserved", "master_matches_expected",
    "width_matches_source", "height_matches_source",
    "viewport_x_preserved", "viewport_y_preserved",
    "stored_target_nonzero", "stored_target_matches_argument",
)


def native_set_render_target(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxSetRenderTarget` master transition."""
    image_base, return_address, entry, _final = _admitted_invocation(
        observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    handle_address, handle_entry = _native_region(
        observation, "entry", "handle", 8)
    handle_exit_address, handle_exit = _native_region(
        observation, "exit", "handle", 8)
    if handle_address != entry["rdi"] or handle_exit_address != handle_address:
        raise ObservationError("the handle identity is not the RDI argument")
    master_pointer = _setter_u64(handle_entry, 0)
    if master_pointer == 0:
        raise ObservationError("the handle did not identify a master object")
    master_address, master_entry = _native_region(
        observation, "entry", "master", SET_RENDER_TARGET_MASTER_SIZE)
    master_exit_address, master_exit = _native_region(
        observation, "exit", "master", SET_RENDER_TARGET_MASTER_SIZE)
    if master_address != master_pointer or \
            master_exit_address != master_address:
        raise ObservationError("the master identity is not the handle's master")
    target = entry["rsi"]
    target_nonzero = target != 0
    target_entry = target_exit = b""
    if target_nonzero:
        target_address, target_entry = _native_region(
            observation, "entry", "target", SET_RENDER_TARGET_TARGET_SIZE)
        target_exit_address, target_exit = _native_region(
            observation, "exit", "target", SET_RENDER_TARGET_TARGET_SIZE)
        if target_address != target or target_exit_address != target:
            raise ObservationError(
                "the target identity is not the RSI argument")
    old_viewport_x = _setter_u32(master_entry, 0xB4)
    old_viewport_y = _setter_u32(master_entry, 0xB8)
    if target_nonzero:
        source_width = _setter_u32(target_entry, 0x28)
        source_height = _setter_u32(target_entry, 0x2C)
    else:
        source_width = _setter_u32(master_entry, 0xA0)
        source_height = _setter_u32(master_entry, 0xA4)
    expected = bytearray(master_entry)
    struct.pack_into("<I", expected, 0xAC, source_height)
    struct.pack_into("<I", expected, 0xB0, source_width)
    struct.pack_into("<I", expected, 0xB4, old_viewport_x)
    struct.pack_into("<I", expected, 0xB8, old_viewport_y)
    expected[0xBC:0xC4] = b"\x00" * 8
    struct.pack_into("<Q", expected, 0x78, target)
    stored_height = _setter_u32(master_exit, 0xAC)
    stored_width = _setter_u32(master_exit, 0xB0)
    viewport_x = _setter_u32(master_exit, 0xB4)
    viewport_y = _setter_u32(master_exit, 0xB8)
    stored_target = _setter_u64(master_exit, 0x78)
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "target_nonzero": target_nonzero,
        "target_framebuffer_nonzero": (
            target_nonzero and _setter_u32(target_entry, 0x0C) != 0),
        "target_header_preserved": target_entry == target_exit,
        "source_width": source_width,
        "source_height": source_height,
        "stored_width": stored_width,
        "stored_height": stored_height,
        "old_viewport_x": old_viewport_x,
        "old_viewport_y": old_viewport_y,
        "viewport_x": viewport_x,
        "viewport_y": viewport_y,
        "reserved_zero": master_exit[0xBC:0xC4] == b"\x00" * 8,
        "handle_preserved": handle_entry == handle_exit,
        "target_preserved": target_entry == target_exit,
        "master_matches_expected": master_exit == bytes(expected),
        "width_matches_source": stored_width == source_width,
        "height_matches_source": stored_height == source_height,
        "viewport_x_preserved": viewport_x == old_viewport_x,
        "viewport_y_preserved": viewport_y == old_viewport_y,
        "stored_target_nonzero": stored_target != 0,
        "stored_target_matches_argument": stored_target == target,
    }


def compare_set_render_target(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxSetRenderTarget` master/header contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, SET_RENDER_TARGET_FUNCTION,
        SET_RENDER_TARGET_ENTRY, native_set_render_target)
    if problem:
        return problem
    original, replacement = pair
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        for field in ("handle_preserved", "target_preserved",
                      "master_matches_expected", "width_matches_source",
                      "height_matches_source", "viewport_x_preserved",
                      "viewport_y_preserved", "reserved_zero",
                      "stored_target_matches_argument"):
            if not state[field]:
                return _disposition(
                    [f"the {label} observation violates {field}"],
                    "divergent", ())
        if state["target_nonzero"] and not state["target_framebuffer_nonzero"]:
            return _disposition(
                [f"the {label} observation has no drawable target framebuffer"],
                "divergent", ())
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in SET_RENDER_TARGET_COMPARE
        if original[field] != replacement[field]]
    return _disposition(findings, "exact" if not findings else "divergent", ())


RESOLVE_FUNCTION = "_GfxResolve"
RESOLVE_ENTRY = "0x15ece13"
RESOLVE_HEADER_SIZE = 0x30
RESOLVE_COMPARE = (
    "handle_nonzero", "rsi_address_nonzero", "texture_name",
    "width", "height", "header_preserved")


def native_resolve(observation: dict, request: dict) -> dict:
    """Normalize one admitted `_GfxResolve` copy-to-texture transition."""
    image_base, return_address, entry, _final = _admitted_invocation(observation)
    for name in ("rdi", "rsi"):
        if not isinstance(entry.get(name), int):
            raise ObservationError(f"the {name} entry register was not observed")
    header_address, header_entry = _native_region(
        observation, "entry", "texture", RESOLVE_HEADER_SIZE)
    header_exit_address, header_exit = _native_region(
        observation, "exit", "texture", RESOLVE_HEADER_SIZE)
    if header_address != entry["rsi"] or header_address == 0 or \
            header_exit_address != header_address:
        raise ObservationError(
            "the texture region identity is not the RSI argument")
    return {
        "tier": observation.get("evidence_tier"),
        "candidate": request.get("replacement"),
        "executable_sha256": request.get("executable_sha256"),
        "invocation": observation.get("invocation"),
        "caller_rva": return_address - image_base,
        "handle_nonzero": entry["rdi"] != 0,
        "rsi_address_nonzero": entry["rsi"] != 0,
        "texture_name": _setter_u32(header_entry, 0x04),
        "width": _setter_u32(header_entry, 0x28),
        "height": _setter_u32(header_entry, 0x2C),
        "header_preserved": header_entry == header_exit,
    }


def compare_resolve(reference: dict, candidate: dict) -> dict:
    """Compare the scoped `_GfxResolve` bind/copy/unbind contract."""
    pair, problem = _normalized_live_pair(
        reference, candidate, RESOLVE_FUNCTION, RESOLVE_ENTRY, native_resolve)
    if problem:
        return problem
    original, replacement = pair
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    findings = [
        f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
        for field in RESOLVE_COMPARE
        if field != "texture_name" and original[field] != replacement[field]]
    if both_gl and original["texture_name"] != replacement["texture_name"]:
        findings.append(
            f"texture_name differs ({original['texture_name']!r} vs "
            f"{replacement['texture_name']!r})")
    if original["width"] == 0 or original["height"] == 0:
        findings.append("the resolve extents are empty")
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["handle_nonzero"]:
            findings.append(f"the {label} observation has a null handle")
        if not state["header_preserved"]:
            findings.append(f"the {label} observation modified the texture header")
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    return _disposition(findings, "exact" if not findings else "divergent",
                        excluded)


LIVE_CONTRACTS = {
    SETTER_ENTRY: compare_set_vertex_buffers,
    SET_SHADER_ENTRY: compare_set_shader,
    SET_TEXTURES_ENTRY: compare_set_textures,
    DRAW_ENTRY: compare_draw,
    DRAW_INDEXED_ENTRY: compare_draw_indexed,
    DEPTH_STATE_ENTRY: compare_depth_state,
    BLEND_STATE_ENTRY: compare_blend_state,
    SET_DEPTH_STATE_ENTRY: compare_set_depth_state,
    PRESENT_ENTRY: compare_present,
    LINK_SHADER_ENTRY: compare_link_shader,
    INITIALIZE_TEXTURE_ENTRY: compare_initialize_texture,
    UPDATE_VERTEX_BUFFER_ENTRY: compare_update_vertex_buffer,
    CREATE_INDEX_BUFFER_ENTRY: compare_create_index_buffer,
    UPDATE_INDEX_BUFFER_ENTRY: compare_update_index_buffer,
    DESTROY_SHADER_ENTRY: compare_destroy_shader,
    BEGIN_SCENE_ENTRY: compare_begin_scene,
    CLEAR_TEXTURE_ENTRY: compare_clear_texture,
    UPDATE_TEXTURE_ENTRY: compare_update_texture,
    SET_INDEX_BUFFER_ENTRY: compare_set_index_buffer,
    SET_RASTERIZER_STATE_ENTRY: compare_set_rasterizer_state,
    CLEAR_ENTRY: compare_clear,
    SET_BLEND_STATE_ENTRY: compare_set_blend_state,
    CREATE_RENDER_TARGET_TEXTURE_ENTRY: compare_create_render_target_texture,
    SET_RENDER_TARGET_ENTRY: compare_set_render_target,
    RESOLVE_ENTRY: compare_resolve,
}

# Describe only effects directly established by these existing observations.
# New contracts declare their own coverage here as part of their controls.
LIVE_EFFECTS = {
    SETTER_ENTRY: SETTER_EFFECTS,
    SET_SHADER_ENTRY: ("shader-selection-state",),
    SET_TEXTURES_ENTRY: ("single-texture-binding-state",),
    DRAW_ENTRY: ("draw-cpu-state",),
    DRAW_INDEXED_ENTRY: ("indexed-draw-cpu-state",),
    DEPTH_STATE_ENTRY: ("depth-state-create-abi",),
    BLEND_STATE_ENTRY: ("blend-state-create-abi",),
    SET_DEPTH_STATE_ENTRY: ("depth-state-transition",),
    PRESENT_ENTRY: ("present-cpu-transition",),
    LINK_SHADER_ENTRY: ("shader-link-cpu-transition",),
    INITIALIZE_TEXTURE_ENTRY: ("texture-init-header", "texture-init-image-descriptors"),
    UPDATE_VERTEX_BUFFER_ENTRY: ("vertex-update-state",),
    UPDATE_INDEX_BUFFER_ENTRY: ("index-update-state",),
    DESTROY_SHADER_ENTRY: ("shader-destroy-header",),
    BEGIN_SCENE_ENTRY: ("begin-scene-state",),
    CREATE_INDEX_BUFFER_ENTRY: ("index-create-header",),
    CLEAR_TEXTURE_ENTRY: ("clear-texture-header-cleanup",),
    UPDATE_TEXTURE_ENTRY: ("texture-update-header-and-arguments",),
    SET_INDEX_BUFFER_ENTRY: ("index-bind-and-count-state",),
    SET_RASTERIZER_STATE_ENTRY: ("rasterizer-snapshot",),
    CLEAR_ENTRY: ("clear-input-and-preservation",),
    SET_BLEND_STATE_ENTRY: ("blend-snapshot",),
    CREATE_RENDER_TARGET_TEXTURE_ENTRY: ("render-target-create-header",),
    SET_RENDER_TARGET_ENTRY: ("render-target-master-and-header",),
    RESOLVE_ENTRY: ("resolve-arguments", "resolve-header-preservation"),
}


# Rendering-relevant functions whose principal consequential effect is an
# ordered GPU observation. The anchor identifies the effect occurrence; input
# correspondence is carried by a canonical semantic prefix or a transfer
# witness, never by the integrity digest of a backend-specific serialization.
GPU_EFFECTS = {
    PRESENT_FUNCTION: {"entry": PRESENT_ENTRY, "kind": "frame",
                       "effect": "presented-frame-pixels"},
    RESOLVE_FUNCTION: {"entry": RESOLVE_ENTRY, "kind": "destination",
                       "effect": "resolve-destination-pixels"},
    CLEAR_FUNCTION: {"entry": CLEAR_ENTRY, "kind": "clear",
                     "effect": "clear-target-pixels"},
}


def _gpu_hex(value: object) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,16}", value):
        return hex(int(value, 16))
    if type(value) is int and 0 <= value < 2**64:
        return hex(value)
    return None


def _gpu_digest(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _gpu_region(value: object) -> bool:
    return (isinstance(value, list) and len(value) == 4 and
            all(type(item) is int for item in value) and
            value[0] <= value[2] and value[1] <= value[3])


def _gpu_anchor(anchor: object) -> tuple[dict, str, int] | None:
    if not isinstance(anchor, dict):
        return None
    contract = GPU_EFFECTS.get(anchor.get("entry"))
    if contract is None:
        return None
    caller = _gpu_hex(anchor.get("caller"))
    occurrence = anchor.get("invocation", anchor.get("occurrence"))
    if (caller is None or type(occurrence) is not int or
            not 1 <= occurrence <= 1000000):
        return None
    if anchor.get("entry") == RESOLVE_FUNCTION and (
            anchor.get("resource") != "destination" or anchor.get("phase") != "after"):
        return None
    return contract, caller, occurrence


def _gpu_resolve_witness_valid(witness: object) -> bool:
    if not isinstance(witness, dict) or witness.get("format") != "eu4-resolve-witness/v1":
        return False
    if witness.get("operation") != "resolve-destination":
        return False
    source, destination = witness.get("source"), witness.get("destination")
    if not isinstance(source, dict) or not isinstance(destination, dict):
        return False
    if (not isinstance(source.get("kind"), str) or
            not isinstance(destination.get("kind"), str) or
            not isinstance(source.get("width"), int) or source["width"] <= 0 or
            not isinstance(source.get("height"), int) or source["height"] <= 0 or
            not isinstance(destination.get("width"), int) or destination["width"] <= 0 or
            not isinstance(destination.get("height"), int) or destination["height"] <= 0 or
            not isinstance(source.get("format"), int) or source["format"] <= 0 or
            not isinstance(destination.get("format"), int) or destination["format"] <= 0 or
            not isinstance(source.get("samples"), int) or source["samples"] < 0 or
            not isinstance(destination.get("samples"), int) or destination["samples"] < 0 or
            type(destination.get("level")) is not int or destination["level"] < 0 or
            type(destination.get("fully_overwritten")) is not bool):
        return False
    if not _gpu_digest(source.get("content_sha256")):
        return False
    if (not _gpu_digest(destination.get("previous_sha256")) and
            destination.get("fully_overwritten") is not True):
        return False
    if (not _gpu_region(witness.get("source_region")) or
            not _gpu_region(witness.get("destination_region")) or
            type(witness.get("mask")) is not int or type(witness.get("filter")) is not int):
        return False
    effect = witness.get("effect")
    if (not isinstance(effect, dict) or
            set(effect) != {"caller", "occurrence", "resource", "phase"}):
        return False
    if (not isinstance(effect.get("caller"), str) or
            not re.fullmatch(r"0x[0-9a-f]+", effect["caller"]) or
            type(effect.get("occurrence")) is not int or effect["occurrence"] <= 0 or
            effect.get("resource") != "destination" or effect.get("phase") != "after"):
        return False
    return True


def _gpu_clear_witness_valid(witness: object) -> bool:
    if (not isinstance(witness, dict) or
            witness.get("format") != "eu4-clear-witness/v1" or
            witness.get("operation") != "full-color-clear"):
        return False
    target = witness.get("target")
    channels = witness.get("affected_channels")
    color = witness.get("color")
    color_mask = witness.get("color_mask")
    scissor = witness.get("scissor")
    if (not isinstance(target, dict) or
            target.get("role") not in ("drawable", "render-target") or
            any(type(target.get(key)) is not int or target[key] <= 0
                for key in ("width", "height", "internal_format", "samples")) or
            type(target.get("srgb")) is not bool or
            not isinstance(target.get("color_bits"), list) or
            len(target["color_bits"]) != 4 or
            any(type(item) is not int or item < 0 for item in target["color_bits"]) or
            not isinstance(channels, list) or not channels or
            channels != [("red", "green", "blue", "alpha")[index]
                         for index in range(4) if target["color_bits"][index] > 0] or
            type(witness.get("mask")) is not int or (witness.get("mask") & 0x4000) == 0 or
            not isinstance(color, list) or len(color) != len(channels) or
            any(not isinstance(item, (int, float)) or isinstance(item, bool)
                for item in color) or
            not isinstance(color_mask, list) or len(color_mask) != len(channels) or
            any(item != 1 for item in color_mask) or
            type(witness.get("mask")) is not int or
            type(witness.get("framebuffer_srgb")) is not bool or
            not isinstance(scissor, dict) or type(scissor.get("enabled")) is not bool):
        return False
    if scissor["enabled"] and not _gpu_region(scissor.get("box")):
        return False
    for key in ("depth", "stencil"):
        value = witness.get(key)
        if value is not None and not isinstance(value, (int, float)):
            return False
    return True


def _gpu_correspondence(expected: dict, observed: dict, contract: dict) -> bool:
    if contract["kind"] == "frame":
        left, right = expected.get("prefix_sha256"), observed.get("prefix_sha256")
        return _gpu_digest(left) and left == right
    if contract["kind"] == "destination":
        left, right = expected.get("resolve_witness"), observed.get("resolve_witness")
        if not (_gpu_resolve_witness_valid(left) and _gpu_resolve_witness_valid(right)):
            return False
        def canonical(witness: dict) -> dict:
            value = json.loads(json.dumps(witness))
            if value["destination"].get("fully_overwritten") is True:
                value["destination"]["previous_sha256"] = None
            return value
        return canonical(left) == canonical(right)
    if contract["kind"] == "clear":
        left, right = expected.get("clear_witness"), observed.get("clear_witness")
        return (_gpu_clear_witness_valid(left) and _gpu_clear_witness_valid(right)
                and left == right)
    return False


def _gpu_evaluation(expected: dict, observed: dict, pixel_exact: bool) -> dict | None:
    """One authoritative GPU effect evaluation used for review and re-admission."""
    left = _gpu_anchor(expected.get("anchor"))
    right = _gpu_anchor(observed.get("anchor"))
    if left is None and right is None:
        return None
    contract = left[0] if left is not None else right[0]
    findings: list[str] = []
    correspondence = False
    if (left is None or right is None or left[0]["entry"] != right[0]["entry"] or
            left[1] != right[1] or left[2] != right[2] or
            expected.get("kind") != contract["kind"] or
            observed.get("kind") != contract["kind"]):
        disposition = "incomparable"
        findings.append("the GPU effect is not bound to the same function effect occurrence")
    elif (expected.get("mode"), observed.get("mode")) not in ALLOWED_PAIRS:
        disposition = "unsupported"
        findings.append("the GPU execution configurations are not an admitted comparison pair")
    elif (not expected.get("executable_sha256") or
          expected.get("executable_sha256") != observed.get("executable_sha256")):
        disposition = "unsupported"
        findings.append("the GPU observations are not of the same game build")
    else:
        correspondence = _gpu_correspondence(expected, observed, contract)
        if not correspondence:
            disposition = "incomparable"
            findings.append("the GPU observations do not establish corresponding rendering inputs")
        elif not pixel_exact:
            disposition = "divergent"
            findings.append("the corresponding GPU effect pixels differ")
        else:
            disposition = "exact"
    return {"disposition": disposition, "findings": findings,
            "effects": [contract["effect"]] if disposition == "exact" else [],
            "contract": contract, "input_correspondence": (
                "matched" if correspondence else "unestablished")}


def _gpu_observation(frame: dict, path: Path, contract: dict) -> dict:
    anchor = _gpu_anchor(frame.get("anchor")) or (contract, None, None)
    invocation = frame.get("function_invocation")
    if type(invocation) is not int or not 1 <= invocation <= 1000000:
        invocation = None
    return {
        "entry": anchor[0]["entry"], "caller": anchor[1],
        "effect_occurrence": anchor[2],
        "invocation": invocation,
        "invocation_kind": "effect" if invocation is None else "function",
        "mode": frame.get("mode"),
        "acquisition": str(Path(path).resolve().parent),
        "image": str(Path(path).resolve()),
        "observation_sha256": frame.get("observation_sha256"),
        "request_sha256": frame.get("request_sha256"),
        "executable_sha256": frame.get("executable_sha256"),
        "library_sha256": frame.get("library_sha256"),
        "prefix_sha256": frame.get("prefix_sha256"),
        "resolve_witness": frame.get("resolve_witness"),
        "clear_witness": frame.get("clear_witness"),
        "kind": "gpu", "effect": contract["effect"],
    }


def gpu_effect_record(reference_path: Path | str, actual_path: Path | str,
                      expected: dict, observed: dict, *, pixel_exact: bool) -> dict | None:
    """Build one function-effect record from a reviewed live frame pair."""
    evaluation = _gpu_evaluation(expected, observed, pixel_exact)
    if evaluation is None:
        return None
    contract = evaluation["contract"]
    identity = {
        "format": 1, "comparator": "validation/function_compare.py",
        "comparator_source": artifacts.source(str(REPO_ROOT)),
        "contract_sha256": sha256_bytes(Path(__file__).read_bytes()),
        "function": expected.get("anchor", {}).get("entry")
        if isinstance(expected.get("anchor"), dict) else None,
        "evidence": "gpu",
        "reference": _gpu_observation(expected, Path(reference_path), contract),
        "candidate": _gpu_observation(observed, Path(actual_path), contract),
    }
    return {**evaluation, "input_differences": {}, "identity": identity,
            "evidence": "gpu", "pixel_exact": bool(pixel_exact)}


def _gpu_progress_admissible(record: dict, plan: dict) -> bool:
    from tools import capture
    from tools.compare import compare_pixels

    if (not record.get("reviewed") or record.get("disposition") != "exact" or
            record.get("contract") != plan["reviewedContract"] or
            record.get("revision") != plan["revision"] or
            record.get("input_differences") or record.get("findings") or
            record.get("control") or record.get("controls")):
        return False
    items = record.get("observations")
    if not isinstance(items, list) or len(items) != 2 or any(
            not isinstance(item, dict) or item.get("kind") != "gpu" or
            item.get("invocation_kind") != "effect" for item in items):
        return False
    if tuple(item.get("mode") for item in items) not in ALLOWED_PAIRS:
        return False
    if record.get("pair") != "/".join(item["mode"] for item in items):
        return False
    admitted = []
    for item in items:
        image = item.get("image")
        if not isinstance(image, str) or not image:
            return False
        mode = item["mode"]
        role = "actual" if mode == "metal-live" else "original" if mode == "gl" else "reference"
        try:
            payload, frame = capture.verified_frame(Path(image), role=role)
        except (capture.CaptureError, EvidenceError, OSError, ValueError, KeyError, TypeError):
            return False
        if frame.get("mode") != mode:
            return False
        anchor = _gpu_anchor(frame.get("anchor"))
        if anchor is None:
            return False
        contract, caller, occurrence = anchor
        if frame.get("kind") != contract["kind"]:
            return False
        if (item.get("entry") != contract["entry"] or item.get("caller") != caller or
                item.get("effect_occurrence") != occurrence or
                item.get("effect") != contract["effect"] or
                item.get("prefix_sha256") != frame.get("prefix_sha256") or
                item.get("resolve_witness") != frame.get("resolve_witness") or
                item.get("clear_witness") != frame.get("clear_witness")):
            return False
        if (frame.get("executable_sha256") != item.get("executable_sha256") or
                frame.get("observation_sha256") != item.get("observation_sha256") or
                frame.get("library_sha256") != item.get("library_sha256")):
            return False
        if mode != "gl":
            expected_library = (plan.get("libraries") or {}).get(mode)
            if (not isinstance(expected_library, str) or
                    not Path(expected_library).is_file() or
                    item.get("library_sha256") !=
                    sha256_bytes(Path(expected_library).read_bytes()) or
                    not artifacts.build_current(Path(expected_library))):
                return False
        admitted.append((payload, frame))
    first, second = admitted[0][1], admitted[1][1]
    if (first.get("executable_sha256") != second.get("executable_sha256") or
            first.get("anchor") != second.get("anchor")):
        return False
    try:
        statistics = compare_pixels(
            admitted[0][0], admitted[1][0], width=first["width"],
            height=first["height"], reference_layout=first["layout"],
            reference_origin=first["origin"], actual_layout=second["layout"],
            actual_origin=second["origin"])
    except (ValueError, TypeError, KeyError):
        return False
    if first["width"] != second["width"] or first["height"] != second["height"]:
        return False
    evaluation = _gpu_evaluation(first, second, statistics["exact"])
    if evaluation is None or evaluation["disposition"] != "exact":
        return False
    return (record.get("effects") == evaluation["effects"] and
            evaluation["effects"] == [evaluation["contract"]["effect"]])


def _binding_inputs(state: dict) -> dict:
    """Read only observed entry fields whose pointer roles can be established."""
    observation, request = state["observation"], state["request"]
    registers = {reg: observation["registers"]["entry"][reg] for reg in request.get("registers", ())}
    entry_memory = (observation.get("memory") or {}).get("entry") or {}
    memory = {m["name"]: entry_memory[m["name"]]
              for m in request.get("memory", ())
              if m.get("phase") != "exit" and m["name"] in entry_memory}
    fields = {}
    for region, register, offset, name in (("handle", "rdi", 0xA8, "master"),
                                           ("samplers", "r9", 0x14, "sampler_header")):
        if region == "samplers" and request["rva"] != SET_TEXTURES_ENTRY:
            continue
        pointer, data = memory.get(region), memory.get(name)
        if (not pointer or not data or not registers.get(register)
                or pointer["address"] != registers[register]):
            continue
        raw = bytes.fromhex(pointer["bytes"])
        if len(raw) < 8:
            continue
        base = _setter_u64(raw, 0)
        expected = pointer["address"] if region == "handle" else data["address"]
        if not base or base != expected:
            continue
        index = base + offset - data["address"]
        payload = bytes.fromhex(data["bytes"])
        if 0 <= index <= len(payload) - 4:
            if name == "master":
                fields["master+0xa8"] = _setter_u32(payload, index)
            else:
                value, = struct.unpack_from("<f", payload, index)
                fields["sampler+0x14"] = value if math.isfinite(value) else payload[index:index+4].hex()
    return fields


def compare_retained(reference: Path | str, candidate: Path | str, *,
                     reference_invocation: int | None = None,
                     candidate_invocation: int | None = None) -> dict:
    """Compare two retained acquisitions through their trusted acquisition admission."""
    from tools import trace

    for label, value in (("reference_invocation", reference_invocation),
                         ("candidate_invocation", candidate_invocation)):
        if value is not None and (type(value) is not int or not 1 <= value <= trace.MAX_INVOCATION):
            raise ValueError(f"{label} must be an integer from 1 to {trace.MAX_INVOCATION}")
    admitted, refusals = [], []
    for name, directory, selected in (("reference", reference, reference_invocation),
                                      ("candidate", candidate, candidate_invocation)):
        try:
            admitted.append(trace.admit_acquisition(directory, selected=selected))
        except trace.TracePrerequisiteError:
            raise
        except trace.TraceError as error:
            refusals.append(f"the {name} acquisition is not admitted: {error}")
    if refusals:
        return _disposition(refusals[:1], "incomplete")
    first, second = admitted
    allow_shift = reference_invocation is not None and candidate_invocation is not None
    if allow_shift:
        first = {**first, "allow_invocation_shift": True}
        second = {**second, "allow_invocation_shift": True}
    left, right = first["request"], second["request"]
    rva = left.get("rva") if left.get("rva") == right.get("rva") else None
    compare = LIVE_CONTRACTS.get(rva)
    result = compare(first, second) if compare else _identity_problem(first, second)
    # A preserved input can already differ before the setter. No new effect
    # contract or verdict follows from these entry values.
    a, b = first["observation"], second["observation"]
    if (rva in (SETTER_ENTRY, SET_SHADER_ENTRY, SET_TEXTURES_ENTRY)
            and left["function"] == right["function"]
            and left["executable_sha256"] == right["executable_sha256"]
            and tuple(map(_execution_mode, admitted)) in ALLOWED_PAIRS
            and (allow_shift or a["invocation"] == b["invocation"])
            and a["return_address"] - a["image_base"] == b["return_address"] - b["image_base"]):
        ref_inputs, candidate_inputs = map(_binding_inputs, admitted)
        differences = {key: [value, candidate_inputs[key]] for key, value in ref_inputs.items()
                       if key in candidate_inputs and value != candidate_inputs[key]}
        if differences:
            result["input_differences"] = differences

    ref_inv = first["observation"].get("invocation")
    cand_inv = second["observation"].get("invocation")
    for role, state in zip(("reference", "candidate"), admitted):
        request, observation = state["request"], state["observation"]
        result.setdefault("identity", {})[role] = {
            "acquisition": state["path"], "entry": request["rva"],
            "caller": hex(observation["return_address"] - observation["image_base"]),
            "invocation": observation["invocation"], "mode": state["record"]["mode"],
            "executable_sha256": request["executable_sha256"],
            "library_sha256": (request.get("library") or {}).get("sha256"),
            "source": state.get("source"),
            "request_sha256": state["record"].get("request_sha256"),
            "observation_sha256": state["record"].get("observation_sha256"),
        }
    result["effects"] = list(LIVE_EFFECTS.get(rva, ())) if result["disposition"] == "exact" else []
    result["identity"].update({
        "format": 1,
        "comparator": "validation/function_compare.py",
        "comparator_source": artifacts.source(str(REPO_ROOT)),
        "contract_sha256": sha256_bytes(Path(__file__).read_bytes()),
        "function": first["request"].get("function"),
        "invocation": ref_inv,
        "reference_invocation": ref_inv,
        "candidate_invocation": cand_inv,
        "invocation_correspondence": "explicit_shift" if allow_shift and ref_inv != cand_inv else "equal",
        "reference_mode": first["record"].get("mode"),
        "candidate_mode": second["record"].get("mode"),
    })
    return result


def progress_proof(plan: dict, rejected: dict[str, str] | None = None) -> list[str]:
    from tools import trace

    note = (lambda rid, reason: rejected.__setitem__(rid, reason)) if rejected is not None else (lambda _r, _m: None)

    workspace = Path(plan["workspace"])
    if (artifacts.source(str(REPO_ROOT))["head"] != plan["revision"]
            or artifacts._git_observation(str(REPO_ROOT), "status", "--porcelain", "--", "tools", "validation") != ""
            or sha256_bytes(Path(__file__).read_bytes()) != plan["reviewedContract"]):
        raise ObservationError("reviewed comparison revision changed")
    contract = workspace / "validation/function_compare.py"
    try:
        candidate_contract = sha256_bytes(admitted_output_file(contract, workspace).read_bytes())
    except (EvidenceError, OSError):
        candidate_contract = None
    def _library_state(mode: str, value: object) -> tuple[str | None, str | None]:
        if not value:
            return None, f"{mode} library binding is missing"
        path = Path(str(value))
        if not path.is_file():
            return None, f"{mode} library is missing"
        if path.resolve() != path:
            return None, f"{mode} library path is not canonical"
        if not artifacts.build_current(path):
            return None, f"{mode} library build is stale"
        return sha256_bytes(path.read_bytes()), None

    library_state = {mode: _library_state(mode, value) for mode, value in plan["libraries"].items()}

    def admit_pair(items: list[dict], entry: str | None = None) -> list[dict] | None:
        if len(items) != 2 or tuple(item["mode"] for item in items) not in ALLOWED_PAIRS:
            return None
        target = entry or items[0]["entry"]
        admitted = [trace.admit_acquisition(item["acquisition"], selected=item["invocation"]) for item in items]
        if any(got["record"][k] != item[k] for got, item in zip(admitted, items)
               for k in ("mode", "request_sha256", "observation_sha256")) or any(
               got["request"]["rva"] != target or item["entry"] != target
               for got, item in zip(admitted, items)):
            return None
        return admitted

    applicable = []
    for record in plan["records"]:
        rid = record["id"]
        try:
            if (isinstance(record.get("observations"), list) and
                    any(isinstance(item, dict) and item.get("kind") == "gpu"
                        for item in record["observations"])):
                if _gpu_progress_admissible(record, plan):
                    applicable.append(rid)
                else:
                    note(rid, "GPU effect evidence is not admissible for current contract/binaries")
                continue
            contract = plan["reviewedContract"] if record["reviewed"] else candidate_contract
            if record["contract"] != contract:
                note(rid, f"{'reviewed' if record['reviewed'] else 'candidate'} comparator contract SHA changed")
                continue
            if record["reviewed"] and record["revision"] != plan["revision"]:
                note(rid, "reviewed comparator revision changed")
                continue
            items = record["observations"]
            admitted = admit_pair(items)
            if admitted is None:
                note(rid, "observation identity or acquisition no longer admitted")
                continue
            def _obs_problem() -> str | None:
                for got, item in zip(admitted, items):
                    mode = item["mode"]
                    if mode == "gl":
                        continue
                    current_sha, lib_err = library_state.get(mode, (None, f"{mode} library binding is missing"))
                    if lib_err:
                        return lib_err
                    if current_sha != item["library_sha256"]:
                        return f"{mode} library SHA differs from current build"
                    if (got["request"].get("library") or {}).get("sha256") != item["library_sha256"]:
                        return f"{mode} request library SHA mismatch"
                    if (got["source"] or {}).get("build_current") is not True:
                        return f"{mode} observation recorded against non-current build"
                return None

            if problem := _obs_problem():
                note(rid, problem)
                continue
            if not record["reviewed"]:
                if not record.get("controls"):
                    note(rid, "provisional negative control is missing")
                    continue
                control = json.loads(admitted_output_file(Path(record["controls"]), workspace).read_bytes())
                if (control["disposition"] != "divergent" or not control.get("findings")
                        or control["identity"]["contract_sha256"] != record["contract"]
                        or not record["effects"] or not set(record["effects"]) <= set(control.get("failed_effects", ()))
                        or admit_pair([control["identity"][s] for s in ("reference", "candidate")], items[0]["entry"]) is None):
                    note(rid, "provisional negative control no longer satisfies contract")
                    continue
            applicable.append(rid)
        except trace.TracePrerequisiteError:
            raise
        except (trace.TraceError, EvidenceError, OSError, ValueError, KeyError, TypeError) as exc:
            note(rid, f"proof error: {type(exc).__name__}")
            continue
    return applicable


def main(argv: list[str] | None = None) -> int:
    """Compare one retained original and one retained reconstructed acquisition."""
    import argparse
    import sys

    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 2 and argv[0] == "--progress":
        rejected: dict[str, str] = {}
        applicable = progress_proof(json.loads(argv[1]), rejected)
        print(json.dumps({"disposition": "exact", "applicable": applicable, "rejected": rejected}))
        return 0
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--reference-invocation", type=int)
    parser.add_argument("--candidate-invocation", type=int)
    parser.add_argument("--out", type=Path,
                        help="fresh result directory")
    arguments = parser.parse_args(argv)
    from tools import trace
    try:
        destination = admit_output(arguments.out) if arguments.out is not None else None
        if destination is not None:
            destination.mkdir(parents=True, exist_ok=True)
        result = compare_retained(
            arguments.reference, arguments.candidate,
            reference_invocation=arguments.reference_invocation,
            candidate_invocation=arguments.candidate_invocation)
        result = {**result, "diagnostic": True, "source": result.get("identity", {}).get(
            "comparator_source") or artifacts.source(str(REPO_ROOT))}
    except trace.TracePrerequisiteError as error:
        print(json.dumps({
            "status": "unavailable", "detail": str(error),
            "operational": {"ok": False, "problems": [str(error)]}},
            indent=2, sort_keys=True))
        return 1
    except (EvidenceError, ValueError, ObservationError) as error:
        print(json.dumps({"disposition": "error", "findings": [str(error)]},
                         indent=2, sort_keys=True))
        return 2
    except OSError as error:
        print(json.dumps({"status": "unavailable", "detail": str(error)},
                         indent=2, sort_keys=True))
        return 1
    if destination is not None:
        artifact = destination / "live-differential.json"
        artifact.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        result["artifact"] = str(artifact)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["disposition"] == "exact" else 1


if __name__ == "__main__":
    raise SystemExit(main())
