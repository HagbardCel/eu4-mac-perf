# Status

## Autonomous G loop (phases 0 to 4)

[`tools/shadow_loop.py`](../tools/shadow_loop.py) builds the candidate and
shadows the original with reconstructed GL. Design, ownership and
evidence format are in the [live-seams dossier](knowledge/renderer/live-seams.md)
and [evidence rules](evidence.md); the plan is
[Phase 0](plans/live-shadow-outer-loop.md).

- The site table covers 36 entries with reconstructed bodies, six with an
  established ABI and an adapter, and four with an unestablished ABI that stop
  the run. Exporting `eu4_gl_live_<selector>` activates one of the six. Three are
  active, written by the offline agent: `draw_2d_lines`, `set_scissor` and
  `draw_indexed_instanced`. `destroy_index_buffer`, `generate_mipmaps` and
  `update_vertex_buffer_multiple` have no body; their adapters have native
  controls with substitute bodies.
- Accepted authentic run on 2027-01-01 at `b8eb18f3` through the loop
  (acquisition `dsh-gl-r7co228_`): 72 of 72 presentations matched, 35 entries
  reached, 47,853 reconstructed dispatches, then `_GfxDraw2dLines` missing at
  invocation 48,049. Process reaped and display settings restored.
- An assignment's check builds the library from the checkout plus the agent's
  editable bodies and engine rules, so a correction cannot change hook
  installation, recording or comparison.
