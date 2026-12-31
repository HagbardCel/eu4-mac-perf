# Live Renderer Seams Reference

Use exact symbol matches to open the function that owns the current effect. For example, search for `eu4_metal_live_link_shader` to locate live link dispatch and `metal_incremental_create_program` to locate compilation and Metal ownership. Use the active dossier to select the observation before opening related seams.

## 1. Canonical Workload & Backend Types

### `renderer/workload.h`
- **`Eu4Status`:** `EU4_OK`, `EU4_UNSUPPORTED`, `EU4_INVALID_INPUT`, `EU4_EXECUTION_ERROR`.
- **Sentinels:** `EU4_NO_BUFFER`, `EU4_NO_TARGET`, `EU4_NO_PROGRAM`, `EU4_NO_TEXTURE_INDEX` (`UINT32_MAX`); `EU4_NAME_CAP = 64`, `EU4_HASH_CAP = 65`.
- **`Eu4Operation`** (`kind` + `value` union): `EU4_OP_DRAW` (`draw`), `EU4_OP_CLEAR` (`clear`), `EU4_OP_BUFFER_UPDATE/DESTROY/RECREATE`, `EU4_OP_TEXTURE_UPDATE/DESTROY/RECREATE`, `EU4_OP_FRAME`.
- **`Eu4DrawOperation`:** `target`, `program`, `Eu4Draw draw`, `Eu4State state`, `attributes`/`attribute_count`, `uniforms`/`uniform_count`, `samplers`/`sampler_count`, `texture_bindings`/`texture_binding_count`.
- **`Eu4Draw`:** `mode`, `first`, `count`, `indexed`, `index_type`, `index_buffer`, `index_offset`, `base_vertex`, `instance_count`.
- **`Eu4State`:** `blend`, `blend_{src,dst,eq}_{rgb,alpha}`, `color_mask[4]`, `depth_test`, `depth_func`, `depth_write`, `depth_range[2]`, `stencil_test`, `stencil_{func,ref,value_mask,fail,zfail,zpass,write_mask}`, `cull`, `cull_mode`, `front_face`, `polygon_mode_{front,back}`, `polygon_offset_{fill,factor,units}`, `alpha_test`, `alpha_func`, `alpha_ref`, `scissor`, `scissor_box[4]`, `viewport[4]`, `dither`, `multisample`, `framebuffer_srgb`, `logic_op`, `logic_mode`, `gl_captured`.
- **`Eu4Attribute`:** `location`, `name[64]`, `enabled`, `normalized`, `integer`, `components`, `gl_type`, `stride`, `offset`, `divisor`, `buffer_index`, `constant`, `constant_value[4]`.
- **`Eu4Uniform`:** `name[64]`, `scalar` (`EU4_UNIFORM_FLOAT/INT/UINT/BOOL`), `rows`, `columns`, `elements`, `Eu4Bytes data`.
- **`Eu4SamplerState`:** `min_filter`, `mag_filter`, `wrap_{s,t,r}`, `min_lod`, `max_lod`, `lod_bias`, `compare_mode`, `compare_func`, `anisotropy`, `gl_sampler_captured`.
- **`Eu4TextureBinding`:** `unit`, `texture_index`, `Eu4SamplerState sampler`. **`Eu4SamplerBinding`:** `name[64]`, `unit`.

### `renderer/metal/backend.h` & `backend.mm`
- Bounds: `EU4_METAL_MAX_BUFFER_INDEX = 30`, `EU4_METAL_MAX_SAMPLER_INDEX = 15`, `EU4_METAL_UNIFORM_BINDING = 30`.
- **`Eu4MetalProgram`:** `vertex`/`fragment` (`Eu4Bytes`), `{vertex,fragment}_{entry,identity}`, `Eu4MetalAttribute attributes[31]` (`name`, `components`; `0` = unused), `Eu4MetalSampler samplers[16]` (`name`, `stages`, `cube`, `flip_v`; empty `name` = unused), `const Eu4MetalUniform *uniforms` / `uniform_count` (`name`, `components`, `stages`, `offset`, `array_length`, `captured_elements`), `uniform_binding`.
- Incremental entry points (called by `metal_live_adapter.mm`): `metal_prepare_incremental`, `metal_incremental_create_{buffer,texture,program,target}`, `metal_incremental_destroy_target`, `metal_incremental_{execute,complete}`, `metal_incremental_resolve_texture` (blits full-height single-sample target colour storage into a live render-target texture level zero and marks the destination colour defined).
- Admission and reflection use `check_supported_state`, `check_target_supported`, `validate_program_metadata`, `check_program_workload`, `compile_functions` and `check_reflection`.
- Binding and pipeline preparation use `pack_uniforms`, `validate_sampler_descriptor`, `assign_vertex_bindings`, `prepare_pipeline` and `prepare_draw`.
- Follow `check_operation` for admission, `execute_draw`, `execute_clear_op` and `execute_update` for ordered work, and `metal_prepare_readback` for observation.

