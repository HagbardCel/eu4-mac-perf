# Autonomous reconstruction handover (A0 → A5)

**Status:** Handover plan prepared by A0. It authorizes no implementation, live
session, budget increase or validator revision. Within a recorded
reconstruction envelope (approved scope, permitted configurations, session
deadline and aggregate budget) individual capabilities are selected and
validated autonomously; trusted-infrastructure changes, budget increases,
acceptance-policy changes, session extension and promotion still require
explicit operator approval ([AGENTS.md](../../AGENTS.md#authorization-envelope)
section 12).

**Baseline:** `origin/redevelopment` at `eeafd46e` (PR #353). Maintained census
**46,624**; the preserved Metal-live acceptance, its limits and the recorded
identities are in
[status.md](../status.md#a0-baseline-and-autonomous-reconstruction-preparation-2026-12-09).
Causal rendering, authentic draws, full mip-chain sampling and E.3c
presentation are **not** established.

The permanent loop and the O/G/M configuration definitions are in
[architecture.md](../architecture.md#reconstruction-methodology). The recovery
inventory is
[knowledge/historical_coverage.md](../knowledge/historical_coverage.md#a0-historical-capability-recovery-inventory-2026-12-09).

## Current tooling inventory (A0.4, verified against source)

All native tools are DSH tool definitions in `dsh/plugin/tools.js` over the
existing Python CLIs; there are no separate `eu4_*` binaries. `eu4_capture` and
`eu4_trace` require the operator-bound live configuration and were never
successfully dispatched by an autonomous DSH session (provider quota); their
CLI and worker paths are exercised.

| Tool | Implementation | Evidence | Demonstrated | Smallest missing capability |
| --- | --- | --- | --- | --- |
| `eu4_research` | `tools.research` | static original (Ghidra) | yes | none for the documented queries |
| `eu4_emulate` | `tools.emulate` | original emulation | yes | none for the bounded windows |
| `eu4_replay` | `tools.replay` | offline replay | yes, offline | a live typed path (A2/A3), not a second replay engine |
| `eu4_compare` | `tools.compare` | original + candidate | yes | correspondence admission before comparison (A3) |
| `eu4_translate` | `tools.shader_translate` | original shader → candidate artifact | yes, 15/17 programs | programs 262/346 remain refused, not a tooling gap |
| `eu4_inspect` | `tools.evidence`, `tools.workload_view` | both | yes | none |
| `eu4_capture` | `tools.capture` `acquire` | original-live | CLI/worker yes; DSH dispatch unverified | per-run candidate admission (A1) |
| `eu4_qualify` | `validation.qualify` | candidate vs protected references | yes, independent pass | none |
| `eu4_trace` | `tools.trace` | original-live | six observations; DSH dispatch unverified | observe the installed replacement (§A3) |
| `eu4_function_compare` | `tools.function_differential` | original (authentic/emulated) + candidate | yes, two functions | run from a trusted comparison owner when used diagnostically |

`eu4_function_compare` executes the candidate's copy of
`validation/function_compare.py`; it is a development diagnostic, not the
trusted qualifier. The trusted comparison remains the validator revision.
Before adding G/M observation producers to both shims, investigate whether
`tools/trace.py` and `native-function-observation/v3` can observe the installed
replacement in the same live process with correct provenance.

## A1 — Autonomous live execution

**Requirement.** One authorized session must be able to rebuild a candidate,
acquire with that exact build, modify it, rebuild, acquire again, and retain
per-run provenance — without a new launch per build.

**Verified gap.** `dsh/run.py` binds one `--live-capture-lib` and one
`--live-capture-mode` at launch. `dsh/plugin/tools.js` forwards that immutable
binding to `eu4_capture`; `tools/capture.py:_acquire` re-hashes the bound
`(executable, library)` pair and refuses any request that differs. A rebuilt
dylib at the same path fails; a second library or mode is not representable.

### Artifact admission contract

| Artifact | Admission policy |
| --- | --- |
| Original EU4 executable | Immutable, operator-pinned |
| Original observation instrumentation | Immutable, operator-pinned |
| Display, placement and isolation libraries, window probe | Immutable, operator-pinned |
| Trusted process owner and display procedure | Immutable for the session |
| Candidate GL renderer | Mutable between experiments; frozen per invocation |
| Candidate Metal renderer | Mutable between experiments; frozen per invocation |
| Approved validator | Immutable, separately approved |

A candidate artifact must be admitted as an **immutable per-run snapshot**
outside the candidate's mutable build directory, for example by copying it to a
session-owned location and hashing the copy. The load path must use that
snapshot; the source build directory must not be executable after admission.
The implementation must prevent or detect mutation between admission and
loading (compare the bytes actually mapped, or re-hash immediately before the
load and fail closed on a mismatch). Candidate source/build identity is
recorded separately from the binary digest: recording a Git commit and a dylib
SHA-256 independently does not prove the dylib was built from that commit, and
the provenance record must say so.

Candidate-generated observations are **candidate evidence**. They must never be
classified, stored or referenced as original reference evidence.

### Smallest complete change

Replace the single fixed identity with an operator-bound admission set:
permitted candidate build roots (or a build output directory), permitted modes,
and the immutable pinned artifacts above. The agent prepares requests for
builds it produced; `_acquire` admits the per-run snapshot and records its
identity. This is a trusted-boundary change in `dsh/run.py`,
`dsh/plugin/tools.js` and `tools/capture.py`; the operator decides the roots and
modes. Do not accept model-supplied absolute paths, arbitrary executables or a
mode outside the bound set.

**Reuse.** `tools/original_process.py` process ownership, settings and display
restoration, cancellation and reaping; `renderer/live/live_patch.*`; the
existing `eu4_capture` and `eu4_trace` CLI paths. No new orchestration layer.

### Required acceptance experiment

Through native DSH tool dispatch in **one** authorized bounded session:

```
original acquisition
  → candidate A build → authentic acquisition
  → candidate B build (meaningful, verifiable change) → authentic acquisition
  → distinct, correctly bound artifact identities
  → clean settlement, settings and display restoration
```

An offline mock, a direct Python worker invocation or a single capture is
insufficient. Required negative controls: mutation between admission and
loading; unauthorized mode; path escaping the admitted roots; candidate
evidence misclassified as original.

**Budget.** Provisional: +120…+250 enabling and +40…+80 test LOC
(net +160…+330), minus the launch-prologue consolidation in
[budget.md](../budget.md#a0-baseline-and-reuse--retirement-audit) (−10…−15).
A1 may cross the 200-line enabling threshold depending on the final
implementation; obtain approval before crossing it.

## A2 — Live reconstructed OpenGL (A2a / A2b)

**Requirement.** A G configuration exists: authentic EU4 executes selected
reconstructed `_Gfx*` functions while the remaining functions and the original
GL context/resources are still the engine's.

**Verified gap.** There is no live reconstructed-GL deployment: no GL shim, no
G patch table, no GL live adapter. `renderer/gl/backend.c` is reached only by
the offline `eu4-gl-host` replay, which creates its own CGL context. The
capture modes are `gl` (original interposer) and `metal-live` (exclusive
Metal). The current `gl_bind` is a **legacy ordered single-draw entry point**
that explicitly refuses incremental resources and requires a prepared workload
whose first operation is a draw; `gl_prepare` allocates and owns native GL
objects and `gl_release` deletes them. They are not an adoption interface for
engine-owned GL objects.

### A2a — Minimal CPU-side live replacement

Reuse `renderer/live/live_patch.*` and the engine-semantics implementation to
replace one CPU-side function. No GL context, prepared workload, resource
registry or rendering path is introduced for this proof. `_GfxSetConstantBuffer`
is the recommended first candidate if it is reachable in the authentic Metal
configuration (see A4); otherwise the smallest reached CPU-side function is
selected.

**First proof.** Verify that the live replacement installs at the reached
RVA/callsite, preserves the original six-position call interface
(`gfx_set_constant_buffer_abi` already provides it) and produces the same
register/memory effects as the original for the observed callers. A replaced
function must not call the original function it replaces for the claimed
behaviour.

### A2b — First rendering-affecting replacement

Only when a reached capability requires it, extend the existing GL backend or
its thin adapter to establish:

- use of the authentic active GL context (no competing context);
- verified mapping of engine resource identities;
- owned versus borrowed native resource lifetimes;
- compatibility with retained original callers;
- restoration of observable state the original renderer expects;
- direct typed incremental submission.

Do **not** route live rendering through `gl_bind` and a synthetic ordered
workload. Do not copy all engine resources into a second backend-owned registry
by default: resource adoption is demand-driven, and a mirror registry would
undermine correspondence and create an inefficient live renderer.

**Shared between G and M.** `renderer/engine/` (engine semantics; note
`gfx_init_metal.*` is Metal-specific), `renderer/workload.{h,mm}`,
`renderer/draw_semantics.h`, `renderer/adapter.h`, `renderer/live/live_patch.*`
and the process/acquisition owner in `tools/original_process.py` are reusable.
Not shared: context creation and presentation (`renderer/adapter_gl.mm` vs
`adapter_metal*.mm`), the Metal backend, and the exclusive Metal shim/adapter.
`gfx_draw.*` is not in the current live Metal closure, so neither configuration
has a live draw path yet.

**Verification.** A2a: authentic G run with the replacement reached, O/G effect
comparison, a negative control and no-delegation control. A2b: reached
rendering boundary, authentic context, engine resource identity mapping,
state restoration and O/G observation within the A3 correspondence scope.

**Budget.** A2a provisional +80…+160 scientific/enabling and +30…+60 test LOC.
A2b provisional +250…+500 scientific/enabling and +80…+150 test LOC. A2b is a
new maintained execution configuration; prior operator approval is required.

## A3 — Live correspondence admission and integrated differential (A3a / A3b)

**Requirement.** O, G and M observations are compared only after trusted
correspondence admission establishes that the observed inputs, resources and
boundaries are semantically equivalent. Output comparison is a separate step.

**Verified gap.** `tools/compare.py:compare_observations` matches by
`(operation, target)`, compares declared `input_sha256` values and pixels, and
accepts an `established: bool` argument. That flag is a **caller assertion**;
the function can return an `exact` result whose provenance is `unestablished`.
Matching a digest, operation index or target index is not independently
established cross-process correspondence. The live Metal checkpoint witness
(`eu4-metal-live-checkpoint/v1`) carries no `input_sha256`, operation or target
correspondence; G has no observations; `eu4_trace` observes only the original.

### Trusted correspondence admission

Inherit the Phase F requirements
([E.4 §2.1–2.2](stage-e4-representative-scope-expansion-and-phase-f.md))
rather than inventing a weaker substitute. For every claimed observation
boundary, admission must establish from verified evidence:

- relevant CPU-side inputs and pre-state;
- semantic resource identities (never equal numeric handles);
- consumed resource and shader payloads (digest or verified producer chain);
- effective constants, uniforms and rendering state;
- prior colour, depth and stencil contents where consumed;
- ordered operations and producer→consumer dependencies;
- equivalent observation boundaries;
- original and candidate provenance, with the candidate never labelled
  original.

The admission result is one of **established**, **incomplete**, **incomparable**
or **unsupported**. A candidate-provided boolean, a common digest alone or a
matching operation index is insufficient. Missing or nondeterministic inputs
remain incomplete/incomparable.

Extend the existing trusted admission/admission-owner code — `tools/capture.py`
observation/workload verification and `validation/qualify.py`'s trusted
correspondence for qualification claims — by the minimum required capability.
Do not introduce `tools/correspondence.py`, a universal witness format or a
second comparison framework.

### Output comparison

Reuse `tools.compare.compare_pixels`/`compare_observations` for pixels and
ordered observations and `validation/function_compare.py` for function effects.
Final statuses are `exact` (correspondence established and outputs equal),
`divergent`, `incomparable`, `incomplete` or `unsupported`. Exact output is not
scientific equivalence until correspondence is established.

### A3a — Minimal live function differential

Observe one installed replacement in the live process and compare its effects
with the original using the existing `native-function-observation/v3` schema
and `validation/function_compare.py`. First investigate whether `tools/trace.py`
can attach to the replacement symbol/module in the same process with correct
provenance; only add shim emitters if it cannot.

### A3b — Live rendering differential

Extend the shared observation manifest (input identity, operation, target, prior
attachment state, selected readback, producer chain) and run trusted
correspondence admission before `compare_observations`. This is the A3 scope
that carries the real correspondence cost; the earlier estimate of manifest
fields alone was too optimistic.

**Verification.** A crafted divergence/omission is detected; an incomplete or
nondeterministic input stays incomplete/incomparable rather than passing; an
original observation is never substituted by candidate output; workload
identity and correspondence join across configurations.

**Budget.** A3a provisional +40…+100 enabling and +30…+60 test LOC. A3b
provisional +200…+400 scientific/enabling and +80…+150 test LOC (correspondence
admission dominates; not manifest fields alone).

## Dependency order (R05)

```
A1  autonomous live execution
  → A2a  minimal CPU-side live GL replacement
  → A3a  minimal live function differential
  → first complete O/G/M function-level proof
  → A2b  rendering-affecting GL seam
  → A3b  live rendering correspondence
  → A4   autonomous pilot
  → A5   expansion
```

A2a's acceptance needs A3a, so they are a joint sequential slice rather than an
undefined later dependency. These are dependency slices, not necessarily
separate PRs or permanent phases. A2b/A3b are demand-driven and remain blocked
until a reached capability needs a rendering-affecting replacement.

## A4 — Autonomous pilot

**Requirement.** Each pilot completes its own full cycle: original observation
→ live reconstructed OpenGL equivalence → live Metal equivalence for the same
capability. Testing OpenGL on one function and Metal on another does not
demonstrate the reconstruction loop.

**First cycle.** `_GfxSetConstantBuffer` is a suitable small candidate only if
it is reachable in the authentic Metal configuration. Its consequential effects
(word count, buffer association, dirty flag, pointer relationships and the
RAX/return outcome) can be compared in Metal-live execution without requiring
an immediate pixel change. If it is not reachable there, it remains an
infrastructure smoke test and does not count as a completed pilot; select an
already reached capability instead (for example `_GfxSetViewPort` or `_GfxClear`,
subject to a proper evidence and dependency assessment). Do not expand
unrelated Metal capabilities merely to reach the originally suggested pilot.

**Second capability.** Select it from the latest authentic frontier, not from
the unimplemented-function list. After the accepted clear, new authentic
evidence of the next reached `_Gfx*` boundary is required before choosing.
`_GfxBuildAndAddVertexShader` is not automatically next: PR #353 already
established scoped structural shader admission.

**Verification.** Complete O/G/M records for the same capability, per-run
provenance, a detected deliberate defect, and a regression control that still
passes. An autonomous session declaring success is not a qualification
decision.

## A5 — Autonomous reconstruction

Demand-driven expansion of live-qualified capabilities, one load-bearing
boundary at a time, reusing A1–A4. Entry condition: A4 has completed one full
O/G/M cycle and one newly selected capability. Expansion is bounded by the
reached authentic frontier and independent regression qualification; it is not
a mandate to port the historical 92-function inventory or the historical Metal
renderer.

## Provisional budget (R13)

Estimates are provisional ranges, not measured commitments; the implementation
work order must state the actual per-file budget before coding. Scientific and
enabling estimates are separate from tests.

| Package | Scientific/enabling | Tests | Total | Notes |
| --- | ---: | ---: | ---: | --- |
| A1 | +120…+250 | +40…+80 | +160…+330 | Admission set, immutable snapshot, provenance; offset by launch-prologue consolidation |
| A2a | +80…+160 | +30…+60 | +110…+220 | CPU-side replacement only |
| A3a | +40…+100 | +30…+60 | +70…+160 | Reuse LLDB trace/schema if feasible |
| First O/G/M proof | capability work | capability tests | per capability | No new infrastructure assumed |
| A2b | +250…+500 | +80…+150 | +330…+650 | Rendering-affecting GL seam; new execution model |
| A3b | +200…+400 | +80…+150 | +280…+550 | Correspondence admission dominates |
| **A1–A3 cumulative** | **+690…+1,410** | **+260…+500** | **+950…+1,910** | Before A4 capability work |

The cumulative range exceeds the 500-line total and 200-line enabling
thresholds, and A2b/A3b add a new maintained execution model and a new
correspondence obligation. Prior operator approval is therefore required for
the envelope as a whole, not merely for individual threshold crossings. The
estimates are explicitly omitted where the work is capability-specific.

The E.3a budget exception remains **outstanding and unapproved**.

## Non-goals

- No second renderer, second replay engine or universal differential framework.
- No serialization of live engine state to reuse offline replay, and no fake
  process for offline replay.
- No parallel agent runtime, scheduler or goal controller; DSH owns model
  continuation.
- No OpenGL/Metal interoperability; M remains exclusive.
- No historical subsystem restoration. The recovery dispositions are
  capability-level only.
