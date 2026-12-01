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

#include <array>
#include <new>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "backend.h"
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

struct Eu4MetalLayout {
    __strong id<MTLBuffer> buffer = nil;
    uint32_t resource_index = 0;    /* workload buffer identity */
    int32_t stride = 0;
    uint32_t binding = 0;           /* Metal vertex-buffer binding index */
};

struct Eu4MetalResources {
    const Eu4Workload *workload = nullptr;

    __strong id<MTLTexture> target = nil;
    __strong id<MTLRenderPipelineState> pipeline = nil;
    __strong id<MTLBuffer> constants = nil;
    uint32_t constants_binding = EU4_METAL_NO_BINDING;
    MTLPrimitiveType primitive = MTLPrimitiveTypeTriangle;

    std::array<Eu4MetalLayout, EU4_METAL_MAX_BUFFER_INDEX + 1> layouts;
    size_t layout_count = 0;

    __strong id<MTLTexture> sampled_texture = nil;
    __strong id<MTLSamplerState> sampled_sampler = nil;
    uint32_t sampled_binding = 0;
    bool has_sampled_texture = false;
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

/* Ordinary backend admission: the valid operations this Metal implementation
 * can execute faithfully. Common structural validation already ran; these are
 * capability limits only. */
static Eu4Status check_supported_state(const Eu4Workload *workload,
                                       bool reconstructed, char *reason,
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
    if (state->polygon_offset_fill) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement polygon offset");
    }
    if (state->gl_captured && (state->polygon_mode_front != 0x1B02u ||
                               state->polygon_mode_back != 0x1B02u)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline renders filled triangles only");
    }
    if (state->gl_captured &&
        (state->depth_range[0] != 0.0f || state->depth_range[1] != 1.0f)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not represent a non-default depth range");
    }
    if (state->framebuffer_srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement framebuffer sRGB conversion");
    }
    if (state->dither) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement dithering");
    }
    /* The recorded cull assumption is scoped to the manually reconstructed
       program that was independently qualified. A translated program inherits
       nothing from it. */
    if (state->cull && (!reconstructed || state->cull_effect_unobserved == false)) {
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

static bool valid_identity(const char *identity) {
    for (size_t i = 0; i < EU4_HASH_CAP - 1; i++) {
        char digit = identity[i];
        if (!((digit >= '0' && digit <= '9') ||
              (digit >= 'a' && digit <= 'f'))) {
            return false;
        }
    }
    return identity[EU4_HASH_CAP - 1] == 0;
}

/* Reject a program description that could not be executed, before any GPU
 * resource exists. */
static Eu4Status validate_program(const Eu4MetalProgram *program,
                                  bool reconstructed, char *reason,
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
    if (!valid_identity(program->vertex_identity) ||
        !valid_identity(program->fragment_identity)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program has no original source identity");
    }
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
         location++) {
        const Eu4MetalAttribute *attribute = &program->attributes[location];
        if (attribute->components == 0) continue;
        if (attribute->components > 4) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a required vertex attribute has no component count");
        }
        if (attribute->name[0] != 0) {
            if (!valid_name(attribute->name)) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "a required vertex attribute name is invalid");
            }
        } else if (reconstructed == false) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a supplied program requires named attribute linkage");
        }
    }
    if (program->constants_binding != EU4_METAL_NO_BINDING) {
        if (program->constants_binding > EU4_METAL_MAX_BUFFER_INDEX ||
            program->constants_consumed == 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares an invalid constant binding");
        }
    } else if (program->constants_consumed != 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program consumes no constant block");
    }
    if (program->has_sampler) {
        if (!valid_name(program->sampler_name) ||
            program->sampler_unit > EU4_METAL_MAX_SAMPLER_INDEX ||
            program->sampler_index > EU4_METAL_MAX_SAMPLER_INDEX) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares an invalid sampler binding");
        }
    }
    return EU4_OK;
}

/* The executable program this backend runs, whichever way it was obtained.
 * The Sprite contract and a translated program differ only in this data. */
