# `_GfxSetConstantBuffer`

entry_rva: `0x00000000015ec36a`
name: `_GfxSetConstantBuffer`
instruction_count: 21
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `retain-original`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

No non-logging call.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- `retain-original` stays valid only while this function's data layout and calling contract stay valid.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 21 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First memory operand is `MOV` RDI+0 at instruction `0x00000000015ec36e`. No non-logging call.
- `inferred`: No calls. Loads the object through the handle. If the selector is -1, the stored count is the buffer's first dword plus 3, shifted right by 2. Otherwise the count is a signed divide-by-4 of the selector plus 3, with the wrap described in the existing contract. Writes the count and pointer, and sets the byte at +0x128.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.
- `runtime-observed`: The 2026-10-25 P5a session qualified 64 calls of this function ([publication](../../../../../results/20261025T155406Z-gfx-live-publication/publication-summary.md)). That does not cover every selector.
- See the [setter ABI](../../functions/_GfxSetConstantBuffer/contract.md) and [draw consumer](../e0a-draw-abi.md#constant-data-and-retention). The draw interprets the stored count as a number of vec4 elements.

## CTextSprite label caller runtime observation (2026-12-22)

The retained CPU-only setter is reached on the authentic startup label path
from `CTextSprite::RenderToContext` caller `0x1504875`. Authentic O trace
`dsh-trace-4g82pdja` (`gl`, entry `0x15ec36a`, caller `0x1504875`, invocation
1, count 1, selectors `handle=rdi:0:8`, `buffer=rsi:0:16`,
`master=rdi:0:408:indirect`, registers `rdi,rsi,rdx,rcx,r8,r9,rax`;
observation `c8de578545eb8dca6f3d5a61ecd15fd5fa02d20736ec7f24b9708756a0d522ce`)
hit immediately (`breakpoint_hit_count: 1`, `caller_match_count: 1`,
`operational.ok: true`, status `observed`). Entry registers: `rcx=0` slot,
`r9=0xffffffff` selector, `rdx=3`, `r8=0`, handle/master pointer `rdi`, and
buffer header `rsi=0x6000b33f70` with bytes
`1c00000000000000703fb30000600000` (count `0x1c`, data pointer
`0x600000b33f70`). With selector `-1`, static semantics compute
`(0x1c + 3) >> 2 = 7` dwords and store count 7 plus the buffer pointer in
master slot 0 (`+0xc8`, `+0xd0`) and set dirty byte `+0x128`; entry/exit master
regions confirm the change while handle/buffer bytes are preserved. The
function is retained original CPU code in G and M (no replacement/site), so
G/M live entry observations are unavailable without changing retention;
question `e5ceffaa-b71c-428f-b51d-a6561a71d2ae` was deferred without O/G/M
correspondence. This records runtime reachability and branch observation for
the retained setter; GL call/pixel output and independent qualification remain
separate.
