# `_GfxSetVertexBuffers`

entry_rva: `0x00000000015ebf41`
name: `_GfxSetVertexBuffers`
instruction_count: 125
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

Recovered from the pinned image bytes (SHA-256 `b3d38876…141d`), not from the
inferred decompiler signature. System V x86-64, six argument positions; the
function reads all six.

| Register | Width | Role |
| --- | --- | --- |
| `RDI` | 64 | handle: `master = *RDI`. The engine passes the master object, whose first field is its self-pointer, so `RDI == master == *RDI` in the authentic path. |
| `ESI` | 32, signed | number of buffers. Stored as a dword at entry (`0x15ebf64`) and compared against zero (`0x15ebfae`); a nonzero negative value is not caught and produces a huge loop extent. |
| `RDX` | 64 | pointer to the buffer-pointer array (`void *buffers[]`), indexed `[RDX + 8*i]`. |
| `ECX` | 32 | starting vertex slot, zero-extended (`0x15ebf5d`), incremented per input. |
| `R8` | 64 | optional per-input byte-offset array (`uint32_t[]`), indexed `[R8 + 4*i]`; null means zero. |
| `R9` | 64 | optional per-input stride array (`uint32_t[]`), indexed `[R9 + 4*i]`; null means the buffer header's first dword. |

The authentic loading-screen invocation (`dsh-trace-jdhry6u6`, caller
`CEU3Graphics::ShowBasicLoadText`, return `0x0edfc83`) records
`rsi = 1`, a non-null `rdx` pointer-array address, `rcx = 0`, `r8 = 0`,
`r9 = 0`. The register-only observation does **not** capture the array element
at `[rdx]`, so the bound buffer header is not an authentic input. Null optional
arrays imply offset 0 and the header-derived stride; the start slot is 0.

Return register: the body leaves incidental values in `RAX` (`[master+0x70]`,
the last header count or stride) and restores the callee-saved registers. No
audited caller consumes it; it is a recorded outcome, not a declared return.

## Behavior, from the instructions

Entry (`0x15ebf41`–`0x15ebfac`) — current-shader attribute-array disable:

1. `r14 = [master + 0x70]` (current shader header). If null, skip.
2. `n = [r14 + 0x18]` (attribute-record count). If `n <= 0`, skip.
3. `records = [r14 + 0x10]`; for record index `i = n-1 … 0`, call
   `glewDisableVertexAttribArrayARB([records + 0x0c + 0x28*i])` through the
   GLEW pointer at `0x102253678`. The walk is backwards, record stride `0x28`,
   location field at `+0x0c`.

Binding loop (`0x15ebfae`–`0x15ec103`), one iteration per input:

1. `buffer = buffers[i]`.
2. If `buffer == nullptr`: log once (static `bOutputError`), store nothing, and
   **still advance the slot**. This is the only log in the body; the
   reconstruction intentionally omits it because no consequential effect is
   established.
3. `offset = offsets != nullptr ? offsets[i] : 0`.
4. If `[buffer + 0x08] == 0` (an unallocated GL buffer name): store nothing and
   advance the slot. This is a GL identity rule, not a general "invalid
   resource" rule.
5. `stride = strides != nullptr ? strides[i] : [buffer + 0x00]`.
6. Store, in this order:
   - `[master + 0x130 + 8*slot] = buffer`
   - `[master + 0x150 + 4*slot] = offset`
   - `[master + 0x160 + 4*slot] = stride`
7. If `slot == 0`: `[master + 0x64] = [buffer + 0x04]` (vertex count) and
   `[master + 0x6c] = stride` (selected stride).

Exit (`0x15ec103`): `[master + 0x170] = 1` **unconditionally**, including a
zero-count call and every refusal-free path, then return.

Consequences established by the instruction listing:

- The offset and stride arrays are indexed by **input position**, not by master
  slot.
- Unchanged slots are untouched; only the four-slot master arrays are written.
- The slot-0 count and selected-stride writes happen only when `slot == 0`, and
  only when that input actually stores a binding. A null or zero-name input at
  position 0 leaves `+0x64`/`+0x6c` unchanged.
- A null or zero-name input still consumes its slot.
- A zero-count call performs no vertex-slot stores and sets `+0x170`; it does
  **not** suppress the current-shader attribute-disable walk, which the
  original performs before the count is examined and the G replacement
  reproduces.
- The body performs no bounds check on `first_slot + count`; the master layout
  has four slots (`0x130`/`0x150`/`0x160` arrays of 4 × 8/4/4 bytes ending at
  `0x170`). The reconstruction admits a zero count with any start slot: the
  original performs no slot stores and sets `+0x170`, after the applicable
  current-shader attribute-disable walk. A nonzero count requires
  `first_slot + count <= 4`; both live adapters and the shared owner use the
  same predicate and refuse outside it before any write.

## Buffer header

Both backends use the engine's 12-byte vertex-buffer header:

| Offset | Width | Meaning |
| --- | --- | --- |
| `+0x00` | 32 | stride |
| `+0x04` | 32 | vertex count |
| `+0x08` | 32 | backend-specific identity |

