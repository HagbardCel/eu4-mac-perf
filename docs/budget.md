# Source budget

## Definition

Count every tracked authored source path once, including blank lines and comments:

`.c .cpp .h .hpp .m .mm .metal .vert .frag .glsl .msl .java .py .js .sh .S .def .cmake`, plus `CMakeLists.txt`.

Authored shader sources are executable rendering input and are counted wherever
they live, including fixtures additionally to their test host.

Authored operational configuration is counted too: maintained `.yml`/`.yaml`
profile or execution overlays, and `package.json` manifests that decide which
maintained plugin code loads. This is a narrow correction for the native DSH
integration, not a general instruction to count every configuration or data
format.

Excluded: documentation (`*.md`, `docs/`), immutable evidence, generated outputs, and declarative test data.

Executable logic must not be moved into JSON, Markdown, generated code or external scripts to avoid counting it.

## Targets

| Scope                    | Budget  |
| ------------------------ | ------- |
| Pilot implementation     | ~6,500  |
| Review above             | 7,000   |
| Current-capability target| 29,500  |

## Growth policy

- Any new maintained enabling subsystem requires prior design review.
- More than 200 net enabling LOC in one change requires prior justification and approval.
- More than 500 net total LOC in one change requires prior complexity review.
- Net test growth requires the unique behavioural coverage to be named.
- Exceeding 7,000 pilot LOC stops scope expansion until the operator approves.
- Repeated sub-threshold changes are evaluated cumulatively.

The budget is a design constraint, not a quota. Never compress formatting, drop useful comments, weaken validation or displace maintained code into uncounted artifacts to meet it.

## Measurement

`git ls-files` over the extension set above, counting physical lines. No census framework is maintained.

## Allocation and measured size (canonical workload contract)

The original pilot allocation is 6,450; B.1 was planned at a 6,600 preferred and
6,750 upper size. Two baselines are reported because the target branch advanced
during the phase:

| Metric | LOC |
| --- | --- |
| Historical redevelopment baseline | 6 065 |
| Actual PR target-branch baseline | 6 224 |
| Final B.1 implementation | 7 248 |
| Net PR growth against the target branch | **+1 024** |
| Net PR test growth | +271 |
| Net PR non-test growth | +753 |
| Deviation above the 6,750 upper budget | **+498** |
| Deviation above the 7,000 review threshold | +248 |

The PR growth is distributed as follows (target → B.1):

| Responsibility | Target | B.1 | Net |
| --- | --- | --- | --- |
| Workload and adapters | 1 510 | 2 144 | +634 |
| OpenGL backend | 649 | 756 | +107 |
| Metal backend | 769 | 730 | **−39** |
| Independent qualification and function host | 1 698 | 1 747 | +49 |
| Trusted GL observation | 326 | 327 | +1 |
| Tests | 849 | 1 120 | +271 |
| Other (engine, tools, build) | 423 | 424 | +1 |
| **Total** | **6 224** | **7 248** | **+1 024** |

The Metal backend is smaller than the target branch despite the generalized
interface. The net enabling growth is the workload contract, qualification
comparison and the deliberately retained negative controls; no new subsystem,
native host, execution pipeline, schema layer, dependency or resource registry
was introduced.

The final corrections were approximately neutral: strict texture decoding,
target-format authority, canonical resource labels, ARC-managed Metal resources,
native GL limits/deletion and corrected tests. The 498-line deviation and a
phase ceiling of 7,250 LOC were approved by the operator on 2026-12-01 for
PR #317; this does not change the 29,500 overall target or the growth policy.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/direct_workload.mm` | 360 | direct native construction, structural status-and-reason controls, non-owning release, unchanged rendering |
| `tests/test_qualification.py` | 250 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, canonical resource-label comparison, output policy |
| `tests/test_rendering.py` | 166 | merged fixture execution and resource identity, sRGB state separation, sampled-texture sensitivity, Metal refusals, comparator contract |
| `tests/test_workload.py` | 160 | serialized refusal table |
| `tests/test_function.py` | 99 | function observation sensitivity, identity refusal, execution-error classification |
| `tests/support.py` | 72 | scratch directories, fixture copies, host resolution, shared refusal execution |
| Fixture shaders | 13 | mini-GL vertex/fragment sources |

Test source totals 1,120, approximately 42% above the 785-line pre-B.1 baseline
and above the ~875 preferred size. The growth is the native structural controls,
serialized admission distinctions and qualification comparison controls, not a
second host or duplicate acceptance pipeline.

### Overlapping implementations removed or avoided

- One buffer table replaces per-attribute byte views; OpenGL no longer allocates
  one buffer per attribute.
