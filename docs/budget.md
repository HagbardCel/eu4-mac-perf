# Source budget

The architectural target is 29,500 maintained physical lines, including tests.
By operator approval on 2026-12-04, the original 22,500 consolidation ceiling is
superseded by an exceptional maximum of **24,175** maintained physical lines.
The preferred target remains 24,000 and the architectural budget remains 29,500.

**Measured current total: 27,514.** The consolidated baseline was 24,174. The
workbench expansion described below adds 3,340 maintained physical lines and
therefore exceeds the previous exceptional maximum of 24,175 by 3,338 lines. It
remains inside the 29,500 architectural target with 1,986 lines of headroom.
The increase requires explicit operator approval under the growth policy; this
document records it and does not treat it as approved.

## Current functional census

| Responsibility | Baseline `296f7be6` | Current | Net | Corrective-pass change |
| --- | ---: | ---: | ---: | ---: |
| Engine reconstruction | 150 | 150 | 0 | 0 |
| Canonical workload contract | 2,765 | 2,795 | +30 | +15 |
| OpenGL backend | 1,453 | 1,455 | +2 | 0 |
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

## Workbench expansion census

This development pass implements the approved work packages for native tools,
evidence inspection, shader translation and the complete-frame capability work.
The census is measured from `dac6b496` to the current development revision.

| Responsibility | Baseline | Current | Net |
| --- | ---: | ---: | ---: |
| Engine reconstruction (`_GfxForceWireframe`) | 150 | 186 | +36 |
| Canonical workload contract (inspection, frame boundaries) | 2,795 | 3,117 | +322 |
| OpenGL backend | 1,453 | 1,453 | 0 |
| Metal backend (stage scope, cubes, RGB8, attributes, sampler state, frames) | 3,121 | 3,402 | +281 |
| Acquisition, adapters and replay (sampler stages) | 3,982 | 4,002 | +20 |
| Independent qualification (second function dispatch, submission report) | 2,898 | 3,007 | +109 |
| Reverse engineering (emulated and native) | 810 | 1,652 | +842 |
| Shader translation (provenance, LOD, stages, cubes, derivatives, extents, defaults) | 921 | 1,276 | +355 |
| Native agent integration (`eu4_emulate`) | 793 | 889 | +96 |
| Shared enabling primitives (discovery, diagnostics) | 884 | 1,084 | +200 |
| Build and configuration | 163 | 164 | +1 |
| Tests | 6,204 | 7,280 | +1,076 |
| **Total** | **24,174** | **27,514** | **+3,340** |

Per work package the measured growth is: native tools +81 (planning 60–135),
evidence inspection and diagnostics +516 implementation plus its tests (planning
150–350 total, so the implementation overran the planning estimate by
consolidating discovery, inspection and pixel diagnostics into the two existing
owners), shader translation +355 implementation plus its tests (planning
450–1,100 total), second-function execution +144 implementation plus its tests
(within the dynamic-RE planning range), and bounded emulated-original plus
native observation +842 implementation (the dynamic-RE row). The complete-frame
pass added Metal normalized/constant attributes, 2/3/4-component short
attributes, sampler LOD limits and their controls. The test census includes the
new native-tool, inspection, discovery, diagnostic, sampler-parameter,
explicit-LOD, stage-scope, cube, derivative, authentic-inventory, attribute
conversion, complete-frame, observation-schedule and persistent multi-frame
controls.

No scientific control was removed and no source was artificially compressed.

## Pending growth approval: complete-frame acquisition

WP4 (ordered interval/frame/frame-sequence/startup acquisition) is the next
dependency and cannot be implemented within the remaining headroom without an
operator decision. The concrete package is:

- **Requirement.** Capture a bounded complete frame, and a consecutive pair,
  from the pinned original process through a maintained acquisition path and
  replay it through the canonical workload and both backends.
- **Existing implementation.** The one-draw interposer
  (`tools/capture/gl_interpose.mm`) and shared observation builder
  (`tools/capture/gl_observation.c`) already observe one draw's state,
  resources and attachment continuity. The historical frame tracer is 10,048
  lines plus dependencies and is a research reference, not a transplant target.
- **Simplest credible alternative.** Add a frame/interval scope to the existing
  interposer, accumulate canonical draw/clear/update operations with one
  resource table and one attachment lifecycle, and add a maintained frame
  assembler/validator. Buffer updates and clears must be captured as operations;
  captured intermediate attachments must not seed later operations.
- **Estimated maintained LOC.** 1,200–1,800 acquisition implementation,
  300–500 assembler/CLI/validation, and 300–500 tests: roughly 1,800–2,800 total,
  against the current **1,986-line** headroom. It would exceed the 29,500
  architectural target by approximately 300–1,300 lines.
- **Verification.** Capture the retained menu frame and a consecutive pair in
  the isolated background display; assemble and validate; replay on GL and
  Metal; compare the final and intermediate observations to the retained
  originals; verify resource/attachment continuity and exactly-once forwarding.
- **Alternative.** Stop at the current coherent boundary and use the retained
  original frame for reconstruction-agent work. WP7 (live integration), WP8
  (live differential) and authentic multi-frame startup execution remain
  deferred. WP9 independent qualification additionally requires approval of a
  validator revision.

No implementation has begun pending this decision.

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
