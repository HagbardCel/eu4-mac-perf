# Agent instructions

Binding principles. The permanent capability contract is
[docs/architecture.md](docs/architecture.md); ownership, census and LOC budget
are [docs/architecture-budget.md](docs/architecture-budget.md); measured state
is [docs/status.md](docs/status.md); findings are indexed in
[docs/renderer/README.md](docs/renderer/README.md).

## Project objective

Faithfully reconstruct the relevant original EU4 behavior, establish
independently qualified OpenGL behavior, migrate qualified behavior to native
Metal, and optimize measured rendering costs without weakening correctness.
Original EU4 is the ultimate scientific authority. Reconstructed OpenGL is
authoritative only within an independently qualified scope. Metal inherits no
authority except through explicitly qualified behavior. Production Metal must
not depend on OpenGL/Metal interoperation.

## Functional architecture

- Maintain one canonical owner per permanent capability. Reuse, extend,
  generalize or consolidate that owner before adding a layer.
- Organize maintained code and tests by permanent function, never by milestone,
  refactoring phase, investigation or campaign.
- Target one faithful OpenGL backend and one Metal backend, shared by offline
  replay and live execution. Acquisition, context ownership, synchronization
  and presentation may remain adapter-specific.
- Function-level and rendering-level replay may use distinct typed contracts,
  but share evidence, comparison and qualification primitives.
- DSH owns agent continuation, model interaction, sessions and tool invocation.
  The repository supplies scientific tools and minimal integration, not an
  agent runtime, scheduler, goal controller or workflow engine.
- Use existing libraries, platform APIs, compilers, test frameworks and Git.
  Do not build project-specific substitutes without demonstrated necessity.

## Historical code policy

Do not introduce milestone-driven module, class, function, tool, CLI, execution
mode, runtime-schema, receipt-format, output-directory-convention, environment-
variable, internal-dispatch, configuration-key, test-framework,
validation-pipeline, build-mechanism, resource-abstraction or
diagnostic-interface names. Historical identifiers
belong in evidence, provenance, protected case identities, archived
reproduction instructions, Git references and planning records. A historical
case identity is data; it must not become an execution boundary. Generic
capture, replay, comparison and qualification paths must not branch on
milestone identity. When touching a milestone-shaped implementation, identify its permanent
capability, all implementations and the canonical owner. Consolidate, migrate
consumers, retire superseded paths, then rename. Do not perform a cosmetic
rename that hides duplication. Compatibility adapters require a concrete
consumer and a retirement condition.

## Simplicity and code reuse

Before adding functionality, reuse an existing function, extend it, generalize
it, consolidate implementations, express the requirement as data or
configuration, or use an established external tool. Only then implement a new
primitive. Do not add speculative abstraction, generalized frameworks, parallel
implementations, new orchestration, event-processing platforms, custom
experiment languages or duplicate representations. Straightforward small
duplication is preferable to unjustified abstraction. Every nontrivial addition names the existing capability it reuses, extends or
replaces. Remove superseded implementations and redundant tests after verified
consumer migration.

## Test consolidation

Tests protect permanent behavioral invariants, not historical implementations,
PRs, milestones or individual code changes. Maintain the smallest test
implementation that establishes the required scientific and operational
contracts.

Before adding or substantially extending tests, inspect the existing tests in
the affected functional domain. Identify which tests already cover the
behavior, which can be extended or parameterized, which duplicate fixtures or
assertions, and which become redundant after the change. Prefer consolidating
existing coverage over adding another test implementation.

When functionality is consolidated, migrate unique regression requirements to
the surviving functional test owner and remove superseded implementation-specific
tests and fixtures in the same PR. Reuse existing reference data, canonical
configuration, native builds, test utilities and standard framework capabilities.
Do not create a separate fixture, harness or acceptance mechanism where an
existing one suffices.

Test contraction must be aggressive but behavior-preserving. Preserve distinct
scientific observations, evidence tiers, negative controls, execution modes and
failure conditions. Do not retain duplicate tests merely because they were
historically important, and do not remove unique coverage merely to reduce LOC.
The number of test methods is not a measure of coverage or maintainability.

Any net test LOC growth requires concrete justification against existing
coverage and identified consolidation opportunities. Overall repository
savings do not excuse unnecessary growth of a functional test domain.

## LOC discipline

Target fewer than 30,000 maintained source LOC, including tests, at the current
scientific capability level. It is not an immutable lifetime ceiling; genuinely
useful scientific growth may justify an approved increase.

Account separately for scientific production (reconstructed engine and renderer
semantics), enabling infrastructure (capture, replay, RE, qualification, agent
integration, profiling, adapters) and tests. Functional domain and growth-policy
responsibility are separate dimensions; do not classify renderer machinery as
scientific merely because of directory placement.

