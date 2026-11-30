"""Exact image comparison.

One implementation, used by development replay and by independent
qualification. Both inputs are decoded from their declared byte layout and row
origin into canonical top-left RGBA8 before comparison, so a difference in
either is a difference in the image, never in the file convention.
"""

from __future__ import annotations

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


def changed_pixels(before: bytes, after: bytes, *, width: int, height: int,
                   layout: str, origin: str) -> int:
    """Count pixels whose canonical values differ between two observed images."""
    first = canonical_pixels(before, width=width, height=height, layout=layout,
                             origin=origin)
    second = canonical_pixels(after, width=width, height=height, layout=layout,
                              origin=origin)
    return int(np.count_nonzero(np.any(first != second, axis=2)))


def compare_files(reference: Path, actual: Path, *, width: int, height: int,
                  reference_layout: str, reference_origin: str,
                  actual_layout: str, actual_origin: str) -> dict:
    return compare_pixels(reference.read_bytes(), actual.read_bytes(),
                          width=width, height=height,
                          reference_layout=reference_layout,
                          reference_origin=reference_origin,
                          actual_layout=actual_layout,
                          actual_origin=actual_origin)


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
