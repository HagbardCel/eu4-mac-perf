"""Verify the evidence of one shadow run: coverage, ownership, issue and frame.

`verify` derives the public coverage summary. The first broken rule raises
`Rejected`: the evidence contradicts itself or its request. What only limits an
otherwise sound run is appended to `scientific`.
"""
from __future__ import annotations

from pathlib import Path
import re

from tools import candidate as artifacts, scenario
from tools.evidence import (EvidenceError, address, is_digest, is_integer, sha256_bytes,
                            verified_file)

SELECTORS = {"duration_ms": (1000, 120000), "max_bytes": (1, 2**33)}
DISCREPANCY_KINDS = {
    "missing_producer", "missing_implementation", "cpu_divergence",
    "resource_divergence", "frame_divergence", "candidate_refusal",
}
ISSUE_KINDS = DISCREPANCY_KINDS | {
    "missing_harness_input", "unsupported_observation",
    "unsupported_dependency", "isolation_failure", "restoration_failure",
}
EFFECT_KEYS = {
    "clear": (("target",), ("mask", "color", "depth", "stencil", "state")),
    "transfer": (("source", "destination"),
                 ("src_rect", "dst_rect", "mask", "filter", "scissor",
                  "framebuffer_srgb", "destination_level")),
}
OUTCOMES = {
    "dispatched", "dispatch_failed", "nested", "unimplemented",
    "preparation_failed", "missing_producer", "pending",
}
OWNERSHIP = artifacts.gl_shadow_ownership_rules()
STARTUP_PATHS, APPKIT_STARTUP = OWNERSHIP["startup_paths"], OWNERSHIP["appkit_startup"]
ATTRIBUTION = {"site", "parent", "thread", "caller_rva"}
ARGUMENTS = ("none", "ptr", "signed", "unsigned", "float")
MAX_RECORDS = 65536
BOUNDARY_INPUT_LIMIT = 16 * 1024 * 1024


class Rejected(Exception):
    """The shadow evidence breaks the named rule."""


def require(condition: object, rule: str) -> None:
    if not condition:
        raise Rejected(rule)


def selection(value: object) -> dict:
    """The admitted limits of a shadow request. Raises ValueError."""
    if not isinstance(value, dict):
        raise ValueError("shadow selection must be an object")
    if set(value) != set(SELECTORS):
        raise ValueError("shadow selection requires explicit duration_ms and max_bytes limits")
    for key, (low, high) in SELECTORS.items():
        if not is_integer(value[key]) or not low <= value[key] <= high:
            raise ValueError(f"the shadow selector {key} is malformed")
    return dict(value)


# ---- the library and its hooks --------------------------------------------

def _inventory(request: dict, observation: dict, report: object) -> tuple[dict, dict]:
    """The committed hooks by selector and the boundaries without a body."""
    library = request.get("library")
    require(isinstance(library, dict) and isinstance(library.get("path"), str),
            "the shadow request has no admitted candidate snapshot")
    library = Path(library["path"])
    try:
        compiled = artifacts.gl_shadow_sites(library)
    except (ValueError, artifacts.InspectionError, OSError) as error:
        raise Rejected(f"the compiled shadow site index is unreadable: {error}") from error
    require(compiled is not None, "the admitted candidate has no compiled shadow site index")
    try:
        expected = artifacts.gl_shadow_expected_inventory()
        inventory = artifacts.gl_live_registration_inventory()
        live = artifacts.gl_live_sites(library)
        # An optional site is live when the library exports its body.
        optional = {selector: row for selector, row in inventory["boundaries"].items()
                    if row["kind"] == "missing"}
        expected_live = {
            **{selector: (row["live_wrapper"], row["entry"])
               for selector, row in inventory["live"].items()},
            **{selector: (row["body"], row["entry"])
               for selector, row in optional.items() if selector in live},
        }
    except (artifacts.InspectionError, OSError, KeyError) as error:
        raise Rejected(
            f"the authoritative GL registration inventory is unavailable: {error}") from error
    require(compiled == expected,
            "the compiled shadow inventory disagrees with the authoritative rows")
    require(list(compiled) == list(expected),
            "the compiled shadow inventory order disagrees with the authoritative rows")
    require(live == expected_live,
            "the compiled replacement inventory disagrees with the authoritative rows")
    try:
        installed = artifacts.gl_installation_entries(observation.get("gl_installation"), "all")
    except ValueError as error:
        raise Rejected(str(error)) from error
    require(set(installed) == set(compiled),
            "the committed installation disagrees with the compiled shadow inventory")
    for selector, entry in compiled.items():
        require(all(installed[selector][key] == entry[key] for key in ("entry", "symbol")),
                f"the installed identity for {selector} disagrees with the compiled index")
    if not isinstance(report, dict):
        return {}, {}
    try:
        hooks = artifacts.gl_shadow_hooks(report.get("installed"), compiled)
    except ValueError as error:
        raise Rejected(str(error)) from error
    order = [line.split()[0] for line in report.get("installed", "").splitlines()
             if line.split()]
    require(order == list(compiled),
            "the committed hook table order disagrees with the compiled index")
    missing = {selector: row for selector, row in optional.items() if selector not in live}
    return {selector: hooks[selector] for selector in order}, missing


