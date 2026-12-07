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
