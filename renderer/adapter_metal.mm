/* Metal execution adapter: one implementation for development and trust.
 *
 * The adapter owns the device, command submission, completion and readback.
 * When replay is given a derived program artifact (a translated
 * implementation of the workload's original GLSL program), the adapter admits
 * that artifact against the validated workload, verifies the generated MSL
 * bytes and builds a typed program description. The backend never reads files
 * or knows the artifact format.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "metal/backend.h"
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

/* Read and verify one generated MSL stage through the shared file-admission
 * policy. The declared original identity binds the bytes to the original
 * shader; the declared digest binds them to the translated output. */
static Eu4Status load_stage(NSString *directory, NSDictionary *stage,
                            const char *original_identity, NSData **data_out,
                            Eu4Bytes *bytes, char *entry, char *identity,
                            char *reason, size_t reason_size) {
    NSString *source = eu4_io_string(stage, @"source");
    if (!eu4_io_name(stage, @"entry_point", entry, EU4_NAME_CAP)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no valid entry point");
    }
    NSString *declared_identity = eu4_io_string(stage, @"original_sha256");
    if (declared_identity == nil ||
        [declared_identity caseInsensitiveCompare:
             [NSString stringWithUTF8String:original_identity]] != NSOrderedSame) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program stage belongs to different original shader identities");
    }
    NSString *declared_digest = eu4_io_string(stage, @"msl_sha256");
    if (declared_digest == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no generated source digest");
    }
    char detail[256] = {0};
    NSData *data = nil;
    Eu4Status status = eu4_io_read_file(directory, source, NSNotFound,
                                        declared_digest, &data, detail,
                                        sizeof(detail));
    if (status != EU4_OK) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage digest/source check failed: %s", detail);
    }
    snprintf(identity, EU4_HASH_CAP, "%s", original_identity);
    *data_out = data;
    *bytes = (Eu4Bytes){(const uint8_t *)data.bytes, data.length};
    return EU4_OK;
}

/* The artifact carries one record per required attribute: its captured
 * location and component width. Both are executable-interface admission. */
static Eu4Status load_attributes(NSDictionary *records, Eu4MetalProgram *program,
                                 char *reason, size_t reason_size) {
    if (![records isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no attribute linkage");
    }
    for (NSString *name in records) {
        NSDictionary *record = records[name];
        uint32_t location = 0;
        uint32_t width = 0;
        char text[EU4_NAME_CAP] = {0};
        if (![record isKindOfClass:NSDictionary.class] ||
            !eu4_io_copy_name(name, text, sizeof(text)) ||
            !eu4_io_field(record, @"location", &location) ||
            location > EU4_METAL_MAX_BUFFER_INDEX ||
            !eu4_io_field(record, @"components", &width) ||
            width < 1 || width > 4) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the program attribute linkage is invalid");
        }
        if (program->attributes[location].components != 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the program attribute linkage is invalid: two "
                              "attributes share one location");
        }
        memcpy(program->attributes[location].name, text, sizeof(text));
        program->attributes[location].components = (uint8_t)width;
    }
    return EU4_OK;
}

static Eu4Status load_samplers(NSArray *records, Eu4MetalProgram *program,
                               char *reason, size_t reason_size) {
    if (records == nil || records.count > 1) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no valid sampler list");
    }
    if (records.count == 0) return EU4_OK;
    NSDictionary *record = records[0];
    uint32_t unit = 0;
    uint32_t index = 0;
    if (![record isKindOfClass:NSDictionary.class] ||
        !eu4_io_name(record, @"name", program->sampler_name,
                     sizeof(program->sampler_name)) ||
        !eu4_io_field(record, @"unit", &unit) ||
        unit > EU4_METAL_MAX_SAMPLER_INDEX ||
        !eu4_io_field(record, @"index", &index) ||
        index > EU4_METAL_MAX_SAMPLER_INDEX) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program sampler binding is invalid");
    }
    program->has_sampler = true;
    program->sampler_unit = unit;
    program->sampler_index = index;
    return EU4_OK;
}

/* Parse a derived program artifact and admit it against the workload. */
static Eu4Status load_program(const char *path, const Eu4Workload *workload,
                              Eu4MetalProgram *program, NSData **vertex_data,
                              NSData **fragment_data, char *reason,
                              size_t reason_size) {
    NSString *artifact = [NSString stringWithUTF8String:path];
    NSData *body = [NSData dataWithContentsOfFile:artifact];
    if (body == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact could not be read");
    }
    id root = [NSJSONSerialization JSONObjectWithData:body options:0 error:NULL];
    if (![root isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is not a JSON object");
    }
    NSDictionary *document = (NSDictionary *)root;
    uint32_t format = 0;
    if (!eu4_io_field(document, @"format_version", &format) || format != 1u) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact format version is not supported");
    }
    NSDictionary *stages = document[@"stages"];
    NSDictionary *vertex_stage = [stages isKindOfClass:NSDictionary.class]
                                     ? stages[@"vertex"] : nil;
    NSDictionary *fragment_stage = [stages isKindOfClass:NSDictionary.class]
                                       ? stages[@"fragment"] : nil;
    if (![vertex_stage isKindOfClass:NSDictionary.class] ||
        ![fragment_stage isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is missing a stage");
    }
    memset(program, 0, sizeof(*program));
    program->constants_binding = EU4_METAL_NO_BINDING;
    NSString *directory = [artifact stringByDeletingLastPathComponent];
    Eu4Status status = load_stage(
        directory, vertex_stage, workload->program.vertex_identity, vertex_data,
        &program->vertex, program->vertex_entry, program->vertex_identity,
        reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_stage(directory, fragment_stage,
                        workload->program.fragment_identity, fragment_data,
                        &program->fragment, program->fragment_entry,
                        program->fragment_identity, reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_attributes(document[@"attributes"], program, reason,
                             reason_size);
    if (status != EU4_OK) return status;
    status = load_samplers(eu4_io_array(document, @"samplers"), program, reason,
                           reason_size);
    if (status != EU4_OK) return status;

    id constants = document[@"constants"];
    if (constants != nil && constants != [NSNull null]) {
        /* Translated programs in the supported subset consume no constant
         * block. A non-null value is not a valid derived artifact. */
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a translated program cannot declare a constant block");
    }
    return EU4_OK;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           const char *out_dir, Eu4MetalIdentity *identity,
                           char *reason, size_t reason_size) {
    Eu4MetalProgram program;
    const Eu4MetalProgram *selected = NULL;
    __attribute__((objc_precise_lifetime)) NSData *vertex_data = nil;
    __attribute__((objc_precise_lifetime)) NSData *fragment_data = nil;
    if (program_path != NULL && program_path[0] != 0) {
        Eu4Status status = load_program(program_path, workload, &program,
                                        &vertex_data, &fragment_data, reason,
                                        reason_size);
        if (status != EU4_OK) return status;
        selected = &program;
    }
    return replay(workload, selected, out_dir, identity, reason, reason_size);
}
