# Status

## Migration orientation

- **Continuation.** Resume the persistent candidate at its own HEAD; check its
  latest dossier before using the integrated baseline below ([Between windows](../dsh/README.md#between-windows)).
- **Integrated renderer on `redevelopment` (Windows 1–4 integrated + C1–C5 fixes
  + V1/T1/T3).** Exclusive Metal advances from `_GfxInit` through live dynamic
  GLSL 1.20 → MSL translation (with target-backed `flip_v` orientation and
  `sampler2D` parameter propagation), 6-slot/64-vec4 uniforms, 4 vertex streams,
  16 samplers, 16-bit indexed draws (`_GfxSetIndexBuffer`, `_GfxDrawIndexed`),
  empirical linear-minification anisotropy, offscreen render targets (RGBA8,
  R32F, RGB8-as-RGBA8 `fmt=9`), `_GfxResolve`, and `_GfxPresent`.
  - **Experimental reach:** `dsh-metal-b1h6cvg2/metal-live` passed `_GfxResolve`
    and executed **897,948 operations** at **~35 FPS** (28.6 ms/frame) into the
    main menu until the 120 s capture deadline (`status: initialized`, 0 GL
    traps, 0 prohibited GL, 0 invariant failures). **Caveats:** (1)
    `gfx_init_metal.cpp` leaves `master+0x18f..+0x192` (`caps[7..10]`:
    instancing, `base_vertex`, instanced arrays, MSAA blit) zero, so EU4
    silently set `draw_trees=no` and skipped `_GfxDrawIndexedInstanced`; (2)
    `checkpoint-present.bgra` captures only Frame 0 (`c668b054...`, exact vs GL
    `dsh-capture-jl8vap8q`); main-menu pixel equality is not yet observed.
- **39 Metal function replacements, 3 destroy wrappers, 3 callsites, 22 guards,
  44 traps; 24 GL live sites; 25 `LIVE_CONTRACTS` (`validation/function_compare.py`).**
  - **O/G/M `exact` (scoped invocations):** `_GfxCreateDepthStencilState`,
    `_GfxCreateBlendState`, `_GfxSetVertexBuffers`, `_GfxSetShader`,
    `_GfxSetTextures` (inv 1 + projected inv 6), `_GfxDraw` (inv 1 + inv 4
    Sprite; inv 8 font O/G exact), `_GfxDrawIndexed` (terrain inv 1),
    `_GfxSetDepthStencilState` (3↔1), `_GfxPresent` (inv 1 + Frame-0 pixel),
    `_GfxLinkShader` (inv 1, 8, 101), `_GfxInitializeTexture` (inv 1, 125↔124),
    `_GfxUpdateVertexBuffer`, `_GfxCreateIndexBuffer`, `_GfxUpdateIndexBuffer`,
    `_GfxSetIndexBuffer`, `_GfxBeginScene`, `_GfxDestroyShader`,
    `_GfxSetBlendState`, `_GfxClear` (inv 2), `_GfxSetRasterizerState` (inv 2
    O/G, 4↔2 O/G/M), `_GfxClearTexture` (inv 1, 256↔256), `_GfxUpdateTexture`,
    `_GfxCreateRenderTargetTexture` (inv 1 + `fmt=9` inv 37), `_GfxSetRenderTarget`.
  - **O/G `exact`, M pending:** [`_GfxResolve`](knowledge/gfx/textures/_GfxResolve.md)
    (`0x15ece13`, caller `0xed7926`): O `158mdvww` ↔ G `9ws9kz71` `exact`; M
    trace (`eggiy7cn` timed out) remains open.
- **Open priorities (use T1 callsite-gated `eu4_trace` `caller_rva`):**
  1. Verify M `_GfxResolve` (`0xed7926`) O/M & G/M `exact`, plus previously
     timed-out O/G traces: offscreen `_GfxClear` (`0x146e986`), CCW
     `_GfxSetRasterizerState` (`0x146ea48`), shadow-blur `_GfxDraw` (`0x150d8bb`).
  2. Add bounded later-frame presented readback in Metal live and compare
     main-menu pixels against authentic original GL capture.
  3. Restore authentic capability parity (`caps[7..10]`): O→G→M for
     `_GfxDrawIndexedInstanced`, `base_vertex != 0`, and MSAA/blit support so
     EU4 runs with `draw_trees=yes`.
- **Harness tooling (Option 2, V1 + T1 + T3 integrated):** `eu4_trace` now uses
  callsite-gated breakpoints for direct `E8 rel32` `caller_rva` targets
  (eliminating unrelated callee stops under Rosetta); `launch-receipt.json`
  compacts steady-state `window_probes` while keeping full 0.25 s enforcement
  and recording `window_probe_count`; `validation/host.mm` and `qualify.py`
  adopt the expanded draw/resolve ABI.
- **Research & host notes:** Start with the active frontier dossier, then
  [`live-seams.md`](knowledge/renderer/live-seams.md) and `eu4_research`.
  Under Rosetta, `.build/x86_64/eu4-live-host` has an intermittent CoreAnimation
  `SIGSEGV` ([`status-history.md`](status-history.md#pre-existing-native-flake)):
  if `arm64` passes and `x86_64` hits signal 11, rerun once.
- **Independent qualification:** `173b0e75` passed 14/14 mandatory cases `exact`
  (`verdict: "pass"`, `independent: true`, `focused: false`) under clean
  validator `eu4-validator-173b0e75` (`173b0e75`; receipt
  `qualification/val-173b0e75-clean/qualification.json`, SHA-256
  `0c45c5e3...`).

## Phase 7 activation (2026-12-17)

Continuous autonomous migration runs under [`AGENTS.migration.md`](../AGENTS.migration.md);
migration LOC is informational only. Archived phase logs: [status-history.md](status-history.md).
