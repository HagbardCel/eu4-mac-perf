# `_GfxUpdateVertexBuffer`

entry_rva: `0x00000000015ebd81`
name: `_GfxUpdateVertexBuffer`
instruction_count: 68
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

Non-logging calls, in first-seen order: `indirect`.
Indirect call instructions in the body: 4. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 68 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebdc3`. Non-logging calls, in first-seen order: `indirect`.
- `inferred`: Binds the buffer name and either replaces the whole store or calls glBufferSubData. A null name is skipped. It also disables vertex attribs on the current shader when that shader exists.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M capability completion (2026-12-20)

- **G/M:** The guard at `0x15ebd81` was replaced by
  `eu4_gl_live_update_vertex_buffer` (G) and exported
  `eu4_metal_live_update_vertex_buffer` (M). The CPU-side buffer name/header
  behavior and the current-shader attribute-disable side effect are retained;
  the upload is issued directly to GL or submitted to the Metal adapter.
  `compare_update_vertex_buffer` in `validation/function_compare.py` checks
  the buffer header/data store, shader pointer clear/attribute handling,
  caller-visible return and preserved bytes.
- **Evidence:** O `dsh-trace-m4x4wsl4`, G `dsh-trace-mqwojud_`, M
  `dsh-trace-ohl8zqri` (caller `0x14bfa60` sequence). Comparisons
  `.build/r9-update-vb-og`, `.build/r9-update-vb-om`, and
  `.build/r9-update-vb-gm` are all `exact`.

## Same-run original/G shadow upload in Venice

The [shadow capture and replay path](../../../plans/live-shadow-replay.md)
observed `_GfxUpdateVertexBuffer` at entry `0x15ebd81`, caller `0x14f6bf7`,
just after Cocoa presentation 901 (engine presentation 900). The retained
image shows the paused Venice HUD on 11 November 1444 during the map
transition. Acquisition `evidence:dsh-shadow-pkq2dtdc/acquisition` binds
that image, the original call and its GPU readback to one verified
background launch.

The original call uploaded four vertices with mode zero, replacing the
80-byte store. G initialized its own buffer from the original pre-state
and ran the reconstructed entry. The compared scope included 513 bytes of
declared engine regions (369-byte master, 52-byte shader header, 12-byte
vertex header, and 80 bytes of attribute records), with declared
identities normalized. It also included the buffer binding, attribute
enables, buffer usage, and all 80 bytes of the GPU buffer.

The intentional G-only payload mutation produced the first mismatch at
sequence 1, byte zero of the vertex store (original `00`, shadow `01`).
The original producer acknowledged stop after case retention. The launch
owner reaped the game and verified settings and staged-save restoration.
Offline replay of the retained prefix reproduced the same mismatch.
Running the same captured original rows through unmodified G compared
exactly in the declared upload scope. The pre-swap image identifies the
scenario. It is not a frame-pixel comparison. This result is diagnostic
and does not qualify G or establish parity for other uploads.

A second authentic launch used the unmodified G entry after Cocoa
presentation 3001 (engine presentation 3000). Acquisition
`evidence:dsh-shadow-x8hqb6wo/acquisition` shows the paused Venice HUD and
map imagery, and records the same entry and caller, one exact scoped upload,
and the source's continue acknowledgement. The launch owner verified
isolation, reaping, settings restoration, and staged-save removal. Each
comparison uses its own original call and its own GPU pre-state, so the two
independently rendered anchor images require no cross-launch alignment.

## Same-run upload consumer and target in Venice

The observer at `2163a301` followed the original 80-byte replacement
upload after Cocoa presentation 901 to a four-vertex triangle strip.
`CSpriteType::RenderInternal` issues `_GfxDraw`, and the observed GL
consumer is `glDrawArrays`. The upload and draw rows identify the same
native allocation, `buffer/3111/1`. Both enabled shader inputs in the draw
reference it. The canonical GL backend ran the draw with G's live upload
buffer and the intervening workload. The diagnostic covers the upload ABI
and engine regions declared above, the following GL draw, and the draw's
resolved BGRA8 color. The draw's engine entry, per-sample color and
depth/stencil values still need separate comparisons.

- **Unmodified G.** `evidence:dsh-shadow-eq7inh20/acquisition` compared the
  upload exactly. At operation 229 the 1728×1117, four-sample target already
  differed in 75,447 resolved pixels. Each draw changed 1,372 pixels and
  two additional pixels differed after the draw, at the right edge
  `(1727, 483)` and `(1727, 486)` in lower-left coordinates. The first
  reported mismatch is at draw entry. The prefix divergence and the two
  new differences remain open. The acquisition retained a 230-operation
  prefix and about 203 MiB of original replay data. Local case SHA-256
  `688b65bd8a377a0559a701f44b8041607c38df7b81f47d67958f815596b7ffb7`.
- **Omission control.** `evidence:dsh-shadow-m9tfmua3/acquisition` reached
  the same upload and consumer on a fresh Venice launch. G held its
  pre-draw target while O changed 1,372 pixels. The cumulative pre-draw
  mismatch also occurred here. Local case SHA-256
  `d23c49fe370a98a21879f3f1e2c114aa4f736ac0c237204e82b8d9713286b3f8`.

Both original sessions received stop after case retention. The monitored
owner reaped both games and verified settings restoration and staged-save
removal. Both cases reproduced their first mismatch, readback digests and
draw diagnostics in fresh GL workers. Native controls establish exact
comparison for array and indexed draws against analytic expected images.
Omitting either test draw leaves a matched entry and a differing result.
[Protocol and replay](../../../plans/live-shadow-replay.md#upload-to-draw-extension).
