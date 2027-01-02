# One offline assignment

A reconstructed OpenGL (G) body is missing or did not reproduce an effect of the
original call in EU4 1.37.5. The recording of that run replays offline. Implement
the missing function or correct the existing one so that the recorded calls
replay with the original's effects.
The issue below is complete: start from it, not from a survey of the files.

## How a body is run and judged

- Every original function is replaced at its entry by the exported body in the
  `declaration`. Exporting that declaration activates a missing one; nothing is
  registered elsewhere. Adapter, harness and build are trusted and not in view.
- Replay maps the recorded memory at its original addresses and calls the body
  with the original arguments in G's own context. The adapter synchronizes,
  compares and restores, so a body holds only what the original does. Guard each
  engine range it reads with `eu4_live_range_readable`; that also records it.
- Compared after each call: the result, the engine state written, created
  objects, buffer and texture contents, resolved targets and presented frames.
  All of it matched up to the issue, so that recorded memory holds no fault.
- Not compared there: GL state and the pixels of ordinary draws. A body that issues
  a wrong GL call shows only later, at a resolve or presentation that is itself
  correct. Its issue then carries `draws`.

## Working

1. `draws` compares every drawing call with the same replay using the original's own
   functions for state and drawing: the `first` call that differs, the GL values
   and number of changed pixels on both sides, and how often each value is
   `differing`. Find the body that issues that value and correct it. Without a
   differing value, the drawing call itself is wrong.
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
