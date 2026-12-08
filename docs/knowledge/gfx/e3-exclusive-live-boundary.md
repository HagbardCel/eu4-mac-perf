# Exclusive live startup boundary (E.3a observation)

**Evidence tier:** authentic original EU4 execution (operator-authorized
bounded live session) under the E.3a exclusive-Metal shim, corroborated by
static reading of the pinned executable (SHA-256
`b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`).

## Observation

The exclusive-Metal shim installed successfully (image base `0x100000000`,
27 patch sites: 8 replacements, 1 callsite, 18 guards; 44 imported-GL
interpose traps). The bounded run then fail-stopped at the first imported GL
entry, `glGetString`, with the caller return address `0x135d062`. No init
entry event was recorded: `_GfxInit` never ran, no handoff event was
recorded, and the window-isolation probes did not observe a game window (`window_count = 0`, single pre-window sample before termination). The engine therefore reached imported GL **before window creation and before any audited init entry**.

Operational closure was clean: the milestone report settled as `stopped`,
the process was terminated and reaped, and settings were restored.

## Attribution chain

All RVAs are relative to the pinned image base.

| Fact | Value |
| --- | --- |
| Trap symbol | `glGetString` (imported GL stub, interposed) |
| Trap argument | `edi = 0x1F02` (`GL_VERSION`) at the trapped call |
| Trapped call site | `0x135d062` = `SDL_GL_ExtensionSupported_REAL`+0x92 |
| Enclosing function | `SDL_GL_ExtensionSupported_REAL` at `0x135cfd0` |
| Callers of the probe | six `call` sites inside `GL_CreateRenderer` (`0x12ea320`–`0x12eb350`) |
| Resolver route | `SDL_GL_ExtensionSupported_REAL` obtains the pointer through the SDL resolver real implementation at `0x135cf70` (E.0d dispatch audit), which returned the interposed trap pointer |

Static disassembly at the trap site (pinned executable):

```text
10135d04a: leaq   0x830f7c(%rip), %rsi   ; "glGetString"
10135d051: callq  *%rax                  ; resolver real implementation
10135d053: testq  %rax, %rax
10135d058: movq   %rax, %r15
10135d05b: movl   $0x1f02, %edi          ; GL_VERSION
10135d060: callq  *%rax                  ; trapped: glGetString(GL_VERSION)
10135d062: testq  %rax, %rax             ; recorded caller return address
```

## Dispatch-classification mapping

This path matches the E.0d dispatch audit's resolver and already-resolved
pointer forms ([e0d-live-patching-abi.md](e0d-live-patching-abi.md)):
`SDL_GL_ExtensionSupported_REAL` bypasses the public SDL entries and calls
the resolver real implementation directly, then dispatches through the
returned pointer. The installed import interposition demonstrably covered
this resolver route (the trap fired), but the audit also notes that resolver
guards cannot account for pointers resolved through routes interposition
does not see (for example `NSGLGetProcAddress` at `0x15d25a2`, which uses
`dlopen`/`dlsym`).

## Implication

Per the E.3 plan §4.2, any GL trap inside the bounded interval invalidates
the initialization claim, and a continuation boundary requires an expected
unsupported-entry guard **after successful initialization**. This run
established neither: the exclusive-Metal startup path stops at the SDL
renderer-creation GL probe before `_GfxInit`. E.3a live acceptance is
blocked until the exclusive path's treatment of the startup SDL renderer
route is decided.

## Static E3-14 investigation & proposed resolution

Static disassembly of the pinned executable and historical commit `23e8b99c79231fe5b9de7844d152edcbfd51bc9a` establishes why the earlier Metal bootstrap crossed `GL_CreateRenderer` and how the startup SDL renderer is used:

