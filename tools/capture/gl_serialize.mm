/* Project one observed phase into the canonical acquisition record. */

#import <Foundation/Foundation.h>

#include "capture/gl_serialize.h"
#include "draw_semantics.h"
#include "sha256.h"

static NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static NSString *layout_name(Eu4Layout layout) {
    switch (layout) {
        case EU4_LAYOUT_RGBA8: return @"RGBA8";
        case EU4_LAYOUT_BGRA8: return @"BGRA8";
        case EU4_LAYOUT_L8: return @"L8";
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

NSDictionary *eu4_gl_continuity_dict(const Eu4GlContinuity *witness, NSString *phase) {
    return @{
        @"phase": phase,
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
        @"color_bits": @[@(witness->color_bits[0]), @(witness->color_bits[1]),
                         @(witness->color_bits[2]), @(witness->color_bits[3])],
        @"depth_type": @(witness->depth_type),
        @"depth_name": @(witness->depth_name),
        @"depth_format": @(witness->depth_format),
        @"depth_bits": @(witness->depth_bits),
        @"stencil_type": @(witness->stencil_type),
        @"stencil_name": @(witness->stencil_name),
        @"stencil_format": @(witness->stencil_format),
        @"stencil_bits": @(witness->stencil_bits),
        @"framebuffer_status": @(witness->framebuffer_status),
    };
}

NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase) {
    return eu4_gl_continuity_dict(&observation->continuity[phase],
                                  phase == 0 ? @"before" : @"after");
}

NSDictionary *eu4_gl_surface_record(const Eu4GlSurfaceWitness *surface) {
    return @{
        @"window_number": @(surface->window_number),
        @"backing_scale": @(surface->backing_scale),
        @"bounds": @[@(surface->bounds[0]), @(surface->bounds[1])],
        @"backing": @[@(surface->backing[0]), @(surface->backing[1])],
        @"content": @[@(surface->content[0]), @(surface->content[1])],
    };
}

NSDictionary *eu4_gl_interface_record(const Eu4GlObservation *observation, bool diagnostic) {
    NSMutableArray *uniforms = [NSMutableArray array];
    for (size_t i = 0; i < observation->interface_count[0]; i++) {
        const Eu4GlUniformWitness &uniform = observation->interface[0][i];
        NSMutableArray *locations = [NSMutableArray array], *values = [NSMutableArray array];
        for (int32_t j = 0; uniform.locations && j < uniform.extent; j++) {
            [locations addObject:@(uniform.locations[j])];
            if (!diagnostic || uniform.locations[j] < 0 || !uniform.values.data) continue;
            const float *data = (const float *)uniform.values.data + j * uniform.components;
            NSData *element = [NSData dataWithBytes:data length:uniform.components * sizeof(float)];
            [values addObject:@{@"index": @(j), @"f32le": [element base64EncodedStringWithOptions:0]}];
        }
        NSMutableDictionary *entry = [@{@"name": text(uniform.name), @"type": @(uniform.type),
            @"extent": @(uniform.extent), @"locations": locations} mutableCopy];
        if (uniform.sampler_unit >= 0) entry[@"unit"] = @(uniform.sampler_unit);
        if (diagnostic) entry[@"values"] = values;
        if (observation->uniform_probe && strstr(uniform.name, "[0]")) {
            NSUInteger bytes = uniform.probe_location < 0 ? 0 : uniform.components * sizeof(float);
            NSData *value = [NSData dataWithBytes:uniform.probe_value length:bytes];
            entry[@"probe"] = @{@"index": @(observation->uniform_probe - 1),
                @"location": @(uniform.probe_location), @"f32le": [value base64EncodedStringWithOptions:0]};
        }
        [uniforms addObject:entry];
    }
    const Eu4Program &program = observation->program[0];
    return @{@"native_program": @(observation->native_program[0]),
        @"vertex_sha256": text(program.vertex_identity),
        @"fragment_sha256": text(program.fragment_identity), @"uniforms": uniforms};
}

static BOOL retain_resource(NSMutableArray *table, NSMutableDictionary *payloads,
                            NSString *identity, NSString *path, Eu4Bytes bytes,
                            NSString *known, Eu4GlAcquisition *acquisition = nullptr) {
    if (acquisition && bytes.size > acquisition->byte_limit - acquisition->bytes) {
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

static NSString *numbered(NSString *prefix, NSUInteger index) {
    return [NSString stringWithFormat:@"%@-%lu", prefix, (unsigned long)index];
}

static NSString *object_key(NSString *kind, NSNumber *name) {
    return [NSString stringWithFormat:@"%@/%@", kind, name];
}

static NSString *allocation(const Eu4GlAcquisition &a, NSString *kind, uint32_t name) {
    NSString *key = object_key(kind, @(name));
    return [NSString stringWithFormat:@"%@/%@", key, a.generations[key] ?: @0];
}

static NSDictionary *identified(NSDictionary *record, NSString *identity) {
    NSMutableDictionary *result = [record mutableCopy];
    result[@"id"] = identity;
    return result;
}

static NSString *target_key(const Eu4GlAcquisition &a, const Eu4GlContinuity *witness) {
    if (!witness->draw_framebuffer) return @"drawable";
    return allocation(a, witness->attachment_type == 0x1702 ? @"texture" : @"renderbuffer",
                      witness->attachment_name);
}

static NSString *aspect_rb_key(const Eu4GlAcquisition &a, const Eu4GlContinuity *w,
                               int32_t type, uint32_t name) {
    return (w->draw_framebuffer && type == 0x8D41 && name > 0)
        ? allocation(a, @"renderbuffer", name) : nil;
}

static NSArray *attachment_signature(const Eu4GlAcquisition &a, const Eu4GlContinuity *w) {
    auto aspect_key = [&](int32_t type, uint32_t name, int32_t bits, NSString *fallback) {
        return !w->draw_framebuffer ? (bits > 0 ? fallback : @"none")
                                    : (aspect_rb_key(a, w, type, name) ?: @"none");
    };
    return @[target_key(a, w), @(w->attachment_type), @(w->attachment_level),
             aspect_key(w->depth_type, w->depth_name, w->depth_bits, @"drawable_depth"),
             @(w->depth_type), @(w->depth_format), @(w->depth_bits),
             aspect_key(w->stencil_type, w->stencil_name, w->stencil_bits, @"drawable_stencil"),
             @(w->stencil_type), @(w->stencil_format), @(w->stencil_bits)];
}

bool eu4_gl_target_texture(void *owner, uint32_t name) {
    auto &a = *(Eu4GlAcquisition *)owner;
    return a.target_ids[allocation(a, @"texture", name)] != nil;
}

bool eu4_gl_target_renderbuffer(void *owner, uint32_t name) {
    auto &a = *(Eu4GlAcquisition *)owner;
    NSString *alloc = allocation(a, @"renderbuffer", name);
    return a.target_ids[alloc] != nil || a.rb_owners[alloc] != nil;
}

bool eu4_gl_known_attachment(void *owner, const Eu4GlContinuity *witness) {
    auto &a = *(Eu4GlAcquisition *)owner;
    NSString *key = target_key(a, witness);
    return a.target_ids[key] != nil &&
           [a.target_attachments[key] isEqual:attachment_signature(a, witness)];
}

bool eu4_gl_drawable_matches(const Eu4GlAcquisition &a, const Eu4GlContinuity *w) {
    NSDictionary *before = a.target_ids[@"drawable"];
    if (!before || w->draw_framebuffer != 0) return false;
    return [before[@"width"] intValue] == w->width && [before[@"height"] intValue] == w->height &&
           [before[@"internal_format"] intValue] == w->internal_format &&
           [before[@"samples"] intValue] == (w->samples > 1 ? w->samples : 1) &&
           [before[@"depth_bits"] intValue] == w->depth_bits &&
           [before[@"stencil_bits"] intValue] == w->stencil_bits &&
           [before[@"color_bits"] isEqual:numbers(w->color_bits, 4)] &&
           [a.target_attachments[@"drawable"] isEqual:attachment_signature(a, w)];
}

bool eu4_gl_reuse_texture(void *owner, uint32_t name, uint32_t target,
                          int32_t base_level, int32_t max_level,
                          uint32_t min_filter) {
    auto &a = *(Eu4GlAcquisition *)owner;
    NSString *obj = object_key(@"texture", @(name));
    if ([a.opaque_texture_writes containsObject:obj] ||
        [a.cpu_texture_writes containsObject:obj]) return false;
    NSDictionary *entry = a.texture_ids[allocation(a, @"texture", name)];
    if (!entry) return false;
    NSArray *levels = entry[@"levels"];
    if (levels.count == 0) return false;
    if ([entry[@"target"] unsignedIntValue] != target ||
        [entry[@"base_level"] intValue] != base_level ||
        [entry[@"max_level"] intValue] != max_level) {
        return false;
    }
    if (eu4_gfx_mipmapped_filter(min_filter) && max_level > base_level &&
        levels.count == 1) {
        NSDictionary *l0 = levels[0];
        if ([l0[@"width"] unsignedIntValue] > 1 || [l0[@"height"] unsignedIntValue] > 1) {
            return false;
        }
    }
    return true;
}

static NSString *append_target_witness(Eu4GlAcquisition &a,
                                       const Eu4GlContinuity *witness,
                                       const Eu4Target *target,
                                       NSMutableDictionary *description,
                                       bool must_exist = false) {
    NSString *key = target_key(a, witness);
    NSString *depth_rb = aspect_rb_key(a, witness, witness->depth_type, witness->depth_name);
    NSString *stencil_rb = aspect_rb_key(a, witness, witness->stencil_type, witness->stencil_name);
    const struct { NSString *rb; NSString *err; } rbs[2] = {
        {depth_rb, @"shared_depth_attachment_unrepresented"},
        {stencil_rb, @"shared_stencil_attachment_unrepresented"},
    };
    for (const auto &item : rbs) {
        if (item.rb && a.rb_owners[item.rb] && ![a.rb_owners[item.rb] isEqual:key]) {
            a.projection_error = item.err;
            return nil;
        }
    }
    NSArray *sig = attachment_signature(a, witness);
    NSDictionary *before = a.target_ids[key];
    if (before) {
        for (NSString *property in description)
            if (![before[property] isEqual:description[property]]) {
                a.projection_error = @"target_description_changed";
                return nil;
            }
        if ([before[@"drawable"] boolValue] != [description[@"drawable"] boolValue]) {
            a.projection_error = @"target_description_changed";
            return nil;
        }
        if (![a.target_attachments[key] isEqual:sig]) {
            a.projection_error = @"target_attachment_identity_changed";
            return nil;
        }
        return before[@"id"];
    }
    if (must_exist) {
        a.projection_error = @"transfer_source_unestablished";
        return nil;
    }
    if (witness->attachment_type == 0x1702 && a.texture_ids[key]) return nil;
    NSUInteger index = a.targets.count;
    NSString *identity = numbered(@"target", index);
    if (target->initialization == EU4_ATTACHMENT_SEED) {
        if (target->samples > 1 || target->initial_color.size == 0) {
            a.projection_error = @"unknown_attachment_initialization";
            return nil;
        }
        NSString *seed = index ? numbered(@"pre-color", index) : @"pre-color";
        NSString *path = index ? resource_path(seed) : @"observed-0-restore.bgra";
        if (!retain_resource(a.resources, a.payloads, seed, path, target->initial_color, nil, &a))
            return nil;
        description[@"initial_color"] = @{@"blob": seed, @"layout": @"BGRA8",
                                          @"origin": @"lower_left"};
    } else if (target->initialization == EU4_ATTACHMENT_UNDEFINED) {
        description[@"initialization"] = @"undefined";
    } else {
        a.projection_error = @"unknown_attachment_initialization";
        return nil;
    }
    if (witness->draw_framebuffer && witness->attachment_type == 0x1702) {
        NSString *texture_id = numbered(@"texture", a.textures.count);
        NSDictionary *texture = @{@"id": texture_id, @"target": @0x0DE1,
            @"base_level": @0, @"max_level": @0, @"levels": @[]};
        a.texture_ids[key] = texture;
        a.texture_owner[texture_id] = identity;
        [a.textures addObject:texture];
        description[@"color_texture"] = texture_id;
    }
    description[@"id"] = identity;
    a.target_ids[key] = description;
    a.target_attachments[key] = sig;
    if (depth_rb) a.rb_owners[depth_rb] = key;
    if (stencil_rb) a.rb_owners[stencil_rb] = key;
    a.target_defined[identity] = @(eu4_gfx_target_initial_aspects(target));
    [a.targets addObject:description];
    return identity;
}

static NSMutableDictionary *target_description(const Eu4Target *t) {
    NSMutableDictionary *d = [@{@"width": @(t->width), @"height": @(t->height),
        @"internal_format": @(t->internal_format), @"samples": @(t->samples),
        @"srgb": @(t->srgb), @"depth_bits": @(t->depth_bits), @"stencil_bits": @(t->stencil_bits),
        @"color_bits": @[@(t->color_bits[0]), @(t->color_bits[1]),
                         @(t->color_bits[2]), @(t->color_bits[3])]} mutableCopy];
    if (t->drawable) d[@"drawable"] = @YES;
    return d;
}

/* Serialize one sampled or transfer-destination texture resource into the
 * acquisition table (or return its existing identity). */
static NSString *serialize_texture(Eu4GlAcquisition *acquisition,
                                   NSMutableArray *table,
                                   NSMutableDictionary *payloads,
                                   const Eu4Texture *texture,
                                   uint32_t native_name,
                                   size_t fallback_index,
                                   NSMutableArray *out_textures,
                                   bool allow_cpu_update = true) {
    NSString *key = acquisition ? allocation(*acquisition, @"texture", native_name) : nil;
    NSString *native_obj = acquisition ? object_key(@"texture", @(native_name)) : nil;
    NSDictionary *previous = acquisition ? acquisition->texture_ids[key] : nil;
    NSString *identity = previous[@"id"] ?: numbered(@"texture",
        acquisition ? acquisition->textures.count : fallback_index);
    if (acquisition && previous) {
        if ([acquisition->opaque_texture_writes containsObject:native_obj]) {
            acquisition->projection_error = @"opaque_texture_mutation_unrepresented";
            return nil;
        }
        if ([acquisition->cpu_texture_writes containsObject:native_obj]) {
            if ([acquisition->gpu_written_textures containsObject:key]) {
                acquisition->projection_error = @"cpu_update_after_gpu_transfer_unrepresented";
                return nil;
            }
            if (!allow_cpu_update) {
                acquisition->projection_error = @"copy_destination_cpu_mutation_unrepresented";
                return nil;
            }
        }
    }
    if (previous && (texture->level_count == 0 || [previous[@"levels"] count] == 0)) {
        return identity;
    }
    if (previous && texture->target == 0x8513u) {
        if (acquisition) acquisition->projection_error = @"cube_texture_mutation_unrepresented";
        return nil;
    }
    if (previous && (texture->level_count != 1 || [previous[@"levels"] count] != 1)) {
        if (acquisition) acquisition->projection_error = @"mipmapped_texture_mutation_unrepresented";
        return nil;
    }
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
                    @"%@-level-%d-face-%u", identity, level->level, face];
                if (!retain_resource(table, payloads, data,
                                     resource_path(data), level->faces[face], nil, acquisition))
                    return nil;
                [faces addObject:@{@"face": @(face), @"data": data}];
            }
            entry[@"faces"] = faces;
        } else {
            NSString *data = [NSString stringWithFormat:@"%@-level-%d", identity,
                              level->level];
            if (previous) {
                NSDictionary *old = previous[@"levels"][j];
                if (level->width != [old[@"width"] unsignedIntValue] ||
                    level->height != [old[@"height"] unsignedIntValue] ||
                    level->internal_format != [old[@"internal_format"] unsignedIntValue])
                    return nil;
                NSData *before = acquisition->effective[data];
                if (before.length != level->data.size) return nil;
                if (memcmp(before.bytes, level->data.data, before.length) != 0) {
                    if (level->compressed ||
                        ![acquisition->cpu_texture_writes containsObject:native_obj]) {
                        acquisition->projection_error = @"texture_mutation_origin_unestablished";
                        return nil;
                    }
                    NSString *update = numbered(@"texture-update", acquisition->operations.count);
                    if (!retain_resource(table, payloads, update, resource_path(update),
                                         level->data, nil, acquisition)) return nil;
                    acquisition->effective[data] = payloads[resource_path(update)];
                    [acquisition->operations addObject:@{@"kind": @"texture_update",
                        @"texture": identity, @"level": @(level->level), @"data": update}];
                }
                [acquisition->cpu_texture_writes removeObject:native_obj];
            } else {
                if (!retain_resource(table, payloads, data, resource_path(data),
                                     level->data, nil, acquisition)) return nil;
                if (acquisition && texture->level_count == 1 && !level->compressed) {
                    acquisition->effective[data] = payloads[resource_path(data)];
                }
            }
            entry[@"data"] = data;
        }
        [levels addObject:entry];
    }
    NSDictionary *description = @{@"id": identity, @"target": @(texture->target),
        @"base_level": @(texture->base_level), @"max_level": @(texture->max_level),
        @"levels": levels};
    if (!acquisition) {
        [out_textures addObject:description];
    } else if (!previous) {
        acquisition->texture_ids[key] = description;
        [acquisition->textures addObject:description];
        [acquisition->cpu_texture_writes removeObject:native_obj];
        [acquisition->opaque_texture_writes removeObject:native_obj];
    } else if (![previous isEqual:description]) {
        return nil;
    }
    return identity;
}

