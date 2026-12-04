# Emulated original observation — 2026-12-04

One bounded **emulated-original** execution of `_GfxSetConstantBuffer` through
Ghidra's P-code emulator. This is not native or live evidence, and it is not
qualification. It exercises the explicit multi-region experimental memory model
that the previous single patterned scratch region could not express.

| Record | Value |
| --- | --- |
| Observation | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxSetConstantBuffer/emulated-original-20261204.json` |
| SHA-256 | `9088c6491fc2093a18c9ff3f4a8280a2cc29c728e34d9bdf3d6b1f1733a3bcef` |
| Executable | pinned GOG EU IV 1.37.5, SHA-256 `b3d38876…141d` |
| Window | entry RVA `0x15ec36a`, half-open end `0x15ec3b5` |
| Tool | Ghidra P-code emulator 12.2 |
| Termination | boundary after 15 executed instructions |

## Experiment

Three explicitly declared writable regions plus an engine-owned stack:

| Region | Address | Size | Access | Content |
| --- | ---: | ---: | --- | --- |
| handle | `0x101de4000` | 8 | read | little-endian context address `0x101de4100` |
| context | `0x101de4100` | `0x200` | read/write | zero-filled |
| buffer | `0x101de4300` | 16 | read | first dword `0x10` |

Registers: `RDI=0x101de4000`, `RSI=0x101de4300`, `RCX=0`, `R9=0xffffffff`,
`RDX=2`, `RAX=0x6000007c7140`, `RBP=0x306fe0180`.

## Observed effects

- 22 reads and 4 writes; **zero undeclared accesses**.
- Context word count at `+0xc8`: `4`.
- Context slot pointer at `+0xd0`: `0x101de4300` (the buffer region).
- Context dirty byte at `+0x128`: `1`.
- No other context byte changed; the handle and buffer regions were unchanged.
- `RAX` returned the context base `0x101de4100`; `RBP` was preserved.

The explicit-region model detects and refuses undeclared reads and writes: the
integration control deliberately truncates the context or handle region and
expects `unsupported` with a classified undeclared access.

## Scope and limitations

- Emulated-original evidence, not a native or live observation. The existing
  native observation remains a separate tier and is not replaced.
- One bounded path. It does not cover every slot, selector or caller.
- The stack is engine-owned experiment infrastructure, not original memory
  state; the original stack contents are not observed.
- The retained file records the normalized request, result, tool and executable
  identities. It is a research diagnostic, not an admitted qualification case.
