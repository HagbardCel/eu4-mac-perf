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
| `uniforms`, `uniform_count` | One ordinary float record `UNIFORM1[0]`, rows 4, columns 1, 9 elements, 144 bytes from GL uniform readback. | Fixture supplies the linked interface (slot 1, active name and extent) and readable CPU storage. Prepare copies the effective bytes from the bound slot on dirty draws and from committed retained bytes on clean draws. |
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

## E.1 host interface and acceptance

E.1 can use the selected capture for incremental replay and a separate
synthetic fixture for the engine seam. The replay starts from the verified
typed resource seed and submits the captured operation unchanged through
incremental Metal. The engine seam is pure C++ and owns the only translation
from master state and typed input into that same operation type.

- `gfx_draw_prepare(handle, count_arg, first_arg, inputs, retained, scratch,
  out, reason, reason_size) -> Eu4Status` takes the pointer-to-master handle,
  signed 32-bit arguments, immutable `GfxDrawInputs` and retained state, and
  caller-owned writable `GfxDrawScratch` and `GfxDrawPrepared`. Preparation
  reads the shader, target, slot-0 vertex binding and the slot-1 CB record
  described above. Inputs carry pointer/index pairs, typed slot-0 layout,
  full `Eu4State`, optional sampler/texture bindings (zero or one of each),
  and the linked uniform name, shape and a readable CPU payload view. The
  host owns the readable master (at least `0x171` bytes) and fixture
  storage through preparation and keeps pointer identities and bound state
  stable through commit. The derived operation borrows scratch through
  admission and encoding.
- Admit one enabled, noninstanced slot-0 attribute and one active ordinary
  float vec4 uniform record sourced from slot 1 (1–9 vec4s). Require a
  complete upload matching the declared extent, both shader stage handles,
  a matching slot header/payload and enough readable bytes. Refuse active
  extra slots, partial uploads, program constant blocks, unsupported
  layouts, and uninitialized clean draws with `EU4_UNSUPPORTED`. Invalid
  inputs, contradictory identity bindings and negative draw arguments after
  applying the count fallback return `EU4_INVALID_INPUT`. A live link
  lifecycle, other
  shader identities within one fixture session, and partial slot retention
  are outside this scope. The one fixture-linked program owns the retained
  value, keyed by its shader identity and canonical program index. Initialize
  retention as empty and require a first successful dirty draw.
- Scratch needs one attribute, one uniform, one sampler, one texture binding
  and 144 uniform bytes. Every uniform payload view points inside scratch on
  both dirty and clean paths. Initialize the output as no operation, reset
  the scratch extent on entry, and bounds-check counts, extents and signed
  arithmetic before writes. Null output is invalid. A valid handle with
  null shader returns `EU4_OK` with no operation and no pending state changes.
  The original's log-once side effect and return-register behavior are
  outside the host seam. The selected caller does not read the return register.
- `gfx_draw_commit_state(handle, retained, prepared)` consumes the prepared
  result only after successful admission and backend execution
  (`EU4_OK`). The result carries the eligible dirty-byte clears and the
  pending uniform snapshot in scratch. Commit copies dirty uniform bytes
  into owned retention before scratch can be reused. It clears only observed
  dirty flags at `+0x128` and `+0x170` and performs no writes for a no-op.
  Errors and omitted submissions do not invoke commit. The original clears
  these flags before its tail submission. This is a host prepare/commit
  contract, with asynchronous command completion verified separately.

The replay cases on x86-64 and arm64 compare exact final pixels to the pinned
original image and compare seed restoration separately. Targeted omission
must execute zero draws and leave the seed image, differing from the original
post-draw reference. The separate x86-64 lifecycle case retains its typed
create/update/destroy sequence and pinned intermediate/final observations.
The x86-64 engine case uses an independently pinned four-region synthetic
reference: dirty A, clean after changing the CPU bytes to B, dirty after
rebinding B, and clean B. In particular, the second region must still show A
and the last two must show B. The second draw folds the mutable-source
retention control into the four-region sequence. Test null shader, failed
admission with an unchanged master and retained snapshot, and scratch
overflow refusal. Report which inputs the engine fixture supplied.
[Stage E.1 qualification plan](../../plans/stage-e1-minimal-engine-seam-and-incremental-qualification.md)

The E.1 scope is ready for its separate operator and validator-closure review.
The authentic case qualifies replay of one observed transaction through the
planned incremental path. The synthetic case exercises reconstruction,
state commit and retention. Authentic engine-entry state and program lifetime
coverage would require observations beyond this capture.
