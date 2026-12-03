# Ordered execution and persistent resources

Established by candidate execution in the reconstructed OpenGL backend with
synthetic fixtures. This is not original-EU4 evidence and not independent
qualification; it states how the reconstructed execution model behaves, which is
the prerequisite for testing it against retained original workloads later.

## Resource identity and order

- One declared buffer, texture, program or target identity corresponds to one
  native object for the whole workload. Two identities with identical payloads
  remain two objects.
- Prepared resources and linked programs are created once. Moving to the next
  operation never recreates an attachment, re-uploads a buffer or recompiles a
  program.
- Operations execute in their declared order in one native context. A recorded
  clear is a rendering operation with its own captured state; attachment
  initialization is harness state and cannot be reordered with it.
- A buffer update changes bytes inside the existing allocation. Every later
  indexed draw is validated against the effective bytes, and its attribute
  pointers continue to consume the same buffer identity.
- A target may own a texture resource as its colour storage. Sampling that
  texture after a draw therefore consumes the candidate-produced contents, not a
  re-uploaded seed and not a captured snapshot. Sampling it while writing the
  same target is a feedback alias and is refused.
- Attachment contents survive framebuffer switches. Admission requires a
  completely seeded or completely cleared target: a partially written
  attachment is not treated as initialized.
- A linked program's active uniform interface is reflected once at preparation;
  every referencing draw must supply exactly that interface, including array
  extent and float width. Partial arrays are refused instead of leaving the
  remaining elements stale.
- Execution order is part of the admitted contract: only the next operation is
  admitted, and a failed operation prevents successors.
- Sampler state is draw-time state: one texture object can be sampled with
  different state in consecutive draws, and every applicable value, including a
  disabled compare mode and the default anisotropy, is restored explicitly.
- The trusted observer records the actual indexed submission arguments, the
  bound index buffer and its bytes, and every allocated level of each sampled
  texture. Sampling a target's storage is therefore observable as the same
  process-local texture object that is attached to the framebuffer.

## Not established

No retained ordered original workload has been admitted, so none of these
invariants is yet shown to suffice for an original frame. Framebuffer-to-texture
transfers, texture updates, nonzero base vertices and instancing have no
execution record here; declaring them is refused.
