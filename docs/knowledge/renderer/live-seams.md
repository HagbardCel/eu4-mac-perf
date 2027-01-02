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

### Scenario record and replay

A shadow run writes `scenario.bin` beside its observation and keeps it only
when it ends in an issue. The record format is declared in
`renderer/live/shadow_contract.h`.

- **Recorded.** Per top-level call: invocation, site, thread, caller and
  arguments; every range an adapter validates through
  `eu4_live_range_readable`, before and after the original; the return value;
  and what was observed from the original context (buffers, texture levels,
  scissor, draw targets, drawable, sRGB, the engine state snapshots and the
  presentation digest). Payloads are stored as 4 KiB chunks, each kept once.
  Nested calls are part of their parent's recorded effects. The G body's own
  reads are not recorded; constants of the engine image (the attribute name
  formats of `link_shader`, for one) come from the pinned executable's `__TEXT`,
  which replay verifies and loads.
- **Limits.** The scenario counts against `max_bytes`. A run that cannot record
  is incomplete (`shadow_scenario_byte_limit` or `shadow_scenario_unrecorded`),
  and the observer writes bytes per record kind to `game.stderr`. Recording
  stops at the first issue. A scenario that fails to close leaves the run
  incomplete.
  The game's thread only copies each record; a serial queue, 16 batches of
  16 MB deep, computes the chunk digests in parallel and writes them in order.
  The in-game situation records 1.5 GB up to its first missing function and
  2.7–3.3 GB in a full `duration_ms` of 105,000, paused or running (mostly input
  ranges and texture readbacks), so it needs a `max_bytes` above that, up to
  8 GiB.
- **Completeness.** Verification and replay require the recorded calls to end at
  the first issue and to match the observation's `top_level_sha256`, which the
  observer takes over (invocation, site) of every top-level call in order,
  including those of folded frames.
- **Order.** Live runs of the pinned situation make the same 47,855 calls up to
  the missing `_GfxDraw2dLines`, equally many per function, but not in one fixed
  order. In `dsh-gl-ys1pruvt` one `update_vertex_buffer` call comes earlier during
  loading than in `dsh-gl-jte9tt3a`, which shifts the calls up to its other place
  by one position (333 positions hold another function). A scenario is therefore
  checked only against its own observation, never against another run's digest.
- **Format.** `EU4SCN2`; the digit is raised with any layout change, and an older
  scenario is refused by name. Presentation and draw target records both carry
  width and height. An original that could not be read leaves no value.
- **What runs.** Replay copies the host, library, scenario and executable into a
  private directory, verifies the copies and runs those, so the reported digests
  name what ran. Copies are APFS clones where the volume allows it.
  The library must share the host's replay callback. One built before
  `13c67084` reports a missing observation although the recording is intact;
  use a current build.
- **Original observations.** A replay never falls back to its stand-in context.
  A value that an adapter asks for and the recording lacks, one of the wrong
  size, and one that a call left unused each give `incomplete`. This includes
  whether the original's drawable was queried again. Only an issue other than
  the recorded one may leave values unused, as it can cut its call short; it
  stays `different`.
- **Replay.** `python3.14 -m tools.replay --scenario <acquisition> --library
  <shadow library> --out <dir>` verifies the scenario and runs
  `eu4-scenario-host` up to a given last call, by default the recorded one. It maps the recorded addresses, loads the library,
  answers for the observer and the originals and calls the same shadow entries.
  Its 1.75 GB zero-fill reserve, linked without ASLR, covers the engine image
  and nearby allocations. The host exits 75 for an occupied address, which is
  tried again in up to eight new processes under one deadline and then reported
  `incomplete`. Every other exit, including the library's own exit 3 after an
  isolation or restoration failure, ends the replay.
- **The original as reference.** A wrong GL call has no recorded effect until a
  resolve or presentation. After a `frame_divergence` or `resource_divergence`
  the checker therefore replays the recording once more with the host's
  `original` argument. The host then maps the executable's data and code as
  well, binds its imports and GLEW's function pointers, and redirects 14 bodies
  (state setters, shader, texture, buffer, viewport and scissor binding, clear
  and draws) to the original functions, which run on the candidate's objects in
  its context. Both runs note the GL state after every drawing call, and in the
  last frame a digest of the changed pixels; the first difference and a count
  per value become `draws`. If that call left other pixels, both runs are repeated
  up to it and the two images compared. The second run serves as reference only if it
  reproduces the whole recording, otherwise `draws` says why not. It is a
  diagnosis and never part of a result. Both runs are confined like any other.
  The operator approved running the original's functions for this on 2027-01-02.
