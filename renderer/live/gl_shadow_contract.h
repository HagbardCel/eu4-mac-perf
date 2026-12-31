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

#endif
