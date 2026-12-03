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
                        const Eu4MetalProgram *program, bool omit,
                        const char *out_dir, Eu4MetalIdentity *identity,
                        char *reason, size_t reason_size) {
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
    if (status == EU4_OK && !omit) {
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
            workload->target.width, workload->target.height, out_dir,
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
                            NSData **data_out, Eu4Bytes *bytes, char *entry,
                            char *identity, char *reason, size_t reason_size) {
    NSString *source = eu4_io_string(stage, @"source");
    if (!eu4_io_name(stage, @"entry_point", entry, EU4_NAME_CAP) ||
        entry[0] == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no valid entry point");
    }
    if (!eu4_io_name(stage, @"original_sha256", identity, EU4_HASH_CAP) ||
        identity[0] == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no original source identity");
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
            !eu4_io_copy_name(name, text, sizeof(text)) || text[0] == 0 ||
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
    if (records == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no valid sampler list");
    }
    for (id item in records) {
        if (![item isKindOfClass:NSDictionary.class]) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is invalid");
        }
        NSDictionary *record = (NSDictionary *)item;
        char name[EU4_NAME_CAP] = {0};
        uint32_t unit = 0;
        if (!eu4_io_name(record, @"name", name, sizeof(name)) || name[0] == 0 ||
            !eu4_io_field(record, @"unit", &unit) ||
            unit > EU4_METAL_MAX_SAMPLER_INDEX) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is invalid");
        }
        if (program->samplers[unit].name[0] != 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "two samplers share one Metal unit");
        }
        memcpy(program->samplers[unit].name, name, sizeof(name));
    }
    return EU4_OK;
}

/* Decode the derived ordinary-uniform layout. Semantic admission belongs to the
 * backend, so this performs JSON-to-typed conversion and a bound against the
 * validated workload. The member array is retained by the returned storage for
 * the program's execution lifetime. */
static Eu4Status load_uniforms(NSDictionary *record, size_t uniform_bound,
                               Eu4MetalProgram *program, NSMutableData **storage,
                               char *reason, size_t reason_size) {
    if (record == nil || record == (id)[NSNull null]) return EU4_OK;
    if (![record isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout is not an object");
    }
    uint32_t binding = 0;
    NSArray *members = eu4_io_array(record, @"members");
    if (!eu4_io_field(record, @"binding", &binding) || members == nil ||
        members.count == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout is incomplete");
    }
    if (members.count > uniform_bound ||
        members.count > SIZE_MAX / sizeof(Eu4MetalUniform)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout exceeds the workload's "
                          "uniform bindings");
    }
    NSMutableData *data = [NSMutableData
        dataWithLength:members.count * sizeof(Eu4MetalUniform)];
    if (data == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory for the program uniform layout");
    }
    Eu4MetalUniform *decoded = (Eu4MetalUniform *)data.mutableBytes;
    for (NSUInteger i = 0; i < members.count; i++) {
        id item = members[i];
        if (![item isKindOfClass:NSDictionary.class] ||
            !eu4_io_name(item, @"name", decoded[i].name,
                         sizeof(decoded[i].name)) ||
            !eu4_io_field(item, @"components", &decoded[i].components) ||
            !eu4_io_field(item, @"stages", &decoded[i].stages) ||
            !eu4_io_field(item, @"offset", &decoded[i].offset) ||
            !eu4_io_field(item, @"array_length", &decoded[i].array_length)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform member is invalid");
        }
    }
    program->uniforms = decoded;
    program->uniform_count = (size_t)members.count;
    program->uniform_binding = binding;
    *storage = data;
    return EU4_OK;
}

/* Parse a derived program artifact and admit it against the workload. */
static Eu4Status load_program(const char *path, size_t uniform_bound,
                              Eu4MetalProgram *program, NSData **vertex_data,
                              NSData **fragment_data,
                              NSMutableData **uniform_data, char *reason,
                              size_t reason_size) {
    NSString *artifact = [NSString stringWithUTF8String:path];
    artifact = artifact.stringByStandardizingPath;
    if (!artifact.isAbsolutePath) {
        artifact = [NSFileManager.defaultManager.currentDirectoryPath
            stringByAppendingPathComponent:artifact];
    }
    artifact = artifact.stringByStandardizingPath;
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
    if (!eu4_io_field(document, @"format_version", &format) || format != 2u) {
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
    program->uniform_binding = EU4_METAL_NO_BINDING;
    NSString *directory = [artifact stringByDeletingLastPathComponent];
    Eu4Status status = load_stage(
        directory, vertex_stage, vertex_data, &program->vertex,
        program->vertex_entry, program->vertex_identity, reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_stage(directory, fragment_stage, fragment_data,
                        &program->fragment, program->fragment_entry,
                        program->fragment_identity, reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_attributes(document[@"attributes"], program, reason,
                             reason_size);
    if (status != EU4_OK) return status;
    status = load_samplers(eu4_io_array(document, @"samplers"), program, reason,
                           reason_size);
    if (status != EU4_OK) return status;
    status = load_uniforms(document[@"uniforms"], uniform_bound, program,
                           uniform_data, reason, reason_size);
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
                           bool omit, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    if (workload->operations != NULL) {
        snprintf(reason, reason_size,
                 "ordered workloads are executed by the OpenGL backend");
        return EU4_UNSUPPORTED;
    }
    Eu4MetalProgram program;
    const Eu4MetalProgram *selected = NULL;
    __attribute__((objc_precise_lifetime)) NSData *vertex_data = nil;
    __attribute__((objc_precise_lifetime)) NSData *fragment_data = nil;
    __attribute__((objc_precise_lifetime)) NSMutableData *uniform_data = nil;
    if (program_path != NULL && program_path[0] != 0) {
        Eu4Status status = load_program(program_path, workload->uniform_count,
                                        &program, &vertex_data, &fragment_data,
                                        &uniform_data, reason, reason_size);
        if (status != EU4_OK) return status;
        selected = &program;
    }
    return replay(workload, selected, omit, out_dir, identity, reason,
                  reason_size);
}
