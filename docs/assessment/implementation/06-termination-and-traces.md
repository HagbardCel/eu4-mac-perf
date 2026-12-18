# 6. Verify termination, cleanup and native history

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 and D6 · Operational checks and independent legacy removal

**Readiness.** Verify bounded operation and recovery with the approved launch procedure in use. D6 has separate acceptance below. Its completion does not gate the first useful session. Operational checks below are evaluated externally from normal autonomous work as described in the [execution sequence](../realignment-roadmap.md#implementation-completion-and-deferred-operational-acceptance); implementation completion is verified deterministically. This is not an additional objective for the autonomous agent.

## Exercise distinct exit paths

Match the owning session and goal in the [pinned native events](../architecture-and-scope-gaps.md#native-goal-entry-and-continuation). The [EU4 plugin](../../../dsh/plugin/session.js) currently stops on expiry, external pause and applicable aborted turns. Check terminal goal changes explicitly.

| Observed condition | Required disposition |
| --- | --- |
| Ordinary `turn/end` | Settle the round and flush pending work. Allow [automatic continuation](05-native-continuation.md) while active, armed and admitted. A milestone or a blocked experiment leaves the mission open. |
| `goal/changed` operation `complete` or `block` | Both disarm. Close admission. Verify any completion claim against [scientific evidence](07-autonomous-migration.md#decide-what-the-observations-establish). For `blocked` inspect `blockedReason`. A `model-reported` reason must explain why all authorized work is blocked. Premature completion, `round-limit` and `prompt-rejected` are interruptions. |
| Pause, cancellation or clear | A native `pause` disarms without completing the mission. Preserve the project's terminal treatment of an external pause or operator abort. Distinguish an in-turn pause from cancellation. Allow no automatic work while paused. A `clear` removes the goal and closes its admission. No new goal or resume revives a closed window. |
| Deadline | Enforce the original wall-clock and monotonic bounds, including before submission, while idle and during work. Cancel any active turn. |
| Operational failure | Distinguish loss of activation, failed persistence, worker or checkpoint failure and server exit. Stop further admission on terminal failure. Report the last confirmed state and any uncertainty after a crash. |

**Close admission.** Reuse `createSession` and `stop`. Immediately disarm and refuse new tools and rounds. For model-initiated `complete` or `block`, let `agent/pre-step` admit only the native text wrap-up in that same owner’s admitted turn. Cancellation or deadline expiry still cancels it, even after an earlier stop. Record an interrupted report honestly. Do not wait for a model response to start settlement. If already idle, preserve the terminal event without waiting for another `turn/end`.

**Settle existing work without renewing the window.**

1. Join `settleRound` for registered jobs and tracked subprocesses. Confirm owned-process exit and complete applicable restoration. Check both effects separately using the receipts below.
2. Allow the admitted turn’s `turn/end` to set `pending` even if closure came first. Keep the idle flush available after closure. Let `flush` await shutdown and settlement, joining any in-flight checkpoint. Checkpoint an eligible changed turn exactly once. An unchanged turn needs no commit. Never bypass writer, identity or Git checks. If settlement is uncertain or the checkpoint fails, preserve incomplete work and report it uncommitted or unconfirmed as appropriate.
3. Keep native persistence independent of worker and Git success. Preserve events already available at stop and flush remaining events after the admitted turn ends, even if settlement or checkpointing fails. Use native incremental writes and session flushes. Add an explicit flush only for a demonstrated gap. Never recursively await a flush inside its own listener.
4. Report actual HEAD, remaining edits, worker and game state, restoration and last durable event from surviving records. A model response before settlement cannot certify the final commit. A successful history write or vanished server cannot prove worker exit.

**Use proportionate evidence.** Combine [existing controls](../../../dsh/plugin/tests/integration.test.js), the interactive run and focused native observations. Use separate evidence for cancellation and expiry. Use retained records or isolated faults for abnormal exit. Do not force mission completion or repeat every exit with live EU4.

- Exercise mid-turn completion and blocking, idle external pause and clear, and closure during a pending flush. Verify text-only reporting where applicable, durable terminal events, refused further work and at most one eligible checkpoint across concurrent stops and flushes.
- Induce a controlled settlement failure. Confirm history recovery is still attempted, reopen the persisted record and identify its last event and missing tail. No confirmed checkpoint after failed settlement.
- Check [expired-server ownership](04-interactive-launch.md#guide-and-failure-handling). Reconnect, resume and new goals must fail to reopen admission. Check both launch locks while the server is alive. Verify worker exit separately before restart.

For live effects inspect authentic [process receipts](../../../tools/original_process.py), actual window placement, primary display and focus samples. Verify settings against pre-launch state. Never kill an unverified process or restore shared settings while termination is uncertain. Preserve recovery data and block conflicting launches.

## Recover the behavioral record

Reopen [native history](../architecture-and-scope-gaps.md#retained-session-traces) without resuming work after ordinary completion, expiry, cancellation and recoverable abnormal exit. In DSH `0.2.2-rc.5` inspect `sessions/<encoded-workspace>/<session-id>/session.v4.jsonl.zstd` under the configured home or use native inspection and export. Markdown and headless JSON omit detail. Record the last recoverable event and any missing tail. Preserve useful earlier records without maintaining readers for every historical DSH format.

- **Minimum useful record.** Match session and goal ID and objective revision to the [launch facts](04-interactive-launch.md#launcher-change), including the starting SHA, deadline and live authority. Correlate agent messages and relevant `tool/call` and `tool/result` pairs by ID and time. Identify termination or interruption and its reason where established. Mark unknowns explicitly.
- **Claim-specific links.** Require automatic round evidence for continuation, commit identities for changed checkpoints and acquisition IDs, artifacts and receipts for scientific claims. Identify uncommitted changes separately. Report missing core events as an incomplete trace. A broken checkpoint link precludes attributing implementation effort to that change. Missing receipts leave scientific claims unsupported. Report the final budget and any unverified cleanup or activation state.
- Preserve exposed decision summaries, token usage and cost when available. Missing cost alone does not invalidate the trace. Never infer hidden reasoning or binary provenance. Keep sensitive records outside Git, avoid secrets and reference large payloads in place. UI masking cannot sanitize stored history. Add only demonstrated missing facts through existing records. No telemetry service, transcript copy or deletion schedule.

## Remove the legacy runtime dependency

**Separate D6 acceptance.** Removal is binding. Before changing [`bounded`](../../../tools/live_session.py) and [`_acquire`](../../../tools/capture.py), compare their call sites with the consumed interfaces at `23e8b99c`. Consolidate only these effects in the existing owners.

1. **Exclusion.** Match `acquire`, `check_manual_game` and `child_fds` in `automation/launch_lease.py`. Match the per-user lease directory and `lease_path` derived from resolved path, device and inode. Preserve exclusive installation locking and `campaign_guard.require_live_campaign` checks for current and legacy markers before and after taking the shared `native-window.lock`. Pass both descriptors via `pass_fds` to the direct child or debugger. Close local copies without unlocking inherited locks. Launcher workspace locks do not exclude a conflicting game.
2. **Display and settings.** Match `gfx_display.find_display`, `launch_environment` and [focus and placement constraints](../../../AGENTS.md#background-isolation-for-original-eu4-execution). Preserve `prepare_windowed_settings` refusal for a missing configured GOG settings file, backup and digest checks, `restore_settings` conflict handling and the authorized single GOG settings owner (provisioning is explicit; there is no alternate snapshot). Check direct `launch-receipt.json` or LLDB `native/lifecycle.json` for ownership and termination. Check outer `display-restoration.json` and actual bytes or absence separately. An attempted write or inner restoration to prepared settings cannot establish full restoration. Preserve backups and unrelated edits on conflict.
3. **Proof without the checkout.** Remove both import paths, the external exception dependency and [launcher](../../../dsh/run.py) checkout admission, `--live-display-procedure` and `procedure` binding. Align §14, guide and [fixtures](../../../tests/support.py). Verify mutual exclusion in both directions with isolated old and new lock holders, including a child retaining descriptors after its parent exits and an exclusive offline owner. Cover manual game, invalid display, cancellation, deadline, uncertain exit and restoration failure with existing controls. Require actual direct and debugger receipts with the checkout absent before declaring D6 complete.
