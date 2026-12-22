# Metal init interface

This is the contract a Metal `_GfxInit` implements. [Decision 0001](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/decisions/0001-semantic-gfx-then-metal.md) stays in force. This file does not implement that function, authorize a live process change, or add a startup checkpoint.

The reading is [architecture.md](architecture.md), [types.md](types.md), and [unknowns.md](unknowns.md). Field displacements below are the ones that reading already records. The B0/B1 record is [gfx-init-handoff](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-census/v1/gfx-init-handoff.md). A1 attached the layer; that result is recorded in [status.md](../../status.md).

```mermaid
flowchart TD
  a1["A1 layer on the child view"]
  settings["_GfxGetGraphicsSettings"]
  init["_GfxInit"]
  backend["backend context at +0x180"]
  logical["state.apply force: CPU snapshots"]
  gpu["MTLDepthStencilState and fallback texture"]
  later["drawable, pipelines, Present"]
  a1 --> init
  settings -->|"constants and sample support"| init
  init --> backend
  backend --> logical
  backend --> gpu
  logical --> later
  a1 --> later
```

## Engine-facing ABI

Patch the existing entry RVAs. The master stays a `0x198`-byte block, stored in `gMasterContext` and at offset 0, returned in `rax`.

Retained readers keep the displacements in [types.md](types.md): the window at `+0x178`, size at `+0xa0` and `+0xa4` (nonpositive `SDL_GetWindowSize` dimensions rejected before reporting success), the `0x18`-byte viewport record at `+0xac..+0xc3` (what `_GfxGetViewPort` copies; instruction disassembly confirms original `_GfxInit` never writes `+0xac..+0xc3` or calls `_GfxSetViewPort`, so zeroing the `0x198` master makes startup viewport deterministically `0`), the argument word at `+0xa8` (`handle+0x18` or `1`), the capability span below, dirty bytes `+0x128` and `+0x170` clear, the wireframe byte `+0x194` clear (checked in `_GfxSetRasterizerState` to force `0x1b01` `GL_LINE`; `gfx_apply_raster` explicitly refuses nonzero `+0x194`), default objects at `+0x80`, `+0x88`, and `+0x90`, and the fallback texture at `+0x98`. On success the current shader pointer at `+0x70` is null.

On success the success byte is 1, and the master and every required backend-owned resource exist across three explicit ownership states:
1. `None`: no owned master or backend resources.
2. `Failed`: valid `0x198` master retained for caller cleanup (`0x149b835` `_GfxShutdown(master)` or fullscreen retry at `0x149ae0a`), with `*success = 0`, `+0x180 == nullptr`, all four header slots cleared, and no surviving backend context or layer.
3. `Active`: valid backend context (`+0x180`) and all engine headers owned until `_GfxShutdown(master)`.

## Device, queue, and context

`+0x180` is the backend context. It is not an `SDL_GLContext` and not a drawable. Among the 92, only `_GfxShutdown` consumes it. An outside caller that still treats it as GL is a later stop, not a reason to create a GL context.

Init does not call `SDL_GL_*`, `_glewInit`, `glGet*`, `InitOpenGLConversionTables`, or `GetOpenGLContext*`.

A1 gets the `NSWindow` with `SDL_GetWindowWMInfo`, inserts a child `NSView` in `native.contentView`, and sets that child's `layer` to the `CAMetalLayer` ([eu4_metal_boot.m](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_metal_boot.m)). `contentView.layer` is not that layer. Bootstrap holds the child-view layer in its private `g_layer`.

- A1 owns layer creation and attachment. Init does not create a second layer or a second hosting view.
- `backend.adopt` receives that child-view layer pointer from the existing boot integration. Init does not read `contentView.layer` and does not search subviews. If the handoff pointer is nil, init fails.
- The backend device is `layer.device`. If that is nil, init assigns `MTLCreateSystemDefaultDevice()` on that same layer.
- The queue `_GfxShutdown` destroys is the backend queue. Bootstrap's private `g_queue` is not a second live queue. The continued-execution path either does not create it, or transfers it into the backend.
- Drawable acquisition and encoding come later. `_GfxPresent` submits the completed frame. Neither runs as part of init.

