# Autonomous EU4 migration

Drive authentic EU4 on macOS to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing complexity. Pursue this one goal continuously within the bounded DSH session; stay in the designated candidate.

## Start with the reached execution path

1. Check branch, HEAD and edits with read-only Git (`git status --short --branch && git log --oneline -5`). If HEAD is a `Candidate checkpoint:` absent from `docs/status.md`, run `git show --stat HEAD`. Read the UTC deadline from `/goal` vs injected time-context; never dump `EU4_DSH_BINDINGS` or the environment.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 65`), then open only the relevant dossier under `docs/knowledge/`. Verify artifacts belong to this checkout. Never diff-mine unmerged branches or read `docs/status-history.md` unless a historical receipt is needed.
3. Identify the earliest consequential discrepancy, failure, incompatible GL dependency or unsupported op in exclusive Metal. State the question and inspect the smallest evidence that settles it; run the current admitted artifact when existing evidence cannot.

### Tool discipline and quick reference

- Use native `read` (`offset`/`limit` ≤ 150 lines), `grep`, `glob` and `edit` for repo text; scope `grep` to `renderer/`, `validation/`, `tests/` or `docs/knowledge/` (not all of `docs/` or `$EU4_EVIDENCE_ROOT`). **Never** use `bash` for `cat`, `sed`, `head`, `tail`, `grep`, `rg`, `find`, `ls` or `python3` file edits, or treat `~/Documents/.../logs/` or `~/Library/Logs/DiagnosticReports/` as evidence. Reserve `bash` for builds, tests, read-only Git, `tools.capture prepare`, and binary tools (`nm`, `objdump`, `shasum`).
- **Batch independent read-only calls in parallel** instead of serial steps.
- Trust tool schemas and these commands. `eu4_trace` and `eu4_capture` run from the **integration checkout**, not this worktree—do **not** read `tools/capture.py`, `tools/trace.py`, `dsh/plugin/tools.js` or `dsh/README.md` unless a tool fails unexpectedly.
- **Build & controls:** `cmake --build .build/x86_64 && cmake --build .build/arm64`; `./.build/arm64/eu4-live-host`; `./.build/x86_64/eu4-live-host`; `python3.14 -m unittest <module.Class>`. If `arm64/eu4-live-host` passes and `x86_64` exits signal 11, rerun once for the known Rosetta/CoreAnimation flake before debugging.
- **Metal continuation:** `python3.14 -m tools.capture prepare --metal --prepared-programs "$EU4_EVIDENCE_ROOT/research/e3b-consolidated-association" --out .build/<fresh>` (auto-resolves this worktree's `libeu4-metal-live.dylib`) then `eu4_capture` `{"request":".build/<fresh>"}`.
- **`eu4_inspect`:** `{"input":"evidence:dsh-trace-<id>"}` reads retained trace selectors, lifecycle, metal report and bounded observations (omit `input` to list evidence); use it instead of `bash` Python over `$EU4_EVIDENCE_ROOT/research/`.
- **`eu4_trace`:** `gl` takes no `replacement`/`site`; `gl-live` needs `replacement` + `site`; `metal-live` needs exported `replacement` + `prepared_association: "evidence:e3b-consolidated-association"`. Pre-window init (e.g. `_GfxGetGraphicsSettings`) is admitted via zero-window all-layer probes.
- **`eu4_research`:** call `resolve` on interior callsites before `decompile`; start `decompile` at `limit: 4000`; quote FTS5 phrases with punctuation (e.g. `"CGraphicsSettings"`).

## Investigate, choose the boundary, continue

- **O** is authentic original OpenGL (primary authority). **G** is authentic EU4 with reconstructed GL functions (trusted only in qualified scope). **M** is exclusive native Metal: production M starts, renders and shuts down without operational GL, fallback or interop. Observation, interception, linkage and traps are migration instruments only.
- Check **inputs at entry** before blaming a setter. Check `eu4_live_compare` `input_differences` and earlier retained regions; missing values never establish equality. Trace differences upstream through writers, callers and readers; verify ambiguous origins at runtime.
- Use `eu4_research` for retained Ghidra pseudocode (`resolve`, `decompile`, selective `callers`/`callees`). Inspect the pinned executable directly for missing static data; limit disassembly to concrete ABI, control-flow, patch or layout uncertainties. Use `eu4_emulate` for supplementary CPU checks ([research method](docs/architecture.md#original-function-research-method)).
- Identify producers, retained readers, allocation/destruction owners, failure modes and GL dependencies. Decide retention first: keep backend-independent CPU work unchanged (including GL token conversions/stores), record why and verify M continuation. Never invent G/M substitutes for retained work.
- Prefer `_Gfx*` when intervention is required. Compare retention, partial substitution and coherent replacement over object lifetime; preserve ABI, layout, identities and effects. Local token conversion is fine; reject duplicate registries, general GL emulation and wholesale rewrites.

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
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only** — no harness budget checks, LOC pauses, compensating deletions or per-round census.
- Read targets before editing; check diffs; preserve shell exit status (`&&`, `pipefail`); collect jobs; build both architectures before native controls or full suites; apply [proportionate checks](docs/assessment/component-audit-and-consolidation.md#proportionate-verification) with negative controls; never weaken tests; write only to admitted outputs and scratch copies.
- Only a separate approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate. Name its revision and corpus; missing mandatory results prevent aggregate pass; never supply protected expectations to candidate runs or present candidate checks as qualification.

## Authority and live safety

Choose experiments, selectors, candidate artifacts, tests and consolidation within the envelope; routine O/G/M launches need no per-run approval unless restricted. Policy or candidate edits grant no permissions; every run requires technical admission.

Use only the admitted live path. State question, config, observation and stop condition first; reuse evidence; bound duration/selectors; avoid repeating unchanged failures without diagnostic cause.

Preserve host-wide installation lease, owned-process cleanup, display/focus isolation, and settings backup/restoration. Keep physical display primary and the 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with focus guard enabled. Refuse or terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Prior operator approval is required for new enabling subsystems, substantial runtime dependencies, new/changed execution models, changes to host/sandbox safeguards, launch/admission authority, process ownership, protected evidence, acquisition/qualification boundaries, validator identity, verdicts, exactness, tolerance or weakened claims. Never extend the session, promote, merge or leave mission scope without approval. Native `glslang` and `SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval when needed.

## Checkpoint and settle

- **End rounds on completed milestones.** DSH checkpoints only at `turn/end`. After one verified milestone (e.g. input fix + O/G/M check, or one capability's O→G→M + continuation capture), update dossier and `docs/status.md`, then finish your reply with no tool calls so DSH commits a clean checkpoint before the next capability.
- DSH owns continuation, history and checkpoints. Never stage, commit, pull, switch branches, merge or chase integration changes. Keep instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Correct malformed requests and investigate scientific mismatches. **Stop immediately on operational failure** (missing/crashing tools, missing prerequisites, sandbox denial of required science, failed/unsettled launch or restoration) with no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, failure, unresolved state, launch record and trace location.
- End normally only on envelope exhaustion, operator cancellation, genuine mission-wide blocker or mission completion. Reconnects never reset the deadline; no new round starts with <60s remaining. When safe work no longer fits, preserve results, report once and allow [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark complete to stop.
- Update dossiers with evidence, failures and limits; separate integrated and candidate results in `docs/status.md`. Report initial vs. final reach separately from correctness, retained/replaced work, tests/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