static Eu4Status resolve_program(const Eu4Workload *workload,
                                 const Eu4MetalProgram *supplied,
                                 Eu4MetalProgram *program, bool *reconstructed,
                                 char *reason, size_t reason_size) {
    *reconstructed = supplied == NULL;
    if (supplied != NULL) {
        *program = *supplied;
        return validate_program(program, false, reason, reason_size);
    }
    const Eu4Program *source = &workload->program;
    if (strcmp(source->vertex_identity, kSpriteVertexGLSL) != 0 ||
        strcmp(source->fragment_identity, kSpriteFragmentGLSL) != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "no Metal program matches this shader identity pair");
    }
    memset(program, 0, sizeof(*program));
    program->vertex.data = (const uint8_t *)kSpriteShaderSource;
    program->vertex.size = strlen(kSpriteShaderSource);
    program->fragment = program->vertex;
    snprintf(program->vertex_entry, sizeof(program->vertex_entry), "%s",
             kSpriteVertexEntry);
    snprintf(program->fragment_entry, sizeof(program->fragment_entry), "%s",
             kSpriteFragmentEntry);
    snprintf(program->vertex_identity, sizeof(program->vertex_identity), "%s",
             source->vertex_identity);
    snprintf(program->fragment_identity, sizeof(program->fragment_identity), "%s",
             source->fragment_identity);
    program->attributes[0].components = 3;
    program->attributes[1].components = 2;
    program->constants_binding = 1u;
    program->constants_consumed = 96u;
    program->has_sampler = true;
    snprintf(program->sampler_name, sizeof(program->sampler_name), "%s",
             kSpriteSamplerName);
    program->sampler_unit = 0;
    program->sampler_index = 0;
    return validate_program(program, true, reason, reason_size);
}

static const Eu4Attribute *enabled_attribute(const Eu4Workload *workload,
                                             uint32_t location) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled && item->location == location) return item;
    }
    return NULL;
}

/* The program and workload must describe the same executable interface. The
 * typed description carries the original source identities and the named
 * attribute linkage, so a description built directly by a future producer is
 * admitted through the same path as a derived artifact. */
static Eu4Status check_program_workload(const Eu4Workload *workload,
                                        const Eu4MetalProgram *program,
                                        bool reconstructed,
                                        const Eu4TextureBinding **texture_binding,
                                        char *reason, size_t reason_size) {
    *texture_binding = NULL;
    const Eu4Status mismatch =
        reconstructed ? EU4_UNSUPPORTED : EU4_INVALID_INPUT;
    if (reconstructed == false &&
        (strcmp(program->vertex_identity, workload->program.vertex_identity) != 0 ||
         strcmp(program->fragment_identity, workload->program.fragment_identity) != 0)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program belongs to different original shader sources");
    }
    if (reconstructed == false &&
        program->constants_binding != EU4_METAL_NO_BINDING) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "translated programs consume no constant block");
    }
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (item->integer) {
            return set_reason(reason, reason_size, mismatch,
                              "integer vertex attributes are not reconstructed");
        }
        if (item->divisor != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "instance-rate vertex attributes are not reconstructed");
        }
        if (item->location > EU4_METAL_MAX_BUFFER_INDEX) {
            return set_reason(reason, reason_size, mismatch,
                              "attribute location %u is outside the Metal "
                              "attribute domain", item->location);
        }
    }
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
         location++) {
        const Eu4MetalAttribute *required = &program->attributes[location];
        if (required->components == 0) continue;
        const Eu4Attribute *attribute = enabled_attribute(workload, location);
        if (attribute == NULL) {
            return set_reason(reason, reason_size, mismatch,
                              "the program requires attribute location %u, which "
                              "the workload does not provide", location);
        }
        if (required->name[0] != 0 &&
            strcmp(required->name, attribute->name) != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the program's attribute name at location %u does "
                              "not match the captured linkage", location);
        }
        if (required->components != attribute->components) {
            return set_reason(reason, reason_size, mismatch,
                              "the program's attribute width at location %u does "
                              "not match the captured linkage", location);
        }
    }
    if (program->constants_binding != EU4_METAL_NO_BINDING) {
        if (workload->program.constant_count == 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the program consumes a constant block, but the "
                              "workload supplies none");
        }
        if (workload->program.constant_count != 1) {
            return set_reason(reason, reason_size, mismatch,
                              "the program reads exactly one constant binding");
        }
        const Eu4ConstantBinding *constants = &workload->program.constants[0];
        if (constants->binding != program->constants_binding) {
            return set_reason(reason, reason_size, mismatch,
                              "the captured constant block is bound at %u, but "
                              "the program reads buffer %u", constants->binding,
                              program->constants_binding);
        }
        if (constants->stages != 0 &&
            constants->stages != (EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) {
            return set_reason(reason, reason_size, mismatch,
                              "the program binds its constants to both stages");
        }
        if (constants->consumed_bytes < program->constants_consumed) {
            return set_reason(reason, reason_size, mismatch,
                              "the captured constant block is shorter than the "
                              "program consumes");
        }
    } else if (workload->program.constant_count != 0) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes no constant block, but the "
                          "workload supplies one");
    }
    if (workload->uniform_count != 0) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes no individual uniform bindings");
    }
    if (program->has_sampler) {
        if (workload->sampler_count != 1) {
            return set_reason(reason, reason_size, mismatch,
                              "the program consumes exactly one sampler binding");
        }
        const Eu4SamplerBinding *sampler = &workload->samplers[0];
        if (strcmp(sampler->name, program->sampler_name) != 0 ||
            sampler->unit != program->sampler_unit) {
            return set_reason(reason, reason_size, mismatch,
                              "the program samples %s on unit %u, which the "
                              "workload does not provide", program->sampler_name,
                              program->sampler_unit);
        }
        if (workload->texture_binding_count != 1 ||
            workload->texture_bindings[0].unit != program->sampler_unit) {
            return set_reason(reason, reason_size, mismatch,
                              "the program samples unit %u, which has no "
                              "captured texture", program->sampler_unit);
        }
        *texture_binding = &workload->texture_bindings[0];
    } else if (workload->sampler_count != 0 ||
               workload->texture_binding_count != 0) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes no sampled texture, but the "
                          "workload supplies one");
    }
    return EU4_OK;
}

