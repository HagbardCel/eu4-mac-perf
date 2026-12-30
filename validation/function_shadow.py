"""Bounded lockstep comparison and retained replay of native function calls.

The source producer supplies each observation with its invocation on
the same ordered stream. Only the invocation goes to the reconstructed worker.
This tool produces diagnostics. It does not admit evidence or issue a verdict
for independent qualification.
"""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path, PurePosixPath
import select
import socket
import sys
import threading
import time

from tools import candidate, process
from tools.evidence import EvidenceError, admit_output, sha256_bytes, sha256_file, verified_file

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / ".build/x86_64/eu4-live-host"
SCHEMA = "eu4-function-shadow/v1"
MAX_ROW = 4 * 1024 * 1024
MAX_CASE = 64 * 1024 * 1024
MAX_CALLS = 256
FIELDS = {
    "engine": {"master", "shader", "vertex", "attribute"},
    "state": {"array_buffer", "index_buffer", "program", "target", "attribute_enabled",
              "attribute_buffer", "attribute_components", "attribute_stride", "attribute_type",
              "attribute_normalized", "attribute_divisor", "attribute_offset", "vertex_usage",
              "index_usage", "raster"},
    "resources": {"vertices", "indices", "color_bgra"},
}
CALL_FIELDS = {
    "begin": {"engine"},
    "_GfxUpdateVertexBuffer": {"count", "offset", "mode", "data"},
    "_GfxDrawIndexed": {"count", "base_vertex"},
    "_GfxPresent": set(),
}


def _encoded(value: object) -> bytes:
    return (json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)
            + "\n").encode()


def _json(data: bytes, limit: int) -> dict:
    if not data or len(data) > limit:
        raise EvidenceError("shadow document absent or above its byte limit")
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError) as error:
        raise EvidenceError("malformed shadow document") from error
    if not isinstance(value, dict):
        raise EvidenceError("shadow document must be an object")
    return value


def _bounded_file(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise EvidenceError(f"shadow document {path.name} exceeds its byte limit")
    return data


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("shadow comparison exceeded its deadline")
    return remaining


@contextmanager
def worker(
    host: Path, seed: Path, deadline: float, *, control: bool = False,
):
    """Keep the one native state alive using the existing subprocess owner."""
    stopped = threading.Event()
    local, remote = socket.socketpair()
    terminal = False
    with local, remote, ThreadPoolExecutor(max_workers=1) as pool:
        channel = remote.fileno()
        command = [host, "--gl-shadow-control" if control else "--gl-shadow", channel, seed]
        job = pool.submit(
            process.run, command, timeout=_remaining(deadline), handle_sigterm=False,
            pass_fds=(channel,), cancelled=stopped.is_set, on_spawn=remote.close,
        )
        try:
            with local.makefile("rb") as reader:
                def invoke(call: dict) -> dict:
                    nonlocal terminal
                    local.settimeout(_remaining(deadline))
                    local.sendall(_encoded(call))
                    local.settimeout(_remaining(deadline))
                    line = reader.readline(MAX_ROW + 1)
                    if not line.endswith(b"\n"):
                        raise EvidenceError("native shadow worker returned no complete observation")
                    reply = _json(line, MAX_ROW)
                    terminal = reply.get("status") in ("unsupported", "incomparable")
                    return reply

                yield invoke
            local.shutdown(socket.SHUT_WR)
            result = job.result(timeout=_remaining(deadline))
            if result.returncode != (3 if terminal else 0):
                raise EvidenceError(f"native shadow worker exited {result.returncode}: "
                                    f"{result.stderr.strip()[:360]}")
        finally:
            stopped.set()


def _seed_files(seed: Path):
    data = _bounded_file(seed / "workload.json", MAX_ROW)
    document = _json(data, MAX_ROW)
    resources = document.get("resources")
    if not isinstance(resources, list) or len(resources) > 1024 or "operations" not in document:
        raise EvidenceError("shadow seed must be a canonical ordered workload")
    yield "workload.json", data
    seen = {"workload.json"}
    total = len(data)
    for row in resources:
        if not isinstance(row, dict) or not isinstance(row.get("blob"), str):
            raise EvidenceError("shadow seed has a malformed resource")
        name, size, digest = row["blob"], row.get("bytes"), row.get("sha256")
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or path.as_posix() != name
                or name in seen or name == "." or type(size) is not int or size < 0
                or not isinstance(digest, str)):
            raise EvidenceError("shadow seed has an invalid or duplicate resource")
        seen.add(name)
        total += size
        if total > MAX_CASE:
            raise EvidenceError("shadow seed exceeds its byte limit")
        yield name, verified_file(seed, name, size, digest)


