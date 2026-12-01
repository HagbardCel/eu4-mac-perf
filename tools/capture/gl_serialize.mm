/* Project one observed phase into the retained record. */

#import <Foundation/Foundation.h>

#include <CommonCrypto/CommonDigest.h>
#include <stdint.h>

#include "capture/gl_serialize.h"

static NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static NSString *digest(Eu4Bytes bytes) {
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes.data, (CC_LONG)bytes.size, hash);
    NSMutableString *text = [NSMutableString stringWithCapacity:64];
    for (size_t i = 0; i < sizeof(hash); i++) [text appendFormat:@"%02x", hash[i]];
    return text;
}

static NSArray *numbers(const int32_t *values, size_t count) {
    NSMutableArray *array = [NSMutableArray arrayWithCapacity:count];
    for (size_t i = 0; i < count; i++) [array addObject:@(values[i])];
    return array;
}

static NSDictionary *state_record(const Eu4State *state) {
    return @{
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
    };
}

static NSDictionary *texture_record(const Eu4Workload *workload,
                                    const Eu4TextureBinding *binding) {
    const Eu4Texture *texture = &workload->textures[binding->texture_index];
    const Eu4TextureLevel *level = &texture->levels[0];
    const Eu4SamplerState *sampler = &binding->sampler;
    NSMutableArray *levels = [NSMutableArray arrayWithCapacity:texture->level_count];
    for (size_t i = 0; i < texture->level_count; i++) {
        const Eu4TextureLevel *item = &texture->levels[i];
        [levels addObject:@{
            @"level": @(item->level), @"width": @(item->width),
            @"height": @(item->height),
            @"internal_format": @(item->internal_format),
            @"layout": @(item->layout), @"row_stride": @(item->row_stride),
            @"sha256": digest(item->data)}];
    }
    return @{
        @"unit": @(binding->unit),
        @"texture_index": @(binding->texture_index),
        @"target": @(texture->target),
        @"base_level": @(texture->base_level),
        @"max_level": @(texture->max_level),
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
        @"levels": levels,
        @"width": @(level->width),
        @"height": @(level->height),
        @"format": @(level->internal_format),
        @"sha256": digest(level->data),
    };
}

NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation) {
    return @{
        @"vendor": text(observation->vendor),
        @"renderer": text(observation->renderer),
        @"version": text(observation->version),
        @"profile": @(observation->context_profile),
    };
}