static Eu4Status compile_source(id<MTLDevice> device, Eu4Bytes source,
                                const char *stage, id<MTLLibrary> *out,
                                char *reason, size_t reason_size) {
    NSString *text = [[NSString alloc] initWithBytes:source.data
                                              length:source.size
                                            encoding:NSUTF8StringEncoding];
    if (text == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %s Metal source is not valid UTF-8", stage);
    }
    NSError *error = nil;
    id<MTLLibrary> library =
        [device newLibraryWithSource:text options:nil error:&error];
    if (library == nil) {
        const char *diagnostic = error != nil
                                     ? error.localizedDescription.UTF8String
                                     : "unknown compiler error";
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %s Metal program did not compile: %s", stage,
                          diagnostic);
    }
    *out = library;
    return EU4_OK;
}

static Eu4Status library_function(id<MTLLibrary> library, const char *entry,
                                  const char *stage, id<MTLFunction> *out,
                                  char *reason, size_t reason_size) {
    id<MTLFunction> function =
        [library newFunctionWithName:[NSString stringWithUTF8String:entry]];
    if (function == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the %s Metal program has no entry point %s", stage,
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
    id<MTLLibrary> vertex_library = nil;
    Eu4Status status = compile_source(device, program->vertex, "vertex",
                                      &vertex_library, reason, reason_size);
    if (status != EU4_OK) return status;
    id<MTLLibrary> fragment_library = vertex_library;
    if (program->vertex.data != program->fragment.data ||
        program->vertex.size != program->fragment.size) {
        status = compile_source(device, program->fragment, "fragment",
                                &fragment_library, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    status = library_function(vertex_library, program->vertex_entry, "vertex",
                              vertex, reason, reason_size);
    if (status != EU4_OK) return status;
    return library_function(fragment_library, program->fragment_entry,
                            "fragment", fragment, reason, reason_size);
}

static const Eu4MetalLayout *layout_for(const Eu4MetalResources *resources,
                                        const Eu4Attribute *attribute) {
    for (size_t i = 0; i < resources->layout_count; i++) {
        const Eu4MetalLayout *layout = &resources->layouts[i];
        if (layout->resource_index == attribute->buffer_index &&
            layout->stride == attribute->stride) {
            return layout;
        }
    }
    return NULL;
}

static bool layout_prepared(const Eu4MetalResources *resources,
                            NSUInteger binding) {
    for (size_t i = 0; i < resources->layout_count; i++) {
        if (resources->layouts[i].binding == binding) return true;
    }
    return false;
}

static MTLDataType float_attribute_type(uint8_t components) {
    switch (components) {
        case 1: return MTLDataTypeFloat;
        case 2: return MTLDataTypeFloat2;
        case 3: return MTLDataTypeFloat3;
        default: return MTLDataTypeFloat4;
    }
}

/* The compiled vertex function's active inputs are part of the executable
 * interface: every active input must be a declared float attribute of the
 * admitted width at its captured location. */
static Eu4Status check_vertex_attributes(id<MTLFunction> function,
                                         const Eu4MetalProgram *program,
                                         char *reason, size_t reason_size) {
    for (MTLVertexAttribute *attribute in function.vertexAttributes) {
        if (attribute.isActive == NO) continue;
        NSUInteger index = attribute.attributeIndex;
        if (index > EU4_METAL_MAX_BUFFER_INDEX ||
            program->attributes[index].components == 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex function reads an undeclared "
                              "attribute location");
        }
        if (attribute.attributeType !=
            float_attribute_type(program->attributes[index].components)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex attribute type does not match "
                              "the admitted interface");
        }
    }
    return EU4_OK;
}

/* Verify the compiled program's active resource interface against what was
 * prepared, distinguishing explicit shader arguments from implicit vertex
 * fetches. A successful library compile or pipeline creation does not by
 * itself establish that every runtime resource the executable reads was
 * supplied by the typed description. */
static bool constant_extent_fits(id<MTLBinding> binding,
                                 const Eu4MetalResources *resources) {
    id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
    return resources->constants != nil &&
           buffer.bufferDataSize <= resources->constants.length;
}

static Eu4Status check_reflection(MTLRenderPipelineReflection *reflection,
                                  const Eu4MetalResources *resources,
                                  const Eu4MetalProgram *program,
                                  bool reconstructed, char *reason,
                                  size_t reason_size) {
    if (reflection == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal pipeline produced no reflection");
    }
    for (id<MTLBinding> binding in reflection.vertexBindings) {
        if (binding.used == false) continue;
        if (binding.type != MTLBindingTypeBuffer) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex function uses an unsupported resource");
        }
        if (binding.isArgument) {
            if (!reconstructed || binding.index != resources->constants_binding) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the compiled vertex function declares an "
                                  "explicit buffer argument");
            }
            if (constant_extent_fits(binding, resources) == false) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the compiled program reads beyond the "
                                  "prepared constant block");
            }
        } else if (!layout_prepared(resources, binding.index)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex function reads an unprepared "
                              "vertex fetch binding");
        }
    }
    for (id<MTLBinding> binding in reflection.fragmentBindings) {
        if (binding.used == false) continue;
        switch (binding.type) {
            case MTLBindingTypeBuffer: {
                if (!reconstructed || !binding.isArgument ||
                    binding.index != resources->constants_binding) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function declares "
                                      "an unsupported buffer argument");
                }
                if (constant_extent_fits(binding, resources) == false) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled program reads beyond the "
                                      "prepared constant block");
                }
                break;
            }
            case MTLBindingTypeTexture: {
                id<MTLTextureBinding> texture = (id<MTLTextureBinding>)binding;
                if (resources->has_sampled_texture == false ||
                    binding.index != resources->sampled_binding ||
                    texture.textureType != MTLTextureType2D ||
                    texture.textureDataType != MTLDataTypeFloat ||
                    texture.arrayLength != 1 || texture.depthTexture ||
                    binding.access != MTLBindingAccessReadOnly) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function samples an "
                                      "unsupported texture interface");
                }
                break;
            }
            case MTLBindingTypeSampler:
                if (resources->has_sampled_texture == false ||
                    binding.index != resources->sampled_binding ||
                    binding.access != MTLBindingAccessReadOnly) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function uses an "
                                      "unsupported sampler interface");
                }
                break;
            default:
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the compiled fragment function uses an unsupported resource");
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_pipeline(const Eu4Workload *workload,
                                  const Eu4MetalProgram *program,
                                  bool reconstructed, id<MTLDevice> device,
                                  Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4State *state = &workload->state;
    id<MTLFunction> vertex = nil;
    id<MTLFunction> fragment = nil;
    Eu4Status status = compile_functions(device, program, &vertex, &fragment,
                                         reason, reason_size);
    if (status != EU4_OK) return status;
    status = check_vertex_attributes(vertex, program, reason, reason_size);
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
        const Eu4MetalLayout *layout = layout_for(resources, item);
        if (layout == NULL) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "attribute %zu has no prepared vertex buffer", i);
        }
        descriptor.attributes[item->location].format = format;
        descriptor.attributes[item->location].offset = (NSUInteger)item->offset;
        descriptor.attributes[item->location].bufferIndex = layout->binding;
    }
    for (size_t i = 0; i < resources->layout_count; i++) {
        const Eu4MetalLayout *layout = &resources->layouts[i];
        descriptor.layouts[layout->binding].stride = (NSUInteger)layout->stride;
        descriptor.layouts[layout->binding].stepFunction =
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
    MTLRenderPipelineReflection *reflection = nil;
    id<MTLRenderPipelineState> prepared =
        [device newRenderPipelineStateWithDescriptor:pipeline
                                             options:MTLPipelineOptionBindingInfo
                                          reflection:&reflection
                                               error:&error];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal pipeline could not be created: %s",
                          error.localizedDescription.UTF8String);
    }
    status = check_reflection(reflection, resources, program, reconstructed,
                              reason, reason_size);
    if (status != EU4_OK) return status;
    resources->pipeline = prepared;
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
    resources->target = target;
    return EU4_OK;
}

