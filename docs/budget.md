# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 2,285 maintained lines: 1,560 implementation and enabling
and 725 tests, for 17,145 total. This exceeds the proposed +2,000 ceiling by
285 lines; the conditional exception ceiling of +2,300 recommended in review is
not exceeded. The integrated C2 approval below includes this allocation.

| Responsibility | Consolidated | Ordered execution | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,839 | 2,602 | +763 |
| OpenGL backend | 807 | 1,415 | +608 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 2,931 | 3,070 | +139 |
| Independent qualification | 2,126 | 2,141 | +15 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 793 | 793 | 0 |
| Shared enabling primitives | 459 | 494 | +35 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **11,760** | **13,320** | **+1,560** |
| Tests | 3,100 | 3,825 | +725 |
| **Total** | **14,860** | **17,145** | **+2,285** |

Acquisition and replay includes `renderer/adapter*`, `tools/capture*` and
`tools/replay.py`. Qualification includes `validation/`. Shared primitives
include evidence, comparison, process, draw semantics and SHA-256. Build and
executable configuration includes CMake, the DSH provisioning script, plugin
manifest and profile overlay. The test census includes the native host, fixture
shaders, Python tests and JavaScript integration tests.

The recorded G.1 total of 15,373 counts newline terminators. Its OpenGL backend
header has one final unterminated physical line, so the physical census adds
one line to both revisions. The net change is the same.

## Ordered execution allocation and actual

The proposed allocation was +1,180 implementation/enabling and +320 tests
(+1,500 preferred), with a proposed ceiling of +2,000 total. Actual growth
exceeds that ceiling and shifts the distribution:

| Component | Preferred | Maximum | Actual |
| --- | ---: | ---: | ---: |
| Canonical workload and ordered validation | +320 | +430 | +763 |
| OpenGL backend | +440 | +570 | +608 |
| Shared observation primitives | +220 | +300 | +115 |
| Replay adapter and native host | +80 | +100 | +24 |
| Qualification interface | +100 | +130 | +15 |
| Shared enabling primitives | 0 | 0 | +35 |
| Build and enabling | +20 | +30 | 0 |
| Tests | +320 | +440 | +725 |
| **Total** | **+1,500** | **+2,000** | **+2,285** |

The workload contract and the OpenGL backend exceeded their individual
allocations because the ordered representation, temporal validation, the
reflected uniform interface and the persistent resource tables were larger than
estimated. Observation, replay and qualification stayed near their allocations
because indexed observation, the ordered loop and readback reused the existing
shared implementations.

The review-required corrections account for most of the growth beyond the
earlier 1,996-line revision (see the resolution matrix in the PR):

- complete linked uniform interfaces with native type and array extent, and the
  partial-array/width regressions (+~180 implementation, +~90 tests);
- execution-order admission and its direct-native control (+~25, +~35);
- clear-only state restoration shared with draw restoration (+~15);
- target-resource consolidation and complete pixel-transfer state (+~25);
- texture-level observation over the native level domain, lossless RGBA16F
  observation and compressed-extent reconciliation (+~90, +~60);
- nonzero-base, missing-base, mismatched-format and observed-descriptor
  regressions (+~70);
- collection admission and malformed-collection rejection (+~40);
- native buffer/texture identity witnesses, indexed-argument validation and
  their assertions (+~40, +~30).

Consolidation performed across both review passes: the capability probes and
their duplicate upload experiment were removed; the single-draw submission,
readback and preparation branches were folded into the effective operation and
resource views; clear submission and initialization share one helper; uniform
validation and submission share one traversal with strict canonical names; the
observation of buffers and texture levels has one implementation each; the
duplicate ordered test bodies and the weaker opaque BC3 case were removed; and
the shared extent calculation and shader fixtures are used everywhere.

Test growth is 725 lines against the proposed 440, a 285-line excess. The
controls are distinct requested invariants: indexed execution and observed
arguments, ordered continuity with intermediate images and native identity,
texture formats and level semantics, the ordered mip/sampler fixture,
temporal/effective-byte validation, execution-order and repeated-validation
controls, strict uniform admission, and framebuffer sRGB conversion. No
behavioural control was removed to meet the target.

