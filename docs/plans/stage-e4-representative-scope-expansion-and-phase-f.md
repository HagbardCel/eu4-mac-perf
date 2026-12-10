# Stage E.4 & Phase F — Demand-Driven Scope Expansion and Evidence-Based Acceptance

**A0 ownership note (2026-12-09):** E.4/Phase F acceptance requirements —
three-way original/reconstructed-GL/Metal correspondence, incomplete-evidence
handling and the representative coverage matrix — are unchanged and are
inherited by A3. Development is now sequenced by
[the autonomous reconstruction handover](autonomous-reconstruction-handover.md)
(A1–A5); E.4 capability slices are selected at A4/A5 entry points rather than as
a separate infrastructure campaign.

**Status:** Proposed stage plan. Within a recorded reconstruction envelope
(scope, permitted configurations, session deadline and aggregate budget), A4/A5
select and validate individual E.4 capability slices without separate
per-capability approval, as defined by the
[authorization envelope](../../AGENTS.md#authorization-envelope). Operator
approval remains required for trusted-infrastructure changes, budget increases,
acceptance-policy changes, session extension and promotion; every Phase F
acceptance claim still follows the existing operator-promotion policy. This
roadmap authorizes no implementation or live session.
**Depends on:** Stage E.3 (with any capability needed for E.3b/E.3c pulled forward on demand) and parallel P1 `262`/`346` only when a claimed menu scope requires them.  
**Unblocks:** Step 2 (measurement-driven Metal optimization on pinned faithful scopes).

---

## 1. Objective and Capability Gap Register (R23, R24)

Stage E.4 closes concrete capability gaps observed on original-GL runs until representative EU4 scopes execute faithfully on exclusive Metal:

| Capability | Status at `dd523c37` | Required Extension Only When Load-Bearing |
| --- | --- | --- |
| Non-indexed draws | Admitted within qualified scope | Engine seam (E.1) |
| Indexed draws | Admitted domain only; **no nonzero base vertex** | Engine translation + base-vertex admission if observed |
| Dynamic sampled textures | **Single-level, uncompressed 2D only** | Extend `eu4_workload_admit_texture` & Metal creation when mipmapped/compressed dynamic textures are observed |
| Whole-level texture update | Supported (`Eu4TextureUpdate`) | Engine translation |
| Rectangular texture update (`_GfxUpdateTextureRectangle`) | **Not supported** (`Eu4TextureUpdate` is whole-level only) | Extend `Eu4TextureUpdate` with optional subregion `(x, y, w, h)` **only if** a representative scene requires it; verify untouched outer pixels (never shadow-copy all textures on CPU) |
| Dynamic target-backed sampling | Stage E.2a-dyn aliasing & liveness | Stage E.2a-dyn |
| Framebuffer resolve / blit (`_GfxResolve`) | Not supported | Extend `Eu4OperationKind` & `eu4_workload_admit_operation` when observed |

### Parallel P1 Track — Programs `262` and `346`
Remains non-blocking until a claimed menu scope needs the 7 currently refused draws (`docs/knowledge/renderer/menu_frame_reconstruction.md`). A GL uniform location of `-1` alone does not prove translated-read semantics; resolution requires reconciling linked interface, effective source, and reachability/indexing proof—or retaining explicit refusal with no silent zero-filling and no program-ID branching.

---

## 2. Phase F — Evidence-Derived Correspondence & Operation-Sequence Verification (Resolves S21 & S22)

Phase F establishes scientific acceptance from **admitted provenance evidence**, never from caller-asserted booleans (`tools/correspondence.py` and `ScopedEquivalencePolicy` remain deliberately omitted).

### 2.1 Payload-Verified Live Witness (Implemented Once in E.3b, Reused in Phase F — Resolves S21 & T16)
Canonical numeric resource IDs are process-local and **never** establish cross-process input equivalence (original texture ID 12 and live texture ID 12 may hold different bytes). The one opt-in correspondence witness (implemented and budgeted under **E.3b**, then reused and extended only as broader Phase F scopes demand—no duplicate witness formats or double-counted budgets) records payload-level input equivalence without expensive always-on GPU readbacks:

| Input / Output | Required Correspondence Evidence for Isolated Checkpoint / Claimed Scope |
| --- | --- |
| Shader | Original GLSL source digests + verified linked-interface identity |
| Geometry | Consumed vertex/index payload bytes (or digest) + binding descriptors |
| Constants & uniforms | Effective consumed uniform/constant values |
| Sampled resources | Applicable payload digests (for uploaded textures) **or** verified producer-operation chain (for target-backed textures—no redundant intermediate GPU readback) |
| Prior target contents | Established seed/clear state or verified prior producer chain—including **depth and stencil** contents (via initialization or producer chain, without per-op depth readback) whenever the operation consumes depth/stencil (U13) |
| Render state & operation | Canonical `Eu4State`, draw/clear arguments, and observation boundary |
| Result | Verified output image bytes and SHA-256 digest |

**Four distinct live milestone evidence levels (never conflated — U13):**
1. *Integration viability:* Engine-originated GPU operation executed cleanly (e.g., full clear of an undefined target; omission control does not demand a readback of undefined storage).
2. *Material causal contribution:* Valid output observation + pixel-changing paired omission on an **already-defined** pre-operation attachment.
3. *Scientific comparability:* Original EU4 and Metal inputs (including prior color/depth/stencil and sampled payloads) correspond.
4. *Faithful rendering:* Corresponding outputs match `Exact` (or operator-approved scoped equivalence) within the claimed scope.

For multi-operation frames, the witness additionally records the **canonical operation sequence** (ordered draws/clears/updates with producer→consumer dependencies) and `addPresentedHandler:` records. Successful live presentation (E.3c) is kept strictly distinct from scientifically accepted faithful complete-frame rendering (Phase F).

### 2.2 Semantic Operation-Sequence Correspondence & Nondeterministic Inputs (Resolves S22)
Zero omitted operations does **not** prove two runs performed the same work in the same order. For each claimed scope, the trusted acceptance report establishes:
1. **Executable & environment provenance:** Separate original and live executable/dylib SHA-256s, settings digests, and display geometry.
2. **Canonical operation-sequence correspondence:** Compare meaningful operations at the canonical workload boundary—draws, clears, resource updates, producer→consumer target dependencies, and presentation boundaries—**not** raw GL-vs-Metal API call traces. Initially assembled via a trusted correspondence report from admitted witnesses; automate only recurring checks.
3. **Nondeterministic original inputs:** As recorded in `docs/knowledge/gfx/draw/_GfxDraw.md`, certain sampled textures are process- and time-dependent. Separate original and live runs with different nondeterministic texture payloads must be classified as **non-corresponding inputs** (`Incomparable/incomplete`), never misclassified as Metal rendering divergence (and deterministic/fixed-seed or matched-input scenes are used for pixel-exact original-vs-Metal claims).
4. **Verbatim `tools/compare.py` integration (R27):** Call `compare_pixels(reference: bytes, actual: bytes, *, width, height, reference_layout, reference_origin, actual_layout, actual_origin)` directly and retain its exact fields (`mismatched_pixels`, `max_channel_error`, `alpha_mismatches`, `exact`). Exactness (`0` mismatched pixels) is the sole automatic default; any future `Approved scoped equivalence` requires a proven numerical mechanism, named domain, material-error negative control, and explicit operator approval.

### 2.3 Independent Three-Way Pairwise Reporting (R27)

| Pairwise Relationship | Allowed Outcomes |
| --- | --- |
| **Original EU4 ↔ Metal** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, `Approved scoped equivalence` |
| **Original EU4 ↔ Reconstructed GL** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, or `Documented scope gap` |
| **Reconstructed GL ↔ Metal** | `Exact`, `Diagnostic divergent`, `Incomparable/incomplete`, or `Documented scope gap` |

---

## 3. Objective Minimum Representative Coverage Matrix (Resolves S23)

Exact scenes and settings are operator-approved when reachable; rectangular updates are required only if an approved scene exercises them:

| Scope | Objective Minimum Acceptance Criterion |
| --- | --- |
| Initialization | Successful exclusive initialization, zero trapped GL calls, clean shutdown |
| First causally qualified rendering checkpoint | Correspondence-established `Exact` result with load-bearing omission control on defined pre-operation storage (distinct from E.3b integration-only checkpoint — V02) |
| Complete presentation | Complete frame with zero omitted required ops and verified `addPresentedHandler:` |
| Multi-frame continuity | At least 2 consecutive frames (`N -> N+1`) with a meaningful retained-resource dependency |
| Representative menu | Named bounded menu scene with canonical sequence correspondence and `Exact` (or approved) pixels |
| Representative map | Named bounded game-world scene with canonical sequence correspondence and `Exact` (or approved) pixels |
| Resource lifecycle | Observed resource updates and destruction/recreation, including stale-identity refusal |
| Settings change | One authentic relevant resize or settings transition verified end-to-end |

---

## 4. Function Classification & Honest LOC Accounting (Resolves S26)

| Component | Classification | Owner / Location |
| --- | --- | --- |
| `compare_pixels`, `compare_observations`, `tools/evidence.py` | **Existing verified** | `tools/compare.py`, `tools/evidence.py` |
| Opt-in live milestone witness writer (implemented once in E.3b; extended only when broader Phase F scopes require it) | **Proposed** (budgeted in E.3b — no double-counting, T16/T18) | `renderer/live/` (reusing existing `sha256.h` & JSON helpers) |
| Demand-driven E.4 capabilities (indexed base-vertex, mip/compressed dynamic textures, subregion update, resolve) | **Evidence-dependent** | `renderer/workload.{h,mm}`, `renderer/metal/backend.{h,mm}`, `renderer/engine/` |

**LOC & retirement accounting (`AGENTS.md` §8 — reconciled without double-counting, T18):**
- **Phase F witness enabling code:** Implemented and budgeted inside **E.3b** (`+0` separate baseline witness LOC in Phase F; only incremental multi-op sequence extensions budgeted per scope if needed).
- **E.4 capability slices:** Not speculatively estimated upfront; each observed gap is budgeted individually when it becomes load-bearing (naming exact added/removed/net LOC, reused functions, retired helpers, and updated linker deployment closure in `docs/budget.md`).

---

## 5. Compact 5-Field Work Order (Reusable Template for Each E.4 / Phase F Slice)

```text
Base and objective:
  Accepted E.3c (or prior E.4 slice) commit. Close the next original-GL-observed
  capability gap for <named row in coverage matrix> and produce the trusted
  Phase F correspondence & 3-way pairwise verdict.
Scope and owner:
  Existing renderer/engine/, renderer/workload.{h,mm} (trusted validator update
  if contract extends), renderer/metal/backend.{h,mm}, opt-in witness in
  renderer/live/, and tools/compare.py. No generalized correspondence/tolerance engine.
Evidence and resources:
  Original-GL gap inventory, deterministic/matched-input bounded-session capture,
  and per-slice added/removed/net LOC envelope approved under AGENTS.md §8.
Verification:
  Canonical op-sequence + provenance correspondence check; compare_pixels()
  exact verdict; incompleteness & omission negative controls; independent
  qualification at frozen milestone boundary.
Stop/report:
  Stop if scope hits an unverified ABI, nondeterministic input mismatch, or
  unapproved runtime compiler; report SHAs, pairwise verdicts, added/removed/net
  LOC, and measured deployment closure.
```
