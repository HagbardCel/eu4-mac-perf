# Renderer knowledge

Start with [project status](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/status.md) for current capabilities, the
[permanent architecture](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/architecture.md) for the capability contract,
[harness operations](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/harness.md) for commands, and
[protected evidence](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#protected-collections-and-recovery-status)
for recovery status.

## Components and backends

- [Original EU4 renderer](../../../../eu4-mac-perf-redevelopment/docs/knowledge/renderer/eu4_renderer.md) covers original OpenGL observation, draw and resource lifecycles, and the limits of static and captured evidence.
- **Faithful OpenGL** independently qualifies one captured-state 864×558
  offscreen RGBA8 draw, including actual submission, exact attachment bytes
  and a paired draw omission. The verified scope uses x86-64 legacy CGL on
  the recorded macOS and Apple GL implementation. [Qualification interface,
  scope and limitations](../../../../eu4-mac-perf-redevelopment/docs/knowledge/renderer/metal.md#selected-draw-opengl-control) ·
  [Native executor](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/gl/eu4_gfx_draw_control.c)
- [Faithful Metal](../../../../eu4-mac-perf-redevelopment/docs/knowledge/renderer/metal.md) covers captured-state replay and exact attachment comparison.
- [Optimized Metal](../../../../eu4-mac-perf-redevelopment/docs/knowledge/renderer/metal_optimized.md) records the proposed workload, measurement and qualification requirements.

## Functions

Use the [pinned GOG EU IV executable identity](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/reverse_engineering/target.json),
the [static RE index and queries](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/reverse_engineering/README.md), and the
[semantic dossier inventory](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/inventory.md).
The six dossier families describe 92 functions at the static semantic level.

| Family | Maintained implementation and evidence |
| --- | --- |
| [Init, context and presentation](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/init) | [Native lifecycle hooks](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_gfx_init.mm) · [Entry registry](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/integration/eu4_gfx_entries.def) · [Integration tests](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_gfx_init.py) |
| [Buffers](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/buffers) | [Native buffer code](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_buffers.mm) |
| [Shaders and uniforms](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/shaders) | [Shader lifecycle](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_shader.mm) · [Translation](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_shader_translate.py) |
| [Textures, targets and resolves](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/textures) | [Native texture code](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_texture.mm) |
| [Render state](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/state) | [Faithful replay state](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_frame_replay.mm) |
| [Draw and submission](../../../../eu4-mac-perf-redevelopment/docs/knowledge/gfx/draw) | [Metal encoder](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/metal/eu4_gfx_draw_encode.mm) · [Independent replay](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_independent_replay.py) |

### Initial function entries

- **`_GfxSetConstantBuffer` · RVA `0x15ec36a`.** With `ctx = *RDI` and
  the slot in `ECX`, the 75-byte body writes a four-byte word count at
  `ctx + 0xc8 + 16 × slot`, stores the eight-byte buffer pointer from
  `RSI` at `ctx + 0xd0 + 16 × slot`, and writes the dirty byte `1` at
  `ctx + 0x128`. With `R9D == -1`, it reads the first dword of the buffer,
  adds 3 with 32-bit wrap and shifts right logically by 2. Otherwise it adds
  3 to `R9D` with 32-bit wrap, interprets the sum as signed, and divides
  by 4 toward zero. The original leaves `ctx` in `RAX`. Across 62 direct sites in 39 callers,
  the bounded fall-through audit found no consumption before overwrite or
  an intervening call. Indirect callers, untaken paths and the declared return
  type remain open. All 62 recovered direct calls pass slot 0–3.
  [Static caller census](../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxSetConstantBuffer/caller-census.md)
  The C++ reconstruction and the 414-case P-code differential cover slots 0–5.
  The separate recorded-original certificate reports 64/64 matches for
  `gfx-live-20261025T155406Z`, with scoped qualification. It observed slots
  0–2, lacked slots 3–5 and zero input, and measured 10 distinct behaviors
  against a floor of 12.
  [Static ABI](../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxSetConstantBuffer/contract.md) ·
  [C++ source](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/renderer/engine/gfx_set_constant_buffer.cpp) ·
  [Native and ABI tests](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/tests/test_reconstruction_faithful.py) ·
  [P-code differential](../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxSetConstantBuffer/differential/README.md) ·
  [Recorded-original certificate](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/results/20261025T155406Z-gfx-live-cert/tier1-certificate.json) ·
  [Coverage audit](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/results/20261025T155406Z-gfx-live-analysis/e1-coverage-audit.md)

  All 64 raw transcripts remain outstanding from operator archive
  `pr-d-gfx-live-20261025T155406Z`.
  [Recovery status](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#protected-collections-and-recovery-status) ·
  [Archive identity](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/results/20261025T155406Z-gfx-live-publication/publication-summary.md#operator-archive)

  The revision validator's `constant-buffer` case builds the selected Git
  implementation and compares its memory and return-register effects over
  414 frozen P-code inputs. This is emulated-original qualification.
  [Validator interface](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/agent-tools.md#eu4_qualify)

- **`_GfxForceWireframe` · RVA `0x15ed175`.** The static contract establishes
  the single store of `SIL` to `[RDI + 0x194]` and preservation of `RAX`.
  Caller liveness remains open. The implementation handoff is prospective,
  and qualification is static-only.
  [Pinned static contract](../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxForceWireframe/contract.md) ·
  [Implementation handoff](../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxForceWireframe/package.md)

## Findings

| Component and case | Established conclusion and scope | Evidence |
| --- | --- | --- |
| Submission · paused-Venice observer | The completed run found zero eligible buffer-bind pairs in every phase. The observer and engagement gates failed for the tested workload and predicate. | [Observer smoke and registered run](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/gfx-subrecord-pr1-gonogo.md#pr2-observer-smoke-2026-10-04-complete--engagement-failed) |
| Textures · present 904 | At checkpoint 15, original compressed blocks yielded 4 differing pixels versus 858 from the decoded variant, both compared with the same sealed original. The decoded variant used a transformed scratch copy. The four-pixel residual remains unexplained. | [Same-capture texture comparison](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/harness-remediation/compressed-904.md#results) |
| Original GL and Metal · M4 Simple draw | The fixed logical comparison of `gl-reference-07` and the recorded Metal output matched all 1,930,176 pixels. Window visibility was verified separately. | [Qualification and evidence](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m4/qualification-report.md) |
| Metal replay · M6 `menu-occ300` | Captured-state replay encoded 326 events and matched all 1,930,176 pixels including alpha against `ff2f4e2b…`. Upstream terrain re-rendering falls outside this result. | [Captured-state replay and reference identity](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m6/qualification-report.md#offline-captured-state-replay) |
| Metal replay · M7 exact prefix | The trusted R0 replay of seal `47590918…` matched through event 0. Event 1 on RGB8 `tex:433` differed at 23 RGB pixels, with maximum channel error 1. Depth is diagnostic and the cause is open. | [R0 replay and event-1 coverage](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-audit.md#event-1-observable-matrix) · [Independent prefix checker](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/automation/gfx_prefix_check.py) |
| M7 event 1 · axial displacement | All four one-pixel axial directions fell below the matched null for the historical 20-pixel candidate on `47590918…`. The falsification covers those directions on that candidate. | [Matched-null experiment](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/event1-investigation.md#experiments) |
| M7 event 1 · sparse observation | Later seal `1efc8880…` measured 32-bit unsigned-normalized offscreen depth on framebuffer 6, refused the 24-bit control and produced zero UV2 pixels. Fragment correspondence remains unresolved. | [Offscreen depth and UV2 results](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-audit.md#event-1-observable-matrix) · [Sparse investigation](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/event1-investigation.md#one-use-capture-after-review) |
