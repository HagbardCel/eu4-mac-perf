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

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        Eu4GlIdentity *identity, char *reason, size_t reason_size);

typedef struct {
    char device[256];
} Eu4MetalIdentity;

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size);

/* Replay with a derived program artifact (a translated executable
 * implementation of the workload's original GLSL program). The adapter parses
 * the artifact; the backend never does. */
Eu4Status eu4_replay_metal_program(const Eu4Workload *workload,
                                   const char *program_path, const char *out_dir,
                                   Eu4MetalIdentity *identity, char *reason,
                                   size_t reason_size);

#ifdef __cplusplus
}
#endif

#endif
