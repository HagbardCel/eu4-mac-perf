# Native DSH integration

DSH owns the model, `/goal`, continuation, sessions and the standard tools. This
directory adds only the bounded session, the scientific tools and the Git
checkpoint. Scientific implementation stays in `tools/` and `validation/`, and
the workbench remains fully usable without DSH.

Permanent ownership is recorded in [docs/architecture.md](../docs/architecture.md)
and the operational limits in [docs/status.md](../docs/status.md).

## Provision

Install the pinned DSH `0.2.2-rc.5`, then:

```sh
./dsh/provision.sh
```

The dedicated home defaults to `~/.local/share/eu4-dsh` and can be changed with
`EU4_DSH_HOME`. Provisioning creates the `eu4` profile from the shipped `web`
template and links `@eu4/dsh` from this checkout. The launcher installs the
tracked profile overlay before each launch, so provisioning does not need to
copy it.
It never touches the user's normal profile and installs no Python dependency,
model credential or DSH upgrade.

## Provider credentials

DSH separates credential references from secrets. The tracked profile names the
provider and model and references `OPENCODE_GO_API_KEY`; the value is resolved
by DSH's credential seam from the dedicated home's `.credentials.yaml` (mode
600) or the launch environment. The secret is never tracked. The dedicated home
normally carries the same references as the normal DSH home; export
`OPENCODE_GO_API_KEY` before `dsh/run.py` if it is absent.

## Launch one bounded session

