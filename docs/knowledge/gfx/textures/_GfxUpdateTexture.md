# `_GfxUpdateTexture`

entry_rva: `0x00000000015ec66f`
name: `_GfxUpdateTexture`
instruction_count: 44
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

Non-logging calls, in first-seen order: `_glBindTexture`, `_glPixelStorei`, `_glTexImage2D`, `_glPixelStorei`, `_glBindTexture`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 44 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `_glBindTexture` at instruction `0x00000000015ec698`. Non-logging calls, in first-seen order: `_glBindTexture`, `_glPixelStorei`, `_glTexImage2D`, `_glPixelStorei`, `_glBindTexture`.
- `inferred`: Binds the name at object+4, sets unpack alignment to 1, calls glTexImage2D with the object's format fields and the new pointer, restores alignment to 4, and unbinds.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

The archived Metal implementation at `23e8b99c`
(`renderer/metal/eu4_gfx_texture.mm`) used the header's format and bytes per
pixel at `+0x30` and `+0x34`, converted some source channels into native
storage, and uploaded mip level zero after draining queued readers.
`glTexImage2D` redefines storage. An in-place upload into an existing
Metal level is suitable only when the observed dimensions, format, levels and
other effects correspond. Preserve the texture header identity, subresources
and data consumed by earlier draws. A live scope that can redefine allocation
needs matching original observations and a lifetime test across draws.

## O/G/M capability completion (round 12, 2026-12-20)

- **ABI and original semantics:** Entry registers are `rdi` (ignored handle),
  `rsi` (pixel pointer), `edx` width, `ecx` height, `r8` (ignored) and `r9`
  texture header pointer. A null header returns immediately. Otherwise the
  body binds `header+4` as `GL_TEXTURE_2D`, sets `GL_UNPACK_ALIGNMENT` to 1,
  calls `glTexImage2D(GL_TEXTURE_2D, 0, header+0x1c, width, height, 0,
  header+0x20, header+0x24, rsi)`, restores alignment 4, and unbinds
  `GL_TEXTURE_2D`. The header bytes are unchanged.
- **Authentic invocation 1:** O `dsh-trace-nix7wu9a` inv 1, caller
  `CEU3GraphicalMap::UpdateColorTexture(...)`, return RVA `0xed94bd`, width
  256, height 40, header `+4=0x1b2`, `+0x1c=0x8058` (RGBA8),
  `+0x20=0x80e1` (BGRA), `+0x24=0x1401` (UNSIGNED_BYTE), preserved entry
  == exit.
- **G:** `eu4_gl_live_update_texture` (`site: update_texture`, 9-byte
  prologue `4d 85 c9 0f 84 84 00 00 00`) returns on null header, validates
  the 0x28 header bytes / nonnegative extents / pixel readability, and
  performs the direct GL bind, pixel-store alignment 1, `glTexImage2D`,
  restore alignment 4, and unbind. `compare_update_texture` in
  `validation/function_compare.py` checks data presence, signed width/height,
  bound texture name presence, header fields `0x18..0x27` and exact header
  preservation; `UpdateTextureContractTests` covers exact and negative
  cases.
- **M:** The former `guard_update_tex` was removed; exported
  `eu4_metal_live_update_texture` is installed at `0x15ec66f`. The admitted
  live path is an in-place full-level upload of a registered 2-D RGBA8/BGRA
  texture whose header extent, internal format, pixel format/type and
  4-byte bpp match the observed 256×40 invocation: it constructs
  `EU4_OP_TEXTURE_UPDATE` for `width*height*4` bytes at level 0 and submits
  it through the shared backend, which creates a staging texture and blits
  it into the existing Metal level 0. Storage redefinition (different
  extent/format/cube), zero/negative extents, unregistered headers and
  unreadable pixels stop at a boundary with explicit reasons.
- **Evidence:** G `dsh-trace-sf277bjn` inv 1 (artifact `d9595910...`) matches
  O `dsh-trace-nix7wu9a` `exact` (`.build/r12-update-tex-1-og`). M
  `dsh-trace-31d7vx1a` inv 1 (artifact `6736fded...`) matches G and O
  `exact` (`.build/r12-update-tex-1-om`, `.build/r12-update-tex-1-gm`).
  Controls after this change: `tests.test_trace` 131 tests OK (9 skipped),
  arm64 live host 301 checks/0 failures, x86_64 live host 305 checks/0
  failures, both `eu4-direct-workload --engine-draw-unit` architectures
  exit 0. Site table: 111 rows — 36 replacement, 25 guard, 3 destroy_guard,
  3 callsite, 44 gl_trap.
- **Next frontier:** M capture `dsh-metal-ojfgqkkr/metal-live` (artifact
  `6736fded...`, presented image preserved, zero traps) advanced from
  12,878 to 13,287 ops past this update and stopped at
  `_GfxCreateRenderTargetTexture` (`0x15ecb7f`, caller RVA `0x10c8607`) with
  `expected_unsupported_engine_boundary` / "the render target format is
  outside the admitted Metal targets". The original/G wrapper currently
  admits formats 20 (R32F) and 11 (RGBA8); identify the O/G format/extent
  request at this caller before extending M.
- **Limits:** Storage redefinition/full reallocation via `glTexImage2D` on
  arbitrary formats or changed dimensions remains refused in M; lifetime
  test across draws using the updated contents was not independently added
  beyond continued execution to 13,287 ops with the presented image
  preserved.

## Window 19 current-artifact reviewed texture-update refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), caller `0xed94bd`
  (`CEU3GraphicalMap::UpdateColorTexture`) invocation 1 was re-established on
  current artifacts: O `dsh-trace-nix7wu9a` (reused authentic O), fresh G
  `dsh-trace-83yassmj` (library `00235f76…`), fresh M `dsh-trace-l3tpkgsw`
  (artifact `77362b8c…`, `ops_executed:5022`, `events:64`,
  `status:"initialized"`, `boundary:null`), selectors
  `registers:["rdi","rsi","rdx","rcx","r8","r9"]`,
  `memory:["header=r9:0:40"]`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `1fee0556-3e6e-429a-8798-ee0807c71ffc`, G/M
  `a276ecc6-3776-4827-a2be-147061b89dc7`, O/M
  `8a41ffaf-5102-4f0f-86b5-38dafca2ef73`, all effect
  `["texture-update-header-and-arguments"]`, findings `[]`, excluded
  `0x4..0x7` (backend identity word).
- **Settlement:** investigation `65276f86-383d-4a6b-af74-c362d2e7dedc` full
  reviewed `ogm`; header/arguments only (GPU uploaded texture content remains
  outside this CPU trace).
