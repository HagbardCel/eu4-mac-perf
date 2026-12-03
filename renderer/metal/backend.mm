/* Metal execution of the typed workload, ordered.
 *
 * The reconstructed Sprite program and translated descriptions resolve into one
 * executable interface. A single draw is the one-operation case of the ordered
 * model; resources are persistent per canonical identity. The fake EU4 image,
 * object and registries the historical host needed are not reconstructed.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <algorithm>
#include <array>
#include <new>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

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
    {{"MapSampler", false}},
    1u,
    96u,
    NULL,
    0u,
    EU4_METAL_NO_BINDING,
};

/* Metal's vertex-buffer index domain is shared by vertex-fetch layouts, the
 * reconstructed Sprite constant block (index 1) and a translated program's
 * derived ordinary-uniform block (index 30). Layout bindings must avoid both. */
static const uint32_t kUniformBinding = EU4_METAL_UNIFORM_BINDING;
/* setVertexBytes/setFragmentBytes is limited to 4 KiB on macOS. */
static const size_t kInlineUniformLimit = 4096u;
/* Metal's blit copy requires 4-byte aligned offsets and extents. */
static const size_t kBlitAlignment = 4u;

#define GL_TEXTURE_2D 0x0DE1u
#define GL_FORMAT_RGBA8 0x8058u
#define GL_FORMAT_SRGB8_ALPHA8 0x8C43u
#define GL_FORMAT_RGBA16F 0x881Au
#define GL_FORMAT_BC3 0x83F3u

struct Eu4MetalBufferEntry {
    __strong id<MTLBuffer> buffer = nil;
};

struct Eu4MetalTextureEntry {
    __strong id<MTLTexture> texture = nil;
    int32_t owner_target = -1;
};

struct Eu4MetalTargetEntry {
    __strong id<MTLTexture> color = nil;
    __strong id<MTLTexture> depth = nil;
    __strong id<MTLTexture> stencil = nil;  /* combined texture when both present */
    MTLPixelFormat color_format = MTLPixelFormatInvalid;
    MTLPixelFormat depth_format = MTLPixelFormatInvalid;
    MTLPixelFormat stencil_format = MTLPixelFormatInvalid;
    bool depth_present = false;
    bool stencil_present = false;
    bool initialized = false;
};

struct Eu4MetalProgramState {
    const Eu4MetalProgram *description = nullptr;
    bool reconstructed = false;
    __strong id<MTLFunction> vertex = nil;
    __strong id<MTLFunction> fragment = nil;
    uint32_t uniform_stages = 0;
    size_t uniform_extent = 0;
    __strong id<MTLBuffer> constants = nil;
};

struct Eu4MetalSamplerSlot {
    __strong id<MTLTexture> texture = nil;
    __strong id<MTLSamplerState> sampler = nil;
};

struct Eu4MetalVertexAttributeKey {
    uint32_t location = 0;
    uint32_t components = 0;
    uint32_t gl_type = 0;
    uint32_t offset = 0;
    uint32_t binding = 0;
    bool operator==(const Eu4MetalVertexAttributeKey &other) const {
        return location == other.location && components == other.components &&
               gl_type == other.gl_type && offset == other.offset &&
               binding == other.binding;
    }
};

struct Eu4MetalLayoutKey {
    uint32_t binding = 0;
    uint32_t stride = 0;
    bool operator==(const Eu4MetalLayoutKey &other) const {
        return binding == other.binding && stride == other.stride;
    }
};

/* Normalized effective pipeline configuration. Values Metal ignores (blend
 * factors with blending disabled, for instance) are normalized out so that two
 * semantically equal operations reuse one pipeline. */
struct Eu4MetalPipelineKey {
    uint32_t program = 0;
    uint32_t color_format = 0;
    uint32_t depth_format = 0;
    uint32_t stencil_format = 0;
    bool blend = false;
    uint32_t src_rgb = 0;
    uint32_t dst_rgb = 0;
    uint32_t src_alpha = 0;
    uint32_t dst_alpha = 0;
    uint32_t eq_rgb = 0;
    uint32_t eq_alpha = 0;
    uint32_t color_mask = 0;
    bool depth_test = false;
    bool depth_write = false;
    uint32_t depth_func = 0;
    bool stencil_test = false;
    uint32_t stencil_func = 0;
    uint32_t stencil_fail = 0;
    uint32_t stencil_zfail = 0;
    uint32_t stencil_zpass = 0;
    uint32_t stencil_value_mask = 0;
    uint32_t stencil_write_mask = 0;
    std::vector<Eu4MetalVertexAttributeKey> attributes;
    std::vector<Eu4MetalLayoutKey> layouts;

    bool operator==(const Eu4MetalPipelineKey &other) const {
        return program == other.program && color_format == other.color_format &&
               depth_format == other.depth_format &&
               stencil_format == other.stencil_format && blend == other.blend &&
               src_rgb == other.src_rgb && dst_rgb == other.dst_rgb &&
               src_alpha == other.src_alpha && dst_alpha == other.dst_alpha &&
               eq_rgb == other.eq_rgb && eq_alpha == other.eq_alpha &&
               color_mask == other.color_mask && depth_test == other.depth_test &&
               depth_write == other.depth_write &&
               depth_func == other.depth_func && stencil_test == other.stencil_test &&
               stencil_func == other.stencil_func &&
               stencil_fail == other.stencil_fail &&
               stencil_zfail == other.stencil_zfail &&
               stencil_zpass == other.stencil_zpass &&
               stencil_value_mask == other.stencil_value_mask &&
               stencil_write_mask == other.stencil_write_mask &&
               attributes == other.attributes && layouts == other.layouts;
    }
};

struct Eu4MetalPipelineEntry {
    Eu4MetalPipelineKey key;
    __strong id<MTLRenderPipelineState> state = nil;
    __strong id<MTLDepthStencilState> depth_stencil = nil;
};

struct Eu4MetalClearPipelineEntry {
    MTLPixelFormat format = MTLPixelFormatInvalid;
    MTLColorWriteMask mask = MTLColorWriteMaskNone;
    __strong id<MTLRenderPipelineState> state = nil;
};

struct Eu4MetalVertexBinding {
    uint32_t binding = 0;
    uint32_t buffer_index = 0;
    int32_t stride = 0;
};

struct Eu4MetalDrawRecord {
    uint32_t target = 0;
    uint32_t program = 0;
    uint32_t pipeline = 0;
    Eu4DrawOperation draw = {};
    std::vector<Eu4MetalVertexBinding> vertex_bindings;
    std::array<Eu4MetalSamplerSlot, EU4_METAL_MAX_SAMPLER_INDEX + 1> sampled;
    __strong NSData *uniform_data = nil;
    __strong id<MTLBuffer> uniform_buffer = nil;
    size_t uniform_size = 0;
};

struct Eu4MetalClearRecord {
    uint32_t target = 0;
    __strong NSData *color_data = nil;
    bool draw_color = false;
    uint32_t clear_pipeline = 0;
    bool clear_depth = false;
    bool clear_stencil = false;
};

struct Eu4MetalUpdateRecord {
    size_t offset = 0;
    size_t size = 0;
    __strong id<MTLBuffer> source = nil;
};

