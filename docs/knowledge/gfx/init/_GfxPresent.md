# `_GfxPresent`

entry_rva: `0x00000000015ea6cb`
name: `_GfxPresent`
instruction_count: 7
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `_SDL_GL_SwapWindow`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 7 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_SDL_GL_SwapWindow` at instruction `0x00000000015ea6d6`. Non-logging calls, in first-seen order: `_SDL_GL_SwapWindow`.
- `inferred`: Calls SDL_GL_SwapWindow with the pointer at master+0x178 and returns 1.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Historical presentation findings

The pinned `23e8b99c` entry registry includes `CGraphics::PresentScene`
(`0x149daf0`), the public SDL swap wrapper (`0x12cb130`), and the Cocoa GL
and GLES driver entries (`0x1392740` and `0x1392990`). They identify
possible boundaries for an authorized trace. The Phase 7 invocation below
establishes that `PresentScene` does reach `_GfxPresent` in that run.

In the historical M4 run `metal-present-20`, the retained 2× drawable and
the logical 1728×1117 window had different extents. A completed command
buffer and drawable readback preceded window visibility. When the main
thread slept, the AppKit transaction still could not commit. The historical
diagnostic let the run loop process the transaction and separately observed
the window server. Use this distinction when testing presentation. Drawable
readback, presentation callback, window visibility and consecutive-frame
continuity require different observations. The reported window comparison
used a similarity threshold and supplies no current exactness policy.
See `23e8b99c:analysis/m4/qualification-report.md`.

The archived default-target and HiDPI controls kept logical SDL window
dimensions in `master+0xa0/+0xa4` and derived physical drawable dimensions
from the layer. The intermediate target matched the physical drawable for a
1:1 copy. They made resize a content transition, including a return to a
previous size. A pending submission from the previous extent must not
become valid for the newly selected target. A pre-submit refusal preserves
content that is still valid for its generation. Host-injected texture tests
covered format and extent failures. Authentic resizing and real drawable
acquisition are separate observations. See
`23e8b99c:analysis/gfx-render/v0/hidpi-contract.md`.

## Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d`. The admitted acquisitions identify the observed artifacts.
Source-to-binary associations were unverified and several acquisitions used a
dirty worktree. The current integrated frontier is recorded in
[status](../../../status.md#migration-orientation).

`CGraphics::PresentScene` (`0x149daf0`, callsite `0x149db09`) is the observed
invocation 1. `CWrapWorldShadowMap::EndShadowScreenBlur` (`0x150d6fe`, callsite
`0x150d9ed`) remains unobserved. The original real SDL swap entry remains
`0x135dba0` (`_SDL_GL_SwapWindow_REAL`), guarded as prohibited GL/swap behavior
outside this replacement.

### O/G and comparator

The G replacement is `eu4_gl_live_present` in
`renderer/live/eu4_gl_live.cpp` (selector `present`). It requires a readable
master through `+0x178 + sizeof(void *)`, loads the window pointer at
`+0x178`, resolves `SDL_GL_SwapWindow` with `dlsym(RTLD_DEFAULT, ...)`, calls
it with that pointer, and returns 1 without altering the master.

Authentic traces give exact O/G correspondence in
`.build/live-present-og1/live-differential.json`:

- O `dsh-trace-kb_v9h56` (`gl`): observation SHA-256
  `b3a1a4ee0f4ee28d6fcd331bf0da1ba6d6ea49ec728b6358b600fdf4d7f1e134`,
  request SHA-256 `1cabfbef1f022d553e3b0f6f1fc6a428ab8f36cbbc24661c6838672838f4dd90`.
- G `dsh-trace-fk4d5_k4` (`gl-live`): observation SHA-256
  `ac1a60e3a6fe77287b1d74d8a65e91ca892a85b5f5958b7244ece547aa273fc5`,
  request SHA-256 `790c829a234608e02c6dfbd3cc05fb0ae0a5542145538f7f519b7587feb2771b`,
  artifact SHA-256
  `8217433ffd4cb169119eda900ad827cceea69f73483165031e973c1f2963766a`.

The `validation/function_compare.py` `_GfxPresent` contract (`0x15ea6cb`)
checks the original direct-master ABI in RDI, master self-pointer at `+0`,
master byte preservation, nonzero window at `+0x178`, and exit RAX = 1.
The candidate covers these in `tests/test_trace.py::PresentContractTests`.

### Native M presentation

`renderer/live/metal_live_adapter.mm` now retains the adopted `CAMetalLayer`
for the adapter lifetime. `eu4_live_metal_present` validates the layer's
BGRA8Unorm pixel format and non-`framebufferOnly` transfer capability, refuses
the lazy default target until its colour contents are defined, materializes the
default target once if needed, sets the drawable extent to the back-buffer
extent, acquires `nextDrawable`, verifies exact drawable extent/format, encodes
a full blit copy from the default colour texture into the drawable texture,
schedules `presentDrawable:`, waits for `MTLCommandBufferStatusCompleted` via
`eu4_metal_submit_command`, and closes the incremental submission with
`metal_incremental_complete`.

`eu4_metal_live_present` in `renderer/live/eu4_metal_live.mm` is the installed
`_GfxPresent` replacement (the former guard was removed and the 111-row site
table now has 29 replacements and 32 guards). It requires the active master,
readable master through `+0x178`, the active init window identity and active
adapter, returns 1, records a `presented` event, and leaves all master bytes
unchanged. Refusals for undefined targets, non-BGRA8 or framebuffer-only
layers and missing adapters are covered by the native host control
`native_presentation_refusals` (both architecture controls pass: ARM64 260
checks, x86_64 264 checks, 0 failures).

Authentic M trace `dsh-trace-aul3hz9d` (`metal-live`) reaches invocation 1 from
`CGraphics::PresentScene()`, dispatches to `eu4_metal_live_present` in artifact
SHA-256 `fa4f78deede9f6e3ad32150cc15362f2010f453e5b1c64ddded4e7407307a4f8`
(UUID `4BC0C2EA-7211-3C26-BDDD-4701436578F5`), returns RAX = 1 and preserves the
master. Observation SHA-256
`b9695c73562cfb11713df612e288b7b1289c10e2693b0369188db830f47dd47e`, request
SHA-256 `a93f1d80d24acc43248400f229d34e626c20eddd8d629b23ec38b28193a8da1f`.
`eu4_live_compare` is `exact` for O/M
(`.build/live-present-om2/live-differential.json`) and G/M
(`.build/live-present-gm2/live-differential.json`) with no excluded offsets,
findings or input differences.

Exclusive Metal capture `dsh-metal-kciu0roq` (artifact SHA-256
`fa4f78deede9f6e3ad32150cc15362f2010f453e5b1c64ddded4e7407307a4f8`, prepared
association `e3b-consolidated-association`) continued past `_GfxPresent`
(recording a `presented` event and retaining the first-clear checkpoint) and
stopped with no scientific problems at the next boundary `_GfxLinkShader`
(`0x15eb884`, `expected_unsupported_engine_boundary`, reason "no prepared
program matches the reached interface", caller RVA `0x1511f76`). The first
post-present capture `dsh-metal-n0daz0hb` had exposed a separate live-shim
capacity invariant at `_GfxCreateRasterizerState`. The candidate grew the live
set beyond the fixed cap and preserved the latest event in its bounded log.

### Open limits

The CPU observation contract and native drawable transfer are established for
this first invocation only. Presented-frame GPU pixel/frame equality,
`addPresentedHandler:` callback lifetime and consecutive multi-frame
`(frame N, frame N+1)` continuity, drawable-size resize behavior, nil-drawable
and occluded-window handling, the shadow-map caller, other invocations, and
independent qualification remain open. `_GfxLinkShader` program matching is the
next reached frontier.

## Current worktree round 6 evidence (2026-12-19)

This evidence is from the current candidate worktree at HEAD `a193c46` plus
uncommitted round-6 edits; all source-to-binary associations remain
`unverified` and the worktree is dirty.

- G: `renderer/live/eu4_gl_live.cpp` adds `eu4_gl_live_present` (selector
  `present`, RVA `0x15ea6cb`) requiring a readable master through
  `+0x178 + sizeof(void *)`, loading the window pointer at `+0x178`, resolving
  `SDL_GL_SwapWindow` via `dlsym(RTLD_DEFAULT, ...)`, calling it with that
  pointer, and returning 1 while preserving the master. The comparator
  (`validation/function_compare.py`, `PRESENT_ENTRY`) registers
  `compare_present` for `_GfxPresent`; `tests/test_trace.py` covers it in
  `PresentContractTests` (3 tests pass).
- Authentic O `dsh-trace-kb_v9h56` (observation SHA-256
  `b3a1a4ee0f4ee28d6fcd331bf0da1ba6d6ea49ec728b6358b600fdf4d7f1e134`,
  request SHA-256 `1cabfbef1f022d553e3b0f6f1fc6a428ab8f36cbbc24661c6838672838f4dd90`)
  and G `dsh-trace-tuhtf_d7` (artifact SHA-256
  `230c74a5efcec1eaeb8eaf0a2f8785790a03eeeffd745e4c75f5941abaeb7d94`,
  observation SHA-256
  `f1eb91c276fdc3644274d1e51189d5721e4c452d5bad590450b1e8fb4344024c`,
  request SHA-256
  `50cce1862756c6ff2c7de96853153d1c71cba5fe84843fc32b84266ae35340fd`)
  compare `exact` for O/G in `.build/compare-present-og/live-differential.json`
  with no excluded offsets, findings or input differences.
- M: `renderer/live/metal_live_adapter.mm` retains the adopted `CAMetalLayer`
  for the adapter lifetime. `eu4_live_metal_present` validates the layer's
  BGRA8Unorm pixel format, non-`framebufferOnly` transfer capability and device,
  refuses terminal/undefined targets, materializes the lazy default target once
  when needed, sets `drawableSize` to the back-buffer extent, acquires
  `nextDrawable`, verifies exact drawable extent/format, encodes a full blit
  from the default colour texture into the drawable texture, schedules
  `presentDrawable:`, waits for completion via `eu4_metal_submit_command`, and
  closes the incremental submission with `metal_incremental_complete`.
  `eu4_metal_live_present` in `renderer/live/eu4_metal_live.mm` is the installed
  `_GfxPresent` replacement (the guard row was replaced; the 111-row site table
  now has 29 replacements and 32 guards). It requires the active master, a
  master readable through `+0x178`, the active init window identity and active
  adapter, records a `presented` event and returns 1 without altering master.
- Current authentic M trace `dsh-trace-7gug_hbs` (`metal-live`, replacement
  `eu4_metal_live_present`, prepared association
  `evidence:e3b-consolidated-association`, selectors `master=rdi:0:408`,
  `rdi,rax`, invocation 1) has artifact SHA-256
  `8958c61ea1f030858c2698186edcef93eae9a21bace208772509f096ffeb03d2` (UUID
  `777B5AFA-001F-3BC9-B919-E764820E5454`), caller `CGraphics::PresentScene()`,
  return address `0x149db0e`, observation SHA-256
  `03b6ec17db54d1e57b7e4971964d09f4faa89d5757ad21b5148d6e3575df1238`, request
  SHA-256 `9f333136ee2220044b98f25fb2f7a78419042d5b7a240d2a0e899158ff269859`.
  `eu4_live_compare` is `exact` for O/M
  (`.build/r6-compare-present-om2/live-differential.json`) and G/M
  (`.build/r6-compare-present-gm2/live-differential.json`), with no excluded
  offsets, findings or input differences.
- Exclusive Metal capture `dsh-metal-ejz41vwr/metal-live` (artifact SHA-256
  `8958c61ea1f030858c2698186edcef93eae9a21bace208772509f096ffeb03d2`, prepared
  association `e3b-consolidated-association`) continued past `_GfxPresent`
  with a retained `presented` event and first-clear checkpoint (image SHA-256
  `137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`), and
  stopped with no scientific problems at the next boundary `_GfxLinkShader`
  (`0x15eb884`, `expected_unsupported_engine_boundary`, reason "no prepared
  program matches the reached interface", caller RVA `0x1511f76`). The first
  post-present capture `dsh-metal-hfx78b2c/metal-live` exposed a live-shim
  capacity invariant at `_GfxCreateRasterizerState` (`0x15e9db2`,
  `engine_invariant_failure`, "state header could not be registered;
  caller_rva=0x1511e46"). The candidate grew the created-state live registry
  from 32 to 64 entries and changed the bounded 64-event log to evict the oldest
  event so the latest event is retained; the next capture recorded 61 events
  including both `presented` and the terminal boundary.
- Native controls: `validation/live_host.mm` adds
  `control_native_presentation_refusals` covering missing adapters, lazy
  undefined default targets, single default-target materialization,
  framebuffer-only and non-BGRA8Unorm layers, and zero back-buffer extent. Both
  architectures pass `eu4-live-host` (ARM64 260 checks, x86_64 264 checks, 0
  failures). Both `eu4-direct-workload --engine-draw-unit` controls exit 0.
  Full `tests.test_trace` retains its known environmental failures
  (`the retained research destination is temporary storage`: 95 tests, 27
  failures, 52 errors, 9 skipped).

Open limits remain the archived list above: this establishes the CPU
observation contract, drawable transfer and one presented invocation, not
presented-frame pixel/frame equality, `addPresentedHandler:` lifetime,
consecutive-frame continuity, resizing, nil/occluded drawables, other
invocations or independent qualification. `_GfxLinkShader` program matching is
the next reached frontier.

### First-frame presented pixel readback (2026-12-19)

`eu4_live_metal_present` (`renderer/live/metal_live_adapter.mm`) now retains
the first presented default-target image via shared
`eu4_metal_submit_and_read_digest` as `checkpoint-present.bgra` (1728×1117
BGRA8, without overwriting on subsequent presentations), published in the report's `presented_frames` records in
`milestone-report.json` (`eu4_metal_live.mm`), and covered by
`validation/live_host.mm::control_native_presentation_refusals`
(265 arm64 / 269 x86_64 checks pass).

Live exclusive-Metal capture `dsh-metal-3k842kjl/metal-live` (artifact SHA-256
`9dc4ad34462108b317f1114aba14428a6511f632620ba3dc39e3c540217dd853`, `ops_executed: 2`,
`gl_trap_count: 0`, `prohibited_gl_count: 0`) retained both:
- `checkpoint-clear.bgra` (`137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`,
  all-black `0x000000ff` post-clear).
- `checkpoint-present.bgra` (`c668b054e87ea92eea7de6161adc7eeeeef07ea19bfcbde0ef02f069ba77fe14`,
  1,930,154 / 1,930,176 non-black pixels, visually verified as the full-screen
  right-side-up gold-on-navy **Europa Universalis IV** title splash screen).

Pixel-exact O/M comparison against authentic original OpenGL `_GfxPresent`
invocation 1 is now established after operator-approved Option A updates to
`tools/capture/gl_interpose.mm` (re-anchoring empty `submissions == 0 && frames == 0`
frame transactions across `_GfxGetGraphicsSettings`'s 128×128 probe context and
SDL's pre-`_GfxInit` splash context) and `tools/capture/gl_observation.c`
(allowing diagnostic pre-swap `frame-N-pre.bgra` readback at `samples > 1` while
keeping `replayable` single-sample admission unchanged):

- **Pre-`_GfxInit` SDL splash (Presentation #1, `dsh-capture-_yhl47uc/acquisition`):**
  `--frames 1 --startup` captured `frame-0-pre.bgra` (`beaccb54...`, `samples: 4`,
  preceded by `glEnd` immediate-mode splash, skipped 1 empty probe context).
  Our exclusive Metal shim skips `SDL_CreateRenderer` splash at `0x13cc309`.
- **`_GfxPresent` inv 1 (Presentation #2, `dsh-capture-jl8vap8q/acquisition`):**
  `--frames 1` (`start: "after_present"`, `start_presentation: 1`,
  `skipped_startup_contexts: 2`) captured the exact 3-submission engine sequence
  `glClear` → `glDrawArrays` (matching `program-0` vertex `6fd45718...`,
  fragment `8ce8faad...`, `tex0` unit 0, `UNIFORM0[0..3]`) →
  `NSOpenGLContext.flushBuffer` (`frame-0-pre.bgra`, 1728×1117, `samples: 4`,
  SHA-256 `69d41a8870679dcb3158bd3f3fad2f4afff11106e45990ab9a3ffc0f5dcc7670`).
  Note: `isolated: true`, `loaded: true`, `observed: true`, `settled: true`;
  EU4 ignored `SIGTERM` during loading so owner cleanup used `SIGKILL`
  (`terminated_by_owner: true`, `signal: 9`).
- **Direct O/M pixel comparison (`tools.compare`):**
  `dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra` (`lower_left`) vs
  `dsh-metal-3k842kjl/metal-live/checkpoint-present.bgra` (`top_left`) returned
  **`exact: true` — 0 mismatched pixels / 0 mismatched channels /
  `max_channel_error: 0` / `mean_absolute_error: 0.0` across all 1,930,176 pixels
  (7,720,704 bytes)**. (Diagnostic comparison; original GL ran at `samples: 4`
  and Metal at `samples: 1` on a full-screen axis-aligned quad; MSAA interior
  geometry parity on later 3D/diagonal draws remains open.)

### Bounded later-frame presented readback (2026-12-21)

`renderer/live/metal_live_adapter.mm` now also retains one bounded later
presented default-target image at fixed presentation ordinal
`EU4_LIVE_METAL_LATER_PRESENT_INDEX = 302`
(`later_present_index`, `later_present_reached`, `later_present_image`,
`later_present_image_sha256`, plus `present_count`) as
`checkpoint-present-later.bgra`; the first presented image is still captured
once and never overwritten. `renderer/live/eu4_metal_live.mm` publishes the
fields to `metal-report.json`, `tools/evidence.py` admits and summarizes them,
and `validation/live_host.mm::control_native_presentation_refusals` covers the
default index, test override, bounded later-image retention, report fields and
non-overwrite on presentations 3/4 (ARM64 328 checks, x86_64 332 checks, 0
failures; `env -u EU4_AGENT_EVIDENCE python3.14 -m unittest tests.test_evidence
tests.test_capture tests.test_workload` 45 tests pass).

- **Capture:** `evidence:dsh-metal-woiehorz/metal-live` (library SHA-256
  `4b9119eee1df9cb94de4c78a572ee948c0ae01520ad4d97eb1e4f458f7a26159`,
  prepared association `e3b-consolidated-association`, `ops_executed: 904365`,
  `present_count: 2636`, stopped by the 120 s deadline, 0 GL traps, 0 prohibited
  GL, 0 invariant failures). It retained `checkpoint-present.bgra`
  (`c668b054e87ea92eea7de6161adc7eeeeef07ea19bfcbde0ef02f069ba77fe14`) and at
  ordinal 302 `checkpoint-present-later.bgra`
  (`e03936245d90f89527943506466c8dfde081ccdc4401220f3282a3d0f0cd2e34`,
  `later_present_index: 302`).
- **Fresh baseline check:** `checkpoint-present.bgra` (`top_left`) vs authentic
  original `dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra` (`lower_left`)
  remains `exact: true` (0 mismatched pixels/channels over 1,930,176 pixels).
- **Later-frame observation:** exact pixel comparison of
  `checkpoint-present-later.bgra` against either `checkpoint-present.bgra` or
  the authentic original frame-0 capture is `exact: false` (1,930,153 /
  1,930,176 mismatched pixels, MAE 33.682176, max channel error 255; the first
  and original frame-0 images are pixel-identical, so the later presentation
  has genuinely changed). Visual inspection of an RGBA conversion shows the EU4
  main menu with map, title logo and menu buttons; main-menu pixel equality
  against an authentic original menu frame is therefore **not** established.
- **Blocked authentic original menu capture:** prepared original GL requests
  (`.build/r16-menu-o`, `r16-menu-o3`, `r16-menu-o4`, `skip-presentations=300`)
  were refused pre-launch as settled `request_error` (`the prepared library
  differs from the operator binding`, `not_started`) for the workspace, outer
  checkout and retained snapshot observer identities. The historical original
  menu frames (`continuous-menu-readback-uwdo2rkj/menu-consecutive/frame-0-pre.bgra`
  and `frame-1-pre.bgra`) are retained under `research/` outside the admitted
  `evidence:dsh-*` diagnostic path, so they cannot be read through the current
  sandbox/admission surface. No later original GL menu capture or equal
  main-menu pixel result is claimed.
- **Reconstructed-GL menu diagnostic (2026-12-21):** Prepared gl-live request
  `.build/r16-menu-g` (`--gl-live --site present --frames 1
  --skip-presentations 300`, candidate library `.build/x86_64/libeu4-gl-live.dylib`
  SHA-256 `eeef0dd...`) acquired `evidence:dsh-gl-7b5q8dv0/gl-live`
  (operational ok/terminated/settled, library artifact SHA-256
  `eeef0dd999281e4002cd7c624364984c2614bc7e84cdab0b0fd1beea1e49e37c`,
  `submission_count: 315`). The capture observer marked the observation
  `status: "unsupported"` with reason `depth_attachment_present`, while still
  retaining `frame-0-pre.bgra` (7,720,704 bytes, 1728×1117, SHA-256
  `6e47c5a1884f734e075bff9aae36ee66a277c30295e4ef73c55f5c7a04005fef`,
  diagnostic candidate evidence only, not an exact reference). Its RGBA
  conversion shows a clean main menu.
  - `checkpoint-present-later.bgra` vs this G menu frame differs overall
    (`exact: false`, 1,799,970 / 1,930,176 pixels, MAE 24.074) mainly because
    the menu background map camera pan/zoom differs between launches.
  - Pixel-exact UI comparison shows almost all opaque UI is **identical**
    between M and G: the title/logo, top menu panel labels (`Continue Game`,
    `Lübeck - 25 January 1609`, `Single Player`, `Multiplayer`), version label,
    bottom-right icon row, `Tutorial`, and `Exit` match (several regions 0
    differing pixels). The only differing UI is the **Credits and Options
    button interiors** (contiguous x≈697–1031, y≈1060–1105; outer panel frame
    and background map corners untouched).
  - Within those two buttons the Metal interior background and white label
    glyphs are vertically inverted relative to G: the `Options` white-glyph
    mask matches vertically flipped G at IoU 0.889 (best normal alignment
    0.437); over the non-glyph background, vertical reflection about y≈1078.5
    gives MAE 8.16 / correlation 0.775 versus best unflipped alignment MAE
    20.61 / correlation 0.613. Amplified difference
    `.build/r16-menu-g/compare-bottom-diff.png` confirms only these two button
    interiors differ. This is a concrete M-specific vertical-orientation defect
    (whole button interior background plus label flipped, not generic
    later-frame texture corruption); the responsible path was subsequently
    identified as the target-backed `CTextSprite` label consumer caller
    `0x15048ba` and fixed in the shader orientation rewrite (see below and
    `_GfxDraw.md`). Because the G
    observation is `unsupported` and map camera differs, this is diagnostic
    guidance, not exact main-menu equality.
  - M capture tail events reachable through `eu4_inspect` on
    `evidence:dsh-metal-woiehorz` show each menu frame binding render targets
    `w=1728 h=1117` (targets 4/3) and `w=864 h=558` (targets 41/40) before
    `presented`; these intermediate targets are active during menu rendering.
    Paired Round-16 T1 traces of the font (`0x1472daf`), cornered-tile
    (`0x1486ad9`), and sprite (`0x14f6c1b`) UI `_GfxDraw` callers are O/G/M
    exact for `draw-cpu-state` (see `_GfxDraw.md`), so the flip likely arises in
    target-backed texture orientation or a later UI draw path rather than those
    verified CPU-state callers. Font caller `0x1470f20` invocation 1 is
    nondeterministic across authentic runs (invocation 2 is O/G/M exact at 114
    vertices); `0x1472684` produced no hits in 120 s and is not used as proof.

### Post-fix target-backed label orientation evidence (2026-12-22)

The Credits/Options inversion was caused by `renderer/metal/shader_translate.mm`
`rewrite_sampler_orientation` skipping Allman-style functions (the `{` was on
the next line), so the program-43 target-backed label fragment sampled
`tex0` without the `eu4_target_uv` vertical flip even though `flip_v` was set.
The regex now uses `\)\s*([;{])`; standalone translation emits
`tex0.sample(tex0Smplr, eu4_target_uv(param))` (see
`.build/r17-menu/diag-prog43-fixed.metal`), and `validation/live_host.mm`
checks the Allman-style flipped-MSL helper contract (arm64 329 / x86_64 333
checks, 0 failures). Clean candidate capture
`evidence:dsh-metal-1lp4u2fl/metal-live` (library SHA-256
`ead8d39493178ff5a54299cde4727ba9aa2a52dc942fd2c810521a883f5475d4`,
`build_current: true`, 884,882 ops, operational ok/settled, 120 s deadline)
retains `checkpoint-present-later.bgra` SHA-256
`7f3df071e04d67c3f43cabf122dea04c2910773e846b7e26c637bfbb87640e59`
(first frame unchanged at `c668b054...`). On upright conversion against
authentic original menu frame `dsh-capture-v2sve592/acquisition/frame-0-pre.bgra`,
both labels are upright; Credits/Options label-region MAE fell from 25.99/23.05
(pre-fix M frame) to 8.94/7.80 (clean post-fix frame), with residual glyph and
background-map-camera pixel differences. No O/G/M `draw-cpu-state` trace for
consumer caller `0x15048ba` is obtainable in the 120 s trace budget because the
caller reaches `_GfxDraw` through `CPrimitivesContainer::Render`'s tail-jump
rather than a direct `E8` call, and the fallback per-entry breakpoint scan hits
only 61/103 calls in 120 s (`dsh-trace-7n83ekzz`/`dsh-trace-oagj4qza`).
Investigation `58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444` was deferred in Window 7
recording this acquisition limit; no exact menu-frame pixel claim is made.
The direct-call producer half at caller `0x146f6a1` invocation 6 (168×63
`CBitmapFont::RenderToTexture` target) is O/G/M exact for `draw-cpu-state`
(O `dsh-trace-lzrlsj9y`, G `dsh-trace-fdk5hz8a`, M `dsh-trace-yf6e5s03`,
comparisons `635b4cb8...`/`399b05c5...`/`a31ea9ef...`; see `_GfxDraw.md`).

### Window 8 main-menu residual localization (2026-12-22)

Direct upright RGB comparison between authentic original GL
`dsh-capture-v2sve592/acquisition/frame-0-pre.bgra` (bottom-up BGRA, flipped +
BGR→RGB) and clean post-fix exclusive Metal
`dsh-metal-1lp4u2fl/metal-live/checkpoint-present-later.bgra` (top-down BGRA,
BGR→RGB only) isolates the residual main-menu UI discrepancy (full-frame RGB
MAE `14.29`, dominated outside UI by map animation/camera phase):
- **Plain-font bottom-bar buttons are pixel-exact:** in the glyph band
  `y=1064..1094`, `Tutorial` (`x=528..695`, 420 bright pixels `>170`) and
  `Exit` (`x=1032..1199`, 267 bright pixels) have **IoU `1.000`** and **MAE
  `0.000`** between O and M.
- **Deterministic 1-px downward shift on Credits+Options top-border strip:**
  for `x=696..1031` (width 336 = two 168-px button cells) and `y=1052..1062`,
  unshifted O vs M MAE is `46.152` (max `202`), whereas shifted
  `M[y] - O[y-1]` MAE drops to **`0.008`** (max `1`). Left/right cap columns
  and rows `>=1064` align unshifted. Static research confirms
  `CBitmapFont::RenderToTexture` (`0x146d900`) renders glyphs only into the
  168×63 targets (no background copy), `_GfxGetRenderType` returns `2` in both
  O and M, and `CCorneredTileSpriteType::Render` (`0x1486ad9`) does not appear
  in the menu draw probe.
- **Target-backed glyph intensity/antialiasing residual:** in `y=1064..1094`,
  `Credits` (`x=696..863`) has bright-pixel count O `331` vs M `317`, IoU
  `0.917`, MAE `4.358`; `Options` (`x=864..1031`) has O `372` vs M `352`, IoU
  `0.910`, MAE `4.741`.
- **Diagnostic draw capture retained in candidate scratch:** Window 8 ran
  exploratory diagnostic captures `dsh-metal-1ubebc34/metal-live` (1,107,474
  ops, 3,213 presents, operational ok, `stopping_reason: "deadline"`) and
  `dsh-metal-6ycqawo3/metal-live` (1,147,211 ops, 3,327 presents; flushed
  `.build/r17-menu/diag-draws.txt` with 19 translated programs + 256-draw UI
  tail in the candidate workspace before aborting on the `_probe_loop`
  clipped-timeout bug `process exceeded 0.0188307500211522s`). Temporary
  diagnostic code in `renderer/metal/backend.mm` was excluded from
  `redevelopment` and cleaned from the candidate; root-cause analysis of
  `.build/r17-menu/diag-draws.txt` remains open.


### Cumulative G acceptance diagnostic stopped at original splash (2026-12-23)

The short operator-authorized diagnostic used integration revision
`1248a7893bbafdb3086cdaecd48f573bda50848c` and clean persistent candidate
`67cd04997f077db3dd11c0238e955d648ace68d6`. The bound G build had SHA-256
`733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7`.
The original GL observer had SHA-256
`1ec1409b5fc81f7afa6426815c88b59a4d0fc065b2bcfca0ad0208952116bc54`.

The first original run (`frames: 1`, after the SDL presentation) retained
`dsh-capture-eb1syoi0/acquisition`. The observer recorded a 1728×1117 BGRA
pre-swap image at four samples and an unavailable replay projection. Its
frame digest `69d41a8870679dcb3158bd3f3fad2f4afff11106e45990ab9a3ffc0f5dcc7670`
matches the retained historical engine splash `dsh-capture-jl8vap8q`.
The launch receipt recorded verified background placement and no observed
foreground activation. After the observation, the owner requested SIGTERM.
The process did not exit within the existing five-second grace and the owner
used SIGKILL. Reaping and byte-for-byte settings restoration were confirmed.
The verifier rejected the acquisition for its exit outcome, so the matching
artifact digests receive no O/O reproducibility credit.

The diagnostic stopped at that operational failure. The second O run,
individual-site G, cumulative G and the dispatch traces remain outstanding.
The earlier splash run also required owner SIGKILL at this boundary. A
subsequent separately authorized diagnostic can target a reproducible later
presentation with a verified shutdown, or investigate the early shutdown
under the existing safeguards.


### Later-presentation cumulative G diagnostic (2026-12-23)

The second short operator-authorized window used the same integration revision
`1248a7893bbafdb3086cdaecd48f573bda50848c`, clean candidate `67cd049`,
original observer and G artifact as the preceding splash diagnostic. Each
frame request selected `frames: 1, skip_presentations: 300`. The observer
reported anchor 301 and retained a 1728×1117, four-sample, lower-left BGRA8
pre-swap image in each run. All four capture processes exited at zero after
the owner's termination request. The two traces also settled cleanly.
Background containment and settings restoration passed. EU4 sometimes
normalized the unrelated `graceful_exit` entry. The final settings digest
matched the final restoration receipt.

| Mode | Retained acquisition | Frame SHA-256 prefix | Replay projection |
| --- | --- | --- | --- |
| O, first run | `dsh-capture-v9_wt5is/acquisition` | `3497b64e1c90` | Unavailable |
| O, repeat | `dsh-capture-v5ks3mef/acquisition` | `f62ac953e025` | Prefix |
| G, `present` only | `dsh-gl-bk9q50cm/gl-live` | `cb958e533934` | Prefix |
| G, `all` | `dsh-gl-067rwvip/gl-live` | `68436d2952b6` | Prefix |

The observer reported `depth_attachment_present` in all four cases. The
reviewed comparator still admitted the framebuffer bytes. The first G
acquisition retained only the `present` patch in its installation record.
The cumulative acquisition retained all 25 entries. Separate authenticated
`site: "all"` traces observed invocation 1 of both replacements and their
returns with an independently decoded jump to each replacement.

| Entry | Trace | Observation SHA-256 |
| --- | --- | --- |
| `_GfxPresent` | `dsh-trace-rk5vqfie` | `1ab3bf081e5885496646f29e3d9e2ea8a66fbf4731b5f357d41f163defd9ebd4` |
| `_GfxDraw` | `dsh-trace-odf_n7e6` | `b856c50fcfd51f4f585fd9b46955ca92556d8a53d1c3918d305b31a3e0b7c685` |

The reviewed comparison found 1,878,183 differing pixels out of 1,930,176 in
O/O. The first O frame still showed loading logos and a tip. The repeat O and
both G frames had progressed beyond that overlay. The first O frame differed
from `present`-only G at 1,863,761 pixels and from cumulative G at 1,867,429.
Against the repeat O, the counts were 1,710,536 and 1,608,735 respectively.
The previously documented bottom-bar label regions also differed in O/O, so
they do not supply a deterministic region at this boundary. These comparisons
demonstrate the reviewed capture and comparison path and expose variation in
startup timing. They provide no reconstruction discrepancy or equivalence
verdict. The next comparison needs two authentic O observations at a common
rendering state with a reproducible frame or explicitly scoped region, followed
by G at that same state.


### Reproducible main-menu button regions under cumulative G (2026-12-23)

A third bounded diagnostic used the same committed integration, clean candidate
and admitted G and observer binaries. It selected `frames: 1,
skip_presentations: 900` and declared the four existing 168×31 menu-button
label bands before running. Both independent O acquisitions matched the
historical main-menu reference in all four bands. Their new O/O comparison
established exact RGBA8 repeatability in those bands. All three acquisitions
reached anchor 901, recorded 1728×1117 pre-swap BGRA8 at four samples and
settled with the process reaped at exit zero and original settings restored
byte for byte. `depth_attachment_present` prevented replay projection.

| Configuration | Retained acquisition | Frame SHA-256 |
| --- | --- | --- |
| O | `dsh-capture-i8r7ynne/acquisition` | `b1669b2b9b222a9ac0f7da012fffc93ecb2f0333bd5c353e28ebb985b54c34c8` |
| O repeat | `dsh-capture-chob_imu/acquisition` | `c1b9d4fa21a50ff22345e78e752889fa597894540596f48acdff07c58867d5b3` |
| G, `all` | `dsh-gl-nligsrcy/gl-live` | `3038057e84846d2d38bfc55a4137bbe8dc7c3673e0086c83c16cf471f92b33dc` |

The reviewed worker (`tools/compare.py --reviewed-frames
1248a7893bbafdb3086cdaecd48f573bda50848c`) admitted all three retained
`frame-0-pre.bgra` files through `tools.capture.verified_frame` and produced
the full-frame comparison counts below. Because `tools/compare.py` intentionally
compares complete authenticated framebuffers without region cropping, the
region counts below were derived offline directly from the same verified bytes:
verify each `frame-0-pre.bgra` has exact length `7,720,704` bytes
(`1728 × 1117 × 4`) and matches its admitted SHA-256 above; decode it using the
same conversion as `tools.compare.canonical_pixels(..., width=1728, height=1117,
layout="BGRA8", origin="lower_left")` (reshape row-major `uint8` as
`(1117, 1728, 4)`, permute channels `[2, 1, 0, 3]` from `BGRA8` to `RGBA8`, and
reverse rows `[::-1]` from OpenGL `lower_left` origin to `top_left` coordinates
with `y = 0` at the top); extract each region with inclusive top-left bounds
`pixels[y0:y1+1, x0:x1+1, :]`; and count pixels where any of the four `RGBA8`
channels differs (`(a != b).any(axis=2)`, zero tolerance including alpha) across
all three pairs (`O` vs `O repeat`, `O` vs `G`, and `O repeat` vs `G`).

Cumulative G matched both O images in every declared region, **0 mismatches
across 20,832 pixels including alpha** (`1.08%` of the `1,930,176`-pixel
framebuffer). Coordinates below are top-left with inclusive endpoints.

| Region | x | y | O/O mismatches | O/G mismatches against either O |
| --- | --- | --- | ---: | ---: |
| Tutorial | 528–695 | 1064–1094 | 0 / 5,208 | 0 / 5,208 |
| Credits | 696–863 | 1064–1094 | 0 / 5,208 | 0 / 5,208 |
| Options | 864–1031 | 1064–1094 | 0 / 5,208 | 0 / 5,208 |
| Exit | 1032–1199 | 1064–1094 | 0 / 5,208 | 0 / 5,208 |

Using the same offline extraction and exact four-channel comparison, a
supplementary check of the previously documented Credits/Options top strip
(`x` 696–1031, `y` 1052–1062) matched for all three pairs at 0 / 3,696 pixels
(`24,528 / 1,930,176` pixels, `1.27%`, combined with the four declared bands).
The G frame retained all 25 installed slots. Its admitted library digest and
installation list match the earlier authenticated `_GfxPresent` and `_GfxDraw`
traces. Those traces demonstrate invocation of the two entries in separate
executions.

Full-frame O/O differed at 1,067,623 / 1,930,176 pixels. The two full-frame
O/G counts were 1,353,696 and 1,319,516. The exact conclusion applies only to
the scoped main-menu regions above. Broader reproducible menu regions,
full-frame rendering, other engine effects and independent qualification require
their own evidence.

Tooling acceptance boundary at `1248a789`:

- **Authentic EU4 capture, trace and reviewed comparison acceptance:**
  established by these three diagnostic windows on the pinned EU4 binary —
  operational rejection on owner-SIGKILL splash exit (`dsh-capture-eb1syoi0`),
  clean exit-0 anchor-301 single-site (`present`) and cumulative (`all`,
  25-slot) captures, separate authenticated cumulative `_GfxPresent`
  (`dsh-trace-rk5vqfie`) and `_GfxDraw` (`dsh-trace-odf_n7e6`) dispatch traces,
  reviewed full-frame admission despite `depth_attachment_present`, and
  anchor-901 O/O repeatability and exact O/G RGBA8 agreement in the scoped
  menu regions above.
- **Native fixture-based refusal and admission controls:** verified offline (not
  inside EU4) by native fixture controls on `eu4-trace-host` +
  `libeu4-trace-fixture.dylib` — paired with `libeu4-gl-capture.dylib` for
  capture refusal in `tests/test_capture.py`
  (`CaptureRoleRoutingTests.test_native_g_refusal_before_frame_with_real_process_settlement`)
  and with the LLDB observer for trace refusal in `tests/test_trace.py`
  (`NativeObserverTests.test_native_g_refusal_reaches_natural_exit`) — plus
  retained-artifact and routing unit controls in `tests/test_trace.py`
  (`ProducerVerifierTests.test_retained_g_refusal_requires_mode_dispatch_exit_and_restoration`),
  `tests/test_capture.py`
  (`CaptureRoleRoutingTests.test_reviewed_frames_admit_unsupported_projection_and_detect_difference`)
  and `dsh/plugin/tests/integration.test.js` (`retained framebuffer comparisons
  use the bound integration worker`).
- **Authentic EU4 reconstruction refusal behavior:** not yet observed inside
  EU4 because the tested anchor-301 and anchor-901 runs did not encounter a
  `eu4_gl_live_refuse_domain` boundary; record and verify authentic EU4 refusal
  settlement separately if and when a live EU4 run triggers one.


### Extended reproducible main-menu regions under cumulative G (2026-12-24)

Question on extended reproducible main-menu regions under cumulative G:
retained anchor-901 O (`dsh-capture-i8r7ynne/acquisition`,
SHA-256 `b1669b2b…34c8`), O repeat (`dsh-capture-chob_imu/acquisition`,
`c1b9d4fa…d5b3`) and cumulative G `site=all`
(`dsh-gl-nligsrcy/gl-live`, `3038057e…33dc`) were re-read offline from their
verified 7,720,704-byte `frame-0-pre.bgra` files. Using the same canonical
decoding as the prior section (reshape `(1117,1728,4)`, permute `[2,1,0,3]`,
reverse rows to top-left coordinates), four disjoint maximal axis-aligned
static bottom-UI interiors were measured with zero-tolerance four-channel
inclusive comparison across all three pairs (`O/O`, `O/G` and `O repeat/G`).
All four are **0 mismatches including alpha** in every pair:

| Region | x | y | Pixels | O/O | O/G | O repeat/G |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Central menu upper panel interior | 643–1040 | 898–1042 | 57,710 | 0 | 0 | 0 |
| Central menu lower/button panel interior | 539–1191 | 1043–1114 | 47,016 | 0 | 0 | 0 |
| Bottom-left version label interior | 216–410 | 1049–1114 | 12,870 | 0 | 0 | 0 |
| Bottom-right icon bar interior | 1323–1679 | 1048–1111 | 22,848 | 0 | 0 | 0 |

The four new regions total **140,444 pixels (`7.276%` of 1,930,176)**. Combined
with the previously declared label bands and top strip (which remain exact as
documented above), the distinct replicated/compared exact area is **141,033
pixels (`7.307%`)**; the remaining frame is not claimed exact and O/O
full-frame still differs at 1,067,623 pixels. These are offline region
measurements from the retained verified frame bytes, not a new capture or
independent qualification; the progress question is deferred on the absence of
a reviewed trace comparator for frame-region exactness. Frame hashes,
full-frame counts and the reviewed framebuffer admission remain those of the
prior section.

### O-only stable-pixel mask evaluation across retained runs (2026-12-24)

Rather than incrementally selecting rectangular UI crops, cumulative O/G
validation now derives the repeatable comparison domain strictly from repeated
authentic O runs without inspecting G, then evaluates cumulative G (and an
independent leave-one-out O control) across that entire mask. Evaluated offline
over the verified anchor-901 `1728×1117` framebuffers of four retained O runs
(`O1=dsh-capture-i8r7ynne`, `O2=dsh-capture-chob_imu`, `O3=dsh-capture-sakoqgqn`,
`O4=dsh-capture-wmqm7sic`) and three cumulative G `site="all"` runs
(`G1=dsh-gl-nligsrcy`, `G2=dsh-gl-c87doqm2`, `G3=dsh-gl-b_oyit9c`):

| O-only stable mask | Mask pixels (% of frame) | Candidate evaluated | Exact pixels | Mismatches | Exact share |
| --- | ---: | --- | ---: | ---: | ---: |
| `O1 == O2` (2 O runs) | 862,553 (44.69%) | `G1` | 468,546 | 394,007 | 54.32% |
| `O1 == O2 == O3` (3 O runs) | 344,832 (17.87%) | **`O4` (leave-one-out control)** | 318,119 | 26,713 | **92.25%** |
| `O1 == O2 == O3` (3 O runs) | 344,832 (17.87%) | `G1` | 319,767 | 25,065 | **92.73%** |
| `O1 == O2 == O3` (3 O runs) | 344,832 (17.87%) | `G2` | 310,318 | 34,514 | 89.99% |
| `O1 == O2 == O3` (3 O runs) | 344,832 (17.87%) | `G3` | 326,375 | 18,457 | **94.65%** |
| `O1 == O2 == O3 == O4` (4 O runs) | 318,119 (16.48%) | `G1` | 313,014 | 5,105 | **98.40%** |
| `O1 == O2 == O3 == O4` (4 O runs) | 318,119 (16.48%) | `G3` | 309,467 | 8,652 | **97.28%** |

Two O runs still include ~518k animated-map coincidences; three O runs narrow
the O-only mask to `344,832` pixels (`17.87%`), where cumulative G (`89.99%`–
`94.65%`) tracks the O-only domain as closely as the unseen fourth O run
(`92.25%`). On the 4-run O-only mask (`318,119` px, `16.48%`), bottom-UI rows
`y=898..1116` reach `170,134 / 170,400` exact (`99.84%`). Intersecting the 4-run O-stable and 3-run G-stable sets yields `286,494`
pixels (`14.84%`), of which **286,310 pixels (`14.83%` of the frame)** match
identically across all seven runs (the remaining 184 are isolated ±1–2 RGB
animated map/cloud pixels with 0 alpha mismatches); because that 7-run
intersection depends on G repeatability, it is descriptive evidence only and
does not replace the independently determined O-only acceptance domain. These
are offline diagnostics over retained development captures, not independent
qualification and not a full-frame O/G equality claim.

### Complete authentic 2-frame OpenGL capture and replay (`af34bcb6`, 2026-12-24)

PR #376 (`c245449a` → R1–R4 `2481bd4b` → R5–R6 `af34bcb6`) extended the shared
OpenGL/Metal canonical workload infrastructure (`renderer/workload.{h,mm}`,
`renderer/draw_semantics.h`, `renderer/adapter.h`, `tools/workload_view.py`,
`renderer/gl/backend.c`, `renderer/metal/backend.mm`, `renderer/adapter_gl.mm`,
`tools/capture/*`, `tools/capture.py`) to capture, verify and replay complete
authentic EU4 main-menu frames without launching EU4 again.

#### Empirical authentic main-menu rendering profile

Observed across two consecutive anchor-901 frames (`frames: 2,
skip_presentations: 900`, 655 canonical operations = 18 clears, 633 draws, 2
`glCopyTexSubImage2D` resolves, 2 `EU4_OP_FRAME` boundaries):

- **7 targets** (no shared depth renderbuffers): 4× MSAA `RGBA8` + `D32` + `S8`
  default drawable (`1728×1117`, `drawable: true`), `RGB8` + `D32` (`1728×1117`),
  `R32F` + `D32` (`2048×2048`), `RGBA8` + `D32` (`1728×1117`), `RGBA8`
  (`1728×1117`), and two `RGBA8` bloom targets (`864×558`). All 18 clears carry
  full-target scissor boxes with masks `0x4000`, `0x4100` and `0x4500`; no
  target invents synthetic initial contents.
- **67 textures, 17 programs, 1,614 resources:** `DXT1/3/5`, `RGBA8`, `RGB8`,
  `LUMINANCE8` (`EU4_LAYOUT_L8`, 1-byte `GL_LUMINANCE` readback/upload to avoid
  GL 2.1 `R+G+B` channel summation), multi-level mipmap chains, an 11-level
  `DXT1` cube map, and one standalone `1728×1117 RGBA8` texture resolved from
  the 4× MSAA drawable each frame via `EU4_OP_TRANSFER` (`glCopyTexSubImage2D`)
  and sampled by bloom and post-process composite passes.
- **Independent drawable geometry witness:** `kCGLCPSurfaceBackingSize` reports
  `0×0` on EU4's default drawable; `tools/capture/gl_interpose.mm` records an
  independent Cocoa content-view backing witness (`surface`) cross-checked by
  `tools/capture.py` against `launch-receipt.json` `window_probes`, while still
  refusing the `GL_VIEWPORT`-based `view_region` fallback for replay admission.
- **Apple Silicon `FBO 0` vs offscreen-FBO fidelity finding:** replaying the
  4× MSAA drawable target into an offscreen 4× MSAA FBO diverged on
  `741,239 / 1,930,176` pixels (`38.40%`), including a 1-row `GL_NEAREST`
  tie-breaking flip on Credits/Options (`v * 63 = k.0`) and 3D `dFdy`/sample
  shifts across water, rivers and terrain, because macOS Metal-backed OpenGL
  renders `FBO 0` top-down whereas offscreen FBOs render bottom-up. Opening an
  invisible, non-activating `NSOpenGLView` default framebuffer (`FBO 0`,
  `GL_BACK`, with `kCGLCESurfaceBackingSize`) in `renderer/adapter_gl.mm`
  strictly when a workload declares `drawable: true` (keeping pure headless CGL
  for all offscreen workloads) eliminated every mismatch on both `x86_64` and
  `arm64`.
- **Review hardening R1–R6 (`2481bd4b` → `af34bcb6`):**
  - *R1:* Cross-submission color/depth/stencil native attachment identity
    continuity across draws, clears, transfer sources/destinations, and
    presentations, renderbuffer storage/delete lifecycle interposition, and
    Python verifier parity (`drawable`, `color_bits`, depth/stencil RB identity
    and sharing refusal).
  - *R2:* Provenance-driven texture reuse refusing unrepresented opaque
    mutations (nonzero mip levels, cube-map faces, PBO/null uploads, compressed
    subimages, mipmap generation) and refusing CPU subimage updates after GPU
    transfers so GPU-produced pixels cannot be smuggled into the workload as
    `texture_update`.
  - *R3:* Unconditional `ensure_target_initialized()` on both source and
    destination before blits via shared `encode_target_color_copy()` in both
    `execute_transfer()` and `metal_incremental_resolve_texture()`.
  - *R4:* Shared ordered observation definedness admission integrated into
    `eu4_workload_check_observations()` / `eu4_observation_schedule_check()`
    (with `Eu4Observation` / `Eu4ObservationSchedule` consolidated directly
    into `renderer/workload.h`, eliminating schedule copying/allocation) so
    both OpenGL and Metal reject observations of undefined color attachments
    before initialization or across frame boundaries before re-initialization.
  - *R5:* Routes `glCopyTexImage2D()` through `CAP_UNSUPPORTED`
    (`copy_tex_image_unrepresented`) while forwarding unchanged so a first-use
    GPU copy into an unobserved texture can never be retained as initial CPU
    texture data; refuses `GL_GENERATE_MIPMAP` on `glCopyTexSubImage2D`
    destinations (`copy_destination_generate_mipmap_unsupported`); rejects
    unrepresented submission kinds in `tools/capture.py`.
  - *R6:* Enforces internal attachment-witness invariants in `tools/capture.py`
    (valid type, positive precision, format, and renderbuffer identity for
    present offscreen depth/stencil attachments; consistent zero-valued
    properties for absent attachments; required precision fields on newly
    admitted configurations while preserving historical no-depth baseline
    admission).

#### Acceptance Gates A–I on clean final build `af34bcb6`

All live captures used isolated `tools/live_session.py` / `tools/capture.py`
execution on `EU4 Test` (`1920×1200`, HiDPI off, `1728×1117` windowed, 27 px
margin, focus guard enabled), settled at process exit with display settings
restored, and verified `ok: true, status: "complete", current.ok: true,
worktree_dirty: false, build_current: true`. Replay used `tools.replay`
(`eu4-gl-host`, trusted `gl_observer.mm` active) and exact
`tools.compare.compare_observations`. Previously retained `2481bd4b` O and G
workloads (`dsh-capture-sakoqgqn`, `dsh-gl-c87doqm2`) also passed the hardened
R6 verifier (`ok: true`) and replayed at **0 / 1,930,176** mismatches on both
architectures alongside the fresh `af34bcb6` captures below.

| Gate | Retained acquisition | Observation / Workload SHA-256 | Observations compared (SHA-256) | `x86_64` GL | `arm64` GL |
| --- | --- | --- | --- | ---: | ---: |
| **A (Baseline)** | `dsh-capture-rp_erqh0/acquisition` (3 ops, offscreen) | `a2310b37...` / `f9a6713accbe8f72601bb8e80e63f7a3db65ea05d20d22e47c24990891e95e21` | op 2 target 1 (`864×558`, `58c1070d7bc868457701af34dcd96c14564da35f86884c42daf5857fa6563616`) | **0 / 482,112** | **0 / 482,112** |
| **B, C, E (Auth O, 2 frames)** | `dsh-capture-wmqm7sic/acquisition` (655 ops) | `227dbcef...` / `8e4832a6b131aefc89ba56abb200c7311eb16fd0f9ccc1b15f3baad28309cba0` | op 325 (`31c24911fa0c8b56a6537cfd420fa24960e33e42f8e3e65d2b300e627f87e75c`), op 653 (`64003b8824716415b3d7a7aef5a745b7e0ff8c23cdc3d5272e309d08671d26a5`) | **0 / 1,930,176** (F0), **0 / 1,930,176** (F1) | **0 / 1,930,176** (F0), **0 / 1,930,176** (F1) |
| **D, E (Cumul. G `all`, 2 frames)** | `dsh-gl-b_oyit9c/gl-live` (655 ops, 25/25 slots, lib `733addd7...`) | `54fcabc2...` / `3a288453b450247eaa4f89d0c1a5b77fc5cbb5abd76230deb9462ccd677b4182` | op 325 (`c2bf37c98b52562827360c3b1aa021028062dcbaa0ed1eedde93f7ebb01b929a`), op 653 (`7ea05803db70490ad0750a9ff42bf064d4f705d918d435dab983be448da028b8`) | **0 / 1,930,176** (F0), **0 / 1,930,176** (F1) | **0 / 1,930,176** (F0), **0 / 1,930,176** (F1) |

- **Gate E (Determinism):** two independent `eu4-gl-host` replays of each
  immutable workload (baseline, prior `2481bd4b` O/G, and fresh `af34bcb6` O/G)
  on both `x86_64` and `arm64` produced bit-identical observation SHA-256
  digests (`run 1 == run 2`) on all frames.
- **Gate F (Metal):** existing exact Metal replay cases, shared R3/R4 GL/Metal
  fixtures, `eu4-live-host` (`341/341` `arm64`, `345/345` `x86_64`), and
  `tests/test_qualification.py` (`14/14` unskipped) pass on `af34bcb6`; both
  new 655-op O and cumulative G shared workloads load and validate cleanly on
  `eu4-metal-host` (`arm64` and `x86_64`) and return precise `EU4_UNSUPPORTED`
  (`exit_code: 3`, `"no Metal program matches this shader identity pair"`).
- **Gate G (Causal integrity):** on scratch copies of authentic O
  (`dsh-capture-wmqm7sic/acquisition`), omitting frame-0 resolve transfer op
  `285` diverges on **1,555,383 / 1,930,176** frame-0 pixels (`80.58%`), and
  omitting the final frame-0 draw diverges on **630 / 1,930,176** frame-0
  pixels; synthetic GPU-transfer, producer-draw, depth-draw, and buffer-update
  omission controls also diverge as expected.
- **Gates H & I:** all R1–R6 corrective regression controls pass (`99/99`
  Python tests on `arm64`, `55/55` rendering/workload tests on `x86_64`,
  `31/31` DSH integration tests); source census is `H_t = 62,999 / 63,000 LOC`
  (`0` net LOC in the R5–R6 pass, temporary overlap `0`), `M_t = 13,001 LOC`
  (informational), `C_t = 76,000 LOC`.
- **Scientific scope & qualification status:** Gate C compares replayed O
  against that same O execution's captured framebuffers; Gate D compares
  replayed cumulative G against that same G execution's captured framebuffers.
  This establishes faithful offline capture and bit-exact OpenGL replay of both
  executions across two consecutive frames, not full-frame O/G engine
  equivalence between independent launches. These retained captures remain
  development evidence until independently qualified on a reviewed validator
  revision.

### Native Metal replay of the complete authentic two-frame workload (2026-12-24)

The exclusive Metal host now translates and executes all 17 programs and all
655 canonical operations (633 draws, 2 submissions) of the complete authentic
two-frame workload `evidence:dsh-capture-wmqm7sic/acquisition`. This closes the
previous translation refusal on programs 8/9 (overload-aware uniform-prefix
reachability; see
`../shaders/_GfxLinkShader.md#overload-aware-reachability-for-uniform-prefix-admission-2026-12-24`)
and the Metal backend capability gaps encountered in order during replay:

- **4x MSAA render targets and resolve:** the default drawable target-1
  (`1728x1117`, `RGBA8`, samples=4, `D32`+`S8`) allocates multisample
  color/depth/stencil textures with a private single-sample resolve cache;
  pipelines carry `rasterSampleCount`; observations/readback and transfers
  resolve with `MTLStoreActionStoreAndMultisampleResolve`; sample counts other
  than 1 or 4 remain refused.
- **Resolve-to-standalone texture copy:** the two `EU4_OP_TRANSFER` resolves
  from target-1 into standalone `RGBA8` texture-37 (`1728x1117`) execute via a
  fullscreen copy render pass (`kCopyShaderSource`) with vertically flipped UV
  to preserve GL `glCopyTexSubImage2D` row orientation. The destination texture
  receives `MTLTextureUsageRenderTarget` for renderable formats.
- **Compressed mip boundaries:** Metal accepts BC1/BC3/BC2 chains whose derived
  low mip levels are smaller than a 4x4 block (verified natively for 11x4, 5x2
  and 2x1 with block-rounded row strides); admission now requires alignment
  only on the compressed base level.
- **Captured sampled formats:** `GL_RGB8` (`0x8051`) four-byte captured rows map
  to `RGBA8Unorm`/`BGRA8Unorm` by declared layout; `GL_LUMINANCE8` (`0x8040`,
  `EU4_LAYOUT_L8`) is expanded at upload to `RGBA8Unorm` as `(L,L,L,255)`,
  matching GL luminance sampling. The L8 texture is the 5632x2048 driver
  texture sampled by programs 5/6.

Replay command and evidence:

- `eu4_replay backend metal input evidence:dsh-capture-wmqm7sic/acquisition
  program .build/translate-auth-2frame-v2/program.json out
  .build/metal-auth-2frame-v5 observations ["325:1","653:1"]` completed with
  `exit_code: 0`, `prepared: true`, `submissions: 2` on arm64 host
  `9eeb87dc0f4c1aaf29f2aa96e74b7ddbc75112c37d2ce1f7e59a4e6819fb2fd1`
  (x86_64 host `d0b873f3…`). Observation manifest SHA-256
  `03c96914f972efda1c4fd444b149ea501f2c4096b171d6ab0f48c5e4e93bdf28`;
  candidate frame payloads `9052e441…` (op 325) and `77626e1c…` (op 653).
- G control replay under the same 655-op workload
  (`.build/gl-auth-2frame-v5`) reproduces both retained O frames exactly
  (`0 / 1,930,176` each; op 325 `31c24911…`, op 653 `64003b88…`), confirming
  the capture/replay reference and the comparison domain. An intermediate
  observation schedule (`.build/metal-auth-obs8-v6` vs
  `.build/gl-auth-2frame-v5`, ops `1:0, 7:1, 14:1, 20:1, 285:1, 291:1,
  325:1, 653:1`) localizes the Metal divergence.

Metal vs G/O exact comparison (saved offline readings, not qualification):

| Observation | Differing pixels | MAE | Max channel error | Alpha mismatches |
| --- | ---: | ---: | ---: | ---: |
| op 1 target 0 (program 0, offscreen RGB8 base) | 32 | 0.0000043 | 1 | 0 |
| op 7 target 1 (clear) | 0 | 0 | 0 | 0 |
| op 14 target 1 (program 3) | 12 | 0.0000016 | 1 | 0 |
| op 20 target 1 (first program 4 terrain draw) | 11,061 | 0.002496 | 79 | 0 |
| op 285 target 1 (before UI overlay) | 938,999 | 1.046429 | 74 | 9 |
| op 291 target 1 (after composite) | 961,131 | 0.881303 | 47 | 0 |
| op 325 target 1 (frame 0 final) | 841,875 | 0.744107 | 47 | 516 |
| op 653 target 1 (frame 1 final) | 842,266 | 0.739799 | 63 | 516 |

The final frame error is dominated by small differences across the rendered map
(op 325 histogram: 243,564 px at 1, 190,023 at 2, 132,196 at 3, 89,809 at 4,
and 7,297 at >=12), while large errors are sparse (op 20 has 136 px >=8 with
max 79). Static UI regions remain nearly or exactly identical: top strip
0/3,696, version label 0/12,870, bottom-right bar 0/22,848, central lower panel
10/47,016 (max 1), central upper panel 372/57,710 (max 1). Together with op 7
exact and the fact that op 1 already has 32 single-level differences in
single-sample RGB8 target 0, this points to small legacy-GL vs Metal texture
filtering/blending rounding differences that accumulate across the 503
overlapping program-4 terrain draws, plus sparse MSAA sample-pattern/raster
edge differences on high-contrast geometry. It is not a missing-resource or
translation failure.

**Cumulative G replay on Metal and TwoDiff UV-mirror refinement (2026-12-24):**
Replaying the independently captured two-frame cumulative G workload
`evidence:dsh-gl-b_oyit9c/gl-live` through the shared Metal translator and
rebuilt `arm64/eu4-metal-host` (`9a03ec6d…`, `program.json` `89775ed7…`, using
the Knuth `TwoDiff` + IEEE-754 1-ULP target-backed mirror; see
`../draw/_GfxDraw.md`) likewise translates all 17/17 programs and executes all
655/655 operations in 2 submissions (`exit_code: 0`), improving over the prior
`1e-6` constant on both captures:

| Shared 655-op capture | Frame 0 (op 325) differing px | Frame 0 MAE / max / alpha | Frame 1 (op 653) differing px | Frame 1 MAE / max / alpha | Δ px vs `1e-6` (F0 / F1) |
| --- | ---: | --- | ---: | --- | ---: |
| Authentic O (`dsh-capture-wmqm7sic/acquisition`) | 841,798 (cand `474a2786…`) | 0.744096 / 47 / 516 | 842,181 (cand `16c38ec7…`) | 0.739781 / 63 / 516 | −77 / −85 |
| Cumulative G (`dsh-gl-b_oyit9c/gl-live`) | 842,310 (cand `dce8d827…`) | 0.739382 / 51 / 516 | 844,605 (cand `f116963e…`) | 0.743138 / 59 / 516 | −117 / −83 |

Metal replay of cumulative G matches the error profile of authentic O closely
within this main-menu situation (still non-exact; development evidence, not
qualification, and does not by itself prove all remaining differences are
unavoidable GPU precision differences).

**Claim boundary and next comparison:** the complete authentic two-frame
workload is now translated and executes exclusively on Metal with all 655
operations, but the Metal images are **not exact** against O/G. No full-frame
exactness or O/G/M equivalence is claimed. Active investigation `4fad7ba3`
(question: overload prefix admission and exact Metal replay) is deferred on
this documented GPU precision limit rather than advanced; next comparison
would isolate op 1 (single-sample BC1/RGB8 filtering, 32 px +/-1) and the op 20
sparse edge pixels under a controlled synthetic sampler/raster fixture to
separate GL dithering/fixed-point filtering from MSAA sample pattern before
further backend changes. Updated Metal backend controls: `tests.test_rendering`
Gate F now proves 4x MSAA transfer resolve on both GL and Metal and refuses
sample count 8; `tests.test_trace` + `tests.test_shader_translation` pass
(155 tests, 10 skipped); `eu4-live-host` passes arm64 341/0 and x86_64 345/0
(lib `4ca59a9d97249afd20fb6f0531e8faa7a9b1694414c5715bd960ceb94560086f`),
and both `eu4-direct-workload --engine-draw-unit` controls exit 0. The full
`tests.test_rendering` run has 10 pre-existing environment errors from the
sandbox-unreadable external `/Users/fabian/eu4-science/workloads/sprite/input`
fixture; no assertion failures occur in the accessible tests.

### Isolation of the native Metal authentic-replay residual (2026-12-24)

Follow-up diagnostic on the deferred replay-exactness question (new active
question `e0235c0c-ff5d-4cb8-94b3-f5df6bb89594`, scope entry `0x15eb884`,
caller `0x1511f76`, effects `metal-workload-replay-exactness` and
`metal-replay-filtering-precision`). Scratch fixtures are derived from the
authentic workload's unchanged blobs and shader and are diagnostic only, not
retained admission or qualification evidence.

**Single-draw isolation (`op0` clear + `op1` program-0 draw into single-sample
RGB8 target 0):** `.build/diag-op1` (translated by `eu4_translate` into
`.build/diag-op1-program`) reproduces the full replay's earliest divergence
exactly: GL vs Metal **32 differing pixels, max 1**, extent `x=0..251,
y=538..1083` (manifest comparison candidate `35cbef3c…`, reference
`a3fb0d89…`). Diagnostic variants on the same fixture, each replayed GL and
Metal and compared exactly:

| Op1 sampler/state variant | Differing pixels | Max error | Extent |
| --- | ---: | ---: | --- |
| Captured samplers (linear/mipmap + anisotropy 4) | 32 | 1 | x0..251, y538..1083 |
| All three anisotropy 1 | 30 | 1 | x0..251, y538..1083 |
| `texture-0` + `texture-1` nearest (texture-2 untouched) | 26 | 3 | x0..257, y538..1068 |
| All three nearest + anisotropy 1 | 16 | 3 | x16..257, y569..1068 |
| Captured samplers, `gl_state.dither=false` | 32 | 1 | x0..251, y538..1083 |

The dither-disabled result is byte-identical to captured-dither, ruling out
GL dithering. Removing anisotropy/filtering reduces the count from 32 to 16
but leaves 16 single-sample, nearest-filtered pixels whose colors differ by up
to 3, consistent with legacy-GL vs Metal vertex interpolation and nearest
texel-boundary tie precision rather than a format/upload error.

**MSAA separation on the complete workload:** `.build/diag-full-msaa1` clones
the authentic workload with only `target-1.samples=1` (drawable); GL and Metal
replay the same 8-op observation schedule (`1:0, 7:1, 14:1, 20:1, 285:1,
291:1, 325:1, 653:1`). Single-sample Metal vs GL still differs broadly:
op1 32 px max1; op7 exact; op14 2 px max1; op20 **10,175 px, max 79**
(MSAA-4 authentic: 11,061 px, max 79); op285 936,946 px, MAE 1.04676, max 101
(MSAA-4: 938,999, MAE 1.04643, max 74); op325 838,778 px, MAE 0.74468, max 66,
**0 alpha mismatches** (MSAA-4: 841,875, MAE 0.74411, max 47, 516 alpha
mismatches); op653 839,531 px, MAE 0.74060, max 74, 0 alpha mismatches
(MSAA-4: 842,266, MAE 0.73980, max 63, 516 alpha mismatches). Thus the 516
alpha mismatches and a small edge contribution come from MSAA resolve/edge
coverage, while the dominant ~840k-pixel ±1 accumulation and sparse high errors
(max 79 at op20) already occur at single sample. MSAA is therefore not the
root cause of the map residual.

**Current claim and limit:** complete authentic Metal execution remains
reachable and development-visible, but exactness is blocked by single-sample
legacy-GL vs Metal rasterization/vertex-interpolation and sampler tie/filter
precision, accumulated over 503 overlapping draws; matching it would require a
general shared compatibility emulation, not a digest-specific shader path. The
new question `e0235c0c` is deferred with this dossier at the deadline; next
comparison should feed a synthetic UV/single-triangle tie fixture through both
backends to separate vertex interpolation from sampler rounding and assess
whether a maintainable shared fixed-point/predicate path can reproduce GL
exactly.

### Synthetic UV tie confirmation and vertex-interpolation localization (2026-12-24)

Active question `6e6651c7-0622-41c6-adc2-e940f83fd016` (scope `_GfxDrawIndexed`
`0x15eaa77`, terrain caller `0x10d4e50`, invocations gl/gl-live 1) used a
synthetic single non-indexed triangle derived from the diagnostic workload
(`.build/diag-synth-tie`, GLSL 1.20 vertex/fragment sources, float32
position + UV in one 60-byte buffer, BC1 `texture-0`, nearest min/mag +
anisotropy 1, dither off, no uniforms, all three bound samplers declared and
kept active by an untaken branch). The fullscreen NDC triangle spans UV `0..16`
so nearest texel boundaries cross the viewport. GL vs Metal manifest comparison
(`.build/diag-synth-tie-{gl,metal}`, candidates `6a698169…` vs `7b5ec6d2…`)
differs at **5,732/1,930,176 pixels, max channel error 41**, extent
`x=0..1714,y=0..688`, MAE `0.0132298` — a single triangle with no depth,
blending, MSAA, or accumulated draws already produces boundary differences.

The constant-UV control `.build/diag-synth-tie-const` uses the identical shader,
state, texture and pipeline with all three vertex UVs fixed at the exact
half-texel coordinate `(0.5/2816, 0.5/1024)`. GL and Metal are **exact,
0/1,930,176 differing pixels**, identical SHA-256
`f1de204a33882be91a8a96998af9c1f2984492cde76ee10cb49e73fd24025998`
(manifest comparison `exact`). This rules out sampler nearest tie-rounding,
texture upload/format, and blending as the source at an exact `.5` boundary:
both backends choose the same texel. The varying-UV single-triangle differences
therefore localize to **legacy-GL vs Metal vertex attribute interpolation and
rasterization precision** (fixed-point barycentric coordinates vs Metal float
interpolation), which shifts where projected UV crosses texel boundaries.

This closes the separation requested by the active question: MSAA accounts for
the 516 alpha mismatches and a small edge delta; sampler tie rounding is
identical in the controlled constant case; the dominant single-sample residual
is vertex-interpolation/raster precision accumulated over overlapping draws.
A general shared compatibility path would have to reproduce legacy GL's
fixed-point attribute interpolation in the common fragment pipeline for all
programs/attributes (not a digest-specific shader workaround); that substantial
emulation is not implemented and remains unclaimed. Question `6e6651c7` is
deferred with this dossier; retained artifacts remain development diagnostic
fixtures, not qualification.

Active follow-up question `e0a19301-79c4-48da-8247-ffd931727bf6` (`_GfxDrawIndexed`
`0x15eaa77`, terrain caller `0x10d4e50`, gl/gl-live inv 1, effect
`metal-replay-filtering-precision`) asks whether the shared Metal fragment
path can generically emulate legacy-GL fixed-point vertex-attribute
interpolation using `.build/diag-synth-tie*` as oracle without digest-specific
shader paths; next comparison is a generic screen-space interpolation
reconstruction against the varying-UV triangle and the op1 all-nearest
residual, then exact-vs-O report. No code change or claim yet.

**Interpolation debug probe (2026-12-24):** `.build/diag-synth-uv` keeps the
same synthetic varying-UV triangle but omits texture sampling and outputs
`vec4(fract(vUV.x*2816.0), fract(vUV.y*1024.0), 0, 1)` into RGB8 target 0
(dither off, clean checkpoint HEAD `e2a1965`, translated `.build/diag-synth-uv-program`).
GL vs Metal differ at **135,371/1,930,176 pixels** (red channel 37,253; green
99,435; max channel error 255 at wrap discontinuities, MAE 0.2105). The
differences form only **125 screen columns** (red/UV.x) and **68 screen rows**
(green/UV.y), with most differing pixels off by 1 LSB and 5,700 wrap pixels by
255, showing that legacy GL and Metal interpolate the same float varyings with
slightly different per-pixel rounding/fixed-point planes near quantization and
wrap boundaries. Combined with the exact constant-UV control, this confirms the
residual is a general vertex-interpolation fidelity gap, not sampler tie
rounding. Matching it generically would require reproducing GL's rasterizer
barycentric fixed-point rules across all attribute components (or accepting
sparse nearest-boundary divergence); no digest-specific shader workaround or
shared-path emulation has been implemented, so question `e0a19301` remains
active with this additional oracle evidence.

A direct exact-screen-space probe using `gl_FragCoord` (`.build/diag-synth-exact`)
was refused by `eu4_translate`: "the fragment stage uses gl_FragCoord, whose
translation semantics are not established". Thus even an explicit generic
reconstruction via fragment window coordinates is currently gated on new
translation semantics; no shared-path emulation or op1 reduction is claimed.

A sampled-column/row check on the debug frames shows the interpolator noise is
itself implementation-specific: the red channel (theoretically constant along a
column for this axis-aligned plane) varies with row in **155 columns for GL**
and **76 columns for Metal**, while the green channel varies along a row in
**10 rows for GL** and **17 rows for Metal**. Exact float reconstruction via
`gl_FragCoord` therefore cannot by itself reproduce GL's per-pixel fixed-point
plane rounding; matching it would require emulating the legacy rasterizer's
interpolation arithmetic, not just evaluating an exact plane equation.

**Methodological correction and rasterizer-emulation boundary (2026-12-24):**
The constant-UV control above (`(0.5/2816, 0.5/1024)`) sampled the **center**
of texel `(0, 0)`, not a texel boundary, and therefore did not by itself rule
out nearest-sampling tie-breaking differences at actual texel boundaries.
Follow-up permanent GPU controls (`tests/test_rendering.py::test_target_orientation_and_standalone_nearest_boundaries`,
verified on both `arm64` and `x86_64`) now test standalone (non-flipped)
`GL_NEAREST` directly at exact boundaries `k/dim` and neighboring float32
coordinates (`-1 ULP`, `+1 ULP`) across `v = k/1024` (`k ∈ {1, 16, 32, 512, 1023}`)
and `u = k/2816` (`k ∈ {1, 17, 1408, 2815}`): all **27 / 27 committed cases are
exact (0 differing pixels)** between GL and Metal, establishing exact agreement
at those tested standalone nearest boundaries and texture dimensions (not a
universal claim over untested coordinates or formats). Furthermore, the
interpolation probe does not isolate legacy GL's fixed-point barycentric
coordinates specifically — differences in rasterization, attribute
interpolation, and shader arithmetic precision remain possible contributors.
Generalized OpenGL rasterizer emulation is **not recommended at this stage**:
keep these precision diagnostics available when investigating concrete
discrepancies rather than introducing complex, performance-costly GL rasterizer
emulation into the native Metal renderer.

### Retained replay after the wrapped-coordinate correction

The PR #377 R06 build translated all 17 programs and executed all 655
operations in two Metal submissions for each retained capture. The arm64
host was `0ac03734b3db…` and both translation indexes were
`f94ee6ca03bb…`. These outputs were produced by a development worktree
based on `7cfe0e40` with the R06 source changes.

| Retained reference | Op 325 differing pixels / Metal digest prefix | Op 653 differing pixels / Metal digest prefix | Change vs TwoDiff |
| --- | ---: | ---: | ---: |
| Authentic O `dsh-capture-wmqm7sic/acquisition` | 841,802 / `c29d26fd4d91` | 842,183 / `3da63993b06f` | +4 / +2 |
| Cumulative G `dsh-gl-b_oyit9c/gl-live` | 842,311 / `c9561b814702` | 844,608 / `901bafec376f` | +1 / +3 |

Respectively, the four comparisons had MAE 0.744099, 0.739782, 0.739381
and 0.743138, with 516 alpha mismatches each. The two captures used matching
linear minification and magnification on every target-backed binding.
These non-exact frames establish offline execution continuity against the
retained references. The sampler-specific comparisons are in
[`_GfxDraw.md`](../draw/_GfxDraw.md#large-wrapped-target-coordinates).

### MSAA default-drawable presentation and caps[10] regression check (2026-12-24)

Active investigation `635e2b33-1327-4049-8d4b-7cd1ea3bdab7` re-observes
`_GfxPresent` invocation 1, caller `CGraphics::PresentScene()` return RVA
`0x149db0e`, after enabling `caps[10]=1` and the 4× MSAA default drawable in the
candidate.

- **Fresh observations:** O `dsh-trace-36h6a1z3` (`gl`), G
  `dsh-trace-b9fereff` (`gl-live`, site `present`, artifact SHA-256
  `733addd790bc2b2ec46e9fda31ea04237522c9b8d32d99565bc61ab67693d5a7`,
  build_current true), and M `dsh-trace-361w6nvg` (`metal-live`, replacement
  `eu4_metal_live_present`, artifact SHA-256
  `abf209a1c60c36a0aa8dbd26194c7f14aef16e08955c0962bee7d65bc4a0ece8`,
  build_current true), selectors `master=rdi:0:0x198` and registers
  `rdi/rax`.
- **Reviewed comparisons (integration contract
  `321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`):**
  O/G `a25125a6-1d47-4fc0-8ab4-21ca90ba005b`, G/M
  `ce572d00-4541-46c5-a23a-e53642cda1b0`, O/M
  `13c67b84-f717-420f-9254-1f74ff050ed2`; all **exact**, findings `[]`,
  effect `present-cpu-transition` (argument master, self-pointer, nonzero
  window, master preservation, exit return 1).
- **Live presentation path:** M `metal-report.json` reports
  `status=initialized`, `caps_hex=0040000001010100000001` (caps[10]=1),
  `ops_executed=2`, `present_count=1`, `presented_reached=true`,
  `checkpoint_reached=true`, `boundary=null`, `terminal_failure=false`, zero
  GL traps/invariant failures/prohibited GL. The resolved 4× MSAA default
  drawable produced `checkpoint-present.bgra` SHA-256
  `c668b054e87ea92eea7de6161adc7eeeeef07ea19bfcbde0ef02f069ba77fe14`,
  byte-identical to the earlier single-sample M splash baseline and the
  documented exact O/M splash comparison, and `checkpoint-clear.bgra` SHA-256
  `137637b6a69b02841cdd04a748ab6cdcb739299bd10b934b2e1bf4ea571524ba`.
- **Limits:** CPU transition/master preservation at invocation 1 and splash
  pixel preservation are established; later-frame 302 readback, arbitrary
  in-game presentation parity, and GPU pixel/content parity of offscreen MSAA
  resolves remain open.

#### Second-present follow-up (2026-12-24)

Active investigation `99e3530b-a996-4be3-9af0-ca12070ba643` repeats the same
scope at invocation 2. Fresh O `dsh-trace-dxznled_`, G `dsh-trace-op68pf3g`
(artifact `733addd7…`, build_current true), and M `dsh-trace-6x1ajc30`
(artifact `abf209a1…`, build_current true) reviewed comparisons are exact:
O/G `7cab6fee-0d89-4750-bc3b-6ea90dcbd432`, G/M
`293f7368-ba9d-4472-864c-93d591549fa5`, O/M
`39285e9e-b04b-4bcb-af3b-17c0a7acc1a2` (contract
`321231bbf71e0699be75dcb647568a9684abc2d7e2f75c3ba8f6d72954f18765`, effect
`present-cpu-transition`, findings `[]`). The M report records
`ops_executed=7`, `present_count=2`, `boundary=null`, caps
`0040000001010100000001`, zero traps/refusals, and byte-identical
`checkpoint-present.bgra` (`c668b054…`) and `checkpoint-clear.bgra`
(`137637b6…`) to invocation 1. Repeated MSAA default-drawable presentation is
therefore CPU-state exact with unchanged first-presented image; later-frame
and GPU content limits above remain open.

#### Menu workload bottom-row residual is an unmasked slice of the general replay limit (2026-12-28)

Active investigation `a842dcac-3a33-40fb-9cc9-79aa4a690e10` (`_GfxDraw`
`0x15ea789`, capture caller `0x1486ad9`, gl/gl-live invocation 1, effects
`menu-workload-replay-exactness` and `gl-replay-target-backed-sampling`)
localized the 715-pixel menu replay residual reported against retained workload
`research/dsh-metal-bva740js/metal-live` (13,636 operations, 741 draws, 150
programs, 625 textures; input observation digest `48090cea…`). Fresh offline
translation `.build/a842-menu-translate/program.json` (`ab7115bf…`, 16 used
programs) and the current shared hosts (Metal `403a1234…`, GL `32e8e887…`,
source `5414b06` worktree dirty) reproduce the retained observations exactly:
Metal `result.bgra` SHA-256 `7bbdcff1dd01cbffad7437797ce32ebae4cd3b662b92dc09f43dfe3ce5fc6711`
is byte-identical to `observed-13635-post.bgra` (0 differing pixels), while GL
`result.bgra` SHA-256 `5c362bc5242d82e5bedf34e9eb75aad1ffb97c05676af44d41a58d7bb254da03`
differs at 715/1,930,176 pixels, max channel error 9, MAE `0.0001602`, all on
canonical bottom row `y=1116` (`tools.compare`, BGRA8, M top_left vs GL
lower_left).

Intermediate observations (`--observe` into `.build/a842-map-metal-obs`
compared with GL `observed-*-post.bgra`, shared comparator) show that the
difference is not a target-backed frame-edge sampling defect:

| Operation / stage | Target | Differing px | Max | MAE |
| --- | --- | ---: | ---: | ---: |
| 13366 last program-119 terrain/shadow pass | target-37 | 15,836 | 122 | 0.002198 |
| 13374 first program-143 draw | target-0 | 0 | 0 | 0 |
| 13382 after nine program-143 draws | target-0 | 88,869 | 178 | 0.015756 |
| 13613 after program-144 province draws | target-0 | 89,464 | 178 | 0.016162 |
| 13614 program-145 water pass | target-0 | 580,635 | 188 | 0.129195 |
| 13634 program-149 fullscreen postprocess | target-0 | 599,148 | 137 | 0.118962 |
| 13635 program-7 final menu draw | target-0 | 715 | 9 | 0.000160 |

Program-119 has no target-backed samplers (`flip_v:false` on units 0, 1, 2),
so its 15,836-pixel target-37 difference already precedes any target-backed
sampling. The target-0 difference then expands through the map, shadow, water
and postprocess passes rather than arising uniquely in program-149. At op
13634 the difference spans every row (313–1,042 differing pixels per row,
median 524; row 1116 has 715, max 9). Program-7 modifies 1,928,447 pixels in
rows `0..1115` and none of row 1116: the final row-1116 mask and signed
differences are byte-identical to op 13634 row 1116. Thus the reported 715
pixels are the unmasked bottom-row slice of the general single-sample
legacy-GL vs Metal vertex-interpolation/rasterization/filtering precision
residual already isolated in `e0235c0c`, `6e6651c7`, `e0a19301` and
`4fad7ba3`; the earlier anisotropy/magnification controls only sampled that
visible slice. Matching the retained frame exactly through reconstructed GL
would require a general legacy-GL rasterizer/interpolation compatibility
emulation path (or an operator-approved changed exactness criterion), not a
target-backed sampling or scene-specific correction. No sampling semantics
were weakened and no new compatibility path was implemented; investigation
`a842dcac` is deferred on this documented precision limit.

### First-splash `presented-frame-pixels` semantic prefix boundary (2026-12-28)

Question `cc14d467-26e0-4186-aada-73bf385477ac` asked whether the first
engine-presented splash frame pixels and semantic workload prefix match across
O/G/M at `_GfxPresent` entry `0x15ea6cb`, caller `0x149db0e`, effect occurrence
1. The fresh O workload-intent capture
`evidence:dsh-capture-duyrafki/acquisition` (`mode: gl`,
`selection: {present_indices: [1], intent: "workload", duration_ms: 30000,
max_bytes: 2147483648, max_operations: 4096}`, original capture library
`3936fbe0…`) was operationally settled (`ok: true`, exit 0, receipts verified)
but returned `status: "incomplete"` with reason
`resource_context_or_thread_changed`, `frame_count: 0`, `artifacts: []` after
its single observed submission `{"kind": "glEnd"}`. The authentic O startup
executes the pre-`_GfxInit` immediate-mode/SDL context before the engine
context that performs `_GfxPresent` invocation 1, and the canonical workload
projection refuses this context/thread transition (`resource_context_or_thread_changed`).
No approved selector or projection route spans those startup contexts into a
replayable workload prefix.

The previously retained `505595fe` selected-observation captures did succeed at
presentation 1 for all three modes: O
`evidence:dsh-capture-mafxosc6/acquisition`, G
`evidence:dsh-gl-plurzun1/gl-live` (candidate library `733addd7…`, build
current at that revision) and M `evidence:dsh-metal-7g04wdkv/metal-live`
(library `ac28a5fe…`). Their `frame-0-pre.bgra` / `checkpoint-present.bgra`
canonical pixels are exact 0/1,930,176 for all pairs, and `eu4_compare` on the
O/G pair returns `exact: true` with matching `_GfxPresent` anchor
`{entry: "_GfxPresent", caller: "0x149db0e", invocation: 1}`. However these
observation-intent captures have `projection: "unavailable"` and
`prefix_sha256: null`, so the reviewed comparator reports
`input_correspondence: "unestablished"` and
`gpu_effect.disposition: "incomparable"` with finding "the GPU observations do
not establish corresponding rendering inputs"; no `presented-frame-pixels`
effect was credited. The current M candidate library also differs from that
historical M capture. The question is deferred on this documented authentic
startup workload-projection boundary; establishing the GPU frame effect
requires either an operator-approved projection across the startup contexts or
another reviewed semantic-prefix correspondence path for the splash frame.

### Cumulative 36-site G evaluation (Window 19, 2026-12-29)

- **Acquisitions:** current candidate `ab53dd0` artifact `00235f76…`
  (`site: "all"`, 36/36 sites installed) `evidence:dsh-gl-pn4ufck6` and repeat
  `dsh-gl-tn9x8o_7`; present-only controls `dsh-gl-miy3pg0r`/`dsh-gl-bke8eof7`;
  fresh authentic O with the current observer `dsh-capture-11hy8p1m`,
  `dsh-capture-yfazmp3i`, `dsh-capture-87g5xx70`, `dsh-capture-t_ssid49` (all
  presentation 901, anchor `{_GfxPresent, 149db0e, 901}`, projection complete,
  328 ops). Retained old O `i8r7ynne`/`chob_imu`/`sakoqgqn`/`wmqm7sic` and old G
  `nligsrcy`/`c87doqm2`/`b_oyit9c` use the older observer (`327` submissions).
- **Mask stability:** the retained old 4-O mask (`318,119` px) is not
  reproducible by the current observer (`ON1` `214,132`/`67.3%` exact vs
  `G4` `222,878`/`70.1%`), because the old observer stops at
  `depth_attachment_present` and records a different scene/timing state.
  Fresh 4-O mask (`388,806` px): G4 `57.11%`, present-only GP `81.74%`.
  On a 7-run holdout mask (`212,535` px) held-out O4 differs at `560` px
  (`0.263%`), GP `574` (`0.270%`), GPb `1022` (`0.481%`), G4 `1709`
  (`0.804%`), G4b `1522` (`0.716%`). On the 8-run cross-session mask
  (`211,975` px) G4 differs at `1375` (`99.351%` exact, `1230` of error `1`),
  GP `507` (`99.761%`), old G1 `97` (`99.954%`).
- **Workload attribution:** all eight fresh runs captured byte-identical
  328-operation GL command streams (operations JSON SHA prefix
  `9ed0461a1e82df28`; identical programs/targets/textures and draw counts;
  only resource blobs differ). Shared-GL replay of the ON1 workload reproduces
  ON1 frame `cef1cc1c…` exactly; replay of the G4 workload reproduces G4 frame
  `b3ddc585…` exactly; grafting all `554` differing G4 resources onto ON1
  reproduces G4 frame exactly; G4's `546` varying uniform blobs alone reproduce
  G4 frame exactly; texture-37+buffer-12 alone leave ON1 frame byte-identical;
  the six O-invariant padding uniforms `uniform-1-14..19` (unused first 48
  bytes and offset `0x60` hold heap residue in G-all only) alone leave ON1
  frame byte-identical. The visible G-all frame differences are therefore
  input-resource (dynamic/uninitialized engine data) differences, not
  reconstructed-GL command divergence; the GL operation stream shows no
  cumulative 36-site divergence.

### Window 19 current-artifact reviewed `present-cpu-transition` refresh (2026-12-29)

- After the stable Metal wrapper export rebuild (M artifact `4edfd969…` →
  `77362b8c…`, G unchanged `00235f76…`), the reviewed `present-cpu-transition`
  contract was re-established on current artifacts at `_GfxPresent` entry
  `0x15ea6cb`, caller `0x149db0e` (`CGraphics::PresentScene()`), invocation 1:
  O `dsh-trace-36h6a1z3` (reused authentic O), G `dsh-trace-m_xezgxz`
  (library `00235f76…`), M `dsh-trace-w58igf1c` (artifact `77362b8c…`),
  selectors `registers:["rdi","rax"]`, `memory:["master=rdi:0:408"]`. M report
  `status:"initialized"`, `context_active:true`, `handoff_verified:true`,
  `events:55`, `ops_executed:2`.
- Reviewed exact comparisons (contract `28499874…`): O/G
  `20b2e9bd-a018-4f2e-9d9a-a7784867788e`, G/M
  `6a92fb65-f84e-445a-b59c-0d0baafeaa89`, O/M
  `f0acb464-39a8-47db-885c-fe3ed4875500`, all effect
  `["present-cpu-transition"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `067e859c-44b4-4581-866f-683547c4d57d` full
  reviewed `ogm`; the scope remains CPU transition/master preservation at this
  invocation (no GPU frame-pixel claim; earlier 4× MSAA splash/M limits remain).

### Window 21 terrain op 20 attribution and fast-math setting (2026-12-29)

- **Live route status:** this session's operator binding exposed no pinned-save
  or game arguments (no `scenario` in the effective request), so gameplay could
  not be launched. Three original GL launches at skip 900/900/3000
  (`dsh-capture-38flset9` and `w8y3nu36`: 49-op workloads; `qt3358tk`: 52-op
  workload) were operational `ok`/settled but returned `unsupported` with
  `base_vertex_or_offset_unsupported` on a loading-screen base-vertex draw;
  fallback stayed on same-input replay of
  `evidence:dsh-capture-wmqm7sic/acquisition`.
- **Operation-level localization (retained `wmqm7sic` and local ON1):** op20
  (first program-4 draw) changes only 89 px (ON1) / 79 px (wmqm7sic) and adds
  0 / 1 differing pixels. The 11,061-px op20 discrepancy is already present
  before op20 and accumulates on program-3 terrain draws 15–19 (same shader,
  index/position buffers, per-draw UV/uniform grid offsets). Fresh replays
  (`observations` op 14–20, GL host `77ad3c9e…`, baseline Metal host
  `3523fb96…`, translation `.build/w21-translate`/`.build/w21-on1-translate`):

  | Op (draw) | GL changed px | wmqm7sic diff / max / >=8 | ON1 diff / max / >=8 |
  | --- | ---: | ---: | ---: |
  | 14 (program-3 tile 2048,1024) | — | 12 / 1 / 0 | 8 / 1 / 0 |
  | 15 (program-3 tile 2560,1024) | 313,954 / 313,104 | 3,053 / 68 / 20 | 3,471 / 28 / 21 |
  | 16 (program-3 tile 3072,1024) | 334,278 / 335,210 | 6,628 / 79 / 100 | 6,883 / 72 / 80 |
  | 17 (program-3 tile 2048,1536) | 19,737 / 19,993 | 6,702 / 79 / 100 | 6,935 / 72 / 80 |
  | 18 (program-3 tile 2560,1536) | 325,845 / 324,687 | 8,604 / 79 / 121 | 8,672 / 72 / 93 |
  | 19 (program-3 tile 3072,1536) | 366,964 / 367,255 | 11,060 / 79 / 136 | 11,506 / 72 / 96 |
  | 20 (program-4 first draw) | 79 / 89 | 11,061 / 79 / 136 | 11,506 / 72 / 96 |

  All new differing pixels at ops 15–19 are in pixels newly touched by that
  operation (previous value black): on ON1 every new differing pixel changed in
  both backends, while on wmqm7sic one op16 pixel (`1063,870`) is drawn only by
  Metal (GL stayed black), consistent with the single ON1 clip-sign flip at
  `(794,407)`.
- **Terrain fragment diagnostics (ON1 op19, `.build/diag-on1-*`, candidate
  diagnostic fixtures, not qualification evidence):** replacing program-3's
  fragment output with constant `(0.25,0.5,0.75,1.0)` via an untaken
  `UNIFORM0[0].x < -1000` branch (keeping all samplers/uniforms active) yields
  **0 differing pixels at ops 14–19** and 4 px max1 at op20, ruling out
  coverage/rasterization/depth/dither/MSAA differences for terrain. Probe
  comparisons at op19: shadow term `GetShadowScaled` **0 px**; FoW TI and
  `GetFoWAndTI` pass boolean **0 px**; clip sign **1 px** at `(794,407)`;
  `terrtex0` (computed mip/LOD + TerrainIDMap index + `tex2Dlod` TerrainDiffuse
  sample) differs at 11,242 px max67 and overlaps **91/96** final `>=8` pixels;
  `terridx` nearest `TerrainIDMap` tile index differs at 57/96 final `>=8`
  pixels (GL tile vs Metal tile, e.g. `(1653,899)` tile `(1,4)` vs `(3,3)`);
  `terrlod` explicit LOD truncation differs at 27/96; `terruv` raw interpolated
  UV fract differs broadly at ±1 LSB/wrap boundaries. Thus the earliest
  measured frame discrepancy remains op1 (32 px max1, 0 >=8), while the op20
  terrain residual originates in tiny varying-interpolation/derivative precision
  differences crossing discrete nearest-texel/LOD/clip thresholds in program-3
  terrain draws 15–19; op20 itself is not the discrepancy source.
- **Verified change:** `renderer/metal/backend.mm` `compile_source` now supplies
  `MTLCompileOptions` with `mathMode = MTLMathModeSafe` instead of `options:nil`.
  (`fastMathEnabled = NO` and `MTLMathModeSafe` plus
  `MTLMathFloatingPointFunctionsPrecise` all produced byte-identical op19/op20
  output; `mathMode = MTLMathModeSafe` alone is the minimal non-deprecated
  setting.) Rebuilt both Release archs (G `00235f76…` unchanged; M
  `64433d0f…` both archs; arm64 Metal host `cf7341ce…`, x86_64 `b646b28f…`).
  Same-input replay of `dsh-capture-wmqm7sic/acquisition` (GL
  `.build/w21-gl-obs`/`.build/w21-wmq-ops14-20-gl`; baseline Metal
  `.build/w21-metal-obs`/`.build/w21-wmq-ops14-20-metal`; new Metal
  `.build/w21-wmq-final-metal`, byte-identical to the earlier
  fastMath-off replay `.build/w21-wmq-fastmathoff-metal`):

  | Op | Baseline diff / max / >=8 / MAE | safe math diff / max / >=8 / MAE |
  | --- | ---: | ---: |
  | 1 (target 0) | 32 / 1 / 0 / 0.000006 | 32 / 1 / 0 / 0.000006 |
  | 7 (clear) | 0 / 0 / 0 / 0 | 0 / 0 / 0 / 0 |
  | 14 (terrain) | 12 / 1 / 0 / 0.000002 | 11 / 1 / 0 / 0.000002 |
  | 19 (terrain) | 11,060 / 79 / 136 / 0.003328 | 7,095 / 74 / 90 / 0.002144 |
  | 20 (terrain frame) | 11,061 / 79 / 136 / 0.003328 | 7,095 / 74 / 90 / 0.002144 |
  | 325 (frame 0) | 841,380 / 47 / 52,455 / 0.992043 | 837,594 / 49 / 52,436 / 0.990827 |
  | 653 (frame 1) | 841,761 / 63 / 51,802 / 0.986287 | 836,730 / 63 / 51,605 / 0.984222 |

  ON1 op20 also improves 11,506→7,201 px, max 72→72, >=8 96→80, MAE
  0.003077→0.002148 (final `.build/w21-on1-final-metal`). Under the safe-math
  setting, terrain `terrtex0` still overlaps 78/80 remaining `>=8` pixels and
  `terridx`/`terrlod` still overlap 46/80 and 55/80, so the remaining residual
  is the interpolation/rasterization threshold gap already documented above;
  no digest- or scene-specific shader path was added. Final build checks:
  `tests.test_live` 28 pass (including both `eu4-live-host` architecture
  controls); `tests.test_trace` + `tests.test_rendering` 208 pass / 12 skips.
- **Negative setting/translation probes (wmqm7sic/ON1 op19–20):** explicit
  `preserveInvariance = YES` (`.build/w21-invariant-metal`), explicit
  `languageVersion = MTLLanguageVersion2_1` (`.build/w21-msl21-metal`), and
  `mathFloatingPointFunctions = Precise` (`.build/w21-mathsafe-prec-metal`) each
  produced output byte-identical to `mathMode = Safe`. Adding
  `#pragma clang fp contract(off)` to program-3 vertex/fragment
  (`.build/w21-on1-contract-metal`) changed 1 px by 1 LSB, matching the earlier
  `fast::`→`metal::` probe; no compile-setting or namespace translator change
  was justified. These negative results bound the safe-math residual to
  GL-vs-Metal varying interpolation and derivative/instruction-level precision
  rather than an untried compile toggle.
- **Reciprocal constant-division translator rewrite (round 2, 2026-12-29):**
  isolating the remaining arithmetic, a fixed-coordinate TerrainDiffuse
  `tex2Dlod(..., float4(0.1234, 0.5678, 0, 2.0))` probe is exact 0 px between
  GL and Metal (`.build/diag-on1-fixedtex`, `.build/w21-fixedtex-*`), ruling out
  BC decompression and bilinear filtering. Replacing only program-3 vertex
  `/ MAP_SIZE_X` (5632) with `* (1.0f / MAP_SIZE_X)` makes the GL image
  byte-identical to original GL (`0 px`, `.build/diag-on1-vrecip` vs original
  GL) while Metal-vs-GL ON1 op19 drops **7,201→1,027 px**, max 72, `>=8`
  80→38, MAE 0.002148→0.000608 (`.build/w21-vrecip-*`). This demonstrates the
  original Apple GLSL compiler strength-reduces literal floating-point division
  to float32 reciprocal multiplication, whereas Metal `mathMode = Safe` keeps
  precise division. Extending reciprocals to fragment scalar constants drops
  ON1 to 904 px; `tools/shader_translate.py` now applies this generally via
  `_rewrite_constant_division` to float-literal scalar divisors and constant
  `vecN`/`floatN` divisors (zero, integer, variable and parenthesized divisor
  expressions stay unchanged), with focused tests
  `test_constant_division_reciprocal_rewrite` and
  `test_literal_division_uses_original_reciprocal_rounding`.
- **Verified same-input results after reciprocal rewrite:** final translations
  `.build/w21-translate-recip` (retained wmqm7sic) and
  `.build/w21-on1-translate-recip2` (ON1); Metal replays
  `.build/w21-wmq-recip-metal` and `.build/w21-on1-recip-metal`; GL references
  unchanged. Retained wmqm7sic op20 (frame) baseline→safe math→safe+reciprocal:
  **11,061→7,095→868 px**, max 79→74→74, `>=8` 136→90→**44**, MAE
  0.003328→0.002144→**0.000592**; op19 11,060→7,095→868; op325
  841,380→837,594→832,498 (max 47→49→49, `>=8` 52,455→52,436→52,404); op653
  841,761→836,730→831,787 (max 63→63→63, `>=8` 51,802→51,605→51,592); op1
  unchanged 32 px max1; op7 exact 0; op14 12→11→10. ON1 op20:
  11,506→7,201→**904 px**, max 72→72→72, `>=8` 96→80→**38**, MAE
  0.003077→0.002148→**0.000584**; ON1 op14 8→7→5 px. Remaining ON1 op19
  attribution under the new translation: constant-output terrain diagnostic
  still 0 px; `terridx` nearest TerrainIDMap tile index differs at only 64 px
  (max 255, `>=8` 59) and overlaps **37/38** remaining `>=8` pixels;
  `terrlod` differs at 14,313 px but max 1 with only 2/38 overlap; `terrtex0`
  overlaps 38/38 (1,703 px max67 `>=8` 40). The remaining high-error residual is
  therefore nearest-texel selection flips caused by tiny GL-vs-Metal varying
  interpolation differences crossing TerrainIDMap boundaries, plus tiny ±1
  shading/derivative differences; no digest- or scene-specific path was added.
  Both Release archs rebuilt (artifacts unchanged because the edit is Python
  translation only: G `00235f76…`, M `64433d0f…`, hosts `cf7341ce…`/`b646b28f…`);
  `tests.test_live` 28 pass including both architecture controls;
  `tests.test_trace`+`tests.test_rendering`+`tests.test_shader_translation`
  **223 pass / 12 skips**. Follow-up probes with the new translation:
  `mathMode = Relaxed` reverted ON1 to baseline 11,506 px / 96 `>=8`
  (`.build/w21-on1-recip-relaxed-metal`), and `#pragma clang fp contract(fast)`
  in translated program-3 MSL changed only 1 px by 1 LSB
  (`.build/w21-on1-recip-contractfast-metal`); safe math plus reciprocal
  translation is optimal among tested compile modes. Forcing sampler
  `anisotropy = 1` instead of the captured `4` worsens ON1 op19 from 904 to
  1,237 px (`.build/w21-on1-recip-aniso1-metal`; max stays 72, `>=8` 38),
  confirming the captured anisotropic sampler behavior is correct and the
  remaining residual is not anisotropic-filter over-application.

### Late-frame divergence localization: op272 program-5 water pass (round 3, 2026-12-29)

The final-frame residual is not accumulated by the 251 program-4 draws.
Under the round-2 translation (`recip2`), ON1 op271 (last program-4 draw before
the map/water pass) is still only **981 px / max 72 / >=8 38 / MAE 0.000599**
against GL, while op272 (single 4-vertex program-5 full-screen water pass,
13 textures including 5632x2048 L8 and cube reflection) changes 982,142 GL
pixels and raises GL-vs-Metal divergence in one step to **929,147 px / max 72 /
>=8 119,212 / MAE 1.385198**. Observed program-6 op273 and op277 endpoints are
identical (0 changed px); program-7 op278 changes 315 px in both backends
(residual 929,107 / max 72 / >=8 119,172 / MAE 1.384887); observed program-8
ops279–285 leave the image unchanged (0 changed px). The final
ON1 op326 residual is 831,828 px / max 59 / >=8 52,018 / MAE 0.984062
(`.build/w21-on1-ops271-278-gl`, `-metal`, `.build/w21-on1-gl`,
`.build/w21-on1-recip-frame-metal`). Program-5 WATER supplies most final-frame
differences through interpolated full-screen inputs and dense texture sampling
(13 bindings, derivative/implicit-LOD samples, cube reflection), consistent
with the synthetic varying-interpolation and sampler-precision gap documented
above rather than a missing resource or program-4 accumulation.

Round-3 negative probes (no code change): replacing all `fast::` with `metal::`
across all 17 programs changed **0 px** on ON1 ops1/14/20/325/326
(`.build/prog-recip-metalprecise`, `.build/w21-on1-recipprecise-frame-metal`);
replacing program-5 dynamic divisions with explicit reciprocal multiplies
changed 21 px by 1 LSB (op272 929,147→929,148, op326 831,828→831,830;
`.build/prog-p5divrecip`, `.build/w21-on1-p5divrecip-metal`); lowering
`powr(2.0, 11.0-lod)` to `exp2` produced byte-identical output (`0 px`,
`.build/prog-terrpow`, `.build/w21-on1-recip-terrpow-metal`); forcing
`anisotropy=1` worsened ON1 op19 904→1,237 px
(`.build/w21-on1-recip-aniso1-metal`); `mathMode=Relaxed` with reciprocal
translation reverted to baseline 11,506 px/96 `>=8` on op19 and worsened later
frames (op272 929,147→937,284; op326 831,828→840,439;
`.build/w21-on1-recip-relaxed-metal`, `-frame-metal`); and MSL `fp contract(fast)`
changed 1 px by 1 LSB (`.build/w21-on1-recip-contractfast-metal`).

Program-5 isolation probes on op272 (all diagnostic, same workload inputs):
replacing the program-5 fragment output with constant `(0.25,0.5,0.75,1)`
(`.build/diag-on1-p5const`, `.build/w21-p5const-{gl,metal}`) leaves only
**7,248 px / max 162 / >=8 5,404** coverage/MSAA-edge difference out of 929,147,
so ~922k of the residual is fragment shading. Raw probes at the interpolated
coordinates match except boundary pixels: `tex0` L8 heightmap 5,692 px,
`tex3` color 5,621 px, `tex2` cube 5,516 px (all 6,166 px; `.build/diag-on1-p5raw`,
`.build/w21-p5raw-{gl,metal}`); waterHeight/`pre`/`sat` 7,646/6,921/6,689 px
(all 9,213 px; `.build/diag-on1-p5wh`); target-backed `tex5` refraction R/G
5,991/5,623 px and `tex10` shadow 7,226 px (all 8,534 px;
`.build/diag-on1-p5raw2`); `CalcWaterNormal` output 8-bit probe 9,550 px
with interior differences nearly all 0 (`.build/diag-on1-p5nrm`), but the
high-precision `fract(normal*64)` probe differs at **110,998 px** (99k at
1–2/64 LSB, wrap pixels max 255; `.build/diag-on1-p5nrm2`,
`.build/w21-p5nrm2-{gl,metal}`), and raw high-frequency `tex4` normal-map
sampling at `300*Input.uv` differs at 15,253 px (9.8k at ±1;
`.build/diag-on1-p5tex4`, `.build/w21-p5tex4-{gl,metal}`). Yet full op272
output differs at 929,147 px with a broad quantization distribution (205,708 px
at 1, 191,007 at 2, 143,004 at 3, 104,599 at 4, 72,159 at 5, 53,339 at 6,
40,119 at 7, 119,212 >=8, max 72; alpha 0). These tiny sub-LSB
normal/interpolation differences are amplified because `CalcWaterNormal` tiles
the normal map at `25 * 12 = 300` times `Input.uv` and the result drives
reflection cube, refraction-target, specular and snow/fog sampling across the
water surface.
Replacing program-5 normalizations with explicit `fast::rsqrt`
(`.build/prog-p5normapprox`, `.build/w21-on1-p5normapprox-metal`) or its
`powr` calls with `fast::powr` (`.build/prog-p5fastpow`,
`.build/w21-on1-p5fastpow-metal`) changed 0 px; lowering the waterHeight
constant division to reciprocal multiply changed 6 px (`.build/prog-p5wdiv`,
`.build/w21-on1-p5wdiv-metal`). Thus the sub-LSB normal differences come from
tiny varying-interpolation shifts of the 300x Tiled tex4 bilinear weights
(insensitive in 8-bit probe outputs, visible in `fract(normal*64)`), amplified
by reflection/refraction/specular shading; this is the legacy-GL vs Metal
varying/arithmetic precision gap, not a texture format/orientation/cubemap/
target-sampling defect or a simple math-function toggle.

### Window 23: 4× MSAA resolve attribution and GL-compatible resolve (2026-12-30)

- **Context and live route:** the fresh capture `dsh-capture-vdlqbqac/acquisition`
  has `"scenario": null` (no pinned-save/game arguments), so gameplay was not
  launchable and the authorized fallback remained same-input replay of
  `evidence:dsh-capture-wmqm7sic/acquisition`. Workspace HEAD is `aad1bbd` with
  uncommitted `renderer/metal/backend.mm` edits; both Release archs were rebuilt.
- **Earliest op1 residual attribution:** current-host wmqm7sic op1 observations
  (`.build/w29-wmq-op1-{gl,metal}`, target-0 RGB8 samples=1) differ at **32 px,
  max 1** (R4/G8/B20 channels, alpha 0, scattered dark-pixel values across
  `x=3..232`, `y=561..1109`). A constant-output program-0 diagnostic
  (`.build/w29-wmq-op1const-{gl,metal}`) is exact **0 px** (only black/constant
  pixels), ruling out coverage/rasterization differences, and replacing
  program-0 `fast::normalize` with `metal::normalize`
  (`.build/w29-wmq-op1-norm-translate`/`-metal`) changed 0 px. A raw-normal
  program-0 diagnostic (`.build/w30-wmq-op1-normal-{gl,metal2}`) differs at
  **253 px, max 1** across the 149,263 nonconstant rendered pixels, so the
  op1 ±1 residual already exists in the sampled/interpolated terrain normal
  before lighting dampens it to the final 32 pixels. Sampling the same BC5
  normal map at fixed UV `(0.1234,0.5678)`
  (`.build/w30-wmq-op1-fixednormal-{gl,metal}`) is exact **0 px**, ruling out
  BC5 decompression/filtering and isolating the residual to varying UV
  interpolation precision. Op1 therefore remains a ±1 shader/texture-sampling
  precision residual on a single-sample target, independent of MSAA resolve.
- **Corrected attribution from Window 21:** the constant-output program-3
  terrain probe being exact 0 px did **not** rule out MSAA resolve differences:
  with a constant fragment output all samples have equal values and the resolved
  average is exact on both backends. MSAA matters at pixels whose four samples
  carry different colors (primitive/background coverage edges).
- **Diagnostic probes (1728×1117, target-1 4× MSAA):** all probe differences
  between legacy GL and the pre-fix Metal host were ±1 and confined to
  mixed-sample edge pixels; coverage masks and sample-position breakpoints were
  identical between backends.

  | Probe (`.build/diag-varprobe*`) | Content | GL vs pre-fix M | GL vs new M |
  | --- | --- | ---: | ---: |
  | `varprobe13` (`.build/varprobe13-{gl,metal-final}`) | constant `(0.2,0.4,0.6,0.8)`, sloped screen edge crossing vertical pixels | 281 px, max 1 | **0 px** |
  | `varprobe14` (`.build/varprobe14-{gl,metal-final}`) | constant `(0.3,0.5,0.7,0.5)`, same sloped edge | 559 px, max 1 | **0 px** |
  | `varprobe9` (`.build/varprobe9-{gl,seq-metal}`) | 65×65 grid mesh with varying height/synthetic outputs at 4× MSAA | 11,037 px, max 1 (all GL<M, all within 0.38 px of a triangle edge) | **0 px** |
  | `varprobe9` target samples=1 (`.build/varprobe9-s1b-{gl,metal}`, pre-fix host) | same shader/interior with no MSAA resolve | **0 px** | — |

  Current-host rechecks `.build/w27-varprobe{9,13,14}-metal` also give **0 px**
  and are byte-identical to the prior-host `metal-final`/`seq-metal` outputs,
  confirming the RGB8 generalization did not alter the alpha-present path.

  Window 21's samples=1 full-workload control (`.build/w23-wmq-s1-{gl,metal}`,
  same retained workload with target-1 `samples` 4→1) also reduced the wmqm7sic
  op19/op20 residual from **868 px → 65 px** (max 74, `>=8` 37, MAE 0.0003186),
  showing most of the pre-fix op20 residual came from 4× MSAA resolve rather
  than shader arithmetic. The remaining 65 px single-sample residual is the
  varying-interpolation threshold effect already documented above.
- **Mechanism (legacy GL resolve arithmetic):** for UNORM8 targets, legacy GL
  converts each sample byte to float32 with `byte / 255.0f`, sums the normalized
  samples left-associatively (`((s0+s1)+s2)+s3`), scales by `0.25f`, and converts
  the normalized float32 average to UNORM8 by exact real `average × 255` rounded
  to nearest. Metal's hardware `StoreAndMultisampleResolve` uses exact
  integer-average rounding, differing at half-integer ties when the float32
  normalized average falls just above or below `.5`:

  | Probe / coverage | Exact normalized average | Legacy GL result | Pre-fix Metal result |
  | --- | --- | --- | --- |
  | `varprobe13` k=2, bytes `[B153,G102,R51,A204]` | `[76.5, 51, 25.5, 229.5]` | `[B77,G51,R26,A229]` | `[B77,G51,R26,A230]` |
  | `varprobe14` k=2, bytes `[B178,G128,R77,A128]` | alpha `191.5` | `A191` | `A192` |
  | `varprobe14` k=3, same bytes | B `133.5` | `B133` | `B134` |

  These match the float32 normalized averages within 1 ULP (for example
  `0.80000001192f` alpha averaged with background `1.0f` gives
  `0.89999997616f`, whose exact `×255` is `229.4999939`, below `229.5`).
- **Verified change:** `renderer/metal/backend.mm` now allocates BGRA8 MSAA
  color textures with `MTLTextureUsageShaderRead` and resolve caches with
  `MTLTextureUsageShaderWrite`, and `resolve_multisample_target` dispatches a
  general compute kernel `eu4_gl_resolve_rgba8` (embedded MSL compiled through
  `compile_source` with `MTLMathModeSafe`) for every `BGRA8Unorm` MSAA target,
  covering both RGBA8 and alpha-absent RGB8 (RGB8 targets mask alpha writes and
  keep clear alpha at 1.0, so resolving all four normalized channels reproduces
  GL RGB rounding; verified by a synthetic 4× RGB8 transfer-to-RGBA8 half-tie
  test). The kernel reads all four samples, reproduces the
  normalization/summation/rounding above (exact integer mantissa rounding for
  `average × 255`), and writes the resolved byte values; R32Float targets keep
  the existing hardware render-resolve path. No digest/scene/shadertoy-specific
  logic was added.
- **Same-input retained replay results (GL host `b8d3849d…` unchanged; Metal
  arm64 host `919a79e9…`, x86_64 `78d748bc…`, M artifact `e5da2f05…`):**

  | Retained op | Pre-fix M vs GL | New M vs GL |
  | --- | --- | --- |
  | op19/op20 terrain frame | 868 px / max74 / `>=8`44 / MAE0.00044387 | **71 px / max74 / `>=8`44 / MAE0.00032873** |
  | op325 (frame 0 last draw) and op326 (frame 0 boundary; same image) | 832,920 / max49 / `>=8`52,404 / MAE0.7422023 | **830,889 / max49 / `>=8`52,400 / MAE0.7418830** |
  | op653 (frame 1 last draw) and op654 (frame 1 boundary; same image) | 832,210 / max63 / `>=8`51,592 / MAE0.7373188 (retained pre-fix `.build/w21-wmq-recip-metal`; its ops19/20/325 are byte-identical to `.build/w22-wmq-metal`) | **830,098 / max63 / `>=8`51,589 / MAE0.7369957** |

  Evidence: `.build/w24-wmq-gl` (fresh six-observation GL reference; its
  op20/op325/op653 images are byte-identical to `.build/w22-wmq-gl` /
  `.build/w21-gl-obs`, and its op325/op326 SHA-256 `31c24911…` and
  op653/op654 SHA-256 `64003b88…` exactly match the authentic O frame hashes
  from `dsh-capture-wmqm7sic/acquisition`, so the two frame rows are also
  O-vs-M residuals at the matched presentation boundary), `.build/w27-wmq-seq-metal`
  (current host `919a79e9…`, six observations; byte-identical to
  `.build/w24-wmq-seq-metal` from prior host `359d50b4…`), `.build/w22-wmq-metal` and
  `.build/w21-wmq-recip-metal` (pre-fix Metal), translations
  `.build/diag-varprobe{9,13,14}-translate/program.json` and
  `.build/w22-wmq-translate/program.json`. The remaining 71 px is close to the
  65 px single-sample residual; both frame residuals remain dominated by the
  program-5 water pass (~830k-class, unchanged by resolve), whose attribution
  remains the round-3 varying-interpolation/normal-tiling finding. On ON1 the
  38 `>=8` op20 pixels are at exactly the same coordinates before and after the
  resolve change (`.build/w21-on1-recip-frame-metal` vs
  `.build/w24-on1-seq-metal`); the fix removed 846 low-error edge-resolve pixels
  (904→58), leaving the Window 21 nearest-texel threshold flips unchanged.
  In wmqm7sic the 44 `>=8` op20 pixels split into 37 that also differ in the
  single-sample control and 7 that occur only at 4×: `(1685,766)`,
  `(1721,923)`, `(1715,924/925/926/929)` and `(1722,932)`, first appearing at
  op16. At all seven M4 equals or nearly equals M1 while GL4 differs from GL1
  by up to 28 levels. A wmq program-3 constant-output diagnostic
  (`.build/w28-wmq-terrconst-{gl,metal}`) is exact 0 px at ops16/19/20, showing
  the union of terrain coverage is identical, while disabling program-3 depth
  test/write with the original shader (`.build/w28-wmq-nodepth-real-{gl,metal}`)
  leaves op16 57 px / `>=8`44 and op19/op20 71 px / `>=8`44 unchanged. These
  seven are therefore per-tile MSAA sample-coverage edge-precision flips between
  the GL and Metal rasterizers (the tile whose edge crosses a sample point wins
  one extra sample on GL but not Metal), not resolve arithmetic or depth-test
  ordering.
- **Second workload confirmation and water qualifier negative probe:** on the
  local ON1 workload (`.build/w19-probe-on1`, translation
  `.build/w21-on1-translate-recip2`; fresh GL `.build/w24-on1-gl` and current
  Metal `.build/w27-on1b-seq-metal`, byte-identical to prior-host
  `.build/w24-on1-seq-metal`), the new resolve gives op1 28 px max1 (unchanged),
  op14 **0 px**, op20 **58 px / max72 / `>=8`38 / MAE0.0003185**, op271 60 px,
  op272 (program-5 water) **928,411 px / max72 / `>=8`119,212 / MAE1.03878**,
  and op325/op326 **830,166 px / max59 / `>=8`52,016 / MAE0.737782** (pre-fix
  `.build/w21-on1-recip-frame-metal` op325/326 832,255 px). Replacing the
  program-5 fragment inputs with explicit `[[center_no_perspective]]`
  (`.build/w25-on1-nopersp-translate`, replay `.build/w25-on1-nopersp-metal`)
  worsened op272 to 995,332 px / max149 / `>=8`683,095 and op326 to 887,354 px
  / max169, confirming Metal's default perspective-center interpolation matches
  legacy GL rather than explaining the water residual. Forcing anisotropy=1 on
  all op272 water samplers (`.build/w26-on1-aniso1`, replay
  `.build/w26-on1-aniso1-metal`) worsened op272 from 928,411 to 960,381 px /
  `>=8` 338,956, confirming the captured anisotropic sampler behavior; replacing
  the specular `powr(x, 5068.8)` with explicit `exp2(5068.8 * log2(max(x,
  1e-30f)))` (`.build/w26-on1-powexp-translate`, replay
  `.build/w26-on1-powexp-metal`) was byte-identical on op272/op326 (0 px).
- **Checks/builds:** both Release archs built; `tests.test_trace` 157 pass /
  10 skip; `tests.test_live` 28 pass including both arch `eu4-live-host`
  controls; `tests.test_rendering` 54 pass / 2 skip including the three new
  half-tie regression tests (`test_msaa_unorm_resolve_matches_gl_half_tie_rounding`,
  `test_msaa_unorm_resolve_matches_gl_rgb_half_tie_rounding` and
  `test_msaa_rgb8_unorm_resolve_matches_gl_rgb_half_tie_rounding`);
  `tests.test_shader_translation` 15 pass; combined rendering+live+translation
  run 97 tests OK / 2 skip. This is diagnostic replay evidence, not an O/G/M
  settlement or qualification; active progress question remains null and the
  latest retained settlement remains
  `6c8b2159-0aac-41f9-a474-28279bd96497` (`applicable: false`).

### Window 24: pinned-save gameplay boundary, matched op0 clear and retained resolve diagnostic (2026-12-30)

- **Live route and receipts:** the bound pinned-save scenario was active in the
  effective capture request (save SHA-256 `a04bc2e8…`). Fresh authentic original
  GL runs all completed operationally ok/settled with isolation, process reaping,
  and settings/continuation restoration:
  - `evidence:dsh-capture-pkno0w7s/acquisition` (skip 3000, frames 1): 363 ops
    (9 clear, 352 draw, 1 frame, 1 transfer), 26 programs, 1171 resources, 151
    textures; frame SHA-256 `d8cd94c3…`, start presentation 3001.
  - `evidence:dsh-capture-6mgtxq5f/acquisition` (skip 3000, frames 2): 707 ops
    (18 clear, 685 draw, 2 frame, 2 transfer), 27 programs, 1792 resources, 152
    textures; frame0 SHA-256 `4433361e…`. G-replay observations at frame
    boundaries op361 and op706 differ at 1,471,185 px (max 247), showing the
    scene changes between captured frames; the fresh 36a G↔O control below
    bounds replay-vs-O offset at 5,959 px.
  - `evidence:dsh-capture-j8qetiaf/acquisition` (skip 4500, frames 1): 423 ops
    (412 draws), 26 programs, 151 textures; frame SHA-256 `db54ad7e…`.
  - `evidence:dsh-capture-36anawn2/acquisition` (skip 8000, frames 1): 353 ops
    (9 clear, 342 draw, 1 frame, 1 transfer), 29 programs, 1206 resources, 157
    textures; frame SHA-256 `7e7a95e3…`; G replay
    `.build/w31-36a-replay-gl/result.bgra` differs from the authentic O frame
    at 5,959 px, max 12, MAE 0.003224.
  Full-frame scene inputs therefore remain unmatched across independent original
  runs: the retained `iwe6aj56`/`z8rh34gi` frames differ at 1,489,380 px, and
  the fresh skip 3000/4500/8000 frames all have distinct hashes and different
  map views. The four-frame sequence
  `evidence:dsh-capture-ge64d_ra/acquisition` (skip 3000, frames 4, 1490 ops:
  36 clear, 1446 draw, 4 frame, 4 transfer; 27 programs, 156 textures) has
  authentic frame hashes `490d33b6…`, `5d9cecf3…`, `36691d97…`, `bbb74906…`.
  G replay observations at frame boundaries 343/727/1108/1489
  (`5c0250ab…`, `19a5ad62…`, `052ec3b9…`, `6fb9b480…`; `.build/w32-seq-gl2`)
  differ between every consecutive pair at 1,477,303–1,488,130 px (max
  239–254, MAE 13.62–19.12), and `.build/w32-frames.png` shows the map view
  continuously pan/zooming across frames. No cumulative live G/M full-frame
  comparison was started. Each G replay observation compared diagnostically
  against its corresponding authentic O frame differs at only 10,512 / 11,798
  / 11,193 / 10,587 px (max 10 / 11 / 16 / 12, MAE 0.001982 / 0.002929 /
  0.002695 / 0.002611, alpha mismatches 0), confirming that the large
  consecutive-frame mismatch is real scene motion rather than reconstructed-G
  drift.
- **Narrowed matched gameplay effect:** operation 0 in both
  `evidence:dsh-capture-iwe6aj56/acquisition` and
  `evidence:dsh-capture-z8rh34gi/acquisition` is an identical `_GfxClear` on
  target-0: 1728×1117 RGB8 (`internal_format: 32849`, `color_bits [8,8,8,0]`,
  depth 32, samples 1), color `[0,0,0,0]`, depth 1, stencil 0, mask 16640,
  enabled scissor `[0,0,1728,1117]`, viewport `[0,0,1728,1117]`, same blend/
  depth/cull/GL state; no preceding operations on target-0. Later consumers
  start at op44 (`iwe6aj56`) and op43 (`z8rh34gi`), reflecting one extra
  pre-clear operation in the former. The op0 caller identity was not traced;
  the clear parameters match the previously settled caller `0x10c86cf`
  depth-attached RGB8 clear, but downstream consumer shader/texture/uniform
  contents and direct authentic-O target pixel readback remain unverified in
  this workload scope.
- **Retained fallback test:** with live inputs unmatched, the matched-input
  retained two-frame workload was used for the resolve destination diagnostic
  recorded in `docs/knowledge/gfx/textures/_GfxResolve.md` Window 24: fresh G
  replay observations are byte-identical to `.build/resolve-g1`, current M
  replay observations changed from pre-fix `.build/resolve-m1` at
  20,789 / 22,957 px, and G↔M destination differences remain 930,311 / 928,643
  px (improved from 938,971 / 938,635 px), so the effect remains diagnostic and
  needs a matched-source MSAA/caps[10] consumer.
- **Matched-input gameplay replay (Window 25):** translation of the retained
  pinned-save gameplay workload `evidence:dsh-capture-ge64d_ra/acquisition`
  into `.build/w32-translate` succeeded for 27 programs. Exclusive-M replay
  initially stopped at operation 49 (nonzero indexed base vertex), then at
  operation 232 (translated fragment alpha test). Native base-vertex
  forwarding and translated-fragment alpha-test support were implemented in
  `renderer/engine/gfx_draw.cpp`, `renderer/live/eu4_metal_live.mm` and
  `renderer/metal/backend.mm`; new exact GL/Metal regressions
  `test_indexed_nonzero_base_vertex_matches_gl` and
  `test_alpha_test_discards_failed_fragments` cover base vertex and all eight
  GL alpha comparison operators (241 affected tests OK, 12 skipped; Sprite
  alpha test still explicitly refused). Full exclusive-M replay
  `.build/w37-seq-metal` now completes all 1,490 operations and produces four
  frame observations at 343/727/1108/1489. Matched-input G↔M comparisons
  against `.build/w32-seq-gl2` are diagnostic non-exact: 313,188 / 469,438 /
  487,627 / 503,017 mismatched pixels, max 34 / 34 / 39 / 35, MAE 0.176371 /
  0.245018 / 0.251601 / 0.260222, alpha mismatches 0. Early probes
  `.build/w38-early-{gl,metal}`, `.build/w39-ops-{gl,metal}`,
  `.build/w40-ops-{gl,metal}` and `.build/w41-ops-{gl,metal}` place the first
  mismatch at operation 38 (`program-6` terrain, 417 px, max 17, alpha 0),
  1,719 px by operation 41, then a jump to 310,473 px at operation 43
  (`program-8` WATER pass, max 17, MAE 0.268438, alpha 0, extent
  x=0,y=550,w=994,h=555); observed operations 44, 47, 48 and 49 retain
  operation 43's target-1 hashes, so the op49 nonzero base-vertex border draw
  adds no target-1 change.
  Immediately before the water draw (op42, `.build/w42-tgt-{gl,metal}`),
  target-3 is exact 0 px and target-0 differs only 8,141 px max 1 (alpha 0),
  while target-1 is at 1,719 px max 20, so the 310,473-px jump arises inside
  the program-8 water pass rather than from a shadow-map input. Two M-only
  diagnostic translated-program controls at op43 — replacing program-8
  `waterHeight /= 0.367451…` with reciprocal multiply `*= 2.721451…`
  (`.build/w43-water-div`, replay `.build/w43-water-div-metal2`) and replacing
  all fragment `fast::` with `metal::` (`.build/w43-water-metalnorm`, replay
  `.build/w43-water-metalnorm-metal`), and replacing fragment `powr(` with
  `metal::pow(` (`.build/w43-water-pow`, replay `.build/w43-water-pow-metal`)
  — each leave output byte-identical to M (`a43b6f59…`, 0 px), ruling out
  those division/math-rounding paths.
  Retained wmq op272 (`eu4_inspect`) has alpha_test disabled and shares the
  base 11-sampler water family (without ge64d's two extra province samplers),
  so Window 21's retained water negatives (center_no_perspective and
  anisotropy=1 worsen; powexp identical; sub-LSB normal differences amplify)
  corroborate the attribution. G replay remains within 10,512–11,798 px of
  authentic O frames; the dominant water-pass residual is consistent with the
  previously documented legacy-GL vs Metal water/varying-interpolation
  precision frontier and needs matched-input water controls before any
  frame-settlement claim (see `docs/knowledge/gfx/draw/_GfxDrawIndexed.md`
  Window 25).
- **Live stability-mask check (Window 25):** fresh cumulative-G live frame
  `evidence:dsh-gl-aydp08uw/gl-live` (site `all`, skip 3000, frames 1; 458 ops,
  28 programs, frame `da2b117e…`, library `00235f76…`) anchored to
  `_GfxPresent` caller `0x149db0e` invocation 3001 paired with independent O
  frames `dsh-capture-pkno0w7s` (reference), `dsh-capture-6mgtxq5f` (stability
  reference) and `dsh-capture-ge64d_ra` (held-out). Reviewed stability
  comparison `f8a2dc54` with pkno/6mg references found 476,862 stable pixels
  (24.7056%) but held-out ge64 mismatched 39,168 (status
  `unstable_held_out`; G mismatched 34,305, agreement 92.8061%; full O↔G
  mismatch 1,450,686 px, max 255, MAE 13.0948). Expanding the mask to four
  independent O references (`iwe6aj56`, `z8rh34gi`, `pkno0w7s`, `6mgtxq5f`)
  with `ge64d_ra` held out narrowed the stable set to 431,920 px (22.3772%);
  held-out still mismatched 358 px (agreement 99.9171%) and G mismatched 469
  px (agreement 99.8914%), still `unstable_held_out`. Live full-frame inputs
  and even the O-only stable subset remain unestablished at this boundary.
- **Single-sample water control (round 6):** current-host `.build/w46-wmq-op272-{gl,metal}`
  (wmqm7sic, target-1 4× MSAA) leaves op272 residual **930,369 px, max 75,
  MAE 1.044755, alpha 0** (G `006b1d6a…` vs M `ae6f98c4…`), while
  `.build/w45-wmq-s1-{gl,metal}` on `.build/w23-wmq-s1` (target-1 `samples=1`)
  gives op272 **929,102 px, max 101, MAE 1.045114, alpha 0** (G `a6167955…` vs
  M `79a12140…`), only 1,267 px different from the 4× control; single-sample
  frame op325/326 is 829,881 px (op653/654 829,428 px). The water-pass residual
  is therefore essentially independent of MSAA resolve and occurs in
  single-sample shading/sampling, supporting the varying-interpolation
  precision attribution. In the same single-sample run op19/op20 reproduce
  the prior 65 px / max 74 / MAE 0.0003186 control exactly.
- **Current-host retained wmq regression check (round 5):** replaying retained
  `wmqm7sic` on current M host `36674173…` (`.build/w44-wmq-metal`, current
  program `.build/w22-wmq-translate/program.json`) keeps op19/op20 hashes
  identical (`01e8856e…`/`3f8b20d3…`); op325/326 residual is 830,888 px (prior
  `.build/w27-wmq-seq-metal` 830,889 px; 8 pixels changed max 1 between hosts)
  and op653/654 remains 830,098 px. No material regression from Window 25's
  translated-fragment alpha wrapper; diagnostic only, no settlement.
- **Verified state:** candidate source changes implement native Metal nonzero
  indexed base vertex in `renderer/engine/gfx_draw.cpp`,
  `renderer/live/eu4_metal_live.mm` and translated-fragment alpha test in
  `renderer/metal/backend.mm`, with new regressions
  `test_indexed_nonzero_base_vertex_matches_gl` and
  `test_alpha_test_discards_failed_fragments`. Both Release archs rebuilt;
  Window 25 code/tests/docs were auto-committed at round 1 (`7628066`);
  subsequent doc-only checkpoints include `39d4316`, `381d09b`, `61c2161`.
  Artifacts/hosts:
  G `00235f76…` and GL host `b8d3849d…` unchanged; M library `acf90cfe…`,
  Metal host arm64 `36674173…`, x86_64 `3237f2d4…`, live hosts arm64
  `90fbced4…`, x86_64 `029843dd…`, direct-workload arm64 `7a01e547…`. Latest
  retained progress settlement is `829596a6-8f4c-46f9-921a-934ae0b575d1`
  (`applicable: true`, reviewed `ogm` `clear-target-pixels`; see
  `_GfxClear.md`), replacing `95b13179…` invalidated only by the alpha-test M
  rebuild.
