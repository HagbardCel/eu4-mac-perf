# Next-Stage Architecture and Implementation Plans

**Status:** Reconciled technical plans ready for roadmap merge (revised per PR #341 reviews R01–R34, S01–S27, T01–T18, U01–U15, and final consistency closure V01–V07); merging accepts the architectural roadmap only and is not an implementation authorization, budget approval, live-session authorization, or validator-revision approval. **A0 (2026-12-09):** development is now ordered by the OpenGL-first autonomous reconstruction loop in [autonomous-reconstruction-handover.md](autonomous-reconstruction-handover.md); the E.3b/E.3c/E.4/Phase F documents remain the functional and scientific milestones they describe, with unchanged acceptance requirements.
**Base revision:** `origin/redevelopment` at `eeafd46e` (PR `#353` E.3b merge). The prior base was `dd523c37` (PR `#340` acquisition merge, `9c64b577`; prior PR `#339` consolidation base `e1970860`).
**Maintained census at base:** `46,624` LOC (E.3b approved implementation `46,584` plus `40` acknowledged verification-only lines; [docs/budget.md](../budget.md#a0-baseline-and-reuse--retirement-audit); historical architectural complexity target remains `29,500` LOC as complexity visibility alongside operator-approved scientific expansion exceptions).

## Governing Policies (By Reference)

Permanent ownership boundaries, simplicity/zero-debt rules, independent qualification, bounded live-session authorization, and `AGENTS.md` §8 growth-approval rules live in [AGENTS.md](../../AGENTS.md), [docs/architecture.md](../architecture.md), [docs/evidence.md](../evidence.md), and [docs/budget.md](../budget.md).

### Function-Header Completeness Standard (Agreed R34 Standard)

Every load-bearing function or capability in these plans is classified into one of four states:
- **Existing verified:** Already implemented at `dd523c37` (exact source file and applicable domain named).
- **Existing requiring extension:** Implemented at `dd523c37`, with its concrete limitation and mechanical refactoring named.
- **Proposed:** Complete signature retained only when owner, inputs, outputs, failure semantics, callers, and lifetimes are fully defined without delegating unresolved work to an unowned callback.
- **Evidence-dependent:** Unresolved original binary ABI or runtime fact; exact missing evidence and decision gate named without inventing speculative structs.

## Revised Stage Dependency Graph

Discovery tracks block **only** the specific milestone that consumes their results. E.2, E.3, and E.4 form a demand-driven integration loop rather than rigid capability buckets.

```mermaid
flowchart LR
  base["Base: origin/redevelopment (dd523c37)"]
  e0a["E.0a (E.1 prereq)\nFirst Draw & _GfxDraw ABI"]
  e0b["E.0b (E.3b prereq)\nShader Interface & Variants"]
  e0c["E.0c (Step 2 prereq)\nRosetta Profiler Check"]
  e0d["E.0d (E.3a prereq)\nLive ABI & Patching Verify"]
  p1["Parallel P1\nPrograms 262/346"]

  e1["Stage E.1\nHost _GfxDraw Seam &\nIncremental Qualification"]
  e2seed["E.2a-seed\nEmpty Live Seed &\nFallback Texture Lifecycle"]
  e2dyn["E.2a-dyn\nDynamic Targets/Programs &\nNative Incremental Clear"]
  e2b["E.2b (demand-driven)\nSealed-ABI _GfxClear &\nEngine Setters"]
  e3a["E.3a\nExclusive Init, GL Guard &\nGeneralized Live Launch"]
  e3b["E.3b\nFirst Engine GPU Checkpoint\n& Shared Witness"]
  e3c["E.3c\nFirst Complete + Multi-Frame Present"]
  e4f["Stage E.4 & Phase F\nDemand-Driven Expansion &\nEvidence-Based Acceptance"]
  s2["Step 2\nMeasurement-Driven\nMetal Optimization"]

  base --> e0a --> e1 --> e2seed --> e3a --> e3b --> e3c --> e4f --> s2
  e2seed --> e2dyn --> e3b
  e2dyn -.-> e2b -.-> e3b
  base -.-> e0d -.-> e3a
  base -.-> e0b -.-> e3b
  base -.-> e0c -.-> s2
  base -.-> p1 -.-> e4f
  e4f -.->|"any cap needed for E.3b/E.3c\npulled forward on demand"| e3b
```

## A0 development ordering (2026-12-09)

The permanent loop is original investigation → live reconstructed OpenGL →
live reconstructed Metal → live differential → regression qualification.
A1–A5 change the **development ownership and dependency order**; they do not
remove or weaken the milestones below.

| Package | Purpose | Depends on |
| --- | --- | --- |
| **A1** Autonomous live execution | Per-run candidate admission, multiple authorized live configurations, DSH dispatch, process-owner reuse, native tracing access | E.3b baseline; existing `tools/original_process.py`, `dsh/` |
| **A2a** Minimal live GL replacement | CPU-side `_Gfx*` replacement through the existing patch and engine semantics; no GL resource registry | A1 |
| **A3a** Minimal live function differential | Observe the installed replacement and compare its effects; reuse the LLDB trace/schema where feasible | A2a |
| **First O/G/M proof** | One capability with original, live reconstructed-GL and live Metal evidence | A2a, A3a |
| **A2b** Rendering-affecting GL seam | Authentic context, resource identity ownership, state restoration, direct typed incremental submission | First proof; reached rendering boundary |
| **A3b** Live rendering differential | Trusted correspondence admission plus existing output comparison | A2b; Phase F correspondence requirements |
| **A4** Autonomous pilot | Complete one existing capability's full O/G/M cycle, then one newly selected capability from the frontier | A1–A3 |
| **A5** Autonomous reconstruction | Demand-driven expansion of live-qualified functionality | A4 |

Individual capability selection and validation inside a recorded reconstruction
envelope do not require separate operator approval; trusted-infrastructure
changes, budget increases, session extension and promotion do
([AGENTS.md](../../AGENTS.md#authorization-envelope)). Details, owners, gaps and
verification are in
[autonomous-reconstruction-handover.md](autonomous-reconstruction-handover.md).

## Stage Plan Documents

| Stage | Document | Primary Deliverable |
| --- | --- | --- |
| **E.0** | [Feasibility and discovery](stage-e0-feasibility-and-discovery.md) | E.0a–E.0d research complete within the linked scopes. [E.0a](../knowledge/gfx/e0a-draw-abi.md) feeds E.1, [E.0b](../knowledge/renderer/e0b-shader-discovery.md) feeds E.3b, [E.0c](../knowledge/renderer/e0c-profiler-availability.md) feeds Step 2, and [E.0d](../knowledge/gfx/e0d-live-patching-abi.md) feeds E.3a. |
| **E.1** | [stage-e1-minimal-engine-seam-and-incremental-qualification.md](stage-e1-minimal-engine-seam-and-incremental-qualification.md) | Backend-independent engine `_GfxDraw` seam scoped by E.0a, 4 single-architecture mandatory qualification cases (`x86_64` + `arm64`), no unnecessary GL incremental adapter. |
| **E.2** | [stage-e2-incremental-clear-and-demand-driven-resources.md](stage-e2-incremental-clear-and-demand-driven-resources.md) | Split into **E.2a-seed** (empty seed + native null-range audit + fallback-texture lifecycle), **E.2a-dyn** (authoritative runtime descriptors, shared validators, `EU4_ATTACHMENT_UNDEFINED`, native canonical incremental clear), and **E.2b** (sealed-ABI `_GfxClear` & setters). |
| **E.3** | [stage-e3-exclusive-live-metal-integration.md](stage-e3-exclusive-live-metal-integration.md) | Scoped **E.3a** (init, fallback texture, GL guards, generalized `original_process.py` launch), **E.3b** (shader/artifact extraction, unified texture/target registry, lazy default target, reserve-before-allocate, checkpoint + witness), and **E.3c** (`Eu4PresentRecord` safe async lifetime + `metal_incremental_complete` multi-frame). |
| **E.4 / F** | [stage-e4-representative-scope-expansion-and-phase-f.md](stage-e4-representative-scope-expansion-and-phase-f.md) | Capability gap register, payload-level input equivalence (including prior depth/stencil), integration vs. causal omission distinction, canonical operation-sequence comparison, 3-way verdicts, and 8-row coverage matrix. |
| **Step 2** | [stage-step2-measurement-driven-metal-optimization.md](stage-step2-measurement-driven-metal-optimization.md) | Measurement-driven Loop B optimization with split provenance (`verdict: "pass"` + all cases `"exact"`), receipt-derived A/A calibration, explicit tail-regression policy, GPU span vs. sum distinction, and conditional instrumentation. |
| **A0–A5** | [autonomous-reconstruction-handover.md](autonomous-reconstruction-handover.md) | A0 frozen baseline, historical recovery inventory, confirmed autonomy blockers and the prioritized A1–A5 handover backlog. |
| **Review** | [review-reconciliation-pr341.md](review-reconciliation-pr341.md) | Complete reconciliation tables for Reviews 1–5 (`R01–R34`, `S01–S27`, `T01–T18`, `U01–U15`, `V01–V07`) and verified aggregate LOC arithmetic. |
