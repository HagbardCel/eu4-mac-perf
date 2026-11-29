"""Normalized logical-frame differential comparison (PR 3).

The two backends legitimately differ in extent (HiDPI) and row origin.  This
module performs exactly one declared normalization per side -- BGRA->RGBA,
row-origin decode, and (when allowed by policy) an integer area downscale to
the logical extent -- then reports full metrics even when the policy passes.
It does not use image similarity to decide alignment.
"""

from __future__ import annotations

import json
from pathlib import Path

from automation import gfx_frame_pixels
from automation.gfx_artifacts import sha256_bytes, sha256_file as _sha256

try:
    import numpy as np
except Exception:  # noqa: BLE001
    np = None

SCHEMA = "gfx-frame-diff/v1"
POLICIES = ("exact", "tolerant", "diagnostic")
PASS = "pass"
FAIL = "fail"
UNVERIFIED = "unverified"
DIAGNOSTIC = "diagnostic"


class CompareError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(kind if not detail else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def _require_numpy():
    if np is None:
        raise CompareError("unavailable", "numpy is required for frame comparison")


def decode_frame(payload: bytes, width: int, height: int, *, origin: str,
                 pixel_format: str = "BGRA8") -> "np.ndarray":
    """Decode one tightly packed frame into top-left RGBA8."""
    _require_numpy()
    if pixel_format not in ("BGRA8", "RGBA8"):
        raise CompareError("format", f"unsupported pixel format: {pixel_format}")
    if width <= 0 or height <= 0:
        raise CompareError("extent", "frame extent must be positive")
    if len(payload) != width * height * 4:
        raise CompareError("payload", "frame payload does not match its extent")
    if origin not in ("lower_left", "top_left"):
        raise CompareError("origin", f"unsupported origin: {origin}")
    packed = gfx_frame_pixels.canonical_rgba(payload, width, height, pixel_format, origin)
    return np.frombuffer(packed, dtype=np.uint8).reshape(height, width, 4).copy()


def load_frame(path: Path, width: int, height: int, *, origin: str,
               pixel_format: str = "BGRA8", expected_sha256: str | None = None) -> "np.ndarray":
    path = Path(path)
    try:
        payload = path.read_bytes()
    except OSError as exc:
        raise CompareError("unreadable", str(exc)) from exc
    if expected_sha256 and sha256_bytes(payload) != expected_sha256:
        raise CompareError("digest", "frame digest does not match its declaration")
    return decode_frame(payload, width, height, origin=origin,
                        pixel_format=pixel_format)


def downscale_area(image: "np.ndarray", scale: int) -> "np.ndarray":
    _require_numpy()
    if type(scale) is not int or scale < 1:
        raise CompareError("scale", "scale must be a positive integer")
    if scale == 1:
        return image
    height, width, channels = image.shape
    if height % scale or width % scale:
        raise CompareError("scale", "extent is not divisible by the declared scale")
    reduced = image.reshape(height // scale, scale, width // scale, scale, channels)
    return np.rint(reduced.mean(axis=(1, 3))).astype(np.uint8)


def normalize_candidate(reference: "np.ndarray", candidate: "np.ndarray",
                        *, policy: dict, candidate_meta: dict) -> tuple["np.ndarray", dict]:
    """Bring the candidate to the reference's logical extent, with provenance."""
    _require_numpy()
    ref_h, ref_w = reference.shape[:2]
    cand_h, cand_w = candidate.shape[:2]
    normalization = {
        "reference_extent": [ref_w, ref_h],
        "candidate_extent": [cand_w, cand_h],
        "scale": 1,
        "method": "none",
        "allowed": True,
        "origin": {
            "reference": "top_left_after_decode",
            "candidate": "top_left_after_decode",
        },
    }
    if (cand_w, cand_h) == (ref_w, ref_h):
        return candidate, normalization
    if cand_w % ref_w or cand_h % ref_h or cand_w // ref_w != cand_h // ref_h:
        normalization["allowed"] = False
        raise CompareError("extent", "candidate is not an integer multiple of the logical extent")
    scale = cand_w // ref_w
    if scale not in (2, 3, 4):
        normalization["allowed"] = False
        raise CompareError("extent", f"unsupported candidate scale: {scale}")
    if not policy.get("allow_scale_normalization", True):
        normalization["allowed"] = False
        raise CompareError(
            "scale", "policy does not allow scale normalization; candidate must be logical"
        )
    normalization["scale"] = scale
    normalization["method"] = f"area_average_downscale_x{scale}"
    return downscale_area(candidate, scale), normalization


def _region(image: "np.ndarray", rect: list[int]) -> "np.ndarray":
    y0, y1, x0, x1 = rect
    return image[y0:y1, x0:x1, :]


def _gray(image: "np.ndarray") -> "np.ndarray":
    return image[:, :, :3].astype(np.float32).mean(axis=2)


def _edge(image: "np.ndarray") -> "np.ndarray":
    gray = _gray(image)
    dy = np.abs(np.diff(gray, axis=0))
    dx = np.abs(np.diff(gray, axis=1))
    height = min(dy.shape[0], dx.shape[0])
    width = min(dy.shape[1], dx.shape[1])
    return (dy[:height, :width] + dx[:height, :width]) / 2.0


def _correlation(left: "np.ndarray", right: "np.ndarray") -> float | None:
    a = left.reshape(-1).astype(np.float32)
    b = right.reshape(-1).astype(np.float32)
    if a.size == 0 or b.size != a.size:
        return None
    a = a - a.mean()
    b = b - b.mean()
    denominator = float(np.sqrt((a * a).sum() * (b * b).sum()))
    if denominator == 0.0:
        return None
    return float((a * b).sum() / denominator)


def _delta_metrics(delta: "np.ndarray", tolerance: int) -> tuple:
    per_pixel = delta.max(axis=2)
    mask = per_pixel > tolerance
    pixels = int(per_pixel.size)
    mismatched = int(mask.sum())
    maximum = int(per_pixel.max()) if pixels else 0
    mean = float(delta.mean()) if pixels else 0.0
    return mask, pixels, mismatched, maximum, mean


def _region_stats(reference: "np.ndarray", candidate: "np.ndarray",
                  delta: "np.ndarray", rect: list[int], tolerance: int, *,
                  mirror_check: bool) -> dict:
    ref, cand = _region(reference, rect), _region(candidate, rect)
    _, pixels, mismatched, maximum, normal_mae = _delta_metrics(
        _region(delta, rect), tolerance)
    result = {
        "rect": rect,
        "pixels": pixels,
        "mismatched_pixels": mismatched,
        "mismatched_fraction": round(mismatched / pixels, 6) if pixels else 0.0,
        "max_channel_error": maximum,
        "mean_abs_error": round(normal_mae, 6),
        "structural_correlation": None,
        "mirror": {"checked": False},
    }
    ref_edge = _edge(ref)
    cand_edge = _edge(cand)
    correlation = _correlation(ref_edge, cand_edge)
    if correlation is not None:
        result["structural_correlation"] = round(correlation, 6)
    if mirror_check and pixels:
        flipped = cand[:, ::-1, :]
        flipped_delta = np.abs(ref.astype(np.int16) - flipped.astype(np.int16))
        flipped_per_pixel = flipped_delta.max(axis=2)
        flipped_mae = float(flipped_delta.mean())
        flipped_fraction = float((flipped_per_pixel > tolerance).mean())
        mirrored = (
            normal_mae > 0.0
            and flipped_mae < normal_mae * 0.75
            and flipped_fraction + 0.05 < (mismatched / pixels if pixels else 1.0)
        )
        result["mirror"] = {
            "checked": True,
            "normal_mean_abs_error": round(normal_mae, 6),
            "flipped_mean_abs_error": round(flipped_mae, 6),
            "flipped_mismatched_fraction": round(flipped_fraction, 6),
            "mirrored": bool(mirrored),
        }
    return result


def compare_frames(
    reference: "np.ndarray",
    candidate: "np.ndarray",
    *,
    policy: dict,
    regions: dict | None = None,
    candidate_meta: dict | None = None,
) -> dict:
    """Compare two decoded (top-left RGBA) frames and return full metrics."""
    _require_numpy()
    policy_name = policy.get("policy", "exact")
    if policy_name not in POLICIES:
        raise CompareError("policy", f"unknown comparison policy: {policy_name}")
    tolerance = int(policy.get("pixel_tolerance", policy.get("max_channel_error", 0)))
    max_fraction = float(policy.get("max_mismatched_fraction", 0.0))
    max_mean = float(policy.get("max_mean_abs_error", 0.0))
    if not (0 <= tolerance <= 255):
        raise CompareError("policy", "pixel tolerance must be 0..255")
    if reference.shape != candidate.shape:
        raise CompareError("extent", "normalized frames must share an extent")
    _, normalization = normalize_candidate(
        reference, candidate, policy=policy, candidate_meta=candidate_meta or {}
    )
    delta = np.abs(reference.astype(np.int16) - candidate.astype(np.int16))
    mismatched_mask, pixels, mismatched, max_error, mean_error = _delta_metrics(
        delta, tolerance)
    fraction = mismatched / pixels if pixels else 0.0
    per_channel = {}
    for index, name in enumerate(("red", "green", "blue", "alpha")):
        channel = delta[:, :, index]
        per_channel[name] = {
            "max": int(channel.max()) if channel.size else 0,
            "mean": round(float(channel.mean()), 6) if channel.size else 0.0,
            "mismatched_pixels": int((channel > tolerance).sum()),
        }
    if mismatched:
        rows = np.where(mismatched_mask.any(axis=1))[0]
        columns = np.where(mismatched_mask.any(axis=0))[0]
        bbox = [int(rows[0]), int(rows[-1]) + 1, int(columns[0]), int(columns[-1]) + 1]
    else:
        bbox = None

    region_results = {}
    mirrored_regions = []
    region_failures = []
    for name, definition in (regions or {}).items():
        rect = list(definition.get("rect", [0, reference.shape[0], 0, reference.shape[1]]))
        if not (0 <= rect[0] < rect[1] <= reference.shape[0]
                and 0 <= rect[2] < rect[3] <= reference.shape[1]):
            raise CompareError("region", f"region {name} is outside the frame")
        stats = _region_stats(reference, candidate, delta, rect, tolerance,
                              mirror_check=definition.get("mirror_check", True))
        region_policy = str(definition.get("policy", "tolerant"))
        stats["policy"] = region_policy
        region_results[name] = stats
        if stats["mirror"].get("mirrored"):
            mirrored_regions.append(name)
        if region_policy == "ignore":
            continue
        region_failure = None
        if region_policy == "structural":
            minimum = float(definition.get("min_structural_correlation", 0.5))
            correlation = stats.get("structural_correlation")
            if correlation is None or correlation < minimum:
                region_failure = (
                    f"{name}: structural correlation {correlation} < {minimum}")
        else:
            region_tolerance = int(definition.get("max_channel_error", tolerance))
            region_fraction = float(definition.get(
                "max_mismatched_fraction", max_fraction))
            region_mean = float(definition.get("max_mean_abs_error", max_mean))
            if stats["max_channel_error"] > region_tolerance:
                region_failure = (
                    f"{name}: max_channel_error {stats['max_channel_error']} "
                    f"> {region_tolerance}")
            elif stats["mismatched_fraction"] > region_fraction:
                region_failure = (
                    f"{name}: mismatched_fraction {stats['mismatched_fraction']} "
                    f"> {region_fraction}")
            elif stats["mean_abs_error"] > region_mean:
                region_failure = (
                    f"{name}: mean_abs_error {stats['mean_abs_error']} > {region_mean}")
        if region_failure:
            region_failures.append(region_failure)

    would_fail = (
        max_error > tolerance
        or fraction > max_fraction
        or mean_error > max_mean
        or bool(mirrored_regions)
        or bool(region_failures)
    )
    reasons = []
    if max_error > tolerance:
        reasons.append(f"max_channel_error {max_error} > {tolerance}")
    if fraction > max_fraction:
        reasons.append(f"mismatched_fraction {fraction:.6f} > {max_fraction}")
    if mean_error > max_mean:
        reasons.append(f"mean_abs_error {mean_error:.6f} > {max_mean}")
    if mirrored_regions:
        reasons.append("horizontal mirroring suspected in: " + ", ".join(mirrored_regions))
    reasons.extend(region_failures)
    if policy_name == "diagnostic":
        status = DIAGNOSTIC
    elif would_fail:
        status = FAIL
    else:
        status = PASS
    exact_qualified = (
        policy_name == "exact"
        and normalization["scale"] == 1
        and normalization["method"] == "none"
    )
    if policy_name == "exact" and normalization["scale"] > 1:
        if would_fail:
            # A genuine difference remains a difference even though exact
            # pixel equality cannot be qualified through a resample.
            status = FAIL
            reasons.append(
                "exact pixel equality is unqualified after scale normalization"
            )
        else:
            status = UNVERIFIED
            reasons.append(
                "exact policy cannot treat a scale-normalized candidate as bit-identical"
            )
    worst = None
    if region_results:
        worst = max(
            region_results,
            key=lambda name: (region_results[name]["mismatched_fraction"],
                              region_results[name]["mean_abs_error"]),
        )
    return {
        "schema": SCHEMA,
        "status": status,
        "policy": policy_name,
        "would_fail": would_fail,
        "pixel_verdict": "different" if would_fail else "equal",
        "exact_qualified": bool(exact_qualified),
        "region_failures": region_failures,
        "reasons": reasons,
        "normalization": normalization,
        "statistics": {
            "pixels": pixels,
            "mismatched_pixels": mismatched,
            "mismatched_fraction": round(fraction, 6),
            "max_channel_error": max_error,
            "mean_abs_error": round(mean_error, 6),
            "per_channel": per_channel,
            "alpha_mismatched_pixels": per_channel["alpha"]["mismatched_pixels"],
            "difference_bbox": bbox,
            "tolerance": tolerance,
            "max_mismatched_fraction": max_fraction,
            "max_mean_abs_error": max_mean,
        },
        "regions": region_results,
        "mirrored_regions": mirrored_regions,
        "worst_region": worst,
        "policy_source": {
            "pixel_tolerance": tolerance,
            "allow_scale_normalization": policy.get("allow_scale_normalization", True),
        },
    }


def difference_image(reference: "np.ndarray", candidate: "np.ndarray",
                     *, amplification: int = 4) -> "np.ndarray":
    _require_numpy()
    if amplification < 1:
        raise CompareError("amplification", "must be >= 1")
    raw = gfx_frame_pixels.amplified_difference(
        reference.tobytes(), candidate.tobytes(), amplification=amplification)
    return np.frombuffer(raw, dtype=np.uint8).reshape(reference.shape).copy()


def write_png(path: Path, rgba: "np.ndarray") -> None:
    """Minimal RGBA PNG writer (no external imaging dependency)."""
    _require_numpy()
    height, width = rgba.shape[:2]
    gfx_frame_pixels.write_png_bytes(path, rgba.tobytes(), width, height)


def _apply_normalization_policy(result: dict, normalization: dict,
                                policy: dict) -> dict:
    """Apply exact-policy semantics to a resampled comparison.

    A genuine difference stays a difference; equality after resampling cannot
    be qualified as bit-identical under the exact policy.
    """
    if policy.get("policy") != "exact" or int(normalization.get("scale", 1)) <= 1:
        return result
    result["exact_qualified"] = False
    reason = "exact policy cannot treat a scale-normalized candidate as bit-identical"
    if result.get("status") == FAIL:
        result.setdefault("reasons", []).append(reason)
    elif result.get("status") == PASS:
        result["status"] = UNVERIFIED
        result.setdefault("reasons", []).append(reason)
    return result


def compare_payloads(
    reference_payload: bytes,
    reference_meta: dict,
    candidate_payload: bytes,
    candidate_meta: dict,
    *,
    policy: dict,
    regions: dict | None = None,
) -> dict:
    """Decode, normalize and compare two raw observations."""
    ref = decode_frame(
        reference_payload, int(reference_meta["width"]), int(reference_meta["height"]),
        origin=str(reference_meta.get("origin", "top_left")),
        pixel_format=str(reference_meta.get("pixel_format", "BGRA8")),
    )
    cand = decode_frame(
        candidate_payload, int(candidate_meta["width"]), int(candidate_meta["height"]),
        origin=str(candidate_meta.get("origin", "top_left")),
        pixel_format=str(candidate_meta.get("pixel_format", "BGRA8")),
    )
    cand, normalization = normalize_candidate(
        ref, cand, policy=policy, candidate_meta=candidate_meta
    )
    result = compare_frames(ref, cand, policy=policy, regions=regions,
                            candidate_meta=candidate_meta)
    _apply_normalization_policy(result, normalization, policy)
    result["normalization"] = normalization
    result["reference"] = {
        "width": reference_meta.get("width"),
        "height": reference_meta.get("height"),
        "origin": reference_meta.get("origin"),
        "sha256": reference_meta.get("sha256"),
    }
    result["candidate"] = {
        "width": candidate_meta.get("width"),
        "height": candidate_meta.get("height"),
        "origin": candidate_meta.get("origin"),
        "sha256": candidate_meta.get("sha256"),
    }
    return result


def qualify_raw_pair(case: Path, output: Path, reference: dict, configuration: dict) -> dict:
    """Reproduce a retained raw diagnostic from protected metadata and actual bytes."""
    import json
    import os
    import stat

    from automation import dsh_receipts

    scope = configuration["raw_scope"]
    extent = scope["width"] * scope["height"] * 4
    policy = configuration["comparison_policy"]
    payloads, metadata = [], []
    for role in ("reference", "candidate"):
        relative = Path(configuration["frames"][role])
        digest = reference[f"{role}_sha256"]
        try:
            if (not relative.parts or relative.is_absolute() or ".." in relative.parts
                    or any((case / member).is_symlink() for member in relative.parents)):
                raise ValueError("unsafe evidence member")
            with open(case / relative, "rb",
                      opener=lambda path, flags: os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size != extent:
                    raise ValueError("raw extent or file type differs")
                payload = source.read(extent + 1)
            if len(payload) != extent or sha256_bytes(payload) != digest:
                raise ValueError("raw size or digest differs")
        except (OSError, ValueError) as exc:
            return {"verdict": "invalid_provenance", "problems": [f"{role}: {exc}"]}
        payloads.append(payload)
        metadata.append({**scope, "sha256": digest})
    result = compare_payloads(payloads[0], metadata[0], payloads[1], metadata[1],
                              policy=policy, regions=policy["regions"])
    statistics = result["statistics"]
    observed = {
        "status": result["status"],
        "pixel_verdict": result["pixel_verdict"],
        "mismatched_pixels": statistics["mismatched_pixels"],
        "max_channel_error": statistics["max_channel_error"],
        "regions": {name: {key: row[key] for key in ("mismatched_pixels", "max_channel_error")}
                    for name, row in result["regions"].items()},
    }
    if observed != configuration["expected_comparison"]:
        return {"verdict": "regression", "problems": ["protected raw-pair comparison changed"]}
    locators = {role: (Path(reference["archive_path"]) / path).as_posix()
                for role, path in configuration["frames"].items()}
    report = output / "raw-pair-comparison.json"
    report.write_text(json.dumps({
        "reference": reference, "evidence_locators": locators,
        "scope": scope, "comparison_policy": policy, "comparison": result,
    }, indent=2) + "\n")
    return {
        "verdict": observed["pixel_verdict"], "execution": "completed",
        "independently_verified": True, "coverage": ["raw-pair-comparison"],
        "evidence_tier": "retained-original-pair", "reference": reference,
        "evidence_locators": locators, "scope": {
            **scope, "mismatched_pixels": observed["mismatched_pixels"],
            "max_channel_error": observed["max_channel_error"],
        },
        "outputs": dsh_receipts.artifact_records(output, [report.name]), "problems": [],
    }


# ---------------------------------------------------------------------------
# Temporal frame diagnostics
#
# The M7.0 canary had to write a private NumPy script to discover that a
# process's own consecutive frames differ more than the cross-process pair, and
# that most cross-process differing pixels also move within one process.  These
# helpers expose that measurement once, on top of the same decoder, origin
# normalization, scale handling and comparison metrics used everywhere else.

TEMPORAL_SCHEMA = "gfx-temporal-frame-diff/v1"
TEMPORAL_MAX_PAIRS = 12


def difference_mask(reference: "np.ndarray", candidate: "np.ndarray",
                    tolerance: int) -> "np.ndarray":
    """Boolean mask of pixels whose maximum channel error exceeds tolerance."""
    _require_numpy()
    if reference.shape != candidate.shape:
        raise CompareError("extent", "difference masks require a shared extent")
    if not (0 <= int(tolerance) <= 255):
        raise CompareError("policy", "pixel tolerance must be 0..255")
    delta = np.abs(reference.astype(np.int16) - candidate.astype(np.int16))
    return delta.max(axis=2) > int(tolerance)


def _temporal_pair(left: dict, right: dict, relation: str, *,
                   policy: dict, regions: dict | None,
                   normalization: dict | None = None) -> dict:
    result = compare_frames(
        left["image"], right["image"], policy=policy, regions=regions)
    normalization = normalization or {
        "reference_extent": [int(left["image"].shape[1]), int(left["image"].shape[0])],
        "candidate_extent": [int(right["image"].shape[1]), int(right["image"].shape[0])],
        "scale": 1,
        "method": "none",
        "allowed": bool(policy.get("allow_scale_normalization", True)),
        "origin": {"reference": "top_left_after_decode",
                   "candidate": "top_left_after_decode"},
    }
    _apply_normalization_policy(result, normalization, policy)
    statistics = result.get("statistics") or {}
    return {
        "relation": relation,
        "reference": {
            "frame_index": left.get("frame_index"),
            "sha256": left.get("sha256"),
            "identity": left.get("identity") or {},
        },
        "candidate": {
            "frame_index": right.get("frame_index"),
            "sha256": right.get("sha256"),
            "identity": right.get("identity") or {},
        },
        "status": result.get("status"),
        "pixel_verdict": result.get("pixel_verdict"),
        "would_fail": result.get("would_fail"),
        "exact_qualified": result.get("exact_qualified", False),
        "reasons": result.get("reasons") or [],
        "statistics": {
            key: statistics.get(key) for key in (
                "pixels", "mismatched_pixels", "mismatched_fraction",
                "max_channel_error", "mean_abs_error", "difference_bbox",
                "tolerance", "per_channel")
        },
        "regions": result.get("regions") or {},
        "normalization": normalization,
    }


def _mask_overlap(cross: "np.ndarray", temporal: "np.ndarray") -> dict:
    intersection = int(np.logical_and(cross, temporal).sum())
    union = int(np.logical_or(cross, temporal).sum())
    cross_pixels = int(cross.sum())
    temporal_pixels = int(temporal.sum())
    return {
        "cross_pixels": cross_pixels,
        "temporal_pixels": temporal_pixels,
        "intersection_pixels": intersection,
        "cross_also_temporal_fraction": (
            round(intersection / cross_pixels, 6) if cross_pixels else None),
        "temporal_also_cross_fraction": (
            round(intersection / temporal_pixels, 6) if temporal_pixels else None),
        "jaccard": round(intersection / union, 6) if union else None,
    }


def compare_temporal(
    reference_frames: list[dict],
    candidate_frames: list[dict],
    *,
    policy: dict,
    regions: dict | None = None,
    cross_pairs: list[tuple[int, int]] | None = None,
    reference_consecutive: list[tuple[int, int]] | None = None,
    candidate_consecutive: list[tuple[int, int]] | None = None,
    include_overlap: bool = True,
    max_pairs: int = TEMPORAL_MAX_PAIRS,
    artifacts: dict | None = None,
) -> dict:
    """Compare requested consecutive and cross-process frames with completion.

    ``reference_consecutive`` / ``candidate_consecutive`` name the requested
    within-process pairs explicitly; when omitted, adjacent available frames are
    requested.  ``cross_pairs`` names the requested cross-process pairs; when
    omitted, the first shared index is requested.  Every requested comparison is
    reported as ``completed``, ``skipped`` (pair bound) or ``unavailable`` (a
    missing frame or normalization failure), and the top-level status is derived
    from those records rather than from whichever pairs happened to run.

    Normalization follows the scenario policy.  Cross-process pairs are
    normalized to the reference extent once, using the same normalized arrays
    for metrics, masks and artifacts.  Candidate-temporal pairs stay in the
    candidate's own coordinate space.
    """
    _require_numpy()
    if max_pairs < 1:
        raise CompareError("bound", "max_pairs must be >= 1")
    def ordered(rows: list[dict]) -> list[dict]:
        return sorted(
            (row for row in rows if isinstance(row, dict)
             and isinstance(row.get("image"), np.ndarray)),
            key=lambda row: int(row.get("frame_index") or 0))

    def by_index(rows: list[dict]) -> dict[int, dict]:
        return {int(row["frame_index"]): row for row in rows}

    def consecutive(rows: list[dict]) -> list[tuple[int, int]]:
        pairs: list[tuple[int, int]] = []
        for left, right in zip(rows, rows[1:]):
            if int(right["frame_index"]) == int(left["frame_index"]) + 1:
                pairs.append((int(left["frame_index"]),
                               int(right["frame_index"])))
        return pairs

    reference = ordered(reference_frames)
    candidate = ordered(candidate_frames)
    reference_index = by_index(reference)
    candidate_index = by_index(candidate)
    requested_reference = (reference_consecutive
                           if reference_consecutive is not None
                           else consecutive(reference))
    requested_candidate = (candidate_consecutive
                           if candidate_consecutive is not None
                           else consecutive(candidate))
    tolerance = int(policy.get("pixel_tolerance", policy.get("max_channel_error", 0)))
    allow_scale = bool(policy.get("allow_scale_normalization", True))
    pairs: list[dict] = []
    comparisons: list[dict] = []

    def record(relation: str, ref_index: int | None, cand_index: int | None,
               status: str, reason: str = "") -> None:
        comparisons.append({
            "relation": relation,
            "reference_frame": ref_index,
            "candidate_frame": cand_index,
            "status": status,
            "reason": reason,
        })

    def add_pair(left: dict, right: dict, relation: str, *,
                 normalization: dict | None = None) -> None:
        if len(pairs) >= max_pairs:
            record(relation, left.get("frame_index"), right.get("frame_index"),
                   "skipped", "pair bound reached")
            return
        try:
            pairs.append(_temporal_pair(
                left, right, relation, policy=policy, regions=regions,
                normalization=normalization))
            record(relation, left.get("frame_index"), right.get("frame_index"),
                   "completed")
        except CompareError as exc:
            record(relation, left.get("frame_index"), right.get("frame_index"),
                   "unavailable", f"{exc.kind}: {exc.detail or exc}")

    for requested, relation, index, role_rows in (
            (requested_reference, "reference_temporal", reference_index,
             reference),
            (requested_candidate, "candidate_temporal", candidate_index,
             candidate)):
        for left_index, right_index in requested:
            left = index.get(int(left_index))
            right = index.get(int(right_index))
            if left is None or right is None:
                missing = [value for value, row in (
                    (left_index, left), (right_index, right)) if row is None]
                record(relation, int(left_index), int(right_index),
                       "unavailable",
                       f"preserved frame(s) missing: {missing}")
                continue
            add_pair(left, right, relation)

    cross: list[dict] = []
    requested_cross = cross_pairs
    cross_required = requested_cross is not None
    if requested_cross is None:
        shared = sorted(set(reference_index) & set(candidate_index))
        requested_cross = [(index, index) for index in shared[:1]]
        # The default temporal diagnostic requires a cross-process comparison;
        # no shared index means the request cannot be satisfied.
        cross_required = True
    for ref_index, cand_index in requested_cross or []:
        ref_index, cand_index = int(ref_index), int(cand_index)
        left = reference_index.get(ref_index)
        right = candidate_index.get(cand_index)
        if left is None or right is None:
            missing = [value for value, row in (
                (ref_index, left), (cand_index, right)) if row is None]
            record("cross_process", ref_index, cand_index, "unavailable",
                   f"preserved frame(s) missing: {missing}")
            continue
        normalization = {
            "reference_extent": [int(left["image"].shape[1]),
                                 int(left["image"].shape[0])],
            "candidate_extent": [int(right["image"].shape[1]),
                                 int(right["image"].shape[0])],
            "scale": 1,
            "method": "none",
            "allowed": allow_scale,
            "origin": {"reference": "top_left_after_decode",
                       "candidate": "top_left_after_decode"},
        }
        normalized = right
        if left["image"].shape != right["image"].shape:
            try:
                image, normalization = normalize_candidate(
                    left["image"], right["image"],
                    policy={"allow_scale_normalization": allow_scale},
                    candidate_meta={})
            except CompareError as exc:
                record("cross_process", ref_index, cand_index, "unavailable",
                       f"normalization failed: {exc.kind}: {exc.detail or exc}")
                continue
            normalized = dict(right)
            normalized["image"] = image
            normalized["identity"] = dict(right.get("identity") or {})
            normalized["identity"]["normalization_scale"] = normalization["scale"]
        if len(pairs) >= max_pairs:
            record("cross_process", ref_index, cand_index, "skipped",
                   "pair bound reached")
            continue
        try:
            pair = _temporal_pair(
                left, normalized, "cross_process", policy=policy,
                regions=regions, normalization=normalization)
        except CompareError as exc:
            record("cross_process", ref_index, cand_index, "unavailable",
                   f"{exc.kind}: {exc.detail or exc}")
            continue
        pairs.append(pair)
        record("cross_process", ref_index, cand_index, "completed")
        cross.append({"reference": left, "candidate": normalized})

    overlap = None
    if include_overlap and cross:
        cross_pair = cross[0]
        cross_mask = difference_mask(
            cross_pair["reference"]["image"], cross_pair["candidate"]["image"],
            tolerance)
        temporal_overlaps = []
        for rows, role in ((reference, "reference"), (candidate, "candidate")):
            for left, right in zip(rows, rows[1:]):
                if int(right["frame_index"]) != int(left["frame_index"]) + 1:
                    continue
                mask = difference_mask(left["image"], right["image"], tolerance)
                if mask.shape != cross_mask.shape:
                    temporal_overlaps.append({
                        "relation": f"{role}_temporal",
                        "reference_frame": left.get("frame_index"),
                        "candidate_frame": right.get("frame_index"),
                        "skipped": "extent differs from the cross-process pair",
                    })
                    continue
                entry = _mask_overlap(cross_mask, mask)
                entry.update({
                    "relation": f"{role}_temporal",
                    "reference_frame": left.get("frame_index"),
                    "candidate_frame": right.get("frame_index"),
                })
                temporal_overlaps.append(entry)
        overlap = {
            "cross": {
                "reference_frame": cross_pair["reference"].get("frame_index"),
                "candidate_frame": cross_pair["candidate"].get("frame_index"),
                "mask_pixels": int(cross_mask.sum()),
            },
            "temporal": temporal_overlaps,
            "interpretation": (
                "cross_also_temporal_fraction is the share of cross-process "
                "differing pixels that also change between consecutive frames "
                "of that process; high values mean the cross-process "
                "difference is not separable from temporal variability"),
        }

    artifact_paths = []
    if artifacts:
        directory = Path(artifacts["dir"])
        amplification = int(artifacts.get("amplification", 4))
        directory.mkdir(parents=True, exist_ok=True)
        for pair in pairs:
            relation = pair["relation"]
            reference_frame = int(pair["reference"]["frame_index"])
            candidate_frame = int(pair["candidate"]["frame_index"])
            if relation == "reference_temporal":
                left = reference_index.get(reference_frame)
                right = reference_index.get(candidate_frame)
            elif relation == "candidate_temporal":
                left = candidate_index.get(reference_frame)
                right = candidate_index.get(candidate_frame)
            elif relation == "cross_process":
                left = reference_index.get(reference_frame)
                right = next(
                    (entry["candidate"] for entry in cross
                     if int(entry["candidate"].get("frame_index", -1))
                     == candidate_frame), None)
            else:
                left = right = None
            if left is None or right is None:
                continue
            name = (f"{relation}-{reference_frame}-{candidate_frame}.png")
            image = difference_image(left["image"], right["image"],
                                     amplification=amplification)
            write_png(directory / name, image)
            artifact_paths.append(str(directory / name))

    completed = [item for item in comparisons if item["status"] == "completed"]
    skipped = [item for item in comparisons if item["status"] == "skipped"]
    unavailable = [item for item in comparisons if item["status"] == "unavailable"]
    cross_comparisons = [item for item in comparisons
                         if item["relation"] == "cross_process"]
    cross_complete = bool(cross_comparisons) and all(
        item["status"] == "completed" for item in cross_comparisons)
    temporal_complete = all(
        item["status"] == "completed" for item in comparisons
        if item["relation"] != "cross_process")
    if unavailable:
        status = "incomplete"
        reason = "requested comparison(s) unavailable: " + "; ".join(
            f"{item['relation']} {item['reference_frame']}/"
            f"{item['candidate_frame']}: {item['reason']}"
            for item in unavailable[:4])
    elif any(item["relation"] == "cross_process" for item in skipped):
        status = "incomplete"
        reason = "requested cross-process comparison was skipped by the pair bound"
    elif skipped:
        status = "partial"
        reason = "some requested comparisons were skipped by the pair bound"
    elif not pairs:
        status = "incomplete"
        reason = "no temporal comparison could be completed"
    elif cross_required and not cross_complete:
        status = "incomplete"
        reason = "cross-process comparison did not complete"
    elif not temporal_complete:
        status = "incomplete"
        reason = "requested within-process variability was not fully assessed"
    else:
        status = "completed"
        reason = ""
    return {
        "schema": TEMPORAL_SCHEMA,
        "status": status,
        "reason": reason,
        "policy": {
            "pixel_tolerance": tolerance,
            "max_mismatched_fraction": float(policy.get("max_mismatched_fraction", 0.0)),
            "max_mean_abs_error": float(policy.get("max_mean_abs_error", 0.0)),
            "allow_scale_normalization": allow_scale,
        },
        "pairs": pairs,
        "comparisons": comparisons,
        "completion": {
            "requested": len(comparisons),
            "completed": len(completed),
            "skipped": len(skipped),
            "unavailable": len(unavailable),
            "cross_process_complete": cross_complete,
            "temporal_variability_complete": temporal_complete,
            "cross_process_requested": cross_required,
        },
        "truncated": {
            "pairs": len(skipped),
            "max_pairs": max_pairs,
            "cross_process": any(item["relation"] == "cross_process"
                                 for item in skipped),
        },
        "skipped": skipped,
        "unavailable": unavailable,
        "overlap": overlap,
        "frames": {
            "reference": [int(row["frame_index"]) for row in reference],
            "candidate": [int(row["frame_index"]) for row in candidate],
        },
        "bounded": {"max_pairs": max_pairs, "returned_pairs": len(pairs),
                    "skipped": len(skipped)},
        "artifacts": artifact_paths,
    }


def _optional_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _frame_meta_entries(run: Path, role: str) -> tuple[dict[int, dict], list[str]]:
    """Collect preserved full-resolution frame metadata from a session/case."""
    metas: dict[int, dict] = {}
    notes: list[str] = []

    def add(value: dict | None) -> None:
        if not isinstance(value, dict):
            return
        meta = value.get("meta") if isinstance(value.get("meta"), dict) else value
        if not isinstance(meta, dict):
            return
        index = meta.get("frame_index", value.get("frame_index"))
        if type(index) is not int:
            return
        merged = dict(meta)
        if value.get("sha256") and not merged.get("sha256"):
            merged["sha256"] = value["sha256"]
        if value.get("raw_file") and not merged.get("raw_file"):
            merged["raw_file"] = value["raw_file"]
        if value.get("preserved") is False:
            notes.append(f"{role} frame {index} was not preserved")
            return
        metas.setdefault(index, merged)

    result = _optional_json(run / "result.json")
    for container in (result.get("dumps"), (result.get("pair") or {}).get("dumps")):
        payload = ((container or {}).get(role) or {})
        for item in payload.get("captured") or []:
            add(item)
        for item in (payload.get("found") or {}).values():
            add(item)
    repro = _optional_json(run / "repro" / "repro.json")
    for key, value in (repro.get("frames") or {}).items():
        if key == role and isinstance(value, dict):
            add(value)
    for directory in (run / role / "observe" / "captured", run / role, run / "frames"):
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.json")):
            value = _optional_json(path)
            if value.get("raw_file") or value.get("schema") == "gfx-frame-dump/v1":
                add(value)
            elif value.get("sha256") and value.get("width"):
                add(value)
    for path in sorted((run / "frames").glob(f"{role}-frame-*.bgra")):
        try:
            index = int(path.stem.rsplit("-", 1)[-1])
        except ValueError:
            continue
        # Do not read or hash every payload while merely enumerating
        # candidates; the selected window is verified during decoding.
        metas.setdefault(index, {
            "frame_index": index,
            "raw_file": str(path),
        })
    return metas, notes


def _frame_candidates(run: Path, role: str, meta: dict) -> list[Path]:
    paths: list[Path] = []
    raw = meta.get("raw_file")
    if isinstance(raw, str) and raw:
        paths.append(Path(raw))
    index = meta.get("frame_index")
    for directory in (run / role / "observe" / "captured", run / role):
        if type(index) is int:
            paths.append(directory / f"frame-{index}.bgra")
    if type(index) is int:
        paths.append(run / "frames" / f"{role}-frame-{index}.bgra")
    return paths


TEMPORAL_MAX_WINDOW = 4
TEMPORAL_MAX_COMPARISONS = 12
TEMPORAL_MAX_SELECTION_PROBES = 16
TEMPORAL_MAX_METADATA_CANDIDATES = 4096


def _decode_frame_meta(run: Path, role: str, index: int,
                       meta: dict) -> tuple[dict | None, str]:
    path = next((item for item in _frame_candidates(run, role, meta)
                 if item.is_file()), None)
    if path is None:
        return None, "payload file is absent"
    try:
        payload = path.read_bytes()
    except OSError as exc:
        return None, f"payload is unreadable: {exc}"
    declared = meta.get("sha256")
    if declared is not None:
        if not isinstance(declared, str) or len(declared) != 64:
            return None, "declared payload digest is malformed"
        if sha256_bytes(payload) != declared.lower():
            return None, "payload digest does not match its declaration"
    try:
        width = int(meta.get("width") or 0)
        height = int(meta.get("height") or 0)
        if width <= 0 or height <= 0:
            return None, "frame extent is absent or invalid"
        image = decode_frame(
            payload, width, height,
            origin=str(meta.get("origin") or "top_left"),
            pixel_format=str(meta.get("pixel_format") or "BGRA8"),
        )
    except (OSError, ValueError, TypeError, CompareError) as exc:
        return None, f"payload cannot be decoded: {exc}"
    return {
        "frame_index": index,
        "image": image,
        "sha256": declared,
        "identity": {
            key: meta.get(key) for key in (
                "backend", "game_day", "update_identity", "caller_signature",
                "draws", "width", "height", "origin", "pixel_format")
            if meta.get(key) is not None
        },
        "path": str(path),
    }, ""


def _load_preserved_frames(
    run: Path, role: str, indices: list[int] | None = None,
) -> tuple[list[dict], list[int], list[dict]]:
    """Index metadata cheaply and decode only the requested frame indices."""
    metas, _notes = _frame_meta_entries(run, role)
    if indices is None:
        selected = sorted(metas)
    else:
        selected = sorted({int(index) for index in indices})
    frames: list[dict] = []
    missing: list[int] = []
    problems: list[dict] = []
    for index in selected:
        meta = metas.get(index)
        if meta is None:
            missing.append(index)
            problems.append({"role": role, "frame_index": index,
                             "reason": "no preserved metadata"})
            continue
        frame, problem = _decode_frame_meta(run, role, index, meta)
        if frame is None:
            missing.append(index)
            problems.append({"role": role, "frame_index": index,
                             "reason": problem})
            continue
        frames.append(frame)
    return frames, sorted(set(missing)), problems


def _payload_available(run: Path, role: str, index: int, meta: dict) -> bool:
    """Cheap availability probe: the selected payload exists and fits metadata.

    This deliberately does not decode or hash the payload; decoding the chosen
    window is the authoritative check.  It prevents an automatic selection from
    preferring a metadata record whose payload is absent.
    """
    path = next((item for item in _frame_candidates(run, role, meta)
                 if item.is_file()), None)
    if path is None:
        return False
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size <= 0:
        return False
    raw_bytes = meta.get("raw_bytes")
    if type(raw_bytes) is int and raw_bytes > 0:
        return size == raw_bytes
    width = meta.get("width")
    height = meta.get("height")
    if type(width) is int and width > 0 and type(height) is int and height > 0:
        return size == width * height * 4
    return True


def inspect_temporal(run: Path, pair: dict | None, *,
                     window: int = 1, reference_frame: int | None = None,
                     candidate_frame: int | None = None, write_artifacts: bool = False,
                     artifact_dir: Path | None = None) -> dict:
    scenario = _optional_json(run / "result.json").get("scenario") or {}
    policy = dict(scenario.get("comparison") or {})
    policy.setdefault("policy", "diagnostic")
    regions = policy.get("regions") or {}
    ref_metas, _ = _frame_meta_entries(run, "reference")
    cand_metas, _ = _frame_meta_entries(run, "candidate")
    reference_available = sorted(ref_metas)
    candidate_available = sorted(cand_metas)
    window = int(window or 1)
    window = max(1, window)
    if window > TEMPORAL_MAX_WINDOW:
        return {
            "schema": TEMPORAL_SCHEMA,
            "status": "error",
            "reason": (
                f"temporal window {window} exceeds the documented bound "
                f"({TEMPORAL_MAX_WINDOW} consecutive frames per role)"),
            "bounds": {
                "max_window": TEMPORAL_MAX_WINDOW,
                "max_comparisons": TEMPORAL_MAX_COMPARISONS,
                "requested_window": window,
            },
        }
    explicit_reference = reference_frame is not None
    explicit_candidate = candidate_frame is not None
    requested_reference = reference_frame
    requested_candidate = candidate_frame
    if requested_reference is None:
        requested_reference = (pair or {}).get("frame_index")
    if requested_candidate is None:
        requested_candidate = (pair or {}).get("candidate_frame_index")

    def window_indices(start) -> list[int]:
        return ([start + offset for offset in range(window + 1)]
                if type(start) is int else [])

    def select(role: str, metas: dict[int, dict], preferred,
               explicit: bool) -> dict:
        available = sorted(metas)
        if explicit:
            indices = window_indices(preferred)
            frames, missing, problems = _load_preserved_frames(
                run, role, indices)
            return {
                "start": preferred,
                "indices": indices,
                "frames": frames,
                "missing": missing,
                "problems": problems,
                "source": "explicit",
                "fallback": False,
                "probes": 0,
                "candidates_considered": 0,
                "search_exhausted": False,
                "search_reason": "",
                "probe_problems": [],
            }
        starts: list[int] = []
        if type(preferred) is int and preferred in metas:
            starts.append(preferred)
        starts.extend(index for index in available if index not in starts)
        probes = 0
        considered = 0
        search_exhausted = False
        search_reason = ""
        probe_problems: list[dict] = []
        # Metadata presence and cheap payload availability are checked for
        # every candidate; only a candidate worth decoding consumes a probe.
        # The two bounds are separate so many metadata-only or missing-payload
        # frames cannot exhaust the decode allowance.
        for start in starts:
            if considered >= TEMPORAL_MAX_METADATA_CANDIDATES:
                search_exhausted = True
                search_reason = "metadata candidate scan bound reached"
                break
            considered += 1
            indices = window_indices(start)
            if not all(index in metas for index in indices):
                continue
            if not all(_payload_available(run, role, index, metas[index])
                       for index in indices):
                continue
            if probes >= TEMPORAL_MAX_SELECTION_PROBES:
                search_exhausted = True
                search_reason = "decode-attempt bound reached"
                break
            probes += 1
            frames, missing, problems = _load_preserved_frames(
                run, role, indices)
            probe_problems.extend(problems)
            if not missing and not problems:
                fallback = type(preferred) is int and start != preferred
                return {
                    "start": start,
                    "indices": indices,
                    "frames": frames,
                    "missing": missing,
                    "problems": problems,
                    "source": ("recorded_pair" if start == preferred
                               else "fallback_window" if type(preferred) is int
                               else "first_usable"),
                    "fallback": fallback,
                    "probes": probes,
                    "candidates_considered": considered,
                    "search_exhausted": False,
                    "search_reason": "",
                    "probe_problems": probe_problems,
                }
        # No complete usable window.  Keep the recorded pair (or the first
        # available index) and report exactly why it is incomplete.
        start = (preferred if type(preferred) is int and preferred in metas
                 else available[0] if available else None)
        indices = window_indices(start)
        frames, missing, problems = _load_preserved_frames(run, role, indices)
        return {
            "start": start,
            "indices": indices,
            "frames": frames,
            "missing": missing,
            "problems": problems,
            "source": "first_available",
            "fallback": type(preferred) is int and start != preferred,
            "probes": probes,
            "candidates_considered": considered,
            "search_exhausted": search_exhausted,
            "search_reason": search_reason,
            "probe_problems": probe_problems,
        }

    reference_selection = select("reference", ref_metas, requested_reference,
                                explicit_reference)
    candidate_selection = select("candidate", cand_metas, requested_candidate,
                                 explicit_candidate)
    selected_reference = reference_selection["start"]
    selected_candidate = candidate_selection["start"]
    reference_indices = reference_selection["indices"]
    candidate_indices = candidate_selection["indices"]
    reference_frames = reference_selection["frames"]
    candidate_frames = candidate_selection["frames"]
    reference_missing = reference_selection["missing"]
    candidate_missing = candidate_selection["missing"]
    reference_problems = reference_selection["problems"]
    candidate_problems = candidate_selection["problems"]
    reference_pairs = ([(index, index + 1)
                        for index in range(selected_reference,
                                           selected_reference + window)]
                       if type(selected_reference) is int else [])
    candidate_pairs = ([(index, index + 1)
                        for index in range(selected_candidate,
                                           selected_candidate + window)]
                       if type(selected_candidate) is int else [])
    cross_pairs = ([(int(selected_reference), int(selected_candidate))]
                   if type(selected_reference) is int
                   and type(selected_candidate) is int else [])
    requested_comparisons = (len(reference_pairs) + len(candidate_pairs)
                             + len(cross_pairs))
    if requested_comparisons > TEMPORAL_MAX_COMPARISONS:
        return {
            "schema": TEMPORAL_SCHEMA,
            "status": "error",
            "reason": (
                f"{requested_comparisons} requested temporal comparisons "
                f"exceed the documented bound ({TEMPORAL_MAX_COMPARISONS})"),
            "bounds": {
                "max_window": TEMPORAL_MAX_WINDOW,
                "max_comparisons": TEMPORAL_MAX_COMPARISONS,
                "requested_comparisons": requested_comparisons,
            },
        }

    artifacts = None
    if write_artifacts:
        directory = artifact_dir
        artifacts = {
            "dir": Path(directory) if directory else run / "temporal",
            "amplification": 4,
        }
    report = compare_temporal(
        reference_frames, candidate_frames,
        policy=policy, regions=regions,
        cross_pairs=cross_pairs,
        reference_consecutive=reference_pairs,
        candidate_consecutive=candidate_pairs,
        max_pairs=min(TEMPORAL_MAX_COMPARISONS,
                      max(1, requested_comparisons)),
        artifacts=artifacts,
    )
    report["selected"] = {
        "reference": selected_reference,
        "candidate": selected_candidate,
        "window": window,
        "explicit": {
            "reference": explicit_reference,
            "candidate": explicit_candidate,
        },
        "requested_pair": {
            "reference": requested_reference,
            "candidate": requested_candidate,
        },
        "source": {
            "reference": reference_selection["source"],
            "candidate": candidate_selection["source"],
        },
        "fallback": {
            "reference": reference_selection["fallback"],
            "candidate": candidate_selection["fallback"],
        },
        "probes": {
            "reference": reference_selection["probes"],
            "candidate": candidate_selection["probes"],
        },
        "candidates_considered": {
            "reference": reference_selection["candidates_considered"],
            "candidate": candidate_selection["candidates_considered"],
        },
        "search_exhausted": {
            "reference": reference_selection["search_exhausted"],
            "candidate": candidate_selection["search_exhausted"],
        },
        "search_reason": {
            "reference": reference_selection["search_reason"],
            "candidate": candidate_selection["search_reason"],
        },
        "indices": {
            "reference": reference_indices,
            "candidate": candidate_indices,
        },
    }
    report["fallback_used"] = bool(
        reference_selection["fallback"] or candidate_selection["fallback"])
    report["selection_search_exhausted"] = bool(
        reference_selection["search_exhausted"]
        or candidate_selection["search_exhausted"])
    report["preserved"] = {
        "reference": reference_available,
        "candidate": candidate_available,
    }
    report["missing"] = {
        "reference": reference_missing,
        "candidate": candidate_missing,
        "requested_reference": [index for index in reference_indices
                                if index not in ref_metas],
        "requested_candidate": [index for index in candidate_indices
                                if index not in cand_metas],
    }
    report["invalid"] = (
        reference_problems + candidate_problems
        + reference_selection.get("probe_problems", [])
        + candidate_selection.get("probe_problems", []))
    report["bounds"] = {
        "max_window": TEMPORAL_MAX_WINDOW,
        "max_comparisons": TEMPORAL_MAX_COMPARISONS,
        "requested_window": window,
        "requested_comparisons": requested_comparisons,
    }
    return report
