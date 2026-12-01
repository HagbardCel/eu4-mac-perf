/* The single serialized-workload reader.
 *
 * Foundation parses the JSON; everything else is explicit validation. The
 * loader is deliberately the only place that knows the file format. Backends
 * see typed bytes and descriptors, never paths.
 */
#import <Foundation/Foundation.h>
#import <CommonCrypto/CommonDigest.h>

#include <stdlib.h>
#include <string.h>

#include "draw_semantics.h"
#include "workload.h"

#define GL_TEXTURE_2D 0x0DE1u

/* One diagnostic formatter: the format strings are NSStrings and may use %@. */
static Eu4Status report(Eu4Status status, char *reason, size_t size,
                        NSString *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        NSString *message = [[NSString alloc] initWithFormat:format arguments:args];
        va_end(args);
        snprintf(reason, size, "%s", message.UTF8String);
    }
    return status;
}

#define fail(reason, size, ...) report(EU4_INVALID_INPUT, reason, size, __VA_ARGS__)
#define unsupported(reason, size, ...) report(EU4_UNSUPPORTED, reason, size, __VA_ARGS__)

/* One integral conversion for scalars and arrays; JSON booleans are not integers. */
static bool number_integer(id value, double *out) {
    if (![value isKindOfClass:NSNumber.class]) return false;
    if (CFGetTypeID((__bridge CFTypeRef)value) == CFBooleanGetTypeID()) return false;
    double raw = [value doubleValue];
    if (raw != floor(raw)) return false;
    *out = raw;
    return true;
}

static bool number_u32(id value, uint32_t *out) {
    double raw = 0.0;
    if (!number_integer(value, &raw) || raw < 0.0 || raw > 4294967295.0) return false;
    *out = (uint32_t)raw;
    return true;
}

static bool number_i32(id value, int32_t *out) {
    double raw = 0.0;
    if (!number_integer(value, &raw) || raw < -2147483648.0 || raw > 2147483647.0) {
        return false;
    }
    *out = (int32_t)raw;
    return true;
}

static bool field_u32(NSDictionary *object, NSString *key, uint32_t *out) {
    return number_u32(object[key], out);
}

static bool field_i32(NSDictionary *object, NSString *key, int32_t *out) {
    return number_i32(object[key], out);
}

static bool field_float(NSDictionary *object, NSString *key, float *out) {
    id value = object[key];
    if (![value isKindOfClass:NSNumber.class]) return false;
    *out = [value floatValue];
    return true;
}

static bool field_bool(NSDictionary *object, NSString *key, bool *out) {
    id value = object[key];
    if ([value isKindOfClass:NSNumber.class] == NO) return false;
    if ([value isKindOfClass:@YES.class] || [value isKindOfClass:@NO.class]) {
        *out = [value boolValue];
        return true;
    }
    return false;
}

static NSString *field_string(NSDictionary *object, NSString *key) {
    id value = object[key];
    return [value isKindOfClass:NSString.class] ? (NSString *)value : nil;
}

static bool field_name(NSDictionary *object, NSString *key, char *out, size_t size) {
    NSString *value = field_string(object, key);
    if (value == nil) return false;
    NSUInteger length = [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
    const char *text = value.UTF8String;
    if (text == NULL || length >= size || strlen(text) != length) return false;
    memcpy(out, text, length + 1);
    return true;
}

static bool parse_layout(NSString *text, Eu4Layout *out) {
    if ([text isEqualToString:@"RGBA8"]) { *out = EU4_LAYOUT_RGBA8; return true; }
    if ([text isEqualToString:@"BGRA8"]) { *out = EU4_LAYOUT_BGRA8; return true; }
    return false;
}

static bool parse_origin(NSString *text, Eu4Origin *out) {
    if ([text isEqualToString:@"lower_left"]) { *out = EU4_ORIGIN_LOWER_LEFT; return true; }
    if ([text isEqualToString:@"top_left"]) { *out = EU4_ORIGIN_TOP_LEFT; return true; }
    return false;
}

static NSArray *field_array(NSDictionary *object, NSString *key) {
    id value = object[key];
    return [value isKindOfClass:NSArray.class] ? (NSArray *)value : nil;
}

static bool field_u32_array(NSDictionary *object, NSString *key, uint32_t *out,
                            NSUInteger count) {
    NSArray *values = field_array(object, key);
    if (values == nil || values.count != count) return false;
    for (NSUInteger i = 0; i < count; i++) {
        if (!number_u32(values[i], &out[i])) return false;
    }
    return true;
}

static bool field_i32_array(NSDictionary *object, NSString *key, int32_t *out,
                            NSUInteger count) {
    NSArray *values = field_array(object, key);
    if (values == nil || values.count != count) return false;
    for (NSUInteger i = 0; i < count; i++) {
        if (!number_i32(values[i], &out[i])) return false;
    }
    return true;
}

static NSString *sha256_hex(const uint8_t *data, size_t size) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(data, (CC_LONG)size, digest);
    NSMutableString *text = [NSMutableString stringWithCapacity:CC_SHA256_DIGEST_LENGTH * 2];
    for (int i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        [text appendFormat:@"%02x", digest[i]];
    }
    return text;
}

static bool path_is_confined(NSString *blob) {
    if (blob.length == 0 || [blob isAbsolutePath]) return false;
    for (NSString *part in blob.pathComponents) {
        if ([part isEqualToString:@".."]) return false;
    }
    return true;
}

typedef struct {
    NSString *directory;
    NSMutableDictionary *by_id; /* resource id -> NSData, retained by owner */
} Eu4Loader;

