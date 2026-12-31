# `_GfxDestroyVertexBuffer`

entry_rva: `0x00000000015ebd4c`
name: `_GfxDestroyVertexBuffer`
instruction_count: 18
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

Non-logging calls, in first-seen order: `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 18 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebd6a`. Non-logging calls, in first-seen order: `indirect`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: glDeleteBuffers on the name at header+8, deletes the header, and decrements nGLVBCount.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Live lifetime comparison

The `vertex-buffer-release` effect requires two observations from the same
non-null invocation:

- The system allocator returns from exactly one `free` of the entry header
  pointer, on the traced thread. The observer matches the allocator return
  address and stack pointer within the enclosing function invocation.
- The buffer identity in the entry header is live before the call and retired
  after it in the same backend owner. O and G sample `glIsBuffer` for each
  run's own header name in the same current GL context. M checks the adapter
  registration and the actual Metal resource slot, including its liveness
  flag. Metal slot zero is a valid identity. The comparison preserves
  stride/count and excludes the backend-local identity word (`+8..+11`) for
  every pair, including O/G.

`eu4_trace` takes these samples automatically at this entry. Trace the
reconstructed site `destroy_vertex_buffer` in G and the exported
`eu4_metal_live_destroy_vertex_buffer` in M with `"registers": ["rdi"],
"memory": []` (omitting exit reads of the freed header, since the automatic
lifetime witness captures the 12-byte entry header directly). The comparison
needs fresh acquisitions from all applicable roles. Earlier header-only observations
remain useful for dispatch and entry ABI research. Missing exit memory or a
change in header bytes cannot establish a free. Backend retirement means the
buffer leaves the backend's live resource table or GL namespace. It makes no
claim about when in-flight GPU work releases its references.
