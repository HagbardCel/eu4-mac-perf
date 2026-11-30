# Status

## Implemented capabilities

| Capability | Implementation | Qualified scope |
| --- | --- | --- |
| Typed rendering workload | `renderer/workload.h`, `renderer/workload.mm` | One draw operation against one colour attachment, with its attributes, indices, program sources, uniform values, captured constant block, textures, samplers and render state. Structural validation is behavioural and covered by tests. |
| Faithful OpenGL execution | `renderer/gl/backend.c`, `renderer/gl/context.c` | Executes the selected draws exactly; see the qualified scopes below. |
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/shaders.metal` | The reconstructed Sprite program only. Other programs and pipeline features report `unsupported`. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, instruction window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Offline replay | `tools/replay.py`, `renderer/replay.mm` | Development tool; its result is not qualification. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/qualify.py`, `validation/gl_host.mm`, `validation/gl_observer.c`, `validation/metal_host.mm`, `validation/worker.py`, `validation/function_compare.py` | The four mandatory cases below. |

## Qualified scopes

Independent qualification of commit `HEAD` (see `validation/qualify.py` for the
pinned case definitions) produced:

| Case | Evidence tier | Result |
| --- | --- | --- |
| synthetic OpenGL draw | synthetic fixture | exact, 16 / 16 pixels, max channel error 0 |
| authentic selected OpenGL draw | original-eu4 | exact, 0 / 482 112 pixels differ, alpha included; omission control preserves the seed image exactly and differs from the observation at 482 112 pixels |
| authentic Sprite draw (Metal) | original-eu4 | exact, 0 / 1 930 176 pixels differ, alpha included; recomputed contribution 157 254 pixels; two independent executions produce identical bytes |
| `_GfxSetConstantBuffer` | emulated-original | 414 / 414 rows |

Applicable scope of each claim:

- The authentic OpenGL result is qualified **only** for the observed attachment
  (texture 447 level 0, RGBA8, 864 × 558, no depth or stencil attachment), the
  recorded legacy CGL profile on the recorded environment, and exactly one
  submitted draw. It is not a statement about the complete captured frame.
- The Metal result is qualified for the **seeded isolated Sprite draw** on the
  captured pre-draw image. It is not live-frame equivalence, and it does not
  cover the live composition limitation recorded in
  [docs/knowledge/renderer/](../docs/knowledge/renderer/README.md).
- The engine-function result is an **emulated-original** qualification against
  the frozen differential corpus. It is not 414 native original-EU4
  executions; the historical capture-time reference validator was not
  reimplemented (see the import record for that corpus).
- Certification of the authentic default drawable's internal format and
  lossless depth equivalence remains unresolved, as recorded in the retained
  knowledge.

## Known limitations and deviations

- The trusted observer and the candidate backend share an address space. The
  worker boundary establishes practical independence, not protection against
  arbitrary malicious code.
- The captured Sprite cull state is enabled but its mode was never recorded.
  The reconstructed Metal pipeline applies no culling and reproduces the
  qualified reference exactly, so culling is not observable within that scope;
  a workload that makes it observable needs the backend extended.
- The reconstructed initial colour image uses the original recorded RGBA8 byte
  order. The historical candidate uploaded a red/blue-swapped copy and swapped
  the reference for comparison; this implementation compares the original
  observation directly instead. The rendered colours are identical.
- Depth and stencil attachments are seeded with the clear history only.
  Captured non-uniform depth or stencil seeds are `unsupported`.
- Metal implements one colour-only, single-sample, non-indexed, non-instanced
  pipeline. Indexed draws, instancing, culling, depth, stencil, alpha test,
  logic operations and compressed textures are `unsupported`, not approximated.
- The general shader translator, native capture, live engine adapters,
  multi-operation workloads, the 326-event menu frame and profiling are not
  implemented in this pilot.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Ghidra / offline RE tooling | not implemented |
| General shader translation | not implemented |
| Multi-operation rendering and resource lifetimes | not implemented |
| Complete menu-frame replay | not implemented |
| Native observation and capture | not implemented (requires operator authorisation) |
| Live engine adapters sharing this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Native DSH integration and autonomous sessions | not implemented |
