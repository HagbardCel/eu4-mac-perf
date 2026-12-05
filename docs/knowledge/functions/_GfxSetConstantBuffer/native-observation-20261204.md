# Native original observation — 2026-12-04

One bounded authentic invocation of `_GfxSetConstantBuffer` captured from the
pinned original process through LLDB. This is authentic-original evidence for
this invocation only. It is not independent qualification and does not replace
the frozen differential corpus.

| Record | Value |
| --- | --- |
| Observation | `$EU4_EVIDENCE_ROOT/research/native-trace-20261204/observation.json` |
| Observation SHA-256 | `c7441517dfe26597c79b8f8219fed3f746104e28d41d0202d0e9893b148228ef` |
| Request | `.../request.json`, SHA-256 `0fcb8f9baa86dc18b1de2f3ed861f8754ae8d363f3f3885696f1d70d3d464188` |
| Executable | GOG EU IV 1.37.5 x86-64, SHA-256 `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d` |
| Loaded image base | `0x100000000` |
| Function entry | RVA `0x15ec36a`, observed frame `0x1015ec36a` |
| Caller | `CEU3Graphics::ShowBasicLoadText(CString const&, bool, bool)` |
| Thread | `33211744`; one invocation; the function returned |
| Display | qualified `EU4 Test` display, SDL position `1755,27`, placement and isolation libraries recorded in the request |

## Inputs observed at entry

| Register | Value | Role |
| --- | --- | --- |
| `RDI` | `0x7fed91949040` | context handle; `*RDI` is the context base |
| `RSI` | `0x600000c178a0` | constant-buffer pointer |
| `RCX` | `0` | slot index |
| `R9D` | `0xffffffff` | length-from-buffer selector |
| `RDX` | `2` | dead argument |

The buffer's first dword is `0x10`.

## Effects observed after return

| Field | Entry | Exit |
| --- | --- | --- |
| context word count at `+0xc8` | `0` | `4` |
| context slot buffer at `+0xd0` | `0` | `0x600000c178a0` |
| context dirty byte at `+0x128` | `0` | `1` |
| `RAX` | `0x600001bda640` | `0x7fed91949040` (the context base) |
| `RBP` | `0x306fe0180` | `0x306fe0180` (preserved) |
| `R9D` | `0xffffffff` | `4` |

No other context byte in `[0, 0x130)` changed. The observed word count is
`words_from_buffer(0x10) = 4`; the stored pointer equals `RSI`; the dirty byte
is one. These are exactly the contract's declared fields.

## Corrected trace v2 (2026-12-04)

A second operator-authorized live trace was captured after the trace contract was
corrected to resolve each declared memory region once at entry and read that same
region at exit, and to establish the return boundary, invocation thread and stack
relationship.

| Record | Value |
| --- | --- |
| Observation | `$EU4_EVIDENCE_ROOT/research/native-trace-v2-20261204/observation.json` |
| SHA-256 | `7342d042ef40d82dfa9e9d6a9be675936d52569fe4f1fc1a4da614e131e4f274` |
| Entry/exit memory identity | context `0x7fed4e046150` at both boundaries; buffer `0x6000033c99c0` at both |
| Return boundary | `return_pc == return_address` (`0x100edfc67`); same thread `33496045`; `exit_rsp = entry_rsp + 8` |
| Inputs | slot `0`, selector `-1`, buffer first dword `0x10`; context handle `0x7fed4e046150` |
| Effects | word count `4`, stored buffer pointer `0x6000033c99c0`, dirty byte `1`, `RAX` = context, `RBP` preserved |

`memory.exit_resolved` separately records the addresses the exit registers would
resolve; in this invocation they match the entry addresses. The earlier v1
observation remains retained as the first receipt; it did not establish these
address-identity and return-boundary properties.

## Shared launch owner (v4, 2026-12-04)

The live path now goes through `tools/original_process.py` (identity, display
libraries, placement probe, LLDB invocation) and `tools/process.py` (one
process-group deadline, termination and reaping owner). The built
`eu4-window-probe` records the actual on-screen window and the frontmost
application; the loaded placement/isolation modules are recorded with their
load addresses.

