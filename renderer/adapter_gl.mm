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
#include "gl/backend.h"
#include "sha256.h"

/* The trusted observer supplies the per-draw state observation. It is absent
 * from the direct-native control, which links this adapter without the
 * observer; the weak default keeps one adapter implementation and is overridden
 * by the observer's strong definition in the trusted host. */
extern "C" __attribute__((weak)) void eu4_observer_operation(uint32_t operation) {
    (void)operation;
}

typedef struct {
    NSWindow *window;
    NSOpenGLView *view;
    NSOpenGLContext *context;
} Eu4GlDrawable;

static Eu4Status open_drawable_context(const Eu4Target *target,
                                       Eu4GlDrawable *out, char *reason,
                                       size_t reason_size) {
    *out = (Eu4GlDrawable){nil, nil, nil};
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    NSOpenGLPixelFormatAttribute attrs[24];
    size_t n = 0;
    attrs[n++] = NSOpenGLPFAOpenGLProfile;
    attrs[n++] = NSOpenGLProfileVersionLegacy;
    attrs[n++] = NSOpenGLPFAAccelerated;
    attrs[n++] = NSOpenGLPFADoubleBuffer;
    attrs[n++] = NSOpenGLPFAColorSize;
    attrs[n++] = (NSOpenGLPixelFormatAttribute)24;
    attrs[n++] = NSOpenGLPFAAlphaSize;
    attrs[n++] = (NSOpenGLPixelFormatAttribute)8;
    if (target->depth_bits > 0) {
        attrs[n++] = NSOpenGLPFADepthSize;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)target->depth_bits;
    }
    if (target->stencil_bits > 0) {
        attrs[n++] = NSOpenGLPFAStencilSize;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)target->stencil_bits;
    }
    if (target->samples > 1) {
        attrs[n++] = NSOpenGLPFASampleBuffers;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)1;
        attrs[n++] = NSOpenGLPFASamples;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)target->samples;
    }
    attrs[n++] = (NSOpenGLPixelFormatAttribute)0;
    NSOpenGLPixelFormat *pf = [[NSOpenGLPixelFormat alloc] initWithAttributes:attrs];
    if (pf == nil) {
        snprintf(reason, reason_size,
                 "no legacy OpenGL drawable pixel format matches the target");
        return EU4_UNSUPPORTED;
    }
    NSRect frame = NSMakeRect(-4000, -4000, (CGFloat)target->width,
                              (CGFloat)target->height);
    NSWindow *window = [[NSWindow alloc]
        initWithContentRect:frame
                  styleMask:NSWindowStyleMaskBorderless
                    backing:NSBackingStoreBuffered
                      defer:NO];
    NSOpenGLView *view = [[NSOpenGLView alloc]
        initWithFrame:NSMakeRect(0, 0, (CGFloat)target->width,
                                 (CGFloat)target->height)
          pixelFormat:pf];
    if (window == nil || view == nil) {
        snprintf(reason, reason_size, "could not allocate OpenGL drawable view");
        return EU4_EXECUTION_ERROR;
    }
    [view setWantsBestResolutionOpenGLSurface:NO];
    [window setContentView:view];
    [window setAlphaValue:0.0];
    [window setIgnoresMouseEvents:YES];
    [window setSharingType:NSWindowSharingNone];
    [window setCollectionBehavior:NSWindowCollectionBehaviorTransient |
                                  NSWindowCollectionBehaviorIgnoresCycle];
    [window orderBack:nil];
    NSOpenGLContext *context = [view openGLContext];
    if (context == nil) {
        [window orderOut:nil];
        snprintf(reason, reason_size, "no OpenGL drawable context is available");
        return EU4_UNSUPPORTED;
    }
    [context setView:view];
    [context makeCurrentContext];
    CGLContextObj cgl = (CGLContextObj)[context CGLContextObj];
    GLint dim[2] = {(GLint)target->width, (GLint)target->height};
    if (cgl == NULL ||
        CGLSetParameter(cgl, kCGLCPSurfaceBackingSize, dim) != kCGLNoError ||
        CGLEnable(cgl, kCGLCESurfaceBackingSize) != kCGLNoError) {
        [NSOpenGLContext clearCurrentContext];
        [window orderOut:nil];
        snprintf(reason, reason_size,
                 "could not establish OpenGL drawable backing size");
        return EU4_UNSUPPORTED;
    }
    [context update];
    GLint actual[2] = {0, 0};
    if (CGLGetParameter(cgl, kCGLCPSurfaceBackingSize, actual) != kCGLNoError ||
        actual[0] != dim[0] || actual[1] != dim[1]) {
        [NSOpenGLContext clearCurrentContext];
        [window orderOut:nil];
        snprintf(reason, reason_size,
                 "OpenGL drawable backing size %dx%d disagrees with declared %ux%u",
                 actual[0], actual[1], target->width, target->height);
        return EU4_UNSUPPORTED;
    }
    out->window = window;
    out->view = view;
    out->context = context;
    return EU4_OK;
}

static void close_drawable_context(Eu4GlDrawable *drawable) {
    [NSOpenGLContext clearCurrentContext];
    if (drawable->window != nil) [drawable->window orderOut:nil];
    drawable->context = nil;
    drawable->view = nil;
    drawable->window = nil;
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
        &workload->targets[request->target];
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
    status = retain_observation(out_dir, request->operation, request->target,
                                definition->width, definition->height,
                                @"lower_left", pixels, bytes, records, reason,
                                reason_size);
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
    Eu4GlDrawable drawable = {nil, nil, nil};
    if (drawable_target != NULL) {
        status = open_drawable_context(drawable_target, &drawable, reason,
                                       reason_size);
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
        if (status == EU4_OK && drawable.context != nil &&
            workload->operations[i].kind == EU4_OP_FRAME &&
            i + 1 < operations) {
            [drawable.context flushBuffer];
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
                uint32_t output_index = workload->output_target;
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
    if (drawable.context != nil) close_drawable_context(&drawable);
    else eu4_gl_context_close(context, format);
    return status;
}
