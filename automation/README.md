# Scientific operations

Use the [native DSH launcher](../dsh/README.md) for autonomous offline research
and the [Python tool interfaces](../docs/agent-tools.md) for direct calls.
Operator-controlled capture remains separately authorized.
[Historical workflows](../docs/dsh-native-goal.md)

## Live graphics operation capture and replay

Two bounded commands connect an authentic original-EU4 observation to the
existing Metal shadow worker. There is no new agent framework, no MCP server,
and no second Metal execution engine.

```sh
# L1: one bounded live capture (opens the original game briefly)
python3 -m automation.live_gfx capture \
  --target _GfxSetViewPort --max-events 16 --duration 5 --timeout 120 \
  --output .local/gfx-captures/viewport-01

# L2: offline replay through the existing worker; no EU4 launch
python3 -m automation.live_gfx replay \
  --capture .local/gfx-captures/viewport-01 \
  --output .local/gfx-diffs/viewport-01
```

`capture` verifies the pinned executable SHA and refuses an existing output directory or another running EU4,
records at most `--max-events` completed observations, keeps observing for
`--duration` seconds after the first matching invocation, and terminates only
the process it launched. `--timeout` is the total launch and capture deadline.

### L3.2a draw probe

`_GfxDraw` and `_GfxSetPrimitiveType` are registered passive targets. The draw
probe stops on the first qualifying Decision 0003 invocation rather than on a
duration or event quota:

```sh
python3 -m automation.live_gfx capture \
  --target _GfxDraw --target _GfxSetPrimitiveType \
  --until-target-draw --caller-rva 0xedfcd1 --timeout 120 \
  --output .local/gfx-captures/simple-draw-probe

python3 -m automation.live_gfx packet \
  --capture .local/gfx-captures/simple-draw-probe \
  --output .local/gfx-packets/simple-draw-probe
```

The qualifying predicate is the caller return RVA, a complete 0x171-byte
master read, a non-null shader at `master+0x70`, GL mode 5 at `master+8`, and
an effective count of at least 3 (`esi` when positive, otherwise the signed
dword at `master+0x64`). The packet applies the same rule, so a positive
incoming count overrides the master word. Non-qualifying draws are recorded or
aggregated, not silently promoted.

The first qualifying invocation wins a one-shot selection claim. Later
qualifying invocations still execute and increment the `draw_qualified`
diagnostic count, but they are neither selected nor retained.

`--until-target-draw` selects `retention=state`: the observer still runs every
selected callback, but only retained records consume the 1,024-record array.
Caller-matching non-qualifying draws are retained (64-draw cap), the selected
qualifying draw is always retained, the first eight other draws are retained as
diagnostics, and the remaining draws update summary aggregates only. Resource
and primitive observations can be folded into bounded state by later targets
without exhausting the historical record budget.

Capture statuses are distinct:

| Status | Meaning |
| --- | --- |
| `complete` | sealed, integrity ok, qualifying draw retained |
| `draw_not_qualified` | sealed and valid, but no qualifying draw |
| `budget_exhausted` | a retention/payload bound prevented completion; never `packet_ready` |
| `unavailable` | unsealed, integrity failure, or reader failure |

The packet carries the capture's session, PID, executable SHA and image base.
L3.2a is expected to be `incomplete`: shader identity/sources, vertex contents
and layout, texture and sampler, constants, render state and scissor are
reported missing rather than invented. `packet_ready` is true only when every
required input is established.

### Historical L3.2b draw input

Recover the completion coordinator and the manual snapshot and review adapter
at the [L3.2b pin](https://github.com/HagbardCel/eu4-mac-perf/tree/b633b9ad).
Retained checker and evidence identities are indexed in
[evidence retention](../docs/evidence-retention.md#protected-collections-and-recovery-status).
Current capture and verification still distinguish validated, provisional,
missing and invalid fields. A provisional field cannot establish packet
readiness. The maintained `gfx_evidence_policy` and `gfx_packet_validation`
modules bind inputs to the actual observation, and the independent packet
validator recomputes readiness from verified evidence. It does not promote a
packet to qualified renderer behavior.

### Host-wide lease, bounded authorization and live GPU probes

A host-wide
`flock` lease (`automation/launch_lease.py`) coordinates every cooperating
launcher of the same installed executable, including different worktrees and
output directories. The game inherits the lease descriptor, so the lock survives
a launcher crash until the game exits. Existing launchers acquire it immediately
before `Popen`; manually started games are detected with libproc.

Run a bounded probe directly:

```sh
python3 -m automation.live_gfx probe --backend metal --checkpoint after-draw \
  --caller-rva 0xedfcd1 --occurrence 1 \
  --output .local/gfx-experiments/simple-01/after-draw-01

python3 -m automation.live_gfx inspect \
  --run .local/gfx-experiments/simple-01/after-draw-01
```

`probe` supports `after-clear`, `after-draw` and `before-present` through one
checkpoint implementation. It writes raw BGRA, a PNG preview and a JSON record
with separate `draw_reached`, `draw_encoded`, `gpu_completed`,
`pixels_captured`, `presented` and `reference_matched` levels. See
[docs/live-gfx-experiments.md](../docs/live-gfx-experiments.md).

### Launch provenance

The historical workflow ledger is retired; recover it at the L3.2b pin. The
live launchers retain provenance for operator-directed runs. Use a fresh output
directory and preserve the session, executable, observation and outcome
identities together.

### Capture artifact

The unchanged `gfx-startup/v0` session provides the initialization context.
The sidecar adds:

- `operations.jsonl`: one paired record per completed call with `call_id`
  (invocation order), `completion_seq` (commit order), symbol/RVA, thread,
  caller RVA, overlap flag, `fields_ok`, and raw input/output bytes.
- `operations-summary.json`: targets, limits, sealed state, `integrity_ok`,
  `records_copied`, counters, and coverage (`events`, `overlaps`).

`integrity_ok` is structural validity, not behavioral coverage. A one-event
capture can be valid; coverage is reported separately. If the session cannot
seal, `operations.jsonl` is empty, `operations.partial.jsonl` carries the
mutable records for diagnosis, and the summary is incomplete; partial records
are never completed evidence.

The first authenticated pilot is tracked at
[`analysis/gfx-ops/v0/`](../analysis/gfx-ops/v0/note.md).

### Replay verdicts

| Verdict | Meaning | Exit |
| --- | --- | --- |
| `pass` | every declared field matched for the captured invocations | 0 |
| `mismatch` | a successfully executed, qualified comparison differed | 1 |
| `incomplete` | the capture cannot establish expected behavior | 2 |
| `unsupported` | adapter/worker lacks the operation, ordering is unprovable, or qualification declined | 3 |
| `unavailable` | worker or environment failed; do not change Metal blindly | 4 |

The viewport adapter's scope is `function_cpu_state`: the six CPU-visible
viewport words after the original call. A pass does not establish GPU state,
pixels, or complete engine-path equivalence. Adapters decide qualification from
their own prerequisites; there is no function-name dependency graph. A worker
failure, missing state, or protocol error is `unavailable`, never `mismatch`.

## Metal API corpus

The contracts live in [analysis/metal-api/](../analysis/metal-api/README.md). `index.md` is the lookup table. Search it with `rg`, for example `rg -n -i 'setScissorRect|glScissor' analysis/metal-api`. The skill [`.opencode/skills/opengl-metal-reconstruction/SKILL.md`](../.opencode/skills/opengl-metal-reconstruction/SKILL.md) tells the agent to read that index and the named contract.