## `_GfxGetGraphicsSettings`

This probe may run before the primary window and the A1 layer exist. It creates no window, no GL context, and no long-lived backend. It obtains a temporary device with `MTLCreateSystemDefaultDevice()`, queries that owned reference, and releases it before return. It does not read another object's `device` property.

Preserve the caller-owned settings object and sample array described in
[types](types.md#settings-object-written-by-_gfxgetgraphicssettings). The
[static record loop](init/_GfxGetGraphicsSettings.md#fields) uses the signed
third argument as the count. Walk the same records in place and preserve
their order, count and other bytes. Keep the original sample-count
eligibility walk and use the temporary device's
`supportsTextureSampleCount:` for the supported-count check. Write support
as 0 or 1 to each visited record. Update the documented settings scalars.
The current implementation writes anisotropy as 0. This provisional capability
report may change the retained caller's effective setting. See the
[observations and producer chain](init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19)
before relying on that value.

## Capability span

`_GfxGetCaps` copies 8 bytes at `+0x188` and 4 bytes at `+0x18f`, so init writes `+0x188` through `+0x192` inclusive. Pinned `_GfxInit` (`0x1015e983a–0x1015e98b9`) populates:

- `+0x188` (`uint32_t`): advertised max-texture dimension (`8192` on `MTLGPUFamilyApple2` only; `16384` on `MTLGPUFamilyMac2` / `MTLGPUFamilyApple3` or later).
- `+0x18c` (`uint8_t`): `1` (`ARB_texture_non_power_of_two` — natively supported by Metal `MTLTexture`; `CSettings::TestPOW2TextureCompatibility` at `0x10099dd68` reads `byte ^ 1` and persists settings, so `0` would silently force POW2 texture compatibility and alter UV computation).
- `+0x18d` (`uint8_t`): `1` (unconditional `movb $1, 0x18d(%r12)` in original `_GfxInit` at `0x1015e9855`).
- `+0x18e` (`uint8_t`): `1` (`ARB_shader_texture_lod` — explicitly admitted by the Metal translator/backend; reporting `0` induces `NO_SHADER_TEXTURE_LOD` fallback terrain shaders).
- `+0x18f..+0x192` (`uint8_t[4]`): `0` (`ARB_draw_instanced`, `ARB_draw_elements_base_vertex`, `ARB_instanced_arrays`, `EXT_framebuffer_multisample`/`EXT_framebuffer_blit` — kept `0` because the reconstructed Metal backend currently rejects `instance_count != 1`, `base_vertex != 0`, `divisor != 0` layouts, and `samples != 1`). Runtime O/G observations at `_GfxSetTextures` caller `0x146eaf0` inv 6 show `caps[7..10]=1,1,1,1` while M observes `0,0,0,0` (`_GfxInit.md#open-capability-parity-gap-caps710-2026-12-22`), so the disabled bytes are a measured parity gap rather than an original default.

## Initial objects

Call the original `GetDefaultBlendState`, `GetDefaultDepthStencil`, and `GetDefaultRasterizer`. The static graph shows no calls and no GL references from those three. Depth-stencil description bytes stay the B1 record: test on, write on, less-equal, stencil Always/Keep, all-ones masks. Byte `0xc` stays in the CPU record. Do not call `SOpenGL*::Init` or the `GetOpenGLContext*` readers.

Engine headers keep the sizes and description offsets in [types.md](types.md). `_GfxGetBlendStateInfo` and `_GfxGetTextureDescription` keep reading the CPU description. The backend owns GPU resources in metadata keyed by the engine object pointer. A Metal reference is never stored in a 32-bit GL-name field.

- Depth-stencil can be an `MTLDepthStencilState`, created at init from the B1 description.
- Blend stays CPU state until a pipeline exists. Init does not create an `MTLRenderPipelineState`.
- Rasterizer stays CPU metadata plus later encoder state. Init does not build a pipeline for it.

Initialization compares the three original descriptors with the pinned
default records before storing their CPU snapshots at `+0xc`, `+0x30` and
`+0x54`. Setters admit the same exact default header records. Force writes
the admitted snapshot even if it equals the current state. The initializer
zeroes unwritten padding in the descriptor and snapshot storage.

In pinned `GetDefaultBlendState` (RVA `0x15c6760`), the constant at VM
`0x101a79430` writes `0x0f` at descriptor `+0x1c`.
`SOpenGLBlendState::Init` at `0x15edb40`–`0x15edb66` expands its four
bits into byte offsets `+0x20`–`+0x23`, giving `0x01010101` in the
snapshot. Depth and raster descriptors come from `0x15c6784` and
`0x15c67bb`. Their CPU conversions start at `0x15edb8c` and
`0x15edbfe`. The host checks all three records and resulting snapshots
against independently specified bytes.

Do not call `GfxCreateTexture` for the fallback. That helper calls `_GfxCreateTexture`, which uploads through GL. Init stores a `0x44`-byte header at `+0x98`. It is the texture `_GfxSetTextures` substitutes for a null bind: one mip, not a render target, sampleable as that substitute. The [startup audit](e0d-live-patching-abi.md#image-and-entry-contracts) resolves `(0xb, 0)` via `GetOpenGLTextureFormat` (`0x15ede78`) to `GL_RGBA8` (`0x8058`), `GL_BGRA` (`0x80e1`), `GL_UNSIGNED_BYTE` (`0x1401`), matching `MTLPixelFormatBGRA8Unorm` on little-endian macOS.

The backend owns GPU references (`+0x180` holds `Eu4LiveMetalAdapter *` across `Active` master lifetime and is verified against the active adapter on `_GfxShutdown`). `renderer/engine/gfx_init_metal.cpp` is the sole owner of the `0x44` engine fallback header layout and calls direct typed operations on `Eu4LiveMetalAdapter *` (`eu4_live_metal_max_texture`, `eu4_live_metal_create_depth_state`, `eu4_live_metal_create_fallback(ctx, engine_ptr, 4, 4, ...)`, `eu4_live_metal_shutdown`). Both partial-init rollback and active `_GfxShutdown` destroy `ctx` strictly **before** deallocating the four engine headers so no freed fallback pointer ever remains registered in backend metadata.

## Services init calls

Init calls `backend.adopt` with the handed-off child-view layer; `state.create` from a `GetDefault*` description; `state.apply` with force; and `texture.create_fallback`. Header `operator.new` and `operator.delete` stay the engine allocator. GPU ownership stays in the backend.

## What is replaced with init

The initialization set replaces `_GfxGetGraphicsSettings`, `_GfxInit`,
`_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`,
`_GfxShutdown`, `_GfxReset` and `_GfxOnResetMasterContext`. The child-layer
handoff and swap-interval bypass remain part of the startup boundary.
Omit the historical terminating `_glewInit` checkpoint and retain the
ordinary window return.

The reset replacements address the historical live `glGetIntegerv` stop
at RVA `0x15e9e20`. Reset returns 1 and leaves the master unchanged.
OnReset force-applies the objects at `+0x80`, `+0x88` and `+0x90`
without querying OpenGL. [Historical reset observation](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-init/pr4/note.md)

The [startup patch and dispatch audit](e0d-live-patching-abi.md#dispatch-and-fail-stop-coverage)
defines the pre-continuation guards beyond these replacements. Preserve
the original `_GfxBeginScene` only on its admitted null-current-shader
path with the remaining calls audited. An entry guard suffices when
startup has no use for BeginScene. See the [function dossier](init/_GfxBeginScene.md).

Presentation, drawable acquisition, state creation, uploads, draws and
shaders are admitted on demand once their live semantics are established.
The initialization patch set does not establish full startup reachability.
Retained helpers such as the master, capability and viewport getters can
remain original when their reachable effects are admitted. A consequential
unsupported entry must stop before side effects.

## Not settled here

These are not prerequisites for this contract, and they are not declared irrelevant.

- The fourteen indirect calls inside `_GfxInit`. Implementation inspects any one whose side effect the postconditions require.
- The wireframe pointer alias.
- The meaning of the settings immediates and the unknown sample record bytes identified in [types](types.md#settings-object-written-by-_gfxgetgraphicssettings).
- Blend and rasterizer enum tables beyond `GetDefault*`.
- Whether any non-`_Gfx*` caller reads `+0x180` as GL.
