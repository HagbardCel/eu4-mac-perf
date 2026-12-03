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
                        Eu4GlIdentity *identity, char *reason, size_t reason_size);

typedef struct {
    char device[256];
} Eu4MetalIdentity;

/* Replay on Metal. A non-NULL `program_path` names a derived program artifact
 * (a translated executable implementation of the workload's original GLSL
 * program) that the adapter verifies and parses; the backend never does.
 * NULL selects the manually reconstructed implementation. `omit` prepares the
 * real target, program and resources, then skips the draw so the readback is
 * the prepared attachment itself. */
Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           bool omit, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size);

#ifdef __cplusplus
}
#endif

#endif