def _limits(request: dict, observation: dict, report: dict, observation_size: int) -> dict:
    require(observation.get("projection") == "not_requested",
            "a shadow acquisition cannot claim a workload projection")
    try:
        requested = selection(request.get("selection"))
    except ValueError as error:
        raise Rejected(str(error)) from error
    limits = report.get("limits")
    require(isinstance(limits, dict) and all(
        is_integer(limits.get(key)) and limits[key] >= 0
        for key in ("duration_ms", "max_bytes", "elapsed_ms", "retained_bytes")),
        "the shadow limits report is missing or malformed")
    require(all(limits[key] == requested[key] for key in requested),
            "the shadow limits report disagrees with the request")
    require(limits["elapsed_ms"] <= limits["duration_ms"] + 1000,
            "the shadow elapsed time exceeds its requested duration")
    rows = observation.get("artifacts", [])
    require(isinstance(rows, list) and all(
        isinstance(row, dict) and is_integer(row.get("bytes")) and row["bytes"] >= 0
        for row in rows), "the shadow artifact byte accounting is malformed")
    require(limits["retained_bytes"] == sum(row["bytes"] for row in rows) + observation_size,
            "the shadow retained bytes disagree with the serialized observation and artifacts")
    require(limits["retained_bytes"] <= limits["max_bytes"],
            "the shadow retained bytes exceed the requested byte limit")
    require("retained_bytes" not in observation or (
        is_integer(observation["retained_bytes"]) and
        observation["retained_bytes"] == limits["retained_bytes"]),
        "the shadow retained byte reports disagree")
    return limits


# ---- the invocation sequence ----------------------------------------------

class _Sequence:
    """The recorded invocations up to the issue, and those after it."""

    def __init__(self, selectors: list[str], outcome: str, missing: dict):
        self.selectors, self.outcome, self.missing = selectors, outcome, missing
        self.before: list[dict] = []
        self.after: list[dict] = []
        self.by_id: dict[int, dict] = {}
        self.stacks: dict[int, list[int]] = {}

    def attributed(self, raw: dict, number: int) -> bool:
        return (is_integer(raw["site"]) and 0 <= raw["site"] < len(self.selectors) and
                is_integer(raw["parent"]) and 0 <= raw["parent"] < number and
                is_integer(raw["thread"]) and raw["thread"] >= 1 and
                address(raw["caller_rva"]) is not None)

    def add(self, raw: dict, number: int, rows: list[dict]) -> None:
        """Place one call under its active parent on the same thread."""
        parent, thread = raw["parent"], raw["thread"]
        stack = self.stacks.setdefault(thread, [])
        if parent == 0:
            stack.clear()
        else:
            require(parent in self.by_id and self.by_id[parent]["thread"] == thread,
                    "a nested shadow invocation has no active same-thread parent")
            while stack and stack[-1] != parent:
                stack.pop()
            require(stack, "a nested shadow invocation parent is not the active call")
        stack.append(number)
        record = {"id": number, "selector": self.selectors[raw["site"]],
                  "parent": parent, "thread": thread, "caller": raw["caller_rva"],
                  "outcome": raw.get("outcome"), "comparison": raw.get("comparison"),
                  "nested": parent != 0}
        rows.append(record)
        self.by_id[number] = record

    def load(self, invocations: object) -> None:
        require(isinstance(invocations, list) and 0 < len(invocations) <= MAX_RECORDS,
                "the shadow invocation sequence is missing, empty or unbounded")
        number = 0
        for raw in invocations:
            require(isinstance(raw, dict), "the shadow invocation record is malformed")
            required = ATTRIBUTION | {"outcome", "disposition"}
            require(required <= set(raw) <=
                    required | {"id", "parent_owned", "delegated", "comparison"},
                    "a shadow invocation record has an unexpected format")
            following = raw.get("id", number + 1)
            require(is_integer(following) and following > number,
                    "the shadow invocation identities are not increasing")
            number = following
            require(self.attributed(raw, number) and raw["outcome"] in OUTCOMES and
                    (raw["outcome"] != "pending" or self.outcome == "incomplete"),
                    "a shadow invocation attribution is malformed")
            self._disposition(raw)
            require("comparison" not in raw or (
                self.selectors[raw["site"]] == "present" and
                raw["comparison"] in ("matched", "mismatched", "missing")),
                "a shadow presentation comparison result is malformed")
            self.add(raw, number, self.before)

    def _disposition(self, raw: dict) -> None:
        selector = self.selectors[raw["site"]]
        require(raw["outcome"] != "unimplemented" or selector in self.missing,
                "an unimplemented outcome names no callable missing boundary")
        delegated, owned = raw.get("delegated") is True, raw.get("parent_owned") is True
        if raw["parent"] == 0:
            require(raw["disposition"] == "independent" and not delegated and not owned,
                    "a top-level shadow invocation is not independently dispatched")
            require(address(raw["caller_rva"]) != 0,
                    "a top-level shadow invocation has no caller identity")
            return
        require(raw["disposition"] == "delegated" and delegated and owned,
                "a nested shadow invocation is not explicitly parent-owned")
        parent = self.by_id.get(raw["parent"], {}).get("selector")
        require(selector in OWNERSHIP["delegated_children"].get(parent, ()),
                "a nested shadow invocation is outside the recorded parent-owned route")
        require(raw["outcome"] == "nested",
                "a parent-owned nested invocation has a non-nested outcome")

    def load_after(self, invocations: object, issue: object) -> None:
        if invocations is None:
            return
        require(issue is not None and isinstance(invocations, list) and
                0 < len(invocations) <= MAX_RECORDS,
                "the post-issue shadow coverage is malformed")
        for number, raw in enumerate(invocations, self.last + 1):
            require(isinstance(raw, dict) and ATTRIBUTION <= set(raw) <= ATTRIBUTION | {
                "id", "disposition", "parent_owned", "delegated"} and
                self.attributed(raw, number),
                "a post-issue shadow invocation is malformed")
            self.add(raw, number, self.after)

    @property
    def last(self) -> int:
        return self.before[-1]["id"]

    def settled(self, issue_id: int | None, has_issue: bool) -> None:
        """Every top-level call but the one at the issue completed."""
        completed = ("dispatched",) if has_issue else ("dispatched", "pending")
        for record in self.before:
            require(record["nested"] or record["id"] == issue_id or
                    record["outcome"] in completed,
                    "a pre-issue top-level invocation did not complete successfully"
                    if has_issue else "a coverage invocation did not complete successfully")


