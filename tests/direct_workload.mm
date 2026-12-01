/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator on shallow trial copies,
 * and renders through the ordinary validator and adapter. The test suite
 * compares the rendered bytes with the serialized execution of the fixture.
 * This is a test host, not a maintained execution mode. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "draw_semantics.h"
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

typedef struct {
    Eu4Workload workload;
    Eu4Attribute attributes[2];
    Eu4Buffer buffers[2];
} Trial;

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



/* Injected-interception control. The fixture supplies the vertex buffer and a
 * sampled texture is added here; the shader pair carries one known float
 * uniform. Additive blending makes duplicate, missing and correct forwarding
 * distinguishable. This is a test host, not a maintained execution mode. */
typedef struct {
    GLint active_texture;
    GLint binding_active;
    GLint binding_unit0;
    GLint array_buffer;
    GLint pixel_pack_buffer;
    GLint pack_alignment;
    GLint pack_row_length;
    GLint pack_skip_pixels;
    GLint pack_skip_rows;
    GLint pack_swap_bytes;
    GLint read_buffer;
    GLint draw_buffer;
    GLint program;
    GLint draw_framebuffer;
    GLint read_framebuffer;
} CaptureState;

static const char *const kStateNames[] = {
    "active texture", "texture binding", "unit 0 binding", "array buffer",
    "pixel pack buffer", "pack alignment", "pack row length", "pack skip pixels",
    "pack skip rows", "pack swap bytes", "read buffer", "draw buffer", "program",
    "draw framebuffer", "read framebuffer",
};

static void snapshot_state(CaptureState *state) {
    memset(state, 0, sizeof(*state));
    GLint values[14] = {0};
    const GLenum names[14] = {
        GL_ACTIVE_TEXTURE, GL_TEXTURE_BINDING_2D, GL_ARRAY_BUFFER_BINDING,
        GL_PIXEL_PACK_BUFFER_BINDING, GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH,
        GL_PACK_SKIP_PIXELS, GL_PACK_SKIP_ROWS, GL_PACK_SWAP_BYTES,
        GL_READ_BUFFER, GL_DRAW_BUFFER, GL_CURRENT_PROGRAM,
        GL_DRAW_FRAMEBUFFER_BINDING, GL_READ_FRAMEBUFFER_BINDING,
    };
    for (int i = 0; i < 14; i++) glGetIntegerv(names[i], &values[i]);
    state->active_texture = values[0];
    state->binding_active = values[1];
    state->array_buffer = values[2];
    state->pixel_pack_buffer = values[3];
    state->pack_alignment = values[4];
    state->pack_row_length = values[5];
    state->pack_skip_pixels = values[6];
    state->pack_skip_rows = values[7];
    state->pack_swap_bytes = values[8];
    state->read_buffer = values[9];
    state->draw_buffer = values[10];
    state->program = values[11];
    state->draw_framebuffer = values[12];
    state->read_framebuffer = values[13];
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &state->binding_unit0);
    glActiveTexture((GLenum)values[0]);
}

static int same_state(const CaptureState *before, const CaptureState *after,
                      const char *when) {
    const GLint *left = (const GLint *)before;
    const GLint *right = (const GLint *)after;
    for (size_t i = 0; i < sizeof(CaptureState) / sizeof(GLint); i++) {
        if (left[i] == right[i]) continue;
        if (i < sizeof(kStateNames) / sizeof(kStateNames[0])) {
            fprintf(stderr, "capture state %s changed at %s: %d -> %d\n",
                    kStateNames[i], when, (int)left[i], (int)right[i]);
        }
        return 0;
    }
    return 1;
}

