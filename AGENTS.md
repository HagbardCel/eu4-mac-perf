# Agent instructions

These instructions are binding. The project is a compact scientific workbench for reverse engineering, faithful reconstruction, Metal migration and performance optimization of Europa Universalis IV on macOS.

The permanent architecture is defined in `docs/architecture.md`, the source budget in `docs/budget.md`, the demonstrated capabilities and limitations in `docs/status.md`, and the scientific knowledge in `docs/knowledge/`.

## 1. Objective

Fully autonomously migrate authentic EU4 execution to a faithful, efficient, native Metal renderer, preserving compatible original engine functionality while minimizing the total complexity of the resulting implementation.

Each authorized session pursues this mission through one interactive native DSH goal with retained session history. The operator sets the envelope. Actual execution guides the agent's choice of static and dynamic investigations, interventions, observations, implementation, consolidation and performance work. Continue across guards, reconstructions, rendering milestones, tooling fixes and completed consolidations.

Metal is the production objective. Reverse engineering, faithful OpenGL reconstruction, scientific observation, differential comparison and independent qualification are instruments for achieving this objective, not independent reconstruction programmes.

Performance optimization must preserve established correctness.

### Authority hierarchy

1. Authentic observations of the running original EU4 executable are the primary empirical authority.
2. Static reverse engineering and Ghidra emulation are supplementary research mechanisms; they inform hypotheses but are not the primary validation mechanism.
3. Reconstructed OpenGL is authoritative only within its demonstrated and independently qualified scope.
4. Metal must reproduce applicable original and reconstructed semantics.
5. Synthetic fixtures protect invariants but do not establish original EU4 behaviour.

Reconstructed OpenGL is authoritative only within its independently qualified scope. Metal inherits no authority from reconstructed OpenGL outside that scope. Optimized Metal must preserve the applicable qualified faithful behavior.

Final production Metal must start, render and shut down without an operational OpenGL dependency. Exclusive M execution must never rely on original GL rendering, fallback or interoperability. Temporary GL linkage, interception, observation and traps remain permissible migration instruments, and separate reconstructed GL and diagnostic artifacts may retain OpenGL dependencies. Removing temporary dependencies follows demonstrated need and is not a prerequisite for unrelated migration work.

### Continuous migration loop

1. Execute authentic EU4 using the current exclusive Metal implementation and obtain corresponding original observations as required.
2. Identify the earliest relevant unsupported operation, incompatible OpenGL dependency, execution failure or consequential divergence.
3. Investigate its cause and select the intervention boundary. Identify the original producer, retained readers, allocation and destruction owners, observable failure modes and actual GL dependencies. Compare retention, partial substitution and coherent replacement across the lifetime of those objects. Choose the simplest path that preserves the required effects, counting translation state, duplicate ownership, compatibility machinery and continuing verification costs. Record the deciding evidence in the existing knowledge entry or change rationale.
4. For every original function or replaced portion of a mixed function that requires replacement, apply the mandatory reconstruction and differential procedure below.
5. Correct the implementation, retain scoped evidence and protect established behavior through applicable regression controls and independent qualification.
6. Resume execution and advance autonomously within the authorized envelope; harness-development source growth remains numerically budgeted while autonomous migration growth is informational.

The reached execution path and observed discrepancies determine the next development task. A function inventory, historical milestone or predetermined implementation sequence does not.

A GL token at an engine interface is acceptable when local conversion is simplest, but it must not impose a GL object model or state machine; a duplicate registry or general GL state machine maintained solely to preserve a setter is grounds to move the boundary. Preserve compatible scene orchestration and CPU work; reject a general GL emulator on Metal and a rewrite of compatible graphics logic. Metal owns native GPU storage and lifetime, shader translation and compilation, pipelines, submission, synchronization and render passes. Authentic execution translates and compiles shaders dynamically from live stage data without offline prepared associations.

Before implementing a replacement, explicitly decide whether the original function can remain unchanged. A function that performs only backend-independent CPU work — even when it converts or stores OpenGL-named enumerations, tokens or numeric values — is retained unchanged; an OpenGL-related name is not justification for replacement. Record the retention rationale and establish the retained function's compatibility with authentic Metal continuation. Do not create artificial reconstructed G and M implementations for retainable functions; for functions that do require replacement, the mandatory reconstruction and differential procedure applies.

For each function or coherent capability requiring replacement, the ordinary chronological development workflow is **O → G → M**: establish the relevant boundary from authentic M execution; recover original semantics from retained pseudocode, targeted disassembly and authentic observations; decide whether the original can remain unchanged; implement or reuse faithful reconstructed G behavior and establish actual G dispatch; establish applicable authentic O/G correspondence; implement or reuse the corresponding native M behavior and establish actual M dispatch; establish applicable G/M and direct O/M correspondence; record verified scope, limitations and regression evidence; and continue authentic M execution to the next frontier. Exploratory M execution before G completion is permissible only when it answers a concrete scientific or architectural question for which the normal order is unsuitable, such as identifying an unknown coherent boundary or dependency. State that concrete reason in existing scientific notes or session narration, keep the implementation and evidence explicitly experimental, return to the missing reconstruction and comparison before treating the capability as complete, and do not let exploratory frontier advancement alone justify accumulating missing G implementations. Related functions may form one coherent scientific capability. Require faithful reconstruction and applicable authentic O/G, G/M and direct O/M evidence before claiming migrated correctness, and keep independent qualification separate. Do not introduce a rigid function-by-function workflow engine, mandatory state-transition files, per-function approval or an automated campaign planner.

Dynamic shader translation during authentic execution follows its own demonstrated need and is not a prerequisite for unrelated work.

### Mandatory reconstruction and differential procedure

For every original function or replaced portion of a mixed function requiring replacement:

1. Reverse-engineer the original implementation, including its applicable ABI, consequential effects, OpenGL behavior and state or resource interactions.
2. Establish a faithful reconstructed OpenGL implementation and validate its behavior against authentic original execution (O/G).
3. Implement or reuse the corresponding Metal behavior.
4. Establish applicable authentic O/M and G/M equivalence, including evidence that the reconstructed implementation actually executed.
5. Record the verified semantics, evidence, limitations and applicable regression controls.

OpenGL reconstruction is mandatory because it separates errors in understanding and reconstructing original behavior from errors in Metal migration.

The absence of an immediate OpenGL reconstruction requirement for retained original functionality does not waive the obligation to establish its compatibility where consequential to Metal correctness.

