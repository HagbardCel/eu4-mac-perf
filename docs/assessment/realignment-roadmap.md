# Realignment roadmap and operator decisions

**Proposed revision to [PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362).** Section 3 preserves the decision history. Sections 1 and 2 recommend how to proceed under the [continuous migration rules](../../AGENTS.md#1-objective). The [options review](decision-options.md) identifies departures that need an operator decision. No live session or implementation change is authorized by this document.

## 1. Start with the observed stop

In the next operator-authorized bounded session, start from the [corrected clear and vertex binding](../knowledge/gfx/buffers/_GfxSetVertexBuffers.md#next-metal-guard). Use the admitted prepared association for that scope while it remains necessary. The first question is whether EU4 can keep its own `_GfxSetPrimitiveType` under exclusive Metal.

1. **Observe the original.** Use the existing O trace selectors for the relevant invocation. Check the [conversion helper and table](architecture-and-scope-gaps.md#2-live-coverage-and-the-next-decision), selector, master `+0x8` before and after the call, preserved state and consequential return. Establish which initialized state the helper depends on and how the draw reads the result.
2. **Choose the smallest change.** If the evidence supports retention, test the original under M and verify its effects through eventual consumption. If compatibility is unresolved, keep the guard and identify the missing observation. If replacement is necessary, follow the procedure below. A guard hit alone cannot decide between these outcomes.
3. **Continue and report two results.** Reuse the admitted continuation path. Record the furthest actual stop or failure separately from the scope of demonstrated correctness. A new stop with an unobserved consumer is exploratory progress. Preserve the earlier regression controls and investigate the next material discrepancy within the session.

This is a starting hypothesis. A changed execution path takes precedence. Examples of valuable later observations include the first submitted draw, its contribution, a corresponding presentation and a reproducible multi-frame scene. Their order and sufficiency depend on the execution.

## 2. Repeat as each capability is reached

### Establish the applicable differential

Follow the [permanent reconstruction method](../architecture.md#reconstruction-methodology) for **each required replacement**. Related functions can share a run when the evidence distinguishes each effect.

| Comparison | Required evidence | What it can tell us |
| --- | --- | --- |
| O/G | Compare original behavior with a faithful substitution in authentic EU4. Verify actual dispatch into the selected implementation and no delegation of its claimed effect. | Establish the scoped reconstruction before implementing or reusing its Metal counterpart. |
| O/M | Compare the exclusive Metal path directly with the corresponding original observation. Verify initialization, replacement dispatch where applicable and absence of prohibited GL use. | Detect discrepancies shared by G and M. |
| G/M | Compare the same recovered semantics through the two applicable backends. | Localize translation errors within the established G scope. G has independent authority only where qualified. |

Use one `renderer/engine/` implementation of recovered ABI and state effects. CPU-only substitutions need no extra GL context or rendering call. Rendering substitutions use `renderer/gl/` on EU4's active context, with demonstrated resource identity, lifetime, state restoration and presentation ownership. Extend that backend for the reached operation. M uses `renderer/metal/` exclusively, without GL fallback or interoperability. Both consume the canonical typed contract directly.

Match executable, corresponding inputs, invocation or ordered operation, resource roles, target, extent, format, origin and observation time as applicable. Compare all consequential state and resource effects, including updates before consumers, offscreen results and restoration. Compare corresponding frames exactly whenever available. Check presentation separately from pre-swap readback. A later exact frame leaves earlier unverified replacements open. Missing observations limit the claim. An incomparable pair cannot pass.

Use existing register, memory, draw and image observations. Prefer shared comparisons of typed values. Check pointer relationships within each process and resource identity across operations. Preserve a narrow semantic check when raw equality would miss an alias, compare unrelated addresses or conceal an invalid input. A defect such as an omitted slot store or draw must be reachable and detected.

### Change trusted tools only for a demonstrated gap

Reuse [the current paths](architecture-and-scope-gaps.md#3-where-autonomy-actually-needs-trusted-changes). If they cannot observe or admit the reached behavior, isolate the missing capability and obtain the required trusted change approval. Continue other authorized work. Avoid a new runner, experiment language or candidate-editable verdict path.

- **D1.** Keep launch supervision responsible for identity, isolation, deadline, cleanup and collection. Keep trusted admission responsible for the bound request, actual dispatch, allowed stops, event order and artifact integrity. Move scientific predicates to the trusted consumer of the observation. Preserve cold verification of the four historical blue witnesses only for their exact checkpoint identities. Reject substitution into a corrected continuation.
- **D6.** Extract the minimum pinned behavior from `23e8b99c` into the existing session owner. Preserve the [BetterDisplay procedure](../../AGENTS.md#background-isolation-for-original-eu4-execution), host-wide lease, manual-game exclusion, focus guard, pinned artifacts, candidate snapshots and bounded output. Exercise direct and LLDB paths. Verify actual placement and foreground history, cancellation, timeout, owned-process termination and restoration of both settings locations. Refuse on isolation loss and report uncertain termination or restoration as failure.
- **Acceptance.** Demonstrate successive distinct experiments inside one admitted session without a trusted code edit between them. Show that wrong dispatch, stale output, an unadmitted stop and failed cleanup still prevent acceptance. Repeat with the historical checkout unavailable to establish D6. These checks remain to be demonstrated.

### Translate the first required live program

D2 addresses a real missing capability. Start with the [observed loading-screen pair](../knowledge/renderer/e0b-shader-discovery.md), or the first different pair that blocks progress. Reuse the stage ownership and link lifetime already in the live adapter. Build the approved native libraries for the x86-64 injected target and applicable replay architectures. Prefer pinned static linkage under the [current system-only dynamic dependency policy](../../tools/candidate.py). Verify toolchain and library identities, architecture and the resulting dependency closure. Any change to that policy requires operator approval.

1. Compare generated GLSL bytes, layout, original link result and downstream readers in O/G. Preserve applicable GLSL 1.20 transformations (including clip depth and derivative direction), inter-stage linkage, active and absent locations, array extents, units and failure behavior. Validate reflection against the observed interface before publishing a Metal program. Different internal indices require proof that all readers see equivalent behavior.
2. Derive the 16-bit `flip_v_mask` from the resources actually bound at each draw. Thread the sampled unit through helper calls and preserve values for already encoded work. Check the same linked program with changed bindings, including mixed orientations, and a deliberately wrong bit. Cover the unit-15 vertex rule when applicable. Refuse unresolved aliasing, sampling forms or bounds explicitly.
3. Demonstrate exact O/M and G/M effects and a causal draw control. Exercise replay and retained refusals through the same translator before removing their prior path. A successful link or clear alone establishes no sampled result.

### Consolidate and qualify as evidence matures

Apply the [component retirement conditions](component-audit-and-consolidation.md) in the change that supersedes a path. Preserve unique evidence and transfer distinct controls. Keep the existing required gate until an explicitly approved validator and corpus change takes effect.

Candidate checkpoints, focused runs and investigations can guide the next experiment. For acceptance use the [full regression and independent qualification workflow](../../README.md#acceptance-workflow). The validator controls source admission, build, references, applicable observations, negative controls and verdict. Qualify new live capabilities against corresponding original evidence as it becomes available. Missing mandatory evidence blocks aggregate success. Report any live behavior outside that verdict.

Use existing session records to report elapsed effort, change in execution and correctness scope, remaining blockers and added/removed lines by responsibility. A raw function count or speed of reaching new guards would reward bypassing consequential checks.

### Measure before optimizing

Correct demonstrated ownership or capacity failures as they occur. Defer speculative caching, lookup changes and pass merging until a repeatable, representative authentic multi-frame workload has established faithful behavior.
Measure CPU submission, GPU time, allocations, encoder count, compilation and throughput. Compare baseline/change/baseline for one measured bottleneck at a time. Recheck attachment load/store, clears, target sampling, in-flight updates, lifetimes, restoration and exact outputs under the same conditions. Reject a speedup that changes the established contract.

## 3. Approved Operator Decisions (2026-12-12)

[The original decision record at `d1c30b4f`](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/realignment-roadmap.md#3-approved-operator-decisions-2026-12-12) reports operator approval of D1–D6 against `e251536e`. This table summarizes what was approved there. The proposed sequencing and changed options above have no implied approval.

| ID | Recorded direction and scope |
| --- | --- |
| D1 | Enable autonomous candidate execution under pinned DSH launch controls. Remove stage-specific predicates from supervision and bespoke per-function comparators. |
| D2 | Approve native C++ `glslang` and `SPIRV-Cross` linkage under §8 with a 16-bit runtime `flip_v_mask`. Replace offline translation and prepared associations. |
| D3 | Require live three-way rendering and checkpoint comparison over one shared engine layer feeding both backends. Preserve verified compatible CPU behavior. |
| D4 | Phase out P-code emulation, the per-function LLDB and CPU differential stack, offline GL scraper, static inspector and v1 shims after replacement coverage. |
| D5 | Simplify qualification around live milestones, CMake and one or two hosts. Retire the existing worker, sibling hashes, fixed environment pins and small synthetic mandatory cases with corresponding policy and approved validator changes. |
| D6 | Inline minimal display, lease and settings behavior in a proposed `tools/live_run.py` and remove the external checkout dependency. |

[§8](../../AGENTS.md#8-growth-approval) and [§12](../../AGENTS.md#authorization-envelope) still govern growth, trusted changes and session scope. The historical decisions establish neither a new aggregate LOC allowance nor a replacement validator identity.
