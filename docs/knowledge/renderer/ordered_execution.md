# Ordered execution and persistent resources

Established by candidate execution in the reconstructed OpenGL and Metal
backends with synthetic fixtures. The synthetic ordered workload is
independently qualified at `e29f56b2f3237930818a019afd4c172f9d121ada`
([authoritative receipt](../../status.md#current-integrated-qualification)); this
note remains synthetic evidence, not original-EU4 evidence, and states how the
reconstructed execution model behaves as the prerequisite for testing retained
original workloads later.

## Resource identity and order

- One declared buffer, texture, program or target identity corresponds to one
  native object for as long as that identity is live. Two identities with
  identical payloads remain two objects. Destruction ends an identity;
  recreation creates a new generation, not a mutation of the old one.
- Prepared resources and linked programs are created once. Moving to the next
  operation never recreates an attachment, re-uploads a buffer or recompiles a
  program, except for the operation that explicitly recreates a resource.
- A texture update changes one declared level in place. A texture recreate
  requires a destroyed identity and replaces the first declared level's
  contents; the other declared levels keep their contents. Target-owned storage
  cannot be destroyed or recreated.
- A Metal prepared draw retains sampler state and the canonical texture
  identity, not the native texture object. Encoding resolves the current
  generation, so a draw after recreation samples the new contents, while
  already encoded commands keep the object they consumed. A destroyed or
  missing texture is a precise execution failure, never a skipped binding.
- Use after destruction, duplicate destruction, recreation while live and
  recreation of target-owned storage are refused at the operation boundary, in
  the loader for serialized workloads and in the backend for direct incremental
  calls.
- Operations execute in their declared order in one native context. A recorded
  clear is a rendering operation with its own captured state; attachment
  initialization is harness state and cannot be reordered with it. On Metal the
  command buffer may change only at an explicit frame boundary (see below).
- A buffer update changes bytes inside the existing allocation. Every later
  indexed draw is validated against the effective bytes, and its attribute
  pointers continue to consume the same buffer identity.
- A target may own a texture resource as its colour storage. Sampling that
  texture after a draw therefore consumes the candidate-produced contents, not a
  re-uploaded seed and not a captured snapshot. Sampling it while writing the
  same target is a feedback alias and is refused.
- Attachment contents survive framebuffer switches. Admission requires a
  completely seeded or completely cleared target: a partially written
  attachment is not treated as initialized.
- A linked program's active uniform interface is reflected once at preparation;
  every referencing draw must supply exactly that interface, including array
  extent and float width. Partial arrays are refused instead of leaving the
  remaining elements stale.
- Execution order is part of the admitted contract: only the next operation is
  admitted, and a failed operation prevents successors.
- Sampler state is draw-time state: one texture object can be sampled with
  different state in consecutive draws, and every applicable value, including a
  disabled compare mode and the default anisotropy, is restored explicitly.
- The trusted observer records the actual indexed submission arguments, the
  bound index buffer and its bytes, and every allocated level of each sampled
  texture. Sampling a target's storage is therefore observable as the same
  process-local texture object that is attached to the framebuffer.

## Frame boundaries and persistent execution

- A `frame` operation is a submission boundary with no target, draw state or
  payload. It partitions the ordered stream; it does not reset resources,
  targets or programs.
- The OpenGL backend executes it as a no-op in the persistent context.
- The Metal adapter commits and waits for the current command buffer, creates a
  new one and reassociates it through `metal_frame_boundary` after the
  submission. Target contents are loaded rather than reseeded; the target's
  initialized state is unchanged.
- A trailing frame boundary adds no submission. A boundary between operations
  adds one ordered submission. The Metal execution report exposes
  `gpu.submissions` so the lifecycle is observable.
- The development control clears a target red in the first frame and draws a
  blue half-frame quad in the second without clearing. Both backends produce the
  persisted red/blue result exactly; Metal reports two submissions for the split
  form and one for a trailing boundary with the same result.
- Frame boundaries are representation and lifecycle, not presentation.
  Presentation, swapchain acquisition and startup image sequencing remain
  adapter/live concerns.

## Metal implementation

The Metal backend now implements the same ordered lifecycle. Its scientific
additions and remaining boundaries are:

- **One prepared object per identity.** Each canonical buffer becomes one
  `MTLBuffer`; each uploaded texture one `MTLTexture`; each target one colour
  texture (plus depth/stencil storage when declared), with compact vertex-buffer
  slots assigned per draw; each used program one
  compiled vertex/fragment pair. Two identities with equal bytes stay distinct.
- **Programs and pipelines.** A derived program index associates canonical
  program-table indices with translated artifacts. Each used program is compiled
  once. A pipeline is prepared per distinct program, vertex descriptor, colour
  format, blend state, colour mask and depth/stencil format. Depth/stencil
  comparison state is a separate native object stored with the draw; viewport,
  scissor, uniform values, texture payloads, stencil reference and operation
  index are deliberately not part of the key.
- **Per-operation values.** Ordinary translated uniforms are packed into one
  immutable block per draw. Small blocks use encoder-owned copied bytes; larger
  blocks use a prepared immutable buffer. No CPU write is interleaved with
  pending GPU reads.
- **Draws.** Non-indexed and 16/32-bit indexed draws consume the persistent
  vertex/index buffers. Buffer updates are GPU-ordered blits from prepared
  immutable source bytes into the existing destination allocation; alignment
  Metal cannot represent is refused rather than rounded. Instancing,
  `GL_UNSIGNED_BYTE` indices and nonzero base vertices are refused.
- **Attachments.** A target is initialized exactly once, before its first use,
  by upload (`seed`) or native clear load action (`clear`). Ordinary draws use
  `Load`/`Store`, so contents survive target switches. A recorded full clear uses
  a clear load action; a scissored or partially masked colour clear uses one
  minimal full-screen clear shader with the recorded mask and scissor. Recorded
  depth/stencil clears are admitted only for the full writable attachment; a
  depth-only or stencil-only clear preserves the other attachment.
- **Target sampling.** A render-target texture is the target's one native colour
  texture. The translator records the target-backed orientation for a sampler
  bound to that texture and emits `eu4_target_uv` so the coordinate is evaluated
  once. A sampler-typed function parameter carries a propagated bool orientation
  argument instead, so nested calls keep the same provenance; indirect
  provenance is refused. The backend validates the declaration against the actual binding before
  allocation. No sampled copy, re-upload or snapshot is used. A program cannot
  switch one sampler between target-backed and uploaded origins in the currently
  derived ABI.
- **Rendering state.** Blend and colour-mask transitions are per-operation
  pipeline state; culling and front-face winding are dynamic encoder state
  (SPIRV-Cross leaves X/Y winding unchanged, so GL winding maps directly);
  depth/stencil comparison and operations map once, with the stencil reference
  clamped to the 8-bit domain and set dynamically. Comparison and write masks
  are carried by the native depth/stencil face. Depth writes occur only when
  depth testing is enabled, and only 32-bit depth declarations are admitted.
- **Texture formats.** RGBA8/BGRA8, RGBA16F and native BC3 where the device
  supports it; declared mip chains are shifted so the canonical base level is
  native level zero, with sampler LOD clamps derived per operation.

## Exact comparison contract

`tools.compare.compare_observations` is fail-closed. It requires a nonempty
reference schedule and a candidate manifest whose execution status is
`completed`; a failed or absent execution never yields an exact verdict. The
manifest order is the declared `(operation, target)` order, with multiple
targets allowed at one operation and no duplicates. Each compared payload is
admitted through the same evidence path as the rest of the retained inputs and
hashed once; the comparator does not retain every full-frame image while
traversing a schedule.

The result separates `matched_observations` from
`first_observed_divergence`, `first_evidence_gap`, incompatible metadata,
missing, invalid, duplicate and unexpected records. It traverses the whole
schedule instead of stopping at the first mismatch, so a later exact
observation cannot erase an earlier failure and a later incompatible
observation is still reported. A verified prefix exists only when the expected
schedule covers operations contiguously from the declared boundary and every
observation in that range matched exactly; sparse exact observations never
claim that the unobserved operations between them were verified.

## Observation selection

The native adapter takes an optional schedule of `(operation, target)` requests.
After the requested operation completes against the persistent resources, the
adapter reads the target through the same readback path used for the final
result and retains the image with a SHA-256 identity in `observations.json`. The
schedule is data, not a second execution model: the same prepared resources
continue, and a selected readback does not change subsequent rendering. The
trusted observer's state observation is limited to the same operation
selection; a non-selected draw is forwarded without observation. A missing
observation is an incomplete comparison, never an exact one. The Metal adapter
encodes each selected observation as an ordered texture-to-buffer blit on the
one prepared command buffer, then serializes the retained buffers after the
single completion. The prepared-resource lifecycle is unchanged. The trusted
observer validates every native cube face's extent, format and compressed size
before allocating or reading any payload. The selected Metal observation path is
tested against OpenGL on the ordered continuity fixture and is integrated into
the existing `ordered-gl`/`ordered-metal` qualification runners through a
scheduled intermediate comparison against the pinned draw-post images. The
selected Metal observation path is independently qualified in the current G2
receipt: seven intermediate observations are exact in each of the two ordered
Metal executions, and seven in ordered GL (21/21).

## Constant vertex attributes

An active shader input may be supplied by a generic vertex-attribute value
rather than an array. The canonical attribute records `enabled: false`,
`constant_value: [r, g, b, a]` and no buffer. Linkage includes every named
attribute (array or generic), and the draw applies the value with
`glVertexAttrib4f` after the array state is reset. The Metal pipeline refuses a
constant attribute precisely. The trusted observer captures the current generic
value for an active disabled input and serializes the same typed descriptor.

## Cube textures

A cube texture resource declares `target: 0x8513` and six faces per level; the
captured RGBA8 rows are uploaded to each face. The binding, sampler state and
uniform interface use the texture's own target, so one unit can sample a 2D or
cube resource. Target-backed attachment storage remains 2D only. Cube levels are
represented because the retained menu frame samples a skybox; the Metal pipeline
does not execute cube textures.

## RGB8 attachments

The retained terrain prepass writes a `GL_RGB8` colour attachment with a depth
renderbuffer. The OpenGL backend allocates the declared `RGB8` storage, checks
the obtained attachment precision, and reads it back as BGRA8 (alpha 255). The
captured RGB8 payload rows are stored as RGBA8, matching the acquisition
readback encoding. This is a target/output format, not a claim that every RGB8
texture form is represented; Metal still admits RGBA8 targets only.

## Authentic frame development result

The retained 326-event menu frame was normalised and executed on OpenGL as a
development diagnostic. Offscreen textures 431, 432, 443 and 447 are reproduced
exactly; the terrain-prepass texture 433 differs by at most two channel steps and
the final frame differs on 18,603 pixels. The full frame is not admitted or
qualified. [Authentic menu-frame reconstruction](menu_frame_reconstruction.md)
records the boundary, dispositions and remaining gaps.

## Not established

No retained ordered original workload has been admitted, so none of these
invariants is yet shown to suffice for an original frame. The synthetic
`ordered-resource-continuity` workload is independently qualified at
`e29f56b2f3237930818a019afd4c172f9d121ada` through both backends. The ordered GL
receipt verifies native buffer and attachment continuity, all seven intermediate
restore/post observations, the omission control and pinned sampled-content
digests. The ordered Metal receipt verifies the exact final image, two
independent byte-identical executions and seven selected intermediate
observations in each execution. The intermediate observation mechanism is
therefore qualified; the authentic frame remains unqualified.
Framebuffer-to-texture transfers, texture updates, nonzero base vertices,
instancing, multisampled attachments, ordered and clear-initialized Metal
omission, and general depth/stencil precision equivalence have no execution
record here; those operations are refused or their scope is bounded explicitly.

The full authentic frame is not exact, and the final-frame divergence's owner is
unresolved. The trusted observer captures cube faces and cube sampler bindings;
the frame's cube draws were not selected for state observation. The selected
Metal observation path is qualified on the synthetic ordered fixture, not on the
authentic frame.

