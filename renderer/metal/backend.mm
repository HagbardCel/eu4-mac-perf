/* Metal execution of one typed draw.
 *
 * The scientific content is reconstructed from the historical qualified Metal
 * implementation: the captured Sprite Shader source pair selects the Sprite
 * program, the typed vertex layout becomes an MTLVertexDescriptor, the
 * captured blend and colour-write state become the colour attachment's
 * pipeline state, and the captured engine constant block is bound as the
 * program's uniform buffer.
 *
 * A workload may instead be executed with a supplied program description (a
 * translated implementation of the same original GLSL program). Both resolve
 * into one program description before pipeline construction, resource
 * preparation and draw encoding, so there is one renderer.
 *
 * What is deliberately not reconstructed: the fake EU4 image, master object,
 * layer and engine registries the historical host needed in order to reach the
 * production encoder. The typed workload already carries that information.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "backend.h"
#include "program.h"
#include "../draw_semantics.h"

#include "shaders.metal"

/* The verified original GLSL identities of the reconstructed Sprite program.
 * Admission is by shader source identity, never by case name, caller address
 * or target extent. */
static const char kSpriteVertexGLSL[] =
    "ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f";
static const char kSpriteFragmentGLSL[] =
    "117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53";

/* The Sprite program consumes the first six of the captured seven vec4 values
 * as its uniform block, and one fragment sampler on unit 0. */
static const char kSpriteVertexEntry[] = "sprite_vs";
static const char kSpriteFragmentEntry[] = "sprite_fs";
static const char kSpriteSamplerName[] = "MapSampler";

typedef struct {
    void *buffer;               /* id<MTLBuffer>, shared by equal views */
    uint32_t index;             /* Metal vertex-buffer binding index */
    uint32_t buffer_index;      /* workload buffer identity for this layout */
    int32_t stride;
} Eu4MetalVertexBuffer;

typedef struct {
    void *buffer;               /* id<MTLBuffer>, uploaded once */
    uint32_t buffer_index;      /* workload buffer identity */
} Eu4MetalOwnedBuffer;

typedef struct {
    void *texture;              /* id<MTLTexture> */
    void *sampler;              /* id<MTLSamplerState> */
    uint32_t index;             /* Metal texture and sampler index */
} Eu4MetalTexture;

struct Eu4MetalResources {
    const Eu4Workload *workload;
    void *target;               /* id<MTLTexture> */
    void *pipeline;             /* id<MTLRenderPipelineState> */
    void *constants;            /* id<MTLBuffer>, when the program consumes one */
    uint32_t constants_binding;
    Eu4MetalVertexBuffer *vertex_buffers;
    size_t vertex_buffer_count;
    Eu4MetalOwnedBuffer *owned_buffers;
    size_t owned_buffer_count;
    Eu4MetalTexture *textures;
    size_t texture_count;
};

static Eu4Status set_reason(char *reason, size_t size, Eu4Status status,
                            const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return status;
}

static inline void *retain_object(id value) {
    return value != nil ? (void *)CFBridgingRetain(value) : NULL;
}

static inline id object(void *value) {
    return value != NULL ? (__bridge id)value : nil;
}

static inline void release_object(void **slot) {
    if (*slot != NULL) {
        CFBridgingRelease(*slot);
        *slot = NULL;
    }
}

/* One canonical GL-to-Metal topology contract, shared with any future
   encoder: GL_LINE_LOOP has no Metal equivalent and is refused. */
static MTLPrimitiveType primitive_type(uint32_t mode) {
    int topology = eu4_gfx_metal_topology(mode);
    return topology < 0 ? (MTLPrimitiveType)-1 : (MTLPrimitiveType)topology;
}

static MTLVertexFormat vertex_format(uint32_t gl_type, uint32_t components) {
    if (gl_type != 0x1406u) return (MTLVertexFormat)-1; /* float components only */
    switch (components) {
        case 1: return MTLVertexFormatFloat;
        case 2: return MTLVertexFormatFloat2;
        case 3: return MTLVertexFormatFloat3;
        case 4: return MTLVertexFormatFloat4;
        default: return (MTLVertexFormat)-1;
    }
}

static bool blend_factor(uint32_t gl_factor, MTLBlendFactor *out) {
    switch (gl_factor) {
        case 0u: *out = MTLBlendFactorZero; return true;
        case 1u: *out = MTLBlendFactorOne; return true;
        case 0x0300u: *out = MTLBlendFactorSourceColor; return true;
        case 0x0301u: *out = MTLBlendFactorOneMinusSourceColor; return true;
        case 0x0302u: *out = MTLBlendFactorSourceAlpha; return true;
        case 0x0303u: *out = MTLBlendFactorOneMinusSourceAlpha; return true;
        case 0x0304u: *out = MTLBlendFactorDestinationAlpha; return true;
        case 0x0305u: *out = MTLBlendFactorOneMinusDestinationAlpha; return true;
        case 0x0306u: *out = MTLBlendFactorDestinationColor; return true;
        case 0x0307u: *out = MTLBlendFactorOneMinusDestinationColor; return true;
        default: return false;
    }
}

