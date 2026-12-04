# Status

## Current integrated qualification

| Record | Value |
| --- | --- |
| Candidate commit | `ac709990ac9cceda182331a75fee72986a436f03`, clean candidate checkout |
| Approved validator commit | `ac709990ac9cceda182331a75fee72986a436f03`, clean, distinct validator checkout |
| Operator approval | 2026-12-04, authorized F2 final independent qualification |
| Report | `$EU4_EVIDENCE_ROOT/qualification/f2-independent-ac709990/qualification.json` |
| Report SHA-256 | `e404803e257c0d2a622b2934b4f067fb8119209679021ec6be7027359efe7819` |
| Verdict | Independent `pass`, all ten mandatory cases `exact` |
| Environment | macOS build `26A434` on arm64, authentic offscreen OpenGL under x86-64 translation |
| Protected evidence integrity | Ordered inventory: 39 source/reference members verified; manifest `1d4893d2…`, import digest `04104769…`; no writes to protected workload, reference or import paths. Qualification observations and report are under `qualification/f2-independent-ac709990/` |
| Final source census | 21,910 physical LOC, including 16,751 implementation and enabling LOC and 5,159 test LOC; F2 +2,996 over E2 `91d0744d`. [Accounting](budget.md) |

The report retains the per-case build recipes, candidate source digests,
compiler and SDK identities, executable digests, evidence and import-record
identities and the native observations that were compared. The ten mandatory
cases are `synthetic-gl`, `offscreen`, `offscreen-isolated-capture`, `sprite`,
`translated-geometry`, `translated-bindings`, `constant-buffer`, `ordered-gl`,
`ordered-metal` and `offscreen-metal-translated`; each returned `exact` and the
aggregate verdict was `pass`. Candidate and validator revisions are identical
and both checkouts were clean and distinct. The ordered GL receipt verifies native buffer and attachment continuity, all
seven intermediate restore/post observations, the omission control and the
pinned sampled-content digests. The ordered Metal receipt verifies the exact
final image and two independent byte-identical executions; Metal intermediate
readback is not part of that comparison. The reviewed integrated base `redevelopment` remains
`b2fec46c`. Commits after `ac709990` are documentation only; the evidence import
record was preserved rather than re-pinned in the final correction round.

### Historical qualification receipt index

| Scope | Candidate / validator | Report | Report SHA-256 |
| --- | --- | --- | --- |
| E2 eight-case | `a8cce65cf8aaf10d269fb2ab21f2772330faa6a4` | `$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json` | `e1d43be0b47e6bde869dd12616376581cc545cf8fc65c152f6666e20a15e6d56` |
| D2 seven-case | `0038b59a580fb7e264febf05bc5a0d57a0862133` | `$EU4_EVIDENCE_ROOT/qualification/d2-isolated-20261203T220837Z/qualification.json` | `245cf5e6a911b82fd55311e4e9c27bc5400872f8e04b20f922b5840eb564f5e6` |
| Integrated six-case | `c55b20714f4f89599497d10760d215db3d3ae878` | `$EU4_EVIDENCE_ROOT/qualification/integrated-c55b2071/qualification.json` | `e44db3e06222010d4a7fc037eefd218eb876c89d45d46efb5f1fe410d320a25f` |
| Isolated C2 six-case | `c8aa27c4f70d4badf7af128560155739af2d676d` | `$EU4_EVIDENCE_ROOT/qualification/c2-final-c8aa27c4/qualification.json` | `4e0600e9898022ad1ee3aa33422fa69d3f4b218e19eee513e4e737a365cfd247` |
| Consolidated five-case | `51fe739b691049fd8032494dc48ed8f7b2f592e8` | `$EU4_EVIDENCE_ROOT/qualification/consolidation-51fe739-20261203T173926Z/qualification.json` | `0e9db19c8cd8936e66ae734fb5de4aa8800126e86a741123b867e3861a69271f` |

These receipts are retained as historical provenance; the current F2 receipt
above is authoritative. Details remain in the historical sections of this
document and [docs/evidence.md](evidence.md).

## Authentic translated Metal execution — independently qualified

The retained authentic offscreen program (`_GfxDraw`, caller RVA `0xed7ba9`)
is now translated automatically through the public translator and executed by
the ordinary Metal path. The original vertex and fragment sources are validated
and preprocessed by glslang, scanned through their effective interfaces,
rewritten to GLSL 450 and compiled to SPIR-V and MSL. No authentic source bytes
or workload fields are amended.

| Control | Result |
| --- | --- |
| Historical authentic offscreen | Translated Metal output matches the original EU4 post-draw reference exactly: 0 / 482,112 pixels, alpha included. Reconstructed OpenGL and translated Metal canonical images are identical. |
| Repeatability | Two independent Metal executions produced byte-identical results (`621b9510…`). |
| Omission | The draw was omitted after real target, program and resource preparation; the readback was the seeded attachment, unchanged. |
| Same artifact, second acquisition | The artifact also reproduced the newly admitted original-EU4 `offscreen-isolated-capture` acquisition exactly (0 / 482,112 pixels); its texture content differs while the source identities match. Its OpenGL execution is the seventh case and its Metal execution is the eighth. |
| ARM64 and x86-64 builds | Both compile without warnings. |

