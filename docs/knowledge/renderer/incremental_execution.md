# Incremental execution

Established by candidate execution in the reconstructed OpenGL and Metal
backends with synthetic fixtures. This is development acceptance evidence. The
ten mandatory independent-qualification cases are ordered workloads; no
mandatory case exercises the incremental entry points, so incremental execution
is **not independently qualified**. This note is not original-EU4 evidence.

The same typed workload contract and the same per-operation admission serve the
ordered and incremental forms. An incremental context does not carry a future
operation array: it is prepared from a seed, allocations append to live runtime
tables, and each newly supplied operation is admitted against those tables.

## Lifecycle

- `gl_prepare_incremental` and `metal_prepare_incremental` call
  `eu4_workload_admit_seed` before native preparation. The seed declares only
  valid programs, targets and target-owned attachment storage. It declares no
  operations, no initial buffer payloads and no independently owned initial
  sampled textures. A refused seed leaves the output handle null.
- After preparation the caller creates buffers and sampled textures, executes
  typed operations and reads one target. Allocations earn distinct, non-recycled
  indices; a destroyed index stays dead and a recreate of a retired identity is
  refused.
- `eu4_workload_admit_operation` is the per-operation authority against the live
  runtime descriptor tables. Backend capability admission follows it and never
  allocates native resources for a refused operation.
- The execution mode is fixed at preparation. An incremental context refuses
  the ordered entry and an ordered context refuses the incremental entry.
- A failed first-use native program preparation is terminal for the execution,
  matching Metal. A partial native program is never reused by a later
  operation.
- On Metal, sampler capability admission and the required mip depth are
  established before the submission is associated. An unsupported incremental
  clear is refused before association as an ordinary refusal.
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
- **Operations.** Draw, buffer update, buffer destroy, texture update and
  texture destroy, plus the ordinary lifecycle refusals. Incremental clears are
  refused. Same-slot recreation of a live allocation is not exercised by the
  incremental acceptance and is not part of the demonstrated domain; replacement
  uses distinct, newly created indices. A `frame` operation is a no-op on this
  path; incremental presentation and frame semantics remain adapter concerns and
  are not established here.
- The admitted draw domain is the ordered draw domain: single-sample RGBA8/RGB8
  colour targets where the backend admits them, no instancing, no nonzero base
  vertex, and the backend's captured-state requirements. No new capability is
  opened by the incremental form.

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

## Not established

- Incremental execution is development-verified only; it is not part of the
  independent qualification corpus.
- No incremental clear, no multi-level or mipmapped incremental sampled texture,
  no mipmapped target-backed sampling, no incremental frame/presentation
  semantics and no new draw capability.
- The ordered comparison covers the final durable targets, not every intermediate
  operation.
