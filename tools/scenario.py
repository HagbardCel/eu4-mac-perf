"""Structure of a recorded replay scenario (renderer/live/shadow_contract.h)."""

from __future__ import annotations

import hashlib
import struct
from typing import NamedTuple

FILE = "scenario.bin"
_MAGIC = b"EU4SCN2\n"
_CHUNK, _BLOB, _CALL, _END, _VALUE = b"KBCEv"
_NO_BLOB = 0xFFFFFFFF
# tag -> (word count, carries a payload)
_RECORDS = {_CALL: (10, False), _END: (1, False), _VALUE: (1, True),
            ord("m"): (1, True), ord("n"): (1, True), ord("r"): (1, False)}


# Eu4ScenarioValue kinds (renderer/live/shadow_contract.h).
_VALUES = {1: "drawable", 2: "srgb", 3: "engine_state", 4: "buffer", 5: "texture",
           6: "scissor", 7: "target", 8: "present"}
_PAGE, _PREVIEW, _MAX_PREVIEW = 50, 512, 16_384


class Call(NamedTuple):
    invocation: int
    site: int
    thread: int
    caller: int
    args: tuple[int, ...]
    result: int | None
    pre: list        # (address, payload chunks) read before the original ran
    post: list       # (address, payload chunks) the original left
    values: list     # (kind, payload chunks) observed from the original


def parse(data: bytes) -> list[Call]:
    """Every recorded call in order. Raises ValueError unless the stream is whole."""
    if data[:len(_MAGIC)] != _MAGIC:
        if data[:6] == _MAGIC[:6]:
            version = bytes(data[:7]).decode("ascii", "replace")
            raise ValueError(f"recorded in format {version}; record it again")
        raise ValueError("not a replay scenario")
    view = memoryview(data)
    offset, chunks, blobs, calls, open_call = len(_MAGIC), [], [], [], None

    def take(size: int) -> memoryview:
        nonlocal offset
        if offset + size > len(view):
            raise ValueError("the replay scenario is truncated")
        offset += size
        return view[offset - size:offset]

    while offset < len(view):
        tag = take(1)[0]
        if tag == _CHUNK:
            size, digest = struct.unpack("<I32s", take(36))
            chunk = take(size)
            if hashlib.sha256(chunk).digest() != digest:
                raise ValueError("a replay scenario payload is corrupt")
            chunks.append(chunk)
            continue
        if tag == _BLOB:
            size, count = struct.unpack("<II", take(8))
            parts = struct.unpack(f"<{count}I", take(4 * count))
            if any(part >= len(chunks) for part in parts) or \
                    sum(len(chunks[part]) for part in parts) != size:
                raise ValueError("a replay scenario payload is malformed")
            blobs.append(tuple(chunks[part] for part in parts))
            continue
        count, blob = struct.unpack("<BI", take(5))
        if tag not in _RECORDS or count != _RECORDS[tag][0] or \
                (blob != _NO_BLOB) != _RECORDS[tag][1] or \
                (blob != _NO_BLOB and blob >= len(blobs)):
            raise ValueError("a replay scenario record is malformed")
        words = struct.unpack(f"<{count}Q", take(8 * count))
        if tag == _CALL:
            if open_call is not None or (calls and words[0] <= calls[-1].invocation):
                raise ValueError("replay scenario calls are out of order")
            open_call = Call(words[0], words[1], words[2], words[3], words[4:10],
                             None, [], [], [])
        elif tag == _END:
            if open_call is None or words[0] != open_call.invocation:
                raise ValueError("a replay scenario call does not end")
            calls.append(open_call)
            open_call = None
        elif open_call is None:
            raise ValueError("a replay scenario record belongs to no call")
        elif tag == _VALUE:
            open_call.values.append((words[0], blobs[blob]))
        elif tag == ord("r"):
            open_call = open_call._replace(result=words[0])
        else:
            (open_call.pre if tag == ord("m") else open_call.post).append((words[0], blobs[blob]))
    if open_call is not None or not calls:
        raise ValueError("the replay scenario is incomplete")
    return calls