def _compacted(value: object, missing: int, selectors: list[str]) -> list[dict]:
    """The per-site counters that replace clean matched frames."""
    rule = "the compacted shadow frames do not account for the missing invocations"
    if value is None:
        require(missing == 0, rule)
        return []
    require(isinstance(value, dict) and set(value) == {"count", "sites"} and
            value["count"] == missing and isinstance(value["sites"], list), rule)
    numbers = {"site", "reached", "nested", "first_invocation", "first_thread", "first_parent"}
    for row in value["sites"]:
        require(isinstance(row, dict) and set(row) == numbers | {"first_caller_rva"} and
                all(is_integer(row[key]) for key in numbers) and
                address(row["first_caller_rva"]) is not None and
                0 <= row["site"] < len(selectors) and
                0 <= row["nested"] <= row["reached"] and row["first_invocation"] >= 1, rule)
    require(len({row["site"] for row in value["sites"]}) == len(value["sites"]) and
            sum(row["reached"] for row in value["sites"]) == missing, rule)
    return [{**row, "selector": selectors[row["site"]]} for row in value["sites"]]


# ---- the first issue -------------------------------------------------------

def _detail(detail: object) -> dict[str, str] | None:
    """Decode the bounded issue detail evidence fields."""
    if not isinstance(detail, str):
        return None
    fields = dict(piece.split("=", 1) for piece in detail.split(";") if "=" in piece)
    kinds = "|".join(ARGUMENTS)
    if not re.fullmatch(r"0x[0-9a-f]{1,16}(?:,0x[0-9a-f]{1,16}){5}", fields.get("args", "")) or \
            not re.fullmatch(rf"(?:{kinds})(?:,(?:{kinds})){{5}}", fields.get("arg_types", "")) or \
            not re.fullmatch(r"none|\d+:[0-9a-f]{64}(?:,\d+:[0-9a-f]{64}){0,3}",
                             fields.get("inputs", "")):
        return None
    if any(kind == "float" and value > 0xFFFFFFFF
           for kind, value in zip(fields["arg_types"].split(","), _arguments(fields))):
        return None
    return fields


def _arguments(fields: dict[str, str]) -> list[int]:
    return [int(item, 16) for item in fields["args"].split(",")]


def _inputs(fields: dict[str, str]) -> list[tuple[int, str]]:
    """Size and digest of every retained input snapshot."""
    if fields["inputs"] == "none":
        return []
    return [(int(size), digest) for size, digest in
            (part.split(":", 1) for part in fields["inputs"].split(","))]