static int read_target(const char *path, int width, int height) {
    GLint read_buffer = 0, alignment = 0, row_length = 0, skip_pixels = 0;
    GLint skip_rows = 0, swap_bytes = 0, pack_buffer = 0;
    glGetIntegerv(GL_READ_BUFFER, &read_buffer);
    glGetIntegerv(GL_PACK_ALIGNMENT, &alignment);
    glGetIntegerv(GL_PACK_ROW_LENGTH, &row_length);
    glGetIntegerv(GL_PACK_SKIP_PIXELS, &skip_pixels);
    glGetIntegerv(GL_PACK_SKIP_ROWS, &skip_rows);
    glGetIntegerv(GL_PACK_SWAP_BYTES, &swap_bytes);
    glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &pack_buffer);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_PACK_SKIP_ROWS, 0);
    glPixelStorei(GL_PACK_SWAP_BYTES, 0);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    size_t bytes = (size_t)width * (size_t)height * 4u;
    uint8_t *pixels = (uint8_t *)malloc(bytes);
    if (pixels == NULL) return 0;
    glReadPixels(0, 0, width, height, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    GLenum error = glGetError();
    glPixelStorei(GL_PACK_ALIGNMENT, alignment);
    glPixelStorei(GL_PACK_ROW_LENGTH, row_length);
    glPixelStorei(GL_PACK_SKIP_PIXELS, skip_pixels);
    glPixelStorei(GL_PACK_SKIP_ROWS, skip_rows);
    glPixelStorei(GL_PACK_SWAP_BYTES, swap_bytes);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack_buffer);
    glReadBuffer((GLenum)read_buffer);
    NSData *data = [NSData dataWithBytes:pixels length:bytes];
    if (error != GL_NO_ERROR) {
        fprintf(stderr, "capture control readback GL error 0x%x\n", error);
    }
    int ok = error == GL_NO_ERROR &&
             [data writeToFile:[NSString stringWithUTF8String:path] atomically:NO];
    free(pixels);
    return ok;
}

