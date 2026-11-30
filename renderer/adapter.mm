/* Native execution adapters: one implementation for development and trust. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "gl/backend.h"
#include "metal/backend.h"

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

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        snprintf(reason, reason_size, "no Metal device is available");
        return EU4_UNSUPPORTED;
    }
    if (identity != NULL) {
        snprintf(identity->device, sizeof(identity->device), "%s",
                 (device.name ?: @"unknown").UTF8String);
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    Eu4MetalResources *resources = NULL;
    Eu4Status status = metal_prepare(device, workload, &resources, reason, reason_size);
    if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        status = metal_draw(workload, resources, command, reason, reason_size);
        if (status == EU4_OK) {
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted) {
                snprintf(reason, reason_size, "Metal command buffer status %ld",
                         (long)command.status);
                status = EU4_EXECUTION_ERROR;
            } else if (command.error != nil) {
                snprintf(reason, reason_size, "Metal command buffer error: %s",
                         command.error.localizedDescription.UTF8String);
                status = EU4_EXECUTION_ERROR;
            }
        }
    }
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK) {
        /* Read the actual render target, not a candidate-provided copy. */
        id<MTLTexture> target = metal_target_texture(resources);
        if (target == nil || target.storageMode != MTLStorageModeShared) {
            snprintf(reason, reason_size,
                     "the colour target is not directly readable");
            status = EU4_UNSUPPORTED;
        } else {
            [target getBytes:pixels
                 bytesPerRow:(NSUInteger)workload->target.width * 4u
                  fromRegion:MTLRegionMake2D(0, 0, workload->target.width,
                                             workload->target.height)
                 mipmapLevel:0];
        }
    }
    if (status == EU4_OK) {
        status = write_result(out_dir, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    metal_release(resources);
    return status;
}
