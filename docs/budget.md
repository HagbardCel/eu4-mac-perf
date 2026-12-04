# Source budget

The architectural target is 29,500 maintained physical lines, including tests.
The preferred consolidation target was 21,800 and the hard acceptance ceiling was
22,500. **The consolidated candidate does not meet the hard ceiling.** The
measured census is 24,010 lines; the measured change from the consolidation
baseline is +209 rather than the planned −2,004. No functionality, test coverage
or scientific control was removed to force the number, and the difference is
reported as a budget conflict rather than reclassified.

## Current functional census

Measured at the consolidated candidate with the reproduction command below.

| Responsibility | Baseline `296f7be6` | Current | Net | Preferred ceiling | Result |
| --- | ---: | ---: | ---: | ---: | --- |
| Engine reconstruction | 150 | 150 | 0 | 150 | within |
| Canonical workload contract | 2,765 | 2,776 | +11 | 2,450 | over |
| OpenGL backend | 1,453 | 1,453 | 0 | 1,420 | over |
| Metal backend | 3,141 | 3,189 | +48 | 3,050 | over |
| Acquisition, adapters and replay | 3,924 | 3,970 | +46 | 3,570 | over |
| Independent qualification | 2,923 | 2,885 | −38 | 2,700 | over |
| Static reverse engineering | 810 | 810 | 0 | 810 | within |
| Shader translation | 932 | 921 | −11 | 880 | over |
| Native agent integration | 793 | 793 | 0 | 793 | within |
| Shared enabling primitives | 835 | 864 | +29 | 915 | within |
| Build and configuration | 163 | 163 | 0 | 163 | within |
| Tests | 5,912 | 6,036 | +124 | 5,596 | over |
| **Total** | **23,801** | **24,010** | **+209** | **22,497** | **over** |

The plan's component mapping is used: the canonical workload contract is
`renderer/workload.h`, `renderer/workload.mm`, `renderer/workload_io.h` and the
shared serialized-workload view; shared enabling primitives include
`draw_semantics.h`, `sha256.h`, evidence, comparison and process supervision;
native agent integration and build configuration are the same source sets as the
baseline table.

## Where the planned saving did not materialise

The plan assumed that removing the embedded single-draw descriptor fields would
remove a substantial parallel implementation. In the baseline those fields were
a thin additional view over the same descriptors: the backends already executed
the ordered tables, and the compatibility branches were small. Removing them
saved the descriptor fields, accessors and representation conditionals, but the
replacement work added more:

- the loader now contains an explicit historical-input normalization boundary
  (deterministic target/program/operation construction, combined texture/binding
  records, mip limits, sampler state and required-field refusals);
- the shared native observer now constructs canonical one-operation storage
  instead of assigning borrowed single-draw fields;
- the native direct-workload control now builds canonical descriptor storage and
  fixes up borrowed pointers for every mutation;
- Metal gained the prepared texture-to-target ownership map and the readback
  preparation operation, while the removed linear searches were smaller than
  estimated;
- tests increased because each compatibility regression and canonical fixture
  needs explicit operation construction, and moving the comparator controls to
  their functional owner did not reduce their size.

The measured result is therefore a small net increase, not the planned large
reduction. Reaching 22,500 would require deleting distinct behavioural controls
or scientific implementation, which the project rules prohibit. The hard ceiling
is reported as unmet for operator review.

## Reproduce the census

Run from the checkout being measured. Count blank lines, comments and a final
unterminated line. Immutable evidence, documentation and declarative fixture
payloads are outside this census.

```python
import re
import subprocess
from pathlib import Path

source = re.compile(
    r"(^|/)(CMakeLists\.txt|package\.json)$|"
    r"\.(c|cpp|h|hpp|m|mm|metal|vert|frag|glsl|msl|java|py|js|sh|S|def|cmake|yml|yaml)$"
)
groups = {
    "engine": lambda p: p.startswith("renderer/engine/"),
    "workload": lambda p: p in ("renderer/workload.h", "renderer/workload.mm",
                                "renderer/workload_io.h",
                                "tools/workload_view.py"),
    "gl": lambda p: p.startswith("renderer/gl/"),
    "metal": lambda p: p.startswith("renderer/metal/"),
    "acquisition": lambda p: p.startswith("renderer/adapter")
        or p.startswith("tools/capture") or p == "tools/replay.py",
    "qualification": lambda p: p.startswith("validation/"),
    "research": lambda p: p.startswith("tools/research.py")
        or p.startswith("tools/ghidra/"),
    "shader": lambda p: p == "tools/shader_translate.py",
    "agent": lambda p: p in ("dsh/run.py", "dsh/__init__.py",
                             "dsh/plugin/index.js", "dsh/plugin/session.js",
                             "dsh/plugin/tools.js"),
    "shared": lambda p: p in ("tools/compare.py", "tools/evidence.py",
                              "tools/process.py", "renderer/draw_semantics.h",
                              "renderer/sha256.h"),
    "build": lambda p: p in ("CMakeLists.txt", "dsh/provision.sh",
                             "dsh/plugin/package.json",
                             "dsh/profile/cordis.patch.yml"),
    "tests": lambda p: p.startswith("tests/") or p.startswith("dsh/plugin/tests/"),
}
counts = {}
for path in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if not path or path.startswith("docs/") or not source.search(path):
        continue
    count = len(Path(path).read_bytes().splitlines())
    for name, match in groups.items():
        if match(path):
            counts[name] = counts.get(name, 0) + count
            break
print(counts, sum(counts.values()))
```

## Growth approval

Growth approval rules are in [AGENTS.md](../AGENTS.md). Historical phase
allocations and operator approvals are recoverable from the pinned Git
revisions; they are not current authority. The current census above is the
authoritative accounting for the consolidated candidate.
