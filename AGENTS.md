# Agent instructions

These instructions are binding. The project is a compact scientific workbench for reverse engineering, faithful reconstruction, Metal migration and performance optimization of Europa Universalis IV on macOS.

The permanent architecture is defined in `docs/architecture.md`, the source budget in `docs/budget.md`, the demonstrated capabilities and limitations in `docs/status.md`, and the scientific knowledge in `docs/knowledge/`.

## 1. Objective

Understand the original EU4 executable, faithfully reconstruct its relevant behavior, establish independently qualified OpenGL semantics, migrate those semantics to Metal, and optimize measured performance without weakening correctness.

### Authority hierarchy

1. Authentic observations of the running original EU4 executable are the primary empirical authority.
2. Static reverse engineering and Ghidra emulation are supplementary research mechanisms; they inform hypotheses but are not the primary validation mechanism.
3. Reconstructed OpenGL is authoritative only within its demonstrated and independently qualified scope.
4. Metal must reproduce applicable original and reconstructed semantics.
5. Synthetic fixtures protect invariants but do not establish original EU4 behaviour.

Reconstructed OpenGL is authoritative only within its independently qualified scope. Metal inherits no authority from reconstructed OpenGL outside that scope. Optimized Metal must preserve the applicable qualified faithful behavior.

Production Metal must not depend on OpenGL/Metal interoperability.

### Reconstruction loop

The permanent order of work is:

1. Investigate the original EU4 behaviour.
2. Reconstruct the function or capability in OpenGL.
3. Establish functional equivalence in an authentic live EU4 run using reconstructed OpenGL.
4. Implement or reuse the corresponding Metal capability.
5. Establish correctness in an authentic live EU4 run using exclusive Metal.
6. Retain differential evidence and protect existing capabilities through independent regression qualification.
7. Advance autonomously to the next load-bearing capability.

The three execution configurations are O (original EU4 and original OpenGL),
G (authentic EU4 with selected reconstructed OpenGL functions) and M (authentic
EU4 with exclusive reconstructed Metal). Live reconstructed OpenGL may use
narrowly scoped hybrid substitution, but a replaced function must not delegate
the behaviour it claims to have reconstructed to the original implementation,
and compatible ownership must be demonstrated. The detailed architecture and
handover order are in [docs/architecture.md](docs/architecture.md) and
[docs/plans/autonomous-reconstruction-handover.md](docs/plans/autonomous-reconstruction-handover.md).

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

Historical milestones, campaigns, refactoring phases, experiments, PRs and investigation identifiers must not determine production module names, types, execution modes, schemas, environment variables, directory structures or test architecture.

Historical identifiers are legitimate in documentation, evidence provenance and regression-case identities.

A historical case identity is data, never an execution boundary.

Do not select rendering behavior based on a case identifier, caller RVA, scene, experiment, expected image or historical milestone. Rendering behavior follows verified engine state, shader semantics, resource state and rendering commands.

Do not maintain obsolete compatibility interfaces unless a concrete, approved consumer requires them. Any temporary compatibility mechanism must have an explicit retirement condition.

Immutable evidence can justify a narrow compatibility adapter. Convert at the
boundary into the canonical representation and share validation and execution.

Remove superseded implementations and their redundant tests when their replacement is established.

## 4. Permanent architectural boundaries

Maintain one canonical owner per responsibility.

- Engine reconstruction owns recovered engine and ABI semantics.
- The shared workload contract owns typed rendering inputs.
- The OpenGL backend owns faithful OpenGL rendering.
- The Metal backend owns Metal rendering.
- Acquisition adapters observe or translate external state.
- Replay adapters load retained input and invoke the backends.
- Comparison code evaluates observations.
- Independent qualification owns reference selection, trusted execution and qualification decisions.
- Scientific knowledge records established findings and uncertainty.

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

Offline replay and eventual live execution must share their rendering semantics and execution implementation. Context creation, presentation, resource acquisition, synchronization and observation may remain adapter-specific.

The backend must not depend on the serialized workload format, historical evidence layout, comparison implementation or qualification policy.

Do not introduce a separate live renderer and offline renderer.

Do not make offline replay reconstruct a fake EU4 process solely to invoke rendering logic.

Do not make live execution serialize engine state to disk merely to reuse offline rendering.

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

The current-capability architectural target is 29,500 maintained source LOC, including tests. This is a complexity budget, not an immutable lifetime ceiling. Genuine scientific expansion may justify an approved increase after operator review.

Account separately for:

- Scientific production code.
- Enabling infrastructure.
- Tests.

Count authored physical source lines, including comments, blank lines, native headers, executable configuration, scripts, build definitions and test hosts.

Do not hide executable code in documentation, generated files, data files, vendored project-specific code or external maintained scripts to avoid counting it.

Do not compress formatting, remove useful comments, weaken tests or sacrifice correctness to achieve numerical targets.

Overall repository savings do not justify unnecessary growth in an individual domain.

