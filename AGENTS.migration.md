# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Resume the same isolated candidate each window, including unmerged experiments. Reuse scoped evidence and implementations. Expiry and checkpoints trigger no PR, review or qualification.

## Start with the reached execution path

1. Check branch/HEAD/edits (`git status --short --branch && git log --oneline -5 --first-parent`). If HEAD leads `docs/status.md`, run `git show --stat HEAD`, trust the worktree and refresh `docs/status.md` at checkpoint. Read UTC deadline from `<goal_round>` (never `cat /goal` or dump env); run `date -u` at most once before a new trace if stale.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 70`) and the linked dossier section. Use [`live-seams.md`](docs/knowledge/renderer/live-seams.md) to locate a seam, then read only the enclosing function and immediate dependencies. Other branches provide leads only.
3. Use `eu4_progress open` on the earliest material evidence gap with its scope and required effects. Use `depend` for an evidenced prerequisite, then return to the parent. Use later-frame discrepancies to guide investigation.

### Tool discipline and quick reference

- **Native tools only for repo inspection & edits:** Use native `grep`, bounded `read` (`limit` ≤ 400, 24 KiB cap; spill files readable via `read`/`grep`), `glob`, `edit`, `write`. Never use `bash` `cat`/`sed`/`head`/`tail`/`nl`/`find`/`ls`/`grep` on repo files or ad-hoc Python for `dsh-*` metadata (`eu4_inspect` returns it). Reserve `bash` for builds, tests, read-only Git, GL `tools.capture prepare`, `shasum`, table decoding, and `llvm-objdump`/`nm`/`otool` (VA `0x100000000 + rva`).
- **Batch 3–6 read-only calls in parallel.** Skip `README.md`, `tools/{capture,trace}.py`, `dsh/plugin/tools.js`, `dsh/README.md` unless a tool fails.
- **Build & controls:** Fresh: `cmake -S . -B .build/arm64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Release && cmake --build .build/arm64` (same `x86_64`; incremental: `cmake --build .build/arm64 && cmake --build .build/x86_64`). Run `./.build/{arm64,x86_64}/eu4-live-host` and `python3.14 -m unittest <module.Class>` (**run `tests.test_trace` after editing `validation/function_compare.py` before `eu4_live_compare`**). Rerun `x86_64` once on Rosetta/CA SIGSEGV if `arm64` passes.
- **Metal continuation:** After `eu4_progress advance`, use `eu4_capture` `{"mode":"metal-live","prepared_association":"evidence:e3b-consolidated-association"}` (`observed_boundary`: `ops_executed`, `caller_rva`, `boundary_reason`). For exploratory Metal capture or trace, pass the concrete question as `explore`.
- **`eu4_inspect`:** Prefix retained research entries with `evidence:` (`evidence:dsh-{trace,metal,capture}-<id>`, `evidence:e3b-consolidated-association`; never `evidence:research/...` or `evidence:original/...`). Use negative `offset` (e.g. `offset:-10`) for Metal tail events; omit `operation`/`resource`/`program` for non-workloads; omit `input` for newest-first list.
- **`eu4_trace`:** `gl` omits `replacement`/`site`; `gl-live` takes `replacement`+`site`; `metal-live` takes `replacement`+`prepared_association`. Optional `caller_rva` (`0x` return RVA) filters to one caller (`invocation`/`count` select matches, recording global hit IDs; `breakpoint_hit_count`/`caller_match_count` report hit totals; crashes abort promptly). Check dossier limits before traces; use `count > 1` for sequential calls; reuse matching `gl` traces; never credit other branches’ traces.
- **`eu4_live_compare`:** `reference_invocation`+`candidate_invocation` pair shifted post-init calls with matching `caller_rva`.
- **`eu4_research`:** `resolve` interior callsites before `decompile` (`limit: 4000`). Quote FTS5 phrases with punctuation. **Omit `out` on routine lookups**; record verified tables/offsets in the dossier before checkpointing so the next round does not re-decompile them.
- **`eu4_translate`:** Supply an admitted retained workload from `eu4_inspect` (not a historical dir or Metal receipt).
- **Draw control:** `./.build/arm64/eu4-direct-workload --engine-draw-unit --out .build/draw-unit-arm64` (separate out dir for `x86_64`).

## Investigate, choose the boundary, continue

- **O** = original GL (primary authority); **G** = reconstructed GL (trusted in qualified scope); **M** = exclusive Metal (no GL/fallback/interop; traps/interception are migration-only).
- Check **inputs at entry** before blaming a setter (`input_differences` and earlier regions; missing values never prove equality). Trace upstream writers/callers/readers; verify ambiguous origins at runtime.
- Use `eu4_research` (`resolve`, `decompile`, selective `callers`/`callees`), pinned binary for ABI/control-flow/patch/layout gaps, and `eu4_emulate` (when mounted in the session) for CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Decide retention first: keep backend-independent CPU work unchanged (including GL token stores), record why and verify M continuation. Prefer `_Gfx*`, compare retention vs. substitution over object lifetime, preserve ABI/layout/identities/effects, reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and GL effects via authentic O and static research.
2. Implement/reuse faithful G and prove dispatch/ownership without delegating claimed effects (**never call original EU4 RVAs via `g_image_base + rva`**, e.g. `SShaderOpenGL::SetAll`; issue GL/GLEW or GL backend calls directly). CPU effects need no artificial draw.
3. **Evaluate authentic O/G and call `eu4_progress advance` before normal M implementation.** Use shared source, builds and tests as needed. Extend missing contracts in `validation/function_compare.py`. Record a material negative comparison with `control: true` and pass its ID in `controls` on the exact candidate comparison.
4. Implement/reuse native M (read `live-seams.md` first). Verify exclusive dispatch and compare G/M and O/M over the same observations. Record limits and regressions. Call `eu4_progress settle` with the dossier reference before opening the next question. Never hardcode MSL by shader digest.
5. Report consequential edits with `advance`, `changed` and `reason`. Replay applicable retained comparisons after edits or recovery. Reacquire affected observations as needed. Keep independent qualification separate.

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

Choose experiments and tests within the envelope. Routine O/G/M launches need no per-run approval unless restricted. Edits grant no permissions; every run needs admission. Use only the admitted live path; state question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures.

Preserve lease, owned-process cleanup, display/focus isolation and settings restoration. Keep physical display primary and 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard enabled. Refuse/terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/ownership/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion, merge or scope changes. Native `glslang`+`SPIRV-Cross` linkage with `flip_v_mask` has standing approval.

## Checkpoint and settle

- DSH checkpoints changed rounds at `turn/end`, including unfinished work. Scientific stages can change within a round. Before round end, **replace** (don't append) the candidate summary in `docs/status.md` (≤ 70 lines) and log artifact IDs, caller, pairing, observed and open effects, comparison provenance, exclusions and next comparison in the dossier.
- Work through scientific difficulties. Investigate `input_differences`, unverified branches, O/M state or clean-build checks. No filler rounds or blind qualification.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Put instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Fix malformed requests, candidate Python errors and scientific mismatches. **Stop immediately on operational failure** (missing/crashing trusted tools, missing prerequisites, sandbox denial, failed/unsettled launch/restoration)—no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, failure, state, launch record and trace path.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops new rounds at `<10m` left (after checkpointing). With `>=10m` left, ending starts the next round—never emit empty "stopping" rounds; at `<10m`, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers and `docs/status.md` (integrated vs. candidate). Report reach vs. correctness, retained/replaced work, checks/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
