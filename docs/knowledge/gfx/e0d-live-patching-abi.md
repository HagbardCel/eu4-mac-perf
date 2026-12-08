# Exclusive Metal startup ABI and dispatch audit

Static inspection used the pinned x86-64 EU4 Mach-O, UUID
`3D5A8461-D565-39CF-A5AF-6BF403B85BB9`, SHA-256
`b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`.
The maintained baseline is `9aa31e18`. The historical bootstrap and reset
observations are from `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`.
The audited entry windows admit a static replacement design. Live execution
and enforcement under Rosetta remain E.3a acceptance work.

## Image and entry contracts

The Mach-O `__TEXT` segment has preferred VM address `0x100000000` and file
offset zero. An RVA is relative to that preferred address. Resolve the loaded
main executable by pinned identity, then use its slid `__TEXT` base plus RVA.
Cross-check bounded section membership and original bytes before installation.
In this image `gMasterContext` is at RVA `0x2238570` in `__DATA,__bss`.
The initialization and ownership contract is in [Metal init interface](metal-init-interface.md).

| Entry | RVA | Complete leading instructions and byte lengths | System V inputs and caller-observed result |
| --- | --- | --- | --- |
| `_GfxGetGraphicsSettings` | `0x15ed388` | `55 48 89 e5 41 57` (1, 3, 2) | `edi`, `esi` carry 32-bit inputs, `edx` is the signed record count, and `rcx` points to the caller settings. The caller at `0x14a1a80` reads the settings and ignores the result register. |
| `_GfxInit` | `0x15e8ea0` | `55 48 89 e5 41 57` (1, 3, 2) | `rdi` points to the init descriptor, `rsi` to the success byte. The caller at `0x149ada9` saves `rax` as its master and separately tests the byte. The retry at `0x149ae0a` also saves `rax`. |
| `_GfxSetBlendState` | `0x15ea0bf` | `55 48 89 e5 41 57` (1, 3, 2) | `rdi` is the handle, dereferenced once, and `rsi` is the object. Null selects master `+0x80`. Side-effect interface. |
| `_GfxSetDepthStencilState` | `0x15ea261` | `55 48 89 e5 41 57` (1, 3, 2) | Same handle/object ABI. Null selects master `+0x88`. Side-effect interface. |
| `_GfxSetRasterizerState` | `0x15ea35a` | `55 48 89 e5 41 57` (1, 3, 2) | Same handle/object ABI. Null selects master `+0x90`. Side-effect interface. |
| `_GfxShutdown` | `0x15ea42c` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly. Original reads `+0x180`, releases the master and clears the global. The caller at `0x149b835` ignores the result. |
| `_GfxReset` | `0x15ea46b` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly. Original sets `al=1`. The caller at `0x149ee6d` tests `al`. |
| `_GfxOnResetMasterContext` | `0x15ea49b` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly, passed as the self-handle to the setters. The caller at `0x149b43f` ignores the result. |

