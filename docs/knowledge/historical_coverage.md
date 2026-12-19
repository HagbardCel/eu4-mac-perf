# Historical scientific coverage disposition

This table reconciles the historical mandatory qualification policy
(`automation/qualification-policy-v1.json`) and the retained scientific
findings at pinned revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`
with the current workbench. It is a disposition record, not a qualification
claim. The current authoritative receipt and its ten mandatory cases remain in
[status.md](../status.md).

| Historical requirement | Disposition | Current control or finding |
| --- | --- | --- |
| `r2b-synthetic-gl`: synthetic OpenGL restoration, submission, post-attachment and draw omission | **Retained** | The `synthetic-gl` mandatory case exercises restoration, submission, post-attachment and omission on the current synthetic fixture. |
| `constant-buffer`: 414-row emulated-original `_GfxSetConstantBuffer` differential | **Retained** | The `constant-buffer` mandatory case verifies the same pinned scenarios and reference identities through the reconstructed function host. |
| `m7-metal`: Metal presentation prefix with exact selected frames | **Historical diagnostic** | No mandatory equivalent. Current `ordered-metal` and `offscreen-metal-translated` cases protect different invariants; presentation-prefix exactness is not claimed. |
| `m7-gl-event1`: GL event diagnostic | **Historical diagnostic** | No mandatory equivalent. The result is retained as provenance, not as an independent control. |
| `m7-window`: GL window-presentation diagnostic | **Historical diagnostic** | Window presentation remains separate from attachment evidence; the current workbench does not claim window-level equality. |
| `offscreen-273`: exact authentic selected OpenGL draw | **Superseded** | The `offscreen` and `offscreen-isolated-capture` mandatory cases establish exact selected-draw execution and isolated acquisition on the current workload layout. The historical case remains provenance. |
| `m6-frame`: exact final Metal frame | **Not yet reconstructed** | The retained 331-operation menu frame is a development workload. Four offscreen observations are exact; the terrain-prepass texture and final composite retain known residuals. Full-frame exactness is an objective of the subsequent reconstruction session. |
| `m5-sprite`: isolated reconstructed Metal Sprite | **Retained** | The `sprite` mandatory case exercises the reconstructed Sprite program and its exact attachment. |
| `nov14-dual-run`: retained original-pair diagnostic with 26,042 differing pixels | **Historical diagnostic** | The pair remains provenance. A known discrepancy is not a qualification requirement and is not silently normalized. |
| 92-function static semantic inventory | **Not yet reconstructed** | The static knowledge remains in `docs/knowledge/gfx/` and the function dossiers. Only `_GfxSetConstantBuffer` and `_GfxForceWireframe` have candidate execution. |
| Faithful optimized Metal / performance campaign | **Not yet reconstructed** | Performance remains subordinate to correctness. The minimal measurement procedure and optimization campaign are not restored. |
| Live `_Gfx*` native integration and broad live capture | **Not yet reconstructed** | Historical integration is a research reference. The current isolated capture is retained; frame, interval, startup and continuous acquisition are not implemented. |
| 64 recorded-original `_GfxSetConstantBuffer` transcripts | **Evidence unavailable** | The operator archive does not retain them. The 414-row differential is emulated-original, and the retained verification record states that limitation. |

No historical scientific result is treated as current authority merely because
it once passed. A historical diagnostic remains evidence only within its
recorded scope. A capability is claimed only when the current workbench
implements it and, where applicable, an independent qualification covers it.

## A0 historical capability recovery inventory (2026-12-09)

This inventory is the A0 recovery audit. It is organised by capability, not by
historical file. Its purpose is to prevent redevelopment of knowledge that the
historical implementation already established, without restoring historical
orchestration or architecture.

### Recovery for the autonomous candidate (2026-12-19)

The original executable identity is pinned in [target.json](target.json).
The archived semantic inventory matches all 92 maintained dossiers by RVA.
The 44 archived native entry patches break down as follows. An entry patch
establishes an implementation boundary. Its behavior and evidence scope come
from the linked dossier.

| Archived entries | Recovered behavior and disposition |
| --- | --- |
| 6 initialization and lifecycle entries (settings, init, shutdown, reset, reset notification, begin scene) | Reuse the current init and state owners and the [init dossiers](gfx/README.md#subsystems). Recover the [settings producer chain](gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19). Preserve the distinction between retained CPU state, required GL effects and Metal-owned resources. Verify reset and shutdown at the reached boundary. |
| 9 vertex and index buffer entries (vertex create, destroy, update, multi-update and bind, plus index create, destroy, update and bind) | Reuse canonical identity, ordered updates and native storage. Preserve the separate slot origin, stride, count and element offset. The [indexed draw dossier](gfx/draw/_GfxDrawIndexed.md#recovered-implementation-findings) records the historical fetch and sparse capture controls. Retire the duplicate thread-bound registry. |
| 6 shader entries (create, add vertex, add pixel, link, destroy and set) | Reuse current offline translation and layout knowledge. Recover the [lifecycle and link findings](gfx/shaders/_GfxLinkShader.md#recovered-lifecycle-and-translation-findings) and the [shader-setter observations](gfx/shaders/_GfxSetShader.md#phase-7-candidate-evidence-2026-12-19). Retire source-marker recognition and the archive's separate registry and cache. |
| 9 texture and target entries (texture init, update, clear and bind, render-target init and create, select, resolve and resolve texture) | Reuse canonical texture ownership. Recover compressed-format handling only with a reached format and corresponding observation. Verify mip levels and sampler use independently. Keep the [actual resolve ABI](gfx/textures/_GfxResolveTexture.md) and [binding evidence](gfx/textures/_GfxSetTextures.md#phase-7-candidate-evidence-2026-12-19). The old resolve no-ops cannot stand in for a live transfer. |
| 6 state and clear entries (blend, depth, raster, viewport, scissor and clear) | Reuse the shared snapshots and backend state application. The original blend descriptor stores four R/G/B/A enables at `+0x20..+0x23`, copied to `master+0x2c`. Validate disabled-channel preservation through pixels. Historical raster snapshots place cull mode, polygon mode, front face, polygon-offset enable and cull enable at `+0x54`, `+0x58`, `+0x5c`, `+0x60` and `+0x61`. Keep unsupported state explicit. The [depth dossier](gfx/state/_GfxSetDepthStencilState.md#phase-7-candidate-evidence-2026-12-19) bounds the candidate evidence. |
| 3 draw entries (array, indexed and indexed instanced) | Recover [draw ABI](gfx/e0a-draw-abi.md), [indexed draw](gfx/draw/_GfxDrawIndexed.md) and [Sprite evidence](gfx/draw/_GfxDraw.md#historical-sprite-draw). Native backends consume the same canonical ordered workload. Retire the historical parallel draw encoders. |
| 5 presentation entries (`_GfxPresent`, `PresentScene`, SDL swap and two Cocoa driver entries) | Keep the [call paths, drawable lifecycle and CPU comparisons](gfx/init/_GfxPresent.md). Reuse the verified transfer steps in the current adapter after review. Retire historical window hooks and the diagnostic run-loop hold. Observe completion and visibility independently. |

Operator review covered the four divergent Phase 7 tips `ce6617da`,
`ce2011fc`, `472d4759` and `5ef6735d`. The current branch already
retains the primitive-setter decision and the scoped vertex-binding result.
The later work adds diagnostic texture, shader, draw, depth, presentation
and link observations. Where later corresponding observations resolve an
earlier mismatch, the dossiers retain both results and explain the cause.

The renderer and knowledge changes reachable only from divergent refs
include development and review revisions of ordered replay, typed shader
translation, function comparison, and the E.0 research dossiers. The
maintained owners and their dispositions are recorded below. Preserve
distinct ABI findings and negative controls. Historical corruption controls,
experiment-only changes and alternate capture or campaign frontends do
not supply production functionality. In particular, M7 reported exact event
0 and a divergence at event 1 on RGB target 433 (23 pixels, maximum channel
error 1). That result describes its recorded prefix. Later ordered replay
perturbations showed texture 433 was irrelevant to the final composite in
the [current retained workload](renderer/menu_frame_reconstruction.md).

Two later historical diagnostics give useful negative controls. Checkpoint
capture at `55623a5f` distinguished unused depth or stencil from missing
data for an enabled test. The follow-up at `bd277442` aligned comparison
mask coordinates with the attachment origin and required corresponding
event, resource, timing, dimensions and complete selected coverage for a
conclusive value comparison. A partial selection with zero observed
mismatches is inconclusive. Keep these controls when extending the current
acquisition and comparison owners.

Candidate code review should start with the shader/texture pair and the
settings producer, then the loading draw and the presentation slice.
Transfer the CPU/layout and native submission details into the current owners
and reacquire affected observations on the reviewed build. The following
receipts let the operator check each proposed transfer without asking the
agent to search a branch.

| Port review | Candidate source provenance | First remaining acceptance work |
| --- | --- | --- |
| Shader and texture selection | `0100a9e0` for the scoped shader setter, with the texture and settings follow-up retained in `5ef6735d` | Recheck corresponding initialization and setter inputs, dispatch, and same- and changed-shader transitions. Keep texture identity and effective sampler application in the consuming draw. |
| Loading draw | `2f4bfab9`, with comparator corrections in the candidate chain | Reacquire the selected live submission and its current attachment. Verify resource and uniform values, dirty-state transitions and a meaningful omission control. Retain the distinct offline reference. |
| Depth-stencil | `553c9ae4` | Pair traces by the post-init caller, then check the snapshot and effective backend state. Initialization-only O/G cannot be paired with a render-time M call. |
| Presentation | `44bcfdce` | Recheck corresponding O/G, G/M and O/M for the reviewed build, then observe transfer, visibility and consecutive-frame continuity. |
| Shader linkage | `418c4972` through `5ef6735d` are experimental | Establish the original and G live link effects and failure paths before reusing Metal. Verify dynamic compilation from a fresh pair and that existing draw inputs and output agree. |

**Audit basis (verified from Git objects):**

- The historical implementation is the pre-split line pinned at
  `23e8b99c79231fe5b9de7844d152edcbfd51bc9a` (1,907 tracked files). It contains
  the former GL execution path, the former Metal integration and replay stack,
  the evidence `oracle/` and the M-series research output.
- `origin/main` is `c95a8e9c` (160 tracked files) and is an **ancestor** of
  `origin/redevelopment`, not a divergent recovery target. Its renderer sources
  (`renderer/gl/backend.c`, `renderer/metal/backend.mm`, `renderer/engine/`) are
  superseded by the maintained implementation; its knowledge dossiers are
  retained.
- Branches that carry earlier GL, Metal or observation work
  (`feat/ordered-gl-execution` `cd9dec7e`, `g2-authentic-frame` `1790bdf8`,
  `redevelopment-native-observation` `c10f89cb`, `feat/stage-e2` `a9e18f0e`,
  `renderer/authentic-shader-translation` `91d0744d`) are also ancestors of
  `origin/redevelopment`; their implementation work is already integrated.
  Ancestry only rules out a divergent branch requiring wholesale merge: it does
  **not** prove that an individual historical capability remains in the current
  tree, since later contraction deliberately removed substantial implementation.
  The capability rows below state, individually, what was reused, retired or
  only partially replaced. The audit is bounded to the listed capability set;
  it is not an exhaustive proof over every historical file.
- Tags were checked too. `archive/pre-redevelopment` is the pinned historical
  revision. The three non-ancestor tags (`c2-isolated-accepted`,
  `pr339-pre-rebase2`, `pr339-pre-rebase3`) are earlier acceptance/rebased-census
  snapshots whose renderer tree is behind the current line, not an alternative
  implementation.
- Dispositions: **REUSE** (already in the maintained implementation),
  **KNOWLEDGE** (findings worth keeping, implementation not restored),
  **SELECTIVE PORT** (a concrete missing capability, adapted when required),
  **RETIRE** (superseded, incorrect or architecturally incompatible),
  **UNRESOLVED** (applicability or correctness not established).

Evidence classes used below, without promotion between them:

| Class | Meaning |
| --- | --- |
| **original-live** | Authentic EU4 executing the relevant **original** implementation |
| **reconstructed-GL-live** | Authentic EU4 executing the relevant reconstructed GL implementation |
| **Metal-live** | Authentic EU4 executing the relevant exclusive reconstructed Metal implementation |
| **original emulation** | Emulated original instructions (Ghidra/p-code) |
| **offline replay** | Candidate execution over retained input |
| **synthetic** | Constructed input and expected behaviour |
| **static** | Disassembly, contracts and other non-executed analysis |

A successful candidate execution is not established original-to-candidate
equivalence. E.3a/E.3b are Metal-live candidate observations, not original-live
observations of the original GL implementation. Historical results below are
never promoted to a stronger tier than the retained record.

**Audit result at capability level:** (a) no divergent historical branch
requires a wholesale merge; (b) no missing implementation was found for a
capability the maintained tree already claims; (c) most historical renderer
implementation is retired or only partially replaced; (d) selective recovery
candidates are limited to the rows marked SELECTIVE PORT (notably Metal
presentation, compressed texture formats and, optionally, the ABI test harness).
This is not an exhaustive file-by-file proof: historical experiment code outside
the listed capability families was not assessed.
The retained evidence collections and their identities are owned by
[evidence.md](../evidence.md#retained-original-collections).

The capability tables below preserve the December 9 audit baseline.
Later integration and candidate observations are tracked in
[migration orientation](../status.md#migration-orientation) and the function
dossiers.

### A. Engine ABI and binary integration

| Capability | Historical source | Current owner | Historical evidence / scope | Current applicability and missing capability | Disposition |
| --- | --- | --- | --- | --- | --- |
| `_Gfx*` semantic inventory (92 functions, RVAs, instruction windows) | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/` (99 files) | `docs/knowledge/gfx/inventory.md` (superset) | Static dossiers | Complete for the inventoried functions; not an implementation | REUSE (knowledge) |
| Transactional patch engine: preflight, prepare, commit, rollback, instruction-cache handling | `23e8b99c`: `renderer/integration/eu4_gfx_entry_patch.c` | `renderer/live/live_patch.{h,cpp}` | Static audit + Metal-live candidate confirmation (E.3a `ca1e129a`) | ABI and x86-64 semantics retained; no new capability needed for A1 | REUSE |
| Engine object layouts (master, shader, texture, buffers, state headers) | `23e8b99c`: `analysis/gfx-shader/v0/abi-contract.md`, `analysis/metal-census/v1/` | `docs/knowledge/gfx/types.md`, `renderer/engine/gfx_state.*` | Static; current copy is richer | Maintained knowledge; some fields remain unresolved | REUSE (knowledge) |
| `_GfxSetConstantBuffer` reconstruction (object offsets, two arithmetic paths, dirty byte) | `23e8b99c`: `analysis/reconstruction/_GfxSetConstantBuffer/`, `renderer/engine/gfx_set_constant_buffer.{cpp,hpp}` | `renderer/engine/gfx_set_constant_buffer.*` | Emulated-original 414-row corpus; six authentic observations; authentic differential `agree`/`complete` | Fully reused; a pilot candidate only if reachable in the authentic Metal configuration (see handover A2/A4), otherwise a smoke test | REUSE |
| Register-level ABI conformance trampoline (`RDI/RSI/RCX/R9D` call into the original) | `23e8b99c`: `analysis/reconstruction/_GfxSetConstantBuffer/reconstruction/abi_call6.S`, `abi_check.cpp` | `renderer/engine/gfx_set_constant_buffer.hpp` `gfx_set_constant_buffer_abi` already provides the six-position System V interface (RDI/RSI/RDX/RCX/R8/R9D) | Static reconstruction + historical harness | No missing production capability. The historical assembly harness is optional independent test coverage; do not port it mechanically: its `slot_reads_rcx_not_rdx` assertion appears to read the slot-0 word-count base while describing slot 3. Recover only for distinct evidence the current native controls cannot supply. | KNOWLEDGE / optional selective test recovery |
| `_GfxForceWireframe` reconstruction | `23e8b99c`: `analysis/reconstruction/_GfxForceWireframe/` (static only) | `renderer/engine/gfx_force_wireframe.*` | Static only; caller liveness unproven | Correctness scope remains static; not a priority | KNOWLEDGE |
| `_GfxDraw`, `_GfxClear` and state-setter translation (master/shader/constant-buffer/vertex views to canonical operations) | `23e8b99c`: `analysis/reconstruction/simple-loading-draw/`, `analysis/gfx-render/v0/clear-contract.md` | `renderer/engine/gfx_draw.*`, `gfx_clear.*`, `gfx_state.*` | Original-live reference (`offscreen-isolated-capture`); offline replay; synthetic `engine-seam-gfx-draw` | Offline preparation/commit exists; live `_GfxDraw` interception and lifetime remain open (A2) | REUSE |
| `_GfxInit` replacement and Metal default-state contract | `23e8b99c`: `renderer/integration/eu4_gfx_init.mm`, `renderer/integration/eu4_metal_boot*.c` | `renderer/engine/gfx_init_metal.*` | Metal-live candidate acceptance (E.3a `ca1e129a`), artifact preserved | Reached frontier is preserved; post-shader startup boundaries remain guarded | REUSE |
| Startup ABI audit (dispatch windows, GL import traps, SDL/Cocoa handoff) | `23e8b99c`: `analysis/metal-census/v1/`, `docs/decisions/` | `docs/knowledge/gfx/e0d-live-patching-abi.md` | Static audit + Metal-live candidate confirmation (E.3a) | Retained; the `_SDL_CreateWindow` external-context route is required knowledge for any future launch variant | REUSE (knowledge) |

