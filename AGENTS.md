# Agent instructions

Binding development and operating principles for this repository. The
permanent functionality contract is [docs/architecture.md](docs/architecture.md);
measurable ownership and the contraction target are
[docs/architecture-budget.md](docs/architecture-budget.md). Current measured
state remains [docs/status.md](docs/status.md). Established renderer findings
are indexed in [docs/renderer/README.md](docs/renderer/README.md).

## Project objective

Faithfully reconstruct the relevant original EU4 behavior, establish
independently qualified OpenGL behavior, migrate the qualified behavior to a
native Metal backend, and optimize measured rendering costs without weakening
correctness.

Original EU4 is the ultimate scientific authority. A reconstructed OpenGL
implementation is authoritative only within an independently qualified scope.
Metal inherits no authority from OpenGL except through explicit qualified
behavior. Production Metal rendering must not depend on GL/Metal
interoperation.

## Functional architecture

- Maintain one canonical owner per permanent capability. Reuse, extend,
  generalize or consolidate that owner before adding a layer.
- Maintain one faithful OpenGL backend and one Metal backend. Offline replay
  and live execution share their state, resource, shader and draw semantics;
  only acquisition, context ownership, synchronization and presentation may be
  adapter-specific.
- Organize maintained code and tests by permanent function, never by milestone,
  refactoring phase, investigation or campaign.
- Keep function-level and rendering-level replay as distinct typed execution
  contracts where semantics require it, but share evidence, comparison and
  qualification primitives.
- DSH owns agent continuation, model interaction, session management and tool
  invocation. The repository supplies scientific tools and minimal
  project-specific integration, not an agent runtime, scheduler, goal
  controller or workflow engine.
- Use existing libraries, platform APIs, compilers, test frameworks and Git.
  Do not build project-specific substitutes without a demonstrated functional
  necessity.

## Historical code policy

Do not introduce milestone-driven module names, class or function names, public
tool names, CLI operations, execution modes, runtime configuration keys, test
frameworks, validation pipelines, build mechanisms, resource abstractions or
generic diagnostic interfaces.

Historical identifiers belong in evidence, provenance, protected case
identities, archived reproduction instructions, Git references and planning or
refactoring records. A historical case identity is data; it must not become an
architectural boundary. The generic replay, capture, comparison or qualification
path must not branch on a milestone identity.

When touching a milestone-shaped implementation, identify its permanent
capability, all implementations of that capability and the canonical owner.
Consolidate, migrate consumers, retire superseded paths and then apply
functional naming. Do not perform a cosmetic rename that hides duplication.
Transitional compatibility adapters require a concrete consumer and a
retirement condition.

## Simplicity and code reuse

Before adding functionality, check whether it can be satisfied by reusing an
existing function, extending it, generalizing it, consolidating implementations,
expressing it as data/configuration, or using an established external tool.
Only then implement a genuinely new primitive.

Do not add speculative abstraction, generalized frameworks for hypothetical
requirements, parallel implementations, new orchestration, event-processing
platforms, custom experiment languages or duplicate intermediate
representations. A small amount of straightforward duplication is preferable to
an unjustified abstraction.

Every nontrivial addition must name the existing capability it reuses, extends
or replaces. Remove superseded implementations and their redundant tests after
verified consumer migration.

## LOC discipline

Target fewer than 30,000 maintained source LOC, including tests, at the current
scientific capability level. This is not an immutable lifetime ceiling;
genuinely useful future scientific work may justify growth after review.

Account separately for:

- Scientific production: reconstructed engine and renderer semantics.
- Enabling infrastructure: tools, capture, replay, comparison, qualification,
  agent integration, profiling and adapters.
- Tests.

Enabling infrastructure should normally have nonpositive net LOC growth.
Significant enabling growth, an increase to an approved target budget, or a
substantial new maintained subsystem requires explicit justification and
operator approval where the budget requires it. Multiple small changes must not
be used to circumvent cumulative growth review. Temporary parallel
implementations require a retirement condition and must not become permanent.

For a substantial enhancement, document concretely:

1. The permanent capability and why it is needed now.
2. The existing functions, modules and mechanisms that could be reused,
   generalized or consolidated.
3. The external libraries and tools considered and why they are insufficient.
4. The simplest credible alternative: fewer layers, existing data structures
   or execution paths, declarative cases, omitted speculative requirements,
   and what would be lost.
5. Added and removed lines, net change, affected budget nodes, the split
   between scientific, enabling and test code, redundant implementations, and
   why the result could not reasonably be more compact.
6. Whether a new subsystem, execution path, representation or compatibility
   obligation is introduced, and how existing functionality becomes redundant.

Generic statements such as "improves maintainability" are not justification.
Use the review thresholds and accounting rules in
[docs/architecture-budget.md](docs/architecture-budget.md).

## Scientific correctness

Never weaken correctness for LOC savings. Preserve:

- Original evidence and executable identity.
- Independent qualification and comparison authority.
- Explicit qualification scope.
- Distinct evidence tiers: static, emulated original, actual original,
  synthetic fixture and candidate execution.
- Exact observations for exact claims.
- Explicit, scoped numerical tolerance only where scientifically justified.
- Honest treatment of missing, lossy, unsupported and incomplete observations.
- Independent promotion of immutable candidate revisions.

