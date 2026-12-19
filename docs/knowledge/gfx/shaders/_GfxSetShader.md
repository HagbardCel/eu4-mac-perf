# `_GfxSetShader`

entry_rva: `0x00000000015ebbb0`
name: `_GfxSetShader`
instruction_count: 47
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::SetAll`.
Indirect call instructions in the body: 1. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 47 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `indirect` at instruction `0x00000000015ebc03`. Non-logging calls, in first-seen order: `indirect`, `SShaderOpenGL::SetAll`.
- `static-verified` (`0x15ebbb0`, Ghidra pseudocode): the context pointer is `master = *ctx` (`*param_1`); the current shader pointer is `master + 0x70`. The recovered control flow distinguishes four cases:

| Input condition | Original behaviour |
| --- | --- |
| New shader is null | Immediate return; current shader, dirty flags and `SetAll` are untouched. |
| New shader equals current shader (`master + 0x70`) | No operation; no `SetAll`, no pointer store and no dirty-flag update. |
| Current shader is null, new shader non-null | No old-shader disable walk; call `SShaderOpenGL::SetAll(new)`, store `new` at `master + 0x70`, and write `1` to dirty bytes `master + 0x128` and `master + 0x170`. |
| Both pointers non-null and different | When the old shader's count at `old + 0x18` is positive, walk its attrib array pointer at `old + 0x10` in reverse index order (falling from `count-1` to `0`) for entries of stride `0x28` and disable the GL vertex attrib array id at entry offset `+0x0c`; then call `SShaderOpenGL::SetAll(new)`, store `new` at `master + 0x70`, and write `1` to `master + 0x128` and `master + 0x170`. |

- `static-verified` (`SShaderOpenGL::SetAll`, entry `0x15ebc40`, 0x15ebc40..0x15ebca5): if either dword at `this + 4` or `this + 8` is zero, return immediately. Otherwise call `glewUseProgramObjectARB(*(this + 0))`, then for `i = 0..15` call `glewUniform1i(*(int *)(this + 0x34 + 4*i), i)`, and finally call `glewUniform1i(*(int *)(this + 0x74), 15)`. The target disassembly at `0x15ebc86..0x15ebc99` shows the final operation is a real tail call (`jmpq *%rax`) to the `glewUniform1i` pointer. The decompiler warning at `0x1015ebc99` describes that indirect tail jump as an indirect jump/call; it is not an extra unknown branch, and the 16-entry loop plus the `+0x74` sampler operation is the complete verified body.
- `inferred`: which branches run in a real frame, and which callers depend on the return register, are not established by the static body.

## Live migration status (2026-12-19)

The [integrated renderer](../../../status.md#migration-orientation) stops at
this guard. In the separate `472d4759` candidate, the invocation-1 O/G, G/M
and direct O/M comparisons agreed on the observed null-to-new CPU effects.
They leave old-shader cleanup, subsequent draw behavior and independent
qualification open. The master anisotropy value already differed at entry.
See the [corresponding observations](../init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19)
before interpreting a later texture-binding difference.

## Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d`. The admitted acquisitions identify the observed artifacts.
Source-to-binary associations were unverified and several acquisitions used a
dirty worktree. The current integrated frontier is recorded in
[status](../../../status.md#migration-orientation).

The earlier unmerged candidate (not present in this worktree) replaced this function in both live libraries:
`eu4_gl_live_set_shader` (`gl-live`, site `shader`) and
`eu4_metal_live_set_shader` (`metal-live`, prepared association
`e3b-consolidated-association`). The Metal settings walk now reports
anisotropy capability `16` (within `MTLSamplerDescriptor.maxAnisotropy`), so
the configured limit clamps to the same `4` in O, G and M. See the
[settings notes](../init/_GfxGetGraphicsSettings.md#anisotropy-across-initialization-and-texture-binding-2026-12-19).

Loading-screen invocation-1 observations at HEAD `0309cb67`: O
`dsh-trace-byevv23y` (`gl`), G `dsh-trace-d99itss7` (`gl-live`, artifact
SHA-256 `3dc0c779299aa9eb6605f18d0bb8b5178a37cb646689551d29d2057cd575586c`),
M `dsh-trace-ap2qvy07` (`metal-live`, artifact SHA-256
`6eddd0cd1f77d64be5b06441cec32015c7ee816562aa80c5caeecd726338dbcc`).
`eu4_live_compare` reports `exact` for O/G, G/M and O/M with no
`input_differences`. The comparisons cover the observed null-to-new-shader
master store, both dirty bytes, shader-header stages/count preservation and
the absence of unexpected master changes. The G/M reacquisitions followed a
test-only edit in `tests/test_trace.py` (worktree dirty, artifact hashes match
the clean build). Exclusive Metal capture `dsh-metal-vc7d00k3` continued past
this replacement together with `_GfxSetTextures` and stopped at the next
observed engine boundary `_GfxDraw` (`0x15ea789`, expected unsupported boundary)
with an active Metal context.

The old-shader attribute-disable walk, non-null transitions, draw-time
program use, rendering and independent qualification remain open.

## Installation and callsite facts

- The six entry bytes at `0x15ebbb0` are `55 48 89 e5 41 57` (the maintained `kPrologue6` guard shape).
- The loading-screen call instruction is at `0xedfc96` (return address `0xedfc9b`), immediately after the retained `_GfxSetPrimitiveType` call at `0xedfc8b`.

## Metal implication

The maintained Metal draw encoding re-establishes the vertex bindings required by each drawing operation's own attributes on its render command encoder (`renderer/metal/backend.mm`), and pipelines/vertex descriptors are per-draw. Metal has no persistent OpenGL-style enabled-attribute-array state, so the old-shader attrib-disable walk has no mechanical counterpart in Metal. A Metal implementation must preserve the consequential rendering semantics through native per-draw ownership, not reproduce the GL global-state cleanup. The earlier proposal to refuse transitions between two non-null, different shader pointers was therefore not justified by Metal's binding model; an unchanged pointer must also not update dirty flags. The static findings do not mandate migrating `_GfxSetShader`; the actual next execution boundary is established by authentic continuation. The reconstructed GL path must still reproduce the original effects where that boundary is replaced.