NSDictionary *eu4_gl_phase_record(const Eu4GlObservation *observation, int phase,
                                  NSString *label, unsigned transition,
                                  uint32_t index_type, int submitted) {
    const Eu4Workload *workload = &observation->state[phase];
    const Eu4GlContinuity *witness = &observation->continuity[phase];
    const Eu4State *state = &workload->state;

    NSMutableDictionary *uniforms = [NSMutableDictionary dictionary];
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        uniforms[text(uniform->name)] = @{
            @"components": @(uniform->rows),
            @"elements": @(uniform->elements),
            @"sha256": digest(uniform->data),
        };
    }
    NSMutableDictionary *textures_by_unit = [NSMutableDictionary dictionary];
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        NSDictionary *texture = texture_record(workload, binding);
        textures_by_unit[@(binding->unit)] = texture;
        const Eu4SamplerState *sampler = &binding->sampler;
        NSArray *legacy = @[
            @(sampler->min_filter), @(sampler->mag_filter),
            @(sampler->wrap_s), @(sampler->wrap_t),
            @(workload->textures[binding->texture_index].base_level),
            @(workload->textures[binding->texture_index].max_level),
            @(sampler->compare_mode), @(sampler->compare_func),
            @(sampler->min_lod), @(sampler->max_lod),
            @(sampler->lod_bias), @(sampler->anisotropy),
        ];
        for (size_t j = 0; j < workload->sampler_count; j++) {
            const Eu4SamplerBinding *name = &workload->samplers[j];
            if (name->unit != binding->unit) continue;
            uniforms[text(name->name)] = @{
                @"unit": @(binding->unit),
                @"format": texture[@"format"],
                @"width": texture[@"width"],
                @"height": texture[@"height"],
                @"sha256": texture[@"sha256"],
                @"sampler": legacy,
            };
        }
    }

    NSMutableDictionary *attributes = [NSMutableDictionary dictionary];
    NSMutableArray *texture_list = [NSMutableArray array];
    NSMutableArray *uniform_list = [NSMutableArray array];
    NSMutableDictionary *interpretation = [NSMutableDictionary dictionary];
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *attribute = &workload->attributes[i];
        if (!attribute->enabled) continue;
        const Eu4Bytes bytes = workload->buffers[attribute->buffer_index].bytes;
        attributes[text(attribute->name)] = @{
            @"location": @(attribute->location),
            @"enabled": @1,
            @"components": @(attribute->components),
            @"type": @(attribute->gl_type),
            @"stride": @(attribute->stride),
            @"normalized": @(attribute->normalized ? 1 : 0),
            @"offset": @(attribute->offset),
            @"sha256": digest(bytes),
            @"buffer": @(attribute->buffer_index + 1),
        };
        interpretation[text(attribute->name)] =
            @{@"integer": @(attribute->integer), @"divisor": @(attribute->divisor)};
    }
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        [uniform_list addObject:@{
            @"name": text(uniform->name), @"scalar": @(uniform->scalar),
            @"rows": @(uniform->rows), @"columns": @(uniform->columns),
            @"elements": @(uniform->elements),
        }];
    }
    for (NSNumber *unit in textures_by_unit) {
        [texture_list addObject:textures_by_unit[unit]];
    }

    NSMutableDictionary *record = [@{
        @"phase": label,
        @"transition": @(transition),
        @"mode": @(observation->draw.mode),
        @"first": @(observation->draw.first),
        @"count": @(observation->draw.count),
        @"index_type": @(index_type),
        @"submitted": @(submitted),
        @"gl_error": @0,
        @"framebuffer_status": @(witness->framebuffer_status),
        @"draw_framebuffer": @(witness->draw_framebuffer),
        @"read_framebuffer": @(witness->read_framebuffer),
        @"draw_buffer": @(witness->draw_buffer),
        @"read_buffer": @(witness->read_buffer),
        @"viewport": numbers(state->viewport, 4),
        @"scissor": numbers(state->scissor_box, 4),
        @"scissor_enabled": @(state->scissor ? 1 : 0),
        @"blend": @(state->blend ? 1 : 0),
        @"depth_test": @(state->depth_test ? 1 : 0),
        @"stencil_test": @(state->stencil_test ? 1 : 0),
        @"cull": @(state->cull ? 1 : 0),
        @"dither": @(state->dither ? 1 : 0),
        @"color_mask": @[@(state->color_mask[0]), @(state->color_mask[1]),
                         @(state->color_mask[2]), @(state->color_mask[3])],
        @"linked": @1,
        @"active_attributes": @(workload->attribute_count),
        @"active_uniforms": @(workload->uniform_count + workload->sampler_count),
        @"shader_sha256": @{
            @"vertex": text(workload->program.vertex_identity),
            @"pixel": text(workload->program.fragment_identity),
        },
        @"cull_mode": @(state->cull_mode),
        @"front_face": @(state->front_face),
        @"polygon_mode": @[@(state->polygon_mode_front),
                           @(state->polygon_mode_back)],
        @"polygon_offset": @(state->polygon_offset_fill ? 1 : 0),
        @"logic_enabled": @(state->logic_op ? 1 : 0),
        @"logic_mode": @(state->logic_mode),
        @"multisample": @(state->multisample ? 1 : 0),
        @"framebuffer_srgb": @(state->framebuffer_srgb ? 1 : 0),
        @"alpha_test": @(state->alpha_test ? 1 : 0),
        @"attachments": @{
            @"color_type": @(witness->attachment_type),
            @"color_level": @(witness->attachment_level),
            @"depth_type": @(witness->depth_type),
            @"stencil_type": @(witness->stencil_type),
            @"format": @(witness->internal_format),
            @"width": @(witness->width),
            @"height": @(witness->height),
            @"samples": @(witness->samples),
        },
        @"uniforms": uniforms,
        @"attributes": attributes,
        @"state": state_record(state),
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
        @"textures": texture_list,
        @"uniform_descriptors": uniform_list,
        @"attribute_interpretation": interpretation,
        @"draw_full": @{
            @"indexed": @(workload->draw.indexed),
            @"index_buffer": @(workload->draw.index_buffer),
            @"index_offset": @(workload->draw.index_offset),
            @"base_vertex": @(workload->draw.base_vertex),
            @"instance_count": @(workload->draw.instance_count),
        },
    } mutableCopy];
    return record;
}
