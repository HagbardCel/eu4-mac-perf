/* Metal execution adapter: one implementation for development and trust.
 *
 * The adapter owns the device, command submission, completion and readback.
 * When replay is given a derived program artifact (a translated
 * implementation of the workload's original GLSL program), the adapter parses
 * that artifact into an `Eu4MetalProgram` and hands it to the backend; the
 * backend never reads files or knows the artifact format.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "adapter_io.h"
#include "metal/backend.h"
#include "metal/program.h"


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
    Eu4Status status = metal_prepare_program(device, workload, program,
                                             &resources, reason, reason_size);
    if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        status = metal_draw(workload, resources, command, reason, reason_size);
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
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK && pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        status = EU4_EXECUTION_ERROR;
    }
    if (status == EU4_OK) {
        /* Read the actual render target, not a candidate-provided copy. */
        id<MTLTexture> target = metal_target_texture(resources);
        if (target == nil || target.storageMode != MTLStorageModeShared) {
            snprintf(reason, reason_size,
                     "the colour target is not directly readable");
            status = EU4_UNSUPPORTED;
        } else {
            [target getBytes:pixels
                 bytesPerRow:(NSUInteger)workload->target.width * 4u
                  fromRegion:MTLRegionMake2D(0, 0, workload->target.width,
                                             workload->target.height)
                 mipmapLevel:0];
        }
    }
    if (status == EU4_OK) {
        status = write_result(out_dir, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    metal_release(resources);
    return status;
}

/* Copy one stage's Metal source out of the artifact directory. The bytes stay
 * alive until the execution is complete. */
static Eu4Status stage_source(NSString *directory, NSString *relative,
                             const uint8_t **out, size_t *size, char *reason,
                             size_t reason_size) {
    *out = NULL;
    if (relative.length == 0 || [relative isAbsolutePath]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no confined source path");
    }
    for (NSString *component in relative.pathComponents) {
        if ([component isEqualToString:@".."]) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program stage source escapes the artifact directory");
        }
    }
    NSData *data = [NSData dataWithContentsOfFile:
        [directory stringByAppendingPathComponent:relative]];
    if (data == nil || data.length == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage source is missing or empty");
    }
    uint8_t *copy = (uint8_t *)malloc(data.length);
    if (copy == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    memcpy(copy, data.bytes, data.length);
    *out = copy;
    *size = data.length;
    return EU4_OK;
}

static void release_program(Eu4MetalProgram *program) {
    free((void *)program->vertex.data);
    free((void *)program->fragment.data);
    program->vertex = (Eu4Bytes){0};
    program->fragment = (Eu4Bytes){0};
}

static bool copy_entry(char *destination, NSString *entry, const char *stage,
                       char *reason, size_t reason_size) {
    if (![entry isKindOfClass:NSString.class] || entry.length == 0 ||
        entry.length >= EU4_NAME_CAP) {
        set_reason(reason, reason_size, EU4_INVALID_INPUT,
                   "the %s stage has no entry point", stage);
        return false;
    }
    snprintf(destination, EU4_NAME_CAP, "%s", entry.UTF8String);
    return true;
}

/* Parse the derived program artifact (the translator's program.json) into the
 * typed program description. Anything malformed or outside the Metal binding
 * domain is refused before a device is touched. */
static Eu4Status load_program(const char *path, Eu4MetalProgram *program,
                              char *reason, size_t reason_size) {
    NSString *artifact = [NSString stringWithUTF8String:path];
    NSData *body = [NSData dataWithContentsOfFile:artifact];
    if (body == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact could not be read");
    }
    NSError *error = nil;
    id root = [NSJSONSerialization JSONObjectWithData:body options:0 error:&error];
    if (![root isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is not a JSON object");
    }
    NSDictionary *document = (NSDictionary *)root;
    NSDictionary *stages = document[@"stages"];
    if (![stages isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no stage descriptions");
    }
    NSString *directory = [artifact stringByDeletingLastPathComponent];
    memset(program, 0, sizeof(*program));
    program->constants_binding = EU4_METAL_NO_BINDING;

    NSDictionary *vertex_stage = stages[@"vertex"];
    NSDictionary *fragment_stage = stages[@"fragment"];
    if (![vertex_stage isKindOfClass:NSDictionary.class] ||
        ![fragment_stage isKindOfClass:NSDictionary.class]) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is missing a stage");
    }
    if (!copy_entry(program->vertex_entry, vertex_stage[@"entry_point"],
                    "vertex", reason, reason_size) ||
        !copy_entry(program->fragment_entry, fragment_stage[@"entry_point"],
                    "fragment", reason, reason_size)) {
        return EU4_INVALID_INPUT;
    }
    size_t size = 0;
    const uint8_t *bytes = NULL;
    Eu4Status status = stage_source(directory, vertex_stage[@"source"], &bytes,
                                    &size, reason, reason_size);
    if (status != EU4_OK) return status;
    program->vertex = (Eu4Bytes){bytes, size};
    status = stage_source(directory, fragment_stage[@"source"], &bytes, &size,
                          reason, reason_size);
    if (status != EU4_OK) {
        release_program(program);
        return status;
    }
    program->fragment = (Eu4Bytes){bytes, size};

    NSArray *locations = document[@"attribute_locations"];
    if (![locations isKindOfClass:NSArray.class]) {
        release_program(program);
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no attribute locations");
    }
    for (id value in locations) {
        if (![value isKindOfClass:NSNumber.class]) {
            release_program(program);
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program attribute location is not a number");
        }
        unsigned location = [(NSNumber *)value unsignedIntValue];
        if (location > EU4_METAL_MAX_LOCATION) {
            release_program(program);
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program attribute location is outside the Metal domain");
        }
        program->attribute_mask |= 1u << location;
    }

    id constants = document[@"constants"];
    if ([constants isKindOfClass:NSDictionary.class]) {
        NSDictionary *description = (NSDictionary *)constants;
        NSNumber *binding = description[@"binding"];
        NSNumber *consumed = description[@"consumed_bytes"];
        if (![binding isKindOfClass:NSNumber.class] ||
            ![consumed isKindOfClass:NSNumber.class] ||
            binding.unsignedIntValue > EU4_METAL_MAX_LOCATION ||
            consumed.unsignedIntValue == 0) {
            release_program(program);
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program constant binding is invalid");
        }
        program->constants_binding = binding.unsignedIntValue;
        program->constants_consumed = consumed.unsignedIntValue;
    } else if (constants != nil && constants != [NSNull null]) {
        release_program(program);
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program constant binding is malformed");
    }

    NSArray *samplers = document[@"samplers"];
    if (![samplers isKindOfClass:NSArray.class] ||
        samplers.count > EU4_METAL_MAX_SAMPLERS) {
        release_program(program);
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no valid sampler list");
    }
    for (id value in samplers) {
        if (![value isKindOfClass:NSDictionary.class]) {
            release_program(program);
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is malformed");
        }
        NSDictionary *description = (NSDictionary *)value;
        NSString *name = description[@"name"];
        NSNumber *unit = description[@"unit"];
        NSNumber *index = description[@"index"];
        if (![name isKindOfClass:NSString.class] ||
            ![unit isKindOfClass:NSNumber.class] ||
            ![index isKindOfClass:NSNumber.class] ||
            name.length == 0 || name.length >= EU4_NAME_CAP ||
            unit.unsignedIntValue > EU4_METAL_MAX_LOCATION ||
            index.unsignedIntValue > EU4_METAL_MAX_LOCATION) {
            release_program(program);
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is invalid");
        }
        Eu4MetalSamplerBinding *binding =
            &program->samplers[program->sampler_count++];
        snprintf(binding->name, sizeof(binding->name), "%s", name.UTF8String);
        binding->unit = unit.unsignedIntValue;
        binding->index = index.unsignedIntValue;
    }
    return EU4_OK;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    return replay(workload, NULL, out_dir, identity, reason, reason_size);
}

Eu4Status eu4_replay_metal_program(const Eu4Workload *workload,
                                   const char *program_path, const char *out_dir,
                                   Eu4MetalIdentity *identity, char *reason,
                                   size_t reason_size) {
    if (program_path == NULL || program_path[0] == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no program artifact was supplied");
    }
    Eu4MetalProgram program;
    Eu4Status status = load_program(program_path, &program, reason, reason_size);
    if (status != EU4_OK) return status;
    status = replay(workload, &program, out_dir, identity, reason, reason_size);
    release_program(&program);
    return status;
}
