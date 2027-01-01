"""Structure of a recorded replay scenario (renderer/live/shadow_contract.h)."""

from __future__ import annotations

from collections import Counter
import hashlib
import struct
from typing import NamedTuple

FILE = "scenario.bin"
_MAGIC = b"EU4SCN1\n"
_CHUNK, _BLOB, _CALL, _END, _VALUE = b"KBCEv"
_NO_BLOB = 0xFFFFFFFF
# tag -> (word count, carries a payload)
_RECORDS = {_CALL: (10, False), _END: (1, False), _VALUE: (1, True),
            ord("m"): (1, True), ord("n"): (1, True), ord("r"): (1, False)}


class Call(NamedTuple):
    invocation: int
    site: int


def parse(data: bytes) -> list[Call]:
    """Every recorded call in order. Raises ValueError unless the stream is whole."""
    if data[:len(_MAGIC)] != _MAGIC:
        raise ValueError("not a replay scenario")
    view = memoryview(data)
    offset, chunks, blobs, calls, open_call = len(_MAGIC), [], 0, [], None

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
            if hashlib.sha256(take(size)).digest() != digest:
                raise ValueError("a replay scenario payload is corrupt")
            chunks.append(size)
            continue
        if tag == _BLOB:
            size, count = struct.unpack("<II", take(8))
            parts = struct.unpack(f"<{count}I", take(4 * count))
            if any(part >= len(chunks) for part in parts) or \
                    sum(chunks[part] for part in parts) != size:
                raise ValueError("a replay scenario payload is malformed")
            blobs += 1
            continue
        count, blob = struct.unpack("<BI", take(5))
        if tag not in _RECORDS or count != _RECORDS[tag][0] or \
                (blob != _NO_BLOB) != _RECORDS[tag][1] or \
                (blob != _NO_BLOB and blob >= blobs):
            raise ValueError("a replay scenario record is malformed")
        words = struct.unpack(f"<{count}Q", take(8 * count))
        if tag == _CALL:
            if open_call is not None or (calls and words[0] <= calls[-1].invocation):
                raise ValueError("replay scenario calls are out of order")
            open_call = Call(words[0], words[1])
        elif tag == _END:
            if open_call is None or words[0] != open_call.invocation:
                raise ValueError("a replay scenario call does not end")
            calls.append(open_call)
            open_call = None
        elif open_call is None and tag != _VALUE:
            raise ValueError("a replay scenario effect belongs to no call")
    if open_call is not None or not calls:
        raise ValueError("the replay scenario is incomplete")
    return calls


def problem(calls: list[Call], shadow: dict) -> str | None:
    """Why the recorded calls do not explain a run's `gl_shadow` report, or None."""
    issue = shadow["issue"]
    if calls[-1].invocation not in (issue.get("invocation"), issue.get("parent")):
        return "the replay scenario does not end at the first issue"
    # Every top-level call was observed: kept rows, or counted where folded.
    rows = shadow["invocations"]
    observed = Counter(row["site"] for row in rows if not row["parent"])
    for site in shadow.get("compacted", {}).get("sites", []):
        observed[site["site"]] += site["reached"] - site["nested"]
    if Counter(call.site for call in calls) != +observed:
        return "the replay scenario does not hold every observed call"
    sites = {row["id"]: row["site"] for row in rows}
    if any(sites.get(call.invocation, call.site) != call.site for call in calls):
        return "the replay scenario disagrees with the observed calls"
    return None