def _contract(selector: str, fields: dict[str, str]) -> None:
    """The named inputs of the two sites whose effects have their own projection."""
    from validation.function_compare import (
        CREATE_RENDER_TARGET_TEXTURE_COMPARE, CREATE_RENDER_TARGET_TEXTURE_INPUT_SIZE,
        LIVE_SHADOW_MASTER_SIZE, UPDATE_VERTEX_BUFFER_HEADER_SIZE)
    contract = fields.get("contract")
    if contract is None:
        require(selector != "create_render_target_texture",
                "the render-target issue lacks its contract identity")
        return
    require(contract in ("create_render_target_texture", "update_vertex_buffer"),
            f"the shadow issue names an unknown contract {contract!r}")
    sizes = [size for size, _ in _inputs(fields)]
    if contract == "update_vertex_buffer":
        require(selector == contract, "an upload contract is attached to a different selector")
        try:
            size, count, stride = (int(fields[key])
                                   for key in ("byte_count", "effective_count", "stride"))
        except (KeyError, ValueError):
            raise Rejected("the upload issue lacks its contract projection") from None
        require(size > 0 and count > 0 and stride > 0 and size == count * stride and
                len(sizes) >= 3 and sizes[0] == size and
                sizes[-2:] == [UPDATE_VERTEX_BUFFER_HEADER_SIZE, LIVE_SHADOW_MASTER_SIZE],
                "the upload issue lacks its named input snapshot")
        return
    require(selector == contract, "a render-target contract is attached to a different selector")
    values = [value & 0xFFFFFFFF for value in _arguments(fields)]
    require(sizes == [CREATE_RENDER_TARGET_TEXTURE_INPUT_SIZE,
                      *([LIVE_SHADOW_MASTER_SIZE] if values[5] >= 2 else [])],
            "the render-target issue lacks its named input snapshot")
    require(_inputs(fields)[0][1] == sha256_bytes(
        b"".join(value.to_bytes(4, "little") for value in values[1:])),
        "the render-target input snapshot disagrees with its arguments")
    expected, actual = fields.get("expected", ""), fields.get("actual", "")
    identical = "the render-target issue states identical placeholder effects"
    require(expected != actual, identical)
    if not expected.startswith("return: "):
        field = re.search(r"field=([a-z_]+)", expected)
        require(field is not None and field.group(1) in CREATE_RENDER_TARGET_TEXTURE_COMPARE,
                "the render-target issue does not use its contract projection")
        original = re.search(r"original=([^;]+)", expected)
        candidate = re.fullmatch(r"candidate=(.*)", actual)
        require(original and candidate and original.group(1) != candidate.group(1), identical)


def _boundary_sizes(boundary: dict, values: list[int]) -> list[int] | None:
    """The retained input extents one typed missing boundary must have."""
    sizes = []
    for span in boundary["spans"]:
        if span["kind"] == "header":
            size = span["size"]
        else:
            count = values[span["count_arg"]] & 0xFFFFFFFF
            size = span["stride"] * (count if count < 1 << 31 else 0)
            if size == 0:
                continue
        if values[span["arg"]] == 0 or size > BOUNDARY_INPUT_LIMIT:
            return None
        sizes.append(size)
    return sizes


def _missing_boundary(selector: str, fields: dict[str, str], boundary: dict) -> None:
    arguments = boundary.get("arguments")
    require(isinstance(arguments, list) and len(arguments) == 6 and
            set(arguments) <= set(ARGUMENTS),
            "the authoritative shadow-boundary ABI is malformed")
    require(fields["arg_types"] == ",".join(arguments),
            f"the callable boundary {selector} argument types disagree with its ABI")
    values = _arguments(fields)
    fits = {"none": lambda value: value == 0, "ptr": lambda value: True,
            "signed": lambda value: value <= 0x7FFFFFFF or value >= 0xFFFFFFFF80000000,
            "unsigned": lambda value: value <= 0xFFFFFFFF,
            "float": lambda value: value <= 0xFFFFFFFF}
    require(all(fits[kind](value) for kind, value in zip(arguments, values)),
            f"the callable boundary {selector} argument widths or unused slots "
            "disagree with its ABI")
    sizes = _boundary_sizes(boundary, values)
    require(sizes is not None,
            f"the authoritative callable boundary {selector} has no valid span descriptor")
    require(sizes and [size for size, _ in _inputs(fields)] == sizes,
            f"the callable boundary {selector} lacks its complete typed input evidence")


