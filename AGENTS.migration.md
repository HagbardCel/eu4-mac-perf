# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Resume the same isolated candidate each window; reuse scoped evidence/code. Expiry/checkpoints trigger no PR, review or qualification.

## Current priority

Reach gameplay first, then investigate one scene/frame or target and one fallback on matched inputs. Preflight two original GL launches via the pinned save route; otherwise use replay of `evidence:dsh-capture-wmqm7sic/acquisition` (op 1/op 20), scoped to replay.

## Start with the reached execution path

1. Check branch, HEAD, edits, UTC deadline in `<goal_round>`.
2. Read lines 1–14 of [`docs/status.md`](docs/status.md#migration-orientation), linked dossier, and immediate seam code.
3. Call `eu4_progress` `{"action":"status"}` (never probe `~/.local/share/eu4-dsh/`), then resume/open the earliest material gap; use `depend` for prerequisites or `defer` (`id`, `reason`, `dossier`) at limits.

### Immediate tools

- Batch reads/searches (≤400 lines, 24 KiB) with native `read`/`grep`/`glob`, not `bash` `ls`/`grep`/`sed`/`cat`/`tail` or Python on workspace/research (`eu4_inspect`). Under Seatbelt use `.build/<dir>` or `mktemp -d "$TMPDIR/..."`.
- Build both Release archs; run both `eu4-live-host` controls and `tests.test_trace`. Retry x86-64 once after Rosetta/CA SIGSEGV if arm64 passes.
- GL `eu4_replay` >16 draws needs `observations`; omit `max_bytes: 2147483648` unless `byte_limit` needs it; prefer numeric `eu4_compare` over `read_image` loops.
- Preserve historical evidence. Authentic O (`b3d38876…`) is immutable: **reuse O** and original traces with required witness; refresh only candidate traces/comparisons needed to restore applicable proof. M-only refactors check affected effects + `eu4-live-host`.
- Pair O/G/M with `present_indices` and independent O runs; use `eu4_inspect` (`kind`/`mode`/`function`/`caller_rva`; captures include `direct_*` and bounded `workload`); `evidence:` on both `eu4_compare` sides runs `--reviewed-frames` ([examples](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability)).
- Resolve interior callsites before decompiling; omit `out` for routine research/compares. `eu4_progress status` reconciles when idle (`applicable`/`applicable_reason`/`rejection_reasons`).

## Investigate, choose the boundary, continue

- **O** = original GL (primary authority); **G** = reconstructed GL (trusted in qualified scope); **M** = exclusive Metal (no GL/fallback/interop; traps/interception are migration-only).
- Check **inputs at entry** before blaming a setter (`input_differences` and earlier regions; missing values never prove equality). Trace upstream writers/callers/readers; verify ambiguous origins at runtime.
- Use `eu4_research` (`resolve`, `decompile`, selective `callers`/`callees`), the pinned binary for ABI/control-flow/patch/layout gaps, and `eu4_emulate` (when mounted) for CPU checks ([method](docs/architecture.md#original-function-research-method)).
- Decide retention first: keep backend-independent CPU work unchanged (incl. GL token stores), record why and verify M continuation. Prefer `_Gfx*`, compare retention vs. substitution over lifetime, preserve ABI/layout/identities/effects, and reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow strict global O → G → M

**G-first priority:** Metal progresses **only** where corresponding G is implemented and O/G-validated. While M exceeds reconstructed/O-G-validated G—or material O/G/cumulative gaps remain—closing G gaps precedes extending M or sweeping trivial caller variants of settled functions.

G coverage levels (offline GL replay of O ≠ live G reconstruction): static RE, live G in `eu4_gl_live.cpp`, verified O/G equivalence. For M-only functions, reconstruct GL-dependent behavior in G, reuse shared CPU logic, retain/verify backend-independent code, or document Metal host boundaries; prioritize reached functions and existing G gaps.

Mixed functions cover replaced portions; related functions can share a capability if each is evidenced.

1. Recover semantics, ABI, state, resources and GL effects via O and static research.
2. Implement faithful G without delegating claimed effects (**never call original EU4 RVAs via `g_image_base + rva`**). CPU effects need no artificial draw.
3. **Evaluate O/G and `eu4_progress advance` before normal M work.** Add one `LiveContract` in `validation/function_compare.py` with a material negative control (`control: true`, passed in `controls`), using the [negative-control recipe](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).
4. For G-only work, settle with `og_only: true` (`correspondence: "og"`). Historical correspondence, proof applicability and pending obligations are distinct: stale settlements do **not** reopen or block new G work; log pending M or revalidation obligations in dossiers/`docs/status.md` (single slot; valid latest ≠ mission complete). For O/G/M, verify M dispatch (`live-seams.md`), compare G/M and O/M, and `settle` with `dossier`. Never hardcode MSL by digest.
5. After consequential edits, call `advance` with `changed`+`reason`, re-compare, then `advance` with ID alone.

Normal Metal acquisitions use direct `mode` and must match active `stage: "metal"` scope; `explore` is for existing-Metal or prepared-Metal diagnostics only—never bypass O/G prerequisites or settlement.

### GPU effect scope

CPU uses `invocations`; GPU effects use `effect_occurrences`
(`invocation_kind:"effect"`). Frames: `0x15ea6cb`/`presented-frame-pixels`;
resolve: `0x15ece13`/`resolve-destination-pixels`; clear: `0x15ea552`/
`clear-target-pixels` (admits 1×/4× full-color clears; establishes resolved color-pixel correspondence, not per-sample or depth/stencil contents). Example `{entry:"0x15ea6cb",caller:"0x149db0e",effect_occurrences:{gl:1,"gl-live":1,"metal-live":1}}`.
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

Exercise cumulative G (`eu4_capture` `mode:"gl-live"`, `site:"all"`) after batches of new G sites, rendering changes, divergence fixes and new situations: check O/O stability, compare pixels/effects, fix earliest divergence and re-verify.

Consecutive sessions may focus on G; carry open M obligations in dossiers. Advance, settle and defer only when scientific conditions hold. Exploratory M needs a concrete question unsuited to normal order: record why, mark experimental, return to missing G work. Frontier reach never proves correctness.

## Keep the evidence and implementation faithful

- Use `eu4_*` tools. Bind executable, entry RVA, frame, module and normalized export; preserve signatures/qualifiers and reject overload/namespace mismatches.
- Keep static, emulated, original, synthetic, candidate and diagnostic tiers distinct. Compare corresponding frames and state/resources/submissions beyond pixels. Incomparable is never exact; never invent defaults, substitute candidate data, hide discrepancies or claim partial support.
- Preserve provenance, order and build/dirty/checkpoint distinctions; reacquire after consequential edits.
- Follow [architecture](docs/architecture.md#owners): live/replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; separate resource identity from pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and live shader compilation.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, fix constants/offsets in `renderer/engine/*.hpp`, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only**; no budget checks or LOC pauses.
- Read before editing; check diffs; preserve exit status (`&&`, `pipefail`); collect jobs; build both archs before controls/suites; run proportionate positive/negative checks; never weaken tests; write only to admitted outputs/scratch.
- Only an approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate (`eu4_qualify` vs. pinned `TRUSTED_ABI`; respect `validatorDrift`, never revert reconciled headers to chase a stale validator). Name revision/corpus; missing mandatory results prevent pass.

## Authority and live safety

Choose experiments within the envelope; routine O/G/M launches need no per-run approval unless restricted. Edits grant no permissions; every run needs admission. Use only the admitted live path; state question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures.

- Preserve lease, cleanup, display/focus isolation and settings restoration. Keep physical display primary and 1728×1117 window on BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard. Refuse/terminate on isolation failure; never activate EU4, send global input, fall back to foreground or move unrelated windows.

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion or merge (extending candidate `renderer/live/*` and `LIVE_CONTRACTS` with negative controls needs no approval; native `glslang`+`SPIRV-Cross` with `flip_v_mask` is approved).

## Checkpoint and settle

- DSH checkpoints changed rounds at `turn/end`. Keep `docs/status.md` compact (≤ 70 lines), updated after every settlement or consequential edit with checkpoint, open question, latest comparison, dossier and required evidence first; keep dossiers concise with shared descriptions and compact evidence tables.
- Work through scientific difficulties (`input_differences`, unverified branches, O/M state, clean builds); no filler rounds or blind qualification. DSH owns continuation/checkpoints—never stage, commit, pull, switch branches, merge or edit auto-loaded instructions.
- Fix malformed requests and candidate Python errors. Continue through scientific mismatches and authenticated G refusals (`operational.ok: true`). The trusted display guard may retry preflight once. **Stop on terminal operational failure**, including unsettled restoration. Report tool, request, failure, state and evidence. No live-tool retries or shell or offline fallback.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops new rounds at `<10m` left. With `>=10m`, never emit empty "stopping" rounds; at `<10m`, checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Report registered G sites, O/G comparisons, cumulative sites, exact O/G scope, discrepancies, M reach/correctness, retained/replaced work, checks/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
