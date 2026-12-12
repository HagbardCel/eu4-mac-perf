# Permanent mission and realignment decisions

**Proposed policy.** The [decision options](decision-options.md) explain the changes to the [original approvals](#3-approved-operator-decisions-2026-12-12). The [current rules](../../AGENTS.md) continue to apply alongside the operator's [zero-growth constraint](#aggregate-source-allowance).

## 1. Permanent mission

Migrate authentic EU4 execution autonomously to a faithful, efficient, **native Metal renderer**. Preserve compatible engine behavior. Choose the engine boundary that makes the complete implementation simplest to maintain. Exclude both a general OpenGL compatibility layer on Metal and a comprehensive rewrite of the graphics engine.

Authentic original execution is the empirical authority. Faithful OpenGL reverse engineering and reconstruction are mandatory scientific instruments for every replaced function or capability. They establish the behavior Metal must reproduce while leaving its internal design open.

Within an authorized resource and operational envelope, the agent runs EU4, identifies consequential failures and discrepancies, investigates their causes, chooses what to retain or replace, implements and validates changes, simplifies the renderer and its scientific tools, and continues. The agent chooses the investigations and their order from evidence. Continue until the envelope is exhausted or a genuine blocker prevents further meaningful authorized work.

## 2. Conditions for autonomous work

### Native architecture

Preserve scene management, higher-level orchestration, backend-independent computation and the engine-facing ABI wherever compatible. Compare retention, partial substitution and complete replacement over the affected dependency chain. Include initialization, ownership, downstream readers, translation, validation and the code each option eliminates. A smaller patch can impose more permanent machinery.

Metal owns its GPU resources and their native lifetimes, shader compilation and linkage, pipelines, command submission, synchronization and render passes. An engine-facing token can survive if a local conversion suffices. Avoid a shadow GL state machine or object registry introduced solely to preserve an original entry. Production rendering uses Metal exclusively, without GL fallback or interoperability.

Give each recovered engine behavior one owner. Share genuinely common logic and the canonical typed input contract. Each backend can represent state, manage native storage, compile programs and schedule work differently. Preserve observable resource identity, effective contents, lifetime, update order and prior in-flight reads. Live execution and replay use the same backend implementation wherever both apply.

### Scientific standard

Apply the [reconstruction method](../architecture.md#reconstruction-methodology) to every replacement, including the replaced portion of a mixed function. O is the original executable with original GL. G uses selected faithful substitutions in authentic EU4. M runs authentic EU4 with exclusive Metal.

- **O/G** tests the reconstruction against the original before relying on it for Metal. Demonstrate actual dispatch, no delegation of the claimed effect, and compatible ownership. Rendering substitutions use the maintained GL backend on the active engine context. CPU effects need no artificial rendering work.
- **G/M** helps isolate translation errors within the established G scope. G has independent authority only where qualified.
- **O/M** checks the production result directly against the original. Verify exclusive Metal initialization and actual execution of the intended path. Shared reconstruction errors can survive a G/M comparison.

The agent chooses observations that establish correspondence and consequential effects. Compare corresponding frames exactly and include applicable ABI, state, resource, restoration and submission effects. A matching image can conceal a wrong intermediate value. Keep incomparable observations, unsupported behavior, exploratory execution and independently qualified results distinct. Optimize measured bottlenecks on representative faithful workloads while preserving those effects.

### Who decides

| Autonomous within an approved envelope | Requires an explicit operator decision |
| --- | --- |
| Select static and dynamic investigations, admitted live experiments, observations, rebuilds and stopping points for individual runs. | Expand session scope or duration, change pinned identities, launch or admission policy, protected observation boundaries or operational safeguards. |
| Develop, run, checkpoint and simplify diagnostic observers, comparisons and tests. Label their outputs as diagnostic. | Adopt a tool as an independent authority, change validator identity, mandatory cases, references, comparison rules, tolerance or verdict meaning. |
| Choose the intervention boundary and internal Metal design. Implement, refactor and retire obsolete responsibilities and redundant tests. | Exceed the approved budget, add substantial dependencies or enabling subsystems, change the shared contract or execution model, or promote or merge a candidate. |

**Tool authorship and verdict authority are separate.** Let the agent develop and checkpoint diagnostic observers and comparators across the workspace, including in `tools/` and `validation/`. Prefer established tools, existing operations and ordinary data. A workspace edit can change an exploratory comparison. Only approved versions can control privileged acquisition or independent acceptance. A new measurement within the admitted scope is an ordinary scientific decision. The [current DSH restrictions](architecture-and-scope-gaps.md#3-where-autonomy-actually-needs-trusted-changes) do not yet implement this proposal.

Protect the host, original executable, user settings and evidence on every run. Preserve [bounded background operation](../../AGENTS.md#background-isolation-for-original-eu4-execution), candidate artifact admission, process ownership and cleanup. Maintain [independent scientific acceptance](component-audit-and-consolidation.md#3-qualification-boundaries) without making its case list a limit on research. Additional controls aimed at deliberate manipulation need an observed failure mechanism.

### Aggregate source allowance

**Operator direction for this realignment — zero net growth.** The [baseline at `e251536e`](README.md#2-source-census) is **51,490 maintained lines** including tests. That is the aggregate ceiling. The architectural target remains 29,500. New work must fit within measured reductions. Net reductions are welcome.

Apply the ceiling cumulatively across the mission, including all sessions and PRs. Compare the whole tree with the same baseline. The agent can trade deletions in one area for justified additions elsewhere without seeking approval per function. Credit each actual deletion once. Planned retirements create no allowance. If a change would exceed the ceiling, consolidate within scope or obtain an explicit budget decision first.

Use the [existing census](../budget.md#reproducing-the-census) and Git checkpoints. Reconcile additions, removals and net change for scientific code, enabling infrastructure and tests separately. Deleting tests cannot offset enabling growth for the purpose of [§8](../../AGENTS.md#8-growth-approval). No separate enabling exception was granted. Prior approval still applies above 200 cumulative net enabling lines and for the other changes specified there. The ordinary 500-line threshold grants no positive total growth under this ceiling.

At session close, report execution progress, established correctness, evidence, remaining limitations and budget use. An aggregate budget changes neither operational safeguards nor scientific acceptance.

## 3. Approved Operator Decisions (2026-12-12)

[The original decision record at `d1c30b4f`](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/realignment-roadmap.md#3-approved-operator-decisions-2026-12-12) reports operator approval of D1–D6 against `e251536e`. This table summarizes what was approved there. The later source constraint is recorded separately above. The architectural and authorization amendments remain proposals.

| ID | Recorded direction and scope |
| --- | --- |
| D1 | Enable autonomous candidate execution under pinned DSH launch controls. Remove stage-specific predicates from supervision and bespoke per-function comparators. |
| D2 | Approve native C++ `glslang` and `SPIRV-Cross` linkage under §8 with a 16-bit runtime `flip_v_mask`. Replace offline translation and prepared associations. |
| D3 | Require live three-way rendering and checkpoint comparison over one shared engine layer feeding both backends. Preserve verified compatible CPU behavior. |
| D4 | Phase out P-code emulation, the per-function LLDB and CPU differential stack, offline GL scraper, static inspector and v1 shims after replacement coverage. |
| D5 | Simplify qualification around live milestones, CMake and one or two hosts. Retire the existing worker, sibling hashes, fixed environment pins and small synthetic mandatory cases with corresponding policy and approved validator changes. |
| D6 | Inline minimal display, lease and settings behavior in a proposed `tools/live_run.py` and remove the external checkout dependency. |

[§8](../../AGENTS.md#8-growth-approval) and [§12](../../AGENTS.md#authorization-envelope) still govern growth, trusted changes and session scope. The historical decisions establish neither a new aggregate LOC allowance nor a replacement validator identity.
