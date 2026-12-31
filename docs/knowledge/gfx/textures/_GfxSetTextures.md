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
base unit 0; O trace request `dsh-trace-bf_otwg4` selectors), current G
`dsh-trace-u4gsnykd` (site `set_textures`, artifact `b1d86220…b6b4d58`,
`build_current: true`, count 2 captured/selected 1, observation `a44435d8…64ff9`,
request `f1f48432…90f653`; replayed after the vertex-binding G edit) and M
`dsh-trace-4uzk765l` (artifact `ead8d394...`, `build_current: true`, ops
41,071, status initialized; superseded old G `dsh-trace-kuxfjq8b`, artifact
`eeef0dd...`). Replayed reviewed comparisons at revision
`5ae2b3079ef4b1ceac9a951dbfe0f8dcaa753db4`: O/G
`60a99df9-b418-4d13-8e02-c1cfe6a61b11` (`.build/og-textures-1504891`), G/M
`5941a3a1-4103-40be-9835-e6b8684b2257` (`.build/gm-textures-1504891`) and O/M
`98902cad-71fa-483d-b482-7a73c57d714b` (`.build/om-textures-1504891`), all
`exact` for `single-texture-binding-state` with no findings or input
differences. This refreshes dependency `7bacfcfb-c721-4289-bd62-36d21ad200db`
under consumer investigation `58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444` (deferred
at stage `og` for the untraceable `_GfxDraw` entry; see `_GfxDraw.md`).

### Target-backed label producer direct caller limit (2026-12-22)

`CBitmapFont::RenderToTexture` also directly calls `_GfxSetTextures` at
`0x10146f740` (return caller `0x146f745`) after its first `_GfxDraw` glyph
pass, plus `0x10146eaeb` (caller `0x146eaf0`) and `0x1014703c0` (caller
`0x14703c5`). Fresh invocation-6 O `dsh-trace-o2tye5d1` (`gl`, observation
`64ce225e…ab38`, request `21ff07f9…d3ff`) and current G
`dsh-trace-e7g8fz6r` (`gl-live`, site `set_textures`, artifact
`b1d86220…b6b4d58`, observation `e5da8a72…c0ca3c`, request
`e163ba88…fc38b`) at caller `0x146f745` are both traceable, but the current
comparator returns `unsupported` for `single-texture-binding-state`: "the
original observation is outside the admitted single-texture base-unit sampled
domain" (candidate id `038883be-ccce-4439-935c-9d3713a6f45c`; older reviewed
comparator also `unsupported`). The admitted domain requires a single
base-unit texture with a first-time cache-signature mismatch; this
producer rebind shape differs and was therefore deferred rather than claimed.
No M observation was acquired for this unsupported domain. Next comparison
candidates are the sibling producer `_GfxSetTextures` callsites
`0x146eaf0`/`0x14703c5` (if they fall inside the admitted domain) and, if
needed, a contract extension with a fresh material negative control.

The second-pass producer call `_GfxSetTextures` at `0x1014703c0` (return
caller `0x14703c5`) invocation 6 is also traceable but outside the same
admitted domain: fresh O `dsh-trace-agkhfdd9` (`gl`, observation
`45bab73e…3a5035`, request `ef8fb628…2d6804`) and current G
`dsh-trace-contg5db` (`gl-live`, site `set_textures`, artifact
`b1d86220…b6b4d58`, observation `63563daa…7f1b91d`, request
`308e10cf…956e18`) return `unsupported` with the same finding (candidate id
`83696468-877c-4f14-a574-78e715757267`; reviewed comparator also
`unsupported`). Both post-first-draw/second-pass rebind callsites therefore
require a texture-contract extension admitting an already-cached signature
plus a fresh material negative control; no M observation was acquired for
either unsupported shape and both questions were deferred without
correspondence.

### Cached-signature contract extension and second-pass producer (2026-12-22)

The candidate comparator (`validation/function_compare.py`) was extended to
admit both cache-signature entry states for the single base-unit sampled
domain: when the entry signature already matches the sampler, the exit must
stay matching the sampler with no transition; when it mismatches, the exit
must transition to the sampler signature. Divergent comparisons now report
`failed_effects: ["single-texture-binding-state"]`. `tests.test_trace` gained
cached-signature exact/transition tests (140 tests OK, 9 skipped). A
temporary G signature-clobber defect (`dsh-trace-129fziro`, artifact
`f40fdfe7…3008d9`, clobbering the exit texture signature to 0 after the shared
owner) was removed and both architectures rebuilt to restore G SHA-256
`b1d862204a33b9afd161d45ddae6086ab77270236e75e80ee750a6114b6b4d58`.
Material negative control `e3681c90-8a21-4c4f-a13b-f904efeaee67`
(`.build/ctrl-tex-14703c5/live-differential.json`, contract SHA-256
`5b304eacac17ad4cd9e40561753cdf9410193f28d1267c56fd5d1758fbd7a669`) compares
normal O `dsh-trace-agkhfdd9` invocation 6 against that defect at caller
`0x14703c5`: `divergent`, `failed_effects: ["single-texture-binding-state"]`,
with findings on cache-signature initial mismatch, sampler match and
transition.

