# 4. Start one interactive DSH goal

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 · Launcher and operating instructions

**Outcome.** The operator runs the existing web launcher, opens the URL announced by DSH and submits the [canonical command](../realignment-roadmap.md#one-native-dsh-goal) once in a fresh session in the bound candidate. DSH owns the next turn. No second prompt or routine scientific permission is needed.

## Launcher change

1. Keep [provisioning](../../../dsh/provision.sh) and the [tracked overlay](../../../dsh/profile/cordis.patch.yml). Preserve the pinned web profile, plugin identity, native goal and round driver, confined foreground tools, disabled scheduler and existing launch locks. In [`dsh/run.py`](../../../dsh/run.py), reuse `resolve`, `validate`, `admit`, `compose` and `register_workspace`. A failed check must stop before displaying the migration instruction.
2. Keep the existing calculation in `main`. Compute the absolute deadline once from launch time and `args.minutes`. Pass the same value to the native session and live bindings. Profile composition, workspace registration and operator delay consume time. Do not shift the start to browser connection, submission or first model response.
3. Extend the existing flushed summary after successful composition and registration, before web `os.execvpe`. If the window has expired, refuse to offer a fresh goal. Print the fields below using the bound values. Keep the native `--profile eu4 --port` invocation. Do not wait for, parse or repeat a server URL. Native output may contain authentication material.

| Output | Source and acceptance condition |
| --- | --- |
| Candidate and validator | Resolved candidate path, admitted branch and starting full SHA. Distinct validator path and verified full `args.validator_commit`. |
| Envelope | Authorized minutes and the same absolute deadline rendered in UTC. Give the 51,490 maintained LOC ceiling including tests. Never add the proposed headroom. |
| Locations | Resolved evidence root, dedicated home actually passed as `DSH_HOME` and its native `sessions/` location for the pinned profile. Honor `EU4_DSH_HOME` and `EU4_EVIDENCE_ROOT`. Do not guess a future session ID. |
| Operator action | Direct the operator to the URL reported by DSH, the named workspace and a fresh session. Print the linked command verbatim on one unprefixed line. No shell quoting, prompt symbol, interpolated task, credentials or bindings dump. |

## Guide and failure handling

Replace the headless instruction in [normal operating mode](../../../dsh/README.md#normal-operating-mode) and its live example. Keep `--workspace`, `--validator`, `--validator-commit`, duration, the pinned executable, placement and isolation libraries, window probe and original capture observer. Bind `--live-candidate-gl` and `--live-candidate-metal` to distinct paths inside `.build/`. Keep the 15–120 second launch limit capped by remaining session time. Use the existing display procedure until [D6](06-termination-and-traces.md#remove-the-legacy-runtime-dependency) removes the dependency. Keep the guide accurate across that transition. An offline-only launch conveys no live authority. Identify missing live bindings explicitly.

A launch failure after printing instructions leaves no established session. Report it as an interruption. A late submission receives only remaining time. Expiry closes admission even if no operator has connected. A reconnect grants no new window. Never automate the browser, simulate typing, inject goals or retry through an external loop.

## Acceptance

Extend [`LauncherPathTests`](../../../tests/test_launcher.py) to capture the summary alongside the existing intercepted exec. Compare the printed fields with the actual argument vector and bindings for default and overridden homes, dynamic port zero, a fixed port and a nondefault duration. Check that the command occurs exactly once and a sentinel secret is absent. Simulate a delayed submission and compare its remaining time to the original deadline. Exercise invalid validator identity, missing profile, expired window and invalid capture bindings. Distinguish a refused launch from an expired but still visible web server.

During the [authorized web demonstration](05-native-continuation.md), check the server exposes the goal command and bound tools. Record the actual objective and deadline. Printed text alone establishes only the launcher behavior. Headless activation, repair and removal are outside this acceptance check.
