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
lines), after the third remediation pass:

| Responsibility | Net |
| --- | ---: |
| Metal interface, backend and executable admission (scientific) | +557 |
| Faithful OpenGL active-attribute admission (scientific) | +31 |
| Bounded translation (enabling) | +415 |
| Shared input boundary and derived-program transport (enabling) | +349 |
| Tests (`tests/test_rendering.py`, `tests/test_shader_translation.py`, `tests/test_workload.py`, `tests/support.py`) | +582 |
| **Total measured** | **+1 934** |

Measured maintained source is 9 182 lines (from 7 248): +1 934, 26.7 %. The
split is approximately 764 enabling, 588 scientific production and 582 test
lines.

The review proposed a +1 450 preferred increase and a +1 600 ceiling. This
revision exceeds the ceiling by 334 lines and the B.1 7 250-line phase ceiling
by 1 932, so explicit operator approval is required. The excess is reported,
not accepted.

This pass applied the review's local consolidation targets: the static Sprite
descriptor is one frozen value, the adapter no longer duplicates original
identity comparison, the sampler index field and artifact index were removed,
the shared name decoder no longer rejects optional empty names, file admission
requires a regular file, the translator derives declarations from one record
map and validates/compiles in one per-stage loop, the unused reflection argument
and duplicated constant predicate were removed, and tests were reorganized
around exact expected images and reused workloads. Those reductions were
offset by the required controls that were missing or had to be restored:
translated-program culling refusal, active-but-uncaptured GL attribute refusal,
empty-name consistency controls, and the additional artifact-admission
mutations.

The net change from the preceding revision is +14 lines. The final pass added
the regular-file and pre-read extent checks, centralized the hash extent,
aligned Python resource admission, removed the comment-delimiter count, refused
composite GL active attributes, required captured state for translated programs,
normalized the artifact path, and consolidated the duplicated baseline
rendering test. Those additions were partly offset by the removed duplicate
method; the review's projected +1 650–1 780 outcome was not reached.

Remaining consolidation opportunities are understood but not free: the
translator is 415 lines against a 390–410 target, and the test suite remains
582 lines above base. The measured result is reported for explicit operator
decision rather than compressed by deleting distinct controls.

No scientific or regression coverage was removed to meet the target. The four
mandatory qualification cases were not rerun: this revision changes candidate
rendering code and the trusted source closure, so the recorded `4ac42452`
qualification no longer applies.
