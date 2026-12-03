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

/* Immutable reconstructed Sprite program, selected by verified original
 * shader identities. It consumes the first six captured vec4 constants
 * (96 bytes) and one fragment sampler on unit 0. */
static const Eu4MetalProgram kSpriteProgram = {
    {(const uint8_t *)kSpriteShaderSource, sizeof(kSpriteShaderSource) - 1},
    {(const uint8_t *)kSpriteShaderSource, sizeof(kSpriteShaderSource) - 1},
    "sprite_vs",
    "sprite_fs",
    "ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f",
    "117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53",
    {{{""}, 3}, {{""}, 2}},
    {{"MapSampler"}},
    1u,
    96u,
    NULL,
    0u,
    EU4_METAL_NO_BINDING,
};

struct Eu4MetalLayout {
    __strong id<MTLBuffer> buffer = nil;
    uint32_t resource_index = 0;    /* workload buffer identity */
    int32_t stride = 0;
    uint32_t binding = 0;           /* Metal vertex-buffer binding index */
};

struct Eu4MetalSampled {
    __strong id<MTLTexture> texture = nil;
    __strong id<MTLSamplerState> sampler = nil;
};

struct Eu4MetalResources {
    const Eu4Workload *workload = nullptr;

    __strong id<MTLTexture> target = nil;
    __strong id<MTLRenderPipelineState> pipeline = nil;
    __strong id<MTLBuffer> constants = nil;
    uint32_t constants_binding = EU4_METAL_NO_BINDING;
    __strong id<MTLBuffer> uniforms = nil;
    uint32_t uniform_stages = 0;
    MTLPrimitiveType primitive = MTLPrimitiveTypeTriangle;
    bool reconstructed = false;

    std::array<Eu4MetalLayout, EU4_METAL_MAX_BUFFER_INDEX + 1> layouts;
    size_t layout_count = 0;

    std::array<Eu4MetalSampled, EU4_METAL_MAX_SAMPLER_INDEX + 1> sampled;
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
    /* GL_SHORT is admitted only at the four-component width established by the
       authentic EU4 offscreen capture (Short4 feeding the shader's float2). */
    if (gl_type == 0x1402u) {
        return components == 4 ? MTLVertexFormatShort4 : (MTLVertexFormat)-1;
    }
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
    /* A translated program may not interpret unobserved GL-only state as an
       established default. The identity-bound reconstructed Sprite program
       keeps its separately qualified contract. */
    if (state->gl_captured == false && reconstructed == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a translated program requires captured GL render state");
    }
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
    /* The qualified legacy CGL context does not apply GL_DITHER to its 8-bit
       RGBA8 target: disabling it produces byte-identical output for
       non-representable fragment values (docs/knowledge/renderer/metal.md).
       Target admission below restricts every execution to the same 8-bit
       RGBA8, single-sample, non-sRGB domain, so the assumption cannot
       broaden with another attachment format. */
    /* The recorded cull assumption is scoped to the manually reconstructed
       program that was independently qualified. A translated program inherits
       nothing from it and instead admits only the representable captured cull
       state. */
    if (state->cull && reconstructed) {
        if (state->cull_effect_unobserved == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal pipeline does not implement culling");
        }
    } else if (state->cull &&
               state->cull_mode != 0x0404u && state->cull_mode != 0x0405u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement this cull face");
    } else if (state->cull &&
               state->front_face != 0x0900u && state->front_face != 0x0901u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement this "
                          "front-face winding");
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

/* The occupied element count of one member, independent of its array spelling. */
static uint32_t uniform_element_count(const Eu4MetalUniform *member) {
    return member->array_length > 0 ? member->array_length : 1;
}

/* One member occupies one 16-byte slot per array element. This is the one
 * native calculation shared by admission, packing and reflection. */
static uint64_t uniform_member_extent(const Eu4MetalUniform *member) {
    return (uint64_t)uniform_element_count(member) * 16u;
}

/* Reject a program description that could not be executed, before any GPU
 * resource exists. The native backend independently admits the typed
 * description; it never trusts the translator's metadata. */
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
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
         location++) {
        const Eu4MetalAttribute *attribute = &program->attributes[location];
        if (attribute->components == 0) continue;
        if (attribute->components > 4) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a required vertex attribute has an invalid component count");
        }
        if (!valid_name(attribute->name)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a supplied program requires valid named attribute linkage");
        }
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const char *name = program->samplers[unit].name;
        if (name[0] == 0) continue;
        if (!valid_name(name)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares an invalid sampler binding");
        }
        for (uint32_t other = 0; other < unit; other++) {
            if (strcmp(program->samplers[other].name, name) == 0) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "the Metal program declares a duplicate sampler name");
            }
        }
    }
    if (program->constants_binding != EU4_METAL_NO_BINDING ||
        program->constants_consumed != 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a supplied Metal program cannot declare a constant block");
    }
    if (program->uniform_count == 0) {
        if (program->uniforms != NULL ||
            program->uniform_binding != EU4_METAL_NO_BINDING) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program declares a uniform layout without members");
        }
        return EU4_OK;
    }
    if (program->uniforms == NULL ||
        program->uniform_binding != EU4_METAL_UNIFORM_BINDING) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the Metal program declares an invalid uniform binding");
    }
    const char *previous = NULL;
    uint64_t next_offset = 0;
    for (size_t i = 0; i < program->uniform_count; i++) {
        const Eu4MetalUniform *member = &program->uniforms[i];
        if (!valid_name(member->name) || member->components < 1 ||
            member->components > 4 || member->stages == 0 ||
            (member->stages & ~(EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) != 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a Metal uniform member has an invalid name, width or "
                              "stage mask");
        }
        if (member->array_length > 512u) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a Metal uniform array exceeds the captured extent "
                              "domain");
        }
        if ((uint64_t)member->offset != next_offset) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal uniform layout is not the derived "
                              "16-byte-slot layout");
        }
        next_offset += uniform_member_extent(member);
        if (next_offset > UINT32_MAX) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the Metal program's uniform layout has no bounded "
                              "extent");
        }
        if (previous != NULL && strcmp(previous, member->name) >= 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              strcmp(previous, member->name) == 0
                                  ? "the Metal program declares a duplicate uniform member"
                                  : "the Metal program's uniform members are not in "
                                    "deterministic name order");
        }
        previous = member->name;
    }
    return EU4_OK;
}

