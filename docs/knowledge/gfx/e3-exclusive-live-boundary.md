# Exclusive live startup boundary (E.3a observation)

**Evidence tier:** authentic original EU4 execution (operator-authorized
bounded live session) under the E.3a exclusive-Metal shim, corroborated by
static reading of the pinned executable (SHA-256
`b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`).

## Observation

The exclusive-Metal shim installed successfully (image base `0x100000000`,
27 patch sites: 8 replacements, 1 callsite, 18 guards; 44 imported-GL
interpose traps). The bounded run then fail-stopped at the first imported GL
entry, `glGetString`, with caller return RVA `0x135d062`. The report contains
no replacement initialization or handoff event, and its single probe
observed zero qualifying game windows.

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
2. **Sole engine caller & lifetime of the SDL renderer:** Exhaustive disassembly across `0x100009d00..0x1018c1000` finds only **one** non-SDL callsite for `_SDL_CreateRenderer` (`0x12ca0d0`): `0x1013cc309` (`5` bytes `e8 c2 dd ef ff`) inside `CApplication::CreateApplicationWindow` (`0x1013cbfb8`). No persistent engine field stores the returned `SDL_Renderer *`; it lives solely in `%r12` while loading `"gfx/loadingscreens/init.bmp"` (`0x1013cc2cc..0x1013cc396`), attempts `SDL_CreateTextureFromSurface` / `SDL_RenderCopy` / `SDL_RenderPresent`, and immediately calls `SDL_DestroyTexture`, `SDL_DestroyRenderer`, and `SDL_FreeSurface`. `_SDL_CreateRenderer_REAL` (`0x1012e15c0`, `6`-byte prologue `55 48 89 e5 41 57` — verified via `llvm-objdump`: `pushq %rbp; movq %rsp, %rbp; pushq %r15`) and `0x1013cc309` both have zero decoded interior direct-branch targets in `__TEXT`.
3. **Null-safe splash skip in `CreateApplicationWindow`:** If `_SDL_CreateRenderer` at `0x1013cc309` returns `nullptr`, `_SDL_CreateTextureFromSurface_REAL(nullptr, ...)` (`0x1012e2b8f`) sets `"Invalid renderer"` and returns `nullptr`, jumping cleanly over `SDL_RenderCopy` and `SDL_RenderPresent` (`0x1013cc31f: je 0x1013cc383`), and `_SDL_DestroyTexture_REAL(nullptr)` / `_SDL_DestroyRenderer_REAL(nullptr)` return safely after null checks (`0x1012e2a17`, `0x1012e8ab7`).
4. **No Metal or Cocoa-software SDL driver exists in pinned SDL 2.0.14:** `_render_drivers` (`0x101d6b410`) contains `[opengl, opengles2, software, NULL]`. `_SW_CreateRenderer` (`0x10130e680`) calls `_SDL_GetWindowSurface_REAL` (`0x10135c086`), which returns `nullptr` when `CreateWindowFramebuffer (+0x110)` or `UpdateWindowFramebuffer (+0x118)` is null; `_Cocoa_CreateDevice` (`0x101392da0`) leaves both null.
5. **Hidden OpenGL load via `_SDL_CreateWindow_REAL` (`SDL_VIDEO_EXTERNAL_CONTEXT`):** Disassembly of `_SDL_CreateWindow_REAL` (`0x101359460`) shows at `0x1013594ff..0x101359555` that when neither `SDL_WINDOW_VULKAN` (`0x10000000`) nor `SDL_WINDOW_METAL` (`0x20000000`) is set, SDL 2.0.14 calls `_SDL_GetHintBoolean_REAL("SDL_VIDEO_EXTERNAL_CONTEXT", 0)` (`0x1012bcfd0`) and **re-adds `0x2` (`SDL_WINDOW_OPENGL`)** (`0x10135954c: orl $0x2, %ecx`) unless `SDL_VIDEO_EXTERNAL_CONTEXT` is enabled, causing `0x101359755` to invoke `_Cocoa_GL_LoadLibrary` directly (`window` post-check in `wrapper_sdl_create_window` caught this on the first live run at `dsh-metal-z_vz55z4`). Setting `setenv("SDL_VIDEO_EXTERNAL_CONTEXT", "1", 1)` and stripping `0x2` before delegating to `_SDL_CreateWindow_DEFAULT` (`0x12d4430`) creates the Cocoa `NSWindow` with `SDL_WINDOW_OPENGL` cleared, without loading `OpenGL.framework`, and without attaching a competing SDL `CAMetalLayer`.

