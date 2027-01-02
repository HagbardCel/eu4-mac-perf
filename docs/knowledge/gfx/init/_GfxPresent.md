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
general shared compatibility emulation, not a digest-specific shader path
(superseded: [row order and resolve](#row-order-and-resolve-rounding-explain-the-residual-2027-01-02)). The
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

### Row order and resolve rounding explain the residual (2027-01-02)

Two causes, both measured on an Apple M5 Max with macOS 27, replace the
explanation above by interpolation precision that only an emulated rasterizer
could match:

- **Row order.** Apple's GL renders a framebuffer object bottom-up. Metal
  interpolates and covers pixels identically only if it renders in the same
  order. One 1728x1117 triangle with a varying written as `fract(uv)`, GL
  framebuffer object against Metal:

  | Triangle | Samples | Metal top-down | Metal bottom-up |
  | --- | ---: | ---: | ---: |
  | Full screen | 1 | 11,712 differing | 0 |
  | Skewed | 1 | 3,166 | 0 |
  | Skewed | 4 | 4,162 | 144, by one level |

  The backend renders every target top-down. That is right for the window: in the
  loading screens of `dsh-gl-ys1pruvt` top-down agrees with the original, and
  bottom-up changes 239 pixels of the first frame.
- **Resolve.** Those 144 pixels vanish if the resolve averages the samples in a
  shader instead of using Metal's fixed-function resolve, which rounds ties
  differently. With the shader, 70 of 70 presentations that Metal reaches in
  `dsh-gl-ys1pruvt` equal the original. Before it, 68 of them differed in two
  pixels by one level. The backend now resolves this way; the 4x control in
  `tests/test_rendering.py` fails with the former resolve.

**Row order is implemented (2027-01-02).** The backend renders every target that
is not the window in GL's row order, through a negative-height viewport with the
front-face winding reversed, so such a texture's row *r* is GL's row *r*.
Sampling needs no coordinate rewrite in either translator, `dFdy` takes its sign
from the target, and observations of these targets have origin `lower_left`.
This replaces the sampled-target mirroring described in the sections above.

Replaying `dsh-gl-ys1pruvt` on the Metal shadow against G, together with the two
unconfirmed sample corrections (mip levels and indexed base vertex), gave:

| Call | Target | Differing pixels before | After |
| --- | --- | ---: | ---: |
| 12,575 | 629x286 offscreen, first culled draw | none | none |
| 23,267 | 1728x1117 offscreen | 5,718 | 3,729 |
| 12,957 | 615x34 offscreen | 5, by one level | 5, by one level |
| 24,016 | window, terrain program | 3,526 | 3,526 |

So row order does not explain the five pixels of call 12,957. **Open:** that
difference, the remainder at call 23,267, and the window draws from call 24,016,
which leave the resolve destination at call 28,574 unequal. The 70 presentations
before it match.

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

### Window 11 first presentation on the MSAA candidate

The reviewed `present-cpu-transition` comparison was exact at invocations
1 and 2, caller `0x149db0e`, on the experimental Window 11 build. The
corresponding O/G/M trace suffixes are `36h6a1z3` / `b9fereff` /
`361w6nvg` and `dxznled_` / `op68pf3g` / `6x1ajc30`. Both Metal
receipts retained the first presented image, `checkpoint-present.bgra`
(`c668b054e87e…`). Comparing both files with the authentic original
`dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra` yielded **0 / 1,930,176**
differing pixels after normalizing row origin. The second receipt counts two
presentations, but its image still comes from the first presentation.
Second-frame pixels and offscreen resolve content remain unobserved.
See [the capability review](../textures/_GfxResolve.md#window-11-default-drawable-msaa-experiment).

### 8x multisampling and edge coverage in replay (2027-01-02)

The live default is 8x MSAA. In the recorded Venice scene only the window is
multisampled: all 40 engine render targets request 0 samples. The Metal backend
admits 1, 4 and 8 samples and refuses other counts, including 2x, which the Metal
settings query still reports as supported. Native controls cover creation,
clears, resolves and standalone copies at 4x and 8x, and presentation of an 8x
back buffer. Shared fixtures give exact GL/Metal results at both counts for
partial clears, resolve rounding, a slanted edge, standalone copies and resolves
into single-sample targets.

A slanted edge in an offscreen multisampled target is exact only when both
renderers use the same row order, because the sample positions are not
vertically symmetric. With top-down Metal offscreen targets, before PR #407, a
synthetic fixture on an Apple M5 Max differed on 83 pixels at 4x and 113 at 8x
(64x64); Metal drawing the mirrored triangle, flipped back, matched GL on every
pixel. With GL's row order it is exact.
