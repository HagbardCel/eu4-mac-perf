/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator on shallow trial copies,
 * and renders through the ordinary validator and adapter. The test suite
 * compares the rendered bytes with the serialized execution of the fixture.
 * This is a test host, not a maintained execution mode. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#import <objc/runtime.h>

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

static int run_capture_control(NSString *input, NSString *output, int depth,
                               int rgb_texture) {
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
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGB8, 2, 2, 0, GL_RGBA,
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

    establish_scratch(scratch_texture, scratch_buffer, pack_buffer);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    check("final");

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


/* Lifecycle control: the backend execution boundary refuses transitions the
 * serialized loader already rejects. Each case uses fresh resources because a
 * failed operation is sticky. */
static int lifecycle_expect(const char *label, size_t step,
                            Eu4Status actual, Eu4Status expected) {
    if (actual != expected) {
        fprintf(stderr, "lifecycle '%s' step %zu: expected %d, got %d\n",
                label, step, (int)expected, (int)actual);
        return 1;
    }
    return 0;
}

static int lifecycle_gl(const Eu4Workload *workload, const char *label,
                        const Eu4Status *expected, size_t steps) {
    Eu4GlResources *resources = NULL;
    char reason[512] = {0};
    if (gl_prepare(workload, &resources, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "lifecycle '%s' preparation failed: %s\n", label, reason);
        return 1;
    }
    int failures = 0;
    for (size_t step = 0; step < steps && failures == 0; step++) {
        failures += lifecycle_expect(
            label, step, gl_execute_operation(resources, step, reason,
                                              sizeof(reason)), expected[step]);
    }
    gl_release(resources);
    return failures;
}

static int lifecycle_metal(id<MTLDevice> device, id<MTLCommandQueue> queue,
                           const Eu4Workload *workload, const char *label,
                           const Eu4Status *expected, size_t steps) {
    Eu4MetalResources *resources = NULL;
    char reason[512] = {0};
    Eu4Status status = metal_prepare(device, workload, NULL, 0, &resources,
                                     reason, sizeof(reason));
    if (status != EU4_OK) {
        fprintf(stderr, "lifecycle '%s' Metal preparation failed: %s\n", label,
                reason);
        return 1;
    }
    int failures = 0;
    for (size_t step = 0; step < steps && failures == 0; step++) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        failures += lifecycle_expect(
            label, step, metal_execute_operation(resources, step, command,
                                                 reason, sizeof(reason)),
            expected[step]);
    }
    metal_release(resources);
    return failures;
}

