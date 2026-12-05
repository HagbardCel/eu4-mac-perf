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

static const char incremental_fill_vertex_glsl[] =
    "#version 120\nattribute vec2 in_POSITION;\n"
    "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
static const char incremental_fill_fragment_glsl[] =
    "#version 120\nvoid main() { gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); }\n";
static const char incremental_fill_vertex_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct Vin { float2 position [[attribute(0)]]; };
struct VOut { float4 position [[position]]; };
vertex VOut vmain(Vin in [[stage_in]]) {
    VOut out;
    out.position = float4(in.position, 0.0, 1.0);
    return out;
}
)MSL";
static const char incremental_fill_fragment_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
fragment float4 fmain() { return float4(1.0, 0.0, 0.0, 1.0); }
)MSL";
static const char incremental_sample_vertex_glsl[] =
    "#version 120\nattribute vec2 in_POSITION;\nvarying vec2 v_uv;\n"
    "void main() { v_uv = (in_POSITION + 1.0) * 0.5; "
    "gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
static const char incremental_sample_fragment_glsl[] =
    "#version 120\nuniform sampler2D MapSampler;\nvarying vec2 v_uv;\n"
    "void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n";
static const char incremental_sample_vertex_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct Vin { float2 position [[attribute(0)]]; };
struct VOut { float4 position [[position]]; float2 uv; };
vertex VOut vmain(Vin in [[stage_in]]) {
    VOut out;
    out.position = float4(in.position, 0.0, 1.0);
    out.uv = (in.position + 1.0) * 0.5;
    return out;
}
)MSL";
static const char incremental_sample_fragment_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct VOut { float4 position [[position]]; float2 uv; };
fragment float4 fmain(VOut in [[stage_in]],
                      texture2d<float> MapSampler [[texture(0)]],
                      sampler MapSamplerSampler [[sampler(0)]]) {
    return float4(MapSampler.sample(MapSamplerSampler, in.uv).rgb, 1.0);
}
)MSL";

