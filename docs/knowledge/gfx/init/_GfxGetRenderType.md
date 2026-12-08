# `_GfxGetRenderType`

entry_rva: `0x00000000015ea460`
name: `_GfxGetRenderType`
instruction_count: 5
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `safely-retained-e3a`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

No non-logging call.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Switching from `2` (`OpenGL`) alters DX9 (`0`) vs GL (`2`/`4`) half-pixel (`-0.5f`/`+0.5f`) vertex/texel offsets, fullscreen V-coordinate flip (`3 - v`), weather channel byte placement (`+0` vs `+2`), and `_GfxIsOpenGL()`; E.3b–c shader/coordinate translation must resolve these together.
- **E.3a disposition**: `safely retained` (`2`). Complete binary scan finds 18 `e8` callers and 0 `e9`/pointer callers: `_GfxIsOpenGL` (`0x1015c5a86`), `main` (`0x100756649`), `CEU3BitmapFont::RenderFlag` (`0x100ec9d65`), `CEU3GraphicalMap::RenderPostEffects` (`0x100ed7d48`) & `GetFullscreenVertexBuffer` (`0x100ed7eb8`), `UpdateMapFOWTextures` (`0x1010dc02f` -> `UpdateWeatherBuffer`), `CBitmapFont` (`0x10146ea65`, `0x10146f53d`, `0x1014720fa`, `0x1014773de`), `CCorneredTileSprite::AddRectangle` (`0x101486317`), `CPdxParticleType::LoadShadersAndTextures` (`0x1014cff74`), `CProgressbarSpriteType::InitForDevice` (`0x1014d34c2`), `CSpriteType::RecalculateVertices` (`0x1014f8002`), `CTextSprite::RecalculateVertices` (`0x10150543c`), `CTileSpriteType::RecalculateVertices` (`0x101506c0e`), `CWrapWorldShadowMap` (`0x10150b856`), and `RenderTypeConsoleCmd` (`0x1015c5c88`).
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 5 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. The body has no call and no memory operand. No non-logging call.
- `inferred`: Returns the constant 2. No call.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.
