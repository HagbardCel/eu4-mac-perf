# Native DSH integration

DSH owns the model, `/goal`, continuation, sessions and the standard tools. This
directory adds only the bounded session, the four scientific tools and the Git
checkpoint. Scientific implementation stays in `tools/` and `validation/`, and
the workbench remains fully usable without DSH.

Permanent ownership is recorded in [docs/architecture.md](../docs/architecture.md)
and the operational limits in [docs/status.md](../docs/status.md).

## Provision

Install the pinned DSH `0.2.2-rc.5`, then:

```sh
./dsh/provision.sh
```

The dedicated home defaults to `~/.local/share/eu4-dsh` and can be changed with
`EU4_DSH_HOME`. Provisioning creates the `eu4` profile from the shipped `web`
template, installs the tracked patch, and links `@eu4/dsh` from this checkout.
It never touches the user's normal profile and installs no Python dependency,
model credential or DSH upgrade.

## Launch one bounded session

```sh
python3.14 dsh/run.py \
    --workspace <linked-candidate-worktree> \
    --validator <clean-trusted-validator-checkout> \
    --validator-commit <approved-full-sha> \
    --minutes 120 \
    --port 0
```

`--minutes` is 1..120 and defaults to 120. `--port 0` selects an available port.
The launcher refuses to start unless:

- the candidate is a clean, registered linked worktree on a named branch;
- the validator is a distinct, clean checkout at exactly the approved commit;
- the candidate, validator, evidence root and dedicated DSH home do not overlap;
- the profile is provisioned from the tracked patch and `@eu4/dsh` resolves to
  this checkout;
- the composed profile enables the native goal, goal driver, sandbox and EU4
  rows, disables scheduling, terminals and extra workspace roots, and selects
  the confined `workspace-write`/`never` permission preset;
- the bound Python interpreter imports NumPy.

The launcher resolves the evidence root through `tools.evidence.root()`,
registers the candidate in the DSH workspace registry, binds the absolute
deadline and starts the web profile. Provider selection and credentials remain
native DSH responsibilities; `EU4_DSH_PROVIDER` and `EU4_DSH_MODEL` override the
default `opencode-go/deepseek-v4.1-flash`.

Start a fresh session in the selected workspace and submit a native `/goal`.
Model rounds are DSH rounds; nothing in this directory drives continuation.

## Scientific tools

| Tool | Implementation | Execution root |
| --- | --- | --- |
| `eu4_research` | `tools.research` | trusted integration checkout |
| `eu4_replay` | `tools.replay` | candidate worktree |
| `eu4_compare` | `tools.compare` | trusted integration checkout |
| `eu4_qualify` | `validation.qualify` | approved validator checkout |

Each tool maps validated arguments to an argument array and spawns the Python
module through DSH's subprocess service; there is no Python tool dispatcher.
Valid JSON remains a scientific result even on a nonzero exit: an image
difference is a disagreement, and an unavailable research status is a capability
result. Malformed or truncated output is an execution failure.

`eu4_replay` executes the candidate checkout and its development hosts. It is
not independent qualification, which runs from the approved validator checkout
with its own compilation and observation.

`eu4_qualify` takes only an optional `--case`. The candidate worktree, checkpoint
commit, validator checkout, approved validator commit and a fresh trusted output
directory are bound by the launcher. The tool checkpoints the current round
first and requires a clean worktree. Its fixed module root and restricted
environment are not a general privileged command interface; if the deployment
cannot establish that separation, run qualification manually instead.

## Deadline, cancellation, checkpoints

The deadline is `launch + minutes`; it is absolute and monotonic and is never
refreshed by a round, retry, reconnect or tool call. The first eligible session
in the bound workspace owns the window. At expiry or after an operator
cancellation the integration closes admission, disarms native continuation,
cancels the active round, aborts registered workers and waits for observable
process-group termination. A stop marker is written under the dedicated home;
its path is printed at launch.

A changed round is committed once as an ordinary candidate commit before the
next round is admitted. Unchanged rounds create no commit. Admitted paths are
`renderer/`, `tests/`, `docs/knowledge/`, `CMakeLists.txt` and
`requirements.txt`; `validation/`, `dsh/`, `AGENTS.md`, `docs/architecture.md`,
`docs/budget.md`, `tools/evidence.py`, `tools/compare.py` and
`tools/process.py` are protected. Unexpected paths, active Git operations,
unmerged entries, symlinks and a dirty post-commit worktree fail the checkpoint
and close continuation while preserving every file.

Recovery is ordinary Git and DSH inspection:

```sh
git -C <workspace> status
git -C <workspace> log --oneline -10
git -C <workspace> diff
```

Inspect prior workers and retained changes, then start a fresh bounded session.
Reconnecting to an existing session is not a new authorisation window.

## Honest limits

- Offline retained evidence only. Live EU4 launch, capture, profiling, agent
  delegation and automatic promotion are outside this integration.
- Workers deliberately detached beyond DSH's process-group observation, or
  killed by an unconditional `SIGKILL`, are outside the cancellation guarantee.
- `workspace-write` restricts writes; it is not a filesystem-read boundary.
  It is practical containment for cooperative scientific development, not
  protection against arbitrary malicious code.
- No model credential is provisioned by this directory.

## Verification

```sh
python3.14 -m unittest discover -s tests -v
node --test dsh/plugin/tests/
```

The full acceptance gate remains the independent qualification command in
[README.md](../README.md#qualify).
