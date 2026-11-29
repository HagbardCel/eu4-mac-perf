# Current technical strategy

This document records the near-term scientific and engineering order of work.
It is not the permanent architecture. The binding capability contract and
execution architecture are in [architecture.md](architecture.md); measurable
functional ownership and the 30,000 LOC contraction target are in
[architecture-budget.md](architecture-budget.md); current demonstrated state is
in [status.md](status.md). Where this document and the architecture differ, the
architecture governs.

## Scientific authority

Original EU4 is the ultimate authority. Pin the executable and environment,
retain original observations and record how they were captured. Reconstructed
OpenGL is a reference only within an independently qualified scope. Faithful
Metal is judged against original evidence or qualified OpenGL behavior within
that scope, never against an unqualified assumption. Static, emulated-original,
actual-original, synthetic and candidate executions remain distinct evidence
tiers. [Scientific charter](renderer-reconstruction-and-differential-validation.md)

## Current order of work

1. **Complete the contraction.** R5a, R5b and R5d are merged. R5c1, R5c2 and R5e are
   only partially complete: canonical case/workload representation, shared
   replay execution, comparison consolidation, protected replay build
   improvements, historical lifecycle/acceptance retirement and compatibility
   removal remain. The budget proposes transferring that residual scope into the
   contraction owners, subject to operator review; it is not a claim that R5 is
   complete. If that transfer is approved, the remaining refactoring phases are
   the R6 operating-model proof and R7 final removal/integration; otherwise R5c1, R5c2
   and R5e remain open. [R5 reconciliation and targets](architecture-budget.md#2-r5-programme-reconciliation)
2. **Establish the autonomous operating model.** Prove bounded native DSH
   sessions, Git recovery, retained-evidence reuse and independent qualification
   on real reconstruction work. Do not build a second scheduler or workflow
   engine. [Native runtime](../dsh/README.md)
3. **Faithful OpenGL.** Extend independently qualified scopes and converge
   offline and future live OpenGL execution on one backend. OpenGL live
   replacement is a permanent target, but it is not implemented today.
4. **Faithful Metal.** Preserve the independently qualified case-bound scopes,
   consolidate duplicated replay and state paths, and reproduce qualified
   behavior through the shared Metal backend.
5. **Metal optimization.** Measure against a qualified faithful implementation
   and a reproducible workload. Do not claim an optimization from a successful
   build, a matching image or an uncontrolled timing comparison.
6. **Functional consolidation.** Retire historical campaign, capture, replay
   and qualification layers as their capabilities move to canonical owners.
   Preserve evidence, negative findings and unique regression coverage.

## Production and ownership

The production target is native Metal behind the Clausewitz/Gfx seam, with no
OpenGL/Metal interoperation in the production rendering path. The engine's Gfx
abstraction is the migration seam. ABI integration, engine semantics, backend
execution, capture, replay, comparison and qualification have separate
functional owners. [Architecture](architecture.md#6-unified-execution-architecture)

Maintain one canonical implementation of each capability. Historical
identifiers belong in evidence, case identities and reproduction instructions,
not in maintained execution boundaries. New enabling infrastructure should not
increase net LOC without explicit justification. [Agent principles](../AGENTS.md)

## Qualification and evidence

Independent qualification selects mandatory cases from protected policy,
executes an immutable candidate revision, verifies the applicable reference
evidence and publishes a scoped decision. Candidate success, evidence
verification and qualification are distinct. Missing, lossy or unsupported
observations remain explicit. [Qualification operations](agent-tools.md#eu4_qualify)

Prefer retained sealed evidence for routine work. Live EU4 capture requires
explicit operator authorization and a concrete evidence gap. Preserve original
and derived evidence identities and keep unique negative results.
[Evidence retention](evidence-retention.md)

## Historical record

The earlier domain-by-domain roadmap, its performance hypotheses and the
exploratory GL/Metal interoperation rationale remain in the
[previous strategy revision](https://github.com/HagbardCel/eu4-mac-perf/blob/5ecde67cefb36aeb517bc7ddba92987ee95b9cf0/docs/eu4_recommended_strategy.md)
and the [refactoring plan](../plans/repository-refactor/approved-plan.md). They
are historical planning records, not current architecture.
