# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 2,426 maintained lines: 1,667 implementation and enabling
and 759 tests, for 17,286 total. This exceeds the proposed +2,000 ceiling by
426 lines; the deviation is itemised below and requires operator approval.

| Responsibility | Consolidated | Ordered execution | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,839 | 2,553 | +714 |
| OpenGL backend | 807 | 1,560 | +753 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 2,931 | 3,081 | +150 |
| Independent qualification | 2,126 | 2,141 | +15 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 793 | 793 | 0 |
| Shared enabling primitives | 459 | 494 | +35 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **11,760** | **13,427** | **+1,667** |
| Tests | 3,100 | 3,859 | +759 |
| **Total** | **14,860** | **17,286** | **+2,426** |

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
| Canonical workload and ordered validation | +320 | +430 | +714 |
| OpenGL backend | +440 | +570 | +753 |
| Shared observation primitives | +220 | +300 | +124 |
| Replay adapter and native host | +80 | +100 | +26 |
| Qualification interface | +100 | +130 | +15 |
| Shared enabling primitives | 0 | 0 | +35 |
| Build and enabling | +20 | +30 | 0 |
| Tests | +320 | +440 | +759 |
| **Total** | **+1,500** | **+2,000** | **+2,426** |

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

Consolidation performed in the same pass: the process-global capability probes
and their duplicate upload experiment were removed; the single-draw submission
and readback entry points were folded into the ordered ones; uniform validation
and submission share one traversal; the stale duplicate ordered tests left by
an earlier edit were removed; and the shared texture-extent calculation now
serves validation, upload and observation.

Test growth is 759 lines against the proposed 440, a 319-line excess. The
additional controls are distinct behavioural invariants requested in review and
are not duplicated fixture scaffolding; no control was removed to meet the
target. If the target must be met, the remaining candidates are moving the
synthetic ordered/texture documents into fixture JSON data and dropping the
RGBA16F execution path; both would either reduce reviewability or delete tested
capability, so they are proposed rather than taken without direction.

The current total therefore requires an explicit allocation decision. A ceiling
of +2,450 is the minimum that covers the implemented and tested scope.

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