struct Eu4MetalResources {
    const Eu4Workload *workload = nullptr;
    __strong id<MTLDevice> device = nil;
    std::vector<Eu4MetalTargetEntry> targets;
    std::vector<Eu4MetalTextureEntry> textures;
    std::vector<Eu4MetalBufferEntry> buffers;
    std::vector<Eu4MetalProgramState> programs;
    std::vector<Eu4MetalPipelineEntry> pipelines;
    std::vector<Eu4MetalClearPipelineEntry> clear_pipelines;
    std::vector<Eu4MetalDrawRecord> draw_records;
    std::vector<Eu4MetalClearRecord> clear_records;
    std::vector<Eu4MetalUpdateRecord> update_records;
    __strong id<MTLFunction> clear_vertex = nil;
    __strong id<MTLFunction> clear_fragment = nil;
    __strong id<MTLCommandBuffer> command = nil;
    size_t next_operation = 0;
    bool execution_failed = false;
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

static bool sampler_filters(uint32_t gl_min, uint32_t gl_mag,
                            MTLSamplerMinMagFilter *min_filter,
                            MTLSamplerMinMagFilter *mag_filter,
                            MTLSamplerMipFilter *mip_filter) {
    switch (gl_min) {
        case 0x2600u: *min_filter = MTLSamplerMinMagFilterNearest;
                      *mip_filter = MTLSamplerMipFilterNotMipmapped; break;
        case 0x2601u: *min_filter = MTLSamplerMinMagFilterLinear;
                      *mip_filter = MTLSamplerMipFilterNotMipmapped; break;
        case 0x2700u: *min_filter = MTLSamplerMinMagFilterNearest;
                      *mip_filter = MTLSamplerMipFilterNearest; break;
        case 0x2701u: *min_filter = MTLSamplerMinMagFilterLinear;
                      *mip_filter = MTLSamplerMipFilterNearest; break;
        case 0x2702u: *min_filter = MTLSamplerMinMagFilterNearest;
                      *mip_filter = MTLSamplerMipFilterLinear; break;
        case 0x2703u: *min_filter = MTLSamplerMinMagFilterLinear;
                      *mip_filter = MTLSamplerMipFilterLinear; break;
        default: return false;
    }
    switch (gl_mag) {
        case 0x2600u: *mag_filter = MTLSamplerMinMagFilterNearest; return true;
        case 0x2601u: *mag_filter = MTLSamplerMinMagFilterLinear; return true;
        default: return false;
    }
}

static bool mipmapped_filter(uint32_t filter) {
    return filter >= 0x2700u && filter <= 0x2703u;
}

static bool compare_function(uint32_t gl_func, MTLCompareFunction *out) {
    switch (gl_func) {
        case 0x0200u: *out = MTLCompareFunctionNever; return true;
        case 0x0201u: *out = MTLCompareFunctionLess; return true;
        case 0x0202u: *out = MTLCompareFunctionEqual; return true;
        case 0x0203u: *out = MTLCompareFunctionLessEqual; return true;
        case 0x0204u: *out = MTLCompareFunctionGreater; return true;
        case 0x0205u: *out = MTLCompareFunctionNotEqual; return true;
        case 0x0206u: *out = MTLCompareFunctionGreaterEqual; return true;
        case 0x0207u: *out = MTLCompareFunctionAlways; return true;
        default: return false;
    }
}

static bool stencil_operation(uint32_t gl_op, MTLStencilOperation *out) {
    switch (gl_op) {
        case 0x0000u: *out = MTLStencilOperationZero; return true;
        case 0x1E00u: *out = MTLStencilOperationKeep; return true;
        case 0x1E01u: *out = MTLStencilOperationReplace; return true;
        case 0x1E02u: *out = MTLStencilOperationIncrementClamp; return true;
        case 0x1E03u: *out = MTLStencilOperationDecrementClamp; return true;
        case 0x150Au: *out = MTLStencilOperationInvert; return true;
        case 0x8507u: *out = MTLStencilOperationIncrementWrap; return true;
        case 0x8508u: *out = MTLStencilOperationDecrementWrap; return true;
        default: return false;
    }
}

static bool cull_mode(uint32_t gl_mode, MTLCullMode *out) {
    switch (gl_mode) {
        case 0x0404u: *out = MTLCullModeFront; return true;
        case 0x0405u: *out = MTLCullModeBack; return true;
        case 0x0408u: return false; /* both faces culled: no exact Metal enum */
        default: return false;
    }
}

/* SPIRV-Cross's Metal path adjusts clip-space depth but leaves X/Y and the
 * winding orientation unchanged, so GL's front-face convention maps directly. */
static bool front_face(uint32_t gl_front, MTLWinding *out) {
    switch (gl_front) {
        case 0x0900u: *out = MTLWindingClockwise; return true;          /* GL_CW */
        case 0x0901u: *out = MTLWindingCounterClockwise; return true;   /* GL_CCW */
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

static bool scissor_full(const int32_t box[4], uint32_t width, uint32_t height) {
    return box[0] <= 0 && box[1] <= 0 &&
           (int64_t)box[0] + box[2] >= (int64_t)width &&
           (int64_t)box[1] + box[3] >= (int64_t)height;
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

static bool valid_name(const char *name) {
    return name[0] != 0 && memchr(name, 0, EU4_NAME_CAP) != NULL;
}

static uint32_t uniform_element_count(const Eu4MetalUniform *member) {
    return member->array_length > 0 ? member->array_length : 1;
}

static uint64_t uniform_member_extent(const Eu4MetalUniform *member) {
    return (uint64_t)uniform_element_count(member) * 16u;
}

static uint64_t uniform_member_payload_end(const Eu4MetalUniform *member) {
    if (member->array_length > 0) {
        return (uint64_t)member->offset + uniform_member_extent(member);
    }
    return (uint64_t)member->offset +
           (member->components == 3 ? 16u : member->components * 4u);
}

static const Eu4Attribute *enabled_attribute(const Eu4DrawOperation *draw,
                                             uint32_t location) {
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->enabled && item->location == location) return item;
    }
    return NULL;
}

/* Resolve exactly one captured binding for a derived member through the shared
 * canonical-name predicate. Null covers absence and ambiguity. */
static const Eu4Uniform *uniform_named(const Eu4DrawOperation *draw,
                                       const Eu4MetalUniform *member) {
    const Eu4Uniform *found = NULL;
    size_t count = 0;
    for (size_t i = 0; i < draw->uniform_count; i++) {
        if (!eu4_uniform_name_matches(draw->uniforms[i].name, member->name,
                                      member->array_length > 0)) {
            continue;
        }
        found = &draw->uniforms[i];
        count += 1;
    }
    return count == 1 ? found : NULL;
}

/* A texture resource with no uploaded levels is a render target's storage. */
static int32_t target_backing_texture(const Eu4Workload *workload,
                                      uint32_t texture_index) {
    if (texture_index >= workload->texture_count) return -1;
    if (workload->textures[texture_index].level_count != 0) return -1;
    for (uint32_t i = 0; i < workload->target_count; i++) {
        if (workload->targets[i].color_texture == (int32_t)texture_index) {
            return (int32_t)i;
        }
    }
    return -1;
}

static bool all_color_channels_writable(const Eu4State *state) {
    for (int i = 0; i < 4; i++) {
        if (!state->color_mask[i]) return false;
    }
    return true;
}

/* Conservative scissor admission shared by draws and recorded clears. A
 * zero-area rectangle is a no-op; a negative extent is invalid; a positive
 * rectangle outside the target is refused rather than converted unsigned. */
static Eu4Status check_scissor_rectangle(const int32_t box[4],
                                         const Eu4Target *target, char *reason,
                                         size_t reason_size) {
    if (box[0] < 0 || box[1] < 0 || box[2] < 0 || box[3] < 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured scissor rectangle has a negative origin or extent");
    }
    if (box[2] == 0 || box[3] == 0) return EU4_OK;
    if ((uint64_t)box[0] + (uint64_t)box[2] > target->width ||
        (uint64_t)box[1] + (uint64_t)box[3] > target->height) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured scissor rectangle is outside the target");
    }
    return EU4_OK;
}

/* Backend admission for one draw's captured state. Common structural
 * validation already ran; these are capability limits only. */
static Eu4Status check_supported_state(const Eu4DrawOperation *draw,
                                       const Eu4Target *target, bool reconstructed,
                                       char *reason, size_t reason_size) {
    const Eu4State *state = &draw->state;
    /* A translated program may not interpret unobserved GL-only state as an
       established default. The identity-bound reconstructed Sprite program
       keeps its separately qualified contract. */
    if (state->gl_captured == false && reconstructed == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a translated program requires captured GL render state");
    }
    if ((state->depth_test || state->stencil_test) && !state->gl_captured) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "depth and stencil state require captured GL render state");
    }
    if (state->depth_test && !target->depth_bits) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "depth testing requires a depth attachment");
    }
    if (state->stencil_test && !target->stencil_bits) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "stencil testing requires a stencil attachment");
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
       non-representable fragment values. Target admission restricts every
       execution to the same 8-bit RGBA8, single-sample, non-sRGB domain, so
       the assumption cannot broaden with another attachment format. */
    /* The recorded cull assumption is scoped to the manually reconstructed
       program that was independently qualified. A translated program inherits
       nothing from it. */
    if (state->cull) {
        if (reconstructed) {
            /* The reconstructed Sprite program keeps its separately qualified
               contract: culling is rendered disabled only for the recorded
               assumption, and otherwise refused. */
            if (!state->cull_effect_unobserved) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "culling is not reconstructed for the Sprite program");
            }
        } else {
            /* A translated program ignores the reconstructed Sprite's scoped
               assumption and executes the captured mode or refuses. */
            if (!state->gl_captured) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "culling requires captured GL render state");
            }
            MTLCullMode ignored = MTLCullModeNone;
            if (!cull_mode(state->cull_mode, &ignored)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the Metal pipeline does not implement this "
                                  "cull face");
            }
            MTLWinding winding = MTLWindingClockwise;
            if (!front_face(state->front_face, &winding)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the captured front-face winding has no Metal equivalent");
            }
        }
    }
    if (state->gl_captured) {
        if (state->depth_test) {
            MTLCompareFunction ignored = MTLCompareFunctionAlways;
            if (!compare_function(state->depth_func, &ignored)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the captured depth function has no Metal equivalent");
            }
        }
        if (state->stencil_test) {
            MTLCompareFunction ignored = MTLCompareFunctionAlways;
            MTLStencilOperation operation = MTLStencilOperationKeep;
            if (!compare_function(state->stencil_func, &ignored) ||
                !stencil_operation(state->stencil_fail, &operation) ||
                !stencil_operation(state->stencil_zfail, &operation) ||
                !stencil_operation(state->stencil_zpass, &operation)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the captured stencil state has no Metal equivalent");
            }
        }
    }
    if (state->blend) {
        MTLBlendFactor factor = MTLBlendFactorOne;
        MTLBlendOperation equation = MTLBlendOperationAdd;
        if (!blend_factor(state->blend_src_rgb, &factor) ||
            !blend_factor(state->blend_dst_rgb, &factor) ||
            !blend_factor(state->blend_src_alpha, &factor) ||
            !blend_factor(state->blend_dst_alpha, &factor) ||
            !blend_operation(state->blend_eq_rgb, &equation) ||
            !blend_operation(state->blend_eq_alpha, &equation)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured blend state has no Metal equivalent");
        }
    }
    if (state->scissor) {
        Eu4Status status = check_scissor_rectangle(state->scissor_box, target,
                                                   reason, reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

/* Backend admission for one target descriptor. */
static Eu4Status check_target_supported(const Eu4Target *target, size_t index,
                                        char *reason, size_t reason_size) {
    if (target->samples != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu is not a single-sample target", index);
    }
    if (target->srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement sRGB targets");
    }
    if (target->internal_format != GL_FORMAT_RGBA8) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu internal format 0x%x is not reconstructed",
                          index, target->internal_format);
    }
    for (int i = 0; i < 4; i++) {
        if (target->color_bits[i] != 8) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend reconstructs 8-bit colour targets only");
        }
    }
    if (target->initialization == EU4_ATTACHMENT_EXISTING) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu is an existing attachment, which is not "
                          "reconstructed; seed or clear it explicitly", index);
    }
    if (target->initialization == EU4_ATTACHMENT_SEED) {
        if (target->initial_layout != EU4_LAYOUT_BGRA8 &&
            target->initial_layout != EU4_LAYOUT_RGBA8) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend uploads RGBA8 and BGRA8 seed images only");
        }
        if (target->initial_color.data == NULL ||
            target->initial_color.size !=
                (size_t)target->width * target->height * 4u) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "target %zu seed image has the wrong extent", index);
        }
    }
    /* Metal stores the admitted depth attachment as Depth32Float. A 24-bit
       fixed-point declaration is not mapped onto that representation. */
    if (target->depth_bits != 0 && target->depth_bits != 32) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu declares an unsupported depth precision", index);
    }
    if (target->stencil_bits != 0 && target->stencil_bits != 8) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu declares an unsupported stencil precision", index);
    }
    return EU4_OK;
}

static Eu4Status validate_program_metadata(const Eu4MetalProgram *program,
                                           char *reason, size_t reason_size);
static Eu4Status check_clear_supported(const Eu4Workload *workload,
                                       const Eu4Clear *clear, char *reason,
                                       size_t reason_size);

/* The executable program this workload entry runs, whichever way it was
 * obtained. The Sprite contract and a translated program differ only in data. */
static Eu4Status resolve_program(const Eu4Program *source,
                                 const Eu4MetalProgram *supplied,
                                 const Eu4MetalProgram **program,
                                 bool *reconstructed, char *reason,
                                 size_t reason_size) {
    *reconstructed = supplied == NULL;
    *program = *reconstructed ? &kSpriteProgram : supplied;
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
    return *reconstructed ? EU4_OK : validate_program_metadata(*program, reason,
                                                               reason_size);
}

/* Reject a program description that could not be executed, before any GPU
 * resource exists. The native backend independently admits the typed
 * description; it never trusts the translator's metadata. */
