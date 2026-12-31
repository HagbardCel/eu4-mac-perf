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
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path

from tools import candidate as artifacts
from tools.evidence import EvidenceError, admit_output, admitted_output_file, sha256_bytes
from tools.trace import DESTROY_VERTEX_BUFFER_ENTRY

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
# One reconstructed invocation is compared between two admitted authentic
# acquisitions through one shared invocation view and one bounded semantic
# contract table. Execution provenance, dispatch and lifecycle admission belong
# to `tools.trace.admit_acquisition`; this module owns observation access,
# semantic correspondence and effect comparison only.

STATE_DESCRIPTOR_OFFSET = 0x24
DEPTH_STATE_FUNCTION = "_GfxCreateDepthStencilState"
DEPTH_STATE_ENTRY = "0x15e9d61"
DEPTH_STATE_SIZE = 0x4C
DEPTH_DESCRIPTOR_SIZE = 0x28
DEPTH_STATE_UNWRITTEN = (0x02, 0x03, 0x09, 0x0A, 0x0B)
BLEND_STATE_FUNCTION = "_GfxCreateBlendState"
BLEND_STATE_ENTRY = "0x15e9d11"
BLEND_STATE_SIZE = 0x48
BLEND_DESCRIPTOR_SIZE = 0x24
BLEND_STATE_UNWRITTEN = (0x03,)
RASTER_STATE_FUNCTION = "_GfxCreateRasterizerState"
RASTER_STATE_ENTRY = "0x15e9db2"
RASTER_STATE_SIZE = 0x2C
RASTER_DESCRIPTOR_SIZE = 0x1A
RASTER_STATE_DESCRIPTOR_OFFSET = 0x10
# Bytes 0x0e..0x0f are SOpenGLRasterizerState Init padding; bytes 0x2a..0x2b
# are the trailing allocation bytes copied from the caller's 0x1c-byte read
# beyond the 0x1a-byte declared description, so they have no observed source.
RASTER_STATE_UNWRITTEN = (0x0E, 0x0F, 0x2A, 0x2B)
CREATE_SAMPLER_FUNCTION = "_GfxCreateSampler"
CREATE_SAMPLER_ENTRY = "0x15ecf12"
CREATE_SAMPLER_SIZE = 0x2C
CREATE_SAMPLER_DESCRIPTOR_SIZE = 0x28
CREATE_SAMPLER_MASTER_SIZE = 0xB0
CREATE_SAMPLER_MASTER_ANISOTROPY_OFFSET = 0xA8
CREATE_SAMPLER_EFFECTS = ("sampler-create-abi",)


@dataclass(frozen=True)
class LiveContract:
    """One bounded semantic contract selected by canonical entry RVA."""
    function: str
    effects: tuple[str, ...]
    normalize: Callable
    evaluate: Callable
    diagnose_inputs: Callable | None = None
    gpu_effect: tuple[str, str] | None = None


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


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def i32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<i", data, offset)[0]


def s32(value: int) -> int:
    """Interpret the low 32 bits of a register as a signed ABI value."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def _same_extent(before: bytes, after: bytes) -> None:
    if len(before) != len(after):
        raise ObservationError("the compared regions changed extent")


def changed_offsets(before: bytes, after: bytes) -> list[int]:
    _same_extent(before, after)
    return [offset for offset, (first, second)
            in enumerate(zip(before, after, strict=True)) if first != second]


def unexpected_changes(before: bytes, after: bytes,
                       allowed: tuple[tuple[int, int], ...] = ()) -> list[int]:
    """Differing offsets outside half-open `(offset, length)` write ranges."""
    permitted = {offset
                 for start, length in allowed
                 if length > 0
                 for offset in range(start, start + length)}
    return [offset for offset in changed_offsets(before, after)
            if offset not in permitted]


def consequential_bytes(payload: bytes, excluded: tuple[int, ...] = ()) -> bytes:
    omitted = set(excluded)
    return bytes(value for offset, value in enumerate(payload)
                 if offset not in omitted)


def project_identity_words(payload: bytes, offsets: tuple[int, ...] | range, *,
                           presence: bool = False) -> bytes:
    """Normalize selected backend-local 32-bit identity words explicitly."""
    data = bytearray(payload)
    for offset in offsets:
        word = bytes(data[offset:offset + 4])
        if len(word) != 4:
            raise ObservationError("an identity word is outside the observed region")
        if presence:
            data[offset:offset + 4] = b"\x01\0\0\0" if any(word) else b"\0" * 4
        else:
            data[offset:offset + 4] = b"\0" * 4
    return bytes(data)


def field_findings(original: dict, replacement: dict,
                   fields: tuple[str, ...]) -> list[str]:
    return [f"{field} differs ({original[field]!r} vs {replacement[field]!r})"
            for field in fields if original[field] != replacement[field]]


@dataclass(frozen=True)
class RegionPair:
    entry_address: int
    exit_address: int
    pre: bytes
    post: bytes

    @property
    def same_address(self) -> bool:
        return self.entry_address == self.exit_address

    @property
    def same_bytes(self) -> bool:
        return self.pre == self.post


@dataclass(frozen=True)
class SnapshotValues:
    entry: bytes
    exit: bytes
    state: bytes | None
    expected: bytes | None
    copied: bool | None
    outside_preserved: bool
    unexpected_changes: tuple[int, ...]
    entry_consequential: bytes
    exit_consequential: bytes
    state_consequential: bytes | None


def snapshot_values(master: RegionPair, *, state: bytes | None,
                    offset: int, size: int,
                    expected: bytes | None = None,
                    excluded: tuple[int, ...] = ()) -> SnapshotValues:
    """Extract the entry/exit snapshot and its within-execution invariants."""
    if offset < 0 or size < 0 or offset + size > len(master.pre):
        raise ObservationError("the snapshot is outside the master region")
    if len(master.pre) != len(master.post):
        raise ObservationError("the master region changed extent")
    entry = master.pre[offset:offset + size]
    exit_bytes = master.post[offset:offset + size]
    if expected is not None and len(expected) != size:
        raise ObservationError("the expected snapshot has the wrong extent")
    outside = unexpected_changes(master.pre, master.post, ((offset, size),))
    return SnapshotValues(
        entry=entry, exit=exit_bytes, state=state, expected=expected,
        copied=None if expected is None else exit_bytes == expected,
        outside_preserved=not outside, unexpected_changes=tuple(outside),
        entry_consequential=consequential_bytes(entry, excluded),
        exit_consequential=consequential_bytes(exit_bytes, excluded),
        state_consequential=(None if state is None
                             else consequential_bytes(state, excluded)))


def require_address(observed: int, expected: int, message: str) -> None:
    if observed != expected:
        raise ObservationError(message)


def require_same_address(region: RegionPair, message: str) -> None:
    if not region.same_address:
        raise ObservationError(message)


class Invocation:
    """Shared access to one admitted live observation and its request."""

    def __init__(self, observation: dict, request: dict):
        self.observation = observation
        self.request = request
        self.image_base, self.return_address, self._entry, self._exit = (
            _admitted_invocation(observation))

    def registers(self, phase: str = "entry") -> dict:
        return self._entry if phase == "entry" else self._exit

    @property
    def caller_rva(self) -> int:
        return self.return_address - self.image_base

    @property
    def evidence_tier(self):
        return self.observation.get("evidence_tier")

    @property
    def candidate(self):
        return self.request.get("replacement")

    @property
    def executable_sha256(self):
        return self.request.get("executable_sha256")

    @property
    def invocation(self):
        return self.observation.get("invocation")

    def reg(self, name: str, *, phase: str = "entry", nonzero: bool = False,
            description: str | None = None) -> int:
        value = self.registers(phase).get(name)
        if not isinstance(value, int):
            raise ObservationError(
                description or f"the {name} {phase} register was not observed")
        if nonzero and value == 0:
            raise ObservationError(description or f"the {name} {phase} register is zero")
        return value

    def region(self, name: str, *, phase: str = "entry",
               size: int) -> tuple[int, bytes]:
        return _native_region(self.observation, phase, name, size)

    def region_pair(self, name: str, *, size: int) -> RegionPair:
        entry_address, entry = self.region(name, phase="entry", size=size)
        exit_address, exit_bytes = self.region(name, phase="exit", size=size)
        return RegionPair(entry_address, exit_address, entry, exit_bytes)

    def has_region(self, name: str, *, phase: str = "entry") -> bool:
        values = (self.observation.get("memory") or {}).get(phase) or {}
        return name in values

    def raw_region(self, name: str, *, phase: str = "entry"):
        values = (self.observation.get("memory") or {}).get(phase) or {}
        return values.get(name)


def _invocation_metadata(invocation: Invocation, mode: str) -> dict:
    return {
        "tier": invocation.evidence_tier,
        "candidate": invocation.candidate,
        "executable_sha256": invocation.executable_sha256,
        "invocation": invocation.invocation,
        "caller_rva": invocation.caller_rva,
        "mode": mode,
    }


def _disposition(findings: list[str], kind: str,
                 excluded: tuple[int, ...] = ()) -> dict:
    return {"disposition": kind, "findings": findings,
            "excluded_offsets": [hex(offset) for offset in excluded]}


def _comparison_result(findings: list[str], *, excluded: tuple[int, ...] = (),
                       effects: tuple[str, ...] = ()) -> dict:
    result = _disposition(findings, "exact" if not findings else "divergent",
                          excluded)
    if findings and effects:
        result["failed_effects"] = list(effects)
    return result


def _execution_mode(state: dict) -> str | None:
    record = state.get("record")
    mode = record.get("mode") if isinstance(record, dict) else None
    return mode if mode in ("gl", "gl-live", "metal-live") else None


# Only these pairs are scientific comparisons. The reversed directions and
# same-configuration pairs are not required and are refused.
ALLOWED_PAIRS = (("gl", "gl-live"), ("gl", "metal-live"), ("gl-live", "metal-live"))


# --- State creation ----------------------------------------------------------

def native_create_state(invocation: Invocation, *, descriptor_size: int,
                        object_size: int) -> dict:
    """Normalize one admitted live create-state invocation at the recovered ABI."""
    returned = invocation.reg("rax", phase="exit",
                              description="the declared ABI registers were not observed")
    descriptor_register = invocation.reg(
        "rsi", description="the declared ABI registers were not observed")
    descriptor = invocation.region_pair("description", size=descriptor_size)
    require_address(descriptor.entry_address, descriptor_register,
                    "the observed descriptor is not the RSI argument")
    require_same_address(
        descriptor, "the descriptor identity changed between entry and exit")
    object_address, effect = None, None
    if returned != 0:
        object_address, effect = invocation.region(
            "object", phase="exit", size=object_size)
        require_address(object_address, returned,
                        "the observed object is not the returned pointer")
    return {
        "descriptor": descriptor.pre,
        "preserved": descriptor.same_bytes,
        "returned": returned != 0,
        "aliased": returned == descriptor_register,
        "overlaps": returned != 0 and _overlaps(
            object_address, object_size, descriptor.entry_address, descriptor_size),
        "object": effect,
    }


def evaluate_create_state(original: dict, replacement: dict, *,
                          descriptor_offset: int, object_size: int,
                          unwritten: tuple[int, ...], label: str,
                          effects: tuple[str, ...] = ()) -> dict:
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
    descriptor_end = descriptor_offset + len(replacement["descriptor"])
    if replacement["object"][descriptor_offset:descriptor_end] != replacement["descriptor"]:
        findings.append("the reconstructed object did not copy the admitted descriptor")
    findings += [
        f"the consequential object byte {offset:#x} differs "
        f"({original['object'][offset]:#04x} vs {replacement['object'][offset]:#04x})"
        for offset in range(object_size)
        if offset not in unwritten
        and original["object"][offset] != replacement["object"][offset]]
    return _comparison_result(findings, excluded=unwritten, effects=effects)


# --- Sampler creation --------------------------------------------------------

def native_create_sampler(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxCreateSampler` invocation at the recovered ABI."""
    master_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI master pointer was not observed")
    descriptor_arg = invocation.reg(
        "rsi", nonzero=True,
        description="the RSI sampler descriptor was not observed")
    master = invocation.region_pair("master", size=CREATE_SAMPLER_MASTER_SIZE)
    descriptor = invocation.region_pair(
        "description", size=CREATE_SAMPLER_DESCRIPTOR_SIZE)
    require_address(master.entry_address, master_arg,
                    "the master region identity is not the RDI argument")
    require_same_address(master, "the master region identity changed")
    require_address(descriptor.entry_address, descriptor_arg,
                    "the descriptor region identity is not the RSI argument")
    require_same_address(descriptor, "the descriptor region identity changed")
    returned = invocation.reg(
        "rax", phase="exit",
        description="the declared ABI registers were not observed")
    object_address, effect = None, None
    if returned != 0:
        object_address, effect = invocation.region(
            "object", phase="exit", size=CREATE_SAMPLER_SIZE)
        require_address(object_address, returned,
                        "the observed sampler object is not the returned pointer")
    return {
        "descriptor": descriptor.pre.hex(),
        "descriptor_preserved": descriptor.same_bytes,
        "master_outside_preserved": master.same_bytes,
        "max_anisotropy": u32(
            master.pre, CREATE_SAMPLER_MASTER_ANISOTROPY_OFFSET),
        "returned": returned != 0,
        "aliased": returned != 0 and returned in (descriptor_arg, master_arg),
        "overlaps": returned != 0 and (
            _overlaps(object_address, CREATE_SAMPLER_SIZE,
                      descriptor.entry_address,
                      CREATE_SAMPLER_DESCRIPTOR_SIZE) or
            _overlaps(object_address, CREATE_SAMPLER_SIZE,
                      master.entry_address, CREATE_SAMPLER_MASTER_SIZE)),
        "object": effect.hex() if effect is not None else None,
    }


def evaluate_create_sampler(original: dict, replacement: dict) -> dict:
    if (original["descriptor"] != replacement["descriptor"] or
            original["max_anisotropy"] != replacement["max_anisotropy"]):
        return _disposition(
            ["the effective sampler descriptors or master anisotropy differ"],
            "incomparable")
    if not original["descriptor_preserved"]:
        return _disposition(
            ["the original modified the caller's sampler descriptor"],
            "unsupported")
    if not original["master_outside_preserved"]:
        return _disposition(
            ["the original modified unexpected master bytes"], "unsupported")
    if original["aliased"] or original["overlaps"]:
        return _disposition(
            ["the original returned object aliases its input"], "unsupported")
    findings = []
    if not replacement["descriptor_preserved"]:
        findings.append(
            "the reconstructed function modified the caller's sampler descriptor")
    if not replacement["master_outside_preserved"]:
        findings.append(
            "the reconstructed function modified unexpected master bytes")
    if replacement["aliased"] or replacement["overlaps"]:
        findings.append("the reconstructed return aliases an input region")
    if original["returned"] != replacement["returned"]:
        findings.append(
            f"the return status differs (object={original['returned']} vs "
            f"{replacement['returned']})")
    elif not replacement["returned"]:
        return _disposition(
            ["both executions created no object; no effect was admitted"],
            "incomplete")
    elif original["object"] is not None and replacement["object"] is not None:
        before = bytes.fromhex(original["object"])
        after = bytes.fromhex(replacement["object"])
        findings += [
            f"the consequential sampler byte {offset:#x} differs "
            f"({before[offset]:#04x} vs {after[offset]:#04x})"
            for offset in range(CREATE_SAMPLER_SIZE)
            if before[offset] != after[offset]]
    return _comparison_result(findings, effects=CREATE_SAMPLER_EFFECTS)


