/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator on shallow trial copies,
 * and renders through the ordinary validator and adapter. The test suite
 * compares the rendered bytes with the serialized execution of the fixture.
 * This is a test host, not a maintained execution mode. */
#define GL_SILENCE_DEPRECATION
#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <objc/runtime.h>

#include <dlfcn.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "draw_semantics.h"

extern "C" void eu4_observer_configure(const char *output_dir, int omit,
                                       const Eu4Observation *observations,
                                       size_t count);
extern "C" void eu4_observer_operation(uint32_t operation);
extern "C" void eu4_observed_draw_arrays(GLenum mode, GLint first,
                                          GLsizei count);
#include "gl/backend.h"
#include "metal/backend.h"
#include "workload.h"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "../validation/lifecycle_fixture.h"

static Eu4Bytes borrowed(NSData *data) {
    Eu4Bytes bytes = {(const uint8_t *)data.bytes, data.length};
    return bytes;
}

static NSData *read_blob(NSString *directory, const char *name) {
    NSData *data = [NSData dataWithContentsOfFile:
                    [directory stringByAppendingPathComponent:
                     [NSString stringWithUTF8String:name]]];
    return data.length > 0 ? data : nil;
}

/* The shared typed fixture: one canonical one-operation workload over target,
 * seed, vertex buffer and interleaved attributes. Capture extends the operation
 * with program, texture, sampler and uniform descriptors. */
static void fill_shared_workload(Eu4Workload *workload, Eu4Target *target,
                                 Eu4Program *program, Eu4Operation *operation,
                                 NSData *seed, NSData *vertices,
                                 Eu4Buffer *buffers, Eu4Attribute *attributes) {
    buffers[0] = (Eu4Buffer){.bytes = borrowed(vertices)};
    attributes[0] = (Eu4Attribute){
        .location = 0, .name = "in_POSITION", .enabled = true, .components = 2,
        .gl_type = 0x1406u, .stride = 20, .buffer_index = 0};
    attributes[1] = (Eu4Attribute){
        .location = 1, .name = "in_TINT", .enabled = true, .components = 3,
        .gl_type = 0x1406u, .stride = 20, .offset = 8, .buffer_index = 0};
    *target = (Eu4Target){
        .width = 4, .height = 4, .internal_format = 0x8058u, .samples = 1,
        .color_bits = {8, 8, 8, 8}, .color_texture = -1,
        .initialization = EU4_ATTACHMENT_SEED,
        .initial_layout = EU4_LAYOUT_BGRA8,
        .initial_origin = EU4_ORIGIN_LOWER_LEFT,
        .initial_color = borrowed(seed),
    };
    memset(program, 0, sizeof(*program));
    memset(operation, 0, sizeof(*operation));
    operation->kind = EU4_OP_DRAW;
    Eu4DrawOperation *draw = &operation->value.draw;
    draw->draw = (Eu4Draw){.mode = 4, .count = 6,
                           .index_buffer = EU4_NO_BUFFER,
                           .instance_count = 1};
    draw->state = (Eu4State){
        .blend_src_rgb = 1, .blend_dst_rgb = 0,
        .blend_src_alpha = 1, .blend_dst_alpha = 0,
        .blend_eq_rgb = 0x8006u, .blend_eq_alpha = 0x8006u,
        .color_mask = {1, 1, 1, 1},
        .depth_func = 0x0203u, .depth_range = {0.0f, 1.0f},
        .stencil_func = 0x0207u, .stencil_value_mask = 0xFFFFFFFFu,
        .stencil_fail = 0x1E00u, .stencil_zfail = 0x1E00u,
        .stencil_zpass = 0x1E00u, .stencil_write_mask = 0xFFFFFFFFu,
        .cull_mode = 0x0405u, .front_face = 0x0901u,
        .polygon_mode_front = 0x1B02u, .polygon_mode_back = 0x1B02u,
        .alpha_func = 0x0206u, .alpha_ref = 1.0f,
        .scissor_box = {0, 0, 4, 4}, .viewport = {0, 0, 4, 4},
        .multisample = true, .gl_captured = true,
    };
    draw->attributes = attributes;
    draw->attribute_count = 2;
    *workload = (Eu4Workload){
        .buffers = buffers, .buffer_count = 1,
        .targets = target, .target_count = 1,
        .programs = program, .program_count = 1,
        .operations = operation, .operation_count = 1,
        .output_target = 0,
    };
}

typedef struct {
    Eu4Workload workload;
    Eu4Target target;
    Eu4Program program;
    Eu4Operation operation;
    Eu4Attribute attributes[2];
    Eu4Buffer buffers[2];
} Trial;

static void reset_fixture(Trial *trial, const Trial *source) {
    trial->target = source->target;
    trial->program = source->program;
    trial->operation = source->operation;
    trial->attributes[0] = source->attributes[0];
    trial->attributes[1] = source->attributes[1];
    trial->buffers[0] = source->buffers[0];
    trial->buffers[1] = source->buffers[1];
    trial->workload = source->workload;
    trial->workload.targets = &trial->target;
    trial->workload.programs = &trial->program;
    trial->workload.operations = &trial->operation;
    trial->workload.buffers = trial->buffers;
    trial->operation.value.draw.attributes = trial->attributes;
}

static void expect_status(const char *label, const Eu4Workload *workload,
                          Eu4Status expected, const char *fragment,
                          int *failures) {
    char detail[512] = {0};
    Eu4Status actual = eu4_workload_validate(workload, detail, sizeof(detail));
    if (actual != expected || (fragment != NULL && strstr(detail, fragment) == NULL)) {
        fprintf(stderr, "control '%s': expected %d and '%s', got %d (%s)\n",
                label, (int)expected, fragment ? fragment : "", (int)actual, detail);
        (*failures)++;
    }
}



static bool g_fail_metal_encoder = false;
static IMP g_metal_encoder_original = NULL;

static id fail_metal_encoder(id buffer, SEL command,
                             MTLRenderPassDescriptor *descriptor) {
    if (g_fail_metal_encoder) return nil;
    return ((id (*)(id, SEL, id))g_metal_encoder_original)(buffer, command,
                                                           descriptor);
}

static const struct {
    size_t index;
    Eu4Status expected;
} kCursorSequence[] = {
    {1, EU4_INVALID_INPUT}, {0, EU4_OK}, {0, EU4_INVALID_INPUT}, {1, EU4_OK}};

/* Injected-interception control. The capture workload is built as canonical
 * typed state and prepared through the ordinary backend; only the three direct
 * submissions and the scratch binding state around them are test-local. */
static const GLenum kStateKeys[] = {
    GL_ACTIVE_TEXTURE, GL_TEXTURE_BINDING_2D, GL_ARRAY_BUFFER_BINDING,
    GL_PIXEL_PACK_BUFFER_BINDING, GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH,
    GL_PACK_SKIP_PIXELS, GL_PACK_SKIP_ROWS, GL_PACK_SWAP_BYTES, GL_READ_BUFFER,
    GL_DRAW_BUFFER, GL_CURRENT_PROGRAM, GL_DRAW_FRAMEBUFFER_BINDING,
    GL_READ_FRAMEBUFFER_BINDING,
};
#define STATE_COUNT (sizeof(kStateKeys) / sizeof(kStateKeys[0]))

static void snapshot_state(GLint *values) {
    for (size_t i = 0; i < STATE_COUNT; i++) glGetIntegerv(kStateKeys[i], &values[i]);
    for (size_t unit = 0; unit < 2; unit++) {
        glActiveTexture((GLenum)(GL_TEXTURE0 + unit));
        glGetIntegerv(GL_TEXTURE_BINDING_2D, &values[STATE_COUNT + unit]);
    }
    glActiveTexture((GLenum)values[0]);
}

static void establish_scratch(GLuint scratch_texture, GLuint scratch_buffer,
                              GLuint pack_buffer) {
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, scratch_texture);
    glBindBuffer(GL_ARRAY_BUFFER, scratch_buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, pack_buffer);
    glReadBuffer(GL_NONE);
    glPixelStorei(GL_PACK_ALIGNMENT, 8);
    glPixelStorei(GL_PACK_ROW_LENGTH, 2);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 1);
    glPixelStorei(GL_PACK_SKIP_ROWS, 1);
    glPixelStorei(GL_PACK_SWAP_BYTES, 1);
}

/* Controlled reference readback through the ordinary backend operation. The
 * fixture controls its own context, so it need not preserve the non-default
 * state; the caller re-establishes it before the next observation. */
static int read_target(Eu4GlResources *resources, const char *path) {
    uint8_t pixels[64];
    char reason[256] = {0};
    if (gl_read_target(resources, 0, pixels, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "capture control readback failed: %s\n", reason);
        return 0;
    }
    NSData *data = [NSData dataWithBytes:pixels length:sizeof(pixels)];
    return [data writeToFile:[NSString stringWithUTF8String:path] atomically:NO];
}

enum class CaptureControl { Single, Continuous, Unpack, Metadata };

static int run_capture_control(NSString *input, NSString *output, int depth,
                               int rgb_texture, CaptureControl control) {
    NSData *seed __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/seed.bgra");
    NSData *vertices __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/vertex.bin");
    NSData *texture __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/capture-texture.rgba");
    NSData *vertex_source __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/capture.vert");
    NSData *fragment_source __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/capture.frag");
    if (seed.length != 64 || vertices.length != 120 || texture.length != 16 ||
        vertex_source.length == 0 || fragment_source.length == 0) {
        fprintf(stderr, "capture control fixture inputs are incomplete\n");
        return 4;
    }
    void *context = NULL, *pixel_format = NULL;
    char reason[512] = {0};
    if (eu4_gl_context_open(&context, &pixel_format, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "capture control: %s\n", reason);
        return 4;
    }
    CGLSetCurrentContext((CGLContextObj)context);

    Eu4Buffer buffers[2] = {};
    Eu4Attribute attributes[3] = {};
    Eu4TextureLevel levels[2] = {{
        .level = 0, .width = 2, .height = 2, .internal_format = 0x8058u,
        .layout = EU4_LAYOUT_RGBA8, .compressed = false, .row_stride = 8,
        .data = borrowed(texture),
    }};
    /* An allocated but unused 1x1 level: acquisition retains level zero only. */
    levels[1] = (Eu4TextureLevel){
        .level = 1, .width = 1, .height = 1, .internal_format = 0x8058u,
        .layout = EU4_LAYOUT_RGBA8, .compressed = false, .row_stride = 4,
        .data = {(const uint8_t *)texture.bytes, 4},
    };
    Eu4Texture textures[1] = {{.target = 0x0DE1u, .base_level = 0,
                               .max_level = 0, .levels = levels,
                               .level_count = 2}};
    Eu4SamplerState sampler = {
        .min_filter = 0x2600u, .mag_filter = 0x2600u, .wrap_s = 0x812Fu,
        .wrap_t = 0x812Fu, .wrap_r = 0x812Fu, .min_lod = -1000.0f,
        .max_lod = 1000.0f, .lod_bias = 0.0f, .compare_mode = 0,
        .compare_func = 0x0203u, .anisotropy = 1.0f, .gl_sampler_captured = true,
    };
    Eu4TextureBinding bindings[2] = {
        {.unit = 0, .texture_index = 0, .sampler = sampler},
        {.unit = 1, .texture_index = 0, .sampler = sampler},
    };
    Eu4SamplerBinding samplers[2] = {{.name = "MapSampler", .unit = 0},
                                     {.name = "OtherSampler", .unit = 1}};
    float scale = 0.1f;
    Eu4Uniform uniforms[1] = {
        {.name = "u_Scale", .scalar = EU4_UNIFORM_FLOAT, .rows = 1,
         .columns = 1, .elements = 1,
         .data = {(const uint8_t *)&scale, sizeof(scale)}},
    };
    Eu4Workload workload;
    Eu4Target target;
    Eu4Program program;
    Eu4Operation operation;
    fill_shared_workload(&workload, &target, &program, &operation, seed,
                         vertices, buffers, attributes);
    Eu4DrawOperation *draw = &operation.value.draw;
    /* The capture fixture carries one active generic attribute so the raw
       acquisition-to-verification path exercises the constant representation. */
    attributes[2] = (Eu4Attribute){
        .location = 2, .name = "in_CONST", .enabled = false, .components = 4,
        .buffer_index = EU4_NO_BUFFER, .constant = true,
        .constant_value = {1.0f, 1.0f, 1.0f, 1.0f}};
    draw->attribute_count = 3;
    program = (Eu4Program){.vertex = borrowed(vertex_source),
                           .fragment = borrowed(fragment_source)};
    draw->uniforms = uniforms;
    draw->uniform_count = 1;
    workload.textures = textures;
    workload.texture_count = 1;
    draw->texture_bindings = bindings;
    draw->texture_binding_count = 2;
    draw->samplers = samplers;
    draw->sampler_count = 2;
    draw->state.blend = true;
    draw->state.blend_src_rgb = 1;
    draw->state.blend_dst_rgb = 1;
    draw->state.blend_src_alpha = 1;
    draw->state.blend_dst_alpha = 1;
    if (depth) {
        target.depth_bits = 32;
        target.initial_depth_present = true;
        target.initial_depth = 1.0f;
    }
    eu4_workload_set_shader_identities(&program);
    if (eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "capture control workload invalid: %s\n", reason);
        eu4_gl_context_close(context, pixel_format);
        return 4;
    }
    Eu4GlResources *resources = NULL;
    if (gl_prepare(&workload, &resources, reason, sizeof(reason)) != EU4_OK ||
        gl_bind(resources, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "capture control preparation failed: %s\n", reason);
        gl_release(resources);
        eu4_gl_context_close(context, pixel_format);
        return 4;
    }

    GLuint scratch_texture = 0, scratch_buffer = 0, pack_buffer = 0;
    GLuint rgb = 0;
    glGenTextures(1, &scratch_texture);
    glGenBuffers(1, &scratch_buffer);
    glBindBuffer(GL_ARRAY_BUFFER, scratch_buffer);
    glBufferData(GL_ARRAY_BUFFER, 16, NULL, GL_STATIC_DRAW);
    glGenBuffers(1, &pack_buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, pack_buffer);
    glBufferData(GL_PIXEL_PACK_BUFFER, 64, NULL, GL_STATIC_DRAW);
    if (rgb_texture) {
        glGenTextures(1, &rgb);
        glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_2D, rgb);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA16, 2, 2, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, texture.bytes);
        glActiveTexture(GL_TEXTURE3);
    }

    int failures = 0;
    auto read = [&](const char *name) {
        char path[4096];
        snprintf(path, sizeof(path), "%s/%s.bgra", output.UTF8String, name);
        if (!read_target(resources, path)) failures++;
    };
    establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
    glDrawArrays(GL_TRIANGLES, 0, 6);
    read("unselected");

    GLint before[STATE_COUNT + 2], after[STATE_COUNT + 2];
    auto check = [&](const char *name) {
        snapshot_state(after);
        for (size_t key = 0; key < STATE_COUNT + 2; key++) {
            if (before[key] == after[key]) continue;
            fprintf(stderr, "%s state %zu changed from %d to %d\n",
                    name, key, before[key], after[key]);
            failures++;
        }
        read(name);
    };
    establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
    snapshot_state(before);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    check("selected");

    if (control != CaptureControl::Single) {
        GLint vertex_buffer = 0;
        glGetVertexAttribiv(0, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &vertex_buffer);
        glBindBuffer(GL_ARRAY_BUFFER, (GLuint)vertex_buffer);
        void *framework = dlopen("/System/Library/Frameworks/OpenGL.framework/OpenGL", RTLD_LAZY);
        auto update = framework ? reinterpret_cast<decltype(&glBufferSubData)>(
            dlsym(framework, "glBufferSubDataARB")) : nullptr;
        auto draw_base = framework ? reinterpret_cast<decltype(&glDrawElementsBaseVertex)>(
            dlsym(framework, "glDrawElementsBaseVertex")) : nullptr;
        if (!update || !draw_base) {
            fprintf(stderr, "cannot resolve the original buffer update or base-vertex draw\n");
            return 4;
        }
        const float black[3] = {};
        for (size_t i = 0; i < 6; i++)
            update(GL_ARRAY_BUFFER, (i * 5 + 2) * sizeof(float), sizeof(black), black);
        GLuint index = 0;
        const GLushort indices[] = {0xffff, 3, 4, 5};
        glGenBuffers(1, &index);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, sizeof(indices), indices, GL_STATIC_DRAW);
        establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
        snapshot_state(before);
        draw_base(GL_TRIANGLES, 3, GL_UNSIGNED_SHORT,
                  reinterpret_cast<const void *>(sizeof(GLushort)), -3);
        dlclose(framework);
        check("indexed");
        glDeleteBuffers(1, &index);
        establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, 0, 1, 1);
        glColorMask(GL_TRUE, GL_FALSE, GL_FALSE, GL_FALSE);
        glClearColor(1, 0, 0, 0);
        snapshot_state(before);
        glClear(GL_COLOR_BUFFER_BIT);
        check("final");
        if (control == CaptureControl::Unpack) {
            GLint attachment = 0;
            const GLubyte blue[] = {0, 0, 255, 255};
            glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &attachment);
            glBindTexture(GL_TEXTURE_2D, (GLuint)attachment);
            glBindBuffer(GL_PIXEL_UNPACK_BUFFER, scratch_buffer);
            glBufferData(GL_PIXEL_UNPACK_BUFFER, sizeof(blue), blue, GL_STATIC_DRAW);
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
            glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
            read("after-boundary");
        } else if (control == CaptureControl::Metadata) {
            glBindBuffer(GL_ARRAY_BUFFER, scratch_buffer);
            const float changed = 0.5;
            for (size_t i = 0; i < 220000; ++i)
                glBufferSubData(GL_ARRAY_BUFFER, 0, sizeof(changed), &changed);
            glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
            glClearColor(0, 0, 1, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            read("after-boundary");
        }
        glClear(0);
    } else {
        establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        check("final");
    }

    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, 0);
    glDeleteBuffers(1, &pack_buffer);
    glDeleteBuffers(1, &scratch_buffer);
    glDeleteTextures(1, &scratch_texture);
    if (rgb != 0) glDeleteTextures(1, &rgb);
    gl_release(resources);
    eu4_gl_context_close(context, pixel_format);
    return failures == 0 ? 0 : 4;
}

/* Trusted-observer safety control: a native cube whose faces have different
 * extents must be refused before any face payload is allocated or read. */
static GLuint compile_control_program(const char *vertex_source,
                                      const char *fragment_source) {
    GLuint vertex = glCreateShader(GL_VERTEX_SHADER);
    GLuint fragment = glCreateShader(GL_FRAGMENT_SHADER);
    glShaderSource(vertex, 1, &vertex_source, NULL);
    glShaderSource(fragment, 1, &fragment_source, NULL);
    glCompileShader(vertex);
    glCompileShader(fragment);
    GLuint program = glCreateProgram();
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glLinkProgram(program);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    return program;
}