def _retain_seed(seed: Path, destination: Path) -> dict[str, str]:
    members = {}
    for name, contents in _seed_files(seed):
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(contents)
        members[name] = sha256_bytes(contents)
    return members


def _observation(value: object) -> dict:
    if not isinstance(value, dict) or value.keys() != FIELDS.keys():
        raise EvidenceError("missing shadow observation regions")
    for group, keys in FIELDS.items():
        fields = value[group]
        if not isinstance(fields, dict) or fields.keys() != keys:
            raise EvidenceError(f"missing shadow observation fields in {group}")
        for name, item in fields.items():
            if group == "state" and name == "raster" and isinstance(item, dict) and item:
                continue
            if group == "state" and type(item) in (bool, int):
                continue
            if group != "state" and isinstance(item, str):
                try:
                    if base64.b64decode(item, validate=True):
                        continue
                except ValueError:
                    pass
            raise EvidenceError(f"invalid shadow observation field in {group}")
    return value


def _difference(reference: dict, actual: dict) -> dict | None:
    for group, names in FIELDS.items():
        for name in sorted(names):
            left, right = reference[group][name], actual[group][name]
            if group == "state":
                if _encoded(left) != _encoded(right):
                    return {"region": group, "field": name, "expected": left, "actual": right}
                continue
            left, right = base64.b64decode(left), base64.b64decode(right)
            if left == right:
                continue
            offset = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b),
                          min(len(left), len(right)))
            return {"region": group, "field": name, "offset": offset,
                    "expected_bytes": len(left), "actual_bytes": len(right),
                    "expected": left[offset:offset + 8].hex(),
                    "actual": right[offset:offset + 8].hex()}
    return None


def _record(row: dict, sequence: int) -> tuple[dict, dict, dict | None, dict]:
    if not isinstance(row, dict) or row.keys() != {"input", "before", "after", "boundary"}:
        raise EvidenceError("missing original input or observation")
    call = row["input"]
    if (not isinstance(call, dict) or not isinstance(call.get("call"), str)
            or type(call.get("sequence")) is not int or call["sequence"] != sequence):
        raise EvidenceError("invalid original call ordering")
    kind = call["call"]
    keys = CALL_FIELDS.get(kind)
    if keys is None or call.keys() != keys | {"sequence", "call"} or (kind == "begin") != (sequence == 0):
        raise EvidenceError("unsupported or malformed function input")
    boundary = row["boundary"]
    if (not isinstance(boundary, dict) or boundary.keys() != {"thread", "owner", "presentation"}
            or type(boundary["thread"]) is not int or boundary["thread"] < 1
            or not isinstance(boundary["owner"], str) or not 1 <= len(boundary["owner"]) <= 128
            or type(boundary["presentation"]) is not int or boundary["presentation"] < 0):
        raise EvidenceError("missing original thread, graphics owner, or presentation")
    if sequence == 0:
        if row["before"] is not None:
            raise EvidenceError("initial state observation has a predecessor")
        before = None
    else:
        before = _observation(row["before"])
    return call, _observation(row["after"]), before, boundary


