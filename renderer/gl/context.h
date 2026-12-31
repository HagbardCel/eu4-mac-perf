#ifndef EU4_GL_CONTEXT_H
#define EU4_GL_CONTEXT_H

/* One legacy offscreen CGL context definition shared by the replay adapter
 * and the live shadow. The context owns no window and has an independent
 * share group. */
#include <OpenGL/OpenGL.h>
#include <stddef.h>
#include <stdio.h>

#include "workload.h"

static inline Eu4Status eu4_gl_context_open_impl(void **context_out,
                                                 void **format_out,
                                                 char *reason,
                                                 size_t reason_size) {
    if (context_out == NULL || format_out == NULL || reason == NULL ||
        reason_size == 0) {
        return EU4_INVALID_INPUT;
    }
    CGLPixelFormatAttribute attributes[] = {
        kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
        kCGLPFAAccelerated,
        kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
        kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
        kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
        kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
        (CGLPixelFormatAttribute)0};
    CGLPixelFormatObj format = NULL;
    GLint count = 0;
    if (CGLChoosePixelFormat(attributes, &format, &count) != kCGLNoError ||
        format == NULL) {
        snprintf(reason, reason_size, "no legacy OpenGL pixel format is available");
        return EU4_UNSUPPORTED;
    }
    CGLContextObj context = NULL;
    if (CGLCreateContext(format, NULL, &context) != kCGLNoError || context == NULL) {
        CGLDestroyPixelFormat(format);
        snprintf(reason, reason_size, "no legacy OpenGL context is available");
        return EU4_UNSUPPORTED;
    }
    *context_out = context;
    *format_out = format;
    return EU4_OK;
}

static inline void eu4_gl_context_close_impl(void *context, void *pixel_format) {
    CGLSetCurrentContext(NULL);
    if (context != NULL) CGLDestroyContext((CGLContextObj)context);
    if (pixel_format != NULL) CGLDestroyPixelFormat((CGLPixelFormatObj)pixel_format);
}

#endif
