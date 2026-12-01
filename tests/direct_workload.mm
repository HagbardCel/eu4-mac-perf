/* Direct native workload control: builds the typed workload in memory (no
 * loader, no JSON), exercises the native validator's refusal paths on shallow
 * copies, and renders through the ordinary validator and adapter. The test
 * suite compares the rendered bytes with the serialized execution of the same
 * fixture. This is a test host, not a maintained execution mode. */
#import <Foundation/Foundation.h>

#include <stdio.h>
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

        /* Both attributes read the same interleaved buffer at different
           offsets; the second one materially selects the rendered colour. */
        Eu4Buffer buffers[1];
        memset(buffers, 0, sizeof(buffers));
        buffers[0].bytes = borrowed(vertices);

        Eu4Attribute attributes[2];
        memset(attributes, 0, sizeof(attributes));
        attributes[0].location = 0;
        snprintf(attributes[0].name, sizeof(attributes[0].name), "in_POSITION");
        attributes[0].enabled = true;
        attributes[0].components = 2;
        attributes[0].gl_type = 0x1406u; /* GL_FLOAT */
        attributes[0].stride = 20;
        attributes[0].buffer_index = 0;

        attributes[1].location = 1;
        snprintf(attributes[1].name, sizeof(attributes[1].name), "in_TINT");
        attributes[1].enabled = true;
        attributes[1].components = 3;
        attributes[1].gl_type = 0x1406u; /* GL_FLOAT */
        attributes[1].stride = 20;
        attributes[1].offset = 8;
        attributes[1].buffer_index = 0;

        Eu4Workload workload;
        memset(&workload, 0, sizeof(workload));
        workload.target.width = 4;
        workload.target.height = 4;
        workload.target.internal_format = 0x8058u; /* GL_RGBA8 */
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

        /* Small stack fixtures for the structural controls. */
        uint8_t vertex_storage[256] = {0};
        uint16_t indices16[6] = {0, 3, 7, 3, 9, 7};
        uint8_t indices8[6] = {0, 1, 2, 3, 4, 5};
        uint32_t indices32[6] = {0, 1, 2, 3, 4, 5};
        uint8_t offset_indices[14] = {0xAA, 0xAA};
        memcpy(offset_indices + 2, indices16, sizeof(indices16));
        uint8_t constant_storage[112] = {0};
        uint8_t bc3_payload[64] = {0};

        Eu4TextureLevel bc3_level = {
            .level = 0, .width = 5, .height = 5,
            .internal_format = 0x83F3u, /* GL_COMPRESSED_RGBA_S3TC_DXT5_EXT */
            .layout = EU4_LAYOUT_RGBA8, .compressed = true, .row_stride = 32,
            .data = {bc3_payload, sizeof(bc3_payload)}};
        Eu4Texture bc3_texture = {
            .target = 0x0DE1u, .levels = &bc3_level, .level_count = 1};
        Eu4TextureBinding bc3_binding = {.unit = 0, .texture_index = 0};
        Eu4TextureLevel truncated_level = {
            .level = 0, .width = 5, .height = 5,
            .internal_format = 0x83F3u, .layout = EU4_LAYOUT_RGBA8,
            .compressed = true, .row_stride = 32,
            .data = {bc3_payload, sizeof(bc3_payload) - 1}};
        Eu4Texture truncated_texture = {
            .target = 0x0DE1u, .levels = &truncated_level, .level_count = 1};
        Eu4ConstantBinding split_constants[2] = {
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_FRAGMENT},
        };
        Eu4ConstantBinding overlapping_constants[2] = {
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
            {.data = {constant_storage, sizeof(constant_storage)},
             .binding = 1, .consumed_bytes = 96, .stages = EU4_STAGE_VERTEX},
        };
        uint8_t uniform_storage[20] = {0};
        Eu4Uniform bad_uniform = {.name = "COLOR", .scalar = EU4_UNIFORM_FLOAT,
                                  .rows = 5, .columns = 1, .elements = 1,
                                  .data = {uniform_storage,
                                           sizeof(uniform_storage)}};
        Eu4Texture bad_texture = {};
        bad_texture.target = 0x0DE0u; /* GL_TEXTURE_1D */

        uint8_t payload[16] = {0};
        Eu4TextureLevel base_level = {
            .level = 0, .width = 2, .height = 2,
            .internal_format = 0x8058u, .layout = EU4_LAYOUT_RGBA8,
            .row_stride = 8, .data = {payload, sizeof(payload)}};
        Eu4Texture safe_texture = {.target = 0x0DE1u, .levels = &base_level,
                                   .level_count = 1};
        Eu4TextureLevel duplicate_levels[2] = {base_level, base_level};
        Eu4Texture duplicate_texture = safe_texture;
        duplicate_texture.levels = duplicate_levels;
        duplicate_texture.level_count = 2;
        Eu4TextureBinding sampler_binding = {.unit = 0, .texture_index = 0};
        Eu4Uniform base_uniform = {.name = "COLOR", .scalar = EU4_UNIFORM_FLOAT,
                                   .rows = 4, .columns = 1, .elements = 1,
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
        Eu4Attribute trial_attributes[2];                                      \
        Eu4Buffer trial_buffers[1];                                            \
        memcpy(trial_attributes, attributes, sizeof(attributes));               \
        memcpy(trial_buffers, buffers, sizeof(buffers));                        \
        Eu4Workload trial = workload;                                          \
        trial.attributes = trial_attributes;                                    \
        trial.buffers = trial_buffers;                                          \
        statement;                                                             \
        char detail[512] = {0};                                                \
        Eu4Status status = eu4_workload_validate(&trial, detail, sizeof(detail)); \
        if (status != (expected) || strstr(detail, fragment) == NULL) {        \
            fprintf(stderr, "control '%s': expected %d and '%s', got %d (%s)\n", \
                    label, (int)expected, fragment, (int)status, detail);      \
            failures++;                                                        \
        }                                                                      \
    } while (0)

        CONTROL("valid non-indexed draw", EU4_OK, "", (void)0);
        CONTROL("target extent outside the signed GL domain", EU4_INVALID_INPUT,
                "dimension domain",
                trial.target.width = 1u << 31; trial.target.height = 1u << 31;
                trial.target.initial_color.size = 0);
        CONTROL("correct seed size with null data pointer", EU4_INVALID_INPUT,
                "initial colour",
                trial.target.initial_color.data = NULL);
        CONTROL("missing seed in seed mode", EU4_INVALID_INPUT, "initial colour",
                trial.target.initial_color.size = 0);
        CONTROL("existing attachment without a CPU seed", EU4_OK, "",
                trial.target.initialization = EU4_ATTACHMENT_EXISTING;
                trial.target.initial_color.data = NULL;
                trial.target.initial_color.size = 0);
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
                trial_buffers[0].bytes.data = NULL);
        CONTROL("invalid uniform component count", EU4_INVALID_INPUT,
                "invalid extent",
                trial.uniforms = &bad_uniform; trial.uniform_count = 1);
        CONTROL("unsupported texture target", EU4_UNSUPPORTED,
                "target 0xde0",
                trial.textures = &bad_texture; trial.texture_count = 1);
        CONTROL("non-indexed draw with a base vertex", EU4_INVALID_INPUT,
                "base vertex",
                trial.draw.base_vertex = 1);
        CONTROL("binding referencing a missing buffer", EU4_INVALID_INPUT,
                "missing buffer",
                trial_attributes[0].buffer_index = 1);
        CONTROL("multiple constant bindings with disjoint stages", EU4_OK, "",
                trial.program.constants = split_constants;
                trial.program.constant_count = 2);
        CONTROL("overlapping constant stage and binding", EU4_INVALID_INPUT,
                "ambiguous stage scope",
                trial.program.constants = overlapping_constants;
                trial.program.constant_count = 2);
        CONTROL("correctly sized BC3 non-block-multiple image", EU4_OK, "",
                trial.textures = &bc3_texture; trial.texture_count = 1;
                trial.texture_bindings = &bc3_binding;
                trial.texture_binding_count = 1);
        CONTROL("truncated BC3 payload", EU4_INVALID_INPUT, "payload is too small",
                trial.textures = &truncated_texture; trial.texture_count = 1;
                trial.texture_bindings = &bc3_binding;
                trial.texture_binding_count = 1);

        /* Indexed draws are representable and structurally validated; only a
           backend that has not implemented them may refuse one. */