def _run(rows, invoke, deadline: float, acknowledge=None) -> tuple[dict, list, dict | None]:
    last = None
    prefix = []
    size = 0
    for sequence, row in enumerate(rows):
        _remaining(deadline)
        size += len(_encoded(row))
        if sequence >= MAX_CALLS or size > MAX_CASE:
            raise EvidenceError("shadow stream exceeds its call or byte limit")
        try:
            call, expected, before, boundary = _record(row, sequence)
        except EvidenceError as error:
            return {"status": "incomparable", "sequence": sequence,
                    "reason": str(error)}, prefix, None
        if prefix:
            previous = prefix[-1]["boundary"]
            advance = int(call["call"] == "_GfxPresent")
            if (boundary["thread"] != previous["thread"] or boundary["owner"] != previous["owner"]
                    or boundary["presentation"] != previous["presentation"] + advance):
                return {"status": "incomparable", "sequence": sequence,
                        "reason": "original graphics owner or presentation order changed"}, prefix, None
        if before is not None and (difference := _difference(before, last)) is not None:
            return {"status": "incomparable", "sequence": sequence,
                    "reason": "original entry state diverged from the preceding shadow boundary",
                    "difference": difference}, prefix, None
        reply = invoke(call)
        status = reply.get("status")
        if status in ("unsupported", "incomparable"):
            return {"status": status, "sequence": sequence,
                    "reason": reply.get("reason", "native observation unavailable")}, prefix, None
        if status != "observed" or reply.get("sequence") != sequence:
            raise EvidenceError("native worker returned an unpaired function observation")
        actual = _observation(reply.get("observation"))
        prefix.append(row)
        if difference := _difference(expected, actual):
            return {"status": "mismatch", "sequence": sequence, "boundary": boundary,
                    "call": call["call"], "difference": difference}, prefix, actual
        last = actual
        if acknowledge is not None:
            acknowledge({"status": "continue", "sequence": sequence})
    if len(prefix) < 2:
        return {"status": "incomparable", "reason": "source provided no comparable function call"}, prefix, None
    return {"status": "compared", "calls": len(prefix) - 1}, prefix, None


def _provenance(host: Path) -> dict:
    return {"host_sha256": sha256_file(host), "source": candidate.source(str(ROOT))}


def compare(seed: Path, rows, out: Path, *, host: Path = HOST, timeout: float = 30,
            acknowledge=None) -> dict:
    """Compare one live source stream, retaining the inputs through its first mismatch."""
    deadline = _deadline(timeout)
    out = admit_output(out)
    out.mkdir(parents=True, exist_ok=True)
    provenance = _provenance(host)
    retained = out / "seed"
    members = _retain_seed(seed, retained)
    result = {}
    try:
        with worker(host, retained, deadline) as invoke:
            result, prefix, actual = _run(rows, invoke, deadline, acknowledge)
    except (EvidenceError, OSError, TimeoutError) as error:
        if result.get("status") == "mismatch":
            result = {**result, "worker_error": str(error)}
        else:
            result = {"status": "interrupted", "reason": str(error)}
    if sha256_file(host) != provenance["host_sha256"]:
        result = {"status": "interrupted", "reason": "shadow worker binary changed during comparison"}
    if result["status"] == "mismatch":
        case = {"format": SCHEMA, "provenance": provenance, "seed_members": members,
                "calls": prefix, "mismatch": {k: v for k, v in result.items() if k != "worker_error"},
                "shadow_observation": actual}
        temporary = out / "case.pending"
        with temporary.open("xb") as file:
            file.write(_encoded(case))
        temporary.replace(out / "case.json")
        result = {**result, "case": str(out / "case.json")}
    with (out / "comparison.json").open("xb") as file:
        file.write(_encoded({**result, "evidence_tier": "diagnostic", **provenance}))
    if acknowledge is not None and result["status"] != "compared":
        message = {"status": "stop"}
        if "sequence" in result:
            message["sequence"] = result["sequence"]
        acknowledge(message)
    return result


