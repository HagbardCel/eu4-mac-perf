# Evidence

Evidence is not part of this repository. It lives in an external root selected by `EU4_EVIDENCE_ROOT` (default `$HOME/eu4-science`).

```
$EU4_EVIDENCE_ROOT/
├── workloads/
│   ├── synthetic-gl/{input,reference}/
│   ├── offscreen/{input,reference}/
│   ├── offscreen-isolated-capture/{input,reference}/
│   ├── sprite/{input,reference}/
│   ├── translated-bindings/{input,reference}/
│   ├── translated-geometry/{input,reference}/
│   ├── ordered-resource-continuity/{input,reference}/
│   └── constant-buffer/{input,reference}/
├── import/                   one import record per workload: source revision, hashes, transformations
├── original/                 retained original evidence, read-only
│   ├── rendering/{simple-draw,sprite,menu-frame,offscreen,first-divergence}/
│   └── functions/{_GfxSetConstantBuffer,_GfxForceWireframe}/
└── qualification/            independent qualification reports
```

A qualification run writes into its own fresh output directory. It never writes
into the protected evidence subtrees; the `qualification/` results area beneath
the evidence root is explicitly writable.

Candidate execution receives only the explicitly allowed `input/` directory and a fresh output directory. Protected `reference/` outputs are never mounted into candidate execution.

## Evidence root versus protected subtrees

`EU4_EVIDENCE_ROOT` names the external evidence root. Within it, `workloads/`,
`import/` and `original/` are **protected evidence subtrees**: no candidate
execution and no test or diagnostic output may be written into them, and
qualification refuses output destinations there (including future descendants).
Workload `input/` directories are the evidence supplied to candidate execution;
`reference/` outputs and original observations are not supplied to candidate
execution. The agent may inspect original observations, expected images, inputs
and reference values diagnostically, preserving independently sourced immutable
evidence. Inspection does not authorize selecting behavior by case identity,
substituting expected values or writing protected evidence. The `qualification/`
area beneath the root is writable results, not protected evidence.

### Protection scope

The protected-subtree rule is an operational policy, not an OS enforcement
boundary, and each execution path provides a different level of confinement:

- **Confined independent qualification.** The validator runs from a distinct,
  approved checkout and executes the candidate in a Seatbelt-confined worker
  with one explicit readable `input/` directory and a fresh writable output
  directory. The trusted observer and the candidate backend still share an
  address space, so this is practical independence, not protection against
  arbitrary malicious code.
- **Ordinary development replay.** `tools.replay` runs as the invoking user; it
  refuses output destinations inside the protected subtrees through the
  maintained admission check, but otherwise leaves the process unconfined.
- **Direct native execution.** The direct-native control constructs and
  executes a workload in process, with no confinement or admission boundary.
- **Retained original evidence.** No maintained path writes `original/`, and
  the admission check refuses outputs there. The retained copies are ordinary
  operator-owned files on the evidence root; read-only protection is policy,
  not an OS guarantee.

The protected-output admission policy is enforced by the maintained replay and
qualification entry points. Direct invocation of a native host bypasses it;
such invocations must respect the operator's protected-evidence policy.

No additional sandboxing or authorization machinery is involved.

## Final acquisition receipts

