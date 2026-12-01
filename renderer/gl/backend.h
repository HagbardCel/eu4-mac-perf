#ifndef EU4_GL_BACKEND_H
#define EU4_GL_BACKEND_H

/* Faithful OpenGL backend: one draw operation from typed workload state.
 *
 * Preparation uploads and links GPU resources; drawing restores the captured
 * state, binds the prepared resources, submits exactly the requested draw and
 * checks GL errors. Context creation and presentation belong to the adapter,
 * so neither function creates or presents a drawable.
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

/* Prepare the colour attachment, seed image, textures, program and vertex
 * buffers from an already validated workload (see eu4_workload_validate).
 * Backend admission runs before any GPU object is allocated: valid operations
 * this implementation cannot execute faithfully return EU4_UNSUPPORTED.
 * Returns EU4_EXECUTION_ERROR when the driver refuses an operation.
 *
 * The returned resources belong to `workload`. The caller must keep that
 * workload and its descriptors immutable until gl_release(), and must not pass
 * a different workload to gl_draw() or gl_read_color(). */
Eu4Status gl_prepare(const Eu4Workload *workload, Eu4GlResources **out,
                     char *reason, size_t reason_size);

/* Restore state, bind the prepared resources, submit the draw, and check the
 * resulting GL error. Exactly one submission is issued; a caller that needs a
 * draw-omission control intercepts `glDrawArrays`/`glDrawElements` instead of
 * asking this function to skip work. `resources` must have been prepared from
 * this same `workload` object. */
Eu4Status gl_draw(const Eu4Workload *workload, Eu4GlResources *resources,
                  char *reason, size_t reason_size);

/* Read the colour attachment back as lower-left BGRA8 rows. */
Eu4Status gl_read_color(const Eu4Workload *workload, Eu4GlResources *resources,
                        uint8_t *pixels, char *reason, size_t reason_size);

/* Release every GL object prepared above. Safe after partially failed
 * preparation. */
void gl_release(Eu4GlResources *resources);

#ifdef __cplusplus
}
#endif
#endif