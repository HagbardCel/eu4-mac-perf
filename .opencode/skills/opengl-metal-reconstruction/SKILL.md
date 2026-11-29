---
name: opengl-metal-reconstruction
description: >
  Use for faithful EU4 OpenGL reconstruction and Metal migration or
  optimization. Verify original instructions, applicable API contracts,
  observable differences, and boundary tests before implementation.
---

# OpenGL-to-Metal reconstruction

A missing `.local/metal-docs` directory does not block this skill.

## Choose and close a reconstruction round

1. Start at [the renderer knowledge index](../../../docs/renderer/README.md).
   Choose a consequential unresolved divergence and find its original evidence.
2. State a falsifiable hypothesis and the observation that would disprove it.
   Use existing offline diagnostics. Extend the canonical implementation when
   the evidence establishes a semantic correction.
3. Record what matched, what failed, the strength and scope of the evidence,
   and the next discriminating question in the relevant function or component.
4. In a native session, summarize the result at the end of the round so DSH can
   checkpoint it and continue to the next useful task. Request independent
   qualification with `eu4_replay qualify` for a meaningful completed
   checkpoint in a later round. Goal text chooses the workstream. The trusted
   policy supplies the reference, observed scope and keyless publication.
   End at the deadline, operator cancellation, a genuine external blocker,
   or completion of the bounded objective.

Before modifying Metal implementation code:

1. Inspect the original instructions and the callers that show how the values are used.
2. Search `analysis/metal-api/index.md` and read the contract it names.
3. Read the installed SDK headers for the exact signature. Locate them with `xcrun --sdk macosx --show-sdk-path`. The corpus records established constraints. The header is the declaration.
4. Keep each material claim labeled `SDK`, `Apple docs`, `Project-derived`, or `Unresolved`. A declaration does not prove a precondition the header does not state.
5. Name, in the research note, the contract files and headers actually read.
6. State mismatches in unsupported values, coordinates, resource lifetime, and state that does not carry across a draw or a pass.
7. Derive boundary tests from those mismatches.
8. Say whether a Metal effect is applied in this replacement or left for a later encoder.

If a material constraint is still unresolved and a faithful replacement would have to guess, stop and report it with the existing `BLOCKER:` line.

An official Apple page may be opened when the network is available. A failed fetch stays `Unresolved`. Do not copy Apple's pages or headers into the repository.

This skill and `analysis/metal-api/` are present only in a checkout whose commit contains them. Where an input is valid for the original call and not directly valid for Metal, test that input. Otherwise derive the test from lifetime, synchronization, or state order. Do not invent an unsupported value just to have one.

## Route routine research through the native tools

Prefer the mounted DSH tools where available. Use the maintained
`automation.agent_tools` CLI for the same offline diagnostic otherwise:

- original function semantics → `eu4_re_query` (fast indexed symbols,
  relationships, ABI, layouts) or `eu4_research` (sealed instructions, detailed
  decompilation, paginated static cross-references);
- retained capture and replay discovery → `eu4_session` with `op=discover`;
- existing differential evidence → `eu4_diff_inspect`;
- one captured event's original inputs, exact uniform bits, bound Metal
  correspondence and first divergence → `eu4_case_inspect` with `event`;
- supported retained replay or comparison → `eu4_replay`;
- protected scientific evaluation of a clean immutable checkpoint → `eu4_qualify`.

Before a speculative experiment, inspect the first verified divergence and
its exact inputs, bindings and pixels.

Use the shell for editing, compiling, focused tests and specialized analysis.
For measured work, compare equivalent workloads against the relevant qualified
baseline. Record useful negative findings and evidence limits in the knowledge base.