static bool blend_operation(uint32_t gl_equation, MTLBlendOperation *out) {
    switch (gl_equation) {
        case 0x8006u: *out = MTLBlendOperationAdd; return true;
        case 0x800Au: *out = MTLBlendOperationSubtract; return true;
        case 0x800Bu: *out = MTLBlendOperationReverseSubtract; return true;
        default: return false;
    }
}

static bool address_mode(uint32_t gl_wrap, MTLSamplerAddressMode *out) {
    switch (gl_wrap) {
        case 0x2901u: *out = MTLSamplerAddressModeRepeat; return true;
        case 0x812Fu: *out = MTLSamplerAddressModeClampToEdge; return true;
        case 0x8370u: *out = MTLSamplerAddressModeMirrorRepeat; return true;
        default: return false;
    }
}

static bool minmag_filter(uint32_t gl_filter, MTLSamplerMinMagFilter *out) {
    switch (gl_filter) {
        case 0x2600u: *out = MTLSamplerMinMagFilterNearest; return true;
        case 0x2601u: *out = MTLSamplerMinMagFilterLinear; return true;
        default: return false;
    }
}

/* GL viewport and scissor rectangles are lower-left; Metal's are top-left. */
static MTLViewport metal_viewport(const int32_t box[4], uint32_t height) {
    MTLViewport viewport = {0.0, 0.0, 0.0, 0.0, 0.0, 1.0};
    viewport.originX = box[0];
    viewport.originY = (double)height - box[1] - box[3];
    viewport.width = box[2];
    viewport.height = box[3];
    return viewport;
}

static MTLScissorRect metal_scissor(const int32_t box[4], uint32_t height) {
    MTLScissorRect rect = {0, 0, 0, 0};
    rect.x = (NSUInteger)box[0];
    rect.y = (NSUInteger)((int64_t)height - box[1] - box[3]);
    rect.width = (NSUInteger)box[2];
    rect.height = (NSUInteger)box[3];
    return rect;
}

/* The captured colour image may be RGBA8 or BGRA8 with either row origin.
 * Metal's render target rows start at the top, so a lower-left image is
 * reversed and an RGBA image has its red and blue channels exchanged. Both
 * conversions happen in one traversal, and alpha is untouched. */
static BOOL upload_target_image(id<MTLTexture> target, const Eu4Target *definition) {
    NSUInteger width = definition->width;
    NSUInteger rows = definition->height;
    NSUInteger row_bytes = width * 4;
    const uint8_t *source = definition->initial_color.data;
    BOOL flip = definition->initial_origin == EU4_ORIGIN_LOWER_LEFT;
    BOOL swap = definition->initial_layout == EU4_LAYOUT_RGBA8;
    if (!flip && !swap) {
        [target replaceRegion:MTLRegionMake2D(0, 0, width, rows) mipmapLevel:0
                  withBytes:source bytesPerRow:row_bytes];
        return YES;
    }
    NSMutableData *staged = [NSMutableData dataWithLength:row_bytes * rows];
    if (staged == nil || staged.length != row_bytes * rows) return NO;
    uint8_t *destination = (uint8_t *)staged.mutableBytes;
    for (NSUInteger row = 0; row < rows; row++) {
        NSUInteger source_row = flip ? rows - 1 - row : row;
        const uint8_t *from = source + source_row * row_bytes;
        uint8_t *to = destination + row * row_bytes;
        memcpy(to, from, row_bytes);
        if (swap) {
            for (NSUInteger pixel = 0; pixel < width * 4; pixel += 4) {
                uint8_t red = to[pixel];
                to[pixel] = to[pixel + 2];
                to[pixel + 2] = red;
            }
        }
    }
    [target replaceRegion:MTLRegionMake2D(0, 0, width, rows) mipmapLevel:0
              withBytes:destination bytesPerRow:row_bytes];
    return YES;
}

static Eu4Status check_supported_state(const Eu4Workload *workload, char *reason,
                                       size_t reason_size) {
    const Eu4State *state = &workload->state;
    if (state->depth_test) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement depth testing");
    }
    if (state->stencil_test) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement stencil testing");
    }
    if (state->alpha_test) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement the alpha test");
    }
    if (state->logic_op) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement colour logic operations");
    }
    if (state->gl_captured && (state->polygon_mode_front != 0x1B02u ||
                               state->polygon_mode_back != 0x1B02u)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline renders filled triangles only");
    }
    if (state->polygon_offset_fill) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement polygon offset");
    }
    if (state->cull && state->cull_effect_unobserved == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement culling");
    }
    if (state->scissor) {
        const int32_t *box = state->scissor_box;
        if (box[0] < 0 || box[1] < 0 || box[2] <= 0 || box[3] <= 0 ||
            (uint64_t)box[0] + (uint64_t)box[2] > workload->target.width ||
            (uint64_t)box[1] + (uint64_t)box[3] > workload->target.height) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured scissor rectangle is outside the target");
        }
    }
    return EU4_OK;
}

