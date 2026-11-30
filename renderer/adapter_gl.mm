/* OpenGL execution adapter: one implementation for development and trust. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "gl/backend.h"

static Eu4Status write_result(const char *out_dir, const void *bytes, size_t size,
                              char *reason, size_t reason_size) {
    NSString *directory = [NSString stringWithUTF8String:out_dir];
    NSData *body = [NSData dataWithBytes:bytes length:size];
    if (![body writeToFile:[directory stringByAppendingPathComponent:@"result.bgra"]
               atomically:NO]) {
        snprintf(reason, reason_size, "cannot write result.bgra");
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        Eu4GlIdentity *identity, char *reason,
                        size_t reason_size) {
    /* The same legacy shape the qualified original draw ran under. */
    CGLPixelFormatAttribute attributes[] = {
        kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
        kCGLPFAAccelerated,
        kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
        kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
        kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
        kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
        (CGLPixelFormatAttribute)0};
    CGLPixelFormatObj format = NULL;
    GLint format_count = 0;
    CGLContextObj context = NULL;
    if (CGLChoosePixelFormat(attributes, &format, &format_count) != kCGLNoError ||
        format == NULL ||
        CGLCreateContext(format, NULL, &context) != kCGLNoError || context == NULL) {
        if (format != NULL) CGLDestroyPixelFormat(format);
        snprintf(reason, reason_size, "no legacy OpenGL context is available");
        return EU4_UNSUPPORTED;
    }
    CGLSetCurrentContext(context);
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
    Eu4Status status = gl_prepare(workload, &resources, reason, reason_size);
    if (status == EU4_OK) {
        status = gl_draw(workload, resources, reason, reason_size);
    }
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK && pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        status = EU4_EXECUTION_ERROR;
    }
    if (status == EU4_OK) {
        /* Offline observation: the draw must be complete before readback. */
        glFinish();
        status = gl_read_color(workload, resources, pixels, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = write_result(out_dir, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    gl_release(resources);
    CGLSetCurrentContext(NULL);
    CGLDestroyContext(context);
    CGLDestroyPixelFormat(format);
    return status;
}