/* The executable program this backend runs, whichever way it was obtained.
 * The Sprite contract and a translated program differ only in this data. */
static Eu4Status resolve_program(const Eu4Workload *workload,
                                 const Eu4MetalProgram *supplied,
                                 const Eu4MetalProgram **program,
                                 bool *reconstructed, char *reason,
                                 size_t reason_size) {
    *reconstructed = supplied == NULL;
    *program = *reconstructed ? &kSpriteProgram : supplied;
    const Eu4Program *source = &workload->program;
    if (memcmp((*program)->vertex_identity, source->vertex_identity,
               EU4_HASH_CAP) != 0 ||
        memcmp((*program)->fragment_identity, source->fragment_identity,
               EU4_HASH_CAP) != 0) {
        return set_reason(reason, reason_size,
                          *reconstructed ? EU4_UNSUPPORTED : EU4_INVALID_INPUT,
                          *reconstructed
                              ? "no Metal program matches this shader identity pair"
                              : "the Metal program belongs to different original "
                                "shader identities");
    }
    return *reconstructed ? EU4_OK
                          : validate_program(*program, reason, reason_size);
}

static const Eu4Attribute *enabled_attribute(const Eu4Workload *workload,
                                             uint32_t location) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled && item->location == location) return item;
    }
    return NULL;
}

/* Resolve exactly one captured binding for a derived member. The captured form
 * may be the canonical identifier or, for an array, its terminal "[0]" alias;
 * a non-array member never admits that alias. `matches` receives the candidate
 * count so ambiguity is refused rather than silently resolved. */
static const Eu4Uniform *uniform_named(const Eu4Workload *workload,
                                       const Eu4MetalUniform *member,
                                       size_t *matches) {
    const Eu4Uniform *found = NULL;
    size_t count = 0;
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        char base[EU4_NAME_CAP] = {0};
        if (!eu4_canonical_uniform_name(uniform->name, base)) continue;
        if (strcmp(base, member->name) != 0) continue;
        bool alias = strcmp(uniform->name, base) != 0;
        if (alias && member->array_length == 0) continue;
        found = uniform;
        count += 1;
    }
    *matches = count;
    return count == 1 ? found : NULL;
}

