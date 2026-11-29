# R0 disposition and PR sequence

[Audit and acceptance](r0-audit.md) · [Evidence and migration](r0-evidence.md) · [Measurements](r0-measurements.md)

The 42 families below account for all **2,388 tracked paths, 395,033 authored physical lines, and 100,115,100 logical bytes** at the pinned tree. The selectors at the end assign each path to one family. This replaces the previous fallback of 1,331 held paths. A hold now applies to a named dependency, authority or recovery condition. Historical software can leave the active tree once a pinned Git checkout and the required evidence reproduce its result.

Pure moves count as zero. Family estimates are opportunity ranges and can overlap. Text estimates use about 40 bytes per line. Rows without a quantified opportunity carry zero credited savings. The PR budget counts assigned removals once. **Conditional** savings require proof of consumer migration or evidence recovery.

## Subsystem dispositions

| Family | Files / LOC / bytes | Disposition and surviving owner | Current consumers and duties | Retirement gate and opportunity |
| --- | ---: | --- | --- | --- |
| `a-native` | 4 / 1,713 / 65,771 | Keep compiler and interpreter primitives | Replay dependency closure, tools bridge interpreter resolution, native fixture compilers and shader cache tests. Shared execution/diagnostics in native_build, exact replay stamp in replay_host_dependencies. | R5 consolidate direct wrappers. 0.15–0.35k LOC (~6–14 KiB) after skip, timeout and build-failure parity. |
| `a-authority` | 7 / 5,517 / 238,104 | Keep GL authority and scoped diagnostics | The signed selected-draw executor, receipt verifier and CPU copy diagnostic serve different scopes. GL authority pins native binary, driver, verifier and signer. | R2 move executor only after the deterministic digest and full affected comparator suite agree. 0 credited. |
| `a-replay` | 25 / 27,582 / 1,201,959 | Consolidate replay, case and qualification paths | Agent tools, M5 seeded comparer, M6 replay/presentation, M7 continuous and trusted prefix, native host and receipts. Keep state/package/checker semantics at their owners. | R2–R3 remove duplicate I/O and adapters only after original envelopes and scopes match. 0.6–1.35k LOC (~23–53 KiB). |
| `a-evidence` | 7 / 2,727 / 105,367 | Keep verified discovery and original provenance | Case locator, session index, manifest/revision checks and primitive evidence serve case reuse, RE, and promotion. Keep case_locator + evidence_index. Keep source evidence distinct. | R3 drop repeat selection helpers only. 0.05–0.2k LOC (~2–8 KiB). |
| `a-dsh` | 8 / 7,214 / 306,304 | Consolidate bridge duplication after proof | DSH tools and plugin, campaign/review receipts, candidate materialization, efficiency audit. Keep candidate_snapshot and independently owned evaluation. | R4/R7 remove campaign-specific layers after R6. 0.9–2k LOC (~35–78 KiB) conditional. |
| `a-open` | 9 / 2,049 / 77,649 | Keep existing OpenCode runtime during transition | AGENTS default, automation CLI, prompt/step/telemetry, milestone contracts and tests. DSH already owns its native loop. | R7 retain portions with supported external callers or independent-review duties. 0.6–1.4k LOC (~23–55 KiB) conditional. |
| `a-legacy` | 20 / 9,985 / 408,744 | Keep active contracts. Retire closed workflow code | L3.2b coordinator/v2 and reviewer contract runner still execute. Keep published schema decisions and independent reviewer. Use protected Git refs for closed v1 and paper-trail adapters. | R3/R7 verify execution path parity, reconstruct from Git, migrate CLI and frozen tests. 0.8–2k LOC (~31–78 KiB) conditional. |
| `a-safety` | 13 / 8,125 / 317,574 | Keep process/lease/auth and runner policies | Direct and dual-run launchers, external state, offline CI and unit tests. Keep one-use atomic checks, deadline, host/GPU locks, termination and distinct profile semantics. | R4 simplify compatible wrappers after replacement. 0.15–0.45k LOC (~6–18 KiB). Launcher-ledger primitives held. |
| `a-tools` | 4 / 4,912 / 231,941 | Keep Python tool facade | Operator CLI and DSH JS argv adapter share agent_tools. Preserve supported command and receipt envelopes through ownership changes. | R3 drop milestone-only dispatch once no supported caller needs it. 0.05–0.2k LOC (~2–8 KiB). |
| `c-current` | 11 / 753 / 31,861 | Keep active M7 configs through R6 | M7 event3 reuses event20 checker, current validation sidecars, governed offline pilot and tests. Retain source refs and seal/checkpoint IDs. | R7 remove redundant routine configs when same failure semantics proven. 0.3–0.6k LOC (~12–23 KiB) conditional. |
| `c-packet` | 28 / 4,387 / 165,530 | Retain active packet workflow and freeze historical reproduction | v2 dynamic completion/reviewer remains supported. V1, effective-state, and duplicates are manifest-bound, including frozen source and native fixtures. | R7 verify historical pinned checkout and migrate active test paths. 0.5–1.5k LOC (~20–59 KiB) conditional. |
| `c-milestone` | 51 / 7,070 / 298,672 | Move evidence ownership. Retire obsolete launch wrappers selectively | Index/VB/scissor, P5 shader/lifecycle, RE2 and M4/M5 manifests/checkers still reachable through operator docs or tests. Preserve M4/M5 selected-draw oracles. | Early Git-only archival only after offline re-verification and doc/test migration. 0.35–1.2k LOC (~14–47 KiB) conditional. |
| `c-harness` | 17 / 577 / 19,380 | Keep one live owner. Retain old demonstrations in Git | Automation smoke and A01/A02 teach external acceptance and reviewer independence. Live-gfx loop remains operator surface. | R5 keep one equivalent contract smoke and archived provenance. 0.1–0.25k LOC (~4–10 KiB). |
| `d-provider` | 12 / 1,784 / 75,100 | Keep discovery, provisioning and tool bridge | DSH profile composes native goal/tools, pinned interpreter, local worktree and paired skill. run.sh and preflight exercise effective mounted plugins. | R4 retain these public paths. 0 credited. |
| `d-campaign` | 28 / 3,632 / 150,541 | Consolidate campaign shell/plugin glue. Keep independent audit | Goal plugin dispatch, campaign startup, reviewer/goal commands, smoke and RE probes. DSH driver already schedules rounds. | R4 transfer guards and terminal cleanup. R7 retire wrappers and wrapper-only tests after R6. 0.5–1.2k LOC (~20–47 KiB). |
| `b-metal` | 37 / 24,498 / 1,044,821 | Keep and relocate backend and ABI seam | Metal host, lifecycle, state/resource descriptors, simple/sprite/generic draw, shadow and tex/UV2 diagnostics consumed by native builds and authentic fixtures. | R2 move verified source closure in slices. No savings attributed to moves. |
| `b-capture` | 60 / 31,667 / 1,246,789 | Keep authentic observation and shipping hook machinery | Startup trace, draw packet, CGL/default/offscreen trace, binary/ABI mappings, logical capture and Metal boot. gfx_launch and native builds retain these dependencies. | R2 split by ownership only where exercised. Keep _Gfx hook boundaries. 0 credited. |
| `b-retired` | 40 / 8,738 / 364,407 | Retire M0a early. Retain supported probes pending scoped review | Coexistence M1, M2 prototype and state-cache/sampler/submission/idle experiments have closed findings. Some are still explicit profiler commands or compiled controls. Check test and docs reachability by exact file. | R1 archive scaffold intent. R5 retire only single-probe closures with Git recovery. 0.4–0.9k LOC (~16–35 KiB). |
| `b-profiler` | 79 / 26,322 / 1,246,112 | Keep supported operational measurement | Profiler/fixture controller, powermetrics, frame-model evidence, CPU analysis and held-out generation, CI and Phase C recovery. | R5 remove known obsolete report output paths or wrapper code only. 0.1–0.25k LOC (~4–10 KiB). |
| `o-fixture` | 36 / 8,300 / 382,049 | Keep function fixture and qualification authority | Recorder ABI to case, fixture/replay and certify. Consumer is authentic and synthetic function testing with declared memory effects. | R3 preserve tiers, producer independence and exact before/after. 0 credited. |
| `o-diagnostics` | 62 / 8,072 / 354,928 | Keep distinct execution tiers. Retire superseded demos selectively | Synthetic replay, slice solver, shadow comparisons and function-agent package cover different acquisition/import paths. Keep Ghidra/P-code/actual live tiers separate. | R3 preserve matrix. R5 possible demo wrapper retirement after comparing oracles. 0–0.25k LOC (~0–10 KiB). |
| `o-core` | 2 / 107 / 5,214 | Keep shared oracle substrate | Recorder, replay, certification and primitive fixtures depend on raw oracle data semantics. | R3 preserve field validation. 0 credited. |
| `re-trace` | 34 / 6,153 / 335,447 | Keep source-side acquisition and bounded trace tests | Original-code frame schemas, tiny native harness, QBDI and TR3/P-code probes exercise different evidence paths. | R2 keep explicit proof-tier and ISA/ABI boundaries. 0 credited. |
| `re-tools` | 38 / 14,331 / 571,898 | Keep pinned RE, inventory and corpus utilities | Ghidra intake, SQLite indexes, caller and RVA mapping, renderer coverage, CI and RE CLI. Historical export data remains recoverable by hash. | R5 retire duplicate historical launch scripts after input parity. 0–0.15k LOC (~0–6 KiB). |
| `an-dossiers` | 120 / 6,059 / 2,160,749 | Consolidate knowledge. Relocate executable semantics | 92 dossiers, constant-buffer/wireframe contracts and Simple handoff are consumers of pinned RE and review. Move tested function source to engine owner only with ABI proof. | R1 preserve positive and negative results. Prefer moves. 0–0.25k duplicate prose. |
| `an-milestone` | 135 / 12,599 / 30,971,914 | Keep results. Archive bulk only when verified | M4–M7, Metal init/api/census alternatives and reports. M6 three screenshots are archive candidates. Preserve live_accept's three referenced visual fixtures. | R1 verify recoverability from private source/escrow and record scope. Up to 23,516,652 bytes conditional. Prose counted in R1. |
| `an-gfx` | 322 / 1,311 / 9,135,174 | Keep scoped packet/ABI contracts and original capture identities | Active frozen resource, startup, packet, qualification and RE catalogs have manifest/hash and reviewer links. Generated projections with designated producers can move to Git history. | R1 replay/verify exact references before pruning duplicative exports. 0 assumed. |
| `an-sealed` | 90 / 3,560 / 12,875,001 | Keep original evidence and unique negatives. Consolidate projections | Phase C histories, held-out and harness-remediation evidence consumed by comparators and reports. Distinct seals and paired trials keep separate IDs. | R1/Hold unique payloads pending recovery. Derived views can be regenerated using the original pin. 0 assumed. |
| `an-tools` | 44 / 5,800 / 336,613 | Consolidate active analysis and archive closed probes | Gates, analyzers, native-cache and efficiency trials used by tools, tests and historical review. Keep positive/negative experiment records. | R5 delete repeat analysis wrappers only after exact regeneration. 0.1–0.3k LOC (~4–12 KiB). |
| `an-history` | 51 / 2,682 / 2,567,543 | Retain findings. Drop regenerable output early | analysis/output snapshots from profiler report. Other root studies record ABI, benchmark and invalid variants. Keep original traces and relevant negative results. | R1 link verification, Git retrieval of the five report outputs, then remove generated checkout copies. |
| `res-phasec` | 15 / 101 / 20,495,809 | Keep sealed Phase C capsule | CI invokes eu4_frame_model verify-evidence. External restore of all members would otherwise be needed. | 0 assumed. Authoritative raw plus derived report kept distinct. |
| `res-legacy` | 189 / 676 / 4,411,769 | Archive older experiment evidence after identity review | Profiler runs, oracle publication and R0-M native qualification. Oracle raw transcripts require operator archive. Git retains tracked bytes and historical code. | R1 validate scope, inputs, payload recovery and known consumer. 0 assumed. |
| `res-render` | 159 / 419 / 502,146 | Keep pinned graphics and oracle commitments. Git-only for superseded code | Startup, coexistence and reproducibility indexes are historical producers/receipts. Keep receipts and exact hashes even after scripts leave active tree. | R1 check raw artifact availability before archive. 0 assumed. |
| `t-native` | 126 / 49,470 / 2,241,277 | Retain native and qualification invariants | Renderer/cache/trace/launch/fixture tests and direct path tests in CI. Performance attribution below identifies actual scopes to restructure. | R5 share byte-identical builds inside one execution, keep state/ABI/lifetime/authority and failure tests. 0.25–0.7k LOC (~10–27 KiB). |
| `t-workflow` | 28 / 15,969 / 738,300 | Consolidate tests after interface migration | CLI/bridge, DSH, campaign state, inventory and runner tests cover distinct trust and cancellation edges. | R5/R7 remove tests of deleted wrappers after existing target coverage is demonstrated. 0.25–0.8k LOC (~10–31 KiB) conditional. |
| `t-oracle` | 52 / 16,234 / 750,737 | Keep proof-tier tests | Fixture oracle, recorder, candidate evidence, Ghidra corpus and engine equivalence share inputs with different authority. | R3 preserve scientific and canonical corpus checks. 0 credited. |
| `t-rest` | 269 / 44,013 / 2,053,878 | Keep native hosts and fixtures. Classify on consumer migration | Helper binaries/sources, synthetic artifacts, offline suites with other names and trace fixtures. Tracked fixture size includes local-like test data. | R5/R7 remove only the consumer-closed artifacts with their mechanism. 0 independently credited. |
| `tools` | 12 / 2,656 / 113,720 | Keep existing repo audit and mandatory CI checks | Git snapshots, graph, lifecycle and guard tooling, doc links and oracle bundle/receipt verifiers. These serve evidence and repo correctness. | Keep tests and reproducibility. 0 credited. |
| `doc-generated` | 5 / 196 / 283,129 | Keep pinned P1 identity. Archive published views after consumer change | Repo inventory tests and operator docs read the older context and generated outputs. Git retains byte-exact state and source identity. | R1 keep canonical summary, redirect docs and verify fixtures before removing the four snapshots. 0.28 MB ceiling. |
| `doc-active` | 19 / 4,365 / 291,735 | Consolidate active guides | Operator docs, README, procedure, renderer and governance. R1 canonical knowledge, R4 practical DSH startup. | Copy unique decisions and update links first. Prose estimates included in R1/R4. |
| `doc-historical` | 107 / 10,805 / 874,871 | Retain decisions and use Git for superseded proposals | Oracle design drafts, dated status, old harness review and duplicated roadmaps. Preserve current test references, closed findings and authoritative work orders. | R1 select exact revisions and link archived reports. Prose estimates included in R1. |
| `root` | 13 / 1,903 / 64,573 | Keep CI, skill, policy and fixture. Consolidate top-level reports | Workflows and hook guard, AGENTS, initializer, fixture ROI, measurement indexes and early performance plan. Keep operational sources and early findings. | R1 move unique conclusions to knowledge and cite old Git docs. 0–0.15k LOC (~0–6 KiB). |

