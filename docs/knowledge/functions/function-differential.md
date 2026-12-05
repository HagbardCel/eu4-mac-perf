# Original-versus-candidate function differential

`tools/function_differential.py` is the candidate-development entry point for one
function experiment. It connects the two evidence tiers through the existing
adapters rather than a new execution harness:

1. The declared experiment (instruction window, registers, explicit regions)
   executes as **emulated-original** evidence through `tools/research.emulate`.
2. The reconstructed function executes through the existing trusted
   `validation/function_host.cpp` with a function-specific typed scenario.
3. Pointer roles are normalised; the memory and register-role effects are
   compared; the result is retained.

This is a development diagnostic. The trusted host and comparison constants are
consumed read-only and the frozen qualification corpus is unchanged.

## Function adapters

| Function | Typed adapter | Role normalisation |
| --- | --- | --- |
| `gfx_set_constant_buffer` | `scenario_protocol` from `validation.function_compare` | The handle region yields the context address; the context region yields the pre-state; the buffer region yields its first dword; the stored pointer is compared as the buffer role, not an absolute address. |
| `gfx_force_wireframe` | `force_wireframe_protocol` | The object region at `RDI` is the observed object; `RSI` is the stored value. |

The comparison covers the declared memory changes (the common context region
with the stored-pointer field normalised), `RAX` as the returned-context role,
the handle/buffer preservation roles, and the original `RBP` preservation. The
C++ candidate does not expose its own `RBP` value, so that specific register is
not compared on the candidate side.

## Retained results

| Function | Differential | SHA-256 |
| --- | --- | --- |
| `gfx_set_constant_buffer` | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxSetConstantBuffer/differential-20261204-gfx_set_constant_buffer/differential.json` | `173d90c3fa84032d9a6c1d996bae2b2103e0ad05c14690c67544657013c61d71` |
| `gfx_force_wireframe` | `$EU4_EVIDENCE_ROOT/research/g2/functions/_GfxForceWireframe/differential-20261204-gfx_force_wireframe/differential.json` | `b3d82adebd55b8a1d15d11da06dba11af612ad056602921f320c7ad91dc92c45` |

Both report `agree` with zero failures. A deliberately altered candidate
observation (word count 9 instead of 4) is falsified by the unit control.

## Limitations

- Two functions are wired. A new function needs a small typed adapter here and
  the matching trusted-host case; it must not require a new harness.
- The candidate-side `RBP` is not observable through the C++ host; the original
  `RBP` preservation is checked.
- Emulated-original plus candidate execution is not native/live evidence and not
  independent qualification.


## Authentic original-side reference (Phase B)

An admitted authentic original-function observation may replace the emulated
original for the same experiment. The observation's entry registers and
entry-pinned memory regions are the original authority; the existing
function-specific role adapters, trusted host and comparator are reused. The
result records the evidence tier (`authentic-original` versus
`emulated-original`), the observation artifact and, when a declared register or
memory effect is absent, an explicit `incomplete` classification with the
additional observation required rather than substituted emulator defaults. The
trace request carries a 1-based invocation selector and a bounded count so a
later authentic invocation can be used for repeatability. Development evidence,
not qualification until deterministic acceptance and independent qualification.


## Authentic live acceptance (2026-12-04)

Two distinct operator-authorized authentic `_GfxSetConstantBuffer` invocations
were captured through the shared owner (caller `CEU3Graphics::ShowBasicLoadText`):
`research/native-b5-20261204` (invocation 1) and
`research/native-b5-inv2-20261204` (invocation 2), each with a different context
and buffer but the same observed effects (word count 4, stored buffer pointer,
dirty byte 1, RAX = context, RBP preserved). Both invocations returned normally
on the same thread with `exit_rsp = entry_rsp + 8`; the `EU4 Test` display window
recorded on-display geometry and the settings were restored.

The authentic differential against the reconstructed candidate host returned
`agree` (`complete`) for both invocations. The observed live input layout
differs from the emulated experiment: the RDI is the context base itself, so the
handle eight-byte region aliases the context's first eight bytes; the authentic
translation and the role adapter now handle that aliasing without fabricating a
pointer. A deliberate temporary candidate defect (word count +1) produced
`differ` with `the candidate context differs at 0xc8 (0x05 vs 0x04)`; the correct
implementation was restored and rebuilt and the comparison returned to `agree`.
Development acceptance evidence; not independent qualification.
