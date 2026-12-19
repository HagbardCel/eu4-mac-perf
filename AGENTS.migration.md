# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Pursue this goal continuously within the bounded DSH session in the designated candidate.

## Start with the reached execution path

1. Check branch/HEAD/edits (`git status --short --branch && git log --oneline -5 --first-parent`). If HEAD leads `docs/status.md`, run `git show --stat HEAD`, trust the worktree and refresh `docs/status.md` at checkpoint. Read UTC deadline from `<goal_round>` (never `cat /goal` or dump env); run `date -u` at most once before a new capability/trace if `time-context` is stale.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 70`), then ONLY the active frontier dossier under `docs/knowledge/`. Read [`docs/knowledge/renderer/live-seams.md`](docs/knowledge/renderer/live-seams.md) before paging large renderer files (`eu4_metal_live.mm`, `metal_live_adapter.*`, `backend.*`, `workload.h`). Isolated store holds only the anchor and checkpoints (`AGENTS.md`, `docs/{budget.md,assessment/,plans/}` excluded). Unmerged-candidate dossier notes are ABI/design notes only—never hunt missing branches or read future/historical docs (`e3-exclusive-live-boundary.md`, `metal-init-interface.md`, `docs/status-history.md`) until needed.
3. Work **one frontier capability at a time** on the earliest consequential discrepancy, failure, GL dependency or unsupported op in exclusive Metal. State the question and inspect the smallest evidence that settles it; run the current artifact when existing evidence cannot.

### Tool discipline and quick reference

- Native `read` (`offset`/`limit` ≤ 400; 24 KiB cap; DSH spill files are readable via `read`/`grep`), `grep` (`renderer/`, `validation/`, `tests/`, `docs/knowledge/`), `glob`, `edit`. **Never** use `bash` `cat`/`sed`/`head`/`tail`/`find`/`ls`/`grep` on repo files or `python3` heredoc edits; ignore host logs. Reserve `bash` for builds, tests, read-only Git, GL `tools.capture prepare`, `shasum`, and `PATH` `llvm-objdump`/`nm`/`otool` (never `xcrun` or `/usr/bin/objdump`; VA `0x100000000 + rva`, no `--x86-64`).
- **Batch 3–6 read-only calls in parallel.** Skip `README.md`, `tools/{capture,trace}.py`, `dsh/plugin/tools.js`, `dsh/README.md` unless a tool fails.
- **Build & controls:** Fresh: `cmake -S . -B .build/arm64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Release && cmake --build .build/arm64` (same `x86_64`; incremental: `cmake --build .build/arm64 && cmake --build .build/x86_64`). Run `./.build/{arm64,x86_64}/eu4-live-host` and `python3.14 -m unittest <module.Class>`. **Run `python3.14 -m unittest tests.test_trace` after editing `validation/function_compare.py` BEFORE `eu4_live_compare`.** If `arm64` passes and `x86_64` hits SIGSEGV, rerun once (Rosetta/CA flake).
- **Metal continuation:** `eu4_capture` `{"mode":"metal-live","prepared_association":"evidence:e3b-consolidated-association"}` (`observed_boundary`: `ops_executed`, `caller_rva`, `boundary_reason`).
- **`eu4_inspect`:** workloads, `dsh-trace-*`, `dsh-metal-*` (`/metal-live`), prepared associations; omit `input` for newest-first list (`evidence:<path>` relative to `$EU4_EVIDENCE_ROOT/research/`; `workloads/` protected).
- **`eu4_trace`:** `gl` omits `replacement`/`site`; `gl-live` takes `replacement`+`site`; `metal-live` takes `replacement`+`prepared_association`. Check dossier limits/notes (init-shifted indices, table caps) before 46s traces; use `count > 1` for sequential calls (`invocations_summary`). Pre-window init uses zero-window probes. Reuse matching `gl` traces; never cite prior-branch `gl-live`/`metal-live` traces for the current worktree.
- **`eu4_live_compare`:** `reference_invocation`+`candidate_invocation` pair shifted post-init calls with matching `caller_rva`.
- **`eu4_research`:** `resolve` interior callsites before `decompile` (`limit: 4000`); quote FTS5 phrases with punctuation.

## Investigate, choose the boundary, continue

- **O** = original GL (primary authority); **G** = reconstructed GL (trusted in qualified scope); **M** = exclusive Metal (no GL/fallback/interop; traps/interception are migration-only).
- Check **inputs at entry** before blaming a setter (`input_differences` and earlier regions; missing values never prove equality). Trace upstream writers/callers/readers; verify ambiguous origins at runtime.
- Use `eu4_research` (`resolve`, `decompile`, selective `callers`/`callees`), pinned binary for ABI/control-flow/patch/layout gaps, `eu4_emulate` for CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Decide retention first: keep backend-independent CPU work unchanged (including GL token stores), record why and verify M continuation. Prefer `_Gfx*`, compare retention vs. substitution over object lifetime, preserve ABI/layout/identities/effects, reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and GL effects via authentic O and static research.
2. Implement/reuse faithful G and prove dispatch/ownership without delegating claimed effects (**never call original EU4 RVAs via `g_image_base + rva`**, e.g. `SShaderOpenGL::SetAll`; issue GL/GLEW or GL backend calls directly). CPU effects need no artificial draw.
3. **Run and evaluate authentic O/G before reading, implementing, building or tracing M.** During O→G, read ONLY `docs/status.md`, active dossier, `renderer/live/eu4_gl_live.cpp` and `validation/function_compare.py`; defer Metal/backend files until `gl` vs `gl-live` traces and `eu4_live_compare` pass.
4. Implement/reuse native M (read `live-seams.md` first). Verify exclusive init/dispatch; establish G/M and O/M over the same scope, record limits/regressions, keep qualification separate. Never hardcode per-shader MSL by SHA-256 in `backend.mm` for `_GfxLinkShader` (dynamic GLSL→MSL needs x86-64 static `glslang`+`SPIRV-Cross`—pivot to unblocked work if absent).
5. Resume authentic M across guards, experiments, tooling fixes, reconstructions and consolidations. No per-function backlog.

Earlier exploratory M needs a concrete question unsuited to normal order: record why, mark experimental, return to missing G work. Frontier reach never proves correctness.

## Keep the evidence and implementation faithful

- Use `eu4_*` tools. Bind executable, entry RVA, frame, module and normalized export; preserve signatures/qualifiers; reject overload/namespace mismatches.
- Keep static, emulated, original, synthetic, candidate and diagnostic tiers distinct. Compare corresponding frames and state/resources/submissions beyond pixels. Incomparable is never exact; never invent defaults, substitute candidate data, hide discrepancies or claim partial support.
- Preserve provenance, order and build/dirty/checkpoint distinctions; reacquire after consequential edits.
- Follow [architecture](docs/architecture.md#owners): live/replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; separate resource identity from pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and live shader compilation.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, fix constants/offsets in `renderer/engine/*.hpp`, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only**—no budget checks or LOC pauses.
- Read before editing; check diffs; preserve exit status (`&&`, `pipefail`); collect jobs; build both archs before controls/suites; run proportionate positive/negative checks; never weaken tests; write only to admitted outputs/scratch.
- Only an approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate (`eu4_qualify` checks offline `ALLOWLIST` vs. pinned `TRUSTED_ABI`: `renderer/engine/{function_adapters,gfx_draw,gfx_force_wireframe,gfx_set_constant_buffer}.hpp`, `renderer/{gl,metal}/backend.h`, `tools/workload_view.py`). If a candidate legitimately extends one, note the validator update in the dossier instead of blind `eu4_qualify`. Name revision/corpus; missing mandatory results prevent pass; never present candidate checks as qualification.

## Authority and live safety

Choose experiments, selectors, artifacts, tests and consolidation within the envelope; routine O/G/M launches need no per-run approval unless restricted. Edits grant no permissions; every run needs admission. Use only the admitted live path; state question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures.

Preserve lease, owned-process cleanup, display/focus isolation and settings restoration. Keep physical display primary and 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard enabled. Refuse/terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/ownership/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion, merge or scope changes. Native `glslang`+`SPIRV-Cross` linkage with `flip_v_mask` has standing approval.

## Checkpoint and settle

- **Checkpoint on milestones:** DSH checkpoints at `turn/end`. **Always** split large capabilities (>2 source files or >300 LOC, e.g. `_GfxDraw`, `_GfxLinkShader`): checkpoint after verified O/G, then after verified M + capture. Update dossier and `docs/status.md`, then end without tool calls.
- **On a host prerequisite blocker** (e.g. missing x86-64 static `glslang`+`SPIRV-Cross`), never emit docs-only filler rounds or blind `eu4_qualify`. Pivot to unblocked correctness work on reached execution: (1) first-frame rendered/presented pixel readback & O/M comparison, (2) open `input_differences` (e.g. `master+0xa8`/`sampler+0x14` anisotropy), (3) unverified branches or clean-commit rechecks. Mark blocked only when no meaningful unblocked work remains.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Put instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Fix malformed requests, candidate Python errors and scientific mismatches. **Stop immediately on operational failure** (missing/crashing trusted tools, missing prerequisites, sandbox denial, failed/unsettled launch/restoration)—no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, failure, state, launch record and trace path.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops new rounds at `<10m` left (after checkpointing). With `>=10m` left, ending starts the next round—never emit empty "stopping" rounds; at `<10m`, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers and `docs/status.md` (integrated vs. candidate). Report reach vs. correctness, retained/replaced work, checks/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
