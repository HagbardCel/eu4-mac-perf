# 5. Demonstrate automatic continuation across a changed checkpoint

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 · Focused operational demonstration after authorization

**Pass condition.** From one browser submission, show a useful change, its execution, a settled Git commit and subsequent use in a **different automatic goal round**. The session, goal, objective revision, workspace, validator and original deadline must stay bound. A single long turn cannot establish automatic continuation.

Implementation completion is established through source review and applicable deterministic controls. The operational demonstration below is intentionally deferred to normal autonomous work and evaluated externally as described in the [execution sequence](../realignment-roadmap.md#implementation-completion-and-deferred-operational-acceptance); controlled tests do not replace it.

## Observe the transition

Use [the web route](04-interactive-launch.md) with a clean linked candidate. Record its initial SHA and branch. Use a real need for a [candidate scientific edit](03-scientific-tools-and-checkpoints.md). The agent selects the investigation. Do not prescribe a function, create a dummy commit or alter the permanent goal to force a test.

**Optional offline check.** A shorter authorized offline-only session may demonstrate the transition below before or alongside live work. Use the same interactive goal, a useful diagnostic change and [termination and history checks](06-termination-and-traces.md). Reuse that evidence without prescribing a duration. Authentic acquisition, display isolation, game cleanup and renderer correctness still need applicable live evidence.

| Point | Required observation | How to check |
| --- | --- | --- |
| Entry | The configured workspace exposes native goals and scientific tools. One submission creates the intended goal in the correct fresh session. | Match the command response and native `goal/change` to session ID, objective, goal ID and revision. Observe active phase **and** armed activation in the running process. |
| First admission | Verify `agent/pre-step` admits the first native goal turn and the session admits actual tool use. Time spent opening the browser reduces the remaining window. | Inspect the [first-owner guard](../../../dsh/plugin/session.js) against the actual order of `snapshotEvents()` and `user/message`. If it refuses the fresh turn, correct that specific case. Preserve rejection of stale sessions, wrong workspaces and second owners. |
| Changed round | Accept the initial turn if demonstrably under this native goal, or an automatic round. A candidate edit affects an acquisition or diagnostic result before settlement. | Relate goal identity and revision to the turn, tool call, result and affected file. Identify the executing checkout and changed observation. Retain the receipt reference when acquiring evidence. |
| Settlement | `turn/end` makes the admitted turn pending. The EU4 `session/flush` handler waits for worker settlement, checks Git identity and records exactly one clean candidate commit for the change. | Inspect the [plugin](../../../dsh/plugin/session.js), its checkpoint message and Git parent, paths and diff. Match the parent to the previous settled SHA. Reconcile [source use](02-authority-and-source-budget.md#reconcile-a-checkpoint). |
| Automatic next round | The [native driver](../architecture-and-scope-gaps.md#native-goal-entry-and-continuation) supplies a subsequent `user/message` with `source.kind=goal`, the same `goalId` and `revision` and a positive `round` distinct from any earlier automatic round. | Verify actual work using the settled change without another user request, resume, goal edit or relaunch. Check the original deadline and permissions still apply. A queued attempt without an admitted turn and result is insufficient. |

One automatic follow-up suffices even if the first useful goal turn lacks a positive round number. Two successive automatic rounds also qualify. Exclude ordinary prompts, context alone and intervening user messages. Correlate native events, Git ancestry and results. A message may queue earlier, but the next turn must enter only after settlement. An unchanged round keeps its SHA without an empty commit.

## Failure cases

Use the existing [plugin integration tests](../../../dsh/plugin/tests/integration.test.js) for controlled faults. Do not induce unsafe faults in a live game.

- Concurrent flushes for the same pending turn join the in-flight `writing` promise and produce at most one commit. Wait for tracked scientific workers to settle. Refuse checkpoint acceptance for an active terminal, uncontrolled writer or failed settlement. Close further admission on failure and preserve the work. A dirty candidate cannot be submitted as the settled qualification target.
- For a path refusal, moved branch, changed HEAD, active Git operation or failed commit, reject further admission. Inspect HEAD, index, working changes and untracked paths. Preserve them. A commit followed by a failed clean check remains unconfirmed. Never reset, discard, auto-merge or create a substitute checkpoint.
- An active but disarmed goal, a missing continuation, a failed persistence flush, a `max-tokens` turn ending, server exit and the native `round-limit` blocker are distinct interruptions. Report the observed one. Do not raise the cap, resubmit or reconnect to extend the window. An individual failed experiment still permits other work while admission is healthy.
- Distinguish the [final response within an admitted turn](06-termination-and-traces.md#exercise-distinct-exit-paths) from a new round. After terminal closure accept no new tool work or continuation, even on reconnect.

Record the observed event and commit identities in the [existing session records](06-termination-and-traces.md#recover-the-behavioral-record). If the link to changed work or its automatic reuse is missing, mark continuation unproven. Preserve the supported partial result. A simulated test alone cannot establish browser-driven continuation.
