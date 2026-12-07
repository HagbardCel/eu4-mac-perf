# Next-Stage Architecture and Implementation Plans

**Status:** Reconciled technical plans for operator review (revised per PR #341 architectural review R01–R34); not an implementation authorization, budget approval, live-session authorization, or validator-revision approval.  
**Base revision:** `origin/redevelopment` at `dd523c37` (PR `#340` acquisition merge, `9c64b577`; prior PR `#339` consolidation base `e1970860`).  
**Maintained census at base:** `36,030` LOC (approved operational closure ceiling in [docs/budget.md](../budget.md)).

## Governing Policies (By Reference)

Permanent ownership boundaries, simplicity/zero-debt rules, independent qualification, bounded live-session authorization, and `AGENTS.md` §8 growth-approval requirements (added/removed/net LOC, simplest credible alternative, superseded code) live in [AGENTS.md](../../AGENTS.md), [docs/architecture.md](../architecture.md), [docs/evidence.md](../evidence.md), and [docs/budget.md](../budget.md). Stage plans below do not restate those rules; they specify only stage-specific design decisions, established-boundary interfaces, verification controls, and LOC/retirement accounting.

## Revised Stage Dependency Graph

Discovery tasks (shader census, Rosetta profiler check, and parallel P1 programs `262`/`346`) block **only** the downstream stage that actually consumes their results. E.2, E.3, and E.4 operate as a demand-driven integration loop driven by authentic original EU4 observations rather than rigid feature buckets.

```mermaid
flowchart LR
  base["Base: origin/redevelopment (dd523c37)"]
  e0a["E.0a (E.1 prereq)\nFirst Draw & _GfxDraw ABI"]
  e0b["E.0b (parallel)\nScoped BuildGLSL Census"]
  e0c["E.0c (parallel)\nRosetta Profiler Check"]
  p1["Parallel P1\nPrograms 262/346"]

  e1["Stage E.1\nHost _GfxDraw Seam &\nIncremental Qualification"]
  e2["Stage E.2\nEmpty Live Seed, Dynamic\nTables & Demand-Driven Clear"]
  e3["Stage E.3 (a/b/c)\nExclusive Live Metal\nInit -> Checkpoint -> Present"]
  e4f["Stage E.4 & Phase F\nDemand-Driven Expansion &\nEvidence-Based Acceptance"]
  s2["Step 2\nMeasurement-Driven\nMetal Optimization"]

  base --> e0a --> e1 --> e2 --> e3 --> e4f --> s2
  base -.-> e0b -.-> e3
  base -.-> e0c -.-> s2
  base -.-> p1 -.-> e4f
  e4f -.->|"any cap needed for E.3c\npulled forward on demand"| e3
```

## Stage Plan Documents

| Stage | Document | Primary Deliverable |
| --- | --- | --- |
| **E.0** | [stage-e0-feasibility-and-discovery.md](stage-e0-feasibility-and-discovery.md) | Decoupled discovery: E.0a (first E.1 draw + `_GfxDraw` ABI) unblocks E.1 immediately; E.0b (`BuildGLSL` link vs. draw-time variant identity) and E.0c (Rosetta profiler check) run in parallel. |
| **E.1** | [stage-e1-minimal-engine-seam-and-incremental-qualification.md](stage-e1-minimal-engine-seam-and-incremental-qualification.md) | Complete-state `_GfxDraw` seam (separating preparation from commit, explicit scratch ownership) + narrow independent incremental qualification and build-closure updates in `validation/qualify.py`. |
| **E.2** | [stage-e2-incremental-clear-and-demand-driven-resources.md](stage-e2-incremental-clear-and-demand-driven-resources.md) | Empty live incremental seed admission, runtime program/target descriptor tables with target-backed texture aliasing & liveness, and demand-driven `_GfxClear`/state extensions. |
| **E.3** | [stage-e3-exclusive-live-metal-integration.md](stage-e3-exclusive-live-metal-integration.md) | Exclusive live Metal integration (E.3a/E.3b/E.3c), enforceable zero-GL boundary, historical bootstrap reuse inventory, shared adapter primitives, authoritative `metal-init-interface.md` contract, and multi-frame presentation lifecycle. |
| **E.4 / F** | [stage-e4-representative-scope-expansion-and-phase-f.md](stage-e4-representative-scope-expansion-and-phase-f.md) | Capability gap register (including rectangular texture update contract), parallel P1 `262`/`346`, evidence-derived Phase F correspondence, 3-way pairwise verdicts, and representative coverage matrix. |
| **Step 2** | [stage-step2-measurement-driven-metal-optimization.md](stage-step2-measurement-driven-metal-optimization.md) | Measurement-driven Loop B optimization with provenance-bound correctness receipts, interleaved A/B/A block statistics, A/A noise calibration, and deferred/conditional timing instrumentation. |
| **Review** | [review-reconciliation-pr341.md](review-reconciliation-pr341.md) | Complete R01–R34 reconciliation table and rationales for the two partial disagreements (R31, R34). |