def _deadline(timeout: float) -> float:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("shadow timeout must be finite and positive")
    return time.monotonic() + timeout


def replay(case_path: Path, *, host: Path = HOST, timeout: float = 30) -> dict:
    """Re-run only the retained prefix against the original native-worker binary."""
    deadline = _deadline(timeout)
    case = _json(_bounded_file(case_path, MAX_CASE + MAX_ROW), MAX_CASE + MAX_ROW)
    if (case.get("format") != SCHEMA or not isinstance(case.get("provenance"), dict)
            or not isinstance(case.get("calls"), list) or not isinstance(case.get("mismatch"), dict)):
        raise EvidenceError("invalid retained shadow case")
    if case["provenance"].get("host_sha256") != sha256_file(host):
        raise EvidenceError("retained shadow worker digest differs")
    seed = case_path.parent / "seed"
    if {name: sha256_bytes(data) for name, data in _seed_files(seed)} != case.get("seed_members"):
        raise EvidenceError("retained shadow seed differs")
    with worker(host, seed, deadline) as invoke:
        result, _, actual = _run(case["calls"], invoke, deadline)
    if case["provenance"]["host_sha256"] != sha256_file(host):
        raise EvidenceError("shadow worker binary changed during replay")
    return {**result, "reproduced": (result == case["mismatch"] and
                                    len(case["calls"]) == result.get("sequence", -2) + 1 and
                                    actual == case.get("shadow_observation"))}


def _source(fd: int, deadline: float):
    """Yield records lazily, so the first mismatch stops source admission."""
    pending = bytearray()
    while True:
        line, ending, rest = pending.partition(b"\n")
        if ending:
            pending = rest
            yield _json(line, MAX_ROW)
            continue
        if len(pending) >= MAX_ROW:
            raise EvidenceError("original observation exceeds its byte limit")
        if not select.select([fd], [], [], _remaining(deadline))[0]:
            raise TimeoutError("original observation was not delivered before the deadline")
        chunk = os.read(fd, min(MAX_ROW - len(pending), 65536))
        if not chunk:
            if pending:
                raise EvidenceError("original stream ended within an observation")
            return
        pending.extend(chunk)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="action", required=True)
    live = subcommands.add_parser("compare", help="compare source NDJSON received on stdin")
    live.add_argument("--seed", required=True, type=Path)
    live.add_argument("--out", required=True, type=Path)
    live.add_argument("--source-fd", type=int,
                      help="owned duplex channel for observations and lockstep acknowledgements")
    retained = subcommands.add_parser("replay", help="reproduce a retained mismatch case")
    retained.add_argument("--case", required=True, type=Path)
    for command in (live, retained):
        command.add_argument("--host", type=Path, default=HOST)
        command.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args(argv)
    try:
        if args.action == "compare":
            deadline = _deadline(args.timeout)
            if args.source_fd is None:
                result = compare(args.seed, _source(sys.stdin.fileno(), deadline),
                                 args.out, host=args.host, timeout=args.timeout)
            else:
                with socket.socket(fileno=args.source_fd) as source:
                    def acknowledge(message):
                        source.settimeout(_remaining(deadline))
                        source.sendall(_encoded(message))
                    result = compare(args.seed, _source(source.fileno(), deadline),
                                     args.out, host=args.host, timeout=args.timeout,
                                     acknowledge=acknowledge)
        else:
            result = replay(args.case, host=args.host, timeout=args.timeout)
    except (EvidenceError, OSError, TimeoutError, ValueError) as error:
        result = {"status": "interrupted", "reason": str(error)}
    print(json.dumps(result, sort_keys=True))
    succeeded = (result.get("reproduced") if args.action == "replay"
                 else result["status"] == "compared")
    return 0 if succeeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