static Eu4Status validate_program_metadata(const Eu4MetalProgram *program,
                                           char *reason, size_t reason_size) {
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
        program->uniform_binding != kUniformBinding) {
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

/* The program and one draw operation must describe the same executable
 * interface. */
static Eu4Status check_program_workload(const Eu4Workload *workload,
                                        const Eu4DrawOperation *draw,
                                        const Eu4Program *source,
                                        const Eu4MetalProgram *program,
                                        bool reconstructed, char *reason,
                                        size_t reason_size) {
    const Eu4Status mismatch =
        reconstructed ? EU4_UNSUPPORTED : EU4_INVALID_INPUT;
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->enabled == false) continue;
        if (item->integer) {
            return set_reason(reason, reason_size, mismatch,
                              "integer vertex attributes are not reconstructed");
        }
        if (item->divisor != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "instance-rate vertex attributes are not reconstructed");
        }
        if (item->gl_type != 0x1406u && item->normalized) {
            return set_reason(reason, reason_size, mismatch,
                              "normalized integer vertex attributes are not "
                              "reconstructed");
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
        const Eu4Attribute *attribute = enabled_attribute(draw, location);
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
        if (source->constant_count == 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the program consumes a constant block, but the "
                              "workload supplies none");
        }
        if (source->constant_count != 1) {
            return set_reason(reason, reason_size, mismatch,
                              "the program reads exactly one constant binding");
        }
        const Eu4ConstantBinding *constants = &source->constants[0];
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
    } else if (source->constant_count != 0) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes no constant block, but the "
                          "workload supplies one");
    }
    if (draw->uniform_count != program->uniform_count) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes %zu uniform bindings, but the "
                          "draw supplies %zu", program->uniform_count,
                          draw->uniform_count);
    }
    for (size_t i = 0; i < program->uniform_count; i++) {
        const Eu4MetalUniform *member = &program->uniforms[i];
        const Eu4Uniform *uniform = uniform_named(draw, member);
        if (uniform == NULL) {
            return set_reason(reason, reason_size, mismatch,
                              "the program requires exactly one captured "
                              "uniform %s", member->name);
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
    }
    size_t required_samplers = 0;
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (program->samplers[unit].name[0] != 0) required_samplers++;
    }
    if (draw->sampler_count != required_samplers ||
        draw->texture_binding_count != required_samplers) {
        return set_reason(reason, reason_size, mismatch,
                          "the program consumes %zu sampler bindings, but the "
                          "draw supplies %zu samplers and %zu textures",
                          required_samplers, draw->sampler_count,
                          draw->texture_binding_count);
    }
    for (size_t i = 0; i < draw->sampler_count; i++) {
        const Eu4SamplerBinding *sampler = &draw->samplers[i];
        if (sampler->unit > EU4_METAL_MAX_SAMPLER_INDEX ||
            strcmp(program->samplers[sampler->unit].name, sampler->name) != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the draw's sampler %s on unit %u is not "
                              "consumed by the program", sampler->name,
                              sampler->unit);
        }
    }
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *texture = &draw->texture_bindings[i];
        if (texture->unit > EU4_METAL_MAX_SAMPLER_INDEX ||
            program->samplers[texture->unit].name[0] == 0) {
            return set_reason(reason, reason_size, mismatch,
                              "the draw binds texture unit %u, which the "
                              "program does not sample", texture->unit);
        }
        if (reconstructed == false &&
            texture->sampler.gl_sampler_captured == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a translated sampled texture requires captured "
                              "GL sampler state");
        }
        const bool target_backed =
            target_backing_texture(workload, texture->texture_index) >= 0;
        if (program->samplers[texture->unit].flip_v != target_backed) {
            return set_reason(
                reason, reason_size, mismatch,
                target_backed
                    ? "the derived program does not reconcile the orientation of "
                      "the render-target texture bound on unit %u"
                    : "the derived program expects a render-target orientation, "
                      "but unit %u binds an uploaded texture",
                texture->unit);
        }
        if (reconstructed && target_backed) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the reconstructed Sprite program does not implement "
                              "render-target sampling on unit %u",
                              texture->unit);
        }
    }
    return EU4_OK;
}

static Eu4Status compile_source(id<MTLDevice> device, Eu4Bytes source,
                                const char *stage, id<MTLLibrary> __strong *out,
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
                                  const char *stage, id<MTLFunction> __strong *out,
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

/* Compile one program's Metal functions through one path. When both stages
 * live in the same source, that source is compiled once. */
static Eu4Status compile_functions(id<MTLDevice> device,
                                   const Eu4MetalProgram *program,
                                   id<MTLFunction> __strong *vertex,
                                   id<MTLFunction> __strong *fragment, char *reason,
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

static MTLDataType float_attribute_type(uint8_t components) {
    switch (components) {
        case 1: return MTLDataTypeFloat;
        case 2: return MTLDataTypeFloat2;
        case 3: return MTLDataTypeFloat3;
        default: return MTLDataTypeFloat4;
    }
}

/* Every active vertex input must be a declared float attribute of the admitted
   width at its captured location. */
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

/* MTLDataTypeFloat..MTLDataTypeFloat4 are the consecutive scalar widths. */
static uint32_t float_data_type_components(MTLDataType type) {
    uint32_t components = (uint32_t)type - (uint32_t)MTLDataTypeFloat + 1;
    return components <= 4 ? components : 0;
}

/* Admit a hole only as the toolchain's byte-array padding. */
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

/* Require the explicit buffer argument to match the admitted uniform layout. */
static Eu4Status admit_uniform_argument(id<MTLBinding> binding,
                                        const Eu4MetalProgram *program,
                                        uint32_t stage, size_t extent,
                                        bool *seen, char *reason,
                                        size_t reason_size) {
    *seen = false;
    id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
    if (program->uniform_count == 0 || binding.index != kUniformBinding ||
        extent == 0 || binding.access != MTLBindingAccessReadOnly ||
        buffer.bufferDataSize == 0 || buffer.bufferDataSize > extent) {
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

static Eu4Status admit_buffer_argument(id<MTLBinding> binding,
                                       const Eu4MetalProgramState *program,
                                       uint32_t stage, bool *seen,
                                       char *reason, size_t reason_size) {
    *seen = false;
    if (program->reconstructed) {
        id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
        if (!binding.isArgument || binding.index !=
                                       program->description->constants_binding ||
            program->constants == nil ||
            buffer.bufferDataSize > program->constants.length) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled function declares an unsupported "
                              "explicit buffer argument");
        }
        return EU4_OK;
    }
    return admit_uniform_argument(binding, program->description, stage,
                                  program->uniform_extent, seen, reason,
                                  reason_size);
}

static bool layout_key_prepared(const Eu4MetalPipelineKey &key,
                                NSUInteger binding) {
    for (const Eu4MetalLayoutKey &layout : key.layouts) {
        if (layout.binding == binding) return true;
    }
    return false;
}

static Eu4Status check_reflection(MTLRenderPipelineReflection *reflection,
                                  const Eu4MetalProgramState *program,
                                  const Eu4MetalPipelineKey &key,
                                  char *reason, size_t reason_size) {
    if (reflection == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal pipeline produced no reflection");
    }
    const Eu4MetalProgram *description = program->description;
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
                binding, program, EU4_STAGE_VERTEX, &uniform_seen[0], reason,
                reason_size);
            if (status != EU4_OK) return status;
        } else if (!layout_key_prepared(key, binding.index)) {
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
                    binding, program, EU4_STAGE_FRAGMENT, &uniform_seen[1],
                    reason, reason_size);
                if (status != EU4_OK) return status;
                break;
            }
            case MTLBindingTypeTexture: {
                id<MTLTextureBinding> texture = (id<MTLTextureBinding>)binding;
                if (binding.index > EU4_METAL_MAX_SAMPLER_INDEX ||
                    description->samplers[binding.index].name[0] == 0 ||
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
                    description->samplers[binding.index].name[0] == 0 ||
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
    if (program->reconstructed) return EU4_OK;
    if ((program->uniform_stages & EU4_STAGE_VERTEX) && !uniform_seen[0]) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "missing required vertex uniform block");
    }
    if ((program->uniform_stages & EU4_STAGE_FRAGMENT) && !uniform_seen[1]) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "missing required fragment uniform block");
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (description->samplers[unit].name[0] == 0) continue;
        if (texture_seen[unit] == false || sampler_seen[unit] == false) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled fragment function does not consume "
                              "sampler %s on unit %u",
                              description->samplers[unit].name, unit);
        }
    }
    return EU4_OK;
}


/* ------------------------------------------------------------------------- */
/* Persistent resource preparation                                            */

static Eu4Status prepare_buffers(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    resources->buffers.resize(workload->buffer_count);
    for (size_t i = 0; i < workload->buffer_count; i++) {
        const Eu4Bytes bytes = workload->buffers[i].bytes;
        if (bytes.size == 0) continue;
        if (bytes.size > resources->device.maxBufferLength) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "buffer %zu exceeds the device limit", i);
        }
        resources->buffers[i].buffer =
            [resources->device newBufferWithBytes:bytes.data
                                           length:bytes.size
                                          options:MTLResourceStorageModeShared];
        if (resources->buffers[i].buffer == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "buffer %zu could not be created", i);
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_targets(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t target_count =
        workload->operations != NULL ? workload->target_count : 1;
    resources->targets.resize(target_count);
    resources->textures.resize(workload->texture_count);
    for (size_t i = 0; i < target_count; i++) {
        const Eu4Target *definition = eu4_workload_target(workload, (uint32_t)i);
        Eu4MetalTargetEntry &target = resources->targets[i];
        MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
            texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                         width:definition->width
                                        height:definition->height
                                     mipmapped:NO];
        descriptor.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        descriptor.storageMode = MTLStorageModeShared;
        target.color = [resources->device newTextureWithDescriptor:descriptor];
        if (target.color == nil) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu has no shared-storage colour texture", i);
        }
        target.color_format = MTLPixelFormatBGRA8Unorm;
        if (definition->color_texture >= 0) {
            const size_t texture = (size_t)definition->color_texture;
            resources->textures[texture].texture = target.color;
            resources->textures[texture].owner_target = (int32_t)i;
        }
        if (definition->initialization == EU4_ATTACHMENT_SEED &&
            upload_target_image(target.color, definition) == NO) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "target %zu seed image could not be uploaded", i);
        }
        const bool depth = definition->depth_bits > 0;
        const bool stencil = definition->stencil_bits > 0;
        target.depth_present = depth;
        target.stencil_present = stencil;
        if (depth && stencil) {
            MTLTextureDescriptor *combined = [MTLTextureDescriptor
                texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8
                                             width:definition->width
                                            height:definition->height
                                         mipmapped:NO];
            combined.usage = MTLTextureUsageRenderTarget;
            combined.storageMode = MTLStorageModePrivate;
            target.depth = [resources->device newTextureWithDescriptor:combined];
            target.stencil = target.depth;
            target.depth_format = MTLPixelFormatDepth32Float_Stencil8;
            target.stencil_format = MTLPixelFormatDepth32Float_Stencil8;
        } else if (depth) {
            MTLTextureDescriptor *depth_descriptor = [MTLTextureDescriptor
                texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float
                                             width:definition->width
                                            height:definition->height
                                         mipmapped:NO];
            depth_descriptor.usage = MTLTextureUsageRenderTarget;
            depth_descriptor.storageMode = MTLStorageModePrivate;
            target.depth = [resources->device newTextureWithDescriptor:depth_descriptor];
            target.depth_format = MTLPixelFormatDepth32Float;
        } else if (stencil) {
            MTLTextureDescriptor *stencil_descriptor = [MTLTextureDescriptor
                texture2DDescriptorWithPixelFormat:MTLPixelFormatStencil8
                                             width:definition->width
                                            height:definition->height
                                         mipmapped:NO];
            stencil_descriptor.usage = MTLTextureUsageRenderTarget;
            stencil_descriptor.storageMode = MTLStorageModePrivate;
            target.stencil = [resources->device newTextureWithDescriptor:stencil_descriptor];
            target.stencil_format = MTLPixelFormatStencil8;
        }
        if ((depth && target.depth == nil) || (stencil && target.stencil == nil)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu has no supported depth/stencil storage", i);
        }
    }
    return EU4_OK;
}

