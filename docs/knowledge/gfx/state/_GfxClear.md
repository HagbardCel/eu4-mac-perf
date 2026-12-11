# `_GfxClear`

entry_rva: `0x00000000015ea552`
name: `_GfxClear`
instruction_count: 96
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

Non-logging calls, in first-seen order: `_glDepthMask`, `_glStencilMask`, `_glScissor`, `_glEnable`, `_glColorMask`, `_glClearColor`, `_glClear`, `_glColorMask`, `_glDisable`, `_glDepthMask`, `_glStencilMask`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 96 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_glDepthMask` at instruction `0x00000000015ea5ad`. Non-logging calls, in first-seen order: `_glDepthMask`, `_glStencilMask`, `_glScissor`, `_glEnable`, `_glColorMask`, `_glClearColor`, `_glClear`, `_glColorMask`, `_glDisable`, `_glDepthMask`, `_glStencilMask`.
- `inferred`: Forces depth and stencil masks writable, optionally applies a scissor from the master viewport, sets a color mask and clear color from the argument, calls glClear with a mask built from the flags, then restores the color mask, depth mask, and stencil mask from the master.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Verified live contract and authentic input (2026-12-11)

Authentic original acquisition `dsh-trace-4zbqx12u` (mode `gl`, session
2026-12-11T07:36:27Z–08:06:27Z) reached `_GfxClear` at invocation 1. The
return address is `0xedfbef` in `CEU3Graphics::ShowBasicLoadText` (`0xedfaf8`).
The intervening `CGraphics::ClearScene` (`0x149daac`) tail-jumps to `_GfxClear`,
so `0xedfbef` is the `ClearScene` callsite return address in
`ShowBasicLoadText`. The earlier attribution to
`CEU3Graphics::LoadLoadingScreens` is corrected.

Observed inputs: `ESI = 7` (colour, depth and stencil) and `RDX = 0` (no colour
pointer). The entry observation establishes the selected branch; it does not
observe the effective `glClearColor` arguments. Those arguments follow from the
pinned body below rather than from the trace.

The pinned body's null-colour default is `(0,0,0,1)` — `R`, `G` and `B` are
zeroed locals and `A = 0x3f800000`; the argument pointer is used only when
non-null. This is static-verified from the retained instruction bytes.

**Correction (applied 2026-12-11).** The reconstructed translator and the
retained checkpoint witness used `(0,0,1,0)`. That was the reconstruction's
declared operation, not an original observation; it disagreed with the pinned
default and the authentic input. `renderer/engine/gfx_clear.cpp` now uses the
pinned `(0,0,0,1)` default; the supported domain still refuses a non-null
caller colour, and the original's colour-copy semantics remain documented but
not implemented. The
checkpoint admission requires the corrected operation and verifies that the
retained BGRA8 image is uniform and equals the declared colour. Historical blue
checkpoints remain admissible only through a checkpoint-only exception bound to
their exact retained witness digests; they stay valid for their own artifacts
and are not original-equivalence evidence. An after-clear continuation must
satisfy the corrected contract without that exception. Corrected checkpoint
`dsh-metal-lomln42l`
retains a uniform black image (`137637b6…`); the continuation
`dsh-metal-bk73ccxq` reaches `_GfxSetVertexBuffers` with the same image.

Verified body effects, in order: flags bit 1/2/4 map to GL `0x4000`/`0x100`/
`0x400`; the scissor is read from master `+0xbc/+0xc0/+0xb0/+0xac`; the scissor
test is enabled iff `master+0x60 == 0`; the colour mask is forced to
`(1,1,1,1)` and restored from `master+0x2c..0x2f`; the colour is the argument or
the `(0,0,0,1)` default; `glClear`; the scissor test is disabled iff
`master+0x60 == 0`; the depth mask is forced to 1 iff `master+0x31 == 0` and then
back to 0; the stencil mask is forced to `0xffffff` iff `master+0x40 == 0` and
then back to 0. The body does not call `glClearDepth`/`glClearStencil`; it
therefore uses the currently effective GL clear values. The initial values are
depth `1.0` and stencil `0`, but this body does not establish that no earlier
operation changed them. The supported `1.0 / 0` domain requires prior
initialization or effective-state evidence; the stencil write mask likewise
does not establish the attachment's actual bit width.
