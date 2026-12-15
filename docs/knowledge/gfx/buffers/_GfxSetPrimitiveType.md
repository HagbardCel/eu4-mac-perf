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
