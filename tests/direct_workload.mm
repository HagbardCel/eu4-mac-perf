/* Direct native workload control.
 *
 * Constructs the typed workload in memory - no serialized loader, no JSON - and
 * executes it through the ordinary validator and rendering adapter. The test
 * suite compares this result with the serialized execution of the same fixture,
 * which is the evidence that the typed interface is a real execution interface
 * rather than a by-product of the on-disk format.
 *
 * This is a test host, not a maintained execution mode.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "workload.h"

#define GL_RGBA8 0x8058u
#define GL_UNSIGNED_FLOAT 0x1406u

static uint8_t *read_blob(NSString *directory, const char *name, size_t *size) {
    NSString *path = [directory stringByAppendingPathComponent:
                      [NSString stringWithUTF8String:name]];
    NSData *body = [NSData dataWithContentsOfFile:path];
    if (body == nil || body.length == 0) return NULL;
    uint8_t *bytes = (uint8_t *)malloc(body.length);
    if (bytes == NULL) return NULL;
    memcpy(bytes, body.bytes, body.length);
    *size = body.length;
    return bytes;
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
        size_t seed_size = 0, vertex_size = 0, vertex_shader_size = 0,
               fragment_shader_size = 0;
        uint8_t *seed = read_blob(input, "blobs/seed.bgra", &seed_size);
        uint8_t *vertices = read_blob(input, "blobs/vertex.bin", &vertex_size);
        uint8_t *vertex_shader = read_blob(input, "blobs/shader.vert", &vertex_shader_size);
        uint8_t *fragment_shader = read_blob(input, "blobs/shader.frag",
                                             &fragment_shader_size);
        if (seed == NULL || vertices == NULL || vertex_shader == NULL ||
            fragment_shader == NULL) {
            fprintf(stderr, "fixture inputs are unreadable\n");
            return 2;
        }

        Eu4Attribute attributes[1];
        memset(attributes, 0, sizeof(attributes));
        attributes[0].location = 0;
        snprintf(attributes[0].name, sizeof(attributes[0].name), "in_POSITION");
        attributes[0].enabled = true;
        attributes[0].components = 2;
        attributes[0].gl_type = GL_UNSIGNED_FLOAT;
        attributes[0].stride = 8;
        attributes[0].buffer.data = vertices;
        attributes[0].buffer.size = vertex_size;

        Eu4Workload workload;
        memset(&workload, 0, sizeof(workload));
        workload.target.width = 4;
        workload.target.height = 4;
        workload.target.internal_format = GL_RGBA8;
        workload.target.samples = 1;
        workload.target.color_bits[0] = workload.target.color_bits[1] = 8;
        workload.target.color_bits[2] = workload.target.color_bits[3] = 8;
        workload.target.initial_layout = EU4_LAYOUT_BGRA8;
        workload.target.initial_origin = EU4_ORIGIN_LOWER_LEFT;
        workload.target.initial_color.data = seed;
        workload.target.initial_color.size = seed_size;
        workload.program.vertex.data = vertex_shader;
        workload.program.vertex.size = vertex_shader_size;
        workload.program.fragment.data = fragment_shader;
        workload.program.fragment.size = fragment_shader_size;
        workload.attributes = attributes;
        workload.attribute_count = 1;
        workload.state.color_mask[0] = workload.state.color_mask[1] = 1;
        workload.state.color_mask[2] = workload.state.color_mask[3] = 1;
        workload.state.blend_src_rgb = 1;
        workload.state.blend_src_alpha = 1;
        workload.state.blend_eq_rgb = 0x8006u;
        workload.state.blend_eq_alpha = 0x8006u;
        workload.state.depth_func = 0x0203u;
        workload.state.stencil_func = 0x0207u;
        workload.state.stencil_value_mask = 0xFFFFFFFFu;
        workload.state.stencil_write_mask = 0xFFFFFFFFu;
        workload.state.stencil_fail = 0x1E00u;
        workload.state.stencil_zfail = 0x1E00u;
        workload.state.stencil_zpass = 0x1E00u;
        workload.state.cull_mode = 0x0405u;
        workload.state.front_face = 0x0901u;
        workload.state.polygon_mode_front = 0x1B02u;
        workload.state.polygon_mode_back = 0x1B02u;
        workload.state.alpha_func = 0x0206u;
        workload.state.alpha_ref = 1.0f;
        workload.state.depth_range[1] = 1.0f;
        workload.state.scissor_box[2] = workload.state.scissor_box[3] = 4;
        workload.state.viewport[2] = workload.state.viewport[3] = 4;
        workload.state.multisample = true;
        workload.state.gl_captured = true;
        workload.draw.mode = 4;
        workload.draw.count = 6;
        workload.draw.instance_count = 1;

        char reason[512] = {0};
        Eu4Status status = eu4_workload_validate(&workload, reason, sizeof(reason));
        if (status == EU4_OK) {
            Eu4GlIdentity identity = {};
            status = eu4_replay_gl(&workload, output.UTF8String, &identity, reason,
                                   sizeof(reason));
        }
        free(seed);
        free(vertices);
        free(vertex_shader);
        free(fragment_shader);
        if (status != EU4_OK) {
            fprintf(stderr, "direct workload: %s: %s\n", eu4_status_name(status),
                    reason);
            return status == EU4_UNSUPPORTED ? 3 : 4;
        }
        return 0;
    }
}
