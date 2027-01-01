# Status

## Live shadow outer loop (phase 0 candidate)

The [Phase 0 plan](plans/live-shadow-outer-loop.md) harness is implemented in
candidate form against the persistent candidate's **36 registered G sites**.
The authoritative `renderer/live/gl_live_sites.h` table owns selectors,
entry/hook identities, declarations and counts; Python derives the expected
46-row shadow inventory from those rows and compares it independently with the
admitted binary. All 36 reconstructed implementations, the shared
`gfx_create_sampler` engine rule and the corresponding `LIVE_CONTRACTS` were
carried forward. Six established-ABI missing boundaries are callable stubs
that execute O once and report `missing_implementation` without claiming a G
dispatch; four ABI-uncertain dependencies fail closed as
`unsupported_dependency` incomplete results; `_GfxInitializeRenderTargetTexture`
and `_GfxResolveTexture` remain internal callees of shadowed parent bodies.

The charter and PR #396 refactor (`docs/agents-charter`, 2026-12-31/2027-01-01)
condenses `AGENTS.md` to 86 lines and moves procedural detail into
[architecture](architecture.md#charter-operating-detail) and
[budget](budget.md); `AGENTS.migration.md` is unchanged. The shadow runtime is
split into backend-neutral `renderer/live/shadow_core.{h,cpp}` (call lifecycle,
observer admission, object identity/tombstone tracking, the engine master
contract and generic missing/uncertain boundary reporting) and the GL adapter
`renderer/live/eu4_gl_shadow.cpp` (context, drawable, capabilities, engine-GL
creation and resource/frame readback). `gl_shadow_contract.h` is removed in
favor of the shared drawable spec and a backend-neutral outcome header.
Six missing-boundary and four uncertain-boundary stubs are now generated from
the authoritative site rows; missing boundaries capture the exact typed direct
inputs named by their shared evidence descriptors, including bounded
`_GfxDraw2dLines` vertices/color/width and the glEnd witness. Each established
missing implementation is a callable G body returning the missing-implementation
outcome. Native controls moved to
`validation/shadow_controls.mm`; no test suite remains embedded in the shadow
runtime or the capture interposer. The Python verifier is table-driven from
`gl_live_sites.h`, and `tools/candidate.py` strips parameter identifiers before
classifying argument types (including bool, GLenum and GLboolean).

The shadow now uses the shared invisible native drawable
(`renderer/gl/drawable.mm`) with an independent share group and an offscreen
window that is never ordered onscreen. G and O use the same class of default
framebuffer; the shared helper checks extent, samples, color encoding and
depth/stencil precision against O, reads `GL_BACK`, and the private drawable's
presentation flush is excluded from O's presentation stream. The shadow owns
an explicitly initialized master: backend-independent fields and default state
objects come from shared `gfx_state` rules, initial snapshots and capabilities
are observed from G's own context, and only documented engine inputs and
unshadowed setter inputs are imported. G's produced bindings are never copied
or rebound from O and are compared by mapped identity; destroyed bindings use
released-object tombstones and stale-slot records so address reuse cannot
inherit a prior mapping. State layouts and padding exclusions are shared in
`renderer/engine/gfx_state_contract.h` with the Python live contracts.

Every invocation through the first issue is one contiguous sequence record
(site ID tied to the committed hook table, parent, thread, caller, disposition
and optional per-present comparison result); outcomes are updated by contiguous
invocation index and post-issue O coverage is a separate record. Parent-owned
child records identify the recorded parent route and count delegated calls
separately; any other nested call stops incomplete. The reader derives selector
totals, presentation counts and the public `presentations`/`sites` summary from
that sequence; no native selector/presentation aggregates or repeated per-call
selector/entry/hook strings are stored. Presentation evidence requires one
matching O/G comparison for every present before a credited issue, zero missing
observations and a failure only at the issue itself. The observer keeps one G
drawable context for Phase 0, applies `GL_FRAMEBUFFER_SRGB` in place and stops
incomplete before touching the context when extent or attachment format
changes. Full-width argument records preserve IEEE float bits and types. O
submissions and lifecycle resource mutations are tagged with invocation,
context, thread and pre-issue order; unowned pre-issue work stops incomplete
unless it is an active engine-context invocation or one of the documented
independent startup paths (pinned SDL renderer-create, texture-create,
texture-update, splash and graphics-settings probe ranges, plus AppKit-owned
independent contexts identified by caller image). Missing boundaries are
generated from the authoritative rows with explicit evidence descriptors; each
snapshots its exact typed direct input extents, and `_GfxDraw2dLines` retains
bounded vertices/color/width plus its glEnd witness. Callable missing
implementations remain callable G bodies returning the missing-implementation
outcome so filling a body does not change its hook or verifier. Compressed
texture formats 1–6 use the shared checked bound-level read in
`renderer/gl/readback.h`, which verifies driver format, extent and compressed
size before allocation, compares admitted O/G level descriptors before payloads
and restores pixel-pack and read-buffer state on every return. The verifier
also requires matching O/G clear and transfer witnesses for dispatched
effects, exact render-target and upload contract projections against their
shared comparison contracts, exact serialized-observation-plus-payload byte
accounting with receipt space reserved, and the bounded truncated receipt.
It rejects duplicate/contradictory presentations, non-consecutive or deleted
prefix invocations, nested calls without an active same-thread parent or
recorded parent-owned route, unsupported preceding work, unbound frame
evidence, missing inputs, widened or mistyped arguments, malformed input
extents and retained-frame/issue mismatches, and applies these checks to
discrepancy outcomes as well as clean coverage. DSH shadow authorization
remains explicit via `--live-gl-shadow`.

Verification completed locally: both Release architectures build; the full
Python suite passes 427 tests (4 skipped), including the shadow review controls
for derived coverage, owned and unowned submissions and lifecycle mutations,
documented startup paths including AppKit, undelegated and off-route nested
calls, clear/transfer effect divergence, render-target and upload contract
projections, exact observation-plus-payload byte accounting, byte/session
limits and truncated receipts; `eu4-live-host` passes 459 arm64 / 466 x86-64
native checks including shared native-drawable single-sample/MSAA equivalence,
two presentations, deliberate G-only change, in-place sRGB toggle and resize
refusal after live G shader/texture creation, compressed-size mismatch, cubemap
face identity, bound pixel-pack and read-buffer restoration with a distinct FBO
bound, linear/sRGB descriptor divergence, actual compressed readback,
foreign-owner refusal, deadline settlement without premature publication, typed
fractional width, compact boundary input evidence and a missed G binding
transition; DSH plugin integration passes 35/35; `git diff --check` is clean.

**Authentic Phase 0 result (2027-01-01, clean review-correction revision `986e510a`):**
acquisition `/Users/fabian/eu4-science/research/dsh-gl-7h4lxl19/gl-shadow`
started the pinned EU4 executable from initialization with the 60 s bounded
shadow request and the pinned `venice_paused.eu4` save from a clean worktree
(`worktree_dirty: false`, `build_current: true`, verified candidate digest
`74397789c6e99450e15e5be478c2181352d73358a7466cfd24fecb4c02510f47` and
observer digest
`d41d92356393346011eebbc386905a0a65aa568af357e8365cd482571303e97d`,
process reaped, display settings and continuation restored). All 46 shadow
hooks were installed; 35 selectors were reached across 48,049 invocations (195
parent-owned nested calls, 47,853 reconstructed dispatches, one callable
missing boundary, zero dispatch failures, preparation failures or missing
producers). The run recorded 9,241 O submissions and 31,810 lifecycle resource
mutations with no unowned effect; 402 clear/transfer witnesses formed 201
matched O/G pairs (199 clears and 2 transfers). The shared native drawable
matched **72 consecutive engine presentations exactly** (73 observed, 72
compared and matched, zero mismatched or missing). The first attributable
discrepancy is `missing_implementation` for the established callable boundary
`_GfxDraw2dLines` at invocation 48049 (`caller_rva 0x149d738`, `entry_rva
0x15ead87`, presentation 72). O continued to the next completed post-issue
presentation at invocation 48571 and retained its 1728×1117 O-only frame
(`frame-0-pre.bgra`, SHA-256
`cca7fb0cbcb84c40ed5f3cdb85a3dbf379f0b0d1613ccf8d29db231e41a55922`,
7,720,704 bytes); no candidate frame exists because the boundary is
unimplemented. The verifier accepts the acquisition as outcome `discrepancy`;
`observation.json` is 13,434,219 bytes and retained bytes are 21,154,923
(serialized observation plus frame), within the 256 MiB request limit. The
pre-refactor `36b69bd6` acquisition `dsh-gl-yaemdv4_/gl-shadow` remains retained
as historical evidence but is superseded, as are the earlier `dsh-gl-afnza30_`
frame-divergence artifact and `dsh-gl-hj9ln_5m` acquisition; intermediate
diagnostics are not acceptance evidence. The budget split and the outstanding
operator approval requirement are in the Phase 0 and review-correction budget
entries.

This authentic result belongs to the final source commit `986e510a` and was
acquired with `worktree_dirty: false`; no source changes followed the
acquisition. The retained acquisition includes the first genuine issue, its next
O presentation frame, the derived coverage and settled launch receipt.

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
