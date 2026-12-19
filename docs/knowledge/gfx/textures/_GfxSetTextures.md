# `_GfxSetTextures`

entry_rva: `0x00000000015ecbf2`
name: `_GfxSetTextures`
instruction_count: 81
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `InternalSetTextureAndSamplerState`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d`. The admitted acquisitions identify the observed artifacts.
Source-to-binary associations were unverified and several acquisitions used a
dirty worktree. The current integrated frontier is recorded in
[status](../../../status.md#migration-orientation).

The earlier unmerged candidate (not present in this worktree) replaced this function in both live libraries:
`eu4_gl_live_set_textures` (`gl-live`, site `set_textures`) and
`eu4_metal_live_set_textures` (`metal-live`, prepared association
`e3b-consolidated-association`). Earlier M comparisons on the loading screen
were incomparable because the Metal settings walk reported zero anisotropy
capability (`master+0xa8 = 1`, `sampler+0x14 = 1.0`) while O/G reported `4` and
`4.0`. See the
[master and sampler inputs](../init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19).
The settings walk now reports capability `16`, which clamps to `4` like O/G.

Loading-screen invocation-1 observations at HEAD `0309cb67`: O
`dsh-trace-6naxp852` (`gl`), G `dsh-trace-nmxetpcg` (`gl-live`, artifact
SHA-256 `3dc0c779299aa9eb6605f18d0bb8b5178a37cb646689551d29d2057cd575586c`),
M `dsh-trace-wrlcvbg0` (`metal-live`, artifact SHA-256
`6eddd0cd1f77d64be5b06441cec32015c7ee816562aa80c5caeecd726338dbcc`).
`eu4_live_compare` reports `exact` for O/G, G/M and O/M with no
`input_differences`: the single-texture base-unit binding arguments and
source agree, master/handle/arrays/sampler are preserved, the texture header
cache signature becomes the sampler signature, and the remaining texture
header bytes are preserved. Exclusive Metal capture `dsh-metal-vc7d00k3`
continued past this setter (and `_GfxSetShader`) and stopped at `_GfxDraw`
(`0x15ea789`, expected unsupported boundary) with an active Metal context.

The reconstructed Metal binding table alone does not demonstrate
application by a draw, old-shader cleanup, rendering or independent
qualification. See the
[integrated scope](../../../status.md#migration-orientation).

## Behavior

- `static-verified`: 81 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `InternalSetTextureAndSamplerState` at instruction `0x00000000015ecc6d`. Non-logging calls, in first-seen order: `InternalSetTextureAndSamplerState`.
- `inferred`: Walks the pointer array. Bit 0 of the flags binds each texture on a base unit. Bit 1 binds the same textures on units starting at +0xf. A null texture is replaced with the fallback at master+0x98. The bind itself is InternalSetTextureAndSamplerState, which is outside this cut. The dword at master+0xa8 is passed through as a comparison against 1.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.
