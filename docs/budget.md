# Source budget

The architectural target is 29,500 maintained physical lines, including tests.
The original 22,500 consolidation ceiling is superseded, subject to operator
approval, by an exceptional maximum of **24,175** maintained physical lines.
The preferred target remains 24,000 and the architectural budget remains 29,500.

**Measured current total: 24,174.** This is 174 above the preferred target of
24,000 and 1 below the exceptional maximum of 24,175. No scientific control was
removed and no source was artificially compressed. The proposed revised budget is
subject to explicit operator approval; this review is not that approval. This
section records the actual reductions and the additions required by the
corrective controls.

## Current functional census

| Responsibility | Baseline `296f7be6` | Current | Net | Corrective-pass change |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 | 0 |
| Canonical workload contract | 2,765 | 2,795 | +30 | +15 |
| OpenGL backend | 1,453 | 1,453 | 0 | 0 |
| Metal backend | 3,141 | 3,121 | −20 | −68 |
| Acquisition, adapters and replay | 3,924 | 3,982 | +58 | +12 |
| Independent qualification | 2,923 | 2,898 | −25 | +17 |
| Static reverse engineering | 810 | 810 | 0 | 0 |
| Shader translation | 932 | 921 | −11 | 0 |
| Native agent integration | 793 | 793 | 0 | 0 |
| Shared enabling primitives | 835 | 884 | +49 | +20 |
| Build and configuration | 163 | 163 | 0 | 0 |
| Tests | 5,912 | 6,204 | +292 | +168 |
| **Total** | **23,801** | **24,174** | **+373** | **+164** |

The localized closure reduced the Metal backend by 68 lines. Tests grew because
the requested defect controls added coverage: the partial-content initialization
regression, untouched-output readback, mixed comparison modes, missing historical
collections, negative mip levels, invalid mip limits, readback association and
sticky failure, and the canonical view contract. The localized pass changed
24,010 to 24,174 (+164): Metal −68, acquisition +12, qualification +17, shared
primitives +20, canonical workload +15 and tests +168. The shared ordered
constructors and helper merges offset part of the test growth but not all of it;
the final review-mandated sticky/association/assertion controls account for the
remaining increase.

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
    matches = [name for name, match in groups.items() if match(path)]
    if len(matches) != 1:
        raise SystemExit(
            f"census assignment error: {path} matches {matches or 'no component'}")
    count = len(Path(path).read_bytes().splitlines())
    counts[matches[0]] = counts.get(matches[0], 0) + count
print(counts, sum(counts.values()))
```

Every maintained source file is assigned to exactly one component above; the
component sum equals the total. Growth approval rules are in
[AGENTS.md](../AGENTS.md). Historical phase allocations and operator approvals
remain recoverable from pinned Git revisions and are not current authority.
