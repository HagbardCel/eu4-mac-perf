/* OpenGL execution adapter: one implementation for development and trust. */
#define GL_SILENCE_DEPRECATION
#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "gl/context.h"
#include "gl/drawable.h"
#include "gl/readback.h"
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
    return eu4_gl_context_open_impl(context_out, format_out, reason, reason_size);
}

void eu4_gl_context_close(void *context, void *pixel_format) {
    eu4_gl_context_close_impl(context, pixel_format);
}

/* Read one target and retain it with a digest. The readback path is the same
 * one used for the final result; observation never changes the resources. */
static Eu4Status observe(const Eu4Workload *workload,
                         Eu4GlResources *resources, const char *out_dir,
                         const Eu4Observation *request, NSMutableArray *records,
                         char *reason, size_t reason_size) {
    Eu4Observation item = *request;
    Eu4ObservationExtent extent;
    if (!eu4_observation_resource(workload, &item, &extent)) return EU4_INVALID_INPUT;
    size_t bytes = (size_t)extent.width * extent.height * 4u;
    uint8_t *pixels = (uint8_t *)malloc(bytes);
    if (!pixels) {
        snprintf(reason, reason_size, "out of memory for an observation");
        return EU4_EXECUTION_ERROR;
    }
    Eu4Status status = extent.target_backing >= 0
        ? gl_read_target(resources, extent.target_backing, pixels, reason, reason_size)
        : gl_read_texture(resources, item.target, item.level, pixels, reason, reason_size);
    if (status == EU4_OK)
        status = retain_observation(out_dir, item, extent.width, extent.height,
                                    @"BGRA8", @"lower_left", pixels, bytes, records, reason, reason_size);
    free(pixels);
    return status;
}

Eu4Status eu4_replay_gl(const Eu4Workload *workload, const char *out_dir,
                        const Eu4ObservationSchedule *observations,
                        Eu4GlIdentity *identity, char *reason,
                        size_t reason_size) {
    Eu4Status status = eu4_workload_check_observations(workload, observations,
                                                      reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Target *drawable_target = NULL;
    for (size_t i = 0; i < workload->target_count; i++) {
        if (workload->targets[i].drawable) {
            drawable_target = &workload->targets[i];
            break;
        }
    }
    void *context = NULL;
    void *format = NULL;
    Eu4GlNativeDrawable *drawable = nullptr;
    if (drawable_target != NULL) {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
        Eu4GlDrawableSpec spec = {};
        spec.width = (int32_t)drawable_target->width;
        spec.height = (int32_t)drawable_target->height;
        spec.samples = (int32_t)(drawable_target->samples > 1 ? drawable_target->samples : 1);
        spec.depth_bits = (int32_t)drawable_target->depth_bits;
        spec.stencil_bits = (int32_t)drawable_target->stencil_bits;
        spec.verify_attributes = 0;
        status = eu4_gl_native_drawable_open(&spec, &drawable, reason, reason_size);
        if (status != EU4_OK) return status;
    } else {
        status = eu4_gl_context_open(&context, &format, reason, reason_size);
        if (status != EU4_OK) return status;
        CGLSetCurrentContext((CGLContextObj)context);
    }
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
    size_t operations = workload->operation_count;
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
        if (status == EU4_OK && drawable != nullptr &&
            workload->operations[i].kind == EU4_OP_FRAME &&
            i + 1 < operations) {
            eu4_gl_native_drawable_flush(drawable);
        }
    }
    const Eu4Target *output = eu4_workload_output(workload);
    const bool bounded = observations && observations->bounded;
    if (status == EU4_OK && output == NULL) {
        status = EU4_INVALID_INPUT;
        snprintf(reason, reason_size, "the workload has no output attachment");
    }
    if (status == EU4_OK && !bounded) {
        status = readback_result(
            output->width, output->height, out_dir,
            [&](uint8_t *pixels) {
                uint32_t output_index = workload->output_target;
                return gl_read_target(resources, output_index, pixels, reason,
                                      reason_size);
            },
            reason, reason_size);
    }
    if (observations && (observations->count || bounded)) {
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
    if (drawable != nullptr) eu4_gl_native_drawable_close(&drawable);
    else eu4_gl_context_close(context, format);
    return status;
}
