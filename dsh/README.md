# Native DSH integration

DSH owns the model, `/goal`, continuation, sessions and the standard tools. This
directory adds only the bounded session, the scientific tools and the Git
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
template and links `@eu4/dsh` from this checkout. The launcher installs the
tracked profile overlay before each launch, so provisioning does not need to
copy it.
It never touches the user's normal profile and installs no Python dependency,
model credential or DSH upgrade.

## Provider credentials

DSH separates credential references from secrets. The tracked profile names the
provider and model and references `OPENCODE_GO_API_KEY`; the value is resolved
by DSH's credential seam from the dedicated home's `.credentials.yaml` (mode
600) or the launch environment. The secret is never tracked. The dedicated home
normally carries the same references as the normal DSH home; export
`OPENCODE_GO_API_KEY` before `dsh/run.py` if it is absent.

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

`--headless "<task>"` remains an optional alternative: the launcher boots the
shipped `headless` profile with the tracked common
`dsh/profile/cordis.patch.yml` policy (only the plugin path is substituted) and
the same admission, locks, binding, deadline, plugin and checkpoint path; it
changes to the candidate workspace and passes the task as the first user
message. The agent creates a goal through the native goal tool. Headless
execution does not replace the canonical interactive route or retained native
history. The provider credential must be present in the launch environment, as
for the web profile.

The launcher refuses to start unless:

- the candidate is a clean, registered linked worktree on a named branch;
- the validator is a distinct, clean checkout at exactly the approved commit;
- the candidate and the integration checkout do not overlap; the candidate,
  validator, evidence root, dedicated DSH home, trusted interpreter and shared
  Git metadata are not inside writable temporary storage;
- trusted components are not inside the candidate, and the candidate is not
  inside the integration checkout or validator;
- the web profile is provisioned from the tracked patch and `@eu4/dsh`
  resolves to this checkout, or the headless overlay binds this checkout's
  plugin and the shipped headless services;
- the composed profile enables the native goal, goal driver, sandbox and EU4
  rows, disables scheduling, terminals and extra workspace roots, and selects
  the confined `workspace-write`/`never` permission preset;
- the bound Python interpreter imports NumPy, and the qualifier's `PATH`,
  `HOME` and `TMPDIR` are not candidate-controlled;
- all trusted paths, the dedicated profile and the actual lock destinations are
  validated before any file is created.

The launcher imports `tools.evidence.root()` directly, rewrites the profile
overlay from the tracked file, and binds one JSON session object
(`EU4_DSH_BINDINGS`) containing the interpreter, integration root, validator,
evidence root, trusted qualifier environment and native session identity. It
holds nonblocking locks on the dedicated home and the candidate's Git worktree
metadata before final admission and profile composition, for the process
lifetime across `exec`; a second launcher for the same active candidate fails
without modifying anything. The qualifier's `TMPDIR` is a protected directory
under the dedicated home, and the `qualification/` report directory is rejected
if it is a symbolic link. Provider selection and
credentials remain native DSH responsibilities; `EU4_DSH_PROVIDER` and
`EU4_DSH_MODEL` override the default `opencode-go/deepseek-v4.1-flash`.

Start a fresh session in the selected workspace and submit a native `/goal`.
Model rounds are DSH rounds; nothing in this directory drives continuation.

## Normal operating mode

Continuous autonomous migration is the intended normal development model. The
canonical route is one interactive native DSH goal per authorized session with
retained native history. The operator supplies the bounded envelope and submits
the standing goal once in a fresh browser session; DSH owns goal state,
continuation and history. Retries, reconnects, submissions or new goals never
renew the deadline. Adopting repository policy does not change running bindings
or activate permissions in an existing session.

Start the launcher for the candidate workspace with the desired `--minutes` and
live bindings, open the URL reported by DSH, start a fresh session in the
configured candidate workspace and submit once:

```text
/goal Drive the autonomous native Metal migration of authentic EU4 defined in AGENTS.md within the authorized session envelope. Resume from the current repository state. Continue autonomously until the envelope is exhausted, a genuine blocker prevents further meaningful authorized progress, or the mission is achieved.
```