- [`make loop`](operation.md#run-the-loop) runs G and then Metal on the checked-out
  branch and commits each passing correction there.
- A run that finds a discrepancy records
  `scenario.bin`, and `tools.replay --scenario` replays it offline
  ([live-seams](knowledge/renderer/live-seams.md#scenario-record-and-replay)).
  An authentic recording of 2027-01-02 from the merged build `9701e5ab`
  (acquisition `dsh-gl-jte9tt3a`, 47,855 calls) reproduces the missing
  `_GfxDraw2dLines` offline after 72 matching presentations. With a deliberately
  wrong body, the same recording shows equal render targets before that draw and
  reports the difference after it.
- The [inner loop](plans/autonomous-inner-loop.md#delivered) is built and
  off unless the loop configuration has `inner`. A scripted model has passed it
  end to end on a recorded control fixture. In the
  [live exercise](plans/live-shadow-replay-loop.md) the coding assistant that
  developed the harness answered the assignments by hand. The inner loop's own
  agent has since corrected the recorded discrepancies of that exercise
  [offline](plans/autonomous-inner-loop.md#runs-with-the-real-agent), on sample
  branches that are not part of any candidate.
- Clean live coverage on 2027-01-02 with that branch, in one loop run: the
  Venice save running at speed 3 (`dsh-gl-ptogidzz`, 218,405 calls), Lübeck
  paused (`dsh-gl-88cm_awa`) and Venice paused (`dsh-gl-npp9xmjj`). The running
  game needs [equal render
  passes](knowledge/renderer/live-seams.md#scenario-record-and-replay).
- `"mode": "m"` runs the same loop for exclusive Metal, with G from the same build
  as reference ([operation](operation.md#metal-mode)). With the agent's sample
  corrections Metal keeps all mip levels of a texture, matches 70 presentations
  offline and then refuses a base vertex at call 24,527. The sample for that is
  incomplete: the engine rule in `gfx_draw.cpp` still refuses it
  ([runs](plans/autonomous-inner-loop.md#metal-assignments)).
- **Metal migration is open.** The operator approved the
  [G completion review](architecture.md#complete-g-before-resuming-metal-migration)
  on 2027-01-02, for the revision of PR #406. This is a decision to proceed, not
  evidence that G is complete. Still open against its conditions: the three
  entries without a body and the four with an unestablished ABI listed above, the
  review of the agent's bodies, and clean live coverage beyond the Venice save.
  The loop still stops a Metal assignment whose frame G does not replay itself.
- Metal renders framebuffer objects in GL's row order, which removed the
  sampled-target mirroring. Next for Metal: the differences that remain in the
  first map frame
  ([row order](knowledge/gfx/init/_GfxPresent.md#row-order-and-resolve-rounding-explain-the-residual-2027-01-02)).

## Migration orientation

- **Checkpoint** Window 11 expired at candidate `04c77db`. It settled 11
  reviewed and two provisional CPU scopes.
- **Open question** Do O and cumulative G produce equal resolve destinations
  at `_GfxResolve` caller `0xed7926`? The offscreen MSAA capability is deferred
  as `bd6aa271`.
- **Latest comparison** Window 11 matched resolve arguments and header
  preservation at invocations 1 and 2. GPU destination contents remain open.
- **Dossier and evidence** Read the [Window 11 resolve section](knowledge/gfx/textures/_GfxResolve.md#window-11-default-drawable-msaa-experiment).
  Pair fresh O/G destination observations with the shared logical resolve selector. Retain the cumulative framebuffer check.

- **Integrated renderer (`redevelopment`, Windows 1–10 + C1–C5 + V1/T1/T3 + PR #376):**
  Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL (Allman
  `\)\s*([;{])`, arity-aware overload pruning), 6-slot/64-vec4 uniforms, 4 vertex
  streams, 16 samplers, 16-bit indexed draws, anisotropy, offscreen targets
  (RGBA8/RGB8/R32F/fmt=9), 4× and 8× MSAA targets/partial clears/incremental resolve
  and standalone 2D texture transfers,
  BC mip chains incl. sub-4×4 low mips, `GL_RGB8` opaque-alpha and `GL_LUMINANCE8`
  uploads/updates, non-separate `blend[2]==0` alpha normalization, `_GfxResolve`,
  `_GfxPresent`, and ordinal-302 readback. G `_GfxSetVertexBuffers` preserves
  attribute-disable; cumulative G supports `site: "all"`; `function_compare.py`
  admits shader-present vertex bindings, cached-sig rebinds, and null-RSI blend.
- **Integrated PR #377 and offline validation:**
  - *Incremental MSAA and transfers:* Shared resolve admission checks logical
    format compatibility. The controls verify pre-resolve isolation and
    transfers to standalone textures.
  - *Target-backed sampling:* Both translators reflect the selected source row
    for nearest filtering. Linear repeat passes `-v` to the native sampler.
    All 98 GL/Metal GPU cases matched on both architectures, including the 4096-row
    wrapped regressions at `v = 65, 1025, 4097` and a draw spanning the repeat seam.
    The native host checks both filters with the C++ translator and refuses mixed
    minification and magnification filters on target-backed textures.
    [`_GfxDraw.md`](knowledge/gfx/draw/_GfxDraw.md#large-wrapped-target-coordinates)
  - *Complete 655-op authentic 2-frame Metal replay (experimental):* all 17/17
    programs and 655/655 ops execute in 2 submissions for authentic O
    (`wmqm7sic`: F0 `841,802` / F1 `842,183`, MAE `0.744/0.740`, 516 alpha) and
    cumulative G (`b_oyit9c`: F0 `842,311` / F1 `844,608`, MAE `0.739/0.743`,
    516 alpha). The 27 committed standalone `k/1024` & `k/2816` (`±1 ULP`) cases
    (correcting the prior texel-center `(0.5/2816, 0.5/1024)` overclaim) show
    exact GL/Metal agreement at those tested coordinates; generalized GL
    rasterizer emulation is discouraged at this stage ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#native-metal-replay-of-the-complete-authentic-two-frame-workload-2026-12-24)).
- **Cumulative G & authentic OpenGL replay:**
  - *O-only stable-pixel mask & menu exactness:* over 4 retained O runs vs 3
    cumulative G `site="all"` runs (`25` slots), 3-run O-only mask (`344,832` px,
    `17.87%`) yields `92.25%` on leave-one-out O4 vs `89.99%–94.65%` on G1–G3;
    4-run O-only mask (`318,119` px, `16.48%`) yields `98.40%` (G1) / `97.28%` (G3);
    prior static UI boxes remain `0 / 141,033` px (`7.307%`). Adopt O-only masks
    going forward; no full-frame O/G claim ([`_GfxPresent.md`](knowledge/gfx/init/_GfxPresent.md#o-only-stable-pixel-mask-evaluation-across-retained-runs-2026-12-24)).
  - *2-frame GL replay (PR #376 `af34bcb6`):* **0 / 1,930,176** differing RGBA8
    px per frame across 2 frames (655 ops) on `arm64`/`x86_64` for O (`wmqm7sic`)
    and cumulative G (`b_oyit9c`); development evidence, not qualification.
- **39 Metal replacements, 3 destroy wrappers, 3 callsites, 22 guards, 44 traps;
  25 GL live sites (`site="all"`); 25 `LIVE_CONTRACTS`.**
  - **O/G/M `exact` (scoped):** depth/stencil & blend creation, `_GfxSetVertexBuffers`,
    `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw` (inv 1/4/8/R16/W6), `_GfxDrawIndexed`
    (terrain inv 1), `_GfxSetDepthStencilState`, `_GfxPresent` (inv 1 + Frame-0),
    `_GfxResolve`, `_GfxLinkShader` (1/8/101), `_GfxInitializeTexture`,
    `_GfxUpdateVertexBuffer`, index-buffer lifecycle, `_GfxBeginScene`,
    `_GfxDestroyShader`, `_GfxSetBlendState` (non-null + null-RSI `0x146eaaa` inv 6),
    `_GfxClear`/`_GfxClearTexture`, `_GfxSetRasterizerState`, `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (1 + `fmt=9` 37), `_GfxSetRenderTarget`.
- **Open priorities:** (1) establish authentic offscreen MSAA reach and
  resolve content before promoting the capability; (2) strengthen cumulative O/G using
  O-only stable-pixel masks and investigate material divergences; (3) connect
  offline Metal replay to exclusive live Metal observations; (4) expand beyond
  the main-menu situation toward in-game rendering (precision diagnostics on
  demand only; avoid open-ended GL rasterizer emulation).
- **Independent qualification:** PR #377 candidate `3b65ba5a` passed **14/14
  mandatory `exact`** (`pass`, independent, unfocused) on clean validator
  `eu4-validator-f049bf6a` (`f049bf6a`, `qualification/val-3b65ba5a-f049bf6a/qualification.json`).
  R06 has local development verification. The independent result applies to
  the earlier revision. Historical: `6590d58` (`val-6590d58-f049bf6a`).

Migration LOC is informational only. Archived phase logs, including the retired
goal-driven DSH sessions: [status-history.md](status-history.md).