/* The program and workload must describe the same executable interface. The
 * typed description carries the original source identities and the named
 * attribute linkage, so a description built directly by a future producer is
 * admitted through the same path as a derived artifact. */
static Eu4Status check_program_workload(const Eu4Workload *workload,
                                        const Eu4MetalProgram *program,
                                        bool reconstructed,
                                        char *reason, size_t reason_size) {
    const Eu4Status mismatch =
        reconstructed ? EU4_UNSUPPORTED : EU4_INVALID_INPUT;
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
        if (item->gl_type != 0x1406u && item->normalized) {
            return set_reason(reason, reason_size, mismatch,
                              "normalized integer vertex attributes are not "
                              "reconstructed");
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
        /* The only narrower shader input established so far is the authentic
           four-component GL_SHORT pointer feeding a float2 input. Ordinary
           float pointers retain exact-width linkage. */
        if (attribute->gl_type == 0x1402u) {
            if (attribute->components != 4 || required->components != 2) {
                return set_reason(reason, reason_size, mismatch,
                                  "a translated program reads a four-component "
                                  "GL_SHORT attribute as float2 only");
            }
        } else if (required->components != attribute->components) {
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
    if (workload->uniform_count != program->uniform_count) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes %zu uniform bindings, but the "
                          "workload supplies %zu", program->uniform_count,
                          workload->uniform_count);
    }
    for (size_t i = 0; i < program->uniform_count; i++) {
        const Eu4MetalUniform *member = &program->uniforms[i];
        size_t matches = 0;
        const Eu4Uniform *uniform = uniform_named(workload, member, &matches);
        if (matches > 1) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s has more than one binding",
                              member->name);
        }
        if (uniform == NULL) {
            return set_reason(reason, reason_size, mismatch,
                              "the program requires uniform %s, which the "
                              "workload does not capture", member->name);
        }
        uint32_t elements = uniform_element_count(member);
        if (uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s is not a floating-point "
                              "scalar or vector array", member->name);
        }
        if (uniform->elements != elements) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s has %u elements, but the "
                              "program requires %u", member->name,
                              uniform->elements, elements);
        }
        if (uniform->rows != member->components) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s has %u components, but the "
                              "program requires %u", member->name, uniform->rows,
                              member->components);
        }
        if (uniform->data.size !=
            (size_t)elements * member->components * sizeof(float)) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s does not carry its complete "
                              "element payload", member->name);
        }
    }
    size_t required_samplers = 0;
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (program->samplers[unit].name[0] != 0) required_samplers++;
    }
    if (workload->sampler_count != required_samplers ||
        workload->texture_binding_count != required_samplers) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes %zu sampler bindings, but the "
                          "workload supplies %zu samplers and %zu textures",
                          required_samplers, workload->sampler_count,
                          workload->texture_binding_count);
    }
    for (size_t i = 0; i < workload->sampler_count; i++) {
        const Eu4SamplerBinding *sampler = &workload->samplers[i];
        if (sampler->unit > EU4_METAL_MAX_SAMPLER_INDEX ||
            strcmp(program->samplers[sampler->unit].name, sampler->name) != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the workload's sampler %s on unit %u is not "
                              "consumed by the program", sampler->name,
                              sampler->unit);
        }
    }
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *texture = &workload->texture_bindings[i];
        if (texture->unit > EU4_METAL_MAX_SAMPLER_INDEX ||
            program->samplers[texture->unit].name[0] == 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the workload binds texture unit %u, which the "
                              "program does not sample", texture->unit);
        }
        if (reconstructed == false &&
            texture->sampler.gl_sampler_captured == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a translated sampled texture requires captured "
                              "GL sampler state");
        }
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
 * fetches. A successful compile or pipeline creation does not establish that
 * every runtime resource the executable reads was supplied, nor that it reads
 * what it declares. */
static bool constant_argument_admitted(id<MTLBinding> binding,
                                       const Eu4MetalResources *resources,
                                       bool reconstructed) {
    id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
    return reconstructed && binding.isArgument &&
           binding.index == resources->constants_binding &&
           resources->constants != nil &&
           buffer.bufferDataSize <= resources->constants.length;
}

