# `_GfxDrawIndexed`

entry_rva: `0x00000000015eaa77`
name: `_GfxDrawIndexed`
instruction_count: 124
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 124 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015eaaf4`. Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
- `static-verified` in the pinned executable's indexed original: the context is in RDI, the signed count is in ESI, and the signed base vertex is in ECX. A count below 1 selects `master+0x68`. The draw reads mode from `master+8`. Both branches use `GL_UNSIGNED_SHORT` (`0x1403`) at byte offset zero in the bound element buffer. Base zero calls `glDrawElements`. The other branch dispatches through the recovered `glewDrawElementsBaseVertex` slot with the signed base. The dirty uniform and attribute paths are shared with the non-indexed draw.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Recovered implementation findings

The M6 correction at `23e8b99c`, recorded in
`analysis/m6/post-merge-correctness.md`, exercised signed base vertex in a
native GPU control. An effective vertex is `index + base`. Preserve the 16-bit
indices and use the native base-vertex draw where live storage retains its
original origin. For a captured vertex slice, subtract its retained origin
once, after adding the base. Reject negative effective vertices, out-of-range
fetches and arithmetic overflow. Subtracting the base, clamping indices or
assuming that a sparse draw touches `count` consecutive vertices changes
which vertices are fetched.

Derive per-vertex byte spans from the actual sparse indices and per-instance
spans from the divisor and instance count. A non-instanced draw still fetches
element zero of a positive-divisor attribute. Include the binding origin,
element offset, stride and format width in the bounds check. Capture failures
and truncated ranges leave the observation incomplete. The historical tests
separately exercised native indexed fetch, a synthetic replay with a nonzero
origin and an omitted-origin negative control. Authentic nonzero-origin
capture through the current live path remains unverified.

## Retained caller leads

The archived renderer investigations and the follow-up at `bd277442`
(`docs/eu4_macos_rendering_findings.md`) identify three paths beyond the
loading draw. Border mode-0 records keep a zero index value. Their record
`+0x04` is separate from the GL base vertex, and colour-state and VBO changes
split consecutive draws. Mesh rendering reaches the indexed draw at
`0x14c8404` from the subrecord loop in `CPdxMeshObject::RenderBuckets`
(`0x14c7da4`). The 0x50-byte `SFlushData` parent and 0xe8-byte mesh
subrecords have separate producers. Reusing the effect pointer can skip
effect state setup while the subrecord still binds object constants.
`CCountryNameCollection::RenderNames` calls the indexed draw at `0xe11647`
(return `0xe1164c`). Use these as caller identities for observations.
Keep rendering behavior driven by effective state and resources.

## Round-13 O/G/M capability completion (2026-12-21)

- **ABI confirmed at CPdxMapTerrainLayer::DrawTerrain:** O/G/M invocation 1
  caller return RVA `0x10d4e50` has `rsi=24576` (`0x6000`), `rcx=0` base,
  `rdx=0`, mode 4 (`GL_TRIANGLES`), master `+0x64=4225`, `+0x68=24576`;
  master snapshot also carries the non-default CCW front face `0x901`.
- **G:** `eu4_gl_live_draw_indexed` (site `draw_indexed`, 6-byte prologue
  `55 48 89 e5 41 57 41 56`) validates master/shader, falls back to
  `master+0x68` for nonpositive count, uploads dirty uniforms for all active
  shader slots, enables all four vertex attribute slots, and calls
  `glDrawElements` (base 0) or `glDrawElementsBaseVertex` (signed base).
- **M:** `eu4_metal_live_draw_indexed` replaces `0x15eaa77` (same 6-byte
  prologue), sharing `wrapper_draw_common` with `_GfxDraw`: count fallback from
  `master+0x68`, bound Metal index buffer from `_GfxSetIndexBuffer` with
  16-bit indices at offset 0, and backend `drawIndexedPrimitives` with native
  index count. The draw seam now supports all active shader uniform slots
  (up to 6; 64 vec4s per slot, compact staging up to 6 KiB), all four vertex
  streams (slot header pointer, offset, stride, canonical buffer index), up to
  16 program samplers with their bound textures/sampler headers, and
  per-program retained uniform snapshots in the adapter. M still refuses
  nonzero indexed base vertex, divisor/integer attribute layouts, >64
  vec4s/slot, >16 samplers, and unadmitted target/state conditions.
- **Evidence and exactness:** O `dsh-trace-col1q1fw` (artifact observation
  `cc86069f...`), G `dsh-trace-ny62_lca` (artifact `624ffe51...`), M
  `dsh-trace-bp0ffhmv` inv 1 (artifact `d1aef159...`, registers rdi/rsi/rdx/
  rcx/rax, handle/master memory, returned true). O↔G
  `.build/r13-draw-indexed-og`, O↔M `.build/r13-draw-indexed-om`, and G↔M
  `.build/r13-draw-indexed-gm` are all `exact` with `findings: []` and
  `excluded_offsets: []`.
- **Controls and frontier:** `renderer/engine/gfx_draw.hpp/.cpp` gained
  multi-uniform-slot, multi-vertex-stream, multi-sampler and indexed-draw
  fields; host controls pass arm64 307/0 and x86_64 311/0, and both arch
  `eu4-direct-workload --engine-draw-unit` controls pass (including new
  positive two-slot/two-stream/two-sampler prepare, commit, and clean retained
  reuse controls plus negative missing-binding, missing-stream, duplicate-unit
  and 17-sampler capacity refusals). Because the
  allowlisted `renderer/engine/gfx_draw.hpp` ABI was extended, note this
  validator AST/ABI update in the dossier before any future qualification
  (do not blindly `eu4_qualify`). After this replacement, exclusive-M capture
  `evidence:dsh-metal-w9ccsbp5/metal-live` advanced to 13,301 operations and
  discovered the next boundary at non-indexed `_GfxDraw` (`0x15ea789`, caller
  `0x150d8bb`, `CWrapWorldShadowMap::EndShadowScreenBlur`): the derived program
  does not reconcile the orientation of the render-target texture bound on
  unit 0 (`flip_v` is currently false while the texture is target-backed).

## Round-14 continuation past terrain replay (2026-12-21)

- Clean-HEAD capture `evidence:dsh-metal-nswnx4_v/metal-live` at checkpoint
  `1887391` confirmed the 13,301-op orientation boundary with zero GL traps and
  the same presented image (`c668b054...`).
- Experimental orientation capture `evidence:dsh-metal-_275w553/metal-live`
  (artifact `80bb132b...`) executed the shadow-blur orientation draw and
  stopped at a second terrain `_GfxDrawIndexed` caller `0x10d4e50`: live
  translation refused target-backed orientation through `sampler2D` function
  parameters. After porting the bounded sampler-parameter orientation rewrite
  to `renderer/metal/shader_translate.mm` (with a positive host control),
  capture `evidence:dsh-metal-bfdybiqa/metal-live` (artifact
  `5553d1f274b7cd63b3a4049289770855f91c1b3004c2b7cd287571a3826d3346`,
  0 GL traps/prohibited GL, presented image `c668b054...`) advanced
  13,304 → 13,544 operations; final build capture
  `evidence:dsh-metal-1gzcv3rk/metal-live` (artifact `ca658fe1...`) reproduces
  the advance and stops at non-indexed `_GfxDraw` caller `0x10d52fc`
  (`CPdxMapTerrainLayer::DrawWater`) with the anisotropic linear-minification
  boundary.
- **Round-15:** probe-backed anisotropy admission fix (linear minification
  applies anisotropy independently of magnification filter in macOS GL and
  Metal) let `evidence:dsh-metal-wg6_bfpo/metal-live` advance 13,544 → 13,558
  ops to `_GfxResolve`, and after O/G/M resolve work
  `evidence:dsh-metal-b1h6cvg2/metal-live` ran 897,948 operations without a
  boundary before the capture deadline. See `_GfxDraw.md` and `_GfxResolve.md`.
- Invocation-1 DrawIndexed O/G/M comparisons remain `exact` as recorded
  above. O/G invocation traces for the later shadow-blur/terrain/water calls
  are not established under the 120 s caller-filtered session cap; see
  [`_GfxDraw.md`](_GfxDraw.md#round-14-target-backed-orientation-continuation-2026-12-21).

## Open capability parity: `_GfxDrawIndexedInstanced` and caps[7] (2026-12-22)

Static research for `_GfxDrawIndexedInstanced` (`entry_rva: 0x15eac9c`)
establishes the original ABI and body: RDI is the handle, ESI is the signed
index count (nonpositive selects `master+0x68`), EDX is the instance count;
it flushes dirty uniforms across the shader slots, calls
`SShaderOpenGL::EnableVertexAttribArrays` when the shader/dirty flag requires
it, and finishes with `glDrawElementsInstancedARB(master+0x8 mode, count,
0x1403 GL_UNSIGNED_SHORT, 0, instanceCount)`. Direct static callers are
`CPdxMapTreeLayer::DrawTrees` (callsite `0x10d6900`, caller `0x10d630a`),
`CPdxMapTreeLayer::DrawTreesShadowPass` (`0x10d6dd7`, caller `0x10d69e6`),
`CPdxMeshObject::RenderNormals` (`0x14c8dee`, caller `0x14c8a02`) and
`CPdxParticleObject::RenderBuckets` (`0x14d4f12`, caller `0x14d475e`).
`renderer/live/eu4_metal_live.mm` has no replacement for this entry and
`renderer/engine/gfx_draw.cpp` rejects instance counts other than 1 and
divisor/integer layouts; `renderer/engine/gfx_init_metal.cpp` leaves caps[7]
zero, so EU4 avoids these callsites (`draw_trees=no`). Next work: acquire O
and G traces of a real `CPdxMapTreeLayer::DrawTrees` instanced call (O/G
origins, count, instance count, mode, index/vertex state), then extend
`GfxDrawInputs`/`Eu4DrawOperation`, the Metal draw encoder and attribute
descriptor for per-instance step/divisor, add O/G/M comparisons with a
material control, and only then set caps[7] in `gfx_init_metal.cpp`. The same
capability study is needed for caps[8] (nonzero indexed base vertex already
supported by O/G), caps[9] (instanced arrays/divisor) and caps[10]
(multisample/blit). Authentic startup/main-menu reachability check on
2026-12-22: O trace `dsh-trace-1_3b3oi1` at caller `0x10d630a`
(`CPdxMapTreeLayer::DrawTrees`, invocation 1, count 1, selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers `rdi,rsi,rdx,rax`)
and broad O trace `dsh-trace-nxz9367h` (same selectors, no caller filter) both
completed operationally (`operational.ok: true`) with `breakpoint_hit_count: 0`
and status `incomplete`: no `_GfxDrawIndexedInstanced` call occurs in the
startup/main-menu trace, so caps[7] instanced evidence also requires an in-map
session. Question `0dd9142a-786e-45d8-86e5-95eb7247f10d` was deferred without
O/G/M correspondence.

### Base-vertex reachability limit (2026-12-22)

Static search of `_GfxDrawIndexed` callers identified only
`CCountryNameCollection::RenderNames` (`caller_rva 0xe11136`, callsite
`0xe11647`, return caller `0xe1164c`) as a candidate nonzero-base-vertex
caller; other directly decompiled callers (`DrawTerrain`, `DrawBorders`,
`DrawInlandWater`, `RenderBuckets*`, `RenderNames` notes, `C2dPieChart::Render`,
`CPrimitivesContainer::Render`) pass zero in the visible call expressions.
The `RenderNames` pseudocode call is displayed as
`_GfxDrawIndexed(pGVar7, iVar14 * 6, iVar14 << 2, local_64)` while the
`_GfxDrawIndexed` body forwards its fourth parameter (`0x15eaa77`) to
`glewDrawElementsBaseVertex`; runtime register values are required to
disambiguate the third/fourth argument layout before implementing caps[8]
(`local_64` is a stack float, so the decompiler argument typing is not
authoritative).

Fresh authentic O trace `dsh-trace-ww8s7__o` (`gl`, entry `0x15eaa77`,
`caller_rva 0xe1164c`, invocation 1, count 1, selectors
`handle=rdi:0:8`, `master=rdi:0:369:indirect`, registers
`rdi,rsi,rdx,rcx,rax`) completed operationally (`operational.ok: true`) with
`breakpoint_hit_count: 0`, `caller_match_count: 0`, status `incomplete`:
the startup/main-menu trace never reaches `CCountryNameCollection::RenderNames`.
The question `2b7e921f-8ea1-424f-a421-7df944738393` was deferred without
O/G/M correspondence; `caps[8]` stays zero in M and no base-vertex M change
is claimed. Next access to this callsite requires an in-map session or
another reachable nonzero-base-vertex caller.