static bool valid_name(const char *name) {
    return name[0] != 0 && memchr(name, 0, EU4_NAME_CAP) != NULL;
}

/* Reject a program description that could not be executed, before any GPU
 * resource exists. */
static Eu4Status validate_program(const Eu4MetalProgram *program, char *reason,
                                  size_t reason_size) {
    if (program->vertex.data == NULL || program->vertex.size == 0 ||
        program->fragment.data == NULL || program->fragment.size == 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program has no vertex or fragment source");
    }
    if (!valid_name(program->vertex_entry) ||
        !valid_name(program->fragment_entry)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program has no stage entry point");
    }
    if ((program->attribute_mask & 0x80000000u) != 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a required vertex attribute location is outside the Metal domain");
    }
    if (program->constants_binding != EU4_METAL_NO_BINDING) {
        if (program->constants_binding > EU4_METAL_MAX_LOCATION ||
            program->constants_consumed == 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares an invalid constant binding");
        }
    } else if (program->constants_consumed != 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program consumes no constant block");
    }
    if (program->sampler_count > EU4_METAL_MAX_SAMPLERS) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program declares too many samplers");
    }
    for (size_t i = 0; i < program->sampler_count; i++) {
        const Eu4MetalSamplerBinding *binding = &program->samplers[i];
        if (!valid_name(binding->name) ||
            binding->index > EU4_METAL_MAX_LOCATION) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares an invalid sampler binding");
        }
        for (size_t j = 0; j < i; j++) {
            if (program->samplers[j].index == binding->index) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "two samplers share one Metal index");
            }
        }
    }
    return EU4_OK;
}

/* The reconstructed Sprite shader has one interleaved stride-20 stream with
 * float3 at location 0 and float2 at location 1. Translated programs have no
 * such shape, so this stays specific to the reconstructed implementation. */
static Eu4Status check_sprite_interface(const Eu4Workload *workload, char *reason,
                                        size_t reason_size) {
    uint32_t first_buffer = EU4_NO_BUFFER;
    unsigned interface = 0;
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (item->stride != 20 ||
            (first_buffer != EU4_NO_BUFFER && item->buffer_index != first_buffer)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the reconstructed Sprite interface uses one stride-20 stream");
        }
        first_buffer = item->buffer_index;
        if (item->gl_type == 0x1406u && item->location == 0 &&
            item->components == 3 && item->offset == 0) {
            interface |= 1u;
        } else if (item->gl_type == 0x1406u && item->location == 1 &&
                   item->components == 2 && item->offset == 12) {
            interface |= 2u;
        } else {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the reconstructed Sprite shader expects float3 at "
                              "location 0 and float2 at location 1");
        }
    }
    if (interface != 3u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed Sprite shader inputs are incomplete");
    }
    return EU4_OK;
}

/* The executable program this backend runs, whichever way it was obtained.
 * The Sprite contract and a translated program differ only in this data. */
static Eu4Status resolve_program(const Eu4Workload *workload,
                                 const Eu4MetalProgram *supplied,
                                 Eu4MetalProgram *program, char *reason,
                                 size_t reason_size) {
    if (supplied != NULL) {
        *program = *supplied;
        return validate_program(program, reason, reason_size);
    }
    const Eu4Program *source = &workload->program;
    if (strcmp(source->vertex_identity, kSpriteVertexGLSL) != 0 ||
        strcmp(source->fragment_identity, kSpriteFragmentGLSL) != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "no Metal program matches this shader identity pair");
    }
    Eu4Status status = check_sprite_interface(workload, reason, reason_size);
    if (status != EU4_OK) return status;
    memset(program, 0, sizeof(*program));
    program->vertex.data = (const uint8_t *)kSpriteShaderSource;
    program->vertex.size = strlen(kSpriteShaderSource);
    program->fragment = program->vertex;
    snprintf(program->vertex_entry, sizeof(program->vertex_entry), "%s",
             kSpriteVertexEntry);
    snprintf(program->fragment_entry, sizeof(program->fragment_entry), "%s",
             kSpriteFragmentEntry);
    program->attribute_mask = (1u << 0) | (1u << 1);
    program->constants_binding = 1u;
    program->constants_consumed = 96u;
    program->sampler_count = 1;
    snprintf(program->samplers[0].name, sizeof(program->samplers[0].name), "%s",
             kSpriteSamplerName);
    program->samplers[0].unit = 0;
    program->samplers[0].index = 0;
    return validate_program(program, reason, reason_size);
}

static const Eu4Attribute *enabled_attribute(const Eu4Workload *workload,
                                             uint32_t location) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled && item->location == location) return item;
    }
    return NULL;
}

static const Eu4SamplerBinding *sampler_named(const Eu4Workload *workload,
                                              const char *name) {
    for (size_t i = 0; i < workload->sampler_count; i++) {
        if (strcmp(workload->samplers[i].name, name) == 0) {
            return &workload->samplers[i];
        }
    }
    return NULL;
}