The operator sets the envelope; the agent chooses investigations and continues
across individual successes, failed experiments, guards, reconstructions,
rendering milestones, tooling fixes and consolidations. Only envelope
exhaustion, operator cancellation, a genuine mission-wide blocker or actual
mission completion ends work normally. Report unexpected server exit,
checkpoint failure, round-limit exhaustion and lost continuation as operational
interruptions distinct from scientific results.

### Canonical live-enabled session

```sh
python3.14 dsh/run.py \
    --workspace <linked-candidate-worktree> \
    --validator <clean-trusted-validator-checkout> \
    --validator-commit <approved-full-sha> \
    --minutes 60 \
    --live-exe "<pinned-eu4-executable>" \
    --live-placement-lib <approved-placement.dylib> \
    --live-isolate-lib <approved-isolation.dylib> \
    --live-window-probe <approved-window-probe> \
    --live-capture-lib <pinned-original-gl-observer.dylib> \
    --live-display-procedure <pinned-display-procedure-checkout> \
    --live-candidate-gl .build/x86_64/libeu4-gl-live.dylib \
    --live-candidate-metal .build/x86_64/libeu4-metal-live.dylib \
    --live-timeout 60
```

Open the URL DSH reports in the browser; do not infer the port or repeat
authenticated URLs. The bound launch configuration supplies the candidate
worktree, validator, authorized duration, deadline, live bindings, persistent
ceiling, evidence root, dedicated home and session-history location.

`--live-exe` also requires `--live-placement-lib`, `--live-isolate-lib` and
`--live-window-probe`. Rendering acquisition additionally requires
`--live-capture-lib`, `--live-display-procedure` and a 15–120 second
`--live-timeout`. Both candidate outputs are admitted at launch and may be
rebuilt during the session; `--live-candidate-metal` must not be combined with
`--live-capture-mode metal-live`.