static NSDictionary *rendering_record(const Eu4GlObservation *observation, int phase,
                                       Eu4GlAcquisition *acquisition,
                                       NSMutableDictionary *mapping) {
    const Eu4Workload *w = &observation->state[phase];
    const Eu4DrawOperation *draw_operation = &w->operations[0].value.draw;
    const Eu4Program *program = &w->programs[0];
    const Eu4Target *target_record = &w->targets[0];
    NSMutableArray *table = acquisition ? acquisition->resources : [NSMutableArray array];
    NSMutableDictionary *payloads = acquisition ? acquisition->payloads : nil;
    NSMutableArray *attributes = [NSMutableArray array];
    NSMutableArray *uniforms = [NSMutableArray array];
    NSMutableArray *textures = [NSMutableArray array];
    NSMutableArray *bindings = [NSMutableArray array];
    NSMutableArray *samplers = [NSMutableArray array];

    NSNumber *native_program = @(observation->native_program[phase]);
    NSString *program_key = acquisition ? [NSString stringWithFormat:@"%@/%s/%s", native_program,
        program->vertex_identity, program->fragment_identity] : nil;
    NSString *program_id = acquisition ? acquisition->program_ids[program_key] : nil;
    if (!program_id) {
        NSUInteger index = acquisition ? acquisition->programs.count : 0;
        NSString *vertex = index ? numbered(@"shader-vertex", index) : @"shader-vertex";
        NSString *fragment = index ? numbered(@"shader-fragment", index) : @"shader-fragment";
        if (!retain_resource(table, payloads, vertex, resource_path(vertex),
                             program->vertex, text(program->vertex_identity), acquisition) ||
            !retain_resource(table, payloads, fragment, resource_path(fragment),
                             program->fragment, text(program->fragment_identity), acquisition)) return nil;
        NSDictionary *description = @{@"vertex": @{@"source": vertex},
                                     @"fragment": @{@"source": fragment}};
        if (acquisition) {
            program_id = numbered(@"program", index);
            acquisition->program_ids[program_key] = program_id;
            [acquisition->programs addObject:identified(description, program_id)];
        } else {
            program_id = nil;
            mapping[@"program"] = description;
        }
    }
    NSMutableArray *buffer_ids = [NSMutableArray array];
    for (size_t i = 0; i < w->buffer_count; i++) {
        Eu4Bytes bytes = w->buffers[i].bytes;
        NSString *key = acquisition ? allocation(*acquisition, @"buffer",
            observation->native_buffers[phase][i]) : nil;
        NSString *identity = acquisition ? acquisition->buffers[key] : nil;
        if (!identity) {
            identity = numbered(@"buffer", acquisition ? acquisition->buffers.count : i);
            if (!retain_resource(table, payloads, identity, resource_path(identity),
                                 bytes, nil, acquisition)) return nil;
            if (acquisition) {
                acquisition->buffers[key] = identity;
                acquisition->effective[identity] = payloads[resource_path(identity)];
            }
        } else {
            NSData *previous = acquisition->effective[identity];
            if (previous.length != bytes.size) return nil;
            if (memcmp(previous.bytes, bytes.data, bytes.size) != 0) {
                NSString *data = numbered(@"buffer-update", acquisition->operations.count);
                if (!retain_resource(table, payloads, data, resource_path(data), bytes, nil, acquisition))
                    return nil;
                acquisition->effective[identity] = payloads[resource_path(data)];
                [acquisition->operations addObject:@{@"kind": @"buffer_update",
                    @"buffer": identity, @"offset": @0, @"data": data}];
            }
        }
        [buffer_ids addObject:identity];
    }
    NSMutableArray *texture_ids = [NSMutableArray array];
    for (size_t i = 0; i < w->texture_count; i++) {
        NSString *identity = serialize_texture(
            acquisition, table, payloads, &w->textures[i],
            observation->native_textures[phase][i], i, textures);
        if (!identity) return nil;
        if (acquisition) {
            NSString *owner = acquisition->texture_owner[identity];
            if (owner &&
                ([acquisition->target_defined[owner] unsignedIntValue] & EU4_ASPECT_COLOR) == 0) {
                acquisition->projection_error = @"unknown_attachment_initialization";
                return nil;
            }
        }
        [texture_ids addObject:identity];
    }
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

    NSMutableDictionary *target = target_description(target_record);
    NSString *target_id = nil;
    if (acquisition) {
        target_id = append_target_witness(*acquisition, &observation->continuity[phase],
                                          target_record, target);
        if (!target_id) return nil;
        uint32_t defined = [acquisition->target_defined[target_id] unsignedIntValue];
        if (eu4_gfx_draw_undefined_reads(target_record, &draw_operation->state, defined) != 0u) {
            acquisition->projection_error = @"unknown_attachment_initialization";
            return nil;
        }
    }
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
    NSDictionary *effective = @{@"draw": draw, @"state": raster_state(&draw_operation->state),
        @"attributes": attributes, @"uniforms": uniforms, @"texture_bindings": bindings,
        @"samplers": samplers};
    NSMutableDictionary *record = [effective mutableCopy];
    if (acquisition) {
        [record addEntriesFromDictionary:@{@"kind": @"draw", @"target": target_id,
                                           @"program": program_id}];
        NSMutableArray *native_buffers = [NSMutableArray array], *native_textures = [NSMutableArray array];
        for (size_t i = 0; i < w->buffer_count; i++)
            [native_buffers addObject:allocation(*acquisition, @"buffer", observation->native_buffers[phase][i])];
        for (size_t i = 0; i < w->texture_count; i++)
            [native_textures addObject:allocation(*acquisition, @"texture", observation->native_textures[phase][i])];
        [mapping addEntriesFromDictionary:@{@"buffers": buffer_ids, @"textures": texture_ids,
            @"native_buffers": native_buffers, @"native_textures": native_textures,
            @"program": program_id, @"native_program": native_program, @"target": target_id}];
    } else {
        [record addEntriesFromDictionary:@{@"format_version": @1, @"target": target,
            @"resources": table, @"program": mapping[@"program"], @"textures": textures}];
    }
    return record;
}