**Resume the same workspace** from the preceding launch record. Follow
[Between windows](#between-windows) before relaunching. Normal migration uses
the [live invocation](#canonical-live-enabled-session). Keep the same dedicated
home, evidence root and validator binding unless separately changed.

Only bootstrap when no persistent candidate exists. Select the most advanced
scientifically useful implementation, including its dossiers and evidence
references. Seed once outside the operator and validator checkouts.

```sh
python3.14 dsh/run.py seed <persistent-candidate-directory> --revision <full-commit-sha>
```

The command creates `candidate.git` and its linked `workspace` (configured with
Git sparse-checkout excluding harness-development documentation `AGENTS.md`,
`docs/budget.md`, `docs/assessment/` and `docs/plans/` while preserving their
untouched blobs in checkpoint trees). The latter
is the `--workspace` argument. The shallow Git store starts at the selected
SHA and retains subsequent DSH checkpoints. For a separately requested
review after settlement, fetch into a new operator branch using `git fetch file://<absolute-path>/candidate.git
refs/heads/candidate:refs/heads/<review-branch>`.

```sh
python3.14 dsh/run.py \
    --workspace <linked-candidate-worktree> \
    --validator <clean-trusted-validator-checkout> \
    --validator-commit <approved-full-sha> \
    --minutes 120 \
    --port 0
```

Normal migration uses **120 minutes by default or longer**. Shorter windows
are for harness diagnostics. The accepted range is 1..35,791 whole minutes,
bounded by the signed 32-bit millisecond delay in the native Node timer.
Each launch fixes a new deadline. The live acquisition timeout remains
15–120 seconds. `--port 0` selects an available port.

The launcher refuses to start unless:

- the candidate is a clean, registered linked worktree on the single branch
  of an independent shallow Git store with only the candidate chain, and is
  tracking a readable, non-empty, non-symlink `AGENTS.migration.md` brief
  within the 65,536-byte instruction limit that matches the integration
  checkout's `AGENTS.migration.md` byte-for-byte;
- the validator is a distinct, clean checkout at exactly the approved commit
  (integration or candidate `TRUSTED_ABI` drift emits a non-blocking startup
  warning; `eu4_qualify` remains the authoritative compatibility check);
- the candidate and the integration checkout do not overlap; the candidate,
  validator, evidence root, dedicated DSH home, trusted interpreter and candidate
  Git metadata are not inside writable temporary storage;
- trusted components are not inside the candidate, and the candidate is not
  inside the integration checkout or validator;
- the web profile is provisioned from the tracked patch and `@eu4/dsh`
  resolves to this checkout;
- the composed profile binds the tested Seatbelt runner and enables the native goal, goal driver, sandbox,
  `agent-preset-registry` (defaulting to `standard`), `preset-standard` and EU4
  rows, disables scheduling, terminals, extra workspace roots, host-plane
  `agent-instructions`, `deliverable-file-references`, Agent Teams
  (`agent-team`, `tool-agent-team`, `ui-agent-team`), Office skills/kit
  (`skill-office`, `office-kit`), `tool-working-directory`,
  `harness-dev-context`, and all other agent presets (`preset-ptc`,
  `preset-minimal`, `preset-cordis` or custom presets), disables
  `web-runtime.surfaceContext`, caps `spill-policy.maxInlineTokens` at `3000`,
  caps `preset-standard.tool-fs` at `readLimit: 400` and `readMaxBytes: 24576`,
  selects the confined `workspace-write`/`never` permission preset, and
  configures `preset-standard` to load only `AGENTS.migration.md` with
  project-local overlays disabled (`localInstructionFileCandidates: []`),
  disable unused/blocked preset plugins (`tool-schedule`, `skill-filesystem`,
  `tool-skill`, `planning`, `delegation`, `tool-ask-user`, `tool-todo`,
  `tool-web`, `present`, `tool-office`, `tool-plugin-manager`), disable
  `preset-standard.compaction.tool-result-pruner`, and bind a
  `compaction-basic` `modelPolicies` threshold (`thresholdRatio: 0.28`,
  `retainTokens: 40000`) for `opencode-go/deepseek-v4.1-flash`;
- the read-only [static corpus](#scientific-tools) opens and its provenance
  matches the index and pinned executable;
- the bound Python interpreter imports NumPy, and the qualifier's `PATH`,
  `HOME` and `TMPDIR` are not candidate-controlled;
- all trusted paths, the dedicated profile and the actual lock destinations are
  validated before any file is created.

### Live settings prerequisite

The pinned executable is the GOG build and uses its GOG user-data directory:
`~/Documents/Paradox Interactive/Europa Universalis IV GOG/settings.txt`. The
live launch envelope and the capture/trace tools resolve that same path. A
live-enabled launch requires an existing, parseable `settings.txt` there (with
`autosave` and the controlled `graphics` fields `fullScreen`, `borderless` and
`size.x/y`);
the launcher refuses to start when it is absent or malformed and names the
exact path. A known baseline for provisioning is retained at
[`dsh/live-settings.txt`](live-settings.txt); when the file is absent the
operator may copy that baseline into the user-data directory explicitly:

```sh
test -e "$HOME/Documents/Paradox Interactive/Europa Universalis IV GOG/settings.txt" ||
  cp dsh/live-settings.txt \
    "$HOME/Documents/Paradox Interactive/Europa Universalis IV GOG/settings.txt"
```

The envelope does not search other directories or historical copies
automatically. Every acquisition snapshots the original bytes, applies the
windowed controls (`fullScreen=no`, `borderless=no`, `1728x1117`) and
`autosave="NEVER"`, so a running game never rotates the operator's autosaves,
and restores
the original on settlement; game-normalized unrelated fields and a
game-normalized `borderless` value are handled without losing the original
controlled values. Restoration conflicts keep the file and report an
unsettled operational failure.

### Pinned in-game scenario

The launcher accepts `--live-continue-save <path>` to bind one operator-pinned
EU4 save. The launch envelope copies it into the GOG user-data save directory,
writes `continue_game.json` for that copy (backing up the previous continuation
file), rechecks the staged save's regular-file identity and digest plus the
continuation's regular-file identity and contents at launch handoff (refusing
symlinks and special files), and appends `--continuelastsave` unless the
operator already supplied it.
It restores the continuation file and removes its fresh working copy only after
verified termination or a pre-launch refusal and a successful continuation
restore; unexpected continuation edits are preserved and reported as a
restoration conflict (including content rewrites in place or replacement
during cleanup), the working copy is kept whenever restoration leaves it
possibly referenced or when an unexpected non-regular entry occupies its path,
a changed saved copy is backed up from the verified descriptor under the
acquisition's `display/` directory in bounded chunks (a changed save is
deleted only after its backup is installed and verified), and non-regular
continuation entries are preserved as conflicts through the guarded final
comparison. Shared user-data writes use fresh exclusive temporary files in the
destination directory before replacement. The scenario remains subject to the same
settings, display, focus-guard and cleanup owners. `--live-game-argument <arg>` is repeatable and passes additional
bounded arguments to the pinned executable for both direct GL/Metal launches
and LLDB function traces; use `--live-game-argument=--flag` for leading-dash
values. Preflight the pinned scenario with two original GL
launches before relying on it in an autonomous window. Confirm both reach the
same gameplay boundary and settle with restoration. Keep the two original
receipts for reuse when the save, game, observer and selected boundary match.
The launcher prints and records the bound save SHA-256 (or its absence), then
prints a goal that uses gameplay only when pinned original GL is available.

The launcher imports `tools.evidence.root()` directly, composes the profile
overlay from the tracked `dsh/profile/cordis.patch.yml` plus the
`preset-standard` instruction override derived from `--dump-default-config`,
verifies the resulting `--dump-config`, and binds one JSON session object
(`EU4_DSH_BINDINGS`) containing the interpreter, integration root, validator,
evidence root, trusted qualifier environment and native session identity. It
holds nonblocking locks on the dedicated home and the candidate's Git worktree
metadata before final admission and profile composition, for the process
lifetime across `exec`; a second launcher for the same active candidate fails
without modifying anything. The qualifier's `TMPDIR` is a protected directory
under the dedicated home, and the `qualification/` report directory is rejected
if it is a symbolic link. Provider selection and
credentials remain native DSH responsibilities; `EU4_DSH_PROVIDER` and
`EU4_DSH_MODEL` override the default `opencode-go/deepseek-v4.1-flash`.

Start a fresh session in the selected workspace and submit a native `/goal`.
Model rounds are DSH rounds; nothing in this directory drives continuation.

## Inner loop

The [outer loop](../tools/shadow_loop.py) hands one recorded discrepancy to one
offline agent assignment when its configuration has an `inner` block:

```json
"inner": {"corrections": 3, "checks": 8, "minutes": 60}
```

`candidate` must be a clean checkout on its own branch. `./dsh/provision.sh`
also creates the `eu4-inner` profile from DSH's `headless` template; provider
credentials are the same as above. The loop runs from the trusted checkout:

```sh
python3.14 -m tools.shadow_loop loop.json
```

A situation names its limits and, for gameplay, a save. `speed` (1–5) unpauses
the continued game through the game's own `--auto_run` command file, without
input events:

```json
{"name": "venice-running", "duration_ms": 105000, "max_bytes": 8589934592,
 "continue_save": "<save.eu4>", "speed": 3}
```

At a discrepancy it reproduces the recording offline, creates the assignment,
runs [`dsh.inner`](inner.py), commits a passing change to the candidate and
repeats the situation. The correction counts only once a live run matches the
frame of the former failure and dispatches the former function; it stays pending
while another function's discrepancy ends that frame first.

The agent works in `<candidate>/.build/inner/<assignment>`, which holds
the editable G bodies and the declarations they compile against. It has file
tools confined to that view, static research, scenario inspection, the check
and escalation; no shell, live tools, goals or project instructions
([brief](inner.md)). `eu4_check_scenario` builds the view's files with
everything else taken from the trusted checkout, inside a Seatbelt profile
without network, then runs the native controls, the active scenario and every
previously passed one.

Records are under `<evidence root>/loop/g/<assignment>/`: `assignment.json`,
`checks/`, `receipt.json` or `escalation.json`, and `session-<n>.jsonl`.
The trusted parts also run by hand:

```sh
python3.14 -m tools.scenario_check inspect <assignment.json> '{"view":"issue"}'
python3.14 -m tools.scenario_check check <assignment.json>
python3.14 -m dsh.inner <assignment.json>
```

## Background isolation

Every live acquisition uses the operator-bound executable, libraries, scope,
durations, remaining deadline and admitted output. [tools/live_session.py](../tools/live_session.py)
owns the shared host-wide installation lease, the legacy lease path, offline-window
markers, BetterDisplay isolation and windowed settings restoration.

- Keep the physical display primary. Use the qualified `EU4 Test` display at
  1920×1200, HiDPI off, with a 1728×1117 window and 27 px margin. Keep the whole
  window there and enable the focus guard explicitly, including historical plans.
- Refuse or terminate if isolation fails. Never activate EU4, fall back to the
  foreground, send global input or move unrelated windows.
- Preserve and restore settings and clean up only owned processes. Retain actual
  placement, foreground activation, ownership, cleanup and restoration
  observations. Library presence and display availability prove no isolation.

## Normal operating mode

Continuous autonomous migration is the intended normal development model. The
canonical route is one interactive native DSH goal per authorized session with
retained native history. The operator supplies the bounded envelope and submits
the standing goal once in a fresh browser session; DSH owns goal state,
continuation and history. Retries, reconnects, submissions or new goals never
renew the deadline. Adopting repository policy does not change running bindings
or activate permissions in an existing session.

Start the launcher for the candidate workspace with the desired `--minutes` and
live bindings. After profile composition and workspace registration it prints
the resolved candidate and validator, authorized minutes and UTC deadline,
live-enabled or offline-only authority, the role-separated cumulative source
policy (harness-development growth is accounted from the agreed baseline
`bd719b90`; autonomous migration growth is a separate informational account),
the evidence root, dedicated home and native `sessions/` directory, the pinned
save digest or its absence, and the scenario-aware `/goal` command with the
deadline. Open the URL reported by DSH, start a fresh session in the configured
candidate workspace, and submit the launcher’s printed command once. The
launcher selects gameplay when a pinned save and original GL are bound, with
retained replay as the fallback. Other bindings start with retained replay.

The operator sets the envelope; the agent chooses investigations and continues
across individual successes, failed experiments, guards, reconstructions,
rendering milestones, tooling fixes and consolidations. Only envelope
exhaustion, operator cancellation, a genuine mission-wide blocker or actual
mission completion ends work normally. Report unexpected server exit,
checkpoint failure, round-limit exhaustion and lost continuation as operational
interruptions distinct from scientific results.

### Ordinary O → G → M workflow and live tool usability

Start at the [current orientation](../docs/status.md#migration-orientation)
and check the active branch and binary identities. Use the
[reconstruction procedure](../AGENTS.md#1-mission-and-authority).
After establishing G dispatch, **run and evaluate O/G before porting or
reusing M**. Resolve missing evidence or discrepancies. If a concrete
question requires earlier exploratory M, record why, label the experiment
and return to the missing reconstruction and comparisons. Check corresponding
entry inputs before attributing a mismatch to a setter.

Adding a new G/M function reuses the existing infrastructure: implement or
reuse the faithful reconstructed engine entry, add one bounded row to the typed
registration table in `renderer/live/eu4_gl_live.cpp` (select with
`EU4_GL_LIVE_SITE=<site>`), export the exact normalized Metal replacement
symbol and update its existing row in `renderer/live/eu4_metal_live.mm`, rebuild
the admitted candidate libraries, and use `eu4_capture` (`gl-live`) or
`eu4_trace` (`gl-live`/`metal-live`) with the explicit site, function, exact
entry RVA and replacement symbol. For comparison, add one `LiveContract`
record to `LIVE_CONTRACTS` in `validation/function_compare.py`: declare its normalizer over the shared
`Invocation`/`RegionPair` access, its required semantic evaluator, its CPU
effects, any contract-declared `diagnose_inputs` and any supplemental
`gpu_effect`. Reuse the shared pointer-role, preservation,
snapshot, identity, field-comparison and result helpers; do not add another
observer, comparator, parser, emulator or function registry. Add the
independently authored positive and material-negative fixtures with the shared
`make_live_state`, `memory_region` and `patch_memory` helpers in
`tests/test_trace.py`; preserve distinct scientific controls and explicit
`failed_effects` where the contract establishes them. The consolidated
`_GfxCreateDepthStencilState`/`_GfxCreateBlendState` creation records and the
`_GfxSetDepthStencilState` snapshot record show the two ordinary extension
patterns (shared create-state evaluator; small setter callback plus shared
snapshot semantics). An authentic O/G/M trace and the dedicated
`eu4_live_compare` CLI establish the observed result; a synthetic fixture alone
does not establish authentic execution.

### Canonical live-enabled session

```sh
python3.14 dsh/run.py \
    --workspace <linked-candidate-worktree> \
    --validator <clean-trusted-validator-checkout> \
    --validator-commit <approved-full-sha> \
    --minutes 120 \
    --live-exe "<pinned-eu4-executable>" \
    --live-placement-lib <approved-placement.dylib> \
    --live-isolate-lib <approved-isolation.dylib> \
    --live-window-probe <approved-window-probe> \
    --live-capture-lib <pinned-original-gl-observer.dylib> \
    --live-continue-save <operator-pinned-save.eu4> \
    --live-candidate-gl .build/x86_64/libeu4-gl-live.dylib \
    --live-candidate-metal .build/x86_64/libeu4-metal-live.dylib \
    --live-timeout 120
```

Use `--live-timeout 120` (the launcher default) for sessions that trace post-init
invocations: Rosetta + LLDB spends ~45 seconds on process startup and shared-cache
fallback, so a 60-second timeout leaves ~45 seconds of inner trace budget and can
exhaust before later invocations (such as `_GfxInitializeTexture` inv 124).

Open the URL DSH reports in the browser; do not infer the port or repeat
authenticated URLs. The bound launch configuration supplies the candidate
worktree, validator, authorized duration, deadline, live bindings, persistent
ceiling, evidence root, dedicated home and session-history location.

A live-enabled session requires `--live-exe`, `--live-placement-lib`,
`--live-isolate-lib`, `--live-window-probe`, `--live-capture-lib` and a 15–120
second `--live-timeout` (default `120` when live). Both candidate
outputs are admitted at launch, must resolve to distinct paths, and may be
rebuilt during the session; `--live-candidate-metal` must not be combined with
`--live-capture-mode metal-live` (default `gl` when live). Offline-only sessions
must pass `--offline` explicitly; `--offline` is mutually exclusive with every
`--live-*` flag (including default-valued `--live-timeout 120` and
`--live-capture-mode gl`), and bare launches omitting both are refused before
admission, locks, or prerequisite checks. In `--offline` mode, `eu4_trace` and
`eu4_capture` are omitted from the mounted and recognized scientific tool sets,
the session injects an explicit offline-only notice (static research,
implementation, and offline diagnostics only; no live correspondence), and
`update_goal(complete)` is refused because an offline-only session cannot
establish live migration completion; expiry, checkpoints and genuine blockers
remain available.

Direct captures and function traces set `SDL_AUDIODRIVER=dummy` in the
EU4 process environment. This uses the audio backend bundled with the pinned
game and leaves persistent audio preferences alone.

These are technical session-provisioning requirements, not individual experiment
approvals. Live executions and candidate iterations need no approval
([AGENTS.md](../AGENTS.md#7-live-execution)).

A launch failure after the instructions are printed leaves no established
session. A late submission receives only the remaining time. Expiry permanently
closes scientific admission, even before a browser connects. The server may
stay up for inspection with its home and worktree locks held; terminate it and
resolve any remaining worker or restoration uncertainty before another
authorized launch. Never release locks early, renew a window through reconnect
or resume, automate the browser or add a supervisor.

## Between windows

1. Confirm [settlement](#deadline-cancellation-checkpoints), worker exit and
   restoration. Stop the previous server. Match the launch record's `settled`
   SHA to clean `HEAD` on `candidate`. Resolve uncertainty or pending edits
   through recovery before proceeding. Keep the same shallow store and
   workspace path, even after an operational interruption.
2. If trusted tooling changed, use the updated integration checkout for the
   launcher, plugin and privileged tools, and rebuild both Release architectures
   there (`cmake --build .build/arm64 && cmake --build .build/x86_64`) so the
   integration `eu4-gl-host` stays current for live workload preflight. Whenever
   a merged PR updates any `TRUSTED_ABI` file, also refresh the approved clean
   validator checkout (the launcher prints a non-blocking warning on drift;
   `eu4_qualify` stays authoritative). Candidate-side diagnostics run from
   the workspace. Apply only needed reviewed changes there as ordinary linear
   maintenance commits **outside DSH**, after settlement. For overlapping edits,
   reconcile the relevant hunks against the retained implementation. Avoid
   fetching integration history, rebasing, merging or replacing the tree.
   Rebuild affected outputs and reacquire affected observations before credit.
   Verify the previous settled SHA is still an ancestor and inspect the diff.
   Admission checks the full isolated chain again.
   Periodically prune large obsolete diagnostic directories under the ignored
   candidate `.build/` (preserving `.build/arm64`, `.build/x86_64`,
   `.build/.sandbox-*`, and any `.build/` negative-control path still referenced
   by `controls` in the active launch record); never delete retained evidence
   under `$EU4_EVIDENCE_ROOT/research/`.
   When a harness update changes the reviewed comparator revision or contract
   SHA, distinguish an unfinished active investigation from historical
   correspondence. Resume a genuinely unfinished active investigation on the
   next window without restarting it, discarding retained acquisitions, or
   reseeding the candidate: re-evaluate retained authentic acquisitions with
   the updated reviewed comparator wherever their binary identities and
   provenance remain applicable, repeat live acquisitions only where
   necessary, and reconcile `docs/status.md` with the recovered native
   scientific state. Revalidate a completed settlement's historical
   correspondence only when that correspondence is scientifically consequential
   (for example a pending obligation or a continuing claim); re-evaluate
   retained observations with the updated comparator and repeat live
   acquisitions only where necessary. When a historical settlement has merely
   lost current proof applicability, continue freely with the next material G
   gap instead of reopening the old settlement; record any genuine unresolved
   obligation in its dossier and `docs/status.md`.
3. Launch on the settled head (or its reconciled descendant) with a newly
   authorized window. A fresh DSH session is required because the owner guard
   rejects prior user messages. Native history remains available for inspection.
   The new goal resumes the implementation through Git, the short status and
   the active dossier. Keep unfinished experiments, their limits and the next
   unanswered comparison visible there.

For a changed brief, the operator can run the following from the trusted
checkout with `workspace` set to the existing linked worktree. Check that both
files are regular, tracked and free of local changes first. Inspect the diff,
then commit only the reviewed brief if it changed.

```sh
cp AGENTS.migration.md "$workspace/AGENTS.migration.md"
git -C "$workspace" diff -- AGENTS.migration.md
git -C "$workspace" commit -m "Refresh trusted migration instructions" -- AGENTS.migration.md
```

The launcher still refuses drift. DSH cannot checkpoint instruction edits.
No checkpoint or expiry requires a PR, review, independent qualification or
integration. Keep O/G, G/M and O/M checks with the work. Qualify meaningful
milestones independently and integrate coherent changes by separate decision.

To demonstrate continuity, compare two consecutive normal launch records and
native histories. Show the first window's live advance and settled commit,
the second window's starting SHA, reuse and further work on that chain, and
the common objective. Account for any intervening maintenance diff. Identify
receipts and limitations separately for execution and correctness.

## Native continuation

The permanent migration task is not complete merely because one scientific
result, function or rendering checkpoint has been established. The adopted
operating model reuses one interactive native goal and retained history across
individual successes and failed experiments. Automatic reuse of useful changed
work after a settled checkpoint under the same goal is the required behavior;
its demonstration is [implementation plan 5](../docs/assessment/implementation/05-native-continuation.md).
Integration controls cover first-owner admission in the native pre-step order,
stale, wrong-workspace and second-owner rejection, and automatic admission after
a settled checkpoint; they do not replace the browser-driven demonstration.
Only envelope exhaustion, operator cancellation, a genuine mission-wide blocker
or actual mission completion ends work normally. Operational interruptions are
reported separately. The [two-window demonstration](../docs/status-history.md#persistent-candidate-continuation)
records the handoff, scoped observations and remaining discrepancies.

## Scientific tools

| Tool | Implementation | Execution root | Role |
| --- | --- | --- | --- |
| `eu4_research` | `tools.research` | candidate worktree | confined diagnostic |
| `eu4_emulate` | `tools.emulate` | candidate worktree | confined diagnostic |
| `eu4_replay` | `tools.replay` | candidate worktree | confined candidate diagnostic |
| `eu4_compare` | `tools.compare` | candidate worktree | confined diagnostic |
| `eu4_translate` | `tools.shader_translate` | candidate worktree | confined candidate diagnostic |
| `eu4_function_compare` | `tools.function_differential` | candidate worktree | confined candidate diagnostic |
| `eu4_inspect` | `tools.evidence` | candidate worktree | confined diagnostic |
| `eu4_live_compare` | `validation.function_compare` | candidate or trusted integration checkout | diagnostic correspondence |
| `eu4_progress` | native EU4 plugin | DSH session | scientific progression |
| `eu4_capture` | `tools.capture acquire` | integration checkout | privileged operational owner |
| `eu4_trace` | `tools.trace` | integration checkout | privileged operational owner |
| `eu4_qualify` | `validation.qualify` | approved validator checkout | independent qualification |

### Canonical scientific requests (verified against the interfaces)

Use the smallest request that answers the question. Follow a known trace
reference directly. To discover evidence, start with a small page and advance
only as needed. `evidence:<path>` resolves under `$EU4_EVIDENCE_ROOT/research/`.
Omit `out` for replay and translation to get a fresh directory under `.build`.
The result names the candidate-relative directory as `out`. Replay keeps long
observation streams in that directory and returns their path and a short preview.

For `eu4_trace`, send register and memory selectors as arrays. A normal
selector captures both phases. Use `@exit` for newly returned objects.
Omit `invocation` and `count` for a single first call or supply unquoted JSON
integers (1–1,000,000 and 1–64 respectively). Only G takes `site`.
For native controls and the full suite, [build both architectures](../README.md#build).
Live libraries and the original executable are x86-64. The development
hosts normally run on arm64.

| Workflow | Request |
| --- | --- |
| `eu4_research` | `{"operation":"decompile","target":"_GfxSetPrimitiveType","limit":1200}` or `{"operation":"resolve","target":"0x15ea76f"}` |
| `eu4_inspect` inventory including trace summaries | `{"limit":5,"offset":0}` |
| Inspect retained workload or trace | `{"input":".build/experiments/workload"}` or `{"input":"evidence:dsh-trace-6naxp852"}` (omit `input` to enumerate evidence) |
| Replay workload | `{"backend":"gl","input":".build/experiments/workload","out":".build/experiments/replay"}` |
| Compare images | `{"reference":".build/experiments/expected.bgra","actual":".build/experiments/replay/result.bgra","width":4,"height":4,"reference_origin":"lower_left","actual_origin":"lower_left"}` |
| Translate shader input | `{"input":".build/experiments/workload","out":".build/experiments/translate"}` |
| Emulate original function | `{"request":".build/experiments/emulate.json","out":".build/experiments/emulate"}` |
| Function differential | `{"function":"gfx_set_constant_buffer","experiment":".build/experiments/cb.json","out":".build/experiments/cb-diff"}` |
| `eu4_live_compare` | `{"reference":"evidence:dsh-trace-jzgioqvu","candidate":"evidence:dsh-trace-fl2bn5r7","out":".build/experiments/live-diff"}` |
| `eu4_trace` original | `{"function":"_GfxSetPrimitiveType","rva":"0x15ea76f","mode":"gl","registers":["rdi","rsi","rax"],"memory":["handle=rdi:0:8","state=rdi:8:12:indirect"],"invocation":1,"count":1}` (the tested primitive-setter observation; it is a boundary trace, not a complete function-comparison experiment) |
| `eu4_trace` reconstructed | exact O/G pair used for the vertex-binding comparison: `{"function":"_GfxSetVertexBuffers","rva":"0x15ebf41","mode":"gl","registers":["rdi","rsi","rdx","rcx","r8","r9","rax","rbp","rsp","rip"],"memory":["handle=rdi:0:8","master=rdi:100:269:indirect","buffer_element=rdx:0:8","buffer_header=rdx:0:12:indirect"],"invocation":1,"count":1}` for O (`evidence:dsh-trace-jzgioqvu`); change `mode` to `"gl-live"` and add `"replacement":"eu4_gl_live_set_vertex_buffers","site":"vertex_buffers"` for G (`evidence:dsh-trace-fl2bn5r7`) |
| Selected live presentations | `{"mode":"gl","selection":{"present_indices":[1,302,613]}}`. Use the same selection with `gl-live` or `metal-live`. |
| Replayable live workload | `{"mode":"metal-live","selection":{"present_indices":[1,2],"intent":"workload"}}`. Use the same bounded startup request with either GL mode. |
| Bounded replay and transfer observation | `{"backend":"metal","input":".build/experiments/workload","out":".build/experiments/replay","observations":["5:destination"],"stop_after":5}`. |
| Qualify settled checkpoint | `{}` or `{"case":"synthetic-gl"}` |

### Continue authentic exclusive-Metal execution

After building the admitted x86-64 candidate (`eu4-metal-live`), invoke
`eu4_capture` directly with `mode: "metal-live"` and the admitted prepared
association (no separate `tools.capture prepare` step required):

```json
{"mode": "metal-live", "prepared_association": "evidence:e3b-consolidated-association"}
```

Normal Metal acquisitions use the direct `mode` interface. Use
`{"mode":"metal-live","selection":{"present_indices":[1,613]}}`
to retain both selected presentations, adding the association where applicable.
The prepared request flow remains available for original and reconstructed GL;
normal Metal captures must use the direct request interface, while a prepared
Metal request is admitted only with `explore` as an exploratory diagnostic.
Use the same selection with `gl` or `gl-live`. The report lists each retained
image, extent, layout, caller and engine presentation index. An ordinal and
caller identify the observed execution boundary. Establish the scene and
inputs independently before claiming a rendering result.

The pinned executable and fixed observer/display libraries come from the
current `live.capture.files` binding; `mode: "metal-live"` resolves the authorized
`.build/x86_64/libeu4-metal-live.dylib` candidate output. A settled expected
unsupported boundary is returned as a normal result (with `ops_executed`,
`caller_rva` and `boundary_reason` in `observed_boundary`) and permits the next
step; it does not by itself establish general equivalence.

The verified `_GfxSetPrimitiveType` emulation request is:

```json
{"entry_rva":"0x15ea76f","end_rva":"0x15ee015","max_steps":64,
 "scope":"instruction_window","registers":{"RDI":"0x101de4000","RSI":"0x9"},
 "regions":[{"address":"0x101de4000","bytes":"0041de0101000000","access":"read"},
            {"address":"0x101de4100","fill":0,"size":16,"access":"read_write"}]}
```

It executes 16 original instructions, returns normally with `RAX=4`, and leaves
`master+8 = 4`; the equivalent request without the writable master region is
refused as `unsupported` with one undeclared access. This selector-9 result is
emulated-original evidence; the admitted original observation
`dsh-trace-mp9fgfgr` is separate (entry `RSI=4`, `master+8` dword `4 → 5`,
exit `RAX=5`), and exclusive-Metal observation remains pending.

A function-differential experiment used by `eu4_function_compare` is a complete
JSON object including `function`; the tested `gfx_set_constant_buffer`
experiment is:

```json
{"function":"gfx_set_constant_buffer","entry_rva":"0x15ec36a","end_rva":"0x15ec3b5",
 "max_steps":64,"scope":"function_invocation","return_rva":"0x15ec3b5",
 "original":{"name":"_GfxSetConstantBuffer","scope":"function"},
 "regions":[{"address":"0x101de4000","bytes":"0041de0101000000","access":"read"},
            {"address":"0x101de4100","size":512,"fill":0,"access":"read_write"},
            {"address":"0x101de4300","bytes":"10000000000000000000000000000000","access":"read"}],
 "registers":{"RDI":"0x101de4000","RSI":"0x101de4300","RCX":"0x0","R9":"0xffffffff",
              "RDX":"0x2","RAX":"0x6000007c7140","RBP":"0x306fe0180"}}
```

The `_GfxSetPrimitiveType` trace selectors omit inputs required by the
`_GfxSetVertexBuffers` contract in `validation/function_compare.py`; use the
complete O/G vertex-binding selectors above for function comparison. Exit-only
memory is selected with `name@exit=source:offset:size[:indirect]`; other memory
selectors capture both entry and exit.

Diagnostic operations execute the candidate revision under confinement so a
candidate can develop, run and checkpoint a new scientific scope or comparison
without changing the pinned acquisition or validator authorities. Comparison
and inspection results are diagnostic even when they report exact agreement.
Only `eu4_qualify` submits a settled checkpoint to the approved validator;
candidate-provided code never supplies the independent verdict. The
launcher-bound interpreter, fixed module, argument arrays and operator
configuration remain pinned to the integration checkout for privileged
operations.

The bounded session guard admits only confined scientific and development
tools, including `eu4_capture`, `eu4_trace` and `eu4_live_compare`; unconfined
tools are refused. Native `read`/`grep`/`glob`/`read_image` paths are confined
to the candidate workspace and refuse harness-development docs (`AGENTS.md`,
`docs/budget.md`, `docs/assessment/`, `docs/plans/`); `read` and `grep` also
admit files strictly inside the active session's private `spillStore` directory
so spilled tool output remains inspectable without widening host reads. Use the scientific tools for admitted diagnostic
evidence. The macOS runner used for shell jobs and candidate science admits
read access to the candidate (excluding those harness-development docs), its isolated Git store, the static corpus,
selected diagnostic data and the required platform tools (prepending the
launcher-resolved compiler and `git` directories to `PATH` so `git`,
`llvm-objdump`, the resolved `nm`/`otool` toolchain and candidate source
provenance bypass the `/usr/bin` `xcrun` shim; admitting Homebrew configuration
reads for Node; isolating `HOME`/`TMPDIR` under `.build/.sandbox-{home,tmp}` so
sibling `.build/` test evidence roots are not rejected as temporary storage, and
exposing the optional
read-only universal (`arm64`/`x86_64`) static `glslang`+`SPIRV-Cross` prefix
via `EU4_SHADER_DEPS_PREFIX`, defaulting to `~/.local/share/eu4-shader-deps`
when present). Candidate
subprocesses have workspace writes and no network access. Native `eu4_*`
tools expose standard JSON Schema object
parameter definitions (`type: "object"`, `properties`, `required`,
`additionalProperties: false`). Confined
`bash` commands may use DSH's existing managed background job interface
(`run_in_background`, with `job_output`/`job_kill`) for long-running offline
diagnostics; settlement kills and confirms those jobs before checkpointing.
Each tool maps model arguments to an argument array and spawns the Python
module through DSH's subprocess service; there is no Python tool dispatcher.
Every model-supplied path is interpreted relative to the bound candidate
workspace. Admission refuses absolute paths, escaping paths and symlink targets
outside the workspace. An absent output is checked through its nearest existing
ancestor. The subprocess sandbox continues to govern execution. `.build/` is the normal
scratch location for development output. Only completed JSON objects are
accepted: exit 0 or 1 returns the result object, a signalled process is an
interruption, and malformed, truncated, scalar/array or unexpectedly exited
output is an execution failure. Exit 0 means the requested operation succeeded;
exit 1 carries a structured negative result such as divergence, missing
dispatch, an unsupported observation, a game crash or failed cleanup. Exit 2 is
a request refusal without a usable result and is correctable by the agent.
Exit status never establishes correctness.

Operational failures terminate the bounded session immediately instead of
waiting for repeated blocked goal rounds: a missing or unregistered EU4 tool, a
tool process that cannot start, hits a Seatbelt/sandbox denial, overflows its
response buffer, or returns malformed/empty output from a privileged tool or an
unmodified harness module, an explicitly unavailable prerequisite
(`status: "unavailable"`, `"identity_mismatch"` or `"timeout"`, or a
non-`candidate` qualification prerequisite case `missing_toolchain`,
`missing_evidence`, `inapplicable_environment` or `invalid_provenance`), or a dedicated
live tool's operational failure or unsettled acquisition blocks the native goal
with code `operational-error`. A candidate-side `eu4_qualify` provenance
refusal (`case.id == "candidate"`, `status: "invalid_provenance"`, e.g. a
candidate that legitimately evolved a pinned `TRUSTED_ABI` header) returns the
structured `fail` report normally instead of terminating the session. When a non-privileged candidate-worktree tool
(`eu4_live_compare`, etc.) fails with an exception or malformed output traceable
to a Python file modified in the candidate relative to its shallow anchor (with
no Seatbelt, spawn, buffer-overflow or prerequisite failure), the plugin returns
a recoverable `ToolError` so the agent can fix its candidate code and re-test
instead of terminating the session. The blocked reason and the launch record retain the failed tool, request,
concrete failure, latest durable checkpoint, unresolved operational state
(including settings restoration), launch record path and session-trace
location. Valid scientific results — mismatches, divergences, unsupported
functions, inconclusive experiments, absent/ambiguous research queries — are
returned normally and never terminate the goal. The agent can still report a
scientific blocker through the existing goal mechanism.

Before settings preparation or launch, the shared display preflight retries
once when the identified virtual display temporarily has no current mode or
is inactive despite otherwise matching the required geometry and primary display
checks. It rediscovers and fully qualifies the display under the same lease and
deadline. A successful retry adds a one-line tool notice and records both
observations in the display restoration receipt. A terminal display refusal
returns the reason, retry disposition, and launch record path. The launch
record retains the observations even when no acquisition starts. A later
operational failure also retains any recovered preflight observations in the
launch record, including failures before the restoration receipt exists.
The tool does not replay the live call itself.

Direct disposable diagnostic outputs belong under ignored `.build/diagnostics/`
or `.build/experiments/`; durable acquisitions stay under the evidence root.

`eu4_research` is the canonical retrieval-first static research interface. It
reads the retained indexed EU4 corpus only; routine research needs neither
`JAVA_HOME` nor `GHIDRA_INSTALL`, and never launches Ghidra, copies the corpus,
rebuilds the index or writes the database. The corpus directory is
`EU4_RESEARCH_CORPUS` when set (an absolute retained export directory holding
`index.sqlite` and `provenance.json`), otherwise the ignored `static-research/`
directory of the primary checkout, resolved identically from every branch and
linked worktree. Before acquiring locks or starting the clock the launcher
protects the resolved location against candidate and temporary storage overlap,
then opens and closes the same immutable database used by retrieval. Missing
files, pending WAL data, incomplete schema and mismatched provenance stop
preparation here. The launcher passes the absolute path through the bound
environment to confined candidate execution. The operator
may set `EU4_RESEARCH_CORPUS` to override the shared default. The retained
`index.sqlite` and `provenance.json` must be regular non-symlink files; WAL
inspection and SQLite access use the same resolved database path.
The same resolved binding protects output admission: `--out` may not target the
corpus or any descendant. The model cannot choose a database path, executable
identity or export revision.

Operations are `resolve`, `search_text`, `function`, `decompile`, `callers` and
`callees`. `resolve` accepts an exact symbol or 0x-prefixed function-entry RVA
and returns exact matches before partial candidates; partial matches and
name-only candidates (where the retained corpus has no signature information for
an explicitly signed query) are explicitly marked and are not verified
identities. Exact full signatures take precedence and an explicitly incompatible
corpus signature or qualifier is never transformed into an exact match. For an RVA that is not an
exact entry but is a recorded callsite in `call_edges`, `resolve` reports the
requested address, actual containing entry, function identity and
`relation: interior-callsite`; it does not guess an owner from the nearest
preceding entry when reliable extent information is absent. Full demangled
signatures with parameters resolve to the corresponding retained identity when
unambiguous. Identity matching distinguishes an absent signature from an
explicit empty signature (`Foo` vs `Foo()`) and preserves parameter lists and
trailing qualifiers (`const`, `volatile`); distinct overloads and namespaces are
not conflated. LLDB extraction returns the raw observed spelling and
normalization happens once in comparison/replacement checks, removing only one
Mach-O leading underscore. A same-base observed explicit signature can
reconcile a requested short name (for example an authentic full-signature frame
with a short request); an explicitly requested signature must be established by
the observed explicit identity or a compatible explicit corpus alias and is
never inferred solely from signature-less aliases. If a known explicit matching
corpus alias contradicts the request, a short alias cannot override that
contradiction. A short, qualified, mangled or demangled original spelling is
reconciled through the exact-entry retained corpus aliases after verified
executable, exact entry and observed-frame checks; a required unavailable or
identity-mismatched corpus is an operational prerequisite failure, never a
successful identity resolution or ordinary incomparability. Original admission
and the differential's authentic scope check the independently decisive entry
RVA before name reconciliation, so an entry mismatch never consults the corpus.
`eu4_function_compare` preserves that operational classification for an
authentic acquisition report (exit 1 unavailable, blocking the goal) rather
than returning a correctable request refusal. Replacement symbols require exact
normalized identity. Comparison admission uses the admitted authentic original
observation identity when available; when only candidate observations exist it
uses declared request-declaration identity, which requires independent explicit
signature support at the exact entry for every signed spelling (including empty
parameters and qualifiers) and resolves the local corpus once per comparison.
Contract selection reuses that resolved identity. Both use the same canonical
identity helpers (`trace.same_function_identity`) rather than raw string
equality. `search_text` queries the
FTS5 pseudocode index; `function` returns compact metadata; `decompile` returns
pseudocode; `callers` and `callees` return individual callsite edges with
resolution and external/ultimate-external symbols. Representative calls:

```json
{"operation": "resolve", "target": "_GfxSetConstantBuffer"}
{"operation": "search_text", "target": "\"glBindFramebuffer\"", "limit": 20}
{"operation": "function", "target": "0x15ec36a"}
{"operation": "decompile", "target": "0x15ec36a", "offset": 0, "limit": 8000}
{"operation": "callers", "target": "_GfxSetConstantBuffer", "limit": 30}
{"operation": "callees", "target": "0x15e8ea0", "limit": 50}
```

Collection operations return at most 256 rows (default 100; `resolve` and
`search_text` default 20) and supply `next_offset` for stable continuation;
`decompile` pages Unicode characters (default 8,000, maximum 16,384) using
`offset` and `limit`; search excerpts are bounded to 512 characters and a
serialized response above 256 KiB returns an `invalid` result asking for a
smaller page; symbol and RVA targets are bounded to 4,096 characters and this
serialized bound applies to error results as well as successful results.
Responses carry the verified corpus identity and
`evidence_tier: "static-analysis"`; status distinguishes `present`, `absent`,
`ambiguous`, `not_decompiled`, `invalid`, `unavailable` and
`identity_mismatch`. The corpus must be fully checkpointed: a nonempty
`index.sqlite-wal` is refused as `unavailable` and must be prepared outside
routine retrieval; an absent WAL or zero-byte WAL is admitted. FTS5 syntax
supports quoted phrases, `AND`/`OR`/`NOT` and prefix `*`; its default
`unicode61` tokenizer is case-insensitive and treats punctuation and
underscores as separators, so code punctuation, hexadecimal literals and
substrings are not literal matches. Query-parser failures (including
`no such column`, unterminated strings and unknown operators) return a concise
`invalid` result, while genuine database failures remain `unavailable`.
Retrieval covers the retained decompilation and call-edge export (including
its failed decompilations, absent thunks, unresolved indirect calls and
historical qualification limits in
[docs/evidence.md](../docs/evidence.md#static-reverse-engineering-corpus));
it is a static-analysis lead, not verified native behavior.

`eu4_emulate` runs one bounded emulated-original function experiment through the
pinned Ghidra project. When `GHIDRA_INSTALL` and `JAVA_HOME` (auto-detected from
standard Homebrew paths `/opt/homebrew/opt/ghidra/libexec` and
`/opt/homebrew/opt/openjdk@25/libexec/openjdk.jdk/Contents/Home` if unset) and
`$EU4_EVIDENCE_ROOT/original/ghidra_project.json` are valid at launch, `dsh/run.py`
binds them read-only in Seatbelt (admitting only the literal `ghidra_project.json`
file and its resolved `project_dir`, while keeping `original/functions/` and
`original/rendering/` denied) plus a dot-free `EU4_GHIDRA_TMP` staging directory
under `/private/tmp/eu4-ghidra-*`. If Ghidra/JDK or the project metadata are
absent, `emulateAvailable` is bound to `false` and `eu4_emulate` is omitted from
the mounted session tools so unprovisioned sessions never terminate on a missing
emulation prerequisite. Ghidra is also used by the supplementary function
differential's exact function-body scope check; neither is part of routine
indexed retrieval.

`eu4_inspect` summarizes a workload (operation, resource or program), a
retained `native-trace` acquisition (`acquisition.json` digest, `artifact-admission`
summary, `eu4_trace`-ready request selectors, lifecycle, optional Metal report
summary with `present_count` and `tail_events`, and bounded paged
invocations), a retained `metal-capture` (`dsh-metal-*` or `dsh-metal-*/metal-live`,
including receipt header up to 4 MiB or `omitted` if larger, report header with
`ops_executed`/`caller_rva`/`init_witness`/`direct_observation`/`direct_window`/`direct_failed`/`tail_events`, and paged `events`
supporting negative `offset` for tail slicing), a retained `gl-capture`
(`dsh-capture-*` or `dsh-capture-*/acquisition`), or a `prepared-association`
(`association.json` and paged confined `program.json` summaries) from declared
metadata without reading workload or shader payload bodies; individual capture
inspections also include a declared `workload` summary bounded to 8 MiB
(`declared: true`, never read during broad discovery; omitted safely if
oversized or invalid);
other directories return a correctable exit-2 request refusal. With no input it
enumerates admitted evidence; under autonomous confinement (`EU4_AGENT_EVIDENCE`)
it suppresses inaccessible protected collections and orders `research` entries
newest-first. The research listing supports lightweight metadata filters (`kind`: `trace|gl-capture|metal-capture`,
`mode`: `gl|gl-live|metal-live`, `function`, and hex/decimal `caller_rva`) narrowed by directory prefix
and small request metadata before pagination, then enriches only the paginated page. Summaries separate
`requested` metadata from `observed` report/observation metadata (so failed captures with valid request
metadata remain discoverable). Retained evidence inspections report `inspector_source` rather than
top-level `source` (candidate-workspace workloads keep `source`). GL capture receipts include `cleanup`.
Each metadata file is limited to 64 KiB for discovery. Oversized or malformed metadata and linked native
directories leave the directory listed without a summary. If a response would
exceed the worker's 512,000-byte limit, reduce `--limit` and continue with
`--offset`. On the reviewed evidence tree,
`python3.14 -m tools.evidence --limit 5 --offset 147` showed the retained
`dsh-trace-dt6mc_u4` blend observation. Offsets change as entries are added.

Use `evidence:<path>` for trusted DSH acquisitions, the consolidated loading
shader association and the retained menu-frame input. Paths are relative to
`$EU4_EVIDENCE_ROOT/research/`. For example, inspect the menu workload with
`evidence:g2/menu-frame/input`. The independent validator retains its own
protected references and operates from the trusted checkout. If additional
diagnostic data is needed, curate an extract with its evidence identity.

`eu4_replay` accepts an ordered `<operation>:<target>` observation schedule.
`eu4_compare` uses the reviewed worker for retained live images. Use
`evidence:<acquisition>/<raw-dir>/<image>` for both paths. GL frame files use
`frame-N-pre.bgra`. Metal uses `checkpoint-present.bgra` and
`checkpoint-present-later.bgra`.

`eu4_translate` translates the used programs of a retained workload into derived Metal artifacts.
`eu4_replay` executes the candidate checkout and its development hosts.
`eu4_function_compare` compares one candidate function with an admitted authentic
original-function trace acquisition under `evidence:<id>` in `gl` mode,
optionally selecting `--invocation`. When no observation is supplied, it executes
the declared instruction window or whole invocation as supplementary
emulated-original evidence through the pinned Ghidra project. It records the
executing workspace, HEAD, dirty status and host digest as candidate source
context; build association remains unverified.
These are development diagnostics, not independent qualification, which runs
from the approved validator checkout with its own compilation and observation.

`eu4_qualify` takes only an optional `--case`. It submits the last settled
checkpoint, never the uncommitted state of the current round: the candidate
worktree must be clean and HEAD must equal the last successful end-of-round
commit, otherwise the tool returns a precise diagnostic. The candidate,
validator, commit identities and fresh trusted output directory are bound by
the launcher; the result includes the retained `qualification.json` location.
Its fixed module root and bound environment are not a general privileged
command interface; if the deployment cannot establish that separation, run
qualification manually instead.

### Original-run stability

Pass `stability_references` with one to seven additional verified O frames
alongside the original `reference` and the G or M `actual`. Pass another O
frame as `held_out`. Each image must come from a separate launch and
correspond to the same engine presentation. The held-out run and candidate
are evaluated against pixels that agree exactly across the mask-building O
runs. The default `minimum_stable_percent` is 10 for the coverage diagnostic.
The top-level `exact` applies to the reference–candidate full-image pair.
`stability.candidate.exact` measures equality inside the mask.
`ensemble_exact` applies to full images across the original reference set and held-out control. The result reports
whether capture evidence is verified and the execution boundary matches.
Scene and input correspondence remain a separate evidence requirement.

### Post-transfer destination contents

Select the logical destination of a resolve effect on O, G or M. For the
Window 11 caller:

```json
{"mode":"gl","selection":{"function":"_GfxResolve","caller_rva":"0xed7926","occurrence":1,"resource":"destination","phase":"after"}}
```

Change mode to `gl-live` with the applicable site, or to `metal-live`.
Compare the retained `destination-post.bgra` files through `eu4_compare`.
The witness records the native operation and destination identity. The
readback is ordered after the selected effect and before subsequent
writes. Native GL `transfer` and `submissions` selectors remain available
for API-level diagnosis.

### Direct clear effect

Select one direct clear on O, G or M with `start_clear` and an explicit
`caller_rva` (for the demonstrated clear, `0x146e986`). On `gl-live` use the
`clear` or `all` site so the reconstructed installation is committed. A
qualified observation records the executed `_GfxClear` boundary, caller,
demonstrated invocation and logical target role; judge its retained
`observed-0-post.bgra` through `eu4_compare --reviewed-frames <revision>`.
Use effect `clear-target-pixels` with `effect_occurrences` for that boundary in
`eu4_progress`. Full-color clears on supported `1×` and `4×` targets are admitted
(matching sample counts required); this establishes **resolved color-pixel**
correspondence, not per-sample values or depth/stencil contents. An unqualified
clear remains a diagnostic observation (with `clear_witness_rejection` surfaced
when omitted) and cannot advance or settle the investigation.

`state.settlement` holds only the latest settled top-level investigation. When
`eu4_progress defer` pops the last active question or a session starts / changes
checkpoint, live library binaries, or workspace mutations with no active question,
the plugin reconciles `state.settlement` using that settlement's own records via
the authoritative `--progress` proof worker (never treating unevaluated records or
proof-worker failures as invalidation). Active background jobs (`activeJobs()`)
clear cached reconciliation and block `update_goal(complete)` until jobs finish
and a fresh `pre-step` reconciliation completes; `classifyStatic` validates that
the proof worker accounts for every submitted record ID exactly once across
`applicable` and `rejected`, failing operationally on incomplete or malformed
responses. Launch-time `TRUSTED_ABI` drift notices distinguish integration drift
(refresh validator before the next session) from candidate drift (`eu4_qualify`
reports `invalid_provenance`). The sandbox prepends the operator-controlled Python
3.14 `bin` directory ahead of `/usr/bin` so `python3` matches the bound interpreter.

### Scientific progress

Use `eu4_progress` `{"action":"status"}` to inspect a compact, bounded view of
the active investigation (count plus recent results), latest settlement
(`correspondence`: `"og"` or `"ogm"`, tri-state `applicable`, optional
`applicable_reason` when `null`, bounded `invalidated` and granular
`rejection_reasons`), and deferred summary (`deferred_count` plus up to 5 recent
entries). When no investigation is active and no background jobs are running,
`status` performs the same read-only settlement reconciliation as `agent/pre-step`
if needed (so a same-step `bash` call does not leave a stale `applicable: null`),
without mutating scientific state except reconciliation transitions. Canceling a
pending `status` call leaves the previous reconciliation unchanged and does not
fail the session. `applicable: true` means current applicability was established,
`false` means it was checked and rejected, and `null` means it is not yet
established (`applicable_reason`: `"proof_unavailable"`,
`"active_background_jobs"`, `"active_investigation"`, or
`"pending_reconciliation"`). Historical rejection reasons remain visible. Before
settings changes or launch, `tools/candidate.py` validates the digest-verified
candidate snapshot with the resolved `nm` and `otool` toolchain (bypassing the
`/usr/bin` `xcrun` shim; the launcher binds their absolute paths into the
privileged worker environment), using the session cancellation and remaining
deadline.
It checks exported replacement symbols and the selected
`__TEXT,__eu4_gl_sites` selector, wrapper and RVA (including default
`depth_state` and `all`) so a typo returns a correctable request refusal while
inspection failure (with the tool's refusal detail) or cancellation is
operational. Selector and RVA validation
requires the embedded `__TEXT,__eu4_gl_sites` index; an older GL library without
it is refused with a rebuild message when that check is needed. An unexpected post-launch
`gl-live` exit 3 without `gl_refusal` still fails operationally with a
startup/install diagnostic. Status summarizes complete entries with counts (including omitted counts for dependencies, recent
results, deferred investigations and effect lists) and shortens only descriptive
question prose; question and comparison IDs, entry and caller RVAs, effect names
and dossier paths are always returned exactly. Oversized responses rely on the
existing DSH spill fallback instead of truncating scientific identifiers;
underlying scientific state remains lossless.

Use `eu4_progress open` for one material scientific gap. Supply `question`,
`effects`, and `scope` with `entry`, `caller` and `invocations` keyed by
`gl`, `gl-live` and `metal-live`. For example:

```json
{"action":"open","question":"Do the resolve arguments and destination header correspond at this call?","effects":["resolve-arguments","resolve-header-preservation"],"scope":{"entry":"0x15ece13","caller":"0xed7926","invocations":{"gl":1,"gl-live":1,"metal-live":1}}}
```

Use the returned `id` for `depend`, `advance` and `settle`. A dependency
also takes a question, scope, effects and a causal `reason` with a research
or evidence reference. `advance` checks relevant O/G results. Once `advance`
reaches `stage: "metal"` and G/M + O/M comparisons are recorded, call `settle`
directly with `dossier` (no redundant second `advance` needed). Pass
`og_only: true` on `settle` to close an O/G-verified investigation
(`correspondence: "og"`, `metal_correspondence: "unestablished"`) during
G-focused work without requiring Metal comparisons; record remaining Metal
obligations in dossiers and `docs/status.md` (since `state.settlement` holds
only the latest root settlement). `update_goal(complete)` refuses mission
completion when the latest root settlement is `correspondence: "og"`, without
blocking O/G settlement, checkpoints, expiry, or subsequent investigations. A
nested `og_only` dependency contributes O/G evidence to its parent, while full
O/G/M parent settlement still requires full triangles for that dependency.
`settle` (without `og_only`) checks O/G, G/M and O/M results and takes the
`dossier` reference. Add new effect obligations through `effects`. Confirm that
the comparator can evaluate the named effects from the available observations.
For consequential edits, send `changed` (`gl`, `metal` or `contract`) with
`reason` before recording fresh comparisons. Retrying `advance` with `changed`
marks the fresh comparisons stale again. After recording them, send `advance`
with the investigation ID. The Metal invocation may be omitted at opening.
Supply `scope` and `reason` with `advance` or `settle` to refine
correspondence. Completed dependencies contribute their effect evidence to the
parent. Each effect uses corresponding O/G/M observations. A question may
require different observations for different effects.

A verified GL/G capture (`isolated: true`, `loaded: true`, clean owned
termination, verified display restoration) that reaches its `deadline` or exits
cleanly before observing the requested boundary preserves `stopping_reason` and
returns `operational.ok: true`, `ok: false`, and `scientific.status: "incomplete"`
instead of terminating the session. Missing isolation/libraries, crashes,
nonzero exits, cancellation, uncertain reaping, failed restoration, and
present-but-malformed or non-regular observations remain strictly rejected.

Scientific transitions are independent of Git checkpoints. The launch record
carries the active question and its parents. Progression re-admits retained
observations in the reviewed integration checkout and checks the corresponding
comparison revision and bound binary. Candidate acquisitions record whether
the bound Ninja target was current at snapshot time. Before granting credit,
progression checks that the target is still current and the binary digest
matches. Documentation edits and changes outside that target's inputs
preserve applicability. Earlier captures without this build observation remain
diagnostic. After consequential edits, rebuild and reacquire affected
observations. Settlement establishes scope for the observed binaries, with
source-to-binary association recorded as unverified.

Reconciliation distinguishes historical correspondence (established for the
observed binaries), current proof applicability, and outstanding migration
obligations. When a comparator update or library rebuild invalidates the latest
root settlement, `reconcile()` records `settlement.invalidated` and concrete
`settlement.rejection_reasons` (reusing the same library-state checks for CPU
and GPU proofs) **without resurrecting the settlement onto `active`**. You may
`defer` or `open` new G-first investigations without re-running proofs on the
stale settlement. Carry genuinely outstanding material obligations (such as
pending Metal verification or consequential revalidation) in dossiers and
`docs/status.md` before replacing the single settlement slot. A successful root
settlement that replaces the previous slot reports its compact summary under
`replaced_settlement` (correspondence, scope, effects, dossier and outstanding
applicability concerns) and instructs preserving unresolved obligations in the
existing documentation workflow. `update_goal(complete)`
continues refusing completion when the latest settlement is `og`-only,
invalidated, or un-reconciled (and a valid latest settlement alone never proves
mission-wide completion; cumulative and end-to-end live evidence are required).
Necessary dependencies keep their effect obligations attached to the parent
until settlement. If a dependency loses applicability, revisit it using its
original scope. Normal Metal traces and captures must use the direct `mode`
interface and match the active `stage: "metal"` investigation's scope (entry
RVA and caller when specified) and recheck active O/G evidence. Prepared
requests remain available for O/G; a prepared Metal request is admitted only
with `explore`. Pass `explore` with a concrete diagnostic question concerning
existing Metal behavior; exploratory observations cannot record exact Metal
comparisons or bypass scientific progression requirements.

`eu4_live_compare` diagnostically compares two retained acquisitions under the
correspondence and effect contract: original against reconstructed GL, original
against exclusive Metal, or reconstructed GL against exclusive Metal. Both
operands must be retained acquisitions named as `evidence:<directory>` under the
research destination; a candidate-workspace document is a development diagnostic
and is refused. A reconstructed reference is admitted only against the Metal
candidate, and the same acquisition is never a scientific pass. It runs from the
candidate checkout so candidate comparison changes execute under the same
confinement; the candidate supplies observations, never an independent verdict.
The result is `exact`, `divergent`, `incomparable`, `incomplete` or
`unsupported`, labelled diagnostic even for `exact`. Optional
`reference_invocation` and `candidate_invocation` select specific 1-based
invocations from retained traces and, when both are explicitly supplied, allow
paired post-init comparisons whose invocation index shifted because Metal
replaces `_GfxInit` (while still strictly enforcing identical `caller_rva`,
executable identity, function identity and provenance; recorded in
`identity.invocation_correspondence`). An unsupported function or
entry effect is reported explicitly rather than mapped to another comparator.

Use `reviewed: true` without `out` for the JSON-only comparison from the
launcher-bound integration revision. It uses the same admitted references.
During an active investigation, candidate comparisons also run and report the
reviewed comparison for that pair. For a candidate negative control, select admitted observations with a known
material mismatch and pass `control: true`. For a new `LiveContract` without a
prior broken trace at that entry RVA:
1. Obtain or reuse an admitted original (`gl`) observation at the function entry.
2. Introduce a targeted, material defect in G.
3. Build and acquire the divergent `gl-live` observation.
4. Run `eu4_live_compare` with `control: true` into a fresh `.build/` directory.
5. Restore the correct G implementation and rebuild.
6. Acquire the corrected `gl-live` observation.
7. Run the positive comparison with the recorded negative-control ID in `controls`.
8. Settle verified O/G correspondence with `og_only: true`.
Both comparisons must use the same unchanged comparator digest, function entry,
and covered material effect across both reference and candidate observations.
Record the scientific justification in the dossier. In the comparator, set
`failed_effects` and non-empty `findings` on a divergent result to the effects
actually demonstrated incorrect by the control. Progression re-admits both
control observations (verifying mode pair, entry, and request/observation
digests) and credits only effects named by both the negative and positive
results.
The `effects` list names covered effects. Header or argument checks leave
unobserved GPU effects open. To resolve a discrepancy with a different
observation, supply its ID in `supersedes` and explain the causal correction
in `reason`. Reviewed discrepancies require reviewed evidence.

For corresponding vertex, shader and texture setter calls, an optional
`input_differences` field reports observed entry values as
`[reference, candidate]`. It covers the master dword at +0xa8 and, for the
texture setter, the first sampler's float at +0x14 when the named regions
and pointer roles are available. See the [anisotropy investigation](../docs/knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19).
A missing value cannot establish equality. This diagnostic can accompany
an unsupported effect or an exact scoped result. It never changes the
disposition or qualifies a function.

Prepared associations use one reference resolver for both
`tools.capture prepare --prepared-programs` and `eu4_trace`
`prepared_association`. `evidence:<path>` must stay strictly below the
`$EU4_EVIDENCE_ROOT/research/` root; workspace-relative paths must stay strictly
below the candidate working directory (preparation uses its actual working
directory, and the trusted acquisition still applies its operator-bound
workspace, directory and digest checks); authorized absolute paths must name a
directory strictly inside the candidate or research root. The resolver refuses
home-directory shorthand (`~` or `~user`), symlink components below the chosen
root, traversal and protected evidence trees. Invalid reference syntax or path
selection is a correctable
`request_error` (settled, not-started, no acquisition) and does not terminate
a DSH goal; missing/unreadable permitted directories, closure digests and
retained snapshots remain operational failures. The observation report must be
under research via the existing `report_root` check.
Capture and trace results extend existing fields with `references`
(acquisition, layout-bound request, observation/report, receipt, lifecycle,
restoration, submitted/admitted artifact paths) and `source` (the observed
candidate's unverified workspace/HEAD/dirty/build-association context). For a
rendering capture the raw directory owns the request, launch receipt and
restoration. GL uses the observation and Metal uses the milestone report.
Candidate admission and submission live one level above the raw capture.
For a function trace `native/` owns request, observation and lifecycle. The
acquisition root owns the other records, including the report named by the
effective Metal request. O and fixed-library runs have null candidate source.
Invalid or unavailable candidate provenance is reported as null.
Observation evidence remains bound to the artifact actually observed. A later
source or build change does not automatically attach earlier evidence to the
new candidate. Reacquire proportionately after consequential changes before
claiming the final implementation demonstrated the behavior; distinguish the
observed artifact, its source association, the current candidate artifact and
the current durable checkpoint.

`eu4_trace` takes the execution configuration explicitly: `mode: 'gl'` observes
the authentic original entry, `mode: 'gl-live'` observes the declared
`replacement` inside the operator-bound reconstructed library from
`--live-candidate-gl`, and `mode: 'metal-live'` observes the declared
`replacement` inside the operator-bound exclusive-Metal output from
`--live-candidate-metal`. Function and RVA are validated against the pinned
image text extent; registers, memory selectors, invocation, count and optional
`caller_rva` (0x-prefixed caller return RVA within the pinned text extent) are
bounded. When `caller_rva` is set, `invocation` and `count` select among hits
from that caller while retaining authentic 1-based global invocation indices so
`eu4_live_compare` and admission verify caller correspondence strictly. An
optional `site` selector is forwarded through the fixed
`EU4_GL_LIVE_SITE` slot; the candidate installer defines its meaning and refuses
unknown selections. The trace never invokes a caller-supplied address. Each
observation becomes a retained acquisition under the research destination,
holding the admitted executable, the candidate snapshot and its provenance, the
process lifecycle, the display/settings restoration and, when present, the
scientific observation and Metal report. The result is a bounded summary
(acquisition reference, status, selectors, invocation counts,
`breakpoint_hit_count` and `caller_match_count` diagnostics, observed dispatch,
`invocations_summary` with `caller` and `caller_rva` when `count > 1`, and
diagnostic findings); detailed observations remain in the retained files.
LLDB receives a relative `inner_budget` (avoiding cross-runtime
`time.monotonic()` epoch skew) 5 seconds ahead of the outer process budget so
multi-invocation probes flush captured invocations cleanly before timeout
instead of losing observations, and aborts immediately on unhandled Mach
exceptions or fatal crash signals (`SIGILL`/`SIGABRT`/`SIGFPE`/`SIGBUS`/`SIGSEGV`)
instead of spinning on `Continue()`.
Memory selectors accept `name@exit=register:offset:size` for a region that only
exists after the call (the returned object read from `rax`).

The tool separates operational identity, integrity and cleanup from scientific
admissibility. Missing or malformed observations and reports are structured
scientific findings with the preserved acquisition reference rather than
unhandled errors; genuine selector refusals are structured settled
`request_error` results, while missing bindings, refused trusted destinations,
failed launches and unsettled restoration terminate operationally. Dispatch is proven by
resolving the retained patched original entry (5-byte `E9 rel32`, with or
without trailing NOP padding, and optional `FF 25` relay) through
`resolve_dispatch` to the observed replacement, not by the module merely being
loaded.

Metal execution derives and retains the `eu4-metal-live/v1` configuration from
the admitted snapshot, the pinned executable and an acquisition-confined report
path. Execution has no fixed initialization or clear selection: the observed
boundary, process outcome and initialization diagnostics are reported separately
from operational success. Initialization diagnostics are scoped findings, not a
universal prerequisite for admitting an observation of a new or changed
boundary; exclusive-Metal violations and replacement dispatch remain admission
checks. Prepared program associations are admitted independently of historical
function identity or clear selection, with their authorized root, closure and
digest verified. A clean `metal-live` observation establishes the observed
CPU-side invocation and boundary in an exclusive-Metal execution, not Metal
rendering output or GPU application of effects.

Rendering acquisition is configured when the session is launched, not authorized
per acquisition. The operator adds `--live-capture-lib` and optionally
`--live-capture-mode` (`gl` default,
or `metal-live` when binding a fixed `libeu4-metal-live.dylib`) to the existing
live bindings. Provisioning is part of ordinary session setup unless the operator
deliberately requests an offline-only session; it is a launcher configuration,
not a per-acquisition permission. `--live-capture-lib` is always the immutable original observer
for `gl`; the legacy fixed Metal mode pairs it with the one approved Metal
library. A G function experiment additionally binds
`--live-candidate-gl .build/x86_64/libeu4-gl-live.dylib` (candidate-relative and
strictly inside `.build`, with the live identities required); it requires the
same launch envelope as rendering capture (`--live-capture-lib` and a 15–120
second limit) and does not change the original observer binding. A `gl` trace
never inherits a rendering candidate binding. The operator approves the
executable, observer, window probe and display libraries by digest. The window
probe is built from the maintained `tools/window_probe.mm` and reports active
displays, per-window placement and focus checks, and `all_layer_window_count`
(onscreen windows owned by the target PID across all WindowServer layers). For
`eu4_trace` on pre-window initialization functions (such as
`_GfxGetGraphicsSettings` or `_GfxInit` entry), zero-window isolation is
admitted only when `window_count == 0`, `all_layer_window_count == 0`,
`windows == []`, `conflicting_windows == []`, `game_window == null`,
`checks.display == true`, `checks.foreground == true`,
`frontmost_is_target == false`, display continuity holds, and both isolation
dylibs match their approved UUIDs; whenever entry is pre-window, a mandatory
exit-phase re-probe (`window_observation_exit`) must also satisfy either
verified zero-window isolation or full single-window placement. Post-window
traces and `eu4_capture` continue to require full single-window placement.
`--live-timeout` bounds one launch to 15–120 seconds and the DSH session
deadline can shorten it.

One session may instead authorize an evolving candidate Metal output:

```sh
--live-capture-lib <pinned original GL observer> \
--live-candidate-metal .build/x86_64/libeu4-metal-live.dylib
```

The option resolves the path relative to the candidate worktree and requires it
to stay strictly inside `.build`; it may not exist before the first build. The
binding authorizes both `gl` (always the pinned observer) and `metal-live`
(only the authorized output), and cannot be combined with the fixed Metal mode.
The operator authorizes the output path once; each acquisition admits different
bytes. The pinned original observer and immutable original artifacts remain
distinct from evolving candidate artifacts.

Prepare the request with `tools.capture prepare` (adding `--metal` for
`metal-live` or `--gl-live` for a reconstructed-GL candidate, optionally with
`--site`) and the operator-bound executable and capture library. Call
`eu4_capture` with that directory's workspace-relative path. For a candidate
Metal acquisition the worker verifies the authorized path, copies the bytes to
a fresh `research/dsh-metal-*/artifacts/` snapshot, rejects a digest that no
longer matches the submitted request, and launches the snapshot rather than the
mutable build output. It retains `submitted-request.json`, the effective
`metal-live/request.json`, and a compact `artifact-admission.json` linking the
submitted and effective request digests to the snapshot. The existing config,
report, launch receipt and cold verifier therefore bind the effective request;
replacing the build output with a later candidate does not invalidate an
earlier retained acquisition. The artifact-admission record also retains the
candidate workspace, HEAD and dirty state as **unverified source context**;
these fields do not prove that the artifact was compiled from that source.
Only system and framework Mach-O dependencies are admitted for the executing
x86-64 slice; candidate-relative dependencies and paths escaping the
system/framework domain are refused. Cold verification requires the provenance
records for snapshot-based acquisitions and checks the submitted/effective
request digests, the unchanged library and prepared-association digests, the
retained snapshot and the admission record. Metal execution has no milestone
selection; its report is evaluated for operational identity/integrity and its
observed boundary and initialization diagnostics are reported separately.

A `--gl-live` acquisition requires the separate operator binding
`--live-candidate-gl`. The submitted `library` is the candidate; the effective
request replaces it with the admitted snapshot and binds the separately derived
original observer identity from `live.capture.files.library`. Both libraries are
injected into the same authentic EU4 process with the shared activation
environment (`EU4_GL_LIVE_EXECUTABLE_SHA256` and, when selected,
`EU4_GL_LIVE_SITE`), verified as loaded, and both identities are retained in
the effective request, observer checks and launch receipt. A reconstructed-GL
acquisition is candidate evidence even when the executable matches the
original and is excluded from original-only staging. The observer retains the installation record from the committed slots.
Shadow execution is not a DSH tool:
[`tools.shadow_loop`](../tools/shadow_loop.py) runs it from the trusted
checkout. The shadow request is `mode: "gl-shadow"`, the complete registered site
selection and explicit `duration_ms`/`max_bytes` limits (defaulting to 30 s and
256 MiB only when omitted from the request). The launcher binds
`EU4_GL_LIVE_SITE=all` and `EU4_GL_SHADOW=1`; the observer validates committed
hook coverage against the compiled site index and the authoritative source
inventory, retains one ordered outcome per invocation through the first issue
with separate post-issue O coverage, the earliest issue with typed full-width
arguments, input digests and expected/actual effects, and the corresponding O
frame (plus paired G frame on a frame discrepancy), while G executes against
independent state and the shared invisible native drawable with an independent
share group. Unrelated and private-drawable presentation flushes are excluded
from comparison accounting; a context or thread mismatch makes the result
incomplete, and isolation or context restoration failures terminate the run as
operational failures. This is shadowed-original candidate evidence and is
excluded from original staging.

Use authenticated function traces for actual dispatch and corresponding
observations for active-context rendering and state comparisons. A dedicated
G refusal is scientific when the launch or trace verifies the refusal,
natural exit, isolation and settlement. The fixed Metal capture mode
remains available without a candidate binding.

Capture verification evaluates the available records for all settled outcomes,
including failed launches with no observation. Operational identity, integrity,
process outcome, cleanup and restoration are reported separately from the
scientific observation status; checks of currently installed files are reported
under `current`, separate from the retained acquisition's own integrity.

For a Metal acquisition with prepared programs, the worker admits the
association root (under the candidate workspace or retained `research/`)
and its observation report, independently of historical function identity,
setter or clear selection. One validated traversal reads each required file
once, checks every relative path before use, and retains each shared MSL file
once; when the association is candidate-mutable it retains the validated
association, program documents and MSL files under
`artifacts/prepared-programs/`, preserving their relative paths and document
digests. A closure already under retained `research/` is reused. The effective
request names the retained closure and the verifier checks it again on reread.

The worker acquires the host-wide installation lease and shared offline-window
lock through the maintained `tools/live_session.py`, checks the established
BetterDisplay, and invokes the existing direct owner. It refuses an unqualified
display without configuring it and retains the legacy lease path, marker
locations and descriptor-inheritance contract. It returns the retained acquisition path, the observed
boundary and scientific status separately from operational identity, integrity
and cleanup, and `evidence_class` (`original` or `candidate`); a candidate
acquisition is never qualified or staged as original evidence. Each call
obtains the lease within the same authorized session. Cancellation is shared
with the process owner. Cleanup receipts distinguish refused launches, confirmed
reaping and unestablished termination, and record the display and shared
settings restoration disposition.

## Deadline, cancellation, checkpoints

The deadline is `launch + minutes`; it is absolute and monotonic and is never
refreshed by a round, retry, reconnect or tool call. The first eligible session
in the bound workspace owns the window. DSH's model-facing `update_goal`
blocking minimum-round policy applies only to self-reported model blocks; the
integration blocks a dedicated-tool operational failure directly through the
goal service and closes admission immediately on the same failure. No
artificial repeated blocked rounds are required. When insufficient remaining
time prevents meaningful safe work, preserve the current result and let the
bounded deadline terminate rather than consuming rounds with no-progress
reports; never mark the permanent migration mission complete. Ordinary
scientific failures remain scientific findings and do not terminate the goal.

The 10-minute (600-second) reserve applies to admission of new continuation
rounds (`turn > 1`). Active rounds are never interrupted by this reserve; once
fewer than 10 minutes remain at a round boundary, the previous round's
checkpoint is flushed and admission closes (`disposition: "expired"`) so DSH
does not spin through short low-value rounds at the end of an envelope.
Report results cleanly and allow native settlement. Do not poll the clock.

The launcher retains sanitized launch facts in the dedicated home's `state/`
beside the unique stop marker: candidate, branch and starting SHA; validator
path and commit; minutes, UTC deadline, live authority and role-separated cumulative source policy;
and the evidence, home and sessions locations. The plugin adds the actual owner
session ID, goal identity, last confirmed settled candidate commit and eventual
disposition as they become known, never inferring them from timestamps or
workspace alone. A failed mandatory owner, goal-change or settlement
launch-record write closes admission; an operator pause still cancels the active
turn, disarms continuation and settles workers even when recording fails.
Terminal disposition reporting remains best-effort so a
secondary recording error cannot hide the original failure. A pre-submission
expiry records no goal. Credentials, authenticated URLs, raw environments and
transcript copies are excluded; native history remains the detailed record.

An ordinary `turn/end` settles the round and flushes the pending checkpoint
before another round can be admitted. A native goal `complete` or `block`
disarms continuation and closes admission immediately; for a model-initiated
terminal update, the same owner turn may still enter only the native text
wrap-up step while all further tools and rounds are refused. An external pause
cancels the active turn, an in-turn pause only disarms continuation, and a
`clear` closes admission permanently. Completion, pause and clearance retain
their terminal launch disposition; a new goal or resume cannot reopen it. An
expiry or cancellation cancels even a permitted wrap-up step after an earlier
terminal stop. Settlement starts without waiting for a model response, and a
flush joins both the round settlement and any in-flight checkpoint. If
settlement is uncertain or the checkpoint fails, work stays uncommitted or
unconfirmed and admission remains closed; native persistence runs independently
of worker and Git success. A rejected native persistence flush also closes
admission, disarms continuation, cancels any outstanding wrap-up and records
`persistence-failed` unless an earlier terminal disposition already stands. At expiry or after an operator
cancellation the integration closes admission, disarms native continuation,
cancels the active round, aborts registered workers (including the current
round's scientific invocations) and waits for observable process-group
termination through one memoized settlement per round. Controlled
Git commands all use the same hook, fsmonitor and signing overrides; the
checkpoint's Git invocation is bounded. The stop
marker under the dedicated home records admission closure only; it is not a
shutdown receipt. The services used by the bounded session (subprocess, sandbox,
sandbox policy, jobs and `agentPresets`) are required at plugin activation;
session admission and tool guards reject any agent not composed and recorded
under the `standard` preset.

A changed round is committed once as an ordinary candidate commit before the
next round is admitted; unchanged rounds create no commit, including a round
whose staged and unstaged changes cancel after index normalization. Checkpoint
staging and validation run inside an exclusive real `index.lock`; a foreign
lock is refused, and the complete resulting staged change set is validated
before publication. Remaining unstaged or untracked changes are refused before
tree construction or commit publication; only a fully staged candidate
proceeds. The checkpoint writes the tree with `git write-tree`,
creates an ordinary commit with the expected HEAD as its explicit parent using
`git commit-tree`, and conditionally updates the bound branch with `git
update-ref`; branch identity, resulting HEAD and cleanliness are confirmed
before the normalized index is adopted. Refusals before publication or index
adoption leave the original index recoverable and unchanged. After publication
or adoption fails or becomes uncertain, actual repository state may differ from
the last confirmed checkpoint; inspect Git state, preserve recoverable work and
never automatically reset, discard, merge or substitute another checkpoint. No
transactional rollback is promised. The launch record's
`settled` field holds the last confirmed commit; after an interrupted Git
operation the actual HEAD can differ from that confirmed SHA and is reported
separately as uncertain until inspected. The first terminal outcome is retained
as the launch disposition, distinguishing worker-settlement failure
(`settlement-failed`), Git checkpoint failure (`checkpoint-failed`) and native
persistence failure (`persistence-failed`) and preventing later expiry or goal
edits from replacing it; terminal failure also
disarms continuation through the stop path. The positive
allowlist admits candidate `renderer/`, `tools/`, `validation/`, `dsh/`,
`tests/`, ordinary documentation under `docs/` (excluding harness-development
`docs/budget.md`, `docs/assessment/` and `docs/plans/`) and `README.md`, plus
`CMakeLists.txt`, `requirements.txt` and `.gitignore`. In the dedicated EU4
profile, `preset-standard` configures DSH's instruction loader to discover only
`AGENTS.migration.md` with project-local overlays disabled
(`localInstructionFileCandidates: []`), leaving development instructions
(`AGENTS.md`) unloaded in autonomous sessions. Both `AGENTS.migration.md` and
the default DSH filenames (`AGENTS.md`, `CLAUDE.md`, `AGENTS.local.md` and
`CLAUDE.local.md`) are refused by the checkpoint at every depth. The bounded
guard also refuses direct `write`/`edit` calls to all five names as a
convenience for accidental edits, but it does not inspect shell commands or
patch tools, so full same-session write interception is not claimed: the working
policy remains that instruction proposals stay in ordinary documentation until
reviewed and adopted. Generated dependencies are ignored
through Git conventions (`node_modules/` and the existing `.gitignore` patterns);
staged ignored paths, generated dependency directories and staged binary
artifacts are refused, while maintained source under directories such as
`tools/build/` remains admissible. Ignored `.build/` outputs neither block nor
enter a checkpoint. A checkpoint activates no policy, protected integration or
validator, and running launch bindings stay pinned. The checkpoint also refuses
an unexpected branch-history change, active Git operations, unmerged entries,
dangling or staged symlinks, gitlinks and a dirty post-commit worktree. Git runs
with a 15-second timeout and with hooks, fsmonitor and GPG signing disabled;
failure preserves every file and closes continuation. This is the only automatic
Git mutation path.

Harness-development changes account for and reconcile their maintained source
census within the applicable harness budget. Autonomous migration source
growth is informational only: it has no numerical ceiling, zero-net, overlap,
continuation or promotion/merge gate, and does not require repeated census
scripts or unrelated deletions. DSH preserves checkpoints without adding a
census hook or rejecting a recovery checkpoint on an uncertain count.

Recovery is ordinary Git and DSH inspection:

```sh
git -C <workspace> status
git -C <workspace> log --oneline -10
git -C <workspace> diff
```

Native DSH history is the primary behavioral record for every session and is
retained outside Git under `$DSH_HOME/sessions/`; in DSH `0.2.2-rc.5` the event
stream is `<encoded-workspace>/<session-id>/session.v4.jsonl.zstd`. Reopen it
with native DSH inspection or export (Markdown and headless JSON omit detail)
after ordinary completion, expiry, cancellation or recoverable abnormal exit,
without resuming work. Record the last recoverable event and any missing tail.
Correlate session and goal identity, objective revision, starting SHA, deadline
and live authority with the sanitized launch record; match messages and
`tool/call`/`tool/result` pairs by ID and time; link automatic rounds, candidate
checkpoints, acquisition IDs, artifacts, receipts and uncommitted changes to
each claim. Missing core events make the trace incomplete, a broken checkpoint
link precludes attributing effort to that change and missing receipts leave
scientific claims unsupported. Preserve exposed decision summaries, token usage
and cost when available without inferring hidden reasoning or binary provenance.
Keep raw logs, transcripts and exports sensitive and outside the repository,
exclude secrets and reference large payloads in place. Report actual HEAD,
remaining edits, worker and game state, restoration and the last durable event
from surviving records; a model response before settlement cannot certify the
final commit, and a successful history write or vanished server cannot prove
worker exit.

Inspect prior workers and retained changes, then start a fresh bounded session.
Reconnecting to an existing session is not a new authorisation window.

### Assessing session efficiency

Review normal sessions externally from the existing event pairs. For example,
the December 19 session made 28 calls and received 207,886 tool-result text
characters before the first dedicated scientific call, 104 seconds after the
goal. Count tool-result text once per call, excluding the first scientific
call itself. This measures reading volume, not model tokens.

Window 11 made 26 calls and received 178,996 tool-result characters before
its first scientific call at 48.6 seconds. It made 651 calls over six turns.
During the resolve investigation, four `advance` requests with
`changed: "gl"` invalidated the comparisons that had just been recorded.
There were 35 intervening calls and 442 seconds between the first such
request and the successful advance. The successful request followed a fresh
comparison and omitted `changed`.

For subsequent comparable launches, look for fewer than 80,000 characters
and under 60 seconds to the first relevant scientific request, intact project
instructions, no avoidable selector errors or branch changes, and at most one
unchanged closing summary. Check whether O/G was actually evaluated before
M, whether existing evidence was reused and whether the conclusion survived
review. Record a reason when extra context was necessary. These are review
targets only. Never rush an observation, bypass a prerequisite or add runtime
quotas to meet them.

## Honest limits

- Live original and candidate acquisitions need no authorization
  ([AGENTS.md](../AGENTS.md#7-live-execution)). The candidate
  snapshot and retained closure give a reproducible per-run identity and
  cooperative containment, and do not prove that the artifact was built from a
  recorded commit. Profiling, agent delegation and automatic promotion remain
  outside this integration.
- Workers deliberately detached beyond DSH's process-group observation, or
  killed by an unconditional `SIGKILL`, are outside the cancellation guarantee.
- The dedicated profile adds its Seatbelt read rules and native path checks
  to DSH's workspace-write policy. Trusted acquisition, checkpointing,
  qualification and the operator's Git access use their existing owners.
  The independent validator's in-process isolation limits still apply.
- This directory does not commit or provision the secret; DSH resolves it from the dedicated home or the launch environment.

## Verification

Choose verification proportionate to the change, following
[proportionate verification](../docs/assessment/component-audit-and-consolidation.md#proportionate-verification).
Run focused positive and negative checks for affected paths; broaden checks
across affected backends, ordering and lifetime for shared execution or resource
semantics; and exercise operational safeguards when they change. Documentation
changes verify accuracy, consistency, links, source references and diff scope.
Routine exploration and documentation do not require the complete build matrix
and regression corpus by default. Full independent qualification belongs at
meaningful milestones or acceptance claims, using the command in
[README.md](../README.md#qualify).

Build the canonical native development artifacts before running native controls
(see [README.md](../README.md#build)): configure and build both `.build/arm64`
and `.build/x86_64` so `eu4-gl-host`, `eu4-metal-host`, `eu4-function-host`,
`eu4-live-host`, the x86-64 trace/capture/GL-live/Metal-live dylibs and the
window probe exist. Missing artifacts produce explicit test skips, not passes;
record which prerequisites were absent and which architecture a failure
affected; the two architecture-specific host controls are independent methods,
with no combined duplicate execution. Do not launch a broad test run before the relevant build artifacts
exist, and do not hide a test or background job's exit status behind a shell
wrapper, pipeline or final successful command.

The focused development suites remain available:

```sh
python3.14 -m unittest discover -s tests -v
node --test dsh/plugin/tests/
```

Inside the autonomous candidate sandbox, the suite's validator-confinement
controls detect that Seatbelt profiles cannot nest and skip only those checks
with an explicit message. Trusted validator confinement is exercised from a
clean trusted checkout or through the existing `eu4_qualify` tool, which runs
the approved validator outside the candidate sandbox. Test worktrees use
disposable isolated Git clones under the writable temporary area rather than
writing shared worktree metadata.
