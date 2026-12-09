# Autonomous reconstruction handover (A0 → A5)

**Status:** Handover plan prepared by A0. It authorizes no implementation, live
session, budget increase or validator revision. Each package needs its own
bounded work order and the approvals required by [AGENTS.md](../../AGENTS.md)
section 8 before implementation.

**Baseline:** `origin/redevelopment` at `eeafd46e` (PR #353). Maintained census
**46,624** (46,584 approved E.3b implementation plus 40 acknowledged
verification-only lines). Preserved authentic scope: exclusive Metal
initialization and one engine-originated loading-screen clear for artifact
`31fbbc9b`/source `5aa9c4b1`. Causal rendering, authentic draws, full mip-chain
sampling and E.3c presentation are **not** established.

The permanent loop and the O/G/M configuration definitions are in
[architecture.md](../architecture.md#reconstruction-methodology). The recovery
inventory is
[knowledge/historical_coverage.md](../knowledge/historical_coverage.md#a0-historical-capability-recovery-inventory-2026-12-09).
Confirmed current state and blockers are in
[status.md](../status.md#a0-baseline-and-autonomous-reconstruction-preparation-2026-12-09).

## Current tooling inventory (A0.4, verified against source)

All native tools are DSH tool definitions in `dsh/plugin/tools.js` over the
existing Python CLIs; there are no separate `eu4_*` binaries. `eu4_capture` and
`eu4_trace` require the operator-bound live configuration and were never
successfully dispatched by an autonomous DSH session (provider quota); their
CLI and worker paths are exercised.

| Tool | Implementation | Evidence | Demonstrated | Smallest missing capability |
| --- | --- | --- | --- | --- |
| `eu4_research` | `tools.research` | static original (Ghidra) | yes | none for the documented queries |
| `eu4_emulate` | `tools.emulate` | emulated original | yes | none for the bounded windows |
| `eu4_replay` | `tools.replay` | candidate over retained input | yes, offline | a live typed path (A2/A3), not a second replay engine |
| `eu4_compare` | `tools.compare` | original + candidate | yes | join a live Metal checkpoint witness to the ordered comparator (A3) |
| `eu4_translate` | `tools.shader_translate` | original shader → candidate artifact | yes, 15/17 programs | programs 262/346 remain refused, not a tooling gap |
| `eu4_inspect` | `tools.evidence`, `tools.workload_view` | both | yes | none |
| `eu4_capture` | `tools.capture` `acquire` | original live | CLI/worker yes; DSH dispatch unverified | per-run candidate admission (A1) |
| `eu4_qualify` | `validation.qualify` | candidate vs protected references | yes, independent pass | none |
| `eu4_trace` | `tools.trace` | original live | six observations; DSH dispatch unverified | no G/M producer until A3 |
| `eu4_function_compare` | `tools.function_differential` | original (authentic/emulated) + candidate | yes, two functions | run from a trusted comparison owner when used diagnostically |

`eu4_function_compare` executes the candidate's copy of
`validation/function_compare.py`; it is a development diagnostic, not the
trusted qualifier. The trusted comparison remains the validator revision.

## A1 — Autonomous live execution

**Requirement.** One authorized session must be able to rebuild a candidate,
acquire with that exact build, modify it, rebuild, acquire again, and retain
per-run provenance — without a new launch per build.

**Verified gap.** `dsh/run.py` binds one `--live-capture-lib` and one
`--live-capture-mode` at launch. `dsh/plugin/tools.js` forwards that immutable
binding to `eu4_capture`; `tools/capture.py:_acquire` re-hashes the bound
`(executable, library)` pair and refuses any request that differs. A rebuilt
dylib at the same path fails; a second library or mode is not representable.
`eu4_capture` and `eu4_trace` were never successfully dispatched by a DSH
session (provider quota); only their underlying CLIs and worker paths were
exercised.

**Smallest complete change.** Replace the single fixed identity with an
operator-bound **admission set**: permitted library roots (or a candidate build
directory) and permitted modes, with the pinned original executable, display
procedure and output locations still immutable. The agent may then prepare a
request for a build it produced, and `_acquire` binds that run's actual
`(library path, SHA-256)` into the retained provenance. This is a trusted-
boundary change in `dsh/run.py`, `dsh/plugin/tools.js` and
`tools/capture.py`; the operator still decides which roots and modes are
authorized. Do not accept model-supplied absolute paths, arbitrary
executables, or a mode outside the bound set.

**Reuse.** `tools/original_process.py` process ownership, settings and display
restoration, cancellation and reaping; `renderer/live/live_patch.*`; the
existing `eu4_trace` and `eu4_capture` CLI paths. No new orchestration layer.

**Verification.** DSH integration tests (10) plus new admission controls for:
rebuilt library accepted inside the bound root; library outside the root
refused; second requested mode refused unless bound; executable or display
procedure changed refused; per-run provenance records the actual digests; a
failed acquisition cannot inherit a previous run's library identity. Re-run one
bounded authentic Metal capture after the change.

**Budget.** Provisional: +120…+250 net enabling LOC, minus the launch-prologue
consolidation in [budget.md](../budget.md#a0-baseline-and-reuse--retirement-audit)
(−10…−15). This is below the 500-line total threshold but above the 200-line
enabling threshold if it grows; obtain approval before crossing it.

## A2 — Live reconstructed OpenGL

**Requirement.** A G configuration exists: authentic EU4 executes selected
reconstructed `_Gfx*` functions while the remaining functions and the original
GL context/resources are still the engine's.

**Verified gap.** There is no live reconstructed-GL deployment: no GL shim, no
G patch table, no GL live adapter. `renderer/gl/backend.c` is reached only by
the offline `eu4-gl-host` replay, which creates its own CGL context. The
capture modes are `gl` (original interposer) and `metal-live` (exclusive
Metal); neither is reconstructed GL.

**Smallest complete change.** Reuse the existing `renderer/live/live_patch.*`
installed-site mechanism and the engine seam (`renderer/engine/gfx_draw.cpp`,
`gfx_clear.cpp`, `gfx_state.cpp`) to replace one reached function at a time.
The replacement must use the engine's existing CGL context and GL object
ownership (`gl_bind`, prepared GL resources), not create a competing context.
A replaced function must implement the claimed semantics itself; it may not
call the original implementation it replaces. Hybrid substitution is allowed
for functions not in the current proof.

**Shared between G and M.** `renderer/engine/` (engine semantics; note
`gfx_init_metal.*` is Metal-specific), `renderer/workload.{h,mm}`,
`renderer/draw_semantics.h`, `renderer/adapter.h`, `renderer/live/live_patch.*`
and the process/acquisition owner in `tools/original_process.py` are reusable.
Not shared: context creation and presentation (`renderer/adapter_gl.mm` vs
`adapter_metal*.mm`), the Metal backend, and the exclusive Metal shim/adapter.
`gfx_draw.*` is not in the current live Metal closure, so neither configuration
has a live draw path yet.

**First proof.** `_GfxSetConstantBuffer` is the recommended first pilot. It is
already reconstructed (`renderer/engine/gfx_set_constant_buffer.*`), has a
documented contract and caller census, an authentic differential and six
authentic observations, and needs no GPU submission. Verify that the live
replacement installs at the reached RVA/callsite, preserves the six-register
interface (the historical `abi_call6.S` selective-port candidate is recorded
under [engine ABI](../knowledge/historical_coverage.md#a-engine-abi-and-binary-integration))
and produces the same register/memory effects as the original for the observed
callers.

**Verification.** Authentic G run with the replacement reached; O/G effect
comparison on the same input; negative control where a deliberately incorrect
replacement is detected; a control showing the original function is not called
for the claimed behaviour; no renderer qualification claim until a separate
change and validator revision establish it.

**Budget.** Provisional: +300…+600 net LOC for the GL shim and context/resource
ownership plus the first replacement; reuse of the backend and engine seam is
assumed. This is a new maintained execution configuration and requires the
prior approval in AGENTS section 8.

## A3 — Integrated live differential

**Requirement.** One comparison path joins O, G and M observations for the same
workload and input, with explicit missing-evidence handling.

**Verified gap.** `tools/compare.py` already compares exact pixels and ordered
manifests; `validation/function_compare.py` compares register/return/memory
effects; `tools/capture.py` verifies resource, program, uniform and
continuity correspondence. However the live Metal checkpoint witness
(`eu4-metal-live-checkpoint/v1`) carries no `input_sha256`, operation or target
correspondence, so the ordered comparator cannot join an original observation
to it. G has no observations at all until A2. `eu4_trace` observes only the
original; the G/M shims emit no function-observation records.

**Smallest complete change.** Emit one observation manifest shape from the
existing live readback path (`eu4_live_metal_checkpoint_readback`) — input
identity, operation, target, prior attachment state, selected readback — and
reuse `compare_observations` rather than adding a second comparator. Extend
the function-observation producer to the live shim only when A4 needs a G/M
function comparison. Do not design a universal differential framework.

**Verification.** A crafted omission/divergence must be detected; an
incomplete observation must stay incomplete rather than pass; an original
observation must not be substituted by a candidate output; the same workload
identity must join across configurations.

**Budget.** Provisional: +100…+250 net LOC, mostly manifest fields and join
logic. Reuse `tools/compare.py` and `validation/function_compare.py`.

## A4 — Autonomous pilot

**Requirement.** The workbench completes one full loop without step-by-step
operator direction: investigate → reconstruct GL → live G equivalence → Metal →
live M correctness → retained evidence → regression qualification.

**First cycle.** `_GfxSetConstantBuffer` through A1–A3 proves the O→G live
replacement and effect comparison. It is a CPU-side state update, so it may not
by itself demonstrate a Metal-observable rendering effect; if so, the second
capability below completes the full G→M half of the loop. The existing
reconstruction and observations shorten the cycle; the pilot proves the loop,
not the function.

**Second capability.** Select it from the latest authentic execution frontier,
not from the unimplemented-function list. After the accepted E.3b clear, the
next step requires **new authentic evidence**: the `_Gfx*` boundary the engine
reaches after the loading-screen clear (for example the next draw-path
boundary) must be observed before choosing a function. `_GfxBuildAndAddVertexShader`
is not automatically the next pilot: PR #353 already established scoped
structural shader admission. A new bounded O session must establish the reached
caller, inputs and prior state first.

**Verification.** A complete retained loop with per-run provenance, a detected
deliberate defect, and a regression control that still passes. An autonomous
session declaring success is not a qualification decision.

**Budget.** No new infrastructure beyond A1–A3; capability implementation is
budgeted per function under the existing approval rules.

## A5 — Autonomous reconstruction

**Requirement.** Demand-driven expansion of live-qualified capabilities, one
load-bearing boundary at a time, reusing A1–A4.

**Entry condition.** A4 demonstrates the loop on one existing and one newly
selected capability. Each subsequent capability follows the same evidence
gates. Expansion is bounded by the reached authentic frontier and by
independent regression qualification; it is not a mandate to port the
historical 92-function inventory or the historical Metal renderer.

## Non-goals

- No second renderer, second replay engine or universal differential framework.
- No serialization of live engine state to reuse offline replay, and no fake
  process for offline replay.
- No parallel agent runtime, scheduler or goal controller; DSH owns model
  continuation.
- No OpenGL/Metal interoperability; M remains exclusive.
- No historical subsystem restoration. The recovery dispositions are
  capability-level only.
