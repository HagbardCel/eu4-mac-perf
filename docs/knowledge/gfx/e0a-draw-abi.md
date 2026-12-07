# First offscreen draw and `_GfxDraw` seam

E.0a used the scientific base `dd523c37da4f7a9049aea0b523bac38d09d79652`
and the roadmap merge `8110e76b33d3a8a87c0155e39cace8d6b367e28d`.
The merge added the plan documents. The analysis used retained original
observations and static disassembly of GOG macOS EU4 1.37.5 (x86-64),
SHA-256 `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`.
Addresses below are RVAs relative to Mach-O image base `0x100000000`.

## Selected original reference

Use the sole draw in `offscreen-isolated-capture`, from
`CEU3GraphicalMap::RenderPostEffects` at call RVA `0xed7ba4` (return RVA
`0xed7ba9`). The original submitted `glDrawArrays(5, 0, 4)` to framebuffer 9,
color attachment 0, texture 447 level 0. The target is 864 × 558, single-sample
RGBA8, with no depth or stencil. The isolated CGL capture established
submission and attachment continuity. The frozen v1 input, seed and authentic
post-draw reference are pinned in the evidence index. The existing independent
report at `e2-final-a8cce65c` records exact x86-64 OpenGL and arm64 Metal draw
replays of this input. The retained Metal replay used ordered execution.
[Evidence and report identities](../../evidence.md#offscreen-isolated-capture-authentic-eu4-betterdisplay)

The captured sampled texture has base/max levels 0/1000 and one
uncompressed level zero. Its minification filter is `GL_NEAREST`. The
shared `eu4_gfx_mip_chain` semantics give required depth zero, and the
admitted shader uses implicit 2D sampling. Thus the original maximum
level does not affect the selected draw. The proposed incremental
adapter preserves the original draw, shader inputs, sampled image and
attachment seed. It projects only the allocation descriptor's maximum
level to zero for the existing incremental admission rule. The retained
descriptor still records 1000. Qualification of this projection would
cover the effective rendering inputs for this draw.
[Projection and refusal conditions](../../plans/stage-e1-minimal-engine-seam-and-incremental-qualification.md#31-narrow-metal-incremental-replay-driver)


A CPU-only probe against scientific baseline `dd523c37` loaded the canonical
projection of retained workload `offscreen-isolated-capture` (manifest SHA-256
`4ca5a49d72b5ad17935e96d06c4eab6465bfdf4a818e844127e209106fbe2b7d`).
`eu4_workload_load` returned `EU4_OK`. On the original 0/1000 descriptor,
`eu4_workload_admit_texture` returned `EU4_UNSUPPORTED`. On the local copy
with only `max_level = 0`, it returned `EU4_OK`. With the captured
`GL_NEAREST` filter, `eu4_gfx_mip_chain` returned `EU4_MIP_CHAIN_OK` and
depth zero for both descriptors. With `GL_NEAREST_MIPMAP_NEAREST` on the
original descriptor it returned `EU4_MIP_CHAIN_LEVEL_MISSING`. The probe
used no GPU or live EU4 execution.

## Vertex layout and effective buffer

The caller obtains the fullscreen vertex buffer at `0xed78c9`, saves it at
`[rbp-0x68]`, and passes its address to `_GfxSetVertexBuffers` at
`0xed7b8b` with count 1, starting slot 0 and both optional arrays null.
The setter disables the current shader's arrays and marks vertex state dirty.
For this call it stores the pointer in slot 0, a zero bound offset and the
buffer header's stride. The fullscreen buffer creation at `0xed7f19`
supplies four vertices of stride 8. Its two binary literals at
`0x1a4e5e0` and `0x1a4e5f0`, in that order, with the third signed short of
each vertex replaced by `3 - value` on the original render-type-2 path, give
all 32 bytes of captured `buffer-0.bin` (SHA-256
`5387f543011e859d9073f0423a34e2bee4243cf177414e7cff6cceb5e37bebde`).
The retained capture supplies one active, enabled position attribute with
the same stride and offset. Together these establish the scoped binding
below. No retained engine-pointer snapshot correlates the object address
with a GL buffer name. [Setter field offsets](buffers/_GfxSetVertexBuffers.md)

| Shader location | Engine VB slot | Element offset | Bound offset | Effective stride | Canonical buffer index |
| --- | --- | --- | --- | --- | --- |
| 0, `in_POSITION` | 0 | 0 | 0 | 8 | 0 (`buffer-0`) |

The helper at `0x15ea970` walks slots 0–3 and a `0x28`-byte attribute-record
array at shader `+0x10` with count at `+0x18`. Its working pointer is
record base `+0xc`. Relative to that pointer it reads location, component
count, GL type, element offset and slot at `+0`, `+4`, `+8`, `+0xc` and
`+0x10`. It reads divisor and normalized at `+0x14` and `+0x15`. It matches
the record's slot, binds the GL name at buffer object `+8`, adds the slot's
bound offset to the element offset and passes the slot's stride to
`glVertexAttribPointerARB`. It then sets the divisor and enables the array.
The selected record's values are inferred by matching this path to the
capture. Raw shader layout bytes and inactive records remain unobserved.

## Draw field provenance

The v1 manifest is projected by `tools.workload_view.view` into one draw
and one program and target record. The native loader admits those records as
`Eu4DrawOperation` in [workload.h](../../../renderer/workload.h). Table indices
are workload-local. The engine fixture supplies explicit input for every
correspondence or effective state that the seam does not reconstruct.

| Field | Selected replay source | Engine seam input or derivation |
| --- | --- | --- |
| `target` | `target-0`, index 0. Original attachment and pre-draw seed from the capture. | Match the target pointer read from master `+0x78` to a fixture-supplied pointer/index pair. The caller supplies the target through `SGfxRenderTargetScope`, which calls `_GfxSetRenderTarget`. The table owns the target descriptor and seed. |
| `program` | `program-0`, index 0, with captured vertex and fragment source digests. | Match the shader pointer at `+0x70` to a fixture-supplied pointer/index pair and linked-interface metadata. A null shader produces no operation. |
| `draw.mode`, `first`, `count` | Observed submission values 5, 0, 4. | Mode is the dword at `+0x08` (the caller's primitive selector 4 maps to 5). Entry `edx` supplies signed first. Positive signed `esi` supplies count, otherwise use the signed dword at `+0x64`. This caller passes both entry arguments as zero. |
| `draw.indexed`, `index_type`, `index_buffer`, `index_offset`, `base_vertex`, `instance_count` | Nonindexed, 0, `EU4_NO_BUFFER`, 0, 0, 1. | Canonical representation of `glDrawArrays`. The draw path has no index operands. |
| `state` | Captured viewport and scissor; blend equations, factors and enable; color mask; depth test, function, mask and range; stencil test, function, reference, masks and ops; cull enable, mode and winding; polygon modes and offset; alpha test, dither, multisample, framebuffer sRGB and logic op. `gl_captured=true`, `cull_effect_unobserved=false`. | Supply complete typed `Eu4State`. The original shader, rasterizer, depth/stencil and blend object internals are outside this seam. |
| `attributes`, `attribute_count` | One enabled, nonconstant `in_POSITION` at location 0, four `GL_SHORT` components, false normalized/integer, divisor 0. The shader consumes two components. `constant_value` is inapplicable. The observer derives the ordinary, per-vertex representation for this noninstanced draw. | Supply typed layout fields (including location, name, components, type and normalized) and the element offset for slot 0. Match the buffer pointer read at `+0x130` to the fixture's index. Read slot stride at `+0x160` and add slot offset at `+0x150` to the element offset, checking representability before storing. Derive the remaining array flags and the count from the admitted layout. |
| `uniforms`, `uniform_count` | One ordinary float record `UNIFORM1[0]`, rows 4, columns 1, 9 elements, 144 bytes from GL uniform readback. | The shader’s six locations establish slot activity. The fixture supplies the linked name, extent and readable CPU storage. Prepare copies the effective bytes from the bound slot on dirty draws and from committed retained bytes on clean draws. |
| `samplers`, `sampler_count` | One linked sampler, `tex0` → unit 0, from the GL program's active sampler value. | Fixture supplies the typed shader-to-unit mapping. The original setter path initializes `tex%d` sampler uniforms to their matching unit. |
| `texture_bindings`, `texture_binding_count` | One binding on unit 0 for canonical texture 0. Captured texture is a 1728 × 1117 RGBA8 level 0 image. Effective sampler uses nearest min/mag, clamp-to-edge S/T and captured wrap R, LOD, compare and anisotropy fields. | Fixture supplies the typed unit-to-resource binding and full applicable sampler descriptor. Texture image and mip bounds belong to the texture table. The texture and sampler objects and their original lifetimes remain outside this seam. |

The GL capture observes downstream GL state. Engine fixture identity pairs,
layout metadata, linked interface, CPU buffer extents and effective state
are explicit fixture inputs even when values agree with the original capture.

## Constant data and retention

| Representation | Producer and consumer |
| --- | --- |
| Engine constant-buffer slot | The [setter contract](../functions/_GfxSetConstantBuffer/contract.md) stores a count at `+0xc8+16*s`, a CPU header pointer at `+0xd0+16*s` and sets `+0x128`. The draw reads the count as **vec4 elements** in `glUniform4fvARB`; the CPU header at `+0` instead counts dwords. The payload pointer is at header `+8`. |
| `Eu4DrawOperation.uniforms` | Effective ordinary GL uniform values per draw. The Metal backend validates them against the derived program layout and packs them in `pack_uniforms` during `prepare_draw`. The selected translated artifact uses vertex-stage `UNIFORM1` at derived binding 30, offset 0, length 9. |
| `Eu4Program.constants` | Program-level constant-block payload. The sprite workload supplies binding 1, 112 captured bytes, 96 consumed bytes and unspecified original stage scope. Metal's sprite program preparation copies the consumed extent once and the draw binds that buffer to both stages. Ordinary draw uniform changes do not change this payload. The offscreen workload has no `Eu4Program.constants` entries. |

The selected caller creates its 144-byte buffer at `0xed78e4` when needed,
then updates it and binds slot 1 with selector `-1` at `0xed7a27` and
`0xed7a4c`. Creation stores 36 dwords in the header; the setter computes
`(36 + 3) >> 2 = 9` for the upload. The draw tests `+0x128` at
`0x15ea7b9`, checks that both shader handles (`+4` and `+8`) are nonzero,
then visits six slot locations from shader `+0x1c`. A negative location or
null CPU header skips that slot. `SetUniformLocations` at `0x15ed9fc` populates
these entries from the six strings `UNIFORM0` through `UNIFORM5` in order
(pointer table RVA `0x1d8dab0`). Thus slot 1 feeds the captured
`UNIFORM1[0]`. The capture retains the GL result, with no separate
observation of CPU source bytes or the upload call.

The clean branch bypasses every uniform upload. `_GfxUpdateConstantBuffer`
only copies bytes into CPU storage and leaves the master flag alone. A
successful `glUniform4fvARB` load makes the linked GL program own those values
until another upload or relink. For repeated draws with the same linked
program and no intervening uniform writer, a CPU-only mutation with
`+0x128=0` therefore leaves the effective uniform unchanged. This follows
from the pinned instructions and the GL contract. The retained capture
observes a single draw. [OpenGL 2.0 §2.15, Uniform Variables](https://registry.khronos.org/OpenGL/specs/gl/glspec20.pdf#page=93)

## Reproducing the static evidence

Use the executable with the SHA-256 above. To inspect any instruction range
below, run `xcrun llvm-objdump -d --start-address=<start-VA> --stop-address=<end-VA> "$EU4_BINARY"`
with `0x100000000` added to each RVA and the stop address placed after
the last instruction. The retained static dossiers reference
`gfx-batch-00043.zip` and `gfx-batch-00044.zip` under the
[frozen renderer snapshot](README.md#provenance).

| Finding | Static evidence in the pinned binary |
| --- | --- |
| Caller inputs | `0xed78c6–0xed78ce` obtains and saves the fullscreen buffer. `0xed7b77–0xed7b8b` binds it with one buffer starting at slot 0 and null offset/stride arrays. `0xed7b93–0xed7b98` supplies primitive selector 4. `0xed7ba0–0xed7ba4` zeros `esi` and `edx` before calling `_GfxDraw`. `0x15ea79d–0x15ea7aa` saves first and applies the count fallback, and `0x15ea928–0x15ea944` sets up and jumps to the draw stub. |
| Fullscreen payload | `0xed7eb8–0xed7f19` loads the literals, conditionally changes the third short of each vertex and supplies count 4 and stride 8 to the constructor. `0x15ea464` returns render type 2, selecting the transformation at `0xed7edd–0xed7ef4`. `0x15ebce1–0x15ebce5` stores count at buffer header `+4` and stride at `+0`. |
| Attribute binding | `0x15ec0b5–0x15ec103` includes the bound offset and stride stores and sets the dirty byte. `0x15ea8f7–0x15ea91f` skips the helper when clean. In the helper, `0x15ea997–0x15eaa62` maps slot, layout and buffer fields into the GL calls, including the `0x28`-byte record step. |
| CPU constant-buffer lifecycle | `0xed78d2–0xed78e9` creates the 144-byte buffer if absent. `0xed7a18–0xed7a4c` updates it and binds slot 1 with selector `-1`. The update body at `0x15ec3b5–0x15ec3dc` is catalogued in [the batch 44 dossier](shaders/_GfxUpdateConstantBuffer.md). The body reads the length from header `+0` for `-1`, loads the destination from header `+8`, multiplies the dword count by four and tail-jumps to `memcpy` at `0x15ec3d7`. That path does not dereference the master handle in `rdi` before replacing it with the destination pointer. |
| Ordinary uniform interface | `0x15eda1e–0x15eda4d` queries locations using six pointers at `0x1d8dab0` and writes the results at shader `+0x1c`. The first pointer targets the `UNIFORM0` string at `0x1bb6ec6`, followed by `UNIFORM1` through `UNIFORM5`. `0x15ea7b9–0x15ea7d6` tests the dirty byte and dwords at shader `+4` and `+8`. `0x15ea7e5–0x15ea819` consumes those locations and six slot records through `___glewUniform4fvARB`, then clears the dirty byte. |

For the pinned image, `otool -l "$EU4_BINARY"` shows the literals in
`__TEXT` with file offset 0 at VA `0x100000000`. Read 32 bytes starting at
file offset `0x1a4e5e0` and interpret them as 16 little-endian signed shorts.
Replace elements 2, 6, 10 and 14 (zero-based) with `3 - value` and encode
in the same order. The expected hex is
`ffff0100000000000100010001000000ffffffff020000000100ffff03000000`.
Compare those bytes to
`$EU4_EVIDENCE_ROOT/workloads/offscreen-isolated-capture/input/blobs/buffer-0.bin`.

The instruction-level claims are static-verified. The GL payloads are runtime
observations, and the slot-to-attribute assignment is static and runtime
correlation. Original object pointer identities remain unknown. Repeated-draw
uniform retention follows from the static clean path and the GL contract.
The selected original capture supplies one draw. The E.1 fixture supplies
its own object bytes, identities and state.

## E.1 host interface and acceptance

The authentic case replays the admitted draw unchanged through incremental
Metal using the [E.1 replay procedure](../../plans/stage-e1-minimal-engine-seam-and-incremental-qualification.md#31-narrow-metal-incremental-replay-driver).
The engine case uses an explicit synthetic fixture. These pure-C++ interfaces
are proposed for E.1:

```cpp
Eu4Status gfx_draw_prepare(
    const void *const *handle, int32_t count_arg, int32_t first_arg,
    const GfxDrawInputs *inputs, const GfxRetainedUniforms *retained,
    GfxDrawScratch *scratch, GfxDrawPrepared *out, char *reason,
    size_t reason_size) noexcept;

void gfx_draw_commit_state(
    void *const *handle, GfxRetainedUniforms *retained,
    const GfxDrawPrepared *prepared) noexcept;
```

| Type | Contents and owner |
| --- | --- |
| `GfxDrawInputs` | Read-only caller-owned view of the complete master and readable shader range, explicit shader/program, target/index and slot-0 buffer/index pairs, the canonical `Eu4Program` descriptor for that program index, typed slot-0 attribute layout and element offset, full `Eu4State`, optional sampler and texture binding (zero or one of each), and slot-1 linked metadata (location and float vec4 extent, with canonical `UNIFORM1[0]` derived internally by `gfx_draw`) with expected CB header and CPU payload views. |
| `GfxRetainedUniforms` | Caller-owned, initially empty. Holds initialized state, the fixture shader pointer and program index, effective byte extent and owned bytes up to 144. An initialized record with another identity or incompatible extent is refused with `EU4_UNSUPPORTED` on either path. |
| `GfxDrawScratch` | Caller-owned writable storage for one attribute, one ordinary uniform, one sampler, one texture binding and 144 bytes of uniform storage with a used extent. |
| `GfxDrawPrepared` | Caller-owned operation-presence bit, the typed operation borrowing scratch, and the pending clears for `+0x128` and `+0x170`. A dirty upload also carries the program identity and effective extent for committing the scratch snapshot. |

**Storage and admission.** The caller owns live, readable and writable
storage as required by the argument types and views. The seam checks null
arguments, identity and declared extents. It performs no process-memory
probe. In order, prepare:

1. Reset any supplied output to no operation and scratch to zero used
   bytes. Return `EU4_INVALID_INPUT` for null `out`, `scratch`,
   `handle` or `inputs`. Diagnostic storage is optional.
2. Require nonnull `*handle`, identical to the base of the declared master
   view, with at least `0x171` readable bytes. A null, short or contradictory
   view is `EU4_INVALID_INPUT`. Commit uses the same master with writable
   bytes at the eligible dirty offsets.
3. Read the shader pointer. A null shader returns `EU4_OK` without pending
   writes and without inspecting retained storage or shader-specific
   metadata. For a nonnull shader, require `retained` or return
   `EU4_INVALID_INPUT`, then validate the applicable fixture bindings.

Every failed prepare leaves no usable operation and preserves the master
and retained state. Place a live
[setter `Context`](../../../renderer/engine/gfx_set_constant_buffer.hpp)
first in a standard-layout fixture object with tail storage. Assert its
offset is zero and the enclosing extent covers the draw fields. Give the
setter a handle to the actual `Context` subobject and give the seam a handle
to the enclosing object's byte representation. This preserves the setter’s
object lifetime and confines its accesses to its `0x130`-byte subobject.
Use its existing CB slot offsets, stride and setter arithmetic.

For a nonnull shader, match the observed pointer to the supplied shader
view before reading through byte `+0x33`. Shader dwords `+4` and `+8` must
be nonzero. Read all six signed locations at `+0x1c`. Slot 1 must be the
sole nonnegative location and must match the typed linked-interface
location. The typed program descriptor must have zero constant blocks.
The engine compares vertex and target pointers with fixture identity pairs
and treats those two objects as opaque. It obtains native-resource validity
from canonical admission and engine identity consistency from its fixture
bindings.

For a dirty uniform upload, require the slot's nonnull pointer to match a
readable `0x10`-byte CB header. Match the payload pointer at header `+8`
to the supplied readable payload view. The header's dword count and view
must cover the request and the slot upload count must equal the linked
extent of 1–9 vec4s. Check counts and extents before copying. A clean uniform
draw reads only an initialized matching retained value and copies it into
scratch. It leaves mutable CPU payload storage unread. Missing clean
retention, extra active slots, partial uploads, program constant blocks,
layouts outside the scoped domain and over-capacity inputs return
`EU4_UNSUPPORTED`. Malformed views, contradictory fixture pointer
bindings and negative effective first/count return `EU4_INVALID_INPUT`.

**Operation construction.** The original null-shader log-once effect is
outside the seam. The selected caller does not read the return register.
For a draw, populate `kind = EU4_OP_DRAW` and initialize unused
fields deterministically, using the canonical nonindexed values in the
[field table](#draw-field-provenance) and null/zero pairs for absent arrays.
Check bound byte offset, effective stride and the sum of bound and element
offset in a wider type before storing signed `int32_t` stride and offset.
Use positive explicit count or the signed master fallback for nonpositive
arguments. A zero effective count follows the fallback rule and canonical
admission rejects the resulting zero-count operation with
`EU4_INVALID_INPUT`. Every prepared uniform byte view points inside scratch. The caller keeps scratch and
input storage live through admission and encoding.

**Clean vertex state.** The original helper runs only with `+0x170` set.
The fixture binds the slot-0 buffer, writes its offset and stride, and sets
the byte to 1 before the first draw. For the one linked program, keep the
layout, slot binding, offset and stride stable across clean vertex draws.
The seam can then construct the same effective binding each time from the
master and fixture. Bypassing the dirty-state protocol to change this
configuration is outside E.1. Updating the contents of the same bound
buffer through the backend lifecycle leaves its attribute binding intact.

**Encoding, commit and completion.** Prepare leaves master and retained
state untouched. On `EU4_OK` from `metal_incremental_execute`, admission
and encoding have succeeded. The caller consumes the prepared draw once
by calling commit before scratch reuse, while the master pointer and
relevant inputs remain stable. Commit validates the pending snapshot extent
and master pointer before mutating `retained` or clearing eligible dirty bytes
(invalid snapshots leave both untouched). A no-op, refusal or omitted draw has
no commit. The adapter or trusted host then submits and checks asynchronous
completion. A completion error invalidates execution and its qualification
result. Discard that execution state and any outputs. The seam provides no
rollback or resumption of that state.

### Four-region engine control

The [E.1 engine qualification case](../../plans/stage-e1-minimal-engine-seam-and-incremental-qualification.md#43-typed-qualification-fixtures)
uses four separate regions and direct trusted host assertions. Draw red A
with dirty CB and vertex flags, mutate the CPU bytes to green B with the
CB flag clean and draw A again, rebind B through the existing setter and
draw B, then draw B with the flag clean. Vary only the fixture viewport for
each region. Reuse scratch between draws and overwrite its uniform bytes
after commit to check that retained bytes and a later clean draw survive.
The trusted host checks both dirty bytes before and after each prepare
and commit. Prepare preserves them. Initial successful commit clears both.
CPU-only mutation leaves the CB byte clear, and rebinding B through the
setter sets it. Failed admission leaves it set and retains A. Successful
B commit clears the CB byte, and both clean draws leave both bytes clear.
Only successful candidate commits clear either byte between draws.

Use nine vec4s for A and B. Give the first eight vectors distinct
finite fixture values in each array and use the ninth for red or green
output. Inspect the prepared pointer, extent and all 144 bytes on the
dirty and clean paths, and all 144 committed bytes after commit and
scratch reuse. Verify that changing CPU bytes after dirty preparation
leaves the prepared bytes intact before encoding. Restore the desired
CPU value at each sequence boundary.

Use nonzero distinct bound offset 16, element offset 4 and stride 32 on
the fixture's single position attribute. Make the backing buffer large
enough for all four vertices at offset 20 and stride 32, and assert the
prepared offset, stride and buffer index. The first draw uses count
argument zero with master count four. In a separate host-side preparation
assert that positive explicit count three overrides four. Inspect the
null-shader result and check that master and retained bytes are unchanged.
Check that the rendering fixture emits null/zero sampler and texture
arrays. A host-only preparation assertion can supply one consistent
synthetic linked sampler and texture binding for unit 0 and check both
records, counts and resource index. Do not encode it with the no-sampler
artifact.

After A is committed and B is rebound with the dirty byte set, prepare
the pending B and substitute an out-of-range program index in a copy
of its operation. Require `EU4_INVALID_INPUT` from
`metal_incremental_execute` before encoding and skip commit. Compare
master and retained snapshots, submit the first command buffer and read
back `after-refusal.bgra` (expecting opaque black in the lower half) before
encoding Regions 3 and 4 on a second command buffer (`submissions = 2`,
`encoded_draws = 4`) so any unintended GPU side effect cannot be masked by
Region 3. Prepare B again
with the correct index for the third region. A ten-vec4 fixture input must
return `EU4_UNSUPPORTED` before writing outside scratch. Check adjacent
canaries and that the returned result carries no operation. These assertions, `after-refusal.bgra` and the exact `result.bgra` A/A/B/B image
are required by the same case.

Implemented and independently qualified (`14/14` mandatory cases `exact`,
aggregate `pass`) at candidate and approved validator revision `0032129b`
(receipt `$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`,
SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`)
under the operator-approved Stage E.1 budget exception (`docs/budget.md`).
Authentic live `_GfxDraw` interception, authentic engine-object lifetime
management, general shader/layout support, and complete frame execution remain
open for later stages.
