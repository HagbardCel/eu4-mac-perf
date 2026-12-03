# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 2,337 maintained lines: 1,558 implementation and enabling
and 779 tests, for 17,197 total. This exceeds the proposed +2,000 ceiling by
337 lines and the review objective of +2,100 by 237 lines; the deviation is
itemised below and reported for operator review.

| Responsibility | Consolidated | Ordered execution | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,839 | 2,598 | +759 |
| OpenGL backend | 807 | 1,418 | +611 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 2,931 | 3,069 | +138 |
| Independent qualification | 2,126 | 2,141 | +15 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 793 | 793 | 0 |
| Shared enabling primitives | 459 | 494 | +35 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **11,760** | **13,318** | **+1,558** |
| Tests | 3,100 | 3,879 | +779 |
| **Total** | **14,860** | **17,197** | **+2,337** |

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
| Canonical workload and ordered validation | +320 | +430 | +759 |
| OpenGL backend | +440 | +570 | +611 |
| Shared observation primitives | +220 | +300 | +114 |
| Replay adapter and native host | +80 | +100 | +24 |
| Qualification interface | +100 | +130 | +15 |
| Shared enabling primitives | 0 | 0 | +35 |
| Build and enabling | +20 | +30 | 0 |
| Tests | +320 | +440 | +779 |
| **Total** | **+1,500** | **+2,000** | **+2,337** |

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

Test growth is 828 lines against the proposed 440, a 388-line excess. The
controls are distinct requested invariants: indexed execution and observed
arguments, ordered continuity with intermediate images and native identity,
texture formats and level semantics, the ordered mip/sampler fixture,
temporal/effective-byte validation, execution-order and repeated-validation
controls, strict uniform admission, and framebuffer sRGB conversion. No
behavioural control was removed to meet the target.

This pass also preserved the original acquisition domain: capture-scope
observation retains only the level-zero content and its original sampler
applicability checks, while full observation keeps the generalized level
traversal. The capability probes, duplicate single-draw views and program scans,
duplicate validators, duplicate test bodies and the standalone indexed test were
removed; uniform matching and clear submission each have one implementation.

No maintained synthetic workload construction was moved into excluded fixture
JSON, and no behavioural control was removed to meet the target. The remaining
deviation consists of the reflected uniform interface, native-level observation,
the ordered direct-native control and the retained scientific regressions.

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