## E3-14 resolution and retained authentic observation

With operator authorization (`E3-14`), [eu4_metal_live.mm](../../../renderer/live/eu4_metal_live.mm) eliminates splash renderer creation at callsite `0x13cc309` (verifying main-thread primary-window pre-init state and returning `nullptr`), guards `_SDL_CreateRenderer_REAL` at `0x12e15c0` as `prohibited_gl_dependency`, and sets `SDL_VIDEO_EXTERNAL_CONTEXT=1` while clearing `0x2` in `wrapper_sdl_create_window`.

Bounded authentic execution under BetterDisplay isolation (`$EU4_EVIDENCE_ROOT/research/dsh-metal-elp5vr6b/metal-live`, `libeu4-metal-live.dylib` SHA-256 `1e972c906f4732ba7beda9f2361058a9da5af3d54781033f11e018e17e44538c` built at `6efe060a`, PID `86972`) established exclusive initialization for that deployed artifact.
- Events observed: `shim_installed` -> `_SDL_CreateWindow` (`opengl_flag_cleared`) -> `SDL_CreateRenderer splash callsite` (`returned_null`) -> `_GfxInit` (`handoff_ok`: `layer_attached`, `init_success`) -> `_GfxCreateDepthStencilState` (`0x15e9d61`, caller `0x149aed6` in `CGraphics::InitGfx`) -> `stopped` (`expected_unsupported_engine_boundary`).
- Postconditions & safety: `executable_identity_verified: true`, `init_succeeded: true`, `handoff_verified: true`, `context_active: true`, `gl_trap_count: 0`, `prohibited_gl_count: 0`, `invariant_failure_count: 0`, `premature_stop_count: 0`, `isolated: true` (`61` BetterDisplay window-isolation probes, `EU4 Test`), `loaded: true`, `cleanup: {exit_code: 0, reaped: true}`, `settings.restored: true`, and cold `tools.capture verify --out ...` accepts the retained run with `protocol_outcome: "accepted_continuation"` (primary and alternate `display-restoration.json` checks verified; `--current` against the rebuilt post-review `libeu4-metal-live.dylib` reflects the updated binary digest without re-running EU4).
- Subsequent post-live hardening adds the remaining 13 `replace-metal` guards (`R1`, bringing the shim table to 114 rows), atomic `ctx` rollback before engine header release (`R2`/`S22`), three-state master ownership (`None`/`Failed`/`Active`) across init failure, fullscreen retry (`0x149ae0a`), and `_GfxShutdown` (`0x149b835`) with pre-dereference pointer checks (`R3`/`R13`), zeroed deferred `+0xac..+0xc3` viewport and positive window-dimension enforcement (`R14`), mutex-synchronized `LiveRuntime` and out-of-lock teardown (`R15`), post-reserve fallback-texture rollback testing (`R16`), explicit `--live-capture-mode` DSH launcher propagation (`R11`), fail-stop `_exit(1)` on unpublished terminal reports (`R6`), structured `init_witness` capture (`R7`), mandatory primary+alternate `display-restoration.json` and admitted continuation boundary/event verification (`R4`/`R5`), documented `_GfxIsOpenGL`/`_GfxGetRenderType` (`SDL_Init` / coordinate-convention) retention (`R8`), and removal of `GfxInitEnv`/callback indirection in favor of direct typed adapter calls (`S29`–`S35`).
- Verified next continuation frontier (E.3b): `CGraphics::InitGfx` calls `_GfxCreateDepthStencilState` at `0x149aed1` (return RVA `0x149aed6`).

Each materially changed artifact requires its own [E.3a acceptance observation](../../plans/stage-e3-exclusive-live-metal-integration.md).
Current native reports must include the returned, self and globally stored master
identities, owning adapter and device joins, native depth object, fallback
registration and texture shape, capability bytes, and exact default-state
records. Cold verification exempts the retained pre-witness report by its
exact digest. The [native host](../../../validation/live_host.mm) reads the
fixed white fallback pixels and distinguishes backend descriptor rejection
from an injected nil return at the native texture allocation call. Both
controls retry the same pointer without consuming a texture index.