This pass preserved the original acquisition domain and strengthened its
control: the existing acquisition fixture now allocates an unused 1x1 level,
and the positive test requires the captured canonical texture to contain level
zero only. Serialized single-draw attachment aliases are refused, matching the
direct-native validator. The remaining production simplifications (direct
reflected-name matching, handle-based program state, scope-sized level
allocation, initialization and sample-count simplification) are applied.

Test consolidation removed the repeated fixture reconstruction for mip
refusals, compacted the single-level format cases, shared replay/observation
decoding, removed the dead initialization branch from the feedback fixture,
and reduced the ordered continuity fixture to shared geometry, attribute,
sampler and target construction. No behavioural control was removed, and no
maintained construction was moved outside the source census.

## Authentic acquisition admission and staging

The acquisition-admission and evidence-staging work adds 371 physical lines
against the rebased redevelopment baseline (`aec62e48`), within its 500-line
ceiling. Net enabling growth is 217 lines; test growth is 154 lines after
consolidating the staging and provenance controls into the existing native
acquisition test.

| Responsibility | Rebased baseline | Now | Net |
| --- | ---: | ---: | ---: |
| Acquisition and replay | 3,135 | 3,313 | +178 |
| Independent qualification | 2,168 | 2,207 | +39 |
| Tests | 4,135 | 4,289 | +154 |
| **Total** | **18,043** | **18,414** | **+371** |

Enabling growth covers original-EU4 provenance predicates, the staging
operation and CLI, and the pinned import-record identity in qualification. The
29,500-line architectural target leaves 11,086 lines.

The authentic qualification case is registered as executable case data in
`validation/qualify.py`; the operator approved D2 enabling growth up to +225
physical maintained lines, and the final enabling growth is +217.

## Reproduce the census

Run this from the checkout being measured. Count blank lines, comments and a
final unterminated line. The selected paths include authored executable sources,
headers, shaders, build definitions, operational scripts and profile/manifest
configuration. Immutable evidence, documentation and declarative dependencies
and fixtures are outside this source census.

```python
import re
import subprocess
from pathlib import Path

source = re.compile(
    r"(^|/)(CMakeLists\.txt|package\.json)$|"
    r"\.(c|cpp|h|hpp|m|mm|metal|vert|frag|glsl|msl|java|py|js|sh|S|def|cmake|yml|yaml)$"
)
implementation = tests = 0
for path in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if path.startswith("docs/") or not source.search(path):
        continue
    count = len(Path(path).read_bytes().splitlines())
    if path.startswith(("tests/", "dsh/plugin/tests/")):
        tests += count
    else:
        implementation += count
print(implementation, tests, implementation + tests)
```

