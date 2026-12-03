"""Exact image comparison.

One implementation, used by development replay and by independent
qualification. Both inputs are decoded from their declared byte layout and row
origin into canonical top-left RGBA8 before comparison, so a difference in
either is a difference in the image, never in the file convention.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np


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
    difference = np.abs(expected.astype(np.int16) - observed.astype(np.int16))
    per_pixel = difference.max(axis=2)
    mismatched_pixels = int(np.count_nonzero(per_pixel))
    return {
        "pixels": int(width * height),
        "mismatched_pixels": mismatched_pixels,
        "mismatched_channels": int(np.count_nonzero(difference)),
        "alpha_mismatches": int(np.count_nonzero(difference[:, :, 3])),
        "max_channel_error": int(difference.max()),
        "mean_absolute_error": float(difference.mean()),
        "exact": mismatched_pixels == 0,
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


def _manifest_records(manifest: dict, directory: Path) -> tuple[dict, list[str]]:
    """Index one observation manifest by (operation, target) and verify files."""
    problems: list[str] = []
    if not isinstance(manifest, dict) or manifest.get("format_version") != 1:
        return {}, ["observation manifest is not format_version 1"]
    observations = manifest.get("observations")
    if not isinstance(observations, list):
        return {}, ["observation manifest has no observations array"]
    records: dict[tuple[int, int], dict] = {}
    for index, record in enumerate(observations):
        if not isinstance(record, dict):
            problems.append(f"observation {index} is not an object")
            continue
        operation = record.get("operation")
        target = record.get("target")
        if (not isinstance(operation, int) or isinstance(operation, bool) or
                not isinstance(target, int) or isinstance(target, bool)):
            problems.append(f"observation {index} has no integer identity")
            continue
        key = (operation, target)
        if key in records:
            problems.append(f"duplicate observation {operation}:{target}")
            continue
        records[key] = record
        path = directory / str(record.get("file"))
        try:
            data = path.read_bytes()
        except OSError as error:
            problems.append(f"observation {operation}:{target} is unreadable: {error}")
            continue
        if record.get("sha256") != hashlib.sha256(data).hexdigest():
            problems.append(
                f"observation {operation}:{target} does not match its digest")
    return records, problems


def compare_observations(reference: dict, candidate: dict, *,
                         reference_dir: Path, candidate_dir: Path) -> dict:
    """Compare ordered observation manifests exactly.

    The identity is (operation, target). Missing, duplicate, unexpected and
    incompatible observations are reported separately from pixel divergence.
    The first divergence is the earliest reference observation that is absent
    or not exact; the verified prefix is the contiguous reference prefix before
    it. Sparse schedules report the interval rather than a single operation.
    """
    expected, expected_problems = _manifest_records(reference, reference_dir)
    actual, actual_problems = _manifest_records(candidate, candidate_dir)
    problems = expected_problems + actual_problems
    keys = sorted(expected)
    unexpected = sorted(set(actual) - set(expected))
    missing = sorted(set(expected) - set(actual))
    incompatible: list[dict] = []
    comparisons: list[dict] = []
    first_divergence: dict | None = None
    verified: list[tuple[int, int]] = []
    for key in keys:
        operation, target = key
        if first_divergence is not None:
            break
        if key in missing:
            first_divergence = {"kind": "missing", "operation": operation,
                                "target": target}
            break
        observed = expected[key]
        candidate_record = actual[key]
        # Byte order and row origin are file conventions: the one exact
        # comparator normalises both. Only the image identity, extent and the
        # declared identity must agree.
        fields = ("width", "height")
        mismatch = [field for field in fields
                    if observed.get(field) != candidate_record.get(field)]
        if mismatch:
            incompatible.append({"operation": operation, "target": target,
                                 "fields": mismatch})
            first_divergence = {"kind": "incompatible",
                                "operation": operation, "target": target,
                                "fields": mismatch}
            break
        try:
            expected_bytes = (reference_dir / str(observed["file"])).read_bytes()
            actual_bytes = (candidate_dir / str(candidate_record["file"])).read_bytes()
        except OSError as error:
            problems.append(f"observation {operation}:{target} is unreadable: {error}")
            first_divergence = {"kind": "unreadable", "operation": operation,
                                "target": target}
            break
        try:
            statistics = compare_pixels(
                expected_bytes, actual_bytes,
                width=observed["width"], height=observed["height"],
                reference_layout=observed["layout"],
                reference_origin=observed["origin"],
                actual_layout=candidate_record["layout"],
                actual_origin=candidate_record["origin"])
        except ValueError as error:
            incompatible.append({"operation": operation, "target": target,
                                 "fields": [str(error)]})
            first_divergence = {"kind": "incompatible",
                                "operation": operation, "target": target,
                                "fields": [str(error)]}
            break
        comparisons.append({"operation": operation, "target": target,
                            "statistics": statistics,
                            "reference_sha256": observed["sha256"],
                            "candidate_sha256": candidate_record["sha256"]})
        if not statistics["exact"]:
            first_divergence = {
                "kind": "divergent", "operation": operation, "target": target,
                "differing_pixels": statistics["mismatched_pixels"],
                "max_channel_error": statistics["max_channel_error"],
                "reference_sha256": observed["sha256"],
                "candidate_sha256": candidate_record["sha256"],
            }
            break
        verified.append(key)
    status = ("incomplete" if problems or missing or unexpected or incompatible
              else "divergent" if first_divergence is not None
              else "exact")
    unobserved = []
    for previous, following in zip(keys, keys[1:]):
        if following[0] > previous[0] + 1:
            unobserved.append({"after_operation": previous[0],
                               "before_operation": following[0]})
    return {
        "status": status,
        "exact": status == "exact",
        "observations": len(keys),
        "verified_prefix": ({
            "first_operation": verified[0][0],
            "last_operation": verified[-1][0],
        } if verified else None),
        "first_divergence": first_divergence,
        "missing": [{"operation": operation, "target": target}
                    for operation, target in missing],
        "unexpected": [{"operation": operation, "target": target}
                       for operation, target in unexpected],
        "duplicate_or_unreadable": problems,
        "incompatible": incompatible,
        "unobserved_intervals": unobserved,
        "comparisons": comparisons,
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Compare two rendered images exactly.")
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--actual", required=True, type=Path)
    parser.add_argument("--width", required=True, type=int)
    parser.add_argument("--height", required=True, type=int)
    parser.add_argument("--reference-layout", default="BGRA8")
    parser.add_argument("--reference-origin", default="lower_left")
    parser.add_argument("--actual-layout", default="BGRA8")
    parser.add_argument("--actual-origin", default="top_left")
    arguments = parser.parse_args(argv)
    result = compare_files(
        arguments.reference, arguments.actual,
        width=arguments.width, height=arguments.height,
        reference_layout=arguments.reference_layout,
        reference_origin=arguments.reference_origin,
        actual_layout=arguments.actual_layout,
        actual_origin=arguments.actual_origin)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["exact"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
