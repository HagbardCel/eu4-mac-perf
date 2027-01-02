# Status history

Historical phase logs, corrective passes, and archived acceptance records. See [status.md](status.md#migration-orientation) for the current migration orientation.

## Window 4 integration, C1–C5 fixes, and Option 2 tooling (V1, T1, T3) (2026-12-21)

Integrated autonomous DSH Window 4 on `eu4-mac-perf-link8-next/workspace`
(`7e828c1..d524f42`, `session-2eb94286-87f1-4b5a-aea3-de1697a40e71`, launch
`720e0a3ea4f443668e85536ebebecbff`, 3 rounds, clean settlement, 0 operational
failures, 28/28 live acquisitions `restored: true`) onto `redevelopment`,
together with candidate fixes C1–C5 and operator-approved Option 2 packages
V1, T1, and T3 (permanent harness ceiling raised `58,460 → 58,600 LOC`).

- **Migration progress integrated (`7e828c1..d524f42` + C1–C5 fixes):**
  Exclusive Metal expanded from 36 → 39 replacements (22 guards remaining; 24 GL
  live sites; 25 `LIVE_CONTRACTS`), completing O/G/M `exact` for
  `_GfxSetIndexBuffer` (`px27plss`/`1wm9sgac` ↔ `4dfiqzs2`),
  `_GfxCreateRenderTargetTexture` `fmt=9` inv 37 (`lva3t90e`/`265sn2yk` ↔
  `l8k80fcd`), `_GfxDrawIndexed` terrain inv 1 (`col1q1fw` ↔ `ny62_lca` ↔
  `bp0ffhmv`), and O/G `exact` for `_GfxResolve` (`158mdvww` ↔ `9ws9kz71`; M
  trace `eggiy7cn` timed out). Added dynamic `flip_v_mask` oriented shader
  variants with `sampler2D` parameter propagation, empirically verified
  linear-minification anisotropy, and `_GfxResolve` Metal blit support.
  Exclusive Metal capture `dsh-metal-b1h6cvg2/metal-live` reached **897,948
  operations** (~35 FPS, 28.6 ms/frame) into the main menu until the 120 s
  deadline (0 GL traps, 0 prohibited GL, 0 invariant failures), with two open
  caveats: `gfx_init_metal.cpp` leaves `caps[7..10]=0` (causing EU4 to write
  `draw_trees=no` and skip `_GfxDrawIndexedInstanced`), and
  `checkpoint-present.bgra` captures only Frame 0 (`c668b054...`).
- **Candidate fixes applied before integration (C1–C5, `ΔH = 0`):**
  - **C1:** Moved `GfxRetainedUniforms` onto `ShaderRecord` so flip-V program
    variants of the same GL shader share latest uploaded uniforms instead of
    reading stale or missing per-variant snapshots, with foreign-index refusal
    and `live_host.mm` controls.
  - **C2:** Hardened `metal_incremental_resolve_texture` (`backend.mm`) to
    validate live target-backed destination (`owner >= 0`), single-sample
    storage, full-height extent (`height == source.height == destination.height`),
    and command-buffer binding (`check_command_buffer` + `bind_command_buffer`)
    **before** encoding `MTLBlitCommandEncoder` (fixing a real bug where
    resolving on a fresh command buffer failed `metal_incremental_complete`).
  - **C3:** Rejected `OrientationScope::Cube` inside `sampler_positions`
    overload matching and tracked generated `bool_names` uniqueness in
    `renderer/metal/shader_translate.mm`, with cube-overload refusal control.
  - **C4:** Added `ResolveContractTests` to `tests/test_trace.py`, tightened
    `compare_resolve` to require non-null `rdi` handles, and added positive +
    6 negative `_GfxResolve` controls to `validation/live_host.mm`.
  - **C5:** Corrected misplaced/stale entries in `docs/knowledge/renderer/live-seams.md`.
- **Operator-approved Option 2 packages (V1, T1, T3):**
  - **V1:** Restored coherent `(kGfxDrawMaxUniformVec4s + 1)` E1-S01
    over-capacity payload in `validation/host.mm` and updated
    `TYPED_FIXTURE_SOURCES["validation/host.mm"]` in `validation/qualify.py`
    to `30893ca4c56db74ee74028952a48954ba045abd82aafef133e9096cab5b3be1c`.
  - **T1:** Added direct `E8 rel32` callsite-gated `caller_rva` breakpoints in
    `tools/trace/function_trace.py` (with non-`E8` fallback and real LLDB
    original/candidate + unit controls in `tests/test_trace.py`).
  - **T3:** Compacted consecutive identical steady-state `window_probes` in
    `tools/original_process.py::_probe_loop` (preserving all 0.25 s placement
    enforcement, transitions, latest sample, and `window_probe_count`), with
    compaction and verification controls in `tests/test_capture.py`.
- **Independent qualification:** Integrated revision
  `173b0e75745f2aba5cd80c4210949be524f6bb00` passed 14/14 mandatory cases
  `exact` (`verdict: "pass"`, `independent: true`, `focused: false`) under
  refreshed clean validator `eu4-validator-173b0e75` (`173b0e75`, receipt
  `/Users/fabian/eu4-science/qualification/val-173b0e75-clean/qualification.json`,
  SHA-256 `0c45c5e3d16436d52a98a31d71d5e419dfd7ec2d3c892993ddab16c7606b770d`).

## Windows 1–3 integration and harness hardening (2026-12-20)

Integrated three consecutive 120-minute autonomous DSH windows on
`eu4-mac-perf-link8-next/workspace` (`cffeedc7..9fdd0823`: sessions
`session-fa63eb3f`, `session-0188a253`, `session-368687c6`; launch records
`26f3aa1f`, `62b06a0b`, `1a75927d`) onto `redevelopment`, together with
post-audit candidate bug fixes, operator-approved Option C1 comparator
exactness/tightening, and operator-approved Package A+B harness tooling fixes
(T1–T4).

- **Migration progress integrated (`cffeedc7..9fdd0823` + 4 code fixes):**
  Exclusive Metal expanded from 28 → 36 replacements (25 guards remaining) and
  advanced from 2 ops to **13,288 ops** (`dsh-metal-xghd5g4u/metal-live`,
  0 GL traps, 0 prohibited GL, Frame-0 `checkpoint-present.bgra` exact vs
  `dsh-capture-jl8vap8q`), covering BC1/BC3/L8/mipmapped textures, vertex/index
  buffer updates, `_GfxBeginScene`, `_GfxDestroyShader`, `_GfxSetBlendState`,
  `_GfxCreateRenderTargetTexture` (RGBA8/R32F/RGB8-as-RGBA8 `fmt=9`),
  `_GfxSetRenderTarget`, offscreen `_GfxClear`, `_GfxSetRasterizerState`,
  offscreen/Sprite/font `_GfxDraw`, `_GfxClearTexture` (including FBO/RBO
  teardown), `_GfxUpdateTexture`, and `_GfxSetIndexBuffer` O/G (`px27plss` ↔
  `1wm9sgac` `exact`). Four candidate bugs were fixed before integration:
  `eu4_metal_live_update_texture` header readability check extended from `0x28`
  to `0x38`; `eu4_metal_live_update_index_buffer` now checks adapter
  registration before the zero-identity no-op so 0-based `ib_index == 0` is
  never silently dropped; `gfx_clear_translate` now rejects `flags == 0` and
  negative scissor origins (`x < 0 || y < 0`); and Round-9 `shader_translate.mm`
  verbose attribute debug scaffolding was removed.
- **Option C1 comparator exactness & tightening (operator-approved 2026-12-20):**
  Preserves GL↔GL byte-exactness while declaring explicit `excluded_offsets` on
  cross-Metal backend-local resource IDs (`compare_initialize_texture`,
  `compare_create_index_buffer`, `compare_clear_texture`,
  `compare_set_index_buffer`, `compare_update_texture`,
  `compare_create_render_target_texture`). Tightened
  `compare_set_rasterizer_state` to compare all 21 defined
  `SRasterizerDescription` bytes (`0x10..0x18`, `0x1c..0x29`) while reporting
  only the five C++ padding offsets (`0x19..0x1b, 0x2a..0x2b`) in
  `excluded_offsets`, tightened `compare_clear` to refuse non-null colour
  pointers lacking a captured `color` region (`incomplete`), and tightened
  `compare_update_texture` to enforce exact GL↔GL texture names. Verified all
  9 retained W3 trace pairs (`raster`, `clear`, `updtex`, `inittex`) plus
  `_GfxSetIndexBuffer` (`px27plss` ↔ `1wm9sgac`) compare `exact`.
- **Package A+B harness tooling fixes (T1–T4, operator-approved 2026-12-20,
  ceiling raised 58,270 → 58,460 LOC):**
  - **T1:** Replaced absolute `deadline_monotonic` with relative `inner_budget`
    between `tools/original_process.py` and `tools/trace/function_trace.py`
    (fixing cross-runtime `time.monotonic()` epoch skew between Homebrew
    Python 3.14 and Apple LLDB Python) and exposed `breakpoint_hit_count` and
    `caller_match_count` in `observation.json` / `scientific`.
  - **T2:** `_wait_for_stop` now aborts immediately on unhandled Mach
    exceptions (`eStopReasonException`) and fatal crash signals
    (`SIGILL`/`SIGABRT`/`SIGFPE`/`SIGBUS`/`SIGSEGV`) instead of spinning on
    `process.Continue()`.
  - **T3:** `tools/trace.py` `resolve_dispatch` now accepts 5-byte `E9 rel32`
    patches without requiring trailing `0x90` NOP padding at byte 5.
  - **T4:** Added optional `caller_rva` (`0x`-hex text RVA) filtering to
    `eu4_trace`, `tools/trace.py`, and `tools/trace/function_trace.py`,
    recording authentic 1-based global hit indices and enforcing caller
    correspondence at admission.
- **Independent qualification & separation of reach vs equivalence:** Both raw
  candidate `9fdd0823` and integrated `redevelopment` revision
  `e7311fde05c8c4c9916356acd5d357f020045848` passed 14/14 mandatory cases
  `exact` (`verdict: "pass"`, `independent: true`, `focused: false`) under
  clean validator `eu4-validator-5e9d24c9`
  (`5e9d24c9ea16308fc6f9881d6c977d53d88ce24b`, receipt
  `/Users/fabian/eu4-science/qualification/val-e7311fde-clean-wt/qualification.json`,
  SHA-256 `b7c315ee665ef584896405e6cb6dd00921906be975e8463fd6d53d49969c101e`).
  Reach up to 13,288 ops includes capabilities whose specific branch paths
  (offscreen `_GfxClear` `0x146e986`, non-default CCW `_GfxSetRasterizerState`
  `0x146ea48`, `fmt=9` `_GfxCreateRenderTargetTexture` inv 37 M, offscreen
  renders beyond Frame 0) have M reach and host controls but remain open for
  scoped O/G/M trace or pixel comparisons; clean-HEAD re-capture after
  settlement remains open for the next window.

## Persistent candidate continuation

On December 20, 2026 the operator continued the existing isolated
`eu4-mac-perf-link8-next/workspace` on `candidate`. Maintenance commit
`cffeedc7` applied the reviewed fixes through `9582a21e`, updated instructions,
launcher and tests on top of `257427b9`. The shallow anchor stayed `4b4712ef`.
The separate `180c` experiment remains archived. Both native goals used the
same objective, live bindings and validator `5e9d24c9`. Each had 120 minutes.

| DSH launch and session prefixes | Start | Settled checkpoints | Last experimental Metal observation |
|---|---|---|---|
| `26f3aa1f`, `session-fa63eb3f` | `cffeedc7` | `50e00d18`, `9cc807c9` | `dsh-metal-yame726e` stopped at font draw filtering after 19 operations |
| `62b06a0b`, `session-0188a253` | `9cc807c9` | `03085a7d` | `dsh-metal-uewq_2cc` stopped at offscreen `_GfxClear` after 4,680 operations |

Both launch records ended `expired` under the native reserve. No intervening
change, merge or qualification occurred. The second session read the first
session's status, dossiers, capture and draw traces before investigating
anisotropy. It retained the texture, buffer and shader work, extended sampler
translation and reached offscreen render-target creation and binding. The
clear at `0x15ea552` from `0x146e986` could not resolve the 629×286 target.
Subsequent offscreen rendering and sampling remain open.

Native histories ended at `turn/end` with 722 and 819 paired tool calls.
All 52 and 59 acquisitions respectively recorded settings restoration.
Five malformed requests across both windows had no acquisition. A candidate
comparator error and a width check failure preceded the revised target
comparison. Two font draw comparisons at invocation 10 differed in vertex
count. Invocation 8 does not resolve them.

**Evidence limits.** The launch records establish the clean settlement SHAs.
The capture receipts override the pre-settlement notes calling captures clean.
Both final captures report dirty trees and unverified build associations
(`50e00d18` and `9cc807c9` respectively), zero GL traps and zero prohibited
GL calls. Their first presented images matched `dsh-capture-jl8vap8q` after GL
row reversal across 1,930,176 pixels. Later frames and the settled builds have
no such confirmation.

The unchanged integration comparator returned `exact` for all three pairs
at shader link 101 (`dsh-trace-canw3jb_`, `dsh-trace-0b4nix1t`,
`dsh-trace-zryn8jr8`). For texture initialization O/G 125 and M 124
(`dsh-trace-vl91r9ud`, `dsh-trace-8ubtne7z`, `dsh-trace-g1_z1vie`) it returned
`exact` for O/G and `divergent` for O/M and G/M. Header offset +4 holds 125
versus 124. The candidate comparator masks that identity across backends.
No change to exactness was approved. Preserve the discrepancy and establish
resource correspondence before crediting those results.

A fresh archive of `03085a7d` built for both architectures. Live-host controls
passed 299 arm64 and 303 x86_64 checks, both draw units passed and the trace
suite ran 125 tests with nine host-process skips under Seatbelt. These are
development controls. Independent acceptance remains separate.

## Corrective harness pass after the 2026-12-18 migration session (review corrected)

The reviewed autonomous session on `phase7/continuous-migration-next` reached
the shader-setter experiment and stopped after the source ceiling blocked
further work; its checkpoints and branch remain untouched. This focused harness
PR corrects the policy, tooling and verification causes. Review corrections
retained all restored independent tests and completed the role-separated
accounting, identity, extensibility, inspection and termination requirements.

- **Historical merge request.** The corrected PR measured
  `H = C = 56,021 LOC` (`ΔH = +1,631`, `ΔM = 0`). This exceeded the recorded
  harness allowance by **1,573 LOC**. The [budget reconciliation](budget.md)
  accounts for the changes by responsibility.
- **Ordinary O → G → M workflow:** standing instructions and active plans make
  O → G → M the default chronological order, permit exploratory M only for a
  recorded concrete scientific/architectural question, and keep the existing
  `_GfxSetShader` work explicitly experimental until G reconstruction and
  authentic differentials exist.
- **Identity and static resolution:** static `resolve` gives exact
  full-signature matches precedence, never transforms an explicit signature
  into a zero-argument or unspecified candidate, refuses explicitly incompatible
  corpus signatures, and reports corpus records lacking signature information
  only as potential `match: name-only` correspondence rather than exact
  identity; `function`/`decompile` do not silently select a name-only overload.
  Live canonical identity preserves explicit signatures and trailing qualifiers,
  distinguishes absent from explicit-empty parameters (`Foo` vs `Foo()`),
  normalizes one Mach-O leading underscore exactly once (observed extraction
  returns the raw LLDB spelling), and requires exact normalized replacement
  symbols. A same-base observed explicit signature can reconcile a requested
  short name; an explicitly requested signature is accepted only when
  established by a compatible explicit corpus alias (or matching observed
  explicit signature), never inferred from signature-less aliases. Any known
  explicit matching corpus alias that contradicts the request refuses even with
  a short alias present. Required unavailable or mismatched identity-corpus
  prerequisites propagate as operational errors through `eu4_trace`,
  `eu4_live_compare` and `eu4_function_compare` authentic references (exit 1
  plus DSH goal block/disarm controls), while genuine scientific identity
  mismatches remain refusals. Original admission and differential scope check
  the independently decisive entry RVA before name reconciliation, so an entry
  mismatch never consults the corpus. Direct and retained comparisons share
  the same identity checks. They use the observed original symbol when
  available and preserve word boundaries in names. Candidate-only comparisons
  check each explicit signature, including empty parameters and qualifiers,
  against a single corpus lookup at the exact entry. The authentic differential
  checks the observed identity against both the declared function and the
  selected adapter. Original PC and entry validation precede corpus lookup.
  `eu4_research resolve` also reports recorded callsite containment (`match: interior`,
  requested and actual entry) without guessing from nearby entries or
  unreliable extents. Unit controls cover overload precedence, incompatible
  qualifiers and signature-less corpus records; the retained corpus was also
  verified directly (`SShaderOpenGL::SetAll` exact, signed query `name-only`).
- **Prepared associations and evidence references:** one path resolver keeps
  evidence references strictly below research, workspace-relative references
  strictly below the candidate, and absolute references inside either root,
  rejecting symlink components, traversal and protected trees before resolving
  the closure; preparation uses its actual candidate working directory and the
  observation report is checked under research, while acquisition retains its
  operator-bound workspace/directory/digest checks. Malformed/disallowed
  references are settled `request_error` refusals with no launch/acquisition;
  missing permitted resources, digest and snapshot failures remain operational.
  Acquisition references follow the verified mode and layout. GL captures
  ignore stray Metal reports and Metal captures ignore stray GL observations.
  Traces retain the native observation and use the Metal report path from
  the effective request where applicable. Only verified candidate admissions
  supply snapshot and source references. The source-to-build association
  remains unverified. Consequential changes require fresh observations.
- **Lean live extensibility demonstrated:** one bounded GL registration table
  and one `LIVE_CONTRACTS` table reuse shared provenance, identity, invocation
  and effect comparison helpers. `_GfxCreateBlendState` (`0x15e9d11`) was added
  through the existing engine reconstruction and generic create-state
  comparator plus exported G/M replacement symbols; only the applied
  create-state comparison reports its contract exclusions, while early
  uncompared exits report none. Authentic
  `eu4_trace` acquisitions `dsh-trace-_qhjctvr` (O), `dsh-trace-eyvpfz2i`
  (G, `blend_state`) and `dsh-trace-dt6mc_u4` (M) were compared with the
  dedicated `eu4_live_compare` CLI: O/G, G/M and O/M all report `exact`, with
  only the declared padding byte `0x03` excluded. Earlier retained depth-state
  traces `dsh-trace-e9ylzhyu`/`l36xlpy_`/`ov2u3wo5` remain exact pairwise, and
  retained O/G vertex-buffer traces `dsh-trace-jzgioqvu`/`fl2bn5r7` remain
  exact; old M vertex-buffer acquisition `dsh-trace-ellpnh9l` remains
  historical/incomplete rather than restated as current evidence. These are
  scoped diagnostic live observations, not independent qualification.
- **Inspection:** `eu4_inspect` (`tools.evidence`) enumerates research
  directory metadata and applies pagination before enriching only the selected
  page with concise `function_observation` summaries derived from declared
  acquisition/request/lifecycle metadata; observation payload documents are not
  read. Symlinked research roots are refused, linked/escaping entries are not
  enriched, and oversized or malformed metadata leaves the directory listing
  intact. Pages that exceed the DSH output limit produce a correctable request
  error before truncation.
  Verified on retained authentic acquisition `dsh-trace-dt6mc_u4` through the
  existing inventory interface; no second trace-summary API, cache or duplicate
  inspection subsystem was added.
- **Bounded termination:** the existing pre-step guard refuses admission of a
  genuinely new continuation round (`admittedTurn !== turn`) when fewer than 15
  seconds remain, settles pending work through the existing flush/checkpoint
  path, disarms the goal, cancels through the existing terminal path and records
  `expired`; the same reserve is rechecked after the pre-step awaits before a
  new round is admitted, repeated pre-step execution within an already admitted
  active round is not interrupted, and the deadline timer/operator cancellation
  remain unchanged. Focused DSH integration controls demonstrate the settled
  checkpoint, terminal disposition, delayed-admission clock recheck and
  active-round re-entry. Dedicated-tool operational failures still block
  immediately through the goal service.
- **Native execution verification:** x86-64/arm64 build prerequisites are
  documented and the two architecture-specific host controls are independent
  discovery methods with explicit exit signals in failures; the redundant
  combined host discovery method was retired. The exported Metal blend-state
  entry now captures its caller return address directly in the exported frame
  (no helper wrapper), verified in O0 and Release assembly and native host
  controls. The intermittent
  x86-64 native-host signal 11 observed in retained
  `eu4-live-host-2026-12-18` diagnostics is a pre-existing
  Rosetta/CoreAnimation host failure whose root cause remains unresolved; it is
  not conclusively established as external, and no retry/suppression or code
  workaround was added. 20 quiet-host runs passed and the current x86-64
  `eu4-live-host` control passed 257 checks with 0 failures.
- **Review verification.** Both arm64 and x86-64 builds succeeded. Full Python
  discovery passed **249 tests** with Ghidra 12.2 and JDK 25 enabled, including
  both native host controls and all four emulation tests. The DSH plugin suite
  passed **30 tests**. Rechecking the retained blend and depth O/G, G/M and
  O/M pairs and the vertex-buffer O/G pair gave seven scoped exact results.
  The two retained short-name observations were admitted. These checks used
  existing acquisitions and did not perform independent qualification.

## Corrective readiness pass and PR #372 review corrections (2026-12-18)

This pass followed the first Phase 7 autonomous session (started at
`7d1ea7ce`) and four reviews of PR #372 at heads `fdc85426`, `857881e3`,
`a09a3cee` and `c4d656e5`. It changed no scientific acceptance requirement,
validator identity or migration objective.
The reviewed session's checkpoint commits `5c512bfa`, `4a72882f`, `b4a42a23`,
`6cbcf27d` and `ce6617da` remain on the original candidate branch
`phase7/continuous-migration`; they are outside this PR's ancestry. PR #372
carries selected changes from that work in `c1f81cba`; the review correction is
`1b012294` and `88e39bb8`, followed by this record.

**Verified root causes and corrections.**

- **Single settings owner and safe parsing.** The pinned GOG executable uses
  `~/Documents/Paradox Interactive/Europa Universalis IV GOG/settings.txt`.
  The live session treated the non-GOG directory as primary and the GOG
  directory as an alternate; the alternate snapshot/restore path is removed.
  Launcher preflight and preparation share one read/scan helper that reads
  fresh bytes under the lease and names the exact path in missing and malformed
  diagnostics. The scanner handles nested `min_gui`, list and inline brace
  forms, comments, CRLF, unrelated split blocks and `borderless`, rejects
  duplicate controls, invalid `borderless`, unbalanced/ambiguous brace shapes
  and hidden multiple assignments, and accepts game-normalised `borderless`
  only on the verified termination restoration path. A detected pre-launch
  conflict preserves the observed bytes and backup, records the conflict,
  leaves settlement false and refuses launch without restoring over the edit.
- **Fail-closed live settlement and request classification.** A live tool's
  exit 2 is no longer credited as settlement. Settlement requires an explicit,
  well-formed result with boolean `operational.settled === true`; a recoverable
  request refusal must also establish `not_started`, settled state and no
  retained acquisition. Empty objects, missing/malformed settlement,
  contradictory flags and worker failures produce one operational result and
  goal block through the same classifier used by `trackLive` and the caller;
  an unsettled acquisition prevents checkpointing while a settled operational
  failure preserves eligible changes exactly once. Post-launch verification and
  retention exceptions stay inside the live operation boundary as structured
  unsettled results with the acquisition path and backup preserved. Missing
  candidate request input remains correctable; missing required bindings,
  refused trusted destinations, failed launches, unavailable workers/reports,
  qualification prerequisite cases and failed argument prerequisites are
  operational. Valid scientific differences, unsupported guards, unsupported
  shader input, inconclusive emulation and dirty-checkpoint refusals remain
  distinct non-operational results. The second review completed per-tool
  non-live result contracts (rejecting empty/unrecognized results and malformed
  `operational` fields), reserved exit 2 for recognized request refusals across
  the non-live CLIs, removed the cancellation-dependent settlement shortcut,
  rejected empty/malformed replay execution reports, kept unexpected
  argument-construction and Git/qualification infrastructure failures
  operational while preserving dirty-checkpoint refusals, and made compiler
  signal/process failures unavailable. The third review separated emulator
  response admission from agent-request validation (malformed or contradictory
  Ghidra responses are unavailable; unsupported, incomplete and instruction-limit
  outcomes remain scientific; invalid requests remain correctable), made
  malformed function-host JSON/non-object output and exit-2 protocol refusals
  `HostUnavailable` while keeping non-zero candidate exits scientific, reserved
  qualification exit 2 for the validator's unknown-case selector refusal,
  returned incomplete comparisons as scientific results, validated recognized
  result vocabularies, and restored the capture-specific negative-desktop-origin
  and restoration-cancellation assertions in existing tests. It also
  consolidated duplicated request/operational error representation,
  classification/settlement helpers, result contracts and test scaffolding,
  reducing maintained source to 54,352 LOC (96 below the ceiling). The fourth
  review propagated nested Ghidra timeouts through function comparison,
  narrowed candidate/evidence path admission so unexpected filesystem errors
  remain operational while invalid or nonexistent agent inputs stay
  correctable, restored the identical-image fast path in pixel comparison, and
  added the missing aggregate-failure assertion to the capture cancellation
  control. Final maintained source is 54,390 LOC (58 below the ceiling). No
  offline fallback, replacement tooling or new orchestration layer was added.
- **One admission owner.** The duplicate tool-inventory guard is removed. The
  session guard receives the authoritative definition list from `tools.js`,
  checks live availability through `ctx.tools.executable(name, agent,
  toolSet)` and rejects unknown `eu4_*` names, unavailable definitions,
  unrelated tools, non-owners and closed rounds. Owner-scoped `job_output`,
  `job_kill` and `job_list` are admitted under the same confinement and
  admission checks as Bash; only Bash may request background execution.
- **Bounded terminal diagnostic.** The immediate operational block records the
  tool, request, concrete failure, session ID, durable checkpoint at failure,
  unresolved operational state, retained acquisition/recovery location, report
  path, launch record and session trace; the launch record's final `settled`
  SHA is distinct from the failure-time checkpoint. The unconditional
  “execution frontier unchanged” claim is removed; no transcripts,
  environment dumps or credentials are included. Operational termination blocks
  once and preserves settled work; an unsettled acquisition still prevents a
  clean checkpoint claim.
- **Provenance, development environment and guidance.** `tools/workload_view.py`
  remains byte-identical to the approved validator interface; the existing
  `tools.evidence` CLI now presents both evidence enumeration and
  `workload_view.inspect(...)` with the same candidate diagnostic/source
  metadata. `tools/shader_translate.py` treats only the confirmed absence of
  the candidate helper in the trusted translator closure as unavailable; other
  import failures propagate. Qualification skips require confirmed Seatbelt
  nesting; the trusted confinement controls run in the developer shell.
  `AGENTS.md` resolves the operational-stop/continuation conflict, reserves
  continuation for valid scientific results and correctable requests, and
  leaves candidate staging/commit/branch movement to native round
  checkpointing. Canonical requests, required selectors, experiment shape and
  the primitive/shader dossiers are aligned with tested requests and the
  admitted original observation.

**Dedicated tool verification (real mounted interfaces).** All eleven tools
were exercised through the plugin invocation path (confined tools under the
workspace-write Seatbelt profile; privileged tools with the operator-bound
configuration):

| Tool | Observed result |
| --- | --- |
| `eu4_research` | `resolve`, `decompile` and `callers` returned `present` for `_GfxSetPrimitiveType` and `_GfxSetShader` |
| `eu4_inspect` | Enumerated evidence and inspected a retained workload with diagnostic/source provenance |
| `eu4_emulate` | `_GfxSetPrimitiveType` completed in 16 original instructions with `RAX=4` and `master+8=4`, zero undeclared accesses; malformed request `invalid`; undeclared-access control `unsupported` |
| `eu4_replay` | OpenGL replay of `synthetic-gl` completed with `ok: true`; unavailable host/missing execution report are operational |
| `eu4_compare` | Exact comparison of the replay image with the reference (16/16 pixels, zero channel error) |
| `eu4_translate` | Derived Metal program artifacts produced for `synthetic-gl`; denied compiler invocation is unavailable |
| `eu4_function_compare` | `gfx_set_constant_buffer` verdict `agree` (emulated original); unavailable/identity original and missing host propagate unavailable |
| `eu4_live_compare` | `_GfxSetVertexBuffers` O/G disposition `exact` on fresh observations |
| `eu4_capture` | Authentic GL acquisition `dsh-capture-m4vy5lsz`: `complete`, `original-eu4`, settled, restoration `controlled_fields_restored`. Authorized exclusive-Metal attempt `dsh-metal-jd4nko98`: settled expected unsupported boundary `_GfxSetShader` (`0x15ebbb0`) after initialization |
| `eu4_trace` | Authentic observations `dsh-trace-mp9fgfgr` (`_GfxSetPrimitiveType`, gl), `dsh-trace-jzgioqvu` (O `_GfxSetVertexBuffers`) and `dsh-trace-fl2bn5r7` (G, gl-live), all observed and settled; invalid selectors are settled request errors; missing binding/refused destination/failed launch are operational |
| `eu4_qualify` | Approved validator `951c4e45…` at clean candidate `d4fafcd3…`: `pass`, `independent: true`, `focused: false`, all 14 mandatory cases `exact`; receipt `$EU4_EVIDENCE_ROOT/qualification/review4-d4fa/qualification.json`, SHA-256 `ba618c73cbad634b2e41e046e46b902e51102933363b05e0fffd27c6b3671548` |

**Authorized live Metal continuation check.** After the corrected regression
checks passed, the operator-authorized live-enabled harness prepared
`.build/live-prim-ret` with `python3.14 -m tools.capture prepare --metal
--prepared-programs "$EU4_EVIDENCE_ROOT/research/e3b-consolidated-association"
--out .build/live-prim-ret` and invoked `eu4_capture` with that relative request.
The admitted x86-64 snapshot executed (`dsh-metal-jd4nko98`, library SHA-256
`51648b7f…`, prepared association SHA-256 `d3e34714…`, reused). The report and
launch receipt establish exclusive initialization (`handoff_verified`,
`init_succeeded`, `context_active`), 56 events through the retained primitive
setter to the expected unsupported boundary `_GfxSetShader` (`0x15ebbb0`), final
window probes with `containment`, `display`, `foreground`, `geometry` and
`one_window` true, `isolated: true`, owned cleanup `started/terminated/reaped`
with exit 0, and settings restoration `restored: true` (`reason: restored`).
The plugin returned the settled expected-unsupported result and permitted the
next step. This establishes observed exclusive-Metal continuation only, not
general equivalence, full shader-pipeline coverage or GL-free shutdown.

**Historical receipts and evidenced recovery.** The earlier unsettled receipts
`dsh-capture-snd7m362` and `dsh-capture-c7b62hvs` (settings conflict
`restored: false` with retained backup and acquisition; capture did not
finalize) and `dsh-trace-shzfr2vv` (settings conflict `restored: false`,
retained backup) remain immutable and are not credited as settled. Following
the single-owner baseline and parser/conflict corrections, captures
`dsh-capture-m4vy5lsz` and traces `dsh-trace-mp9fgfgr`, `dsh-trace-jzgioqvu`,
`dsh-trace-fl2bn5r7` and Metal `dsh-metal-jd4nko98` settled with restored
settings. The exact origin of the conflicting pre-fix bytes (game
normalisation versus an external edit) is not independently proven beyond the
retained receipt digests and backups; no earlier receipt was rewritten.

**Checkpoint review.** Launch record `8d7530db…` records disposition `blocked`
with settled `ce6617da`; round-5 `docs/status.md` survives on the original
candidate branch (`phase7/continuous-migration`). Those checkpoint commits are
not PR ancestry; the PR carries selected changes and the corrected code/test
commits above. No documentation or code change from the session was lost.

**Regression and budget.** The full Python suite passed **221 tests** in the
developer shell (4 skipped: unprovisioned Ghidra/JDK) and under the
workspace-write Seatbelt profile (221 passed, 15 skipped: the unprovisioned
four, three trusted-validator confinement controls that cannot nest Seatbelt,
and eight host-process-state controls where the sandbox prevents reading
another process). The Node plugin suite passed **25 tests**. Fresh independent
qualification of the final correction commit `d4fafcd3` passed all 14
mandatory cases with the approved validator `951c4e45`; receipt
`$EU4_EVIDENCE_ROOT/qualification/review4-d4fa/qualification.json`, SHA-256
`ba618c73cbad634b2e41e046e46b902e51102933363b05e0fffd27c6b3671548`. Against
the reviewed head `fdc85426` (54,448 maintained source), final committed blobs
measure **54,390** (line-count change **+368/−426**, net **−58**: tests
**−220**, agent **+112**, acquisition **+34**, research **+20**, shared
**+10**, qualification **+1**, shader **−15**; workload, engine, gl, metal,
live and build are unchanged). Against the previous reviewed head `a09a3cee`
(54,948) the reduction is **−558** (actual changed source lines
+1,724/−2,282). The final census is **58 LOC below** the 54,448 permanent
ceiling; temporary overlap is **0**. No merge or promotion is claimed.
Historical trace acquisitions that predate the current request `mode` and
display expectations do not cold-admit; fresh authentic O/G observations were
used. No `_GfxSetShader` implementation was attempted; the observed
exclusive-Metal frontier is the expected unsupported guard at `_GfxSetShader`.

## A4.3 `_GfxSetPrimitiveType` retention (2026-12-18)

Starting frontier: the live Metal guard at `_GfxSetPrimitiveType` (`0x15ea76f`)
reached after the corrected clear and vertex binding (`dsh-metal-0rrns4rn`).
The pinned disassembly establishes a CPU-only setter: it passes the selector to
`GetOpenGLPrimitiveType` (`0x15edff7`), which reads the nine-entry read-only
table at `0x1a79600` (values `0,1,3,4,5,10,11,12,13`, default 4) and stores the
result at master `+0x08`. `ShowBasicLoadText` passes selector 4 at `0xedfc86`;
the original therefore writes 5 (`GL_TRIANGLE_STRIP`), which the draw seam and
`renderer/draw_semantics.h` already translate locally. Neither body calls GL or
an indirect function. The setter and callee are **retained original** in
exclusive Metal; the guard at `0x15ea76f` was removed. The same caller next
calls `_GfxSetShader` at `0xedfc96`, so the next expected boundary is
`_GfxSetShader` (`0x15ebbb0`). Details and limits:
[knowledge/gfx/buffers/_GfxSetPrimitiveType.md](knowledge/gfx/buffers/_GfxSetPrimitiveType.md#verified-static-contract-and-retention-disposition-2026-12-18).

**Change and census.** `renderer/live/eu4_metal_live.mm` removes one guard
line (−1 live); `validation/live_host.mm` adjusts the site-table control
(+1 net qualification: 111 sites, 36 guards, required `_GfxSetShader`, absence
of the guarded setter and the next-boundary expectation). Maintained census is
**54,448**, net **0** against the previous checkpoint; outstanding overlap is
**0**.

**Frontier and correctness scope.** The exclusive-Metal execution frontier
advanced to the expected unsupported guard at `_GfxSetShader` (`0x15ebbb0`) in
`dsh-metal-jd4nko98`, which passed through the retained primitive setter with
verified initialization and active context. The setter was also observed
executing authentically in the original configuration (`dsh-trace-mp9fgfgr`:
return RVA `0xedfc90`, entry `RSI=4`, master `+8` dword `4 → 5`, exit `RAX=5`).
The established correctness scope is unchanged from A4.2 (the vertex-binding
contract); this retention adds static, admitted original and observed
continuation evidence without a new equivalence claim.

**Verification.** Native live-host controls pass on x86-64 (257 checks) and
arm64 (253 checks). The full Python suite ran 221 tests: 207 passed, 8 skipped,
and 6 were blocked by the session filesystem sandbox (five qualification
worktree creations under the shared Git directory and one `sandbox-exec`
denial), not by this change.

**Historical operational limitation (resolved).** The session's `metal-live`
continuation was refused before launch with `settings_missing` under the
non-GOG user-data directory, so no acquisition was retained; the historical
record above is unchanged. The corrective pass restored the single GOG
settings owner and baseline, corrected precondition and conflict handling, and
retained the original CPU-only setter. The earlier proposed narrowed Metal
domain for `_GfxSetShader` was withdrawn; no replacement or GL reconstruction
was implemented. Authorized exclusive-Metal continuation `dsh-metal-jd4nko98`
then passed through the retained setter to the expected unsupported
`_GfxSetShader` guard with verified initialization, isolation, cleanup and
settings restoration; this is observed continuation only.

## A4.1a authentic frontier research (2026-12-11)

The operator authorized all required live sessions on 2026-12-11. One bounded
O session (start 07:36:27Z, deadline 08:06:27Z, `gl` mode only, 120-second
launch limit, `EU4 Test` background display) retained four **separate**
authentic original function observations. They are not one continuous
acquisition; their expected ordering comes from the pinned caller sequence. No
maintained source changed; the census remains **50,230** (tests 13,478). All
four settled with the window isolated (`frontmost_is_target: false`), settings
restored and the owned process terminated.

| Observation | Acquisition | Caller / return RVA | Effective inputs |
| --- | --- | --- | --- |
| `_GfxClear` `0x15ea552` | `dsh-trace-4zbqx12u` | `ShowBasicLoadText` / `0xedfbef` | flags 7, colour pointer null |
| `_GfxUpdateConstantBuffer` `0x15ec3b5` | `dsh-trace-iotf_24h` | `ShowBasicLoadText` / `0xedfc48` | buffer, payload, count -1 |
| `_GfxSetConstantBuffer` `0x15ec36a` | `dsh-trace-m1u3ff6q` | `ShowBasicLoadText` / `0xedfc67` | slot 0, selector -1 |
| `_GfxSetVertexBuffers` `0x15ebf41` | `dsh-trace-jdhry6u6` | `ShowBasicLoadText` / `0xedfc83` | count 1 |

The authentic clear is called from `ShowBasicLoadText` through the tail-called
`CGraphics::ClearScene`, not from `LoadLoadingScreens`. The entry observation
selects the null-colour branch; the pinned body's default is `(0,0,0,1)`, not
the reconstructed `(0,0,1,0)`. The retained checkpoint witness records the
reconstruction's own operation and is not original-equivalence evidence; the
historical checkpoint remains valid only for its own artifact. The clear
semantics and defect are owned by
[knowledge/gfx/state/_GfxClear.md](knowledge/gfx/state/_GfxClear.md#verified-live-contract-and-authentic-input-2026-12-11).

**Revised disposition (after review).** `_GfxUpdateConstantBuffer` and
`_GfxSetConstantBuffer` are **retained original**: both are CPU-only, neither
is a guarded Metal entry, and their writes target the same engine master
offsets the reconstructed Metal draw seam consumes. Structural compatibility is
established from the verified offsets; the original setter executing in an
exclusive-Metal process is established only as non-blocking execution-path
compatibility, and downstream slot-0 consumption remains **not established**.
The currently admitted draw seam covers a slot-1 ordinary uniform path, while
the new loading-screen observation is slot 0. The retention record is in
[knowledge/functions/_GfxSetConstantBuffer/contract.md](knowledge/functions/_GfxSetConstantBuffer/contract.md#live-disposition-2026-12-11).

The immediate package is: (1) confirm and correct the canonical clear
semantics; (2) a bounded Metal continuation past the corrected clear using the
existing `eu4_capture`/Metal live route, which already admits the retained
prepared-program association; (3) discover the actual next boundary. The
**expected** next Metal guard is `_GfxSetVertexBuffers` (`0x15ebf41`); this is a
prediction from the original caller sequence, not yet an observed Metal
continuation. New corrected acquisitions must enforce the corrected clear
contract; historical checkpoints remain admissible only through a narrow
exception bound to their exact retained identities, reusing the existing
historical-report precedent, and the corrected checkpoint must also verify the
uniform output colour. Trusted verifier/continuation changes require explicit
operator approval. No rendering equivalence is claimed.

## A4.1b corrected clear and bounded Metal continuation (2026-12-11)

Implementation `faa2cb22` on the merged `redevelopment` baseline `334d8213`;
census **50,583** (+353 net: +15 scientific, +97 enabling, +241 tests and
controls). The corrective pass resolves the R01–R09, S01–S05, T01–T06 and
U01–U04 review findings. The
accepted research is
[A4.1a](#a41a-authentic-frontier-research-2026-12-11).

**Authorization record:** the operator's B1–B7 authorization and the limits of
the corrective work order are recorded in
[knowledge/a4.1b-implementation-authorization.md](knowledge/a4.1b-implementation-authorization.md).

**Budget status.** The measured growth is **+253** over the preferred +100,
**+223** over the target maximum +130 and **+153** over the +200 ceiling. The
S01–S06 consolidation removed **41** lines and required controls added **69**;
the T01–T06 pass removed **31**; the U01–U04 pass added **8**; the final pass
removed **16** (duplicate selection fixture and repeated config assertions).
The result is **12 under the reviewer's proposed one-time ceiling of +365**.
Explicit operator approval for the +365 exception is requested; the PR is not
ready to merge until it is recorded.

**Correction.** `gfx_clear_translate()` now uses the pinned null-colour
default `(0,0,0,1)`; the supported domain continues to refuse a non-null
colour (the original supports one, but no maintained consumer requires it yet).
The
checkpoint witness admits the corrected operation and verifies that the
retained BGRA8 image is uniform and equals the declared colour. Historical
blue checkpoints remain admissible only through an exception bound to their
exact retained witness digests; they stay valid for their own artifacts and are
not original-equivalence evidence. New acquisitions cannot declare the
historical blue value. The exception applies only to the stop-at-checkpoint
outcome; an after-clear continuation must satisfy the corrected contract.

**Continuation.** One new Metal selection executes and retains the corrected
clear, then continues to the next existing guard. The native clear returns
after committing the witness; the guard inventory, prohibited-GL traps, process
ownership and display isolation are unchanged. Trusted admission requires the
clear to have committed before the guard.

**Campaign** (operator-authorized; start `2026-12-11T10:23:04Z`, deadline
`11:53:04Z`, 120-second launch limit; two launches):

| Acquisition | Outcome |
| --- | --- |
| `dsh-metal-lomln42l` | `accepted_checkpoint`; operation `[0,0,0,1]`, image uniform BGRA `00 00 00 ff`, SHA-256 `137637b6…`; cold verify `accepted_checkpoint` |
| `dsh-metal-bk73ccxq` | `accepted_continuation`; clear committed, then `_GfxSetVertexBuffers` `0x15ebf41` (caller `0xedfc83`); same corrected image; cold verify `accepted_continuation` |

The actual next Metal execution blocker is **`_GfxSetVertexBuffers`**.
`_GfxUpdateConstantBuffer` and `_GfxSetConstantBuffer` executed as the original
CPU-only implementations without a guard, GL trap or invariant failure;
retention is supported by **non-blocking execution-path compatibility** for
this path. This does not establish semantic equivalence of the setter state or
slot-0 draw consumption; the draw remains guarded.

**Historical preservation.** Four historical checkpoints cold-verify
`accepted_checkpoint` under the identity-bound, checkpoint-only exception:
`dsh-metal-08_85t3f` (`ec9e1802…`), `dsh-metal-cx8lb8rf` (`085ae3a1…`),
`dsh-metal-jf2potu8` (`6c16c3b3…`) and `dsh-metal-ok2jck14` (`7b223e2b…`).
`dsh-metal-4rue2oby` (`0c162047…`) and `dsh-metal-oukpk6dn` (`f73083b9…`) are
retained but not applicable: their pre-corrective prepared-index bindings fail
independently before the colour check, so their digests are not excepted.

**T01–T06 corrections.** The shadowed duplicate historical-exception test was
deleted; terminal events before initialization are rejected; RVA comparisons
require strict integers; `_metal_config_problems()` derives the expected
configuration through `_metal_live_config()` instead of duplicating its rules;
the redundant native report publication and duplicated outcome assertions were
removed; the census arithmetic is corrected.

**U01–U04 corrections.** Configuration comparison now requires exact key sets
and type-strict values, so numeric `1`/`1.0` cannot satisfy a Boolean field.
Successful shutdown requires no terminal unsupported-boundary event. The
configuration controls mutate the valid request fixture and cover numeric
Booleans and a contradictory shutdown terminal. The native control uses one
stop-harness invocation for the clear and the conditional guard, with shared
status/checkpoint/`ops_executed` assertions.

**Controls.** Native x86-64 264 checks / 0 failures and arm64 260 / 0,
including the corrected checkpoint, the clear-then-guard continuation, the
pre-clear resource lifecycle, the bounded null-colour default and the
non-null-colour refusal. The full Python suite ran 206 tests with 24 skips and
0 failures, including table-driven continuation settlement, strict-selection,
configuration-binding and checkpoint-only historical-exception controls.

**Independent qualification.** The approved validator `951c4e45` at candidate
`2220cf12` (source `faa2cb22`) returned `pass`, `independent: true`,
`focused: false`, all 14 mandatory cases `exact`. Receipt:
`$EU4_EVIDENCE_ROOT/qualification/a4.1b-2220cf12/qualification.json`
(SHA-256 `72734f59…`). The receipt covers the existing approved regression
corpus; it does not independently qualify the new live continuation mechanism.

**Next frontier.** The next load-bearing capability is `_GfxSetVertexBuffers`
(`0x15ebf41`), reached authentically after the corrected clear. It is a real
Metal execution blocker and a direct draw-preparation dependency; the existing
draw ABI knowledge and buffer ownership path should be reviewed before any
implementation. No `_GfxSetVertexBuffers` reconstruction is included in this
package.

**Limitations.** This is a frontier-discovery and integration experiment, not
O/G/M rendering equivalence or A3b. The clear comparison is colour-only; depth
and stencil are not read back, and their effective values remain supported only
by the engine's initialization. The continuation stops at the next guard; no
draw, presentation, slot-0 draw consumption or general clear-state support is
claimed.

## A4.2 `_GfxSetVertexBuffers` reconstruction (2026-12-11/12)

Final implementation `09fbad89fa66754e6719ba9f99b3c1a24cfd6580` on the
integrated baseline `cc6e240c`. The function dossier
([knowledge/gfx/buffers/_GfxSetVertexBuffers.md](knowledge/gfx/buffers/_GfxSetVertexBuffers.md))
owns the current contract, observation, supported domain and the proposed
trusted extension; this section is the status summary.

**Contract.** `master = *RDI`, `ESI = count`, `RDX = buffer-pointer array`,
`ECX = first slot`, `R8`/`R9` = optional per-input offset/stride arrays. Stores
`[+0x130+8*slot]`, `[+0x150+4*slot]`, `[+0x160+4*slot]`; slot 0 also `[+0x64]`
(header count) and `[+0x6c]` (effective stride); `[+0x170] = 1` unconditionally.
The authentic loading-screen invocation has count 1, slot 0, null optional
arrays, header stride 24 / count 4 / GL name 3 and a **null current shader**.

**Implementation.** One shared engine owner
(`renderer/engine/gfx_set_vertex_buffers.{hpp,cpp}`) reuses the trusted
`gfx_draw.hpp` offsets and performs admission before mutation. The Metal live
wrapper validates the active master/adapter, readable arrays and headers, and
the existing `eu4_live_metal_lookup_buffer` identity; canonical Metal index 0
is valid and the GL zero-name rule is not applied. The narrowed GL wrapper
validates inputs, applies the original zero-GL-name skip, requires a null
current shader, refuses a non-null shader before mutation, and calls the shared
owner; it performs no GL work. The GL library installs exactly the explicitly
selected site (`depth_state` default or `vertex_buffers`, unknown refused), and
the Metal setter exports a stable `eu4_metal_live_set_vertex_buffers` identity.
The Metal patch inventory replaces the former `guard_set_vbs` entry (112 rows,
25 replacements, 37 guards).
`_GfxSetVertexBuffers` remains in the unsupported-boundary inventory. The
trusted draw header and `validation/lifecycle_fixture.h` are untouched.

**Refused domain.** Negative counts, a nonzero count with `first_slot + count >
4`, unreadable handles/masters/arrays/headers, a non-null current shader on the
G replacement, and Metal buffers not registered by the reconstructed creation
path are refused before any write. A zero-count call is admitted with any start
slot (no slot stores, dirty byte only). The original's one-shot null-buffer log
is intentionally not reproduced. Uninitialized buffer contents remain
unestablished.

**Controls.** Native semantic controls cover slot-0 stores, input-position
indexing, header-stride fallback, null-binding slot advance, refusal before
mutation, the zero-count full-state comparison and draw-seam consumption. The
Metal live control covers canonical index 0, the stored binding, unregistered
and unreadable-input refusal, and continuation to the predicted next guard.
ARM64 264/0, x86-64 268/0; full Python suite 210 tests, 4 skips, 0 failures;
the slot-0 count defect control is detected and the clean source restores
byte-identically (`0c4e3a96…becb0`).

**Differential.** The bounded extension was implemented and executed:
O `dsh-trace-ri1bvjn5`, G `dsh-trace-bqucqv3_`, M `dsh-trace-ellpnh9l`.
O/G, O/M and G/M all returned `exact`; a temporary defect omitting the slot-0
count store (`dsh-trace-1f3tb2qz`) returned `divergent`
(`post_count differs (4 vs 0)`). The clean source was restored
(`0c4e3a96…becb0`) and the clean rerun returned `exact`. The existing
continuation capture `dsh-metal-0rrns4rn` settled `accepted_continuation` at
the actual next guard **`_GfxSetPrimitiveType`** (`0x15ea76f`, caller
`0xedfc90`, one canonical clear operation, zero counters). Details:
[dossier](knowledge/gfx/buffers/_GfxSetVertexBuffers.md#authentic-ogm-differential-2026-12-12).

**Trusted corrections (R01–R08).** Historical reconstructed-GL requests keep
their exact transformation (no `EU4_GL_LIVE_SITE` for depth-state; the variable
is added only for the vertex-buffer intervention), and the previously accepted
depth-state G acquisitions cold-admit again. The setter comparator now requires
the observed single-buffer slot-0 null-array null-shader domain, a nonzero GL
identity for O/G, and entry/exit preservation of the handle, array element and
header. The Metal setter admission requires the corrected clear
(`allow_historical=False`) with a committed event after initialization. The
native DSH `eu4_trace` tool exposes the prepared association, and new compact
controls cover the historical request, domain, preservation, wrong-count,
wrong-slot, changed-header and bound-shader cases (Python suite 210 tests).
The corrective pass added +185 over the approved envelope; cumulative +907,
reported for explicit approval. Milestone interpretation now uses the existing
`_metal_events_ok(..., continuation_checkpoint=True)` predicate, and the
regression controls cover the historical request, domain, preservation,
committed-clear ordering and missing association.

**Final acceptance status (review).** The final review at head
`547d6481` accepts the technical, scientific and architectural result and
recommends a one-time **+907 LOC** exception (+185 over the approved envelope)
and acceptance of the trusted revision `09fbad89`. The process deviation is
recorded above. Merge into `redevelopment` awaits explicit operator
authorization; the reviewed head is `547d6481`, the qualified source is
`09fbad89`, and the validator/receipt remain `951c4e45` /
`a4.2-09fbad8`. The exception does not increase budgets for subsequent
capabilities.

**Qualification.** Approved validator `951c4e45` at final candidate
`09fbad89`: `pass`, `independent: true`, `focused: false`, 14/14 `exact`.
Receipt `$EU4_EVIDENCE_ROOT/qualification/a4.2-09fbad8/qualification.json`
(SHA-256 `d4bd5044…32d6`). This covers the existing regression corpus, not the
setter; the setter's evidence is the authentic differential above.

**Budget.** Census **51,490** maintained LOC, **+907** over the baseline:
engine +123, live +156, acquisition +16, shared +4, research +125,
qualification +228, tests +247, agent +5, build +3 (raw +1011/−104). The
approved differential envelope was ~687–722; the final growth is +185 above it.
The corrective pass was implemented before the required increase was approved;
that sequencing is recorded as a deviation from `AGENTS.md`. Consolidation
reduced the census from 51,494 to 51,490 without weakening controls. Explicit
operator acceptance of the final +907 budget is required before merge.

**Limitations.** The differential establishes the vertex-binding contract for
the selected invocation, not cross-backend buffer-content equivalence, draw
submission or presentation. Other invocations, including the fullscreen-draw
caller, remain unobserved for shader state; the narrowed G replacement refuses
a non-null shader. Broader statically justified setter cases (multi-slot,
optional arrays, null bindings) remain unexercised. See the
[dossier](knowledge/gfx/buffers/_GfxSetVertexBuffers.md#authentic-ogm-differential-2026-12-12).

## A4.2 authentic original observation (2026-12-12)

One operator-authorized bounded original `gl` session observed invocation 1 of
`_GfxSetVertexBuffers` from `CEU3Graphics::ShowBasicLoadText` (return
`0xedfc83`). Acquisition `dsh-trace-ri1bvjn5`; observation SHA-256
`c036359a…64e7b`, request `7c52b0ad…6484`, lifecycle `0c973001…24e0`,
restoration `985f7ddc…826c`. The existing observer was used unchanged.

The authentic values are: `rdi` = handle = master = `*master` (self-pointer),
`rsi = 1`, `rcx = 0`, `r8 = r9 = 0`; buffer element `0x60000367ccf0` (equal to
the header address); header stride `24`, count `4`, GL name `3`. Master
`+0x64` went `0 → 4`, `+0x6c` `0 → 24`, slot-0 pointer/offset/stride became
`buffer / 0 / 24`, the dirty byte `+0x170` went `0 → 1`, and no other master
byte changed. The shared reconstruction is consistent with this authentic
observation; reconstructed G and M execution of the same invocation has not
been observed. The acquisition cold-admits through
`tools.trace.admit_acquisition` (request `7c52b0ad…`, observation
`c036359a…`).

**The current shader pointer at `master + 0x70` is null before and after the
call.** The original therefore did not execute its attribute-disable walk for
the loading-screen invocation, and the G-specific GL effect is unexercised
here. The GL name is nonzero, so the binding was not skipped. The fullscreen
draw caller's shader state remains unobserved.

**Operational note.** `settings.txt` was absent. A trashed copy was staged for
the qualified procedure; it was not rewritten (the file uses the
`graphics=` newline-brace form the procedure does not match), the game used
its GOG user directory (the procedure created and removed that file), and the
staged file was removed to restore the pre-session absence. The window probe
verified containment, display, foreground, geometry and one-window checks on
display 6, window `[1755,27,1728,1117]`, `frontmost_is_target: false`; the
owned process terminated and settings/display restoration settled.

The observation itself added no maintained source. The subsequent evidence-driven
narrowing removed the unexercised GL walk; the later approved extension then
produced the G and M executions and the O/G/M differential recorded above. This
observation is the O reference, not equivalence by itself.

## A0 baseline and autonomous reconstruction preparation (2026-12-09)

A0 is a documentation, recovery and handover stage. It did not modify renderer
source, scientific tools, tests, build configuration, DSH integration or
evidence, and it did not launch EU4 or start a live session. The maintained
source census is unchanged at **46,624**; see
[budget.md](budget-history.md#a0-baseline-and-reuse--retirement-audit).

### PR #353 integration

[PR #353](https://github.com/HagbardCel/eu4-mac-perf/pull/353) was merged into
`redevelopment` as `eeafd46e58a4071e87fcc5d6b1e3b959a5c6c59d` with a normal
merge commit and a matched head (`c7d4bbda`). The accepted implementation, its
deployment artifact and its authentic evidence are preserved unchanged.

| Record | Identity |
| --- | --- |
| Merge commit | `eeafd46e58a4071e87fcc5d6b1e3b959a5c6c59d` |
| Final PR head | `c7d4bbda10c5955ed2a310e217196bef898cc9a5` |

The accepted implementation, deployment dylib, linker map, authentic
acquisition, checkpoint witness, validator and qualification receipt are the
existing E.3b records; see [Final E.3b identities](#final-e3b-identities). They
are not duplicated here.

The final verification-only cleanup (`c7d4bbda`) adds **40** maintained lines:
association-verifier robustness **+10**, one native control discriminator
**+1**, malformed-input Python controls **+29**. **No separate operator
approval record for the merge or for the +40 acknowledgment is retained in the
repository.** The merge was carried out under the A0 work order's A0.1
instruction, not as evidence of approval; the acknowledgment remains
**outstanding** until the operator records it explicitly.

**Preserved scientific scope:** Metal-live candidate execution (reconstructed
Metal inside authentic EU4) reached exclusive initialization and the
engine-originated loading-screen clear, with structural prepared-shader
admission, texture/GL/layout admission and the retained checkpoint witness. It
is **not** an original-live observation: EU4's original relevant renderer is OpenGL, and this run executes reconstructed Metal.
It does **not** establish causal draw correctness, translated-shader semantic
equivalence, full mip-chain sampling, authentic draw execution or E.3c
presentation.

### Historical review findings reconciled at the merged head

The automated review at `112580f8` raised three findings. They were rechecked
against the current implementation and its controls, not accepted from the PR
description.

| Finding | Disposition at `c7d4bbda` |
| --- | --- |
| Prepared program contents must be bound to the retained association identity | **Resolved.** `66ad3bec` introduced the association closure; `8d5609ae` added per-program `document_sha256` and per-stage original/MSL digests; `5aa9c4b1` corrected admission order and failure classification; `c7d4bbda` hardened integer and uniform-member shapes. `_verify_association_closure` re-verifies the document, stage bytes and observation report, and the native `eu4_metal_load_program_file` checks the document digest and both stage identities before admission. Controls: `tests/test_capture.py` `PreparedAssociationClosureTests` (document/stage/observation/absolute-path/format mutations) and the native prepared-admission controls. |
| Shader stages must belong to their engine header, rejecting interleaving, missing stages and stale reuse | **Resolved.** `66ad3bec` moved stage ownership onto a per-header record; `9ca942eb` made the adapter own the prepared associations; `5aa9c4b1` restored admission order. `eu4_live_metal_shader_add_stage` rejects an unregistered header, a duplicate stage and a post-link stage; `eu4_live_metal_shader_ready` requires both stages and refuses linked records; `eu4_live_metal_match_prepared` matches only that header's stage digests and engine-attribute identity. Controls: `validation/live_host.mm` native admission/ordering controls. |
| The E.3b source-budget overrun must be explicitly approved | **Resolved.** `e64aae37` records the operator approval for the exact implementation and scope (46,584 maintained LOC) in [budget.md](budget-history.md#stage-e3b-t01t11-corrective-census). It does not approve E.3a or future expansion. |

### Frozen baseline

| Baseline record | Identity |
| --- | --- |
| Integrated `redevelopment` | `eeafd46e58a4071e87fcc5d6b1e3b959a5c6c59d` |
| `origin/main` | `c95a8e9c47e353749ba87438cf6fc7158c8177fe` (ancestor of redevelopment) |
| Pinned historical implementation | `23e8b99c79231fe5b9de7844d152edcbfd51bc9a` |
| Original EU4 executable | `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d` (x86_64 Mach-O) |
| Live deployment | x86-64 dylib `31fbbc9b…`, under Rosetta on arm64 macOS `26A434` |
| Maintained source census | **46,624** physical LOC (tests 11,805) |
| Compiler / SDK | Apple clang `fc5e3cbb…` (`clang`/`clang++`), ld `7f7041b1…`, macOS SDK `27.2` (`82165b15…`) |
| Shader translation toolchain | glslang 16.7.0 (`dad48eaf…`), spirv-cross / spirv-tools 1.4.363.0 (`d9dc197f…`), Python 3.14.11 (`2af2cd8c…`) |

The census is a maintained repository measurement. It is not the deployed
runtime closure: the live dylib's linker map (`cab464ad`) defines that closure
and excludes the finite replay path. The independent validator compiles its own
host, adapter and workload contract from `951c4e45`; its trust therefore rests
on the validator revision, not on the candidate's repository total.

### Execution configurations

| Configuration | State | Evidence |
| --- | --- | --- |
| **O** — original EU4 with original OpenGL | Implemented | `tools/capture/` interposer; `offscreen-isolated-capture` and retained original collections |
| **G** — authentic EU4 with reconstructed OpenGL functions | **Not implemented** | `renderer/gl/backend.c` has offline execution and native test consumers, but there is no live reconstructed-GL deployment; `tools/capture.py`/`dsh/run.py` admit `gl` (original capture) and `metal-live` |
| **M** — authentic EU4 with exclusive reconstructed Metal | Metal-live candidate to the integration clear | E.3b record; no draw, resolve or presentation |

**Confirmed autonomy blockers** (verified against source, not assumed):

1. No live reconstructed-GL configuration exists; there is no GL live shim,
   patch table or GL live adapter. Configuration G is not implemented.
2. The live Metal checkpoint witness is not shaped as an observation manifest:
   it carries no `input_sha256`, operation or target correspondence, so the
   existing ordered comparator cannot join an original observation to it.
3. E.3c presentation and frame continuity are absent; no draw is reached.

**Additional autonomy limitation:** the runtime consumes a digest-bound prepared
shader association, but there is no maintained association builder; the
historical `build_association.py` and observation producer were retired with the
specialized pipeline. The translator, closure verifier
(`tools/capture.py:_verify_association_closure`) and native admission remain.
This blocks unattended advancement through arbitrary shader-dependent Metal
paths, not A1 or a CPU-side pilot. The documented preparation procedure is in
[E.0b](knowledge/renderer/e0b-shader-discovery.md#research-work-order-loading-screen-shader-association).

### A0 handover

The recovery inventory is
[knowledge/historical_coverage.md](knowledge/historical_coverage.md#a0-historical-capability-recovery-inventory-2026-12-09).
The permanent OpenGL-first methodology and owners are in
[architecture.md](architecture.md#reconstruction-methodology).
The prioritized A1–A5 backlog is
[plans/autonomous-reconstruction-handover.md](plans/autonomous-reconstruction-handover.md).

The E.3a budget exception remains **outstanding and not granted**. The E.3b
approval applies only to the 46,584-line implementation and scope recorded in
[budget.md](budget-history.md#stage-e3b-t01t11-corrective-census); it does not approve
E.3a, E.3c or broad new expansion.

### A1 autonomous live execution

A1 removes the fixed-candidate-artifact limitation without weakening the
original-reference boundary. The operator may add
`--live-candidate-metal <candidate-relative path>`; the launcher requires the
path to resolve strictly inside the candidate `.build`, rejects it together
with the legacy fixed Metal mode, and keeps `--live-capture-lib`,
`--live-display-procedure`, the pinned executable and the display dependencies
immutable. The resulting session authorizes original `gl` acquisition and
evolving `metal-live` acquisition of that one output.

For each candidate acquisition, `_acquire` parses and validates the request
structure once, establishes the authorized mode and pinned identities, resolves
the retained research root before following any prepared-association reference,
and then admits and retains the executable inputs. The prepared-association
verifier is the single validated traversal: it reads each required file,
validates relative paths before use, retains each shared MSL file once, rejects
conflicting identities, and—when retaining—writes exactly the validated bytes.
Repeated references to the same shared file may still read it more than once.
The effective request names the retained closure (or reuses a closure already
under retained research). The candidate dylib is snapshotted and only
system/framework Mach-O dependencies are admitted. The admission record retains
candidate workspace, HEAD and dirty state as **unverified source context**.
Cold verification requires both provenance records for snapshot-based
acquisitions and checks the submitted/effective pair (library digest, prepared
presence and association digest unchanged; only the admitted relocation), the
retained snapshot and the prepared block; genuine historical fixed-library
acquisitions remain compatible. Incomplete preparation is removed on all
pre-launch failures; authentic failed experiments after launch are retained.
`eu4_capture` remains admitted by the bounded session guard, and candidate
evidence is never staged as original evidence.

**Corrective and consolidation disposition (S01–S10).**

| Finding | Disposition |
| --- | --- |
| S01 | One validated association traversal performs admission and byte-preserving retention; shared stage files are retained once and conflicting identities are refused |
| S02 | Snapshot acquisitions require both provenance records; submitted/effective library digest, prepared presence and association digest must be unchanged; historical fixed-library acquisitions remain compatible |
| S03 | The x86-64 slice and install identity are inspected separately; candidate-relative dependencies and paths escaping the system/framework domain are refused |
| S04 | The headless route reuses the tracked `cordis.patch.yml` policy with only the plugin path substituted; the duplicated headless overlay was deleted |
| S05 | Headless composition accepts absent or disabled forbidden services, refuses enabled ones, protects the profile/overlay destinations and checks the exact plugin file identity |
| S06 | Source observation and dependency inspection reuse the bounded process runner and established Git options |
| S07 | One linear admission sequence validates structure, mode, identities, retained roots, prepared inputs and the effective request; malformed objects are refused |
| S08 | Preparation cleanup is state-based on every pre-launch failure; post-launch failures retain evidence |
| S09 | Controls cover shared MSL files, missing provenance, prepared-digest transformation, retained closure after source removal, forbidden headless services, malformed requests and non-`CaptureError` cleanup |
| S10 | The source growth and trusted-boundary change are recorded as pending explicit operator approval; the final accepted E.3b acquisition `dsh-metal-08_85t3f` cold-verifies at `accepted_checkpoint` |

**Final localized correction T01–T06 (2026-12-10).**

| Finding | Disposition |
| --- | --- |
| T01 | Dependency inspection fails closed: both `otool` calls must succeed with structurally valid output, the x86-64 install identity must agree with the listing, and empty/malformed output is refused. The unused `name` argument was removed. |
| T02 | The association file is read once; its exact bytes are hashed against the declared digest before parsing or following nested references, and the same bytes are retained. |
| T03 | Stage sources are admitted against the individual program document's directory, preserving the previous program-local confinement. |
| T04 | The headless profile and generated overlay destinations are validated before directory creation, overlay writing or provisioning. |
| T05 | Retained snapshots must resolve inside the acquisition `artifacts` directory; the retained prepared-program directory must resolve inside the acquisition. |
| T06 | The measured growth and trusted-boundary change remain pending explicit operator approval; the final accepted E.3b `dsh-metal-08_85t3f` and the earlier `jf2potu8` cold-verify. |

Implementation: **47,622** maintained LOC (+998; +417 enabling, +581 tests).
Offline verification executed 160 Python tests (156 passed, 4 skipped) and 10
native DSH tests (all passed) on macOS build `26A434`. The T corrections change
rejection and destination-ordering behaviour only; the previously accepted
valid inputs and the retained O/A/B/prepared-checkpoint evidence still cold-
verify. The earlier accepted E.3b acquisition `dsh-metal-jf2potu8` remains
cold-verifiable; the final accepted artifact `dsh-metal-08_85t3f` also
cold-verifies at `accepted_checkpoint`.

**Final closure verification.** The valid candidate Mach-O artifact
`research/dsh-metal-cx8lb8rf/artifacts/libeu4-metal-live.dylib` passes the final
`_verify_dependencies` using the actual `/usr/bin/otool -arch x86_64` tools. A
short native headless session after T01–T06 (`session-f7d81f5e-9bad-44bb-82c5-
1a323c80517b`, task `Say OK only.`) verified the maintained profile and
admission route only; it performed no live acquisition and produced no GPU
evidence. Its exact command, overlay, session log and scope are retained in
`$EU4_EVIDENCE_ROOT/research/a1-final-closure-20261210T1600Z/`. No production
source changed after `cdbe06cc`; the only later changes are `docs/budget.md` and
`docs/status.md`. The full O/A/B/prepared-checkpoint acceptance remains the
`b24ebb74` session and its cold-verification results.

**Pre-consolidation authentic acceptance (implementation `fcd65a9e`).** The
final O/A/B session recorded below used the maintained `--headless` route before
the S01–S10 consolidation. Its evidence remains valid for that code and is
retained, but the consolidated implementation changes the admission and
profile-composition code, so it does not establish the consolidated route.

| Step | Evidence |
| --- | --- |
| Original GL | `research/dsh-capture-dkoqdv80/acquisition`; request `da5d00c129574658c70de274e75143a136031a2d238fa1263cee03ac412795f9`, observation `755534ede5a4722660615b4ed799d6659b7237419bf0ede66a772dcf6cd00807`; cold verify `ok`, `evidence_class=original`, `status=complete` |
| Candidate A | `research/dsh-metal-efolapg9/metal-live`; submitted `b29c5c09b92aecc152a2c120f7952174df3d1f03286c1fb2186a8802e768fdb1`, effective `b671431d9efd2085912599044d3678087f846fae3f28c1019dc2b95dd6372683`, snapshot `31fbbc9bd643de8aab2546f0508ddb4a042d4e4046af4d0a9eedcfb9605604c8`; `accepted_continuation`, cold verify `ok`; source clean at `9624726c` |
| Candidate B | `research/dsh-metal-iibndn9d/metal-live`; submitted `fbae6dd174585390bfd011db29d2d0ba769640f3960b3b0e4c4c7ac7e263a5ed`, effective `4ba2560f08935cf911e07073234927f380c2ff6752d802758aa7a3a56379fc40`, snapshot `2114a7135a91cc45d3d3f9f7734fb1dcf262839583fb92e0eaf1dc4fbb7f7c0d`; `accepted_continuation`, cold verify `ok`; source dirty at `9624726c` |
| Diagnostic change | `renderer/live/eu4_metal_live.mm` +6 lines, checkpoint `05155c64e04eb873b66b72a9728773bc57abec02`; B's `game.stderr` contains `eu4_metal_live: init_diagnostic size=1728x1117 device=Apple M5 Max`, A's is empty |
| Settlement | both launch receipts terminated/reaped, settings and display restored, no owned EU4 process; A's snapshot is unchanged after B's build and A still cold-verifies |

The pre-consolidation acceptance record is in
`$EU4_EVIDENCE_ROOT/research/a1-native-acceptance-20261210T1308Z/`.

**Final consolidated-route authentic acceptance (implementation `b24ebb74`).**
One bounded native DSH session (60-minute deadline, 120-second launch limit)
started with `dsh/run.py --headless` on the consolidated code, using a fresh
disposable linked candidate at `9624726c` and the approved validator
`951c4e45`. The agent performed the original acquisition, candidates A and B,
and a prepared-shader checkpoint from the retained E.3b association in one
turn; the session checkpointed the diagnostic change. No continuation round was
required.

| Step | Evidence |
| --- | --- |
| Original GL | `research/dsh-capture-464bn285/acquisition`; request `da5d00c129574658c70de274e75143a136031a2d238fa1263cee03ac412795f9`, observation `eacaca6a360d193482960b33dce88afc0490681e24c36edd9bcce9f78f759507`; cold verify `ok`, `evidence_class=original`, `status=complete` |
| Candidate A | `research/dsh-metal-hv7a1euu/metal-live`; submitted `c3a5dcf5dc9b49bce44f2a0f07353e2c5aed86b285682fa77d32e80e4ab22894`, effective `53a99bb59a2b6435e6f1120ae52580fdf8d18774f0db15d916c15f445990f7aa`, snapshot `31fbbc9bd643de8aab2546f0508ddb4a042d4e4046af4d0a9eedcfb9605604c8`; `accepted_continuation`, cold verify `ok`; source clean |
| Candidate B | `research/dsh-metal-mt9fbnyc/metal-live`; submitted `0b8ab9cf504e8e59567d8bf6bead7b799c77791db92cfbc1d98896885565d406`, effective `ff759814e160c6323681e07bc540c73e4e42ee8c17e1caf755de6dad4681cf83`, snapshot `ae85e279c92df0b70d7bd1ebd364c03eae4a234f553f36ae4e2cfb5fca34bec9`; `accepted_continuation`, cold verify `ok`; source dirty; stderr `eu4_metal_live: initialization complete (diagnostic-b)` |
| Prepared checkpoint | `research/dsh-metal-cx8lb8rf/metal-live`; submitted `f75ec321f0b26906e15bb29146dcb556125afc88f310ce75304fecbfe48de2a3`, effective `583eefa82c70adb7abe2f9ead4d2a4402e9621f45af0b9baf32ea4a422e775c1`, snapshot `ae85e279…`, retained association `d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34` (`reused:false`); `accepted_checkpoint` at `_GfxClear`, checkpoint image `f76f6c897c6e9d8412dabe16f1c24f41f96220b67360d1831b8fff119ff6712e`, witness `085ae3a174699ecf9e7bc70a89f37e7bc9af3924ea0676b0e0858f9a01fe104b`; cold `verify --current` still succeeds after the workspace association copy was deleted |
| Diagnostic change | `renderer/live/eu4_metal_live.mm` +1 line, checkpoint `2b4eba0ede8b78b3293350195b0c85ca28e1f539`; B and checkpoint stderr contain the diagnostic, A's is empty |
| Settlement | all receipts terminated/reaped, settings and display restored, no owned EU4 process; A still cold-verifies after B and the checkpoint |

The final record (session log, goal, common-policy overlay, launch command,
candidate patch, checkpoint and verification results, including the final
accepted E.3b `dsh-metal-08_85t3f`) is in
`$EU4_EVIDENCE_ROOT/research/a1-native-acceptance-20261210T1430Z/`. The T01–T06
corrections were verified against that retained evidence and with focused
controls; the unchanged successful launch path was also exercised by a short
native headless session after the corrections. A2a/A3a and the
shader-association builder limitation above remain open.

## A2a minimal live reconstructed OpenGL (2026-12-10)

A2a establishes the **G** execution seam without adding a renderer. One
reconstructed engine entry, `_GfxCreateDepthStencilState` (`0x15e9d61`), is
installed in authentic EU4 through the existing transactional patcher while the
original OpenGL renderer, context and resources stay in use. The deployment
artifact `libeu4-gl-live.dylib` links the shared patcher, the shared
`renderer/engine/gfx_state.cpp` and nothing else; its declared dependencies are
`libSystem` and `libc++`, and its link map contains no Metal or OpenGL symbol.

### Selection and verified contract

The depth-state constructor is reached by authentic `CGraphics::InitGfx`
(`0x149aed1`, return `0x149aed6`) before any rendering submission, so O, G and M
reach the same entry during start-up; O and G have been observed there, while M
reachability is an expectation from the same startup path, not an authentic
function-level observation. Its consequential effects are CPU-side:
the object it returns is consumed by the original `_GfxSetDepthStencilState`
and released by the original `_GfxDestroyDepthStencilState` (a null-safe tail
jump to libc++ `operator delete`). The verified original body allocates `0x4c`
bytes, copies the `0x28`-byte descriptor supplied in `RSI` to `+0x24`, calls
`SOpenGLDepthStencilState::Init` and returns the header in `RAX`; `RDI` is
overwritten with the allocation size without being read. Details and offsets
are in
[knowledge/gfx/state/_GfxCreateDepthStencilState.md](knowledge/gfx/state/_GfxCreateDepthStencilState.md#verified-live-contract-2026-12-10).

### Admission and observation

The reconstructed library is inert unless the operator-admitted executable
digest is present; otherwise a mismatched image, an unpatchable `__text` extent
or a refused transaction terminates the process rather than leaving the original
entry running as apparently successful G evidence.

A trace is one **retained acquisition**, and the producer and the verifier
compose. The producer builds the complete submitted scientific request first,
admits the operator-bound candidate output as the immutable artifact the process
executes, derives the one permitted effective request (the snapshot identity and
the launch environment derived from it), serializes those bytes and executes
exactly them. The process owner's `lifecycle.json` and the envelope's
`display-restoration.json` are the authoritative settlement and restoration
receipts. Pre-launch failure retains nothing and restores settings; every
post-launch outcome, including an unestablished settlement, is preserved and is
not admitted as a trusted acquisition.

The acquisition is retained under the external research destination for **both**
O and G, inside the same operator envelope as rendering capture: host-wide
launch lease, qualified background display, pinned display identities, windowed
settings, the session deadline with a cleanup reserve, and restoration. The
observer breaks at the exact resolved replacement entry after a post-load gate
and independently resolves the patched original entry to that observed address;
it never writes a breakpoint into the patched entry. Memory selectors accept
`@exit` for a region that only exists after the call, and a null return pointer
is a complete consequential observation.

`tools/trace.admit_acquisition` is the one trusted admission: confined retained
documents read and hashed once, pinned executable, execution mode and evidence
tier, the candidate artifact admission, the lifecycle and restoration receipts
and the observation itself. The retained entry and relay bytes are re-decoded
during admission and must independently resolve to the observed replacement.
The trusted comparison (`validation/function_compare.py`, dispatched as
`eu4_live_compare`) admits only those acquisitions; a candidate-workspace
document is a diagnostic, never evidence. It retains the acquisition and
observation identities with the result. Correspondence (same executable,
semantic entry, invocation, calling context, descriptor) precedes effect
comparison; the descriptor must be preserved by both executions and is bound to
the observed `RSI`, the returned object to `RAX`, and partial input/output
overlap is refused. The five bytes no original instruction writes (`0x02`,
`0x03`, `0x09`, `0x0a`, `0x0b`) are declared allocator memory; nothing else is
excluded or normalized.

### Verification actually executed

| Control | Result |
| --- | --- |
| x86-64 build | G dylib, live host and native trace controls built; deployment closure is `libSystem` + `libc++` |
| ARM64 build | the same sources compile and the native host passes |
| Native host controls | 248 checks / 0 failures (x86-64) and 244 / 0 (ARM64), including `reconstructed_gl_entry` |
| Native LLDB observer controls | the real observer against a native host: replacement breakpoint, dispatch, exit-phase object and admission in Release **and** Debug builds; original-mode observation |
| Composed offline acquisition | the real producer for O and G, the real retained admission and the real comparator over the unmodified retained output: `exact`; a mutated effect is `divergent`, a null candidate return `divergent`, a missing effect payload `incomplete` |
| Python suite | 195 tests, 4 skipped, 0 failures |
| DSH integration | 12/12, including the composed O → G → comparison dispatch and the session guard |
| Development qualification self-test | 14/14 cases `exact`; aggregate `fail` by design (not independent) |
| Cold verification | `dsh-capture-464bn285`, `dsh-metal-08_85t3f`, `dsh-metal-cx8lb8rf` all `ok` |
| Authentic EU4 execution in G | performed in one authorized bounded session (below) |

The observer controls found and corrected three real defects: an asynchronous
launch race that hid the inserted module, the incompatibility of a breakpoint at
the patched original entry with the installer's byte verification, and a stack
check derived from the requested register list instead of the frame. The
composition correction (S01–S12) removed a producer/verifier mismatch that the
previous isolated controls could not expose: a missing retained field, digests
computed before the request was complete, settlement read from the wrong
document, and dispatch verified from a declared target instead of the retained
bytes. The primary control now runs the real producer, the real admission and
the real comparator over the unmodified retained output.

### Authentic O/G cycle (2026-12-10, authorized bounded session)

One operator-authorized bounded native session (45-minute deadline, 120-second
launch limit) ran the maintained `eu4_trace` and `eu4_live_compare` tools with
the established operator binding (pinned executable, original observer, display
procedure, display libraries, window probe) plus
`--live-candidate-gl .build/x86_64/libeu4-gl-live.dylib`. Only the session
report is summarized here; the acquisitions are retained under
`$EU4_EVIDENCE_ROOT/research/`.

| Step | Evidence |
| --- | --- |
| O | `dsh-trace-yx6oh_le`: `authentic-original`; entry `0x15e9d61` reached from `CGraphics::InitGfx` (return `0x149aed6`), descriptor and object observed, request `224d4aae…`, observation `88955efb…` |
| G | `dsh-trace-4igy448d`: `authentic-candidate`, admitted snapshot `79aab6b4…` (UUID `1C32D865-BDA6-34E2-9702-2E1FC6BD7C10`), dispatch target `0x10ead61d0` = module load `0x10ead5000` + symbol offset `4560`; request `698aedd1…`, observation `fc8f4b91…` |
| O/G exact | `exact`; only the five unwritten offsets excluded |
| Deliberate defect | `compare_function` in `renderer/engine/gfx_state.cpp` returned `kGLAlways`; artifact `242b3a69…`; acquisition `dsh-trace-3a7q0fm6`; differential **`divergent`**: consequential object byte `0x04` `0x03`→`0x07` (depth comparison `0x203`→`0x207`) |
| Restore | defect reverted, artifact byte-identical to `79aab6b4…`; acquisition `dsh-trace-n1fxig0k`; differential **`exact`** |

Exact identities (full digests, source contexts, the session's launch command
and the cold re-comparisons) are retained in
`$EU4_EVIDENCE_ROOT/research/a2a-authentic-20261210/` (`identities.json`,
`launch-command.txt`, `session.jsonl`, `verification/`). The session ran the
trusted integration checkout at `37fde05f2a201919cf2e0dc6aa31e7a87b69136f`
with the candidate worktree at the same commit; the clean and restored G
artifact is
`79aab6b4be5c5e6d2bf0b6a63770abfc0ebef92d0735fb85e305b017ebd111d2` and the
deliberately defective artifact is
`242b3a6975ee63f9b86fc6e8c03b6a387ad3d13b0343d90a5955502b4c524ecb`.

Cold re-verification from the trusted integration checkout reproduces
`exact` / `divergent` / `exact` over the retained acquisitions. All four
successful acquisitions record captured observations, verified termination,
restored settings and display restoration; the candidate source was clean for
the clean acquisitions and `worktree_dirty: true` only for the deliberate
defect.

**Acceptance level: L3.** The reconstructed G entry executed inside authentic
EU4 (the patched entry resolves to the admitted snapshot and the observed
frame is that replacement), and trusted live O/G correspondence with exact
consequential effects is established for `_GfxCreateDepthStencilState`. This
was the first authentic O/G differential of the reconstruction methodology; the
Metal extension and the complete O/G/M A4 cycle are recorded below (L5).

**Operational findings from the session.** The authenticated observer surfaced
two real integration defects that the native controls could not: a JSON-encoded
array from the model was iterated character by character (fixed by parsing and
validating arrays at the tool boundary), and an LLDB name breakpoint cannot
resolve EU4's local symbols (both modes now gate on `main` after dyld and break
at the exact entry address). The first authenticated launch exceeded the
per-experiment budget on a cold start; the identical request succeeded on
retry. A cold first run should therefore be expected to be retried, or the
session limit should be used in full.

**Final integration corrections (U01–U04).** Settlement is conservative at the
attempt boundary: immediately before the execution owner is invoked the attempt
is recorded with unestablished settlement, and only an explicit
`launch_possible: false` refines it to verified pre-launch failure; a missing,
malformed or incomplete receipt preserves the evidence and forbids restoration.
The request records the configured launch limit while the lifecycle receipt
carries the effective deadline (preparation consumes the session budget, the
launch limit restarts at launch, as in A1). The UUID helper selects the
executing x86-64 slice from the parsed architecture field (the path is not
evidence of the slice), and a contradictory lifecycle receipt cannot establish
settlement. The comparator revision uses the bounded
process runner and the capture path reuses the shared budget owner. The
producer tests are consolidated onto the production fixture
(194 tests total, net −58 lines).

**Localized corrective pass (T01–T07).** The session deadline is now converted
from wall-clock to the monotonic domain through one shared remaining-budget
calculation; a missing lifecycle receipt after an attempted launch is
unestablished settlement that preserves the evidence and forbids restoration;
the launch lease descriptors are inherited by the LLDB process; debugger
detachment no longer counts as termination; the trusted acquisition boundary is
`admit_acquisition` itself; the artifact identity is verified once through the
shared owner; and the differential records the comparator revision. Controls
cover a session budget shorter than the experiment limit, a closed session, a
missing lifecycle receipt after launch, and the budget conversion.

### Deferred scope

Metal-live **function observation** is implemented and exercised for
`_GfxCreateDepthStencilState`; the `eu4_trace` mode enumeration is `gl`,
`gl-live` and `metal-live`. It is not a general Metal wrapper observer. O/M and
G/M are established for the depth-state capability. A2b/A3b remain deferred.

### Outstanding approvals

1. **Source budget.** The change adds **+2,208** maintained lines against the
   47,622 baseline (**49,830**): **+1,115** enabling and **+1,093** tests and
   controls. The final U pass contracted the producer tests onto the shared
   fixture and simplified settlement (net −58 lines: 118 added, 176 deleted).
   Per-file attribution is in the canonical census, not duplicated here. The
   exact measured implementation is approved in
   [knowledge/a2a-integration-authorization.md](knowledge/a2a-integration-authorization.md); see
   [budget.md](budget-history.md#a2a-live-reconstructed-opengl-census).
2. **Trusted observation admission.** The observer admission, the retained
   acquisition record and the A3a differential were approved for the L3 O/G
   scope in
   [knowledge/a2a-integration-authorization.md](knowledge/a2a-integration-authorization.md).
   The Metal extension is retrospectively accepted in
   [knowledge/metal-function-observation-authorization.md](knowledge/metal-function-observation-authorization.md).
3. **Scientific acceptance and integration.** The authentic O/G result (L3) is
   preserved. The complete O/G/M cycle reaches **L5**, accepted retrospectively
   on 2026-12-11; see
   [A3a completion](#a3a-completion--first-autonomous-ogm-cycle-2026-12-10).
   Final integration authorization remains pending.

### Pre-existing native flake

Under Rosetta on this host, `.build/x86_64/eu4-live-host` segfaults
intermittently. The unmodified base commit `8749848a` reproduces it (14 of 30
runs); the crashing thread is translated Rosetta/CoreAnimation code with no
repository frames, ARM64 is stable, and under a quiet system it did not recur in
40 consecutive runs. It is not a deterministic regression of this change, and a
rerun passes.

### Limitations

- Object lifetime through the original consumer and destroy path remains
  established statically and by the native ABI control only, not by an
  authentic continuation in this CPU-side cycle.
- Original and replacement observations break at the exact entry address after
  the post-load gate; the declared RVA is checked against the resolved entry.
  That the selected authentic EU4 function is not reached before the gate is
  unverified (the native controls prove the mechanism, not the startup order).
- Display placement is verified before launch and observed at the deferred
  invocation stop; it is not continuously monitored for the whole process.
- The launch lease descriptors are inherited by the LLDB process through the
  shared runner; whether debugserver and the debuggee further inherit them is
  not demonstrated. The existing-game refusal and PID-based emergency cleanup
  remain the compensating mechanisms, as in A1.
- The Metal function-observation path is exercised only for
  `_GfxCreateDepthStencilState`; it is not a general Metal wrapper observer.
- Historical original-only trace documents remain admissible for their existing
  diagnostic uses; they are not elevated to the trusted correspondence scope.

## A3a completion — first autonomous O/G/M cycle (2026-12-10)

**Acceptance level: L5 (operator-accepted retrospectively on 2026-12-11).** The reconstructed `_GfxCreateDepthStencilState`
executed in authentic original, reconstructed-GL and exclusive-Metal EU4; all
three clean correspondences are `exact`, a meaningful temporary reconstruction
defect was detected as `divergent` in both Metal pairs, the restored artifact
re-established `exact`, and the approved validator returned an independent
**pass**. The W01–W06 corrective pass is applied and the corrected admission was
re-qualified; the operator's retrospective reconciliation is recorded in
[knowledge/metal-function-observation-authorization.md](knowledge/metal-function-observation-authorization.md).
The O/G L3 result is preserved; this section supersedes the A2a "Metal absent"
limitation. The operator accepted the L5 result, trusted boundary, measured
budget exception and two-window exception retrospectively; **final integration
authorization remains pending**.

### Implementation

The maintained function-observation route now has three admitted modes:
`gl` (O), `gl-live` (G, from `--live-candidate-gl`) and `metal-live` (M, from
the operator-bound evolving `--live-candidate-metal`). The Metal path reuses the
existing exclusive-Metal launch configuration and native report rather than
adding a second process-control or observation mechanism:

- `renderer/live/eu4_metal_live.mm` keeps one wrapper body for the depth-state
  replacement and gives it a stable exported identity,
  `eu4_metal_live_create_depth_stencil_state`, which the patch inventory
  installs at `0x15e9d61`; the active-master, descriptor and ownership checks,
  the caller capture and the shared `gfx_create_depth_state` semantics are
  unchanged.
- `tools/trace.py` derives the one `eu4-metal-live/v1` configuration from the
  admitted snapshot, executable and acquisition-confined report path, retains
  the config and report with the acquisition, and re-admits them with identity,
  milestone order, active context and initialization-witness checks. Trusted M
  observation is deliberately limited to `_GfxCreateDepthStencilState` at
  `0x15e9d61` through `eu4_metal_live_create_depth_stencil_state`; the same
  predicate runs before launch and at retained admission. The retained report
  is hashed, parsed and evaluated once.
- `validation/function_compare.py` admits exactly O/G, O/M and G/M with mode and
  evidence-tier agreement; this is the same depth-state contract, not a
  Metal-specific comparator. Three ordinary receipts establish O/G/M.
- `dsh/plugin/tools.js` forwards the mode-selected operator candidate and never
  inherits the rendering capture candidate into O or G.

### Verification

| Control | Result |
| --- | --- |
| x86-64 and ARM64 native hosts | build and pass |
| Exported Metal replacement identity | the dylib exports `eu4_metal_live_create_depth_stencil_state` and the `0x15e9d61` inventory row resolves to it |
| Composed producer for O, G and M | real request construction, snapshot admission, Metal config/report retention, cold admission and comparison; M scope, report, role and configuration mutations are refused |
| Corrected admission | clean O/G/M re-admitted and all seven dispositions reproduced from `c08800d9` (`verification-x/`) |
| Python suite | 201 tests, 4 skipped, 0 failures |
| DSH integration | 13/13, including the three-mode dispatch and Metal-candidate refusal |
| Development self-test | not substituted for independent qualification |

### Authentic campaign

Two bounded native DSH windows ran the maintained tools with the established
operator binding. Window 1 ran 22:11:32–22:25:22Z (configured deadline
22:56:31Z) through the restored acquisition; window 2 ran 22:26:35–22:33:46Z
(configured deadline 22:54:33Z) and completed the fallback defect and
qualification. Both lie inside the original absolute deadline; the split is a
headless continuation limitation, not a different scientific scope. The first
window ended because the agent ended its turn to wait for a checkpoint after the
turn had already reached the settled clean HEAD.

| Step | Evidence |
| --- | --- |
| O | `dsh-trace-q_lwhbsd`; request `224d4aae…`, observation `e9e76a4b…`; caller `CGraphics::InitGfx` return `0x149aed6` |
| G | `dsh-trace-4a140cx7`; artifact `79aab6b4…`, module UUID `1C32D865-BDA6-34E2-9702-2E1FC6BD7C10`; request `4ecc7605…`, observation `b9434e1b…` |
| G attempt refused | `dsh-trace-4epwpwdi` observed the other `InitGfx` callsite `0x149aef4`; the pair was `incomparable` and was retried, not coerced |
| M clean | `dsh-trace-a9pmmr7o`; artifact `e01ca99e…`, module UUID `41FB95D2-ED42-387E-AB26-CBC735F0BD6E`; report `initialized`, `context_active`, zero GL/invariant counters; request `9376b5f2…`, observation `9e62486b…` |
| M defect (preferred mutation) | `dsh-trace-aydx15dh`; `compare_function → kGLAlways` failed the unchanged initialization witness before an admitted observation; retained, not compared |
| M defect (used) | `dsh-trace-zoflx2a2`; truncated descriptor copy (`0x28 → 0x24` bytes), artifact `0295119b…`; request `cc79a46d…`, observation `65e28c57…` |
| M restored after preferred defect | `dsh-trace-5ido7sci`; artifact byte-identical `e01ca99e…`; O/M and G/M `exact` |
| M restored after used defect | `dsh-trace-lnv13sj4`; artifact byte-identical `e01ca99e…`; the seven dispositions use this post-used-defect restoration |

Cold re-admission from the trusted checkout reproduced all seven required
dispositions:

| Pair | Disposition |
| --- | --- |
| clean O/G | `exact` |
| clean O/M | `exact` |
| clean G/M | `exact` |
| defective O/M | `divergent` — descriptor copy missing; object byte `0x48` `0x07`→`0x00` |
| defective G/M | `divergent` — same findings |
| restored O/M | `exact` |
| restored G/M | `exact` |

### Defect choice

The previously established `compare_function → kGLAlways` mutation is the
preferred control, but the admitted start-up depth descriptor is byte-identical
to the pinned default. The Metal initialization witness validates those first
`0x24` effect bytes, so the mutation aborted initialization before the
constructor returned; the retained acquisition was refused rather than
weakened. The used defect truncates the descriptor copy at object offset
`+0x24`, which is outside the initialization snapshot and inside the compared
consequential contract. It is a meaningful reconstruction defect, required no
admission or initialization change, and was detected in both Metal pairs.

### Independent qualification

`eu4_qualify` from the approved validator `951c4e45…` at the corrected clean
candidate `c08800d9…` returned **verdict pass**, `independent: true`, 14/14
cases `exact`; receipt
`$EU4_EVIDENCE_ROOT/qualification/dsh-x-1796945961/qualification.json`
(sha256 `d926a67a…`), retained in the campaign record as `qualification.json`.
Earlier receipts are retained separately. This is independent qualification,
not the development self-test.

### Retained evidence

The campaign record is
`$EU4_EVIDENCE_ROOT/research/a3a-authentic-20261210/`: `identities.json`, both
launch tasks and the launcher description, both DSH session logs, the
qualification receipt and `verification/` with all seven cold re-admissions.
The trusted integration revision is `bba84cda…`; the approved validator is
`951c4e45…`. The exact per-file source census is in
[budget.md](budget-history.md#a3a-metal-function-observation-census).

### Scope and limitations

- This establishes reconstructed CPU-side depth-state creation in exclusive
  Metal. It does not establish Metal rendering output equivalence, GPU
  application of the depth state, downstream object lifetime through the
  original consumer/destroy path, or general Metal wrapper observation. The
  trusted M scope is enforced to the one verified wrapper.
- The M report is written at initialization and the debugger-directed stop is
  not a rendering shutdown or checkpoint; only the initialization-boundary
  evidence is claimed.
- The first G attempt observed the other `InitGfx` callsite and was
  `incomparable`; identical selectors can reach either callsite, so
  correspondence must be checked and a retry performed rather than normalized.
- The first M defect attempt hit a transient LLDB step-out boundary and was
  refused; the identical request succeeded on retry. Both outcomes are
  retained.
- The campaign used two DSH launcher windows because the first headless turn
  ended before continuation was armed; the second completed the fallback defect
  and qualification. Both windows stayed inside the original absolute deadline.
  The bounded-session continuation limitation is operational, not a scientific
  substitution.

## Stage E.3b first engine-driven boundary checkpoint

### Historical authentic observation

Authentic bounded live sessions (operator-authorized, BetterDisplay background
display, §12 procedure) advanced the exclusive-Metal frontier from the accepted
E.3a initialization to the **first engine-originated clear through the Metal
backend**. The pre-corrective artifact (x86-64 dylib SHA-256
`cd463d6290d5d2800e30ee86c828277833175455acff93b82c38bbd1a9cba193`) passed
**accepted checkpoint** at `_GfxClear` (RVA `0x15ea552`, caller `0xedfbef` in
`CEU3Graphics::ShowBasicLoadText` through tail-called
`CGraphics::ClearScene`; the earlier `LoadLoadingScreens` attribution was
superseded on 2026-12-11 by authentic trace `dsh-trace-4zbqx12u`). The
observation is retained at
`$EU4_EVIDENCE_ROOT/research/dsh-metal-4rue2oby/metal-live`:

| Record | SHA-256 |
| --- | --- |
| Native report | `21266fa0baf8faa278210c346db08513abf42af2543494a011e6e50f0716b1fd` |
| Launch receipt | `a86a40fd243411a7a8aa29d59fabc65fb2fc346272624faa179587514d644f5d` |
| Checkpoint image (`1728x1117` BGRA8) | `f76f6c897c6e9d8412dabe16f1c24f41f96220b67360d1831b8fff119ff6712e` |
| Checkpoint witness | `0c162047adea87d33d0ba3958361af2ad4414bf52b05031c2f87478ea483103d` |
| Config / request binding | `543890acbebe0c921bf1abfcfe210fe867b2ded477d66a1d234f7fbe69f91f98` |

The witness records a full default-backbuffer clear (mask `17664`; color
`[0,0,1,0]`, depth `1`, stencil `0`), prior color/depth/stencil `undefined`,
one executed operation, and no terminal failure. Process termination was
natural zero and reaped; settings and display restoration were verified. Cold
verification admitted it under the **prior** implementation.

This observation was produced by the pre-corrective live shim and a v1 prepared
index. The corrected verifier requires the v2 document/observation provenance
and intentionally does not re-admit the historical index. The observation
remains valid for its own artifact; it is not acceptance of the corrected
implementation.

### Consolidation (2026-12-09)

**Superseded:** this intermediate record predates the T01–T11/T09 pass and the
authentic `dsh-metal-jf2potu8` checkpoint. Its pending statements describe only
this historical intermediate; the final identities and acceptance are below.

The specialized observation/preparation/verification pipeline introduced by the
correction is retired at source commit
`f1fe969b2a8954be2b7b0464b3e0286b9b3f80aa`. The consolidated x86-64 live artifact
is `5b1a0e8302a23679bd755d21c1de608c8b303fa18ccac0bd8e413072b0b563de`
(linker map `9bc1865453e0b510862140075e8ef7a3444e712720601b6bf07175b052d07763`);
it has **not** been executed live. Authentic acceptance of the consolidated
artifact is therefore **pending**: no new bounded live session was authorized.

Removed: the maintained `prepare_shaders` builder, `_shader_observation` and
`_verify_prepared` verifier, the second GLSL/uniform parser, the
error-message-driven translation retry, the observation-only link/manifest and
the retained prepared-index v2 research metadata. Retained: the adapter-owned
shader registry, per-header stage ownership, canonical Metal program
association, shared program parser, runtime prepared-association admission,
texture/GL/layout admission and incremental Metal execution. Discovery,
interface investigation, translation and evidence preparation are owned by the
research workbench/agent; the runtime consumes only a digest-bound prepared
association.

| Finding | Consolidation disposition |
| --- | --- |
| S01/S02/S03/S06/S08 | The specialized observation/preparation/verification path is retired rather than maintained as a second pipeline. The runtime association binds stage, interface and document identities. A fresh diagnostic observation and a research-owned association are required before corrected authentic admission; historical evidence is not rewritten. |
| S04/S05 | Layout admission checks adapter registration, readability and lifecycle before dereference; the decoder uses retained E.0a bytes, separates the divisor byte from normalization and rejects truncated names. |
| S07 | One runtime prepared-association contract; duplicate full-closure verification is gone; observation plus prepared input and non-checkpoint prepared input are refused. |
| S09 | Texture validation completes before staging; header and projection status publish after backend success; repeated terminal 1x1 levels are refused; projected textures are refused by the sampleable lookup. |
| S10 | Adapter API narrowed; cancellation is unpublished-only; one owned stage copy; prepared metadata reduced to runtime fields. |

### T01–T11 corrective (2026-12-09)

Source commit `6f98e9f79d3ce67604c65a794ef4e308136f41c6`; consolidated x86-64
artifact `ab7cf76bf85253a1535fd2840cbd5a98d877343f09660e1bd2f8bb7e64f5564b`
(linker map `0d08245d8886accbc54c04ac881d8540c0a2bd2dd98903af73c8937b625f4a7b`). The authentic consolidated checkpoint is accepted in
run `dsh-metal-jf2potu8`; see below.

| Finding | Resolution |
| --- | --- |
| T01 | A concrete research work order with existing translator/evidence commands is documented in E.0b. The authentic run used the retained `28jo5l6w` shader sources and prepared programs; live stage/interface matching admitted them without a fresh instrumentation build. Scope is the loading-screen clear; no fresh observation was acquired. |
| T02 | The association `artifact` names the individual version-2 program document; the version-1 translator root index is offline-only and is not consumed by the runtime. E.0b is corrected. |
| T03 | `_verify_association_closure` verifies the exact document, MSL files and observation report during preparation and cold verification; mutation tests cover document, MSL and missing report. |
| T04 | `synthetic` is a required boolean; `true` is refused by the live runtime; false is not treated as proof, and the research closure owns provenance. |
| T05 | **Withdrawn:** retained evidence shows engine link names are format/convention names (`in_TEXCOORD%d`, `in_COLOR`) while translated source names are `in_TEXCOORD0`, `in_PDX_COLOR`; the record does not carry the format argument. Exact-name matching and `%d`-by-index expansion reject the authentic interface. The raw engine name and location/components ABI are retained; the native fixture exercises `in_TEXCOORD%d` against `in_TEXCOORD0`. |
| T06 | The layout collection is terminator-scanned within a bounded extent; one-time admission uses an explicit lifecycle bit, covering zero-element layouts. |
| T07 | The populated-layout control supplies a valid collection; the cancellation control explicitly attempts cancellation of the published record and verifies capacity remains occupied. |
| T08 | Native positive and negative prepared-admission controls cover valid admission, repeated link, wrong document, stage, interface and name, duplicate association and synthetic refusal. |
| T09 | Resolved: the adapter owns prepared-association documents, their byte lifetimes and stage/interface matching; the shim supplies the reached identity. The T09 artifact reached the authentic checkpoint in run `jf2potu8`. |
| T10 | Projection is published during texture creation; the destination extent is checked; raw/sampleable lookup internals are consolidated. |
| T11 | Retired raw digest, shader-index metadata and stale observation comments are removed. |

### Shader frontier and scope

The reached frontier remains:

| Boundary | RVA | Caller / path |
| --- | --- | --- |
| `_GfxCreateVertexBuffer` | `0x15ebcb3` | `CPdxParticleObject::OnResetDevice` (`0x14d44e4`) |
| `_GfxSetViewPort` | `0x15ea4f8` | end of `CGraphics::InitGfx` (`0x149b21f`) |
| `_GfxCreateTexture` | `0x15ec61d` | `CEU3Graphics::LoadLoadingScreens` (`0xedf2ee`) |
| `_GfxCreateSampler` | `0x15ecf12` | `CreateSamplers` (`0x15120c5`) |
| `_GfxCreateShader` | `0x15eae97` | `CreateEffectFromFileNew` (`0x1511e8d`) |
| `_GfxAddVertexShader` | `0x15eafae` | `CreateEffectFromFileNew` (`0x1511eba`) |
| `_GfxAddPixelShader` | `0x15eb425` | `CreateEffectFromFileNew` (`0x1511f18`) |
| `_GfxLinkShader` | `0x15eb884` | `CreateEffectFromFileNew` (`0x1511f76`) |
| `_GfxClear` | `0x15ea552` | `CEU3Graphics::ShowBasicLoadText` via `CGraphics::ClearScene` (`0xedfbef`) |

The retained runtime prepared-association path binds the exact program document,
stage identities, checked engine-interface identity and storage bound. It has no
maintained builder in this iteration: the historical observation cannot feed it,
and a fresh diagnostic observation plus a research-owned association are
required. The startup texture formats remain `9` (`GL_RGB`/`GL_BGR`) and `11`
(`GL_RGBA8`/`GL_BGRA`); a multi-level texture is projected to its base level and
retains an explicit incomplete-storage status. No operation sampled it before
the historical clear.

This remains an **integration checkpoint scope**, not a causally qualified
rendering checkpoint: the default back buffer is undefined before the clear, no
draw was reached, and shader/texture admissions are integration-only. Causal
omission, sampler orientation, mip-chain sampling and E.3c presentation remain
gated. The corrected artifact still requires an authorized live acceptance run.

### U01–U10 narrow corrective (2026-12-09)

**Superseded by V01–V06:** this intermediate changed native code and was not
live-confirmed; its identities and wording are retained for history only.

Source commit `9ca942ebf8ad13ff6353392c349a605c33fefbf5`; candidate x86-64
artifact `b74c43d2be241012665df07103e966e11efc8fb36d94195c28443a5d8076166e`
(linker map `5bbf087e2964833d4095c73554612bf10b291a3d9f778800f77527d11683ba53`).
The candidate has **not** been executed live; the accepted authentic run
remains `jf2potu8` for artifact `ab7cf76b…`. The candidate changes native code,
so it does not inherit that acceptance; a confirmation run is pending
authorization.

| Finding | Resolution |
| --- | --- |
| U01 | `research-receipt.json` (`5507e17a…`) binds the historical observation, link records, canonical interface derivation, program/MSL digests and association; the live run confirms stage/interface/layout admission. Source-to-translated semantic equivalence remains unqualified. |
| U02 | Stale “fresh observation required”, “pending acceptance” and “no closure verifier” statements are removed or marked historical; E.0b records the actual retained-input experiment. |
| U03 | Offline/native admission agree: v1, non-synthetic, 16-program cap, engine digest, source-pair uniqueness and exact storage-bound equality. |
| U04 | Native controls explicitly demonstrate structural admission only; the placeholder MSL is not compiled and no compilation/execution is claimed. |
| U05 | Negative controls assert the intended reason and unchanged header/adapter state; repeated-link refusal retains the association. |
| U06 | Prepared association is immutable over the adapter lifetime; explicit clearing is test-only/shutdown/rollback. |
| U07 | Prepared storage uses the bounded reservation policy and is published only after complete admission. |
| U08 | Original layout-header offsets are interpreted in the engine seam; the adapter keeps only the lifecycle bit. |
| U09 | Shader readiness, stage identity and prepared matching are one adapter operation; the prepared match operation remains the one admission path. The raw `shader_digest` accessor is retained but has no caller (A0 finding; a bounded contraction candidate). |
| U10 | The final identity table below records complete identities and distinguishes the accepted artifact from the unconfirmed candidate. |

### V01–V06 final bounded correction (2026-12-09)

Source commit `5aa9c4b15461e951c6a83bda3babf09d296e12e7`; final x86-64
artifact `31fbbc9bd643de8aab2546f0508ddb4a042d4e4046af4d0a9eedcfb9605604c8`
(linker map `cab464ad39a02067a89ec75685358a58df9eac814e61c4110ede5a60c5191feb`).
The authentic final confirmation run `dsh-metal-08_85t3f` accepted the
checkpoint; the prior `jf2potu8`/`ab7cf76b` acceptance remains historical.

| Finding | Resolution |
| --- | --- |
| V01 | Registered readiness is checked before decoding the original shader header; layout registration/lifecycle is checked before reading header offsets. Unregistered-header controls refuse before layout decoding. |
| V02 | Malformed association/program documents, boolean bounds, non-string stage paths and absolute/traversing paths produce classified failures; Python controls cover each. |
| V03 | Prepared-load and backend admission preserve `Eu4Status`: execution/allocation failure stops as `execution_failed`, unsupported/admission refusal as a boundary. Injected backend failure control asserts the classification. |
| V04 | The retained research receipt was locally verified: 48 checks, all passing; `research-receipt-verification.json` SHA-256 `4f07b784f03611472446f6c4a25f122243dd726c85681931a30d5bad66e5a946`. |
| V05 | The native positive fixture remains explicitly structural admission only; no compilation or execution is claimed. |
| V06 | Documentation points to the authoritative identity table; budget rows now sum to the reported total, with a finer live-runtime breakdown and retirement conditions. |

### Authentic consolidated checkpoint

Run `dsh-metal-08_85t3f` (source `5aa9c4b1`, artifact `31fbbc9b…`) reached
`_GfxClear` at `0x15ea552` with `status: stopped`,
`boundary_kind: planned_checkpoint`, `ops_executed: 1`, `checkpoint_reached:
true`. The 1728x1117 BGRA8 image SHA-256 is
`f76f6c897c6e9d8412dabe16f1c24f41f96220b67360d1831b8fff119ff6712e`, matching
the historical first-clear image. The launch was isolated, loaded, settings
and display restored, and cold verification returned `accepted_checkpoint`
with no problems.

The prepared association (`d3e347…`) is derived from the retained `28jo5l6w`
shader sources and program documents; the live runtime matched their stage and
interface identities exactly. This is an authentic consolidated execution,
not a fresh observation and not independent qualification. The evidence is
retained at `$EU4_EVIDENCE_ROOT/research/dsh-metal-08_85t3f/metal-live`
(report `466714c8…`, witness `ec9e1802…`, verification `d7e24a03…`). The
prior `jf2potu8`/`ab7cf76b` and `ok2jck14`/`e8ff15ad` acceptances remain
historical; all three clear images are identical. Scope is an authentic
integration clear with structural shader admission; no authentic draw, full
mip-chain sampling or E.3c presentation is claimed.

### Final E.3b identities

| Record | SHA-256 / identity |
| --- | --- |
| Final accepted source | `5aa9c4b15461e951c6a83bda3babf09d296e12e7` |
| Final accepted artifact | `31fbbc9bd643de8aab2546f0508ddb4a042d4e4046af4d0a9eedcfb9605604c8` |
| Final accepted linker map | `cab464ad39a02067a89ec75685358a58df9eac814e61c4110ede5a60c5191feb` |
| Previous accepted source | `6f98e9f79d3ce67604c65a794ef4e308136f41c6` |
| Previous accepted artifact | `ab7cf76bf85253a1535fd2840cbd5a98d877343f09660e1bd2f8bb7e64f5564b` |
| Previous accepted linker map | `0d08245d8886accbc54c04ac881d8540c0a2bd2dd98903af73c8937b625f4a7b` |
| Prepared association | `d3e347143812540e4436569faecc25859d86dbd443c34d6199d9ad5a8e4bef34` |
| Research receipt | `5507e17acb37267ec971a19cb34a220ad76012e2255a58584fb24bb008387650` |
| Research builder | `ba2bbdd593b3a16d61dbbeb3cfb4742f2fef83fa9d4eaf46594b9eeb18680279` |
| Request | `54530e6a841c420e184b392356e9dfe7051fc994242d8b9d1c5de06328b73466` |
| Configuration | `16f9eeac506cdd4e7e6808a126d2050f7f8c21a48a82a1893f3ad4a3b2b66f07` |
| Launch receipt | `6181f3917c1bdc1cebc3c1d04ee05d0378924978c9c6fd2bec74d431fb2faeef` |
| Native report | `466714c8006cce4864082e1141fa75790363cfc0e32d8e544776c74bc1179c40` |
| Checkpoint image | `f76f6c897c6e9d8412dabe16f1c24f41f96220b67360d1831b8fff119ff6712e` |
| Checkpoint witness | `ec9e18023a0154be337c0852e7ebfcce332453749db485c03be271949b026dbd` |
| Cold verification | `d7e24a03435c3d3ccc00e580d7c9ed2bef956a978c741095187b608d63b712ad` |
| Research-receipt verification | `4f07b784f03611472446f6c4a25f122243dd726c85681931a30d5bad66e5a946` |
| Final qualification | `05ba2fbfd5f91c06fa491c2308e06194cb1318cc8680d9b6ac3eca795c6ae64b` |
| Previous accepted qualification | `cb667c5bd0a2335e7889b7367a2aaa31ac295cc3bcfe6c0aea642e0898738051` |

The research receipt binds the historical observation, link records, canonical
interface derivation, program/MSL digests and association; the live confirmation
binds the final run. Translation semantic equivalence and draw execution are not
claimed.

### Verification

The final corrective source ran 152 Python tests with 0 failures and 13 declared
skips (unprovisioned Ghidra/JDK and platform/toolchain-dependent cases). Native
live controls passed on x86-64 (242 checks), ARM64 (238 checks) and ARM64
AddressSanitizer with stack-use-after-return detection (238 checks). The live
linker map excludes the finite replay path and includes the shared parser.

Independent renderer qualification from approved validator
`951c4e458d215de36d9179bde7f1209246809abc` returned `pass`,
`independent: true`, `focused: false`, with all 14 mandatory cases `exact` for
candidate `5aa9c4b15461e951c6a83bda3babf09d296e12e7`. The receipt is
`$EU4_EVIDENCE_ROOT/qualification/stage-e3b-v-5aa9c4b1/qualification.json`,
SHA-256 `05ba2fbfd5f91c06fa491c2308e06194cb1318cc8680d9b6ac3eca795c6ae64b`.
The accepted `jf2potu8` artifact was independently qualified earlier at
`6f98e9f7`.
This qualification covers the renderer regression corpus; it does not
independently qualify the live shim, prepared-association closure or an
authentic checkpoint.

### Budget

Measured census is **46,624 maintained LOC** after the W01/W02
verification-only cleanup. The approved production implementation remains
**46,584**, **+1,779** over the intermediate E.3b boundary (`44,805`); the
cleanup adds **40** verification-only lines (verifier +10, native control +1,
Python controls +29) and does not change the accepted artifact. The T01–T11/
T09/U/V pass added **530** over the prior consolidation (`46,054`). The
review's **+500** target is missed by **1,279**; no L17–L24 net saving was
achieved. The operator granted the E.3b residual budget exception for the
46,584 implementation and scope on 2026-12-09; the +40 cleanup delta is for
acknowledgment. Merge and E.3c remain separate operator decisions.

Earlier attempts retain the intermediate frontiers and pre-correction
artifacts (`dsh-metal-3a353w7_`, `6spv8jl4`, `tzflkhbv`, `h_m98ule`,
`t6feeb6e`, `xrlnj04y`, `5deqqbqp`, `nrzrgb39`, `b78j6h_p`, `5fug8bl4`,
`h1r86lmi`, `krk68sdw`, `o5c_p1rj`, `fp9cu551`, `6whdk4qq`, `lal33d6j`,
`28jo5l6w`); each is scoped to its own artifact. The E.3a `ca1e129a`
acceptance remains scoped to its original artifact.

## Stage E.3a exclusive live Metal initialization

The corrected `ca1e129a` artifact passed bounded authentic initialization
acceptance. The diagnostic run established the earlier startup dispatch
cause.
The [Metal init interface](knowledge/gfx/metal-init-interface.md) owns the
default-state and reset semantics. The [dispatch audit](knowledge/gfx/e0d-live-patching-abi.md#audit-evidence)
covers all 70 binary windows. The [acquisition record](knowledge/gfx/e3-exclusive-live-boundary.md#e3-14-resolution-and-retained-authentic-observation)
states the scope of the earlier authentic run and the witness now required.

- Native initialization controls ran on ARM64 (187 checks), under ARM64
  AddressSanitizer with stack-use-after-return detection (187), and on
  x86-64 under Rosetta (191). The controls invoke splash, reset, shutdown and
  destroy replacements through their declared signatures, assert the
  inventory-derived `premature_stop`/`prohibited_gl_dependency`/`gl_trap`
  classification for every ordinary guard and GL trap, and exercise null and
  foreign-header destruction for all three default-state destroy wrappers.
  Both independent blend-byte mutations failed the host oracle. The native
  fallback allocation-refusal and descriptor rejection controls each allowed
  a retry without consuming a texture index.
- Canonical x86-64 deployment dylib SHA-256
  `d21ef3b4be49f8c98af178b4a1cbebed31b1ae4a4e9c7d7cca249231f98ad5b7`.
  Linker map SHA-256
  `e040f8486012afa80fab39f56572382b28857cff7907a683712538d29c661776`.
  Interposition, executable-identity and exported-inventory controls used that
  dylib; the loaded artifact reports `114` rows, `70` binary patch sites and
  `44` interposition traps.
- The final E.3a candidate (`f5885af7`) ran 149 Python tests: 145 passed and
  4 were skipped because `GHIDRA_INSTALL`/`JAVA_HOME` were unprovisioned; all
  10 DSH integration tests passed. No retained revision-scoped record
  identifies a fully provisioned E.3a execution.
- The previous independent renderer qualification was 14/14 exact. It compiled
  the trusted host and adapter from the validator checkout and only the
  candidate backend and engine sources; that candidate closure is
  byte-identical to the qualified revision. The current development
  `renderer/adapter_metal.mm` is outside that closure. The development
  `eu4-metal-host` rendering tests exercise its normal submission paths; its
  defensive nil-command refusal was inspected but is not deliberately forced
  by a separate control. The result never executes the live initialization
  seam, which the authentic observation covers.
- The `ca1e129a` run cold-verifies with `--current` as
  `accepted_continuation` at `_GfxCreateDepthStencilState`
  (RVA `0x15e9d61`, return RVA `0x149aed6`). The
  [acceptance receipt](knowledge/gfx/e3-exclusive-live-boundary.md#accepted-authentic-initialization-on-the-corrected-artifact)
  binds the witness, process cleanup and display restoration. The retained
  `6efe060a` run and intervening diagnostic stops remain scoped to their
  original artifacts. E.3c remains gated.

The measured census at the E.3a boundary was **42,780 maintained LOC**, or
**+4,061** over `e2e6b1d5`. The
[E.3b census](budget-history.md#stage-e3b-census) records the later **+2,025**
change. The 2026-12-09 E.3b approval does not cover E.3a: no operator decision
authorizing the E.3a overrun is recorded, and the
[E.3a budget exception](budget-history.md#stage-e3a-census) remains open and **not
granted**. Operator authorization of that exception is outstanding.

## Stage E.2a incremental Metal lifecycle and clear

The [incremental backend](knowledge/renderer/incremental_execution.md) admits
empty Metal seeds, dynamic targets and programs, and canonical clear operations.
The synthetic `incremental-metal-lifecycle` case retains the E.1 sequence and
covers empty-context texture retirement, attachment definedness, target alias
sampling and retirement during a queued submission, replacement identities and
sticky failure. Each run compares nine images over ten submissions and eleven
draws. The RGB8 source has blue upper rows and black lower rows, both opaque.
The alias preserves that orientation. A masked red clear changes its upper rows
to magenta and its lower rows to red. Clearing the defined destination in a
separate submission produces opaque black.

Scratch fault builds used the retained image comparisons with the same expected
bytes. The injected edits were discarded.

| Injected fault | Detected by |
| --- | --- |
| Fast colour clear reported success without encoding | `defined-fast.bgra`, 16 mismatched pixels |
| Depth clear encoded zero instead of one | `dynamic-target.bgra`, 8 mismatched pixels |
| Stencil comparison forced to pass | `dynamic-target.bgra`, 8 mismatched pixels |
| Target sampling omitted its vertical conversion | `dynamic-alias.bgra`, 16 mismatched pixels |
| Command eligibility checked after native program preparation | Ineligible-command control returned terminal preparation failure |

The lifecycle fixture releases both stages' caller storage before the first
native draw and exercises program-table growth. The engine fixture releases
temporary uniform members before the translated program consumes them. Scratch
arm64 ASan runs reproduced the synthetic images and the retained original Sprite
image with dynamically copied constant descriptors and payloads. Borrowing
either MSL stage, the constant descriptor, the constant payload or
a uniform member in separate scratch builds caused an ASan heap-use-after-free.
The Sprite diagnostic is candidate execution over retained input. It does not
extend the mandatory lifecycle case to authentic EU4 engine execution. The
original GLSL byte copies have no post-registration consumer and their ownership
is established by implementation inspection. The Sprite result, ASan logs and
reproduction instructions are retained under
`$EU4_EVIDENCE_ROOT/research/stage-e2a-sprite-constant-ownership-b7d1ade3/`.

Independent qualification passed at candidate and approved validator
`b7d1ade3c37f4659967551be7e460864bbddd9d8` in distinct clean checkouts.
All 14 mandatory cases and 27 lifecycle image comparisons were exact. Receipt
`$EU4_EVIDENCE_ROOT/qualification/stage-e2a-b7d1ade3/qualification.json`,
SHA-256 `3c24837025ba368ee884f5302ad92b14a8bb1e0d1715fb052b9353d893b695de`.
The pre-review receipt at `c67d8c49` is retained at
`$EU4_EVIDENCE_ROOT/qualification/stage-e2a-c67d8c49/qualification.json`
(SHA-256 `7e0cfda648432086959d58e425b4643278c223270ac050e026e82226c2dbc7d9`).
The engine `_GfxClear` seam is conditional on an engine caller requiring it
and verification of the original ABI.

## Stage E.1 minimal engine seam and incremental qualification

Stage E.1 adds the pure C++20 `_GfxDraw` preparation/commit seam
(`renderer/engine/gfx_draw.{hpp,cpp}`), narrow incremental Metal replay
(`eu4_replay_metal_incremental`), and four mandatory incremental/engine
qualification cases alongside the ten existing ordered/function cases.

| Record | Result |
| --- | --- |
| Authentic incremental replay scope | Replays the isolated single-draw `offscreen-isolated-capture` (`original-eu4`) draw, state and resource payloads unchanged via `incremental-metal-draw-{x86_64,arm64}` while applying the approved `max_level = 0` texture-descriptor projection after pre-projection `eu4_gfx_mip_chain` validation (`restorations` exact, `post_vs_reference` exact, `omitted_post_vs_seed` exact, `contribution = 482,112` pixels, `submissions = 1`, `encoded_draws = 1`). Does not establish multi-draw or live engine execution. |
| Synthetic lifecycle fixture | `incremental-metal-lifecycle` verifies incremental resource creation (exact append indices `vb=0, tex=0, ib=1, repl_vb=2, repl_tex=1`), buffer/texture/index updates, omitted-update negative control, destruction, retired-identity refusal and `6/6` submission/draw counts (counted per executed `EU4_OP_DRAW`) across all 18 phases (`run-0`, `run-1`, `omit`). Synthetic evidence only. |
| Synthetic `_GfxDraw` seam fixture | `engine-seam-gfx-draw` exercises `gfx_draw_prepare`/`gfx_draw_commit_state` across a 4-region dirty/clean/retain/CPU-mutation control with pre/post-prepare byte-exact non-mutation snapshots, explicit count override, coherent 10-vec4 canary guard, null-shader no-op, complete unit-0 `MapSampler` prepare check, refused `program=99` intermediate readback `after-refusal.bgra` (red A/A top, black bottom) on `cmd1`, and final `result.bgra` A/A/B/B on `cmd2` (`submissions=2, encoded_draws=4`). Synthetic evidence only. |
| Fault-injection & unit controls | Temporary fault injections (reverted cleanly) demonstrated that encoding the refused draw into `cmd1` fails `after-refusal.bgra` (`4` green pixels in bottom-left) while leaving `result.bgra` exact; bypassing the 9-vec4 capacity limit triggers ASan `heap-buffer-overflow` and fails host/unit canary checks (`"10-vec4 canary control failed"`); and restoring fall-through dirty clearing fails `"invalid commit leaves dirty flags and retained untouched"`. All `arm64`/`x86_64` Release builds, `--engine-draw-unit` on both archs, `10/10` DSH tests, and `142` Python tests (`138` passed, `4` unprovisioned Ghidra/Java skips) pass on the qualified revision. |
| Independent qualification | Aggregate **`pass`**, all **14 of 14** mandatory cases `exact`, `independent: true`, `focused: false`. Candidate and approved clean validator both at `0032129b06c2414661ab9f1dbdb38989f95559b3` in distinct clean checkouts (`/private/tmp/eu4-e1-cand-0032129b` and `/private/tmp/eu4-e1-val-0032129b`). Receipt: `$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`, SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`. |
| Approved source-budget exception | Operator-approved Stage E.1 exception: **`+2,079` net LOC** over `f473d4ed` (`38,109` maintained LOC; `+401` scientific candidate closure in `gfx_draw.{hpp,cpp}`; [budget.md](budget-history.md#stage-e1-approved-census-and-budget-exception)). The documentation-only follow-ups were included in PR #346, merged at `6a8b0784`. |

<a id="continuous-rendering-acquisition-draft"></a>

## Continuous rendering acquisition

[PR #340](https://github.com/HagbardCel/eu4-mac-perf/pull/340) extends
the `e1970860` baseline. This first set of receipts applies to
`11dede72cb2f005c820dabb05601f6e1c7475ff2`. The original experiments are
recorded in [Authorized original experiments](#authorized-original-experiments).
The frozen candidate is covered by [Final acceptance](#final-acquisition-acceptance).

| Record | Result |
| --- | --- |
| Native capture controls | x86-64 single draw, selected multi-draw submission, indexed input, resolver-routed buffer mutation, partial clear, operation and byte limits, unsupported-state forwarding and corrupt evidence controls passed. Removing the load-bearing buffer mutation changes the replayed image. A synthetic isolation failure terminated and reaped the owned process and restored the settings. A stale prepared directory is refused before launch. |
| Persistent target | A synthetic interval retained seven draws and one clear over two targets. Draws sampled the producing target's canonical texture. The final reference matched exactly, with intermediate observations unsampled. |
| Texture update and reuse | A synthetic whole-level update produced precisely the expected image. Omitting it changed four pixels. A separate deletion and recreation reused native name 1 and projected distinct canonical allocation identities. |
| Development gate | Clean arm64 and x86-64 Release builds succeeded. All 138 Python tests ran with Ghidra/JDK provisioned and passed without skips. All 9 DSH integration tests passed. |
| Development qualification self-test | The existing ten mandatory cases were `exact`. The aggregate verdict was `fail`, with `independent: false`, as required for a development self-test. |
| Original acquisition | Authorized x86-64 BetterDisplay capture forwarded four submissions across 164 ms. It retained three supported offscreen operations before the approved interposer refused a clear on the default back buffer. No workload or image was finalized. |
| Independent qualification | Aggregate `pass`, all ten cases `exact`, `independent: true`, `focused: false`. Approved validator `c58109930878adce722f643445a7a8f20ce8f5e7` and candidate `11dede72cb2f005c820dabb05601f6e1c7475ff2` ran from distinct clean checkouts. |
| Protected evidence | All 3,816 files matched before and after the development gate and independent qualification. The diagnostic inventory digest is `9670d0a5041f6661c6d4e6b39a1c566ebe2163a42eb3514b0a168f89cf332d3e`. |

Independent qualification preserves the existing mandatory renderer scope.
The report is
`$EU4_EVIDENCE_ROOT/qualification/continuous-original.iSN9SU/full/qualification.json`,
SHA-256 `42b7ceed1ab3992bb2268fa4e3ef15f4aa38944cf953aa0f9017ad42ce855502`.

The authentic attempt began at caller `0xed7ba9` with the approved
interposer built from `1d2576ce`. It observed a draw to RGBA8 texture 447
(framebuffer 9), then a clear and draw to RGBA8 texture 443 (framebuffer 8).
Both attachments were 864 × 558 in the same context and thread. The fourth
submission was forwarded and returned the observer disposition
`draw_buffer_unsupported 0x405` (`GL_BACK`). A three-submission request
would stop at the offscreen boundary. An exact original comparison, full and
consecutive frames, startup, and authentic interfaces for programs 262 and
346 remain open.

The frame projection requires witnessed back-buffer state immediately before
the Cocoa presentation. On a subsequent frame, the first use of that drawable
requires an observed full color clear. The retained startup scope begins with
observed context activation. Context creation and the interval before
activation require additional original evidence. Framebuffer transfers,
unknown depth/stencil initialization, and mutable target-backed texture uploads
remain outside replay admission. Buffer and independent texture snapshots can
establish effective bytes at consumption. Command-level mutation and lifecycle
coverage remain limited to the intercepted routes.

The authentic attempt is retained under
`$EU4_EVIDENCE_ROOT/research/continuous-original.PleSlz/`. The actual window
probe admitted the window on display 8 and verified foreground isolation. The
loaded libraries matched, the owned process was terminated and reaped, and
the primary display and both settings paths were verified after cleanup.

| Authentic artifact | SHA-256 |
| --- | --- |
| `offscreen-interval/request.json` | `12d54a89c7ae5dac9b19975d6c55bdd66df4263713bd0433a0f72712a89ae5ef` |
| `offscreen-interval/observation.json` | `52821115ef177db05abf691ca02a68c7f224db8fde27196aa5631f374c28a77f` |
| `offscreen-interval/launch-receipt.json` | `478a150092883a08fd19bb1db8ba14ff2c67a620e697abe22a11408220a55955` |
| `operator-receipt.json` | `b621ab191ab1b7bc37c2b9746b5e5280b7e3605c0e8f5c31af0339bb186e3c15` |

The development reports are under
`$EU4_EVIDENCE_ROOT/research/continuous-verification.P7DalW/`.

| Report | SHA-256 |
| --- | --- |
| `closure-self-test/qualification.json` | `e933e7187a993833de8678ff1b6f1c164bbb4e12effc56eca261c20660631cbb` |
| `producer-consumer/comparison.json` | `bc848269fee24d71c0db3fdea56a410cb3236f394debcce55764bbda176ff053` |
| `texture-update/control.json` | `12ae72637bf73c778598a7c5639d9c5567c81b6588d7d5ec219bf03ccf74c28d` |
| `texture-generation/control.json` | `3ad79c452559cd5d5d2ecbba3e274fe174205c4ecf5b31b12f57944b366efc6c` |
| `producer-consumer/association-negative.json` | `c64be135fad04743b49a356a21e2513e4befb44e5f1ff4e8d0090e246bc3dd13` |
| `process-failure-final/capture/launch-receipt.json` | `1e36755e76eafb0cec3a8df0495d12523b910e62287d123722a29c080076b89d` |

### Corrective review

Reviewed head `5f731a09` matched the remote. The corrected implementation is
`86945cdce61cfefbacbd7dfea60f608798d7f117`. The independent receipt above
covers the earlier implementation. Final independent qualification requires
explicit approval of the corrected candidate and validator.

| Finding | Disposition |
| --- | --- |
| R01 | Confirmed. Frame-selected and startup requests permit a first clear. An assembled clear-first frame passed admission, and an explicit clear selector against a draw-first record was refused. |
| R02 | Confirmed. The native receipt describes the reached boundary and projection separately. Public replay admission requires the existing native loader and acquisition-domain checks, including clear state. |
| R03 | Confirmed. Verification checks both allocation directions, generation transitions, draw and target correspondence, and inferred updates. Fabricated generations, a split allocation, and a misattributed update were refused. |
| R04 | Confirmed. A supported contiguous prefix survives a later unsupported submission. The maintained native fixture verifies the prefix without a final reference and refuses completed-workload admission. |
| R05 | Confirmed. Scope conflicts at presentation fail closed. Applicable drawable state is reconciled, and the pre-swap image is attributed to the preceding replay operation. An inconsistent presentation witness was refused in the assembled control. |
| R06 | Confirmed. Resource and image retention share one payload budget. Submission and lifecycle metadata have a separate 16 MiB serialized budget. Temporary GL allocations and finalization time remain subject to native limits and the external process deadline. A maintained metadata-exhaustion control remains open. |
| R07 | Confirmed. Independent texture updates require an observed CPU upload in the current lifetime. A copy, transfer or unexplained change falls outside causal admission. A replay whose upload witness was removed was refused. Coverage beyond intercepted routes remains unestablished. |
| R08 | Confirmed. Removed the unwitnessed program generation key. Native program name and source digests describe the observed interface, without establishing a link lifetime. |
| R09 | Confirmed. Cancellation flags preserve direct process ownership. A real synthetic child interrupted after spawn and before handle return was terminated and reaped, and its settings and failure receipt were preserved. |
| R10 | Confirmed. The launch receipt binds the request digest and executable/library identities, and verification checks placement samples, termination, reaping and restoration. Placement is sampled periodically. |
| R11 | Capability limit. Current admission remains scoped to single-level RGBA8 and known initialization. Unchanged single-level reuse omits an update. Wider formats await original evidence. |
| R12 | Coverage limit. The bounded historical acquisition provides evidence for its four witnessed submissions. Dispatch coverage over a whole original frame remains open. |
| R13 | Retention corrected. Admitted uniform values live in canonical payloads, with separate interface and targeted probe witnesses. Authentic observations of programs 262 and 346 and their link lifetimes remain open. |
| R14 | Capability limit. The trigger starts at observed context activation. Original startup resource and link evidence remain open. |
| R15 | Confirmed attribution mismatch corrected. Pre-swap observation uses the existing replay schedule. Additional intermediate selection awaits a concrete divergence. |
| R16 | Open. The assembled evidence control tests admission and image attribution. A maintained native drawable and two consecutive presentations remain required. |
| R17 | Partial. The maintained corruption table now includes an unwitnessed generation. Other provenance and presentation controls ran as separately retained diagnostics. |

| Consolidation | Disposition |
| --- | --- |
| C01 | One retained-payload total covers resource and image bytes. Metadata has its own explicit bound. |
| C02 | Domain admission checks resource tables once and validates only relevant state and bindings per draw. |
| C03 | Snapshot readbacks remain in place. Establish measured original readback cost before adding caching. |
| C04 | Unchanged single-level textures reuse their allocation. Changed bytes require a witnessed upload on the supported route. |
| C05 | Ordinary values are retained in canonical payloads. Extra values remain available for unsupported diagnostic observations and explicit probes. |
| C06 | Complete and diagnostic projections share artifact finalization. A partially mutated projection is discarded when its established prefix cannot be certified. |
| C07 | Direct cleanup uses the owned process handle, with common settings, deadlines and evidence primitives. The debugger path retains debugger ownership. |
| C08 | Removed the purported program generation, the duplicate resource scans, and redundant selector and staging bookkeeping. |

The priority three-submission original request is prepared. Launch
authorization for the corrected scoped experiment is pending. No new
authentic comparison, full or consecutive frame, startup interval or uniform
interface has been established in this corrective pass.

Clean arm64 and x86-64 Release builds succeeded. After the evidence
restoration, all 138 maintained Python tests ran with Ghidra/JDK and passed
without skips, all nine DSH integration tests passed, and all ten development
self-test cases were exact. The self-test aggregate remained `fail` with
`independent: false`.

The corrective receipts are under
`$EU4_EVIDENCE_ROOT/research/continuous-corrective.rHFRRX/`.

| Corrective artifact | SHA-256 |
| --- | --- |
| `restored-self-test/qualification.json` | `73dc988fa75f5f9f3e87f45d878a42e5feb08789c5f31c3b72d64381ea9abc43` |
| `offscreen-prefix/request.json` | `3177c85dc5eccf74d464a65b73e2b8b64c6f9a9a4f8a457fc3d8019c421553d5` |
| `provenance-controls/controls.json` | `2df74d49974213172b5406659c56085885a2f8035fd0d42d0cf40b8f22a11683` |
| `frame-admission-controls.json` | `b6a70d885f030ac273cec4197b5c0a4eacb1043b0af9de3a7466b41973772dc4` |
| `verified-resource-controls/controls.json` | `b059631f0d506e4d69087eef1fa2cf2577c4289d9492063ffc543c043ff63261` |
| `cancellation-control/capture/launch-receipt.json` | `78394b920543357eb373c10d4cbd0f8ee2c12ccd3f5e96be694e5faadbce9d43` |

A corrective diagnostic mistakenly wrote a synthetic variant into the
protected ordered workload after treating canonical workload preparation as
a copying operation. The original manifest was reproduced in scratch from its
pinned source revision `1b27ebda`, verified against the protected import
record, and restored at SHA-256
`1d4893d2607e1b9c79c2a5d62e04da5cde9bd87a21e3e5281cbb539e51030327`.
The two added blobs were moved to diagnostic storage. The full 3,816-file
protected inventory matched the pre-run digest
`9670d0a5041f6661c6d4e6b39a1c566ebe2163a42eb3514b0a168f89cf332d3e`
after restoration, and resource controls were rerun with independent scratch
copies.

### Second corrective review

The protected inventory was reproduced at 3,816 files with the restored
digest above. Binding agent instructions now require an independently owned
scratch copy before mutating any workload.

| Finding | Disposition |
| --- | --- |
| R18 | Offset-zero pixel-unpack uploads reach target continuity checks. An x86-64 variant of the existing fixture demonstrated original forwarding and rejected complete admission while preserving the prefix. The retained previous interposer incorrectly admitted the same experiment. The maintained fixture extension remains open. |
| R19 | Verification now requires an unscissored color clear with all channels writable on first drawable use after presentation. A native synthetic two-frame capture passed. Draw-first, scissored, and channel-masked variants derived from it were rejected. |
| R20 | A corruption control confirmed that the verifier still admits a contradictory source digest, uniform extent or native program name. Correspondence checks remain open. |
| R21 | A witnessed CPU upload supports effective-state reconstruction. Authentic producer coverage remains necessary for stronger causal attribution. |
| R22 | A partially mutated projection remains ineligible for prefix retention. Where the projection stays intact, an unsupported later operation can leave a diagnostic prefix. |
| R23 | A refusal must have the expected sequence, operation range and thread. Controls corrupting any one of these fields were refused. |
| R24 | The 16 MiB bound counts individually serialized submission and lifecycle records plus one byte per record. A native diagnostic exhausted the limit after 167,735 lifecycle records, observed the subsequent original clear in the framebuffer and refused complete admission. Independent verification and maintained coverage remain open. |
| R25 | A native synthetic diagnostic captured two actual Cocoa presentations. The first frame produced an offscreen texture that the second sampled through the same canonical allocation. Both 4 × 4 pre-swap images matched reconstructed OpenGL exactly. Maintained coverage remains open. |

| Second-review diagnostic | SHA-256 |
| --- | --- |
| `research/continuous-pbo-20cmajxe/control.json` | `7d000c7d8f7a763724030067efd926cef5349a2639c316217d51973b30519117` |
| `research/continuous-drawable-d1xecyfa/comparison.json` | `622b509ae276ce983c4fb464781c2733f128d4c4b543bc6d762790cc0e55e271` |
| `research/continuous-frame-negatives-2jfocdbc/control.json` | `0a966c14e86ac50e1c61c83913ebcad3c6eb8f8ccb055ff1184479b4c2a5c099` |
| `research/continuous-interface-kh592zdt/control.json` | `163cb7bd5274894a33f692572fe488cce9b8063fcc2664b3b55a4f19d8af7e09` |
| `research/continuous-metadata-f8fet7i7/control.json` | `97b7892af8bd37d8402d165da631118f804942341206259f1187b62e90b9e15e` |
| `research/continuous-review-gate.FSRvTH/self-test/qualification.json` | `dc3aec40d641e8d95be27e9717543b32918e877784bb4a131ec2d9cea4118b0d` |
| `research/continuous-prefix-421e1qdt/control.json` | `75fb32a56e627df9f1df02ef4c1c946d07e726e650be650f54bd8fc5e4d9e995` |

The clean Release arm64 and x86-64 builds used source
`5d02754ff778da3bd440794f7b3a681673874ae8`. All 138 Python tests and 9 DSH
tests passed without skips. All ten development self-test cases were exact.
Its aggregate was `fail`, with `independent: false`. The protected inventory
matched before and after the development gate. The original three-submission
request and its frozen interposer were reverified. A new original launch
remains pending operator authorization.

### Authorized original experiments

The operator authorized the remaining bounded launches and temporary source
growth for the required corrections. The current implementation is
`a7740806fbd3c0d60355622a145c4ba36e1fb907`.

| Experiment | Established result |
| --- | --- |
| Three offscreen submissions | The prepared request ran for 182 ms from caller `0xed7ba9`. Two 864 × 558 RGBA8 targets share one context and thread. The first draw produced texture 447, the original clear targeted texture 443, and the final draw sampled the persistent canonical texture for 447 while drawing into 443. Verification admitted the workload as original EU4. Reconstructed GL matched all 482,112 pixels of the selected final image. Earlier positions were unsampled. |
| Offscreen confirmation and control | A separate launch with the revised interface observer was also exact. Omitting the producer draw from an independently copied input changed all 482,112 output pixels. Staging separated the unchanged candidate input and validator reference in research storage, with `verified: false`. |
| Previously refused programs | The matching original programs 262 and 346 report 19 active `GL_FLOAT_VEC4` elements of `UNIFORM0[0]`. Locations are 2–20 and 1–19, respectively. GL returned `-1` for element 22 in both. The current translator still refuses both source-matched diagnostic inputs. [Interface analysis](knowledge/renderer/menu_frame_reconstruction.md#acquisition-coverage-and-active-interface). |
| Later original frame | After presentation 301 the interposer retained 308 events through the next `SDLOpenGLContext.flushBuffer` path. It observed 251 indexed draws, 46 array draws, nine clears, one copy and one presentation. The historical research target has 326 original events and 331 normalized operations. The two captures have different coverage and frames. |
| Consecutive original frames | Two consecutive boundaries in the same context and thread retained 618 events over 318 ms and two 1728 × 1117 BGRA8 observations. CGL returned a zero backing size. The current Cocoa content view, matching GL viewport and launch window identity establish the diagnostic region read from `GL_BACK` before each swap. Native targets 447 and 443 recur across the boundary. Depth/stencil state and framebuffer copy prevent an executable causal projection for this interval. |
| Transfer and historical comparison | Both frames include a `glCopyTexSubImage2D` from framebuffer 0 / `GL_BACK` at (0,0), size 1728 × 1117, to texture 442 level zero at (0,0). The first fresh pre-swap image differs from the historical pre-swap image in 1,926,988 of 1,930,176 pixels. The two original runs are a cross-run diagnostic and do not establish renderer divergence. No canonical menu-frame replay was admitted. |
| Bounded startup | The early `SDLOpenGLContext` activation is witnessed. A texture allocation reached a different CGL context on that same thread before the first captured submission. The 40-second request remained incomplete with no frame boundary. Context creation, program links, initialization across the context transition and the first rendered frame remain unestablished. |

The initial frame attempts selected an early context that changed before
rendering. The bounded presentation skip selected the later stable
interval. Two launches also refused a visible window whose initial
geometry had not settled. The revised launch gate still requires observed
containment and foreground isolation throughout. Completion additionally
requires the qualified geometry, loaded libraries, owned-process termination
and reaping, and settings restoration. The successful captures fulfilled
those checks.

The offscreen workload establishes a causal producer-to-sampler dependency
inside its observed interval. It contains no inferred texture update, and
its exact final comparison leaves intermediate outputs unverified.
Continuous CPU-upload provenance beyond the intercepted routes, program
link lifetimes, complete menu-frame dispatch coverage and canonical
depth/stencil initialization remain open. These experiments used the
existing operator-held display lease and direct process owner. Native DSH
now invokes that owner through [operator-bound capture](../dsh/README.md).

| Review finding | Current disposition |
| --- | --- |
| R18, R19, R23 | Maintained x86-64 controls verify offset-zero forwarding and refusal, post-swap initialization, prefix-boundary continuity, and incorrect observation attribution. |
| R20 | Verification reconciles the native program, shader digests, uniform names, types, active extents, element locations and observed sampler units with the canonical draw. The corruption table covers shader identity, program identity, extent and sampler unit. |
| R21, R22 | Texture snapshots retain their effective-state interpretation. The authentic copy stays an unsupported transfer. A partially mutated projection remains ineligible for prefix retention. |
| R24 | Maintained native exhaustion and forged metadata are refused. The native bound covers separately encoded submission and lifecycle records, not the full receipt. |
| R25 | A maintained native drawable control proves two presentations, full second-frame initialization, persistent offscreen sampling and exact selected images. |

The following paths are relative to `$EU4_EVIDENCE_ROOT/research/`.

| Evidence | SHA-256 |
| --- | --- |
| `continuous-corrective.rHFRRX/offscreen-prefix/observation.json` | `18bfa1a1c6d5371a5188308fc9bc240c6b034555b176f1451e096cf9d1f10874` |
| `continuous-corrective.rHFRRX/offscreen-prefix/workload.json` | `7e7116c1d87ceb47cb6c808c4eaa6dd8cb27c73f8225b708d19b6ddb36cd1938` |
| `continuous-corrective.rHFRRX/offscreen-prefix/launch-receipt.json` | `d71a768536f8a9ef56e558940b92520b0a7319b16be9d151eba3f4f7dc52bdc8` |
| `continuous-corrective.rHFRRX/offscreen-comparison.json` | `ab49b7ab803cf1f6ded04ecf6fde7ab1bee29f2d5059cea5065b48589966a53c` |
| `continuous-offscreen-controls.MyXwE3/omission-comparison.json` | `6be9083927b27023190d74491508f8347d47cd5522ffb7620bc31c4370938da8` |
| `continuous-authorized-eiifi8es/uniform-connected/observation.json` | `071d312f74a9a12c73c392e3368391e9254a71deba8d303b156632c39b78b384` |
| `continuous-authorized-eiifi8es/uniform-connected/launch-receipt.json` | `3cab5df092c5f2a7ab9be30266010390ef61b522d726066bf5995eff7e8c076b` |
| `continuous-uniform-translation-slors1k3/translation.json` | `108718169b4868ae448cb163cd366a9c9c044bebb76733c9362f508b58e9f86b` |
| `continuous-frame-runs-7k8xaw0f/startup/observation.json` | `32948862bb53b0abcb682fcf70d4b37a942574b8e36e6545d2ca3462efa849de` |
| `continuous-frame-runs-7k8xaw0f/startup/launch-receipt.json` | `9da568749c768f63de74d2109303aec822a0f04be755a5479b4b6ff887b1f2b3` |
| `continuous-menu-readback-uwdo2rkj/menu-consecutive/observation.json` | `767354ade6d405f7944e7b22eb32a92ad58b9461a456bc2389ebb7036a830a74` |
| `continuous-menu-readback-uwdo2rkj/menu-consecutive/launch-receipt.json` | `3cacce6f69245f821e1c5dff3770cabc063b9b1d64cf7c90ab2e6e4edce27d0e` |
| `continuous-menu-readback-uwdo2rkj/menu-consecutive/frame-0-pre.bgra` | `bbeae3c8ed82fef5452e4eab5e9d19578b149a71e1a66692c28955c80ff7f757` |
| `continuous-menu-readback-uwdo2rkj/menu-consecutive/frame-1-pre.bgra` | `42b1046bcd21c901c7787e9b0ac5446477c55361d87094b2e1be15a723cb6cae` |
| `continuous-menu-readback-uwdo2rkj/continuous-menu-negatives-f_99gfjw/controls.json` | `e39c98ba20cd3bcba12f1592d946e180acb49ebb3dd9beadff5990ae1eced488` |
| `continuous-menu-readback-uwdo2rkj/historical-image-comparison.json` | `26decf7b5e89f4afc6c6237ae0023aaae6df34d3d47d1e01579f05ebd5e6cf70` |
| `continuous-final-gate.iDUCyB/self-test/qualification.json` | `7aa159ee5c5da7ce1ed4c4aeb519ea62d62a2d26cb29710936afca6f468ca9df` |

Clean arm64 and x86-64 Release builds passed. All 140 maintained Python
tests ran with Ghidra/JDK and passed without skips. All nine DSH tests
passed. The ten development self-test cases were exact, with aggregate
`fail` and `independent: false`. Before and after the development gate the
3,816-file protected inventory matched the previously restored digest.
Independent qualification still requires review and explicit candidate
and validator approval.

### Scoped acquisition closure

The development source is `30e5dce7a70938f15c240c59e8a1a0d632f80a5a`.
The retained confirmation capture passes current admission and still matches
all 482,112 final pixels. The first historical interval receipt predates the
mandatory sampler-unit witness. Its recorded verification remains valid
under that revision. The confirmation contains the required witness.
The original diagnostic two-frame receipt passes structural checks and still
returns the explicit unsupported disposition.

| Finding | Disposition |
| --- | --- |
| R26 | Presentation requires known drawable contents throughout and keeps one canonical drawable target. Maintained controls reject offscreen-only activity between swaps and a changed drawable target. |
| R27 | Modern sampler witnesses require an observed integral unit matching the canonical binding. An omitted unit is refused. |
| R28 | A witnessed mutation of an established target allocation prevents the projection from advancing. The authentic policy is covered by moving the opaque write in the existing synthetic prefix before an admitted operation. The original boundary remains admissible as a diagnostic prefix. |
| R29 | The shared check binds the starting ordinal for completed and partial frame records. The ordinal counts presentations observed through the supported Cocoa route. |
| R30 | The verifier reconciles the reported presentation count, event order, context/thread witnesses and images in both directions. It refuses omitted observed images and mismatched context/count. A witnessed readback failure can leave a presentation without an image. |

The corrections extend the existing sequential verifier and native controls.
The diagnostic and canonical paths share presentation-scope checks and
retain their existing observation and serialization owners.

#### Follow-up boundaries

- **Shader translation.** The existing name-only reachability walk expands
  both `ApplyDistanceFog` overloads. Use the existing compiler's linked
  function identities to map live definitions to the already parsed source
  spans when the tail proof fails. Refuse an ambiguous mapping and preserve
  compiler validation of the transformed source. Estimated 70–130 net LOC
  including same-arity overload and live-tail refusal controls.
- **Transfer.** The same-process probe measured an 8/8/8/8 back-buffer
  source and a 1728 × 1117 RGBA8 destination level. The zero-offset copy
  overwrote the whole level of texture 442. Two events later program 352
  sampled 442 while writing 447. The first independently compared
  downstream point remains the end of the exact offscreen interval.
  Begin with a typed whole-level single-sample color copy, preserving
  ordered target-to-texture identity and requiring initialization before
  reads. Use the actual GL copy path. For Metal, use the existing texture
  and command ordering with explicit orientation and exact controls before
  admitting it. Keep blits and partial copies outside the initial domain.
- **Drawable and attachments.** Static SDL code obtains view bounds and
  calls `convertRectToBacking:` on its high-DPI path. Compare the original
  SDL drawable result and active Cocoa view identity against the GL
  presentation witness before widening canonical admission. The historical
  trace reports an initial depth/color clear and a later default drawable
  color/depth/stencil clear. It lacks the effective clear masks and scissor.
  Observe those properties on the actual attachment and reuse the canonical
  clear and its write-mask policy. Refuse prior uses with unknown contents.
- **Startup.** Static Cocoa creates `SDLOpenGLContext` through
  `initWithFormat:shareContext:` and passes the current context only when SDL
  requests sharing. Its make-current path can also clear the current context.
  The original `_GfxGetGraphicsSettings` body contains a distinct capability
  detection context. The first-presentation probe observed a texture
  allocation and update, immediate-mode `glEnd` and one pre-swap image in
  the activated context. In a separate same-process eight-presentation
  probe, the first observed texture storage and `glEnd` used a second CGL
  context with a distinct share group on the same thread. That run refused
  continuity. The groups rule out shared GL objects across that particular
  transition, while ownership of the early context by the capability check
  and portable identification of the eventual rendering context remain
  unproven. A later selector should bind the context associated with
  the actual rendering window and establish its first required resources.

The following diagnostic receipts are under
`$EU4_EVIDENCE_ROOT/research/continuous-closure.OaRfzL/`.

| Receipt | SHA-256 |
| --- | --- |
| `offscreen-comparison.json` | `5218654d3b74fbeebe44023d5efa78a47db1bb78c628c76cda57df434f75a9d9` |
| `transfer/observation.json` | `00d55fe5edfd39d8fdbbd7767fe5876c8fc6f63657beff9370d547fdce526e38` |
| `startup-contexts/observation.json` | `3bcc276b228eb1ce523a0d25aca635999ba2f7c8e11b8473e48d216d8d316689` |
| `sdl-context.txt` | `0a8d8c781830dbd75b2fb81a70950c6c0ab291681c951d2737f005d30b767609` |
| `ast-summary.json` | `52497bd6f97a5a92bc26affcea8cca2c37e838d1fbc22c1f9655aacd94f8ba74` |
| `prog-262.linked.ast` | `fa3b5479eb8c71226b12bd57d31734a7d1160a0cc2e0688d946bff67c2c40815` |
| `prog-346.linked.ast` | `a744d63db83aa25c38adeee7af40bc90a10bf4a4792dc854fb4b1f80886e90a7` |

The repeated startup probe is retained at
`research/continuous-startup-scope-2cnf56ed/startup-transition/observation.json`,
SHA-256 `b99f2704c0178432a375f67b6c3f16d3050dbf4fcde866d6f871f5963631eb33`.

The clean arm64 and x86-64 Release builds passed. All 140 Python and 9 DSH
tests passed without skips. The ten development self-test cases were exact
with aggregate `fail` and `independent: false`. Its receipt is
`research/continuous-closure-gate.Xbsf7h/self-test/qualification.json`,
SHA-256 `01eef808d1c22e9c17714ec0bd7bf679b615c4c380a0dcd08e34edc9c120dbf3`.
The protected inventory matched the prior 3,816-file digest. An
independent qualification and the proposed separation of renderer
follow-ups from acquisition closure require operator approval.

### Acquisition review boundary

The operator approved scoped acquisition closure and the **35,950 LOC**
exception. The frozen development candidate is
`4140fb15cc83c7384d4531bda52212bbb1ef1e24`.

- **R31.** Canonical frame verification now binds each operation and target
  to the filename witnessed at the original presentation. The native red/blue
  control rejects swapped filenames and digests despite unchanged schedule
  keys. Interval output naming and the frozen single-draw case still verify.
- **R32.** Presentation scope requires a context witness and reconciles
  retained submission contexts and threads. A diagnostic presentation
  without an image requires an explicit observation failure. The extended
  controls exercise both deliberate absence and witnessed readback failure.
  Historical reports with missing witnesses retain their original scope.
- **DSH.** The privileged binding forwards only a candidate-relative prepared
  request and the session's operator configuration. The trusted worker binds
  file digests, acquires the pinned procedure's lease, verifies display
  reuse, runs the existing capture owner and verifies the retained output.
  The routing control refuses missing authorization and escaping paths.
  Direct worker controls refused an expired deadline and a substituted
  library binding. The worker itself was exercised against the original
  on BetterDisplay through the exact DSH Python invocation. No autonomous
  DSH session was started.

The retained confirmation passed the final verifier and matched all
482,112 pixels. A fresh worker acquisition also matched all 482,112
selected pixels. Its launch receipt establishes the loaded identities,
window placement and reaping. The first worker run reached complete capture
but initially treated the procedure's unchanged-settings result as a
restoration failure. The corrected worker verifies the original settings
digest and admitted the repeat. The historical first-acquisition receipt
and all protected paths are unchanged.

| Receipt under `$EU4_EVIDENCE_ROOT/research/` | SHA-256 |
| --- | --- |
| `dsh-capture-control.rqqhj2/confirmation-comparison.json` | `5218654d3b74fbeebe44023d5efa78a47db1bb78c628c76cda57df434f75a9d9` |
| `dsh-capture-control.rqqhj2/final-worker.json` | `0e67047172feaaf48aadbf6053fd18f5f62e4ca8bc52bc79d195ea5c00b0bb64` |
| `dsh-capture-control.rqqhj2/live-comparison.json` | `0c9e00720d0d8d7e1c90620a9d806ff5f715a78c9c2cd7c1cff188490531204a` |
| `dsh-capture-bgl3r855/acquisition/observation.json` | `4c93650aa922e734aa1a624659c672c32bdf9b90a72d65ff4a59e120f978c13e` |
| `dsh-capture-bgl3r855/acquisition/launch-receipt.json` | `c7bf38a7dd4c7a32000080d1ac8946e3f88f58cab08228d2c73f02247f4c6c6e` |
| `dsh-capture-bgl3r855/display-restoration.json` | `54c9e1fb87a047ef8a7105bdb38c0afe84a459e6386ed0648ad65ec855865cb9` |
| `continuous-dsh-gate.SNQhnz/self-test/qualification.json` | `5b9da0fec9c48978b1b59b947c0a35366d34d12248efc857caa114b3c218a2a7` |

Clean arm64 and x86-64 Release builds passed. All 140 maintained Python
tests ran with Ghidra/JDK and passed without skips, as did all ten DSH
tests. All ten development self-test cases were exact. The development
aggregate was `fail` with `independent: false`. The 3,816-file inventory
matched the recorded protected digest before and after the gate.

Executable full-frame and startup replay remain project milestones. Their
requirements include compiler-backed shader reachability, the witnessed
whole-level framebuffer copy, authoritative drawable extent, depth/stencil
initialization and rendering-context ownership. Consecutive original frames
remain diagnostic. The later [final acceptance](#final-acquisition-acceptance)
records independent qualification of the frozen source.

### DSH acquisition lifecycle review

The frozen operational candidate is `0a2e58fff27bc9f55c54e6465fb7218c8e6db779`.

| Finding | Disposition |
| --- | --- |
| R33 | The DSH worker and direct process owner share cancellation state. The owner checks it after admission and before spawning. The maintained handoff control refuses before spawn and verifies settings restoration and lease release. |
| R34 | Read-only display and launch preparation precedes settings changes. Shared settings preparation and restoration use the pinned file helpers without BetterDisplay subprocess calls. The direct owner reserves cleanup time, bounds process probes and records real termination and reaping. Forced worker shutdown does not establish game cleanup. |
| R35 | The primary and alternate settings restorations are attempted independently after known termination or refusal before spawn. The receipt preserves both dispositions and any unresolved termination. The maintained control injects a primary verification error and verifies alternate restoration. |
| R36 | The worker checks the established display under the host-wide lease and refuses a mismatch without calling display configuration. The launch probe also requires the qualified display to remain non-primary. |
| R37 | Maintained controls cover expired authorization, conflicting identities, preparation and handoff cancellation, settings restoration and lease exit. A separate owned-child control verified termination and reaping after cancellation during spawn. In the actual bounded DSH session, three provider turns returned quota errors before tool dispatch. The stopped session made zero acquisition calls and zero EU4 launches. A successful DSH tool call in a live session remains unverified. |

Both clean Release builds passed. All 140 maintained Python tests ran
without skips and all ten DSH tests passed. The trusted development self-test
returned ten exact cases with `verdict: fail` and `independent: false`.
The frozen candidate readmitted both retained original acquisitions and
reproduced the exact selected comparison for each, with zero differences
across 482,112 pixels. The 3,816-file protected inventory matched before and
after at `9670d0a5041f6661c6d4e6b39a1c566ebe2163a42eb3514b0a168f89cf332d3e`.

| Receipt under `$EU4_EVIDENCE_ROOT/research/continuous-operations.QwazTq/` | SHA-256 |
| --- | --- |
| `candidate-confirmation-comparison.json` | `5218654d3b74fbeebe44023d5efa78a47db1bb78c628c76cda57df434f75a9d9` |
| `candidate-worker-comparison.json` | `0c9e00720d0d8d7e1c90620a9d806ff5f715a78c9c2cd7c1cff188490531204a` |
| `owned-dummy/control.json` | `2c894bc17bcadbbf787503d125e971aee6c9f70a2244987d7950b71ad7b48f6c` |
| `dsh-smoke.json` | `17caec98ebdc302e0c6b7cb709befb8bcd0c423bdcf6ebb98473f847e0bb05cb` |
| `self-test/qualification.json` | `1cc1bb5f23fbc6844c41f1996b162269f004cf05b8898542f333a68fcc96d862` |

### Final acquisition acceptance

PR #340 merged into `redevelopment` on 2026-12-06 as
`9c64b57767f637a490ba6082475277b5a015fb09`. Its parents are the reviewed
base `e1970860a4ae2f79bff85e7e7ef0a37f63f15fbb` and approved PR head
`c23eafd84d06b9c6aaf7655749f282b1a756e1d8`. The merge preserves the
qualified candidate and approved validator in branch history. The
qualification report and protected evidence inventory matched their
recorded hashes at integration. The integrated tree remains at
**36,030 maintained LOC**.

The scoped acquisition candidate `0a2e58fff27bc9f55c54e6465fb7218c8e6db779`
passed independent qualification with approved validator
`4140fb15cc83c7384d4531bda52212bbb1ef1e24`. Both checkouts were distinct
and clean. All ten mandatory cases were `exact`, with `independent: true`,
`focused: false`, and aggregate verdict `pass`. This preserves the existing
mandatory renderer scope. The report is
`$EU4_EVIDENCE_ROOT/qualification/continuous-final.bVeJ24/full/qualification.json`,
SHA-256 `4d834e94c57c969d1b365a3d6f2032d515003122c09e5e590e4d5f2b0a83749e`.

One authorized direct invocation used the frozen DSH Python worker command
and environment, the unchanged prepared three-submission request, a
70-second launch bound, the pinned executable and libraries, and the final
arm64 Release window probe. The worker admitted draw, clear, and draw
submissions at caller `0xed7ba9`. The sampled original window passed
placement, containment, and foreground checks on BetterDisplay display 8.
The receipt confirms the game terminated and was reaped. The primary
settings digest matched, the changed alternate settings were restored, and
the host-wide lease was free after completion. Reconstructed OpenGL matched
the selected final output with zero differences across **482,112 pixels**.
The retained confirmation and earlier worker acquisition were also
readmitted and matched the same pixel count exactly on the frozen candidate.

The original clean arm64 and x86-64 Release builds and the passing
140 Python and 10 DSH tests correspond to the frozen candidate. Its census
is **36,030 maintained LOC**. The protected inventory matched before and
after both acceptance activities, with 3,816 files and SHA-256
`9670d0a5041f6661c6d4e6b39a1c566ebe2163a42eb3514b0a168f89cf332d3e`.
See [the final acquisition receipts](evidence.md#final-acquisition-receipts)
for artifact identities.

Live DSH tool dispatch remains unverified because the provider quota was
exhausted. The operator accepted this limitation for scoped closure after a
successful direct-worker acceptance. No DSH session was started during this
gate. Executable menu-frame and startup replay remain separate milestones.

## Phase C incremental execution closure (2026-12-05)

The corrected Phase A–C source closure is frozen at
`59db65bd0acb1c33b8b511fe5e75876352b28ba5`, stacked on PR #337
(`685b61313c1e0a7006bc72c4f3be865c7788f288`). This section is authoritative for
the Phase A–C boundary; the consolidated receipt below remains the historical
redevelopment closure. This receipt is recorded by a following documentation-only
commit, which does not alter the qualified sources.

| Record | Value |
| --- | --- |
| Qualified source closure | `59db65bd0acb1c33b8b511fe5e75876352b28ba5`, clean candidate checkout `.../qualification/phase-c-candidate-59db65bd` |
| Approved validator revision | `59db65bd0acb1c33b8b511fe5e75876352b28ba5`, clean, distinct validator checkout `.../qualification/phase-c-validator-59db65bd` |
| Report | `$EU4_EVIDENCE_ROOT/qualification/phase-c-59db65bd-20261205T182948Z/qualification.json` |
| Report SHA-256 | `6826f6f130ce6d7751783172fd9c486ded3eadfba4117a894c65647ef4dfba07` |
| Verdict | Independent `pass`; all ten mandatory cases `exact`; `independent: true`, `focused: false` |
| Provenance | Candidate and validator clean and distinct; the validator compiled the trusted closure from its own checkout and materialised only the candidate allowlist from the immutable commit |
| Environment | macOS build `26A434`, arm64; Xcode clang and SDK `27.2` identities recorded in the report |
| Protected references | `original/`, `import/` and `workloads/` contain 3,816 regular files, matching the retained 3,816-file inventory; the qualification, observation and differential wrote only under `qualification/` and `research/`, so no protected reference was modified |
| Final source census | 34,449 maintained physical LOC: 449 above the preferred 34,000 completed-workbench target, 1,449 above the previously proposed Phase C pause ceiling of 33,000, and 4,949 above the 29,500 architectural target. [Accounting](budget.md) |
| Maintained Python suite | 144 tests, 138 pass, 0 failures, 6 skips (`GHIDRA_INSTALL`/`JAVA_HOME` not provisioned) |
| Native DSH integration | 9 tests, all pass |
| Native builds and controls | arm64 and x86_64 CMake builds complete; the ordered direct-workload control and the unified incremental control pass on both architectures |
| Authentic function observation | Sixth `_GfxSetConstantBuffer` observation `research/native-trace-v6-20261205T182649Z`; authentic differential `.../differential-fresh-20261205T183039Z-59db65bd` returned `agree`/`complete` against a fresh clean candidate build. [Record](knowledge/functions/_GfxSetConstantBuffer/native-observation-20261204.md#fresh-observation-and-authentic-differential-2026-12-05) |
| Incremental execution | Development-verified; the ten mandatory cases are ordered workloads and do not exercise the incremental entry points. [Scope](knowledge/renderer/incremental_execution.md) |
| Phases D–F | Unimplemented. No authentic acquisition (D), thin live `_Gfx*` integration (E) or three-way differential (F) was started. |
| Autonomous migration | No autonomous migration session occurred. |
| Budget decision | Operator accepted the 34,449 final budget exception on 2026-12-05. The preferred 34,000 completed-workbench target is exceeded by 449 and the proposed 33,000 Phase C pause ceiling by 1,449. |
| Integration | PR #337 merged 2026-12-05. PR #338's source is integrated in `redevelopment` (fast-forward from `dac6b496`); the PR is closed administratively without a merge commit after this documentation-only reconciliation. The qualified source `59db65bd` is preserved. |

## Post-integration consolidation branch (2026-12-05)

`plan/consolidation-completion` (PR #339) is based on redevelopment
`bfd6ff49`. Its reviewed implementation is frozen at
`5264351d71abcbc1e1d686fb2b4e21701540a43b`. The subsequent documentation
commit preserves the verified implementation and test closure.

| Record | Value |
| --- | --- |
| Independent qualification | Approved candidate and validator `5264351d71abcbc1e1d686fb2b4e21701540a43b`, in distinct clean checkouts. Aggregate `pass`, all ten cases `exact`, arm64 on macOS build `26A434` |
| Independent receipt | `$EU4_EVIDENCE_ROOT/qualification/pr339-5264351d-imPjmm/qualification.json`, SHA-256 `5f1d813564dd2d76ab728c53524163b1bfd1110ebd08cdd1c16294587f4c11e0` |
| Ordered GL and Metal | GL and both Metal executions matched all 7 selected observations with established workload provenance. The report retains unsampled intervals. |
| Prepared-source refusal | The regression retains an `invalid_provenance` case in the aggregate report and the subsequent case completes as `exact`. |
| Trusted development self-test | All ten mandatory cases `exact` at `5264351d` with aggregate `fail` by design. Receipt SHA-256 `50c10ec6e92f9a4be2083601a1b7df53e24a777735fbacf00a3ed0033a4f3165` |
| Current source census | [PR #339 current source census](budget-history.md#pr-339-current-source-census) |
| Work delivered | S1 emulation consolidation (-259), S4/S5 Python historical boundary and inspection (-23), S2 one function serializer/parser/comparator (-131), S3 shared qualification runners (-48), review corrections R01-R09 (+288 production/test split) and S6 test consolidation (-301 tests) |
| Review corrections | independent resource copies and derivation identity (R01/R02), explicit historical admission (R03), linear inspection with generation diagnostics (R04/R05), applicable final-output check (R06), strict observation types (R07), four-byte candidate effect accounting (R08) and actual Ghidra execution (R09); second pass verifies the native execution identity before attribution, admits observations before attribution without rewriting them, maps preparation/attribution failures into retained cases, simplifies resource-state output and tightens integer fields (R10-R17); the third pass pins the ordered reference and reconciles prepared identity, preserves each mutation’s resource, checks historical replay against specified synthetic pixels and creates preparation metadata exclusively (R18–R22) |
| Clean native Release builds | arm64 and x86-64 completed. CMake configuration and native inputs are byte-identical between the second-review tree and the frozen implementation. |
| Maintained Python suite | 137 tests, all pass; 0 skips with the provisioned Ghidra/JDK dependencies |
| Native DSH integration | 9 tests, all pass. The DSH source and test trees are byte-identical to the frozen implementation. |
| Ghidra integration | instruction-window, whole-function, access, step-limit and original-versus-candidate controls executed against Ghidra 12.2 with JDK 27 |
| Authentic observations | both retained `_GfxSetConstantBuffer` observations return `agree`/`complete`; a deliberate word-count defect is detected at context offset `0xc8` and restored agreement is re-established |
| Historical conversion | both GL replays and the Metal replay match the historical workload identity and independently specified synthetic fixture pixels; unrelated workloads and missing, incorrect or receipt-inconsistent native identities are refused |
| Protected evidence | All 3,816 regular files in the protected workload, import and original trees matched before and after both the final development gate and independent qualification. The path-and-content inventory SHA-256 was `5c9bc3d6934d6b25787c1be22208c0ed0e281d6129435ab943bfff4a4d7998ef`. |
| Superseded work | the branch's earlier execution-boundary liveness and incremental controls were dropped because redevelopment's D/E series owns that architecture |
| Remaining | S6 saved 301 test lines (below the 500-900 target); S7 had no compliant change; Phases D-F remain unimplemented as recorded above |

## Consolidated redevelopment qualification (2026-12-04)

| Record | Value |
| --- | --- |
| Candidate commit | `622948221bb3717a73b84d7eae24baed49a5756e`, clean candidate checkout |
| Approved validator commit | `622948221bb3717a73b84d7eae24baed49a5756e`, clean, distinct validator checkout |
| Operator approval | 2026-12-04, exceptional maximum of 24,175 maintained physical LOC and this exact trusted validator revision |
| Report | `$EU4_EVIDENCE_ROOT/qualification/consolidation-62294822-20261204T140201Z/qualification.json` |
| Report SHA-256 | `67fb7fe690986f6f440719ab8a2cb6f4ee5fda098b92c8ef78add2c9f90fa303` |
| Verdict | Independent `pass`, all ten mandatory cases `exact` |
| Provenance | `independent: true`, `focused: false`; candidate and validator checkouts clean and distinct |
| Environment | macOS build `26A434` on arm64, authentic offscreen OpenGL under x86-64 translation |
| Protected evidence integrity | Inventory unchanged before and after: 3,816 protected files, SHA-256 `6caf7614ce6992ca203277fbc01d64549c793f9f6199668c691b006ed595477e` |
| Final source census | 24,174 maintained physical LOC, within the approved exceptional maximum of 24,175; architectural budget remains 29,500. [Accounting](budget.md) |

This receipt is authoritative for the consolidated redevelopment closure. The
ten mandatory cases are `synthetic-gl`, `offscreen`,
`offscreen-isolated-capture`, `sprite`, `translated-geometry`,
`translated-bindings`, `constant-buffer`, `ordered-gl`, `ordered-metal` and
`offscreen-metal-translated`; all returned `exact` and the aggregate verdict was
`pass`. Candidate and validator revisions are identical and both checkouts were
clean and distinct.

## Corrective boundary (2026-12-04)

The N01–N17 corrective pass is committed on `plan/redevelopment-2026` (PR #337,
merged 2026-12-05). This section records that historical boundary; the Phase C
closure above supersedes it as the current status. The corrective boundary is
**not** independently qualified and no autonomous migration session was started. Findings, dispositions, verification
and the decisions required are recorded in the
[corrective-pass report](knowledge/corrective-pass-20261204.md).

| Record | Value |
| --- | --- |
| Corrective-boundary source census | 31,248 maintained lines at the Phase B frontier (the foundation boundary remains 30,896 within the proposed 31,100 ceiling); the +352 Phase B growth is within its 400-700 allocation; see [budget.md](budget.md) |
| Maintained Python suite | 134 tests, all pass; five evidence/host-dependent skips |
| Native DSH integration | 6 tests, all pass |
| Trusted self-test | Executed at `2faa34f8` (Phase A head) and previously at `c83c35d4` and `0aec2b5c`; ten mandatory cases exact, aggregate `fail` by design. The final commit is documentation-only; no independent qualification is claimed. |
| Reference corpus | Regression and independent-execution reference, not a blinded holdout; additional read isolation is not established and is not a completion gate (operator-accepted limitation) |
| Remaining workbench allocation | 2,700–4,400 lines submitted for operator review |

## Capability status

| Capability | State | Evidence and limitation |
| --- | --- | --- |
| Canonical rendering input | Implemented | One operation-based typed workload and one serialized canonical shape. A single draw is a one-operation workload. |
| Historical single-draw input | Compatible at the Python boundary | `tools/workload_view.prepare()` converts the frozen record once into a fresh canonical artifact, copies only the declared resources independently and records the source and canonical digests with the converter revision. The observation manifest keeps the source identity and the effective canonical identity separate, so canonical replay and original observation are recognised as the same workload while unrelated workloads remain incompatible. The native loader admits only canonical input and refuses a historical document directly. Bytes, units, mip limits, sampler state and malformed-input refusals are preserved. No protected evidence was rewritten. |
| OpenGL execution | Implemented and qualified for ordered rendering | Persistent resources, ordered execution, recorded clears, buffer updates, sRGB state, RGB8 terrain attachment and exact readback, independently qualified in the current fourteen-case aggregate closure. OpenGL incremental execution remains development-verified only (no mandatory GL incremental case). |
| Metal execution | Implemented and development-verified | Ordered persistent execution, translated indexed programs, reconstructed Sprite, ordered observations, omission control and explicit frame boundaries with persistent resources/targets across ordered command-buffer submissions. The admitted 310 of 317 menu-frame draws execute with translated programs, including RGB8, cube sampling, normalized/constant vertex attributes and captured sampler LOD limits. The remaining seven draws using programs 262 and 346 are refused because the translator cannot prove the wider source accesses inactive. The original interface has been established. [Shader evidence](knowledge/renderer/menu_frame_reconstruction.md#acquisition-coverage-and-active-interface). Framebuffer sRGB conversion, alpha test, logic operations, polygon offset, non-default depth range and instanced draws remain deliberately unsupported; the development-tested subsets are listed below. |
| Ordered observation | Implemented and development-verified | Selected `(operation, target)` boundaries on the same prepared resources. A target with declared initialization is readable before its first operation on both backends. |
| Incremental execution | Metal scoped replay & synthetic lifecycle independently qualified; OpenGL development-verified | **Metal (independently qualified in 14-case closure):** `eu4_replay_metal_incremental` narrow isolated single-draw replay (`offscreen-isolated-capture`: `incremental-metal-draw-{x86_64,arm64}`) and six-phase synthetic Metal lifecycle (`incremental-metal-lifecycle`), including empty Metal seeds, dynamic targets and programs, and canonical full effective clear operations with definedness tracking. **OpenGL (development-verified only):** seed-based resource lifecycle and ordered parity checks in `tests/direct_workload.mm`, outside the fourteen-case independent corpus; OpenGL incremental clears remain refused. No multi-level incremental mip storage or general multi-draw incremental replay; live EU4 incremental execution remains unqualified. [Scope](knowledge/renderer/incremental_execution.md) |
| Engine draw seam (`_GfxDraw`) | Implemented and qualified on synthetic fixture | Pure C++20 `gfx_draw_prepare` / `gfx_draw_commit_state` seam translating master/shader/slot-1 CB/slot-0 vertex views to one canonical draw with post-encode uniform retention and dirty-byte clearing (`e0a-draw-abi.md`, qualified in synthetic `engine-seam-gfx-draw`). Authentic live `_GfxDraw` interception, object lifetime and general layout/shader coverage remain open. |
| Shader translation | Implemented for the bounded GLSL subset | One program-preparation path; every used program is translated once; always an indexed artifact. GLSL 1.20, float scalar/vector uniforms, captured active array prefixes, default attribute components reconstructed from the captured vertex-pointer width, normalized integer and constant vertex attributes, sampler2D and samplerCube (including vertex-stage sampling), sampler-typed parameters with propagated orientation, explicit LOD-only sampling, plain derivatives and target-backed orientation. 15 of 17 authentic menu-frame programs translate; the two programs still refused are 262 and 346, so 310 of 317 draws are admitted. Biased/gradient/projective sampling and Fine/Coarse derivatives remain refused. |
| Differential comparison | Implemented | Exact single-image comparison and ordered-manifest comparison with missing, unexpected, duplicate, unadmitted, incompatible and divergent evidence reported separately. Pixel divergence reports extent, per-channel errors and bounded sample pixels. Sparse observations never establish complete-frame equivalence. |
| Evidence discovery and inspection | Implemented | One bounded, pageable inventory of declared evidence metadata and canonical inspection of a workload operation, resource or program. Inspection stores direct relationships only (linear in operations and references), derives preceding/following operations for the selection, and distinguishes resource generations and their mutations; payloads are not read. Reference inputs may name `evidence:` diagnostics under `research/` only. The agent may inspect protected references diagnostically through ordinary read-only access under the accepted read limitation; protected evidence keeps write restrictions, and candidate execution receives only admitted inputs. |
| Original-process capture | Implemented and development-verified | Isolated interception, exactly-once forwarding, executable/library identity, protected output admission and acquisition scope admission. |
| Independent qualification | Stage E.2a at `b7d1ade` | All fourteen mandatory cases were exact. See the [E.2a receipt](#stage-e2a-incremental-metal-lifecycle-and-clear). |
| Static reverse engineering | Implemented | Retrieval-first read-only `eu4_research` through `tools/research.py` over the retained indexed corpus (`resolve`, `search_text`, `function`, `decompile`, `callers`, `callees`); routine queries require neither Java nor Ghidra. Ghidra remains for bounded emulation and the exact function-body scope check. Findings in `docs/knowledge/functions/`. |
| Reconstructed function execution | Development-verified for two functions | One trusted host dispatches `_GfxSetConstantBuffer` and `_GfxForceWireframe`; the frozen constant-buffer corpus remains exact, and the second function is exercised through the shared execution and observation comparison with memory and register-role checks. |
| Original-function differential | Implemented for two functions | One experiment declares the candidate function, resolved original function identity and comparison scope. An admitted authentic observation is the primary original reference and does not invoke Ghidra; supplementary emulation is used only when no authentic observation is supplied. Both normalize to one result shape before candidate execution. `validation/function_compare.py` owns the one host-input serializer, observation parser and effect comparator; `renderer/engine/function_experiments.py` is reduced to function-specific role adapters. The trusted qualification adapter is compiled from the validator. The Ghidra controls are two positive whole-function original/candidate comparisons (`_GfxSetConstantBuffer`, `_GfxForceWireframe`) and one original-identity refusal integration; offset-`0x20`, uncompared-region, missing-register and identity/scope violations are falsified. See [function-differential.md](knowledge/functions/function-differential.md). |
| Emulated original-function execution | Implemented and development-verified | Bounded Ghidra P-code execution of a declared instruction window or function invocation with explicit registers, multiple declared memory regions, access modes, a bounded stack and register/memory observations. Window completion is distinct from a verified normal return; executable writes are refused; requested initial memory/registers, region identities and access counts are admitted; the supported register domain is declared. Python owns external request admission and boundedness; the script owns only mapping, execution and access behaviour, and reports undeclared access and executable writes rather than reconstructing full internal accounting. `_GfxForceWireframe` reproduces its static contract; the [`_GfxSetConstantBuffer` observation](knowledge/functions/_GfxSetConstantBuffer/emulated-observation-20261204.md) exercises the handle, context and buffer regions. Emulated-original evidence is distinct from native and live observation. |
| Native original-function observation | Implemented, six bounded observations | Operator-authorized LLDB launch through the shared original-process owner: pinned executable and loaded-library identity (path, UUID, supplied digest), entry/exit registers, memory resolved once at entry, return boundary, thread and stack checks, the actual qualified display and window geometry checks, and a verified debuggee termination with settings restoration. Phase A simplified the owner: the completed debugger is the termination owner and is not signalled again; an interrupted or timed-out launch receives bounded emergency PID cleanup from the positive acquired receipt, without process-generation identity checks. Phase B adds a 1-based invocation selector and bounded invocation count, retained in the observation. Six `_GfxSetConstantBuffer` observations are retained; v5 records the corrected window/lifecycle evidence and the fresh v6 observation records the Phase C closure, its authentic differential and the fresh clean candidate build. Retained as research evidence, not qualification. |
| Authentic menu frame | Development only | 331-operation OpenGL workload retained under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. Four offscreen observations are exact; the terrain-prepass texture and final composite retain known residuals. Not admitted and not qualified. |
| DSH integration | Implemented and tested | `dsh/` is unchanged by the consolidation; it exposes the existing scientific CLIs as native tools. |

### Metal development-tested subset

These specific subsets are exercised by maintained development fixtures. The
aggregate qualification does not separately certify each subset beyond the
mandatory cases; the receipt above remains the authoritative scope.

| Capability | State |
| --- | --- |
| Single-sample 8-bit RGBA8 colour targets | Admitted; depth/stencil variants below are development-tested |
| Single-sample 8-bit RGB8 colour target | Admitted and development-tested; absent alpha: alpha writes are discarded, initial/recorded clear and seed alpha are forced to one, and sampling/readback observe one |
| 32-bit depth attachment | Admitted and development-tested (`depth_stencil_sequence`) |
| 8-bit stencil attachment | Admitted and development-tested (`depth_stencil_sequence`) |
| BC3 sampled texture | Admitted and development-tested (ordered texture fixture) |
| RGBA16F sampled texture | Admitted and development-tested (ordered texture fixture) |
| 2/3/4-component GL_SHORT vertex attributes | Admitted and development-tested; the shader may read up to the captured width |
| Normalized integer vertex attributes | Admitted and development-tested (UByte4 normalizes to the same values in GL and Metal) |
| Constant vertex attributes | Admitted and development-tested; the four captured values are supplied through a constant-step vertex buffer |
| Captured sampler LOD limits and anisotropy | Admitted and development-tested; a nonzero LOD bias remains refused |
| Framebuffer sRGB conversion, alpha test, logic operations, polygon offset, non-default depth range, instanced draws | Explicitly refused |

None of the rows above extends the fourteen-case aggregate qualification.

## Consolidation verification (development)

Executed on the consolidated source closure; none of these results is
independent qualification.

| Control | Result |
| --- | --- |
| Fresh arm64 Release build | succeeded, no warnings |
| Fresh x86-64 Release build | succeeded, no warnings |
| Maintained Python suite (`python3.14 -m unittest discover -s tests`) | 69 tests, all pass, no skips |
| Native DSH integration (`node --test dsh/plugin/tests/integration.test.js`) | 6 tests, all pass; `dsh/` unchanged |
| Focused trusted qualification self-tests | all ten mandatory cases returned `exact` individually. `--self-test` never produces an aggregate pass; this is development verification, not independent qualification. |
| Metal ordered observation regression | a declared-clear target is readable before its first operation on both backends; final outputs match with and without observations |
| Attachment-initialization regression | declared initial contents are exact before the first operation; a partial draw preserves distinguishable contents across a later observation; an output target no operation references is initialized for readback |
| Boundary refusals | mixed comparison modes are rejected; missing historical collections are refused; negative mip levels are refused |
| Single-draw/canonical compatibility | the frozen single-draw record and its canonical equivalent produce identical GL and Metal results |
| Authentic menu-frame development reproduction (historical) | a 317-operation frame was executed on both backends under the superseded zero-filled array-prefix admission. Metal final frame: 25 pixels / max 1; reconstructed GL: 18,603 pixels / max 231. The corrected admission refuses seven draws, so the full frame is no longer replayable; the retained outputs and report are historical diagnostics, not current capability or qualification. |

The menu-frame reproduction is regression detection against the previous
candidate output, not original-EU4 equivalence and not admission of the frame.
See [the reconstruction note](knowledge/renderer/menu_frame_reconstruction.md).

## Workbench expansion verification (historical development record; final counts in the Phase C receipt above)

Executed on the expanded source closure; none of these results is independent
qualification.

| Control | Result |
| --- | --- |
| Maintained Python suite (`python3.14 -m unittest discover -s tests`) | 134 tests, all pass; five evidence- or host-dependent cases skipped in the Ghidra-provisioned run |
| Native DSH integration (`node --test dsh/plugin/tests/integration.test.js`) | 6 tests, all pass |
| Trusted qualification self-test | all ten mandatory cases returned `exact`; `--self-test` never produces an aggregate pass |
| Native tool surface | `eu4_replay` ordered observations, `eu4_compare` image and manifest modes, `eu4_translate` and `eu4_inspect` route through the existing CLIs; path admission and mixed-mode refusal are unchanged |
| Evidence discovery and inspection | the evidence root's existing workload, function, rendering, qualification and research records are enumerated without reading payloads; a declared operation, resource or program is inspectable |
| Native scientific tools | `eu4_research`, `eu4_emulate`, `eu4_replay`, `eu4_compare`, `eu4_inspect`, `eu4_translate`, `eu4_qualify`, and Phase B `eu4_function_compare` (candidate-rooted differential over an admitted authentic or emulated original) and `eu4_trace` (authentic acquisition with operator-bound prerequisites and model selectors only) |
| Diagnostic access | native tools admit read-only `evidence:...` inputs for inspection, reference comparison, replay and translation; directories are walked and nested symlinks or entries resolving outside the research class are refused. This is path admission, not proof of protected-reference read denial. Additional agent-wide read isolation is not established and is not a mandatory completion gate (operator-accepted limitation); the current development session runs with full file access. |
| Authentic shader inventory | 310 of 317 menu-frame draws translate (15 of 17 programs). A captured array prefix is admitted only when every executable access is a constant index inside it; the translator still refuses programs 262 and 346 pending a proof that their translated paths exclude element 22 |
| Focused translation controls | exact GL/Metal output for a target-backed sampler parameter, explicit LOD, active vertex-stage sampling, cube sampling and fragment derivative sign |
| RGB8 target semantics | a clear with non-unit alpha, a draw that writes alpha, target-backed sampling and readback are exact between GL and Metal; the absent alpha is observed as one |
| Authentic complete-frame execution (historical) | under the superseded admission all 317 operations executed on both backends; textures 431, 432, 447 and 443 were exact; terrain 433 was not load-bearing; Metal final 25 RGB-only one-step pixels and GL 18,603/max 231. The corrected admission refuses seven draws, so this is not a current capability. |
| Persistent multi-frame execution | a two-frame workload with an explicit boundary preserves target contents across frames on both backends; Metal reports two ordered submissions; a trailing boundary reports one submission and the same result |
| Vertex-attribute conversion | normalized UByte4, constant attributes, 2/3/4-component GL_SHORT and 3-float default-component reconstruction are exact between GL and Metal |
| Second-function control | `_GfxForceWireframe` executes through the same host and comparison as `_GfxSetConstantBuffer`; a corrupted stored byte, a canary byte, a wrong value and a wrong pre-state are each detected |
| Emulated-original control | Ghidra P-code execution of `_GfxForceWireframe` reports five executed instructions, the stored byte and preserved RAX/RBP; `_GfxSetConstantBuffer` reports fifteen executed instructions, word count 4, the stored buffer pointer, dirty byte 1 and no undeclared accesses; deliberately truncated regions report `unsupported` with classified undeclared reads/writes; a one-step bound reports an incomplete execution |
| Native observation control | six authentic `_GfxSetConstantBuffer` invocations captured through LLDB at slot 0, selector `-1`, first dword `0x10`: word count `4`, buffer pointer stored, dirty byte set, RBP preserved; the corrected v2 also verifies entry/exit memory address identity, the return PC, invocation thread and stack relationship; v5 records the corrected window/lifecycle evidence and v6 records the Phase C closure observation and its authentic differential |
| Image diagnostics | divergence extent, per-channel errors and bounded sample pixels are reported in addition to exact equality |

The authentic inventory result is a translation-coverage result. It does not
establish that every translated program renders correctly, and the remaining
evidence contradiction is not resolved by tooling.

## Authoritative independent qualification

Stage E.1 fourteen-case aggregate qualification uses
`0032129b06c2414661ab9f1dbdb38989f95559b3` as both candidate and approved clean
validator in distinct clean checkouts (`/private/tmp/eu4-e1-cand-0032129b` and
`/private/tmp/eu4-e1-val-0032129b`), returning aggregate `pass` with all fourteen
mandatory cases `exact`, `independent: true`, `focused: false` (receipt
`$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`,
SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`).

The earlier [final acquisition acceptance](#final-acquisition-acceptance)
(`11dede72`, PR #340) and Phase C closure (`59db65bd`, SHA-256
`6826f6f130ce6d7751783172fd9c486ded3eadfba4117a894c65647ef4dfba07`) remain the
historical ten-case independent receipts for their prior revisions.

In all independent receipts, every declared mandatory case returned `exact` with
`independent: true`, `focused: false` and aggregate verdict `pass`. Each
retained report records the candidate and validator commits, both clean checkout
identities, the compiler and SDK identities, the evidence root and the per-case
observations.

## Historical receipt index

| Scope | Candidate / validator | Report |
| --- | --- | --- |
| G2 ten-case (infrastructure) | `e29f56b2f3237930818a019afd4c172f9d121ada` | `$EU4_EVIDENCE_ROOT/qualification/g2-final-20261204T1115/qualification.json` |
| F2 ten-case | `ac709990ac9cceda182331a75fee72986a436f03` | `$EU4_EVIDENCE_ROOT/qualification/f2-independent-ac709990/qualification.json` |
| E2 eight-case | `a8cce65cf8aaf10d269fb2ab21f2772330faa6a4` | `$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json` |
| D2 seven-case | `0038b59a580fb7e264febf05bc5a0d57a0862133` | `$EU4_EVIDENCE_ROOT/qualification/d2-isolated-20261203T220837Z/qualification.json` |
| Integrated six-case | `c55b20714f4f89599497d10760d215db3d3ae878` | `$EU4_EVIDENCE_ROOT/qualification/integrated-c55b2071/qualification.json` |
| Isolated C2 six-case | `c8aa27c4f70d4badf7af128560155739af2d676d` | `$EU4_EVIDENCE_ROOT/qualification/c2-final-c8aa27c4/qualification.json` |
| Consolidated five-case | `51fe739b691049fd8032494dc48ed8f7b2f592e8` | `$EU4_EVIDENCE_ROOT/qualification/consolidation-51fe739-20261203T173926Z/qualification.json` |
| Static research five-case | `22ece016fcf622562b61debb856dbb1f77e35724` | `$EU4_EVIDENCE_ROOT/qualification/static-research-22ece016/qualification.json` |

Every receipt is retained with its own source closure, reference identities and
report SHA-256. Historical receipts are provenance, not current authority.

## Current limitations

- The historical reconstructed-GL menu-frame composite retained an 18,603-pixel
  / max-231 residual; the historical translated Metal frame was within 25
  pixels / max 1. Both were produced under the superseded array-prefix
  admission and are not current capability. The full frame awaits a complete
  active-interface capture; the GL reconstruction discrepancy remains
  unresolved.
- Metal refuses framebuffer sRGB conversion, alpha test, colour logic
  operations, polygon offset, non-default depth range and instanced draws. These
  are explicit refusals, not approximations.
- Authentic live function observation (Phase B) is implemented through the
  operator-authorized bounded tools: six `_GfxSetConstantBuffer` observations and
  an authentic-original differential are retained. Continuous rendering
  acquisition has an exact authentic offscreen result and diagnostic
  consecutive-frame evidence. The function-level O/G/M differential for
  `_GfxCreateDepthStencilState` is established (L5); executable menu-frame and
  startup acquisition and live rendering `_Gfx*` integration remain open.
- The complete authentic menu frame is not currently replayable: the corrected
  array-prefix admission refuses seven draws pending proof of equivalent
  inactivity of the already observed original interface tail. The historical 25-pixel Metal and 18,603-pixel GL results are
  superseded diagnostics. The GL reconstruction discrepancy remains the next
  localization target, and no result is an independent qualification.
- Shader translation covers the qualified legacy subset only. Sampler-typed
  parameters, explicit LOD-only sampling, vertex-stage and cube sampling, plain
  derivatives, captured active array prefixes and attribute default components
  are translated; biased/gradient/projective sampling and Fine/Coarse
  derivatives are refused with the construct named. The unobserved tail of a
  captured array prefix is zero and is never read by the original executable.
- Stage E.1 (`0032129b`, 14-case aggregate `pass`) establishes isolated
  single-draw incremental replay of `offscreen-isolated-capture`, synthetic
  lifecycle resource transitions, and synthetic `_GfxDraw` seam preparation/
  commit behavior. Authentic live `_GfxDraw` interception/replacement, authentic
  engine-object lifetime management, general engine layout and shader coverage,
  complete authentic frame execution through the seam, and live Metal
  performance measurements remain open for subsequent stages.
- The approved validator revision remains `951c4e45`. Authorized candidate
  changes do not change validator identity; changing the approved validator
  revision, verdict meaning, exactness or tolerance requires explicit operator
  approval. Candidate diagnostics and self-tests are not independent
  qualification.

### Open workbench and live integration boundaries

- Generic multi-operation GL/Metal incremental capture/replay across full
  menu frames remains open.
- Metal scoped incremental clear and dynamic target/program admission are
  established in the synthetic E.2a lifecycle case; OpenGL incremental clears
  remain refused, no multi-level incremental mip storage or general multi-draw
  incremental replay exists, and live EU4 incremental execution remains
  unqualified.
- No authentic continuous menu-frame or startup acquisition.
- Live rendering `_GfxDraw` hook integration and a rendering three-way
  original/OpenGL/Metal differential remain open; the function-level O/G/M
  cycle is established for `_GfxCreateDepthStencilState`.
- Continuous autonomous migration is the normal operating model. Each
  authorized session pursues the same permanent objective with dynamically
  chosen scientific scope; session expiry is an operational interruption, not
  scientific completion.
- Ordinary common/backend preflight refusals are nonterminal and leave a valid
  context usable. Failures during native preparation may be terminal; some
  unsupported vertex-binding allocation conditions are discovered during
  preparation rather than preflight, and no recovery machinery is provided.

## Recovery

The current qualification procedure, protected evidence layout, recovery steps
and source-closure rules are in [docs/evidence.md](evidence.md). Scientific
findings and established uncertainty are in `docs/knowledge/`; the
function-oriented and renderer-oriented entry points are listed in
[docs/knowledge/README.md](knowledge/README.md).
## December 20 autonomous candidate review

Session `session-34c359ab-c975-42ae-a8de-46cf72eba967` ran from
`5e9d24c9` and settled `67099bc9` and `5fbfe5bc`. Both checkpoints are
preserved on `review/phase7-180c`. They add 2,603 and remove 103 maintained
migration lines across engine (+18/−7), live (+667/−78), Metal (+1,774/−3),
workload (+2/−2), build (+17/−0), host controls (+109/−11), and tests
(+16/−2). The experimental branch has 35 dispatch-table replacements and
one intercepted callsite. The integrated branch has 28 replacements, one
intercepted callsite and nine dedicated three-way comparison contracts.

The successful launch of `dsh-metal-_jiil34p` reached 474 operations with
zero GL traps and zero prohibited GL calls. The earlier capture
`dsh-metal-64orbxsz` retained ten presentation events. The first
presentation from each of the 17 captures matches the original GL engine
frame byte-for-byte after row orientation, across 1,930,176 pixels. The
other presentations have no retained comparable images. All 17 artifact
admission records report a dirty worktree and an unverified build association.

The last capture, `dsh-metal-5ubkl361`, stopped after 51 good placement
samples and then a zero-window sample while termination was unconfirmed.
The owner terminated and reaped EU4, and the settings digest was restored.
The observation is consistent with a shutdown race. Its cause is still open.

The session made 704 tool calls, including 454 reads, searches, research
lookups or evidence inspections. Three renderer files accounted for 111
reads and roughly 701,000 returned characters. Five compactions and a
552-call second round accompanied 17 Metal captures and zero new original
or reconstructed GL traces or live comparisons. Begin from the retained
shader-link O/G comparison and close its M comparison before adopting the
shader and resource changes. The active dossiers hold the comparison
inputs. Integration also needs review of `renderer/metal/backend.h` against
the validator's trusted ABI and clean-build rendering evidence. An offline
build from the archived `5fbfe5bc` tree passed the live-host and draw unit
controls on both architectures. Both live hosts reported zero failures
(771 arm64 and 775 x86_64 checks). The compiler reported an unused
`spirv_bytes` function in the experimental translator. The approved
`5e9d24c9` validator's source admission check refused the changed
`renderer/metal/backend.h` as a trusted ABI change.

The silent-launch smoke trace `dsh-trace-1jrobynn` reached the pinned
binary's `_DUMMYAUDIO_OpenDevice` entry with `SDL_AUDIODRIVER=dummy`.
The geometry guard refused the 1718×1111 startup window inside `EU4 Test`
before the trace could observe the device open returning. Focus stayed with
the foreground application and the original settings digest was restored.
The receipt establishes driver selection at entry. Completed initialization
still needs an admitted launch.

## December 20 `link8-next` review, integration, and harness hardening

Session `session-07c575d5-4d7c-4226-82bb-8fa31284b3ce` (`eu4-mac-perf-link8-next`,
seeded at `4b4712ef`, preserved on `review/phase7-link8-next`) ran 27.8 minutes
of a 60-minute envelope across 2 rounds (194 steps, 346 tool calls), settled
`bcfc1ed4` and `257427b9`, and terminated with `operational-error` in
`eu4_emulate` after Seatbelt denied `/Users/fabian/eu4-science/original/ghidra_project.json`.

- **Integrated migration progress (`ΔH = 0`):** Round 1 verified dynamic runtime
  GLSL 1.20 → MSL translation on `_GfxLinkShader` invocation 8 (`dsh-trace-bssma63d`
  clean seed, `dsh-trace-58uo1to2` updated; G/M and O/M `exact`), grew shader and
  created-state registries via vectors, preserved byte-exact first-frame presentation
  (`c668b054...`), and advanced to `_GfxInitializeTexture` inv 124 (format 5 BC3).
  Round 2 verified the original `_GfxInitializeTexture` format/bpp tables in the
  pinned Mach-O, implemented `eu4_gl_live_initialize_texture` and
  `compare_initialize_texture`, and achieved inv 1 O/G `exact`
  (`dsh-trace-pypix4rf` ↔ `dsh-trace-swp2afmt`). Both rounds were integrated onto
  `redevelopment` with dead `spirv_bytes()` removed, strict CMake missing-dep
  refusal, state/counter reset cleanup, dynamic-translation host controls, and
  BC3 contract tests. `review/phase7-180c` (`5fbfe5bc`)'s 7 unverified M
  replacements and `backend.h` ABI changes remain deferred.
- **Tooling & context findings addressed:**
  1. `eu4_emulate` auto-binds Homebrew Ghidra 12.2 + OpenJDK 25, admits literal
     `ghidra_project.json`, `project_dir`, and dot-free `EU4_GHIDRA_TMP` under
     Seatbelt (keeping `original/functions/` and `original/rendering/` denied),
     and omits `eu4_emulate` when Ghidra/JDK are unprovisioned.
  2. `tools/original_process.py:_probe_loop` tolerates clean window teardown
     (`window_count == 0`, `all_layer_window_count == 0`, valid `display` &
     `foreground`) once `complete(placed)` holds or the child exits within 0.5s,
     eliminating the `dsh-metal-5ubkl361` shutdown-race false termination while
     keeping live window-loss refusal intact.
  3. `tools/evidence.py` (`eu4_inspect`) adds trace `admission` + `metal_report`
     tail events, Metal capture `tail_events` + negative `offset`, GL capture
     inspection (`dsh-capture-*`), and a missing-`evidence:` hint.
  4. `AGENTS.migration.md` restores the explicit prohibition on `bash` repo
     inspection (which had regressed to 232 `bash` inspect/Python calls and
     1.13M chars / 26 spills in `link8-next`), and `dsh/README.md` sets the
     canonical live timeout to `--live-timeout 120` (~45s LLDB+Rosetta startup).
  5. Clean-build confirmation of `invocation > 1` traces (`dsh-trace-sr2rzlrh`,
     `dsh-trace-c61iz950`) exposed a pre-existing LLDB `SetAsync(True)` +
     `SetIgnoreCount()` polling race in `tools/trace/function_trace.py` (where
     `lldb -b`'s background `DefaultEventHandler` and `process.GetState()`
     polling caught ignored hits mid-auto-resume and planted `ret_bp` `0xCC`
     onto EU4's stack). Approved under `§8` (`a86fc4ab`, permanent harness
     ceiling raised to **58,270 LOC**), `function_trace.py` now uses a private
     `SBDebugger.Create()` + `SBListener.WaitForEvent()`, skips
     `GetRestartedFromEvent()` auto-resumed stops, verifies `GetHitCount()`,
     and validates executable return sections before planting `ret_bp`.
- **Clean-commit qualification & live confirmation (`5bc0a187`, `a86fc4ab`):**
  - Independent qualification under clean `eu4-validator-5e9d24c9` (`5e9d24c9`):
    **PASS** 14/14 mandatory cases `exact` (`val-a86fc4ab-clean-wt/qualification.json`,
    SHA-256 `91159fc9...`; `val-5bc0a187-clean-wt`, SHA-256 `e859ec18...`).
  - Clean Metal capture `dsh-metal-gysakbvo` (`5bc0a187`, `worktree_dirty: false`):
    `ops_executed: 2`, `gl_trap_count: 0`, `prohibited_gl_count: 0`, first present
    `checkpoint-present.bgra` exact (`0 / 1,930,176` pixels vs authentic GL
    `dsh-capture-jl8vap8q/acquisition/frame-0-pre.bgra`), boundary at
    `_GfxInitializeTexture` M inv 124 (`2460×308 fmt=5`).
  - Clean `_GfxLinkShader` inv 8 M trace `dsh-trace-3eda13sr` (`a86fc4ab`,
    `worktree_dirty: false`): G/M (`dsh-trace-8g8d1xro`) and O/M
    (`dsh-trace-fw2al3q_`) both `exact`.
  - Clean `_GfxInitializeTexture` inv 1 G trace `dsh-trace-s1a3zbuw` (`5bc0a187`,
    `worktree_dirty: false`): O/G (`dsh-trace-pypix4rf`) `exact`.
  - Authentic `_GfxInitializeTexture` inv 124 O trace `dsh-trace-itxzgdip`
    (48s with 120s timeout + `SBListener` fix): `184×184 fmt=11` matching M inv
    123 (`+1` init shift → format-5 BC3 `2460×308` is at **O/G inv 125 ↔ M inv 124**).
  - Finalized census at `a86fc4ab`: `H_t = 58,256` (`ΔH = +252`, 14 under
    `58,270` ceiling, cumulative `+3,866` from B0 `54,390`, overlap 0),
    `M_t = 5,709` (`ΔM = +2,330`), `C_t = 63,965`.