/* Load one declared resource, verifying confinement, size and digest. */
static Eu4Status load_resource(Eu4Loader *loader, NSDictionary *record,
                               char *reason, size_t size) {
    NSString *identity = field_string(record, @"id");
    NSString *blob = field_string(record, @"blob");
    NSString *digest = field_string(record, @"sha256");
    uint32_t bytes = 0;
    if (identity.length == 0 || blob == nil || digest == nil) {
        return fail(reason, size, @"a resource record is missing id, blob or sha256");
    }
    if (field_u32(record, @"bytes", &bytes) == false) {
        return fail(reason, size, @"resource %@ has no byte count", identity);
    }
    if (path_is_confined(blob) == false) {
        return fail(reason, size, @"resource %@ has an unconfined blob path", identity);
    }
    if (loader->by_id[identity] != nil) {
        return fail(reason, size, @"duplicate resource identity %@", identity);
    }
    NSString *path = [loader->directory stringByAppendingPathComponent:blob];
    NSDictionary *attributes = [NSFileManager.defaultManager attributesOfItemAtPath:path error:NULL];
    if (attributes == nil) {
        return fail(reason, size, @"resource %@ is unreadable: %@", identity, blob);
    }
    if ([attributes[NSFileType] isEqualToString:NSFileTypeSymbolicLink]) {
        return fail(reason, size, @"resource %@ is a symlink", identity);
    }
    NSString *resolved_directory = loader->directory.stringByResolvingSymlinksInPath;
    NSString *resolved_path = path.stringByResolvingSymlinksInPath;
    if ([resolved_path isEqualToString:resolved_directory] ||
        [resolved_path hasPrefix:[resolved_directory stringByAppendingString:@"/"]] == NO) {
        return fail(reason, size, @"resource %@ resolves outside the input directory",
                    identity);
    }
    NSData *data = [NSData dataWithContentsOfFile:path];
    if (data == nil) {
        return fail(reason, size, @"resource %@ is unreadable: %@", identity, blob);
    }
    if (data.length != bytes) {
        return fail(reason, size, @"resource %@ is %lu bytes, declared %u",
                    identity, (unsigned long)data.length, bytes);
    }
    if ([sha256_hex((const uint8_t *)data.bytes, data.length) caseInsensitiveCompare:digest] != NSOrderedSame) {
        return fail(reason, size, @"resource %@ does not match its declared sha256", identity);
    }
    loader->by_id[identity] = data;
    return EU4_OK;
}

static bool resource_bytes(Eu4Loader *loader, NSDictionary *object, NSString *key,
                           Eu4Bytes *out) {
    NSString *identity = field_string(object, key);
    NSData *data = identity != nil ? loader->by_id[identity] : nil;
    if (data == nil) return false;
    out->data = (const uint8_t *)data.bytes;
    out->size = data.length;
    return true;
}

static Eu4Status load_target(Eu4Loader *loader, NSDictionary *object,
                             Eu4Target *target, char *reason, size_t size) {
    if (field_u32(object, @"width", &target->width) == false ||
        field_u32(object, @"height", &target->height) == false ||
        field_u32(object, @"internal_format", &target->internal_format) == false ||
        field_u32(object, @"samples", &target->samples) == false ||
        field_u32(object, @"depth_bits", &target->depth_bits) == false ||
        field_u32(object, @"stencil_bits", &target->stencil_bits) == false ||
        field_bool(object, @"srgb", &target->srgb) == false ||
        field_u32_array(object, @"color_bits", target->color_bits, 4) == false) {
        return fail(reason, size, @"target is missing a required field");
    }
    /* Attachments are only representable together with the pre-draw contents
       that were actually observed. Asking for one without its seed would mean
       inventing it. */
    if (target->depth_bits > 0 &&
        field_float(object, @"initial_depth", &target->initial_depth) == false) {
        return fail(reason, size, @"target has a depth attachment but no captured depth seed");
    }
    if (target->stencil_bits > 0) {
        uint32_t stencil = 0;
        if (field_u32(object, @"initial_stencil", &stencil) == false || stencil > 255u) {
            return fail(reason, size,
                        @"target has a stencil attachment but no captured stencil seed");
        }
        target->initial_stencil = (uint8_t)stencil;
    }
    NSDictionary *seed = object[@"initial_color"];
    if (![seed isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"target has no initial colour description");
    }
    NSString *layout = field_string(seed, @"layout");
    NSString *origin = field_string(seed, @"origin");
    if (parse_layout(layout, &target->initial_layout) == false ||
        parse_origin(origin, &target->initial_origin) == false) {
        return fail(reason, size, @"target initial colour layout or origin is invalid");
    }
    if (resource_bytes(loader, seed, @"blob", &target->initial_color) == false) {
        return fail(reason, size, @"target initial colour blob is undeclared");
    }
    return EU4_OK;
}