/* MTLDataTypeFloat..MTLDataTypeFloat4 are the consecutive scalar widths. */
static uint32_t float_data_type_components(MTLDataType type) {
    uint32_t components = (uint32_t)type - (uint32_t)MTLDataTypeFloat + 1;
    return components <= 4 ? components : 0;
}

/* The generated interface is ordered by increasing offset. Require the
 * reflected struct to have that order, match the stage's admitted members in
 * order, and admit a hole only as the toolchain's byte-array padding. */
static bool padding_member(MTLStructMember *member) {
    const char *name = member.name.UTF8String;
    if (name == NULL || strncmp(name, "_m", 2) != 0) return false;
    const char *digits = name + 2;
    const char *suffix = strstr(digits, "_pad");
    if (suffix == NULL || suffix == digits || suffix[4] != 0) return false;
    for (const char *character = digits; character < suffix; character++) {
        if (*character < '0' || *character > '9') return false;
    }
    MTLArrayType *array = member.arrayType;
    return member.dataType == MTLDataTypeArray && array != nil &&
           array.elementType == MTLDataTypeChar && array.arrayLength > 0 &&
           array.stride == 1;
}

/* One reflected MSL member must be the admitted member: the same offset, and
 * either one float scalar/vector, or an array whose reflected element type,
 * length and 16-byte stride establish the derived element layout. */
static bool uniform_member_reflected(MTLStructMember *member,
                                     const Eu4MetalUniform *expected) {
    if ((uint64_t)member.offset != expected->offset) return false;
    if (expected->array_length > 0) {
        MTLArrayType *array = member.arrayType;
        return member.dataType == MTLDataTypeArray && array != nil &&
               array.arrayLength == expected->array_length &&
               array.stride == 16 &&
               float_data_type_components(array.elementType) ==
                   expected->components;
    }
    return float_data_type_components(member.dataType) == expected->components;
}

/* The end of the member's payload, before any toolchain slot padding. */
static uint64_t uniform_member_payload_end(const Eu4MetalUniform *member) {
    if (member->array_length > 0) {
        return (uint64_t)member->offset + uniform_member_extent(member);
    }
    return (uint64_t)member->offset +
           (member->components == 3 ? 16u : member->components * 4u);
}

/* Require the compiled stage's explicit buffer argument to be the one admitted
 * uniform layout: read-only, an extent that contains every required member,
 * and a reflected member layout whose names, offsets, widths, extents, stage
 * scope and padding agree with the typed description. */
static Eu4Status admit_uniform_argument(id<MTLBinding> binding,
                                        const Eu4MetalResources *resources,
                                        const Eu4MetalProgram *program,
                                        uint32_t stage, bool *seen,
                                        char *reason, size_t reason_size) {
    *seen = false;
    id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
    if (program->uniform_count == 0 ||
        binding.index != EU4_METAL_UNIFORM_BINDING ||
        (resources->uniform_stages & stage) == 0 ||
        resources->uniforms == nil ||
        binding.access != MTLBindingAccessReadOnly ||
        buffer.bufferDataSize == 0 ||
        buffer.bufferDataSize > resources->uniforms.length) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "unsupported explicit buffer argument");
    }
    MTLStructType *structure = buffer.bufferStructType;
    if (structure == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "unestablishable uniform buffer layout");
    }
    size_t next = 0;
    uint64_t previous_end = 0;
    for (MTLStructMember *member in structure.members) {
        const char *name = member.name.UTF8String;
        if (name == NULL) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a compiled uniform member has no name");
        }
        if (member.offset < previous_end) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "uniform members out of offset order");
        }
        while (next < program->uniform_count &&
               (program->uniforms[next].stages & stage) == 0) {
            next++;
        }
        const Eu4MetalUniform *expected =
            next < program->uniform_count ? &program->uniforms[next] : NULL;
        if (expected != NULL && strcmp(name, expected->name) == 0) {
            if (!uniform_member_reflected(member, expected)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "uniform member %s mismatches the admitted layout",
                                  name);
            }
            uint64_t end = uniform_member_payload_end(expected);
            if (end > buffer.bufferDataSize) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "uniform extent does not contain %s", name);
            }
            previous_end = end;
            next++;
            continue;
        }
        if (!padding_member(member)) {
            const bool padding_shaped =
                strncmp(name, "_m", 2) == 0 && strstr(name, "_pad") != NULL;
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              padding_shaped
                                  ? "unsupported padding representation %s"
                                  : "uniform member %s is outside the stage interface",
                              name);
        }
        uint64_t end = (uint64_t)member.offset + member.arrayType.arrayLength;
        if (end < member.offset || end > buffer.bufferDataSize) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "uniform padding exceeds the buffer extent");
        }
        if (expected != NULL && end > expected->offset) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "uniform padding overlaps the next member");
        }
        previous_end = end;
    }
    while (next < program->uniform_count &&
           (program->uniforms[next].stages & stage) == 0) {
        next++;
    }
    if (next < program->uniform_count) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "missing required uniform %s",
                          program->uniforms[next].name);
    }
    *seen = true;
    return EU4_OK;
}

