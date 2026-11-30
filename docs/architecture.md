# Architecture

One canonical owner per responsibility. Nothing else is authorised to implement the same semantics.

## Owners

| Responsibility                       | Owner                |
| ------------------------------------ | -------------------- |
| Reconstructed EU4 function semantics | `renderer/engine/`   |
| Rendering input representation       | `renderer/workload.*`|
| Faithful OpenGL execution            | `renderer/gl/`       |
| Metal execution                      | `renderer/metal/`    |
| Evidence and offline execution       | `tools/`             |
| Independent qualification            | `validation/`        |

## Layers

1. **Serialized workload** — portable input artifacts (`workload.json` plus blobs). An interchange format only.
2. **Typed native workload** — in-memory descriptors and byte views (`renderer/workload.h`), shared by both backends.
3. **Backend resources** — GL objects or Metal textures, buffers and pipelines, owned by the backend that created them.

The serialized layer never becomes the renderer's execution interface. A future live adapter constructs typed state and supplies backend-owned resources directly; it does not serialize engine state to disk and does not reconstruct a fake process.

## Boundaries

- The backend consumes typed rendering state. It does not read workload files, evidence layouts, expected outputs, comparison code or qualification policy.
- Rendering behaviour follows verified engine state, shader semantics and resource state. It never branches on a case identity, caller RVA, scene name, historical milestone or expected image.
- Context creation, presentation, synchronization and observation are adapter responsibilities, not `draw` responsibilities.
- `prepare` uploads resources; `draw` issues rendering with an already-prepared state. Live execution cannot re-upload every buffer per draw.
- One OpenGL backend, one Metal backend. No generic backend class, factory or virtual dispatch layer.
- Shared helpers live with their natural functional owner. There is no `common/`, `core/`, `utils/` or `framework/` layer.

## Qualification

`validation/` is owned by the trusted qualifier. Qualification materialises only
the candidate sources it lists, compiles them with its own invocation, and uses
its own copy of the workload loader and the comparison code. The candidate's
build files, replay adapter, tests and comparison are never part of a
qualification build.

## Evidence tiers

Static analysis, emulated original execution, authentic original EU4 execution, synthetic fixtures and candidate execution remain distinguishable in every conclusion. Qualification decisions belong to `validation/`, never to the code under test.
