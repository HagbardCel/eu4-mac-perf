# Incremental execution

[E.1 qualification](../../status-history.md#stage-e1-minimal-engine-seam-and-incremental-qualification)
covers authentic isolated single-draw Metal replay and separate synthetic
resource-lifecycle and engine-seam cases.
[E.2a qualification](../../status-history.md#stage-e2a-incremental-metal-lifecycle-and-clear)
extends the synthetic lifecycle case to dynamic resources and incremental
clears.

The same typed workload contract and the same per-operation admission serve the
ordered and incremental forms. An incremental context does not carry a future
operation array: it is prepared from a seed, allocations append to live runtime
tables, and each newly supplied operation is admitted against those tables.

## Lifecycle

- `gl_prepare_incremental` and `metal_prepare_incremental` call
  `eu4_workload_admit_seed` before native preparation. The seed declares only
  valid programs, targets and target-owned attachment storage. It declares no
  operations, no initial buffer payloads and no independently owned initial
  sampled textures. Metal also accepts an empty seed with no targets or
  programs and an output index of `UINT32_MAX`. Keep the seed alive until
  release. A refused seed leaves the output handle null.
- After preparation the caller creates buffers and sampled textures, executes
  typed operations and reads one target. Allocations earn distinct, non-recycled
  indices; a destroyed index stays dead and a recreate of a retired identity is
  refused.
- `eu4_workload_admit_operation` is the per-operation authority against the live
  runtime descriptor tables. Backend capability admission follows it and never
  allocates native resources for a refused operation.
- The execution mode is fixed at preparation. An incremental context refuses
  the ordered entry and an ordered context refuses the incremental entry.
- Failed first-use native preparation or a failed submission makes the Metal
  incremental execution unusable. Subsequent resource creation and readback
  are refused after terminal failure.
- On Metal, sampler capability admission, required mip depth and clear
  admission precede command association. Incremental command buffers retain
  references to resources used by encoded commands, including retired storage.
  Command eligibility is checked before first-use native preparation. The
  caller owns submission, completion and synchronization.
- Ordinary common and backend preflight refusals are nonterminal and leave an
  otherwise valid context usable. Failures during native preparation may be
  terminal: some unsupported vertex-binding allocation conditions are discovered
  while preparing the draw rather than during preflight, and the execution then
  fails. No recovery machinery is provided for that accepted limitation.

## Admitted incremental domain

- **Buffer creation.** A zero-size payload may have a null pointer; a nonzero
  payload requires backing storage. An index buffer retains a copy of its
  effective index bytes for the shared indexed-range validation; a plain buffer
  carries no effective index bytes and cannot serve an indexed draw.
- **Sampled texture creation.** Two-dimensional, uncompressed, exactly one
  level, base level zero and maximum level zero, with valid level descriptors, a
  fully backed level-zero payload and the tight row stride. Missing level
  descriptors and an undersized payload are invalid input; any other target,
  level count or mip range is unsupported. No mip storage is created.
- **Metal sampling.** Every incremental sampled binding reuses the ordered
  `required_mip_depth` check: the prepared allocation must support the sampler's
  required depth. Mipmapped target-backed sampling remains refused.
- **Metal targets and programs.** Runtime target creation reuses ordered
  attachment allocation and native format limits. A sampleable target exposes
  its own colour attachment at one texture index. Destroying the target retires
  both identities. Seed images are uploaded during creation. Registered
  programs own their source bytes, constant payloads and derived executable
  metadata. Program destruction and relinking are unsupported.
- **Metal clears.** Ordered and incremental clears use the same encoder paths.
  Dynamic targets can begin with undefined colour, depth and stencil. Successfully
  encoding a full effective clear makes that aspect logically defined for
  subsequent admitted operations. CPU observation requires successful GPU
  completion and appropriate synchronization. A returned native texture
  identifies storage and carries no completion guarantee. Disabled depth writes
  and zero-area clears establish no defined contents. Sampling, colour readback,
  presentation, blending and depth/stencil tests require the aspects they use
  to be defined. A masked or partial colour clear requires defined colour.
  Ordinary draws do not establish defined contents for the whole attachment.
  RGB8 uses its effective RGB
  channels for full-clear selection in both execution modes. An RGB-only full
  clear writes the logical channels and opaque backing alpha. An alpha-only
  mask has no effect on RGB8 storage.
- **Operations.** Both backends admit draws and applicable buffer/texture updates
  and destruction. Metal admits canonical clears. Replacements use distinct
  allocated indices. A `frame` operation is a no-op in incremental execution.
- **Single-draw incremental replay admission (`eu4_replay_metal_incremental`).**
  Restricted to the isolated capture contract: preserves the original draw,
  state and resource payloads while projecting `texture.max_level = 0` after
  pre-projection `eu4_gfx_mip_chain` validation. Admits only one non-indexed,
  non-instanced draw to a single seeded single-sample linear `RGBA8` (`0x8058`)
  output target with no depth/stencil and `color_texture < 0`, one buffer, one
  single-level uncompressed 2D `GL_NEAREST` `RGBA8` texture bound at unit 0
  (refusing target-backed aliasing), one enabled non-integer divisor-0 slot-0
  vertex attribute with positive stride, and one ordinary float vector uniform. Non-seeded
  targets, `draw_limit` values outside `{0, UINT32_MAX}` and non-matching
  filters/targets are refused explicitly. See
  [E0a draw ABI](../gfx/e0a-draw-abi.md) for the pure C++20 `_GfxDraw`
  preparation/commit seam.
- The admitted draw domain is the ordered draw domain: single-sample RGBA8/RGB8
  colour targets where the backend admits them, no instancing, no nonzero base
  vertex, and the backend's captured-state requirements.

## Acceptance scope

The common sampled-texture lifecycle acceptance runs the same typed sequence on
both backends: create a sampled texture, render with known pixels, update the
vertex buffer, update the texture, update the index buffer, destroy the
allocations and create replacement identities.

- Every material incremental observation is checked independently against known
  pixels derived from the seed and the exercised colour or geometry.
- The ordered workload is compared with the incremental result only at the two
  final durable targets. Intermediate ordered/incremental equivalence is not
  claimed and was not observed.
- The indexed step first uses index contents that produce no coverage, then
  updates the index buffer so the observed coverage becomes the full quad. The
  changed observation therefore depends on the effective index bytes and
  exercises the incremental buffer-update path.
- Negative controls start from an admitted operation and change the tested
  property. Invalid seeds are exercised through the public preparation
  interfaces, which must refuse them and leave no handle. The texture-unit probe
  changes both the binding unit and the corresponding sampler unit so the
  common validator does not refuse an unbound sampler first; the native-domain
  check and its diagnostic are then the observed refusal.
- The Metal ordered observation requires successful command completion and
  available readback storage before comparison, and shares its test-local
  completion/readback mechanics with the incremental observation.

## Live ownership and submission at `e251536e`

These are source observations about the candidate implementation.

- In the [live Metal shim](../../../renderer/live/eu4_metal_live.mm),
  `kCreatedStateCap` bounds 32 simultaneously tracked headers. Destruction
  releases a slot and rejects foreign and master-owned default headers.
  The [startup ownership record](../gfx/e3-exclusive-live-boundary.md#stage-e3b-implementation-and-open-live-acceptance)
  distinguishes these allocations. Original creation and destruction would
  have to agree on allocation, layout, conversion, consumers and shutdown.
  The [sampler](../gfx/textures/_GfxCreateSampler.md) also has an atomic ID
  and conversion helpers whose initialization under Metal is unproven.
- `capture_init_witness` reads `eu4_live_metal_depth_state`, checks its
  device and records the pointer. This use establishes an initialization
  dependency. It supplies no evidence of a subsequent draw binding.
- In the [backend](../../../renderer/metal/backend.mm), `execute_draw`
  opens and ends an encoder. `execute_clear_op` separates depth/stencil and
  color work. Draw preparation creates sampler and depth-stencil objects
  and searches pipeline entries. The [live adapter](../../../renderer/live/metal_live_adapter.mm)
  also searches resource vectors. Frequency and cost in authentic multi-frame
  rendering are unknown. No speedup follows from these observations alone.

## Not established

- Authentic live `_GfxDraw` interception, general engine layout/shader
  coverage, complete authentic frame replay through the engine seam, and live
  Metal performance gains remain unestablished here.
- OpenGL incremental clear, multi-level or mipmapped incremental sampled
  texture creation, mipmapped target-backed sampling, live frame/presentation
  integration and general multi-draw incremental capture/replay remain outside
  the demonstrated scope.
- The ordered comparison covers the final durable targets, not every intermediate
  operation.
