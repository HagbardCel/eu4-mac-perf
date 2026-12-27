#ifndef EU4_WORKLOAD_WRITE_H
#define EU4_WORKLOAD_WRITE_H

// Canonical descriptor and payload retention for both live projections.
#import <Foundation/Foundation.h>
#include "workload.h"
#include "sha256.h"

struct Eu4CanonicalCapture {
    NSMutableArray *resources = [NSMutableArray array];
    NSMutableArray *targets = [NSMutableArray array];
    NSMutableArray *programs = [NSMutableArray array];
    NSMutableArray *textures = [NSMutableArray array];
    NSMutableArray *operations = [NSMutableArray array];
    NSMutableDictionary *payloads = [NSMutableDictionary dictionary];
    NSUInteger bytes = 0, byte_limit = 0;
    NSString *projection_error = nil;
    NSString *output = nil;
};

static inline bool eu4_retained_bytes_fit(uint64_t limit, uint64_t retained,
                                          uint64_t added) {
    return retained <= limit && added <= limit - retained;
}

static inline NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static inline NSData *eu4_observation_manifest(NSData *workload,
                                                NSArray *observations) {
    char digest[65];
    if (workload == nil || observations == nil ||
        !eu4_sha256_bytes(workload.bytes, workload.length, digest))
        return nil;
    return [NSJSONSerialization dataWithJSONObject:@{
        @"format_version": @1, @"execution": @"reference",
        @"input_sha256": text(digest), @"observations": observations}
        options:NSJSONWritingSortedKeys error:NULL];
}

static inline NSString *layout_name(Eu4Layout layout) {
    switch (layout) {
        case EU4_LAYOUT_RGBA8: return @"RGBA8";
        case EU4_LAYOUT_BGRA8: return @"BGRA8";
        case EU4_LAYOUT_L8: return @"L8";
        default: return @"RGBA16F";
    }
}

static inline NSArray *numbers(const int32_t *values, size_t count) {
    NSMutableArray *array = [NSMutableArray arrayWithCapacity:count];
    for (size_t i = 0; i < count; i++) [array addObject:@(values[i])];
    return array;
}

static inline BOOL retain_resource(NSMutableArray *table, NSMutableDictionary *payloads,
                            NSString *identity, NSString *path, Eu4Bytes bytes,
                            NSString *known, Eu4CanonicalCapture *acquisition = nullptr) {
    if (acquisition &&
        !eu4_retained_bytes_fit(acquisition->byte_limit, acquisition->bytes,
                                bytes.size)) {
        acquisition->projection_error = @"byte_limit";
        return NO;
    }
    char hex[65];
    if (known == nil && !eu4_sha256_bytes(bytes.data, bytes.size, hex)) return NO;
    [table addObject:@{@"id": identity, @"blob": path, @"bytes": @(bytes.size),
                       @"sha256": known ?: text(hex)}];
    if (acquisition) {
        payloads[path] = [NSData dataWithBytes:bytes.data length:bytes.size];
        acquisition->bytes += bytes.size;
    }
    return YES;
}

static inline NSString *resource_path(NSString *identity) {
    return [NSString stringWithFormat:@"blobs/%@.bin", identity];
}

static inline NSDictionary *raster_state(const Eu4State *s) {
    NSMutableDictionary *state = [@{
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
    } mutableCopy];
    if (s->gl_captured) state[@"gl_state"] = @{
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
    };
    return state;
}

static inline NSString *numbered(NSString *prefix, NSUInteger index) {
    return [NSString stringWithFormat:@"%@-%lu", prefix, (unsigned long)index];
}

static inline NSMutableDictionary *target_description(const Eu4Target *t) {
    NSMutableDictionary *d = [@{@"width": @(t->width), @"height": @(t->height),
        @"internal_format": @(t->internal_format), @"samples": @(t->samples),
        @"srgb": @(t->srgb), @"depth_bits": @(t->depth_bits), @"stencil_bits": @(t->stencil_bits),
        @"color_bits": @[@(t->color_bits[0]), @(t->color_bits[1]),
                         @(t->color_bits[2]), @(t->color_bits[3])]} mutableCopy];
    if (t->drawable) d[@"drawable"] = @YES;
    return d;
}


static inline NSDictionary *canonical_draw(const Eu4DrawOperation *draw_operation,
    NSArray *buffer_ids, NSArray *texture_ids, NSMutableArray *table,
    NSMutableDictionary *payloads, Eu4CanonicalCapture *acquisition) {
    NSMutableArray *attributes = [NSMutableArray array], *uniforms = [NSMutableArray array];
    NSMutableArray *bindings = [NSMutableArray array], *samplers = [NSMutableArray array];
    for (size_t i = 0; i < draw_operation->uniform_count; i++) {
        const Eu4Uniform *u = &draw_operation->uniforms[i];
        NSString *identity = numbered(@"uniform", i);
        if (acquisition && acquisition->operations.count)
            identity = numbered(identity, acquisition->operations.count);
        if (u->scalar != EU4_UNIFORM_FLOAT ||
            !retain_resource(table, payloads, identity, resource_path(identity), u->data, nil, acquisition))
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
            entry[@"buffer"] = buffer_ids[a->buffer_index];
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
                              @"texture": texture_ids[b->texture_index]}];
    }
    for (size_t i = 0; i < draw_operation->sampler_count; i++)
        [samplers addObject:@{@"name": text(draw_operation->samplers[i].name), @"unit": @(draw_operation->samplers[i].unit)}];

    const Eu4Draw *d = &draw_operation->draw;
    NSMutableDictionary *draw = [@{@"mode": @(d->mode), @"first": @(d->first),
        @"count": @(d->count), @"indexed": @(d->indexed),
        @"base_vertex": @(d->base_vertex), @"instance_count": @(d->instance_count)}
        mutableCopy];
    if (d->indexed) {
        draw[@"index_type"] = @(d->index_type);
        draw[@"index_offset"] = @(d->index_offset);
        draw[@"index_buffer"] = buffer_ids[d->index_buffer];
    }
    return @{@"draw": draw, @"state": raster_state(&draw_operation->state),
        @"attributes": attributes, @"uniforms": uniforms, @"texture_bindings": bindings,
        @"samplers": samplers};
}

static inline NSDictionary *canonical_clear(const Eu4Clear &clear, NSString *target) {
    return @{@"kind": @"clear", @"target": target, @"mask": @(clear.mask),
        @"color": @[@(clear.color[0]), @(clear.color[1]), @(clear.color[2]), @(clear.color[3])],
        @"depth": @(clear.depth), @"stencil": @(clear.stencil), @"state": raster_state(&clear.state)};
}

static inline NSMutableDictionary *canonical_transfer(const Eu4Transfer &t, NSString *source) {
    return [@{@"kind": @"transfer", @"source_target": source, @"src_rect": numbers(t.src_rect, 4),
        @"dst_rect": numbers(t.dst_rect, 4), @"mask": @(t.mask), @"filter": @(t.filter),
        @"scissor": @{@"enabled": @(t.scissor), @"box": numbers(t.scissor_box, 4)},
        @"framebuffer_srgb": @(t.framebuffer_srgb)} mutableCopy];
}

static inline NSDictionary *canonical_workload(const Eu4CanonicalCapture &a) {
    return @{@"format_version": @1, @"targets": a.targets, @"programs": a.programs,
        @"textures": a.textures, @"operations": a.operations, @"resources": a.resources,
        @"output": a.output};
}

#endif
