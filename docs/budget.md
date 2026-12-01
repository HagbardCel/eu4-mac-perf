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

This table is the one authoritative current measurement. The B.1 figures above
are retained as the historical baseline for the approved workload-contract
change; the B.1 operator approval was a ceiling of 7,250 lines for PR #317 and
does not authorize this change.

| Metric | LOC |
| --- | --- |
| Merged redevelopment baseline (B.1, `2a1b5b7d`) | 7 246 |
| Current implementation | 9 904 |
| Net change | **+2 658** |
| Net enabling growth | +2 037 |
| Net test growth | +621 |

| Responsibility | B.1 | Current | Net |
| --- | --- | --- | --- |
| Shared observation, serialisation and qualification consumer | 327 | 1 354 | +1 027 |
| Original-process interception | 0 | 638 | +638 |
| Capture preparation and verification | 0 | 338 | +338 |
| Qualification and build, excluding observation | 1 806 | 1 840 | +34 |
| Evidence and tooling, unchanged | 215 | 215 | 0 |
| Tests | 1 120 | 1 741 | +621 |
| Renderer, unchanged | 3 778 | 3 778 | 0 |
| **Total** | **7 246** | **9 904** | **+2 658** |

The change is 1 558 lines above the preferred +1 100 net target and 1 358 above
the proposed +1 300 upper threshold in the review. It is enabling and test
growth only; no scientific renderer implementation changed.

### Test source by file

| File | B.1 | Current | Purpose |
| --- | --- | --- | --- |
| `tests/direct_workload.mm` | 360 | 703 | B.1 structural controls plus the injected interception scene and native state round-trip assertions |
| `tests/test_capture.py` | 0 | 258 | selection/forwarding/retained payloads, observation failure table, acquisition-verification mutations, preparation bounds |
| `tests/test_qualification.py` | 250 | 259 | existing controls and the capture admission integration |
| `tests/support.py` | 72 | 83 | existing helpers plus architecture-specific host and capture-library resolution |
| Other test files | 438 | 438 | unchanged |
| **Total** | **1 120** | **1 741** | |

### Deviation and remaining consolidation

The revised estimate did not allocate the serialisation layer that Foundation
report construction requires (185 lines), the request/identity binding and
descriptor-bound output writer (part of the 638-line interceptor), or the
completeness verifier that derives every required payload from the observation
(part of the 338-line CLI). Those are mandated by the review, not optional.

The measured growth remains above the preferred target. Remaining consolidation
opportunities, in order of value:

- The qualification row is a second JSON projection of the canonical state. A
  small Python adapter could translate a canonical-only record, removing the
  legacy projection from `gl_serialize.mm`.
- The native test scene re-implements context, framebuffer, program and buffer
  setup because the backend exposes no bind-only execution handle. A shared
  prepared-resource handle would remove most of the 343-line test-host growth.
- The verifier repeats containment and digest checks that a writer-produced
  manifest could state once, although the review specifically required the
  required set to be derived from the observation.
- The observation's allocation registry duplicates the ownership style already
  established by the loader; a producer-owned workload could borrow one
  workspace instead.

These are design changes, not missing checks. The implementation therefore
needs operator approval for the source growth described above before merge, and
the four-case independent qualification remains the separate scientific gate.