/* The Sprite constant block keeps its separately qualified contract; a
 * supplied translated program can only be the derived uniform block. */
static Eu4Status admit_buffer_argument(id<MTLBinding> binding,
                                       const Eu4MetalResources *resources,
                                       const Eu4MetalProgram *program,
                                       uint32_t stage, bool reconstructed,
                                       bool *seen, char *reason,
                                       size_t reason_size) {
    if (reconstructed) {
        if (constant_argument_admitted(binding, resources, reconstructed) == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled function declares an unsupported "
                              "explicit buffer argument");
        }
        return EU4_OK;
    }
    return admit_uniform_argument(binding, resources, program, stage, seen,
                                  reason, reason_size);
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
    bool uniform_seen[2] = {false, false};
    bool texture_seen[EU4_METAL_MAX_SAMPLER_INDEX + 1] = {false};
    bool sampler_seen[EU4_METAL_MAX_SAMPLER_INDEX + 1] = {false};
    for (id<MTLBinding> binding in reflection.vertexBindings) {
        if (binding.used == false) continue;
        if (binding.type != MTLBindingTypeBuffer) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex function uses an unsupported resource");
        }
        if (binding.isArgument) {
            Eu4Status status = admit_buffer_argument(
                binding, resources, program, EU4_STAGE_VERTEX, reconstructed,
                &uniform_seen[0], reason, reason_size);
            if (status != EU4_OK) return status;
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
                if (!binding.isArgument) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function reads an "
                                      "unsupported buffer argument");
                }
                Eu4Status status = admit_buffer_argument(
                    binding, resources, program, EU4_STAGE_FRAGMENT,
                    reconstructed, &uniform_seen[1], reason, reason_size);
                if (status != EU4_OK) return status;
                break;
            }
            case MTLBindingTypeTexture: {
                id<MTLTextureBinding> texture = (id<MTLTextureBinding>)binding;
                if (binding.index > EU4_METAL_MAX_SAMPLER_INDEX ||
                    program->samplers[binding.index].name[0] == 0 ||
                    resources->sampled[binding.index].texture == nil ||
                    texture.textureType != MTLTextureType2D ||
                    texture.textureDataType != MTLDataTypeFloat ||
                    texture.arrayLength != 1 || texture.depthTexture ||
                    binding.access != MTLBindingAccessReadOnly) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function samples an "
                                      "unsupported texture interface");
                }
                texture_seen[binding.index] = true;
                break;
            }
            case MTLBindingTypeSampler:
                if (binding.index > EU4_METAL_MAX_SAMPLER_INDEX ||
                    program->samplers[binding.index].name[0] == 0 ||
                    resources->sampled[binding.index].sampler == nil ||
                    binding.access != MTLBindingAccessReadOnly) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "the compiled fragment function uses an "
                                      "unsupported sampler interface");
                }
                sampler_seen[binding.index] = true;
                break;
            default:
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the compiled fragment function uses an unsupported resource");
        }
    }
    if (reconstructed) return EU4_OK;
    if ((resources->uniform_stages & EU4_STAGE_VERTEX) && !uniform_seen[0]) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "missing required vertex uniform block");
    }
    if ((resources->uniform_stages & EU4_STAGE_FRAGMENT) && !uniform_seen[1]) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "missing required fragment uniform block");
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (program->samplers[unit].name[0] == 0) continue;
        if (texture_seen[unit] == false || sampler_seen[unit] == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled fragment function does not consume "
                              "sampler %s on unit %u",
                              program->samplers[unit].name, unit);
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

