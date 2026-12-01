# `_GfxSetConstantBuffer` — direct-caller slot census

Static census of the pinned GOG x86-64 executable
(`eu4-gog-macos-1.37.5-x86_64`, binary SHA-256
`b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d`). It answers the
open canonical question "slot use beyond 0–5 remains open"
([renderer index](../../../../../eu4-mac-perf-redevelopment/docs/knowledge/renderer/README.md#initial-function-entries),
[static contract](../../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxSetConstantBuffer/contract.md)).

## Question and hypothesis

The static contract established that `_GfxSetConstantBuffer` (RVA `0x15ec36a`)
takes the context handle in `RDI`, the buffer pointer in `RSI`, the slot in
`ECX`, and the word count in `R9D`, and indexes `ctx + 0xc8 + 16 × slot` /
`ctx + 0xd0 + 16 × slot` without a bounds check. The reconstruction and the
414-input P-code differential cover slots 0–5 because slots 3–5 and zero input
were absent from the recorded original certificate.

**Hypothesis (falsifiable):** every direct caller in this executable passes a
constant slot below 4, so slots 4 and 5 are never exercised by EU4's own direct
call sites.

**Prediction:** all recovered `ECX` arguments at the 62 direct call sites fall
in `{0, 1, 2, 3}`.

## Method

1. `call_edges` in the pinned static corpus
   (`.local/eu4/<sha>/exports/auto-v1-20261013/index.sqlite`) lists **62 direct
   internal `call` edges** from **39 distinct functions** to callee RVA
   `0x15ec36a`.
2. The stored Ghidra pseudocode for each caller gives a six-argument prototype
   `_GfxSetConstantBuffer(handle, buffer, rdx, ecx, r8, r9d)`. The mapping was
   not assumed: it was spot-checked against instruction bytes read from the
   pinned executable with `reverse_engineering.macho_rva.MachOMapper` at three
   call sites, and the register order matched in every case.
3. Arguments were split at top-level commas (nested casts preserved). Four call
   expressions recover fewer than six parameters because Ghidra elides trailing
   unused arguments; for those the slot is still the fourth positional, which is
   present.

Reproduce (offline, no EU4 launch):

```sh
python3.14 - <<'PY'
import sqlite3, re, collections
db = ".local/eu4/b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d/exports/auto-v1-20261013/index.sqlite"
c = sqlite3.connect(db)
edges = c.execute("select caller_rva, callsite_rva from call_edges where callee_internal_rva=?",
                  ("0x00000000015ec36a",)).fetchall()
pcs = dict(c.execute("select entry_rva, body from pseudocode"))
def split(s):
    out, depth, cur = [], 0, ""
    for ch in s:
        depth += ch == "("; depth -= ch == ")"
        if ch == "," and depth == 0: out.append(cur); cur = ""
        else: cur += ch
    out.append(cur); return [x.strip() for x in out]
pat = re.compile(r"_GfxSetConstantBuffer\s*\((.*?)\)\s*;", re.S)
slots = collections.Counter()
for f in {e[0] for e in edges}:
    for m in pat.finditer(pcs.get(f, "")):
        args = split(m.group(1))
        if len(args) >= 4: slots[args[3]] += 1
print(len(edges), dict(slots))
PY
```

Observed: `62 {'0': 35, '1': 17, '2': 8, '3': 2}`.

Byte-level spot checks (image base `0x100000000`):

| Callsite RVA | Instructions before `call` | Decompiled `ECX` |
| --- | --- | --- |
| `0xec9fc8` | `movl $2,%edx; xor %ecx,%ecx; xor %r8d,%r8d; movl $0xffffffff,%r9d` | `0` |
| `0x10d51f6` | `movl $3,%edx; movl $1,%ecx; movl $0x20,%r8d; movl $0xffffffff,%r9d` | `1` |
| `0x10d52bf` | `movl $3,%edx; movl $2,%ecx; movl $0x30,%r8d; movl $0xffffffff,%r9d` | `2` |

## Result

The hypothesis is **supported**: across all 62 direct internal call sites the
slot register holds a compile-time constant in `{0, 1, 2, 3}`. Slots 4 and 5
have no direct caller in this executable. Two further static facts fall out of
the same census and were not previously recorded:

- The third integer argument (`RDX`) is also always a small constant
  (`3` × 36, `2` × 18, `1` × 3; one site passes a local variable). It is not
  read by the documented 75-byte body, so it is either a dead caller-side
  argument or evidence that the body has an undocumented use of `RDX`. The body audit below resolves the distinction.
- `R8` carries byte sizes that are mostly multiples of four
  (`0x10` × 2, `0x1c` × 2, `0x20` × 10, `0x24` × 1, `0x28` × 2, `0x30` × 3,
  `0` × 33, `7` × 1) and `R9D` is the `-1` "length from buffer" sentinel in 54
  of 58 fully recovered sites. Both are consistent with the documented
  `-1`/`(n+3)/4` word-count logic and add no new slot behavior.

## Evidence strength

Static-only, decompiler-attributed with three independent byte-level
confirmations of the argument mapping. The population is complete for *direct*
internal call edges in the pinned binary. No dynamic observation, no emulated
or recorded original execution, and no Metal comparison is involved, so this is
**not** a qualification of any runtime slot usage.

## Limitations

- Indirect calls (`jmp *`, virtual dispatch, function-pointer tables) are not in
  `call_edges`; a caller reached only that way would be missed.
- The four elided-parameter sites rely on positional order rather than six
  recovered arguments.
- "Slot never exceeds 3" is a property of *these call sites*. It does not
  establish that slots 4–5 are unreachable at runtime through corrupted or
  computed input, and the function has no bounds check.
- The corpus revision is `auto-v1-20261013`; a different import could change
  pseudocode argument attribution (not the instruction bytes).

## Body register-read resolution: the third argument is dead at entry

The pinned 75-byte body was extracted from
`/Applications/EuropaUniversalisIV/eu4.app/Contents/MacOS/eu4` with
`MachOMapper` at image base `0x100000000`. Its SHA-256 is
`8e5f94bf3f132cbf17397928c72df44b7fb6d24bcc95575702c457fb48e32943`, which
matches the `_GfxSetConstantBuffer` code window in
[`reverse_engineering/target.json`](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/reverse_engineering/target.json),
so these are the pinned bytes. An independent `llvm-objdump` decode (a different
decoder from the one that produced the corpus) yields the same 21 instructions
tiling `0x15ec36a`–`0x15ec3b5`, with exactly two reads of `EDX`:

- `0x15ec379` `LEA EDX,[R9+0x3]` — **writes** the dividend;
- `0x15ec381` `TEST EDX,EDX` — reads it, data-dependent on the write;
- `0x15ec383` `CMOVNS R9D,EDX` — reads it, on the same branch.

`0x15ec38d` (the `R9D == -1` target) is reached by a jump from `0x15ec377`
that skips all three instructions. No path reads `RDX` before a write: the
incoming third argument cannot influence the control flow, the word count, the
stored pointer or the dirty byte for **any** input. `RDX` is a compiler scratch
register for the signed divide-by-four-toward-zero idiom, not an input.

This resolves the census question in the negative. The reconstruction's
`unused3`/`unused5` ABI shim is faithful at the observable level and the
word-count arithmetic is unchanged. What remains open is only the *source-level*
interface: whether the prototype declares a parameter that this body never
reads (the call sites pass a vestigial `1`–`3`), and why those values are
constant. That question is caller-side; it cannot change this function's
declared outputs and does not affect the documented slot range or the
"slots 0–5" differential boundary (which the instruction bytes do not limit:
the body performs no bounds check).

**Evidence strength.** Static-only, on the pinned bytes, with two independent
decoders agreeing and a verified window hash. No dynamic execution and no
original-runtime observation is involved.

**Limitations.** The proof covers this 75-byte body only; it does not establish
that no other inlined or variant copy of the setter exists elsewhere, and it
cannot recover the caller-side meaning of `RDX`.

**Next question.** Do the caller-side `1`–`3` values select different inlined
setter variants or feed a later call (for example a shader-stage argument)?
Answering it needs a bounded caller dataflow audit at a few recovered sites and
still cannot alter this function's contract.

## Return-register audit of 62 direct-call windows

**Question.** `RAX` holds `ctx` at `RET` (see the [ABI](../../../../../eu4-mac-perf-redevelopment/docs/knowledge/functions/_GfxSetConstantBuffer/contract.md#abi)). Does
any of the 62 direct call sites read that post-call `RAX` before it is
overwritten, i.e. does direct-caller behaviour constrain the real return type?

**Hypothesis (falsifiable).** No direct internal call site observes the
post-call `RAX`.

**Prediction.** On every one of the 62 edges the fall-through code after `CALL`
contains a write to `RAX`/`EAX`/`AL`, or a call that clobbers `RAX`, before any
read of it; and no call expression is captured as an assigned value in the
stored pseudocode.

**Method.** Static, offline. The pinned executable was re-hashed in this round
(`b3d38876…`, matches `reverse_engineering/target.json`). The retained
prior-round audit (`.local/abi-audit/audit.py`, explicit-operand window 64 B;
`.local/abi-audit/liveness.py`, kill window 160 B) disassembled every direct
edge with `llvm-objdump` and classified the first explicit access to `RAX`, the
first kill (a write or a `call`), and their order. The pseudocode side counts
`_GfxSetConstantBuffer(` occurrences per caller, compares them with that
caller's edge count, and flags an occurrence used as an assignment right-hand
side.

**Result.** No consumer of the setter’s returned register value was
identified in the 62 audited fall-through windows. Counts match this census's 62 edges in 39 callers, and the
pseudocode scan reports 0 occurrence/edge mismatches and 0 assigned
occurrences.

| First explicit `RAX` operand ≤64 B | First kill ≤160 B | Sites |
| --- | --- | --- |
| write | write | 22 |
| write | call clobber | 9 |
| none | call clobber | 22 |
| none | write | 1 |
| read | call clobber before the read | 8 |

All eight explicit reads follow an intervening call that may clobber `RAX`. Each was
re-disassembled from the pinned binary in this round:

| Site | Intervening callee | First read |
| --- | --- | --- |
| `0xe1157a` | `CBitmapFont::GetFontTexture` | `movl %eax,%esi` (argument to `GetTexture`) |
| `0xed7d43` | `_GfxGetRenderType` | `cmpl $0x4,%eax` |
| `0x10c933c` | `CPdxMapSkyLayer::DrawSky` | `pushq %rax` (tail-call argument) |
| `0x10d51f6` | `CTiming::GetInstance` | `movq %rax,%rdi` |
| `0x146ea1c` | `_GfxIsOpenGL` | `testb %al,%al` |
| `0x1487e8d` | `_GfxSetRasterizerState` | `movq %rax,%rbx` |
| `0x14c8dd8` | `_GfxGetVertexCount` | `movl %eax,%edx` |
| `0x14d48f1` | `_GfxIsOpenGL` | `movl %eax,-0x3c(%rbp)` |

**Interpretation.** The 62 audited direct-call windows showed no identified consumer of the
returned register value. These observations do not distinguish `void` from `void *`. The reconstruction's `void *` carrier is a
faithful *register outcome* — it leaves `ctx` in `RAX` exactly as the original
does — but the original's source-level return type is not recoverable from
direct callers and stays undeclared. The differential must keep recording the
`RAX` outcome.

**Evidence strength.** Static-only and complete over the 62 direct `call_edges`;
instruction-level for the first access and the first kill, with all eight read
sites independently re-disassembled here; corroborated by a whole-body
pseudocode scan. No P-code execution, native run, recorded original, or Metal
comparison is involved, so this is not a runtime qualification.

**Limitations.** Indirect calls (address-taken pointers, virtual dispatch) are
not in `call_edges` and could observe `RAX`. The linear window is not
path-sensitive: a conditional branch before the first kill could in principle
reach a read on another path, and the 160-byte cap does not exclude that; the
pseudocode scan corroborates the result but is decompiler-attributed. A partial
register write such as a write to `AL` alone does not kill the rest of `RAX`. A call counts as a kill only because the ABI lets a callee clobber
`RAX`; a hypothetical callee that deliberately returned `ctx` would make a later
read a consumer, and no such contract is recorded. Corpus revision
`auto-v1-20261013`.

**Next question.** Is `_GfxSetConstantBuffer` ever reached indirectly — its
address taken, stored in a table, or compared — which would escape this
direct-edge census? A bounded static address-reference scan could find some indirect callers.
A literal-address scan cannot rule out relative, computed or dynamically
registered references.

## Retained evidence

The body-register audit was recovered in `04a42a33106b346580bd1e8caf77362cd8f47353`.
The caller-window result is checkpoint `96c9b4c920a664211644b08ea7a6f293924f08a6`.
Both are reachable from local branch `research/r4-faithful-opengl`.
The R4 demo retention directory has `96c9b4c9-support.sha256`, which binds
the compressed session record, the audit scripts and JSON results, and the
window state. See [evidence retention](https://github.com/HagbardCel/eu4-mac-perf/blob/23e8b99c79231fe5b9de7844d152edcbfd51bc9a/docs/evidence-retention.md#r4-static-abi-audits).

The source comments live in the maintained ABI probe. The certified E1
source and its historical build digest are byte-identical.