static const Eu4TextureBinding *binding_at_unit(const Eu4Workload *workload,
                                                uint32_t unit) {
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        if (workload->texture_bindings[i].unit == unit) {
            return &workload->texture_bindings[i];
        }
    }
    return NULL;
}

static const Eu4ConstantBinding *constant_at_binding(
    const Eu4Workload *workload, uint32_t binding) {
    for (size_t i = 0; i < workload->program.constant_count; i++) {
        if (workload->program.constants[i].binding == binding) {
            return &workload->program.constants[i];
        }
    }
    return NULL;
}

/* The program and workload must describe the same resources. Anything the
 * program does not consume is refused rather than silently ignored, and every
 * binding it does consume must resolve to captured original state. */
static Eu4Status check_program_workload(const Eu4Workload *workload,
                                        const Eu4MetalProgram *program,
                                        bool reconstructed, char *reason,
                                        size_t reason_size) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (item->integer) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "integer vertex attributes are not reconstructed");
        }
        if (item->divisor != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "instance-rate vertex attributes are not reconstructed");
        }
        if (item->buffer_index == EU4_NO_BUFFER ||
            item->buffer_index >= workload->buffer_count) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "an enabled attribute reads no captured buffer");
        }
    }
    for (uint32_t location = 0; location <= EU4_METAL_MAX_LOCATION; location++) {
        if ((program->attribute_mask & (1u << location)) == 0) continue;
        if (enabled_attribute(workload, location) == NULL) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program requires attribute location %u, which "
                              "the workload does not provide", location);
        }
    }
    if (program->constants_binding != EU4_METAL_NO_BINDING) {
        if (workload->program.constant_count == 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program consumes a constant block, but the "
                              "workload supplies none");
        }
        if (workload->program.constant_count != 1) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program reads exactly one constant binding");
        }
        const Eu4ConstantBinding *constants =
            &workload->program.constants[0];
        if (constants->binding != program->constants_binding) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured constant block is bound at %u, but "
                              "the program reads buffer %u", constants->binding,
                              program->constants_binding);
        }
        if (constants->stages != 0 &&
            constants->stages != (EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the reconstructed program binds its constants to both stages");
        }
        if (constants->consumed_bytes < program->constants_consumed) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured constant block is shorter than the "
                              "program consumes");
        }
    } else if (workload->program.constant_count != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the program consumes no constant block, but the "
                          "workload supplies one");
    }
    if (workload->uniform_count != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the program consumes no individual uniform bindings");
    }
    if (workload->sampler_count != program->sampler_count) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          reconstructed
                              ? "the reconstructed program consumes exactly "
                                "one sampler binding"
                              : "the captured sampler bindings do not match "
                                "the program's requirements");
    }
    if (workload->texture_binding_count != program->sampler_count) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          reconstructed
                              ? "the reconstructed program requires exactly "
                                "one sampled texture"
                              : "the captured texture bindings do not match "
                                "the program's requirements");
    }
    for (size_t i = 0; i < program->sampler_count; i++) {
        const Eu4MetalSamplerBinding *binding = &program->samplers[i];
        const Eu4SamplerBinding *sampler = sampler_named(workload, binding->name);
        if (sampler == NULL || sampler->unit != binding->unit) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program samples %s on unit %u, which the "
                              "workload does not provide", binding->name,
                              binding->unit);
        }
        const Eu4TextureBinding *texture = binding_at_unit(workload, binding->unit);
        if (texture == NULL || texture->texture_index >= workload->texture_count) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program samples unit %u, which has no "
                              "captured texture", binding->unit);
        }
    }
    return EU4_OK;
}

static Eu4Status compile_source(id<MTLDevice> device, Eu4Bytes source,
                                NSString *kind, id<MTLLibrary> *out,
                                char *reason, size_t reason_size) {
    NSString *text = [[NSString alloc] initWithBytes:source.data
                                              length:source.size
                                            encoding:NSUTF8StringEncoding];
    if (text == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %@ Metal source is not valid UTF-8", kind);
    }
    NSError *error = nil;
    id<MTLLibrary> library =
        [device newLibraryWithSource:text options:nil error:&error];
    if (library == nil) {
        const char *diagnostic = error != nil
                                     ? error.localizedDescription.UTF8String
                                     : "unknown compiler error";
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %@ Metal program did not compile: %s", kind,
                          diagnostic);
    }
    *out = library;
    return EU4_OK;
}

static Eu4Status library_function(id<MTLLibrary> library, const char *entry,
                                  NSString *kind, id<MTLFunction> *out,
                                  char *reason, size_t reason_size) {
    id<MTLFunction> function =
        [library newFunctionWithName:[NSString stringWithUTF8String:entry]];
    if (function == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %@ Metal program has no entry point %s", kind,
                          entry);
    }
    *out = function;
    return EU4_OK;
}

/* Compile the program's Metal functions through one path. When both stages
 * live in the same source, that source is compiled once. */