def _issue(issue: object, calls: _Sequence, hooks: dict, limits: dict
           ) -> tuple[dict[str, str], int | None]:
    """The decoded detail of the first issue and the invocation it belongs to."""
    require(isinstance(issue, dict) and issue.get("kind") in ISSUE_KINDS,
            "the first shadow issue is malformed")
    kind, selector = issue["kind"], issue.get("selector")
    discrepancy = kind in DISCREPANCY_KINDS
    require(selector != "shadow" or not discrepancy,
            "a shadow discrepancy names no installed site")
    require(selector == "shadow" or selector in hooks,
            "the first shadow issue names an uninstalled site")
    entry = hooks[selector]["entry"] if selector in hooks else 0
    require(issue.get("entry_rva") == f"0x{entry:x}" and
            is_integer(issue.get("invocation")) and 1 <= issue["invocation"] <= calls.last and
            is_integer(issue.get("parent")) and issue["parent"] >= 0 and
            is_integer(issue.get("thread")) and issue["thread"] >= 1 and
            address(issue.get("caller_rva")) not in (None, 0) and
            isinstance(issue.get("reason"), str) and 1 <= len(issue["reason"]) <= 511 and
            is_integer(issue.get("site_presentation")) and issue["site_presentation"] >= 0 and
            is_integer(issue.get("issue_ms")) and
            0 <= issue["issue_ms"] <= limits["elapsed_ms"] + 1000 and
            type(issue.get("frame")) is bool,
            "the first shadow issue attribution is malformed")
    fields = _detail(issue.get("detail"))
    require(fields is not None, "the first shadow issue lacks input or effect evidence")
    require(not discrepancy or fields.get("expected") != fields.get("actual"),
            "the first shadow issue states identical placeholder effects")
    if kind in ("cpu_divergence", "resource_divergence"):
        _contract(selector, fields)
    require(kind != "missing_implementation" or selector in calls.missing,
            "a missing-implementation issue names no callable missing boundary")
    require(not discrepancy or (fields.get("expected") and fields.get("actual")),
            "the first shadow issue lacks effect evidence")
    if kind == "missing_implementation":
        require(fields["expected"] == "implementation: reconstructed G function" and
                fields["actual"] ==
                f"missing callable boundary for {hooks[selector]['symbol']}",
                "a missing-implementation issue lacks its callable boundary evidence")
        _missing_boundary(selector, fields, calls.missing[selector])
    require(not discrepancy or fields["inputs"] != "none",
            "a shadow discrepancy has no retained input evidence")
    if selector == "shadow":
        return fields, None
    record = calls.by_id.get(issue["invocation"], {})
    require(record.get("selector") == selector and record["parent"] == issue["parent"] and
            record["thread"] == issue["thread"] and record["caller"] == issue["caller_rva"],
            "the first shadow issue contradicts its invocation record")
    require(record["id"] == calls.last,
            "the first shadow issue does not end the invocation prefix")
    if discrepancy:
        expected = {"missing_producer": "missing_producer",
                    "missing_implementation": "unimplemented"}.get(kind, "dispatch_failed")
        require(record["outcome"] == expected,
                "the first shadow issue outcome contradicts its invocation")
    else:
        require(record["outcome"] not in ("dispatched", "nested", "pending"),
                "the first shadow issue has no settled disposition")
    return fields, record["id"]


# ---- effects of both contexts ----------------------------------------------

def _startup_valid(event: dict) -> bool:
    path = event.get("startup_path")
    caller = address(event.get("caller_rva"))
    if path == APPKIT_STARTUP:
        image = event.get("startup_image")
        return isinstance(image, str) and "AppKit.framework" in image and caller in (None, 0)
    return caller is not None and any(
        name == path and first <= caller < last for first, last, name in STARTUP_PATHS)


