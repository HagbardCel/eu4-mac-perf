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
| Shader translation | 425 | 547 | +122 |
| Metal backend | 1,258 | 1,630 | +372 |
| Acquisition and replay | 2,931 | 2,996 | +65 |
| Independent qualification | 2,126 | 2,153 | +27 |
| **Implementation and enabling** | **11,760** | **12,346** | **+586** |
| Tests | 3,100 | 3,349 | +249 |
| **Total** | **14,860** | **15,695** | **+835** |

The Metal-backend growth is `renderer/metal/backend.h` (+21) and
`renderer/metal/backend.mm` (+351), with the Sprite shader unchanged;
acquisition and replay growth is `renderer/adapter_metal.mm` (+65). Test growth
is `tests/test_rendering.py` (+187) and `tests/test_shader_translation.py`
(+62); no test method was removed and the Python method count remains 43.

Measured net growth is +835, which is within the original proposed ceiling of
+900 but **31 over the remediation target of +700** and 141 above the original
+650 target. The remediation pass consolidated the translator, sampler and
uniform admission, reflection traversal, stage-mask use, artifact decoding and
buffer preparation; the remaining difference is the mandated fail-closed
padding, extent, read-only, stage-scope and reverse-sampler admission controls
(about +70 lines including their comments) and their regression controls. No
further reduction was made by deleting unique coverage, comments or by moving
logic out of the census: those would trade the review's correctness requirements
for the numeric target. The operator must decide whether the +835 result is
acceptable or whether coverage or the proposed target should change.

Net growth remains above the standing +500 approval threshold, and the
consolidated baseline ceilings of 14,950 total LOC and 3,100 test LOC are both
exceeded. No separately recorded operator approval of the revised allocation
exists: the work was requested directly, but the budget increase remains an
explicit operator decision and is reported as outstanding rather than assumed.
The post-change repository total is 15,695 of the 29,500 maintained physical
LOC target, leaving 13,805.