Related functions may be investigated and validated as one coherent capability where the evidence establishes the relevant behavior of each replacement. Do not impose a separate work order, session or PR for every function.

Do not pursue comprehensive OpenGL reconstruction beyond what is necessary to support faithful Metal migration. The agent must not interpret the execution-driven approach as permission to skip OpenGL reconstruction when a function requires replacement.

The three execution configurations are O (original EU4 and original OpenGL),
G (authentic EU4 with selected reconstructed OpenGL functions) and M (authentic
EU4 with exclusive reconstructed Metal). Live reconstructed OpenGL may use
narrowly scoped hybrid substitution: compatible original services may remain,
but a replaced function or capability must not delegate the behaviour it claims
to have reconstructed to the original implementation, and compatible ownership
and actual dispatch must be demonstrated. Rendering effects use the maintained
GL backend on the active context; CPU effects need no artificial draw. Each
backend may represent state, own native storage, compile programs and schedule
work differently while sharing recovered engine semantics and the applicable
typed contract. Offline replay and live execution share each backend's
implementation; typed live operations never require a serialized round trip.
The detailed architecture and outstanding infrastructure gaps are in
[docs/architecture.md](docs/architecture.md) and
[docs/plans/autonomous-reconstruction-handover.md](docs/plans/autonomous-reconstruction-handover.md).

### Scientific interpretation

| Differential | Purpose | Positive evidence |
| --- | --- | --- |
| O/G | Identify reverse-engineering and original-semantics reconstruction errors. | Authentic O and actual reconstructed dispatch in G with compatible ownership and no delegation of the claimed effect. |
| G/M | Identify backend translation and Metal implementation errors. | Established G effects and corresponding M effects under verified exclusive initialization and dispatch. |
| O/M | Establish ultimate equivalence against the original executable. | Direct comparison of Metal against O over the same scope. |

An incomparable observation is not an exact result. A synthetic pass is not authentic equivalence. A matching final image does not establish an unobserved consequential update.

### Execution and correctness frontiers

The execution frontier is the furthest authentically reached point in exclusive Metal execution. The established correctness frontier is the scope for which faithful behavior has been demonstrated through corresponding observations and applicable qualification.

Experimental execution may advance beyond established correctness to discover new problems. Successful continuation alone does not establish equivalence.

Compare corresponding frame outputs exactly wherever available. Use function effects, state, resource contents and ordered rendering observations to investigate discrepancies and establish consequential correctness where frame comparison is insufficient or unavailable.

Matching frames alone do not establish all consequential renderer state. Never claim equivalence beyond the observed and admitted correspondence scope. Report exploratory execution separately from established scientific results.

These are conceptual distinctions. Do not create a new frontier representation, schema or tracking subsystem.

The purpose of this repository is scientific progress and a maintainable renderer, not the development of infrastructure for its own sake.

## 2. Simplicity is a functional requirement

The preferred implementation is the smallest maintainable implementation that correctly satisfies a demonstrated requirement.

Every new line of maintained code creates a continuing maintenance, review, testing and agent-context cost.

Do not introduce functionality merely because it might become useful.

Before implementing anything substantial, determine:

1. Whether the functionality is needed now.
2. Whether an existing implementation already satisfies it.
3. Whether an existing implementation can be extended or generalized.
4. Whether an established library, platform API or external tool solves it.
5. Whether the requirement can be expressed as ordinary data.
6. Whether a simpler solution would be sufficient.

Only then introduce new implementation code.

Prefer direct functions, concrete data structures and straightforward control flow. A small amount of obvious duplication is preferable to a general-purpose abstraction that introduces greater complexity. Conversely, substantive scientific semantics must have one canonical implementation.

Do not optimize for architectural sophistication, extensibility, hypothetical future requirements or the appearance of engineering rigor.

Do not build frameworks in anticipation of their consumers.

### Zero tolerance for technical debt

Identified technical debt is a completion blocker, not an item to defer to an unspecified future change.

Before a change is considered complete, eliminate all identified technical debt within its approved scope, including:

- Duplicated scientific semantics, validation, execution paths and substantive orchestration.
- Unnecessary abstractions, representations, dependencies and compatibility mechanisms.
- Dead code, unused parameters, obsolete helpers and superseded implementations.
- Redundant computations, resource allocations, compiler invocations and filesystem operations.
- Tests that do not protect a distinct, credible behavioural invariant.
- Missing regression controls for identified material failure mechanisms.
- Contradictory, obsolete or unnecessarily duplicated documentation.
- Temporary workarounds and incomplete implementations presented as established functionality.

Do not defer identified remediation merely because the implementation passes its current tests or qualification cases.

When technical debt is discovered during implementation or review, resolve it within the current approved scope before completion. If resolving it requires a material scope expansion or operator decision, explicitly report the blocker and obtain approval rather than silently accepting the debt.

Technical debt discovered in already integrated code must be addressed through a bounded corrective change. Preserve scientific evidence and qualification requirements when doing so.

A deliberate and documented capability limitation is not technical debt when unsupported functionality is correctly refused. Do not implement speculative capabilities merely to eliminate such limitations.

Prefer the simplest complete implementation. Do not introduce a technical-debt registry, additional governance framework or speculative abstraction to enforce this policy.

The target is the implementation that would have been written had all currently established knowledge been available from the beginning.

## 3. Functionality-driven development

Organize code and tests exclusively by permanent functionality.

Function inventories, historical milestones and implementation phases are evidence and scoped acceptance history, not autonomous development backlogs or a standing work order; authentic execution and observed discrepancies determine the next work. The project does not require one function per PR, one capability per session, one authorization per function or a manually prescribed implementation sequence.

Historical milestones, campaigns, refactoring phases, experiments, PRs and investigation identifiers must not determine production module names, types, execution modes, schemas, environment variables, directory structures or test architecture.

Historical identifiers are legitimate in documentation, evidence provenance and regression-case identities.

A historical case identity is data, never an execution boundary.

Do not select rendering behavior based on a case identifier, caller RVA, scene, experiment, expected image or historical milestone. Rendering behavior follows verified engine state, shader semantics, resource state and rendering commands.

Backwards compatibility is not a project objective. Replace obsolete internal interfaces and contracts outright, updating continuing consumers together and keeping one current representation per responsibility. Preserve historical evidence and provenance independently of old readers, formats and invocation paths. Frozen inputs are immutable evidence, not a continuing execution contract; convert them once to a separate artifact with recorded source and transformation where a continuing consumer needs them, then update continuing consumers together.