The five six-byte windows end after `push r15`, and the other three end
after `push rbx`. A five-byte branch would otherwise leave half an
instruction in the first group. The expanded decoded direct-branch scan found zero interior destinations.
See [Audit evidence](#audit-evidence) for coverage and undecoded output.

The max-texture query at `0x15e9829` writes to master `+0x188` at
`0x15e983a`. The fallback call at `0x15e99fb` passes 4×4 all-ones pixel
bytes (`64 x 0xff`), format ordinal `0xb` and type ordinal `0`. `_GfxInitializeTexture`
(`0x15ec43b`), `GetBytesPerPixel(0xb)` (`0x15c5df7`, returning `4` bytes/pixel,
uncompressed), and `GetOpenGLTextureFormat(0xb, 0)` (`0x15ede78`) map `(0xb, 0)` to
`internalFormat = 0x8058` (`GL_RGBA8`), `pixelFormat = 0x80E1` (`GL_BGRA`),
`pixelType = 0x1401` (`GL_UNSIGNED_BYTE`), matching little-endian
`MTLPixelFormatBGRA8Unorm` in Metal. The settings record ABI is in the
[function dossier](init/_GfxGetGraphicsSettings.md#fields).

## Replacement boundary

All eight initialization entries and the primary window entry need complete
replacement. Their original bodies reach GL directly, via state readers, or via
`Cocoa_GL_LoadLibrary` when `SDL_WINDOW_OPENGL` (`0x2`) remains set. No
displaced-instruction call-through is needed for the `_Gfx*` entries; the window
replacement clears `SDL_WINDOW_OPENGL` and delegates to unpatched
`_SDL_CreateWindow_DEFAULT` (`0x12d4430`). The startup boundary also includes
these sites:

| Site | Original window | Transfer and ABI |
| --- | --- | --- |
| Primary window entry `_SDL_CreateWindow` at `0x12cadf0` | `55 48 89 e5 48 8b 05 5d 76 af 00` (11 bytes: `push rbp; mov rbp, rsp; mov rax, [rip+...]`) | Compose beneath the placement callsite patch at `0x13cc1d7` without modifying placement. Clears `SDL_WINDOW_OPENGL` (`0x2`) and calls `_SDL_CreateWindow_DEFAULT` (`0x12d4430`), preventing `_Cocoa_GL_LoadLibrary` (`0x1391dc0`) from loading `OpenGL.framework` inside `_SDL_CreateWindow_REAL`. Secondary windows refuse via guard. |
| Swap interval call at `0x13cc1e4` | `e8 27 ef ef ff` (5 bytes), calls `SDL_GL_SetSwapInterval` at `0x12cb110` | Preserve call and return. The original takes the interval in `edi` and returns an int in `eax`. The historical bypass returns zero and the audited caller ignores the result. All other callers hit the guarded `_SDL_GL_SetSwapInterval_REAL` entry. |
| `_GfxLinkShader` at `0x15eb884` | `55 48 89 e5 48 89 f7` (7 bytes: `push rbp; mov rbp, rsp; mov rdi, rsi`) | Complete-instruction guard window (`5` bytes cuts mid-instruction into `mov rdi, rsi`). |
| `_GfxCreateVertexBuffer` at `0x15ebcb3` | `55 48 89 e5 41 57` (1, 3, 2 bytes) | Entry fail-stop before the original counter increment at `0x15ebcce`. The known caller passes the master in `rdi` and stores the original return pointer in `rax`. The body consumes data in `rsi` and 32-bit stride, count and usage in `edx/ecx/r8d`. The guard terminates the bounded run before any allocation or indirect dispatch. |

The historical [patch transaction](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_metal_boot_patch.c)
illustrates nearby relays and protection rollback. Its saved and encoded
arrays, `address + 5` page check, copying, restoration and text-cache
invalidation are fixed to five-byte callsites. E.3a must use the full audited
window for original-byte verification, saving, installation, restoration,
page ranges and instruction-cache invalidation. The six-byte entry
windows hold a five-byte jump followed by one NOP. The existing five-byte
callsites keep call and return semantics. For either transfer, calculate
the near-branch displacement from the end of the five-byte branch and
verify signed 32-bit range. A nearby relay must preserve argument and
ABI-relevant registers and the caller's return address. Entry wrappers
receive the ordinary System V stack alignment, 8 modulo 16 on entry,
and must align the stack before nested calls and preserve callee-saved
registers.

Preflight the whole set before any write, using host page granularity.
The decoded-branch scan supports local patch feasibility. Before installing
each selected site, verify its instruction boundaries and resolve any
material incoming-control-flow uncertainty on the admitted startup path.
All admitted windows must fit on a single page for the initial design.
Prevent concurrent execution through the affected windows while they
change, finish generated relays RX before use, invalidate every changed
window and restore original text protections. Failure to restore executable
visibility or original protection prevents continuation. E.3a verifies
these properties and rollback under Rosetta.

## Dispatch and fail-stop coverage

Every audited dispatch route across the pinned binary (`0x9d00`–`0x18c1687` `__TEXT,__text`,
6,668,557 decoded instructions, zero interior direct-branch hits across all 36 patch windows)
has an explicit E.3a disposition:

| Route | Location / window | Disposition | Notes |
| --- | --- | --- | --- |
| 44 imported OpenGL symbols (`glAlphaFunc`..`glViewport`) | Mach-O indirect stubs (`__DATA,__interpose`) | Guarded directly | Process-wide GOT/stub interposition traps all direct & dlsym-through-stub GL calls |
| `_GfxGetGraphicsSettings`, `_GfxInit`, `_GfxSet*State`, `_GfxShutdown`, `_GfxReset`, `_GfxOnResetMasterContext` | 8 audited entries (`0x15ed388`, `0x15e8ea0`, `0x15ea0bf`..`0x15ea49b`) | Replaced | Eliminates GL context creation, `PdxDetectWindow` (`0x15ed55a`), and `SOpenGL*::Init` GL dependencies |
| `_SDL_CreateWindow` | `0x12cadf0` (11B) | Replaced | Clears `SDL_WINDOW_OPENGL` beneath `0x13cc1d7` placement; prevents `_Cocoa_GL_LoadLibrary` in `_SDL_CreateWindow_REAL` |
| `SDL_GL_SetSwapInterval` startup call | Callsite `0x13cc1e4` (5B) | Replaced | Returns `0` for `CApplication::CreateApplicationWindow` only; all other callers hit `_SDL_GL_SetSwapInterval_REAL` |
| `_SDL_GL_LoadLibrary_REAL` | `0x1359a60` (6B) | Guarded directly | Covers public `_SDL_GL_LoadLibrary` (`0x12cb060`) and internal SDL callers (`GL_CreateRenderer`) |
| `_SDL_GL_CreateContext_REAL` | `0x135d970` (6B) | Guarded directly | Covers `_SDL_GL_CreateContext` (`0x12cb0c0`) and internal SDL callers (`0x15ed565` also unreachable via replaced `_GfxGetGraphicsSettings`) |
| `_SDL_GL_MakeCurrent_REAL` | `0x135cd80` (6B) | Guarded directly | Covers `_SDL_GL_MakeCurrent` (`0x12cb0d0`) and internal SDL callers |
| `_SDL_GL_DeleteContext_REAL` | `0x135dc30` (6B) | Guarded directly | Covers `_SDL_GL_DeleteContext` (`0x12cb140`) and internal SDL callers |
| `_SDL_GL_SetSwapInterval_REAL` | `0x135daf0` (6B) | Guarded directly | Covers all callers except replaced `0x13cc1e4` (including `_GfxInit` / `_GfxGetGraphicsSettings` which are replaced) |
| `_SDL_GL_GetProcAddress_REAL` | `0x135cf70` (7B) | Guarded directly | Covers `_SDL_GL_GetProcAddress` (`0x12cb070`) and internal SDL resolver (`SDL_GL_ExtensionSupported_REAL`) |
| `_SDL_GL_SwapWindow_REAL` | `0x135dba0` (6B) | Guarded directly | Covers `_SDL_GL_SwapWindow` (`0x12cb130`) and internal SDL callers |
| `_NSGLGetProcAddress` | `0x15d25a2` (6B) | Guarded directly | Blocks direct `dlopen`/`dlsym` GL symbol resolution |
| `_glewInit` | `0x15d2708` (5B) | Guarded directly | `_glewContextInit` (`0x15d2712`) verified called only by tail jump `0x15d270d` from `_glewInit` |
| 17 consequential `_Gfx*` entries (`_GfxClear`..`_GfxSetTextures`, incl. `_GfxLinkShader` 7B) | `0x15ea552`..`0x15ecbf2` | Guarded directly | Protects already-resolved GLEW pointers (`_GfxBeginScene` `0x15ea71f`, `_GfxCreateVertexBuffer` `0x15ebd00`) |
| `_SDL_CreateRenderer` (startup splash) | `0x13cc309` -> `0x12ca0d0` | Unresolved / blocking (E3-14) | Stops at `_SDL_GL_LoadLibrary_REAL` / `glGetString` prior to `_GfxInit`; proposed elimination at `0x13cc309` awaiting approval |

The [begin-scene contract](init/_GfxBeginScene.md) permits the original entry
only on an admitted path with a null current shader at master `+0x70` and
audited behavior of its remaining calls, including the replaced blend
setter. Stop before the unsupported branch if that condition fails. An
entry guard suffices if the admitted startup path has no use for BeginScene.

The historical [reset and continuation run](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-init/pr4/note.md)
faulted at PC zero with return RVA `0x15ebd02`. The verified boundary
for a future run is the preceding indirect call. Guard its enclosing
`_GfxCreateVertexBuffer` before admitting continuation past init. Eight
entry replacements alone leave this known route uncovered. E.3a still
needs its bounded live init result, deliberate guard controls and separate
evidence for engine shutdown and external process termination.

## Audit evidence

Retained under `$EU4_EVIDENCE_ROOT/research/live-metal-feasibility.hGpWSu/abi/`.

| File | SHA-256 |
| --- | --- |
| `gfx.asm` | `8eec8d805ec0bafbd451515f003973a3f905e3f684d6a3cd651e45c78bec9021` |
| `dispatch.asm` | `527e1b1581c9b3022678a55615084e88dd42e3016e6c4a11fd522e7163dea42e` |
| `review/settings-caller.asm` | `438042256d2223d054433f9047101cd89218b291f9286f7968ceadb55011819e` |
| `review/branch-scan.txt` | `da29c4f16f4c784c03db6041a2e53272c5febc618665374d9fbdecaedf629ae9` |
| `review/scan-branches.py` | `983a6518e1c4181ddf2e747b5021f5b9e6fdfcc9aa8c7b7f5f5844cc8d0f1a69` |

Run `xcrun llvm-objdump -d` on the pinned executable and give the output
to the retained scan. It examines the emitted executable sections
`__TEXT,__text`, `__TEXT,__stubs` and `__TEXT,__stub_helper`. It counts
decoded direct calls and jumps (including conditional and loop branches)
with numeric targets and checks for destinations strictly between each
window's start and exclusive end. The tool exited successfully and
reported 24,258 lines with `<unknown>` in `__text`. Those lines and
indirect transfers provide no reachability evidence. Zero decoded
interior destinations is the scoped result. Symbol and import inspection
used `xcrun nm -nm`, `xcrun otool -Iv` and `xcrun dwarfdump --uuid`.
No original process was launched or patched.