static int run_drawable_capture_control(bool startup_msaa = false, bool engine_present = false,
                                        bool engine_present_failure = false,
                                        bool engine_present_plain = false) {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-10000, -10000, 4, 4)
        styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
    const NSOpenGLPixelFormatAttribute base_attrs[] = {
        NSOpenGLPFADoubleBuffer, NSOpenGLPFAColorSize, 24, NSOpenGLPFAAlphaSize, 8, 0,
    };
    const NSOpenGLPixelFormatAttribute msaa_attrs[] = {
        NSOpenGLPFADoubleBuffer, NSOpenGLPFAColorSize, 24, NSOpenGLPFAAlphaSize, 8,
        NSOpenGLPFAMultisample, NSOpenGLPFASampleBuffers, 1, NSOpenGLPFASamples, 4, 0,
    };
    NSOpenGLPixelFormat *base_fmt = [[NSOpenGLPixelFormat alloc] initWithAttributes:base_attrs];
    NSOpenGLPixelFormat *format = startup_msaa
        ? [[NSOpenGLPixelFormat alloc] initWithAttributes:msaa_attrs] : base_fmt;
    NSOpenGLContext *drawable = [[NSOpenGLContext alloc] initWithFormat:format shareContext:nil];
    if (!drawable) return 4;
    const char *probe_mode = getenv("EU4_TEST_STARTUP_PROBE");
    const bool shared_probe = probe_mode && std::strcmp(probe_mode, "shared-glend") == 0;
    const bool noclear_probe = probe_mode && std::strcmp(probe_mode, "noclear-glend") == 0;
    const bool resource_failure_probe = probe_mode && std::strcmp(probe_mode, "resource-fail") == 0;
    NSOpenGLContext *probe = startup_msaa
        ? [[NSOpenGLContext alloc] initWithFormat:(shared_probe ? format : base_fmt)
                                     shareContext:(shared_probe ? drawable : nil)] : nil;
    if (probe) {
        GLint max_tex = 0;
        [probe makeCurrentContext];
        glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_tex);
        if (probe_mode && (std::strcmp(probe_mode, "glend") == 0 || shared_probe || noclear_probe)) {
            GLuint tex = 0;
            uint32_t px = 0xffffffffu;
            glGenTextures(1, &tex);
            glBindTexture(GL_TEXTURE_2D, tex);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE, &px);
            glBegin(GL_TRIANGLES);
            glVertex2f(0.0f, 0.0f);
            glVertex2f(1.0f, 0.0f);
            glVertex2f(0.0f, 1.0f);
            glEnd();
            if (!shared_probe) glDeleteTextures(1, &tex);
        } else if (resource_failure_probe) {
            const GLuint program = compile_control_program(
                "#version 120\nattribute vec2 Position; void main(){gl_Position=vec4(Position,0,1);}",
                "#version 120\nuniform vec4 ProbeTint; void main(){gl_FragColor=ProbeTint;}");
            const GLint position = glGetAttribLocation(program, "Position");
            if (position < 0) return 4;
            const GLfloat triangle[] = {-1, -1, 3, -1, -1, 3};
            GLuint texture = 0, target = 0, vertex = 0, depth = 0;
            glGenTextures(1, &texture);
            glBindTexture(GL_TEXTURE_2D, texture);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 8, 6, 0, GL_RGBA,
                         GL_UNSIGNED_BYTE, nullptr);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glGenRenderbuffers(1, &depth);
            glBindRenderbuffer(GL_RENDERBUFFER, depth);
            glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, 8, 6);
            glGenFramebuffers(1, &target);
            glBindFramebuffer(GL_FRAMEBUFFER, target);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                   GL_TEXTURE_2D, texture, 0);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                      GL_RENDERBUFFER, depth);
            if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
                return 4;
            glGenBuffers(1, &vertex);
            glBindBuffer(GL_ARRAY_BUFFER, vertex);
            glBufferData(GL_ARRAY_BUFFER, sizeof(triangle), triangle, GL_STATIC_DRAW);
            glVertexAttribPointer((GLuint)position, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
            glEnableVertexAttribArray((GLuint)position);
            glUseProgram(program);
            glViewport(0, 0, 8, 6);
            glEnable(GL_BLEND);
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA);
            glDrawArrays(GL_TRIANGLES, 0, 3);
            glDisable(GL_BLEND);
            glUseProgram(0);
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            glBindTexture(GL_TEXTURE_2D, 0);
            glBindBuffer(GL_ARRAY_BUFFER, 0);
        }
        [NSOpenGLContext clearCurrentContext];
    }
    [window orderBack:nil];
    [drawable setView:window.contentView];
    [drawable makeCurrentContext];
    [drawable update];
    GLint extent[] = {4, 4};
    if (CGLSetParameter(drawable.CGLContextObj, kCGLCPSurfaceBackingSize, extent) ||
        CGLEnable(drawable.CGLContextObj, kCGLCESurfaceBackingSize)) return 4;
    if (startup_msaa) {
        glViewport(0, 0, 4, 4);
        if (!noclear_probe) {
            glClearColor(0, 1, 0, 1);
            glClear(GL_COLOR_BUFFER_BIT);
        }
        if (probe_mode && std::strncmp(probe_mode, "lines", 5) == 0) {
            glMatrixMode(GL_PROJECTION);
            glLoadIdentity();
            glOrtho(0, 4, 0, 4, -1, 1);
            glMatrixMode(GL_MODELVIEW);
            glLineWidth(std::strcmp(probe_mode, "lines-wide") == 0 ? 2.0f : 1.0f);
            if (std::strcmp(probe_mode, "lines-error") == 0) {
                GLint ignored = 0;
                glGetIntegerv(0xffff, &ignored);
            }
            glBegin(GL_LINES);
            glColor4f(1, 0, 0, 1);
            glVertex2f(0, 1.5f);
            glColor4f(std::strcmp(probe_mode, "lines-color") == 0 ? 2.0f : 0,
                      0, 1, 1);
            glVertex2f(4, 1.5f);
            if (std::strcmp(probe_mode, "lines-mixed") == 0) {
                glVertex3f(0, 2.5f, 0);
                glVertex3f(4, 2.5f, 0);
            }
            if (std::strcmp(probe_mode, "lines-odd") == 0) {
                glVertex2f(2, 2.5f);
            }
            if (std::strcmp(probe_mode, "lines-attrib") == 0) {
                glVertexAttrib4f(0, 4, 2.5f, 0, 1);
            }
            glEnd();
        }
        [drawable flushBuffer];
        if (probe) {
            [probe makeCurrentContext];
            [probe flushBuffer];
            [NSOpenGLContext clearCurrentContext];
        }
        [drawable clearDrawable];
        [window orderOut:nil];
        return 0;
    }
    if (engine_present_failure) {
        using Present = void (*)(void *);
        Present present = (Present)dlsym(RTLD_DEFAULT, "eu4_gl_live_present");
        if (!present) return 4;
        glViewport(0, 0, 4, 4);
        glClearColor(1, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        GLuint texture = 0, fbo = 0;
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
        glGenFramebuffers(1, &fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
        // The unselected swap occurs with a non-drawable framebuffer bound, so
        // the native presentation observation cannot establish continuity.
        [drawable flushBuffer];
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, 0, 2, 2);
        glClearColor(0, 1, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        glDisable(GL_SCISSOR_TEST);
        present((__bridge void *)drawable);
        [drawable clearDrawable];
        [window orderOut:nil];
        return 0;
    }
    if (engine_present) {
        using Present = void (*)(void *);
        Present present = (Present)dlsym(RTLD_DEFAULT, "eu4_gl_live_present");
        if (!present) return 4;
        glViewport(0, 0, 4, 4);
        glClearColor(1, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        // Unselected non-engine startup swap after the drawable is known.
        [drawable flushBuffer];
        glClearColor(0, 1, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        present((__bridge void *)drawable);
        glClearColor(0, 0, 1, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        present((__bridge void *)drawable);
        [drawable clearDrawable];
        [window orderOut:nil];
        return 0;
    }
    if (engine_present_plain) {
        using Present = void (*)(void *);
        Present present = (Present)dlsym(RTLD_DEFAULT, "eu4_gl_live_present");
        if (!present) return 4;
        glViewport(0, 0, 4, 4);
        glClearColor(1, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        present((__bridge void *)drawable);
        glClearColor(0, 1, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        present((__bridge void *)drawable);
        [drawable clearDrawable];
        [window orderOut:nil];
        return 0;
    }

    GLuint texture = 0, target = 0, vertex = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glGenFramebuffers(1, &target);
    glBindFramebuffer(GL_FRAMEBUFFER, target);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    const GLuint program = compile_control_program(
        "#version 120\nattribute vec2 Position; void main(){gl_Position=vec4(Position,0,1);}",
        "#version 120\nuniform sampler2D Input; void main(){gl_FragColor=texture2D(Input, vec2(0.5));}");
    glUseProgram(program);
    GLint position = glGetAttribLocation(program, "Position");
    if (position < 0 || glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
        return 4;
    const GLfloat triangle[] = {-1,-1, 3,-1, -1,3};
    glGenBuffers(1, &vertex);
    glBindBuffer(GL_ARRAY_BUFFER, vertex);
    glBufferData(GL_ARRAY_BUFFER, sizeof(triangle), triangle, GL_STATIC_DRAW);
    glVertexAttribPointer((GLuint)position, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
    glEnableVertexAttribArray((GLuint)position);
    glViewport(0, 0, 4, 4);
    const auto clear = [](float red, float green, float blue) {
        glClearColor(red, green, blue, 1);
        glClear(GL_COLOR_BUFFER_BIT);
    };
    [drawable flushBuffer];
    [drawable flushBuffer];
    clear(1, 0, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, target);
    clear(0, 0, 1);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    [drawable flushBuffer];
    clear(0, 1, 0);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    [drawable flushBuffer];
    glDeleteBuffers(1, &vertex);
    glDeleteFramebuffers(1, &target);
    glDeleteTextures(1, &texture);
    glDeleteProgram(program);
    [drawable clearDrawable];
    [window orderOut:nil];
    return 0;
}

static int run_transfer_chain_control(void) {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-10000, -10000, 4, 4)
        styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
    const NSOpenGLPixelFormatAttribute attrs[] = {
        NSOpenGLPFADoubleBuffer, NSOpenGLPFAColorSize, 24, NSOpenGLPFAAlphaSize, 8,
        NSOpenGLPFADepthSize, 32, NSOpenGLPFAStencilSize, 8,
        NSOpenGLPFAMultisample, NSOpenGLPFASampleBuffers, 1, NSOpenGLPFASamples, 4, 0,
    };
    NSOpenGLPixelFormat *fmt = [[NSOpenGLPixelFormat alloc] initWithAttributes:attrs];
    NSOpenGLContext *ctx = [[NSOpenGLContext alloc] initWithFormat:fmt shareContext:nil];
    if (!ctx) return 4;
    [window orderBack:nil];
    [ctx setView:window.contentView];
    [ctx makeCurrentContext];
    [ctx update];
    GLint extent[] = {4, 4};
    if (CGLSetParameter(ctx.CGLContextObj, kCGLCPSurfaceBackingSize, extent) ||
        CGLEnable(ctx.CGLContextObj, kCGLCESurfaceBackingSize)) return 4;

    uint8_t blue_pixels[4 * 4 * 4];
    for (size_t i = 0; i < 16; i++) {
        blue_pixels[i * 4 + 0] = 0; blue_pixels[i * 4 + 1] = 0;
        blue_pixels[i * 4 + 2] = 255; blue_pixels[i * 4 + 3] = 255;
    }
    GLuint resolved_tex = 0, blit_tex = 0, blit_fbo = 0, vbo = 0;
    glGenTextures(1, &resolved_tex);
    glBindTexture(GL_TEXTURE_2D, resolved_tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, blue_pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    glGenTextures(1, &blit_tex);
    glBindTexture(GL_TEXTURE_2D, blit_tex);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, blue_pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glGenFramebuffers(1, &blit_fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, blit_fbo);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, blit_tex, 0);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);

    const GLuint color_prog = compile_control_program(
        "#version 120\nattribute vec3 Position; void main(){gl_Position=vec4(Position,1);}",
        "#version 120\nuniform vec4 Tint; void main(){gl_FragColor=Tint;}");
    const GLuint sample_prog = compile_control_program(
        "#version 120\nattribute vec3 Position; varying vec2 v_uv;\n"
        "void main(){v_uv=Position.xy*0.5+0.5; gl_Position=vec4(Position,1);}",
        "#version 120\nuniform sampler2D Input; varying vec2 v_uv;\n"
        "void main(){gl_FragColor=texture2D(Input, v_uv);}");
    /* 0..5: fullscreen quad at z=0.6; 6..11: bottom-left quadrant at z=-0.6 */
    const GLfloat verts[] = {
        -1,-1, 0.6f,  1,-1, 0.6f, -1, 1, 0.6f, -1, 1, 0.6f,  1,-1, 0.6f,  1, 1, 0.6f,
        -1,-1,-0.6f,  0,-1,-0.6f, -1, 0,-0.6f, -1, 0,-0.6f,  0,-1,-0.6f,  0, 0,-0.6f,
    };
    glGenBuffers(1, &vbo);
    glBindBuffer(GL_ARRAY_BUFFER, vbo);
    glBufferData(GL_ARRAY_BUFFER, sizeof(verts), verts, GL_STATIC_DRAW);
    glViewport(0, 0, 4, 4);
    [ctx flushBuffer];
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, 4, 4);
    glDepthMask(GL_TRUE);
    glClearColor(1, 0, 0, 1);
    glClearDepth(1.0);
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);

    glDisable(GL_SCISSOR_TEST);
    glEnable(GL_DEPTH_TEST);
    glDepthFunc(GL_LESS);
    glUseProgram(color_prog);
    GLint cpos = glGetAttribLocation(color_prog, "Position");
    glEnableVertexAttribArray((GLuint)cpos);
    glVertexAttribPointer((GLuint)cpos, 3, GL_FLOAT, GL_FALSE, 0, nullptr);
    glUniform4f(glGetUniformLocation(color_prog, "Tint"), 0, 1, 0, 1);
    glDrawArrays(GL_TRIANGLES, 6, 6); /* near green quad on bottom-left */
    glUniform4f(glGetUniformLocation(color_prog, "Tint"), 1, 1, 0, 1);
    glDrawArrays(GL_TRIANGLES, 0, 6); /* farther yellow quad occluded on bottom-left */

    /* Partial resolve copy of bottom-left [0,0,2,2] into blue resolved_tex */
    glBindTexture(GL_TEXTURE_2D, resolved_tex);
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, 2, 2);
    /* Full blit resolve from MSAA drawable into offscreen blit_fbo */
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, blit_fbo);
    glReadBuffer(GL_BACK);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glBlitFramebufferEXT(0, 0, 4, 4, 0, 0, 4, 4, GL_COLOR_BUFFER_BIT, GL_NEAREST);

    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glDrawBuffer(GL_BACK);
    glReadBuffer(GL_BACK);
    glDisable(GL_DEPTH_TEST);
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glUseProgram(sample_prog);
    GLint spos = glGetAttribLocation(sample_prog, "Position");
    glEnableVertexAttribArray((GLuint)spos);
    glVertexAttribPointer((GLuint)spos, 3, GL_FLOAT, GL_FALSE, 0, nullptr);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, resolved_tex);
    glUniform1i(glGetUniformLocation(sample_prog, "Input"), 0);
    glDrawArrays(GL_TRIANGLES, 0, 6);
    [ctx flushBuffer];

    glDeleteBuffers(1, &vbo);
    glDeleteFramebuffers(1, &blit_fbo);
    glDeleteTextures(1, &blit_tex);
    glDeleteTextures(1, &resolved_tex);
    glDeleteProgram(color_prog);
    glDeleteProgram(sample_prog);
    [ctx clearDrawable];
    [window orderOut:nil];
    return 0;
}

static int run_provenance_control(NSString *mode) {
    void *context = NULL, *pixel_format = NULL;
    char reason[512] = {0};
    if (eu4_gl_context_open(&context, &pixel_format, reason, sizeof(reason)) != EU4_OK) return 4;
    CGLSetCurrentContext((CGLContextObj)context);
    uint32_t red[16], green[16], blue[16], yellow[16];
    for (int i = 0; i < 16; i++) {
        red[i] = 0xFF0000FFu; green[i] = 0xFF00FF00u;
        blue[i] = 0xFFFF0000u; yellow[i] = 0xFF00FFFFu;
    }
    auto make_tex = [&](const void *px, int levels) {
        GLuint t = 0; glGenTextures(1, &t); glBindTexture(GL_TEXTURE_2D, t);
        for (int l = 0; l < levels; l++)
            glTexImage2D(GL_TEXTURE_2D, l, GL_RGBA8, 4 >> l, 4 >> l, 0, GL_RGBA, GL_UNSIGNED_BYTE, px);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, 0);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, levels - 1);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, levels > 1 ? GL_LINEAR_MIPMAP_LINEAR : GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        return t;
    };
    auto make_rb = []() {
        GLuint rb = 0; glGenRenderbuffers(1, &rb); glBindRenderbuffer(GL_RENDERBUFFER, rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, 4, 4);
        return rb;
    };
    auto make_fbo = [](GLuint color_tex, GLuint depth_rb) {
        GLuint fbo = 0; glGenFramebuffers(1, &fbo); glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, color_tex, 0);
        if (depth_rb) glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, depth_rb);
        glDrawBuffer(GL_COLOR_ATTACHMENT0); glReadBuffer(GL_COLOR_ATTACHMENT0);
        return fbo;
    };
    const bool is_cube = [mode isEqualToString:@"cube-mutate"];
    const bool is_depth = [mode isEqualToString:@"unchanged-depth"] || [mode isEqualToString:@"replace-depth"] ||
                          [mode isEqualToString:@"mutate-depth-rb"] || [mode isEqualToString:@"share-depth"];
    const char *frag = is_depth ? "#version 120\nuniform vec4 Tint; void main(){gl_FragColor=Tint;}"
                     : is_cube  ? "#version 120\nuniform samplerCube Input; void main(){gl_FragColor=textureCube(Input,vec3(1,0,0));}"
                                : "#version 120\nuniform sampler2D Input; void main(){gl_FragColor=texture2D(Input,vec2(0.5));}";
    const GLuint prog = compile_control_program(
        "#version 120\nattribute vec3 Position; void main(){gl_Position=vec4(Position,1);}", frag);
    const GLfloat verts[] = {
        -1,-1,-0.5f, 1,-1,-0.5f, -1,1,-0.5f, -1,1,-0.5f, 1,-1,-0.5f, 1,1,-0.5f,
        -1,-1, 0.5f, 1,-1, 0.5f, -1,1, 0.5f, -1,1, 0.5f, 1,-1, 0.5f, 1,1, 0.5f,
    };
    GLuint vbo = 0; glGenBuffers(1, &vbo); glBindBuffer(GL_ARRAY_BUFFER, vbo);
    glBufferData(GL_ARRAY_BUFFER, sizeof(verts), verts, GL_STATIC_DRAW);
    glViewport(0, 0, 4, 4);
    glUseProgram(prog);
    GLint pos = glGetAttribLocation(prog, "Position");
    glEnableVertexAttribArray((GLuint)pos);
    glVertexAttribPointer((GLuint)pos, 3, GL_FLOAT, GL_FALSE, 0, nullptr);
    GLuint c1 = make_tex(nullptr, 1), c2 = make_tex(nullptr, 1), d1 = make_rb(), d2 = make_rb();
    GLuint fbo1 = make_fbo(c1, is_depth ? d1 : 0), fbo2 = make_fbo(c2, d2);
    glBindFramebuffer(GL_FRAMEBUFFER, fbo1);
    if (is_depth) {
        glClearColor(0, 0, 0, 1); glClearDepth(1.0);
        glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
        if ([mode isEqualToString:@"share-depth"]) {
            glBindFramebuffer(GL_FRAMEBUFFER, fbo2);
            glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, d1);
            glUniform4f(glGetUniformLocation(prog, "Tint"), 0, 1, 0, 1);
            glDrawArrays(GL_TRIANGLES, 0, 6);
        } else {
            glEnable(GL_DEPTH_TEST); glDepthFunc(GL_LESS);
            glUniform4f(glGetUniformLocation(prog, "Tint"), 0, 1, 0, 1);
            glDrawArrays(GL_TRIANGLES, 0, 6);
            if ([mode isEqualToString:@"replace-depth"])
                glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER, d2);
            else if ([mode isEqualToString:@"mutate-depth-rb"]) {
                glBindRenderbuffer(GL_RENDERBUFFER, d1);
                glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24, 4, 4);
            }
            glUniform4f(glGetUniformLocation(prog, "Tint"), 1, 0, 0, 1);
            glDrawArrays(GL_TRIANGLES, 6, 6);
        }
    } else if (is_cube) {
        GLuint cube = 0; glGenTextures(1, &cube); glActiveTexture(GL_TEXTURE0);
        glBindTexture(GL_TEXTURE_CUBE_MAP, cube);
        for (GLenum f = GL_TEXTURE_CUBE_MAP_POSITIVE_X; f <= GL_TEXTURE_CUBE_MAP_NEGATIVE_Z; f++)
            glTexImage2D(f, 0, GL_RGBA8, 2, 2, 0, GL_RGBA, GL_UNSIGNED_BYTE, red);
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glClearColor(0, 0, 0, 1); glClear(GL_COLOR_BUFFER_BIT);
        glUniform1i(glGetUniformLocation(prog, "Input"), 0);
        glDrawArrays(GL_TRIANGLES, 0, 6);
        glTexSubImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X, 0, 0, 0, 2, 2, GL_RGBA, GL_UNSIGNED_BYTE, yellow);
        glDrawArrays(GL_TRIANGLES, 0, 6);
        glDeleteTextures(1, &cube);
    } else {
        const bool is_gpu = [mode hasPrefix:@"gpu-"] || [mode hasPrefix:@"copy-"];
        const bool is_mip = [mode hasPrefix:@"mip-"];
        const bool allocate_only = [mode isEqualToString:@"copy-tex-image-alloc"];
        GLuint tex = allocate_only ? 0 : make_tex(is_gpu ? (const void *)blue : (const void *)red, is_mip ? 3 : 1);
        glClearColor(is_gpu ? 1 : 0, 0, 0, 1); glClear(GL_COLOR_BUFFER_BIT);
        glActiveTexture(GL_TEXTURE0);
        if (allocate_only) glGenTextures(1, &tex);
        glBindTexture(GL_TEXTURE_2D, tex);
        glUniform1i(glGetUniformLocation(prog, "Input"), 0);
        if ([mode isEqualToString:@"copy-tex-image"] || allocate_only) {
            glCopyTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 0, 0, 4, 4, 0);
        } else if (is_gpu) {
            if ([mode isEqualToString:@"copy-gen-mipmap"])
                glTexParameteri(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, GL_TRUE);
            glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, 4, 4);
            if ([mode isEqualToString:@"gpu-then-cpu"])
                glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 2, 2, GL_RGBA, GL_UNSIGNED_BYTE, green);
        } else {
            glDrawArrays(GL_TRIANGLES, 0, 6);
            if ([mode isEqualToString:@"mip-mutate"])
                glTexSubImage2D(GL_TEXTURE_2D, 1, 0, 0, 2, 2, GL_RGBA, GL_UNSIGNED_BYTE, yellow);
            else if ([mode isEqualToString:@"pbo-opaque"]) {
                GLuint pbo = 0; glGenBuffers(1, &pbo); glBindBuffer(GL_PIXEL_UNPACK_BUFFER, pbo);
                glBufferData(GL_PIXEL_UNPACK_BUFFER, sizeof(green), green, GL_STATIC_DRAW);
                glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 4, 4, GL_RGBA, GL_UNSIGNED_BYTE, nullptr);
                glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0); glDeleteBuffers(1, &pbo);
            }
        }
        glDrawArrays(GL_TRIANGLES, 0, 6);
        glDeleteTextures(1, &tex);
    }
    glDeleteFramebuffers(1, &fbo1); glDeleteFramebuffers(1, &fbo2);
    glDeleteBuffers(1, &vbo); glDeleteRenderbuffers(1, &d1); glDeleteRenderbuffers(1, &d2);
    glDeleteTextures(1, &c1); glDeleteTextures(1, &c2); glDeleteProgram(prog);
    eu4_gl_context_close(context, pixel_format);
    return 0;
}

