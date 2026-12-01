/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator's refusal paths on shallow
 * copies, and renders through the ordinary validator and adapter. The test
 * suite compares the rendered bytes with the serialized execution of the same
 * fixture. This is a test host, not a maintained execution mode.
 *
 * The optional --capture control exercises the injected interception library:
 * it issues one unselected, one selected and one subsequent submission against
 * a fixed target, retains the image after each submission, and asserts that the
 * observation restored every state value it touched. Nothing here is a
 * maintained rendering path. */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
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

static int write_bytes(const char *path, const void *bytes, size_t size) {
    NSData *body = [NSData dataWithBytes:bytes length:size];
    return [body writeToFile:[NSString stringWithUTF8String:path] atomically:NO];
}

/* The injected interception control. The draw sequence distinguishes zero, one
 * and two submissions of the selected draw through a deliberately non-idempotent
 * additive blend: draw 1 contributes one triangle, draw 2 the selected one, and
 * draw 3 repeats the selected arguments after the one-shot claim is spent. */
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

static void capture_state(CaptureState *state) {
    memset(state, 0, sizeof(*state));
    glGetIntegerv(GL_ACTIVE_TEXTURE, &state->active_texture);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &state->binding_active);
    GLint active = state->active_texture;
    glActiveTexture(GL_TEXTURE0);
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &state->binding_unit0);
    glActiveTexture((GLenum)active);
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &state->array_buffer);
    glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &state->pixel_pack_buffer);
    glGetIntegerv(GL_PACK_ALIGNMENT, &state->pack_alignment);
    glGetIntegerv(GL_PACK_ROW_LENGTH, &state->pack_row_length);
    glGetIntegerv(GL_PACK_SKIP_PIXELS, &state->pack_skip_pixels);
    glGetIntegerv(GL_PACK_SKIP_ROWS, &state->pack_skip_rows);
    glGetIntegerv(GL_PACK_SWAP_BYTES, &state->pack_swap_bytes);
    glGetIntegerv(GL_READ_BUFFER, &state->read_buffer);
    glGetIntegerv(GL_DRAW_BUFFER, &state->draw_buffer);
    glGetIntegerv(GL_CURRENT_PROGRAM, &state->program);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &state->draw_framebuffer);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &state->read_framebuffer);
}

static int capture_state_unchanged(const CaptureState *before,
                                   const char *when) {
    CaptureState after;
    capture_state(&after);
    if (memcmp(before, &after, sizeof(*before)) == 0) return 1;
    fprintf(stderr,
            "capture state changed at %s: active %d/%d binding %d/%d unit0 %d/%d "
            "array %d/%d pbo %d/%d align %d/%d row %d/%d skip %d/%d rows %d/%d "
            "swap %d/%d read %d/%d draw %d/%d program %d/%d fb %d/%d readfb %d/%d\n",
            when, (int)before->active_texture, (int)after.active_texture,
            (int)before->binding_active, (int)after.binding_active,
            (int)before->binding_unit0, (int)after.binding_unit0,
            (int)before->array_buffer, (int)after.array_buffer,
            (int)before->pixel_pack_buffer, (int)after.pixel_pack_buffer,
            (int)before->pack_alignment, (int)after.pack_alignment,
            (int)before->pack_row_length, (int)after.pack_row_length,
            (int)before->pack_skip_pixels, (int)after.pack_skip_pixels,
            (int)before->pack_skip_rows, (int)after.pack_skip_rows,
            (int)before->pack_swap_bytes, (int)after.pack_swap_bytes,
            (int)before->read_buffer, (int)after.read_buffer,
            (int)before->draw_buffer, (int)after.draw_buffer,
            (int)before->program, (int)after.program,
            (int)before->draw_framebuffer, (int)after.draw_framebuffer,
            (int)before->read_framebuffer, (int)after.read_framebuffer);
    return 0;
}

/* Readback that restores every pixel-store value it changes. */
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
    int ok = error == GL_NO_ERROR && write_bytes(path, pixels, bytes);
    free(pixels);
    return ok;
}

