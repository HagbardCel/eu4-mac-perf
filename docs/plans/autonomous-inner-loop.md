# Phase 2 — Autonomous Inner Loop

[Roadmap](live-shadow-replay-loop.md) · [Verified scenario](boundary-scenario-replay.md)
· [Return to live execution](live-shadow-outer-loop.md)
· [Approval required](../../AGENTS.md#4-budget-and-approval)

**Deliverable.** Give the agent the genuine failure reproduced in Phase 1.
Have it repair the actual candidate, demonstrate agreement against O, pass
applicable regressions and return automatically to the original live route.
The first successful cycle ends with evidence that execution passed the
previously failing boundary.

**Precondition.** Before the outer loop accepts an agent-edited candidate
without review, move hook installation and installation reporting out of
`eu4_gl_live.cpp` into sources the candidate cannot change.

## 1. Bind one offline assignment

Extend the DSH launcher and plugin
to take the assignment from the trusted controller. Reuse the pinned DSH
runtime, candidate worktree, locks, model, history, absolute deadline,
cancellation and checkpoint handling. No separate agent service is needed.

- The Outer Loop runs the loop's live launches. Pass the session a fixed
  mode, candidate identity, approved source access, verified active scenario,
  applicable prior scenarios, attempt budget and remaining time. Keep trusted
  storage paths and launch credentials outside agent arguments.
- Mount the scenario tool set instead of the open-ended migration preset.
  The controller owns continuation. Never run two goal controllers in one
  session. Preserve the existing operating mode for its current users until
  approved cutover.
- Start with the first differing call and effect, relevant source and
  dossier references, input summary, expected and actual observations,
  latest diagnostics and remaining budget. Fetch detail on demand. Resume
  a checkpoint only after checking its source and scenario bindings.

A new assignment cannot reset the authorized window. Reserve time to settle
pending work, checkpoint and restore live state. Do not start a launch when
the remaining envelope cannot accommodate it.

## 2. Restrict access by responsibility

Use session guards and tool registration together. Disabling live
bindings alone currently leaves other tools available. Register an explicit
allowlist, enforce it again at invocation and reject unrecognized tools.

| Source responsibility | G assignment | After G completion, M assignment |
| --- | --- | --- |
| Candidate G functions and shared recovered semantics | Read and edit | Read only |
| Candidate Metal functions, backend and translation | Hidden | Read and edit |
| Required ABI and backend declarations | Read only | Read only |
| Hooks, build recipes, recording, validators, protected evidence and Git metadata | No direct access | No direct access |

Use the callable bodies separated in Phase 0. Where a mixed file still
contains trusted plumbing, split the body at that boundary before exposing
it for editing. Enforce the same roots for searching, reading and writing,
including path resolution and symlinks. Keep instructions and trusted
modules outside editable roots. Do not copy the renderer into parallel trees.

Build from an immutable snapshot of the admitted candidate files with the
trusted build recipe and toolchain. Confine compilation and native execution
separately from editor permissions. Provide only admitted inputs and fresh
bounded output to replay. Preserve existing [qualification protections and
limits](../architecture.md#reference-corpus-limitations-accepted). The agent
can inspect expectations through diagnostics. The candidate cannot choose
the expectations, comparator or verdict.

## 3. Expose a small investigation surface

| Tool | Implementation and result |
| --- | --- |
| `read`, `grep`, `glob`, `edit`, `write` | Reuse the native file tools under the source restrictions above. Invalidate affected build results on edits. |
| `eu4_research` | Reuse [indexed research](../../tools/research.py). Add bounded disassembly for a resolved function or address range in the pinned executable using the admitted toolchain. |
| `inspect_scenario` | Select a bounded call range, object lifetime, shader, resource observation or latest difference within the assignment. Reuse [evidence inspection](../../tools/evidence.py), [workload attribution](../../tools/workload_view.py) and comparator diagnostics. |
| `check_scenario` | Accept no paths, build options, expectations or policy overrides. Run the bound checks below and return the first actionable difference or the trusted outcome. |
| `escalate` | Return the blocker, last reached boundary and relevant evidence. Close admission and preserve the checkpoint. |

Support investigation of a failing prior scenario through the same bounded
inspection tool. Keep the active assignment and regression set fixed.
Live runs are allowed through the live tools. No shell, background jobs,
user-selected execution, manual progress commands, goal management or qualification are exposed.

## 4. Validate one source snapshot

Use the [Phase 1 executor](boundary-scenario-replay.md#4-admit-the-scenario-for-correction)
for both stages. The trusted checker owns the following sequence.

1. Bind source contents, including shared dependencies, to the current
   workspace revision and edits. Record harness, comparison rules, compiler,
   SDK and target architecture. Build the offline host from this snapshot.
2. Run the active scenario from its initial state. Report build failures,
   remaining mismatches or the next missing function with their evidence.
   Keep correcting the same case while the recording is sufficient.
3. Only after the active case passes, run all previously passed failure
   scenarios for this mode on that build, each from fresh state. Derive
   the set from retained trusted passes, including corrections awaiting
   live confirmation. Record an empty first set explicitly. A missing
   required case blocks the pass. Carry forward applicable reviewed effects
   and controls even if the current case does not exercise them.
4. Build and verify the corresponding live library from the same source.
   Reuse [candidate snapshot and dependency checks](../../tools/candidate.py).
   Verify the installed-site contract and artifact identity before launch.
5. The trusted owner writes an immutable outcome in its protected output
   area. Bind the input and expectation digests, regression membership,
   actual host and library digests, observations, rules and source closure.
   Invalidate the result if any applicable binding changes.

Build errors and scientific failures return to the agent within its budget.
A regression identifies the failed case and effect. The next check again
starts with the active case. Missing evidence, a broken executor or an
operational refusal cannot be resolved by weakening a check. Stop and
escalate. Keep diagnostic results separate from independent qualification.

## 5. Continue live execution

On a trusted pass, close editing, join outstanding work and use the existing
checkpoint owner. Verify that the settled commit contains the exact tested
source, accounting for a change of Git identity at checkpoint. Reject any
late edit or artifact substitution. Record the correction in the existing
session history with its evidence and remaining limits.

The Outer Loop consumes the bound result once without running offline checks
again. Launch through the same authorized route with the verified library
and fresh launch receipts. Require actual dispatch at the former failure
and evidence of the corrected effect, then observe continued execution.

| Live outcome | Action |
| --- | --- |
| Former failure corrected and next issue reached | Preserve the correction, retain the passing scenario for regression and hand the next genuine issue to Phase 1. |
| Configured situation completes with required observations | Report verified coverage and continue the configured sequence. |
| Same discrepancy immediately recurs | Stop and compare live and replay inputs, dispatch and observations. Escalate the disagreement. |
| Former boundary not reached or correspondence uncertain | Leave live correction unverified. Report the changed route or missing evidence. |
| Deadline, cancellation, explicit escalation or operational failure | Close admission, settle owned work, checkpoint and report any uncertainty. Never launch again after an isolation or restoration failure. |

**Exit evidence.** Link the original failure, verified offline reproduction,
candidate change, active and regression results, checkpoint and fresh live
observation beyond the failure. Exercise applicable DSH integration controls
for denied access, stale outcomes, cancellation and settlement alongside
this work. A successful cycle advances G reconstruction. Only the separate
[G completion review](../architecture.md#complete-g-before-resuming-metal-migration)
can reopen Metal migration. The operator approved it on 2027-01-02.

## Cost and retirement

At `f8a2dc54` the DSH launcher and plugin comprise 3,024 lines, including
370 in `progress.js`. Reuse session and file-tool enforcement. Allow roughly
250–450 net lines for assignment and access, 200–400 for inspection and
research, and 300–600 for checked builds, receipts and controller handoff.
These estimates assume the existing runtime can host a constrained assignment.

| Prospective net LOC | Scientific harness | Enabling | Permanent controls | Harness total |
| --- | ---: | ---: | ---: | ---: |
| Phase 2 | 150–300 | 600–1,150 | 150–300 | 900–1,750 |

The actual G correction is migration work. Its size depends on the genuine
failure and has no harness LOC limit. Take no advance credit for retiring
`eu4_progress`. At cutover, preserve its applicable effect, correspondence
and stale-evidence checks before removing superseded orchestration. Refresh
estimates under the [shared budget rules](live-shadow-replay-loop.md#implementation-and-source-accounting).

## Delivered

| Requirement | Owner |
| --- | --- |
| Installer outside candidate content | `renderer/live/gl_live_install.cpp` |
| Assignment, editable and readable files | `tools/assignment.py` |
| Snapshot, confined build and replay, controls, regressions, receipt, settlement check | `tools/scenario_check.py` |
| Agent tools and admission | `agent/plugin/inner.js`, `agent/profile/inner.patch.yml` |
| One session and its continuation | `agent/inner.py` on DSH's headless profile |
| Handoff, commit, live verification | `tools/shadow_loop.py` |

Choices that differ from the text above:

- The agent's working directory is a view holding only the listed files: the
  candidate's editable bodies and the trusted declarations. The checker builds
  everything else from the trusted checkout, which replaces the harness diff.
- The inner session is a separate DSH profile with its own small launcher and
  plugin. It did not extend the goal-driven session, which Phase 4 removed.
- The controller commits the checked view after DSH has exited. Process exit
  closes editing; no in-session checkpoint is needed.
- No live tools are mounted. The plan permits them; the outer loop performs
  every live run, and no assignment has yet needed another observation.
- An M assignment ends with the frame of its issue, because a Metal candidate
  stops long before the recorded end. G recordings that passed are its input.

### Runs with the real agent

On 2027-01-02 `opencode-go/deepseek-v4.1-flash` worked on four recordings: the
two authentic discrepancies of Phase 3 and two seeded defects whose effect
surfaces far from its cause. All 20 runs passed, 19 on their first check and one
on its second after a failed build. Time includes replay, build and check. The samples are
small and vary a lot between runs.

| Recording | First version | Final version |
| --- | --- | --- |
| Seeded: vertex colors not normalized, seen at a presentation | 313 s, 4.1 M tokens | 58 and 60 s, 0.5 and 0.7 M |
| Seeded: wrong filter for textures with mips, seen at a resolve | 121 s, 1.3 M | 92 and 96 s, 0.3 and 0.1 M |
| Authentic: `_GfxSetScissorRectangle` missing | 81 s, 0.3 M | 90 s, 0.3 M |
| Authentic: `_GfxDraw2dLines` missing | 238 s, 1.9 M | 125 s, 0.6 M |

The first version of the two seeded runs also had a hint: the candidate's path
named the seed. Versions in between took up to 438 s on the second row.

What made the difference, and what did not:

- The dedicated home's key was never read, because the shipped headless template
  disables the credentials plugin. The overlay enables it.
- Naming the differing pixels, their first drawing call or the candidate's GL
  state at that call did not help reliably: the agent compared each value with
  memory that looked right (a `min_filter` that equals the sampler's other
  filter word) and re-derived state that the recording had already confirmed.
  These views were removed again.
- Comparing with the original's own functions did: the agent starts from
  `min_filter: candidate 0x2601, original 0x2701` and needs to find one body.
- The issue, the exported declaration and the function's dossier are part of the
  first message, and recorded memory reads as 32-bit words. Both save steps.

A third seed, a body that ignores the separate alpha blend factors, ran clean
live. That was correct: in the recordings of that situation no drawing call uses
such factors (0 of 9,232, in the original's run as well). Clean coverage says
nothing about paths that a situation does not take.

### Metal assignments

The same agent and model got two sample sessions in mode m on 2027-01-02, offline
on the recording of `dsh-gl-ys1pruvt`. Their changes stay on sample branches.

| Assignment | Result |
| --- | --- |
| `_GfxInitializeTexture` keeps only the first mip level (call 84) | Passed on its second check, 4.5 min and 2.9 M tokens |
| Third presentation differs in two pixels by one level | No correction in 13 min, stopped. The cause was the backend's [resolve](../knowledge/gfx/init/_GfxPresent.md#row-order-and-resolve-rounding-explain-the-residual-2027-01-02), corrected with the harness |
| `_GfxDrawIndexed` refuses a base vertex (call 24,527) | Implemented by its second check after 5.5 min. The assignment stayed open: 4,000 calls later the same frame resolves an offscreen target whose drawing differs |

- With G's pixels as reference the last check named the cause's location by itself:
  the first drawing call into a framebuffer object differs in five pixels by one
  level. Framebuffer objects are now rendered in GL's row order, which did not
  change these five pixels: their cause, and the later
  [map differences](../knowledge/gfx/init/_GfxPresent.md#row-order-and-resolve-rounding-explain-the-residual-2027-01-02),
  are open before assignments beyond the first map frame can pass.
- An assignment ends with a frame, the smallest unit that the original confirms.
  A frame with several causes needs all of them in one session.
- A live launch with the Metal shadow (`dsh-gl-3dp8xz15`, with the first
  correction) matched 70 of 70 presentations and stopped at call 24,527, as the
  offline replay of the earlier recording had. Its own recording reproduces it.