def problem(calls: list[Call], shadow: dict) -> str | None:
    """Why the recorded calls do not explain a run's `gl_shadow` report, or None."""
    issue = shadow["issue"]
    if calls[-1].invocation not in (issue.get("invocation"), issue.get("parent")):
        return "the replay scenario does not end at the first issue"
    # The observer digests the same calls, including those of folded frames.
    recorded = b"".join(struct.pack("<QQ", call.invocation, call.site) for call in calls)
    if hashlib.sha256(recorded).hexdigest() != shadow.get("top_level_sha256"):
        return "the replay scenario does not hold the observed calls in order"
    return None


def _payload(chunks: tuple, limit: int) -> dict:
    """Digest, size and the first bytes: as text when they are text, else as
    little-endian 32-bit words, four to a row that names its offset."""
    digest, size, head = hashlib.sha256(), 0, b""
    for chunk in chunks:
        digest.update(chunk)
        size += len(chunk)
        if len(head) < limit:
            head += bytes(chunk[:limit - len(head)])
    record = {"bytes": size, "sha256": digest.hexdigest()}
    text = head.split(b"\0", 1)[0]
    if len(text) >= 8 and all(32 <= byte < 127 or byte in (9, 10, 13) for byte in text):
        return {**record, "text": text.decode("ascii")}
    words = [f"{word:x}" for word, in struct.iter_unpack("<I", head + bytes(-len(head) % 4))]
    return {**record, "words": {f"{row * 4:#x}": " ".join(words[row:row + 4])
                                for row in range(0, len(words), 4)}}


def _summary(index: int, call: Call, sites: list[str]) -> dict:
    return {"index": index, "invocation": call.invocation, "selector": sites[call.site],
            "caller_rva": f"{call.caller:#x}", "args": [f"{arg:#x}" for arg in call.args],
            "result": None if call.result is None else f"{call.result:#x}"}


def view(calls: list[Call], sites: list[str], request: dict) -> dict:
    """One bounded view of a recorded scenario.

    `sites` names every site index. `request` selects `calls` (offset, limit),
    `call` (invocation, bytes of each payload to show) or `object` (address:
    calls that pass or return it).
    """
    name = request.get("view")
    offset, limit = request.get("offset", 0), request.get("limit", _PAGE)
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 0 < limit <= _PAGE:
        raise ValueError(f"offset must be non-negative and limit 1 to {_PAGE}")
    if name == "calls":
        rows = [_summary(index, call, sites) for index, call in
                enumerate(calls[offset:offset + limit], offset)]
    elif name == "object":
        try:
            address = int(str(request.get("address")), 16)
        except ValueError:
            raise ValueError("object needs a hexadecimal address") from None
        matched = [(index, call) for index, call in enumerate(calls)
                   if address and (address in call.args or address == call.result)]
        rows = [_summary(index, call, sites) for index, call in matched[offset:offset + limit]]
        return {"view": name, "total": len(matched), "offset": offset, "calls": rows}
    elif name == "call":
        invocation = request.get("invocation")
        matched = [(index, call) for index, call in enumerate(calls)
                   if call.invocation == invocation]
        if not matched:
            raise ValueError(f"no recorded call has invocation {invocation!r}")
        index, call = matched[0]
        shown = request.get("bytes", _PREVIEW)
        if type(shown) is not int or not 0 <= shown <= _MAX_PREVIEW:
            raise ValueError(f"bytes must be 0 to {_MAX_PREVIEW}")
        record = _summary(index, call, sites)
        for key in ("pre", "post"):
            record[key] = [{"address": f"{address:#x}", **_payload(chunks, shown)}
                           for address, chunks in getattr(call, key)]
        record["values"] = [{"kind": _VALUES.get(kind, str(kind)), **_payload(chunks, shown)}
                            for kind, chunks in call.values]
        return {"view": name, "call": record}
    else:
        raise ValueError("view must be calls, call or object")
    return {"view": name, "total": len(calls), "offset": offset, "calls": rows}
