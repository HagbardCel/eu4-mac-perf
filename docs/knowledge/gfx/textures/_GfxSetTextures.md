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

## Live migration status (2026-12-19)

### Current worktree O/G/M implementation (candidate edits on checkpoint `0b993f3`)

- `renderer/engine/gfx_set_textures.{hpp,cpp}` reconstructs the full static
  transition: flags bit 0 / bit 1 pointer walks, sampler unit override (`+0x04`),
  fallback texture substitution (`master+0x98`), anisotropy gate
  (`master+0xa8 > 1`), texture target/name resolution, and the sampler-to-texture
  cache signature store. The `InternalSetTextureAndSamplerState` field offsets
  and GL call order were confirmed against targeted original disassembly.
- `eu4_gl_live_set_textures` (`EU4_GL_LIVE_SITE=set_textures`) adds readable-range
  guards and issues direct GL calls in the original order: `glActiveTexture`,
  `glBindTexture`, `glTexEnvf`, conditional `glTexParameteri` LOD/min-filter/
  wrap/mag calls, and conditional `glTexParameterf` anisotropy.
- `eu4_metal_live_set_textures` replaces the `_GfxSetTextures` guard. It validates
  the handle/master/array/texture/sampler ranges, requires the active Metal
  adapter, refuses unregistered or projected textures
  (`eu4_live_metal_lookup_sampleable_texture`), bounds the effective units to
  the 32-unit binding table,
  and delegates the CPU transition to the shared `gfx_set_textures`. The effect
  callback records `Eu4LiveMetalTextureBinding` (`unit`, Metal `texture_index`,
  sampler header reference) in `Eu4LiveMetalAdapter`; `gfx_init_metal.cpp` places
  the fallback Metal texture index in the fallback header name field so all
  bound textures expose their admitted index to the callback. The shared owner
  still performs the texture cache-signature store. No GL calls are made.
- `validation/function_compare.py` registers `compare_set_textures` at
  `0x15ecbf2` for the observed single-texture base-unit domain. It checks the
  resolved ABI arguments, handle/master/array/sampler preservation, texture
  cache signature becoming the sampler signature, and texture-header preservation
  outside the signature. Anisotropy values (`master+0xa8`, `sampler+0x14`) are
  preserved inputs reported separately as diagnostics when modes differ.
- Authentic O reference `dsh-trace-6naxp852` (`gl`, matching selectors), G
  `dsh-trace-4k7ntyii` (`gl-live`, artifact SHA-256
  `575dc50eb92526a96f09c6754366aa7217753b714b789a891cb5b796df47efe8`,
  replacement `eu4_gl_live_set_textures`, site `set_textures`, dirty candidate
  worktree), and M `dsh-trace-m_yhsclb` (`metal-live`, artifact SHA-256
  `6fda695c73a33e8a22df4942379bad1da0d3f923b8966805118f06008f38fe9b`,
  replacement `eu4_metal_live_set_textures`, prepared association
  `evidence:e3b-consolidated-association`, dirty candidate worktree).
  `eu4_live_compare` reports O/G, G/M and O/M `exact` with no findings. O/M and
  G/M preserve the open diagnostic `input_differences:
  {"master+0xa8":[4,1],"sampler+0x14":[4,1]}` (M anisotropy baseline). The traces
  do not capture the direct GL calls themselves.
- Exclusive Metal capture `dsh-metal-sjntneig` continued past
  `_GfxSetTextures` with active context (`ops_executed: 1`) and stopped at the
  next guard `_GfxDraw` (`0x15ea789`, caller `0xedfcd1`, expected unsupported
  boundary).
- Both `eu4-live-host` architectures pass (`254` arm64 / `258` x86_64 checks),
  including the new binding-table and cache-signature host control; focused
  contract tests (`SetTexturesContractTests`, `SetShaderContractTests`,
  `SetterTrustedPathTests`) pass; both architectures build. Full `tests.test_trace`
  retains its existing environment failures (temporary destination).

Open: consuming the reconstructed Metal binding table at draw time (actual
sampler/RenderPipeline binding, projected-texture policy and backend translation),
observed coverage of the unreached flags-bit-1/fallback/cube/mip/cache-hit
branches, old anisotropy diagnostic resolution, replay/GL effect equivalence,
rendering and qualification.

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

### Integrated anisotropy resolution (2026-12-19)

