// Shared Metal submission and direct target readback (E.3b extraction).
// Rendering semantics stay in the backend; this owns only the common
// command-completion check and retained-output byte path.

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "adapter_metal_common.h"
#include <algorithm>

#include "metal/backend.h"
#include "adapter_io.h"
#include "sha256.h"
#include "workload_io.h"

/* Derived program artifact parsing shared by finite replay and the live
 * shader path. The parser is the one structural admission of a translated
 * program; callers keep `retained` alive for as long as the program is used. */

static Eu4Status parser_reason(char *reason, size_t size, Eu4Status status,
                               const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return status;
}

/* Read and verify one generated MSL stage. */
static Eu4Status load_stage(NSString *directory, NSDictionary *stage,
                            NSData **data_out, Eu4Bytes *bytes, char *entry,
                            char *identity, char *reason, size_t reason_size) {
    NSString *source = eu4_io_string(stage, @"source");
    if (!eu4_io_name(stage, @"entry_point", entry, EU4_NAME_CAP) ||
        entry[0] == 0) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no valid entry point");
    }
    if (!eu4_io_name(stage, @"original_sha256", identity, EU4_HASH_CAP) ||
        identity[0] == 0) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no original source identity");
    }
    NSString *declared_digest = eu4_io_string(stage, @"msl_sha256");
    if (declared_digest == nil) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage has no generated source digest");
    }
    char detail[256] = {0};
    NSData *data = nil;
    Eu4Status status = eu4_io_read_file(directory, source, NSNotFound,
                                        declared_digest, &data, detail,
                                        sizeof(detail));
    if (status != EU4_OK) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a program stage digest/source check failed: %s", detail);
    }
    *data_out = data;
    *bytes = (Eu4Bytes){(const uint8_t *)data.bytes, data.length};
    return EU4_OK;
}

/* The artifact carries one record per required attribute: its captured
 * location and component width. Both are executable-interface admission. */
static Eu4Status load_attributes(NSDictionary *records, Eu4MetalProgram *program,
                                 char *reason, size_t reason_size) {
    if (![records isKindOfClass:NSDictionary.class]) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no attribute linkage");
    }
    for (NSString *name in records) {
        NSDictionary *record = records[name];
        uint32_t location = 0;
        uint32_t width = 0;
        char text[EU4_NAME_CAP] = {0};
        if (![record isKindOfClass:NSDictionary.class] ||
            !eu4_io_copy_name(name, text, sizeof(text)) || text[0] == 0 ||
            !eu4_io_field(record, @"location", &location) ||
            location > EU4_METAL_MAX_BUFFER_INDEX ||
            !eu4_io_field(record, @"components", &width) ||
            width < 1 || width > 4) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the program attribute linkage is invalid");
        }
        if (program->attributes[location].components != 0) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the program attribute linkage is invalid: two "
                              "attributes share one location");
        }
        memcpy(program->attributes[location].name, text, sizeof(text));
        program->attributes[location].components = (uint8_t)width;
    }
    return EU4_OK;
}

/* A sampler record carries its unit, name and orientation. */
static Eu4Status load_samplers(NSArray *records, Eu4MetalProgram *program,
                               char *reason, size_t reason_size) {
    if (records == nil) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact has no valid sampler list");
    }
    for (id item in records) {
        if (![item isKindOfClass:NSDictionary.class]) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is invalid");
        }
        NSDictionary *record = (NSDictionary *)item;
        char name[EU4_NAME_CAP] = {0};
        uint32_t unit = 0;
        uint32_t stages = EU4_STAGE_FRAGMENT;
        bool cube = false;
        bool flip = false;
        id value = record[@"stages"];
        if (value != nil && value != [NSNull null] &&
            !eu4_io_decode(value, &stages)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler stage scope is invalid");
        }
        if (stages == 0 ||
            (stages & ~(EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) != 0) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler stage scope is invalid");
        }
        value = record[@"cube"];
        if (value != nil && value != [NSNull null] && !eu4_io_decode(value, &cube)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler type is invalid");
        }
        value = record[@"flip_v"];
        if (value != nil && value != [NSNull null] && !eu4_io_decode(value, &flip)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler orientation is invalid");
        }
        if (!eu4_io_name(record, @"name", name, sizeof(name)) || name[0] == 0 ||
            !eu4_io_field(record, @"unit", &unit) ||
            unit > EU4_METAL_MAX_SAMPLER_INDEX) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program sampler binding is invalid");
        }
        if (program->samplers[unit].name[0] != 0) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "two samplers share one Metal unit");
        }
        memcpy(program->samplers[unit].name, name, sizeof(name));
        program->samplers[unit].stages = stages;
        program->samplers[unit].cube = cube;
        program->samplers[unit].flip_v = flip;
    }
    return EU4_OK;
}

