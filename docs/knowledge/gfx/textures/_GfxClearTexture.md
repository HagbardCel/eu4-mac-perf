# `_GfxClearTexture`

entry_rva: `0x00000000015ec836`
name: `_GfxClearTexture`
instruction_count: 45
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`, `_glDeleteTextures`.
Indirect call instructions in the body: 4. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 45 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ec85f`. Non-logging calls, in first-seen order: `indirect`, `_glDeleteTextures`.
- `inferred`: Deletes renderbuffers and framebuffers at object+0x10, +8, +0x14, and +0xc, then deletes the texture name at +4.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Reached candidate boundary (2026-12-20)

Exclusive Metal capture `dsh-metal-xhkll0ja/metal-live` (artifact SHA-256
`6e786f1b...`) stopped at `_GfxClearTexture` (`0x15ec836`, caller
`0x15ec827` inside `_GfxDestroyTexture`) after 7 operations with presentation
reached. The static body deletes optional renderbuffers/framebuffers
(`+0x1a`, `+0x19`, `+0x1b` flags), clears the fields, calls
`glDeleteTextures(1, header + 4)`, and zeroes `header + 4`.

## O/G/M capability completion (2026-12-20)

- **Original CPU/GL behavior:** `rdi` is the texture header. For nonnull
  headers, flags at `+0x1a` (delete renderbuffer at `+0x10`), `+0x19` (delete
  framebuffer at `+0x08`), and `+0x1b` (delete renderbuffer at `+0x14` and
  framebuffer at `+0x0c`) each clear their flag and name slot on a nonzero
  flag. The function always zeroes `+0x0c`, calls `glDeleteTextures(1, +4)`,
  and zeroes the texture name at `+4`; `+0x00` and `+0x18` are preserved.
  The retained caller `_GfxDestroyTexture` (`0x15ec814`, caller return RVA
  `0x15ec827`) then performs its original `operator delete`.
- **G:** `eu4_gl_live_clear_texture` (`site: clear_texture`, 9-byte prologue
  `48 85 ff 0f 84 a2 00 00 00`) in `renderer/live/eu4_gl_live.cpp` reproduces
  the flag-guarded renderbuffer/framebuffer deletions, texture deletion, and
  header zeroing through direct GL calls. `compare_clear_texture` in
  `validation/function_compare.py` checks the exact header cleanup
  transformation, flags cleared, identity zeroed and preserved bytes;
  `ClearTextureContractTests` covers exact and negative cases.
- **M (invocation 1 disposition):** The former `guard_clear_tex` was removed;
  exported `eu4_metal_live_clear_texture` is installed at `0x15ec836`. It
  validates the header, retires the registered Metal texture through the new
  `eu4_live_metal_destroy_texture` adapter entry (`EU4_OP_TEXTURE_DESTROY`,
  clearing matching bindings and fallback identity), then zeroes `+0x0c` and
  `+0x04`. Cross-Metal comparison masks only the backend identity words in
  the entry header and requires exact exit-header equality.
- **Evidence (invocation 1):** O `dsh-trace-wp0ew5qx` (inv 1, caller
  `GfxDestroyTexture`, entry `0100000002000000...`, exit
  `0100000000000000...`), G `dsh-trace-xe1ssoz3` (`site:clear_texture`,
  artifact SHA-256 `050af3c9...`, inv 1), M `dsh-trace-59wrex_h` (artifact
  SHA-256 `623ba2d3...`, inv 1). Comparisons `.build/r10-clear-tex-og`,
  `.build/r10-clear-tex-om`, and `.build/r10-clear-tex-gm` are all `exact`.
  After this capability, M capture `dsh-metal-o689nc4l/metal-live`
  (artifact SHA-256 `623ba2d3...`) advanced to 10 operations before stopping
  at `_GfxSetBlendState` (`0x15ea0bf`, caller `0x14f6bb4`) with
  `engine_invariant_failure` / "unsupported state or wireframe active".

