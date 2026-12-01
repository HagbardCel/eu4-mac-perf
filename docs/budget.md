# Source budget

## Definition

Count every tracked authored source path once, including blank lines and comments:

`.c .cpp .h .hpp .m .mm .metal .vert .frag .glsl .msl .py .js .sh .S .def .cmake`, plus `CMakeLists.txt`.

Authored shader sources are executable rendering input and are counted wherever
they live, including fixtures additionally to their test host.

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

## Allocation and measured size (B.1 workload contract, historical)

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

## Allocation and measured size (native observation foundation, current)

This table is the one authoritative current measurement using the documented
`git ls-files` census. The B.1 operator approval was a 7,250-line ceiling for
PR #317 and does not authorize this change.

| Metric | LOC |
| --- | --- |
| Merged redevelopment baseline (B.1, `2a1b5b7d`) | 7 248 |
| Current implementation | 10 275 |
| Net change | **+3 027** |
| Net enabling growth | +2 329 |
| Net test growth | +698 |

| Responsibility | B.1 | Current | Net |
| --- | --- | --- | --- |
| Shared observation, serialisation and qualification consumer | 327 | 1 554 | +1 227 |
| Original-process interception | 0 | 642 | +642 |
| Capture preparation and verification | 0 | 426 | +426 |
| Qualification and build, excluding observation | 1 806 | 1 840 | +34 |
| Evidence and tooling, unchanged | 215 | 215 | 0 |
| Tests | 1 120 | 1 818 | +698 |
| Renderer, unchanged | 3 780 | 3 780 | 0 |
| **Total** | **7 248** | **10 275** | **+3 027** |

### Test source by file

| File | B.1 | Current | Purpose |
| --- | --- | --- | --- |
| `tests/direct_workload.mm` | 360 | 707 | B.1 structural controls plus the injected interception scene and native state round-trip assertions |
| `tests/test_capture.py` | 0 | 309 | forwarding, retained identity and extents, failure table including a payload-directory symlink, verification mutations, preparation bounds |
| `tests/test_qualification.py` | 250 | 259 | existing controls and capture admission integration |
| `tests/support.py` | 72 | 83 | existing helpers plus architecture-specific host and capture-library resolution |
| Capture fixture shaders | 0 | 19 | the known interception shader pair |
| Other test files | 438 | 441 | unchanged |
| **Total** | **1 120** | **1 818** | |

### Deviation

The current implementation is 1 727 lines above the proposed +1 300 review
threshold and 1 927 above the preferred +1 100 target. The correctness revision
added mandatory checks rather than removing code:

- complete effective-state acquisition and the narrowed acquisition domain;
- one texture resource per native object with separate bindings and sampler
  names;
- a single continuity record and one directory-descriptor writer;
- a verifier that derives counts, mandatory identities and semantic payload
  extents from the observation;
- the substituted-payload-directory and verification-mutation controls.

The review's own consolidation estimate (625–1 015 lines) applied to the
previous +2 658 implementation leaves a floor of approximately +1 643, so the
+1 300 threshold is not reachable while implementing the mandated checks with
the required completeness. Further reduction now requires removing scientific
or verification scope, which this change does not do.

Remaining consolidation opportunities, stated as design changes rather than
deferred maintenance:

- Replace the dual qualification/capture JSON projection with a canonical-only
  record and a small Python compatibility adapter in `validation/qualify.py`.
- Extract the existing bind-before-submit operation from
  `renderer/gl/backend.c` and use the canonical fixture in the native test, so
  the test host no longer creates its own framebuffer, program and buffers.
- Represent acquired payloads in one resource table with payload reference,
  extent and digest, instead of reconstructing filenames in the writer and the
  verifier.
- Borrow one producer-owned workspace instead of the allocation registry.

These are architectural changes with their own review risk; they are not
missing checks. The implementation therefore still needs explicit operator
approval for the measured growth, and independent qualification remains the
separate scientific gate.
