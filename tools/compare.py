"""Exact image comparison.

One implementation, used by development replay and by independent
qualification. Both inputs are decoded from their declared byte layout and row
origin into canonical top-left RGBA8 before comparison, so a difference in
either is a difference in the image, never in the file convention.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path


import numpy as np

from tools import candidate as artifacts
from tools.evidence import EvidenceError, unavailable, verified_file

REPO_ROOT = Path(__file__).resolve().parent.parent


def canonical_pixels(data: bytes, *, width: int, height: int, layout: str,
                     origin: str) -> np.ndarray:
    """Decode one payload into top-left RGBA8 with shape (height, width, 4)."""
    if width <= 0 or height <= 0:
        raise ValueError("image extent must be positive")
    if len(data) != width * height * 4:
        raise ValueError(
            f"payload is {len(data)} bytes, not {width}x{height}x4")
    pixels = np.frombuffer(data, dtype=np.uint8).reshape(height, width, 4)
    if layout == "BGRA8":
        pixels = pixels[:, :, [2, 1, 0, 3]]
    elif layout != "RGBA8":
        raise ValueError(f"unsupported layout {layout!r}")
    if origin == "lower_left":
        pixels = pixels[::-1]
    elif origin != "top_left":
        raise ValueError(f"unsupported origin {origin!r}")
    return np.ascontiguousarray(pixels)


def compare_pixels(reference: bytes, actual: bytes, *, width: int, height: int,
                   reference_layout: str, reference_origin: str,
                   actual_layout: str, actual_origin: str) -> dict:
    expected = canonical_pixels(reference, width=width, height=height,
                                layout=reference_layout, origin=reference_origin)
    observed = canonical_pixels(actual, width=width, height=height,
                                layout=actual_layout, origin=actual_origin)
    if np.array_equal(expected, observed):
        return {
            "pixels": int(width * height), "mismatched_pixels": 0,
            "mismatched_channels": 0, "alpha_mismatches": 0,
            "max_channel_error": 0, "mean_absolute_error": 0.0,
            "extent": None,
            "channel_errors": [
                {"channel": name, "mismatched_pixels": 0, "max_error": 0}
                for name in ("red", "green", "blue", "alpha")],
            "selected_pixels": [], "exact": True,
        }
    difference = np.abs(expected.astype(np.int16) - observed.astype(np.int16))
    per_pixel = difference.max(axis=2)
    mismatched = per_pixel != 0
    mismatch_count = int(np.count_nonzero(mismatched))
    extent = None
    if mismatch_count:
        rows = np.flatnonzero(mismatched.any(axis=1))
        columns = np.flatnonzero(mismatched.any(axis=0))
        top, bottom = int(rows[0]), int(rows[-1])
        left, right = int(columns[0]), int(columns[-1])
        extent = {"x": left, "y": top, "width": right - left + 1,
                  "height": bottom - top + 1}
    channel_errors = [
        {"channel": name,
         "mismatched_pixels": int(np.count_nonzero(difference[:, :, index])),
         "max_error": int(difference[:, :, index].max())}
        for index, name in enumerate(("red", "green", "blue", "alpha"))]
    selected_pixels = []
    for row in range(height):
        for column in np.flatnonzero(mismatched[row]):
            selected_pixels.append({
                "x": int(column), "y": int(row),
                "reference": expected[row, column].tolist(),
                "actual": observed[row, column].tolist()})
            if len(selected_pixels) >= 8:
                break
        if len(selected_pixels) >= 8:
            break
    return {
        "pixels": int(width * height),
        "mismatched_pixels": mismatch_count,
        "mismatched_channels": int(np.count_nonzero(difference)),
        "alpha_mismatches": int(np.count_nonzero(difference[:, :, 3])),
        "max_channel_error": int(difference.max()),
        "mean_absolute_error": float(difference.mean()),
        "extent": extent,
        "channel_errors": channel_errors,
        "selected_pixels": selected_pixels,
        "exact": mismatch_count == 0,
    }


def compare_files(reference: Path, actual: Path, *, width: int, height: int,
                  reference_layout: str, reference_origin: str,
                  actual_layout: str, actual_origin: str) -> dict:
    return compare_pixels(reference.read_bytes(), actual.read_bytes(),
                          width=width, height=height,
                          reference_layout=reference_layout,
                          reference_origin=reference_origin,
                          actual_layout=actual_layout,
                          actual_origin=actual_origin)


def _observation_identity(key: tuple) -> dict:
    operation, kind, index, level = key
    return ({"operation": operation, "texture": index, "level": level} if kind else
            {"operation": operation, "target": index})


def _manifest_records(manifest: dict, *,
                      require_completed: bool) -> tuple[dict, list[str]]:
    """Validate one observation manifest's metadata without reading payloads.

    Payloads are admitted and hashed once during comparison, so a dense
    schedule never retains every full-frame image in memory at the same time.
    """
    problems: list[str] = []
    if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
        return {}, ["observation manifest is not format_version 1"]
    execution = manifest.get("execution")
    if require_completed and execution != "completed":
        problems.append(
            f"candidate execution did not complete: {execution!r}")
    if not require_completed and execution not in (None, "completed", "reference"):
        problems.append(f"reference execution is not valid: {execution!r}")
    stop_after = manifest.get("stop_after")
    if stop_after is not None and (type(stop_after) is not int or stop_after < 0):
        problems.append("observation manifest has an invalid replay bound")
        stop_after = None
    observations = manifest.get("observations")
    if not isinstance(observations, list):
        return {}, ["observation manifest has no observations array"]
    records: dict[tuple, dict] = {}
    previous = None
    for index, record in enumerate(observations):
        if not isinstance(record, dict):
            problems.append(f"observation {index} is not an object")
            continue
        operation = record.get("operation")
        is_texture = "texture" in record
        target = record.get("texture" if is_texture else "target")
        level = record.get("level", None if is_texture else 0)
        width = record.get("width")
        height = record.get("height")
        layout = record.get("layout")
        origin = record.get("origin")
        digest = record.get("sha256")
        relative = record.get("file")
        if (type(operation) is not int or type(target) is not int
                or operation < 0 or target < 0 or type(level) is not int or level < 0
                or (is_texture and "target" in record) or (not is_texture and "level" in record)):
            problems.append(f"observation {index} has no integer identity")
            continue
        if (type(width) is not int or type(height) is not int
                or width <= 0 or height <= 0):
            problems.append(f"observation {operation}:{target} has no valid extent")
            continue
        if layout not in ("RGBA8", "BGRA8"):
            problems.append(f"observation {operation}:{target} has an invalid layout")
            continue
        if origin not in ("lower_left", "top_left"):
            problems.append(f"observation {operation}:{target} has an invalid origin")
            continue
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            problems.append(f"observation {operation}:{target} has no valid digest")
            continue
        if not isinstance(relative, str) or not relative:
            problems.append(f"observation {operation}:{target} has no payload path")
            continue
        key = (operation, is_texture, target, level)
        if previous is not None and key <= previous:
            problems.append(
                f"observation {operation}:{target} is duplicated or out of order")
            continue
        if stop_after is not None and operation > stop_after:
            problems.append(
                f"observation {operation}:{target} is beyond the declared replay bound")
            continue
        previous = key
        records[key] = record
    return records, problems


def compare_observations(reference: dict, candidate: dict, *,
                         reference_dir: Path, candidate_dir: Path,
                         first_operation: int = 0,
                         operation_count: int | None = None,
                         established: bool = False) -> dict:
    """Compare ordered observation manifests exactly and fail closed.

    The identity is the operation and resolved resource level. A match requires an admitted reference
    and candidate payload, a completed candidate execution, matching metadata
    and an exact image. Missing, invalid, duplicate, unexpected and incompatible
    evidence is reported separately from pixel divergence. The verified prefix
    is contiguous coverage from `first_operation`; a matching sparse observation
    never asserts that the unobserved operations in between were verified.
    """
    expected, expected_problems = _manifest_records(
        reference, require_completed=False)
    actual, actual_problems = _manifest_records(
        candidate, require_completed=True)
    problems = expected_problems + actual_problems
    def identity(value: object) -> str | None | bool:
        if value is None:
            return None
        return value if isinstance(value, str) and re.fullmatch(
            r"[0-9a-f]{64}", value) else False

    expected_input = identity(reference.get("input_sha256")
                              if isinstance(reference, dict) else None)
    actual_input = identity(candidate.get("input_sha256")
                            if isinstance(candidate, dict) else None)
    if expected_input is False or actual_input is False:
        problems.append("an observation manifest has a malformed workload identity")
        correspondence = "malformed"
    elif expected_input is not None and actual_input is not None:
        if expected_input != actual_input:
            problems.append("the observation manifests describe different workloads")
            correspondence = "mismatched"
        else:
            correspondence = "matched"
    elif expected_input is not None or actual_input is not None:
        correspondence = "declared-only"
    else:
        correspondence = "undeclared"
    if type(first_operation) is not int or first_operation < 0:
        problems.append("the declared reconstruction boundary is invalid")
        first_operation = 0
    if operation_count is not None and (
            type(operation_count) is not int or operation_count <= first_operation):
        problems.append("the declared operation count is invalid")
        operation_count = None
    def declared_stop(manifest: object) -> int | None:
        value = manifest.get("stop_after") if isinstance(manifest, dict) else None
        return value if type(value) is int and value >= 0 else None
    reference_stop = declared_stop(reference)
    candidate_stop = declared_stop(candidate)
    reference_may_extend = False
    bounds_valid = True
    if operation_count is not None:
        if reference_stop is not None and operation_count - 1 > reference_stop:
            problems.append("the declared operation count exceeds the reference replay bound")
            bounds_valid = False
        if candidate_stop is not None and operation_count - 1 > candidate_stop:
            problems.append("the declared operation count exceeds the candidate replay bound")
            bounds_valid = False
    if reference_stop != candidate_stop:
        if (candidate_stop is None or
                (reference_stop is not None and reference_stop < candidate_stop)):
            problems.append("the observation manifests describe different replay bounds")
            bounds_valid = False
        elif operation_count is None:
            problems.append(
                "a bounded replay comparison requires an explicit operation count")
            bounds_valid = False
        elif bounds_valid:
            reference_may_extend = True
    def in_domain(key: tuple[int, int]) -> bool:
        return (key[0] >= first_operation and
                (operation_count is None or key[0] < operation_count))
    for label, records in (("reference", expected), ("candidate", actual)):
        problems.extend(
            f"{label} observation {_observation_identity(key)} is outside the "
            "declared reconstruction domain"
            for key in records
            if not in_domain(key) and not (
                label == "reference" and reference_may_extend and
                operation_count is not None and key[0] >= operation_count))
    keys = [key for key in expected if in_domain(key)]
    if not keys:
        problems.append(
            "the reference observation set is empty in the declared comparison domain")
    missing = [key for key in keys if key not in actual]
    unexpected = [key for key in actual
                  if key not in expected or not in_domain(key)]
    invalid: list[dict] = []
    incompatible: list[dict] = []
    comparisons: list[dict] = []
    matched: list[tuple] = []
    first_divergence: dict | None = None
    first_gap: dict | None = None

    def note_gap(kind: str, resource: dict, **fields) -> None:
        nonlocal first_gap
        if first_gap is None:
            first_gap = {"kind": kind, **resource, **fields}

    for key in keys:
        resource = _observation_identity(key)
        if key in missing:
            note_gap("missing", resource)
            continue
        observed = expected[key]
        candidate_record = actual[key]
        fields = ("width", "height")
        mismatch = [field for field in fields
                    if observed.get(field) != candidate_record.get(field)]
        if mismatch:
            incompatible.append({**resource, "fields": mismatch})
            note_gap("incompatible", resource, fields=mismatch)
            continue
        try:
            expected_bytes = verified_file(
                reference_dir, str(observed["file"]),
                observed["width"] * observed["height"] * 4, observed["sha256"])
            actual_bytes = verified_file(
                candidate_dir, str(candidate_record["file"]),
                observed["width"] * observed["height"] * 4,
                candidate_record["sha256"])
        except EvidenceError as error:
            invalid.append({**resource, "reason": str(error)})
            note_gap("invalid", resource, reason=str(error))
            continue
        try:
            statistics = compare_pixels(
                expected_bytes, actual_bytes,
                width=observed["width"], height=observed["height"],
                reference_layout=observed["layout"],
                reference_origin=observed["origin"],
                actual_layout=candidate_record["layout"],
                actual_origin=candidate_record["origin"])
        except ValueError as error:
            incompatible.append({**resource, "fields": [str(error)]})
            note_gap("incompatible", resource, fields=[str(error)])
            continue
        comparisons.append({**resource, "statistics": statistics,
                            "reference_sha256": observed["sha256"],
                            "candidate_sha256": candidate_record["sha256"]})
        if statistics["exact"]:
            matched.append(key)
        elif first_divergence is None:
            first_divergence = {
                "kind": "divergent", **resource,
                "differing_pixels": statistics["mismatched_pixels"],
                "max_channel_error": statistics["max_channel_error"],
                "extent": statistics["extent"],
                "reference_sha256": observed["sha256"],
                "candidate_sha256": candidate_record["sha256"],
            }
    # A verified prefix requires coverage from the reconstruction boundary:
    # every operation in the range must have at least one expected observation
    # and every expected observation there must have matched exactly.
    by_operation: dict[int, list[tuple]] = {}
    for key in keys:
        by_operation.setdefault(key[0], []).append(key)
    matched_set = set(matched)
    verified: list[int] = []
    operation = first_operation
    while operation in by_operation and all(
            key in matched_set for key in by_operation[operation]):
        verified.append(operation)
        operation += 1
    last_operation = (operation_count - 1 if operation_count is not None
                      else (max(by_operation) if by_operation else first_operation))
    problems.extend(
        f"observation at operation {entry['operation']} is not admitted: "
        f"{entry['reason']}" for entry in invalid)
    unobserved: list[dict] = []
    cursor = first_operation
    for operation in sorted(by_operation):
        if operation > cursor:
            unobserved.append({"first_operation": cursor,
                               "last_operation": operation - 1})
        cursor = max(cursor, operation + 1)
    if operation_count is not None and last_operation >= cursor:
        unobserved.append({"first_operation": cursor,
                           "last_operation": last_operation})
    evidence_gap = bool(problems or first_gap or missing or unexpected or
                        incompatible or invalid)
    schedule_valid = not evidence_gap
    status = ("incomplete" if evidence_gap
              else "divergent" if first_divergence is not None
              else "exact")
    return {
        "status": status,
        "exact": status == "exact",
        "correspondence": {
            "workload": correspondence,
            "provenance": ("established" if established and correspondence == "matched"
                           else "declared" if correspondence == "matched"
                           else "unestablished")},
        "observations": len(keys),
        "matched_observations": [
            _observation_identity(key) for key in matched],
        "verified_prefix": ({
            "first_operation": first_operation,
            "last_operation": verified[-1],
        } if (verified and schedule_valid and correspondence == "matched"
              and established) else None),
        "first_observed_divergence": first_divergence,
        "first_evidence_gap": first_gap,
        "missing": [_observation_identity(key) for key in missing],
        "invalid": invalid,
        "unexpected": [_observation_identity(key) for key in unexpected],
        "incompatible": incompatible,
        "duplicate_or_malformed": problems,
        "unobserved_intervals": unobserved,
        "comparisons": comparisons,
    }


def _live_pixels(reference, actual):
    expected_bytes, expected = reference
    actual_bytes, observed = actual
    for field in ("width", "height", "format", "kind"):
        if expected.get(field) != observed.get(field):
            raise EvidenceError(f"the live observations disagree on {field}")
    return compare_pixels(
        expected_bytes, actual_bytes, width=expected["width"], height=expected["height"],
        reference_layout=expected["layout"], reference_origin=expected["origin"],
        actual_layout=observed["layout"], actual_origin=observed["origin"])


def _stable_frames(reference, originals, held_out, actual, minimum_percent):
    def pixels(item):
        data, info = item
        return canonical_pixels(data, **{key: info[key] for key in
                                        ("width", "height", "layout", "origin")})

    baseline = pixels(reference)
    stable = np.ones(baseline.shape[:2], dtype=bool)
    for original in originals:
        stable &= np.all(baseline == pixels(original), axis=2)
    count = int(stable.sum())
    percent = 100 * count / stable.size

    def agreement(item):
        mismatches = int(np.count_nonzero(stable & np.any(baseline != pixels(item), axis=2)))
        return {"mismatching_pixels": mismatches, "matching_pixels": count - mismatches,
                "exact": mismatches == 0 if count else None,
                "agreement_percent": 100 * (count - mismatches) / count if count else None}

    candidate = agreement(actual)
    independent = agreement(held_out)
    status = ("insufficient_reference" if not count or percent < minimum_percent
              else "unstable_held_out" if independent["mismatching_pixels"]
              else "divergent" if candidate["mismatching_pixels"]
              else "exact_within_stable_region")
    return {"pixels": stable.size, "stable_pixels": count, "stable_percent": percent,
            "minimum_stable_percent": minimum_percent, "status": status,
            "candidate": candidate, "held_out": independent}


def _reviewed_frames(args) -> dict:
    from tools.capture import CaptureError, verified_frame

    extra = getattr(args, "stability_reference", None) or []
    held_path = getattr(args, "held_out", None)
    threshold = getattr(args, "minimum_stable_percent", None)
    stability = bool(extra or held_path is not None or threshold is not None)
    minimum = 10.0 if threshold is None else threshold
    if stability and (not 1 <= len(extra) <= 7 or held_path is None or not 0 < minimum <= 100):
        raise EvidenceError("stability comparison needs 2–8 original references, one held-out original, "
                            "and a minimum stable percentage greater than zero and at most 100")
    try:
        reference = verified_frame(args.reference, role="original" if stability else "reference")
        actual = verified_frame(args.actual, role="actual")
        originals = [verified_frame(path, role="original") for path in extra]
        held = verified_frame(held_path, role="original") if stability else None
    except CaptureError as error:
        raise EvidenceError(str(error)) from error
    expected, observed = reference[1], actual[1]
    inputs = [reference, actual, *originals, *([held] if held else [])]
    if any(len({item[1][key] for item in inputs}) != len(inputs)
           for key in ("acquisition", "launch_sha256")):
        raise EvidenceError("live comparison requires independent acquisitions and launch receipts")
    anchor = expected.get("anchor")
    paired = bool(anchor and all(item[1].get("anchor") == anchor for item in inputs))
    if any(item[1].get("anchor") is not None for item in inputs) and not paired:
        reasons = [f"{role} clear witness rejected: {frame['clear_witness_rejection']}"
                   for role, frame in (("reference", expected), ("actual", observed))
                   if frame.get("clear_witness_rejection")]
        detail = f" ({'; '.join(reasons)})" if reasons else ""
        raise EvidenceError(f"the acquisitions do not witness the same rendering situation{detail}")
    if stability and (not paired or expected.get("kind") != "frame" or
                      observed["mode"] not in ("gl-live", "metal-live")):
        raise EvidenceError("stability comparison needs a matching anchored reconstructed GL or Metal frame")
    for role, frame in (("reference", expected), ("actual", observed)):
        for field in ("width", "height", "layout", "origin"):
            given = getattr(args, field if field in ("width", "height") else f"{role}_{field}")
            if given is not None and given != frame[field]:
                raise EvidenceError(f"the supplied {role} {field} disagrees with its witness")
    result = dict(_live_pixels(reference, actual), reference=expected, actual=observed,
                  correspondence={"acquisition": "verified",
                                  "execution_boundary": "matched" if paired else "unestablished",
                                  "boundary": anchor if paired else None,
                                  "scene_inputs": "unestablished"})
    try:
        from validation.function_compare import gpu_effect_record
        evidence = gpu_effect_record(args.reference, args.actual, expected, observed,
                                     pixel_exact=bool(result["exact"]))
    except (ImportError, AttributeError):
        evidence = None
    if evidence is not None:
        result["gpu_effect"] = evidence
        if evidence.get("input_correspondence") == "matched":
            result["correspondence"]["scene_inputs"] = "matched"
    elif expected.get("clear_witness_rejection") or observed.get("clear_witness_rejection"):
        result["clear_witness_rejection"] = {
            "reference": expected.get("clear_witness_rejection"),
            "actual": observed.get("clear_witness_rejection"),
        }
    if stability:
        full_images = [dict(_live_pixels(reference, item), observation=item[1])
                       for item in (*originals, held)]
        result["unmasked"] = {"reference_runs": full_images[:-1], "held_out": full_images[-1]}
        result["stability"] = _stable_frames(reference, originals, held, actual, minimum)
        result["ensemble_exact"] = all(item["exact"] for item in full_images)
    return result


def _reviewed_revision(revision: str) -> None:
    root = str(REPO_ROOT)
    if (artifacts._git_observation(root, "rev-parse", "HEAD") != revision or
            artifacts._git_observation(root, "status", "--porcelain", "--",
                                       "tools", "docs/knowledge/target.json") != ""):
        raise RuntimeError("the reviewed framebuffer comparator revision is unavailable or changed")


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        description="Compare two images or two ordered observation manifests exactly.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reference", type=Path)
    mode.add_argument("--reference-manifest", type=Path,
                      help="reference observations.json; payloads are relative to it")
    parser.add_argument("--actual", type=Path)
    parser.add_argument("--actual-manifest", type=Path,
                        help="candidate observations.json; payloads are relative to it")
    parser.add_argument("--reviewed-frames", metavar="REVISION")
    parser.add_argument("--stability-reference", type=Path, action="append")
    parser.add_argument("--held-out", type=Path)
    parser.add_argument("--minimum-stable-percent", type=float)
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--reference-layout")
    parser.add_argument("--reference-origin")
    parser.add_argument("--actual-layout")
    parser.add_argument("--actual-origin")
    parser.add_argument("--first-operation", type=int)
    parser.add_argument("--operation-count", type=int)
    arguments = parser.parse_args(argv)

    def reject_mixed(*names_and_values) -> None:
        mixed = [name for name, value in names_and_values if value is not None]
        if mixed:
            parser.error("the selected comparison mode does not accept "
                         + ", ".join(mixed))

    if arguments.reviewed_frames is None:
        reject_mixed(("--stability-reference", arguments.stability_reference),
                     ("--held-out", arguments.held_out),
                     ("--minimum-stable-percent", arguments.minimum_stable_percent))
    try:
        if arguments.reference_manifest is not None:
            if arguments.actual_manifest is None:
                parser.error("--reference-manifest requires --actual-manifest")
            reject_mixed(
                ("--reviewed-frames", arguments.reviewed_frames),
                ("--actual", arguments.actual),
                ("--width", arguments.width),
                ("--height", arguments.height),
                ("--reference-layout", arguments.reference_layout),
                ("--reference-origin", arguments.reference_origin),
                ("--actual-layout", arguments.actual_layout),
                ("--actual-origin", arguments.actual_origin))
            reference_dir = arguments.reference_manifest.parent
            candidate_dir = arguments.actual_manifest.parent
            result = compare_observations(
                json.loads(arguments.reference_manifest.read_text()),
                json.loads(arguments.actual_manifest.read_text()),
                reference_dir=reference_dir, candidate_dir=candidate_dir,
                first_operation=(arguments.first_operation
                                 if arguments.first_operation is not None else 0),
                operation_count=arguments.operation_count)
            exact = result["status"] == "exact"
        else:
            if arguments.actual is None:
                parser.error("--reference requires --actual")
            reject_mixed(
                ("--actual-manifest", arguments.actual_manifest),
                ("--first-operation", arguments.first_operation),
                ("--operation-count", arguments.operation_count))
            if arguments.reviewed_frames is not None:
                _reviewed_revision(arguments.reviewed_frames)
                result = _reviewed_frames(arguments)
                _reviewed_revision(arguments.reviewed_frames)
                result["comparator_revision"] = arguments.reviewed_frames
            else:
                if arguments.width is None or arguments.height is None:
                    parser.error("image comparison requires --width and --height")
                result = compare_files(
                    arguments.reference, arguments.actual,
                    width=arguments.width, height=arguments.height,
                    reference_layout=arguments.reference_layout or "BGRA8",
                    reference_origin=arguments.reference_origin or "lower_left",
                    actual_layout=arguments.actual_layout or "BGRA8",
                    actual_origin=arguments.actual_origin or "lower_left")
            exact = result["exact"]
        result.update(diagnostic=True, source=artifacts.source(str(REPO_ROOT)))
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if exact else 1
    except (EvidenceError, ValueError, FileNotFoundError, IsADirectoryError,
            NotADirectoryError) as refused:
        print(f"compare: {refused}", file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as error:
        return unavailable(error)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
