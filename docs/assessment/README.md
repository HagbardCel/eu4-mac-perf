# EU4 migration assessment

**Reviewed baseline** — `redevelopment` at `e251536e` on 2026-12-12, through PR #361.
[PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) records [six operator decisions](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12).
The operator approved the [migration direction](decision-options.md#final-operator-decisions). The current role-separated policy in [budget](../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) anchors harness accounting at `bd719b90` (`B0 = 54,390`) and keeps migration growth informational; historical approvals (including the 54,448 total-equivalent ceiling and recorded 500-LOC overlap) remain historical records. The corrective PR #373 requires an explicit operator decision on its reported cumulative harness allowance increase.

## Adoption status

The plans below describe the goal-driven DSH session that the
[outer loop](../plans/live-shadow-replay-loop.md#phase-4--cut-over-and-remove-redundant-functionality)
replaced. They are kept as history. Links to `dsh/run.py`, its plugin, profile
and tests, and to sections of the operating guide and architecture about that
session, resolve at `f768240d`. The binding rules are now in
[AGENTS.md](../../AGENTS.md), [architecture](../architecture.md#agent-integration)
and the [operating guide](../operation.md). The `dsh/` folder has since become
`agent/`, and its operating guide `docs/operation.md`.

The [scientific continuation assessment](implementation/08-scientific-continuation.md) specifies how DSH can carry an active question across rounds and windows and evaluate retained evidence before advancing it. It records the implementation scope and estimated allowance for operator review.

Implementation plans **1 (mission and architecture)** and **2 (authority and source budget)** are **adopted** by [commit `7b060cb7`](https://github.com/HagbardCel/eu4-mac-perf/commit/7b060cb7b3376ebb54cbe715b612970280314576) with corrective revisions [commit `8c9caa6c`](https://github.com/HagbardCel/eu4-mac-perf/commit/8c9caa6c48f353cf94d22b429f7fcb711c68413e) and [commit `d1e554b9`](https://github.com/HagbardCel/eu4-mac-perf/commit/d1e554b9f81a153a643beaa7b994fbcd5989627a). The binding rules are self-contained in [AGENTS.md](../../AGENTS.md#1-mission-and-authority) (since condensed into §§1–8), [architecture](../architecture.md#reconstruction-methodology) (reconstruction methodology, owners, layers, native agent integration and qualification), [budget](../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18), [evidence](../evidence.md#evidence-root-versus-protected-subtrees) and the [DSH operating guide](../../dsh/README.md#normal-operating-mode). The [entry-document corrections](implementation/01-mission-and-architecture.md#correct-the-entry-documents-during-adoption) are applied in [status](../status.md), [texture guide](../workload.md#textures-bindings-and-samplers), [renderer index](../knowledge/renderer/README.md) and [root README](../../README.md#qualify). Plans 3–6 are implemented; plan 7 activates continuous autonomous migration as the normal development environment. Every authorized session pursues the same permanent objective with dynamically determined scientific scope, and the deferred Phase 4–6 operational acceptance is an external evaluation of normal autonomous work. Adoption records policy only: it supplies no launcher, execution or scientific evidence and does not activate new permissions in a running session. Historical decisions below and in the roadmap remain intact.

## 1. Executive verdict

**[Selective engine-level migration](decision-options.md#where-should-the-migration-boundary-sit) is the production choice.**
The agent owns the investigation and the intervention boundary. Judge each choice by the fidelity and total complexity of the resulting native Metal renderer. A small change that forces permanent GL emulation can cost more than replacing a coherent capability. Rebuilding compatible scene management expands the behavior that must be qualified.

| Baseline finding | Implication for the [permanent mission](realignment-roadmap.md#1-permanent-mission) |
| --- | --- |
| [Exclusive Metal continuation](../knowledge/gfx/buffers/_GfxSetVertexBuffers.md#next-metal-guard) reached a guarded entry after the clear. No live Metal draw or presentation was demonstrated. | A stop is evidence about reachability. [The function dossier](../knowledge/gfx/buffers/_GfxSetPrimitiveType.md) leaves the design choice open. |
| [Vertex binding observations](../status-history.md#a42-_gfxsetvertexbuffers-reconstruction-2026-12-1112) detected a missing store before any draw. The independent regression corpus covers 14 cases and no live injected replacement. | Keep direct observations of consequential effects. Distinguish an agent's diagnostic finding from an independent verdict. |
| Candidate libraries can change within a session. The [checkpoint and trace restrictions](architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) constrain development of the instruments themselves. | Let the agent extend, execute and checkpoint diagnostic acquisition within the operational envelope. The validator controls acceptance. |
| [Native DSH](architecture-and-scope-gaps.md#native-goal-entry-and-continuation) supports interactive goal creation. A headless task alone does not establish an armed goal. | The [canonical route](realignment-roadmap.md#one-native-dsh-goal) uses the existing web launcher. After adoption it will print a copyable `/goal` command. The operator submits it once in the browser. DSH drives subsequent work. |
| The [inventory](../knowledge/gfx/inventory.md) classifies 92 entries. Live reconstructed GL selects one of two CPU substitutions. | Treat classifications as hypotheses. Establish faithful GL behavior for each replacement while allowing Metal to own its GPU architecture. |
| Historical evidence records what a particular implementation established. | [Backwards compatibility is not a project objective.](component-audit-and-consolidation.md#scientific-continuity) Keep the evidence and its provenance when retiring old interfaces. |
| Source exceeds the 29,500-line target by 21,990 lines (74.5%). A narrow setter change added 907 lines. | Evaluate whole responsibilities for retirement. Harness growth is accounted cumulatively under the [role-separated policy](../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18); migration growth is informational and no deletion-funded allowance applies. |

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

## 3. What approval establishes

This assessment records **policy approval**. Documentation review and merge determine what enters the repository. Neither activates the policy. **Adoption** requires updating the [binding instructions](../../AGENTS.md), [architecture](../architecture.md), [budget](../budget.md) and conflicting restrictions.

| Claim | Evidence required |
| --- | --- |
| Operational readiness | Demonstrate bounded goal continuation, diagnostic execution, checkpoints, termination and history recovery. Report offline and live coverage separately. Live authority requires protected acquisition and cleanup controls. |
| Readiness to investigate a capability | Establish the necessary instrumentation, artifact bindings and corresponding observations. For example, [routing a G request](implementation/03-scientific-tools-and-checkpoints.md#route-reconstructed-gl-capture-during-adoption) alone supplies no reconstructed draw. |
| Migration progress | Authentic evidence establishes additional execution or behavior. Claim correctness only for effects supported by the [applicable comparisons](implementation/07-autonomous-migration.md#decide-what-the-observations-establish). |

See the [seven implementation plans](realignment-roadmap.md#implementation-plans), [minimum adoption requirements](decision-options.md#minimum-adoption-requirements), [technical findings and session records](architecture-and-scope-gaps.md) and [consolidation and qualification](component-audit-and-consolidation.md). This revision authorizes no session, merge or workspace cleanup.