- **Metal candidate.** `libeu4-metal-shadow.dylib` links the same installer,
  adapters and comparison with `metal_shadow_candidate.mm` instead of
  `gl_shadow_candidate.cpp`. Those two files hold everything that depends on the
  candidate: opening its drawable, its initial state, presenting, and reading its
  buffers, textures and targets in the layout GL returns. Every
  `eu4_gl_live_<selector>` the adapters call is the exported
  `eu4_metal_live_<selector>`. No GL context is current while Metal runs, so GL use
  fails at once. Recordings are the same for both, and the issue that Metal stops at
  is usually far before the recorded one. Metal storage may be larger than the
  original's buffer; the original's extent is compared. Its reference for `draws` is
  G from the same build, which must replay the frame cleanly. Live, every clear
  and transfer of O needs its equal among G's GL calls. Metal makes none: its
  clears and transfers are judged at the next resolve or presentation, and a GL
  effect of its own refuses the evidence (approved on 2027-01-02).
- **Results.** `reproduced` (same kind, selector, invocation and detail after
  the same matched presentations), `passed` (every recorded call is clean and
  every recorded presentation matches), `different` or `incomplete`. The first
  two require the host to have run as many calls as were verified. A read that
  skips the range check would replay stale bytes; it shows only where it changes
  an effect.
- **Equal render passes.** The OpenGL driver ends a render pass whenever it
  submits pending work, and where a pass ends changes a few edge pixels of a
  4× MSAA target. Without synchronization 3 of 12 replays of one running-gameplay
  recording differed from the rest at a random resolve (20 to 439 of 7,720,704
  bytes), and the live run that made it had stopped at such a difference (238
  bytes, at most 12 levels). Ending the pass after every reconstructed call
  instead gave the same picture 12 times out of 12, different from the
  unsynchronized one. The clear and draw adapters therefore complete each call
  with `glFinish` in both contexts. Comparison stays exact. With this, six live
  runs of the same situation stayed clean. A seventh, `dsh-gl-e1b7fm9c`, had one
  resolve skipped on purpose; 24 of 24 replays of its recording (204,944 calls)
  with the intact library matched.
  Gameplay reaches about a quarter fewer calls in the same time.
- **Draw targets.** `draw_2d_lines` and `draw_indexed_instanced` compare the
  bound RGBA8 render target before and after the call. A difference before the
  call belongs to an earlier G effect. Other target formats are refused, as is
  any enabled draw buffer other than the one read. In a shadow run the recorder
  takes an instanced draw (`glDrawElementsInstancedARB`) like any other draw;
  the other capture modes refuse it, as their workload cannot replay it.

### Live shadow outer loop (`renderer/live/eu4_gl_shadow.cpp`, `gl_shadow_sites.cpp`, `gl_live_sites.h`, `gl_live_runtime.h`, `live_patch.{h,cpp}`)

- **Mode and launch.** `mode: "gl-shadow"` requests the complete registered
  G-site selection derived from `renderer/live/gl_live_sites.h`. `tools/shadow_loop.py` binds the launch and
  builds the library from its own checkout overlaid with the candidate's editable
  files (`tools/assignment.py`: `eu4_gl_live.cpp` bodies and the recovered
  `engine/gfx_*` rules). Hook installation (`gl_live_install.cpp`), adapters,
  recording and comparison are therefore never candidate content; other
  candidate renderer differences are reported as not built. A frame is folded only if the reader
  would accept its discarded rows; otherwise every row stays and the run is
  incomplete; the launcher sets
  `EU4_GL_LIVE_SITE=all` and `EU4_GL_SHADOW=1`. DSH has no shadow route. The request, candidate snapshot,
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
  thread, invocation, parent nesting, full-width typed arguments (IEEE float
  bits are preserved and tagged, not converted to integers), consumed input
  digests and return value, runs the original body once through the
  trampoline, then executes the reconstructed body in an independent legacy
  CGL context using the shared invisible native drawable. One outcome per
  invocation through the first issue is retained in an ordered bounded
  sequence (65,536 entries per unfolded frame) keyed by site ID tied to the committed hook table,
  parent, thread, caller, disposition and optional per-present comparison
  result. Records carry their invocation ID. After a clean matched presentation, the
  frame's other records and GL rows are folded into per-site counters
  (`compacted`), and the verifier requires the ID gaps to equal them.
  Post-issue O coverage is a separate compact record. The reader derives
  selector totals and presentation counts from that sequence, and every
  dispatched present before a credited issue must carry one matching O/G
  comparison with zero missing observations. A missing producer or callable
  stub never manufactures a failed G dispatch; every top-level invocation
  before the first issue must have completed successfully while nested
  invocations are tied to an active same-thread parent and disposition. One
  checked context-switch helper restores the original context on every
  return; restoration or original-master isolation failure publishes evidence
  and terminates the process rather than returning to O under compromised
  state. Reconstructed refusal/error paths throw `Eu4GlLiveFailure` through
  the shared `gl_live_runtime.h` transport.