static Eu4Status compile_functions(id<MTLDevice> device,
                                   const Eu4MetalProgram *program,
                                   id<MTLFunction> *vertex,
                                   id<MTLFunction> *fragment, char *reason,
                                   size_t reason_size) {
    if (program->vertex.data == program->fragment.data &&
        program->vertex.size == program->fragment.size) {
        id<MTLLibrary> library = nil;
        Eu4Status status = compile_source(device, program->vertex, @"shared",
                                          &library, reason, reason_size);
        if (status != EU4_OK) return status;
        status = library_function(library, program->vertex_entry, @"vertex",
                                  vertex, reason, reason_size);
        if (status != EU4_OK) return status;
        return library_function(library, program->fragment_entry, @"fragment",
                                fragment, reason, reason_size);
    }
    id<MTLLibrary> vertex_library = nil;
    id<MTLLibrary> fragment_library = nil;
    Eu4Status status = compile_source(device, program->vertex, @"vertex",
                                      &vertex_library, reason, reason_size);
    if (status != EU4_OK) return status;
    status = compile_source(device, program->fragment, @"fragment",
                            &fragment_library, reason, reason_size);
    if (status != EU4_OK) return status;
    status = library_function(vertex_library, program->vertex_entry, @"vertex",
                              vertex, reason, reason_size);
    if (status != EU4_OK) return status;
    return library_function(fragment_library, program->fragment_entry,
                            @"fragment", fragment, reason, reason_size);
}

static const Eu4MetalVertexBuffer *vertex_binding_for(
    const Eu4MetalResources *resources, const Eu4Attribute *attribute) {
    for (size_t i = 0; i < resources->vertex_buffer_count; i++) {
        const Eu4MetalVertexBuffer *binding = &resources->vertex_buffers[i];
        if (binding->buffer_index == attribute->buffer_index &&
            binding->stride == attribute->stride) {
            return binding;
        }
    }
    return NULL;
}

static Eu4Status prepare_pipeline(const Eu4Workload *workload,
                                  const Eu4MetalProgram *program,
                                  id<MTLDevice> device,
                                  Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4State *state = &workload->state;
    id<MTLFunction> vertex = nil;
    id<MTLFunction> fragment = nil;
    Eu4Status status = compile_functions(device, program, &vertex, &fragment,
                                         reason, reason_size);
    if (status != EU4_OK) return status;

    MTLVertexDescriptor *descriptor = [[MTLVertexDescriptor alloc] init];
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        MTLVertexFormat format = vertex_format(item->gl_type, item->components);
        if ((int)format < 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute %zu has no Metal vertex format", i);
        }
        const Eu4MetalVertexBuffer *binding = vertex_binding_for(resources, item);
        if (binding == NULL) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "attribute %zu has no prepared vertex buffer", i);
        }
        descriptor.attributes[item->location].format = format;
        descriptor.attributes[item->location].offset = (NSUInteger)item->offset;
        descriptor.attributes[item->location].bufferIndex = binding->index;
    }
    for (size_t i = 0; i < resources->vertex_buffer_count; i++) {
        const Eu4MetalVertexBuffer *binding = &resources->vertex_buffers[i];
        descriptor.layouts[binding->index].stride = (NSUInteger)binding->stride;
        descriptor.layouts[binding->index].stepFunction =
            MTLVertexStepFunctionPerVertex;
    }

    MTLRenderPipelineDescriptor *pipeline =
        [[MTLRenderPipelineDescriptor alloc] init];
    pipeline.vertexFunction = vertex;
    pipeline.fragmentFunction = fragment;
    pipeline.vertexDescriptor = descriptor;
    pipeline.rasterSampleCount = 1;
    MTLRenderPipelineColorAttachmentDescriptor *attachment =
        pipeline.colorAttachments[0];
    attachment.pixelFormat = MTLPixelFormatBGRA8Unorm;
    attachment.blendingEnabled = state->blend ? YES : NO;
    MTLBlendFactor source_rgb = MTLBlendFactorOne;
    MTLBlendFactor destination_rgb = MTLBlendFactorZero;
    MTLBlendFactor source_alpha = MTLBlendFactorOne;
    MTLBlendFactor destination_alpha = MTLBlendFactorZero;
    MTLBlendOperation operation_rgb = MTLBlendOperationAdd;
    MTLBlendOperation operation_alpha = MTLBlendOperationAdd;
    if ((blend_factor(state->blend_src_rgb, &source_rgb) &&
         blend_factor(state->blend_dst_rgb, &destination_rgb) &&
         blend_factor(state->blend_src_alpha, &source_alpha) &&
         blend_factor(state->blend_dst_alpha, &destination_alpha) &&
         blend_operation(state->blend_eq_rgb, &operation_rgb) &&
         blend_operation(state->blend_eq_alpha, &operation_alpha)) == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured blend state has no Metal equivalent");
    }
    attachment.sourceRGBBlendFactor = source_rgb;
    attachment.destinationRGBBlendFactor = destination_rgb;
    attachment.sourceAlphaBlendFactor = source_alpha;
    attachment.destinationAlphaBlendFactor = destination_alpha;
    attachment.rgbBlendOperation = operation_rgb;
    attachment.alphaBlendOperation = operation_alpha;
    attachment.writeMask =
        (MTLColorWriteMask)eu4_gfx_color_write_mask(state->color_mask);

    NSError *error = nil;
    id<MTLRenderPipelineState> prepared =
        [device newRenderPipelineStateWithDescriptor:pipeline error:&error];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal pipeline could not be created: %s",
                          error.localizedDescription.UTF8String);
    }
    resources->pipeline = retain_object(prepared);
    return EU4_OK;
}