[Final acquisition acceptance](status-history.md#final-acquisition-acceptance)
defines the operational and scientific scope. All paths below are relative
to `$EU4_EVIDENCE_ROOT`. The private raw launch receipt includes window
probe observations. The worker invocation records the pinned executable,
capture and isolation libraries, and the final Release probe's SHA-256
`f43fba2aed268b469e4fb89a82549131bba0cea964ae8f7f0a8dc6f0bcda11f2`.

| Receipt | SHA-256 |
| --- | --- |
| `research/continuous-acceptance.dTEx6p/receipt-sha256.txt` | `f12984ecff216f3746c6fd12b5699c3852e4557b6ee872f235ba9cd55c65cfba` |
| `research/continuous-acceptance.dTEx6p/worker-invocation.json` | `db22975fd2686827bef23c79b56e1b772c260e0a93d03c90db44114e38a6792e` |
| `research/continuous-acceptance.dTEx6p/worker-settlement.json` | `f54aee5f21536ef5ae0a4dda0e2d939bfd5d45b5eed21451c6ee9e1298547ee2` |
| `research/continuous-acceptance.dTEx6p/fresh-comparison.json` | `01fcc6bce8e33cfc86c2dfbfe13286a36b323364274261a4e807ad8001d1f6d8` |
| `research/dsh-capture-rp_erqh0/acquisition/launch-receipt.json` | `f43ba6ead39679433a616e4ff6ee7a8182561157166073aac9e03d670469ca75` |
| `research/dsh-capture-rp_erqh0/display-restoration.json` | `ce6b64278e807b75081c8d8f523aaf9b16cb9d32bf90d6525aa2acf26ed15b43` |

The checksum list includes the prepared request, worker result, workload
and observation manifests, raw selected pixels, verification and comparison
reports, protected-inventory snapshots, and independent qualification report.

## Discovery, inspection and diagnostic access

`tools.evidence.inventory` enumerates the root's existing records: workload
summaries from `workloads/*/input/workload.json`, import tiers and references,
function and rendering verification records, the newest qualification receipts
and research diagnostics. It writes no index and reads no payload. An invalid
record is reported against its entry rather than aborting discovery.

`tools.workload_view.inspect` summarizes one workload and selects one
operation, resource or program. It normalizes through the canonical view, reads
declared metadata only, and reports program sources and identities, targets and
attachments, render state, attributes, uniforms and samplers, sampled textures,
preceding producers and later consumers.

A historical single-draw workload is converted by
`tools.workload_view.prepare()` into a fresh derived directory before native
execution. Every declared resource is admitted through the evidence checks and
copied independently; undeclared entries and symlinks are not propagated, and a
nested or nonempty destination is refused. `preparation.json` records the source
manifest digest, the canonical artifact digest and the converter revision. The
native observation must report the digest of the artifact actually executed;
attribution refuses a missing or different reported identity and never replaces
it with an expected one. Only then is the manifest bound to the source identity,
with the executed canonical identity retained separately in
`effective_input_sha256` and `workload_derivation`. Qualification admits the
candidate observation through the existing trusted output check first and
attributes the admitted dictionary in memory, leaving the raw native file
unchanged. Receipt inconsistencies are refused, not silently ignored.

The model-facing `eu4_inspect` tool exposes both operations. A model-supplied
reference input may also use `evidence:<relative path>`, which resolves only
under `$EU4_EVIDENCE_ROOT/research/`, the agent-readable diagnostic class.
`workloads/`, `import/`, `original/` and `qualification/` are not reachable
through that form. The agent may inspect protected references diagnostically
through ordinary read-only filesystem access; extending tool-mediated access
requires a demonstrated diagnostic need and never grants writes. Protected
references remain independently sourced and immutable, and they are not supplied
to candidate execution. The diagnostic class is read-only in practice: the tool
path admits only regular existing files or directories.

## Native function observations

`tools/trace.py` is the operator-side bounded native observer. It launches the
pinned executable under LLDB with the qualified background display environment
and isolation libraries, verifies the executable identity, stops at one
declared function entry, captures declared registers and memory before and
after the function returns, and retains `request.json`, `observation.json` and
`lldb.log` in a fresh admitted directory. The result is authentic-original
evidence for that invocation; it is not independent qualification and is not
exposed through the autonomous DSH tools.

The tool requires the explicit executable path, LLDB function symbol, entry
RVA, display isolation libraries, SDL window position and observation
selectors. Live launches need no approval and must follow the background-display procedure in
[AGENTS.md](../AGENTS.md#8-execution-documentation-and-completion). A captured
observation does not by itself establish window placement or focus isolation;
those remain separate operator-side checks.

## Protected-evidence inventory

Protected integrity is bound by path-and-SHA-256 manifests, not cardinality.
Before the isolated publication the three protected subtrees contained 3,750
regular files (manifest `04ecc268cabc0099cab855b8b072b6394b3ec07ea6379e2cdbd1c34ab807d053`);
after admission they contain 3,769 regular files (manifest
`e2a1359cd46f0180e97a479cc2ede79400b5c406bec046f194aadbb5b0445995`). The
publication added exactly 19 authorized paths; no pre-existing file digest
changed and none were removed. The receipt is
`research/protected-publication-receipt-isolated.json`, SHA-256
`358e89ea74cda3bb024f7e6d04861fd6186c178a464ae64ebc7c35169ddc7263`.
Earlier "3,819" and "3,835" figures are historical operator path counts whose
scope cannot be reproduced and are not used as integrity evidence.

The authentic-translation work performed no writes under the evidence root; it
only read the admitted bytes. A subsequent external `ordered-resource-continuity`
admission (F2) raised the current tree to 3,816 regular files; its construction
and identities are recorded below. It did not modify any pre-existing protected
path.

## Ordered authentic workloads

The retained `original/rendering/menu-frame/` collection remains the principal
ordered-workload target, with its recorded event-stream (`47bda04c…`) and image
(`ff2f4e2b…`) identities unchanged. The updated `redevelopment` at `11909891`
integrates D2, E2 and F2; a development normalisation and receipt are retained
at:

```
$EU4_EVIDENCE_ROOT/research/g2/menu-frame/
    convert_menu_frame.py        one-time converter (not a runtime dependency)
    menu-frame-conversion.json   source, converter and workload identities, event dispositions,
                                 reconstruction boundary, protected references, assumptions
    input/                       canonical ordered workload (331 operations, six targets)
    reference/                   captured intermediate and final observations
```

The converter disposes every one of the 326 source events: 317 draws, seven
initial clears folded into target initialization, one mid-frame clear, one clear
of a never-reused target, and 13 inferred ordered buffer updates. The five
sampled offscreen textures are target-backed and are not re-uploaded from
captured snapshots. The four offscreen observations 431, 432, 443 and 447 match
exactly; 433 differs by at most two channel steps and the final frame differs on
18,603 pixels. The full frame is therefore **not admitted** into `workloads/`,
no `menu-frame` mandatory case exists, and no independent qualification is
claimed. The frame was not executed through the F2 Metal ordered path and no authentic
E2 translation of its seventeen programs was established. Metal selected
observation is implemented with ordered GPU-side blits and tested on the
ordered continuity fixture, not on the authentic frame. The per-event
disposition receipt and resource-continuity observations are retained beside
the conversion receipt.

Independent qualification of the redevelopment infrastructure (approved
candidate/validator `e29f56b2f3237930818a019afd4c172f9d121ada`) passed all ten
mandatory cases. The report at
`$EU4_EVIDENCE_ROOT/qualification/g2-final-20261204T1115/qualification.json`
has SHA-256 `2e07c5d351bc6b5f1295e6eabec508ea202b0e1b57686421d4fa683e8601b597`;
the protected evidence inventory was unchanged before and after (3,816 files,
SHA-256 `5140acc6fe19cfbbb7ec70d192e78f03cd7005df1623b4d0c4a68fc3e3186625`).
This receipt qualifies the infrastructure and observation mechanism, not the
authentic menu frame. [Development reconstruction](knowledge/renderer/menu_frame_reconstruction.md).

Framebuffer-to-texture transfers have no admitted execution semantics: no
currently admitted canonical workload exercises the relevant transfer
behaviour. Historical findings about `_GfxResolve` and framebuffer-to-texture
transfers remain research references, not admitted evidence; they do not
establish that a source region came from `glCopyTexSubImage2D` rather than a
framebuffer blit, and those are not interchangeable.

## Synthetic ordered continuity package

`workloads/ordered-resource-continuity/` is a synthetic, analytically
constructed ordered workload used by the two mandatory ordered qualification
cases. Its `input/` contains the canonical manifest and declared blobs only; no
expected image or intermediate reference is present. Its `reference/` contains
23 validator-only canonical top-left RGBA8 images: the final output, the
omission output, and the restore/post image for each of the seven draws. The
omission per-draw image is used for both phases because the draw is suppressed.

Construction: four quadrant draws leave red (non-indexed bottom-left), green
(indexed top-right after a 16-bit index-buffer update), magenta (bottom-right
under a restricted colour-write mask) and blue (top-left under a scissored
recorded clear). Each producing scene state is sampled into a different output
quadrant before a later operation can overwrite it. A recorded output clear is
the only change visible when every draw is omitted. Every image was calculated
from the fixture geometry, operations and exact colours; none was taken from
candidate execution. Each analytic image was then checked against the trusted
OpenGL observation before the package was admitted.

| Record | Value |
| --- | --- |
| Manifest SHA-256 | `1d4893d2607e1b9c79c2a5d62e04da5cde9bd87a21e3e5281cbb539e51030327` |
| Import record SHA-256 | `04104769bbabf4f60b640f9f8d610ac6e19877d3b288591869e0008f2cce92b0` |
| Final reference SHA-256 | `4be79574ea81347fc89d5e842974ce72dd659b760e7e6f10e39fde8de0aedb8e` |
| Omission reference SHA-256 | `577c18e7087501cba4e970698977f9f1ec6bca15aa3b0b31e64f35bd725e3e5f` |
| Evidence tier | `synthetic` |
| Imported source revision | `1b27ebda` |
| Development self-test report SHA-256 | `d374e2bc359df0cfd3b554421cf6f6eab29706fea9764432b96479c7feea015e` |
| Independent qualification report SHA-256 | `e404803e257c0d2a622b2934b4f067fb8119209679021ec6be7027359efe7819` |

The two qualification cases `ordered-gl` and `ordered-metal` reference this one
protected input. The GL runner compares every restore/post image, the effective draw descriptor,
native buffer and attachment identity, sampled attachment payloads and the
omission result. The Metal runner executes the derived program index twice and
requires identical raw results and an exact final image. The independent
qualification report at
`$EU4_EVIDENCE_ROOT/qualification/f2-independent-ac709990/qualification.json`
reports aggregate `pass` and all ten cases `exact`. The development self-test at
`$EU4_EVIDENCE_ROOT/qualification/f2-development-ac709990-r1/qualification.json`
is not an independent qualification. Neither runner receives the protected
reference during candidate execution.

The retained authentic `menu-frame` evidence still has no admitted normalized
ordered workload. This synthetic package establishes the execution and
qualification pathway; it is not authentic frame evidence.

## Stage E.1 typed qualification cases

Stage E.1 adds four mandatory Metal cases in `validation/qualify.py` without
adding external captured payloads, independently qualified alongside the ten
existing mandatory cases at candidate/validator revision
`0032129b06c2414661ab9f1dbdb38989f95559b3` (receipt
`$EU4_EVIDENCE_ROOT/qualification/stage-e1-0032129b/qualification.json`,
SHA-256 `afbaa0f1f2d27d6418c430d816d123c24182c61a5f296c926d887ea5f750754d`):

- `incremental-metal-draw-x86_64` and `incremental-metal-draw-arm64` reuse the
  existing external `offscreen-isolated-capture` (`original-eu4`) package:
  draw, state, and resource payloads stay unchanged while
  `eu4_replay_metal_incremental` validates `eu4_gfx_mip_chain` pre-projection
  and applies the approved `max_level = 0` texture-descriptor projection.
- `incremental-metal-lifecycle` and `engine-seam-gfx-draw` execute synthetic
  typed fixtures defined in `validation/lifecycle_fixture.h` and
  `validation/host.mm`. Before compilation, `validation/qualify.py` verifies the
  pinned SHA-256 digests of those source files (`a81592b2…` and `f6cc0471…`),
  embedded shader sources, the canonical translation-only input
  (`_engine_translation_input`, `da1f8ef1…`), and the analytically derived
  canonical `BGRA8` `top_left` 4×4 reference bytes (`SYNTHETIC_REF_HASHES`,
  including intermediate `after-refusal.bgra` `2239f51e…` and final
  `result.bgra` `c95f07c8…`).

## Static reverse-engineering corpus

The pinned executable's historical Ghidra export is an immutable retained
research corpus. Routine static research reads its SQLite/FTS5 index through
the canonical `eu4_research` / `tools.research` interface and requires neither
Ghidra nor Java. The corpus is not copied into candidate worktrees. It is kept
in the ignored `static-research/` directory at the root of the primary
checkout, shared by all branches and linked worktrees; the canonical resolver
finds that directory from the current checkout's Git worktree metadata. When
`EU4_RESEARCH_CORPUS` is set, it instead names an absolute retained export
directory. The directory must contain `index.sqlite` and `provenance.json`.
The adopted corpus is the historical export moved without content changes on
2026-12-19 from
`.local/eu4/b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d/exports/auto-v1-20261013/`
to `static-research/` on the primary checkout. The model cannot select a
database path, executable identity or export revision.

### Verified identity and coverage

The retained export matches the current pinned target
[docs/knowledge/target.json](knowledge/target.json): executable SHA-256
`b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`, image base
`0x100000000`, baseline revision `auto-v1-20261013`. Its `provenance.json` and
the SQLite `provenance` table agree on `binary_sha256`, `baseline_revision`,
`inventory_digest`
`772382c8093eddc5a0525b2f34e4c709db5f8677428dcea996a52a58be9e340c` and
`inventory_bundle_digest`
`1eaff96fe79d6b142a7c158a9701e24b78d11cc84e9e2f44cb8aed75d5bf7cae`.
Every retrieval response is checked against the pinned executable identity and
the adjacent provenance recording; a missing database is `unavailable` and an
identity or provenance mismatch is `identity_mismatch`.

Measured retained coverage:

| Metric | Retained value |
| --- | ---: |
| Inventory functions (`inventory/functions.jsonl`, SQLite `functions`) | 85,826 |
| Internal functions in the decompilation manifest | 84,779 |
| Manifest batches / files present | 170 / 170 |
| Successful decompilations (bodies and FTS rows) | 84,770 |
| Failed / timed-out decompilations | 7 / 2 |
| Thunks not eligible for decompilation | 1,047 |
| Call edges (`call_edges`) | 544,566 |
| Sealed renderer snapshot packages / functions | 45 / 4,450 |
| Sealed renderer snapshot decoded instructions / bytes | 281,654 / 1,145,487 |

Representative records (`_GfxSetConstantBuffer`, `_GfxForceWireframe`,
`_GfxInit`, `_GfxSetIndexBuffer`) were compared with the raw inventory and
decompilation rows; their names, counts and complete pseudocode bodies match
the indexed records. The index's `pseudocode_fts` table has 84,770 rows and
SQLite FTS5 is available. The historical `provenance.json` records
`qualification.passed: false` because its mandatory mangled-name anchors were
not present in the inventory; this is a historical qualification record, not a
claim that the retained decompilation succeeded for every inventoried
function. Manifest completeness is likewise not complete decompilation or
complete executable coverage: thunks are not attempted, nine internal
decompilations failed or timed out, and the static call graph records direct
and thunk edges plus unresolved rows without resolving every indirect call.

The raw `inventory/` and `decompiled/` artifacts remain beside the index, and
the sealed `renderer_snapshot/v1/` archives retain exact instruction evidence
and per-batch receipts for their 4,450 selected renderer functions. The
maintained retrieval interface deliberately exposes only the indexed operations
(`resolve`, `search_text`, `function`, `decompile`, `callers`, `callees`);
instruction-level inspection uses the pinned original binary directly, and
arbitrary data cross-references or P-code are not claimed from this corpus.

### One-time adoption identity

Recorded once when the corpus was adopted; routine retrieval does not rehash
the database or reconstruct these derived identities:

| Adopted artifact | SHA-256 |
| --- | --- |
| `index.sqlite` | `723c1071e6d2c94069d5c69caac93627ab48322742fe0c869393680c76575db1` |
| `decompiled/batch_manifest.json` | `37b9ae44cd92b1168b77d7c1057b0be202d846628b7f58a55ff121841f02564a` |
| Manifest partition digest (historical definition) | `f4053feb82f77425c61c5bb117ccb0a7d930b6404987d2222152b4ada8f6ae4d` |
| Batch-set digest (sorted per-batch file digests) | `2758c300142a277b3598c5e04c195a350266d21e9030ecc48f29a70f77ea6022` |

The batch-set digest covers the 170 files in `decompiled/batch-*.jsonl`
(168,763,608 bytes). Per-query checks remain limited to the executable identity
and the four lightweight provenance fields above.

The SQLite database was built historically in WAL mode and is fully
checkpointed (the retained `index.sqlite-wal` is zero bytes). Routine retrieval
retains the immutable `mode=ro&immutable=1` connection with
`PRAGMA query_only=ON`, but first refuses a nonempty `index.sqlite-wal` as
`unavailable` with a checkpoint-preparation diagnostic; it never checkpoints,
repairs or rebuilds the corpus. It never creates the database, writes the file,
creates WAL/SHM sidecars, copies the corpus or launches Ghidra. If the index
were missing or stale, a one-time rebuild would be performed with the
historical indexing tools in a disposable environment, outside the maintained
runtime.

The launcher resolves the corpus through the same default (the primary
checkout's ignored `static-research/` directory) or an explicitly configured
`EU4_RESEARCH_CORPUS`, requires that resolved directory to exist outside the
candidate workspace and writable temporary storage, using the existing
trusted-path admission helper, and binds its absolute path into the confined
DSH environment. The retained `index.sqlite` and `provenance.json` must be
regular non-symlink files; WAL inspection and immutable SQLite access use the
same canonical database path.
The same resolved corpus protects output admission: query destinations inside
it are refused, while ordinary fresh disposable output elsewhere remains
permitted.

### Remaining Ghidra dependency

Ghidra remains an external research dependency for the supplementary
emulated-original function path only. `tools.research.emulate` runs the
bounded emulation path of `tools/ghidra/EmulateFunction.java`; the function
differential's exact scope check uses that script's function-body branch. Both
open the pinned project recorded at
`$EU4_EVIDENCE_ROOT/original/ghidra_project.json` with `-noanalysis -readOnly`
and verify the imported program identity. They require `GHIDRA_INSTALL` and
`JAVA_HOME`. Routine indexed retrieval never enters that path, and an
unavailable project does not degrade or redirect static retrieval.

### Retrieval scope and limitations

The canonical operational contract (`resolve`, `search_text`, `function`,
`decompile`, `callers`, `callees`, FTS5 syntax and tokenization, pagination,
excerpt and response bounds, statuses and corpus provisioning) is in the
[native tool guide](../dsh/README.md#scientific-tools). Search matches are
static-analysis leads, not proof that the original binary lacks or performs a
behavior; absent results are limited to the retained export and tokenization.
`function` reports only retained metadata and never fabricates body extents,
ABI descriptions or inferred types; instruction counts and decoded bytes do not
establish contiguous function ranges. Where the indexed `call_edges` table
records a callsite inside a function, `resolve` may report that reliable
containment with the requested address, actual entry, identity and
`relation: interior-callsite`; arbitrary interior addresses are not assigned a
containing function from the nearest preceding entry. Live evidence remains
bound to the observed artifact and its unverified source association; later
candidate source or build changes require proportionate reacquisition of affected
authentic observations rather than retrospective attribution. `decompile` never substitutes an empty
body for a failed decompilation. `--out <fresh-dir>` admits one fresh output
directory and writes one `query.json`; exploratory queries produce no retained
artifact. Established findings belong in `docs/knowledge/`, not in a
query-artifact store. Static evidence remains distinct from native behavioral
evidence.

`eu4_inspect` (also `python3.14 -m tools.evidence`) enumerates retained evidence
metadata without reading payload bodies and pages with `limit`/`offset`. The
research listing is paginated from directory metadata before enrichment, and
only selected entries read declared acquisition/request/lifecycle metadata for a
concise `function_observation` summary (identity, mode, status, tier and
replacement); observation payload documents are not read. The raw retained
acquisition remains the detailed record. Static `resolve` reports an explicit
signature mismatch as absent, gives exact full-signature matches precedence, and
labels signature-less corpus candidates `match: name-only` rather than exact;
an explicitly incompatible signature or qualifier does not fall back to a
partial substring match. Symlinked research roots are rejected, linked or
escaping trace directories are not enriched, and malformed or contradictory
trace metadata is isolated without failing the inventory page.

## Raw acquisition artifacts

A native capture writes one raw acquisition directory:

```
<fresh-capture-directory>/
    request.json               bounded selection and executable/library digests
    observation.json           native ordering, provenance, scope and artifact identities
    workload.json              canonical replay input when the sequence is represented
    observations.json          selected reference images bound to the workload digest
    observed-0-restore.bgra    original initial color bytes for the first target, if seeded
    observed-0-post.bgra       one-draw reference, or a later indexed post image
    frame-0-pre.bgra           selected back buffer before presentation, when available
    blobs/<resource-id>.bin    declared immutable workload payloads
    launch-receipt.json        operational evidence for a new original-process capture
```

A `gl-shadow` direct acquisition uses the same launch, receipt and restoration
layout with `observation.json` carrying the observer-owned `gl_shadow` report:
compiled-index committed hook coverage and the authoritative registration
inventory parsed from `renderer/live/gl_live_sites.h`; one bounded, contiguous
`invocations` sequence through the first issue whose records store only a site
ID tied to the committed hook table, parent, thread, caller, `disposition`
(`independent` or `delegated`) and an optional per-present comparison result
(`matched`, `mismatched` or `missing`); each record carries its invocation ID; clean matched frames are folded into
per-site `compacted` counters that must account for every ID gap, and the reader
derives selector totals and presentation counts from
the sequence rather than trusting native aggregates. Parent-owned child records
also carry `parent_owned` and `delegated` markers, count delegated calls
separately, and are accepted only on the recorded parent routes; any other
nested call stops incomplete. Separate post-issue O coverage records use the
same compact site identity without outcomes.

A `gl-shadow` run that ends in an issue also retains `scenario.bin`, the
recorded inputs and original observations up to that issue
([format and limits](knowledge/renderer/live-seams.md#scenario-record-and-replay)),
listed with its size and digest in `artifacts`. Verification checks the stream
and that it ends at the first issue. An offline replay result is diagnostic: it
shows what a library does with these inputs and is not independent
qualification.

O submissions and lifecycle resource mutations are tagged with invocation,
context, thread and pre-issue order. Pre-issue work is admitted only with an
active invocation in the engine context or an explicitly documented independent
startup path. The documented paths are the pinned SDL renderer-create
(`0x12e15c0..0x12e18e0`), GL texture-create (`0x12eb420..0x12ec4d0`), GL
texture-update (`0x12ec4d0..0x12eca30`), SDL splash (`0x12ed010..0x12ef7f0`)
and graphics-settings probe (`0x15ed388..0x15ed9fc`) ranges in the admitted
executable, plus AppKit-owned independent contexts identified by their
`AppKit.framework` caller image. Any other unowned pre-issue effect makes the
transaction incomplete.

The report also carries explicit duration/byte limits and retained bytes
computed from the serialized observation plus retained artifact payloads, with
receipt space reserved inside the byte limit; the earliest issue with typed
full-width arguments (`arg_types` distinguishes pointer, integer and IEEE float
bits), consumed named input digests and expected/actual effects; optional
render-target and upload contract projections validated against their shared
`validation/function_compare.py` contracts; and matched O/G clear and transfer
witnesses that pair each dispatched effect with its G counterpart. A missing-implementation report retains the entry's
complete typed direct inputs; the observer tolerates immediate-mode GL inside any
owned call. A frame discrepancy retains the paired G frame for
`compare_pixels`. For a non-present first issue, the retained O frame is the
next completed post-issue presentation and remains O-only. The acquisition has
no `workload.json` or `observations.json` and its projection is
`not_requested`; it is candidate shadow evidence, not original qualification
evidence. The inner observer keeps bounded O submission summaries while
excluding shadow-context GL calls from O's stream and blocks clean attribution
on consequential unsupported or immediate-mode operations, except immediate-mode spans inside an owned call; documented independent
startup work is admitted by its path. Shadow mode never performs workload projection or
acquisition operation limits.

**Shadow presentation identity.** The only presentation identity is the active
engine `_GfxPresent` invocation number. G uses the shared invisible native
drawable (`renderer/gl/drawable.mm`) as its default framebuffer with an
independent share group; one G context is retained for Phase 0, configuration is
checked against O's observed extent, samples, color encoding and depth/stencil
precision before rendering, sRGB enable changes are applied in place, and an
extent or attachment-format change stops incomplete before touching the
context. Its private presentation flush is excluded from O's presentation
stream. An observed O presentation is retained only when the flush occurs while
that invocation is active, on its recorded thread, in its actual engine context
and against the observed drawable; each dispatched present invocation carries
its O/G comparison result and the retained `gl_shadow.frame` carries the
matching `presentation_invocation`. The first issue records that same
invocation in its `invocation` field. A `frame_divergence` requires the issue
selector `present`, `issue.invocation == frame.presentation_invocation`, the
exact verified frame records as expected/actual effects, and a non-exact O/G
pixel comparison; any other issue retains the first O frame at or after the
issue, including an O frame retained on a failed present readback at the same
invocation as incomplete diagnostics. Every present invocation before a
credited issue must have one matching O/G comparison and zero missing
observations; an issue invocation must lie within the recorded contiguous
prefix, and every nested invocation must name its active same-thread parent.
Unrelated flushes are excluded from comparison accounting, ambiguous or missing
correspondence makes the result incomplete, and a `missing_producer` or
callable `missing_implementation` issue needs its own preparation or
unimplemented outcome, while other discrepancies require a failed reconstructed
dispatch. Missing-boundary issues additionally require the contract's full
typed argument list and named input extents (for `_GfxDraw2dLines`, master,
four-float color, two floats per positive vertex count and the optional shader
header). Isolation and context restoration failures are terminal operational
failures, not scientific discrepancies.

`tools.capture.verify` checks acquisition scope, identities, resource
provenance and image association. It uses the native GL host's no-context
admission for represented workloads. `--current` also checks the installed
executable and library. Diagnostic frame images, when present, are verified
against their witnesses even if the acquisition cannot be replayed. A raw
package contains reference images and remains outside candidate qualification.

The corrected receipt records the requested boundary and the canonical
projection disposition separately. A verified `prefix` is diagnostic and
cannot pass complete-workload admission or staging. It carries only reference
images actually associated with that prefix. An unsupported submission can
therefore leave a usable canonical prefix with a missing final image.
Reviewed `eu4_compare` admits retained OpenGL pre-swap and Metal
presentation images through the capture verifier. It checks geometry,
association, payload digests and operational settlement even when a replay
workload is unavailable. It reports logical execution correspondence,
scene and input correspondence, and pixel equality separately.
Pre-presentation images use the preceding replay operation as their ordered
comparison position. The launch receipt binds the prepared request and
records the actual window probe samples and cleanup disposition. While
the first visible window settles, the probe must establish one window fully
contained on the qualified display and continued foreground isolation.
Full geometry is required for launch admission and every subsequent
sample. A frame request can postpone its start by a bounded count of
presentations observed through the supported Cocoa route, which the receipt
records separately from the captured frame count.

On 2026-12-03 one bounded original run produced a complete one-submission
acquisition at caller `0xed7ba9`: executable `b3d38876…`, x86-64, macOS
`26A434`, library `33ca4581…`, attachment 447 level 0 RGBA8 864 × 558 without
depth or stencil. The run was launched directly, not through the documented
BetterDisplay background procedure, so display isolation is unverified for this
acquisition; the rendering observation is unaffected and remains retained
development evidence. The later isolated acquisition is published under
protected evidence and independently qualified as
`offscreen-isolated-capture`. The raw direct-launch acquisition remains at
`$EU4_EVIDENCE_ROOT/acquisitions/offscreen-20261203T180847Z`; its staged package
is outside the protected trees and is not admitted.

### OpenGL and Metal live frame acceptance

At `505595fe`, the shared `present_indices: [1, 613]` selector retained
two 1728 × 1117 images from each of three independent authentic EU4 launches.
All images had an admitted `_GfxPresent` witness at caller `0x149db0e`.
The reconstructed OpenGL launch selected the `present` site.
Every launch passed window isolation, exited with status 0, and had
verified reaping and settings restoration.

| Presentation | O/G mismatching pixels | O/M mismatching pixels | G/M mismatching pixels |
| --- | ---: | ---: | ---: |
| 1 | 0 | 0 | 0 |
| 613 | 1,677,426 | 1,719,977 | 1,720,212 |

Each pair compared 1,930,176 pixels. The exact startup pairings and the
later mismatches exercise the verified comparison path. Scene and input
correspondence remain unestablished, so the later differences cannot be
attributed to a rendering change. Live transfer readback and replay
causality were exercised by native controls.

The raw acquisitions are retained under `$EU4_EVIDENCE_ROOT/research/`.
Reopen `dsh-capture-mafxosc6/acquisition`, `dsh-gl-plurzun1/gl-live`, and
`dsh-metal-7g04wdkv/metal-live` with `tools.capture verify`. These captures
serve as diagnostic acceptance evidence for the harness.

### GPU capture symmetry and workload-validation controls

The shared selection admits any increasing engine-presentation indices, not
only a consecutive window starting at presentation 1. A later window retains
the predecessor operations from context activation (OpenGL) or adapter
adoption (Metal); an unselected swap occupies an ordered frame boundary without
being counted as a requested engine presentation or retaining an image. The
resulting workload and its live observation manifest bind the same workload
digest and observation operation indices. Bounded windows are selected at
engine presentation boundaries; the shared `_GfxResolve` destination is the
logical transfer observation for both backends.

Metal direct draw/clear requests use one mutually exclusive experiment
classification across configuration derivation, admission, launch completion
and verification: presentation, resolve, direct submission window, or ordinary
observation without selection. A direct request starts at its first matching
engine-caller submission and retains one consecutive draw/clear submission
window; only the final window image is observed. `first` excludes indexed
draws, as in the original-GL selector. Predecessor operations and presentation
boundaries remain ordered for replay, while a presentation during the active
window is an incomplete capture. A directly selected default-target clear
reuses its observation readback for the first-clear checkpoint, implicit
presentation selection is exclusive to ordinary observation, and the monitored
Metal launch recognizes direct completion before the trusted GL replay-host
preflight. The production-config fixture drives request, derived native
configuration, native parser, selector, execution, report completion, cold
verification and GL replay for single and multiple submissions, clear followed
by draw, indexed and non-indexed draws, selection after presentation, and
resolve; a 100,000-submission request exercises the native window bound without
the removed fixed-size observation array.

The reviewed framebuffer comparison carries two GPU-effect contracts:
`presented-frame-pixels` for `_GfxPresent` and `resolve-destination-pixels` for
`_GfxResolve`. Progression matches the function-effect occurrence and execution
boundary, then establishes correspondence from semantic inputs rather than
serialized workload identities. Frames compare their causal operation prefix
with backend-local identifiers, program variants, translation metadata and
unused depth/stencil target aspects normalized. Resolve comparisons require the
captured source and destination extents, formats, samples, regions, source
content digest and previous destination content where the transfer does not
completely overwrite it; resulting destination pixels remain an independent
observation. Pixel equality alone, an unestablished input identity or a
stable-region match does not carry an effect. Incomparable and unsupported GPU
comparisons are diagnostic only and cannot block or advance progression;
corresponding exact and material divergent results enter the existing
resolution mechanism, including `supersedes`/`reason`. A GPU effect occurrence
is not treated as an engine function-entry invocation.

A Metal live workload records each program's captured translation identity
(attribute locations/components and sampler units/orientation). Capture
admission refuses a missing or inconsistent identity, and the existing offline
translator verifies its deterministic derivation through the same helper before
translating; an orientation variant is exercised by the live native workload.
The workload fixture now retains asymmetric offscreen content sampled through
that orientation variant, material buffer and texture updates, a consumed
resolve destination and disjoint observation regions; omission or incorrect
execution of each staged operation is detectable from the replayed frame. Both
live workload projections retain `observations.json` through one shared
manifest constructor; replay comparison checks each replay against that
manifest, not only against the other replay.

An unselected presentation swap whose native observation fails after populated
drawable contents no longer discards its boundary or leaves stale continuity:
capture invalidates the drawable and refuses a complete workload projection,
while the unselected-swap readback omits the full pre-image when only continuity
metadata is required. Metal and GL capture windows share a 30 s default and
the selected-presentation/workload-adoption origin; expiry prevents publication
and discards the unfinished workload journal independently of the outer launch
budget. Native controls exercise an unselected observation failure followed by
partial drawing and a selected presentation, and a Metal window expiring
between selected presentations.

Semantic input normalization content-addresses immutable resource payloads so
identical shader sources retained under separate program-variant resources
correspond, preserves allocation identities for mutable targets, textures and
buffers, and canonicalizes effective clear and draw state: inactive raster
parameters are dropped while enabled capability parameters remain, clear
payloads outside the clear mask are ignored, and unused target depth/stencil
aspects are omitted. Mutable buffer allocations are derived from the typed
draw/buffer references in the causal operation prefix only and never merged by
identical initial contents; tests cover identical-content allocations, updates,
subsequent draws, retirement/recreation and prefix invariance when a later
operation reuses an earlier immutable payload as a buffer. Native producer
controls exercise the Metal shader-variant serialization, inactive/active blend
and clear-state cases, and actual GL/Metal clear workloads.

Metal live and replay standalone transfers share one validation and execution
domain: partial-width, full-height left-edge copies into renderable standalone
2D colour levels are admitted on both paths, while partial-height, scaled and
format-incompatible transfers remain refused. The one orientation-aware
shader-copy path is used for target-to-standalone copies independently of
pixel-format equality; same-format and different-format full/partial overwrites
are covered, and the live partial workload fixture consumes its destination in
a later draw that GL and Metal replay both reproduce exactly. Multisampled
resolve witnesses reuse the existing target-readback preparation (including
the single-sample target cache resolve) without a duplicate backend path or
changing target contents; O/G/M acceptance covers a 4× MSAA source on both
backends, and presentation, single-sample resolve and multisampled resolve run
as three independent progression investigations. The shared logical draw/clear
selector domain now reaches native Metal: selected clear/draw operations reuse
the existing typed submission, target readback, canonical workload journal and
observation-manifest infrastructure, with one observation path for both
selectors and no separate Metal evidence framework.

The native acceptance control executes O (original GL), G (reconstructed GL)
and M (native Metal adapter) independently through the shared test host and
the normal capture admission. Each mode produces its own frames, partial
standalone resolve destination and workload; no Metal output is copied from GL.
Both GPU-effect contracts are admitted through `verified_frame`, compared for
all O/G, G/M and O/M pairs with semantic frame prefixes and effect-bound resolve
witnesses, and driven through `scientificProgress` (open, observe O/G, advance
to Metal, observe G/M and O/M, settle) with the real Python progression proof.
The partially overwritten asymmetric standalone destination is verified on both
backends, including preserved contents and orientation normalization; a 4×
multisampled partial standalone resolve is included in O/G/M acceptance. Full
overwrites skip the previous-content readback, allocating transfers remain
diagnostic-observable without previous contents, and a failed optional witness
does not discard an otherwise useful observation. Metal checks expiry again
before recording a frame or resolve destination.
On 2026-12-27 under the operator-bound launch files, the first authentic Metal
direct-clear capture selected `{"start_clear": 1, "submissions": 1}` at
`_GfxClear` caller `0xedfbef` and retained the default-target clear and exact
GL/Metal replays, but the loading-screen stop required owner SIGKILL after the
termination grace (signal 9), so that acquisition remained diagnostic.

A later clean `cc3e4202` round selected `{"start_clear": 1, "submissions": 1}`
with `caller_rva: 0x146e986` at the offscreen `_GfxClear` boundary. O
(`research/dsh-capture-sgxt0ylo/acquisition`), G
(`research/dsh-gl-aqjk1npv/gl-live`) and M
(`research/dsh-metal-2g0gmd5v/metal-live`) each admitted with operational
termination exit 0 and retained `observed-0-post.bgra` (SHA-256
`7565a5df0e434bdd7f33fc140939d95acc08474b7e316f5d23372eb4fbaa1759`, 629×286).
The M workload retained one clear operation after trimming unneeded predecessor
history and replayed exactly through both GL and Metal hosts (0/179,894
mismatched pixels); O/G/M canonical comparison was also exact (0/179,894).
This is an operationally admitted authentic direct-clear observation and replay
through both backends.

A clean `374500d8` round reacquired the same caller-bound direct clear with
the consolidated minimal workload and single physical image payload: O
(`research/dsh-capture-7x8mlrv6/acquisition`), G
(`research/dsh-gl-i9_wsege/gl-live`) and M
(`research/dsh-metal-veag2p93/metal-live`) each admitted with operational exit
0. The M workload now contains exactly one target (`target-0`) and its optional
colour texture (`texture-0`), one clear operation, no resources or programs,
and only `observed-0-post.bgra` (no duplicate `checkpoint-clear.bgra`). All three
frames were admitted by `capture.verified_frame()` as full-color `_GfxClear`
observations with matching caller `0x146e986`, occurrence 1, target description,
clear parameters and affected channels; `gpu_effect_record()` reports exact
`clear-target-pixels`. Canonical O/G/M comparison was exact (0/179,894), and the
M workload replayed exactly through both GL and Metal hosts.

A clean `515a6670` authentic Metal menu-draw capture at `_GfxDraw` caller
`0x1486ad9` (`research/dsh-metal-rar1odee/metal-live`) retained 13,636
operations (741 draws, 150 programs, 625 textures) and the selected
`observed-13635-post.bgra` image. Investigation of its replay refusal found the
captured `UNIFORM0` array carried a seventh vec4 from the engine constant-buffer
extent while the GLSL declaration and live Metal executable metadata establish
six consumed elements. Live capture now normalizes the canonical uniform extent
to the executable prefix (leaving engine master and retained state unchanged);
offline translation and the GL backend likewise accept declared-array padding
and mirror the original generic default for unbound vertex attributes. The
retained authentic workload now executes through both backends independently:
GL replay completes and diverges at the top row (684 pixels, maximum channel
error 6, operation 13635); Metal replay completes and is exact. This reports
execution success, pixel differences and the remaining renderer discrepancy
separately.

The shared observation path now records transfer destinations as canonical
`texture`/`level` observations. GL reuses its destination-observation readback
for a selected window ending in `glCopyTexSubImage2D`/blit; Metal reads the
actual destination texture and serializes its texture level. O/G/M
clear→resolve (`submissions: 2`) controls use partially overwritten destination
textures of a different extent from the source target and compare replay
manifests through `compare_observations()` on both backends. The GL replay was
executed without Metal shader translation.

Retained authentic OpenGL and reconstructed-OpenGL workload captures under
`research/dsh-capture-ea2z3s2q` and `research/dsh-gl-c87doqm2` (633 draws, 18
clears, two transfers and two presentations) were verified with their existing
schedule, translated, and replayed through the Metal backend. Both replays
completed and comparison against the retained live observations reported
divergence at the first observed draw (unfinished Metal coverage), not an
admission or serialization failure. These replays are diagnostic evidence, not
qualification, and no new live launch or protected-evidence write occurred.

### PR #378 ninth review corrections: admission symmetry and scientific identity

The cold verifier now enforces one canonical observation contract: target
destinations carry `target`, texture destinations carry matching `texture` and
`level`, and a transfer source target can no longer substitute for the selected
destination. Shared target/texture descriptor and extent validation is used by
both the GL observation manifest and the Metal direct-observation path. GL
copy-transfer destination continuity is bound to the selected texture level and
the observed copy destination; selecting a copy observation requires its
post-transfer continuity witness. Negative controls reject source-target
substitution, an incorrect destination texture or mip level, and
descriptor-disagreeing dimensions even when the image size and digest are
internally consistent.

Intentionally unbound active vertex inputs are represented only by the
canonical constant-attribute descriptor. Live Metal capture derives the
unbound declared inputs from the verified engine attribute metadata and records
the generic default `(0, 0, 0, 1)` at bounded free locations; offline translation
refuses captured records that omit an active input; and GL replay explicitly
sets constant attributes and rejects unexplained missing inputs. Excess uniform
elements are accepted only for declared arrays with executable extents;
non-array scalar/vector uniforms require exactly one element through native
Metal capture, offline translation, Metal admission and GL replay. The positive
six-of-seven-element array case remains covered, while scalar excess and
incompatible array extents are refused. A sequential two-program control writes
a non-default generic attribute and a later program reads its explicit default
at the same location, with identical GL and Metal results. The native
incremental MSAA/standalone-transfer control is restored in compact form with
operations across distinct command-buffer lifetimes, repeated resolves,
preservation of a prior resolve while the multisampled source changes,
unsupported sample/resolve configurations and standalone-transfer constraints;
the redundant UV boundary loops remain with the offline translation/replay
controls.

Clear-effect qualification requires positive execution evidence for the selected
`_GfxClear` boundary. Each qualifying capture records the boundary
implementation, observed engine caller and demonstrated clear-invocation
ordinal; reconstructed-GL qualification also requires the committed clear
installation slot and reconstructed boundary execution, while original-GL
qualification requires the original boundary. Caller-bound qualification also
requires an explicitly selected caller matching the observed boundary. Generic
GL clear captures remain admissible diagnostic observations without a
clear-effect anchor. The shared clear witness includes the logical target role
(`drawable` or `render-target`), without process-local native handles. Negative
controls with identical pixels reject mismatched function entry, caller,
invocation and target role.

The O → G → M clear-effect path was exercised through the existing
`progress.js` `scientificProgress` mechanism and the trusted
`_gpu_progress_admissible` proof: open the O/G investigation, advance to Metal,
observe G/M and O/M, and settle with reviewed provenance. That is synthetic
fixture evidence. The retained authentic clear acquisitions predate the new
boundary and invocation fields, so they still verify as request-bound
diagnostic observations but no longer qualify as canonical clear effects. No
new live acquisition or protected-evidence write was performed in this pass.

The retained authentic Metal menu capture likewise predates canonical constant
attribute records for its active unbound inputs. Adding those canonical defaults
to a scratch diagnostic copy still leaves the 684-pixel discrepancy, entirely on
the canonical bottom row (row 1116; maximum channel error 6). The difference is
already present after the preceding fullscreen postprocess draw (program-149,
target-backed linear sampling with clamp wrap and anisotropy 4) and the final
menu draw (program-7) does not touch that row. Setting anisotropy to 1 leaves
the 684 pixels unchanged; changing the magnification filter alters the
difference. This localizes it to a rendering-semantic difference in
target-backed linear texture sampling at the frame edge, not an attribute-state
or capture omission; equality was not forced through exclusions or tolerances.

Validation at `f26bbfe0`: the full Python suite passed 366 tests with 4
explicit skips; both native host architectures passed (arm64 401 checks, x86-64
405 checks, zero failures); and the DSH plugin suite passed all 32 tests. The
retained authentic clear and menu acquisitions verify as request-bound
observations. The retained Metal clear workload replays exactly through both GL
and Metal (0 differing of 179,894 pixels). Its direct single-clear image is no
longer admitted as a qualified clear effect because the historical acquisition
predates the clear-boundary invocation evidence; the retained O/G direct clear
images remain verified diagnostic frames without a clear-effect anchor. The
derived menu GL replay still reports 684 differing pixels (maximum channel
error 6) on canonical bottom row 1116.

### PR #378 tenth review corrections: translator inputs, diagnostic symmetry and authentic progression

Both translators now drop declared-but-unused vertex attribute declarations
while continuing to refuse an unmapped active input. A shared shader with one
mapped active attribute and one unused declaration translates through the
offline and native paths; the omitted-active negative check remains.

Diagnostic admission is symmetric across GL and Metal. `verified_frame()`
admits an unqualified direct observation only when it carries no effect kind,
anchor or clear witness, and rejects a partial effect for both engines.
The live comparator handles missing `kind`/`format` explicitly, compares
unqualified O/G, O/M and G/M frames without a GPU effect record, and cannot
advance scientific progression from diagnostic pixel equality. One or two
sided anchors remain explicitly incomparable or unpaired.

Clear-occurrence counting is per caller and runs under the existing GL
transaction lock; Metal counts only clear operations attributed to the selected
direct caller. The observation validator enforces strictly increasing boundary
invocations per caller rather than a single global sequence, so a frame with
clears from multiple callers verifies while each caller's own order remains
monotone. The GL stack-discovery path is one shared walker for ordinary
logical callers and clear boundaries, and the fixture-only main-image clear
symbol is disabled for reconstructed-GL execution and for symbols outside the
pinned main image. The Metal acceptance path now uses the production-config
sequence fixture and its report serializer.

Fresh authentic O/G/M single-clear captures were acquired at `_GfxClear` caller
`0x146e986`: O `research/dsh-capture-mazu5k1n/acquisition`, G
`research/dsh-gl-5htn5zh3/gl-live` and M
`research/dsh-metal-0wbaoh5o/metal-live`. All three verify with identical
qualified anchors `{entry: "_GfxClear", caller: "0x146e986", invocation: 1}`
and identical clear witnesses (logical role `render-target`, 629×286 RGBA8).
`tools.compare --reviewed-frames c83db44133fd8b52443b276c918434088b1fb1ff`
reports qualified pixel-exact `clear-target-pixels` for O→G, G→M and O→M.
The M clear workload replays exactly through GL and Metal (0/179,894 differing
pixels). The fresh evidence was opened, advanced to Metal, observed for G/M and
O/M, and settled with reviewed provenance through the existing
`dsh/plugin/progress.js` implementation and `_gpu_progress_admissible`.

The native translator marks declared active attributes that receive free
locations as translation-unbound without changing the trusted
`renderer/metal/backend.h` interface. The live wrapper rejects an attribute
that lacks both an engine layout record and that provenance, and otherwise
supplies the canonical constant `(0, 0, 0, 1)`. Fresh authentic Metal menu
capture `research/dsh-metal-vkp0olfa/metal-live` records those canonical
constant descriptors for the affected shader (`in_TEXCOORD3/4/5` at locations
4/5/6 with declared component widths and value `[0,0,0,1]`). Fresh authentic O
and G menu-frame observations (`research/dsh-capture-n2hzbayv/acquisition`,
`research/dsh-gl-tbyghv_l/gl-live`) verify after the per-caller ordering fix,
contain the same vertex shader source identity and record the effective generic
values `[0,0,0,1]` for those attributes. The fresh unmodified menu workload
translates and replays exactly through Metal (0 differing pixels); GL replay
also completes and differs on 712 pixels (maximum channel error 8), the
localized target-backed boundary-sampling difference left as a rendering
semantic finding rather than forced equal.

The restored native incremental MSAA control now fails explicitly when a
command buffer cannot be created, compares every pixel of both standalone rows
with the existing `rows_are()` helper using the expected red/green orientation,
and a surviving rendering test covers the target-backed mixed
minification/magnification refusal.

Validation at `067f9e9e`: the full Python suite passed 370 tests with 4
explicit skips; the native controls passed arm64 409 checks and x86-64 413 checks with
zero failures; the DSH plugin suite passed all 32 tests.

### PR #378 eleventh review corrections: symmetric observation admission, selected-caller clear accounting and stability anchors

Direct observation admission now uses one `_admit_observation_frame()` helper
before optional effect qualification. GL and Metal target and texture-level
observations all receive verified image bytes, SHA-256, width and height,
layout and origin, resource format from `_observation_extent()`, operation
index, canonical target or texture/level identity and workload/prefix
provenance. `C,D` and `C,R` direct sequences were added for O, G and M and pass
their actual retained images through `verified_frame()` and the reviewed
comparison path without mocking observation admission: the O/G pairs are exact
diagnostics, and every diagnostic pair reports an unestablished execution
boundary and no GPU effect record.

GL clear-effect occurrence accounting is now limited to an explicitly selected
`caller_rva`; the 128-entry caller table is removed, the existing transaction
lock owns one selected-caller counter, and ordinary presentation/draw captures
perform no clear-boundary discovery. A recognized clear boundary from another
caller is not selected. A native negative control runs reconstructed GL with
the original fixture clear instead of the candidate implementation; the
resulting evidence verifies as an unqualified observation without `kind`,
`anchor` or clear witness, so it cannot produce a qualified clear effect. The
fixture symbol fallback remains restricted to the current main image.

Stability comparisons again require matching effect anchors and a reconstructed
GL or Metal frame. Anchorless comparisons remain available only for
unqualified diagnostics; a negative control confirms an unanchored stability
request is refused.

Metal draw submission has one authoritative entry: every draw requires its
resolved executable program and the older program-less submission-at entry
point was removed. The native fixture's offscreen and default target extents
follow its configured backbuffer, and the existing migration instruction
section lists `clear-target-pixels` alongside the frame and resolve effects.

Fresh authentic evidence was acquired at code revision
`857b0dcbb011047d8bca9edcffd9c30723ad7424`. Clear captures at `_GfxClear`
caller `0x146e986`: O `research/dsh-capture-d8dvk23b/acquisition`, G
`research/dsh-gl-aom5o2ob/gl-live`, M
`research/dsh-metal-ubpxvymd/metal-live`. All qualify with invocation `1` and
identical target-role witnesses (629×286 RGBA8, 179,894 pixels); O→G, G→M and
O→M compare exactly as `clear-target-pixels`, GL and Metal replays each differ
on zero pixels, and the actual DSH progression opens, advances to Metal,
observes G/M and O/M, and settles with reviewed provenance.

Fresh authentic menu capture `research/dsh-metal-bva740js/metal-live` retains
13,636 operations, 741 draws, 150 programs and 625 textures. It records
canonical constant attributes `(0,0,0,1)` for the affected shader
(vertex-source SHA-256
`ada6a2844cabe629a13b64dd30d185bfe56fdd294d9adb44d44f7aca0a86e89c`) at
`in_TEXCOORD3/4/5` locations 4/5/6 with component widths 2/4/3. Fresh authentic
O and G menu-frame observations (`research/dsh-capture-12tkgul4/acquisition`,
`research/dsh-gl-cpm3gkzl/gl-live`) contain the same vertex shader identity and
record the same `(0,0,0,1)` effective values. The unmodified menu workload
replays through Metal with 0 differing pixels and through GL with 715 differing
pixels (maximum channel error 9), the localized target-backed sampling
difference left open as a rendering investigation.

Validation at `857b0dcb`: the full Python suite passed 370 tests with 4 explicit
skips; the native controls passed arm64 410 checks and x86-64 414 checks with
zero failures; the DSH plugin suite passed all 32 tests.

### PR #378 final native fixture alignment

The native `C,D` and `C,R` diagnostic fixtures now use equivalent deterministic
inputs: the Metal viewport follows the configured backbuffer, the GL draw
fragment produces the same white result as the Metal uniform draw, and both
transfer destinations start from zero-initialized storage. The actual retained
O/G/M observations for both sequences now pass `verified_frame()` and the
reviewed comparison path with exact pixels for O/G, G/M and O/M, while still
reporting an unestablished execution boundary and producing no GPU-effect
record. `AGENTS.migration.md` again states that exact G/M and O/M comparisons
are required before settlement. These are fixture, test and instruction changes
only; the retained authentic clear and menu evidence remains admissible
without another acquisition round.

### Evidence staging and admission

`python3.14 -m tools.capture stage` separates verified original acquisitions
into candidate input and validator references. A submission interval requires
an explicit caller. A frame interval requires its verified start and end
boundaries. Both require the full acquisition source revision and a quiescent
source. The staged import record pins request, witness, workload, payload,
reference and applicable launch identities, with `verified: false`.
Frozen single-draw acquisitions retain their original manifest shape and
`post.bgra` reference convention.

Publication into `workloads/`, `import/` and `original/` remains an
operator-controlled review outside the candidate: review the acquisition
witness, the staged import record and the native identities, retain the
immutable raw acquisition, deploy the staged package into new protected paths
and pin the final import-record digest in the trusted case data. No maintained
command writes protected evidence or replaces an existing protected file.

## Identity sources

| Artifact           | Identity                                                           |
| ------------------ | ------------------------------------------------------------------ |
| Original executable| `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d` (see [knowledge/target.json](knowledge/target.json)) |
| Historical revision| `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`                          |

## Collections

### synthetic-gl

Historical source: `.local/r2b-authority/07453ebc/review/` in the primary checkout, verified at historical revision `07453ebc`.

| Member           | SHA-256                                                            |
| ---------------- | ------------------------------------------------------------------ |
| Restricted package | `704fce9fd9ccf031cd3761ca3ae50a1ab1f59ed7c3d1c79a69c0194e7cc11513` |
| Expected BGRA    | `e5f58358cc2305886bae06af04a2c55098b36d97e2e9eb01dbd9e4cef885b0a7` |

16 pixels, 64 bytes, 4 × 4 default-framebuffer target. Historical authority: ARM64 synthetic OpenGL execution, one draw call.

### offscreen (authentic EU4 selected draw)

Historical source: `.local/r3-original-evidence/`, locator key `74c3f427-1fed-4545-bc26-0d968cd07f5d-1-31f9fe67f1558872-reference`.

| Artifact                       | SHA-256                                                            |
| ------------------------------ | ------------------------------------------------------------------ |
| Published package manifest     | `2c8af5db28b51900628e7030c965041f8b152d8c3e64c788dd597823a45a8c99` |
| Original seal                  | `31f9fe67f1558872719904bd14a0b7ec4df74c0839d131dae0befc79b6c62927` |
| Original pre-draw observation  | `e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a` |
| Original post-draw observation | `63c6d8c04571f84843ead7f8326b441ce85dcbc98ca9d6625003fdfdb593aad0` |

Selected draw: `_GfxDraw`, caller RVA `0xed7ba9`, `glDrawArrays(5, 0, 4)`, texture 447 level 0, RGBA8, 864 × 558, x86-64 legacy CGL under Rosetta.

### offscreen-isolated-capture (authentic EU4, BetterDisplay)

Raw acquisition: `$EU4_EVIDENCE_ROOT/acquisitions/offscreen-betterdisplay-integrated-20261203T214122Z`, retained under `$EU4_EVIDENCE_ROOT/original/rendering/offscreen-isolated-capture/` and published as workload `offscreen-isolated-capture`.

| Artifact | SHA-256 |
| --- | --- |
| Request | `37e45b7dcf3b63151157b887b65892ef5f091e7d2653b4505fc1ee753b068138` |
| Observation | `9c90d932930be94631e9e3b43459685ad3ccb132606568dd9fdb5ef14a937f90` |
| Canonical workload | `4ca5a49d72b5ad17935e96d06c4eab6465bfdf4a818e844127e209106fbe2b7d` |
| Seed | `e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a` |
| Authentic reference | `c1ea2b48a041d2397c4c250691877afe10837c32c8fa2cff004705bb3e3736f6` |
| Reviewed import record | `eb8b3bb99f24a6b36112aff5f083215c32905c2e50c9509c94c16be0abec8c1f` |
| Capture library | `a92ed17830ba0ce8d8c5f64a0f50754261b0810e6ab1bfe6be9e5de9ebf3e89a` |

Operational receipt: `$EU4_EVIDENCE_ROOT/research/offscreen-isolated-capture-20261203T220645Z/receipt.json`, SHA-256 `fa8be43c…`. The isolated run was independently qualified as the seventh mandatory case; the report is `qualification/d2-isolated-20261203T220837Z/qualification.json`.

### Authentic offscreen automatic translation

The retained authentic offscreen program is the first authentic automatic
translation target. The original stages are validated and preprocessed by
glslang, scanned through their effective interfaces, rewritten to GLSL 450 and
compiled to SPIR-V and MSL through the ordinary public translator. Development
execution on 2026-12-03 produced an exact Metal image:

```
$ python3.14 -m tools.shader_translate --input "$EU4_EVIDENCE_ROOT/workloads/offscreen/input" --out "$RUN/program"
$ python3.14 -m tools.replay --backend metal --input ... --program "$RUN/program/program.json" --out "$RUN/metal"
$ python3.14 -m tools.compare --reference .../reference/post.bgra --actual "$RUN/metal/result.bgra" \
    --width 864 --height 558 --reference-layout RGBA8 --reference-origin lower_left \
    --actual-layout BGRA8 --actual-origin top_left
{"exact": true, "mismatched_pixels": 0, "mismatched_channels": 0,
 "alpha_mismatches": 0, "max_channel_error": 0, "pixels": 482112}
```

| Identity | Value |
| --- | --- |
| Workload manifest | `798a38e6de22e30541ea225f0242af72c943209cf1734eed805a7303ac693f08` |
| Original vertex source | `daa5cc914bf99d3d648b406df66944008f094d039f29352302344a871f95e7c2`, 18,623 bytes |
| Original fragment source | `4b21816285bcd71041a2c52b8e9b2cc86db71947e6201d455a54b38863c6d4eb`, 18,226 bytes |
| Preprocessed vertex | `4115d4d7ee03a9eac7e7c965efa2c9b49ee847d45fbe112d9b370b7579dae404` |
| Preprocessed fragment | `c76f54a153762cd588ff275e794b9837dddb84aca7e2e2ca5bcaac01957ecaf5` |
| Effective vertex | `76f4811d5f58a8e60f691d7103568e17d171d9c65a8d3f3366ebee2c6d055b67` |
| Effective fragment | `34274bf0603ba4195d65ba56cefec1f7d8c64975358f25e8dae74fcbbe8be8c4` |
| Vertex SPIR-V / MSL | `9dc927ef…` / `9a531591…` |
| Fragment SPIR-V / MSL | `feb5e670…` / `4651f718…` |
| Program manifest | `eb8bba6fbd8b5cc0f4dc0f5486c2f276c3a7ad2ebfa3e23d9912475ee76b5191` |
| Toolchain | glslang 11:16.7.0; spirv-cross 2026-09-16 |

The captured ordinary interface is the nine-element `UNIFORM1[0]` array. The
effective sources also declare `UNIFORM0[23]`, which the original program does
not report active. It is preserved as an external uniform block at binding 29,
outside the admitted executable description and without any prepared buffer;
the compiler eliminates every reference and the generated entry signature does
not bind that index. If the executable consumed it, translation would refuse
the bound block and native Metal reflection would independently refuse the
unexpected explicit argument. The preprocessor expands the engine's type
aliases and conditional branches, including the
`GL_ARB_shader_texture_lod` environment; the admitted executable uses only
implicit 2D sampling without image operands. Helper functions with explicit-LOD
text that no entry point reaches are eliminated before the generated SPIR-V,
and the translator refuses any such operation that is actually executable.

The same artifact was also executed against the newly admitted D2 acquisition
(`workloads/offscreen-isolated-capture`), whose original source identities
match and whose texture content differs. It reproduced that acquisition's
reference exactly (0 / 482,112 pixels), and its reconstructed OpenGL execution
is exact as well. The import record (`import/offscreen-isolated-capture.json`,
SHA-256 `eb8b3bb9…`) is verified and pinned. The authoritative automatically
translated Metal case is `offscreen-metal-translated` on this acquisition; the
historical `offscreen` translation remains the development control.

Independent qualification at `a8cce65c`: candidate and validator are
`a8cce65cf8aaf10d269fb2ab21f2772330faa6a4` in clean, distinct checkouts. All
eight mandatory cases returned `exact` and the aggregate verdict is `pass`.
The report is
`$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json`,
SHA-256
`e1d43be0b47e6bde869dd12616376581cc545cf8fc65c152f6666e20a15e6d56`.
The qualifier verified the pinned workload, reference, seed and import-record
identities for every case and performed no writes under the protected evidence
root. `offscreen-metal-translated` and the admitted `offscreen-isolated-capture`
OpenGL case both matched the original EU4 reference exactly; every Metal case
was byte-identical across two executions and preserved the seed under omission.
The same translated artifact also reproduced the historical `offscreen`
reference exactly as the supplementary development control.

The maintained dither differential was reproduced independently on the x86-64
OpenGL host: legacy CGL context `Apple M5 Max`, `2.1 Metal - 91.7`, profile
`4096`; the spatially varying control produced 16 distinct colours,
byte-identical results with `GL_DITHER` on and off (result SHA-256
`4aeadff98646bc9f225565bacfddca436e6bfbed4e6d48f41bd6345c0cf4a3ad` in both
states) and an exact 0/16-pixel comparison.

### sprite

Historical source: `.local/m5/experiments/sprite-gl-ref-09/` in the primary checkout, bound by `analysis/m5/evidence-manifest.json` at the pinned revision.

| Member                    | SHA-256                                                            |
| ------------------------- | ------------------------------------------------------------------ |
| `gl-reference.bgra`       | `9cff01cae22e91013b715bf59cb392ee0c9b33450d1497dc1e1c16482403784c` |
| `gl-reference-pre.bgra`   | `c25baa6812776eeead3be5ef3c9a5fd265575f71fe10bb1419b464f307dee86a` |
| `gl-reference-texture.bgra`| `5f4940d7600454d4558d96f6aefeb5a7b3c676fc7ee4cbbb0b72b9cbcbb7e0e0` |
| `gl-reference-vertex.bin` | `7f6317491981f88be8807e7e6e03e3851695937903ac80b9838ad91337095e53` |
| `gl-reference-constant.bin`| `f6baea4130d695be3583b618411a93112e40d598cf00a190ac77aedf03bc4171` |
| vertex GLSL               | `ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f` |
| pixel GLSL                | `117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53` |

### translated-geometry

- Evidence tier: synthetic.
- Original source: the maintained asymmetric geometry differential (two captured
  attributes at locations 0 and 3, two varying streams declared in opposite
  order, original vertex depth −0.5).
- Normalized workload: `workloads/translated-geometry/input/workload.json`,
  constructed from the fixture's captured state with a 4 × 4 BGRA8 lower-left
  seed.
- Protected reference: `reference/expected.rgba`, RGBA8 top-left, 64 bytes. It is
  the mathematically specified result (eight changed pixels: green, black, blue
  and magenta classes) and was corroborated by an exact OpenGL execution of the
  same workload before admission.
- Identity: pinned in `validation/qualify.py`; bound by
  `import/translated-geometry.json`.
- Scope: synthetic translated Metal execution only. It establishes that the
  bounded translator, the verified artifact transport and the generalized Metal
  pipeline reproduce one independently specified synthetic image exactly; it
  establishes nothing about authentic EU4 shader equivalence.

### translated-bindings

- Evidence tier: synthetic.
- Original source: the maintained combined shader-resource differential (two
  non-contiguous sampled units 3 and 7, `float`/`vec2`/`vec3`/`vec4` ordinary
  uniforms with vertex-only, fragment-only and shared-stage declarations, a
  4 × 4 BGRA8 lower-left seed and no blending).
- Normalized workload: `workloads/translated-bindings/input/workload.json`.
- Protected reference: `reference/expected.rgba`, RGBA8 top-left, 64 bytes
  (SHA-256 `00f7532d2d084494ae2d18c6fe71d2cf98b00281b0cd8f79a0346af60297fce8`).
  It is the mathematically specified result and was corroborated by an exact
  reconstructed OpenGL execution of the same workload before admission
  (manifest SHA-256 `c44f1cb49a9c07ddcddfdeadcb978cf230b45bd427d44bcc3334513b32e711de`).
- Identity: pinned in `validation/qualify.py`; bound by
  `import/translated-bindings.json`.
- Scope: synthetic translated Metal execution only. The mandatory case
  executes the original workload with its original uniform values and two
  distinct textures; it establishes the four uniform widths and their
  stage-specific declarations, the deterministic derived layout (16-byte slots
  at offsets 0/16/32/48, stage masks 2/3/1/2), multiple non-contiguous sampled
  units and alpha preservation. It establishes nothing about authentic EU4
  shader equivalence.

| Property | Verification mechanism |
| --- | --- |
| Four uniform widths and stage-specific declarations | Mandatory synthetic qualification |
| Deterministic derived uniform layout | Artifact inspection, reflection and mandatory synthetic qualification |
| Multiple non-contiguous sampled units | Mandatory synthetic qualification |
| Alpha preservation | Mandatory synthetic qualification |
| Uniform-value independence from the executable | Development differential |
| Shared texture identity | Development differential |
| Different per-unit sampler states | Development differential |
| Exactly one GPU texture allocation per shared identity | Implementation inspection; not established by pixel comparison |
| Authentic EU4 shader equivalence | Not established |

### constant-buffer

Historical source: `analysis/reconstruction/_GfxSetConstantBuffer/` at the pinned revision.

| Member           | SHA-256                                                            |
| ---------------- | ------------------------------------------------------------------ |
| `scenarios.json` | `c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88` |
| `reference.json` | `34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e` |

## Normalized workloads

| Workload | Input | Protected reference |
| --- | --- | --- |
| `synthetic-gl` | restricted package blobs, re-serialized; the captured depth (`1.0`) and stencil (`0`) clear history is carried explicitly | `expected.bgra`, BGRA8, lower-left, 16 px |
| `offscreen` | restricted package blobs, re-serialized; initial colour is the original pre-draw observation | `post.bgra` (original post-draw observation, RGBA8, lower-left) and `pre.bgra` |
| `sprite` | captured vertex stream, 112-byte constant block, captured BGRA texture, shader sources; the captured cull state is enabled with its mode unrecorded, so the workload records `effect_unobserved` | `post.bgra` and `pre.bgra`, both BGRA8, lower-left |
| `translated-bindings` | synthetic 4 × 4 workload with two 2 × 2 RGBA8 textures on units 3 and 7 and four ordinary float uniforms | `expected.rgba`, RGBA8, top-left, 16 px |
| `translated-geometry` | synthetic 4 × 4 workload with attributes at locations 0 and 3 | `expected.rgba`, RGBA8, top-left, 16 px |
| `constant-buffer` | frozen scenario corpus | frozen reference corpus |

Verification performed during migration:

- both restricted packages re-verified with the historical `verify_package`;
- the authentic case manifest and seal verified against their recorded digests;
- every blob identity re-derived from the migrated bytes;
- the Sprite reference descriptor and payload hashes matched the historical
  evidence manifest.

Attachments are only representable together with the pre-draw contents that
were observed: a workload specifying depth or stencil attaches the captured
clear values, and no backend invents them. The Sprite workload records that
culling was enabled while its mode was never captured. For this pinned isolated Sprite workload, rendering with culling disabled reproduces the captured reference exactly. The original cull mode remains unknown. Equivalence is not established for changed geometry or state. The Metal
backend refuses an enabled cull state that does not carry that record.

The mandatory case identities (workload digests, reference digests, expected
pixel counts and environment) are defined in `validation/qualify.py`, which is
the authoritative location for what qualification requires. This document only
records provenance.

## Retained original collections

Original evidence was restored once from the historical checkout at the pinned
revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`, verified, staged,
re-verified from the staged bytes and published under `original/`. Each
collection carries one `verification.json` that binds the authoritative manifest
identity and the complete verified file inventory; this document pins the
SHA-256 of that record.

Migration executed only two kinds of verification: byte-identity checks of every
declared file against its manifest or identity record, and structural or
semantic manifest checks. It did **not** re-execute any historical comparison,
and it performed **no** new maintained-implementation qualification. Recorded
historical comparison outcomes below are cited from retained report artifacts or
Git-pinned records; they are not new results.

Consumption requires a populated external evidence root. The repository pins
identities and procedures, never payloads.

### Repository-pinned identities

| Collection | Retained relative location | Authoritative identity | `verification.json` SHA-256 |
| --- | --- | --- | --- |
| simple-draw | `rendering/simple-draw/` | `analysis/m4/evidence-manifest.json` `2036dcffa5ca70b6c6bb6da77009bb7c7abbefcc609e8892312cda8786de2d2c` | `b08e093471bb7e884b9d234e28d479a7d84521743c74d61f5bea7e5c7760ac60` |
| sprite | `rendering/sprite/` | `analysis/m5/evidence-manifest.json` `dd06ffbd28c2d5a6ff498f476fd60713a902945633773f2ad89ac790ce6ade57` | `3add609f78fee37638790f0aadb4115148e90e0092844029201a9fd113138f3c` |
| menu-frame | `rendering/menu-frame/` | `analysis/m6/menu-frame-evidence.json` `73c32a9d3d63c558cab149bdff9ec87fdaade1ca910e1bc029a903e07a1949dc` | `55a3eae4c4dd43e81d3f4e314787fa1e1515233ec261033a46b559d0c3a8c64c` |
| offscreen | `rendering/offscreen/` | case `trusted-evidence.json` `2c8af5db28b51900628e7030c965041f8b152d8c3e64c788dd597823a45a8c99`; locator `1c088aef7b82b359dba2fcb885b9f99f802472d861d9d550400c52bfe7041f6a` | `8e7eb9b9f974288368d2957def7369263f575c2620cdd40889684f0766329164` |
| first-divergence | `rendering/first-divergence/` | Git `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`: `plans/repository-refactor/r1b-verification.json` (R0 root `b3e3d7b5d1e4cefe814f460c99a19c32011242d100a8b0c5bdd97aa9e485756c`) | `8ccafbf4274a19788f9a05f0f66cb28c25eb75251063fc739a827046789c8845` |
| _GfxSetConstantBuffer | `functions/_GfxSetConstantBuffer/` | Git `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`: `analysis/reconstruction/_GfxSetConstantBuffer/` (14 package files), `differential/scenarios.json` `c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88`, `differential/reference.json` `34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e` | `3aa835747988c80a1d19206a9e5db15953ffa27a54bb3893a90eb2c477928946` |
| _GfxForceWireframe | `functions/_GfxForceWireframe/` | Git `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`: `analysis/reconstruction/_GfxForceWireframe/` (no pinned digest) | `5921bb2f2145ad7285049b0273b15d4cbf3fc6644c2bddef12955f6b11fcd448` |

### Executed verification

| Collection | Byte identity | Manifest structure/semantics | Historical comparison re-executed | New maintained qualification |
| --- | --- | --- | --- | --- |
| simple-draw | yes | yes | no | no |
| sprite | yes | yes | no | no |
| menu-frame | yes | yes | no | no |
| offscreen | yes | yes | no | no |
| first-divergence | yes | yes | no | no |
| _GfxSetConstantBuffer | yes | yes | no | no |
| _GfxForceWireframe | yes | presence only | no | no |

Recorded historical outcomes, verified only as the identities of the retained
report artifacts that carry them:

- **M4 comparison and presentation gates.** The retained M4 manifest records the
  comparison as `pass`, zero of 1,930,176 pixels differing and maximum channel
  error 0; the retained `records/r1b-verification.json` records the checkpoint,
  drawable, M4-extent, visible and drawable-scene presentation gates as all
  true. Both files are byte-identified; neither gate was re-executed.
- **M7 prefix evaluation.** The retained `R1b/m7-independent-recheck.json`
  (`b055927e…`) records verdict `FIRST_DIVERGENCE`, verified prefix `[0, 0]`,
  first divergence at event 1 on RGB8 `tex:433`, 23 RGB pixels differing and
  maximum channel error 1. Its digest and its binding to the R0 root were
  verified; its recorded fields were read, not recomputed, and the prefix
  checker was not re-executed.

### simple-draw

- Evidence tier: original-eu4, with a separately identified historical candidate.
- Original source: `.local/m4/experiments/{gl-reference-07,gl-reference-05,metal-present-20,compare-final4}/` in the historical checkout.
- Authoritative manifest: `analysis/m4/evidence-manifest.json`, `2036dcff…`; retained with the collection.
- Retained location: `original/rendering/simple-draw/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of all 32 declared artifact entries (30 distinct artifact paths; two entries recur in the candidate and presentation sections) and the comparison policy (size and SHA-256); manifest structure (descriptor target 1728 × 1117, caller RVA `0xedfcd1`, pre-draw `137637b6…`, post-draw `69d41a88…`, policy digest). The M4 comparison and presentation outcomes are recorded in the retained manifest and R1b record, both byte-identified; neither gate was re-executed.
- Scientific scope: original OpenGL Simple draw observation with descriptor, pre- and post-draw BGRA, vertex input, operation records, shader-input digest, the recorded Metal candidate and window-presentation evidence.
- Known limitations: the recorded candidate is candidate output, not an original observation; window visibility is separate from attachment equality.
- Normalized workload: not yet implemented.

### sprite

- Evidence tier: original-eu4, with a separately identified historical candidate.
- Original source: `.local/m5/experiments/{sprite-gl-ref-09,metal-replay-06}/` in the historical checkout.
- Authoritative manifest: `analysis/m5/evidence-manifest.json`, `dd06ffbd…`; retained with the collection.
- Retained location: `original/rendering/sprite/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of all 12 declared artifacts, the comparison policy, and the GL vertex sidecar `gl-reference-vertex.json` (`fd863f12…`) with its live dump `gl-reference-vertex-live.bin`; manifest structure (draw, target, shader, texture, sampler and pack fields). The sidecar is not one of the manifest's 12 artifacts and was retained separately from the verified producer run; it declares `gl-reference-vertex.bin` `7f631749…`, the retained vertex payload.
- Scientific scope: isolated original Sprite draw with captured vertex stream and its GL vertex sidecar, 112-byte constant block, BGRA texture, both shader sources, pre-draw image, recorded Metal replay and comparison.
- Known limitations: the live prefix cannot reproduce the loading-screen background producer, so recorded live composed pixel equivalence is false; the seeded replay is the pixel qualification, and the original cull mode was never captured.
- Normalized workload: existing (`sprite`).

### menu-frame

- Evidence tier: original-eu4, captured state.
- Original source: `.local/m6/frames/menu-occ300/{frame,replay-final}/` and the independent orientation PNG retained in `.local/r1b-evidence/m6/`.
- Authoritative manifest: `analysis/m6/menu-frame-evidence.json`, `73c32a9d…`; retained with the collection.
- Retained location: `original/rendering/menu-frame/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of the reference, the event stream, all 1,125 content-addressed blobs (each matched by its filename digest) and the retained historical replay output; manifest structure (326 events, 1,125 blobs, 1728 × 1117 BGRA8 lower-left, 7,720,704-byte reference, replay linkage).
- Scientific scope: the canonical original-EU4 captured-state menu frame, present 24360, with 326 recorded events, 1,125 verified content-addressed blobs, a digest-bound event stream (`47bda04c18194365d9cce66f3ffbe0901f40d0e1e2c81839e387cee016618b30`) and original reference (`ff2f4e2b9d2cfeef8509dc6777213c859a7ef6af7bc6ad37c4ca564ce57deb15`), plus the retained historical captured-state replay output. The independent orientation PNG is `2470062b…`.
- Known limitations: no applicable seal is part of the retained frame, so this is not described as a formally sealed case; the digest-bound stream and reference are the retained identities. Captured-state replay equivalence does not independently re-render the upstream terrain pass. `menu-15` is observer-corrupted and is not an authoritative pixel reference; `menu-audit` is diagnostic only.
- Normalized workload: not yet implemented; multi-operation replay is unsupported.

### offscreen

- Evidence tier: original-eu4.
- Original source: `.local/r3-original-evidence/` in the historical checkout.
- Authoritative manifest: `cases/…/case/trusted-evidence.json`, `2c8af5db…`, identified by locator `74c3f427…` (`1c088aef…`); both retained with the collection.
- Retained location: `original/rendering/offscreen/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of all 1,166 files and 436,167,067 bytes against the locator and the trusted-evidence file list; structural checks of the root digest (`4dc7ef44…`), the frame seal (`31f9fe67…`) and the direct pre- and post-draw images.
- Scientific scope: authentic original OpenGL selected draw, caller RVA `0xed7ba9`, `glDrawArrays(5, 0, 4)`, texture 447 level 0, RGBA8 864 × 558, with the sealed event stream and blobs.
- Known limitations: one selected draw; workload applicability is evaluated separately from evidence authenticity. The retained qualification record (`qualification/final.json`) is byte-identified; no candidate comparison was re-executed.
- Normalized workload: existing (`offscreen`, draw level).

### first-divergence

- Evidence tier: original-eu4 plus independent bound candidate replay.
- Original source: `.local/r0/…/restored-reference/` and `.local/r1b-evidence/m7/47590918-bound-replay/` in the historical checkout.
- Authoritative identity: Git `23e8b99c…`: `plans/repository-refactor/r1b-verification.json`, R0 root `b3e3d7b5…` (1,192 files).
- Retained location: `original/rendering/first-divergence/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of all 1,192 R0 files and their root digest; replay frame bound to the R0 reference `b38d3804…`; report identities for the shader receipt (`3e6f2a38…`), replay record (`ddb3d4aa…`), independent report (`b055927e…`) and historical report (`10572ef1…`); structural checks of the recorded event-1 result. The prefix evaluation was not re-executed.
- Scientific scope: trusted R0 replay prefix of seal `47590918…` establishing the first-divergence result at event 1 on RGB8 `tex:433`, with the bound Metal prefix checkpoints.
- Known limitations: the historical 20-pixel candidate result and the verified 23-pixel result are distinct and are not conflated; depth is diagnostic; the numerical discrepancy is open.
- Normalized workload: not yet implemented.

### _GfxSetConstantBuffer

- Evidence tiers, kept distinct:
  - **Static**: contract, caller census and instruction window (`contract.md`, `caller-census.md`, `instructions.json`) from Git `23e8b99c…`.
  - **Emulated-original**: the 414-row frozen corpus and its reference (`differential/scenarios.json` `c67f45ab…`, `differential/reference.json` `34b27397…`), which the maintained `constant-buffer` case uses.
  - **Historical pilot observations**: `pilot/observations-2026-10-18.json`, produced by the original instructions executing in Ghidra's p-code emulator; this is emulated-original evidence, not original-session execution.
  - **Git-recoverable recorded-original certificate**: `results/20261025T155406Z-gfx-live-cert/` at `23e8b99c…`; not part of the retained collection.
  - **Unavailable**: the 64 raw original-session transcripts from operator archive `pr-d-gfx-live-20261025T155406Z`.
- Original source: `analysis/reconstruction/_GfxSetConstantBuffer/` at `23e8b99c…`.
- Retained location: `original/functions/_GfxSetConstantBuffer/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity of the 14 retained package files, which match the pinned revision byte for byte; the corpus and reference identities above. No differential or native execution was re-run.
- Scientific scope: the recovered contract, caller census inputs, instruction window, frozen corpus, pilot observations and C++ reconstruction sources.
- Known limitations: the 414-row differential is emulated-original and cannot replace the 64 recorded-original transcripts, which remain unavailable; original-session replay is blocked.
- Normalized workload: existing (`constant-buffer` scenario format).

### _GfxForceWireframe

- Evidence tier: static only.
- Original source: `analysis/reconstruction/_GfxForceWireframe/` at `23e8b99c…`.
- Authoritative identity: immutable Git revision and path; no pinned digest exists.
- Retained location: `original/functions/_GfxForceWireframe/`.
- Verification revision: `23e8b99c…`.
- Executed: byte identity and presence of the three package files (`contract.md`, `instructions.json`, `package.md`). No manifest digest, comparison or execution was verified.
- Scientific scope: the pinned static contract, instruction listing and implementation handoff; entry RVA `0x15ed175`, single store of `SIL` to `[RDI + 0x194]`, `RAX` preserved.
- Known limitations: static-only. No execution evidence is retained or established by the static package; caller liveness remains incomplete.
- Normalized workload: not implemented.

### Not retained

Collections identified but not restored. Their original recovery records remain
the authority; the historical procedure is in
[docs/evidence-retention.md](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#protected-collections-and-recovery-status)
at the pinned revision. Do not repeat live capture for any of them.

| Collection | Disposition | Pinned record |
| --- | --- | --- |
| M1 coexistence, M2 strategy and profiler, Phase C | Private held-out/profiler inputs remain at their producer roots. Phase C is the tracked capsule `results/20261003T210202Z-intrusive-diagnostic`: at `10afc9ab…` its verifier returned `passed` with all 14 declared files and 269 semantic power samples; the retired implementation is recovered from that revision. | [M1/M2 dispositions](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-evidence.md#protected-evidence) · [Phase C capsule](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/results/20261003T210202Z-intrusive-diagnostic/raw_evidence.json) |
| M3 Simple draw, `0xedfcd1` | Producer hold on `.local/gfx-experiments/simple-{02/draw-03,03/clear-02,04/after-draw-01}`. Final BGRA, JSON and PNG matched their three recorded digests in scratch. CPU sample and GPU-completion scope retained. | [M3 live evidence](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/reconstruction/simple-loading-draw/live-evidence.md) |
| M5 live Sprite evidence | **Producer hold** on `.local/m5/experiments/metal-live-final-02/` for the original private live artifacts. The live-engine report is Git-recoverable at `analysis/m5/live-evidence.json`; the producer-held artifacts themselves are not retained. Isolated equivalence is the qualified scope; live composed pixel qualification was false. | [M5 live evidence](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m5/live-evidence.json) · [retention record](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#protected-collections-and-recovery-status) |
| M6 settled live starts | Producer hold on `.local/m6/live-start{3,4,5}`. Three digest-bound settled starts were accepted historically; the retained collection covers the captured frame, not these live starts. | [M6 live receipt](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m6/live-acceptance.json) |
| M7 present 615, `2564021f-…` | Unavailable: no retained copy or authorized archive in the M7 producer, campaign or R0 roots. Recover by the published manifest, stream and reference digests; hold from replay, retirement and any new qualification claim. | [M7 readiness](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/m7-readiness.md) |
| M7 presents 616 and 904 | Producer hold on `.local/m7/goal-round1/{capture,capture-c}` and the 904 A/B inputs. Both frames were verified from producer scratch; checkpoint scopes stay separate. The derived compressed-texture analysis in `analysis/harness-remediation/evidence/` is untracked derived output, not original evidence. | [616/904 audit](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/harness-remediation/audit-20261120.md) · [904 A/B](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/harness-remediation/compressed-904.md) |
| M7 GL control `90825686…` | Producer hold on `.local/m7/pr4/{capture-20261121c,control-out-b,diag-*}` and bound authority files. Scratch seal verification passed and the control BGRA matched its signed receipt digest. The 347-pixel comparison is diagnostic; new qualification is refused because drawable equivalence and lossless D32 are unproven. | [GL control record](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/gl-control-qualification-90825686.md) |
| M7 Strategy B `47590918…` | Independently retained at `R0/private-evidence`; case-manifest `560f4122…`, 1,317 verified files, `graph_status=invalid`. Diagnostic only; it does not establish drawable or frame equivalence. | [R0 publication and restore](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r0-audit.md#reproduced-scope) |
| M7 historical interventions and sparse seals | Producer hold on the historical candidate, receipts and matched-null records, and on sparse seals `482a6500…` and `1efc8880…`. The 20-pixel candidate remains the original matched-null input; the v2 recipe lacks native compile-mode attestation. 24-bit control refusal and zero UV2 pixels leave fragment correspondence unresolved. | [Event-1 investigation](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m7/event1-investigation.md) |
| Function oracle `gfx-live-20261025T155406Z` | Operator archive `pr-d-gfx-live-20261025T155406Z` is unavailable; canonical and configured roots yielded zero original members. The Git publication manifest matches the E1 certificate. The 64 `captures/*.capture` files plus metadata remain unrecovered; original-session replay stays blocked. | [Publication record](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/results/20261025T155406Z-gfx-live-publication/publication-summary.md) |
| Original R2b authority package | Producer hold on the recorded component paths; a byte-verified 25-file, 157,628-byte copy is at `.local/r2b-authority/07453ebc`. The archived package and executable independently reproduced the synthetic output; full signed-receipt verification still uses the original component paths. | [R2b authority](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#r2b-opengl-authority) |
| R4 static ABI audits | Producer root `$HOME/.local/share/eu4-r4-demo.HVwi17` on the R4 demonstration Mac retains `96c9b4c9-support.sha256`, the compressed session, `candidate/.local/abi-audit/` and window state; all seven files matched the manifest. Git objects are retained at `research/r4-faithful-opengl`; keep the audit artifacts producer-held pending a separate archive restore. | [R4 static ABI audits](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#r4-static-abi-audits) |
| November 14 raw original/Metal pair | The raw pair supports the approved diagnostic scope; the original complete manifest is missing. Recover and verify the original bytes against the committed digest before claiming complete-manifest coverage. | [Approved disposition](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/plans/repository-refactor/r3-consolidation.md#november-14-approved-retention-disposition) |
| L3.2b effective-state packets | Producer hold on the effective-state capture root and the v2 coordinator root. Four v1 packet files and the review pin verified; the original 26-member manifest verifies at both `8f154e4a` and `b633b9ad`, and both pinned campaign manifests verified separately. No final v2 review is carried by the retained scratch copy. | [Retention record](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#protected-collections-and-recovery-status) |
| Historical presentation and performance observations | M4 window-presentation outcomes are recorded in the retained simple-draw collection; other profiling observations fall under the M1/M2 and Phase C row above. | [M4 manifest](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/analysis/m4/evidence-manifest.json) |

An unavailable collection does not authorize fabricating evidence or producing
a replacement through a live capture; the dependent scientific scope is
blocked instead.

## Shader translation artifacts

`tools/shader_translate.py` writes a fresh derived artifact directory. A
`program.json` index names one `program-N/program.json` per used program,
including a one-program index for a one-draw workload. Each per-program
artifact holds the validated original sources (`original.vert`,
`original.frag`), the effective GLSL, SPIR-V and MSL for each stage, and its own
executable description and translation report. The report retains, per
stage, the original source SHA-256, the effective compiler-input SHA-256, the
generated GLSL, SPIR-V and MSL SHA-256, the Metal entry point, one named
attribute record per location (width included), the program-wide varying
assignment, the collision-free fragment-output name, zero or one captured
sampler name/unit binding (unit as the Metal index, 0–15), and the resolved compiler
paths, versions, digests and argument vectors, including the original-source
validation invocations. It does not copy or amend the workload.

The adapter admits an index and each constituent artifact only after verifying
the index and format versions, original stage identities against the validated
workload, generated MSL digests against
the bytes read, and its named attribute linkage. These checks establish
consistency between the artifact and its declared inputs; they do not establish
that the translated program is semantically equivalent.

These artifacts are candidate-produced observations, not protected evidence.
They establish what was compiled and with which tools; they are not a
qualification result. The original source bytes are never rewritten: the
effective compiler input is a separate artifact with its own identity. No
translation output is retained under the protected evidence subtrees.

## Import records

Every converted workload carries one `import/<workload>.json` record: source revision, evidence tier, source manifest hash, source members, derived members, transformations and verification state. Records are produced outside the candidate; a candidate writing `"verified": true` establishes nothing.

The one-time migration used the pinned historical checkout in a separate
environment and is not maintained here. No maintained runtime or qualification
path imports the historical repository.

## Recovery

Consumption without recovery requires access to the populated external evidence
root; the repository stores no payloads and maintains no recovery CLI, registry
or migration subsystem. To verify a retained collection against its
repository-pinned identity:

1. Hash the collection's `verification.json` and compare it with the value in
   [Repository-pinned identities](#repository-pinned-identities).
2. Load the record and check `authoritative_manifest` against
   `authoritative_manifest_sha256`, or the pinned `authoritative_identity`.
3. Check every `verified_inventory.files` entry for byte size and SHA-256. Each
   record also carries `verified_inventory.root_sha256` and the `root_scheme`
   that defined it (the historical trusted-evidence scheme over sorted
   `path\0bytes\0sha256\n` lines); the aggregate is authoritative where the
   record also cites a historical root identity (for example the R0 root
   `b3e3d7b5…`), and otherwise the per-file checks are the operative
   verification. A mismatch or missing member fails closed.

If the retained copy is missing or fails, follow the historical procedure at the
pinned revision — discovery, inventory, restore trial and restore verification
in [docs/evidence-retention.md](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md)
— using that document's collection row and preserving all producer holds. A
partial restore is reported as incomplete, never adopted. Historical verifier
tools run only in that external environment and are never imported by the
runtime or by qualification.
