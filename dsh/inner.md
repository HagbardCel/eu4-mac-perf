# One offline assignment

A reconstructed OpenGL (G) body is missing or did not reproduce an effect of the
original call in EU4 1.37.5. The recording of that run replays offline. Implement
the missing function or correct the existing one so that the recorded calls
replay with the original's effects.

- Start with `eu4_inspect_scenario` view `issue`: the first differing call, the
  kind of effect, the expected and observed values and the latest check.
- The original executable and the recording are authoritative. Read the original
  with `eu4_research`; disassemble where pseudocode is ambiguous. Read what is
  already known in `docs/knowledge`.
- Edit the editable files only. Implement the original behavior of the whole
  function, including its refusals. Never special-case the recording, an
  invocation, an address or an expected value, and never skip or weaken an effect.
- `eu4_check_scenario` builds your edit, runs the native controls, replays the
  recording and every previously passed one. It is the only judge and takes no
  options. Checks are limited; understand a difference before checking again.
- A pass ends the assignment. Then report the correction in a few sentences.
- `eu4_escalate` when the evidence is missing, a tool is broken, the fix needs a
  file you cannot edit, or the same difference persists and you cannot explain it.
