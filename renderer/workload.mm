/* The single serialized-workload reader.
 *
 * Foundation parses the JSON; everything else is explicit validation. The
 * loader is deliberately the only place that knows the file format. Backends
 * see typed bytes and descriptors, never paths.
 *
 * The loader owns conversion and blob integrity. eu4_workload_validate() owns
 * the common typed invariants. Neither decides what a particular backend can
 * execute.
 */
#import <Foundation/Foundation.h>
#import <CommonCrypto/CommonDigest.h>

#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "draw_semantics.h"
#include "workload.h"

#define GL_TEXTURE_2D 0x0DE1u
#define GL_RGBA8 0x8058u
#define GL_SRGB8_ALPHA8 0x8C43u
#define GL_RGBA16F 0x881Au
#define GL_COMPRESSED_RGBA_S3TC_DXT5_EXT 0x83F3u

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

/* One numeric policy for scalars and fixed arrays: JSON numbers only (never
 * booleans), integral values in the represented range, finite floats. */
static bool is_json_number(id value) {
    return [value isKindOfClass:NSNumber.class] &&
           CFGetTypeID((__bridge CFTypeRef)value) != CFBooleanGetTypeID();
}

static bool decode_number(id value, uint32_t *out) {
    if (!is_json_number(value)) return false;
    double raw = [value doubleValue];
    if (raw < 0.0 || raw > 4294967295.0 || raw != floor(raw)) return false;
    *out = (uint32_t)raw;
    return true;
}

static bool decode_number(id value, int32_t *out) {
    if (!is_json_number(value)) return false;
    double raw = [value doubleValue];
    if (raw < -2147483648.0 || raw > 2147483647.0 || raw != floor(raw)) return false;
    *out = (int32_t)raw;
    return true;
}

static bool decode_number(id value, float *out) {
    if (!is_json_number(value)) return false;
    float converted = [value floatValue];
    if (!isfinite(converted)) return false;
    *out = converted;
    return true;
}

static bool decode_number(id value, bool *out) {
    if (![value isKindOfClass:@YES.class] && ![value isKindOfClass:@NO.class]) {
        return false;
    }
    *out = [value boolValue];
    return true;
}

template <class T>
static bool field(NSDictionary *object, NSString *key, T *out) {
    return decode_number(object[key], out);
}

static NSArray *field_array(NSDictionary *object, NSString *key) {
    id value = object[key];
    return [value isKindOfClass:NSArray.class] ? (NSArray *)value : nil;
}

template <class T>
static bool field_array_values(NSDictionary *object, NSString *key, T *out,
                               NSUInteger count) {
    NSArray *values = field_array(object, key);
    if (values == nil || values.count != count) return false;
    for (NSUInteger i = 0; i < count; i++) {
        if (!decode_number(values[i], &out[i])) return false;
    }
    return true;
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
    if ([text isEqualToString:@"RGBA16F"]) { *out = EU4_LAYOUT_RGBA16F; return true; }
    return false;
}

static bool parse_origin(NSString *text, Eu4Origin *out) {
    if ([text isEqualToString:@"lower_left"]) { *out = EU4_ORIGIN_LOWER_LEFT; return true; }
    if ([text isEqualToString:@"top_left"]) { *out = EU4_ORIGIN_TOP_LEFT; return true; }
    return false;
}

/* One SHA-256 implementation, writing hexadecimal directly so a native
 * producer can fill identities without an autorelease pool or Foundation. */
static void sha256_hex(const uint8_t *data, size_t size, char *out, size_t capacity) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    static const char hex[] = "0123456789abcdef";
    if (capacity < EU4_HASH_CAP) {
        if (capacity > 0) out[0] = 0;
        return;
    }
    CC_SHA256(data, (CC_LONG)size, digest);
    for (size_t i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        out[2 * i] = hex[digest[i] >> 4];
        out[2 * i + 1] = hex[digest[i] & 0x0Fu];
    }
    out[CC_SHA256_DIGEST_LENGTH * 2] = 0;
}