/* Create the one sampled texture and its sampler from captured state. The
 * supported subset is a single-level, uncompressed RGBA8/BGRA8 2D texture with
 * representable captured sampling state. */
static Eu4Status prepare_texture(const Eu4Workload *workload,
                                 const Eu4MetalProgram *program,
                                 const Eu4TextureBinding *binding,
                                 id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    if (program->has_sampler == false) return EU4_OK;
    if (binding == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the admitted texture binding is unavailable");
    }
    const Eu4Texture *texture = &workload->textures[binding->texture_index];
    if (texture->level_count != 1 || texture->levels[0].level != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend samples one level of a texture");
    }
    const Eu4TextureLevel *level = &texture->levels[0];
    if (level->compressed || level->internal_format != 0x8058u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "sampled texture internal format 0x%x is not reconstructed",
                          level->internal_format);
    }
    const Eu4SamplerState *state = &binding->sampler;
    if (texture->base_level != 0 || texture->max_level < 0 ||
        (state->gl_sampler_captured &&
         (state->compare_mode != 0 || state->min_lod != -1000.0f ||
          state->max_lod != 1000.0f || state->lod_bias != 0.0f ||
          state->anisotropy > 1.0f))) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampling state has no Metal equivalent");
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
                          "the captured sampling state has no Metal equivalent");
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
    id<MTLTexture> prepared_texture = [device newTextureWithDescriptor:descriptor];
    if (prepared_texture == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the sampled texture could not be created");
    }
    [prepared_texture
        replaceRegion:MTLRegionMake2D(0, 0, level->width, level->height)
          mipmapLevel:0
            withBytes:level->data.data
          bytesPerRow:level->row_stride];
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
    resources->sampled_texture = prepared_texture;
    resources->sampled_sampler = prepared_sampler;
    resources->sampled_binding = program->sampler_index;
    resources->has_sampled_texture = true;
    return EU4_OK;
}

