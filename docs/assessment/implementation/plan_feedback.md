# Feedback on the Seven Adoption & Migration Implementation Plans

**Reviewed revision:** [PR #362](https://github.com/HagbardCel/eu4-mac-perf/pull/362) at `d3f54e9c` (incorporating merged [PR #363](https://github.com/HagbardCel/eu4-mac-perf/pull/363) `1264dffe`), audited against baseline `redevelopment` (`e251536e`), legacy `23e8b99c` and installed DSH `0.2.2-rc.5`.

---

## 1. Summary

The expanded seven-plan stack (`01`–`07`) resolves several major issues from earlier drafts of #363:

- **Execution-root separation ([Plan 03](03-scientific-tools-and-checkpoints.md)):** Clearly separates confined candidate diagnostics, immutable privileged launch/cleanup (`eu4_capture`, `eu4_trace`) and the independent validator (`eu4_qualify`).
- **Temporary replacement overlap ([Plan 02](02-authority-and-source-budget.md)):** Recognizes that a zero-headroom per-checkpoint cap deadlocks safe replacement, introducing a bounded interim overlap above 51,490 LOC.
- **Concrete baseline audit restored ([Baseline findings](../component-audit-and-consolidation.md#baseline-findings)):** Preserves verified dead code, stale docs, withdrawn findings and the tracked pilot receipt.
- **Clearer D2/D6 commitments & no backwards-compatibility drag (`F02`):** Commits to dynamic production shader compilation without prepared associations, binding removal of the `23e8b99c` dependency, explicit rejection of general backwards compatibility and treating bespoke per-function LLDB workflows as exceptions rather than defaults.

However, cross-checking Plans `01`–`07` line-by-line against the actual code at `e251536e`, `23e8b99c` and DSH `0.2.2-rc.5` surfaces **eight concrete remaining issues** (`P01`–`P08`: 3 Critical, 3 High, 2 Medium). Leaving `P01`–`P03` unresolved will stall either adoption merges or the first live Metal/GL rendering milestones; leaving `P04`–`P06` unresolved introduces runtime settlement, build-admission and checkpoint-failure bugs.

| ID | Severity | Affected plans | Root issue |
| --- | --- | --- | --- |
| [P01](#p01-budget-and-merge-math-deadlock-for-adoption-d6-and-d2) | Critical | 02, 03, 04, 06, 07 | 500 LOC temporary overlap + `≤ 51,490` merge cap cannot fund adoption, D6 (`23e8b99c` external helpers) or D2 overlap without paired zero-risk retirements. |
| [P02](#p02-freezing-clear-only-metal_selection_kind-in-configinfra-traps-metal-past-_gfxclear) | Critical | 03, 07 | Pinning `metal_selection_kind` to 3 clear-specific shapes in immutable `config.infra` blocks advancing to draws, presents and multi-frame stops. |
| [P03](#p03-deferring-live-g-rendering-capture-blocks-mandatory-og-rendering-claims) | Critical | 03, 04, 07 | `eu4_capture` lacks `live.candidateGl`, blocking mandatory active-context O/G rendering equivalence; single-site `EU4_GL_LIVE_SITE` and dual-dylib `caller_rva` hazards are unaddressed. |
| [P04](#p04-sessionjs-exit-path-races-skipped-history-flush-and-zombie-locks) | High | 05, 06 | `session.js` skips native history flush when `stop(true)` fails, mishandles mid-turn `complete`/`block`, drops idle flush on `pause`/`clear`, and leaks `launcher.lock`/`eu4-dsh.lock` after expiry. |
| [P05](#p05-missing-offline-x86_64-static-provisioning-path-for-d2-glslang-and-spirv-cross) | High | 07 (03, 04) | `tools/candidate.py:dependency_closure` rejects non-system dylibs, Homebrew on Apple Silicon is `arm64`, and the sandbox blocks ad-hoc downloads — no provisioning path is specified for D2. |
| [P06](#p06-five-concrete-plan-03-contract-and-sandbox-gaps) | High | 03 | Missing `.gitignore` scratch path for mandatory workspace `--out` files, unaligned `capture`/`trace` JSON schema, unspecified provenance helper reuse, `evidence:` vs `workloads/` mismatch and missing `node_modules/` ignore. |
| [P07](#p07-transient-stdout-launch-facts-and-nondeterministic-continuation-proof) | Medium | 04, 05, 06 | `dsh/run.py` prints launch metadata only to stdout before `os.execvpe` scrolls it away; Plan 05 bars a short controlled continuation smoke check before a full live campaign. |
| [P08](#p08-actively-false-baseline-docs-omitted-from-plan-01-poison-autonomous-sessions) | Medium | 01, 07 | Four actively false docs (`status.md`, `workload.md`, `knowledge/renderer/README.md`, root `README.md`) are omitted from Plan 01 even though Plan 07 directs sessions to start from them. |

---

## 2. Detailed Issues, Rationales & Concrete Improvements

### P01: Budget and merge math deadlock for adoption, D6 and D2

- **Severity:** Critical
- **Affected plans:** [Plan 02](02-authority-and-source-budget.md#reconcile-a-checkpoint), [Plan 03](03-scientific-tools-and-checkpoints.md), [Plan 04](04-interactive-launch.md), [Plan 06](06-termination-and-traces.md#remove-the-legacy-runtime-dependency), [Plan 07](07-autonomous-migration.md#consolidation-and-performance)

**Rationale**

Baseline `e251536e` sits at **51,490 / 51,490 LOC** (`0` permanent headroom). Plan 02 enforces **"No promotion or merge until verified at or below 51,490"** and permits at most **500 LOC of shared temporary overlap** (`51,990` interim max) across all checkpoints, sessions and PRs. Measuring the actual required work shows this math deadlocks in three places:

1. **Adoption PR (Plans 03 + 04 + 06 settlement):** Modifying `dsh/plugin/tools.js`, `dsh/plugin/session.js`, `tools/trace.py`, `tools/capture.py`, `tools/original_process.py`, `validation/function_compare.py`, `renderer/live/eu4_gl_live.cpp`, `dsh/run.py` and adding the acceptance tests required by Plans 03, 04 and 06 (`dsh/plugin/tests/integration.test.js`, `tests/test_trace.py`, `tests/test_live.py`, `tests/test_launcher.py`) will likely finish net positive (roughly +100 to +300 LOC even after deleting `GL_SCOPES`/`METAL_SCOPES`/`ADMITTED_METAL_BOUNDARIES`), which **cannot merge** under `≤ 51,490` unless paired with removals.
2. **D6 legacy removal (`23e8b99c`, binding):** The external modules imported at runtime currently count as **0 LOC** in the census because they live outside the repository:
   - `23e8b99c:automation/launch_lease.py`: **505 LOC**
   - `23e8b99c:automation/campaign_guard.py`: **56 LOC**
   - `23e8b99c:automation/gfx_display.py`: **1,194 LOC**
   - `23e8b99c:tests/test_gfx_display.py` + `tests/test_launch_lease.py`: **894 LOC**

   Removing the two `sys.path` imports and `--live-display-procedure` saves only ~40 LOC, whereas implementing Plan 06's full D6 checklist (path/device/inode lease derivation, current + legacy campaign markers, `pass_fds`, display discovery/placement, settings backup/digest/conflict restoration, GOG alternate snapshot, plus bidirectional mutual-exclusion and fault tests) will add **~400–700 net LOC**. That can breach the 500 LOC interim cap by itself and cannot merge at `≤ 51,490` without pre-funded retirements.
3. **D2 dynamic shader translation overlap:** Building and verifying native C++ `glslang` + `SPIRV-Cross` linkage and tests *before* retiring [`tools/shader_translate.py`](../../../tools/shader_translate.py) (1,303 LOC) will foreseeably exceed 500 LOC during coexistence (+600 to +1,200 LOC).

Meanwhile, **~720–750 LOC of zero-risk code with zero active validator dependency** is explicitly left unscheduled ([Plan 07](07-autonomous-migration.md#consolidation-and-performance) states neither P-code emulation nor `--headless` is a mandatory deletion):
- Ghidra P-code emulation generator: [`tools/emulate.py`](../../../tools/emulate.py) (65 LOC) + [`tools/ghidra/EmulateFunction.java`](../../../tools/ghidra/EmulateFunction.java) (452 LOC) + `eu4_emulate` plugin/test glue (~100 LOC). Verified in [`validation/qualify.py`](../../../validation/qualify.py): the mandatory `constant-buffer` case runs against frozen `workloads/constant-buffer/reference/reference.json` and never invokes `tools/emulate.py` or `EmulateFunction.java`.
- Non-continuing `--headless` overlay code and tests: [`dsh/run.py`](../../../dsh/run.py) (29 lines referencing headless across lines 188–236, 271–290, 372–388) + [`tests/test_launcher.py`](../../../tests/test_launcher.py) (lines 118–181) ≈ 60–80 LOC.
- Confirmed dead helpers catalogued in [Baseline findings](../component-audit-and-consolidation.md#baseline-findings) (`_DERIVATIVE`, `_read_call`, `_split_arguments`, `EU4_GL_MAX_COMPONENTS`, `write_result`) ≈ 60 LOC.

**Concrete improvements**

1. **Bundle the ~720–750 LOC zero-risk retirement into the Plans 03–04 adoption PR** as an explicit budget-funding step. That creates immediate permanent margin below 51,490 LOC without weakening any validator case or continuing claim, funding Plans 03–04 cleanly and clearing runway for D6.
2. **Scope the temporary swap-and-retire cap to up to 1,500 LOC** specifically for large multi-file replacements (such as D2 native C++ shader translation coexisting with `tools/shader_translate.py` until verified, or D6 inlining before consolidation), while preserving the hard **≤ 51,490 LOC promotion and merge ceiling** and the 29,500 LOC target.

---

### P02: Freezing clear-only `metal_selection_kind` in `config.infra` traps Metal past `_GfxClear`

- **Severity:** Critical
- **Affected plans:** [Plan 03](03-scientific-tools-and-checkpoints.md#exercise-the-acquisition-boundary), [Plan 07](07-autonomous-migration.md)

**Rationale**

Plan 03 specifies: *"Reuse `metal_selection_kind` to admit only `initialization_only`, `checkpoint` or `checkpoint` with `continue`, all strictly true. The owner uses `_metal_config` to write the file named by `EU4_METAL_LIVE_CONFIG`."*

Inspecting [`tools/original_process.py`](../../../tools/original_process.py) (`metal_selection_kind` at lines 280–297; `_metal_live_config` at lines 550–570), [`tools/capture.py`](../../../tools/capture.py) (`--checkpoint choices=("clear",)` at line 1361) and [`renderer/live/eu4_metal_live.mm`](../../../renderer/live/eu4_metal_live.mm) (`continue_after_clear` at lines 1707, 1975–2025) shows all three admitted shapes are hardcoded to the first `_GfxClear` milestone.

Once the autonomous agent clears `_GfxSetPrimitiveType` and reaches `_GfxDraw`, `_GfxPresent`, shader linking or frame N, it will need to request bounded stops or checkpoint captures at specific draws, presents, symbols or call counts. Because `tools/original_process.py` and `tools/capture.py` stay pinned in immutable `config.infra`, freezing `metal_selection_kind` to three clear-only booleans forces the agent into a bad choice:
1. Hardcode temporary compile-time stop flags inside `renderer/live/eu4_metal_live.mm` and recompile the production dylib for every experiment (polluting renderer code and violating `AGENTS.md §2–3`), or
2. Stall autonomous migration waiting for an operator PR to update `config.infra`.

**Concrete improvements**

1. Replace the three clear-specific shapes in `metal_selection_kind` and `_metal_live_config` during Plan 03 with a **general, bounded, primitive-only run-control schema** validated strictly by `config.infra` (never paths, executables or shell strings):
   - `mode`: `"init"` | `"run"`
   - Optional bounded stop/capture controls: `stop_at_symbol` (bounded identifier regex), `stop_at_count` (`1..100000`), `stop_after_draws` (`0..10000`), `stop_after_presents` (`0..1000`), `capture_checkpoints` (`bool`).
2. Keep `config.infra` as sole owner of `report_path`, `checkpoint_out_dir`, `executable_sha256` and `library_sha256`, forwarding only the validated primitive controls into `EU4_METAL_LIVE_CONFIG`. This lets the agent progress from clear → draw 1 → present 1 → menu → map autonomously without touching `config.infra` again.

---

### P03: Deferring live `G` rendering capture blocks mandatory O/G rendering claims

- **Severity:** Critical
- **Affected plans:** [Plan 03](03-scientific-tools-and-checkpoints.md#exercise-the-acquisition-boundary), [Plan 04](04-interactive-launch.md#guide-and-failure-handling), [Plan 07](07-autonomous-migration.md#decide-what-the-observations-establish)

**Rationale**

Plan 07 makes live active-context O/G rendering comparison mandatory before claiming correctness for any rendering replacement (*"For rendering use the maintained GL backend on the active context... A function trace cannot establish rendering"*). Yet Plan 03 defers G rendering capture (*"Capture currently covers O/M. Extend it for G by pairing the admitted G snapshot with the submission or pre-swap observer... Unrelated work can proceed"*).

Checking the actual wiring at `e251536e` reveals three concrete blockers if this is deferred past Plan 03:

1. **The agent cannot wire it autonomously:** In [`dsh/run.py`](../../../dsh/run.py) (lines 341–357) and [`dsh/plugin/tools.js`](../../../dsh/plugin/tools.js) (lines 259–270), `eu4_capture` receives only `config.live.capture`, which binds `modes=["gl", "metal-live"]` and `candidate = live-candidate-metal`. `live.candidateGl` is wired **only** into `eu4_trace` (`tools.js:304-309`), and [`tools/capture.py`](../../../tools/capture.py) (`_acquire`, line 1215) is strictly binary (`is_metal = prepared.get("mode") == "metal-live"`). Because `eu4_capture` runs from immutable `config.infra`, the agent will hit a hard wall on the very first live draw it attempts to validate via O/G.
2. **Single-site `EU4_GL_LIVE_SITE` is too narrow for rendering:** [`renderer/live/eu4_gl_live.cpp`](../../../renderer/live/eu4_gl_live.cpp) (lines 119–138) installs exactly one patched site per run. Plan 03 (`L25`) keeps `EU4_GL_LIVE_SITE` as one replacement symbol string. Validating coherent rendering capabilities (e.g., vertex binding + primitive type + clear + draw) requires activating multiple reconstructed G sites simultaneously in one launch.
3. **Dual-dylib `gl_interpose.mm` + `eu4_gl_live` interaction is unspecified:** Pairing `libeu4-gl-capture.dylib` ([`tools/capture/gl_interpose.mm`](../../../tools/capture/gl_interpose.mm)) and `libeu4-gl-live.dylib` via `DYLD_INSERT_LIBRARIES` means GL calls issued by `renderer/gl/backend.c` inside `libeu4-gl-live.dylib` will have return addresses inside `libeu4-gl-live.dylib`, **not** EU4's `__text` segment—breaking `caller_rva`-based capture selectors unless correspondence is keyed differently.

**Concrete improvements**

1. **Include minimal `gl-live` mode in `eu4_capture` as part of Plan 03** (`dsh/run.py`, `dsh/plugin/tools.js`, `tools/capture.py`, `tools/original_process.py`): pass `live.candidateGl` into `eu4_capture`, snapshot it via `tools/candidate.py:snapshot` just like Metal, and inject `placement:isolate:gl_capture:gl_live_snapshot` in `DYLD_INSERT_LIBRARIES`.
2. **Allow a bounded comma-separated site/capability list in `EU4_GL_LIVE_SITE`** (validated as identifier tokens, capped length/count) so one G run can exercise a multi-function rendering capability cleanly.
3. **Specify submission/present-index correspondence for `gl-live` capture** (rather than requiring original EU4 `caller_rva` matches for calls originating inside `libeu4-gl-live.dylib`), and add a focused test verifying dual-library env construction and snapshot admission.

---

### P04: `session.js` exit-path races, skipped history flush and zombie locks

- **Severity:** High
- **Affected plans:** [Plan 05](05-native-continuation.md), [Plan 06](06-termination-and-traces.md#exercise-distinct-exit-paths)

**Rationale**

Auditing [`dsh/plugin/session.js`](../../../dsh/plugin/session.js) against installed DSH `0.2.2-rc.5` (`dsh-session/src/index.ts:1422-1439`, `dsh-goal/src/index.ts:624`, `dsh-goal-round-driver/src/index.ts:150-173, 302-313`) uncovers four concrete lifecycle bugs that Plan 06 does not yet specify fixes for:

1. **Failed settlement skips native history flush (`session.js:219-220`):**
   ```js
   await stop(true)
   if (owner?.status === 'idle') await ctx.sessions.flush(owner.session)
   ```
   If `stop(true)` rejects because `settleRound(round)` timed out waiting for a subprocess or job (`session.js:158-162`), execution jumps to `catch` at line 221 and **never calls `ctx.sessions.flush(owner.session)`**. DSH's `sessions.flush()` uses `Promise.allSettled(callbacks)` (`dsh-session/src/index.ts:1426`), so DSH's JSONL durability writer *would* still persist recoverable history even when EU4's checkpoint listener throws—**only if `ctx.sessions.flush()` is actually invoked**. As written, this violates Plan 06's requirement (*"Flush recoverable native history even if Git recovery fails"*).
2. **Mid-turn model `complete`/`block` collision (`session.js:228-233`):** Today `session.js` only listens to `change.operation === 'pause'` and ignores `complete`, `block` and `clear`. When the agent calls `update_goal(complete|block)` inside an active turn (`ctx.agents.currentInitiator() === agent`), `goal/changed` fires mid-turn *before* the model finishes emitting its Plan 07 session completion report and before `turn/end`. Calling `stop(false)` immediately inside `goal/changed` aborts `stopController` and `round.stop` mid-turn, rejecting any final read-only tool call and settling before `turn/end`.
3. **Missing explicit flush on idle `pause`/`clear` (`session.js:228-233`):** Calling `stop(true)` when `owner.status === 'idle'` synchronously disarms the goal without calling `ctx.sessions.flush(owner.session)`. Because `dsh-goal-round-driver` checks `drivable(goal)` (`armed`), disarming without an explicit plugin flush risks leaving the terminal `goal/change` event buffered.
4. **Zombie web server holding workspace/launcher locks after expiry (`dsh/run.py:294-295`, `session.js:216-225`):** `dsh/run.py` holds `launcher.lock` and `eu4-dsh.lock` for the lifetime of the `execvpe`'d `dsh` process. On deadline expiry, `session.js` closes admission and writes `stopPath`, but never exits the DSH web server—so an expired unattended/overnight session holds both locks indefinitely until manually killed.

**Concrete improvements**

Add four explicit implementation requirements to Plan 06 for `dsh/plugin/session.js`:
1. Wrap final `ctx.sessions.flush(owner.session)` in a `try/finally` (catching and logging errors separately) on **every** terminal path (deadline, pause, clear, complete, block, abort) so native JSONL history always flushes even if `settleRound` or `checkpoint` fails.
2. Distinguish **model-initiated** `complete`/`block` (`ctx.agents.currentInitiator() === agent` → disarm immediately and set a `closing` flag that blocks subsequent turns/rounds while allowing the current turn to emit its completion report and settle cleanly at `turn/end`) from **external** `pause`/`clear`/expiry (immediate `stop(true)` + flush).
3. Define explicit **post-expiry teardown**: once `stop(true)`, worker settlement and final `ctx.sessions.flush()` complete on deadline expiry, log a clear terminal summary and initiate clean server shutdown (or explicitly document operator teardown if the web UI is intentionally kept alive for post-mortem viewing, releasing `eu4-dsh.lock` once admission is permanently closed and settled).
4. Add unit/integration tests in [`dsh/plugin/tests/integration.test.js`](../../../dsh/plugin/tests/integration.test.js) covering: (a) `settleRound` failure still invokes `ctx.sessions.flush`, (b) mid-turn `complete`/`block` allows turn completion without opening a new round, and (c) idle `pause`/`clear` flushes durable history.

---

### P05: Missing offline `x86_64` static provisioning path for D2 (`glslang` and `SPIRV-Cross`)

- **Severity:** High
- **Affected plans:** [Plan 07](07-autonomous-migration.md#dynamic-shader-compilation) (and [Plan 03](03-scientific-tools-and-checkpoints.md), [Plan 04](04-interactive-launch.md))

**Rationale**

Both [`architecture-and-scope-gaps.md`](../architecture-and-scope-gaps.md#5-native-translation-has-three-distinct-proof-obligations) (`L88`) and [Plan 07](07-autonomous-migration.md#dynamic-shader-compilation) (`L35`) point out that [`tools/candidate.py`](../../../tools/candidate.py) (`SYSTEM_DEPENDENCIES` at line 22; `dependency_closure` at lines 81–90) rejects all non-system dynamic libraries (`@rpath/`, `@loader_path/`, `/opt/homebrew/`, `/usr/local/`) in `otool -arch x86_64 -L`.

However, none of the seven plans specifies **how** an autonomous session is supposed to acquire and link `glslang` and `SPIRV-Cross` under these constraints on Apple Silicon macOS:
1. Default Homebrew (`/opt/homebrew`) installs `arm64` binaries, whereas EU4 runs `x86_64` under Rosetta 2 and requires an `x86_64` `libeu4-metal-live.dylib`.
2. Dynamic linking against any non-system prefix fails `candidate.py:dependency_closure`.
3. DSH's confined `workspace-write` sandbox precludes ad-hoc network fetches during a session, and vendoring upstream compiler sources inside the repo would blow the 51,490 LOC census.

Without pre-provisioning the approved D2 dependencies before autonomous sessions need them, the agent will immediately hit an unsolvable environment blocker when transitioning off prepared shader associations.

**Concrete improvements**

1. Add a brief **D2 Dependency Provisioning** subsection to Plan 07 (and `dsh/provision.sh` / `dsh/run.py` environment allowlist): pre-build and pin **`x86_64` static archives (`.a`) + headers** (and optional `arm64` static archives for native host tests) for `glslang` and `SPIRV-Cross` into an operator-managed external SDK prefix outside Git (e.g., `$EU4_SHADER_DEPS_PREFIX`, pinned by upstream version/commit SHA).
2. Pass `EU4_SHADER_DEPS_PREFIX` (read-only) through [`dsh/plugin/tools.js`](../../../dsh/plugin/tools.js) (`ENVIRONMENT`) and CMake's `CMAKE_PREFIX_PATH` so `libeu4-metal-live.dylib` links statically offline inside the confined sandbox, preserves 100% system-only `otool -L` closure, and adds 0 third-party LOC to the repository census.

---

### P06: Five concrete Plan 03 contract and sandbox gaps

- **Severity:** High
- **Affected plans:** [Plan 03](03-scientific-tools-and-checkpoints.md)

**Rationale**

Reviewing Plan 03 against [`dsh/plugin/tools.js`](../../../dsh/plugin/tools.js), [`dsh/plugin/session.js`](../../../dsh/plugin/session.js), [`.gitignore`](../../../.gitignore), [`tools/trace.py`](../../../tools/trace.py) and [`tools/capture.py`](../../../tools/capture.py) exposes five sharp implementation traps:

1. **Workspace `--out` vs `checkpoint()` crash trap:** `dsh/plugin/tools.js` (`L142, 222, 255, 381`) requires every `--out` path of `eu4_replay`, `eu4_function_compare`, `eu4_live_compare`, `eu4_translate` and `eu4_research` to be a candidate-relative path inside `config.workspace`. Meanwhile `.gitignore` ignores **only** `.build/`, `__pycache__/`, `*.pyc`, `*.o`, `*.dSYM/` and `.DS_Store`. Because `session.js:51-54` rejects any untracked path outside `admitted()` and permanently kills admission (`failure` set):
   - Writing `--out out/compare.json` or `--out tmp/diff.json` and forgetting to delete it before `turn/end` **terminates the session on checkpoint failure**.
   - Writing `--out tools/compare.json` (now admitted by Plan 03) **accidentally commits disposable scratch artifacts into Git**.
2. **Unaligned exit-1 JSON schema across `capture.py` and `trace.py`:** Plan 03 (`L51`) moves negative scientific/runtime outcomes out of exit-2 `TraceError` into structured exit-1 JSON, but does not define one shared top-level schema. Currently `capture.py` returns `{ok, protocol_outcome, problems, acquisition}` while `trace.py` returns `{status, observation}`—leaving `eu4_live_compare` and DSH tests dealing with inconsistent shapes.
3. **Provenance helper duplication risk (`03` L14):** Plan 03 requires five candidate-rooted tools (`eu4_compare`, `eu4_live_compare`, `eu4_inspect`, `eu4_research`, retained `eu4_emulate`) to emit executing checkout, commit, dirty status and a `diagnostic` label, saying only *"Reuse existing metadata."* [`tools/candidate.py`](../../../tools/candidate.py) (`source(workspace)` at lines 71–78) already computes `{workspace, head, worktree_dirty}` cleanly—naming it explicitly prevents ad-hoc git-subprocess duplication across five modules.
4. **`evidence:` prefix vs `workloads/` reference read (`03` L62):** `tools.js:52` pins `evidence:` strictly to `$EU4_EVIDENCE_ROOT/research/`. Consequently, even after Plan 03 L62 verifies reading `workloads/constant-buffer/reference/reference.json` via `read`/`bash`, `eu4_compare` and `eu4_inspect` still reject `evidence:workloads/...` paths.
5. **Missing `node_modules/` in `.gitignore` when admitting `dsh/` (`03` L57):** Widening `ADMITTED_TREES` in `session.js` to include `dsh/` without adding `node_modules/` to `.gitignore` risks checkpoint failure or accidental commits if Node dependencies appear under `dsh/plugin/`. Also clarify whether root `AGENTS.md`/`README.md` remain excluded from `admitted()` (recommended, since policy changes need operator review) while `docs/` is admitted.

**Concrete improvements**

1. Add `.scratch/` and `node_modules/` to [`.gitignore`](../../../.gitignore), and document `.build/` or `.scratch/` in `dsh/plugin/tools.js` tool descriptions and [`dsh/README.md`](../../../dsh/README.md) as the standard candidate `--out` location for disposable diagnostic outputs.
2. Specify one compact shared JSON envelope for `capture.py` and `trace.py` on exits 0 and 1: `{operational_ok, cleanup_verified, restoration_verified, scientific_status, boundary, acquisition, problems}` (plus tool-specific payload fields).
3. Reuse `tools/candidate.py:source(workspace)` in one tiny shared diagnostic-metadata helper for the candidate-rooted tools instead of reimplementing git probes per module.
4. Explicitly state in Plan 03 whether `tools.js:source()` admits read-only `evidence:workloads/...` (keeping writes confined to workspace) or keeps `evidence:` restricted to `research/` with `workloads/` read via `read`/`bash`.

---

### P07: Transient stdout launch facts and nondeterministic continuation proof

- **Severity:** Medium
- **Affected plans:** [Plan 04](04-interactive-launch.md), [Plan 05](05-native-continuation.md), [Plan 06](06-termination-and-traces.md#recover-the-behavioral-record)

**Rationale**

1. **Launch facts vanish into terminal scrollback:** [`dsh/run.py`](../../../dsh/run.py) (lines 376–391) prints the launch summary to stdout immediately before `os.execvpe` launches the DSH web server, whose own logs immediately scroll past it. Yet [`architecture-and-scope-gaps.md`](../architecture-and-scope-gaps.md#retained-session-traces) (`L75`) and Plan 06 (`L33`) rely on correlating *"sanitized launch facts alongside the native session"* (starting SHA, validator identity, mode, deadline, `DSH_HOME`, `EU4_EVIDENCE_ROOT`).
2. **Coupling first continuation verification to an open-ended live session:** [Plan 05](05-native-continuation.md#observe-the-transition) (`L9`) prohibits prescribing a small diagnostic task for the first interactive continuation check, coupling first-time verification of `session.js` turn-0 admission (`snapshotEvents()` order), checkpoint settlement, round-2 auto-continuation and exit-path flushing to an open-ended live EU4 session. If `session.js` rejects turn 0 or fails to flush on cancel, diagnosing it inside a live-bound campaign wastes time and risks leaving live probes half-tested.

**Concrete improvements**

1. Have `dsh/run.py` write a tiny sanitized launch receipt (non-secret JSON: candidate path/branch/starting SHA, validator path/commit, live/offline mode, duration, UTC deadline, `DSH_HOME`, `EU4_EVIDENCE_ROOT`, `stopPath` — **never** auth URLs or credentials) to `$EU4_DSH_HOME/state/launch-<uuid>.json` outside Git before `os.execvpe`.
2. Explicitly permit a fast **5–10 minute offline/bounded operational smoke check** (verifying `/goal` creation → turn-0 admission → real small diagnostic edit/checkpoint → automatic round-2 reuse → cancellation/expiry flush + trace recovery) *before* launching the first 120-minute live EU4 migration session.

---

### P08: Actively false baseline docs omitted from Plan 01 poison autonomous sessions

- **Severity:** Medium
- **Affected plans:** [Plan 01](01-mission-and-architecture.md#update-the-controlling-instructions), [Plan 07](07-autonomous-migration.md)

**Rationale**

[Plan 07](07-autonomous-migration.md) (`L5`) instructs every autonomous session to *"Start from the actual candidate, `status`, knowledge entries and retained receipts."* Yet [Plan 01](01-mission-and-architecture.md#update-the-controlling-instructions) omits correcting four actively false statements already identified in this PR's own [Baseline findings](../component-audit-and-consolidation.md#baseline-findings) (`L44–45`) and [`architecture-and-scope-gaps.md`](../architecture-and-scope-gaps.md#6-what-the-independent-gate-proves) (`L103`):
- [`docs/status.md`](../../status.md#open-workbench-and-live-integration-boundaries) denies incremental clear despite scoped Metal support.
- [`docs/workload.md`](../../workload.md#textures-bindings-and-samplers) claims Metal excludes cube textures and limits uploads to RGBA8 despite `MTLTextureTypeCube`, BGRA8, RGBA16F and BC3 support in `renderer/metal/backend.mm`.
- [`docs/knowledge/renderer/README.md`](../../knowledge/renderer/README.md) still cites the withdrawn DXT5 driver nonconformance finding.
- Root [`README.md`](../../../README.md#qualify) still lists 10 mandatory qualification cases instead of 14.

Leaving known falsehoods in the exact files autonomous sessions read on turn 1 wastes session wall-clock time on already-settled questions.

**Concrete improvements**

Add a 4-item **Stale Knowledge Correction** checklist to Plan 01 (0 maintained source LOC) so those four contradictions are fixed in the same policy-adoption commit before the first autonomous session starts.

---

## 3. Recommended Sequencing for Applying These Improvements

To fold `P01`–`P08` cleanly into adoption without adding extra PRs or governance layers:

1. **Policy adoption (Plans 01 + 02 + `P01` cap amendment + `P08` doc fixes):** Update `AGENTS.md`, `docs/architecture.md`, `docs/budget.md`, `dsh/README.md`, `docs/assessment/README.md`, plus the four stale docs in `P08`.
2. **Operational adoption + budget runway (Plans 03 + 04 + `session.js` part of Plan 06 + `P01`/`P02`/`P03`/`P04`/`P06`/`P07`):**
   - Retire the ~720–750 LOC zero-risk non-validator chains (`tools/emulate.py`, `EmulateFunction.java`, `eu4_emulate`, `--headless`, confirmed dead helpers) in the same PR so net LOC drops well below 51,490.
   - Implement the 3-tier execution-root split, generalized primitive Metal run controls (`P02`), `gl-live` `eu4_capture` + multi-site `EU4_GL_LIVE_SITE` (`P03`), shared `capture`/`trace` exit-1 JSON schema + `.scratch/`/`node_modules/` `.gitignore` + `candidate.source()` provenance (`P06`), `session.js` guaranteed-flush / mid-turn `complete`/`block` / lock cleanup (`P04`), and sanitized launch receipt (`P07`).
3. **Operational verification (Plan 05 + Plan 06 traces/exit paths):** Run one 5–10 minute interactive `/goal` smoke check (`P07`) verifying turn-0 admission, checkpoint, automatic round-2 reuse, cancellation/expiry flush and JSONL trace recovery.
4. **External prerequisites when ready (`P05` & D6):** Provision pinned `x86_64` static `glslang` + `SPIRV-Cross` archives (`P05`) before starting D2, and execute D6 (`23e8b99c` removal) using the permanent LOC headroom cleared in step 2.
5. **Continuous autonomous migration (Plan 07):** Launch bounded 120-minute interactive `/goal` sessions with real O/G/M rendering capture and unrestricted progression past `_GfxClear`.
