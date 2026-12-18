# `_GfxSetPrimitiveType`

entry_rva: `0x00000000015ea76f`
name: `_GfxSetPrimitiveType`
instruction_count: 12
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `undetermined`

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
stopped at the guard from caller `0xedfc90` after the corrected clear.
The guard intercepted entry. This observation supplies no result from the
original setter under Metal. The selector for this invocation, validity of
the conversion table under Metal, consequential return-register use and
downstream consumption remain unestablished. The offscreen caller is distinct.

## Open architectural alternatives

Retaining the original store could let a draw consumer translate the token
locally. A substitution could instead translate at the state boundary if
all retained readers still see the required values. Whether either choice
avoids extra state or conversion machinery depends on the actual readers and
initialization dependencies. No intervention boundary is established.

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

**Limits.** The mapping is static evidence; the retained setter has not yet
been observed executing inside exclusive Metal. The 2026-12-18 continuation
attempt refused before launch with `settings_missing` and produced no
acquisition. Return-register use, other callers and downstream usage of
selectors outside the supported subset remain unestablished.
