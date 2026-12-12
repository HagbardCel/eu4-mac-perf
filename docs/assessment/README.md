# EU4 migration assessment

**Reviewed baseline** — `redevelopment` at `e251536e` on 2026-12-12, through PR #361.
[PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) records [six operator decisions](realignment-roadmap.md#3-approved-operator-decisions-2026-12-12).
The [change options](decision-options.md) distinguish those decisions from the recommendations under review.

## 1. Executive verdict

**Resume at the latest observed Metal stop in the next authorized session.**
The strongest reason to change course is the cost of extending trusted tools for narrow observations while the first live Metal draw remains out of reach.
A second implementation of every original GL service would increase that cost. Use the original engine wherever compatibility is demonstrated, validate necessary replacements in reconstructed OpenGL (G) and compare exclusive Metal (M) directly with both G and original EU4 (O).

| Question | Established at the baseline | Consequence |
| --- | --- | --- |
| How far did exclusive Metal run? | [Continuation after the corrected clear](../knowledge/gfx/buffers/_GfxSetVertexBuffers.md#next-metal-guard) stopped at `_GfxSetPrimitiveType` (`0x15ea76f`). No live Metal draw or presentation was demonstrated. | Investigate the original primitive conversion and its consumer before deciding whether to replace it. |
| What agreed with the original? | [Three-way observations](../status.md#a42-_gfxsetvertexbuffers-reconstruction-2026-12-1112) cover a particular vertex binding. Omitting the count store changed 4 to 0 and was detected before any draw. | Keep that diagnostic power as rendering comparisons expand. Neither buffer contents nor later draw consumption follows from the binding result. |
| Can the agent advance? | Candidate libraries can change within a bounded session. Continuation accepts several guards. Trusted replacement traces admit only two functions. Live shader linkage still needs a matching prepared program. | Reuse the current routes until an actual missing observation, interface or admission rule blocks the next experiment. |
| How much GL is needed? | The [inventory](../knowledge/gfx/inventory.md) classifies 92 entries (37 retain, 51 replace, 4 undetermined). Live G selects one of two CPU substitutions. | Treat classifications as hypotheses. Rendering substitutions require the maintained GL backend on EU4's active context. |
| What has independent qualification established? | The [recorded result](../status.md#a42-_gfxsetvertexbuffers-reconstruction-2026-12-1112) covers 14 regression cases. None executes a live injected replacement in EU4. | Keep the regression gate. Add trusted live coverage as corresponding original observations become available. |
| Where is complexity concentrated? | Maintained source exceeds the 29,500-line architectural target by 21,990 lines (74.5%). The last setter change added 907 lines, including 228 in qualification and 247 in tests. | Target recurring duplication and unnecessary replacements. Preserving compatible original code can keep the engine layer small. |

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

- [Technical findings](architecture-and-scope-gaps.md) trace the limits of each claim to the implementation and retained evidence.
- [Component audit](component-audit-and-consolidation.md) identifies current consumers, retirement conditions and the assumptions behind the size target.
- [Proposed roadmap](realignment-roadmap.md) ties the next changes to observed behavior and specifies the evidence needed to advance.
- [Decision options](decision-options.md) compare alternatives, address R01–R11 and flag decisions that remain with the operator.

The [project instructions](../../AGENTS.md), [architecture](../architecture.md) and [budget](../budget.md) remain controlling. This assessment grants no session, growth exception, validator change or workspace cleanup.
