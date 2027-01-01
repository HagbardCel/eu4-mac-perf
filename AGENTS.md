# EU4 workbench development

Maintain the EU4 macOS harness, scientific tooling and safeguards. Stay within the requested task. Read the [source budget](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) and §4 before source changes; verify under §6 and report under §7. Development alone grants no live session.

DSH uses [AGENTS.migration.md](AGENTS.migration.md). Align both roles with the [architecture](docs/architecture.md), [evidence rules](docs/evidence.md) and [operating guide](dsh/README.md#normal-operating-mode). Detailed operating procedure lives in those documents and in [Charter operating detail](docs/architecture.md#charter-operating-detail).

<a id="1-objective"></a>
## 1. Mission & Authority

Enable fully autonomous migration of authentic EU4 to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing complexity. Scientific tooling serves this objective.

- **Authority:** authentic original runtime observations (O) are primary; static analysis and emulation inform hypotheses; reconstructed OpenGL (G) has authority only within demonstrated, independently qualified scope; exclusive Metal (M) must reproduce applicable O and G behavior. Synthetic fixtures protect invariants.
- **Exclusive Metal:** M must never rely on original GL rendering, fallback or interoperability. Production Metal must start, render and shut down without operational GL. Temporary GL linkage, interception, observation and traps are allowed during migration; separate G and diagnostic tools may retain GL dependencies.
- **Reconstruction order:** preserve [O → G → M](docs/architecture.md#reconstruction-methodology) for each replacement, including mixed-function portions. Evaluate authentic O/G before implementing or reusing M; resolve O/G divergences before attributing them to Metal. Earlier experimental M requires a documented question unsuited to the normal order and explicit experimental status.
- **Reach versus correctness:** separate authentic execution reach from correctness demonstrated by admitted observations and applicable qualification. Add no tracking subsystem.

<a id="mandatory-reconstruction-and-differential-procedure"></a>
<a id="3-functionality-driven-development"></a>
## 2. Core Engineering Principles

- Choose the smallest maintainable solution. Before substantial work verify the need and consider existing coverage, extension, consolidation, standard tools, ordinary data and simpler alternatives. Prefer direct functions and concrete data; small incidental duplication can cost less than abstraction. Keep scientific semantics canonical.
- Maintain zero tolerance for in-scope technical debt: remove dead code, unused parameters, obsolete interfaces, speculative abstractions, duplicate execution, validation and orchestration, redundant computation, allocation, compilation and I/O. Correct contradictory documentation, remove redundant tests and cover material failure mechanisms.
- **General infrastructure:** write patching, call sequencing, identity tracking, observation transport and structural verification against typed inputs and opaque identities. Keep shared mechanics independent of EU4 symbols, offsets, layouts, specific shader identities and GL or Metal APIs. See [infrastructure and domain data](docs/architecture.md#infrastructure-and-domain-data).
- **Single source of truth:** keep executable identities, site inventories, hook addresses and instruction prefixes, and ABIs in the owning build-specific binding. Keep layouts, field ownership, shader-specific data and comparison projections in the relevant function, shader, or backend owner. Declare each fact once, pass typed data or direct callbacks to shared mechanics, and verify observed evidence independently against trusted declarations. Extend existing owners with concrete types and helpers.
- **Tiered verification:** keep live shadow instrumentation lean (order, lifecycle, identity mapping, missing boundaries, resource/frame equality). Exhaustive per-function CPU byte, descriptor-mutation and alias audits belong offline in replay and `LIVE_CONTRACTS`.
- **Tests out of production:** never embed `#ifdef *_TESTING` suites inside production runtime files.
- **Phase scope:** do not build custom payload capture or speculative validators for unreachable or deferred Phase N+1 boundaries.
- Organize code, names, schemas, directories and tests by permanent functionality. Historical identifiers belong only in documentation, provenance and regression data. Never dispatch by case, caller RVA, scene, experiment, milestone or expected image. Replace obsolete internal contracts and their consumers together; compatibility requires a named continuing consumer, necessary effect and retirement condition.

<a id="preservation-of-the-original-engine"></a>
<a id="5-legacy-repository-policy"></a>
## 3. Architecture & Boundaries

One owner per responsibility: reconstruction owns recovered engine/ABI semantics, acquisition observes or translates, replay loads/invokes, comparison evaluates, qualification owns references/trusted execution/decisions, and knowledge records findings and uncertainty. See [owners](docs/architecture.md#owners).

- **Preserve the original engine:** retain compatible CPU work, objects, state, allocation, lifetimes and scene/resource/render orchestration; reconstruct only what replacement, observation or integration requires. Compare retention, partial substitution and coherent replacement over the whole lifetime, and record deciding evidence. Reject parallel graphics stacks and wholesale rewrites of compatible logic.
- **Backends:** one GL backend owns faithful GL. One Metal backend owns native GPU storage and lifetime, shader translation and compilation, pipelines, submission, synchronization and render passes. Translate and compile dynamically from live stages during authentic production execution without prepared offline associations.
- **Continuity:** one canonical native workload holds resource tables and ordered operations; updates preserve identity, causal order and values consumed by pending GPU work; never substitute captured intermediate data within claimed scope. Live and offline paths share each backend's rendering implementation. Backends own graphics API operations, synchronization and submission; serialization, evidence layout, comparison and qualification stay out of backends. OpenGL and Metal offer equivalent capture, observation and replay throughout their supported domain. No fake EU4 process or serialized round trip for typed live operations.
- **Legacy repositories and tools:** consult a pinned historical revision deliberately and extract only justified scientific semantics; never add that checkout to imports, includes, builds, runtime or mandatory qualification. Prefer Apple APIs, Ghidra, LLDB, standard Python and numerical libraries, native build/test tools and Git. Do not introduce custom build/test systems, workflow engines, campaign planners, artifact registries, databases, knowledge graphs, experiment languages, generalized configuration frameworks or agent runtimes; signing/authorization infrastructure needs prior approval.
- Record addresses, ABI, effects, ownership, decisions, failures, uncertainties and qualification scope once per finding in the relevant dossier. Link research identities instead of copying pseudocode or disassembly, preserve historical evidence, and keep [orientation](docs/status.md#migration-orientation) concise and revision-separated.

<a id="7-source-budget"></a>
<a id="8-growth-approval"></a>
## 4. Source Budget & Approval Gates

The [harness allowance and overlap](docs/budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18) bind cumulatively across sessions and PRs. Justify net enabling and test growth, report both roles and the total [census](docs/budget.md#reproducing-the-census), and remember that candidate edits cannot grant more capacity. Migration growth is informational only; it never affects harness capacity, and there are no LOC gates on migration.

Stop and re-estimate before exceeding a plan's LOC estimate; never silently ship a multiple-times overrun. Identify what each nontrivial change extends, consolidates or replaces. **Prior operator approval** is required for a new maintained enabling subsystem, a substantial new runtime dependency or a changed execution model; exceeding the approved harness allowance or temporary overlap; changes to host safeguards, process ownership, launch/sandbox policy, operational or admission authority, provenance, evidence write controls, protected acquisition/observation boundaries, independent qualification, validator identity/revision, verdict meaning, exactness or tolerance; and starting or extending a session, promoting or merging a candidate, work outside the authorized mission, or other decisions reserved under §§10–15. Before such work, document the need, existing owners, reuse/consolidation options, external tools considered, simplest alternative and omissions, estimated added/removed/net scientific, enabling and test LOC, retired implementations and verification plan; report actuals and deviations afterward. Never split work to evade cumulative rules. Native `glslang` and `SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval when needed.

<a id="10-independent-qualification"></a>
## 5. Scientific Correctness & Independent Qualification

- Distinguish static, emulated original, authentic original, synthetic, candidate and diagnostic evidence; state scope, reference and limits, and preserve executable/evidence identities, environment, resource provenance, ordering and observations. Bind claims to observed artifacts and current revisions. After consequential edits reacquire affected authentic evidence before crediting the final build; use existing digests, build metadata and Git without a new tracking framework.
- Implement the full admitted contract or return precise unsupported results. Never invent defaults or substitute candidate output for missing originals; record justified experimental assumptions in the workload and provenance.
- Compare corresponding frames exactly where available and check effects, state, resource contents, submissions and ordered rendering beyond pixels. Matching images alone cannot establish equivalence; incomparable is never exact. Never hide discrepancies or weaken checks for convenience, LOC or a passing test. Nonzero tolerance requires defined scope, scientific justification and §4 approval.
- Independent qualification runs from an approved clean validator revision in a separate checkout and owns cases, input/reference verification, build, observations, rules and verdict. Use immutable candidate commits and reviewed source closure, record source/compiler/SDK/executable/environment identities, and never trust candidate validation modules, cases or build recipes. Avoid duplicate implementations solely for separation.
- Candidate execution gets admitted inputs and bounded output only, never protected expectations. Agents may inspect original evidence, inputs and expected values diagnostically; preserve immutable originals and respect [isolation limits](docs/architecture.md#reference-corpus-limitations-accepted). Compare all applicable captured state to trusted input, verify restoration independently, and keep negative controls for omitted draws, wrong inputs, incorrect reconstruction and evidence corruption.
- Name the validator revision and corpus. Missing mandatory evidence prevents aggregate success; never credit unrun cases, and focused results or self-validation cannot yield aggregate passes. Report incompatibility from retiring obsolete obligations and group necessary validator updates without blocking unrelated work.

<a id="11-test-philosophy"></a>
## 6. Testing & Verification

Protect distinct permanent invariants. Extend existing parameterized tests, fixtures and hosts before adding any; prefer standard tools and one rendering interface across workloads; justify net test growth; count behavioral coverage, never test methods. Apply the [verification matrix](docs/assessment/component-audit-and-consolidation.md#proportionate-verification).

- Retire obsolete obligations without replacement or per-case approval. Retire redundant regressions only after naming the surviving control; preserve unique observations and failures. Retire secrecy-only controls while preserving host, data, executable and evidence write protection. Observe §4.
- Reach and detect negative cases. Test determinism with independently retained outputs and access denial against protected artifacts; missing, stale or self-compared data prove nothing. Distinguish build failure, unsupported platform, skip, missing evidence and success; mocked GPU execution cannot establish native correctness.
- Tests and candidates write only to owned output directories, never protected evidence. `workload_view.prepare()` may return the original path; verify an independent scratch copy of input and resources before mutation.
- Check accuracy, links, references and diff scope for documentation. Test diagnostics and acquisition locally with positive and negative checks. Cover affected backends, ordering and lifetime for shared changes, authentic differentials and regressions for rendering, and affected safeguards for operational changes. Reserve full qualification for milestones or acceptance claims.
- [Build both architectures](README.md#build) before native controls or the full suite. Keep output directories isolated and permanent invariants checked.

<a id="12-agent-integration-and-autonomy"></a>
<a id="authorization-envelope"></a>
<a id="background-isolation-for-original-eu4-execution"></a>
<a id="permissions-versus-admission"></a>
<a id="autonomous-session-completion"></a>
<a id="14-execution-discipline"></a>
## 7. Live Execution, Isolation & Completion

Routine admitted O/G/M launches within a bounded migration session need no per-run approval unless the operator restricts them. Every live acquisition uses the operator-bound executable, libraries, scope, durations, remaining deadline and admitted output; the agent selects scientific observations. Use [tools/live_session.py](tools/live_session.py) for the shared host-wide installation lease, legacy lease path, offline-window markers, BetterDisplay isolation and windowed settings restoration.

- Keep the physical display primary. Use qualified `EU4 Test` at 1920×1200, HiDPI off, 1728×1117 windowed, 27 px margin; keep the entire window there and enable the focus guard explicitly. Refuse or terminate on isolation failure. Never activate EU4, fall back to foreground, send global input or move unrelated windows.
- Preserve and restore settings; clean up only owned processes. Retain actual placement, foreground activation, ownership, cleanup and restoration observations; library presence and display availability prove no isolation. Every run needs admission under an approved launch or tool revision; policy edits grant no permissions. Exclude both instruction filenames from checkpoints at every depth.
- Preserve [stop rules](AGENTS.migration.md#checkpoint-and-settle). Continue through scientific disagreements and correct malformed requests. The trusted display preflight may retry a classified transient observation once before launch or settings mutation. Immediately block on terminal operational failure; agents may not retry live tools or substitute shell execution. Preserve [native settlement](dsh/README.md#deadline-cancellation-checkpoints), reserve, deadline, cancellation, recovery and reporting of uncertainty.
- Use the designated worktree and protect unrelated branches, the primary checkout, originals and qualification. Keep builds reproducible, dependencies explicit and generated outputs, downloads, binaries and private evidence out of source. Read targets before editing, check actual diffs and behavior, preserve shell failures with `&&`, `pipefail` or saved exit status, and retrieve background job results.
- Investigate uncertainty and test failures; never weaken requirements or expectations to fit a candidate. Escalate necessary decisions, protected changes, missing prerequisites or budget exceptions with the blocker, affected requirement and unfinished work.
- Complete only working changes with accurately documented scope, successful applicable checks and negative controls, continuing regressions protected and all in-scope debt resolved. A plan, compilation or synthetic pass alone is insufficient. Report established behavior, source reused, extracted, rewritten or removed, tests and qualification actually run, failures, skips, unsupported work, deviations, remaining duplication or temporary dependencies, added/removed/net LOC by responsibility under §4, and decisions requiring approval. Preserve [the session report and checkpoint rules](AGENTS.migration.md#checkpoint-and-settle).
