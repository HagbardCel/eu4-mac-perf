# Source budget

## Current policy: role-separated cumulative source budget (2026-12-18)

This section holds the binding harness rules for [AGENTS.md §4](../AGENTS.md#4-budget-and-approval). Use it before changing the harness, scientific tools or reusable workbench. Autonomous migration follows [§4](../AGENTS.md#4-budget-and-approval) directly. The architectural aspiration is 29,500 maintained LOC.

**Cumulative accounting.** At `bd719b90`, B0 = 54,390 maintained LOC including tests. Exclude ordinary documentation. Use the existing [Git census](#reproducing-the-census). Report gross additions, removals and net by responsibility from the previous checkpoint and cumulatively from B0.

- Harness account `H_t = B0 + Σ ΔH_i` includes only harness changes.
- Migration account `M_t = Σ ΔM_i` is informational. Migration additions and deletions never affect harness capacity.
- Total census `C_t = H_t + M_t` records both roles for architectural oversight.

**Harness limits.** The Window 18 remediation change (stacked on PR #387) has
operator approval for up to **165 net harness LOC** in that scope (**72,553 LOC**
working ceiling) and uses **74 LOC**, reconciled to **72,462 harness LOC**
(**91 below** the working ceiling). The deferred snapshot preflight change has
operator approval for up to **234 net harness LOC** in that scope and uses
**234 LOC**, for a working census of **72,696 harness LOC**. The
vertex-buffer lifetime change has
operator approval for up to **400 net harness LOC** in that scope and uses
**399 LOC**, for a working census of **72,388 harness LOC**. The Window 17 display preflight change has operator approval
for up to **115 net harness LOC** in that scope. It uses **115 LOC**, for a
working census of **71,989 harness LOC**. The Window 16 ceiling is reconciled to
the final corrected census: **71,874 LOC** (measured **71,874 LOC**, **0 below** the ceiling;
**+327** over PR #384's `71,547 LOC` at `4f7bacdd`, comprising **+114**
enabling and **+213** tests). The reviewed head `7942008d` measured **71,705
LOC** (**+158**: **+60** enabling, **+98** tests); the PR #385 review
corrections consolidate the status formatter and add **+169 LOC** (**+54**
enabling, **+115** tests) to the final corrected census. Earlier Window 15
ceiling was
**71,547 LOC** (measured **71,547 LOC**, **0 below** the
ceiling; **+371** over PR #383's `71,176 LOC` at `7f0cbb80` and Window 13 PR
2's **71,181 LOC** ceiling). The PR #384 review accepted the minimal necessary
extension for the four localized corrections with no discretionary capacity;
the earlier provisional **71,480 LOC** measured **71,473 LOC** (**+297**)
before those corrections. The final PR #382 head carries corrected PR #381
(`74575700`, 71,180 LOC, 1 below the ceiling), the reviewed PR #380
consolidation (`76c3dc41`, 70,401 LOC), and the capture changes (70,733 LOC,
448 below the ceiling). Every promoted revision is below the approved ceiling.
Earlier approved increases remain: +289 LOC for PR #379 (70,601 → 70,890),
6,035 LOC for PR #378 (64,566 → 70,601), 1,506 LOC from 63,060 for PR #378
including Window 10 tooling fixes T1–T3, and 3,220 LOC from 59,780 for PR #376
(`c245449a` → `af34bcb6`). Only measured harness savings free capacity for
other work. Preserve historical records. Report any breach and resolve it
before further growth. Promotion and merge require compliance with the
approved ceiling.

The [temporary overlap terms](#approved-source-allowance-and-reconciliation) allow up to 500 LOC in aggregate for an identified replacement with a retirement test. Track peak and outstanding excess across checkpoints, sessions and PRs without renewal. Reconcile on retirement, normally by session close. Obtain prior operator approval to exceed the allowance or overlap. Report the required increase, peak, outstanding overlap and retirement condition. Never compress formatting or weaken independent controls to fit.

**Growth justification.** Justify net enabling and test growth. Over 200 net enabling LOC or 500 net total harness LOC, individually or cumulatively, requires written justification within the allowance. These thresholds grant no extra capacity and require no repeated approval on their own. Follow the [shared approval procedure](../AGENTS.md#4-budget-and-approval) for protected changes and exceptions.

### Growth approval request fields

Before work requiring approval begins, document the immediate need, existing owners, reuse and consolidation options, external tools considered, simplest alternative and omissions, estimated added/removed/net scientific, enabling and test LOC, retired implementations and verification plan. Report actuals and deviations afterward. Never split work to evade cumulative rules. Approval covers only the specified scope. Continue independent authorized work while waiting.

### Live shadow outer loop, Phase 0 candidate (2026-12-31, approval requested)

Implements the Phase 0 harness in a new PR for the operator-requested
[Live Shadow Outer Loop](plans/live-shadow-outer-loop.md): a `gl-shadow` direct
acquisition mode, shadow entry transactions with callable original trampolines,
observer-owned compiled-index coverage/issue/frame evidence, explicit
time/size limits, candidate/launch/receipt admission, an
independent-context reconstructed-GL shadow runtime with independent state and
shared GL readback comparisons, and DSH routing to the new mode. The persistent
candidate's complete **36-site** renderer inventory, its shared
`gfx_create_sampler` engine rule, the corresponding `LIVE_CONTRACTS` and their
controls/dossiers are carried forward from `b72d411`.

The review corrections consolidate the registration/dispatch identities in
`renderer/live/gl_live_sites.h`; produce default blend/depth/raster states
through shared backend-independent `gfx_state` rules instead of copying O
state; classify explicit external master inputs; bound shared constant-buffer
aliases to their maximum extent; record full-width typed arguments and consumed
inputs; separate preparation failures, missing producers, callable
missing-boundary stubs and actual reconstructed dispatches; make isolation and
context-restoration failures terminal operational stops; bind presentations to
the active engine invocation, actual context, thread and drawable with one
frame-carried presentation identity; reconcile six established-ABI missing
boundaries and four ABI-uncertain fail-closed gates; extract the shared MSAA
readback/state-preservation helper; share shader-stage and header-identity
comparison rules in `validation/function_compare.py`; merge candidate symbol
inspection; and make DSH shadow authorization explicit with
`--live-gl-shadow`. The existing `gl-live` replacement semantics, O capture
semantics, validator authority and evidence ownership are unchanged. Temporary
overlap is zero. Retirement: the new shadow-only hooks and runtime remain until
the live shadow/replay loop is cut over under Phase 4.

The second review correction pass shares the invisible native GL drawable with
G (independent share group, offscreen window never ordered onscreen, strict
extent/encoding/depth/stencil/sample verification against O, default-framebuffer
`GL_BACK` readback and mirrored private flush excluded from O's presentation
stream); replaces the O master copy with an explicit initial master whose
state snapshots and capabilities are observed in G, keeps produced bindings
across calls and compares them by mapped identity, records destroyed-binding
tombstones and stale-slot records across address reuse, and validates render
state lifetimes; records one ordered outcome per invocation through the first
issue with derived counters and separate post-issue O coverage; binds
presentation verdicts and callable missing-boundary immediate work to the
verified frame/issue evidence; preserves typed argument bits and upload-range
evidence; reads compressed texture formats 1–6 through the engine GLEW entry;
derives the Python registration inventory from the authoritative C++ rows;
shares state layout/padding contracts; and adds the reproduced verifier
negatives, incomplete present-readback diagnostic, fractional-width and missed
G binding transition controls. The first accepting run from clean `7b6822ed`
matched 72 consecutive engine presentations exactly before reaching the
established missing boundary `_GfxDraw2dLines`; the final corrected run from
`36b69bd6` reproduces it below.

The third review correction pass extracts the observer's bound-level texture
descriptor and checked compressed/uncompressed read into the shared
`renderer/gl/readback.h` helper, verifies format, extent and driver-reported
compressed size before allocation, restores pixel-pack state on every return
and lets the shadow supply its resolved GLEW entry; deletes the shadow's local
block-size calculation and unchecked reader; keeps one G drawable context for
Phase 0, applies `GL_FRAMEBUFFER_SRGB` changes in place and stops incomplete
before touching the context on extent or attachment-format changes; compacts
the observer report to one contiguous invocation sequence with site IDs tied to
the committed hook table, contiguous-index outcome updates and per-present
comparison results, deleting the parallel invocation index, repeated per-call
selector/entry/hook fields and native selector/presentation aggregates; and
tightens the verifier to require the full consecutive prefix, active
same-thread parents, one matching O/G comparison for every present before a
credited issue, zero missing observations, failures only at the issue itself,
and the full typed ABI and named input extents for every callable
missing-boundary contract. The authentic `observation.json` fell from
14,298,175 bytes to 9,320,386 bytes with the 4,259,046-byte shadow report
containing 4,219,675 bytes of invocation records and 34,029 bytes of post-issue
coverage.

The fourth review correction pass restores `GL_READ_BUFFER` for the default
framebuffer and compares admitted O/G texture level descriptors before payloads
(format or extent divergence is a resource divergence; an unobservable
descriptor is incomplete), derives shadow-boundary kind and ABI from the
authoritative registration, requires the callable-missing disposition and the
pinned `_GfxDraw2dLines` glEnd witness with full-width arguments and zero-valued
unused slots, and enforces single-thread shadow ownership with serialized
sequence admission and deadline settlement before publication. It deletes the
per-thread default-FBO indirection, unused `g_started`/`g_shadow_samples`, the
duplicate observation error drain, and the parallel Python argument-type table.
The authentic `observation.json` remains 9,320,386 bytes.

| Role / Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| **Transferred candidate work (prior measured, unchanged)** | **2,171** | **348** | **+1,823** |
| **Incremental Phase 0 harness before this correction pass** | **7,287** | **203** | **+7,084** |
| **Review correction pass** | **3,000** | **1,033** | **+1,967** |
| — Live shadow runtime and transition integration (`renderer/live/`) | 1,166 | 448 | +718 |
| — Acquisition, observer and adapter (`tools/capture*`, `tools/candidate.py`, `renderer/adapter_gl.mm`) | 778 | 375 | +403 |
| — Shared native drawable helper (`renderer/gl/drawable.*`) | 311 | 0 | +311 |
| — Engine master/state contracts (`renderer/engine/gfx_state*`, `gfx_init_metal.cpp`) | 144 | 62 | +82 |
| — Harness controls (`tests/test_capture.py`) | 389 | 111 | +278 |
| — Qualification and shared contracts (`validation/`) | 202 | 31 | +171 |
| — Build (`CMakeLists.txt`) | 10 | 6 | +4 |
| **Third review correction pass** | **1,190** | **829** | **+361** |
| — Live shadow runtime and transition integration (`renderer/live/`) | 241 | 129 | +112 |
| — Acquisition, observer and adapter (`tools/capture*`) | 457 | 531 | -74 |
| — Shared GL readback helper (`renderer/gl/readback.h`) | 148 | 0 | +148 |
| — Harness controls (`tests/test_capture.py`) | 206 | 169 | +37 |
| — Qualification and native controls (`validation/live_host.mm`) | 138 | 0 | +138 |
| **Fourth review correction pass** | **708** | **188** | **+520** |
| — Live shadow runtime and transition integration (`renderer/live/`) | 228 | 71 | +157 |
| — Acquisition, observer and adapter (`tools/capture*`, `tools/candidate.py`) | 331 | 102 | +229 |
| — Shared GL readback helper (`renderer/gl/readback.h`) | 5 | 9 | -4 |
| — Harness controls (`tests/`) | 63 | 4 | +59 |
| — Qualification and native controls (`validation/live_host.mm`) | 77 | 0 | +77 |
| — Build (`CMakeLists.txt`) | 4 | 2 | +2 |
| **Total maintained source census (transferred + incremental)** | **14,356** | **2,601** | **+11,755** |

The grouped census measures **88,456** maintained LOC at baseline `a2c543d7`
and **100,211** at this candidate: **+11,755 net maintained LOC** (gross
+14,356/−2,601). Of that increase, **1,823 net LOC** is the persistent
candidate's transferred renderer/qualification/test work listed above,
reported separately so it is not presented as new harness design. The
incremental Phase 0 harness is **+9,932 net harness LOC** (+12,185/−2,253):
+7,084 before the review correction passes, +1,967 in the second review
correction pass, +361 in this third pass and +520 in this fourth pass. The plan
estimate was 1,150–2,200 net harness LOC; the measured incremental harness
exceeds the estimate maximum by 7,732. The review correction passes include
edits to transferred files (`validation/function_compare.py` and
`renderer/live/eu4_gl_live.cpp`) attributed to the harness correction rather
than increasing the prior transfer figure; the total reconciles by
attribution. No budget capacity is claimed by this section until approval is
recorded. **Operator approval for the incremental harness increase is required
before merge; no such approval has been granted in this session.** The
consolidation removals reduced duplicate runtime/verification code, but the
required native and Python negative controls and clean-route fixes increased
the test footprint; the net increase is reported as measured, not compressed to
fit an allowance.

Verification (candidate worktree): both Release architectures build; the full
Python suite passes 419 tests with 4 skipped; `eu4-live-host` passes 460 arm64
/ 467 x86-64 native checks including the shared native-drawable equivalence
control (single-sample and MSAA, two presentations, deliberate G-only change),
the drawable lifecycle control (in-place sRGB toggle and resize refusal after
creating a live G shader and texture without recreating the context), shared
texture readback controls (compressed size mismatch, cubemap face identity,
bound pixel-pack buffer state restoration, default read-buffer restoration with
a distinct FBO bound, linear/sRGB descriptor divergence and actual compressed
readback), actual shadow execution, foreign-owner refusal, deadline settlement
without premature publication, default-state production, shared constant-buffer
aliases, recycled index lifecycle, single-sample presentation, typed
fractional-width and upload-range evidence, missed G binding transition,
missing-boundary and missing-producer attribution, master self-pointer/reset
isolation, terminal isolation/restoration failure exits and all 46 shadow
prefixes; DSH plugin integration passes 35/35; `git diff --check` is clean. The
final clean-revision operator-bound acquisition at `36b69bd6` (acquisition
`/Users/fabian/eu4-science/research/dsh-gl-yaemdv4_/gl-shadow`) passed with
`worktree_dirty: false` and `build_current: true`, all 46 hooks installed, 35
selectors reached across 48,049 invocations (195 nested, 47,853 reconstructed
dispatches, one unimplemented callable boundary, zero dispatch failures,
preparation failures or missing producers), and 72 consecutive exact
presentation matches out of 73 observed (zero mismatched or missing). The
first attributable discrepancy is `missing_implementation` for the established
callable boundary `_GfxDraw2dLines` at invocation 48049 (`caller_rva
0x149d738`, `entry_rva 0x15ead87`, presentation 72), with O continuing to
presentation 48571 and retaining its 1728×1117 issue frame
(`790b415c6093abb34dc4f300d492147aaf46fd7b553023350bce3525558196e4`,
7,720,704 bytes); the verifier accepts outcome `discrepancy`, the process was
reaped and display settings and continuation were restored. The earlier
`dsh-gl-hj9ln_5m` acquisition from `25164097` remains retained but is
superseded by the review-correction fixes; the earlier `dsh-gl-afnza30_` frame
divergence was an offscreen-FBO drawable artifact and is superseded;
intermediate diagnostics before `36b69bd6` are not accepted. The historical
acquisition `dsh-gl-09jv3dov` remains retained as historical diagnosis. The
`36b69bd6` result predates the refactor and is superseded by the final clean
review-correction acquisition at `986e510a` recorded below; it remains
retained as historical evidence.

### Charter and PR #396 refactor (2027-01-01)

The [AGENTS.md](../AGENTS.md) charter rework is commit `d000d485` on
`docs/agents-charter`; it condenses the charter to 86 lines, moves procedural
detail into the charter branch and this
budget, and leaves `AGENTS.migration.md` byte-identical. Documentation is
outside the source census, so that commit has no harness LOC effect.

The follow-on PR #396 refactor splits the backend-neutral shadow lifecycle and
engine master contract into `renderer/live/shadow_core.{h,cpp}`, leaves the GL
context/drawable/readback adapter in `renderer/live/eu4_gl_shadow.cpp`,
generates missing/uncertain boundary stubs from the authoritative site rows,
relocates native controls to `validation/shadow_controls.mm`, removes the
capture-interposer deadline test block, makes the Python boundary verifier
table-driven and fixes identifier/type parsing in `tools/candidate.py`. The
measured change against `efb8c7ce` is:

| Refactor scope | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Live shadow core, GL adapter, headers and deleted duplicate contract (`renderer/live/`) | 1,693 | 2,825 | −1,132 |
| Native shadow controls relocated to `validation/` | 930 | 3 | +927 |
| Python verifier and candidate argument parser (`tools/capture.py`, `tools/candidate.py`) | 42 | 76 | −34 |
| Python shadow tests (`tests/test_capture.py`) | 102 | 42 | +60 |
| Capture observer (`tools/capture/gl_interpose.mm`) | 48 | 60 | −12 |
| Build wiring (`CMakeLists.txt`) | 4 | 2 | +2 |
| **Total** | **2,819** | **3,008** | **−189** |

The grouped census is **100,022** maintained LOC after the refactor, against
**100,211** at `efb8c7ce` and **88,456** at `a2c543d7`. The PR #396 incremental
harness is therefore **9,743 net harness LOC** (100,022 − 88,456 − 1,823
transferred), down 189 from 9,932. The plan's estimated target was
approximately 6,400–6,850 incremental harness LOC; the actual remains
**2,893–3,343 above that target**. The refactor did not meet the planned
−3,100 to −3,500 reduction: relocating the test suite moves lines rather than
removing them, and the GL adapter still retains the per-site prepare/finish
boundaries. The remainder is reported as measured rather than compressed.
Operator approval for the incremental harness increase remains required before
merge; this refactor supplies none.

Verification after the refactor: both Release architectures build; the full
Python suite passes 420 tests with 4 skipped; `eu4-live-host` passes 459 arm64
/ 466 x86-64 native checks; DSH plugin integration passes 35/35; `git diff
--check` is clean. The clean authentic `gl-shadow` result at `36b69bd6` is
retained as pre-refactor evidence; the review corrections and final clean
reacquisition are recorded below.

### PR #396 review corrections (2027-01-01, approval required)

The post-refactor review required one owning invocation, context, thread and
order model for consequential O work; verified dispositions for nested calls;
reusable first-issue and contract evidence; and exact byte accounting. This
correction pass:

- binds O submissions and lifecycle resource mutations to the active
  invocation, engine context, thread and pre-issue order; admits the documented
  independent startup paths (the pinned SDL renderer-create, GL
  texture-create/update, SDL splash and graphics-settings probe ranges, plus
  AppKit-owned independent contexts identified by caller image) and treats any
  other unowned pre-issue effect as incomplete;
- records parent-owned delegation routes, counts delegated calls separately,
  and stops incomplete for undelegated or off-route nested calls; derives the
  public presentation and site counts from the verified invocation sequence;
- retains complete typed missing-boundary inputs, `_GfxDraw2dLines`
  vertices/color/width and the glEnd witness; retains render-target and upload
  contract projections validated against `validation/function_compare.py`; and
  pairs each dispatched clear or transfer with its O/G witness. Each
  established missing implementation remains a callable G body returning the
  missing-implementation outcome;
- accounts the serialized observation plus retained payloads against
  `max_bytes`, reserves 64 KiB for an incomplete receipt, selects a bounded
  truncated receipt when needed, applies the remaining-session budget to shadow
  duration, and returns the verified `presentations`/`sites` counts;
- consolidates the effective upload-count fallback in
  `renderer/engine/gfx_set_vertex_buffers.hpp`, removes the unused generic
  missing-input helper, and shares the startup/caller evidence validation.

The correction pass is measured against `444baed8`:

| Correction scope | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Live shadow runtime and transition integration (`renderer/live/`) | 211 | 86 | +125 |
| Acquisition, observer and adapter (`tools/capture*`, `tools/candidate.py`) | 952 | 75 | +877 |
| Engine upload-count owner (`renderer/engine/gfx_set_vertex_buffers.hpp`) | 7 | 0 | +7 |
| Harness controls (`tests/test_capture.py`) | 318 | 20 | +298 |
| Qualification native control (`validation/shadow_controls.mm`) | 1 | 1 | 0 |
| **Total** | **1,489** | **182** | **+1,307** |

The grouped census is **101,329** maintained LOC after this pass, against
**100,022** at `444baed8`, **100,211** at `efb8c7ce` and **88,456** at
`a2c543d7`. The PR #396 incremental harness is therefore **11,050 net harness
LOC** (101,329 − 88,456 − 1,823 transferred), up **1,307** from 9,743 after the
refactor. The plan target was approximately 6,400–6,850 incremental harness LOC;
the actual remains **4,200–4,650 above** that target. The correction pass adds
runtime evidence and negative controls rather than claiming new budget capacity.
Operator approval for the incremental harness increase remains required before
merge; no approval has been granted in this session.

Verification: both Release architectures build; the full Python suite passes
427 tests with 4 skipped; `eu4-live-host` passes 459 arm64 / 466 x86-64 native
checks; DSH plugin integration passes 35/35; `git diff --check` is clean. The
clean final acquisition at `986e510a`
(`/Users/fabian/eu4-science/research/dsh-gl-7h4lxl19/gl-shadow`) has
`worktree_dirty: false` and `build_current: true`, all 46 hooks installed, 35
selectors reached across 48,049 invocations (195 parent-owned nested calls,
47,853 reconstructed dispatches, one callable missing boundary, zero dispatch
failures, preparation failures or missing producers), and 201 matched O/G
clear/transfer pairs (199 clears and 2 transfers). The shared native drawable
matched 72 consecutive engine presentations exactly out of 73 observed; the
first issue is `missing_implementation` for `_GfxDraw2dLines` at invocation
48049 (`caller_rva 0x149d738`, `entry_rva 0x15ead87`, presentation 72). O
continued to the next completed post-issue presentation at invocation 48571 and
retained its 1728×1117 O-only frame (`cca7fb0cbcb84c40ed5f3cdb85a3dbf379f0b0d1613ccf8d29db231e41a55922`,
7,720,704 bytes); `observation.json` is 13,434,219 bytes and retained bytes are
21,154,923, within the 256 MiB request limit. The process was reaped, display
settings and continuation were restored, and the earlier `36b69bd6`
acquisition and intermediate diagnostics remain retained but are superseded.

### PR #396 consolidation audit (2027-01-01)

The consolidation audit in
[live-shadow-outer-loop.md](plans/live-shadow-outer-loop.md#consolidation-audit-for-pr-396)
was applied against `d3865e3f` (101,329 maintained LOC; 11,050 incremental
Phase 0 harness LOC). It generates the 36 live entry wrappers from the site
rows, shares the prefix literals and one registration view, consolidates master
and resource preparation/finish mechanics, moves EU4 master/state/shader and
constant-buffer interpretation out of `shadow_core` into the GL adapter, and
makes startup/delivery ownership, missing-boundary inputs, and contract
projections typed and shared. The boundary move is accounted as a matched
move, not as a saving.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Live shadow runtime and GL adapters (`renderer/live/`) | 1,203 | 1,808 | −605 |
| Acquisition, observers and trusted readers (`tools/capture*`, `tools/candidate.py`) | 319 | 258 | +61 |
| Qualification (`validation/function_compare.py`, `validation/shadow_controls.mm`) | 12 | 7 | +5 |
| Harness controls (`tests/test_capture.py`) | 14 | 9 | +5 |
| **Total** | **1,548** | **2,082** | **−534** |

The grouped census is **100,795** maintained LOC, a net reduction of **534**
from `d3865e3f`. The PR #396 incremental harness is therefore **10,516 net
harness LOC** (100,795 − 88,456 − 1,823). This is **91 above** the plan's
10,425 upper bound and **396 above** its 10,120 lower bound. The live
runtime/adapters saved 605 net LOC; the acquisition, qualification and test
changes required by typed boundary and registration evidence added 71 net LOC
instead of the 210–325 savings estimated for that part of the audit. The
shortfall is reported as measured; no formatting compression or removal of
surviving controls was used to close it.

Verification: both Release architectures build; `eu4-live-host` passes 459
arm64 / 466 x86-64 native checks; the full Python suite passes 427 tests with
4 skipped; DSH plugin integration passes 35/35; the `shadow_core` domain-purity
grep returns no matches; and `git diff --check` is clean. No fresh authentic
`gl-shadow` acquisition was run in this coding session, so `986e510a` remains
historical evidence rather than acceptance of this revision. Final merge still
requires an authentic reacquisition through the operator-bound live session and
operator approval of the incremental harness budget.

### Live-shadow rework (2027-01-01, operator-approved plan, ceiling not yet set)

The approved scope: take the outer loop out of DSH, let an exported G body
activate a site, fold clean frames and separate shadow transport from per-site
rules. Measured with the census below against PR head `9295a32a`:

| Responsibility | Net LOC |
| --- | ---: |
| Live runtime and adapters | +164 |
| Acquisition (includes `tools/shadow_loop.py`) | +218 |
| Qualification | +76 |
| Shared | +17 |
| Tests | +42 |
| DSH | -10 |
| **Total** | **+507** |

The rework did not reduce the PR: the tree is 101,302 LOC, 12,846 above
`redevelopment`. Not done: a generated site inventory replacing the C parser in
`tools/candidate.py`, typed issue fields replacing the `k=v;` detail string and
removal of ordering checks duplicated between observer and verifier.

### Shadow adapter corrections and harness guard (2027-01-01, operator-approved plan)

Approved on condition that observation trust and replay capture do not suffer.
Corrects the optional adapters, adds their controls and refuses a candidate that
changes the harness. Census: 101,339 (`95b03d4b`) to 101,624 (**+285**: live
+51, qualification +190, acquisition +23, tests +21). Proposed removals were
dropped because each one removed a check or diagnostic; no reduction results.
The ceiling was unapproved at this point; see the next entry.

### Phase 1 scenario record and replay (2027-01-01, approved)

The operator approved [phase 1](plans/boundary-scenario-replay.md): recording
the first issue's inputs in a live shadow run and replaying them offline, with a
ceiling of **103,300 maintained LOC**, an estimate of 1,000 to 1,550 net lines
and up to three live runs. No consolidation precedes it. Census: **103,200**,
+1,488 over 101,712 and **100 below** the ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Live shadow runtime (record, draw check, bind) | 13,424 | 13,812 | +388 |
| Acquisition and replay | 13,887 | 14,277 | +390 |
| Qualification (replay host and controls) | 14,259 | 14,848 | +589 |
| Tests | 28,409 | 28,512 | +103 |
| Build | 325 | 343 | +18 |

Nothing is retired: no earlier path reproduces a live issue offline.

The PR #398 review fixes (completeness check, draw buffer refusal, original
presentation size, close failure) were approved with one further live run and a
ceiling of **103,450**. Census: **103,337**, +137 (acquisition +20, live +23,
qualification +38, tests +56), **113 below** the ceiling.

The second review's fixes (call order digest, draw target extent, `EU4SCN2`):
census **103,398**, +61 (acquisition +10, live +9, qualification +14, tests +28),
**52 below** the ceiling.

The third review's fixes (run snapshots, recalled draw target size): census
**103,439**, +41 (acquisition +6, qualification +11, tests +24), **11 below**
the ceiling.

The fourth review's fixes (verified copies of every input, strict original
observations, a separate occupied status with one deadline, role-named copies):
census **103,447**, +8 (live −15, acquisition +8, qualification −24, tests +39),
**3 below** the ceiling. Removing value fallbacks that no recording used and
sharing one drawable setup between the fixtures pays for most of the controls.

The fifth review's fix (an observation left unused by the issue call): census
**103,450**, +3 (acquisition +1, qualification +2), **at** the ceiling.

### Phase 2 autonomous inner loop (2027-01-02, approved with the merge of PR #400)

The operator requested [phase 2](plans/autonomous-inner-loop.md) with its
estimate of 900 to 1,750 net lines. Census: **104,960**, +1,510 over 103,450.
PR #400 asked for a ceiling of **105,000** and for the trust boundary change below;
the operator then ordered its review and merge. **40 below** that ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (assignment, checker, scenario views, handoff) | 14,322 | 14,986 | +664 |
| Agent (launcher and plugin of the inner profile) | 3,022 | 3,341 | +319 |
| Build (profile overlay, provisioning) | 343 | 448 | +105 |
| Live runtime (installer moved to its own file) | 13,829 | 13,849 | +20 |
| Research (disassembly) | 4,446 | 4,505 | +59 |
| Qualification | 14,889 | 14,883 | -6 |
| Tests | 28,659 | 29,008 | +349 |

The review's fixes are +56 of this: admitting a library that implements an
optional site, disassembly pages that end between instructions, endless candidate
code as a failed check, stopping a check before DSH is killed at the deadline, and
refusing a late edit before it is committed.

Retired: the harness file list and its diff in `tools/shadow_loop.py`; the
checker's composed build makes every other file trusted. The goal-driven session
overlaps the inner loop until phase 4 removes it.

### Phase 3 live exercise of the loop (2027-01-02, approved with the merge of PR #402)

The operator requested [phase 3](plans/live-shadow-replay-loop.md). Census:
**105,238**, +278 over phase 2's 104,960. PR #402 asked for a ceiling of
**105,300** and for the four changes below; the operator then ordered its review
and merge. **62 below** that ceiling.
[Phase 4](plans/live-shadow-replay-loop.md) removes about 6,000 lines again.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (launch control, verification, recording limits) | 14,986 | 15,109 | +123 |
| Live runtime (equal passes, parallel recording, input evidence) | 13,849 | 13,865 | +16 |
| Qualification | 14,883 | 14,884 | +1 |
| Research (constants in a disassembly) | 4,505 | 4,515 | +10 |
| Shared (loop, restoration) | 5,016 | 5,077 | +61 |
| Tests | 29,008 | 29,075 | +67 |

- **Observation of the original.** `glFinish` after each draw and clear also runs
  in the original's context.
- **Launch control.** A command file for `speed` and `autosave="NEVER"` during a
  launch, both restored afterwards.
- **Verification rule.** A correction stays pending while other functions'
  discrepancies end its frame first, at most once per allowed correction.
- **Recording limit.** 8 GiB instead of 2 GiB.

### Phase 4 cutover to the inner loop (2027-01-02, approved with the merge of PR #403)

Census: **98,919**, -6,319 against phase 3's 105,238. The goal-driven DSH session
had no use beside the loops, so its launcher, plugin, profile, brief and tests are
gone. PR #403 asked for the cutover and for a ceiling of **99,500**; the operator
then ordered its review and merge. **581 below** that ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (session-only gate and tool override) | 15,109 | 15,100 | -9 |
| Agent (launcher, plugin) | 3,341 | 325 | -3,016 |
| Build (profile overlay, provisioning) | 448 | 348 | -100 |
| Research (unused tool override) | 4,515 | 4,514 | -1 |
| Shared (agent evidence mode, cancellation) | 5,077 | 5,065 | -12 |
| Tests (session, launcher, plugin) | 29,075 | 25,894 | -3,181 |

- **Retired obligations.** The
  [roadmap](plans/live-shadow-replay-loop.md#phase-4--cut-over-and-remove-redundant-functionality)
  names the surviving control for each. Three end without one: the early warning
  about validator ABI drift, the G-before-M gate inside a session, and goal
  continuation with its reserve.
- **Cancellation.** `tools/process.py` can give a command time to stop its own
  workers. The loop uses it for DSH, so cancelling no longer leaves a check running.

### PR #396 ceiling approval and folding check (2027-01-01, approved)

The operator approved a ceiling of **102,000 maintained LOC** for PR #396. This
covers the Phase 0 growth recorded above, including the transferred renderer
work. The folding check and its controls bring the census to **101,712** (+88:
acquisition +51, qualification +37), **288 below** the ceiling.

### Pinned in-game route and DSH capture diagnosis (2026-12-29, approved)

The operator requested the in-game route, in-profile capture-tool diagnosis and
next-window steering as one harness PR. Because it changes launch and sandbox
policy, this is the documented prior approval for that scope: bind one pinned
save and bounded game arguments into the isolated live envelope
(`tools/live_session.py`, `tools/original_process.py`,
`tools/trace/function_trace.py`, `dsh/run.py`); resolve `nm`/`otool` through
the admitted toolchain and expose their refusal detail instead of treating a
tool failure as a request error, while admitting Homebrew configuration reads
for Node under Seatbelt (`tools/candidate.py`, `dsh/run.py`); and record the
one-scene/one-fallback priority in the migration brief and standing goal
(`AGENTS.migration.md`, `dsh/run.py`). The restore owner keeps the previous
continuation file and removes the scenario copy; settings, display, focus
guard and cleanup owners are unchanged. Review corrections tighten restoration
to preserve unexpected continuation edits, wait for verified termination, use
a fresh owned save copy, bind resolved tool paths into privileged workers,
classify dependency-inspection failures operationally, and retain scenario
identity in admissions/requests/receipts. Actual growth is **+976 net harness
LOC** (+494 enabling, +482 tests), bringing the working census to **73,672
harness LOC**, with **14,282 migration LOC** (informational) and **87,954 total
LOC**. The enabling growth exceeds 200 LOC because the route
must preserve the existing launch envelope and restore user data; no
alternative smaller integration existed without weakening those safeguards.
Temporary overlap is zero. Verification: focused Python suites
(`tests.test_live`, `tests.test_launcher`, the affected `tests.test_capture`
and `tests.test_trace` methods), `node --test dsh/plugin/tests/`, and
`git diff --check`; two original GL launches remain the operator preflight
before the autonomous window.


### Base-vertex capture and immediate-line review corrections (2026-12-30, approved)

Operator approval for the stacked PR #391 and PR #392 scope: preserve base
vertices in original OpenGL capture/replay, capture/replay legacy immediate
lines, and address their review corrections — propagate immediate-line
observation execution failures as failed transactions, reject immediate-line
buffer aliasing, add fail-closed `glVertexAttrib*` interposition, explicitly
initialize and harden line observation, reset line raster state in shared GL
replay, and expand the regression controls. The operator approves exceeding
the 73,672 harness ceiling for this scope, with a working ceiling of **74,176
harness LOC**. Against the `b9e1781d` baseline, the stacked diff measures
**+538 additions, −34 removals, net +504 harness LOC** (**+422/−26, net +396
enabling**; tests **+116/−8, net +108**, including PR #391's +5 and PR #392's
+103). The final working census is **74,176 harness LOC**, **14,282 migration
LOC** (informational) and **88,458 total LOC**. Temporary overlap is zero.
Enabling growth exceeds 200 net LOC because the capture and admission contract
must retain exact observed state and fail closed; the reviewed alternatives
would weaken protected boundaries. Verification: both Release architectures
build; focused `tests.test_capture` 57/57; full Python suite 393 tests passed
(18 skipped); `git diff --check`.

### Window 18 harness remediation & PR #387–#388 review fixes (stacked on PR #387)

Addresses the Window 18 remediation and PR #387–#388 review corrections against
the restacked PR #387 head `0fc3ce03` (**+74 net harness LOC**, **91 below**
the 165 allowance and compliant working ceiling; **0** migration LOC; **0**
temporary overlap; **0** `TRUSTED_ABI` edits). The Mach-O snapshot preflight,
selector/wrapper/RVA index, and their tests are deferred as a separately
approved change:

- **Status reconciliation & cancellation (`dsh/plugin/{progress,session,tools}.js`):**
  Shares one `reconcileSettlement` path, surfaces compact `applicable_reason`,
  and passes the status call's composed signal so an aborted proof is neither
  published nor cached and does not fail the session.
- **Exit-3 diagnostic, Seatbelt skip & migration brief (`tools/trace.py`, `tests/test_function.py`, `AGENTS.migration.md`, `dsh/README.md`):**
  Reports an unexpected post-launch `gl-live` exit 3 without `gl_refusal` as an
  operational startup/install failure, skips protected frozen corpus permission
  failures cleanly, and documents preserving historical evidence, reusing
  original traces with the required witness, and refreshing only candidate
  traces or comparisons needed for an applicable proof.
- **Parameterized controls (`dsh/plugin/tests/integration.test.js`, `tests/test_{trace,function}.py`):**
  Covers status reconciliation after `edit`/`bash`, abort while proof is
  pending, `applicable_reason` states, and post-launch `gl-live` exit-3
  diagnostics.

| Role / Responsibility | Added from `0fc3ce03` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Status reconciliation, `applicable_reason` & cancellation (`dsh/plugin/{progress,session,tools}.js`) | 39 | 22 | +17 |
| Harness — Exit-3 diagnostic, DSH/Seatbelt controls (`tools/trace.py`, `dsh/plugin/tests/integration.test.js`, `tests/test_{function,trace}.py`) | 73 | 16 | +57 |
| **Total Harness (ΔH)** | **112** | **38** | **+74** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **72,462 LOC** (**+18,072** from B0), migration **14,356 LOC**,
total **86,818 LOC**. Temporary overlap is zero.

Verification (integration checkout, restacked on PR #387 `0fc3ce03`):
- **Builds:** both Release architectures build from the shared PR #387 base.
- **DSH integration suite:** `node --test dsh/plugin/tests/integration.test.js`
  passed **35/35** including the 12 KiB rendered `AGENTS.migration.md` check
  (`11,961` raw bytes, `12,275` rendered).
- **Focused Python:** `python3.14 -m unittest tests.test_trace tests.test_function`
  passed **143/143**; `python3.14 -m unittest tests.test_capture` passed
  **52/52**.
- **Native self-tests:** not rerun here because this environment has no
  available Metal device; authentic EU4 execution remains unverified.

### Deferred Mach-O snapshot preflight (approved)

Reviews the snapshot-backed Mach-O preflight, selector/wrapper/RVA index, and
their tests deferred from PR #388. Relative to PR #388 head `839f6d13` it adds
**+234 net harness LOC** (255 added, 21 removed) and **−74 migration LOC**
(`renderer/live/eu4_gl_live.cpp`, 36 added, 110 removed). Operator approved
this separate allowance. Preflight runs on the digest-verified snapshot with
cancellation and deadline, validates selector, wrapper and RVA, reads the
executable UUID from the verified snapshot before finalizing request receipts,
and refuses older GL libraries without the embedded index when validation is
requested. The working census is **72,696 harness LOC** (**+18,306** from B0),
**14,282 migration LOC**, total **86,978 LOC**; temporary overlap is zero.

### Vertex-buffer lifetime evidence

The existing LLDB observer now matches the allocator's return of the exact
entry header pointer on the traced thread. It samples buffer liveness
separately before and after the same call. The samples reuse GL's object query
and Metal's adapter registry and backend slot. The reviewed comparison and
settlement proof require both effects and supersede the candidate's header-byte
heuristic. The reviewed comparison excludes each run's distinct GL name and
settlement recomputes provisional negative controls, preserving explicit
invocation shifts and matching saved invocations to admitted observations; the
debugger-safe backend lock and bounded probe timeout preserve liveness sampling
under Rosetta. The
native stop matcher also handles two breakpoints at one return address. The
fixed probes share the existing deadline, process and display owners. No
observer dependency, new launch, or `TRUSTED_ABI` change is needed.

| Role / Responsibility | Added from `0505fdc6` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — LLDB observer, backend liveness and reviewed proof | 248 | 17 | +231 |
| Harness — Comparator, settlement and native host controls | 175 | 7 | +168 |
| **Total Harness (ΔH)** | **423** | **24** | **+399** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **72,388 LOC** (**+17,998** from B0), migration **14,356 LOC**,
total **86,744 LOC**. Temporary overlap is zero. The change needs distinct
proof for a free and a backend retirement, plus controls that withhold credit
when either observation is absent. The allowance is specific to this change.

### Window 17 display preflight recovery

Extends the existing shared display owner and replaces the ambiguous
`display_observation_incomplete` refusal. The existing display probe, lease,
deadline, and launch and restoration receipts carry the observation through
capture and trace. Only a classified transient display observation is retried.
The focused controls cover retry eligibility, cancellation, deadline, receipt
retention, terminal tool output, and continued stop on unsettled operation.

| Role / Responsibility | Added from `53adc9ba` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Shared display preflight, capture, and trace | 85 | 28 | +57 |
| Harness — Operational tool response and launch record | 3 | 1 | +2 |
| Harness — Existing Python and DSH controls | 93 | 37 | +56 |
| **Total Harness (ΔH)** | **181** | **66** | **+115** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,989 LOC** (**+17,599** from B0), migration **14,356 LOC**,
total **86,345 LOC**. Temporary overlap is zero. The review follow-up added
five enabling and eight test lines net.

Both architecture builds are current. DSH passed 35/35 checks, and focused
Python checks passed 58 with three host process-state skips. Verification was
local.

The separate baseline comparison reproduced the same 19 native fixture failures
on `53adc9ba` and the PR checkout with the same binaries.

### Window 16 harness, progression & ergonomics remediation (`redevelopment`, 2026-12-29)

Addresses the P0 harness defects and P1 ergonomics bottlenecks diagnosed from
autonomous Window 15 (`session-b01cee50`, `93422ee → 048c0fd`) and Window 16
(`session-1cbd4764`, `b587f5ee → 4e0e8343`; integration base `4f7bacdd`;
**+327 net harness LOC** including **+169 for the PR #385 review corrections**,
**0** migration LOC, **0** temporary overlap, at the reconciled **71,874 LOC**
ceiling):

- **Explicit `--offline` launch gate & early validation (`dsh/run.py`):**
  Requires `--offline` when `--live-*` flags are omitted, detects default-valued
  `--live-timeout 120` and `--live-capture-mode gl` as explicit live flags,
  rejects bare and conflicting `--offline` + `--live-*` launches immediately
  after argument parsing (before `resolve`, locks, or admission), and prints an
  explicit offline-only summary.
- **Consistent offline live-tool omission, completion boundary & session notice (`dsh/plugin/{index,tools,session}.js`):**
  Passes the single `live`/`liveAvailable` flag into both `activeDefinitions()`
  invocations (`createSession` and `mountTools`), omits `eu4_trace`/`eu4_capture`
  when offline while retaining defense-in-depth `argv` guards, injects an
  offline-only notice in `agent/pre-step`, ignores reconciliation-written
  `invalidated`/`rejection_reasons` fields in `settlementKey()` so a single
  reconciliation settles cleanly, refuses `update_goal(complete)` on
  non-applicable settlements (after checking pending jobs/reconciliation), and
  refuses `update_goal(complete)` in offline-only sessions while leaving
  expiry, checkpoints and genuine blockers available.
- **Non-resurrecting reconciliation, tri-state `status` & replacement summary (`dsh/plugin/progress.js`):**
  Replaces `reopenIfInvalid()` with `reconcileSettlement()`, preserving the R10
  `proof.evaluated` check while storing `invalidated` + concrete
  `rejection_reasons` only on transitions without resurrecting stale settlements
  onto `active`. Keeps `open`/`defer` free of proof checks on stale settlements
  and returns a compact inline `status` view whose `applicable` is
  `true` (current reconciliation established), `false` (checked and rejected)
  or `null` (not yet established, including after mutations, pending jobs or
  during another investigation), reusing session settlement-key/background-job
  checks without triggering proof work. Preserves historical rejection reasons,
  keeps scientific identifiers exact (question/comparison IDs, entry/caller
  RVAs, effect names, dossier paths), limits complete entries with counts for
  dependencies, recent results, deferred investigations and effect lists,
  shortens only descriptive question prose, leaves exceptional outputs to the
  DSH spill fallback, keeps stored state lossless, reuses one
  `settlementSummary()` for status and `replaced_settlement`, and instructs
  preserving unresolved obligations on root replacement.
- **Shared `_library_state()` & granular GPU proof rejection reasons (`validation/function_compare.py`):**
  Shares `_library_state()` across CPU and GPU proof checks (enforcing canonical
  library paths for both), extracts `_gpu_progress_rejection()` with specific
  contract/revision/library/admission/pixel diagnostic causes, and removes the
  test-only `_gpu_progress_admissible()` wrapper.
- **Positive & negative controls (`tests/test_{launcher,capture,compare}.py`, `dsh/plugin/tests/integration.test.js`):**
  Covers bare/default-flag/conflicting `--offline` launches before admission/locks,
  6 granular GPU proof rejection subtests on the existing
  `test_native_o_g_m_progression_acceptance` fixture, canonicalized `gpu-lib-`
  fixture path in `test_compare.py`, offline tool omission/notice with an
  offline-without-settlement completion negative control, stale/mutation/pending
  job/successful reconciliation/investigation status applicability, historical
  rejection reasons, replacement of an O/G-only settlement by an O/G/M
  settlement, non-resurrecting `ogm`/`og_only` reconciliation,
  `settlementKey()` stability, and a large-state compact `status` stress test
  preserving exact real effect names and dossier references.

| Role / Responsibility | Added from `4f7bacdd` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Launcher `--offline` gate & early validation (`dsh/run.py`) | 25 | 14 | +11 |
| Harness — Offline live-tool omission, notice, completion boundary & applicability (`dsh/plugin/{index,tools,session}.js`) | 29 | 11 | +18 |
| Harness — Reconciliation, tri-state `status` & replacement summary (`dsh/plugin/progress.js`) | 102 | 27 | +75 |
| Harness — Shared `_library_state()` & granular GPU rejection reasons (`validation/function_compare.py`) | 55 | 45 | +10 |
| Harness — Parameterized positive & negative controls (`tests/test_{launcher,capture,compare}.py`, `dsh/plugin/tests/integration.test.js`) | 261 | 48 | +213 |
| **Total Harness (ΔH)** | **472** | **145** | **+327** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,874 LOC** (`H_t`; **+327** from `4f7bacdd` `71,547`, comprising
**+114** enabling and **+213** tests; **+169** over the reviewed head
`7942008d`'s 71,705, at the reconciled `71,874` ceiling, cumulative **+17,484**
from B0 `54,390`; temporary overlap **0**), migration **14,356 LOC** (`M_t`,
informational), total **86,230 LOC** (`C_t`). Documentation
(`AGENTS.migration.md` at 11,893 raw bytes ≤ 12 KiB rendered, `dsh/README.md`,
`docs/budget.md`) is outside the census.
Zero `TRUSTED_ABI` files modified.

Verification (integration checkout, corrected PR #385 head):
- **Builds:** both Release architectures current (`ninja: no work to do.`).
- **DSH integration suite:** `node --test dsh/plugin/tests/integration.test.js` passed **35/35** (including 12 KiB rendered `AGENTS.migration.md` check, offline omission/notice/completion negative control, tri-state status applicability and historical reasons, replacement summary with shared `settlementSummary()`, non-resurrecting reconciliation, `settlementKey()` stability, and a large-state compact `status` test with exact effect-name and dossier-path preservation).
- **Capture tests:** `python3.14 -m unittest tests.test_capture.CaptureRoleRoutingTests.test_native_o_g_m_progression_acceptance` passed (**1/1** including all 6 GPU proof subtests).
- **Compare tests:** `python3.14 -m unittest tests.test_compare` passed (**11/11**).
- **Prior full Python run (reviewed head):** `python3.14 -m unittest discover -s tests` ran **372 tests (367 passed, 4 skipped GHIDRA/JAVA-dependent, 1 failure in `tests/test_compare.py` due to non-canonical macOS `/var/folders` symlink fixture path)**; fixed with `.resolve()` (0 net LOC) and re-verified above.

### Window 15 harness, progression & ergonomics remediation (`redevelopment`, 2026-12-28)

Addresses the issues diagnosed from autonomous Window 15 (`session-b01cee50`,
candidate `93422ee → 048c0fd`; integration base `7f0cbb80`; **+371 net harness
LOC** including **+74** for the PR #384 review corrections, **0** migration
LOC, **0** temporary overlap, at the reconciled **71,547 LOC** ceiling):

- **GL capture deadline scientific classification (`tools/original_process.py`, `tools/capture.py`):**
  Preserves `stopping_reason` (`"deadline"`/`"exited"`) and `failure=None` when
  `run_capture()` finishes without observation under verified isolation, loaded
  libraries, and clean exit (never cancelled). In `_verify()`, marks genuinely
  absent observations (`observation_absent == True`) under clean
  `"deadline"`/`"exited"`, no operational errors, and verified settlement as
  `scientific.status = "incomplete"` (`operational.ok = True`, `ok = False`).
  Existing but non-regular `observation.json` artifacts are rejected through
  `admitted_output_file()` rather than classified as absent; present-but-malformed
  or identity-inconsistent observations remain distinct, and missing isolation/libraries,
  crashes, nonzero exits, cancellation, uncertain reaping, and restoration
  failures remain strictly operational. Retained `dsh-capture-pw2npv52` is untouched.
- **General `og_only` settlement, read-only `status` & scope-matched Metal admission (`dsh/plugin/{progress,tools,session}.js`):**
  Extends `covered()` to distinguish O/G-only from full O/G/M correspondence and
  `reviewed` provenance, adds `og_only: true` on `settle` (`correspondence: "og"`,
  `metal_correspondence: "unestablished"`; nested `og_only` dependencies retain
  full O/G/M obligations for parent settlement), reconciles `reopenIfInvalid()`
  against each settlement's correspondence level, adds zero-mutation/no-proof-worker
  `action: "status"`, scope-matches scientific Metal admission only for direct
  `eu4_trace`/`eu4_capture` `metal-live` requests against the active
  `stage: "metal"` investigation (read-only `eu4_inspect` discovery is exempt;
  `explore` retained for concrete existing-Metal diagnostics), and refuses
  `update_goal(complete)` when the latest root settlement is
  `correspondence: "og"` (without affecting O/G settlement, checkpoints,
  expiry, or opening subsequent investigations).
- **Prepared Metal admission boundary (`tools/capture.py`, `dsh/plugin/tools.js`):**
  Normal Metal captures require the direct `mode`/selection request interface;
  prepared request directories remain available for O/G, direct
  `prepared_association` is retained, and prepared Metal execution is admitted
  only through the exploratory diagnostic route. Autonomous prepared captures
  carry explicit `scientificMetal: false` unless `explore` intervenes, and the
  trusted acquisition layer refuses that denial before launch, so an unrelated
  prepared Metal target cannot reuse the active investigation's scope.
- **Bounded `eu4_inspect` direct-Metal & declared workload metadata (`tools/evidence.py`):**
  Exposes `direct_observation`, `direct_window`, and `direct_failed` in
  `METAL_REPORT_FIELDS`, consolidates `_format_workload_summary()`, and attaches
  admitted `workload` summaries (`declared: True`, safe `omitted` fallback) to
  individual `inspect_metal_capture`/`inspect_gl_capture` calls only (never
  during `inventory()` discovery). Workload metadata uses its own 8 MiB bound
  while retaining all file admission checks and the oversized-file fallback.
- **Parameterized positive & negative controls (`tests/test_{capture,evidence}.py`, `dsh/plugin/tests/integration.test.js`):**
  Covers 30 table-driven `gl`/`gl-live` incomplete-vs-operational scenarios
  (including non-regular observation artifacts and unsettled deadlines),
  `direct_*` and bounded/invalid/symlinked/oversized `workload.json` inspection
  across the 4 MiB receipt and 8 MiB workload bounds, `inventory()` isolation,
  `eu4_progress status`, `og_only` settlement/reopen/checkpoint/`update_goal(complete)`
  refusal, nested dependency full transition, scope-matched normal Metal admission
  and read-only Metal evidence discovery during O/G, prepared Metal direct-interface
  and exploratory boundaries, and exploratory diagnostic boundaries.

| Role / Responsibility | Added from `7f0cbb80` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — GL capture deadline classification & non-regular observation handling (`tools/original_process.py`, `tools/capture.py`) | 15 | 3 | +12 |
| Harness — `eu4_progress` `og_only`/`status`, scope-matched admission, prepared-Metal capture boundary & `update_goal(complete)` check (`dsh/plugin/{progress,tools,session}.js`) | 78 | 17 | +61 |
| Harness — `eu4_inspect` direct fields & bounded declared workload summary (`tools/evidence.py`) | 28 | 15 | +13 |
| Harness — Parameterized positive & negative controls (`tests/test_{capture,evidence}.py`, `dsh/plugin/tests/integration.test.js`) | 294 | 9 | +285 |
| **Total Harness (ΔH)** | **415** | **44** | **+371** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,547 LOC** (`H_t`; **+371** from `7f0cbb80` `71,176`, at the
reconciled `71,547` ceiling, cumulative **+17,157** from B0 `54,390`;
temporary overlap **0**), migration **14,356 LOC** (`M_t`, informational), total
**85,903 LOC** (`C_t`). Documentation (`AGENTS.migration.md` at 11,960 bytes ≤
12 KiB rendered, `dsh/README.md`, `docs/budget.md`) is outside the census.
Zero `TRUSTED_ABI` files modified.

Verification (integration checkout):
- **Builds:** both Release architectures current (`ninja: no work to do.`).
- **Python suite:** `python3.14 -m unittest discover -s tests` passed **372 tests (368 passed, 4 skipped GHIDRA/JAVA-dependent, 0 failures, 0 errors, 250.8 s)**.
- **Extended controls:** the parameterized capture control covers **30 scenarios** (including non-regular observation artifacts and unsettled deadlines); the trusted acquisition refuses denied prepared Metal before launch while exploration remains permitted.
- **DSH integration suite:** `node --test dsh/plugin/tests/integration.test.js` passed **34/34** (including 12 KiB instruction-loader check, read-only Metal evidence discovery during O/G, and prepared-Metal admission controls).

### Window 14 harness, adapter and ergonomics remediation (PR #383, `harness/window14-remediation`, 2026-12-28)

Remediates the issues diagnosed from autonomous Window 14 (`session-16640f21`,
candidate `777e976` → `a2bbe2b`; integration base `5768da22`) plus PR #383
review findings R01–R10 and consolidations (**+443 net harness LOC**, **0**
migration LOC, **0** temporary overlap, **5 LOC below** the existing
**71,181 LOC** ceiling with no ceiling increase):

- **Metal live request key-count bound (`renderer/live/eu4_metal_live.mm`):**
  Removed the redundant hardcoded `dict.count > 9` cap, relying on the exact
  `dict.count != expected` validation. Native `EU4_TEST_METAL_CONFIG` controls
  cover 10-key direct clear, 14-key max config, and an extra-key refusal.
- **MSAA clear-witness admission, rejection diagnostics, stderr preview & Metal artifact count (`tools/capture.py`, `tools/compare.py`, `validation/function_compare.py`):**
  Admitted supported `1×` and `4×` full-color clears (`ADMITTED_CLEAR_SAMPLES = (1, 4)`, shared with `validation/function_compare.py`; matching sample counts required; establishes **resolved color-pixel** correspondence only, not per-sample or depth/stencil contents) through single-path `_clear_effect_witness_detail()` reusing `_effective_clear_aspects()` and shared `_apply_clear_witness()` (obsolete `_clear_effect_witness()` wrapper removed). Surfaces diagnostic `clear_witness_rejection` when both sides are unqualified and inside `EvidenceError` on one-sided anchor mismatch (R07), truly bounded `stream.read(limit)` `game.stderr` preview on `failed`/`crash` operational outcomes (R08, ignoring symlinks), and verified direct workload count in `_verify_metal()["artifacts"]`.
- **Progress settlement reconciliation, validator drift & sandbox `python3` PATH (`dsh/plugin/{progress,session,tools}.js`, `dsh/run.py`):**
  Consolidated `records()` and `settlement()`, added `reopenIfInvalid()` (refusing unevaluated records), `reconcile()`, and validated active-question prerequisites before reconciliation (R05). Wires `evaluateProof()` via `setProofCheck()` on `pre-step`, gated by `settlementKey()` including `mutationSeq` (incremented on mutating tools and enforced synchronously on `update_goal(complete)`, R04). Active background jobs (`activeJobs()`) clear cached reconciliation and refuse `update_goal(complete)` until jobs finish and fresh reconciliation runs (R09); `classifyStatic` validates that the `--progress` proof worker accounts for every submitted record ID exactly once across `applicable` and `rejected`, deriving `proof.evaluated` from the validated response and failing operationally on incomplete/malformed payloads (R10). Distinguishes launch-time integration drift (refresh validator) from candidate drift (`eu4_qualify` rejects differing interfaces, R06). Resolves Homebrew `libexec/bin/python3` from the unresolved interpreter path, verifies identity against the bound interpreter, and checks `python3` through `PATH` in the startup sandbox probe (R02).
- **Unified `eu4_inspect` classification, filtering & DSH contract (`tools/evidence.py`, `dsh/plugin/tools.js`):**
  Unified capture classification in `_classify_capture()` (preventing raw `gl-live/request.json` from being misclassified as Metal, R03), shared `_capture_request()`, `_inspect_capture_parts()`, and `_DISCOVERY_PREFIXES`, removed flat/nested `observed` duplication, filtered by directory prefix and small request metadata (`--kind`, `--mode`, `--function`, hex/decimal `--caller-rva`) before pagination, added `cleanup` to `inspect_gl_capture` receipts, emitted `inspector_source` for retained evidence (keeping `source` for workspace workloads), and updated `contracts.eu4_inspect` to accept either exclusively (R01).
- **Test consolidation (`tests/test_capture.py`, `dsh/plugin/tests/integration.test.js`):**
  Added shared `run_metal_host()` and `CaptureRoleRoutingTests._write_gl_observation()` helpers across duplicated Metal host and GL observation fixtures (including folding the `_verify_metal()["artifacts"]` check into `test_workload_replay_unavailable_is_operational_across_modes` and the history-budget case into the parameterized byte-boundary loop), and registered `t.after(() => h.finishWriters())` plus local `guard()` in the settlement reconciliation integration test.

| Role / Responsibility | Added from `5768da22` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Metal config upper-bound removal (`renderer/live/eu4_metal_live.mm`) | 1 | 1 | 0 |
| Harness — MSAA clear witness, diagnostics, stderr & artifact count (`tools/capture.py`, `tools/compare.py`, `validation/function_compare.py`) | 105 | 61 | +44 |
| Harness — Settlement reconciliation, R09/R10 guards, drift notice, tool contract & `python3` PATH (`dsh/plugin/{progress,session,tools}.js`, `dsh/run.py`) | 174 | 41 | +133 |
| Harness — Unified `eu4_inspect` classification, filtering, `cleanup` & `inspector_source` (`tools/evidence.py`) | 195 | 79 | +116 |
| Harness — Parameterized positive & negative controls (`tests/test_{capture,compare,evidence,launcher,workload}.py`, `dsh/plugin/tests/integration.test.js`) | 349 | 199 | +150 |
| **Total Harness (ΔH)** | **824** | **381** | **+443** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,176 LOC** (`H_t`; **+443** from `5768da22` `70,733`, **5** below
the approved `71,181` ceiling, cumulative **+16,786** from B0 `54,390`;
temporary overlap **0**), migration **14,356 LOC** (`M_t`, informational), total
**85,532 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md` at
11,907 bytes ≤ 12 KiB, `dsh/README.md`, `docs/budget.md`) are outside the
census.

Verification (final PR #383 code):
- **Builds & native controls:** both Release architectures current (`renderer/live/eu4_metal_live.mm` unchanged since `b626fcc5`); `eu4-live-host` passed **410/410** (`arm64`) and **414/414** (`x86_64`) at `b626fcc5`.
- **Complete automated suites:** Python suite `python3.14 -m unittest discover -s tests` passed **370 tests (366 passed, 4 skipped GHIDRA/JAVA-dependent, 0 failures, 0 errors)**; DSH integration suite `node --test dsh/plugin/tests/integration.test.js` passed **33/33** (including R09 background-job and R10 malformed proof-worker regression tests).
- **Local Mac reproductions:** `python_bin_dir(sys.executable)` returned `/opt/homebrew/opt/python@3.14/libexec/bin` resolving `python3` to `3.14.11`; confined `tools.evidence --kind metal-capture --caller-rva 0x150d6eb --limit 5` returned `inspector_source` (no `source`) with nested-only `requested`/`observed` in sub-second time (returning both `dsh-metal-ela0uz5f` and `dsh-metal-ko2muhjx`).
- **Authorized live 10-key Metal direct-clear verification (at `4352ec52`, `renderer/live/eu4_metal_live.mm` unchanged):** `dsh-metal-ela0uz5f` (`libeu4-metal-live.dylib` `8ac49d09…`) passed harness acceptance (`ok: true`, `operational.ok: true`, `artifacts: 1`, `ops_executed: 13573`, display/settings restored); reviewed comparisons vs retained O (`dsh-capture-lcsneys8`) and G (`dsh-gl-ley6cqxy`) both returned `exact: true`, `0` mismatched pixels, `execution_boundary: "matched"`, and `gpu_effect.disposition: "exact"` (`clear-target-pixels`).

### Window 13 stack capture and Metal remediation (PR #382, stacked on PR #380, 2026-12-28)

`harness/window13-capture-fixes` is stacked on corrected PR #381
(`74575700`); its history includes the reviewed PR #380 consolidation
(`76c3dc41`) followed by the capture changes. The capture stage adds **+308
net harness LOC** from `76c3dc41`; the final branch head also carries corrected
PR #381's **+24 LOC** signal-attribution fix (**0** migration LOC, **0**
temporary overlap):

- **F1 / R3 / R4 — Startup context reanchor (`tools/capture/gl_interpose.mm`, `tests/direct_workload.mm`, `tests/test_capture.py`):** Reanchors only
  across distinct CGL share groups and never after canonical operations or
  retained artifacts. Truly empty transactions reanchor without a clear
  requirement; non-empty discarded startup probes invalidate the drawable and
  require a full defining clear or another supported full-extent transfer.
  Removal of the NSView isolation mechanism makes the policy authoritative and
  simpler. Permitted reanchoring resets the entire `Eu4GlAcquisition` object,
  restores the configured byte limit, clears old context observation metadata
  (`report["context"]` and `report["context_class"]`) and discards old
  lifecycle/observation state while preserving request identity, timing and
  skipped-context counters. The new resource-failure control creates partial
  canonical resource state before the first operation and verifies that the
  next permitted context produces exactly the baseline workload.
- **F5 / R5 — Consolidated deferred Metal overflow and clear semantics (`renderer/live/metal_live_adapter.mm`, `validation/live_host.mm`, `tests/test_capture.py`, `dsh/plugin/tools.js`):** Consolidates deferred
  `"byte_limit"` and `"predecessor operation limit"` handling in
  `capture_problem()`, registers allocation identities once across deferred
  payload serialization, reuses `eu4_gfx_effective_clear_aspects()` with the
  captured target descriptor in the direct-clear path, and removes blanket
  single-clear `max_bytes` guidance. Controls cover oversized buffer, texture
  and program payloads, texture-backed targets allocated after overflow,
  100,000 predecessor operations, partial/masked/multi-submission refusals and
  exact GL/Metal replay of projected workloads.

| Role / Responsibility | Added from `76c3dc41` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Positive share-group startup reset and context metadata (`tools/capture/gl_interpose.mm`) | 47 | 15 | +32 |
| Harness — Consolidated overflow, shared clear semantics and single resource registration (`renderer/live/metal_live_adapter.mm`) | 70 | 18 | +52 |
| Harness — Remove blanket single-clear `max_bytes` hint (`dsh/plugin/tools.js`) | 1 | 1 | 0 |
| Harness — Startup reset and capture regression controls (`tests/direct_workload.mm`, `tests/test_capture.py`, `validation/live_host.mm`) | 237 | 13 | +224 |
| **Total Harness (ΔH)** | **355** | **47** | **+308** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **70,733 LOC** (`H_t`; **+332** from `76c3dc41`, **−157** from
redevelopment `2d68989d` `70,890`, **448** below the approved `71,181`
ceiling, cumulative **+16,343** from B0 `54,390`; temporary overlap **0**),
migration **14,356 LOC** (`M_t`, informational), total **85,089 LOC** (`C_t`).
The capture-stage table is +355/-47 = +308 from `76c3dc41`; the final branch
diff including the corrected PR #381 signal-attribution commit is +417/-85 =
+332.

Authentic reacquisitions against the corrected builds:

- **GL startup failure:** `dsh-capture-dwbdy1bz`, using the read-only pinned
  capture library `window13-339a466f` (`31e1560e…`), completed with 3 skipped
  startup contexts, 1 skipped startup probe submission, drawable invalidation,
  and exact GL/Metal replay of the retained 1728×1117 frame (1,930,176 /
  1,930,176 pixels). Pin: `/Users/fabian/eu4-science/operator/window13-339a466f/libeu4-gl-capture-31e1560e17a3d282f732e41d10d3143e51d6bd7f7fb20ddcb5e77e034465b071.dylib`.
- **Metal direct-clear budget failure:** `dsh-metal-zmxeqhk9`, using candidate
  library `1eb3f105…`, retained the single-clear workload without
  `direct_failed`; GL and Metal replays both matched the retained 629×286
  observation exactly (179,894 / 179,894 pixels).

Verification (final stack): both Release architectures built; `eu4-live-host`
reported **410/414 checks, 0 failures**; the full Python suite passed **367
tests, 4 skipped** (GHIDRA/JAVA-dependent); DSH integration passed **32
tests**; no obsolete comparator, fixture helper, compatibility layer or
temporary characterization artifact remains.

### Shared live function validation consolidation (PR #380, stacked on PR #381, 2026-12-28)

`harness/shared-function-validation` is stacked directly on
`harness/window13-remediation` (`03f0cd9e`, corrected PR #381) and consolidates
all 25 live CPU contracts in `validation/function_compare.py` into shared
`Invocation`/`RegionPair` observation access, shared semantic primitives
(typed decoding, write sets, preservation, identity-word projection, field
comparison, snapshot semantics, effective counts and shader layout), and one
`LiveContract` registry with `compare_live()` as the common path and
`compare_retained()` as the public entry point. CPU effects derive from
contract declarations; the three supplemental GPU associations derive from the
same registry while GPU evaluation, progress and pixel authorities remain
separate. The obsolete `LIVE_EFFECTS`, per-function `compare_*` wrappers and
duplicate fixtures were removed; contract declarations and comparison semantics
remain in the digest-covered comparator file. The reviewed-effect bindings
introduced by Window 13 PR 1 now derive from the contract registry in
`dsh/run.py`, preserving the same effect names. No acquisition, evidence,
progression, qualification, native host or validator behavior was changed;
migration LOC are unchanged and temporary overlap is zero.

Review corrections C1–C4 made the contract evaluator mandatory, removed the
redundant registry `fields` declarations, inlined the single-use
`require_register()` forwarding, removed the unused RVA from normalized
metadata, reused `nonzero=True` for repeated register checks, added the
correlated zero-handle control for `_GfxSetBlendState` alongside the valid
null-RSI case, and reused `_comparison_result()` in evaluators whose result
semantics already matched it.

| Responsibility | Before | Added | Removed | Net |
| --- | ---: | ---: | ---: | ---: |
| Shared comparator infrastructure | 281 | 392 | 100 | +292 |
| Individual function contracts | 2,761 | 1,491 | 2,210 | -719 |
| Common testing fixtures | 0 | 73 | 0 | +73 |
| Specific semantic regression tests | 2,918 | 1,455 | 1,858 | -403 |
| Other maintained source | 65,196 | 3 | 1 | +2 |
| **Total harness** | **71,156** | **3,414** | **4,169** | **-755** |
| **Migration** | **14,356** | **0** | **0** | **0** |

The census uses the [reproducible census](#reproducing-the-census) at
`03f0cd9e` and the working tree: harness **70,401 LOC** (`H_t`; **-755**,
**755** below the approved **71,181 LOC** ceiling; temporary overlap **0**),
migration **14,356 LOC** unchanged (informational), total **84,757 LOC**
(`C_t`). Gross additions/removals are responsibility-local line changes
(relocated or reclassified lines count in both responsibilities); the raw
changed-file diff is +3,615/-4,370. The measured reduction is 95 LOC less than
the lower bound of the 850-1,400 range: retained function-specific normalizers
and evaluators (including texture initialization, clear, rasterizer and
render-target special transitions) remain in "Individual function contracts"
(-719 net), the shared infrastructure adds +292 LOC, and all distinct semantic
regression controls remain in the consolidated test section (-403 net). No
semantic control, padding exclusion or `failed_effects` classification was
removed to fit the estimate.

Temporary characterization used the baseline comparator from `2d68989d`
(`83ed8e6c…`; unchanged through PR #382) loaded outside the maintained source
tree and the current contract fixtures. It exercised **84,161 cases** over all
25 contracts and the three O/G, G/M and O/M directions, including byte-level
entry/exit memory mutations on either side, register mutations, missing
observations, inconsistent pointer identities, and correlated zero-register /
zero-address controls. Dispositions agreed in all 84,161 cases (0 mismatches);
54 same-disposition cases differed only in diagnostic wording, with identical
excluded offsets and failed-effect classifications. The targeted correlated
null-handle control agrees with the baseline as `incomplete` for both null and
non-null RSI state shapes, while the valid null-RSI descriptor remains exact.
The baseline file, characterization script and generated observations were not
committed.

Verification (working tree, 2026-12-28): `tests.test_trace` passes all 135
comparator/fixture controls; the final stacked verification is recorded in
PR #382 after restacking. No live EU4 session or qualification run was launched
by this PR.

### Window 13 harness remediation PR #381 review fixes F2–F4 and R1–R2 (2026-12-28)

Addresses review findings F2–F4 and R1–R2 plus the `AGENTS.migration.md`
Metal-refactor wording note (**+166 net harness LOC** from `c138c2a4`,
**+290 net** from `2d68989d`, **0** migration LOC, **0** temporary overlap):

- **F2 (`tools/original_process.py`, `tests/test_capture.py`):** Rechecks
  `game.poll()` after the `SIGTERM` grace timeout before escalating, delivers
  `SIGTERM` and `SIGKILL` via `os.kill(game.pid, ...)`, and sets owner
  termination or escalation flags only after the corresponding syscall
  succeeds. Signal failures re-poll and record the actual process outcome
  without owner attribution. Controls mock signal delivery for the external-kill
  race and failed syscall, and exercise successful escalation with a real
  orphaned child.
- **F3 (`dsh/run.py`, `dsh/README.md`, `tests/test_launcher.py`):** Makes
  integration-vs-validator `TRUSTED_ABI` drift a non-blocking startup warning
  while keeping `eu4_qualify` authoritative for candidate/validator provenance.
- **F4 / R1 (`dsh/plugin/{progress,tools}.js`, `dsh/plugin/tests/integration.test.js`):**
  Adds explicit `replace_effects: true` correction on `eu4_progress` `advance`
  (requiring `reason`, non-empty `effects`, and a reviewed inventory), protects
  the shared set of recognized effect names from the reviewed contract
  inventory across scope corrections, and independently refuses removal of
  effects represented in retained comparison records. The entry-specific
  inventory remains diagnostic only. Controls cover simultaneous scope/effect
  replacement, correction followed by replacement, and a candidate-specific
  represented effect.
- **R2 (`tools/original_process.py`, `tests/test_capture.py`):** Removes the
  test-specific `subprocess.Popen` cleanup branch; the existing single-owner
  cleanup path uses direct signal syscalls and the regression control mocks the
  signal-delivery mechanism.
- **`AGENTS.migration.md`:** Restores explicit wording requiring Metal-only
  refactor checks to cover every affected material effect and applicable
  O/G/M requirement (11,858 bytes ≤ 12 KiB).

| Role / Responsibility | Added from `c138c2a4` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — `_settle()` signal attribution and escalation (`tools/original_process.py`) | 33 | 18 | +15 |
| Harness — Non-blocking validator ABI drift notice (`dsh/run.py`) | 3 | 3 | 0 |
| Harness — `eu4_progress` constrained `replace_effects` (`dsh/plugin/{progress,tools}.js`) | 19 | 5 | +14 |
| Harness — Direct `_settle()`, drift-warning & `replace_effects` controls (`tests/test_{capture,launcher}.py`, `dsh/plugin/tests/integration.test.js`) | 174 | 37 | +137 |
| **Total Harness (ΔH)** | **229** | **63** | **+166** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,180 LOC** (`H_t`; **+166** from `c138c2a4`, **+290** from
`2d68989d`, cumulative **+16,790** from B0 `54,390`; temporary overlap **0**),
migration **14,356 LOC** (`M_t`, informational), total **85,536 LOC** (`C_t`).
The active approved ceiling is **71,181 LOC**.

### Window 13 harness remediation PR 1 (`harness/window13-remediation`, 2026-12-28)

Addresses the P0/P1 issues diagnosed from autonomous Window 13
(`session-702427e4`, candidate `afc7283..eac2f05`; **+124 net harness LOC**
from `2d68989d`, **0** migration LOC, **0** temporary overlap):

- **I1 — Owner-escalated `SIGKILL` classification (`tools/original_process.py`):**
  Records explicit `cleanup["sigkill"]` in `_settle()` when `SIGTERM` grace
  expires and the owner invokes `game.kill()`. Admits `(-SIGKILL, SIGKILL)` as
  `"terminated"` in `launch_process_outcome()` **only** when both
  `terminated_by_owner` and `sigkill` are `True`, keeping external/unowned
  `SIGKILL` and other signals as `"crash"`.
- **I2 — Multi-file `TRUSTED_ABI` reporting & launch preflight (`validation/qualify.py`, `dsh/run.py`):**
  Collects all redefined `TRUSTED_ABI` paths in `qualify.materialise()` instead
  of failing on the first mismatch. Refuses launch in `dsh/run.py:admit()` when
  the bound validator's `TRUSTED_ABI` drifts from the integration checkout
  (`ROOT`), while printing a non-blocking warning if only the candidate differs.
- **I3 & I4 — Tooling guardrails & diagnostics (`dsh/run.py`, `dsh/plugin/{session,progress,tools}.js`, `tools/capture.py`):**
  Exports reviewed `LIVE_EFFECTS`/`GPU_EFFECTS` into `EU4_DSH_BINDINGS` so
  `eu4_progress` emits non-blocking `warnings` on unrecognized effect names for
  known entries; clarifies `evidence:<path>` in `tools.js:source()` path
  errors; documents and surfaces `selection.max_bytes` guidance on `metal-live`
  `byte_limit`; bumps `compaction-basic` `thresholdRatio` from `0.22` to `0.28`.
- **I5 — Migration brief & operating guide (`AGENTS.migration.md`, `dsh/README.md`):**
  Tightens O-evidence reuse, stale-validator handling, migration-frontier focus,
  and native-file-tool discipline within the 12 KiB rendered instruction budget.

| Role / Responsibility | Added from `2d68989d` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Owner-escalated `SIGKILL` classification (`tools/original_process.py`) | 10 | 3 | +7 |
| Harness — Multi-file `TRUSTED_ABI` provenance reporting (`validation/qualify.py`) | 8 | 7 | +1 |
| Harness — Validator ABI preflight, reviewed effects & compaction threshold (`dsh/run.py`) | 45 | 1 | +44 |
| Harness — DSH progress/tool diagnostics (`dsh/plugin/{progress,session,tools}.js`) | 16 | 4 | +12 |
| Harness — Metal `byte_limit` guidance (`tools/capture.py`) | 3 | 1 | +2 |
| Harness — Parameterized positive & negative controls (`tests/test_{capture,launcher,qualification}.py`, `dsh/plugin/tests/integration.test.js`) | 60 | 2 | +58 |
| **Total Harness (ΔH)** | **142** | **18** | **+124** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **71,014 LOC** (`H_t`; **+124** net from `2d68989d`, cumulative
**+16,624** from B0 `54,390`; temporary overlap **0**), migration **14,356 LOC**
(`M_t`, informational), total **85,370 LOC** (`C_t`). Operator approved the
final **71,014 LOC** harness ceiling (within the **71,050 LOC** working
ceiling) for Window 13 PR 1. Documentation updates (`AGENTS.migration.md`,
`dsh/README.md`, `docs/budget.md`) are outside the census.

### Window 12 harness remediation (PR #379, review-corrected 2026-12-28)

Addresses the issues diagnosed from autonomous Window 12 (`session-6a236ab3`,
candidate `d34240e`) plus PR #379 review findings F1–F5 and R1–R2 (**+289 net
harness LOC** from `ae386616`, **0** migration LOC, **0** temporary overlap):

- **F1, F4 & R1 — Pre-execution GL observation guard, host exit-code contract & serialized-byte stream bounding (`tools/replay.py`, `tests/support.py`):**
  Refuses unscheduled multi-draw GL replay (`> 16` draws without `observations`)
  before invoking the native host with a correctable request error suggesting
  explicit observation boundaries (retiring post-execution dump pruning while
  leaving `validation/host.mm` and `TYPED_FIXTURE_SOURCES` untouched). Enforces
  the native host's exit-code/status contract (`completed=0`, `invalid_input=2`,
  `unsupported=3`, `failed=4`), rejecting signal terminations and mismatched
  exit/status combinations as `ReplayUnavailable`, treating `failed` during
  capture/workload admission as operational while preserving `invalid_input` /
  `unsupported` admission outcomes and ordinary diagnostic `failed` reports.
  Bounds `stdout` (128 KiB) and `stderr` (16 KiB) by actual JSON-serialized
  UTF-8 byte length, spills oversized streams to `observations.jsonl` /
  `stderr.txt` with exact UTF-8 `*_bytes` and bounded `*_preview`, sets
  `stdout`/`stderr` to `""` when spilled so JSONL consumers never read torn
  lines, updates all JSONL consumers (`replay_posts`, `test_rendering`,
  `test_capture`) to read spilled output via `replay_stdout()`, and surfaces
  host exit code and stderr when `execution.json` is absent.
- **F2 & F3 — Positive integration host preflight & symmetric operational classification (`dsh/run.py`, `tools/capture.py`):**
  Verifies `ROOT/.build/arm64/eu4-gl-host` exists, is Ninja `build_current`,
  and passes `validate-workload` against `tests/fixtures/tiny-gl` via canonical
  `tools.replay.replay()` before launching a live session. Classifies
  `ReplayUnavailable` consistently as an operational failure across original
  GL, reconstructed GL, and Metal capture verification.
- **F5 — Accurate proof-rejection & path diagnostics (`validation/function_compare.py`, `dsh/plugin/{progress,tools}.js`):**
  Evaluates each library/observation/control predicate once and distinguishes
  missing library, stale build, SHA mismatch, non-current observation build,
  contract/revision change, and missing/invalid negative control in `rejected`
  and `eu4_progress` (`inapplicable`). Clarifies directory-vs-file errors for
  `evidence:` paths and documents `observations` and `program.json` in
  `eu4_replay`.

| Role / Responsibility | Added from `ae386616` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Replay observation guard, exit contract & byte-bounded streams (`tools/replay.py`) | 61 | 6 | +55 |
| Harness — Symmetric GL/Metal capture operational classification (`tools/capture.py`) | 5 | 1 | +4 |
| Harness — Positive live launcher host preflight (`dsh/run.py`) | 19 | 1 | +18 |
| Harness — Distinct proof-rejection diagnostics (`validation/function_compare.py`) | 56 | 13 | +43 |
| Harness — DSH progress/tool diagnostics (`dsh/plugin/{progress,tools}.js`) | 23 | 12 | +11 |
| Harness — Spilled-stream consumer & parameterized controls (`tests/support.py`, `tests/test_{rendering,capture,launcher,trace}.py`, `dsh/plugin/tests/integration.test.js`) | 170 | 12 | +158 |
| **Total Harness (ΔH)** | **334** | **45** | **+289** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **70,890 LOC** (`H_t`; **+289** net from `ae386616`, **+38** net from
reviewed head `2577f237`, cumulative **+16,500** from B0 `54,390`; temporary
overlap **0**), migration **14,356 LOC** (`M_t`, informational), total
**85,246 LOC** (`C_t`). Operator approved the final **70,890 LOC** harness
ceiling prior to merging PR #379. Documentation updates (`AGENTS.migration.md`,
`dsh/README.md`, `docs/budget.md`) are outside the census.

### PR #378 initial GPU observations proposal

The comparison and capture extensions share the existing verified evidence
paths. The GL observer reuses attachment inspection and readback to observe
the transfer destination before the next submission. The Metal adapter
uses its existing presentation readback with a request-bound index and
replaces the test-only index setter. The Python comparator uses its existing
canonical pixel decoder for full-frame comparison and O-only masks. Native
graphics APIs supply synchronous readback. The existing receipt and report
verify placement, process, payload and presentation identities. The controls
exercise independent O runs, missing or tampered frame evidence, and known
copy and resolve outputs.

| Role / Responsibility | Added from `695df550` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — GL observation and capture admission | 465 | 81 | +384 |
| Harness — Comparison and process capture | 102 | 12 | +90 |
| Harness — Live Metal presentation | 42 | 22 | +20 |
| Harness — DSH tool routing | 25 | 11 | +14 |
| Harness — Native host, Python and DSH controls | 229 | 34 | +195 |
| **Harness total** | **863** | **160** | **+703** |
| **Migration total** | **0** | **0** | **0** |

At `8d5653a0`, the proposal measured **63,759 harness LOC** (+9,369 from
B0), **14,356 migration LOC** and **78,115 LOC total**. Temporary overlap
was zero. The review requires a parity revision before deciding on a new
baseline.

### PR #378 parity revision budget estimate

The interim audit and consolidation reduce the proposal by 42 LOC
(88 added and 130 removed), including 39 enabling LOC and three test LOC.
The interim census is **63,717 harness LOC** (+661 from `695df550`),
**14,356 migration LOC** and **78,073 LOC total**. The draft remains above
the approved ceiling by 657 LOC. Temporary overlap is zero.

The immediate need is to run the same GPU experiment on O, G and M through
one selection and comparison contract. Continue using the existing launch
owner and artifact admission. In replay, extend the shared schedule and
native host. Consolidate Metal's ordered and live readback primitives.
Move backend-independent workload serialization out of the GL projection
and record Metal's existing typed lifecycle and operations. Native GL
state reconstruction and Metal execution remain with their current owners.

The estimate is incremental from `8d5653a0`. It includes replacing the
single-index Metal selector, retiring GL-specific transfer identities as
comparison keys, and consolidating replay admission and image retention.

| Responsibility | Estimated added | Estimated removed | Estimated net |
| --- | ---: | ---: | ---: |
| Shared selection and live boundary witnesses | 380 | 260 | +120 |
| Native live destination readback | 470 | 190 | +280 |
| Shared replay scheduling and readback | 540 | 240 | +300 |
| Canonical workload and lifecycle retention | 1,000 | 350 | +650 |
| Comparison, admission and provenance | 220 | 120 | +100 |
| Shared native and evidence controls | 480 | 200 | +280 |
| **Total** | **3,090** | **1,360** | **+1,730** |

This projects **65,489 harness LOC** (+2,433 from `695df550`) and zero
migration LOC. The proposed provisional ceiling is **65,600 LOC** pending
explicit approval and reconciliation against the measured diff. The most
uncertain item is replayable Metal capture. Incremental submission
descriptors borrow data and the backend owns runtime resource state.
Capture must retain payloads before those lifetimes end and prove the
dependency closure before publishing a workload.

Metal and OpenGL native readback APIs, the existing loader and the shared
replay host cover the required observation primitives. An external
API-specific frame debugger can inspect a trace but cannot provide the
common canonical workload or join the application's admission and
settlement path. The revision is scoped to the existing rendering domain
and the existing experiment lifecycle.

Verification uses parameterized native GL/Metal replay and capture controls,
negative payload and identity checks, launch isolation and restoration
regressions, and one admitted authentic O/G/M comparison at an existing
engine boundary.

### PR #378 parity revision measurement

The operator approved the measured **64,566 LOC** ceiling and the updated
synthetic fixture host hash after development under the proposed 65,600 LOC
working ceiling. There is no temporary overlap or migration growth.
PR review is required before merge.

| Role | Added from `695df550` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness enabling | 1,922 | 742 | +1,180 |
| Harness tests and native controls | 419 | 89 | +330 |
| **Harness total** | **2,341** | **831** | **+1,510** |
| Migration | 0 | 0 | 0 |

The measured total is **78,922 LOC** including **14,356 migration LOC**.
Harness growth is **+807** against reviewed head `8d5653a0` and **+10,176**
against B0. The draft uses 1,034 LOC less than the proposed working ceiling.
The addition covers live Metal resource and operation retention, receipt
admission, shared prefix and texture observations, and controls for order
and payload integrity. Shared resource serialization replaces its GL-only
implementation. OpenGL and Metal readback each share the native pixel
transfer primitive between live and replay use. The common selector retires
the fixed Metal later-frame policy.

### PR #378 review corrections: capture symmetry and GPU-effect evidence (B01–B07)

The reviewed head `fd442b2e` measured 64,566 harness LOC. The working-tree
corrections add the shared validity/completeness checks for GPU-effect
progression, live workload observation manifests, preserved swap boundaries,
later presentation windows, Metal translation identity, replay-bound admission
and capture-duration/Metal-host preflight, with their controls. The working
tree measures **65,809 harness LOC** (80,165 total including 14,356 migration
LOC), a net **+1,243** against the reviewed head: gross **+1,398 / −155**.
Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition (`tools/capture.py`, `tools/capture/gl_interpose.mm`) | 199 | 103 | +96 |
| Agent routing (`dsh/plugin/tools.js`) | 10 | 0 | +10 |
| Live Metal (`renderer/live/metal_live_adapter.mm`, report fields) | 77 | 12 | +65 |
| Qualification/comparison and native workload control | 540 | 19 | +521 |
| Shader translation identity | 77 | 1 | +76 |
| Shared comparison and process capture | 56 | 12 | +44 |
| Tests and integrated controls | 439 | 8 | +431 |
| **Total** | **1,398** | **155** | **+1,243** |

The retired scalar `present_index` selector, the Metal single-presentation
configuration branch and the `later_present_index` report alias account for the
savings; retained historical evidence readers still recognize the old fields.
The measured working tree therefore needs an approved harness allowance
increase to **65,809 LOC** before promotion or merge. The existing 64,566 LOC
ceiling remains binding, and no approval is claimed here.

### PR #378 second review corrections: GPU correspondence, diagnostics and continuity

The reviewed head `1c1d79ab` measured **65,809 harness LOC** (80,165 total
including 14,356 migration LOC). The working-tree corrections separate frame
and resolve input correspondence from serialized workload identities, keep GPU
diagnostics out of progression, reject empty comparator domains, preserve
unselected-swap continuity on observation failure, strengthen the Metal
workload fixture, align capture-window duration semantics, and consolidate
translation and observation-manifest validation. The working tree measures
**66,957 harness LOC** (81,313 total), a net **+1,148** against the reviewed
head: gross **+1,384 / −236**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture*`, `gl_observation.*`, `gl_interpose.mm`) | 366 | 32 | +334 |
| Agent routing (`dsh/plugin/progress.js`, `tools.js`, integration test) | 48 | 13 | +35 |
| Live Metal adapter and report (`renderer/live/`, `renderer/workload_write.h`) | 126 | 31 | +95 |
| Shared comparator and evidence (`tools/compare.py`, `tools/evidence.py`, `sha256.h`) | 54 | 23 | +31 |
| Shader translation identity (`tools/shader_translate.py`) | 31 | 15 | +16 |
| Qualification and native controls (`validation/`, integration controls) | 234 | 99 | +135 |
| Tests and native fixtures (`tests/`) | 525 | 23 | +502 |
| **Total** | **1,384** | **236** | **+1,148** |

The retired `presented_reached`, `presented_image`, `presented_image_sha256`
and later-present legacy report readers account for the live/evidence
reductions; live reports retain the ordered `presented_frames` records.
The working tree therefore exceeds the approved 64,566 LOC ceiling by
**2,391 LOC** and the reviewed `1c1d79ab` head by **1,148 LOC**. The existing
64,566 LOC ceiling remains binding; no increase is claimed or approved here.
Authentic Metal workload capture with GL/Metal replay remains outstanding and
is not credited by the native fixture controls.

### PR #378 third review corrections: native O/G/M acceptance, semantic inputs and witnesses

The reviewed head `d3c717f2` measured **66,957 harness LOC** (81,313 total
including 14,356 migration LOC). The working-tree corrections normalize
effective backend-produced semantic inputs (content-addressed immutable
payloads, clear/draw capability state and unused target aspects), fix partial
standalone resolve orientation, make previous-destination witnesses optional
for allocating/fully overwriting transfers, check Metal expiry again before
publication, expose the current observation fields in `eu4_inspect`, and add a
real native O/G/M acceptance path through `verified_frame`, both GPU contracts
and `scientificProgress`. The working tree measures **67,844 harness LOC**
(82,200 total), a net **+887** against the reviewed head: gross
**+1,135 / −248**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture*`) | 169 | 18 | +151 |
| Build (`CMakeLists.txt`) | 4 | 0 | +4 |
| Live Metal adapter (`renderer/live/`) | 16 | 3 | +13 |
| Metal backend (`renderer/metal/`) | 108 | 55 | +53 |
| Native host fixtures and controls (`validation/live_host.mm`) | 404 | 3 | +401 |
| Shared comparator (`validation/function_compare.py`) | 10 | 2 | +8 |
| Shared comparison and evidence (`tools/compare.py`, `tools/evidence.py`) | 8 | 4 | +4 |
| Tests and fixtures (`tests/`) | 416 | 163 | +253 |
| **Total** | **1,135** | **248** | **+887** |

The working tree exceeds the approved 64,566 LOC ceiling by **3,278 LOC**
and the reviewed `d3c717f2` head by **887 LOC**. The existing 64,566 LOC
ceiling remains binding; no increase is claimed or approved here. Authentic
live-EU4 Metal workload capture with GL/Metal replay and native Metal live
draw/clear selectors remain outstanding.

### PR #378 fourth review corrections: mutable buffers, Metal transfer symmetry and MSAA witness

The reviewed head `28ec1e62` measured **67,844 harness LOC** (82,200 total
including 14,356 migration LOC). The working-tree corrections preserve mutable
buffer allocation identity separately from content-addressed immutable
payloads, unify live and replay Metal standalone-transfer validation, use the
orientation-aware shader copy for every target-to-standalone transfer, add
multisample target readback to the live resolve witness, extend the native
O/G/M acceptance path to partial standalone and multisampled resolves, and
update evidence/budget attribution. The working tree measures **68,241 harness
LOC** (82,597 total), a net **+397** against the reviewed head: gross
**+564 / −167**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture*`, `tools/compare.py`) | 34 | 1 | +33 |
| Live Metal adapter and native fixtures (`renderer/live/`, `validation/live_host.mm`) | 154 | 16 | +138 |
| Metal backend and shader copy (`renderer/metal/`) | 136 | 58 | +78 |
| Shared evidence (`tools/evidence.py`) | 0 | 0 | 0 |
| Tests and fixtures (`tests/`) | 240 | 92 | +148 |
| **Total** | **564** | **167** | **+397** |

The combined prior-row attribution is corrected by splitting `validation/live_host.mm`
(+401) from `validation/function_compare.py` (+8) in the preceding section.
The working tree exceeds the approved 64,566 LOC ceiling by **3,675 LOC** and
the reviewed `28ec1e62` head by **397 LOC**. The existing 64,566 LOC ceiling
remains binding; no increase is claimed or approved here. Native Metal live
draw/clear selectors and authentic live-EU4 Metal workload capture with
GL/Metal replay remain outstanding.

### PR #378 fifth review corrections: causal prefix and readback reuse

The reviewed head `c46456fc` measured **68,241 harness LOC** (82,597 total
including 14,356 migration LOC). The working tree confines mutable-buffer
classification to the causal operation prefix, reuses the existing Metal target
readback preparation instead of the duplicate backend helper, and runs
presentation, single-sample resolve and multisampled resolve as three
independent progression investigations. It measures **68,209 harness LOC**
(82,565 total), a net **−32** against the reviewed head: gross
**+39 / −71**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture.py`) | 3 | 3 | 0 |
| Live Metal adapter (`renderer/live/`) | 11 | 8 | +3 |
| Metal backend and readback (`renderer/metal/`) | 0 | 55 | −55 |
| Tests and fixtures (`tests/`) | 25 | 5 | +20 |
| **Total** | **39** | **71** | **−32** |

The working tree exceeds the approved 64,566 LOC ceiling by **3,643 LOC**.
Native Metal live draw/clear selectors and authentic live-EU4 Metal workload
capture with GL/Metal replay remain outstanding. The existing ceiling remains
binding and no increase is claimed.

### PR #378 remaining work: direct Metal draw/clear capture and verification

The reviewed head `80398a0f` measured **68,209 harness LOC** (82,565 total
including 14,356 migration LOC). The working tree implements shared logical
Metal draw/clear selection through native typed submission, target readback,
workload journaling and observation verification, adds the native direct-clear
admission control and extends the Metal direct workload verifier. It measures
**68,636 harness LOC** (82,992 total), a net **+427** against the reviewed head:
gross **+474 / −47**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture.py`) | 109 | 33 | +76 |
| Live Metal adapter and wrapper (`renderer/live/`) | 202 | 12 | +190 |
| Shared launch/config derivation (`tools/original_process.py`) | 5 | 0 | +5 |
| Native fixtures and verification (`validation/`) | 107 | 0 | +107 |
| Tests (`tests/`) | 51 | 2 | +49 |
| **Total** | **474** | **47** | **+427** |

The working tree exceeds the approved 64,566 LOC ceiling by **4,070 LOC**.
Authentic live-EU4 Metal capture and GL/Metal replay (U05) remain unrun because
no admitted live session/operator launch binding was available; no authentic
capture is claimed. The existing ceiling remains binding and no increase is
claimed.

### PR #378 sixth review corrections: direct window symmetry, checkpoint and launch integration

The reviewed head `02d29fad` measured **68,636 harness LOC** (82,992 total
including 14,356 migration LOC). The working tree replaces the fixed Metal
direct-observation array with one final-window observation, applies one
mutually exclusive experiment classification to configuration derivation,
admission, completion and verification, matches the GL consecutive-window and
caller-boundary semantics natively, reuses clear readback for the checkpoint,
limits implicit presentation to ordinary observation, integrates direct
completion and rejection diagnostics into the monitored launch and cold
verification, and adds the trusted GL replay-host preflight for direct
workloads. It also removes the invalid parallel resolve/direct fixture and the
superseded adapter-only direct clear control, and adds the production-config
acceptance pipeline.

It measures **69,069 harness LOC** (83,425 total), a net **+433** against the
reviewed head: gross **+700 / −267**. Temporary overlap is zero.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture.py`, `tools/capture/gl_interpose.mm`) | 117 | 72 | +45 |
| Shared launch/config derivation (`tools/original_process.py`) | 52 | 11 | +41 |
| Live Metal adapter and wrapper (`renderer/live/`) | 185 | 42 | +143 |
| Native fixtures and verification (`validation/live_host.mm`) | 195 | 107 | +88 |
| Tests (`tests/test_capture.py`) | 151 | 35 | +116 |
| **Total** | **700** | **267** | **+433** |

The working tree exceeds the approved 64,566 LOC ceiling by **4,503 LOC**.
The existing ceiling remains binding; no increase is claimed or approved here.

### PR #378 seventh review corrections: caller symmetry, transfer windows and capture lifecycle

The reviewed head `3545b7ba` measured **69,069 harness LOC** (83,425 total
including 14,356 informational migration LOC). The working tree separates raw
native GL callers from logical engine callers for original and reconstructed
wrappers, preserves original resolve boundaries, counts resolve transfers in
Metal direct windows, publishes terminal direct reports from the live wrappers,
guards retained-byte accounting before subtraction, supports compressed, cube
and retired target-backed resources in live capture, trims predecessor history
for full direct clears, and extends the native O/G/M and production-config
controls.

It measures **69,489 harness LOC** (83,845 total), a net **+420** against the
reviewed head: gross **+547 / −127**. The working tree exceeds the approved
64,566 LOC ceiling by **4,923 LOC**. The existing ceiling remains binding; no
increase is claimed or approved here.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition and capture (`tools/capture.py`, `tools/capture/gl_interpose.mm`) | 95 | 67 | +28 |
| Shared launch/config derivation (`tools/original_process.py`) | 2 | 0 | +2 |
| Shared workload accounting (`renderer/workload_write.h`) | 8 | 1 | +7 |
| Live Metal adapter and wrapper (`renderer/live/`) | 191 | 40 | +151 |
| Native fixtures and verification (`validation/live_host.mm`) | 111 | 4 | +107 |
| Tests (`tests/test_capture.py`) | 140 | 15 | +125 |
| **Total** | **547** | **127** | **+420** |

Authentic evidence in this iteration admits an operationally settled O/G/M
caller-bound direct clear with exact GL/Metal replay, and an admitted Metal
menu draw capture whose full replay is refused by the existing uniform-array
interface check. No budget exception is claimed.

### PR #378 eighth review corrections: transfer destinations and replay/consolidation pass

The reviewed head `58f83d9f` measured **69,489 harness LOC** (83,845 total
including 14,356 informational migration LOC). This pass adds canonical
texture/level transfer-destination observations on both capture engines,
normalizes captured uniform arrays against the live executable metadata and
mirrors generic default vertex attributes in offline translation/GL replay,
admits full-color `_GfxClear` observations into the existing GPU-effect
progression contract, aligns selected-window operation limits, removes
duplicate direct lifecycle/checkpoint behavior, and consolidates overlapping
native controls into the surviving Python rendering coverage.

It measures **69,367 harness LOC** (83,723 total), a net **−122** against the
reviewed head: gross **+709 / −831**. The working tree still exceeds the
approved 64,566 LOC ceiling by **4,801 LOC**. The existing ceiling remains
binding; no increase is claimed or approved here.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition, capture and replay interfaces (`tools/capture.py`, `tools/capture/gl_interpose.mm`, `tools/shader_translate.py`) | 312 | 95 | +217 |
| GPU-effect/comparison contract (`validation/function_compare.py`) | 48 | 1 | +47 |
| Live Metal adapter/wrapper and GL replay backend | 131 | 61 | +70 |
| Tests (`tests/test_capture.py`, `tests/test_compare.py`, `tests/direct_workload.mm`, `tests/test_shader_translation.py`) | 166 | 41 | +125 |
| Native fixtures and verification (`validation/live_host.mm`) | 52 | 633 | −581 |
| **Total** | **709** | **831** | **−122** |

The consolidation removes superseded native incremental/MSAA/resolve host
controls duplicated by the surviving Python MSAA, transfer and resolve suites,
the partial predecessor-operation trimming implementation, duplicate direct
checkpoint publication, arbitrary ancestor caller scans, duplicate window-limit
checks and fixture-specific completion report writes. The reacquired
`374500d8` authentic O/G/M clear evidence and the independent authentic menu
workload replays through both backends are recorded in `docs/evidence.md`.

### PR #378 ninth review corrections: canonical identity, lifetime controls and uniform extent

The reviewed head `b6e606eb` measured **69,367 harness LOC** (83,723 total
including 14,356 informational migration LOC). This pass removes the obsolete
transfer source-target observation fallback, shares descriptor/extent validation,
binds GL copy destination continuity, requires canonical constant attributes
for unbound active inputs and strict non-array uniform extents, requires
positive clear-boundary execution, caller, invocation and target-role evidence
for clear-effect qualification, orders Metal retained-byte checks after minimal
workload projection with explicit missing-colour-texture refusal, and restores
compact native incremental MSAA lifetime coverage.

It measures **70,322 harness LOC** (84,678 total), a net **+955** against the
reviewed head: gross **+1,136 / −181**. Temporary overlap is zero. The working
tree exceeds the approved 64,566 LOC ceiling by **5,756 LOC**. The existing
ceiling remains binding; no increase is claimed or approved here. The growth is
review-required correctness, scientific and regression coverage; no migration
implementation changed.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition, capture and shader translation (`tools/capture.py`, `tools/capture/gl_interpose.mm`, `tools/capture/gl_observation.*`, `tools/shader_translate.py`) | 309 | 97 | +212 |
| GPU-effect/comparison contract (`validation/function_compare.py`) | 1 | 0 | +1 |
| Live Metal adapter/wrapper and GL/Metal backends (`renderer/live/`, `renderer/gl/backend.c`, `renderer/metal/`) | 93 | 53 | +40 |
| Tests (`tests/test_*.py`, `tests/direct_workload.mm`) | 376 | 22 | +354 |
| Native fixtures and verification (`validation/live_host.mm`) | 357 | 9 | +348 |
| **Total** | **1,136** | **181** | **+955** |

The measured working tree therefore needs an approved harness allowance
increase to **70,322 LOC** before promotion or merge; that approval remains
outstanding.

### PR #378 tenth review corrections: translator inputs, diagnostic identity and authentic evidence

The reviewed head `c0df3a86` measured **70,322 harness LOC** (84,678 total
including 14,356 informational migration LOC). This pass drops unused
attribute declarations in both translators, makes diagnostic observation
admission symmetric and comparator-safe, makes clear occurrence counting
thread-safe and caller-bound, consolidates the GL stack walkers, moves the
unbound-attribute provenance outside the trusted interface, removes the
separate Metal clear fixture, strengthens the restored native lifetime
controls, and adds the missing target-backed mixed-filter control.

It measures **70,527 harness LOC** (84,883 total), a net **+205** against the
reviewed head: gross **+412 / −207**. Temporary overlap is zero. The working
tree exceeds the approved 64,566 LOC ceiling by **5,961 LOC**. The existing
ceiling remains binding; no increase is claimed or approved here.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition, capture and shader translation (`tools/capture.py`, `tools/capture/gl_interpose.mm`, `tools/shader_translate.py`) | 112 | 61 | +51 |
| GPU-effect/comparison contract (`tools/compare.py`) | 4 | 4 | 0 |
| Live Metal wrapper and translator (`renderer/live/`, `renderer/metal/shader_translate.*`) | 82 | 18 | +64 |
| Tests (`tests/test_*.py`) | 133 | 31 | +102 |
| Native fixtures and verification (`validation/live_host.mm`) | 78 | 93 | −15 |
| DSH tool description (`dsh/plugin/tools.js`) | 3 | 0 | +3 |
| **Total** | **412** | **207** | **+205** |

The consolidation removed the separate native clear report serializer, the
duplicate stack walkers, the repeated shader-variant scan on captured draws and
the parsed resource-ID suffix lookup; the restored native lifetime tests reuse
the shared row helper and fixture setup. The fresh authenticated O/G/M clear
progression and unmodified menu replay are recorded in `docs/evidence.md`.

### PR #378 eleventh review corrections: observation metadata, clear accounting and stability anchors

The reviewed head `57ddfcd7` measured **70,527 harness LOC** (84,883 total
including 14,356 informational migration LOC). This pass shares direct
observation metadata admission, scopes GL clear accounting to the selected
caller and removes the fixed table, restores the G original-clear negative
control, requires matching anchors for stability comparisons, makes Metal draw
submission require its resolved program, removes the older program-less entry
point and extends the native C,D/C,R admission controls.

It measures **70,611 harness LOC** (84,967 total), a net **+84** against the
reviewed head: gross **+188 / −104**. Temporary overlap is zero. The working
tree exceeds the approved 64,566 LOC ceiling by **6,045 LOC**. The existing
ceiling remains binding; no increase is claimed or approved here.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition, capture and translation (`tools/capture.py`, `tools/capture/gl_interpose.mm`) | 74 | 73 | +1 |
| Scientific comparison (`tools/compare.py`) | 2 | 2 | 0 |
| Live Metal wrapper and adapter (`renderer/live/`) | 11 | 15 | −4 |
| Tests (`tests/test_capture.py`, `tests/test_compare.py`) | 74 | 5 | +69 |
| Native fixtures and verification (`validation/live_host.mm`) | 27 | 9 | +18 |
| **Total** | **188** | **104** | **+84** |

Production code is effectively flat (+15 net across capture, comparison, live
Metal and native fixtures); the increase is the requested real O/G/M draw and
transfer admission coverage plus the restored negative controls. Consolidation
removed the clear-caller table, the older Metal submission entry point and the
duplicated direct-observation metadata paths. The final authentic clear and
menu evidence is recorded in `docs/evidence.md`.

### PR #378 final fixture alignment and approved allowance

The operator reviewed head `b5d52a10` and approved a harness LOC extension to a
maximum of **70,650 LOC** for completing PR #378, an extension of **6,084 LOC**
over the previous 64,566 LOC ceiling, with 39 LOC reserved for the final
corrective fixtures. The final corrections align the native `C,D` and `C,R`
diagnostic fixtures (configured backbuffer viewport, equivalent white draw
output and zero-initialized transfer destinations), assert exact O/G, G/M and
O/M diagnostic pixels while retaining no GPU-effect record, and restore the
explicit exact G/M/O/M requirement before settlement in `AGENTS.migration.md`.
They change no production capture, replay or comparison implementation.

The reviewed head measured **70,611 harness LOC** (84,967 total including
14,356 informational migration LOC). The final corrections measure **70,601
harness LOC** (84,957 total): a net **−10** (gross **+3 / −13**) from **−1**
test LOC and **−9** native-fixture/verification LOC. Temporary overlap is zero.
The measured implementation requires **6,035 LOC** above the previous ceiling,
within the authorized maximum of 70,650 LOC. The permanent ceiling is ratcheted
to **70,601 LOC**. The historical budget records above remain preserved.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Tests (`tests/test_capture.py`) | 1 | 2 | −1 |
| Native fixtures and verification (`validation/live_host.mm`) | 2 | 11 | −9 |
| **Total** | **3** | **13** | **−10** |

### Post-Window-10 review fixes: incremental MSAA/transfer & UV controls (PR #377, 2026-12-24)

Addresses Findings 1–3, methodological feedback from the 2026-12-24 assessment,
and PR #377 review findings R01–R05 (all Metal migration backend/translator
changes and their GPU regression controls; **ΔH = 0**, `H_t` unchanged at
**63,043 / 63,060 LOC**, 17 LOC below ceiling, temporary overlap **0**):

- **Finding 1 + R02 (`renderer/metal/backend.mm`):**
  `metal_incremental_create_target()` validates the effective descriptor (with
  `color_texture` assigned when `sampleable` is true) through
  `check_target_supported()`, refusing direct sampling of multisampled storage
  consistently with ordered workloads; `metal_incremental_resolve_texture()`
  shares `target_color_copy_compatible()` with ordered
  `check_transfer_supported()`, validating logical `internal_format` and sample
  counts via `current_targets(resources)` (refusing incompatible `RGBA8` →
  `RGB8` resolves despite shared `MTLPixelFormatBGRA8Unorm`) and admitting 4×
  MSAA sources via shared `encode_target_color_copy()`. `caps[10]` remains `0`.
- **Finding 2 (`renderer/metal/backend.mm`):** `check_transfer_supported()`
  takes the current `const Eu4Workload *` from `check_operation()` instead of
  indexing stale `resources->workload->textures`, preventing out-of-bounds
  access on incrementally created standalone textures.
- **Finding 3 + R01 (`renderer/metal/shader_translate.mm`, `tools/shader_translate.py`):**
  Replaced fixed-constant flipped-V nudges (`1e-6`, `3e-8`) with Knuth
  `TwoDiff` (`precise`) plus an IEEE-754 1-ULP downward step (`intBitsToFloat`,
  mapping `0.0 -> -2^-24` for `GL_REPEAT` `fract`), with `eu4_orient_uv`
  calling `eu4_target_uv` — fixing wrapped `GL_REPEAT` (`-2..3 ± 1 ULP`) and
  `GL_MIRRORED_REPEAT` regressions while keeping `H = 2048/4096` `GL_LINEAR`
  exact.
- **R03 + R04 GPU regression controls (`validation/live_host.mm`, `tests/test_{rendering,shader_translation}.py`):**
  Added non-bypassable native GPU controls for incremental 4× MSAA admission,
  `RGBA8` → `RGB8` refusal, pre-resolve isolation, subsequent resolves,
  incremental standalone-texture transfers, and 11 live C++ translator
  wrapped/mirrored checks, plus 94 committed GL/Metal GPU cases covering
  `GL_REPEAT` (`-2..3 ± 1 ULP`), `GL_MIRRORED_REPEAT`, `GL_CLAMP_TO_EDGE`,
  `H = 2048/4096` `GL_LINEAR`, and all 27 standalone `k/dim ± 1 ULP` nearest
  boundary checks.

| Role / Responsibility | Added from `5b2709cf` | Removed | Net |
| --- | ---: | ---: | ---: |
| **Total Harness (ΔH)** | **0** | **0** | **0** |
| Migration — Metal backend (`renderer/metal/backend.mm`) | +26 | −9 | +17 |
| Migration — GLSL→MSL translators (`renderer/metal/shader_translate.mm`, `tools/shader_translate.py`) | +23 | −11 | +12 |
| Migration — Native & replay GPU controls (`validation/live_host.mm`, `tests/test_{rendering,shader_translation}.py`) | +556 | −3 | +553 |
| **Total Migration (ΔM, informational)** | **+605** | **−23** | **+582** |

Harness **63,043 LOC** (`H_t`; **0** net from `5b2709cf`, **17 below** the
approved **63,060 LOC** ceiling; cumulative **+8,653** from B0 `54,390`,
temporary overlap **0**), migration **14,285 LOC** (`M_t`, informational;
**+582** from `5b2709cf`), total **77,328 LOC** (`C_t`). Documentation updates
(`docs/status.md`, `docs/budget.md`, and 4 dossiers) are outside the census.

#### R06 wrapped-coordinate correction

R06 replaces the unconditional TwoDiff step with the existing sampler
descriptor's filter and wrap policy in the shared Metal draw path. The
translators reuse the sampler-provenance rewrite and the GPU controls reuse
the existing fixture and native sampling pass. The four added differential
cases cover the three reported failures and vary V across the repeat seam.
The native pass exercises the two filter paths and the mixed-filter refusal.
The shader and its checks are migration work. Harness allowance and
temporary overlap are unchanged.

| Role / Responsibility | Added from `7cfe0e40` | Removed | Net |
| --- | ---: | ---: | ---: |
| Migration — Metal draw parameters and sampler admission | 65 | 7 | +58 |
| Migration — Live and offline shader translation | 86 | 95 | −9 |
| Migration — GPU and translation regression controls | 50 | 28 | +22 |
| **Migration total (informational)** | **201** | **130** | **+71** |
| **Harness total** | **0** | **0** | **0** |

The full PR migration diff is +772/−119, net +653 from `5b2709cf`.
The census is **63,043 harness LOC** (+8,653 since B0, 17 below the
63,060 ceiling), **14,356 migration LOC**, and **77,399 LOC total**
(+23,009 since B0).

### Window 11 review and progress diagnostics (2026-12-24)

The progress tool reports when a consequential-change request has just marked
prior comparisons stale. The message explains the collect-and-advance order
that recovered the Window 11 resolve investigation. The existing integration
control now detects the unhelpful response, verifies that the stale records
stay excluded and verifies that a fresh comparison permits advance.

| Role / Responsibility | Added from `bd0224c3` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — DSH progress diagnostics | 11 | 4 | +7 |
| Harness — DSH integration control | 6 | 0 | +6 |
| **Harness total** | **17** | **4** | **+13** |
| **Migration total** | **0** | **0** | **0** |

Harness **63,056 LOC** (+8,666 from B0, 4 below the **63,060** ceiling),
migration **14,356 LOC**, total **77,412 LOC** (+23,022 from B0). Temporary
overlap remains zero.

### Window 10 tooling fixes T1–T3 (2026-12-24)

Operator-approved harness tooling fixes (permanent harness ceiling raised
**63,000 → 63,060 LOC**, estimate ~+60 net harness LOC; actual **+44 net
harness LOC**, **17 lines below ceiling**, temporary overlap **0**):

- **T1 (`dsh/plugin/session.js`):** Added a 2-round consecutive idle
  (no-tool, no-change) closeout guard within `IDLE_RESERVE_MS` (13 minutes
  before deadline, i.e., within 3 minutes of `ROUND_RESERVE_MS`), preventing
  empty-turn spin loops near window cutoff without affecting active rounds or
  earlier turns.
- **T2 (`dsh/plugin/progress.js`):** Compacted `eu4_progress` `active.results`
  and `settlement.evidence` responses (omitting stale entries and verbose
  nested `observations`/`keys` while retaining full provenance in persisted
  `launch-*.json`), preventing oversized `eu4_progress` tool spills under
  Seatbelt.
- **T3 (`tests/test_rendering.py`):** Replaced `.is_dir()` with a readability
  probe (`_require_sprite`) so Seatbelt-denied `workloads/sprite/input` skips
  cleanly instead of raising 10 `PermissionError`s, while continuing to run
  unconditionally outside Seatbelt, with a negative `PermissionError` control.

| Role / Responsibility | Added from `c587f61b` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Session idle guard & compact progress (`dsh/plugin/{session,progress}.js`) | +19 | −5 | +14 |
| Harness — DSH & rendering Seatbelt controls (`dsh/plugin/tests/integration.test.js`, `tests/test_rendering.py`) | +36 | −6 | +30 |
| **Total Harness (ΔH)** | **+55** | **−11** | **+44** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **63,043 LOC** (`H_t`; **+44** net from `c587f61b`, **17 below** the
approved **63,060 LOC** ceiling; cumulative **+8,653** from B0 `54,390`,
temporary overlap **0**), migration **13,703 LOC** (`M_t`, informational),
total **76,746 LOC** (`C_t`).

### Window 10 integration and C1–C4 review fixes (2026-12-24)

Integrated autonomous Window 10 (`session-d3e9729f`, settled candidate
`21679cb..11f7ab04`, 0 operational errors, clean expiry) onto `redevelopment`
(`9713d381`) together with integration review fixes C1–C4 (all 100% autonomous
migration role, **ΔH = 0**):

- **Window 10 candidate (`21679cb..11f7ab04`):** target-backed `1e-6` nearest
  boundary nudge (`eu4_target_uv`/`eu4_orient_uv`) and arity-aware overload
  reachability pruning in both `tools/shader_translate.py` and
  `renderer/metal/shader_translate.mm` (admitting all 317/317 authentic draws
  and 17/17 programs); 4× MSAA render targets/resolve cache, full-extent
  resolve-to-standalone 2D texture copy (`kCopyShaderSource`), sub-4×4 BC low
  mip levels, and `GL_RGB8`/`GL_LUMINANCE8` sampled textures in
  `renderer/metal/{backend.mm,shaders.metal}`; updated tests and dossiers
  (extended cumulative G exact menu coverage to 7.307%, full 655-op Metal
  replay execution & vertex-interpolation divergence localization, and
  `caps[10]` live MSAA checklist).
- **Review fixes C1–C4:**
  - **C1:** Added `sample_count` to `Eu4MetalClearPipelineEntry` and
    `ensure_clear_pipeline()` (`renderer/metal/backend.mm`), preventing a Metal
    sample-count mismatch crash on scissored/masked clears of 4× MSAA targets.
  - **C2:** Consolidated uncompressed 2D, cube-face, and `EU4_OP_TEXTURE_UPDATE`
    uploads through shared `upload_uncompressed_slice()`, fixing out-of-bounds
    reads on `GL_LUMINANCE8` texture updates / cube faces and enforcing opaque
    alpha (`255`) on `GL_RGB8` textures.
  - **C3:** Restricted `MTLTextureUsageRenderTarget` to renderable 2D textures
    (`!cube`) and verified `base_level == 0` plus `renderable_texture_format()`
    in `check_transfer_supported()` for standalone texture transfers.
  - **C4:** Added shared GL/Metal regression controls in `tests/test_rendering.py`
    (C1–C3) and C++ arity-overload positive/negative controls in
    `validation/live_host.mm`.

| Role / Responsibility | Added from `9713d381` | Removed | Net |
| --- | ---: | ---: | ---: |
| **Total Harness (ΔH)** | **0** | **0** | **0** |
| Migration — Metal backend & copy shader (`renderer/metal/{backend.mm,shaders.metal}`) | +438 | −37 | +401 |
| Migration — GLSL→MSL translators (`renderer/metal/shader_translate.mm`, `tools/shader_translate.py`) | +153 | −42 | +111 |
| Migration — Live host & replay controls (`validation/live_host.mm`, `tests/test_{rendering,shader_translation}.py`) | +197 | −7 | +190 |
| **Total Migration (ΔM, informational)** | **+788** | **−86** | **+702** |

Harness **62,999 LOC** (`H_t`; **0** net from `9713d381`, **1 below** the
approved **63,000 LOC** ceiling; cumulative **+8,609** from B0 `54,390`,
temporary overlap **0**), migration **13,703 LOC** (`M_t`, informational;
**+702** from `9713d381`), total **76,702 LOC** (`C_t`). Documentation updates
(`docs/status.md`, `docs/budget.md`, and 5 dossiers) are outside the census.

### PR #376 final review pass R5–R6 (`af34bcb6`, 2026-12-24)

Zero-net-LOC corrective pass (`2481bd4b` → `af34bcb6`, **+195 / −195 = 0 net
harness LOC**, keeping `H_t = 62,999 / 63,000 LOC` with **0** temporary overlap
and **0** ceiling increase). Resolves R5 and R6 while consolidating
`Eu4Observation` / `Eu4ObservationSchedule` directly into `renderer/workload.h`
(eliminating dynamic schedule copying/allocation in `renderer/adapter.h`),
sharing target seed readback (`seed_target_if_needed`) across clear and blit in
`tools/capture/gl_observation.c`, and simplifying clear/draw undefined-aspect
error paths in `renderer/workload.mm`:

- **R5:** Routes `glCopyTexImage2D()` through `CAP_UNSUPPORTED`
  (`copy_tex_image_unrepresented`) while forwarding the original GL call,
  rejects `GL_GENERATE_MIPMAP` on `glCopyTexSubImage2D` destinations
  (`copy_destination_generate_mipmap_unsupported`), and rejects unrepresented
  native submission kinds in `tools/capture.py`.
- **R6:** Enforces internal consistency of depth/stencil/color attachment
  witnesses in `tools/capture.py` (requiring valid type, positive precision,
  format, and renderbuffer identity for present offscreen attachments and
  consistent zero-valued properties for absent attachments while preserving
  admission of the historical no-depth baseline `dsh-capture-rp_erqh0`).

| Role / Responsibility | Added from `2481bd4b` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Shared workload & observation schedule (`workload.{h,mm}`) | +63 | −86 | −23 |
| Harness — Adapter, capture provenance & verifier (`adapter.h`, `tools/capture/*`, `tools/capture.py`) | +80 | −83 | −3 |
| Harness — R5–R6 regression controls (`direct_workload.mm`, `test_capture.py`) | +52 | −26 | +26 |
| **Final pass ΔH (`2481bd4b` → `af34bcb6`)** | **+195** | **−195** | **0** |
| **Combined PR #376 ΔH (`795ac2fe` → `af34bcb6`)** | **+4,060** | **−821** | **+3,239** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **62,999 LOC** (`H_t`; **0** net from `2481bd4b`, **+3,239** across
PR #376, **1 below** the approved **63,000 LOC** ceiling; cumulative
**+8,609** from B0 `54,390`, temporary overlap **0**), migration **13,001 LOC**
(`M_t`, informational), total **76,000 LOC** (`C_t`).

### PR #376 review corrections R1–R4 (`2481bd4b`, 2026-12-23)

Operator-approved review-closure pass on PR #376 (`2e53fdcc` → `2481bd4b`,
permanent harness ceiling raised **62,530 → 63,000 LOC**, temporary overlap
**0**; protected `renderer/adapter.h` boundary edit approved). Fixes four
correctness issues while consolidating shared transitions (`draw_semantics.h`),
Metal transfer initialization/copy (`encode_target_color_copy`), and shared
observation definedness admission (`eu4_workload_check_observations` via
`eu4_observation_schedule_check`):

- **R1:** Cross-submission color/depth/stencil native attachment identity
  validation across draws, clears, transfer sources/destinations, and
  presentations; renderbuffer storage/delete lifecycle interposition; Python
  verifier parity for attachment identity, shared renderbuffers, `drawable`,
  and `color_bits`.
- **R2:** Provenance-driven texture reuse refusing opaque mutations (nonzero
  mip levels, cube-map faces, PBO/null uploads, compressed subimages, mipmap
  generation, `glCopyTexImage2D`) and refusing CPU updates on GPU-transfer
  textures so GPU-produced pixels cannot be uploaded as `texture_update`.
- **R3:** Unconditional `ensure_target_initialized()` on source and destination
  before blits via shared `encode_target_color_copy()` in both ordered
  `execute_transfer()` and `metal_incremental_resolve_texture()`.
- **R4:** Shared ordered observation definedness check integrated into
  `eu4_workload_check_observations()` / `eu4_observation_schedule_check()` for
  both OpenGL and Metal.

| Role / Responsibility | Added from `2e53fdcc` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Shared transition & workload semantics (`draw_semantics.h`, `workload.{h,mm}`) | +161 | −87 | +74 |
| Harness — Metal transfer init consolidation (`renderer/metal/backend.mm`) | +36 | −35 | +1 |
| Harness — Adapter, capture provenance & verifier (`adapter.h`, `tools/capture/*`, `tools/capture.py`) | +383 | −102 | +281 |
| Harness — R1–R4 regression controls (`direct_workload.mm`, `test_capture.py`, `test_rendering.py`) | +312 | −17 | +295 |
| **Review pass ΔH (`2e53fdcc` → `2481bd4b`)** | **+892** | **−241** | **+651** |
| **Combined PR #376 ΔH (`795ac2fe` → `2481bd4b`)** | **+3,962** | **−723** | **+3,239** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **62,999 LOC** (`H_t`; **+651** from `2e53fdcc`, **+3,239** across
PR #376, **1 below** the approved **63,000 LOC** ceiling; cumulative
**+8,609** from B0 `54,390`, temporary overlap **0**), migration **13,001 LOC**
(`M_t`, informational), total **76,000 LOC** (`C_t`). Documentation updates
(`docs/budget.md`, `docs/status.md`, `_GfxPresent.md`) are outside the census.

### Complete authentic OpenGL capture and shared replay (PR #376, `c245449a`, 2026-12-23)

Operator-approved expansion of PR #376 (`docs/cumulative-g-menu-acceptance`,
`c245449a`, permanent harness ceiling raised **59,780 → 61,530 → 62,530 LOC**,
temporary overlap **0**). Extends the shared OpenGL/Metal canonical workload
contract, conservative aspect-level definedness and effective-clear semantics,
`EU4_OP_TRANSFER` (`glCopyTexSubImage2D` / `glBlitFramebufferEXT`), depth/stencil
and 4× MSAA OpenGL replay, invisible `NSOpenGLView` `FBO 0` default-drawable
replay in `renderer/adapter_gl.mm` (pure headless CGL preserved for all
offscreen workloads), independent Cocoa surface geometry witness and
`launch-receipt.json` cross-verification, Metal compatible single-sample
target transfer reuse and explicit `EU4_UNSUPPORTED` refusals, and all 11
required regression controls. All PR #376 deltas are accounted conservatively
under the harness account `H_t`.

| Role / Responsibility | Added from `795ac2fe` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Workload contract & shared semantics (`draw_semantics.h`, `workload.{h,mm}`, `workload_view.py`) | +627 | −30 | +597 |
| Harness — Shared replay backends (`renderer/gl/backend.c`, `renderer/metal/backend.mm`) | +550 | −150 | +400 |
| Harness — Acquisition, adapters & verification (`renderer/adapter_gl.mm`, `tools/capture/*`, `tools/capture.py`) | +1,518 | −367 | +1,151 |
| Harness — Build & qualification alignment (`CMakeLists.txt`, `validation/host.mm`, `validation/qualify.py`) | +6 | −5 | +1 |
| Harness — Regression controls & native fixtures (`tests/direct_workload.mm`, `tests/test_{workload,rendering,capture}.py`) | +458 | −19 | +439 |
| **Total Harness (ΔH)** | **+3,159** | **−571** | **+2,588** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **62,348 LOC** (`H_t`; **+2,588 net harness LOC**, **182 below** the
approved **62,530 LOC** ceiling; 56 LOC under the revised +2,644 projection;
cumulative **+7,958** from B0 `54,390`, temporary overlap **0**), migration
**13,001 LOC** (`M_t`, informational), total **75,349 LOC** (`C_t`).
Documentation updates (`docs/budget.md`, `docs/status.md`, `_GfxPresent.md`)
are outside the census.

### Window 9 integration (`blend[2]==0` alpha normalization and GPU host control, 2026-12-23)

Integrated autonomous Window 9 (`session-ed0d09e2`, candidate `011f8fe`) onto
`redevelopment` (`47cf6830`): copies RGB blend factors and equation to the
alpha slots in `renderer/live/eu4_metal_live.mm` when `blend[2] == 0`
(non-separate `glBlendFunc`/`glBlendEquation` semantics), adds a GPU-executed
positive (`blend[2]==0`) and discriminating negative (`blend[2]==1`) draw
control in `validation/live_host.mm`, and records Window 9 target-backed
producer diagnostics in `_GfxDraw.md`, `_GfxSetBlendState.md`, and
`docs/status.md`.

| Role / Responsibility | Added from `47cf6830` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness | 0 | 0 | 0 |
| Migration — Live Metal blend fix (`renderer/live/eu4_metal_live.mm`) | +5 | 0 | +5 |
| Migration — Live host GPU blend control (`validation/live_host.mm`) | +189 | 0 | +189 |
| **Total Migration (ΔM, informational)** | **+194** | **0** | **+194** |

Harness **59,760 LOC** (`H_t`; **0 net harness LOC**, 20 below the approved
**59,780 LOC** ceiling; cumulative **+5,370** from B0 `54,390`, temporary
overlap **0**), migration **13,001 LOC** (`M_t`, informational), total
**72,761 LOC** (`C_t`).

### Cumulative reconstructed OpenGL validation

The operator approved the protected changes to capture admission, observation
provenance, reviewed framebuffer comparison and scientific refusal settlement
before implementation. Reuse the existing patch transaction, capture worker,
LLDB observer, evidence admission and canonical comparator. The growth covers
transaction evidence, direct G capture, independent framebuffer admission and
the boundary between reconstruction refusals and operational failures. The
regression controls cover those distinctions in both native observation paths
and in reviewed comparison routing.

| Responsibility | Added from `9406c0f3` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Enabling and shared tooling | 420 | 85 | +335 |
| Harness — Regression controls and native fixtures | 209 | 8 | +201 |
| **Harness total** | **629** | **93** | **+536** |
| Migration — Live G installer and refusals | 67 | 46 | +21 |
| **Combined** | **696** | **139** | **+557** |

Harness **59,760 LOC**, 20 below the approved ceiling. Cumulative harness
growth from B0 is **+5,370 LOC**. Migration **12,807 LOC**, informational.
Combined census **72,567 LOC**. Temporary overlap **0**. Actual harness growth
exceeded the +500 estimate by 36 LOC, mainly in explicit refusal and trusted
comparison verification. The existing native fixture was extended under the
harness account. Authentic O/G acceptance requires a separately authorized
diagnostic window.

### Window 8 tooling fix W8-H1 (`_probe_loop` deadline tail guard, 2026-12-23)

Operator-approved protected-boundary fix (within the existing **59,230 LOC**
ceiling, estimate +10 net harness LOC; actual **+10 net harness LOC**, 0 LOC
variance, **6 lines below ceiling**, temporary overlap 0). Raises the
`_probe_loop` polling gate and `_run_monitored` pre-launch check in
`tools/original_process.py` from `10s` to `12s` (`10s` teardown reserve + full
`2s` probe budget) with fixed `timeout=2` for `eu4-window-probe` and `lsof`,
eliminating clipped sub-second `TimeoutError` aborts at the deadline tail
(`dsh-metal-6ycqawo3`) without weakening isolation or genuine probe-hang
detection.

| Role / Responsibility | Added from `167a10f0` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Shared (`tools/original_process.py`) | +5 | −5 | 0 |
| Harness — Tests (`tests/test_capture.py`) | +10 | 0 | +10 |
| **Total Harness (ΔH)** | **+15** | **−5** | **+10** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **59,224 LOC** (`H_t`; +10 net from `167a10f0`, **6 lines below the
approved 59,230 LOC ceiling**; cumulative **+4,834** from B0 `54,390`,
temporary overlap 0), migration **12,786 LOC** (`M_t`, informational), total
**72,010 LOC** (`C_t`). Documentation updates (`docs/status.md`,
`docs/budget.md`) are outside the census.

### Window 8 integration (2026-12-23)

Integrated verified autonomous Window 8 documentation/evidence progress
(`0393b85..bd2b2c4`, `session-ec746615`, 1 round, terminated operationally at
minute 37.9 by the `_probe_loop` clipped-timeout bug in
`tools/original_process.py` during `dsh-metal-6ycqawo3`) onto `redevelopment`
(from `43f3687a`). Window 8 completed and settled the null-RSI
`_GfxSetBlendState` (`0x146eaaa` inv 6) O/G/M reviewed `exact` triangle
(O `dsh-trace-6b3nkqck`, G `dsh-trace-x_p05gf0`, M `dsh-trace-gnbj9vr4`) and
localized the remaining main-menu UI pixel discrepancies against authentic O
`dsh-capture-v2sve592`. Temporary diagnostic draw-logging scaffolding
(`/* EU4_DIAG_BEGIN */ ... /* EU4_DIAG_END */`, 137 lines in
`renderer/metal/backend.mm` committed in `bd2b2c4` on operational abort) was
excluded from `redevelopment` and removed from the persistent candidate via a
linear maintenance commit while retaining `.build/r17-menu/diag-draws.txt`
(19 programs, 256 draws).

| Role / Responsibility | Added from `43f3687a` | Removed | Net |
| --- | ---: | ---: | ---: |
| **Total Harness (ΔH)** | **0** | **0** | **0** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **59,214 LOC** (`H_t`; +0 from `43f3687a`, **16 lines below the
approved 59,230 LOC ceiling**; cumulative **+4,824** from B0 `54,390`,
temporary overlap 0), migration **12,786 LOC** (`M_t`, informational), total
**72,000 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md`,
`docs/status.md`, `docs/budget.md`, `_GfxSetBlendState.md`, `_GfxPresent.md`)
are outside the census.

### Window 7 integration (2026-12-22)

Integrated autonomous Window 7 (`f9bedc5..886e608`, `session-06d05596`, 15
rounds, clean expiry, 0 operational/tooling errors) onto `redevelopment` (from
`5ae2b307`). Broadened reconstructed-GL `eu4_gl_live_set_vertex_buffers` to
preserve the current-shader attribute-disable walk (`renderer/live/eu4_gl_live.cpp`,
0 net LOC after consolidating `gl_disable_current_shader_attributes`), extended
the function comparison contracts (`validation/function_compare.py`) and contract
tests (`tests/test_trace.py`) for shader-present vertex bindings,
cached-signature texture rebinds, and null-RSI `_GfxSetBlendState` with
`failed_effects`, settled 4 new O/G/M reviewed `exact` triangles, and directly
measured the `caps[7..10]` runtime parity gap (`O/G = 1,1,1,1` vs `M = 0,0,0,0`).

| Role / Responsibility | Added from `5ae2b307` | Removed | Net |
| --- | ---: | ---: | ---: |
| **Total Harness (ΔH)** | **0** | **0** | **0** |
| Migration — Reconstructed GL (`renderer/live/eu4_gl_live.cpp`) | +33 | −33 | 0 |
| Migration — Function comparison contracts (`validation/function_compare.py`) | +111 | −55 | +56 |
| Migration — Contract controls (`tests/test_trace.py`) | +123 | −20 | +103 |
| **Total Migration (ΔM, informational)** | **+267** | **−108** | **+159** |

Harness **59,214 LOC** (`H_t`; +0 from `5ae2b307`, **16 lines below the
approved 59,230 LOC ceiling**; cumulative **+4,824** from B0 `54,390`,
temporary overlap 0), migration **12,786 LOC** (`M_t`, informational), total
**72,000 LOC** (`C_t`). Documentation updates (`docs/status.md`,
`docs/budget.md`, and 11 knowledge dossiers) are outside the census.

### Window 6 tooling fix W6-H1 (`eu4_progress defer`, `5ae2b307`, 2026-12-22)

Operator-approved harness fix (ceiling raised **59,180 → 59,230 LOC**, estimate
+36 net harness LOC; actual **+40 net harness LOC**, +4 over estimate, **16
lines below ceiling**, temporary overlap 0). Adds `action: "defer"` (requiring
`id`, `reason`, and `dossier`) to `dsh/plugin/progress.js` and
`dsh/plugin/tools.js` so unachievable or acquisition-limited investigations can
be popped and recorded in a bounded `deferred` audit log without crediting
correspondence, carrying unestablished effects onto parents, or unlocking normal
Metal.

| Role / Responsibility | Added from `d34e5b45` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Scientific progression & tool schema (`dsh/plugin/{progress,tools}.js`) | +14 | −2 | +12 |
| Harness — Deferral controls (`dsh/plugin/tests/integration.test.js`) | +28 | 0 | +28 |
| **Total Harness (ΔH)** | **+42** | **−2** | **+40** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **59,214 LOC** (`H_t`; +40 net from `d34e5b45`, **16 lines below the
approved 59,230 LOC ceiling**; cumulative **+4,824** from B0 `54,390`,
temporary overlap 0), migration **12,627 LOC** (`M_t`, informational), total
**71,841 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md`,
`docs/status.md`, `docs/budget.md`) are outside the census.

### Window 6 integration and W6-H2 test isolation fix (`d34e5b45`, 2026-12-22)

Integrated autonomous Window 6 (`065d951..25a1a69`, `session-4173bda7`) onto
`redevelopment` (from `3b1b9e35`) together with W6-H2 (`InventoryTests.setUp`
isolates Seatbelt-inherited `EU4_AGENT_EVIDENCE` in `tests/test_evidence.py`,
+6 harness test LOC, within the approved 59,180 LOC ceiling). Window 6 fixed
the Allman-style function-header regex in `renderer/metal/shader_translate.mm`
(`\)\s*([;{])`), added an Allman `eu4_target_uv` MSL rewrite control in
`validation/live_host.mm`, verified Credits/Options upright against authentic
original GL `dsh-capture-v2sve592`, and closed 4 O/G/M reviewed `exact`
triangles.

| Role / Responsibility | Added from `3b1b9e35` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Test environment isolation (`tests/test_evidence.py`) | +6 | 0 | +6 |
| **Total Harness (ΔH)** | **+6** | **0** | **+6** |
| Migration — Metal shader orientation rewrite (`renderer/metal/shader_translate.mm`) | +1 | −1 | 0 |
| Migration — Allman orientation host control (`validation/live_host.mm`) | +14 | −3 | +11 |
| **Total Migration (ΔM, informational)** | **+15** | **−4** | **+11** |

Harness **59,174 LOC** (`H_t`; +6 net from `3b1b9e35`, **6 lines below the
approved 59,180 LOC ceiling**; cumulative **+4,784** from B0 `54,390`,
temporary overlap 0), migration **12,627 LOC** (`M_t`, informational), total
**71,801 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md`,
`docs/status.md`, `docs/budget.md`, and 7 knowledge dossiers) are outside the
census.

### Window 5 tooling fixes H1–H3 (`3b1b9e35`, 2026-12-22)

Operator-approved harness tooling package (ceiling raised **59,052 → 59,180
LOC**, estimate +108 net harness LOC; actual **+117 net harness LOC**, +9 over
estimate, **12 lines below ceiling**, temporary overlap 0):
- **H1:** Single-point lossless JSON output normalization in
  `dsh/plugin/tools.js` (`mountTools`), fixing DSH `INVALID_TOOL_OUTPUT` errors
  on `eu4_progress` (41/41 in Window 5) and unrecorded `eu4_live_compare` (7/45).
- **H2:** Direct operator-bound `mode: "gl"` capture (`acquire-gl` via shared
  `_acquire_direct` in `tools/capture.py` + `eu4_capture` `mode: "gl"` and
  bounded `selection` in `dsh/plugin/tools.js`), unblocking authentic original GL
  later-frame captures inside Seatbelt without weakening isolation.
- **H3:** Generalized `_capture_dirs` / `inspect_gl_capture` in
  `tools/evidence.py` to support `dsh-gl-*` (`gl-live/` subdir +
  `artifact-admission.json` + inventory summary) and pre-observation
  `dsh-capture-*` directories.

| Role / Responsibility | Added from `a4e6344e` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — DSH tool routing & lossless JSON (`dsh/plugin/tools.js`) | +25 | −14 | +11 |
| Harness — Direct original GL capture (`tools/capture.py`) | +55 | −33 | +22 |
| Harness — GL/gl-live capture inspection (`tools/evidence.py`) | +31 | −20 | +11 |
| Harness — Controls (`integration.test.js`, `test_live.py`, `test_evidence.py`) | +87 | −14 | +73 |
| **Total Harness (ΔH)** | **+198** | **−81** | **+117** |
| **Total Migration (ΔM, informational)** | **0** | **0** | **0** |

Harness **59,168 LOC** (`H_t`; +117 net from `a4e6344e`, **12 lines below the
approved 59,180 LOC ceiling**; cumulative **+4,778** from B0 `54,390`,
temporary overlap 0), migration **12,616 LOC** (`M_t`, informational), total
**71,784 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md`,
`dsh/README.md`, `docs/status.md`, `docs/budget.md`) are outside the census.

### Window 5 integration and C1 guard (`a4e6344e`, 2026-12-22)

Integrated autonomous Window 5 (`b7e3742..a6d54f0`, `session-9521e15f`) onto
`redevelopment` (from `6a4ee405`) together with review fix C1 (`index > 1` /
`ordinal > 1` guard in `renderer/live/metal_live_adapter.mm` and negative check
in `validation/live_host.mm` so `checkpoint-present-later.bgra` cannot alias
presentation 1). The only harness change exposes the 5 new read-only Metal
report fields (`present_count`, `later_present_reached`, `later_present_index`,
`later_present_image`, `later_present_image_sha256`) in `tools/evidence.py`.

| Role / Responsibility | Added from `6a4ee405` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Evidence summary fields (`tools/evidence.py`) | +5 | −1 | +4 |
| **Total Harness (ΔH)** | **+5** | **−1** | **+4** |
| Migration — Live Metal later-present readback (`renderer/live/`) | +50 | −6 | +44 |
| Migration — Live host controls (`validation/live_host.mm`) | +63 | 0 | +63 |
| **Total Migration (ΔM, informational)** | **+113** | **−6** | **+107** |

Harness **59,051 LOC** (`H_t`; +4 net from `6a4ee405`, **1 line below the
approved 59,052 LOC ceiling**; cumulative **+4,661** from B0 `54,390`,
temporary overlap 0), migration **12,616 LOC** (`M_t`, informational), total
**71,667 LOC** (`C_t`). Documentation updates (`docs/status.md`,
`docs/budget.md`, and 5 knowledge dossiers) are outside the census.

### Native scientific continuation

The [implementation assessment](assessment/implementation/08-scientific-continuation.md)
records the justification for enabling growth, the approved request scope and
the verification plan. The implementation uses native DSH continuation,
existing comparison workers and launch-record persistence. This census is a
working-tree delta from `1c216aa1` and includes the new progression module.

| Role / responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — DSH tool, progression, launcher and recovery | 296 | 11 | +285 |
| Harness — capture request handling | 4 | 0 | +4 |
| Harness — reusable comparison routing and provenance | 24 | 15 | +9 |
| Harness — DSH and capture controls | 107 | 2 | +105 |
| **Harness total** | **431** | **28** | **+403** |
| Migration — scoped effects in existing function contracts | 7 | 0 | +7 |
| Migration — resolve observation control | 5 | 0 | +5 |
| **Migration total, informational** | **12** | **0** | **+12** |

Harness **58,965 LOC** (+4,575 from B0, **87 below the ceiling**, temporary
overlap 0), migration **12,485 LOC**, total **71,450 LOC**. Harness growth
falls within the assessed range. The migration delta is smaller than estimated
because this package reports existing observation coverage for resolve and
texture initialization. Additional graphics effects require their own
observations and controls. The instruction changes remove operational
restrictions in prose and contribute zero maintained LOC.

#### PR #375 review corrections

The review corrections replace the single-result progression logic and reuse
the current tool runner, Git file inventory and retained observation admission.
Persisted evidence retains its comparison and acquisition identity. The
progression checks use source continuity and library digests, while acquisition
provenance retains the unverified build association.

| Role / responsibility | Added from `59ec3252` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — DSH progression, tool checks and recovery | 182 | 136 | +46 |
| Harness — existing trace admission result | 1 | 1 | 0 |
| Harness — DSH regression controls | 65 | 42 | +23 |
| **Harness total** | **248** | **179** | **+69** |
| Migration — effect descriptions and trace source provenance in function comparisons | 24 | 0 | +24 |

Harness **59,034 LOC** (+4,644 from B0, **18 below the ceiling**, temporary
overlap 0), migration **12,509 LOC**, total **71,543 LOC**. The cumulative
scientific continuation change adds 472 harness LOC and 36 migration LOC
from `1c216aa1`.

#### PR #375 causal validity corrections

The follow-up replaces JavaScript source fingerprinting and partial
revalidation with the existing Python acquisition admission and the bound
Ninja target's dry-run result at acquisition and credit time. The progression
and proof checks cover invalidated discrepancy resolution (including question,
pair and tier matching), flat dependency obligations without cross-function
effect spoofing or nested-revisit duplication, clean reviewed `tools/` and
`validation/` sources, and full control trace re-admission with entry,
`findings` and `failed_effects` matching. Repeated test boilerplate in
`tests/test_trace.py` was consolidated (preserving every assertion) to fund
the persisted Python `progress_proof` / Ninja regression test and expanded JS
progression controls below the approved ceiling.

| Role / responsibility | Added from `89b46e5e` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — DSH progression and routing (`dsh/plugin/`) | 50 | 80 | −30 |
| Harness — acquisition and comparison admission (`tools/candidate.py`, `validation/function_compare.py`) | 75 | 3 | +72 |
| Harness — DSH and Python regression controls (`dsh/plugin/tests/`, `tests/test_trace.py`) | 314 | 343 | −29 |
| **Harness total** | **439** | **426** | **+13** |
| Migration, informational | 0 | 0 | 0 |

Harness **59,047 LOC** (+4,657 from B0, **5 below the ceiling**, temporary
overlap 0), migration **12,509 LOC**, total **71,556 LOC**. The cumulative
scientific continuation change adds **485 harness LOC** and **36 migration
LOC** from `1c216aa1`. (The intermediate `5a597869` commit reached 59,052
harness LOC before the follow-up fix for the missing `admitted_output_file`
import, tightened proof/progression checks and test consolidation brought the
final working tree to −5 net harness LOC from `5a597869`.)

### Window 4 integration, C1–C5 fixes, and Option 2 tooling V1/T1/T3 (`173b0e75`, 2026-12-21)

Integrated autonomous Window 4 (`7e828c1..d524f42`, `session-2eb94286`) onto
`redevelopment` (from `592fcff4`) together with candidate bug/test/doc fixes
C1–C5 (per-shader retained uniforms across flip-V variants, pre-encode
`_GfxResolve` validation + `bind_command_buffer`, `OrientationScope::Cube`
overload refusal, `ResolveContractTests` + `live_host.mm` controls) and
operator-approved Option 2 packages: **V1** (coherent E1-S01 over-capacity
control in `validation/host.mm` + updated `TYPED_FIXTURE_SOURCES` pin in
`validation/qualify.py`), **T1** (callsite-gated direct `E8 rel32` `caller_rva`
breakpoints in `tools/trace/function_trace.py`), and **T3** (steady-state
`window_probes` compaction with `window_probe_count` in
`tools/original_process.py`). Permanent harness ceiling raised **58,460 →
58,600 LOC** (estimate: ~+118 net harness LOC; actual: **+144 net harness
LOC**, +26 LOC over estimate due to full display/checks `_probe_key`, coherent
E1-S01 payload, and real-LLDB T1 test coverage; **38 lines below ceiling**,
temporary overlap 0).

| Role / Responsibility | Added from `592fcff4` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Research (`tools/trace/function_trace.py` T1) | +59 | −11 | +48 |
| Harness — Shared (`tools/original_process.py` T3) | +29 | −2 | +27 |
| Harness — Qualification (`validation/host.mm`, `validation/qualify.py` V1) | +15 | −11 | +4 |
| Harness — Tests (`tests/test_capture.py` T3, `tests/test_trace.py` T1) | +66 | −1 | +65 |
| **Total Harness (ΔH)** | **+169** | **−25** | **+144** |
| Migration — Engine (`renderer/engine/gfx_draw.{hpp,cpp}`) | +285 | −107 | +178 |
| Migration — Live (`renderer/live/eu4_{gl,metal}_live.*`, `metal_live_adapter.*`) | +646 | −126 | +520 |
| Migration — Metal (`renderer/metal/{backend,shader_translate}.*`) | +452 | −81 | +371 |
| Migration — Qualification contracts & host controls (`validation/function_compare.py`, `validation/live_host.mm`) | +423 | −7 | +416 |
| Migration — Tests (`tests/direct_workload.mm`, `tests/test_trace.py` contracts) | +403 | −5 | +398 |
| **Total Migration (ΔM, informational)** | **+2,209** | **−326** | **+1,883** |

Harness **58,562 LOC** (`H_t`; +144 net from `592fcff4`, 38 lines under the
approved **58,600 LOC** ceiling; cumulative **+4,172** from B0 `54,390`,
temporary overlap 0), migration **12,473 LOC** (`M_t`, informational), total
**71,035 LOC** (`C_t`). Documentation updates (`docs/status.md`,
`docs/status-history.md`, `docs/budget.md`, and 8 knowledge dossiers) are
outside the census.

### Windows 1–3 integration, Option C1 exactness, and Package A+B harness hardening (`e7311fde`, 2026-12-20)

Integrated the three autonomous candidate windows (`cffeedc7..9fdd0823`) onto
`redevelopment` (from `490b69f2`) together with four candidate bug fixes,
operator-approved Option C1 comparator exactness/tightening, and
operator-approved Package A+B harness fixes (T1: relative `inner_budget` +
`breakpoint_hit_count`/`caller_match_count`; T2: fatal Mach exception/signal
fail-fast; T3: 5-byte `E9 rel32` `resolve_dispatch`; T4: optional `caller_rva`
filtering across `tools/trace.py`, `tools/trace/function_trace.py`, and
`dsh/plugin/tools.js`). Permanent harness ceiling raised **58,270 → 58,460
LOC** (estimate: +170 net harness LOC; actual: **+150 net harness LOC**, −20
LOC under estimate, 42 lines below ceiling, temporary overlap 0).

| Role / Responsibility | Added from `490b69f2` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Agent (`dsh/plugin/tools.js`) | +6 | −0 | +6 |
| Harness — Research (`tools/trace.py`, `tools/trace/function_trace.py`) | +143 | −46 | +97 |
| Harness — Shared (`tools/original_process.py`) | +1 | −1 | 0 |
| Harness — Tests (`dsh/plugin/tests/integration.test.js`, `tests/test_trace.py` T1–T4) | +52 | −5 | +47 |
| **Total Harness (ΔH)** | **+202** | **−52** | **+150** |
| Migration — Engine & shared draw (`renderer/draw_semantics.h`, `renderer/engine/gfx_{clear,init_metal,set_textures}.*`) | +63 | −32 | +31 |
| Migration — Live (`renderer/live/eu4_{gl,metal}_live.*`, `metal_live_adapter.*`) | +1,592 | −110 | +1,482 |
| Migration — Metal & Workload (`renderer/metal/{backend,shader_translate}.mm`, `renderer/workload.mm`) | +258 | −62 | +196 |
| Migration — Qualification contracts & host controls (`validation/function_compare.py` [incl. C1 +44/−10], `validation/live_host.mm` [incl. +32/−2]) | +1,707 | −26 | +1,681 |
| Migration — Tests (`tests/test_trace.py` candidate contracts [incl. C1 +51/−1]) | +1,492 | −1 | +1,491 |
| **Total Migration (ΔM, informational)** | **+5,112** | **−231** | **+4,881** |

Harness **58,418 LOC** (`H_t`; +150 net from `490b69f2`, 42 lines under the
approved **58,460 LOC** ceiling; cumulative **+4,028** from B0 `54,390`,
temporary overlap 0), migration **10,590 LOC** (`M_t`, informational), total
**69,008 LOC** (`C_t`). Documentation updates (`AGENTS.migration.md`,
`dsh/README.md`, `docs/status.md`, `docs/status-history.md`, `docs/budget.md`,
and 20 knowledge dossiers) are outside the census.

### Persistent migration windows (2026-12-20)

The approved launcher change replaces the two-hour ceiling with the limit
of the existing Node expiry timer. It retains the default and live bounds.
From `9582a21e`, agent +6/−4 (+2) and tests +24/−14 (+10) give **+30/−18
(+12) harness**, migration +0/−0. Compared with the +9 estimate, the extra
three lines cover deterministic deadline and retained-diff checks. The real
brief refresh test subsumes the committed-drift setup and the missing-binding
loop covers the observer once. No new runtime or temporary overlap.

Harness **58,268** (+3,878 from B0, two lines free), migration **5,709**
(informational), total **63,977**. Direct Git diff from B0 is +10,409/−822
(+9,587). The prior migration entries sum to +5,849/−140 over their
respective intervals. Count subsequent isolated work against its own starting
revision and avoid charging already integrated code again.

The [two unmerged windows](status-history.md#persistent-candidate-continuation)
added migration work only. The first changed +1,985/−85 (+1,900), the second
+1,899/−115 (+1,784). Direct diff from `cffeedc7` to `03085a7d` follows.

| Candidate migration responsibility | Added | Removed | Net |
|---|---:|---:|---:|
| Engine and shared draw semantics | 19 | 3 | 16 |
| Live | 1,280 | 84 | 1,196 |
| Metal | 292 | 54 | 238 |
| Workload | 16 | 8 | 8 |
| Candidate comparison and host controls | 1,235 | 19 | 1,216 |
| Tests | 1,010 | 0 | 1,010 |
| **Total** | **3,852** | **168** | **3,684** |

The isolated checkout totals **67,661** (58,268 harness and 9,393 migration).
The validator is unchanged. Candidate comparison and negative controls
exercise the new function contracts and do not confer independent acceptance.

### `link8-next` integration and post-mortem harness hardening (`5bc0a187`, `a86fc4ab`, 2026-12-20)

Integrated the reviewed `review/phase7-link8-next` checkpoints (`4b4712ef`, `bcfc1ed4`,
`257427b9`) covering dynamic live GLSL→MSL translation in `_GfxLinkShader`, dynamic
shader/created-state registries, and `_GfxInitializeTexture` reconstructed GL + live
contract (100% migration role, `ΔH = 0`), plus operator-approved harness fixes:
Workstream 2A (`eu4_emulate` Ghidra 12.2 / OpenJDK 25 Seatbelt & dot-free
`EU4_GHIDRA_TMP` binding, omitting `eu4_emulate` when unprovisioned), 2B
(`_probe_loop` window-teardown shutdown-race fix), 2C (`eu4_inspect` trace
admission/Metal tail events/GL capture support/`evidence:` hint), and the
`tools/trace/function_trace.py` private `SBDebugger` + `SBListener.WaitForEvent()`
fix for the `SetAsync(True)` + `SetIgnoreCount()` race discovered during clean-build
confirmation.

| Role / Responsibility | Added from `3277d30b` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Agent (`dsh/run.py`, `dsh/plugin/{index,tools}.js`) | +73 | −14 | +59 |
| Harness — Research (`tools/research.py`, `tools/trace/function_trace.py`) | +53 | −32 | +21 |
| Harness — Shared (`tools/evidence.py`, `tools/original_process.py`) | +123 | −54 | +69 |
| Harness — Tests (`dsh/plugin/tests/integration.test.js`, `tests/test_{capture,launcher,trace,workload}.py`) | +137 | −34 | +103 |
| **Total Harness (ΔH)** | **+386** | **−134** | **+252** |
| Migration — Build (`CMakeLists.txt`) | +20 | −0 | +20 |
| Migration — Metal (`renderer/metal/shader_translate.{h,mm}`) | +1,602 | −0 | +1,602 |
| Migration — Live (`renderer/live/eu4_{gl,metal}_live.*`, `metal_live_adapter.*`) | +359 | −49 | +310 |
| Migration — Qualification (`validation/{function_compare.py,live_host.mm}`) | +246 | −9 | +237 |
| Migration — Tests (`tests/test_trace.py` `_GfxInitializeTexture` contract) | +161 | −0 | +161 |
| **Total Migration (ΔM, informational)** | **+2,388** | **−58** | **+2,330** |

The finalized Git-blob census at `a86fc4ab` is **58,256 harness LOC** (`H_t`; +252 net
from `3277d30b`, 14 lines under the approved **58,270 LOC** ceiling; cumulative
**+3,866** from B0 `54,390`, temporary overlap 0; +6 LOC variance on the +35 estimate
for the `function_trace.py` fix), **5,709 migration LOC** (`M_t`, informational), and
**63,965 total LOC** (`C_t`). Documentation updates (`AGENTS.migration.md` at 11,906
bytes, `dsh/README.md`, `docs/status.md`, `docs/status-history.md`, `docs/budget.md`,
and three dossiers) are outside the census.

### Silent background launches (2026-12-20)

The operator approved using EU4's built-in SDL dummy audio driver, the revised
ceiling above and one bounded background smoke trace. Shared launch
preparation supplies the process environment to both the direct runner and
LLDB. The direct receipt records the effective driver. This reuses the game
binary and existing launch owner, with no external audio tool or persistent
audio setting. Existing lifecycle fixtures verify the child value when the
parent requests CoreAudio and exercise cleanup and refusal paths.

The change is +3/−1 shared enabling LOC and +9/−3 test LOC, or +12/−4
maintained lines from `5e9d24c9`. The resulting harness census is
**58,004 LOC** (+3,614 from B0), with **3,379 migration LOC** and **61,383
total LOC**. Temporary overlap is zero. The twelve remaining lines under the
ceiling belong to the approved silent-launch scope.

### Startup probe re-anchoring and multisampled diagnostic present readback (Option A, 2026-12-20)

To enable direct O/M pixel comparison of EU4's first presented frame (`_GfxPresent` inv 1) without altering user `settings.txt` (`multi_sampling=4`) or weakening single-sample replay admission, extended `tools/capture/gl_interpose.mm` (shared `reanchor_empty_transaction` across `observe_activation`, `lifecycle`, and `capture_submission` strictly while `submissions == 0 && frames == 0`) and `tools/capture/gl_observation.c` (allowing diagnostic pre-swap `drawable_image` readback at `samples > 1` while keeping `replayable` single-sample-only). On 2026-12-20 the operator approved Option A (initial estimate +70/−10, net +60 LOC).

| Harness responsibility | Added from `63f8df1b` | Removed | Net |
| --- | ---: | ---: | ---: |
| Acquisition (`tools/capture/gl_interpose.mm`, `gl_observation.c`) | +41 | −9 | +32 |
| Tests (`tests/direct_workload.mm`, `tests/test_capture.py`) | +59 | −5 | +54 |
| **Total Harness (ΔH)** | **+100** | **−14** | **+86** |

The tracked census is **57,996 harness LOC** (H_t; +86 net from `63f8df1b`, **+26 LOC** above the +60 estimate due to re-anchoring across `lifecycle()`/`capture_submission()` when `_GfxInit` switches away from SDL's splash context via CGL and the native 4× MSAA fixture in `direct_workload.mm`; cumulative **+3,606** from B0 `54,390`, temporary overlap 0), **3,379 migration LOC** (M_t, informational), and **61,375 total LOC** (C_t). Documentation updates (`docs/status.md`, `_GfxPresent.md`, `docs/budget.md`) are outside the census.

### Universal shader dependency prefix (2c), anisotropy fix and first-frame presented readback (2b) (2026-12-19)

Exposed the host-provisioned universal (`arm64`+`x86_64`) static `glslang 16.7.0` + `SPIRV-Cross 1.4.370.0` prefix (`~/.local/share/eu4-shader-deps`) read-only inside Seatbelt (`EU4_SHADER_DEPS_PREFIX` in `dsh/run.py`) and `CMakeLists.txt` (Workstream 2c), fixed Metal anisotropy capability `16` at `+0x14` in `_GfxGetGraphicsSettings`, and wired first-present `checkpoint-present.bgra` readback across `metal_live_adapter.*`, `eu4_metal_live.mm`, `tools/evidence.py`, and `validation/live_host.mm` (Workstream 2b). On 2026-12-19 the operator approved both Workstreams 2b and 2c.

| Role / Responsibility | Added from `46edc146` | Removed | Net |
| --- | ---: | ---: | ---: |
| Harness — Agent (`dsh/run.py`) | +12 | −1 | +11 |
| Harness — Build (`CMakeLists.txt`) | +11 | −0 | +11 |
| Harness — Shared (`tools/evidence.py`) | +2 | −1 | +1 |
| Harness — Tests (`tests/test_launcher.py`) | +24 | −9 | +15 |
| **Total Harness (ΔH)** | **+49** | **−11** | **+38** |
| Migration — Live (`renderer/live/{eu4_metal_live.mm,metal_live_adapter.*}`) | +31 | −5 | +26 |
| Migration — Host controls (`validation/live_host.mm`) | +53 | −2 | +51 |
| **Total Migration (ΔM, informational)** | **+84** | **−7** | **+77** |

The tracked census is **57,910 harness LOC** (H_t; +38 net from `46edc146`, cumulative **+3,520** from B0 `54,390`, temporary overlap 0), **3,379 migration LOC** (M_t, informational), and **61,289 total LOC** (C_t). Documentation updates (`AGENTS.migration.md` at 11,759 bytes, `dsh/README.md`, `docs/status.md`, `docs/budget.md`, and four dossiers) are outside the census.

### Integration of autonomous migration candidate `phase7-180b` (`25ba590b`, 2026-12-19)

Integrated the 9 reviewed checkpoints from `session-0a9b29b3` (`review/phase7-180b`, `55769bfb`..`25ba590b`) covering `_GfxSetShader`, `_GfxSetTextures`, `_GfxDraw` (inv 1), `_GfxSetDepthStencilState` (inv 3↔1), `_GfxPresent` (inv 1), and `_GfxLinkShader` (inv 1 O/G/M, inv 8 O/G). Under the role-separated policy, this change is 100% autonomous migration (**ΔH = 0**, **ΔM = +3,302**; informational only).

| Migration responsibility | Added from `dc94cb84` | Removed | Net |
| --- | ---: | ---: | ---: |
| Engine (`renderer/engine/gfx_{draw,init_metal,set_depth_state,set_shader,set_textures}.*`) | +572 | −36 | +536 |
| Live (`renderer/live/eu4_{gl,metal}_live.*`, `metal_live_adapter.*`) | +1,273 | −29 | +1,244 |
| Live contracts & host (`validation/function_compare.py`, `validation/live_host.mm`) | +719 | −4 | +715 |
| Build (`CMakeLists.txt`) | +9 | −1 | +8 |
| Tests (`tests/direct_workload.mm`, `tests/test_trace.py`) | +804 | −5 | +799 |
| **Total Migration (ΔM)** | **+3,377** | **−75** | **+3,302** |

The tracked census is **57,872 harness LOC** (H_t unchanged; ΔH = 0), **3,302 migration LOC** (M_t, informational), and **61,174 total LOC** (C_t).

### Qualification classification, spill-file reads, Seatbelt TMPDIR isolation, and Rosetta trace return capture (2026-12-19)

Post-mortem analysis of `session-0a9b29b3` (`phase7-180b`, 9 checkpoints `55769bf`..`25ba590`, terminated at minute 96.7 of 120 with `operational-error` in `eu4_qualify`) exposed four harness/tooling defects: `dsh/plugin/tools.js` terminating the session as `operational-error` on candidate-side `eu4_qualify` `invalid_provenance` (`renderer/engine/gfx_draw.hpp` in pinned `TRUSTED_ABI`), `dsh/run.py` setting Seatbelt `TMPDIR=.build` so `tools/candidate.py` rejected 79/88 `tests.test_trace` producer/verifier tests as temporary storage, `dsh/plugin/session.js` blocking `read`/`grep` on DSH's own active-session `dsh-spill-*` files (14 spills), and `tools/trace/function_trace.py`'s bare `thread.StepOut()` stopping at `entry+1` under Rosetta during `count > 1` traces of tail-jump functions (`_GfxLinkShader`).

On 2026-12-19 the operator approved the scoped Workstream 1 fixes, the protected `dsh/` and `tools/trace/function_trace.py` boundaries, the +153 net LOC estimate (projected 57,872 LOC), and bumping `preset-standard.tool-fs` from `300 / 16384` to `400 / 24576`.

| Responsibility | Added from `af6a93ea` | Removed | Net |
| --- | ---: | ---: | ---: |
| Agent (`dsh/plugin/tools.js`, `session.js`, `dsh/run.py`) | +30 | −10 | +20 |
| Research (`tools/trace/function_trace.py`) | +86 | −39 | +47 |
| Tests (`dsh/plugin/tests/integration.test.js`, `tests/test_{launcher,trace}.py`) | +91 | −5 | +86 |
| **Total** | **+207** | **−54** | **+153** |

The tracked census is **57,872 harness LOC**, **0 migration LOC** and **57,872 total**, with cumulative harness growth of **+3,482** from B0 (`54,390`; temporary overlap 0; **0 LOC variance** against the approved +153 estimate). Documentation updates (`AGENTS.migration.md` at 11,844 bytes, `docs/knowledge/renderer/live-seams.md`, `docs/knowledge/gfx/shaders/_GfxLinkShader.md`, `dsh/README.md`, and `docs/budget.md`) are outside the census.

### Trace-driven tool recovery, Seatbelt git/provenance, `eu4_inspect` receipt fix, and context boundaries (2026-12-19)

Post-mortem analysis of `session-920e9562` (terminated at minute 7.6 of 120 with
`operational-error` on a candidate `NameError` in `validation/function_compare.py`)
and `session-3fb2e8e0` exposed four concrete harness defects: non-privileged
candidate-modified Python crashes terminating sessions as `operational-error`,
`/usr/bin/git` (`xcrun` shim) failing with exit 72 under Seatbelt (also leaving
`tools/candidate.py` provenance `head`/`worktree_dirty` null and adding ~1s per
confined tool call), `eu4_inspect` rejecting all real `dsh-metal-*` captures
whose `launch-receipt.json` exceeded 256 KiB (up to 703 KiB), and native `read`
bypassing `spill-policy` (50 KiB default) alongside visible harness-development
docs (`AGENTS.md`, `docs/budget.md`, `docs/assessment/`, `docs/plans/`).

On 2026-12-19 the operator approved the scoped candidate-modified crash recovery
rule, the protected `dsh/` and `tools/` boundaries, the initial +170 net LOC
estimate (projected ~57,667 LOC), and additionally directed hiding
harness-development docs (`AGENTS.md`, `docs/budget.md`, `docs/assessment/`,
`docs/plans/`) from autonomous migration workspaces.

| Responsibility | Added from `526eae85` | Removed | Net |
| --- | ---: | ---: | ---: |
| Agent (`dsh/plugin/session.js`, `tools.js`, `dsh/run.py`) | +133 | −28 | +105 |
| Shared (`tools/evidence.py`) | +66 | −52 | +14 |
| Acquisition (`tools/candidate.py`) | +5 | −2 | +3 |
| Tests (`dsh/plugin/tests/`, `tests/test_{evidence,launcher,live,workload}.py`) | +108 | −8 | +100 |
| **Total** | **+312** | **−90** | **+222** |

The tracked census is **57,719 harness LOC**, **0 migration LOC** and
**57,719 total**, with cumulative harness growth of **+3,329** from B0
(`54,390`; temporary overlap 0). The **+52 LOC** actual-vs-initial-estimate
variance (`57,719` vs `57,667`) comes from the operator-added harness-doc
exclusion across `seed_candidate` sparse-checkout, Seatbelt read/write denials,
and `session.js` guards (+36 LOC in `dsh/run.py` and `dsh/plugin/session.js`)
plus traceback-frame attribution in `dsh/plugin/tools.js` (+16 LOC); Shared
(+14), Acquisition (+3 vs +2) and Tests (+100 vs +101) matched estimates.
Documentation updates (`AGENTS.migration.md` at 11,860 bytes, `docs/status.md`,
four Phase-7 dossiers, `dsh/README.md`, and `docs/budget.md`) are outside the
census. The operator approved the +52 LOC variance on 2026-12-19.

### Candidate-only migration access (2026-12-19)

The operator approved the [candidate isolation scope](assessment/implementation/06-termination-and-traces.md#approval-scope-under-agentsmd-78)
with an estimate of +360 harness LOC from 57,240. The implementation uses
Git's shallow local transfer and DSH's existing sandbox runner interface.
It replaces shared Git store admission and broad subprocess reads for
autonomous migration. Host controls now use the candidate's temporary
directory for their report fixtures. No temporary overlap was used.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| DSH launcher and plugin | 168 | 20 | +148 |
| Profile and shared evidence discovery | 10 | 0 | +10 |
| Launcher, plugin and native host tests | 128 | 29 | +99 |
| **Total** | **306** | **49** | **+257** |

The tracked census is **57,497 harness LOC**, **0 migration LOC** and
**57,497 total**, with cumulative harness growth of **+3,107** from B0.
Actual net growth is 103 LOC below the approved estimate. The real Seatbelt
control, 28 DSH tests, 29 Python checks with one additional Ghidra case
skipped, both architecture builds and the native hosts (254 arm64 checks and
258 x86-64 checks) passed. This verification used disposable candidates and
offline controls.

### DSH compaction tuning, `eu4_inspect` Metal/association support, direct Metal capture, and invocation pairing (2026-12-19)

The `phase7/continuous-migration-60` session (`session-536760c8`, 4 checkpoints
`573c2a9f`..`a598ba04`) progressed across 4 full capabilities, but exposed five
repeatable friction points: 42 auto-compactions driven by `thresholdRatio: 0.14`
plus cache-breaking `tool-result-pruner` passes, zero-artifact `eu4_trace`
timeouts caused by equal inner/outer LLDB deadlines, `eu4_inspect` refusal on
`dsh-metal-*` captures and prepared program associations, manual `bash`
`tools.capture prepare --metal` ceremony plus unaligned init-shifted invocation
comparisons in `eu4_live_compare`, and 3 short end-of-session spin rounds once
`<10` minutes remained in the envelope.

Extend `dsh/run.py`, `dsh/plugin/session.js`, `dsh/plugin/tools.js`,
`tools/original_process.py`, `tools/trace/function_trace.py`, `tools/trace.py`,
`tools/evidence.py`, `tools/capture.py`, `validation/function_compare.py`, and
existing unit/plugin test suites without adding subsystems, dependencies,
controllers, or weakened controls. On 2026-12-19 the operator approved Option A
(initial estimate +234/−22, net +212 LOC), Extension B1 (direct `metal-live`
capture, initial estimate +25 net LOC), Extension B2 (explicit paired invocation
selection in `eu4_live_compare`, initial estimate +35 net LOC; combined estimate
+272 net LOC, projected ~57,031 LOC), and raising the inter-round reserve to 10
minutes (`ROUND_RESERVE_MS = 600_000`) to stop launching new rounds when `<10m`
remain.

| Harness responsibility | Added from `2e50cbca` | Removed | Net | Cumulative vs `bd719b90` |
| --- | ---: | ---: | ---: | ---: |
| Shared (`tools/evidence.py`, `tools/original_process.py`) | +158 | −12 | +146 | +329 |
| Acquisition (`tools/capture.py`) | +54 | −0 | +54 | +148 |
| Agent (`dsh/run.py`, `dsh/plugin/tools.js`, `dsh/plugin/session.js`) | +65 | −20 | +45 | +246 |
| Qualification (`validation/function_compare.py`) | +34 | −9 | +25 | +128 |
| Research (`tools/trace.py`, `tools/trace/function_trace.py`) | +20 | −0 | +20 | +301 |
| Tests (`tests/test_workload.py`, `test_trace.py`, `test_live.py`, `test_launcher.py`, `dsh/plugin/tests/integration.test.js`) | +200 | −8 | +192 | +1,637 |
| **Total** | **+531** | **−49** | **+482** | **+2,851** |

The [tracked census](#reproducing-the-census) gives H = C = **57,241 LOC**
and M = 0 (+482 net from `2e50cbca`'s 56,759; +210 LOC above the combined +272
initial estimate, driven by full negative-control test coverage for B1/B2 and
confinement paths (+94 tests above Option A's +98 estimate), strict symlink and
size-bound confinement in `tools/evidence.py` (+57 shared above +89), explicit
operator/request error classification in `tools/capture.py` (+29), and DSH
preset pruner/schema/reserve guards (+34), partially offset by −4 across
qualification/research; temporary overlap 0). The cumulative harness change from
`bd719b90` (B0 = 54,390) is +3,370/−519, net **+2,851 LOC**. Documentation
updates (`AGENTS.migration.md` at 11,654 bytes, new
`docs/knowledge/renderer/live-seams.md`, `dsh/README.md`, and `docs/budget.md`)
are outside the maintained source census. On 2026-12-19 the operator approved
the +210 LOC actual-vs-estimate variance (`57,241` vs `57,031`). A follow-up
fix resolving `_primary_checkout()` directly from Git worktree metadata without
spawning `tools.process.run` (`tools/evidence.py` +11/−13, `tests/test_evidence.py`
+1/−0, net −1 LOC) brings the tracked census to H = C = **57,240 LOC** (M = 0;
cumulative vs `bd719b90`: **+2,850 LOC**).

### `eu4_inspect` trace support, tool JSON Schemas, and DSH visibility controls (2026-12-19)

The `phase7/continuous-migration-60` session (`session-8d67961d`, checkpoint
`a2cbd0d7`) terminated operationally at minute 24.03 when `eu4_inspect` was
invoked on `evidence:dsh-trace-6naxp852`, because `python -m tools.evidence`
loaded `tools/evidence.py` as `__main__` while `tools.workload_view` raised
`tools.evidence.EvidenceError`, bypassing `main()`'s `except` clause and
exiting `1` with empty stdout. The trace also exposed non-JSON-Schema flat
parameter maps on all 11 `eu4_*` tools, 26 ad-hoc `bash` Python scripts reading
retained traces, dead `deliverable-file-references` (`present`) prompt text,
unrestricted native `read`/`grep`/`glob`/`read_image` sweeps into protected
`workloads/` and host logs, and candidate/integration `AGENTS.migration.md`
drift.

Extend `tools/evidence.py`, `dsh/plugin/tools.js`, `dsh/plugin/session.js`,
`dsh/plugin/index.js`, `dsh/profile/cordis.patch.yml`, `dsh/run.py`, and the
existing workload, launcher, and plugin suites without adding subsystems,
dependencies, controllers, or validator changes. On 2026-12-19 the operator
approved the full Option A plan (initial estimate +199/−14, net +185 LOC,
projected 56,732 LOC) and the protected `dsh/` and `tools/evidence.py`
boundaries.

| Harness responsibility | Added from `66824714` | Removed | Net | Cumulative vs `bd719b90` |
| --- | ---: | ---: | ---: | ---: |
| Shared (`tools/evidence.py`) | +93 | −18 | +75 | +183 |
| Build (`dsh/profile/cordis.patch.yml`) | +2 | −0 | +2 | +31 |
| Agent (`dsh/plugin/index.js`, `session.js`, `tools.js`, `dsh/run.py`) | +61 | −14 | +47 | +201 |
| Tests (`tests/test_workload.py`, `tests/test_launcher.py`, `dsh/plugin/tests/integration.test.js`) | +134 | −46 | +88 | +1,445 |
| **Total** | **+290** | **−78** | **+212** | **+2,369** |

The [tracked census](#reproducing-the-census) gives H = C = **56,759 LOC**
and M = 0 (+212 net from `66824714`'s 56,547; +27 LOC above the +185 estimate,
all in `tools/evidence.py` for clean symlink/size-bound hardening of
`inspect_trace` while `agent` (+47), `build` (+2) and `tests` (+88 vs +90)
matched or beat estimates; temporary overlap 0). The cumulative harness change
from `bd719b90` (B0 = 54,390) is +2,873/−504, net **+2,369 LOC**. Documentation
updates (`AGENTS.migration.md` at 11,818 bytes, `docs/status.md`,
`dsh/README.md`) are outside the maintained source census. No promotion or
merge is claimed; final approval of the +27 LOC actual-vs-estimate variance
(`56,759` vs `56,732`) remains with the operator.

### Pre-window trace isolation and DSH context pruning (2026-12-19)

The `phase7/continuous-migration-60` session (`session-705ddb83`, checkpoint
`0100a9e0`) terminated operationally at minute 11.7 when `eu4_trace` traced
pre-window `_GfxGetGraphicsSettings` (`0x15ed388`, `dsh-trace-ygcp8jis`),
because `verify_window_observation` required `window_count == 1` even when
EU4 had zero onscreen windows and valid display/focus isolation. The trace
also exposed ~32.7 KB of guard-blocked tools, host-leaked skills
(`~/.agents/skills/`), and DSH Web GUI/Agent Teams prompts in Step 1, plus
untriggered auto-compaction on `deepseek-v4.1-flash`'s 1M context window and
end-of-envelope spin-looping in `session-30`.

Extend the existing window probe, trace admission, DSH profile/preset patcher
and session reserve without adding subsystems, dependencies, controllers or
validator changes. On 2026-12-19 the operator approved the plan (initial
estimate +258/−52, net +206 LOC, projected ~56,536 LOC) and the protected
pre-window trace and DSH profile/guard boundaries.

| Harness responsibility | Added from `f123fae5` | Removed | Net | Cumulative vs `bd719b90` |
| --- | ---: | ---: | ---: | ---: |
| Shared (`tools/window_probe.mm`, `tools/original_process.py`) | +36 | −12 | +24 | +108 |
| Research (`tools/trace/function_trace.py`, `tools/trace.py`) | +67 | −42 | +25 | +281 |
| Build (`dsh/profile/cordis.patch.yml`) | +20 | −0 | +20 | +29 |
| Agent (`dsh/run.py`, `dsh/plugin/session.js`) | +70 | −16 | +54 | +154 |
| Tests (`tests/test_trace.py`, `tests/test_launcher.py`, `dsh/plugin/tests/integration.test.js`) | +102 | −8 | +94 | +1,357 |
| **Total** | **+295** | **−78** | **+217** | **+2,157** |

The [tracked census](#reproducing-the-census) gives H = C = **56,547 LOC**
and M = 0 (+217 net from `f123fae5`'s 56,330; +11 LOC above the +206 estimate;
enabling +74, shared/research +49, tests +94; temporary overlap 0). The
cumulative harness change from `bd719b90` (B0 = 54,390) is +2,647/−490, net
**+2,157 LOC**. Documentation updates (`AGENTS.migration.md` reduced to 11,564
bytes, `docs/status.md` slimmed to 50 lines with historical archive in
`docs/status-history.md`, `dsh/README.md`, and 26 retargeted links) are outside
the maintained source census. No promotion or merge is claimed; final approval
of the +11 LOC actual-vs-estimate variance (`56,547` vs `56,536`) remains with
the operator.

### Role-specific instructions (2026-12-19)

The shared file sends development procedures to every migration session.
Use DSH's installed instruction loader on the standard preset with a brief
tracked in the candidate. Extend the existing launcher, session guard and
checkpoint protections. A goal link alone would still load the development
instructions and could silently miss the brief. Retire that shared loading
behavior. No added dependency, controller, validator or live permission.

The starting harness census is 56,079 LOC. The initial estimate was +125/−25
LOC, net +100 (enabling +40, tests +60, scientific 0). Because DSH's `web`
profile mounts `dsh-agent-instructions` inside `preset-standard` rather than
the host plane, the launcher derives the `preset-standard` override from
`--dump-default-config` instead of duplicating the 173-line preset, enforces
full `--dump-config` tampering checks and fail-closed candidate brief
admission (`O_NOFOLLOW`, `fstat`, UTF-8, size cap and tracked-blob checks),
and tests all refusal paths plus the pinned DSH loader directly.

| Harness responsibility | Change from 56,079 | Combined from `5d21038f` (+/−, net) |
| --- | ---: | ---: |
| DSH profile (`dsh/profile/cordis.patch.yml`) | +9 | +9/−0 (+9) |
| DSH launcher and plugin (`dsh/run.py`, `dsh/plugin/`) | +84 | +128/−42 (+86) |
| Tests including DSH (`tests/test_launcher.py`, `dsh/plugin/tests/`) | +158 | +370/−249 (+121) |
| Earlier efficiency review (`tools/research.py`, `validation/function_compare.py`) | 0 | +77/−44 (+33) |
| **Total** | **+251** | **+584/−335 (+249)** |

The [tracked census](#reproducing-the-census) gives H = C = **56,330 LOC**
and M = 0 (+251 net from 56,079; enabling +93, tests +158, scientific 0; +151
over the +100 initial estimate). The cumulative harness change from `bd719b90`
(B0 = 54,390) is +2,370/−430, net **+1,940 LOC** (**+1,882 LOC** above the
prior +58 allowance / 54,448 ceiling). On 2026-12-19 the operator approved the
revised cumulative harness total (**56,330 LOC**, +1,940 from `bd719b90`,
temporary overlap 0) and the protected DSH launch/admission changes for this
scope; no further capacity is conferred.

### Migration session efficiency review (2026-12-19)

The tracked census at `5d21038f` is H = C = 56,081, M = 0. This is +1,691
from `bd719b90`, 1,633 above the recorded +58 allowance. The unmerged
`472d4759` candidate is separate. This measurement grants no extra capacity.

The December 18–19 sessions exposed a failed first research request, a
misleading selector error and a sampler input difference already present in
earlier captures. Reuse the read-only SQLite checks in `tools.research` at
launch, replace the directory-only check, clarify existing DSH tool contracts
and report relevant input differences alongside the live differential.
Use the existing comparison admission and Python binary decoding, Node and
unittest. Documentation alone would leave the missing preflight and diagnostic
blind spot. No new dependency, controller, validator or live authority is needed.

The initial estimate was +120/−20 lines, net +100 (scientific diagnostics
+35, enabling +15, tests +50). Reusing the test fixtures, consolidating
live-pair normalization and exercising the deadline with a controlled clock
removed more duplication than expected. No new maintained files were needed.

| Harness responsibility | Added from `5d21038f` | Removed | Net |
| --- | ---: | ---: | ---: |
| Live comparison in `validation/function_compare.py` | 68 | 39 | +29 |
| Static retrieval | 9 | 5 | +4 |
| DSH launcher and tool descriptions | 27 | 25 | +2 |
| Tests including DSH | 186 | 223 | −37 |
| **Total** | **290** | **292** | **−2** |

The [tracked census](#reproducing-the-census) gives H = C = **56,079 LOC**
and M = 0. The cumulative harness change from `bd719b90` is +2,076/−387,
net **+1,689 LOC**. The previously recorded overrun shrank by two lines.
Accepting this total still requires operator approval for **1,631 LOC**
above the recorded +58 allowance. This work assumes no increase or temporary
overlap. The original, larger estimate is no longer needed.

### Historical PR #373 approval request

The corrected tree measured
`H = C = 56,021 LOC` and `M = 0`. The cumulative harness allowance must reach
**+1,631 LOC** from `bd719b90`, an increase of **1,573 LOC** over the approved
+58. The review corrections reduced the tree by 88 LOC from `4ed5a4a5`.

| Responsibility | PR from `bd719b90` (+/−) | Review changes from `4ed5a4a5` (+/−) |
| --- | ---: | ---: |
| Scientific tools and acquisition | +494/−88 | +147/−231 |
| Live comparison | +183/−109 | +51/−103 |
| Native live integration | +53/−22 | 0 |
| DSH integration | +25/−11 | 0 |
| Tests including DSH | +1,134/−28 | +49/−1 |
| **Total** | **+1,889/−258** | **+247/−335** |

Most growth restores 50 independent regression methods and adds controls for
identity, acquisition, inspection and termination. The tooling reuses the
existing capture and trace verifiers, shared state comparator and session
guard. The review removed duplicate identity checks and reference discovery
while retaining the independent controls.

**Accounting example (role separation).** Starting at `B0 = 54,390`:

| Checkpoint change | `ΔH` | `ΔM` | `H_t` | `M_t` | Total `C_t` |
| --- | ---: | ---: | ---: | ---: | ---: |
| Agreed baseline `bd719b90` | 0 | 0 | 54,390 | 0 | 54,390 |
| Autonomous migration session adds +2,000 | 0 | +2,000 | 54,390 | +2,000 | 56,390 |
| Migration session retires −300 of its own code | 0 | −300 | 54,390 | +1,700 | 56,090 |
| Harness-only correction adds +50 | +50 | 0 | 54,440 | +1,700 | 56,140 |

The example's harness-only correction passes `H_t ≤ 54,390 + 58 = 54,448` even though total census is above the former total ceiling. A migration deletion does not free harness capacity.

The [migration rules](../AGENTS.md#4-budget-and-approval) apply independently of the historical measurements below. Preserve approvals and measurements at their recorded revisions. A census correction grants no additional capacity.

### Historical allowance records (harness-development budget; not migration gates)


## Approved source allowance and reconciliation

**Historical ceilings.** The reviewed baseline `e251536e` was **51,490 maintained LOC including tests**. The December 16 and 17 increases to 51,740 and 54,448 LOC are recorded below. The [current role-separated ceiling](#current-policy-role-separated-cumulative-source-budget-2026-12-18) governs new work. The architectural target remains **29,500 LOC**.

**Plan 03 scientific-tools adjustment (operator approval, 2026-12-16).** The approved adjustment covers the reviewed scientific acquisition tooling and its corrective controls. The R81 formatting restoration recovered the restored physical lines through genuine simplification; PR #366's R82 correction restored the two-line retained prepared-association presence check for reconstructed GL, leaving a final integrated census of **51,739 LOC** against base `df676584` (cumulative maintained-source raw diff **+3,642 / −3,393**, net **+249**; **1 LOC below** the revised **51,740 LOC** ceiling). The architectural target remains **29,500 LOC**. This adjustment is specific to the reviewed plan 03 functionality and is not a general relaxation of source discipline or of the approval rules below.

**Final Phase 6 stack adjustment (operator approval, 2026-12-17).** The approved final integrated census is **54,448 maintained LOC including tests** for PR #371 stacked on PR #370 (both reviewed through R12), against the `e251536e` baseline of 51,490. The permanent ceiling is raised from 51,740 to **54,448 LOC** (+2,708). The architectural target remains **29,500 LOC**, and zero net growth applies thereafter under the approved ceiling. PR #370 measures 52,547 LOC and the integrated #371 stack measures 54,448 LOC; no further capacity is conferred.

**Approved temporary overlap.** Up to **500 LOC in aggregate** above the applicable approved permanent ceiling is permitted at intermediate checkpoints. Overlap requires an identified replacement and retirement test, with peak and outstanding excess tracked across checkpoints, sessions and PRs and reconciled on retirement, normally by session close. Outstanding overlap carries forward without renewal. No promotion or merge above the applicable approved permanent ceiling.

**Intermediate verification and interruptions.** Ordinary authorized development experiments may verify an intermediate replacement within the approved overlap. Experiments that change protected integration or the validator revision require the applicable separate authorization under AGENTS §§8, 10 and 12; development verification neither promotes the candidate nor adopts a validator. An interrupted or unreconciled checkpoint remains recoverable and available for authorized development verification. Report any discovered breach and correct it before further source growth. If a necessary replacement cannot fit, report measured or concretely estimated peak LOC, outstanding overlap, the minimum additional overlap needed and its retirement condition, and seek specific approval before exceeding the interim maximum; continue other authorized work.

**Accounting.** Count maintained implementation once in scientific production code, enabling infrastructure or tests, including authored physical lines, comments, blanks, headers, executable configuration, scripts, build definitions and test hosts. Exclude ordinary documentation, immutable evidence and inert fixture payloads. Use the existing census script below on baseline `e251536e` and each settled tree, reading paths and bytes from the same revision. During development inspect `git status --porcelain=v1 --untracked-files=all --no-renames` and `git diff --numstat --no-renames HEAD`, include new untracked source separately, count staged and unstaged edits once at final contents, subtract deletions without reading missing paths, and count moves on both sides. Confirm estimates against the settled commit and recount the integrated tree against the current base before promotion and merge.

Report gross additions, removals and net by responsibility against the previous checkpoint and cumulatively against baseline, reconciling to the census. Justify enabling and test growth: changes over 200 net enabling LOC or 500 net total LOC, individually or cumulatively, trigger written justification within the allowance without repeated approval and grant no extra capacity. Only measured savings fund permanent additions. A census correction grants no additional capacity. The agent accounts for changes; DSH preserves them at checkpoints without a census hook or rejecting a recovery checkpoint on an uncertain count. No promotion or merge until verified at or below the applicable approved permanent ceiling.

**Plan 04 interactive launch reconciliation (2026-12-16).** Against redevelopment `ff1edbda` (51,739 LOC) the final candidate measures **51,713 LOC**, **27 LOC** below the approved permanent ceiling. Gross source changes: **512 additions, 538 removals, net −26**. By responsibility: native agent integration **−25** (gross +190/−215), tests **+18** (gross +315/−297), and other production code **−19** (gross +7/−26: acquisition −6, engine −2, live −8, workload −3). The initial plan 04 pass retired the optional `--headless` branch and its dedicated tests, removed documented dead helpers/accessors and duplicate engine state-header constants, consolidated repeated plugin argument construction and retained established goal identity across native clears. The corrective passes build a live binding only from the complete admitted envelope, refuse shared GL/Metal candidate artifacts including case, Unicode-equivalent and same-file aliases, establish session ownership only after successful admission and restrict pause/cancellation events to that owner, disarm a claimant whose initial ownership record cannot be persisted, and propagate failed mandatory owner/goal-change launch-record writes through the admission-failure path while keeping operator pause effective. They also restore explicit stale-session, wrong-workspace and fresh goal-event pre-step admission controls and consolidate launcher and test argument construction while extending missing-binding, artifact-conflict, ownership and refusal controls. No scientific capability or validator changed.

**Plan 05 native continuation reconciliation (2026-12-16).** Against corrected stacked plan 04 `4d621e13838a0f5d5d562be49d3b3caebe77c39c` (51,713 LOC), the final candidate measures **51,740 LOC**, exactly at the approved permanent ceiling (redevelopment `ff1edbda` 51,739, net **+1**). Gross source changes against plan 04: **193 additions, 166 removals, net +27**. By responsibility: native agent integration **−11** (gross +79/−90) — `dsh/plugin/session.js` removes duplicated terminal ownership, records the settled commit, acquires the real index lock before validation, stages only paths requiring worktree normalization while retaining the complete admitted change set, refuses residual unstaged or untracked normalization before publication, publishes with write-tree/commit-tree/conditional update-ref, freezes terminal launch facts and reports actual versus confirmed HEAD; `dsh/plugin/tools.js` consolidates the repeated default candidate tool root — and tests **+38** (gross +114/−76) — the existing integration flow and helper setup are consolidated while restoring stale/wrong-workspace/goal-event admission controls and adding explicit checkpoint parent, staged deletion and rename, staged-then-reverted unchanged work, locked reference and foreign index-lock preservation, active-terminal refusal, failed-commit index/blob/untracked preservation, terminal failure goal-freeze/disarm, expiry non-overwrite, mandatory owner/goal-change/settlement launch-record failure controls and focused normalized-state decision coverage. The final staging correction passes only entries that still need working-tree normalization to `git add -A`, excludes already fully staged deletions and renames, skips `git add` when no paths remain, and verifies the resulting clean commit ancestry and subsequent admission in the changed-round control. No capability, validator or approved budget changed. Browser-driven continuation remains outstanding under [plan 05](assessment/implementation/05-native-continuation.md); normal autonomous sessions will demonstrate it and collect [operational acceptance evidence](assessment/implementation/07-autonomous-migration.md#operational-acceptance-evidence). No dedicated paid autonomous run is required solely for Phase 4 or Phase 5; operational acceptance is an external evaluation of normal autonomous work, not a separate campaign or an objective assigned to the migrating agent, and simulated controls do not establish the native transition.

**Retrieval-first static research reconciliation (2026-12-16).** Against corrected stacked head `a0753f1ac0f409650a65f67406de24b459be16bc` (51,740 LOC), the final candidate measures **51,737 LOC**, **3 LOC** below the approved permanent ceiling; corrected intermediate heads measure 51,713 (#367) and 51,740 (#368). Against the verified Phase 5 stack head `fceb25952152e929d99813835b17065870d7b113` (51,740 LOC), the final combined stack also measures 51,737 LOC, net **−3** (gross 1,084 additions, 1,087 removals). Gross source changes against the current #368 base: **1,054 additions, 1,057 removals, net −3**. By responsibility: research **−170** (gross +466/−636) — `tools/research.py` replaces routine Ghidra static query execution with read-only SQLite/FTS5 retrieval and verified corpus binding while retaining bounded emulation, the superseded `tools/ghidra/QueryProgram.java` is deleted, `tools/ghidra/EmulateFunction.java` absorbs exact function-body lookup, and `tools/function_differential.py` calls the retained body check; tests **+138** (gross +540/−402) — the portable retrieval fixture, checkpoint identity preservation and admission controls, and native registration/routing controls; native agent integration **+18** (gross +34/−16) — `dsh/plugin/tools.js` exposes the six retrieval operations and passes `EU4_RESEARCH_CORPUS` through the confined tool environment, `dsh/run.py` validates and binds the resolved external corpus path, and `dsh/plugin/session.js` revalidates candidate identity, disarms failed claimants and uses normalized change-set verification; shared evidence plumbing **+11** (gross +14/−3) — `tools/evidence.py` owns the canonical corpus resolver and includes the resolved corpus, compared by resolved path and existing filesystem identity, in output admission. The final review corrective pass ensures checkpoint staging excludes already fully staged deletions and renames while retaining the complete admitted change set, extends the changed-round control with staged deletion and rename cases, compares existing ancestors by filesystem identity across all protected evidence trees, includes complete CLI diagnostic/source metadata in one canonical 256 KiB response-finalization path and serializes that payload once for stdout and retained output, and classifies ambiguous FTS quoted-column parser errors with SQLite `EXPLAIN` while keeping genuine database failures unavailable. Earlier corrections provided identity revalidation, claimant disarming, canonical corpus resolution and output protection, symlinked corpus-file refusal, Unicode-equivalent artifact alias normalization, bounded symbol inputs and error/success responses, explicit empty-page classification, and normalized checkpoint change-set verification. Continuing emulation and differential capabilities are preserved; the four superseded model-facing static operations (`address`, `xrefs`, `pcode`, `disassemble`) were deliberately retired with the query implementation. The corpus remains external to Git; its verified layout, identity, coverage and one-time adoption are recorded in [evidence](evidence.md#static-reverse-engineering-corpus). No validator or approved budget was changed.

**PR #372 review correction reconciliation (2026-12-18).** Against the reviewed head `fdc85426` (54,448 LOC; +151/−151 by file-line delta against `a4e9a59c`), the final corrected committed blobs (`d4fafcd3`) measure **54,390 LOC**, **58 LOC below** the approved 54,448 permanent ceiling (gross changed source lines **+2,327/−2,385**, net **−58**). Against the previous reviewed head `a09a3cee` (54,948 LOC), the reduction is **−558** (gross source changes **+1,724/−2,282**). Against the last pre-merge review correction `fb172f8f` (54,352 LOC), the four targeted corrections add **38** lines. Against `a4e9a59c` the census delta is **−58**; against `e251536e` it is **51,490 → 54,390**, net **+2,900**. The intermediate second-review checkpoint `8caa744c` measured 54,948 and is superseded by this reconciliation.

| Responsibility | Reviewed `fdc85426` | Final `d4fafcd3` | Line-count +/− | Net |
| --- | ---: | ---: | ---: | ---: |
| Tests | 15,565 | 15,345 | +165/−385 | −220 |
| Agent | 1,433 | 1,545 | +112/−0 | +112 |
| Acquisition | 6,746 | 6,780 | +34/−0 | +34 |
| Research | 3,647 | 3,667 | +35/−15 | +20 |
| Shared | 3,420 | 3,430 | +21/−11 | +10 |
| Qualification | 6,579 | 6,580 | +1/−0 | +1 |
| Shader | 1,290 | 1,275 | +0/−15 | −15 |
| Workload, engine, gl, metal, live, build | 15,768 | 15,768 | 0/0 | 0 |
| **Total** | **54,448** | **54,390** | **+368/−426** | **−58** |

The final correction separates emulator-response failures from correctable request errors (retaining valid unsupported/incomplete/execution-limit outcomes), makes malformed function-host output and protocol refusals `HostUnavailable` while preserving non-zero candidate exits as scientific execution errors, reserves qualification exit 2 for the validator's unknown-case selector refusal, returns incomplete comparisons through the scientific result path, validates recognized result vocabularies, restores the capture-specific negative-origin and restoration-cancellation assertions, propagates nested Ghidra timeouts through function comparison, narrows path admission so unexpected filesystem failures are operational while invalid/nonexistent agent paths stay correctable, and restores the identical-image comparison fast path. It also consolidates duplicated request/operational error representation, classification and settlement helpers, capture/trace result construction, result contracts, test scaffolds and fixtures, and repeated parameterized test cases across the maintained test suites, without deleting distinct scientific or lifecycle assertions. No offline fallback, new orchestration layer, validator revision or protected-boundary change was introduced.

**Budget status.** The settled census is **54,390 LOC**, **58 LOC below** the permanent ceiling; temporary overlap is **0**. Full Python developer and workspace-write Seatbelt suites passed (221 tests each; 4 and 15 skips respectively), the Node plugin suite passed 25 tests, and fresh independent qualification of `d4fafcd3` with approved validator `951c4e45` passed all 14 mandatory cases (`independent: true`, `focused: false`); receipt `$EU4_EVIDENCE_ROOT/qualification/review4-d4fa/qualification.json`, SHA-256 `ba618c73cbad634b2e41e046e46b902e51102933363b05e0fffd27c6b3671548`. No merge or promotion is claimed here; merge remains an operator decision.

The historical entries below preserve earlier approvals, exceptions, measurements and receipts as statements at their recorded revisions. They are not current capacity or standing authorization.

## A4.2 `_GfxSetVertexBuffers` census

Final candidate against the integrated baseline
`cc6e240c2a0bcc567dda3be07910b45dafce45f9`, reproduced with the
[census script](#reproducing-the-census). The baseline column reproduces the
recorded **50,583**.

| Responsibility | Baseline `cc6e240c` | Final candidate | Net |
| --- | ---: | ---: | ---: |
| Shared engine semantics and ABI (engine) | 1,662 | 1,785 | +123 |
| G/M live adapters and patch integration (live) | 3,696 | 3,852 | +156 |
| Acquisition adapters (capture association reuse) | 6,448 | 6,464 | +16 |
| Shared enabling primitives (event predicate) | 2,720 | 2,724 | +4 |
| Static research (trace admission/configuration) | 3,254 | 3,379 | +125 |
| Independent qualification (scoped comparator) | 6,363 | 6,591 | +228 |
| Tests | 13,675 | 13,922 | +247 |
| Native agent integration (DSH parameter) | 1,185 | 1,190 | +5 |
| Build and configuration | 236 | 239 | +3 |
| Other responsibilities | 11,344 | 11,344 | 0 |
| **Total** | **50,583** | **51,490** | **+907** |

Added / removed: **+1011 / −104** raw lines. The removals are the superseded
Metal guard row, the previous continuation-guard invocation, the moved
readable-range implementation and the unexercised GL attribute-disable walk.
The additions are the semantic module, the narrowed live adapters, the explicit
GL site selection, the stable Metal setter identity, the trusted trace
admission/association/checkpoint reuse, the scoped comparator, the trusted-path
regression controls, the DSH prepared-association parameter and the shared
committed-clear event interpretation.

**Budget status and process deviation.** The approved cumulative envelope for
the differential extension was **~687–722**. The corrective pass (historical
request compatibility, selected-domain enforcement, input preservation,
corrected-clear admission, DSH wiring and controls) was implemented before the
required budget increase was approved; that sequencing is recorded as a
deviation from `AGENTS.md`. The final measured growth is **+907**, which is
**+185** above the approved ceiling. The consolidation pass reduced the census
from 51,494 to 51,490 without weakening controls. Explicit operator acceptance
of the final +907 budget is required before merge.

### Historical Phase B boundary

The Phase B frontier measured **31,248** against the 30,896-line foundation.
Phase B added **352** lines (reverse engineering +165, agent integration +91,
tests +96) within its 400–700 allocation. The Q01–Q08 closure measured 31,001.
Acceptance preparation added 32, and process simplification removed 137
(shared −78, tests −45, research −14). The Phase B boundary was 148 lines
above the proposed 31,100 foundation ceiling, while the foundation was 204
lines below it.

## Historical localized closure census

This table records the earlier 24,174-line localized closure within the 24,175-line exception approved on 2026-12-04.

| Responsibility | Baseline `296f7be6` | Localized closure | Net | Corrective-pass change |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 | 0 |
| Canonical workload contract | 2,765 | 2,795 | +30 | +15 |
| OpenGL backend | 1,453 | 1,455 | +2 | 0 |
| Metal backend | 3,141 | 3,121 | −20 | −68 |
| Acquisition, adapters and replay | 3,924 | 3,982 | +58 | +12 |
| Independent qualification | 2,923 | 2,898 | −25 | +17 |
| Static reverse engineering | 810 | 810 | 0 | 0 |
| Shader translation | 932 | 921 | −11 | 0 |
| Native agent integration | 793 | 793 | 0 | 0 |
| Shared enabling primitives | 835 | 884 | +49 | +20 |
| Build and configuration | 163 | 163 | 0 | 0 |
| Tests | 5,912 | 6,204 | +292 | +168 |
| **Total** | **23,801** | **24,174** | **+373** | **+164** |

The localized closure reduced the Metal backend by 68 lines. Tests grew because
the requested defect controls added coverage: the partial-content initialization
regression, untouched-output readback, mixed comparison modes, missing historical
collections, negative mip levels, invalid mip limits, readback association and
sticky failure, and the canonical view contract. The localized pass changed
24,010 to 24,174 (+164): Metal −68, acquisition +12, qualification +17, shared
primitives +20, canonical workload +15 and tests +168. The shared ordered
constructors and helper merges offset part of the test growth but not all of it;
the final review-mandated sticky/association/assertion controls account for the
remaining increase.

## Workbench expansion census

This development pass implements the approved work packages for native tools,
evidence inspection, shader translation and the complete-frame capability work.
The census traces the historical expansion from `dac6b496` through the foundation and Phase B boundaries.

| Responsibility | Baseline `dac6b496` | Reviewed `e8b48c44` | Corrected | Net vs baseline | Corrected change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Engine reconstruction (typed semantics, candidate experiment adapters) | 150 | 426 | 661 | +511 | +235 |
| Canonical workload contract (canonical inspection, frame boundaries) | 2,795 | 3,110 | 3,135 | +340 | +25 |
| OpenGL backend | 1,453 | 1,455 | 1,455 | +2 | 0 |
| Metal backend (association invariant, observation scheduling, state) | 3,121 | 3,414 | 3,439 | +318 | +25 |
| Acquisition, adapters and replay | 3,982 | 4,050 | 4,055 | +73 | +5 |
| Independent qualification (trusted observation adapter boundary) | 2,898 | 2,930 | 2,825 | −73 | −105 |
| Reverse engineering (emulation, native trace, differential) | 810 | 2,307 | 2,539 | +1,729 | +232 |
| Shader translation (array-alias admission, semantics) | 921 | 1,299 | 1,303 | +382 | +4 |
| Native agent integration (tools, bounded emulation result) | 793 | 908 | 911 | +118 | +3 |
| Shared enabling primitives (discovery, comparison, process, window probe) | 884 | 1,218 | 1,540 | +656 | +322 |
| Build and configuration | 163 | 168 | 168 | +5 | 0 |
| Tests | 6,204 | 7,812 | 8,205 | +2,001 | +393 |
| **Total** | **24,174** | **29,097** | **30,236** | **+6,062** | **+1,139** |

Localized closure P01–P12 (`e2ee261f` → this boundary):

| Responsibility | Before | After | Change |
| --- | ---: | ---: | ---: |
| Engine reconstruction (protocol/accounting) | 661 | 730 | +69 |
| Metal backend (encodability residual) | 3,439 | 3,446 | +7 |
| Independent qualification | 2,825 | 2,827 | +2 |
| Reverse engineering (whole-function invocation, trace) | 2,539 | 2,555 | +16 |
| Shared enabling primitives (lifecycle, trace, comparison, emulation) | 1,540 | 1,639 | +99 |
| Tests (mandated controls) | 8,205 | 8,467 | +262 |
| **Total** | **30,236** | **30,691** | **+455** |
| **Architectural target** | | **29,500** | **over by 1,191** |

Foundation closure Q01–Q08 (`4ea0404c` → this boundary):

| Responsibility | Before | After | Change |
| --- | ---: | ---: | ---: |
| Engine reconstruction (scope metadata) | 730 | 732 | +2 |
| Reverse engineering (differential, trace) | 2,555 | 2,594 | +39 |
| Shared enabling primitives (process identity, compare, evidence) | 1,639 | 1,756 | +117 |
| Tests (scope, lifecycle, provenance controls) | 8,467 | 8,619 | +152 |
| **Total** | **30,691** | **31,001** | **+310** |
| **Foundation acceptance** | **31,001** | **31,033** | **+32** |
| **Phase A simplification** | **31,033** | **30,896** | **−137** |
| **Phase B authentic reference** | **30,896** | **31,248** | **+352** |
| **Proposed foundation ceiling** | | **31,100** | **within by 204** |

The functional allocation above is regenerated by the census script below; the
new emulation and trace files are classified under reverse engineering. The
largest net growth is tests (+1,152), reverse engineering (+843), shader
translation (+378), workload inspection (+322) and the Metal backend (+293).
The corrective pass added the constrained frame transition, the captured-array
access proof, the attribute-default correction, the sampler-overload fix,
structured emulator exit results and the explicit multi-region emulation memory
contract with undeclared-access classification and the `_GfxSetConstantBuffer`
emulated-original observation, the original-versus-candidate function
differential entry point and the corrected native trace with one shared
original-process launch/cleanup owner, loaded-library identity and an observed
window-placement probe and the unified read-only evidence input admission for
inspection, comparison, replay and translation. It also withdrew the superseded
complete-frame execution claim: the corrected admission refuses seven draws.
The inspection pass rejects malformed records and contradictory target owners,
returns the canonical constant-attribute/cube-face fields, follows consumers of
the selected operation's output rather than its inputs, and shares one workload
summary derived from one parsed payload with the evidence inventory. Evidence
discovery is now a bounded, pageable listing of declared metadata with explicit
missing collections; it no longer scans or sorts the complete research subtree
or recognises historical diagnostic filenames. Observation manifests now carry
the workload identity, and the comparator classifies matched, declared-only,
undeclared and mismatched correspondence; pixel diagnostics take an exactness
fast path and collect at most eight selected pixels without allocating
coordinates for every mismatch. The function-specific typed execution adapters now live in the
candidate-admitted engine scope; the trusted host is a generic entry point and
the qualification source closure names the adapter explicitly. The inspection
returns canonical program, target, texture and resource records instead of
maintaining a second field projection; the removed projections account for the
49-line reduction. Inspection lists are now pageable through limit/offset and
continuation for workload operations, resources and programs. The test census
includes the new native-tool, inspection, discovery, diagnostic,
sampler-parameter, explicit-LOD, stage-scope, cube, derivative,
authentic-inventory, attribute conversion, persistent multi-frame and frame
transition controls.

No scientific control was removed and no source was artificially compressed.

## Historical foundation budget proposal and workbench allocation

The N01–Q08 corrective and foundation passes and the Phase A process
simplification were committed at this boundary. The 30,896-line foundation
was 204 lines below the proposed **31,100** ceiling. The following proposals
and allocations are preserved as historical planning records.

The review recorded three decisions:

1. **Budget.** Approve the proposed 31,100 exceptional foundation ceiling before
   acceptance. The remaining workbench target is 34,000 with an exceptional
   maximum of 35,000, subject to operator approval; the current estimate below
   is explicitly included and is not covered by a prior approval.
2. **Reference corpus.** Additional agent-wide read isolation is not a completion
   requirement (operator-accepted limitation). The corpus is a regression and
   independent-execution reference, not a blinded holdout; the validator
   boundary, protected-evidence write restrictions, trusted worker confinement
   and path-admission rules remain.
3. **Validation.** The boundary remains a trusted self-test, not independent
   qualification. No merge, independent qualification or autonomous migration
   session is authorized by this document.

### Workbench allocation proposed at the foundation boundary

| Package | Scope | Estimated maintained LOC |
| --- | --- | ---: |
| Shared incremental execution (C) | Resource creation, mutation, observation, destruction and generation-safe recreation on the shared backend path | 600–900 |
| Authentic function experimentation (B) | Authentic original-side reference admission, selection generalization, comparison reuse and thin native `eu4_trace`/`eu4_function_compare` tools | 400–700 |
| Authentic rendering acquisition (D) | Bounded interval, frame, consecutive pair and startup through the existing interposer, observer and serializer, including the missing uniform-interface evidence | 900–1,400 |
| Thin live `_Gfx*` integration (E) | Existing reconstructed semantics through the shared backend primitives | 400–700 |
| Three-way differential (F) | Original/GL/Metal through one observation-comparison mechanism | 300–500 |
| Final qualification and consolidation | Regression, architecture consolidation, independently approved qualification | 400–700 |
| **Total remaining** | | **3,000–4,900** |

The revised whole-workbench range implied by the current boundary (30,896) and
the remaining allocation is approximately **33,896–35,796** maintained lines.
The preferred target 34,000 is within this range; the upper bound exceeds the
proposed exceptional 35,000 by 796 and is not automatically authorized. It is
submitted for operator review; it is not approved by this document.

### Phase A process simplification (committed)

The process-generation identity machinery (`libproc` executable query, formatted
start-time observation, PID/start reconciliation and repeated pre-signal
identity checks) was removed. The owner now terminates only through the actual
launch path: a completed debugger is the termination owner and is not signalled
again; an interrupted or timed-out launch receives bounded emergency PID cleanup
from the positive acquired receipt. The associated lifecycle tests were
consolidated and reduced. Measured effect: **−137** maintained lines (shared
−78, tests −45, research −14); total 31,033 → **30,896**.

### Reproducing the census

The census script below is the working-tree census: it enumerates tracked paths
with `git ls-files -z` and reads their current contents. Include new untracked
source separately and subtract deletions without reading missing paths. To
reproduce a reviewed or baseline revision, enumerate that revision with
`git ls-tree -r --name-only -z <revision>` and read every selected blob from the
same revision with `git show <revision>:<path>`; do not combine current-index
paths with historical contents. Check the extension and responsibility filters
for omissions and overlapping classifications; the script's single-assignment
check catches overlapping responsibility classifications but not an omitted
extension. If filters are corrected, reproduce baseline and candidate
consistently, explain the difference and retain the approved limits. Every
maintained source file is assigned to exactly one responsibility
(`tools/function_differential.py` is reverse engineering;
`renderer/__init__.py` is engine; `tools/window_probe.mm` is shared).
Documentation, immutable evidence and declarative fixture payloads are outside
the census.

```python
import re
import subprocess
from pathlib import Path

source = re.compile(
    r"(^|/)(CMakeLists\.txt|package\.json)$|"
    r"\.(c|cpp|h|hpp|m|mm|metal|vert|frag|glsl|msl|java|py|js|sh|S|def|cmake|yml|yaml)$"
)
groups = {
    "engine": lambda p: p.startswith("renderer/engine/")
        or p == "renderer/__init__.py",
    "workload": lambda p: p in ("renderer/workload.h", "renderer/workload.mm",
                                "renderer/workload_io.h", "renderer/workload_write.h",
                                "tools/workload_view.py"),
    "gl": lambda p: p.startswith("renderer/gl/"),
    "metal": lambda p: p.startswith("renderer/metal/"),
    "acquisition": lambda p: p.startswith("renderer/adapter")
        or p.startswith("tools/capture") or p == "tools/candidate.py"
        or p in ("tools/replay.py", "tools/scenario.py", "tools/shadow_loop.py",
                 "tools/scenario_check.py", "tools/assignment.py"),
    "qualification": lambda p: p.startswith("validation/"),
    "research": lambda p: p.startswith("tools/research.py")
        or p.startswith("tools/ghidra/") or p in ("tools/emulate.py",
                                                   "tools/trace.py",
                                                   "tools/function_differential.py")
        or p.startswith("tools/trace/"),
    "shader": lambda p: p == "tools/shader_translate.py",
    "agent": lambda p: p in ("dsh/run.py", "dsh/__init__.py",
                             "dsh/plugin/index.js", "dsh/plugin/session.js",
                             "dsh/plugin/tools.js", "dsh/plugin/progress.js",
                             "dsh/inner.py", "dsh/plugin/inner.js"),
    "shared": lambda p: p in ("tools/compare.py", "tools/evidence.py",
                              "tools/process.py", "tools/original_process.py",
                              "tools/live_session.py", "tools/process_identity.h",
                              "tools/window_probe.mm",
                              "renderer/draw_semantics.h", "renderer/sha256.h"),
    "build": lambda p: p in ("CMakeLists.txt", "dsh/provision.sh",
                             "dsh/plugin/package.json",
                             "dsh/profile/cordis.patch.yml",
                             "dsh/profile/inner.patch.yml"),
    "tests": lambda p: p.startswith("tests/") or p.startswith("dsh/plugin/tests/"),
    "live": lambda p: p.startswith("renderer/live/"),
}
counts = {}
for path in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if not path or path.startswith("docs/") or not source.search(path):
        continue
    matches = [name for name, match in groups.items() if match(path)]
    if len(matches) != 1:
        raise SystemExit(
            f"census assignment error: {path} matches {matches or 'no component'}")
    count = len(Path(path).read_bytes().splitlines())
    counts[matches[0]] = counts.get(matches[0], 0) + count
print(counts, sum(counts.values()))
```

## Historical Phase C incremental execution closure

Measured with the grouped census above at the frozen source closure
`59db65bd0acb1c33b8b511fe5e75876352b28ba5`. The Phase A boundary is
`685b6131` (30,896); the Phase B/C stack produces the D revision
`f0538298a832c940044514e31b7e373016dc82b4`; the localized correction produces
`59db65bd`.

| Responsibility | Phase A boundary `685b6131` | D revision `f0538298` | Corrected `59db65bd` | Combined B/C growth | Correction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Canonical workload contract | 3,135 | 3,628 | 3,632 | +497 | +4 |
| OpenGL backend | 1,455 | 1,906 | 1,914 | +459 | +8 |
| Metal backend | 3,446 | 4,040 | 4,070 | +624 | +30 |
| Engine reconstruction | 732 | 775 | 775 | +43 | 0 |
| Acquisition, adapters and replay | 4,055 | 4,055 | 4,055 | 0 | 0 |
| Independent qualification | 2,828 | 2,828 | 2,828 | 0 | 0 |
| Static reverse engineering | 2,584 | 2,874 | 2,874 | +290 | 0 |
| Shader translation | 1,303 | 1,303 | 1,303 | 0 | 0 |
| Native agent integration | 911 | 1,006 | 1,006 | +95 | 0 |
| Shared enabling primitives | 1,667 | 1,667 | 1,667 | 0 | 0 |
| Build and configuration | 168 | 168 | 168 | 0 | 0 |
| Tests | 8,612 | 10,022 | 10,157 | +1,545 | +135 |
| **Total** | **30,896** | **34,272** | **34,449** | **+3,553** | **+177** |

The +3,553 growth since the Phase A boundary covers **both** Phase B and Phase
C (`685b6131` → `59db65bd`); it is not a Phase C-only figure. Phase B alone
(through `73c65d88`) is +364 (31,260); Phase C (through `59db65bd`) is +3,189;
the localized correction is +177 over the D revision. The Phase C allocation
was 600–900 lines, so the Phase C growth exceeds it by 2,289–2,589 lines.

The complete corrected revision delta over the same seven maintained source
files is +1,290 / −1,143 raw lines (net +147) from the previous reviewed head,
not the narrower +1,067 / −1,097 (net −30) reported for the D revision. The
reconciliation excludes stacked-PR #337 changes and documentation, so the two
figures measure the same PR #338 source boundary. The difference is the
correction pass itself: +342 / −165 (net +177), which adds the mandated
negative controls and their actual incremental entry points while removing the
superseded fill shaders, the ignored observation parameter, the no-op ordered
finish, the duplicate GL readback wrappers and the repeated Metal
completion/readback mechanics. Relative to the D revision the net is a small
increase, not a reduction; no unrelated infrastructure was reopened to meet a
line count.

Deviation from the proposed ceilings:

- Preferred completed-workbench target **34,000**: over by **449**.
- Previously proposed Phase C pause ceiling **33,000**: over by **1,449**.
- Architectural target **29,500**: over by **4,949**.
- The earlier 35,000 exceptional-workbench proposal does not authorize this
  boundary and is not treated as an accepted ceiling.

The 34,449 boundary was accepted by the operator as the final budget exception
on 2026-12-05. It exceeds the preferred 34,000 target by 449 and the proposed
33,000 Phase C pause ceiling by 1,449. The excess was not removed by deleting
scientific controls or reopening unrelated code.


## PR #339 current source census

Reproduced from the committed trees for redevelopment base `bfd6ff49`,
second review `a130bfc3` and frozen implementation
`5264351d71abcbc1e1d686fb2b4e21701540a43b`. This documentation update leaves
the frozen source closure and counts intact. The census uses the responsibility
assignments above consistently across all three revisions.

| Responsibility | Redevelopment `bfd6ff49` | Historical `a130bfc3` | Frozen `5264351d` | Net vs redevelopment |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 775 | 616 | 616 | −159 |
| Canonical workload contract | 3,632 | 3,664 | 3,670 | +38 |
| OpenGL backend | 1,914 | 1,914 | 1,914 | 0 |
| Metal backend | 4,070 | 4,070 | 4,070 | 0 |
| Acquisition, adapters and replay | 4,055 | 4,075 | 4,075 | +20 |
| Independent qualification | 2,828 | 2,897 | 2,906 | +78 |
| Reverse engineering | 2,874 | 2,613 | 2,611 | −263 |
| Shader translation | 1,303 | 1,303 | 1,303 | 0 |
| Native agent integration | 1,006 | 1,006 | 1,006 | 0 |
| Shared enabling primitives | 1,667 | 1,671 | 1,671 | +4 |
| Build and configuration | 168 | 168 | 168 | 0 |
| **Implementation and enabling subtotal** | **24,292** | **23,997** | **24,010** | **−282** |
| Tests | 10,157 | 10,085 | 10,118 | −39 |
| **Total** | **34,449** | **34,082** | **34,128** | **−321** |

R18–R22 closed with a net **+46** lines over `a130bfc3`. Qualification
added 9, the workload contract added 6, reverse engineering removed 2, and
tests added 33. The branch saved **321** lines against the original
**1,900–3,300** consolidation target, a shortfall of **1,579** lines against
its lower bound. The frozen implementation has **321** lines of headroom under
the accepted 34,449 exception. [Review closure and qualification](status-history.md#post-integration-consolidation-branch-2026-12-05)


## Continuous acquisition draft census

The `redevelopment` base `e1970860` reproduces 34,128 LOC and the operator
approved a cumulative cap of 35,453 LOC. The reviewed head `5f731a09`
had 35,450 LOC. The corrected implementation `86945cd` has 35,452
maintained LOC, two lines above the reviewed head and one below the ceiling.

| Responsibility | Added since base | Removed since base | Net since base | Net corrective |
| --- | ---: | ---: | ---: | ---: |
| Native acquisition and interception | 748 | 262 | +486 | −59 |
| Shared GL observation and serialization | 554 | 159 | +395 | +31 |
| Python evidence and original-process integration | 520 | 198 | +322 | +21 |
| Qualification caller and build | 2 | 2 | 0 | 0 |
| Tests | 149 | 28 | +121 | +9 |
| **Total** | **1,973** | **649** | **+1,324** | **+2** |

The corrective diff adds 433 and removes 431 physical maintained lines.
Selector and finalization consolidation funds most of the strengthened
admission, lifecycle and evidence correspondence. Native drawable acceptance
and some maintained provenance controls remain open.

The second corrective pass adds 27 maintained lines and removes 28,
reducing the draft to **35,451 LOC**, two below the approved ceiling. Native
interception adds 7 and removes 6. Python evidence admission adds 20 and
removes 22.

### Authorized acquisition and maintained controls

Temporary operator approval covers this corrective growth. The current
source closure has **35,731 maintained LOC**, up **280** from the second
corrective pass and **1,603** over the integrated base. It uses 278 lines
above the former 35,453 ceiling.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Native interception and capture boundaries | 37 | 7 | +30 |
| Shared GL observation and serialization | 24 | 13 | +11 |
| Python evidence and original-process integration | 72 | 13 | +59 |
| Build linkage | 1 | 1 | 0 |
| Maintained tests and native fixture | 190 | 10 | +180 |
| **Total** | **324** | **44** | **+280** |

The dominant growth is the maintained native presentation and refusal
controls. The draft remains subject to source-budget review before merge.

### Scoped closure

The localized admission and regression corrections have **35,793 maintained
LOC**, up **62** from the reviewed 35,731 and **1,665** over the integrated
base. Capture admission adds 51 and removes 27 lines, and the existing
maintained controls add 43 and remove 5. The count excludes documentation
and one-time research probes. Follow-up implementation estimates are
proposals. Permanent budget reconciliation remains subject to operator review.


The operator approved **35,950 LOC** for acquisition closure, including DSH
and the final attribution controls. Candidate `4140fb15` reaches that ceiling.
It adds **197** and removes **40** lines since the reviewed 35,793 census,
for **157 net**. Capture admission and worker ownership add 124 and remove
31. DSH routing and configuration add 28 and remove one. Tests add 45 and
remove eight. The DSH change accounts for 130 net lines, above the 65–110
estimate. The implementation includes verified display reuse, lease and
settings cleanup, trusted artifact creation, deadline and digest admission,
and the tool routing control. Renderer follow-ups are outside this exception.

The operator approved **36,030 LOC** for operational closure. Candidate
`0a2e58ff` reaches that ceiling, **80 net LOC** over `4140fb15` and **1,902**
over the integrated base. The display activation path was replaced with
reuse-only checks and the existing settings helpers. The operational edits
add five net lines and the maintained lifecycle control adds 75.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Capture worker | 32 | 29 | +3 |
| Original-process owner | 15 | 13 | +2 |
| Native window probe | 1 | 1 | 0 |
| Maintained operational controls | 75 | 0 | +75 |
| **Total** | **123** | **43** | **+80** |

## Stage E.1 approved census and budget exception

Measured on `feat/stage-e1` against redevelopment base `f473d4ed` (`36,030`
maintained LOC) through reviewed intermediate heads (`8d513918`: `38,189`,
`+2,159`; `a94d6d98`: `38,047`, `+2,017`; `ea769fcf`: `38,105`, `+2,075`)
to the qualified implementation and approved validator revision **`0032129b`**
(`0032129b06c2414661ab9f1dbdb38989f95559b3`: **`38,109` maintained LOC**,
**`+2,079` net LOC**). Relative to the first reviewed PR #346 submission
(`8d513918`), separate domain accounting shows:

- **Scientific production (`engine`):** reduced by `72` lines (`473 -> 401`)
  by tightening `gfx_draw.{hpp,cpp}` while deriving `UNIFORM1[0]` internally
  and validating commit snapshots before clearing dirty flags (`0` lines
  changed in `renderer/` during subsequent review passes).
- **Enabling infrastructure (`acquisition`, `qualification`, `build`):**
  reduced by `212` net lines (`1,613 -> 1,401`): consolidating queue/submit
  helpers (`adapter{.h,_io.h,_metal.mm}` `+303` vs base), simplifying the
  translation-only input in `validation/qualify.py` (`+323` vs base, `−55` vs
  `8d513918`), and unifying lifecycle fixture setup (`−207` vs `8d513918` in
  `validation/{host.mm,lifecycle_fixture.h}`, net `+772` after S01/S03/S04/S06
  coherent checks and byte-exact snapshot helpers).
- **Tests (`tests/`):** increased by `204` lines (`73 -> 277`) across
  `tests/{direct_workload.mm,test_qualification.py,test_rendering.py}` to
  cover all E.1 negative, admission-order, capacity, malformed-commit,
  explicit refusal-backing, and provenance regression controls.

| Responsibility | Files | vs `f473d4ed` | vs `8d513918` | vs `ea769fcf` | Classification |
| --- | --- | ---: | ---: | ---: | --- |
| Engine draw seam | `renderer/engine/gfx_draw.{hpp,cpp}` | +401 | −72 | 0 | Scientific (`engine`) |
| Incremental Metal replay & queue/submit helpers | `renderer/adapter{.h,_io.h,_metal.mm}` | +303 | +50 | 0 | Enabling (`acquisition`) |
| Trusted host & typed fixture consolidation | `validation/{host.mm,lifecycle_fixture.h}` | +772 | −207 | 0 | Enabling (`qualification`) |
| Synthetic provenance, minimal translation input & 4 cases | `validation/qualify.py` | +323 | −55 | −1 | Enabling (`qualification`) |
| Build target wiring | `CMakeLists.txt` | +3 | 0 | 0 | Enabling (`build`) |
| Unit & qualification regression controls | `tests/{direct_workload.mm,test_qualification.py,test_rendering.py}` | +277 | +204 | +5 | Tests (`tests`) |
| **Maintained total (`0032129b`)** | **12 files** | **+2,079** | **−80** | **+4** | **38,109 LOC** |

- **Candidate deployment/qualification closure (`compile_metal`):** `+401` LOC
  (`renderer/engine/gfx_draw.{hpp,cpp}` only; `metal/backend.mm` and
  `gfx_set_constant_buffer.{hpp,cpp}` are unchanged).
- **Approved budget exception (`AGENTS.md` §8):** The initial `+410–575`
  plan estimate is preserved as historical planning record and superseded for
  Stage E.1 execution by operator approval (`+2,079` net LOC, `38,109`
  maintained total at qualified revision `0032129b`; independent receipt
  `$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`,
  SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`).
  This stage-specific exception does not relax `AGENTS.md` §8 for subsequent
  stages.


## Stage E.2a census

Measured against accepted E.1 merge `6a8b0784` (38,109 maintained LOC).
Corrected implementation `b7d1ade` adds **610 net LOC**, for **38,719**
maintained LOC under the operator-approved +650 exception. Attachment
allocation and clear encoding share the existing backend. The corrective
pass extends the existing native cases and reuses command-buffer eligibility
across preparation, execution and readback.

| Responsibility | Added vs E.1 | Removed vs E.1 | Net vs E.1 | Added in correction | Removed in correction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Shared workload admission | 45 | 23 | +22 | 0 | 0 |
| Metal backend and ABI | 503 | 227 | +276 | 33 | 32 |
| OpenGL admission compatibility | 4 | 1 | +3 | 0 | 0 |
| Trusted qualification host, fixture and case | 314 | 10 | +304 | 93 | 24 |
| Rendering tests | 8 | 3 | +5 | 6 | 2 |
| **Total** | **874** | **264** | **+610** | **132** | **58** |

The corrective pass adds 74 net lines over `1f78e479`. The amount includes
one net production line and 73 net lines of scientific controls and their
trusted declarations. The E.2a Metal build includes 254 net candidate
implementation lines and 44 net lines in the reviewed Metal header and trusted
workload admission. The scratch diagnostics are outside the maintained tree.

## Stage E.3a census

Measured against the E.2a merge `e2e6b1d5` (`38,719` non-doc source lines under
the repository code/test/build filter). Following PR #348 post-live
consolidation and follow-up hardening (`R1`–`R16`, `S22`–`S35`: `114`-row
guarded shim, single direct `GfxInitMetalState` without callback vtable or
`GfxInitEnv`, three-state master ownership `None`/`Failed`/`Active` with safe
pointer checks on shutdown/reset/retry, zeroed `+0xac..+0xc3` deferred viewport
and positive window-dimension enforcement, mutex-synchronized `LiveRuntime`
state, `MasterState`/`LiveStatus`/`StopKind` enums, `#ifdef EU4_LIVE_TESTING`
stop-hook gating, shared `renderer/metal/internal.h` + `eu4_metal_submit_command`,
`support.FakeGame` test mock, and explicit `--live-capture-mode` launcher
propagation), the branch adds **3,875 net LOC** (`42,594` maintained non-doc
lines; `+147` net relative to `6efe060a` `+3,728`). This exceeds the prior
`+2,195–2,785` working consolidation range, so operator budget review under
`AGENTS.md` §8 remains required.

| Responsibility | Files | Added vs `e2e6b1d5` | Removed vs `e2e6b1d5` | Net vs `e2e6b1d5` | vs `6efe060a` | Class |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Build | `CMakeLists.txt` (`EU4_LIVE_SOURCES`, `EU4_LIVE_TESTING`) | 27 | 0 | +27 | 0 | Enabling |
| Engine | `renderer/engine/gfx_init_metal.{hpp,cpp}` | 398 | 0 | +398 | −21 | Scientific |
| Live | `renderer/live/{eu4_metal_live,live_patch,metal_live_adapter}.{h,cpp,mm}` | 1,613 | 0 | +1,613 | +135 | Scientific |
| Metal backend | `renderer/metal/{backend.mm,internal.h}`, `renderer/adapter_metal.mm` | 136 | 31 | +105 | +53 | Scientific/Enabling |
| Acquisition | `tools/capture.py`, `tools/capture/gl_interpose.mm`, `dsh/run.py` | 190 | 177 | +13 | +11 | Enabling |
| Qualification | `validation/live_host.mm` | 583 | 0 | +583 | −107 | Enabling |
| Shared | `tools/process_identity.h`, `tools/original_process.py` | 620 | 81 | +539 | +31 | Enabling |
| Tests | `tests/{support.py,test_capture.py,test_launcher.py,test_live.py}`, `dsh/plugin/tests/integration.test.js` | 616 | 19 | +597 | +45 | Tests |
| **Total** | **23 maintained non-doc source/test/build files** | **4,183** | **308** | **+3,875** | **+147** | **42,594 LOC** |

Classification totals (`AGENTS.md` §7): **Scientific production** `+2,127`
(`Engine` `+398`, `Live` `+1,613`, `Metal backend` `renderer/metal/{backend.mm,internal.h}` `+116`),
**Enabling** `+1,151` (`Build` `+27`, `renderer/adapter_metal.mm` `−11`, `Acquisition` `+13`,
`Qualification` `+583`, `Shared` `+539`), **Tests** `+597` (`Tests` `+597`).

The subsequent corrective change extends the same initialization seam,
deployment controls and shared process owner. It adds 376 and removes 366
maintained lines relative to `5f7e1a32`.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Engine | 59 | 152 | −93 |
| Live | 96 | 101 | −5 |
| Acquisition | 7 | 1 | +6 |
| Native host controls | 62 | 20 | +42 |
| Shared process owner | 108 | 86 | +22 |
| Python tests | 44 | 6 | +38 |
| **Total** | **376** | **366** | **+10** |

Scientific source shrank by 98 LOC through fixed state records, shared
pointer access and removal of unused standalone fallback retirement.
Enabling source grew by 70 LOC to validate the actual initialization witness,
verify continuous window placement, settle natural exits and exercise native
allocation refusal. Test code grew by 38 LOC for witness, settlement and
probe sensitivity, using existing hosts and the existing process fixture.

Total maintained source is **42,604 LOC**, or **+3,885** over `e2e6b1d5`.
The branch remains 1,100 lines above the upper working consolidation target.
The remaining work requiring a budget decision includes the complete
reviewed patch inventory and ABI wrappers, artifact-bound process receipts,
and controls for rollback, identity rejection and the observed isolation
contract. The Python allowlist remains an independently reviewed acceptance
policy. The 49 accepted symbol/RVA tuples match the native guard table.


The patch-dispatch follow-up adds 243 and removes 139 maintained lines.
The file-backed fixture replaces the previous transaction control and retains
the independent relay check. It adds deliberate execution before patching,
a same-page callsite, and corrupted-publication rollback.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Live transaction and shim | 43 | 21 | +22 |
| Metal internal declarations | 1 | 31 | −30 |
| Offline acquisition adapter | 23 | 2 | +21 |
| Shared process owner | 6 | 5 | +1 |
| Native host controls | 145 | 69 | +76 |
| Python tests | 25 | 11 | +14 |
| **Total** | **243** | **139** | **+104** |

The resulting census is **42,708 maintained LOC**, **+3,989** over
`e2e6b1d5` and **1,204** above the working consolidation ceiling.

The constructor-order correction adds 43 and removes 29 live source lines
and adds 3 native host control lines. Maintained source was **42,725 LOC**,
**+4,006** over the E.3a base and **1,221** above the working consolidation
ceiling. The diagnosis and its qualification limits are recorded in the
[exclusive startup dossier](knowledge/gfx/e3-exclusive-live-boundary.md#diagnostic-run-and-dispatch-cause).

The final review corrections add 84 and remove 27 maintained lines. The native
host control grows by 31 lines for typed replacement dispatch and
inventory-derived classification; the deployment probe grows the Python tests
by 26 lines.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Native host controls | 57 | 26 | +31 |
| Python tests | 27 | 1 | +26 |
| **Total** | **84** | **27** | **+57** |

The resulting census was **42,782 maintained LOC**, **+4,063** over
`e2e6b1d5` and **1,278** above the working consolidation ceiling. E.3a
therefore adds more than four thousand lines against its original
`+610`–`+870` estimate. The E.3a exception remains **not granted**.

The second review pass (S55/S56) adds 52 and removes 54 maintained lines. The
native host control keeps its net size while replacing the enum/switch with
four typed invokers, and the combined deployment probe removes one generated
executable and one compiler invocation.

| Responsibility | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Native host controls | 26 | 26 | 0 |
| Python tests | 26 | 28 | −2 |
| **Total** | **52** | **54** | **−2** |

The resulting census is **42,780 maintained LOC**, **+4,061** over
`e2e6b1d5` and **1,276** above the working consolidation ceiling.

### Remaining consolidation opportunities

These are reviewed consolidation opportunities. They do not authorize changes to
the accepted deployment artifact, the granted exceptions, or the start of
E.3b/E.3c.

| Id | Opportunity | Estimated saving | When |
| --- | --- | ---: | --- |
| S49 / R35 | Restrict zero-RVA skipping in `renderer/live/live_patch.cpp` to actual import-interposition rows, or pass only the existing contiguous binary-patch prefix of the inventory. Do not duplicate the inventory or add a second metadata registry. The accepted artifact retains the current permissive skip; there is no demonstrated residual failure. | 10–25 | Next material patcher change |
| S50 | Consolidate the native guard harness around typed replacement invocation and inventory-derived fail-stop classification. Applied with R32/R33: the mixed-signature dispatch and the duplicated per-case expectations are gone, while the new per-kind and destroy-wrapper assertions made the control net `+31` lines. | — | Applied |
| S55 | Combine the two generated x86-64 deployment probes into one C++ executable that exercises baseline GL, interposed GL, the exported inventory and identity rejection. Applied; removes one compiler invocation and 2 test lines. | 10–20 | Applied |
| S56 | Replace the `Invoke` enum and four-way dispatcher with four typed invoker functions; ordinary guards and destruction wrappers are called directly. Applied; the control keeps its net size because the typed call sites are explicit rather than dispatched. | 5–15 | Applied |
| S51 | Prefer one canonical prepared request with a small native reader instead of extending `metal-live-config.json` into a second rich request representation when E.3b adds shader artifacts. | 40–90 | E.3b design |
| S52 | Share command-buffer submission, completion verification, resource retirement and payload-verified checkpoint witnesses only when a second live consumer exists. | Avoided E.3b growth | E.3b |
| S53 | Extend the existing process owner and native observation protocol/acceptance predicate for E.3b/E.3c; add no stage-specific process owner, report publisher or execution mode. | Avoided future growth | E.3b/E.3c |
| S54 | Require an explicit reuse-and-retirement census of existing acquisition, replay and validation functionality before further expansion. Do not count moved source as a saving and do not retire the independently qualified OpenGL reference. | Requires census | Before expansion |

The E.3a source-budget exception remains **not granted**: no operator decision
authorizing the **+4,061** overrun is recorded, and the 2026-12-09 E.3b
approval does not extend to E.3a. The E.3a implementation remains **1,276 LOC**
above the working consolidation ceiling; none of the above opportunities, as
scoped, close that gap.

### E.3a responsibility classification

Concrete responsibilities of the 4,061-line E.3a addition, applying each
corrective pass to its owning file set:

| Responsibility | Files | Net vs `e2e6b1d5` | Group |
| --- | --- | ---: | --- |
| Engine initialization seam | `renderer/engine/gfx_init_metal.{hpp,cpp}` | +305 | Scientific |
| Live shim | `renderer/live/eu4_metal_live.{h,mm}` | +1,046 | Scientific |
| Live Metal adapter | `renderer/live/metal_live_adapter.{h,mm}` | +297 | Scientific |
| Metal backend and internal header | `renderer/metal/backend.mm`, `renderer/metal/internal.h` | +86 | Scientific |
| Binary patcher | `renderer/live/live_patch.{h,cpp}` | +301 | Enabling |
| Shared process owner and identity | `tools/original_process.py`, `tools/process_identity.h` | +562 | Enabling |
| Build wiring and acquisition protocol | `CMakeLists.txt`, `tools/capture.py`, `tools/capture/gl_interpose.mm`, `dsh/run.py` | +46 | Enabling |
| Development Metal adapter | `renderer/adapter_metal.mm` | +10 | Enabling |
| Native qualification host | `validation/live_host.mm` | +735 | Tests and native controls |
| Other tests | `tests/support.py`, `tests/test_capture.py`, `tests/test_launcher.py`, `tests/test_live.py`, `dsh/plugin/tests/integration.test.js` | +673 | Tests and native controls |
| **Total** | | **+4,061** | |

The functional classification requested for operator review is therefore:

| Group | LOC | Share |
| --- | ---: | ---: |
| Scientific implementation | 1,734 | 42.7% |
| Enabling infrastructure | 919 | 22.6% |
| Tests and native controls | 1,408 | 34.7% |

The live shim remains grouped with scientific implementation even though it
carries some orchestration responsibility; the split is approximate but shows
that more than half of the addition is verification and enabling
infrastructure. The standalone binary patcher is counted as enabling, and the
dedicated native host as tests.

The trusted independent qualifier compiles `renderer/adapter_metal.mm` from
the validator checkout, not from the candidate; the `+10` development-adapter
row therefore does not enter the independent compiled closure.

The demonstrably necessary growth follows the authentic failures: the
first-use inventory, empty-transaction refusal, post-commit publication
readback, file-backed Rosetta control and the corrected process-owner retry
are each tied to an observed execution. The removable remainder is small:
S49 is estimated at 10–25 lines, and the larger S51 saving belongs to the
E.3b request design rather than to current removal. No available removal
closes the 1,276-line overrun.

## Stage E.3b census

Stage E.3b adds the first engine-driven boundary checkpoint and the resource
seams demanded by the authentic startup path. Net maintained growth is measured
against the accepted E.3a boundary (`42,780` maintained LOC) at PR head after
the corrective pass.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Engine state and clear translation | `renderer/engine/gfx_state.{hpp,cpp}`, `renderer/engine/gfx_clear.{hpp,cpp}`, `renderer/engine/gfx_init_metal.cpp` | +339 |
| Shared Metal submission/readback | `renderer/adapter_metal_common.{h,mm}`, `renderer/adapter_metal.mm` | +79 |
| Live Metal adapter | `renderer/live/metal_live_adapter.{h,mm}` | +355 |
| Live shim | `renderer/live/eu4_metal_live.mm` | +644 |
| Process owner and capture protocol | `tools/original_process.py`, `tools/capture.py` | +121 |
| Native controls and Python tests | `validation/live_host.mm`, `tests/test_live.py` | +483 |
| Build and validator closure | `CMakeLists.txt`, `validation/qualify.py` | +4 |
| **Total** | | **+2,025** |

The resulting census is **44,805 maintained LOC**. E.3b was planned at
`+330`–`480`; the actual change is **+2,025** and exceeds both the estimate and
the `500`-line net-change approval threshold in `AGENTS.md` §8. Operator
approval was granted on 2026-12-09 for this corrected intermediate
implementation only; it does not approve E.3b as complete or any further
shader implementation. The corrective review reduced the initial `+2,050` by
**25 net maintained lines** through unified texture identity, removal of unreached offscreen target
and causal/omission interfaces, retained `_GfxCreateTexture`, shared
submission/readback extraction, and test consolidation.

Test/control growth is `+483`, not the previously reported `+229` or `+365`;
the earlier table sum omitted test growth. The `44,305` figure was a stale
duplicate of the pre-correction E.3b census and has been removed. The E.3a
boundary remains `42,780`.

The planned `renderer/adapter_metal_common.{h,mm}` extraction was performed
for submission and readback at this boundary. The completion change below also
extracts the shader program-document parser into that unit; shader artifact
loading is no longer deferred.

## Stage E.3b completion census

Measured against the intermediate E.3b boundary (`44,805`) after the accepted
loading-screen checkpoint. The shared program parser was moved from
`renderer/adapter_metal.mm` into `renderer/adapter_metal_common.{h,mm}`; moved
lines are not a saving.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Live shim: shader capture/admission, prepared index, texture formats/mips, observation | `renderer/live/eu4_metal_live.mm` | +572 |
| Acquisition protocol: prepared index binding, observation selection, shared parser extraction | `tools/capture.py`, `renderer/adapter_metal_common.{h,mm}`, `renderer/adapter_metal.mm` | +116 |
| Shared process owner: prepared index/observation forwarding | `tools/original_process.py` | +7 |
| Tests: inventory expectation | `tests/test_live.py` | 0 |
| **Total** | | **+695** |

The resulting census is **45,500 maintained LOC**. The completion change is
**+695** over the already-approved intermediate E.3b boundary and therefore
exceeds the `500`-line net-change threshold in `AGENTS.md` §8 again. Operator
approval is required for this further overrun. The E.3b plan estimated
`+330`–`480`; the additional growth is the prepared-program index, shader
observation/capture, texture-format and mip admission, and the shared parser
extraction. Native control sources are unchanged in net size; the Python live
inventory expectation moved from `113` to `111` rows.

## Stage E.3b corrective census

The R01–R10 corrective pass is measured against the intermediate E.3b boundary
(`44,805`) at source commit `32f9af3028dbb3b5277345ead111b5b8243095bb`. It
supersedes the prior completion census; the prior `+695` is not an approved
baseline for this change.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Live shader ownership, layout admission, provenance, attribute/interface and texture admission | `renderer/live/eu4_metal_live.mm`, `renderer/live/metal_live_adapter.{h,mm}`, `renderer/live/eu4_metal_live.h` | +1,008 |
| Prepared-index builder, cold closure verifier and confined document loader | `tools/capture.py`, `renderer/adapter_metal_common.{h,mm}` | +416 |
| Native discriminating controls | `validation/live_host.mm` | +201 |
| Python provenance/closure controls | `tests/test_capture.py` | +108 |
| Process-owner binding | `tools/original_process.py` | +6 |
| **Total** | | **+1,739** |

The resulting census is **46,544 maintained LOC**. The corrective pass adds
**+1,044** over the prior completion change. The review target of **+500** over
`44,805` is **not met**.

## Stage E.3b consolidation census

Measured at source commit `f1fe969b2a8954be2b7b0464b3e0286b9b3f80aa`, after
retiring the specialized observation/preparation/verification pipeline and
retaining only the thin runtime prepared-association seam.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Retained live shader runtime and texture/GL/layout admission | `renderer/live/eu4_metal_live.mm`, `renderer/live/metal_live_adapter.{h,mm}`, `renderer/live/eu4_metal_live.h` | +914 |
| Native discriminating controls | `validation/live_host.mm` | +215 |
| Shared parser/acquisition binding | `tools/capture.py`, `renderer/adapter_metal_common.{h,mm}`, `renderer/adapter_metal.mm` | +116 |
| Process-owner and shared helpers | `tools/original_process.py` | +4 |
| Tests | `tests/test_capture.py` | 0 |
| **Total** | | **+1,249** |

The resulting census is **46,054 maintained LOC**, a **490-line net reduction**
from the prior `46,544` corrective candidate. The consolidation target of
**+500** over `44,805` is still missed by **749 lines**.

The residual is the retained live shader runtime and its controls, not the
retired research pipeline:

| Residual | Net | Note |
| --- | ---: | --- |
| Live shader registry, stage ownership, association and Metal admission | +914 | Required by the operator-selected live shader capability. |
| Native controls | +215 | R10 lifecycle, texture and GL controls. |
| Shared parser/acquisition binding | +116 | Shared parser extraction and request/config binding. |
| Shared helpers | +4 | Process-owner binding. |
| **Total** | **+1,249** | |

Reaching `+500` would require removing roughly 749 more lines from the retained
runtime or its controls. The specialized research pipeline has already been
retired; further reduction would reduce the live shader capability or weaken
the required controls, which requires operator authorization. The operator
temporarily accepted the consolidation plan and interim residual on
2026-12-09; that interim note is superseded by the final E.3b approval recorded
in the final census below.

## Stage E.3b T01–T11 corrective census

Measured at source commit `5aa9c4b15461e951c6a83bda3babf09d296e12e7`, after the
V01–V06 narrow corrective. The final artifact `31fbbc9b` was accepted in
run `dsh-metal-08_85t3f`; the prior `ab7cf76b`/`jf2potu8` acceptance remains
historical.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Retained live shader runtime, layout/name matching and texture transaction | `renderer/live/eu4_metal_live.mm`, `renderer/live/metal_live_adapter.{h,mm}`, `renderer/live/eu4_metal_live.h` | +973 |
| Native admission, ordering and classification controls | `validation/live_host.mm` | +486 |
| Association closure verifier and prepared binding | `tools/capture.py` | +207 |
| Python closure and malformed-input controls | `tests/test_capture.py` | +109 |
| Shared helpers | `tools/original_process.py` | +4 |
| **Total** | | **+1,779** |

The resulting census is **46,584 maintained LOC**, **530 more** than the
previous consolidation (`46,054`):

| T01–T11/T09/U/V addition | Net |
| --- | ---: |
| Native admission, ordering and classification controls | +271 |
| Association closure verifier and tests | +200 |
| Runtime/adapter ownership, layout/match and final controls | +59 |
| **Corrective subtotal** | **+530** |

The review's **+500** target remains missed by **1,279 lines**. The added
controls and ownership work were required by T01–T11/T09/U01–U10/V01–V06; no
L17–L24 net saving was achieved. The final authentic run `dsh-metal-08_85t3f` applies to `31fbbc9b`; the
previous `jf2potu8` run is retained as historical evidence.

**Operator budget approval (2026-12-09):** the E.3b residual budget exception is
granted for this exact implementation and scope: **46,584 maintained LOC**,
**+1,779** over `44,805`, and **+530** over the consolidation baseline. It does
not establish a new baseline for unrestricted future expansion; a separate
repository-wide reuse-and-retirement work order is required before substantial
E.3c expansion. Merge and E.3c authorization remain separate operator decisions.

### W01/W02 verification-only cleanup delta

The final offline cleanup adds **40 maintained LOC**: association-verifier
robustness +10 (`tools/capture.py`), one native-control discriminator +1
(`validation/live_host.mm`), and malformed-input Python controls +29
(`tests/test_capture.py`). The current maintained total is **46,624**.

The production implementation and accepted artifact remain **31fbbc9b**
(46,584 approved scope); the +40 delta is verification-only and does not alter
the deployment artifact, renderer source closure or authentic receipt. It is
reported for operator acknowledgment and does not change the approved exception
scope.

### Live-runtime responsibility estimate (+973)

| Responsibility | Approx. net | Classification | Retirement condition |
| --- | ---: | --- | --- |
| Shader object lifecycle/registry/stage ownership | 210 | Permanent semantics | Retained until the engine shader lifecycle is fully canonical |
| Prepared artifact admission/matching | 180 | Permanent semantics | Retained while scoped prepared admission is used |
| Attribute decoding/canonical interface | 115 | Original ABI compatibility | Retire when the original layout writer/ABI is replaced |
| Original ABI wrappers, layout, GL vendor | 180 | ABI compatibility / transitional | GL vendor branch retires with the vendor-specific shader path; layout wrapper retires when engine layout ownership is canonical |
| Texture format/mip/projection | 180 | Transitional startup accommodation | Retire when full texture/mip semantics are implemented |
| Sampler-header handling | 50 | Transitional startup accommodation | Retire when sampler state is canonical |
| Diagnostics/events/report | 40 | Permanent evidence | Retained for checkpoint provenance |
| Other request/config integration | 18 | Permanent seam | Retained |
| **Total** | **973** | | |

The split is an estimate from function boundaries, not an exact attributed diff;
the responsibility-level total reconciles with the census.

Independent qualification of candidate `4b50654a` with approved validator
`951c4e45` passed all 14 mandatory cases (`independent: true`, `focused:
false`). Receipt: `$EU4_EVIDENCE_ROOT/qualification/stage-e3b-4b50654a/
qualification.json`, SHA-256
`987691e38bc6513778aa75d660deb505a5bc0dded66fd3646d10b486ffe0bb29`. The
operator approved the +2,025 LOC exception for this corrected intermediate
implementation only; it does not approve E.3b as complete or further shader
implementation.

## A0 baseline and reuse / retirement audit

Measured at the integrated baseline `eeafd46e` (PR #353 merge). The census uses
the unchanged grouped definition in
[Reproducing the census](#reproducing-the-census); no accounting methodology
changed. The census was rerun on `eeafd46e` and on the A0 candidate; every
responsibility row is identical and both runs total 46,624. The rows sum to the
reported total.

| Responsibility | LOC |
| --- | ---: |
| Canonical workload contract | 3,692 |
| OpenGL backend | 1,917 |
| Metal backend | 4,432 |
| Engine reconstruction | 1,661 |
| Acquisition, adapters and replay | 6,025 |
| Independent qualification | 5,868 |
| Static reverse engineering | 2,611 |
| Shader translation | 1,303 |
| Native agent integration | 1,036 |
| Shared enabling primitives | 2,457 |
| Build and configuration | 201 |
| Live execution and patching (`renderer/live/`) | 3,616 |
| Tests | 11,805 |
| **Maintained total** | **46,624** |

This total reconciles with the approved E.3b implementation (46,584) plus the
40 verification-only W01/W02 lines. **The +40 acknowledgment is not recorded
as an explicit operator approval** (see
[status.md](status-history.md#a0-baseline-and-autonomous-reconstruction-preparation-2026-12-09));
it remains outstanding. A0 itself adds **0 net maintained LOC**: it changes
documentation only, and this section is outside the census.

## A1 autonomous live execution census

Measured against the integrated A0 baseline `9624726c` (46,624) with the
unchanged grouped census. Documentation is outside the census.

| Responsibility | A0 baseline | A1 initial | R01–R10 | S01–S10 | T01–T06 final | Net vs A0 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Acquisition, adapters and replay (`tools/capture.py`) | 6,025 | 6,073 | 6,311 | 6,364 | 6,373 | +348 |
| Native agent integration (`dsh/run.py`, DSH plugin) | 1,036 | 1,061 | 1,098 | 1,104 | 1,105 | +69 |
| Build and configuration | 201 | 201 | 244 | 201 | 201 | 0 |
| Tests (`tests/`, DSH integration) | 11,805 | 11,941 | 12,174 | 12,291 | 12,386 | +581 |
| **Maintained total** | **46,624** | **46,833** | **47,384** | **47,517** | **47,622** | **+998** |

The A1 initial pass added **+209** net (**+73** enabling, **+136** tests). The
R01–R10 corrective pass added **+551** (**+318** enabling, **+233** tests).
The S01–S10 consolidation added **+133** (**+16** enabling, **+117** tests).
The T01–T06 final localized correction added **+105** (**+10** enabling, **+95**
tests): fail-closed dependency inspection, exact association-byte verification,
program-local source confinement, headless destination ordering, retained-layout
enforcement and their controls. Final A1 growth is **+998** net (**+417**
enabling, **+581** tests). The final pass did not reach the recommended zero
net enabling growth; the remaining ten lines are rejection/layout checks, not a
new abstraction.

**Authorization.** The initial A1 work order directed the admission-boundary
change, but it did not approve a numeric corrective budget, and the R01–R10
review did not approve the measured increase. No explicit operator approval of
the final **+998** maintained increase (or of the final trusted-boundary
changes) is recorded here. Those remain **pending explicit operator approval**;
the E.3a exception also remains outstanding. The consolidation was performed
without removing useful controls.

No launch-prologue consolidation is counted: `_run_monitored` already owns the
lifecycle, and the remaining `run_capture`/`run_metal_live` prologue is
request/config and completion policy. The disposable acceptance candidate's
source changes are not included.

### Separate measurements (do not conflate)

These are physical source-line counts, not compiled binary size, executed
instructions or runtime complexity. Transiently included headers are not
separately attributed, so each closure figure is a source-file lower bound.

| Scope | Measurement | Identity |
| --- | --- | --- |
| Maintained repository source | **46,624** physical LOC; 46,624 is the grouped census above | `eeafd46e` working tree |
| Candidate qualification source closure | **9,118** physical LOC over the 15 `ALLOWLIST` files; the validator materialises them from the immutable candidate commit | `5aa9c4b1` / receipt `05ba2fbf…` |
| Trusted qualification source closure | **6,849** physical LOC over the 10 validator source files named by the case recipes; the validator owns these files in its own checkout | `951c4e45` |
| Live deployment source and linker closure | **10,722** physical LOC over the 9 `EU4_LIVE_SOURCES` build files (`renderer/live/*`, `adapter_metal_common.mm`, `gfx_init_metal.cpp`, `gfx_state.cpp`, `gfx_clear.cpp`, `metal/backend.mm`, `workload.mm`); the linker map excludes the finite replay path | `31fbbc9b` / `cab464ad…` |
| Historical source excluded from maintained execution | **248,508** physical LOC over 622 census-matched source files in the pinned tree (1,907 tracked files in total), using the same extension regex and excluding `docs/`; not built, imported or executed | `23e8b99c` |

The repository total is not the deployed runtime total; the qualification
closure is not the candidate tree; and the historical figure is not a measure
of current capability.

### Reuse and retirement findings

Measured means counted from the current tree; provisional means estimated from
function boundaries and not yet implemented. Moving source between files is not
a saving. No unique scientific control, negative control or the independently
qualified OpenGL reference is a retirement candidate.

| Finding | Source paths / symbols | Class | Est. net | Future work package | Verification required |
| --- | --- | --- | ---: | --- | --- |
| Dead shader-digest accessor: defined, not declared, no caller (the U09 note claimed it removed) | `renderer/live/metal_live_adapter.mm` `eu4_live_metal_shader_digest` | Safe, independent | −6 (measured) | A2a contraction | arm64/x86-64 build; native live controls; no behavioural change |
| Duplicate engine state-header sizes/offsets and clear-window literals | `renderer/engine/gfx_state.hpp` vs `gfx_init_metal.hpp`; literals in `renderer/live/eu4_metal_live.mm`; `gfx_clear.cpp` vs `gfx_init_metal.hpp` | Safe, independent | −8…−12 (provisional) | A2a | Native controls; prepared-admission controls; no artifact-identity change claimed |
| Duplicated capture/Metal-live launch prologue | `tools/original_process.py` `run_capture` vs `run_metal_live` | Not a saving after A1 review: the shared `_run_monitored` already owns the lifecycle; the remaining prologue is request/config and completion policy | 0 (reviewed in A1) | — | Existing process-owner controls |
| Stale U09 status sentence | `docs/status.md` U09 | Documentation correction | 0 | A0 (done) | Documentation review |

The total identified contraction is **14–18 LOC of potential saving, of which
only the six-line dead accessor is directly measured**; the state-offset figure
is provisional. A1 reviewed the launch prologue and found no genuine
duplication, so it contributes no saving. The S01–S10 pass removed the 43-line
duplicated headless overlay and consolidated the prepared-association traversal;
those are measured deletions, not additional savings. None of the remaining
contraction has been implemented.

**Not savings:** the JS `OPERATIONS` list in `dsh/plugin/tools.js` and the
Python CLI choices in `tools/research.py` are separate interfaces in different
languages; two declarative lines are preferable to schema generation or a
cross-language loader. Repeated observation-identity admission between
`tools/function_differential.py` and `tools/trace.py` may be distinct admission
layers across a trust boundary; investigate before removing, and do not count
it as a saving now.

The larger historical contraction candidates are **not** savings: the
historical Metal frame replay (7,115 lines), entry-harness table and shadow
renderer were already replaced, and restoring them would duplicate the current
backend. They are retired in
[knowledge/historical_coverage.md](knowledge/historical_coverage.md#c-metal).

No contraction found in `renderer/adapter_metal_common.mm` versus
`renderer/adapter_metal.mm`: program-document parsing, submission and readback
were already consolidated in PR #353. `tools/capture.py`'s Python association
checker and the native association admission are deliberately separate
implementations across a trust boundary, not duplication.

### Priority

- **Implemented and accepted in A1:** per-run candidate admission with an
  immutable snapshot and a retained prepared-association closure.
- **Required before live OpenGL reconstruction:** the minimal CPU-side live
  replacement (A2a) and its function differential (A3a); trusted correspondence
  admission (A3).
- **Reviewed in A1, no contraction taken:** the launch prologue differs by
  request/config and completion policy rather than duplicated lifecycle code.
- **Safe independent contraction:** dead accessor, state-offset duplication.
- **Later / speculative:** compressed-texture expansion, resolve and
  presentation until a reached authentic boundary demands them.

The provisional A1–A3 ranges and their scientific/enabling/test split are in
[the handover plan](plans/autonomous-reconstruction-handover.md#historical-budget-estimates);
they are not approved by A0. The E.3a exception remains outstanding.

## A2a live reconstructed OpenGL census

Measured against the integrated A1 baseline `8749848a` (47,622) with the
unchanged grouped census. Documentation is outside the census.

| Responsibility | A1 baseline | A2a | Delta |
| --- | ---: | ---: | ---: |
| Live execution and patching (`renderer/live/`) | 3,616 | 3,673 | +57 |
| Shared enabling primitives | 2,457 | 2,624 | +167 |
| Static reverse engineering (`tools/trace.py`, `tools/trace/`) | 2,611 | 3,090 | +479 |
| Independent qualification (`validation/`) | 5,868 | 6,294 | +426 |
| Acquisition, adapters and replay | 6,373 | 6,437 | +64 |
| Native agent integration | 1,105 | 1,176 | +71 |
| Build and configuration | 201 | 236 | +35 |
| Tests (`tests/`) | 12,386 | 13,293 | +907 |
| **Maintained total** | **47,622** | **49,830** | **+2,208** |

Of the total, **+1,115** is enabling source and **+1,093** is test and control
source (`tests/` including the DSH integration tests, plus the native controls
in `validation/`: the live host extends by 62 lines and the LLDB observer
controls add 124).

Per file (deltas sum to the grouped total):

| File | Net | Content |
| --- | ---: | --- |
| `renderer/live/eu4_gl_live.cpp` | +80 | minimal G shim: identity activation, one verified site, fail-closed transaction |
| `renderer/live/eu4_metal_live.mm` | −23 | the Metal pin's private Mach-O parser, replaced by the shared locator |
| `tools/process_identity.h` | +48 | one `__TEXT,__text`/LC_UUID locator for both live shims |
| `tools/candidate.py` | +232 | the one candidate-artifact owner: confinement, snapshot, dependency closure, source context, retained provenance |
| `tools/live_session.py` | +99 | the one operator launch envelope, qualified display, settings, restoration and the shared remaining-budget calculation |
| `tools/capture.py` | −168 | its own candidate admission and launch prologue, replaced by the shared owners |
| `tools/trace.py` | +400 | one canonical request, retained acquisition, conservative settlement, dispatch admission from retained bytes, cold-admission success boundary |
| `tools/trace/function_trace.py` | +79 | post-load gate, exact entry breakpoints, symbol identity, exit-phase reads |
| `tools/original_process.py` | +19 | bounded LLDB deadline, lease-descriptor inheritance, x86-64 UUID selection |
| `tools/process.py` | +1 | descriptor inheritance through the shared runner |
| `validation/function_compare.py` | +240 | depth-state contract, admitted-pair runner with comparator revision identity |
| `validation/live_host.mm` | +62 | native `reconstructed_gl_entry` control |
| `validation/trace_host.cpp`, `trace_fixture.cpp`, `trace_display.cpp` | +124 | native host, inserted patching fixture and display identity for the real LLDB observer controls |
| `dsh/run.py`, `dsh/plugin/tools.js`, `dsh/plugin/session.js` | +71 | explicit trace modes, evidence-scoped comparison, session guard admission, array-argument validation |
| `CMakeLists.txt` | +35 | the G target, link map and the native trace controls |
| `tests/` (including the DSH integration tests) | +907 | production-composed acquisition and comparison controls, parameterized effects and settlement controls, observer controls, DSH dispatch |

**Consolidation.** `tools/capture.py` lost its own candidate admission and launch
prologue (−168) to the shared owners; `tools/candidate.py` and
`tools/live_session.py` are the single implementations. The differential
compares admitted documents only; the trace producer and the trusted verifier
share one canonical request, one artifact identity and the process owner's
lifecycle receipt. The final U pass contracted the tests onto the production
fixture, simplified settlement and the architecture-specific UUID selection
(net contraction over the U pass, followed by the small V correction: +30).

**Budget reconciliation.** The A2a+A3a provisional allocation was **120–260**
enabling and **60–120** tests (**180–380** total). The measured change is
**+1,115** enabling and **+1,093** tests and controls. The estimate did not
account for the shared admission extraction, retained-acquisition provenance,
the observer's post-load and exact-entry mechanics, the native debugger controls,
the production-composed integration controls, the lifecycle and restoration
receipts the trusted boundary requires, or the defects the authentic session
surfaced.

**Authorization.** The A2a work order described the allocation as a design
target, not an approved exception, and the change exceeds the 200-net-enabling
threshold and the 500-net-total threshold. The operator approved the **exact
measured final implementation** — **+2,208** total (**+1,115** enabling,
**+1,093** tests and controls), without unused headroom — after the authentic
O/G cycle and all localized corrections, as recorded in
[knowledge/a2a-integration-authorization.md](knowledge/a2a-integration-authorization.md).


## A3a Metal function observation census

**Baseline:** `redevelopment` at `7327d712` (integrated PR #356), **49,830**
maintained physical lines. The corrected A3a implementation (`c08800d9`) is
**50,230**, net **+400**.

| Responsibility | Files | Net |
| --- | --- | ---: |
| Enabling — Metal replacement identity | `renderer/live/eu4_metal_live.mm` | +9 |
| Enabling — trace configuration and admission | `tools/trace.py` | +161 |
| Enabling — pairwise role admission | `validation/function_compare.py` | +25 |
| Enabling — shared report identity | `tools/original_process.py` | +11 |
| Enabling — DSH mode dispatch | `dsh/plugin/tools.js` | +9 |
| Tests — composed M producer and controls | `tests/test_trace.py` | +134 |
| Tests — G/M pair and tier controls | `tests/test_function_differential.py` | +20 |
| Tests — exported symbol control | `tests/test_live.py` | +5 |
| Tests — three-mode DSH dispatch | `dsh/plugin/tests/integration.test.js` | +26 |
| **Total** | | **+400** |

Split: **+215 enabling**, **+185 tests**. Documentation and retained evidence
are outside the census.

### Corrective passes

The pre-correction implementation (`bba84cda`) measured **+327** (**+177**
enabling, **+150** tests). The W01–W06 correction measured **+74** net
(**+41** enabling, **+33** tests) at `bcba2c3a`. The X01–X04 correction at
`c08800d9` contracted the total to **+400** (**+215** enabling, **+185**
tests), **+73** over the pre-correction implementation (**+38** enabling,
**+35** tests) after 59 lines of consolidation across the two corrective
passes. The consolidation removed the immediate Metal report path, merged the
candidate-admission branches, removed the candidate-tier fallback and the
same-acquisition check with its synthetic identity fields, removed the
redundant G/M exactness test, and merged the composed/role tests.

**Budget reconciliation.** The original A3a work order proposed +305 total with
no more than +185 enabling; the Metal-extension work order estimated +95–185
enabling and +65–120 tests. The final enabling is **+30 above** the +185 cap
and the total is **+95 above** the +305 proposal, within the +500 justification
band. The operator approved the pre-reconciliation **+401** measurement
(**+218 enabling**, **+183 tests**) subject to final census reconciliation;
this section reconciles the approval to the final **+400** (**+215 enabling**,
**+185 tests**). The correction was required by the trusted-admission reviews;
correctness and the refusal matrix were not weakened to meet the estimate. The
scientific acceptance and retry/defect evidence do not relax exactness: only
the existing five unwritten-byte exclusions remain.

The source is at `c08800d9` (*feat/metal-function-observation*); later heads are
documentation-only and add no maintained source.

## A4.1a research (2026-12-11)

A4.1a added **0** maintained lines. The census remains **50,230** (tests
13,478). The four authentic original observations, the selection record and
the static evidence are retained under
`$EU4_EVIDENCE_ROOT/research/a4.1a-frontier-20261211/`. The immediate
clear-correction/continuation package is projected at **40–130** net lines
(engine 0–5, checkpoint verification 5–20, bounded continuation 15–55, tests
20–50). Proposed management envelope: preferred **+100**, target maximum
**+130**; growth above **+200** requires reassessment and approval. These are
proposals, not an authorized budget. The `_GfxSetConstantBuffer` differential
is **not** planned: the original CPU-only setters are retained. Implementation
and the trusted verifier/continuation changes await explicit operator approval.

## A4.1b corrected clear and continuation census (2026-12-11)

Baseline **50,230**; measured after the final consolidation **50,583**
(**+353** net). The work order authorized a preferred **+100**, a target
maximum **+130** and a ceiling of **+200** including tests. The reviewer
proposed a one-time final ceiling of **+365**.

| Threshold | Difference |
| --- | ---: |
| Preferred +100 | **+253 over** |
| Target maximum +130 | **+223 over** |
| Ceiling +200 | **+153 over** |
| Reviewer-proposed +365 | **12 under** |

The result is within the reviewer's proposed one-time ceiling. Explicit
operator approval for the +365 exception is requested; the PR is not ready to
merge until it is recorded.

The first corrective candidate measured +364 and the S01–S06 pass +392. The
T01–T06 pass removed **31**; the U01–U04 pass added **8**; the final pass
removed **16** (duplicate selection fixture and repeated configuration
assertions). The remaining growth is the required control matrix and its
supporting admission, not renderer capability.

| Responsibility | File | Net |
| --- | --- | ---: |
| Scientific — clear semantics | `renderer/engine/gfx_clear.cpp` | 0 |
| Scientific — clear header | `renderer/engine/gfx_clear.hpp` | +1 |
| Scientific — Metal selection | `renderer/live/eu4_metal_live.mm` | +14 |
| Scientific — adapter config | `renderer/live/metal_live_adapter.h` | 0 |
| Enabling — capture selection and admission | `tools/capture.py` | +11 |
| Enabling — checkpoint, event and continuation admission | `tools/original_process.py` | +85 |
| Enabling — trace initialization selection | `tools/trace.py` | +1 |
| Tests — corrected clear, continuation and selection controls | `tests/test_live.py` | +197 |
| Tests — native clear/continuation controls | `validation/live_host.mm` | +44 |
| **Total** | | **+353** |

Split: **+15 scientific**, **+97 enabling**, **+241 tests and controls**.
No constant-buffer replacement, comparator, observer, capture route, process
owner or continuation framework was added. The historical blue checkpoints
remain verifiable only through the explicit witness-digest, checkpoint-only
exception.
