/* Metal execution adapter: one implementation for development and trust.
 *
 * The adapter owns the device, command submission, completion and readback.
 * When replay is given a derived program artifact (a translated
 * implementation of the workload's original GLSL program), the adapter
 * verifies and parses that artifact into an `Eu4MetalProgram` and hands it to
 * the backend; the backend never reads files or knows the artifact format.
 *
 * Artifact admission is deliberately strict: the artifact must claim exactly
 * this workload's original shader identities, its recorded attribute linkage
 * must match the captured linkage, every stage source must remain confined and
 * match its recorded digest, and the serialized form may declare at most one
 * sampler and no constant block.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "metal/backend.h"
#include "metal/program.h"
#include "workload_io.h"


static Eu4Status set_reason(char *reason, size_t size, Eu4Status status,
                            const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return status;
}

static Eu4Status replay(const Eu4Workload *workload,
                        const Eu4MetalProgram *program, const char *out_dir,
                        Eu4MetalIdentity *identity, char *reason,
                        size_t reason_size) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        snprintf(reason, reason_size, "no Metal device is available");
        return EU4_UNSUPPORTED;
    }
    if (identity != NULL) {
        snprintf(identity->device, sizeof(identity->device), "%s",
                 (device.name ?: @"unknown").UTF8String);
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (queue == nil) {
        snprintf(reason, reason_size, "no Metal command queue is available");
        return EU4_EXECUTION_ERROR;
    }
    Eu4MetalResources *resources = NULL;
    Eu4Status status = metal_prepare(device, workload, program, &resources,
                                     reason, reason_size);
    if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        status = metal_draw(resources, command, reason, reason_size);
        if (status == EU4_OK) {
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted) {
                snprintf(reason, reason_size, "Metal command buffer status %ld",
                         (long)command.status);
                status = EU4_EXECUTION_ERROR;
            } else if (command.error != nil) {
                snprintf(reason, reason_size, "Metal command buffer error: %s",
                         command.error.localizedDescription.UTF8String);
                status = EU4_EXECUTION_ERROR;
            }
        }
    }
    if (status == EU4_OK) {
        status = readback_result(
            workload, out_dir,
            [&](uint8_t *pixels) {
                /* Read the actual render target, not a candidate-provided copy. */
                id<MTLTexture> target = metal_target_texture(resources);
                if (target == nil || target.storageMode != MTLStorageModeShared) {
                    snprintf(reason, reason_size,
                             "the colour target is not directly readable");
                    return EU4_UNSUPPORTED;
                }
                [target getBytes:pixels
                     bytesPerRow:(NSUInteger)workload->target.width * 4u
                      fromRegion:MTLRegionMake2D(0, 0, workload->target.width,
                                                 workload->target.height)
                     mipmapLevel:0];
                return EU4_OK;
            },
            reason, reason_size);
    }
    metal_release(resources);
    return status;
}

/* Read one stage's Metal source out of the artifact directory and verify both
 * its confinement and its recorded digest. The bytes stay alive through the
 * synchronous execution that follows. */
static Eu4Status stage_source(NSString *directory, NSDictionary *stage,
                              const char *stage_name, NSMutableArray *alive,
                              Eu4Bytes *out, char *reason, size_t size) {
    NSString *relative = eu4_io_string(stage, @"source");
    NSString *recorded = eu4_io_string(stage, @"msl_sha256");
    NSString *path = eu4_io_confined(directory, relative);
    if (path == nil) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the %s program source is outside the artifact "
                          "directory", stage_name);
    }
    NSData *data = [NSData dataWithContentsOfFile:path];
    if (data == nil || data.length == 0) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the %s program source is missing or empty",
                          stage_name);
    }
    if (recorded.length != EU4_HASH_CAP - 1) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the %s program source has no recorded digest",
                          stage_name);
    }
    char digest[EU4_HASH_CAP];
    eu4_io_sha256((const uint8_t *)data.bytes, data.length, digest,
                  sizeof(digest));
    if ([recorded caseInsensitiveCompare:
            [NSString stringWithUTF8String:digest]] != NSOrderedSame) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the %s program source does not match its recorded "
                          "digest", stage_name);
    }
    [alive addObject:data];
    out->data = (const uint8_t *)data.bytes;
    out->size = data.length;
    return EU4_OK;
}

static bool stage_body(NSDictionary *stages, NSString *name, NSString *stage,
                       char *entry, char *reason, size_t reason_size) {
    NSDictionary *body = stages[name];
    if (![body isKindOfClass:NSDictionary.class] ||
        !eu4_io_name(body, @"entry_point", entry, EU4_NAME_CAP)) {
        set_reason(reason, reason_size, EU4_INVALID_INPUT,
                   "the program artifact has no valid %s stage", stage.UTF8String);
        return false;
    }
    return true;
}

/* Verify the artifact's attribute linkage against the captured workload and
 * derive the required-location mask. The artifact may not invent, omit or
 * relocate an attribute. */
