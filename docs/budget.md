# Source budget

## Current policy: role-separated cumulative source budget (2026-12-18)

This section holds the binding harness rules for [AGENTS.md §4](../AGENTS.md#4-budget-and-approval). Use it before changing the harness, scientific tools or reusable workbench. Autonomous migration follows [§4](../AGENTS.md#4-budget-and-approval) directly. The architectural aspiration is 29,500 maintained LOC.

**Cumulative accounting.** At `bd719b90`, B0 = 54,390 maintained LOC including tests. Exclude ordinary documentation. Use the existing [Git census](#reproducing-the-census). Report gross additions, removals and net by responsibility from the previous checkpoint and cumulatively from B0.

- Harness account `H_t = B0 + Σ ΔH_i` includes only harness changes.
- Migration account `M_t = Σ ΔM_i` is informational. Migration additions and deletions never affect harness capacity.
- Total census `C_t = H_t + M_t` records both roles for architectural oversight.

**Harness limits.** The approved ceiling is **98,600 maintained LOC** ([PR #406](#metal-mode-of-the-shadow-loop-2027-01-02)). The entries below record each phase of the [loop](plans/live-shadow-replay-loop.md). Only measured harness savings free capacity for other work. Preserve [historical records](budget-history.md). Report any breach and resolve it before further growth. Promotion and merge require compliance with the approved ceiling.

The [temporary overlap terms](budget-history.md#approved-source-allowance-and-reconciliation) allow up to 500 LOC in aggregate for an identified replacement with a retirement test. Track peak and outstanding excess across checkpoints, sessions and PRs without renewal. Reconcile on retirement, normally by session close. Obtain prior operator approval to exceed the allowance or overlap. Report the required increase, peak, outstanding overlap and retirement condition. Never compress formatting or weaken independent controls to fit.

**Growth justification.** Justify net enabling and test growth. Over 200 net enabling LOC or 500 net total harness LOC, individually or cumulatively, requires written justification within the allowance. These thresholds grant no extra capacity and require no repeated approval on their own. Follow the [shared approval procedure](../AGENTS.md#4-budget-and-approval) for protected changes and exceptions.

### Growth approval request fields

Before work requiring approval begins, document the immediate need, existing owners, reuse and consolidation options, external tools considered, simplest alternative and omissions, estimated added/removed/net scientific, enabling and test LOC, retired implementations and verification plan. Report actuals and deviations afterward. Never split work to evade cumulative rules. Approval covers only the specified scope. Continue independent authorized work while waiting.

### Phase 1 scenario record and replay (2027-01-01, approved)

The operator approved [phase 1](plans/boundary-scenario-replay.md): recording
the first issue's inputs in a live shadow run and replaying them offline, with a
ceiling of **103,300 maintained LOC**, an estimate of 1,000 to 1,550 net lines
and up to three live runs. No consolidation precedes it. Census: **103,200**,
+1,488 over 101,712 and **100 below** the ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Live shadow runtime (record, draw check, bind) | 13,424 | 13,812 | +388 |
| Acquisition and replay | 13,887 | 14,277 | +390 |
| Qualification (replay host and controls) | 14,259 | 14,848 | +589 |
| Tests | 28,409 | 28,512 | +103 |
| Build | 325 | 343 | +18 |

Nothing is retired: no earlier path reproduces a live issue offline.

The PR #398 review fixes (completeness check, draw buffer refusal, original
presentation size, close failure) were approved with one further live run and a
ceiling of **103,450**. Census: **103,337**, +137 (acquisition +20, live +23,
qualification +38, tests +56), **113 below** the ceiling.

The second review's fixes (call order digest, draw target extent, `EU4SCN2`):
census **103,398**, +61 (acquisition +10, live +9, qualification +14, tests +28),
**52 below** the ceiling.

The third review's fixes (run snapshots, recalled draw target size): census
**103,439**, +41 (acquisition +6, qualification +11, tests +24), **11 below**
the ceiling.

The fourth review's fixes (verified copies of every input, strict original
observations, a separate occupied status with one deadline, role-named copies):
census **103,447**, +8 (live −15, acquisition +8, qualification −24, tests +39),
**3 below** the ceiling. Removing value fallbacks that no recording used and
sharing one drawable setup between the fixtures pays for most of the controls.

The fifth review's fix (an observation left unused by the issue call): census
**103,450**, +3 (acquisition +1, qualification +2), **at** the ceiling.

### Phase 2 autonomous inner loop (2027-01-02, approved with the merge of PR #400)

The operator requested [phase 2](plans/autonomous-inner-loop.md) with its
estimate of 900 to 1,750 net lines. Census: **104,960**, +1,510 over 103,450.
PR #400 asked for a ceiling of **105,000** and for the trust boundary change below;
the operator then ordered its review and merge. **40 below** that ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (assignment, checker, scenario views, handoff) | 14,322 | 14,986 | +664 |
| Agent (launcher and plugin of the inner profile) | 3,022 | 3,341 | +319 |
| Build (profile overlay, provisioning) | 343 | 448 | +105 |
| Live runtime (installer moved to its own file) | 13,829 | 13,849 | +20 |
| Research (disassembly) | 4,446 | 4,505 | +59 |
| Qualification | 14,889 | 14,883 | -6 |
| Tests | 28,659 | 29,008 | +349 |

The review's fixes are +56 of this: admitting a library that implements an
optional site, disassembly pages that end between instructions, endless candidate
code as a failed check, stopping a check before DSH is killed at the deadline, and
refusing a late edit before it is committed.

Retired: the harness file list and its diff in `tools/shadow_loop.py`; the
checker's composed build makes every other file trusted. The goal-driven session
overlaps the inner loop until phase 4 removes it.

### Phase 3 live exercise of the loop (2027-01-02, approved with the merge of PR #402)

The operator requested [phase 3](plans/live-shadow-replay-loop.md). Census:
**105,238**, +278 over phase 2's 104,960. PR #402 asked for a ceiling of
**105,300** and for the four changes below; the operator then ordered its review
and merge. **62 below** that ceiling.
[Phase 4](plans/live-shadow-replay-loop.md) removes about 6,000 lines again.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (launch control, verification, recording limits) | 14,986 | 15,109 | +123 |
| Live runtime (equal passes, parallel recording, input evidence) | 13,849 | 13,865 | +16 |
| Qualification | 14,883 | 14,884 | +1 |
| Research (constants in a disassembly) | 4,505 | 4,515 | +10 |
| Shared (loop, restoration) | 5,016 | 5,077 | +61 |
| Tests | 29,008 | 29,075 | +67 |

- **Observation of the original.** `glFinish` after each draw and clear also runs
  in the original's context.
- **Launch control.** A command file for `speed` and `autosave="NEVER"` during a
  launch, both restored afterwards.
- **Verification rule.** A correction stays pending while other functions'
  discrepancies end its frame first, at most once per allowed correction.
- **Recording limit.** 8 GiB instead of 2 GiB.

### Phase 4 cutover to the inner loop (2027-01-02, approved with the merge of PR #403)

Census: **98,919**, -6,319 against phase 3's 105,238. The goal-driven DSH session
had no use beside the loops, so its launcher, plugin, profile, brief and tests are
gone. PR #403 asked for the cutover and for a ceiling of **99,500**; the operator
then ordered its review and merge. **581 below** that ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (session-only gate and tool override) | 15,109 | 15,100 | -9 |
| Agent (launcher, plugin) | 3,341 | 325 | -3,016 |
| Build (profile overlay, provisioning) | 448 | 348 | -100 |
| Research (unused tool override) | 4,515 | 4,514 | -1 |
| Shared (agent evidence mode, cancellation) | 5,077 | 5,065 | -12 |
| Tests (session, launcher, plugin) | 29,075 | 25,894 | -3,181 |

- **Retired obligations.** The
  [roadmap](plans/live-shadow-replay-loop.md#phase-4--cut-over-and-remove-redundant-functionality)
  names the surviving control for each. Three end without one: the early warning
  about validator ABI drift, the G-before-M gate inside a session, and goal
  continuation with its reserve.
- **Cancellation.** `tools/process.py` can give a command time to stop its own
  workers. The loop uses it for DSH, so cancelling no longer leaves a check running.

### Consolidation after phase 4 (2027-01-02, approved with the merge of PR #404)

Census: **97,288**, -1,631 against phase 4's 98,919. PR #404 asked for the ceiling
to fall to **97,500**; the operator then ordered its review and merge. **212 below**
that ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (verifier, site table types) | 15,100 | 14,647 | -453 |
| Shared (evidence inventory and summaries) | 5,065 | 4,412 | -653 |
| Workload (inspection command) | 4,482 | 4,489 | +7 |
| Research and shader (helpers without a caller) | 5,964 | 5,936 | -28 |
| Tests | 25,894 | 25,390 | -504 |

Each removal names what still covers its purpose:

- **Shadow verification inside `tools/capture.py`**, rewritten as
  `tools/shadow_evidence.py` (-401). The rules are the same. About 104,000 altered
  copies of five recorded runs and all 59 recorded shadow runs get the same verdict
  from the old and the new code; only some messages differ.
- **Evidence inventory and capture summaries in `tools/evidence.py`** and their
  tests. Nothing used them but the retired agent's `eu4_inspect`. They verified
  nothing; admission, digests and confinement stay.
- **C declaration parser in `tools/candidate.py`** (-52). A rule per parameter type
  of the site table. The derived inventory is unchanged.

The history of earlier allowances moved to [budget-history.md](budget-history.md).

### Private user directory (2027-01-02, approved by the operator)

The operator approved replacing one host safeguard: a launch no longer rewrites
and restores the operator's settings, continuation and save folder, it never
touches them. Census: **96,315**, -973 against 97,288 and **1,185 below** the
unchanged ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Shared (launch envelope, process owner) | 4,412 | 3,895 | -517 |
| Acquisition (loop, capture, trace) | 14,647 | 14,648 | +1 |
| Tests | 25,390 | 24,933 | -457 |

Added 492 lines (tools 252, tests 240), removed 1,465 (768 and 697). The approved
estimate was 180 and 150 added with a stop at 500. Tests grew more than estimated
because several had to be rewritten instead of adapted. The review before merging
added 20 of these lines: a game that ends without writing its settings no longer
confirms requested graphics values, and wrongly typed `graphics` or `mods` are
refused.

Removed: the settings scanner, settings and continuation restoration, staged save
handling and their tests. Nothing else needs them, because the game now has
nothing to restore. What covers the purpose instead: the
[private user directory](operation.md#private-user-directory), the check that
the game uses it, and the comparison of the operator's two files. The receipt
keeps its format, so older recordings stay verifiable.

### Instanced draws in shadow runs (2027-01-02, approved by the operator)

The operator approved widening what the recorder accepts: a shadow run no longer
ends at `glDrawElementsInstancedARB`. Census: **96,369**, +54 against 96,315.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (recorder) | 14,648 | 14,653 | +5 |
| Qualification (native control and its probe) | 14,884 | 14,933 | +49 |

Nothing is retired. The change itself is six lines; the rest is the
[native control](../validation/shadow_controls.mm), which keeps the refusal of an
instanced draw outside every hooked call.

### Inner loop tuning (2027-01-02)

Census: **96,768**, +399 against 96,369 and **732 below** the unchanged ceiling.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (comparison of drawing calls, prompt, views) | 14,653 | 14,735 | +82 |
| Live runtime (read a draw's target during replay) | 13,865 | 13,888 | +23 |
| Qualification (replay host: state per draw, original functions) | 14,933 | 15,182 | +249 |
| Agent, build, research | 5,183 | 5,187 | +4 |
| Tests | 24,933 | 24,974 | +41 |

The growth pays for one thing: an assignment names the first drawing call whose
GL state or pixels left the original, with both values. Without it the agent
inferred the cause of a wrong frame from recorded memory
([measurements](plans/autonomous-inner-loop.md#runs-with-the-real-agent)). The
recording alone cannot supply it, because it holds no GL state, and the original
functions are the only reference that needs no expectation of our own.

### Metal mode of the shadow loop (2027-01-02)

Census: **97,441**, +673 over the inner loop tuning and **1,159 below** the
ceiling of **98,600** that the operator approved on 2027-01-02.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition (mode in assignment, check and loop; replay up to a call; image comparison; live evidence) | 14,735 | 14,904 | +169 |
| Live runtime (Metal candidate of the shadow, sample count of the window) | 13,888 | 14,203 | +315 |
| Metal and engine (resolve like GL, buffer access) | 10,194 | 10,222 | +28 |
| Qualification (replay host: last call, image output) | 15,182 | 15,193 | +11 |
| Agent, build | 675 | 689 | +14 |
| Tests | 24,974 | 25,110 | +136 |

The review before merging added 35 of these lines: a Metal candidate may no
longer edit a header that G compiles, a replay that does not end costs no verdict
or report, and a loop that ran nothing is not clean coverage.

Installer, adapters, comparison, recording, replay, assignment, checker, agent
session and outer loop are shared with G. The largest item is the Metal side of
the candidate interface, which replaces nothing because exclusive Metal never ran
beside the original before.

### Framebuffer objects in GL's row order (2027-01-02)

Census: **96,465**, -976 from the Metal mode of the shadow loop and **2,135
below** the ceiling of 98,600.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Acquisition | 14,904 | 14,897 | -7 |
| Live runtime (oriented program variants) | 14,203 | 14,062 | -141 |
| Metal (sampling rewrite, sampling parameters) | 7,463 | 7,042 | -421 |
| Qualification (native controls and replay host) | 15,193 | 15,062 | -131 |
| Shader translation (Python sampling rewrite) | 1,426 | 1,240 | -186 |
| Tests | 25,110 | 25,020 | -90 |

The operator approved the matching qualification update on 2027-01-02: the pins
of `validation/lifecycle_fixture.h`, `validation/host.mm` and the lifecycle
fragment shader, and origin `lower_left` for Metal's results in
`validation/qualify.py`. Reference pixels and tolerances are unchanged.

### 8x multisampling in the Metal backend (2027-01-02, approved by the operator)

The live default is 8x MSAA, and the Metal backend admitted 1 or 4 samples, so a
default target with the window's count could not be created. Census: **96,496**,
+31 against 96,465.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Metal backend | 7,042 | 7,053 | +11 |
| Tests | 25,020 | 25,034 | +14 |
| Qualification (native controls) | 15,062 | 15,068 | +6 |

Nothing is retired. The refusal that a native control requires moves from 8x to
2x, which the live settings do not use.

### Carried function corrections (2027-01-02)

The offline agent's bodies for `draw_2d_lines`, `set_scissor` and
`draw_indexed_instanced`, and its sample corrections for texture mip levels and
indexed base vertex. Review removed the base-level projection that the mip levels
made obsolete and made texture admission refuse a chain that does not halve.
Census: **96,646**, +150 against 96,496.

| Responsibility | Before | After | Net |
| --- | ---: | ---: | ---: |
| Live runtime | 14,062 | 14,145 | +83 |
| Workload admission | 4,489 | 4,494 | +5 |
| Tests | 25,034 | 25,069 | +35 |
| Qualification (replay control and native controls) | 15,068 | 15,095 | +27 |

The Metal backend is unchanged in size.

### Reproducing the census

The census script below is the working-tree census: it enumerates tracked paths
with `git ls-files -z` and reads their current contents. Include new untracked
source separately and subtract deletions without reading missing paths. To
reproduce a reviewed or baseline revision, enumerate that revision with
`git ls-tree -r --name-only -z <revision>` and read every selected blob from the
same revision with `git show <revision>:<path>`; do not combine current-index
paths with historical contents. Check the extension and responsibility filters
for omissions and overlapping classifications; the script's single-assignment
check catches overlapping responsibility classifications but not an omitted
extension. If filters are corrected, reproduce baseline and candidate
consistently, explain the difference and retain the approved limits. Every
maintained source file is assigned to exactly one responsibility
(`tools/function_differential.py` is reverse engineering;
`renderer/__init__.py` is engine; `tools/window_probe.mm` is shared).
Documentation, immutable evidence and declarative fixture payloads are outside
the census.

```python
import re
import subprocess
from pathlib import Path

source = re.compile(
    r"(^|/)(CMakeLists\.txt|Makefile|package\.json)$|"
    r"\.(c|cpp|h|hpp|m|mm|metal|vert|frag|glsl|msl|java|py|js|sh|S|def|cmake|yml|yaml)$"
)
groups = {
    "engine": lambda p: p.startswith("renderer/engine/")
        or p == "renderer/__init__.py",
    "workload": lambda p: p in ("renderer/workload.h", "renderer/workload.mm",
                                "renderer/workload_io.h", "renderer/workload_write.h",
                                "tools/workload_view.py"),
    "gl": lambda p: p.startswith("renderer/gl/"),
    "metal": lambda p: p.startswith("renderer/metal/"),
    "acquisition": lambda p: p.startswith("renderer/adapter")
        or p.startswith("tools/capture") or p == "tools/candidate.py"
        or p in ("tools/replay.py", "tools/scenario.py", "tools/shadow_loop.py",
                 "tools/scenario_check.py", "tools/shadow_evidence.py",
                 "tools/assignment.py"),
    "qualification": lambda p: p.startswith("validation/"),
    "research": lambda p: p.startswith("tools/research.py")
        or p.startswith("tools/ghidra/") or p in ("tools/emulate.py",
                                                   "tools/trace.py",
                                                   "tools/function_differential.py")
        or p.startswith("tools/trace/"),
    "shader": lambda p: p == "tools/shader_translate.py",
    "agent": lambda p: p in ("agent/__init__.py", "agent/inner.py",
                             "agent/plugin/inner.js"),
    "shared": lambda p: p in ("tools/compare.py", "tools/evidence.py",
                              "tools/process.py", "tools/original_process.py",
                              "tools/live_session.py", "tools/process_identity.h",
                              "tools/window_probe.mm",
                              "renderer/draw_semantics.h", "renderer/sha256.h"),
    "build": lambda p: p in ("CMakeLists.txt", "Makefile", "agent/provision.sh",
                             "agent/plugin/package.json",
                             "agent/profile/inner.patch.yml"),
    "tests": lambda p: p.startswith("tests/"),
    "live": lambda p: p.startswith("renderer/live/"),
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