A successful execution is not a successful differential test. A successful
differential test is not independent qualification. A matching final image
alone is not complete semantic qualification. Candidate code must not choose
its own mandatory coverage or promote itself.

## Autonomous operation

Routine work is offline reconstruction using retained evidence. Preserve the
architecture's support for future autonomous live capture and live differential
execution. Do not introduce speculative authorization, signing, security or
campaign governance.

Use the bounded native DSH workflow in [dsh/README.md](dsh/README.md). The
default session is two hours. DSH continues after Git checkpoints changed
rounds. Preserve the original deadline on reconnect and stop observable workers
on expiry. Do not claim lifecycle guarantees that have not been demonstrated.

Live EU4 capture requires explicit operator authorization and a concrete
evidence gap. Prefer existing verified evidence. Stop on capture-health failure
or incomplete required observations. Keep launch safety and host/GPU leases.

## Knowledge maintenance

Record relevant established findings, rejected hypotheses, negative results,
implementation ownership, evidence links, qualification scope and remaining
uncertainty in the canonical component or function knowledge. Organize
knowledge by engine function, renderer component and scientific concept, not by
milestone.

Do not rewrite historical evidence or planning records to remove milestone
terminology. Do not duplicate a conclusion across documents; keep one
authoritative source and link it.

## Operating rules

- Read the architecture, current status and renderer knowledge before planning
  substantial work.
- Use `automation.agent_tools` and the registered DSH scientific tools. Extend
  an existing mechanism instead of writing one-off capture, replay or
  acceptance scripts. Set `EU4_EVIDENCE_ROOT` for retained discovery; discovery
  is read-only.
- Use the independent qualifier for retained renderer corrections. Use ordinary
  Git review for documentation changes.
- Preserve evidence, negative outcomes and unique regression coverage when
  retiring code. A pinned Git revision is the recovery mechanism for removed
  historical implementations.
- Do not introduce new runtime infrastructure, CI governance, schemas,
  compatibility layers or architecture-management systems for a documentation
  or refactoring change.

### Verification workflow

Use [test_runner](automation/test_runner.py). It records logs under
`.local/test-runs/` and avoids duplicate running suites.

1. Run focused modules after a change:
   `python3.14 -m automation.test_runner run --profile offline --module <module>`.
2. Run dependent modules after focused checks pass.
3. For a retained implementation, run one full offline gate:
   `python3.14 -m automation.test_runner run --profile offline --label full`.
   Temporary probes and exact rollbacks use focused checks instead.
4. Compare unexpected failures against the same selection in a base worktree
   with `test_runner compare --base <id|record> --candidate <id|record>`.
5. Use `test_runner status --id <id>` for progress and results.

Keep `test_runner.py` fixed during scientific candidate work. Reuse a valid
build after a byte-identical rollback; do not cache test results. Resolve the
diagnostic interpreter with `python3.14 -m automation.python_runtime resolve`
and fix `EU4_DSH_PYTHON` if a native tool reports a mismatch.

## Normative summary

> Develop by permanent functionality, never by historical milestone. Milestone,
> refactoring-phase and campaign identifiers belong in evidence, provenance,
> protected case identities, planning documents and historical reproduction. Do
> not introduce them as maintained implementation boundaries, runtime modes,
> tools or generic tests. Identify the existing functional owner, consolidate
> implementations and retire superseded paths before introducing additional
> layers.
>
> Target fewer than 30,000 maintained source LOC, including tests, at the
> current scientific capability level. Subsequent scientific growth is
> permitted only where genuinely useful functionality warrants it. Significant
> growth requires concrete justification of why existing functions could not be
> reused or generalized, why established libraries or tools were insufficient,
> and why simpler alternatives could not meet the requirements.
>
> Enabling infrastructure should normally have nonpositive net LOC growth.
> Prefer deleting, consolidating or simplifying existing code over adding new
> mechanisms. Do not create generalized frameworks for hypothetical
> requirements. Preserve scientific correctness, qualification independence and
> useful capabilities; do not manipulate formatting, classification or
> repository boundaries to achieve numerical LOC targets.
>
> Maintain one canonical implementation of each permanent capability. Offline
> replay and live execution must share OpenGL and Metal backend semantics.
> Original EU4 remains the ultimate scientific authority, and reconstructed
> OpenGL is authoritative only within independently qualified scopes. DSH owns
> autonomous agent continuation; the repository supplies the necessary
> scientific tools and minimal project-specific integration.

## Navigation

- Permanent architecture: [docs/architecture.md](docs/architecture.md)
- Functional ownership and LOC budget: [docs/architecture-budget.md](docs/architecture-budget.md)
- Current state and qualification: [docs/status.md](docs/status.md)
- Near-term strategy and ordering: [docs/eu4_recommended_strategy.md](docs/eu4_recommended_strategy.md)
- Scientific knowledge: [docs/renderer/README.md](docs/renderer/README.md)
- Scientific tools: [docs/agent-tools.md](docs/agent-tools.md)
- Runtime and bounded sessions: [dsh/README.md](dsh/README.md)
- Evidence retention and recovery: [docs/evidence-retention.md](docs/evidence-retention.md)
- Historical recovery: [docs/dsh-native-goal.md](docs/dsh-native-goal.md)