void eu4_workload_set_shader_identities(Eu4Program *program) {
    if (program == NULL) return;
    program->vertex_identity[0] = 0;
    program->fragment_identity[0] = 0;
    if (program->vertex.data != NULL && program->vertex.size > 0) {
        sha256_hex(program->vertex.data, program->vertex.size,
                   program->vertex_identity, sizeof(program->vertex_identity));
    }
    if (program->fragment.data != NULL && program->fragment.size > 0) {
        sha256_hex(program->fragment.data, program->fragment.size,
                   program->fragment_identity, sizeof(program->fragment_identity));
    }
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
    NSMutableDictionary *by_id;       /* resource id -> NSData, retained by owner */
    NSMutableDictionary *buffer_by_id; /* resource id -> workload buffer index */
    size_t buffer_capacity;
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
    if (field(record, @"bytes", &bytes) == false) {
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
    char calculated[EU4_HASH_CAP];
    sha256_hex((const uint8_t *)data.bytes, data.length, calculated, sizeof(calculated));
    if ([digest caseInsensitiveCompare:[NSString stringWithUTF8String:calculated]] != NSOrderedSame) {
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

/* Resolve a declared resource identity to a workload-local buffer index. The
 * mapping is by declared identity only: two resources with identical bytes stay
 * distinct, and repeated references to one identity share one buffer. */
static Eu4Status loader_buffer_index(Eu4Loader *loader, Eu4Workload *workload,
                                     NSString *identity, uint32_t *out,
                                     char *reason, size_t size) {
    if (identity.length == 0) {
        return fail(reason, size, @"a buffer reference has no resource identity");
    }
    NSNumber *existing = loader->buffer_by_id[identity];
    if (existing != nil) {
        *out = existing.unsignedIntValue;
        return EU4_OK;
    }
    NSData *data = loader->by_id[identity];
    if (data == nil) {
        return fail(reason, size, @"buffer resource %@ is not declared", identity);
    }
    if (workload->buffer_count >= loader->buffer_capacity) {
        return fail(reason, size, @"too many buffer resources");
    }
    size_t count = workload->buffer_count;
    workload->buffers[count].bytes.data = (const uint8_t *)data.bytes;
    workload->buffers[count].bytes.size = data.length;
    workload->buffer_count = count + 1;
    loader->buffer_by_id[identity] = @((uint32_t)count);
    *out = (uint32_t)count;
    return EU4_OK;
}

static Eu4Status load_target(Eu4Loader *loader, NSDictionary *object,
                             Eu4Target *target, char *reason, size_t size) {
    if (field(object, @"width", &target->width) == false ||
        field(object, @"height", &target->height) == false ||
        field(object, @"internal_format", &target->internal_format) == false ||
        field(object, @"samples", &target->samples) == false ||
        field(object, @"depth_bits", &target->depth_bits) == false ||
        field(object, @"stencil_bits", &target->stencil_bits) == false ||
        field(object, @"srgb", &target->srgb) == false ||
        field_array_values(object, @"color_bits", target->color_bits, 4) == false) {
        return fail(reason, size, @"target is missing a required field");
    }

    target->initialization = EU4_ATTACHMENT_SEED;
    NSString *initialization = field_string(object, @"initialization");
    if (object[@"initialization"] != nil && initialization == nil) {
        return fail(reason, size, @"target initialization is not a string");
    }
    if (initialization != nil) {
        if ([initialization isEqualToString:@"seed"]) {
            target->initialization = EU4_ATTACHMENT_SEED;
        } else if ([initialization isEqualToString:@"clear"]) {
            target->initialization = EU4_ATTACHMENT_CLEAR;
        } else if ([initialization isEqualToString:@"existing"]) {
            target->initialization = EU4_ATTACHMENT_EXISTING;
        } else {
            return fail(reason, size, @"target initialization %@ is unknown", initialization);
        }
    }

    /* Parse every supplied initialization field; eu4_workload_validate decides
     * whether the resulting combination is meaningful. */
    if (object[@"initial_color"] != nil) {
        NSDictionary *seed = object[@"initial_color"];
        if (![seed isKindOfClass:NSDictionary.class]) {
            return fail(reason, size, @"target initial colour is not an object");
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
    }
    if (object[@"clear_color"] != nil) {
        if (field_array_values(object, @"clear_color", target->initial_color_clear, 4) == false) {
            return fail(reason, size, @"target clear colour is not four numbers");
        }
        target->initial_color_clear_present = true;
    }
    id depth_seed = object[@"initial_depth"];
    if (depth_seed != nil) {
        if (field(object, @"initial_depth", &target->initial_depth) == false) {
            return fail(reason, size, @"target initial depth is not a number");
        }
        target->initial_depth_present = true;
    }
    id stencil_seed = object[@"initial_stencil"];
    if (stencil_seed != nil) {
        uint32_t stencil = 0;
        if (field(object, @"initial_stencil", &stencil) == false || stencil > 255u) {
            return fail(reason, size, @"target initial stencil is not a byte");
        }
        target->initial_stencil = (uint8_t)stencil;
        target->initial_stencil_present = true;
    }
    return EU4_OK;
}

static Eu4Status decode_constant_binding(Eu4Loader *loader, NSDictionary *object,
                                         Eu4ConstantBinding *binding, char *reason,
                                         size_t size) {
    if (![object isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"constant binding is not an object");
    }
    if (resource_bytes(loader, object, @"blob", &binding->data) == false) {
        return fail(reason, size, @"constant binding references an undeclared blob");
    }
    if (field(object, @"binding", &binding->binding) == false ||
        field(object, @"consumed_bytes", &binding->consumed_bytes) == false) {
        return fail(reason, size, @"constant binding is incomplete");
    }
    binding->stages = 0;
    if (object[@"stages"] != nil &&
        field(object, @"stages", &binding->stages) == false) {
        return fail(reason, size, @"constant binding stage mask is not a number");
    }
    return EU4_OK;
}

/* One collection decoder: array type, bounded allocation, record typing and
 * per-element decode. The callback owns only domain-specific decoding. */
template <class T, class Decode>
static Eu4Status decode_records(NSArray *records, T **out, size_t *count,
                                NSString *kind, Decode decode,
                                char *reason, size_t size) {
    if (records == nil) {
        return fail(reason, size, @"%@ must be an array", kind);
    }
    *count = records.count;
    if (*count == 0) return EU4_OK;
    T *items = (T *)calloc(*count, sizeof(T));
    if (items == NULL) return fail(reason, size, @"out of memory");
    *out = items;
    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        if (![record isKindOfClass:NSDictionary.class]) {
            return fail(reason, size, @"%@ %lu is not an object", kind,
                        (unsigned long)i);
        }
        Eu4Status status = decode(record, items[i], i);
        if (status != EU4_OK) return status;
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
    eu4_workload_set_shader_identities(program);

    id constants = object[@"constants"];
    if (constants == nil) return EU4_OK;
    NSArray *records = nil;
    if ([constants isKindOfClass:NSDictionary.class]) {
        records = @[constants];
    } else if ([constants isKindOfClass:NSArray.class]) {
        records = (NSArray *)constants;
    } else {
        return fail(reason, size, @"program constants is neither an object nor an array");
    }
    return decode_records(
        records, &program->constants, &program->constant_count,
        @"constant binding",
        [&](NSDictionary *record, Eu4ConstantBinding &binding, NSUInteger i) {
            return decode_constant_binding(loader, record, &binding, reason, size);
        },
        reason, size);
}

static Eu4Status load_attributes(Eu4Loader *loader, Eu4Workload *workload,
                                 NSArray *records, char *reason, size_t size) {
    return decode_records(
        records, &workload->attributes, &workload->attribute_count, @"attribute",
        [&](NSDictionary *record, Eu4Attribute &item, NSUInteger i) {
            if (field(record, @"location", &item.location) == false ||
                field(record, @"enabled", &item.enabled) == false ||
                field(record, @"normalized", &item.normalized) == false ||
                field(record, @"integer", &item.integer) == false ||
                field(record, @"components", &item.components) == false ||
                field(record, @"gl_type", &item.gl_type) == false ||
                field(record, @"stride", &item.stride) == false ||
                field(record, @"offset", &item.offset) == false ||
                field(record, @"divisor", &item.divisor) == false) {
                return fail(reason, size, @"attribute %lu is missing a required field",
                            (unsigned long)i);
            }
            if (record[@"name"] != nil &&
                field_name(record, @"name", item.name, sizeof(item.name)) == false) {
                return fail(reason, size, @"attribute %lu has an invalid name",
                            (unsigned long)i);
            }
            id buffer = record[@"buffer"];
            if (buffer != nil) {
                if (![buffer isKindOfClass:NSString.class]) {
                    return fail(reason, size,
                                @"attribute %lu buffer is not a resource id",
                                (unsigned long)i);
                }
                return loader_buffer_index(loader, workload, (NSString *)buffer,
                                           &item.buffer_index, reason, size);
            }
            if (item.enabled) {
                return fail(reason, size,
                            @"attribute %lu references an undeclared buffer",
                            (unsigned long)i);
            }
            item.buffer_index = EU4_NO_BUFFER;
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_uniforms(Eu4Loader *loader, Eu4Workload *workload,
                               NSArray *records, char *reason, size_t size) {
    return decode_records(
        records, &workload->uniforms, &workload->uniform_count, @"uniform",
        [&](NSDictionary *record, Eu4Uniform &item, NSUInteger i) {
            if (field_name(record, @"name", item.name, sizeof(item.name)) == false ||
                field(record, @"elements", &item.elements) == false) {
                return fail(reason, size, @"uniform %lu is missing a required field",
                            (unsigned long)i);
            }
            NSString *type = field_string(record, @"type");
            if ([type isEqualToString:@"float"]) {
                item.scalar = EU4_UNIFORM_FLOAT;
            } else if ([type isEqualToString:@"int"]) {
                item.scalar = EU4_UNIFORM_INT;
            } else if ([type isEqualToString:@"uint"]) {
                item.scalar = EU4_UNIFORM_UINT;
            } else if ([type isEqualToString:@"bool"]) {
                item.scalar = EU4_UNIFORM_BOOL;
            } else {
                return fail(reason, size, @"uniform %lu has an unknown type",
                            (unsigned long)i);
            }
            bool has_rows = record[@"rows"] != nil;
            bool has_columns = record[@"columns"] != nil;
            bool has_components = record[@"components"] != nil;
            if (has_rows) {
                if (has_components || !has_columns) {
                    return fail(reason, size,
                                @"uniform %lu mixes or omits its dimensional "
                                @"description", (unsigned long)i);
                }
                if (field(record, @"rows", &item.rows) == false ||
                    field(record, @"columns", &item.columns) == false) {
                    return fail(reason, size,
                                @"uniform %lu has an incomplete matrix extent",
                                (unsigned long)i);
                }
            } else {
                if (has_columns ||
                    field(record, @"components", &item.rows) == false) {
                    return fail(reason, size,
                                @"uniform %lu mixes or omits its dimensional "
                                @"description", (unsigned long)i);
                }
                item.columns = 1;
            }
            if (resource_bytes(loader, record, @"buffer", &item.data) == false) {
                return fail(reason, size,
                            @"uniform %lu references an undeclared buffer",
                            (unsigned long)i);
            }
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_levels(Eu4Loader *loader, NSArray *records,
                             Eu4TextureLevel **out, size_t *count,
                             char *reason, size_t size) {
    if (records.count == 0) return fail(reason, size, @"texture has no levels");
    return decode_records(
        records, out, count, @"texture level",
        [&](NSDictionary *record, Eu4TextureLevel &item, NSUInteger i) {
            if (field(record, @"level", &item.level) == false ||
                field(record, @"width", &item.width) == false ||
                field(record, @"height", &item.height) == false ||
                field(record, @"internal_format", &item.internal_format) == false ||
                field(record, @"row_stride", &item.row_stride) == false ||
                field(record, @"compressed", &item.compressed) == false) {
                return fail(reason, size,
                            @"texture level %lu is missing a required field",
                            (unsigned long)i);
            }
            NSString *layout = field_string(record, @"layout");
            if (parse_layout(layout, &item.layout) == false) {
                return fail(reason, size,
                            @"texture level %lu has an invalid layout",
                            (unsigned long)i);
            }
            if (resource_bytes(loader, record, @"data", &item.data) == false) {
                return fail(reason, size,
                            @"texture level %lu references an undeclared blob",
                            (unsigned long)i);
            }
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_textures(Eu4Loader *loader, Eu4Workload *workload,
                               NSArray *records, char *reason, size_t size) {
    if (records.count == 0) return EU4_OK;
    Eu4Texture *textures = (Eu4Texture *)calloc(records.count, sizeof(Eu4Texture));
    Eu4TextureBinding *bindings =
        (Eu4TextureBinding *)calloc(records.count, sizeof(Eu4TextureBinding));
    if (textures == NULL || bindings == NULL) {
        free(textures);
        free(bindings);
        return fail(reason, size, @"out of memory");
    }
    /* Hand both arrays to the workload immediately: every later failure is then
       released by eu4_workload_release() together with the loaded levels. */
    workload->textures = textures;
    workload->texture_count = records.count;
    workload->texture_bindings = bindings;
    workload->texture_binding_count = records.count;

    for (NSUInteger i = 0; i < records.count; i++) {
        NSDictionary *record = records[i];
        Eu4Texture *texture = &textures[i];
        Eu4TextureBinding *binding = &bindings[i];
        NSDictionary *gl_sampler = nil;
        NSString *target_name = nil;
        if (![record isKindOfClass:NSDictionary.class] ||
            field(record, @"unit", &binding->unit) == false ||
            field(record, @"target", &texture->target) == false ||
            field(record, @"min_filter", &binding->sampler.min_filter) == false ||
            field(record, @"mag_filter", &binding->sampler.mag_filter) == false ||
            field(record, @"wrap_s", &binding->sampler.wrap_s) == false ||
            field(record, @"wrap_t", &binding->sampler.wrap_t) == false) {
            return fail(reason, size, @"texture %lu is missing a required field",
                        (unsigned long)i);
        }
        binding->texture_index = (uint32_t)i;
        binding->sampler.wrap_r = binding->sampler.wrap_t;
        if (record[@"gl_sampler"] != nil) {
            gl_sampler = record[@"gl_sampler"];
            if (![gl_sampler isKindOfClass:NSDictionary.class] ||
                field(gl_sampler, @"wrap_r", &binding->sampler.wrap_r) == false ||
                field(gl_sampler, @"min_lod", &binding->sampler.min_lod) == false ||
                field(gl_sampler, @"max_lod", &binding->sampler.max_lod) == false ||
                field(gl_sampler, @"lod_bias", &binding->sampler.lod_bias) == false ||
                field(gl_sampler, @"base_level", &texture->base_level) == false ||
                field(gl_sampler, @"max_level", &texture->max_level) == false ||
                field(gl_sampler, @"compare_mode", &binding->sampler.compare_mode) == false ||
                field(gl_sampler, @"compare_func", &binding->sampler.compare_func) == false ||
                field(gl_sampler, @"anisotropy", &binding->sampler.anisotropy) == false) {
                return fail(reason, size, @"texture %lu has an incomplete gl_sampler group",
                            (unsigned long)i);
            }
            binding->sampler.gl_sampler_captured = true;
        }
        target_name = field_string(record, @"target_name");
        if (texture->target == GL_TEXTURE_2D) {
            if (target_name != nil && [target_name isEqualToString:@"2D"] == NO) {
                return fail(reason, size, @"texture %lu target disagrees with target_name",
                            (unsigned long)i);
            }
        }
        Eu4Status status = load_levels(loader, field_array(record, @"levels"),
                                       &texture->levels, &texture->level_count,
                                       reason, size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static Eu4Status load_samplers(NSArray *records, Eu4SamplerBinding **out,
                               size_t *count, char *reason, size_t size) {
    return decode_records(
        records, out, count, @"sampler",
        [&](NSDictionary *record, Eu4SamplerBinding &item, NSUInteger i) {
            if (field_name(record, @"name", item.name, sizeof(item.name)) == false ||
                field(record, @"unit", &item.unit) == false) {
                return fail(reason, size, @"sampler %lu is missing a required field",
                            (unsigned long)i);
            }
            return EU4_OK;
        }, reason, size);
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
    if (field(blend, @"enabled", &state->blend) == false ||
        field(blend, @"src_rgb", &state->blend_src_rgb) == false ||
        field(blend, @"dst_rgb", &state->blend_dst_rgb) == false ||
        field(blend, @"src_alpha", &state->blend_src_alpha) == false ||
        field(blend, @"dst_alpha", &state->blend_dst_alpha) == false ||
        field(blend, @"eq_rgb", &state->blend_eq_rgb) == false ||
        field(blend, @"eq_alpha", &state->blend_eq_alpha) == false) {
        return fail(reason, size, @"blend state is incomplete");
    }
    uint32_t mask[4] = {0, 0, 0, 0};
    if (field_array_values(object, @"color_mask", mask, 4) == false) {
        return fail(reason, size, @"colour mask is missing");
    }
    for (int i = 0; i < 4; i++) state->color_mask[i] = mask[i] ? 1 : 0;
    if (field(depth, @"test", &state->depth_test) == false ||
        field(depth, @"func", &state->depth_func) == false ||
        field(depth, @"write", &state->depth_write) == false) {
        return fail(reason, size, @"depth state is incomplete");
    }
    if (field(stencil, @"test", &state->stencil_test) == false) {
        return fail(reason, size, @"stencil state is incomplete");
    }
    if (field(cull, @"enabled", &state->cull) == false) {
        return fail(reason, size, @"cull state is incomplete");
    }
    if (cull[@"effect_unobserved"] != nil &&
        field(cull, @"effect_unobserved", &state->cull_effect_unobserved) == false) {
        return fail(reason, size, @"cull effect_unobserved is not a boolean");
    }
    if (field(scissor, @"enabled", &state->scissor) == false ||
        field_array_values(scissor, @"box", state->scissor_box, 4) == false) {
        return fail(reason, size, @"scissor state is incomplete");
    }
    if (field_array_values(object, @"viewport", state->viewport, 4) == false) {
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
    if (field_array_values(polygon, @"mode", modes, 2) == false ||
        field(polygon, @"offset_fill", &state->polygon_offset_fill) == false ||
        field(polygon, @"offset_factor", &state->polygon_offset_factor) == false ||
        field(polygon, @"offset_units", &state->polygon_offset_units) == false) {
        return fail(reason, size, @"polygon state is incomplete");
    }
    state->polygon_mode_front = modes[0];
    state->polygon_mode_back = modes[1];
    if (field(alpha, @"enabled", &state->alpha_test) == false ||
        field(alpha, @"func", &state->alpha_func) == false ||
        field(alpha, @"ref", &state->alpha_ref) == false) {
        return fail(reason, size, @"alpha test state is incomplete");
    }
    if (field(extras, @"dither", &state->dither) == false ||
        field(extras, @"multisample", &state->multisample) == false ||
        field(extras, @"framebuffer_srgb", &state->framebuffer_srgb) == false ||
        field(logic, @"enabled", &state->logic_op) == false ||
        field(logic, @"mode", &state->logic_mode) == false ||
        field(cull_state, @"mode", &state->cull_mode) == false ||
        field(cull_state, @"front", &state->front_face) == false) {
        return fail(reason, size, @"gl_state is incomplete");
    }
    if (field(depth_state, @"near", &state->depth_range[0]) == false ||
        field(depth_state, @"far", &state->depth_range[1]) == false ||
        field(stencil_state, @"func", &state->stencil_func) == false ||
        field(stencil_state, @"ref", &state->stencil_ref) == false ||
        field(stencil_state, @"value_mask", &state->stencil_value_mask) == false ||
        field(stencil_state, @"write_mask", &state->stencil_write_mask) == false ||
        field(stencil_state, @"fail", &state->stencil_fail) == false ||
        field(stencil_state, @"zfail", &state->stencil_zfail) == false ||
        field(stencil_state, @"zpass", &state->stencil_zpass) == false) {
        return fail(reason, size, @"gl_state state groups are incomplete");
    }
    state->gl_captured = true;
    return EU4_OK;
}

static Eu4Status load_draw(Eu4Loader *loader, Eu4Workload *workload, id object,
                           char *reason, size_t size) {
    if (![object isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"workload has no draw description");
    }
    Eu4Draw *draw = &workload->draw;
    if (field(object, @"mode", &draw->mode) == false ||
        field(object, @"first", &draw->first) == false ||
        field(object, @"count", &draw->count) == false ||
        field(object, @"indexed", &draw->indexed) == false ||
        field(object, @"base_vertex", &draw->base_vertex) == false ||
        field(object, @"instance_count", &draw->instance_count) == false) {
        return fail(reason, size, @"draw is missing a required field");
    }
    if (draw->indexed) {
        uint32_t offset = 0;
        NSString *index_buffer = field_string(object, @"index_buffer");
        if (field(object, @"index_type", &draw->index_type) == false) {
            return fail(reason, size, @"indexed draw has no index type");
        }
        if (index_buffer == nil) {
            return fail(reason, size, @"indexed draw has no index buffer");
        }
        if (field(object, @"index_offset", &offset) == false) {
            return fail(reason, size, @"indexed draw has no index offset");
        }
        draw->index_offset = offset;
        Eu4Status status = loader_buffer_index(loader, workload, index_buffer,
                                               &draw->index_buffer, reason, size);
        if (status != EU4_OK) return status;
    } else {
        if (object[@"index_type"] != nil || object[@"index_buffer"] != nil ||
            object[@"index_offset"] != nil) {
            return fail(reason, size,
                        @"non-indexed draw carries an active index binding");
        }
        draw->index_type = 0;
        draw->index_buffer = EU4_NO_BUFFER;
        draw->index_offset = 0;
    }
    return EU4_OK;
}

/* Typed invariants that hold for any workload, however it was obtained. */
static bool valid_bytes(Eu4Bytes bytes) {
    return bytes.size == 0 || bytes.data != NULL;
}

static Eu4Status require_descriptors(const void *items, size_t count,
                                     const char *kind, char *reason, size_t size) {
    if (count > 0 && items == NULL) {
        return fail(reason, size, @"%s descriptors are missing", kind);
    }
    return EU4_OK;
}

static bool known_layout(Eu4Layout layout) {
    return layout == EU4_LAYOUT_RGBA8 || layout == EU4_LAYOUT_BGRA8;
}

static bool name_terminated(const char *name, size_t size) {
    return memchr(name, 0, size) != NULL;
}

/* A shader-visible binding name must be present and terminated. Attribute
 * names may be absent; a backend that needs the GLSL name refuses one. */
static bool usable_name(const char *name, size_t size) {
    return name[0] != 0 && name_terminated(name, size);
}

template <class T>
static Eu4Status validate_binding_names(const T *items, size_t count,
                                        const char *kind, char *reason, size_t size) {
    for (size_t i = 0; i < count; i++) {
        if (!usable_name(items[i].name, sizeof(items[i].name))) {
            return fail(reason, size, @"%s %zu has an empty or unterminated name",
                        kind, i);
        }
        for (size_t j = 0; j < i; j++) {
            if (strcmp(items[j].name, items[i].name) == 0) {
                return fail(reason, size, @"duplicate %s name %s", kind,
                            items[i].name);
            }
        }
    }
    return EU4_OK;
}

static bool checked_mul_size(size_t a, size_t b, size_t *out) {
    if (a != 0 && b > SIZE_MAX / a) return false;
    *out = a * b;
    return true;
}

static bool identity_matches(const char *identity, Eu4Bytes source) {
    if (identity == NULL || memchr(identity, 0, EU4_HASH_CAP) == NULL ||
        identity[0] == 0) {
        return false;
    }
    if (source.data == NULL || source.size == 0) return false;
    char calculated[EU4_HASH_CAP];
    sha256_hex(source.data, source.size, calculated, sizeof(calculated));
    return strcmp(identity, calculated) == 0;
}

static uint32_t uniform_scalar_size(Eu4UniformScalar scalar) {
    if (scalar != EU4_UNIFORM_FLOAT && scalar != EU4_UNIFORM_INT &&
        scalar != EU4_UNIFORM_UINT && scalar != EU4_UNIFORM_BOOL) {
        return 0;
    }
    return 4; /* every represented scalar family occupies one 4-byte unit */
}


Eu4Status eu4_workload_validate(const Eu4Workload *workload, char *reason,
                                size_t reason_size) {
    if (workload == NULL) {
        return fail(reason, reason_size, @"no workload was supplied");
    }
    const Eu4Target *target = &workload->target;
    if (target->initialization != EU4_ATTACHMENT_SEED &&
        target->initialization != EU4_ATTACHMENT_CLEAR &&
        target->initialization != EU4_ATTACHMENT_EXISTING) {
        return fail(reason, reason_size, @"target initialization is not a known mode");
    }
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

    bool has_seed = target->initial_color.data != NULL ||
                    target->initial_color.size != 0;
    bool has_clear = target->initial_color_clear_present;
    if (target->depth_bits == 0 && target->initial_depth_present) {
        return fail(reason, reason_size,
                    @"target supplies depth initialization without a depth attachment");
    }
    if (target->stencil_bits == 0 && target->initial_stencil_present) {
        return fail(reason, reason_size,
                    @"target supplies stencil initialization without a stencil attachment");
    }

    if (target->initialization == EU4_ATTACHMENT_SEED) {
        if (target->initial_layout != EU4_LAYOUT_RGBA8 &&
            target->initial_layout != EU4_LAYOUT_BGRA8) {
            return fail(reason, reason_size,
                        @"target initial colour layout is not an 8-bit layout");
        }
        if (target->initial_origin != EU4_ORIGIN_LOWER_LEFT &&
            target->initial_origin != EU4_ORIGIN_TOP_LEFT) {
            return fail(reason, reason_size,
                        @"target initial colour origin is not a known value");
        }
        if (target->internal_format != GL_RGBA8 &&
            target->internal_format != GL_SRGB8_ALPHA8) {
            return unsupported(reason, reason_size,
                               @"target internal format 0x%x has no common seed layout",
                               target->internal_format);
        }
        if (has_clear) {
            return fail(reason, reason_size,
                        @"a seeded target cannot also carry clear values");
        }
        size_t pixels = 0;
        size_t seed_bytes = 0;
        if (!checked_mul_size(target->width, target->height, &pixels) ||
            !checked_mul_size(pixels, 4u, &seed_bytes)) {
            return fail(reason, reason_size, @"target extent overflows its byte count");
        }
        if (target->initial_color.data == NULL ||
            target->initial_color.size != seed_bytes) {
            return fail(reason, reason_size,
                        @"target initial colour is not a %ux%u image",
                        target->width, target->height);
        }
    } else if (target->initialization == EU4_ATTACHMENT_CLEAR) {
        if (has_clear == false) {
            return fail(reason, reason_size,
                        @"clear target has no explicit colour clear values");
        }
        for (size_t i = 0; i < 4; i++) {
            if (!isfinite(target->initial_color_clear[i])) {
                return fail(reason, reason_size,
                            @"clear target colour value is not finite");
            }
        }
        if (has_seed) {
            return fail(reason, reason_size,
                        @"a clear target cannot also carry a seed image");
        }
    } else {
        if (has_seed || has_clear || target->initial_depth_present ||
            target->initial_stencil_present) {
            return fail(reason, reason_size,
                        @"an existing attachment cannot carry CPU initialization");
        }
    }
    if (target->initialization != EU4_ATTACHMENT_EXISTING) {
        if (target->depth_bits > 0 &&
            (target->initial_depth_present == false ||
             !(target->initial_depth >= 0.0f && target->initial_depth <= 1.0f))) {
            return fail(reason, reason_size, @"depth seed is outside [0,1]");
        }
        if (target->stencil_bits > 0 && target->initial_stencil_present == false) {
            return fail(reason, reason_size,
                        @"stencil attachment has no explicit seed");
        }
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
    if (!identity_matches(workload->program.vertex_identity, workload->program.vertex) ||
        !identity_matches(workload->program.fragment_identity,
                          workload->program.fragment)) {
        return fail(reason, reason_size,
                    @"a supplied shader identity is missing or does not match the shader bytes");
    }
    Eu4Status status = require_descriptors(workload->program.constants,
                                           workload->program.constant_count,
                                           "constant binding", reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < workload->program.constant_count; i++) {
        const Eu4ConstantBinding *binding = &workload->program.constants[i];
        if (binding->consumed_bytes > binding->data.size) {
            return fail(reason, reason_size,
                        @"constant binding %zu consumes more bytes than it has", i);
        }
        if (!valid_bytes(binding->data)) {
            return fail(reason, reason_size,
                        @"constant binding %zu has no backing storage", i);
        }
        if ((binding->stages & ~(EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) != 0) {
            return fail(reason, reason_size,
                        @"constant binding %zu has an invalid stage mask", i);
        }
        for (size_t j = 0; j < i; j++) {
            const Eu4ConstantBinding *other = &workload->program.constants[j];
            if (other->binding != binding->binding) continue;
            if (other->stages == 0 || binding->stages == 0 ||
                (other->stages & binding->stages) != 0) {
                return fail(reason, reason_size,
                            @"constant bindings %zu and %zu have an ambiguous stage scope",
                            j, i);
            }
        }
    }

    status = require_descriptors(workload->buffers, workload->buffer_count,
                                 "buffer", reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < workload->buffer_count; i++) {
        if (!valid_bytes(workload->buffers[i].bytes)) {
            return fail(reason, reason_size,
                        @"buffer %zu has no backing storage", i);
        }
    }
    status = require_descriptors(workload->attributes, workload->attribute_count,
                                 "attribute", reason, reason_size);
    if (status != EU4_OK) return status;
    status = require_descriptors(workload->uniforms, workload->uniform_count,
                                 "uniform", reason, reason_size);
    if (status != EU4_OK) return status;
    status = require_descriptors(workload->textures, workload->texture_count,
                                 "texture", reason, reason_size);
    if (status != EU4_OK) return status;
    status = require_descriptors(workload->texture_bindings,
                                 workload->texture_binding_count,
                                 "texture binding", reason, reason_size);
    if (status != EU4_OK) return status;
    status = require_descriptors(workload->samplers, workload->sampler_count,
                                 "sampler", reason, reason_size);
    if (status != EU4_OK) return status;
    if (workload->attribute_count == 0) {
        return unsupported(reason, reason_size, @"the draw declares no vertex attributes");
    }

    const Eu4Draw *draw = &workload->draw;
    if (draw->count == 0) {
        return fail(reason, reason_size, @"draw has a zero vertex count");
    }
    if (draw->instance_count == 0) {
        return fail(reason, reason_size, @"draw has a zero instance count");
    }
    if (draw->first < 0) {
        return fail(reason, reason_size, @"draw has a negative first vertex");
    }
    if (draw->count > INT32_MAX || draw->instance_count > INT32_MAX) {
        return fail(reason, reason_size,
                    @"draw count exceeds the signed GL count domain");
    }
    int64_t vmax = 0;
    if (draw->indexed) {
        uint32_t width = eu4_gfx_index_width(draw->index_type);
        if (width == 0) {
            return unsupported(reason, reason_size,
                               @"index type 0x%x is not represented",
                               draw->index_type);
        }
        if (draw->index_buffer >= workload->buffer_count) {
            return fail(reason, reason_size,
                        @"indexed draw references a missing index buffer");
        }
        const Eu4Bytes indexes = workload->buffers[draw->index_buffer].bytes;
        Eu4IndexRangeStatus range = eu4_gfx_indexed_range(
            indexes.data, indexes.size, draw->index_offset, width, draw->count,
            draw->base_vertex, &vmax);
        if (range == EU4_INDEX_RANGE_INVALID_VIEW) {
            return fail(reason, reason_size,
                        @"indexed draw index range runs past its buffer");
        }
        if (range == EU4_INDEX_RANGE_INVALID_VERTEX) {
            return fail(reason, reason_size,
                        @"indexed draw accesses a negative or out-of-domain vertex index");
        }
    } else {
        if (draw->index_buffer != EU4_NO_BUFFER || draw->index_type != 0 ||
            draw->index_offset != 0) {
            return fail(reason, reason_size,
                        @"non-indexed draw carries an active index binding");
        }
        if (draw->base_vertex != 0) {
            return fail(reason, reason_size,
                        @"non-indexed draw has a nonzero base vertex");
        }
        int64_t last = (int64_t)draw->first + (int64_t)draw->count - 1;
        if (last > INT32_MAX) {
            return fail(reason, reason_size,
                        @"draw range exceeds the signed GL parameter domain");
        }
        vmax = last;
    }

    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        for (size_t j = 0; j < i; j++) {
            if (workload->attributes[j].location == item->location) {
                return fail(reason, reason_size,
                            @"duplicate attribute location %u", item->location);
            }
        }
        if (!name_terminated(item->name, sizeof(item->name))) {
            return fail(reason, reason_size,
                        @"attribute %zu name is not terminated", i);
        }
        if (item->components < 1 || item->components > 4) {
            return fail(reason, reason_size,
                        @"attribute %zu has an invalid component count", i);
        }
        int type_width = eu4_gfx_gl_type_size(item->gl_type);
        if (type_width == 0) {
            return unsupported(reason, reason_size,
                               @"attribute %zu type 0x%x is not represented", i,
                               item->gl_type);
        }
        bool integer_type = item->gl_type == 0x1400u || item->gl_type == 0x1401u ||
                            item->gl_type == 0x1402u || item->gl_type == 0x1403u ||
                            item->gl_type == 0x1404u || item->gl_type == 0x1405u;
        if (item->integer && !integer_type) {
            return fail(reason, reason_size,
                        @"attribute %zu declares integer data with a non-integer type", i);
        }
        if (item->integer && item->normalized) {
            return fail(reason, reason_size,
                        @"attribute %zu cannot be both integer and normalized", i);
        }
        if (item->normalized && !integer_type) {
            return fail(reason, reason_size,
                        @"attribute %zu normalizes a non-integer type", i);
        }
        if (item->enabled) {
            if (item->buffer_index == EU4_NO_BUFFER ||
                item->buffer_index >= workload->buffer_count) {
                return fail(reason, reason_size,
                            @"attribute %zu references a missing buffer", i);
            }
            if (item->stride <= 0) {
                return fail(reason, reason_size,
                            @"enabled attribute %zu has a non-positive stride", i);
            }
            if (item->offset < 0) {
                return fail(reason, reason_size,
                            @"enabled attribute %zu has a negative offset", i);
            }
            int64_t amax = item->divisor == 0
                               ? vmax
                               : (int64_t)((draw->instance_count - 1u) / item->divisor);
            uint64_t end = 0;
            uint64_t element_width = (uint64_t)item->components *
                                     (uint64_t)type_width;
            if (!eu4_gfx_attribute_end(amax, item->stride, item->offset,
                                       element_width, &end)) {
                return fail(reason, reason_size,
                            @"attribute %zu span overflows", i);
            }
            if (end > workload->buffers[item->buffer_index].bytes.size) {
                return fail(reason, reason_size,
                            @"attribute %zu span runs past its buffer (%llu > %zu)", i,
                            (unsigned long long)end,
                            workload->buffers[item->buffer_index].bytes.size);
            }
        } else if (item->buffer_index != EU4_NO_BUFFER &&
                   item->buffer_index >= workload->buffer_count) {
            return fail(reason, reason_size,
                        @"disabled attribute %zu references a missing buffer", i);
        }
    }

    status = validate_binding_names(workload->uniforms, workload->uniform_count,
                                    "uniform", reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        uint32_t scalar = uniform_scalar_size(uniform->scalar);
        if (scalar == 0) {
            return fail(reason, reason_size,
                        @"uniform %s has an invalid scalar type", uniform->name);
        }
        if (uniform->rows < 1 || uniform->rows > 4 ||
            uniform->columns < 1 || uniform->columns > 4 ||
            uniform->elements < 1 || uniform->elements > INT32_MAX) {
            return fail(reason, reason_size, @"uniform %s has an invalid extent",
                        uniform->name);
        }
        if (uniform->columns > 1 &&
            (uniform->scalar != EU4_UNIFORM_FLOAT || uniform->rows < 2)) {
            return fail(reason, reason_size,
                        @"uniform %s is not a representable matrix", uniform->name);
        }
        size_t extent = 0;
        if (!checked_mul_size(uniform->rows, uniform->columns, &extent) ||
            !checked_mul_size(extent, uniform->elements, &extent) ||
            !checked_mul_size(extent, scalar, &extent)) {
            return fail(reason, reason_size, @"uniform %s extent overflows",
                        uniform->name);
        }
        if (uniform->data.data == NULL) {
            return fail(reason, reason_size, @"uniform %s has no backing storage",
                        uniform->name);
        }
        if (uniform->data.size != extent) {
            return fail(reason, reason_size, @"uniform %s payload size is inconsistent",
                        uniform->name);
        }
    }

    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        if (texture->target != GL_TEXTURE_2D) {
            return unsupported(reason, reason_size,
                               @"texture %zu target 0x%x is not represented",
                               i, texture->target);
        }
        if (texture->level_count == 0 || texture->levels == NULL) {
            return fail(reason, reason_size, @"texture %zu has no levels", i);
        }
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            for (size_t k = 0; k < j; k++) {
                if (texture->levels[k].level == level->level) {
                    return fail(reason, reason_size,
                                @"texture %zu repeats mip level %u", i, level->level);
                }
            }
            if (level->width == 0 || level->height == 0 ||
                level->width > INT32_MAX || level->height > INT32_MAX) {
                return fail(reason, reason_size,
                            @"texture level has an invalid or unrepresentable extent");
            }
            if (level->data.data == NULL) {
                return fail(reason, reason_size,
                            @"texture level has no backing storage");
            }
            /* One extent calculation: uncompressed units are pixels, BC3 units
               are 4x4 blocks. The declared payload encoding must agree with the
               internal format; the format alone does not establish the encoding. */
            uint64_t columns = level->width;
            uint64_t rows = level->height;
            uint64_t bytes_per_unit = 0;
            switch (level->internal_format) {
                case GL_RGBA8:
                case GL_SRGB8_ALPHA8:
                    if (level->compressed) {
                        return fail(reason, reason_size,
                                    @"texture level compression flag disagrees "
                                    @"with its format");
                    }
                    if (level->layout != EU4_LAYOUT_RGBA8 &&
                        level->layout != EU4_LAYOUT_BGRA8) {
                        return fail(reason, reason_size,
                                    @"texture level layout disagrees with its format");
                    }
                    bytes_per_unit = 4u;
                    break;
                case GL_RGBA16F:
                    if (level->compressed || level->layout != EU4_LAYOUT_RGBA16F) {
                        return fail(reason, reason_size,
                                    @"texture level layout disagrees with its format");
                    }
                    bytes_per_unit = 8u;
                    break;
                case GL_COMPRESSED_RGBA_S3TC_DXT5_EXT:
                    if (!level->compressed) {
                        return fail(reason, reason_size,
                                    @"texture level compression flag disagrees "
                                    @"with its format");
                    }
                    if (!known_layout(level->layout)) {
                        return fail(reason, reason_size,
                                    @"texture level has no usable byte layout");
                    }
                    columns = (columns + 3u) / 4u;
                    rows = (rows + 3u) / 4u;
                    bytes_per_unit = 16u;
                    break;
                default:
                    return unsupported(reason, reason_size,
                                       @"texture internal format 0x%x is not represented",
                                       level->internal_format);
            }
            uint64_t expected_row = columns * bytes_per_unit;
            if ((uint64_t)level->row_stride != expected_row) {
                return fail(reason, reason_size,
                            @"texture level row stride disagrees with its width");
            }
            size_t payload = 0;
            if (!checked_mul_size((size_t)expected_row, (size_t)rows, &payload)) {
                return fail(reason, reason_size,
                            @"texture level extent overflows its byte count");
            }
            if (level->data.size < payload) {
                return fail(reason, reason_size,
                            @"texture level payload is too small");
            }
        }
    }

    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        for (size_t j = 0; j < i; j++) {
            if (workload->texture_bindings[j].unit == binding->unit) {
                return fail(reason, reason_size,
                            @"duplicate texture unit %u", binding->unit);
            }
        }
        if (binding->texture_index >= workload->texture_count) {
            return fail(reason, reason_size,
                        @"texture unit %u references a missing texture resource",
                        binding->unit);
        }
    }

    status = validate_binding_names(workload->samplers, workload->sampler_count,
                                    "sampler", reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < workload->sampler_count; i++) {
        const Eu4SamplerBinding *sampler = &workload->samplers[i];
        for (size_t j = 0; j < workload->uniform_count; j++) {
            if (strcmp(workload->uniforms[j].name, sampler->name) == 0) {
                return fail(reason, reason_size,
                            @"ambiguous shader binding name %s", sampler->name);
            }
        }
        bool tracked = false;
        for (size_t j = 0; j < workload->texture_binding_count; j++) {
            if (workload->texture_bindings[j].unit == sampler->unit) tracked = true;
        }
        if (tracked == false) {
            return fail(reason, reason_size,
                        @"sampler %s names an unbound texture unit", sampler->name);
        }
    }

    if (workload->state.viewport[2] <= 0 || workload->state.viewport[3] <= 0) {
        return fail(reason, reason_size, @"viewport has an invalid extent");
    }
    if (workload->state.scissor &&
        (workload->state.scissor_box[2] < 0 ||
         workload->state.scissor_box[3] < 0)) {
        return fail(reason, reason_size,
                    @"scissor rectangle has a negative extent");
    }
    return EU4_OK;
}

static Eu4Status load_document(NSString *directory, Eu4Workload *workload,
                               char *reason, size_t reason_size) {
    NSData *body = [NSData dataWithContentsOfFile:
                    [directory stringByAppendingPathComponent:@"workload.json"]];
    if (body == nil) return fail(reason, reason_size, @"workload.json is unreadable");
    NSError *error = nil;
    id parsed = [NSJSONSerialization JSONObjectWithData:body options:0 error:&error];
    if (![parsed isKindOfClass:NSDictionary.class]) {
        return fail(reason, reason_size, @"workload.json is not a JSON object");
    }
    NSDictionary *root = parsed;
    uint32_t version = 0;
    if (field(root, @"format_version", &version) == false || version != 1u) {
        return fail(reason, reason_size, @"unsupported workload format version");
    }
    Eu4Loader loader = {
        .directory = directory,
        .by_id = [NSMutableDictionary dictionary],
        .buffer_by_id = [NSMutableDictionary dictionary],
    };
    workload->owner = (void *)CFBridgingRetain(loader.by_id);

    NSArray *resources = field_array(root, @"resources");
    if (resources == nil || resources.count == 0) {
        return fail(reason, reason_size, @"workload declares no resources");
    }
    for (NSUInteger i = 0; i < resources.count; i++) {
        if (![resources[i] isKindOfClass:NSDictionary.class]) {
            return fail(reason, reason_size, @"resource record is not an object");
        }
        Eu4Status status = load_resource(&loader, resources[i], reason, reason_size);
        if (status != EU4_OK) return status;
    }
    workload->buffers = (Eu4Buffer *)calloc(resources.count, sizeof(Eu4Buffer));
    if (workload->buffers == NULL) return fail(reason, reason_size, @"out of memory");
    loader.buffer_capacity = resources.count;

    NSDictionary *target = root[@"target"];
    if (![target isKindOfClass:NSDictionary.class]) {
        return fail(reason, reason_size, @"workload has no target");
    }
    Eu4Status status = load_target(&loader, target, &workload->target, reason,
                                   reason_size);
    if (status != EU4_OK) return status;

    NSDictionary *program = root[@"program"];
    if (![program isKindOfClass:NSDictionary.class]) {
        return fail(reason, reason_size, @"workload has no program");
    }
    status = load_program(&loader, program, &workload->program, reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_attributes(&loader, workload, field_array(root, @"attributes"),
                             reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_uniforms(&loader, workload, field_array(root, @"uniforms"),
                           reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_textures(&loader, workload, field_array(root, @"textures"),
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
    status = load_draw(&loader, workload, root[@"draw"], reason, reason_size);
    if (status != EU4_OK) return status;
    return eu4_workload_validate(workload, reason, reason_size);
}

Eu4Status eu4_workload_load(const char *input_dir, Eu4Workload *workload,
                            char *reason, size_t reason_size) {
    if (input_dir == NULL || workload == NULL) {
        return fail(reason, reason_size, @"no input directory");
    }
    memset(workload, 0, sizeof(*workload));
    if (reason != NULL && reason_size > 0) reason[0] = 0;
    Eu4Status status = EU4_OK;
    @autoreleasepool {
        status = load_document([NSString stringWithUTF8String:input_dir], workload,
                               reason, reason_size);
    }
    if (status != EU4_OK) eu4_workload_release(workload);
    return status;
}

void eu4_workload_release(Eu4Workload *workload) {
    /* Only loader-owned storage is released; a directly constructed workload
       keeps producer ownership of its descriptors and byte views. */
    if (workload == NULL || workload->owner == NULL) return;
    free(workload->buffers);
    free(workload->program.constants);
    free(workload->attributes);
    free(workload->uniforms);
    for (size_t i = 0; i < workload->texture_count; i++) {
        free(workload->textures[i].levels);
    }
    free(workload->textures);
    free(workload->texture_bindings);
    free(workload->samplers);
    CFBridgingRelease(workload->owner);
    memset(workload, 0, sizeof(*workload));
}
