# `_GfxCreateSampler`

entry_rva: `0x00000000015ecf12`
name: `_GfxCreateSampler`
instruction_count: 62
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `_AtomicFetchAndIncrement32`, `/usr/lib/libc++.1.dylib::operator.new`, `GetOpenGLTextureWrapType`, `GetOpenGLTextureMagFilterType`, `GetOpenGLTextureMinFilterype`, `GetOpenGLTextureMipFilterype`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 62 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `_AtomicFetchAndIncrement32` at instruction `0x00000000015ecf2a`. Non-logging calls, in first-seen order: `_AtomicFetchAndIncrement32`, `/usr/lib/libc++.1.dylib::operator.new`, `GetOpenGLTextureWrapType`, `GetOpenGLTextureMagFilterType`, `GetOpenGLTextureMinFilterype`, `GetOpenGLTextureMipFilterype`.
- `inferred`: Allocates 0x2c bytes, takes an atomic sampler id, and stores wrap and filter values translated by GetOpenGLTexture* helpers. It does not create a GL sampler object.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G reconstruction and equivalence (Window 18, 2026-12-29)

- **Static ABI and conversion (`static-verified`):** entry `0x15ecf12`, 62 instructions.
  `rdi` is the master pointer (reads `u32` maximum anisotropy at `+0xa8`); `rsi`
  is the `0x28`-byte descriptor; `rax` returns a fresh `0x2c`-byte header.
  Atomic sampler identity is `fetch_add(locSamplerID)` with a second fetch when
  the result is zero, yielding `1,2,…` from the initialized-zero global; no other
  body reads `locSamplerID`. Header layout: `+0x00` id; `+0x04/+0x08/+0x0c/+0x10`
  = descriptor dwords `0,1,3,2`; `+0x14` float anisotropy (descriptor dword 4
  signed negative selects master max, zero selects 1, then unsigned clamp to
  master max); `+0x18/+0x1c` wrap S/T; `+0x20/+0x24` mag/min filters; `+0x28`
  mip filter. Pinned tables: wrap `{1:0x8370,2:0x812f,3:0x812d,4:0x8370}`
  else `0x2901`; mag/min `{0:0x2601,1:0x2600,2:0x2601,3:0x2601}` else `0x2600`;
  mip `(min==0x2601 && type<4) ? 0x2701 : 0x2700`. No GL call is made.
- **G and shared CPU reuse:** registered G site `sampler` (`_GfxCreateSampler`,
  `eu4_gl_live_create_sampler`) validates master/descriptor readability and calls
  `eu4::re::gfx::gfx_create_sampler` in `renderer/engine/gfx_set_textures.cpp`.
  The same engine helper is now used by the Metal `_GfxCreateSampler` wrapper,
  replacing its duplicated wrap/filter tables and signed anisotropy clamp.
  Contract `sampler-create-abi` covers full `0x2c` header bytes, descriptor and
  master preservation, and return identity/aliasing.
- **Observed O/G pair:** O `dsh-trace-yymd6sxx` and corrected G
  `dsh-trace-xi7mzy26` (library `3494cb8d…`) at caller `0x15120c5`
  (`CreateSamplers`), invocation 1. Observed descriptor
  `00000000000000000000000000040000ffffffff0200000002000000020000000000000000000000`
  (anisotropy `-1`, filters/wrap `2,2,2,0,0`); O returns
  `0100000000000000000000000004000000000000000080400129000001290000012600000126000001270000`
  with master and descriptor unchanged, and G is byte-identical.
- **Negative control and positive proof:** injected G defect swapped descriptor
  dwords 2/3 in the header; divergent G `dsh-trace-ly5h56ap` (artifact
  `80f93459…`) produced findings at bytes `0xd`/`0x11` and
  `failed_effects:["sampler-create-abi"]` in `.build/r18-sampler-neg-2`
  (control id `60535569-c5ba-49a9-9a0d-0c104e7cd9ec`). Restored G produced exact
  positive `.build/r18-sampler-og-1` (id `10895f02-3201-4977-a73c-93419ad9e977`,
  findings `[]`, excluded `[]`, effect `sampler-create-abi`). Reviewed comparator
  returns `unsupported` because the integration revision lacks this candidate
  contract.