class _Effects:
    """Every observed GL effect belongs to a call, a startup path or the work after the issue."""

    def __init__(self, calls: _Sequence, context: int, has_issue: bool, scientific: list[str]):
        self.calls, self.context = calls, context
        self.has_issue, self.scientific = has_issue, scientific
        self.before = {record["id"] for record in calls.before}
        self.after = {record["id"] for record in calls.after}

    def owned(self, event: dict) -> None:
        require(is_integer(event.get("thread")) and event["thread"] >= 1,
                "a shadow effect lacks its thread ownership")
        invocation = event.get("invocation")
        require(is_integer(invocation) and invocation >= 0,
                "a shadow effect lacks its invocation ownership")
        context = address(event.get("context"))
        require(context, "a shadow effect lacks its engine-context identity")
        after = event.get("post_issue")
        require(after is None or after is True,
                "a shadow effect has a malformed post-issue marker")
        startup = event.get("startup_path")
        if startup is not None:
            require(_startup_valid(event), "a shadow effect names no documented startup path")
            require(context != self.context, "a startup effect is bound to the engine context")
            require(invocation == 0, "a startup effect is bound to a shadow invocation")
        if after:
            require(self.has_issue, "post-issue O work is present without an issue")
            require(context == self.context, "post-issue O work is outside the engine context")
            require(not invocation or invocation in self.after,
                    "post-issue O work names no post-issue invocation")
            return
        if invocation:
            require(context == self.context,
                    "a pre-issue shadow effect is outside the engine context")
            require(invocation in self.before,
                    "a pre-issue shadow effect names no owned invocation")
        elif startup is None:
            self._unowned("an unowned pre-issue O effect has no invocation or startup path")
            return
        if event.get("unowned") is not None:
            self._unowned("an unowned pre-issue O effect was retained")

    def _unowned(self, rule: str) -> None:
        require(self.calls.outcome == "incomplete", rule)
        self.scientific.append(rule)

    def events(self, observation: dict, key: str, label: str, order: str) -> None:
        rows = observation.get(key, [])
        require(isinstance(rows, list), f"the shadow {label} evidence is malformed")
        for index, event in enumerate(rows):
            require(isinstance(event, dict), f"a shadow {label} record is malformed")
            require(event.get(order) == index and (key != "lifecycle" or (
                is_integer(event.get("before_submission")) and
                event["before_submission"] >= 0)),
                f"a shadow {label.replace('-', ' ')} has no consecutive order")
            self.owned(event)

    def pairs(self, effects: object, metal: bool) -> None:
        """Each clear and transfer of O has its equal in G, and the reverse.

        Metal makes no GL call: its clears and transfers are judged by the contents
        they leave, and a GL effect of its own refuses the evidence.
        """
        require(isinstance(effects, list), "the shadow effect evidence is malformed")
        found: dict[tuple, dict] = {}
        for index, event in enumerate(effects):
            require(isinstance(event, dict), "a shadow effect record is malformed")
            role, kind = event.get("role"), event.get("kind")
            require(role in ("O", "G") and kind in tuple(EFFECT_KEYS) and
                    is_integer(event.get("occurrence")) and event["occurrence"] >= 0 and
                    event.get("order") == index,
                    "a shadow effect record has no valid identity or order")
            if role == "O":
                self.owned(event)
            else:
                require(is_integer(event.get("thread")) and event["thread"] >= 1 and
                        address(event.get("context")) not in (None, 0, self.context) and
                        is_integer(event.get("invocation")) and
                        event["invocation"] in self.before and
                        event.get("post_issue") is not True and
                        event.get("startup_path") is None,
                        "a shadow G effect is outside an owned invocation")
            operation = event.get("operation")
            require(isinstance(operation, dict) and operation,
                    "a shadow effect has no operation witness")
            resources, keys = EFFECT_KEYS[kind]
            require(operation.get("kind") == kind and
                    all(isinstance(event.get(name), dict) for name in resources) and
                    all(key in operation for key in keys),
                    f"a shadow {kind} effect lacks its {kind} witness")
            identity = (role, event["invocation"], kind, event["occurrence"])
            require(identity not in found,
                    "a shadow effect repeats its invocation and occurrence")
            found[identity] = event
        for (role, *identity), event in found.items():
            other = found.get(("G" if role == "O" else "O", *identity))
            require(not metal or role == "O", "the Metal candidate made a GL call")
            if other is None:
                if metal:
                    continue
                require(role == "O", "a G effect has no corresponding O effect")
                record = self.calls.by_id.get(identity[0])
                require(event.get("post_issue") is True or
                        (event.get("startup_path") is not None and identity[0] == 0) or
                        (record is not None and record["outcome"] != "dispatched"),
                        "an owned O effect has no corresponding G effect")
                continue
            require(event["operation"] == other["operation"],
                    "a shadow clear or transfer operation differs between O and G")
            require(all(event.get(name) == other.get(name)
                        for name in ("target", "source", "destination")),
                    "a shadow clear or transfer target identity differs between O and G")


def _unsupported(submissions: object, outcome: str, context: int | None) -> None:
    """Unsupported O work is rejected unless pinned research establishes it."""
    require(isinstance(submissions, list), "the shadow submission evidence is malformed")
    for event in submissions:
        require(isinstance(event, dict), "a shadow submission record is malformed")
        if "unsupported" in event:
            require(event.get("post_issue") is True or outcome == "incomplete",
                    "unsupported O work precedes or contradicts the shadow verdict")
        elif "startup_unobserved" in event:
            observed = address(event.get("context"))
            require(_startup_valid(event) and observed and context and observed != context and
                    event["startup_unobserved"] and event.get("invocation") == 0,
                    "unclassified startup O work is not an independent pinned path")


# ---- presentations and the retained frame -----------------------------------

def _presentations(calls: _Sequence) -> dict[str, list[dict]]:
    present = [record for record in calls.before if record["selector"] == "present"]
    return {"present": present,
            "post": [record for record in calls.after if record["selector"] == "present"],
            **{result: [record for record in present if record["comparison"] == result]
               for result in ("matched", "mismatched", "missing")}}


def _clean(observation: dict, report: dict, limits: dict, calls: _Sequence, shown: dict
           ) -> bool:
    """Whether a sound clean report also covers the whole requested time."""
    require(report.get("issue") is None,
            "a shadow issue is present without a discrepancy or incomplete outcome")
    require(all(record["outcome"] == "dispatched" and record["comparison"] == "matched"
                for record in shown["present"]),
            "a clean coverage presentation lacks a matching O/G comparison")
    require(shown["present"], "the clean coverage has no compared presentation")
    return (observation.get("status") == "complete" and
            observation.get("stop") == "shadow_duration" and
            limits["elapsed_ms"] >= limits["duration_ms"] and report.get("frame") is None)


def _discrepancy(issue: object, issue_id: int | None, frame: object, shown: dict) -> None:
    require(isinstance(issue, dict) and issue_id is not None and isinstance(frame, dict) and
            issue["kind"] in DISCREPANCY_KINDS and issue.get("frame") is True,
            "the first shadow issue has no completed O frame")
    # The issue ends the prefix, so every other presentation lies before it.
    earlier = [record for record in shown["present"] if record["id"] != issue_id]
    require(all(record["comparison"] == "matched" for record in earlier),
            "a presentation before the first issue lacks its matching comparison")
    if issue["kind"] == "frame_divergence":
        require(issue["selector"] == "present" and
                [record["id"] for record in shown["mismatched"]] == [issue_id],
                "a frame discrepancy is not the failed comparison at its issue")
    else:
        require(not shown["mismatched"],
                "a mismatching presentation has no frame discrepancy issue")
    require(not shown["missing"],
            "a presentation before the credited issue has a missing observation")
    require(issue["site_presentation"] == len(earlier) + (issue["selector"] == "present"),
            "the issue presentation count disagrees with its compared presentations")