Original: `+0x08` is the GL buffer name and zero is not an allocated buffer.
Exclusive Metal: `+0x08` is the canonical `MTLBuffer` table index and **index
zero is valid**. The reconstruction therefore never applies the original GL
zero-name skip on Metal; the Metal adapter's buffer registry
(`eu4_live_metal_lookup_buffer`) is the identity authority.

## GL effects

The only original GL calls are the backwards
`glDisableVertexAttribArrayARB` walk over the current shader's attribute
records. The body binds no GL buffer, uploads no data and submits no draw.
`_GfxSetVertexBuffers` does not make GL array-buffer binding current; the draw
helper (`0x15ea970`) performs `glBindBuffer`/`glVertexAttribPointer` later.

The reconstructed G replacement performs the walk before the shared state
mutation, matching the original order, and uses `glDisableVertexAttribArrayARB`
(the entry name the original GLEW pointer resolves). Whether a shader is bound
at `master + 0x70` during the authentic loading-screen invocation is not
observed by `dsh-trace-jdhry6u6` (only `rdi`–`r9` and the caller frame were
captured); the implementation is faithful for both null and non-null shader
state and does not assume either. The GL effect is statically verified only and
is not independently qualified until the authorized G observation.

The reconstructed Metal replacement performs no GL work: the Metal binding
model has no per-attribute array state, and the shared dirty byte `+0x170` is
the state the reconstructed draw seam consumes.

## Authentic original observation (2026-12-12)

Acquisition `dsh-trace-ri1bvjn5`, invocation 1 of `_GfxSetVertexBuffers`,
caller/return `CEU3Graphics::ShowBasicLoadText` / `0xedfc83`, image base
`0x100000000`, executable `b3d38876…141d`. Retained identities:
`native/observation.json` SHA-256 `c036359a…64e7b`, request `7c52b0ad…6484`,
lifecycle `0c973001…24e0`, restoration `985f7ddc…826c`.

Selectors: `handle=rdi:0:8`, `master=rdi:0x64:0x10d:indirect`,
`buffer_element=rdx:0:8`, `buffer_header=rdx:0:12:indirect`. The observer
resolved the entry addresses and retained them at return; no observer change
was used.

| Observation | Value |
| --- | --- |
| `rdi` / handle / `*handle` | `0x7fc8d943efa0` (self-pointer) |
| `rsi`, `rcx`, `r8`, `r9` | `1`, `0`, `0`, `0` |
| buffer element `[rdx]` | `0x60000367ccf0` (equal to the header address) |
| header stride / count / GL name | `24` / `4` / `3` |
| master `+0x64` pre → post | `0` → `4` |
| master `+0x6c` pre → post | `0` → `24` |
| master `+0x70` pre/post | `0` (no current shader) |
| slot 0 pointer / offset / stride | `0x60000367ccf0` / `0` / `24` |
| other slots | unchanged (all zero) |
| master `+0x170` pre → post | `0` → `1` |

Only the expected master bytes changed: `+0x64`, `+0x6c`, the slot-0 pointer
at `+0x130`, the slot-0 stride at `+0x160` and the dirty byte at `+0x170`.
The slot-0 offset store wrote zero to an already-zero field. The shared
reconstruction matches this invocation exactly.

**Consequential finding.** The current shader pointer at `master + 0x70` is
**null** before and after the call, so the original did **not** execute the
attribute-disable walk for this loading-screen invocation. The G-specific GL
effect is not exercised by the selected domain, and nested shader-record
observation is not needed to explain this call. The GL name at header `+0x08`
is `3` (nonzero), so the binding was not skipped. The G replacement remains a
statically faithful implementation for a bound shader but is unexercised here;
it is not installed by the GL library. Metal's canonical-index-zero rule is a
backend identity rule and is not compared to this GL name.

**Operational note.** `settings.txt` was absent before the session. A trashed
copy (`SHA-256 95eebb64…162e5`) was staged so the qualified procedure could
find it; the procedure did not rewrite it because the file uses the
`graphics=` newline-brace form, the game used its GOG user directory (the
procedure created and removed that file), and the staged file was removed
afterward to restore the pre-session absence. Window isolation was verified by
the probe: containment, display, foreground, geometry and one-window checks all
true, window at `[1755,27,1728,1117]` on display 6, `frontmost_is_target:
false`.

The earlier fullscreen-draw record (`0xed7b8b`, count 1, start slot 0, both
arrays null) has the same argument shape but a different buffer and unknown
shader state; equality is not assumed across callers.

## Reconstruction ownership

| Responsibility | Owner |
| --- | --- |
| ABI and master-state semantics | `renderer/engine/gfx_set_vertex_buffers.{hpp,cpp}` (`gfx_set_vertex_buffers`) |
| G live replacement, GL array disable | `renderer/live/eu4_gl_live.cpp` |
| M live replacement, registry validation | `renderer/live/eu4_metal_live.mm` |
| Existing master layout constants | `renderer/engine/gfx_draw.hpp` (reused unchanged) |
| Downstream consumption | existing `gfx_draw_prepare()` / `gfx_draw_commit_state()` |

