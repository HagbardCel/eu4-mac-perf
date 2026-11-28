# DSH native-goal infrastructure

A second, independent agentic migration path for EU4 OpenGL to Metal, built on
DeepSeek Harness's own `/goal` mechanism. It reuses the existing EU4
reconstruction skills, checkers, manifests and evidence standards; it does not
replace or drive the OpenCode runner.

Status: phases 0-7 implemented. Native multi-round continuation and
completion through a fresh checker pass are proven in a supervised Web session;
a live reviewer rejection/remediation loop is still outstanding. See
[PROGRESS.md](PROGRESS.md) for the per-phase record and
[docs/dsh-native-goal.md](../docs/dsh-native-goal.md) for the architecture.

## Profile

`eu4-web` is derived from the shipped `web` template and lives in its own
`DSH_HOME`, so it never mutates `~/.dsh`, another profile, or an existing
session. The tracked overlay is [cordis.patch.yml](profile/eu4-web/cordis.patch.yml);
`provision.sh` synchronizes it into the dedicated home.

Two deliberate deviations from the shipped web profile:

- `skill-filesystem` is re-enabled on the host plane with `customSkillDirs`
  pointing at this repository's `.opencode/skills`, so the reconstruction
  methodology is shared rather than duplicated.
- `eu4-goal` mounts the out-of-tree plugin in
  [eu4-goal-plugin/](eu4-goal-plugin/).

## Scripts

```sh
./dsh/scripts/provision.sh --init   # one time: create and populate the profile
./dsh/scripts/preflight.sh          # fail-closed checks on the composed profile
./dsh/scripts/smoke-boot.sh         # boot a session and prove the plugin mounted
./dsh/scripts/skill-catalog.sh      # prove the agent's catalog has the skill
./dsh/scripts/run.sh                # boot the profile on a free port
./dsh/scripts/run.sh --workspace <dir>  # root new sessions in a Git worktree
./dsh/scripts/smoke-goal.sh [sidecar]  # print the exact /goal objective
EU4_CAMPAIGN_STATE=<path> ./dsh/scripts/run-campaign.sh <sidecar>  # one-turn campaign (state required)
./dsh/scripts/run.sh --campaign <sidecar> --campaign-state <path>  # native multi-round campaign with an external safety state
./dsh/scripts/run.sh --campaign <sidecar> --campaign-state <path> \
  --campaign-mode controlled_capture                                # live-capture campaign (default: autonomous_reconstruction)
./dsh/scripts/m7-event3.sh preflight # event-3 operator lifecycle (see the runbook below)
./dsh/scripts/ghidra-probe.sh       # reproduce the shared-project lock failure
./dsh/scripts/ghidra-replica.sh --check|--create  # private Ghidra replica
```