# --- State snapshot setters --------------------------------------------------

SET_DEPTH_STATE_FUNCTION = "_GfxSetDepthStencilState"
SET_DEPTH_STATE_ENTRY = "0x15ea261"
SET_DEPTH_STATE_MASTER_SIZE = 0x8C
SET_DEPTH_STATE_STATE_SIZE = 0x24
SET_DEPTH_STATE_SNAPSHOT_OFFSET = 0x30
# The five constructor padding bytes copied verbatim by the original snapshot copy.
SET_DEPTH_STATE_PADDING = (0x02, 0x03, 0x09, 0x0A, 0x0B)
SET_DEPTH_STATE_EXCLUDED = tuple(SET_DEPTH_STATE_SNAPSHOT_OFFSET + offset
                                 for offset in SET_DEPTH_STATE_PADDING)


def native_set_depth_state(invocation: Invocation) -> dict:
    """Normalize one `_GfxSetDepthStencilState` admission and snapshot transition."""
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=SET_DEPTH_STATE_MASTER_SIZE)
    state = invocation.region_pair("state", size=SET_DEPTH_STATE_STATE_SIZE)
    require_address(handle.entry_address, invocation.reg("rdi"),
                    "the handle identity is not the RDI argument")
    require_same_address(handle, "the handle identity is not the RDI argument")
    require_address(master.entry_address, u64(handle.pre, 0),
                    "the master identity is not the handle master pointer")
    require_same_address(master, "the master identity is not the handle master pointer")
    require_address(state.entry_address, invocation.reg("rsi"),
                    "the depth-state identity is not the RSI argument")
    require_same_address(state, "the depth-state identity is not the RSI argument")
    snapshot = snapshot_values(
        master, state=state.pre, offset=SET_DEPTH_STATE_SNAPSHOT_OFFSET,
        size=SET_DEPTH_STATE_STATE_SIZE, expected=state.pre,
        excluded=SET_DEPTH_STATE_PADDING)
    return {
        "handle_preserved": handle.same_bytes,
        "state_preserved": state.same_bytes,
        "state_consequential": snapshot.state_consequential,
        "snapshot_copied": snapshot.copied,
        "snapshot_entry": snapshot.entry_consequential,
        "snapshot_exit": snapshot.exit_consequential,
        "outside_preserved": snapshot.outside_preserved,
    }


def evaluate_set_depth_state(original: dict, replacement: dict) -> dict:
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
    return _comparison_result(findings, excluded=SET_DEPTH_STATE_EXCLUDED)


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


def native_set_blend_state(invocation: Invocation) -> dict:
    """Normalize one `_GfxSetBlendState` master snapshot transition.

    The original body resolves a null RSI descriptor through `master+0x80`
    before copying the 0x24-byte blend snapshot. The null-descriptor shape is
    admitted with the state region absent or explicitly unresolved at address
    zero; snapshot bytes and all preservation checks remain required.
    """
    handle_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI handle pointer was not observed")
    state_arg = invocation.reg(
        "rsi", description="the RSI blend-state pointer was not observed")
    null_state = state_arg == 0
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=SET_BLEND_STATE_MASTER_SIZE)
    require_address(handle.entry_address, handle_arg,
                    "the handle identity is not the RDI argument")
    require_same_address(handle, "the handle identity is not the RDI argument")
    master_pointer = u64(handle.pre, 0)
    if master_pointer == 0:
        raise ObservationError(
            "the master region identity is not the handle's master pointer")
    require_address(master.entry_address, master_pointer,
                    "the master region identity is not the handle's master pointer")
    require_same_address(master,
                         "the master region identity is not the handle's master pointer")
    if null_state:
        for phase in ("entry", "exit"):
            region = invocation.raw_region("state", phase=phase)
            if region is not None and (
                    region.get("address") != 0 or
                    region.get("bytes") is not None):
                raise ObservationError(
                    "the null blend-state descriptor unexpectedly resolved")
        state_header = state_snapshot = state_descriptor = "null"
        state_preserved = True
        expected = None
        state_bytes = None
    else:
        state = invocation.region_pair("state", size=SET_BLEND_STATE_STATE_SIZE)
        require_address(state.entry_address, state_arg,
                        "the blend-state identity is not the RSI argument")
        require_same_address(state, "the blend-state identity is not the RSI argument")
        state_header = state.pre.hex()
        state_snapshot = state.pre[:SET_BLEND_STATE_SNAPSHOT_SIZE].hex()
        state_descriptor = state.pre[SET_BLEND_STATE_SNAPSHOT_SIZE:].hex()
        state_preserved = state.same_bytes
        state_bytes = state.pre
        expected = state.pre[:SET_BLEND_STATE_SNAPSHOT_SIZE]
    snapshot = snapshot_values(
        master, state=state_bytes, offset=0x0C,
        size=SET_BLEND_STATE_SNAPSHOT_SIZE, expected=expected)
    return {
        "state_header": state_header,
        "state_snapshot": state_snapshot,
        "state_descriptor": state_descriptor,
        "state_pointer_nonzero": not null_state,
        "null_state": null_state,
        "state_preserved": state_preserved,
        "handle_preserved": handle.same_bytes,
        "master_self_preserved": (
            u64(master.pre, 0) == master.entry_address and
            u64(master.post, 0) == master.entry_address),
        "snapshot_entry": snapshot.entry.hex(),
        "snapshot_exit": snapshot.exit.hex(),
        "snapshot_matches_state": snapshot.copied,
        "other_preserved": snapshot.outside_preserved,
        "unexpected_changes": list(snapshot.unexpected_changes),
    }


