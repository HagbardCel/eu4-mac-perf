# Permanent mission and realignment decisions

**Operator-approved direction for adoption, including the [temporary overlap limit](#aggregate-source-allowance).** The [decision record](decision-options.md) distinguishes these amendments from the [2026-12-12 approvals](#3-approved-operator-decisions-2026-12-12). The existing instructions and running tools still need the [adoption changes](decision-options.md#minimum-adoption-requirements). This assessment starts no session.

## 1. Permanent mission

Fully autonomously migrate authentic EU4 execution to a faithful, efficient, **native Metal renderer**, preserving compatible original engine functionality while minimizing the total complexity of the resulting implementation.

Each authorized session pursues this mission through one [interactive native DSH goal](#one-native-dsh-goal). The operator sets the envelope. Actual execution guides the agent’s choice of static and dynamic investigations, interventions, observations, implementation, consolidation and performance work. Continue across guards, reconstructions, rendering milestones, tooling fixes and completed consolidations.

### Selective engine-level migration

Preserve compatible scene management, higher-level orchestration, computation and engine-facing ABI behavior where beneficial. When choosing between retention, partial substitution and complete replacement, weigh initialization, ownership, downstream consumers and validation across the affected capability. Neither an untouched-function count nor patch size measures permanent complexity. Replacing a larger unit can eliminate duplicate state or an entire compatibility layer.

Reject general GL emulation on Metal and wholesale reconstruction of compatible graphics-engine behavior. Metal owns GPU resources and lifetimes, shader compilation, pipelines, submission, synchronization and render passes. A GL token at an engine interface is acceptable when local conversion is simplest. It must not impose a GL object model or state machine.

During migration, [GL linkage and instrumentation](architecture-and-scope-gaps.md#2-live-coverage-and-its-limits) may serve observation, interception or detection of prohibited execution. Exclusive Metal must never rely on original GL rendering, fallback or interoperability. **Final production Metal must operate without OpenGL**, including startup and shutdown. The agent decides how and when to remove temporary dependencies. Separate diagnostic and reconstructed GL artifacts may retain them.

**[Backwards compatibility](component-audit-and-consolidation.md#scientific-continuity) is not a project objective.** Replace obsolete project interfaces and update continuing consumers together. Preserve scientific evidence and provenance separately. Retained EU4 calling conventions, layout, resource identity and observable effects remain functional requirements. Preserve shared host ownership wherever concurrent launch paths depend on it.

### Scientific standard

Authentic original EU4 execution is the primary empirical authority. Faithful GL reverse engineering and reconstruction are mandatory for every replaced function or capability, including replaced portions of mixed functions. Exploratory M execution may precede G qualification. Before claiming migrated correctness apply the [three comparisons](../architecture.md#reconstruction-methodology) to corresponding authentic executions.

- **O/G** compares original EU4 with faithful reconstructed GL to detect errors in understanding or reproducing original behavior. Hybrid G may retain compatible original services. Prove compatible ownership and actual dispatch without delegating the claimed effect. Use the maintained GL backend on the active context for rendering effects. CPU effects need no artificial draw.
- **G/M** compares established G semantics with exclusive Metal to isolate translation errors. G has independent authority only where qualified.
- **O/M** checks Metal directly against the original. Verify exclusive initialization and actual execution. Shared reconstruction errors can survive a G/M comparison.

Share recovered engine semantics, genuinely reusable code and the applicable typed contract. Each backend can represent state, own native storage, compile programs and schedule work differently. Live and replay share each backend's implementation. Preserve observable identity, lifetime, effective contents, update order and prior in-flight reads.

[A4.2 added 907 lines](architecture-and-scope-gaps.md#1-cost-of-extending-the-current-approach) for one narrow setter and its supporting work. Recover semantics through static analysis and targeted dynamic investigation with tools such as LLDB. Combine reusable native ABI, state and ownership checks with live O/G/M comparisons across coherent capabilities. Reserve persistent per-function tracing workflows and bespoke Python comparators for consequential effects that simpler observations cannot establish.

The agent selects observations. One experiment can cover multiple replacements if it compares all consequential effects exactly where applicable, including ABI, state, restoration, submission order, intermediate resources, rendering and presentation. Neither native tests nor matching frames alone establish authentic equivalence. Report exploratory reach, diagnostic findings, unavailable observations and independent qualification separately. Optimize measured bottlenecks on representative faithful workloads.

## 2. Conditions for autonomous work

### One native DSH goal

**Canonical entry after adoption.** [Provision the existing web profile](../../dsh/README.md#provision) and use [`dsh/run.py`](../../dsh/run.py) with the authorized workspace, validator and live bindings. It registers the candidate and starts the native DSH web server. The launcher sets the absolute deadline during startup. Time before submission counts against the window.

Extend the startup summary to show the candidate path and starting commit, validator identity, authorized duration, deadline, live or offline mode, 54,448 LOC permanent ceiling, evidence root, dedicated DSH home and session-history directory. Use the actual configured paths. Print browser instructions and the following copyable line. Leave URL reporting to DSH, including with `--port 0`. Do not guess the port, parse DSH output, repeat authenticated URLs or print secrets.

Open the URL reported by DSH. In a fresh session in the configured candidate workspace, submit this command **once**.

```text
/goal Drive the autonomous native Metal migration of authentic EU4 defined in AGENTS.md within the authorized session envelope. Resume from the current repository state. Continue autonomously until the envelope is exhausted, a genuine blocker prevents further meaningful authorized progress, or the mission is achieved.
```

DSH owns goal state, model turns, continuation and history. Automatic rounds require an active goal with continuation armed. Routine scientific work needs no further operator input. The project supplies tools, admission, limits and Git checkpoints. Use no browser automation, simulated input, undocumented APIs, custom goal injection, external continuation loop, second goal engine, scheduler or supervisor. The optional headless launcher route has been retired; [historical headless assessments](architecture-and-scope-gaps.md#native-goal-entry-and-continuation) remain recorded for provenance.

Continue until the envelope is exhausted, the operator cancels, all meaningful authorized work is blocked or the mission is achieved. If one experiment stalls, pursue other useful work. Report unexpected server exit, checkpoint failure, round-limit exhaustion and lost continuation as distinct interruptions. Submission, retries, reconnects, new goals and repeated invocations must never renew the deadline. On closure disarm continuation, close admission, settle registered workers and report cleanup. Retain [native traces](architecture-and-scope-gaps.md#retained-session-traces) across exit paths.

### Authority within the envelope

Separate three responsibilities within existing tools. Reuse one canonical implementation wherever practical. Avoid parallel tools, RPC, a general dispatcher or a mandatory three-layer architecture.

| Role | Authority after adoption |
| --- | --- |
| Candidate scientific development | Develop, modify, run, checkpoint and simplify diagnostics, acquisition logic, observation selectors, instrumentation and comparisons without per-tool approval. This includes `tools/`, `validation/`, renderer code, tests and enabling tools. Normally run nonprivileged tools from the candidate under workspace write confinement. Label diagnostics and record provenance. |
| Protected operational ownership | Minimal approved code protects the host, user data, original executable and evidence. It controls launch, artifact admission and provenance, lease, [display and focus isolation](../../AGENTS.md#background-isolation-for-original-eu4-execution), settings restoration, deadline, cancellation and owned-process cleanup. Candidate instrumentation may change within those bounds. |
| Independent qualification | The approved clean validator revision controls independent execution, references, comparison rules and [acceptance](component-audit-and-consolidation.md#3-qualification-boundaries). Tool authorship confers no verdict authority. |

Changing operational safeguards, the authorized window or independent verdict meaning requires explicit approval. Promotion and merge remain separate operator decisions. Apply [proportionate checks](component-audit-and-consolidation.md#proportionate-verification) to what changed.

### Aggregate source allowance

**Zero net growth.** The [baseline at `e251536e`](README.md#2-source-census) sets the original permanent ceiling at **51,490 maintained LOC including tests**. On 2026-12-16 the operator approved a one-time revision to **51,740 LOC** for plan 03 scientific-tools functionality, and on 2026-12-17 approved the final Phase 6 permanent ceiling of **54,448 LOC**, recorded in [budget](../budget.md#approved-source-allowance-and-reconciliation). Zero net growth applies across all sessions and PRs under the applicable approved ceiling, including adoption, launcher and trace work. The architectural target remains 29,500 LOC. Only measured savings fund permanent additions. Count them once.

**Approved temporary overlap.** When adoption or a justified replacement requires old and new implementations to coexist, the operator permits **up to 500 LOC in aggregate above the ceiling** at intermediate checkpoints (**54,948 maximum** with the current 54,448 ceiling). Identify the replacement and retirement test, track peak and outstanding excess and reconcile on retirement, normally by session close. An [authorized development experiment](implementation/02-authority-and-source-budget.md#reconcile-a-checkpoint) may verify the intermediate replacement. Preserve unfinished work on interruption. Outstanding overlap carries forward without renewal. **No promotion or merge above the applicable approved permanent ceiling (currently 54,448).**

Redistribute justified savings across scientific implementation, enabling infrastructure and tests. Use [Git and the census](implementation/02-authority-and-source-budget.md#reconcile-a-checkpoint) to report gross additions, removals and net by responsibility. The 200 net enabling and 500 net total thresholds trigger justification without repeated approval. Seek approval for exceeding authorized limits, substantial new dependencies, new enabling subsystems or significant execution-model changes.

Count maintained implementation wherever kept. Ordinary documentation, immutable evidence and inert fixtures are outside the census. Never evade it through generated files, external scripts, reclassification, formatting compression, deleting useful comments or weakening coverage.

## Implementation plans

These seven plans specify how to adopt and verify the [amended decisions](decision-options.md#final-operator-decisions). The numbering follows the transition from policy to operation. Combine related changes and reuse evidence across steps. No separate work order, session or PR is required per step.

| Step | Decision | Evidence of completion |
| --- | --- | --- |
| [1. Mission and architecture](implementation/01-mission-and-architecture.md) | D1–D3, D6 | The permanent instructions define one native Metal objective and the scientific standard for choosing an intervention. |
| [2. Authority and source budget](implementation/02-authority-and-source-budget.md) | D1, D4, D5 | The same change receives consistent authorization, accounting and qualification treatment across the controlling documents. |
| [3. Scientific tools and checkpoints](implementation/03-scientific-tools-and-checkpoints.md) | D1, D3, D5 | Bound G capture distinguishes observer and reconstruction. M selection is independent of historical milestones. Candidate diagnostics run and persist without changing operational or verdict authority. |
| [4. Interactive launch](implementation/04-interactive-launch.md) | D1 | The web launcher displays the actual envelope and copyable command. The operator submits it once. Launch facts can be matched to the native session and goal. |
| [5. Native continuation](implementation/05-native-continuation.md) | D1 | DSH automatically reuses useful changed work after a settled checkpoint under the same goal. |
| [6. Termination and traces](implementation/06-termination-and-traces.md) | D1, D6 | Exit checks distinguish admission, disarm, worker settlement, cleanup and recoverable history. Legacy removal has its own proof. |
| [7. Autonomous migration](implementation/07-autonomous-migration.md) | D1–D6 | Phase 7 activates continuous autonomous migration. Every authorized session pursues the same permanent objective; authentic evidence establishes each claimed advance and the agent continues across individual results. |

Adopt **1–2** together, including the [four documentation corrections](implementation/01-mission-and-architecture.md#correct-the-entry-documents-during-adoption). Coordinate **3–4** with the necessary [closure and recovery changes](implementation/06-termination-and-traces.md#exercise-distinct-exit-paths). Include protected G routing in adoption. Prove actual reconstructed rendering when encountered.

Use authorized work and existing controls for **5–7**. An optional offline interactive session can establish continuation and trace recovery before or alongside live work. Reuse each observation within its [demonstrated scope](README.md#3-what-approval-establishes). Shader dependency preparation and integration, D6, qualification simplification, consolidation and measured optimization follow actual need. None gates unrelated work. No trace-analysis system is required.

### Implementation completion and deferred operational acceptance

Implementation completion and operational acceptance are distinct states. Plans 4 and 5 are completed and verified through source review and applicable deterministic verification; their browser-driven operational demonstrations are intentionally deferred to normal autonomous work.

The approved execution sequence is:

1. Complete and merge the Phase 4 and Phase 5 implementations.
2. Complete the retrieval-first static research interface over the retained indexed corpus.
3. Complete the Phase 6 implementation, including termination handling and native behavioral trace recovery.
4. Perform all applicable inexpensive deterministic verification.
5. Activate Phase 7 and conduct continuous autonomous Metal migration. The first substantive normal autonomous sessions jointly supply the outstanding operational acceptance evidence.

No dedicated paid autonomous agent run is required solely for the Phase 4 or Phase 5 demonstration. The [Phase 5 pass condition](implementation/05-native-continuation.md) remains unchanged and the [operational acceptance evidence](implementation/07-autonomous-migration.md#operational-acceptance-evidence) records the evidence normal autonomous sessions must retain. Operational acceptance is an external evaluation of normal autonomous work, not a separate scientific campaign or an objective assigned to the autonomous agent. Controlled tests do not establish the native browser-driven transition.

Each plan records approved limits; a plan alone does not activate new permissions, launch a session or establish acceptance. If an implementation cannot meet a required effect, identify the specific gap, preserve the last supported result and continue other authorized work. Propose a policy change explicitly before relaxing a constraint.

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