static Eu4Status load_program(Eu4Loader *loader, NSDictionary *object,
                              Eu4Program *program, char *reason, size_t size) {
    NSDictionary *vertex = object[@"vertex"];
    NSDictionary *fragment = object[@"fragment"];
    if (![vertex isKindOfClass:NSDictionary.class] ||
        ![fragment isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"program is missing a vertex or fragment stage");
    }
    if (resource_bytes(loader, vertex, @"source", &program->vertex) == false ||
        resource_bytes(loader, fragment, @"source", &program->fragment) == false) {
        return fail(reason, size, @"program references an undeclared shader source");
    }
    snprintf(program->vertex_identity, EU4_HASH_CAP, "%s",
             sha256_hex(program->vertex.data, program->vertex.size).UTF8String);
    snprintf(program->fragment_identity, EU4_HASH_CAP, "%s",
             sha256_hex(program->fragment.data, program->fragment.size).UTF8String);
    NSDictionary *constants = object[@"constants"];
    if (constants != nil) {
        if (![constants isKindOfClass:NSDictionary.class]) {
            return fail(reason, size, @"program constants descriptor is not an object");
        }
        if (resource_bytes(loader, constants, @"blob", &program->constants) == false ||
            field_u32(constants, @"binding", &program->constants_binding) == false ||
            field_u32(constants, @"consumed_bytes", &program->constants_consumed) == false) {
            return fail(reason, size, @"program constants descriptor is incomplete");
        }
    }
    return EU4_OK;
}

static bool valid_name(const char *name) {
    return name[0] != 0 && memchr(name, 0, EU4_NAME_CAP) != NULL;
}

static Eu4Status load_attributes(Eu4Loader *loader, NSArray *records,
                                 Eu4Attribute **out, size_t *count,
                                 char *reason, size_t size) {
    if (records == nil) return EU4_OK;
    Eu4Attribute *items = (Eu4Attribute *)calloc(records.count ? records.count : 1, sizeof(Eu4Attribute));
    if (items == NULL) return fail(reason, size, @"out of memory");
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4Attribute *item = &items[i];
        if (![record isKindOfClass:NSDictionary.class]) {
            free(items);
            return fail(reason, size, @"attribute record is not an object");
        }
        if (field_u32(record, @"location", &item->location) == false ||
            field_bool(record, @"enabled", &item->enabled) == false ||
            field_bool(record, @"normalized", &item->normalized) == false ||
            field_bool(record, @"integer", &item->integer) == false ||
            field_u32(record, @"components", &item->components) == false ||
            field_u32(record, @"gl_type", &item->gl_type) == false ||
            field_i32(record, @"stride", &item->stride) == false ||
            field_i32(record, @"offset", &item->offset) == false ||
            field_u32(record, @"divisor", &item->divisor) == false) {
            free(items);
            return fail(reason, size, @"attribute %lu is missing a required field",
                        (unsigned long)i);
        }
        if (record[@"name"] != nil &&
            field_name(record, @"name", item->name, sizeof(item->name)) == false) {
            free(items);
            return fail(reason, size, @"attribute %lu has an invalid name",
                        (unsigned long)i);
        }
        if (resource_bytes(loader, record, @"buffer", &item->buffer) == false) {
            free(items);
            return fail(reason, size, @"attribute %lu references an undeclared buffer",
                        (unsigned long)i);
        }
    }
    *out = items;
    *count = records.count;
    return EU4_OK;
}

static Eu4Status load_uniforms(Eu4Loader *loader, NSArray *records,
                               Eu4Uniform **out, size_t *count,
                               char *reason, size_t size) {
    if (records == nil) return EU4_OK;
    Eu4Uniform *items = (Eu4Uniform *)calloc(records.count ? records.count : 1, sizeof(Eu4Uniform));
    if (items == NULL) return fail(reason, size, @"out of memory");
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4Uniform *item = &items[i];
        NSString *type = nil;
        if (![record isKindOfClass:NSDictionary.class] ||
            field_name(record, @"name", item->name, sizeof(item->name)) == false ||
            field_u32(record, @"components", &item->components) == false ||
            field_u32(record, @"elements", &item->elements) == false) {
            free(items);
            return fail(reason, size, @"uniform %lu is missing a required field",
                        (unsigned long)i);
        }
        type = field_string(record, @"type");
        if ([type isEqualToString:@"float"] == NO) {
            free(items);
            return unsupported(reason, size, @"uniform %lu has an unsupported type",
                               (unsigned long)i);
        }
        if (resource_bytes(loader, record, @"buffer", &item->data) == false) {
            free(items);
            return fail(reason, size, @"uniform %lu references an undeclared buffer",
                        (unsigned long)i);
        }
    }
    *out = items;
    *count = records.count;
    return EU4_OK;
}

static Eu4Status load_levels(Eu4Loader *loader, NSArray *records,
                             Eu4TextureLevel **out, size_t *count,
                             char *reason, size_t size) {
    if (records == nil || records.count == 0) {
        return fail(reason, size, @"texture has no levels");
    }
    Eu4TextureLevel *items = (Eu4TextureLevel *)calloc(records.count, sizeof(Eu4TextureLevel));
    if (items == NULL) return fail(reason, size, @"out of memory");
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4TextureLevel *item = &items[i];
        NSString *layout = nil;
        if (![record isKindOfClass:NSDictionary.class] ||
            field_u32(record, @"level", &item->level) == false ||
            field_u32(record, @"width", &item->width) == false ||
            field_u32(record, @"height", &item->height) == false ||
            field_u32(record, @"internal_format", &item->internal_format) == false ||
            field_u32(record, @"row_stride", &item->row_stride) == false ||
            field_bool(record, @"compressed", &item->compressed) == false) {
            free(items);
            return fail(reason, size, @"texture level %lu is missing a required field",
                        (unsigned long)i);
        }
        layout = field_string(record, @"layout");
        if (parse_layout(layout, &item->layout) == false) {
            free(items);
            return fail(reason, size, @"texture level %lu has an invalid layout",
                        (unsigned long)i);
        }
        if (resource_bytes(loader, record, @"data", &item->data) == false) {
            free(items);
            return fail(reason, size, @"texture level %lu references an undeclared blob",
                        (unsigned long)i);
        }
    }
    *out = items;
    *count = records.count;
    return EU4_OK;
}