### B. Faithful OpenGL

| Capability | Historical source | Current owner | Historical evidence / scope | Current applicability and missing capability | Disposition |
| --- | --- | --- | --- | --- | --- |
| GL context creation (legacy CGL, 24/8/derived-depth/8, accelerated) | `23e8b99c`: `renderer/gl/eu4_gfx_draw_control.c` | `renderer/adapter_gl.mm` | Static comparison of both implementations | Faithful offline context; no live reconstructed-GL context exists (A2) | REUSE |
| Ordered execution, persistent resources, identity separate from payload | integrated `feat/ordered-gl-execution` `cd9dec7e` | `renderer/gl/backend.c` | Qualified `ordered-gl` in the 14-case corpus; synthetic | Supports live execution reuse, but no authentic ordered workload is admitted yet | REUSE |
| State transitions (blend, depth, raster, scissor, viewport, polygon) | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/state/` | `renderer/engine/gfx_state.cpp`, `renderer/gl/backend.c` | Original-live reference workloads; exact selected-draw cases | Some skip/default conditions remain partial; no live GL state interposition | REUSE |
| Draw and clear semantics | as above | `renderer/gl/backend.c`, `renderer/engine/gfx_draw.cpp`, `gfx_clear.cpp` | `synthetic-gl` (synthetic); `offscreen`/`sprite` (original-live references replayed offline) | Unused draw modes are refused precisely; live replacement is not implemented | REUSE |
| Buffers, vertex layouts, indexed and in-place updates | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/buffers/` | `renderer/gl/backend.c`, `renderer/workload.mm` | Qualified ordered cases | Complete for the admitted contract | REUSE |
| Textures, samplers, declared mip levels | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/textures/`, `_GfxGenerateMipMaps` dossier | `renderer/gl/backend.c` | Qualified ordered cases; per-level upload | Mip **generation** is absent; `_GfxGenerateMipMaps` is recorded unreachable in the pinned binary, so restoring it would be speculative | RETIRE (generation) |
| Shader compilation, linking, reflection and uniforms; GLSL→MSL translation | `23e8b99c`: `automation/gfx_shader_translate.py` | `tools/shader_translate.py`, `renderer/gl/backend.c`, `renderer/metal/shaders.metal` | 15 of 17 authentic programs translate (`e0b-shader-discovery.md`) | Translation is shared; the exact `BuildGLSL` compiler input remains unproven | REUSE |
| Render targets, framebuffer operations, target-backed sampling | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/` | `renderer/gl/backend.c` | Qualified ordered cases; RGB8 terrain attachment | Framebuffer→texture transfer / resolve has no admitted operation; historical resolve was a no-op plus a GL-row sampling shadow | UNRESOLVED |
| Resource lifetime (create, destroy, update, non-recycled identity) | `23e8b99c`: `analysis/reconstruction/gfx-semantic/v1/buffers/` | `renderer/gl/backend.c`, `renderer/live/metal_live_adapter.mm` | Qualified ordered cases and native controls | Complete for the admitted contract | REUSE |
| Presentation | `23e8b99c`: `renderer/integration/eu4_gfx_entries.def` present/swap rows | `_GfxPresent` remains a guarded boundary; no GL swap implementation | Historical Metal presentation only; no GL swap evidence located | Faithful GL presentation is entirely absent; must be reconstructed, not recovered | UNRESOLVED |
| Original-GL acquisition observer → canonical workload | `23e8b99c`: `benchmark/eu4_gfx_gl_interpose.c` | `tools/capture/gl_interpose.mm`, `gl_observation.{c,h}`, `gl_serialize.mm` | Original-live `offscreen-isolated-capture`; qualified | Resolve/blob source provenance is unsettled in the historical observer | REUSE |

