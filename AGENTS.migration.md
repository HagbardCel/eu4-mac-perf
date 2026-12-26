# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer while preserving compatible original behavior and minimizing complexity. Resume the same isolated candidate each window, including unmerged experiments. Reuse scoped evidence and implementations. Expiry and checkpoints trigger no PR, review or qualification.

## Start with the reached execution path

1. Check branch, HEAD and pending edits. Use the UTC deadline in `<goal_round>`.
2. Read the first 14 lines of [`docs/status.md`](docs/status.md#migration-orientation) for the accepted checkpoint, open question, latest comparison, dossier and evidence needed. Read the linked dossier section and the code at the immediate seam. Check the latest commit if it leads the status page. Expand context when a missing fact blocks the next experiment.
3. Resume the active investigation or open `eu4_progress` on the earliest material evidence gap. Use `depend` for an evidenced prerequisite or `defer` with `id`, `reason` and `dossier` when you reach a documented limit. Use later-frame discrepancies to guide investigation.

### Immediate tools

- Batch 3–6 native reads (≤ 400 lines, 24 KiB each). Use native search and edits. Reserve shell use for builds, tests, read-only Git, capture preparation, hashes, table decoding and binary inspection.
- [Build both Release architectures](README.md#build). Run both `eu4-live-host` controls and focused tests, including `tests.test_trace` for contract changes. Retry x86-64 once after a Rosetta/CA SIGSEGV if arm64 passes.
- Use `eu4_inspect` for retained evidence. Pair O/G/M with the shared `present_indices` selector and use independent O runs for stability. See [capture, comparison and trace examples](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).
- Resolve interior callsites before decompiling. Omit `out` for routine research and reviewed live comparisons. Record verified tables and offsets in the dossier.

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
4. Continue G until the relevant rendering effects are established. When proceeding to M, implement or reuse native M (read `live-seams.md` first). Verify exclusive dispatch and compare G/M and O/M over the same observations. Record limits and regressions. Call `eu4_progress settle` with the dossier reference before opening the next question. Never hardcode MSL by shader digest.
5. After a consequential edit, call `eu4_progress advance` with `changed` and `reason` to invalidate affected evidence. Acquire fresh observations and compare them. Then call `advance` with the investigation ID alone.

### GPU effect scope

CPU uses `invocations`; GPU effects use `effect_occurrences`
(`invocation_kind:"effect"`), not CPU calls. Frames: `0x15ea6cb`/
`presented-frame-pixels`; resolve: `0x15ece13`/`resolve-destination-pixels`.
Example `{entry:"0x15ea6cb",caller:"0x149db0e",effect_occurrences:{gl:1,"gl-live":1,"metal-live":1}}`.
Exact O/G permits `advance`; add exact G/M/O/M and `settle`.
`incomparable`/`unsupported` are diagnostic; resolve discrepancies via
reviewed `reason`/`supersedes`.

Name the validation level for each claimed effect.

| Level | Evidence |
| --- | --- |
| CPU transition equality | Equivalent observed CPU-side effects |
| GL operation equality | Equivalent observed OpenGL operations |
| GPU resource equality | Equivalent observed contents of the relevant resource |
| Frame equality | Full-frame pixel equality in a corresponding presentation |

A claim about rendered output requires direct resource or frame observation.
For example, preserve exact resolve argument and header results while the
destination contents remain open. Add a supplemental effect with its own
evidence requirements and controls so a missing observation leaves that effect
open and the independent results usable. Masked agreement applies to the reported
pixels. Advance the cumulative rendering boundary alongside local reconstruction.

Exercise cumulative G after material rendering changes, newly coherent
sequences, divergence fixes and newly reproducible situations. Establish
correspondence with O/O where needed. Compare pixels and consequential
effects, trace the earliest divergence, correct G and repeat local and
cumulative checks. Incidental CPU-only edits need no new frame.

Consecutive sessions may focus entirely on G. Carry open questions and M
obligations in the dossier. Respect the active-question and full-triangle
rules. Advance, settle and defer only when the scientific conditions hold.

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

Operator approval is required for new enabling subsystems, substantial dependencies, changed execution models, safeguard/sandbox/admission/evidence/qualification/validator/verdict/exactness/tolerance changes, weakened claims, session extension, promotion or merge (extending candidate `renderer/live/*` and `LIVE_CONTRACTS` with negative controls needs no approval; native `glslang`+`SPIRV-Cross` with `flip_v_mask` is approved).

## Checkpoint and settle

- DSH checkpoints changed rounds at `turn/end`, including unfinished work. Scientific stages can change within a round. Before round end, **replace** the candidate summary in `docs/status.md` (≤ 70 lines), with the checkpoint, open question, latest comparison, dossier and required evidence in the opening block. Log artifact IDs, caller, pairing, observed and open effects, comparison provenance, exclusions and next comparison in the dossier.
- Work through scientific difficulties. Investigate `input_differences`, unverified branches, O/M state or clean-build checks. No filler rounds or blind qualification.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Put instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Fix malformed requests, candidate Python errors and scientific mismatches. **Stop immediately on operational failure**, including unsettled restoration. Continue through authenticated G domain refusals with `operational.ok: true`. On an operational stop, report the tool, request, failure, state and evidence. Avoid shell substitutes, offline fallback and retries.
- End normally only on expiry, cancellation, mission-wide blocker or completion. Reconnects never reset the deadline; DSH stops new rounds at `<10m` left (after checkpointing). With `>=10m` left, ending starts the next round—never emit empty "stopping" rounds; at `<10m`, finish and checkpoint for [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers and `docs/status.md` (integrated vs. candidate). Report registered G sites, authentic local O/G comparisons, cumulative installed and exercised sites, exact O/G rendering scope and unresolved discrepancies. Report exclusive M reach and correctness separately. Include retained/replaced work, checks/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
