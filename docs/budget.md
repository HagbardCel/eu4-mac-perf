# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline ceiling is 14,950, with at most 11,850 implementation and enabling
lines and 3,100 test lines.

| Responsibility | Merged G.1 | Consolidated | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,851 | 1,839 | −12 |
| OpenGL backend | 807 | 807 | 0 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 3,178 | 2,931 | −247 |
| Independent qualification | 2,283 | 2,126 | −157 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 775 | 793 | +18 |
| Shared enabling primitives | 417 | 459 | +42 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **12,116** | **11,760** | **−356** |
| Tests | 3,258 | 3,100 | −158 |
| **Total** | **15,374** | **14,860** | **−514** |

Acquisition and replay includes `renderer/adapter*`, `tools/capture*` and
`tools/replay.py`. Qualification includes `validation/`. Shared primitives
include evidence, comparison, process, draw semantics and SHA-256. Build and
executable configuration includes CMake, the DSH provisioning script, plugin
manifest and profile overlay. The test census includes the native host, fixture
shaders, Python tests and JavaScript integration tests.

The recorded G.1 total of 15,373 counts newline terminators. Its OpenGL backend
header has one final unterminated physical line, so the physical census adds
one line to both revisions. The net change is the same.

| Work package | Implementation net | Test net | Total net | Ceiling |
| --- | ---: | ---: | ---: | ---: |
| Workload and capture | −195 | −65 | −260 | −260 |
| Qualification | −132 | −40 | −172 | −135 |
| Shared native primitives | −47 | 0 | −47 | −20 |
| Remaining test consolidation | 0 | −65 | −65 | −45 |
| Native agent integration | +18 | +12 | +30 | +37 |
| Documentation | 0 | 0 | 0 | 0 |
| **Total** | **−356** | **−158** | **−514** | **−423** |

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