Retain a compatibility mechanism only for a named continuing consumer, a necessary functional effect and an explicit retirement condition; immutable evidence alone does not justify an adapter. Removing an obsolete capability requires no replacement. Preserve original calling conventions, object layout, resource identity and observable behavior required by retained engine code. Keep the shared host launch-lease identity while any execution path that can own the installation depends on it.

Remove superseded implementations and their redundant tests when their replacement is established.

## 4. Permanent architectural boundaries

Maintain one canonical owner per responsibility.

- Engine reconstruction owns recovered engine and ABI semantics.
- The shared workload contract owns typed rendering inputs.
- The OpenGL backend owns faithful OpenGL rendering.
- The Metal backend owns Metal rendering, including native GPU storage and lifetime, shader translation and compilation, pipelines, submission, synchronization and render passes.
- Acquisition adapters observe or translate external state.
- Replay adapters load retained input and invoke the backends.
- Comparison code evaluates observations.
- Independent qualification owns reference selection, trusted execution and qualification decisions.
- Scientific knowledge records established findings and uncertainty.

### Preservation of the original engine

The original EU4 graphics engine remains the owner of its compatible existing behavior. Maintained engine reconstruction owns only the recovered semantics necessary for replacement, scientific observation or integration with the maintained backends.

The `_Gfx*` boundary is a preferred intervention boundary, not a mandatory replacement inventory. Direct or indirect OpenGL dependencies and demonstrated Metal incompatibilities determine the necessary replacement scope, including replaced portions of mixed functions.

Preserve compatible original backend-independent computation, state management, engine objects, allocation and lifetime behavior, resource orchestration and rendering orchestration where beneficial. For each encountered capability compare retention, partial substitution and coherent replacement using total maintained complexity, not patch size or untouched-function count. Choose the simplest path that preserves the required effects; a larger coherent replacement may eliminate duplicate state or an entire compatibility layer. A GL token at an engine interface is acceptable where local conversion is simplest, but it must not impose a GL object model or state machine. Reject general GL emulation on Metal and wholesale reconstruction of compatible graphics logic.

Metal owns native GPU storage and lifetime, shader translation and compilation, pipelines, submission, synchronization and render passes. Authentic execution translates and compiles shaders dynamically from live stage data without production reliance on offline prepared associations.

Do not introduce a parallel graphics stack or duplicate original engine responsibilities without demonstrated technical necessity. Do not weaken the existing canonical ownership, live/offline reuse, resource continuity or rendering-semantic invariants.

The canonical typed and serialized workload contracts own rendering inputs.
There is one native workload representation: resource tables and an ordered
operation array. A single draw is a one-operation workload. Historical
serialized shapes end at the Python preparation boundary and never become a
second native representation; the native loader admits only the canonical form. Acquisition witnesses retain provenance and observation
continuity. Consumers reuse canonical workload admission. Keep resource
identity separate from payload identity across native state, serialization and
comparison. Ordered
execution preserves resource contents and the causal order of operations:
prepared resources and attachments persist across operations, and an update
changes contents without changing identity. Captured intermediate contents must
not silently replace candidate-produced contents within a claimed
reconstruction scope.

### Execution continuity invariants

- A backend must preserve resource identity and effective resource contents across ordered operations. Reinitializing resources from captured intermediate data is not faithful execution.
- GPU-visible updates must preserve execution order, including the values consumed by previously encoded but not yet completed commands.
- Resource-coordinate conversions must be explicitly derived from the resource representation and executable interface, not from historical case identities or expected images.

Maintain one OpenGL backend and one Metal backend.

Offline replay and live execution share each backend's rendering semantics and execution implementation. Context creation, presentation, resource acquisition, synchronization and observation may remain adapter-specific.

The backend must not depend on the serialized workload format, historical evidence layout, comparison implementation or qualification policy.

Do not introduce a separate live renderer and offline renderer.

Do not make offline replay reconstruct a fake EU4 process solely to invoke rendering logic.

Do not make live execution serialize engine state to disk merely to reuse offline rendering. Typed live operations never require a serialized round trip.

CPU function experiments and GPU rendering experiments may use different typed inputs. They should share appropriate evidence, comparison and qualification primitives rather than being forced into an unnatural universal representation.

## 5. Legacy repository policy

The historical implementation is a research reference, not a runtime dependency.

Its pinned revision, documentation, original evidence and useful scientific implementation may be consulted deliberately.

Do not copy historical subsystems wholesale.

When transferring code, preserve the relevant scientific semantics while removing obsolete interfaces, unnecessary dependencies, experiment-specific dispatch and historical orchestration.

A transplanted component must justify its presence in the new architecture independently of its historical importance.

Do not import a large dependency merely to reuse a small function.

Do not add the historical repository to the normal Python import path, native include paths or maintained build.

One-time historical evidence conversion may use the pinned historical tools in a separate environment. The resulting evidence must be usable without those tools.

No maintained runtime or mandatory qualification may require the historical checkout.

## 6. Libraries and existing tools

Prefer established libraries, operating-system facilities, compilers and development tools.

Use the existing Apple OpenGL and Metal APIs, Ghidra, LLDB, standard Python libraries, numerical libraries, native build systems, test frameworks and Git where appropriate.

Do not implement project-specific substitutes for capabilities that these tools already provide.

In particular, do not introduce:

- A custom build system.
- A custom test framework.
- A workflow engine or campaign platform.
- A generic artifact registry.
- A custom database or knowledge-graph service.
- A custom experiment programming language.
- A generalized configuration framework.
- A custom agent runtime or continuation engine.
- Signing and authorization infrastructure without a separately approved demonstrated need.

A thin wrapper around an existing tool is acceptable when it supplies necessary EU4-specific behavior.

The wrapper must remain thin.

## 7. Source budget

**Role separation.** Numerical maintained-source budgets apply to the **harness-development agent** maintaining the harness, scientific tools and reusable workbench. They do not apply to the autonomous migration agent implementing reconstructed OpenGL, native Metal functionality, engine semantics, comparison contracts, regression tests, temporary replacements or consolidation.

