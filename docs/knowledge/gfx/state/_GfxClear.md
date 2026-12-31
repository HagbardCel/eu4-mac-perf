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

## Reached offscreen-clear boundary and completion (2026-12-20)

- **Initial boundary:** Clean exclusive-M capture
  `evidence:dsh-metal-uewq_2cc/metal-live` (artifact `a767b022...`, presented
  image preserved, 64 events) reached `_GfxClear` (`0x15ea552`, caller
  `CBitmapFont::RenderToTexture` return RVA `0x146e986`) after 4,680 ops.
  Immediately before it, M logged `render_target_created`
  (`w=629 h=286 fmt=11 depth=0 texture=434 target=4`) and
  `render_target_bound` (`w=629 h=286 target=5 target_index=4`); the clear
  wrapper stopped at boundary with "clear targets an unregistered render
  target".
- **Offscreen clear capability completed:** The offscreen clear path now
  resolves the registered nondefault target (629×286, depth=0) with the
  canonical backend target index and translates the supplied colour/extent
  without constructing a default-target checkpoint or an attachment-less
  depth pass. `gfx_clear_translate` rejects zero masks (`flags == 0`) and
  negative scissor origins (`x < 0 || y < 0`), and `compare_clear` refuses
  non-null colour pointers whose `color` region was not captured
  (`incomplete`). Default-target `ShowBasicLoadText` (`target=0`, 1728×1117,
  `color=NULL`) traces O `dsh-trace-a5s06crk` inv 2 ↔ G `dsh-trace-360uja0p`
  inv 2 ↔ M `dsh-trace-bw5935mz` inv 2 are `exact` (`.build/r12-clear-2-og`,
  `.build/r12-clear-2-om`, `.build/r12-clear-2-gm`). M capture
  `dsh-metal-fitmll_y/metal-live` (artifact `dacb8e3f...`) advanced from
  4,680 to 4,681 ops past the offscreen `_GfxClear` (`caller 0x146e986`) and
  stopped at `_GfxSetRasterizerState`.
- **Round-13 trace status:** M trace `dsh-trace-qakng0ng` (artifact
  `7021fa76...`, inv 71, caller `CBitmapFont::RenderToTexture` return RVA
  `0x146e986`, selectors master `rdi:0:304:indirect`, color `rdx:0:16`) captured
  the offscreen 629×286 clear with entry `rsi=1`, color bytes all zero and
  master preserved. O/G caller-filtered attempts
  (`dsh-trace-rb8lcvrn`, `dsh-trace-4m3xhbuh`, `dsh-trace-0wujwe_k`,
  `dsh-trace-dl39xxov`) stopped incomplete after 35/28 hits because the 120 s
  trace session cap expires before global hit 71; no O/G trace at this caller
  exists yet, so O/M and G/M exactness for the offscreen clear must not be
  claimed.
- **Round-16 O/G/M caller-gated completion (2026-12-21):** With the T1 direct
  `E8` callsite gate, fresh traces at caller `0x146e986`
  (`CBitmapFont::RenderToTexture`) matched on invocation 1 with
  `caller_match_count=1`: O `dsh-trace-6bgrixaf` (entry `rsi=1`, non-null zero
  colour at `rdx`), G `dsh-trace-n88wvfm7` (artifact `eeef0dd...`,
  `build_current: true`) and M `dsh-trace-_thx_rtr` (artifact `4b9119...`,
  `build_current: true`, Metal report `status: initialized`, 4,680 ops). The
  same selectors `master=rdi:0:304:indirect` and `color=rdx:0:16` are used in
  reviewed comparisons O/G `8dae4d06-d82e-4fe6-8e33-03ee79359c70`, O/M
  `c5ab1b8f-011a-499d-9a8d-b14058574bc9` and G/M
  `840d84fa-4785-4cdc-9c8a-eb6ca98ec262`: all `exact` for
  `clear-input-and-preservation`, no findings/excluded offsets, master and
  colour memory preserved. This closes the offscreen 629×286 caller O/G/M input
  and preservation gap previously blocked by the 120 s global-hit limit; actual
  target pixel content of this clear remains unobserved by the trace contract.
- **Limits:** M checkpoint readback remains default-target-only; the
  default-target O/G/M clear path remains the established `(0,0,0,1)`
  full-window contract. Offscreen scissored/partial clears, non-null colour mask
  variants and target destruction beyond the reached `depth=0` path were not
  separately observed.
