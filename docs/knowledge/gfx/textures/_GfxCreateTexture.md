# `_GfxCreateTexture`

entry_rva: `0x00000000015ec61d`
name: `_GfxCreateTexture`
instruction_count: 29
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `retain-original`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `_GfxInitializeTexture`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- `retain-original` stays valid only while this function's data layout and calling contract stay valid.
- This wrapper stays `retain-original` only if its callee is replaced and the `0x44`-byte header contract stays valid.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 29 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015ec636`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `_GfxInitializeTexture`.
- `inferred`: Allocates 0x44 bytes, zeroes the header, and calls _GfxInitializeTexture. The decompilation shows the initialize call with no explicit arguments, which is not a trustworthy ABI by itself.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Verified initializer call site

The retained wrapper calls `_GfxInitializeTexture` at `0x1015ec65e`; the
instruction following the call, and therefore the initializer's return
address, is `0x1015ec663`. This is the only entry used by the admitted
creation path. The live seam admits `_GfxInitializeTexture` only from that
return RVA when the pinned executable identity is verified; the other decoded
caller (`CTextureHandler::ReloadTexture`, `0x1015d074a`) is outside the
admitted fresh-header contract.

Native host controls do not establish authentic callsite admission because
they do not run inside the pinned executable; the next authorized original
execution verifies compatibility with the actual startup path.
