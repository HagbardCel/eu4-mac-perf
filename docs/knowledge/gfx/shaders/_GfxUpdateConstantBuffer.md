# `_GfxUpdateConstantBuffer`

entry_rva: `0x00000000015ec3b5`
name: `_GfxUpdateConstantBuffer`
instruction_count: 15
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

Non-logging calls, in first-seen order: `_memcpy`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- `retain-original` stays valid only while this function's data layout and calling contract stay valid.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 15 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `_memcpy` at instruction `0x00000000015ec3d7`. Non-logging calls, in first-seen order: `_memcpy`.
- `inferred`: Copies dwords into the CPU pointer at header+8. Selector -1 uses the header's own count. A null header returns.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## CTextSprite label caller runtime observation (2026-12-22)

The retained CPU-only update path is reached on the authentic startup label
path from `CTextSprite::RenderToContext` caller `0x150485a`. Authentic O trace
`dsh-trace-zkjega3x` (`gl`, entry `0x15ec3b5`, caller `0x150485a`, invocation
1, count 1, selectors `handle=rdi:0:8`, `buffer=rsi:0:16`, `data=rdx:0:32`,
registers `rdi,rsi,rdx,rcx,rax`; observation
`ce0eef91a4b2d7d200713a651ce0ef9e5e7f37e5b606ea78041ae6c3183ecfb0`)
hit immediately (`breakpoint_hit_count: 1`, `caller_match_count: 1`,
`operational.ok: true`, status `observed`). Entry registers: `rcx=0xffffffff`
count selector (-1), buffer header `rsi` bytes
`1c0000000000000090771f0300600000` (count `0x1c`, destination pointer
`0x60031f7790`), source data `rdx` first 32 bytes
`26b4973a000000000000000000000000000000008eafea3a0000000000000000`; handle
and buffer bytes are unchanged entry/exit. Static semantics with selector -1
select `*buffer = 0x1c` dwords and copy 112 bytes into the buffer data pointer
via `_memcpy`; the source bytes show two nonzero floats at offsets 0 and 20
inside the observed prefix, and destination bytes beyond the selector were not
part of this observation. The function is retained original CPU code in G and
M with no replacement/site, so live G/M entry observations are unavailable
without changing retention; question `a4f8ae83-a8f5-48ec-b2d2-3ea1e980f5fa`
was deferred without O/G/M correspondence. This records runtime reachability
and branch observation for the retained update path; GL call/pixel output and
independent qualification remain separate.
