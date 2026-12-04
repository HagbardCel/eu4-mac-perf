/* Project one observed phase into the canonical acquisition record. */

#import <Foundation/Foundation.h>

#include "capture/gl_serialize.h"
#include "sha256.h"

static NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static NSString *layout_name(Eu4Layout layout) {
    switch (layout) {
        case EU4_LAYOUT_RGBA8: return @"RGBA8";
        case EU4_LAYOUT_BGRA8: return @"BGRA8";
        default: return @"RGBA16F";
    }
}

static NSArray *numbers(const int32_t *values, size_t count) {
    NSMutableArray *array = [NSMutableArray arrayWithCapacity:count];
    for (size_t i = 0; i < count; i++) [array addObject:@(values[i])];
    return array;
}

NSDictionary *eu4_gl_native_record(const Eu4GlObservation *observation,
                                    int phase) {
    NSMutableArray *buffers = [NSMutableArray array];
    for (size_t i = 0; i < observation->native_buffer_counts[phase]; i++) {
        [buffers addObject:@(observation->native_buffers[phase][i])];
    }
    NSMutableArray *textures = [NSMutableArray array];
    for (size_t i = 0; i < observation->native_texture_counts[phase]; i++) {
        [textures addObject:@(observation->native_textures[phase][i])];
    }
    return @{@"buffers": buffers, @"textures": textures};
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

static BOOL retain_resource(NSMutableArray *table, NSMutableDictionary *payloads,
                            NSString *identity, NSString *path, Eu4Bytes bytes,
                            NSString *known) {
    char hex[65];
    if (known == nil && !eu4_sha256_bytes(bytes.data, bytes.size, hex)) return NO;
    [table addObject:@{@"id": identity, @"blob": path, @"bytes": @(bytes.size),
                       @"sha256": known ?: text(hex)}];
    if (payloads != nil)
        payloads[path] = [NSData dataWithBytesNoCopy:(void *)bytes.data length:bytes.size
                                      freeWhenDone:NO];
    return YES;
}

static NSString *resource_path(NSString *identity) {
    return [NSString stringWithFormat:@"blobs/%@.bin", identity];
}

static NSDictionary *raster_state(const Eu4State *s) {
    return @{
        @"blend": @{@"enabled": @(s->blend), @"src_rgb": @(s->blend_src_rgb),
                    @"dst_rgb": @(s->blend_dst_rgb), @"src_alpha": @(s->blend_src_alpha),
                    @"dst_alpha": @(s->blend_dst_alpha), @"eq_rgb": @(s->blend_eq_rgb),
                    @"eq_alpha": @(s->blend_eq_alpha)},
        @"color_mask": @[@(s->color_mask[0]), @(s->color_mask[1]),
                         @(s->color_mask[2]), @(s->color_mask[3])],
        @"depth": @{@"test": @(s->depth_test), @"func": @(s->depth_func),
                    @"write": @(s->depth_write)},
        @"stencil": @{@"test": @(s->stencil_test)},
        @"cull": @{@"enabled": @(s->cull)},
        @"scissor": @{@"enabled": @(s->scissor), @"box": numbers(s->scissor_box, 4)},
        @"viewport": numbers(s->viewport, 4),
        @"gl_state": @{
            @"depth": @{@"near": @(s->depth_range[0]), @"far": @(s->depth_range[1])},
            @"stencil": @{@"func": @(s->stencil_func), @"ref": @(s->stencil_ref),
                          @"value_mask": @(s->stencil_value_mask),
                          @"write_mask": @(s->stencil_write_mask), @"fail": @(s->stencil_fail),
                          @"zfail": @(s->stencil_zfail), @"zpass": @(s->stencil_zpass)},
            @"cull": @{@"mode": @(s->cull_mode), @"front": @(s->front_face)},
            @"polygon": @{@"mode": @[@(s->polygon_mode_front), @(s->polygon_mode_back)],
                          @"offset_fill": @(s->polygon_offset_fill),
                          @"offset_factor": @(s->polygon_offset_factor),
                          @"offset_units": @(s->polygon_offset_units)},
            @"alpha_test": @{@"enabled": @(s->alpha_test), @"func": @(s->alpha_func),
                             @"ref": @(s->alpha_ref)},
            @"logic_op": @{@"enabled": @(s->logic_op), @"mode": @(s->logic_mode)},
            @"dither": @(s->dither), @"multisample": @(s->multisample),
            @"framebuffer_srgb": @(s->framebuffer_srgb),
        },
    };
}

NSDictionary *eu4_gl_rendering_record(const Eu4GlObservation *observation, int phase,
                                       NSMutableDictionary *payloads) {
    const Eu4Workload *w = &observation->state[phase];
    const Eu4DrawOperation *draw_operation = &w->operations[0].value.draw;
    const Eu4Program *program = &w->programs[0];
    const Eu4Target *target_record = &w->targets[0];
    NSMutableArray *table = [NSMutableArray array];
    NSMutableArray *attributes = [NSMutableArray array];
    NSMutableArray *uniforms = [NSMutableArray array];
    NSMutableArray *textures = [NSMutableArray array];
    NSMutableArray *bindings = [NSMutableArray array];
    NSMutableArray *samplers = [NSMutableArray array];

    if (!retain_resource(table, payloads, @"shader-vertex", resource_path(@"shader-vertex"),
                         program->vertex, text(program->vertex_identity)) ||
        !retain_resource(table, payloads, @"shader-fragment", resource_path(@"shader-fragment"),
                         program->fragment, text(program->fragment_identity))) return nil;
    for (size_t i = 0; i < w->buffer_count; i++) {
        NSString *identity = [NSString stringWithFormat:@"buffer-%zu", i];
        if (!retain_resource(table, payloads, identity, resource_path(identity),
                             w->buffers[i].bytes, nil)) return nil;
    }
    for (size_t i = 0; i < w->texture_count; i++) {
        const Eu4Texture *texture = &w->textures[i];
        NSString *identity = [NSString stringWithFormat:@"texture-%zu", i];
        NSMutableArray *levels = [NSMutableArray array];
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            NSMutableDictionary *entry = [@{@"level": @(level->level),
                @"width": @(level->width), @"height": @(level->height),
                @"internal_format": @(level->internal_format),
                @"layout": layout_name(level->layout),
                @"compressed": @(level->compressed),
                @"row_stride": @(level->row_stride)} mutableCopy];
            if (texture->target == 0x8513u) {
                NSMutableArray *faces = [NSMutableArray array];
                for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
                    NSString *data = [NSString stringWithFormat:
                        @"%@-level-%u-face-%u", identity, level->level, face];
                    if (!retain_resource(table, payloads, data,
                                         resource_path(data), level->faces[face], nil))
                        return nil;
                    [faces addObject:@{@"face": @(face), @"data": data}];
                }
                entry[@"faces"] = faces;
            } else {
                NSString *data = [NSString stringWithFormat:@"%@-level-%u",
                                  identity, level->level];
                if (!retain_resource(table, payloads, data, resource_path(data),
                                     level->data, nil)) return nil;
                entry[@"data"] = data;
            }
            [levels addObject:entry];
        }
        [textures addObject:@{@"id": identity, @"target": @(texture->target),
                              @"base_level": @(texture->base_level),
                              @"max_level": @(texture->max_level), @"levels": levels}];
    }
    for (size_t i = 0; i < draw_operation->uniform_count; i++) {
        const Eu4Uniform *u = &draw_operation->uniforms[i];
        NSString *identity = [NSString stringWithFormat:@"uniform-%zu", i];
        if (u->scalar != EU4_UNIFORM_FLOAT ||
            !retain_resource(table, payloads, identity, resource_path(identity), u->data, nil))
            return nil;
        [uniforms addObject:@{@"name": text(u->name), @"type": @"float",
                              @"rows": @(u->rows), @"columns": @(u->columns),
                              @"elements": @(u->elements), @"buffer": identity}];
    }
    for (size_t i = 0; i < draw_operation->attribute_count; i++) {
        const Eu4Attribute *a = &draw_operation->attributes[i];
        NSMutableDictionary *entry = [@{@"name": text(a->name),
            @"location": @(a->location), @"enabled": @(a->enabled),
            @"components": @(a->components), @"gl_type": @(a->gl_type),
            @"stride": @(a->stride), @"offset": @(a->offset),
            @"normalized": @(a->normalized), @"integer": @(a->integer),
            @"divisor": @(a->divisor)} mutableCopy];
        if (a->constant) {
            entry[@"constant_value"] = @[@(a->constant_value[0]),
                @(a->constant_value[1]), @(a->constant_value[2]),
                @(a->constant_value[3])];
        } else if (a->enabled) {
            entry[@"buffer"] = [NSString stringWithFormat:@"buffer-%u",
                                a->buffer_index];
        }
        [attributes addObject:entry];
    }
    for (size_t i = 0; i < draw_operation->texture_binding_count; i++) {
        const Eu4TextureBinding *b = &draw_operation->texture_bindings[i];
        const Eu4SamplerState *s = &b->sampler;
        NSMutableDictionary *sampler = [@{@"min_filter": @(s->min_filter),
            @"mag_filter": @(s->mag_filter), @"wrap_s": @(s->wrap_s), @"wrap_t": @(s->wrap_t)}
            mutableCopy];
        if (s->gl_sampler_captured)
            sampler[@"gl_sampler"] = @{@"wrap_r": @(s->wrap_r), @"min_lod": @(s->min_lod),
                @"max_lod": @(s->max_lod), @"lod_bias": @(s->lod_bias),
                @"compare_mode": @(s->compare_mode), @"compare_func": @(s->compare_func),
                @"anisotropy": @(s->anisotropy)};
        [bindings addObject:@{@"unit": @(b->unit), @"sampler": sampler,
                              @"texture": [NSString stringWithFormat:@"texture-%u",
                                           b->texture_index]}];
    }
    for (size_t i = 0; i < draw_operation->sampler_count; i++)
        [samplers addObject:@{@"name": text(draw_operation->samplers[i].name), @"unit": @(draw_operation->samplers[i].unit)}];

    const Eu4Target *t = target_record;
    NSMutableDictionary *target = [@{@"width": @(t->width), @"height": @(t->height),
        @"internal_format": @(t->internal_format), @"samples": @(t->samples),
        @"srgb": @(t->srgb), @"depth_bits": @(t->depth_bits), @"stencil_bits": @(t->stencil_bits),
        @"color_bits": @[@(t->color_bits[0]), @(t->color_bits[1]),
                         @(t->color_bits[2]), @(t->color_bits[3])]} mutableCopy];
    if (payloads != nil) {
        if (!retain_resource(table, payloads, @"pre-color", @"observed-0-restore.bgra",
                             t->initial_color, nil)) return nil;
        target[@"initial_color"] = @{@"blob": @"pre-color", @"layout": @"BGRA8",
                                     @"origin": @"lower_left"};
    }
    const Eu4Draw *d = &draw_operation->draw;
    NSMutableDictionary *draw = [@{@"mode": @(d->mode), @"first": @(d->first),
        @"count": @(d->count), @"indexed": @(d->indexed),
        @"base_vertex": @(d->base_vertex), @"instance_count": @(d->instance_count)}
        mutableCopy];
    if (d->indexed) {
        draw[@"index_type"] = @(d->index_type);
        draw[@"index_offset"] = @(d->index_offset);
        draw[@"index_buffer"] = [NSString stringWithFormat:@"buffer-%u", d->index_buffer];
    }
    return @{@"format_version": @1, @"target": target, @"resources": table,
        @"program": @{@"vertex": @{@"source": @"shader-vertex"},
                      @"fragment": @{@"source": @"shader-fragment"}},
        @"draw": draw,
        @"state": raster_state(&draw_operation->state), @"attributes": attributes, @"uniforms": uniforms,
        @"textures": textures, @"texture_bindings": bindings, @"samplers": samplers};
}