static GLuint control_shader(GLenum type, const char *source) {
    GLuint shader = glCreateShader(type);
    glShaderSource(shader, 1, &source, NULL);
    glCompileShader(shader);
    GLint compiled = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &compiled);
    if (!compiled) {
        char log[1024] = {0};
        glGetShaderInfoLog(shader, sizeof(log), NULL, log);
        fprintf(stderr, "capture control shader failed: %s\n", log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

static int run_capture_control(NSString *input, NSString *output, int depth,
                               int rgb_texture) {
    NSData *vertices = read_blob(input, "blobs/vertex.bin");
    NSData *texture = read_blob(input, "blobs/capture-texture.rgba");
    NSData *vertex_source = read_blob(input, "blobs/capture.vert");
    NSData *fragment_source = read_blob(input, "blobs/capture.frag");
    if (vertices.length != 120 || texture.length != 16 ||
        vertex_source.length == 0 || fragment_source.length == 0) {
        fprintf(stderr, "capture control fixture inputs are incomplete\n");
        return 4;
    }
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
        fprintf(stderr, "capture control: no legacy OpenGL context\n");
        if (format != NULL) CGLDestroyPixelFormat(format);
        return 4;
    }
    CGLSetCurrentContext(context);
    const char *directory = output.UTF8String;
    int failures = 0;
    GLuint color_texture = 0, framebuffer = 0, depth_texture = 0, sampler = 0;
    GLuint scratch_texture = 0, vertex_buffer = 0, scratch_buffer = 0;
    GLuint pack_buffer = 0, program = 0;
    glGenTextures(1, &color_texture);
    glBindTexture(GL_TEXTURE_2D, color_texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);
    glGenFramebuffers(1, &framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           color_texture, 0);
    if (depth) {
        glGenTextures(1, &depth_texture);
        glBindTexture(GL_TEXTURE_2D, depth_texture);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, 4, 4, 0,
                     GL_DEPTH_COMPONENT, GL_FLOAT, NULL);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D,
                               depth_texture, 0);
    }
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
        fprintf(stderr, "capture control: framebuffer incomplete\n");
        failures++;
    }
    glViewport(0, 0, 4, 4);
    glDisable(GL_DITHER);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
    glClear(GL_COLOR_BUFFER_BIT);

    glGenTextures(1, &sampler);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, sampler);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, rgb_texture ? GL_RGB8 : GL_RGBA8, 2, 2, 0,
                 GL_RGBA, GL_UNSIGNED_BYTE, texture.bytes);
    glActiveTexture(GL_TEXTURE1);
    glBindTexture(GL_TEXTURE_2D, sampler);
    glGenTextures(1, &scratch_texture);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, scratch_texture);

    NSString *vertex_text = [[NSString alloc] initWithData:vertex_source
                                                  encoding:NSUTF8StringEncoding];
    NSString *fragment_text = [[NSString alloc] initWithData:fragment_source
                                                    encoding:NSUTF8StringEncoding];
    GLuint vertex_shader = control_shader(GL_VERTEX_SHADER, vertex_text.UTF8String);
    GLuint fragment_shader = control_shader(GL_FRAGMENT_SHADER,
                                            fragment_text.UTF8String);
    if (vertex_shader == 0 || fragment_shader == 0) {
        failures++;
    } else {
        program = glCreateProgram();
        glAttachShader(program, vertex_shader);
        glAttachShader(program, fragment_shader);
        glLinkProgram(program);
        GLint linked = 0;
        glGetProgramiv(program, GL_LINK_STATUS, &linked);
        if (!linked) {
            fprintf(stderr, "capture control: program link failed\n");
            failures++;
        }
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
    }
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program, "MapSampler"), 0);
    glUniform1i(glGetUniformLocation(program, "OtherSampler"), 1);
    glUniform1f(glGetUniformLocation(program, "u_Scale"), 0.1f);

    glGenBuffers(1, &vertex_buffer);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer);
    glBufferData(GL_ARRAY_BUFFER, vertices.length, vertices.bytes, GL_STATIC_DRAW);
    GLint position = glGetAttribLocation(program, "in_POSITION");
    GLint tint = glGetAttribLocation(program, "in_TINT");
    glEnableVertexAttribArray((GLuint)position);
    glVertexAttribPointer((GLuint)position, 2, GL_FLOAT, GL_FALSE, 20,
                          (const void *)0);
    glEnableVertexAttribArray((GLuint)tint);
    glVertexAttribPointer((GLuint)tint, 3, GL_FLOAT, GL_FALSE, 20,
                          (const void *)8);
    glGenBuffers(1, &scratch_buffer);
    glBindBuffer(GL_ARRAY_BUFFER, scratch_buffer);
    glBufferData(GL_ARRAY_BUFFER, 16, NULL, GL_STATIC_DRAW);
    glGenBuffers(1, &pack_buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, pack_buffer);
    glBufferData(GL_PIXEL_PACK_BUFFER, 64, NULL, GL_STATIC_DRAW);

    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE);
    glBlendEquation(GL_FUNC_ADD);
    glReadBuffer(GL_NONE);
    glPixelStorei(GL_PACK_ALIGNMENT, 8);
    glPixelStorei(GL_PACK_ROW_LENGTH, 2);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 1);
    glPixelStorei(GL_PACK_SKIP_ROWS, 1);
    glPixelStorei(GL_PACK_SWAP_BYTES, 1);

    char path[4096];
    snprintf(path, sizeof(path), "%s/unselected.bgra", directory);
    glDrawArrays(GL_TRIANGLES, 0, 6);
    if (!read_target(path, 4, 4)) {
        fprintf(stderr, "capture control: unselected readback failed\n");
        failures++;
    }

    CaptureState before;
    snapshot_state(&before);
    snprintf(path, sizeof(path), "%s/selected.bgra", directory);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    CaptureState after;
    snapshot_state(&after);
    if (!same_state(&before, &after, "the selected submission")) failures++;
    if (!read_target(path, 4, 4)) {
        fprintf(stderr, "capture control: selected readback failed\n");
        failures++;
    }

    snprintf(path, sizeof(path), "%s/final.bgra", directory);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    snapshot_state(&after);
    if (!same_state(&before, &after, "the subsequent submission")) failures++;
    if (!read_target(path, 4, 4)) {
        fprintf(stderr, "capture control: final readback failed\n");
        failures++;
    }

    glUseProgram(0);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, 0);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, 0);
    glDeleteBuffers(1, &pack_buffer);
    glDeleteBuffers(1, &scratch_buffer);
    glDeleteBuffers(1, &vertex_buffer);
    glDeleteProgram(program);
    glDeleteTextures(1, &scratch_texture);
    glDeleteTextures(1, &sampler);
    if (depth_texture != 0) glDeleteTextures(1, &depth_texture);
    glDeleteTextures(1, &color_texture);
    glDeleteFramebuffers(1, &framebuffer);
    CGLSetCurrentContext(NULL);
    CGLDestroyContext(context);
    CGLDestroyPixelFormat(format);
    return failures == 0 ? 0 : 4;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        bool capture = false, depth = false, rgb_texture = false;
        for (int i = 1; i < argc; i++) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            if ([flag isEqualToString:@"--capture"]) {
                capture = true;
                continue;
            }
            if ([flag isEqualToString:@"--depth"]) {
                depth = true;
                continue;
            }
            if ([flag isEqualToString:@"--rgb-texture"]) {
                rgb_texture = true;
                continue;
            }
            if (i + 1 >= argc) {
                fprintf(stderr, "missing value for %s\n", argv[i]);
                return 2;
            }
            NSString *value = [NSString stringWithUTF8String:argv[++i]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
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
        if (capture) {
            return run_capture_control(input, output, depth ? 1 : 0,
                                       rgb_texture ? 1 : 0);
        }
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

        Eu4Buffer buffers[2] = {{borrowed(vertices)}, {{NULL, 0}}};
        Eu4Attribute attributes[2] = {
            {.location = 0, .name = "in_POSITION", .enabled = true,
             .components = 2, .gl_type = 0x1406u, .stride = 20},
            {.location = 1, .name = "in_TINT", .enabled = true,
             .components = 3, .gl_type = 0x1406u, .stride = 20, .offset = 8},
        };
        Eu4Workload workload = {
            .target = {
                .width = 4, .height = 4, .internal_format = 0x8058u, .samples = 1,
                .color_bits = {8, 8, 8, 8},
                .initialization = EU4_ATTACHMENT_SEED,
                .initial_layout = EU4_LAYOUT_BGRA8,
                .initial_origin = EU4_ORIGIN_LOWER_LEFT,
                .initial_color = borrowed(seed),
            },
            .program = {.vertex = borrowed(vertex_shader),
                        .fragment = borrowed(fragment_shader)},
            .buffers = buffers,
            .buffer_count = 1,
            .attributes = attributes,
            .attribute_count = 2,
            .state = {
                .blend_src_rgb = 1, .blend_dst_rgb = 0,
                .blend_src_alpha = 1, .blend_dst_alpha = 0,
                .blend_eq_rgb = 0x8006u, .blend_eq_alpha = 0x8006u,
                .color_mask = {1, 1, 1, 1},
                .depth_func = 0x0203u,
                .depth_range = {0.0f, 1.0f},
                .stencil_func = 0x0207u,
                .stencil_fail = 0x1E00u,
                .stencil_zfail = 0x1E00u,
                .stencil_zpass = 0x1E00u,
                .stencil_value_mask = 0xFFFFFFFFu,
                .stencil_write_mask = 0xFFFFFFFFu,
                .cull_mode = 0x0405u, .front_face = 0x0901u,
                .alpha_func = 0x0206u, .alpha_ref = 1.0f,
                .scissor_box = {0, 0, 4, 4},
                .polygon_mode_front = 0x1B02u,
                .polygon_mode_back = 0x1B02u,
                .viewport = {0, 0, 4, 4},
                .multisample = true,
                .gl_captured = true,
            },
            .draw = {.mode = 4, .count = 6, .index_buffer = EU4_NO_BUFFER,
                     .instance_count = 1},
        };
        eu4_workload_set_shader_identities(&workload.program);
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
        Trial trial;
        auto reset = [&] {
            trial.workload = workload;
            trial.attributes[0] = attributes[0];
            trial.attributes[1] = attributes[1];
            trial.buffers[0] = buffers[0];
            trial.buffers[1] = buffers[1];
            trial.workload.attributes = trial.attributes;
            trial.workload.buffers = trial.buffers;
        };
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
        trial.workload.target.width = 1u << 31;
        trial.workload.target.height = 1u << 31;
        trial.workload.target.initial_color.size = 0;
        expect("target outside the signed GL domain", EU4_INVALID_INPUT,
               "dimension domain");
        reject("seed with null data pointer", "initial colour",
               [](Trial &t) { t.workload.target.initial_color.data = nullptr; });
        reject("shader with null data pointer", "shader source",
               [](Trial &t) { t.workload.program.vertex.data = nullptr; });
        reject("mismatching shader identity", "shader identity",
               [](Trial &t) {
                   memset(t.workload.program.vertex_identity, '0',
                          sizeof(t.workload.program.vertex_identity) - 1);
               });
        reject("attribute count with null array", "attribute descriptors",
               [](Trial &t) { t.workload.attributes = nullptr; });
        reject("buffer with null data pointer", "backing storage",
               [](Trial &t) { t.buffers[0].bytes.data = nullptr; });
        reject("non-indexed draw with a base vertex", "base vertex",
               [](Trial &t) { t.workload.draw.base_vertex = 1; });
        reject("missing buffer reference", "missing buffer",
               [](Trial &t) { t.attributes[0].buffer_index = 1; });

        reset();
        trial.workload.program.constants = constants;
        trial.workload.program.constant_count = 2;
        expect("disjoint constant stages", EU4_OK);
        trial.workload.program.constants[1].stages = EU4_STAGE_VERTEX;
        expect("overlapping constant stages", EU4_INVALID_INPUT,
               "ambiguous stage scope");

        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.workload.texture_bindings = &binding;
        trial.workload.texture_binding_count = 1;
        expect("BC3 non-block-multiple image", EU4_OK);
        levels[0].data.size = 63;
        expect("truncated BC3 payload", EU4_INVALID_INPUT, "payload is too small");
        levels[0].data.size = 64;
        reset();
        texture.level_count = 2;
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        expect("duplicate mipmap level", EU4_INVALID_INPUT, "repeats mip level");
        texture.level_count = 1;

        reset();
        trial.workload.uniforms = uniforms;
        trial.workload.uniform_count = 1;
        expect("float matrix uniform", EU4_OK);
        uniforms[0].scalar = EU4_UNIFORM_INT;
        expect("integer matrix uniform", EU4_INVALID_INPUT, "representable matrix");
        uniforms[0].scalar = EU4_UNIFORM_FLOAT;

        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.workload.texture_bindings = &binding;
        trial.workload.texture_binding_count = 1;
        trial.workload.uniforms = uniforms;
        trial.workload.uniform_count = 2;
        expect("duplicate uniform name", EU4_INVALID_INPUT, "duplicate uniform name");
        trial.workload.uniforms = nullptr;
        trial.workload.uniform_count = 0;
        trial.workload.samplers = samplers;
        trial.workload.sampler_count = 2;
        expect("duplicate sampler name", EU4_INVALID_INPUT, "duplicate sampler name");
        trial.workload.uniforms = uniforms;
        trial.workload.uniform_count = 1;
        trial.workload.uniforms[0].name[0] = 0;
        snprintf(trial.workload.uniforms[0].name,
                 sizeof(trial.workload.uniforms[0].name), "MapSampler");
        trial.workload.samplers = samplers;
        trial.workload.sampler_count = 1;
        expect("uniform and sampler name collision", EU4_INVALID_INPUT,
               "ambiguous shader binding name");

        reject("unterminated attribute name", "name is not terminated",
               [](Trial &t) {
                   memset(t.attributes[0].name, 'A', sizeof(t.attributes[0].name));
               });
        reset();
        trial.workload.state.scissor = true;
        trial.workload.state.scissor_box[0] = -1;
        trial.workload.state.scissor_box[2] = 4;
        trial.workload.state.scissor_box[3] = 4;
        expect("negative scissor origin", EU4_OK);
        trial.workload.state.scissor_box[2] = -4;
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
        trial.workload.draw.indexed = true;
        trial.workload.draw.index_type = 0x1403u;
        trial.workload.draw.index_buffer = 1;
        trial.workload.draw.index_offset = 0;
        trial.workload.draw.base_vertex = 2;
        extent_pair("indexed extent", 232);
        trial.workload.draw.base_vertex = -5;
        expect("negative effective vertex", EU4_INVALID_INPUT, "out-of-domain");
        trial.workload.draw.base_vertex = 0;
        trial.workload.buffers[1].bytes.size = 10;
        expect("truncated index range", EU4_INVALID_INPUT, "index range");
        trial.workload.buffers[1].bytes.data = offset_indices;
        trial.workload.buffers[1].bytes.size = sizeof(offset_indices);
        trial.workload.draw.index_offset = 2;
        expect("nonzero index byte offset", EU4_OK);

        /* Instance-rate and ordinary extents share one single-attribute trial. */
        extent_trial();
        trial.attributes[0].divisor = 2;
        trial.workload.draw.instance_count = 4;
        extent_pair("instance-rate extent", 32);

        extent_trial();
        extent_pair("attribute extent", 112);
        if (failures != 0) return 4;

        /* A producer-owned workload has no loader owner: release is a no-op. */
        eu4_workload_release(&workload);
        if (workload.attributes != attributes || workload.attribute_count != 2 ||
            workload.buffers != buffers || workload.buffer_count != 1 ||
            eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "release damaged a producer-owned workload\n");
            return 4;
        }

        Eu4GlIdentity identity = {};
        Eu4Status status = eu4_replay_gl(&workload, output.UTF8String, &identity,
                                         reason, sizeof(reason));
        if (status != EU4_OK) {
            fprintf(stderr, "direct workload: status %d: %s\n", (int)status, reason);
            return status == EU4_UNSUPPORTED ? 3 : 4;
        }
        return 0;
    }
}