static GLuint compile_control_shader(GLenum type, const char *source) {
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

static int run_capture_control(NSString *output, int depth) {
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
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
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

    const uint8_t white[4] = {255, 255, 255, 255};
    glGenTextures(1, &sampler);
    glActiveTexture(GL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, sampler);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 1, 1, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                 white);
    glGenTextures(1, &scratch_texture);
    glActiveTexture(GL_TEXTURE3);
    glBindTexture(GL_TEXTURE_2D, scratch_texture);

    static const char *vertex_source =
        "#version 120\n"
        "attribute vec2 in_POSITION;\n"
        "varying vec2 v_uv;\n"
        "void main() { v_uv = in_POSITION * 0.5 + 0.5;"
        " gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    static const char *fragment_source =
        "#version 120\n"
        "uniform sampler2D MapSampler;\n"
        "varying vec2 v_uv;\n"
        "void main() { gl_FragColor = texture2D(MapSampler, v_uv) * 0.1; }\n";
    GLuint vertex_shader = compile_control_shader(GL_VERTEX_SHADER, vertex_source);
    GLuint fragment_shader = compile_control_shader(GL_FRAGMENT_SHADER, fragment_source);
    if (vertex_shader == 0 || fragment_shader == 0) {
        failures++;
    } else {
        program = glCreateProgram();
        glAttachShader(program, vertex_shader);
        glAttachShader(program, fragment_shader);
        glLinkProgram(program);
        GLint linked = 0;
        glGetProgramiv(program, GL_LINK_STATUS, &linked);
        if (!linked) failures++;
        glDeleteShader(vertex_shader);
        glDeleteShader(fragment_shader);
    }
    glUseProgram(program);
    glUniform1i(glGetUniformLocation(program, "MapSampler"), 0);

    /* The first three vertices form a full-screen triangle; the last three are
     * degenerate, so a six-vertex draw contributes exactly one triangle. */
    const float vertices[12] = {-1.0f, -1.0f, 3.0f, -1.0f, -1.0f, 3.0f,
                                -1.0f, -1.0f, -1.0f, -1.0f, -1.0f, -1.0f};
    glGenBuffers(1, &vertex_buffer);
    glBindBuffer(GL_ARRAY_BUFFER, vertex_buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof(vertices), vertices, GL_STATIC_DRAW);
    GLint position = glGetAttribLocation(program, "in_POSITION");
    glEnableVertexAttribArray((GLuint)position);
    glVertexAttribPointer((GLuint)position, 2, GL_FLOAT, GL_FALSE, 8,
                          (const void *)0);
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
    if (!read_target(path, 4, 4)) failures++;

    CaptureState before;
    capture_state(&before);
    snprintf(path, sizeof(path), "%s/selected.bgra", directory);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    if (!capture_state_unchanged(&before, "the selected submission")) failures++;
    if (!read_target(path, 4, 4)) failures++;

    snprintf(path, sizeof(path), "%s/final.bgra", directory);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    if (!capture_state_unchanged(&before, "the subsequent submission")) failures++;
    if (!read_target(path, 4, 4)) failures++;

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
        bool capture = false;
        bool depth = false;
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
            if (i + 1 >= argc) {
                fprintf(stderr, "missing value for %s\n", argv[i]);
                return 2;
            }
            NSString *value = [NSString stringWithUTF8String:argv[++i]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
        }
        if (output == nil || (input == nil && !capture)) {
            fprintf(stderr,
                    "usage: %s --input <fixture-dir> --out <dir>\n"
                    "       %s --capture [--depth] --out <dir>\n",
                    argv[0], argv[0]);
            return 2;
        }
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
        if (capture) return run_capture_control(output, depth ? 1 : 0);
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

        Eu4Attribute attributes[1];
        memset(attributes, 0, sizeof(attributes));
        attributes[0].location = 0;
        snprintf(attributes[0].name, sizeof(attributes[0].name), "in_POSITION");
        attributes[0].enabled = true;
        attributes[0].components = 2;
        attributes[0].gl_type = 0x1406u; /* GL_FLOAT */
        attributes[0].stride = 8;
        attributes[0].buffer = borrowed(vertices);

        Eu4Workload workload;
        memset(&workload, 0, sizeof(workload));
        workload.target.width = 4;
        workload.target.height = 4;
        workload.target.internal_format = 0x8058u; /* GL_RGBA8 */
        workload.target.samples = 1;
        workload.target.color_bits[0] = workload.target.color_bits[1] = 8;
        workload.target.color_bits[2] = workload.target.color_bits[3] = 8;
        workload.target.initial_layout = EU4_LAYOUT_BGRA8;
        workload.target.initial_origin = EU4_ORIGIN_LOWER_LEFT;
        workload.target.initial_color = borrowed(seed);
        workload.program.vertex = borrowed(vertex_shader);
        workload.program.fragment = borrowed(fragment_shader);
        workload.attributes = attributes;
        workload.attribute_count = 1;
        workload.state.color_mask[0] = workload.state.color_mask[1] = 1;
        workload.state.color_mask[2] = workload.state.color_mask[3] = 1;
        workload.state.depth_func = 0x0203u;
        workload.state.stencil_func = 0x0207u;
        workload.state.stencil_fail = 0x1E00u;
        workload.state.stencil_zfail = 0x1E00u;
        workload.state.stencil_zpass = 0x1E00u;
        workload.state.polygon_mode_front = 0x1B02u;
        workload.state.polygon_mode_back = 0x1B02u;
        workload.state.viewport[2] = workload.state.viewport[3] = 4;
        workload.state.multisample = true;
        workload.state.gl_captured = true;
        workload.draw.mode = 4;
        workload.draw.count = 6;
        workload.draw.instance_count = 1;

        char reason[512] = {0};
        if (eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "valid workload refused: %s\n", reason);
            return 4;
        }

        uint8_t uniform_storage[20] = {0};
        Eu4Uniform bad_uniform = {.name = "COLOR", .components = 5,
                                  .elements = 1,
                                  .data = {uniform_storage,
                                           sizeof(uniform_storage)}};
        Eu4Texture bad_texture = {};
        bad_texture.target = 0x0DE0u; /* GL_TEXTURE_1D */
        uint8_t payload[16] = {0};
        Eu4TextureLevel base_level = {.level = 0, .width = 2, .height = 2,
                                      .internal_format = 0x8058u,
                                      .layout = EU4_LAYOUT_RGBA8,
                                      .row_stride = 8,
                                      .data = {payload, sizeof(payload)}};
        Eu4Texture safe_texture = {.unit = 0, .target = 0x0DE1u,
                                   .levels = &base_level, .level_count = 1};
        Eu4TextureLevel duplicate_levels[2] = {base_level, base_level};
        Eu4Texture duplicate_texture = safe_texture;
        duplicate_texture.levels = duplicate_levels;
        duplicate_texture.level_count = 2;
        Eu4Uniform base_uniform = {.name = "COLOR", .components = 4, .elements = 1,
                                   .data = {payload, sizeof(payload)}};
        Eu4Uniform duplicate_uniforms[2] = {base_uniform, base_uniform};
        Eu4SamplerBinding base_sampler = {.name = "MapSampler", .unit = 0};
        Eu4SamplerBinding duplicate_samplers[2] = {base_sampler, base_sampler};
        Eu4Uniform conflicting_uniform = base_uniform;
        snprintf(conflicting_uniform.name, sizeof(conflicting_uniform.name),
                 "MapSampler");
        Eu4SamplerBinding conflicting_sampler = base_sampler;
        Eu4SamplerBinding empty_sampler = base_sampler;
        empty_sampler.name[0] = 0;

        int failures = 0;