/* The captured sampling state a prepared binding requires. Conversion is
 * part of admission so the same values are not checked and converted twice. */
struct Eu4MetalSampledState {
    MTLPixelFormat format;
    MTLSamplerMinMagFilter min_filter;
    MTLSamplerMinMagFilter mag_filter;
    MTLSamplerAddressMode wrap_s;
    MTLSamplerAddressMode wrap_t;
};

/* The supported subset is a single-level, uncompressed RGBA8/BGRA8 2D texture
 * with representable captured sampling state. */
static Eu4Status check_sampled_binding(const Eu4Workload *workload,
                                       const Eu4TextureBinding *binding,
                                       Eu4MetalSampledState *out,
                                       char *reason, size_t reason_size) {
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
    out->format = level->layout == EU4_LAYOUT_BGRA8 ? MTLPixelFormatBGRA8Unorm
                                                    : MTLPixelFormatRGBA8Unorm;
    if ((minmag_filter(state->min_filter, &out->min_filter) &&
         minmag_filter(state->mag_filter, &out->mag_filter) &&
         address_mode(state->wrap_s, &out->wrap_s) &&
         address_mode(state->wrap_t, &out->wrap_t)) == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampling state has no Metal equivalent");
    }
    return EU4_OK;
}

/* Prepare every admitted sampled unit. One texture identity is uploaded once and
 * shared by every unit that references it; each unit keeps its own sampler
 * state. Two identities with identical bytes stay distinct resources. */
static Eu4Status prepare_sampled_textures(const Eu4Workload *workload,
                                          id<MTLDevice> device,
                                          Eu4MetalResources *resources,
                                          char *reason, size_t reason_size) {
    std::array<Eu4MetalSampledState, EU4_METAL_MAX_SAMPLER_INDEX + 1> states;
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        Eu4Status status = check_sampled_binding(workload, binding,
                                                 &states[binding->unit], reason,
                                                 reason_size);
        if (status != EU4_OK) return status;
    }
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        const uint32_t unit = binding->unit;
        Eu4MetalSampled &sampled = resources->sampled[unit];
        for (size_t j = 0; j < i; j++) {
            const Eu4TextureBinding *other = &workload->texture_bindings[j];
            if (other->texture_index != binding->texture_index) continue;
            sampled.texture = resources->sampled[other->unit].texture;
            break;
        }
        if (sampled.texture == nil) {
            const Eu4TextureLevel *level =
                &workload->textures[binding->texture_index].levels[0];
            MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
                texture2DDescriptorWithPixelFormat:states[unit].format
                                             width:level->width
                                            height:level->height
                                         mipmapped:NO];
            descriptor.usage = MTLTextureUsageShaderRead;
            descriptor.storageMode = MTLStorageModeShared;
            sampled.texture = [device newTextureWithDescriptor:descriptor];
            if (sampled.texture == nil) {
                return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                  "the sampled texture could not be created");
            }
            [sampled.texture
                replaceRegion:MTLRegionMake2D(0, 0, level->width, level->height)
                  mipmapLevel:0
                    withBytes:level->data.data
                  bytesPerRow:level->row_stride];
        }
        MTLSamplerDescriptor *sampler = [[MTLSamplerDescriptor alloc] init];
        sampler.minFilter = states[unit].min_filter;
        sampler.magFilter = states[unit].mag_filter;
        sampler.sAddressMode = states[unit].wrap_s;
        sampler.tAddressMode = states[unit].wrap_t;
        sampled.sampler = [device newSamplerStateWithDescriptor:sampler];
        if (sampled.sampler == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the sampler state could not be created");
        }
    }
    return EU4_OK;
}

static uint32_t uniform_stage_mask(const Eu4MetalProgram *program) {
    uint32_t stages = 0;
    for (size_t i = 0; i < program->uniform_count; i++) {
        stages |= program->uniforms[i].stages;
    }
    return stages;
}

/* One Metal buffer per captured buffer resource. Layouts over the same resource
 * share that upload; the vertex-buffer index domain excludes explicit shader
 * buffer arguments. One derived uniform buffer packs every ordinary uniform. */
