# `_GfxShutdown`

entry_rva: `0x00000000015ea42c`
name: `_GfxShutdown`
instruction_count: 16
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `_SDL_GL_DeleteContext`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 16 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `_SDL_GL_DeleteContext` at instruction `0x00000000015ea43c`. Non-logging calls, in first-seen order: `_SDL_GL_DeleteContext`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: Deletes the GL context stored at master+0x180, deletes the master allocation, and clears gMasterContext.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## G reconstruction and O/G status (Window 18, 2026-12-29)

- **Static ABI (`static-verified`):** entry `0x15ea42c`, prologue
  `55 48 89 e5 53`, 16 instructions. RDI is the master pointer; the body calls
  `SDL_GL_DeleteContext(*(master+0x180))`, calls `operator delete(master)` if
  non-null, then writes zero qword to the global `gMasterContext` at RVA
  `0x2238570`. No defined return value.
- **G reconstruction:** registered site `shutdown` (`_GfxShutdown`,
  `eu4_gl_live_shutdown`) guards the image base and master extent `0x188`,
  resolves `SDL_GL_DeleteContext` via `dlsym(RTLD_DEFAULT, ...)`, deletes the
  context, `operator delete`s the master, and clears image base + `0x2238570`.
- **O/G status / limits (`deferred`):** O trace `dsh-trace-wu5i62jl` for
  `_GfxShutdown` at invocation 1 returned status `no-invocation` within the
  bounded startup trace window; its only static caller `CGraphics::~CGraphics`
  (callsite `0x149b835`) is not reached before the observation window ends.
  However the reconstructed path calls the original SDL context-delete behavior
  before freeing the master and clearing the original global, matching the
  static side-effect order. There is no direct O/G live comparison or negative
  control yet; G/M and O/M correspondence remains pending.
- **Window 19 reachability assessment (2026-12-29):** `_GfxShutdown` remains
  reachable only from `CGraphics::~CGraphics` (`0x149b835`) during application
  teardown. The bounded no-input trace launch does not terminate the game via
  that destructor before its observation window closes, so the invocation
  remains `no-invocation`; no permitted selector changes that lifetime. The
  static side-effect order (delete GL context, delete master, clear
  `gMasterContext`) remains the only evidence, and direct O/G/M correspondence
  is not claimed.