def _frame(frame: dict, issue: object, issue_id: int | None, calls: _Sequence, shown: dict,
           limits: dict) -> None:
    """The retained frame is the presentation that completes the issue's frame."""
    size = frame["width"] * frame["height"] * 4
    require(size <= limits["max_bytes"],
            "the retained shadow issue frame exceeds the requested byte limit")
    require(size <= limits["retained_bytes"],
            "the retained shadow frame exceeds the retained byte report")
    require(isinstance(issue, dict) and issue.get("frame") is True,
            "the retained shadow frame has no completed issue anchor")
    number = frame.get("presentation_invocation")
    require(is_integer(number) and number > 0,
            "the retained shadow frame has no authoritative presentation identity")
    require(issue_id is not None, "the retained shadow frame has no first issue invocation")
    if number <= calls.last:
        require(calls.by_id.get(number, {}).get("selector") == "present",
                "the retained shadow frame does not name a present invocation")
        require(number == issue_id, "the retained shadow frame is not the issue invocation")
    else:
        require(issue["selector"] != "present" and calls.after and
                [record["id"] for record in shown["post"]] == [number] and
                calls.after[-1]["id"] == number,
                "the retained shadow frame is not the next completed presentation")
    matched = sum(record["id"] < issue_id for record in shown["matched"])
    require(issue["site_presentation"] == matched + (number == issue_id),
            "the retained shadow frame does not correspond to its issue")


def _frame_divergence(frame: dict, issue_id: int, fields: dict[str, str]) -> None:
    require(frame["presentation_invocation"] == issue_id,
            "a frame discrepancy has no corresponding presentation")
    require(frame.get("candidate_file") == "frame-0-g.bgra" and
            is_digest(frame.get("candidate_sha256")),
            "a frame discrepancy has no retained candidate frame")
    extent = f"frame {frame['width']}x{frame['height']} sha256 "
    require(fields.get("expected") == f"completed frame: {extent}{frame['sha256']}" and
            fields.get("actual") == f"{extent}{frame['candidate_sha256']}",
            "a frame discrepancy does not use its verified frame records")


def _frame_files(directory: Path, frame: dict, divergence: bool, rows: list[dict],
                 scientific: list[str]) -> None:
    size = frame["width"] * frame["height"] * 4
    images = []
    for label, prefix in (("retained", ""), ("candidate", "candidate_"))[:1 + divergence]:
        name, digest = frame[f"{prefix}file"], frame[f"{prefix}sha256"]
        try:
            images.append(verified_file(directory, name, size, digest))
        except (EvidenceError, OSError, ValueError) as error:
            scientific.append(f"the retained shadow issue frame is unreadable: {error}")
            return
        if {"path": name, "sha256": digest, "bytes": size} not in [
                {key: row.get(key) for key in ("path", "sha256", "bytes")} for row in rows]:
            scientific.append(f"the {label} shadow issue frame has no artifact record")
    require(not divergence or images[0] != images[1],
            "the retained frame discrepancy compares exact")


def check_scenario(rows: list[dict], report: dict, directory: Path | None,
                   scientific: list[str]) -> None:
    """The retained replay inputs are whole and end at the issue they explain."""
    recorded = [row for row in rows if row.get("path") == scenario.FILE]
    if not recorded:
        return
    require(len(recorded) == 1 and isinstance(report.get("issue"), dict),
            "a replay scenario was retained without one issue")
    if directory is None:
        return
    try:
        calls = scenario.parse(verified_file(directory, scenario.FILE, recorded[0]["bytes"],
                                             recorded[0].get("sha256")))
        problem = scenario.problem(calls, report)
    except (EvidenceError, OSError, KeyError, TypeError, ValueError) as error:
        scientific.append(f"the replay scenario is unreadable: {error}")
        return
    require(problem is None, problem)


# ---- the whole run -----------------------------------------------------------