| Record | Value |
| --- | --- |
| Observation | `$EU4_EVIDENCE_ROOT/research/native-trace-v4-20261204/observation.json` |
| SHA-256 | `25b7bdf0aa3b372597ba39e46c2f34c334a2aee85a622dc12fc1497373d0edbc` |
| Loaded libraries | placement at `0x10ec47a00`-family and isolation at `…` load addresses; both `valid` |
| Window | `Europa Universalis IV`, bounds `[1755, 28, 1728, 1145]`, on the `EU4 Test` display, not frontmost (`TV` is frontmost) |
| Boundary | `return_pc == return_address`, same thread, `exit_rsp = entry_rsp + 8` |

The placement probe records the actual window rather than assuming the requested
position. The observed height includes the window frame; the requested content
size remains `1728x1117`. Settings are not modified by the probe; the game
process is terminated and reaped by the shared owner.

## Scope and limitations

- One loading-screen invocation. It does not establish the full input domain,
  caller-thread distribution, or behaviour at other slots and selectors.
- The observation retains the launch environment and the isolation library
  identities. A window-placement and foreground-activation snapshot is not part
  of this observation file; the separate display procedure remains the
  operator-side isolation authority.
- The frozen 414-row differential remains the scientific control for this
  function. This native observation corroborates the contract on one authentic
  invocation; it does not requalify the reconstruction.

## Fresh observation and authentic differential (2026-12-05)

One fresh operator-authorized authentic invocation was captured through the
shared original-process owner for the corrected Phase C closure. It is a sixth
`_GfxSetConstantBuffer` observation and uses the current observation schema.

| Record | Value |
| --- | --- |
| Observation | `$EU4_EVIDENCE_ROOT/research/native-trace-v6-20261205T182649Z/observation.json` |
| Observation SHA-256 | `e0642cef40cf6e569aaa88e0ba7bda3a932023fe4394d331f4cdf5e81e622b6b` |
| Request | `.../request.json`, SHA-256 `bdc51b7f4145749300e67c23d1004b63c7a7ab6c2896f7249e4b90756552eee6` |
| Lifecycle | `.../lifecycle.json`, SHA-256 `828606886b1d34bce9940ad298339e3b77fc2ef3fdd2beeebe43ed1308b5cad0` |
| Executable | pinned GOG EU IV 1.37.5 x86-64, SHA-256 `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d` |
| Window probe | fresh candidate build at the qualified source closure, SHA-256 `bdb04c34329199025e8ee8a58903d2aaacca3b5644f791fc0ef6144181561a88` |
| Caller | `CEU3Graphics::ShowBasicLoadText(CString const&, bool, bool)` |
| Boundary | entry RVA `0x15ec36a`; one invocation; returned normally on the same thread; `return_pc == return_address`; `exit_rsp = entry_rsp + 8` |

The entry/exit effects match the established contract: context word count at
`+0xc8` became `4`, the context slot buffer at `+0xd0` became the observed
`RSI`, the dirty byte at `+0x128` became `1`, `RAX` became the context base and
`RBP` was preserved. The context and buffer regions resolved to the same
addresses at exit. The window observation placed `Europa Universalis IV` at
`[1755, 28, 1728, 1145]` on the qualified `EU4 Test` display (1728,0 /
1920x1200), contained, one window, not frontmost; the placement and isolation
libraries loaded validly. Settings were unchanged and restored.

| Differential | Value |
| --- | --- |
| Artifact | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxSetConstantBuffer/differential-fresh-20261205T183039Z-59db65bd/differential.json` |
| SHA-256 | `1c29559efaa9e393144cbf709cc2a70fa7033c0b7f6a6d29aac516791d82a418` |
| Experiment input | `.../experiment.json`, SHA-256 `e0e2557a8cdcb2b4683df7a32dfeb6c746a90071c770e267430b5f0527f85404` |
| Evidence tier | `authentic-original`; `complete`; zero failures |
| Verdict | `agree` |
| Candidate host | fresh build at `59db65bd0acb1c33b8b511fe5e75876352b28ba5`, clean worktree, SHA-256 `c18285231f9d39c345e06b3774f9528f26912783de769a34ea96740cedb74c15` |

The experiment input is the declared entry/end RVAs, regions and registers of
the retained emulated experiment; the authentic invocation supplies the
original-side registers and memory. The comparison is development evidence for
one invocation, not independent qualification. The earlier deliberate
mutation-detection evidence (a temporary word-count defect producing
`the candidate context differs at 0xc8 (0x05 vs 0x04)`) remains retained; it
was not rerun.
