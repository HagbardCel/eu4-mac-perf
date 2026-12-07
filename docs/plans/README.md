# Next-Stage Architecture and Implementation Plans

**Status:** Reconciled technical plans for operator review (revised per PR #341 first review R01–R34 and second review S01–S27); not an implementation authorization, budget approval, live-session authorization, or validator-revision approval.  
**Base revision:** `origin/redevelopment` at `dd523c37` (PR `#340` acquisition merge, `9c64b577`; prior PR `#339` consolidation base `e1970860`).  
**Maintained census at base:** `36,030` LOC (approved operational closure ceiling in [docs/budget.md](../budget.md)).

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
  e2["Stage E.2 (a/b)\nEmpty Live Seed, Dynamic\nTables & Extracted Clear"]
  e3a["E.3a\nExclusive Init & GL Guard"]
  e3b["E.3b\nFirst Engine GPU Checkpoint"]
  e3c["E.3c\nFirst Complete + Multi-Frame Present"]
  e4f["Stage E.4 & Phase F\nDemand-Driven Expansion &\nEvidence-Based Acceptance"]
  s2["Step 2\nMeasurement-Driven\nMetal Optimization"]

  base --> e0a --> e1 --> e2 --> e3a --> e3b --> e3c --> e4f --> s2
  base -.-> e0d -.-> e3a
  base -.-> e0b -.-> e3b
  base -.-> e0c -.-> s2
  base -.-> p1 -.-> e4f
  e4f -.->|"any cap needed for E.3b/E.3c\npulled forward on demand"| e3b
```

## Stage Plan Documents

| Stage | Document | Primary Deliverable |
| --- | --- | --- |
| **E.0** | [stage-e0-feasibility-and-discovery.md](stage-e0-feasibility-and-discovery.md) | Four decoupled discovery tracks: **E.0a** (E.1 draw + CB/state ABI), **E.0b** (retained shader/variant discovery), **E.0c** (Rosetta profiler check), **E.0d** (live ABI & x86-64 patching verification for E.3a). |
| **E.1** | [stage-e1-minimal-engine-seam-and-incremental-qualification.md](stage-e1-minimal-engine-seam-and-incremental-qualification.md) | Engine-owned `_GfxDraw` translation (`gfx_draw_prepare`/`gfx_draw_commit_state`, explicit typed inputs, bounded `GfxDrawScratch`), distinct incremental replay/lifecycle/engine qualification inputs, and `x86_64` + `arm64` mandatory cases. |
| **E.2** | [stage-e2-incremental-clear-and-demand-driven-resources.md](stage-e2-incremental-clear-and-demand-driven-resources.md) | Empty live seed admission, single authoritative synthetic-workload descriptor view + liveness, transactional dynamic target/program lifecycle, extracted per-op clear helpers, and trusted validator updates. |
| **E.3** | [stage-e3-exclusive-live-metal-integration.md](stage-e3-exclusive-live-metal-integration.md) | Exclusive live Metal integration (E.3a/E.3b/E.3c), dispatch-classified GL fail-stop guards, `Eu4LiveEngineContext` resource/registry boundary, lazy null/default back-buffer resolution, named `adapter_metal.mm` extractions, and `addPresentedHandler:` verification. |
| **E.4 / F** | [stage-e4-representative-scope-expansion-and-phase-f.md](stage-e4-representative-scope-expansion-and-phase-f.md) | Capability gap register, milestone-scoped live correspondence witness route, semantic operation-sequence comparison, nondeterministic-input handling, independent 3-way verdicts, and 8-row minimum coverage matrix. |
| **Step 2** | [stage-step2-measurement-driven-metal-optimization.md](stage-step2-measurement-driven-metal-optimization.md) | Measurement-driven Loop B optimization with split qualification vs. live-binary provenance, explicit 8-quantity statistical contract, GPU span vs. sum distinction, and conditional instrumentation. |
| **Review** | [review-reconciliation-pr341.md](review-reconciliation-pr341.md) | Complete reconciliation tables for First Review (`R01–R34`) and Second Review (`S01–S27`), confirming full agreement across all findings. |