## Authorized observation of the corrective artifact

The 30-second bounded run of source
`79265d7da45fb814b8e60c775cc8eb74fda77feb` and dylib SHA-256
`e30011bfdce9d5d49a787084834c2aa11961c44c3d1b4c6f6eceb4612a5978fc`
is retained under `$EU4_EVIDENCE_ROOT/research/dsh-metal-2je7tlk9/metal-live`.
The shim reported installation and then trapped `glGetString`. The report
contains no replacement initialization or handoff event. The window probes
observed no qualifying game window.
The process exited naturally at zero and was
reaped. All 51 samples showed zero game windows, the expected display and
no game foreground activation. Settings restoration passed for both paths.
The display snapshots with the explicit focus-guard plan are under
`$EU4_EVIDENCE_ROOT/research/e3a-79265d7d-xuc06rp1`. Physical and virtual
display identities and geometry matched before and after the run.

Cold verification with `--current` bound both current binaries and classified
the run as `pre_window_diagnostic_stop`. The native report SHA-256 is
`7e18d292703ef1c4d2261888774f091adf41d497ba926139d3dc05a0b5c60adc`.
The launch receipt SHA-256 is
`7ae4c665f2bf8644b4a04047dbaeb3d44a4fc8bb09c3b049268e4534295b5dd1`.

Caller return RVA `0x15d272a` follows the `glGetString(GL_VERSION)` call at
`0x15d2725` in pinned `_glewContextInit` (RVA `0x15d2712`). The installed
inventory guards `_glewInit` at `0x15d2708`. The decoded direct callers of
`_glewInit` are the original `_GfxInit` and `_GfxGetGraphicsSettings` bodies.
The scan found only the original `_glewInit` tail jump directly targeting
`_glewContextInit`. The observed call establishes execution of the GLEW body
but leaves its incoming path and effective patch visibility unresolved.
The run did not exercise the corrected default objects, fallback or witness.


### Offline differential and limits

Both retained requests bind the same executable digest. The shim verifies the
pinned Mach-O UUID `3D5A8461-D565-39CF-A5AF-6BF403B85BB9`. Both window-probe
receipts specify display ID 6, origin `1755,27` and window size `1728×1117`.
Both record settings restoration. The deployed Metal digests differ. The
failed run retains the approved libraries and digests, pinned procedure and
explicit focus-guard plan in its operator binding and display snapshots.
The successful directory lacks that binding, the effective environment,
a complete settings snapshot and the loaded image base. The older dylib
UUID and linker map are unavailable in that receipt. The source launchers
append the Metal dylib after placement and focus isolation in the same order.
The failed run's placement dylib imports executable-memory protection APIs.
Its constructor patches `0x13cc1d7`, sharing a text page with the two live
startup callsite patches at `0x13cc1e4` and `0x13cc309`. The placement window
does not overlap those windows or the GLEW and initialization windows.
This establishes a second text writer in the process. Its effect on the
observed GLEW route remains unestablished. The bound focus-isolation dylib
has no executable-memory protection imports. These records support a scoped
comparison of startup observations.

Across the two source revisions, the original 57 binary windows retain
their RVAs and lengths and 13 guarded windows are added. The writable-copy,
instruction cache invalidation and original-protection transition are the
same in the two patch commit loops. The earlier run reports window creation
15.687 seconds after shim installation. The failed run traps after 15.513
seconds. That timing leaves both original callers in scope.

The focused decode, fixup inspection and raw address scan are retained under
`$EU4_EVIDENCE_ROOT/research/e3a-dispatch-offline.ssdixw`. The literal preferred
addresses of the two GLEW functions and the two graphics entries occur only
as `LC_SYMTAB` symbol values in the on-disk executable. The inspected fixups
and decoded references supply no alternate incoming route. Runtime-computed
addresses and effective translated execution remain unobserved.

In particular, the original settings probe creates its own SDL detection
window and calls `_glewInit` at `0x15ed576`. A sampled count of zero can
miss an internal window. The absence of replacement events leaves entry to
the original settings or init bodies unresolved. The
`pre_window_diagnostic_stop` outcome names a verifier classification based
on placement and initialization observations.