## 8. Growth approval

Any nontrivial change must identify the existing implementation or capability that it extends, consolidates or replaces.

Any net enabling-infrastructure growth requires explicit justification.

Obtain prior operator approval for:

- A new maintained enabling subsystem.
- A substantial new runtime dependency.
- A new execution model, representation or compatibility obligation.
- More than 200 net enabling LOC in a change.
- More than 500 net total LOC in a change.
- An increase to an approved domain or repository budget.
- Cumulative growth that would exceed these thresholds even if individual changes remain below them.

Before such work begins, document the following:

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

Do not expose nominal support for partially implemented functionality. A backend must implement every applicable part of an admitted operation's contract or return a precise unsupported result. Where an original observation is incomplete, an assumption needed for a scoped experiment must be explicit in the workload, scientifically justified and retained in its provenance. Exact output for one workload does not establish general equivalence of unobserved state.

Do not normalize away real discrepancies.

Any nonzero tolerance requires explicit scientific justification, a defined scope and operator approval. Do not introduce tolerance merely to make a failing exact comparison pass.

## 10. Independent qualification

The candidate implementation must not determine its own scientific correctness.

The trusted qualifier owns mandatory case selection, input verification, reference identity, independent build, applicable observations, comparison rules and final verdict.

Compare all applicable captured state against the trusted input. Verify state
restoration independently of agreement between executions and final pixels.

Candidate execution receives only the required inputs and a bounded output destination.

Protected expected outputs must not be supplied to the candidate.

Use immutable candidate commits and a reviewed source closure. Record the relevant compiler, SDK, executable, source and environment identities.

Trusted validation must not execute a candidate-provided validation module, case definition or arbitrary build recipe.

Do not weaken the existing practical separation between candidate execution and protected evidence.

Do not claim stronger isolation than has actually been established. In-process native observers do not establish protection against arbitrary malicious code sharing their address space. The qualification corpus is a regression and independent-execution reference corpus, not a demonstrated blinded holdout: the installed sandbox restricts writes, not reads, and additional agent-wide read isolation is not a completion requirement. If actual agent behaviour demonstrates inappropriate reference use or case specialization, propose a targeted response from the observed mechanism.

Preserve meaningful negative controls, including actual draw omission, incorrect input, incorrect reconstructed behavior and evidence-integrity failure.

Focused qualification is diagnostic. Missing mandatory evidence prevents an aggregate success.

Do not implement cryptographic signing, elaborate promotion workflows or additional governance mechanisms merely because the historical repository used them.

### Validator identity

Independent qualification runs from an approved, clean validator revision in a checkout distinct from the candidate. Candidate compilation and execution preserve the protected reference boundary: neither may read protected evidence. Development self-tests remain available, but they must not be described as independent qualification and must not produce an aggregate pass.

Do not maintain separate source implementations merely to separate trusted from candidate execution. Where possible, compile the same execution adapter from the trusted revision and link it against the candidate scientific implementation.

## 11. Test philosophy

Tests protect permanent behavioral invariants, not historical implementations or individual PRs.

Maintain the smallest test implementation that establishes the required behavior.

Use standard test frameworks and parameterized or data-driven cases.

Before adding a test, determine whether an existing test or fixture can be extended.

Do not introduce another native host, fixture framework, test profile, test runner or acceptance pipeline if an existing one can perform the required verification.

Prefer one native rendering test interface with multiple workloads over separate custom hosts for each renderer feature.

Retain distinct scientific observations, negative controls, evidence tiers and meaningful failure conditions.

Do not preserve duplicate tests solely because they once detected a historical defect.

Conversely, do not remove unique behavioral coverage merely to reduce LOC.

Any net test LOC growth requires concrete justification.

The number of test methods is not a measure of scientific coverage.

Build failure, unsupported platform, skipped test and missing evidence must remain distinguishable from a successful execution.

Never claim that mocked GPU execution establishes native renderer correctness.

A negative control must demonstrate that the tested failure condition is reachable and that the test detects it. A determinism test compares independently retained outputs, never a file with itself. An access-denial test attempts to read an existing protected artifact. Missing files, stale outputs and comparisons of an artifact with itself establish nothing.

Tests and candidate executions never write into protected evidence directories; their output belongs in a directory the test owns.

`workload_view.prepare()` may return the original canonical input path. Before any mutation experiment, create and verify an independent scratch copy of the input and required resources.

## 12. Agent integration and autonomy

Routine scientific development prioritises authentic observations of the running original EU4 executable. Retained evidence remains available, while static reverse engineering and Ghidra emulation are supplementary.

When native DSH integration is introduced, DSH owns model interaction, continuation, sessions and tool invocation.

The repository supplies scientific operations and minimal integration.

Do not build a parallel agent framework, scheduler, supervisor, goal controller or general orchestration system.

Expose the same Python operations through the CLI and native DSH tool definitions. Do not maintain separate implementations.

Use Git for meaningful checkpoints and recovery.

