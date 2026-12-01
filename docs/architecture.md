# Architecture

One canonical owner per responsibility. Nothing else is authorised to implement the same semantics.

## Owners

| Responsibility                       | Owner                |
| ------------------------------------ | -------------------- |
| Reconstructed EU4 function semantics | `renderer/engine/`   |
| Rendering input representation       | `renderer/workload.*`|
| Context, submission and readback     | `renderer/adapter_*.mm` |
| Faithful OpenGL execution            | `renderer/gl/`       |
| Metal execution                      | `renderer/metal/`    |
| Native GL state and resource observation | `tools/capture/gl_observation.c` |
| Original-process GL interception     | `tools/capture/gl_interpose.mm` |
| Observation serialisation            | `tools/capture/gl_serialize.mm` |
| Capture preparation and verification | `tools/capture.py`   |
| Evidence and offline execution       | `tools/`             |
| Independent qualification            | `validation/`        |

## Layers

1. **Serialized workload** — portable input artifacts (`workload.json` plus blobs). An interchange format only.
2. **Typed native workload** — in-memory descriptors and byte views (`renderer/workload.h`), shared by both backends.
3. **Backend resources** — GL objects or Metal textures, buffers and pipelines, owned by the backend that created them.

The serialized layer never becomes the renderer's execution interface. A future live adapter constructs typed state and supplies backend-owned resources directly; it does not serialize engine state to disk and does not reconstruct a fake process.

## Representation, validity and capability

Three questions have three owners:

| Question | Owner |
| --- | --- |
| What can the contract represent? | `renderer/workload.h`, and the deserialization rules in `renderer/workload.mm` |
| Is the represented operation structurally and semantically valid? | `eu4_workload_validate()` in `renderer/workload.mm` |
| Can this backend execute it faithfully? | `check_supported_workload()` in each backend |

The common validator does not encode current backend limitations. A valid
indexed draw therefore reaches the backend, which refuses it with
`EU4_UNSUPPORTED` until its submission path exists. A malformed or contradictory
one is `EU4_INVALID_INPUT` before any backend sees it. Backend admission runs
before allocating GPU resources.

Buffer identity is explicit: attributes and the draw reference workload-local
buffer-table indices, not embedded byte views. One declared resource is uploaded
once even when several attributes consume it at different offsets and strides;
two declared identities stay distinct even when their payloads match.

Texture images, texture bindings and sampler state are separate descriptors;
`Eu4SamplerBinding` only associates a shader-visible sampler name with a bound
unit. OpenGL allocates one texture object per canonical texture resource and
binds it per unit, mirroring the buffer identity rule; a resource bound to
several units must use compatible sampler state. Metal validates the
reconstructed Sprite's fixed input interface during admission and builds its
vertex descriptor once; it does not maintain a generic vertex-format layer for
a single shader. `EU4_ATTACHMENT_EXISTING`
records initialization intent only until the resource-lifecycle work provides an
identity for an external attachment.

## Observation and acquisition boundary

There is one implementation of OpenGL state and resource observation:
`tools/capture/gl_observation.c`. It constructs the canonical typed workload
from the effective GL state immediately before a submission, so the workload
contract remains the single authority for what the state means and whether it
is representable. The observation adds only what the contract cannot carry:
process-local GL object identities, context identity, before/after attachment
continuity and transaction-owned retained storage. It never terminates the
observed process.

Two consumers share it:

- `validation/gl_observer.mm` is the trusted qualification consumer. It owns
  restore/post phases, transition numbering, draw omission and the process
  failure contract, observing the complete input state before and after.
- `tools/capture/gl_interpose.mm` is the original-process consumer. It owns one
  prepared request, bounded selection, a process-wide one-shot claim,
  exactly-once forwarding, the acquisition report and exclusive artifact
  writing. It records the complete input state before submission and only
  attachment continuity afterwards, because reacquiring unchanged inputs would
  add readbacks without establishing anything new. It never omits a draw.

`tools/capture/gl_serialize.mm` projects the one canonical observation into the
retained record; qualification consumes the established row fields and capture
also consumes the canonical raster state, target precision, resource extents,
texture resources, bindings and the continuity witness. Process-local GL object
numbers are included only for capture and are never compared across separate
qualification processes. The acquisition places one retained texture resource
per native texture object, one binding per used unit and one sampler name per
binding, so aliases survive acquisition.

The operator prepares the request and fresh output directory
(`tools/capture.py`), which retains the executable and library digests, the
bounded selection and the expected attachment properties. The injected library
receives only the request path. It verifies its own executable and loaded
library against that request, binds its report to the request digest, and
writes only through the admitted directory descriptor with exclusive creation
and no symlink following. Python admission remains the canonical protected-
evidence policy; bypassing the preparation interface is unsupported.

A raw capture directory is an acquisition artifact, not admitted evidence and
not a rendering input. Rendering never consumes it; workloads remain the only
maintained input representation.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Rendering behaviour follows verified engine state, shader semantics and resource state. It never branches on a case identity, caller RVA, scene name, historical milestone or expected image.
- Context creation, presentation, synchronization and observation are adapter responsibilities, not `draw` responsibilities. `renderer/adapter_*.mm` is the single implementation of that orchestration; the trusted qualifier compiles the same files from its own revision and links them with the candidate backend.
- `prepare` uploads resources; `draw` issues rendering with an already-prepared state. Live execution cannot re-upload every buffer per draw.
- Prepared resources belong to the validated workload object that produced them and are the execution handle: draw and readback take the resource object, not a second workload pointer. Callers keep the workload and referenced descriptors immutable until release. Preparation is not yet split into independently reusable attachments, geometry, textures and pipelines; the live-resource work will extract those pieces from the existing functions rather than add a parallel path.
- One OpenGL backend, one Metal backend. No generic backend class, factory or virtual dispatch layer.
- Shared mathematical draw semantics live in `renderer/draw_semantics.h`: index decoding, signed base-vertex addition, accessed-vertex and attribute ranges, topology mapping and colour-write masks. There are no separate capture, GL, Metal and replay variants.
- Shared helpers live with their natural functional owner. There is no `common/`, `core/`, `utils/` or `framework/` layer.

## Capability contract

The permanent objectives are: static and dynamic reverse engineering of the
original executable, faithful reconstruction of the renderer's state and
submission semantics, independent OpenGL qualification, a native Metal
migration of the qualified behaviour, multi-operation and multi-frame replay
with localisation of the earliest divergence, capture that produces new
authentic evidence, and measured performance optimization that preserves the
qualified behaviour.

The current implementation covers a strict subset of that contract, recorded in
[docs/status.md](status.md). A capability is only claimed when it is implemented
and independently qualified; everything else is listed as unimplemented rather
than approximated. New functionality is introduced because a demonstrated
requirement needs it, not because the contract lists it.

## Qualification

`validation/` is owned by the trusted qualifier. Qualification materialises only
the candidate sources it lists, compiles them with its own invocation, and uses
its own copy of the workload contract and loader (`renderer/workload.h`,
`renderer/workload.mm`), the adapters, the observer and the comparison code. The
candidate's build files, replay adapter, tests and comparison are never part of a
qualification build. A change to the trusted workload contract requires a
reviewed validator revision and requalification exactly like a candidate
rendering change.

## Evidence tiers

Static analysis, emulated original execution, authentic original EU4 execution, synthetic fixtures and candidate execution remain distinguishable in every conclusion. Qualification decisions belong to `validation/`, never to the code under test.
