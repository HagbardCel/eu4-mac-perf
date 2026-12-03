/* OpenGL execution adapter: one implementation for development and trust. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "gl/backend.h"
#include "sha256.h"

/* The trusted observer supplies the per-draw state observation. It is absent
 * from the direct-native control, which links this adapter without the
 * observer; the weak default keeps one adapter implementation and is overridden
 * by the observer's strong definition in the trusted host. */
extern "C" __attribute__((weak)) void eu4_observer_operation(uint32_t operation) {
    (void)operation;
}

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

/* Read one target and retain it with a digest. The readback path is the same
 * one used for the final result; observation never changes the resources. */
static Eu4Status observe(const Eu4Workload *workload,
                         Eu4GlResources *resources, const char *out_dir,
                         const Eu4Observation *request, NSMutableArray *records,
                         char *reason, size_t reason_size) {
    const Eu4Target *definition =
        eu4_workload_target(workload, request->target);
    if (definition == NULL) {
        snprintf(reason, reason_size, "observed target is outside the workload");
        return EU4_INVALID_INPUT;
    }
    size_t bytes = (size_t)definition->width * definition->height * 4u;
    uint8_t *pixels = (uint8_t *)malloc(bytes == 0 ? 1 : bytes);
    if (pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for an observation");
        return EU4_EXECUTION_ERROR;
    }
    Eu4Status status = gl_read_target(resources, request->target, pixels, reason,
                                      reason_size);
    if (status != EU4_OK) {
        free(pixels);
        return status;
    }
    char digest[65] = {0};
    if (!eu4_sha256_bytes(pixels, bytes, digest)) {
        free(pixels);
        snprintf(reason, reason_size, "cannot hash an observation");
        return EU4_EXECUTION_ERROR;
    }
    /* Content-addressed: the same bytes observed twice share one retained
       image, while the manifest keeps every operation/target boundary. */
    char name[128];
    snprintf(name, sizeof(name), "observation-%s.bgra", digest);
    status = write_named(out_dir, name, pixels, bytes, reason, reason_size);
    free(pixels);
    if (status != EU4_OK) return status;
    [records addObject:@{@"operation": @(request->operation),
                         @"target": @(request->target),
                         @"width": @(definition->width),
                         @"height": @(definition->height),
                         @"layout": @"BGRA8",
                         @"origin": @"lower_left",
                         @"sha256": @(digest),
                         @"file": @(name)}];
    return EU4_OK;
}

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        const Eu4ObservationSchedule *observations,
                        Eu4GlIdentity *identity, char *reason,
                        size_t reason_size) {
    Eu4Status status = eu4_observation_schedule_check(workload, observations,
                                                      reason, reason_size);
    if (status != EU4_OK) return status;
    void *context = NULL;
    void *format = NULL;
    status = eu4_gl_context_open(&context, &format, reason, reason_size);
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
    NSMutableArray *records = [NSMutableArray array];
    size_t operations = eu4_workload_operation_count(workload);
    size_t next_observation = 0;
    for (size_t i = 0; status == EU4_OK && i < operations; i++) {
        eu4_observer_operation((uint32_t)i);
        status = gl_execute_operation(resources, i, reason, reason_size);
        while (status == EU4_OK && observations != NULL &&
               next_observation < observations->count &&
               observations->items[next_observation].operation == i) {
            status = observe(workload, resources, out_dir,
                             &observations->items[next_observation], records,
                             reason, reason_size);
            next_observation++;
        }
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
                uint32_t output_index =
                    workload->operations != NULL ? workload->output_target : 0;
                return gl_read_target(resources, output_index, pixels, reason,
                                      reason_size);
            },
            reason, reason_size);
    }
    if (observations != NULL && observations->count > 0) {
        char detail[512] = {0};
        Eu4Status manifest = write_observation_manifest(
            out_dir, status == EU4_OK ? @"completed" : @"failed", records,
            detail, sizeof(detail));
        if (status == EU4_OK && manifest != EU4_OK) {
            status = manifest;
            snprintf(reason, reason_size, "%s", detail);
        }
    }
    gl_release(resources);
    eu4_gl_context_close(context, format);
    return status;
}