Preserve the established bounded-session requirement, with a default of two hours when autonomous development is restored.

Preserve cancellation and practical worker cleanup. Do not claim lifecycle guarantees that have not been demonstrated.

Autonomous live acquisition is an intended permanent workbench capability. Live EU4 launch or capture requires an operator-authorized bounded session, but within that session the agent conducts the permitted experiments without requesting individual launch authorization. This policy does not itself authorize starting a session.

Operational contract: provision with `dsh/provision.sh` and start one bounded window with `python3.14 dsh/run.py --workspace <linked-worktree> --validator <clean-checkout> --validator-commit <approved-sha>`. The native tools invoke the existing CLIs; `eu4_replay` is development execution, not qualification. Deadline, checkpoint, cancellation and containment limits are in [dsh/README.md](dsh/README.md).

### Authorization envelope

One recorded operator authorization covers a bounded reconstruction envelope: the approved scientific scope, permitted execution configurations, session deadline and aggregate source budget. Within that envelope the agent selects, investigates, implements, runs permitted experiments, compares observations and records scoped results for individual capabilities without requesting per-capability or per-launch approval.

Explicit operator approval remains required to:

- change trusted infrastructure (validator revision, admission boundaries, process owner, launch or sandbox policy);
- exceed the approved aggregate source budget, or introduce a new maintained execution model or enabling subsystem;
- relax a scientific acceptance criterion or introduce nonzero tolerance;
- extend the authorized session beyond its recorded deadline;
- promote or merge an accepted candidate under the existing integration policy.

Selecting the next load-bearing capability and recording a scoped result are autonomous decisions, not approval events. A candidate declaring its own goal complete is still not a qualification decision.

## 13. Knowledge and documentation

Scientific knowledge is a permanent project asset.

Record verified behavior, ABI findings, original addresses, state and resource semantics, successful and unsuccessful experiments, remaining uncertainties, implementation ownership and qualification scope.

Organize findings by original function, renderer component and scientific concept.

Use one authoritative location per conclusion. Link to it instead of creating parallel descriptions.

Preserve negative findings to prevent repeated failed investigations.

Use concise Markdown, ordinary data files and Git references. Introduce a database or knowledge service only if a concrete requirement establishes that the existing representation is insufficient.

Historical documentation and immutable evidence are not subject to production milestone-naming rules.

Do not modify historical evidence to make its naming or structure conform to the new architecture.

Do not allow documentation growth to become a substitute for scientific progress.

## 14. Execution discipline

Implement the approved functional objective and nothing unrelated.

Use the designated worktree. Do not modify the primary checkout, unrelated branches, original evidence or protected qualification state.

Use the pinned historical revision when extracting existing code.

Run focused tests after implementation, then the relevant dependent tests, then the required full gate.

Do not replace a failed implementation with a weaker test.

Do not modify expected outputs to match the candidate.

Do not treat an unavailable prerequisite as authorization to change the scientific requirement.

If blocked, report the exact missing prerequisite, the affected requirement and the work that remains incomplete. Continue unrelated approved work where possible.

Keep native dependencies explicit and builds reproducible.

Keep generated outputs, temporary files, downloaded dependencies, compiled binaries and private evidence out of the maintained source tree.

### Background isolation for original EU4 execution

Any authorized live EU4 launch must use the established BetterDisplay background-display procedure. Reuse the qualified `EU4 Test` virtual display (1920×1200, HiDPI disabled, 1728×1117 windowed, 27 px margin), preserve the physical display as primary, place the game window entirely on the virtual display, and prevent unexpected foreground activation.

Use the existing host-wide launch lease and owned-process cleanup. Preserve and restore game settings. Retain the display-placement, process-ownership and cleanup observations with the acquisition.

The historical background plan must explicitly enable the focus guard. Injected-library presence and BetterDisplay availability are not evidence of successful isolation; retain actual window-placement and foreground-activation observations.

If BetterDisplay isolation cannot be established or maintained, refuse or terminate the live acquisition. Never fall back to foreground execution, activate EU4, send global input events or move unrelated windows.

Live capture runs inside an operator-authorized bounded session: the operator-bound configuration supplies the pinned executable, approved libraries, display procedure, permitted scope, per-experiment duration, remaining session deadline and admitted output location; the agent supplies scientific selectors. The pinned external procedure is `automation/gfx_display.py` at historical revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`; it is an operator-side dependency (or extracted minimal maintained behaviour), not part of the maintained build.

## 15. Completion requirements

A change is complete only when:

- The intended functionality works.
- Its scientific scope is accurately documented.
- Relevant negative controls succeed.
- Required regression coverage is preserved.
- Unnecessary parallel implementations are absent.
- The source budget is measured and reconciled.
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

Do not claim completion based on a plan, successful compilation, documentation or unverified intent.

The preferred outcome is the implementation that would have been written had all current scientific knowledge been available from the beginning, without the accidental complexity of the historical research process.