static int run_cube_observation_control(NSString *output, bool inject_error) {
    void *context = NULL, *pixel_format = NULL;
    char reason[512] = {0};
    if (eu4_gl_context_open(&context, &pixel_format, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "cube observation control: %s\n", reason);
        return 4;
    }
    CGLSetCurrentContext((CGLContextObj)context);

    GLuint framebuffer = 0, colour = 0;
    glGenTextures(1, &colour);
    glBindTexture(GL_TEXTURE_2D, colour);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, NULL);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glGenFramebuffers(1, &framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           colour, 0);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glViewport(0, 0, 4, 4);

    /* Face zero is 2x2; face one is 4x4. The observed level extent comes from
     * the first face, so the old traversal would allocate 16 bytes for a face
     * that reads 64. */
    GLuint cube = 0;
    glGenTextures(1, &cube);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_CUBE_MAP, cube);
    uint8_t face2[2 * 2 * 4] = {0};
    uint8_t face4[4 * 4 * 4] = {0};
    for (GLenum face = GL_TEXTURE_CUBE_MAP_POSITIVE_X;
         face <= GL_TEXTURE_CUBE_MAP_NEGATIVE_Z; face++) {
        const bool large = face == GL_TEXTURE_CUBE_MAP_POSITIVE_Y;
        glTexImage2D(face, 0, GL_RGBA8, large ? 4 : 2, large ? 4 : 2, 0,
                     GL_RGBA, GL_UNSIGNED_BYTE, large ? face4 : face2);
    }
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);

    GLuint program = compile_control_program(
        "#version 120\nattribute vec2 in_POSITION;\n"
        "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n",
        "#version 120\nuniform samplerCube MapSampler;\n"
        "void main() { gl_FragColor = textureCube(MapSampler, vec3(0, 0, 1)); }\n");
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program, "MapSampler"), 0);

    const float vertices[12] = {-1, -1, 1, -1, -1, 1,
                                -1, 1, 1, -1, 1, 1};
    GLuint buffer = 0;
    glGenBuffers(1, &buffer);
    glBindBuffer(GL_ARRAY_BUFFER, buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STATIC_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 2 * sizeof(float), NULL);
    glDisable(GL_BLEND);
    glDisable(GL_DEPTH_TEST);
    glDisable(GL_STENCIL_TEST);

    if (inject_error) glEnable(0xFFFFu); /* GL_INVALID_ENUM, deliberately pending */
    eu4_observer_configure(output.UTF8String, 0, NULL, 0);
    eu4_observer_operation(0);
    eu4_observed_draw_arrays(GL_TRIANGLES, 0, 6);
    fprintf(stderr, "cube observation control: unsafe read was not refused\n");
    return 5;
}