def _coverage(calls: _Sequence, hooks: dict, compacted: list[dict], shown: dict) -> dict:
    """The public coverage summary of the verified sequence."""
    counters = ("reached", "nested", "delegated", "dispatched", "dispatch_failures",
                "unimplemented", "preparation_failures", "missing_producers")
    counted = {"nested": ("nested", "delegated"),
               "dispatched": ("dispatched",),
               "dispatch_failed": ("dispatched", "dispatch_failures"),
               "unimplemented": ("unimplemented",),
               "preparation_failed": ("preparation_failures",),
               "missing_producer": ("preparation_failures", "missing_producers")}
    sites: dict[str, dict] = {}

    def site(selector: str, first: dict) -> dict:
        hook = hooks[selector]
        row = sites.setdefault(selector, {
            **dict.fromkeys(counters, 0), "first_entry_rva": f"0x{hook['entry']:x}",
            "first_hook_rva": f"0x{hook['hook']:x}", **first})
        if first["first_invocation"] < row["first_invocation"]:
            row.update(first)
        return row

    for record in calls.before:
        row = site(record["selector"], {
            "first_invocation": record["id"], "first_thread": record["thread"],
            "first_caller_rva": record["caller"], "first_parent": record["parent"]})
        for name in ("reached", *counted.get(record["outcome"], ())):
            row[name] += 1
    for folded in compacted:
        row = site(folded["selector"], {key: folded[key] for key in (
            "first_invocation", "first_thread", "first_caller_rva", "first_parent")})
        row["reached"] += folded["reached"]
        row["nested"] += folded["nested"]
        row["delegated"] += folded["nested"]
        row["dispatched"] += folded["reached"] - folded["nested"]
    return {"sites": sites, "presentations": {
        "observed": len(shown["present"]) + len(shown["post"]),
        "compared": sum(len(shown[key]) for key in ("matched", "mismatched", "missing")),
        **{key: len(shown[key]) for key in ("matched", "mismatched", "missing")},
        "observed_invocations": [record["id"] for record in shown["present"] + shown["post"]]}}


def verify(request: dict, observation: dict, scientific: list[str], directory: Path | None,
           observation_size: int = 0) -> dict | None:
    """The coverage of one sound run, or None if it has none. Raises Rejected."""
    report = observation.get("gl_shadow")
    hooks, missing = _inventory(request, observation, report)
    if not isinstance(report, dict):
        scientific.append("the shadow coverage report is missing")
        return None
    limits = _limits(request, observation, report, observation_size)
    outcome, issue, frame = (report.get(key) for key in ("outcome", "issue", "frame"))
    if report.get("receipt_truncated") is True:
        require(outcome == "incomplete" and observation.get("status") == "incomplete" and
                observation.get("reason") == "byte_limit",
                "a truncated shadow receipt does not identify its byte limit")
        scientific.append("the shadow receipt was truncated by its byte limit")
        return None
    require(outcome == "incomplete" or report.get("receipt_truncated") is None,
            "a shadow receipt has a malformed truncation marker")
    require(outcome in ("clean_coverage", "discrepancy", "incomplete"),
            "the shadow outcome is missing or unsupported")
    context = address(report.get("engine_context"))
    require(outcome == "incomplete" or context,
            "the shadow report has no engine context witness")
    require(report.get("invocation_truncated") is not True,
            "the shadow invocation sequence was truncated")

    calls = _Sequence(list(hooks), outcome, missing)
    calls.load(report.get("invocations"))
    compacted = _compacted(report.get("compacted"), calls.last - len(calls.before),
                           calls.selectors)
    calls.load_after(report.get("post_issue"), issue)
    fields, issue_id = ({}, None) if issue is None else _issue(issue, calls, hooks, limits)
    calls.settled(issue_id, issue is not None)
    require(not calls.after or issue_id is not None,
            "post-issue coverage has no issue invocation")

    submissions = observation.get("submissions", [])
    if context is not None:
        effects = _Effects(calls, context, issue is not None, scientific)
        effects.events(observation, "submissions", "submission", "sequence")
        effects.events(observation, "lifecycle", "resource-mutation", "order")
        effects.pairs(report.get("effects", []),
                      artifacts.is_metal_shadow(Path(request["library"]["path"])))
    _unsupported(submissions, outcome, context)

    shown = _presentations(calls)
    if outcome == "clean_coverage":
        if not _clean(observation, report, limits, calls, shown):
            scientific.append("the shadow coverage report does not establish a clean bounded run")
            return None
    elif outcome == "discrepancy":
        _discrepancy(issue, issue_id, frame, shown)
    else:
        scientific.append("the shadow acquisition outcome is incomplete")
    rows = observation.get("artifacts", [])
    if frame is None:
        require(not isinstance(issue, dict) or issue["frame"] is not True,
                "the shadow issue claims a completed O frame that was not retained")
    elif not isinstance(frame, dict) or frame.get("file") != "frame-0-pre.bgra" or \
            not is_digest(frame.get("sha256")) or frame.get("layout") != "BGRA8" or \
            frame.get("origin") != "lower_left" or not all(
                is_integer(frame.get(key)) and frame[key] > 0 for key in ("width", "height")):
        scientific.append("the retained shadow issue frame is malformed")
    else:
        _frame(frame, issue, issue_id, calls, shown, limits)
        divergence = issue["kind"] == "frame_divergence"
        if divergence:
            _frame_divergence(frame, issue_id, fields)
        if directory is not None:
            _frame_files(directory, frame, divergence, rows, scientific)
    check_scenario(rows, report, directory, scientific)
    return _coverage(calls, hooks, compacted, shown)