After updating `eu4_live_metal_settings_walk` to report Metal anisotropy
capability `16` at `+0x14`, live Metal invocation-1 trace `dsh-trace-7zauts_x`
(artifact SHA-256 `9dc4ad34462108b317f1114aba14428a6511f632620ba3dc39e3c540217dd853`,
observation SHA-256 `81a74cceafe109bf78f2281a071952788cfb57dba6b41f5fe02f2b876567ab9d`)
compares `exact` via `validation/function_compare.py` against both O
(`dsh-trace-6naxp852`) and G (`dsh-trace-1iezmtim`) with zero findings, zero
excluded offsets, and zero `input_differences` (`master+0xa8 = 4`,
`sampler+0x14 = 4.0`).

## Behavior

- `static-verified`: 81 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `InternalSetTextureAndSamplerState` at instruction `0x00000000015ecc6d`. Non-logging calls, in first-seen order: `InternalSetTextureAndSamplerState`.
- `inferred`: Walks the pointer array. Bit 0 of the flags binds each texture on a base unit. Bit 1 binds the same textures on units starting at +0xf. A null texture is replaced with the fallback at master+0x98. The bind itself is InternalSetTextureAndSamplerState, which is outside this cut. The dword at master+0xa8 is passed through as a comparison against 1.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Projected base-level texture binding completion (2026-12-20)

- After completing the direct Sprite `_GfxDraw` inv 4 at caller `0x14f6c1b`,
  M capture `evidence:dsh-metal-dpjq6exp/metal-live` (artifact SHA-256
  `19fda366...`) stopped at `_GfxSetTextures` (`0x15ecbf2`, caller
  `0xedfcc5` in `ShowBasicLoadText`) with
  `expected_unsupported_engine_boundary` / "a projected texture is not
  sampleable".
- O/G/M inv 1 for this caller are `exact`
  (`.build/r10-set-tex-{og1,om1,gm1}`): O `dsh-trace-02hys_i9`
  (caller `0xedfcc5`, count 1, flags 1, base unit 0), G `dsh-trace-8dsdwwpi`
  (artifact SHA-256 `c70eb931...`), M `dsh-trace-hgtmhn40` (artifact SHA-256
  `82565eb6...`). The texture is a registered mipmapped texture whose chain
  was projected to its base level (`eu4_live_metal_texture_is_projected` true);
  it remains sampleable as that base-level resource. M's
  `eu4_live_metal_lookup_sampleable_texture` now returns its index instead of
  refusal, and `validation/live_host.mm` asserts base-level sampleability while
  preserving the projected flag.
- M capture `evidence:dsh-metal-yame726e/metal-live` advanced to 19 operations
  and stopped at `_GfxDraw` (`0x15ea789`, caller `0x1472daf`, font
  `RenderToScreen`) with `expected_unsupported_engine_boundary` /
  "anisotropic sampling requires linear Metal filters".
- The font draw's paired `_GfxSetTextures` (O `dsh-trace-bf_otwg4` ↔ G
  `dsh-trace-mezhv79c`, inv 8) is `exact` (`.build/font-set-tex-og-inv8`). M
  now carries `texture_mip_levels` from the
  engine texture into the live binding so the draw seam can distinguish a
  single-level font texture from multi-level textures. The font draw then
  passed in M capture `evidence:dsh-metal-0_kru5zl/metal-live` (104 ops), and
  later captures `dsh-metal-zbew1rt4` (710 ops) and `dsh-metal-kojger9w`
  (744 ops) continued beyond the font path to `_GfxDestroyShader`.

### CTextSprite target-backed label binding (2026-12-22)

`CTextSprite::RenderToContext` directly calls `_GfxSetTextures` at
`0x10150488c` (return caller `0x1504891`) immediately before calling
`CPrimitivesContainer::Render`, which tail-jumps to `_GfxDraw` at return caller
`0x15048ba` for the Credits/Options target-backed labels. The direct-call gate
therefore reaches the label texture-binding state even though the subsequent
`_GfxDraw` entry is not traceable in 120 s. Invocation 1 traces:
O `dsh-trace-p1088tvd` (count 2 captured, selected 1; `rsi=1`, flags 1,
base unit 0; O trace request `dsh-trace-bf_otwg4` selectors), G
`dsh-trace-kuxfjq8b` (artifact `eeef0dd...`, `build_current: true`, count 2)
and M `dsh-trace-4uzk765l` (artifact `ead8d394...`, `build_current: true`,
ops 41,071, status initialized). Reviewed comparisons O/G
`325b4baa-6f3f-4fd6-a0a6-d059184dbb3e`, G/M
`577f56c5-80cd-49e5-96ee-b24686a6496a` and O/M
`276fc553-755d-46f3-afd4-b85985e3bc07` are all `exact` for
`single-texture-binding-state` with no findings or input differences, settling
dependency `7bacfcfb-c721-4289-bd62-36d21ad200db` under consumer investigation
`58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444` (which remains open at stage `og` for
the untraceable `_GfxDraw` entry).