static const Eu4TextureLevel *declared_level(const Eu4Texture *texture,
                                             int32_t level) {
    for (size_t i = 0; i < texture->level_count; i++) {
        if (texture->levels[i].level == (uint32_t)level) return &texture->levels[i];
    }
    return NULL;
}

static bool texture_level_compatible(const Eu4TextureLevel *base,
                                     const Eu4TextureLevel *level,
                                     int32_t offset) {
    if (level->internal_format != base->internal_format) return false;
    uint32_t width = base->width >> offset;
    uint32_t height = base->height >> offset;
    if (width == 0) width = 1;
    if (height == 0) height = 1;
    return level->width == width && level->height == height;
}

/* The deepest mip level a sampler can actually select, and the exact declared
 * chain required to serve it. Levels retain their canonical absolute indices;
 * the native texture shifts base level to native level zero. */
static Eu4Status required_mip_depth(const Eu4Texture *texture, size_t index,
                                    const Eu4SamplerState *sampler, int32_t *out,
                                    char *reason, size_t reason_size) {
    const int32_t base = texture->base_level;
    if (base < 0 || texture->max_level < base) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "texture %zu has an invalid level range", index);
    }
    const bool mipmapped = mipmapped_filter(sampler->min_filter);
    if (texture->level_count == 0) {
        if (base != 0 || texture->max_level != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu target storage requires levels 0..0", index);
        }
        if (mipmapped) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu target storage has no mip chain", index);
        }
        *out = 0;
        return EU4_OK;
    }
    const Eu4TextureLevel *base_level = declared_level(texture, base);
    if (base_level == NULL) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "texture %zu has no declared base level", index);
    }
    uint32_t maximum = base_level->width > base_level->height
                           ? base_level->width : base_level->height;
    int32_t deepest = 0;
    while ((maximum >> (deepest + 1)) != 0) deepest++;
    int32_t required = 0;
    if (mipmapped) {
        int32_t available = texture->max_level - base;
        required = deepest < available ? deepest : available;
    }
    for (int32_t offset = 0; offset <= required; offset++) {
        const Eu4TextureLevel *level = declared_level(texture, base + offset);
        if (level == NULL) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu is missing required mip level %d", index,
                              (int)(base + offset));
        }
        if (!texture_level_compatible(base_level, level, offset)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu mip level %d disagrees with its base",
                              index, (int)(base + offset));
        }
    }
    *out = required;
    return EU4_OK;
}

static Eu4Status texture_pixel_format(const Eu4TextureLevel *level,
                                      MTLPixelFormat *format, char *reason,
                                      size_t reason_size) {
    if (level->compressed) {
        if (level->internal_format != GL_FORMAT_BC3) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "compressed texture format 0x%x is not reconstructed",
                              level->internal_format);
        }
        *format = MTLPixelFormatBC3_RGBA;
        return EU4_OK;
    }
    switch (level->internal_format) {
        case GL_FORMAT_RGBA8:
            if (level->layout == EU4_LAYOUT_BGRA8) {
                *format = MTLPixelFormatBGRA8Unorm;
            } else if (level->layout == EU4_LAYOUT_RGBA8) {
                *format = MTLPixelFormatRGBA8Unorm;
            } else {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "RGBA8 texture declares an unsupported layout");
            }
            return EU4_OK;
        case GL_FORMAT_RGBA16F:
            if (level->layout != EU4_LAYOUT_RGBA16F) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "RGBA16F texture declares a non-16F layout");
            }
            *format = MTLPixelFormatRGBA16Float;
            return EU4_OK;
        default:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "sampled texture internal format 0x%x is not reconstructed",
                              level->internal_format);
    }
}

/* One persistent native texture per canonical texture resource. A target-backed
 * resource is the target's own colour texture, never a copied snapshot. */
static Eu4Status prepare_textures(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    /* The maximum chain any referencing sampler can select. */
    std::vector<int32_t> depths(workload->texture_count, 0);
    for (size_t i = 0; i < eu4_workload_operation_count(workload); i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation.value.draw;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            const Eu4TextureBinding *binding = &draw->texture_bindings[j];
            if (binding->texture_index >= workload->texture_count) continue;
            int32_t depth = 0;
            Eu4Status status = required_mip_depth(
                &workload->textures[binding->texture_index],
                binding->texture_index, &binding->sampler, &depth, reason,
                reason_size);
            if (status != EU4_OK) return status;
            if (depth > depths[binding->texture_index]) {
                depths[binding->texture_index] = depth;
            }
        }
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        if (texture->level_count == 0) {
            if (resources->textures[i].texture == nil ||
                resources->textures[i].owner_target < 0) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "texture %zu has no levels and no owning target", i);
            }
            continue;
        }
        const int32_t base = texture->base_level;
        const Eu4TextureLevel *base_level = declared_level(texture, base);
        if (base_level == NULL) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu has no declared base level", i);
        }
        MTLPixelFormat format = MTLPixelFormatInvalid;
        Eu4Status status = texture_pixel_format(base_level, &format, reason,
                                                reason_size);
        if (status != EU4_OK) return status;
        if (format == MTLPixelFormatBC3_RGBA &&
            resources->device.supportsBCTextureCompression == NO) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal device does not support BC3 textures");
        }
        const int32_t depth = depths[i];
        MTLTextureDescriptor *descriptor = [[MTLTextureDescriptor alloc] init];
        descriptor.textureType = MTLTextureType2D;
        descriptor.pixelFormat = format;
        descriptor.width = base_level->width;
        descriptor.height = base_level->height;
        descriptor.depth = 1;
        descriptor.mipmapLevelCount = (NSUInteger)(depth + 1);
        descriptor.arrayLength = 1;
        descriptor.sampleCount = 1;
        descriptor.usage = MTLTextureUsageShaderRead;
        descriptor.storageMode = MTLStorageModeShared;
        __strong id<MTLTexture> prepared =
            [resources->device newTextureWithDescriptor:descriptor];
        if (prepared == nil) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "sampled texture %zu exceeds the device limits", i);
        }
        for (int32_t offset = 0; offset <= depth; offset++) {
            const Eu4TextureLevel *level = declared_level(texture, base + offset);
            if (level == NULL) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu is missing required mip level %d", i,
                                  (int)(base + offset));
            }
            MTLPixelFormat level_format = MTLPixelFormatInvalid;
            Eu4Status level_status = texture_pixel_format(level, &level_format,
                                                          reason, reason_size);
            if (level_status != EU4_OK) return level_status;
            if (level_format != format) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu mip level %d changes its native "
                                  "pixel representation", i, (int)level->level);
            }
            if (level->compressed &&
                (level->width % 4u != 0 || level->height % 4u != 0)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "BC3 texture %zu has a non-block-aligned level", i);
            }
            uint32_t tight_row = 0;
            uint64_t payload = 0;
            if (!eu4_gfx_texture_extent(level->internal_format, level->width,
                                        level->height, &tight_row, &payload) ||
                level->data.size < payload || level->row_stride < tight_row) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu level %d has an unrepresentable extent",
                                  i, (int)level->level);
            }
            if (level->data.size != 0) {
                [prepared replaceRegion:MTLRegionMake2D(0, 0, level->width,
                                                        level->height)
                            mipmapLevel:(NSUInteger)offset
                              withBytes:level->data.data
                            bytesPerRow:level->row_stride];
            }
        }
        resources->textures[i].texture = prepared;
    }
    return EU4_OK;
}

/* Compile each used program once. The executable interface is fixed for the
 * lifetime of the prepared workload. */
static Eu4Status prepare_programs(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t program_count =
        workload->operations != NULL ? workload->program_count : 1;
    std::vector<bool> used(program_count, false);
    for (size_t i = 0; i < eu4_workload_operation_count(workload); i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind != EU4_OP_DRAW) continue;
        if (operation.value.draw.program >= program_count) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a draw references a program outside the table");
        }
        used[operation.value.draw.program] = true;
    }
    for (size_t i = 0; i < program_count; i++) {
        Eu4MetalProgramState &state = resources->programs[i];
        if (!used[i] || state.description == nullptr) continue;
        const Eu4MetalProgram *description = state.description;
        Eu4Status status = compile_functions(resources->device, description,
                                             &state.vertex, &state.fragment,
                                             reason, reason_size);
        if (status != EU4_OK) return status;
        status = check_vertex_attributes(state.vertex, description, reason,
                                         reason_size);
        if (status != EU4_OK) return status;
        for (size_t j = 0; j < description->uniform_count; j++) {
            state.uniform_stages |= description->uniforms[j].stages;
        }
        if (description->uniform_count > 0) {
            const Eu4MetalUniform *last =
                &description->uniforms[description->uniform_count - 1];
            state.uniform_extent =
                (size_t)((uint64_t)last->offset + uniform_member_extent(last));
        }
        if (description->constants_binding != EU4_METAL_NO_BINDING) {
            const Eu4Program *source = eu4_workload_program(workload, (uint32_t)i);
            const Eu4ConstantBinding *constants = &source->constants[0];
            state.constants =
                [resources->device newBufferWithBytes:constants->data.data
                                               length:description->constants_consumed
                                              options:MTLResourceStorageModeShared];
            if (state.constants == nil) {
                return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                  "the constant buffer could not be created");
            }
        }
    }
    return EU4_OK;
}

/* A persistent, immutable ordinary-uniform block for one draw. Small blocks
 * use encoder-owned copied bytes at execution; larger ones are prepared here
 * so every encoded draw observes its own values. */
