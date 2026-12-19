# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Pursue this one goal continuously within the bounded DSH session; stay in the designated candidate.

## Start with the reached execution path

1. Check branch, HEAD and edits (`git status --short --branch && git log --oneline -5 --first-parent`). If HEAD is ahead of `docs/status.md`, run `git show --stat HEAD`, trust the worktree and refresh `docs/status.md` at the first checkpoint. Read the UTC deadline from `<goal_round>` (never `cat /goal` or dump env); run `date -u` at most once before a new capability/trace if `time-context` is stale.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 70`), then ONLY the active frontier dossier under `docs/knowledge/`. Read [`docs/knowledge/renderer/live-seams.md`](docs/knowledge/renderer/live-seams.md) before paging large renderer files (`eu4_metal_live.mm`, `metal_live_adapter.*`, `backend.*`, `workload.h`). The isolated store holds only the starting snapshot and checkpoints (`AGENTS.md`, `docs/budget.md`, `docs/assessment/`, `docs/plans/` are excluded). Dossier notes on unmerged candidates are ABI/design notes only—never hunt for missing branches or read future dossiers or historical docs (`e3-exclusive-live-boundary.md`, `metal-init-interface.md`, `docs/status-history.md`) until needed.
3. Work **one frontier capability at a time** on the earliest consequential discrepancy, failure, GL dependency or unsupported op in exclusive Metal. State the question and inspect the smallest evidence that settles it; run the current artifact when existing evidence cannot.

### Tool discipline and quick reference

- Use native `read` (`offset`/`limit` ≤ 300; capped at 300 lines / 16 KiB), `grep` (`renderer/`, `validation/`, `tests/`, `docs/knowledge/`), `glob` and `edit`. **Never** use `bash` `cat`/`sed`/`head`/`tail`/`find`/`ls`/`grep` on repo files or `python3` heredoc edits; ignore host logs (`~/Documents/.../logs/`, `~/Library/Logs/DiagnosticReports/`). Reserve `bash` for builds, tests, read-only Git, GL `tools.capture prepare` and `nm`/`objdump`/`shasum`.
- **Batch 3–6 read-only calls in parallel** (`read`, `grep`, `eu4_research`, `eu4_inspect`). Skip `README.md`, `tools/capture.py`, `tools/trace.py`, `dsh/plugin/tools.js` and `dsh/README.md` unless a tool fails (`eu4_trace`/`eu4_capture` run from integration).
- **Build & controls:** Fresh configure+build: `cmake -S . -B .build/arm64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Release && cmake --build .build/arm64` (same for `x86_64`; incremental: `cmake --build .build/arm64 && cmake --build .build/x86_64`). Run `./.build/{arm64,x86_64}/eu4-live-host` and `python3.14 -m unittest <module.Class>`. **Run `python3.14 -m unittest tests.test_trace` after editing `validation/function_compare.py` BEFORE calling `eu4_live_compare`.** If `arm64` passes and `x86_64` hits SIGSEGV, rerun once (Rosetta/CA flake).
- **Metal continuation:** `eu4_capture` `{"mode":"metal-live","prepared_association":"evidence:e3b-consolidated-association"}` (`observed_boundary` reports `ops_executed`, `caller_rva`, `boundary_reason`).
- **`eu4_inspect`:** workloads, `dsh-trace-*`, `dsh-metal-*` (or `/metal-live`) and prepared associations; omit `input` for newest-first inventory. `evidence:<path>` is relative to `$EU4_EVIDENCE_ROOT/research/` (omit leading `research/`; `workloads/` is protected).
- **`eu4_trace`:** `gl` omits `replacement`/`site`; `gl-live` takes `replacement`+`site`; `metal-live` takes `replacement`+`prepared_association`. Use `count > 1` for sequential invocations instead of N separate 46s launches (`invocations_summary`). Pre-window init uses zero-window probes. Reuse retained `gl` traces when selectors match; never treat prior-branch `gl-live`/`metal-live` traces as current-worktree evidence.
- **`eu4_live_compare`:** optional `reference_invocation` + `candidate_invocation` pair init-shifted post-init calls with identical `caller_rva`.
- **`eu4_research`:** `resolve` interior callsites before `decompile` (`limit: 4000`); quote FTS5 phrases with punctuation.

## Investigate, choose the boundary, continue

- **O** is original GL (primary authority); **G** is reconstructed GL (trusted in qualified scope); **M** is exclusive Metal (starts, renders and shuts down without GL/fallback/interop; traps/interception are migration instruments only).
- Check **inputs at entry** before blaming a setter (`eu4_live_compare` `input_differences` and earlier regions; missing values never prove equality). Trace upstream through writers/callers/readers; verify ambiguous origins at runtime.
- Use `eu4_research` for Ghidra pseudocode (`resolve`, `decompile`, selective `callers`/`callees`), inspect the pinned binary for missing static data (limit disassembly to ABI/control-flow/patch/layout gaps), and use `eu4_emulate` for supplementary CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Decide retention first: keep backend-independent CPU work unchanged (including GL token stores), record why and verify M continuation; never invent substitutes. Prefer `_Gfx*`, compare retention vs. substitution over object lifetime, preserve ABI/layout/identities/effects, and reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and GL effects with authentic O and static research.
2. Implement/reuse faithful G and prove dispatch/ownership without delegating claimed effects (**never call original EU4 entry/helper RVAs via `g_image_base + rva`**, e.g. `SShaderOpenGL::SetAll`; issue GL/GLEW or GL backend calls directly). CPU effects need no artificial draw.
3. **Run and evaluate authentic O/G before reading, implementing, building or tracing M.** During O→G, read ONLY `docs/status.md`, the active dossier, `renderer/live/eu4_gl_live.cpp` and `validation/function_compare.py`; defer Metal/backend files until `gl` vs `gl-live` traces and `eu4_live_compare` resolve errors and gaps.
4. Implement/reuse native M (read `live-seams.md` first). Verify exclusive init/dispatch; establish G/M and O/M over the same scope, record limits/regressions, and keep qualification separate. Never hardcode per-shader MSL variants by SHA-256 in `backend.mm` to chase `_GfxLinkShader`; follow O→G→M (dynamic GLSL→MSL needs x86-64 static `glslang`+`SPIRV-Cross` linkage—report a prerequisite blocker if absent).
5. Resume authentic M across guards, experiments, tooling fixes, reconstructions and consolidations. No per-function campaign or backlog.

Earlier exploratory M needs a concrete question unsuited to normal order: record why, mark experimental, and return to missing G work. Frontier reach alone never proves correctness.

## Keep the evidence and implementation faithful

- Use `eu4_*` tools. Bind identity to executable, entry RVA, observed frame, module and normalized export; preserve signatures/qualifiers; reject overload/namespace mismatches.
- Keep static, emulated, original, synthetic, candidate and diagnostic tiers distinct. Compare corresponding frames and state/resources/submissions beyond pixels. Incomparable is never exact. Never invent defaults, substitute candidate data, hide discrepancies or claim partial support.
- Preserve artifact identities, provenance and order; distinguish observed build, dirty state, current binary and checkpoint; reacquire after consequential edits.
- Follow [architecture](docs/architecture.md#owners): live/replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; resource identity separate from pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and live shader compilation.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, fix wrong constants/offsets in `renderer/engine/*.hpp`, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only**—no budget checks, LOC pauses or per-round census.
- Read targets before editing; check diffs; preserve exit status (`&&`, `pipefail`); collect jobs; build both architectures before controls/suites; run proportionate positive/negative checks (unit/host controls, authentic differentials for rendering/live changes, qualification at milestones); never weaken tests; write only to admitted outputs/scratch.
- Only a separate approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate (name revision/corpus; missing mandatory results prevent pass; never supply protected expectations or present candidate checks as qualification).

## Authority and live safety

Choose experiments, selectors, artifacts, tests and consolidation within the envelope; routine O/G/M launches need no per-run approval unless restricted. Edits grant no permissions; every run requires technical admission.

Use only the admitted live path. State question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures.

Preserve installation lease, owned-process cleanup, display/focus isolation and settings restoration. Keep physical display primary and the 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard enabled. Refuse/terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/ownership/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion, merge or scope changes. Native `glslang`+`SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval.

## Checkpoint and settle

- **Checkpoint on milestones:** DSH checkpoints only at `turn/end`. Split large capabilities: checkpoint after verified O/G and after verified M + capture. Update dossier and `docs/status.md`, then end without tool calls.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Keep instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Correct malformed requests, candidate Python errors and scientific mismatches. **Stop immediately on operational failure** (missing/crashing trusted tools, missing prerequisites, sandbox denial, failed/unsettled launch/restoration) with no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, failure, state, launch record and trace path.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops starting rounds at `<10m` remaining (after checkpointing). With `>=10m` left, ending a round starts the next—never emit empty "stopping" rounds; with `<10m` left, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers (evidence/failures/limits) and `docs/status.md` (integrated vs. candidate). Report reach vs. correctness, retained/replaced work, checks/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