static Eu4Status load_textures(Eu4Loader *loader, NSArray *records,
                               Eu4Texture **out, size_t *count,
                               char *reason, size_t size) {
    if (records == nil) return EU4_OK;
    Eu4Texture *items = (Eu4Texture *)calloc(records.count ? records.count : 1, sizeof(Eu4Texture));
    if (items == NULL) return fail(reason, size, @"out of memory");
    /* Hand the array to the workload immediately: every later failure is then
       released by eu4_workload_release() together with the loaded levels. */
    *out = items;
    *count = records.count;
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4Texture *item = &items[i];
        Eu4Status status = EU4_OK;
        NSString *target = nil;
        NSDictionary *gl_sampler = nil;
        if (![record isKindOfClass:NSDictionary.class] ||
            field_u32(record, @"unit", &item->unit) == false ||
            field_u32(record, @"target", &item->target) == false ||
            field_u32(record, @"min_filter", &item->min_filter) == false ||
            field_u32(record, @"mag_filter", &item->mag_filter) == false ||
            field_u32(record, @"wrap_s", &item->wrap_s) == false ||
            field_u32(record, @"wrap_t", &item->wrap_t) == false) {
            return fail(reason, size, @"texture %lu is missing a required field",
                        (unsigned long)i);
        }
        item->wrap_r = item->wrap_t;
        if (record[@"gl_sampler"] != nil) {
            gl_sampler = record[@"gl_sampler"];
            if (![gl_sampler isKindOfClass:NSDictionary.class] ||
                field_u32(gl_sampler, @"wrap_r", &item->wrap_r) == false ||
                field_float(gl_sampler, @"min_lod", &item->min_lod) == false ||
                field_float(gl_sampler, @"max_lod", &item->max_lod) == false ||
                field_float(gl_sampler, @"lod_bias", &item->lod_bias) == false ||
                field_i32(gl_sampler, @"base_level", &item->base_level) == false ||
                field_i32(gl_sampler, @"max_level", &item->max_level) == false ||
                field_u32(gl_sampler, @"compare_mode", &item->compare_mode) == false ||
                field_u32(gl_sampler, @"compare_func", &item->compare_func) == false ||
                field_float(gl_sampler, @"anisotropy", &item->anisotropy) == false) {
                    return fail(reason, size, @"texture %lu has an incomplete gl_sampler group",
                            (unsigned long)i);
            }
            item->gl_sampler_captured = true;
        }
        target = field_string(record, @"target_name");
        if (item->target == GL_TEXTURE_2D && target != nil &&
            [target isEqualToString:@"2D"] == NO) {
            return fail(reason, size, @"texture %lu target disagrees with target_name",
                        (unsigned long)i);
        }
        status = load_levels(loader, field_array(record, @"levels"), &item->levels,
                             &item->level_count, reason, size);
        if (status != EU4_OK) {
            return status;
        }
    }
    return EU4_OK;
}

static Eu4Status load_samplers(NSArray *records, Eu4SamplerBinding **out,
                               size_t *count, char *reason, size_t size) {
    if (records == nil) return EU4_OK;
    Eu4SamplerBinding *items = (Eu4SamplerBinding *)calloc(records.count ? records.count : 1,
                                      sizeof(Eu4SamplerBinding));
    if (items == NULL) return fail(reason, size, @"out of memory");
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4SamplerBinding *item = &items[i];
        if (![record isKindOfClass:NSDictionary.class] ||
            field_name(record, @"name", item->name, sizeof(item->name)) == false ||
            field_u32(record, @"unit", &item->unit) == false) {
            free(items);
            return fail(reason, size, @"sampler %lu is missing a required field",
                        (unsigned long)i);
        }
    }
    *out = items;
    *count = records.count;
    return EU4_OK;
}

/* State that both backends consume, plus an optional `gl_state` group holding
 * the GL-specific restore extras. A workload whose captured state does not
 * include that group is still a complete description of the draw's portable
 * state; the OpenGL backend refuses it rather than applying defaults. */
