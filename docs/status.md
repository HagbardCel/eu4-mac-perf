# Status

## Migration orientation

- **Integrated renderer on `redevelopment` (`5e9d24c9`).**
  Exclusive Metal runs from `_GfxInit` through texture upload, 7 prepared shaders,
  `_GfxClear` (`ops_executed: 1`, `checkpoint-clear.bgra` black),
  `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw` (`ops_executed: 2`,
  `CEU3Graphics::ShowBasicLoadText` on the 1728×1117 default back buffer),
  `_GfxSetDepthStencilState`, and `_GfxPresent` (`drawable_blit_submitted` to
  `CAMetalLayer`, `gl_trap_count: 0`, `prohibited_gl_count: 0`,
  `checkpoint-present.bgra` SHA-256 `c668b054...`; capture `dsh-metal-3k842kjl`),
  stopping at `_GfxLinkShader` invocation 8 (`0x15eb884`, caller `0x1511f76`,
  `"no prepared program matches the reached interface"`).
  **First-frame O/M pixel equality established:** `tools.compare` between
  authentic original-GL `_GfxPresent` inv 1 (`dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra`,
  `glClear` → `glDrawArrays` `program-0` → `flushBuffer`, `samples: 4`) and
  exclusive Metal (`dsh-metal-3k842kjl/metal-live/checkpoint-present.bgra`)
  returned **`exact: true` (0 / 1,930,176 mismatched pixels, `max_channel_error: 0`)**.
- **28 Metal function replacements and one intercepted callsite.**
  Nine dedicated O/G/M function comparison contracts cover scoped effects
  (`LIVE_CONTRACTS` in `validation/function_compare.py`).
  - Depth-stencil create, blend-state create and vertex buffer binding.
  - [Shader selection](knowledge/gfx/shaders/_GfxSetShader.md) (O/G/M `exact`).
  - [Texture binding](knowledge/gfx/textures/_GfxSetTextures.md) (inv 1 O/M and G/M `exact` with zero `input_differences` in `dsh-trace-7zauts_x`).
  - [Loading draw submission](knowledge/gfx/draw/_GfxDraw.md) (inv 1 O/G/M `exact`; CPU/ABI + Frame-0 pixel-exact O/M).
  - [Depth-stencil state setter](knowledge/gfx/state/_GfxSetDepthStencilState.md) (inv 3↔1 O/G/M `exact`).
  - [Presentation](knowledge/gfx/init/_GfxPresent.md) (inv 1 O/G/M `exact`; drawable blit + first-present readback `checkpoint-present.bgra` pixel-exact vs original GL `dsh-capture-jl8vap8q`).
  - [Shader linking](knowledge/gfx/shaders/_GfxLinkShader.md) (inv 1 O/G/M `exact` under admitted Metal activity semantics; inv 8 O/G `exact`).
- **Next comparison.** Start at [shader linking invocation 8](knowledge/gfx/shaders/_GfxLinkShader.md#dynamic-translation-candidate-review-2026-12-20).
  Retained O/G is exact for caller `0x1511f76`. Obtain corresponding M entry
  and exit observations using the dynamic translation path, then evaluate
  G/M and O/M before continuing to the next lifetime boundary.
  The universal static shader dependencies are provisioned at
  `$EU4_SHADER_DEPS_PREFIX`.
- **Preserved candidate (`review/phase7-180c`, `5fbfe5bc`).** 35 Metal
  replacements, including seven experimental additions. A dirty candidate
  capture reached 474 operations and retained the same first presented image.
  That capture stopped at an unsupported format-16 texture. Later
  presentations have no retained comparable images.
  See the [session review](status-history.md#december-20-autonomous-candidate-review).
- **Research starting point.** Start with the active frontier dossier, then
  [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  before paging large renderer files, plus indexed original code (`eu4_research`).
  Historical reuse audit: [`docs/knowledge/historical_coverage.md`](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19).
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has an intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  14/30 on unmodified `8749848a`, `arm64` clean). If `arm64` passes and `x86_64`
  exits signal 11, rerun once before assuming a regression.
- **Independent qualification.** `5e9d24c9` passed 14/14 mandatory cases under
  clean validator `eu4-validator-5e9d24c9`
  (`qualification/val-5e9d24c9-clean/qualification.json`). The latest
  candidate requires clean-build evidence and independent qualification.

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment under
[`AGENTS.migration.md`](../AGENTS.migration.md). Autonomous migration source
growth is informational only; operational acceptance is evaluated externally.
Archived phase logs and receipts live in [status-history.md](status-history.md)
(skip during routine migration).
