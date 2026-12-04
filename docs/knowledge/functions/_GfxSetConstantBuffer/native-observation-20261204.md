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
