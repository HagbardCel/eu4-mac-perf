#ifndef EU4_ADAPTER_H
#define EU4_ADAPTER_H

/* Native execution adapters shared by development replay and the trusted hosts.
 *
 * Context or device creation, command submission, completion and readback are
 * adapter responsibilities, not backend responsibilities. Keeping exactly one
 * implementation means the trusted qualifier compiles this file from its own
 * revision and links it with the candidate backend, instead of maintaining a
 * second copy of the same orchestration.
 */

#include <stddef.h>
#include <stdio.h>

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char vendor[256];
    char renderer[256];
    char version[256];
} Eu4GlIdentity;

/* Create the legacy CGL context both development replay and the native test
 * control use. The returned handles are owned by the caller. */
Eu4Status eu4_gl_context_open(void **context, void **pixel_format, char *reason,
                              size_t reason_size);
void eu4_gl_context_close(void *context, void *pixel_format);

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        const Eu4ObservationSchedule *observations,
                        Eu4GlIdentity *identity, char *reason, size_t reason_size);

typedef struct {
    char device[256];
    uint32_t submissions;
} Eu4MetalIdentity;

/* Replay on Metal. A non-NULL `program_path` names a derived program artifact
 * (a translated executable implementation of the workload's original GLSL
 * program) that the adapter verifies and parses; the backend never does.
 * NULL selects the manually reconstructed implementation. `omit` prepares the
 * real target, program and resources, then skips the draw so the readback is
 * the prepared attachment itself. */
Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           bool omit, const char *out_dir,
                           const Eu4ObservationSchedule *observations,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size);

/* Narrow incremental Metal replay of a single nonindexed draw (draw_limit ==
 * UINT32_MAX executes it; draw_limit == 0 omits only the draw after target,
 * program, buffer, texture and restoration preparation). */
Eu4Status eu4_replay_metal_incremental(
    const Eu4Workload *workload, const char *program_path, uint32_t draw_limit,
    const char *out_dir, Eu4MetalIdentity *identity, uint32_t *encoded_draws,
    char *reason, size_t reason_size);

#ifdef EU4_METAL_BACKEND_H
typedef struct Eu4MetalProgramTable Eu4MetalProgramTable;

Eu4Status eu4_metal_load_programs(const char *program_path,
                                  size_t program_count, size_t uniform_bound,
                                  Eu4MetalProgramTable **out,
                                  const Eu4MetalProgram *const **table,
                                  size_t *table_count, char *reason,
                                  size_t reason_size);
void eu4_metal_release_programs(Eu4MetalProgramTable *table);

Eu4Status eu4_metal_open_queue(Eu4MetalIdentity *identity,
                               id<MTLDevice> *device_out,
                               id<MTLCommandQueue> *queue_out, char *reason,
                               size_t reason_size);
Eu4Status eu4_metal_submit_and_read(
    Eu4MetalResources *resources, id<MTLCommandBuffer> command, uint32_t target,
    uint32_t width, uint32_t height, const char *out_dir, const char *filename,
    uint32_t *submissions, char *reason, size_t reason_size);
#endif

#ifdef __cplusplus
}
#endif

#endif
