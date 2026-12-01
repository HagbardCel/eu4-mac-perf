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
| Original-process GL interception     | `tools/capture/gl_interpose.c` |
| Capture preparation and verification | `tools/capture.py`   |
| Evidence and offline execution       | `tools/`             |
| Independent qualification            | `validation/`        |

## Layers

1. **Serialized workload** — portable input artifacts (`workload.json` plus blobs). An interchange format only.
2. **Typed native workload** — in-memory descriptors and byte views (`renderer/workload.h`), shared by both backends.
3. **Backend resources** — GL objects or Metal textures, buffers and pipelines, owned by the backend that created them.

The serialized layer never becomes the renderer's execution interface. A future live adapter constructs typed state and supplies backend-owned resources directly; it does not serialize engine state to disk and does not reconstruct a fake process.

## Observation and acquisition boundary

There is one implementation of OpenGL state and resource observation:
`tools/capture/gl_observation.c`. It reads the effective state immediately before
a submission, retains the bytes the observed resources contain, reads the colour
attachment, and serialises one record shape. It knows nothing about
qualification cases, draw omission, expected images, evidence publication or
which process it observes, and it never terminates the observed process.

It has two consumers with separate responsibilities:

- `validation/gl_observer.c` is the trusted qualification consumer. It owns
  restore/post phase naming, transition numbering, draw omission and the
  process exit contract. It compiles from the validator checkout whenever
  independent qualification runs.
- `tools/capture/gl_interpose.c` is the original-process consumer. It owns
  Darwin interposition of one `glDrawArrays` import, bounded selection of one
  draw, a process-wide one-shot claim, exactly-once forwarding and the
  acquisition report. It never omits a draw.

`tools/capture.py` owns operator-side preparation and verification: bounded
request validation, target and library identity, fresh output admission, and
validation of a completed acquisition directory. It does not launch an
application.

A raw capture directory is an acquisition artifact, not admitted evidence and
not a rendering input. Rendering never consumes it; workloads remain the only
maintained input representation. Because observation itself consumes GL errors
through `glGetError()`, observation is not transparent to the observed process:
a pre-existing error fails the observation, and the limitation is disclosed
rather than hidden. Unselected submissions are forwarded without any diagnostic
GL query.

Context-dependent queries are gated on actual capabilities. No sampler-object
binding is queried, because the recorded legacy profile has no sampler objects;
the attribute divisor is read only when `GL_ARB_instanced_arrays` is advertised.
A successful query on a modern profile is never treated as evidence that the
original legacy profile supports the same operation.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Rendering behaviour follows verified engine state, shader semantics and resource state. It never branches on a case identity, caller RVA, scene name, historical milestone or expected image.
- Context creation, presentation, synchronization and observation are adapter responsibilities, not `draw` responsibilities. `renderer/adapter_*.mm` is the single implementation of that orchestration; the trusted qualifier compiles the same files from its own revision and links them with the candidate backend.
- `prepare` uploads resources; `draw` issues rendering with an already-prepared state. Live execution cannot re-upload every buffer per draw.
- One OpenGL backend, one Metal backend. No generic backend class, factory or virtual dispatch layer.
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
its own copy of the workload loader and the comparison code. The candidate's
build files, replay adapter, tests and comparison are never part of a
qualification build.

## Evidence tiers

Static analysis, emulated original execution, authentic original EU4 execution, synthetic fixtures and candidate execution remain distinguishable in every conclusion. Qualification decisions belong to `validation/`, never to the code under test.