- **Limits / pending:** M dispatch (`wrapper_create_sampler`) is built from the
  same helper but G/M and O/M correspondence remains unestablished. Only this
  startup caller/invocation and descriptor are runtime-verified; other callers
  (`CPdxMap::CreateFoWSamplers` at `0x10c815f`, `0x10c8183`, `0x10c81b9`) and
  unexercised anisotropy/filter/wrap/identity branches remain unobserved.

## Current-build full O/G/M closure (Window 18, 2026-12-29)

- **M dispatch:** `kSites` entry `{0x15ecf12, "_GfxCreateSampler", 6,
  kPrologue6, 0, "replacement", "replacement",
  FN_PTR(eu4_metal_live_create_sampler)}`. The wrapper body was moved out of
  the anonymous namespace and exported as `eu4_metal_live_create_sampler`; it
  guards the active master and 0x28 descriptor, calls the shared
  `gfx_create_sampler` helper, and returns the allocated header.
- **Current-build triangle (contract `028527ef…`, investigation
  `4ec5d4c0-824b-4eb8-bcc7-a74b99be5a7b`):** O `dsh-trace-yymd6sxx`, current G
  `dsh-trace-7hqnmazm` (library `c851ad34…`), current M `dsh-trace-6bk6_eb1`
  (artifact `1f92cdbd…`, caller `0x15120c5` `CreateSamplers`, invocation 1,
  dispatch frame `eu4_metal_live_create_sampler`, Metal report
  `status:"initialized"`, context active, init succeeded, handoff verified,
  events 6, ops 0). Header `0x2c` bytes, master anisotropy/outside bytes, and
  descriptor are identical in all three modes.
  - O/G: negative `226c78f3-cb95-46b0-a688-879db31cc1f3`
    (`.build/r18-sampler-m-neg-1`, retained G defect swapped descriptor bytes
    0xd/0x11 -> sampler bytes differ, failed `sampler-create-abi`); positive
    `4a473087-88d8-455d-8331-044cb0f4328d` exact in `.build/r18-sampler-m-og-1`,
    findings `[]`, excluded `[]`.
  - G/M: negative `dfe4022f-d515-4e3d-a137-cc83336000a5`
    (`.build/r18-sampler-m-gm-neg-1`, M defect `dsh-trace-a6kumo_7` flipped
    header byte 0x10 -> `the consequential sampler byte 0x10 differs
    (0x00 vs 0x01)`, failed `sampler-create-abi`); positive
    `17c5547d-4a2d-4a54-bbd0-7ff5a02dabea` exact in `.build/r18-sampler-m-gm-1`,
    findings `[]`, excluded `[]`.
  - O/M: negative `b6d04fc5-d925-4006-b091-282a8e435aa1`
    (`.build/r18-sampler-m-om-neg-1`, same M defect); positive
    `55a5dd30-180e-4d7b-aede-2f608217f4bf` exact in `.build/r18-sampler-m-om-1`,
    findings `[]`, excluded `[]`. Restored M rebuild SHA-256 `1f92cdbd…`
    matches the correct artifact.
- **Validation level / limits:** CPU transition equality for the full `0x2c`
  header, master/descriptor preservation, and return identity at this one
  startup invocation/descriptor. No GL sampler object exists in this function;
  other callers and anisotropy/filter/wrap/identity branches remain
  unobserved, and Metal GPU sampling behavior is not claimed by this contract.
- **Current-contract/current-artifact revalidation:** Under contract
  `99282c52…` and M artifact `a07bfa67…` (investigation
  `e0cdc727-e020-4b77-ab1b-4c05ed3606e0`), current M `dsh-trace-hm2uja0o`
  (dispatch `eu4_metal_live_create_sampler`, events 6, ops 0, context active,
  handoff verified, initialized) reproduced exact O/G
  (`c008a54d-bf46-4edd-a9f8-8bbba6b4bfde`), G/M
  (`fd048262-aeb0-4e5e-8b15-9928e47e541e`), and O/M
  (`0b903592-023b-4c72-a22e-bad000ec1347`) with fresh in-question controls
  (`09be7508…`, `4cddcc53…`, `8bc41908…`), findings/excluded `[]`.