The [M7 event-3 runbook](../analysis/m7/m7-operator-runbook.md#c-authentic-event-3-migration-milestone)
describes `m7-event3.sh` and its retained candidate, fresh sidecar and stop procedure.

The scripts set `DSH_HOME` themselves from `EU4_DSH_HOME` (default
`~/.local/share/eu4-dsh`) and **deliberately ignore an inherited `DSH_HOME`**, so
this profile can never reuse or mutate the interactive `~/.dsh` install.
`run.sh` also exports `EU4_DSH_INFRA_ROOT` as this trusted infrastructure
checkout, which is what the tools plugin uses for its Python core; `--workspace`
changes only the session workspace and skill root, not that infrastructure
root. Do not reuse `EU4_DSH_WORKSPACE` for this: the campaign bridge interprets
it as the declared candidate workspace. Seven tokens are opt-in:
`EU4_DSH_SANDBOX_MODE` and `EU4_DSH_WORKSPACE` are recorded by the bridge when
set, and `EU4_DSH_BOOT_PROOF` makes the plugin write its mount receipt.

`provision.sh` is idempotent. Only `--init` (or a missing profile directory)
passes `--from-default-profile`, because doing so later would replace the
profile and its local configuration. It also checks that both local plugin
links resolve to this checkout; a link from another checkout is relinked with
the supported DSH commands, and the script fails if that repair does not take.

### One interpreter, resolved before boot

`run.sh` and `preflight.sh` resolve the diagnostic core's Python once, to an
absolute path with NumPy, and export it as `EU4_DSH_PYTHON`; the profile passes
that value to the tools plugin. A virtualenv entry point such as
`.venv/bin/python3` keeps its path (the final symlink is not dereferenced), and
the exact selected interpreter is probed by importing its dependencies. An
explicitly configured `EU4_DSH_PYTHON` is authoritative and is never replaced
when it is unusable. Without one, the launcher prefers `.venv/bin/python3`,
then `python3.14`, then `python3`, and fails closed with the resolver's JSON
diagnosis when none has NumPy. The adapter no longer defaults to a bare
interpreter name, so a profile booted without the launcher reports an
actionable tool error instead of silently spawning a different installation.

```sh
./dsh/scripts/preflight.sh              # prints the checked interpreter
python3 -m automation.python_runtime resolve   # same check, any checkout
```

Every tool envelope also carries `runtime` (actual interpreter, configured
value, `mismatch`, NumPy) so a native/CLI discrepancy is visible where it
failed. The M7.0 canary's `incomplete_evidence: numpy is required` is covered
by an end-to-end Node-to-Python bridge test.

### Evidence discovery and test execution

Historical campaigns are read-only indexed across worktrees with
`EU4_EVIDENCE_ROOT` (OS-path-separated) and
`python3 -m automation.agent_tools eu4_session discover`; no filesystem-wide
search or copying is performed. Focused test runs use
`python3 -m automation.test_runner run --module <module>`; see
[AGENTS.md](../AGENTS.md) for the default workflow and
[docs/agent-tools.md](../docs/agent-tools.md) for the full tool surface.

## Offline reconstruction experiments

Campaign mode and ordinary reconstruction experiments are different modes. For
an offline experiment launched from one worktree:

```sh
cd /absolute/path/to/eu4-dsh-full-reconstruction
./dsh/scripts/run.sh --workspace "$PWD"
```

`--workspace` also applies
[offline-reconstruction.patch.yml](profile/offline-reconstruction.patch.yml);
no extra `--patch` is needed for the standard workflow.

`--workspace` resolves the path to its canonical worktree root, registers it as
the default workspace for newly created Web sessions, and fails instead of
falling back to another workspace. It also derives `EU4_DSH_SKILL_ROOT` from that
worktree when the variable is unset and refuses a skill root from another
checkout. The overlay disables only the campaign `eu4-goal` plugin; native
`/goal`, `goal-round-driver`, the terminal/filesystem/search tools, the configured
DeepSeek model and `opengl-metal-reconstruction` remain mounted. `--campaign` is
unchanged and still installs the campaign binding.

After the URL is printed, create a **new** session (do not continue an older
smoke-test session) and confirm the session's working directory is the worktree
printed by the launcher. The workspace registry's default is already that path,
so the new-session flow selects it without an operator pick.

### Bounded native reconstruction

The bounded native mode is opt-in while the R4 deployment is under review.
From a clean trusted checkout, provision the profile links, supply the
independent qualification deployment with its protected `qualified_ref`,
and start with an unused state path:

```sh
./dsh/scripts/run.sh --workspace <linked-worktree> --campaign-state <protected-state>
```

Use `--minutes <n>` to shorten the 120-minute window. The deadline starts when
the launcher sets the existing guard state immediately before boot. Open a
fresh Web session and start a native `/goal` for the workstream. The same
running host retains the deadline when the browser reconnects. Expiry cancels
the admitted agent and closes both tool and turn admission. A restart with an
existing state path is refused pending worker and Git recovery. After confirming
shutdown, use the existing `campaign_guard deactivate --state <protected-state>`
operation to release the host marker. Checkpoints
capture renderer source, tests and canonical renderer knowledge. The dedicated
mode uses confined foreground tools and the trusted R3 qualifier.

The checkout, its Git metadata, the deployed policy, result root and evidence
must be outside the workspace and DSH's writable temporary roots. A checkout
under `/tmp` is useful for tests but cannot serve as the trusted deployment.
Keep the governed entry point for recovery and review until the native
acceptance gate has passed.

## Provider and credentials

The profile uses native DSH authentication through
`apiKeyEnv: OPENCODE_GO_API_KEY`. Supply a dedicated revocable provider key
in the launch environment, without putting it in a command argument, `.env`,
or the Web credential editor. For OpenCode Go, keep Extra Usage disabled if
the session should stop at the included allowance.

Provisioning leaves credential files alone. Existing stored credentials take
precedence over the launch environment and remain readable to same-user tools.
Before autonomous use, remove the active key from both the interactive and
EU4 DSH stores through native DSH or revoke the copied key and use a fresh
environment-only credential. Store the R2b signing key offline during native
sessions. R3 qualification does not use it.

The pinned subprocess provider scrubs inherited provider variables for ordinary
child invocations. An unconfined same-user process on macOS can inspect the
launch environment. The fenced shell refused the same process-inspection
probe. The approved exception covers deliberate same-user extraction of the
dedicated provider key only. Repository signing keys and protected science
assets stay outside that exception.

Override the model without editing tracked config:

```sh
EU4_DSH_PROVIDER=opencode-go EU4_DSH_MODEL=deepseek-v4.1-flash ./dsh/scripts/run.sh
```

## Pinned runtime

[runtime.json](runtime.json) records the verified DSH release, Node and pnpm
versions, the package digests of every required plugin, and the shared skill
path. No absolute machine paths are tracked; `preflight.sh` resolves them and
prints what it used.