/* Decode the ordinary-uniform member table. */
static Eu4Status load_uniforms(NSDictionary *record, size_t uniform_bound,
                               Eu4MetalProgram *program, NSMutableData **storage,
                               char *reason, size_t reason_size) {
    if (record == nil || record == (id)[NSNull null]) return EU4_OK;
    if (![record isKindOfClass:NSDictionary.class]) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout is not an object");
    }
    uint32_t binding = 0;
    NSArray *members = eu4_io_array(record, @"members");
    if (!eu4_io_field(record, @"binding", &binding) || members == nil ||
        members.count == 0) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout is incomplete");
    }
    if (members.count > uniform_bound ||
        members.count > SIZE_MAX / sizeof(Eu4MetalUniform)) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program uniform layout exceeds the workload's "
                          "uniform bindings");
    }
    NSMutableData *data = [NSMutableData
        dataWithLength:members.count * sizeof(Eu4MetalUniform)];
    if (data == nil) {
        return parser_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory for the program uniform layout");
    }
    Eu4MetalUniform *decoded = (Eu4MetalUniform *)data.mutableBytes;
    for (NSUInteger i = 0; i < members.count; i++) {
        id item = members[i];
        if (![item isKindOfClass:NSDictionary.class] ||
            !eu4_io_name(item, @"name", decoded[i].name,
                         sizeof(decoded[i].name)) ||
            !eu4_io_field(item, @"components", &decoded[i].components) ||
            !eu4_io_field(item, @"stages", &decoded[i].stages) ||
            !eu4_io_field(item, @"offset", &decoded[i].offset) ||
            !eu4_io_field(item, @"array_length", &decoded[i].array_length)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform member is invalid");
        }
        decoded[i].captured_elements =
            decoded[i].array_length > 0 ? decoded[i].array_length : 1;
        id captured = item[@"captured_elements"];
        if (captured != nil && captured != (id)[NSNull null] &&
            !eu4_io_field(item, @"captured_elements",
                          &decoded[i].captured_elements)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform captured extent is invalid");
        }
        if (decoded[i].captured_elements == 0 ||
            decoded[i].captured_elements > (decoded[i].array_length > 0
                                                ? decoded[i].array_length : 1)) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a program uniform captured extent is outside the "
                              "declared array");
        }
    }
    program->uniforms = decoded;
    program->uniform_count = (size_t)members.count;
    program->uniform_binding = binding;
    *storage = data;
    return EU4_OK;
}

