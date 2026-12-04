/* Metal execution adapter shared by development replay and qualification.
 * The backend receives a typed program description and never reads files. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <vector>

#include "adapter.h"
#include "adapter_io.h"
#include "metal/backend.h"
#include "sha256.h"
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

/* Read one JSON object from a caller-supplied path. The caller has already
 * admitted the root artifact path; constituent paths are confined below. */
static Eu4Status read_document(NSString *path, NSDictionary **out, char *reason,
                               size_t reason_size) {
    NSData *body = [NSData dataWithContentsOfFile:path];
    if (body == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact could not be read");
    }
    id root = [NSJSONSerialization JSONObjectWithData:body options:0 error:NULL];
    if (![root isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is not a JSON object");
    }
    *out = (NSDictionary *)root;
    return EU4_OK;
}

static NSString *absolute_path(const char *path) {
    NSString *artifact = [NSString stringWithUTF8String:path];
    artifact = artifact.stringByStandardizingPath;
    if (!artifact.isAbsolutePath) {
        artifact = [NSFileManager.defaultManager.currentDirectoryPath
            stringByAppendingPathComponent:artifact];
    }
    return artifact.stringByStandardizingPath;
}

/* Read and verify one generated MSL stage. */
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

/* A sampler record carries its unit, name and orientation. */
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
        uint32_t stages = EU4_STAGE_FRAGMENT;
        bool cube = false;
        bool flip = false;
        id value = record[@"stages"];
        if (value != nil && value != [NSNull null] &&
            !eu4_io_decode(value, &stages)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler stage scope is invalid");
        }
        if (stages == 0 ||
            (stages & ~(EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) != 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler stage scope is invalid");
        }
        value = record[@"cube"];
        if (value != nil && value != [NSNull null] && !eu4_io_decode(value, &cube)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler type is invalid");
        }
        value = record[@"flip_v"];
        if (value != nil && value != [NSNull null] && !eu4_io_decode(value, &flip)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler orientation is invalid");
        }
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
        program->samplers[unit].stages = stages;
        program->samplers[unit].cube = cube;
        program->samplers[unit].flip_v = flip;
    }
    return EU4_OK;
}

/* Decode the ordinary-uniform member table. */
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
        decoded[i].captured_elements =
            decoded[i].array_length > 0 ? decoded[i].array_length : 1;
        id captured = item[@"captured_elements"];
        if (captured != nil && captured != (id)[NSNull null] &&
            !eu4_io_field(item, @"captured_elements",
                          &decoded[i].captured_elements)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform captured extent is invalid");
        }
        if (decoded[i].captured_elements == 0 ||
            decoded[i].captured_elements > (decoded[i].array_length > 0
                                                ? decoded[i].array_length : 1)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform captured extent is outside the "
                              "declared array");
        }
    }
    program->uniforms = decoded;
    program->uniform_count = (size_t)members.count;
    program->uniform_binding = binding;
    *storage = data;
    return EU4_OK;
}

/* Parse one derived program artifact and admit its internal structure. */
static Eu4Status load_program_document(NSString *directory,
                                       NSDictionary *document,
                                       size_t uniform_bound,
                                       Eu4MetalProgram *program,
                                       NSMutableArray *retained, char *reason,
                                       size_t reason_size) {
    if (document[@"programs"] != nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "an ordered program index is not a single program artifact");
    }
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
    Eu4Status status = EU4_OK;
    __attribute__((objc_precise_lifetime)) NSData *vertex_data = nil;
    __attribute__((objc_precise_lifetime)) NSData *fragment_data = nil;
    __attribute__((objc_precise_lifetime)) NSMutableData *uniform_data = nil;
    status = load_stage(directory, vertex_stage, &vertex_data, &program->vertex,
                        program->vertex_entry, program->vertex_identity, reason,
                        reason_size);
    if (status != EU4_OK) return status;
    status = load_stage(directory, fragment_stage, &fragment_data,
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
                           &uniform_data, reason, reason_size);
    if (status != EU4_OK) return status;

    id constants = document[@"constants"];
    if (constants != nil && constants != [NSNull null]) {
        /* Translated programs in the supported subset consume no constant
         * block. A non-null value is not a valid derived artifact. */
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a translated program cannot declare a constant block");
    }
    /* Keep every byte buffer and the uniform member array alive for the whole
     * execution; the typed program borrows them. */
    if (vertex_data != nil) [retained addObject:vertex_data];
    if (fragment_data != nil) [retained addObject:fragment_data];
    if (uniform_data != nil) [retained addObject:uniform_data];
    return EU4_OK;}

