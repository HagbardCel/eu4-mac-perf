#ifndef EU4_GL_CONTEXT_H
#define EU4_GL_CONTEXT_H

/* Offline OpenGL context adapter.
 *
 * Establishes a current legacy Apple GL context for offline replay and owns
 * its lifetime. A future live adapter supplies an already-current context and
 * does not call this. Context creation is deliberately not part of
 * gl_prepare/gl_draw.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stddef.h>

#include "../workload.h"

typedef struct Eu4GlContext Eu4GlContext;

Eu4Status gl_context_create(Eu4GlContext **out, char *reason, size_t reason_size);
void gl_context_make_current(Eu4GlContext *context);
void gl_context_destroy(Eu4GlContext *context);

/* Driver identity of the current context, for provenance records. Each buffer
 * may be NULL. */
void gl_context_identity(char *vendor, size_t vendor_size, char *renderer,
                         size_t renderer_size, char *version,
                         size_t version_size);

#ifdef __cplusplus
}
#endif
#endif