/* Parse one derived program artifact and admit its internal structure. */
Eu4Status eu4_metal_load_program_document(NSString *directory,
                                       NSDictionary *document,
                                       size_t uniform_bound,
                                       Eu4MetalProgram *program,
                                       NSMutableArray *retained, char *reason,
                                       size_t reason_size) {
    if (document[@"programs"] != nil) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "an ordered program index is not a single program artifact");
    }
    uint32_t format = 0;
    if (!eu4_io_field(document, @"format_version", &format) || format != 2u) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact format version is not supported");
    }
    NSDictionary *stages = document[@"stages"];
    NSDictionary *vertex_stage = [stages isKindOfClass:NSDictionary.class]
                                     ? stages[@"vertex"] : nil;
    NSDictionary *fragment_stage = [stages isKindOfClass:NSDictionary.class]
                                       ? stages[@"fragment"] : nil;
    if (![vertex_stage isKindOfClass:NSDictionary.class] ||
        ![fragment_stage isKindOfClass:NSDictionary.class]) {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the program artifact is missing a stage");
    }
    memset(program, 0, sizeof(*program));
    program->constants_binding = EU4_METAL_NO_BINDING;
    program->uniform_binding = EU4_METAL_NO_BINDING;
    Eu4Status status = EU4_OK;
    __attribute__((objc_precise_lifetime)) NSData *vertex_data = nil;
    __attribute__((objc_precise_lifetime)) NSData *fragment_data = nil;
    __attribute__((objc_precise_lifetime)) NSMutableData *uniform_data = nil;
    status = load_stage(directory, vertex_stage, &vertex_data, &program->vertex,
                        program->vertex_entry, program->vertex_identity, reason,
                        reason_size);
    if (status != EU4_OK) return status;
    status = load_stage(directory, fragment_stage, &fragment_data,
                        &program->fragment, program->fragment_entry,
                        program->fragment_identity, reason, reason_size);
    if (status != EU4_OK) return status;
    status = load_attributes(document[@"attributes"], program, reason,
                             reason_size);
    if (status != EU4_OK) return status;
    status = load_samplers(eu4_io_array(document, @"samplers"), program, reason,
                           reason_size);
    if (status != EU4_OK) return status;
    status = load_uniforms(document[@"uniforms"], uniform_bound, program,
                           &uniform_data, reason, reason_size);
    if (status != EU4_OK) return status;

    id constants = document[@"constants"];
    if (constants != nil && constants != [NSNull null]) {
        /* Translated programs in the supported subset consume no constant
         * block. A non-null value is not a valid derived artifact. */
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a translated program cannot declare a constant block");
    }
    /* Keep every byte buffer and the uniform member array alive for the whole
     * execution; the typed program borrows them. */
    if (vertex_data != nil) [retained addObject:vertex_data];
    if (fragment_data != nil) [retained addObject:fragment_data];
    if (uniform_data != nil) [retained addObject:uniform_data];
    return EU4_OK;}


Eu4Status eu4_metal_load_program_file(const char *root, const char *relative,
                                      const char *document_sha256,
                                      size_t uniform_bound,
                                      Eu4MetalProgram *program,
                                      NSMutableArray *retained, char *reason,
                                      size_t reason_size) {
    if (root == nullptr || relative == nullptr || document_sha256 == nullptr ||
        program == nullptr || retained == nil || document_sha256[0] == '\0') {
        return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                             "the prepared program inputs are incomplete");
    }
    @autoreleasepool {
        NSString *root_string = @(root);
        NSString *relative_string = @(relative);
        NSData *body = nil;
        char detail[256] = "";
        Eu4Status status = eu4_io_read_file(
            root_string, relative_string, NSNotFound,
            @(document_sha256), &body, detail, sizeof detail);
        if (status != EU4_OK) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                                 "a prepared program document is unconfined or "
                                 "differs from its binding: %s", detail);
        }
        id parsed = [NSJSONSerialization JSONObjectWithData:body options:0
                                                      error:NULL];
        if (![parsed isKindOfClass:NSDictionary.class]) {
            return parser_reason(reason, reason_size, EU4_INVALID_INPUT,
                                 "a prepared program document is not a JSON object");
        }
        NSString *document = [root_string stringByAppendingPathComponent:
            relative_string];
        NSString *directory = document.stringByDeletingLastPathComponent;
        return eu4_metal_load_program_document(directory, (NSDictionary *)parsed,
                                               uniform_bound, program, retained,
                                               reason, reason_size);
    }
}

