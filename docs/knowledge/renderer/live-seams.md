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

### `renderer/metal/backend.h` & `backend.mm` (~4,100 lines)
- Bounds: `EU4_METAL_MAX_BUFFER_INDEX = 30`, `EU4_METAL_MAX_SAMPLER_INDEX = 15`, `EU4_METAL_UNIFORM_BINDING = 30`.
- **`Eu4MetalProgram`:** `vertex`/`fragment` (`Eu4Bytes`), `{vertex,fragment}_{entry,identity}`, `Eu4MetalAttribute attributes[31]` (`name`, `components`; `0` = unused), `Eu4MetalSampler samplers[16]` (`name`, `stages`, `cube`, `flip_v`; empty `name` = unused), `const Eu4MetalUniform *uniforms` / `uniform_count` (`name`, `components`, `stages`, `offset`, `array_length`, `captured_elements`), `uniform_binding`.
- Incremental entry points (called by `metal_live_adapter.mm`): `metal_prepare_incremental`, `metal_incremental_create_{buffer,texture,program,target}`, `metal_incremental_destroy_target`, `metal_incremental_{execute,complete}`.
- **`backend.mm` section map** (grep symbol names for exact shifted lines after edits):
  - GL-to-Metal state & format converters: `primitive_type`..`scissor_full` (~L280–478).
  - Draw/state/target/program admission: `check_supported_state` (~L583), `check_target_supported` (~L700), `validate_program_metadata` (~L785), `check_program_workload` (~L886).
  - Shader compilation & reflection checks: `compile_functions` (~L1123), `admit_uniform_argument` (~L1216), `check_reflection` (~L1373).
  - Buffer/texture/target/program allocation & packing: `prepare_buffers`..`prepare_programs` (~L1483–1908), `pack_uniforms` (~L1909), `validate_sampler_descriptor` (~L1956), `assign_vertex_bindings` (~L2095).
  - Pipeline & depth-stencil builders: `draw_pipeline_key` (~L2168), `prepare_pipeline` (~L2234), `build_depth_stencil_descriptor` (~L2334), `prepare_draw` (~L2427).
  - Command execution: `execute_draw` (~L2816), `execute_clear_op` (~L2972), `execute_update` (~L3070), `check_operation` (~L3171).
  - Incremental live API & readback: `metal_prepare_incremental` (~L3469), `metal_incremental_create_{buffer,texture,program,target}` (~L3599–3806), `metal_incremental_execute` (~L3834), `metal_incremental_complete` (~L3998), `metal_target_texture` (~L4027), `metal_prepare_readback` (~L4053).

## 2. Live Metal Adapter (`renderer/live/metal_live_adapter.h` / `.mm`, ~952 lines)

- **Lifecycle & handoff:** `eu4_live_metal_adopt` (~L161), `eu4_live_metal_shutdown` (~L214), `eu4_live_metal_{device,queue,depth_state,resources,get_report}` (~L241–252, L939).
- **Default target & settings:** `eu4_live_metal_max_texture` (~L371), `eu4_live_metal_settings_walk` (~L379), `eu4_live_metal_set_backbuffer_size` (~L406), `eu4_live_metal_default_target` (~L413).
- **Buffers & textures:** `eu4_live_metal_create_{texture,fallback}` (~L269, L304), `eu4_live_metal_lookup_{texture,sampleable_texture}` (~L352–364), `eu4_live_metal_{create,lookup,destroy}_buffer` (~L427, L467, L858).
- **Shaders & prepared associations:** `eu4_live_metal_{reserve,cancel,publish}_shader` (~L497–543), `eu4_live_metal_shader_{add_stage,ready,layout_state,layout_done}` (~L544–620), `eu4_live_metal_prepare_association` (~L629), `eu4_live_metal_match_prepared` (~L773), `eu4_live_metal_shader_link` (~L789).
- **Submission & readback:** `eu4_live_metal_submit_op` (~L832), `eu4_live_metal_checkpoint_readback` (~L881), `eu4_live_metal_commit_pending` (~L925).

## 3. Live Shims & Site Tables

### `renderer/live/eu4_metal_live.mm` (~2,056+ lines)
- **Core helpers (~L1–493):** `eu4_live_range_readable`, `remember_created_state_locked` / `take_created_state_locked`, `append_event_locked`, `write_report_locked`, `stop_ex`, `is_owned_master_header`.
- **Init, state & buffers (~L494–897):** `wrapper_sdl_create_window` (~L494), `wrapper_settings` (~L544), `wrapper_init` (~L549), `require_active_master`/`apply_state`/`wrapper_set_{blend,depth,raster}` (~L652–695), `create_engine_state` (~L705), `wrapper_{create,destroy}_vertex_buffer` (~L741, L800), `wrapper_shutdown` (~L837).
- **Shaders, textures & clear (~L898–1637):** `decode_attribute_layout` (~L959), `wrapper_create_shader` (~L1077), `wrapper_add_vertex_layout` (~L1111), `wrapper_create_sampler` (~L1180), `wrapper_{add_vertex,add_pixel,link}_shader` (~L1221–1237), `wrapper_initialize_texture` (~L1327), `wrapper_set_{viewport,render_target}` (~L1514, L1542), `wrapper_clear` (~L1560).
- **GL import traps, guards & exports (~L1638–1860):** `wrapper_gl_get_string` (~L1638), `EU4_GUARD_SITES(X)` (~L1664), exported `eu4_metal_live_*` (~L1739+), `kSites` (~L1810+). Moving a function from guard to replacement means:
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