- One index-range, base-vertex and attribute-extent implementation in
  `renderer/draw_semantics.h` instead of separate capture, GL, Metal and replay
  versions.
- One shader-identity calculation, used by both the loader and the direct-native
  control.
- One uniform extent calculation shared by vector and matrix representations.
- One texture-payload calculation per represented format, used by the typed
  validator instead of backend-specific size rules.
- Backend capability refusals exist once per backend, at admission, instead of
  in the common validator and again in preparation.
- The loader keeps one ownership container and one release authority; it now
  releases every new descriptor array on failure rather than duplicating cleanup.

### Prior consolidation record

The preceding change reduced the pilot from its pre-consolidation state to
6,065 lines by sharing adapter result writing, using one diagnostic formatter per
module, introducing one loader ownership container and one authoritative draw
validation, sharing evidence-root resolution and output admission, and removing
a second full qualification execution from the unittest suite. Those facts
remain accurate for the baseline measured above.

## Reconciliation

Source figures in this document are measured over the extension set at the
commit that introduced them; documentation-only commits do not change them.
Earlier figures in this repository were measured with an extension set that
omitted authored shader sources and before the final correction, so they are not
directly comparable.

## Metal program preparation and bounded shader translation

Measured on top of the approved B.1 revision `2a1b5b7d` (7 248 maintained
lines), against the final qualified source revision. Under the final accounting
instruction, qualification-specific tests and the output-admission
infrastructure are part of the trusted-validation work package.

| Responsibility | LOC growth |
| --- | ---: |
| C.1 implementation (scientific, enabling and rendering tests) | +1 929 |
| Trusted-validation work package (`validation/qualify.py`, `validation/worker.py`, `tools/evidence.py`, `tests/test_qualification.py`) | +321 |
| **Combined maintained growth** | **+2 250** |

Measured maintained source is 9 498 lines (from 7 248): exactly +2 250, the
target ceiling for this closure. The C.1 implementation alone is 1 929 lines;
the qualification package's 321 lines include the shared output-admission
primitive and the qualification-boundary regression controls now attributed to
it.

The operator approved this phase-specific allocation on 2026-12-03: combined
maintained-source increase +2,250 LOC against `2a1b5b7d` (9,498 maintained
LOC), split +1,929 C.1 implementation and +321 trusted-validation package. The
overall 29,500-line repository objective is unchanged.

The five-case run at the corrected revision is recorded in [status.md](status.md).
Its report supersedes earlier reports without overwriting them.

## Static research addition

Measured against the rebased C.1 integration revision `e4fbaa9c` (9 498
maintained LOC; the canonical C.1 budget section above records the approved
9 498-line revision).

| Responsibility | Preferred | Practical target | Actual |
| --- | --- | --- | --- |
| Python query interface (`tools/research.py`) | 210 | 305–325 | 341 |
| Ghidra script (`tools/ghidra/QueryProgram.java`) | 330 | 435–455 | 469 |
| Behavioural tests (`tests/test_research.py`) | 170 | 200–220 | 280 |
| Shared process supervision (`tools/process.py`) | 40 | 41 | 41 |
| Net shared changes (`tools/evidence.py`, `validation/worker.py`) | 0 | −13 | −13 |
| **Net addition** | **750** | **~1 000** | **1 118** |
| **Repository after this change** | **~10 248** | **~10 498** | **10 616** |

The operator approved the phase-specific D.1 allocation on 2026-12-03:

| D.1 approval | Value |
| --- | --- |
| Integration baseline | `e4fbaa9c8fabc444f40b99e2df4d3337fda9d91c` |
| Baseline maintained LOC | 9 498 |
| Production and enabling growth | +838 |
| Test growth | +280 |
| Approved D.1 net growth | +1 118 |
| Resulting approved repository | 10 616 |
| Overall architectural objective | 29 500 (unchanged) |

The exception applies exclusively to D.1 and does not authorize further growth.

This pass replaced the duplicated success/negative resolution admission with
one collection-count-derived path, consolidated Python invocation handling,
introduced Java `pageResult()`, removed the duplicate ambiguity diagnostic and
removed ineffective test controls. The remaining difference is concentrated in
the independent regression suite: the required identity, request-bound,
resolution, pagination, execution-failure and retention controls are all
retained. No correctness check or required negative control was removed.

## Metal admission consolidation

Starting commit: `dcefeb6c` (current `redevelopment`).

Measured over the documented extension set, including `.java` and authored
fixture shaders: 10 616 maintained lines at the starting commit.

| Responsibility | Net |
| --- | ---: |
| Metal backend (`renderer/metal/backend.mm`) | −39 |
| Shared input admission (`renderer/workload_io.h`) | −4 |
| Tests (`test_rendering`, `test_shader_translation`) | +5 |
| **Total** | **−38** |

