# `_GfxCreateIndexBuffer`

entry_rva: `0x00000000015ec154`
name: `_GfxCreateIndexBuffer`
instruction_count: 43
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

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
Indirect call instructions in the body: 3. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 43 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015ec18e`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `indirect`.
- `inferred`: Takes a header from a 128-slot cache or allocates 8 bytes, stores the index count, then generates an element-array buffer (0x8893) and uploads count*2 bytes.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **Static semantics:** `rdi` (object/header) is unused; `rsi` is the index data,
  `edx` the index count. The function increments `nGLIBCount` at RVA
  `0x2238584`, pops a header from the 128-slot cache (`g_IndexBufferCacheTop`
  `0x2238588`, `g_IndexBufferCache` `0x2238590`) or allocates 8 bytes with
  `operator new`, writes the count at `+0` and the backend name/identity at
  `+4`, generates and binds an element-array buffer (`0x8893`), and uploads
  `count * 2` bytes with `GL_STATIC_DRAW` (`0x88e4`). It returns the header in
  `rax`.
- **G:** `eu4_gl_live_create_index_buffer` (`site: create_index_buffer`) in
  `renderer/live/eu4_gl_live.cpp` performs the retained cache/count/header
  writes and issues direct GL buffer calls. `compare_create_index_buffer` in
  `validation/function_compare.py` checks count, returned header, exact GL/GL
  identity and preserves `CreateIndexBufferContractTests` coverage.
- **M:** `eu4_metal_live_create_index_buffer` in
  `renderer/live/eu4_metal_live.mm` is exported and installed at `0x15ec154`
  (replacing the guard). It validates the payload, updates `nGLIBCount`,
  allocates the 8-byte header, submits the index buffer to the Metal adapter
  and stores the adapter index at `+4`. Cross-Metal comparison ignores only
  the backend identity word `+4..+7`; GL/GL-live still requires exact nonzero
  identity equality.
- **Evidence:** O `dsh-trace-av1mm9eo` (inv 1, caller `0x14bfa60`), G
  `dsh-trace-6zv08azk` (`site:create_index_buffer`, artifact SHA-256
  `dbe0609f...`, inv 1), M `dsh-trace-_p1r46l2` (inv 1, artifact SHA-256
  `9c50df56...`). Count is `8922`; headers `da220000ae000000` (O/G) and
  `da220000ad000000` (M). Comparisons `.build/r9-create-ib-og`,
  `.build/r9-create-ib-om`, and `.build/r9-create-ib-gm` are all `exact`.