The captured `UNIFORM1[0]` array is packed element by element into the derived
16-byte-slot layout; `UNIFORM0[23]` is declared but inactive in the original
program and is preserved as an external block outside the executable interface,
with no prepared buffer and no fabricated values. The admitted executable
performs only implicit-LOD 2D sampling without image operands; explicit-LOD
text in unreachable helper code is eliminated by the compiler, and executable
explicit-LOD, projection, depth-comparison, fetch and gather operations remain
refused. Culling is established by a parameterized differential control over
both winding conventions and both cull faces; the four-component `GL_SHORT`
path is restricted to the demonstrated `Short4` to `float2` conversion. Details and
identities are in [docs/evidence.md](evidence.md#authentic-offscreen-automatic-translation)
and [Metal translated execution](knowledge/renderer/metal.md).

The `offscreen-isolated-capture` acquisition is the independently qualified
seventh case, and `offscreen-metal-translated` is the independently qualified
eighth case. Both candidate and validator are `a8cce65c` in clean, distinct
checkouts; the report is
`$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json`, SHA-256
`e1d43be0b47e6bde869dd12616376581cc545cf8fc65c152f6666e20a15e6d56`, aggregate
verdict `pass`. The dither differential was also reproduced on the x86-64
OpenGL host with the recorded legacy context: 16 distinct colours, byte-identical
output with `GL_DITHER` on and off, and an exact 0/16-pixel comparison.

## Phase G2 — ordered authentic frame (development)

Baseline: the updated `redevelopment` at `11909891`, which integrates D2, E2
and F2 (ordered Metal execution and authentic shader translation). The current
F2/E2 receipt at `ac709990` covers the predecessor revision, not this one: the
trusted closure changed (workload contract, adapters, observer, comparison), so
this revision is development-only until it is requalified from an approved
validator checkout.

Implemented on this baseline:

| Capability | Result |
| --- | --- |
| Optional adapter observation schedule (`operation`, `target`) | OpenGL reads the selected target through the same `gl_read_target` path after the operation and retains `observations.json` with per-boundary SHA-256 identities; the trusted observer observes only the selected operations. The Metal adapter encodes each selected observation as an ordered texture-to-buffer blit on the one prepared command buffer and serializes the retained buffers after completion; the prepared-resource lifecycle is unchanged. |
| Exact ordered comparison | `tools.compare.compare_observations` fails closed: the reference schedule must be nonempty and the candidate execution completed; observations outside the declared reconstruction domain, missing, invalid, duplicate, out-of-order, incompatible and unexpected observations are evidence failures. The verified prefix is withheld when the schedule or execution identity is invalid. It reports `matched_observations`, `first_observed_divergence`, `first_evidence_gap`, the contiguous verified prefix and leading/intermediate/trailing unobserved intervals; it never stops comparing at the first divergence. |
| Constant vertex attributes | A disabled active input carries a captured `constant_value`; the GL backend applies `glVertexAttrib4f`, the observer captures it, and Metal refuses it precisely. |
| Cube textures | Six faces per level selected by the texture target, all-six-face admission and trusted observation, and GL execution. Each native face's extent, format and compressed size is validated before allocation or readback; incomplete, non-square or mismatched faces are refused. Metal execution refuses cube textures. |
| RGB8 attachments and depth renderbuffers | The retained terrain prepass uses the sized `GL_RGB8` (0x8051) representation on OpenGL; attachment precision and the sRGB declaration are checked. Seeded RGB8 remains unsupported. |
| F2 observation qualification | The existing `ordered-gl` and `ordered-metal` cases derive a selected-boundary schedule from pinned draws/targets, pass it through the existing executors, admit the manifests and compare intermediate observations through `compare_observations` against pinned draw-post images. Focused self-tests are exact; independent qualification remains outstanding. |
| Metal selected observation | Ordered texture-to-buffer blits on the single prepared command buffer, including a non-square, non-aligned 5×3 extent; top-left records. |

Authentic development result (retained 326-event menu frame, x86-64 legacy CGL):

| Observation | Result |
| --- | --- |
| textures 431, 432, 443, 447 after their producers | `exact` |
| texture 433 after the terrain prepass | 571,007 pixels differ, maximum channel error 2 |
| final framebuffer | 18,603 pixels differ (1%), maximum channel error 231 |

The four exact offscreen observations establish causal resource continuity on
authentic input. The texture-433 residual is bounded by the retained evidence
(decoded compressed fallback and an unestablished `other` internal format). A
new causal dependency control mutated the 433 producer's inputs: 433 changed by
1,706,007 pixels while the bloom texture and final framebuffer were byte-
identical, so 433 is not load-bearing on the final path. The final composite's
descriptor/state matches the intended workload and its bound static/bloom inputs
are exact; perturbing the preceding clear to two different colours left the
composite and final RGB/alpha pixel-identical. The remaining residual is the
composite shader evaluation or an unobserved execution factor; no original
intermediate composite observation is retained. That is an open scientific gap.

Not done or not qualified: no `workloads/menu-frame` input or mandatory frame
case was admitted; no authentic frame was executed through the F2 Metal ordered
path; no authentic E2 translation of the frame's seventeen programs was
established; no independent qualification of the frame was run. Metal selected
observation is implemented and tested against OpenGL on the ordered continuity
fixture, not on the authentic frame. The normalisation, converter, per-event
disposition receipt and conversion receipt are retained under
`$EU4_EVIDENCE_ROOT/research/g2/menu-frame/` and are not protected evidence.
[Development reconstruction](knowledge/renderer/menu_frame_reconstruction.md).

### Proposed G2 completion boundary (pending operator approval)

The proposed boundary for G2 infrastructure completion is: the unified canonical
ordered workload; correct persistent GL and Metal execution for the admitted
capability domain; shared scheduled intermediate observations; reliable exact
ordered comparison; independent qualification of the observation mechanism; the
existing mandatory cases preserved; authentic causal GL development execution;
and the authentic Metal capability inventory. Exact complete authentic-frame
equivalence, complete authentic shader coverage and full authentic Metal
execution are explicitly **deferred** to subsequent scientific work. The
authentic menu frame remains unqualified and no `workloads/menu-frame` case is
admitted. Operator approval (2026-12-04): the revised G2 completion boundary and the
exceptional +1,900 maintained-LOC ceiling against `11909891` are approved. The
authentic menu frame itself remains unqualified and deferred, as are full
authentic Metal execution, complete shader coverage and additional backend
capabilities.

### Independent qualification receipt

The approved candidate and validator revision
`e29f56b2f3237930818a019afd4c172f9d121ada` was independently qualified from the
clean, distinct validator checkout `$EU4_EVIDENCE_ROOT/qualification/validator-e29f56b2`.
The run used `/Users/fabian/eu4-science/qualification/g2-final-20261204T1115`
and produced aggregate verdict `pass`: all ten mandatory cases exact
(`synthetic-gl`, `offscreen`, `offscreen-isolated-capture`, `sprite`,
`translated-geometry`, `translated-bindings`, `constant-buffer`, `ordered-gl`,
`ordered-metal`, `offscreen-metal-translated`). The ordered cases recorded
seven exact selected intermediate observations for OpenGL and seven in each of
the two Metal executions (21/21 total). The protected evidence inventory was
unchanged before and after (3,816 files, SHA-256
`5140acc6fe19cfbbb7ec70d192e78f03cd7005df1623b4d0c4a68fc3e3186625`). The
qualification report is
`/Users/fabian/eu4-science/qualification/g2-final-20261204T1115/qualification.json`,
SHA-256 `2e07c5d351bc6b5f1295e6eabec508ea202b0e1b57686421d4fa683e8601b597`.
This qualifies the redevelopment infrastructure and observation mechanism; it
does not qualify the authentic menu frame.

## Ordered OpenGL execution — historical development controls

The OpenGL backend now executes the ordered form of the workload contract in
addition to the frozen single-draw form. The implementation on branch
`feat/ordered-gl-execution` prepares persistent buffers, textures, programs and
targets once, then applies draw, clear and buffer-update operations in workload
order in one context. Indexed submission, recorded clears with captured state,
buffer updates that preserve identity, attachment contents that survive
framebuffer switches, sampler-state restoration and render-target sampling
through the target's own texture are implemented and independently qualified
within the current synthetic ordered receipt.

The integrated six-case qualification at that historical revision covered the
two translated shader cases and the frozen single-draw scope. Ordered
multi-operation semantics are now independently qualified in the current F2
receipt above. Development evidence:

| Control | Result |
| --- | --- |
| ARM64 and x86-64 builds | Both compile without warnings. |
| Maintained Python suite | 49 tests pass without skips; includes indexed exact rendering and observed draw arguments, ordered resource continuity with intermediate observations, texture formats/mip levels, sampler-state transitions, ordered temporal refusals, effective index bytes corrected before consumption, indexed/non-indexed/indexed binding transitions a restrictive-write-mask-then-clear control and framebuffer sRGB conversion through both a recorded clear and draws. |
| Six-case development self-test (historical, before the isolated case; not qualification) | All six cases then declared (`synthetic-gl`, `offscreen`, `sprite`, `translated-geometry`, `translated-bindings`, `constant-buffer`) report `exact`; the report explicitly carries the development-self-test status. |

Established and refused:

| Behaviour | Status |
| --- | --- |
| Indexed draws with nonzero byte offsets | Implemented; the trusted observer records the effective arguments and index-buffer contents. |
| Nonzero base vertex | Refused: no trusted native observation entry point is established. |
| Instanced draws and instance-rate attributes | Refused. |
| Recorded clears with scissor and write masks | Implemented. |
| Attachment initialization: seed, clear | Implemented. `existing` is refused: partial writes are not treated as initialization. |
| Buffer updates | Implemented; identity is preserved and later indexed draws are validated against the effective bytes. |
| Texture updates and framebuffer-to-texture transfers | Refused by the loader: no currently admitted canonical workload exercises their semantics, and they are not part of the typed contract. |
| RGBA8/BGRA8 upload and RGBA16F sampled textures | Implemented in OpenGL. |
| BC3/DXT5 | Executed natively after the corrected field-order diagnostic; the recorded blocks decode and render exactly in the tested context (see [compressed textures](knowledge/renderer/compressed_textures.md)). |
| Mipmapped sampling without the consumed levels | Refused; mipmaps are never generated. |
| Ordered workloads on Metal | Implemented and independently qualified within the synthetic `ordered-resource-continuity` case; see the current receipt and [ordered execution](knowledge/renderer/ordered_execution.md). |
| Authentic ordered workload (`menu-frame`) | Not admitted yet. The retained identities are unchanged; normalisation and reference selection belong to the evidence-ownership work. No final-image or intermediate claim is made. |
| Authentic ordered workload (`menu-frame`) | Normalised as a development diagnostic and executed on OpenGL. Four offscreen intermediates are exact; texture 433 differs by at most two channel steps and the final frame on 18,603 pixels. Not admitted and not qualified. See [the G2 development section](#phase-g2--ordered-authentic-frame-development). |


### Native autonomous demonstration

Executed 2026-12-03 on a disposable linked candidate (`g1-demo-candidate`) with
the pinned DSH runtime and the dedicated home. A bounded 60-minute session
received one native `/goal`; no manual tool invocation or substitute model
adapter was used.

| Record | Value |
| --- | --- |
| Session | `7baa8f3d-9ace-4008-bfb0-319b0e1f668e` |
| Goal | `goal-0353bebb-7c74-4e31-915d-6ece7db06094` |
| Starting candidate | `6385f9074cb5dd33bf77863de08a2314742ce865` (injected defect) |
| Settled checkpoint | `4300ce952f51fd3c96a785e8ed1182ed4eb25991` |
| Validator | `e2546d25928f132a8d6a4379a305febf7ca8cdd0` |
| Native turns / steps / tool calls | 2 / 47 / 59 |
| Qualification report | `$EU4_EVIDENCE_ROOT/qualification/dsh-1796305702721-010c10b2/qualification.json` |
| Report SHA-256 | `a20518a1f74f397a9d64c3bfe974fd64d290b1f72faf7feff029d13fe0e5ab03` |
| Verdict | `pass`, all five cases of that approved scope `exact` |

The agent established the discrepancy before editing: a baseline replay
produced 16/16 mismatched pixels (maximum channel error 64) with the observer
recording `color_mask [0,1,1,1]`; the retained expected pixel is
`(191,128,64,255)`, and the defective replay produced `(191,128,0,255)`. It
corrected the single `glColorMask` argument, rebuilt the hosts, confirmed the
post-fix replay was exact with `color_mask [1,1,1,1]`, and ran the focused
rendering tests (9/9). It recorded the finding in the candidate worktree's
`docs/knowledge/renderer/gl_colour_mask.md`, allowed the changed round to
checkpoint as `4300ce95`, and requested independent qualification in the next
native round. The native goal completed after that qualification passed.

The agent's own full-suite attempt inside the confined candidate session could
not run the qualification test fixture: `git worktree add` into shared Git
metadata and `sandbox-exec` were denied by containment. That is the intended
separation, not a scientific failure. The native `eu4_qualify` tool ran from
the approved validator checkout and passed.

The correction is one argument in `renderer/gl/backend.c`; the starting defect
was the same argument forced to `GL_FALSE`. Independent re-verification of the
baseline produced the same 16/16 mismatch and maximum channel error 64, and the
repaired replay compared exact at 0/16.

#### Cancellation controls

Two operator-driven controls were exercised through the same native session
host and recorded in the session logs:

| Control | Evidence |
| --- | --- |
| Operator cancellation | Session `7baa8f3d-9ace-4008-bfb0-319b0e1f668e`, turn 3 aborted with cause `user`; an active foreground `sleep 600` worker (PID 2433) through the DSH bash/subprocess path disappeared after the Stop action; admission-closure marker `stopped-70431fcdaba84e8fa76300ba7918e647` written. |
| Fixed-deadline expiry | Session `57f3c2b9-4f37-4d98-ae2c-45ffe3375ef3` launched with a two-minute bound; an active foreground `sleep 600` worker (PID 2655) was still running at the 14:10:35Z deadline, turn 1 was aborted, its job settled, the worker disappeared, and marker `stopped-dc941f14771d4d38bff2f16f5f839029` was written at the deadline. |

Both workers used the ordinary DSH foreground shell/subprocess path that the
scientific tools share; they were not scientific-tool invocations. The session
logs retain the `job/registered` / `job/settled` records and the aborted
`turn/end` entries.

#### Runtime isolation diagnostic

A disposable diagnostic checkout at `5546aa31` and a disposable diagnostic
validator at `641ba4d4` (not an approved scientific validator) exercised the
actual native tool path:

| Control | Result |
| --- | --- |
| Ordinary worker sentinel | `EU4_DIAG_SENTINEL` was absent (`null`) |
| Ordinary candidate scratch write | succeeded |
| Ordinary write into trusted qualification temporary storage | `PermissionError` |
| Ordinary evidence root | bound `EU4_EVIDENCE_ROOT` value, not a worker override |
| Ordinary PATH / HOME | validated 19-entry canonical PATH; `/Users/fabian` |
| Privileged PATH / HOME | the same validated 19-entry PATH; `/Users/fabian` |
| Privileged worker sentinel | absent (`null`) |
| Privileged `TMPDIR` | `…/eu4-dsh/state/qualification-tmp` |
| Privileged trusted temporary write | succeeded |
| Native replay cancellation | active diagnostic host PID 5026; Stop action; host and replay supervisor disappeared; admission-closure marker `stopped-e2c934b0e2ea40e8a09f7e5c0face2d3` written |

The ordinary and privileged diagnostics are retained at
`$EU4_EVIDENCE_ROOT/qualification/dsh-1796308067731-68d8dc5d/`.

The recoverable demonstration evidence is retained: the candidate branch
`g1-demo-candidate` at repair checkpoint `4300ce95` (starting defect
`6385f907`), its knowledge note, the session logs, the qualification report,
and both admission-closure markers.

Earlier qualification receipts remain in the
[merged G.1 status record](https://github.com/HagbardCel/eu4-mac-perf/blob/d153b478/docs/status.md).

The qualified source closure is the candidate `ALLOWLIST` **plus** the trusted
validator implementation: the workload contract, loader, shared input
primitives and draw semantics (`renderer/workload.h`, `renderer/workload.mm`,
`renderer/workload_io.h`, `renderer/sha256.h`, `renderer/draw_semantics.h`), the native adapter headers and implementations
(`renderer/adapter*.h`, `renderer/adapter_*.mm`), the trusted observer
(`validation/gl_observer.mm`, `tools/capture/gl_observation.c`, `tools/capture/gl_serialize.mm` and their headers), the validator implementation in `validation/`,
`tools/process.py` (the shared process-group supervisor used by the
validator) and `tools/compare.py` with `tools/evidence.py`. The approved validator commit
identifies these sources; a change to any of them requires requalification
exactly as a change to candidate rendering code does. Documentation-only commits
leave the closure byte-identical; any change to it requires a new run and a new
row here.

## Ordered Metal execution — qualified synthetic status

This section records the ordered-Metal implementation against the corrected E2
candidate `91d0744d`. It is independently qualified within the synthetic
`ordered-resource-continuity` case at `ac709990`; the current receipt above is
authoritative. The qualification does not establish an authentic ordered frame
or intermediate Metal readback.

### Implemented and development-verified

- Ordered workloads execute over persistent resources; the single-draw form is
  the one-operation case of the same prepared resources and encoder.
- One persistent native buffer, texture, target and compiled program per
  canonical identity; one pipeline per distinct program, vertex-layout,
  attachment-format and blend/colour-mask configuration. Depth/stencil
  comparison state is a separate native object stored with the draw, so a
  comparison or mask change does not recompile the pipeline.
- Multiple programs through a derived program index keyed by canonical
  program-table index; a missing entry keeps the reconstructed-Sprite selection
  only when the original shader identities match.
- Indexed 16-/32-bit draws, GPU-ordered blit updates, per-operation immutable
  uniforms and per-operation blend, colour-mask, viewport, scissor, cull and
  front-face state.
- Seeded and clear-initialized targets, one initialization per target,
  `Load`/`Store` continuity, recorded full/partial/scissored colour clears and
  recorded depth/stencil clears. Depth-only and stencil-only clears are verified
  not to disturb the other attachment.
- Direct sampling of a rendered attachment through its one native colour
  texture. The translator emits one `eu4_target_uv` helper, recursively rewrites
  nested sampling arguments and samples each transformed coordinate once; an
  indirect, extra-argument or sampler-parameter form is refused.
- Bounded depth/stencil: `Depth32Float` and combined
  `Depth32Float_Stencil8`, comparison and stencil-operation mapping, stencil
  comparison and write masks, clamped 8-bit stencil reference, and depth writes
  only with depth testing enabled. The visible development fixture separates
  comparison-mask, write-mask, depth-only-clear, stencil-only-clear and
  target-switch consequences; omitting either recorded clear, or letting it
  destroy the other attachment, changes the expected pixels. Only 32-bit depth
  declarations are admitted and equivalence is established at separated values,
  not for arbitrary depth.
- RGBA8/BGRA8, RGBA16F and native BC3 sampled textures with base/max mip
  domains shifted to native level zero. A later mip with a different payload
  layout is refused rather than reinterpreted through the base format.
- Draw-local vertex-buffer binding slots: every draw gets compact slots local to
  its simultaneously bound resources, so resource identity does not enter the
  pipeline key and the global binding domain is not exhausted.
- Recorded-clear scissor admission shares the ordinary draw helper; negative and
  out-of-target rectangles are refused and zero-area rectangles are no-ops.
- Metal omission is restricted to the established seeded single-draw domain;
  ordered omission and clear-initialized omission are refused.
- The first admitted operation binds one prepared execution to one command
  buffer; a rejected index does not bind or advance, and a different command
  buffer is refused.
- Mip-chain completeness is one shared `draw_semantics.h` calculation used by
  both backends. The clear shader is compiled only when a partial colour clear
  needs it, and constituent artifacts are read once.

### Verification actually performed

| Check | Result |
| --- | --- |
| Fresh arm64 Release build | Passed, no new warnings |
| Fresh x86_64 Release build | Passed, no new warnings |
| `python3.14 -m unittest discover -s tests` | 57 tests passed, 0 skipped |
| `npm test` in `dsh/plugin` | 6 tests passed |
| Full ten-case self-test | every case `exact`; aggregate verdict `fail` by construction. Report: `$EU4_EVIDENCE_ROOT/qualification/f2-development-ac709990-r1/qualification.json`, SHA-256 `d374e2bc…` |
| Focused ordered GL/Metal self-tests | `exact` |
| Two independent ordered Metal executions | Identical raw results |
| Ordered GL omission control | Exact independent omission image; differs from the ordinary result |
| Source census | 21,910 maintained lines; F2 +2,996 over E2 18,914; combined +3,496 over the post-D2 base 18,414 |

The development-qualified source closure is `ac709990`; subsequent commits on
the branch change tests and documentation only. The synthetic
`ordered-resource-continuity` package remains unchanged and is recorded in
[docs/evidence.md](evidence.md). The ordered import record is
re-pinned to the corrected revision; the manifest, final and omission images and
all 23 reference images retain their original identities. The protected
inventory was re-verified: all 39 source and reference members match their
recorded byte counts and SHA-256 identities.

### Independent qualification receipt

The approved candidate and validator revision is
`ac709990ac9cceda182331a75fee72986a436f03`. The independent run used two
distinct clean checkouts at that revision; both HEADs were verified and both
worktrees were clean. `redevelopment` was verified at the reviewed integrated
base `b2fec46cbee1c74f26ab37386cf098d3268bc574`.

The full `validation.qualify` CLI was run from the validator checkout without
`--self-test` and without selecting an individual case. All ten mandatory cases
reported `exact` and the aggregate verdict reported `pass`. The report is
retained at
`$EU4_EVIDENCE_ROOT/qualification/f2-independent-ac709990/qualification.json`
with SHA-256
`e404803e257c0d2a622b2934b4f067fb8119209679021ec6be7027359efe7819`.

The receipt records the candidate source identities, including
`renderer/draw_semantics.h` (`165cbdc4…`), `renderer/gl/backend.c`
(`4d083f34…`), `renderer/metal/backend.mm` (`1837a48f…`) and the translator
(`da34c72a…`); the Xcode clang/clang++/ld and SDK identities; the macOS build
`26A434`; the per-case architecture, environment and executable identities; and
the retained observations. The ordered GL case retains all seven restore/post
pairs and the omission observations; the ordered Metal case retains two identical
final executions. The pinned sampled-content digests, native resource
continuity and protected reference identities all passed.

### Remaining decisions

- **Allocation.** F2 is within all three limits: implementation +2,300, tests
  +696 and total +2,996. No increase is requested.
- **No authentic full-frame claim.** The retained `menu-frame` evidence still has
  no admitted normalized ordered workload. This receipt establishes ordered
  execution and synthetic continuity qualification, not complete authentic frame
  replay.

### Remaining review items

- The BC3-unavailable branch is inspected but not experimentally exercised; the
  required native target environment has BC3 support.
- The ordered culling fixture was removed in favour of E2’s static winding
  controls; that consolidation is accepted.

## Historical static-research qualification

| Record | Value |
| --- | --- |
| Candidate commit | `22ece016fcf622562b61debb856dbb1f77e35724` |
| Validator commit | `22ece016fcf622562b61debb856dbb1f77e35724`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/static-research-22ece016/qualification.json` |
| Report SHA-256 | `9e19b63a23ee69ba0f0f75a5e620dd25178560795de0d7851ef13cfebdcac13a` |
| Verdict | `pass`, all five cases of that approved scope `exact` |
| Operator approval | Validator `22ece016fcf622562b61debb856dbb1f77e35724`, approved 2026-12-03 for that trusted source closure and five mandatory cases |

This receipt covers the static-research closure and is retained as historical
evidence. It is not the current authoritative qualification.

## Historical Metal shader translation qualification

| Record | Value |
| --- | --- |
| Candidate commit | `8caeb8b83024cba3c8aa320d8d5d882085f54150` |
| Validator commit | `8caeb8b83024cba3c8aa320d8d5d882085f54150`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/c1-final-consistency/qualification.json` |
| Report SHA-256 | `7ed3a8e3c19c467753e0d23d3f5dcde7506c3f80680b79a25abdc45eba14c68a` |
| Verdict | `pass`; `synthetic-gl`, `offscreen`, `sprite`, `translated-geometry` and `constant-buffer` all `exact` |

Every candidate-generated file consumed by the trusted validator — execution
reports, result images, GL context/attachment observations and the translated
manifest — is admitted through `tools.evidence.admitted_output_file` before
reading or hashing. The report root refuses symlinks, and validator-owned
diagnostics are created exclusively so a candidate-created destination cannot
be followed or overwritten. The report records the translator runtime-input
closure; no `/opt/homebrew` root, home directory or protected evidence root is
admitted.

Earlier successful reports at `dea82dd5`, `7458646b` and `a86542c4` are
retained as historical evidence at their respective paths and were not
overwritten.

The operator approved validator revision
`8caeb8b83024cba3c8aa320d8d5d882085f54150` on 2026-12-03 for the documented
five-case scope, including the synthetic translated-geometry case, and approved
the phase-specific combined maintained-source increase of +2,250 LOC against
`2a1b5b7d` (9,498 maintained LOC). The overall 29,500-LOC repository objective
is unchanged.

## Acceptance workflow

Two commands, in this order:

1. `python3.14 -m unittest discover -s tests` — the development behavioural
   regression suite. It does not run the mandatory qualification.
2. One full independent qualification from a clean candidate checkout and a
   distinct, clean, explicitly approved validator checkout (see README). This is
   the only authoritative scientific acceptance run.

## Implemented capabilities

| Capability | Implementation | Qualification scope |
| --- | --- | --- |
| Typed rendering workload | `renderer/workload.h`, `renderer/workload.mm`, `renderer/draw_semantics.h` | Canonical single-draw and ordered `draw`/`clear`/`buffer_update` operations over persistent resource tables, with explicit attachment initialization. Buffers, indexed ranges, constant bindings, uniform extents and texture representations are structurally validated once by `eu4_workload_validate()`; backend admission decides execution. The format and ordered contract are documented in [docs/workload.md](workload.md). |
| Context, submission, readback | `renderer/adapter_gl.mm`, `renderer/adapter_metal.mm` | One implementation shared by development replay, the trusted hosts and the direct-native control; qualification compiles it from the validator revision. |
| Development replay | `validation/host.mm` (one source, one backend per build) | The development hosts are the trusted hosts, so there is one execution path; the OpenGL host uses the trusted observer for rendering and provides a context-free workload admission mode, and both backends accept an explicit `omit` mode that prepares real resources and skips the draw. |
| Direct native input | `tests/direct_workload.mm` | Builds the typed workload in memory without the serialized loader, exercises the native validator's structural controls on shallow copies, and must render the same bytes as the serialized execution of the same fixture. |
| Faithful OpenGL execution | `renderer/gl/backend.c` | The selected draws below. Preparation uploads one GL buffer per workload buffer resource and one GL texture per canonical texture resource; ordered execution prepares persistent resources once and applies draw, clear and buffer-update operations in workload order in one context. Indexed draws, compressed/BC3 and RGBA16F sampling, seed and clear initialization and ordered operations are executed; instanced draws, integer and instance-rate attributes, non-float or matrix uniforms and unsupported texture/state forms are refused at admission. |
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/backend.h`, `renderer/metal/shaders.metal` | One typed program/resource-preparation/draw path for the reconstructed Sprite program and supplied translated programs, covering single-draw and persistent ordered execution, bounded indexed draws, depth/stencil and BC3/RGBA16F sampling. Scientific details, admitted state and refusals are authoritative in [Metal execution](knowledge/renderer/metal.md) and [ordered execution](knowledge/renderer/ordered_execution.md). |
| Bounded shader translation | `tools/shader_translate.py` | GLSL 1.20 subset (scalar or `vec2`/`vec3`/`vec4` attributes and varyings, ordinary floating-point scalar/vector uniforms and literal one-dimensional float arrays, one `gl_FragColor`, one or more `sampler2D` bindings on captured units, self-contained preprocessing) validated as original GLSL 1.20, preprocessed by the same compiler and then compiled through glslang and SPIRV-Cross. Captured attribute locations and widths, one program-wide varying assignment, captured sampler units, one canonical captured array name, a collision-free fragment-output and uniform-block name, and the OpenGL-to-Metal clip-depth conversion are preserved. External includes, other extensions and surviving unsupported directives are refused; active explicit-LOD, projection, depth-comparison, fetch and gather operations are refused from the generated SPIR-V rather than from unreachable text. Coordinate/orientation built-ins, derivative operations, matrices and non-float uniforms are refused. Sampled units are limited to the Metal sampler domain 0–15. It writes a separate derived artifact (format 2) and never amends the workload. Independently qualified for the mandatory synthetic translated-geometry and translated-bindings workloads and for `offscreen-metal-translated` within the current eight-case scope. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/` | Ten declared mandatory cases, including the admitted `offscreen-isolated-capture` OpenGL execution, `offscreen-metal-translated`, and the two ordered continuity cases; confined compilation and execution, retained observations, independent Metal draw-omission control. The independent F2 receipt at `ac709990` reports all ten mandatory cases `exact` and aggregate `pass`. |
| Native single-draw observation | `tools/capture/gl_observation.c`, `tools/capture/gl_serialize.mm` | Implemented. The trusted observer and synthetic acquisition project the same serialized descriptors. Qualification compares applicable state against the pinned input and checks process-local identities across each submission. Observation can lack attachment initialization. |
| Original-process interception | `tools/capture/gl_interpose.mm` | One prepared request, bounded selection, one-shot claim, exactly-once forwarding, executable/library identity and one directory-descriptor writer. Demonstrated with an injected x86-64 synthetic fixture and, on 2026-12-03, with the pinned original executable: one complete authentic transaction at caller `0xed7ba9`. The isolated BetterDisplay acquisition is published in protected evidence and independently qualified as `offscreen-isolated-capture`; the earlier direct launch remains development evidence. |
| Capture preparation, verification and staging | `tools/capture.py` | The witness binds process, active counts, attachment continuity, the canonical replay workload and the post-draw observation. Raw verification checks integrity and the supported acquisition scope; original-EU4 admission additionally requires a matched main executable image and a valid nonzero image base, and validates a selected caller when present. Staging consumes the same verified request and observation bytes, requires the authentic tier and an explicit caller selector, enforces the native acquisition layout, refuses control-artifact aliases, copies the canonical input unchanged, separates the validator-only post-draw reference and writes an import record marked unverified. The isolated BetterDisplay acquisition is published in protected evidence and independently qualified; the earlier direct launch remains development evidence with unverified display isolation. Exact development replay remains the reusable check for retained inputs. |
| Static Ghidra research | `tools/research.py`, `tools/ghidra/QueryProgram.java` | Read-only on-demand queries against the persistent project for the pinned executable: exact symbol/RVA resolution, function identity and body ranges, decompilation, disassembly, callers, callees, static address inspection, xrefs and P-code. Ghidra records imported-program identity, not every database byte. |
| Bounded native DSH integration | `dsh/` | One pinned DSH plugin exposes `eu4_research`, `eu4_replay`, `eu4_compare` and `eu4_qualify` over the existing Python CLIs; DSH owns model interaction, `/goal` continuation and sessions. The launcher binds one clean linked candidate, an approved validator revision, trusted environment and evidence root, excludes candidate/integration/temporary-storage overlap, holds lifetime home/worktree locks and fixes an absolute 1–120 minute deadline. The settled end-of-round checkpoint is the only automatic Git mutation; qualification consumes that SHA. The implemented native integration was demonstrated at G.1. Model paths are admitted inside the candidate workspace. |

For active stencil testing, qualification compares the reference clamped to
the attachment precision and the comparison and write masks in the available
bit planes. The comparison remains exact. [OpenGL stencil tests and masks](https://registry.khronos.org/OpenGL/specs/gl/glspec20.pdf)

## Development observations of this revision

These are development differentials produced by the behavioural suite; they are
not independent qualification and carry no aggregate verdict. The semantic
reference is the reconstructed OpenGL execution of the same workload.

| Control | Result |
| --- | --- |
| changed original fragment source with a comment-separated expression | exact; correct token separation and a collision-free output name both observable |
| asymmetric geometry with sparse attribute locations, two varying streams declared in different order, negative original clip depth, and split/interleaved buffer layouts | exact expected image; one GL reference and byte-identical Metal layouts |
| four seed layouts/origins (RGBA8/BGRA8 × lower/upper) | exact against the canonical reference, including a partially painted target |
| 2 × 2 sampled texture at captured unit 3 | exact expected image; each texel forms one uniform 2 × 2 quadrant; incompatible element type and missing captured sampler state refused |
| combined controls: four ordinary uniform widths, vertex-only, fragment-only and shared-stage uniforms, two non-contiguous sampled units 3 and 7, texture orientation and alpha preservation | exact expected image in OpenGL and Metal; derived offsets 0/16/32/48 and stage masks 2/3/1/2 |
| same translated artifact with only `Alpha` changed from 0.5 to 0.25 | exact; only alpha bytes change, no retranslation |
| same translated artifact with unit 7 rebound to the unit 3 texture identity | exact; one image identity is shared and each unit keeps its sampler state |
| shifted uniform offset, duplicate member, zero stage mask, changed sampler unit, or a different explicit MSL buffer binding with a refreshed digest | refused before execution |
| uniform metadata stage scope inconsistent with the compiled vertex executable | refused by reflection admission |
| rehashed MSL with a changed reflected uniform type | refused by reflection admission |
| rehashed MSL with an unexpected `_mExtra_pad` floating-point member | refused; only validated byte-array padding is admitted |
| rehashed fragment MSL that no longer samples the second declared unit | refused; declared sampler completeness is checked in both directions |
| distinct per-unit sampler state (unit 3 clamps, unit 7 repeats) with a vertex-stage UVScale change | exact expected image in OpenGL and Metal |
| uniform declared in a stage that never reads it | exact expected image; the translator derives a fragment-only stage mask and emits no vertex block, and the derived block is still required where referenced |
| cross-supplied program artifacts | refused before execution |
| tampered MSL digest or attribute linkage | refused before execution |
| explicit shader buffer at a prepared vertex index | refused as an explicit argument |
| translated sampler unit 16 | refused by translator admission |
| duplicate Python resource identity | refused by the shared Python resource reader |
| translated program with the recorded cull assumption | applies its own captured cull state; the Sprite exception is not inherited, and an unrepresentable cull face is refused |
| translated uniform array (`Alpha`, `Palette[9]`, `Tail`) | exact expected image; offsets 0/16/160, 176-byte extent, dynamic element selection, element 8 change reuses the artifact, and captured/derived/reflected extent and type controls are refused |
| authentic offscreen translation and Metal execution | exact original EU4 reference (0 / 482,112); repeatable and omission-preserving |
| translated program with missing captured render state | refused; unobserved state is not defaulted |

The authenticated Sprite and `offscreen-metal-translated` workloads are the
independently qualified Metal workloads with original EU4 authority. The
translated-geometry case is a synthetic differential observation
against the mathematically specified pinned reference corroborated by
reconstructed OpenGL execution, not an EU4 capture.

### Authentic acquisitions with the maintained recorder

Two bounded, operator-authorized runs on 2026-12-03 executed the pinned x86-64
original under Rosetta through the maintained interposer and shared observer.

The first run (acquisition revision `0147cbdf`) used a direct launch, not the
BetterDisplay background procedure; display isolation is unverified for it. It
remains retained development evidence and was revalidated exactly against the
integrated implementation after the rebase.

The second run (acquisition revision `f8854040`) used the prepared BetterDisplay
procedure: `EU4 Test` display, explicit focus guard, inherited launch lease,
continuous placement/activation monitoring and identity-checked cleanup. It
completed in 19.89 s, placed the window within `EU4 Test`, observed no
activation, terminated cleanly, and left settings unchanged. Its canonical
workload (`4ca5a49d…`), seed (`e139eeac…`) and authentic reference
(`c1ea2b48…`) were admitted as `original-eu4`; replay is exact at
0/482,112 pixels including alpha, with a 482,112-pixel draw contribution. This
acquisition is independently qualified as the `offscreen-isolated-capture` case.

Both runs selected texture 447 level 0, RGBA8, 864 × 558, without depth or
stencil, at caller `0xed7ba9` with one `glDrawArrays(5, 0, 4)` submission and
legacy profile `4096`. No synthetic record was relabelled as authentic.

## Scientific results of the qualified revision

| Case | Evidence tier | Extent | Exact result | Draw contribution |
| --- | --- | --- | --- | --- |
| Synthetic OpenGL | Synthetic fixture | 4 × 4 | 0 / 16 pixels differ | 16 pixels |
| EU4 offscreen OpenGL | Original EU4 | 864 × 558 | 0 / 482,112 pixels differ | 482,112 pixels |
| EU4 Sprite Metal | Original EU4 | 1728 × 1117 | 0 / 1,930,176 pixels differ | 157,254 pixels |
| Translated Metal geometry | Synthetic fixture | 4 × 4 | 0 / 16 pixels differ | 8 pixels |
| Translated Metal bindings | Synthetic fixture | 4 × 4 | 0 / 16 pixels differ | 16 pixels |
| EU4 isolated offscreen OpenGL | Original EU4 | 864 × 558 | 0 / 482,112 pixels differ | 482,112 pixels |
| EU4 isolated offscreen Metal (translated) | Original EU4 | 864 × 558 | 0 / 482,112 pixels differ | 482,112 pixels |
| `_GfxSetConstantBuffer` | Emulated original | 414 rows | 414 match, 0 failures | |

Each OpenGL draw submitted once and each omission submitted zero times.
Seed restoration and omission preservation were exact in both cases. Omission
differed from the reference at precisely the draw contribution shown above.
Applicable restored state and process-local attachment continuity passed. The
candidate readback matched the trusted post-draw observation byte for byte in
draw and omission. Each Metal case produced identical bytes in both executions.

Applicable scope:

- The authentic OpenGL claim covers the observed attachment only (texture 447
  level 0, RGBA8, 864 × 558, no depth or stencil attachment), the recorded legacy
  CGL profile, the recorded macOS build and exactly one submitted draw.
- The Metal claim covers the seeded isolated Sprite draw on the captured
  pre-draw image; it is not live-frame equivalence.
- The engine-function claim is emulated-original, not 414 native EU4
  executions; the historical capture-time reference validator was not
  reimplemented.
- The reconstructed initial colour keeps its recorded RGBA8 byte order; the
  historical candidate compared against a red/blue-swapped copy of the
  reference instead. Rendered colours are identical and the original
  observation identity is preserved.

## Representable capability boundaries

These are valid common-contract inputs. A backend that cannot execute one
returns `EU4_UNSUPPORTED` with a reason; none is approximated or silently
ignored.

| Capability | Representation | Current execution |
| --- | --- | --- |
| Indexed draws | 8/16/32-bit indices, byte offset, signed base vertex, effective range validated once | OpenGL and Metal execute bounded 16/32-bit indexed draws; `GL_UNSIGNED_BYTE` indices and a nonzero base vertex remain refused. |
| Instanced draws | `instance_count`, divisors, instance-rate attribute extents | Both backends refuse |
| Integer attributes | `integer` flag and GL integer types | Both backends refuse |
| Compressed BC3 / RGBA16F sampled textures | Levels, block/row extents and payload sizes validated | OpenGL and Metal execute both natively within the admitted bounded scope; BC3 requires device support. The observed level set and lossless RGBA16F payload are recorded. |
| Clear and existing attachment initialization | Explicit finite clear values, or initialization intent with no CPU bytes | OpenGL executes `seed` and `clear` (recorded clears included); `existing` is refused in both backends because partial writes are not treated as initialization. |
| Non-float, matrix and array uniforms | Scalar family, rows, columns, elements and one extent calculation; matrices are float-only with at least two rows | OpenGL refuses non-float and matrix uniforms at admission and executes float scalar/vector arrays; translated Metal executes ordinary float scalar/vector uniforms and one-dimensional float arrays and refuses the other scalar families and matrices |
| Multiple vertex streams | Per-attribute buffer identities and strides | OpenGL and Metal both support; Metal uploads each captured buffer resource once and binds a layout per effective stride |
| Multiple constant bindings | Stage-scoped binding array | Metal refuses beyond the reconstructed Sprite binding |

## Static research acceptance

Executed 2026-12-03 at research revision
`653a675883e44c93a7d86c45f4164ff9e1779548` against the persistent `-dsh`
project replica, with `GHIDRA_INSTALL=/Users/fabian/ghidra_12.2_PUBLIC` and the
pinned [docs/knowledge/target.json](knowledge/target.json). The project was
opened with `-noanalysis -readOnly`; EU4 was not launched and the executable was
not modified.

| Check | Result |
| --- | --- |
| Resolve `_GfxSetConstantBuffer` by name and RVA | `present`, both `0x15ec36a` |
| Function inspection | body `[0x15ec36a,0x15ec3b5)`, ABI hypothesis returned |
| Disassembly | 21 instructions exactly tile the pinned window |
| Instruction-window digest | `8e5f94bf…32943`, matches `target.json` |
| Decompilation | `success`, 570 characters |
| Callers | 39 distinct functions and 62 direct call sites; RVA set equals the retained census |
| Callees of `_GfxDraw` | 11, including `_glDrawArrays` |
| `_GfxDraw` disassembly | 106 instructions; 50/50/6 pages concatenate exactly |
| Static address at entry | instruction start, initialized `static_image`; first 16 bytes `554889e5…4141` match the window |
| Interior address `0x15ec36c` | containing instruction starts at `0x15ec36b` |
| Cross-references to entry | 64 references, including 62 code calls from 39 callers |
| P-code at entry | 3 operations with address space, offset and size |
| Ambiguous function `Render` | `ambiguous`, `match_count` 33, no operation payload |
| Nonexistent function | `absent`, no match payload |
| Unmapped address `0x1000000000` | `unmapped`, no fabricated value |
| Program identity | SHA-256 `b3d38876…141d`, image base `0x100000000`, program `eu4`, Ghidra `12.2` |
| Project integrity | before/after content digests; no added, removed or changed files |

Retained observations:
`$EU4_EVIDENCE_ROOT/research/653a675883e44c93a7d86c45f4164ff9e1779548/` —
19 `query.json` records plus `summary.json`
(SHA-256 `6dc49969d274db5ed655851ba01339fb6afa68c7c8d0b835f6fb6f2a373e2034`).
The summary carries the SHA-256 of every retained query artifact. The metadata
recording is `$EU4_EVIDENCE_ROOT/original/ghidra_project.json`
(SHA-256 `266fdf32159273e19fd5c5b1ece7734b0c620fe53d32bcd6b0c4ff62715fb578`).

The on-demand Ghidra query returns 39 distinct calling functions and 62 direct
internal call sites, matching the
[caller census](knowledge/functions/_GfxSetConstantBuffer/caller-census.md)
(39 distinct functions across 62 direct internal call sites); the RVA sets were
compared and are equal. This does not establish completeness for indirect calls
or equivalence of tail-transfer analysis.

Limitations: decompiled C and recovered prototypes are Ghidra hypotheses, not
original source; Ghidra's recorded digest does not authenticate every database
byte; the caller and callee sets omit indirect control flow; and static
inspection cannot recover pointers populated at runtime. The decompiled
`_GfxSetConstantBuffer` body agrees with the reviewed contract (21 instructions,
three writes relative to `*RDI`, `R9D == -1` length path).

The historical qualification at `22ece016` covered the static-research closure.
It is retained as evidence and is not the current authority; the current
authoritative receipt is recorded at the top of this document.

## Backend-specific refusals

Refused with a precise unsupported result, never approximated:

- sRGB targets, polygon offset, alpha test, logic operations, depth and stencil
  testing in the Metal backend
- an unrepresentable Metal cull face (`GL_FRONT_AND_BACK`) or winding; the
  reconstructed Sprite path keeps its pinned "culling disabled" assumption,
  while a translated program applies its captured admitted cull state
- seed images whose declared layout or origin a backend cannot represent
- scissor rectangles outside the Metal target domain (negative or clipped GL
  scissor state remains valid input)
- GL_CLAMP, sampled-texture settings the Metal backend ignores, constant blocks
  shorter than the reconstructed program's 96-byte prefix
- translated GLSL outside the documented subset, including external includes,
  other extensions, surviving unsupported preprocessor directives,
  matrix/integer/boolean uniform declarations, executable explicit-LOD or
  projective/depth-comparison/fetch/gather sampling, or multiple fragment
  outputs
- translated sampler declarations that do not match captured sampler names and
  units, translated programs supplied with captured state they do not consume
  or omitting state they require, a sampler unit without captured sampler
  state, and ordinary-uniform layouts that do not match the captured interface

## Known limitations

- Translated Metal execution requires captured GL render state; a workload
  without it is refused rather than defaulted. The identity-bound reconstructed
  Sprite program keeps its separately qualified fixed contract, whose capture
  predates the GL-only extras.
- The trusted observer records raw context-local GL object names for resource observations; qualification replaces them with canonical sharing labels (zero explicit as unbound) before exact comparison, so native labels never become semantic identities. The trusted observer and the candidate backend share an address space. The
  worker fence and the distinct validator checkout establish practical
  independence, not protection against arbitrary malicious code.
- For this pinned isolated Sprite workload, rendering with culling disabled
  reproduces the captured reference exactly. The original cull mode remains
  unknown. Equivalence is not established for changed geometry or state. The
  workload records this assumption explicitly and the qualification report
  repeats it as one descriptive field. Translated programs do not inherit it.
- The qualified legacy CGL context does not dither its 8-bit RGBA8 colour
  target: enabling and disabling `GL_DITHER` produced byte-identical output for
  non-representable fragment values. Metal therefore renders the same values
  without a dither stage instead of refusing the captured flag.
- The OpenGL backend's depth and stencil seeds are the captured clear values,
  not arbitrary pre-draw contents; non-uniform observations remain unsupported.
- Prepared backend resources are associated with the validated workload object
  that produced them. Callers must keep that workload immutable until release;
  preparation is not yet split into independently reusable attachments,
  geometry, textures and pipelines.
- Attachment contents can be seeded or cleared in both backends; reuse from an
  existing backend resource (`existing`) is refused because partial writes are
  not treated as initialization.
- Ordered multi-operation workloads are implemented and independently qualified
  in OpenGL and Metal within the synthetic case; see the current receipt and
  [ordered execution](knowledge/renderer/ordered_execution.md). Resource-lifetime
  reuse and externally owned render targets are not implemented.
- Translated shader execution is independently qualified for the pinned
  synthetic translated-geometry and translated-bindings workloads. The
  authentic offscreen program now translates automatically and matches the
  original EU4 reference exactly in development, including the newly admitted
  `offscreen-isolated-capture` acquisition; it is not yet independently
  qualified. That acquisition is the authoritative second workload for both
  OpenGL and automatically translated Metal.
- The derived uniform block uses Metal buffer index 30 and one 16-byte slot per
  element; member offsets are cumulative over the preceding extents. A
  translated program whose vertex-stage uniform block occupies the last index
  leaves no index for a vertex-fetch layout and is refused explicitly; there is
  no silent collision.
- The translator is bounded: multiple render targets, vertex-stage sampling,
  matrix/integer/boolean uniforms, cube/array textures, geometry and compute
  stages, external includes, other extensions, executable explicit-LOD or
  projective/depth-comparison/fetch/gather sampling, and unknown engine macros
  are refused rather than approximated. Ordinary float scalar/vector uniforms,
  literal one-dimensional float arrays up to the capture-domain bound and
  multiple fragment `sampler2D` bindings are supported. Inactive declared
  uniforms never enter the executable interface.
- Sampled-texture orientation has been established in development for the
  nonuniform 2 × 2 nearest-sampled texture control. Other texture
  transformations and broader sampling configurations are not independently
  qualified. The reconstructed Sprite path retains its separately qualified
  behaviour.
- Native capture requires the recorded legacy CGL profile and is limited to one non-indexed triangle/strip/fan draw, filled polygons, one single-sample RGBA8 colour attachment at level 0 without depth or stencil, 2D RGBA8 sampled textures at level 0, float-vector uniforms, buffer-backed float attributes and identity pixel transfer. Unsupported attachment, texture, attribute, uniform, sampler-object, blend-constant, clip-plane, polygon-rasterization and pixel-transfer state is refused.
- Observation consumes pending GL errors through `glGetError()`; a pre-existing, draw-induced or observation-induced error invalidates the record. Universal transparency is not claimed.
- Authentic selected-draw acquisition through the maintained native recorder has been demonstrated for the pinned original executable and the documented bounded capture domain. Exact development replay is established. The isolated acquisition is admitted and independently qualified. A raw capture directory is an acquisition package that retains both candidate input and the protected post-draw reference, so it is unsuitable for direct candidate qualification. Complete-frame acquisition, general live engine integration and autonomous live acquisition remain unimplemented.
- The general shader translator, live engine adapters, multi-frame replay and
  profiling are not implemented. The automatically translated authentic Metal
  case is independently qualified at `a8cce65c`.
- Bounded native DSH integration is implemented and its plugin activates. A
  native two-round defect-repair and qualification session completed on
  2026-12-03; the controlled demonstration is recorded above, including
  operator cancellation and fixed-deadline expiry with an active foreground
  worker. Runtime environment and protected temporary-storage controls are now
  demonstrated; the comprehensive genuine 120-minute task is deferred to final
  redevelopment-wide acceptance. Process-group cancellation and deadline
  admission are covered by real subprocess tests, and the full independent
  qualification above ran through the integration's trusted closure. The dedicated profile was booted against a
  clean candidate and validator; a five-minute window wrote its admission-closure
  stop marker at the fixed deadline. A second launcher for the same active
  candidate was refused while both the home and worktree-metadata locks were
  held by the running DSH process across `exec`. The marker records admission
  closure, not proved worker termination. Static research reports
  `status: unavailable` when the host has no Java runtime; that is a capability
  result, not a tool crash.
- The integration is offline only. It exposes no live capture, launch,
  profiling, delegation or automatic promotion. `workspace-write` confines
  writes, not reads, so it is practical containment for cooperative scientific
  development rather than protection against arbitrary malicious code.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Static Ghidra research | implemented for the read-only query scope above; corpus export, custom databases, graph analysis and whole-program decompilation remain unimplemented |
| General shader translation | bounded subset implemented, including preprocessing, ordinary float scalar/vector uniforms, bounded float uniform arrays and multiple sampled textures; all ten mandatory cases, including automatically translated authentic Metal, independently qualified at `ac709990`. Broader GLSL semantics remain unqualified |
| Multi-operation rendering and resource lifetimes | ordered OpenGL and Metal execution implemented; persistent resource lifetimes implemented; both ordered cases independently qualified at `ac709990` |
| Complete menu-frame replay | not implemented |
| Native observation and capture | bounded isolated-draw acquisition implemented; authentic selected-draw acquisition demonstrated for the documented domain, exact development replay established, isolated BetterDisplay acquisition admitted and independently qualified; complete-frame acquisition, general live integration and autonomous live acquisition remain unimplemented |
| Live engine adapters over this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Bounded native autonomous development | integration, four scientific tools, fixed deadline, cancellation, Git checkpoints and qualification invocation implemented; a native two-round defect-repair and independent qualification completed on 2026-12-03, with operator cancellation, fixed-deadline expiry and runtime environment/temporary-storage isolation demonstrated. The comprehensive genuine 120-minute task is deferred to final redevelopment-wide acceptance |
