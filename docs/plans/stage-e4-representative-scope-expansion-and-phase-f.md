# Stage E.4 & Phase F — Demand-Driven Scope Expansion and Evidence-Based Acceptance

**Status:** Proposed stage plan; requires operator approval for each demand-driven E.4 slice and for any Phase F acceptance claim.  
**Depends on:** Stage E.3 (with capabilities required by E.3c pulled forward on demand) and parallel P1 `262`/`346` only when a claimed menu scope requires them.  
**Unblocks:** Step 2 (measurement-driven Metal optimization on pinned faithful scopes).

---

## 1. Objective and Capability Gap Register (Resolves R23 & R24)

Stage E.4 closes real gaps observed on original-GL runs until representative EU4 scopes execute faithfully on exclusive Metal. This register reflects the **actual** `dd523c37` baseline so execution agents never assume unsupported capabilities already exist:

| Capability | Status at `dd523c37` | Required Extension When Load-Bearing |
| --- | --- | --- |
| Non-indexed draws | Admitted within qualified scope | Engine seam (E.1) |
| Indexed draws | Admitted domain only; **no nonzero base vertex** | Engine translation + base-vertex admission if observed |
| Dynamic sampled textures | **Single-level, uncompressed 2D only** | Extend `eu4_workload_admit_texture` & Metal/GL creation when mipmapped/compressed dynamic textures are observed |
| Whole-level texture update | Supported (`Eu4TextureUpdate`) | Engine translation |
| **Rectangular texture update (`_GfxUpdateTextureRectangle`)** | **Not supported** (`Eu4TextureUpdate` has no `x, y, w, h`) | Minimally extend `Eu4TextureUpdate` with optional subregion `(x, y, width, height)` when load-bearing; negative control must verify untouched outer pixels (never shadow-copy all textures on CPU) |
| Dynamic target-backed sampling | Requires E.2 aliasing & liveness | Stage E.2 |
| Framebuffer resolve / blit (`_GfxResolve`) | Not supported | Extend `Eu4OperationKind` & `eu4_workload_admit_operation` when load-bearing |

### Parallel P1 Track — Programs `262` and `346`
Remains non-blocking until a claimed menu scope needs the 7 currently refused draws (`docs/knowledge/renderer/menu_frame_reconstruction.md`). A GL uniform location of `-1` alone does not prove translated-read semantics; resolution requires reconciling linked interface, effective source, and reachability/indexing proof—or retaining explicit refusal with no silent zero-filling and no program-ID branching.

---

## 2. Phase F — Evidence-Derived Correspondence and Verdicts (Resolves R25, R26, R27)

Phase F is an **evidence-based scientific acceptance process**, not a new Python correspondence framework or generalized tolerance-policy engine:

1. **No caller-asserted boolean flags (`tools/correspondence.py` removed):** Correspondence is **never** accepted from caller-supplied booleans (`input_correspondence_verified = True`). Instead, the trusted acceptance consumer verifies correspondence directly from **admitted provenance artifacts** (reusing existing acquisition witnesses, `tools/evidence.py`, `tools/compare.py`, and `validation/qualify.py`):
   - Distinct reference and candidate executable SHA-256 identities.
   - Distinct original and candidate settings digests and display geometry.
   - Verified producer-chain / resource-payload identities and observation ordinal.
   - Confirmed zero omitted or unsupported consequential operations within the claimed boundary.
   - Direct binding between the verified execution witness and the supplied image bytes/hashes.
