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
| `_GfxGetGraphicsSettings` | `0x15ed388` | `55 48 89 e5 41 57` (1, 3, 2) | `edi`, `esi`, `edx` carry 32-bit inputs, `rcx` points to the caller settings. The caller at `0x14a1a80` reads the settings and ignores the result register. |
| `_GfxInit` | `0x15e8ea0` | `55 48 89 e5 41 57` (1, 3, 2) | `rdi` points to the init descriptor, `rsi` to the success byte. The caller at `0x149ada9` saves `rax` as its master and separately tests the byte. The retry at `0x149ae0a` also saves `rax`. |
| `_GfxSetBlendState` | `0x15ea0bf` | `55 48 89 e5 41 57` (1, 3, 2) | `rdi` is the handle, dereferenced once, and `rsi` is the object. Null selects master `+0x80`. Side-effect interface. |
| `_GfxSetDepthStencilState` | `0x15ea261` | `55 48 89 e5 41 57` (1, 3, 2) | Same handle/object ABI. Null selects master `+0x88`. Side-effect interface. |
| `_GfxSetRasterizerState` | `0x15ea35a` | `55 48 89 e5 41 57` (1, 3, 2) | Same handle/object ABI. Null selects master `+0x90`. Side-effect interface. |
| `_GfxShutdown` | `0x15ea42c` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly. Original reads `+0x180`, releases the master and clears the global. The caller at `0x149b835` ignores the result. |
| `_GfxReset` | `0x15ea46b` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly. Original sets `al=1`. The caller at `0x149ee6d` tests `al`. |
| `_GfxOnResetMasterContext` | `0x15ea49b` | `55 48 89 e5 53` (1, 3, 1) | `rdi` is the master directly, passed as the self-handle to the setters. The caller at `0x149b43f` ignores the result. |

The five six-byte windows end after `push r15`, and the other three end
after `push rbx`. A five-byte branch would otherwise leave half an
instruction in the first group. A full executable direct-branch scan found
zero destinations strictly inside these windows. This check covers decoded
direct branches. Indirect reachability remains constrained by the admitted
call path and runtime guards.

The init query at `0x15e9829` writes the maximum texture dimension to master
`+0x188` at `0x15e983a`. The fallback call at `0x15e99fb` passes a
4×4 block of all-ones pixel bytes, format ordinal `0xb` and type ordinal
`0`. These operands alone establish no Metal pixel-format mapping.
Graphics settings reads a sample count at record `+0` and writes the
support byte at `+4` (`0x15ed733`–`0x15ed755`). Keep caller-owned
records and update the support byte in place. The other record bytes remain
unmapped here.

## Replacement boundary

All eight entries require complete replacement for exclusive Metal startup.
Their original bodies include GL work directly or through state readers. No
displaced-instruction call-through is needed. A five-byte near entry jump
with NOP padding to the checked boundary can use the historical nearby
relay design when a direct branch cannot reach. The relay's indirect tail
jump preserves argument registers and the caller's return address. On entry
the System V stack is 8 modulo 16. The replacement preserves the ordinary
callee-saved registers and aligns the stack to 16 before nested calls.
A callsite replacement instead has to preserve the original call and return
shape.

The historical [patch transaction](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_metal_boot_patch.c)
is precedent for proximity checks, copying original text pages, executable
protection changes and instruction-cache invalidation. E.3a must preflight
the whole set, stop concurrent execution at patch sites during installation,
use the host's actual page granularity, finish generated relays RX before use,
invalidate each changed window, and restore RX protection on original text.
Protection or restoration failure must prevent continuation. Verify executable
visibility and rollback on Rosetta in E.3a. The static audit establishes no
guarantee about Rosetta's cached translations or current protection policy.

## Dispatch and fail-stop coverage

| Dispatch form | Pinned example | E.3a control and coverage |
| --- | --- | --- |
| Imported GL stub | `glClear` at `0x18c25c4`, `glDrawArrays` at `0x18c2600`, `glGetIntegerv` at `0x18c2636`, from the Mach-O indirect symbol table | Verify import interposition with a deliberate call through each admitted route. A trap there covers that import binding. |
| In-image SDL GL entry | `SDL_GL_CreateContext` at `0x12cb0c0` jumps through the built-in SDL table. SetSwapInterval, MakeCurrent, SwapWindow and DeleteContext are also in-image entries. | Guard a verified entry or its enclosing call path. The historical startup bypass at callsite `0x13cc1e4` targets `0x12cb110`. It covers that callsite only. Track any reached SDL real implementation that bypasses the entry. |
| Resolver | `SDL_GL_GetProcAddress` at `0x12cb070` jumps through the SDL table. Its real implementation at `0x135cf70` can dispatch via the video-device callback. `glewInit` at `0x15d2708` tail-jumps to its in-image context initializer. `NSGLGetProcAddress` at `0x15d25a2` uses OpenGL framework lookup through `dlopen` and `dlsym`. | Remove the replaced startup paths to those resolvers and guard any reachable resolver entry or enclosing path. Keep unrelated host lookups outside these guards. |
| Already resolved pointer | `_GfxCreateVertexBuffer` at `0x15ebcb3` dispatches through the GLEW buffer-generation slot at `0x15ebd00`. `_GfxBeginScene` at `0x15ea6df` has the shader-dependent indirect call at `0x15ea71f`. | Guard the enclosing unreplaced entry before its side effects if the path is outside admitted semantics. Resolver guards cannot account for existing pointers. |
| Unreplaced consequential engine entry | `_GfxPresent`, `_GfxCreateShader`, `_GfxSetTextures`, and the draw entries have separate [inventory](inventory.md) records. | Apply targeted entry guards on the scoped startup path. Report the first unverified indirect route or unsupported engine entry and end that run before dispatch. |

The historical [reset and continuation run](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/metal-init/pr4/note.md)
faulted at PC zero with return RVA `0x15ebd02`. The verified boundary
for a future run is the preceding indirect call. Guard its enclosing
`_GfxCreateVertexBuffer` before admitting continuation past init. Eight
entry replacements alone leave this known route uncovered. E.3a still
needs its bounded live init result, deliberate guard controls and separate
evidence for engine shutdown and external process termination.

Disassembly, symbol and import listings, caller windows and the direct-branch
scan are retained under
`$EU4_EVIDENCE_ROOT/research/live-metal-feasibility.hGpWSu/abi/`. The
static tools were `xcrun llvm-objdump -d`, `xcrun nm -nm`,
`xcrun otool -Iv` and `xcrun dwarfdump --uuid`. No original process was
launched or patched for this audit.
