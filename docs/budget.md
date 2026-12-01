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

The allocation is the approved pilot budget. This change was planned at a
6,600 preferred and 6,750 upper size; the measured result is reported below
with the deviation made explicit.

| Responsibility | Allocation | Before | After | Net |
| --- | --- | --- | --- | --- |
| OpenGL backend | 1 250 | 631 | 752 | +121 |
| Metal backend | 900 | 691 | 783 | +92 |
| Workload and adapters | 750 | 1 516 | 2 145 | +629 |
| Engine reconstruction | 150 | 150 | 150 | 0 |
| Trusted GL observation | 350 | 326 | 340 | +14 |
| Independent qualification and function host | 1 330 | 1 693 | 1 698 | +5 |
| Evidence and CLI | 450 | 214 | 214 | 0 |
| Migration utilities | 300 | 0 | 0 | 0 |
| Build and configuration | 120 | 59 | 59 | 0 |
| Tests | 850 | 785 | 1 161 | +376 |
| **Total** | **6 450** | **6 065** | **7 302** | **+1 237** |

The change is 552 lines (8.2 %) above the proposed 6,750 upper bound and 702
above the preferred 6,600. This is a deviation from the approved planning
estimate, not a hidden transfer: it is the measured sum of the contract and
controls this design requires, including the target branch's later binding and
name fixes.

### Where the growth came from

| Area | Net | Content |
| --- | --- | --- |
| Workload contract | +629 | Canonical buffer table and identity resolution; indexed/instanced range mathematics shared from the recovered historical semantics; constant-binding array with stage scopes; uniform scalar/vector/matrix extents; texture resource/binding/sampler separation with RGBA8, RGBA16F and BC3 payload validation; attachment initialization modes and presence flags; separation of common validity from backend admission; loader failure cleanup; JSON integral fields reject booleans, and names are decoded and terminated explicitly. |
| OpenGL backend | +121 | One GPU buffer per workload resource, per-binding texture preparation, the admission function, shared-resource sampler-conflict refusal, and prepared-workload ownership checks. |
| Metal backend | +92 | Admission generalized to the whole workload, canonical buffer/binding lookups, stage-scoped constant selection, the reconstructed program's exact one-sampler (`MapSampler`) contract, and prepared-workload ownership checks. |
| Trusted observer | +14 | Top-level `attribute_buffers` observation so two attributes sharing one interleaved resource can be shown to read one GL buffer without changing exact-state comparison. |
| Qualification | +5 | Retained native diagnostics and one native-status helper; no new acceptance pipeline. |
| Tests | +376 | Native structural controls (indexed widths and base vertex, truncation, offsets, instance-rate bounds, exact final-element extent, buffer identity, stage-scoped constants, BC3 extents, attachment initialization, duplicate levels/names, empty and unterminated names); the serialized refusal/success table distinguishing malformed representation from missing execution support, including boolean-as-integer and symlinked-directory confinement; the shared-buffer rendering observation and additional binding refusals. |
| Other | 0 | No engine, evidence, build or adapter changes beyond the interface above. |

No new maintained subsystem, native host, execution pipeline, third-party
dependency, schema layer or resource registry was introduced.

Reaching 6,750 would require deleting mandated validation or controls: the BC3
and RGBA16F representation checks, the instance-rate boundary controls, the
constant stage-scope check, the duplicate-binding and name controls, or the
shared-buffer observation. The deviation is reported for review rather than
resolved by weakening the retained coverage.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/test_qualification.py` | 229 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, output policy |
| `tests/direct_workload.mm` | 437 | direct native construction, structural status-and-reason controls, non-owning release, unchanged rendering |
| `tests/test_rendering.py` | 143 | fixture execution, shared interleaved buffer observation, sampled-texture sensitivity, Metal binding refusals, comparator contract |
| `tests/test_function.py` | 99 | one genuine observation with three mutations, byte-identity refusal, execution-error classification |
| `tests/test_workload.py` | 185 | serialized refusal table and additive/legacy acceptance cases |
| `tests/support.py` | 55 | scratch directories, fixture copies, native host resolution |

The preferred test size was approximately 875; 1,161 is reported. The growth is
the native structural controls, the target branch's binding/name controls and
the serialized distinction between invalid input and unsupported execution, not
duplicate fixtures or another host.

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