static Eu4Status pack_uniforms(Eu4MetalResources *resources,
                               const Eu4DrawOperation *draw,
                               const Eu4MetalProgram *program,
                               Eu4MetalDrawRecord *record, char *reason,
                               size_t reason_size) {
    if (program->uniform_count == 0) return EU4_OK;
    const Eu4MetalUniform *last = &program->uniforms[program->uniform_count - 1];
    const size_t extent =
        (size_t)((uint64_t)last->offset + uniform_member_extent(last));
    NSMutableData *data = [NSMutableData dataWithLength:extent];
    if (data == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory for the uniform block");
    }
    uint8_t *bytes = (uint8_t *)data.mutableBytes;
    memset(bytes, 0, extent);
    for (size_t i = 0; i < program->uniform_count; i++) {
        const Eu4MetalUniform *member = &program->uniforms[i];
        const Eu4Uniform *uniform = uniform_named(draw, member);
        if (uniform == NULL) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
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
    record->uniform_data = data;
    record->uniform_size = extent;
    if (extent > kInlineUniformLimit) {
        if (extent > resources->device.maxBufferLength) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the derived uniform buffer exceeds the device limit");
        }
        record->uniform_buffer =
            [resources->device newBufferWithBytes:bytes
                                           length:extent
                                          options:MTLResourceStorageModeShared];
        if (record->uniform_buffer == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the derived uniform buffer could not be created");
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_sampler_slot(Eu4MetalResources *resources,
                                      const Eu4TextureBinding *binding,
                                      bool require_captured,
                                      Eu4MetalSamplerSlot *slot, char *reason,
                                      size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    if (binding->texture_index >= workload->texture_count) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a texture binding references a missing texture");
    }
    slot->texture = resources->textures[binding->texture_index].texture;
    if (slot->texture == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "a sampled texture was not prepared");
    }
    const Eu4SamplerState *state = &binding->sampler;
    if (require_captured && state->gl_sampler_captured == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a sampled texture does not carry captured GL sampler state");
    }
    if (state->compare_mode != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "comparison sampling is not reconstructed");
    }
    if (require_captured &&
        (state->min_lod != -1000.0f || state->max_lod != 1000.0f ||
         state->lod_bias != 0.0f || state->anisotropy > 1.0f)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampling state has no Metal equivalent");
    }
    MTLSamplerMinMagFilter min_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerMinMagFilter mag_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerMipFilter mip_filter = MTLSamplerMipFilterNotMipmapped;
    if (!sampler_filters(state->min_filter, state->mag_filter, &min_filter,
                         &mag_filter, &mip_filter)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampling filter has no Metal equivalent");
    }
    MTLSamplerAddressMode wrap_s = MTLSamplerAddressModeClampToEdge;
    MTLSamplerAddressMode wrap_t = MTLSamplerAddressModeClampToEdge;
    if (!address_mode(state->wrap_s, &wrap_s) ||
        !address_mode(state->wrap_t, &wrap_t)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured address mode has no Metal equivalent");
    }
    int32_t required = 0;
    Eu4Status status = required_mip_depth(
        &workload->textures[binding->texture_index], binding->texture_index,
        state, &required, reason, reason_size);
    if (status != EU4_OK) return status;
    MTLSamplerDescriptor *descriptor = [[MTLSamplerDescriptor alloc] init];
    descriptor.minFilter = min_filter;
    descriptor.magFilter = mag_filter;
    descriptor.mipFilter = mip_filter;
    descriptor.sAddressMode = wrap_s;
    descriptor.tAddressMode = wrap_t;
    /* Canonical levels shift base level to native level zero. */
    descriptor.lodMinClamp = 0.0f;
    descriptor.lodMaxClamp = (float)required;
    slot->sampler = [resources->device newSamplerStateWithDescriptor:descriptor];
    if (slot->sampler == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the sampler state could not be created");
    }
    return EU4_OK;
}

static Eu4Status ensure_clear_pipeline(Eu4MetalResources *resources,
                                       MTLPixelFormat format,
                                       MTLColorWriteMask mask, uint32_t *out,
                                       char *reason, size_t reason_size) {
    for (size_t i = 0; i < resources->clear_pipelines.size(); i++) {
        const Eu4MetalClearPipelineEntry &entry = resources->clear_pipelines[i];
        if (entry.format == format && entry.mask == mask) {
            *out = (uint32_t)i;
            return EU4_OK;
        }
    }
    MTLRenderPipelineDescriptor *descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = resources->clear_vertex;
    descriptor.fragmentFunction = resources->clear_fragment;
    descriptor.rasterSampleCount = 1;
    descriptor.colorAttachments[0].pixelFormat = format;
    descriptor.colorAttachments[0].blendingEnabled = NO;
    descriptor.colorAttachments[0].writeMask = mask;
    NSError *error = nil;
    id<MTLRenderPipelineState> prepared =
        [resources->device newRenderPipelineStateWithDescriptor:descriptor
                                                         error:&error];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the clear pipeline could not be created: %s",
                          error.localizedDescription.UTF8String);
    }
    Eu4MetalClearPipelineEntry entry;
    entry.format = format;
    entry.mask = mask;
    entry.state = prepared;
    resources->clear_pipelines.push_back(entry);
    *out = (uint32_t)(resources->clear_pipelines.size() - 1);
    return EU4_OK;
}

/* Assign compact Metal vertex-buffer slots for one draw. Binding indices are
 * local to the resources simultaneously bound to this draw, not global to the
 * workload. The same (canonical buffer, stride) pair shares one slot. */
static Eu4Status assign_vertex_bindings(const Eu4MetalProgram *program,
                                        const Eu4DrawOperation *draw,
                                        std::vector<uint32_t> *attribute_bindings,
                                        std::vector<Eu4MetalVertexBinding> *bindings,
                                        char *reason, size_t reason_size) {
    attribute_bindings->assign(draw->attribute_count, EU4_METAL_NO_BINDING);
    std::vector<size_t> order;
    for (size_t i = 0; i < draw->attribute_count; i++) {
        if (draw->attributes[i].enabled) order.push_back(i);
    }
    std::sort(order.begin(), order.end(), [&](size_t a, size_t b) {
        return draw->attributes[a].location < draw->attributes[b].location;
    });
    bool reserved[EU4_METAL_MAX_BUFFER_INDEX + 1] = {false};
    if (program->constants_binding != EU4_METAL_NO_BINDING &&
        program->constants_binding <= EU4_METAL_MAX_BUFFER_INDEX) {
        reserved[program->constants_binding] = true;
    }
    if (program->uniform_count > 0) reserved[kUniformBinding] = true;
    /* The inactive-uniform block is external and never bound, but it must not
       be reused by a vertex fetch. */
    reserved[29] = true;
    uint32_t next_binding = 0;
    for (size_t index : order) {
        const Eu4Attribute *item = &draw->attributes[index];
        uint32_t slot = EU4_METAL_NO_BINDING;
        for (const Eu4MetalVertexBinding &existing : *bindings) {
            if (existing.buffer_index == item->buffer_index &&
                existing.stride == item->stride) {
                slot = existing.binding;
                break;
            }
        }
        if (slot == EU4_METAL_NO_BINDING) {
            while (next_binding <= EU4_METAL_MAX_BUFFER_INDEX &&
                   reserved[next_binding]) {
                next_binding++;
            }
            if (next_binding > EU4_METAL_MAX_BUFFER_INDEX) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "no Metal vertex-buffer index remains for this draw");
            }
            slot = next_binding++;
            bindings->push_back({slot, item->buffer_index, item->stride});
        }
        (*attribute_bindings)[index] = slot;
    }
    return EU4_OK;
}

/* Normalized pipeline configuration for one draw. */
static void draw_pipeline_key(const Eu4Workload *workload,
                              const Eu4DrawOperation *draw,
                              const Eu4MetalResources *resources,
                              const std::vector<uint32_t> &attribute_bindings,
                              Eu4MetalPipelineKey *key) {
    const Eu4MetalTargetEntry &target_entry = resources->targets[draw->target];
    key->program = draw->program;
    key->color_format = (uint32_t)target_entry.color_format;
    key->depth_format = target_entry.depth_present
                            ? (uint32_t)target_entry.depth_format : 0;
    key->stencil_format = target_entry.stencil_present
                              ? (uint32_t)target_entry.stencil_format : 0;
    const Eu4State *state = &draw->state;
    key->blend = state->blend;
    if (state->blend) {
        key->src_rgb = state->blend_src_rgb;
        key->dst_rgb = state->blend_dst_rgb;
        key->src_alpha = state->blend_src_alpha;
        key->dst_alpha = state->blend_dst_alpha;
        key->eq_rgb = state->blend_eq_rgb;
        key->eq_alpha = state->blend_eq_alpha;
    }
    key->color_mask = (uint32_t)eu4_gfx_color_write_mask(state->color_mask);
    key->depth_test = state->depth_test;
    key->depth_write = state->depth_test && state->depth_write;
    key->depth_func = state->depth_test ? state->depth_func : 0;
    key->stencil_test = state->stencil_test;
    if (state->stencil_test) {
        key->stencil_func = state->stencil_func;
        key->stencil_fail = state->stencil_fail;
        key->stencil_zfail = state->stencil_zfail;
        key->stencil_zpass = state->stencil_zpass;
        key->stencil_value_mask = state->stencil_value_mask & 0xFFu;
        key->stencil_write_mask = state->stencil_write_mask & 0xFFu;
    }
    key->attributes.clear();
    key->layouts.clear();
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->enabled == false) continue;
        const uint32_t binding = attribute_bindings[i];
        if (binding == EU4_METAL_NO_BINDING) continue;
        key->attributes.push_back({item->location, item->components,
                                   item->gl_type, (uint32_t)item->offset,
                                   binding});
        bool seen = false;
        for (const Eu4MetalLayoutKey &existing : key->layouts) {
            if (existing.binding == binding) {
                seen = true;
                break;
            }
        }
        if (!seen) {
            key->layouts.push_back({binding, (uint32_t)item->stride});
        }
    }
    std::sort(key->attributes.begin(), key->attributes.end(),
              [](const Eu4MetalVertexAttributeKey &a,
                 const Eu4MetalVertexAttributeKey &b) {
                  return a.location < b.location;
              });
    std::sort(key->layouts.begin(), key->layouts.end(),
              [](const Eu4MetalLayoutKey &a, const Eu4MetalLayoutKey &b) {
                  return a.binding < b.binding;
              });
}