static int read_metal_pixels(id<MTLTexture> texture, uint8_t *pixels) {
    if (texture == nil) return 0;
    [texture getBytes:pixels bytesPerRow:16
          fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
    return 1;
}

static int run_incremental_metal(NSString *input, NSString *output) {
    NSData *seed = read_blob(input, "blobs/seed.bgra");
    NSData *vertices = read_blob(input, "blobs/vertex.bin");
    if (seed.length != 64 || vertices.length != 120) {
        fprintf(stderr, "incremental metal fixture inputs are incomplete\n");
        return 4;
    }
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        fprintf(stderr, "incremental metal: no device\n");
        return 4;
    }
    char reason[512] = {0};
    int failures = 0;
    auto fail = [&](const char *message) {
        fprintf(stderr, "incremental metal: %s\n", message);
        failures++;
    };
    Eu4Program source = {
        .vertex = {(const uint8_t *)incremental_fill_vertex_glsl,
                   sizeof(incremental_fill_vertex_glsl) - 1},
        .fragment = {(const uint8_t *)incremental_fill_fragment_glsl,
                     sizeof(incremental_fill_fragment_glsl) - 1}};
    eu4_workload_set_shader_identities(&source);
    Eu4MetalProgram program = {};
    program.vertex = {(const uint8_t *)incremental_fill_vertex_msl,
                      sizeof(incremental_fill_vertex_msl) - 1};
    program.fragment = {(const uint8_t *)incremental_fill_fragment_msl,
                        sizeof(incremental_fill_fragment_msl) - 1};
    strcpy(program.vertex_entry, "vmain");
    strcpy(program.fragment_entry, "fmain");
    memcpy(program.vertex_identity, source.vertex_identity, EU4_HASH_CAP);
    memcpy(program.fragment_identity, source.fragment_identity, EU4_HASH_CAP);
    strcpy(program.attributes[0].name, "in_POSITION");
    program.attributes[0].components = 2;
    program.constants_binding = EU4_METAL_NO_BINDING;
    program.uniform_binding = EU4_METAL_NO_BINDING;
    Eu4Program sample_source = {
        .vertex = {(const uint8_t *)incremental_sample_vertex_glsl,
                   sizeof(incremental_sample_vertex_glsl) - 1},
        .fragment = {(const uint8_t *)incremental_sample_fragment_glsl,
                     sizeof(incremental_sample_fragment_glsl) - 1}};
    eu4_workload_set_shader_identities(&sample_source);
    Eu4MetalProgram sample_program = {};
    sample_program.vertex = {(const uint8_t *)incremental_sample_vertex_msl,
                             sizeof(incremental_sample_vertex_msl) - 1};
    sample_program.fragment = {(const uint8_t *)incremental_sample_fragment_msl,
                               sizeof(incremental_sample_fragment_msl) - 1};
    strcpy(sample_program.vertex_entry, "vmain");
    strcpy(sample_program.fragment_entry, "fmain");
    memcpy(sample_program.vertex_identity, sample_source.vertex_identity,
           EU4_HASH_CAP);
    memcpy(sample_program.fragment_identity, sample_source.fragment_identity,
           EU4_HASH_CAP);
    strcpy(sample_program.attributes[0].name, "in_POSITION");
    sample_program.attributes[0].components = 2;
    strcpy(sample_program.samplers[0].name, "MapSampler");
    sample_program.samplers[0].stages = 0x2u;
    sample_program.constants_binding = EU4_METAL_NO_BINDING;
    sample_program.uniform_binding = EU4_METAL_NO_BINDING;
    const Eu4MetalProgram *table[2] = {&program, &sample_program};
    Eu4Target target = {
        .width = 4, .height = 4, .internal_format = 0x8058u, .samples = 1,
        .color_bits = {8, 8, 8, 8}, .color_texture = -1,
        .initialization = EU4_ATTACHMENT_SEED,
        .initial_layout = EU4_LAYOUT_BGRA8,
        .initial_origin = EU4_ORIGIN_LOWER_LEFT,
        .initial_color = {(const uint8_t *)seed.bytes, 64}};
    /* The initial geometry covers only the centre; the update grows it to the
       full quad so the draw's observation changes. */
    static uint8_t small[120] = {};
    const float corners[6][2] = {{-0.5f, -0.5f}, {0.5f, -0.5f}, {-0.5f, 0.5f},
                                 {-0.5f, 0.5f},  {0.5f, -0.5f}, {0.5f, 0.5f}};
    for (size_t i = 0; i < 6; i++) {
        memcpy(small + i * 20, corners[i], sizeof(corners[i]));
        float tint[3] = {1.0f, 1.0f, 1.0f};
        memcpy(small + i * 20 + 8, tint, sizeof(tint));
    }
    Eu4Buffer buffers[1] = {{.bytes = {small, sizeof(small)}}};
    Eu4Attribute attributes[1] = {{
        .location = 0, .name = "in_POSITION", .enabled = true, .components = 2,
        .gl_type = 0x1406u, .stride = 20, .buffer_index = 0}};
    Eu4DrawOperation draw = {};
    draw.draw = (Eu4Draw){.mode = 4, .count = 6, .index_buffer = EU4_NO_BUFFER,
                          .instance_count = 1};
    draw.state = (Eu4State){
        .blend_src_rgb = 1, .blend_dst_rgb = 0, .blend_src_alpha = 1,
        .blend_dst_alpha = 0, .blend_eq_rgb = 0x8006u, .blend_eq_alpha = 0x8006u,
        .color_mask = {1, 1, 1, 1}, .depth_func = 0x0203u,
        .depth_range = {0.0f, 1.0f}, .stencil_func = 0x0207u,
        .stencil_value_mask = 0xFFFFFFFFu, .stencil_fail = 0x1E00u,
        .stencil_zfail = 0x1E00u, .stencil_zpass = 0x1E00u,
        .stencil_write_mask = 0xFFFFFFFFu, .cull_mode = 0x0405u,
        .front_face = 0x0901u, .polygon_mode_front = 0x1B02u,
        .polygon_mode_back = 0x1B02u, .alpha_func = 0x0206u, .alpha_ref = 1.0f,
        .scissor_box = {0, 0, 4, 4}, .viewport = {0, 0, 4, 4},
        .multisample = false, .gl_captured = true};
    draw.attributes = attributes;
    draw.attribute_count = 1;
    Eu4Operation draw_operation = {.kind = EU4_OP_DRAW};
    draw_operation.value.draw = draw;
    Eu4Operation buffer_update = {.kind = EU4_OP_BUFFER_UPDATE};
    buffer_update.value.buffer_update.buffer = 0;
    buffer_update.value.buffer_update.offset = 0;
    buffer_update.value.buffer_update.data = {(const uint8_t *)vertices.bytes,
                                              (size_t)vertices.length};
    Eu4Operation buffer_destroy = {.kind = EU4_OP_BUFFER_DESTROY};
    buffer_destroy.value.buffer_destroy.buffer = 0;
    Eu4Operation buffer_recreate = {.kind = EU4_OP_BUFFER_RECREATE};
    buffer_recreate.value.buffer_recreate.buffer = 0;
    buffer_recreate.value.buffer_recreate.data =
        {(const uint8_t *)vertices.bytes, (size_t)vertices.length};
    Eu4Operation immutable_ops[6] = {
        draw_operation, buffer_update, draw_operation,
        buffer_destroy, buffer_recreate, draw_operation};
    Eu4Workload immutable = {
        .buffers = buffers, .buffer_count = 1,
        .targets = &target, .target_count = 1,
        .programs = &source, .program_count = 1,
        .operations = immutable_ops, .operation_count = 6,
        .output_target = 0};
    if (eu4_workload_validate(&immutable, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal immutable invalid: %s\n", reason);
        return 4;
    }
    Eu4Program seed_programs[2] = {source, sample_source};
    Eu4Target targets[2] = {target, target};
    Eu4Workload seed_workload = immutable;
    seed_workload.buffers = NULL;
    seed_workload.buffer_count = 0;
    seed_workload.operations = NULL;
    seed_workload.operation_count = 0;
    seed_workload.programs = seed_programs;
    seed_workload.program_count = 2;
    seed_workload.targets = targets;
    seed_workload.target_count = 2;
    Eu4Workload borrowed_seed = seed_workload;
    borrowed_seed.buffers = buffers;
    borrowed_seed.buffer_count = 1;
    if (eu4_workload_admit_seed(&borrowed_seed, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("a seed with a borrowed buffer was admitted");
    }
    if (eu4_workload_admit_seed(&seed_workload, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "incremental metal seed invalid: %s\n", reason);
        return 4;
    }
    Eu4MetalResources *incremental = NULL;
    if (metal_prepare_incremental(device, &seed_workload, table, 2, &incremental,
                                  reason,
                      sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal seed failed: %s\n", reason);
        return 4;
    }
    Eu4MetalResources *ordered = NULL;
    if (metal_prepare(device, &immutable, table, 1, &ordered, reason,
                      sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal ordered failed: %s\n", reason);
        metal_release(incremental);
        return 4;
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (queue == nil) {
        fail("incremental metal: no queue");
        metal_release(incremental);
        metal_release(ordered);
        return 4;
    }
    uint8_t first_pixels[64] = {0};
    uint8_t second_pixels[64] = {0};
    uint8_t final_pixels[64] = {0};
    uint32_t buffer = 0;
    if (metal_incremental_create_buffer(incremental, {small, sizeof(small)},
                                        false, &buffer, reason,
                                        sizeof(reason)) != EU4_OK) {
        fail("incremental metal buffer creation failed");
    }
    static uint8_t red[16] = {0, 0, 255, 255, 0, 0, 255, 255,
                              0, 0, 255, 255, 0, 0, 255, 255};
    Eu4TextureLevel level = {.level = 0, .width = 2, .height = 2,
                             .internal_format = 0x8058u,
                             .layout = EU4_LAYOUT_RGBA8, .compressed = false,
                             .row_stride = 8, .data = {red, sizeof(red)}};
    Eu4Texture texture = {.target = 0x0DE1u, .base_level = 0, .max_level = 0,
                          .levels = &level, .level_count = 1};
    uint32_t created = 0;
    if (metal_incremental_create_texture(incremental, &texture, &created, reason,
                                         sizeof(reason)) != EU4_OK) {
        fail("incremental metal texture creation failed");
    }
    id<MTLCommandBuffer> first = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &draw_operation, first, reason,
                                  sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal first draw failed: %s\n", reason);
        failures++;
    }
    id<MTLTexture> first_target = nil;
    if (metal_prepare_readback(incremental, 0, first, &first_target, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental metal first readback failed");
    }
    [first commit];
    [first waitUntilCompleted];
    read_metal_pixels(first_target, first_pixels);
    if (metal_incremental_complete(incremental, first, reason,
                                   sizeof(reason)) != EU4_OK) {
        fail("incremental metal first completion failed");
    }
    /* Second submission across the boundary: grow the geometry and draw. */
    id<MTLCommandBuffer> second = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &buffer_update, second, reason,
                                  sizeof(reason)) != EU4_OK ||
        metal_incremental_execute(incremental, &draw_operation, second, reason,
                                  sizeof(reason)) != EU4_OK) {
        fail("incremental metal update/draw failed");
    }
    id<MTLTexture> second_target = nil;
    if (metal_prepare_readback(incremental, 0, second, &second_target, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental metal second readback failed");
    }
    [second commit];
    [second waitUntilCompleted];
    read_metal_pixels(second_target, second_pixels);
    if (metal_incremental_complete(incremental, second, reason,
                                   sizeof(reason)) != EU4_OK) {
        fail("incremental metal second completion failed");
    }
    if (memcmp(first_pixels, second_pixels, 64) == 0) {
        fail("the metal buffer update did not change the observation");
    }
    /* A genuine sampled-texture draw: the created texture's effective contents
       are sampled over the full quad on the second target, compared with
       independently known pixels and the equivalent ordered workload. */
    Eu4SamplerState nearest = {
        .min_filter = 0x2600u, .mag_filter = 0x2600u, .wrap_s = 0x812Fu,
        .wrap_t = 0x812Fu, .wrap_r = 0x812Fu, .min_lod = -1000.0f,
        .max_lod = 1000.0f, .lod_bias = 0.0f, .compare_mode = 0,
        .compare_func = 0x0203u, .anisotropy = 1.0f,
        .gl_sampler_captured = true};
    Eu4TextureBinding sample_binding = {.unit = 0, .texture_index = 0,
                                        .sampler = nearest};
    Eu4SamplerBinding sample_sampler = {.name = "MapSampler", .unit = 0};
    Eu4DrawOperation sample_draw = draw;
    sample_draw.program = 1;
    sample_draw.target = 0;
    sample_draw.texture_bindings = &sample_binding;
    sample_draw.texture_binding_count = 1;
    sample_draw.samplers = &sample_sampler;
    sample_draw.sampler_count = 1;
    Eu4Operation sample_op = {.kind = EU4_OP_DRAW};
    sample_op.value.draw = sample_draw;
    Eu4Operation incremental_sample = sample_op;
    incremental_sample.value.draw.target = 1;
    id<MTLCommandBuffer> sampled = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &incremental_sample, sampled,
                                  reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal sampled draw failed: %s\n", reason);
        failures++;
    }
    id<MTLTexture> sampled_target = nil;
    if (metal_prepare_readback(incremental, 1, sampled, &sampled_target, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental metal sampled readback failed");
    }
    [sampled commit];
    [sampled waitUntilCompleted];
    uint8_t sampled_pixels[64] = {0};
    read_metal_pixels(sampled_target, sampled_pixels);
    if (metal_incremental_complete(incremental, sampled, reason,
                                   sizeof(reason)) != EU4_OK) {
        fail("incremental metal sampled completion failed");
    }
    const uint8_t sampled_known[64] = {
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255};
    if (memcmp(sampled_pixels, sampled_known, 64) != 0) {
        fail("the sampled texture's known pixels were not reproduced");
    }
    Eu4TextureLevel sample_level = level;
    sample_level.data = {red, sizeof(red)};
    Eu4Texture sample_texture = {.target = 0x0DE1u, .base_level = 0,
                                 .max_level = 0, .levels = &sample_level,
                                 .level_count = 1};
    Eu4Buffer sample_buffers[1] = {
        {.bytes = {(const uint8_t *)vertices.bytes, (size_t)vertices.length}}};
    Eu4Operation sample_ops[1] = {sample_op};
    sample_ops[0].value.draw.program = 0;
    Eu4Workload sample_workload = {
        .buffers = sample_buffers, .buffer_count = 1,
        .targets = &target, .target_count = 1,
        .programs = &sample_source, .program_count = 1,
        .textures = &sample_texture, .texture_count = 1,
        .operations = sample_ops, .operation_count = 1, .output_target = 0};
    if (eu4_workload_validate(&sample_workload, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "sampled ordered workload invalid: %s\n", reason);
        failures++;
    } else {
        const Eu4MetalProgram *sample_table[1] = {&sample_program};
        Eu4MetalResources *ordered_sample = NULL;
        if (metal_prepare(device, &sample_workload, sample_table, 1,
                          &ordered_sample, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "sampled ordered preparation failed: %s\n", reason);
            failures++;
        } else {
            id<MTLCommandBuffer> ordered_command = [queue commandBuffer];
            if (metal_execute_operation(ordered_sample, 0, ordered_command,
                                        reason, sizeof(reason)) != EU4_OK) {
                fprintf(stderr, "sampled ordered draw failed: %s\n", reason);
                failures++;
            }
            id<MTLTexture> ordered_texture = nil;
            if (metal_prepare_readback(ordered_sample, 0, ordered_command,
                                       &ordered_texture, reason,
                                       sizeof(reason)) != EU4_OK) {
                fail("sampled ordered readback failed");
            }
            [ordered_command commit];
            [ordered_command waitUntilCompleted];
            uint8_t ordered_pixels[64] = {0};
            read_metal_pixels(ordered_texture, ordered_pixels);
            if (memcmp(sampled_pixels, ordered_pixels, 64) != 0) {
                fail("the sampled draw differs from the ordered replay");
            }
            metal_release(ordered_sample);
        }
    }
    /* Retired references are refused. */
    uint8_t green[16] = {0, 255, 0, 255, 0, 255, 0, 255,
                         0, 255, 0, 255, 0, 255, 0, 255};
    Eu4Operation texture_update = {.kind = EU4_OP_TEXTURE_UPDATE};
    texture_update.value.texture_update.texture = created;
    texture_update.value.texture_update.level = 0;
    texture_update.value.texture_update.data = {green, sizeof(green)};
    Eu4Operation texture_destroy = {.kind = EU4_OP_TEXTURE_DESTROY};
    texture_destroy.value.texture_destroy.texture = created;
    id<MTLCommandBuffer> third = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &texture_update, third, reason,
                                  sizeof(reason)) != EU4_OK) {
        fail("incremental metal texture update failed");
    }
    if (metal_incremental_execute(incremental, &texture_destroy, third, reason,
                                  sizeof(reason)) != EU4_OK ||
        metal_incremental_execute(incremental, &texture_update, third, reason,
                                  sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a retired metal texture reference was admitted");
    }
    if (metal_incremental_execute(incremental, &buffer_destroy, third, reason,
                                  sizeof(reason)) != EU4_OK ||
        metal_incremental_execute(incremental, &draw_operation, third, reason,
                                  sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a retired metal buffer reference was admitted");
    }
    Eu4Operation resurrect = {.kind = EU4_OP_BUFFER_RECREATE};
    resurrect.value.buffer_recreate.buffer = buffer;
    resurrect.value.buffer_recreate.data =
        {(const uint8_t *)vertices.bytes, (size_t)vertices.length};
    if (metal_incremental_execute(incremental, &resurrect, third, reason,
                                  sizeof(reason)) != EU4_UNSUPPORTED) {
        fail("a retired metal identity could be resurrected incrementally");
    }
    id<MTLCommandBuffer> ordered_probe = [queue commandBuffer];
    if (metal_execute_operation(incremental, 0, ordered_probe, reason,
                                sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("the ordered metal entry admitted an incremental execution");
    }
    uint32_t replacement = 0;
    if (metal_incremental_create_buffer(
            incremental, {(const uint8_t *)vertices.bytes, 120}, false,
            &replacement, reason, sizeof(reason)) != EU4_OK) {
        fail("incremental metal buffer replacement failed");
    }
    Eu4Attribute replacement_attributes[1] = {attributes[0]};
    replacement_attributes[0].buffer_index = replacement;
    Eu4Operation replacement_draw = draw_operation;
    replacement_draw.value.draw.attributes = replacement_attributes;
    if (metal_incremental_execute(incremental, &replacement_draw, third, reason,
                                  sizeof(reason)) != EU4_OK) {
        fail("incremental metal replacement draw failed");
    }
    id<MTLTexture> third_target = nil;
    if (metal_prepare_readback(incremental, 0, third, &third_target, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental metal third readback failed");
    }
    [third commit];
    [third waitUntilCompleted];
    read_metal_pixels(third_target, final_pixels);
    if (metal_incremental_complete(incremental, third, reason,
                                   sizeof(reason)) != EU4_OK) {
        fail("incremental metal third completion failed");
    }
    if (memcmp(second_pixels, final_pixels, 64) != 0) {
        fail("the metal replacement buffer did not preserve the geometry");
    }
    /* The equivalent immutable workload in one submission. */
    id<MTLCommandBuffer> ordered_command = [queue commandBuffer];
    for (size_t index = 0; index < immutable.operation_count; index++) {
        if (metal_execute_operation(ordered, index, ordered_command, reason,
                                    sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "incremental metal ordered step %zu: %s\n", index,
                    reason);
            failures++;
            break;
        }
    }
    id<MTLTexture> ordered_target = nil;
    if (metal_prepare_readback(ordered, 0, ordered_command, &ordered_target,
                               reason, sizeof(reason)) != EU4_OK) {
        fail("incremental metal ordered readback failed");
    }
    [ordered_command commit];
    [ordered_command waitUntilCompleted];
    uint8_t ordered_pixels[64] = {0};
    read_metal_pixels(ordered_target, ordered_pixels);
    if (memcmp(final_pixels, ordered_pixels, 64) != 0) {
        fail("incremental metal final differs from the ordered replay");
    }
    uint8_t index_data[12] = {0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0};
    uint32_t index_buffer = 0;
    if (metal_incremental_create_buffer(incremental,
                                        {index_data, sizeof(index_data)}, true,
                                        &index_buffer, reason,
                                        sizeof(reason)) != EU4_OK) {
        fail("incremental metal index buffer creation failed");
    }
    Eu4Operation indexed_draw = replacement_draw;
    indexed_draw.value.draw.draw.indexed = true;
    indexed_draw.value.draw.draw.index_type = 0x1403u;
    indexed_draw.value.draw.draw.index_buffer = index_buffer;
    id<MTLCommandBuffer> fourth = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &indexed_draw, fourth, reason,
                                  sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental metal indexed draw failed: %s\n", reason);
        failures++;
    }
    id<MTLTexture> fourth_target = nil;
    if (metal_prepare_readback(incremental, 0, fourth, &fourth_target, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental metal indexed readback failed");
    }
    [fourth commit];
    [fourth waitUntilCompleted];
    uint8_t indexed_pixels[64] = {0};
    read_metal_pixels(fourth_target, indexed_pixels);
    if (metal_incremental_complete(incremental, fourth, reason,
                                   sizeof(reason)) != EU4_OK) {
        fail("incremental metal indexed completion failed");
    }
    if (memcmp(final_pixels, indexed_pixels, 64) != 0) {
        fail("the metal indexed draw changed the geometry");
    }
    /* Compact negative controls for the identified failure mechanisms. */
    uint32_t bad_index = 0;
    if (metal_incremental_create_buffer(incremental, {NULL, 8}, false,
                                        &bad_index, reason,
                                        sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a null buffer payload was admitted");
    }
    Eu4Operation probe_op = draw_operation;
    Eu4Attribute probe_attributes[1] = {attributes[0]};
    probe_attributes[0].location = 31;
    probe_op.value.draw.attributes = probe_attributes;
    id<MTLCommandBuffer> probe = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &probe_op, probe, reason,
                                  sizeof(reason)) == EU4_OK) {
        fail("an attribute location outside the native domain was admitted");
    }
    Eu4DrawOperation probe_draw = sample_op.value.draw;
    Eu4TextureBinding probe_binding = sample_binding;
    probe_binding.unit = 16;
    probe_draw.texture_bindings = &probe_binding;
    probe_op = sample_op;
    probe_op.value.draw = probe_draw;
    id<MTLCommandBuffer> probe_sampler = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &probe_op, probe_sampler,
                                  reason, sizeof(reason)) == EU4_OK) {
        fail("a sampler unit outside the native domain was admitted");
    }
    probe_draw = draw_operation.value.draw;
    probe_draw.draw.instance_count = 2;
    probe_op = draw_operation;
    probe_op.value.draw = probe_draw;
    id<MTLCommandBuffer> probe_instance = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &probe_op, probe_instance,
                                  reason, sizeof(reason)) == EU4_OK) {
        fail("instancing was admitted");
    }
    uint8_t two_bytes[2] = {0, 0};
    probe_op = buffer_update;
    probe_op.value.buffer_update.offset = 2;
    probe_op.value.buffer_update.data = {two_bytes, sizeof(two_bytes)};
    id<MTLCommandBuffer> probe_blit = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &probe_op, probe_blit, reason,
                                  sizeof(reason)) == EU4_OK) {
        fail("a misaligned buffer blit was admitted");
    }
    float bad_value = 1.0f;
    Eu4Uniform bad_uniform = {.name = "u_Unknown", .scalar = EU4_UNIFORM_FLOAT,
                              .rows = 1, .columns = 1, .elements = 1,
                              .data = {(const uint8_t *)&bad_value,
                                       sizeof(bad_value)}};
    probe_op = sample_op;
    probe_op.value.draw.uniforms = &bad_uniform;
    probe_op.value.draw.uniform_count = 1;
    id<MTLCommandBuffer> probe_uniform = [queue commandBuffer];
    if (metal_incremental_execute(incremental, &probe_op, probe_uniform,
                                  reason, sizeof(reason)) == EU4_OK) {
        fail("an incompatible uniform interface was admitted");
    }
    if (failures == 0) {
        NSData *data = [NSData dataWithBytes:final_pixels length:64];
        NSString *path =
            [output stringByAppendingPathComponent:@"incremental-metal.bgra"];
        if (![data writeToFile:path atomically:NO]) fail("observation write failed");
    }
    metal_release(incremental);
    metal_release(ordered);
    return failures == 0 ? 0 : 4;
}

