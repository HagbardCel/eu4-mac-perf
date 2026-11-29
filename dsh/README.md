# DSH native-goal infrastructure

Use [bounded native reconstruction](#bounded-native-reconstruction) for
general-purpose autonomous OpenGL and Metal work. DeepSeek Harness owns
`/goal` and continuation. The repository owns Git checkpointing, evidence and
independent qualification. Governed campaign consumers retain the commands
documented below. [Campaign history](PROGRESS.md)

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
./dsh/scripts/run.sh --workspace <dir>  # bounded offline reconstruction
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

## Offline reconstruction

### Bounded native reconstruction

From a clean trusted checkout, provision the profile and configure the
[independent qualification deployment](../docs/agent-tools.md#eu4_replay),
including its protected `qualified_ref`. Start an offline window from the
trusted checkout:

```sh
./dsh/scripts/run.sh --workspace <linked-worktree>
```

The default is 120 minutes. Use `--minutes <n>` for a shorter window. The
launcher creates a fresh guard state under `$EU4_DSH_HOME/native-windows/` and
prints its path. `--campaign-state <unused-protected-path>` is an optional
override. The launcher selects the worktree in the Web workspace registry after
acquiring ownership. Open the printed URL, create a new session in that
worktree, and start a native `/goal`.

Select faithful OpenGL, faithful Metal, or Metal optimization in the goal text.
Use the matching trusted deployment and its qualified ref. Faithful OpenGL uses
applicable original observations, while faithful Metal may use independently
qualified OpenGL within the same observation scope. For optimization, compare
against the corresponding qualified Metal revision and measure the same
workload. The launcher verifies that the configured baseline is an ancestor
of candidate HEAD. Qualification still uses the protected policy and the
evidence applicable to its cases. A workstream name alone establishes no
qualification or performance scope.

Use native case inspection, differential inspection and replay verification
for read-only diagnostics. Run replay execution, case building and diagnostics
that write artifacts through the existing `automation.agent_tools` CLI in the
confined foreground shell. The trusted native `eu4_replay qualify` operates on
a completed checkpoint. Checkpoints admit scientific source, tests, build
configuration, curated text fixtures and reconstruction knowledge. Keep raw
evidence, generated output and credentials in their existing local locations.
Protected qualification and runtime infrastructure require operator changes.

### Stop and continue

Use Web Cancel during a round or `/goal pause` between rounds. Reconnect
does not renew the deadline. Expiry stops ordinary supported workers and
closes admission. A checkpoint already in progress may finish. After the host
and its workers stop, use the state path printed at launch to release the
host-wide marker:

```sh
python3.14 -m automation.campaign_guard deactivate --state <printed-state-path>
```

Keep the launcher output for the starting revision and qualified-ref name.
Inspect the retained candidate with `git -C <linked-worktree> status --short`,
`git -C <linked-worktree> rev-parse HEAD` and
`git -C <linked-worktree> log --first-parent <starting-revision>..HEAD`.
Read the latest qualified revision with
`git rev-parse <printed-qualified-ref>` from the trusted checkout. A checkpoint
error in the DSH host log or pending tracked or untracked edits after shutdown
requires inspection before relaunch. Keep unqualified checkpoints and preserve
pending edits. Check the last goal output and canonical investigation notes
for outstanding scientific and evidence blockers.

After inspection, run the same workspace command again on the retained branch
and create a new Web session. The launcher selects a fresh state path. After
an exceptional restart, first settle outstanding workers and inspect the
worktree. An existing explicit state file cannot be used to renew its window.
Deactivate any older governed campaign before opening a native window.

Use a trusted checkout, Git metadata, policy, output and evidence outside
candidate and DSH-writable temporary paths. Maintained live launch entry
points refuse live EU4 during the offline window. DSH confines workspace
writes and does not mediate direct execution of installed binaries. The launch
and GPU leases coordinate cooperating processes. Deliberately detached,
unobservable descendants are outside the macOS containment guarantee.

## Provider and credentials

Use native DSH authentication. Sign in through the Web profile or supply
`OPENCODE_GO_API_KEY` in the launch environment. A dedicated revocable key is
recommended. Provider permissions and spending settings are operator choices.
Provisioning leaves stored credentials alone, and DSH scrubs inherited provider
variables from ordinary children. Independent revision qualification publishes
keyless results to protected storage. Historical receipt verification uses
retained public keys and [pinned verifiers](../docs/evidence-retention.md#r2b-opengl-authority).

Override the model without editing tracked config:

```sh
EU4_DSH_PROVIDER=opencode-go EU4_DSH_MODEL=deepseek-v4.1-flash \
  ./dsh/scripts/run.sh --workspace <linked-worktree>
```

## Pinned runtime

[runtime.json](runtime.json) records the verified DSH release, Node and pnpm
versions, the package digests of every required plugin, and the shared skill
path. No absolute machine paths are tracked; `preflight.sh` resolves them and
prints what it used.