static Eu4Status prepare_pipeline(Eu4MetalResources *resources,
                                  const Eu4MetalPipelineKey &key,
                                  uint32_t *out, char *reason,
                                  size_t reason_size) {
    for (size_t i = 0; i < resources->pipelines.size(); i++) {
        if (resources->pipelines[i].key == key) {
            *out = (uint32_t)i;
            return EU4_OK;
        }
    }
    const Eu4MetalProgramState &program = resources->programs[key.program];
    MTLVertexDescriptor *vertex = [[MTLVertexDescriptor alloc] init];
    for (const Eu4MetalVertexAttributeKey &attribute : key.attributes) {
        const Eu4MetalProgram *description = program.description;
        if (attribute.location > EU4_METAL_MAX_BUFFER_INDEX) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a draw attribute is outside the Metal domain");
        }
        const uint8_t required =
            description->attributes[attribute.location].components;
        /* An enabled but inactive attribute is captured state, not an
           executable interface violation. */
        if (required != 0) {
            if (attribute.gl_type == 0x1402u) {
                if (attribute.components != 4 || required != 2) {
                    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                      "a translated program reads a four-component "
                                      "GL_SHORT attribute as float2 only");
                }
            } else if (required != attribute.components) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "a draw attribute does not match the executable interface");
            }
        }
        MTLVertexFormat format = vertex_format(attribute.gl_type,
                                               attribute.components);
        if ((int)format < 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute location %u has no Metal vertex format",
                              attribute.location);
        }
        vertex.attributes[attribute.location].format = format;
        vertex.attributes[attribute.location].offset = attribute.offset;
        vertex.attributes[attribute.location].bufferIndex = attribute.binding;
    }
    for (const Eu4MetalLayoutKey &layout : key.layouts) {
        vertex.layouts[layout.binding].stride = layout.stride;
        vertex.layouts[layout.binding].stepFunction =
            MTLVertexStepFunctionPerVertex;
    }
    MTLRenderPipelineDescriptor *descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = program.vertex;
    descriptor.fragmentFunction = program.fragment;
    descriptor.vertexDescriptor = vertex;
    descriptor.rasterSampleCount = 1;
    MTLRenderPipelineColorAttachmentDescriptor *attachment =
        descriptor.colorAttachments[0];
    attachment.pixelFormat = (MTLPixelFormat)key.color_format;
    attachment.blendingEnabled = key.blend ? YES : NO;
    attachment.writeMask = (MTLColorWriteMask)key.color_mask;
    MTLBlendFactor source_rgb = MTLBlendFactorOne;
    MTLBlendFactor destination_rgb = MTLBlendFactorZero;
    MTLBlendFactor source_alpha = MTLBlendFactorOne;
    MTLBlendFactor destination_alpha = MTLBlendFactorZero;
    MTLBlendOperation operation_rgb = MTLBlendOperationAdd;
    MTLBlendOperation operation_alpha = MTLBlendOperationAdd;
    if (key.blend) {
        if (!blend_factor(key.src_rgb, &source_rgb) ||
            !blend_factor(key.dst_rgb, &destination_rgb) ||
            !blend_factor(key.src_alpha, &source_alpha) ||
            !blend_factor(key.dst_alpha, &destination_alpha) ||
            !blend_operation(key.eq_rgb, &operation_rgb) ||
            !blend_operation(key.eq_alpha, &operation_alpha)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured blend state has no Metal equivalent");
        }
    }
    attachment.sourceRGBBlendFactor = source_rgb;
    attachment.destinationRGBBlendFactor = destination_rgb;
    attachment.sourceAlphaBlendFactor = source_alpha;
    attachment.destinationAlphaBlendFactor = destination_alpha;
    attachment.rgbBlendOperation = operation_rgb;
    attachment.alphaBlendOperation = operation_alpha;
    if (key.depth_format != 0) {
        descriptor.depthAttachmentPixelFormat = (MTLPixelFormat)key.depth_format;
    }
    if (key.stencil_format != 0) {
        descriptor.stencilAttachmentPixelFormat =
            (MTLPixelFormat)key.stencil_format;
    }
    NSError *error = nil;
    MTLRenderPipelineReflection *reflection = nil;
    id<MTLRenderPipelineState> prepared =
        [resources->device newRenderPipelineStateWithDescriptor:descriptor
                                                        options:MTLPipelineOptionBindingInfo
                                                     reflection:&reflection
                                                          error:&error];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal pipeline could not be created: %s",
                          error.localizedDescription.UTF8String);
    }
    Eu4Status status = check_reflection(reflection, &program, key, reason,
                                        reason_size);
    if (status != EU4_OK) return status;
    __strong id<MTLDepthStencilState> depth_stencil = nil;
    if (key.depth_format != 0 || key.stencil_format != 0) {
        MTLDepthStencilDescriptor *state = [[MTLDepthStencilDescriptor alloc] init];
        MTLCompareFunction depth_compare = MTLCompareFunctionAlways;
        if (key.depth_test && !compare_function(key.depth_func, &depth_compare)) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured depth function has no Metal equivalent");
        }
        state.depthCompareFunction = key.depth_test ? depth_compare
                                                    : MTLCompareFunctionAlways;
        state.depthWriteEnabled = key.depth_write ? YES : NO;
        if (key.stencil_format != 0) {
            MTLStencilDescriptor *face = [[MTLStencilDescriptor alloc] init];
            MTLCompareFunction stencil_compare = MTLCompareFunctionAlways;
            MTLStencilOperation fail = MTLStencilOperationKeep;
            MTLStencilOperation zfail = MTLStencilOperationKeep;
            MTLStencilOperation zpass = MTLStencilOperationKeep;
            if (key.stencil_test &&
                (!compare_function(key.stencil_func, &stencil_compare) ||
                 !stencil_operation(key.stencil_fail, &fail) ||
                 !stencil_operation(key.stencil_zfail, &zfail) ||
                 !stencil_operation(key.stencil_zpass, &zpass))) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "the captured stencil state has no Metal equivalent");
            }
            face.stencilCompareFunction = key.stencil_test
                                              ? stencil_compare
                                              : MTLCompareFunctionAlways;
            face.stencilFailureOperation = fail;
            face.depthFailureOperation = zfail;
            face.depthStencilPassOperation = zpass;
            face.readMask = key.stencil_test
                                ? (uint8_t)(key.stencil_value_mask & 0xFFu) : 0;
            face.writeMask = key.stencil_test
                                 ? (uint8_t)(key.stencil_write_mask & 0xFFu)
                                 : 0;
            state.frontFaceStencil = face;
            state.backFaceStencil = face;
        }
        depth_stencil = [resources->device newDepthStencilStateWithDescriptor:state];
        if (depth_stencil == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the depth/stencil state could not be created");
        }
    }
    Eu4MetalPipelineEntry entry;
    entry.key = key;
    entry.state = prepared;
    entry.depth_stencil = depth_stencil;
    resources->pipelines.push_back(entry);
    *out = (uint32_t)(resources->pipelines.size() - 1);
    return EU4_OK;
}

static Eu4Status prepare_draws(Eu4MetalResources *resources, char *reason,
                               size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = eu4_workload_operation_count(workload);
    resources->draw_records.resize(operations);
    for (size_t i = 0; i < operations; i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation.value.draw;
        Eu4MetalDrawRecord &record = resources->draw_records[i];
        record.target = draw->target;
        record.program = draw->program;
        record.draw = *draw;
        const Eu4MetalProgram *description =
            resources->programs[draw->program].description;
        std::vector<uint32_t> attribute_bindings;
        Eu4Status status = assign_vertex_bindings(
            description, draw, &attribute_bindings, &record.vertex_bindings,
            reason, reason_size);
        if (status != EU4_OK) return status;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            const Eu4TextureBinding *binding = &draw->texture_bindings[j];
            if (binding->unit > EU4_METAL_MAX_SAMPLER_INDEX) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture unit %u is outside the Metal domain",
                                  binding->unit);
            }
            Eu4Status status = prepare_sampler_slot(
                resources, binding,
                !resources->programs[draw->program].reconstructed,
                &record.sampled[binding->unit], reason, reason_size);
            if (status != EU4_OK) return status;
        }
        status = pack_uniforms(resources, draw, description, &record,
                               reason, reason_size);
        if (status != EU4_OK) return status;
        Eu4MetalPipelineKey key;
        draw_pipeline_key(workload, draw, resources, attribute_bindings, &key);
        status = prepare_pipeline(resources, key, &record.pipeline, reason,
                                  reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static Eu4Status prepare_clears(Eu4MetalResources *resources, char *reason,
                                size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = eu4_workload_operation_count(workload);
    resources->clear_records.resize(operations);
    for (size_t i = 0; i < operations; i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind != EU4_OP_CLEAR) continue;
        const Eu4Clear *clear = &operation.value.clear;
        const Eu4Target *target = eu4_workload_target(workload, clear->target);
        Eu4MetalClearRecord &record = resources->clear_records[i];
        record.target = clear->target;
        Eu4Status checked = check_clear_supported(workload, clear, reason,
                                                  reason_size);
        if (checked != EU4_OK) return checked;
        bool color_writable = (clear->mask & EU4_CLEAR_COLOR) != 0;
        bool any_color = false;
        for (int channel = 0; channel < 4; channel++) {
            if (clear->state.color_mask[channel]) any_color = true;
        }
        if (color_writable && any_color) {
            const bool full = !clear->state.scissor ||
                              scissor_full(clear->state.scissor_box,
                                           target->width, target->height);
            if (!all_color_channels_writable(&clear->state) || !full) {
                record.draw_color = true;
                record.color_data = [NSData dataWithBytes:clear->color
                                                   length:sizeof(float) * 4u];
                if (record.color_data == nil) {
                    return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                                      "out of memory for the clear colour");
                }
                Eu4Status status = ensure_clear_pipeline(
                    resources, resources->targets[clear->target].color_format,
                    (MTLColorWriteMask)eu4_gfx_color_write_mask(
                        clear->state.color_mask),
                    &record.clear_pipeline, reason, reason_size);
                if (status != EU4_OK) return status;
            }
        }
        if (clear->mask & EU4_CLEAR_DEPTH) {
            record.clear_depth = clear->state.depth_write;
        }
        if (clear->mask & EU4_CLEAR_STENCIL) {
            record.clear_stencil = true;
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_updates(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = eu4_workload_operation_count(workload);
    resources->update_records.resize(operations);
    for (size_t i = 0; i < operations; i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind != EU4_OP_BUFFER_UPDATE) continue;
        const Eu4BufferUpdate *update = &operation.value.buffer_update;
        Eu4MetalUpdateRecord &record = resources->update_records[i];
        record.offset = update->offset;
        record.size = update->data.size;
        if (record.size == 0) continue;
        if (record.offset % kBlitAlignment != 0 ||
            record.size % kBlitAlignment != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a buffer update is not representable by a Metal "
                              "blit copy (4-byte alignment)");
        }
        if (resources->buffers[update->buffer].buffer == nil) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a buffer update references an unprepared buffer");
        }
        record.source =
            [resources->device newBufferWithBytes:update->data.data
                                           length:record.size
                                          options:MTLResourceStorageModeShared];
        if (record.source == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "a buffer-update source could not be created");
        }
    }
    return EU4_OK;
}

/* ------------------------------------------------------------------------- */
/* Execution                                                                  */

static Eu4Status ensure_target_initialized(Eu4MetalResources *resources,
                                           uint32_t target_index,
                                           id<MTLCommandBuffer> command,
                                           char *reason, size_t reason_size) {
    if (target_index >= resources->targets.size()) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation references a missing target");
    }
    Eu4MetalTargetEntry &target = resources->targets[target_index];
    if (target.initialized) return EU4_OK;
    const Eu4Target *definition =
        eu4_workload_target(resources->workload, target_index);
    /* A seeded colour attachment was uploaded during preparation; only the
       depth/stencil attachments still need explicit initialization. */
    const bool needs_pass =
        definition->initialization == EU4_ATTACHMENT_CLEAR ||
        target.depth_present || target.stencil_present;
    if (needs_pass) {
        MTLRenderPassDescriptor *pass =
            [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = target.color;
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        if (definition->initialization == EU4_ATTACHMENT_CLEAR) {
            pass.colorAttachments[0].loadAction = MTLLoadActionClear;
            pass.colorAttachments[0].clearColor =
                MTLClearColorMake(definition->initial_color_clear[0],
                                  definition->initial_color_clear[1],
                                  definition->initial_color_clear[2],
                                  definition->initial_color_clear[3]);
        } else {
            pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
        }
        if (target.depth_present) {
            pass.depthAttachment.texture = target.depth;
            pass.depthAttachment.loadAction = MTLLoadActionClear;
            pass.depthAttachment.clearDepth = definition->initial_depth;
            pass.depthAttachment.storeAction = MTLStoreActionStore;
        }
        if (target.stencil_present) {
            pass.stencilAttachment.texture = target.stencil;
            pass.stencilAttachment.loadAction = MTLLoadActionClear;
            pass.stencilAttachment.clearStencil =
                (uint32_t)definition->initial_stencil;
            pass.stencilAttachment.storeAction = MTLStoreActionStore;
        }
        id<MTLRenderCommandEncoder> encoder =
            [command renderCommandEncoderWithDescriptor:pass];
        if (encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the attachment initialization encoder could not "
                              "be created");
        }
        [encoder endEncoding];
    }
    target.initialized = true;
    return EU4_OK;
}

