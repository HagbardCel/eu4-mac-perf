#ifndef EU4_GL_DRAWABLE_H
#define EU4_GL_DRAWABLE_H

/* Shared invisible native OpenGL drawable used by the replay adapter and the
 * live reconstructed-GL shadow. The caller owns the process activation policy. */
#include <stddef.h>
#include <stdint.h>

#include "workload.h"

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
    int32_t verify_attributes;
} Eu4GlDrawableSpec;

typedef struct Eu4GlNativeDrawable Eu4GlNativeDrawable;

Eu4Status eu4_gl_native_drawable_open(const Eu4GlDrawableSpec *desired,
                                     Eu4GlNativeDrawable **out,
                                     char *reason, size_t reason_size);
void eu4_gl_native_drawable_close(Eu4GlNativeDrawable **drawable);
void *eu4_gl_native_drawable_context(Eu4GlNativeDrawable *drawable);
int eu4_gl_native_drawable_make_current(Eu4GlNativeDrawable *drawable);
void eu4_gl_native_drawable_flush(Eu4GlNativeDrawable *drawable);

#endif