Under this extended contract the second-pass producer `_GfxSetTextures`
caller `0x14703c5` invocation 6 is exact across fresh O
`dsh-trace-agkhfdd9` (`gl`, observation `45bab73e…3a5035`, request
`ef8fb628…2d6804`), current G `dsh-trace-contg5db` (`gl-live`, artifact
`b1d86220…b6b4d58`, observation `63563daa…7f1b91d`, request
`308e10cf…956e18`) and M `dsh-trace-1hxudsaq` (`metal-live`, prepared
association `e3b-consolidated-association`, artifact `ead8d394…f5475d4`,
Metal context active, 4,714 ops, observation `28b9d4c7…6052a`, request
`f50b8378…eee3e`), with no findings/exclusions/`input_differences`:

- O/G `664f64bb-a284-4cbb-8423-a2f8503bd411`
  (`.build/og-prodtex2-14703c5-inv6-ctl/live-differential.json`)
- G/M `4ffc8a0c-d38c-4345-90bb-8f7d513f8f88`
  (`.build/gm-prodtex2-14703c5-inv6-ctl/live-differential.json`)
- O/M `02c62f74-1cbb-4021-89b7-e41991692f5c`
  (`.build/om-prodtex2-14703c5-inv6-ctl/live-differential.json`)

Common normalized state: caller `0x14703c5`, count 1, flags 1, base unit 0,
texture/sampler arrays nonzero, fallback texture, texture name and sampler
signature nonzero, entry cache signature already matching the sampler,
signature unchanged and still matching at exit, texture header outside the
signature preserved, sampler/handle/arrays preserved, and master region
preserved. The sibling post-first-draw rebind caller `0x146f745` has the same
cached-signature shape and is now actionable under the extended contract with
the same material control; old comparisons for it are superseded.

### Post-first-draw cached rebind producer completion (2026-12-22)

Under the same extended contract (`5b304eac…7a669`), the post-first-draw
producer `_GfxSetTextures` caller `0x146f745` invocation 6 is O/G/M exact:
fresh O `dsh-trace-o2tye5d1` (`gl`, observation `64ce225e…ab38`, request
`21ff07f9…d3ff`), current G `dsh-trace-e7g8fz6r` (`gl-live`, artifact
`b1d86220…b6b4d58`, observation `e5da8a72…c0ca3c`, request
`e163ba88…fc38b`) and M `dsh-trace-l56_5b7q` (`metal-live`, prepared
association `e3b-consolidated-association`, artifact `ead8d394…f5475d4`,
Metal context active, 4,708 ops, observation `cb859f35…fba3`, request
`c1fbfa54…4421`), with no findings/exclusions/`input_differences`:

- O/G `2e305405-cdff-4253-8d89-133e55206cb4`
  (`.build/og-prodtex1-146f745-inv6-ctl/live-differential.json`)
- G/M `d0f62dc9-9f4f-4b1f-988f-18207d928441`
  (`.build/gm-prodtex1-146f745-inv6-ctl/live-differential.json`)
- O/M `14e3a201-9e7d-49f6-9e79-d11a4400c779`
  (`.build/om-prodtex1-146f745-inv6-ctl/live-differential.json`)

Each was credited under material negative control
`60f28698-3db2-40af-95cc-b70274bf63fc`
(`.build/ctrl-tex-146f745/live-differential.json`, divergent
`failed_effects: ["single-texture-binding-state"]` against defect trace
`dsh-trace-129fziro`; the defect was removed and G restored to
`b1d86220…b6b4d58`). Common normalized state matches caller `0x14703c5`:
count 1, flags 1, base unit 0, nonzero arrays/fallback/name/sampler
signature, entry cache signature already matching the sampler, unchanged
matching exit signature, header/sampler/handle/arrays/master preserved. All
three producer `_GfxSetTextures` callsites invocation 6 are now settled; the
earlier `unsupported` findings in this dossier are historical/superseded.

After the later null-blend comparator extension changed the candidate contract
to `321231bb…18765`, the post-first-draw O/G/M comparisons were refreshed in
place (same record IDs O/G `2e305405…`, G/M `d0f62dc9…`, O/M `14e3a201…`)
under `.build/og-prodtex1-146f745-inv6-ctl-v5`,
`.build/gm-prodtex1-146f745-inv6-ctl-v6` and
`.build/om-prodtex1-146f745-inv6-ctl-v6`, credited by refreshed divergent
control `60f28698…` at `.build/ctrl-tex-146f745-v2/live-differential.json`
(`failed_effects: ["single-texture-binding-state"]`); the earlier
`5b304eac…` citations in the preceding sections are historical provenance.
The second-pass caller `0x14703c5` was settled under `5b304eac…`; its records
remain settled and are unaffected.

### Target-backed label producer first glyph-pass binding (2026-12-22)