static Eu4Status load_state(NSDictionary *object, Eu4State *state,
                            char *reason, size_t size) {
    NSDictionary *blend = object[@"blend"];
    NSDictionary *depth = object[@"depth"];
    NSDictionary *stencil = object[@"stencil"];
    NSDictionary *cull = object[@"cull"];
    NSDictionary *scissor = object[@"scissor"];
    if (![blend isKindOfClass:NSDictionary.class] ||
        ![depth isKindOfClass:NSDictionary.class] ||
        ![stencil isKindOfClass:NSDictionary.class] ||
        ![cull isKindOfClass:NSDictionary.class] ||
        ![scissor isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"state is missing a required group");
    }
    if (field_bool(blend, @"enabled", &state->blend) == false ||
        field_u32(blend, @"src_rgb", &state->blend_src_rgb) == false ||
        field_u32(blend, @"dst_rgb", &state->blend_dst_rgb) == false ||
        field_u32(blend, @"src_alpha", &state->blend_src_alpha) == false ||
        field_u32(blend, @"dst_alpha", &state->blend_dst_alpha) == false ||
        field_u32(blend, @"eq_rgb", &state->blend_eq_rgb) == false ||
        field_u32(blend, @"eq_alpha", &state->blend_eq_alpha) == false) {
        return fail(reason, size, @"blend state is incomplete");
    }
    uint32_t mask[4] = {0, 0, 0, 0};
    if (field_u32_array(object, @"color_mask", mask, 4) == false) {
        return fail(reason, size, @"colour mask is missing");
    }
    for (int i = 0; i < 4; i++) state->color_mask[i] = mask[i] ? 1 : 0;
    if (field_bool(depth, @"test", &state->depth_test) == false ||
        field_u32(depth, @"func", &state->depth_func) == false ||
        field_bool(depth, @"write", &state->depth_write) == false) {
        return fail(reason, size, @"depth state is incomplete");
    }
    if (field_bool(stencil, @"test", &state->stencil_test) == false) {
        return fail(reason, size, @"stencil state is incomplete");
    }
    if (field_bool(cull, @"enabled", &state->cull) == false) {
        return fail(reason, size, @"cull state is incomplete");
    }
    if (cull[@"effect_unobserved"] != nil &&
        field_bool(cull, @"effect_unobserved", &state->cull_effect_unobserved) == false) {
        return fail(reason, size, @"cull effect_unobserved is not a boolean");
    }
    if (field_bool(scissor, @"enabled", &state->scissor) == false ||
        field_i32_array(scissor, @"box", state->scissor_box, 4) == false) {
        return fail(reason, size, @"scissor state is incomplete");
    }
    if (field_i32_array(object, @"viewport", state->viewport, 4) == false) {
        return fail(reason, size, @"viewport is missing");
    }

    NSDictionary *extras = object[@"gl_state"];
    if (extras == nil) return EU4_OK;
    if (![extras isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"gl_state is not an object");
    }
    NSDictionary *polygon = extras[@"polygon"];
    NSDictionary *alpha = extras[@"alpha_test"];
    NSDictionary *logic = extras[@"logic_op"];
    NSDictionary *stencil_state = extras[@"stencil"];
    NSDictionary *cull_state = extras[@"cull"];
    NSDictionary *depth_state = extras[@"depth"];
    if (![polygon isKindOfClass:NSDictionary.class] ||
        ![alpha isKindOfClass:NSDictionary.class] ||
        ![logic isKindOfClass:NSDictionary.class] ||
        ![stencil_state isKindOfClass:NSDictionary.class] ||
        ![cull_state isKindOfClass:NSDictionary.class] ||
        ![depth_state isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"gl_state is missing a required group");
    }
    uint32_t modes[2] = {0, 0};
    if (field_u32_array(polygon, @"mode", modes, 2) == false ||
        field_bool(polygon, @"offset_fill", &state->polygon_offset_fill) == false ||
        field_float(polygon, @"offset_factor", &state->polygon_offset_factor) == false ||
        field_float(polygon, @"offset_units", &state->polygon_offset_units) == false) {
        return fail(reason, size, @"polygon state is incomplete");
    }
    state->polygon_mode_front = modes[0];
    state->polygon_mode_back = modes[1];
    if (field_bool(alpha, @"enabled", &state->alpha_test) == false ||
        field_u32(alpha, @"func", &state->alpha_func) == false ||
        field_float(alpha, @"ref", &state->alpha_ref) == false) {
        return fail(reason, size, @"alpha test state is incomplete");
    }
    if (field_bool(extras, @"dither", &state->dither) == false ||
        field_bool(extras, @"multisample", &state->multisample) == false ||
        field_bool(extras, @"framebuffer_srgb", &state->framebuffer_srgb) == false ||
        field_bool(logic, @"enabled", &state->logic_op) == false ||
        field_u32(logic, @"mode", &state->logic_mode) == false ||
        field_u32(cull_state, @"mode", &state->cull_mode) == false ||
        field_u32(cull_state, @"front", &state->front_face) == false) {
        return fail(reason, size, @"gl_state is incomplete");
    }
    if (field_float(depth_state, @"near", &state->depth_range[0]) == false ||
        field_float(depth_state, @"far", &state->depth_range[1]) == false ||
        field_u32(stencil_state, @"func", &state->stencil_func) == false ||
        field_i32(stencil_state, @"ref", &state->stencil_ref) == false ||
        field_u32(stencil_state, @"value_mask", &state->stencil_value_mask) == false ||
        field_u32(stencil_state, @"write_mask", &state->stencil_write_mask) == false ||
        field_u32(stencil_state, @"fail", &state->stencil_fail) == false ||
        field_u32(stencil_state, @"zfail", &state->stencil_zfail) == false ||
        field_u32(stencil_state, @"zpass", &state->stencil_zpass) == false) {
        return fail(reason, size, @"gl_state state groups are incomplete");
    }
    state->gl_captured = true;
    return EU4_OK;
}

static Eu4Status load_draw(id object, Eu4Draw *draw, char *reason, size_t size) {
    if (![object isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"workload has no draw description");
    }
    if (field_u32(object, @"mode", &draw->mode) == false ||
        field_i32(object, @"first", &draw->first) == false ||
        field_u32(object, @"count", &draw->count) == false ||
        field_bool(object, @"indexed", &draw->indexed) == false ||
        field_i32(object, @"base_vertex", &draw->base_vertex) == false ||
        field_u32(object, @"instance_count", &draw->instance_count) == false) {
        return fail(reason, size, @"draw is missing a required field");
    }
    return EU4_OK;
}

/* Typed invariants that hold for any workload, however it was obtained. */
static bool valid_bytes(Eu4Bytes bytes) {
    return bytes.size == 0 || bytes.data != NULL;
}

