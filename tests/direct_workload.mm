/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator on shallow trial copies,
 * and renders through the ordinary validator and adapter. The test suite
 * compares the rendered bytes with the serialized execution of the fixture.
 * This is a test host, not a maintained execution mode. */
#import <Foundation/Foundation.h>

#include <math.h>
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

/* One indexed trial: two canonical buffers, float3 position at stride 20. */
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

        Eu4Buffer buffers[2];
        memset(buffers, 0, sizeof(buffers));
        buffers[0].bytes = borrowed(vertices);
        Eu4Attribute attributes[2] = {
            {.location = 0, .name = "in_POSITION", .enabled = true,
             .components = 2, .gl_type = 0x1406u, .stride = 20},
            {.location = 1, .name = "in_TINT", .enabled = true,
             .components = 3, .gl_type = 0x1406u, .stride = 20, .offset = 8},
        };
        Eu4Workload workload;
        memset(&workload, 0, sizeof(workload));
        workload.target.width = 4;
        workload.target.height = 4;
        workload.target.internal_format = 0x8058u;
        workload.target.samples = 1;
        workload.target.color_bits[0] = workload.target.color_bits[1] = 8;
        workload.target.color_bits[2] = workload.target.color_bits[3] = 8;
        workload.target.initialization = EU4_ATTACHMENT_SEED;
        workload.target.initial_layout = EU4_LAYOUT_BGRA8;
        workload.target.initial_origin = EU4_ORIGIN_LOWER_LEFT;
        workload.target.initial_color = borrowed(seed);
        workload.program.vertex = borrowed(vertex_shader);
        workload.program.fragment = borrowed(fragment_shader);
        eu4_workload_set_shader_identities(&workload.program);
        workload.buffers = buffers;
        workload.buffer_count = 1;
        workload.attributes = attributes;
        workload.attribute_count = 2;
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
        workload.draw.index_buffer = EU4_NO_BUFFER;
        workload.draw.instance_count = 1;
        char reason[512] = {0};
        if (eu4_workload_validate(&workload, reason, sizeof(reason)) != EU4_OK) {
            fprintf(stderr, "valid workload refused: %s\n", reason);
            return 4;
        }

        /* Shared fixtures, reused between the positive and negative controls. */
        uint8_t vertex_storage[256] = {0};
        uint16_t indices16[6] = {0, 3, 7, 3, 9, 7};
        uint8_t offset_indices[14] = {0xAA, 0xAA};
        memcpy(offset_indices + 2, indices16, sizeof(indices16));
        uint8_t constant_storage[112] = {0};
        uint8_t payload[64] = {0};
        Eu4TextureLevel base_level = {
            .level = 0, .width = 2, .height = 2,
            .internal_format = 0x8058u, .layout = EU4_LAYOUT_RGBA8,
            .row_stride = 8, .data = {payload, 16}};
        Eu4Texture safe_texture = {.target = 0x0DE1u, .levels = &base_level,
                                   .level_count = 1};
        Eu4TextureLevel levels[2] = {base_level, base_level};
        Eu4Texture duplicate_texture = {.target = 0x0DE1u, .levels = levels,
                                        .level_count = 2};
        Eu4TextureBinding binding = {.unit = 0, .texture_index = 0};
        Eu4Uniform base_uniform = {.name = "COLOR", .scalar = EU4_UNIFORM_FLOAT,
                                   .rows = 4, .columns = 1, .elements = 1,
                                   .data = {payload, 16}};
        Eu4Uniform duplicate_uniforms[2] = {base_uniform, base_uniform};
        Eu4Uniform collision_uniform = base_uniform;
        snprintf(collision_uniform.name, sizeof(collision_uniform.name),
                 "MapSampler");
        Eu4Uniform matrix_uniform = {.name = "MATRIX", .scalar = EU4_UNIFORM_FLOAT,
                                     .rows = 2, .columns = 2, .elements = 1,
                                     .data = {payload, 16}};
        Eu4SamplerBinding sampler = {.name = "MapSampler", .unit = 0};
        Eu4SamplerBinding duplicate_samplers[2] = {sampler, sampler};
        Eu4ConstantBinding constants[2] = {
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_FRAGMENT},
        };
        Eu4TextureLevel bc3_level = {
            .level = 0, .width = 5, .height = 5,
            .internal_format = 0x83F3u, .layout = EU4_LAYOUT_RGBA8,
            .compressed = true, .row_stride = 32, .data = {payload, 64}};
        Eu4Texture bc3_texture = {.target = 0x0DE1u, .levels = &bc3_level,
                                  .level_count = 1};
        int failures = 0;
        Trial trial;
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.target.width = 1u << 31;
        trial.workload.target.height = 1u << 31;
        trial.workload.target.initial_color.size = 0;
        expect_status("target outside the signed GL domain", &trial.workload, EU4_INVALID_INPUT, "dimension domain", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.target.initial_color.data = NULL;
        expect_status("seed with null data pointer", &trial.workload, EU4_INVALID_INPUT, "initial colour", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.target.initialization = EU4_ATTACHMENT_EXISTING;
        trial.workload.target.initial_color.data = NULL;
        trial.workload.target.initial_color.size = 0;
        expect_status("existing attachment without a CPU seed", &trial.workload, EU4_OK, "", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.program.vertex.data = NULL;
        expect_status("shader with null data pointer", &trial.workload, EU4_INVALID_INPUT, "shader source", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        memset(trial.workload.program.vertex_identity, '0',
               sizeof(trial.workload.program.vertex_identity) - 1);
        expect_status("mismatching shader identity", &trial.workload, EU4_INVALID_INPUT, "shader identity", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.attributes = NULL;
        expect_status("attribute count with null array", &trial.workload, EU4_INVALID_INPUT, "attribute descriptors", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.buffers[0].bytes.data = NULL;
        expect_status("buffer with null data pointer", &trial.workload, EU4_INVALID_INPUT, "backing storage", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.draw.base_vertex = 1;
        expect_status("non-indexed draw with a base vertex", &trial.workload, EU4_INVALID_INPUT, "base vertex", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.attributes[0].buffer_index = 1;
        expect_status("missing buffer reference", &trial.workload, EU4_INVALID_INPUT, "missing buffer", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.program.constants = constants;
        trial.workload.program.constant_count = 2;
        expect_status("disjoint constant stages", &trial.workload, EU4_OK, "", &failures);
        trial.workload.program.constants[1].stages = EU4_STAGE_VERTEX;
        expect_status("overlapping constant stages", &trial.workload, EU4_INVALID_INPUT, "ambiguous stage scope", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.textures = &bc3_texture;
        trial.workload.texture_count = 1;
        trial.workload.texture_bindings = &binding;
        trial.workload.texture_binding_count = 1;
        expect_status("BC3 non-block-multiple image", &trial.workload, EU4_OK, "", &failures);
        bc3_level.data.size = 63;
        expect_status("truncated BC3 payload", &trial.workload, EU4_INVALID_INPUT, "payload is too small", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.textures = &duplicate_texture;
        trial.workload.texture_count = 1;
        expect_status("duplicate mipmap level", &trial.workload, EU4_INVALID_INPUT, "repeats mip level", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.textures = &safe_texture;
        trial.workload.texture_count = 1;
        trial.workload.texture_bindings = &binding;
        trial.workload.texture_binding_count = 1;
        trial.workload.uniforms = duplicate_uniforms;
        trial.workload.uniform_count = 2;
        expect_status("duplicate uniform name", &trial.workload, EU4_INVALID_INPUT, "duplicate uniform name", &failures);
        trial.workload.uniforms = NULL;
        trial.workload.uniform_count = 0;
        trial.workload.samplers = duplicate_samplers;
        trial.workload.sampler_count = 2;
        expect_status("duplicate sampler name", &trial.workload, EU4_INVALID_INPUT, "duplicate sampler name", &failures);
        trial.workload.uniforms = &collision_uniform;
        trial.workload.uniform_count = 1;
        trial.workload.samplers = &sampler;
        trial.workload.sampler_count = 1;
        expect_status("uniform and sampler name collision", &trial.workload, EU4_INVALID_INPUT, "ambiguous shader binding name", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        memset(trial.attributes[0].name, 'A', sizeof(trial.attributes[0].name));
        expect_status("unterminated attribute name", &trial.workload, EU4_INVALID_INPUT, "name is not terminated", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.workload.state.scissor = true;
        trial.workload.state.scissor_box[0] = -1;
        trial.workload.state.scissor_box[2] = 4;
        trial.workload.state.scissor_box[3] = 4;
        expect_status("negative scissor origin", &trial.workload, EU4_OK, "", &failures);
        trial.workload.state.scissor_box[2] = -4;
        expect_status("negative scissor extent", &trial.workload, EU4_INVALID_INPUT, "negative extent", &failures);
        /* Indexed integration: the effective vertex range drives the accessed
           attribute extent. */
        indexed_trial(&trial, &workload, attributes, vertex_storage,
                      sizeof(vertex_storage), (const uint8_t *)indices16,
                      sizeof(indices16));
        trial.workload.buffers[0].bytes.size = 232;
        trial.workload.draw.base_vertex = 2;
        expect_status("indexed draw with a base vertex", &trial.workload, EU4_OK, "", &failures);
        trial.workload.draw.base_vertex = -5;
        expect_status("negative effective vertex", &trial.workload, EU4_INVALID_INPUT, "out-of-domain", &failures);
        trial.workload.draw.base_vertex = 0;
        trial.workload.buffers[1].bytes.size = 10;
        expect_status("truncated index range", &trial.workload, EU4_INVALID_INPUT, "index range", &failures);
        trial.workload.buffers[1].bytes.data = offset_indices;
        trial.workload.buffers[1].bytes.size = sizeof(offset_indices);
        trial.workload.draw.index_offset = 2;
        expect_status("nonzero index byte offset", &trial.workload, EU4_OK, "", &failures);
        trial.workload.draw.index_offset = 0;
        trial.workload.draw.base_vertex = 2;
        trial.workload.buffers[1].bytes.data = (const uint8_t *)indices16;
        trial.workload.buffers[1].bytes.size = sizeof(indices16);
        trial.workload.buffers[0].bytes.size = 232;
        expect_status("indexed 232-byte boundary", &trial.workload, EU4_OK, "", &failures);
        trial.workload.buffers[0].bytes.size = 231;
        expect_status("index above vertex capacity", &trial.workload, EU4_INVALID_INPUT, "span runs past", &failures);
        /* Index decoding must not truncate: each width reads its high value. */
        uint8_t indices8[2] = {0, 255};
        uint16_t indices256[2] = {0, 256};
        uint32_t indices65536[2] = {0, 65536};
        const struct {
            const uint8_t *data;
            uint32_t width;
            int64_t expected;
        } widths[3] = {
            {indices8, 1, 255},
            {(const uint8_t *)indices256, 2, 256},
            {(const uint8_t *)indices65536, 4, 65536},
        };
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
        trial_from(&trial, &workload, attributes, buffers);
        trial.attributes[0].components = 3;
        trial.attributes[0].offset = 0;
        trial.attributes[0].stride = 20;
        trial.attributes[0].divisor = 2;
        trial.attributes[1].enabled = false;
        trial.attributes[1].buffer_index = EU4_NO_BUFFER;
        trial.workload.draw.instance_count = 4;
        trial.workload.buffers[0].bytes.data = vertex_storage;
        trial.workload.buffers[0].bytes.size = 32;
        expect_status("instance-rate extent", &trial.workload, EU4_OK, "", &failures);
        trial.workload.buffers[0].bytes.size = 31;
        expect_status("truncated instance-rate extent", &trial.workload, EU4_INVALID_INPUT, "span runs past", &failures);
        trial_from(&trial, &workload, attributes, buffers);
        trial.attributes[0].components = 3;
        trial.attributes[0].offset = 0;
        trial.attributes[0].stride = 20;
        trial.attributes[1].enabled = false;
        trial.attributes[1].buffer_index = EU4_NO_BUFFER;
        trial.workload.buffers[0].bytes.data = vertex_storage;
        trial.workload.buffers[0].bytes.size = 112;
        expect_status("exact final-element extent", &trial.workload, EU4_OK, "", &failures);
        trial.workload.buffers[0].bytes.size = 111;
        expect_status("one byte short", &trial.workload, EU4_INVALID_INPUT, "span runs past", &failures);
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
            fprintf(stderr, "direct workload: status %d: %s\n", (int)status,
                    reason);
            return status == EU4_UNSUPPORTED ? 3 : 4;
        }
        return 0;
    }
}