/* One Metal buffer per captured buffer resource. Layouts over the same resource
 * share that upload; the vertex-buffer index domain excludes the program's
 * constant binding. */
static Eu4Status prepare_buffers(const Eu4Workload *workload,
                                 const Eu4MetalProgram *program,
                                 id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    uint32_t next_binding = 0;
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (layout_for(resources, item) != NULL) continue;
        if (resources->layout_count == resources->layouts.size()) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "no Metal vertex-buffer layout remains");
        }
        __strong id<MTLBuffer> buffer = nil;
        for (size_t j = 0; j < resources->layout_count; j++) {
            if (resources->layouts[j].resource_index == item->buffer_index) {
                buffer = resources->layouts[j].buffer;
                break;
            }
        }
        if (buffer == nil) {
            const Eu4Buffer *source = &workload->buffers[item->buffer_index];
            if (source->bytes.size > device.maxBufferLength) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the required vertex buffer exceeds the device limit");
            }
            buffer = [device newBufferWithBytes:source->bytes.data
                                         length:source->bytes.size
                                        options:MTLResourceStorageModeShared];
            if (buffer == nil) {
                return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                  "the vertex buffer could not be created");
            }
        }
        while (program->constants_binding != EU4_METAL_NO_BINDING &&
               next_binding == program->constants_binding) {
            next_binding++;
        }
        if (next_binding > EU4_METAL_MAX_BUFFER_INDEX) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "no Metal vertex-buffer index remains");
        }
        Eu4MetalLayout *layout = &resources->layouts[resources->layout_count++];
        layout->buffer = buffer;
        layout->resource_index = item->buffer_index;
        layout->stride = item->stride;
        layout->binding = next_binding++;
    }
    if (resources->layout_count == 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the draw declares no enabled vertex data");
    }
    if (program->constants_binding == EU4_METAL_NO_BINDING) return EU4_OK;
    /* Admission established exactly one captured binding at this index. Bind
       exactly the prefix the program reads. */
    const Eu4ConstantBinding *constants = &workload->program.constants[0];
    id<MTLBuffer> prepared =
        [device newBufferWithBytes:constants->data.data
                            length:program->constants_consumed
                           options:MTLResourceStorageModeShared];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the constant buffer could not be created");
    }
    resources->constants = prepared;
    resources->constants_binding = program->constants_binding;
    return EU4_OK;
}

Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *program, Eu4MetalResources **out,
                        char *reason, size_t reason_size) {
    if (device == nil || workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload or Metal device was supplied");
    }
    *out = NULL;
    Eu4MetalProgram resolved;
    bool reconstructed = false;
    Eu4Status status = resolve_program(workload, program, &resolved,
                                       &reconstructed, reason, reason_size);
    if (status == EU4_OK) {
        status = check_supported_state(workload, reconstructed, reason,
                                       reason_size);
    }
    const Eu4TextureBinding *texture_binding = NULL;
    if (status == EU4_OK) {
        status = check_program_workload(workload, &resolved, reconstructed,
                                        &texture_binding, reason, reason_size);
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
    MTLPrimitiveType primitive = primitive_type(workload->draw.mode);
    if ((int)primitive < 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "draw mode %u has no Metal primitive", workload->draw.mode);
    }

    Eu4MetalResources *resources =
        new (std::nothrow) Eu4MetalResources{};
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    resources->workload = workload;
    resources->primitive = primitive;
    status = prepare_target(workload, device, resources, reason, reason_size);
    if (status == EU4_OK) {
        status = prepare_texture(workload, &resolved, texture_binding, device,
                                 resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_buffers(workload, &resolved, device, resources, reason,
                                 reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_pipeline(workload, &resolved, reconstructed, device,
                                  resources, reason, reason_size);
    }
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

Eu4Status metal_draw(Eu4MetalResources *resources, id<MTLCommandBuffer> command,
                     char *reason, size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload or command buffer was supplied");
    }
    const Eu4Workload *workload = resources->workload;
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    /* The target already holds the authenticated pre-draw image. */
    pass.colorAttachments[0].texture = resources->target;
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> encoder = [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal render encoder could not be created");
    }
    [encoder setRenderPipelineState:resources->pipeline];
    [encoder setViewport:metal_viewport(workload->state.viewport,
                                        workload->target.height)];
    MTLScissorRect scissor = {0, 0, workload->target.width, workload->target.height};
    if (workload->state.scissor) {
        scissor = metal_scissor(workload->state.scissor_box, workload->target.height);
    }
    [encoder setScissorRect:scissor];
    [encoder setCullMode:MTLCullModeNone];
    for (size_t i = 0; i < resources->layout_count; i++) {
        const Eu4MetalLayout *layout = &resources->layouts[i];
        [encoder setVertexBuffer:layout->buffer offset:0 atIndex:layout->binding];
    }
    if (resources->constants_binding != EU4_METAL_NO_BINDING) {
        [encoder setVertexBuffer:resources->constants offset:0
                         atIndex:resources->constants_binding];
        [encoder setFragmentBuffer:resources->constants offset:0
                           atIndex:resources->constants_binding];
    }
    if (resources->has_sampled_texture) {
        [encoder setFragmentTexture:resources->sampled_texture
                            atIndex:resources->sampled_binding];
        [encoder setFragmentSamplerState:resources->sampled_sampler
                                 atIndex:resources->sampled_binding];
    }
    [encoder drawPrimitives:resources->primitive
                vertexStart:(NSUInteger)workload->draw.first
                vertexCount:(NSUInteger)workload->draw.count];
    [encoder endEncoding];
    return EU4_OK;
}

id<MTLTexture> metal_target_texture(Eu4MetalResources *resources) {
    return resources != NULL ? resources->target : nil;
}

void metal_release(Eu4MetalResources *resources) {
    delete resources;
}
