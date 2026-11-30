/* Offline legacy OpenGL context adapter.
 *
 * The historical control created this context inline with its CLI. It is now
 * an adapter concern: the backend must run against whatever context is
 * current, so a future live adapter can supply the engine's own context.
 */
#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <stdlib.h>

#include "context.h"

struct Eu4GlContext {
    CGLPixelFormatObj format;
    CGLContextObj context;
};

Eu4Status gl_context_create(Eu4GlContext **out, char *reason, size_t reason_size) {
    if (out == NULL) return EU4_INVALID_INPUT;
    *out = NULL;
    Eu4GlContext *wrapper = calloc(1, sizeof(Eu4GlContext));
    if (wrapper == NULL) return EU4_EXECUTION_ERROR;
    /* The same legacy shape the captured draw ran under: accelerated,
       RGBA8-capable, with depth and stencil present in the pixel format. The
       reconstructed target supplies its own attachments. */
    CGLPixelFormatAttribute attributes[] = {
        kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
        kCGLPFAAccelerated,
        kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
        kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
        kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
        kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
        0};
    GLint format_count = 0;
    if (CGLChoosePixelFormat(attributes, &wrapper->format, &format_count) != kCGLNoError ||
        wrapper->format == NULL) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "no legacy OpenGL pixel format is available");
        }
        free(wrapper);
        return EU4_UNSUPPORTED;
    }
    if (CGLCreateContext(wrapper->format, NULL, &wrapper->context) != kCGLNoError ||
        wrapper->context == NULL) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "cannot create an original-OpenGL context");
        }
        CGLDestroyPixelFormat(wrapper->format);
        free(wrapper);
        return EU4_UNSUPPORTED;
    }
    *out = wrapper;
    return EU4_OK;
}

void gl_context_make_current(Eu4GlContext *context) {
    if (context == NULL) return;
    CGLSetCurrentContext(context->context);
}

void gl_context_destroy(Eu4GlContext *context) {
    if (context == NULL) return;
    if (CGLGetCurrentContext() == context->context) CGLSetCurrentContext(NULL);
    CGLDestroyContext(context->context);
    CGLDestroyPixelFormat(context->format);
    free(context);
}

static void copy_string(char *out, size_t size, GLenum name) {
    if (out == NULL || size == 0) return;
    const char *value = (const char *)glGetString(name);
    snprintf(out, size, "%s", value != NULL ? value : "");
}

void gl_context_identity(char *vendor, size_t vendor_size, char *renderer,
                         size_t renderer_size, char *version,
                         size_t version_size) {
    copy_string(vendor, vendor_size, GL_VENDOR);
    copy_string(renderer, renderer_size, GL_RENDERER);
    copy_string(version, version_size, GL_VERSION);
}