/* Parse the ordered program index. */
static Eu4Status load_program_index(NSString *path, size_t program_count,
                                    size_t uniform_bound, Eu4MetalProgram *programs,
                                    NSMutableArray *retained, char *reason,
                                    size_t reason_size) {
    NSDictionary *document = nil;
    Eu4Status status = read_document(path, &document, reason, reason_size);
    if (status != EU4_OK) return status;
    if (document[@"stages"] != nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a single program artifact is not an ordered program index");
    }
    uint32_t format = 0;
    if (!eu4_io_field(document, @"format_version", &format) || format != 1u) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program index format version is not supported");
    }
    NSArray *entries = eu4_io_array(document, @"programs");
    if (entries == nil || entries.count > program_count) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program index is missing or has too many entries");
    }
    std::vector<bool> present(program_count, false);
    NSString *directory = [path stringByDeletingLastPathComponent];
    for (id item in entries) {
        if (![item isKindOfClass:NSDictionary.class]) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program index entry is invalid");
        }
        NSDictionary *record = (NSDictionary *)item;
        uint32_t index = 0;
        NSString *relative = eu4_io_string(record, @"artifact");
        if (!eu4_io_field(record, @"program", &index) ||
            index >= program_count || present[index] || relative == nil ||
            relative.length == 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program index entry is incomplete, duplicated "
                              "or outside the program table");
        }
        char detail[256] = {0};
        NSData *body = nil;
        status = eu4_io_read_file(directory, relative, NSNotFound, nil, &body,
                                  detail, sizeof(detail));
        if (status != EU4_OK) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program index artifact is unconfined or "
                              "unreadable: %s", detail);
        }
        id parsed = [NSJSONSerialization JSONObjectWithData:body options:0
                                                      error:NULL];
        if (![parsed isKindOfClass:NSDictionary.class]) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program index artifact is not a JSON object");
        }
        NSString *artifact_directory =
            [[directory stringByAppendingPathComponent:relative]
                stringByDeletingLastPathComponent];
        status = load_program_document(artifact_directory,
                                       (NSDictionary *)parsed, uniform_bound,
                                       &programs[index], retained, reason,
                                       reason_size);
        if (status != EU4_OK) return status;
        present[index] = true;
    }
    /* Missing entries keep the reconstructed-Sprite selection. */
    return EU4_OK;
}

static size_t uniform_bound(const Eu4Workload *workload) {
    size_t bound = 0;
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind == EU4_OP_DRAW &&
            operation->value.draw.uniform_count > bound) {
            bound = operation->value.draw.uniform_count;
        }
    }
    return bound;
}