2. **Reuse existing `tools/compare.py` verbatim (Resolves R27):** Call the real signature `compare_pixels(reference: bytes, actual: bytes, *, width, height, reference_layout, reference_origin, actual_layout, actual_origin)` and retain its existing result fields (`mismatched_pixels`, `max_channel_error`, `alpha_mismatches`, `exact`) without inventing a parallel wrapper schema.
3. **Exactness is the sole automatic default (Resolves R26):** Do **not** prebuild a generalized `ScopedEquivalencePolicy` class. The four-state taxonomy (`Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, `Approved scoped equivalence`) governs reporting; `Approved scoped equivalence` is added only if a specific numerical mechanism is proven, bound to a named scope/domain/reference/negative-control, and explicitly approved by the operator.
4. **Independent three-way pairwise reporting (Resolves R27):** Report each relationship independently—never collapse a missing or invalid reconstructed-GL run into a pass or a false "not applicable":

| Pairwise Relationship | Allowed Outcomes |
| --- | --- |
| **Original EU4 ↔ Metal** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, `Approved scoped equivalence` |
| **Original EU4 ↔ Reconstructed GL** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, or `Documented scope gap` |
| **Reconstructed GL ↔ Metal** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, or `Documented scope gap` |

An exact Original EU4 ↔ Metal result is valid even where reconstructed GL has a documented scope gap (with explicit operator review of the two-way claim); conversely, GL ↔ Metal agreement never overrides disagreement with authentic EU4.

---

## 3. Representative Live Coverage Matrix (Resolves R28)

A single static frame does not establish mature live rendering, nor must every engine configuration be covered before narrowly scoped optimization begins. Representative live maturity is tracked against this explicit matrix:

| Scope | Required Scientific Evidence |
| --- | --- |
| Initialization & shutdown | Exclusive ownership, zero trapped GL calls, full `metal-init-interface.md` postconditions |
| First engine-driven GPU checkpoint | Authentic engine operation with causal correspondence and omission control |
| Complete bounded frame | Exact (or approved) final attachment and clean presentation boundary |
| Sustained menu rendering | Multi-frame persistence (`frame N -> N+k`) with stable resources and state |
| Representative map rendering | Authentic game-world rendering workload |
| Resource mutation & recreation | Whole/rectangular updates, destruction, and reused-address identity controls |
| Representative settings change | Verified reset/resize/resource lifecycle behavior |

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Correspondence provenance check:** Unbound images or witnesses with `omitted_or_unsupported_ops > 0` are classified `Incomparable/incomplete` even if pixel arrays are identical.
2. **Rectangular texture update negative control (when added):** Updating an interior rectangle must change only pixels affected by that rectangle and leave outside pixels untouched.
3. **Draw-omission causality & program `262`/`346` controls:** Suppressing a load-bearing pass changes output pixels; mutating a proven reachability precondition restores refusal.

**LOC & retirement accounting (`AGENTS.md` §8):**
- **Added:** `0` LOC for Phase F framework (reuses existing `tools/compare.py`, `tools/evidence.py`, and `validation/qualify.py`); demand-driven E.4 slices budgeted individually per observed gap (typically `120–350` net LOC each).
- **Removed (opportunistic in-slice retirement):** Retire superseded single-purpose test helpers or redundant adapter branches as each E.4 slice lands, naming exact files and preserved invariants.
- **Deployment closure:** Measure and report updated native live deployment closure (`renderer/engine/`, `renderer/workload.{h,mm}`, `renderer/metal/`, `renderer/live/`) in `docs/budget.md` at each milestone without double-counting.

---

## 5. Compact 5-Field Work Order (Template for Each E.4 / Phase F Slice)

```text
Base and objective:
  Accepted E.3c (or prior E.4 slice) commit. Close the next original-GL-observed
  capability gap for <named scope from coverage matrix> and record its
  evidence-derived Phase F pairwise verdicts.
Scope and owner:
  Existing renderer/engine/, renderer/workload.{h,mm}, renderer/metal/backend.{h,mm},
  renderer/live/, and existing tools/compare.py / validation/qualify.py. No new
  correspondence framework or generalized tolerance engine.
Evidence and resources:
  Original-GL gap inventory, matched authorized bounded-session capture, and
  per-slice added/removed/net LOC envelope approved under AGENTS.md §8.
Verification:
  Provenance-bound correspondence check + compare_pixels() exact verdict;
  incompleteness negative control; load-bearing omission control; independent
  qualification at frozen milestone boundary.
Stop/report:
  Stop if scope hits an unverified ABI, unapproved runtime compiler need, or
  unproven prog 262/346 tail; report SHAs, pairwise verdicts, added/removed/net
  LOC, and measured deployment closure.
```
