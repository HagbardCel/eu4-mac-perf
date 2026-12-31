# `_GfxInit`

entry_rva: `0x00000000015e8ea0`
name: `_GfxInit`
instruction_count: 770
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

From the [gfx-init-handoff](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-census/v1/gfx-init-handoff.md): `rdi` is the window-handle struct, `rsi` is the success byte, and `rax` returns the `0x198`-byte master (`movq %r12, %rax` at `0x15e9c6c`) after the store to `gMasterContext` at `0x15e8fe7`.

## Fields

The handoff names these objects on the normal path before that return: the SDL window, an OpenGL context, GLEW flags, blend, rasterizer, depth-stencil, and the 4×4 texture. Their offsets are in [architecture.md](../architecture.md). That list also includes init-body readings the handoff does not establish. A matching displacement in another function is not an alias.

Instruction disassembly across `_GfxInit` (`0x1015e8ea0..0x1015e9d11`), `CGraphics::InitGfx` (`0x10149ad60..0x10149b0a0`), and `CGraphics::~CGraphics` (`0x10149b7c0..0x10149b842`) establishes two startup ABI invariants:
- `_GfxInit` never writes the `0x18`-byte viewport record at `+0xac..+0xc3` and never calls `_GfxSetViewPort` (`CGraphics::OnResetDevice` at `0x10149b42c` also calls only `_GfxOnResetMasterContext` without writing `+0xac..+0xc3`). Startup viewport configuration is therefore deferred until post-init setter or target calls; zeroing the entire `0x198` allocation in Metal `_GfxInit` makes `+0xac..+0xc3` deterministically `0` rather than uninitialized `operator new` heap bytes.
- Even when `_GfxInit` clears `*success = 0`, it allocates the `0x198` master, stores it to `gMasterContext`, keeps `+0x180 == nullptr` on early context creation failure, and returns it to `CGraphics+0x80`. A fullscreen retry (`0x10149ada9 -> 0x10149ae0a`) overwrites `CGraphics+0x80` without shutting down the first failed pointer, while `CGraphics::~CGraphics` (`0x10149b835`) calls `_GfxShutdown(CGraphics+0x80)` (`SDL_GL_DeleteContext(nullptr)` is a no-op, followed by `operator delete(master)` and `gMasterContext = nullptr`).

## Dependencies

