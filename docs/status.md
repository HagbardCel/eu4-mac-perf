# Status

## Live shadow outer loop (phase 0 candidate)

The [Phase 0 plan](plans/live-shadow-outer-loop.md) harness is implemented in
candidate form against the persistent candidate's **36 registered G sites**.
The authoritative `renderer/live/gl_live_sites.h` table owns selectors,
entry/hook identities, declarations and counts. All 36 reconstructed
implementations, the shared `gfx_create_sampler` engine rule and the
corresponding `LIVE_CONTRACTS` were carried forward from `b72d411`. Six
established-ABI missing boundaries are callable stubs that execute O once and
report `missing_implementation` without claiming a G dispatch; four
ABI-uncertain dependencies fail closed as `unsupported_dependency` incomplete
results; `_GfxInitializeRenderTargetTexture` and `_GfxResolveTexture` remain
internal callees of shadowed parent bodies.

The shadow produces default blend/depth/raster states through shared
backend-independent `gfx_state` rules instead of importing O state, rebases
typed full-width arguments and consumed inputs, separates preparation
failures, missing producers, callable stubs and actual dispatches, bounds
shared constant-buffer aliases to their maximum extent, applies only explicit
external master inputs, and makes isolation/context-restoration failures
terminal operational stops. Presentations are bound to the active engine
invocation, actual context, thread and drawable with one frame-carried
presentation identity; unrelated flushes are excluded and ambiguous
correspondence makes the result incomplete. The observer validates compiled
hook coverage, per-site outcome counters, complete issue evidence, invocation
ordering, dispatch correspondence, exact retained bytes and authoritative
wrapper identity, and applies those checks to discrepancy outcomes as well as
clean coverage. DSH shadow authorization is explicit via `--live-gl-shadow`.

Verification completed locally: both Release architectures build; the full
Python suite passes 416 tests (4 skipped in the final environment);
`eu4-live-host` passes 427 arm64 / 434 x86-64 native checks including actual
shadow execution, shared-buffer aliases, lifecycle recycling, single-sample
presentation, missing-boundary/missing-producer attribution, terminal
isolation/restoration failures and all 46 shadow prefixes; DSH plugin
integration passes 35/35; `git diff --check` is clean.

**Authentic Phase 0 exit result (2026-12-31, clean revision `8124dd52`):**
acquisition `/Users/fabian/eu4-science/research/dsh-gl-afnza30_/gl-shadow`
started the pinned EU4 executable from initialization with the 60 s bounded
shadow request and the pinned `venice_paused.eu4` save from a clean worktree
(`worktree_dirty: false`, verified candidate and observer digests, process
reaped, display settings and continuation restored). All 46 shadow hooks were
installed; 22 selectors were reached across 105 calls, with 101 reconstructed
dispatches (one failure), and the first confirmed issue is a genuine
**frame divergence** at `_GfxPresent` invocation 105 (`caller_rva 0x149db0e`,
`entry_rva 0x15ea6cb`). The O frame
(`frame-0-pre.bgra`, 1728×1117 BGRA8, SHA-256
`69d41a8870679dcb3158bd3f3fad2f4afff11106e45990ab9a3ffc0f5dcc7670`) and the
paired G frame (`frame-0-g.bgra`, SHA-256
`1de26c7a35703a102ef1b1a7817b82573e964a3e25fef0248b5ceffa6afd5d2d`) differ
on 239 pixels in the upper UI region while matching in extent and layout.
Presentation correspondence is exact: one observed engine presentation
(`observed_invocations: [105]`), one compared, zero matched, one mismatched;
the present site records one reconstructed dispatch and one dispatch failure;
retained bytes equal the two retained frames (`15,441,408`) and the verifier
accepts the acquisition with outcome `discrepancy`. This is the first Phase 0
discrepancy for the inner loop: reconstructed G differs from O by a bounded
UI-region pixel set on the recorded startup frame. The earlier historical
acquisition `dsh-gl-09jv3dov` and its default-state `missing_implementation`
attribution are superseded by this result. The budget split, operator approval
requirement and verification record are in the Phase 0 budget entry.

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
  Exclusive Metal covers `_GfxInit`, dynamic GLSL 1.20→MSL (`flip_v` incl. Allman
  `\)\s*([;{])`, `sampler2D` params, arity-aware overload pruning), 6-slot/64-vec4 uniforms, 4 vertex
  streams, 16 samplers, 16-bit indexed draws, anisotropy, offscreen targets
  (RGBA8/RGB8/R32F/fmt=9), 4× MSAA targets/partial clears/incremental resolve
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

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md); migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