static Eu4Status ensure_referenced_targets(Eu4MetalResources *resources,
                                           const Eu4DrawOperation *draw,
                                           id<MTLCommandBuffer> command,
                                           char *reason, size_t reason_size) {
    Eu4Status status = ensure_target_initialized(resources, draw->target,
                                                 command, reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &draw->texture_bindings[i];
        const int32_t owner = target_backing_texture(resources->workload,
                                                     binding->texture_index);
        if (owner < 0) continue;
        status = ensure_target_initialized(resources, (uint32_t)owner, command,
                                           reason, reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static void apply_attachment(MTLRenderPassAttachmentDescriptor *attachment,
                             id<MTLTexture> texture) {
    attachment.texture = texture;
    attachment.loadAction = MTLLoadActionLoad;
    attachment.storeAction = MTLStoreActionStore;
}

static Eu4Status execute_draw(Eu4MetalResources *resources, size_t index,
                              id<MTLCommandBuffer> command, char *reason,
                              size_t reason_size) {
    const Eu4MetalDrawRecord &record = resources->draw_records[index];
    const Eu4DrawOperation *draw = &record.draw;
    const Eu4State *state = &draw->state;
    Eu4Status status = ensure_referenced_targets(resources, draw, command,
                                                 reason, reason_size);
    if (status != EU4_OK) return status;
    /* A zero-area viewport or scissor rasterizes nothing, exactly like the
       corresponding GL state. */
    if (state->viewport[2] <= 0 || state->viewport[3] <= 0 ||
        (state->scissor &&
         (state->scissor_box[2] <= 0 || state->scissor_box[3] <= 0))) {
        return EU4_OK;
    }
    const Eu4Target *target = eu4_workload_target(resources->workload, draw->target);
    const Eu4MetalTargetEntry &target_entry = resources->targets[draw->target];
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    apply_attachment(pass.colorAttachments[0], target_entry.color);
    if (target_entry.depth_present) {
        apply_attachment(pass.depthAttachment, target_entry.depth);
    }
    if (target_entry.stencil_present) {
        apply_attachment(pass.stencilAttachment, target_entry.stencil);
    }
    id<MTLRenderCommandEncoder> encoder =
        [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal render encoder could not be created");
    }
    const Eu4MetalPipelineEntry &pipeline = resources->pipelines[record.pipeline];
    const Eu4MetalProgramState &program = resources->programs[record.program];
    [encoder setRenderPipelineState:pipeline.state];
    if (pipeline.depth_stencil != nil) {
        [encoder setDepthStencilState:pipeline.depth_stencil];
        const int32_t reference = state->stencil_ref < 0 ? 0
                                : state->stencil_ref > 255 ? 255
                                                           : state->stencil_ref;
        [encoder setStencilReferenceValue:(uint32_t)reference];
    }
    [encoder setViewport:metal_viewport(state->viewport, target->height)];
    if (state->scissor) {
        [encoder setScissorRect:metal_scissor(state->scissor_box, target->height)];
    } else {
        [encoder setScissorRect:(MTLScissorRect){0, 0, target->width,
                                                 target->height}];
    }
    if (state->cull && !(program.reconstructed && state->cull_effect_unobserved)) {
        MTLCullMode mode = MTLCullModeNone;
        MTLWinding winding = MTLWindingClockwise;
        if (!cull_mode(state->cull_mode, &mode) ||
            !front_face(state->front_face, &winding)) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "admitted cull state has no Metal mapping");
        }
        [encoder setCullMode:mode];
        [encoder setFrontFacingWinding:winding];
    } else {
        [encoder setCullMode:MTLCullModeNone];
    }
    for (const Eu4MetalVertexBinding &binding : record.vertex_bindings) {
        [encoder setVertexBuffer:resources->buffers[binding.buffer_index].buffer
                         offset:0
                        atIndex:binding.binding];
    }
    if (program.constants != nil) {
        [encoder setVertexBuffer:program.constants offset:0
                         atIndex:program.description->constants_binding];
        [encoder setFragmentBuffer:program.constants offset:0
                           atIndex:program.description->constants_binding];
    }
    if (record.uniform_size != 0) {
        if (record.uniform_buffer != nil) {
            if (program.uniform_stages & EU4_STAGE_VERTEX) {
                [encoder setVertexBuffer:record.uniform_buffer offset:0
                                 atIndex:kUniformBinding];
            }
            if (program.uniform_stages & EU4_STAGE_FRAGMENT) {
                [encoder setFragmentBuffer:record.uniform_buffer offset:0
                                   atIndex:kUniformBinding];
            }
        } else {
            const uint8_t *bytes = (const uint8_t *)record.uniform_data.bytes;
            if (program.uniform_stages & EU4_STAGE_VERTEX) {
                [encoder setVertexBytes:bytes length:record.uniform_size
                                atIndex:kUniformBinding];
            }
            if (program.uniform_stages & EU4_STAGE_FRAGMENT) {
                [encoder setFragmentBytes:bytes length:record.uniform_size
                                  atIndex:kUniformBinding];
            }
        }
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const Eu4MetalSamplerSlot &slot = record.sampled[unit];
        if (slot.texture == nil) continue;
        [encoder setFragmentTexture:slot.texture atIndex:unit];
        [encoder setFragmentSamplerState:slot.sampler atIndex:unit];
    }
    MTLPrimitiveType primitive = primitive_type(draw->draw.mode);
    if ((int)primitive < 0) {
        [encoder endEncoding];
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "admitted draw mode has no Metal primitive");
    }
    if (draw->draw.indexed) {
        MTLIndexType type;
        if (draw->draw.index_type == 0x1403u) {
            type = MTLIndexTypeUInt16;
        } else if (draw->draw.index_type == 0x1405u) {
            type = MTLIndexTypeUInt32;
        } else {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "index type 0x%x is not representable",
                              draw->draw.index_type);
        }
        const size_t width = type == MTLIndexTypeUInt16 ? 2u : 4u;
        if (draw->draw.index_offset % width != 0) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured index offset is not representable");
        }
        id<MTLBuffer> indexes =
            resources->buffers[draw->draw.index_buffer].buffer;
        if (indexes == nil) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the prepared index buffer is unavailable");
        }
        [encoder drawIndexedPrimitives:primitive
                            indexCount:draw->draw.count
                             indexType:type
                           indexBuffer:indexes
                     indexBufferOffset:draw->draw.index_offset
                         instanceCount:1];
    } else {
        [encoder drawPrimitives:primitive
                    vertexStart:(NSUInteger)draw->draw.first
                    vertexCount:(NSUInteger)draw->draw.count];
    }
    [encoder endEncoding];
    return EU4_OK;
}

static Eu4Status execute_clear(Eu4MetalResources *resources, size_t index,
                               id<MTLCommandBuffer> command, char *reason,
                               size_t reason_size) {
    const Eu4MetalClearRecord &record = resources->clear_records[index];
    const Eu4Clear *clear = &resources->workload->operations[index].value.clear;
    Eu4Status status = ensure_target_initialized(resources, record.target,
                                                 command, reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Target *target =
        eu4_workload_target(resources->workload, record.target);
    const Eu4MetalTargetEntry &target_entry = resources->targets[record.target];
    if (record.clear_depth || record.clear_stencil) {
        MTLRenderPassDescriptor *pass =
            [MTLRenderPassDescriptor renderPassDescriptor];
        if (target_entry.depth_present) {
            pass.depthAttachment.texture = target_entry.depth;
            if (record.clear_depth) {
                pass.depthAttachment.loadAction = MTLLoadActionClear;
                pass.depthAttachment.clearDepth = clear->depth;
            } else {
                /* A combined attachment's untouched aspect must survive. */
                pass.depthAttachment.loadAction = MTLLoadActionLoad;
            }
            pass.depthAttachment.storeAction = MTLStoreActionStore;
        }
        if (target_entry.stencil_present) {
            pass.stencilAttachment.texture = target_entry.stencil;
            if (record.clear_stencil) {
                pass.stencilAttachment.loadAction = MTLLoadActionClear;
                pass.stencilAttachment.clearStencil =
                    (uint32_t)(clear->stencil & 0xFF);
            } else {
                pass.stencilAttachment.loadAction = MTLLoadActionLoad;
            }
            pass.stencilAttachment.storeAction = MTLStoreActionStore;
        }
        id<MTLRenderCommandEncoder> encoder =
            [command renderCommandEncoderWithDescriptor:pass];
        if (encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the depth/stencil clear encoder could not be created");
        }
        [encoder endEncoding];
    }
    const bool color_writable = (clear->mask & EU4_CLEAR_COLOR) != 0;
    bool any_color = false;
    for (int channel = 0; channel < 4; channel++) {
        if (clear->state.color_mask[channel]) any_color = true;
    }
    if (!color_writable || !any_color) return EU4_OK;
    /* A zero-area effective scissor modifies nothing. */
    if (clear->state.scissor &&
        (clear->state.scissor_box[2] <= 0 || clear->state.scissor_box[3] <= 0)) {
        return EU4_OK;
    }
    const bool full = !clear->state.scissor ||
                      scissor_full(clear->state.scissor_box, target->width,
                                   target->height);
    if (full && all_color_channels_writable(&clear->state)) {
        MTLRenderPassDescriptor *pass =
            [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = target_entry.color;
        pass.colorAttachments[0].loadAction = MTLLoadActionClear;
        pass.colorAttachments[0].clearColor =
            MTLClearColorMake(clear->color[0], clear->color[1], clear->color[2],
                              clear->color[3]);
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> encoder =
            [command renderCommandEncoderWithDescriptor:pass];
        if (encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the colour clear encoder could not be created");
        }
        [encoder endEncoding];
        return EU4_OK;
    }
    if (!record.draw_color) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a recorded clear has no executable colour path");
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    apply_attachment(pass.colorAttachments[0], target_entry.color);
    id<MTLRenderCommandEncoder> encoder =
        [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the colour clear encoder could not be created");
    }
    [encoder setRenderPipelineState:
        resources->clear_pipelines[record.clear_pipeline].state];
    [encoder setViewport:(MTLViewport){0, 0, (double)target->width,
                                      (double)target->height, 0.0, 1.0}];
    if (clear->state.scissor &&
        clear->state.scissor_box[2] > 0 && clear->state.scissor_box[3] > 0) {
        [encoder setScissorRect:metal_scissor(clear->state.scissor_box,
                                              target->height)];
    } else {
        [encoder setScissorRect:(MTLScissorRect){0, 0, target->width,
                                                 target->height}];
    }
    [encoder setFragmentBytes:record.color_data.bytes
                       length:record.color_data.length
                      atIndex:0];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [encoder endEncoding];
    return EU4_OK;
}

static Eu4Status execute_update(Eu4MetalResources *resources, size_t index,
                                id<MTLCommandBuffer> command, char *reason,
                                size_t reason_size) {
    const Eu4MetalUpdateRecord &record = resources->update_records[index];
    if (record.size == 0) return EU4_OK;
    const Eu4BufferUpdate *update =
        &resources->workload->operations[index].value.buffer_update;
    id<MTLBlitCommandEncoder> encoder = [command blitCommandEncoder];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal blit encoder could not be created");
    }
    [encoder copyFromBuffer:record.source
               sourceOffset:0
                   toBuffer:resources->buffers[update->buffer].buffer
          destinationOffset:record.offset
                       size:record.size];
    [encoder endEncoding];
    return EU4_OK;
}

/* ------------------------------------------------------------------------- */
/* Admission and lifecycle                                                    */

/* Descriptor-based recorded-clear admission, shared with preparation. */
static Eu4Status check_clear_supported(const Eu4Workload *workload,
                                       const Eu4Clear *clear, char *reason,
                                       size_t reason_size) {
    const Eu4Target *target = eu4_workload_target(workload, clear->target);
    if (clear->state.gl_captured == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a recorded clear does not carry captured GL render state");
    }
    if (clear->state.scissor) {
        Eu4Status status = check_scissor_rectangle(
            clear->state.scissor_box, target, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    const bool full = !clear->state.scissor ||
                      scissor_full(clear->state.scissor_box, target->width,
                                   target->height);
    if ((clear->mask & EU4_CLEAR_DEPTH) && !full) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a scissored depth clear is not reconstructable");
    }
    if (clear->mask & EU4_CLEAR_STENCIL) {
        if (!full) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a scissored stencil clear is not reconstructable");
        }
        if ((clear->state.stencil_write_mask & 0xFFu) != 0xFFu) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a masked stencil clear is not reconstructable");
        }
    }
    return EU4_OK;
}

