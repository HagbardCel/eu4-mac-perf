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