The sibling direct call `_GfxSetTextures` at `0x10146eaeb` (return caller
`0x146eaf0`) immediately before the first producer `_GfxDraw` invocation 6
falls inside the admitted single-texture base-unit sampled domain. Fresh O
`dsh-trace-y52babfq` (`gl`, observation `1dd83e17…33eccb`, request
`02ea91ab…72cd51b`), current G `dsh-trace-qveucj3_` (`gl-live`, site
`set_textures`, artifact `b1d86220…b6b4d58`, observation `997c019a…28c016`,
request `7384ba07…632d015`) and M `dsh-trace-vvddd70e` (`metal-live`,
prepared association `e3b-consolidated-association`, artifact
`ead8d394…f5475d4`, Metal context active, 4,708 ops, observation
`144e52f8…857cb`, request `16c9a4a2…0cf513`) all match at invocation 6 with
no findings, exclusions or `input_differences` under reviewed comparator
revision `5ae2b307…db4` (contract `2341a63b…f397c29`):

- O/G `1dfdc044-800a-4558-b5a5-ef856a881230`
  (`.build/og-prodtex0-146eaf0-inv6/live-differential.json`)
- G/M `6c5861a1-7018-42a0-bec6-3d156109e173`
  (`.build/gm-prodtex0-146eaf0-inv6/live-differential.json`)
- O/M `8aaebdb0-a4ff-40e5-a8ba-6d1cfeb7f494`
  (`.build/om-prodtex0-146eaf0-inv6/live-differential.json`)

These IDs are the tool-returned comparison records; the settlement also
retained reviewed-comparator evidence counterparts `a68c1706…`, `e35f5424…`
and `d859cb41…` under the same reviewed revision/contract. Common normalized
state: caller `0x146eaf0`, count 1, flags 1, base unit 0, texture/sampler
arrays nonzero, fallback texture nonzero, texture name nonzero, sampler
signature nonzero, initial texture cache-signature mismatch true, cache
signature updated to the sampler signature, texture header outside the
signature preserved, sampler/handle/arrays preserved, and master region
preserved outside the allowed cache signature. The post-first-draw rebind
callsite `0x146f745` and the second-pass callsite `0x14703c5` were outside
this original admitted domain; both were later settled under the extended
cached-signature contract in the sections above.

### caps[10] / 4× MSAA default loading-screen regression re-check (2026-12-24)

Active investigation `5761ea85-4321-40d6-8b3f-e3ae3a86bba1` re-checks the
loading-screen `_GfxSetTextures` (`0x15ecbf2`) invocation 1 at caller
`CEU3Graphics::ShowBasicLoadText` return RVA `0xedfcc5` with selectors
`handle=rdi:0:8`, `master=rdi:152:240`, `textures=rdx:0:16`,
`samplers=r9:0:16`, `texture_header=rdx:0:68:indirect`,
`sampler_header=r9:0:44:indirect`, registers `rdi,rsi,rdx,rcx,r8,r9`.

- **Fresh observations at checkpoint commit `12a5001` (clean worktree):**
  O `dsh-trace-uiiomwh5`, G `dsh-trace-bcd7vfzj` (artifact `733addd7…`,
  build_current true) and M `dsh-trace-h76uu7oo` (artifact `abf209a1…`,
  build_current true, 1 op, 55 events, `boundary=null`, caps
  `0040000001010100000001`, zero traps/invariant failures/prohibited GL).
- **Reviewed comparisons (contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`):**
  O/G `181d59e3-7606-415e-9092-92612b33728c`, G/M
  `7a43121b-d20f-4b01-9bb1-9e46b4aac01b`, O/M
  `7f7d1464-7308-4f0f-8616-ad2100061be9`; all **exact** for
  `single-texture-binding-state`, findings `[]`, no exclusions.
- **Limits:** base-unit binding, sampler/cache signature and master
  preservation correspond on this loading-screen call; GPU pixel output and
  later/multi-unit binds remain outside this observation.

### Window 19 current-artifact reviewed texture-binding refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the loading-screen caller `0xedfcc5`
  invocation 1 was re-established on current artifacts: O `dsh-trace-uiiomwh5`
  (reused authentic O), fresh G `dsh-trace-_pjopmwx` (library `00235f76…`),
  fresh M `dsh-trace-q7flmgrd` (artifact `77362b8c…`, `ops_executed:1`,
  `events:54`, `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx","rcx","r8","r9"]`,
  `memory:["handle=rdi:0:8","master=rdi:152:240","textures=rdx:0:16","samplers=r9:0:16","texture_header=rdx:0:68:indirect","sampler_header=r9:0:44:indirect"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `8f51d087-9966-4d44-94cf-a99b1b17bd7f`, G/M
  `8a44712f-9a8b-4e75-9f66-58d288523c8d`, O/M
  `319686a7-eef2-4c4e-af3c-df79b5b2de6a`, all effect
  `["single-texture-binding-state"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `ced2a7ea-214e-45f7-abfa-4a82c7cb55ff` full
  reviewed `ogm`; base-unit binding/signature/master preservation only (GPU
  pixels and later/multi-unit binds remain open).
