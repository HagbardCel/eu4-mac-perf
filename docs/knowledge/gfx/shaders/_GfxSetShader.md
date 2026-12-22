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

### Current worktree implementation (candidate edits at `af6a93e`, dirty)

- The shared CPU owner `renderer/engine/gfx_set_shader.{hpp,cpp}` implements the
  full statically recovered transition semantics: null and equal-pointer no-ops,
  reverse old-attribute disable callback, `SetAll` callback, the store at
  `master + 0x70`, and dirty bytes `master + 0x128` / `master + 0x170`.
- The reconstructed OpenGL adapter `eu4_gl_live_set_shader`
  (`EU4_GL_LIVE_SITE=shader`) adds range guards and issues direct GL calls
  (`glDisableVertexAttribArray`, `glUseProgram`, `glUniform1i`) in the verified
  order. The Metal adapter `eu4_metal_live_set_shader` uses the same CPU owner
  with no GL callbacks and keeps exclusive-Metal active-master/adapter checks.
- `validation/function_compare.py` registers `compare_set_shader` for
  `0x15ebbb0`. It normalizes the observed current-shader pointer role, both dirty
  bytes, shader-header preservation and master/input preservation. Shader-header
  stage flags are inputs that legitimately differ between GL and Metal paths
  (O/G `(2, 3)` versus M `(1, 1)`), so each run's preservation is required rather
  than cross-configuration equality.
- Loading-screen invocation 1 at HEAD `af6a93e` (caller return RVA `0xedfc9b`):
  O `dsh-trace-t2s3cpog` (`gl`, artifact clean worktree),
  G `dsh-trace-7fy49ahc` (`gl-live`, artifact SHA-256
  `0a546a140aebac89910e6e0c17f6e40702f95c7fcb034753edee7427d7b2631f`, dirty
  worktree) and M `dsh-trace-kkl7nhpd` (`metal-live`, artifact SHA-256
  `d58f7ba3ba7d9bb550f8b7fb6c693858f8088ee886c198c302c17cb9709f09c7`, dirty
  worktree). `eu4_live_compare` reports `exact` for O/G, G/M and O/M; O/M and
  G/M carry the diagnostic `input_differences: {"master+0xa8": [4, 1]}` (the
  open anisotropy baseline difference, not a shader transition difference).
- Exclusive Metal capture `dsh-metal-78hp_pzm` continued past this replacement
  with an active context (`ops_executed: 1`) and stopped at the next guard
  `_GfxSetTextures` (`0x15ecbf2`, caller `0xedfcc5`).
- Both `eu4-live-host` architectures passed (`253` arm64 / `257` x86_64 checks,
  including the updated `26` replacement / `35` guard site-table counts).

Open: old-shader attribute disable and non-null transitions, null/equal
transition observations beyond invocation 1, whether the trace observer records
the G direct GL calls equivalently, draw-time program use, rendering and
independent qualification.

### Archived Phase 7 candidate evidence (2026-12-19)

The following observations apply to the unmerged Phase 7 candidate retained at
`5ef6735d` (not present in this worktree). In that candidate the Metal settings
walk reported anisotropy capability `16` (within `MTLSamplerDescriptor.maxAnisotropy`),
so the configured limit clamped to the same `4` in O, G and M. Loading-screen
invocation-1 observations at HEAD `0309cb67` were O `dsh-trace-byevv23y` (`gl`),
G `dsh-trace-d99itss7` (`gl-live`, artifact SHA-256
`3dc0c779299aa9eb6605f18d0bb8b5178a37cb646689551d29d2057cd575586c`) and M
`dsh-trace-ap2qvy07` (`metal-live`, artifact SHA-256
`6eddd0cd1f77d64be5b06441cec32015c7ee816562aa80c5caeecd726338dbcc`). Those
comparisons were reported `exact` without `input_differences`, and that
candidate's capture `dsh-metal-vc7d00k3` continued past this replacement and
`_GfxSetTextures` to `_GfxDraw`. The old-shader attribute-disable walk,
non-null transitions, draw-time program use, rendering and independent
qualification remained open there as well.

## Installation and callsite facts

- The six entry bytes at `0x15ebbb0` are `55 48 89 e5 41 57` (the maintained `kPrologue6` guard shape).
- The loading-screen call instruction is at `0xedfc96` (return address `0xedfc9b`), immediately after the retained `_GfxSetPrimitiveType` call at `0xedfc8b`.

## Metal implication

The maintained Metal draw encoding re-establishes the vertex bindings required by each drawing operation's own attributes on its render command encoder (`renderer/metal/backend.mm`), and pipelines/vertex descriptors are per-draw. Metal has no persistent OpenGL-style enabled-attribute-array state, so the old-shader attrib-disable walk has no mechanical counterpart in Metal. A Metal implementation must preserve the consequential rendering semantics through native per-draw ownership, not reproduce the GL global-state cleanup. The earlier proposal to refuse transitions between two non-null, different shader pointers was therefore not justified by Metal's binding model; an unchanged pointer must also not update dirty flags. The static findings do not mandate migrating `_GfxSetShader`; the actual next execution boundary is established by authentic continuation. The reconstructed GL path must still reproduce the original effects where that boundary is replaced.

## CTextSprite target-backed label shader selection (2026-12-22)

`CTextSprite::RenderToContext` directly calls `_GfxSetShader` at `0x1015048a3`
(return caller `0x15048a8`) after `_GfxSetTextures` (`0x10150488c`, caller
`0x1504891`) and immediately before calling `CPrimitivesContainer::Render`,
whose tail-jump reaches `_GfxDraw` at caller `0x15048ba` for the target-backed
Credits/Options labels. Invocation 1 traces: O `dsh-trace-fz2nvb7d` (`gl`),
G `dsh-trace-0nzdkozs` (`gl-live`, artifact `eeef0dd...`,
`build_current: true`) and M `dsh-trace-mai6fg2q` (`metal-live`, artifact
`ead8d394...`, `build_current: true`, ops 40,785, status initialized).
Reviewed comparisons O/G `2b2f5ea1-db64-41cc-b833-b2b24f3061ed`, G/M
`e2aae6db-76d1-45c6-bc6c-799365a3be41` and O/M
`a48f3eb7-0d04-482a-b629-5c9cb83d9d31` are all `exact` for
`shader-selection-state` with no findings, input differences or exclusions.
This settles dependency `2ec731ef-fde9-453c-990e-871786cf900e` under consumer
investigation `58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444`, which remains open at
stage `og` because the `_GfxDraw` entry itself has no traceable direct call
callsite under the 120 s budget.