The patch transaction now reads back every window and applicable relay after
the full commit and checks final protection. The Rosetta host exercises
cold and previously executed calls through file-backed Mach-O text, including
an entry that tail-jumps and a patched callsite. It detects corrupted
publication and checks rollback. These controls demonstrate behavior in the
host. Authentic execution through the patched entries and the original
`GetDefault*` descriptor comparisons remain acceptance requirements.

## Diagnostic run and dispatch cause

The authorized diagnostic run used dylib SHA-256
`226eebb38a56c8fc82e12159a1a343aaf9f3f19456eee8e1bf93cd7a05e97384`.
The native observation is under
`$EU4_EVIDENCE_ROOT/research/dsh-metal-4c0mab8x/metal-live`. Its
`game.stderr` SHA-256 is
`d2616947b5bf270d7f47994beca9f93cf54fb7c80e90e9e9fd5a032689774b5b`.
Cold `--current` verification reproduced the diagnostic stop. All 52
samples showed zero qualifying game windows and no EU4 foreground
activation. Natural exit zero, reaping, settings restoration and unchanged
physical and virtual displays were verified.

The stack placed `0x15d272a` above `0x15ed57b` and `0x14a1a85`. Pinned
disassembly identifies those lower frames as the original settings probe's
return from calling `_glewInit`, and the return from
`CGraphicsSettings::Init` calling that probe. The reads at the settings,
init and GLEW guard windows showed the pinned original bytes. No expected
encoded windows were emitted by the diagnostic transaction lookup.

Inspection of the **deployed diagnostic Mach-O** resolves this observation.
Its patch table was in zero-filled storage. The shim constructor precedes
the C++ initializer that writes the table, since guard dispositions were
constructed through the ordinary `stop_str` call. The patcher skipped every
zero-RVA row, then treated an empty transaction as a successful readback.
That accounts for both the reported publication event and original entry
execution. The observed route follows the original direct calls and
tail jump. It requires neither an alternate entry nor execution of stale
translations over patched bytes.

The corrected constructor obtains the inventory through its existing
accessor, which initializes the table on first use. Empty binary
transactions now fail. Host startup checks inventory availability before
`main`, and the transaction control checks empty input refusal. The
initializer-order disassembly and verification output are retained under
`$EU4_EVIDENCE_ROOT/research/e3a-dispatch-live-460s01ip`. The corrected dylib was then evaluated in the separate acceptance run below.

## Deployment initializer order

The accepted deployment dylib's `__TEXT,__init_offsets` lists exactly two
module initializers: the attributed `eu4_live_constructor` and
`__GLOBAL__sub_I_eu4_metal_live.mm`, in that order. The attributed
constructor therefore still precedes the C++ global initializer; the
corrected inventory survives because its accessor owns first-use
initialization.

The global initializer itself only registers
`(anonymous namespace)::LiveRuntime::~LiveRuntime` for `g_rt` through
`__cxa_atexit`; it writes no global. `g_rt` is zero-filled `__DATA,__bss`
storage whose default member initializers are all constant, so the object
needs no dynamic initialization. The other constructor-accessed globals
(`g_request`, `g_identity`, `g_report_lock`, `g_stopping`) are likewise
constant-initialized, and the function-local inventory carries the compiler's
first-use guard (`__ZGVZ14eu4_live_sitesE5sites`). No object read by the
constructor has an unexecuted dynamic initializer. The `EU4_LIVE_TESTING`
constructor assertion therefore remains a host regression control, not a
deployment dependency.

The x86-64 deployment probe in [tests/test_live.py](../../../tests/test_live.py)
loads the built dylib and reads the exported `eu4_live_sites()` inventory:
`114` rows, `70` binary patch sites, `44` interposition traps, every binary
RVA nonzero and every trap RVA zero.

## Accepted authentic initialization on the corrected artifact

The operator-authorized 30-second bound ran the pinned executable with the
unmodified deployment dylib built from
`ca1e129a6c2b830c5abac08f62e3446d3f7e6aa9`, SHA-256
`d21ef3b4be49f8c98af178b4a1cbebed31b1ae4a4e9c7d7cca249231f98ad5b7`.
The observation is retained under
`$EU4_EVIDENCE_ROOT/research/dsh-metal-ym9em9xi/metal-live`. Separate cold
verification with `--current` returned `accepted_continuation`.

