# Inner-loop agent

The [outer loop](../docs/operation.md#run-the-loop) is a program. An agent works
only in the inner loop, on one offline assignment. DSH supplies that agent's
model, turns and session record; this directory adds its tools, brief and
confinement. Everything else in the workbench runs without DSH.

## Provision

Install the pinned DSH `0.2.2-rc.5`, then:

```sh
./agent/provision.sh
```

The dedicated home defaults to `~/.local/share/eu4-dsh` and can be changed with
`EU4_DSH_HOME`. Provisioning creates the `eu4-inner` profile from the shipped
`headless` template and links `@eu4/dsh` from this checkout. It never touches the
user's normal profile and installs no Python dependency, credential or DSH
upgrade. [`agent.inner`](inner.py) writes the tracked
[overlay](profile/inner.patch.yml) before each session and refuses to start when
the composed profile offers any tool beyond its own.

### Provider credentials

The profile names the provider and model and references `OPENCODE_GO_API_KEY`.
DSH resolves the value from the dedicated home's `.credentials.yaml` (mode 600),
through the credentials plugin that the overlay enables, or from the environment;
it is never tracked. `EU4_DSH_PROVIDER` and `EU4_DSH_MODEL`
override the default `opencode-go/deepseek-v4.1-flash`.

## The assignment

The agent works in `<candidate>/.build/inner/<assignment>`, which holds the
editable bodies and the declarations they compile against. It has file tools
confined to that view, static research, scenario inspection, the check and
escalation; no shell, live tools, goals or project instructions
([brief](inner.md)). `eu4_check_scenario` builds the view's files with everything
else taken from the trusted checkout, inside a Seatbelt profile without network,
then runs the native controls, the active scenario and every previously passed
one.

The agent starts with the issue. A difference in contents or a frame
surfaces at a resolve or presentation that is usually correct itself, so its
issue also carries `draws`: the recording is replayed a second time with the
original's own state and drawing functions, and the first drawing call that left
another GL state or other pixels is named with both values, and with where and by
how much both images differ
([how](../docs/knowledge/renderer/live-seams.md#scenario-record-and-replay)).

Records are under `<evidence root>/loop/<mode>/<assignment>/`: `assignment.json`,
`checks/`, `receipt.json` or `escalation.json`, and `session-<n>.jsonl`, the full
session. The trusted parts also run by hand:

```sh
python3.14 -m tools.scenario_check inspect <assignment.json> '{"view":"issue"}'
python3.14 -m tools.scenario_check check <assignment.json>
python3.14 -m agent.inner <assignment.json>
```
