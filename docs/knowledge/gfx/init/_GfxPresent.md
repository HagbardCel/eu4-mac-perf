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