### `renderer/metal/shader_translate.h` & `shader_translate.mm`
- Native live GLSL 1.20 → MSL translator (`glslang` + `SPIRV-Cross`): `eu4_shader_translate_program`, `eu4_translated_program`, `eu4_translated_program_set_identity`, `eu4_translated_program_free`.
- Target-backed orientation (`flip_v_units`) rewrites direct sampler calls and propagates a boolean orientation argument through `sampler2D` function parameters using the bounded contract mirrored from `tools/shader_translate.py`; unprovable sampler provenance is refused.

## 2. Live Metal Adapter (`renderer/live/metal_live_adapter.h` / `.mm`)

- Lifecycle and targets use `eu4_live_metal_adopt`, `eu4_live_metal_shutdown`, `eu4_live_metal_settings_walk` and `eu4_live_metal_default_target`.
- Locate owned buffers and textures through `eu4_live_metal_lookup_buffer` and `eu4_live_metal_lookup_sampleable_texture`; texture teardown uses `eu4_live_metal_destroy_texture` (submits `EU4_OP_TEXTURE_DESTROY`, erases the record and clears matching bindings/fallback). Render-target textures are created through `eu4_live_metal_create_render_target_texture` (sampleable `metal_incremental_create_target`, target registry record; backend supports single-sample R32F and RGBA8 targets); `eu4_live_metal_render_target_index` resolves an engine target header to its registered backend target index for `_GfxSetRenderTarget` and later target-aware operations.
- Follow shader records from `eu4_live_metal_reserve_shader` through `eu4_live_metal_shader_add_stage`, `eu4_live_metal_shader_set_attributes`, `eu4_live_metal_match_prepared`, `eu4_live_metal_shader_translate_link`, `eu4_live_metal_shader_link`, and `eu4_live_metal_shader_oriented_program` (bitmask-keyed flip-V program variants cached per shader record); `eu4_live_metal_texture_is_target_backed(adapter, texture_index)` identifies sampled render-target storage for the draw-seam orientation mask.
- Per-adapter retained uniform storage is per shader record (shared across flip-V program variants) via `eu4_live_metal_retained_uniforms_for_program(adapter, shader, program_index)`; each record holds `GfxRetainedUniforms` with up to six active uniform-slot snapshots (`kGfxDrawMaxUniformSlots=6`, 64 vec4s / 1024 bytes per slot). The draw seam (`renderer/engine/gfx_draw.hpp`) accepts optional `vertex_streams[4]` (all four engine vertex slots), `uniform_bindings[kGfxDrawMaxUniformSlots]`, and up to `kGfxDrawMaxSamplers=16` sampler/texture bindings; indexed draws carry `indexed/index_buffer/base_vertex` and read master `+0x68` for count fallback. Adapter index-buffer binding is exposed by `eu4_live_metal_bind_index_buffer` / `eu4_live_metal_bound_index_buffer` (0-based canonical indices supported, including index 0). Sprite draw completion, projected texture binding, and the font `_GfxDraw` frontier are recorded in [`_GfxDraw.md`](../gfx/draw/_GfxDraw.md#sprite-draw-completion-2026-12-20) and [`_GfxSetTextures.md`](../gfx/textures/_GfxSetTextures.md#projected-base-level-texture-binding-completion-2026-12-20); indexed draw completion is in [`_GfxDrawIndexed.md`](../gfx/draw/_GfxDrawIndexed.md#round-13-ogm-capability-completion-2026-12-21); target-backed orientation, anisotropy, and `_GfxResolve` continuation are in [`_GfxDraw.md`](../gfx/draw/_GfxDraw.md#round-14-target-backed-orientation-continuation-2026-12-21) and [`_GfxResolve.md`](../gfx/textures/_GfxResolve.md).
- Submission and observation use `eu4_live_metal_submit_op`, `eu4_live_metal_checkpoint_readback` and `eu4_live_metal_commit_pending`.

## 3. Live Shims & Site Tables

### `renderer/live/eu4_metal_live.mm`

- Look up the original symbol in `kSites` for the installed replacement, or in `EU4_GUARD_SITES` for a guarded boundary. Inspect `stop_ex` and `write_report_locked` for recorded refusal and report behavior.
- Follow `wrapper_init` and `require_active_master` for ownership, `decode_attribute_layout` for link inputs, and `eu4_metal_live_initialize_texture` for image descriptors.
- To replace a guard, update its existing site and verify actual dispatch:
  1. Export `extern "C" __attribute__((visibility("default"))) <ret> eu4_metal_live_<name>(...)`.
  2. Remove its `X(guard_..., ...)` line from `EU4_GUARD_SITES(X)`.
  3. Add its `{rva, "_Gfx...", patch_len, prologue, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_<name>)}` entry in `kSites`.
  4. Update the expected guard/replacement counts in `validation/live_host.mm` (`site_table_guards_and_hardening`) and rebuild both architectures.

### `renderer/live/eu4_gl_live.cpp`
- Export `extern "C" __attribute__((visibility("default"))) <ret> eu4_gl_live_<name>(...)` using `eu4_live_range_readable` and engine helpers under `renderer/engine/` (36 registered `site` entries covering init/state/buffer/shader/sampler/texture/render-target/clear/draw/present/resolve, including `add_vertex_shader`, `add_pixel_shader`, `destroy_vertex_buffer`, `on_reset_master_context`, `reset`, `shutdown`, `set_viewport`, `create_vertex_buffer`, `create_shader`, and `create_sampler`).
- Add the one source row to `EU4_GL_LIVE_SITES`; its live and shadow wrappers, entry/hook RVAs, and both embedded selector indexes are derived from that row.
- Invoke via `eu4_trace` with `mode: "gl-live"`, `site: "<site>"`, `replacement: "eu4_gl_live_<name>"`. Use `site: "all"` for cumulative dispatch, and cite the trace for each exercised site claimed.

### Live shadow outer loop (`renderer/live/eu4_gl_shadow.cpp`, `gl_live_sites.h`, `gl_live_runtime.h`, `live_patch.{h,cpp}`)

- **Mode and launch.** `mode: "gl-shadow"` requests the complete registered
  G-site selection derived from `renderer/live/gl_live_sites.h`. The trusted
  launcher sets `EU4_GL_LIVE_SITE=all` and `EU4_GL_SHADOW=1`; DSH authorization
  is explicit (`--live-gl-shadow` with `--live-candidate-gl`), preserving the
  previous `gl`/`gl-live` binding semantics. The request, candidate snapshot,
  selection limits (`duration_ms`, `max_bytes`) and launch receipt retain the
  mode, inventory, candidate identity and observer identity.
- **Patch transaction.** `Eu4LiveSite` kind `shadow` installs an entry detour
  and retains a relocated-original trampoline (`eu4_patch_original`). The
  supported prefixes are complete, explicitly decoded position-independent
  instruction sequences; operand bytes are never interpreted as branch
  opcodes. Leads with a verified null guard hook after the guard so the
  relocated prefix has no relative branch. The patcher rejects branch, call,
  RIP-relative or unsupported/incomplete prefixes before any write, allocates
  the trampoline RX, verifies both mappings and rolls back all slots on
  failure.
- **Dispatch and attribution.** Each shadow wrapper records the caller,
  thread, invocation, parent nesting, full-width typed arguments, consumed
  input digests and return value, runs the original body once through the
  trampoline, then executes the reconstructed body in an independent legacy
  CGL context with its own offscreen drawable. Preparation failures, missing
  producers, callable missing-boundary stubs, actual reconstructed dispatches
  and dispatch failures are separate per-selector counters; a missing producer
  or callable stub never manufactures a failed G dispatch. One checked
  context-switch helper restores the original context on every return;
  restoration or original-master isolation failure publishes evidence and
  terminates the process rather than returning to O under compromised state.
  Reconstructed refusal/error paths throw `Eu4GlLiveFailure` through the shared
  `gl_live_runtime.h` transport.
- **State and resources.** The shadow owns an independently initialized master
  whose self-pointer and every consequential pointer are rebased to shadow
  identities. The initial master and the external inputs owned by unshadowed
  setters (primitive token, constant-buffer lengths and dirty byte, wireframe
  byte) are classified explicitly; renderer-produced snapshots, bindings and
  dirty state must come from G's own dispatch. Default blend/depth/raster
  states created by the unshadowed initialization path are produced through the
  shared backend-independent `gfx_state` rules and mapped to the coincident O
  default objects; a genuinely absent producer remains a `missing_producer`
  discrepancy. It owns independent state, shader (attribute storage owned and
  freed exactly once by the shader lifecycle), texture, render-target,
  vertex/index-buffer, constant-buffer and sampler objects, G-side GL names,
  index-buffer count/cache and a default framebuffer matching the observed
  drawable extent, format, observed encoding, depth/stencil precision and
  samples. Drawable samples are normalized zero-to-one for single-sample
  witnesses and the drawable is re-observed on extent changes and
  presentations. Shared constant-buffer aliases are allocated to the maximum
  required extent across all slots before any slot is rebound. Allocations are
  matched by address through creation, destruction and recycled-address
  replacement. Vertex/index buffers, uploaded textures and resolve destinations
  are read back through the existing GL readback owners (the shared MSAA
  resolve and state-preservation helper in `renderer/gl/readback.h`) and
  compared O/G before later mutation; allocation-only and partial updates
  compare only defined storage. Completed presentations pair one observing O
  frame with the active engine-present invocation, actual context, thread and
  drawable; unrelated flushes are excluded from comparison accounting and
  ambiguous correspondence produces an incomplete result. The first issue
  stops further G work while O continues to the next completed presentation.
- **Missing-boundary disposition.** The authoritative registration table in
  `gl_live_sites.h` owns the 36 live registrations and the harness boundaries.
  Six established-ABI boundaries are callable missing stubs that execute O once
  and report `missing_implementation` without claiming a G dispatch:
  `_GfxDestroyIndexBuffer`, `_GfxGenerateMipMaps`, `_GfxSetScissorRectangle`,
  `_GfxDrawIndexedInstanced`, `_GfxDraw2dLines` and
  `_GfxUpdateVertexBufferMultiple`. Four ABI-uncertain dependencies fail closed
  as `incomplete` (`unsupported_dependency`) gates:
  `_GfxUpdateTextureRectangle`, `_GfxWriteScreenshot`,
  `_GfxWriteTextureAsTGA` and `_GfxGetTextureBuffer`.
  `_GfxInitializeRenderTargetTexture` and `_GfxResolveTexture` are internal
  callees of shadowed parent bodies and are not separate dispatch sites. Live
  mode installs only the replacement registrations.
- **Observation report.** `observation.json["gl_shadow"]` records the committed
  hook coverage, per-selector reached/nested/dispatch/dispatch-failure/
  preparation-failure/missing-producer/unimplemented counts, first call
  identity, `max_invocation`, presentation counts and ordered
  `observed_invocations`, earliest issue (kind, selector, entry, invocation,
  parent, thread, caller, reason, six full-width arguments, consumed input
  digests and expected/actual effect), bounded elapsed/retained limits with
  exact retained-byte accounting, optional retained O frame (plus the paired G
  frame on a frame discrepancy) carrying `presentation_invocation`, and
  outcome (`discrepancy`, `clean_coverage` or `incomplete`). The ordinary
  capture observer records bounded O submission summaries while excluding
  shadow-context GL calls, and classifies unsupported or immediate-mode
  operations instead of silently bypassing them.
- **Authentic Phase 0 result (2026-12-31, clean `6da59c2b`).** Acquisition
  `dsh-gl-ohuax1n7` re-ran the pinned executable from initialization with the
  pinned save after the review corrections. All 46 hooks installed; 22
  selectors were reached across 105 calls with 101 dispatches (one failure),
  and G executed through the observed startup route to `_GfxPresent`
  invocation 105. The first issue is a verified `frame_divergence`
  with exact presentation correspondence: O frame `69d41a88…`, paired G frame
  `1de26c7a…`, 239 differing UI-region pixels, one present dispatch and one
  dispatch failure. The acquisition `discrepancy` is accepted by the verifier;
  the earlier `dsh-gl-09jv3dov` default-state issue is superseded.
- **Controls.** Python mode/request/admission/verification controls live in
  `tests/test_capture.py::ShadowCaptureTests`; native trampoline, all 46-prefix
  installation, default-state production, constant-buffer aliases, recycled
  lifecycle, single-sample presentation, missing-boundary attribution and
  terminal isolation/restoration controls live in
  `validation/live_host.mm::control_patch_transaction` and
  `control_shadow_execution_controls`. `tools.candidate.gl_shadow_hooks`
  validates the committed hook record against the compiled
  `__TEXT,__eu4_gl_shadow` index, while `verify_snapshot` checks each live
  wrapper identity against its authoritative live registration and each
  harness boundary against the pinned inventory.
## 4. Live Differential Contract (`validation/function_compare.py`)

- Add `native_<name>(observation, request)` calling `_admitted_invocation(observation)` and `_native_region(observation, phase, name, size)` (34 registered `LIVE_CONTRACTS` entries).
- Add `compare_<name>(reference, candidate)` calling `_normalized_live_pair(reference, candidate, FUNC, ENTRY, native_<name>)`.
- Register `ENTRY: compare_<name>` in `LIVE_CONTRACTS`. Keep GL↔GL byte-exact; whenever cross-Metal comparison normalizes backend-local resource IDs or known struct padding, report the exact excluded byte offsets in `_disposition(..., excluded)` rather than `()`.
- `_normalized_live_pair` automatically supports explicit `reference_invocation` / `candidate_invocation` pairing (for post-init calls shifted because M replaces `_GfxInit`) while still enforcing identical `caller_rva`, `executable_sha256`, identity, and provenance.
- Add positive and negative contract tests (exact, divergent, incomparable/unsupported, malformed) in `tests/test_trace.py`.
