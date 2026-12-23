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
#include <stdlib.h>

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char vendor[256];
    char renderer[256];
    char version[256];
} Eu4GlIdentity;

/* One requested execution observation: after the operation at `operation`
 * completes, the adapter reads `target` through the existing readback path.
 * The schedule is optional data, not a second execution model. */
typedef struct {
    uint32_t operation;
    uint32_t target;
} Eu4Observation;

typedef struct {
    const Eu4Observation *items;
    size_t count;
} Eu4ObservationSchedule;

/* The one admission rule for an optional observation schedule. The schedule is
 * strictly increasing so a caller cannot observe an operation twice or request
 * an operation/target outside the workload. */
static inline Eu4Status eu4_observation_schedule_check(
    const Eu4Workload *workload, const Eu4ObservationSchedule *schedule,
    char *reason, size_t reason_size) {
    if (schedule == NULL || schedule->count == 0) return EU4_OK;
    if (schedule->items == NULL) {
        snprintf(reason, reason_size, "an observation schedule has no items");
        return EU4_INVALID_INPUT;
    }
    size_t operations = workload->operation_count;
    size_t targets = workload->target_count;
    for (size_t i = 0; i < schedule->count; i++) {
        const Eu4Observation *observation = &schedule->items[i];
        if (observation->operation >= operations ||
            observation->target >= targets) {
            snprintf(reason, reason_size,
                     "observation %zu names an operation or target outside the workload",
                     i);
            return EU4_INVALID_INPUT;
        }
        if (workload->operations[observation->operation].kind == EU4_OP_FRAME) {
            snprintf(reason, reason_size,
                     "observation %zu is scheduled at a frame boundary; observe "
                     "the preceding or following operation", i);
            return EU4_UNSUPPORTED;
        }
        if (i > 0) {
            const Eu4Observation *previous = &schedule->items[i - 1];
            if (observation->operation < previous->operation ||
                (observation->operation == previous->operation &&
                 observation->target <= previous->target)) {
                snprintf(reason, reason_size,
                         "observation %zu is not in strictly increasing "
                         "(operation, target) order", i);
                return EU4_INVALID_INPUT;
            }
        }
    }
    uint32_t *obs_ops = (uint32_t *)malloc(schedule->count * sizeof(uint32_t));
    uint32_t *obs_targets = (uint32_t *)malloc(schedule->count * sizeof(uint32_t));
    if (obs_ops == NULL || obs_targets == NULL) {
        free(obs_ops);
        free(obs_targets);
        snprintf(reason, reason_size, "out of memory for observation admission");
        return EU4_EXECUTION_ERROR;
    }
    for (size_t i = 0; i < schedule->count; i++) {
        obs_ops[i] = schedule->items[i].operation;
        obs_targets[i] = schedule->items[i].target;
    }
    Eu4Status defined = eu4_workload_check_observations(
        workload, obs_ops, obs_targets, schedule->count, reason, reason_size);
    free(obs_ops);
    free(obs_targets);
    return defined;
}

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
