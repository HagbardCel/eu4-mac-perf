#ifndef EU4_GL_SHADOW_CONTRACT_H
#define EU4_GL_SHADOW_CONTRACT_H

#include <stdint.h>

typedef struct {
    int32_t valid;
    int32_t width;
    int32_t height;
    int32_t samples;
    int32_t color_bits[4];
    int32_t internal_format;
    int32_t srgb;
    int32_t color_encoding;
    int32_t encoding_observed;
    int32_t framebuffer_srgb;
    int32_t depth_bits;
    int32_t stencil_bits;
    int32_t depth_format;
    int32_t stencil_format;
} Eu4GlShadowDrawable;

/* One outcome per shadow invocation, emitted after the active boundary settles.
 * It is the single source for per-selector counters and ordered invocation evidence. */
typedef enum {
    EU4_GL_SHADOW_OUTCOME_DISPATCHED = 0,
    EU4_GL_SHADOW_OUTCOME_DISPATCH_FAILED = 1,
    EU4_GL_SHADOW_OUTCOME_NESTED = 2,
    EU4_GL_SHADOW_OUTCOME_UNIMPLEMENTED = 3,
    EU4_GL_SHADOW_OUTCOME_PREPARATION_FAILED = 4,
    EU4_GL_SHADOW_OUTCOME_MISSING_PRODUCER = 5,
} Eu4GlShadowOutcome;

#endif
