# Next-Stage Architecture and Implementation Plans

**Status:** Reconciled technical plans for operator review; not an implementation authorization, budget approval, live-launch authorization, or validator-revision approval.  
**Base revision:** `origin/redevelopment` at `dd523c37` (PR `#340` acquisition merge, `9c64b577`; prior PR `#339` consolidation base `e1970860`).  
**Maintained census at base:** `36,030` LOC (approved operational closure ceiling in [docs/budget.md](../budget.md)).

## Core Architectural Invariants

All stage plans below adhere strictly to [AGENTS.md](../../AGENTS.md) and [docs/architecture.md](../architecture.md):

1. **One canonical owner per responsibility:**
   - `renderer/engine/` owns recovered EU4 `_Gfx*` ABI and CPU-side engine state semantics.
   - `renderer/workload.h` / `renderer/workload.mm` own the typed rendering contract and per-operation admission (`eu4_workload_admit_seed`, `eu4_workload_admit_operation`, `eu4_workload_admit_texture`).
   - `renderer/gl/backend.{h,c}` owns faithful OpenGL rendering (ordered and incremental).
   - `renderer/metal/backend.{h,mm}` owns Metal rendering (ordered and incremental).
   - `renderer/adapter.{h,_gl.mm,_metal.mm}` owns device/context creation, command submission, completion, readback, and—in live mode—presentation.
   - `validation/qualify.py` and `validation/host.mm` own independent qualification, trusted ABI enforcement, reference selection, and verdicts.
2. **No second renderer, no live GL/Metal interop:** Offline replay and live execution share the same typed contract (`Eu4Operation`) and incremental backend (`metal_incremental_*`). Live execution never serializes workloads to disk, never falls back to original GL after Metal takeover, and never skips consequential unsupported calls.
3. **Simplicity and zero technical debt:** Every function proposed below extends an existing boundary only when a demonstrated rendering outcome requires it. No speculative frameworks, custom test runners, or runtime shader compilers are introduced ahead of measured need.
4. **Source budget discipline:** One aggregate census ledger with two views (functional responsibility and measured native deployment closure), retiring `29,500` as an active near-term delivery gate (retained as historical context) once approved by the operator, and governing each stage via bottom-up per-package LOC envelopes under `AGENTS.md` §8.

## Stage Dependency Map

```mermaid
flowchart LR
  base["Base: origin/redevelopment (dd523c37)"]
  e0["Stage E.0\nFeasibility & Discovery"]
  e1["Stage E.1\nMinimal Engine Seam &\nIncremental Qualification"]
  e2["Stage E.2\nIncremental Clear &\nDemand-Driven Resources"]
  e3["Stage E.3 (a/b/c)\nExclusive Live Metal\nInit -> Checkpoint -> Present"]
  e4f["Stage E.4 & Phase F\nScope Expansion &\nCorrespondence Acceptance"]
  s2["Step 2\nMeasurement-Driven\nMetal Optimization"]
  p1["Parallel P1\nPrograms 262/346\nUniform-Array Proof"]

  base --> e0
  e0 --> e1
  e1 --> e2
  e2 --> e3
  e3 --> e4f
  e4f --> s2
  base -.-> p1
  p1 -.-> e4f
```

## Stage Plan Documents

| Stage | Document | Primary Deliverable |
| --- | --- | --- |
| **E.0** | [stage-e0-feasibility-and-discovery.md](stage-e0-feasibility-and-discovery.md) | Selected first authentic draw, `BuildGLSL` variant/interface inventory, x86-64 ABI/trampoline verification, and Rosetta profiler availability report. |
| **E.1** | [stage-e1-minimal-engine-seam-and-incremental-qualification.md](stage-e1-minimal-engine-seam-and-incremental-qualification.md) | One host-callable recovered `_GfxDraw` seam driving `metal_incremental_*`/`gl_incremental_*`, plus independent incremental qualification in `validation/qualify.py`. |
| **E.2** | [stage-e2-incremental-clear-and-demand-driven-resources.md](stage-e2-incremental-clear-and-demand-driven-resources.md) | Incremental `EU4_OP_CLEAR` (`_GfxClear`), dynamic target/program lifecycle extensions, and demand-driven engine state/resource setters. |
| **E.3** | [stage-e3-exclusive-live-metal-integration.md](stage-e3-exclusive-live-metal-integration.md) | Exclusive live Metal takeover split into **E.3a** (`_GfxInit` + `CAMetalLayer` handoff), **E.3b** (first engine-driven live GPU checkpoint), and **E.3c** (first complete live presentation). |
| **E.4 / F** | [stage-e4-representative-scope-expansion-and-phase-f.md](stage-e4-representative-scope-expansion-and-phase-f.md) | Demand-driven menu/map coverage, parallel P1 resolution for programs `262`/`346`, and **Phase F** correspondence-verified acceptance (`Exact` / `Diagnostic divergent` / `Incomparable-incomplete` / `Approved scoped equivalence`). |
| **Step 2** | [stage-step2-measurement-driven-metal-optimization.md](stage-step2-measurement-driven-metal-optimization.md) | Measurement-driven Loop B Metal optimization under Rosetta with A/B/A trials, cold/warm separation, and `0`-pixel exactness locks. |

## Compact 5-Field Work-Order Convention

Per the reconciled operational policy, each stage plan ends with a compact 5-field work order (`Base and objective`, `Scope and owner`, `Evidence and resources`, `Verification`, `Stop/report`) ready for local or DSH execution without duplicating permanent rules from `AGENTS.md`.