Any net enabling-infrastructure growth requires explicit justification and
review. Significant enabling growth, a substantial new maintained subsystem or
an increase to an approved architectural budget requires prior operator
approval. Overall repository savings do not excuse unjustified growth in an
individual enabling subsystem. Multiple small changes must not circumvent
cumulative review. Temporary parallel implementations need a retirement
condition.

For a significant enhancement, record before implementation begins:

1. The capability, why it is needed now, and existing functions, modules or
   mechanisms that could be reused, extended, generalized or consolidated.
2. External libraries and tools considered and why they are insufficient.
3. The simplest credible alternative: fewer layers, existing data structures or
   execution paths, declarative cases, omitted speculative requirements, and
   what would be lost.
4. Added/removed lines, net change, affected budget nodes, scientific/
   enabling/test split, redundant implementations removed, and why it could not
   be more compact. For affected tests, identify the existing behavioral
   coverage, the specific tests or fixtures to extend, consolidate or remove,
   the unique invariants to preserve, and why any remaining new test LOC is
   necessary.
5. New subsystems, execution paths, representations or compatibility
   obligations, and how existing functionality becomes redundant.

The final PR reports estimated and actual impact, alternatives considered, why
the solution was selected, consolidated/removed functionality, and deviations
from the estimate. For test changes, report added and removed test LOC
separately, the existing tests or fixtures consolidated or retired, the
surviving owner of their unique behavioral invariants, and the justification
for any net test growth. Post-hoc generic justification is not design analysis.
Review thresholds in the budget are proposed defaults and do not weaken
stricter approval rules.

## Scientific correctness

Never weaken correctness for LOC savings. Preserve original evidence and
executable identity, independent qualification and comparison authority,
explicit qualification scope, distinct evidence tiers, exact observations for
exact claims, scoped tolerance, honest missing observations and independent
promotion. A successful execution is not a differential test; a successful
differential test is not independent qualification; a matching final image
alone is not complete semantic qualification. Candidates cannot choose
mandatory coverage or promote themselves. Qualification invariants, including environment and command verification,
evidence-tier separation, shared-address-space limits, historical receipt
verification and applicability checks, are defined in the
[architecture](docs/architecture.md#57-independent-qualification).

## Autonomous operation and knowledge

Routine work is offline reconstruction using retained evidence. Preserve
support for future autonomous live capture and live differential execution. Do
not introduce speculative authorization, signing, security or campaign
governance.

Use the bounded native DSH workflow in [dsh/README.md](dsh/README.md). The
default session is two hours. DSH continues after Git checkpoints changed
rounds. Preserve the original deadline on reconnect and stop observable workers
on expiry. Do not claim lifecycle guarantees not demonstrated. Live EU4 capture
requires explicit operator authorization and a concrete evidence gap; prefer
verified retained evidence and stop on capture-health failure. Record established findings, rejected hypotheses, negative results,
implementation ownership, evidence links, qualification scope and remaining
uncertainty in the canonical component or function knowledge. Organize by
engine function, renderer component and scientific concept, not milestone. Keep
one authoritative source per conclusion and link it. Do not rewrite historical
evidence or planning records to remove milestone terminology.

## Verification

Use [test_runner](automation/test_runner.py). Run focused modules after a
change, dependent modules after focused success, then one full offline gate for
a retained implementation:

```sh
python3.14 -m automation.test_runner run --profile offline --module <module>
python3.14 -m automation.test_runner run --profile offline --label full
```

Compare unexpected failures with `test_runner compare` against the same
selection in a base worktree. Keep `test_runner.py` fixed during candidate
work; reuse valid builds only after a byte-identical rollback; do not cache test
results. Resolve the interpreter with
`python3.14 -m automation.python_runtime resolve`.

Use `automation.agent_tools` and registered DSH tools. Set
`EU4_EVIDENCE_ROOT` for read-only discovery. Use the independent qualifier for
retained renderer corrections. Preserve evidence, negative outcomes and unique
regression coverage when retiring code. Do not introduce runtime
infrastructure, CI governance, schemas, compatibility layers or
architecture-management systems for a documentation or refactoring change.
## Navigation

- [Permanent architecture](docs/architecture.md)
- [Functional ownership and LOC budget](docs/architecture-budget.md)
- [Current state and qualification](docs/status.md)
- [Near-term strategy](docs/eu4_recommended_strategy.md)
- [Scientific knowledge](docs/renderer/README.md)
- [Scientific tools](docs/agent-tools.md)
- [Runtime and bounded sessions](dsh/README.md)
- [Evidence retention](docs/evidence-retention.md)
