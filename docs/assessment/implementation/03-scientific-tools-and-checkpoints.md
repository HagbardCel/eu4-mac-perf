# 3. Execute and checkpoint candidate scientific tools

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 and D5 · Integration changes

**Outcome.** An agent can change what an experiment observes, run that change, distinguish the result from independent acceptance and reuse the checkpoint under the same goal. Implement the [three execution roles](../realignment-roadmap.md#authority-within-the-envelope) through the existing CLI bindings. No new dispatcher, RPC, privileged shell or second tool family.

## Make the executing revision explicit

Use [`mountTools` and `invoke`](../../../dsh/plugin/tools.js) with the roots supplied by [`apply`](../../../dsh/plugin/index.js). Keep fixed module names, argument arrays, bounded environment, session signal, foreground guard and output validation. The table specifies the target routing. The [baseline bindings](../architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) describe what runs today.

| Invocation | Required behavior |
| --- | --- |
| `eu4_function_compare`, `eu4_replay`, `eu4_translate` | Keep candidate execution and normal DSH workspace write confinement. |
| `eu4_compare`, `eu4_live_compare`, `eu4_inspect`, `eu4_research` and retained `eu4_emulate` | Use the candidate CLI for diagnostics under the same confinement. Keep original input identities, read-only research access and tool-specific argument checks. Update tool descriptions and the [operating table](../../../dsh/README.md#scientific-tools). A candidate comparator reporting `exact` produces a diagnostic only. |
| `eu4_capture` and `eu4_trace` | Keep the approved integration checkout, bound interpreter and operational environment for the launch owner. `privileged: true` bypasses the normal sandbox call. Never change its import root to the candidate or let a request select an executable, debugger script or Python module. |
| `eu4_qualify` | Keep the distinct clean approved validator, `qualificationTarget()`, fixed build and fresh output. Only an optional case comes from the caller. A candidate copy of `validation/` has no power over this invocation. |

### Exercise the acquisition boundary

1. Run candidate preparation and observation logic under normal confinement. Use the existing [capture request](../../../tools/capture.py) or [trace selectors](../../../tools/trace.py) as data. For capture, run candidate `tools.capture prepare` in the workspace and pass the resulting directory to `eu4_capture`. For tracing, pass bounded registers or memory selections to `eu4_trace`. Verify the changed observation in the new acquisition and its receipt. Reinterpreting an old receipt demonstrates analysis only.
2. The integration owner validates the data against the fixed executable, authorized modes, remaining time and paths. Keep O on the pinned original. Bind G and M only to their respective authorized artifacts. [Snapshot](../../../tools/candidate.py) and recheck each rebuilt candidate before use. Preserve submitted and effective request identities, artifact digest and provenance. The candidate can change its own instrumentation within this admission.
3. Keep the approved lease, display checks, process owner, restoration and evidence destination. Pass the relevant retained reference to the confined comparator. `eu4_live_compare` consumes admitted function observations. Do not feed a rendering capture to it as a function trace. Preserve the existing distinction between malformed output, execution failure and a legitimate scientific disagreement. Correlate candidate interpretation with the immutable receipt and the actual tool revision or dirty diff. A recorded HEAD alone proves no binary provenance.
4. If the desired observation needs a new selector, extend the smallest existing scientific input or admitted instrumentation. Keep launch limits and ownership checks in approved code. Separate any coupled milestone verdict from those checks. A missing observation remains unsupported until acquired. Never admit an arbitrary replacement by dropping `GL_SCOPES` or `METAL_SCOPES` checks. Require review only for an actual protected change.

Permit inspection of original references without widening write access. Preserve the existing `evidence:` meaning relative to `research/` for retained comparisons. Inspect protected files read-only through existing tools. Never grant a new writable root or accept a workspace document as an original acquisition.

## Keep the result

Extend [`ADMITTED_TREES` and `admitted`](../../../dsh/plugin/session.js) to cover candidate `tools/` and `validation/` alongside current scientific, test, knowledge and build paths. Remove the now redundant shader file exception. Keep ordinary enabling edits eligible within these paths. The running `dsh/` integration stays bound to the approved checkout. Candidate edits to mixed-purpose modules have effect only in the candidate role. A checkpoint cannot install changes as the running integration or validator. Exclude logs, artifacts and private data. Preserve conflict, symlink, gitlink, branch, expected HEAD, worktree and clean-result checks. Include the [budget check](02-authority-and-source-budget.md#reconcile-a-checkpoint) before committing. Handle refusals as [checkpoint failures](05-native-continuation.md#failure-cases).

## Acceptance

Extend the [existing integration tests](../../../dsh/plugin/tests/integration.test.js) with distinguishable candidate, integration and validator behavior. Assert actual module, working directory, confinement and output classification. Exercise an edit under each newly admitted tree, a wrong-role artifact, an escaped path, a modified snapshot and a dirty qualification target. Reuse [trace](../../../tests/test_trace.py) and [live controls](../../../tests/test_live.py) for acquisition effects. Verify failure before unsafe launch or acceptance.

Use the [interactive demonstration](05-native-continuation.md) for positive end-to-end evidence. A simulated spawn proves routing only. Record precisely which acquisition or diagnostic change ran and what remains unsupported.
