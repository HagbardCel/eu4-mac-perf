# 6. Verify termination, cleanup and native history

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 and D6 · Operational checks and legacy removal

**Outcome.** An operator can distinguish closed admission, disarmed continuation, worker settlement, EU4 cleanup, Git recovery and durable history. Prove each applicable effect separately. Use the existing [session plugin](../../../dsh/plugin/session.js), process receipts, Git and DSH records.

## Exercise distinct exit paths

Use separately authorized bounded demonstrations for mutually exclusive endings. Keep fault injection in isolated fixtures with no live game or shared settings. Reuse an observed clean close for ordinary persistence checks. Never mark the migration complete just to exercise shutdown.

| Trigger | Required behavior and evidence |
| --- | --- |
| Ordinary end | Observe final turn and flush, actual end reason, disarm and closure of the authorized window. Inspect final settled SHA and any remaining changes. A milestone or normal turn end alone must allow [continued work](05-native-continuation.md). |
| Operator cancellation | Verify an external pause or operator abort closes admission and disarms the owner. Distinguish the plugin’s external `goal/changed` pause handling from an agent-initiated pause. Confirm cancellation reaches the active turn and registered workers. |
| Deadline | Compare wall-clock and monotonic checks with the original deadline. Verify denial of further work both while busy and while idle. Expiry before submission grants no turn. A reconnect or a new goal cannot revive admission. |
| Unexpected exit or failed settlement | Preserve recoverable history, receipts and Git changes. Report the last confirmed operation, uncertain workers and missing evidence. Do not equate server disappearance, a cancelled call or a stop marker with successful cleanup. |

In `createSession`, trace `stop`, `settleRound` and `flush`. The plugin currently handles expiry, external pause and aborted turns. Verify normal completion separately. If a terminal session still admits work, close that gap through the existing stop path after the final turn settles. Do not treat every `turn/end` as terminal. Require no new tool or turn admission after closure. Verify shutdown of registered jobs and tracked subprocesses before accepting a final checkpoint. Test overlapping stop and flush through [existing controls](../../../dsh/plugin/tests/integration.test.js). If settlement fails, keep work in place and withhold a clean result. Report detached workers and hard-kill limits honestly.

For a live acquisition, check the owned process identity and exit separately in the [direct launch or debugger receipt](../../../tools/original_process.py). Check the actual window bounds, primary display and focus samples. Verify the primary and alternate settings dispositions in `display-restoration.json` against their pre-launch state. Never terminate an unverified process or restore shared settings while termination is uncertain. Preserve recovery data and block conflicting launches. A missing receipt leaves the affected claim unresolved.

## Recover the behavioral record

Test recovery after ordinary completion, expiry, cancellation and a recoverable abnormal exit. After each exit, reopen the [native history](../architecture-and-scope-gaps.md#retained-session-traces) from the resolved dedicated home without resuming work. For the inspected DSH `0.2.2-rc.5`, look under `sessions/<encoded-workspace>/<session-id>/session.v4.jsonl.zstd`. Prefer native history and supported export. Markdown and headless JSON omit detail. The runtime activation state can disappear on restart. Retain the observed disarm outcome separately through existing records if native history lacks it.

- Match the [launch facts and trace fields](../architecture-and-scope-gaps.md#retained-session-traces) to the session, goal and revision. Keep exposed decision summaries, tool arguments, results and errors where safe. Follow positive-numbered goal rounds through turn endings. Match `tool/call` to `tool/result` by call ID and timestamp. Record gaps, including the last recoverable event after abnormal termination.
- Correlate checkpoint parents, acquisition IDs, artifact digests and scientific receipts. Confirm a reviewer can reconstruct a changed round, its reuse, final budget and end reason. Receipts establish the actual scientific result. Never infer unrecorded costs, hidden reasoning, cleanup or binary provenance.
- Keep private records outside Git. Avoid credentials, authenticated URLs and unrelated data. Display masking cannot sanitize persisted history. Reference large payloads in place. Add only facts shown to be missing through existing records. No telemetry service, transcript copy or deletion schedule.

## Remove the legacy runtime dependency

**D6 is binding and can proceed independently of web readiness.** When implementing it, extract only the behaviors consumed from `23e8b99c` into the existing approved [launch envelope](../../../tools/live_session.py). Retain the existing direct and LLDB process owners.

1. Preserve `launch_lease.acquire` installation identity and manual-game exclusion, plus `campaign_guard.require_live_campaign` marker checks and the shared live lock against an offline owner. Preserve inherited descriptors through launch and child exit. Reuse the qualified non-primary `EU4 Test` display at 1920×1200 with HiDPI disabled, a 1728×1117 window and 27 px margin. Enforce the [focus guard and display isolation](../../../AGENTS.md#background-isolation-for-original-eu4-execution). Recover the exact prior settings for both standard and GOG locations, including original absence. If ownership is ambiguous or unrelated edits appear, preserve the files and report restoration as unresolved.
2. Remove both historical import paths in `bounded` and [`_acquire`](../../../tools/capture.py), including the external exception dependency. Remove [launcher](../../../dsh/run.py) checkout admission, `--live-display-procedure` and the `procedure` binding. Update the guide, §14 and [fixtures](../../../tests/support.py) together. Preserve executable and artifact checks, deadline, cancellation and restoration.
3. With the checkout absent, cover contention, manual game, invalid display, cancellation, uncertain termination and restoration failures using [trace](../../../tests/test_trace.py), [live](../../../tests/test_live.py) and [launcher](../../../tests/test_launcher.py) controls. Verify both admitted launch paths with real receipts before claiming operational equivalence. Passing import checks alone cannot close D6.
