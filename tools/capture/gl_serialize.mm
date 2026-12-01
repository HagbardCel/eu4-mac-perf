/* Project one observed phase into the retained record.
 *
 * The observation stores the canonical typed workload once. Qualification
 * consumes the established row fields; capture additionally consumes the
 * canonical raster state and target precision, which are emitted as additional
 * top-level fields rather than a second object model.
 */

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

NSDictionary *eu4_gl_phase_record(const Eu4GlObservation *observation, int phase,
                                  NSString *label, unsigned transition,
                                  uint32_t index_type, int submitted) {
    const Eu4Workload *workload = &observation->state[phase];
    const Eu4GlContinuity *witness = &observation->continuity[phase];
    const Eu4State *state = &workload->state;

    NSMutableDictionary *uniforms = [NSMutableDictionary dictionary];
    NSMutableArray *bindings = [NSMutableArray array];
    NSMutableArray *texture_resources = [NSMutableArray array];
    NSMutableDictionary *buffer_sizes = [NSMutableDictionary dictionary];
    for (size_t i = 0; i < workload->buffer_count; i++) {
        buffer_sizes[@(i).stringValue] = @(workload->buffers[i].bytes.size);
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        const Eu4TextureLevel *level = &texture->levels[0];
        [texture_resources addObject:@{
            @"index": @(i), @"target": @(texture->target),
            @"base_level": @(texture->base_level),
            @"max_level": @(texture->max_level),
            @"level": @0, @"width": @(level->width),
            @"height": @(level->height),
            @"internal_format": @(level->internal_format),
            @"row_stride": @(level->row_stride),
            @"sha256": digest(level->data)}];
    }
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        const Eu4SamplerState *sampler = &binding->sampler;
        const Eu4Texture *texture = &workload->textures[binding->texture_index];
        const Eu4TextureLevel *level = &texture->levels[0];
        NSArray *legacy = @[@(sampler->min_filter), @(sampler->mag_filter),
                            @(sampler->wrap_s), @(sampler->wrap_t),
                            @(texture->base_level), @(texture->max_level),
                            @(sampler->compare_mode), @(sampler->compare_func),
                            @(sampler->min_lod), @(sampler->max_lod),
                            @(sampler->lod_bias), @(sampler->anisotropy)];
        [bindings addObject:@{
            @"unit": @(binding->unit),
            @"texture_index": @(binding->texture_index),
            @"sampler": @{
                @"min_filter": @(sampler->min_filter),
                @"mag_filter": @(sampler->mag_filter),
                @"wrap_s": @(sampler->wrap_s), @"wrap_t": @(sampler->wrap_t),
                @"wrap_r": @(sampler->wrap_r),
                @"min_lod": @(sampler->min_lod), @"max_lod": @(sampler->max_lod),
                @"lod_bias": @(sampler->lod_bias),
                @"compare_mode": @(sampler->compare_mode),
                @"compare_func": @(sampler->compare_func),
                @"anisotropy": @(sampler->anisotropy)}}];
        for (size_t j = 0; j < workload->sampler_count; j++) {
            const Eu4SamplerBinding *name = &workload->samplers[j];
            if (name->unit != binding->unit) continue;
            uniforms[text(name->name)] = @{
                @"unit": @(binding->unit), @"format": @(level->internal_format),
                @"width": @(level->width), @"height": @(level->height),
                @"sha256": digest(level->data), @"sampler": legacy};
        }
    }
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        uniforms[text(uniform->name)] = @{
            @"components": @(uniform->rows), @"elements": @(uniform->elements),
            @"sha256": digest(uniform->data)};
    }
    NSMutableDictionary *attributes = [NSMutableDictionary dictionary];
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *attribute = &workload->attributes[i];
        if (!attribute->enabled) continue;
        attributes[text(attribute->name)] = @{
            @"location": @(attribute->location), @"enabled": @1,
            @"components": @(attribute->components), @"type": @(attribute->gl_type),
            @"stride": @(attribute->stride), @"normalized": @(attribute->normalized),
            @"offset": @(attribute->offset),
            @"sha256": digest(workload->buffers[attribute->buffer_index].bytes),
            @"buffer": @(attribute->buffer_index + 1)};
    }
    NSMutableDictionary *record = [@{
        @"phase": label, @"transition": @(transition),
        @"mode": @(observation->draw.mode), @"first": @(observation->draw.first),
        @"count": @(observation->draw.count), @"index_type": @(index_type),
        @"submitted": @(submitted), @"gl_error": @0,
        @"framebuffer_status": @(witness->framebuffer_status),
        @"draw_buffer": @(witness->draw_buffer),
        @"read_buffer": @(witness->read_buffer),
        @"viewport": numbers(state->viewport, 4),
        @"scissor": numbers(state->scissor_box, 4),
        @"scissor_enabled": @(state->scissor ? 1 : 0),
        @"blend": @(state->blend ? 1 : 0),
        @"depth_test": @(state->depth_test ? 1 : 0),
        @"stencil_test": @(state->stencil_test ? 1 : 0),
        @"cull": @(state->cull ? 1 : 0), @"dither": @(state->dither ? 1 : 0),
        @"color_mask": @[@(state->color_mask[0]), @(state->color_mask[1]),
                         @(state->color_mask[2]), @(state->color_mask[3])],
        @"linked": @1,
        @"active_attributes": @(workload->attribute_count),
        @"active_uniforms": @(workload->uniform_count + workload->sampler_count),
        @"shader_sha256": @{@"vertex": text(workload->program.vertex_identity),
                            @"pixel": text(workload->program.fragment_identity)},
        @"cull_mode": @(state->cull_mode), @"front_face": @(state->front_face),
        @"polygon_mode": @[@(state->polygon_mode_front),
                           @(state->polygon_mode_back)],
        @"polygon_offset": @(state->polygon_offset_fill ? 1 : 0),
        @"logic_enabled": @(state->logic_op ? 1 : 0),
        @"logic_mode": @(state->logic_mode),
        @"multisample": @(state->multisample ? 1 : 0),
        @"framebuffer_srgb": @(state->framebuffer_srgb ? 1 : 0),
        @"alpha_test": @(state->alpha_test ? 1 : 0),
        @"blend_src_rgb": @(state->blend_src_rgb),
        @"blend_dst_rgb": @(state->blend_dst_rgb),
        @"blend_src_alpha": @(state->blend_src_alpha),
        @"blend_dst_alpha": @(state->blend_dst_alpha),
        @"blend_eq_rgb": @(state->blend_eq_rgb),
        @"blend_eq_alpha": @(state->blend_eq_alpha),
        @"depth_func": @(state->depth_func), @"depth_write": @(state->depth_write),
        @"depth_range": @[@(state->depth_range[0]), @(state->depth_range[1])],
        @"stencil_func": @(state->stencil_func), @"stencil_ref": @(state->stencil_ref),
        @"stencil_value_mask": @(state->stencil_value_mask),
        @"stencil_fail": @(state->stencil_fail),
        @"stencil_zfail": @(state->stencil_zfail),
        @"stencil_zpass": @(state->stencil_zpass),
        @"stencil_write_mask": @(state->stencil_write_mask),
        @"polygon_offset_factor": @(state->polygon_offset_factor),
        @"polygon_offset_units": @(state->polygon_offset_units),
        @"alpha_func": @(state->alpha_func), @"alpha_ref": @(state->alpha_ref),
        @"color_bits": @[@(workload->target.color_bits[0]),
                         @(workload->target.color_bits[1]),
                         @(workload->target.color_bits[2]),
                         @(workload->target.color_bits[3])],
        @"buffer_sizes": buffer_sizes,
        @"texture_resources": texture_resources,
        @"texture_bindings": bindings,
        @"attachments": @{
            @"color_type": @(witness->attachment_type),
            @"color_level": @(witness->attachment_level),
            @"depth_type": @(witness->depth_type),
            @"stencil_type": @(witness->stencil_type),
            @"format": @(witness->internal_format),
            @"width": @(witness->width), @"height": @(witness->height),
            @"samples": @(witness->samples)},
        @"uniforms": uniforms, @"attributes": attributes,
    } mutableCopy];
    /* Native object numbers are process-local witnesses. Qualification rows
     * omit them so an omission control in a separate process can be compared;
     * a capture transaction retains them for its own continuity check. */
    if (observation->scope == EU4_GL_SCOPE_CAPTURE) {
        record[@"draw_framebuffer"] = @(witness->draw_framebuffer);
        record[@"read_framebuffer"] = @(witness->read_framebuffer);
        record[@"continuity"] = eu4_gl_continuity_record(observation, phase);
    }
    return record;
}
