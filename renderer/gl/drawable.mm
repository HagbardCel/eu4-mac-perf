/* Shared invisible native OpenGL drawable for replay and live shadow. */
#define GL_SILENCE_DEPRECATION
#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdio.h>
#include <string.h>

#include "gl/drawable.h"

struct Eu4GlNativeDrawable {
    void *window;
    void *view;
    void *context;
    Eu4GlDrawableSpec spec;
};

static NSWindow *window_of(Eu4GlNativeDrawable *drawable) {
    return (__bridge NSWindow *)drawable->window;
}
static NSOpenGLContext *context_of(Eu4GlNativeDrawable *drawable) {
    return (__bridge NSOpenGLContext *)drawable->context;
}

static void set_reason(char *reason, size_t size, const char *text) {
    if (reason != nullptr && size != 0) snprintf(reason, size, "%s", text);
}

static int query_int(GLenum name) {
    GLint value = 0;
    glGetIntegerv(name, &value);
    return value;
}

static void observe_spec(Eu4GlDrawableSpec *spec) {
    memset(spec, 0, sizeof *spec);
    spec->valid = 1;
    CGLContextObj context = CGLGetCurrentContext();
    GLint extent[2] = {0, 0};
    if (context != nullptr &&
        CGLGetParameter(context, kCGLCPSurfaceBackingSize, extent) == kCGLNoError) {
        spec->width = extent[0];
        spec->height = extent[1];
    }
    const int samples = query_int(GL_SAMPLES);
    spec->samples = samples > 1 ? samples : 1;
    spec->color_bits[0] = query_int(GL_RED_BITS);
    spec->color_bits[1] = query_int(GL_GREEN_BITS);
    spec->color_bits[2] = query_int(GL_BLUE_BITS);
    spec->color_bits[3] = query_int(GL_ALPHA_BITS);
    spec->depth_bits = query_int(GL_DEPTH_BITS);
    spec->stencil_bits = query_int(GL_STENCIL_BITS);
    if (spec->color_bits[0] == 8 && spec->color_bits[1] == 8 &&
        spec->color_bits[2] == 8 && spec->color_bits[3] == 8)
        spec->internal_format = GL_RGBA8;
    GLint encoding = GL_LINEAR;
    glGetFramebufferAttachmentParameteriv(
        GL_DRAW_FRAMEBUFFER, GL_BACK_LEFT,
        GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
    if (glGetError() == GL_NO_ERROR) {
        spec->color_encoding = encoding;
        spec->encoding_observed = 1;
    } else {
        spec->color_encoding = GL_LINEAR;
        spec->encoding_observed = 0;
    }
    spec->framebuffer_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) ? 1 : 0;
    spec->srgb = (spec->color_encoding == GL_SRGB ||
                  spec->internal_format == GL_SRGB8_ALPHA8) ? 1 : 0;
}

static bool spec_matches(const Eu4GlDrawableSpec *actual,
                         const Eu4GlDrawableSpec *expected,
                         char *reason, size_t reason_size) {
    if (actual->width != expected->width || actual->height != expected->height) {
        snprintf(reason, reason_size,
                 "OpenGL drawable extent %dx%d disagrees with declared %dx%d",
                 actual->width, actual->height, expected->width, expected->height);
        return false;
    }
    if (actual->samples != expected->samples) {
        snprintf(reason, reason_size,
                 "OpenGL drawable samples %d disagree with declared %d",
                 actual->samples, expected->samples);
        return false;
    }
    if (expected->verify_attributes) {
        for (int i = 0; i < 4; ++i) {
            if (actual->color_bits[i] != expected->color_bits[i]) {
                snprintf(reason, reason_size,
                         "OpenGL drawable color channel %d has %d bits, expected %d",
                         i, actual->color_bits[i], expected->color_bits[i]);
                return false;
            }
        }
        if (actual->depth_bits != expected->depth_bits ||
            actual->stencil_bits != expected->stencil_bits) {
            snprintf(reason, reason_size,
                     "OpenGL drawable depth/stencil %d/%d disagrees with declared %d/%d",
                     actual->depth_bits, actual->stencil_bits,
                     expected->depth_bits, expected->stencil_bits);
            return false;
        }
        if (!actual->encoding_observed ||
            actual->color_encoding != expected->color_encoding ||
            actual->internal_format != expected->internal_format ||
            actual->srgb != expected->srgb ||
            actual->framebuffer_srgb != expected->framebuffer_srgb) {
            snprintf(reason, reason_size,
                     "OpenGL drawable encoding %d/%d/%d/%d disagrees with declared %d/%d/%d/%d",
                     actual->color_encoding, actual->internal_format,
                     actual->srgb, actual->framebuffer_srgb,
                     expected->color_encoding, expected->internal_format,
                     expected->srgb, expected->framebuffer_srgb);
            return false;
        }
    }
    return true;
}

