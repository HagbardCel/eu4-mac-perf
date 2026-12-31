# `_GfxGetGraphicsSettings`

entry_rva: `0x00000000015ed388`
name: `_GfxGetGraphicsSettings`
instruction_count: 366
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

The fourth System V argument, `rcx`, points to the caller settings object.
The body saves it at RVA `0x15ed39c`. It saves the signed third argument
from `edx` at `0x15ed39f` as the sample-record count. The caller at
`0x14a1a80` passes 15 and does not consume the return register.

## Fields

The [layout](../types.md#settings-object-written-by-_gfxgetgraphicssettings)
lists the scalar writes and record fields. The caller sets its settings
pointer field at `0x14a1a05–0x14a1a0c` to an embedded array at
`CGraphicsSettings+0xfc`. After the call it reads that same array and tests
each record's support byte at `0x14a1a99`.

The loop at `0x15ed713–0x15ed755` skips nonpositive counts. Otherwise it
reads the original array pointer and walks exactly count × `0xc` bytes.
For each record it reads the signed count, advances the eligibility
threshold by one doubling if the count exceeds it (initial threshold 2),
and writes 1 only when the count equals the threshold and does not exceed
the queried GL sample limit. Every other visited record receives 0 in its
support byte. The record pointer, count, order and other bytes are
preserved. The [Metal init specification](../metal-init-interface.md#_gfxgetgraphicssettings)
defines the Metal device check for this in-place operation.

## Anisotropy across initialization and texture binding (2026-12-19)

**Observed.** The following invocation-1 loading-screen traces belong to
the investigation ending at candidate `472d4759` and its retained original
references. Each ID below is relative to `evidence:dsh-trace-`. The six
pre-launch settings backups have the same digest and `maxanisotropy=4`.
This establishes a common configuration on disk. The runtime argument remains unknown.

| Entry | O | G | M | Master dword +0xa8 at entry and exit, O / G / M |
| --- | --- | --- | --- | --- |
| [Shader](../shaders/_GfxSetShader.md) | `byevv23y` | `c5dds69r` | `98fobh77` | 4 / 4 / 1 |
| [Textures](../textures/_GfxSetTextures.md) | `6naxp852` | `1iezmtim` | `qxvyq_d1` | 4 / 4 / 1 |

Decode the little-endian dword at +0x38 in the shader master slice
(base +0x70) or +0x10 in the texture slice (base +0x98). The texture
call's sampler header float at +0x14 is **4.0 / 4.0 / 1.0**, unchanged
across each call. The difference predates the texture setter. Preservation
within a call does not establish equality of its inputs across runs.
The shader differential covered a null-to-new store and associated CPU
effects. The texture contract reported exact O/G but incomparable G/M and
O/M. No draw-time sampler application or independent qualification follows.

**Static producer chain.** Retained pseudocode and targeted disassembly
of the [pinned executable](../../target.json) identify the following path.

1. `_GfxGetGraphicsSettings` writes the capability at output +0x14, initially
   zero and conditionally updated from `glGetFloatv(0x84ff)`. The Metal
   [settings walk](../../../../renderer/live/metal_live_adapter.mm) writes zero.
2. `CGraphicsSettings::Init` calls it at RVA `0x14a1a80`, copies the limit to
   +0xe4 and clamps negative or excessive +0xe8 to the nonnegative limit
   (`0x14a1d01..0x14a1d1b`). `GetAnisotropicFiltering` reads +0xe8 at
   `0x14a2862`.
3. `CGraphics::InitGfx` stores the getter result at argument +0x18
   (`0x149a8f7..0x149a8fc`, call at `0x149ada9`). Original `_GfxInit`
   (`0x15e91e7..0x15e91f5`) and [Metal fill](../../../../renderer/engine/gfx_init_metal.cpp)
   store a nonzero input unchanged and substitute 1 for zero. Metal sampler
   creation uses that master value to bound anisotropy.

**Hypothesis.** Reporting zero capability may clamp the setting before
initialization. This supersedes the zero-argument inference in candidate
`472d4759`. Both 0 and 1 map to 1. Neither the incoming word nor the
absence of intervening writes was observed.

**Later candidate observation.** The Phase 7 candidate retained at
`5ef6735d` reported a Metal capability of `16` at output `+0x14`. In the
subsequent loading-screen observations, `master+0xa8` was 4 and
`sampler+0x14` was 4.0 in all three modes. See the candidate trace identities
in the [shader](../shaders/_GfxSetShader.md#phase-7-candidate-evidence-2026-12-19)
and [texture](../textures/_GfxSetTextures.md#phase-7-candidate-evidence-2026-12-19)
dossiers. The subsequent comparisons resolve the entry mismatch within that
scope. The original queried capability and sampler behavior during drawing
remain open. Keep the configured value and the capability separate.

**Integrated fix (2026-12-19).** `eu4_live_metal_settings_walk` in
`renderer/live/metal_live_adapter.mm` now writes capability `16` at output
`+0x14` when a Metal device is present (matching `MTLSamplerDescriptor.maxAnisotropy`
and covered by `validation/live_host.mm::control_settings_walk`). Live Metal
`_GfxSetTextures` trace `dsh-trace-7zauts_x` (artifact SHA-256
`9dc4ad34462108b317f1114aba14428a6511f632620ba3dc39e3c540217dd853`) now compares
`exact` against both retained O (`dsh-trace-6naxp852`) and G (`dsh-trace-1iezmtim`)
with zero `input_differences` (`master+0xa8 = 4`, `sampler+0x14 = 4.0`).

## Dependencies

Non-logging calls, in first-seen order: `indirect`, `_SDL_WasInit`, `_SDL_InitSubSystem`, `_SDL_GL_SetAttribute`, `_SDL_GL_SetSwapInterval`, `_SDL_GL_SetAttribute`, `_SDL_CreateWindow`, `_SDL_GL_CreateContext`, `_glewInit`, `_glewGetErrorString`, `indirect`, `_glGetFloatv`, `_glGetIntegerv`, `indirect`, `_glGetIntegerv`, `indirect`, `_SDL_GL_DeleteContext`, `_SDL_DestroyWindow`, `_SDL_QuitSubSystem`, `indirect`.
Indirect call instructions in the body: 6. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 366 instructions, static `success`, decompile `success`, in `gfx-batch-00044.zip`. First call in the body is `CLogger::AccessInstance` at instruction `0x00000000015ed3b6`. Non-logging calls, in first-seen order: `indirect`, `_SDL_WasInit`, `_SDL_InitSubSystem`, `_SDL_GL_SetAttribute`, `_SDL_GL_SetSwapInterval`, `_SDL_GL_SetAttribute`, `_SDL_CreateWindow`, `_SDL_GL_CreateContext`, `_glewInit`, `_glewGetErrorString`, `indirect`, `_glGetFloatv`, `_glGetIntegerv`, `indirect`, `_glGetIntegerv`, `indirect`, `_SDL_GL_DeleteContext`, `_SDL_DestroyWindow`, `_SDL_QuitSubSystem`, `indirect`.
- `inferred`: Opens a temporary 128x128 SDL window named as a detection window, creates a GL context, runs glewInit, queries anisotropy and sample limits, writes the fields above on the caller settings object, and logs the max texture size. Skipping the anisotropy query when the GLEW flag is clear is part of this reading. The described path then destroys that window and context. Error paths after the window exists are not shown to take the same cleanup. This is a separate GLEW entry from _GfxInit.
- `unknown`: Runtime reachability of the original branches and any caller outside the audited path remain unverified.

## G host-boundary assessment (Window 18, 2026-12-29)

- **Decision: retain original in G; Metal host probe in M.** The function is
  an initialization/settings discovery probe that creates its own temporary
  hidden SDL OpenGL window/context (`SDL_WasInit/InitSubSystem`, GL attributes,
  `SDL_CreateWindow` 128×128 hidden+OpenGL, `SDL_GL_CreateContext`), runs
  `glewInit`, queries `GL_MAX_TEXTURE_MAX_ANISOTROPY_EXT` and max samples
  (`0x84ff`, `0x8d57`), writes the settings record fields (`+0x10=1`,
  `+0x18=0x30000000300`, `+0x20=0x400`, `+0x14=anisotropy`, record support
  bytes at array `+0x8` with the threshold doubling loop), then deletes the
  temporary context/window and logs. In reconstructed GL (G), the original
  host bootstrap still creates the real SDL/GL context, so duplicating this
  probe in G would add a second temporary window/context/GLEW path and
  duplicate the GL host bootstrap that G deliberately does not own; the
  original function therefore remains unpatched in G. In Metal (M), the
  wrapper `eu4_live_metal_settings_walk` replaces the GLEW/GL probe with a
  Metal device check (`+0x14=16` when a Metal device is present, fixed
  record fields/walk unchanged) without creating any GL context. This is the
  semantic boundary: settings probe/context discovery is backend-host-owned;
  the backend-independent CPU walk is preserved. No direct O/G live contract
  is claimed for this entry because G intentionally executes the original
  probe; any future G reconstruction would require a dedicated observation
  and negative control.