static int run_lifecycle_control(void) {
    static uint8_t level_bytes[16] = {1, 2, 3, 4, 5, 6, 7, 8,
                                      9, 10, 11, 12, 13, 14, 15, 16};
    static uint8_t buffer_bytes[16] = {0};
    static uint8_t seed_bytes[4] = {0, 0, 0, 255};
    static uint8_t recreate_bytes[16] = {9, 8, 7, 6, 5, 4, 3, 2,
                                         1, 0, 1, 0, 1, 0, 1, 0};
    Eu4TextureLevel level = {
        .level = 0, .width = 2, .height = 2, .internal_format = 0x8058u,
        .layout = EU4_LAYOUT_RGBA8, .compressed = false, .row_stride = 8,
        .data = {level_bytes, sizeof(level_bytes)}};
    Eu4Texture texture = {.target = 0x0DE1u, .base_level = 0, .max_level = 0,
                          .levels = &level, .level_count = 1};
    Eu4Buffer buffer = {.bytes = {buffer_bytes, sizeof(buffer_bytes)}};
    Eu4Target target = {
        .width = 1, .height = 1, .internal_format = 0x8058u, .samples = 1,
        .color_bits = {8, 8, 8, 8}, .color_texture = -1,
        .initialization = EU4_ATTACHMENT_SEED,
        .initial_layout = EU4_LAYOUT_BGRA8,
        .initial_origin = EU4_ORIGIN_LOWER_LEFT,
        .initial_color = {seed_bytes, sizeof(seed_bytes)}};
    Eu4Texture textures[1] = {texture};
    Eu4Operation double_destroy[2] = {};
    double_destroy[0].kind = double_destroy[1].kind = EU4_OP_BUFFER_DESTROY;
    double_destroy[0].value.buffer_destroy.buffer = 0;
    double_destroy[1].value.buffer_destroy.buffer = 0;
    Eu4Operation update_after_destroy[2] = {};
    update_after_destroy[0].kind = EU4_OP_BUFFER_DESTROY;
    update_after_destroy[1].kind = EU4_OP_BUFFER_UPDATE;
    update_after_destroy[1].value.buffer_update.buffer = 0;
    update_after_destroy[1].value.buffer_update.offset = 0;
    update_after_destroy[1].value.buffer_update.data =
        (Eu4Bytes){buffer_bytes, sizeof(buffer_bytes)};
    Eu4Operation recreate_live[1] = {};
    recreate_live[0].kind = EU4_OP_BUFFER_RECREATE;
    recreate_live[0].value.buffer_recreate.buffer = 0;
    recreate_live[0].value.buffer_recreate.data =
        (Eu4Bytes){recreate_bytes, sizeof(recreate_bytes)};
    Eu4Operation texture_double_destroy[2] = {};
    texture_double_destroy[0].kind = texture_double_destroy[1].kind =
        EU4_OP_TEXTURE_DESTROY;
    texture_double_destroy[0].value.texture_destroy.texture = 0;
    texture_double_destroy[1].value.texture_destroy.texture = 0;
    Eu4Operation texture_recreate_live[1] = {};
    texture_recreate_live[0].kind = EU4_OP_TEXTURE_RECREATE;
    texture_recreate_live[0].value.texture_recreate.texture = 0;
    texture_recreate_live[0].value.texture_recreate.data =
        (Eu4Bytes){recreate_bytes, sizeof(recreate_bytes)};
    Eu4Operation owned_destroy[1] = {};
    owned_destroy[0].kind = EU4_OP_TEXTURE_DESTROY;
    owned_destroy[0].value.texture_destroy.texture = 0;
    Eu4Workload base = {
        .buffers = &buffer, .buffer_count = 1,
        .targets = &target, .target_count = 1,
        .programs = NULL, .program_count = 0,
        .output_target = 0};
    int failures = 0;
    char context_reason[512] = {0};
    void *gl_context = NULL, *gl_format = NULL;
    if (eu4_gl_context_open(&gl_context, &gl_format, context_reason,
                            sizeof(context_reason)) != EU4_OK) {
        fprintf(stderr, "lifecycle control has no GL context: %s\n",
                context_reason);
        return 1;
    }
    CGLSetCurrentContext((CGLContextObj)gl_context);

    Eu4Workload workload = base;
    workload.operations = double_destroy;
    workload.operation_count = 2;
    static const Eu4Status double_status[2] = {EU4_OK, EU4_INVALID_INPUT};
    failures += lifecycle_gl(&workload, "buffer double destroy",
                             double_status, 2);
    workload.operations = update_after_destroy;
    failures += lifecycle_gl(&workload, "buffer update after destroy",
                             double_status, 2);
    workload.operations = recreate_live;
    workload.operation_count = 1;
    static const Eu4Status one_invalid[1] = {EU4_INVALID_INPUT};
    failures += lifecycle_gl(&workload, "buffer recreate while live",
                             one_invalid, 1);
    workload = base;
    workload.textures = textures;
    workload.texture_count = 1;
    workload.operations = texture_double_destroy;
    workload.operation_count = 2;
    failures += lifecycle_gl(&workload, "texture double destroy",
                             double_status, 2);
    workload.operations = texture_recreate_live;
    workload.operation_count = 1;
    failures += lifecycle_gl(&workload, "texture recreate while live",
                             one_invalid, 1);
    textures[0].levels = NULL;
    textures[0].level_count = 0;
    workload.operations = owned_destroy;
    workload.operation_count = 1;
    workload.targets = &target;
    target.color_texture = 0;
    static const Eu4Status one_unsupported[1] = {EU4_UNSUPPORTED};
    failures += lifecycle_gl(&workload, "target-owned destroy",
                             one_unsupported, 1);
    eu4_gl_context_close(gl_context, gl_format);

    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        fprintf(stderr, "lifecycle control has no Metal device\n");
        return failures + 1;
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (queue == nil) {
        fprintf(stderr, "lifecycle control has no Metal queue\n");
        return failures + 1;
    }
    textures[0] = texture;
    target.color_texture = -1;
    workload = base;
    workload.operations = double_destroy;
    workload.operation_count = 2;
    failures += lifecycle_metal(device, queue, &workload, "Metal buffer double destroy",
                                double_status, 2);
    workload.operations = update_after_destroy;
    failures += lifecycle_metal(device, queue, &workload,
                                "Metal buffer update after destroy",
                                double_status, 2);
    workload.operations = recreate_live;
    workload.operation_count = 1;
    failures += lifecycle_metal(device, queue, &workload,
                                "Metal buffer recreate while live",
                                one_invalid, 1);
    workload = base;
    workload.textures = textures;
    workload.texture_count = 1;
    workload.operations = texture_double_destroy;
    workload.operation_count = 2;
    failures += lifecycle_metal(device, queue, &workload,
                                "Metal texture double destroy", double_status, 2);
    workload.operations = texture_recreate_live;
    workload.operation_count = 1;
    failures += lifecycle_metal(device, queue, &workload,
                                "Metal texture recreate while live",
                                one_invalid, 1);
    return failures;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        bool capture = false, depth = false, rgb_texture = false;
        bool lifecycle = false;
        bool cube_observation = false, preexisting_error = false;
        for (int i = 1; i < argc; i++) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            if ([flag isEqualToString:@"--capture"]) capture = true;
            else if ([flag isEqualToString:@"--depth"]) depth = true;
            else if ([flag isEqualToString:@"--rgb-texture"]) rgb_texture = true;
            else if ([flag isEqualToString:@"--observe-cube-inconsistent"])
                cube_observation = true;
            else if ([flag isEqualToString:@"--observe-preexisting-error"])
                preexisting_error = true;
            else if ([flag isEqualToString:@"--lifecycle"]) lifecycle = true;
            else if ([flag isEqualToString:@"--input"] && i + 1 < argc) input = @(argv[++i]);
            else if ([flag isEqualToString:@"--out"] && i + 1 < argc) output = @(argv[++i]);
            else {
                fprintf(stderr, "invalid argument: %s\n", argv[i]);
                return 2;
            }
        }
        if (input == nil || output == nil) {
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
        if (lifecycle) return run_lifecycle_control();
        if (capture) {
            return run_capture_control(input, output, depth ? 1 : 0,
                                       rgb_texture ? 1 : 0);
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
                    [command commit];
                    [command waitUntilCompleted];
                    if (command.status != MTLCommandBufferStatusCompleted ||
                        command.error != nil) {
                        fprintf(stderr, "ordered Metal command failed: %s\n",
                                command.error.localizedDescription.UTF8String
                                    ?: "status");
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
                        [a commit];
                        [a waitUntilCompleted];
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
                        [first commit];
                        [first waitUntilCompleted];
                        if (first.status != MTLCommandBufferStatusCompleted ||
                            first.error != nil ||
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
                        [next commit];
                        [next waitUntilCompleted];
                        if (next.status != MTLCommandBufferStatusCompleted ||
                            next.error != nil) {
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