Do not use a missing static edge as a deletion proof. R0 traced Python and DSH registration, subprocess dispatch, compiled source closure, CI manifests, and published operator commands. The later deletion PR must resolve the exact affected runtime and test roots, verify external consumers with the operator when applicable, and demonstrate Git or evidence recovery. The protected evidence table lists the non-source inputs. [Build closure](../../automation/replay_host_dependencies.py) · [Operational entry points](https://github.com/HagbardCel/eu4-mac-perf/blob/6710a341d864466d7b0ab2d297ab513922d582b6/docs/reference/profiler-and-benchmark-operations.md) · [Portable CI](https://github.com/HagbardCel/eu4-mac-perf/blob/6710a341d864466d7b0ab2d297ab513922d582b6/.github/workflows/profiler.yml) · [Evidence inventory](r0-evidence.md#protected-evidence)

## Source overlap and retirement

| Overlap and distinction | Canonical path and migration | Covered failure modes and conditional net LOC reduction |
| --- | --- | --- |
| **Execution and materialization.** `gfx_frame` owns native build/translation/replay. `gfx_independent_replay.replay` adds diagnostics and producer identity. `gfx_prefix_check._run_trusted_replay` independently materializes restricted inputs, verifies a candidate snapshot, and runs with lock and isolation. `m7_continuous` adds sequence continuity. | Keep one native host and existing build/input helpers. Remove repeated argument/receipt projections and path setup by delegating to the existing execution primitives. Keep the authoritative wrapper across the trust boundary and retain sequence continuity. Avoid a generic replay service. Route `agent_tools`, checker and ordered sequence through the retained owner. | `test_gfx_frame`, `test_m7_event20_prefix`, `test_m7_continuous_replay`, `test_replay_host_dependencies`. Protect recipe, reset, detached build, missing/forged observation and independent execution. 250–500 lines. |
| **Case packaging and discovery.** `gfx_case.build_case` encodes dual-run results, `gfx_replay_case` handles portable single/sequence strategy B, and `gfx_prefix_case` reduces trusted input. `evidence_index` indexes session records and already delegates locator summaries to `case_locator`. `verification_manifest` pins workflow files for a separate authority. | Keep `case_locator` for verified identity lookup and `gfx_replay_case` for current packaging. Fold prefix reduction's duplicated path/hash checks into the existing packer. Retire old dual-run projections only after a reader accepts old case IDs and reproduces their scope. No brand-new discovery layer. | `test_case_locator`, `test_gfx_replay_case`, `test_gfx_case`, `test_evidence_index`. Boundary, seal, digest, pagination, sequence, directory escape, and budget tests. 100–250 lines. |
| **Pixel comparison and authority.** `gfx_compare` adapts M4/M5 logical inputs and policy. `gfx_frame_compare.compare_payloads` and independent reconciliation bind state, channel rules and checkpoint scope. The signed `gfx_gl_control_qualification` selected-draw native path has different authority from `gfx_gl_control`'s CPU copy diagnostic and from shadow/replay. | Keep the independent byte comparator and prefix classifier under validation. Migrate M4/M5 format adapters to the existing metric primitive when raw/reflection and policy equivalence is proven. Retain provenance gating, diagnostic distinction and admissibility. Remove duplicate metrics or report branches, not independent checks. | `test_gfx_compare`, `test_gfx_frame_compare`, `test_gfx_gl_control_qualification`, `test_m4_accept`, `test_m5_accept`. Channel order, alpha applicability, out-of-scope delta, mismatch, scope, authority signature negatives. 150–350 lines. |
| **Native compilation.** `native_build.require_build` provides dependency/skip/failure diagnostics for tests. `replay_host_dependencies` describes real source/header/compiler closure. Temporary native test helpers and repeated direct subprocess build invocations can share validated setup. | Keep both existing duties. Share valid artifacts within a test execution when flags and source identity match and compilation behavior is outside that test's claim. Map callers before dropping raw compiler wrappers. No result cache or second runner. | `test_native_build`, `test_replay_host_dependencies`, shader cache, native fixtures. Preserve skipped vs failed build, source/header mutation, rollback, competing builds and changed option behavior. 150–350 lines. |
| **Campaign and Git orchestration.** DSH schedules rounds. Repo goal plugin and `dsh_bridge` implement scoped checking and independent terminal decisions. `runner`/OpenCode and `gfx_l32b_complete` remain supported. `candidate_snapshot` already backs DSH and `handoff.snapshot_candidate`. `gfx_candidate_snapshot` still carries its older staging/workflow path. | Keep DSH scheduling, trusted snapshot and independent validation. Migrate remaining L3.2b Git staging and allowlist checks to the existing snapshot where the path and manifest contracts match. Drop superseded milestone modes, handoff wrappers and duplicate campaign drivers only after caller migration and R6. | `test_dsh_bridge`, `test_dsh_review`, `test_automation_handoff`, `test_gfx_infra_frozen`. Process independence, protected refs, edit policy, negative handoff, v1/v2 manifest and recovery. 1.2–2.6k lines across R4/R7. |
| **Governance.** `campaign_guard` owns active mode, token, claims and deadline. `launch_ledger` accounts legacy/dual launches and receipts. `launch_lease` independently serializes actual processes and GPU access. M7 event-3 startup overlays reuse these but repeat composition checks and wrapper policies. | Keep lease, launch transaction and fail-closed profiles in common entry points. Remove old wrappers only after every direct, dual and controlled path produces required receipts and policy. Keep accounting where L3.2b and dual-run still consume it. No new orchestration abstraction. | `test_campaign_guard`, `test_launch_lease`, `test_launch_ledger`, `test_governance_entrypoints`, `test_m7_event3_launcher`. Atomic entitlement, reject unauthorized modes, recovery and bounded child teardown. 150–450 lines plus wrapper removals already budgeted above. |
| **Repository and binary inspection.** `tooling/common/repo_*` already owns tracked inventory and reachability. `replay_host_dependencies` uses compiler-derived closure for build identity, which a static repo graph cannot provide. `automation.macho_map.read_rva` duplicates segment reads in `reverse_engineering.macho_rva.MachOMapper`. | Keep the existing inventory and CI guards. Route primitive evidence readers through the reviewed mapper after preserving image-base, byte range, zero-fill and invalid-input behavior. Retire the small reader and redundant test wrappers when their coverage transfers. Keep historical census and corpus commitments recoverable in Git. | `test_repo_inventory`, `test_replay_host_dependencies`, `test_macho_rva` and primitive evidence tests. 40–80 lines for the mapper after migration. |
| **Equivalent tests and shells.** Complete smoke runners, portfolio milestones and repeated full-suite or focused invocations have distinct purposes where they exercise real transitions. Tests of retired scaffolding and direct legacy wrappers can be superseded by existing retained behavior. | Keep the repo runner, mandatory offline profile, independent checker, and unique coverage. Remove exact duplicate subprocess/build setup within a suite, batch related result checks, and retire wrapper tests with their deleted CLI. Avoid merging synthetic and authentic evidence tiers by test count. | The [cost table](r0-measurements.md#optimization-budget) ties measurable opportunities to coverage. 0.25–0.7k lines in R5 beyond wrapper tests counted in R7. |

## Early cleanup and remaining holds

- **Early R1 cleanup.** The two [M0a scaffold files](https://github.com/HagbardCel/eu4-mac-perf/tree/6710a341d864466d7b0ab2d297ab513922d582b6/benchmark/m0a) and five tracked [profiler projections](https://github.com/HagbardCel/eu4-mac-perf/tree/6710a341d864466d7b0ab2d297ab513922d582b6/analysis/output) total **60 LOC and 17,786 bytes**. Preserve M0a intent by link to the baseline Git tree. For the projections, keep the reporting entry point and adjust the operations manual's tracked-output expectations. Confirm exact bytes can be extracted from Git and any inputs needed for regeneration remain locatable. They are the first proposed retirements.
- **Early R1 documentation.** The [Oracle v2 proposal tree](https://github.com/HagbardCel/eu4-mac-perf/tree/6710a341d864466d7b0ab2d297ab513922d582b6/docs/proposals/EU4_Oracle_v2) and [earlier harness review](https://github.com/HagbardCel/eu4-mac-perf/tree/6710a341d864466d7b0ab2d297ab513922d582b6/plans/closed/harness-review) contain **1,050 LOC and 165,160 bytes** of historical material. Retire only superseded passages or paths after canonical linking and proof that receipt/test references still resolve. The later closure record and unique design decisions survive. The four old repo audit snapshots are a separate **274,966-byte** conditional opportunity after `test_repo_inventory` and links use Git history.
- **Early R5 probe.** The four M1 coexistence probe and dedicated test files total **453 LOC and 18,060 bytes**. Preserve its positive evidence in Git and the knowledge index. Retire the probe after checking operator usage and keeping any still-required platform preflight. Similarly review state-cache, sampler, submission and display probes individually because the operations manual and compiled controls still consume some.
- **Explicit holds.** L3.2b v1 manifests bind the active fixture mirrors and v2 remains a live workflow. M7 campaign/launcher and OpenCode APIs stay while consumers use them. Native DSH durability and checkpoint privilege must be demonstrated before retiring guards. The original M4/M5/M6 raw artifacts, older M7 seals, function-oracle transcripts and active visual fixtures stay protected pending the named restores. The primary worktree's untracked operator files are outside every disposition and budget. [Protected evidence inventory](r0-evidence.md#protected-evidence)

## Permanent qualification ownership

Reusable code is owned by function. Audit imports, CLI commands, native
targets, environment variables, tests and configuration on the permanent
qualification path. Keep milestone IDs in evidence and policy, with a thin
historical reproduction entry point only where it has a consumer. Move
equivalent execution and comparison responsibilities to their maintained
owners before renaming. Defer native session continuation, Git checkpointing
and wider campaign lifecycle migration to R4 and later phases. Record removed
implementation bodies and migrated consumers separately from pure moves.

## Post-R7 physical ownership

Keep existing public paths where they already fit. Move the maintained renderer and its ABI seam in R2. The names below are destinations for the audited code. Package renames and extra facade layers are outside the budget.

| Physical area | Post-R7 owner and disposition |
| --- | --- |
| `renderer/{engine,metal,opengl,integration}/` | R2 relocates handwritten engine semantics, maintained native Metal sources, the existing native GL executor, and the EU4 ABI/hooks respectively. Update native build closure and authority pins. API execution stays backend-specific. Python command orchestration remains outside the renderer. |
| `automation/` | Keep reusable replay and packaging with `gfx_frame`, `gfx_replay_case` and shared parts of `gfx_independent_replay`. Keep independent validation in `gfx_prefix_check`, `gfx_frame_compare` and `gfx_gl_control_qualification`. Keep case/evidence identity and discovery in `case_locator` and `evidence_index`. Own `agent_tools`, the test runner, and shared launch/GPU policy here. Delete superseded milestone adapters once their callers migrate. |
| `benchmark/` | Retain supported profiling, frame-model, power, and native observation/capture entry points and build recipes. Move the maintained renderer/ABI code out in R2. Retire closed experiment code with no active consumer. |
| `oracle/`, `reverse_engineering/`, `reconstruction_trace/` | Keep original and synthetic function acquisition/replay/certification in `oracle/`. Keep target pins, indexes and Ghidra/ABI tooling under `reverse_engineering/`. Keep the distinct original execution trace acquisition in its current package; move qualified function implementation bodies to `renderer/engine/`. |
| `dsh/`, `.opencode/skills/`, `campaigns/` | Keep pinned DSH provisioning, workspace profile and thin tools plugin at existing discovery paths. Keep the shared skill. Remove routine campaign sidecars, goal glue, launchers and wrapper checkers after R6. `campaigns/` survives only for specifically justified active workflows; keep historical versions in Git. |
| `tooling/common/`, `tests/`, `.github/`, `.githooks/`, `fixtures/` | Keep repository audit and CI guards, the test and native-fixture layout, workflow/hooks, and consumed ROI fixtures in place. Remove tests and fixtures with their retired mechanisms after coverage transfers. |
| `docs/renderer/`, `docs/`, `plans/` | Canonical source-linked knowledge in `docs/renderer/`, with operator and status navigation in `docs/`. Keep reviewed plans and a compact completion record. Superseded working plans and duplicate instructions leave the active tree once links and unique findings migrate. |
| `analysis/`, `results/`, `measurements/`, `experiments/`, `patches/`, `.local/` | `analysis/` and `results/` retain scoped case commitments, records, and fixtures with active consumers. Use verified archives or Git for eligible historical material. Fold useful index text from the three placeholder trees into maintained docs/results and retire those trees after link migration. Keep private working artifacts under ignored `.local/` or the operator archive. |

## PR sequence and quantitative budget

Each row scopes a reviewable PR. Its linked **original phase gate and requirements remain binding**, including for phases split across PRs. The phase closes only when its full gate is met. Keep the default two-hour faithful GL session, automatic reference selection, mandatory protected Git checkpoints after each changed round and before the next, an externally enforced deadline, independent qualification, continuation after individual successes, and cross-session recovery. Routine startup requires no campaign-specific objective, sidecar, event selection or checker script.

The table allocates conservative planning minima for removals, subject to verified consumer and evidence closure. The estimates leave room for further simplification. They use authored physical lines and approximate KiB of **net text reduction**, rounded to reflect file mix. Count each unique removal once and track evidence bytes separately. Pure moves score zero. Report new scientific renderer development separately.

| PR and modules | Purpose, dependencies and acceptance | Added / removed / net LOC | Estimated net text reduction |
| --- | --- | ---: | ---: |
| R1a Knowledge and early cleanup, `docs/renderer`, historic `docs/proposals`, `plans/closed/harness-review`, `analysis/output`, `benchmark/m0a` | Source and finding migration after R0 approval. Retain source pin, original identity and negative conclusions. Check links, Git recovery and invariant coverage in retired scaffold. [Gate R1](approved-plan.md#r1--canonical-knowledge-and-historical-findings-consolidation) | 300 / 800 / −500 | 20 KiB |
| R1b Evidence commitments, `case_locator` metadata, `analysis/m4–m7`, `results`, old `docs/repo-*` views | Depends on scoped R1 links. Verify independent restores and affected published reports before exiting checkout. Up to 23,516,652 bytes of M6 bulk images and 274,966 bytes of old audit views remain conditional and separate. [Gate R1](approved-plan.md#r1--canonical-knowledge-and-historical-findings-consolidation) | 150 / 200 / −50 | ~2 KiB |
| R2a Metal/ABI move and test contract, `benchmark/eu4_gfx_*`, replay build closure | R1 preservation. First repair the pre-existing native test fixture signature. Then move exercised sources in slices, validate compiled deps, ABI, authentic input/output and existing launch routing with retained tests. [Gate R2](approved-plan.md#r2--consolidate-maintained-renderer-and-reusable-tooling) | 90 / 90 / 0 | 0 |
| R2b Replay/GL ownership, `gfx_frame`, `gfx_independent_replay`, `gfx_gl_control_renderer`, `gfx_case`, `gfx_replay_case` | R2a interfaces. Preserve signed authority and migrate legacy adapter callers. Validate current fixture schemas, negative authority, and known-case outputs. Reuse execution helpers while keeping receipt/trust checks separate. [Gate R2](approved-plan.md#r2--consolidate-maintained-renderer-and-reusable-tooling) | 140 / 700 / −560 | 22 KiB |
| R3a Case and qualification ownership, `case_locator`, `evidence_index`, `gfx_prefix_check`, `gfx_frame_compare`, `oracle/function`, `macho_rva` | R1 restore and R2 ownership. Use existing locator/verifiers. Bind missing state, ambiguity, renderer and recipe, forged/stale receipts, state-only drift and function-memory violations. Scientific state discovery and GL reconstruction tracked separately. [Gate R3](approved-plan.md#r3--automatic-evidence-selection-and-exact-observable-qualification) | 400 / 600 / −200 | ~7 KiB |
| R4 DSH lifecycle and safety, `dsh/eu4-goal-plugin`, `dsh_bridge`, `candidate_snapshot`, `run.sh`, `campaign_guard` | R3 required validation. Prove released hooks, protected checkpoint, unchanged rounds, stop/retry on failure, deadline, interruption and denial. Retain existing controlled paths while testing native workspace composition. Migrate duplicate startup code once equivalent. [Gate R4](approved-plan.md#r4--replace-campaign-driven-execution-with-native-time-bounded-sessions) | 400 / 500 / −100 | ~4 KiB |
| R5a Focused feedback, native test fixtures, `test_m7_event20_prefix`, `test_dsh_bridge`, `test_gfx_frame` and other measured hotspots | R0 performance evidence and R2/R3 interfaces. Batch duplicate setup and remove equivalent wrapper checks only with retained proof. Compare the same platform and protection set. [Gate R5](approved-plan.md#r5--test-optimization-and-legacy-reduction) | 160 / 650 / −490 | 19 KiB |
| R5b Profiler and closed probes, M1 probe, `analysis/tools`, oracle/demo and old workflow smoke | R1 history and consumer closure. Use Git recovery and prove relevant preflight coverage. Earlier probe retirement can proceed independently of R4 when consumers are closed. [Gate R5](approved-plan.md#r5--test-optimization-and-legacy-reduction) | 80 / 550 / −470 | 17 KiB |
| R6 Pilot and recovery record | After R2–R5, independently verify repair and checkpoint of the seeded state-only defect and continuation to another meaningful task. Run the standard authentic two-hour faithful GL session with automatic reference selection. Interrupt and resume in a subsequent session from protected Git, receipts and knowledge. Recover the earlier negative finding, reject regressions and report workflow and scientific outcomes separately. [Gate R6](approved-plan.md#r6--prove-the-autonomous-operating-model) | 100 / 0 / +100 | −4 KiB |
| R7 Final retirement, event-3 launcher/sidecars, superseded handoff/snapshot, unused OpenCode/DSH wrappers and tests | R6 proof plus exact caller/migration review. Named launcher/handoff set alone has 2,748 gross LOC. Budget 2,100 of those lines after keeping responsibilities which still have consumers. Preserve historic pins and run final offline and independent gates. [Gate R7](approved-plan.md#r7--final-removal-integration-and-release-of-refactor) | 140 / 2,100 / −1,960 | 69 KiB |
| **Total enabling estimate** | These are targets for the implementation PRs. The R1–R6 subtotal is **−2,270** lines even before the conditional R7 retirements. | **1,960 / 6,190 / −4,230** | **~156 KiB** |

The R7 gross set is `dsh/scripts/{m7-event3,run-campaign,run-pilot}.sh`, `automation/{gfx_candidate_snapshot,handoff,handoff_cli}.py`, `dsh/campaigns/m7-*.json` and `campaigns/eu4-m7-event3/`. Together they occupy 104,984 tracked bytes. Their permanent responsibilities remain the retirement condition.

The original R0 publication added **1,031 authored lines** against the pin. This amendment adds a net **96**, bringing R0 to **+1,127 LOC**. The planned cumulative enabling change is **−1,143 LOC** through R6 and **−3,103 LOC** through R7, excluding pure moves and new scientific development. Carry forward only verified removals and recalculate cumulatively after each PR. [Validation targets and measured opportunity](r0-measurements.md#optimization-budget)

### R4 retirement and macOS boundary

This section records the state at R4 merge `804d7499`, from base `62987738`. See the follow-up disposition below for current consumers. The retired headless M7
pilot launcher, DSH efficiency analyzer and A0 outer handoff controller are
historical-only. Their source, fixtures and wrapper checks are reproducible at
that tree. The published M7 observations and R0 measurements retain their
run and evidence identities.

| Remaining consumer | Classification | Necessary behavior and retirement condition |
| --- | --- | --- |
| `tests.test_dsh_pilot` in the mandatory offline profile | Transitional | Case-payload, producer execution and same-target interval checks still exercise `dsh_pilot`. Retire in R5 when the unique assertions have moved to the existing case-verification and diagnosis owners. The historical native-tool gate, efficiency certification, hypothesis cap and wrapper tests have been removed. Replay them from `afb5a2b3`. R5 must retain same-seal causal intervals, target identity, producer execution and artifact integrity at their existing scientific owners, then delete the remaining pilot framework and wrappers. |
| `automation.dsh_bridge` reviewer invocation and report verification | Transitional | Reads and verifies reviewer receipts and records new invocations. Retire those helpers with the last governed M7 consumer after native lifecycle and R6 recovery proof. |
| `automation.dsh_bridge` and `tests.test_automation_handoff` | Transitional | The governed reviewer still materializes candidates and reuses reviewer worktrees. Retire in R6 once those governed consumers move and protected-evidence materialization remains covered at its existing owner. Oracle promotion checks remain. |
| M7 event-20, autonomy, and event-3 operator entries | Transitional | Retain the governed launcher, pinned reference selection and independent checks until the scoped procedures have migrated or are reproducible from their pinned revisions. Target R6. |
| L3.2b v2 reviewer and completion commands, `live_gfx`, and `gfx_dual_run` | Actively supported | Retain their checker and live launch/receipt behavior. Target R5 retirement after the operator commands migrate or reproducibility from Git is verified. |

The pinned DSH `0.2.2-rc.5` Darwin subprocess implementation falls back to
process-group signals and states that macOS has no supported persistent
process-range owner. In a disposable offline probe, a detached child under its
Seatbelt policy survived termination of the original process group. The probe
cleaned up the child. Denying Seatbelt `process-info*` left detachment available.
Denying `process-fork` prevented an ordinary shell from running two external
commands. The existing R3 worker also uses process-group shutdown when tools
can fork. The operator accepted the deliberate-escape exception in the
[R4 gate](approved-plan.md#r4--replace-campaign-driven-execution-with-native-time-bounded-sessions).
Ordinary tool shutdown remains required. A separate read-only probe opened
the dedicated and interactive DSH credential files under the pinned Seatbelt
policy. The policy also allowed opening the signing key named by the retained
R3 deployment. The probe closed the descriptors without reading any credential
bytes. The operator subsequently accepted native DSH authentication as a
deployment choice. Provider credential and billing settings are outside R4
acceptance.

The R3 revision signer retires with keyless protected publication. Historical
v1 receipts, their public key and the verifier at `62987738` preserve prior
qualification. The active R2b consumer is `eu4_capture gl-control-qualify` and
its direct qualifier CLI. They write an operator-selected result directory
and recheck the registered authority before granting causal attribution.
Keep this signer and its tests until the default-drawable workflow migrates to
protected publication or is retired to Git reproduction. The documented R2b
key file was also readable under the pinned DSH write fence. No key bytes were
read. Keep the key offline during autonomous runs and use it only for the
separate operator procedure.

The Git checkpoint owner verifies the intended tree against the worktree,
uses an expected-old branch update, and can reconcile an interrupted index
update by retrying the same turn identity. A production Web session with
ordinary model authentication independently selected a bounded question about
`_GfxSetConstantBuffer` caller return-register liveness. It used retained
static evidence, updated the canonical dossier and renderer comments, published
native checkpoint `96c9b4c9`, and continued to round two. Host start to the
first round was 1.263 seconds. Completion to the next round was 0.693 seconds,
including durable events, the checkpoint and admission. Reconnect preserved
the expiry. The Web Cancel request settled the next round. An earlier completed
ABI investigation recovered from a checkpoint failure at `04a42a33`.

The native test runner stopped at expiry. The native qualifier reported an
exact focused offscreen-273 result for `96c9b4c9`. Cancellation of a subsequent
mandatory qualification left the qualified ref at `775aeb77`. The candidate
checkpoint remains recoverable scientific work. No run launched live EU4.

DSH provisioning now leaves credential storage to DSH. A fresh-profile
synthetic probe resolved the launch credential with no persistent copy, and
the native child scrubbed that variable. An unconfined same-user child could
inspect the synthetic parent environment. The fenced shell refused that
inspection command. The demonstration uses ordinary DSH authentication and
keeps the R2b signer separate.

### Qualification and legacy cleanup after R4

The base is `804d74996f60c64d0336e45252ee0b603ad8949d`.
Use the original [R0 physical-line count](r0-audit.md#source-baseline):
tracked UTF-8 authored blobs by responsibility, LF-delimited with a final
unterminated line counted, and logical bytes for data, fixtures and evidence.
The original audit recipe ran against this exact base before edits. Its
unadjusted responsibility totals were 34,372 orchestration/CI lines,
157,254 tooling/experiment lines, 20,260 reverse-engineering lines, 5,303
renderer lines, 125,762 test lines and 48,202 documentation lines.
The renderer count reflects the original recipe's pre-move path selectors.
Attribution for cumulative comparisons follows responsibility across moves.
The role-adjusted base has 217,189 production lines, including 161,734
enabling and 55,455 scientific production lines, plus 125,762 test and
48,202 documentation lines. The explicitly enumerated compatibility subset
has 8,277 lines, included in those totals. Generated, data and evidence blobs
total 58,588,472 bytes at this base.

| Responsibility | Current disposition and condition |
| --- | --- |
| R2b signed default-drawable driver, signer, registry, deploy CLI and attribution | Historical-only. The old operator-selected renderer and caller-addressable result had no maintained scientific caller. Use `07453ebc` for signed reproduction. The restricted input translation, native OpenGL executor and trusted R3 selected-draw qualifier remain active. The BGRA comparison route reports diagnostics only. |
| DSH pilot package, objective wrappers, conclusion and summary | Historical-only at `804d7499`. The CLI and mandatory test module had no active consumers. Use `gfx_replay_case.verify` for manifests, artifacts and producer binding, `case_baseline` for complete execution, and `gfx_independent_replay.first_divergence` for authoritative same-seal, same-target interval endpoints. Known changes of texture lifetime block a bound. The Metal replay write counter can advance within one lifetime. `correction_accept` retains before/after artifacts, protected regressions and causal correction. The old serialized conclusion's format, claimed endpoint lookup and summary are historical. |
| Legacy A0 snapshot, reviewer worktree and generic handoff helpers | Historical-only at `804d7499`. The remaining bridge reviewer invocation and receipt functions now live with `dsh_review`. The governed bridge already snapshots through `candidate_snapshot`; the native qualifier also materializes immutable source there. |
| L3.2b coordinator and manual snapshot adapter | Historical-only at `b633b9ad`. The coordinator CLI could read state but had no Runner-backed hooks to start a new workflow. The manual adapter served the published v1 candidate and reviewer. Retained v1 and v2 verification is documented in [evidence retention](../../docs/evidence-retention.md#protected-collections-and-recovery-status). Keep the packet checker, checkpoint validator and field evidence policy. |
| Launch accounting | Reconciliation had no operator or scientific caller. Live `eu4_diff_run --ledger`, `gfx_dual_run`, `live_gfx`, and v2 packet checking still accept budgeted launch or receipt input. Preserve those contracts and host/GPU leases. Reassess claim and pointer retirement at R6/R7 when the last budgeted dual-run and v2 packet lookup are off main or verified at their historical pins. |
| Governed DSH and OpenCode | Event-20 prefix review, M7 autonomy/event-3, and remaining governed checker and review invocations use the bridge, protected review records and the explicit launchers. Retire with R6 recovery proof and R7 migration of each remaining runbook to native sessions or verified pinned reproduction. Keep the actual scientific checker at its maintained owner. |
| Correction acceptance | Keep the standalone CLI and existing replay baseline, comparison, and completion helpers. It still owns independent before/after correction and protected regression evidence. Reassess orchestration only after R6 proves equivalent seeded defect repair and protected regressions. |

Checkpoint eligibility still uses Git deltas plus explicit protected paths
and exclusions for generated output, credentials and raw evidence. Broadening
to every unignored file would admit locally authored raw streams or secrets
with new names. The composed DSH profile check verifies the **effective** tool
and verifier bindings after local overlays, which installed-package preflight
alone cannot establish. Ordinary shutdown retains the documented manual
marker release. A crash may leave the marker for operator inspection.
The public tools remain thin routes through the maintained CLI and qualifier.

The mandatory offline profile's separate per-ID executions verify that named
methods really execute, including runtime skips. The ordinary gate currently
records aggregate counts. Those counts cannot replace the per-ID check.
Removed tests include the signature suite, repeated fake signed-control
subprocesses, the pilot verifier and coordinator-only fixtures. Broader
performance work remains with R5.

### R3 enabling-code removal candidates

Keep the R0 estimate of 400 additions, 600 verified removals and net −200 enabling lines. The first candidates are duplicated M7 event-20 reference admission and verdict plumbing, overlapping candidate worktree/path validation, and repeated ordinary file digest routines in evidence discovery and GL qualification. Existing campaign callers, historic receipt formats and no-follow evidence digests keep their established semantics. Count removed bodies once and record the consuming tests before removal. Measure native state observation and offscreen renderer behavior separately. The verified deletion total, cumulative result and any exception belong in the closure review.

### R2b completion record

The operator approved the functional implementation at [`07453ebc`](https://github.com/HagbardCel/eu4-mac-perf/commit/07453ebc4a3ad4294311995babfc6f65f408331d). On that head the focused OpenGL gate passed 170 tests, the full native rerun `20261126T183651Z-86e8d36b` passed 4,433 executed tests, and portable CI passed 3,919 executed tests. The authority was independently approved after native execution, then verified with the registered operator key on the 16-pixel synthetic reference. The protected M5–M7 and November 14 dual-run execution records retain their original revision identities. [Independent review and final verification](https://github.com/HagbardCel/eu4-mac-perf/pull/304) · [Portable CI](https://github.com/HagbardCel/eu4-mac-perf/actions/runs/45842694018) · [OpenGL evidence](../../docs/evidence-retention.md#r2b-opengl-authority)

The original planning estimate remains **−560 LOC**. R2a brought forward 61 lines of consolidation, leaving **−499 LOC** for R2b. Against `21f15f4c`, the reviewed implementation recorded 1,144 additions and 1,267 deletions, **−123 net LOC**, a **376-line shortfall**. The closure records add **27** net documentation lines, for **−96 net LOC** and a **403-line shortfall** in the full PR. Pure moves and local evidence bytes are excluded. Distinct execution, provenance and qualification checks, the maintained deployment, and their regression coverage account for retained responsibilities. [R2a carry-forward record](https://github.com/HagbardCel/eu4-mac-perf/pull/303)

**R2b complete.** The operator explicitly approved the savings-target exception for PR #304.

### R5a test reliability observation

On `07453ebc`, initial native gate `20261126T144935Z-166da0a9` failed `BoundedWorkerTests.test_worker_hanging_halfway_through_a_sequence_is_bounded`. The test expected frame 1 before the timeout and recorded no frames. All 68 supervisor tests passed separately on reviewed base `459dad5c` (`20261126T183006Z-24590b1a`) and candidate `07453ebc` (`20261126T145849Z-0a9d96ad`). The same candidate passed the complete native rerun `20261126T183651Z-86e8d36b`. R5a owns follow-up on this timing-sensitive observation. [Verification record](https://github.com/HagbardCel/eu4-mac-perf/pull/304)

## Reproducible family selectors

Apply the first matching regular expression to each tracked path from the pinned Git snapshot. The final selector covers the 13 top-level controls, indexes and historical reports. Regenerate LOC and logical bytes using the [audit recipe](r0-audit.md#reproducibility).

```text
a-native ^automation/(native_build|replay_host_dependencies|gfx_shader_translate|python_runtime)\.py$
a-authority ^automation/(gfx_gl_control\w*|gfx_gl_replay_input|gfx_ed25519)\.py$|^benchmark/eu4_gfx_draw_control\.c$
a-replay ^automation/(m[567]_\w+|gfx_(case|prefix_case|replay_case|independent_replay|prefix_check|replay_primitive|frame_compare|compare|frame_graph|observation|checkpoint|align|event_evidence|diagnostics|uv2_probe|dual_run|artifacts|evidence_policy)|replay_primitive|case_baseline)\.py$
a-evidence ^automation/(case_locator|evidence_index|evidence|gfx_session|verification_manifest|manifest_revision|promote_evidence)\.py$
a-dsh ^automation/(dsh_\w+|candidate_snapshot)\.py$
a-open ^automation/(cli|opencode|runner|agents|state|session_state|acceptance|telemetry)\.py$|^automation/prompts/
a-legacy ^automation/(handoff\w*|gfx_(candidate_snapshot|contract\w*|draw_accept\w*|infra_accept|l32b_complete|adversarial)|next_blocker|call_chain|reconstruction_accept|oracle_promote|review_result|campaign_contract|correction_accept)\b
a-safety ^automation/(campaign_guard|launch_ledger|launch_lease|gfx_launch|gfx_display|gfx_wait|gfx_flight|gfx_scenario|live_gfx|macho_map|experiment_rationale|test_profiles|test_runner)\.py$
a-tools ^automation/
c-current ^campaigns/eu4-m7-|^dsh/campaigns/m7-
c-packet ^campaigns/eu4-l32b-
c-milestone ^campaigns/eu4-(m[45]|index-buffer|vertex-buffer-multiple|set-scissor-rectangle|p5|re2)
c-harness ^campaigns/
d-provider ^dsh/(profile/|runtime\.json$|eu4-tools-plugin/|scripts/(preflight|provision|run|skill-catalog)\.sh$)
d-campaign ^dsh/
b-metal ^benchmark/eu4_gfx_(buffers|checkpoint|draw_encode|draw_route|draw_semantics|frame_replay|generic_draw|init|metal_replay|perf|replay_semantics|shader|shadow_bridge|shadow_worker|simple_draw|sprite_draw|texture|uv2_sparse)([._]|$)|^benchmark/eu4_(gl_shadow|metal_events|raster_policy|render_gate)\.
b-capture ^benchmark/eu4_gfx_|^benchmark/eu4_(metal_boot|metal_gl_diag|draw_observers)\b
b-retired ^benchmark/(m0a/|eu4_(metal_coexist|metal_draw|metal_triage|state_cache|sampler_uniform|sampler_probe|idle_pacer|submission_.*)|submission_(border_validation|experiment|multi_hypothesis|control|scene_reference|validation)|subrecord_equivalence)\b
b-profiler ^benchmark/
o-fixture ^oracle/(recorder|function|certify)/
o-diagnostics ^oracle/(slice|shadow|replay|function_agent)/
o-core ^oracle/
re-trace ^reconstruction_trace/
re-tools ^reverse_engineering/
an-dossiers ^analysis/reconstruction/
an-milestone ^analysis/(m[4-7]/|metal-(api|draw|init|stage-d|census)/)
an-gfx ^analysis/(gfx-|renderer-corpus/|qualification/|trace-readiness/)
an-sealed ^analysis/(evidence/|held-out|harness-remediation/)
an-tools ^analysis/(tools/|automation/|infra/)
an-history ^analysis/
res-phasec ^results/20261003T210202Z-intrusive-diagnostic/
res-legacy ^results/(2026(09|10(0[1-9]|1[0-9]))|r0-native)
res-render ^results/
t-native ^tests/test_(m[4567]|gfx|metal|r0|launch|display|submission|sampler|state_cache|trace|replay)
t-workflow ^tests/test_(agent|campaign|dsh|offline|governance|automation|test_runner|test_profiles|repo_|case_locator)
t-oracle ^tests/test_(oracle|function|reconstruction|re_|ghidra|renderer)
t-rest ^tests/
tools ^tooling/
doc-generated ^docs/repo-(audit-context\.json|edges\.csv|inventory\.csv|lifecycle\.csv|map\.md)$
doc-active ^docs/(README\.md|agent-tools\.md|conventions\.md|decisions/|dsh-native-goal\.md|eu4_renderer\.md|evidence-retention\.md|governance\.md|harness\.md|live-gfx-experiments\.md|metal\.md|metal_optimized\.md|reference/|renderer-reconstruction-and-differential-validation\.md|status\.md)
doc-historical ^docs/|^plans/
root ^.
```