Resulting maintained source is 10 578 lines. The C.1 implementation growth
against `2a1b5b7d` becomes 1 891 lines (from 1 929); no new allocation is
requested. The overall 29,500-line objective is unchanged. The small test
increase is the translated missing-render-state control and the six-command
provenance assertions; the duplicated Python resource-identity control was
removed.

## Native observation foundation (current measurement)

Physical census includes `.java` and authored shaders. Candidate-minus-base
equals the maintained-source Git diff and the responsibility-level allocation.

| Metric | LOC |
| --- | --- |
| Exact redevelopment baseline (`bf71a7d8`) | 10 577 |
| Final implementation | 14 004 |
| Net change | **+3 427** |
| Net enabling growth | +2 654 |
| Net test growth | +773 |

| Responsibility | Net |
| --- | --- |
| Shared observation, serialisation and qualification consumer | +1 304 |
| Original-process interception | +617 |
| Capture preparation and verification | +533 |
| Renderer reuse, qualification adaptation and build | +200 |
| Tests | +773 |
| **Total** | **+3 427** |

The final formatting correction restored readable multiline mutation
declarations and a named Boolean sample-count mutation. The result is 17 lines
above the ~3,410 recommended allocation, within the stated tolerance for
readable formatting; explicit operator approval of the final measured growth is
still required.

### Test source by file

| File | Baseline | Current |
| --- | --- | --- |
| `tests/direct_workload.mm` | 360 | 634 |
| `tests/test_capture.py` | 0 | 392 |
| `tests/test_qualification.py` | 314 | 390 |
| Other tests | 1 382 | 1 413 |
| **Total** | **2 056** | **2 829** |

## Native agent integration addition (G.1)

Measured against the current `redevelopment` base `c464bdc2` (14,004 maintained
LOC by the documented extension set). The original G.1 proposal was 935
preferred / 950 / 1,100 maximum; the second review allowed a narrowly justified
exception in the 1,150–1,200 range after the concrete consolidation.

| Responsibility | Proposed | Actual |
| --- | --- | --- |
| DSH plugin entry and package configuration | 30 | 30 |
| Native scientific tools and invocation | 165 | 184 |
| Session lifecycle, identity and checkpointing | 210 | 294 |
| Trusted launcher | 140 | 287 |
| Provisioning and profile | 65 | 83 |
| Shared process generalization, net | 30 | 40 |
| Replay bounded execution, net | 0 | 8 |
| Qualification summary CLI | 25 | 28 |
| **Enabling infrastructure** | **665** | **954** |
| Node integration tests | 180 | 279 |
| Python process tests (transferred from D.1) | 75 | 89 |
| Qualification summary coverage | 15 | 22 |
| Tests removed from `tests/test_research.py` | 0 | −34 |
| **Tests, net** | **270** | **356** |
| **Net addition** | **935** | **1,310** |
| **Repository after this change** | — | **15,314** |

The final pass consolidated configuration into one launcher-bound object,
bound qualification temporary storage under the trusted home, canonicalized
PATH and replay overrides, applied controlled Git options in the shared helper,
acquired locks before final admission, shared candidate identity checks, removed
the duplicated service check and JavaScript report overlay, and restored the
sandbox/background/job/failed-settlement controls. It did not reach the
1,073–1,187 planning range: the measured 1,310 is 123 above that upper estimate
and 210 above the 1,100 preferred maximum.

The residual is concentrated in the required trust boundary and independent
coverage:

- launcher identity, overlap, temporary-storage, PATH, host, lock, profile and
  binding admission (287 lines against the original 140 estimate);
- the single settled-checkpoint identity, staged file-type, bounded Git,
  unexpected-HEAD and one-settlement lifecycle (294 against 210);
- routing, environment, result, checkpoint, job, failed-settlement,
  cancellation and qualification-CLI controls (356 net against 270).

Accounting corrections from the previous revision: executable DSH configuration
is 62 lines (53-line profile overlay and 9-line plugin manifest), not 81; the
launcher is 147 lines above its original 140-line allocation, not 50 or 105; and
net tests are 86 above the original 270-line allocation, not 71 or 101.

No correctness check, negative control or independent regression was removed to
reach the range, and no formatting was compressed. The operator must decide
whether to accept the 1,310-line addition or name which required validation or
independent control may be dropped.

### Accounting correction

The prior definition predates executable DSH configuration. Counting it adds 81
lines (65-line profile overlay and 16-line plugin manifest) that earlier figures
did not include. The overall 29,500 target is unchanged.