Eu4Status eu4_gl_native_drawable_open(const Eu4GlDrawableSpec *desired,
                                     Eu4GlNativeDrawable **out,
                                     char *reason, size_t reason_size) {
    if (desired == nullptr || out == nullptr || reason == nullptr ||
        reason_size == 0 || desired->width <= 0 || desired->height <= 0) {
        set_reason(reason, reason_size, "invalid OpenGL drawable request");
        return EU4_INVALID_INPUT;
    }
    *out = nullptr;
    if (![NSThread isMainThread]) {
        set_reason(reason, reason_size, "OpenGL drawable must be created on the main thread");
        return EU4_UNSUPPORTED;
    }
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
    if (desired->depth_bits > 0) {
        attrs[n++] = NSOpenGLPFADepthSize;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)desired->depth_bits;
    }
    if (desired->stencil_bits > 0) {
        attrs[n++] = NSOpenGLPFAStencilSize;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)desired->stencil_bits;
    }
    if (desired->samples > 1) {
        attrs[n++] = NSOpenGLPFASampleBuffers;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)1;
        attrs[n++] = NSOpenGLPFASamples;
        attrs[n++] = (NSOpenGLPixelFormatAttribute)desired->samples;
    }
    attrs[n++] = (NSOpenGLPixelFormatAttribute)0;
    NSOpenGLPixelFormat *format = [[NSOpenGLPixelFormat alloc] initWithAttributes:attrs];
    if (format == nil) {
        set_reason(reason, reason_size,
                   "no legacy OpenGL drawable pixel format matches the target");
        return EU4_UNSUPPORTED;
    }
    NSRect frame = NSMakeRect(-4000, -4000, (CGFloat)desired->width,
                              (CGFloat)desired->height);
    NSWindow *window = [[NSWindow alloc] initWithContentRect:frame
        styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
    NSOpenGLView *view = [[NSOpenGLView alloc]
        initWithFrame:NSMakeRect(0, 0, (CGFloat)desired->width, (CGFloat)desired->height)
          pixelFormat:format];
    if (window == nil || view == nil) {
        if (window != nil) [window orderOut:nil];
        set_reason(reason, reason_size, "could not allocate OpenGL drawable view");
        return EU4_EXECUTION_ERROR;
    }
    NSOpenGLContext *context = [[NSOpenGLContext alloc] initWithFormat:format
                                                         shareContext:nil];
    if (context == nil) {
        [window orderOut:nil];
        set_reason(reason, reason_size, "no OpenGL drawable context is available");
        return EU4_UNSUPPORTED;
    }
    view.openGLContext = context;
    [view setWantsBestResolutionOpenGLSurface:NO];
    [window setContentView:view];
    [window setAlphaValue:0.0];
    [window setIgnoresMouseEvents:YES];
    [window setSharingType:NSWindowSharingNone];
    [window setCollectionBehavior:NSWindowCollectionBehaviorTransient |
                                  NSWindowCollectionBehaviorIgnoresCycle];
    [window orderBack:nil];
    [context setView:view];
    [context makeCurrentContext];
    CGLContextObj cgl = (CGLContextObj)[context CGLContextObj];
    GLint dim[2] = {(GLint)desired->width, (GLint)desired->height};
    if (cgl == NULL ||
        CGLSetParameter(cgl, kCGLCPSurfaceBackingSize, dim) != kCGLNoError ||
        CGLEnable(cgl, kCGLCESurfaceBackingSize) != kCGLNoError) {
        [NSOpenGLContext clearCurrentContext];
        [window orderOut:nil];
        set_reason(reason, reason_size,
                   "could not establish OpenGL drawable backing size");
        return EU4_UNSUPPORTED;
    }
    [context update];
    GLint actual_extent[2] = {0, 0};
    if (CGLGetParameter(cgl, kCGLCPSurfaceBackingSize, actual_extent) != kCGLNoError ||
        actual_extent[0] != dim[0] || actual_extent[1] != dim[1]) {
        [NSOpenGLContext clearCurrentContext];
        [window orderOut:nil];
        snprintf(reason, reason_size,
                 "OpenGL drawable backing size %dx%d disagrees with declared %dx%d",
                 actual_extent[0], actual_extent[1], desired->width, desired->height);
        return EU4_UNSUPPORTED;
    }
    if (desired->verify_attributes) {
        if (desired->framebuffer_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
        else glDisable(GL_FRAMEBUFFER_SRGB);
    }
    Eu4GlDrawableSpec actual;
    observe_spec(&actual);
    if (!spec_matches(&actual, desired, reason, reason_size)) {
        [NSOpenGLContext clearCurrentContext];
        [window orderOut:nil];
        return EU4_UNSUPPORTED;
    }
    auto *drawable = new Eu4GlNativeDrawable{};
    drawable->window = (__bridge_retained void *)window;
    drawable->view = (__bridge_retained void *)view;
    drawable->context = (__bridge_retained void *)context;
    drawable->spec = actual;
    *out = drawable;
    return EU4_OK;
}

void eu4_gl_native_drawable_close(Eu4GlNativeDrawable **drawable) {
    if (drawable == nullptr || *drawable == nullptr) return;
    Eu4GlNativeDrawable *item = *drawable;
    *drawable = nullptr;
    NSOpenGLContext *context = context_of(item);
    NSWindow *window = window_of(item);
    CGLContextObj cgl = (CGLContextObj)[context CGLContextObj];
    if (CGLGetCurrentContext() == cgl) [NSOpenGLContext clearCurrentContext];
    [context clearDrawable];
    [window orderOut:nil];
    context = nil;
    window = nil;
    CFRelease(item->window);
    CFRelease(item->view);
    CFRelease(item->context);
    delete item;
}

void *eu4_gl_native_drawable_context(Eu4GlNativeDrawable *drawable) {
    if (drawable == nullptr) return nullptr;
    return (void *)(CGLContextObj)[context_of(drawable) CGLContextObj];
}

int eu4_gl_native_drawable_make_current(Eu4GlNativeDrawable *drawable) {
    if (drawable == nullptr) return 0;
    [context_of(drawable) makeCurrentContext];
    return CGLGetCurrentContext() == (CGLContextObj)[context_of(drawable) CGLContextObj];
}

void eu4_gl_native_drawable_flush(Eu4GlNativeDrawable *drawable) {
    if (drawable == nullptr) return;
    [context_of(drawable) makeCurrentContext];
    [context_of(drawable) flushBuffer];
}