static Eu4Status check_operations(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = eu4_workload_operation_count(workload);
    for (size_t i = 0; i < operations; i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind == EU4_OP_DRAW) {
            const Eu4DrawOperation *draw = &operation.value.draw;
            if (draw->target >= resources->targets.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu draws to a missing target", i);
            }
            if (draw->program >= resources->programs.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu draws with a missing program", i);
            }
            const Eu4Target *target =
                eu4_workload_target(workload, draw->target);
            const Eu4Program *source =
                eu4_workload_program(workload, draw->program);
            const Eu4MetalProgramState &program = resources->programs[draw->program];
            Eu4Status status = check_supported_state(draw, target,
                                                     program.reconstructed, reason,
                                                     reason_size);
            if (status != EU4_OK) return status;
            status = check_program_workload(workload, draw, source,
                                            program.description,
                                            program.reconstructed, reason,
                                            reason_size);
            if (status != EU4_OK) return status;
            if (draw->draw.instance_count != 1) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "operation %zu is an instanced draw", i);
            }
            if (draw->draw.indexed && draw->draw.base_vertex != 0) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "operation %zu uses a nonzero base vertex", i);
            }
            if (draw->draw.indexed) {
                const uint32_t width =
                    draw->draw.index_type == 0x1403u ? 2u :
                    draw->draw.index_type == 0x1405u ? 4u : 0u;
                if (width == 0) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "operation %zu uses an unsupported index type", i);
                }
                if (draw->draw.index_offset % width != 0) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "operation %zu has a misaligned index offset", i);
                }
            }
            if ((int)primitive_type(draw->draw.mode) < 0) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "operation %zu has no Metal primitive", i);
            }
        } else if (operation.kind == EU4_OP_CLEAR) {
            const Eu4Clear *clear = &operation.value.clear;
            if (clear->target >= resources->targets.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu clears a missing target", i);
            }
            Eu4Status status = check_clear_supported(workload, clear, reason,
                                                     reason_size);
            if (status != EU4_OK) return status;
        } else if (operation.kind == EU4_OP_BUFFER_UPDATE) {
            const Eu4BufferUpdate *update = &operation.value.buffer_update;
            if (update->buffer >= workload->buffer_count) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu updates a missing buffer", i);
            }
            if (update->data.size != 0 &&
                (update->offset % kBlitAlignment != 0 ||
                 update->data.size % kBlitAlignment != 0)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "operation %zu is not representable by a Metal "
                                  "blit copy (4-byte alignment)", i);
            }
        } else {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu has an unknown kind", i);
        }
    }
    return EU4_OK;
}

/* The adapter always reads the declared output attachment. A clear-initialized
 * output that no operation ever touches would be uninitialized at readback, so
 * the workload is refused rather than read as undefined contents. */
static Eu4Status check_output_initialization(Eu4MetalResources *resources,
                                             char *reason, size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    if (workload->operations == NULL) return EU4_OK;
    const Eu4Target *output = eu4_workload_output(workload);
    if (output == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the workload has no output attachment");
    }
    if (output->initialization != EU4_ATTACHMENT_CLEAR) return EU4_OK;
    for (size_t i = 0; i < eu4_workload_operation_count(workload); i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind == EU4_OP_DRAW) {
            if (operation.value.draw.target == workload->output_target) {
                return EU4_OK;
            }
            for (size_t j = 0; j < operation.value.draw.texture_binding_count; j++) {
                const Eu4TextureBinding *binding =
                    &operation.value.draw.texture_bindings[j];
                if (resources->textures[binding->texture_index].owner_target ==
                    (int32_t)workload->output_target) {
                    return EU4_OK;
                }
            }
        } else if (operation.kind == EU4_OP_CLEAR &&
                   operation.value.clear.target == workload->output_target) {
            return EU4_OK;
        }
    }
    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                      "the clear-initialized output target is not initialized "
                      "by any operation");
}

Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *const *programs,
                        size_t program_count, Eu4MetalResources **out,
                        char *reason, size_t reason_size) {
    if (device == nil || workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload or Metal device was supplied");
    }
    *out = NULL;
    const size_t expected_programs =
        workload->operations != NULL ? workload->program_count : 1;
    if (program_count != expected_programs) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the derived program table does not match the workload");
    }
    if (program_count != 0 && programs == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no derived program table was supplied");
    }
    Eu4MetalResources *resources = new (std::nothrow) Eu4MetalResources{};
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    resources->workload = workload;
    resources->device = device;
    resources->targets.resize(workload->operations != NULL
                                  ? workload->target_count : 1);
    resources->programs.resize(expected_programs);

    /* Program identity and the executable interface are admitted before any
       GPU object exists. A program no operation references imposes no
       executable requirement. */
    std::vector<bool> used_programs(expected_programs, false);
    for (size_t i = 0; i < eu4_workload_operation_count(workload); i++) {
        Eu4Operation operation = eu4_workload_operation(workload, i);
        if (operation.kind == EU4_OP_DRAW &&
            operation.value.draw.program < expected_programs) {
            used_programs[operation.value.draw.program] = true;
        }
    }
    for (size_t i = 0; i < expected_programs; i++) {
        if (!used_programs[i]) continue;
        const Eu4MetalProgram *supplied =
            programs != NULL ? programs[i] : NULL;
        const Eu4Program *source = eu4_workload_program(workload, (uint32_t)i);
        const Eu4MetalProgram *resolved = NULL;
        bool reconstructed = false;
        Eu4Status status = resolve_program(source, supplied, &resolved,
                                           &reconstructed, reason, reason_size);
        if (status != EU4_OK) {
            metal_release(resources);
            return status;
        }
        resources->programs[i].description = resolved;
        resources->programs[i].reconstructed = reconstructed;
    }
    Eu4Status status = EU4_OK;
    for (size_t i = 0; status == EU4_OK &&
                       i < resources->targets.size(); i++) {
        status = check_target_supported(
            eu4_workload_target(workload, (uint32_t)i), i, reason, reason_size);
    }
    if (status == EU4_OK) status = check_operations(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_buffers(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_targets(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_textures(resources, reason, reason_size);
    if (status == EU4_OK) {
        id<MTLLibrary> library = nil;
        status = compile_source(resources->device,
                                {(const uint8_t *)kClearShaderSource,
                                 sizeof(kClearShaderSource) - 1},
                                "clear", &library, reason, reason_size);
        if (status == EU4_OK) {
            status = library_function(library, "eu4_clear_vertex", "clear",
                                      &resources->clear_vertex, reason,
                                      reason_size);
        }
        if (status == EU4_OK) {
            status = library_function(library, "eu4_clear_fragment", "clear",
                                      &resources->clear_fragment, reason,
                                      reason_size);
        }
    }
    if (status == EU4_OK) status = prepare_programs(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_draws(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_clears(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_updates(resources, reason, reason_size);
    if (status == EU4_OK) {
        status = check_output_initialization(resources, reason, reason_size);
    }
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

Eu4Status metal_execute_operation(Eu4MetalResources *resources, size_t index,
                                  id<MTLCommandBuffer> command, char *reason,
                                  size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload or command buffer was supplied");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; no later operation is admitted");
    }
    if (resources->command == nil) {
        resources->command = command;
    } else if (resources->command != command) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a prepared execution is bound to one command buffer");
    }
    const size_t operations =
        eu4_workload_operation_count(resources->workload);
    if (index >= operations || index != resources->next_operation) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu is not the next admissible operation", index);
    }
    Eu4Operation operation = eu4_workload_operation(resources->workload, index);
    char detail[512] = {0};
    Eu4Status status = EU4_OK;
    if (operation.kind == EU4_OP_DRAW) {
        status = execute_draw(resources, index, command, detail, sizeof(detail));
    } else if (operation.kind == EU4_OP_CLEAR) {
        status = execute_clear(resources, index, command, detail, sizeof(detail));
    } else if (operation.kind == EU4_OP_BUFFER_UPDATE) {
        status = execute_update(resources, index, command, detail, sizeof(detail));
    } else {
        status = set_reason(detail, sizeof(detail), EU4_INVALID_INPUT,
                            "operation kind is not executable");
    }
    if (status != EU4_OK) {
        resources->execution_failed = true;
        return set_reason(reason, reason_size, status, "operation %zu: %s", index,
                          detail);
    }
    resources->next_operation++;
    return EU4_OK;
}

id<MTLTexture> metal_target_texture(Eu4MetalResources *resources,
                                    uint32_t target_index) {
    if (resources == NULL || target_index >= resources->targets.size()) return nil;
    return resources->targets[target_index].color;
}

void metal_release(Eu4MetalResources *resources) {
    delete resources;
}