## Invocation 2 nonzero-flag completion (round 12, 2026-12-20)

- **O/G evidence:** O `dsh-trace-_jrmax5c` inv 1..16 (all caller
  `GfxDestroyTexture`, return RVA `0x15ec827`) shows inv 1 zero-flag header
  cleanup and inv 2..16 headers carrying backend identities at `+4` and
  `+8/+0x0c` and framebuffer flag `+0x19=1`, with exit header all zero after
  the guarded cleanup. Inv 2 entry header from O and G is
  `00000000b20100000400000004000000000000000000000000010000`; G
  `dsh-trace-ccn07wf1` inv 2 matches O inv 2 `exact`
  (`.build/r12-clear-tex-2-og-v2`).
- **M implementation:** `eu4_metal_live_clear_texture` no longer refuses
  nonzero `+0x19/+0x1a/+0x1b` flags. It calls
  `eu4_live_metal_destroy_texture`, then mirrors the original header cleanup:
  zero `+0x10`/clear `+0x1a`, zero `+0x08`/clear `+0x19`, zero
  `+0x14`/clear `+0x1b`, and always zero `+0x0c` and `+0x04`.
  `eu4_live_metal_destroy_texture` resolves the matching target record,
  calls `metal_incremental_destroy_target` to retire target-backed storage,
  erases the target record, and skips `EU4_OP_TEXTURE_DESTROY` (workload
  admission refuses destroying target-backed storage); ordinary textures
  still submit `EU4_OP_TEXTURE_DESTROY`.
- **Comparator:** Cross-Metal `compare_clear_texture` now normalizes each
  resource-identity dword at `+4..+0x17` (texture/framebuffer/depth/color
  names) to its zero/nonzero predicate while retaining exact comparison of
  flags `+0x18..+0x1b` and the byte `+0x00` prefix and requiring exact exit
  header equality. `tests.test_trace` passes after this change.
- **Evidence (invocation 2):** M `dsh-trace-sfbqjpnm` inv 2 (`site:
  clear_texture`, artifact SHA-256 `c13fab63...`), entry showing `+8/+0x0c`
  backend identity `5` vs O/G `4` and `+0x19=1`; O ↔ M
  (`.build/r12-clear-tex-2-om-v2`) and G ↔ M
  (`.build/r12-clear-tex-2-gm-v2`) are both `exact`. M capture
  `dsh-metal-4oqq5w6q/metal-live` (artifact `c13fab63...`) advanced from
  4,684 to 12,878 ops past this clear and later `_GfxUpdateTexture`, with
  zero GL traps/prohibited GL and checkpoint/presented image preserved
  (`137637b6...` / `c668b054...`).

## Window 19 current-artifact reviewed clear-texture refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0x15ec827`
  (`GfxDestroyTexture`) invocation 1 was re-established on current artifacts:
  O `dsh-trace-wp0ew5qx` (reused authentic O), fresh G `dsh-trace-qty_pryp`
  (library `00235f76…`), fresh M `dsh-trace-owgqpzy6` (artifact `77362b8c…`,
  `ops_executed:7`, `events:64`, `status:"initialized"`, `boundary:null`),
  selectors `registers:["rdi","rax"]`, `memory:["header=rdi:0:28"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `c7e0d338-aa4a-422f-a7e8-71075f584a60`, G/M
  `6d3ff8cd-6c0c-432c-b420-1744d0256385`, O/M
  `57a8b150-bbf8-4714-98b1-cbccad8e60f9`, all effect
  `["clear-texture-header-cleanup"]`, findings `[]`, excluded backend
  identity dwords `0x4..0x17` across Metal only.
- **Settlement:** investigation `3f932312-672e-4ebc-934d-63fb8ce5286e` full
  reviewed `ogm`; header cleanup and backend-identity retirement only (GPU
  resource content not claimed).
