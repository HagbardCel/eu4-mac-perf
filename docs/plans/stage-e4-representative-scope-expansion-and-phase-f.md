# Stage E.4 & Phase F — Representative Scope Expansion and Correspondence-Verified Acceptance

**Status:** Proposed stage plan; requires operator approval for each demand-driven E.4 slice and for any Phase F scoped-equivalence claim.  
**Depends on:** Stage E.3c (first complete live Metal presentation) and, when menu coverage requires them, the parallel P1 investigation of programs `262`/`346`.  
**Unblocks:** Step 2 (measurement-driven Metal optimization on pinned faithful workloads).

---

## 1. Objective and Scope

Stage E.4 expands live Metal coverage from the first complete bounded frame (E.3c) to **representative EU4 scopes** (title/main menu, representative map scene, resource creation/update/destruction lifecycles, and representative settings), driven strictly by gaps observed on original-GL runs.

**Phase F** is not a separate code framework or deferred afterthought—it is the **correspondence-verified scientific acceptance milestone** applied to each claimed E.4 scope:
1. Establish **input, state, resource-lifetime, operation-sequence, and observation-boundary correspondence** *before* interpreting pixel metrics.
2. Classify every comparison strictly under the **four-state verdict taxonomy** (`Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, `Approved scoped equivalence`).
3. Maintain original authentic EU4 as the primary authority; include reconstructed GL wherever its qualified scope covers the path, and report documented reconstructed-GL gaps honestly rather than inventing a three-way pass or building unnecessary offline GL scaffolding.

### Parallel P1 Track — Programs `262` and `346`
- Remains non-blocking until a claimed menu scope requires their 7 currently refused draws (`docs/knowledge/renderer/menu_frame_reconstruction.md`).
- A GL uniform location of `-1` for element 22 alone is **not** proof of translated-read semantics. Resolution requires reconciling the linked original interface, effective source, and reachability/indexing proof—or retaining explicit refusal. No silent zero-filling and no program-ID branching.

### Dynamic Shader Preparation Decision (Informed by E.0)
- If E.0/E.4 shows a finite set of startup/menu/map variants, extend the offline-prepared translated corpus using `tools/shader_translate.py` and load by full interface+orientation key at `_GfxLinkShader`.
- Only if ongoing dynamic variants cannot be prepared ahead of time, submit a separate operator proposal comparing on-demand external preparation vs. an embedded `glslang`/`spirv-cross` dependency against correctness, latency, and LOC.

---

## 2. Architectural Design

```mermaid
flowchart TD
  orig["Original EU4 (Authorized GL Run)\nReference frames + call/shader/state inventory"]
  glref["Reconstructed GL Reference\n(qualified scopes only; gaps documented)"]
  metal["Exclusive Live Metal Execution\n(one renderer, zero GL fallback)"]

  corr["Correspondence Gate (Phase F)\n1. Same input/state/settings/geometry\n2. Same resource lifetime & producer chain\n3. Complete operation sequence (no skipped work)\n4. Matched observation boundary & origin/layout"]

  cmp["Existing Comparison Primitives\ntools/compare.py (compare_pixels,\ncompare_observations — ZERO duplication)"]

  v1["Exact\n(0 mismatched pixels; default acceptance)"]
  v2["Diagnostic divergent\n(comparable scope; nonzero residual;\nnot accepted)"]
  v3["Incomparable / incomplete\n(missing ops, skipped draws, mismatched inputs)"]
  v4["Approved scoped equivalence\n(explicit mechanism + operator sign-off +\nmaterial-error negative control)"]

  orig --> corr
  glref -.->|"where qualified"| corr
  metal --> corr
  corr -->|"correspondence failed"| v3
  corr -->|"correspondence established"| cmp
  cmp --> v1
  cmp --> v2
  cmp --> v4
```

### Zero-Duplication Rules
- **Reuse `tools/compare.py`:** Pixel comparison (`compare_pixels`) and scheduled observation comparison (`compare_observations`) remain the single comparison authority. Do not add a second comparison engine or embed verdict enums into `renderer/metal/backend.h`.
- **Reuse existing `validation/qualify.py`:** Independent qualification stays strictly `Exact` (`0` mismatched pixels) unless the operator explicitly approves a scoped equivalence rule with a proven numerical mechanism and a negative control demonstrating that material errors still fail.

---

## 3. Complete Function Headers and Expected Outputs

### 3.1 Phase F Correspondence and Verdict Evaluator (`tools/correspondence.py` — thin extension over `tools/compare.py`)

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ComparisonVerdict = Literal[
    "exact",
    "diagnostic_divergent",
    "incomparable_incomplete",
    "approved_scoped_equivalence",
]

@dataclass(frozen=True)
class ObservationCorrespondence:
    """Explicit provenance and boundary check required before pixel metrics."""
    scope_name: str                       # e.g. "menu-steady-frame-1"
    original_executable_sha256: str
    settings_sha256: str
    display_geometry: tuple[int, int]
    input_correspondence_verified: bool
    resource_lifetime_complete: bool
    omitted_or_unsupported_ops: int       # MUST be 0 for comparable full-frame claim
    observation_boundary: str             # e.g. "pre-present-color-target"
    reconstructed_gl_applicable: bool
    reconstructed_gl_gap_reason: str | None

@dataclass(frozen=True)
class ScopedEquivalencePolicy:
    """Operator-approved nonzero tolerance policy (None by default -> exact only)."""
    policy_id: str
    mechanism_doc_ref: str                # link to proven numerical mechanism
    max_channel_delta: int
    max_mismatched_pixels: int
    negative_control_verified: bool       # proves material errors still fail

@dataclass(frozen=True)
class PhaseFVerdict:
    verdict: ComparisonVerdict
    scope_name: str
    correspondence_established: bool
    mismatched_pixels: int | None         # None if incomparable_incomplete
    max_channel_delta: int | None         # None if incomparable_incomplete
    exact_metrics_retained: bool          # always True when comparable
    reconstructed_gl_status: Literal["matched", "divergent", "not_applicable_gap"]
    reasons: tuple[str, ...]

def evaluate_phase_f_correspondence(
    correspondence: ObservationCorrespondence,
    reference_image: Path,
    candidate_image: Path,
    reconstructed_gl_image: Path | None = None,
    equivalence_policy: ScopedEquivalencePolicy | None = None,
) -> PhaseFVerdict:
    ...
```

**Expected output and postconditions of `evaluate_phase_f_correspondence`:**
- **Correspondence gate first:** If `not correspondence.input_correspondence_verified`, `not correspondence.resource_lifetime_complete`, or `correspondence.omitted_or_unsupported_ops > 0`, returns `verdict = "incomparable_incomplete"`, `correspondence_established = False`, `mismatched_pixels = None`, and names the exact gap in `reasons`. **Never** emits a low-error `"diagnostic_divergent"` or `"exact"` verdict when operations were skipped or unsupported.
- **Exact comparison (default):** Invokes existing `tools.compare.compare_pixels(reference_image, candidate_image)`. If `mismatched_pixels == 0`, returns `verdict = "exact"`, `correspondence_established = True`, `exact_metrics_retained = True`.
- **Nonzero residual without approved policy:** Returns `verdict = "diagnostic_divergent"`, preserving exact `mismatched_pixels` and `max_channel_delta`. Never normalizes away discrepancies.
- **Approved scoped equivalence:** Returned *only* when `equivalence_policy is not None`, `equivalence_policy.negative_control_verified is True`, and observed metrics fall strictly within the approved bounds—while retaining the raw exact metrics (`exact_metrics_retained = True`).
- **Reconstructed GL honesty:** If `reconstructed_gl_applicable` is `False`, sets `reconstructed_gl_status = "not_applicable_gap"` and requires a non-empty `reconstructed_gl_gap_reason` (never fabricates a three-way pass).

### 3.2 Demand-Driven E.4 Backend Extensions (Added Only When Observed on Original GL)

Each E.4 slice extends the existing incremental contract (`renderer/workload.h`, `renderer/metal/backend.h`) only for capabilities proven necessary by original-GL gap inventory—for example:
- **Indexed draws (`_GfxDrawIndexed`, RVA `0x15eaa1b`):** Reuses existing `EU4_OP_DRAW` indexed fields (`indexed = true`, `index_buffer`, `index_type`) already supported by `metal_incremental_execute` and `metal_incremental_create_buffer(..., index_buffer=true)`. Only the engine translation helper `gfx_draw_indexed_translate` in `renderer/engine/gfx_draw.hpp` is needed.
- **Partial texture / buffer updates (`_GfxUpdateTextureRectangle`, `_GfxUpdateVertexBuffer`):** Reuses `EU4_OP_TEXTURE_UPDATE` / `EU4_OP_BUFFER_UPDATE` already in `renderer/workload.h`.
- **Framebuffer resolve / blit (`_GfxResolve` / `_GfxResolveTexture`):** Added to `Eu4OperationKind` and `eu4_workload_admit_operation` *only* when an authentic E.4 scope demonstrates a load-bearing resolve dependency; refused until admitted.

---

## 4. Verification, Retirement Accounting, and Negative Controls

1. **Per-scope correspondence verification:** For each claimed E.4 scope (e.g., title screen, representative map view), retain original-GL reference, exclusive Metal output, correspondence manifest, and (where qualified) reconstructed-GL output.
2. **Negative controls:**
   - **Incompleteness guard:** Passing `omitted_or_unsupported_ops = 1` with identical images MUST still return `"incomparable_incomplete"`.
   - **Draw-omission causality:** Suppressing a load-bearing pass in the claimed scope must change the output pixels and fail acceptance.
   - **Program `262`/`346` control (when addressed):** Mutating the proven reachability/interface precondition must restore refusal.
3. **Deployment-closure census update:** Measure the actual native live deployment closure (`renderer/engine/`, `renderer/workload.{h,mm}`, `renderer/metal/`, `renderer/live/`, and any required runtime shader loader) separately from offline workbench/tests in `docs/budget.md` without double-counting. Record any genuinely superseded files eligible for a bounded post-E retirement PR with their preserved invariants.

**Estimated bottom-up LOC envelope:** Per-slice bounded envelopes (typically `150–400` net LOC per demand-driven E.4 slice; `~120–180` LOC for `tools/correspondence.py` + tests). Each slice requires prior operator review under `AGENTS.md` §8 before implementation.

---

## 5. Compact 5-Field Work Order (Template for Each E.4 / Phase F Slice)

```text
Base and objective:
  Accepted E.3c (or prior E.4 slice) commit. Close the next original-GL-observed
  capability gap for <named representative scope> and record its Phase F
  correspondence verdict.
Scope and owner:
  Existing renderer/engine/, renderer/workload.{h,mm}, renderer/metal/backend.{h,mm},
  renderer/live/, and tools/correspondence.py. No speculative features outside
  observed gaps; no blanket tolerances; no runtime compiler without approval.
Evidence and resources:
  Original-GL gap inventory for <named scope>, matched authorized live
  capture/settings, and exact per-slice LOC envelope approved before coding.
Verification:
  Phase F correspondence check + exact (or explicitly approved scoped) pixel
  comparison; incompleteness negative control; load-bearing omission control;
  independent qualification at frozen milestone boundary.
Stop/report:
  Stop if scope hits an unverified ABI or unapproved dependency (e.g. prog
  262/346 tail proof or runtime compiler); report commit SHA, Phase F verdict,
  exact metrics, LOC delta, and measured deployment closure.
```