The architectural target of 29,500 maintained source LOC remains a harness-design complexity aspiration. Harness-development source accounting is cumulative and anchored at the agreed role-separation baseline `bd719b90` (`B0 = 54,390` maintained LOC including tests) as defined in [docs/budget.md](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18): `H_t = B0 + Σ ΔH_i`, where only harness-development changes enter `ΔH_i`. Autonomous migration changes are a separate informational account `M_t = Σ ΔM_i`; total census is `C_t = H_t + M_t`, reported separately for architectural oversight. The previously approved total-tree ceiling of 54,448 corresponds at `B0` to a cumulative harness allowance of +58 LOC; harness development remains numerically bound by the approved harness allowance, and exceeding it requires explicit operator approval. The temporary overlap and historical reconciliation records apply as recorded; migration growth or migration deletion neither consumes nor creates harness capacity.

For autonomous migration, no numerical source-line ceiling, zero-net-growth rule, deletion-funded allowance, temporary-overlap allowance, LOC-based permission to continue, or LOC-based checkpoint, promotion or merge rejection applies. Migration changes may increase maintained source when required for faithful reconstruction, native Metal implementation, narrowly scoped engine semantics, function-specific observation or comparison contracts, regression tests, justified temporary replacements or consolidation. The migration agent remains obligated to minimize complexity, avoid redundant implementations, preserve test quality and respect the established architectural, scientific and operational boundaries in this document.