/* Genuine incremental execution acceptance (GL): initialise from a seed that
 * declares only the program and target, then create resources, execute newly
 * supplied typed operations and observe. The same sequence is replayed as an
 * immutable ordered workload and the observations must agree. */
static int run_incremental_control(NSString *input, NSString *output) {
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
        fprintf(stderr, "incremental control fixture inputs are incomplete\n");
        return 4;
    }
    void *context = NULL, *pixel_format = NULL;
    char reason[512] = {0};
    if (eu4_gl_context_open(&context, &pixel_format, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "incremental control: %s\n", reason);
        return 4;
    }
    CGLSetCurrentContext((CGLContextObj)context);
    int failures = 0;
    auto fail = [&](const char *message) {
        fprintf(stderr, "incremental control: %s\n", message);
        failures++;
    };
    Eu4Buffer share_buffers[2] = {};
    Eu4Attribute share_attributes[3] = {};
    Eu4Workload base;
    Eu4Target target;
    Eu4Program program;
    Eu4Operation draw_operation;
    fill_shared_workload(&base, &target, &program, &draw_operation, seed,
                         vertices, share_buffers, share_attributes);
    Eu4Target targets[2] = {target, target};
    base.targets = targets;
    base.target_count = 2;
    program = (Eu4Program){.vertex = borrowed(vertex_source),
                           .fragment = borrowed(fragment_source)};
    eu4_workload_set_shader_identities(&program);
    Eu4Program sample_source = {
        .vertex = {(const uint8_t *)incremental_sample_vertex_glsl,
                   sizeof(incremental_sample_vertex_glsl) - 1},
        .fragment = {(const uint8_t *)incremental_sample_fragment_glsl,
                     sizeof(incremental_sample_fragment_glsl) - 1}};
    eu4_workload_set_shader_identities(&sample_source);
    Eu4Program seed_programs[2] = {program, sample_source};
    Eu4TextureLevel level = {
        .level = 0, .width = 2, .height = 2, .internal_format = 0x8058u,
        .layout = EU4_LAYOUT_RGBA8, .compressed = false, .row_stride = 8,
        .data = {(const uint8_t *)texture.bytes, 4u * 4u}};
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
    share_attributes[2] = (Eu4Attribute){
        .location = 2, .name = "in_CONST", .enabled = false, .components = 4,
        .buffer_index = EU4_NO_BUFFER, .constant = true,
        .constant_value = {1.0f, 1.0f, 1.0f, 1.0f}};
    Eu4DrawOperation* draw = &draw_operation.value.draw;
    draw->attribute_count = 3;
    draw->uniforms = uniforms;
    draw->uniform_count = 1;
    draw->texture_bindings = bindings;
    draw->texture_binding_count = 2;
    draw->samplers = samplers;
    draw->sampler_count = 2;
    draw->state.blend = true;
    draw->state.blend_src_rgb = 1;
    draw->state.blend_dst_rgb = 1;
    draw->state.blend_src_alpha = 1;
    draw->state.blend_dst_alpha = 1;

    /* The immutable equivalent declares the same initial state and operations. */
    uint8_t index_data[12] = {0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0};
    Eu4Buffer immutable_buffers[2] = {share_buffers[0],
                                      {.bytes = {index_data, sizeof(index_data)}}};
    immutable_buffers[0].bytes = {(const uint8_t *)vertices.bytes,
                                  (size_t)vertices.length};
    Eu4Texture immutable_textures[1] = {{.target = 0x0DE1u, .base_level = 0,
                                         .max_level = 0, .levels = &level,
                                         .level_count = 1}};
    uint8_t moved[120];
    memcpy(moved, vertices.bytes, sizeof(moved));
    for (size_t i = 0; i < 6; i++) {
        float x = 0.0f;
        memcpy(&x, moved + i * 20, sizeof(x));
        x += 0.5f;
        memcpy(moved + i * 20, &x, sizeof(x));
    }
    uint8_t green[16] = {0, 255, 0, 255, 0, 255, 0, 255,
                         0, 255, 0, 255, 0, 255, 0, 255};
    uint8_t blue[16] = {0, 0, 255, 255, 0, 0, 255, 255,
                        0, 0, 255, 255, 0, 0, 255, 255};
    Eu4Operation immutable_ops[13] = {};
    size_t immutable_count = 0;
    Eu4Operation* first_draw = &immutable_ops[immutable_count++];
    *first_draw = draw_operation;
    first_draw->value.draw.attributes = share_attributes;
    Eu4Operation* buffer_update = &immutable_ops[immutable_count++];
    buffer_update->kind = EU4_OP_BUFFER_UPDATE;
    buffer_update->value.buffer_update.buffer = 0;
    buffer_update->value.buffer_update.offset = 0;
    buffer_update->value.buffer_update.data = {moved, sizeof(moved)};
    Eu4Operation* texture_update = &immutable_ops[immutable_count++];
    texture_update->kind = EU4_OP_TEXTURE_UPDATE;
    texture_update->value.texture_update.texture = 0;
    texture_update->value.texture_update.level = 0;
    texture_update->value.texture_update.data = {green, sizeof(green)};
    Eu4Operation* second_draw = &immutable_ops[immutable_count++];
    *second_draw = *first_draw;
    immutable_ops[immutable_count++].kind = EU4_OP_FRAME;
    Eu4Operation* third_draw = &immutable_ops[immutable_count++];
    *third_draw = *first_draw;
    immutable_ops[immutable_count].kind = EU4_OP_TEXTURE_DESTROY;
    immutable_ops[immutable_count++].value.texture_destroy.texture = 0;
    Eu4Operation* texture_recreate = &immutable_ops[immutable_count++];
    texture_recreate->kind = EU4_OP_TEXTURE_RECREATE;
    texture_recreate->value.texture_recreate.texture = 0;
    texture_recreate->value.texture_recreate.data = {blue, sizeof(blue)};
    Eu4Operation* fourth_draw = &immutable_ops[immutable_count++];
    *fourth_draw = *first_draw;
    immutable_ops[immutable_count].kind = EU4_OP_BUFFER_DESTROY;
    immutable_ops[immutable_count++].value.buffer_destroy.buffer = 0;
    Eu4Operation* buffer_recreate = &immutable_ops[immutable_count++];
    buffer_recreate->kind = EU4_OP_BUFFER_RECREATE;
    buffer_recreate->value.buffer_recreate.buffer = 0;
    buffer_recreate->value.buffer_recreate.data =
        {(const uint8_t *)vertices.bytes, (size_t)vertices.length};
    Eu4Operation* fifth_draw = &immutable_ops[immutable_count++];
    *fifth_draw = *first_draw;
    Eu4Operation* indexed_draw_ordered = &immutable_ops[immutable_count++];
    *indexed_draw_ordered = *first_draw;
    indexed_draw_ordered->value.draw.target = 1;
    indexed_draw_ordered->value.draw.draw.indexed = true;
    indexed_draw_ordered->value.draw.draw.index_type = 0x1403u;
    indexed_draw_ordered->value.draw.draw.index_buffer = 1;
    Eu4Workload immutable = base;
    immutable.buffers = immutable_buffers;
    immutable.buffer_count = 2;
    immutable.textures = immutable_textures;
    immutable.texture_count = 1;
    immutable.operations = immutable_ops;
    immutable.operation_count = immutable_count;
    if (eu4_workload_validate(&immutable, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental immutable workload invalid: %s\n", reason);
        eu4_gl_context_close(context, pixel_format);
        return 4;
    }
    Eu4Workload seed_workload = base;
    seed_workload.operations = NULL;
    seed_workload.operation_count = 0;
    seed_workload.buffers = NULL;
    seed_workload.buffer_count = 0;
    seed_workload.textures = NULL;
    seed_workload.texture_count = 0;
    seed_workload.programs = seed_programs;
    seed_workload.program_count = 2;
    /* The seed declares only admitted programs and targets; the common ordered
       validation requires an operation, and the incremental caller supplies
       operations after preparation. */
    Eu4Workload operating_seed = seed_workload;
    Eu4Operation future_operation = {.kind = EU4_OP_FRAME};
    operating_seed.operations = &future_operation;
    operating_seed.operation_count = 1;
    if (eu4_workload_admit_seed(&operating_seed, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("a seed with a future operation was admitted");
    }
    if (eu4_workload_admit_seed(&seed_workload, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "incremental GL seed invalid: %s\n", reason);
        return 4;
    }
    Eu4GlResources *incremental = NULL;
    Eu4GlResources *ordered = NULL;
    if (gl_prepare_incremental(&seed_workload, &incremental, reason,
                               sizeof(reason)) !=
            EU4_OK ||
        gl_prepare(&immutable, &ordered, reason, sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental preparation failed: %s\n", reason);
        gl_release(incremental);
        gl_release(ordered);
        eu4_gl_context_close(context, pixel_format);
        return 4;
    }
    uint8_t incremental_pixels[64];
    uint8_t ordered_pixels[64];
    auto compare_target = [&](uint32_t target, const char* name) {
        if (gl_read_target(incremental, target, incremental_pixels, reason,
                           sizeof(reason)) != EU4_OK ||
            gl_read_target(ordered, target, ordered_pixels, reason,
                           sizeof(reason)) != EU4_OK) {
            fail("readback failed");
            return;
        }
        if (memcmp(incremental_pixels, ordered_pixels, 64) != 0) {
            fprintf(stderr, "incremental %s differs from the ordered replay\n",
                    name);
            failures++;
        }
    };
    auto compare = [&](const char* name) { compare_target(0, name); };
    auto step = [&](size_t index) {
        if (gl_execute_operation(ordered, index, reason, sizeof(reason)) !=
            EU4_OK) {
            fprintf(stderr, "ordered step %zu failed: %s\n", index, reason);
            failures++;
        }
    };
    uint32_t buffer = 0, created = 0;
    if (gl_incremental_create_buffer(
            incremental,
            {(const uint8_t *)vertices.bytes, (size_t)vertices.length}, false,
            &buffer, reason, sizeof(reason)) != EU4_OK) {
        fail("incremental buffer creation failed");
    }
    Eu4Texture created_texture = {.target = 0x0DE1u, .base_level = 0,
                                  .max_level = 0, .levels = &level,
                                  .level_count = 1};
    if (gl_incremental_create_texture(incremental, &created_texture, &created,
                                      reason, sizeof(reason)) != EU4_OK) {
        fail("incremental texture creation failed");
    }
    Eu4Operation first = draw_operation;
    first.value.draw.attributes = share_attributes;
    step(0);
    Eu4Status first_status =
        gl_incremental_execute(incremental, &first, reason, sizeof(reason));
    if (first_status != EU4_OK) {
        fprintf(stderr, "incremental first draw failed: %d: %s\n",
                (int)first_status, reason);
        failures++;
    }
    compare("initial");
    uint8_t first_pixels[64];
    memcpy(first_pixels, incremental_pixels, sizeof(first_pixels));
    Eu4Operation second = first;
    Eu4Status update_status =
        gl_incremental_execute(incremental, buffer_update, reason,
                               sizeof(reason));
    if (update_status == EU4_OK) {
        update_status = gl_incremental_execute(incremental, texture_update,
                                               reason, sizeof(reason));
    }
    if (update_status != EU4_OK) {
        fprintf(stderr, "incremental update failed: %d: %s\n",
                (int)update_status, reason);
        failures++;
    }
    step(1);
    step(2);
    step(3);
    if (gl_incremental_execute(incremental, &second, reason, sizeof(reason)) !=
        EU4_OK) {
        fail("incremental second draw failed");
    }
    compare("updated");
    if (memcmp(first_pixels, incremental_pixels, 64) == 0) {
        fail("the updates did not change the observation");
    }
    uint8_t second_pixels[64];
    memcpy(second_pixels, incremental_pixels, sizeof(second_pixels));
    Eu4Operation frame = {.kind = EU4_OP_FRAME};
    if (gl_incremental_execute(incremental, &frame, reason, sizeof(reason)) !=
        EU4_OK) {
        fail("incremental frame failed");
    }
    step(4);
    compare("post-frame-attachment");
    if (memcmp(second_pixels, incremental_pixels, 64) != 0) {
        fail("the frame boundary did not preserve the attachment");
    }
    Eu4Operation third = first;
    step(5);
    if (gl_incremental_execute(incremental, &third, reason, sizeof(reason)) !=
        EU4_OK) {
        fail("incremental post-frame draw failed");
    }
    compare("post-frame");
    Eu4Operation texture_destroy = {.kind = EU4_OP_TEXTURE_DESTROY};
    texture_destroy.value.texture_destroy.texture = created;
    if (gl_incremental_execute(incremental, &texture_destroy, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental texture destroy failed");
    }
    Eu4Operation retired = first;
    if (gl_incremental_execute(incremental, &retired, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("a retired texture reference was admitted");
    }
    uint32_t replacement = 0;
    Eu4TextureLevel blue_level = level;
    blue_level.data = {blue, sizeof(blue)};
    Eu4Texture blue_texture = created_texture;
    blue_texture.levels = &blue_level;
    if (gl_incremental_create_texture(incremental, &blue_texture, &replacement,
                                      reason, sizeof(reason)) != EU4_OK) {
        fail("incremental texture replacement failed");
    }
    Eu4TextureBinding replacement_bindings[2] = {bindings[0], bindings[1]};
    replacement_bindings[0].texture_index = replacement;
    replacement_bindings[1].texture_index = replacement;
    Eu4Operation fourth = first;
    fourth.value.draw.texture_bindings = replacement_bindings;
    step(6);
    step(7);
    step(8);
    if (gl_incremental_execute(incremental, &fourth, reason, sizeof(reason)) !=
        EU4_OK) {
        fail("incremental replacement draw failed");
    }
    compare("replaced-texture");
    Eu4Operation buffer_destroy = {.kind = EU4_OP_BUFFER_DESTROY};
    buffer_destroy.value.buffer_destroy.buffer = buffer;
    if (gl_incremental_execute(incremental, &buffer_destroy, reason,
                               sizeof(reason)) != EU4_OK) {
        fail("incremental buffer destroy failed");
    }
    if (gl_incremental_execute(incremental, &fourth, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("a retired buffer reference was admitted");
    }
    Eu4Operation resurrect = {.kind = EU4_OP_BUFFER_RECREATE};
    resurrect.value.buffer_recreate.buffer = buffer;
    resurrect.value.buffer_recreate.data =
        {(const uint8_t *)vertices.bytes, (size_t)vertices.length};
    if (gl_incremental_execute(incremental, &resurrect, reason,
                               sizeof(reason)) != EU4_UNSUPPORTED) {
        fail("a retired identity could be resurrected incrementally");
    }
    if (gl_execute_operation(incremental, 0, reason, sizeof(reason)) !=
        EU4_INVALID_INPUT) {
        fail("the ordered entry admitted an incremental execution");
    }
    uint32_t new_buffer = 0;
    if (gl_incremental_create_buffer(
            incremental,
            {(const uint8_t *)vertices.bytes, (size_t)vertices.length}, false,
            &new_buffer, reason, sizeof(reason)) != EU4_OK) {
        fail("incremental buffer replacement failed");
    }
    Eu4Attribute replacement_attributes[3] = {
        share_attributes[0], share_attributes[1], share_attributes[2]};
    replacement_attributes[0].buffer_index = new_buffer;
    replacement_attributes[1].buffer_index = new_buffer;
    Eu4Operation fifth = fourth;
    fifth.value.draw.attributes = replacement_attributes;
    step(9);
    step(10);
    step(11);
    if (gl_incremental_execute(incremental, &fifth, reason, sizeof(reason)) !=
        EU4_OK) {
        fail("incremental replacement-buffer draw failed");
    }
    compare("replaced-buffer");
    uint32_t index_buffer = 0;
    if (gl_incremental_create_buffer(incremental, {index_data, sizeof(index_data)},
                                     true, &index_buffer, reason,
                                     sizeof(reason)) != EU4_OK) {
        fail("incremental index buffer creation failed");
    }
    Eu4Operation indexed_draw = fifth;
    indexed_draw.value.draw.target = 1;
    indexed_draw.value.draw.draw.indexed = true;
    indexed_draw.value.draw.draw.index_type = 0x1403u;
    indexed_draw.value.draw.draw.index_buffer = index_buffer;
    if (gl_incremental_execute(incremental, &indexed_draw, reason,
                               sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental indexed draw failed: %s\n", reason);
        failures++;
    }
    step(12);
    compare_target(1, "indexed");
    /* The same sampled-texture experiment on GL: the created texture's
       effective contents sampled over the full quad, compared with the known
       pixels and the equivalent ordered workload. */
    Eu4TextureLevel sample_level = level;
    sample_level.data = {blue, sizeof(blue)};
    Eu4Texture sample_texture = {.target = 0x0DE1u, .base_level = 0,
                                 .max_level = 0, .levels = &sample_level,
                                 .level_count = 1};
    uint32_t sample_index = 0;
    if (gl_incremental_create_texture(incremental, &sample_texture,
                                      &sample_index, reason,
                                      sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental sampled texture creation failed: %s\n",
                reason);
        failures++;
    }
    Eu4TextureBinding sampled_binding = {.unit = 0,
                                         .texture_index = sample_index,
                                         .sampler = sampler};
    Eu4SamplerBinding sampled_sampler = {.name = "MapSampler", .unit = 0};
    Eu4Operation sampled_draw = first;
    sampled_draw.value.draw.program = 1;
    sampled_draw.value.draw.target = 1;
    sampled_draw.value.draw.attributes = replacement_attributes;
    sampled_draw.value.draw.uniforms = NULL;
    sampled_draw.value.draw.uniform_count = 0;
    sampled_draw.value.draw.texture_bindings = &sampled_binding;
    sampled_draw.value.draw.texture_binding_count = 1;
    sampled_draw.value.draw.samplers = &sampled_sampler;
    sampled_draw.value.draw.sampler_count = 1;
    if (gl_incremental_execute(incremental, &sampled_draw, reason,
                               sizeof(reason)) != EU4_OK) {
        fprintf(stderr, "incremental sampled draw failed: %s\n", reason);
        failures++;
    }
    uint8_t sampled_pixels[64] = {0};
    if (gl_read_target(incremental, 1, sampled_pixels, reason,
                       sizeof(reason)) != EU4_OK) {
        fail("incremental sampled readback failed");
    }
    const uint8_t sampled_known[64] = {
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255,
        255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255, 255, 0, 0, 255};
    if (memcmp(sampled_pixels, sampled_known, 64) != 0) {
        fail("the sampled GL texture's known pixels were not reproduced");
    }
    Eu4Operation ordered_sample_op = sampled_draw;
    ordered_sample_op.value.draw.target = 0;
    ordered_sample_op.value.draw.program = 0;
    ordered_sample_op.value.draw.attributes = share_attributes;
    sampled_binding.texture_index = 0;
    Eu4Buffer sample_buffer[1] = {
        {.bytes = {(const uint8_t *)vertices.bytes, (size_t)vertices.length}}};
    Eu4Workload sample_workload = {
        .buffers = sample_buffer, .buffer_count = 1,
        .targets = &targets[0], .target_count = 1,
        .programs = &sample_source, .program_count = 1,
        .textures = &sample_texture, .texture_count = 1,
        .operations = &ordered_sample_op, .operation_count = 1,
        .output_target = 0};
    if (eu4_workload_validate(&sample_workload, reason, sizeof(reason)) !=
        EU4_OK) {
        fprintf(stderr, "sampled GL ordered workload invalid: %s\n", reason);
        failures++;
    } else {
        Eu4GlResources *sample_resources = NULL;
        if (gl_prepare(&sample_workload, &sample_resources, reason,
                       sizeof(reason)) != EU4_OK ||
            gl_execute_operation(sample_resources, 0, reason,
                                 sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "sampled GL ordered execution failed: %s\n",
                    reason);
            failures++;
        } else {
            uint8_t ordered_pixels[64] = {0};
            if (gl_read_target(sample_resources, 0, ordered_pixels, reason,
                               sizeof(reason)) != EU4_OK) {
                fail("sampled GL ordered readback failed");
            } else if (memcmp(sampled_pixels, ordered_pixels, 64) != 0) {
                fail("the sampled GL draw differs from the ordered replay");
            }
        }
        gl_release(sample_resources);
    }
    /* GL negative controls: a malformed payload and an attribute location
       outside the native domain are refused before native execution. */
    uint32_t bad_index = 0;
    if (gl_incremental_create_buffer(incremental, {NULL, 8}, false, &bad_index,
                                     reason, sizeof(reason)) != EU4_INVALID_INPUT) {
        fail("a null GL buffer payload was admitted");
    }
    Eu4Operation probe_op = fifth;
    Eu4Attribute probe_attributes[1] = {replacement_attributes[0]};
    probe_attributes[0].location = 40;
    probe_op.value.draw.attributes = probe_attributes;
    if (gl_incremental_execute(incremental, &probe_op, reason,
                               sizeof(reason)) == EU4_OK) {
        fail("a GL attribute location outside the native domain was admitted");
    }
    float bad_value = 1.0f;
    Eu4Uniform bad_uniform = {.name = "u_Unknown", .scalar = EU4_UNIFORM_FLOAT,
                              .rows = 1, .columns = 1, .elements = 1,
                              .data = {(const uint8_t *)&bad_value,
                                       sizeof(bad_value)}};
    probe_op = sampled_draw;
    probe_op.value.draw.uniforms = &bad_uniform;
    probe_op.value.draw.uniform_count = 1;
    if (gl_incremental_execute(incremental, &probe_op, reason,
                               sizeof(reason)) == EU4_OK) {
        fail("a GL incompatible uniform interface was admitted");
    }
    if (failures == 0) {
        NSData *data = [NSData dataWithBytes:incremental_pixels length:64];
        NSString *path = [output stringByAppendingPathComponent:@"incremental.bgra"];
        if (![data writeToFile:path atomically:NO]) fail("observation write failed");
    }
    gl_release(incremental);
    gl_release(ordered);
    eu4_gl_context_close(context, pixel_format);
    return failures == 0 ? 0 : 4;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        bool capture = false, depth = false, rgb_texture = false;
        bool incremental = false;
        bool cube_observation = false, preexisting_error = false;
        for (int i = 1; i < argc; i++) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            if ([flag isEqualToString:@"--incremental"]) incremental = true;
            else if ([flag isEqualToString:@"--capture"]) capture = true;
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
        if (incremental) {
            int gl = run_incremental_control(input, output);
            int metal = run_incremental_metal(input, output);
            return gl != 0 ? gl : metal;
        }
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