1. **Historical run (`23e8b99c`) permitted pre-init GL:** `benchmark/eu4_metal_gl_diag.c` defined `eu4_metal_gl_should_forward(mode, phase)` returning `phase == 0` (`before_init`), forwarding all pre-`_GfxInit` OpenGL calls to system OpenGL (`eu4_metal_boot.m` explicitly stated `"Earlier OpenGL activity is outside this result"`).
2. **Sole engine caller & lifetime of the SDL renderer:** Exhaustive disassembly across `0x100009d00..0x1018c1000` finds only **one** non-SDL callsite for `_SDL_CreateRenderer` (`0x12ca0d0`): `0x1013cc309` (`5` bytes `e8 c2 dd ef ff`) inside `CApplication::CreateApplicationWindow` (`0x1013cbfb8`). No persistent engine field stores the returned `SDL_Renderer *`; it lives solely in `%r12` while loading `"gfx/loadingscreens/init.bmp"` (`0x1013cc2cc..0x1013cc396`), attempts `SDL_CreateTextureFromSurface` / `SDL_RenderCopy` / `SDL_RenderPresent`, and immediately calls `SDL_DestroyTexture`, `SDL_DestroyRenderer`, and `SDL_FreeSurface`. `_SDL_CreateRenderer_REAL` (`0x1012e15c0`, `6`-byte prologue `55 48 89 e5 41 56`) and `0x1013cc309` both have zero decoded interior direct-branch targets in `__TEXT`.
3. **Null-safe splash skip in `CreateApplicationWindow`:** If `_SDL_CreateRenderer` at `0x1013cc309` returns `nullptr`, `_SDL_CreateTextureFromSurface_REAL(nullptr, ...)` (`0x1012e2b8f`) sets `"Invalid renderer"` and returns `nullptr`, jumping cleanly over `SDL_RenderCopy` and `SDL_RenderPresent` (`0x1013cc31f: je 0x1013cc383`), and `_SDL_DestroyTexture_REAL(nullptr)` / `_SDL_DestroyRenderer_REAL(nullptr)` return safely after null checks (`0x1012e2a17`, `0x1012e8ab7`).
4. **No Metal or Cocoa-software SDL driver exists in pinned SDL 2.0.14:** `_render_drivers` (`0x101d6b410`) contains `[opengl, opengles2, software, NULL]`. `_SW_CreateRenderer` (`0x10130e680`) calls `_SDL_GetWindowSurface_REAL` (`0x10135c086`), which returns `nullptr` when `CreateWindowFramebuffer (+0x110)` or `UpdateWindowFramebuffer (+0x118)` is null; `_Cocoa_CreateDevice` (`0x101392da0`) leaves both null.
5. **Hidden OpenGL load via `SDL_WINDOW_OPENGL`:** `_SDL_CreateWindow_DEFAULT` (`0x1012d4430`) initializes the SDL jump table via `_SDL_InitDynamicAPI` (`0x1012d6f00`) and tail-jumps through `_jump_table + 0xeb0` (`0x101dc2458`) to `_SDL_CreateWindow_REAL` (`0x101359460`), which calls `_Cocoa_GL_LoadLibrary` (`0x101391dc0`, calling `dlopen` on `OpenGL.framework`) directly when bit `0x2` (`SDL_WINDOW_OPENGL`) is present. Replacing `_SDL_CreateWindow` (`0x12cadf0`, composing beneath `0x13cc1d7` placement) strips `0x2` and delegates to `_SDL_CreateWindow_DEFAULT`, preventing Cocoa from loading `OpenGL.framework` during window creation.

**Proposed treatment (highest preference, awaiting operator authorization):** Eliminate splash renderer creation cleanly at the verified `0x1013cc309` callsite (`{0xe8, 0xc2, 0xdd, 0xef, 0xff}`, target `0x12ca0d0`, returning `nullptr` cleanly) and guard `_SDL_CreateRenderer_REAL` (`0x12e15c0`, 6B) against any unexpected route. This treatment remains **unimplemented** pending explicit operator authorization; when authorized, it preserves all `CPdxWindow` state without fabricating GL strings, weakening GL guards, or implementing a second SDL renderer.