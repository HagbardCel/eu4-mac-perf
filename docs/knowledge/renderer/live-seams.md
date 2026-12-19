# Live Renderer Seams Reference

Compact structural map for autonomous migration rounds wiring new `_Gfx*` G/M replacements and `LIVE_CONTRACTS` comparators. Read this before paging through `renderer/live/eu4_metal_live.mm` (~2,050 lines), `renderer/metal/backend.mm` (~4,100 lines), or `renderer/workload.h` (~520 lines).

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

### `renderer/metal/backend.h`
- Bounds: `EU4_METAL_MAX_BUFFER_INDEX = 30`, `EU4_METAL_MAX_SAMPLER_INDEX = 15`, `EU4_METAL_UNIFORM_BINDING = 30`.
- **`Eu4MetalProgram`:** `vertex`/`fragment` (`Eu4Bytes`), `{vertex,fragment}_{entry,identity}`, `Eu4MetalAttribute attributes[31]` (`name`, `components`; `0` = unused), `Eu4MetalSampler samplers[16]` (`name`, `stages`, `cube`, `flip_v`; empty `name` = unused), `const Eu4MetalUniform *uniforms` / `uniform_count` (`name`, `components`, `stages`, `offset`, `array_length`, `captured_elements`), `uniform_binding`.
- Incremental entry points (called by `metal_live_adapter.mm`): `metal_prepare_incremental`, `metal_incremental_create_{buffer,texture,program,target}`, `metal_incremental_destroy_target`, `metal_incremental_{execute,complete}`.

## 2. Live Metal Adapter (`renderer/live/metal_live_adapter.h` / `.mm`)

- **Lifecycle & handoff:** `eu4_live_metal_adopt`, `eu4_live_metal_shutdown`, `eu4_live_metal_{device,queue,depth_state,resources,get_report}`.
- **Default target:** `eu4_live_metal_set_backbuffer_size`, `eu4_live_metal_default_target`.
- **Buffers & textures:** `eu4_live_metal_{create,destroy,lookup}_buffer`, `eu4_live_metal_create_fallback`, `eu4_live_metal_create_texture`, `eu4_live_metal_lookup_texture`, `eu4_live_metal_lookup_sampleable_texture`, `eu4_live_metal_texture_is_projected`.
- **Shaders & prepared associations:** `eu4_live_metal_{reserve,cancel,publish}_shader`, `eu4_live_metal_shader_add_stage`, `eu4_live_metal_shader_ready`, `eu4_live_metal_shader_layout_{state,done}`, `eu4_live_metal_prepare_association`, `eu4_live_metal_match_prepared`, `eu4_live_metal_shader_link`.
- **Submission & readback:** `eu4_live_metal_submit_op(adapter, &op, reason, sizeof reason)`, `eu4_live_metal_commit_pending`, `eu4_live_metal_checkpoint_readback`.
- **Settings:** `eu4_live_metal_max_texture`, `eu4_live_metal_settings_walk`.

## 3. Live Shims & Site Tables

### `renderer/live/eu4_metal_live.mm`
- **Core helpers (~lines 1–490):** `load_u32_at`, `store_u32_at`, `gfx_load_pointer`, `eu4_live_range_readable`, `remember_created_state_locked` / `take_created_state_locked`, `append_event_locked`, `write_report_locked`, `stop_ex(StopKind, rva, symbol, reason, ra)`, `require_active_master`, `require_active_adapter`.
- **Wrappers (~lines 490–1606):** init, state creation/setters, buffers, textures, shaders (`decode_attribute_layout`), clear.
- **GL import traps & guard macro (~lines 1607–1735):** `EU4_GL_IMPORTS(X)`, `EU4_GUARD_SITES(X)`. Moving a function from guard to replacement means:
  1. Export `extern "C" __attribute__((visibility("default"))) <ret> eu4_metal_live_<name>(...)`.
  2. Remove its `X(guard_..., ...)` line from `EU4_GUARD_SITES(X)`.
  3. Add its `{rva, "_Gfx...", patch_len, prologue, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_<name>)}` entry in `kSites`.
  4. Update the expected guard/replacement counts in `validation/live_host.mm` (`site_table_guards_and_hardening`) and rebuild both architectures.

### `renderer/live/eu4_gl_live.cpp`
- Export `extern "C" __attribute__((visibility("default"))) <ret> eu4_gl_live_<name>(...)` using `eu4_live_range_readable` and engine helpers under `renderer/engine/`.
- Add one `{ "<site>", kRva, "_Gfx...", len, kPrologue, reinterpret_cast<void (*)(void)>(eu4_gl_live_<name>) }` row to `registrations[]` in `eu4_gl_live_install`.
- Invoke via `eu4_trace` with `mode: "gl-live"`, `site: "<site>"`, `replacement: "eu4_gl_live_<name>"`.

## 4. Live Differential Contract (`validation/function_compare.py`)

- Add `native_<name>(observation, request)` calling `_admitted_invocation(observation)` and `_native_region(observation, phase, name, size)`.
- Add `compare_<name>(reference, candidate)` calling `_normalized_live_pair(reference, candidate, FUNC, ENTRY, native_<name>)`.
- Register `ENTRY: compare_<name>` in `LIVE_CONTRACTS`.
- `_normalized_live_pair` automatically supports explicit `reference_invocation` / `candidate_invocation` pairing (for post-init calls shifted because M replaces `_GfxInit`) while still enforcing identical `caller_rva`, `executable_sha256`, identity, and provenance.
- Add positive and negative contract tests (exact, divergent, incomparable/unsupported, malformed) in `tests/test_trace.py`.
