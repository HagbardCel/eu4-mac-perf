/* Project one observed phase into the canonical acquisition record. */

#import <Foundation/Foundation.h>

#include <CommonCrypto/CommonDigest.h>

#include "capture/gl_serialize.h"

static NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static NSString *digest(Eu4Bytes bytes) {
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes.data, (CC_LONG)bytes.size, hash);
    NSMutableString *value = [NSMutableString stringWithCapacity:64];
    for (size_t i = 0; i < sizeof(hash); i++) [value appendFormat:@"%02x", hash[i]];
    return value;
}

static NSArray *numbers(const int32_t *values, size_t count) {
    NSMutableArray *array = [NSMutableArray arrayWithCapacity:count];
    for (size_t i = 0; i < count; i++) [array addObject:@(values[i])];
    return array;
}

NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation) {
    return @{@"vendor": text(observation->vendor),
             @"renderer": text(observation->renderer),
             @"version": text(observation->version),
             @"profile": @(observation->context_profile)};
}

NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase) {
    const Eu4GlContinuity *witness = &observation->continuity[phase];
    return @{
        @"phase": phase == 0 ? @"before" : @"after",
        @"context": [NSString stringWithFormat:@"0x%llx",
                     (unsigned long long)(uintptr_t)witness->context],
        @"draw_framebuffer": @(witness->draw_framebuffer),
        @"read_framebuffer": @(witness->read_framebuffer),
        @"draw_buffer": @(witness->draw_buffer),
        @"read_buffer": @(witness->read_buffer),
        @"attachment_type": @(witness->attachment_type),
        @"attachment_level": @(witness->attachment_level),
        @"attachment_name": @(witness->attachment_name),
        @"format": @(witness->internal_format),
        @"width": @(witness->width),
        @"height": @(witness->height),
        @"samples": @(witness->samples),
        @"depth_type": @(witness->depth_type),
        @"stencil_type": @(witness->stencil_type),
        @"framebuffer_status": @(witness->framebuffer_status),
    };
}

static void add_resource(NSMutableDictionary *table, NSMutableArray *list,
                         NSString *identity, Eu4Bytes bytes, NSString *known) {
    NSString *sha = known != nil ? known : digest(bytes);
    table[identity] = @{@"bytes": @(bytes.size), @"sha256": sha};
    if (list != nil) {
        [list addObject:@{
            @"id": identity,
            @"bytes": @(bytes.size),
            @"sha256": sha,
            @"data": [NSData dataWithBytesNoCopy:(void *)bytes.data
                                          length:bytes.size
                                    freeWhenDone:NO],
        }];
    }
}