static Eu4Status prepare_target(const Eu4Workload *workload, id<MTLDevice> device,
                                Eu4MetalResources *resources, char *reason,
                                size_t reason_size) {
    const Eu4Target *definition = &workload->target;
    MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
        texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                     width:definition->width
                                    height:definition->height
                                 mipmapped:NO];
    descriptor.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
    descriptor.storageMode = MTLStorageModeShared;
    id<MTLTexture> target = [device newTextureWithDescriptor:descriptor];
    if (target == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "no shared-storage colour target is available");
    }
    if (upload_target_image(target, definition) == NO) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the seed image could not be uploaded");
    }
    resources->target = retain_object(target);
    return EU4_OK;
}

/* Create one sampled texture and its sampler from captured state, and record
 * the Metal index the resolved program expects. The subset is single-level,
 * uncompressed RGBA8/BGRA8 2D textures with representable sampling state. */
static Eu4Status prepare_textures(const Eu4Workload *workload,
                                  const Eu4MetalProgram *program,
                                  id<MTLDevice> device,
                                  Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    if (program->sampler_count == 0) return EU4_OK;
    resources->textures = (Eu4MetalTexture *)calloc(program->sampler_count,
                                                    sizeof(Eu4MetalTexture));
    if (resources->textures == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    resources->texture_count = program->sampler_count;
    for (size_t i = 0; i < program->sampler_count; i++) {
        const Eu4MetalSamplerBinding *binding = &program->samplers[i];
        const Eu4TextureBinding *texture_binding =
            binding_at_unit(workload, binding->unit);
        if (texture_binding == NULL ||
            texture_binding->texture_index >= workload->texture_count) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the program samples unit %u, which has no captured texture",
                              binding->unit);
        }
        const Eu4Texture *texture =
            &workload->textures[texture_binding->texture_index];
        if (texture->level_count != 1 || texture->levels[0].level != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend samples one level of a texture");
        }
        const Eu4TextureLevel *level = &texture->levels[0];
        if (level->compressed) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend does not sample compressed textures");
        }
        if (level->internal_format != 0x8058u) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "sampled texture internal format 0x%x is not reconstructed",
                              level->internal_format);
        }
        MTLPixelFormat format = level->layout == EU4_LAYOUT_BGRA8
                                    ? MTLPixelFormatBGRA8Unorm
                                    : MTLPixelFormatRGBA8Unorm;
        MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
            texture2DDescriptorWithPixelFormat:format
                                         width:level->width
                                        height:level->height
                                     mipmapped:NO];
        descriptor.usage = MTLTextureUsageShaderRead;
        descriptor.storageMode = MTLStorageModeShared;
        id<MTLTexture> prepared_texture =
            [device newTextureWithDescriptor:descriptor];
        if (prepared_texture == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the sampled texture could not be created");
        }
        [prepared_texture
            replaceRegion:MTLRegionMake2D(0, 0, level->width, level->height)
              mipmapLevel:0
                withBytes:level->data.data
              bytesPerRow:level->row_stride];
        resources->textures[i].texture = retain_object(prepared_texture);

        const Eu4SamplerState *state = &texture_binding->sampler;
        if (state->gl_sampler_captured &&
            (state->compare_mode != 0 || state->min_lod != -1000.0f ||
             state->max_lod != 1000.0f || state->lod_bias != 0.0f ||
             state->anisotropy > 1.0f || texture->base_level != 0 ||
             texture->max_level < 0)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured sampler state has no Metal equivalent");
        }
        MTLSamplerMinMagFilter min_filter = MTLSamplerMinMagFilterNearest;
        MTLSamplerMinMagFilter mag_filter = MTLSamplerMinMagFilterNearest;
        MTLSamplerAddressMode wrap_s = MTLSamplerAddressModeClampToEdge;
        MTLSamplerAddressMode wrap_t = MTLSamplerAddressModeClampToEdge;
        if ((minmag_filter(state->min_filter, &min_filter) &&
             minmag_filter(state->mag_filter, &mag_filter) &&
             address_mode(state->wrap_s, &wrap_s) &&
             address_mode(state->wrap_t, &wrap_t)) == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured sampler state has no Metal equivalent");
        }
        MTLSamplerDescriptor *sampler = [[MTLSamplerDescriptor alloc] init];
        sampler.minFilter = min_filter;
        sampler.magFilter = mag_filter;
        sampler.sAddressMode = wrap_s;
        sampler.tAddressMode = wrap_t;
        id<MTLSamplerState> prepared_sampler =
            [device newSamplerStateWithDescriptor:sampler];
        if (prepared_sampler == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the sampler state could not be created");
        }
        resources->textures[i].sampler = retain_object(prepared_sampler);
        resources->textures[i].index = binding->index;
    }
    return EU4_OK;
}

