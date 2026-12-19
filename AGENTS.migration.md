# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing complexity. Pursue this one goal continuously within the bounded DSH session; stay in the designated candidate.

## Start with the reached execution path

1. Check branch, HEAD and edits (`git status --short --branch && git log --oneline -5 --first-parent`). If HEAD (`Candidate checkpoint:` or `redevelopment` merge) is ahead of `docs/status.md`, run `git show --stat HEAD`, trust the worktree and refresh `docs/status.md` at the first checkpoint. Read the UTC deadline from `<goal_round>` (never `cat /goal` or dump env); run `date -u` at most once before a new capability/trace if `time-context` is stale.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 65`), then the relevant function dossier and linked subsystem notes. Use indexed original pseudocode for gaps and targeted authentic observations for remaining uncertainties. The candidate Git store holds the starting snapshot and its checkpoints. The dossiers contain recovered findings from earlier work.
3. Target the earliest consequential discrepancy, failure, GL dependency or unsupported op in exclusive Metal. State the question and inspect the smallest evidence that settles it; run the current artifact when existing evidence cannot.

### Tool discipline and quick reference

- Use native `read` (`offset`/`limit` ≤ 300), `grep` (scoped to `renderer/`, `validation/`, `tests/`, `docs/knowledge/`), `glob` and `edit`. Avoid `bash` `cat`/`sed`/`head`/`tail`/`find`/`ls` or `python3` edits; ignore host logs (`~/Documents/.../logs/`, `~/Library/Logs/DiagnosticReports/`). Reserve `bash` for builds, tests, read-only Git, GL `tools.capture prepare` and `nm`/`objdump`/`shasum`.
- **Batch 3–6 independent read-only calls in parallel** (`read`, `grep`, `eu4_research`, `eu4_inspect`).
- `eu4_trace`/`eu4_capture` run from the **integration checkout**—skip reading `tools/capture.py`, `tools/trace.py`, `dsh/plugin/tools.js` or `dsh/README.md` unless a tool fails.
- **Build and controls.** Configure fresh candidates using the [build commands](README.md#build). Build both architectures, then run the relevant native controls and `python3.14 -m unittest <module.Class>`. If `arm64` passes and `x86_64` hits signal 11, rerun once for the known Rosetta/CoreAnimation flake.
- **Metal continuation:** `eu4_capture` `{"mode":"metal-live","prepared_association":"evidence:e3b-consolidated-association"}` (auto-resolves `libeu4-metal-live.dylib`; `observed_boundary` reports `ops_executed`, `caller_rva`, `boundary_reason`).
- **`eu4_inspect`:** workloads, `dsh-trace-*`, `dsh-metal-*` (or `/metal-live`) and prepared associations (`evidence:e3b-consolidated-association`); omit `input` for evidence inventory.
- **`eu4_trace`:** `gl` omits `replacement`/`site`; `gl-live` takes `replacement`+`site`; `metal-live` takes `replacement`+`prepared_association`. Multi-invocation runs flush partial captures and return `invocations_summary`. Pre-window init uses zero-window probes.
- **`eu4_live_compare`:** optional `reference_invocation` + `candidate_invocation` pair init-shifted post-init calls with identical `caller_rva`.
- **`eu4_research`:** `resolve` interior callsites before `decompile` (`limit: 4000`); quote FTS5 phrases with punctuation.

## Investigate, choose the boundary, continue

- **O** is authentic original GL (primary authority). **G** is authentic EU4 with reconstructed GL (trusted only in qualified scope). **M** is exclusive Metal: production M starts, renders and shuts down without operational GL, fallback or interop. Observation, interception, linkage and traps are migration instruments only.
- Check **inputs at entry** before blaming a setter (`eu4_live_compare` `input_differences` and earlier retained regions; missing values never establish equality). Trace upstream through writers, callers and readers; verify ambiguous origins at runtime.
- Use `eu4_research` for retained Ghidra pseudocode (`resolve`, `decompile`, selective `callers`/`callees`). Inspect the pinned executable for missing static data; limit disassembly to ABI, control-flow, patch or layout uncertainties. Use `eu4_emulate` for supplementary CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Identify producers, readers, lifetimes, failures and GL dependencies. Decide retention first: keep backend-independent CPU work unchanged (including GL token conversions/stores), record why and verify M continuation. Never invent G/M substitutes for retained work.
- Prefer `_Gfx*` when intervention is needed. Compare retention, partial substitution and coherent replacement over object lifetime; preserve ABI, layout, identities and effects. Local token conversion is fine; reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and GL effects with authentic O and static research.
2. Implement or reuse faithful G and prove dispatch and compatible ownership without delegating claimed effects to retained services. Render on the active context via the GL backend; CPU effects need no artificial draw.
3. **Run and evaluate authentic O/G before implementing, building or tracing M.** Never edit Metal files (`eu4_metal_live.mm`, `metal_live_adapter.*`) for a new replacement before authentic `gl` vs `gl-live` traces and `eu4_live_compare` resolve errors and missing evidence.
4. Implement or reuse native M. Verify exclusive init and dispatch. Establish G/M and O/M over the same scope, record limits and regressions, and keep independent qualification separate.
5. Resume authentic M across guards, experiments, tooling fixes, reconstructions and consolidations. No per-function campaign or backlog.

Earlier exploratory M needs a concrete question unsuited to normal order: record why, mark code/evidence experimental, and return to missing G work and comparisons. Frontier advancement alone never proves correctness.

## Keep the evidence and implementation faithful

- Use dedicated `eu4_*` tools. Bind function identity to executable, entry RVA, observed frame, module and normalized export; preserve signatures/qualifiers; reject namespace/overload mismatches. Reuse [registration and comparison](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).
- Keep static, emulated, authentic original, synthetic, candidate and diagnostic evidence distinct. Compare corresponding frames and consequential state/resources/submissions beyond pixels. Incomparable is never exact. Never invent defaults, substitute candidate data, hide discrepancies or claim partial support.
- Preserve executable/artifact identities, source association, order and provenance. Distinguish observed build, dirty association, current binary and durable checkpoint; reacquire affected evidence after consequential edits.
- Follow [architecture](docs/architecture.md#owners): live and replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; resource identity separate from contents including pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and live shader compilation as needed.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, fix discovered wrong header constants/offsets directly in `renderer/engine/*.hpp`, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only** — no harness budget checks, LOC pauses or per-round census.
- Read targets before editing; check diffs; preserve shell exit status (`&&`, `pipefail`); collect jobs; build both architectures before native controls/full suites; apply [proportionate checks](docs/assessment/component-audit-and-consolidation.md#proportionate-verification) with negative controls; never weaken tests; write only to admitted outputs and scratch copies.
- Only a separate approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate. Name its revision and corpus; missing mandatory results prevent aggregate pass; never supply protected expectations to candidate runs or present candidate checks as qualification.

## Authority and live safety

Choose experiments, selectors, artifacts, tests and consolidation within the envelope; routine O/G/M launches need no per-run approval unless restricted. Policy or candidate edits grant no permissions; every run requires technical admission.

Use only the admitted live path. State question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures without cause.

Preserve installation lease, owned-process cleanup, display/focus isolation and settings restoration. Keep physical display primary and the 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard enabled. Refuse or terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, changes to host/sandbox safeguards, launch/admission authority, process ownership, protected evidence, acquisition/qualification boundaries, validator identity, verdicts, exactness, tolerance, weakened claims, session extension, promotion, merge or scope changes. Native `glslang`+`SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval.

## Checkpoint and settle

- **Checkpoint on completed milestones:** DSH checkpoints only at `turn/end`. Split large capabilities (draw, present, multi-hundred-line seams): checkpoint after verified O/G and after verified M + capture. Update dossier and `docs/status.md`, then end without tool calls.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Keep instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Correct malformed requests and investigate scientific mismatches. **Stop immediately on operational failure** (missing/crashing tools, missing prerequisites, sandbox denial, failed/unsettled launch or restoration) with no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, failure, unresolved state, launch record and trace location.
- End normally only on envelope exhaustion, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops starting rounds once `<10m` remain (after checkpointing). With `>=10m` left, ending a round immediately starts the next—never emit empty "stopping to settle" rounds; with `<10m` left in an active round, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers with evidence, failures and limits; separate integrated and candidate results in `docs/status.md`. Report reach vs. correctness, retained/replaced work, tests/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