The supported domain is the four-slot master, `first_slot + count <= 4`,
`count >= 0`, readable buffer headers and optional arrays, and (Metal) buffers
registered by the reconstructed creation path. Negative counts, out-of-range
slots, unreadable inputs and unregistered Metal identities are refused, not
silently accepted. Undefined buffer contents remain undefined: binding a
buffer created from a null payload does not establish its contents.

## Remaining uncertainties

- The loading-screen invocation has a null current shader (observed); other
  invocations, including the fullscreen-draw caller, remain unobserved for
  shader state.
- The authentic Metal continuation past this setter is unrun; the expected
  next guard is `_GfxSetPrimitiveType` (`0x15ea76f`), not assumed.
- The trusted Metal trace admission still names only
  `_GfxCreateDepthStencilState`; observing this replacement after the clear
  needs an approved minimal extension of the existing after-clear route.
- The reconstructed GL library installs only the previously qualified
  depth-state replacement. This setter entry is retained as candidate
  functionality but is not installed until the approved trace extension
  selects it explicitly.
- The existing 14-case qualification corpus does not include this setter; a
  passing corpus is not independent qualification of it.

## Next authentic observation (proposed, not run)

The retained `dsh-trace-jdhry6u6` record captured only `rdi`–`r9` and the
caller frame. It does not show the buffer-array element, the buffer header, the
master pre/post-state, the current shader or the GL effect. The proposed
original-only experiment uses the existing `tools.trace` route with **no
maintained observer change**.

### Existing selector semantics (verified in `tools/trace/function_trace.py`)

- Form: `NAME=SOURCE:OFFSET:SIZE[:indirect]`, optional `@exit` phase, size
  `1..0x100000`. `SOURCE` is a register name.
- `indirect` dereferences the register value once, then adds `OFFSET`; the
  region is read at that address. One dereference level only.
- **Entry-resolved addresses are retained.** `_capture()` resolves every
  non-`@exit` selector at entry, copies `entry_addresses` into
  `exit_addresses`, and re-resolves only explicit `@exit` selectors after
  `StepOut()`. A clobbered `RDI`/`RDX` therefore does not prevent pre/post
  observation, and the admission check that the entry/exit addresses match is
  consistent with this implementation. No new selector mode is required.

### Original (`gl`) observation configuration

Registers: `rdi rsi rdx rcx r8 r9 rax rsp rbp`.

```json
{
  "function": "_GfxSetVertexBuffers",
  "rva": "0x15ebf41",
  "mode": "gl",
  "registers": ["rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rsp", "rbp"],
  "memory": [
    "handle=rdi:0:8",
    "master=rdi:0x64:0x10d:indirect",
    "buffer_element=rdx:0:8",
    "buffer_header=rdx:0:12:indirect"
  ],
  "invocation": 1,
  "count": 1
}
```

| Selector | Form | Establishes |
| --- | --- | --- |
| `handle` | `rdi:0:8` (no indirection) | master pointer stored at the engine handle |
| `master` | `rdi:0x64:0x10d:indirect` | slot-0 count, selected stride, shader pointer (`+0x70`), target, four slot/offset/stride arrays and the dirty byte, before and after |
| `buffer_element` | `rdx:0:8` (no indirection) | the actual pointer-array element |
| `buffer_header` | `rdx:0:12:indirect` | header stride, vertex count and original GL name |

`0x10d` starting at `+0x64` covers through `+0x170` inclusive. The retained
invocation is ordinal 1 in `native/request.json`, with caller/return
`0xedfc83`; confirm both from the acquisition rather than the ordinal alone.

If the buffer-array element is null, the mandatory `buffer_header` region is
not readable and admission may refuse the acquisition. A null element is itself
meaningful: repeat the observation without the header selector rather than
modifying the trusted observer.

### Conditional shader research (deferred)

The master dump shows the current shader pointer at `+0x70`. The nested shader
header (`*(master+0x70)`, then `+0x10`/`+0x18`) and its record array need more
than the single dereference the selector supports, and repeating `:indirect`
does not express the intermediate field offset. Do not implement chained
pointer support speculatively: if `[master+0x70] == 0`, no attribute-disable
walk occurs and the GL-specific domain may be narrower than implemented. If it
is non-null, first establish whether its attribute count is positive and
whether consequential GL effects occur; only then propose the smallest
additional mechanism with a concrete justification and estimated cost.

### Decision the observation settles

- If `[master+0x70] == 0`, no attribute-disable walk occurs and the
  GL-specific implementation is not required for the loading-screen domain;
  reassess the admitted scope before activation.
- If non-null with records, the walk executes; retain the G implementation and
  specify the applicable effect observation.
- In either case the header, master pre/post-state and registers settle the
  shared CPU contract and allow the O/G/M comparison to be specified.

No launch is authorized by this proposal, and it adds no maintained LOC.
