# `_GfxReset`

entry_rva: `0x00000000015ea46b`
name: `_GfxReset`
instruction_count: 17
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `GetOpenGLContextBlendState`, `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 17 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `GetOpenGLContextBlendState` at instruction `0x00000000015ea478`. Non-logging calls, in first-seen order: `GetOpenGLContextBlendState`, `GetOpenGLContextRasterizerState`, `GetOpenGLContextDepthStencilState`.
- `inferred`: Copies the current GL rasterizer, depth-stencil, and blend state into the master at +0x54, +0x30, and +0xc, then returns 1. It does not recreate objects.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## G reconstruction and O/G status (Window 18, 2026-12-29)

- **Static ABI (`static-verified`):** entry `0x15ea46b`, prologue
  `55 48 89 e5 53`, 17 instructions. RDI is the master pointer. The body calls
  `GetOpenGLContextBlendState(master+0x0c)`,
  `GetOpenGLContextRasterizerState(master+0x54)`, and
  `GetOpenGLContextDepthStencilState(master+0x30)`, then returns `1` in AL.
  It does not apply states or create resources.
- **G reconstruction:** registered site `reset` (`_GfxReset`,
  `eu4_gl_live_reset`) validates the master extent `0x198`, invokes the shared
  G query helpers in blend → rasterizer → depth order, and returns 1.
- **O/G status / limits (`deferred`):** O trace `dsh-trace-fkkjiocm` for
  `_GfxReset` at invocation 1 returned status `no-invocation` within the
  bounded startup trace window (zero hits); its only static caller
  `CGraphics::CheckDevice` (callsite `0x149ee6d`) was not reached before the
  trace window ended. The query helpers are the same ones exercised by the
  O/G-exact `_GfxOnResetMasterContext` revalidation (`dsh-trace-iu40t92l`),
  but `_GfxReset` itself has no direct O/G live comparison or negative control
  and must not be claimed O/G-verified until a reachable invocation is found.
  G/M and O/M correspondence remains pending.
- **Window 19 reachability assessment (2026-12-29):** `eu4_research callers`
  on `CGraphics::CheckDevice` (`0x149ed2e`) finds its six rendered callers
  (`CInGameIdler::Render`, `CFrontEnd::Render`, `CLanguageIdler::Render`,
  `RenderOnlyLoadScreenGui`, `RenderLoadScreen`, `CNudgeIdler::Render`). Its
  decompilation reaches `_GfxReset` only in the device-loss branch where
  `_GfxCheckDevice` returns `2` after `OnLostDevice` (the alt-tab/lost-device
  path); normal startup and idle menu load do not satisfy that branch. No
  permitted no-input live session triggers device loss, so this site stays
  static-only / unobserved at runtime; do not weaken the requirement with a
  synthetic invocation.