NSDictionary *eu4_gl_phase_record(const Eu4GlObservation *observation, int phase,
                                  NSString *label, unsigned transition,
                                  uint32_t index_type, int submitted,
                                  NSMutableArray *resources) {
    const Eu4Workload *workload = &observation->state[phase];
    const Eu4State *state = &workload->state;
    NSMutableDictionary *table = [NSMutableDictionary dictionary];
    NSMutableDictionary *attributes = [NSMutableDictionary dictionary];
    NSMutableDictionary *uniforms = [NSMutableDictionary dictionary];
    NSMutableDictionary *textures = [NSMutableDictionary dictionary];
    NSMutableDictionary *bindings = [NSMutableDictionary dictionary];
    NSMutableDictionary *samplers = [NSMutableDictionary dictionary];

    add_resource(table, resources, @"shader-vertex", workload->program.vertex,
                 text(workload->program.vertex_identity));
    add_resource(table, resources, @"shader-fragment", workload->program.fragment,
                 text(workload->program.fragment_identity));
    for (size_t i = 0; i < workload->buffer_count; i++) {
        NSString *identity = [NSString stringWithFormat:@"buffer-%zu", i];
        add_resource(table, resources, identity, workload->buffers[i].bytes, nil);
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        const Eu4TextureLevel *level = &texture->levels[0];
        NSString *identity = [NSString stringWithFormat:@"texture-%zu", i];
        add_resource(table, resources, identity, level->data, nil);
        textures[identity] = @{
            @"target": @(texture->target),
            @"base_level": @(texture->base_level),
            @"max_level": @(texture->max_level),
            @"level": @(level->level),
            @"width": @(level->width),
            @"height": @(level->height),
            @"internal_format": @(level->internal_format),
            @"layout": @(level->layout),
            @"row_stride": @(level->row_stride),
        };
    }
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        NSString *identity = [NSString stringWithFormat:@"uniform-%zu", i];
        add_resource(table, resources, identity, uniform->data, nil);
        uniforms[text(uniform->name)] = @{
            @"components": @(uniform->rows),
            @"elements": @(uniform->elements),
            @"resource": identity,
        };
    }
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *attribute = &workload->attributes[i];
        if (!attribute->enabled) continue;
        attributes[text(attribute->name)] = @{
            @"buffer": [NSString stringWithFormat:@"buffer-%u",
                        attribute->buffer_index],
            @"location": @(attribute->location),
            @"enabled": @1,
            @"components": @(attribute->components),
            @"gl_type": @(attribute->gl_type),
            @"stride": @(attribute->stride),
            @"offset": @(attribute->offset),
            @"normalized": @(attribute->normalized ? 1 : 0),
            @"integer": @(attribute->integer ? 1 : 0),
            @"divisor": @(attribute->divisor),
        };
    }
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        const Eu4SamplerState *sampler = &binding->sampler;
        bindings[@(binding->unit).stringValue] = @{
            @"texture": [NSString stringWithFormat:@"texture-%u",
                         binding->texture_index],
            @"sampler": @{
                @"min_filter": @(sampler->min_filter),
                @"mag_filter": @(sampler->mag_filter),
                @"wrap_s": @(sampler->wrap_s),
                @"wrap_t": @(sampler->wrap_t),
                @"wrap_r": @(sampler->wrap_r),
                @"min_lod": @(sampler->min_lod),
                @"max_lod": @(sampler->max_lod),
                @"lod_bias": @(sampler->lod_bias),
                @"compare_mode": @(sampler->compare_mode),
                @"compare_func": @(sampler->compare_func),
                @"anisotropy": @(sampler->anisotropy),
            },
        };
    }
    for (size_t i = 0; i < workload->sampler_count; i++) {
        samplers[text(workload->samplers[i].name)] = @(workload->samplers[i].unit);
    }
    return @{
        @"phase": label,
        @"transition": @(transition),
        @"submitted": @(submitted),
        @"gl_error": @0,
        @"linked": @1,
        @"draw": @{
            @"mode": @(workload->draw.mode),
            @"first": @(workload->draw.first),
            @"count": @(workload->draw.count),
            @"index_type": @(index_type),
            @"indexed": @(workload->draw.indexed),
            @"index_buffer": @(workload->draw.index_buffer),
            @"index_offset": @(workload->draw.index_offset),
            @"base_vertex": @(workload->draw.base_vertex),
            @"instance_count": @(workload->draw.instance_count),
        },
        @"state": @{
            @"blend": @(state->blend),
            @"blend_src_rgb": @(state->blend_src_rgb),
            @"blend_dst_rgb": @(state->blend_dst_rgb),
            @"blend_src_alpha": @(state->blend_src_alpha),
            @"blend_dst_alpha": @(state->blend_dst_alpha),
            @"blend_eq_rgb": @(state->blend_eq_rgb),
            @"blend_eq_alpha": @(state->blend_eq_alpha),
            @"color_mask": @[@(state->color_mask[0]), @(state->color_mask[1]),
                             @(state->color_mask[2]), @(state->color_mask[3])],
            @"depth_test": @(state->depth_test),
            @"depth_func": @(state->depth_func),
            @"depth_write": @(state->depth_write),
            @"depth_range": @[@(state->depth_range[0]), @(state->depth_range[1])],
            @"stencil_test": @(state->stencil_test),
            @"stencil_func": @(state->stencil_func),
            @"stencil_ref": @(state->stencil_ref),
            @"stencil_value_mask": @(state->stencil_value_mask),
            @"stencil_fail": @(state->stencil_fail),
            @"stencil_zfail": @(state->stencil_zfail),
            @"stencil_zpass": @(state->stencil_zpass),
            @"stencil_write_mask": @(state->stencil_write_mask),
            @"cull": @(state->cull),
            @"cull_mode": @(state->cull_mode),
            @"front_face": @(state->front_face),
            @"polygon_mode": @[@(state->polygon_mode_front),
                               @(state->polygon_mode_back)],
            @"polygon_offset_fill": @(state->polygon_offset_fill),
            @"polygon_offset_factor": @(state->polygon_offset_factor),
            @"polygon_offset_units": @(state->polygon_offset_units),
            @"alpha_test": @(state->alpha_test),
            @"alpha_func": @(state->alpha_func),
            @"alpha_ref": @(state->alpha_ref),
            @"scissor": @(state->scissor),
            @"scissor_box": numbers(state->scissor_box, 4),
            @"viewport": numbers(state->viewport, 4),
            @"dither": @(state->dither),
            @"multisample": @(state->multisample),
            @"framebuffer_srgb": @(state->framebuffer_srgb),
            @"logic_op": @(state->logic_op),
            @"logic_mode": @(state->logic_mode),
        },
        @"target": @{
            @"width": @(workload->target.width),
            @"height": @(workload->target.height),
            @"internal_format": @(workload->target.internal_format),
            @"samples": @(workload->target.samples),
            @"srgb": @(workload->target.srgb),
            @"color_bits": @[@(workload->target.color_bits[0]),
                             @(workload->target.color_bits[1]),
                             @(workload->target.color_bits[2]),
                             @(workload->target.color_bits[3])],
        },
        @"counts": @{
            @"attributes": @(workload->attribute_count),
            @"uniforms": @(workload->uniform_count + workload->sampler_count),
        },
        @"attributes": attributes,
        @"uniforms": uniforms,
        @"samplers": samplers,
        @"textures": textures,
        @"texture_bindings": bindings,
        @"resources": table,
        @"continuity": eu4_gl_continuity_record(observation, phase),
    };
}
