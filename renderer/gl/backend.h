#ifndef EU4_GL_BACKEND_H
#define EU4_GL_BACKEND_H

/* Faithful OpenGL backend: one typed workload, executed as its ordered
 * operations against persistent GPU resources.
 *
 * Preparation allocates and initializes every resource the workload declares
 * and links every program once. Execution then applies one operation at a time
 * in workload order, restoring the complete captured state before each
 * submission. Context creation and presentation belong to the adapter, so no
 * function here creates or presents a drawable.
 *
 * The backend never reads workload files: it consumes the typed workload
 * produced by the loader or by a live adapter.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stddef.h>
#include <stdint.h>

#include "workload.h"

typedef struct Eu4GlResources Eu4GlResources;

/* Prepare every persistent resource and program the workload declares from an
 * already validated workload (see eu4_workload_validate). Backend admission
 * runs before any GPU object is allocated: valid operations this implementation
 * cannot execute faithfully return EU4_UNSUPPORTED. Returns EU4_EXECUTION_ERROR
 * when the driver refuses an operation.
 *
 * The returned resources belong to `workload` and are the execution handle;
 * the caller must keep that workload and its descriptors immutable until
 * gl_release(). */
Eu4Status gl_prepare(const Eu4Workload *workload, Eu4GlResources **out,
                     char *reason, size_t reason_size);

/* Borrow a populated buffer from the current context as one read-only
 * workload resource. Its lifetime remains with the caller. */
Eu4Status gl_prepare_with_buffer(const Eu4Workload *workload, uint32_t index,
                                 uint32_t name, Eu4GlResources **out,
                                 char *reason, size_t reason_size);

/* Prepare an incremental execution context: the seed declares programs,
 * targets and target-owned storage only. The mode is fixed here. */
Eu4Status gl_prepare_incremental(const Eu4Workload *workload,
                                 Eu4GlResources **out, char *reason,
                                 size_t reason_size);

/* Execute one operation in workload order. The single-draw form is the
 * one-operation special case of the same execution model: callers that used
 * to submit one draw call this with index 0. */
Eu4Status gl_execute_operation(Eu4GlResources *resources, size_t index,
                               char *reason, size_t reason_size);

/* Restore state and bind the prepared resources of the single draw for
 * submission, without submitting. */
Eu4Status gl_bind(Eu4GlResources *resources, char *reason, size_t reason_size);

/* Incremental execution: create resources after preparation and execute newly
 * supplied typed operations without a future operation array. Allocations earn
 * distinct, non-recycled indices for the execution's lifetime; a destroyed
 * index stays dead. The seed workload declares the programs and targets and
 * remains alive until gl_release(); supplied dynamic upload payloads need not:
 * creation copies the descriptor metadata and, for an index buffer, the
 * effective index bytes the shared validator decodes. */
Eu4Status gl_incremental_create_buffer(Eu4GlResources *resources, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *index,
                                       char *reason, size_t reason_size);
Eu4Status gl_incremental_create_texture(Eu4GlResources *resources,
                                         const Eu4Texture *texture,
                                         uint32_t *index, char *reason,
                                         size_t reason_size);
Eu4Status gl_incremental_execute(Eu4GlResources *resources,
                                 const Eu4Operation *operation, char *reason,
                                 size_t reason_size);

/* Read one prepared target's colour attachment as lower-left BGRA8 rows. */
Eu4Status gl_read_target(Eu4GlResources *resources, uint32_t target,
                         uint8_t *pixels, char *reason, size_t reason_size);

/* Release every GL object prepared above. Safe after partially failed
 * preparation. */
void gl_release(Eu4GlResources *resources);

#ifdef __cplusplus
}
#endif
#endif