static Eu4Status check_attributes(NSDictionary *document,
                                  const Eu4Workload *workload,
                                  uint32_t *mask, char *reason, size_t size) {
    NSDictionary *attributes = document[@"attributes"];
    if (![attributes isKindOfClass:NSDictionary.class] ||
        attributes.count != workload->attribute_count) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the program artifact's attribute linkage does not "
                          "match the captured workload");
    }
    uint32_t required = 0;
    for (NSString *name in attributes) {
        uint32_t location = 0;
        if (![name isKindOfClass:NSString.class] || name.length == 0 ||
            !eu4_io_field(attributes, name, &location) ||
            location > EU4_METAL_MAX_LOCATION) {
            return set_reason(reason, size, EU4_INVALID_INPUT,
                              "a program attribute linkage is malformed");
        }
        const Eu4Attribute *matched = NULL;
        for (size_t i = 0; i < workload->attribute_count; i++) {
            const Eu4Attribute *item = &workload->attributes[i];
            if (strcmp(item->name, name.UTF8String) == 0 &&
                item->location == location) {
                matched = item;
                break;
            }
        }
        if (matched == NULL) {
            return set_reason(reason, size, EU4_INVALID_INPUT,
                              "attribute %s at location %u is not the captured "
                              "linkage", name.UTF8String, location);
        }
        if (matched->enabled) required |= 1u << location;
    }
    *mask = required;
    return EU4_OK;
}

static Eu4Status check_samplers(NSDictionary *document, Eu4MetalProgram *program,
                                char *reason, size_t size) {
    NSArray *samplers = eu4_io_array(document, @"samplers");
    if (samplers == nil || samplers.count > 1) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the translated subset declares at most one sampler");
    }
    if (samplers.count == 0) return EU4_OK;
    NSDictionary *binding = samplers[0];
    if (![binding isKindOfClass:NSDictionary.class] ||
        !eu4_io_name(binding, @"name", program->sampler.name,
                     sizeof(program->sampler.name)) ||
        !eu4_io_field(binding, @"unit", &program->sampler.unit) ||
        !eu4_io_field(binding, @"index", &program->sampler.index) ||
        program->sampler.unit > EU4_METAL_MAX_LOCATION ||
        program->sampler.index > EU4_METAL_MAX_LOCATION) {
        return set_reason(reason, size, EU4_INVALID_INPUT,
                          "the program sampler binding is malformed");
    }
    program->has_sampler = true;
    return EU4_OK;
}

static Eu4Status load_artifact(const char *path, const Eu4Workload *workload,
                               Eu4MetalProgram *program, NSMutableArray *alive,
                               char *reason, size_t reason_size) {
    NSString *artifact = [NSString stringWithUTF8String:path];
    NSData *body = artifact != nil
                       ? [NSData dataWithContentsOfFile:artifact]
                       : nil;
    if (body == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact could not be read");
    }
    NSError *error = nil;
    id parsed = [NSJSONSerialization JSONObjectWithData:body options:0
                                                  error:&error];
    if (![parsed isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is not a JSON object");
    }
    NSDictionary *document = (NSDictionary *)parsed;
    uint32_t version = 0;
    if (!eu4_io_field(document, @"format_version", &version) || version != 1u) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no supported format version");
    }
    NSDictionary *stages = document[@"stages"];
    if (![stages isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no stage descriptions");
    }
    memset(program, 0, sizeof(*program));
    program->constants_binding = EU4_METAL_NO_BINDING;
    if (!stage_body(stages, @"vertex", @"vertex", program->vertex_entry,
                    reason, reason_size) ||
        !stage_body(stages, @"fragment", @"fragment", program->fragment_entry,
                    reason, reason_size)) {
        return EU4_INVALID_INPUT;
    }
    NSDictionary *vertex = stages[@"vertex"];
    NSDictionary *fragment = stages[@"fragment"];
    NSString *vertex_original = eu4_io_string(vertex, @"original_sha256");
    NSString *fragment_original = eu4_io_string(fragment, @"original_sha256");
    if (vertex_original == nil || fragment_original == nil ||
        [vertex_original caseInsensitiveCompare:
            [NSString stringWithUTF8String:workload->program.vertex_identity]]
            != NSOrderedSame ||
        [fragment_original caseInsensitiveCompare:
            [NSString stringWithUTF8String:workload->program.fragment_identity]]
            != NSOrderedSame) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact does not implement this "
                          "workload's original shader identities");
    }
    snprintf(program->vertex_identity, sizeof(program->vertex_identity), "%s",
             workload->program.vertex_identity);
    snprintf(program->fragment_identity, sizeof(program->fragment_identity),
             "%s", workload->program.fragment_identity);

    NSString *directory = artifact.stringByDeletingLastPathComponent;
    Eu4Status status = stage_source(directory, vertex, "vertex", alive,
                                    &program->vertex, reason, reason_size);
    if (status != EU4_OK) return status;
    status = stage_source(directory, fragment, "fragment", alive,
                          &program->fragment, reason, reason_size);
    if (status != EU4_OK) return status;
    status = check_attributes(document, workload, &program->attribute_mask,
                              reason, reason_size);
    if (status != EU4_OK) return status;
    status = check_samplers(document, program, reason, reason_size);
    if (status != EU4_OK) return status;
    id constants = document[@"constants"];
    if (constants != nil && constants != [NSNull null]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a translated constant block is not supported");
    }
    return EU4_OK;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           const char *out_dir, Eu4MetalIdentity *identity,
                           char *reason, size_t reason_size) {
    if (program_path == NULL || program_path[0] == 0) {
        return replay(workload, NULL, out_dir, identity, reason, reason_size);
    }
    Eu4MetalProgram program;
    NSMutableArray *alive = [NSMutableArray array];
    Eu4Status status = load_artifact(program_path, workload, &program, alive,
                                     reason, reason_size);
    if (status != EU4_OK) return status;
    return replay(workload, &program, out_dir, identity, reason, reason_size);
}
