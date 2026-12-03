# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 2,285 maintained lines: 1,560 implementation and enabling
and 725 tests, for 17,145 total. This exceeds the proposed +2,000 ceiling by
285 lines; the conditional exception ceiling of +2,300 recommended in review is
not exceeded. Final approval remains an operator decision.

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

## Shader resource bindings

The shader-resource expansion extends the existing translator, derived Metal
program description and backend instead of adding a subsystem. It introduces no
maintained source file, CLI, dependency, native host, rendering backend or
workload format; the only new artifact field is additive within
`program.json` version 1.

| Responsibility | Consolidated | Current | Net |
| --- | ---: | ---: | ---: |
| Shader translation | 425 | 566 | +141 |
| Metal backend | 1,258 | 1,607 | +349 |
| Acquisition and replay | 2,931 | 2,996 | +65 |
| Independent qualification | 2,126 | 2,153 | +27 |
| **Implementation and enabling** | **11,760** | **12,342** | **+582** |
| Tests | 3,100 | 3,416 | +316 |
| **Total** | **14,860** | **15,758** | **+898** |

The Metal-backend growth is `renderer/metal/backend.h` (+21) and
`renderer/metal/backend.mm` (+328), with the Sprite shader unchanged;
acquisition and replay growth is `renderer/adapter_metal.mm` (+65). Test growth
is `tests/test_rendering.py` (+236) and `tests/test_shader_translation.py`
(+80); no test method was removed and the Python method count is 44.

Measured net growth is +898: **248 above the original +650 preference, 198
above the revised +700 target, 123 above the upper end of the final suggested
+750–775 range, and 2 below the revised +900 ceiling**. The final
corrective pass removed the
dynamic reflection match state and repeated name/padding scans (ordered
traversal), dropped the redundant prepared uniform binding and unused sampled
resource index, removed repeated sampled admission checks, simplified canonical
metadata extraction, and shared the sampled-quad fixture and expected-image
construction. It also fixed a supported configuration found during review: a
uniform declared in a stage that never reads it is legitimately absent from
that stage's compiled interface. The translator now derives each member's stage
mask from actual source references and emits only the required members; strict
stage-specific reflection completeness is restored, with positive and
missing-stage negative controls. The metadata extractor also refuses a missing
uniform name deliberately. Those corrections and controls account for the
increase over the previous measured +821. No unique coverage, useful comment or
executable logic outside the census was removed.

Net growth remains above the standing +500 approval threshold, and the
consolidated baseline ceilings of 14,950 total LOC and 3,100 test LOC are both
exceeded. No separately recorded operator approval of the revised allocation
exists: the work was requested directly, but the budget increase remains an
explicit operator decision and is reported as outstanding rather than assumed.
The post-change repository total is 15,758 of the 29,500 maintained physical
LOC target, leaving 13,742.

## Approved final allocation

Operator approval on 2026-12-03 accepted the shader-resource expansion as
follows:

| Decision | Approved value |
| --- | --- |
| Validator revision | `c8aa27c4f70d4badf7af128560155739af2d676d` |
| Net maintained LOC against `3fd10fd0` | +898 |
| Implementation and enabling | 12,342 |
| Tests | 3,416 |
| Total maintained source | 15,758 |
| Architectural target | 29,500 (unchanged) |

The six-case independent qualification reported `pass` with all cases `exact`
(report `$EU4_EVIDENCE_ROOT/qualification/c2-final-c8aa27c4/qualification.json`,
SHA-256 `4e0600e9898022ad1ee3aa33422fa69d3f4b218e19eee513e4e737a365cfd247`).
The receipt commit recorded after qualification changes documentation only; all
files in the qualified and trusted source closure remain byte-identical to
`c8aa27c4f70d4badf7af128560155739af2d676d`.