These are technical session-provisioning requirements, not individual experiment
approvals. Routine live executions and candidate iterations are authorized within
the session envelope ([AGENTS.md](../AGENTS.md#12-agent-integration-and-autonomy)).

## Native continuation

The permanent migration task is not complete merely because one scientific
result, function or rendering checkpoint has been established. The adopted
operating model reuses one interactive native goal and retained history across
individual successes and failed experiments. Automatic reuse of useful changed
work after a settled checkpoint under the same goal is the required behavior;
its demonstration is [implementation plan 5](../docs/assessment/implementation/05-native-continuation.md).
Only envelope exhaustion, operator cancellation, a genuine mission-wide blocker
or actual mission completion ends work normally. Operational interruptions are
reported separately. Sustained uninterrupted continuation across many
capabilities has not yet been demonstrated and is not claimed.

## Scientific tools

| Tool | Implementation | Execution root |
| --- | --- | --- |
| `eu4_research` | `tools.research` | trusted integration checkout |
| `eu4_emulate` | `tools.emulate` | trusted integration checkout |
| `eu4_replay` | `tools.replay` | candidate worktree |
| `eu4_compare` | `tools.compare` | trusted integration checkout |
| `eu4_translate` | `tools.shader_translate` | candidate worktree |
| `eu4_inspect` | `tools.workload_view`, `tools.evidence` | trusted integration checkout |
| `eu4_capture` | `tools.capture acquire` | trusted integration checkout |
| `eu4_live_compare` | `validation.function_compare` | trusted integration checkout |
| `eu4_qualify` | `validation.qualify` | approved validator checkout |

The bounded session guard admits only foreground scientific and development
tools, including `eu4_capture`, `eu4_trace` and `eu4_live_compare`; background
jobs and unconfined
tools are refused. Each tool maps model arguments to an argument array and
spawns the Python module through DSH's subprocess service; there is no Python
tool dispatcher.
Every model-supplied path is interpreted relative to the bound candidate
workspace. Admission refuses absolute paths, escaping paths and symlink targets
outside the workspace. An absent output is checked through its nearest existing
ancestor. The subprocess sandbox continues to govern execution. `.build/` is the normal
scratch location for development output. Only completed JSON objects are
accepted: exit 0 or 1 returns the scientific result, a signalled process is an
interruption, and malformed, truncated, scalar/array or unexpectedly exited
output is an execution failure.

`eu4_emulate` runs one bounded emulated-original function experiment through the
pinned Ghidra project. It requires `GHIDRA_INSTALL` and `JAVA_HOME` in the bound
environment; the request describes the instruction window, initial registers
and explicit memory regions with access modes, and the result is
emulated-original evidence.

`eu4_inspect` summarizes a workload, operation, resource or program from declared
metadata without reading payloads; with no input it enumerates admitted evidence.
Reference inputs may name the agent-readable diagnostic class as
`evidence:<path>` under `$EU4_EVIDENCE_ROOT/research/`. The agent may inspect
protected original observations, expected images, inputs and reference values
diagnostically through ordinary read-only access, preserving independently
sourced immutable evidence and write protection. Protected references are not
supplied to candidate execution, and inspection does not authorize selecting
behavior by case identity or substituting expected values. Extending
tool-mediated access requires a demonstrated diagnostic need; `evidence:` remains
relative to `research/`.

`eu4_replay` accepts an ordered `<operation>:<target>` observation schedule.
`eu4_compare` forwards the supplied arguments to the one exact comparator, which
decides whether they select image or manifest comparison. `eu4_translate`
translates the used programs of a retained workload into derived Metal artifacts.
`eu4_replay` executes the candidate checkout and its development hosts. It is
not independent qualification, which runs from the approved validator checkout
with its own compilation and observation.

`eu4_qualify` takes only an optional `--case`. It submits the last settled
checkpoint, never the uncommitted state of the current round: the candidate
worktree must be clean and HEAD must equal the last successful end-of-round
commit, otherwise the tool returns a precise diagnostic. The candidate,
validator, commit identities and fresh trusted output directory are bound by
the launcher; the result includes the retained `qualification.json` location.
Its fixed module root and bound environment are not a general privileged
command interface; if the deployment cannot establish that separation, run
qualification manually instead.

`eu4_live_compare` compares two retained acquisitions under the trusted
correspondence and effect contract: original against reconstructed GL, original
against exclusive Metal, or reconstructed GL against exclusive Metal. Both
operands must be retained acquisitions named as `evidence:<directory>` under the
research destination; a candidate-workspace document is a development diagnostic
and is refused. A reconstructed reference is admitted only against the Metal
candidate, and the same acquisition is never a scientific pass. It runs from the
trusted checkout, so the candidate supplies observations but never the
comparison. The result is `exact`, `divergent`, `incomparable`, `incomplete` or
`unsupported`, and only `exact` from an admitted correspondence is a scientific
pass.

`eu4_trace` takes the execution configuration explicitly: `mode: 'gl'` observes
the authentic original entry, `mode: 'gl-live'` observes the declared
`replacement` inside the operator-bound reconstructed library from
`--live-candidate-gl`, and `mode: 'metal-live'` observes the declared
`replacement` inside the operator-bound exclusive-Metal output from
`--live-candidate-metal`. Each observation becomes a retained acquisition under
the research destination, holding the admitted executable, the candidate
snapshot and its provenance, the process lifecycle and the display/settings
restoration; there is no model-chosen output directory, and the result returns
the retained `acquisition` reference the comparison consumes. Memory selectors
accept `name@exit=register:offset:size` for a region that only exists after the
call (the returned object read from `rax`). The tool refuses a candidate whose
snapshot digest changed, an observation outside the admitted module, a dispatch
that does not reach the observed replacement, and any acquisition that did not
settle and restore cleanly.

The Metal mode additionally derives and retains the `eu4-metal-live/v1`
configuration from the admitted snapshot, the pinned executable and an
acquisition-confined report path, and re-admits the native report's identity,
milestone order, active context and initialization witness. It is admitted only
for the verified replacement and entry named in the request; it is not a
general Metal wrapper observer: trusted M observation is refused unless the
request names `_GfxCreateDepthStencilState`, RVA `0x15e9d61` and
`eu4_metal_live_create_depth_stencil_state`. A clean `metal-live` acquisition
establishes reconstructed CPU-side behavior in an exclusive-Metal execution, not
Metal rendering output or GPU application of the state.

Rendering acquisition is configured when the session is launched, not authorized
per acquisition. The operator adds `--live-capture-lib`,
`--live-display-procedure`, and optionally `--live-capture-mode` (`gl` default,
or `metal-live` when binding a fixed `libeu4-metal-live.dylib`) to the existing
live bindings. Provisioning is part of ordinary session setup unless the operator
deliberately requests an offline-only session; it is a launcher configuration,
not a per-acquisition permission. `--live-capture-lib` is always the immutable original observer
for `gl`; the legacy fixed Metal mode pairs it with the one approved Metal
library. A G function experiment additionally binds
`--live-candidate-gl .build/x86_64/libeu4-gl-live.dylib` (candidate-relative and
strictly inside `.build`, with the live identities required); it requires the
same launch envelope as rendering capture (`--live-capture-lib`,
`--live-display-procedure` and a 15–120 second limit) and does not change the
original observer binding. A `gl` trace never inherits a rendering candidate
binding. The procedure takes a separate clean checkout at
`23e8b99c79231fe5b9de7844d152edcbfd51bc9a`. The trusted integration checkout
needs the normal arm64 GL host for GL capture admission. The operator approves
the executable, observer, window probe and display libraries by digest.
`--live-timeout` bounds one launch to 15–120 seconds and the DSH session
deadline can shorten it.

One session may instead authorize an evolving candidate Metal output:

```sh
--live-capture-lib <pinned original GL observer> \
--live-candidate-metal .build/x86_64/libeu4-metal-live.dylib
```

The option resolves the path relative to the candidate worktree and requires it
to stay strictly inside `.build`; it may not exist before the first build. The
binding authorizes both `gl` (always the pinned observer) and `metal-live`
(only the authorized output), and cannot be combined with the fixed Metal mode.
The operator authorizes the output path once; each acquisition admits different
bytes. The pinned original observer and immutable original artifacts remain
distinct from evolving candidate artifacts.

Prepare the request with `tools.capture prepare` (adding `--metal` for
`metal-live`) and the operator-bound executable and capture library. Call
`eu4_capture` with that directory's workspace-relative path. For a candidate
Metal acquisition the worker verifies the authorized path, copies the bytes to
a fresh `research/dsh-metal-*/artifacts/` snapshot, rejects a digest that no
longer matches the submitted request, and launches the snapshot rather than the
mutable build output. It retains `submitted-request.json`, the effective
`metal-live/request.json`, and a compact `artifact-admission.json` linking the
submitted and effective request digests to the snapshot. The existing config,
report, launch receipt and cold verifier therefore bind the effective request;
replacing the build output with a later candidate does not invalidate an
earlier retained acquisition. The artifact-admission record also retains the
candidate workspace, HEAD and dirty state as **unverified source context**;
these fields do not prove that the artifact was compiled from that source.
Only system and framework Mach-O dependencies are admitted for the executing
x86-64 slice; candidate-relative dependencies and paths escaping the
system/framework domain are refused. Cold verification requires both provenance
records for snapshot-based acquisitions and checks the submitted/effective
request digests, the unchanged library and prepared-association digests, the
retained snapshot and the admission record; genuine historical fixed-library
acquisitions that predate the record remain valid. `gl` acquisitions keep the
existing layout and the pinned original observer.

For a checkpoint acquisition with prepared programs, the worker first admits
the association root (under the candidate workspace or retained `research/`)
and its observation report. One validated traversal reads each required file
once, checks every relative path before use, and retains each shared MSL file
once (shared references may still be read repeatedly); when the association is
candidate-mutable it retains the validated
association, program documents and MSL files under
`artifacts/prepared-programs/`, preserving their relative paths and document
digests. A closure already under retained `research/` is reused. The effective
request names the retained closure and the existing verifier checks it.

The worker acquires the host-wide lease, checks the established BetterDisplay,
and invokes the existing direct owner. It refuses an unqualified display
without configuring it. It returns the retained acquisition path and
verification disposition, including `evidence_class` (`original` or
`candidate`); a candidate acquisition is never qualified or staged as original
evidence. Each call obtains the lease within the same authorized session.
Cancellation is shared with the process owner. Cleanup receipts distinguish
refused launches, confirmed reaping and unestablished termination, and record
each settings path's disposition.

## Deadline, cancellation, checkpoints

The deadline is `launch + minutes`; it is absolute and monotonic and is never
refreshed by a round, retry, reconnect or tool call. The first eligible session
in the bound workspace owns the window. At expiry or after an operator
cancellation the integration closes admission, disarms native continuation,
cancels the active round, aborts registered workers (including the current
round's scientific invocations) and waits for observable process-group
termination through one memoized settlement per round. Controlled
Git commands all use the same hook, fsmonitor and signing overrides; the
checkpoint's Git invocation is bounded. The stop
marker under the dedicated home records admission closure only; it is not a
shutdown receipt. The services used by the bounded session (subprocess, sandbox,
sandbox policy and jobs) are required at plugin activation.

A changed round is committed once as an ordinary candidate commit before the
next round is admitted; unchanged rounds create no commit. The positive
allowlist is `renderer/`, `tests/`, `docs/knowledge/`, `CMakeLists.txt`,
`requirements.txt` and the candidate shader translator
`tools/shader_translate.py`; everything else is refused. The adopted authority
rules permit candidate scientific development, including diagnostic tooling and
comparison changes, but extending this checkpoint allowlist together with the
execution roles is the separate integration change in assessment plan 3. No
documentation change widens checkpoint eligibility in a running session. The
checkpoint also refuses an unexpected branch-history change, active Git
operations, unmerged entries, dangling or staged symlinks, gitlinks and a dirty
post-commit worktree. Git runs with a 15-second timeout and with hooks, fsmonitor
and GPG signing disabled; failure preserves every file and closes continuation.
This is the only automatic Git mutation path.

The agent accounts for maintained source changes and reconciles the census;
DSH preserves checkpoints without adding a census hook or rejecting a recovery
checkpoint on an uncertain count.

Recovery is ordinary Git and DSH inspection:

```sh
git -C <workspace> status
git -C <workspace> log --oneline -10
git -C <workspace> diff
```

Inspect prior workers and retained changes, then start a fresh bounded session.
Reconnecting to an existing session is not a new authorisation window.

## Honest limits

- Live original and candidate acquisitions run only within an
  operator-authorized bounded session. Within that session, routine live
  execution is pre-authorized by the standing mission
  ([AGENTS.md](../AGENTS.md#12-agent-integration-and-autonomy)); the candidate
  snapshot and retained closure give a reproducible per-run identity and
  cooperative containment, and do not prove that the artifact was built from a
  recorded commit. Profiling, agent delegation and automatic promotion remain
  outside this integration.
- Workers deliberately detached beyond DSH's process-group observation, or
  killed by an unconditional `SIGKILL`, are outside the cancellation guarantee.
- `workspace-write` restricts writes; it is not a filesystem-read boundary.
  It is practical containment for cooperative scientific development, not
  protection against arbitrary malicious code.
- This directory does not commit or provision the secret; DSH resolves it from the dedicated home or the launch environment.

## Verification

Choose verification proportionate to the change, following
[proportionate verification](../docs/assessment/component-audit-and-consolidation.md#proportionate-verification).
Run focused positive and negative checks for affected paths; broaden checks
across affected backends, ordering and lifetime for shared execution or resource
semantics; and exercise operational safeguards when they change. Documentation
changes verify accuracy, consistency, links, source references and diff scope.
Routine exploration and documentation do not require the complete build matrix
and regression corpus by default. Full independent qualification belongs at
meaningful milestones or acceptance claims, using the command in
[README.md](../README.md#qualify).

The focused development suites remain available:

```sh
python3.14 -m unittest discover -s tests -v
node --test dsh/plugin/tests/
```
