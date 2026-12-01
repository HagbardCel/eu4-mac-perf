/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator on shallow trial copies,
 * and renders through the ordinary validator and adapter. The test suite
 * compares the rendered bytes with the serialized execution of the fixture.
 * This is a test host, not a maintained execution mode. */
#import <Foundation/Foundation.h>

#include <stdio.h>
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

static void trial_from(Trial *trial, const Eu4Workload *base,
                       const Eu4Attribute attributes[2],
                       const Eu4Buffer buffers[2]) {
    trial->workload = *base;
    memcpy(trial->attributes, attributes, 2 * sizeof(Eu4Attribute));
    memcpy(trial->buffers, buffers, 2 * sizeof(Eu4Buffer));
    trial->workload.attributes = trial->attributes;
    trial->workload.buffers = trial->buffers;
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

static void indexed_trial(Trial *trial, const Eu4Workload *base,
                          const Eu4Attribute attributes[2],
                          const uint8_t *vertex, size_t vertex_size,
                          const uint8_t *indexes, size_t index_size) {
    Eu4Buffer buffers[2] = {{vertex, vertex_size}, {indexes, index_size}};
    trial_from(trial, base, attributes, buffers);
    trial->workload.buffer_count = 2;
    trial->attributes[0].components = 3;
    trial->attributes[0].offset = 0;
    trial->attributes[0].stride = 20;
    trial->attributes[1].enabled = false;
    trial->attributes[1].buffer_index = EU4_NO_BUFFER;
    trial->workload.draw.indexed = true;
    trial->workload.draw.index_type = 0x1403u;
    trial->workload.draw.index_buffer = 1;
    trial->workload.draw.index_offset = 0;
    trial->workload.draw.base_vertex = 0;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        for (int i = 1; i + 1 < argc; i += 2) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
        }
        if (input == nil || output == nil) {
            fprintf(stderr, "usage: %s --input <fixture-dir> --out <dir>\n", argv[0]);
            return 2;
        }
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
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
                .color_mask = {1, 1, 1, 1},
                .depth_func = 0x0203u,
                .stencil_func = 0x0207u,
                .stencil_fail = 0x1E00u,
                .stencil_zfail = 0x1E00u,
                .stencil_zpass = 0x1E00u,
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
        Eu4TextureLevel level = {
            .level = 0, .width = 5, .height = 5,
            .internal_format = 0x83F3u, .layout = EU4_LAYOUT_RGBA8,
            .compressed = true, .row_stride = 32, .data = {payload, 64}};
        Eu4TextureLevel levels[2] = {level, level};
        Eu4Texture texture = {.target = 0x0DE1u, .levels = &level, .level_count = 1};
        Eu4TextureBinding binding = {.unit = 0, .texture_index = 0};
        Eu4SamplerBinding sampler = {.name = "MapSampler", .unit = 0};
        Eu4SamplerBinding samplers[2] = {sampler, sampler};
        Eu4Uniform uniform = {.name = "MATRIX", .scalar = EU4_UNIFORM_FLOAT,
                              .rows = 2, .columns = 2, .elements = 1,
                              .data = {payload, 16}};
        Eu4Uniform uniforms[2] = {uniform, uniform};
        Eu4ConstantBinding constants[2] = {
            {.data = {constants_data, sizeof(constants_data)}, .binding = 1,
             .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
            {.data = {constants_data, sizeof(constants_data)}, .binding = 1,
             .consumed_bytes = 96, .stages = EU4_STAGE_FRAGMENT},
        };

        int failures = 0;
        Trial trial;
        auto reset = [&] { trial_from(&trial, &workload, attributes, buffers); };
        auto expect = [&](const char *label, Eu4Status status,
                          const char *fragment = nullptr) {
            expect_status(label, &trial.workload, status, fragment, &failures);
        };
        auto reject = [&](const char *label, const char *fragment, auto mutate) {
            reset();
            mutate(trial);
            expect(label, EU4_INVALID_INPUT, fragment);
        };
        auto extent_trial = [&](size_t vertex_size) {
            reset();
            trial.workload.buffers[0].bytes.data = vertex_storage;
            trial.workload.buffers[0].bytes.size = vertex_size;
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
        reset();
        trial.workload.target.initialization = EU4_ATTACHMENT_EXISTING;
        trial.workload.target.initial_color.data = nullptr;
        trial.workload.target.initial_color.size = 0;
        expect("existing attachment without a CPU seed", EU4_OK, "");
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
        expect("disjoint constant stages", EU4_OK, "");
        trial.workload.program.constants[1].stages = EU4_STAGE_VERTEX;
        expect("overlapping constant stages", EU4_INVALID_INPUT,
               "ambiguous stage scope");

        reset();
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        trial.workload.texture_bindings = &binding;
        trial.workload.texture_binding_count = 1;
        expect("BC3 non-block-multiple image", EU4_OK, "");
        level.data.size = 63;
        expect("truncated BC3 payload", EU4_INVALID_INPUT, "payload is too small");
        level.data.size = 64;
        reset();
        texture.levels = levels;
        texture.level_count = 2;
        trial.workload.textures = &texture;
        trial.workload.texture_count = 1;
        expect("duplicate mipmap level", EU4_INVALID_INPUT, "repeats mip level");
        texture.levels = &level;
        texture.level_count = 1;

        reset();
        trial.workload.uniforms = &uniform;
        trial.workload.uniform_count = 1;
        expect("float matrix uniform", EU4_OK, "");
        uniform.scalar = EU4_UNIFORM_INT;
        expect("integer matrix uniform", EU4_INVALID_INPUT, "representable matrix");
        uniform.scalar = EU4_UNIFORM_FLOAT;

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
        trial.workload.samplers = &sampler;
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
        expect("negative scissor origin", EU4_OK, "");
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
        indexed_trial(&trial, &workload, attributes, vertex_storage,
                      sizeof(vertex_storage), (const uint8_t *)indices16,
                      sizeof(indices16));
        trial.workload.buffers[0].bytes.size = 232;
        trial.workload.draw.base_vertex = 2;
        expect("indexed 232-byte boundary", EU4_OK, "");
        trial.workload.buffers[0].bytes.size = 231;
        expect("index above vertex capacity", EU4_INVALID_INPUT, "span runs past");
        trial.workload.buffers[0].bytes.size = 232;
        trial.workload.draw.base_vertex = -5;
        expect("negative effective vertex", EU4_INVALID_INPUT, "out-of-domain");
        trial.workload.draw.base_vertex = 0;
        trial.workload.buffers[1].bytes.size = 10;
        expect("truncated index range", EU4_INVALID_INPUT, "index range");
        trial.workload.buffers[1].bytes.data = offset_indices;
        trial.workload.buffers[1].bytes.size = sizeof(offset_indices);
        trial.workload.draw.index_offset = 2;
        expect("nonzero index byte offset", EU4_OK, "");

        /* Instance-rate and ordinary extents share one single-attribute trial. */
        extent_trial(32);
        trial.attributes[0].divisor = 2;
        trial.workload.draw.instance_count = 4;
        expect("instance-rate extent", EU4_OK, "");
        trial.workload.buffers[0].bytes.size = 31;
        expect("truncated instance-rate extent", EU4_INVALID_INPUT,
               "span runs past");

        extent_trial(112);
        expect("exact final-element extent", EU4_OK, "");
        trial.workload.buffers[0].bytes.size = 111;
        expect("one byte short", EU4_INVALID_INPUT, "span runs past");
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
