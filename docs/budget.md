# Source budget

The architectural target is 29,500 maintained physical lines. The consolidated
baseline was 14,860 (11,760 implementation and enabling, 3,100 tests). Ordered
OpenGL execution adds 1,996 maintained lines: 1,436 implementation and enabling
and 560 tests, for 16,856 total.

| Responsibility | Consolidated | Ordered execution | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 |
| Common workload contract | 1,839 | 2,516 | +677 |
| OpenGL backend | 807 | 1,450 | +643 |
| Metal backend | 1,258 | 1,258 | 0 |
| Acquisition and replay, including native adapters | 2,931 | 3,039 | +108 |
| Independent qualification | 2,126 | 2,134 | +8 |
| Research | 810 | 810 | 0 |
| Shader translation | 425 | 425 | 0 |
| Native agent integration | 793 | 793 | 0 |
| Shared enabling primitives | 459 | 459 | 0 |
| Build and executable configuration | 162 | 162 | 0 |
| **Implementation and enabling** | **11,760** | **13,196** | **+1,436** |
| Tests | 3,100 | 3,660 | +560 |
| **Total** | **14,860** | **16,856** | **+1,996** |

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
| Canonical workload and ordered validation | +320 | +430 | +677 |
| OpenGL backend | +440 | +570 | +643 |
| Shared observation primitives | +220 | +300 | +78 |
| Replay adapter and native host | +80 | +100 | +30 |
| Qualification interface | +100 | +130 | +8 |
| Build and enabling | +20 | +30 | 0 |
| Tests | +320 | +440 | +560 |
| **Total** | **+1,500** | **+2,000** | **+1,996** |

The workload contract and the OpenGL backend exceeded their individual
allocations because the ordered representation, temporal validation and the
persistent resource tables were larger than estimated. Observation, replay and
qualification came in under their allocations because indexed observation, the
ordered execution loop and readback reused the existing shared implementations.

A consolidation pass removed the speculative operation kinds and their dead
validation, and folded the single-draw submission and readback entry points into
`gl_execute_operation`/`gl_read_target`; that reduced implementation growth from
+1,516 to +1,436. Test growth is +560 because review-required controls were
added: effective index bytes corrected before consumption, an indexed to
non-indexed to indexed binding sequence, a restrictive-write-mask-then-clear
control, repeated-execution determinism, process-local attachment-identity
continuity, a missing active-uniform refusal, and the mixed-form rejection. Their removal would weaken distinct behavioural
invariants, so the total remains inside the proposed +2,000 ceiling while the
test sub-allocation is exceeded by 113 lines.

The preferred +1,500 total is not reachable without deleting tested capability
(the indexed, ordered-continuity, texture-format and temporal-refusal groups, or
the RGBA16F/mip/BC3 execution paths). The remaining growth is concentrated in
`load_ordered`/`validate_ordered` (representation and temporal validity) and in
`prepare_transaction`-equivalent backend preparation (persistent buffers,
textures, targets and programs); no duplicate renderer, resource registry or
second validation path exists.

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