The patched dispatch reached window creation, skipped SDL splash renderer
creation, attached the child-view layer and completed replacement
`_GfxInit`. The admitted initialization path checked all three original
`GetDefault*` descriptors against the pinned records before reporting
success. The native witness verified the CPU state, master and adapter
identities, common Metal device, native depth object and registered fallback.
The run stopped at the expected unsupported `_GfxCreateDepthStencilState`
entry (RVA `0x15e9d61`, return RVA `0x149aed6`). Prohibited GL, invariant
failure and premature-stop counters were zero. Authentic scope ends at
that continuation boundary. First engine-driven GPU execution and
presentation remain unestablished.

Of 63 isolation samples, ten confirmed qualifying placement on `EU4 Test`.
No sample observed EU4 in the foreground. The process exited naturally at
zero and was reaped. Both settings paths were restored, and before and
after display inventories matched. The operator binding, display inventories
and independent cold check are retained under
`$EU4_EVIDENCE_ROOT/research/e3a-ca1e129a-ijp3expz`.

| Receipt | SHA-256 |
| --- | --- |
| Native milestone report | `63f2da88d692a2d76d079ca46805da72e4a321c008afe123f96368ee32c85d14` |
| Process-owner launch receipt | `66b9c20c0f45571db92c817e5f6716370bc22fce00172ec39524f1647030ebd8` |
| Settings restoration | `5471b9202caa64ec63e735f7807e7ad266b9eddf3cad18712a916f273fe05ebd` |
| Cold current-artifact verification | `8c3862ca5e54a5fe0ff5281f961c1b5d3cef9491d6bf532764f9fbe996ec9284` |

The final review corrections that follow this acceptance are test-only: the
native host controls, the deployment inventory probe and documentation changed,
while the deployment dylib and linker map retain the digests recorded above.
The acceptance therefore remains applicable to the current head.

## Stage E.3b implementation and open live acceptance

The accepted E.3a artifact observed `CGraphics::InitGfx` calling
`_GfxCreateDepthStencilState` at `0x149aed1` (return `0x149aed6`). Static
disassembly of the same pinned executable extends that frontier:

- `CGraphics::InitGfx` (`0x149a824`) also creates three more depth-stencil
  states (`0x149aeef`, `0x149af10`, `0x149af70`) and five rasterizer states
  (`0x149af96`, `0x149afb0`, `0x149afd1`, `0x149aff2`, `0x149b045`), then calls
  `CGraphics::OnResetDevice` (`0x149b42c`).
- The first frame's `CGraphics::BeginScene(true)` (`0x149d202`) calls
  `_GfxBeginScene` and then tail-calls `_GfxClear` with `edi = 7` and a null
  clear-colour pointer (`0x149d248`). The clear therefore covers colour, depth
  and stencil and uses the pinned default colour `(0, 0, 1, 0)`.
- `_GfxClear` reads its scissor from `+0xbc/+0xc0/+0xb0/+0xac`
  (x, y, width, height). `_GfxSetRenderTarget(handle, nullptr)` establishes
  that rectangle from the window size and stores `nullptr` at `+0x78`; the
  default target is therefore selected before the first clear even though no
  explicit target object exists.

The implementation translates those six entries and admits exactly this path:

| Entry | Translation |
| --- | --- |
| `_GfxCreateDepthStencilState` (`0x15e9d61`) | 0x4c-byte engine header, descriptor copy at `+0x24`, exact `SOpenGLDepthStencilState::Init` enum/field conversion |
| `_GfxCreateRasterizerState` (`0x15e9db2`) | 0x2c-byte header, descriptor copy at `+0x10`, exact fill/cull conversion |
| `_GfxCreateBlendState` (`0x15e9d11`) | 0x48-byte header, descriptor copy at `+0x24`, exact blend/op/mask conversion |
| `_GfxBeginScene` (`0x15ea6df`) | Refuses a current shader; applies the default blend snapshot |
| `_GfxSetRenderTarget` (`0x15ed004`) | Only `nullptr`: resolves the lazy default target and rewrites the viewport/scissor fields |
| `_GfxClear` (`0x15ea552`) | Canonical `Eu4Clear` with the pinned mask, colour, depth 1.0, stencil 0, scissor and writable masks |