static Eu4Status submit_command(id<MTLCommandBuffer> command, char *reason,
                                size_t reason_size) {
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted) {
        snprintf(reason, reason_size, "Metal command buffer status %ld",
                 (long)command.status);
        return EU4_EXECUTION_ERROR;
    }
    if (command.error != nil) {
        snprintf(reason, reason_size, "Metal command buffer error: %s",
                 command.error.localizedDescription.UTF8String);
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

static Eu4Status replay(const Eu4Workload *workload,
                        const Eu4MetalProgram *const *programs,
                        size_t program_count, bool omit, const char *out_dir,
                        const Eu4ObservationSchedule *observations,
                        Eu4MetalIdentity *identity, char *reason,
                        size_t reason_size) {
    Eu4Status status = eu4_observation_schedule_check(workload, observations,
                                                      reason, reason_size);
    if (status != EU4_OK) return status;
    if (omit && observations != NULL && observations->count > 0) {
        snprintf(reason, reason_size,
                 "omission and observation cannot be combined");
        return EU4_INVALID_INPUT;
    }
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
    status = metal_prepare(device, workload, programs, program_count,
                           &resources, reason, reason_size);
    const Eu4Target *output = eu4_workload_output(workload);
    const uint32_t target_index = workload->output_target;
    if (status == EU4_OK && output == NULL) {
        snprintf(reason, reason_size, "the workload has no output attachment");
        status = EU4_INVALID_INPUT;
    }
    __strong id<MTLTexture> output_texture = nil;
    /* Observations are encoded as ordered texture-to-buffer blits on the same
       command buffer; the prepared resource lifecycle is unchanged. */
    NSMutableArray *retained = [NSMutableArray array];
    size_t next_observation = 0;
    size_t submissions = 0;
    if (status == EU4_OK && omit) {
        /* Omission prepares the real target, programs and resources and reads
           the prepared attachment without submitting a draw. A seeded target
           was already initialized during preparation. */
        output_texture = metal_target_texture(resources, target_index);
    } else if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        for (size_t i = 0;
             status == EU4_OK && i < workload->operation_count;
             i++) {
            if (workload->operations[i].kind == EU4_OP_FRAME &&
                i + 1 < workload->operation_count) {
                status = submit_command(command, reason, reason_size);
                if (status == EU4_OK) {
                    status = metal_complete_submission(resources, command,
                                                       reason, reason_size);
                }
                if (status != EU4_OK) break;
                submissions++;
                command = [queue commandBuffer];
                if (command == nil) {
                    snprintf(reason, reason_size,
                             "no Metal command buffer is available for the next frame");
                    status = EU4_EXECUTION_ERROR;
                    break;
                }
                status = metal_frame_transition(resources, i, command, reason,
                                                reason_size);
                if (status != EU4_OK) break;
                continue;
            }
            status = metal_execute_operation(resources, i, command, reason,
                                             reason_size);
            while (status == EU4_OK && observations != NULL &&
                   next_observation < observations->count &&
                   observations->items[next_observation].operation == i) {
                const Eu4Observation *request =
                    &observations->items[next_observation];
                const Eu4Target *target =
                    &workload->targets[request->target];
                if (target == NULL) {
                    snprintf(reason, reason_size,
                             "observed target is outside the workload");
                    status = EU4_INVALID_INPUT;
                    break;
                }
                id<MTLTexture> texture = nil;
                status = metal_prepare_readback(resources, request->target,
                                                command, &texture, reason,
                                                reason_size);
                if (status != EU4_OK) break;
                if (texture == nil ||
                    texture.textureType != MTLTextureType2D ||
                    texture.pixelFormat != MTLPixelFormatBGRA8Unorm ||
                    texture.sampleCount != 1 ||
                    texture.width != target->width ||
                    texture.height != target->height) {
                    snprintf(reason, reason_size,
                             "the selected observation target is not a readable "
                             "single-sample BGRA8 2D attachment");
                    status = EU4_UNSUPPORTED;
                    break;
                }
                NSUInteger row_bytes = (NSUInteger)target->width * 4u;
                NSUInteger length = row_bytes * target->height;
                id<MTLBuffer> buffer = [device newBufferWithLength:length
                                                           options:MTLResourceStorageModeShared];
                if (buffer == nil) {
                    snprintf(reason, reason_size,
                             "out of memory for an observation buffer");
                    status = EU4_EXECUTION_ERROR;
                    break;
                }
                id<MTLBlitCommandEncoder> blit = [command blitCommandEncoder];
                if (blit == nil) {
                    snprintf(reason, reason_size,
                             "cannot encode an observation blit");
                    status = EU4_EXECUTION_ERROR;
                    break;
                }
                [blit copyFromTexture:texture
                           sourceSlice:0
                           sourceLevel:0
                          sourceOrigin:MTLOriginMake(0, 0, 0)
                            sourceSize:MTLSizeMake(target->width, target->height, 1)
                              toBuffer:buffer
                     destinationOffset:0
                destinationBytesPerRow:row_bytes
               destinationBytesPerImage:length];
                [blit endEncoding];
                [retained addObject:@{@"buffer": buffer,
                                      @"operation": @(request->operation),
                                      @"target": @(request->target),
                                      @"width": @(target->width),
                                      @"height": @(target->height)}];
                next_observation++;
            }
        }
        if (status == EU4_OK) {
            /* Encode the declared initialization of the output attachment on
               this same command buffer before submission, so readback observes
               the target's real contents rather than an uninitialized texture. */
            status = metal_prepare_readback(resources, target_index, command,
                                            &output_texture, reason,
                                            reason_size);
        }
        if (status == EU4_OK) {
            status = submit_command(command, reason, reason_size);
            if (status == EU4_OK) submissions++;
        }
    }
    if (status == EU4_OK) {
        status = readback_result(
            output->width, output->height, out_dir,
            [&](uint8_t *pixels) {
                /* Read the actual declared output target, never a copy. */
                id<MTLTexture> target = output_texture;
                if (target == nil ||
                    target.storageMode != MTLStorageModeShared) {
                    snprintf(reason, reason_size,
                             "the colour target is not directly readable");
                    return EU4_UNSUPPORTED;
                }
                [target getBytes:pixels
                     bytesPerRow:(NSUInteger)output->width * 4u
                      fromRegion:MTLRegionMake2D(0, 0, output->width,
                                                 output->height)
                     mipmapLevel:0];
                return EU4_OK;
            },
            reason, reason_size);
    }
    if (observations != NULL && observations->count > 0) {
        NSMutableArray *records = [NSMutableArray array];
        if (status == EU4_OK) {
            for (NSDictionary *item in retained) {
                id<MTLBuffer> buffer = item[@"buffer"];
                status = retain_observation(
                    out_dir, [item[@"operation"] unsignedIntValue],
                    [item[@"target"] unsignedIntValue],
                    [item[@"width"] unsignedIntValue],
                    [item[@"height"] unsignedIntValue], @"top_left",
                    buffer.contents, buffer.length, records, reason,
                    reason_size);
                if (status != EU4_OK) break;
            }
        }
        char detail[512] = {0};
        Eu4Status manifest = write_observation_manifest(
            out_dir, status == EU4_OK ? @"completed" : @"failed", records,
            detail, sizeof(detail));
        if (status == EU4_OK && manifest != EU4_OK) {
            status = manifest;
            snprintf(reason, reason_size, "%s", detail);
        }
    }
    if (identity != NULL) identity->submissions = (uint32_t)submissions;
    metal_release(resources);
    return status;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           bool omit, const char *out_dir,
                           const Eu4ObservationSchedule *observations,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    if (workload == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload was supplied");
    }
    if (omit) {
        const Eu4Target *target = eu4_workload_output(workload);
        const bool single_seeded_draw =
            workload->operation_count == 1 &&
            workload->operations[0].kind == EU4_OP_DRAW &&
            workload->operations[0].value.draw.target == workload->output_target;
        if (target == NULL || target->initialization != EU4_ATTACHMENT_SEED ||
            !single_seeded_draw) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "Metal omission requires one seeded draw to the "
                              "output target");
        }
    }
    const size_t program_count = workload->program_count;
    __attribute__((objc_precise_lifetime)) NSMutableArray *retained =
        [NSMutableArray array];
    __attribute__((objc_precise_lifetime)) NSMutableData *storage =
        [NSMutableData dataWithLength:program_count * sizeof(Eu4MetalProgram)];
    if (retained == nil || storage == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory for the program table");
    }
    Eu4MetalProgram *programs = (Eu4MetalProgram *)storage.mutableBytes;
    memset(programs, 0, storage.length);
    for (size_t i = 0; i < program_count; i++) {
        programs[i].constants_binding = EU4_METAL_NO_BINDING;
        programs[i].uniform_binding = EU4_METAL_NO_BINDING;
    }
    if (program_path != NULL && program_path[0] != 0) {
        Eu4Status status = load_program_index(
            absolute_path(program_path), program_count, uniform_bound(workload),
            programs, retained, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    std::vector<const Eu4MetalProgram *> table(program_count, nullptr);
    for (size_t i = 0; i < program_count; i++) {
        if (programs[i].vertex.data != NULL) table[i] = &programs[i];
    }
    /* `programs` and every retained source must outlive execution. */
    Eu4Status status = replay(workload, table.data(), program_count, omit,
                              out_dir, observations, identity, reason,
                              reason_size);
    (void)retained;
    return status;
}
