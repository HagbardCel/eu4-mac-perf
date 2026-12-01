# Architecture

One canonical owner per responsibility. Nothing else is authorised to implement the same semantics.

## Owners

| Responsibility                       | Owner                |
| ------------------------------------ | -------------------- |
| Reconstructed EU4 function semantics | `renderer/engine/`   |
| Rendering input representation       | `renderer/workload.*`|
| Derived Metal program description    | `renderer/metal/program.h` |
| Metal pipeline construction and draw encoding | `renderer/metal/backend.mm` |
| Context, submission and readback     | `renderer/adapter_*.mm` |
| Faithful OpenGL execution            | `renderer/gl/`       |
| Metal execution                      | `renderer/metal/`    |
| Offline shader translation           | `tools/shader_translate.py` |
| Evidence and offline execution       | `tools/`             |
| Independent qualification            | `validation/`        |

## Layers

1. **Serialized workload** — portable input artifacts (`workload.json` plus blobs). An interchange format only.
2. **Typed native workload** — in-memory descriptors and byte views (`renderer/workload.h`), shared by both backends.
3. **Backend resources** — GL objects or Metal textures, buffers and pipelines, owned by the backend that created them.

The serialized layer never becomes the renderer's execution interface. A future live adapter constructs typed state and supplies backend-owned resources directly; it does not serialize engine state to disk and does not reconstruct a fake process.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Captured original rendering state belongs to `Eu4Workload`. A derived executable
  implementation (Metal sources, entry points and Metal binding indices) belongs
  to `renderer/metal/program.h`. The two are distinct: translated MSL is
  candidate-produced data and never becomes part of the workload or immutable
  evidence. The native adapter parses the derived artifact and hands the backend
  typed program data; the backend never opens it, invokes a compiler or discovers
  artifacts.
- Offline translation is preparation, not a draw step. It rewrites only the
  documented legacy GLSL constructs, delegates compilation to glslang and
  SPIRV-Cross, and refuses anything outside the bounded subset instead of
  substituting a different program.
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