`_GfxCreate*State` allocations are ordinary `operator new` blocks recorded in a
bounded registry; the null-safe destroy guards release only registered headers
and refuse master-owned or foreign pointers. The lazy default target is a
single `EU4_ATTACHMENT_UNDEFINED` 0x8058 target with 32-bit depth and 8-bit
stencil at the master's positive window extent. The first full clear defines
all three attachments, so the retained boundary is an **integration
checkpoint**: omitting the clear leaves undefined storage and readback refuses.

The boundary protocol adds the selector and output fields
(`checkpoint`, `checkpoint_out_dir`) to `eu4-metal-live/v1`, and the report
reports `ops_executed`, `checkpoint_reached`, `checkpoint_kind`,
`checkpoint_image`, `checkpoint_witness` and their SHA-256 values. The
`checkpoint-clear.json` witness binds the executable, library and request
identities, the reached `_GfxClear` boundary, the canonical operation, the
target extent, the retained image digest and the pre-operation undefined
attachments. Host controls exercise the seam on ARM64 and x86-64.

## Authentic E.3b live frontier and historical accepted checkpoint

Operator-authorized bounded sessions under the §12 BetterDisplay procedure
advanced the exclusive-Metal frontier from the accepted E.3a initialization to
the first shader-dependent effect path. The last authentically observed development artifact
(second corrective pass, x86-64 dylib SHA-256
`7429bf8459d37bcc3f01d3c1454b48d3d7a4afecdf5b96134d5b02ebe66a48ca`)
passes clean initialization, window handoff and `accepted_continuation` at
`_GfxBuildAndAddVertexShader` (RVA `0x15eb352`, return RVA `0x1511eba` in
`CreateEffectFromFileNew`).

The reached order was established by successive authenticated runs, each
stopping on the next guarded entry:

| Reached entry | RVA | Caller | Run directory |
| --- | --- | --- | --- |
| `_GfxCreateVertexBuffer` | `0x15ebcb3` | `0x14d44e4` `CPdxParticleObject::OnResetDevice` | `dsh-metal-3a353w7_` |
| `_GfxSetViewPort` | `0x15ea4f8` | `0x149b21f` `CGraphics::InitGfx` | `dsh-metal-6spv8jl4` |
| `_GfxCreateTexture` | `0x15ec61d` | `0xedf2ee` `CEU3Graphics::LoadLoadingScreens` | `dsh-metal-tzflkhbv` |
| `_GfxCreateSampler` | `0x15ecf12` | `0x15120c5` `CreateSamplers` | `dsh-metal-h_m98ule` |
| `_GfxCreateShader` | `0x15eae97` | `0x1511e8d` `CreateEffectFromFileNew` | `dsh-metal-t6feeb6e` |
| `_GfxBuildAndAddVertexShader` | `0x15eb352` | `0x1511eba` `CreateEffectFromFileNew` | `dsh-metal-wtcm5wul` (checkpoint request) |
| `_GfxAddVertexShader` | `0x15eafae` | `0x1511eba` `CreateEffectFromFileNew` | `dsh-metal-28jo5l6w` |
| `_GfxAddPixelShader` | `0x15eb425` | `0x1511f18` `CreateEffectFromFileNew` | `dsh-metal-28jo5l6w` |
| `_GfxLinkShader` | `0x15eb884` | `0x1511f76` `CreateEffectFromFileNew` | `dsh-metal-28jo5l6w` |
| `_GfxClear` | `0x15ea552` | `0xedfbef` `CEU3Graphics::ShowBasicLoadText` | `dsh-metal-4rue2oby` |

The accepted continuation observation is
`$EU4_EVIDENCE_ROOT/research/dsh-metal-jvs7bxgt/metal-live`: native report
SHA-256 `67a6e4fe03daf18445f078dab8f6170962086ddfb063311298b88140a393730c`,
launch receipt SHA-256
`c11ec3a60c13be3cc9df49a08a04aec01c17981249768309749c6057be61f908`.
Process exit was natural zero, reaped, and both settings and display were
restored. Cold `capture verify --current` reproduces `accepted_continuation`.
The corrected checkpoint request at
`$EU4_EVIDENCE_ROOT/research/dsh-metal-616ne228/metal-live` is rejected as
`checkpoint_not_reached` by both live settlement and cold verification.

