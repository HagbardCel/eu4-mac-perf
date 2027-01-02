# Where live migration stops

This audit separates the code at `e251536e` from the experiments reported in [status](../status.md). A linked symbol establishes availability. Only execution evidence can establish which path ran and what it did.

## 1. Cost of extending the current approach

The [budget history](../budget.md) gives several different units of work.

| Change | Net maintained lines | Scope established or enabled |
| --- | ---: | --- |
| Phase C | +3,189 | Incremental backend operations |
| E.1 | +2,079 | Synthetic engine-to-draw seam |
| E.2a | +610 | Dynamic Metal lifecycle and empty seed |
| E.3a | +4,061 | Exclusive live initialization |
| E.3b through #350 | +2,025 | Intermediate startup boundary |
| #351–354 | +1,819 | Completion through the integration clear and associated controls |
| A1 | +998 | Candidate artifacts within the live session |
| A2a and A3a | +2,208 and +400 | Reconstructed GL substitution and first authentic three-way function comparison |
| A4.1b | +353 | Correct clear and continuation, including 241 lines of controls |
| A4.2 | +907 | Vertex binding in a narrow domain, trusted observation and controls |

E.2a fit its estimate. E.3a cost 4,061 against 610–870. A4.2 exceeded the revised 722 ceiling by 185.
Of the [907 lines](../budget-history.md#a42-_gfxsetvertexbuffers-census), 279 went to engine and live code, 381 to other responsibilities and 247 to tests.
Adding 907 lines 35 or 40 more times gives 83,235 or 87,770 total. These are sensitivity examples. They assume no consolidation, identical effort and a replacement count that authentic execution has yet to establish.

## 2. Live coverage and its limits

[O, G and M](../architecture.md#reconstruction-methodology) mean original EU4 with original GL, authentic EU4 with selected reconstructed GL functions, and authentic EU4 with exclusive Metal.

| Boundary | Code evidence | Limit |
| --- | --- | --- |
| Live G | [CMake targets](../../CMakeLists.txt) and [site installer](../../renderer/live/eu4_gl_live.cpp) select depth-state creation or vertex binding with a null current shader. | These are CPU effects. Neither needs a GL draw. The live target omits `renderer/gl/backend.c`. |
| GL rendering | [`gl_prepare_incremental` and operation admission](../../renderer/gl/backend.c) require a seeded target and reject incremental clear. | The backend handles replay and direct typed tests. A live rendering substitution still needs active-context resource binding and the specific missing operation. |
| Live M | [`eu4_live_sites`](../../renderer/live/eu4_metal_live.mm) has 24 direct `_Gfx*` replacement entries and one `_GfxAddVertexLayout` **callsite** intervention. The three state destruction guards are separate. | Only two direct entries have live G substitutions. Counting all 25 interventions as whole-function reconstructions would overstate coverage. |
| Draw | CMake includes `gfx_draw.cpp` in the Metal host and direct workload tests. Live M guards `_GfxDraw` and `_GfxPresent`. | The [offscreen seam](../knowledge/gfx/e0a-draw-abi.md) uses slot 1. [Loading-screen observations](../status-history.md#a41a-authentic-frontier-research-2026-12-11) select slot 0. Transfer of the original engine's inputs into the first live draw remains open. |

[CMake](../../CMakeLists.txt) links `eu4-metal-live` against OpenGL. The [live shim](../../renderer/live/eu4_metal_live.mm) interposes GL symbols, traps prohibited calls and supplies a scoped vendor string for one reader. A linked symbol alone establishes neither original GL rendering nor final production independence.

The [primitive setter dossier](../knowledge/gfx/buffers/_GfxSetPrimitiveType.md)
separates static conversion evidence, observed guard entry and possible migration boundaries.
The [live ownership findings](../knowledge/renderer/incremental_execution.md#live-ownership-and-submission-at-e251536e)
show how a creation change can affect destruction, initialization and lifetime checks elsewhere.

## 3. Current limits on scientific tooling

1. [DSH checkpoint policy](../../dsh/plugin/session.js) admits `renderer/`, `tests/`, `docs/knowledge/`, `CMakeLists.txt`, `requirements.txt` and `tools/shader_translate.py`. [Tool bindings](../../dsh/plugin/tools.js) separately select the execution root. `eu4_function_compare` runs candidate `tools/function_differential.py` even though checkpointing excludes that file. `eu4_live_compare` runs from the integration checkout and `eu4_qualify` from the validator.
   - `eu4_capture` and `eu4_trace` run integration Python modules with `privileged: true`. In `invoke`, only nonprivileged commands pass through the workspace write check and sandbox confinement. Changing just the working directory to the candidate would load candidate modules via `python -m` outside those controls. Widening checkpoints alone leaves the original modules running. Keep [operational ownership](realignment-roadmap.md#authority-within-the-envelope) with approved code while allowing candidate observation logic to change.
2. [`metal_selection_kind` and `_metal_live_config`](../../tools/original_process.py) limit M to initialization, clear checkpoint or checkpoint with continuation. [The shim](../../renderer/live/eu4_metal_live.mm) can already return from `_GfxClear` and reach later guards. [Capture](../../tools/capture.py) ties prepared programs to the two checkpoint selections. Removing the selectors alone would strand those inputs.
   - `run_metal_live` writes the aggregate `evaluate_metal_acceptance` result into the launch receipt’s `ok` field. Capture repeats the evaluation. It combines identity and witness digests with initialization descriptors, name/RVA pairs, event order and clear expectations. New GPU work can invalidate an operation-count assumption even when launch and cleanup succeed.
3. [`tools/trace.py`](../../tools/trace.py) already accepts register and memory selectors, but `GL_SCOPES` and `METAL_SCOPES` admit only two replacement triples each. They also determine Metal launch settings and [G installer selection](../../renderer/live/eu4_gl_live.cpp). `admit_acquisition` rechecks retained observations. `observe` also binds prepared associations to the vertex setter. `compare_retained` selects the setter comparison or falls through to the depth-state comparison. A selector change alone cannot open a new scope. [`compare_set_vertex_buffers`](../../validation/function_compare.py) checks caller, invocation, domain, pointer role and preserved inputs. Raw byte comparison alone would lose those checks. A GL name must be nonzero here while canonical Metal buffer index zero is valid.
4. The launcher binds `live.candidateGl` for tracing. `eu4_capture` receives only `live.capture` for O/M. [`observe_present` and `capture_submission`](../../tools/capture/gl_interpose.mm) already observe original GL before swap and around selected submissions. Optional `caller_rva` selection uses the main image base. A reconstructed submission can originate in a different image.
   - The observer checks `request.library` against its own image. [`candidate.snapshot` and `verify`](../../tools/candidate.py) expect that field to identify the candidate. [Capture verification](../../tools/capture.py) currently classifies GL by executable identity and excludes explicit modes from original staging. [G routing](implementation/03-scientific-tools-and-checkpoints.md#route-reconstructed-gl-capture-during-adoption) needs both identities and candidate classification throughout. No matched live G rendering is established.
5. [`bounded`](../../tools/live_session.py) and [`_acquire`](../../tools/capture.py) both import the external display and lease modules via `sys.path`. `_acquire` also catches `campaign_guard.CampaignRefusal`. [`dsh/run.py`](../../dsh/run.py) pins the checkout. [§14](../../AGENTS.md#8-execution-documentation-and-completion) explicitly provides for that operator procedure. Importing it in the runtime creates tension with [§5](../../AGENTS.md#3-architecture). [D6](implementation/06-termination-and-traces.md#remove-the-legacy-runtime-dependency) must cover both imports and the launcher binding. The outer envelope protects standard and alternate GOG settings, while direct and LLDB paths also snapshot the selected file. Preserve both paths' original contents and existence when consolidating.

## 4. Native DSH operation

### Native goal entry and continuation

**Inspected DSH `0.2.2-rc.5`.** The [launcher](../../dsh/run.py) fixes the deadline before starting DSH, registers the workspace and uses the provisioned web profile with the [EU4 overlay](../../dsh/profile/cordis.patch.yml) by default. It already prints the candidate, validator, evidence location and deadline. The [expanded summary and command](realignment-roadmap.md#one-native-dsh-goal) remain adoption work. Native `dsh-web-app/src/index.ts` can announce an authenticated URL. Keep that URL out of project logs.

**Interactive.** The web preset exposes `/goal`. In `dsh-command-goal/src/index.ts`, a new objective calls `goals.create`. The response shows phase and activation. `dsh-goal/src/index.ts` persists `goal/change` events, while activation is process-local. A restored active goal may be disarmed.

**Instruction refresh.** The installed standard web preset includes `dsh-agent-instructions`. Its `src/index.ts` tracks tool access and refreshes context at `agent/pre-step`. Editing a loaded file such as `AGENTS.md` can affect the same session even with a pinned integration. [Draft proposals separately](implementation/03-scientific-tools-and-checkpoints.md#keep-the-result).

**Continuation.** `dsh-goal-round-driver/src/index.ts` requires an active, armed goal, checks persistence and enforces a separate round limit (default 256). Positive-numbered `user/message` events with `source.kind=goal` identify automatic rounds. Match goal ID, revision and round to subsequent work across a Git checkpoint. Neither creation nor a saved phase demonstrates continuation. The [EU4 plugin](../../dsh/plugin/session.js) calls `goals.disarm` for its owner on stop and attempts worker settlement. Its marker proves only admission closure.

**Terminal events.** In `dsh-goal/src/index.ts`, the persistent `goal/change` and live `goal/changed` carry the operation. `complete`, `block` and `pause` set phases `complete`, `blocked` and `paused` and disarm. `clear` records a tombstone. A standalone disarm can emit `goal/activation-changed` with no durable phase change. The round driver can disarm on `max-tokens` or disposal. The goal tool reports a model block as `model-reported`. None of these source findings proves [first-turn admission](implementation/05-native-continuation.md) or [terminal cleanup](implementation/06-termination-and-traces.md).

**Closure risks.** In an automatic round, `dsh-tool-goal/src/index.ts` defers a final response to the same turn after model completion or blocking. The EU4 pre-step guard rejects steps after `stop`, so immediate shutdown can suppress that response. On expiry a failed `stop(true)` skips the handler’s explicit idle flush. Native `dsh-session/src/index.ts` waits for all flush listeners before surfacing a rejection. A rejected flush alone cannot establish how much history survived. The launcher also makes the home and worktree locks inheritable. Deadline expiry alone establishes neither server exit nor lock release.

**Optional headless path.** `dsh-headless/src/index.ts` queues ordinary user text, waits for idle, flushes and exits. The plugin admits `create_goal`, `get_goal` and `update_goal`, but submitting a task does not itself create or arm a goal. Other programmatic interfaces remain unassessed. [One campaign](../status-history.md#a1-autonomous-live-execution) needed only one turn. [Another](../status-history.md#authentic-campaign) ended its first window before continuation was armed. Neither demonstrates the [interactive route](decision-options.md#minimum-adoption-requirements).

### Retained session traces

**Native DSH history is the primary behavioral record.** Retain it outside Git for every session. The launcher resolves `EU4_DSH_HOME` (default `~/.local/share/eu4-dsh`) into `DSH_HOME`. In the inspected version, `dsh-base/cordis.patch.yml` selects incremental JSONL persistence under `$DSH_HOME/sessions/`. Local files followed `<encoded-workspace>/<session-id>/session.v4.jsonl.zstd`. Use the configured location and native reader for the installed version.

Inspect web history or read the compressed event stream locally with Zstandard and a JSON reader. Native `/export` provides a portable session ZIP where enabled. Markdown aids human review. The headless `--json` stream omits goal changes (`dsh-headless/src/json-stream.ts`). Neither replaces native history. Local event metadata showed goals with and without subsequent automatic rounds. It cannot certify the launch route or recovery.

| Question | Existing records to correlate |
| --- | --- |
| What was authorized and started? | Session ID, goal, time, workspace, authorization and deadline, DSH version, profile and configuration identities, provider, model, starting commit and validator identity. Use sanitized launch facts alongside the native session. |
| What did the agent do? | Messages, stated plans, available reasoning summaries exposed by the harness, decisions, conclusions and errors. Match `tool/call` to `tool/result` by call ID and timestamp for arguments, results and elapsed time. Inspect goal creation, continuation, pause, completion, blocking, cancellation and turn endings where recorded. |
| What was demonstrated? | Associate investigations and O/G/M runs with their retained acquisition IDs, times, artifact digests, receipts and Git checkpoints. Follow [research references](../../dsh/README.md#scientific-tools) under `$EU4_EVIDENCE_ROOT/research/`. Receipts establish scientific scope. Agent assertions cannot establish correctness. A commit alone cannot prove binary provenance. |
| Where did it end? | Compare checkpoint diffs, final HEAD and uncommitted changes. Record elapsed time, available token usage and reported cost, furthest execution, demonstrated correctness, limitations, final source budget and termination or interruption reason. |

Use native incremental writes and flushes. Preserve recoverable history even without a final summary. Report missing traces, events, metrics and any lost tail after a crash. Never require hidden reasoning or invent costs. Treat raw logs, transcripts and exports as sensitive. Store them outside the repository. UI secret masking affects display only. Use credential references and redaction. Exclude secrets, authentication headers and unrelated environment or personal data.

Reference acquisition payloads in place. Add small missing facts through existing records only after demonstrating a correlation gap. Avoid duplicate transcripts, telemetry, databases, dashboards and new retention schedules.

**Two feedback loops.** Use authentic O/G/M evidence to improve renderer correctness and performance. Before changing the harness substantially, review representative traces. Compare models, tools or instructions by verified progress per unit of wall-clock time and by changes in maintained complexity. Tool intervals summed by `dsh-session-stats` can overlap. Look for repeated investigations, missed knowledge, needless replacements or approvals, tool and admission failures, excess verification, duplicated tooling, disproportionate infrastructure work and premature stops. Counts of calls, commits, replacements, deletions or guards alone cannot measure progress.

## 5. Native translation has three distinct proof obligations

**Source and linkage.** [`wrapper_link_shader`](../../renderer/live/eu4_metal_live.mm) matches the stage pair and attribute layout to a prepared association and stops without configured admission. [The builder is retired](../plans/autonomous-reconstruction-handover.md#a5--shader-dependent-preparation-and-expansion). [Active field markers](../knowledge/renderer/e0b-shader-discovery.md#limits-of-prepared-linkage-at-e251536e) cannot prove GL location semantics. Dynamic translation must preserve what engine readers observe, including layout, stage linkage and failure behavior. [CMake](../../CMakeLists.txt) targets x86-64 for `eu4-metal-live`. [`dependency_closure`](../../tools/candidate.py) rejects non-system dependencies. A host installation alone cannot establish [live compiler readiness](implementation/07-autonomous-migration.md#dynamic-shader-compilation).

**Executable bounds.** The [retained menu inventory](../knowledge/renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory) reports 15 translated programs and 310 draws. Two programs account for seven refusals. Their declared 23-element array has only 19 captured elements and reachable accesses were insufficiently bounded. A compiler change supplies no missing values.

**Orientation.** The retained pairs do not exercise orientation changes within a linked program. The proposed mask is a design option. Its presence cannot establish correct helper sampling, mixed bindings or earlier in-flight reads. The [existing translator](../../tools/shader_translate.py) also handles GLSL 1.20 compatibility, clip depth and derivative direction.

## 6. What the independent gate proves

[`MANDATORY`](../../validation/qualify.py) selects 14 cases. Seven synthetic cases exercise GL, translation, ordered resource continuity, incremental lifecycle and the draw seam. One emulated-original case covers 414 constant-buffer scenarios. Six use original EU4 evidence.

- The [offscreen](../evidence.md#offscreen-authentic-eu4-selected-draw) and [isolated](../evidence.md#offscreen-isolated-capture-authentic-eu4-betterdisplay) acquisitions differ in provenance and RGBA/BGRA layout. Translated Metal and incremental Metal on x86-64 and arm64 reuse the isolated input through different execution paths. Counting five cases as five independent original draws would exaggerate coverage. Collapsing them to one execution would lose checks.
- Sprite has a scoped culling assumption. Reproducing it leaves the original cull mode unknown.
- The [lifecycle control](../../validation/qualify.py) expects `result.bgra` to be red in both normal and omitted-update runs. The intermediate `texture-updated.bgra` changes from green to blue. This is a concrete case where final color alone misses a causal error.
- [`materialise`](../../validation/qualify.py) checks a clean candidate commit, allowlisted sources and trusted ABI equality. [`worker.compile` and `worker.run`](../../validation/worker.py) restrict the compiler and candidate processes. [Denial controls](../../tests/test_qualification.py) exercise a readable file, an out-of-scope include and interpreted execution. These protections are distinct from agent-wide visibility and the limitations of an in-process observer.

Both [translation](../../README.md#translate-a-shader-program) and [qualification](../../README.md#qualify) in the root README still describe ten cases. Use the approved validator's actual mandatory set. Its regression verdict cannot certify the live path.

## 7. Performance questions for later measurement

The [submission paths](../knowledge/renderer/incremental_execution.md#live-ownership-and-submission-at-e251536e)
suggest possible encoder, allocation and lookup costs. Representative authentic
workloads can distinguish them through CPU submission time, GPU time,
allocation and pass counts, compilation cost and throughput. A performance
claim needs a repeatable comparison against the faithful baseline with
equivalent attachment effects, resource continuity and exact observations.
