# Architecture

One canonical owner per responsibility. Nothing else is authorised to implement the same semantics.

## Owners

| Responsibility                       | Owner                |
| ------------------------------------ | -------------------- |
| Reconstructed EU4 function semantics | `renderer/engine/`   |
| Rendering input representation       | `renderer/workload.*`|
| Derived Metal program description    | `renderer/metal/backend.h` |
| Metal pipeline construction and draw encoding | `renderer/metal/backend.mm` |
| Context, submission and readback     | `renderer/adapter_*.mm` |
| Faithful OpenGL execution            | `renderer/gl/`       |
| Metal execution                      | `renderer/metal/`    |
| Offline shader translation           | `tools/shader_translate.py` |
| Evidence and offline execution       | `tools/`             |
| Static reverse engineering           | `tools/research.py`, `tools/ghidra/` |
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

Captured original rendering state belongs to `Eu4Workload`. A derived executable
implementation (Metal sources, entry points and Metal binding indices) belongs
to the typed program description in `renderer/metal/backend.h`; it is not part of the workload and never becomes
immutable evidence. The native adapter parses the derived artifact and hands
the backend typed program data, so the backend never opens it, invokes a
compiler or discovers artifacts. Offline translation is preparation, not a draw
step.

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
several units must use compatible sampler state. Metal likewise uploads each
canonical texture identity once and prepares one sampler state per unit; two
identities with identical bytes remain distinct resources. Metal validates the
reconstructed Sprite's fixed input interface during admission and builds its
vertex descriptor once; it does not maintain a generic vertex-format layer for
a single shader. Ordinary translated uniforms belong to the typed program
description as a derived layout (name, width, stage scope and offset); their
captured values stay in the workload and are packed into one prepared buffer.
`EU4_ATTACHMENT_EXISTING` records initialization intent only until the
resource-lifecycle work provides an identity for an external attachment.

## Observation and acquisition boundary

One implementation observes OpenGL state and resources:
`tools/capture/gl_observation.c`. It constructs the canonical typed workload
from effective GL state immediately before submission, so the workload contract
remains the single authority for rendering semantics; it adds only native
witnesses and transaction-owned retained storage. `tools/capture/gl_serialize.mm`
projects the canonical serialized descriptors and one resource declaration per
payload. Capture retains a seeded workload and an acquisition witness that binds
its digest and the post-draw image. Capture verification reuses the native loader
without opening a graphics context. Qualification compares the same descriptor
structure with pinned inputs, selecting applicable state from those inputs.

The trusted qualification consumer (`validation/gl_observer.mm`) observes the
applicable rendering state before and after submission. These observations can lack attachment initialization. The original-process consumer
(`tools/capture/gl_interpose.mm`) observes complete input state before and
attachment continuity afterwards, forwards exactly once, verifies executable and
loaded-library identity against the prepared request, and writes through the
admitted request directory descriptor with exclusive creation. Python
preparation remains the protected-evidence admission authority; bypassing it is
unsupported. Process-local GL object numbers are transaction-local and are not
compared across independent qualification processes.

The renderer exposes the shared bind-before-submit operation (`gl_bind`) and the
legacy context helper, so the native capture fixture reuses ordinary prepared
resources instead of implementing a second renderer.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Rendering behaviour follows verified engine state, shader semantics and resource state. It never branches on a case identity, caller RVA, scene name, historical milestone or expected image.
- Context creation, presentation, synchronization and observation are adapter responsibilities, not `draw` responsibilities. `renderer/adapter_*.mm` is the single implementation of that orchestration; the trusted qualifier compiles the same files from its own revision and links them with the candidate backend.
- `prepare` uploads resources; `draw` issues rendering with an already-prepared state. Live execution cannot re-upload every buffer per draw.
- Prepared resources belong to the validated workload object that produced them and are the execution handle: draw and readback take the resource object, not a second workload pointer. Callers keep the workload and referenced descriptors immutable until release. Preparation is not yet split into independently reusable attachments, geometry, textures and pipelines; the live-resource work will extract those pieces from the existing functions rather than add a parallel path.
- One OpenGL backend, one Metal backend. No generic backend class, factory or virtual dispatch layer.
- Shared mathematical draw semantics live in `renderer/draw_semantics.h`: index decoding, signed base-vertex addition, accessed-vertex and attribute ranges, topology mapping and colour-write masks. There are no separate capture, GL, Metal and replay variants.
- Shared helpers live with their natural functional owner. There is no `common/`, `core/`, `utils/` or `framework/` layer.
- Ghidra is an external research dependency, not part of the rendering or
  qualification runtime. The persistent project stays outside the repository
  and the evidence root. `tools/research.py` is the one Python query interface
  and `tools/ghidra/QueryProgram.java` the one Ghidra script; no renderer,
  adapter, validator or DSH tool reimplements the query path.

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

## Native agent integration

DSH owns model interaction, goal continuation, session persistence and the
standard tools. `dsh/` owns only the bounded session and the four scientific
tool definitions; those definitions map arguments to the existing Python CLIs
instead of reimplementing them. Scientific operations remain usable without
DSH. The integration is not a second agent runtime, scheduler, campaign
framework or tool dispatcher.

One linked candidate worktree, one approved validator revision, the trusted
integration checkout, the Python interpreter and the evidence root are bound at
launch. The candidate must not overlap the integration checkout, and trusted
locations must not sit inside candidate-writable temporary storage. A
nonblocking lock on the dedicated home and on the candidate's Git worktree
metadata is held for the process lifetime. An absolute deadline is fixed at the
same point and cannot be refreshed by a round, retry, reconnect or tool call.

The only automatic Git mutation is the end-of-round checkpoint. Qualification
consumes the last settled commit; it never creates one. Git owns checkpoints and
recovery; the qualifier owns scientific acceptance, and an agent declaring its
goal complete is not a qualification decision. Qualification is invoked from the
approved clean validator checkout with a fresh trusted output directory; the
candidate's workspace-write confinement never governs that fixed invocation.
Model-supplied filesystem paths are always relative to the bound candidate.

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
