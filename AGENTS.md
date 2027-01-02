# EU4 workbench development

Maintain the EU4 macOS harness, scientific tooling and safeguards. Stay within the requested task. Read the [source budget](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) and §4 before source changes, verify under §6 and report under §8.

Follow the [architecture](docs/architecture.md), [evidence rules](docs/evidence.md) and [operating guide](docs/operation.md). Inner-loop agents receive only their [brief](agent/inner.md) and one assignment.

## 1. Mission and authority

Enable fully autonomous migration of authentic EU4 to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing complexity. Scientific tooling serves this objective.

- Authentic original observations (O) are primary. Static analysis and emulation inform hypotheses. Reconstructed OpenGL (G) has authority only within demonstrated, independently qualified scope. Exclusive Metal (M) must reproduce applicable O and G behavior. Synthetic fixtures protect invariants.
- M never relies on original GL rendering, fallback or interoperability. Production Metal starts, renders and shuts down without operational GL. Temporary GL linkage, interception, observation and traps are allowed during migration.
- Every replacement follows [O → G → M](docs/architecture.md#reconstruction-methodology): evaluate authentic O/G before implementing or reusing M, and resolve O/G divergences before attributing them to Metal. Earlier experimental M needs a documented question unsuited to that order and is marked experimental.
- Execution reach is not correctness. Correctness needs admitted observations and applicable qualification.

## 2. Design rules

Choose the smallest maintainable solution. Before substantial work verify the need and consider existing coverage, extension, consolidation, standard tools, ordinary data and simpler alternatives. Prefer direct functions and concrete data.

- **Two loops.** The outer loop is a deterministic program that owns builds, live launches, comparison, retries, commits and stopping. An offline agent works in the inner loop, where judgment is required, on one recorded scenario: it implements a missing function or corrects an existing one. It never launches EU4 and neither sees nor changes a scene. Do not add agent tooling for a step a program can decide.
- **Functions and harness.** Every G and M function is the best version so far, judged against the original on each run. The loop commits each passing correction to the checked-out branch, one commit each, and never pushes. The offline agent changes only the editable functions; everything else is harness.
- **External agents.** Agents outside the loops build the architecture and harness, and evaluate and tune the setup and the offline agent. They do not write G or M function bodies.
- **Where knowledge goes.** Shared mechanics (patching, call sequencing, identity tracking, observation transport, structural verification) know nothing about EU4 or a graphics API. Addresses, instruction prefixes and ABI belong in the build-specific site binding, layouts and recovered rules in the engine sources, per-function comparison in its adapter, API calls in the backend. Adapters depend on mechanics, never the reverse.
- **Extension test.** A new scene changes configuration only. A new function with a known ABI changes its binding, adapter, body and one control. If it needs changes elsewhere, fix the boundary first.
- **One fact, one place.** Generate other forms of a declaration instead of retyping or reparsing it. Validate once, at the trust boundary.
- **Abstract on the second real use.** No interface with a single implementation and no code for a later phase.
- **No debt.** Before completion remove dead code, unused parameters, obsolete interfaces, duplicate execution or validation and redundant computation, and correct contradictory documentation. Replace obsolete internal contracts together with their consumers. Keep compatibility only for a named consumer with a retirement condition. Refuse unsupported behavior precisely; never present a workaround as established or keep a debt registry.
- Organize names, schemas, directories and tests by permanent functionality. Never dispatch by case, caller RVA, scene, experiment, milestone or expected image. No tests or test probes inside production files.

## 3. Architecture

One [owner](docs/architecture.md#owners) per responsibility: reconstruction, acquisition, replay, comparison, qualification and knowledge.

- Retain compatible CPU work, objects, state, allocation, lifetimes and render orchestration. Reconstruct only what replacement, observation or integration requires. Compare retention, partial and coherent replacement over the whole lifetime and record the deciding evidence. Reject parallel graphics stacks, general GL emulation and wholesale rewrites.
- One GL backend owns faithful GL. One Metal backend owns GPU storage and lifetime, shader translation from live stages, pipelines, submission, synchronization and passes. Serialization, evidence layout, comparison and qualification stay out of backends.
- Live and offline paths share each backend's rendering implementation and one canonical workload. Updates preserve identity, causal order and values consumed by pending GPU work. Never substitute captured data for candidate results within claimed scope.
- Use Apple APIs, Ghidra, LLDB, standard Python and numerical libraries, native build and test tools and Git. Do not build workflow engines, campaign planners, registries, databases, experiment languages, configuration frameworks or agent runtimes. Extract only justified semantics from the pinned historical repository and never depend on that checkout.

## 4. Budget and approval

The [harness allowance](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) binds cumulatively across sessions and PRs. Justify net enabling and test growth and report both roles and the total [census](docs/budget.md#reproducing-the-census). Candidate edits cannot grant capacity. Migration growth is informational and never affects harness capacity or gates migration.

**Estimates are stops.** At 1.5 times an approved estimate, stop and get a decision before continuing.

**Prior operator approval** is required for:

- a new maintained enabling subsystem, substantial runtime dependency or changed execution model;
- exceeding the harness allowance or temporary overlap;
- changes to host safeguards, process ownership, launch or sandbox policy, admission or operational authority, provenance, evidence write controls, acquisition or observation boundaries, qualification, validator identity, verdict meaning, exactness or tolerance, including any material weakening of a claim;
- running inner-loop agents beyond an authorized run, pushing or merging the loop's corrections, or work outside the authorized mission.

Request it with the [approval fields](docs/budget.md#growth-approval-request-fields). Approval covers only the stated scope; never split work to evade it. Continue independent authorized work while waiting. Native `glslang` and `SPIRV-Cross` linkage with runtime `flip_v_mask` is already approved.

## 5. Correctness and qualification

- Keep static, emulated, original, synthetic, candidate and diagnostic evidence distinct, with scope, reference, identities, environment, ordering and limits. Bind claims to observed artifacts and revisions. After consequential edits reacquire affected evidence before crediting the final build.
- Implement the full admitted contract or return a precise unsupported result. Never invent defaults or substitute candidate output for missing originals.
- Compare corresponding frames exactly and also effects, state, resource contents, submissions and order. Incomparable is never exact. Never hide a discrepancy or weaken a check to pass; nonzero tolerance needs scope, justification and approval.
- [Qualification](docs/architecture.md#qualification) runs from an approved clean validator revision in a separate checkout, which owns cases, inputs, references, build, observations, rules and verdict. It never trusts candidate validation code, cases or recipes. Candidate execution receives admitted inputs and bounded output, never protected expectations. Keep negative controls for omitted draws, wrong inputs, incorrect reconstruction and corrupt evidence. Missing mandatory evidence prevents aggregate success.

## 6. Testing

Each test checks a real, existing risk; aim for the fewest sensible tests. Extend existing tests, fixtures and hosts first and justify net growth. Apply the [verification matrix](docs/assessment/component-audit-and-consolidation.md#proportionate-verification).

- Negative cases must be reached and detected. Missing, stale or self-compared data prove nothing. Distinguish build failure, unsupported platform, skip, missing evidence and success. Mocked GPU execution cannot establish native correctness.
- Retire obsolete obligations freely; retire a redundant regression only after naming the surviving control.
- Tests and candidates write only to owned output directories. `workload_view.prepare()` may return the original path, so copy input and resources before mutation.
- [Build both architectures](README.md#build) before native controls or the full suite.

## 7. Live execution

The outer loop launches EU4. External agents may also launch it, for harness work and evaluation; the offline agent never does. Launches need no approval, authorization or quota and may be repeated after a failure. Live acquisition uses [tools/live_session.py](tools/live_session.py) and the [isolation requirements](docs/operation.md#background-isolation), which protect the operator's machine.

- Never bypass isolation: refuse or terminate on failure, never activate EU4, send global input or move unrelated windows. Every launch uses a private user directory; leave the operator's files alone and clean up only owned processes.
- Never launch EU4 around the live tools. After an isolation failure or a change to the operator's files, stop, report it and do not launch again until the machine is restored.
- Continue through scientific disagreements.
- Candidate code cannot change trusted launch or acceptance. Only the validator issues verdicts.

## 8. Execution, documentation and completion

Use the designated worktree and check branch, revision and pending changes before resuming. Protect other branches, the primary checkout, originals and qualification. Keep generated output, binaries and private evidence out of source. Read before editing, check actual diffs and preserve shell failures.

Record addresses, ABI, effects, decisions, failures and uncertainties once, in the relevant dossier. Keep [orientation](docs/status.md#migration-orientation) concise and revision-separated.

Never weaken requirements to fit a candidate. Escalate decisions, missing prerequisites and budget exceptions with the blocker and unfinished work. Complete only working changes with applicable checks and negative controls passed and in-scope debt resolved; a plan, compilation or synthetic pass alone is insufficient. Report what was established, reused, rewritten or removed, checks actually run, failures, skips, deviations, LOC by responsibility and decisions requiring approval.
