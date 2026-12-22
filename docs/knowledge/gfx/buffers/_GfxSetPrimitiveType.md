# `_GfxSetPrimitiveType`

entry_rva: `0x00000000015ea76f`
name: `_GfxSetPrimitiveType`
instruction_count: 12
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `retain-original`

## Static evidence

The [pinned executable](../README.md#provenance) has a 12-instruction setter.
The call at `0x15ea77a` targets `GetOpenGLPrimitiveType` (`0x15edff7`).
The [static comparison of nearby setters](../../functions/_GfxForceWireframe/contract.md#nearby-gfx-setters)
identifies a RIP-relative table at `0x1a79600` and a store of the returned
`EAX` to `[ctx + 0x8]`. The body contains no indirect calls. The decompiled signature remains inferred.

The [offscreen draw analysis](../e0a-draw-abi.md#draw-field-provenance)
connects selector 4 in that caller to submitted mode 5. The
[draw seam](../../../../renderer/engine/gfx_draw.cpp) reads the mode at
`kGfxDrawModeOffset`. These facts describe a value crossing an engine
interface. A GL enumeration in memory alone establishes no GL API call.

## Live evidence and limits

[Continuation `dsh-metal-0rrns4rn`](_GfxSetVertexBuffers.md#next-metal-guard)
stopped at the Metal guard from caller `0xedfc90` after the corrected clear.

**Admitted original observation (`dsh-trace-mp9fgfgr`, 2026-12-18).** The
authentic original setter executed in `gl` mode at entry `0x15ea76f` with
`ShowBasicLoadText` as caller and verified return RVA `0xedfc90`: entry
`RSI = 4`, master `+0x08` dword `4 → 5`, exit `RAX = 5`; returned, settled and
restored. This is authentic-original evidence of the retained CPU-only contract,
not exclusive-Metal dispatch.

**Selector-9 emulation.** The supplementary emulated-original experiment with
`RDI` master, `RSI = 9`, 64 steps and the declared writable master region
completes 16 instructions with `RAX = 4` and leaves master `+0x08 = 4`
(default-table lookup), with zero undeclared accesses. That is
emulated-original evidence and is separate from both admitted observations.

**Admitted exclusive-Metal observation (`dsh-metal-jd4nko98`, 2026-12-18).**
The authorized continuation reached the expected unsupported boundary
`_GfxSetShader` (`0x15ebbb0`) after the retained primitive setter, with
`handoff_verified`, `init_succeeded`, `context_active`, 56 events, operational
`settled: true`, placed/foreground/one-window checks true, owned termination
and settings restoration. This establishes observed continuation through the
retained setter; it does not establish general equivalence or independent
Metal effect measurements.

## Retention disposition

The earlier open alternatives (retain the original store, or substitute at the
state boundary) are resolved by the verified static contract and the admitted
original observation: the original CPU-only setter is retained. Substituting it
would duplicate the mapping table and conversion state without removing a GL
object or API dependency. No separate reconstructed or Metal implementation is
planned.

## Verified static contract and retention disposition (2026-12-18)

The pinned disassembly establishes the complete contract:

- `_GfxSetPrimitiveType` (`0x15ea76f`, 12 instructions) saves `rbx = *rdi`
  (the engine master), passes `esi` to `GetOpenGLPrimitiveType` at
  `0x15edff7`, stores the returned dword at `[rbx + 0x8]` and returns.
- `GetOpenGLPrimitiveType` reads a 9-entry dword table at RVA `0x1a79600`
  when the selector is at most 8 and returns 4 otherwise. The table is
  `0:0, 1:1, 2:3, 3:4, 4:5, 5:10, 6:11, 7:12, 8:13` (unsigned selector
  order, values 10–13 are the GL adjacency enums). The table is read-only
  data in the executable image; the body contains no GL API call, no
  indirect call and no store outside the master mode field.

The loading-screen caller `ShowBasicLoadText` sets `esi = 4` at `0xedfc86`
before the call at `0xedfc8b` and continues at `0xedfc90`. The retained
original therefore writes 5 (`GL_TRIANGLE_STRIP`) to master `+0x08`. The
[draw seam](../../../../renderer/engine/gfx_draw.cpp) reads that mode and
[the shared translation](../../../../renderer/draw_semantics.h) maps 5 to
`MTLPrimitiveTypeTriangleStrip`. The offscreen fullscreen caller also passes
selector 4 (`0xed7b93`), so both known callers use the supported subset
0, 1, 3, 4, 5; other selectors would be refused by the topology translation.

**Disposition: retained original.** This setter and its callee are CPU-only:
they read the executable's own read-only table and store the original GL
token at the original master offset, the representation the draw seam
already translates locally. Substituting them would duplicate the mapping
table and conversion state without removing a GL object or API dependency.
The Metal live guard at `0x15ea76f` was removed; the remaining sites are
unchanged. The caller calls `_GfxSetShader` at `0xedfc96` next, so after the
retained setter the expected load-screen boundary is `_GfxSetShader`
(`0x15ebbb0`), not a draw.

**Limits.** The mapping is static evidence; the retained setter has been
observed executing authentically in the original configuration
(`dsh-trace-mp9fgfgr`) and passed through under exclusive Metal
(`dsh-metal-jd4nko98`). Direct per-function Metal effect measurements,
return-register use, other callers and downstream usage of selectors outside
the supported subset remain unestablished.

## CTextSprite label caller runtime observation (2026-12-22)

The retained CPU-only setter is reached from `CPrimitivesContainer::Render`
inside the authentic startup label path. Authentic O trace `dsh-trace-qx035fg3`
(`gl`, entry `0x15ea76f`, caller return `0x14d2c7a` from the call at
`0x14d2c75`, invocation 1, count 1, selectors `handle=rdi:0:8`,
`master=rdi:0:369:indirect`, registers `rdi,rsi,rdx,rcx,rax`; observation
`c16bdc79b5ecc5c2ffa6cbf7901ec6cd60c1a5542c9b03175750086c34d66602`)
hit immediately (`breakpoint_hit_count: 1`, `caller_match_count: 1`,
`operational.ok: true`, status `observed`). Entry `rsi=3` (label container
selector 3 in this launch), exit `rax=4`, and master `+0x08` changes from 5 to
4, matching the verified static table mapping `3 -> 4` (`GL_TRIANGLES`). A
separate round-4 label observation `dsh-trace-caha114t` captured selector 4
with master mode changing to 5 (`GL_TRIANGLE_STRIP`), so the label-path
`CPrimitivesContainer` can supply either supported subset selector across
launches. The setter is retained original CPU code in G and M with no
replacement/site, so live G/M entry observations are unavailable without
changing retention; question `ce91a98c-8881-4870-9628-91e3c0cafdc7` was
deferred without O/G/M correspondence. This records runtime reachability and
mapping behavior only; GL call/pixel output and independent qualification
remain separate.
