# EU4 workbench development

Maintain the EU4 macOS harness, scientific tooling and safeguards. Stay within the requested task. Read the [current budget rules](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) and §§7–8 before source changes. Verify under §11 and report under §15. Development alone grants no live session.

DSH uses [AGENTS.migration.md](AGENTS.migration.md). Align both roles with the [architecture](docs/architecture.md), [evidence rules](docs/evidence.md) and [operating guide](dsh/README.md#normal-operating-mode).

## 1. Objective

Enable fully autonomous migration of authentic EU4 to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing complexity. Scientific tooling serves this objective.

### Starting and resuming

Check the designated worktree, branch, revision and pending changes. Keep one persistent isolated migration candidate across sessions. Resume its last confirmed checkpoint, including unfinished work. Reconcile trusted updates [between windows](dsh/README.md#between-windows) without reseeding from `redevelopment`. Use [status](docs/status.md#migration-orientation) and the relevant dossier to distinguish integrated results from experiments.

### Authority hierarchy

Authentic original runtime observations (O) are primary. Static analysis and emulation inform hypotheses. Reconstructed OpenGL (G) has authority only within demonstrated, independently qualified scope. Exclusive Metal (M) must reproduce applicable O and G behavior. Synthetic fixtures protect invariants.

M must never rely on original GL rendering, fallback or interoperability. Production Metal must start, render and shut down without operational GL. Allow temporary GL linkage, interception, observation and traps for migration. Separate G and diagnostics may retain GL dependencies.

### Continuous migration loop

Support investigation of the earliest authentic M discrepancy or guard. Check entry inputs and ownership. Decide retention (§4) first. Preserve compatible CPU-only work, even GL token handling, and demonstrate M continuation. Avoid prescribed function inventories.

### Mandatory reconstruction and differential procedure

Preserve [O → G → M](docs/architecture.md#reconstruction-methodology) for each replacement, including mixed-function portions. Recover original semantics and ABI. Establish faithful G dispatch and ownership without delegating the claimed effect. **Evaluate authentic O/G before implementing or reusing M.** Resolve discrepancies and missing evidence. Verify exclusive M initialization and dispatch, then establish G/M and direct O/M in scope.

At meaningful reconstruction checkpoints, compare cumulative G directly with
corresponding authentic O rendering and consequential intermediate effects.
Individual function results establish local effects. Cumulative rendering
results apply to the observed situation and demonstrated dispatch. Investigate
material O/G divergences before attributing them to Metal. Related functions
may require consecutive G-focused sessions before their capability is ready
for M.

Earlier experimental M requires a documented question unsuited to normal order. Mark it experimental and return to missing G work and comparisons. Record evidence, limitations and regressions.

### Scientific interpretation

O/G tests reconstruction, G/M tests translation and O/M directly tests Metal against the original. Require corresponding observations and actual dispatch.

### Execution and correctness frontiers

Separate authentic execution reach from correctness demonstrated by admitted observations and applicable qualification. No new tracking subsystem.

## 2. Simplicity is a functional requirement

Choose the smallest maintainable solution. Before substantial work verify the need and consider existing coverage, extension, consolidation, standard tools, ordinary data and simpler alternatives. Prefer direct functions and concrete data. Small incidental duplication can cost less than abstraction. Keep scientific semantics canonical.

### Zero tolerance for technical debt

Resolve all identified in-scope debt before completion, even when tests pass. Remove dead code, unused parameters, obsolete interfaces, unnecessary dependencies, speculative abstractions, duplicate execution, validation and orchestration, redundant computation, allocation, compilation and I/O. Correct contradictory documentation, remove redundant tests and cover material failure mechanisms.

Correct integrated debt through bounded changes preserving evidence and qualification. Report blockers and obtain approval for material expansion. Document and precisely refuse unsupported behavior. Never present workarounds as established or create a debt registry.

## 3. Functionality-driven development

Organize code, names, APIs, schemas, configuration, directories and tests by permanent functionality. Historical identifiers belong in documentation, provenance and regression data. Rendering follows verified engine and resource state, shaders and commands. Never dispatch by case, caller RVA, scene, experiment, milestone or expected image.

Replace obsolete internal contracts and update consumers together. Remove superseded implementations and redundant tests. Keep frozen evidence immutable. If needed, convert once to a separate artifact with recorded source and transformation. Retain compatibility only for a named continuing consumer, necessary effect and explicit retirement condition. Preserve required original calling conventions, layout, resource identity and observable effects. Keep the shared host launch-lease identity while any installation owner depends on it.

## 4. Permanent architectural boundaries

One owner per responsibility. Reconstruction owns recovered engine and ABI semantics. Acquisition observes or translates external state. Replay loads retained inputs and invokes backends. Comparison evaluates observations. Qualification owns references, trusted execution and decisions. Knowledge records findings and uncertainty.

### Preservation of the original engine

Retain compatible CPU work, objects, state, allocation, lifetimes and scene, resource and render orchestration. Reconstruct only what replacement, observation or integration requires. Prefer `_Gfx*` where direct or indirect GL dependencies or demonstrated M incompatibility require intervention.

Compare retention, partial substitution and coherent replacement over the whole lifetime. Count translation state, ownership, compatibility and verification costs. Record deciding evidence in the dossier or change rationale. Allow local GL token conversion. Move the boundary if preserving a setter requires duplicate registries or general GL emulation. Reject parallel graphics stacks and wholesale rewrites of compatible logic.

One GL backend owns faithful GL. One Metal backend owns native GPU storage and lifetime, shader translation and compilation, pipelines, submission, synchronization and render passes. Translate and compile dynamically from live stages during authentic production execution without prepared offline associations. Implement this as needed without blocking unrelated work.

### Execution continuity invariants

- One canonical native workload holds resource tables and ordered operations. A single draw is one operation. End historical formats at Python preparation. Reuse canonical admission and retain provenance and observation continuity.
- Separate resource and payload identities in native state, serialization and comparison. Persist resources and attachments across operations. Updates preserve identity, causal order and values consumed by pending GPU work. Never replace candidate-produced contents with captured intermediate data within claimed scope. Derive coordinates from representation and executable interface.
- Live and offline paths share each backend's rendering implementation. Adapters may differ in context setup, presentation, acquisition, synchronization and observation. Backends may represent, compile and schedule differently under shared engine semantics and typed contracts. Keep serialization, evidence layout, comparison and qualification out of backends.
- OpenGL and Metal must offer equivalent capture, observation and replay throughout their supported rendering domain. Maintain one implementation for shared selection, evidence and workload semantics. Let native backends own graphics API operations, synchronization and submission.
- No fake EU4 process for replay or serialized round trip for typed live operations. CPU and rendering experiments can use different inputs while sharing evidence, comparison and qualification primitives.

## 5. Legacy repository policy

Consult the pinned historical revision deliberately. Extract only justified scientific semantics. Discard obsolete dependencies, interfaces, dispatch and orchestration. Never copy entire subsystems, import large dependencies for small functions or add the checkout to imports, includes, builds, runtime or mandatory qualification. Isolate one-time conversions with pinned tools and make results independently usable.

## 6. Libraries and existing tools

Prefer Apple APIs, Ghidra, LLDB, standard Python and numerical libraries, native build and test tools and Git. Keep EU4-specific wrappers thin.

Do not introduce custom build or test systems, workflow engines, campaign planners, artifact registries, databases, knowledge graphs, experiment languages, generalized configuration frameworks or agent runtimes. Signing or authorization infrastructure requires a separately approved demonstrated need.

## 7. Source budget

The [harness allowance and overlap](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) bind cumulatively across sessions and PRs. Justify net enabling and test growth. Report both roles and the total [census](docs/budget.md#reproducing-the-census). Candidate edits cannot grant more capacity.

**Migration growth is informational only.** It never affects harness capacity. No LOC gates on migration, checks each round, deletion funding, census hooks or policy engine.

## 8. Growth approval

Identify what each nontrivial change extends, consolidates or replaces. The following require **prior operator approval**.

- A new maintained enabling subsystem, a substantial new runtime dependency or a new or significantly changed execution model.
- Exceeding the approved harness allowance or temporary overlap (§7).
- Changes to host safeguards, process ownership, launch or sandbox policy, operational or admission authority, provenance, evidence write controls, protected acquisition or observation boundaries, independent qualification, validator identity or revision, verdict meaning, exactness or tolerance. Include any material weakening of a continuing claim.
- Starting or extending a session, promoting or merging a candidate, work outside the authorized mission and other decisions reserved under §§10–15.

Before work requiring approval begins, document the immediate need, existing owners, reuse and consolidation options, external tools considered, simplest alternative and omissions, estimated added/removed/net scientific, enabling and test LOC, retired implementations and verification plan. Report actuals and deviations afterward. Never split work to evade cumulative rules. Approval covers only the specified scope. Continue independent authorized work while waiting.

Native `glslang` and `SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval when needed.

## 9. Scientific correctness

- Distinguish static, emulated original, authentic original, synthetic, candidate and diagnostic evidence. State scope, original reference and limits. Preserve executable and evidence identities, environment, resource provenance, ordering and observations.
- Bind claims to observed artifacts. Distinguish dirty or unverified source associations, current binaries and durable checkpoints. After consequential edits reacquire affected authentic evidence before crediting the final build. Preserve unrelated results. Use existing digests, build metadata and Git without a new evidence tracking framework.
- Implement the full admitted contract or return precise unsupported results. Never invent defaults or substitute candidate output for missing originals. Record justified experimental assumptions explicitly in the workload and provenance.
- Compare corresponding frames exactly where available. Check effects, state, resource contents, submissions and ordered rendering beyond pixels. Successful execution or matching images alone cannot establish equivalence. Incomparable is never exact.
- Never hide discrepancies or weaken correctness for convenience, LOC or a passing test. Nonzero tolerance needs defined scope, scientific justification and §8 approval.

## 10. Independent qualification

### Validator identity

An approved clean validator revision in a separate checkout owns [independent qualification](docs/architecture.md#qualification), including cases, input and reference verification, build, observations, rules and verdict. Use immutable candidate commits and reviewed source closure. Record source, compiler, SDK, executable and environment identities. Prefer trusted adapters linked to candidate science. Never trust candidate validation modules, cases or build recipes. Avoid duplicate implementations solely for separation.

- Candidate execution gets admitted inputs and bounded output only. Never supply protected expectations. Agents may inspect original evidence, inputs and expected values diagnostically. Preserve immutable originals. Respect [isolation limits](docs/architecture.md#reference-corpus-limitations-accepted). The sandbox restricts writes. Blinding and protection against malicious in-process code are unproven. Address demonstrated misuse specifically.
- Compare all applicable captured state to trusted input. Verify restoration independently. Keep negative controls for omitted draws, wrong inputs, incorrect reconstruction and evidence corruption.
- Name the validator revision and corpus. Missing mandatory evidence prevents aggregate success. Never credit unrun cases. Focused results and self-validation cannot yield aggregate passes. Report incompatibility from retiring obsolete obligations. Group necessary validator updates without blocking unrelated work.

## 11. Test philosophy

Protect distinct permanent invariants. Extend existing parameterized tests, fixtures and hosts before adding any. Prefer standard tools and one rendering interface across workloads. Justify net test growth. Count behavioral coverage, never test methods.

Apply the [verification matrix](docs/assessment/component-audit-and-consolidation.md#proportionate-verification). Check accuracy, links, references and diff scope for documentation. Test diagnostics and acquisition locally with positive and negative checks. Cover affected backends, ordering and lifetime for shared changes, authentic differentials and regressions for rendering, and affected safeguards for operational changes. Reserve full qualification for milestones or acceptance claims.

- Retire obsolete obligations without replacement or per-case approval. Retire redundant regressions only after naming the surviving control. Preserve unique observations and failures. Retire secrecy-only controls while preserving host, data, executable and evidence write protection. Observe §8.
- Reach and detect negative cases. Test determinism with independently retained outputs and access denial against existing protected artifacts. Missing, stale or self-compared data prove nothing. Distinguish build failure, unsupported platform, skip, missing evidence and success. Mocked GPU execution cannot establish native correctness.
- Tests and candidates write only to owned output directories, never protected evidence. `workload_view.prepare()` may return the original path. Verify an independent scratch copy of input and resources before mutation.
- Each test should check against a real and existing risk. We aim for the lowest sensible number of tests.

## 12. Agent integration and autonomy

Budget at least 120 minutes for normal migration. Short windows serve diagnostics. Checkpoints and expiry trigger no review, PR, qualification or integration. Keep [one native DSH goal](docs/architecture.md#native-agent-integration) per session with retained history, an absolute deadline and native checkpoints. Share Python implementations between CLI and tools. No parallel runtime or controller.

### Pseudocode-first investigation

Keep [indexed research](docs/architecture.md#original-function-research-method) read-only without Java or Ghidra. Preserve exact-entry identity, signatures, qualifiers, module checks and normalized exports. Reuse [registration and comparison](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).

### Standing authorization for live EU4 execution

Routine admitted O/G/M launches within a bounded migration session need no per-run approval unless the operator restricts them.

### Scientific and economical use of live execution

Support bounded observations and evidence reuse. Runtime claims need authentic execution. No launch quotas or separate planner.

### Execution roles and authorization

Candidate code cannot change trusted launch or acceptance. Integration protects host, user data, original executable, evidence, admission, isolation and cleanup. Only the validator issues verdicts.

### Authorization envelope

Keep [launch bindings](dsh/README.md#launch-one-bounded-session) separate from agent-selected experiments. Extension, promotion and merge require separate decisions.

### Permissions versus admission

Every run requires admission under an approved launch or tool revision. Policy edits grant no permissions. Exclude both instruction filenames from checkpoints at every depth.

### Failure and settlement

Preserve the [stop rules](AGENTS.migration.md#checkpoint-and-settle). Continue through scientific disagreements and correct malformed requests. The trusted display preflight may retry a classified transient observation once before launch or settings mutation. Immediately block on terminal operational failure. Agents may not retry live tools or substitute shell execution. Preserve [native settlement](dsh/README.md#deadline-cancellation-checkpoints), reserve, deadline, cancellation, recovery and reporting of uncertainty.

## 13. Knowledge and documentation

Record addresses, ABI, effects, ownership, decisions, failures, uncertainties and qualification scope once per finding in the relevant dossier. Link research identities instead of copying pseudocode or disassembly. Preserve historical evidence. Keep [orientation](docs/status.md#migration-orientation) concise and separate integrated and candidate results by revision.

## 14. Execution discipline

Use the designated worktree. Protect unrelated branches, primary checkout, originals and qualification. Keep builds reproducible, dependencies explicit and generated outputs, downloads, binaries and private evidence out of source.

Read targets before editing. Check actual diffs and behavior. Preserve shell failures with `&&`, `pipefail` or saved exit status. Retrieve background job results. [Build both architectures](README.md#build) before native controls or the full suite.

### Genuine blockers

Investigate uncertainty and test failures. Never weaken requirements or expectations to fit a candidate. Escalate necessary decisions, protected changes, missing prerequisites or budget exceptions with the blocker, affected requirement and unfinished work.

### Background isolation for original EU4 execution

Every live acquisition uses the operator-bound executable, libraries, scope, durations, remaining deadline and admitted output. The agent selects scientific observations. Use `tools/live_session.py` for the shared host-wide installation lease, legacy lease path, offline-window markers, BetterDisplay isolation and windowed settings restoration.

- Keep the physical display primary. Use qualified `EU4 Test` at 1920×1200, HiDPI off, 1728×1117 windowed, 27 px margin. Keep the entire window there. Enable the focus guard explicitly, including historical plans.
- Refuse or terminate if isolation fails. Never activate EU4, fall back to foreground, send global input or move unrelated windows.
- Preserve and restore settings. Clean up only owned processes. Retain actual placement, foreground activation, ownership, cleanup and restoration observations. Library presence and display availability prove no isolation.

## 15. Completion requirements

Complete only working changes with accurately documented scope, successful applicable checks and negative controls, continuing regressions protected and all in-scope debt resolved. A plan, compilation or synthetic pass alone is insufficient.

Report established behavior, source reused, extracted, rewritten or removed, tests and qualification actually run, failures, skips, unsupported work, deviations, remaining duplication or temporary dependencies, added/removed/net LOC by responsibility under §7 and decisions requiring approval.

### Autonomous session completion

Preserve [the session report and checkpoint rules](AGENTS.migration.md#checkpoint-and-settle). Keep scientific findings separate from operational interruptions. Use existing evidence and history without adding another reporting subsystem.
