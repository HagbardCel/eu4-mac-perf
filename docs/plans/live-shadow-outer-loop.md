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
