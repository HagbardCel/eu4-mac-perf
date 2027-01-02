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

#include <ctype.h>
#include <limits>
#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

#include "draw_semantics.h"
#include "workload.h"
#include "workload_io.h"

#define GL_TEXTURE_2D 0x0DE1u
#define GL_RGBA8 0x8058u
#define GL_RGB8 0x8051u
#define GL_LUMINANCE8 0x8040u
#define GL_R32F 0x822Eu
#define GL_TEXTURE_CUBE_MAP 0x8513u
#define GL_SRGB8_ALPHA8 0x8C43u
#define GL_RGBA16F 0x881Au
#define GL_NEAREST_FILTER 0x2600u
#define GL_LINEAR_MIPMAP_LINEAR 0x2703u
#define GL_LINEAR_FILTER 0x2601u
#define GL_COMPRESSED_RGBA_S3TC_DXT1_EXT 0x83F1u
#define GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT 0x8C4Du
#define GL_COMPRESSED_RGBA_S3TC_DXT3_EXT 0x83F2u
#define GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT 0x8C4Eu
#define GL_COMPRESSED_RGBA_S3TC_DXT5_EXT 0x83F3u
#define GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT 0x8C4Fu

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

void eu4_workload_set_shader_identities(Eu4Program *program) {
    if (program == NULL) return;
    program->vertex_identity[0] = 0;
    program->fragment_identity[0] = 0;
    if (program->vertex.data != NULL && program->vertex.size > 0) {
        eu4_sha256_bytes(program->vertex.data, program->vertex.size,
                         program->vertex_identity);
    }
    if (program->fragment.data != NULL && program->fragment.size > 0) {
        eu4_sha256_bytes(program->fragment.data, program->fragment.size,
                         program->fragment_identity);
    }
}

bool eu4_canonical_uniform_name(const char *name, char base[EU4_NAME_CAP]) {
    if (name == NULL || base == NULL) return false;
    size_t length = strnlen(name, EU4_NAME_CAP);
    if (length == 0 || length >= EU4_NAME_CAP) return false;
    if (length > 3 && strcmp(name + length - 3, "[0]") == 0) length -= 3;
    if (length == 0 || !(isalpha((unsigned char)name[0]) || name[0] == '_')) {
        return false;
    }
    for (size_t i = 0; i < length; i++) {
        char value = name[i];
        if (!(isalnum((unsigned char)value) || value == '_')) return false;
    }
    memcpy(base, name, length);
    base[length] = 0;
    return true;
}

bool eu4_uniform_name_matches(const char *captured, const char *canonical,
                              bool array) {
    char base[EU4_NAME_CAP] = {0};
    return eu4_canonical_uniform_name(captured, base) &&
           strcmp(base, canonical) == 0 &&
           (strcmp(captured, base) == 0 || array);
}

static bool parse_layout(NSString *text, Eu4Layout *out) {
    if ([text isEqualToString:@"RGBA8"]) { *out = EU4_LAYOUT_RGBA8; return true; }
    if ([text isEqualToString:@"BGRA8"]) { *out = EU4_LAYOUT_BGRA8; return true; }
    if ([text isEqualToString:@"RGBA16F"]) { *out = EU4_LAYOUT_RGBA16F; return true; }
    if ([text isEqualToString:@"L8"]) { *out = EU4_LAYOUT_L8; return true; }
    return false;
}

static bool parse_origin(NSString *text, Eu4Origin *out) {
    if ([text isEqualToString:@"lower_left"]) { *out = EU4_ORIGIN_LOWER_LEFT; return true; }
    if ([text isEqualToString:@"top_left"]) { *out = EU4_ORIGIN_TOP_LEFT; return true; }
    return false;
}

/* One SHA-256 implementation, writing hexadecimal directly so a native
 * producer can fill identities without an autorelease pool or Foundation. */
typedef struct {
    NSString *directory;
    NSMutableDictionary *by_id;       /* resource id -> NSData, retained by owner */
    NSMutableDictionary *buffer_by_id; /* resource id -> workload buffer index */
    NSMutableDictionary *texture_by_id; /* resource id -> workload texture index */
    size_t buffer_capacity;
} Eu4Loader;

/* Load one declared resource through the shared file-admission policy. */
static Eu4Status load_resource(Eu4Loader *loader, NSDictionary *record,
                               char *reason, size_t size) {
    NSString *identity = eu4_io_string(record, @"id");
    NSString *blob = eu4_io_string(record, @"blob");
    NSString *digest = eu4_io_string(record, @"sha256");
    uint32_t bytes = 0;
    if (identity.length == 0 || blob == nil || digest == nil) {
        return fail(reason, size, @"a resource record is missing id, blob or sha256");
    }
    if (eu4_io_field(record, @"bytes", &bytes) == false) {
        return fail(reason, size, @"resource %@ has no byte count", identity);
    }
    if (loader->by_id[identity] != nil) {
        return fail(reason, size, @"duplicate resource identity %@", identity);
    }
    NSData *data = nil;
    char detail[256] = {0};
    Eu4Status status = eu4_io_read_file(loader->directory, blob, bytes, digest,
                                        &data, detail, sizeof(detail));
    if (status != EU4_OK) {
        return fail(reason, size, @"resource %@ %s", identity, detail);
    }
    loader->by_id[identity] = data;
    return EU4_OK;
}