static Eu4Status prepare_buffers(const Eu4Workload *workload,
                                 const Eu4MetalProgram *program,
                                 id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    uint32_t next_binding = 0;
    /* The vertex descriptor's layout indices share Metal's buffer binding
     * domain with explicit arguments. */
    const uint32_t uniform_stages = uniform_stage_mask(program);
    const bool vertex_uniform = program->uniform_count != 0 &&
                                (uniform_stages & EU4_STAGE_VERTEX) != 0;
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
        while (program->constants_binding == next_binding ||
               (vertex_uniform && program->uniform_binding == next_binding)) {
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
    if (program->uniform_count != 0) {
        const Eu4MetalUniform *last =
            &program->uniforms[program->uniform_count - 1];
        uint64_t extent = (uint64_t)last->offset + uniform_member_extent(last);
        if (extent > device.maxBufferLength) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the derived uniform buffer exceeds the device limit");
        }
        id<MTLBuffer> prepared =
            [device newBufferWithLength:(NSUInteger)extent
                                options:MTLResourceStorageModeShared];
        if (prepared == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the derived uniform buffer could not be created");
        }
        uint8_t *bytes = (uint8_t *)prepared.contents;
        memset(bytes, 0, (size_t)extent);
        for (size_t i = 0; i < program->uniform_count; i++) {
            const Eu4MetalUniform *member = &program->uniforms[i];
            size_t matches = 0;
            const Eu4Uniform *uniform = uniform_named(workload, member, &matches);
            if (uniform == NULL || matches != 1) {
                return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                  "an admitted uniform binding is unavailable");
            }
            size_t component_bytes = member->components * sizeof(float);
            size_t elements = uniform_element_count(member);
            const uint8_t *source = uniform->data.data;
            for (size_t element = 0; element < elements; element++) {
                memcpy(bytes + member->offset + 16u * element,
                       source + element * component_bytes, component_bytes);
            }
        }
        resources->uniforms = prepared;
        resources->uniform_stages = uniform_stages;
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
    /* The typed entry point owns this refusal; the replay adapter also
     * refuses before reaching it. */
    if (workload->operations != NULL) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "ordered workloads are executed by the OpenGL backend");
    }
    const Eu4MetalProgram *resolved = NULL;
    bool reconstructed = false;
    Eu4Status status = resolve_program(workload, program, &resolved,
                                       &reconstructed, reason, reason_size);
    if (status == EU4_OK) {
        status = check_supported_state(workload, reconstructed, reason,
                                       reason_size);
    }
    if (status == EU4_OK) {
        status = check_program_workload(workload, resolved, reconstructed,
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
    resources->reconstructed = reconstructed;
    status = prepare_target(workload, device, resources, reason, reason_size);
    if (status == EU4_OK) {
        status = prepare_sampled_textures(workload, device, resources, reason,
                                          reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_buffers(workload, resolved, device, resources, reason,
                                 reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_pipeline(workload, resolved, reconstructed, device,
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
    MTLCullMode cull_mode = MTLCullModeNone;
    MTLWinding winding = MTLWindingClockwise;
    if (!resources->reconstructed && workload->state.cull) {
        cull_mode = workload->state.cull_mode == 0x0404u ? MTLCullModeFront
                                                         : MTLCullModeBack;
        winding = workload->state.front_face == 0x0901u
                      ? MTLWindingCounterClockwise
                      : MTLWindingClockwise;
    }
    [encoder setCullMode:cull_mode];
    [encoder setFrontFacingWinding:winding];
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
    if (resources->uniforms != nil) {
        if (resources->uniform_stages & EU4_STAGE_VERTEX) {
            [encoder setVertexBuffer:resources->uniforms offset:0
                             atIndex:EU4_METAL_UNIFORM_BINDING];
        }
        if (resources->uniform_stages & EU4_STAGE_FRAGMENT) {
            [encoder setFragmentBuffer:resources->uniforms offset:0
                               atIndex:EU4_METAL_UNIFORM_BINDING];
        }
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const Eu4MetalSampled &sampled = resources->sampled[unit];
        if (sampled.texture == nil) continue;
        [encoder setFragmentTexture:sampled.texture atIndex:unit];
        [encoder setFragmentSamplerState:sampled.sampler atIndex:unit];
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