#define INDEXED_CONTROL(label, expected, fragment, vertex_bytes, index_pointer, \
                        index_size, index_type_value, offset_value, base_value) \
    do {                                                                       \
        Eu4Attribute trial_attributes[2];                                      \
        Eu4Buffer trial_buffers[2];                                            \
        memcpy(trial_attributes, attributes, sizeof(attributes));               \
        trial_buffers[0].bytes.data = vertex_storage;                          \
        trial_buffers[0].bytes.size = (vertex_bytes);                          \
        trial_buffers[1].bytes.data = (const uint8_t *)(index_pointer);        \
        trial_buffers[1].bytes.size = (index_size);                            \
        Eu4Workload trial = workload;                                          \
        trial.attributes = trial_attributes;                                    \
        trial.buffers = trial_buffers;                                          \
        trial.buffer_count = 2;                                                \
        trial_attributes[0].components = 3;                                     \
        trial_attributes[0].stride = 20;                                        \
        trial_attributes[1].enabled = false;                                    \
        trial_attributes[1].buffer_index = EU4_NO_BUFFER;                       \
        trial.draw.indexed = true;                                             \
        trial.draw.index_type = (index_type_value);                            \
        trial.draw.index_buffer = 1;                                           \
        trial.draw.index_offset = (offset_value);                              \
        trial.draw.base_vertex = (base_value);                                 \
        char detail[512] = {0};                                                \
        Eu4Status status = eu4_workload_validate(&trial, detail, sizeof(detail)); \
        if (status != (expected) || strstr(detail, fragment) == NULL) {        \
            fprintf(stderr, "control '%s': expected %d and '%s', got %d (%s)\n", \
                    label, (int)expected, fragment, (int)status, detail);      \
            failures++;                                                        \
        }                                                                      \
    } while (0)

        INDEXED_CONTROL("valid indexed draw with a nonzero base vertex", EU4_OK,
                        "", sizeof(vertex_storage), indices16, sizeof(indices16),
                        0x1403u, 0, 2);
        INDEXED_CONTROL("negative effective vertex index", EU4_INVALID_INPUT,
                        "negative or out-of-domain", sizeof(vertex_storage),
                        indices16, sizeof(indices16), 0x1403u, 0, -5);
        INDEXED_CONTROL("truncated index range", EU4_INVALID_INPUT, "index range",
                        sizeof(vertex_storage), indices16, sizeof(indices16) - 2,
                        0x1403u, 0, 0);
        INDEXED_CONTROL("nonzero index byte offset", EU4_OK, "",
                        sizeof(vertex_storage), offset_indices,
                        sizeof(offset_indices), 0x1403u, 2, 0);
        INDEXED_CONTROL("index above the vertex-buffer capacity", EU4_INVALID_INPUT,
                        "span runs past", 231, indices16, sizeof(indices16),
                        0x1403u, 0, 2);

        for (uint32_t width = 1; width <= 4; width *= 2) {
            const uint8_t *indexes = width == 1 ? indices8
                                    : width == 2 ? (const uint8_t *)indices16
                                                 : (const uint8_t *)indices32;
            size_t bytes = 6u * width;
            Eu4Attribute trial_attributes[2];
            Eu4Buffer trial_buffers[2];
            memcpy(trial_attributes, attributes, sizeof(attributes));
            trial_buffers[0].bytes.data = vertex_storage;
            trial_buffers[0].bytes.size = sizeof(vertex_storage);
            trial_buffers[1].bytes.data = indexes;
            trial_buffers[1].bytes.size = bytes;
            Eu4Workload trial = workload;
            trial.attributes = trial_attributes;
            trial.buffers = trial_buffers;
            trial.buffer_count = 2;
            trial_attributes[0].components = 3;
            trial_attributes[0].stride = 20;
            trial_attributes[1].enabled = false;
            trial_attributes[1].buffer_index = EU4_NO_BUFFER;
            trial.draw.indexed = true;
            trial.draw.index_type = width == 1 ? 0x1401u : width == 2 ? 0x1403u : 0x1405u;
            trial.draw.index_buffer = 1;
            trial.draw.index_offset = 0;
            trial.draw.base_vertex = 0;
            char detail[512] = {0};
            if (eu4_workload_validate(&trial, detail, sizeof(detail)) != EU4_OK) {
                fprintf(stderr, "index width %u refused: %s\n", width, detail);
                failures++;
            }
        }

        CONTROL("valid instance-rate attribute with divisor > 1", EU4_OK, "",
                trial_buffers[0].bytes.data = vertex_storage;
                trial_buffers[0].bytes.size = 32;
                trial_attributes[0].components = 3;
                trial_attributes[0].stride = 20;
                trial_attributes[0].divisor = 2;
                trial_attributes[1].enabled = false;
                trial_attributes[1].buffer_index = EU4_NO_BUFFER;
                trial.draw.instance_count = 4);
        CONTROL("instance buffer one byte too short", EU4_INVALID_INPUT,
                "span runs past",
                trial_buffers[0].bytes.data = vertex_storage;
                trial_buffers[0].bytes.size = 31;
                trial_attributes[0].components = 3;
                trial_attributes[0].stride = 20;
                trial_attributes[0].divisor = 2;
                trial_attributes[1].enabled = false;
                trial_attributes[1].buffer_index = EU4_NO_BUFFER;
                trial.draw.instance_count = 4);
        CONTROL("attribute with exactly sufficient final-element bytes", EU4_OK, "",
                trial_buffers[0].bytes.size = 120;
                trial_attributes[1].enabled = false;
                trial_attributes[1].buffer_index = EU4_NO_BUFFER;
                trial_attributes[0].components = 3;
                trial_attributes[0].offset = 8;
                trial_attributes[0].stride = 20);
        CONTROL("attribute one byte too short", EU4_INVALID_INPUT,
                "span runs past",
                trial_buffers[0].bytes.size = 119;
                trial_attributes[1].enabled = false;
                trial_attributes[1].buffer_index = EU4_NO_BUFFER;
                trial_attributes[0].components = 3;
                trial_attributes[0].offset = 8;
                trial_attributes[0].stride = 20);
        CONTROL("duplicate mipmap level", EU4_INVALID_INPUT,
                "repeats mip level",
                trial.textures = &duplicate_texture; trial.texture_count = 1);
        CONTROL("duplicate uniform name", EU4_INVALID_INPUT,
                "duplicate uniform name",
                trial.uniforms = duplicate_uniforms; trial.uniform_count = 2);
        CONTROL("duplicate sampler name", EU4_INVALID_INPUT,
                "duplicate sampler name",
                trial.textures = &safe_texture; trial.texture_count = 1;
                trial.texture_bindings = &sampler_binding;
                trial.texture_binding_count = 1;
                trial.samplers = duplicate_samplers; trial.sampler_count = 2);
        CONTROL("sampler conflicting with a uniform name", EU4_INVALID_INPUT,
                "ambiguous shader binding name",
                trial.textures = &safe_texture; trial.texture_count = 1;
                trial.texture_bindings = &sampler_binding;
                trial.texture_binding_count = 1;
                trial.uniforms = &conflicting_uniform; trial.uniform_count = 1;
                trial.samplers = &conflicting_sampler; trial.sampler_count = 1);
        CONTROL("empty sampler name", EU4_INVALID_INPUT,
                "empty or unterminated name",
                trial.samplers = &empty_sampler; trial.sampler_count = 1);
        CONTROL("unterminated attribute name", EU4_INVALID_INPUT,
                "name is not terminated",
                memset(trial_attributes[0].name, 'A',
                       sizeof(trial_attributes[0].name)));
#undef INDEXED_CONTROL
#undef CONTROL
        if (failures != 0) return 4;

        /* A producer-owned workload has no loader owner: release must be a
           no-op, and the descriptor and borrowed storage stay usable. */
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
