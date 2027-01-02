# One offline assignment

A replacement body is missing or did not reproduce an effect of the original call
in EU4 1.37.5. The recording of that run replays offline. Implement the missing
function or correct the existing one so that the recorded calls replay with the
original's effects. The issue below is complete: start from it, not from a survey
of the files.

## Mode g

The body is reconstructed OpenGL (G).

- Every original function is replaced at its entry by the exported body in the
  `declaration`. Exporting that declaration activates a missing one; nothing is
  registered elsewhere. Adapter, harness and build are trusted and not in view.
- Replay calls the body with the original arguments in G's own context.
- `draws` compares every drawing call with the same replay using the original's own
  functions for state and drawing. Find the body that issues the differing GL value
  and correct it. Without a differing value, the drawing call itself is wrong.

## Mode m

The body is exclusive Metal (M). G, the reconstructed OpenGL body of the same
function in `renderer/live/eu4_gl_live.cpp`, replays this recording faithfully to
the end of the issue's frame. It is your reference for the effect, not the code to
call: M never uses GL.

- Every original function is replaced at its entry by the exported body in the
  `declaration`. Bodies are in `renderer/live/eu4_metal_live.mm`, tracked objects and
  passes in `metal_live_adapter.mm`, storage, pipelines and encoding in
  `renderer/metal/backend.mm`, shaders in `shader_translate.mm`, admission of
  textures, buffers and draws in `renderer/workload.mm`. A missing effect often
  crosses several of them: follow the value from the body to Metal before editing.
- Replay calls the body with the original arguments and no current GL context.
  Buffers, every texture level and targets are read back from Metal storage in the
  layout GL returns.
- `draws` compares every drawing call with the same replay on G: the `first` call
  that left other pixels, G's GL state there as `reference_state`, and in `pixels`
  where and by how much both images differ. Translate that state; do not fit the
  pixels.

## How a body is judged

- Replay maps the recorded memory at its original addresses. The adapter
  synchronizes, compares and restores, so a body holds only what the original does.
  Guard each engine range it reads with `eu4_live_range_readable`; that also records it.
- Compared after each call: the result, the engine state written, created
  objects, buffer and texture contents, resolved targets and presented frames.
  All of it matched up to the issue, so that recorded memory holds no fault.
- Not compared there: graphics state and the pixels of ordinary draws. A wrong one
  shows only later, at a resolve or presentation that is itself correct. Its issue
  then carries `draws`: the `first` call that differs, the values on both sides and
  how often each is `differing`.

## Working

1. Start from `draws` if the issue carries it, otherwise from the function named.
2. Read the original function with `eu4_research`. Operands in a disassembly show
   the constants they load; pseudocode loses argument order. What is already known
   is in `docs/knowledge/gfx/*/SYMBOL.md`, often at length, so grep it. The original
   executable and the recording are authoritative.
3. Grep for the one body concerned and read that part of its file. A difference
   usually has one cause: once the original contradicts a body, correct that
   body and check. Do not audit the others first; a check names what remains.
4. `eu4_check_scenario` builds the edit, runs the native controls and replays this
   and every previously passed recording. It is the only judge. Checks are limited.

Implement the whole original function, including its refusals. Never special-case
the recording, an invocation, an address or an expected value, and never skip or
weaken an effect. Follow the style of the file: named constants, and above a new
body one comment with the original's symbol and RVA.

A pass ends the assignment; then report the correction in a few sentences.
`eu4_escalate` when the evidence is missing, a tool is broken, the fix needs a
file you cannot edit, or the same difference persists and you cannot explain it.