static bool resource_bytes(Eu4Loader *loader, NSDictionary *object, NSString *key,
                           Eu4Bytes *out) {
    NSString *identity = eu4_io_string(object, key);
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
    target->color_texture = -1;
    if (eu4_io_field(object, @"width", &target->width) == false ||
        eu4_io_field(object, @"height", &target->height) == false ||
        eu4_io_field(object, @"internal_format", &target->internal_format) == false ||
        eu4_io_field(object, @"samples", &target->samples) == false ||
        eu4_io_field(object, @"depth_bits", &target->depth_bits) == false ||
        eu4_io_field(object, @"stencil_bits", &target->stencil_bits) == false ||
        eu4_io_field(object, @"srgb", &target->srgb) == false ||
        eu4_io_array_values(object, @"color_bits", target->color_bits, 4) == false) {
        return fail(reason, size, @"target is missing a required field");
    }

    target->initialization = EU4_ATTACHMENT_SEED;
    NSString *initialization = eu4_io_string(object, @"initialization");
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
        } else if ([initialization isEqualToString:@"undefined"]) {
            target->initialization = EU4_ATTACHMENT_UNDEFINED;
        } else {
            return fail(reason, size, @"target initialization %@ is unknown", initialization);
        }
    }
    if (object[@"drawable"] != nil &&
        eu4_io_field(object, @"drawable", &target->drawable) == false) {
        return fail(reason, size, @"target drawable flag is not a boolean");
    }

    /* Parse every supplied initialization field; eu4_workload_validate decides
     * whether the resulting combination is meaningful. */
    if (object[@"initial_color"] != nil) {
        NSDictionary *seed = object[@"initial_color"];
        if (![seed isKindOfClass:NSDictionary.class]) {
            return fail(reason, size, @"target initial colour is not an object");
        }
        NSString *layout = eu4_io_string(seed, @"layout");
        NSString *origin = eu4_io_string(seed, @"origin");
        if (parse_layout(layout, &target->initial_layout) == false ||
            parse_origin(origin, &target->initial_origin) == false) {
            return fail(reason, size, @"target initial colour layout or origin is invalid");
        }
        if (resource_bytes(loader, seed, @"blob", &target->initial_color) == false) {
            return fail(reason, size, @"target initial colour blob is undeclared");
        }
    }
    if (object[@"clear_color"] != nil) {
        if (eu4_io_array_values(object, @"clear_color", target->initial_color_clear, 4) == false) {
            return fail(reason, size, @"target clear colour is not four numbers");
        }
        target->initial_color_clear_present = true;
    }
    id depth_seed = object[@"initial_depth"];
    if (depth_seed != nil) {
        if (eu4_io_field(object, @"initial_depth", &target->initial_depth) == false) {
            return fail(reason, size, @"target initial depth is not a number");
        }
        target->initial_depth_present = true;
    }
    id stencil_seed = object[@"initial_stencil"];
    if (stencil_seed != nil) {
        uint32_t stencil = 0;
        if (eu4_io_field(object, @"initial_stencil", &stencil) == false || stencil > 255u) {
            return fail(reason, size, @"target initial stencil is not a byte");
        }
        target->initial_stencil = (uint8_t)stencil;
        target->initial_stencil_present = true;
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
    size_t total = records.count;
    if (total == 0) return EU4_OK;
    T *items = (T *)calloc(total, sizeof(T));
    if (items == NULL) return fail(reason, size, @"out of memory");
    *out = items;
    *count = total;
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

static Eu4Status register_identity(NSMutableDictionary *indices, NSString *identity,
                                   NSUInteger index, NSString *kind, char *reason,
                                   size_t size);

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
            if (resource_bytes(loader, record, @"blob", &binding.data) == false) {
                return fail(reason, size,
                            @"constant binding %lu references an undeclared blob",
                            (unsigned long)i);
            }
            if (eu4_io_field(record, @"binding", &binding.binding) == false ||
                eu4_io_field(record, @"consumed_bytes", &binding.consumed_bytes) == false) {
                return fail(reason, size, @"constant binding %lu is incomplete",
                            (unsigned long)i);
            }
            binding.stages = 0;
            if (record[@"stages"] != nil &&
                eu4_io_field(record, @"stages", &binding.stages) == false) {
                return fail(reason, size,
                            @"constant binding %lu stage mask is not a number",
                            (unsigned long)i);
            }
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_attributes(Eu4Loader *loader, Eu4Workload *workload,
                                 NSArray *records, Eu4Attribute **out,
                                 size_t *count, char *reason, size_t size) {
    return decode_records(
        records, out, count, @"attribute",
        [&](NSDictionary *record, Eu4Attribute &item, NSUInteger i) {
            if (eu4_io_field(record, @"location", &item.location) == false ||
                eu4_io_field(record, @"enabled", &item.enabled) == false ||
                eu4_io_field(record, @"components", &item.components) == false) {
                return fail(reason, size, @"attribute %lu is missing a required field",
                            (unsigned long)i);
            }
            if (record[@"name"] != nil &&
                eu4_io_name(record, @"name", item.name, sizeof(item.name)) == false) {
                return fail(reason, size, @"attribute %lu has an invalid name",
                            (unsigned long)i);
            }
            id constant = record[@"constant_value"];
            if (constant != nil) {
                if (!eu4_io_array_values(record, @"constant_value",
                                         item.constant_value, 4)) {
                    return fail(reason, size,
                                @"attribute %lu constant value is not four numbers",
                                (unsigned long)i);
                }
                item.constant = true;
                if (record[@"buffer"] != nil || item.enabled) {
                    return fail(reason, size,
                                @"attribute %lu is both a constant and an array",
                                (unsigned long)i);
                }
                item.buffer_index = EU4_NO_BUFFER;
                return EU4_OK;
            }
            if (eu4_io_field(record, @"normalized", &item.normalized) == false ||
                eu4_io_field(record, @"integer", &item.integer) == false ||
                eu4_io_field(record, @"gl_type", &item.gl_type) == false ||
                eu4_io_field(record, @"stride", &item.stride) == false ||
                eu4_io_field(record, @"offset", &item.offset) == false ||
                eu4_io_field(record, @"divisor", &item.divisor) == false) {
                return fail(reason, size, @"attribute %lu is missing a required field",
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
                               NSArray *records, Eu4Uniform **out, size_t *count,
                               char *reason, size_t size) {
    return decode_records(
        records, out, count, @"uniform",
        [&](NSDictionary *record, Eu4Uniform &item, NSUInteger i) {
            if (eu4_io_name(record, @"name", item.name, sizeof(item.name)) == false ||
                eu4_io_field(record, @"elements", &item.elements) == false) {
                return fail(reason, size, @"uniform %lu is missing a required field",
                            (unsigned long)i);
            }
            NSString *type = eu4_io_string(record, @"type");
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
            if (record[@"components"] != nil) {
                if (record[@"rows"] != nil || record[@"columns"] != nil ||
                    eu4_io_field(record, @"components", &item.rows) == false) {
                    return fail(reason, size,
                                @"uniform %lu mixes or omits its dimensional "
                                @"description", (unsigned long)i);
                }
                item.columns = 1;
            } else if (eu4_io_field(record, @"rows", &item.rows) == false ||
                       eu4_io_field(record, @"columns", &item.columns) == false) {
                return fail(reason, size,
                            @"uniform %lu mixes or omits its dimensional description",
                            (unsigned long)i);
            }
            if (resource_bytes(loader, record, @"buffer", &item.data) == false) {
                return fail(reason, size,
                            @"uniform %lu references an undeclared buffer",
                            (unsigned long)i);
            }
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_level(Eu4Loader *loader, NSDictionary *record,
                            Eu4TextureLevel *item, NSUInteger i, char *reason,
                            size_t size) {
    if (eu4_io_field(record, @"level", &item->level) == false ||
        eu4_io_field(record, @"width", &item->width) == false ||
        eu4_io_field(record, @"height", &item->height) == false ||
        eu4_io_field(record, @"internal_format", &item->internal_format) == false ||
        eu4_io_field(record, @"row_stride", &item->row_stride) == false ||
        eu4_io_field(record, @"compressed", &item->compressed) == false) {
        return fail(reason, size, @"texture level %lu is missing a required field",
                    (unsigned long)i);
    }
    NSString *layout = eu4_io_string(record, @"layout");
    if (parse_layout(layout, &item->layout) == false) {
        return fail(reason, size, @"texture level %lu has an invalid layout",
                    (unsigned long)i);
    }
    NSArray *faces = record[@"faces"];
    if (faces != nil) {
        if (![faces isKindOfClass:NSArray.class] ||
            faces.count != EU4_MAX_CUBE_FACES) {
            return fail(reason, size,
                        @"texture level %lu does not have six cube faces",
                        (unsigned long)i);
        }
        if (record[@"data"] != nil) {
            return fail(reason, size,
                        @"texture level %lu supplies both cube faces and a 2D payload",
                        (unsigned long)i);
        }
        bool seen[EU4_MAX_CUBE_FACES] = {false};
        for (NSUInteger f = 0; f < faces.count; f++) {
            NSDictionary *face = faces[f];
            uint32_t index = 0;
            if (![face isKindOfClass:NSDictionary.class] ||
                eu4_io_field(face, @"face", &index) == false ||
                index >= EU4_MAX_CUBE_FACES || seen[index] ||
                resource_bytes(loader, face, @"data", &item->faces[index]) == false) {
                return fail(reason, size,
                            @"texture level %lu has an invalid cube face",
                            (unsigned long)i);
            }
            seen[index] = true;
        }
        return EU4_OK;
    }
    if (resource_bytes(loader, record, @"data", &item->data) == false) {
        return fail(reason, size,
                    @"texture level %lu references an undeclared blob",
                    (unsigned long)i);
    }
    return EU4_OK;
}

static Eu4Status load_levels(Eu4Loader *loader, NSArray *records,
                             Eu4TextureLevel **out, size_t *count,
                             char *reason, size_t size) {
    /* A texture declared as a target's colour storage has no uploaded levels;
     * eu4_workload_validate decides whether that is meaningful here. */
    if (records == nil || records.count == 0) return EU4_OK;
    return decode_records(
        records, out, count, @"texture level",
        [&](NSDictionary *record, Eu4TextureLevel &item, NSUInteger i) {
            return load_level(loader, record, &item, i, reason, size);
        }, reason, size);
}

static bool load_texture_sampler(NSDictionary *record, Eu4SamplerState *sampler) {
    if (!eu4_io_field(record, @"min_filter", &sampler->min_filter) ||
        !eu4_io_field(record, @"mag_filter", &sampler->mag_filter) ||
        !eu4_io_field(record, @"wrap_s", &sampler->wrap_s) ||
        !eu4_io_field(record, @"wrap_t", &sampler->wrap_t)) return false;
    sampler->wrap_r = sampler->wrap_t;
    id gl = record[@"gl_sampler"];
    if (gl == nil) return true;
    sampler->gl_sampler_captured = true;
    return [gl isKindOfClass:NSDictionary.class] &&
           eu4_io_field(gl, @"wrap_r", &sampler->wrap_r) &&
           eu4_io_field(gl, @"min_lod", &sampler->min_lod) &&
           eu4_io_field(gl, @"max_lod", &sampler->max_lod) &&
           eu4_io_field(gl, @"lod_bias", &sampler->lod_bias) &&
           eu4_io_field(gl, @"compare_mode", &sampler->compare_mode) &&
           eu4_io_field(gl, @"compare_func", &sampler->compare_func) &&
           eu4_io_field(gl, @"anisotropy", &sampler->anisotropy);
}

/* One texture resource body: target and declared levels. */
static Eu4Status load_texture_body(Eu4Loader *loader, NSDictionary *record,
                                   Eu4Texture *texture, NSUInteger i,
                                   char *reason, size_t size) {
    if (!eu4_io_field(record, @"target", &texture->target))
        return fail(reason, size, @"texture %lu has no target", (unsigned long)i);
    NSString *target_name = eu4_io_string(record, @"target_name");
    if (texture->target == GL_TEXTURE_2D && target_name != nil &&
        ![target_name isEqualToString:@"2D"])
        return fail(reason, size, @"texture target disagrees with target_name");
    return load_levels(loader, eu4_io_array(record, @"levels"), &texture->levels,
                       &texture->level_count, reason, size);
}

/* An explicit texture resource table: resources are named by identity so
 * operations and draw bindings can reference them. */
static Eu4Status load_texture_resources(Eu4Loader *loader, Eu4Workload *workload,
                                       NSArray *records,
                                       NSMutableDictionary *indices,
                                       char *reason, size_t size) {
    return decode_records(
        records, &workload->textures, &workload->texture_count, @"textures",
        [&](NSDictionary *record, Eu4Texture &texture, NSUInteger i) {
            NSString *identity = eu4_io_string(record, @"id");
            if (identity.length == 0 ||
                !eu4_io_field(record, @"base_level", &texture.base_level) ||
                !eu4_io_field(record, @"max_level", &texture.max_level)) {
                return fail(reason, size,
                            @"texture %lu has an incomplete resource descriptor",
                            (unsigned long)i);
            }
            Eu4Status status = register_identity(indices, identity, i, @"texture",
                                                 reason, size);
            if (status != EU4_OK) return status;
            loader->texture_by_id[identity] = @((uint32_t)i);
            return load_texture_body(loader, record, &texture, i, reason, size);
        }, reason, size);
}

/* Draw-time bindings of named texture resources. */
static Eu4Status load_texture_bindings(NSArray *records, NSDictionary *indices,
                                       Eu4TextureBinding **out, size_t *count,
                                       char *reason, size_t size) {
    return decode_records(
        records, out, count, @"texture binding",
        [&](NSDictionary *record, Eu4TextureBinding &binding, NSUInteger i) {
            NSString *identity = eu4_io_string(record, @"texture");
            NSNumber *index = identity != nil ? indices[identity] : nil;
            if (index == nil)
                return fail(reason, size,
                            @"texture binding references an undeclared texture");
            binding.texture_index = index.unsignedIntValue;
            if (![record[@"sampler"] isKindOfClass:NSDictionary.class] ||
                !eu4_io_field(record, @"unit", &binding.unit) ||
                !load_texture_sampler(record[@"sampler"], &binding.sampler))
                return fail(reason, size,
                            @"texture binding %lu has incomplete state",
                            (unsigned long)i);
            return EU4_OK;
        }, reason, size);
}

static Eu4Status load_samplers(NSArray *records, Eu4SamplerBinding **out,
                               size_t *count, char *reason, size_t size) {
    return decode_records(
        records, out, count, @"sampler",
        [&](NSDictionary *record, Eu4SamplerBinding &item, NSUInteger i) {
            if (eu4_io_name(record, @"name", item.name, sizeof(item.name)) == false ||
                eu4_io_field(record, @"unit", &item.unit) == false) {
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
    if (eu4_io_field(blend, @"enabled", &state->blend) == false ||
        eu4_io_field(blend, @"src_rgb", &state->blend_src_rgb) == false ||
        eu4_io_field(blend, @"dst_rgb", &state->blend_dst_rgb) == false ||
        eu4_io_field(blend, @"src_alpha", &state->blend_src_alpha) == false ||
        eu4_io_field(blend, @"dst_alpha", &state->blend_dst_alpha) == false ||
        eu4_io_field(blend, @"eq_rgb", &state->blend_eq_rgb) == false ||
        eu4_io_field(blend, @"eq_alpha", &state->blend_eq_alpha) == false) {
        return fail(reason, size, @"blend state is incomplete");
    }
    uint32_t mask[4] = {0, 0, 0, 0};
    if (eu4_io_array_values(object, @"color_mask", mask, 4) == false) {
        return fail(reason, size, @"colour mask is missing");
    }
    for (int i = 0; i < 4; i++) state->color_mask[i] = mask[i] ? 1 : 0;
    if (eu4_io_field(depth, @"test", &state->depth_test) == false ||
        eu4_io_field(depth, @"func", &state->depth_func) == false ||
        eu4_io_field(depth, @"write", &state->depth_write) == false) {
        return fail(reason, size, @"depth state is incomplete");
    }
    if (eu4_io_field(stencil, @"test", &state->stencil_test) == false) {
        return fail(reason, size, @"stencil state is incomplete");
    }
    if (eu4_io_field(cull, @"enabled", &state->cull) == false) {
        return fail(reason, size, @"cull state is incomplete");
    }
    if (cull[@"effect_unobserved"] != nil &&
        eu4_io_field(cull, @"effect_unobserved", &state->cull_effect_unobserved) == false) {
        return fail(reason, size, @"cull effect_unobserved is not a boolean");
    }
    if (eu4_io_field(scissor, @"enabled", &state->scissor) == false ||
        eu4_io_array_values(scissor, @"box", state->scissor_box, 4) == false) {
        return fail(reason, size, @"scissor state is incomplete");
    }
    if (eu4_io_array_values(object, @"viewport", state->viewport, 4) == false) {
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
    if (eu4_io_array_values(polygon, @"mode", modes, 2) == false ||
        eu4_io_field(polygon, @"offset_fill", &state->polygon_offset_fill) == false ||
        eu4_io_field(polygon, @"offset_factor", &state->polygon_offset_factor) == false ||
        eu4_io_field(polygon, @"offset_units", &state->polygon_offset_units) == false) {
        return fail(reason, size, @"polygon state is incomplete");
    }
    state->polygon_mode_front = modes[0];
    state->polygon_mode_back = modes[1];
    if (eu4_io_field(alpha, @"enabled", &state->alpha_test) == false ||
        eu4_io_field(alpha, @"func", &state->alpha_func) == false ||
        eu4_io_field(alpha, @"ref", &state->alpha_ref) == false) {
        return fail(reason, size, @"alpha test state is incomplete");
    }
    if (eu4_io_field(extras, @"dither", &state->dither) == false ||
        eu4_io_field(extras, @"multisample", &state->multisample) == false ||
        eu4_io_field(extras, @"framebuffer_srgb", &state->framebuffer_srgb) == false ||
        eu4_io_field(logic, @"enabled", &state->logic_op) == false ||
        eu4_io_field(logic, @"mode", &state->logic_mode) == false ||
        eu4_io_field(cull_state, @"mode", &state->cull_mode) == false ||
        eu4_io_field(cull_state, @"front", &state->front_face) == false) {
        return fail(reason, size, @"gl_state is incomplete");
    }
    if (eu4_io_field(depth_state, @"near", &state->depth_range[0]) == false ||
        eu4_io_field(depth_state, @"far", &state->depth_range[1]) == false ||
        eu4_io_field(stencil_state, @"func", &state->stencil_func) == false ||
        eu4_io_field(stencil_state, @"ref", &state->stencil_ref) == false ||
        eu4_io_field(stencil_state, @"value_mask", &state->stencil_value_mask) == false ||
        eu4_io_field(stencil_state, @"write_mask", &state->stencil_write_mask) == false ||
        eu4_io_field(stencil_state, @"fail", &state->stencil_fail) == false ||
        eu4_io_field(stencil_state, @"zfail", &state->stencil_zfail) == false ||
        eu4_io_field(stencil_state, @"zpass", &state->stencil_zpass) == false) {
        return fail(reason, size, @"gl_state state groups are incomplete");
    }
    state->gl_captured = true;
    return EU4_OK;
}

static Eu4Status load_draw(Eu4Loader *loader, Eu4Workload *workload, id object,
                           Eu4Draw *draw, char *reason, size_t size) {
    if (![object isKindOfClass:NSDictionary.class]) {
        return fail(reason, size, @"workload has no draw description");
    }
    if (eu4_io_field(object, @"mode", &draw->mode) == false ||
        eu4_io_field(object, @"first", &draw->first) == false ||
        eu4_io_field(object, @"count", &draw->count) == false ||
        eu4_io_field(object, @"indexed", &draw->indexed) == false ||
        eu4_io_field(object, @"base_vertex", &draw->base_vertex) == false ||
        eu4_io_field(object, @"instance_count", &draw->instance_count) == false) {
        return fail(reason, size, @"draw is missing a required field");
    }
    if (draw->indexed) {
        uint32_t offset = 0;
        NSString *index_buffer = eu4_io_string(object, @"index_buffer");
        if (eu4_io_field(object, @"index_type", &draw->index_type) == false) {
            return fail(reason, size, @"indexed draw has no index type");
        }
        if (index_buffer == nil) {
            return fail(reason, size, @"indexed draw has no index buffer");
        }
        if (eu4_io_field(object, @"index_offset", &offset) == false) {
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

/* Ordered workloads name their resources by identity; operations reference the
 * resolved table indices. */

static bool decode_double(id value, double *out) {
    if (!eu4_io_number(value)) return false;
    double converted = [value doubleValue];
    if (!isfinite(converted)) return false;
    *out = converted;
    return true;
}

static Eu4Status resolve_reference(NSDictionary *indices, id value, NSString *what,
                                   const char *kind, uint32_t *out, char *reason,
                                   size_t size) {
    NSNumber *index = [value isKindOfClass:NSString.class] ? indices[value] : nil;
    if (index == nil)
        return fail(reason, size, @"%@ references an undeclared %s", what, kind);
    *out = index.unsignedIntValue;
    return EU4_OK;
}

static Eu4Status register_identity(NSMutableDictionary *indices, NSString *identity,
                                   NSUInteger index, NSString *kind, char *reason,
                                   size_t size) {
    if (identity.length == 0) {
        return fail(reason, size, @"%@ %lu has no identity", kind,
                    (unsigned long)index);
    }
    if (indices[identity] != nil) {
        return fail(reason, size, @"duplicate %@ identity %@", kind, identity);
    }
    indices[identity] = @(index);
    return EU4_OK;
}

static Eu4Status load_programs(Eu4Loader *loader, Eu4Workload *workload,
                               NSArray *records, NSMutableDictionary *indices,
                               char *reason, size_t size) {
    return decode_records(
        records, &workload->programs, &workload->program_count, @"program",
        [&](NSDictionary *record, Eu4Program &program, NSUInteger i) {
            NSString *identity = eu4_io_string(record, @"id");
            Eu4Status status = register_identity(indices, identity, i, @"program",
                                                 reason, size);
            if (status != EU4_OK) return status;
            return load_program(loader, record, &program, reason, size);
        }, reason, size);
}

static Eu4Status load_targets(Eu4Loader *loader, Eu4Workload *workload,
                              NSArray *records, NSMutableDictionary *indices,
                              NSDictionary *textures, char *reason, size_t size) {
    return decode_records(
        records, &workload->targets, &workload->target_count, @"target",
        [&](NSDictionary *record, Eu4Target &target, NSUInteger i) {
            NSString *identity = eu4_io_string(record, @"id");
            Eu4Status status = register_identity(indices, identity, i, @"target",
                                                 reason, size);
            if (status != EU4_OK) return status;
            status = load_target(loader, record, &target, reason, size);
            if (status != EU4_OK) return status;
            if (record[@"color_texture"] != nil) {
                NSString *texture = eu4_io_string(record, @"color_texture");
                NSNumber *index = texture != nil ? textures[texture] : nil;
                if (index == nil)
                    return fail(reason, size,
                                @"target %@ names an undeclared colour texture",
                                identity);
                target.color_texture = (int32_t)index.unsignedIntValue;
            }
            return EU4_OK;
        }, reason, size);
}

/* Optional collections: an absent key is an empty collection, but a present
 * value that is not an array is malformed input. */
static bool optional_array(NSDictionary *object, NSString *key, NSArray **out) {
    id value = object[key];
    if (value == nil) {
        *out = @[];
        return true;
    }
    if (![value isKindOfClass:NSArray.class]) return false;
    *out = (NSArray *)value;
    return true;
}

static Eu4Status level_payload(const Eu4TextureLevel *level, bool cube,
                               bool require_storage, uint64_t *payload,
                               char *reason, size_t size);

static Eu4Status load_draw_operation(Eu4Loader *loader, Eu4Workload *workload,
                                     NSDictionary *record, NSDictionary *targets,
                                     NSDictionary *programs, NSDictionary *textures,
                                     Eu4DrawOperation *draw, NSUInteger ordinal,
                                     char *reason, size_t size) {
    Eu4Status status = resolve_reference(targets, record[@"target"],
                                         @"draw target", "target", &draw->target,
                                         reason, size);
    if (status != EU4_OK) return status;
    status = resolve_reference(programs, record[@"program"], @"draw program",
                               "program", &draw->program, reason, size);
    if (status != EU4_OK) return status;
    status = load_state(record[@"state"], &draw->state, reason, size);
    if (status != EU4_OK) return status;
    status = load_draw(loader, workload, record[@"draw"], &draw->draw, reason, size);
    if (status != EU4_OK) return status;
    NSArray *attributes = nil, *uniforms = nil, *bindings = nil, *samplers = nil;
    if (!optional_array(record, @"attributes", &attributes) ||
        !optional_array(record, @"uniforms", &uniforms) ||
        !optional_array(record, @"texture_bindings", &bindings) ||
        !optional_array(record, @"samplers", &samplers)) {
        return fail(reason, size,
                    @"operation %lu has a malformed collection or array",
                    (unsigned long)ordinal);
    }
    status = load_attributes(loader, workload, attributes, &draw->attributes,
                             &draw->attribute_count, reason, size);
    if (status != EU4_OK) return status;
    status = load_uniforms(loader, workload, uniforms, &draw->uniforms,
                           &draw->uniform_count, reason, size);
    if (status != EU4_OK) return status;
    status = load_texture_bindings(bindings, textures, &draw->texture_bindings,
                                   &draw->texture_binding_count, reason, size);
    if (status != EU4_OK) return status;
    return load_samplers(samplers, &draw->samplers, &draw->sampler_count, reason,
                         size);
}

static Eu4Status load_operation(Eu4Loader *loader, Eu4Workload *workload,
                                NSDictionary *record, NSDictionary *targets,
                                NSDictionary *programs, NSDictionary *textures,
                                Eu4Operation *operation, NSUInteger i, char *reason,
                                size_t size) {
    NSString *kind = eu4_io_string(record, @"kind");
    if (kind == nil)
        return fail(reason, size, @"operation %lu has no kind", (unsigned long)i);
    if ([kind isEqualToString:@"draw"]) {
        operation->kind = EU4_OP_DRAW;
        return load_draw_operation(loader, workload, record, targets, programs,
                                   textures, &operation->value.draw, i, reason,
                                   size);
    }
    if ([kind isEqualToString:@"clear"]) {
        operation->kind = EU4_OP_CLEAR;
        Eu4Clear *clear = &operation->value.clear;
        Eu4Status status = resolve_reference(targets, record[@"target"],
                                             @"clear target", "target", &clear->target,
                                             reason, size);
        if (status != EU4_OK) return status;
        uint32_t stencil = 0;
        if (!eu4_io_field(record, @"mask", &clear->mask) ||
            !eu4_io_array_values(record, @"color", clear->color, 4) ||
            !decode_double(record[@"depth"], &clear->depth) ||
            !eu4_io_field(record, @"stencil", &stencil) || stencil > 255u) {
            return fail(reason, size,
                        @"clear %lu is missing a clear value", (unsigned long)i);
        }
        clear->stencil = (int32_t)stencil;
        return load_state(record[@"state"], &clear->state, reason, size);
    }
    if ([kind isEqualToString:@"buffer_update"]) {
        operation->kind = EU4_OP_BUFFER_UPDATE;
        Eu4BufferUpdate *update = &operation->value.buffer_update;
        NSString *identity = eu4_io_string(record, @"buffer");
        if (identity.length == 0)
            return fail(reason, size, @"buffer update %lu has no buffer",
                        (unsigned long)i);
        Eu4Status status = loader_buffer_index(loader, workload, identity,
                                               &update->buffer, reason, size);
        if (status != EU4_OK) return status;
        uint32_t offset = 0;
        if (!eu4_io_field(record, @"offset", &offset) ||
            !resource_bytes(loader, record, @"data", &update->data)) {
            return fail(reason, size,
                        @"buffer update %lu is missing its extent or payload",
                        (unsigned long)i);
        }
        update->offset = offset;
        return EU4_OK;
    }
    if ([kind isEqualToString:@"frame"]) {
        operation->kind = EU4_OP_FRAME;
        return EU4_OK;
    }
    if ([kind isEqualToString:@"texture_update"]) {
        operation->kind = EU4_OP_TEXTURE_UPDATE;
        Eu4TextureUpdate *update = &operation->value.texture_update;
        NSString *identity = eu4_io_string(record, @"texture");
        NSNumber *resolved = identity.length > 0 ? loader->texture_by_id[identity]
                                                 : nil;
        uint32_t level = 0;
        if (resolved == nil || !eu4_io_field(record, @"level", &level) ||
            !resource_bytes(loader, record, @"data", &update->data)) {
            return fail(reason, size,
                        @"texture update %lu is missing its identity, level or payload",
                        (unsigned long)i);
        }
        update->texture = resolved.unsignedIntValue;
        update->level = (int32_t)level;
        return EU4_OK;
    }
    if ([kind isEqualToString:@"buffer_destroy"]) {
        operation->kind = EU4_OP_BUFFER_DESTROY;
        return loader_buffer_index(loader, workload,
                                   eu4_io_string(record, @"buffer"),
                                   &operation->value.buffer_destroy.buffer,
                                   reason, size);
    }
    if ([kind isEqualToString:@"buffer_recreate"]) {
        operation->kind = EU4_OP_BUFFER_RECREATE;
        Eu4BufferRecreate *recreate = &operation->value.buffer_recreate;
        Eu4Status status = loader_buffer_index(
            loader, workload, eu4_io_string(record, @"buffer"),
            &recreate->buffer, reason, size);
        if (status != EU4_OK) return status;
        if (!resource_bytes(loader, record, @"data", &recreate->data)) {
            return fail(reason, size,
                        @"buffer recreate %lu is missing its payload",
                        (unsigned long)i);
        }
        return EU4_OK;
    }
    if ([kind isEqualToString:@"texture_destroy"]) {
        operation->kind = EU4_OP_TEXTURE_DESTROY;
        NSString *identity = eu4_io_string(record, @"texture");
        NSNumber *resolved = identity.length > 0 ? loader->texture_by_id[identity]
                                                 : nil;
        if (resolved == nil) {
            return fail(reason, size,
                        @"texture destroy %lu references an undeclared texture",
                        (unsigned long)i);
        }
        operation->value.texture_destroy.texture = resolved.unsignedIntValue;
        return EU4_OK;
    }
    if ([kind isEqualToString:@"texture_recreate"]) {
        operation->kind = EU4_OP_TEXTURE_RECREATE;
        Eu4TextureRecreate *recreate = &operation->value.texture_recreate;
        NSString *identity = eu4_io_string(record, @"texture");
        NSNumber *resolved = identity.length > 0 ? loader->texture_by_id[identity]
                                                 : nil;
        if (resolved == nil ||
            !resource_bytes(loader, record, @"data", &recreate->data)) {
            return fail(reason, size,
                        @"texture recreate %lu is missing its identity or payload",
                        (unsigned long)i);
        }
        recreate->texture = resolved.unsignedIntValue;
        return EU4_OK;
    }
    if ([kind isEqualToString:@"transfer"]) {
        operation->kind = EU4_OP_TRANSFER;
        Eu4Transfer *transfer = &operation->value.transfer;
        transfer->destination_target = EU4_NO_TARGET;
        transfer->destination_texture = EU4_NO_TEXTURE_INDEX;
        Eu4Status status = resolve_reference(
            targets, record[@"source_target"], @"transfer source", "target",
            &transfer->source_target, reason, size);
        if (status != EU4_OK) return status;
        const bool has_target = record[@"destination_target"] != nil;
        const bool has_texture = record[@"destination_texture"] != nil;
        if (has_target == has_texture) {
            return fail(reason, size,
                        @"transfer %lu must name exactly one destination target or texture",
                        (unsigned long)i);
        }
        if (has_texture) {
            transfer->dst_is_texture = true;
            status = resolve_reference(
                textures, record[@"destination_texture"], @"transfer destination",
                "texture", &transfer->destination_texture, reason, size);
            if (status != EU4_OK) return status;
            if (!eu4_io_field(record, @"destination_level",
                              &transfer->destination_level)) {
                return fail(reason, size,
                            @"transfer %lu is missing its destination level",
                            (unsigned long)i);
            }
        } else {
            if (record[@"destination_level"] != nil) {
                return fail(reason, size,
                            @"target transfer %lu cannot declare a texture level",
                            (unsigned long)i);
            }
            status = resolve_reference(
                targets, record[@"destination_target"], @"transfer destination",
                "target", &transfer->destination_target, reason, size);
            if (status != EU4_OK) return status;
        }
        if (!eu4_io_array_values(record, @"src_rect", transfer->src_rect, 4) ||
            !eu4_io_array_values(record, @"dst_rect", transfer->dst_rect, 4) ||
            !eu4_io_field(record, @"mask", &transfer->mask) ||
            !eu4_io_field(record, @"filter", &transfer->filter)) {
            return fail(reason, size,
                        @"transfer %lu is missing its region, mask or filter",
                        (unsigned long)i);
        }
        if (record[@"scissor"] != nil) {
            NSDictionary *scissor = record[@"scissor"];
            if (![scissor isKindOfClass:NSDictionary.class] ||
                !eu4_io_field(scissor, @"enabled", &transfer->scissor) ||
                !eu4_io_array_values(scissor, @"box", transfer->scissor_box, 4)) {
                return fail(reason, size,
                            @"transfer %lu scissor state is incomplete",
                            (unsigned long)i);
            }
        }
        if (record[@"framebuffer_srgb"] != nil &&
            !eu4_io_field(record, @"framebuffer_srgb", &transfer->framebuffer_srgb)) {
            return fail(reason, size,
                        @"transfer %lu framebuffer_srgb is not a boolean",
                        (unsigned long)i);
        }
        return EU4_OK;
    }
    return fail(reason, size, @"operation %lu has an unknown kind %@",
                (unsigned long)i, kind);
}

static Eu4Status load_ordered(Eu4Loader *loader, Eu4Workload *workload,
                              NSDictionary *root, char *reason, size_t size) {
    NSMutableDictionary *textures = [NSMutableDictionary dictionary];
    NSMutableDictionary *programs = [NSMutableDictionary dictionary];
    NSMutableDictionary *targets = [NSMutableDictionary dictionary];
    NSArray *texture_records = nil;
    if (!optional_array(root, @"textures", &texture_records)) {
        return fail(reason, size, @"ordered textures are not an array");
    }
    Eu4Status status = load_texture_resources(loader, workload, texture_records,
                                              textures, reason, size);
    if (status != EU4_OK) return status;
    status = load_programs(loader, workload, eu4_io_array(root, @"programs"),
                           programs, reason, size);
    if (status != EU4_OK) return status;
    status = load_targets(loader, workload, eu4_io_array(root, @"targets"), targets,
                          textures, reason, size);
    if (status != EU4_OK) return status;
    NSArray *records = eu4_io_array(root, @"operations");
    if (records == nil)
        return fail(reason, size, @"ordered operations are not an array");
    status = decode_records(
        records, &workload->operations, &workload->operation_count, @"operation",
        [&](NSDictionary *record, Eu4Operation &operation, NSUInteger i) {
            return load_operation(loader, workload, record, targets, programs,
                                  textures, &operation, i, reason, size);
        }, reason, size);
    if (status != EU4_OK) return status;
    NSString *output = eu4_io_string(root, @"output");
    NSNumber *target = output != nil ? targets[output] : nil;
    if (target == nil)
        return fail(reason, size, @"ordered workload has no output target");
    workload->output_target = target.unsignedIntValue;
    return EU4_OK;
}

/* Typed invariants that hold for any workload, however it was obtained. */

static bool valid_bytes(Eu4Bytes bytes) {
    return bytes.size == 0 || bytes.data != NULL;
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
    return eu4_sha256_bytes(source.data, source.size, calculated) &&
           strcmp(identity, calculated) == 0;
}

static uint32_t uniform_scalar_size(Eu4UniformScalar scalar) {
    if (scalar != EU4_UNIFORM_FLOAT && scalar != EU4_UNIFORM_INT &&
        scalar != EU4_UNIFORM_UINT && scalar != EU4_UNIFORM_BOOL) {
        return 0;
    }
    return 4; /* every represented scalar family occupies one 4-byte unit */
}

Eu4Status eu4_workload_admit_target(const Eu4Target *target, bool incremental,
                                    char *reason, size_t reason_size) {
    if (target == NULL || (incremental && target->color_texture != -1)) {
        return fail(reason, reason_size, @"creation needs a target without a texture index");
    }
    if (target->drawable && target->color_texture >= 0) {
        return fail(reason, reason_size,
                    @"a drawable target cannot be backed by a workload texture");
    }
    const bool undefined = target->initialization == EU4_ATTACHMENT_UNDEFINED;
    if (target->initialization != EU4_ATTACHMENT_SEED &&
        target->initialization != EU4_ATTACHMENT_CLEAR &&
        target->initialization != EU4_ATTACHMENT_EXISTING && !undefined) {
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
    if (target->samples > 1 && target->initialization == EU4_ATTACHMENT_SEED) {
        return fail(reason, reason_size,
                    @"a multisampled target cannot be initialized from a single-sample seed image");
    }
    if ((target->internal_format == GL_RGBA8 ||
         target->internal_format == GL_RGB8 ||
         target->internal_format == GL_R32F ||
         target->internal_format == GL_SRGB8_ALPHA8) &&
        target->srgb != (target->internal_format == GL_SRGB8_ALPHA8)) {
        return fail(reason, reason_size,
                    @"target srgb declaration disagrees with its internal format");
    }
    if (target->internal_format == GL_RGB8 &&
        (target->color_bits[0] != 8 || target->color_bits[1] != 8 ||
         target->color_bits[2] != 8 || target->color_bits[3] != 0)) {
        return fail(reason, reason_size,
                    @"RGB8 target has an invalid component precision");
    }
    if (target->internal_format == GL_R32F &&
        (target->color_bits[0] != 32 || target->color_bits[1] != 0 ||
         target->color_bits[2] != 0 || target->color_bits[3] != 0)) {
        return fail(reason, reason_size,
                    @"R32F target has an invalid component precision");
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
                        @"an existing or undefined attachment cannot carry CPU initialization");
        }
    }
    if (target->initialization != EU4_ATTACHMENT_EXISTING && !undefined) {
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
    return EU4_OK;
}

Eu4Status eu4_workload_admit_program(const Eu4Program *program, char *reason,
                                     size_t reason_size) {
    if (program == NULL) return fail(reason, reason_size, @"no program was supplied");
    if (program->constant_count > INT32_MAX ||
        (program->constant_count > 0 && program->constants == NULL)) {
        return fail(reason, reason_size,
                    @"constant binding descriptors are missing or too numerous");
    }
    if (program->vertex.size == 0 || program->vertex.data == NULL ||
        program->fragment.size == 0 || program->fragment.data == NULL) {
        return fail(reason, reason_size, @"program is missing a shader source");
    }
    if (program->vertex.size > INT32_MAX || program->fragment.size > INT32_MAX) {
        return fail(reason, reason_size,
                    @"shader source exceeds the signed GL source length");
    }
    if (!identity_matches(program->vertex_identity, program->vertex) ||
        !identity_matches(program->fragment_identity, program->fragment)) {
        return fail(reason, reason_size,
                    @"a supplied shader identity is missing or does not match the shader bytes");
    }
    for (size_t i = 0; i < program->constant_count; i++) {
        const Eu4ConstantBinding *binding = &program->constants[i];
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
            const Eu4ConstantBinding *other = &program->constants[j];
            if (other->binding != binding->binding) continue;
            if (other->stages == 0 || binding->stages == 0 ||
                (other->stages & binding->stages) != 0) {
                return fail(reason, reason_size,
                            @"constant bindings %zu and %zu have an ambiguous stage scope",
                            j, i);
            }
        }
    }
    return EU4_OK;
}

/* Byte extent of one declared subresource. The one authority for the
 * block/pixel accounting shared by texture resources and texture updates. */
static Eu4Status level_payload(const Eu4TextureLevel *level, bool cube,
                               bool require_storage, uint64_t *payload,
                               char *reason, size_t size) {
    if (level->width == 0 || level->height == 0 ||
        level->width > INT32_MAX || level->height > INT32_MAX) {
        return fail(reason, size,
                    @"texture level has an invalid or unrepresentable extent");
    }
    /* The declared payload encoding must agree with the internal format. */
    switch (level->internal_format) {
        case GL_LUMINANCE8:
            if (level->compressed || level->layout != EU4_LAYOUT_L8) {
                return fail(reason, size,
                            @"texture level layout disagrees with its format");
            }
            break;
        case GL_RGB8:
            if (level->compressed ||
                (level->layout != EU4_LAYOUT_RGBA8 &&
                 level->layout != EU4_LAYOUT_BGRA8)) {
                return fail(reason, size,
                            @"texture level layout disagrees with its format");
            }
            break;
        case GL_RGBA8:
        case GL_SRGB8_ALPHA8:
            if (level->compressed ||
                (level->layout != EU4_LAYOUT_RGBA8 &&
                 level->layout != EU4_LAYOUT_BGRA8)) {
                return fail(reason, size,
                            @"texture level layout disagrees with its format");
            }
            break;
        case GL_RGBA16F:
            if (level->compressed || level->layout != EU4_LAYOUT_RGBA16F) {
                return fail(reason, size,
                            @"texture level layout disagrees with its format");
            }
            break;
        case GL_COMPRESSED_RGBA_S3TC_DXT1_EXT:
        case GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT:
        case GL_COMPRESSED_RGBA_S3TC_DXT3_EXT:
        case GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT:
        case GL_COMPRESSED_RGBA_S3TC_DXT5_EXT:
        case GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT:
            if (!level->compressed || !known_layout(level->layout)) {
                return fail(reason, size,
                            @"texture level has no usable compressed representation");
            }
            break;
        default:
            return unsupported(reason, size,
                               @"texture internal format 0x%x is not represented",
                               level->internal_format);
    }
    uint32_t expected_row = 0;
    uint64_t extent = 0;
    if (!eu4_gfx_texture_extent(level->internal_format, level->width,
                                level->height, &expected_row, &extent)) {
        return fail(reason, size, @"texture level extent overflows its byte count");
    }
    if ((uint64_t)level->row_stride != expected_row) {
        return fail(reason, size,
                    @"texture level row stride disagrees with its width");
    }
    if (cube) {
        if (level->width != level->height) {
            return fail(reason, size, @"cube texture level is not square");
        }
        if (level->data.data != NULL || level->data.size != 0) {
            return fail(reason, size,
                        @"cube texture level supplies a 2D payload");
        }
        for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
            if (level->faces[face].data == NULL) {
                return fail(reason, size,
                            @"cube texture level is missing face %u", face);
            }
            if (level->faces[face].size < (size_t)extent) {
                return fail(reason, size,
                            @"cube texture face %u payload is too small", face);
            }
        }
    } else {
        for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
            if (level->faces[face].data != NULL ||
                level->faces[face].size != 0) {
                return fail(reason, size,
                            @"2D texture level supplies cube faces");
            }
        }
        if (require_storage) {
            if (level->data.data == NULL) {
                return fail(reason, size,
                            @"texture level has no backing storage");
            }
            if (level->data.size < (size_t)extent) {
                return fail(reason, size,
                            @"texture level payload is too small");
            }
        }
    }
    *payload = extent;
    return EU4_OK;
}

static Eu4Status validate_buffers(const Eu4Buffer *buffers, size_t count,
                                  char *reason, size_t reason_size) {
    if (count > INT32_MAX || (count > 0 && buffers == NULL)) {
        return fail(reason, reason_size, @"buffer descriptors are missing");
    }
    for (size_t i = 0; i < count; i++) {
        if (!valid_bytes(buffers[i].bytes)) {
            return fail(reason, reason_size,
                        @"buffer %zu has no backing storage", i);
        }
    }
    return EU4_OK;
}

static Eu4Status validate_texture_set(const Eu4Texture *textures, size_t count,
                                      char *reason, size_t reason_size) {
    if (count > INT32_MAX || (count > 0 && textures == NULL)) {
        return fail(reason, reason_size, @"texture descriptors are missing");
    }
    for (size_t i = 0; i < count; i++) {
        const Eu4Texture *texture = &textures[i];
        if (texture->target != GL_TEXTURE_2D &&
            texture->target != GL_TEXTURE_CUBE_MAP) {
            return unsupported(reason, reason_size,
                               @"texture %zu target 0x%x is not represented", i,
                               texture->target);
        }
        if (texture->level_count > INT32_MAX ||
            (texture->level_count > 0 && texture->levels == NULL)) {
            return fail(reason, reason_size,
                        @"texture %zu level descriptors are missing", i);
        }
        if (texture->level_count == 0) continue;
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            if (level->level < 0) {
                return fail(reason, reason_size,
                            @"texture %zu declares a negative mip level", i);
            }
            for (size_t k = 0; k < j; k++) {
                if (texture->levels[k].level == level->level) {
                    return fail(reason, reason_size,
                                @"texture %zu repeats mip level %d", i,
                                level->level);
                }
            }
            uint64_t payload = 0;
            Eu4Status status = level_payload(
                level, texture->target == GL_TEXTURE_CUBE_MAP, true, &payload,
                reason, reason_size);
            if (status != EU4_OK) return status;
        }
    }
    return EU4_OK;
}
static Eu4Status validate_resource_tables(const Eu4Workload *workload,
                                          char *reason, size_t reason_size) {
    Eu4Status status = validate_texture_set(workload->textures,
                                            workload->texture_count, reason,
                                            reason_size);
    if (status != EU4_OK) return status;
    return validate_buffers(workload->buffers, workload->buffer_count, reason,
                            reason_size);
}


static Eu4Status validate_uniform_set(const Eu4Uniform *uniforms, size_t count,
                                      char *reason, size_t reason_size) {
    if (count > INT32_MAX || (count > 0 && uniforms == NULL)) {
        return fail(reason, reason_size, @"uniform descriptors are missing");
    }
    Eu4Status status = validate_binding_names(uniforms, count, "uniform", reason,
                                              reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < count; i++) {
        const Eu4Uniform *uniform = &uniforms[i];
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
    return EU4_OK;
}

static Eu4Status validate_texture_bindings(const Eu4TextureBinding *bindings,
                                           size_t count, size_t texture_count,
                                           char *reason, size_t reason_size) {
    if (count > INT32_MAX || (count > 0 && bindings == NULL)) {
        return fail(reason, reason_size, @"texture binding descriptors are missing");
    }
    for (size_t i = 0; i < count; i++) {
        const Eu4TextureBinding *binding = &bindings[i];
        for (size_t j = 0; j < i; j++) {
            if (bindings[j].unit == binding->unit) {
                return fail(reason, reason_size,
                            @"duplicate texture unit %u", binding->unit);
            }
        }
        if (binding->texture_index >= texture_count) {
            return fail(reason, reason_size,
                        @"texture unit %u references a missing texture resource",
                        binding->unit);
        }
    }
    return EU4_OK;
}

static Eu4Status validate_sampler_set(const Eu4SamplerBinding *samplers,
                                      size_t count, const Eu4Uniform *uniforms,
                                      size_t uniform_count,
                                      const Eu4TextureBinding *bindings,
                                      size_t binding_count, char *reason,
                                      size_t reason_size) {
    if (count > INT32_MAX || (count > 0 && samplers == NULL)) {
        return fail(reason, reason_size, @"sampler descriptors are missing");
    }
    Eu4Status status = validate_binding_names(samplers, count, "sampler", reason,
                                              reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < count; i++) {
        const Eu4SamplerBinding *sampler = &samplers[i];
        for (size_t j = 0; j < uniform_count; j++) {
            if (strcmp(uniforms[j].name, sampler->name) == 0) {
                return fail(reason, reason_size,
                            @"ambiguous shader binding name %s", sampler->name);
            }
        }
        bool tracked = false;
        for (size_t j = 0; j < binding_count; j++) {
            if (bindings[j].unit == sampler->unit) tracked = true;
        }
        if (tracked == false) {
            return fail(reason, reason_size,
                        @"sampler %s names an unbound texture unit", sampler->name);
        }
    }
    return EU4_OK;
}

static Eu4Status validate_state_descriptor(const Eu4State *state, char *reason,
                                           size_t reason_size) {
    if (state->viewport[2] <= 0 || state->viewport[3] <= 0) {
        return fail(reason, reason_size, @"viewport has an invalid extent");
    }
    if (state->scissor &&
        (state->scissor_box[2] < 0 || state->scissor_box[3] < 0)) {
        return fail(reason, reason_size,
                    @"scissor rectangle has a negative extent");
    }
    return EU4_OK;
}

/* One draw's geometric invariant. `index_bytes/index_size` views the index
 * resource as it is effective at this operation; NULL selects the declared
 * resource. */
static Eu4Status validate_draw_descriptor(const Eu4Workload *workload,
                                          const Eu4Draw *draw,
                                          const Eu4Attribute *attributes,
                                          size_t attribute_count,
                                          const uint8_t *index_bytes,
                                          size_t index_size, const Eu4Buffer *current, char *reason,
                                          size_t reason_size) {
    if (attribute_count > INT32_MAX ||
        (attribute_count > 0 && attributes == NULL)) {
        return fail(reason, reason_size, @"attribute descriptors are missing");
    }
    if (attribute_count == 0) {
        return unsupported(reason, reason_size, @"the draw declares no vertex attributes");
    }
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
        const Eu4Bytes indexes = current != NULL
            ? current[draw->index_buffer].bytes
            : workload->buffers[draw->index_buffer].bytes;
        const uint8_t *bytes = index_bytes != NULL ? index_bytes : indexes.data;
        size_t size = index_bytes != NULL ? index_size : indexes.size;
        Eu4IndexRangeStatus range = eu4_gfx_indexed_range(
            bytes, size, draw->index_offset, width, draw->count,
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

    for (size_t i = 0; i < attribute_count; i++) {
        const Eu4Attribute *item = &attributes[i];
        for (size_t j = 0; j < i; j++) {
            if (attributes[j].location == item->location) {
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
        if (item->constant) {
            if (item->enabled || item->buffer_index != EU4_NO_BUFFER) {
                return fail(reason, reason_size,
                            @"constant attribute %zu also reads an array", i);
            }
            if (item->normalized || item->integer) {
                return fail(reason, reason_size,
                            @"constant attribute %zu declares array conversion", i);
            }
            if (!usable_name(item->name, sizeof(item->name))) {
                return fail(reason, reason_size,
                            @"constant attribute %zu has no GLSL name", i);
            }
            for (size_t c = 0; c < 4; c++) {
                if (!isfinite(item->constant_value[c])) {
                    return fail(reason, reason_size,
                                @"constant attribute %zu has a non-finite value", i);
                }
            }
            continue;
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
            const Eu4Bytes bound = current != NULL
                ? current[item->buffer_index].bytes
                : workload->buffers[item->buffer_index].bytes;
            if (end > bound.size) {
                return fail(reason, reason_size,
                            @"attribute %zu span runs past its buffer (%llu > %zu)", i,
                            (unsigned long long)end, bound.size);
            }
        } else if (item->buffer_index != EU4_NO_BUFFER &&
                   item->buffer_index >= workload->buffer_count) {
            return fail(reason, reason_size,
                        @"disabled attribute %zu references a missing buffer", i);
        }
    }
    return EU4_OK;
}

/* One per-draw validation sequence shared by both admitted forms. */
static Eu4Status validate_draw_operation(const Eu4Workload *workload,
                                         const Eu4DrawOperation *draw,
                                         const uint8_t *index_bytes,
                                         size_t index_size, const Eu4Buffer *current, char *reason,
                                         size_t reason_size) {
    Eu4Status status = validate_draw_descriptor(
        workload, &draw->draw, draw->attributes, draw->attribute_count,
        index_bytes, index_size, current, reason, reason_size);
    if (status != EU4_OK) return status;
    status = validate_uniform_set(draw->uniforms, draw->uniform_count, reason,
                                  reason_size);
    if (status != EU4_OK) return status;
    status = validate_texture_bindings(draw->texture_bindings,
                                       draw->texture_binding_count,
                                       workload->texture_count, reason,
                                       reason_size);
    if (status != EU4_OK) return status;
    status = validate_sampler_set(draw->samplers, draw->sampler_count,
                                  draw->uniforms, draw->uniform_count,
                                  draw->texture_bindings,
                                  draw->texture_binding_count, reason,
                                  reason_size);
    if (status != EU4_OK) return status;
    return validate_state_descriptor(&draw->state, reason, reason_size);
}

/* Temporal validity of the ordered form. This tracks referenced resources,
 * effective index bytes and feedback aliases; it is not a GPU model. */
Eu4Status eu4_workload_admit_texture(const Eu4Texture *texture, char *reason,
                                     size_t reason_size) {
    if (texture == NULL) {
        return fail(reason, reason_size, @"no texture descriptor was supplied");
    }
    if (texture->level_count == 0 || texture->level_count > INT32_MAX ||
        texture->levels == NULL) {
        return fail(reason, reason_size,
                    @"the texture declares levels without descriptors");
    }
    const bool cube = texture->target == GL_TEXTURE_CUBE_MAP;
    if ((texture->target != GL_TEXTURE_2D && !cube) ||
        texture->base_level != 0 || texture->max_level < 0 ||
        static_cast<size_t>(texture->max_level) + 1u != texture->level_count) {
        return unsupported(reason, reason_size,
                           @"incremental textures require a contiguous mip chain from level zero");
    }
    /* A mipmapped filter makes the draw-time rule check every declared level. */
    int32_t checked = 0;
    if (eu4_gfx_mip_chain(texture, GL_LINEAR_MIPMAP_LINEAR, nullptr, &checked,
                          nullptr) != EU4_MIP_CHAIN_OK ||
        checked != texture->max_level) {
        return unsupported(reason, reason_size,
                           @"incremental textures require one halving mip chain from level zero");
    }
    return validate_texture_set(texture, 1, reason, reason_size);
}

Eu4Status eu4_workload_admit_operation(const Eu4Workload *workload,
                                       const Eu4AdmissionState *state,
                                       const Eu4Operation *operation,
                                       size_t ordinal,
                                       const uint8_t *index_bytes,
                                       size_t index_size, char *reason,
                                       size_t reason_size) {
    if (workload == NULL || state == NULL || operation == NULL) {
        return fail(reason, reason_size, @"no operation admission input was supplied");
    }
    if (operation->kind == EU4_OP_DRAW) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        if (draw->target >= workload->target_count ||
            (state->target_alive && !state->target_alive[draw->target])) {
            return fail(reason, reason_size,
                        @"operation %zu draws to a missing target", ordinal);
        }
        if (draw->program >= workload->program_count ||
            (state->program_alive && !state->program_alive[draw->program])) {
            return fail(reason, reason_size,
                        @"operation %zu draws with a missing program", ordinal);
        }
        if (draw->attribute_count > 0 && draw->attributes == NULL) {
            return fail(reason, reason_size, @"attribute descriptors are missing");
        }
        for (size_t j = 0; j < draw->attribute_count; j++) {
            uint32_t bound = draw->attributes[j].buffer_index;
            if (bound == EU4_NO_BUFFER) continue;
            if (bound >= state->buffer_count) {
                return fail(reason, reason_size,
                            @"operation %zu reads a missing buffer", ordinal);
            }
            if (!state->buffer_alive[bound]) {
                return fail(reason, reason_size,
                            @"operation %zu reads a destroyed buffer", ordinal);
            }
        }
        if (draw->draw.indexed) {
            if (draw->draw.index_buffer >= state->buffer_count) {
                return fail(reason, reason_size,
                            @"operation %zu indexes a missing buffer", ordinal);
            }
            if (!state->buffer_alive[draw->draw.index_buffer]) {
                return fail(reason, reason_size,
                            @"operation %zu indexes a destroyed buffer", ordinal);
            }
        }
        if (draw->texture_binding_count > 0 && draw->texture_bindings == NULL) {
            return fail(reason, reason_size,
                        @"texture binding descriptors are missing");
        }
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            uint32_t bound = draw->texture_bindings[j].texture_index;
            if (bound >= state->texture_count || !state->texture_alive[bound]) {
                return fail(reason, reason_size,
                            @"operation %zu samples a destroyed texture", ordinal);
            }
        }
        Eu4Status status = validate_draw_operation(
            workload, draw, index_bytes, index_size, state->buffers, reason,
            reason_size);
        if (status != EU4_OK) return status;
        const Eu4Target *target = &workload->targets[draw->target];
        if (target->color_texture >= 0) {
            for (size_t j = 0; j < draw->texture_binding_count; j++) {
                if (draw->texture_bindings[j].texture_index ==
                    (uint32_t)target->color_texture) {
                    return fail(reason, reason_size,
                                @"operation %zu samples the attachment it writes",
                                ordinal);
                }
            }
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_CLEAR) {
        const Eu4Clear *clear = &operation->value.clear;
        if (clear->target >= workload->target_count ||
            (state->target_alive && !state->target_alive[clear->target])) {
            return fail(reason, reason_size,
                        @"operation %zu clears a missing target", ordinal);
        }
        const Eu4Target *target = &workload->targets[clear->target];
        if ((clear->mask & ~(EU4_CLEAR_COLOR | EU4_CLEAR_DEPTH |
                             EU4_CLEAR_STENCIL)) != 0 ||
            clear->mask == 0) {
            return fail(reason, reason_size,
                        @"operation %zu clears an unknown buffer mask", ordinal);
        }
        if ((clear->mask & EU4_CLEAR_DEPTH) && target->depth_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu clears a missing depth attachment", ordinal);
        }
        if ((clear->mask & EU4_CLEAR_STENCIL) && target->stencil_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu clears a missing stencil attachment", ordinal);
        }
        for (size_t j = 0; j < 4; j++) {
            if (!isfinite(clear->color[j])) {
                return fail(reason, reason_size,
                            @"operation %zu has a non-finite clear colour", ordinal);
            }
            if (clear->state.color_mask[j] > 1) {
                return fail(reason, reason_size,
                            @"operation %zu has an invalid colour mask", ordinal);
            }
        }
        if (!(clear->depth >= 0.0 && clear->depth <= 1.0)) {
            return fail(reason, reason_size,
                        @"operation %zu has a depth outside [0,1]", ordinal);
        }
        if (clear->stencil < 0 || clear->stencil > 255) {
            return fail(reason, reason_size,
                        @"operation %zu has an invalid stencil value", ordinal);
        }
        return validate_state_descriptor(&clear->state, reason, reason_size);
    }
    if (operation->kind == EU4_OP_BUFFER_UPDATE) {
        const Eu4BufferUpdate *update = &operation->value.buffer_update;
        if (update->buffer >= state->buffer_count ||
            !state->buffer_alive[update->buffer]) {
            return fail(reason, reason_size,
                        @"operation %zu updates a destroyed buffer", ordinal);
        }
        size_t size = state->buffers[update->buffer].bytes.size;
        if (!valid_bytes(update->data) || update->offset > size ||
            update->data.size > size - update->offset) {
            return fail(reason, reason_size,
                        @"operation %zu updates beyond its buffer extent", ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_DESTROY) {
        uint32_t buffer = operation->value.buffer_destroy.buffer;
        if (buffer >= state->buffer_count || !state->buffer_alive[buffer]) {
            return fail(reason, reason_size,
                        @"operation %zu destroys a missing or dead buffer", ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_RECREATE) {
        if (!state->allow_recreation) {
            return unsupported(reason, reason_size,
                               @"operation %zu recreates a retired allocation",
                               ordinal);
        }
        const Eu4BufferRecreate *recreate = &operation->value.buffer_recreate;
        if (recreate->buffer >= state->buffer_count ||
            state->buffer_alive[recreate->buffer]) {
            return fail(reason, reason_size,
                        @"operation %zu recreates a live or missing buffer", ordinal);
        }
        if (!valid_bytes(recreate->data)) {
            return fail(reason, reason_size,
                        @"operation %zu recreates with no payload", ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_UPDATE) {
        const Eu4TextureUpdate *update = &operation->value.texture_update;
        if (update->texture >= state->texture_count ||
            !state->texture_alive[update->texture]) {
            return fail(reason, reason_size,
                        @"operation %zu updates a missing texture", ordinal);
        }
        const Eu4Texture *texture = &state->textures[update->texture];
        if (texture->target != GL_TEXTURE_2D) {
            return unsupported(reason, reason_size,
                               @"operation %zu updates a non-2D texture", ordinal);
        }
        const Eu4TextureLevel *declared =
            eu4_gfx_texture_level(texture, update->level);
        if (declared == NULL) {
            return fail(reason, reason_size,
                        @"operation %zu names an undeclared texture level", ordinal);
        }
        if (declared->compressed) {
            return unsupported(reason, reason_size,
                               @"operation %zu updates a compressed texture level",
                               ordinal);
        }
        uint64_t payload = 0;
        Eu4Status status = level_payload(declared, false,
                                         state->require_cpu_storage, &payload,
                                         reason, reason_size);
        if (status != EU4_OK) return status;
        if (!valid_bytes(update->data) || update->data.size != payload) {
            return fail(reason, reason_size,
                        @"operation %zu texture payload has the wrong extent",
                        ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
        uint32_t texture = operation->value.texture_destroy.texture;
        if (texture >= state->texture_count || !state->texture_alive[texture]) {
            return fail(reason, reason_size,
                        @"operation %zu destroys a missing or dead texture", ordinal);
        }
        if (state->textures[texture].level_count == 0) {
            return unsupported(reason, reason_size,
                               @"operation %zu destroys target-backed storage",
                               ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_RECREATE) {
        if (!state->allow_recreation) {
            return unsupported(reason, reason_size,
                               @"operation %zu recreates a retired allocation",
                               ordinal);
        }
        const Eu4TextureRecreate *recreate = &operation->value.texture_recreate;
        if (recreate->texture >= state->texture_count ||
            state->texture_alive[recreate->texture]) {
            return fail(reason, reason_size,
                        @"operation %zu recreates a live or missing texture", ordinal);
        }
        const Eu4Texture *texture = &state->textures[recreate->texture];
        if (texture->target != GL_TEXTURE_2D) {
            return unsupported(reason, reason_size,
                               @"operation %zu recreates a non-2D texture", ordinal);
        }
        if (texture->level_count != 1 ||
            texture->base_level != texture->max_level ||
            texture->levels[0].level != texture->base_level) {
            return unsupported(reason, reason_size,
                               @"operation %zu recreates multi-level storage",
                               ordinal);
        }
        const Eu4TextureLevel *declared =
            eu4_gfx_texture_level(texture, texture->base_level);
        if (declared == NULL || declared->compressed) {
            return unsupported(reason, reason_size,
                               @"operation %zu recreates compressed storage",
                               ordinal);
        }
        uint64_t payload = 0;
        Eu4Status status = level_payload(declared, false,
                                         state->require_cpu_storage, &payload,
                                         reason, reason_size);
        if (status != EU4_OK) return status;
        if (!valid_bytes(recreate->data) || recreate->data.size != payload) {
            return fail(reason, reason_size,
                        @"operation %zu texture payload has the wrong extent",
                        ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_FRAME) return EU4_OK;
    if (operation->kind == EU4_OP_TRANSFER) {
        const Eu4Transfer *transfer = &operation->value.transfer;
        if (transfer->source_target >= workload->target_count ||
            (state->target_alive && !state->target_alive[transfer->source_target])) {
            return fail(reason, reason_size,
                        @"operation %zu transfers from a missing target", ordinal);
        }
        const Eu4Target *src = &workload->targets[transfer->source_target];
        if (transfer->mask == 0 ||
            (transfer->mask & ~(EU4_CLEAR_COLOR | EU4_CLEAR_DEPTH |
                                EU4_CLEAR_STENCIL)) != 0) {
            return fail(reason, reason_size,
                        @"operation %zu transfer has an invalid buffer mask", ordinal);
        }
        if (transfer->filter != GL_NEAREST_FILTER &&
            transfer->filter != GL_LINEAR_FILTER) {
            return fail(reason, reason_size,
                        @"operation %zu transfer has an invalid filter", ordinal);
        }
        if ((transfer->mask & (EU4_CLEAR_DEPTH | EU4_CLEAR_STENCIL)) != 0 &&
            transfer->filter != GL_NEAREST_FILTER) {
            return fail(reason, reason_size,
                        @"operation %zu depth or stencil transfer requires nearest filtering",
                        ordinal);
        }
        if ((transfer->mask & EU4_CLEAR_DEPTH) != 0 && src->depth_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu transfers depth from a target without depth", ordinal);
        }
        if ((transfer->mask & EU4_CLEAR_STENCIL) != 0 && src->stencil_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu transfers stencil from a target without stencil", ordinal);
        }
        if (transfer->scissor &&
            (transfer->scissor_box[2] < 0 || transfer->scissor_box[3] < 0)) {
            return fail(reason, reason_size,
                        @"operation %zu transfer scissor has a negative extent", ordinal);
        }
        auto rect_in_bounds = [](const int32_t r[4], uint32_t w, uint32_t h) {
            return r[0] >= 0 && r[1] >= 0 && r[2] >= 0 && r[3] >= 0 &&
                   r[0] != r[2] && r[1] != r[3] &&
                   (uint32_t)r[0] <= w && (uint32_t)r[2] <= w &&
                   (uint32_t)r[1] <= h && (uint32_t)r[3] <= h;
        };
        if (!rect_in_bounds(transfer->src_rect, src->width, src->height)) {
            return fail(reason, reason_size,
                        @"operation %zu transfer source rectangle is outside its target",
                        ordinal);
        }
        if (transfer->dst_is_texture) {
            if (transfer->destination_target != EU4_NO_TARGET ||
                transfer->destination_texture >= state->texture_count ||
                !state->texture_alive[transfer->destination_texture]) {
                return fail(reason, reason_size,
                            @"operation %zu transfers to a missing texture", ordinal);
            }
            if (src->color_texture >= 0 &&
                (uint32_t)src->color_texture == transfer->destination_texture) {
                return fail(reason, reason_size,
                            @"operation %zu transfers a target into its own colour texture",
                            ordinal);
            }
            if (transfer->mask != EU4_CLEAR_COLOR ||
                transfer->filter != GL_NEAREST_FILTER ||
                transfer->scissor) {
                return fail(reason, reason_size,
                            @"operation %zu texture transfer requires un-scissored nearest colour copy",
                            ordinal);
            }
            const Eu4Texture *tex = &state->textures[transfer->destination_texture];
            if (tex->target != GL_TEXTURE_2D) {
                return unsupported(reason, reason_size,
                                   @"operation %zu transfers into a non-2D texture", ordinal);
            }
            uint32_t dst_w = 0, dst_h = 0;
            if (tex->level_count == 0) {
                if (transfer->destination_level != 0) {
                    return fail(reason, reason_size,
                                @"operation %zu transfers to a nonzero level of target storage",
                                ordinal);
                }
                bool found = false;
                for (size_t t = 0; t < workload->target_count; t++) {
                    if (workload->targets[t].color_texture ==
                        (int32_t)transfer->destination_texture) {
                        dst_w = workload->targets[t].width;
                        dst_h = workload->targets[t].height;
                        found = true;
                        break;
                    }
                }
                if (!found) {
                    return fail(reason, reason_size,
                                @"operation %zu destination target texture has no owner",
                                ordinal);
                }
            } else {
                const Eu4TextureLevel *level =
                    eu4_gfx_texture_level(tex, transfer->destination_level);
                if (level == NULL) {
                    return fail(reason, reason_size,
                                @"operation %zu transfers to an undeclared texture level",
                                ordinal);
                }
                if (level->compressed) {
                    return unsupported(reason, reason_size,
                                       @"operation %zu transfers into a compressed texture",
                                       ordinal);
                }
                dst_w = level->width;
                dst_h = level->height;
            }
            if (!rect_in_bounds(transfer->dst_rect, dst_w, dst_h) ||
                transfer->src_rect[2] <= transfer->src_rect[0] ||
                transfer->src_rect[3] <= transfer->src_rect[1] ||
                transfer->dst_rect[2] <= transfer->dst_rect[0] ||
                transfer->dst_rect[3] <= transfer->dst_rect[1] ||
                (transfer->src_rect[2] - transfer->src_rect[0]) !=
                    (transfer->dst_rect[2] - transfer->dst_rect[0]) ||
                (transfer->src_rect[3] - transfer->src_rect[1]) !=
                    (transfer->dst_rect[3] - transfer->dst_rect[1])) {
                return fail(reason, reason_size,
                            @"operation %zu texture transfer rectangles do not match or exceed bounds",
                            ordinal);
            }
            return EU4_OK;
        }
        if (transfer->destination_texture != EU4_NO_TEXTURE_INDEX ||
            transfer->destination_level != 0 ||
            transfer->destination_target >= workload->target_count ||
            (state->target_alive && !state->target_alive[transfer->destination_target])) {
            return fail(reason, reason_size,
                        @"operation %zu transfers to a missing target", ordinal);
        }
        if (transfer->destination_target == transfer->source_target) {
            return fail(reason, reason_size,
                        @"operation %zu transfers a target onto itself", ordinal);
        }
        const Eu4Target *dst = &workload->targets[transfer->destination_target];
        if (!rect_in_bounds(transfer->dst_rect, dst->width, dst->height)) {
            return fail(reason, reason_size,
                        @"operation %zu transfer destination rectangle is outside its target",
                        ordinal);
        }
        if ((transfer->mask & EU4_CLEAR_DEPTH) != 0 && dst->depth_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu transfers depth to a target without depth", ordinal);
        }
        if ((transfer->mask & EU4_CLEAR_STENCIL) != 0 && dst->stencil_bits == 0) {
            return fail(reason, reason_size,
                        @"operation %zu transfers stencil to a target without stencil", ordinal);
        }
        if (src->samples > 1) {
            if (dst->samples != 1 && dst->samples != src->samples) {
                return fail(reason, reason_size,
                            @"operation %zu multisample transfer sample counts are incompatible",
                            ordinal);
            }
            if ((transfer->src_rect[2] - transfer->src_rect[0]) !=
                    (transfer->dst_rect[2] - transfer->dst_rect[0]) ||
                (transfer->src_rect[3] - transfer->src_rect[1]) !=
                    (transfer->dst_rect[3] - transfer->dst_rect[1])) {
                return fail(reason, reason_size,
                            @"operation %zu multisample resolve requires matching extents",
                            ordinal);
            }
        } else if (dst->samples > 1) {
            return fail(reason, reason_size,
                        @"operation %zu cannot transfer single-sample into multisampled target",
                        ordinal);
        }
        return EU4_OK;
    }
    return fail(reason, reason_size, @"operation %zu has an unknown kind", ordinal);
}

/* Initial descriptor validity shared by the complete ordered workload and the
 * admitted incremental seed: targets, programs, output target, resource tables,
 * program descriptors and target-owned storage. Operations are admitted
 * separately by the caller. */
static Eu4Status validate_initial(const Eu4Workload *workload, bool seed,
                                  char *reason, size_t reason_size) {
    const bool empty = seed && workload->target_count == 0 &&
                       workload->program_count == 0 &&
                       workload->output_target == UINT32_MAX;
    if (!empty && (workload->target_count == 0 || workload->targets == NULL)) {
        return fail(reason, reason_size, @"ordered workload declares no targets");
    }
    bool has_draw = false;
    for (size_t i = 0; i < workload->operation_count && workload->operations != NULL; i++) {
        if (workload->operations[i].kind == EU4_OP_DRAW) { has_draw = true; break; }
    }
    if (!empty && ((workload->program_count == 0 && has_draw) ||
                   (workload->program_count > 0 && workload->programs == NULL))) {
        return fail(reason, reason_size, @"ordered workload declares no programs");
    }
    if (!empty && workload->output_target >= workload->target_count) {
        return fail(reason, reason_size, @"ordered workload output is not a target");
    }
    Eu4Status status = validate_resource_tables(workload, reason,
                                                reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < workload->program_count; i++) {
        status = eu4_workload_admit_program(&workload->programs[i], reason,
                                              reason_size);
        if (status != EU4_OK) return status;
    }
    /* Every target-backed texture is created by exactly one target. */
    for (size_t i = 0; i < workload->texture_count; i++) {
        if (workload->textures[i].level_count != 0) continue;
        size_t owners = 0;
        for (size_t j = 0; j < workload->target_count; j++) {
            if (workload->targets[j].color_texture == (int32_t)i) owners++;
        }
        if (owners != 1) {
            return fail(reason, reason_size,
                        @"texture %zu has no levels and is not one target's storage",
                        i);
        }
    }
    for (size_t i = 0; i < workload->target_count; i++) {
        const Eu4Target *target = &workload->targets[i];
        status = eu4_workload_admit_target(target, false, reason, reason_size);
        if (status != EU4_OK) return status;
        if (target->color_texture < 0) continue;
        if ((size_t)target->color_texture >= workload->texture_count ||
            workload->textures[target->color_texture].target != GL_TEXTURE_2D ||
            workload->textures[target->color_texture].level_count != 0 ||
            workload->textures[target->color_texture].levels != NULL) {
            return fail(reason, reason_size,
                        @"target %zu colour texture is not target-owned 2D storage", i);
        }
    }

    return EU4_OK;
}

bool eu4_observation_resource(const Eu4Workload *workload, Eu4Observation *request,
                              Eu4ObservationExtent *extent) {
    if (request->operation >= workload->operation_count) return false;
    if (request->kind == EU4_OBSERVE_DESTINATION) {
        const Eu4Operation *op = &workload->operations[request->operation];
        if (op->kind != EU4_OP_TRANSFER || !(op->value.transfer.mask & EU4_CLEAR_COLOR)) return false;
        const Eu4Transfer &t = op->value.transfer;
        request->kind = t.dst_is_texture ? EU4_OBSERVE_TEXTURE : EU4_OBSERVE_TARGET;
        request->target = t.dst_is_texture ? t.destination_texture : t.destination_target;
        request->level = t.dst_is_texture ? t.destination_level : 0;
    }
    int32_t target = -1;
    if (request->kind == EU4_OBSERVE_TARGET) {
        if (request->target >= workload->target_count || request->level) return false;
        target = (int32_t)request->target;
    } else if (request->kind == EU4_OBSERVE_TEXTURE && request->target < workload->texture_count) {
        const Eu4Texture *texture = &workload->textures[request->target];
        if (texture->target != GL_TEXTURE_2D || request->level < texture->base_level) return false;
        if (texture->level_count) {
            const Eu4TextureLevel *level = eu4_gfx_texture_level(texture, request->level);
            if (!level || level->compressed || (level->internal_format != GL_RGBA8 &&
                    level->internal_format != GL_RGB8 && level->internal_format != GL_SRGB8_ALPHA8))
                return false;
            *extent = {level->width, level->height, -1};
            return true;
        }
        if (request->level) return false;
        for (size_t i = 0; i < workload->target_count; ++i)
            if (workload->targets[i].color_texture == (int32_t)request->target) target = (int32_t)i;
        if (target < 0) return false;
    } else return false;
    const Eu4Target &definition = workload->targets[target];
    *extent = {definition.width, definition.height, target};
    return true;
}

static Eu4Status validate_ordered_with_observations(
    const Eu4Workload *workload, const Eu4ObservationSchedule *schedule,
    char *reason, size_t reason_size) {
    Eu4Status status = validate_initial(workload, false, reason, reason_size);
    if (status != EU4_OK) return status;
    if (workload->operation_count == 0 || workload->operations == NULL) {
        return fail(reason, reason_size, @"ordered workload declares no operations");
    }
    /* Byte-level temporal inspection is required only for buffers whose
       effective indices a later draw decodes. */
    const size_t nbuf = workload->buffer_count == 0 ? 1 : workload->buffer_count;
    const size_t ntex = workload->texture_count == 0 ? 1 : workload->texture_count;
    bool *indexed = (bool *)calloc(nbuf, sizeof(bool));
    Eu4Liveness *alive = (Eu4Liveness *)calloc(nbuf, sizeof(Eu4Liveness));
    Eu4Liveness *texture_alive = (Eu4Liveness *)calloc(ntex, sizeof(Eu4Liveness));
    Eu4Buffer *current = (Eu4Buffer *)calloc(nbuf, sizeof(Eu4Buffer));
    uint8_t **effective = (uint8_t **)calloc(nbuf, sizeof(uint8_t *));
    uint8_t *target_defined = (uint8_t *)calloc(workload->target_count, sizeof(uint8_t));
    int32_t *texture_owner = (int32_t *)malloc(ntex * sizeof(int32_t));
    Eu4Status result = EU4_OK;
    size_t drawable_count = 0;
    if (indexed == NULL || effective == NULL || alive == NULL ||
        texture_alive == NULL || current == NULL || target_defined == NULL ||
        texture_owner == NULL) {
        result = fail(reason, reason_size, @"out of memory");
        goto cleanup;
    }
    for (size_t i = 0; i < workload->buffer_count; i++) {
        alive[i] = 1;
        current[i] = workload->buffers[i];
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        texture_alive[i] = 1;
        texture_owner[i] = -1;
    }
    for (size_t i = 0; i < workload->target_count; i++) {
        target_defined[i] = (uint8_t)eu4_gfx_target_initial_aspects(&workload->targets[i]);
        if (workload->targets[i].drawable) drawable_count++;
        if (workload->targets[i].color_texture >= 0) {
            texture_owner[workload->targets[i].color_texture] = (int32_t)i;
        }
    }
    if (drawable_count > 1) {
        result = fail(reason, reason_size,
                      @"an ordered workload may declare at most one drawable target");
        goto cleanup;
    }
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind == EU4_OP_DRAW &&
            operation->value.draw.draw.indexed &&
            operation->value.draw.draw.index_buffer < workload->buffer_count) {
            indexed[operation->value.draw.draw.index_buffer] = true;
        }
    }
    {
    Eu4AdmissionState state = {
        current, alive, workload->textures, texture_alive,
        workload->buffer_count, workload->texture_count, true, true, nullptr, nullptr};
    size_t next_obs = 0;
    const size_t obs_count = schedule != NULL ? schedule->count : 0;
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        const uint8_t *index_bytes = NULL;
        size_t index_size = 0;
        if (operation->kind == EU4_OP_DRAW &&
            operation->value.draw.draw.indexed &&
            operation->value.draw.draw.index_buffer < workload->buffer_count &&
            effective[operation->value.draw.draw.index_buffer] != NULL) {
            index_bytes = effective[operation->value.draw.draw.index_buffer];
            index_size =
                current[operation->value.draw.draw.index_buffer].bytes.size;
        }
        result = eu4_workload_admit_operation(workload, &state, operation, i,
                                              index_bytes, index_size, reason,
                                              reason_size);
        if (result != EU4_OK) break;
        if (operation->kind == EU4_OP_CLEAR) {
            const Eu4Clear *clear = &operation->value.clear;
            const Eu4Target *target = &workload->targets[clear->target];
            uint32_t established = 0u;
            const uint32_t bad = eu4_gfx_clear_undefined_write(
                target, clear, target_defined[clear->target], &established);
            if (bad != 0u) {
                const char *aspect = (bad & EU4_ASPECT_COLOR) ? "colour"
                    : (bad & EU4_ASPECT_DEPTH) ? "depth" : "stencil";
                result = fail(reason, reason_size,
                              @"operation %zu partial %s clear requires defined %s contents",
                              i, aspect, aspect);
                break;
            }
            target_defined[clear->target] |= (uint8_t)established;
        } else if (operation->kind == EU4_OP_DRAW) {
            const Eu4DrawOperation *draw = &operation->value.draw;
            const Eu4Target *target = &workload->targets[draw->target];
            const uint32_t bad = eu4_gfx_draw_undefined_reads(
                target, &draw->state, target_defined[draw->target]);
            if (bad != 0u) {
                const char *msg = (bad & EU4_ASPECT_COLOR)
                    ? "blends onto an undefined colour attachment"
                    : (bad & EU4_ASPECT_DEPTH)
                    ? "depth-tests an undefined depth attachment"
                    : "stencil-tests an undefined stencil attachment";
                result = fail(reason, reason_size, @"operation %zu %s", i, msg);
                break;
            }
            for (size_t b = 0; b < draw->texture_binding_count; b++) {
                int32_t owner = texture_owner[draw->texture_bindings[b].texture_index];
                if (owner >= 0 && !(target_defined[owner] & EU4_ASPECT_COLOR)) {
                    result = fail(reason, reason_size,
                                  @"operation %zu samples a target with undefined colour contents",
                                  i);
                    break;
                }
            }
            if (result != EU4_OK) break;
        } else if (operation->kind == EU4_OP_TRANSFER) {
            const Eu4Transfer *transfer = &operation->value.transfer;
            const uint8_t required = (uint8_t)eu4_gfx_clear_mask_to_aspects(transfer->mask);
            if ((target_defined[transfer->source_target] & required) != required) {
                result = fail(reason, reason_size,
                              @"operation %zu transfers from an undefined attachment aspect", i);
                break;
            }
            if (!transfer->dst_is_texture) {
                const Eu4Target *dst = &workload->targets[transfer->destination_target];
                uint32_t def = target_defined[transfer->destination_target];
                if (!eu4_gfx_transfer_apply_defined(transfer->dst_rect, transfer->scissor,
                                                    transfer->scissor_box,
                                                    dst->width, dst->height, required, &def)) {
                    result = fail(reason, reason_size,
                                  @"operation %zu partial transfer requires defined destination contents",
                                  i);
                    break;
                }
                target_defined[transfer->destination_target] = (uint8_t)def;
            } else {
                int32_t owner = texture_owner[transfer->destination_texture];
                if (owner >= 0) {
                    const Eu4Target *dst = &workload->targets[owner];
                    uint32_t def = target_defined[owner];
                    if (!eu4_gfx_transfer_apply_defined(transfer->dst_rect, false, NULL,
                                                        dst->width, dst->height,
                                                        EU4_ASPECT_COLOR, &def)) {
                        result = fail(reason, reason_size,
                                      @"operation %zu partial transfer requires defined target texture contents",
                                      i);
                        break;
                    }
                    target_defined[owner] = (uint8_t)def;
                }
            }
        } else if (operation->kind == EU4_OP_FRAME) {
            if (i == 0) {
                result = fail(reason, reason_size,
                              @"a frame boundary must follow an operation");
                break;
            }
            if (!(target_defined[workload->output_target] & EU4_ASPECT_COLOR)) {
                result = fail(reason, reason_size,
                              @"operation %zu presents a target with undefined colour contents", i);
                break;
            }
        } else if (operation->kind == EU4_OP_BUFFER_UPDATE) {
            const Eu4BufferUpdate *update = &operation->value.buffer_update;
            if (update->data.size > 0 && indexed[update->buffer]) {
                size_t size = current[update->buffer].bytes.size;
                if (effective[update->buffer] == NULL) {
                    effective[update->buffer] =
                        (uint8_t *)malloc(size == 0 ? 1 : size);
                    if (effective[update->buffer] == NULL) {
                        result = fail(reason, reason_size, @"out of memory");
                        break;
                    }
                    memcpy(effective[update->buffer],
                           current[update->buffer].bytes.data,
                           size);
                }
                memcpy(effective[update->buffer] + update->offset,
                       update->data.data, update->data.size);
            }
        } else if (operation->kind == EU4_OP_BUFFER_DESTROY) {
            alive[operation->value.buffer_destroy.buffer] = 0;
        } else if (operation->kind == EU4_OP_BUFFER_RECREATE) {
            const Eu4BufferRecreate *recreate =
                &operation->value.buffer_recreate;
            current[recreate->buffer].bytes = recreate->data;
            free(effective[recreate->buffer]);
            effective[recreate->buffer] = NULL;
            alive[recreate->buffer] = 1;
        } else if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
            texture_alive[operation->value.texture_destroy.texture] = 0;
        } else if (operation->kind == EU4_OP_TEXTURE_RECREATE) {
            texture_alive[operation->value.texture_recreate.texture] = 1;
        }
        while (next_obs < obs_count && schedule->items[next_obs].operation == i) {
            Eu4Observation item = schedule->items[next_obs];
            Eu4ObservationExtent extent;
            if (!eu4_observation_resource(workload, &item, &extent) ||
                (item.kind == EU4_OBSERVE_TEXTURE && !texture_alive[item.target])) {
                result = fail(reason, reason_size, @"observation %zu requires an available resource", next_obs);
                break;
            }
            if (extent.target_backing >= 0 && !(target_defined[extent.target_backing] & EU4_ASPECT_COLOR)) {
                result = fail(reason, reason_size, @"observation %zu has undefined colour contents", next_obs);
                break;
            }
            next_obs++;
        }
        if (result != EU4_OK) break;
        // A frame observation sees the presented contents before drawable reuse.
        if (operation->kind == EU4_OP_FRAME && i + 1 < workload->operation_count) {
            for (size_t t = 0; t < workload->target_count; t++)
                if (workload->targets[t].drawable) target_defined[t] = 0u;
        }
    }
    if (result == EU4_OK && (!schedule || !schedule->bounded) &&
        !(target_defined[workload->output_target] & EU4_ASPECT_COLOR)) {
        result = fail(reason, reason_size,
                      @"ordered workload output target has undefined colour contents");
    }
    }
cleanup:
    if (effective != NULL) {
        for (size_t i = 0; i < workload->buffer_count; i++) free(effective[i]);
    }
    free(effective); free(indexed); free(alive); free(texture_alive);
    free(current); free(target_defined); free(texture_owner);
    return result;
}

static Eu4Status validate_ordered(const Eu4Workload *workload, char *reason,
                                  size_t reason_size) {
    return validate_ordered_with_observations(workload, NULL, reason,
                                              reason_size);
}

Eu4Status eu4_workload_check_observations(
    const Eu4Workload *workload, const Eu4ObservationSchedule *schedule,
    char *reason, size_t reason_size) {
    if (!schedule || (!schedule->count && !schedule->bounded)) return EU4_OK;
    if (!workload || !workload->operations || (schedule->count && !schedule->items)) {
        return fail(reason, reason_size, @"observation schedule is missing");
    }
    Eu4Observation prev = {};
    for (size_t i = 0; i < schedule->count; i++) {
        Eu4Observation item = schedule->items[i];
        Eu4ObservationExtent extent;
        if (!eu4_observation_resource(workload, &item, &extent))
            return fail(reason, reason_size, @"observation %zu names an unsupported resource or operation", i);
        if (i > 0 && (item.operation < prev.operation ||
            (item.operation == prev.operation &&
             (item.kind < prev.kind || (item.kind == prev.kind &&
                (item.target < prev.target || (item.target == prev.target && item.level <= prev.level)))))))
            return fail(reason, reason_size,
                        @"observation %zu is not in strictly increasing (operation, resource, level) order", i);
        prev = item;
    }
    return validate_ordered_with_observations(workload, schedule, reason,
                                              reason_size);
}

Eu4Status eu4_workload_admit_seed(const Eu4Workload *workload, char *reason,
                                  size_t reason_size) {
    if (workload == NULL) {
        return fail(reason, reason_size, @"no seed workload was supplied");
    }
    Eu4Status status = validate_initial(workload, true, reason, reason_size);
    if (status != EU4_OK) return status;
    if (workload->operation_count != 0 || workload->operations != NULL) {
        return fail(reason, reason_size,
                    @"an incremental seed declares no future operations");
    }
    /* Incremental allocations own their payloads; a seed may not smuggle
       borrowed buffer or sampled-texture payload into the mutable tables. Only
       target-owned (level-less) storage is admissible from the seed. */
    if (workload->buffer_count != 0 || workload->buffers != NULL) {
        return fail(reason, reason_size,
                    @"an incremental seed declares no initial buffers");
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        if (workload->textures[i].level_count != 0) {
            return fail(reason, reason_size,
                        @"an incremental seed declares no initial sampled textures");
        }
    }
    return EU4_OK;
}

Eu4Status eu4_workload_validate(const Eu4Workload *workload, char *reason,
                                size_t reason_size) {
    if (workload == NULL) {
        return fail(reason, reason_size, @"no workload was supplied");
    }
    return validate_ordered(workload, reason, reason_size);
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
    if (eu4_io_field(root, @"format_version", &version) == false || version != 1u) {
        return fail(reason, reason_size, @"unsupported workload format version");
    }
    Eu4Loader loader = {
        .directory = directory,
        .by_id = [NSMutableDictionary dictionary],
        .buffer_by_id = [NSMutableDictionary dictionary],
        .texture_by_id = [NSMutableDictionary dictionary],
    };
    workload->owner = (void *)CFBridgingRetain(loader.by_id);

    NSArray *resources = eu4_io_array(root, @"resources");
    if (resources == nil || (root[@"operations"] == nil && resources.count == 0)) {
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

    NSDictionary *document = root;
    if (root[@"operations"] == nil) {
        return fail(reason, reason_size,
                    @"a historical single-draw workload must be prepared by the "
                    @"Python workload boundary before native loading");
    }
    {
        static NSString *const single_keys[] = {
            @"target", @"program", @"draw", @"state", @"attributes", @"uniforms",
            @"samplers", @"texture_bindings"};
        for (size_t i = 0; i < sizeof(single_keys) / sizeof(single_keys[0]); i++) {
            if (root[single_keys[i]] != nil) {
                return fail(reason, reason_size,
                            @"an ordered workload cannot also carry single-draw "
                            @"descriptors");
            }
        }
    }
    Eu4Status status = load_ordered(&loader, workload, document, reason,
                                    reason_size);
    if (status == EU4_OK) {
        status = eu4_workload_validate(workload, reason, reason_size);
    }
    return status;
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
    for (size_t i = 0; i < workload->texture_count; i++) {
        free(workload->textures[i].levels);
    }
    free(workload->textures);
    free(workload->targets);
    for (size_t i = 0; i < workload->program_count; i++) {
        free(workload->programs[i].constants);
    }
    free(workload->programs);
    for (size_t i = 0; i < workload->operation_count; i++) {
        Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_DRAW) continue;
        free(operation->value.draw.attributes);
        free(operation->value.draw.uniforms);
        free(operation->value.draw.texture_bindings);
        free(operation->value.draw.samplers);
    }
    free(workload->operations);
    CFBridgingRelease(workload->owner);
    memset(workload, 0, sizeof(*workload));
}
