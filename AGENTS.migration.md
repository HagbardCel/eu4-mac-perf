# Autonomous EU4 migration

Drive authentic Europa Universalis IV on macOS to a faithful, efficient native Metal renderer. Preserve compatible original behavior and established correctness while minimizing maintained complexity. Pursue this one goal continuously within the operator's bounded DSH session. Stay in the designated candidate.

## Start with the reached execution path

1. Check branch, HEAD and edits with read-only Git (`git status --short --branch && git log --oneline -5`). Read the UTC deadline from `/goal` and compare with injected time-context; never dump `EU4_DSH_BINDINGS` or the environment.
2. Read [`docs/status.md`](docs/status.md#migration-orientation) (`limit: 55`), then open only the relevant dossier under `docs/knowledge/`. Verify each artifact belongs to this checkout. Do not diff-mine unmerged branches or read `docs/status-history.md` unless a specific historical receipt is required.
3. Identify the earliest consequential discrepancy, failure, incompatible GL dependency or unsupported operation in exclusive Metal. State the question and inspect the smallest evidence that settles it; run the current admitted artifact when existing evidence cannot.

### Tool discipline and quick reference

- Use native `read` (`offset`/`limit` ≤ 150 lines), `grep`, `glob` and `edit` for all repository text work. **Never** use `bash` with `cat`, `sed`, `head`, `tail`, `grep`, `rg`, `find`, `ls` or `python3` file-rewriting scripts. Reserve `bash` for builds, tests, read-only Git, `tools.capture prepare`, and binary tools (`nm`, `objdump`, `shasum`).
- **Batch independent read-only calls in parallel** in one step instead of serial single-call steps.
- Trust tool schemas and the commands below; do **not** read `tools/capture.py`, `tools/trace.py`, `dsh/plugin/tools.js` or `dsh/README.md` internals unless a tool fails unexpectedly.
- **Build & controls:** `cmake --build .build/x86_64 && cmake --build .build/arm64`; `./.build/x86_64/eu4-live-host`; `./.build/arm64/eu4-live-host`; `python3.14 -m unittest <module.Class>`.
- **Metal continuation:** `python3.14 -m tools.capture prepare --metal --prepared-programs "$EU4_EVIDENCE_ROOT/research/e3b-consolidated-association" --out .build/<fresh>` (auto-resolves this worktree's `libeu4-metal-live.dylib`) then `eu4_capture` `{"request":".build/<fresh>"}`.
- **`eu4_trace`:** `gl` takes no `replacement`/`site`; `gl-live` requires `replacement` + `site`; `metal-live` requires exported `replacement` + `prepared_association: "evidence:e3b-consolidated-association"`. Pre-window init functions (e.g. `_GfxGetGraphicsSettings`) are admitted automatically via zero-window all-layer entry/exit probes.
- **`eu4_research`:** call `resolve` on interior callsites before `decompile`; start `decompile` at `limit: 4000`; quote FTS5 phrases with punctuation (e.g. `"CGraphicsSettings"`).

## Investigate, choose the boundary, continue

- **O** is authentic EU4 with original OpenGL (primary authority). **G** is authentic EU4 with selected reconstructed OpenGL functions (trusted only within qualified scope). **M** is authentic EU4 with exclusive native Metal: production M must start, render and shut down without operational GL, fallback or interop. Temporary observation, interception, linkage and traps are migration instruments only.
- Check **inputs at entry** before blaming a setter. Check `eu4_live_compare` `input_differences` and earlier retained regions; missing values never establish equality. Trace differences upstream through writers, callers and readers, and verify ambiguous origins at runtime.
- Use `eu4_research` for retained Ghidra pseudocode (`resolve`, `decompile`, selective `callers`/`callees`). Inspect the pinned executable directly for missing static data; limit disassembly to concrete ABI, control-flow, patch or layout uncertainties. Use `eu4_emulate` for supplementary CPU experiments ([research method](docs/architecture.md#original-function-research-method)).
- Identify producers, retained readers, allocation/destruction owners, failure modes and actual GL dependencies. Decide retention first: keep backend-independent CPU work unchanged, including GL token conversions and stores, record why, and verify M continuation. Never invent G/M substitutes for retained work.
- Prefer `_Gfx*` when intervention is required. Compare retention, partial substitution and coherent replacement over object lifetime; preserve ABI, layout, identities and effects. Local token conversion is fine; reject duplicate registries, general GL emulation and wholesale rewrites.

## For every replacement follow O → G → M

Include replaced parts of mixed functions; related functions can form one capability if evidence covers each.

1. Establish original semantics, ABI, state, resource interactions and consequential GL effects with authentic O and static research.
2. Implement or reuse faithful G and prove actual dispatch and compatible ownership without delegating claimed effects to retained services. Render on the active context through the GL backend; CPU effects need no artificial draw.
3. **Run and evaluate authentic O/G before implementing, building or tracing M.** Resolve reconstruction errors and missing evidence before touching Metal.
4. Implement or reuse native M. Verify exclusive initialization and actual dispatch. Establish G/M and direct O/M over the same scope, record limits and regression controls, and keep independent qualification separate.
5. Resume authentic M across guards, experiments, tooling fixes, reconstructions and consolidations. No per-function campaign or backlog.

Earlier exploratory M requires a concrete scientific or architectural question unsuited to normal order: record why, mark code and evidence experimental, and return to missing G work and comparisons. Frontier advancement alone never proves correctness.

## Keep the evidence and implementation faithful

- Use dedicated `eu4_*` tools. Bind function identity to executable, exact entry RVA, observed frame, module and exact normalized export; preserve explicit signatures and qualifiers; reject namespace/overload mismatches. Reuse [existing registration and comparison](dsh/README.md#ordinary-o--g--m-workflow-and-live-tool-usability).
- Keep static, emulated, authentic original, synthetic, candidate and diagnostic evidence distinct. Compare corresponding frames and consequential state/resources/submissions beyond pixels. Incomparable is never exact. Never invent defaults, substitute candidate data for originals, hide discrepancies or claim partial support.
- Preserve executable/artifact identities, source association, order and provenance. Distinguish observed build, dirty/uncertain association, current binary and durable checkpoint; reacquire affected evidence after consequential edits.
- Follow the [architecture](docs/architecture.md#owners): live and replay share one GL and one Metal backend; canonical typed workloads without live serialization round trips; resource identity separate from contents including pending GPU updates; never substitute captured intermediates. Metal owns GPU storage, lifetime, pipelines, submission, sync, passes and dynamic live shader compilation as needed.
- Choose the smallest maintainable solution: extend existing owners, consolidate, remove superseded code, organize by functionality, never dispatch by case/caller/scene/expected output, resolve in-scope debt. **Migration LOC are informational only** — no harness budget checks, LOC pauses, compensating deletions or per-round census.
- Read targets before editing; check diffs; preserve shell exit status (`&&`, `pipefail`); collect managed jobs; build both architectures before native controls or full suites; apply [proportionate checks](docs/assessment/component-audit-and-consolidation.md#proportionate-verification) with negative controls; never weaken tests; write only to admitted outputs and independent scratch copies.
- Only a separate approved clean validator can [qualify](docs/architecture.md#qualification) an immutable candidate. Name its revision and corpus; missing mandatory results prevent aggregate pass; never supply protected expectations to candidate runs or present candidate checks as qualification.

## Authority and live safety

Choose experiments, selectors, candidate artifacts, tests and consolidation within the envelope; routine O/G/M launches need no per-run approval unless restricted. Policy or candidate edits grant no permissions; every run requires technical admission.

Use only the admitted live path. State the question, configuration, observation and stopping condition first; reuse existing evidence; bound duration and selectors; avoid repeating unchanged failures without diagnostic cause.

Preserve the host-wide installation lease, owned-process cleanup, display/focus isolation, and settings backup/restoration. Keep the physical display primary and the 1728×1117 window on qualified BetterDisplay `EU4 Test` (1920×1200, HiDPI off, 27 px margin) with the focus guard enabled. Refuse or terminate if isolation fails; never activate EU4, send global input, use foreground fallback or move unrelated windows.

Obtain prior operator approval for new maintained enabling subsystems, substantial runtime dependencies, new/changed execution models, changes to host/sandbox safeguards, launch/admission authority, process ownership, protected evidence, acquisition/qualification boundaries, validator identity, verdicts, exactness, tolerance or weakened claims. Never extend the session, promote, merge or leave mission scope without approval. Native `glslang` and `SPIRV-Cross` linkage with runtime `flip_v_mask` has standing approval when needed.

## Checkpoint and settle

- **End rounds on completed milestones.** DSH checkpoints only at `turn/end`. After completing one coherent milestone (e.g. one capability's verified O→G→M + continuation capture), update the relevant dossier and `docs/status.md`, then finish your reply with no further tool calls so DSH commits a durable checkpoint before the next capability or investigation.
- DSH owns continuation, history and round checkpoints. Never manually stage, commit, pull, switch branches, merge or chase integration changes. Keep instruction proposals in ordinary docs; never edit auto-loaded instructions.
- Correct malformed requests and investigate scientific mismatches. **Stop immediately on operational failure** (missing/crashing dedicated tools, missing prerequisites, sandbox denial of required science, failed or unsettled live launch/restoration) with no shell substitutes, offline fallback or repeated blocked rounds; report tool, request, exact failure, unresolved state, launch record and trace location.
- End normally only on envelope exhaustion, operator cancellation, genuine mission-wide blocker or actual mission completion. Reconnects never reset the deadline; no new round is admitted with <60s remaining. When safe work no longer fits, preserve results, report once and allow [native settlement](dsh/README.md#deadline-cancellation-checkpoints). Never poll or mark the mission complete to stop.
- Update the relevant dossier with evidence, failures and limits; keep integrated and candidate results separate in `docs/status.md`. Report initial vs. final execution reach separately from established correctness, retained/replaced work, actual tests/differentials/qualification, gaps, informational LOC deltas, decisions, termination reason, confirmed checkpoints vs. pending edits, and operational vs. scientific failures.
