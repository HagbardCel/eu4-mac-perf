# Phase 0 — Live Outer Loop

[Roadmap](live-shadow-replay-loop.md) · [Next phase](boundary-scenario-replay.md)
· [Approval required before implementation](../../AGENTS.md#4-budget-and-approval)

**Deliverable.** Start authentic EU4 from initialization with the complete
current reconstructed OpenGL renderer (G) shadowing the original (O). Let
the first discrepancy on the configured route select the work. Preserve
enough evidence to identify it again. The same controller will resume this
route after each successful offline correction.

## 1. Carry forward the current renderer

Start at the persistent candidate checkpoint. Compare its compiled site index
and source registrations with the integrated baseline. At `f8a2dc54`,
[`EU4_GL_LIVE_SITES`](../../renderer/live/eu4_gl_live.cpp) supplies 25 sites.
The following grouping is an audit of the transfer. Keep the registration
table as the single executable inventory and include any later candidate work.

| Existing selectors | Required adaptation |
| --- | --- |
| `depth_state`, `blend_state`, `set_depth_state`, `set_blend_state`, `set_rasterizer_state` | Preserve shared state creation and transitions. Map returned objects to independent shadow allocations. |
| `shader`, `link_shader`, `destroy_shader`, `set_textures` | Preserve original shader inputs, link in G's context and keep candidate locations and bindings through destruction. |
| `vertex_buffers`, `update_vertex_buffer`, `create_index_buffer`, `update_index_buffer`, `set_index_buffer` | Preserve payloads and object identity. Give G its own index-buffer count, cache and headers in place of writes through the original image base. |
| `initialize_texture`, `update_texture`, `clear_texture`, `create_render_target_texture`, `set_render_target`, `resolve` | Keep storage, attachments and copies in G. Carry destination identity through later binds, reuse and destruction. |
| `begin_scene`, `clear`, `draw`, `draw_indexed`, `present` | Reuse rendering bodies. Route the shadow presentation to the offscreen observation boundary. Only O swaps the real SDL window. |

Keep recovered CPU rules in [the engine](../../renderer/engine/) and GL work
in the existing implementation. Extract callable bodies wherever process
access, validation or installation is interleaved with rendering. Pass the
required state explicitly. Keep the current ABI wrappers for their live
consumers. Convert terminating refusal paths into returned failures inside
the callable code. Only existing replacement wrappers may translate those
results back to their established process exit behavior.

Reconcile the inventory with pinned research on direct GL callers, indirect
dependencies and existing guard sites. Record retained, partially replaced,
reconstructed and missing behavior in the existing dossiers. A known missing
boundary with an established ABI gets a harness-owned hook and a callable
stub that reports missing implementation. The agent can fill its body. Unknown ABI or
an unobserved dependency that could affect the comparison blocks attribution.

## 2. Observe O and dispatch G once

Extend the existing [transactional patcher](../../renderer/live/live_patch.cpp)
and [GL interposer](../../tools/capture/gl_interpose.mm). The current
`gl-live` replacement transaction displaces original entries. Shadow mode
must still execute the original target. Bind shadowing explicitly in trusted
launch configuration and record it in the request and receipt. Preserve
the meanings of existing O and replacement acquisitions.

1. Preflight the pinned image, candidate snapshot, registered sites and
   actual hook coverage. Reuse verified direct callsites where they cover
   the boundary. For entry interception require a verified path through the
   original body. Reject an unsafe or incomplete installation atomically.
2. On entry, record order, nesting, thread, entry and caller identities,
   arguments and the external memory consumed. Keep these values before O
   can mutate them. Use the same typed invocation for shadow dispatch and
   Phase 1 recording. Preserve the parent call and thread even if the
   corresponding G work is deferred until the outermost return.
3. Run O exactly once. Before resuming the game, preserve its return value,
   relevant exit registers, memory and ordered GPU effects. Track nested
   calls for attribution. Dispatch a child separately only when the parent
   leaves that work to the dispatcher.
4. Execute the corresponding G work against its own objects and context.
   Exclude shadow and observer calls from O's stream. Record actual dispatch
   separately from installed sites. A stop at an early missing function can
   leave many correctly installed sites unreached.
5. Restore the original context and observer state on every return. A
   candidate refusal stops further shadow work. An unsafe restoration stops
   the run under the existing operational rules.

### State continuity

Reuse [GL context creation](../../renderer/adapter_gl.mm) with an independent
share group and offscreen attachments matching the observed drawable's
extent, format, encoding and samples. Keep one shadow lifetime across calls
and frames. Match allocations by creation and lifetime, including recycled
addresses. Translate pointers in copied inputs to the corresponding G objects.
Apply only demonstrated external writes between calls.

At startup, distinguish retained engine inputs from missing renderer work.
A shader source or an upload supplied by the game is an input. An original
linked program, completed texture or current framebuffer cannot initialize
a missing G result. Report the first missing producer instead. Keep Metal
initialization, SDL replacement and GL traps inactive during shadowing.

## 3. Detect and retain the first issue

Use [live contracts](../../validation/function_compare.py) for applicable
CPU effects and [the shared comparator](../../tools/compare.py) for pixels.
Reuse ordered GL readbacks for resources before later mutation. Compare
completed presentations at the engine boundary, with independent dispatch
and corresponding input history. Keep API witnesses separate from external
inputs. For instance, different GL clear colors produced from identical
engine inputs are a consequential difference. Preserve existing independent
capture checks where the shared inputs cannot be established.

Order results by the originating invocation and effect, even when GPU
readback completes later. Retain the earliest established discrepancy.
Stop issuing suspect G work, keep observing O through frame completion
where safe and retain its frame. Do not compare a partial G frame as complete.

| Observation | Controller action after settlement |
| --- | --- |
| Required implementation missing, or confirmed CPU, resource or frame divergence | Retain entry, caller, occurrence, input evidence, expected and actual effects, build identities and first failure. Hand off to Phase 1. |
| Uncertain correspondence, unsupported observation, missing frame or incomplete recording | Preserve partial diagnostics and identify the missing harness input. Repair its owner before crediting a result. |
| Isolation, process or restoration failure | Stop and checkpoint the operational failure. No automatic retry or replay handoff. |
| All requested observations verified and matched | Report reached and unreached coverage. Continue to the next configured situation if present. |

## 4. Run the actual route

Extend [direct acquisition](../../tools/capture.py) with the controller's
bounded shadow request. Admit it explicitly through the launch binding,
candidate snapshot, request verifier and launch receipt. Keep the current
`gl-live` selector `all` for replacement runs. Bind the existing executable,
save, arguments, candidate, evidence root, time and size limits. Use the
[pinned gameplay route](../../dsh/README.md#pinned-in-game-scenario) when
bound, including its existing preflight and receipt reuse. Start at process
initialization even when the intended destination is gameplay. Keep the
first startup issue if it occurs before the save loads.

Leave lease, display, focus, settings and save ownership with
[`live_session`](../../tools/live_session.py). Leave launch, termination
and receipt verification with [the process owner](../../tools/original_process.py).
Verify reaping and restoration before publishing the result. Keep O evidence
from a shadowed launch identified as such. Record limits on isolation and
do not promote candidate output to original evidence.

**Exit evidence.** Record the real launch, installed and reached sets,
first issue or bounded clean coverage, O observations and settlement.
Run applicable existing host, capture, trace and launch checks with the
changed owners. If the route is clean, preserve that result and await a
genuine failure for Phase 1. No prescribed effect or artificial defect is
required.

## Cost and retirement

The baseline has 1,578 lines in the G live implementation, 244 in the
patcher and 2,037 in the GL interposer. Reuse all three. For initial sizing,
allow roughly 20–40 net lines per registered site for state access and
dispatch, plus 500–900 shared lines for isolation, observation and controller
integration. This gives **1,000–1,900 net harness lines** before controls.
The largest uncertainty is the extent of mutable state shared with EU4.

| Prospective net LOC | Scientific harness | Enabling | Permanent controls | Harness total |
| --- | ---: | ---: | ---: | ---: |
| Phase 0 | 250–500 | 750–1,400 | 150–300 | 1,150–2,200 |

Assume no new renderer reconstruction in this phase. Account for moves as
matched additions and removals. Replace direct process dependencies as
their callers move. Credit no future deletion of live wrappers. Re-estimate
after the candidate audit under the [shared budget rules](live-shadow-replay-loop.md#implementation-and-source-accounting).

## Consolidation audit for PR #396

This estimate is against published head `d3865e3f`. The 36 handwritten
`call_site` wrappers occupy 376 physical lines. The site table declares 47
prefix arrays with 18 distinct byte sequences. The remaining estimates come
from reviewing the handler and verifier blocks below. The ranges are net
maintained LOC saved after counting replacement code and typed declarations.
They assume the existing tests are adapted in place with roughly flat test
LOC. Moving code between files earns zero savings. Measure actual changes
with the [census](../budget.md#reproducing-the-census).

| Candidate | Change | Net LOC saved |
| --- | --- | ---: |
| Typed hook wrappers | Use the existing site rows to emit the typed entry wrapper and its dispatch to the original trampoline. Keep typed preparation and finish calls in the adapter. The generated missing-boundary wrappers already use this pattern. | 120–175 |
| Pinned hook metadata | Share identical prefix byte literals by value. Expand the authoritative rows into one native registration view used by install, describe and prefix checks. Keep the separately inspected Mach-O indexes. | 45–75 |
| Master and input handling | Share checked direct-master and handle-to-master lookup, bounded pre-call snapshots, and the common successful finish. Apply first to blend/depth/raster creation, `set_viewport`, `set_index_buffer`, `set_render_target` and state setters. Array and indexed draw already share preparation and can share the finish mechanics as well. Keep each entry's snapshot timing, required fields and refusal. | 135–195 |
| Resource lifecycles | Share pointer-return checks, mapping and commit for state/sampler/shader/vertex/index producers. Share byte-range comparison and commit for vertex/index upload and texture update/resolve where those paths use the same operation. Keep allocation registration, destruction and lifetime decisions in the domain adapters. | 115–160 |
| First-issue evidence | Replace the formatted detail string and the native/Python mini-parsers for missing-boundary evidence with typed argument, input and effect records. Use fixed and counted spans for simple inputs and direct typed capture for multi-upload arrays. Share the live render-target field declaration and upload size contract with the existing comparison owner. | 120–185 |
| Ownership and effect verification | Declare the observed startup paths and delegated parent/child pairs once in the pinned binding. Reuse order, identity and pair validation across submissions, lifecycle events, and clear/transfer witnesses. Derive presentation coverage from one verified sequence projection. Retain the native early-stop check and the independent receipt reader. | 90–140 |
| **Total** | Estimates cover separate code blocks. The data separation itself earns zero savings. | **625–930** |

The recorded incremental Phase 0 harness is 11,050 LOC. At the estimated
savings it would still be about 10,120–10,425 LOC. The table covers reductions
that keep the current live evidence claim. The gap to the revised estimate
would need a scope or architecture decision and its own evidence review.
[Budget reconciliation](../budget-history.md#charter-and-pr-396-refactor-2027-01-01)

### Where to put the code

- Give `live_patch` typed patch requests containing addresses, prefix bytes
  and wrapper addresses. Keep those values, the selected ABI, and symbol and
  selector names in `gl_live_sites.h` under the pinned EU4 binding. The
  patcher owns instruction-boundary checks and transactional protection and
  rollback.
- Keep call ordering, generic lifetime tracking and issue transport in the
  shared shadow transaction. Move master layout interpretation, default
  state, slot ownership, constant-buffer aliases and shader header and
  attribute ownership out of `shadow_core` into the EU4 adapter or the
  existing `renderer/engine/` owners. Keep context, GL names, formats and
  readback in the GL adapter. Give shared code typed results from those owners.
- Keep per-function evidence requirements with the owning contracts. The
  reader chooses required fields from the trusted site and disposition and
  checks independently observed values. Review each route's current
  admission when doing this. For example, the current missing-contract
  branch explicitly requires a render-target contract and leaves the upload
  projection conditional on its presence. A change to this rule needs an
  explicit evidence decision and control.

### Behavior to preserve

- **Hook installation and dispatch.** Keep exact pinned image and prefix
  verification, differing replacement and shadow hook windows, entry versus
  hook identity, ABI, typed arguments and return, caller identity captured at
  the entry wrapper, transactional rollback, and the independently checked
  compiled and installed inventory. A known missing implementation remains
  callable. Unknown ABI fails closed.
- **Master and resources.** Preserve direct versus indirect master arguments,
  null-as-default behavior, snapshot-before-O, and entry-specific check order.
  Respect which setters own each field. G must produce its own defaults,
  shaders, bindings and resources. Preserve constant-buffer aliasing, stale
  bindings and recycled addresses. Keep count fallback, stride, mode and
  offset, allocation-only cases, and comparison of defined bytes before later
  consumers or uploads. Keep shader stage order, source bytes, linked
  attribute locations, and shader-owned allocation and release. Preserve
  compressed format, level and face handling, render-target aliasing,
  multisample resolve and native drawable behavior.
- **Projections.** Keep typed named spans, expected and actual effects, and
  backend-local identity normalization. Render-target creation includes its
  scalar inputs, conditional master observation, returned header and alias
  relation. Vertex upload includes admitted payload extent, stride, effective
  count, buffer identity and the correct master scope. The live master digest
  covers 408 bytes where the existing offline upload contract observes a
  `0x178`-byte region. Share the definition of the underlying field and keep
  the two observation scopes explicit. Preserve the full offline
  `LIVE_CONTRACTS`, including exact fields outside the live projection.
- **Attribution.** Preserve active same-thread parent checks for the four
  reviewed routes, engine context ownership, pinned SDL or AppKit startup
  exceptions, exact operation and target pairing, and the originating order.
  Keep the `_GfxDraw2dLines` vertex, color, fractional width and `glEnd`
  evidence bound to the missing invocation. Preserve independent G effects,
  exact corresponding frames, first-issue attribution and the next O-only
  frame. Keep deadline, invocation and byte bounds, including truncated
  receipts. Historical evidence remains immutable.

### Verification for a code change

Use the existing controls for wrong prefixes and ABI, partial install rollback,
single-site `gl-live`, typed missing-boundary inputs, default state and
constant-buffer aliasing, address reuse, a missed G binding, compressed texture
and drawable readback, and terminal context restoration. Exercise malformed or
missing evidence, off-route nesting, unowned startup work, a clear overwritten
before presentation, a missing or altered transfer, mismatched input/effect
projections, and byte/session limits. Run the affected Python capture and
trace suites, both Release builds and native hosts, and DSH integration if
routing changes. For changes to live behavior or evidence, reacquire the pinned
route on the final source and check exact corresponding presentations, owned
effects, and first-issue attribution through `_GfxDraw2dLines` or account
for any changed frontier with fresh evidence. Keep independent qualification
under its [existing owner](../architecture.md#qualification).

Start the refactor with the [infrastructure boundary](../architecture.md#infrastructure-and-domain-data)
and the typed wrapper and registration changes. Review resource families and
evidence consolidation as separate changes with measurable survivors for every
retired check. Use the [existing approval rules](../../AGENTS.md#4-budget-and-approval)
for any change to a protected observation or verification contract.