static bool known_layout(Eu4Layout layout) {
    return layout == EU4_LAYOUT_RGBA8 || layout == EU4_LAYOUT_BGRA8;
}

/* A supplied identity must describe the bytes actually handed to the backend. */
static bool identity_matches(const char *identity, Eu4Bytes source) {
    if (identity[0] == 0) return true;
    if (source.data == NULL || source.size == 0) return false;
    char calculated[EU4_HASH_CAP] = {0};
    snprintf(calculated, sizeof(calculated), "%s",
             sha256_hex(source.data, source.size).UTF8String);
    return memcmp(identity, calculated, sizeof(calculated)) == 0;
}

/* Typed invariants that hold for any workload, however it was obtained. This
 * function is the authority for what the maintained backends can render; the
 * serialized loader only decodes its input format. */
Eu4Status eu4_workload_validate(const Eu4Workload *workload, char *reason,
                                size_t reason_size) {
    if (workload == NULL) {
        return fail(reason, reason_size, @"no workload was supplied");
    }
    const Eu4Target *target = &workload->target;
    if (target->width == 0 || target->height == 0) {
        return fail(reason, reason_size, @"target has a zero extent");
    }
    /* Both dimensions become signed GL parameters, so they must fit that domain
       before any byte count is derived from them. */
    if (target->width > INT32_MAX || target->height > INT32_MAX) {
        return fail(reason, reason_size,
                    @"target extent exceeds the native GL dimension domain");
    }
    if (target->samples == 0) {
        return fail(reason, reason_size, @"target has a zero sample count");
    }
    if (target->samples != 1) {
        return unsupported(reason, reason_size,
                           @"only single-sample targets are reconstructed");
    }
    if (target->internal_format != 0x8058u) {
        return unsupported(reason, reason_size,
                           @"target internal format 0x%x is not reconstructed",
                           target->internal_format);
    }
    if (!known_layout(target->initial_layout) ||
        (target->initial_origin != EU4_ORIGIN_LOWER_LEFT &&
         target->initial_origin != EU4_ORIGIN_TOP_LEFT)) {
        return fail(reason, reason_size,
                    @"target initial colour layout or origin is not a known value");
    }
    if (target->width > SIZE_MAX / 4u / target->height) {
        return fail(reason, reason_size, @"target extent overflows its byte count");
    }
    size_t seed_bytes = (size_t)target->width * target->height * 4u;
    /* The seed image is required input, never an implicit clear. */
    if (target->initial_color.data == NULL || target->initial_color.size != seed_bytes) {
        return fail(reason, reason_size,
                    @"target initial colour is not a %ux%u image",
                    target->width, target->height);
    }
    if (target->depth_bits > 0 && !(target->initial_depth >= 0.0f &&
                                    target->initial_depth <= 1.0f)) {
        return fail(reason, reason_size, @"depth seed is outside [0,1]");
    }
    if (workload->program.vertex.size == 0 || workload->program.vertex.data == NULL ||
        workload->program.fragment.size == 0 ||
        workload->program.fragment.data == NULL) {
        return fail(reason, reason_size, @"program is missing a shader source");
    }
    if (workload->program.vertex.size > INT32_MAX ||
        workload->program.fragment.size > INT32_MAX) {
        return fail(reason, reason_size,
                    @"shader source exceeds the signed GL source length");
    }
    if (!valid_bytes(workload->program.constants)) {
        return fail(reason, reason_size, @"constant block has no backing storage");
    }
    if (workload->program.constants_consumed > workload->program.constants.size) {
        return fail(reason, reason_size, @"program consumes more constant bytes than it has");
    }
    if (!identity_matches(workload->program.vertex_identity, workload->program.vertex) ||
        !identity_matches(workload->program.fragment_identity,
                          workload->program.fragment)) {
        return fail(reason, reason_size,
                    @"a supplied shader identity does not match the shader bytes");
    }
    if (workload->attribute_count > 0 && workload->attributes == NULL) {
        return fail(reason, reason_size, @"attribute descriptors are missing");
    }
    if (workload->uniform_count > 0 && workload->uniforms == NULL) {
        return fail(reason, reason_size, @"uniform descriptors are missing");
    }
    if (workload->texture_count > 0 && workload->textures == NULL) {
        return fail(reason, reason_size, @"texture descriptors are missing");
    }
    if (workload->sampler_count > 0 && workload->samplers == NULL) {
        return fail(reason, reason_size, @"sampler descriptors are missing");
    }
    if (workload->attribute_count == 0) {
        return unsupported(reason, reason_size, @"the draw declares no vertex attributes");
    }
    if (workload->draw.count == 0) {
        return fail(reason, reason_size, @"draw has a zero vertex count");
    }
    if (workload->draw.instance_count == 0) {
        return fail(reason, reason_size, @"draw has a zero instance count");
    }
    if (workload->draw.first < 0) {
        return fail(reason, reason_size, @"draw has a negative first vertex");
    }
    if (workload->draw.mode > 6u) {
        return unsupported(reason, reason_size, @"draw mode %u is not reconstructed",
                           workload->draw.mode);
    }
    if (workload->draw.indexed) {
        return unsupported(reason, reason_size, @"indexed draws are not implemented");
    }
    if (workload->draw.instance_count != 1) {
        return unsupported(reason, reason_size, @"instanced draws are not implemented");
    }
    if (workload->draw.base_vertex != 0) {
        return unsupported(reason, reason_size,
                           @"rebased vertex ranges are not supported");
    }
    if (workload->draw.count > INT32_MAX ||
        (uint64_t)workload->draw.first + workload->draw.count >
            (uint64_t)INT32_MAX + 1u) {
        return fail(reason, reason_size,
                    @"draw range exceeds the signed GL parameter domain");
    }
    uint64_t vertices = (uint64_t)workload->draw.first + workload->draw.count;
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        for (size_t j = 0; j < i; j++) {
            if (workload->attributes[j].location == item->location) {
                return fail(reason, reason_size,
                            @"duplicate attribute location %u", item->location);
            }
        }
        if (memchr(item->name, 0, sizeof(item->name)) == NULL) {
            return fail(reason, reason_size,
                        @"attribute %zu name is not terminated", i);
        }
        if (item->components < 1 || item->components > 4) {
            return fail(reason, reason_size,
                        @"attribute %zu has an invalid component count", i);
        }
        if (eu4_gfx_gl_type_size(item->gl_type) == 0) {
            return unsupported(reason, reason_size,
                               @"attribute %zu type 0x%x is not reconstructed", i,
                               item->gl_type);
        }
        if (item->integer || item->divisor != 0) {
            return unsupported(reason, reason_size,
                               @"attribute %zu is integer- or instance-rate", i);
        }
        if (!valid_bytes(item->buffer)) {
            return fail(reason, reason_size,
                        @"attribute %zu has no backing storage", i);
        }
        if (item->enabled == false) continue;
        if (item->stride <= 0) {
            return fail(reason, reason_size,
                        @"enabled attribute %zu has a non-positive stride", i);
        }
        if (item->offset < 0) {
            return fail(reason, reason_size,
                        @"enabled attribute %zu has a negative offset", i);
        }
        uint64_t last = (vertices - 1) * (uint64_t)item->stride +
                        (uint64_t)item->offset +
                        (uint64_t)item->components * (uint64_t)eu4_gfx_gl_type_size(item->gl_type);
        if (last > item->buffer.size) {
            return fail(reason, reason_size,
                        @"attribute %zu span runs past its buffer (%llu > %zu)", i,
                        (unsigned long long)last, item->buffer.size);
        }
    }
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        if (!valid_name(uniform->name)) {
            return fail(reason, reason_size,
                        @"uniform %zu has an empty or unterminated name", i);
        }
        for (size_t j = 0; j < i; j++) {
            if (strcmp(workload->uniforms[j].name, uniform->name) == 0) {
                return fail(reason, reason_size, @"duplicate uniform name %s",
                            uniform->name);
            }
        }
        if (uniform->components < 1 || uniform->components > 4 ||
            uniform->elements < 1 || uniform->elements > INT32_MAX) {
            return fail(reason, reason_size, @"uniform %s has an invalid extent",
                        uniform->name);
        }
        if (uniform->data.data == NULL) {
            return fail(reason, reason_size, @"uniform %s has no backing storage",
                        uniform->name);
        }
        if (uniform->data.size !=
            (size_t)uniform->components * uniform->elements * 4u) {
            return fail(reason, reason_size, @"uniform %s payload size is inconsistent",
                        uniform->name);
        }
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        for (size_t j = 0; j < i; j++) {
            if (workload->textures[j].unit == texture->unit) {
                return fail(reason, reason_size,
                            @"duplicate texture unit %u", texture->unit);
            }
        }
        if (texture->target != 0x0DE1u) {
            return unsupported(reason, reason_size,
                               @"texture unit %u target 0x%x is not reconstructed",
                               texture->unit, texture->target);
        }
        if (texture->level_count == 0 || texture->levels == NULL) {
            return fail(reason, reason_size, @"texture unit %u has no levels",
                        texture->unit);
        }
        for (size_t j = 0; j < texture->level_count; j++) {
            for (size_t k = 0; k < j; k++) {
                if (texture->levels[k].level == texture->levels[j].level) {
                    return fail(reason, reason_size,
                                @"texture unit %u has duplicate mipmap level %u",
                                texture->unit, texture->levels[j].level);
                }
            }
        }
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            if (level->compressed) {
                return unsupported(reason, reason_size,
                                   @"compressed texture levels are not reconstructed");
            }
            if (level->internal_format != 0x8058u && level->internal_format != 0x8C43u) {
                return unsupported(reason, reason_size,
                                   @"texture internal format 0x%x is not reconstructed",
                                   level->internal_format);
            }
            if (level->width == 0 || level->height == 0 ||
                level->width > INT32_MAX || level->height > INT32_MAX) {
                return fail(reason, reason_size,
                            @"texture level has an invalid or unrepresentable extent");
            }
            if (!known_layout(level->layout) || level->data.data == NULL) {
                return fail(reason, reason_size,
                            @"texture level has no usable layout or backing storage");
            }
            if ((uint64_t)level->width * 4u != level->row_stride) {
                return fail(reason, reason_size,
                            @"texture level row stride disagrees with its width");
            }
            if (level->data.size <
                (uint64_t)level->row_stride * level->height) {
                return fail(reason, reason_size, @"texture level payload is too small");
            }
        }
    }
    for (size_t i = 0; i < workload->sampler_count; i++) {
        const Eu4SamplerBinding *sampler = &workload->samplers[i];
        if (!valid_name(sampler->name)) {
            return fail(reason, reason_size,
                        @"sampler %zu has an empty or unterminated name", i);
        }
        for (size_t j = 0; j < i; j++) {
            if (strcmp(workload->samplers[j].name, sampler->name) == 0) {
                return fail(reason, reason_size, @"duplicate sampler name %s",
                            sampler->name);
            }
        }
        for (size_t j = 0; j < workload->uniform_count; j++) {
            if (strcmp(workload->uniforms[j].name, sampler->name) == 0) {
                return fail(reason, reason_size,
                            @"sampler %s conflicts with a uniform name",
                            sampler->name);
            }
        }
        bool tracked = false;
        for (size_t j = 0; j < workload->texture_count; j++) {
            if (workload->textures[j].unit == workload->samplers[i].unit) tracked = true;
        }
        if (tracked == false) {
            return fail(reason, reason_size,
                        @"sampler %s names an untracked texture unit",
                        workload->samplers[i].name);
        }
    }
    if (workload->state.viewport[2] <= 0 || workload->state.viewport[3] <= 0) {
        return fail(reason, reason_size, @"viewport has an invalid extent");
    }
    if (workload->state.scissor &&
        (workload->state.scissor_box[0] < 0 || workload->state.scissor_box[1] < 0 ||
         workload->state.scissor_box[2] < 0 || workload->state.scissor_box[3] < 0)) {
        return fail(reason, reason_size, @"scissor box is negative");
    }
    return EU4_OK;
}

