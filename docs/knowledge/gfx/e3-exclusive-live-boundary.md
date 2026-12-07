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
recorded, and the window-isolation probes never observed a game window
(`window_count = 0` across all samples). The engine therefore reached
imported GL **before window creation and before any audited init entry**.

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

## Open question

How must the exclusive path treat the startup SDL renderer-creation route:
interception with evidence about the engine's use of the SDL renderer,
verified elimination, or a guarded enclosing entry (which would require a
new patch-window audit beyond the E.0d audited surface)? No established
evidence currently distinguishes these treatments. Do not stub the probe's
return value: fabricating GL strings would assert unobserved engine state.