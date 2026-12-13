# Permanent mission and realignment decisions

**Operator-approved direction for adoption.** The [decision record](decision-options.md) distinguishes these amendments from the [2026-12-12 approvals](#3-approved-operator-decisions-2026-12-12). The existing instructions and running tools still need the [adoption changes](decision-options.md#minimum-adoption-requirements). This assessment starts no session.

## 1. Permanent mission

Fully autonomously migrate authentic EU4 execution to a faithful, efficient, **native Metal renderer**, preserving compatible original engine functionality while minimizing the total complexity of the resulting implementation.

Each authorized session pursues this mission through one bounded native DSH `/goal`. The operator supplies the resource and operational envelope. The agent chooses investigations, interventions, observations, implementation, consolidation and performance work from actual execution and scientific evidence. Retain the native session history for process improvement. Continue across guards, reconstructions, rendering milestones, tooling fixes and completed consolidations.

### Selective engine-level migration

Preserve compatible scene management, higher-level orchestration, computation and engine-facing ABI behavior where beneficial. When choosing between retention, partial substitution and complete replacement, weigh initialization, ownership, downstream consumers and validation across the affected capability. Neither an untouched-function count nor patch size measures permanent complexity. Replacing a larger unit can eliminate duplicate state or an entire compatibility layer.

Reject general GL emulation on Metal and wholesale reconstruction of compatible graphics-engine behavior. Metal owns GPU resources and lifetimes, shader compilation, pipelines, submission, synchronization and render passes. A GL token at an engine interface is acceptable when local conversion is simplest. It must not impose a GL object model or state machine.

During migration, [GL linkage and instrumentation](architecture-and-scope-gaps.md#2-live-coverage-and-its-limits) may serve observation, interception or detection of prohibited execution. Exclusive Metal must never rely on original GL rendering, fallback or interoperability. **Final production Metal must operate without OpenGL**, including startup and shutdown. The agent decides how and when to remove temporary dependencies. Separate diagnostic and reconstructed GL artifacts may retain them.

### Scientific standard

Authentic original EU4 execution is the primary empirical authority. Faithful GL reverse engineering and reconstruction are mandatory for every replaced function or capability, including replaced portions of mixed functions. Apply the [three comparisons](../architecture.md#reconstruction-methodology) to corresponding authentic executions.

- **O/G** compares original EU4 with faithful reconstructed GL to detect errors in understanding or reproducing original behavior. Hybrid G may retain compatible original services. Prove compatible ownership and actual dispatch without delegating the claimed effect. Use the maintained GL backend on the active context for rendering effects. CPU effects need no artificial draw.
- **G/M** compares established G semantics with exclusive Metal to isolate translation errors. G has independent authority only where qualified.
- **O/M** checks Metal directly against the original. Verify exclusive initialization and actual execution. Shared reconstruction errors can survive a G/M comparison.

Share recovered engine semantics, genuinely reusable code and the applicable typed contract. Each backend can represent state, own native storage, compile programs and schedule work differently. Live and replay share each backend's implementation. Preserve observable identity, lifetime, effective contents, update order and prior in-flight reads.

The agent selects observations that establish correspondence and consequential effects. Compare corresponding state, ABI, resource, restoration, submission, rendering and presentation effects exactly where applicable. A final image can hide a missing update. One coherent experiment can establish several replacements if it covers each consequential effect. Report exploratory reach, diagnostic findings, unavailable observations and independent qualification separately. Optimize measured bottlenecks on representative faithful workloads.

## 2. Conditions for autonomous work

### One native DSH goal

Use this instruction with the permanent rules once adopted.

> Drive the autonomous native Metal migration of authentic EU4 defined in AGENTS.md within the authorized session envelope. Resume from the current repository state. Independently execute, investigate, reverse engineer, reconstruct, migrate, validate and consolidate. Minimize total maintained complexity. Respect cumulative zero net growth and operational safeguards. Continue across capabilities until the envelope is exhausted, the operator cancels, a genuine blocker prevents all meaningful authorized progress or the mission is achieved.

DSH owns goal state, model turns, continuation and session history. The integration supplies scientific operations, technical admission, bounded execution and Git checkpoints. Use the [existing launcher](../../dsh/README.md#launch-one-bounded-session) for both entry routes. Add no external continuation loop, scheduler, supervisor or second goal engine.

- **Interactive.** In a fresh bound workspace session, issue `/goal <mission>`. Inspect the goal with `/goal`.
- **Headless.** Use `--headless` with an explicit request to create a native goal for the same mission using `create_goal`. Verify the objective and ID with `get_goal` and check for `phase=active` and `activation=armed`. The [first user message alone](architecture-and-scope-gaps.md#native-goal-entry-and-continuation) establishes none of these.

If one experiment stalls, pursue other useful authorized work. Treat an unexpected exit, failed checkpoint or lost continuation as an interruption and record the reason. Never renew the window through a retry, reconnect, new goal or repeated invocation. Respect the original deadline and all resource limits even if a goal still appears active. Disarm continuation when the window closes. Retain [session traces](architecture-and-scope-gaps.md#retained-session-traces) across completion, expiry and cancellation.

### Authority within the envelope

**The agent owns scientific instruments.** Develop, modify, run, checkpoint and simplify diagnostic and acquisition tools throughout the candidate workspace, including `tools/`, `validation/`, renderer instrumentation and tests. Extend observation, selection, transformation and comparison without per-tool approval. Prefer existing operations, ordinary data and established tools. Identify candidate diagnostics and their provenance. Editing a tool confers no independent authority.

**Protect operations and scientific claims.** Preserve host, executable, user data and evidence integrity, artifact admission, [background display and focus isolation](../../AGENTS.md#background-isolation-for-original-eu4-execution), lease, owned-process cleanup, settings restoration and cancellation. Changing those constraints, the authorized window or independent verdict meaning requires explicit approval. Promotion and merge remain separate operator decisions. Apply [proportionate checks](component-audit-and-consolidation.md#proportionate-verification) to what changed.

### Aggregate source allowance

**Zero net growth.** The [baseline at `e251536e`](README.md#2-source-census) sets a maximum of **51,490 maintained LOC including tests** across every checkpoint, session and PR in the realignment. The architectural target remains 29,500. Only measured removals fund additions. Count them once against the same baseline. No reset or credit for planned retirements.

Redistribute justified savings across scientific implementation, enabling infrastructure and tests. Prefer eliminating unnecessary enabling code. Use Git and the [existing census](../budget.md#reproducing-the-census) to report gross additions, gross removals and net change separately for each. The 200 net enabling and 500 net total LOC thresholds trigger reporting and justification for ordinary work within the ceiling. They grant no extra capacity and require no repeated authorization. Obtain prior approval for exceeding the ceiling, substantial new dependencies, new enabling subsystems or significant execution-model changes.

Count maintained work regardless of file type or location. Do not hide it in generated files or external scripts, reclassify it, compress formatting, delete useful comments or weaken coverage to meet the ceiling.

## 3. Approved Operator Decisions (2026-12-12)

[Original decision record at `d1c30b4f`](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/realignment-roadmap.md#3-approved-operator-decisions-2026-12-12). This historical summary describes the approvals against `e251536e`. The [amended decisions](decision-options.md#final-operator-decisions) supersede conflicting prescriptions for adoption.

| ID | Recorded direction and scope |
| --- | --- |
| D1 | Enable autonomous candidate execution under pinned DSH launch controls. Remove stage-specific predicates from supervision and bespoke per-function comparators. |
| D2 | Approve native C++ `glslang` and `SPIRV-Cross` linkage under §8 with a 16-bit runtime `flip_v_mask`. Replace offline translation and prepared associations. |
| D3 | Require live three-way rendering and checkpoint comparison over one shared engine layer feeding both backends. Preserve verified compatible CPU behavior. |
| D4 | Phase out P-code emulation, the per-function LLDB and CPU differential stack, offline GL scraper, static inspector and v1 shims after replacement coverage. |
| D5 | Simplify qualification around live milestones, CMake and one or two hosts. Retire the existing worker, sibling hashes, fixed environment pins and small synthetic mandatory cases with corresponding policy and approved validator changes. |
| D6 | Inline minimal display, lease and settings behavior in a proposed `tools/live_run.py` and remove the external checkout dependency. |