Eu4Status eu4_workload_load(const char *input_dir, Eu4Workload *workload,
                            char *reason, size_t reason_size) {
    if (input_dir == NULL || workload == NULL) {
        return fail(reason, reason_size, @"no input directory");
    }
    memset(workload, 0, sizeof(*workload));
    if (reason != NULL && reason_size > 0) reason[0] = 0;

    @autoreleasepool {
        NSString *directory = [NSString stringWithUTF8String:input_dir];
        NSData *body = [NSData dataWithContentsOfFile:
                        [directory stringByAppendingPathComponent:@"workload.json"]];
        if (body == nil) {
            return fail(reason, reason_size, @"workload.json is unreadable");
        }
        NSError *error = nil;
        id parsed = [NSJSONSerialization JSONObjectWithData:body options:0 error:&error];
        if (![parsed isKindOfClass:NSDictionary.class]) {
            return fail(reason, reason_size, @"workload.json is not a JSON object");
        }
        NSDictionary *root = parsed;
        uint32_t version = 0;
        if (field_u32(root, @"format_version", &version) == false || version != 1u) {
            return fail(reason, reason_size, @"unsupported workload format version");
        }

        Eu4Loader loader = {
            .directory = directory,
            .by_id = [NSMutableDictionary dictionary],
        };
        workload->owner = (void *)CFBridgingRetain(loader.by_id);

        for (NSString *collection in @[@"attributes", @"uniforms", @"textures",
                                       @"samplers"]) {
            if (field_array(root, collection) == nil) {
                return fail(reason, reason_size,
                            @"%@ is missing or is not a JSON array", collection);
            }
        }

        NSArray *resources = field_array(root, @"resources");
        if (resources == nil || resources.count == 0) {
            return fail(reason, reason_size, @"workload declares no resources");
        }
        for (NSUInteger i = 0; i < resources.count; i++) {
            if (![resources[i] isKindOfClass:NSDictionary.class]) {
                return fail(reason, reason_size, @"resource record is not an object");
            }
            Eu4Status status = load_resource(&loader, resources[i], reason,
                                             reason_size);
            if (status != EU4_OK) return status;
        }

        NSDictionary *target = root[@"target"];
        if (![target isKindOfClass:NSDictionary.class]) {
            return fail(reason, reason_size, @"workload has no target");
        }
        Eu4Status status = load_target(&loader, target, &workload->target,
                                       reason, reason_size);
        if (status != EU4_OK) return status;

        NSDictionary *program = root[@"program"];
        if (![program isKindOfClass:NSDictionary.class]) {
            return fail(reason, reason_size, @"workload has no program");
        }
        status = load_program(&loader, program, &workload->program, reason, reason_size);
        if (status != EU4_OK) return status;

        status = load_attributes(&loader, field_array(root, @"attributes"),
                                 &workload->attributes, &workload->attribute_count,
                                 reason, reason_size);
        if (status != EU4_OK) return status;
        status = load_uniforms(&loader, field_array(root, @"uniforms"),
                              &workload->uniforms, &workload->uniform_count,
                              reason, reason_size);
        if (status != EU4_OK) return status;
        status = load_textures(&loader, field_array(root, @"textures"),
                              &workload->textures, &workload->texture_count,
                              reason, reason_size);
        if (status != EU4_OK) return status;
        status = load_samplers(field_array(root, @"samplers"), &workload->samplers,
                              &workload->sampler_count, reason, reason_size);
        if (status != EU4_OK) return status;

        NSDictionary *state = root[@"state"];
        if (![state isKindOfClass:NSDictionary.class]) {
            return fail(reason, reason_size, @"workload has no state");
        }
        status = load_state(state, &workload->state, reason, reason_size);
        if (status != EU4_OK) return status;

        status = load_draw(root[@"draw"], &workload->draw, reason, reason_size);
        if (status != EU4_OK) return status;
        status = eu4_workload_validate(workload, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

void eu4_workload_release(Eu4Workload *workload) {
    /* Only loader-owned storage is released; a directly constructed workload
       keeps producer ownership of its descriptors and byte views. */
    if (workload == NULL || workload->owner == NULL) return;
    free(workload->attributes);
    free(workload->uniforms);
    for (size_t i = 0; i < workload->texture_count; i++) {
        free(workload->textures[i].levels);
    }
    free(workload->textures);
    free(workload->samplers);
    CFBridgingRelease(workload->owner);
    memset(workload, 0, sizeof(*workload));
}

