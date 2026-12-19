# `_GfxDrawIndexed`

entry_rva: `0x00000000015eaa77`
name: `_GfxDrawIndexed`
instruction_count: 124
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

Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
Indirect call instructions in the body: 2. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 124 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `indirect` at instruction `0x00000000015eaaf4`. Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::EnableVertexAttribArrays`, `_glDrawElements`.
- `static-verified` in the pinned executable's indexed original: the context is in RDI, the signed count is in ESI, and the signed base vertex is in ECX. A count below 1 selects `master+0x68`. The draw reads mode from `master+8`. Both branches use `GL_UNSIGNED_SHORT` (`0x1403`) at byte offset zero in the bound element buffer. Base zero calls `glDrawElements`. The other branch dispatches through the recovered `glewDrawElementsBaseVertex` slot with the signed base. The dirty uniform and attribute paths are shared with the non-indexed draw.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Recovered implementation findings

The M6 correction at `23e8b99c`, recorded in
`analysis/m6/post-merge-correctness.md`, exercised signed base vertex in a
native GPU control. An effective vertex is `index + base`. Preserve the 16-bit
indices and use the native base-vertex draw where live storage retains its
original origin. For a captured vertex slice, subtract its retained origin
once, after adding the base. Reject negative effective vertices, out-of-range
fetches and arithmetic overflow. Subtracting the base, clamping indices or
assuming that a sparse draw touches `count` consecutive vertices changes
which vertices are fetched.

Derive per-vertex byte spans from the actual sparse indices and per-instance
spans from the divisor and instance count. A non-instanced draw still fetches
element zero of a positive-divisor attribute. Include the binding origin,
element offset, stride and format width in the bounds check. Capture failures
and truncated ranges leave the observation incomplete. The historical tests
separately exercised native indexed fetch, a synthetic replay with a nonzero
origin and an omitted-origin negative control. Authentic nonzero-origin
capture through the current live path remains unverified.

## Retained caller leads

The archived renderer investigations and the follow-up at `bd277442`
(`docs/eu4_macos_rendering_findings.md`) identify three paths beyond the
loading draw. Border mode-0 records keep a zero index value. Their record
`+0x04` is separate from the GL base vertex, and colour-state and VBO changes
split consecutive draws. Mesh rendering reaches the indexed draw at
`0x14c8404` from the subrecord loop in `CPdxMeshObject::RenderBuckets`
(`0x14c7da4`). The 0x50-byte `SFlushData` parent and 0xe8-byte mesh
subrecords have separate producers. Reusing the effect pointer can skip
effect state setup while the subrecord still binds object constants.
`CCountryNameCollection::RenderNames` calls the indexed draw at `0xe11647`
(return `0xe1164c`). Use these as caller identities for observations.
Keep rendering behavior driven by effective state and resources.