The growth approval rules are in [AGENTS.md](../AGENTS.md). Historical
phase allocations and operator approvals, including native observation
(`0b68d6ca`) and G.1 (`5546aa31`), are preserved in the
[merged G.1 budget record](https://github.com/HagbardCel/eu4-mac-perf/blob/d153b478/docs/budget.md).

## Shader resource bindings (integrated)

The isolated C2 implementation was independently qualified at
`c8aa27c4f70d4badf7af128560155739af2d676d` on the `3fd10fd0` base: +898 net
maintained LOC, 15,758 total (12,342 implementation and enabling, 3,416 tests),
report SHA-256 `4e0600e9898022ad1ee3aa33422fa69d3f4b218e19eee513e4e737a365cfd247`.
That approval is retained and is not qualification of the integrated revision.

This branch integrates the same implementation onto the ordered-execution head
`2f2a5b16`. Measured growth against that base:

| Responsibility | 2f2a5b16 | Integrated | Net |
| --- | ---: | ---: | ---: |
| Shader translation | 425 | 566 | +141 |
| Metal backend | 1,258 | 1,613 | +355 |
| Acquisition and replay | 3,070 | 3,135 | +65 |
| Independent qualification | 2,141 | 2,168 | +27 |
| **Implementation and enabling** | **13,320** | **13,908** | **+588** |
| Tests | 3,825 | 4,135 | +310 |
| **Total** | **17,145** | **18,043** | **+898** |

The Metal-backend growth is `renderer/metal/backend.h` (+21) and
`renderer/metal/backend.mm` (+334); acquisition and replay growth is
`renderer/adapter_metal.mm` (+65). Test growth is `tests/test_rendering.py`
(+209), `tests/test_shader_translation.py` (+80) and the typed ordered-workload
control in `tests/direct_workload.mm` (+21). Build configuration is unchanged
net. The integrated increment is 2 LOC under the +900 ceiling; the integrated
repository total is 18,043, below the expected 18,045 ceiling.

### Operator approval (integrated)

On 2026-12-03 the operator approved:

- integrated validator revision `c55b20714f4f89599497d10760d215db3d3ae878`
  and its trusted source closure, six-case scope;
- the integrated allocation of +898 net maintained LOC against `2f2a5b16`:
  13,908 implementation and enabling, 4,135 tests, 18,043 total;
- architectural target 29,500 unchanged.

The approval includes the already merged ordered-execution (B2) allocation of
+2,285 against the consolidated baseline; that growth is part of the `2f2a5b16`
base and is not counted again in the +898 integrated increment. Independent
six-case qualification passed with all cases `exact`
(`$EU4_EVIDENCE_ROOT/qualification/integrated-c55b2071/qualification.json`,
SHA-256 `e44db3e06222010d4a7fc037eefd218eb876c89d45d46efb5f1fe410d320a25f`).

## Authentic shader translation (E2, development)

Base: current redevelopment after D2, `ee225444`, 18,414 maintained physical
LOC (14,125 implementation and enabling, 4,289 tests). Measured at the corrected
development candidate: 18,914 (14,451 implementation and enabling, 4,463 tests).
Net +500 (+326 implementation and enabling, +174 tests), exactly the agreed
maximum.

| Responsibility | Base | Candidate | Net |
| --- | ---: | ---: | ---: |
| Shader translation (`tools/shader_translate.py`) | 566 | 731 | +165 |
| Metal backend (`renderer/metal/backend.h`, `.mm`) | 1,613 | 1,716 | +103 |
| Common workload contract (shared naming) | 2,602 | 2,640 | +38 |
| OpenGL backend (GL-local naming removed) | 1,415 | 1,391 | -24 |
| Acquisition and replay (adapter, host, development replay) | 3,313 | 3,328 | +15 |
| Independent qualification (`validation/qualify.py`) | 2,207 | 2,236 | +29 |
| **Implementation and enabling** | **14,125** | **14,451** | **+326** |
| Tests | 4,289 | 4,463 | +174 |
| **Total** | **18,414** | **18,914** | **+500** |

The consolidation round removed the duplicate positive translation fixtures,
the unused-stage rendering fixture, the duplicated uniform-block generators,
the inactive-stage bookkeeping, conditional binding decoration and the
redundant omission predicate. It replaced the manual contribution calculation
with the shared comparator, consolidated compiler invocation/provenance,
normalized directive admission, shared native uniform-name matching and
strengthened the short-conversion, culling and dither controls.

Enabling growth is +44 (adapter, replay host and qualification), below the +200
enabling threshold. The candidate is at, not above, the +500 total ceiling. The
architectural target remains 29,500; 10,586 maintained lines remain available.

The measured +500 increment was independently qualified at `a8cce65c` with
candidate and validator clean and distinct: all eight mandatory cases `exact`,
aggregate verdict `pass`, report
`$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json`, SHA-256
`e1d43be0b47e6bde869dd12616376581cc545cf8fc65c152f6666e20a15e6d56`. The
qualified source closure is `a8cce65c`; a documentation-only receipt update
does not change that closure.

## Ordered Metal execution (F2) on the corrected E2 candidate

Base: E2 `91d0744d`, 18,914 maintained lines (14,451 implementation and
enabling, 4,463 tests). F2 measures 21,910 lines (16,751 implementation and
enabling, 5,159 tests), a delta of 2,996.

| Responsibility | Actual F2 net |
| --- | ---: |
| Metal backend implementation | +1,370 |
| Metal backend interface | +14 |
| Metal shaders | +26 |
| Metal adapter | +168 |
| Shared draw semantics | +89 |
| OpenGL backend | -32 |
| Shader translator | +201 |
| Qualification | +464 |
| **Implementation and enabling** | **+2,300** (maximum +2,300) |
| Shared test fixtures | +351 |
| Direct native tests | +141 |
| Rendering tests | +112 |
| Translation tests | +91 |
| Qualification tests | +1 |
| **Tests** | **+696** (maximum +700) |
| **Total** | **+2,996** (maximum +3,000) |

The preferred total of +1,960 was not enforced for this correction round; the
three aggregate maxima are. F2 is within all three: implementation +2,300, tests
+696 and total +2,996. Relative to the post-D2 base `ee225444`, the combined tree
is +3,496 (E2 +500, F2 +2,996), leaving 7,590 maintained lines against the
29,500 target.

F2's gross source changes are 4,207 additions and 1,211 deletions. The third
review round corrected the candidate-relative OpenGL header dependency and
strengthened the depth/stencil clear and target-switch controls while retaining
all three allocations.

## G2 authentic frame development

Measured against the updated `redevelopment` at `11909891`, which already
includes D2, E2 and F2: 21,910 maintained physical lines (16,751 implementation
and enabling, 5,159 tests). G2 measures 23,774 (17,882 implementation and
enabling, 5,892 tests), a net +1,864.

| Responsibility | Base `11909891` | G2 | Net |
| --- | ---: | ---: | ---: |
| Observation schedule, adapter and host | — | — | +490 |
| Trusted observer selection, cube safety and error handling | — | — | +47 |
| Ordered comparison | — | — | +242 |
| Qualification observation integration and submission identities | — | — | +107 |
| Evidence admission primitive | — | — | +9 |
| Build configuration | — | — | +1 |
| Replay CLI | — | — | 0 |
| **Enabling infrastructure** | — | — | **+896** |
| RGB8 attachment and depth renderbuffer | — | — | +40 |
| Constant vertex attributes and value-source enforcement | — | — | +120 |
| Cube textures and sampler-target validation | — | — | +60 |
| Metal per-operation admission | — | — | +15 |
| **Scientific corrections** | — | — | **+235** |
| Tests | — | — | +733 |
| **Total** | **21,910** | **23,774** | **+1,864** |

The proposed G2 completion boundary (infrastructure, not exact authentic frame)
and the +1,900 exceptional allocation are recommendations of the final review,
pending operator approval; neither is recorded as approved. The proposed G2 ceiling is +1,600; it is not
operator-approved. The review's latest recommendation is an exceptional final G2 ceiling of
+1,900, subject to operator approval. The measured total is 264 above the
proposed +1,600 ceiling but 36 below the recommended +1,900 exception; no
approval is claimed. The earlier +1,850 conditional target is exceeded by 14
lines, which are the mandated error-handling and strict-parsing controls. The final pass adds the mandated native error-handling,
strict observation parsing, operation/submission identities and their controls,
and offsets them by consolidating the observer safety tests, the non-aligned
extent control, the refusal assertions and the qualification checks. The
shadowed definitions and duplicate observation test remain removed. The
remaining 14 lines over the conditional exception are the mandated
error-handling controls; deleting them would remove the proof that GL errors are
not swallowed and that malformed observation identities are refused. The
allocation requires an explicit operator decision. The one-time converter,
disposition/diagnostic generators, translation inventory and retained
workload/receipt are outside the census under
`$EU4_EVIDENCE_ROOT/research/g2/menu-frame/` and are not a runtime dependency.

The full-frame development differential is not exact, so this is development
growth, not qualified capability. The frame is not admitted and no `menu-frame`
mandatory qualification case exists. [Development reconstruction](knowledge/renderer/menu_frame_reconstruction.md).