NSDictionary *eu4_gl_rendering_record(const Eu4GlObservation *observation, int phase) {
    return rendering_record(observation, phase, nullptr, [NSMutableDictionary dictionary]);
}

NSString *eu4_gl_append(Eu4GlAcquisition &acquisition, const Eu4GlObservation *observation,
                        NSMutableDictionary *mapping) {
    NSDictionary *operation = nil;
    if (observation->operation[0].kind == EU4_OP_CLEAR) {
        const Eu4Target *target = &observation->target[0];
        NSString *identity = append_target_witness(
            acquisition, &observation->continuity[0], target,
            target_description(target));
        if (identity) {
            const Eu4Clear *clear = &observation->operation[0].value.clear;
            uint32_t defined = [acquisition.target_defined[identity] unsignedIntValue];
            uint32_t established = 0u;
            if (eu4_gfx_clear_undefined_write(target, clear, defined, &established) != 0u) {
                acquisition.projection_error = @"unknown_attachment_initialization";
                return acquisition.projection_error;
            }
            acquisition.target_defined[identity] = @(defined | established);
            operation = @{@"kind": @"clear", @"target": identity, @"mask": @(clear->mask),
                @"color": @[@(clear->color[0]), @(clear->color[1]), @(clear->color[2]), @(clear->color[3])],
                @"depth": @(clear->depth), @"stencil": @(clear->stencil),
                @"state": raster_state(&clear->state)};
            mapping[@"target"] = identity;
            acquisition.output = identity;
        }
    } else if (observation->operation[0].kind == EU4_OP_TRANSFER) {
        const Eu4Transfer *transfer = &observation->operation[0].value.transfer;
        const Eu4Target *src_target = &observation->target[0];
        NSString *src_key = target_key(acquisition, &observation->continuity[0]);
        NSString *src_id = append_target_witness(
            acquisition, &observation->continuity[0], src_target,
            target_description(src_target), /*must_exist=*/true);
        if (!src_id) {
            return acquisition.projection_error ?: @"transfer_source_unestablished";
        }
        uint32_t required = eu4_gfx_clear_mask_to_aspects(transfer->mask);
        uint32_t src_defined = [acquisition.target_defined[src_id] unsignedIntValue];
        if ((src_defined & required) != required) {
            acquisition.projection_error = @"unknown_attachment_initialization";
            return acquisition.projection_error;
        }
        NSMutableDictionary *record = [@{
            @"kind": @"transfer",
            @"source_target": src_id,
            @"src_rect": numbers(transfer->src_rect, 4),
            @"dst_rect": numbers(transfer->dst_rect, 4),
            @"mask": @(transfer->mask),
            @"filter": @(transfer->filter),
            @"scissor": @{@"enabled": @(transfer->scissor),
                          @"box": numbers(transfer->scissor_box, 4)},
            @"framebuffer_srgb": @(transfer->framebuffer_srgb),
        } mutableCopy];
        mapping[@"source_target"] = src_id;
        mapping[@"native_source_target"] = src_key;
        if (transfer->dst_is_texture) {
            NSString *dst_tex_id = serialize_texture(
                &acquisition, acquisition.resources, acquisition.payloads,
                &observation->copy_dest_texture, observation->copy_dest_native_texture,
                0, nil, /*allow_cpu_update=*/false);
            if (!dst_tex_id) return acquisition.projection_error ?: @"workload_projection_failed";
            NSString *owner = acquisition.texture_owner[dst_tex_id];
            if (owner) {
                NSDictionary *owner_desc = nil;
                for (NSDictionary *t in acquisition.targets) {
                    if ([t[@"id"] isEqual:owner]) { owner_desc = t; break; }
                }
                uint32_t ow = [owner_desc[@"width"] unsignedIntValue];
                uint32_t oh = [owner_desc[@"height"] unsignedIntValue];
                uint32_t def = [acquisition.target_defined[owner] unsignedIntValue];
                if (!eu4_gfx_transfer_apply_defined(transfer->dst_rect, false, NULL,
                                                    ow, oh, EU4_ASPECT_COLOR, &def)) {
                    acquisition.projection_error = @"unknown_attachment_initialization";
                    return acquisition.projection_error;
                }
                acquisition.target_defined[owner] = @(def);
            }
            NSString *dst_alloc = allocation(
                acquisition, @"texture", observation->copy_dest_native_texture);
            [acquisition.gpu_written_textures addObject:dst_alloc];
            [acquisition.cpu_texture_writes removeObject:
                object_key(@"texture", @(observation->copy_dest_native_texture))];
            record[@"destination_texture"] = dst_tex_id;
            record[@"destination_level"] = @(transfer->destination_level);
            mapping[@"destination_texture"] = dst_tex_id;
            mapping[@"native_destination_texture"] = dst_alloc;
        } else {
            const Eu4Target *dst_target = &observation->dst_target[0];
            NSString *dst_id = append_target_witness(
                acquisition, &observation->dst_continuity[0], dst_target,
                target_description(dst_target));
            if (!dst_id) return acquisition.projection_error ?: @"workload_projection_failed";
            uint32_t def = [acquisition.target_defined[dst_id] unsignedIntValue];
            if (!eu4_gfx_transfer_apply_defined(transfer->dst_rect, transfer->scissor,
                                                transfer->scissor_box,
                                                dst_target->width, dst_target->height,
                                                required, &def)) {
                acquisition.projection_error = @"unknown_attachment_initialization";
                return acquisition.projection_error;
            }
            acquisition.target_defined[dst_id] = @(def);
            record[@"destination_target"] = dst_id;
            mapping[@"destination_target"] = dst_id;
            mapping[@"native_destination_target"] = target_key(
                acquisition, &observation->dst_continuity[0]);
            mapping[@"target"] = dst_id;
            acquisition.output = dst_id;
        }
        operation = record;
    } else {
        operation = rendering_record(observation, 0, &acquisition, mapping);
        if (operation) acquisition.output = operation[@"target"];
    }
    if (!operation) return acquisition.projection_error ?: @"workload_projection_failed";
    if (observation->operation[0].kind != EU4_OP_TRANSFER) {
        mapping[@"native_target"] = target_key(acquisition, &observation->continuity[0]);
    }
    [acquisition.operations addObject:operation];
    return nil;
}

NSDictionary *eu4_gl_workload(const Eu4GlAcquisition &a) {
    return @{@"format_version": @1, @"targets": a.targets, @"programs": a.programs,
        @"textures": a.textures, @"operations": a.operations, @"resources": a.resources,
        @"output": a.output};
}