def evaluate_set_blend_state(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["state_preserved"]:
            return _comparison_result(
                [f"the {label} observation modified the blend-state header"],
                effects=BLEND_STATE_EFFECTS)
        if not state["handle_preserved"]:
            return _comparison_result(
                [f"the {label} observation modified the engine handle"],
                effects=BLEND_STATE_EFFECTS)
        if not state["master_self_preserved"]:
            return _comparison_result(
                [f"the {label} observation changed the master self pointer"],
                effects=BLEND_STATE_EFFECTS)
        if not state["other_preserved"]:
            return _comparison_result(
                [f"the {label} observation changed unexpected master offsets "
                 f"{[hex(offset) for offset in state['unexpected_changes']]}"],
                effects=BLEND_STATE_EFFECTS)
        if not state["null_state"] and not state["snapshot_matches_state"]:
            return _comparison_result(
                [f"the {label} observation did not copy the blend snapshot "
                 "into the master"], effects=BLEND_STATE_EFFECTS)
    findings = field_findings(original, replacement, SET_BLEND_STATE_COMPARE)
    if not findings:
        return _comparison_result(findings)
    return _comparison_result(findings, effects=BLEND_STATE_EFFECTS)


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


def native_set_rasterizer_state(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetRasterizerState` master transition."""
    handle_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI handle pointer was not observed")
    state_arg = invocation.reg(
        "rsi", description="the RSI rasterizer-state argument was not observed")
    master = invocation.region_pair("master", size=SET_RASTERIZER_MASTER_SIZE)
    state = invocation.region_pair("state", size=SET_RASTERIZER_STATE_SIZE)
    if master.entry_address == 0:
        raise ObservationError("the master region identity changed")
    require_same_address(master, "the master region identity changed")
    expected_state = state_arg if state_arg != 0 else u64(master.pre, 0x90)
    if expected_state == 0:
        raise ObservationError(
            "the rasterizer state identity is neither RSI nor the master slot")
    require_address(
        state.entry_address, expected_state,
        "the rasterizer state identity is neither RSI nor the master slot")
    require_same_address(
        state, "the rasterizer state identity is neither RSI nor the master slot")
    wireframe = master.pre[0x194] != 0
    expected = bytearray(state.pre[:16])
    if wireframe:
        expected[4:8] = (0x1B01).to_bytes(4, "little")
    snapshot = snapshot_values(
        master, state=state.pre, offset=0x54, size=16, expected=bytes(expected))
    descriptor_padding = tuple(offset - 16
                               for offset in SET_RASTERIZER_STATE_PADDING
                               if offset >= 16)
    return {
        "wireframe": wireframe,
        "state_pointer_nonzero": expected_state != 0,
        "state_header": state.pre[:16].hex(),
        "state_descriptor": state.pre[16:].hex(),
        "state_descriptor_consequential": consequential_bytes(
            state.pre[16:], descriptor_padding).hex(),
        "state_preserved": state.same_bytes,
        "master_self_preserved": (
            u64(master.pre, 0) == master.entry_address and
            u64(master.post, 0) == master.entry_address),
        "master_raster_entry": snapshot.entry.hex(),
        "master_raster_exit": snapshot.exit.hex(),
        "master_raster_expected": snapshot.expected.hex(),
        "master_raster_consistent": snapshot.copied,
        "other_master_preserved": snapshot.outside_preserved,
        "unexpected_master_changes": list(snapshot.unexpected_changes),
    }


def evaluate_set_rasterizer_state(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, SET_RASTERIZER_COMPARE)
    return _comparison_result(findings, excluded=SET_RASTERIZER_STATE_PADDING)


SET_VIEWPORT_FUNCTION = "_GfxSetViewPort"
SET_VIEWPORT_ENTRY = "0x15ea4f8"
SET_VIEWPORT_MASTER_SIZE = 0x198
SET_VIEWPORT_INPUT_SIZE = 0x18
SET_VIEWPORT_MASTER_OFFSET = 0xAC
VIEWPORT_EFFECTS = ("viewport-state",)
SET_VIEWPORT_COMPARE = (
    "input_rectangle", "input_preserved", "master_outside_preserved",
    "master_entry_rectangle", "master_exit_rectangle", "master_store_exact",
    "x", "y", "width", "height")


def native_set_viewport(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetViewPort` master rectangle transition."""
    master_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI master pointer was not observed")
    viewport_arg = invocation.reg(
        "rsi", nonzero=True,
        description="the RSI viewport rectangle was not observed")
    master = invocation.region_pair("master", size=SET_VIEWPORT_MASTER_SIZE)
    viewport = invocation.region_pair("viewport", size=SET_VIEWPORT_INPUT_SIZE)
    require_address(master.entry_address, master_arg,
                    "the master region identity is not the RDI argument")
    require_same_address(master, "the master region identity changed")
    require_address(viewport.entry_address, viewport_arg,
                    "the viewport region identity is not the RSI argument")
    require_same_address(viewport, "the viewport region identity changed")
    start = SET_VIEWPORT_MASTER_OFFSET
    stop = start + SET_VIEWPORT_INPUT_SIZE
    unexpected = unexpected_changes(
        master.pre, master.post, ((start, SET_VIEWPORT_INPUT_SIZE),))
    return {
        "input_rectangle": viewport.pre.hex(),
        "input_preserved": viewport.same_bytes,
        "master_outside_preserved": not unexpected,
        "unexpected_master_changes": list(unexpected),
        "master_entry_rectangle": master.pre[start:stop].hex(),
        "master_exit_rectangle": master.post[start:stop].hex(),
        "master_store_exact": master.post[start:stop] == viewport.pre,
        "x": i32(master.post, 0xBC),
        "y": i32(master.post, 0xC0),
        "width": i32(master.post, 0xB0),
        "height": i32(master.post, 0xAC),
    }


def evaluate_set_viewport(original: dict, replacement: dict) -> dict:
    if original["input_rectangle"] != replacement["input_rectangle"]:
        return _disposition(["the effective viewport rectangles differ"],
                            "incomparable")
    findings = []
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["input_preserved"]:
            findings.append(f"the {label} observation changed the caller rectangle")
        if not state["master_outside_preserved"]:
            findings.append(
                f"the {label} observation changed unexpected master offsets "
                f"{[hex(offset) for offset in state['unexpected_master_changes']]}")
        if not state["master_store_exact"]:
            findings.append(
                f"the {label} observation did not store the rectangle into the master")
    findings = field_findings(original, replacement, SET_VIEWPORT_COMPARE) + findings
    return _comparison_result(findings, effects=VIEWPORT_EFFECTS)


# --- Resource binding and selection -----------------------------------------

SETTER_FUNCTION = "_GfxSetVertexBuffers"
SETTER_ENTRY = "0x15ebf41"
SETTER_EFFECTS = ("vertex-binding-state",)
SETTER_REGION_SIZE = 0x10D
SETTER_MASTER_BASE = 0x64
# Region-relative fields the setter may change; the rest must be preserved.
SETTER_CHANGED = ((0x00, 4), (0x08, 4), (0xCC, 8), (0xEC, 4), (0xFC, 4), (0x10C, 1))
SETTER_COMPARE = ("header_stride", "header_count", "pre_count", "pre_stride",
                  "post_count", "post_stride", "slot0_offset", "slot0_stride",
                  "shader_state", "slot0_entry_present", "dirty")


def native_set_vertex_buffers(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetVertexBuffers` observation."""
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        invocation.reg(name)
    handle = invocation.region_pair("handle", size=8)
    element = invocation.region_pair("buffer_element", size=8)
    header = invocation.region_pair("buffer_header", size=12)
    master = invocation.region_pair("master", size=SETTER_REGION_SIZE)
    if (handle.entry_address != invocation.reg("rdi")
            or u64(handle.pre, 0) != handle.entry_address):
        raise ObservationError("the handle is not the RDI master self-pointer")
    if (master.entry_address != u64(handle.pre, 0) + SETTER_MASTER_BASE
            or not master.same_address):
        raise ObservationError("the master region identity is not the handle's master")
    if (element.entry_address != invocation.reg("rdx")
            or u64(element.pre, 0) != header.entry_address):
        raise ObservationError("the header is not the supplied buffer element")
    unexpected = unexpected_changes(master.pre, master.post, SETTER_CHANGED)
    preserved = (handle.same_bytes and handle.same_address and
                 element.same_bytes and element.same_address and
                 header.same_bytes and header.same_address)
    shader_entry = u64(master.pre, 0x0C)
    shader_exit = u64(master.post, 0x0C)
    if shader_entry == 0 and shader_exit == 0:
        shader_state = "null"
    elif shader_entry != 0 and shader_exit == shader_entry:
        shader_state = "present"
    else:
        shader_state = "changed"
    element_pointer = u64(element.pre, 0)
    return {
        # The ABI reads the count and first slot as 32-bit values.
        "count": invocation.reg("rsi") & 0xFFFFFFFF,
        "first_slot": invocation.reg("rcx") & 0xFFFFFFFF,
        "offsets_present": invocation.reg("r8") != 0,
        "strides_present": invocation.reg("r9") != 0,
        "element_nonzero": element_pointer != 0,
        "shader_state": shader_state,
        "header_stride": u32(header.pre, 0),
        "header_count": u32(header.pre, 4),
        "header_identity_nonzero": u32(header.pre, 8) != 0,
        "pre_count": u32(master.pre, 0x00),
        "pre_stride": u32(master.pre, 0x08),
        "post_count": u32(master.post, 0x00),
        "post_stride": u32(master.post, 0x08),
        "slot0_offset": u32(master.post, 0xEC),
        "slot0_stride": u32(master.post, 0xFC),
        "slot0_entry_present": u64(master.pre, 0xCC) != 0,
        "slot0_exit_is_supplied": (element_pointer != 0 and
                                   u64(master.post, 0xCC) == element_pointer),
        "dirty": master.post[0x10C],
        "preserved": not unexpected,
        "inputs_preserved": preserved,
        "unexpected_changes": unexpected,
    }


def evaluate_set_vertex_buffers(original: dict, replacement: dict) -> dict:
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
    findings = field_findings(original, replacement, SETTER_COMPARE)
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
    return _comparison_result(findings, effects=SETTER_EFFECTS)


SET_SHADER_FUNCTION = "_GfxSetShader"
SET_SHADER_ENTRY = "0x15ebbb0"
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


def native_set_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetShader` observation."""
    invocation.reg("rdi")
    new_pointer = invocation.reg("rsi")
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=SET_SHADER_MASTER_SIZE)
    header = invocation.region_pair("shader_header", size=SET_SHADER_HEADER_SIZE)
    if (handle.entry_address != invocation.reg("rdi")
            or u64(handle.pre, 0) != handle.entry_address):
        raise ObservationError("the handle is not the RDI master self-pointer")
    if (master.entry_address != handle.entry_address + SET_SHADER_CURRENT_OFFSET
            or not master.same_address):
        raise ObservationError(
            "the master region identity is not the handle's current-shader slot")
    if (header.entry_address != new_pointer or not header.same_address):
        raise ObservationError("the shader header identity is not the RSI argument")
    unexpected = unexpected_changes(master.pre, master.post, SET_SHADER_CHANGED)
    entry_pointer = u64(master.pre, 0x00)
    exit_pointer = u64(master.post, 0x00)
    return {
        "new_shader_nonzero": new_pointer != 0,
        "entry_pointer_role": _shader_pointer_role(
            entry_pointer, entry_pointer, new_pointer, at_entry=True),
        "exit_pointer_role": _shader_pointer_role(
            exit_pointer, entry_pointer, new_pointer, at_entry=False),
        "header_stages": (u32(header.pre, 0x04), u32(header.pre, 0x08)),
        "header_attribute_count": u32(header.pre, 0x18),
        "dirty_128_entry": master.pre[0xB8],
        "dirty_170_entry": master.pre[0x100],
        "dirty_128_exit": master.post[0xB8],
        "dirty_170_exit": master.post[0x100],
        "master_preserved": not unexpected,
        "shader_header_preserved": header.same_bytes,
        "inputs_preserved": (handle.same_bytes and handle.same_address and
                             header.same_bytes and header.same_address),
        "unexpected_changes": unexpected,
    }


def evaluate_set_shader(original: dict, replacement: dict) -> dict:
    findings = field_findings(original, replacement, SHADER_COMPARE)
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
    return _comparison_result(findings)


SET_TEXTURES_FUNCTION = "_GfxSetTextures"
SET_TEXTURES_ENTRY = "0x15ecbf2"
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


def native_set_textures(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetTextures` observation."""
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        invocation.reg(name)
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=SET_TEXTURES_MASTER_SIZE)
    textures = invocation.region_pair("textures", size=16)
    samplers = invocation.region_pair("samplers", size=16)
    texture = invocation.region_pair(
        "texture_header", size=SET_TEXTURES_TEXTURE_HEADER_SIZE)
    sampler = invocation.region_pair(
        "sampler_header", size=SET_TEXTURES_SAMPLER_HEADER_SIZE)
    if (handle.entry_address != invocation.reg("rdi")
            or u64(handle.pre, 0) != handle.entry_address):
        raise ObservationError("the handle is not the RDI master self-pointer")
    if (master.entry_address != handle.entry_address + SET_TEXTURES_MASTER_START
            or not master.same_address):
        raise ObservationError(
            "the master region identity is not the handle's fallback slot")
    if (textures.entry_address != invocation.reg("rdx")
            or not textures.same_address):
        raise ObservationError("the texture array identity is not the RDX argument")
    if (samplers.entry_address != invocation.reg("r9")
            or not samplers.same_address):
        raise ObservationError("the sampler array identity is not the R9 argument")
    texture_pointer = u64(textures.pre, 0)
    sampler_pointer = u64(samplers.pre, 0)
    if (texture_pointer == 0 or texture.entry_address != texture_pointer
            or not texture.same_address):
        raise ObservationError(
            "the texture header identity is not the first texture element")
    if (sampler_pointer == 0 or sampler.entry_address != sampler_pointer
            or not sampler.same_address):
        raise ObservationError(
            "the sampler header identity is not the first sampler element")
    unexpected = changed_offsets(master.pre, master.post)
    fallback = u64(master.pre, 0)
    texture_signature_entry = u32(texture.pre, 0x00)
    texture_signature_exit = u32(texture.post, 0x00)
    sampler_signature = u32(sampler.pre, 0x00)
    handle_preserved = handle.same_bytes and handle.same_address
    arrays_preserved = (
        textures.same_bytes and textures.same_address and
        samplers.same_bytes and samplers.same_address)
    return {
        "count": invocation.reg("rsi") & 0xFFFFFFFF,
        "flags": invocation.reg("rcx") & 0xFFFFFFFF,
        "base_unit": invocation.reg("r8") & 0xFFFFFFFF,
        "texture_array_nonzero": invocation.reg("rdx") != 0,
        "sampler_array_nonzero": invocation.reg("r9") != 0,
        "fallback_texture_nonzero": fallback != 0,
        "texture_name_nonzero": u32(texture.pre, 0x04) != 0,
        "sampler_signature_nonzero": sampler_signature != 0,
        "master_anisotropy_entry": u32(master.pre, 0x10),
        "master_anisotropy_exit": u32(master.post, 0x10),
        "texture_signature_entry": texture_signature_entry,
        "texture_signature_exit": texture_signature_exit,
        "texture_signature_initial_mismatch":
            texture_signature_entry != sampler_signature,
        "texture_signature_changed":
            texture_signature_exit != texture_signature_entry,
        "texture_signature_matches_sampler":
            texture_signature_exit == sampler_signature,
        "master_preserved": not unexpected,
        "texture_header_preserved": texture.pre[4:] == texture.post[4:],
        "sampler_preserved": sampler.same_bytes,
        "handle_preserved": handle_preserved,
        "arrays_preserved": arrays_preserved,
        "inputs_preserved": handle_preserved and arrays_preserved,
        "unexpected_changes": unexpected,
    }


def evaluate_set_textures(original: dict, replacement: dict) -> dict:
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
    findings = field_findings(original, replacement, TEXTURES_COMPARE)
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
        if (state["texture_signature_changed"] !=
                state["texture_signature_initial_mismatch"]):
            findings.append(f"the {label} texture cache signature transition "
                            "does not match the entry signature state")
    return _comparison_result(findings, effects=TEXTURES_EFFECTS)


SET_INDEX_BUFFER_FUNCTION = "_GfxSetIndexBuffer"
SET_INDEX_BUFFER_ENTRY = "0x15ec28e"
SET_INDEX_BUFFER_MASTER_SIZE = 0x198
SET_INDEX_BUFFER_COMPARE = (
    "buffer_count", "buffer_identity_nonzero", "buffer_preserved",
    "master_count", "master_count_matches", "master_other_preserved")


def native_set_index_buffer(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetIndexBuffer` bind/count transition."""
    invocation.reg("rdi")
    invocation.reg("rsi")
    buffer = invocation.region_pair("buffer", size=8)
    if (buffer.entry_address != invocation.reg("rsi")
            or buffer.entry_address == 0 or not buffer.same_address):
        raise ObservationError(
            "the buffer region identity is not the RSI argument")
    master = invocation.region_pair("master", size=SET_INDEX_BUFFER_MASTER_SIZE)
    if (master.entry_address != invocation.reg("rdi")
            or master.entry_address == 0 or not master.same_address):
        raise ObservationError(
            "the master region identity is not the RDI argument")
    count = u32(buffer.pre, 0x00)
    identity = u32(buffer.pre, 0x04)
    return {
        "buffer_count": count,
        "buffer_identity": identity,
        "buffer_identity_nonzero": identity != 0,
        "buffer_preserved": buffer.same_bytes,
        "master_count": u32(master.post, 0x68),
        "master_count_matches": u32(master.post, 0x68) == count,
        "master_other_preserved": not unexpected_changes(
            master.pre, master.post, ((0x68, 4),)),
    }


def evaluate_set_index_buffer(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    findings = field_findings(original, replacement, SET_INDEX_BUFFER_COMPARE)
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    if both_gl and original["buffer_identity"] != replacement["buffer_identity"]:
        findings.append(
            f"buffer_identity differs ({original['buffer_identity']!r} vs "
            f"{replacement['buffer_identity']!r})")
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["buffer_preserved"]:
            findings.append(f"the {label} observation modified the index buffer header")
        if not state["master_count_matches"]:
            findings.append(f"the {label} master count is not the index buffer count")
        if not state["master_other_preserved"]:
            findings.append(f"the {label} observation modified unrelated master state")
    return _comparison_result(findings, excluded=excluded)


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
    "stored_target_nonzero", "stored_target_matches_argument")


def native_set_render_target(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxSetRenderTarget` master transition."""
    invocation.reg("rdi")
    target = invocation.reg("rsi")
    handle = invocation.region_pair("handle", size=8)
    if (handle.entry_address != invocation.reg("rdi")
            or not handle.same_address):
        raise ObservationError("the handle identity is not the RDI argument")
    master_pointer = u64(handle.pre, 0)
    if master_pointer == 0:
        raise ObservationError("the handle did not identify a master object")
    master = invocation.region_pair("master", size=SET_RENDER_TARGET_MASTER_SIZE)
    if (master.entry_address != master_pointer
            or not master.same_address):
        raise ObservationError("the master identity is not the handle's master")
    target_nonzero = target != 0
    target_entry = target_exit = b""
    if target_nonzero:
        target_region = invocation.region_pair(
            "target", size=SET_RENDER_TARGET_TARGET_SIZE)
        if (target_region.entry_address != target
                or not target_region.same_address):
            raise ObservationError("the target identity is not the RSI argument")
        target_entry, target_exit = target_region.pre, target_region.post
    old_viewport_x = u32(master.pre, 0xB4)
    old_viewport_y = u32(master.pre, 0xB8)
    if target_nonzero:
        source_width = u32(target_entry, 0x28)
        source_height = u32(target_entry, 0x2C)
    else:
        source_width = u32(master.pre, 0xA0)
        source_height = u32(master.pre, 0xA4)
    expected = bytearray(master.pre)
    struct.pack_into("<I", expected, 0xAC, source_height)
    struct.pack_into("<I", expected, 0xB0, source_width)
    struct.pack_into("<I", expected, 0xB4, old_viewport_x)
    struct.pack_into("<I", expected, 0xB8, old_viewport_y)
    expected[0xBC:0xC4] = b"\x00" * 8
    struct.pack_into("<Q", expected, 0x78, target)
    stored_height = u32(master.post, 0xAC)
    stored_width = u32(master.post, 0xB0)
    viewport_x = u32(master.post, 0xB4)
    viewport_y = u32(master.post, 0xB8)
    stored_target = u64(master.post, 0x78)
    return {
        "target_nonzero": target_nonzero,
        "target_framebuffer_nonzero": (
            target_nonzero and u32(target_entry, 0x0C) != 0),
        "target_header_preserved": target_entry == target_exit,
        "source_width": source_width,
        "source_height": source_height,
        "stored_width": stored_width,
        "stored_height": stored_height,
        "old_viewport_x": old_viewport_x,
        "old_viewport_y": old_viewport_y,
        "viewport_x": viewport_x,
        "viewport_y": viewport_y,
        "reserved_zero": master.post[0xBC:0xC4] == b"\x00" * 8,
        "handle_preserved": handle.same_bytes,
        "target_preserved": target_entry == target_exit,
        "master_matches_expected": master.post == bytes(expected),
        "width_matches_source": stored_width == source_width,
        "height_matches_source": stored_height == source_height,
        "viewport_x_preserved": viewport_x == old_viewport_x,
        "viewport_y_preserved": viewport_y == old_viewport_y,
        "stored_target_nonzero": stored_target != 0,
        "stored_target_matches_argument": stored_target == target,
    }


def evaluate_set_render_target(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, SET_RENDER_TARGET_COMPARE)
    return _comparison_result(findings)


# --- Draw operations ---------------------------------------------------------

DRAW_FUNCTION = "_GfxDraw"
DRAW_ENTRY = "0x15ea789"
DRAW_INDEXED_FUNCTION = "_GfxDrawIndexed"
DRAW_INDEXED_ENTRY = "0x15eaa77"
DRAW_MASTER_SIZE = 0x171
DRAW_ALLOWED_CHANGES = ((0x128, 1), (0x170, 1))


def draw_fields(secondary_field: str) -> tuple[str, ...]:
    return ("count_arg", secondary_field, "effective_count", "fallback_count",
            "draw_mode", "shader_nonzero", "shader_pointer_preserved",
            "target_nonzero", "cb_slot1_present", "cb_slot1_word_count",
            "vertex_buffer0_present", "vertex_offset0", "vertex_stride0",
            "dirty_cb_entry", "dirty_vb_entry", "dirty_cb_exit",
            "dirty_vb_exit")


def native_draw(invocation: Invocation, *, secondary_register: str,
                fallback_offset: int, secondary_field: str) -> dict:
    """Normalize one admitted draw invocation over the shared CPU state."""
    invocation.reg("rdi")
    invocation.reg("rsi")
    invocation.reg(secondary_register)
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=DRAW_MASTER_SIZE)
    if (handle.entry_address != invocation.reg("rdi")
            or u64(handle.pre, 0) != handle.entry_address):
        raise ObservationError("the handle is not the RDI master self-pointer")
    if (master.entry_address != handle.entry_address
            or not master.same_address):
        raise ObservationError("the master region identity is not the handle's master")
    unexpected = unexpected_changes(master.pre, master.post, DRAW_ALLOWED_CHANGES)
    count_arg = s32(invocation.reg("rsi"))
    secondary = s32(invocation.reg(secondary_register))
    fallback_count = s32(u32(master.pre, fallback_offset))
    shader = u64(master.pre, 0x70)
    target = u64(master.pre, 0x78)
    return {
        "count_arg": count_arg,
        secondary_field: secondary,
        "fallback_count": fallback_count,
        "effective_count": effective_count(fallback_count, count_arg, count_arg),
        "draw_mode": u32(master.pre, 0x08),
        "shader_nonzero": shader != 0,
        "shader_pointer_preserved": master.pre[0x70:0x78] == master.post[0x70:0x78],
        "target_nonzero": target != 0,
        "cb_slot1_present": u64(master.pre, 0xE0) != 0,
        "cb_slot1_word_count": u32(master.pre, 0xD8),
        "vertex_buffer0_present": u64(master.pre, 0x130) != 0,
        "vertex_offset0": u32(master.pre, 0x150),
        "vertex_stride0": u32(master.pre, 0x160),
        "dirty_cb_entry": master.pre[0x128],
        "dirty_vb_entry": master.pre[0x170],
        "dirty_cb_exit": master.post[0x128],
        "dirty_vb_exit": master.post[0x170],
        "master_preserved": not unexpected,
        "handle_preserved": handle.same_bytes and handle.same_address,
        "inputs_preserved": (handle.same_bytes and handle.same_address
                             and master.same_address),
        "unexpected_changes": unexpected,
    }


def evaluate_draw(original: dict, replacement: dict, *, fields: tuple[str, ...],
                  noun: str) -> dict:
    findings = field_findings(original, replacement, fields)
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["shader_nonzero"]:
            findings.append(f"the {label} {noun} has no current shader")
        if not state["shader_pointer_preserved"]:
            findings.append(f"the {label} {noun} modified the current shader pointer")
        if state["dirty_cb_exit"] != 0:
            findings.append(f"the {label} {noun} left the dirty constant-buffer byte set")
        if state["dirty_vb_exit"] != 0:
            findings.append(f"the {label} {noun} left the dirty vertex byte set")
        if not state["master_preserved"]:
            findings.append(f"the {label} {noun} changed unexpected master offsets "
                            f"{[hex(offset) for offset in state['unexpected_changes']]}")
        if not state["inputs_preserved"]:
            findings.append(
                f"the {label} {noun} modified the supplied handle or master identity")
    return _comparison_result(findings)


# --- Buffer creation and uploads ---------------------------------------------

CREATE_VERTEX_BUFFER_FUNCTION = "_GfxCreateVertexBuffer"
CREATE_VERTEX_BUFFER_ENTRY = "0x15ebcb3"
CREATE_VERTEX_BUFFER_HEADER_SIZE = 12
CREATE_VERTEX_BUFFER_EFFECTS = ("vertex-create-header",)
CREATE_VERTEX_BUFFER_COMPARE = (
    "first_argument_nonzero", "data_pointer_nonzero", "argument_size",
    "argument_stride", "usage", "header_stride", "header_count",
    "header_identity_nonzero", "returned_header_nonzero",
    "header_stride_matches_argument", "header_count_matches_argument")


def native_create_vertex_buffer(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxCreateVertexBuffer` header transition."""
    for name in ("rdi", "rsi", "rdx", "rcx", "r8"):
        invocation.reg(name)
    returned = invocation.reg(
        "rax", phase="exit", nonzero=True,
        description="the returned header register was not observed")
    header_address, header_exit = invocation.region(
        "header", phase="exit", size=CREATE_VERTEX_BUFFER_HEADER_SIZE)
    require_address(
        header_address, returned,
        "the exit header identity is not the returned RAX argument")
    argument_size = invocation.reg("rdx") & 0xFFFFFFFF
    argument_stride = invocation.reg("rcx") & 0xFFFFFFFF
    usage = invocation.reg("r8") & 0xFFFFFFFF
    header_stride = u32(header_exit, 0)
    header_count = u32(header_exit, 4)
    header_identity = u32(header_exit, 8)
    return {
        "first_argument_nonzero": invocation.reg("rdi") != 0,
        "data_pointer_nonzero": invocation.reg("rsi") != 0,
        "argument_size": argument_size,
        "argument_stride": argument_stride,
        "usage": usage,
        "header_stride": header_stride,
        "header_count": header_count,
        "header_identity": header_identity,
        "header_identity_nonzero": header_identity != 0,
        "header_exit": header_exit.hex(),
        "returned_header_nonzero": True,
        "header_stride_matches_argument": header_stride == argument_stride,
        "header_count_matches_argument": header_count == argument_size,
    }


def evaluate_create_vertex_buffer(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and not state["header_identity_nonzero"]:
            return _disposition(
                [f"the {label} observation has no allocated GL buffer identity"],
                "unsupported", ())
        invalid = []
        if not state["returned_header_nonzero"]:
            invalid.append(f"the {label} observation returned no header")
        if not state["header_stride_matches_argument"]:
            invalid.append(
                f"the {label} observation wrote a stride that differs from ECX")
        if not state["header_count_matches_argument"]:
            invalid.append(
                f"the {label} observation wrote a count that differs from EDX")
        if invalid:
            if label == "original":
                return _disposition(invalid, "unsupported", ())
            return _comparison_result(
                invalid, effects=CREATE_VERTEX_BUFFER_EFFECTS)
    fields = tuple(field for field in CREATE_VERTEX_BUFFER_COMPARE
                   if both_gl or field != "header_identity_nonzero")
    findings = field_findings(original, replacement, fields)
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
        excluded = (0x08, 0x09, 0x0A, 0x0B)
        left = project_identity_words(
            bytes.fromhex(original["header_exit"]), (8,))
        right = project_identity_words(
            bytes.fromhex(replacement["header_exit"]), (8,))
        if left != right:
            findings.append(
                "header_exit differs outside the backend buffer identity")
    elif original["header_exit"] != replacement["header_exit"]:
        findings.append(
            f"header_exit differs ({original['header_exit']!r} vs "
            f"{replacement['header_exit']!r})")
    return _comparison_result(findings, excluded=excluded,
                              effects=CREATE_VERTEX_BUFFER_EFFECTS)


CREATE_INDEX_BUFFER_FUNCTION = "_GfxCreateIndexBuffer"
CREATE_INDEX_BUFFER_ENTRY = "0x15ec154"
CREATE_INDEX_BUFFER_HEADER_SIZE = 8
CREATE_INDEX_BUFFER_COMPARE = (
    "first_argument_nonzero", "argument_count", "header_count",
    "header_identity_nonzero", "data_pointer_nonzero", "returned_header_nonzero",
    "header_count_matches_argument")


def native_create_index_buffer(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxCreateIndexBuffer` header transition."""
    for name in ("rdi", "rsi", "rdx"):
        invocation.reg(name)
    returned = invocation.reg(
        "rax", phase="exit", nonzero=True,
        description="the returned header register was not observed")
    header_address, header_exit = invocation.region(
        "header", phase="exit", size=CREATE_INDEX_BUFFER_HEADER_SIZE)
    require_address(
        header_address, returned,
        "the exit header identity is not the returned RAX argument")
    argument_count = invocation.reg("rdx") & 0xFFFFFFFF
    header_count = u32(header_exit, 0)
    header_identity = u32(header_exit, 4)
    return {
        "first_argument_nonzero": invocation.reg("rdi") != 0,
        "data_pointer_nonzero": invocation.reg("rsi") != 0,
        "argument_count": argument_count,
        "header_count": header_count,
        "header_identity": header_identity,
        "header_identity_nonzero": header_identity != 0,
        "header_exit": header_exit.hex(),
        "returned_header_nonzero": returned != 0,
        "header_count_matches_argument": header_count == argument_count,
    }


def evaluate_create_index_buffer(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original), ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and not state["header_identity_nonzero"]:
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
    fields = tuple(field for field in CREATE_INDEX_BUFFER_COMPARE
                   if both_gl or field != "header_identity_nonzero")
    findings = field_findings(original, replacement, fields)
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
        excluded = (0x04, 0x05, 0x06, 0x07)
        left = project_identity_words(bytes.fromhex(original["header_exit"]), (4,))
        right = project_identity_words(bytes.fromhex(replacement["header_exit"]), (4,))
        if left != right:
            findings.append(
                "header_exit differs outside the backend buffer identity")
    elif original["header_exit"] != replacement["header_exit"]:
        findings.append(
            f"header_exit differs ({original['header_exit']!r} vs "
            f"{replacement['header_exit']!r})")
    return _comparison_result(findings, excluded=excluded)


def effective_count(fallback_count: int, signed_count_arg: int,
                    unsigned_count_arg: int) -> int:
    return fallback_count if signed_count_arg < 1 else unsigned_count_arg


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


def native_update_vertex_buffer(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxUpdateVertexBuffer` state transition."""
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        invocation.reg(name)
    handle = invocation.region_pair("handle", size=8)
    master = invocation.region_pair("master", size=UPDATE_VERTEX_BUFFER_MASTER_SIZE)
    buffer = invocation.region_pair("buffer", size=UPDATE_VERTEX_BUFFER_HEADER_SIZE)
    if (handle.entry_address != invocation.reg("rdi")
            or not handle.same_address):
        raise ObservationError("the handle identity is not the RDI argument")
    master_pointer = u64(handle.pre, 0)
    if (master_pointer == 0 or master.entry_address != master_pointer
            or not master.same_address):
        raise ObservationError(
            "the master region identity is not the handle's master pointer")
    if (buffer.entry_address != invocation.reg("rsi")
            or not buffer.same_address):
        raise ObservationError("the buffer identity is not the RSI argument")
    count_arg = invocation.reg("rcx") & 0xFFFFFFFF
    signed_count_arg = s32(count_arg)
    offset = invocation.reg("r8") & 0xFFFFFFFF
    mode = invocation.reg("r9") & 0xFFFFFFFF
    stride = u32(buffer.pre, 0)
    fallback_count = u32(buffer.pre, 4)
    header_name = u32(buffer.pre, 8)
    effective = effective_count(fallback_count, signed_count_arg, count_arg)
    byte_count = stride * effective
    unexpected = unexpected_changes(master.pre, master.post, ((0x170, 1),))
    shader_entry = u64(master.pre, 0x70)
    shader_exit = u64(master.post, 0x70)
    master_preserved = not unexpected
    handle_preserved = handle.same_bytes and handle.same_address
    buffer_preserved = buffer.same_bytes and buffer.same_address
    return {
        "count_arg": count_arg,
        "signed_count_arg": signed_count_arg,
        "offset": offset,
        "upload_mode": mode,
        "stride": stride,
        "fallback_count": fallback_count,
        "header_name_nonzero": header_name != 0,
        "effective_count": effective,
        "byte_count": byte_count,
        "data_pointer_nonzero": invocation.reg("rdx") != 0,
        "shader_entry_nonzero": shader_entry != 0,
        "shader_exit_nonzero": shader_exit != 0,
        "shader_preserved": shader_entry == shader_exit,
        "dirty_entry": master.pre[0x170],
        "dirty_exit": master.post[0x170],
        "handle_preserved": handle_preserved,
        "master_preserved": master_preserved,
        "buffer_preserved": buffer_preserved,
        "inputs_preserved": (handle_preserved and buffer_preserved and
                             master_preserved),
        "unexpected_changes": unexpected,
    }


def evaluate_update_vertex_buffer(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, UPDATE_VERTEX_BUFFER_COMPARE)
    for label, state in (("original", original), ("reconstructed", replacement)):
        if state["dirty_exit"] != 1:
            findings.append(
                f"the {label} observation did not set the vertex dirty byte")
        if not state["shader_preserved"]:
            findings.append(
                f"the {label} observation changed the current shader pointer")
    return _comparison_result(findings)


UPDATE_INDEX_BUFFER_FUNCTION = "_GfxUpdateIndexBuffer"
UPDATE_INDEX_BUFFER_ENTRY = "0x15ec23c"
UPDATE_INDEX_BUFFER_HEADER_SIZE = 8
UPDATE_INDEX_BUFFER_COMPARE = (
    "count_arg", "signed_count_arg", "buffer_count", "effective_count",
    "byte_count", "buffer_identity_nonzero", "data_pointer_nonzero",
    "buffer_preserved")


def native_update_index_buffer(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxUpdateIndexBuffer` upload contract."""
    invocation.reg("rdi")
    invocation.reg("rsi")
    invocation.reg("rdx")
    invocation.reg("rcx")
    buffer = invocation.region_pair("buffer", size=UPDATE_INDEX_BUFFER_HEADER_SIZE)
    if (buffer.entry_address != invocation.reg("rsi")
            or not buffer.same_address):
        raise ObservationError("the buffer identity is not the RSI argument")
    count_arg = invocation.reg("rcx") & 0xFFFFFFFF
    signed_count_arg = s32(count_arg)
    buffer_count = u32(buffer.pre, 0)
    buffer_identity = u32(buffer.pre, 4)
    effective = effective_count(buffer_count, signed_count_arg, count_arg)
    return {
        "count_arg": count_arg,
        "signed_count_arg": signed_count_arg,
        "buffer_count": buffer_count,
        "buffer_identity": buffer_identity,
        "buffer_identity_nonzero": buffer_identity != 0,
        "effective_count": effective,
        "byte_count": effective * 2,
        "data_pointer_nonzero": invocation.reg("rdx") != 0,
        "buffer_preserved": buffer.same_bytes,
    }


def evaluate_update_index_buffer(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, UPDATE_INDEX_BUFFER_COMPARE)
    return _comparison_result(findings)


# --- Shader lifecycle --------------------------------------------------------

SHADER_HEADER_SIZE = 0x78
SHADER_PROGRAM_OFFSET = 0x00
SHADER_VERTEX_STAGE_OFFSET = 0x04
SHADER_FRAGMENT_STAGE_OFFSET = 0x08
SHADER_RESERVED_OFFSET = 0x0C
SHADER_ATTRIBUTE_BASE_OFFSET = 0x10
SHADER_ATTRIBUTE_COUNT_OFFSET = 0x18
SHADER_UNIFORM_BASE_OFFSET = 0x1C
SHADER_UNIFORM_COUNT = 6
SHADER_TEXTURE_BASE_OFFSET = 0x34
SHADER_TEXTURE_COUNT = 16
SHADER_VERTEX_SAMPLER_OFFSET = 0x74


def shader_locations(header: bytes) -> tuple[tuple[int, ...], tuple[int, ...], int]:
    uniform = tuple(i32(header, SHADER_UNIFORM_BASE_OFFSET + 4 * index)
                    for index in range(SHADER_UNIFORM_COUNT))
    texture = tuple(i32(header, SHADER_TEXTURE_BASE_OFFSET + 4 * index)
                    for index in range(SHADER_TEXTURE_COUNT))
    return uniform, texture, i32(header, SHADER_VERTEX_SAMPLER_OFFSET)


def location_activity(value: int | tuple[int, ...]):
    if isinstance(value, tuple):
        return tuple(location >= 0 for location in value)
    return value >= 0


LINK_SHADER_FUNCTION = "_GfxLinkShader"
LINK_SHADER_ENTRY = "0x15eb884"
LINK_SHADER_METADATA_SIZE = 0x1C
LINK_SHADER_COMPARE = (
    "first_argument_nonzero", "program_nonzero",
    "vertex_stage_nonzero", "fragment_stage_nonzero",
    "attribute_base_nonzero", "attribute_count", "metadata_preserved",
    "uniform_locations", "texture_locations", "vertex_sampler_location",
    "exit_return_true")


def native_link_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxLinkShader` observation."""
    invocation.reg("rdi")
    shader_arg = invocation.reg("rsi")
    returned = invocation.reg(
        "rax", phase="exit",
        description="the returned register was not observed")
    shader = invocation.region_pair("shader", size=SHADER_HEADER_SIZE)
    if (shader.entry_address != shader_arg or not shader.same_address):
        raise ObservationError("the shader header identity is not the RSI argument")
    mode = invocation.request.get("mode")
    if not isinstance(mode, str):
        mode = "gl" if invocation.request.get("replacement") is None else "gl-live"
    vertex_stage_nonzero = u32(shader.post, SHADER_VERTEX_STAGE_OFFSET) != 0
    fragment_stage_nonzero = u32(shader.post, SHADER_FRAGMENT_STAGE_OFFSET) != 0
    core_preserved = (
        shader.pre[:SHADER_VERTEX_STAGE_OFFSET] ==
        shader.post[:SHADER_VERTEX_STAGE_OFFSET] and
        shader.pre[SHADER_RESERVED_OFFSET:LINK_SHADER_METADATA_SIZE] ==
        shader.post[SHADER_RESERVED_OFFSET:LINK_SHADER_METADATA_SIZE])
    stage_preserved = (
        shader.pre[SHADER_VERTEX_STAGE_OFFSET:SHADER_RESERVED_OFFSET] ==
        shader.post[SHADER_VERTEX_STAGE_OFFSET:SHADER_RESERVED_OFFSET])
    metadata_preserved = core_preserved and (
        stage_preserved if mode in ("gl", "gl-live") else
        vertex_stage_nonzero and fragment_stage_nonzero)
    uniform, texture, vertex_sampler = shader_locations(shader.post)
    return {
        "first_argument_nonzero": invocation.reg("rdi") != 0,
        "program_nonzero": u32(shader.pre, SHADER_PROGRAM_OFFSET) != 0,
        "vertex_stage_nonzero": vertex_stage_nonzero,
        "fragment_stage_nonzero": fragment_stage_nonzero,
        "attribute_base_nonzero": u64(
            shader.pre, SHADER_ATTRIBUTE_BASE_OFFSET) != 0,
        "attribute_count": i32(shader.pre, SHADER_ATTRIBUTE_COUNT_OFFSET),
        "metadata_preserved": metadata_preserved,
        "uniform_locations": uniform,
        "texture_locations": texture,
        "vertex_sampler_location": vertex_sampler,
        "exit_return_true": (returned & 0xFF) != 0,
    }


def evaluate_link_shader(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    location_fields = ("uniform_locations", "texture_locations",
                       "vertex_sampler_location")
    compared = tuple(field for field in LINK_SHADER_COMPARE
                     if both_gl or field not in location_fields)
    findings = field_findings(original, replacement, compared)
    if not both_gl:
        for field in location_fields:
            original_activity = location_activity(original[field])
            replacement_activity = location_activity(replacement[field])
            if original_activity != replacement_activity:
                findings.append(
                    f"{field} activity differs "
                    f"({original_activity!r} vs {replacement_activity!r})")
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["metadata_preserved"]:
            findings.append(f"the {label} observation changed shader metadata")
        if state["attribute_count"] > 0 and not state["attribute_base_nonzero"]:
            findings.append(
                f"the {label} observation has attributes with no base pointer")
    return _comparison_result(findings)


ADD_VERTEX_SHADER_FUNCTION = "_GfxAddVertexShader"
ADD_VERTEX_SHADER_ENTRY = "0x15eafae"
ADD_VERTEX_SHADER_HEADER_SIZE = 12
ADD_VERTEX_SHADER_SLOT = 4
ADD_VERTEX_SHADER_EFFECTS = ("vertex-shader-stage",)


def native_add_vertex_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxAddVertexShader` header stage transition."""
    header_arg = invocation.reg("rsi")
    source_arg = invocation.reg("rdx")
    returned = invocation.reg("rax", phase="exit")
    header = invocation.region_pair(
        "header", size=ADD_VERTEX_SHADER_HEADER_SIZE)
    require_address(header.entry_address, header_arg,
                    "the shader header identity is not the RSI argument")
    require_same_address(header, "the shader header identity changed")
    entry, leaving = header.pre, header.post
    slot = ADD_VERTEX_SHADER_SLOT
    outside = bytes(entry[:slot] + entry[slot + 4:])
    outside_exit = bytes(leaving[:slot] + leaving[slot + 4:])
    returned_byte = returned & 0xFF
    return {
        "source_pointer_nonzero": source_arg != 0,
        "header_initial": entry.hex(),
        "program_entry": u32(entry, 0),
        "program_exit": u32(leaving, 0),
        "program_preserved": entry[0:4] == leaving[0:4],
        "stage_entry": u32(entry, slot),
        "stage_exit": u32(leaving, slot),
        "stage_set_nonzero": u32(leaving, slot) != 0,
        "other_slot_entry": u32(entry, 8),
        "other_slot_exit": u32(leaving, 8),
        "other_slot_preserved": entry[8:12] == leaving[8:12],
        "outside_slot_preserved": outside == outside_exit,
        "returned_byte": returned_byte,
        "returned_true": returned_byte == 1,
        "header_exit": leaving.hex(),
        "returned_nonzero": returned != 0,
    }


def evaluate_add_vertex_shader(original: dict, replacement: dict) -> dict:
    for field in ("program_entry", "stage_entry", "other_slot_entry"):
        if original[field] != replacement[field]:
            return _disposition(
                [f"the initial shader {field} differs"], "incomparable", ())
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["program_preserved"]:
            message = f"the {label} observation changed the program identity"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_VERTEX_SHADER_EFFECTS)
        if not state["other_slot_preserved"]:
            message = f"the {label} observation changed the other stage slot"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_VERTEX_SHADER_EFFECTS)
        if not state["outside_slot_preserved"]:
            message = f"the {label} observation changed unrelated header bytes"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_VERTEX_SHADER_EFFECTS)
        if not state["source_pointer_nonzero"]:
            message = f"the {label} observation has no source pointer"
            return _disposition([message], "unsupported", ())
    if not original["returned_true"] or not original["stage_set_nonzero"]:
        return _disposition(
            ["the original observation did not add a vertex stage"],
            "unsupported", ())
    findings = field_findings(
        original, replacement,
        ("returned_true",) + (("stage_set_nonzero",) if both_gl else ()))
    excluded = ()
    if both_gl:
        if original["stage_exit"] != replacement["stage_exit"]:
            findings.append(
                "stage_exit differs "
                f"({original['stage_exit']!r} vs {replacement['stage_exit']!r})")
        if original["header_exit"] != replacement["header_exit"]:
            findings.append(
                f"header_exit differs ({original['header_exit']!r} vs "
                f"{replacement['header_exit']!r})")
    elif "metal-live" in (original["mode"], replacement["mode"]):
        excluded = (4, 5, 6, 7)
        left = project_identity_words(
            bytes.fromhex(original["header_exit"]), (4,))
        right = project_identity_words(
            bytes.fromhex(replacement["header_exit"]), (4,))
        if left != right:
            findings.append(
                "header_exit differs outside the backend stage identity")
    return _comparison_result(findings, excluded=excluded,
                              effects=ADD_VERTEX_SHADER_EFFECTS)


ADD_PIXEL_SHADER_FUNCTION = "_GfxAddPixelShader"
ADD_PIXEL_SHADER_ENTRY = "0x15eb425"
ADD_PIXEL_SHADER_HEADER_SIZE = 12
ADD_PIXEL_SHADER_SLOT = 8
ADD_PIXEL_SHADER_EFFECTS = ("pixel-shader-stage",)


def native_add_pixel_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxAddPixelShader` header stage transition."""
    header_arg = invocation.reg("rsi")
    source_arg = invocation.reg("rdx")
    returned = invocation.reg("rax", phase="exit")
    header = invocation.region_pair(
        "header", size=ADD_PIXEL_SHADER_HEADER_SIZE)
    require_address(header.entry_address, header_arg,
                    "the shader header identity is not the RSI argument")
    require_same_address(header, "the shader header identity changed")
    entry, leaving = header.pre, header.post
    slot = ADD_PIXEL_SHADER_SLOT
    other = 4
    outside = bytes(entry[:slot] + entry[slot + 4:])
    outside_exit = bytes(leaving[:slot] + leaving[slot + 4:])
    returned_byte = returned & 0xFF
    return {
        "source_pointer_nonzero": source_arg != 0,
        "header_initial": entry.hex(),
        "program_entry": u32(entry, 0),
        "program_exit": u32(leaving, 0),
        "program_preserved": entry[0:4] == leaving[0:4],
        "stage_entry": u32(entry, slot),
        "stage_exit": u32(leaving, slot),
        "stage_set_nonzero": u32(leaving, slot) != 0,
        "other_slot_entry": u32(entry, other),
        "other_slot_exit": u32(leaving, other),
        "other_slot_preserved": entry[other:other + 4] ==
                                leaving[other:other + 4],
        "outside_slot_preserved": outside == outside_exit,
        "returned_byte": returned_byte,
        "returned_true": returned_byte == 1,
        "header_exit": leaving.hex(),
        "returned_nonzero": returned != 0,
    }


def evaluate_add_pixel_shader(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    if both_gl:
        for field in ("program_entry", "stage_entry", "other_slot_entry"):
            if original[field] != replacement[field]:
                return _disposition(
                    [f"the initial shader {field} differs"], "incomparable", ())
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["program_preserved"]:
            message = f"the {label} observation changed the program identity"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_PIXEL_SHADER_EFFECTS)
        if not state["other_slot_preserved"]:
            message = f"the {label} observation changed the other stage slot"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_PIXEL_SHADER_EFFECTS)
        if not state["outside_slot_preserved"]:
            message = f"the {label} observation changed unrelated header bytes"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ADD_PIXEL_SHADER_EFFECTS)
        if not state["source_pointer_nonzero"]:
            message = f"the {label} observation has no source pointer"
            return _disposition([message], "unsupported", ())
    if not original["returned_true"] or not original["stage_set_nonzero"]:
        return _disposition(
            ["the original observation did not add a pixel stage"],
            "unsupported", ())
    findings = field_findings(
        original, replacement,
        ("returned_true",) + (("stage_set_nonzero",) if both_gl else ()))
    excluded = ()
    if both_gl:
        if original["stage_exit"] != replacement["stage_exit"]:
            findings.append(
                "stage_exit differs "
                f"({original['stage_exit']!r} vs {replacement['stage_exit']!r})")
        if original["header_exit"] != replacement["header_exit"]:
            findings.append(
                f"header_exit differs ({original['header_exit']!r} vs "
                f"{replacement['header_exit']!r})")
    elif "metal-live" in (original["mode"], replacement["mode"]):
        # Program and stage words are backend-local identities; Metal keeps its
        # stage in the backend record rather than the GL header slots. Preserve
        # within-observation slot checks above, but do not compare cross-mode
        # header identity bytes.
        excluded = tuple(range(ADD_PIXEL_SHADER_HEADER_SIZE))
    return _comparison_result(findings, excluded=excluded,
                              effects=ADD_PIXEL_SHADER_EFFECTS)


CREATE_SHADER_FUNCTION = "_GfxCreateShader"
CREATE_SHADER_ENTRY = "0x15eae97"
CREATE_SHADER_HEADER_SIZE = 0x0C
CREATE_SHADER_EFFECTS = ("shader-create-header",)
CREATE_SHADER_COMPARE = (
    "first_argument_nonzero", "program_identity_nonzero", "stage_flags",
    "stage_flags_zero")


def native_create_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxCreateShader` initial header transition."""
    first_argument = invocation.reg("rdi")
    returned = invocation.reg(
        "rax", phase="exit", nonzero=True,
        description="the returned shader header register was not observed")
    object_address, object_exit = invocation.region(
        "object", phase="exit", size=CREATE_SHADER_HEADER_SIZE)
    require_address(
        object_address, returned,
        "the exit shader header identity is not the returned RAX argument")
    program = u32(object_exit, 0)
    flags = object_exit[4:12]
    return {
        "first_argument_nonzero": first_argument != 0,
        "program_identity": program,
        "program_identity_nonzero": program != 0,
        "stage_flags": flags.hex(),
        "stage_flags_zero": flags == bytes(8),
        "header_exit": object_exit.hex(),
        "returned_nonzero": True,
    }


def evaluate_create_shader(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and not state["program_identity_nonzero"]:
            return _disposition(
                [f"the {label} observation has no allocated GL program identity"],
                "unsupported", ())
        if not state["stage_flags_zero"]:
            message = f"the {label} observation did not clear the stage flags"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=CREATE_SHADER_EFFECTS)
    fields = tuple(field for field in CREATE_SHADER_COMPARE
                   if both_gl or field != "program_identity_nonzero")
    findings = field_findings(original, replacement, fields)
    excluded = ()
    if both_gl:
        if original["program_identity"] != replacement["program_identity"]:
            findings.append(
                "program_identity differs "
                f"({original['program_identity']!r} vs "
                f"{replacement['program_identity']!r})")
        if original["header_exit"] != replacement["header_exit"]:
            findings.append(
                f"header_exit differs ({original['header_exit']!r} vs "
                f"{replacement['header_exit']!r})")
    elif "metal-live" in (original["mode"], replacement["mode"]):
        excluded = (0x00, 0x01, 0x02, 0x03)
        left = project_identity_words(
            bytes.fromhex(original["header_exit"]), (0,))
        right = project_identity_words(
            bytes.fromhex(replacement["header_exit"]), (0,))
        if left != right:
            findings.append(
                "header_exit differs outside the backend program identity")
    return _comparison_result(findings, excluded=excluded,
                              effects=CREATE_SHADER_EFFECTS)


DESTROY_SHADER_FUNCTION = "_GfxDestroyShader"
DESTROY_SHADER_ENTRY = "0x15ebb1c"
DESTROY_SHADER_HEADER_SIZE = SHADER_HEADER_SIZE
DESTROY_SHADER_COMPARE = (
    "program_nonzero", "vertex_stage_nonzero", "fragment_stage_nonzero",
    "reserved_word", "attribute_count", "attribute_base_nonzero",
    "uniform_active", "sampler_active", "vertex_sampler_active")


def native_destroy_shader(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxDestroyShader` pre-release header contract."""
    header_arg = invocation.reg("rdi")
    header = invocation.region_pair("header", size=DESTROY_SHADER_HEADER_SIZE)
    if (header.entry_address != header_arg or not header.same_address):
        raise ObservationError("the header identity is not the RDI argument")
    header_entry = header.pre
    uniform, texture, vertex_sampler = shader_locations(header_entry)
    attribute_base = u64(header_entry, SHADER_ATTRIBUTE_BASE_OFFSET)
    attribute_count = u32(header_entry, SHADER_ATTRIBUTE_COUNT_OFFSET)
    return {
        "program_nonzero": u32(header_entry, SHADER_PROGRAM_OFFSET) != 0,
        "vertex_stage_nonzero": u32(
            header_entry, SHADER_VERTEX_STAGE_OFFSET) != 0,
        "fragment_stage_nonzero": u32(
            header_entry, SHADER_FRAGMENT_STAGE_OFFSET) != 0,
        "reserved_word": u32(header_entry, SHADER_RESERVED_OFFSET),
        "attribute_count": attribute_count,
        "attribute_base_nonzero": attribute_base != 0,
        "attribute_base_consistent": (attribute_count == 0 or
                                      attribute_base != 0),
        "uniform_active": tuple(location >= 0 for location in uniform),
        "sampler_active": tuple(location >= 0 for location in texture),
        "vertex_sampler_active": vertex_sampler >= 0,
    }


def evaluate_destroy_shader(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, DESTROY_SHADER_COMPARE)
    return _comparison_result(findings)


DESTROY_VERTEX_BUFFER_FUNCTION = "_GfxDestroyVertexBuffer"
DESTROY_VERTEX_BUFFER_EFFECTS = ("vertex-buffer-release",)


def native_destroy_vertex_buffer(invocation: Invocation) -> dict:
    witness = invocation.observation.get("vertex_buffer_lifetime")
    if not isinstance(witness, dict):
        raise ObservationError("direct vertex-buffer lifetime observations are missing")
    header = _payload(witness, "header")
    if len(header) != 12:
        raise ObservationError("the vertex buffer header has the wrong extent")
    header_arg = invocation.reg("rdi", nonzero=True)
    require_address(integer(witness.get("header_address")), header_arg,
                    "the vertex buffer header identity is not RDI")
    frees = witness.get("free_returns")
    if not isinstance(frees, list) or len(frees) > 2:
        raise ObservationError("the matching allocator free could not be observed")
    for event in frees:
        if (not isinstance(event, dict) or integer(event.get("header")) != header_arg
                or integer(event.get("thread")) != invocation.observation.get("thread_id")
                or not integer(event.get("pc"))
                or not 0 < integer(event.get("rsp")) <= integer(invocation.observation.get("exit_rsp"))):
            raise ObservationError("the allocator return does not match the header and invocation")
    before, after = witness.get("before"), witness.get("after")
    if (type(before) is not int or type(after) is not int
            or not 1 < before < 2**64 or not 1 < after < 2**64
            or before >> 1 != after >> 1):
        raise ObservationError("backend slot liveness was not observed on both sides in one context")
    return {"header": header, "frees": len(frees), "was_live": bool(before & 1),
            "still_live": bool(after & 1)}


def evaluate_destroy_vertex_buffer(original: dict, replacement: dict) -> dict:
    findings = []
    for label, state in (("reference", original), ("candidate", replacement)):
        if not state["was_live"]:
            return _disposition([f"the {label} buffer was not live at entry"], "incomparable")
        if state["frees"] != 1:
            findings.append(f"the {label} did not complete exactly one free of the input header")
        if state["still_live"]:
            findings.append(f"the {label} backend buffer remained live")
        if findings and state["mode"] == "gl":
            return _disposition(findings, "unsupported")
    excluded = (8, 9, 10, 11)
    if consequential_bytes(original["header"], excluded) != consequential_bytes(
            replacement["header"], excluded):
        findings.append("the entry vertex buffer headers differ")
    return _comparison_result(findings, excluded=excluded, effects=DESTROY_VERTEX_BUFFER_EFFECTS)


ON_RESET_MASTER_CONTEXT_FUNCTION = "_GfxOnResetMasterContext"
ON_RESET_MASTER_CONTEXT_ENTRY = "0x15ea49b"
ON_RESET_MASTER_EXTENT = 0x198
ON_RESET_MASTER_EFFECTS = ("master-context-reset",)


def native_on_reset_master_context(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxOnResetMasterContext` master transition."""
    master_arg = invocation.reg("rdi", nonzero=True)
    master = invocation.region_pair("master", size=ON_RESET_MASTER_EXTENT)
    require_address(master.entry_address, master_arg,
                    "the reset master identity is not RDI")
    require_same_address(master, "the reset master identity changed")
    entry, leaving = master.pre, master.post
    slots = tuple(u64(entry, offset)
                  for offset in (0x80, 0x88, 0x90))
    slots_exit = tuple(u64(leaving, offset)
                       for offset in (0x80, 0x88, 0x90))
    other_entry = (entry[:0x0c] + entry[0x64:0x80] + entry[0x94:])
    other_exit = (leaving[:0x0c] + leaving[0x64:0x80] + leaving[0x94:])
    return {
        "state_pointers_nonzero": all(slots),
        "state_pointers_preserved": slots == slots_exit,
        "other_master_preserved": other_entry == other_exit,
        "blend_snapshot_entry": entry[0x0c:0x30].hex(),
        "blend_snapshot": leaving[0x0c:0x30].hex(),
        "depth_snapshot_entry": entry[0x30:0x54].hex(),
        "depth_snapshot": leaving[0x30:0x54].hex(),
        "raster_snapshot_entry": entry[0x54:0x64].hex(),
        "raster_snapshot": leaving[0x54:0x64].hex(),
    }


def evaluate_on_reset_master_context(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original),
                         ("reconstructed", replacement)):
        if not state["state_pointers_nonzero"]:
            message = f"the {label} default state slots are not all non-null"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ON_RESET_MASTER_EFFECTS)
        if not state["state_pointers_preserved"]:
            message = f"the {label} observation changed a default state slot"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ON_RESET_MASTER_EFFECTS)
        if not state["other_master_preserved"]:
            message = f"the {label} observation changed unrelated master bytes"
            if label == "original":
                return _disposition([message], "unsupported", ())
            return _comparison_result(
                [message], effects=ON_RESET_MASTER_EFFECTS)
    findings = field_findings(
        original, replacement,
        ("blend_snapshot", "depth_snapshot", "raster_snapshot"))
    return _comparison_result(findings, effects=ON_RESET_MASTER_EFFECTS)


# --- Texture lifecycle -------------------------------------------------------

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


def native_initialize_texture(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxInitializeTexture` header transition."""
    count = invocation.reg(
        "r8", description="the count register R8 was not observed") & 0xFFFFFFFF
    header = invocation.region_pair("header", size=INITIALIZE_TEXTURE_HEADER_SIZE)
    description = invocation.region_pair(
        "description", size=INITIALIZE_TEXTURE_DESCRIPTION_SIZE)
    images_observed = (invocation.has_region("images", phase="entry") and
                       invocation.has_region("images", phase="exit"))
    if images_observed:
        if count == 0 or count > 256:
            raise ObservationError(
                "the image array count is outside the observed extent")
        image_region_size = count * INITIALIZE_TEXTURE_IMAGE_SIZE
        image_region_name = "images"
    else:
        image_region_size = INITIALIZE_TEXTURE_IMAGE_SIZE
        image_region_name = "image0"
    image = invocation.region_pair(image_region_name, size=image_region_size)
    if header.entry_address != invocation.reg("rsi") or not header.same_address:
        raise ObservationError("the header identity is not the RSI argument")
    if (description.entry_address != invocation.reg("rdx")
            or not description.same_address):
        raise ObservationError("the description identity is not the RDX argument")
    if image.entry_address != invocation.reg("rcx") or not image.same_address:
        raise ObservationError("the image identity is not the RCX argument")
    image_records = []
    image_data_nonzero_each = True
    for index in range(count if images_observed else 1):
        record = image.pre[index * INITIALIZE_TEXTURE_IMAGE_SIZE:
                           (index + 1) * INITIALIZE_TEXTURE_IMAGE_SIZE]
        data_pointer = u64(record, 0x18)
        image_records.append(
            record[:0x18].hex() + ":" + ("1" if data_pointer != 0 else "0"))
        if data_pointer == 0:
            image_data_nonzero_each = False
    input_width = u32(description.pre, 0)
    input_height = u32(description.pre, 4)
    input_third = u32(description.pre, 8)
    input_format = u32(description.pre, 0xC)
    input_cube = u32(description.pre, 0x10)
    header_cube = header.post[0x18]
    header_width = u32(header.post, 0x28)
    header_height = u32(header.post, 0x2C)
    header_format = u32(header.post, 0x30)
    clone_width = u32(header.post, 0x38)
    clone_height = u32(header.post, 0x3C)
    clone_third = u32(header.post, 0x40)
    return {
        "count": count,
        "header_entry": header.pre.hex(),
        "header_exit": header.post.hex(),
        "description": description.pre.hex(),
        "image_fields": image.pre[:0x18].hex(),
        "image_records": image_records,
        "image_data_nonzero": u64(image.pre, 0x18) != 0,
        "image_data_nonzero_each": image_data_nonzero_each,
        "images_complete": images_observed or count == 1,
        "header_preserved": not unexpected_changes(
            header.pre, header.post, INITIALIZE_TEXTURE_WRITTEN),
        "description_preserved": description.same_bytes,
        "image_preserved": image.same_bytes,
        "padding_zero": header.post[0x19] == 0 and header.post[0x1A] == 0,
        "description_header_consistent": (
            header_cube == (1 if input_cube == 1 else 0) and
            header_width == input_width and header_height == input_height and
            header_format == input_format and clone_width == input_width and
            clone_height == input_height and clone_third == input_third),
        "texture_name_nonzero": u32(header.post, 0x04) != 0,
        "cube": header_cube,
        "internal_format": u32(header.post, 0x1C),
        "pixel_format": u32(header.post, 0x20),
        "pixel_type": u32(header.post, 0x24),
        "header_width": header_width,
        "header_height": header_height,
        "header_format": header_format,
        "header_bpp": u32(header.post, 0x34),
        "clone_width": clone_width,
        "clone_height": clone_height,
        "clone_third": clone_third,
        "input_width": input_width,
        "input_height": input_height,
        "input_third": input_third,
        "input_format": input_format,
        "input_cube": input_cube,
    }


def evaluate_initialize_texture(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
        if state["count"] == 0:
            return _disposition(
                [f"the {label} observation has no texture images"],
                "unsupported", ())
        if not state["images_complete"]:
            return _disposition(
                [f"the {label} observation does not cover every declared image "
                 "record"], "unsupported", ())
    findings = field_findings(original, replacement, INITIALIZE_TEXTURE_COMPARE)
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
        left = project_identity_words(bytes.fromhex(original["header_exit"]), (4,))
        right = project_identity_words(bytes.fromhex(replacement["header_exit"]), (4,))
        if left != right:
            findings.append("header_exit differs outside the backend texture "
                            "identity")
    elif original["header_exit"] != replacement["header_exit"]:
        findings.append(f"header_exit differs ({original['header_exit']!r} vs "
                        f"{replacement['header_exit']!r})")
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    return _comparison_result(findings, excluded=excluded)


UPDATE_TEXTURE_FUNCTION = "_GfxUpdateTexture"
UPDATE_TEXTURE_ENTRY = "0x15ec66f"
UPDATE_TEXTURE_HEADER_SIZE = 0x28
UPDATE_TEXTURE_COMPARE = (
    "data_nonzero", "width", "height", "texture_name_nonzero",
    "header_fields", "header_preserved")


def native_update_texture(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxUpdateTexture` full-level upload."""
    invocation.reg("rsi")
    invocation.reg("rdx")
    invocation.reg("rcx")
    header_arg = invocation.reg("r9")
    header = invocation.region_pair("header", size=UPDATE_TEXTURE_HEADER_SIZE)
    if header.entry_address != header_arg or header.entry_address == 0 or \
            not header.same_address:
        raise ObservationError(
            "the header region identity is not the R9 argument")
    width = s32(invocation.reg("rdx"))
    height = s32(invocation.reg("rcx"))
    texture_name = u32(header.pre, 0x04)
    return {
        "data_nonzero": invocation.reg("rsi") != 0,
        "width": width,
        "height": height,
        "texture_name": texture_name,
        "texture_name_nonzero": texture_name != 0,
        "header_fields": header.pre[0x18:0x28].hex(),
        "header_preserved": header.same_bytes,
    }


def evaluate_update_texture(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    findings = field_findings(original, replacement, UPDATE_TEXTURE_COMPARE)
    if both_gl and original["texture_name"] != replacement["texture_name"]:
        findings.append(
            f"texture_name differs ({original['texture_name']!r} vs "
            f"{replacement['texture_name']!r})")
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["header_preserved"]:
            findings.append(f"the {label} observation modified the texture header")
        if not state["texture_name_nonzero"]:
            findings.append(f"the {label} texture header has no bound name")
    return _comparison_result(findings, excluded=excluded)


CLEAR_TEXTURE_FUNCTION = "_GfxClearTexture"
CLEAR_TEXTURE_ENTRY = "0x15ec836"
CLEAR_TEXTURE_HEADER_SIZE = 0x1C


def native_clear_texture(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxClearTexture` header cleanup transition."""
    header_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI header pointer was not observed")
    header = invocation.region_pair("header", size=CLEAR_TEXTURE_HEADER_SIZE)
    if header.entry_address != header_arg or not header.same_address:
        raise ObservationError(
            "the header region identity is not the RDI argument")
    entry_bytes, exit_bytes = header.pre, header.post
    flags = entry_bytes[0x19:0x1C]
    problems = []
    for offset in list(range(0, 4)) + [0x18]:
        if entry_bytes[offset] != exit_bytes[offset]:
            problems.append(offset)
    if u32(exit_bytes, 0x04) != 0:
        problems.append(0x04)
    if u32(exit_bytes, 0x0C) != 0:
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
            if u32(exit_bytes, slot_offset) != 0:
                problems.append(slot_offset)
            if exit_bytes[flag_offset] != 0:
                problems.append(flag_offset)
    return {
        "entry_header": entry_bytes.hex(),
        "exit_header": exit_bytes.hex(),
        "entry_identity": u32(entry_bytes, 0x04),
        "entry_flags": flags.hex(),
        "exit_identity_zero": u32(exit_bytes, 0x04) == 0,
        "exit_flags_zero": exit_bytes[0x19:0x1C] == b"\0\0\0",
        "transformation_valid": not problems,
        "unexpected_changes": problems,
        "changed_offsets": changed_offsets(entry_bytes, exit_bytes),
    }


def evaluate_clear_texture(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original), ("reconstructed", replacement)):
        if state["mode"] in ("gl", "gl-live") and state["entry_identity"] == 0:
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
    excluded = ()
    left = bytes.fromhex(original["entry_header"])
    right = bytes.fromhex(replacement["entry_header"])
    if not both_gl:
        excluded = tuple(range(0x04, 0x18))
        identity_offsets = tuple(range(0x04, 0x18, 4))
        left = project_identity_words(left, identity_offsets, presence=True)
        right = project_identity_words(right, identity_offsets, presence=True)
    if left != right:
        findings.append(
            f"entry_header differs ({original['entry_header']!r} vs "
            f"{replacement['entry_header']!r})")
    return _comparison_result(findings, excluded=excluded)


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


def native_create_render_target_texture(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxCreateRenderTargetTexture` header transition."""
    for name in ("rdi", "rsi", "rdx", "rcx", "r8", "r9"):
        invocation.reg(name)
    returned = invocation.reg(
        "rax", phase="exit", nonzero=True,
        description="the returned header register was not observed")
    header_address, header_exit = invocation.region(
        "header", phase="exit", size=CREATE_RENDER_TARGET_TEXTURE_HEADER_SIZE)
    require_address(
        header_address, returned,
        "the exit header identity is not the returned RAX argument")
    master = invocation.region_pair(
        "master", size=CREATE_RENDER_TARGET_TEXTURE_MASTER_SIZE)
    if (master.entry_address != invocation.reg("rdi")
            or not master.same_address):
        raise ObservationError("the master identity is not the RDI argument")
    input_width = invocation.reg("rsi") & 0xFFFFFFFF
    input_height = invocation.reg("rdx") & 0xFFFFFFFF
    input_format = invocation.reg("rcx") & 0xFFFFFFFF
    input_depth_flag = invocation.reg("r8") & 0xFFFFFFFF
    input_samples = invocation.reg("r9") & 0xFFFFFFFF
    texture_name = u32(header_exit, 0x04)
    framebuffer = u32(header_exit, 0x08)
    alias_framebuffer = u32(header_exit, 0x0C)
    depth_renderbuffer = u32(header_exit, 0x10)
    color_renderbuffer = u32(header_exit, 0x14)
    width = u32(header_exit, 0x28)
    height = u32(header_exit, 0x2C)
    format = u32(header_exit, 0x30)
    bytes_per_pixel = u32(header_exit, 0x34)
    mip_count = u32(header_exit, 0x40)
    master_multisample = master.pre[0x192] != 0
    expected_multisample = input_samples >= 2 and master_multisample
    written = b"".join(
        header_exit[offset:offset + size]
        for offset, size in CREATE_RENDER_TARGET_TEXTURE_WRITTEN)
    return {
        "input_width": input_width,
        "input_height": input_height,
        "input_format": input_format,
        "input_depth_flag": input_depth_flag,
        "input_samples": input_samples,
        "returned_header": True,
        "header_written": written.hex(),
        "master_preserved": master.same_bytes,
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


def evaluate_create_render_target_texture(original: dict,
                                          replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(
        original, replacement, CREATE_RENDER_TARGET_TEXTURE_COMPARE)
    excluded = () if both_gl else tuple(range(0x04, 0x18))
    if both_gl and original["header_written"] != replacement["header_written"]:
        findings.append(
            "header_written differs "
            f"({original['header_written']!r} vs "
            f"{replacement['header_written']!r})")
    return _comparison_result(findings, excluded=excluded)


# --- Scene boundaries and rendering effects ---------------------------------

BEGIN_SCENE_FUNCTION = "_GfxBeginScene"
BEGIN_SCENE_ENTRY = "0x15ea6df"
BEGIN_SCENE_MASTER_SIZE = 0x198
BEGIN_SCENE_COMPARE = (
    "master_self_preserved", "shader_entry_nonzero", "shader_exit_zero",
    "blend_shadow_entry", "blend_shadow_exit", "other_preserved")


def native_begin_scene(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxBeginScene` master transition."""
    master_arg = invocation.reg(
        "rdi", nonzero=True,
        description="the RDI master pointer was not observed")
    master = invocation.region_pair("master", size=BEGIN_SCENE_MASTER_SIZE)
    if (master.entry_address != master_arg or not master.same_address):
        raise ObservationError("the master region identity is not the RDI argument")
    allowed = ((0x0C, 0x24), (0x70, 8))
    unexpected = unexpected_changes(master.pre, master.post, allowed)
    shader_entry = u64(master.pre, 0x70)
    shader_exit = u64(master.post, 0x70)
    self_entry = u64(master.pre, 0)
    self_exit = u64(master.post, 0)
    return {
        "shader_entry_nonzero": shader_entry != 0,
        "shader_exit_zero": shader_exit == 0,
        "blend_shadow_entry": master.pre[0x0C:0x30].hex(),
        "blend_shadow_exit": master.post[0x0C:0x30].hex(),
        "master_self_preserved": (
            self_entry == master.entry_address and
            self_exit == master.entry_address),
        "other_preserved": not unexpected,
        "unexpected_changes": unexpected,
    }


def evaluate_begin_scene(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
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
    findings = field_findings(original, replacement, BEGIN_SCENE_COMPARE)
    return _comparison_result(findings)


PRESENT_FUNCTION = "_GfxPresent"
PRESENT_ENTRY = "0x15ea6cb"
PRESENT_MASTER_SIZE = 0x198
PRESENT_WINDOW_OFFSET = 0x178
PRESENT_COMPARE = ("argument_is_master", "self_pointer_matches",
                   "window_nonzero", "master_preserved", "exit_return")


def native_present(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxPresent` observation."""
    master_argument = invocation.reg(
        "rdi", description="the declared ABI registers were not observed")
    returned = invocation.reg(
        "rax", phase="exit",
        description="the declared ABI registers were not observed")
    master = invocation.region_pair("master", size=PRESENT_MASTER_SIZE)
    require_same_address(master, "the master identity changed between entry and exit")
    return {
        "argument_is_master": master.entry_address == master_argument,
        "self_pointer_matches": u64(master.pre, 0) == master.entry_address,
        "window_nonzero": u64(master.pre, PRESENT_WINDOW_OFFSET) != 0,
        "master_preserved": master.same_bytes,
        "exit_return": returned,
    }


def evaluate_present(original: dict, replacement: dict) -> dict:
    findings = field_findings(original, replacement, PRESENT_COMPARE)
    return _comparison_result(findings)


CLEAR_FUNCTION = "_GfxClear"
CLEAR_ENTRY = "0x15ea552"
CLEAR_MASTER_SIZE = 0x130
CLEAR_COMPARE = (
    "flags", "color_pointer_nonzero", "color_entry", "color_preserved",
    "scissor_box", "scissor_flag", "color_mask", "depth_write_flag",
    "stencil_mask", "target_bound", "viewport_width", "viewport_height",
    "window_width", "window_height", "master_preserved")


def native_clear(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxClear` master-state transition."""
    invocation.reg("rsi")
    invocation.reg("rdx")
    invocation.reg("rdi", nonzero=True,
                   description="the RDI handle pointer was not observed")
    master = invocation.region_pair("master", size=CLEAR_MASTER_SIZE)
    if master.entry_address == 0:
        raise ObservationError("the master region identity changed")
    require_same_address(master, "the master region identity changed")
    flags = invocation.reg("rsi") & 0xFFFFFFFF
    color_pointer = invocation.reg("rdx")
    color_entry = b""
    color_preserved = True
    if invocation.has_region("color", phase="entry"):
        color = invocation.region_pair("color", size=16)
        if (color_pointer == 0 or color.entry_address != color_pointer
                or not color.same_address):
            raise ObservationError(
                "the colour region identity is not the RDX argument")
        color_entry = color.pre
        color_preserved = color.same_bytes
    elif color_pointer != 0:
        raise ObservationError(
            "the clear colour argument was non-null but no color region was captured")
    scissor_box = [
        i32(master.pre, 0xBC),
        i32(master.pre, 0xC0),
        i32(master.pre, 0xB0),
        i32(master.pre, 0xAC),
    ]
    return {
        "flags": flags,
        "color_pointer_nonzero": color_pointer != 0,
        "color_entry": color_entry.hex(),
        "color_preserved": color_preserved,
        "scissor_box": scissor_box,
        "scissor_flag": master.pre[0x60],
        "color_mask": master.pre[0x2C:0x30].hex(),
        "depth_write_flag": master.pre[0x31],
        "stencil_mask": u32(master.pre, 0x40),
        "target_bound": u64(master.pre, 0x78) != 0,
        "viewport_width": u32(master.pre, 0xB0),
        "viewport_height": u32(master.pre, 0xAC),
        "window_width": u32(master.pre, 0xA0),
        "window_height": u32(master.pre, 0xA4),
        "master_preserved": master.same_bytes,
    }


def evaluate_clear(original: dict, replacement: dict) -> dict:
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["master_preserved"]:
            return _disposition(
                [f"the {label} observation changed the master object"],
                "divergent", ())
        if not state["color_preserved"]:
            return _disposition(
                [f"the {label} observation changed caller colour memory"],
                "divergent", ())
    findings = field_findings(original, replacement, CLEAR_COMPARE)
    return _comparison_result(findings)


RESOLVE_FUNCTION = "_GfxResolve"
RESOLVE_ENTRY = "0x15ece13"
RESOLVE_HEADER_SIZE = 0x30
RESOLVE_MASTER_SIZE = 0x198
RESOLVE_MASTER_CAPS10_OFFSET = 0x192
RESOLVE_MASTER_DRAW_TARGET_OFFSET = 0x78
RESOLVE_EFFECTS = (
    "resolve-arguments",
    "resolve-header-preservation",
    "resolve-master-capability-and-source",
)
RESOLVE_COMPARE = (
    "handle_nonzero", "rsi_address_nonzero", "texture_name",
    "texture_framebuffer_nonzero", "render_framebuffer_nonzero",
    "depth_renderbuffer_present", "color_renderbuffer_present",
    "framebuffer_flag", "depth_flag", "multisample_flag",
    "master_observed", "master_preserved", "master_caps10",
    "bound_target_null", "width", "height", "header_preserved")


def native_resolve(invocation: Invocation) -> dict:
    """Normalize one admitted `_GfxResolve` state and copy transition.

    The texture-header contract covers the bind/copy arguments and header
    preservation. The master observation covers the MSAA/blit capability byte
    (caps[10] at +0x192), master preservation, and whether the bound draw target
    is null (the default drawable source). Destination framebuffer/renderbuffer
    identities are compared as presence and flags; raw GL/backend names are
    run- or mode-local.
    """
    invocation.reg("rdi")
    texture_arg = invocation.reg("rsi")
    header = invocation.region_pair("texture", size=RESOLVE_HEADER_SIZE)
    if (header.entry_address != texture_arg or header.entry_address == 0
            or not header.same_address):
        raise ObservationError(
            "the texture region identity is not the RSI argument")
    master = invocation.region_pair("master", size=RESOLVE_MASTER_SIZE)
    if master.entry_address == 0 or not master.same_address:
        raise ObservationError(
            "the master region identity changed between entry and exit")
    bound_target = u64(master.pre, RESOLVE_MASTER_DRAW_TARGET_OFFSET)
    return {
        "handle_nonzero": invocation.reg("rdi") != 0,
        "rsi_address_nonzero": texture_arg != 0,
        "texture_name": u32(header.pre, 0x04),
        "texture_framebuffer_nonzero": u32(header.pre, 0x08) != 0,
        "render_framebuffer_nonzero": u32(header.pre, 0x0C) != 0,
        "depth_renderbuffer_present": u32(header.pre, 0x10) != 0,
        "color_renderbuffer_present": u32(header.pre, 0x14) != 0,
        "framebuffer_flag": header.pre[0x19],
        "depth_flag": header.pre[0x1A],
        "multisample_flag": header.pre[0x1B],
        "master_observed": True,
        "master_preserved": master.same_bytes,
        "master_caps10": master.pre[RESOLVE_MASTER_CAPS10_OFFSET],
        "bound_target_null": bound_target == 0,
        "width": u32(header.pre, 0x28),
        "height": u32(header.pre, 0x2C),
        "header_preserved": header.same_bytes,
    }


def evaluate_resolve(original: dict, replacement: dict) -> dict:
    both_gl = (original["mode"] in ("gl", "gl-live") and
               replacement["mode"] in ("gl", "gl-live"))
    findings = field_findings(
        original, replacement,
        tuple(field for field in RESOLVE_COMPARE if field != "texture_name"))
    if both_gl and original["texture_name"] != replacement["texture_name"]:
        findings.append(
            f"texture_name differs ({original['texture_name']!r} vs "
            f"{replacement['texture_name']!r})")
    if original["width"] == 0 or original["height"] == 0:
        findings.append("the resolve extents are empty")
    for label, state in (("original", original), ("reconstructed", replacement)):
        if not state["handle_nonzero"]:
            findings.append(f"the {label} observation has a null handle")
        if not state["header_preserved"]:
            findings.append(f"the {label} observation modified the texture header")
        if not state["master_observed"]:
            findings.append(f"the {label} observation did not observe the master")
        if not state["master_preserved"]:
            findings.append(f"the {label} observation modified the master")
        if not state["bound_target_null"]:
            findings.append(
                f"the {label} observation has a bound render target instead of the default drawable source")
        if state["master_caps10"] != 1:
            findings.append(
                f"the {label} observation has master caps[10]={state['master_caps10']} instead of 1")
        if not (state["texture_framebuffer_nonzero"] and
                state["render_framebuffer_nonzero"]):
            findings.append(
                f"the {label} observation has no render-target framebuffer identity")
    excluded = () if both_gl else (0x04, 0x05, 0x06, 0x07)
    return _comparison_result(findings, excluded=excluded, effects=RESOLVE_EFFECTS)


# --- Shared input diagnostics ------------------------------------------------

@dataclass(frozen=True)
class InputField:
    label: str
    region: str
    register: str
    offset: int
    target: str
    kind: str = "u32"


def diagnose_inputs(fields: tuple[InputField, ...], state: dict) -> dict:
    """Read selected entry fields whose established pointer roles are observed."""
    observation, request = state["observation"], state["request"]
    entry_registers = (observation.get("registers") or {}).get("entry") or {}
    registers = {reg: entry_registers[reg]
                 for reg in request.get("registers", ())
                 if isinstance(entry_registers.get(reg), int)}
    entry_memory = (observation.get("memory") or {}).get("entry") or {}
    memory = {item["name"]: entry_memory[item["name"]]
              for item in request.get("memory", ())
              if item.get("phase") != "exit" and item["name"] in entry_memory}
    observed = {}
    for field in fields:
        pointer, data = memory.get(field.region), memory.get(field.target)
        register = registers.get(field.register)
        if (not pointer or not data or not register or
                pointer["address"] != register):
            continue
        raw = bytes.fromhex(pointer["bytes"])
        if len(raw) < 8:
            continue
        base = u64(raw, 0)
        expected = (pointer["address"] if field.region == "handle"
                    else data["address"])
        if not base or base != expected:
            continue
        index = base + field.offset - data["address"]
        payload = bytes.fromhex(data["bytes"])
        if 0 <= index <= len(payload) - 4:
            if field.kind == "u32":
                observed[field.label] = u32(payload, index)
            else:
                value, = struct.unpack_from("<f", payload, index)
                observed[field.label] = (
                    value if math.isfinite(value)
                    else payload[index:index + 4].hex())
    return observed


MASTER_BINDING_INPUT = InputField(
    "master+0xa8", "handle", "rdi", 0xA8, "master", "u32")
SAMPLER_BINDING_INPUT = InputField(
    "sampler+0x14", "samplers", "r9", 0x14, "sampler_header", "float")


# --- Contract registry -------------------------------------------------------

LIVE_CONTRACTS = {
    DEPTH_STATE_ENTRY: LiveContract(
        DEPTH_STATE_FUNCTION, ("depth-state-create-abi",),
        partial(native_create_state, descriptor_size=DEPTH_DESCRIPTOR_SIZE,
                object_size=DEPTH_STATE_SIZE),
        evaluate=partial(evaluate_create_state, descriptor_offset=STATE_DESCRIPTOR_OFFSET,
                         object_size=DEPTH_STATE_SIZE,
                         unwritten=DEPTH_STATE_UNWRITTEN, label="depth-state",
                         effects=("depth-state-create-abi",))),
    BLEND_STATE_ENTRY: LiveContract(
        BLEND_STATE_FUNCTION, ("blend-state-create-abi",),
        partial(native_create_state, descriptor_size=BLEND_DESCRIPTOR_SIZE,
                object_size=BLEND_STATE_SIZE),
        evaluate=partial(evaluate_create_state, descriptor_offset=STATE_DESCRIPTOR_OFFSET,
                         object_size=BLEND_STATE_SIZE,
                         unwritten=BLEND_STATE_UNWRITTEN, label="blend-state",
                         effects=("blend-state-create-abi",))),
    RASTER_STATE_ENTRY: LiveContract(
        RASTER_STATE_FUNCTION, ("rasterizer-state-create-abi",),
        partial(native_create_state, descriptor_size=RASTER_DESCRIPTOR_SIZE,
                object_size=RASTER_STATE_SIZE),
        evaluate=partial(evaluate_create_state,
                         descriptor_offset=RASTER_STATE_DESCRIPTOR_OFFSET,
                         object_size=RASTER_STATE_SIZE,
                         unwritten=RASTER_STATE_UNWRITTEN,
                         label="rasterizer-state",
                         effects=("rasterizer-state-create-abi",))),
    CREATE_SAMPLER_ENTRY: LiveContract(
        CREATE_SAMPLER_FUNCTION, CREATE_SAMPLER_EFFECTS,
        native_create_sampler,
        evaluate=evaluate_create_sampler),
    SET_DEPTH_STATE_ENTRY: LiveContract(
        SET_DEPTH_STATE_FUNCTION, ("depth-state-transition",),
        native_set_depth_state,
        evaluate=evaluate_set_depth_state),
    SET_BLEND_STATE_ENTRY: LiveContract(
        SET_BLEND_STATE_FUNCTION, BLEND_STATE_EFFECTS,
        native_set_blend_state,
        evaluate=evaluate_set_blend_state),
    SET_RASTERIZER_STATE_ENTRY: LiveContract(
        SET_RASTERIZER_STATE_FUNCTION, ("rasterizer-snapshot",),
        native_set_rasterizer_state,
        evaluate=evaluate_set_rasterizer_state),
    SET_VIEWPORT_ENTRY: LiveContract(
        SET_VIEWPORT_FUNCTION, VIEWPORT_EFFECTS,
        native_set_viewport,
        evaluate=evaluate_set_viewport),
    SETTER_ENTRY: LiveContract(
        SETTER_FUNCTION, SETTER_EFFECTS, native_set_vertex_buffers,
        evaluate=evaluate_set_vertex_buffers,
        diagnose_inputs=partial(diagnose_inputs, (MASTER_BINDING_INPUT,))),
    SET_SHADER_ENTRY: LiveContract(
        SET_SHADER_FUNCTION, ("shader-selection-state",), native_set_shader,
        evaluate=evaluate_set_shader,
        diagnose_inputs=partial(diagnose_inputs, (MASTER_BINDING_INPUT,))),
    SET_TEXTURES_ENTRY: LiveContract(
        SET_TEXTURES_FUNCTION, TEXTURES_EFFECTS, native_set_textures,
        evaluate=evaluate_set_textures,
        diagnose_inputs=partial(
            diagnose_inputs, (MASTER_BINDING_INPUT, SAMPLER_BINDING_INPUT))),
    SET_INDEX_BUFFER_ENTRY: LiveContract(
        SET_INDEX_BUFFER_FUNCTION, ("index-bind-and-count-state",),
        native_set_index_buffer,
        evaluate=evaluate_set_index_buffer),
    SET_RENDER_TARGET_ENTRY: LiveContract(
        SET_RENDER_TARGET_FUNCTION, ("render-target-master-and-header",),
        native_set_render_target,
        evaluate=evaluate_set_render_target),
    DRAW_ENTRY: LiveContract(
        DRAW_FUNCTION, ("draw-cpu-state",),
        partial(native_draw, secondary_register="rdx", fallback_offset=0x64,
                secondary_field="first_arg"),
        evaluate=partial(evaluate_draw, fields=draw_fields("first_arg"),
                         noun="draw")),
    DRAW_INDEXED_ENTRY: LiveContract(
        DRAW_INDEXED_FUNCTION, ("indexed-draw-cpu-state",),
        partial(native_draw, secondary_register="rcx", fallback_offset=0x68,
                secondary_field="base_vertex"),
        evaluate=partial(evaluate_draw, fields=draw_fields("base_vertex"),
                         noun="indexed draw")),
    CREATE_VERTEX_BUFFER_ENTRY: LiveContract(
        CREATE_VERTEX_BUFFER_FUNCTION, CREATE_VERTEX_BUFFER_EFFECTS,
        native_create_vertex_buffer,
        evaluate=evaluate_create_vertex_buffer),
    CREATE_INDEX_BUFFER_ENTRY: LiveContract(
        CREATE_INDEX_BUFFER_FUNCTION, ("index-create-header",),
        native_create_index_buffer,
        evaluate=evaluate_create_index_buffer),
    UPDATE_VERTEX_BUFFER_ENTRY: LiveContract(
        UPDATE_VERTEX_BUFFER_FUNCTION, ("vertex-update-state",),
        native_update_vertex_buffer,
        evaluate=evaluate_update_vertex_buffer),
    UPDATE_INDEX_BUFFER_ENTRY: LiveContract(
        UPDATE_INDEX_BUFFER_FUNCTION, ("index-update-state",),
        native_update_index_buffer,
        evaluate=evaluate_update_index_buffer),
    LINK_SHADER_ENTRY: LiveContract(
        LINK_SHADER_FUNCTION, ("shader-link-cpu-transition",),
        native_link_shader,
        evaluate=evaluate_link_shader),
    ADD_VERTEX_SHADER_ENTRY: LiveContract(
        ADD_VERTEX_SHADER_FUNCTION, ADD_VERTEX_SHADER_EFFECTS,
        native_add_vertex_shader,
        evaluate=evaluate_add_vertex_shader),
    ADD_PIXEL_SHADER_ENTRY: LiveContract(
        ADD_PIXEL_SHADER_FUNCTION, ADD_PIXEL_SHADER_EFFECTS,
        native_add_pixel_shader,
        evaluate=evaluate_add_pixel_shader),
    CREATE_SHADER_ENTRY: LiveContract(
        CREATE_SHADER_FUNCTION, CREATE_SHADER_EFFECTS,
        native_create_shader,
        evaluate=evaluate_create_shader),
    DESTROY_SHADER_ENTRY: LiveContract(
        DESTROY_SHADER_FUNCTION, ("shader-destroy-header",),
        native_destroy_shader,
        evaluate=evaluate_destroy_shader),
    DESTROY_VERTEX_BUFFER_ENTRY: LiveContract(
        DESTROY_VERTEX_BUFFER_FUNCTION, DESTROY_VERTEX_BUFFER_EFFECTS,
        native_destroy_vertex_buffer,
        evaluate=evaluate_destroy_vertex_buffer),
    ON_RESET_MASTER_CONTEXT_ENTRY: LiveContract(
        ON_RESET_MASTER_CONTEXT_FUNCTION, ON_RESET_MASTER_EFFECTS,
        native_on_reset_master_context,
        evaluate=evaluate_on_reset_master_context),
    INITIALIZE_TEXTURE_ENTRY: LiveContract(
        INITIALIZE_TEXTURE_FUNCTION,
        ("texture-init-header", "texture-init-image-descriptors"),
        native_initialize_texture,
        evaluate=evaluate_initialize_texture),
    UPDATE_TEXTURE_ENTRY: LiveContract(
        UPDATE_TEXTURE_FUNCTION, ("texture-update-header-and-arguments",),
        native_update_texture,
        evaluate=evaluate_update_texture),
    CLEAR_TEXTURE_ENTRY: LiveContract(
        CLEAR_TEXTURE_FUNCTION, ("clear-texture-header-cleanup",),
        native_clear_texture, evaluate=evaluate_clear_texture),
    CREATE_RENDER_TARGET_TEXTURE_ENTRY: LiveContract(
        CREATE_RENDER_TARGET_TEXTURE_FUNCTION, ("render-target-create-header",),
        native_create_render_target_texture,
        evaluate=evaluate_create_render_target_texture),
    BEGIN_SCENE_ENTRY: LiveContract(
        BEGIN_SCENE_FUNCTION, ("begin-scene-state",), native_begin_scene,
        evaluate=evaluate_begin_scene),
    PRESENT_ENTRY: LiveContract(
        PRESENT_FUNCTION, ("present-cpu-transition",), native_present,
        evaluate=evaluate_present,
        gpu_effect=("frame", "presented-frame-pixels")),
    CLEAR_ENTRY: LiveContract(
        CLEAR_FUNCTION, ("clear-input-and-preservation",), native_clear,
        evaluate=evaluate_clear,
        gpu_effect=("clear", "clear-target-pixels")),
    RESOLVE_ENTRY: LiveContract(
        RESOLVE_FUNCTION, RESOLVE_EFFECTS,
        native_resolve, evaluate=evaluate_resolve,
        gpu_effect=("destination", "resolve-destination-pixels")),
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


def _normalized_live_pair(reference: dict, candidate: dict,
                          contract: LiveContract, entry: str):
    if problem := _identity_problem(reference, candidate, contract.function, entry):
        return None, problem
    modes = (_execution_mode(reference), _execution_mode(candidate))
    if modes not in ALLOWED_PAIRS:
        return None, _disposition(
            ["the execution configurations are not an admitted comparison pair"],
            "unsupported", ())

    def normalize(state: dict, mode: str) -> dict:
        invocation = Invocation(state["observation"], state["request"])
        return {**contract.normalize(invocation),
                **_invocation_metadata(invocation, mode)}
    try:
        original = normalize(reference, modes[0])
        replacement = normalize(candidate, modes[1])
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


def compare_live(entry: str | None, reference: dict, candidate: dict) -> dict:
    """Compare two live observations through the selected semantic contract."""
    contract = LIVE_CONTRACTS.get(entry)
    if contract is None:
        return _identity_problem(reference, candidate)
    pair, problem = _normalized_live_pair(reference, candidate, contract, entry)
    if problem is not None:
        return problem
    original, replacement = pair
    return contract.evaluate(original, replacement)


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
    contract = LIVE_CONTRACTS.get(rva)
    result = compare_live(rva, first, second)
    # A preserved input can already differ before the setter. No new effect
    # contract or verdict follows from these entry values.
    a, b = first["observation"], second["observation"]
    if (contract is not None and contract.diagnose_inputs is not None
            and left["function"] == right["function"]
            and left["executable_sha256"] == right["executable_sha256"]
            and tuple(map(_execution_mode, admitted)) in ALLOWED_PAIRS
            and (allow_shift or a["invocation"] == b["invocation"])
            and a["return_address"] - a["image_base"] == b["return_address"] - b["image_base"]):
        ref_inputs, candidate_inputs = (
            contract.diagnose_inputs(first), contract.diagnose_inputs(second))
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
    result["effects"] = (
        list(contract.effects)
        if contract is not None and result["disposition"] == "exact" else [])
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


# Describe only effects directly established by these existing observations.
# New contracts declare their own coverage as part of their registry record.
GPU_EFFECTS = {
    contract.function: {"entry": entry, "kind": contract.gpu_effect[0],
                        "effect": contract.gpu_effect[1]}
    for entry, contract in LIVE_CONTRACTS.items()
    if contract.gpu_effect is not None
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
    from tools.capture import ADMITTED_CLEAR_SAMPLES
    if (not isinstance(target, dict) or
            target.get("role") not in ("drawable", "render-target") or
            any(type(target.get(key)) is not int or target[key] <= 0
                for key in ("width", "height", "internal_format")) or
            type(target.get("samples")) is not int or target["samples"] not in ADMITTED_CLEAR_SAMPLES or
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


def _gpu_progress_rejection(
    record: dict,
    plan: dict,
    library_state: dict[str, tuple[str | None, str | None]] | None = None,
) -> str | None:
    from tools import capture
    from tools.compare import compare_pixels

    if record.get("contract") != plan["reviewedContract"]:
        return "reviewed comparator contract SHA changed"
    if record.get("revision") != plan["revision"]:
        return "reviewed comparator revision changed"
    if (not record.get("reviewed") or record.get("disposition") != "exact" or
            record.get("input_differences") or record.get("findings") or
            record.get("control") or record.get("controls")):
        return "GPU effect record metadata is invalid"
    items = record.get("observations")
    if not isinstance(items, list) or len(items) != 2 or any(
            not isinstance(item, dict) or item.get("kind") != "gpu" or
            item.get("invocation_kind") != "effect" for item in items):
        return "GPU effect record metadata is invalid"
    if tuple(item.get("mode") for item in items) not in ALLOWED_PAIRS:
        return "GPU effect record metadata is invalid"
    if record.get("pair") != "/".join(item["mode"] for item in items):
        return "GPU effect record metadata is invalid"
    admitted = []
    for item in items:
        image = item.get("image")
        if not isinstance(image, str) or not image:
            return "GPU frame observation is no longer admitted"
        mode = item["mode"]
        role = "actual" if mode == "metal-live" else "original" if mode == "gl" else "reference"
        try:
            payload, frame = capture.verified_frame(Path(image), role=role)
        except (capture.CaptureError, EvidenceError, OSError, ValueError, KeyError, TypeError):
            return "GPU frame observation is no longer admitted"
        if frame.get("mode") != mode:
            return "GPU frame observation is no longer admitted"
        anchor = _gpu_anchor(frame.get("anchor"))
        if anchor is None:
            return "GPU frame observation is no longer admitted"
        contract, caller, occurrence = anchor
        if frame.get("kind") != contract["kind"]:
            return "GPU frame observation is no longer admitted"
        if (item.get("entry") != contract["entry"] or item.get("caller") != caller or
                item.get("effect_occurrence") != occurrence or
                item.get("effect") != contract["effect"] or
                item.get("prefix_sha256") != frame.get("prefix_sha256") or
                item.get("resolve_witness") != frame.get("resolve_witness") or
                item.get("clear_witness") != frame.get("clear_witness")):
            return "GPU frame observation is no longer admitted"
        if (frame.get("executable_sha256") != item.get("executable_sha256") or
                frame.get("observation_sha256") != item.get("observation_sha256") or
                frame.get("library_sha256") != item.get("library_sha256")):
            return "GPU frame observation is no longer admitted"
        if mode != "gl":
            current_sha, lib_err = (
                library_state.get(mode, (None, f"{mode} library binding is missing"))
                if library_state is not None
                else _library_state(mode, (plan.get("libraries") or {}).get(mode)))
            if lib_err:
                return lib_err
            if current_sha != item.get("library_sha256"):
                return f"{mode} library SHA differs from current build"
        admitted.append((payload, frame))
    first, second = admitted[0][1], admitted[1][1]
    if (first.get("executable_sha256") != second.get("executable_sha256") or
            first.get("anchor") != second.get("anchor") or
            first["width"] != second["width"] or first["height"] != second["height"]):
        return "GPU pixel evaluation no longer establishes exact effect"
    try:
        statistics = compare_pixels(
            admitted[0][0], admitted[1][0], width=first["width"],
            height=first["height"], reference_layout=first["layout"],
            reference_origin=first["origin"], actual_layout=second["layout"],
            actual_origin=second["origin"])
    except (ValueError, TypeError, KeyError):
        return "GPU pixel evaluation no longer establishes exact effect"
    evaluation = _gpu_evaluation(first, second, statistics["exact"])
    if evaluation is None or evaluation["disposition"] != "exact":
        return "GPU pixel evaluation no longer establishes exact effect"
    if not (record.get("effects") == evaluation["effects"] and
            evaluation["effects"] == [evaluation["contract"]["effect"]]):
        return "GPU pixel evaluation no longer establishes exact effect"
    return None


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
    library_state = {mode: _library_state(mode, value)
                     for mode, value in (plan.get("libraries") or {}).items()}

    def admit_pair(items: list[dict], entry: str | None = None) -> list[dict] | None:
        if len(items) != 2 or tuple(item["mode"] for item in items) not in ALLOWED_PAIRS:
            return None
        target = entry or items[0]["entry"]
        admitted = [trace.admit_acquisition(item["acquisition"], selected=item["invocation"]) for item in items]
        if any(got["record"][k] != item[k] for got, item in zip(admitted, items)
               for k in ("mode", "request_sha256", "observation_sha256")) or any(
               got["request"]["rva"] != target or item["entry"] != target or
               got["observation"].get("invocation") != item.get("invocation")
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
                if problem := _gpu_progress_rejection(record, plan, library_state):
                    note(rid, problem)
                else:
                    applicable.append(rid)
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
            if items[0]["entry"] == DESTROY_VERTEX_BUFFER_ENTRY:
                # Older candidate comparators inferred a free from arbitrary
                # header bytes. Re-evaluate the retained lifetimes here.
                if record.get("inputs", [])[2:] == [item["invocation"] for item in items]:
                    admitted = [dict(state, allow_invocation_shift=True) for state in admitted]
                lifetime = compare_live(DESTROY_VERTEX_BUFFER_ENTRY, *admitted)
                if (lifetime["disposition"] != "exact"
                        or record["effects"] != list(DESTROY_VERTEX_BUFFER_EFFECTS)):
                    note(rid, "; ".join(lifetime["findings"]) or "vertex-buffer release effects differ")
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
                identity = control["identity"]
                if (control["disposition"] != "divergent" or not control.get("findings")
                        or identity["contract_sha256"] != record["contract"]
                        or not record["effects"]
                        or not set(record["effects"]) <= set(control.get("failed_effects", ()))):
                    note(rid, "provisional negative control no longer satisfies contract")
                    continue
                control_items = [identity[side] for side in ("reference", "candidate")]
                control_pair = admit_pair(control_items, items[0]["entry"])
                if (control_pair is None or
                        (identity.get("reference_invocation"),
                         identity.get("candidate_invocation")) !=
                        tuple(state["observation"].get("invocation") for state in control_pair)):
                    note(rid, "provisional negative control no longer satisfies contract")
                    continue
                if identity.get("invocation_correspondence") == "explicit_shift":
                    control_pair = [dict(state, allow_invocation_shift=True) for state in control_pair]
                if items[0]["entry"] == DESTROY_VERTEX_BUFFER_ENTRY:
                    evaluated = compare_live(DESTROY_VERTEX_BUFFER_ENTRY, *control_pair)
                    if (evaluated["disposition"] != "divergent"
                            or "vertex-buffer-release" not in evaluated.get("failed_effects", ())):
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
