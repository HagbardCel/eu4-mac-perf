/* Metal execution adapter shared by development replay and qualification.
 * The backend receives a typed program description and never reads files. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <vector>

#include "draw_semantics.h"
#include "metal/backend.h"
#include "adapter.h"
#include "adapter_io.h"
#include "adapter_metal_common.h"
#include "sha256.h"
#include "workload_io.h"

struct Eu4MetalProgramTable {
    __strong NSMutableArray *retained = nil;
    std::vector<Eu4MetalProgram> storage;
    std::vector<const Eu4MetalProgram *> ptrs;
};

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
        status = eu4_metal_load_program_document(artifact_directory,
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

Eu4Status eu4_metal_open_queue(Eu4MetalIdentity *identity,
                               id<MTLDevice> *device_out,
                               id<MTLCommandQueue> *queue_out, char *reason,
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
    *device_out = device;
    *queue_out = queue;
    return EU4_OK;
}

static Eu4Status encode_target_blit(id<MTLDevice> device,
                                    id<MTLCommandBuffer> command,
                                    id<MTLTexture> texture, uint32_t width,
                                    uint32_t height, id<MTLBuffer> *buffer_out,
                                    char *reason, size_t reason_size) {
    if (texture == nil || texture.textureType != MTLTextureType2D ||
        texture.pixelFormat != MTLPixelFormatBGRA8Unorm ||
        texture.sampleCount != 1 || texture.width != width ||
        texture.height != height) {
        snprintf(reason, reason_size,
                 "the selected observation target is not a readable "
                 "single-sample BGRA8 2D attachment");
        return EU4_UNSUPPORTED;
    }
    NSUInteger row_bytes = (NSUInteger)width * 4u;
    NSUInteger length = row_bytes * height;
    id<MTLBuffer> buffer = [device newBufferWithLength:length
                                               options:MTLResourceStorageModeShared];
    if (buffer == nil) {
        snprintf(reason, reason_size, "out of memory for an observation buffer");
        return EU4_EXECUTION_ERROR;
    }
    id<MTLBlitCommandEncoder> blit = [command blitCommandEncoder];
    if (blit == nil) {
        snprintf(reason, reason_size, "cannot encode an observation blit");
        return EU4_EXECUTION_ERROR;
    }
    [blit copyFromTexture:texture
               sourceSlice:0
               sourceLevel:0
              sourceOrigin:MTLOriginMake(0, 0, 0)
                sourceSize:MTLSizeMake(width, height, 1)
                  toBuffer:buffer
         destinationOffset:0
    destinationBytesPerRow:row_bytes
   destinationBytesPerImage:length];
    [blit endEncoding];
    *buffer_out = buffer;
    return EU4_OK;
}

static Eu4Status readback_shared_target(id<MTLTexture> output_texture,
                                        uint32_t width, uint32_t height,
                                        const char *out_dir,
                                        const char *filename, char *reason,
                                        size_t reason_size) {
    return eu4_metal_readback_target(output_texture, width, height, out_dir,
                                     filename, NULL, reason, reason_size);
}

Eu4Status eu4_metal_submit_and_read(
    Eu4MetalResources *resources, id<MTLCommandBuffer> command, uint32_t target,
    uint32_t width, uint32_t height, const char *out_dir, const char *filename,
    uint32_t *submissions, char *reason, size_t reason_size) {
    return eu4_metal_submit_and_read_digest(
        resources, command, target, width, height, out_dir, filename, NULL,
        submissions, reason, reason_size);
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
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    status = eu4_metal_open_queue(identity, &device, &queue, reason,
                                  reason_size);
    if (status != EU4_OK) return status;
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
                status = eu4_metal_submit_command(command, reason, reason_size);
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
            } else {
                status = metal_execute_operation(resources, i, command, reason,
                                                 reason_size);
            }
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
                id<MTLBuffer> buffer = nil;
                status = encode_target_blit(device, command, texture,
                                            target->width, target->height,
                                            &buffer, reason, reason_size);
                if (status != EU4_OK) break;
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
            status = eu4_metal_submit_command(command, reason, reason_size);
            if (status == EU4_OK) submissions++;
        }
    }
    if (status == EU4_OK) {
        status = readback_shared_target(output_texture, output->width,
                                        output->height, out_dir, "result.bgra",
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

Eu4Status eu4_metal_load_programs(const char *program_path,
                                  size_t program_count, size_t uniform_bound,
                                  Eu4MetalProgramTable **out,
                                  const Eu4MetalProgram *const **table,
                                  size_t *table_count, char *reason,
                                  size_t reason_size) {
    if (out != NULL) *out = NULL;
    if (table != NULL) *table = NULL;
    if (table_count != NULL) *table_count = 0;
    if (out == NULL || table == NULL || table_count == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "missing program loader output pointer");
    }
    Eu4MetalProgramTable *holder = new Eu4MetalProgramTable();
    holder->retained = [NSMutableArray array];
    holder->storage.resize(program_count);
    holder->ptrs.assign(program_count, nullptr);
    if (holder->retained == nil) {
        delete holder;
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory for the program table");
    }
    for (size_t i = 0; i < program_count; i++) {
        memset(&holder->storage[i], 0, sizeof(holder->storage[i]));
        holder->storage[i].constants_binding = EU4_METAL_NO_BINDING;
        holder->storage[i].uniform_binding = EU4_METAL_NO_BINDING;
    }
    if (program_path != NULL && program_path[0] != 0) {
        Eu4Status status = load_program_index(
            absolute_path(program_path), program_count, uniform_bound,
            holder->storage.data(), holder->retained, reason, reason_size);
        if (status != EU4_OK) {
            delete holder;
            return status;
        }
        for (size_t i = 0; i < program_count; i++) {
            if (holder->storage[i].vertex.data != NULL) {
                holder->ptrs[i] = &holder->storage[i];
            }
        }
    }
    *out = holder;
    *table = holder->ptrs.data();
    *table_count = holder->ptrs.size();
    return EU4_OK;
}

void eu4_metal_release_programs(Eu4MetalProgramTable *table) {
    delete table;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *program_path,
                           bool omit, const char *out_dir,
                           const Eu4ObservationSchedule *observations,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    if (identity != NULL) memset(identity, 0, sizeof(*identity));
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
    Eu4MetalProgramTable *holder = NULL;
    const Eu4MetalProgram *const *table = NULL;
    size_t program_count = 0;
    Eu4Status status = eu4_metal_load_programs(
        program_path, workload->program_count, uniform_bound(workload), &holder,
        &table, &program_count, reason, reason_size);
    if (status != EU4_OK) return status;
    status = replay(workload, table, program_count, omit, out_dir, observations,
                    identity, reason, reason_size);
    eu4_metal_release_programs(holder);
    return status;
}

Eu4Status eu4_replay_metal_incremental(
    const Eu4Workload *workload, const char *program_path, uint32_t draw_limit,
    const char *out_dir, Eu4MetalIdentity *identity, uint32_t *encoded_draws,
    char *reason, size_t reason_size) {
    if (identity != NULL) memset(identity, 0, sizeof(*identity));
    if (encoded_draws != NULL) *encoded_draws = 0;
    if (workload == NULL || out_dir == NULL ||
        (draw_limit != 0u && draw_limit != UINT32_MAX)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "invalid incremental replay argument");
    }
    Eu4Status status = eu4_workload_validate(workload, reason, reason_size);
    if (status != EU4_OK) return status;

    if (workload->operation_count != 1 || workload->operations == NULL ||
        workload->operations[0].kind != EU4_OP_DRAW) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "incremental Metal replay expects one draw operation");
    }
    if (workload->target_count != 1 || workload->output_target != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "incremental Metal replay requires a single output target");
    }
    const Eu4Target *target0 = &workload->targets[0];
    if (target0->color_texture >= 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "render-target texture aliases are outside narrow "
                          "incremental scope");
    }
    if (target0->initialization != EU4_ATTACHMENT_SEED ||
        target0->initial_layout != EU4_LAYOUT_BGRA8 || target0->samples != 1 ||
        target0->srgb || target0->internal_format != 0x8058u ||
        target0->color_bits[0] != 8 || target0->color_bits[1] != 8 ||
        target0->color_bits[2] != 8 || target0->color_bits[3] != 8 ||
        target0->depth_bits != 0 || target0->stencil_bits != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "incremental replay requires a seeded single-sample "
                          "linear RGBA8 target without depth or stencil");
    }
    const Eu4DrawOperation *draw = &workload->operations[0].value.draw;
    if (draw->target != 0 || draw->program != 0 || draw->draw.indexed ||
        draw->draw.instance_count != 1 || workload->program_count != 1 ||
        workload->buffer_count != 1 || workload->texture_count != 1 ||
        draw->attribute_count != 1 || draw->attributes == NULL ||
        !draw->attributes[0].enabled || draw->attributes[0].constant ||
        draw->attributes[0].integer || draw->attributes[0].divisor != 0 ||
        draw->attributes[0].stride <= 0 ||
        draw->attributes[0].buffer_index != 0 || draw->uniform_count != 1 ||
        draw->uniforms == NULL ||
        draw->uniforms[0].scalar != EU4_UNIFORM_FLOAT ||
        draw->uniforms[0].rows == 0 || draw->uniforms[0].rows > 4 ||
        draw->uniforms[0].columns != 1 || draw->sampler_count != 1 ||
        draw->samplers == NULL || draw->samplers[0].unit != 0 ||
        draw->texture_binding_count != 1 || draw->texture_bindings == NULL ||
        draw->texture_bindings[0].unit != 0 ||
        draw->texture_bindings[0].texture_index != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "draw outside narrow incremental replay scope");
    }

    const Eu4Texture *tex0 = &workload->textures[0];
    if (tex0->target != 0x0DE1u || tex0->base_level != 0 ||
        tex0->max_level < tex0->base_level || tex0->level_count != 1 ||
        tex0->levels == NULL || tex0->levels[0].level != 0 ||
        tex0->levels[0].compressed ||
        tex0->levels[0].internal_format != 0x8058u ||
        tex0->levels[0].layout != EU4_LAYOUT_RGBA8 ||
        draw->texture_bindings[0].sampler.min_filter != 0x2600u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "sampled texture outside narrow incremental scope");
    }
    const Eu4TextureLevel *base_level = NULL;
    int32_t required_depth = -1;
    int32_t failed_level = 0;
    if (eu4_gfx_mip_chain(tex0, draw->texture_bindings[0].sampler.min_filter,
                          &base_level, &required_depth, &failed_level) !=
            EU4_MIP_CHAIN_OK ||
        required_depth != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "sampled texture mip chain is incompatible");
    }
    Eu4Texture projected_texture = *tex0;
    projected_texture.max_level = 0;

    Eu4Workload seed = {};
    seed.targets = workload->targets;
    seed.target_count = workload->target_count;
    seed.programs = workload->programs;
    seed.program_count = workload->program_count;
    seed.output_target = 0;

    Eu4MetalProgramTable *holder = NULL;
    const Eu4MetalProgram *const *table = NULL;
    size_t program_count = 0;
    status = eu4_metal_load_programs(
        program_path, workload->program_count, uniform_bound(workload), &holder,
        &table, &program_count, reason, reason_size);
    if (status != EU4_OK) return status;

    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    status = eu4_metal_open_queue(identity, &device, &queue, reason,
                                  reason_size);
    if (status != EU4_OK) {
        eu4_metal_release_programs(holder);
        return status;
    }

    Eu4MetalResources *resources = NULL;
    status = metal_prepare_incremental(device, &seed, table, program_count,
                                       &resources, reason, reason_size);
    uint32_t vb_index = EU4_NO_BUFFER;
    uint32_t tex_index = EU4_NO_TEXTURE_INDEX;
    if (status == EU4_OK) {
        status = metal_incremental_create_buffer(
            resources, workload->buffers[0].bytes, false, &vb_index, reason,
            reason_size);
    }
    if (status == EU4_OK && vb_index != 0) {
        status = set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                            "unexpected vertex buffer index %u", vb_index);
    }
    if (status == EU4_OK) {
        status = metal_incremental_create_texture(
            resources, &projected_texture, &tex_index, reason, reason_size);
    }
    if (status == EU4_OK && tex_index != 0) {
        status = set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                            "unexpected sampled texture index %u", tex_index);
    }

    id<MTLCommandBuffer> command = nil;
    id<MTLBuffer> restore_buffer = nil;
    uint32_t local_draws = 0;
    uint32_t submissions = 0;
    if (status == EU4_OK) {
        command = [queue commandBuffer];
        if (command == nil) {
            status = set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                "no Metal command buffer is available");
        }
    }
    if (status == EU4_OK) {
        id<MTLTexture> restore_texture = nil;
        status = metal_prepare_readback(resources, 0, command, &restore_texture,
                                        reason, reason_size);
        if (status == EU4_OK) {
            status = encode_target_blit(device, command, restore_texture,
                                        target0->width, target0->height,
                                        &restore_buffer, reason, reason_size);
        }
    }
    if (status == EU4_OK && draw_limit != 0u) {
        status = metal_incremental_execute(resources, &workload->operations[0],
                                           command, reason, reason_size);
        if (status == EU4_OK) local_draws = 1;
    }
    if (status == EU4_OK) {
        status = eu4_metal_submit_and_read(
            resources, command, 0, target0->width, target0->height, out_dir,
            "result.bgra", &submissions, reason, reason_size);
    }
    if (status == EU4_OK) {
        if (identity != NULL) identity->submissions = submissions;
        status = write_named(out_dir, "restore.bgra", restore_buffer.contents,
                             restore_buffer.length, reason, reason_size);
    }
    if (status == EU4_OK && encoded_draws != NULL) {
        *encoded_draws = local_draws;
    }
    metal_release(resources);
    eu4_metal_release_programs(holder);
    return status;
}
