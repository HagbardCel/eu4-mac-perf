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