- **State and resources.** The shadow owns an explicitly initialized master:
  the backend-independent initial fields and default state objects come from
  the shared `gfx_state` rules, its initial state snapshots and capability
  flags are observed from G's own context (using the original initial-state
  conversion entries), and only documented engine initialization inputs are
  imported from O. After initialization, only external inputs owned by
  unshadowed setters (primitive token, constant-buffer lengths and dirty byte,
  wireframe byte, constant-buffer slot bindings) are imported; G's produced
  shader, target, fallback, state and vertex bindings are never copied or
  rebound from O, and are compared by mapped identity. Destroyed bindings are
  removed at their destruction events; released object tombstones and stale
  master-binding records preserve the O/G pointer pair across comparison
  without confusing address reuse for a new binding, and a new setter
  transition replaces them. Default blend/depth/raster states created by the
  unshadowed initialization path are produced through the shared
  backend-independent `gfx_state` rules and mapped to the coincident O default
  objects; a genuinely absent producer remains a `missing_producer`
  discrepancy. State-header layouts and padding exclusions live once in
  `renderer/engine/gfx_state_contract.h`, consumed by native evaluators and
  parsed by the Python live contracts. The shadow owns independent state,
  shader (attribute storage owned and freed exactly once by the shader
  lifecycle), texture, render-target, vertex/index-buffer, constant-buffer and
  sampler objects, G-side GL names, index-buffer count/cache and the shared
  invisible native drawable as its default framebuffer, created with an
  independent share group and never ordered onscreen. O and G use the same
  class of default framebuffer; the private drawable's flush is excluded from
  O's presentation stream. Drawable samples are normalized zero-to-one for
  single-sample witnesses and the drawable is re-observed on extent changes and
  presentations. Shared constant-buffer aliases are allocated to the maximum
  required extent across all slots before any slot is rebound. Allocations are
  matched by address through creation, destruction and recycled-address
  replacement. Vertex/index buffers, uploaded textures (including compressed
  formats 1–6 read through the engine's GLEW compressed-readback entry) and
  resolve destinations are read back through the existing GL readback owners
  (the shared MSAA resolve and state-preservation helper in
  `renderer/gl/readback.h`) and compared O/G before later mutation;
  allocation-only and partial updates compare only defined storage. Completed
  presentations pair one observing O frame with the active engine-present
  invocation, actual context, thread and drawable; unrelated flushes are
  excluded from comparison accounting and ambiguous correspondence produces an
  incomplete result. The first issue stops further G work while O continues to
  the next completed presentation.
- **Entries without a body.** The table in `gl_live_sites.h` owns 36 live
  rows, six optional rows and four uncertain rows. An optional row has its
  shadow adapter and becomes live when the candidate exports
  `eu4_gl_live_<selector>`. Until then shadow snapshots the row's typed input
  spans, runs O once and reports `missing_implementation`, and `gl-live` leaves
  the original in place. Each optional adapter has native controls with a
  faithful and a wrong substitute body. A destroy must delete the GL name and a
  scissor must match the original's box. Multiple vertex upload follows the
  original: nothing without a GL name, otherwise consecutive ranges of signed
  `stride * counts[i]` bytes from offset zero with no fallback count. Uncertain
  rows stop as `unsupported_dependency`:
  `_GfxUpdateTextureRectangle`, `_GfxWriteScreenshot`,
  `_GfxWriteTextureAsTGA` and `_GfxGetTextureBuffer`.
  `_GfxInitializeRenderTargetTexture` and `_GfxResolveTexture` are internal
  callees of shadowed parent bodies and are not separate sites.
- **Observation report.** `observation.json["gl_shadow"]` records the committed
  hook coverage, the site-ID invocation records through the first issue with per-present
  comparison results, counters for folded frames
  (selector totals and presentation counts are derived by the reader), separate
  compact post-issue O coverage, engine context, earliest issue (kind, selector,
  entry, invocation, parent, thread, caller, reason, six full-width arguments
  with types, consumed input digests and expected/actual effect), bounded
  elapsed/retained limits with exact retained-byte accounting, optional retained
  O frame (plus the paired G frame on a frame discrepancy) carrying
  `presentation_invocation`, and outcome (`discrepancy`, `clean_coverage` or
  `incomplete`). The ordinary capture observer records bounded O submission
  summaries while excluding shadow-context GL calls, admits only pinned SDL
  splash/probe startup work with independent caller/context evidence, and accepts immediate-mode GL inside any owned call, where the resource and
  frame comparisons judge the result. Python derives the expected registration inventory from the authoritative C++
  rows, independently compares the admitted binary's live/shadow indexes against
  it, and enforces the full typed ABI and named input extents for each missing-implementation report.
- **Authentic Phase 0 result (2026-12-31, clean `36b69bd6`).** Acquisition
  `dsh-gl-yaemdv4_` re-ran the pinned executable from initialization with the
  pinned save after the review correction passes. All 46 hooks installed;
  35 selectors were reached across 48,049 invocations (195 nested, 47,853
  reconstructed dispatches, one callable missing boundary and no dispatch
  failures, preparation failures or missing producers). The shared invisible
  native drawable matched the first 72 engine presentations exactly (73
  observed, 72 compared and matched, zero mismatched or missing). The first
  attributable discrepancy is `missing_implementation` for the established
  callable boundary `_GfxDraw2dLines` at invocation 48049
  (`caller_rva 0x149d738`, `entry_rva 0x15ead87`, presentation 72). O continued
  to presentation 48571 and retained its 1728×1117 issue frame
  (`frame-0-pre.bgra`, SHA-256 `790b415c6093abb34dc4f300d492147aaf46fd7b553023350bce3525558196e4`);
  no candidate frame exists because the boundary is unimplemented. The
  verifier accepts the acquisition as outcome `discrepancy`; the compact
  observation is 9,320,386 bytes. The earlier `dsh-gl-hj9ln_5m` acquisition
  from `25164097` remains retained but is superseded by the review-correction
  fixes; the earlier `dsh-gl-afnza30_` frame divergence was an offscreen-FBO
  drawable artifact and is superseded; intermediate diagnostics before clean
  revision `36b69bd6` are not accepted.
- **Controls.** Python mode/request/admission/verification controls live in
  `tests/test_capture.py::ShadowCaptureTests`; native trampoline, all 46-prefix
  installation, default-state production, constant-buffer aliases, recycled
  lifecycle, single-sample presentation, missing-boundary attribution and
  terminal isolation/restoration controls live in
  `validation/live_host.mm::control_patch_transaction` and
  `control_shadow_execution_controls` (including the shared native-drawable
  single-sample/MSAA/two-presentation/G-only-change comparison, typed
  fractional-width and upload-range evidence, and a missed G binding
  transition). `tools.candidate.gl_shadow_hooks` validates the committed hook
  record against the compiled `__TEXT,__eu4_gl_shadow` index, while
  `verify_snapshot` derives the expected inventory from the authoritative C++
  rows and independently checks each live wrapper and harness boundary.
## 4. Live Differential Contract (`validation/function_compare.py`)

- Add `native_<name>(observation, request)` calling `_admitted_invocation(observation)` and `_native_region(observation, phase, name, size)` (34 registered `LIVE_CONTRACTS` entries).
- Add `compare_<name>(reference, candidate)` calling `_normalized_live_pair(reference, candidate, FUNC, ENTRY, native_<name>)`.
- Register `ENTRY: compare_<name>` in `LIVE_CONTRACTS`. Keep GL↔GL byte-exact; whenever cross-Metal comparison normalizes backend-local resource IDs or known struct padding, report the exact excluded byte offsets in `_disposition(..., excluded)` rather than `()`.
- `_normalized_live_pair` automatically supports explicit `reference_invocation` / `candidate_invocation` pairing (for post-init calls shifted because M replaces `_GfxInit`) while still enforcing identical `caller_rva`, `executable_sha256`, identity, and provenance.
- Add positive and negative contract tests (exact, divergent, incomparable/unsupported, malformed) in `tests/test_trace.py`.
