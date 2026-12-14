# 5. Demonstrate automatic continuation across a changed checkpoint

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 · Focused operational demonstration after authorization

**Pass condition.** From one browser submission, show a useful change, its execution, a settled Git commit and subsequent use in a **different automatic goal round**. The session, goal, objective revision, workspace, validator and original deadline must stay bound. A single long turn cannot establish automatic continuation.

## Observe the transition

Use [the web route](04-interactive-launch.md) with a clean linked candidate. Record its initial SHA and branch. Use a real need for a [candidate scientific edit](03-scientific-tools-and-checkpoints.md). The agent selects the investigation. Do not prescribe a function, create a dummy commit or alter the permanent goal to force a test.

| Point | Required observation | How to check |
| --- | --- | --- |
| Entry | The configured workspace exposes native goals and scientific tools. One submission creates the intended goal in the correct fresh session. | Match the command response and native `goal/change` to session ID, objective, goal ID and revision. Observe active phase **and** armed activation in the running process. |
| Changed round | A positive-numbered goal-sourced `user/message` starts work. The candidate edit affects an acquisition or diagnostic result before settlement. | Relate the message to a turn, tool call, result and affected file. Identify the executing checkout and changed observation. Retain the receipt reference when acquiring evidence. |
| Settlement | `turn/end` makes the admitted turn pending. The EU4 `session/flush` handler waits for worker settlement, checks Git identity and records exactly one clean candidate commit for the change. | Inspect the [plugin](../../../dsh/plugin/session.js), its checkpoint message and Git parent, paths and diff. Match the parent to the previous settled SHA. Reconcile [source use](02-authority-and-source-budget.md#reconcile-a-checkpoint). |
| Automatic next round | The [native driver](../architecture-and-scope-gaps.md#native-goal-entry-and-continuation) supplies a subsequent `user/message` with `source.kind=goal`, the same `goalId` and `revision` and the next positive `round`. | Verify actual work using the settled change without another user request, resume, goal edit or relaunch. Check the original deadline and permissions still apply. A queued attempt without an admitted turn and result is insufficient. |

For example, the evidence can show goal round `n` changing a selector, a corresponding result, `turn/end`, a clean child commit and round `n+1` using that selector on the same goal. A second ordinary user message between rounds invalidates that demonstration. Use event order, Git ancestry and tool results together. A DSH turn number and a goal round number need not be equal. An unchanged round returns the prior SHA without an empty commit. Automatic continuation concerns admission **after** settlement, even if a message is queued earlier.

## Failure cases

Use the existing [plugin integration tests](../../../dsh/plugin/tests/integration.test.js) for controlled faults. Do not induce unsafe faults in a live game.

- Concurrent flushes must wait for the same settlement and produce at most one commit. A terminal, active writer or failed settlement must prevent checkpoint acceptance. A dirty candidate cannot be submitted as the settled qualification target.
- For a path refusal, moved branch, changed HEAD, active Git operation or failed commit, reject further admission. Inspect HEAD, index, working changes and untracked paths. Preserve them. A commit followed by a failed clean check remains unconfirmed. Never reset, discard, auto-merge or create a substitute checkpoint.
- An active but disarmed goal, a missing continuation, a failed persistence flush, a `max-tokens` turn ending, server exit and the native `round-limit` blocker are distinct interruptions. Report the observed one. Do not raise the cap, resubmit or reconnect to extend the window. An individual failed experiment still permits other work while admission is healthy.

Record the observed event and commit identities in the [existing session records](06-termination-and-traces.md#recover-the-behavioral-record). If the link to changed work or its automatic reuse is missing, mark continuation unproven. Preserve the supported partial result. A simulated test alone cannot establish browser-driven continuation.