/* One Metal buffer per distinct captured buffer resource. Vertex layouts over
 * the same resource share that upload; the vertex-buffer index domain excludes
 * the program's constant binding. */
static Eu4Status prepare_buffers(const Eu4Workload *workload,
                                 const Eu4MetalProgram *program,
                                 id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    if (workload->attribute_count == 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the draw declares no enabled vertex data");
    }
    resources->vertex_buffers = (Eu4MetalVertexBuffer *)calloc(
        workload->attribute_count, sizeof(Eu4MetalVertexBuffer));
    resources->owned_buffers = (Eu4MetalOwnedBuffer *)calloc(
        workload->attribute_count, sizeof(Eu4MetalOwnedBuffer));
    if (resources->vertex_buffers == NULL || resources->owned_buffers == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    uint32_t next_index = 0;
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (item->location > EU4_METAL_MAX_LOCATION) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute location %u is outside the Metal attribute domain",
                              item->location);
        }
        if (item->stride <= 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute %zu has no positive vertex stride", i);
        }
        bool seen = false;
        for (size_t j = 0; j < resources->vertex_buffer_count; j++) {
            const Eu4MetalVertexBuffer *binding = &resources->vertex_buffers[j];
            if (binding->buffer_index == item->buffer_index &&
                binding->stride == item->stride) {
                seen = true;
                break;
            }
        }
        if (seen) continue;
        const Eu4Buffer *buffer = &workload->buffers[item->buffer_index];
        if (buffer->bytes.data == NULL || buffer->bytes.size == 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "an enabled attribute has no vertex data");
        }
        if (buffer->bytes.size > device.maxBufferLength) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the required vertex buffer exceeds the device limit");
        }
        Eu4MetalOwnedBuffer *owned = NULL;
        for (size_t j = 0; j < resources->owned_buffer_count; j++) {
            if (resources->owned_buffers[j].buffer_index == item->buffer_index) {
                owned = &resources->owned_buffers[j];
                break;
            }
        }
        if (owned == NULL) {
            id<MTLBuffer> vertices =
                [device newBufferWithBytes:buffer->bytes.data
                                    length:buffer->bytes.size
                                   options:MTLResourceStorageModeShared];
            if (vertices == nil) {
                return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                  "the vertex buffer could not be created");
            }
            owned = &resources->owned_buffers[resources->owned_buffer_count++];
            owned->buffer = retain_object(vertices);
            owned->buffer_index = item->buffer_index;
        }
        while (program->constants_binding != EU4_METAL_NO_BINDING &&
               next_index == program->constants_binding) {
            next_index++;
        }
        if (next_index > EU4_METAL_MAX_LOCATION) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "no Metal vertex-buffer index remains");
        }
        Eu4MetalVertexBuffer *binding =
            &resources->vertex_buffers[resources->vertex_buffer_count++];
        binding->buffer = owned->buffer;
        binding->index = next_index++;
        binding->buffer_index = item->buffer_index;
        binding->stride = item->stride;
    }
    if (resources->vertex_buffer_count == 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the draw declares no enabled vertex data");
    }
    if (program->constants_binding == EU4_METAL_NO_BINDING) return EU4_OK;
    const Eu4ConstantBinding *constants =
        constant_at_binding(workload, program->constants_binding);
    if (constants == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the admitted constant binding is unavailable");
    }
    /* Bind exactly the prefix the program reads; the captured block is
       typically larger than the consumed prefix. */
    id<MTLBuffer> prepared =
        [device newBufferWithBytes:constants->data.data
                            length:program->constants_consumed
                           options:MTLResourceStorageModeShared];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the constant buffer could not be created");
    }
    resources->constants = retain_object(prepared);
    resources->constants_binding = program->constants_binding;
    return EU4_OK;
}