Eu4Status eu4_metal_submit_command(id<MTLCommandBuffer> command, char *reason,
                                   size_t reason_size) {
    if (command == nil) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "no Metal command buffer is available");
        }
        return EU4_EXECUTION_ERROR;
    }
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "Metal command buffer status %ld",
                     (long)command.status);
        }
        return EU4_EXECUTION_ERROR;
    }
    if (command.error != nil) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "Metal command buffer error: %s",
                     command.error.localizedDescription.UTF8String);
        }
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

Eu4Status eu4_metal_encode_readback(
                                    id<MTLCommandBuffer> command,
                                    id<MTLTexture> texture, NSUInteger level,
                                    uint32_t width, uint32_t height, id<MTLBuffer> *buffer_out,
                                    NSString **layout, char *reason, size_t reason_size) {
    const auto format = texture.pixelFormat;
    const bool bgra = format == MTLPixelFormatBGRA8Unorm || format == MTLPixelFormatBGRA8Unorm_sRGB;
    const bool rgba = format == MTLPixelFormatRGBA8Unorm || format == MTLPixelFormatRGBA8Unorm_sRGB;
    if (texture == nil || texture.textureType != MTLTextureType2D || texture.sampleCount != 1 ||
        level >= texture.mipmapLevelCount || (!bgra && !rgba) ||
        std::max(NSUInteger(1), texture.width >> level) != width ||
        std::max(NSUInteger(1), texture.height >> level) != height) {
        snprintf(reason, reason_size, "readback needs an allocated single-sample 8-bit colour level");
        return EU4_UNSUPPORTED;
    }
    NSUInteger row_bytes = (NSUInteger)width * 4u;
    NSUInteger length = row_bytes * height;
    id<MTLBuffer> buffer = [texture.device newBufferWithLength:length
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
               sourceLevel:level
              sourceOrigin:MTLOriginMake(0, 0, 0)
                sourceSize:MTLSizeMake(width, height, 1)
                  toBuffer:buffer
         destinationOffset:0
    destinationBytesPerRow:row_bytes
   destinationBytesPerImage:length];
    [blit endEncoding];
    *buffer_out = buffer;
    if (layout) *layout = bgra ? @"BGRA8" : @"RGBA8";
    return EU4_OK;
}

Eu4Status eu4_metal_readback_target(id<MTLTexture> texture, uint32_t width,
                                    uint32_t height, const char *out_dir,
                                    const char *filename, char *digest,
                                    char *reason, size_t reason_size) {
    return readback_named(
        width, height, out_dir, filename,
        [&](uint8_t *pixels) {
            if (texture == nil || texture.storageMode != MTLStorageModeShared ||
                texture.width != width || texture.height != height) {
                snprintf(reason, reason_size,
                         "the colour target is not directly readable");
                return EU4_UNSUPPORTED;
            }
            [texture getBytes:pixels bytesPerRow:(NSUInteger)width * 4u
                  fromRegion:MTLRegionMake2D(0, 0, width, height)
                 mipmapLevel:0];
            if (digest != NULL &&
                !eu4_sha256_bytes(pixels, (size_t)width * height * 4u, digest)) {
                snprintf(reason, reason_size, "cannot hash the retained image");
                return EU4_EXECUTION_ERROR;
            }
            return EU4_OK;
        },
        reason, reason_size);
}

Eu4Status eu4_metal_submit_and_read_digest(
    Eu4MetalResources *resources, id<MTLCommandBuffer> command, uint32_t target,
    uint32_t width, uint32_t height, const char *out_dir,
    const char *filename, char *digest, uint32_t *submissions, char *reason,
    size_t reason_size) {
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(resources, target, command,
                                              &texture, reason, reason_size);
    if (status == EU4_OK) {
        status = eu4_metal_submit_command(command, reason, reason_size);
    }
    if (status == EU4_OK) {
        if (submissions != NULL) (*submissions)++;
        status = metal_incremental_complete(resources, command, reason,
                                            reason_size);
    }
    if (status == EU4_OK) {
        status = eu4_metal_readback_target(texture, width, height, out_dir,
                                           filename, digest, reason,
                                           reason_size);
    }
    return status;
}