Routine source-growth accounting for migration is **informational only**. Reuse the existing Git working-tree census in [docs/budget.md](docs/budget.md#reproducing-the-census) when a measurement is useful; do not require repeated hand-authored census scripts, per-round budget reconciliation, unrelated deletions or LOC-based pauses. Preserve historical allowance records and measurements as historical statements; do not rewrite them to conform to this policy. Do not introduce a new policy engine, census hook or role-management subsystem. If a necessary corrective harness implementation cannot reasonably fit the approved harness allowance, report the required increase explicitly for operator approval instead of removing independent regression controls, compressing formatting or sacrificing test quality.

## 8. Growth approval

Any nontrivial change must identify the existing implementation or capability that it extends, consolidates or replaces.

Within the authorized envelope, the autonomous migration agent selects scientific scope, scientific selectors, candidate instrumentation, diagnostic comparators, internal Metal representations, appropriate regression tests and justified consolidation. Editing a candidate file cannot change the approved checkout used for launch or acceptance. The numerical source-budget threshold, allowance and overlap provisions of this section apply only to **harness-development** changes; migration changes are governed by §7 role separation and the scientific, architectural and operational boundaries here.

For harness development, net enabling-infrastructure growth requires explicit justification. Changes over 200 net enabling LOC or 500 net total LOC, individually or cumulatively, trigger written justification within the approved cumulative harness allowance; they do not require repeated approval by themselves and grant no extra capacity. Report harness and migration deltas separately against the agreed baseline; a migration change never enters the harness threshold account.

Obtain explicit operator approval before the affected action for:

- A new maintained enabling subsystem or a substantial new runtime dependency.
- A new or significantly changed execution model.
- For harness development, exceeding the applicable cumulative harness allowance defined in §7 (or the historical temporary overlap where applicable); this is not a migration gate.
- Changing host safeguards, admission authority, validator revision or identity, verdict meaning, exactness or tolerance, protected operational authority or protected acquisition or qualification observation boundaries, or materially weakening a continuing claim.
- Extending the authorized session beyond its recorded deadline, promoting or merging an accepted candidate, or performing actions outside the authorized migration mission.
- Any other change requiring approval under §10–§12 or §14–§15.

The native `glslang` and `SPIRV-Cross` linkage with a runtime `flip_v_mask` has standing approval under this section; integrate it only as a demonstrated need permits. Promotion, merge and session extension remain separate operator decisions; continue independent authorized work while approval is pending.

Before work requiring approval begins, document the following:

1. The concrete requirement and why it is necessary now.
2. Existing functions or modules that could satisfy it.
3. Generalization and consolidation opportunities.
4. External libraries and tools considered.
5. The simplest credible alternative and what it would omit.
6. Estimated added, removed and net source LOC.
7. Expected scientific, enabling and test LOC.
8. Existing implementations that become unnecessary.
9. The expected verification procedure.

After implementation, report actual LOC impact and deviations from the estimate.

Post-hoc generic explanations are insufficient.

Do not split work into artificially small changes to circumvent cumulative approval.

A request to implement an already approved, bounded design authorizes that design, not arbitrary adjacent functionality.

## 9. Scientific correctness

Never weaken scientific correctness for implementation convenience or LOC reduction.

Keep the following evidence tiers distinct:

- Static analysis.
- Emulated original execution.
- Authentic original EU4 execution.
- Synthetic fixtures.
- Candidate execution.
- Diagnostic comparisons.

Do not silently substitute one tier for another.

A successful process execution does not establish correct rendering.

A matching final image does not establish all relevant state or submission semantics.

A successful differential test does not automatically establish independent qualification.

Every conclusion must identify its applicable scope, original reference and limitations.

Preserve original executable identity, evidence identity, relevant environment, resource provenance, ordering and applicable observations.

An unavailable observation remains unavailable. An unsupported operation remains unsupported.

Do not invent missing fields, replace missing original evidence with candidate output, or treat unobserved state as an established default.

Evidence remains bound to the artifact and source association actually observed. Historical observations remain valid for the artifacts that produced them but must not be attributed automatically to a later build. A consequential source change requires proportionate reacquisition of affected authentic observations before claiming that the final implementation demonstrated the behavior; a change outside the observed behavior does not mechanically invalidate unrelated historical evidence. Distinguish the artifact actually observed, its source association (including dirty or unverified builds), the current candidate artifact, the current durable checkpoint and any evidence requiring reacquisition. Reuse existing digests, build-association metadata and Git provenance; do not introduce a dependency-tracking or evidence-invalidation framework.

Do not expose nominal support for partially implemented functionality. A backend must implement every applicable part of an admitted operation's contract or return a precise unsupported result. Where an original observation is incomplete, an assumption needed for a scoped experiment must be explicit in the workload, scientifically justified and retained in its provenance. Exact output for one workload does not establish general equivalence of unobserved state.

Do not normalize away real discrepancies.

Any nonzero tolerance requires explicit scientific justification, a defined scope and operator approval. Do not introduce tolerance merely to make a failing exact comparison pass.

## 10. Independent qualification

The candidate implementation must not determine its own scientific correctness.

The approved clean validator revision owns mandatory case selection, input verification, reference identity, independent build, applicable observations, comparison rules and final verdict.

Compare all applicable captured state against the trusted input. Verify state
restoration independently of agreement between executions and final pixels.

Candidate execution receives only the required admitted inputs and a bounded output destination. Protected expected outputs must not be supplied to it.

The agent may inspect original observations, expected images, inputs and reference values diagnostically. Preserve original evidence independently sourced and immutable; never write protected evidence, select behavior by case identity, or substitute expected values or candidate results for missing references. Inspection rights are separate from what the validator supplies to candidate execution.

Use immutable candidate commits and a reviewed source closure. Record the relevant compiler, SDK, executable, source and environment identities.

Trusted validation must not execute a candidate-provided validation module, case definition or arbitrary build recipe. Candidate copies of tools, validation and tests are diagnostics and are not part of the approved validator. Changing validator identity, verdict meaning, exactness or tolerance, or materially weakening a continuing claim requires explicit operator approval.

Do not claim stronger isolation than has actually been established. In-process native observers do not establish protection against arbitrary malicious code sharing their address space. The qualification corpus is a regression and independent-execution reference corpus, not a demonstrated blinded holdout: the installed sandbox restricts writes, not reads, and additional agent-wide read isolation is not a completion requirement. If actual agent behaviour demonstrates inappropriate reference use or case specialization, propose a targeted response from the observed mechanism.

Preserve meaningful negative controls, including actual draw omission, incorrect input, incorrect reconstructed behavior and evidence-integrity failure.

Focused qualification is diagnostic. Missing mandatory evidence prevents an aggregate success. Never credit an unrun case. Name the approved validator revision and corpus behind each verdict. A candidate may retire an obsolete obligation or interface without preserving its invocation or serialization; report the resulting incompatibility as an intermediate limitation.

Do not implement cryptographic signing, elaborate promotion workflows or additional governance mechanisms merely because the historical repository used them.

### Validator identity

Independent qualification runs from an approved, clean validator revision in a checkout distinct from the candidate. The approved validator controls the build, inputs, references, observations, comparison and verdict; candidate copies of tools, validation and tests are diagnostics and cannot define acceptance. Development self-tests remain available, but they must not be described as independent qualification and must not produce an aggregate pass.

Do not maintain separate source implementations merely to separate trusted from candidate execution. Where possible, compile the same execution adapter from the trusted revision and link it against the candidate scientific implementation.

## 11. Test philosophy

Tests protect permanent behavioral invariants, not historical implementations or individual PRs.

Choose verification proportionate to the change: focused checks for local diagnostics and acquisition logic, broader checks across affected backends, ordering and lifetime for shared execution or resource semantics, applicable authentic differentials and regressions for renderer changes, affected admission/cancellation/display/cleanup/restoration controls for operational safeguards, and accuracy, consistency, links, source references and diff scope for documentation. Full independent qualification belongs at meaningful milestones or acceptance claims, not routine exploration or documentation by default. See [proportionate verification](docs/assessment/component-audit-and-consolidation.md#proportionate-verification).

Maintain the smallest test implementation that establishes the required behavior.

Use standard test frameworks and parameterized or data-driven cases.

Before adding a test, determine whether an existing test or fixture can be extended.

Do not introduce another native host, fixture framework, test profile, test runner or acceptance pipeline if an existing one can perform the required verification.

Prefer one native rendering test interface with multiple workloads over separate custom hosts for each renderer feature.

Retain distinct scientific observations, negative controls, evidence tiers and meaningful failure conditions.

Do not preserve duplicate tests solely because they once detected a historical defect.

Conversely, do not remove unique behavioral coverage merely to reduce LOC.

The agent may consolidate or retire obsolete obligations and redundant regressions without per-case approval, preserving coverage of continuing claims. Retire a redundant control only after identifying the surviving control that detects the consequential failure; an obsolete capability needs no replacement. Review each protection by purpose: retire secrecy-only controls without recreating them, and preserve host, data, original-executable and evidence write protection. Material weakening of a continuing claim, changes to exactness or tolerance, and substantive redefinition of qualification require explicit approval. Group necessary validator updates while unrelated authorized work continues.

Any net test LOC growth requires concrete justification.

The number of test methods is not a measure of scientific coverage.

Build failure, unsupported platform, skipped test and missing evidence must remain distinguishable from a successful execution.

Never claim that mocked GPU execution establishes native renderer correctness.

A negative control must demonstrate that the tested failure condition is reachable and that the test detects it. A determinism test compares independently retained outputs, never a file with itself. An access-denial test attempts to read an existing protected artifact. Missing files, stale outputs and comparisons of an artifact with itself establish nothing.

Tests and candidate executions never write into protected evidence directories; their output belongs in a directory the test owns.

`workload_view.prepare()` may return the original canonical input path. Before any mutation experiment, create and verify an independent scratch copy of the input and required resources.

## 12. Agent integration and autonomy

DSH owns model interaction, autonomous development, continuation, sessions and tool invocation. The repository supplies scientific operations and minimal integration.

The normal autonomous model is one interactive native DSH goal per authorized session with retained native history. The operator supplies the bounded envelope and submits the standing goal once in a fresh browser session; retries, reconnects, submissions or new goals never renew the deadline. The browser route is canonical and retains native history. The permanent autonomous migration mission is defined in §1. Routine migration sessions do not require a function-specific, capability-specific or experiment-specific objective; for example, "Drive the Metal migration forward for one hour" instructs the agent to execute the permanent mission for that duration under the standing scientific, architectural and operational constraints. Harness-development source growth remains numerically budgeted; autonomous migration source growth is informational.

The agent independently selects experiments, investigates original behavior, determines necessary replacements, implements corrections, performs differential validation, records scientific knowledge and continues execution. Continue across individual successes, failed experiments, guards, reconstructions, rendering milestones, tooling fixes and completed consolidations. Only envelope exhaustion, explicit operator cancellation, a genuine mission-wide blocker preventing further meaningful authorized progress, or actual completion of the permanent mission ends work normally. When insufficient time remains for meaningful safe work, settle and preserve the current result through the existing checkpoint and bounded-termination mechanism rather than consuming remaining rounds with repetitive no-progress reports; do not mark the permanent mission complete. The session integration refuses a continuation round when the bounded remaining time is below the safe-work reserve, settles the completed round through the existing flush/checkpoint path, disarms the goal and records `expired`; the existing deadline timer and operator cancellation remain the terminal mechanisms. This is a bounded admission guard, not a progress detector or new controller. Ordinary scientific failures and mismatches are investigated rather than treated as operational termination. Dedicated-tool operational failures terminate immediately through the established blocked/error mechanism. Report unexpected server exit, checkpoint failure, round-limit exhaustion and lost continuation as operational interruptions distinct from scientific results. Completing one function, passing one regression test, reaching one checkpoint or completing one experimental investigation does not complete the permanent mission.

Use existing tools and native DSH continuation. Do not build a parallel agent framework, scheduler, supervisor, goal controller or general orchestration system. Expose the same Python operations through the CLI and native DSH tool definitions; do not maintain separate implementations. Adopting repository policy does not change running bindings or activate permissions in an existing session; new authority takes effect only through a separately approved launch or tool revision.

Routine static reverse engineering uses the canonical retrieval-first `eu4_research` / `tools.research` interface over the indexed read-only corpus (`resolve`, `search_text`, `function`, `decompile`, `callers`, `callees`); it requires neither Java nor Ghidra. Ghidra remains available for bounded supplementary emulation and exceptional new analysis; the autonomous agent may use it when it is the scientifically adequate and efficient investigation mechanism, but must not use emulation to avoid authentic observations when the scientific question depends on actual runtime behavior. Existing and newly generated emulated-original evidence retains its separate tier; static results are hypotheses rather than native behavioral evidence.

**Pseudocode-first original-function investigation.** Use retained Ghidra pseudocode as the default interface for understanding original EU4 functions:

1. Identify the relevant function from the authentic execution frontier.
2. Resolve the function identity where necessary and retrieve its pseudocode with `eu4_research`, and inspect callers/callees as needed.
3. Establish control flow, state mutations, dependencies and consequential OpenGL effects from the pseudocode. Note decompiler warnings and resolve them with targeted disassembly before treating the pseudocode as a complete contract.
4. Use targeted disassembly of the pinned executable only to resolve concrete uncertainties: calling conventions and ABI, register-level behavior, patch prefixes and trampoline correctness, material decompiler warnings, ambiguous branches or indirect calls, exact memory widths and offsets, lookup tables and constants, and discrepancies between static and runtime evidence. Do not routinely rederive complete semantics from assembly after reliable pseudocode has been examined.
5. Use emulation for controlled CPU-side experiments where they add meaningful evidence.
6. Decide retention or replacement, then verify through applicable scientific evidence and authentic execution. Pseudocode is not authoritative runtime evidence; authentic execution remains the final authority.

Static data, lookup tables and constants not exposed by the indexed corpus are retrieved by targeted inspection of the pinned executable; do not add a separate static-data subsystem for that purpose.

**Scientific tool roles.** Use research for original static semantics; emulation for controlled original CPU-side experiments; authentic capture and trace for actual original and candidate observations; function comparison for corresponding behavioural equivalence; replay and comparison for retained scientific contracts; qualification for independent correctness claims; and translation for native shader investigation and implementation. Drive tool use by the scientific question. Do not impose invocation quotas or invoke every tool each round.

**Function identity, comparison and extension.** Function identity is bound to the verified executable, exact entry RVA, observed frame and replacement/module checks. Original spellings are reconciled only where the exact-entry retained corpus establishes the aliases; explicit signatures preserve empty-versus-nonempty parameters and trailing qualifiers, distinct overloads and namespaces are refused, and exported replacement symbols require exact normalized identity. Comparisons reuse the canonical identity and the shared observation/provenance/effect-comparison machinery; adding a function supplies its faithful reconstructed engine/GL implementation, its bounded registration row in the existing GL live installer, and its function-specific comparison adapter in the existing live-contract table. Do not build a second comparison framework, generic contract language or automatic migration registry.

**Operational failure is not a scientific finding.** Dedicated tools are expected to work. Distinguish operational failures from scientific outcomes:

| Situation | Behaviour |
| --- | --- |
| Required dedicated tool is missing, cannot be invoked, or its implementation crashes | Terminate with an operational error |
| Required external executable, dependency, corpus or live-execution prerequisite is missing | Terminate with an operational error |
| Sandbox prevents a required scientific operation | Terminate with an operational error |
| Live launch or settings restoration fails or is unsettled | Terminate with an operational error; never claim clean settlement |
| Candidate reaches an unimplemented function, behaves incorrectly, or a valid differential reports mismatches | Investigate and continue |
| A valid emulation or research query is inconclusive or finds nothing | Select a better scientific query and continue |
| Tool rejects a malformed request | Correct the request |
| Authorized time envelope expires | Normal bounded termination |

The session integration terminates immediately on a dedicated tool's operational failure by blocking the native goal with the diagnostic, without waiting for repeated blocked rounds. The terminal report identifies the failed tool, request, concrete failure, latest durable checkpoint, unresolved operational state (including settings restoration), launch record and session-trace location. Preserve completed checkpointable work through the existing checkpoint path; never claim the migration is complete.

When dedicated tooling fails operationally, do not switch to an offline migration mode, replace the tool with improvised shell scripts, implement a temporary replacement, retry a deterministic failure repeatedly, or continue unrelated reverse engineering or documentation writing merely to consume the remaining time. Bash remains appropriate for compilation, executable-data inspection and targeted disassembly, but not as a substitute for broken dedicated tools.

Use Git for meaningful checkpoints and recovery. Preserve the distinction between an ordinary candidate checkpoint and an independently qualified checkpoint. Preserve cancellation and practical worker cleanup; do not claim lifecycle guarantees that have not been demonstrated. Native DSH checkpointing owns round commits; leave candidate staging, commits and branch movement to it, including manual `git add` and `git commit`. Ordinary Git inspection (`git status`, `git diff`, `git log`, `git show`) remains available. Do not create a separate automatic commit mechanism in the agent workflow.

### Standing authorization for live EU4 execution

Authentic live EU4 execution is an ordinary and expected scientific development operation. Authorization of a bounded autonomous migration session includes authorization for routine live EU4 launches, observations, captures and differential experiments using the admitted original OpenGL (O), reconstructed OpenGL (G) and exclusive Metal (M) configurations.

Unless the operator explicitly restricts the session, the agent must independently decide when these executions are scientifically useful. Do not request separate operator approval for individual live runs, repeated experiments, candidate rebuilds, changed scientific selectors, progression to another encountered capability or successive admitted candidate artifacts within the authorized envelope.

This standing policy does not authorize starting an unrequested development session, bypassing executable admission, extending an expired session, changing protected operational safeguards or protected acquisition or qualification observation boundaries, or weakening independent verdict requirements.

All live executions must use the existing admitted execution path, process ownership, display isolation, settings preservation, artifact admission, deadline and cleanup mechanisms. If the current infrastructure cannot perform an otherwise authorized live experiment, treat that as a concrete operational or scientific infrastructure limitation. Do not reinterpret it as a general requirement for the operator to authorize every live execution.

This subsection supersedes conflicting active instructions elsewhere in the documentation. Historical authorization records and scientific results remain unchanged.

### Scientific and economical use of live execution

Use live execution consciously, purposefully and proportionately.

Before a live experiment, identify the scientific question, relevant execution configuration, intended observation and a reasonable stopping condition. This is an ordinary agent decision, not an operator approval request or a mandatory planning document.

Prefer the existing cheapest scientifically adequate operation. Reuse retained observations, static analysis, emulation, offline replay and focused tests where they answer the question without another live launch. Use authentic live execution whenever the question depends on original runtime behavior, actual replacement dispatch, resource lifetime, ordered execution, exclusive Metal continuation or consequential output equivalence. Do not substitute offline or synthetic results for required authentic observations merely to reduce execution time.

Where practical, acquire related observations during one execution, reuse established setup and avoid redundant restarts. Do not force unrelated observations into one run when doing so would weaken scientific correspondence or complicate interpretation. Avoid repeating a failed experiment unchanged unless repetition is necessary to investigate nondeterminism, reproducibility or an operational failure.

Use appropriately bounded selectors, durations and retained evidence. Terminate an execution when its scientific purpose has been achieved, an established stopping condition is reached or meaningful continuation is no longer possible. Retain enough information through existing session logs and evidence mechanisms to explain what each material live experiment established.

No new approval workflow, experiment-planning subsystem, launch counter, quota mechanism or logging framework is required by this policy.

The intended principle is scientifically economical live execution, not minimizing launches at the expense of correctness.

### Execution roles and authorization

Three responsibilities are distinct; they do not require three software layers or duplicate implementations.

- **Candidate scientific development** is autonomous within the authorized envelope. The agent may develop, modify, execute, consolidate, diagnose and checkpoint scientific tooling, including appropriate code under `tools/` and `validation/`, observation selectors, acquisition logic, instrumentation, comparisons, renderer code, tests and enabling tools. Label candidate diagnostics and retain provenance; candidate edits never change the approved checkout used for launch or acceptance. These changes remain subject to the current technical admission and checkpoint eligibility until the corresponding integration change is adopted.
- **Protected operational ownership** is the minimal approved code protecting the host, user data, original executable and evidence, and controlling launch, artifact admission and provenance, lease, display and focus isolation, settings restoration, deadline, cancellation and owned-process cleanup. Candidate instrumentation may change within those bounds.
- **Independent qualification** is controlled by the approved clean validator revision, which owns reference selection, comparison rules, acceptance criteria and verdict. Tool authorship confers no verdict authority.

Autonomous decisions include when to launch EU4, which admitted configuration to execute, scientific selectors and observations, candidate rebuilds and corrections, whether another run is warranted, and which blocker to investigate next. Automatic per-run technical admission remains necessary; manual per-run operator authorization does not. Do not conflate authorization under this policy with technical admission under the currently running integration.

### Authorization envelope

One operator authorization establishes a bounded autonomous development session under the permanent migration mission, the approved execution configurations, the session deadline and standing architectural, scientific and operational constraints. Within that envelope, the agent independently selects, investigates, implements, executes and validates the necessary work. Ordinary scientific development decisions, including individual live launches, are not authorization events. Harness-development source growth remains subject to the applicable numerical budget defined in §7; autonomous migration source growth is informational and not an authorization or continuation gate.

Explicit operator approval remains required to:

- change host safeguards, admission authority, protected operational authority, protected acquisition or observation boundaries, process ownership, launch or sandbox policy, or evidence provenance or write controls;
- for harness development, exceed the applicable aggregate source allowance defined in §7, including authorized temporary overlap; introduce a new maintained enabling subsystem or substantial runtime dependency; or make a significantly changed execution model;
- change the approved validator revision or identity, independent qualification observation boundaries, verdict meaning, exactness or tolerance, or materially weaken a continuing claim;
- extend the authorized session beyond its recorded deadline;
- perform actions outside the authorized migration mission;
- promote or merge an accepted candidate under the existing integration policy.

A session authorization does not override technical admission requirements. If an admitted configuration or required trusted capability is unavailable, report the exact operational limitation and terminate under the operational-failure rule above. Continuation applies only to valid scientific results and correctable requests.

Do not seek operator approval simply because the next function, experiment, scientific selector, implementation decision or candidate artifact was not individually specified.

A candidate declaring its own goal complete is not a scientific qualification decision.

Operational contract: provision with `dsh/provision.sh` and start one bounded window with `python3.14 dsh/run.py --workspace <linked-worktree> --validator <clean-checkout> --validator-commit <approved-sha>`. The native tools invoke the existing CLIs; `eu4_replay` is development execution, not qualification. Deadline, checkpoint, cancellation and containment limits are in [dsh/README.md](dsh/README.md).

## 13. Knowledge and documentation

Scientific knowledge is a permanent project asset.

Record verified behavior, ABI findings, original addresses, state and resource semantics, successful and unsuccessful experiments, remaining uncertainties, implementation ownership and qualification scope.

Knowledge dossiers capture derived scientific knowledge: functional contracts, recovered structure and field semantics, consequential OpenGL dependencies, retention or replacement decisions, relevant experimental evidence, unresolved uncertainties and implications for further authentic execution. Do not duplicate substantial portions of retained Ghidra pseudocode or extensive raw disassembly; reference the canonical research inventory and exact function identities instead. Documentation supports continuation of the migration; it is not an independent deliverable pursued for its own sake.

Organize findings by original function, renderer component and scientific concept.

Use one authoritative location per conclusion. Link to it instead of creating parallel descriptions.

Preserve negative findings to prevent repeated failed investigations.

Use concise Markdown, ordinary data files and Git references. Introduce a database or knowledge service only if a concrete requirement establishes that the existing representation is insufficient.

Historical documentation and immutable evidence are not subject to production milestone-naming rules.

Do not modify historical evidence to make its naming or structure conform to the new architecture.

Do not allow documentation growth to become a substitute for scientific progress.

## 14. Execution discipline

Pursue the permanent migration mission or explicitly authorized infrastructure work, and nothing unrelated. Within autonomous migration sessions, authentic execution and observed discrepancies determine the next scientific and implementation task.

Prefer native file search, read and edit tools for ordinary repository operations, and dedicated `eu4_*` research tools for original-function investigation. Use Bash for builds, legitimate executable inspection and operations that genuinely require a shell. Do not repeatedly retrieve information already available in the active context, rederive established scientific contracts without a concrete reason, or inspect tool implementations when their exposed descriptions and canonical examples suffice. Avoid unnecessary full regression runs for documentation-only changes; do not weaken mandatory regression or qualification requirements. Long-running offline diagnostics may use the existing managed background bash job interface.

Use the designated worktree. Do not modify the primary checkout, unrelated branches, original evidence or protected qualification state.

Use the pinned historical revision when extracting existing code.

Apply risk-based verification proportionate to the change. Choose checks that could reveal a consequential failure: documentation changes verify accuracy, consistency, links, source references and diff scope; local diagnostics and acquisition logic exercise affected positive and negative paths; renderer changes run applicable authentic differentials and regressions; shared execution or resource semantics broaden checks across affected backends, ordering, lifetime and intermediate state; operational safeguards exercise admission, cancellation, display isolation, cleanup and restoration; independent qualification verifies continuing claims and failure detection. Full independent qualification belongs at meaningful milestones or acceptance claims, not routine exploration or documentation by default. See [proportionate verification](docs/assessment/component-audit-and-consolidation.md#proportionate-verification).

Do not replace a failed implementation with a weaker test.

Do not modify expected outputs to match the candidate.

Do not treat an unavailable prerequisite as authorization to change the scientific requirement.

If blocked, report the exact missing prerequisite, the affected requirement and the work that remains incomplete. An unavailable operational prerequisite terminates under §12; continuation applies only to valid scientific results and correctable requests.

Keep native dependencies explicit and builds reproducible.

Keep generated outputs, temporary files, downloaded dependencies, compiled binaries and private evidence out of the maintained source tree.

### Genuine blockers

Ordinary implementation uncertainty is not an operator blocker. The agent is expected to investigate and resolve problems independently. A failed test, unsuccessful experiment or previously unencountered function is ordinarily part of autonomous scientific development.

Escalation is appropriate only where meaningful progress genuinely requires an operator decision, protected infrastructure change, missing external prerequisite or budget exception.

### Background isolation for original EU4 execution

All routine live launches within the authorized session remain subject to the established BetterDisplay background-display procedure. Reuse the qualified `EU4 Test` virtual display (1920×1200, HiDPI disabled, 1728×1117 windowed, 27 px margin), preserve the physical display as primary, place the game window entirely on the virtual display, and prevent unexpected foreground activation.

Use the existing host-wide launch lease and owned-process cleanup. Preserve and restore game settings. Retain the display-placement, process-ownership and cleanup observations with the acquisition.

The historical background plan must explicitly enable the focus guard. Injected-library presence and BetterDisplay availability are not evidence of successful isolation; retain actual window-placement and foreground-activation observations.

If BetterDisplay isolation cannot be established or maintained, refuse or terminate the live acquisition. Never fall back to foreground execution, activate EU4, send global input events or move unrelated windows.

These requirements are automatic operational constraints on every live experiment. They are not reasons to request individual operator approval when a launch satisfies the established session contract.

Live capture runs inside an operator-authorized bounded session: the operator-bound configuration supplies the pinned executable, approved libraries, permitted scope, per-experiment duration, remaining session deadline and admitted output location; the agent supplies scientific selectors. The maintained launch envelope in `tools/live_session.py` owns the host-wide installation lease, legacy lease path and offline-window markers, BetterDisplay display selection, focus/placement constraints and windowed settings restoration without an external procedure checkout.

## 15. Completion requirements

A change is complete only when:

- The intended functionality works.
- Its scientific scope is accurately documented.
- Relevant verification and negative controls succeed.
- Required regression coverage is preserved.
- Unnecessary parallel implementations are absent.
- For harness-development changes, cumulative harness source growth is measured and reconciled to the agreed baseline and approved allowance; for autonomous migration changes, source-growth accounting is reported informationally and total census is recorded separately without a migration LOC gate.
- All material limitations and deviations are reported.
- All identified technical debt within the approved scope has been eliminated; no known unnecessary implementation, ineffective regression control or contradictory documentation remains.

The final implementation report must state:

1. What functionality was established.
2. What source was reused, extracted, rewritten or removed.
3. Which tests and qualification cases actually executed.
4. What failed, was skipped or remains unsupported.
5. Added and removed source LOC by responsibility.
6. Any remaining duplicated implementation or temporary dependency.
7. Any decision requiring operator approval.

### Autonomous session completion

Establishing a scoped scientific result is a checkpoint, not completion of the permanent migration mission. Continue across individual successes, failed experiments, guards, reconstructions, rendering progress, tooling fixes and completed consolidations within the authorized envelope.

Only envelope exhaustion, explicit operator cancellation, a genuine mission-wide blocker preventing further meaningful authorized progress, or actual completion of the permanent mission ends work normally. Report unexpected server exit, checkpoint failure, round-limit exhaustion and lost continuation as operational interruptions distinct from scientific results.

At session termination, preserve the latest established scientific result and the current candidate state through the existing checkpoint and recovery mechanisms. Distinguish qualified results, exploratory progress and incomplete work.

The session report must state:

- initial and final authentic execution frontier;
- initial and final established correctness scope;
- material investigations and their results;
- original functionality retained and replacements introduced;
- actual differential evidence and independent qualification results;
- unresolved discrepancies and infrastructure limitations;
- added, removed and net maintained source LOC by responsibility (informational for autonomous migration; budget compliance for harness development);
- any decision requiring operator approval;
- the reason the session terminated.

Use the existing session logs, evidence records and implementation-report structure. Do not create a separate reporting subsystem. Do not require the agent to manufacture a completed capability at the end of every session; a scientifically useful investigation that establishes why further progress is blocked is a legitimate session result when described accurately.

Do not claim completion based on a plan, successful compilation, documentation or unverified intent.

The preferred outcome is the implementation that would have been written had all current scientific knowledge been available from the beginning, without the accidental complexity of the historical research process.