static Eu4Status prepare(id<MTLDevice> device, const Eu4Workload *workload,
                         const Eu4MetalProgram *supplied,
                         Eu4MetalResources **out, char *reason,
                         size_t reason_size) {
    if (device == nil || workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload or Metal device was supplied");
    }
    *out = NULL;
    Eu4MetalProgram program;
    Eu4Status status = resolve_program(workload, supplied, &program, reason,
                                       reason_size);
    if (status == EU4_OK) {
        status = check_supported_state(workload, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = check_program_workload(workload, &program, supplied == NULL,
                                        reason, reason_size);
    }
    if (status != EU4_OK) return status;
    const Eu4Target *target = &workload->target;
    if (target->initialization != EU4_ATTACHMENT_SEED) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend reconstructs seeded attachments only");
    }
    if (target->samples != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "only single-sample Metal targets are reconstructed");
    }
    if (target->srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement sRGB targets");
    }
    if (target->internal_format != 0x8058u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target internal format 0x%x is not reconstructed",
                          target->internal_format);
    }
    for (int i = 0; i < 4; i++) {
        if (target->color_bits[i] != 8) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend reconstructs 8-bit colour targets only");
        }
    }
    if (target->initial_layout != EU4_LAYOUT_BGRA8 &&
        target->initial_layout != EU4_LAYOUT_RGBA8) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend uploads RGBA8 and BGRA8 seed images only");
    }
    if (target->depth_bits != 0 || target->stencil_bits != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend reconstructs colour-only targets only");
    }
    if (workload->draw.indexed) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "indexed draws are not reconstructed");
    }
    if (workload->draw.instance_count != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "instanced draws are not reconstructed");
    }
    if ((int)primitive_type(workload->draw.mode) < 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "draw mode %u has no Metal primitive", workload->draw.mode);
    }
    Eu4MetalResources *resources = (Eu4MetalResources *)calloc(
        1, sizeof(Eu4MetalResources));
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    resources->workload = workload;
    resources->constants_binding = EU4_METAL_NO_BINDING;
    status = prepare_target(workload, device, resources, reason, reason_size);
    if (status == EU4_OK) {
        status = prepare_textures(workload, &program, device, resources,
                                  reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_buffers(workload, &program, device, resources, reason,
                                 reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_pipeline(workload, &program, device, resources,
                                  reason, reason_size);
    }
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

Eu4Status metal_prepare_program(id<MTLDevice> device, const Eu4Workload *workload,
                                const Eu4MetalProgram *program,
                                Eu4MetalResources **out, char *reason,
                                size_t reason_size) {
    return prepare(device, workload, program, out, reason, reason_size);
}

Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        Eu4MetalResources **out, char *reason,
                        size_t reason_size) {
    return prepare(device, workload, NULL, out, reason, reason_size);
}

Eu4Status metal_draw(Eu4MetalResources *resources, id<MTLCommandBuffer> command,
                     char *reason, size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload or command buffer was supplied");
    }
    const Eu4Workload *workload = resources->workload;
    MTLPrimitiveType primitive = primitive_type(workload->draw.mode);
    if ((int)primitive < 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "draw mode %u has no Metal primitive", workload->draw.mode);
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    /* The target already holds the authenticated pre-draw image. */
    pass.colorAttachments[0].texture = object(resources->target);
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal render encoder could not be created");
    }
    [encoder setRenderPipelineState:object(resources->pipeline)];
    [encoder setViewport:metal_viewport(workload->state.viewport,
                                        workload->target.height)];
    MTLScissorRect scissor = {0, 0, workload->target.width, workload->target.height};
    if (workload->state.scissor) {
        scissor = metal_scissor(workload->state.scissor_box, workload->target.height);
    }
    [encoder setScissorRect:scissor];
    [encoder setCullMode:MTLCullModeNone];
    for (size_t i = 0; i < resources->vertex_buffer_count; i++) {
        const Eu4MetalVertexBuffer *binding = &resources->vertex_buffers[i];
        [encoder setVertexBuffer:object(binding->buffer) offset:0
                         atIndex:binding->index];
    }
    if (resources->constants_binding != EU4_METAL_NO_BINDING) {
        [encoder setVertexBuffer:object(resources->constants) offset:0
                         atIndex:resources->constants_binding];
        [encoder setFragmentBuffer:object(resources->constants) offset:0
                           atIndex:resources->constants_binding];
    }
    for (size_t i = 0; i < resources->texture_count; i++) {
        const Eu4MetalTexture *binding = &resources->textures[i];
        [encoder setFragmentTexture:object(binding->texture) atIndex:binding->index];
        [encoder setFragmentSamplerState:object(binding->sampler) atIndex:binding->index];
    }
    [encoder drawPrimitives:primitive
                vertexStart:(NSUInteger)workload->draw.first
                vertexCount:(NSUInteger)workload->draw.count];
    [encoder endEncoding];
    return EU4_OK;
}

id<MTLTexture> metal_target_texture(Eu4MetalResources *resources) {
    return resources != NULL ? object(resources->target) : nil;
}

void metal_release(Eu4MetalResources *resources) {
    if (resources == NULL) return;
    if (resources->textures != NULL) {
        for (size_t i = 0; i < resources->texture_count; i++) {
            release_object(&resources->textures[i].sampler);
            release_object(&resources->textures[i].texture);
        }
        free(resources->textures);
    }
    if (resources->owned_buffers != NULL) {
        for (size_t i = 0; i < resources->owned_buffer_count; i++) {
            release_object(&resources->owned_buffers[i].buffer);
        }
        free(resources->owned_buffers);
    }
    free(resources->vertex_buffers);
    release_object(&resources->pipeline);
    release_object(&resources->constants);
    release_object(&resources->target);
    free(resources);
}