#define CONTROL(label, expected, fragment, statement)                          \
    do {                                                                       \
        Eu4Attribute trial_attributes[1];                                      \
        memcpy(trial_attributes, attributes, sizeof(attributes));               \
        Eu4Workload trial = workload;                                          \
        trial.attributes = trial_attributes;                                    \
        statement;                                                             \
        char detail[512] = {0};                                                \
        Eu4Status status = eu4_workload_validate(&trial, detail, sizeof(detail)); \
        if (status != (expected) || strstr(detail, fragment) == NULL) {        \
            fprintf(stderr, "control '%s': expected %d and '%s', got %d (%s)\n", \
                    label, (int)expected, fragment, (int)status, detail);      \
            failures++;                                                        \
        }                                                                      \
    } while (0)

        CONTROL("target extent outside the signed GL domain", EU4_INVALID_INPUT,
                "dimension domain",
                trial.target.width = 1u << 31; trial.target.height = 1u << 31;
                trial.target.initial_color.size = 0);
        CONTROL("correct seed size with null data pointer", EU4_INVALID_INPUT,
                "initial colour",
                trial.target.initial_color.data = NULL);
        CONTROL("shader bytes with null data pointer", EU4_INVALID_INPUT,
                "shader source",
                trial.program.vertex.data = NULL);
        CONTROL("mismatching shader identity", EU4_INVALID_INPUT,
                "shader identity",
                memset(trial.program.vertex_identity, '0',
                       sizeof(trial.program.vertex_identity) - 1));
        CONTROL("attribute count with null array", EU4_INVALID_INPUT,
                "attribute descriptors",
                trial.attributes = NULL);
        CONTROL("attribute buffer extent with null data pointer", EU4_INVALID_INPUT,
                "backing storage",
                trial.attributes[0].buffer.data = NULL);
        CONTROL("unsupported attribute divisor", EU4_UNSUPPORTED,
                "instance-rate",
                trial.attributes[0].divisor = 1);
        CONTROL("invalid uniform component count", EU4_INVALID_INPUT,
                "invalid extent",
                trial.uniforms = &bad_uniform; trial.uniform_count = 1);
        CONTROL("unsupported texture target", EU4_UNSUPPORTED,
                "target 0xde0",
                trial.textures = &bad_texture; trial.texture_count = 1);
        CONTROL("nonzero base vertex", EU4_UNSUPPORTED,
                "rebased",
                trial.draw.base_vertex = 1);
        CONTROL("duplicate mipmap level", EU4_INVALID_INPUT,
                "duplicate mipmap",
                trial.textures = &duplicate_texture; trial.texture_count = 1);
        CONTROL("duplicate uniform name", EU4_INVALID_INPUT,
                "duplicate uniform name",
                trial.uniforms = duplicate_uniforms; trial.uniform_count = 2);
        CONTROL("duplicate sampler name", EU4_INVALID_INPUT,
                "duplicate sampler name",
                trial.textures = &safe_texture; trial.texture_count = 1;
                trial.samplers = duplicate_samplers; trial.sampler_count = 2);
        CONTROL("sampler conflicting with a uniform name", EU4_INVALID_INPUT,
                "conflicts with a uniform name",
                trial.uniforms = &conflicting_uniform; trial.uniform_count = 1;
                trial.samplers = &conflicting_sampler; trial.sampler_count = 1);
        CONTROL("empty sampler name", EU4_INVALID_INPUT,
                "empty or unterminated name",
                trial.samplers = &empty_sampler; trial.sampler_count = 1);
        CONTROL("unterminated attribute name", EU4_INVALID_INPUT,
                "name is not terminated",
                memset(trial_attributes[0].name, 'A',
                       sizeof(trial_attributes[0].name)));
#undef CONTROL
        if (failures != 0) return 4;

        /* A producer-owned workload has no loader owner: release must be a
           no-op, and the descriptor and borrowed storage stay usable. */
        eu4_workload_release(&workload);
        if (workload.attributes != attributes || workload.attribute_count != 1 ||
            eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "release damaged a producer-owned workload\n");
            return 4;
        }

        Eu4GlIdentity identity = {};
        Eu4Status status = eu4_replay_gl(&workload, output.UTF8String, &identity,
                                         reason, sizeof(reason));
        if (status != EU4_OK) {
            fprintf(stderr, "direct workload: status %d: %s\n", (int)status,
                    reason);
            return status == EU4_UNSUPPORTED ? 3 : 4;
        }
        return 0;
    }
}
