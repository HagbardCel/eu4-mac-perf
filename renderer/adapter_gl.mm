/* OpenGL execution adapter: one implementation for development and trust. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "gl/backend.h"


Eu4Status eu4_gl_context_open(void **context_out, void **format_out,
                              char *reason, size_t reason_size) {
    CGLPixelFormatAttribute attributes[] = {
        kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
        kCGLPFAAccelerated,
        kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
        kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
        kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
        kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
        (CGLPixelFormatAttribute)0};
    CGLPixelFormatObj format = NULL;
    CGLContextObj context = NULL;
    GLint format_count = 0;
    if (context_out == NULL || format_out == NULL ||
        CGLChoosePixelFormat(attributes, &format, &format_count) != kCGLNoError ||
        format == NULL ||
        CGLCreateContext(format, NULL, &context) != kCGLNoError || context == NULL) {
        if (format != NULL) CGLDestroyPixelFormat(format);
        snprintf(reason, reason_size, "no legacy OpenGL context is available");
        return EU4_UNSUPPORTED;
    }
    *context_out = context;
    *format_out = format;
    return EU4_OK;
}

void eu4_gl_context_close(void *context, void *pixel_format) {
    CGLSetCurrentContext(NULL);
    if (context != NULL) CGLDestroyContext((CGLContextObj)context);
    if (pixel_format != NULL) CGLDestroyPixelFormat((CGLPixelFormatObj)pixel_format);
}

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        Eu4GlIdentity *identity, char *reason,
                        size_t reason_size) {
    void *context = NULL;
    void *format = NULL;
    Eu4Status status = eu4_gl_context_open(&context, &format, reason, reason_size);
    if (status != EU4_OK) return status;
    CGLSetCurrentContext((CGLContextObj)context);
    if (identity != NULL) {
        const char *vendor = (const char *)glGetString(GL_VENDOR);
        const char *renderer = (const char *)glGetString(GL_RENDERER);
        const char *version = (const char *)glGetString(GL_VERSION);
        snprintf(identity->vendor, sizeof(identity->vendor), "%s",
                 vendor != NULL ? vendor : "");
        snprintf(identity->renderer, sizeof(identity->renderer), "%s",
                 renderer != NULL ? renderer : "");
        snprintf(identity->version, sizeof(identity->version), "%s",
                 version != NULL ? version : "");
    }
    Eu4GlResources *resources = NULL;
    status = gl_prepare(workload, &resources, reason, reason_size);
    if (status == EU4_OK && workload->operations != NULL) {
        for (size_t i = 0; i < workload->operation_count; i++) {
            status = gl_execute_operation(resources, i, reason, reason_size);
            if (status != EU4_OK) break;
        }
    } else if (status == EU4_OK) {
        status = gl_execute_operation(resources, 0, reason, reason_size);
    }
    const Eu4Target *output = eu4_workload_output(workload);
    if (status == EU4_OK && output == NULL) {
        status = EU4_INVALID_INPUT;
        snprintf(reason, reason_size, "the workload has no output attachment");
    }
    if (status == EU4_OK) {
        status = readback_result(
            output->width, output->height, out_dir,
            [&](uint8_t *pixels) {
                /* Synchronous glReadPixels establishes completion here; the
                   trusted observer synchronises its own post-draw observation. */
                return gl_read_target(resources, workload->output_target, pixels,
                                      reason, reason_size);
            },
            reason, reason_size);
    }
    gl_release(resources);
    eu4_gl_context_close(context, format);
    return status;
}
