# Status

## Migration orientation

- **Current candidate worktree** (HEAD `9789152` plus uncommitted round-7
  edits, dirty worktree). Round 6 `_GfxPresent` is committed in HEAD and
  retains its exact O/G/M evidence (`.build/compare-present-og`,
  `.build/r6-compare-present-om2`, `.build/r6-compare-present-gm2`; O
  `dsh-trace-kb_v9h56`, G `dsh-trace-tuhtf_d7`, M `dsh-trace-7gug_hbs`, capture
  `dsh-metal-ejz41vwr/metal-live`). The active round-7 frontier is
  `_GfxLinkShader` (`0x15eb884`): G replacement `eu4_gl_live_link_shader`
  (`renderer/live/eu4_gl_live.cpp`, selector `link_shader`) performs direct
  GL attach/bind/link and original location lookup; comparator
  `native_link_shader`/`compare_link_shader` (`LINK_SHADER_ENTRY`) and
  `LinkShaderContractTests` (3 tests) cover the CPU contract. Authentic
  O/G pairs are `exact` for invocation 1 (O `dsh-trace-8e6b91i0`, G
  `dsh-trace-1_t56jqw`, `.build/r7-compare-link-og`) and invocation 8
  (O `dsh-trace-fw2al3q_`, G `dsh-trace-8g8d1xro`,
  `.build/r7-compare-link-og8`, caller `0x1511f76`, reached post-present
  Sprite pair `ec699d5f`/`117a1a69`). Both G traces use `gl-live` artifact
  SHA-256 `e1906a2e531a34d7ecc4c42f7b9cf3f04b461b6dfc7d07873fbdb2c227500de2`.
  M remains at the prepared-association wrapper: capture `dsh-metal-ejz41vwr`
  (artifact SHA-256 `8958c61ea1f030858c2698186edcef93eae9a21bace208772509f096ffeb03d2`
  unchanged) stopped at invocation 8 with `expected_unsupported_engine_boundary`
  / "no prepared program matches the reached interface". Dynamic GLSL-to-MSL
  for the unprepared reached interface is prerequisite-blocked: x86-64 static
  `glslang`+`SPIRV-Cross` linkage is absent (Homebrew glslang/SPIRV-Cross are
  arm64 only; no x86-64 copies exist), and the prepared wrapper's marker
  locations/readiness fields also remain open against the new O/G contract.
  Both `eu4-live-host` architectures pass (260 arm64 / 264 x86_64 checks),
  both direct engine-draw unit controls exit 0, `LinkShaderContractTests`
  passes (3 tests), and full `tests.test_trace` retains its known
  environmental failures (`the retained research destination is temporary
  storage`: 98 tests, 27 failures, 52 errors, 9 skipped). Details and limits:
  [`_GfxLinkShader`](knowledge/gfx/shaders/_GfxLinkShader.md#current-worktree-round-7-og-evidence-2026-12-19).
- **Retained earlier candidate evidence (present in `a193c46`, prior rounds).**
  `renderer/live/eu4_gl_live.cpp`, `renderer/engine/gfx_set_depth_state.{hpp,cpp}`
  and `validation/function_compare.py` (`LIVE_CONTRACTS`) cover depth-stencil
  creation, blend-state creation, depth-stencil state setting, vertex binding,
  `_GfxSetShader` and `_GfxSetTextures`. Both shader and texture setters are wired in the
  reconstructed GL and Metal adapters and contracted.
  `_GfxSetTextures` has shared CPU reconstruction
  `renderer/engine/gfx_set_textures.{hpp,cpp}`, `eu4_gl_live_set_textures`
  (`EU4_GL_LIVE_SITE=set_textures`, direct GL calls), and
  `eu4_metal_live_set_textures` with a bounded Metal texture-binding table in
  `Eu4LiveMetalAdapter`.
- **Current shader-selection evidence (2026-12-19).** Invocation 1 of `_GfxSetShader`
  (caller return RVA `0xedfc9b`) was acquired as O `dsh-trace-t2s3cpog` (`gl`, clean
  worktree), G `dsh-trace-7fy49ahc` (`gl-live`, artifact SHA-256
  `0a546a140aebac89910e6e0c17f6e40702f95c7fcb034753edee7427d7b2631f`, dirty candidate)
  and M `dsh-trace-kkl7nhpd` (`metal-live`, artifact SHA-256
  `d58f7ba3ba7d9bb550f8b7fb6c693858f8088ee886c198c302c17cb9709f09c7`, dirty candidate).
  O/G, G/M and O/M comparisons are `exact`; O/M and G/M report the already-open
  diagnostic `input_differences: {"master+0xa8": [4, 1]}` (anisotropy capability
  baseline). The contract covers the observed null-to-new master shader store, both
  dirty bytes (`+0x128`, `+0x170`), header preservation and absence of unexpected
  master changes. Exclusive Metal capture `dsh-metal-78hp_pzm` continued past the
  shader replacement with active context (`ops_executed: 1`) to the next guard
  `_GfxSetTextures` (`0x15ecbf2`, caller `0xedfcc5`). Old-shader non-null transitions,
  the GL effect calls themselves, draw-time program use, rendering and independent
  qualification remain open. Both `eu4-live-host` architectures pass
  (`253`/`257` checks); focused trace contract tests pass. Earlier capture
  `dsh-metal-jd4nko98` had stopped at the `_GfxSetShader` guard.
- **Current texture-binding evidence (2026-12-19), O/G/M.** Invocation 1 of
  `_GfxSetTextures` was compared using authentic O `dsh-trace-6naxp852` (`gl`,
  matching selectors), G `dsh-trace-4k7ntyii` (`gl-live`, artifact SHA-256
  `575dc50eb92526a96f09c6754366aa7217753b714b789a891cb5b796df47efe8`, site
  `set_textures`, dirty candidate worktree) and M `dsh-trace-m_yhsclb`
  (`metal-live`, artifact SHA-256
  `6fda695c73a33e8a22df4942379bad1da0d3f923b8966805118f06008f38fe9b`,
  replacement `eu4_metal_live_set_textures`, prepared association
  `evidence:e3b-consolidated-association`, dirty candidate worktree). O/G, G/M
  and O/M are `exact` with no findings; O/M and G/M preserve the diagnostic
  `input_differences: {"master+0xa8": [4, 1], "sampler+0x14": [4, 1]}`.
  The contract covers the single-texture base-unit domain, ABI/array/master/sampler
  preservation and the texture cache signature becoming the sampler signature.
  Both architectures pass `eu4-live-host` (`254` arm64 / `258` x86_64 checks,
  including a new Metal binding-table and null-sampler cache-signature control).
  Exclusive Metal capture `dsh-metal-sjntneig` continued past `_GfxSetTextures`
  with active context (`ops_executed: 1`) and stopped at the next guard
  `_GfxDraw` (`0x15ea789`, caller `0xedfcd1`). Open: consuming the binding table
  at draw time, unreached flags-bit-1/fallback/cube/mip/cache-hit branches,
  direct GL effect/rendering equivalence and qualification. Focused trace
  contract tests pass; full `tests.test_trace` retains its existing environment
  failures (`retained research destination is temporary storage`).
- **Archived notes from earlier unmerged sessions (`5ef6735d` — NOT in this worktree).**
  None of the `5ef6735d` code exists in this isolated snapshot and there are no
  hidden branches or patches. Its recovered ABI/design notes and diagnostic
  observations are summarized in dossiers for
  [shader selection](knowledge/gfx/shaders/_GfxSetShader.md#phase-7-candidate-evidence-2026-12-19),
  [texture binding](knowledge/gfx/textures/_GfxSetTextures.md#phase-7-candidate-evidence-2026-12-19),
  [loading draw submission](knowledge/gfx/draw/_GfxDraw.md#phase-7-candidate-evidence-2026-12-19)
  and the [present CPU contract](knowledge/gfx/init/_GfxPresent.md#phase-7-candidate-evidence-2026-12-19)
  (plus the resolved [anisotropy producer note](knowledge/gfx/init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19),
  depth-stencil open Metal comparison, and experimental Sprite links stopping at
  [another shader interface](knowledge/gfx/shaders/_GfxLinkShader.md#phase-7-experimental-sprite-links)).
  Implement each capability cleanly in this worktree following O→G→M, reusing
  only retained authentic original (`gl`) traces under `evidence:dsh-trace-*`
  when selectors match. Presented-frame equality remains open.
- **Research starting point.** Start with the single active frontier dossier,
  then [`docs/knowledge/renderer/live-seams.md`](knowledge/renderer/live-seams.md)
  (before touching Metal/backend files) and indexed original code. The
  [historical coverage audit](knowledge/historical_coverage.md#recovery-for-the-autonomous-candidate-2026-12-19)
  records reuse and outstanding evidence without requiring archive access.
- **Known host caveats:** Under Rosetta on this host, `.build/x86_64/eu4-live-host`
  has a known pre-existing intermittent CoreAnimation `SIGSEGV`
  ([`docs/status-history.md`](status-history.md#pre-existing-native-flake),
  reproduced on unmodified `8749848a` in 14/30 runs with no repository frames
  while `arm64` passes). If `.build/arm64/eu4-live-host` passes cleanly and
  `.build/x86_64/eu4-live-host` exits signal 11, rerun once before assuming a
  regression; never weaken tests or spend >2 minutes debugging an arm64-clean
  x86-64 host signal 11.
- Match the current checkout and observed artifacts before reuse. Earlier
  unmerged candidate builds had dirty or unverified source associations. Work
  from this worktree's files and dossiers following authentic O→G→M execution
  under [`AGENTS.migration.md`](../AGENTS.migration.md).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration is the normal development environment. Every
authorized session pursues the same permanent scientific objective defined in
[`AGENTS.migration.md`](../AGENTS.migration.md) within its own bounded envelope; the
autonomous agent determines the scientific scope dynamically from the actual
repository, knowledge and evidence. Session expiry is an operational
interruption, not completion of the mission.

- **Integrated starting revision:** `a4e9a59c` (PR #370 and PR #371 integrated
  on `redevelopment`).
- **Source accounting:** autonomous migration growth is informational only (no
  numerical ceiling, zero-net gate or per-round census).
- [Current orientation](#migration-orientation) supersedes historical starting points.
- **Operational acceptance:** the deferred Phase 4–6 native launch, productive
  continuation, checkpointing, termination, history recovery and D6
  requirements are evaluated externally from normal autonomous work. They are
  not an additional objective for the autonomous agent.

## History

Archived phase logs, corrective harness passes, and historical acceptance
receipts live in [status-history.md](status-history.md). Do not read the
archive during routine migration unless a specific historical receipt is needed.
