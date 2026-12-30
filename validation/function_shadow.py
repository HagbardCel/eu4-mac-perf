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
import tempfile
import threading
import time

import numpy as np

from tools import candidate, live_session, original_process, process
from tools.evidence import EvidenceError, admit_output, sha256_bytes, sha256_file, verified_file

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / ".build/x86_64/eu4-live-host"
SCHEMA = "eu4-function-shadow/v1"
MAX_ROW = 4 * 1024 * 1024
MAX_CASE = 64 * 1024 * 1024
MAX_DRAW_PREFIX = 256 * 1024 * 1024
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
UPLOAD_FIELDS = {
    "engine": FIELDS["engine"],
    "state": {"array_buffer", "attribute_enabled", "vertex_usage"},
    "resources": {"vertices"},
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
        command = [host, "--gl-shadow-control" if control else "--gl-shadow", channel, seed or "-"]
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


def _seed_files(seed: Path, limit=MAX_CASE):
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
        if total > limit:
            raise EvidenceError("shadow seed exceeds its byte limit")
        yield name, verified_file(seed, name, size, digest)


def _retain_files(files, destination: Path) -> dict[str, str]:
    members = {}
    for name, contents in files:
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(contents)
        members[name] = sha256_bytes(contents)
    return members


def _draw_files(root: Path, row: dict):
    artifacts = [row["boundary"].get("workload"), row["before"], row["after"]]
    names = set()
    total = 0
    for i, artifact in enumerate(artifacts):
        if not isinstance(artifact, dict):
            raise EvidenceError("missing original workload or target witness")
        name, size, digest = (artifact.get(key) for key in ("path", "bytes", "sha256"))
        if (not isinstance(name, str) or name in names or Path(name).name != name or
                (name != "workload.json" if i == 0 else not name.endswith(".bgra")) or
                type(size) is not int or size <= 0 or not isinstance(digest, str)):
            raise EvidenceError("invalid original workload or target witness")
        names.add(name)
        total += size
        if total > MAX_DRAW_PREFIX:
            raise EvidenceError("draw witnesses exceed the byte limit")
        data = verified_file(root, name, size, digest)
        if i:
            yield name, data
    for name, data in _seed_files(root, MAX_DRAW_PREFIX - total + artifacts[0]["bytes"]):
        if name == "workload.json" and sha256_bytes(data) != artifacts[0]["sha256"]:
            raise EvidenceError("draw workload changed during retention")
        yield name, data


def _observation(value: object) -> dict:
    if not isinstance(value, dict) or value.keys() != FIELDS.keys():
        raise EvidenceError("missing shadow observation regions")
    fields_by_group = (UPLOAD_FIELDS if isinstance(value["resources"], dict) and
                       value["resources"].keys() == {"vertices"} else FIELDS)
    for group, keys in fields_by_group.items():
        fields = value[group]
        if not isinstance(fields, dict) or fields.keys() != keys:
            raise EvidenceError(f"missing shadow observation fields in {group}")
        for name, item in fields.items():
            if group == "state" and name == "raster" and isinstance(item, dict) and item:
                continue
            if name == "attribute_enabled" and isinstance(item, list) and all(type(bit) is bool for bit in item):
                continue
            if group == "state" and type(item) in (bool, int):
                continue
            if group != "state" and isinstance(item, str):
                try:
                    if base64.b64decode(item, validate=True) or (
                            fields_by_group is UPLOAD_FIELDS and name in ("shader", "attribute")):
                        continue
                except ValueError:
                    pass
            raise EvidenceError(f"invalid shadow observation field in {group}")
    return value


def _difference(reference: dict, actual: dict) -> dict | None:
    for group, fields in reference.items():
        if fields.keys() != actual[group].keys():
            raise EvidenceError(f"unpaired shadow observation scope in {group}")
        for name in sorted(fields):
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
    keys = {"upload"} if kind == "begin" and "upload" in call else CALL_FIELDS.get(kind)
    if keys is None or call.keys() != keys | {"sequence", "call"} or (kind == "begin") != (sequence == 0):
        raise EvidenceError("unsupported or malformed function input")
    boundary = row["boundary"]
    if (not isinstance(boundary, dict) or not {"thread", "owner", "presentation"} <= boundary.keys()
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


def _draw_effect(draw_root, native_output, row, actual):
    original = []
    shadow = []
    for phase in ("before", "after"):
        expected = row[phase]
        original.append(np.frombuffer(verified_file(draw_root, expected["path"],
                                                     expected["bytes"], expected["sha256"]), dtype="<u4"))
        shadow.append(np.frombuffer(verified_file(native_output, f"{phase}.bgra",
                                                   actual["bytes"], actual[phase]), dtype="<u4"))
    changes_o = original[0] != original[1]
    changes_g = shadow[0] != shadow[1]
    differing = (changes_o | changes_g) & ((original[0] != shadow[0]) | (original[1] != shadow[1]))
    return {"original_changed_pixels": int(changes_o.sum()),
            "shadow_changed_pixels": int(changes_g.sum()),
            "unpaired_changed_pixels": int(differing.sum())}


def _run_draw(row, invoke, prefix, draw_root, resolve_draw, native_output, skip_draw):
    call = row["input"]
    boundary = row.get("boundary")
    previous = prefix[-1]["boundary"] if prefix else {}
    if (len(prefix) != 2 or prefix[-1]["input"]["call"] != "_GfxUpdateVertexBuffer" or
            draw_root is None or call.keys() != {"call", "sequence", "operation", "attribute"} or
            type(call["sequence"]) is not int or call["sequence"] != len(prefix) or
            type(call["operation"]) is not int or call["operation"] < 0 or
            type(call["attribute"]) is not int or call["attribute"] < -1 or
            row.keys() != {"input", "before", "after", "boundary"} or not isinstance(boundary, dict) or
            any(previous[key] != boundary.get(key) for key in ("thread", "owner", "presentation")) or
            not isinstance(boundary.get("allocation"), str) or
            previous.get("allocation") != boundary["allocation"]):
        return {"status": "incomparable", "sequence": len(prefix),
                "reason": "draw does not read the compared upload on the same graphics owner"}, None
    resolve_draw(draw_root, row)
    if row["before"]["bytes"] != row["after"]["bytes"]:
        raise EvidenceError("original render target extent changed during the draw")
    native_output.mkdir()
    reply = invoke({**call, "prefix": str(draw_root), "output": str(native_output), "skip": skip_draw})
    status = reply.get("status")
    if status in ("unsupported", "incomparable"):
        return {"status": status, "sequence": 2, "reason": reply.get("reason")}, None
    actual = reply.get("observation")
    if (status != "observed" or reply.get("sequence") != 2 or not isinstance(actual, dict) or
            actual.keys() != {"before", "after", "bytes"} or actual["bytes"] != row["before"]["bytes"] or
            actual["bytes"] % 4):
        raise EvidenceError("native worker returned an unpaired render target")
    effect = _draw_effect(draw_root, native_output, row, actual)
    prefix.append(row)
    for phase in ("before", "after"):
        if row[phase]["sha256"] != actual[phase]:
            return {"status": "mismatch", "sequence": 2, "boundary": boundary, "call": "draw",
                    "draw_effect": effect,
                    "difference": {"region": "render_target", "phase": phase,
                                   "expected_sha256": row[phase]["sha256"],
                                   "actual_sha256": actual[phase]}}, actual
    return {"status": "compared", "calls": 2, "draw": actual, "draw_effect": effect}, actual


def _run(rows, invoke, deadline: float, acknowledge=None, *, perturb_upload=False,
         draw_root=None, resolve_draw=None, native_output=None, skip_draw=False) -> tuple[dict, list, dict | None]:
    last = None
    prefix = []
    size = 0
    for sequence, row in enumerate(rows):
        _remaining(deadline)
        size += len(_encoded(row))
        if sequence >= MAX_CALLS or size > MAX_CASE:
            raise EvidenceError("shadow stream exceeds its call or byte limit")
        call = row.get("input") if isinstance(row, dict) else None
        if isinstance(call, dict) and call.get("call") == "draw":
            result, actual = _run_draw(row, invoke, prefix, draw_root, resolve_draw, native_output, skip_draw)
            if acknowledge is not None and result["status"] == "compared":
                acknowledge({"status": "continue", "sequence": sequence})
            return result, prefix, actual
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
        submitted = call
        if perturb_upload and call["call"] == "_GfxUpdateVertexBuffer":
            payload = bytearray(base64.b64decode(call["data"], validate=True))
            if not payload:
                raise EvidenceError("vertex upload negative control requires a nonempty payload")
            payload[0] ^= 0x01
            submitted = {**call, "data": base64.b64encode(payload).decode()}
        reply = invoke(submitted)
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
    if draw_root is not None:
        return {"status": "incomparable", "reason": "source provided no comparable upload consumer"}, prefix, None
    return {"status": "compared", "calls": len(prefix) - 1}, prefix, None


def _provenance(host: Path) -> dict:
    return {"host_sha256": sha256_file(host), "source": candidate.source(str(ROOT))}


def compare(seed: Path | None, rows, out: Path, *, host: Path = HOST, timeout: float = 30,
            acknowledge=None, perturb_upload=False, draw_source=None, skip_draw=False) -> dict:
    """Compare one live source stream, retaining the inputs through its first mismatch."""
    deadline = _deadline(timeout)
    out = admit_output(out)
    out.mkdir(parents=True, exist_ok=True)
    provenance = _provenance(host)
    retained = out / "seed" if seed is not None else None
    members = _retain_files(_seed_files(seed), retained) if retained is not None else {}
    draw_root = out / "draw" if draw_source is not None else None
    draw_members = {}

    def retain_draw(destination, row):
        draw_members.update(_retain_files(_draw_files(draw_source, row), destination))

    result = {}
    try:
        with worker(host, retained, deadline) as invoke:
            result, prefix, actual = _run(rows, invoke, deadline, acknowledge,
                                          perturb_upload=perturb_upload, draw_root=draw_root,
                                          resolve_draw=retain_draw, native_output=out / "draw-observed",
                                          skip_draw=skip_draw)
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
                "shadow_observation": actual, "perturb_upload": perturb_upload,
                "draw_members": draw_members, "skip_draw": skip_draw}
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
        try:
            acknowledge(message)
        except (BrokenPipeError, ConnectionResetError):
            # A settled source can close its channel at the acquisition deadline.
            pass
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
    seed = case_path.parent / "seed" if case.get("seed_members") else None
    members = {name: sha256_bytes(data) for name, data in _seed_files(seed)} if seed else {}
    if members != case.get("seed_members"):
        raise EvidenceError("retained shadow seed differs")
    if not case["calls"] or not isinstance(case["calls"][-1], dict):
        raise EvidenceError("retained shadow case has no final call")
    draw_root = case_path.parent / "draw" if case.get("draw_members") else None

    def verify_draw(root, row):
        digests = {name: sha256_bytes(data) for name, data in _draw_files(root, row)}
        if digests != case["draw_members"]:
            raise EvidenceError("retained draw inputs differ")

    with tempfile.TemporaryDirectory(prefix="eu4-shadow-replay-") as scratch, worker(host, seed, deadline) as invoke:
        result, _, actual = _run(case["calls"], invoke, deadline,
                                 perturb_upload=case.get("perturb_upload") is True,
                                 draw_root=draw_root, resolve_draw=verify_draw,
                                 native_output=Path(scratch) / "draw-observed",
                                 skip_draw=case.get("skip_draw") is True)
    if case["provenance"]["host_sha256"] != sha256_file(host):
        raise EvidenceError("shadow worker binary changed during replay")
    return {**result, "reproduced": (result == case["mismatch"] and
                                    len(case["calls"]) == result.get("sequence", -2) + 1 and
                                    actual == case.get("shadow_observation"))}


def _source(fd: int, deadline: float, hashes=None):
    """Yield records lazily, so the first mismatch stops source admission."""
    pending = bytearray()
    while True:
        line, ending, rest = pending.partition(b"\n")
        if ending:
            pending = rest
            if hashes is not None:
                hashes.append(sha256_bytes(line))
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


def acquire_upload(operator: dict, presentation: int, out: Path, *,
                   host: Path = HOST, perturb_upload=False, consumer=False, skip_draw=False) -> dict:
    """Observe a reachable upload and optionally its draw inside the existing display lease."""
    if type(presentation) is not int or not 1 <= presentation <= 100000:
        raise EvidenceError("the presentation selector is outside the bounded range")
    if (not isinstance(operator.get("continueSave"), dict) or
            "--continuelastsave" not in original_process.launch_arguments(operator.get("gameArguments"))):
        raise EvidenceError("the gameplay shadow acquisition requires a pinned save and --continuelastsave")
    if skip_draw and not consumer:
        raise EvidenceError("the skipped-draw control requires consumer acquisition")
    out = admit_output(out)
    root = candidate.retained_root("dsh-shadow-", operator["workspace"])
    raw = root / "acquisition"
    (raw / "blobs").mkdir(parents=True)
    executable, exe_sha = operator["files"]["exe"]
    library, lib_sha = operator["files"]["library"]
    request = {
        "format": 1, "selection": {"shadow_after": presentation},
        "executable": {"path": executable, "sha256": exe_sha},
        "library": {"path": library, "sha256": lib_sha},
    }
    if consumer:
        request["selection"]["shadow_consumer"] = 1
    request_bytes = live_session.json_bytes(request)
    (raw / "request.json").write_bytes(request_bytes)
    session = {}
    hashes = []
    cancelled, restore_signal = live_session.watch_sigterm()
    try:
        with live_session.bounded(operator, root=root, cancelled=cancelled, state=session):
            with live_session.settings(session, cancelled=cancelled, receipt_root=raw):
                duration, deadline = live_session.budget(session["deadline"], session["limit"])
                source, game = socket.socketpair()
                with source, game, ThreadPoolExecutor(max_workers=1) as pool:
                    def acknowledge(message):
                        source.settimeout(_remaining(deadline))
                        source.sendall(_encoded(message))

                    job = pool.submit(
                        compare, None, _source(source.fileno(), deadline, hashes), out, host=host,
                        timeout=duration, acknowledge=acknowledge, perturb_upload=perturb_upload,
                        draw_source=raw if consumer else None, skip_draw=skip_draw,
                    )
                    session["launch_state"] = "uncertain"
                    try:
                        receipt = original_process.run_capture(
                            session["launch_request"], raw, executable=Path(executable),
                            library=Path(library), duration=duration,
                            lease_fds=session["lease_fds"], cancelled=cancelled, shadow_fd=game.fileno(),
                        )
                        session["launch_state"] = original_process.direct_launch_state(receipt)
                    except original_process.PrelaunchRefusal:
                        session["launch_state"] = "not_started"
                        raise
                    finally:
                        game.close()
                    result = job.result()
    except (live_session.SessionError, original_process.LaunchError, TimeoutError, OSError) as error:
        return {"status": "interrupted", "reason": str(error), "acquisition": str(raw),
                "launch_state": session.get("launch_state"), "restored": session.get("restored", False)}
    finally:
        restore_signal()
    operational = (receipt.get("ok") is True and session["restored"] is True and
                   session["launch_state"] == "terminated")
    if not operational:
        return {"status": "interrupted", "acquisition": str(raw), "comparison": result,
                "launch_state": session["launch_state"], "restored": session["restored"],
                "reason": receipt.get("failure") or receipt.get("stopping_reason")}
    source_bytes = _bounded_file(raw / "observation.json", MAX_ROW)
    witness = _json(source_bytes, MAX_ROW)
    draw_reached = consumer and not (result["status"] == "mismatch" and result.get("sequence", 0) < 2)
    if (witness.get("status") != "complete" or witness.get("pid") != receipt.get("pid")
            or witness.get("request_sha256") != sha256_bytes(request_bytes)
            or witness.get("shadow_rows_sha256") != hashes or len(hashes) != 2 + int(draw_reached)
            or receipt.get("observation_sha256") != sha256_bytes(source_bytes)
            or witness.get("shadow_boundary", {}).get("presentation") != presentation
            or result["status"] not in ("compared", "mismatch")
            or witness.get("shadow_ack") != ("stop" if result["status"] == "mismatch" else "continue")
            or receipt.get("scenario", {}).get("save_sha256") != operator["continueSave"]["sha256"]):
        return {"status": "incomparable", "acquisition": str(raw), "comparison": result,
                "reason": witness.get("reason") or
                          "original invocation and launch receipts do not bind the compared stream"}
    frames = [a for a in witness.get("artifacts", []) if a.get("path") == "shadow-anchor.bgra"]
    if len(frames) != 1:
        return {"status": "incomparable", "acquisition": str(raw), "comparison": result,
                "reason": "no authentic frame at the gameplay anchor"}
    frame = frames[0]
    verified_file(raw, frame["path"], frame["bytes"], frame["sha256"])
    authenticity = {"acquisition": str(raw), "request_sha256": sha256_bytes(request_bytes),
                    "observation_sha256": sha256_bytes(source_bytes),
                    "source_rows_sha256": hashes, "boundary": witness["shadow_boundary"],
                    "scenario": receipt.get("scenario"), "anchor": frame, "restored": True}
    with (out / "original-receipt.json").open("xb") as file:
        file.write(_encoded(authenticity))
    return {**authenticity, **result}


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
    authentic = subcommands.add_parser("acquire-upload", help="observe a live original upload and shadow it")
    authentic.add_argument("--operator", required=True, type=Path)
    authentic.add_argument("--presentation", required=True, type=int)
    authentic.add_argument("--out", required=True, type=Path)
    authentic.add_argument("--perturb-upload", action="store_true", help="flip one candidate upload byte")
    authentic.add_argument("--consumer", action="store_true", help="follow the upload to its first draw")
    authentic.add_argument("--skip-draw", action="store_true", help="omit G's draw as a negative control")
    authentic.add_argument("--host", type=Path, default=HOST)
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
        elif args.action == "replay":
            result = replay(args.case, host=args.host, timeout=args.timeout)
        else:
            result = acquire_upload(_json(_bounded_file(args.operator, MAX_ROW), MAX_ROW),
                                    args.presentation, args.out, host=args.host,
                                    perturb_upload=args.perturb_upload, consumer=args.consumer,
                                    skip_draw=args.skip_draw)
    except (EvidenceError, OSError, TimeoutError, ValueError, candidate.Refused) as error:
        result = {"status": "interrupted", "reason": str(error)}
    print(json.dumps(result, sort_keys=True))
    succeeded = (result.get("reproduced") if args.action == "replay"
                 else result["status"] == "compared")
    return 0 if succeeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
