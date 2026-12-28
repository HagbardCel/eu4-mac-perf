# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Resume the same isolated candidate each window (incl. unmerged experiments); reuse scoped evidence/code. Expiry/checkpoints trigger no PR, review or qualification.

## Start with the reached execution path

1. Check branch, HEAD and pending edits; use the UTC deadline in `<goal_round>`.
2. Read the first 14 lines of [`docs/status.md`](docs/status.md#migration-orientation) (checkpoint, open question, latest comparison, dossier, required evidence), the linked dossier section and immediate seam code; check latest commit if it leads status. Expand context only when blocked.
3. Resume the active investigation or open `eu4_progress` on the earliest material gap. Use `depend` for an evidenced prerequisite or `defer` (`id`, `reason`, `dossier`) at a documented limit. Use later-frame discrepancies to guide investigation.

### Immediate tools

- Batch 3–6 independent reads/searches/comparisons per step (≤ 400 lines, 24 KiB). Use native `read`/`grep`/`glob` with tight ranges—avoid `bash` (`sed`/`cat`/`grep`/`rg`/`git show` of harness commits) for reading files (hits 3,000-token spill cap, speeds compaction); reserve `bash` for builds, tests, git status/diff, hashes and binary/evidence inspection.
- [Build both Release architectures](README.md#build); run both `eu4-live-host` controls and focused tests (`tests.test_trace` for contract edits). Retry x86-64 once after Rosetta/CA SIGSEGV if arm64 passes.
- For GL `eu4_replay` >16 draws, pass `observations` (e.g. `["<op>:<target>"]`); >16 unscheduled draws fail. For multi-submission or partial-clear `metal-live` captures past startup uploads, pass `"max_bytes": 2147483648` if needed. Prefer numeric `eu4_compare` over `read_image` loops unless diagnosing spatial artifacts.
- Authentic O (`b3d38876…`) is immutable: **reuse matching retained O traces/captures (`dsh-trace-*`/`dsh-capture-*`)** instead of re-running `mode="gl"`. Do not re-trace settled CPU scopes unless changed—prioritize the open rendering frontier. For Metal-only refactors of settled functions, cover every affected material effect and applicable O/G/M requirement with representative invocations plus `eu4-live-host` controls.
- Use `eu4_inspect` for retained evidence; pair O/G/M with `present_indices` and independent O runs for stability ([examples](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability)).
- Resolve interior callsites before decompiling; omit `out` for routine research/reviewed compares; log verified tables/offsets in dossiers.

## Investigate, choose the boundary, continue

- **O** = original GL (primary authority); **G** = reconstructed GL (trusted in qualified scope); **M** = exclusive Metal (no GL/fallback/interop; traps/interception are migration-only).
- Check **inputs at entry** before blaming a setter (`input_differences` and earlier regions; missing values never prove equality). Trace upstream writers/callers/readers; verify ambiguous origins at runtime.
- Use `eu4_research` (`resolve`, `decompile`, selective `callers`/`callees`), pinned binary for ABI/control-flow/patch/layout gaps, and `eu4_emulate` (when mounted) for CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Decide retention first: keep backend-independent CPU work unchanged (incl. GL token stores), record why and verify M continuation. Prefer `_Gfx*`, compare retention vs. substitution over object lifetime, preserve ABI/layout/identities/effects, reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and GL effects via O and static research.
2. Implement/reuse faithful G and prove dispatch/ownership without delegating claimed effects (**never call original EU4 RVAs via `g_image_base + rva`**, e.g. `SShaderOpenGL::SetAll`; issue GL/GLEW or GL backend calls directly). CPU effects need no artificial draw.
3. **Evaluate authentic O/G and call `eu4_progress advance` before normal M work.** Add one `LiveContract` to `LIVE_CONTRACTS` in `validation/function_compare.py`, reusing shared observation helpers and fixtures; record a material negative comparison (`control: true`) and pass its ID in `controls` on the exact candidate comparison.
4. Continue G until rendering effects are established. For M, implement/reuse native M (read `live-seams.md` first), verify exclusive dispatch and compare G/M and O/M over the same observations. Log limits/regressions; `eu4_progress settle` with dossier before opening the next question. Never hardcode MSL by shader digest.
5. After a consequential edit, call `eu4_progress advance` with `changed` and `reason`, collect fresh observations/comparisons, then call `advance` with ID alone.

### GPU effect scope

CPU uses `invocations`; GPU effects use `effect_occurrences`
(`invocation_kind:"effect"`). Frames: `0x15ea6cb`/`presented-frame-pixels`;
resolve: `0x15ece13`/`resolve-destination-pixels`; clear: `0x15ea552`/
`clear-target-pixels`. Example `{entry:"0x15ea6cb",caller:"0x149db0e",effect_occurrences:{gl:1,"gl-live":1,"metal-live":1}}`.
Exact O/G permits `advance`; exact G/M and O/M are required before `settle`.
`incomparable`/`unsupported` are diagnostic; use
`reason`/`supersedes`.

Name each effect's validation level.

| Level | Evidence |
| --- | --- |
| CPU transition equality | Equivalent observed CPU-side effects |
| GL operation equality | Equivalent observed OpenGL operations |
| GPU resource equality | Equivalent observed contents of the relevant resource |
| Frame equality | Full-frame pixel equality in a corresponding presentation |

A claim about rendered output requires direct resource/frame observation. Keep exact resolve argument/header results while destination contents remain open via a supplemental effect/controls. Masked agreement applies to reported pixels. Advance cumulative rendering alongside local reconstruction.

Exercise cumulative G after material rendering changes, coherent sequences, divergence fixes and newly reproducible situations: check O/O stability, compare pixels/effects, trace earliest divergence, fix G and re-verify. Incidental CPU-only edits need no new frame.

Consecutive sessions may focus on G; carry open questions/M obligations in dossiers. Advance, settle and defer only when scientific conditions hold. Earlier exploratory M needs a concrete question unsuited to normal order: record why, mark experimental, return to missing G work. Frontier reach never proves correctness.

## Keep the evidence and implementation faithful

- Use `eu4_*` tools. Bind executable, entry RVA, frame, module and normalized export; preserve signatures/qualifiers; reject overload/namespace mismatches.
- Keep static, emulated, original, synthetic, candidate and diagnostic tiers distinct. Compare corresponding frames and state/resources/submissions beyond pixels. Incomparable is never exact; never invent defaults, substitute candidate data, hide discrepancies or claim partial support.
- Preserve provenance, order and build/dirty/checkpoint distinctions; reacquire after consequential edits.
- Follow [architecture](docs/architecture.md#owners): live/replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; separate resource identity from pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and live shader compilation.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, fix constants/offsets in `renderer/engine/*.hpp`, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only**—no budget checks or LOC pauses.
- Read before editing; check diffs; preserve exit status (`&&`, `pipefail`); collect jobs; build both archs before controls/suites; run proportionate positive/negative checks; never weaken tests; write only to admitted outputs/scratch.
- Only an approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate (`eu4_qualify` checks `ALLOWLIST` vs. pinned `TRUSTED_ABI`: `renderer/engine/{function_adapters,gfx_draw,gfx_force_wireframe,gfx_set_constant_buffer}.hpp`, `renderer/{gl,metal}/backend.h`, `tools/workload_view.py`). Note legitimate ABI extensions in the dossier instead of blind `eu4_qualify`; **never revert reconciled `TRUSTED_ABI` files to chase a stale validator** (log the gap once and continue). Name revision/corpus; missing mandatory results prevent pass; never present candidate checks as qualification.

## Authority and live safety

Choose experiments within the envelope; routine O/G/M launches need no per-run approval unless restricted. Edits grant no permissions; every run needs admission. Use only the admitted live path; state question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures.

- Preserve lease, cleanup, display/focus isolation and settings restoration. Keep physical display primary and 1728×1117 window on BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard. Refuse/terminate on isolation failure; never activate EU4, send global input, fall back to foreground or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion or merge (extending candidate `renderer/live/*` and `LIVE_CONTRACTS` with negative controls needs no approval; native `glslang`+`SPIRV-Cross` with `flip_v_mask` is approved).

## Checkpoint and settle

- DSH checkpoints changed rounds at `turn/end` (incl. unfinished work). Before round end, **replace** the candidate summary in `docs/status.md` (≤ 70 lines) with checkpoint, open question, latest comparison, dossier and required evidence in the opening block; log artifact IDs, caller, pairing, observed/open effects, provenance, exclusions and next comparison in the dossier.
- Work through scientific difficulties (`input_differences`, unverified branches, O/M state, clean builds); no filler rounds or blind qualification. DSH owns continuation/history/checkpoints—never stage, commit, pull, switch branches, merge or chase integration changes; never edit auto-loaded instructions.
- Fix malformed requests, candidate Python errors and scientific mismatches. **Stop immediately on operational failure** (incl. unsettled restoration); continue through authenticated G domain refusals (`operational.ok: true`). On operational stop, report tool, request, failure, state and evidence; no shell substitutes, offline fallback or retries.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops new rounds at `<10m` left. With `>=10m` left, ending starts the next round—never emit empty "stopping" rounds; at `<10m`, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers and `docs/status.md` (integrated vs. candidate). Report registered G sites, local O/G comparisons, cumulative sites, exact O/G scope, discrepancies, separate M reach/correctness, retained/replaced work, checks/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