Non-logging calls, in first-seen order: `InitOpenGLConversionTables`, `/usr/lib/libc++.1.dylib::operator.new`, `_SDL_GetWindowFromID`, `_SDL_GetError`, `indirect`, `_SDL_GL_CreateContext`, `_SDL_GetError`, `indirect`, `_SDL_GetWindowSize`, `_glewInit`, `_glewGetErrorString`, `indirect`, `_glGetIntegerv`, `GetDefaultBlendState`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLBlendState::Init`, `GetDefaultDepthStencil`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLDepthStencilState::Init`, `GetDefaultRasterizer`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLRasterizerState::Init`, `GfxCreateTexture`, `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`, `GetOpenGLContextBlendState`, `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`, `_SDL_GL_GetAttribute`, `_SDL_GL_SetSwapInterval`, `_glGetString`, `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 14. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 770 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `InitOpenGLConversionTables` at instruction `0x00000000015e8ec8`. Non-logging calls, in first-seen order: `InitOpenGLConversionTables`, `/usr/lib/libc++.1.dylib::operator.new`, `_SDL_GetWindowFromID`, `_SDL_GetError`, `indirect`, `_SDL_GL_CreateContext`, `_SDL_GetError`, `indirect`, `_SDL_GetWindowSize`, `_glewInit`, `_glewGetErrorString`, `indirect`, `_glGetIntegerv`, `GetDefaultBlendState`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLBlendState::Init`, `GetDefaultDepthStencil`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLDepthStencilState::Init`, `GetDefaultRasterizer`, `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLRasterizerState::Init`, `GfxCreateTexture`, `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`, `GetOpenGLContextBlendState`, `_GfxSetBlendState`, `_GfxSetDepthStencilState`, `_GfxSetRasterizerState`, `_SDL_GL_GetAttribute`, `_SDL_GL_SetSwapInterval`, `_glGetString`, `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: Allocates a 0x198-byte master, stores it in gMasterContext and at offset 0 of that block, then fills window, GL context, size, capability bytes, default blend/depth/rasterizer objects, a 4x4 texture, and the current viewport-related slots. Failure paths log and still return that pointer, and the success byte follows GLEW init rather than window lookup alone. This reading does not show that a missing window, a missing context, and a GLEW failure share that success-byte result.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.
- `runtime-observed`: The opt-in B0 run reached `_glewInit` inside this function and did not show that the function returned. See [gfx-init-handoff](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-census/v1/gfx-init-handoff.md). The stores after that call are not covered by that run.

## G host-boundary assessment (Window 18, 2026-12-29)

- **Decision: retain original in G; replace in M.** `_GfxInit` is the
  SDL/OpenGL backend bootstrap: it creates the SDL_GL context, runs
  `glewInit`, allocates/seeds the 0x198 master, default state objects,
  4×4 texture and capability bytes, logs, and returns the master; `_GfxShutdown`
  tears the context/master down. In reconstructed GL (G), the authentic host
  bootstrap is deliberately retained so G observes the original SDL/GL context
  creation and only patches renderer functions above it; re-implementing init
  in G would duplicate the window/context/GLEW host bootstrap and risk
  diverging display/lease behavior. `_GfxInit` therefore remains unpatched in
  G, while its small cleanup companion `_GfxShutdown` has a static G site
  (`shutdown`, O/G deferred until a reachable invocation is observed). In
  exclusive Metal (M), `_GfxInit` is replaced by the Metal host init
  (`gfx_init_begin/fill`, CAMetalLayer handoff, no GL context) with the
  documented capability parity gap `caps[7..10]` below. No direct O/G live
  contract is claimed for `_GfxInit` at this boundary; GPU-frame/init parity
  remains tracked separately from this entry's CPU-side semantics.

## Open capability parity gap: `caps[7..10]` (2026-12-22)

`kGfxInitCapsOffset = 0x188` (`renderer/engine/gfx_init_metal.hpp`).
`renderer/engine/gfx_init_metal.cpp` stores `max_tex` at `master+0x188`
and sets only `caps[4]=1` (ARB_texture_non_power_of_two), `caps[5]=1`
(unconditional), `caps[6]=1` (ARB_shader_texture_lod); `caps[7..10]` remain
zero. In the original, `_GfxInit` fills those capability bytes from GL limits
and GLEW extension flags (`_GfxGetCaps` copies 8 bytes at `+0x188` and 4 bytes
at `+0x18f`). Authentic runtime observation at the settled label-texture
producer call `_GfxSetTextures` caller `0x146eaf0` invocation 6 confirms the
parity split:
- O `dsh-trace-h4sp5uu7` (`gl`, caller match 6, observation
  `561e45d140cc6f9e2170254d54f6e4f8f844f2ee582ace87c7336bbd49d293dd`) and G
  `dsh-trace-f57b6m94` (`gl-live`, artifact `b1d86220…b6b4d58`, observation
  `c4cf23ef7a709224a356bfee66674f6d6a09f732aaa539922981ca0762cb6afc`) both
  observe `caps=rdi:392:11` = `0040000001010101010101` (max_tex `0x4000`,
  `caps[4..10]=1,1,1,1,1,1,1`).
- M `dsh-trace-ppjty692` (`metal-live`, artifact `ead8d394…f5475d4`, context
  active, 4,708 ops, observation
  `903d54246909d3f65a5bd980681226bb83da6d7e47669186dc0eb0795b0e3575`) observes
  the same `caps=rdi:392:11` = `0040000001010100000000` (max_tex `0x4000`,
  `caps[4..6]=1,1,1`, `caps[7..10]=0,0,0,0`).
- O/G (`7593d4ac-27dd-4002-adbf-1e2d84f75e8d` / reviewed `41f45529…`), G/M
  (`b48a99c2-1df2-4b94-b7a9-f7cdc0cf9546`) and O/M
  (`caaca4c4-4850-494d-b169-06ae746a3bbe`) comparisons are `exact` for
  `single-texture-binding-state` with no findings/exclusions/input
  differences under contract `321231bb…`, credited by material divergent
  control `45b06e45-ad03-48c9-9dee-fe0f87ddea2f`
  (`.build/ctrl-caps-146eaf0/live-differential.json`,
  `failed_effects:["single-texture-binding-state"]`); artifacts are
  `.build/{og,gm,om}-caps-146eaf0/live-differential.json`. The `caps` memory
  selector is supplementary observation outside the comparator's
  `single-texture-binding-state` effect, so exactness does not claim caps
  parity; the four disabled M bytes are an explicit reach/correctness gap.
  With those four bytes zero, EU4 selects its fallback path
  (`draw_trees=no`) and avoids instanced draws, indexed base-vertex draws,
  per-instance vertex attributes, and MSAA/blit paths.
- O `_GfxGetCaps` consumer trace `dsh-trace-5b9hqs07` (`gl`, entry
  `0x15ed182`, caller return `0x767e3b` from `CMap::AddMapShaderDefines`,
  invocation 1, selectors `out=rsi:0:11`, `caps=rdi:392:11`, observation
  `41ac37ae58e77496245f97151557e908f22fe2dc0bd6b72cad9136c3c6e8982c`)
  observes source caps `0040000001010101010101` and entry `out` zeros with
  exit `out` equal to `0040000001010101010101` (the 8-byte copy plus 4-byte
  offset-7 overwrite). Static decompilation of that caller shows it reads only
  the first dword (`caps[0..3]`, max texture) for map size and
  `MAP_IGNORE_HEIGHT`; `caps[7..10]` are not consumed there, so the disabled
  M bytes affect other consumer branches rather than this map shader-define
  path.
- Static reachable consumer: `CPdxMapBorderLayer::DoInit` (`0x10c9d0e`) calls
  `_GfxGetCaps` at `0x10c9d3b` (`0x10c9d40` return) and stores
  `*(uint *)(this + 0x24) = 2 - (uint)(caps_out[8] == 0)` (pseudocode
  `cStack_30`, byte offset 8 = `caps[8]`, `ARB_draw_elements_base_vertex`).
  O/G advertise `caps[8]=1` and select state 2; M writes `caps[8]=0` and
  selects state 1, so the capability parity gap changes a reachable map-border
  initialization branch even before a draw is traced. Authentic O trace
  `dsh-trace-zvar954q` (`gl`, entry `0x15ed182`, caller return `0x10c9d45`,
  invocation 1, selectors `out=rsi:0:11`, `caps=rdi:392:11`, observation
  `cea89012e85703f6f25db4baee6a599fbc03597b649ffc2f217b16e4b45ef9eb`)
  confirms the runtime copy: entry out zeros, exit out
  `0040000001010101010101` (`caps[8]=1`), so the authentic original selects
  border state 2 from the actual startup consumer.
- Constructor consumer trace `dsh-trace-6vow14p6` (`gl`, entry `0x15ed182`,
  caller return `0xed1e28` from `CEU3GraphicalMap::CEU3GraphicalMap`,
  invocation 1, selectors `out=rsi:0:11`, `caps=rdi:392:11`, observation
  `cd1295aae430bb3bbd4cb622d02af13d37be93ef8a4bbdbfb6e42d6b980dc6de`)
  confirms the same caps/out bytes `0040000001010101010101` with entry out
  zeros; decompilation of the constructor shows no capability-byte branch on
  the copied buffer (after the call it reaches `AccessMapRenderingOptions` and
  toggles byte `+0xf` independently), so this caller confirms delivery but not
  another caps[7..10]-dependent branch. `_GfxGetCaps` is retained CPU-only
  with no G/M site; question `18dd6d40-8664-4a5c-bb74-8478fc8d1c13` was
  deferred without correspondence.

Concrete blockers in the candidate engine/live layers:
- `renderer/engine/gfx_draw.cpp`: rejects `layout.divisor != 0 || layout.integer`
  ("unsupported vertex layout mode"), rejects `inputs->base_vertex != 0`
  ("indexed draw base vertex is unsupported"), and hardcodes
  `.instance_count = 1` in the `Eu4DrawOperation` (no instance-count input in
  `GfxDrawInputs`/`gfx_draw.hpp`).
- `renderer/live/eu4_metal_live.mm` `wrapper_draw_common`: rejects nonzero
  `base_vertex` ("nonzero indexed base vertex is unsupported"); Metal vertex
  layout records carry no per-instance step/divisor support at the draw seam;
  MSAA creation rejects `samples >= 2` around line 1879 and there is no
  multisample resolve/blit path.
- `_GfxDrawIndexedInstanced` / instanced draw ABI has no replacement/contract
  yet; enabling `caps[7..10]` without all four capability paths would route EU4
  into an unsupported M boundary rather than equivalent behavior.

Next comparison (requires O/G trace of real instanced/base-vertex/MSAA callsites
before implementing M): establish O→G call shapes and O/G CPU/state
correspondence for each capability, extend `GfxDrawInputs`/`Eu4DrawOperation`
and the Metal encoder path, add validation and negative controls, then compare
O/G/M on the actual callsites. Startup/main-menu reachability currently limits
this: the only static nonzero-base-vertex `_GfxDrawIndexed` caller
(`CCountryNameCollection::RenderNames`, 0xe1164c) was not hit in authentic O
trace `dsh-trace-ww8s7__o`, and instanced tree callers likewise need an in-map
session; no `caps[7..10]` change or M build was made in this round.