The third corrective candidate (`ebdd306d…ddb5580`) adds the restored BGR24
format predicate, corrected mapping-gap admission and the merged regression
controls. It has host and development-qualification evidence only; no new
authentic session was run for it. Its measured linker map is
`dd70a89f45d79017b3100989894b207e3bc9c7366cc841f6ba235d1d7d41a561`.

The loading-screen texture descriptor observed at `LoadLoadingScreens` is
`2048x1536`, format enum `9` (GL_RGB8 / GL_BGR / GL_UNSIGNED_BYTE), one
level, image size `2048*1536*3`. The live translation retains the original `_GfxCreateTexture` wrapper and
replaces only `_GfxInitializeTexture`; only the latter's fresh 0x44-byte
destination from the retained allocator is admitted, and the
`CTextureHandler::ReloadTexture` route is refused once the header is
registered. The sampler conversion remains a narrow startup-header
reconstruction; sampler execution and shader-visible sampling are not
qualified. it preserves the engine header's
original `0x8051/0x80e0/0x1401` fields and expands each BGR row into a BGRA8
Metal resource. This is a scoped live storage reconstruction, not evidence
that RGB24 sampling is qualified. Descriptor extents and the payload byte
count are validated with 64-bit arithmetic before conversion.

**Accepted checkpoint:** the loading-screen shader path is admitted from a
digest-bound prepared program index. Seven reached stage pairs (five unique)
and their engine attribute-link layouts were retained at
`$EU4_EVIDENCE_ROOT/research/dsh-metal-28jo5l6w/metal-live`; the prepared index
SHA-256 is
`259a6e62ece71e15a0acd6b6c4d95fd12c166019f57a625e3bf151560eb7df14`. The live
run at `$EU4_EVIDENCE_ROOT/research/dsh-metal-4rue2oby/metal-live` reached and
retained the first full default-target clear in
`CEU3Graphics::ShowBasicLoadText` (`_GfxClear` `0x15ea552`, caller
`0xedfbef`, tail-called through `CGraphics::ClearScene`; corrected 2026-12-11
after authentic O trace `dsh-trace-4zbqx12u`). The native report SHA-256 is
`21266fa0baf8faa278210c346db08513abf42af2543494a011e6e50f0716b1fd`, the
`1728x1117` BGRA8 image SHA-256 is
`f76f6c897c6e9d8412dabe16f1c24f41f96220b67360d1831b8fff119ff6712e`, and the
witness SHA-256 is
`0c162047adea87d33d0ba3958361af2ad4414bf52b05031c2f87478ea483103d`.
Cold `capture verify --current` reproduces `accepted_checkpoint`.

This is an integration checkpoint: the default back buffer is undefined before
the clear, no draw was reached, and the shader/texture admissions are not
causally qualified. The incremental backend projects the 11-level texture to
its base level; no sampled draw preceded the clear. Exact draw semantics,
sampler orientation, mip-chain sampling and causal omission remain open.

The consolidated implementation at source commit
`6f98e9f79d3ce67604c65a794ef4e308136f41c6` executed live in run
`dsh-metal-jf2potu8` with artifact
`ab7cf76bf85253a1535fd2840cbd5a98d877343f09660e1bd2f8bb7e64f5564b`. The
checkpoint was accepted at `_GfxClear` with a 1728x1117 BGRA8 image whose
SHA-256 `f76f6c89…f6712e` matches the historical clear. The prepared
association was derived from the retained `28jo5l6w` shader sources and program
documents; live stage/interface matching admitted them, and the engine-name
ABI finding is recorded in E.0b. The specialized observation/preparation/
verification pipeline remains retired; preparation and provenance are
research-owned. This is an authentic consolidated execution, not a fresh
observation and not independent qualification. The later V01–V06 artifact
`31fbbc9b` executed in run `dsh-metal-08_85t3f`, which accepted `_GfxClear` with
the same image; see the status final identity table. No merge or E.3c is
authorized.
