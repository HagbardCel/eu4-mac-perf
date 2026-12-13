# EU4 migration assessment

**Reviewed baseline** — `redevelopment` at `e251536e` on 2026-12-12, through PR #361.
[PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) records [six operator decisions](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12).
The operator has approved [amended decisions and two operating requirements](decision-options.md#final-operator-decisions) for adoption. This assessment changes documentation only.

## 1. Executive verdict

**[Selective engine-level migration](decision-options.md#where-should-the-migration-boundary-sit) is the production choice.**
The agent owns the investigation and the intervention boundary. Judge each choice by the fidelity and total complexity of the resulting native Metal renderer. A small change that forces permanent GL emulation can cost more than replacing a coherent capability. Rebuilding compatible scene management expands the behavior that must be qualified.

| Baseline finding | Implication for the [permanent mission](realignment-roadmap.md#1-permanent-mission) |
| --- | --- |
| [Exclusive Metal continuation](../knowledge/gfx/buffers/_GfxSetVertexBuffers.md#next-metal-guard) reached a guarded entry after the clear. No live Metal draw or presentation was demonstrated. | A stop is evidence about reachability. [The function dossier](../knowledge/gfx/buffers/_GfxSetPrimitiveType.md) leaves the design choice open. |
| [Vertex binding observations](../status.md#a42-_gfxsetvertexbuffers-reconstruction-2026-12-1112) detected a missing store before any draw. The independent regression corpus covers 14 cases and no live injected replacement. | Keep direct observations of consequential effects. Distinguish an agent's diagnostic finding from an independent verdict. |
| Candidate libraries can change within a session. The [checkpoint and trace restrictions](architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) constrain development of the instruments themselves. | Let the agent extend, execute and checkpoint diagnostic acquisition within the operational envelope. The validator controls acceptance. |
| [Headless history](architecture-and-scope-gaps.md#native-goal-entry-and-continuation) includes a turn that ended before continuation was armed. | Run the mission through native DSH `/goal`. Retain session traces to check continuation and assess scientific progress per effort. |
| The [inventory](../knowledge/gfx/inventory.md) classifies 92 entries. Live reconstructed GL selects one of two CPU substitutions. | Treat classifications as hypotheses. Establish faithful GL behavior for each replacement while allowing Metal to own its GPU architecture. |
| Source exceeds the 29,500-line target by 21,990 lines (74.5%). A narrow setter change added 907 lines. | Evaluate whole responsibilities for retirement. Fund migration through consolidation under the [zero net growth ceiling](realignment-roadmap.md#aggregate-source-allowance). |

## 2. Source census

The [repository census](../budget.md#reproducing-the-census) assigns each tracked source file once.
The PR #350 merge (`55276af0`, same tree as `4b50654a`) and PR #361 merge bound the eleven-PR interval.
Documentation in `docs/` plus the root README and AGENTS files grew from 17,170 to 20,649 lines outside this count.

| Responsibility | Before #351 | Through #361 | Net |
| --- | ---: | ---: | ---: |
| Tests | 11,667 | 13,922 | +2,255 |
| Independent qualification | 5,381 | 6,591 | +1,210 |
| Acquisition, adapters and replay | 5,808 | 6,464 | +656 |
| Metal | 4,432 | 4,432 | 0 |
| Live execution and patching | 2,643 | 3,852 | +1,209 |
| Workload | 3,692 | 3,692 | 0 |
| Research | 2,611 | 3,379 | +768 |
| Shared primitives | 2,453 | 2,724 | +271 |
| OpenGL | 1,917 | 1,917 | 0 |
| Engine | 1,661 | 1,785 | +124 |
| Shader translation | 1,303 | 1,303 | 0 |
| Agent | 1,036 | 1,190 | +154 |
| Build and configuration | 201 | 239 | +38 |
| **Total** | **44,805** | **51,490** | **+6,685** |

The 232 lines in `tools/candidate.py` count as acquisition.
Tests and qualification total 20,513 lines. Adding acquisition, workload, research, shared primitives and agent integration gives 38,162 (74.1%).
That grouping includes scientific semantics, evidence acquisition and safety controls. It measures where code lives and gives no estimate of removable overhead.

## 3. Reading the assessment

- [Permanent mission](realignment-roadmap.md) defines the scientific method, native goal, decision authority and binding source ceiling.
- [Decision record](decision-options.md) explains the alternatives, R01–R11 and the minimum changes for adoption.
- [Technical findings](architecture-and-scope-gaps.md) distinguish measured behavior, DSH trace facilities and remaining gaps.
- [Component audit](component-audit-and-consolidation.md) applies responsibility-level retirement, independent qualification and proportionate verification.

The [active instructions](../../AGENTS.md), [architecture](../architecture.md), [budget](../budget.md) and [launcher](../../dsh/README.md) still describe the current operating model. This revision implements no changes to them or the approved validator. It authorizes no session, merge or workspace cleanup.
