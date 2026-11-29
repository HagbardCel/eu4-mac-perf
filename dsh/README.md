# Native DSH reconstruction

DSH owns model interaction, `/goal` and continuation. The EU4 integration
binds one linked worktree, establishes a fixed deadline and checkpoints changed
rounds. Python owns scientific tools and independent qualification. The
permanent ownership boundary is in [the architecture](../docs/architecture.md#41-harness-ownership).

## Bounded native reconstruction

From a clean trusted checkout, deploy the [operator qualification policy](../docs/agent-tools.md#eu4_qualify).
Install DSH 0.2.2-rc.5 and provision the dedicated Web profile.

```sh
./dsh/scripts/provision.sh
./dsh/scripts/run.sh --workspace <linked-worktree>
./dsh/scripts/run.sh --workspace <linked-worktree> --minutes 30
```

The default and maximum are 120 minutes. The launcher selects the worktree
in the Web workspace registry, checks ancestry against the qualified ref and
loads the worktree's reconstruction skill. Start a fresh session in the selected
worktree and submit a native `/goal`. Use `EU4_DSH_HOME` to select the dedicated
home, which defaults to `~/.local/share/eu4-dsh`. Run native DSH authentication
there. `EU4_DSH_PROVIDER` and `EU4_DSH_MODEL` override the default
`opencode-go/deepseek-v4.1-flash`. Set `EU4_DSH_PYTHON` to override the resolved
Python with NumPy. Set `EU4_EVIDENCE_ROOT` to the retained evidence roots.

The launcher checks the effective profile, native goal services and expected
plugin bindings. It registers the workspace and holds the host lock for that
DSH process. The validator checkout, policy, Git metadata and protected
evidence must be outside the candidate and the sandbox's writable temporary
directories.

## Checkpoints and stopping

Ordinary shell and scientific workers settle before the end-of-round
checkpoint. Unchanged rounds leave HEAD unchanged. A checkpoint failure closes
continuation and leaves the worktree available for review. Eligible changes
include scientific source, tests, build configuration and curated knowledge.
Resolve unexpected files explicitly before restarting. Use `eu4_qualify` on
the clean immutable checkpoint in a subsequent round.

Use Web Cancel during a round or `/goal pause` to stop the autonomous window.
Reconnect preserves the original deadline. Expiry closes admission and stops
observable workers. Processes deliberately detached beyond the host's
observation boundary fall outside that guarantee.

After exiting the DSH host, inspect the worktree and confirm all workers have
stopped. The launcher prints the recovery marker path. Its `session` field
names the cancellation file, if one was created. Remove those two files
after inspection. Preserve candidate edits and commits. Run the same workspace
command to start a fresh window from the retained branch.

Native autonomous sessions currently use retained evidence. The maintained
operator live entry points refuse launches while the offline window owns the
host. Native startup also refuses while a live executable lease is held. Close
manually started EU4 and stop any unleased live workload before starting DSH.
Future live tooling can use the same Python definitions, native
registration, cancellation and Git lifecycle. [Operator capture](../automation/README.md)