static int read_metal_pixels(id<MTLTexture> texture, uint8_t *pixels) {
    if (texture == nil) return 0;
    [texture getBytes:pixels bytesPerRow:16
          fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
    return 1;
}

/* The one test-local Metal submission completion used by both observation
 * forms: commit, wait, and require a successful command buffer before any
 * readback. */
static Eu4Status complete_metal_command(id<MTLCommandBuffer> command,
                                        char *reason, size_t size) {
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted || command.error != nil) {
        snprintf(reason, size,
                 "the Metal submission did not complete successfully: %s",
                 command.error.localizedDescription.UTF8String
                     ?: "command buffer status");
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

/* One incremental acceptance, executed through a small native adapter. Both
 * backends run the same typed lifecycle with the same shader, targets, quad,
 * index payload, texture colours, sampler/render state and expectations. */
typedef struct {
    const char *label;
    const char *output_name;
    bool metal;
    void *context;
    Eu4Status (*prepare)(void *context, const Eu4Workload *seed,
                         const Eu4MetalProgram *const *programs,
                         size_t program_count, void **resources, char *reason,
                         size_t size);
    Eu4Status (*create_buffer)(void *resources, Eu4Bytes payload,
                               bool index_buffer, uint32_t *index, char *reason,
                               size_t size);
    Eu4Status (*create_texture)(void *resources, const Eu4Texture *texture,
                                uint32_t *index, char *reason, size_t size);
    Eu4Status (*execute)(void *resources, const Eu4Operation *operation,
                         char *reason, size_t size);
    Eu4Status (*submit)(void *resources, uint32_t target, uint8_t *pixels,
                        char *reason, size_t size);
    Eu4Status (*prepare_ordered)(void *context, const Eu4Workload *workload,
                                 const Eu4MetalProgram *const *programs,
                                 size_t program_count, void **resources,
                                 char *reason, size_t size);
    Eu4Status (*execute_ordered)(void *resources, size_t index, char *reason,
                                 size_t size);
    Eu4Status (*observe_ordered)(void *resources, uint8_t *pixels0,
                                 uint8_t *pixels1, char *reason, size_t size);
    void (*release)(void *resources);
} IncrementalAdapter;

/* --- GL adapter --- */
static Eu4Status gl_adapter_prepare(void *context, const Eu4Workload *seed,
                                    const Eu4MetalProgram *const *programs,
                                    size_t program_count, void **resources,
                                    char *reason, size_t size) {
    (void)context; (void)programs; (void)program_count;
    Eu4GlResources *out = NULL;
    Eu4Status status = gl_prepare_incremental(seed, &out, reason, size);
    *resources = out;
    return status;
}
static Eu4Status gl_adapter_prepare_ordered(void *context,
                                            const Eu4Workload *workload,
                                            const Eu4MetalProgram *const *programs,
                                            size_t program_count,
                                            void **resources, char *reason,
                                            size_t size) {
    (void)context; (void)programs; (void)program_count;
    Eu4GlResources *out = NULL;
    Eu4Status status = gl_prepare(workload, &out, reason, size);
    *resources = out;
    return status;
}
static Eu4Status gl_adapter_create_buffer(void *resources, Eu4Bytes payload,
                                          bool index_buffer, uint32_t *index,
                                          char *reason, size_t size) {
    Eu4GlResources *gl = (Eu4GlResources *)resources;
    return gl_incremental_create_buffer(gl, payload, index_buffer, index, reason,
                                        size);
}
static Eu4Status gl_adapter_create_texture(void *resources,
                                           const Eu4Texture *texture,
                                           uint32_t *index, char *reason,
                                           size_t size) {
    Eu4GlResources *gl = (Eu4GlResources *)resources;
    return gl_incremental_create_texture(gl, texture, index, reason, size);
}
static Eu4Status gl_adapter_execute(void *resources,
                                    const Eu4Operation *operation, char *reason,
                                    size_t size) {
    return gl_incremental_execute((Eu4GlResources *)resources, operation, reason,
                                  size);
}
static Eu4Status gl_adapter_read(void *resources, uint32_t target,
                                 uint8_t *pixels, char *reason, size_t size) {
    return gl_read_target((Eu4GlResources *)resources, target, pixels, reason,
                          size);
}
static Eu4Status gl_adapter_execute_ordered(void *resources, size_t index,
                                            char *reason, size_t size) {
    return gl_execute_operation((Eu4GlResources *)resources, index, reason,
                                size);
}
static Eu4Status gl_adapter_observe_ordered(void *resources, uint8_t *pixels0,
                                            uint8_t *pixels1, char *reason,
                                            size_t size) {
    Eu4Status status = gl_adapter_read(resources, 0, pixels0, reason, size);
    if (status != EU4_OK) return status;
    return gl_adapter_read(resources, 1, pixels1, reason, size);
}
static void gl_adapter_release(void *resources) {
    gl_release((Eu4GlResources *)resources);
}

static const IncrementalAdapter kGlAdapter = {
    "incremental control", "incremental.bgra", false, NULL,
    gl_adapter_prepare, gl_adapter_create_buffer, gl_adapter_create_texture,
    gl_adapter_execute, gl_adapter_read, gl_adapter_prepare_ordered,
    gl_adapter_execute_ordered, gl_adapter_observe_ordered,
    gl_adapter_release};

/* --- Metal adapter --- */
typedef struct {
    id<MTLDevice> device;
    id<MTLCommandQueue> queue;
} MetalAdapterContext;

struct MetalAdapterState {
    Eu4MetalResources *resources = nullptr;
    id<MTLCommandQueue> queue;
    id<MTLCommandBuffer> command;
    id<MTLCommandBuffer> ordered_command;
};

static void metal_adapter_destroy(MetalAdapterState *state) {
    if (state == nullptr) return;
    metal_release(state->resources);
    delete state;
}
static Eu4Status metal_adapter_prepare(void *context, const Eu4Workload *seed,
                                       const Eu4MetalProgram *const *programs,
                                       size_t program_count, void **resources,
                                       char *reason, size_t size) {
    MetalAdapterContext *ctx = (MetalAdapterContext *)context;
    MetalAdapterState *state = new MetalAdapterState{};
    state->queue = ctx->queue;
    Eu4Status status = metal_prepare_incremental(ctx->device, seed, programs,
                                                program_count, &state->resources,
                                                reason, size);
    if (status != EU4_OK) {
        metal_adapter_destroy(state);
        *resources = NULL;
        return status;
    }
    *resources = state;
    return EU4_OK;
}
static Eu4Status metal_adapter_prepare_ordered(void *context,
                                               const Eu4Workload *workload,
                                               const Eu4MetalProgram *const *programs,
                                               size_t program_count,
                                               void **resources, char *reason,
                                               size_t size) {
    MetalAdapterContext *ctx = (MetalAdapterContext *)context;
    MetalAdapterState *state = new MetalAdapterState{};
    state->queue = ctx->queue;
    Eu4Status status = metal_prepare(ctx->device, workload, programs,
                                     program_count, &state->resources, reason,
                                     size);
    if (status != EU4_OK) {
        metal_adapter_destroy(state);
        *resources = NULL;
        return status;
    }
    *resources = state;
    return EU4_OK;
}
static Eu4Status metal_adapter_create_buffer(void *resources, Eu4Bytes payload,
                                             bool index_buffer,
                                             uint32_t *index, char *reason,
                                             size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    return metal_incremental_create_buffer(state->resources, payload,
                                           index_buffer, index, reason, size);
}
static Eu4Status metal_adapter_create_texture(void *resources,
                                              const Eu4Texture *texture,
                                              uint32_t *index, char *reason,
                                              size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    return metal_incremental_create_texture(state->resources, texture, index,
                                            reason, size);
}
static Eu4Status metal_adapter_execute(void *resources,
                                       const Eu4Operation *operation,
                                       char *reason, size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    if (state->command == nil) state->command = [state->queue commandBuffer];
    return metal_incremental_execute(state->resources, operation, state->command,
                                     reason, size);
}
static Eu4Status metal_adapter_submit(void *resources, uint32_t target,
                                      uint8_t *pixels, char *reason,
                                      size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    if (state->command == nil) state->command = [state->queue commandBuffer];
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(state->resources, target,
                                              state->command, &texture, reason,
                                              size);
    if (status == EU4_OK) status = complete_metal_command(state->command, reason,
                                                          size);
    if (status == EU4_OK && !read_metal_pixels(texture, pixels)) {
        snprintf(reason, size, "%s", "the incremental readback is unavailable");
        status = EU4_EXECUTION_ERROR;
    }
    if (status == EU4_OK) {
        status = metal_incremental_complete(state->resources, state->command,
                                            reason, size);
    }
    state->command = nil;
    return status;
}
static Eu4Status metal_adapter_execute_ordered(void *resources, size_t index,
                                               char *reason, size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    if (state->ordered_command == nil) {
        state->ordered_command = [state->queue commandBuffer];
    }
    return metal_execute_operation(state->resources, index,
                                   state->ordered_command, reason, size);
}
static Eu4Status metal_adapter_observe_ordered(void *resources, uint8_t *pixels0,
                                               uint8_t *pixels1, char *reason,
                                               size_t size) {
    MetalAdapterState *state = (MetalAdapterState *)resources;
    if (state->ordered_command == nil) {
        snprintf(reason, size, "%s", "no ordered submission is pending");
        return EU4_INVALID_INPUT;
    }
    id<MTLTexture> textures[2] = {nil, nil};
    Eu4Status status = EU4_OK;
    for (uint32_t target = 0; status == EU4_OK && target < 2; target++) {
        id<MTLTexture> texture = nil;
        status = metal_prepare_readback(state->resources, target,
                                        state->ordered_command, &texture,
                                        reason, size);
        textures[target] = texture;
    }
    if (status == EU4_OK) {
        status = complete_metal_command(state->ordered_command, reason, size);
    }
    if (status == EU4_OK &&
        (!read_metal_pixels(textures[0], pixels0) ||
         !read_metal_pixels(textures[1], pixels1))) {
        snprintf(reason, size, "%s", "the ordered readback is unavailable");
        status = EU4_EXECUTION_ERROR;
    }
    state->ordered_command = nil;
    return status;
}
static void metal_adapter_release(void *resources) {
    metal_adapter_destroy((MetalAdapterState *)resources);
}

static const IncrementalAdapter kMetalAdapter = {
    "incremental metal", "incremental-metal.bgra", true, NULL,
    metal_adapter_prepare, metal_adapter_create_buffer,
    metal_adapter_create_texture, metal_adapter_execute, metal_adapter_submit,
    metal_adapter_prepare_ordered, metal_adapter_execute_ordered,
    metal_adapter_observe_ordered, metal_adapter_release};

static void scenario_known_centre(uint8_t *pixels, const uint8_t *seed,
                                  const uint8_t colour[4]) {
    memcpy(pixels, seed, 64);
    for (size_t y = 1; y <= 2; y++) {
        for (size_t x = 1; x <= 2; x++) {
            memcpy(pixels + (y * 4 + x) * 4, colour, 4);
        }
    }
}

static void scenario_known_full(uint8_t *pixels, const uint8_t colour[4]) {
    for (size_t i = 0; i < 16; i++) memcpy(pixels + i * 4, colour, 4);
}

static Eu4Operation scenario_buffer_update(uint32_t buffer, const uint8_t *data,
                                           size_t size) {
    Eu4Operation op = {.kind = EU4_OP_BUFFER_UPDATE};
    op.value.buffer_update = {.buffer = buffer, .data = {data, size}};
    return op;
}
static Eu4Operation scenario_texture_update(uint32_t texture, const uint8_t *data) {
    Eu4Operation op = {.kind = EU4_OP_TEXTURE_UPDATE};
    op.value.texture_update = {.texture = texture, .data = {data, 16}};
    return op;
}
static Eu4Operation scenario_buffer_destroy(uint32_t buffer) {
    Eu4Operation op = {.kind = EU4_OP_BUFFER_DESTROY};
    op.value.buffer_destroy.buffer = buffer;
    return op;
}
static Eu4Operation scenario_texture_destroy(uint32_t texture) {
    Eu4Operation op = {.kind = EU4_OP_TEXTURE_DESTROY};
    op.value.texture_destroy.texture = texture;
    return op;
}
static Eu4Operation scenario_buffer_recreate(uint32_t buffer,
                                             const uint8_t *data,
                                             size_t size) {
    Eu4Operation op = {.kind = EU4_OP_BUFFER_RECREATE};
    op.value.buffer_recreate.buffer = buffer;
    op.value.buffer_recreate.data = {data, size};
    return op;
}
static Eu4Operation scenario_texture_recreate(uint32_t texture,
                                              const uint8_t *data) {
    Eu4Operation op = {.kind = EU4_OP_TEXTURE_RECREATE};
    op.value.texture_recreate.texture = texture;
    op.value.texture_recreate.data = {data, 16};
    return op;
}

static int run_incremental_scenario(NSString *input, NSString *output,
                                    const IncrementalAdapter *adapter) {
    NSData *seed_data __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/seed.bgra");
    NSData *vertices __attribute__((objc_precise_lifetime)) =
        read_blob(input, "blobs/vertex.bin");
    if (seed_data.length != 64 || vertices.length != 120) {
        fprintf(stderr, "%s: fixture inputs are incomplete\n", adapter->label);
        return 4;
    }
    char reason[512] = {0};
    int failures = 0;
    auto fail = [&](const char *message) {
        fprintf(stderr, "%s: %s\n", adapter->label, message);
        failures++;
    };
    Eu4LifecycleFixture fixture;
    eu4_lifecycle_fixture_init(&fixture, (const uint8_t *)seed_data.bytes);
    Eu4Program &source = fixture.source;
    const Eu4MetalProgram *table[1] = {&fixture.program};
    const Eu4SamplerState &nearest = fixture.nearest;
    const Eu4State &render_state = fixture.render_state;
    Eu4Target &target = fixture.targets[0];
    auto &targets = fixture.targets;
    auto &small = fixture.small;
    auto &degenerate_indices = fixture.degenerate_indices;
    auto &full_indices = fixture.full_indices;
    auto &blue_rgba = fixture.blue_rgba;
    auto &green_rgba = fixture.green_rgba;
    const uint8_t blue_bgra[4] = {255, 0, 0, 255};
    const uint8_t green_bgra[4] = {0, 255, 0, 255};
    Eu4TextureLevel &blue_level = fixture.blue_level;
    Eu4Texture &blue_texture = fixture.blue_texture;
    Eu4Attribute ord_attr = {};
    Eu4TextureBinding ord_bind = {};
    Eu4Attribute live_attr = {};
    Eu4TextureBinding live_binding = {};
    auto make_ordered_draw = [&](uint32_t target_index, bool indexed,
                                 uint32_t index_buffer) -> Eu4Operation {
        return eu4_lifecycle_make_draw(&fixture, &ord_attr, 0, &ord_bind, 0,
                                       target_index, indexed, index_buffer);
    };
    auto make_draw = [&](uint32_t target_index, uint32_t buffer,
                         uint32_t texture, bool indexed,
                         uint32_t index_buffer) -> Eu4Operation {
        return eu4_lifecycle_make_draw(&fixture, &live_attr, buffer, &live_binding,
                                       texture, target_index, indexed, index_buffer);
    };
    /* The equivalent ordered workload: the same resources and operations. */
    Eu4Buffer immutable_buffers[2] = {
        {.bytes = {small, sizeof(fixture.small)}},
        {.bytes = {degenerate_indices, sizeof(fixture.degenerate_indices)}}};
    Eu4Texture immutable_textures[1] = {blue_texture};
    Eu4Operation immutable_ops[16] = {};
    size_t immutable_count = 0;
    immutable_ops[immutable_count++] = make_ordered_draw(0, false, 0);
    immutable_ops[immutable_count++] = scenario_buffer_update(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    immutable_ops[immutable_count++] = make_ordered_draw(0, false, 0);
    immutable_ops[immutable_count++] = scenario_texture_update(0, green_rgba);
    immutable_ops[immutable_count++] = make_ordered_draw(0, false, 0);
    immutable_ops[immutable_count++] = scenario_buffer_update(
        0, small, sizeof(fixture.small));
    immutable_ops[immutable_count++] = make_ordered_draw(1, false, 0);
    immutable_ops[immutable_count++] = scenario_buffer_update(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    immutable_ops[immutable_count++] = make_ordered_draw(1, true, 1);
    immutable_ops[immutable_count++] = scenario_buffer_update(
        1, full_indices, sizeof(fixture.full_indices));
    immutable_ops[immutable_count++] = make_ordered_draw(1, true, 1);
    immutable_ops[immutable_count++] = scenario_buffer_destroy(0);
    immutable_ops[immutable_count++] = scenario_buffer_recreate(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    immutable_ops[immutable_count++] = scenario_texture_destroy(0);
    immutable_ops[immutable_count++] = scenario_texture_recreate(0, blue_rgba);
    immutable_ops[immutable_count++] = make_ordered_draw(0, false, 0);
    Eu4Workload immutable = {
        .buffers = immutable_buffers, .buffer_count = 2,
        .textures = immutable_textures, .texture_count = 1,
        .targets = targets, .target_count = 2,
        .programs = &source, .program_count = 1,
        .operations = immutable_ops, .operation_count = immutable_count,
        .output_target = 0};
    if (eu4_workload_validate(&immutable, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "%s: ordered workload invalid: %s\n", adapter->label,
                reason);
        return 4;
    }
    /* Seed admission: programs and targets only, no borrowed payloads or
       future operations. The actual public preparation interface is the
       authority, and a refused preparation leaves no handle. */
    Eu4Workload seed_workload = {
        .targets = targets, .target_count = 2,
        .programs = &source, .program_count = 1,
        .output_target = 0};
    void *refused = (void *)1;
    Eu4Workload borrowed_seed = seed_workload;
    borrowed_seed.buffers = immutable_buffers;
    borrowed_seed.buffer_count = 1;
    if (adapter->prepare(adapter->context, &borrowed_seed, table, 1, &refused,
                         reason, sizeof(reason)) != EU4_INVALID_INPUT ||
        refused != NULL) {
        fail("a seed with a borrowed buffer was admitted");
    }
    Eu4Operation future_operation = make_draw(0, 0, 0, false, 0);
    Eu4Workload operating_seed = seed_workload;
    operating_seed.operations = &future_operation;
    operating_seed.operation_count = 1;
    refused = (void *)1;
    if (adapter->prepare(adapter->context, &operating_seed, table, 1, &refused,
                         reason, sizeof(reason)) != EU4_INVALID_INPUT ||
        refused != NULL) {
        fail("a seed with a future operation was admitted");
    }
    void *incremental = NULL, *ordered = NULL;
    Eu4Status status = adapter->prepare(adapter->context, &seed_workload, table,
                                        1, &incremental, reason,
                                        sizeof(reason));
    if (status != EU4_OK) {
        fprintf(stderr, "%s: incremental preparation failed: %s\n",
                adapter->label, reason);
        return 4;
    }
    status = adapter->prepare_ordered(adapter->context, &immutable, table, 1,
                                      &ordered, reason, sizeof(reason));
    if (status != EU4_OK) {
        fprintf(stderr, "%s: ordered preparation failed: %s\n", adapter->label,
                reason);
        adapter->release(incremental);
        return 4;
    }
    uint8_t pixels[64] = {0};
    size_t next_ordered = 0;
    auto ordered_to = [&](size_t up_to) {
        for (; next_ordered < up_to; next_ordered++) {
            if (adapter->execute_ordered(ordered, next_ordered, reason,
                                         sizeof(reason)) != EU4_OK) {
                fprintf(stderr, "%s: ordered step %zu failed: %s\n",
                        adapter->label, next_ordered, reason);
                failures++;
                return;
            }
        }
    };
    auto observe = [&](uint32_t target_index, const uint8_t *known,
                       const char *label) {
        if (adapter->submit(incremental, target_index, pixels, reason,
                            sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "%s: %s submission failed: %s\n", adapter->label,
                    label, reason);
            failures++;
            return;
        }
        if (known != NULL && memcmp(pixels, known, 64) != 0) {
            fprintf(stderr, "%s: %s does not match the known pixels\n",
                    adapter->label, label);
            failures++;
        }
    };
    uint8_t known_centre_blue[64], known_full_blue[64], known_full_green[64],
        known_centre_green[64];
    scenario_known_centre(known_centre_blue, (const uint8_t *)seed_data.bytes,
                          blue_bgra);
    scenario_known_full(known_full_blue, blue_bgra);
    scenario_known_full(known_full_green, green_bgra);
    scenario_known_centre(known_centre_green, (const uint8_t *)seed_data.bytes,
                          green_bgra);
    uint32_t buffer = 0, created = 0;
    if (adapter->create_buffer(incremental, {small, sizeof(fixture.small)}, false,
                               &buffer, reason, sizeof(reason)) != EU4_OK) {
        fail("incremental buffer creation failed");
    }
    if (adapter->create_texture(incremental, &blue_texture, &created, reason,
                                sizeof(reason)) != EU4_OK) {
        fail("incremental texture creation failed");
    }
    /* Invalid incremental texture creation is refused before any native
       allocation. */
    Eu4Texture bad_texture = blue_texture;
    bad_texture.levels = NULL;
    if (adapter->create_texture(incremental, &bad_texture, &created, reason,
                                sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a texture without level descriptors was admitted");
    }
    bad_texture = blue_texture;
    bad_texture.max_level = 1;
    if (adapter->create_texture(incremental, &bad_texture, &created, reason,
                                sizeof(reason)) != EU4_UNSUPPORTED) {
        fail("an inconsistent incremental mip range was admitted");
    }
    Eu4TextureLevel short_level = blue_level;
    short_level.data.size = 12;
    bad_texture = blue_texture;
    bad_texture.levels = &short_level;
    if (adapter->create_texture(incremental, &bad_texture, &created, reason,
                                sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("an undersized incremental texture payload was admitted");
    }
    /* 1. Initial sampled rendering with known pixels. */
    Eu4Operation draw_small_blue = make_draw(0, 0, 0, false, 0);
    if (adapter->execute(incremental, &draw_small_blue, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("initial draw failed");
    }
    observe(0, known_centre_blue, "initial sample");
    /* 2. Buffer mutation producing a distinguishable geometry change. */
    Eu4Operation update_full = scenario_buffer_update(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    Eu4Operation draw_full_blue = make_draw(0, 0, 0, false, 0);
    if (adapter->execute(incremental, &update_full, reason, sizeof(reason)) !=
            EU4_OK ||
        adapter->execute(incremental, &draw_full_blue, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("geometry update failed");
    }
    observe(0, known_full_blue, "geometry change");
    /* 3. Texture mutation producing a distinguishable sampled colour. */
    Eu4Operation update_green = scenario_texture_update(0, green_rgba);
    Eu4Operation draw_full_green = make_draw(0, 0, 0, false, 0);
    if (adapter->execute(incremental, &update_green, reason, sizeof(reason)) !=
            EU4_OK ||
        adapter->execute(incremental, &draw_full_green, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("texture update failed");
    }
    observe(0, known_full_green, "texture change");
    /* 4. A later buffer update after the texture update. */
    Eu4Operation update_small = scenario_buffer_update(
        0, small, sizeof(fixture.small));
    Eu4Operation draw_centre_green = make_draw(1, 0, 0, false, 0);
    if (adapter->execute(incremental, &update_small, reason, sizeof(reason)) !=
            EU4_OK ||
        adapter->execute(incremental, &draw_centre_green, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("buffer update after texture update failed");
    }
    observe(1, known_centre_green, "buffer after texture");
    /* 5. Indexed drawing with effective index contents. */
    uint32_t index_buffer = 0;
    if (adapter->create_buffer(incremental,
                               {degenerate_indices, sizeof(fixture.degenerate_indices)},
                               true, &index_buffer, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("index buffer creation failed");
    }
    Eu4Operation update_full_again = scenario_buffer_update(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    Eu4Operation draw_indexed_green = make_draw(1, 0, 0, true, index_buffer);
    if (adapter->execute(incremental, &update_full_again, reason,
                         sizeof(reason)) != EU4_OK ||
        adapter->execute(incremental, &draw_indexed_green, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("degenerate indexed draw failed");
    }
    observe(1, known_centre_green, "indexed contents");
    Eu4Operation update_indices = scenario_buffer_update(
        index_buffer, full_indices, sizeof(fixture.full_indices));
    if (adapter->execute(incremental, &update_indices, reason,
                         sizeof(reason)) != EU4_OK ||
        adapter->execute(incremental, &draw_indexed_green, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("index update failed");
    }
    observe(1, known_full_green, "indexed draw");
    /* 6. Attachment persistence across submissions. */
    observe(1, known_full_green, "attachment persistence");
    /* 7. Destruction and retired-identity refusal. */
    Eu4Operation destroy_buffer = scenario_buffer_destroy(0);
    Eu4Operation destroy_texture = scenario_texture_destroy(0);
    if (adapter->execute(incremental, &destroy_buffer, reason,
                         sizeof(reason)) != EU4_OK ||
        adapter->execute(incremental, &destroy_texture, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("destruction failed");
    }
    Eu4Operation retired_buffer = scenario_buffer_update(
        0, small, sizeof(fixture.small));
    Eu4Operation retired_texture = scenario_texture_update(0, green_rgba);
    if (adapter->execute(incremental, &retired_buffer, reason,
                         sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a retired buffer was admitted");
    }
    if (adapter->execute(incremental, &retired_texture, reason,
                         sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a retired texture was admitted");
    }
    /* 8. Replacement allocations with distinct identities and sampling. */
    uint32_t replacement_buffer = 0, replacement_texture = 0;
    if (adapter->create_buffer(incremental,
                               {(const uint8_t *)vertices.bytes, 120}, false,
                               &replacement_buffer, reason,
                               sizeof(reason)) != EU4_OK ||
        adapter->create_texture(incremental, &blue_texture,
                                &replacement_texture, reason,
                                sizeof(reason)) != EU4_OK) {
        fail("replacement creation failed");
    }
    Eu4Operation draw_replacement =
        make_draw(0, replacement_buffer, replacement_texture, false, 0);
    if (adapter->execute(incremental, &draw_replacement, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("replacement draw failed");
    }
    observe(0, known_full_blue, "replacement sample");
    /* 9. Retired identities cannot be resurrected or mixed. */
    Eu4Operation resurrect = scenario_buffer_recreate(
        0, (const uint8_t *)vertices.bytes, (size_t)vertices.length);
    if (adapter->execute(incremental, &resurrect, reason, sizeof(reason)) !=
        EU4_UNSUPPORTED) {
        fail("a retired identity could be resurrected");
    }
    /* Ordered and incremental execution cannot substitute for each other in
       either direction. */
    if (adapter->execute_ordered(incremental, 0, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("the ordered entry admitted an incremental context");
    }
    if (adapter->execute(ordered, &draw_replacement, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("the incremental entry admitted an ordered context");
    }
    /* 10. Compact negative controls built from live operations. */
    uint32_t bad_index = 0;
    if (adapter->create_buffer(incremental, {NULL, 8}, false, &bad_index,
                               reason, sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a null buffer payload was admitted");
    }
    /* Constant generic attributes share the native location domain. */
    Eu4Attribute bad_attribute = fixture.attribute;
    bad_attribute.buffer_index = replacement_buffer;
    bad_attribute.location = 31;
    bad_attribute.enabled = false;
    bad_attribute.constant = true;
    bad_attribute.constant_value[0] = 1.0f;
    Eu4Operation bad_location = draw_replacement;
    bad_location.value.draw.attributes = &bad_attribute;
    if (adapter->execute(incremental, &bad_location, reason, sizeof(reason)) ==
        EU4_OK) {
        fail("an attribute location outside the native domain was admitted");
    }
    /* Both corresponding unit fields must move: an unbound sampler is a
       different (common) refusal than the native-domain check. */
    uint32_t out_of_domain = EU4_METAL_MAX_SAMPLER_INDEX + 1;
    if (!adapter->metal) {
        GLint max_units = 0;
        glGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &max_units);
        out_of_domain = (uint32_t)max_units;
    }
    Eu4TextureBinding bad_binding = fixture.binding;
    bad_binding.texture_index = replacement_texture;
    bad_binding.unit = out_of_domain;
    Eu4SamplerBinding bad_sampler = fixture.sampler;
    bad_sampler.unit = out_of_domain;
    Eu4Operation bad_unit = draw_replacement;
    bad_unit.value.draw.texture_bindings = &bad_binding;
    bad_unit.value.draw.samplers = &bad_sampler;
    bad_unit.value.draw.sampler_count = 1;
    if (adapter->execute(incremental, &bad_unit, reason, sizeof(reason)) !=
            EU4_UNSUPPORTED ||
        strstr(reason, "domain") == NULL) {
        fail("a texture unit outside the native domain was not refused precisely");
    }
    float bad_value = 1.0f;
    Eu4Uniform bad_uniform = {.name = "u_Unknown", .scalar = EU4_UNIFORM_FLOAT,
                              .rows = 1, .columns = 1, .elements = 1,
                              .data = {(const uint8_t *)&bad_value,
                                       sizeof(bad_value)}};
    Eu4Operation bad_uniform_op = draw_replacement;
    bad_uniform_op.value.draw.uniforms = &bad_uniform;
    bad_uniform_op.value.draw.uniform_count = 1;
    if (adapter->execute(incremental, &bad_uniform_op, reason,
                         sizeof(reason)) == EU4_OK) {
        fail("an incompatible uniform interface was admitted");
    }
    if (adapter->metal) {
        Eu4Operation bad_instance = draw_replacement;
        bad_instance.value.draw.draw.instance_count = 2;
        if (adapter->execute(incremental, &bad_instance, reason,
                             sizeof(reason)) != EU4_UNSUPPORTED) {
            fail("instancing was admitted");
        }
        uint8_t two_bytes[2] = {0, 0};
        Eu4Operation bad_blit = scenario_buffer_update(
            replacement_buffer, two_bytes, sizeof(two_bytes));
        bad_blit.value.buffer_update.offset = 2;
        if (adapter->execute(incremental, &bad_blit, reason,
                             sizeof(reason)) != EU4_UNSUPPORTED) {
            fail("a misaligned buffer blit was admitted");
        }
    }
    /* An unsupported incremental clear is an ordinary refusal and must leave
       the context usable. */
    Eu4Operation incremental_clear = {.kind = EU4_OP_CLEAR};
    incremental_clear.value.clear = (Eu4Clear){
        .target = 0, .mask = EU4_CLEAR_COLOR, .color = {0, 0, 0, 1},
        .state = render_state};
    incremental_clear.value.clear.state.gl_captured = false;
    if (adapter->execute(incremental, &incremental_clear, reason,
                         sizeof(reason)) != EU4_UNSUPPORTED) {
        fail("a clear without captured state was admitted");
    }
    uint32_t plain_buffer = 0;
    if (adapter->create_buffer(incremental,
                               {full_indices, sizeof(fixture.full_indices)}, false,
                               &plain_buffer, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("plain buffer creation failed");
    }
    Eu4Operation indexed_without_bytes =
        make_draw(0, replacement_buffer, replacement_texture, true,
                  plain_buffer);
    if (adapter->execute(incremental, &indexed_without_bytes, reason,
                         sizeof(reason)) == EU4_OK) {
        fail("an indexed draw without effective index bytes was admitted");
    }
    /* An ordinary admission refusal leaves the context usable. */
    if (adapter->execute(incremental, &draw_replacement, reason,
                         sizeof(reason)) != EU4_OK) {
        fail("a valid operation was refused after an admission refusal");
    }
    observe(0, known_full_blue, "recovery after refusal");
    /* 11. Both durable targets match the single ordered equivalent. */
    uint8_t indexed_pixels[64] = {0};
    if (adapter->submit(incremental, 1, indexed_pixels, reason,
                        sizeof(reason)) != EU4_OK) {
        fail("final incremental readback failed");
    }
    ordered_to(immutable_count);
    uint8_t ordered0[64] = {0}, ordered1[64] = {0};
    if (adapter->observe_ordered(ordered, ordered0, ordered1, reason,
                                 sizeof(reason)) != EU4_OK) {
        fail("the ordered submission failed");
    } else {
        if (memcmp(pixels, ordered0, 64) != 0) {
            fail("the final target differs from the ordered replay");
        }
        if (memcmp(indexed_pixels, ordered1, 64) != 0) {
            fail("the indexed target differs from the ordered replay");
        }
    }
    /* An intentionally unbound active vertex input uses the canonical
       constant-attribute representation with the original generic default
       value (0, 0, 0, 1). An unexplained missing active input is refused
       instead of inheriting arbitrary GL generic state. */
    if (!adapter->metal) {
        void *defaults = NULL;
        if (adapter->prepare(adapter->context, &seed_workload, table, 1,
                             &defaults, reason, sizeof(reason)) != EU4_OK) {
            fail("the default-attribute control context failed");
        } else {
            uint32_t default_buffer = 0, default_texture = 0;
            Eu4Attribute constant = fixture.attribute;
            constant.enabled = false;
            constant.constant = true;
            constant.buffer_index = EU4_NO_BUFFER;
            constant.constant_value[3] = 1.0f;
            Eu4Operation default_draw = make_draw(0, 0, 0, false, 0);
            default_draw.value.draw.attributes = &constant;
            Eu4Operation missing_draw = default_draw;
            missing_draw.value.draw.attribute_count = 0;
            if (adapter->create_buffer(defaults, {small, sizeof(small)}, false,
                                       &default_buffer, reason,
                                       sizeof(reason)) != EU4_OK ||
                adapter->create_texture(defaults, &blue_texture,
                                        &default_texture, reason,
                                        sizeof(reason)) != EU4_OK) {
                fail("the default-attribute control resources failed");
            } else if (adapter->execute(defaults, &default_draw, reason,
                                        sizeof(reason)) != EU4_OK) {
                fail("a canonical default generic active input was refused");
            } else if (adapter->execute(defaults, &missing_draw, reason,
                                        sizeof(reason)) != EU4_UNSUPPORTED) {
                fail("an unexplained missing active input was admitted");
            }
        }
        adapter->release(defaults);
    }
    /* Incremental Metal sampling must establish the sampler's required mip
       depth against the prepared allocation. */
    if (adapter->metal) {
        Eu4Target mip_targets[2] = {target, target};
        mip_targets[1].color_texture = 0;
        Eu4Texture mip_storage = {.target = 0x0DE1u, .level_count = 0};
        Eu4Workload mip_seed = seed_workload;
        mip_seed.targets = mip_targets;
        mip_seed.target_count = 2;
        mip_seed.textures = &mip_storage;
        mip_seed.texture_count = 1;
        void *mip_context = NULL;
        if (adapter->prepare(adapter->context, &mip_seed, table, 1,
                             &mip_context, reason, sizeof(reason)) != EU4_OK) {
            fail("the mip-allocated control context failed");
        } else {
            uint32_t mip_buffer = 0;
            Eu4SamplerState mipmapped = nearest;
            mipmapped.min_filter = 0x2700u;
            Eu4TextureBinding mip_binding = {.unit = 0, .texture_index = 0,
                                             .sampler = mipmapped};
            Eu4Operation mip_draw = make_draw(0, 0, 0, false, 0);
            mip_draw.value.draw.texture_bindings = &mip_binding;
            Eu4Status mip_status =
                adapter->create_buffer(mip_context, {small, sizeof(small)},
                                       false, &mip_buffer, reason,
                                       sizeof(reason));
            if (mip_status == EU4_OK) {
                mip_status = adapter->execute(mip_context, &mip_draw, reason,
                                              sizeof(reason));
            }
            if (mip_status != EU4_UNSUPPORTED) {
                fprintf(stderr, "%s: mip control status %d (%s)\n",
                        adapter->label, (int)mip_status, reason);
                fail("mipmapped target-backed sampling was admitted incrementally");
            }
        }
        adapter->release(mip_context);
        /* Linear minification applies anisotropy independently of the
           magnification filter in both GL and Metal; nearest minification
           clamps it to 1, and out-of-domain values are refused. */
        Eu4Operation aniso_draw =
            make_draw(0, replacement_buffer, replacement_texture, false, 0);
        if (aniso_draw.value.draw.texture_binding_count < 1) {
            fail("anisotropy control has no texture binding");
        } else {
            Eu4TextureBinding linear_binding =
                aniso_draw.value.draw.texture_bindings[0];
            linear_binding.sampler.min_filter = 0x2601u;
            linear_binding.sampler.mag_filter = 0x2600u;
            linear_binding.sampler.anisotropy = 4.0f;
            linear_binding.sampler.gl_sampler_captured = true;
            aniso_draw.value.draw.texture_bindings = &linear_binding;
            if (adapter->execute(incremental, &aniso_draw, reason,
                                 sizeof(reason)) != EU4_OK) {
                fail("linear-minification anisotropic sampling with nearest magnification failed");
            } else {
                observe(0, known_full_blue, "anisotropic nearest magnifier");
            }
            Eu4TextureBinding nearest_binding = linear_binding;
            nearest_binding.sampler.min_filter = 0x2600u;
            aniso_draw.value.draw.texture_bindings = &nearest_binding;
            if (adapter->execute(incremental, &aniso_draw, reason,
                                 sizeof(reason)) != EU4_OK) {
                fail("nearest-minification anisotropy clamp failed");
            } else {
                observe(0, known_full_blue, "nearest-minification anisotropy clamp");
            }
            Eu4TextureBinding excess_binding = linear_binding;
            excess_binding.sampler.anisotropy = 32.0f;
            aniso_draw.value.draw.texture_bindings = &excess_binding;
            if (adapter->execute(incremental, &aniso_draw, reason,
                                 sizeof(reason)) != EU4_UNSUPPORTED) {
                fail("out-of-domain anisotropy was admitted");
            }
        }
    }
    /* 11. Target-backed feedback is refused by the common admission. */
    Eu4Texture target_storage = {.target = 0x0DE1u, .level_count = 0};
    Eu4Target feedback_target = target;
    feedback_target.color_texture = 0;
    Eu4Target feedback_targets[1] = {feedback_target};
    Eu4Texture feedback_textures[1] = {target_storage};
    Eu4Operation feedback_op = draw_small_blue;
    Eu4Buffer feedback_buffers[1] = {immutable_buffers[0]};
    Eu4Workload feedback = {
        .buffers = feedback_buffers, .buffer_count = 1,
        .textures = feedback_textures, .texture_count = 1,
        .targets = feedback_targets, .target_count = 1,
        .programs = &source, .program_count = 1,
        .operations = &feedback_op, .operation_count = 1, .output_target = 0};
    if (eu4_workload_validate(&feedback, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("a target-backed feedback alias was admitted");
    }
    if (failures == 0) {
        NSData *data = [NSData dataWithBytes:pixels length:64];
        NSString *path =
            [output stringByAppendingPathComponent:@(adapter->output_name)];
        if (![data writeToFile:path atomically:NO]) fail("observation write failed");
    }
    adapter->release(incremental);
    adapter->release(ordered);
    return failures == 0 ? 0 : 4;
}

static int run_incremental_control(NSString *input, NSString *output) {
    void *context = NULL, *pixel_format = NULL;
    char reason[512] = {0};
    if (eu4_gl_context_open(&context, &pixel_format, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "incremental control: %s\n", reason);
        return 4;
    }
    CGLSetCurrentContext((CGLContextObj)context);
    int result = run_incremental_scenario(input, output, &kGlAdapter);
    eu4_gl_context_close(context, pixel_format);
    return result;
}

static int run_incremental_metal(NSString *input, NSString *output) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        fprintf(stderr, "incremental metal: no device\n");
        return 4;
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (queue == nil) {
        fprintf(stderr, "incremental metal: no queue\n");
        return 4;
    }
    MetalAdapterContext context = {};
    context.device = device;
    context.queue = queue;
    IncrementalAdapter adapter = kMetalAdapter;
    adapter.context = &context;
    return run_incremental_scenario(input, output, &adapter);
}

static int run_engine_draw_unit(NSString *output) {
    using namespace eu4::re::gfx;
    char reason[256] = {0};
    int failures = 0;
    auto check = [&](bool cond, const char *label) {
        if (!cond) {
            fprintf(stderr, "engine_draw_unit failed: %s (%s)\n", label, reason);
            failures++;
        }
    };

    Eu4EngineFixture f;
    eu4_engine_fixture_init(&f, 0u);
    struct GuardedScratch {
        uint64_t head[2];
        GfxDrawScratch scratch;
        uint64_t tail[2];
    } guarded = {{0xA5A5A5A5A5A5A5A5ULL, 0xA5A5A5A5A5A5A5A5ULL}, {},
                 {0x5A5A5A5A5A5A5A5AULL, 0x5A5A5A5A5A5A5A5AULL}};
    auto canaries_intact = [&]() {
        return guarded.head[0] == 0xA5A5A5A5A5A5A5A5ULL &&
               guarded.head[1] == 0xA5A5A5A5A5A5A5A5ULL &&
               guarded.tail[0] == 0x5A5A5A5A5A5A5A5AULL &&
               guarded.tail[1] == 0x5A5A5A5A5A5A5A5AULL;
    };
    const void *mh = f.master_handle;

    /* `_GfxSetVertexBuffers`: one table covers the master semantics on copies of the
       pinned fixture; slot-0 stores and draw-seam consumption are the explicit first case. */
    struct VbHeader { uint32_t stride, count, identity; };
    static_assert(sizeof(VbHeader) == kGfxVertexBufferHeaderSize);
    auto u32_at = [](const void *b, size_t o) {
        uint32_t v = 0;
        memcpy(&v, static_cast<const uint8_t *>(b) + o, sizeof v);
        return v;
    };
    auto ptr_at = [](const void *b, size_t o) {
        const void *v = nullptr;
        memcpy(&v, static_cast<const uint8_t *>(b) + o, sizeof v);
        return v;
    };
    const uint32_t sentinel = 0xA5A5A5A5u;
    auto binding_copy = [&](uint8_t *copy) {
        memcpy(copy, &f.master, sizeof(f.master));
        memcpy(copy + kGfxDrawCountOffset, &sentinel, 4);
        memcpy(copy + kGfxVertexSelectedStrideOffset, &sentinel, 4);
        copy[kGfxDrawVertexDirtyOffset] = 0;
    };
    auto bind = [&](uint8_t *copy, const void *const *bufs, uint32_t n, uint32_t first,
                    const uint32_t *off, const uint32_t *str) {
        void *handle = copy;
        return gfx_set_vertex_buffers(&handle, bufs, n, first, off, str, reason,
                                      sizeof reason);
    };
    struct VbHeader h1 = {16u, 3u, 7u}, h2 = {24u, 5u, 8u};
    const uint32_t offsets[2] = {4u, 8u}, strides[2] = {9u, 10u};
    {
        uint8_t copy[sizeof(f.master)];
        binding_copy(copy);
        const void *bufs[1] = {&h1};
        check(bind(copy, bufs, 1u, 0u, nullptr, nullptr) == EU4_OK &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset) == &h1 &&
                  u32_at(copy, kGfxDrawVertexOffset0Offset) == 0u &&
                  u32_at(copy, kGfxDrawVertexStride0Offset) == 16u &&
                  u32_at(copy, kGfxDrawCountOffset) == 3u &&
                  u32_at(copy, kGfxVertexSelectedStrideOffset) == 16u &&
                  copy[kGfxDrawVertexDirtyOffset] == 1u,
              "slot-0 stores, zero offset or header stride");
        GfxDrawInputs in = f.inputs;
        in.master = copy;
        in.vertex_buffer = &h1;
        in.vertex_buffer_index = 0u;
        void *handle = copy;
        check(gfx_draw_prepare(&handle, 0, 0, &in, &f.retained, &guarded.scratch,
                               &f.prepared, reason, sizeof reason) == EU4_OK &&
                  f.prepared.has_operation &&
                  f.prepared.operation.value.draw.attributes[0].stride == 16 &&
                  f.prepared.operation.value.draw.attributes[0].offset == 4 &&
                  f.prepared.operation.value.draw.attributes[0].buffer_index == 0u,
              "draw preparation did not consume setter-produced state");
    }
    {
        uint8_t copy[sizeof(f.master)];
        binding_copy(copy);
        const void *bufs[2] = {&h1, &h2};
        check(bind(copy, bufs, 2u, 1u, offsets, nullptr) == EU4_OK &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset + 8u) == &h1 &&
                  u32_at(copy, kGfxDrawVertexOffset0Offset + 4u) == 4u &&
                  u32_at(copy, kGfxDrawVertexStride0Offset + 4u) == 16u &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset + 16u) == &h2 &&
                  u32_at(copy, kGfxDrawVertexOffset0Offset + 8u) == 8u &&
                  u32_at(copy, kGfxDrawVertexStride0Offset + 8u) == 24u &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset) ==
                      ptr_at(&f.master, kGfxDrawVertexBuffer0Offset) &&
                  u32_at(copy, kGfxDrawCountOffset) == sentinel &&
                  u32_at(copy, kGfxVertexSelectedStrideOffset) == sentinel &&
                  copy[kGfxDrawVertexDirtyOffset] == 1u,
              "nonzero start slot indexed by slot or changed slot 0");
    }
    {
        uint8_t copy[sizeof(f.master)];
        binding_copy(copy);
        const void *bufs[2] = {nullptr, &h1};
        check(bind(copy, bufs, 2u, 0u, offsets, strides) == EU4_OK &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset) ==
                      ptr_at(&f.master, kGfxDrawVertexBuffer0Offset) &&
                  u32_at(copy, kGfxDrawVertexOffset0Offset) == 16u &&
                  u32_at(copy, kGfxDrawVertexStride0Offset) == 32u &&
                  u32_at(copy, kGfxDrawCountOffset) == sentinel &&
                  u32_at(copy, kGfxVertexSelectedStrideOffset) == sentinel &&
                  ptr_at(copy, kGfxDrawVertexBuffer0Offset + 8u) == &h1 &&
                  u32_at(copy, kGfxDrawVertexOffset0Offset + 4u) == 8u &&
                  u32_at(copy, kGfxDrawVertexStride0Offset + 4u) == 10u &&
                  copy[kGfxDrawVertexDirtyOffset] == 1u,
              "null binding advanced the slot or the explicit stride was ignored");
    }
    {
        uint8_t copy[sizeof(f.master)], before[sizeof(f.master)];
        binding_copy(copy);
        memcpy(before, copy, sizeof copy);
        const void *bufs[2] = {&copy, &copy};
        check(bind(copy, bufs, 2u, 3u, nullptr, nullptr) == EU4_UNSUPPORTED &&
                  memcmp(copy, before, sizeof copy) == 0,
              "out-of-range slot range mutated the master before refusal");
        binding_copy(copy);
        memcpy(before, copy, sizeof copy);
        const Eu4Status zero_status = bind(copy, nullptr, 0u, 9u, nullptr, nullptr);
        before[kGfxDrawVertexDirtyOffset] = 1u;
        check(zero_status == EU4_OK && memcmp(copy, before, sizeof copy) == 0,
              "zero-count setter changed state other than the dirty byte");
    }
    auto prep = [&](const void *const *h, int32_t c, int32_t first,
                    const GfxDrawInputs *in, const GfxRetainedUniforms *ret) {
        return gfx_draw_prepare(h, c, first, in, ret, &guarded.scratch,
                                &f.prepared, reason, sizeof(reason));
    };
    auto check_refusal = [&](Eu4Status expected, const Eu4EngineFixture::Master *backing,
                             const void *const *h, int32_t c, int32_t first,
                             const GfxDrawInputs *in, const GfxRetainedUniforms *ret,
                             const char *label, const char *substr = nullptr,
                             const Eu4EngineFixture::Master *alt_backing = nullptr) {
        uint8_t m_snap[sizeof(Eu4EngineFixture::Master)] = {};
        if (backing != nullptr) memcpy(m_snap, backing, sizeof(m_snap));
        uint8_t alt_snap[sizeof(Eu4EngineFixture::Master)] = {};
        if (alt_backing != nullptr) memcpy(alt_snap, alt_backing, sizeof(alt_snap));
        uint8_t r_snap[sizeof(GfxRetainedUniforms)] = {};
        if (ret != nullptr) memcpy(r_snap, ret, sizeof(r_snap));
        reason[0] = '\0';
        const Eu4Status actual = prep(h, c, first, in, ret);
        check(actual == expected && !f.prepared.has_operation &&
                  guarded.scratch.uniform_used_bytes == 0 && canaries_intact() &&
                  (!substr || strstr(reason, substr) != NULL) &&
                  (backing == nullptr || memcmp(backing, m_snap, sizeof(m_snap)) == 0) &&
                  (alt_backing == nullptr || memcmp(alt_backing, alt_snap, sizeof(alt_snap)) == 0) &&
                  (ret == nullptr || memcmp(ret, r_snap, sizeof(r_snap)) == 0),
              label);
    };

    /* Null args, short structs, and retained-parameter contract on null vs active shader. */
    check_refusal(EU4_INVALID_INPUT, &f.master, nullptr, 0, 0, &f.inputs, &f.retained, "null handle");
    GfxDrawInputs bad_in = f.inputs;
    bad_in.master_size = kGfxDrawMasterMinSize - 1;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "short master");
    bad_in = f.inputs;
    bad_in.shader_size = kGfxDrawShaderMinSize - 1;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "short shader");
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &f.inputs, nullptr, "missing retained");
    Eu4EngineFixture::Master null_m = f.master;
    memset(reinterpret_cast<uint8_t *>(&null_m) + kGfxDrawShaderOffset, 0, sizeof(void *));
    uint8_t null_m_snap[sizeof(null_m)];
    memcpy(null_m_snap, &null_m, sizeof(null_m_snap));
    const void *nmh = &null_m;
    bad_in = f.inputs;
    bad_in.master = &null_m;
    check(prep(&nmh, 0, 0, &bad_in, nullptr) == EU4_OK && !f.prepared.has_operation &&
              memcmp(&null_m, null_m_snap, sizeof(null_m_snap)) == 0,
          "null shader ignores retained");

    /* Contradictory master-vs-input pointers. */
    uint8_t other_byte = 0;
    bad_in = f.inputs; bad_in.master = &null_m;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "master mismatch",
                  nullptr, &null_m);
    bad_in = f.inputs; bad_in.shader = &other_byte;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "shader mismatch");
    bad_in = f.inputs; bad_in.target = &other_byte;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "target mismatch");
    bad_in = f.inputs; bad_in.target = nullptr;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "default/null target mismatch");
    Eu4EngineFixture::Master default_m = f.master;
    const void *no_target = nullptr;
    memcpy(reinterpret_cast<uint8_t *>(&default_m) + kGfxDrawTargetOffset, &no_target,
           sizeof no_target);
    const void *dmh = &default_m;
    bad_in = f.inputs; bad_in.master = &default_m; bad_in.target = nullptr;
    check(prep(&dmh, 0, 0, &bad_in, &f.retained) == EU4_OK && f.prepared.has_operation &&
              f.prepared.operation.value.draw.target == f.inputs.target_index,
          "default target pointer null accepted with stable target index");
    bad_in = f.inputs; bad_in.vertex_buffer = &other_byte;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "vb mismatch");

    /* Undersized constant-buffer header/payload views. */
    bad_in = f.inputs; bad_in.uniform.cb_header_size = 8;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "short cb_header");
    bad_in = f.inputs; bad_in.uniform.cb_payload_size = 16;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "short cb_payload");
    f.cb_hdr.dwords = 35u;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &f.inputs, &f.retained, "short cb header dwords");
    f.cb_hdr.dwords = 36u;

    /* Unsupported interfaces: program constants, extra shader slot, multi/divisor/integer layout. */
    Eu4ConstantBinding dummy_cb = {};
    Eu4Program cb_prog = f.prog;
    cb_prog.constants = &dummy_cb;
    cb_prog.constant_count = 1;
    bad_in = f.inputs; bad_in.program = &cb_prog;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained, "program constants");
    int32_t bad_locs[6] = {2, 7, -1, -1, -1, -1};
    uint8_t bad_shader[kGfxDrawShaderMinSize];
    memcpy(bad_shader, f.shader, sizeof(bad_shader));
    memcpy(bad_shader + kGfxDrawShaderSlotLocationsOffset, bad_locs, sizeof(bad_locs));
    Eu4EngineFixture::Master m2 = f.master;
    const void *bs_p = bad_shader;
    memcpy(reinterpret_cast<uint8_t *>(&m2) + kGfxDrawShaderOffset, &bs_p, sizeof(bs_p));
    const void *m2h = &m2;
    bad_in = f.inputs; bad_in.master = &m2; bad_in.shader = bad_shader;
    check_refusal(EU4_UNSUPPORTED, &m2, &m2h, 0, 0, &bad_in, &f.retained, "extra active slot");
    GfxVertexLayout two[2] = {f.layout, f.layout};
    two[1].location = 1;
    two[1].components = 4;
    two[1].gl_type = 0x1406u;
    two[1].element_offset = 8;
    std::snprintf(two[1].name, sizeof two[1].name, "%s", "in_COLOR");
    bad_in = f.inputs; bad_in.layout_count = 2; bad_in.layouts = two;
    check(prep(&mh, 0, 0, &bad_in, &f.retained) == EU4_OK && f.prepared.has_operation &&
              f.prepared.operation.value.draw.attribute_count == 2 &&
              f.prepared.operation.value.draw.attributes[0].location == f.layout.location &&
              f.prepared.operation.value.draw.attributes[1].location == 1 &&
              f.prepared.operation.value.draw.attributes[1].components == 4 &&
              f.prepared.operation.value.draw.attributes[1].offset ==
                  static_cast<int32_t>(16u + 8u) &&
              f.prepared.operation.value.draw.attributes[1].stride == 32 &&
              strcmp(f.prepared.operation.value.draw.attributes[1].name, "in_COLOR") == 0,
          "multiple slot-0 vertex attributes prepare and preserve order");
    GfxVertexLayout dup[2] = {f.layout, f.layout};
    bad_in = f.inputs; bad_in.layout_count = 2; bad_in.layouts = dup;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "duplicate layout location");
    GfxVertexLayout too_many[kGfxDrawMaxAttributes + 1] = {};
    for (size_t i = 0; i <= kGfxDrawMaxAttributes; i++) {
        too_many[i] = f.layout;
        too_many[i].location = static_cast<int32_t>(i);
    }
    bad_in = f.inputs; bad_in.layout_count = kGfxDrawMaxAttributes + 1;
    bad_in.layouts = too_many;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "too many layouts");
    bad_in = f.inputs; bad_in.layout_count = 0;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "no vertex layout");
    GfxVertexLayout bad_l = f.layout; bad_l.slot = 1;
    bad_in = f.inputs; bad_in.layouts = &bad_l;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "nonzero layout slot");
    bad_l = f.layout; bad_l.divisor = 1;
    bad_in = f.inputs; bad_in.layouts = &bad_l;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained, "instanced divisor");
    bad_l = f.layout; bad_l.integer = true;
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained, "integer attr");

    /* Offset overflow, negative first, negative count, and zero count canonical rejection. */
    bad_l = f.layout; bad_l.element_offset = INT32_MAX;
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, 0, &bad_in, &f.retained, "offset overflow");
    check_refusal(EU4_INVALID_INPUT, &f.master, &mh, 0, -1, &f.inputs, &f.retained, "negative first");
    Eu4EngineFixture::Master count_m = f.master;
    const int32_t neg_cnt = -2, zero_cnt = 0;
    const void *cmh = &count_m;
    bad_in = f.inputs; bad_in.master = &count_m;
    memcpy(reinterpret_cast<uint8_t *>(&count_m) + kGfxDrawCountOffset, &neg_cnt, 4);
    check_refusal(EU4_INVALID_INPUT, &count_m, &cmh, 0, 0, &bad_in, &f.retained, "negative effective count");
    memcpy(reinterpret_cast<uint8_t *>(&count_m) + kGfxDrawCountOffset, &zero_cnt, 4);
    check(prep(&cmh, 0, 0, &bad_in, &f.retained) == EU4_OK && f.prepared.has_operation &&
          f.prepared.operation.value.draw.draw.count == 0, "zero count prepare");
    Eu4Buffer b0 = {{f.vb, sizeof(f.vb)}};
    Eu4Liveness bal = 1;
    Eu4Workload zw = {.buffers = &b0, .buffer_count = 1, .targets = &f.target, .target_count = 1,
                      .programs = &f.prog, .program_count = 1};
    Eu4AdmissionState zas = {.buffers = &b0, .buffer_alive = &bal, .buffer_count = 1};
    check(eu4_workload_admit_operation(&zw, &zas, &f.prepared.operation, 0, NULL, 0,
                                       reason, sizeof(reason)) == EU4_INVALID_INPUT &&
          strstr(reason, "zero vertex count") != NULL, "zero count canonical reject");

    /* Partial slot-1 upload, coherent 10-vec4 capacity refusal (E1-S01), and clean unretained. */
    Eu4EngineFixture::Master partial_m = f.master;
    partial_m.cb.slots[1].word_count = 4u;
    const void *pmh = &partial_m;
    bad_in = f.inputs; bad_in.master = &partial_m;
    check_refusal(EU4_UNSUPPORTED, &partial_m, &pmh, 0, 0, &bad_in, &f.retained, "partial upload");
    uint8_t over_payload[160] = {};
    Eu4EngineFixture::CbHeader over_hdr = {40u, 0u, over_payload};
    gfx_set_constant_buffer(&f.cb_handle, &over_hdr, 1u, kSelectorReadFromBuffer);
    bad_in = f.inputs;
    bad_in.uniform = {.location = 7, .vec4_count = kGfxDrawMaxUniformVec4s + 1,
                      .cb_header = &over_hdr, .cb_header_size = sizeof(over_hdr),
                      .cb_payload = over_payload, .cb_payload_size = sizeof(over_payload)};
    check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &bad_in, &f.retained,
                  "coherent over-capacity canary intact", "capacity");
    gfx_set_constant_buffer(&f.cb_handle, &f.cb_hdr, 1u, kSelectorReadFromBuffer);

    Eu4EngineFixture::Master clean_m = f.master;
    clean_m.cb.dirty = 0;
    const void *clmh = &clean_m;
    bad_in = f.inputs; bad_in.master = &clean_m;
    check_refusal(EU4_UNSUPPORTED, &clean_m, &clmh, 0, 0, &bad_in, &f.retained, "clean without retained");

    /* Non-mutating prepare, commit state snapshots, retention mismatch, and clean absent-CB reuse. */
    uint8_t m_snap[sizeof(f.master)], r_snap[sizeof(f.retained)];
    memcpy(m_snap, &f.master, sizeof(m_snap));
    memcpy(r_snap, &f.retained, sizeof(r_snap));
    check(prep(&mh, 0, 0, &f.inputs, &f.retained) == EU4_OK && f.prepared.has_operation &&
          memcmp(&f.master, m_snap, sizeof(m_snap)) == 0 &&
          memcmp(&f.retained, r_snap, sizeof(r_snap)) == 0,
          "valid dirty prepare preserves state");
    gfx_draw_commit_state(&f.master_handle, &f.retained, &f.prepared);
    check(f.master.cb.dirty == 0 &&
          reinterpret_cast<const uint8_t *>(&f.master)[kGfxDrawVertexDirtyOffset] == 0 &&
          f.retained.initialized && f.retained.shader == f.shader &&
          f.retained.program_index == 0u && f.retained.slot_count == 1 &&
          f.retained.slots[0].present && f.retained.slots[0].slot == 1 &&
          f.retained.slots[0].byte_count == 144u &&
          memcmp(f.retained.slots[0].bytes.data(), f.payload_a, 144u) == 0,
          "commit populates retained and clears dirty flags");
    bad_in = f.inputs;
    bad_in.uniform.cb_header = nullptr; bad_in.uniform.cb_header_size = 0;
    bad_in.uniform.cb_payload = nullptr; bad_in.uniform.cb_payload_size = 0;
    memcpy(m_snap, &f.master, sizeof(m_snap));
    memcpy(r_snap, &f.retained, sizeof(r_snap));
    check(prep(&mh, 0, 0, &bad_in, &f.retained) == EU4_OK && f.prepared.has_operation &&
          memcmp(&f.master, m_snap, sizeof(m_snap)) == 0 &&
          memcmp(&f.retained, r_snap, sizeof(r_snap)) == 0 &&
          memcmp(guarded.scratch.uniform_bytes.data(), f.payload_a, 144u) == 0,
          "clean uniform draw with absent CPU view reuses retained without mutating state");

    /* Observed loading draw stores its constant buffer in slot 0, not slot 1. */
    Eu4EngineFixture::Master slot0_m = f.master;
    void *slot0_slot = &slot0_m;
    gfx_set_constant_buffer(reinterpret_cast<void *const *>(&slot0_slot), &f.cb_hdr,
                            0u, kSelectorReadFromBuffer);
    uint8_t shader0[kGfxDrawShaderMinSize];
    memcpy(shader0, f.shader, sizeof shader0);
    const int32_t locs0[6] = {7, -1, -1, -1, -1, -1};
    memcpy(shader0 + kGfxDrawShaderSlotLocationsOffset, locs0, sizeof locs0);
    const void *shader0_ptr = shader0;
    memcpy(reinterpret_cast<uint8_t *>(&slot0_m) + kGfxDrawShaderOffset,
           &shader0_ptr, sizeof shader0_ptr);
    const GfxRetainedUniforms slot0_retained = {};
    const void *const *slot0_handle =
        reinterpret_cast<const void *const *>(&slot0_slot);
    bad_in = f.inputs;
    bad_in.master = &slot0_m;
    bad_in.shader = shader0;
    bad_in.uniform.slot = 0;
    check(prep(slot0_handle, 0, 0, &bad_in, &slot0_retained) == EU4_OK &&
              f.prepared.has_operation &&
              strcmp(f.prepared.operation.value.draw.uniforms[0].name, "UNIFORM0[0]") == 0 &&
              slot0_m.cb.slots[0].word_count == 9u &&
              slot0_m.cb.slots[0].buffer == &f.cb_hdr &&
              slot0_m.cb.dirty == 1u,
          "slot-0 uniform prepare names UNIFORM0[0] and preserves master");
    GfxRetainedUniforms slot0_after = slot0_retained;
    gfx_draw_commit_state(reinterpret_cast<void *const *>(&slot0_slot), &slot0_after,
                          &f.prepared);
    check(slot0_m.cb.dirty == 0u && slot0_after.initialized &&
              slot0_after.shader == shader0 && slot0_after.slot_count == 1 &&
              slot0_after.slots[0].present && slot0_after.slots[0].slot == 0 &&
              slot0_after.slots[0].byte_count == 144u &&
              memcmp(slot0_after.slots[0].bytes.data(), f.payload_a, 144u) == 0,
          "slot-0 commit clears the dirty byte and retains the uniform bytes");

    /* Multi-slot uniforms, multi-stream vertices and multi-sampler bindings. */
    {
        Eu4EngineFixture::Master multi = f.master;
        uint8_t shader_m[kGfxDrawShaderMinSize];
        memcpy(shader_m, f.shader, sizeof(shader_m));
        const int32_t locs_m[6] = {2, 7, -1, -1, -1, -1};
        memcpy(shader_m + kGfxDrawShaderSlotLocationsOffset, locs_m, sizeof(locs_m));
        const void *shader_m_ptr = shader_m;
        memcpy(reinterpret_cast<uint8_t *>(&multi) + kGfxDrawShaderOffset,
               &shader_m_ptr, sizeof(shader_m_ptr));
        uint8_t payload0[368], payload1[128];
        for (size_t i = 0; i < sizeof(payload0); i++) payload0[i] = static_cast<uint8_t>(i ^ 0x3cu);
        for (size_t i = 0; i < sizeof(payload1); i++) payload1[i] = static_cast<uint8_t>(i ^ 0xa5u);
        Eu4EngineFixture::CbHeader hdr0 = {92u, 0u, payload0};
        Eu4EngineFixture::CbHeader hdr1 = {32u, 0u, payload1};
        multi.cb.slots[0].word_count = 23u;
        multi.cb.slots[0].buffer = &hdr0;
        multi.cb.slots[1].word_count = 8u;
        multi.cb.slots[1].buffer = &hdr1;
        multi.cb.dirty = 1u;
        uint8_t vb1[148] = {};
        const void *vb1_ptr = vb1;
        memcpy(reinterpret_cast<uint8_t *>(&multi) + kGfxDrawVertexBuffer0Offset + 8u,
               &vb1_ptr, sizeof(vb1_ptr));
        const uint32_t off1 = 0x20u, stride1 = 64u;
        memcpy(reinterpret_cast<uint8_t *>(&multi) + kGfxDrawVertexOffset0Offset + 4u,
               &off1, 4);
        memcpy(reinterpret_cast<uint8_t *>(&multi) + kGfxDrawVertexStride0Offset + 4u,
               &stride1, 4);
        GfxVertexLayout two_m[2] = {f.layout, f.layout};
        two_m[1].slot = 1;
        two_m[1].location = 1;
        two_m[1].components = 4;
        two_m[1].gl_type = 0x1406u;
        two_m[1].element_offset = 8;
        std::snprintf(two_m[1].name, sizeof two_m[1].name, "%s", "in_COLOR");
        GfxVertexStreamBinding streams_m[kGfxDrawMaxVertexSlots] = {};
        streams_m[0] = {.buffer = f.vb, .buffer_index = f.inputs.vertex_buffer_index};
        streams_m[1] = {.buffer = vb1, .buffer_index = f.inputs.vertex_buffer_index + 1u};
        GfxUniformBinding bindings_m[2] = {};
        bindings_m[0] = {.location = 2, .vec4_count = 23,
                         .cb_header = &hdr0, .cb_header_size = sizeof(hdr0),
                         .cb_payload = payload0, .cb_payload_size = sizeof(payload0),
                         .slot = 0};
        bindings_m[1] = {.location = 7, .vec4_count = 8,
                         .cb_header = &hdr1, .cb_header_size = sizeof(hdr1),
                         .cb_payload = payload1, .cb_payload_size = sizeof(payload1),
                         .slot = 1};
        Eu4SamplerBinding samplers_m[2] = {};
        Eu4TextureBinding textures_m[2] = {};
        for (uint32_t i = 0; i < 2; i++) {
            std::snprintf(samplers_m[i].name, sizeof samplers_m[i].name, "S%u", i);
            samplers_m[i].unit = i;
            textures_m[i].unit = i;
            textures_m[i].texture_index = 3u + i;
        }
        GfxDrawInputs multi_in = f.inputs;
        multi_in.master = &multi;
        multi_in.shader = shader_m;
        multi_in.vertex_streams = streams_m;
        multi_in.layouts = two_m;
        multi_in.layout_count = 2;
        multi_in.uniform_bindings = bindings_m;
        multi_in.uniform_binding_count = 2;
        multi_in.samplers = samplers_m;
        multi_in.sampler_count = 2;
        multi_in.texture_bindings = textures_m;
        multi_in.texture_binding_count = 2;
        GfxRetainedUniforms multi_ret = {};
        const void *multi_mh = &multi;
        void *multi_master_ptr = &multi;
        const Eu4DrawOperation &md = f.prepared.operation.value.draw;
        check(prep(&multi_mh, 0, 0, &multi_in, &multi_ret) == EU4_OK &&
                  f.prepared.has_operation && md.uniform_count == 2 &&
                  strcmp(md.uniforms[0].name, "UNIFORM0[0]") == 0 &&
                  strcmp(md.uniforms[1].name, "UNIFORM1[0]") == 0 &&
                  md.uniforms[0].data.size == sizeof(payload0) &&
                  md.uniforms[1].data.size == sizeof(payload1) &&
                  md.uniforms[0].data.data == guarded.scratch.uniform_bytes.data() &&
                  md.uniforms[1].data.data ==
                      guarded.scratch.uniform_bytes.data() + sizeof(payload0) &&
                  guarded.scratch.uniform_used_bytes == sizeof(payload0) + sizeof(payload1) &&
                  memcmp(md.uniforms[0].data.data, payload0, sizeof(payload0)) == 0 &&
                  memcmp(md.uniforms[1].data.data, payload1, sizeof(payload1)) == 0 &&
                  md.attribute_count == 2 && md.attributes[0].buffer_index ==
                      f.inputs.vertex_buffer_index &&
                  md.attributes[1].buffer_index == f.inputs.vertex_buffer_index + 1u &&
                  md.attributes[1].stride == 64 && md.attributes[1].offset == 40 &&
                  md.sampler_count == 2 && md.samplers == guarded.scratch.samplers.data() &&
                  md.texture_binding_count == 2 &&
                  md.texture_bindings == guarded.scratch.texture_bindings.data() &&
                  md.texture_bindings[1].unit == 1u &&
                  md.texture_bindings[1].texture_index == 4u,
              "multi-slot uniforms, streams and samplers prepare");
        gfx_draw_commit_state(&multi_master_ptr, &multi_ret, &f.prepared);
        check(multi.cb.dirty == 0u && multi_ret.initialized &&
                  multi_ret.shader == shader_m && multi_ret.program_index == 0u &&
                  multi_ret.slot_count == 2 && multi_ret.slots[0].slot == 0 &&
                  multi_ret.slots[0].byte_count == sizeof(payload0) &&
                  multi_ret.slots[1].slot == 1 &&
                  multi_ret.slots[1].byte_count == sizeof(payload1) &&
                  memcmp(multi_ret.slots[0].bytes.data(), payload0, sizeof(payload0)) == 0 &&
                  memcmp(multi_ret.slots[1].bytes.data(), payload1, sizeof(payload1)) == 0,
              "multi-slot commit retains both active slots");
        multi.cb.dirty = 0u;
        check(prep(&multi_mh, 0, 0, &multi_in, &multi_ret) == EU4_OK &&
                  f.prepared.has_operation &&
                  memcmp(guarded.scratch.uniform_bytes.data(), payload0, sizeof(payload0)) == 0 &&
                  memcmp(guarded.scratch.uniform_bytes.data() + sizeof(payload0),
                         payload1, sizeof(payload1)) == 0,
              "multi-slot clean draw reuses both retained slots");
        multi.cb.dirty = 1u;
        GfxUniformBinding only_slot1[1] = {bindings_m[1]};
        GfxDrawInputs bad_in = multi_in;
        bad_in.uniform_bindings = only_slot1;
        bad_in.uniform_binding_count = 1;
        check_refusal(EU4_UNSUPPORTED, &multi, &multi_mh, 0, 0, &bad_in, &multi_ret,
                      "missing active uniform binding");
        GfxVertexStreamBinding streams_only0[kGfxDrawMaxVertexSlots] = {};
        streams_only0[0] = streams_m[0];
        bad_in = multi_in;
        bad_in.vertex_streams = streams_only0;
        check_refusal(EU4_UNSUPPORTED, &multi, &multi_mh, 0, 0, &bad_in, &multi_ret,
                      "missing second vertex stream");
        Eu4SamplerBinding dup_samplers[2] = {samplers_m[0], samplers_m[1]};
        dup_samplers[1].unit = 0;
        bad_in = multi_in;
        bad_in.samplers = dup_samplers;
        check_refusal(EU4_INVALID_INPUT, &multi, &multi_mh, 0, 0, &bad_in, &multi_ret,
                      "duplicate sampler unit");
        Eu4SamplerBinding many_samplers[kGfxDrawMaxSamplers + 1] = {};
        Eu4TextureBinding many_textures[kGfxDrawMaxSamplers + 1] = {};
        for (size_t i = 0; i <= kGfxDrawMaxSamplers; i++) {
            std::snprintf(many_samplers[i].name, sizeof many_samplers[i].name, "S%zu", i);
            many_samplers[i].unit = static_cast<uint32_t>(i);
            many_textures[i].unit = static_cast<uint32_t>(i);
        }
        bad_in = multi_in;
        bad_in.samplers = many_samplers;
        bad_in.texture_bindings = many_textures;
        bad_in.sampler_count = kGfxDrawMaxSamplers + 1;
        bad_in.texture_binding_count = kGfxDrawMaxSamplers + 1;
        check_refusal(EU4_UNSUPPORTED, &multi, &multi_mh, 0, 0, &bad_in, &multi_ret,
                      "sampler capacity refusal", "capacity");
    }

    const GfxRetainedUniforms saved_retained = f.retained;
    for (uint8_t dirty : {uint8_t{0}, uint8_t{1}}) {
        f.master.cb.dirty = dirty;
        GfxRetainedUniforms bad_ret = saved_retained;
        bad_ret.shader = &other_byte;
        check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &f.inputs, &bad_ret, "retained shader mismatch");
        bad_ret = saved_retained;
        bad_ret.program_index = 1u;
        check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &f.inputs, &bad_ret, "retained program mismatch");
        bad_ret = saved_retained;
        bad_ret.slots[0].byte_count = 64u;
        check_refusal(EU4_UNSUPPORTED, &f.master, &mh, 0, 0, &f.inputs, &bad_ret, "retained byte_count mismatch");
    }

    /* E1-S02: prepare a valid dirty B draw immediately before testing invalid commit rollback. */
    memcpy(f.mutable_payload, f.payload_b, 144);
    gfx_set_constant_buffer(&f.cb_handle, &f.cb_hdr, 1u, kSelectorReadFromBuffer);
    reinterpret_cast<uint8_t *>(&f.master)[kGfxDrawVertexDirtyOffset] = 1u;
    check(prep(&mh, 0, 0, &f.inputs, &f.retained) == EU4_OK &&
          f.prepared.has_operation && f.prepared.commit_uniform &&
          f.prepared.clear_cb_dirty && f.prepared.clear_vertex_dirty,
          "valid dirty prepare before invalid commit");
    memcpy(m_snap, &f.master, sizeof(m_snap));
    memcpy(r_snap, &f.retained, sizeof(r_snap));
    GfxDrawPrepared bad_prep = f.prepared;
    bad_prep.uniform_byte_count = kGfxDrawMaxUniformBytes + 16u;
    gfx_draw_commit_state(&f.master_handle, &f.retained, &bad_prep);
    check(memcmp(&f.master, m_snap, sizeof(m_snap)) == 0 &&
          memcmp(&f.retained, r_snap, sizeof(r_snap)) == 0,
          "invalid commit leaves dirty flags and retained untouched");

    /* eu4_replay_metal_incremental scope & pre-projection refusals. */
    Eu4LifecycleFixture lf;
    uint8_t rgba_seed[64] = {};
    eu4_lifecycle_fill_opaque_black(rgba_seed);
    eu4_lifecycle_fixture_init(&lf, rgba_seed);
    Eu4Attribute l_attr = {};
    Eu4TextureBinding l_bind = {};
    Eu4Buffer lb = {{lf.full, sizeof(lf.full)}};
    Eu4Operation lop = eu4_lifecycle_make_draw(&lf, &l_attr, 0, &l_bind, 0, 0, false, 0);
    float dummy_u[4] = {1, 0, 0, 1};
    Eu4Uniform l_u = {.name = "UNIFORM1[0]", .scalar = EU4_UNIFORM_FLOAT, .rows = 4,
                      .columns = 1, .elements = 1, .data = {(const uint8_t *)dummy_u, 16}};
    lop.value.draw.uniforms = &l_u;
    lop.value.draw.uniform_count = 1;
    Eu4Workload lw = {.buffers = &lb, .buffer_count = 1, .textures = &lf.blue_texture,
                      .texture_count = 1, .targets = lf.targets, .target_count = 1,
                      .programs = &lf.source, .program_count = 1, .operations = &lop,
                      .operation_count = 1, .output_target = 0};
    Eu4MetalIdentity id = {};
    uint32_t ed = 99u;
    check(eu4_replay_metal_incremental(&lw, NULL, 1u, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_INVALID_INPUT &&
          ed == 0, "invalid draw_limit");
    lw.targets[0].initialization = EU4_ATTACHMENT_CLEAR;
    lw.targets[0].initial_color = {NULL, 0};
    lw.targets[0].initial_color_clear_present = true;
    check(eu4_replay_metal_incremental(&lw, NULL, UINT32_MAX, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_UNSUPPORTED &&
          strstr(reason, "seeded") != NULL, "non-seed target refused");
    lw.targets[0] = lf.targets[1];
    Eu4Texture two_tex[2] = {lf.blue_texture, {.target = 0x0DE1u}};
    lw.textures = two_tex;
    lw.texture_count = 2;
    lw.targets[0].color_texture = 1;
    check(eu4_replay_metal_incremental(&lw, NULL, UINT32_MAX, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_UNSUPPORTED &&
          strstr(reason, "alias") != NULL, "aliased target refused");
    lw.textures = &lf.blue_texture;
    lw.texture_count = 1;
    lw.targets[0].color_texture = -1;
    l_bind.sampler.min_filter = 0x2601u; /* GL_LINEAR outside E.1 contract */
    check(eu4_replay_metal_incremental(&lw, NULL, UINT32_MAX, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_UNSUPPORTED &&
          strstr(reason, "sampled texture") != NULL, "GL_LINEAR refused");
    l_bind.sampler.min_filter = 0x2700u; /* GL_NEAREST_MIPMAP_NEAREST with max_level=0 */
    check(eu4_replay_metal_incremental(&lw, NULL, UINT32_MAX, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_UNSUPPORTED &&
          strstr(reason, "sampled texture") != NULL, "mipmapped filter refused even at max_level=0");
    l_bind.sampler.min_filter = 0x2600u;
    Eu4TextureLevel cube_lvl = {.level = 0, .width = 2, .height = 2, .internal_format = 0x8058u,
                                .layout = EU4_LAYOUT_RGBA8, .row_stride = 8};
    for (int face = 0; face < 6; face++) cube_lvl.faces[face] = {lf.blue_rgba, 16};
    Eu4Texture cube_tex = {.target = 0x8513u, .base_level = 0, .max_level = 0,
                           .levels = &cube_lvl, .level_count = 1};
    lw.textures = &cube_tex;
    check(eu4_replay_metal_incremental(&lw, NULL, UINT32_MAX, output.UTF8String, &id, &ed,
                                       reason, sizeof(reason)) == EU4_UNSUPPORTED &&
          strstr(reason, "sampled texture") != NULL, "cube target refused");
    return failures ? 4 : 0;
}


int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *provenance = nil;
        bool capture = false, depth = false, rgb_texture = false, drawable = false,
             startup_msaa = false, engine_present = false,
             engine_present_failure = false, engine_present_plain = false,
             transfer_chain = false;
        CaptureControl control = CaptureControl::Single;
        bool incremental = false, engine_draw_unit = false;
        bool cube_observation = false, preexisting_error = false;
        for (int i = 1; i < argc; i++) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            if ([flag isEqualToString:@"--incremental"]) incremental = true;
            else if ([flag isEqualToString:@"--engine-draw-unit"])
                engine_draw_unit = true;
            else if ([flag isEqualToString:@"--capture"]) capture = true;
            else if ([flag isEqualToString:@"--continuous"]) control = CaptureControl::Continuous;
            else if ([flag isEqualToString:@"--unpack"]) control = CaptureControl::Unpack;
            else if ([flag isEqualToString:@"--metadata"]) control = CaptureControl::Metadata;
            else if ([flag isEqualToString:@"--drawable"]) drawable = true;
            else if ([flag isEqualToString:@"--startup-msaa"]) startup_msaa = true;
            else if ([flag isEqualToString:@"--engine-present"]) engine_present = true;
            else if ([flag isEqualToString:@"--engine-present-failure"])
                engine_present_failure = true;
            else if ([flag isEqualToString:@"--engine-present-plain"])
                engine_present_plain = true;
            else if ([flag isEqualToString:@"--transfer-chain"]) transfer_chain = true;
            else if ([flag isEqualToString:@"--provenance"] && i + 1 < argc)
                provenance = @(argv[++i]);
            else if ([flag isEqualToString:@"--depth"]) depth = true;
            else if ([flag isEqualToString:@"--rgb-texture"]) rgb_texture = true;
            else if ([flag isEqualToString:@"--observe-cube-inconsistent"])
                cube_observation = true;
            else if ([flag isEqualToString:@"--observe-preexisting-error"])
                preexisting_error = true;
            else if ([flag isEqualToString:@"--input"] && i + 1 < argc) input = @(argv[++i]);
            else if ([flag isEqualToString:@"--out"] && i + 1 < argc) output = @(argv[++i]);
            else {
                fprintf(stderr, "invalid argument: %s\n", argv[i]);
                return 2;
            }
        }
        if (output == nil || (!engine_draw_unit && input == nil)) {
            fprintf(stderr,
                    "usage: %s --input <fixture-dir> --out <dir>\n"
                    "       %s --capture [--depth] [--rgb-texture] "
                    "--input <fixture-dir> --out <dir>\n",
                    argv[0], argv[0]);
            return 2;
        }
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
        if (engine_draw_unit) {
            return run_engine_draw_unit(output);
        }
        if (incremental) {
            int gl = run_incremental_control(input, output);
            int metal = run_incremental_metal(input, output);
            return gl != 0 ? gl : metal;
        }
        if (capture) {
            if (provenance) return run_provenance_control(provenance);
            if (transfer_chain) return run_transfer_chain_control();
            if (engine_present_failure)
                return run_drawable_capture_control(false, false, true);
            if (engine_present_plain)
                return run_drawable_capture_control(false, false, false, true);
            if (engine_present) return run_drawable_capture_control(false, true);
            return (drawable || startup_msaa) ? run_drawable_capture_control(startup_msaa) :
                run_capture_control(input, output, depth, rgb_texture, control);
        }
        if (cube_observation || preexisting_error)
            return run_cube_observation_control(output, preexisting_error);
        /* The borrowed byte views are only valid while these objects live. */
        NSData *seed __attribute__((objc_precise_lifetime)) =
            read_blob(input, "blobs/seed.bgra");
        NSData *vertices __attribute__((objc_precise_lifetime)) =
            read_blob(input, "blobs/vertex.bin");
        NSData *vertex_shader __attribute__((objc_precise_lifetime)) =
            read_blob(input, "blobs/shader.vert");
        NSData *fragment_shader __attribute__((objc_precise_lifetime)) =
            read_blob(input, "blobs/shader.frag");
        if (seed == nil || vertices == nil || vertex_shader == nil ||
            fragment_shader == nil) {
            fprintf(stderr, "fixture inputs are unreadable\n");
            return 2;
        }

        Eu4Buffer buffers[2] = {};
        Eu4Attribute attributes[2] = {};
        Eu4Target target = {};
        Eu4Program program = {};
        Eu4Operation operation = {};
        Eu4Workload workload;
        fill_shared_workload(&workload, &target, &program, &operation, seed,
                             vertices, buffers, attributes);
        program = (Eu4Program){.vertex = borrowed(vertex_shader),
                               .fragment = borrowed(fragment_shader)};
        eu4_workload_set_shader_identities(&program);
        char reason[512] = {0};
        if (eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "valid workload refused: %s\n", reason);
            return 4;
        }

        /* Shared fixtures: one valid descriptor per family, mutated in place. */
        uint8_t vertex_storage[256] = {0};
        uint16_t indices16[6] = {0, 3, 7, 3, 9, 7};
        uint8_t offset_indices[14] = {0xAA, 0xAA};
        memcpy(offset_indices + 2, indices16, sizeof(indices16));
        uint8_t constants_data[112] = {0};
        uint8_t payload[64] = {0};
        Eu4TextureLevel levels[2] = {{
            .level = 0, .width = 5, .height = 5,
            .internal_format = 0x83F3u, .layout = EU4_LAYOUT_RGBA8,
            .compressed = true, .row_stride = 32, .data = {payload, 64}}};
        levels[1] = levels[0];
        Eu4Texture texture = {.target = 0x0DE1u, .levels = levels,
                              .level_count = 1};
        Eu4TextureBinding binding = {.unit = 0, .texture_index = 0};
        Eu4SamplerBinding samplers[2] = {{.name = "MapSampler", .unit = 0}};
        samplers[1] = samplers[0];
        Eu4Uniform uniforms[2] = {{
            .name = "MATRIX", .scalar = EU4_UNIFORM_FLOAT,
            .rows = 2, .columns = 2, .elements = 1, .data = {payload, 16}}};
        uniforms[1] = uniforms[0];
        Eu4ConstantBinding constants[2] = {
            {.data = {constants_data, sizeof(constants_data)}, .binding = 1,
             .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
            {.data = {constants_data, sizeof(constants_data)}, .binding = 1,
             .consumed_bytes = 96, .stages = EU4_STAGE_FRAGMENT},
        };

        int failures = 0;

        /* Ordered execution control: invalid initial index bytes are corrected
         * by operation 0 and consumed by operation 1. */
        uint32_t bad_indices[3] = {1000, 1000, 1000};
        uint32_t good_indices[3] = {0, 1, 2};
        uint32_t original_bad[3];
        memcpy(original_bad, bad_indices, sizeof(bad_indices));
        Eu4Buffer ordered_buffers[2] = {
            workload.buffers[0],
            {{(const uint8_t *)bad_indices, sizeof(bad_indices)}}};
        Eu4DrawOperation draw = operation.value.draw;
        draw.draw.indexed = true;
        draw.draw.index_type = 0x1405u;
        draw.draw.index_buffer = 1;
        draw.draw.index_offset = 0;
        draw.draw.count = 3;
        draw.draw.base_vertex = 0;
        Eu4Operation ordered_operations[2] = {};
        ordered_operations[0].kind = EU4_OP_BUFFER_UPDATE;
        ordered_operations[0].value.buffer_update.buffer = 1;
        ordered_operations[0].value.buffer_update.offset = 0;
        ordered_operations[0].value.buffer_update.data =
            (Eu4Bytes){(const uint8_t *)good_indices, sizeof(good_indices)};
        ordered_operations[1].kind = EU4_OP_DRAW;
        ordered_operations[1].value.draw = draw;
        Eu4Workload ordered = {
            .buffers = ordered_buffers, .buffer_count = 2,
            .targets = &target, .target_count = 1,
            .programs = &program, .program_count = 1,
            .operations = ordered_operations, .operation_count = 2,
            .output_target = 0};
        bool ordered_valid =
            eu4_workload_validate(&ordered, reason, sizeof(reason)) == EU4_OK &&
            eu4_workload_validate(&ordered, reason, sizeof(reason)) == EU4_OK &&
            memcmp(original_bad, bad_indices, sizeof(bad_indices)) == 0;
        if (!ordered_valid) {
            fprintf(stderr, "ordered control validation failed: %s\n", reason);
            failures++;
        } else {
            void *cursor_context = NULL, *cursor_format = NULL;
            if (eu4_gl_context_open(&cursor_context, &cursor_format, reason,
                                    sizeof(reason)) != EU4_OK) {
                fprintf(stderr, "ordered control has no native context: %s\n",
                        reason);
                failures++;
            } else {
                CGLSetCurrentContext((CGLContextObj)cursor_context);
                Eu4GlResources *cursor = NULL;
                if (gl_prepare(&ordered, &cursor, reason, sizeof(reason)) !=
                    EU4_OK) {
                    fprintf(stderr, "ordered control preparation failed: %s\n",
                            reason);
                    failures++;
                } else {
                    for (size_t step = 0;
                         step < sizeof(kCursorSequence) / sizeof(kCursorSequence[0]);
                         step++) {
                        Eu4Status observed = gl_execute_operation(
                            cursor, kCursorSequence[step].index, reason,
                            sizeof(reason));
                        if (observed != kCursorSequence[step].expected) {
                            fprintf(stderr,
                                    "ordered control step %zu: expected %d, got %d (%s)\n",
                                    step, (int)kCursorSequence[step].expected,
                                    (int)observed, reason);
                            failures++;
                            break;
                        }
                    }
                }
                gl_release(cursor);
                eu4_gl_context_close(cursor_context, cursor_format);
            }
        }
        /* The typed Metal entry point executes the same ordered operation
         * sequence over persistent resources. A synthetic derived program
         * avoids the serialized artifact reader: this control exercises the
         * interface a future live producer invokes directly. */
        id<MTLDevice> metal_device = MTLCreateSystemDefaultDevice();
        if (metal_device == nil) {
            fprintf(stderr, "ordered control has no Metal device\n");
            failures++;
        } else {
            static const char direct_vertex_glsl[] =
                "#version 120\n"
                "attribute vec2 in_POSITION;\n"
                "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
            static const char direct_fragment_glsl[] =
                "#version 120\n"
                "void main() { gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); }\n";
            static const char direct_vertex_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct vin { float2 position [[attribute(0)]]; };
struct vout { float4 position [[position]]; };
vertex vout direct_vertex(vin in [[stage_in]]) {
    vout out;
    out.position = float4(in.position, 0.0, 1.0);
    return out;
}
)MSL";
            static const char direct_fragment_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
fragment float4 direct_fragment() {
    return float4(1.0, 0.0, 0.0, 1.0);
}
)MSL";
            Eu4Program direct_source = {
                .vertex = {(const uint8_t *)direct_vertex_glsl,
                           sizeof(direct_vertex_glsl) - 1},
                .fragment = {(const uint8_t *)direct_fragment_glsl,
                             sizeof(direct_fragment_glsl) - 1}};
            eu4_workload_set_shader_identities(&direct_source);
            Eu4MetalProgram direct_program = {};
            direct_program.vertex = {(const uint8_t *)direct_vertex_msl,
                                     sizeof(direct_vertex_msl) - 1};
            direct_program.fragment = {(const uint8_t *)direct_fragment_msl,
                                       sizeof(direct_fragment_msl) - 1};
            strcpy(direct_program.vertex_entry, "direct_vertex");
            strcpy(direct_program.fragment_entry, "direct_fragment");
            memcpy(direct_program.vertex_identity, direct_source.vertex_identity,
                   EU4_HASH_CAP);
            memcpy(direct_program.fragment_identity,
                   direct_source.fragment_identity, EU4_HASH_CAP);
            strcpy(direct_program.attributes[0].name, "in_POSITION");
            direct_program.attributes[0].components = 2;
            direct_program.constants_binding = EU4_METAL_NO_BINDING;
            direct_program.uniform_binding = EU4_METAL_NO_BINDING;
            Eu4Workload metal_ordered = ordered;
            metal_ordered.programs = &direct_source;
            metal_ordered.program_count = 1;
            if (eu4_workload_validate(&metal_ordered, reason, sizeof(reason)) !=
                EU4_OK) {
                fprintf(stderr, "direct Metal workload invalid: %s\n", reason);
                return 4;
            }
            const Eu4MetalProgram *table[1] = {&direct_program};
            Eu4MetalResources *metal = NULL;
            Eu4Status status = metal_prepare(metal_device, &metal_ordered, table,
                                             1, &metal, reason, sizeof(reason));
            if (status == EU4_OK) {
                id<MTLCommandQueue> queue = [metal_device newCommandQueue];
                if (queue == nil) {
                    fprintf(stderr, "ordered Metal control has no queue\n");
                    failures++;
                } else {
                    auto fail = [&](const char *message) {
                        fprintf(stderr, "%s\n", message);
                        failures++;
                    };
                    id<MTLCommandBuffer> command = [queue commandBuffer];
                    /* A rejected first operation must not bind the buffer. */
                    id<MTLCommandBuffer> rejected = [queue commandBuffer];
                    if (metal_execute_operation(metal, 1, rejected, reason,
                                                sizeof(reason)) != EU4_INVALID_INPUT) {
                        fail("rejected operation bound the command buffer");
                    }
                    bool associated = false;
                    for (size_t step = 0;
                         step < sizeof(kCursorSequence) / sizeof(kCursorSequence[0]);
                         step++) {
                        if (associated && metal_execute_operation(
                                metal, kCursorSequence[step].index, rejected,
                                reason, sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("alternate command buffer admitted an operation");
                            break;
                        }
                        Eu4Status observed = metal_execute_operation(
                            metal, kCursorSequence[step].index, command, reason,
                            sizeof(reason));
                        if (observed == EU4_OK) associated = true;
                        if (observed != kCursorSequence[step].expected) {
                            fprintf(stderr,
                                    "ordered Metal step %zu: expected %d, got %d (%s)\n",
                                    step, (int)kCursorSequence[step].expected,
                                    (int)observed, reason);
                            failures++;
                            break;
                        }
                    }
                    if (complete_metal_command(command, reason,
                                               sizeof(reason)) != EU4_OK) {
                        fprintf(stderr, "ordered Metal command failed: %s\n",
                                reason);
                        failures++;
                    }
                    Eu4MetalResources *bound = NULL;
                    status = metal_prepare(metal_device, &metal_ordered, table,
                                           1, &bound, reason, sizeof(reason));
                    if (status != EU4_OK) {
                        fail("command-buffer control preparation failed");
                    } else {
                        id<MTLCommandBuffer> a = [queue commandBuffer];
                        id<MTLCommandBuffer> b = [queue commandBuffer];
                        id<MTLTexture> readback = nil;
                        if (metal_incremental_complete(bound, a, reason,
                                                       sizeof(reason)) !=
                            EU4_INVALID_INPUT) {
                            fail("incremental completion admitted an ordered "
                                 "context");
                        }
                        auto prepare_readback = [&](uint32_t target,
                                                    id<MTLCommandBuffer> buffer) {
                            readback = nil;
                            return metal_prepare_readback(
                                bound, target, buffer, &readback, reason,
                                sizeof(reason));
                        };
                        if (prepare_readback(99, b) != EU4_INVALID_INPUT ||
                            prepare_readback(0, a) != EU4_OK ||
                            prepare_readback(0, b) != EU4_INVALID_INPUT ||
                            metal_execute_operation(bound, 0, b, reason,
                                                    sizeof(reason)) != EU4_INVALID_INPUT ||
                            metal_execute_operation(bound, 0, a, reason,
                                                    sizeof(reason)) != EU4_OK ||
                            prepare_readback(0, a) != EU4_OK ||
                            readback == nil) {
                            fail("command-buffer association failed");
                        }
                        if (complete_metal_command(a, reason,
                                                   sizeof(reason)) != EU4_OK) {
                            fail("the command-buffer control submission failed");
                        }
                        if (metal_execute_operation(bound, 1, a, reason,
                                                    sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("a submitted command admitted an operation");
                        }
                        id<MTLTexture> stale = nil;
                        if (metal_prepare_readback(bound, 0, a, &stale, reason,
                                                   sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("a submitted command admitted a readback");
                        }
                        if (metal_complete_submission(bound, a, reason,
                                                      sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("completion outside an admissible boundary was admitted");
                        }
                    }
                    metal_release(bound);

                    /* Interior frame boundary: the update is submitted, the
                       draw executes on the successor command buffer, and the
                       index-buffer contents persist across the submission. */
                    Eu4MetalResources *framed = NULL;
                    Eu4Operation frame_ops[3] = {};
                    frame_ops[0] = metal_ordered.operations[0];
                    frame_ops[1].kind = EU4_OP_FRAME;
                    frame_ops[2] = metal_ordered.operations[1];
                    Eu4Workload frame_workload = metal_ordered;
                    frame_workload.operations = frame_ops;
                    frame_workload.operation_count = 3;
                    if (eu4_workload_validate(&frame_workload, reason,
                                              sizeof(reason)) != EU4_OK ||
                        metal_prepare(metal_device, &frame_workload, table, 1,
                                      &framed, reason, sizeof(reason)) != EU4_OK) {
                        fail("frame-boundary workload preparation failed");
                    } else {
                        id<MTLCommandBuffer> first = [queue commandBuffer];
                        id<MTLCommandBuffer> next = [queue commandBuffer];
                        id<MTLCommandBuffer> repeated = [queue commandBuffer];
                        if (metal_frame_transition(framed, 0, first, reason,
                                                   sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("transition admitted a non-frame operation");
                        }
                        if (metal_execute_operation(framed, 0, first, reason,
                                                    sizeof(reason)) != EU4_OK) {
                            fail("frame-boundary update failed");
                        }
                        if (metal_frame_transition(framed, 1, next, reason,
                                                   sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("transition admitted an incomplete preceding submission");
                        }
                        if (complete_metal_command(first, reason,
                                                   sizeof(reason)) != EU4_OK ||
                            metal_complete_submission(framed, first, reason,
                                                      sizeof(reason)) != EU4_OK) {
                            fail("frame-boundary submission did not complete");
                        }
                        if (metal_complete_submission(framed, first, reason,
                                                      sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("completed submission was released twice");
                        }
                        {
                            id<MTLCommandBuffer> direct = [queue commandBuffer];
                            id<MTLTexture> observed = nil;
                            if (metal_prepare_readback(framed, 0, direct, &observed,
                                                       reason, sizeof(reason)) !=
                                EU4_INVALID_INPUT) {
                                fail("readback reassociated after completion");
                            }
                            if (metal_execute_operation(framed, 2, direct, reason,
                                                        sizeof(reason)) !=
                                EU4_INVALID_INPUT) {
                                fail("ordinary operation reassociated after completion");
                            }
                        }
                        if (metal_frame_transition(framed, 1, first, reason,
                                                   sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("transition admitted a completed successor");
                        }
                        if (metal_frame_transition(framed, 1, next, reason,
                                                   sizeof(reason)) != EU4_OK) {
                            fail("valid frame transition was refused");
                        }
                        if (metal_frame_transition(framed, 1, repeated, reason,
                                                   sizeof(reason)) != EU4_INVALID_INPUT) {
                            fail("repeated frame transition was admitted");
                        }
                        if (metal_execute_operation(framed, 2, next, reason,
                                                    sizeof(reason)) != EU4_OK) {
                            fail("post-boundary draw failed");
                        }
                        if (complete_metal_command(next, reason,
                                                   sizeof(reason)) != EU4_OK) {
                            fail("post-boundary submission failed");
                        }
                    }
                    metal_release(framed);

                    /* Test-local injection: initialization failure is sticky. */
                    Eu4Target clear_target = target;
                    clear_target.initialization = EU4_ATTACHMENT_CLEAR;
                    clear_target.initial_color = (Eu4Bytes){NULL, 0};
                    clear_target.initial_color_clear_present = true;
                    clear_target.initial_color_clear[3] = 1.0f;
                    Eu4Workload clear_workload = metal_ordered;
                    clear_workload.targets = &clear_target;
                    clear_workload.target_count = 1;
                    Eu4MetalResources *fresh = NULL;
                    if (eu4_workload_validate(&clear_workload, reason,
                                              sizeof(reason)) != EU4_OK ||
                        metal_prepare(metal_device, &clear_workload, table, 1,
                                      &fresh, reason, sizeof(reason)) != EU4_OK) {
                        fprintf(stderr, "sticky readback preparation failed\n");
                        failures++;
                    } else {
                        id<MTLCommandBuffer> pending = [queue commandBuffer];
                        Method method = class_getInstanceMethod(
                            [pending class],
                            @selector(renderCommandEncoderWithDescriptor:));
                        if (method == NULL) {
                            fail("Metal encoder method is unavailable");
                        } else {
                            g_metal_encoder_original =
                                method_getImplementation(method);
                            method_setImplementation(method,
                                                     (IMP)fail_metal_encoder);
                            g_fail_metal_encoder = true;
                            id<MTLTexture> texture = nil;
                            Eu4Status encoded = metal_prepare_readback(
                                fresh, 0, pending, &texture, reason,
                                sizeof(reason));
                            g_fail_metal_encoder = false;
                            method_setImplementation(method,
                                                     g_metal_encoder_original);
                            if (encoded != EU4_EXECUTION_ERROR || texture != nil) {
                                fail("injected initialization failure was not "
                                     "sticky");
                            } else if (
                                metal_prepare_readback(
                                    fresh, 0, pending, &texture, reason,
                                    sizeof(reason)) != EU4_INVALID_INPUT ||
                                metal_execute_operation(
                                    fresh, 0, pending, reason,
                                    sizeof(reason)) != EU4_INVALID_INPUT) {
                                fail("sticky failure did not reject the same "
                                     "command buffer");
                            }
                        }
                    }
                    metal_release(fresh);
                }
            } else {
                fprintf(stderr, "ordered Metal preparation failed: %d (%s)\n",
                        (int)status, reason);
                failures++;
            }
            metal_release(metal);
            /* A mismatched derived program is refused before any GPU object is
               retained; releasing the returned (null) handle is safe. */
            Eu4MetalProgram mismatched = direct_program;
            memset(mismatched.vertex_identity, '0',
                   sizeof(mismatched.vertex_identity) - 1);
            Eu4MetalResources *partial = NULL;
            const Eu4MetalProgram *bad_table[1] = {&mismatched};
            status = metal_prepare(metal_device, &metal_ordered, bad_table, 1,
                                   &partial, reason, sizeof(reason));
            metal_release(partial);
            if (status != EU4_INVALID_INPUT || partial != NULL) {
                fprintf(stderr, "partial Metal preparation was not refused: %d\n",
                        (int)status);
                failures++;
            }
        }
        Trial baseline = {};
        baseline.workload = workload;
        baseline.target = target;
        baseline.program = program;
        baseline.operation = operation;
        baseline.attributes[0] = attributes[0];
        baseline.attributes[1] = attributes[1];
        baseline.buffers[0] = buffers[0];
        baseline.buffers[1] = buffers[1];
        Trial trial = {};
        auto reset = [&] { reset_fixture(&trial, &baseline); };
        auto expect = [&](const char *label, Eu4Status status,
                          const char *fragment = nullptr) {
            expect_status(label, &trial.workload, status, fragment, &failures);
        };
        auto reject = [&](const char *label, const char *fragment, auto mutate) {
            reset();
            mutate(trial);
            expect(label, EU4_INVALID_INPUT, fragment);
        };
        auto extent_pair = [&](const char *label, size_t exact) {
            trial.workload.buffers[0].bytes.size = exact;
            expect(label, EU4_OK);
            trial.workload.buffers[0].bytes.size = exact - 1;
            expect(label, EU4_INVALID_INPUT, "span runs past");
            trial.workload.buffers[0].bytes.size = exact;
        };
        auto extent_trial = [&] {
            reset();
            trial.workload.buffers[0].bytes.data = vertex_storage;
            trial.workload.buffers[0].bytes.size = sizeof(vertex_storage);
            trial.attributes[0].components = 3;
            trial.attributes[0].offset = 0;
            trial.attributes[0].stride = 20;
            trial.attributes[1].enabled = false;
            trial.attributes[1].buffer_index = EU4_NO_BUFFER;
        };

        reset();
        trial.target.width = 1u << 31;
        trial.target.height = 1u << 31;
        trial.target.initial_color.size = 0;
        expect("target outside the signed GL domain", EU4_INVALID_INPUT,
               "dimension domain");
        reject("seed with null data pointer", "initial colour",
               [](Trial &t) { t.target.initial_color.data = nullptr; });
        reject("shader with null data pointer", "shader source",
               [](Trial &t) { t.program.vertex.data = nullptr; });
        reject("mismatching shader identity", "shader identity",
               [](Trial &t) {
                   memset(t.program.vertex_identity, '0',
                          sizeof(t.program.vertex_identity) - 1);
               });
        reject("attribute count with null array", "attribute descriptors",
               [](Trial &t) { t.operation.value.draw.attributes = nullptr; });
        reject("buffer with null data pointer", "backing storage",
               [](Trial &t) { t.buffers[0].bytes.data = nullptr; });
        reject("non-indexed draw with a base vertex", "base vertex",
               [](Trial &t) { t.operation.value.draw.draw.base_vertex = 1; });
        reject("missing buffer reference", "missing buffer",
               [](Trial &t) { t.attributes[0].buffer_index = 1; });
        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.target.color_texture = 0;
        expect("target colour texture is not target-owned storage",
               EU4_INVALID_INPUT, "target-owned");
        trial.target.color_texture = -1;
        trial.workload.textures = nullptr;
        trial.workload.texture_count = 0;

        reset();
        trial.program.constants = constants;
        trial.program.constant_count = 2;
        expect("disjoint constant stages", EU4_OK);
        trial.program.constants[1].stages = EU4_STAGE_VERTEX;
        expect("overlapping constant stages", EU4_INVALID_INPUT,
               "ambiguous stage scope");

        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.operation.value.draw.texture_bindings = &binding;
        trial.operation.value.draw.texture_binding_count = 1;
        expect("BC3 non-block-multiple image", EU4_OK);
        levels[0].data.size = 63;
        expect("truncated BC3 payload", EU4_INVALID_INPUT, "payload is too small");
        levels[0].data.size = 64;

        /* Direct-native representation contradictions are rejected even when
           the field was not produced by the serialized loader. */
        uint8_t direct_payload[64] = {0};
        Eu4TextureLevel direct_level = {
            .level = 0, .width = 2, .height = 2,
            .internal_format = 0x8058u, .layout = EU4_LAYOUT_RGBA8,
            .compressed = false, .row_stride = 8,
            .data = {direct_payload, sizeof(direct_payload)}};
        Eu4Texture direct_texture = {.target = 0x0DE1u,
                                     .levels = &direct_level,
                                     .level_count = 1};
        reset();
        trial.workload.textures = &direct_texture;
        trial.workload.texture_count = 1;
        expect("direct 2D texture level", EU4_OK);
        direct_level.faces[3] = (Eu4Bytes){direct_payload,
                                           sizeof(direct_payload)};
        expect("direct 2D level with a later cube face", EU4_INVALID_INPUT,
               "supplies cube faces");
        direct_level.faces[3] = (Eu4Bytes){NULL, 4};
        expect("direct 2D level with a cube-face extent only", EU4_INVALID_INPUT,
               "supplies cube faces");
        direct_level.faces[3] = (Eu4Bytes){NULL, 0};
        direct_texture.target = 0x8513u;
        for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
            direct_level.faces[face] =
                (Eu4Bytes){direct_payload, sizeof(direct_payload)};
        }
        expect("direct cube level with a 2D payload", EU4_INVALID_INPUT,
               "supplies a 2D payload");
        direct_level.data = (Eu4Bytes){NULL, 0};
        expect("direct cube texture level", EU4_OK);

        reset();
        texture.level_count = 2;
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        expect("duplicate mipmap level", EU4_INVALID_INPUT, "repeats mip level");
        texture.level_count = 1;

        reset();
        trial.operation.value.draw.uniforms = uniforms;
        trial.operation.value.draw.uniform_count = 1;
        expect("float matrix uniform", EU4_OK);
        uniforms[0].scalar = EU4_UNIFORM_INT;
        expect("integer matrix uniform", EU4_INVALID_INPUT, "representable matrix");
        uniforms[0].scalar = EU4_UNIFORM_FLOAT;

        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.operation.value.draw.texture_bindings = &binding;
        trial.operation.value.draw.texture_binding_count = 1;
        trial.operation.value.draw.uniforms = uniforms;
        trial.operation.value.draw.uniform_count = 2;
        expect("duplicate uniform name", EU4_INVALID_INPUT, "duplicate uniform name");
        trial.operation.value.draw.uniforms = nullptr;
        trial.operation.value.draw.uniform_count = 0;
        trial.operation.value.draw.samplers = samplers;
        trial.operation.value.draw.sampler_count = 2;
        expect("duplicate sampler name", EU4_INVALID_INPUT, "duplicate sampler name");
        trial.operation.value.draw.uniforms = uniforms;
        trial.operation.value.draw.uniform_count = 1;
        trial.operation.value.draw.uniforms[0].name[0] = 0;
        snprintf(trial.operation.value.draw.uniforms[0].name,
                 sizeof(trial.operation.value.draw.uniforms[0].name), "MapSampler");
        trial.operation.value.draw.samplers = samplers;
        trial.operation.value.draw.sampler_count = 1;
        expect("uniform and sampler name collision", EU4_INVALID_INPUT,
               "ambiguous shader binding name");

        reject("unterminated attribute name", "name is not terminated",
               [](Trial &t) {
                   memset(t.attributes[0].name, 'A', sizeof(t.attributes[0].name));
               });
        reject("missing texture bindings", "texture binding descriptors are missing",
               [](Trial &t) {
                   t.operation.value.draw.texture_binding_count = 1;
                   t.operation.value.draw.texture_bindings = nullptr;
               });
        reset();
        trial.operation.value.draw.state.scissor = true;
        trial.operation.value.draw.state.scissor_box[0] = -1;
        trial.operation.value.draw.state.scissor_box[2] = 4;
        trial.operation.value.draw.state.scissor_box[3] = 4;
        expect("negative scissor origin", EU4_OK);
        trial.operation.value.draw.state.scissor_box[2] = -4;
        expect("negative scissor extent", EU4_INVALID_INPUT, "negative extent");

        /* Discrete index widths decode their high value, not a truncated one. */
        uint8_t indexes8[2] = {0, 255};
        uint16_t indexes16[2] = {0, 256};
        uint32_t indexes32[2] = {0, 65536};
        const struct { const uint8_t *data; uint32_t width; int64_t expected; }
            widths[3] = {{indexes8, 1, 255},
                         {(const uint8_t *)indexes16, 2, 256},
                         {(const uint8_t *)indexes32, 4, 65536}};
        for (size_t i = 0; i < 3; i++) {
            int64_t vmax = -1;
            Eu4IndexRangeStatus range = eu4_gfx_indexed_range(
                widths[i].data, 2 * widths[i].width, 0, widths[i].width, 2, 0,
                &vmax);
            if (range != EU4_INDEX_RANGE_OK || vmax != widths[i].expected) {
                fprintf(stderr, "index width %u decoded to %lld\n",
                        widths[i].width, (long long)vmax);
                failures++;
            }
        }

        /* Indexed integration: 9+2 accesses byte 232. */
        extent_trial();
        trial.workload.buffer_count = 2;
        trial.buffers[1].bytes.data = (const uint8_t *)indices16;
        trial.buffers[1].bytes.size = sizeof(indices16);
        trial.operation.value.draw.draw.indexed = true;
        trial.operation.value.draw.draw.index_type = 0x1403u;
        trial.operation.value.draw.draw.index_buffer = 1;
        trial.operation.value.draw.draw.index_offset = 0;
        trial.operation.value.draw.draw.base_vertex = 2;
        extent_pair("indexed extent", 232);
        trial.operation.value.draw.draw.base_vertex = -5;
        expect("negative effective vertex", EU4_INVALID_INPUT, "out-of-domain");
        trial.operation.value.draw.draw.base_vertex = 0;
        trial.workload.buffers[1].bytes.size = 10;
        expect("truncated index range", EU4_INVALID_INPUT, "index range");
        trial.workload.buffers[1].bytes.data = offset_indices;
        trial.workload.buffers[1].bytes.size = sizeof(offset_indices);
        trial.operation.value.draw.draw.index_offset = 2;
        expect("nonzero index byte offset", EU4_OK);

        /* Instance-rate and ordinary extents share one single-attribute trial. */
        extent_trial();
        trial.attributes[0].divisor = 2;
        trial.operation.value.draw.draw.instance_count = 4;
        extent_pair("instance-rate extent", 32);

        extent_trial();
        extent_pair("attribute extent", 112);
        if (failures != 0) return 4;

        /* A producer-owned workload has no loader owner: release is a no-op. */
        eu4_workload_release(&workload);
        if (workload.targets != &target || workload.target_count != 1 ||
            workload.programs != &program || workload.program_count != 1 ||
            workload.operations != &operation || workload.operation_count != 1 ||
            workload.buffers != buffers || workload.buffer_count != 1 ||
            eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "release damaged a producer-owned workload\n");
            return 4;
        }

        Eu4GlIdentity identity = {};
        Eu4Status status = eu4_replay_gl(&workload, output.UTF8String, NULL,
                                         &identity, reason, sizeof(reason));
        if (status != EU4_OK) {
            fprintf(stderr, "direct workload: status %d: %s\n", (int)status, reason);
            return status == EU4_UNSUPPORTED ? 3 : 4;
        }
        return 0;
    }
}
