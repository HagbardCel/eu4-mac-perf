# To review

Parts of the harness that may become unnecessary, with what still depends on them.
Nothing here is approved for removal. Delete an entry once it is decided and done.
Line counts are from `redevelopment` at `15bc3876` (2027-01-02).

## 1. Function traces

**What they are.** `tools/trace.py` stops the game in the debugger at one function and
records registers and memory at entry and exit. `validation/function_compare.py` then
compares two such recordings (O with G, O with M, or G with M).

| Part | Lines | Needed by |
| --- | ---: | --- |
| Recording: `tools/trace.py`, `tools/trace/function_trace.py` | 2,340 | Operator, by hand |
| Comparison rules for 32 functions in `validation/function_compare.py` | about 3,400 | Recorded traces, the emulator comparison, `gpu_effect_record` in `tools/compare.py` |
| Frozen constant-buffer corpus in the same file | about 300 | One qualification case. **Stays** |
| A few shared constants in the same file | 15 | `tools/shadow_evidence.py`. **Stay** |
| Emulator comparison: `tools/function_differential.py`, `tools/emulate.py` | 546 | Operator, by hand |
| Tests: `tests/test_trace.py`, `tests/test_function_differential.py` | 6,845 | 2,964 of them only test the comparison rules |

Qualification does not use traces. It uses only the constant-buffer corpus.

**Why they look redundant.** The live shadow loop checks the same 32 functions on every
call and compares state, resources and presentations. All 32 were reached in recorded
shadow runs that the current verifier accepts. A failure can be replayed offline, which
a trace cannot.

**What would be lost.**

- **Independent observation.** A trace of the original does not run our hooks or
  adapters. The loop judges the original through our own code.
- **Functions without a hook.** Four functions have no established interface:
  `_GfxUpdateTextureRectangle`, `_GfxWriteScreenshot`, `_GfxWriteTextureAsTGA` and
  `_GfxGetTextureBuffer`. The debugger is the live way to establish it.
- **Metal.** On `redevelopment` the loop runs G only. Traces are the only comparison
  of single Metal functions until PR #406 is merged. Afterwards they remain the only
  one inside exclusive Metal, because the Metal shadow runs beside the original.
- **Old evidence.** About 610 recorded traces could only be rechecked with an older
  revision.

**Proposal.** Keep the recording. Remove the comparison rules, their tests and the
emulator comparison: roughly 6,000 to 8,000 lines. Do it when all of this holds:

1. PR #406 is merged.
2. Metal passes the recordings that G passes.
3. The four functions above have an established interface, or a raw recording is
   accepted as enough to establish it.
4. `gpu_effect_record` is replaced or given up; it is built on the same rules.

**Decision needed.** Whether recordings without automatic comparison are enough for
functions that have no hook.

## 2. Offline shader translator

**What it is.** `tools/shader_translate.py` (1,426 lines, 654 lines of tests) translates
the GLSL of a recorded workload to Metal with the command line tools `glslangValidator`
and `spirv-cross`. `renderer/metal/shader_translate.mm` does the same inside the Metal
backend while the game runs.

**Why it looks redundant.** Production uses only the built-in translator. The rules
exist twice and are kept equal by hand: PR #407 removes the same sampling rewrite from
both files. No test translates one shader with both and compares the results.

**What still depends on it.**

- Seven of the 14 qualification cases: `translated-geometry`, `translated-bindings`,
  `ordered-metal`, `offscreen-metal-translated`, both `incremental-metal-draw` cases and
  `engine-seam-gfx-draw`. The validator runs it confined, and it is part of the
  reviewed source closure.
- `tools/capture.py`, which checks the translation recorded with a Metal workload.
- Offline Metal replay of workloads, in `tools/replay.py` and the tests. The host reads
  a prepared `program.json` and cannot translate by itself.

**What would be lost.** A second implementation that could expose an error in the first,
although nothing compares them today. Artifacts of old translations could no longer be
regenerated.

**Proposal.** Replace it in this order:

1. Merge PR #407, which shortens both translators.
2. Let the offline Metal host call the built-in translator. It then needs the static
   glslang and SPIRV-Cross libraries that the live library already links.
3. Translate the recorded workloads with both once, and explain every difference.
4. Move the seven cases to the host's own translation, remove the Python file and its
   tests, and qualify the new validator revision.

This saves up to 2,080 lines, less what the host and the cases gain. Removing the file
before step 4 breaks half of the qualification.

**Decision needed.** Whether to spend a validator revision on this, and whether the
cases should then test the built-in translator together with the backend. Today a
translator error and a backend error show up separately.

## 3. Private user directory

**What it would replace.** The live tools change the operator's `settings.txt`,
`continue_game.json` and save folder for a run and restore them afterwards
(`tools/live_session.py`).

**Trial, 2027-01-02.** The original accepts `--userdir="<path>"`. Three runs of the
Venice situation, with the normal protection of the operator's files still active:

| Private directory | Result | Evidence |
| --- | --- | --- |
| Settings, save, commands | Stopped at presentation 9: without a flag cache the game builds one and calls `_GfxWriteTextureAsTGA`, which the shadow does not support | `dsh-gl-iedldn53` |
| The same and `gfx/flags` | `clean_coverage`, 71 presentations | `dsh-gl-wny5v050` |
| The same with other graphics settings (no multisampling, anisotropy 16, trees, detailed terrain) | 70 presentations match, then `_GfxDrawIndexedInstanced` is missing | `dsh-gl-08h8iffl` |

The game read and wrote only the private directory. In the operator's directory nothing
changed except the two files that the live tools rewrite and restore.

**Benefits.** The operator's files are never touched. Each situation can bring its own
graphics settings, which reaches functions the usual settings never call. Which of the
four changed settings caused the new call was not isolated.

**Open points.**

- The trial ran without the operator's interface mod, which every earlier recorded run
  used. Runs keep using it unless the situation names other mods.
- The game set `shadows=yes` back to `no`. Settings have to be read back after a run and
  recorded with the evidence.
- If the option were ignored, the game would start with the operator's fullscreen
  settings. The live tools must check that the private directory is in use, or refuse.

**Decision.** Approved on 2027-01-02. This entry goes with the implementation.
