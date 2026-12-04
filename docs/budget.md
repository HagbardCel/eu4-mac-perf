# Source budget

The architectural target is 29,500 maintained physical lines, including tests.
The corrective consolidation aimed for 23,120, with 23,400 as the interim review
threshold. The original 22,500 hard ceiling is not waived.

**Measured current total: 24,106.** The corrective pass fixed the outstanding
defects and completed the instructed representation/preparation/qualification
consolidation, but the measured result is 986 above 23,120, 706 above the
interim threshold and 1,606 above the 22,500 ceiling. This section records the
actual reductions, the additions required by the corrective controls, and a
concrete residual assessment.

## Current functional census

| Responsibility | Baseline `296f7be6` | Current | Net | Corrective-pass change |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 | 0 |
| Canonical workload contract | 2,765 | 2,776 | +11 | −4 |
| OpenGL backend | 1,453 | 1,453 | 0 | 0 |
| Metal backend | 3,141 | 3,111 | −30 | −78 |
| Acquisition, adapters and replay | 3,924 | 3,982 | +58 | +12 |
| Independent qualification | 2,923 | 2,898 | −25 | +17 |
| Static reverse engineering | 810 | 810 | 0 | 0 |
| Shader translation | 932 | 921 | −11 | 0 |
| Native agent integration | 793 | 793 | 0 | 0 |
| Shared enabling primitives | 835 | 884 | +49 | +20 |
| Build and configuration | 163 | 163 | 0 | 0 |
| Tests | 5,912 | 6,165 | +253 | +129 |
| **Total** | **23,801** | **24,106** | **+305** | **+96** |

The corrective pass reduced the Metal backend by 78 lines and kept every other
production component within a few lines of the prior closure. Tests grew because
the requested defect controls added coverage: the partial-content initialization
regression, untouched-output readback, mixed comparison modes, missing historical
collections, negative mip levels and the canonical view contract. The corrective
pass changed 24,010 to 24,106 (+96): Metal −78, acquisition +12, qualification
+17, shared primitives +20, canonical workload −4 and tests +129. The shared test
helpers added lines while replacing call-site duplication; the net test effect is
positive because the new controls are larger than the duplication removed.

## Delivered reductions

- four native workload accessors whose only responsibility was table access;
- by-value operation copies in GL, Metal, adapters and the loader replaced with
  borrowed immutable references;
- one native loader decode-and-validate tail;
- the obsolete `storage_only_allowed` validation parameter and unreachable
  legacy branch;
- Metal used-program recomputation, repeated uniform-extent derivation,
  repeated texture-format derivation, repeated index-type/alignment derivation,
  repeated clear-path decisions and the redundant attribute admission check;
- qualification repeated expected-descriptor/state derivation, repeated
  resource/owner/producer searches, the duplicate extent check and repeated
  payload reading;
- acquisition repeated phase initialization/finalization and repeated schedule
  scans;
- native test fixture-reset duplication and duplicated execution-cursor
  sequences;
- shared test replay orchestration, payload replacement and exact-comparison
  helpers.

## Why the target was not reached

The remaining maintained lines are predominantly distinct contracts, not
duplicated implementations:

- `validation/qualify.py` and `tests/test_qualification.py` retain independent
  observation, repeatability, omission, continuity, provenance, confinement and
  evidence-integrity controls;
- `tests/test_rendering.py` retains distinct rendering, translation, texture,
  attachment, comparison and refusal controls;
- `tests/direct_workload.mm` retains the native construction/execution lifecycle,
  capture/observer safety controls and the direct-validator mutation matrix;
- `renderer/workload.mm` is validation logic, not a second representation;
- `renderer/metal/backend.mm` is capability admission, prepared resource state
  and execution order.

## Concrete residual assessment

Target gap: 986 lines to 23,120; 706 lines to the 23,400 interim threshold.

The following reductions are available, with their actual cost:

| Candidate | Estimated lines | What is lost |
| --- | ---: | --- |
| Merge the translated uniform-binding and uniform-array tests into one parameterized test | ~50 | none; the same subcases and assertions are retained |
| Merge the two ordered vertex-buffer/binding tests into one parameterized test | ~30 | none; both invariants remain as subcases |
| Merge qualification and comparison fixture helpers | ~40 | none; the same evidence-admission matrices remain |
| Collapse the remaining support fixture builders into parameterized forms | ~30 | none, provided every current fixture shape remains representable |
| Remove shared-validator mutation cases duplicated in `tests/direct_workload.mm`, keeping one direct representative per family | ~90 | independent direct-construction refusal evidence for those fields; serialized-path coverage remains in `tests/test_workload.py` |
| Merge the GL/Metal/ordered acceptance runners | ~40 | distinct acceptance-policy separation and independent Metal repeatability placement |
| Remove the native capture-control state snapshots | ~60 | native state-restoration and exactly-once forwarding controls |
| Remove the ordered observation restore/post state comparison | ~50 | independent before/after observation and ordered continuity controls |
| **Total without removing scientific controls** | **~150** | none beyond parameterization risk |
| **Total including removal of named controls** | **~390** | the named controls above |

Even the complete removal of every named control would leave the repository
above 22,500. Closing the remaining gap to 23,120 would require deleting a
substantial part of the rendering, capture or qualification test suites, or
removing validation/execution logic. That is a scope decision for the operator,
not an equivalent consolidation.

## Reproduce the census

Run from the checkout. Blank lines, comments and a final unterminated line are
counted. Immutable evidence, documentation and declarative fixture payloads are
outside the census.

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

Every maintained source file is assigned to exactly one component above; the
component sum equals the total. Growth approval rules are in
[AGENTS.md](../AGENTS.md). Historical phase allocations and operator approvals
remain recoverable from pinned Git revisions and are not current authority.