### C. Metal

| Capability | Historical source | Current owner | Historical evidence / scope | Current applicability and missing capability | Disposition |
| --- | --- | --- | --- | --- | --- |
| Exclusive live initialization, layer adoption, default state | `23e8b99c`: `renderer/integration/eu4_gfx_init.mm`, `eu4_metal_boot*.c` | `renderer/live/eu4_metal_live.mm`, `renderer/engine/gfx_init_metal.*` | Metal-live candidate acceptance (E.3a) | Preserved; no OpenGL fallback or interoperation | REUSE |
| Engine-originated clear through the Metal backend (integration checkpoint) | Historical clear entry in `eu4_gfx_entries.def` | `renderer/live/metal_live_adapter.mm`, `renderer/adapter_metal_common.mm` | Metal-live candidate E.3b `dsh-metal-08_85t3f`, artifact `31fbbc9b`; image `f76f6c89` | Accepted integration scope only; no causal draw, no presentation | REUSE |
| Buffer lifecycle (create, update, multi-range, destroy, borrowed lookup) | `23e8b99c`: `renderer/metal/eu4_gfx_buffers.mm` (908 lines) | `renderer/metal/backend.mm`, `renderer/live/metal_live_adapter.mm` | M6/M7 offline replay; Metal-live candidate execution in its own artifacts; not original equivalence | Current backend owns the canonical lifecycle; historical thread-bound registry is superseded | KNOWLEDGE |
| Texture lifecycle (cubemap, S3TC/BC, render-target companion, updates) | `23e8b99c`: `renderer/metal/eu4_gfx_texture.mm` (1,368 lines) | `renderer/metal/backend.mm` | M6/M7 captured frames; Metal-live candidate execution in its own artifacts; not equivalence. Format map at `eu4_gfx_texture.mm`: `compressed_block_bytes` (DXT1 8 bytes, DXT3/DXT5 16) and `compressed_pixel_format` (BC1/BC2/BC3 and sRGB variants); replay adds the DXT1-RGB (0x83F0) decode policy because Metal has no BC1 RGB format | Current backend admits BC3 but not the full historical format map; DXT1-RGB handling is a candidate only when a reached workload needs it | SELECTIVE PORT (A4/A5 capability, demand-driven) |
| Shader translation, reflection and admission | `23e8b99c`: `automation/gfx_shader_translate.py`, `renderer/metal/eu4_gfx_shader.mm` | `tools/shader_translate.py`, `renderer/metal/backend.mm` | 15 of 17 authentic programs; historical live translation | Translation is reused; historical source-substring/hash admission is not | REUSE translation / RETIRE admission |
| Resource binding and draw encoders (Simple, Sprite, semantic dispatch) | `23e8b99c`: `renderer/metal/eu4_gfx_generic_draw.mm` (2,638), `eu4_gfx_simple_draw.mm`, `eu4_gfx_sprite_draw.mm` | `renderer/metal/backend.mm`, canonical workload and engine seam | M4/M5 offline replay; Metal-live candidate execution in its own artifacts | The typed workload and one backend now own binding and draw semantics; restoring the encoders would create a second renderer | RETIRE |
| Clear | `23e8b99c`: clear entry | `renderer/metal/backend.mm`, `renderer/engine/gfx_clear.cpp` | Qualified `ordered-metal`, incremental lifecycle | Complete for admitted clears | REUSE |
| Resolve / framebuffer transfer | `23e8b99c`: `_GfxResolve` as `noop` in `renderer/integration/eu4_gfx_entries.def`; GL-row sampling shadow in `eu4_gfx_texture.mm` | **absent** | Historical Metal-live candidate execution of a no-op only; no MSAA observation | Not established: a real resolve requires a new authentic observation before implementation | UNRESOLVED |
| Presentation and frame continuity | `23e8b99c`: `renderer/integration/eu4_metal_boot.m` `present(layer, incoming, passed, window_flags)` (drawable at `:263`, blit copy at `:297–311`, `presentDrawable` at `:312`); `renderer/integration/eu4_metal_geometry_view.m` `-[EU4MetalChildView syncDrawableGeometry]` (backing-size/drawable-size reconciliation) | **absent** (E.3c) | M4 drawable/presentation gates recorded; M6 `presented=true` starts; no exact live frame equivalence | Missing capability. Recover only the drawable acquisition, blit and presentation ordering, drawable-size reconciliation and completion/lifetime handling. Do **not** recover `eu4_metal_boot_on_create`, `boot_window`, `eu4_metal_boot_on_swap/context/glew`, `eu4_metal_ensure_visible`, the window diagnostics, AppKit child-view ownership or the synthetic clear. The ~300–500 LOC estimate is provisional and not an A2 requirement. | SELECTIVE PORT (A4/A5 capability, demand-driven) |
| Live integration harness (entry table, draw route, shadow bridge, checkpoint) | `23e8b99c`: `renderer/integration/eu4_gfx_entries.def` (44 entries), `eu4_gfx_draw_route.mm`, `eu4_gfx_shadow_bridge.mm` | `renderer/live/eu4_metal_live.mm` (narrower 8-replacement shim plus guards) | Metal-live candidate E.3a/E.3b | Historical interception model is superseded; only the replacement techniques are knowledge | RETIRE implementation |
| Offline frame replay core | `23e8b99c`: `renderer/metal/eu4_gfx_frame_replay.mm` (7,115 lines) | `renderer/metal/backend.mm`, `renderer/adapter_metal.mm`, `renderer/adapter_metal_common.mm` | M6 326/326 events; M7 prefix `[0,0]` | Duplicate replay engine; do not restore | RETIRE implementation |
| Historical live Metal evidence (M4 drawable/present; M5 sprite; M6 menu frame; M7 first divergence) | `23e8b99c`: `analysis/m4/`, `analysis/m5/`, `analysis/m6/`, `analysis/m7/`; retained collections | `docs/evidence.md` governs retention | Original-live observations (M4/M5 isolated draws), offline replay and Metal-live candidate executions in their own artifacts; see [evidence.md](../evidence.md#retained-original-collections) | Knowledge and regression references; none establishes current Metal equivalence | KNOWLEDGE |

### D. Scientific infrastructure

| Capability | Historical source | Current owner | Historical evidence / scope | Current state | Disposition |
| --- | --- | --- | --- | --- | --- |
| Original live rendering acquisition (interposer, state/resource observation, serialization) | `23e8b99c`: `benchmark/eu4_gfx_gl_interpose.c`, `tools/capture/` | `tools/capture/`, `tools/original_process.py` | Original-live `offscreen-isolated-capture`; qualified | Implemented and demonstrated on the loading-screen path | REUSE |
| Native original-function tracing | `23e8b99c`: `oracle/`, `analysis/reconstruction/_GfxSetConstantBuffer/` | `tools/trace.py`, `tools/trace/function_trace.py` | Six authentic `_GfxSetConstantBuffer` observations | Implemented; operator-bound launches only | REUSE |
| Emulated original execution | `23e8b99c`: `automation/`, Ghidra scripts | `tools/emulate.py`, `tools/ghidra/` | 414-row corpus; force-wireframe control | Implemented; supplementary tier only | REUSE |
| Function differential | `23e8b99c`: oracle differential | `tools/function_differential.py`, `validation/function_compare.py`, `renderer/engine/function_experiments.py` | Authentic differential `agree`/`complete` | Implemented for two functions; this is the CPU-side comparison owner to extend for live | REUSE |
| Pixel and ordered-observation comparison | `23e8b99c`: analysis comparisons | `tools/compare.py` | Exact single image and ordered manifests; screened by qualification | Implemented; reuse for live O/G/M rather than a new framework | REUSE |
| Shader translation | `23e8b99c`: `automation/gfx_shader_translate.py` | `tools/shader_translate.py` | 15/17 authentic programs | Implemented; offline preparation only | REUSE |
| Independent qualification | `23e8b99c`: historical qualification | `validation/` | Current receipt `stage-e3b-v-5aa9c4b1`, validator `951c4e45` | Implemented; 14 mandatory cases | REUSE |
| Historical `oracle/` recorder/certify/replay stack | `23e8b99c`: `oracle/` | current `tools/emulate.py`, `tools/function_differential.py`, `validation/` | Historical evidence only | Duplicate replay engine and certificate workflow; not restored | RETIRE |
| Per-function campaign wrappers (case identity as execution boundary) | `23e8b99c`: `campaigns/`, `research/r4-faithful-opengl` | none | Historical experiment only | Violates functionality-driven development; not restored | RETIRE |

### E. Autonomous operation

| Capability | Current owner | Verified state | Smallest missing capability |
| --- | --- | --- | --- |
| Native scientific tool dispatch (research, emulate, replay, compare, translate, inspect, capture, qualify, trace, function compare) | `dsh/plugin/tools.js` mapping to `tools/` CLIs | Implemented; 10 DSH integration tests pass | Nothing for the existing operations |
| Model continuation, sessions, goals, checkpoints | DSH runtime + `dsh/run.py`, `dsh/plugin/session.js` | Implemented; bounded session and per-round Git checkpoint | Nothing; do not build a parallel runtime |
| Candidate artifact admission across rebuild cycles | `dsh/run.py` `--live-capture-lib` / `--live-capture-mode`; `tools/capture.py` `_acquire` | **Confirmed limitation**: the operator binding fixes one capture mode and one `(library path, SHA-256)` at launch; a rebuilt library or a second configuration is refused | Per-run candidate binding and multiple authorized execution configurations (A1) |
| Multiple live execution configurations (O, G, M) | `tools/capture.py`, `renderer/live/` | Only original capture (`gl`) and exclusive Metal (`metal-live`) exist; **no live reconstructed-GL configuration** | A minimal live GL replacement and its admission (A2) |
| Live process ownership, display isolation, settings restoration | `tools/original_process.py`, `automation/gfx_display.py` (pinned) | Demonstrated by E.3a/E.3b authentic runs | Reuse for O/G/M; no new ownership mechanism |
| Evidence discovery and inspection | `tools/evidence.py`, `tools/workload_view.py` | Implemented; protected read isolation is **not** established (operator-accepted limitation) | Nothing mandatory |
| Autonomous shader preparation | `tools/shader_translate.py`; `tools/capture.py` `_verify_association_closure`; native program parser/admission | Translator, closure verification and runtime admission exist; **no maintained association builder** (historical `build_association.py` retired). The procedure is documented in [E.0b](renderer/e0b-shader-discovery.md#research-work-order-loading-screen-shader-association) | Documented one-off preparation from translator output, observation report and digests; add a bounded operation only if it recurs (A5). This blocks unattended arbitrary shader-dependent Metal advancement, not A1 or a CPU-side pilot. |
| Autonomous migration | — | No autonomous migration session has occurred | A1–A5 handover plan |

### Required validation and priority

The tables record the capability, source, current owner, evidence scope,
applicability/missing functionality and disposition. This table records the two
remaining fields for every row that needs further work. A **REUSE** disposition
preserves valid existing evidence and does not require repeating an existing
valid experiment; it does **not** waive the evidence needed for a stronger
live-equivalence claim. **RETIRE** rows require none.

| Capability | Required validation before any stronger claim | Priority |
| --- | --- | --- |
| `_GfxSetConstantBuffer` live replacement | O/G effect equality on the observed callers, a negative control, a control showing the replacement does not call the original, **and additional O/M or G/M proof that M executes the reconstructed implementation** before full migration acceptance | A4 pilot |
| Historical ABI harness | Optional: only if it supplies distinct evidence beyond the existing ABI adapter and native controls; investigate its slot-index assertion first | Optional / later |
| `_GfxForceWireframe` | Caller liveness and reaching ABI evidence | Later |
| Live `_GfxDraw` interception | Reached `_GfxDraw` boundary and O/G comparison on the same input | A2b–A4 |
| GL context/resource ownership in G | Demonstrate the engine's CGL context and object names are reused, with no competing context | A2b |
| GL live state, draw, clear, buffers | Ordered O/G observations with established input correspondence | A2b–A3b |
| Mip generation and full-chain sampling | A reached authentic mip-generation or sampling boundary; `_GfxGenerateMipMaps` is recorded unreachable | Later |
| Framebuffer transfer / resolve | New authentic MSAA or resolve observation; the historical no-op is not evidence | Later |
| GL presentation | New authentic GL presentation observation | Later |
| Compressed texture formats | A reached workload containing the format and exact evidence; do not expand from an inventory alone | A4/A5 capability |
| Metal presentation and frame continuity | Bounded live run with drawable size, presentation after an authentic clear/draw and window-server observation | A4/A5 capability (pull forward only as required) |
| Metal live draw binding | Reached draw and O/M comparison on the same input | A2b / A4 |
| G/M function-observation producer | Schema-compatible records that join the existing comparator | A3a |
| Per-run candidate admission | Admission controls plus one bounded live capture after the change | A1 |
| Cross-configuration observation manifest | A crafted divergence/omission is detected and the workload identity joins O/G/M | A3b |
| Next capability after E.3b | New authentic evidence of the `_Gfx*` boundary reached after the loading-screen clear | A4 (requires authorization) |

### F. Evidence classification (do not collapse these tiers)

| Claim | Strongest retained tier | Does **not** establish |
| --- | --- | --- |
| E.3b loading-screen clear / checkpoint | **Metal-live** candidate (reconstructed Metal inside authentic EU4) | equivalence to the original GL behaviour, draw correctness, shader execution, mip-chain sampling, presentation |
| Metal clear image matches the historical first-clear image | Metal-live candidate comparison | causality, source/semantic equivalence, equivalence to original GL behaviour |
| 414-row constant-buffer differential | original emulation | authentic original-session behaviour (the 64 transcripts are unavailable) |
| `offscreen`/`sprite` exact cases | offline replay over original-live references | live reconstructed GL or live Metal equivalence |
| `synthetic-gl` exact case | synthetic | any original EU4 behaviour |
| M4/M5/M6/M7 historical frames | original-live observations + offline replay; Metal-live candidate in their own artifacts | current backend equivalence; M5 composed live pixels were false, M6 used a region/tolerance policy, M7 prefix was `[0,0]` |
| Historical Metal draw/texture/replay implementations | implementation exists; Metal-live candidate execution in its own artifact | that the current backend reproduces their semantics |
| `_GfxForceWireframe` | static | caller liveness or execution |

### G. Unknowns and negative findings

- `_GfxResolve` was a **no-op** in the historical live table, with a GL-row
  sampling shadow for target textures. No MSAA or resolve observation was
  located. A real resolve must not be inferred from the no-op.
- Historical live Metal never established exact live-frame equivalence with the
  original: M4 recorded a window-server difference (1.311/255), M5 recorded
  `live_pixels_qualified=false`, M6 applied a region policy, M7's exact prefix
  was `[0,0]`.
- The historical `BuildGLSL` effective compiler input is unproven; the current
  translator refuses programs 262 and 346 rather than guessing.
- The historical full-frame OpenGL residual (18,603 pixels / max 231) is
  unresolved and remains the next localization target.
- DXT1-RGB, R32F textures and BC1/BC2 were handled in the historical Metal
  texture map; the current backend refuses what it cannot prove. Recovery must
  be driven by a reached authentic boundary, not by format inventory alone.
- No historical GL presentation implementation was located; GL presentation is
  reconstructed work, not recovered work.
- The `stable`/producer-held historical collections listed as unavailable in
  [evidence.md](../evidence.md#not-retained) remain unavailable and are not
  prerequisites for A1–A4.
- This recovery audit does not establish that every historical file or symbol
  is accounted for. It establishes dispositions for the capability families
  listed above; historical experiment code outside those families remains
  unassessed and must not be imported by default.
