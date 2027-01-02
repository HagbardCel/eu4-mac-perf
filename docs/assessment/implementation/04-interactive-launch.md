# 4. Start one interactive DSH goal

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 · Launcher and operating instructions

**Outcome.** The operator runs the existing web launcher, opens the URL announced by DSH and submits the [canonical command](../realignment-roadmap.md#one-native-dsh-goal) once in a fresh session in the bound candidate. DSH owns the next turn. No second prompt or routine scientific permission is needed.

## Launcher change

1. Keep [provisioning](../../../agent/provision.sh) and the [tracked overlay](../../../dsh/profile/cordis.patch.yml). Preserve the pinned web profile, plugin identity, native goal and round driver, confined foreground tools, disabled scheduler and existing launch locks. In [`dsh/run.py`](../../../dsh/run.py), reuse `resolve`, `validate`, `admit`, `compose` and `register_workspace`. A failed check must stop before displaying the migration instruction.
2. Keep the existing calculation in `main`. Compute the absolute deadline once from launch time and `args.minutes`. Pass the same value to the native session and live bindings. Profile composition, workspace registration and operator delay consume time. Do not shift the start to browser connection, submission or first model response.
3. Extend the existing flushed summary after successful composition and registration, before web `os.execvpe`. If the window has expired, refuse to offer a fresh goal. Print the fields below using the bound values. Keep the native `--profile eu4 --port` invocation. Do not wait for, parse or repeat a server URL. Native output may contain authentication material.

| Output | Source and acceptance condition |
| --- | --- |
| Candidate and validator | Resolved candidate path, admitted branch and starting full SHA. Distinct validator path and verified full `args.validator_commit`. |
| Envelope | Authorized minutes and the same absolute deadline rendered in UTC. Identify live-enabled or offline-only operation from the admitted bindings. State the role-separated source policy without presenting a numerical migration ceiling or [temporary overlap](02-authority-and-source-budget.md#reconcile-a-checkpoint) as a migration gate; harness-development budget applies only to harness changes. |
| Locations | Resolved evidence root, dedicated home actually passed as `DSH_HOME` and its native `sessions/` location for the pinned profile. Honor `EU4_DSH_HOME` and `EU4_EVIDENCE_ROOT`. Do not guess a future session ID. |
| Operator action | Direct the operator to the URL reported by DSH, the named workspace and a fresh session. Print the linked command verbatim on one unprefixed line. No shell quoting, prompt symbol, interpolated task, credentials or bindings dump. |

**Recover the launch facts.** Check [native history](06-termination-and-traces.md#recover-the-behavioral-record) and existing records for the first three rows and eventual disposition. If facts or links are missing, retain only the missing sanitized metadata in the existing home’s `state/` outside Git. Reuse the unique launch identifier in `stopPath` to associate the window with the actual owner session and goal IDs as they become known. Never infer identity from timestamps or workspace alone. Record a pre-submission expiry without inventing a goal. Exclude credentials, auth URLs, raw environments and transcript copies.

## Guide and failure handling

Replace the headless instruction in [normal operating mode](../../../dsh/README.md#normal-operating-mode) and its live example. Keep `--workspace`, `--validator`, `--validator-commit`, duration, the pinned executable, placement and isolation libraries, window probe and original capture observer. Bind `--live-candidate-gl` and `--live-candidate-metal` to distinct paths inside `.build/`. Keep the 15–120 second launch limit capped by remaining session time. Use the existing display procedure until [D6](06-termination-and-traces.md#remove-the-legacy-runtime-dependency) removes the dependency. Keep the guide accurate across that transition. An offline-only launch conveys no live authority. Identify missing live bindings explicitly.

Document the [G capture route](03-scientific-tools-and-checkpoints.md#route-reconstructed-gl-capture-during-adoption) alongside O and M. Enable G only with the approved GL observer and separately bound G candidate. Keep ordinary candidate diagnostic outputs in ignored `.build/`.

A launch failure after printing instructions leaves no established session. A late submission receives only remaining time. Expiry permanently closes scientific admission even before connection. The server may stay up for inspection with its home and worktree locks held. Document that the operator must terminate it and resolve any remaining worker or restoration uncertainty before another authorized launch. Never release locks early, renew a window through reconnect or resume, automate the browser or add a supervisor.

## Acceptance

Extend [`LauncherPathTests`](../../../tests/test_launcher.py) at the intercepted exec. Compare resolved summary values and live or offline authority with the actual bindings. Check one verbatim command, no sentinel secret, and unchanged deadline, profile and server arguments. Reuse existing validation tests for unchanged behavior. Check elapsed time before submission in the web demonstration.

During the [authorized web demonstration](05-native-continuation.md), check the server exposes the goal command and bound tools. Recover the actual objective and launch facts without terminal scrollback. Verify the record identifies the right window even when a workspace is reused. Headless activation, repair and removal are outside this acceptance check.

Implementation completion is verified deterministically; the browser-driven demonstration is deferred to normal autonomous work and evaluated externally as described in the [execution sequence](../realignment-roadmap.md#implementation-completion-and-deferred-operational-acceptance).
