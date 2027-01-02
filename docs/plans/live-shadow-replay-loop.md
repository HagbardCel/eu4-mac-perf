# G-first live shadow and offline replay

**Status.** Phases 0 to 4 are implemented. This roadmap grants no budget,
validator or promotion approval; the [operating rules](../../AGENTS.md) remain
in force. [docs/operation.md](../operation.md) describes how to run the loops.

Start with the complete existing G implementation on the actual EU4 route.
**One genuine issue connects the first three phases.** Observe it during live
execution, reproduce it offline, then let the agent fix it and return to EU4.
The recorder, executor and controller used for that first issue stay in use
for subsequent issues. Extend them only when the work exposes a limitation.

## Migration order

The [G completion criteria](../architecture.md#complete-g-before-resuming-metal-migration)
govern both loops. The phases below deliver the harness. Completing a harness
phase never authorizes Metal migration.

1. **Reconstruct G first.** Run authentic original OpenGL (O) with reconstructed
   OpenGL (G) as the shadow. Preserve the existing Metal (M) implementation
   and controls. Adapt their integration only as needed. Review every rendering
   boundary, exact O/G proof for all required replacements and clean cumulative
   execution across the agreed situations before opening M work.
2. **Resume M after that review.** Reuse the loop with M as the shadow. O
   remains the live reference. Use verified G read-only to understand and
   localize differences. Establish applicable G/M and direct O/M agreement.
   Investigate suspected G defects against O. A confirmed G gap suspends
   affected M work until a separate G run corrects it and the affected
   evidence has been revalidated and reviewed.

Bind one mode per session. A clean shadow run covers the exercised situations.
Exclusive M execution and [independent qualification](../architecture.md#qualification)
remain separate requirements.

## Architecture flow

```mermaid
flowchart TD
  subgraph outer["Outer Loop · live EU4"]
    live["O drives EU4 with the full registered shadow"] --> issue{"Discrepancy detected?"}
    issue -->|Yes| retain["Retain the first trigger and finish the O frame if possible"]
    issue -->|No| settle["Settle the launch and verify restoration"]
    retain --> settle
    settle -->|Verified clean run| more{"More configured situations?"}
    more -->|Yes| live
    more -->|No| clean["Report observed coverage"]
  end
  settle -->|Operational failure or missing evidence| halt["Checkpoint and escalate"]
  settle -->|Verified discrepancy| repeatQ{"Immediate repeat after a pass?"}
  repeatQ -->|Yes| halt
  repeatQ -->|No| build["Build the scenario from the recorded prefix"]
  build --> repro{"Same failure offline?"}
  repro -->|No| halt
  subgraph inner["Inner Loop · offline only"]
    edit["Inspect and edit the candidate"] --> check["Replay the active scenario"]
    check -->|Build failure or unresolved effect| edit
    check -->|Pass| regression["Replay prior passed scenarios for this mode"]
    regression -->|Regression| edit
    regression -->|Pass| receipt["Record trusted pass for this build"]
  end
  repro -->|Yes| edit
  edit -->|Blocked or budget exhausted| halt
  receipt --> checkpoint["Settle edits and verify the tested checkpoint"]
  checkpoint -->|Verified| live
  checkpoint -->|Changed or unsettled| halt
```

The Outer Loop detects missing implementations and frame differences in
both modes. In G it also checks selected memory effects against O. Compare
consequential engine-visible and GPU effects in either mode as needed.
Stop shadow execution at the first discrepancy and let O continue recording.
Report an unsupported observation or missing harness capability separately.
Correct that limitation in its owner before attributing a failure to G.

The controller owns the deadline, checkpoints and escalation. A terminal
operational failure at any step stops execution and invokes the existing
cleanup and reporting rules. A clean run requires all requested observations
and verified settlement. The controller accepts a trusted pass only for the
current source and bound scenarios. It then verifies continued live
execution without repeating offline validation.

## Reuse and ownership

Keep the existing [implementation owners](../architecture.md#owners).
Share each reconstructed function between live and offline execution.
Extract process access and instrumentation only where necessary. Keep each
backend's native resource management, synchronization and submission strategy.

Begin with in-process shadowing. O alone controls the game and presentation.
The shadow owns its mutable state and offscreen resources. If it interferes
with O, stop crediting affected observations and evaluate isolated execution
on the same inputs. A shared process alone cannot establish equal inputs.

## Replay scenario contract

The [recorder and executor](boundary-scenario-replay.md) preserve a bounded
prefix of external inputs from initialization. Execute the candidate to
recreate every consequential predecessor. Keep original results immutable
and out of candidate execution. Missing dependencies make replay incomplete.

Retain O's completed frame and the first trigger. For a mid-frame failure
or missing function in G, also retain the relevant O exit registers, memory
and resource observations. Missing frame evidence remains explicit.

Before handoff require the same failure on the unchanged candidate, including
the boundary, occurrence, corresponding inputs and observed difference.
While correcting it, follow successive missing functions within the same
scenario. Require agreement with O across its scope and all applicable
regressions before returning to EU4.

### Evidence and decisions

Keep acquisition, corresponding inputs, measured agreement and proof scope
distinct. Use exact comparisons for each applicable effect.

| Evidence | Claim supported |
| --- | --- |
| CPU transition | Observed ABI, return values and engine-visible memory changes |
| Graphics operation | Observed API behavior where the operation itself matters |
| GPU resource | Contents of the corresponding resource at the required point, before later mutation |
| Frame | Full pixels of the corresponding completed presentation |

Compare corresponding frames from the start. Use applicable CPU and resource
observations to catch errors before presentation. A later matching frame cannot
prove an earlier resolve. A local CPU result remains valid within its scope.
M can implement the same observable behavior with different internal storage
and native commands. Unresolved differences stay visible and block the
affected claim.

## Inner Loop tools and trust

The [offline agent](autonomous-inner-loop.md) can inspect and edit only its
permitted implementation, research the original, inspect the assigned case,
request a check or escalate. The trusted checker owns build selection,
comparison, regression membership and immutable receipts. The controller
owns the loop's live launches. Independent qualification remains separate.

## Phased implementation roadmap

| Phase | Deliverable | Evidence at handoff |
| --- | --- | --- |
| [0 · Live Outer Loop](live-shadow-outer-loop.md) | Run all current G replacements alongside O from initialization. | First real trigger, corresponding observations, dispatch coverage and verified settlement. |
| [1 · Boundary capture and replay](boundary-scenario-replay.md) | Persist the required inputs and reproduce the trigger through the same functions. | Immutable failing scenario and verified offline reproduction on the unchanged candidate. |
| [2 · Autonomous Inner Loop](autonomous-inner-loop.md) | Have the agent correct the issue, check regressions and return to EU4. | Trusted result and fresh live evidence of progress beyond the failure. |
| 3 · Testing, expansion and refinement | Address observed limits as situations and coverage grow. | Sustained autonomous progress under real execution conditions. |
| 4 · Cleanup and consolidation | Cut over and retire redundant paths. | One controller with continuing evidence and operational protections. |

Start from the persistent candidate, its recorded checkpoint and the operator's
actual launch bindings. If a situation completes cleanly, report its coverage
and advance through the configured situations. If the sequence ends cleanly,
return that result. Offline work awaits a genuine failure. Never fabricate a
case, select an easier function or require a manual fix to advance the roadmap.

### Implementation and source accounting

The three execution plans use the local source at `f8a2dc54` for sizing.
Their estimates describe incremental work on the existing owners. Count
scientific harness changes, enabling code and permanent controls against the
[shared allowance](../budget.md#current-policy-role-separated-cumulative-source-budget-2026-12-18).
Keep actual renderer reconstruction separate and uncapped. Record moved
lines on both sides of each diff and count their net effect once.

The provisional total for Phases 0–2 is **+3,150 to +6,200 net harness LOC**
before any later retirement. This combines 750–1,500 scientific, 1,950–3,750
enabling and 450–950 control lines. These are engineering estimates based on
the work packages, with no assumed deletion credit or budget authorization.
State ownership and the first recorded dependency chain are the largest
unknowns. The size of the first actual renderer correction remains open.

Before each implementation, refresh the audit against the candidate and
trusted revisions, document expected additions, removals, overlap and
retirement conditions, and obtain the applicable approvals. Report actuals
afterward. No plan spends prospective cleanup savings. Use the existing
[verification policy](../../AGENTS.md#6-testing) for touched owners.
Verify with the live work itself and relevant controls. Reserve broader
exercise and optimization for Phase 3.

### Phase 3 — Test, expand and refine

Use observed problems to expand boundary coverage, scaffolding and GPU
observations. Exercise multiple pinned saves and paused and running gameplay
through admitted background-safe controls. Test multiple missing functions,
resource reuse, later mutation, repeated failures, cancellation, isolation
and restoration. Preserve M regression coverage while G reconstruction
continues.

Measure recording overhead, retained bytes, build and replay latency,
regression cost and verified progress per hour. Consider compression, pruning,
checkpoints or scheduling changes only after measurements show a need.
Recheck causality and reproduction after each optimization.

**Exit check.** Demonstrate reliable autonomous G progress across representative
situations, fail-closed evidence controls and bounded operational recovery.

**Delivered.** Live runs on 2027-01-02 drove the changes. In them the coding
assistant that developed the harness took the agent's place at each assignment,
through the same view, check and receipt. The inner loop's own agent ran
[afterwards](autonomous-inner-loop.md#runs-with-the-real-agent).

| Observed | Change |
| --- | --- |
| A library that implements an optional function was rejected as an inventory mismatch | The verifier takes the expected rows from the library's exports |
| A correction was refused when the next missing function ended the same frame | Corrections stay pending until their frame is presented |
| Recording doubled the time to an issue and starved clean runs | Digests run off the game's thread, in parallel |
| A running game exceeded 2 GiB | `max_bytes` up to 8 GiB |
| Multisampled edges varied between equal runs | [Equal render passes](../knowledge/renderer/live-seams.md#scenario-record-and-replay) in both contexts |
| A resolve difference was rejected for missing input evidence | Every mapped object's header is part of the call's inputs |
| Only paused saves were reachable | `speed` starts a continued save running, through the game's command file |
| The game's backup of a staged save was left behind | Removed with the working copy |
| Ctrl-C reaped the game but left the operator's settings and continuation staged | SIGINT cancels like SIGTERM; a repeated live cancellation restored everything within 1 s |
| The acquisition deadline fired up to 1.1 s late, which rejected a run | A strict timer; now about 0.2 s, with the tolerance unchanged |
| Constants used by the original could not be read | `tools.research` shows read-only operands in a disassembly |

Two genuine functions were corrected through the loop on the candidate branch:
`_GfxDraw2dLines` and `_GfxSetScissorRectangle`.

| Measurement | Before | After |
| --- | ---: | ---: |
| Recorder time on the game's thread, per in-game recording | 41.4 s | 6.9 s |
| Live time to call 48,050 with recording | 87–94 s | 49 s |
| Same without recording | 39–46 s | |
| Recording, paused to the first issue | 1.5 GB | 1.5 GB |
| Recording, running game for 95 s | refused | 3.3 GB |
| Confined build, clean / incremental | 33 s / 0.2–4 s | |
| Replay of 47,855 / 261,585 calls | 13 s / 33 s | |
| Check with one regression | 25–37 s | |

### Phase 4 — Cut over and remove redundant functionality

After separate cutover approval, retire DSH's open-ended `/goal` orchestration
and manual `eu4_progress` interactions. Preserve applicable effect checks,
evidence invalidation, paired observation identities, operator CLIs and
independent qualification. Update `AGENTS.md`, `AGENTS.migration.md` and the
DSH operating guide, remove duplicate paths and reconcile source costs and
overlap.

**Exit check.** Demonstrate a single controller and shared scenario executor.
Name the surviving control for each retired obligation. Confirm checkpoints,
cancellation, scientific safeguards and restoration still work. Continue G
until its separate completion review permits M migration.

**Delivered.** `tools/shadow_loop.py` is the only controller and
`tools/scenario_check.py` the only executor that judges a candidate. The
goal-driven session (`dsh/run.py`, its plugin, profile, brief and tests) is gone.

| Retired obligation | Surviving control |
| --- | --- |
| Reviewed comparator bound to a clean revision | `tools.compare --reviewed-frames`; `function_compare --progress` |
| Stale proofs after a library or comparator change | `function_compare --progress` for retained traces; `settled_problems` for loop receipts |
| Effect must match O before the next step | Shadow comparison of every registered effect, then the check's replay of the active and every passed scenario |
| Paired O/G observation identities | Scenario digest, call sequence and presentation identity in verification and replay |
| Candidate confined to its workspace | `confinement()` for builds and runs; the view's path checks and the tool allowlist for the agent |
| Checkpoint scope, symlinks, instruction files | `assignment.access()` and `settle()`: only listed files of a clean candidate at the expected revision are committed |
| Deadline, cancellation, settlement | Loop deadline, process-group cancellation in `tools/process.py` and `agent/inner.py` |
| Live restoration and isolation | Unchanged in `tools/live_session.py` and `tools/original_process.py` |
| Validator ABI drift warning at launch | `validation.qualify` refuses a drifted candidate; the early warning is gone |
| G before M gating inside a session | One fixed mode per loop; in mode `m` G has to replay the frame of every issue |
| Goal ownership, continuation rounds, reserve, native persistence gate | End with the session; one assignment is one bounded run |
