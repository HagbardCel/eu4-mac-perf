# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 1,994 maintained lines: 1,516 implementation and enabling
and 478 tests, for 16,854 total.

| Responsibility | Consolidated | Ordered execution | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,839 | 2,561 | +722 |
| OpenGL backend | 807 | 1,485 | +678 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 2,931 | 3,039 | +108 |
| Independent qualification | 2,126 | 2,134 | +8 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 793 | 793 | 0 |
| Shared enabling primitives | 459 | 459 | 0 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **11,760** | **13,276** | **+1,516** |
| Tests | 3,100 | 3,578 | +478 |
| **Total** | **14,860** | **16,854** | **+1,994** |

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
(+1,500 preferred), with a proposed ceiling of +2,000 total. Actual growth stays
under the total ceiling but shifts the distribution:

| Component | Preferred | Maximum | Actual |
| --- | ---: | ---: | ---: |
| Canonical workload and ordered validation | +320 | +430 | +722 |
| OpenGL backend | +440 | +570 | +678 |
| Shared observation primitives | +220 | +300 | +78 |
| Replay adapter and native host | +80 | +100 | +30 |
| Qualification interface | +100 | +130 | +8 |
| Build and enabling | +20 | +30 | 0 |
| Tests | +320 | +440 | +478 |
| **Total** | **+1,500** | **+2,000** | **+1,994** |

The workload contract and the OpenGL backend exceeded their individual
allocations because the ordered representation, temporal validation and the
persistent resource tables were larger than estimated. Observation, replay and
qualification came in under their allocations because indexed observation and
the ordered execution loop reused the existing shared implementations. Test
growth is 38 lines over the proposed test allocation while total growth remains
inside the proposed ceiling; the extra coverage is the ordered temporal refusal
controls, without which the new validation paths would be untested.

Texture updates and framebuffer transfers were deliberately not implemented:
no retained workload establishes their execution semantics, and their
representation would have added code without a demonstrated requirement. They
remain precise unsupported results.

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
