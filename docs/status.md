# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD. Check its
  latest dossier and unresolved comparisons before using the integrated
  baseline below. See [Between windows](../dsh/README.md#between-windows).
- **Isolated candidate** `eu4-mac-perf-link8-next/workspace` settled at
  `03085a7d` after [two 120-minute windows](status-history.md#persistent-candidate-continuation).
  Experimental Metal reached offscreen clear. Texture identity comparison
  remains open. These checkpoints are unmerged and unqualified.
- **Integrated renderer on `redevelopment` (`a86fc4ab`, independently qualified).**
  Exclusive Metal runs from `_GfxInit` through texture upload, 7 prepared shaders
  plus **live dynamic GLSL 1.20 → MSL translation** (`glslang` + `SPIRV-Cross` at
  `_GfxLinkShader` invocation 8, `translated_program_admitted`), `_GfxClear`
  (`ops_executed: 1`, `checkpoint-clear.bgra` black), `_GfxSetShader`,
  `_GfxSetTextures`, `_GfxDraw` (`ops_executed: 2`,
  `CEU3Graphics::ShowBasicLoadText` on the 1728×1117 default back buffer),
  `_GfxSetDepthStencilState`, `_GfxPresent` (`drawable_blit_submitted` to
  `CAMetalLayer`, `gl_trap_count: 0`, `prohibited_gl_count: 0`,
  `checkpoint-present.bgra` SHA-256 `c668b054...`), and dynamic vector growth
  for shader/created-state registries, stopping at `_GfxInitializeTexture`
  invocation 124 (`0x15ec43b`, caller `0x15ec663`, `w=2460 h=308 fmt=5` BC3/DXT5,
  `"texture format is outside the admitted startup formats"`; clean-build capture
  `dsh-metal-gysakbvo`, `head: 5bc0a187`, `worktree_dirty: false`).
  **First-frame O/M pixel equality preserved:** `tools.compare` between
  authentic original-GL `_GfxPresent` inv 1 (`dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra`,
  `glClear` → `glDrawArrays` `program-0` → `flushBuffer`, `samples: 4`) and
  clean exclusive Metal (`dsh-metal-gysakbvo/metal-live/checkpoint-present.bgra`,
  SHA-256 `c668b054...`) is **`exact: true` (0 / 1,930,176 mismatched pixels,
  `max_channel_error: 0`)**.
- **28 Metal function replacements and one intercepted callsite.**
  Ten dedicated O/G/M function comparison contracts cover scoped effects
  (`LIVE_CONTRACTS` in `validation/function_compare.py`).
  - Depth-stencil create, blend-state create and vertex buffer binding.
  - [Shader selection](knowledge/gfx/shaders/_GfxSetShader.md) (O/G/M `exact`).
  - [Texture binding](knowledge/gfx/textures/_GfxSetTextures.md) (inv 1 O/M and G/M `exact` with zero `input_differences` in `dsh-trace-7zauts_x`).
  - [Loading draw submission](knowledge/gfx/draw/_GfxDraw.md) (inv 1 O/G/M `exact`; CPU/ABI + Frame-0 pixel-exact O/M).
  - [Depth-stencil state setter](knowledge/gfx/state/_GfxSetDepthStencilState.md) (inv 3↔1 O/G/M `exact`).
  - [Presentation](knowledge/gfx/init/_GfxPresent.md) (inv 1 O/G/M `exact`; drawable blit + first-present readback `checkpoint-present.bgra` pixel-exact vs original GL `dsh-capture-jl8vap8q`).
  - [Shader linking](knowledge/gfx/shaders/_GfxLinkShader.md) (inv 1 O/G/M `exact`; inv 8 runtime dynamic translation O/G/M `exact` confirmed on clean `dsh-trace-3eda13sr` (`a86fc4ab`, `worktree_dirty: false`); consuming draw not yet reached live; zero-filled `flip_v` mask remains open).
  - [Texture initialization](knowledge/gfx/textures/_GfxInitializeTexture.md) (inv 1 format-11 O/G `exact` confirmed on clean `dsh-trace-pypix4rf`↔`dsh-trace-s1a3zbuw`; O inv 124 `dsh-trace-itxzgdip` confirmed `184×184 fmt=11` matching M inv 123, establishing `+1` init shift so format-5 BC3 `2460×308` is at **O/G inv 125 ↔ M inv 124**).
- **Open at the integrated revision.** See [`_GfxInitializeTexture` format 5](knowledge/gfx/textures/_GfxInitializeTexture.md#reached-format-5-boundary-and-og-reconstruction-2026-12-20).
  The proposed O/G invocation 125 ↔ M 124 pairing needs entry confirmation
  (`2460×308 fmt=5`), O/G evaluation before M work and scoped G/M and O/M
  comparisons. The translated program's consuming draw remains unobserved.
- **Preserved candidates.**
  - `review/phase7-link8-next` (`257427b9`): integrated onto `redevelopment`.
  - `review/phase7-180c` (`5fbfe5bc`): 35 Metal replacements (7 experimental
    additions, dirty 474-op capture, unverified `backend.h` ABI edit); retained
    as reference leads only. See the [session review](status-history.md#december-20-autonomous-candidate-review).
- **Research starting point.** Start with the active frontier dossier, then
  [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  before paging large renderer files, plus indexed original code (`eu4_research`).
  Historical reuse audit: [`docs/knowledge/historical_coverage.md`](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19).
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has an intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  14/30 on unmodified `8749848a`, `arm64` clean). If `arm64` passes and `x86_64`
  exits signal 11, rerun once before assuming a regression.
- **Independent qualification.** `a86fc4ab` (and `5bc0a187`) passed 14/14 mandatory
  cases `exact` (`independent: true`, `focused: false`) under clean validator
  `eu4-validator-5e9d24c9` (`5e9d24c9ea16308fc6f9881d6c977d53d88ce24b`, receipt
  `qualification/val-a86fc4ab-clean-wt/qualification.json`, SHA-256
  `91159fc9...`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment under
[`AGENTS.migration.md`](../AGENTS.migration.md). Autonomous migration source
growth is informational only; operational acceptance is evaluated externally.
Archived phase logs and receipts live in [status-history.md](status-history.md)
(skip during routine migration).
