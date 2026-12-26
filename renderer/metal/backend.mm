/* Ordered Metal execution over persistent resources. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <algorithm>
#include <array>
#include <memory>
#include <new>
#include <exception>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vector>

#include "backend.h"
#include "adapter_metal_common.h"
#if defined(__has_include)
#if __has_include("metal/internal.h")
#include "metal/internal.h"
#endif
#endif
#include "../draw_semantics.h"

#include "shaders.metal"

/* Immutable reconstructed Sprite program. */
static const Eu4MetalProgram kSpriteProgram = {
    {(const uint8_t *)kSpriteShaderSource, sizeof(kSpriteShaderSource) - 1},
    {(const uint8_t *)kSpriteShaderSource, sizeof(kSpriteShaderSource) - 1},
    "sprite_vs",
    "sprite_fs",
    "ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f",
    "117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53",
    {{{""}, 3}, {{""}, 2}},
    {{"MapSampler", EU4_STAGE_FRAGMENT, false, false}},
    1u,
    96u,
    NULL,
    0u,
    EU4_METAL_NO_BINDING,
};

static const uint32_t kUniformBinding = EU4_METAL_UNIFORM_BINDING;
/* setVertexBytes/setFragmentBytes is limited to 4 KiB on macOS. */
static const size_t kInlineUniformLimit = 4096u;
/* Metal's blit copy requires 4-byte aligned offsets and extents. */
static const size_t kBlitAlignment = 4u;

#define GL_TEXTURE_2D 0x0DE1u
#define GL_FORMAT_RGBA8 0x8058u
#define GL_FORMAT_SRGB8_ALPHA8 0x8C43u
#define GL_FORMAT_RGBA16F 0x881Au
#define GL_FORMAT_R32F 0x822Eu
#define GL_FORMAT_BC1 0x83F1u
#define GL_FORMAT_BC1_SRGB 0x8C4Du
#define GL_FORMAT_BC2 0x83F2u
#define GL_FORMAT_BC2_SRGB 0x8C4Eu
#define GL_FORMAT_BC3 0x83F3u
#define GL_FORMAT_BC3_SRGB 0x8C4Fu

struct Eu4MetalTextureEntry {
    __strong id<MTLTexture> texture = nil;
    MTLPixelFormat format = MTLPixelFormatInvalid;
    int32_t owner_target = -1;
};

struct Eu4MetalTargetEntry {
    __strong id<MTLTexture> color = nil;
    __strong id<MTLTexture> resolve = nil;  /* single-sample MSAA resolve cache */
    __strong id<MTLTexture> depth = nil;
    __strong id<MTLTexture> stencil = nil;  /* combined texture when both present */
    MTLPixelFormat color_format = MTLPixelFormatInvalid;
    bool color_alpha_absent = false;
    MTLPixelFormat depth_format = MTLPixelFormatInvalid;
    MTLPixelFormat stencil_format = MTLPixelFormatInvalid;
    bool depth_present = false;
    bool stencil_present = false;
    bool initialized = false;
    bool color_defined = true;
    bool depth_defined = true;
    bool stencil_defined = true;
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
    uint32_t texture_index = 0xFFFFFFFFu;  /* unconfigured unit */
    __strong id<MTLSamplerState> sampler = nil;
};

static constexpr uint32_t kNoTextureSlot = 0xFFFFFFFFu;

struct Eu4MetalSamplerConfig {
    MTLSamplerMinMagFilter min_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerMinMagFilter mag_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerMipFilter mip_filter = MTLSamplerMipFilterNotMipmapped;
    MTLSamplerAddressMode wrap_s = MTLSamplerAddressModeClampToEdge;
    MTLSamplerAddressMode wrap_t = MTLSamplerAddressModeClampToEdge;
    int32_t required = 0;
    float min_lod = 0.0f;
    float max_lod = 0.0f;
    float anisotropy = 1.0f;
};

struct Eu4MetalVertexAttributeKey {
    uint32_t location = 0;
    uint32_t components = 0;
    uint32_t gl_type = 0;
    uint32_t offset = 0;
    uint32_t binding = 0;
    bool normalized = false;
    bool operator==(const Eu4MetalVertexAttributeKey &other) const {
        return location == other.location && components == other.components &&
               gl_type == other.gl_type && offset == other.offset &&
               binding == other.binding && normalized == other.normalized;
    }
};

struct Eu4MetalLayoutKey {
    uint32_t binding = 0;
    uint32_t stride = 0;
    bool constant = false;
    bool operator==(const Eu4MetalLayoutKey &other) const {
        return binding == other.binding && stride == other.stride &&
               constant == other.constant;
    }
};

/* Normalized effective pipeline configuration; ignored values are normalized
 * out so semantically equal operations reuse one pipeline. */
struct Eu4MetalPipelineKey {
    uint32_t program = 0;
    uint32_t color_format = 0;
    uint32_t depth_format = 0;
    uint32_t stencil_format = 0;
    uint32_t sample_count = 1;
    bool blend = false;
    bool color_alpha_absent = false;
    uint32_t src_rgb = 0;
    uint32_t dst_rgb = 0;
    uint32_t src_alpha = 0;
    uint32_t dst_alpha = 0;
    uint32_t eq_rgb = 0;
    uint32_t eq_alpha = 0;
    uint32_t color_mask = 0;
    std::vector<Eu4MetalVertexAttributeKey> attributes;
    std::vector<Eu4MetalLayoutKey> layouts;

    bool operator==(const Eu4MetalPipelineKey &other) const {
        return program == other.program && color_format == other.color_format &&
               depth_format == other.depth_format &&
               stencil_format == other.stencil_format &&
               sample_count == other.sample_count && blend == other.blend &&
               color_alpha_absent == other.color_alpha_absent &&
               src_rgb == other.src_rgb && dst_rgb == other.dst_rgb &&
               src_alpha == other.src_alpha && dst_alpha == other.dst_alpha &&
               eq_rgb == other.eq_rgb && eq_alpha == other.eq_alpha &&
               color_mask == other.color_mask &&
               attributes == other.attributes && layouts == other.layouts;
    }
};

struct Eu4MetalPipelineEntry {
    Eu4MetalPipelineKey key;
    __strong id<MTLRenderPipelineState> state = nil;
};

struct Eu4MetalClearPipelineEntry {
    MTLPixelFormat format = MTLPixelFormatInvalid;
    MTLColorWriteMask mask = MTLColorWriteMaskNone;
    uint32_t sample_count = 1;
    __strong id<MTLRenderPipelineState> state = nil;
};

struct Eu4MetalCopyPipelineEntry {
    MTLPixelFormat format = MTLPixelFormatInvalid;
    __strong id<MTLRenderPipelineState> state = nil;
};

struct Eu4MetalVertexBinding {
    uint32_t binding = 0;
    uint32_t buffer_index = 0;
    int32_t stride = 0;
    bool constant = false;
    float constant_value[4] = {0.0f, 0.0f, 0.0f, 0.0f};
};

struct Eu4MetalDrawRecord {
    uint32_t pipeline = 0;
    __strong id<MTLDepthStencilState> depth_stencil = nil;
    const Eu4DrawOperation *draw = nullptr;
    std::vector<Eu4MetalVertexBinding> vertex_bindings;
    std::array<Eu4MetalSamplerSlot, EU4_METAL_MAX_SAMPLER_INDEX + 1> sampled;
    float target_sampling[EU4_METAL_MAX_SAMPLER_INDEX + 1][4] = {};
    uint32_t target_sampling_stages = 0;
    __strong NSData *uniform_data = nil;
    __strong id<MTLBuffer> uniform_buffer = nil;
    size_t uniform_size = 0;
    MTLIndexType index_type = MTLIndexTypeUInt16;
};

enum { EU4_METAL_CLEAR_NONE = 0, EU4_METAL_CLEAR_FAST, EU4_METAL_CLEAR_DRAW };

struct Eu4MetalClearRecord {
    uint8_t color = EU4_METAL_CLEAR_NONE;
    uint32_t clear_pipeline = 0;
    bool clear_depth = false;
    bool clear_stencil = false;
};

struct Eu4MetalUpdateRecord {
    __strong id<MTLBuffer> source = nil;
    __strong id<MTLTexture> texture_source = nil;
    uint32_t texture = 0;
    int32_t level = 0;
    size_t width = 0;
    size_t height = 0;
};

struct Eu4MetalOwnedProgram {
    Eu4MetalProgram metal;
    std::vector<Eu4MetalUniform> uniforms;
    std::vector<Eu4ConstantBinding> constants;
    std::vector<std::vector<uint8_t>> payloads;

    Eu4Bytes copy(Eu4Bytes bytes) {
        if (bytes.size == 0) return {};
        const auto &payload = payloads.emplace_back(bytes.data, bytes.data + bytes.size);
        return {payload.data(), payload.size()};
    }
};

struct Eu4MetalResources {
    const Eu4Workload *workload = nullptr;
    __strong id<MTLDevice> device = nil;
    std::vector<Eu4MetalTargetEntry> targets;
    std::vector<Eu4MetalTextureEntry> textures;
    std::vector<int32_t> texture_depths;
    std::vector<__strong id<MTLBuffer>> buffers;
    std::vector<Eu4MetalProgramState> programs;
    std::vector<Eu4MetalPipelineEntry> pipelines;
    std::vector<Eu4MetalClearPipelineEntry> clear_pipelines;
    std::vector<Eu4MetalCopyPipelineEntry> copy_pipelines;
    __strong id<MTLSamplerState> copy_sampler = nil;
    std::vector<Eu4MetalDrawRecord> draw_records;
    std::vector<Eu4MetalClearRecord> clear_records;
    std::vector<Eu4MetalUpdateRecord> update_records;
    __strong id<MTLFunction> clear_vertex = nil;
    __strong id<MTLFunction> clear_fragment = nil;
    __strong id<MTLCommandBuffer> command = nil;
    size_t next_operation = 0;
    bool execution_failed = false;
    /* Incremental runtime tables: seed entries mirror the workload; later
     * allocations append distinct, non-recycled indices. */
    std::vector<Eu4Buffer> buffer_descriptors;
    std::vector<Eu4Liveness> buffer_alive;
    std::vector<Eu4Texture> texture_descriptors;
    std::vector<Eu4Liveness> texture_alive;
    std::vector<Eu4Target> target_descriptors;
    std::vector<Eu4Liveness> target_alive;
    std::vector<Eu4Program> program_descriptors;
    std::vector<std::unique_ptr<Eu4MetalOwnedProgram>> owned_programs;
    std::vector<const Eu4MetalProgram *> supplied_programs;
    size_t seed_buffer_count = 0;
    size_t seed_texture_count = 0;
    bool incremental = false;   /* immutable execution mode fixed at preparation */
};

static Eu4Program *current_programs(Eu4MetalResources *resources) {
    return resources->incremental ? resources->program_descriptors.data()
                                  : resources->workload->programs;
}

static Eu4Target *current_targets(Eu4MetalResources *resources) {
    return resources->incremental ? resources->target_descriptors.data()
                                  : resources->workload->targets;
}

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

static MTLVertexFormat vertex_format(uint32_t gl_type, uint32_t components,
                                     bool normalized) {
    if (normalized) {
        switch (gl_type) {
            case 0x1400u: /* GL_BYTE */
                switch (components) {
                    case 1: return MTLVertexFormatCharNormalized;
                    case 2: return MTLVertexFormatChar2Normalized;
                    case 3: return MTLVertexFormatChar3Normalized;
                    case 4: return MTLVertexFormatChar4Normalized;
                    default: return (MTLVertexFormat)-1;
                }
            case 0x1401u: /* GL_UNSIGNED_BYTE */
                switch (components) {
                    case 1: return MTLVertexFormatUCharNormalized;
                    case 2: return MTLVertexFormatUChar2Normalized;
                    case 3: return MTLVertexFormatUChar3Normalized;
                    case 4: return MTLVertexFormatUChar4Normalized;
                    default: return (MTLVertexFormat)-1;
                }
            case 0x1402u: /* GL_SHORT */
                switch (components) {
                    case 1: return MTLVertexFormatShortNormalized;
                    case 2: return MTLVertexFormatShort2Normalized;
                    case 3: return MTLVertexFormatShort3Normalized;
                    case 4: return MTLVertexFormatShort4Normalized;
                    default: return (MTLVertexFormat)-1;
                }
            case 0x1403u: /* GL_UNSIGNED_SHORT */
                switch (components) {
                    case 1: return MTLVertexFormatUShortNormalized;
                    case 2: return MTLVertexFormatUShort2Normalized;
                    case 3: return MTLVertexFormatUShort3Normalized;
                    case 4: return MTLVertexFormatUShort4Normalized;
                    default: return (MTLVertexFormat)-1;
                }
            default:
                return (MTLVertexFormat)-1;
        }
    }
    /* GL_SHORT widths observed in authentic EU4 workloads: Short2 terrain
       attributes and Short4 composite coordinates. */
    if (gl_type == 0x1402u) {
        switch (components) {
            case 2: return MTLVertexFormatShort2;
            case 3: return MTLVertexFormatShort3;
            case 4: return MTLVertexFormatShort4;
            default: return (MTLVertexFormat)-1;
        }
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

/* Upload seed rows into Metal's top-left origin, exchanging RGBA channels. */
static BOOL upload_target_image(id<MTLTexture> target, const Eu4Target *definition) {
    NSUInteger width = definition->width;
    NSUInteger rows = definition->height;
    NSUInteger row_bytes = width * 4;
    const uint8_t *source = definition->initial_color.data;
    BOOL flip = definition->initial_origin == EU4_ORIGIN_LOWER_LEFT;
    BOOL swap = definition->initial_layout == EU4_LAYOUT_RGBA8;
    const BOOL force_alpha = definition->internal_format == 0x8051u;
    if (!flip && !swap && !force_alpha) {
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
        if (force_alpha) {
            for (NSUInteger pixel = 3; pixel < width * 4; pixel += 4) {
                to[pixel] = 0xFF;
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

static const Eu4Attribute *attribute_at(const Eu4DrawOperation *draw,
                                        uint32_t location) {
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if ((item->enabled || item->constant) && item->location == location) return item;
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

/* Conservative scissor admission shared by draws and clears. */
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
    /* A translated program does not inherit Sprite assumptions. */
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
    /* The Sprite cull assumption is scoped to that program. */
    if (state->cull) {
        if (reconstructed) {
            /* Sprite keeps its separately qualified cull contract. */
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
    if (target->samples != 1 && target->samples != 4) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu sample count %u is not reconstructed "
                          "(single-sample and 4x MSAA only)", index,
                          target->samples);
    }
    const bool multisample = target->samples == 4;
    if (target->srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement sRGB targets");
    }
    const bool rgb8 = target->internal_format == 0x8051u;
    const bool r32f = target->internal_format == GL_FORMAT_R32F;
    if (!rgb8 && target->internal_format != GL_FORMAT_RGBA8 && !r32f) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu internal format 0x%x is not reconstructed",
                          index, target->internal_format);
    }
    for (int i = 0; i < 4; i++) {
        const uint32_t expected =
            r32f ? (i == 0 ? 32u : 0u) : (rgb8 && i == 3 ? 0u : 8u);
        if (target->color_bits[i] != expected) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend reconstructs 8-bit and R32F colour targets only");
        }
    }
    if (multisample) {
        if (target->internal_format != GL_FORMAT_RGBA8 &&
            target->internal_format != 0x8051u) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu is a multisample target with an "
                              "unsupported colour format", index);
        }
        if (target->color_texture >= 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu exposes a multisample colour texture "
                              "for direct sampling", index);
        }
        if (target->initialization == EU4_ATTACHMENT_SEED) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu is a seeded multisample target", index);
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
static Eu4Status check_clear_supported(const Eu4Target *target,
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

/* Reject an unexecutable description before GPU resources exist. */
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
        if (member->array_length > 512u ||
            member->captured_elements == 0 ||
            member->captured_elements > (member->array_length > 0
                                             ? member->array_length : 1)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a Metal uniform array or captured extent is "
                              "outside the derived domain");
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
                                        const Eu4MetalResources *resources,
                                        const Eu4DrawOperation *draw,
                                        const Eu4Program *source,
                                        const Eu4MetalProgram *program,
                                        bool reconstructed, char *reason,
                                        size_t reason_size) {
    const Eu4Status mismatch =
        reconstructed ? EU4_UNSUPPORTED : EU4_INVALID_INPUT;
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        /* Constant generic attributes feed the same native location domain. */
        if (item->location > EU4_METAL_MAX_BUFFER_INDEX) {
            return set_reason(reason, reason_size, mismatch,
                              "attribute location %u is outside the Metal "
                              "attribute domain", item->location);
        }
        if (item->enabled == false) continue;
        if (item->integer) {
            return set_reason(reason, reason_size, mismatch,
                              "integer vertex attributes are not reconstructed");
        }
        if (item->divisor != 0) {
            return set_reason(reason, reason_size, mismatch,
                              "instance-rate vertex attributes are not reconstructed");
        }
        if (item->normalized &&
            (item->gl_type < 0x1400u || item->gl_type > 0x1403u)) {
            return set_reason(reason, reason_size, mismatch,
                              "a normalized vertex attribute has no reconstructed "
                              "integer representation");
        }
    }
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
         location++) {
        const Eu4MetalAttribute *required = &program->attributes[location];
        if (required->components == 0) continue;
        const Eu4Attribute *attribute = attribute_at(draw, location);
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
        if (attribute->enabled == false) {
            if (required->components > 4) {
                return set_reason(reason, reason_size, mismatch,
                                  "a constant vertex attribute feeds more than "
                                  "four shader components");
            }
            continue;
        }
        if (attribute->gl_type == 0x1402u) {
            if (attribute->components < 2 || attribute->components > 4 ||
                required->components < 2 ||
                required->components > attribute->components) {
                return set_reason(reason, reason_size, mismatch,
                                  "a translated program reads a GL_SHORT attribute "
                                  "at an unsupported width or with more shader "
                                  "components than the captured pointer provides");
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
        uint32_t elements = member->captured_elements;
        if (uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1) {
            return set_reason(reason, reason_size, mismatch,
                              "captured uniform %s is not a floating-point "
                              "scalar or vector array", member->name);
        }
        if (uniform->elements < elements) {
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
            texture->texture_index < resources->textures.size() &&
            resources->textures[texture->texture_index].owner_target >= 0;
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
                                       uint32_t *target_sampling_stages,
                                       char *reason, size_t reason_size) {
    if (!program->reconstructed && binding.index == EU4_METAL_TARGET_SAMPLING_BINDING) {
        id<MTLBufferBinding> buffer = (id<MTLBufferBinding>)binding;
        NSArray<MTLStructMember *> *members = buffer.bufferStructType.members;
        MTLArrayType *array = members.firstObject.arrayType;
        if (binding.access != MTLBindingAccessReadOnly || members.count != 1 ||
            members.firstObject.offset != 0 || array.elementType != MTLDataTypeFloat4 ||
            array.arrayLength != EU4_METAL_MAX_SAMPLER_INDEX + 1 || array.stride != 16) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled target sampling buffer layout is unsupported");
        }
        *target_sampling_stages |= stage;
        return EU4_OK;
    }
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

static Eu4Status admit_sampled_binding(id<MTLBinding> binding,
                                       const Eu4MetalProgram *description,
                                       uint32_t stage, uint32_t *texture_stages,
                                       uint32_t *sampler_stages, char *reason,
                                       size_t reason_size) {
    const char *name = stage == EU4_STAGE_VERTEX ? "vertex" : "fragment";
    if (binding.index > EU4_METAL_MAX_SAMPLER_INDEX ||
        description->samplers[binding.index].name[0] == 0 ||
        (description->samplers[binding.index].stages & stage) == 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the compiled %s function samples an unsupported "
                          "texture or sampler interface", name);
    }
    if (binding.type == MTLBindingTypeTexture) {
        id<MTLTextureBinding> texture = (id<MTLTextureBinding>)binding;
        const MTLTextureType expected =
            description->samplers[binding.index].cube ? MTLTextureTypeCube
                                                      : MTLTextureType2D;
        if (texture.textureType != expected ||
            texture.textureDataType != MTLDataTypeFloat ||
            texture.arrayLength != 1 || texture.depthTexture ||
            binding.access != MTLBindingAccessReadOnly) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled %s function samples an unsupported "
                              "texture interface", name);
        }
        texture_stages[binding.index] |= stage;
        return EU4_OK;
    }
    if (binding.type == MTLBindingTypeSampler) {
        if (binding.access != MTLBindingAccessReadOnly) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled %s function uses an unsupported "
                              "sampler interface", name);
        }
        sampler_stages[binding.index] |= stage;
        return EU4_OK;
    }
    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                      "the compiled %s function uses an unsupported resource",
                      name);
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
    uint32_t target_sampling_stages = 0;
    uint32_t texture_stages[EU4_METAL_MAX_SAMPLER_INDEX + 1] = {0};
    uint32_t sampler_stages[EU4_METAL_MAX_SAMPLER_INDEX + 1] = {0};
    for (id<MTLBinding> binding in reflection.vertexBindings) {
        if (binding.used == false) continue;
        if (binding.type == MTLBindingTypeTexture ||
            binding.type == MTLBindingTypeSampler) {
            Eu4Status status = admit_sampled_binding(
                binding, description, EU4_STAGE_VERTEX, &texture_stages[0],
                &sampler_stages[0], reason, reason_size);
            if (status != EU4_OK) return status;
        } else if (binding.type != MTLBindingTypeBuffer) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled vertex function uses an unsupported resource");
        } else if (binding.isArgument) {
            Eu4Status status = admit_buffer_argument(
                binding, program, EU4_STAGE_VERTEX, &uniform_seen[0],
                &target_sampling_stages, reason, reason_size);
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
                    &target_sampling_stages, reason, reason_size);
                if (status != EU4_OK) return status;
                break;
            }
            case MTLBindingTypeTexture:
            case MTLBindingTypeSampler: {
                Eu4Status status = admit_sampled_binding(
                    binding, description, EU4_STAGE_FRAGMENT, &texture_stages[0],
                    &sampler_stages[0], reason, reason_size);
                if (status != EU4_OK) return status;
                break;
            }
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
    uint32_t required_target_sampling_stages = 0;
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (description->samplers[unit].name[0] == 0) continue;
        if (texture_stages[unit] == 0 || sampler_stages[unit] == 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the compiled stage interface does not consume "
                              "sampler %s on unit %u",
                              description->samplers[unit].name, unit);
        }
        if (description->samplers[unit].flip_v) {
            required_target_sampling_stages |= texture_stages[unit];
        }
    }
    if (target_sampling_stages != required_target_sampling_stages) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the compiled target sampling interface requires retranslation");
    }
    return EU4_OK;
}

/* ------------------------------------------------------------------------- */
/* Persistent resource preparation                                            */

static id<MTLBuffer> make_buffer(Eu4MetalResources *resources,
                                          Eu4Bytes payload, char *reason,
                                          size_t reason_size) {
    if (payload.size > resources->device.maxBufferLength) {
        set_reason(reason, reason_size, EU4_UNSUPPORTED,
                   "the buffer exceeds the device limit");
        return nil;
    }
    if (payload.size != 0 && payload.data == NULL) {
        set_reason(reason, reason_size, EU4_INVALID_INPUT,
                   "the buffer payload is malformed");
        return nil;
    }
    id<MTLBuffer> buffer =
        [resources->device newBufferWithBytes:payload.data
                                       length:payload.size
                                      options:MTLResourceStorageModeShared];
    if (buffer == nil && payload.size != 0) {
        set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                   "the buffer could not be created");
    }
    return buffer;
}

static Eu4Status prepare_buffers(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    resources->buffers.resize(workload->buffer_count);
    for (size_t i = 0; i < workload->buffer_count; i++) {
        const Eu4Bytes bytes = workload->buffers[i].bytes;
        if (bytes.size == 0) continue;
        resources->buffers[i] = make_buffer(resources, bytes, reason,
                                            reason_size);
        if (resources->buffers[i] == nil) return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

/* The one prepared texture-to-target ownership mapping. It is established
 * before admission and reused for capability admission, initialization,
 * sampling and output. */
static Eu4Status prepare_texture_ownership(Eu4MetalResources *resources,
                                           char *reason, size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    resources->textures.resize(workload->texture_count);
    for (uint32_t target = 0; target < workload->target_count; target++) {
        const int32_t index = current_targets(resources)[target].color_texture;
        if (index < 0) continue;
        if ((size_t)index >= workload->texture_count ||
            resources->textures[index].owner_target >= 0) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a target colour texture is not uniquely owned");
        }
        resources->textures[index].owner_target = (int32_t)target;
    }
    return EU4_OK;
}

static Eu4Status allocate_target(Eu4MetalResources *resources,
                                 const Eu4Target *definition, size_t i,
                                 Eu4MetalTargetEntry &target, char *reason,
                                 size_t reason_size) {
    const MTLPixelFormat color_format =
        definition->internal_format == GL_FORMAT_R32F
            ? MTLPixelFormatR32Float
            : MTLPixelFormatBGRA8Unorm;
    const bool multisample = definition->samples > 1;
    MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
        texture2DDescriptorWithPixelFormat:color_format
                                     width:definition->width
                                    height:definition->height
                                 mipmapped:NO];
    if (multisample) {
        descriptor.textureType = MTLTextureType2DMultisample;
        descriptor.sampleCount = (NSUInteger)definition->samples;
        descriptor.usage = MTLTextureUsageRenderTarget;
        descriptor.storageMode = MTLStorageModePrivate;
    } else {
        descriptor.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        descriptor.storageMode = MTLStorageModeShared;
    }
    target.color = [resources->device newTextureWithDescriptor:descriptor];
    if (target.color == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu has no supported colour texture", i);
    }
    target.color_format = color_format;
    target.color_alpha_absent = definition->internal_format == 0x8051u;
    if (multisample) {
        MTLTextureDescriptor *resolved = [MTLTextureDescriptor
            texture2DDescriptorWithPixelFormat:color_format
                                         width:definition->width
                                        height:definition->height
                                     mipmapped:NO];
        resolved.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        resolved.storageMode = MTLStorageModeShared;
        target.resolve = [resources->device newTextureWithDescriptor:resolved];
        if (target.resolve == nil) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "target %zu has no shared-storage resolve texture", i);
        }
    }
    if (!multisample && definition->initialization == EU4_ATTACHMENT_SEED &&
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
        if (multisample) {
            combined.textureType = MTLTextureType2DMultisample;
            combined.sampleCount = (NSUInteger)definition->samples;
        }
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
        if (multisample) {
            depth_descriptor.textureType = MTLTextureType2DMultisample;
            depth_descriptor.sampleCount = (NSUInteger)definition->samples;
        }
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
        if (multisample) {
            stencil_descriptor.textureType = MTLTextureType2DMultisample;
            stencil_descriptor.sampleCount = (NSUInteger)definition->samples;
        }
        target.stencil = [resources->device newTextureWithDescriptor:stencil_descriptor];
        target.stencil_format = MTLPixelFormatStencil8;
    }
    if ((depth && target.depth == nil) || (stencil && target.stencil == nil)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target %zu has no supported depth/stencil storage", i);
    }
    if (definition->initialization == EU4_ATTACHMENT_UNDEFINED) {
        target.initialized = true;
        target.color_defined = target.depth_defined = target.stencil_defined = false;
    }
    return EU4_OK;
}

static Eu4Status prepare_targets(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    for (size_t i = 0; i < resources->targets.size(); i++) {
        const Eu4Target *definition = &current_targets(resources)[i];
        auto &target = resources->targets[i];
        Eu4Status status = allocate_target(resources, definition, i, target,
                                           reason, reason_size);
        if (status != EU4_OK) return status;
        if (definition->color_texture >= 0) {
            resources->textures[definition->color_texture].texture = target.color;
        }
    }
    return EU4_OK;
}

/* Required mip depth and chain at canonical absolute levels. */
static Eu4Status required_mip_depth(const Eu4Texture *texture, size_t index,
                                    const Eu4SamplerState *sampler, int32_t *out,
                                    char *reason, size_t reason_size) {
    const Eu4TextureLevel *base_level = NULL;
    int32_t required = 0;
    int32_t failed = 0;
    switch (eu4_gfx_mip_chain(texture, sampler->min_filter, &base_level,
                              &required, &failed)) {
        case EU4_MIP_CHAIN_OK:
            *out = required;
            return EU4_OK;
        case EU4_MIP_CHAIN_INVALID_RANGE:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu has an invalid level range", index);
        case EU4_MIP_CHAIN_TARGET_RANGE:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu target storage requires levels 0..0",
                              index);
        case EU4_MIP_CHAIN_TARGET_MIP:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu target storage has no mip chain", index);
        case EU4_MIP_CHAIN_BASE_MISSING:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu has no declared base level", index);
        case EU4_MIP_CHAIN_LEVEL_MISSING:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu is missing required mip level %d",
                              index, (int)failed);
        case EU4_MIP_CHAIN_FORMAT:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu mip level %d disagrees with its base "
                              "format", index, (int)failed);
        case EU4_MIP_CHAIN_EXTENT:
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu mip level %d disagrees with its base "
                              "extent", index, (int)failed);
    }
    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                      "texture %zu has no valid mip chain", index);
}

static Eu4Status texture_pixel_format(const Eu4TextureLevel *level,
                                      MTLPixelFormat *format, char *reason,
                                      size_t reason_size) {
    if (level->compressed) {
        switch (level->internal_format) {
            case GL_FORMAT_BC1:
                *format = MTLPixelFormatBC1_RGBA;
                return EU4_OK;
            case GL_FORMAT_BC1_SRGB:
                *format = MTLPixelFormatBC1_RGBA_sRGB;
                return EU4_OK;
            case GL_FORMAT_BC2:
                *format = MTLPixelFormatBC2_RGBA;
                return EU4_OK;
            case GL_FORMAT_BC2_SRGB:
                *format = MTLPixelFormatBC2_RGBA_sRGB;
                return EU4_OK;
            case GL_FORMAT_BC3:
                *format = MTLPixelFormatBC3_RGBA;
                return EU4_OK;
            case GL_FORMAT_BC3_SRGB:
                *format = MTLPixelFormatBC3_RGBA_sRGB;
                return EU4_OK;
        }
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "compressed texture format 0x%x is not reconstructed",
                          level->internal_format);
    }
    switch (level->internal_format) {
        case GL_FORMAT_RGBA8:
        case 0x8051u: /* GL_RGB8: the captured payload has four-byte rows */
            if (level->layout == EU4_LAYOUT_BGRA8) {
                *format = MTLPixelFormatBGRA8Unorm;
            } else if (level->layout == EU4_LAYOUT_RGBA8) {
                *format = MTLPixelFormatRGBA8Unorm;
            } else {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "RGBA8 texture declares an unsupported layout");
            }
            return EU4_OK;
        case 0x8040u: /* GL_LUMINANCE8, expanded to RGBA8 at upload */
            if (level->layout != EU4_LAYOUT_L8) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "L8 texture declares an unsupported layout");
            }
            *format = MTLPixelFormatRGBA8Unorm;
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

static bool bc_texture_format(MTLPixelFormat format) {
    switch (format) {
        case MTLPixelFormatBC1_RGBA:
        case MTLPixelFormatBC1_RGBA_sRGB:
        case MTLPixelFormatBC2_RGBA:
        case MTLPixelFormatBC2_RGBA_sRGB:
        case MTLPixelFormatBC3_RGBA:
        case MTLPixelFormatBC3_RGBA_sRGB:
            return true;
        default:
            return false;
    }
}

static bool renderable_texture_format(MTLPixelFormat format) {
    return format == MTLPixelFormatBGRA8Unorm ||
           format == MTLPixelFormatRGBA8Unorm ||
           format == MTLPixelFormatRGBA16Float;
}

/* One persistent native texture per canonical texture resource. A target-backed
 * resource is the target's own colour texture, never a copied snapshot. */
/* Descriptor capabilities are admitted before any native resource or pipeline
 * is created. The depths are retained for texture allocation. */
static Eu4Status check_texture_capabilities(Eu4MetalResources *resources,
                                            const Eu4ObservationSchedule *schedule, char *reason,
                                            size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    resources->texture_depths.assign(workload->texture_count, 0);
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation->value.draw;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            const Eu4TextureBinding *binding = &draw->texture_bindings[j];
            if (binding->texture_index >= workload->texture_count) continue;
            int32_t depth = 0;
            Eu4Status status = required_mip_depth(
                &workload->textures[binding->texture_index],
                binding->texture_index, &binding->sampler, &depth, reason,
                reason_size);
            if (status != EU4_OK) return status;
            if (depth > resources->texture_depths[binding->texture_index]) {
                resources->texture_depths[binding->texture_index] = depth;
            }
        }
    }
    for (size_t i = 0; schedule && i < schedule->count; ++i) {
        Eu4Observation item = schedule->items[i];
        Eu4ObservationExtent extent;
        if (!eu4_observation_resource(workload, &item, &extent))
            return set_reason(reason, reason_size, EU4_UNSUPPORTED, "observation resource is unsupported");
        if (extent.target_backing < 0) {
            int32_t depth = item.level - workload->textures[item.target].base_level;
            resources->texture_depths[item.target] = std::max(resources->texture_depths[item.target], depth);
        }
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *texture = &workload->textures[i];
        if (texture->level_count == 0) continue;
        const Eu4TextureLevel *base_level =
            eu4_gfx_texture_level(texture, texture->base_level);
        if (base_level == NULL) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "texture %zu has no declared base level", i);
        }
        MTLPixelFormat format = MTLPixelFormatInvalid;
        Eu4Status status = texture_pixel_format(base_level, &format, reason,
                                                reason_size);
        if (status != EU4_OK) return status;
        resources->textures[i].format = format;
        if (bc_texture_format(format) &&
            resources->device.supportsBCTextureCompression == NO) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal device does not support BC textures");
        }
        for (int32_t offset = 0; offset <= resources->texture_depths[i];
             offset++) {
            const Eu4TextureLevel *level =
                eu4_gfx_texture_level(texture, texture->base_level + offset);
            if (level == NULL) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu is missing required mip level %d",
                                  i, (int)(texture->base_level + offset));
            }
            MTLPixelFormat level_format = MTLPixelFormatInvalid;
            Eu4Status level_status = texture_pixel_format(
                level, &level_format, reason, reason_size);
            if (level_status != EU4_OK) return level_status;
            if (level_format != format) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu mip level %d changes its native "
                                  "pixel representation", i, (int)level->level);
            }
            /* Metal requires compressed base dimensions aligned to one 4x4
               block; its native mip chain accepts the derived smaller levels
               with block-rounded row strides (verified for 11x4, 5x2, 2x1). */
            if (level->compressed && level->level == texture->base_level &&
                (level->width % 4u != 0 || level->height % 4u != 0)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "BC texture %zu has a non-block-aligned base level", i);
            }
            uint32_t tight_row = 0;
            uint64_t payload = 0;
            const bool cube = texture->target == 0x8513u;
            if (!eu4_gfx_texture_extent(level->internal_format, level->width,
                                        level->height, &tight_row, &payload) ||
                level->row_stride < tight_row) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu level %d has an unrepresentable extent",
                                  i, (int)level->level);
            }
            if (cube) {
                for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
                    if (level->faces[face].size < payload) {
                        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                          "texture %zu level %d face %u has an "
                                          "unrepresentable extent", i,
                                          (int)level->level, face);
                    }
                }
            } else if (level->data.size < payload) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu level %d has an unrepresentable extent",
                                  i, (int)level->level);
            }
        }
    }
    return EU4_OK;
}

static void upload_uncompressed_slice(id<MTLTexture> texture,
                                      uint32_t mip_level, uint32_t slice,
                                      uint32_t width, uint32_t height,
                                      uint32_t internal_format,
                                      Eu4Layout layout,
                                      const uint8_t *bytes,
                                      uint32_t row_stride) {
    const MTLRegion region = MTLRegionMake2D(0, 0, width, height);
    if (internal_format == 0x8040u && layout == EU4_LAYOUT_L8) {
        std::vector<uint8_t> expanded((size_t)width * height * 4u);
        for (uint32_t y = 0; y < height; y++) {
            const uint8_t *src = bytes + (size_t)y * row_stride;
            uint8_t *dst = expanded.data() + (size_t)y * width * 4u;
            for (uint32_t x = 0; x < width; x++) {
                const uint8_t value = src[x];
                dst[x * 4u + 0u] = value;
                dst[x * 4u + 1u] = value;
                dst[x * 4u + 2u] = value;
                dst[x * 4u + 3u] = 255u;
            }
        }
        [texture replaceRegion:region mipmapLevel:(NSUInteger)mip_level
                         slice:(NSUInteger)slice withBytes:expanded.data()
                   bytesPerRow:(NSUInteger)width * 4u
                 bytesPerImage:(NSUInteger)width * height * 4u];
        return;
    }
    if (internal_format == 0x8051u &&
        (layout == EU4_LAYOUT_RGBA8 || layout == EU4_LAYOUT_BGRA8)) {
        std::vector<uint8_t> opaque((size_t)width * height * 4u);
        for (uint32_t y = 0; y < height; y++) {
            const uint8_t *src = bytes + (size_t)y * row_stride;
            uint8_t *dst = opaque.data() + (size_t)y * width * 4u;
            std::memcpy(dst, src, (size_t)width * 4u);
            for (uint32_t x = 0; x < width; x++) dst[x * 4u + 3u] = 255u;
        }
        [texture replaceRegion:region mipmapLevel:(NSUInteger)mip_level
                         slice:(NSUInteger)slice withBytes:opaque.data()
                   bytesPerRow:(NSUInteger)width * 4u
                 bytesPerImage:(NSUInteger)width * height * 4u];
        return;
    }
    [texture replaceRegion:region mipmapLevel:(NSUInteger)mip_level
                     slice:(NSUInteger)slice withBytes:bytes
               bytesPerRow:(NSUInteger)row_stride
             bytesPerImage:(NSUInteger)row_stride * height];
}

static Eu4Status prepare_texture_resource(Eu4MetalResources *resources,
                                          size_t index,
                                          const Eu4Texture *texture,
                                          char *reason, size_t reason_size) {
    const Eu4TextureLevel *base_level =
        eu4_gfx_texture_level(texture, texture->base_level);
    if (base_level == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "texture %zu has no base-level storage", index);
    }
    const MTLPixelFormat format = resources->textures[index].format;
    const int32_t depth = resources->texture_depths[index];
    const bool cube = texture->target == 0x8513u;
    MTLTextureDescriptor *descriptor = [[MTLTextureDescriptor alloc] init];
    descriptor.textureType = cube ? MTLTextureTypeCube : MTLTextureType2D;
    descriptor.pixelFormat = format;
    descriptor.width = base_level->width;
    descriptor.height = base_level->height;
    descriptor.depth = 1;
    descriptor.mipmapLevelCount = (NSUInteger)(depth + 1);
    descriptor.arrayLength = 1;
    descriptor.sampleCount = 1;
    descriptor.usage = MTLTextureUsageShaderRead |
                       (!cube && renderable_texture_format(format)
                            ? MTLTextureUsageRenderTarget : 0);
    descriptor.storageMode = MTLStorageModeShared;
    __strong id<MTLTexture> prepared =
        [resources->device newTextureWithDescriptor:descriptor];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "sampled texture %zu exceeds the device limits", index);
    }
    for (int32_t offset = 0; offset <= depth; offset++) {
        const Eu4TextureLevel *level =
            eu4_gfx_texture_level(texture, texture->base_level + offset);
        if (level == nullptr) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "texture %zu is missing mip level %d", index,
                              texture->base_level + offset);
        }
        if (cube) {
            uint32_t extent_row = 0;
            uint64_t extent_payload = 0;
            if (!eu4_gfx_texture_extent(level->internal_format, level->width,
                                        level->height, &extent_row,
                                        &extent_payload)) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %zu cube level %d has an unrepresentable "
                                  "extent", index, (int)level->level);
            }
            for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; face++) {
                if (level->faces[face].size == 0) continue;
                if (level->compressed) {
                    [prepared replaceRegion:MTLRegionMake2D(0, 0, level->width,
                                                            level->height)
                                mipmapLevel:(NSUInteger)offset
                                      slice:face
                                  withBytes:level->faces[face].data
                                bytesPerRow:level->row_stride
                              bytesPerImage:(NSUInteger)extent_payload];
                } else {
                    upload_uncompressed_slice(
                        prepared, (uint32_t)offset, face, level->width,
                        level->height, level->internal_format, level->layout,
                        level->faces[face].data, level->row_stride);
                }
            }
        } else if (level->data.size != 0) {
            if (level->compressed) {
                [prepared replaceRegion:MTLRegionMake2D(0, 0, level->width,
                                                        level->height)
                            mipmapLevel:(NSUInteger)offset
                              withBytes:level->data.data
                            bytesPerRow:level->row_stride];
            } else {
                upload_uncompressed_slice(
                    prepared, (uint32_t)offset, 0, level->width, level->height,
                    level->internal_format, level->layout, level->data.data,
                    level->row_stride);
            }
        }
    }
    resources->textures[index].texture = prepared;
    return EU4_OK;
}

static Eu4Status prepare_textures(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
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
        Eu4Status status = prepare_texture_resource(resources, i, texture, reason,
                                                    reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

/* Compile each used program once. The executable interface is fixed for the
 * lifetime of the prepared workload. */
static Eu4Status prepare_program_at(Eu4MetalResources *resources, size_t i,
                                    char *reason, size_t reason_size) {
    Eu4MetalProgramState &state = resources->programs[i];
    if (state.description == nullptr) return EU4_OK;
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
        const Eu4Program *source = &current_programs(resources)[i];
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
    return EU4_OK;
}

static Eu4Status prepare_programs(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    for (size_t i = 0; i < workload->program_count; i++) {
        Eu4Status status = prepare_program_at(resources, i, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static Eu4Status pack_uniforms(Eu4MetalResources *resources,
                               const Eu4DrawOperation *draw,
                               const Eu4MetalProgram *program, size_t extent,
                               Eu4MetalDrawRecord *record, char *reason,
                               size_t reason_size) {
    if (extent == 0) return EU4_OK;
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
        size_t elements = member->captured_elements;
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

static Eu4Status validate_sampler_descriptor(
    Eu4MetalResources *resources, const Eu4TextureBinding *binding,
    bool require_captured, Eu4MetalSamplerConfig *config, char *reason,
    size_t reason_size) {
    if (binding->texture_index >= resources->textures.size()) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a texture binding references a missing texture");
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
    if (require_captured && state->lod_bias != 0.0f) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a captured LOD bias has no Metal equivalent");
    }
    if (!sampler_filters(state->min_filter, state->mag_filter,
                         &config->min_filter, &config->mag_filter,
                         &config->mip_filter)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampling filter has no Metal equivalent");
    }
    if (resources->textures[binding->texture_index].owner_target >= 0 &&
        config->min_filter != config->mag_filter) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target-backed sampling requires matching minification "
                          "and magnification filters");
    }
    if (!address_mode(state->wrap_s, &config->wrap_s) ||
        !address_mode(state->wrap_t, &config->wrap_t)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured address mode has no Metal equivalent");
    }
    config->required = resources->texture_depths[binding->texture_index];
    config->min_lod = state->min_lod < 0.0f ? 0.0f : state->min_lod;
    config->max_lod = state->max_lod < (float)config->required
                          ? state->max_lod : (float)config->required;
    if (config->min_lod > config->max_lod || config->max_lod > 15.0f) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured LOD limits exceed the Metal sampler domain");
    }
    config->anisotropy = state->anisotropy < 1.0f ? 1.0f : state->anisotropy;
    if (config->anisotropy > 16.0f) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured anisotropy is outside the Metal domain");
    }
    if (config->anisotropy > 1.0f &&
        config->min_filter != MTLSamplerMinMagFilterLinear) {
        /* GL anisotropic filtering only affects linear minification;
           nearest minification keeps its isotropic single-texel sample.
           With linear minification, macOS GL and Metal both apply
           anisotropy independently of the magnification filter. */
        config->anisotropy = 1.0f;
    }
    return EU4_OK;
}

static Eu4Status prepare_sampler_slot(Eu4MetalResources *resources,
                                      const Eu4TextureBinding *binding,
                                      bool require_captured,
                                      Eu4MetalSamplerSlot *slot, float *target_sampling,
                                      char *reason,
                                      size_t reason_size) {
    Eu4MetalSamplerConfig config;
    Eu4Status status = validate_sampler_descriptor(
        resources, binding, require_captured, &config, reason, reason_size);
    if (status != EU4_OK) return status;
    slot->texture_index = binding->texture_index;
    if (resources->textures[binding->texture_index].texture == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "a sampled texture was not prepared");
    }
    if (target_sampling != nullptr) {
        // Shader parameters: texture height, V wrap period (zero for clamp), nearest.
        target_sampling[0] = resources->textures[binding->texture_index].texture.height;
        target_sampling[1] = config.wrap_t == MTLSamplerAddressModeRepeat ? 1.0f :
                             config.wrap_t == MTLSamplerAddressModeMirrorRepeat ? 2.0f : 0.0f;
        target_sampling[2] = config.min_filter == MTLSamplerMinMagFilterNearest ? 1.0f : 0.0f;
    }
    MTLSamplerDescriptor *descriptor = [[MTLSamplerDescriptor alloc] init];
    descriptor.minFilter = config.min_filter;
    descriptor.magFilter = config.mag_filter;
    descriptor.mipFilter = config.mip_filter;
    descriptor.sAddressMode = config.wrap_s;
    descriptor.tAddressMode = config.wrap_t;
    descriptor.lodMinClamp = config.min_lod;
    descriptor.lodMaxClamp = config.max_lod;
    descriptor.maxAnisotropy = (NSUInteger)config.anisotropy;
    slot->sampler = [resources->device newSamplerStateWithDescriptor:descriptor];
    if (slot->sampler == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the sampler state could not be created");
    }
    return EU4_OK;
}

static Eu4Status ensure_clear_pipeline(Eu4MetalResources *resources,
                                       MTLPixelFormat format,
                                       MTLColorWriteMask mask,
                                       uint32_t sample_count, uint32_t *out,
                                       char *reason, size_t reason_size) {
    for (size_t i = 0; i < resources->clear_pipelines.size(); i++) {
        const Eu4MetalClearPipelineEntry &entry = resources->clear_pipelines[i];
        if (entry.format == format && entry.mask == mask &&
            entry.sample_count == sample_count) {
            *out = (uint32_t)i;
            return EU4_OK;
        }
    }
    if (resources->clear_vertex == nil || resources->clear_fragment == nil) {
        id<MTLLibrary> library = nil;
        Eu4Status status = compile_source(
            resources->device,
            {(const uint8_t *)kClearShaderSource,
             sizeof(kClearShaderSource) - 1},
            "clear", &library, reason, reason_size);
        if (status != EU4_OK) return status;
        status = library_function(library, "eu4_clear_vertex", "clear",
                                  &resources->clear_vertex, reason,
                                  reason_size);
        if (status != EU4_OK) return status;
        status = library_function(library, "eu4_clear_fragment", "clear",
                                  &resources->clear_fragment, reason,
                                  reason_size);
        if (status != EU4_OK) return status;
    }
    MTLRenderPipelineDescriptor *descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = resources->clear_vertex;
    descriptor.fragmentFunction = resources->clear_fragment;
    descriptor.rasterSampleCount = sample_count;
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
    entry.sample_count = sample_count;
    entry.state = prepared;
    resources->clear_pipelines.push_back(entry);
    *out = (uint32_t)(resources->clear_pipelines.size() - 1);
    return EU4_OK;
}

static Eu4Status ensure_copy_pipeline(Eu4MetalResources *resources,
                                      MTLPixelFormat format, uint32_t *out,
                                      char *reason, size_t reason_size) {
    for (size_t i = 0; i < resources->copy_pipelines.size(); i++) {
        if (resources->copy_pipelines[i].format == format) {
            *out = (uint32_t)i;
            return EU4_OK;
        }
    }
    id<MTLLibrary> library = nil;
    id<MTLFunction> vertex = nil;
    id<MTLFunction> fragment = nil;
    Eu4Status status = compile_source(
        resources->device,
        {(const uint8_t *)kCopyShaderSource, sizeof(kCopyShaderSource) - 1},
        "copy", &library, reason, reason_size);
    if (status != EU4_OK) return status;
    status = library_function(library, "eu4_copy_vertex", "copy", &vertex,
                              reason, reason_size);
    if (status != EU4_OK) return status;
    status = library_function(library, "eu4_copy_fragment", "copy", &fragment,
                              reason, reason_size);
    if (status != EU4_OK) return status;
    MTLRenderPipelineDescriptor *descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = vertex;
    descriptor.fragmentFunction = fragment;
    descriptor.rasterSampleCount = 1;
    descriptor.colorAttachments[0].pixelFormat = format;
    descriptor.colorAttachments[0].blendingEnabled = NO;
    descriptor.colorAttachments[0].writeMask = MTLColorWriteMaskAll;
    NSError *error = nil;
    id<MTLRenderPipelineState> prepared =
        [resources->device newRenderPipelineStateWithDescriptor:descriptor
                                                         error:&error];
    if (prepared == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the copy pipeline could not be created: %s",
                          error.localizedDescription.UTF8String);
    }
    Eu4MetalCopyPipelineEntry entry;
    entry.format = format;
    entry.state = prepared;
    resources->copy_pipelines.push_back(entry);
    *out = (uint32_t)(resources->copy_pipelines.size() - 1);
    return EU4_OK;
}

static Eu4Status ensure_copy_sampler(Eu4MetalResources *resources,
                                     char *reason, size_t reason_size) {
    if (resources->copy_sampler != nil) return EU4_OK;
    MTLSamplerDescriptor *descriptor = [[MTLSamplerDescriptor alloc] init];
    descriptor.minFilter = MTLSamplerMinMagFilterNearest;
    descriptor.magFilter = MTLSamplerMinMagFilterNearest;
    descriptor.mipFilter = MTLSamplerMipFilterNotMipmapped;
    descriptor.sAddressMode = MTLSamplerAddressModeClampToEdge;
    descriptor.tAddressMode = MTLSamplerAddressModeClampToEdge;
    resources->copy_sampler =
        [resources->device newSamplerStateWithDescriptor:descriptor];
    if (resources->copy_sampler == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the copy sampler state could not be created");
    }
    return EU4_OK;
}

static Eu4Status assign_vertex_bindings(const Eu4MetalProgram *program,
                                        const Eu4DrawOperation *draw,
                                        std::vector<uint32_t> *attribute_bindings,
                                        std::vector<Eu4MetalVertexBinding> *bindings,
                                        char *reason, size_t reason_size) {
    attribute_bindings->assign(draw->attribute_count, EU4_METAL_NO_BINDING);
    std::vector<size_t> order;
    for (size_t i = 0; i < draw->attribute_count; i++) {
        if (draw->attributes[i].enabled || draw->attributes[i].constant) {
            order.push_back(i);
        }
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
    for (const Eu4MetalSampler &sampler : program->samplers) {
        if (sampler.flip_v && (sampler.stages & EU4_STAGE_VERTEX)) {
            reserved[EU4_METAL_TARGET_SAMPLING_BINDING] = true;
        }
    }
    /* The inactive-uniform block is external and never bound, but it must not
       be reused by a vertex fetch. */
    reserved[29] = true;
    uint32_t next_binding = 0;
    for (size_t index : order) {
        const Eu4Attribute *item = &draw->attributes[index];
        if (item->enabled == false) {
            while (next_binding <= EU4_METAL_MAX_BUFFER_INDEX &&
                   reserved[next_binding]) {
                next_binding++;
            }
            if (next_binding > EU4_METAL_MAX_BUFFER_INDEX) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "no Metal vertex-buffer index remains for this draw");
            }
            Eu4MetalVertexBinding constant;
            constant.binding = next_binding++;
            constant.stride = 16;
            constant.constant = true;
            for (int component = 0; component < 4; component++) {
                constant.constant_value[component] = item->constant_value[component];
            }
            (*attribute_bindings)[index] = constant.binding;
            bindings->push_back(constant);
            continue;
        }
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
static void draw_pipeline_key(const Eu4DrawOperation *draw,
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
    key->sample_count = resources->incremental
        ? resources->target_descriptors[draw->target].samples
        : resources->workload->targets[draw->target].samples;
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
    key->color_alpha_absent = target_entry.color_alpha_absent;
    key->color_mask = (uint32_t)eu4_gfx_color_write_mask(state->color_mask);
    if (key->color_alpha_absent) {
        key->color_mask &= ~(uint32_t)MTLColorWriteMaskAlpha;
    }
    key->attributes.clear();
    key->layouts.clear();
    const Eu4MetalProgram *program = resources->programs[draw->program].description;
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->enabled == false && item->constant == false) continue;
        const uint32_t binding = attribute_bindings[i];
        if (binding == EU4_METAL_NO_BINDING) continue;
        if (item->enabled == false) {
            const Eu4MetalAttribute *required = &program->attributes[item->location];
            key->attributes.push_back({item->location, required->components,
                                       0x1406u, 0, binding, false});
            key->layouts.push_back({binding, 16, true});
            continue;
        }
        key->attributes.push_back({item->location, item->components,
                                   item->gl_type, (uint32_t)item->offset,
                                   binding, item->normalized});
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
        MTLVertexFormat format = vertex_format(attribute.gl_type,
                                               attribute.components,
                                               attribute.normalized);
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
            layout.constant ? MTLVertexStepFunctionConstant
                            : MTLVertexStepFunctionPerVertex;
        vertex.layouts[layout.binding].stepRate = layout.constant ? 0 : 1;
    }
    MTLRenderPipelineDescriptor *descriptor =
        [[MTLRenderPipelineDescriptor alloc] init];
    descriptor.vertexFunction = program.vertex;
    descriptor.fragmentFunction = program.fragment;
    descriptor.vertexDescriptor = vertex;
    descriptor.rasterSampleCount = key.sample_count;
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
    Eu4MetalPipelineEntry entry;
    entry.key = key;
    entry.state = prepared;
    resources->pipelines.push_back(entry);
    *out = (uint32_t)(resources->pipelines.size() - 1);
    return EU4_OK;
}

/* Target-independent Metal depth/stencil descriptor conversion shared between
 * draw execution and E.3a init. When `preserve_disabled_masks` is false, a
 * disabled stencil on a stencil-present target zeroes masks per GL draw state;
 * when true (E.3a B1 default record), declared stencil masks are preserved. */
static bool build_depth_stencil_descriptor(const Eu4State *captured,
                                           bool with_stencil,
                                           bool preserve_disabled_masks,
                                           MTLDepthStencilDescriptor **out,
                                           char *reason, size_t reason_size) {
    if (captured == nullptr || out == nullptr) return false;
    MTLDepthStencilDescriptor *descriptor =
        [[MTLDepthStencilDescriptor alloc] init];
    MTLCompareFunction depth_compare = MTLCompareFunctionAlways;
    if (captured->depth_test &&
        !compare_function(captured->depth_func, &depth_compare)) {
        if (reason) {
            set_reason(reason, reason_size, EU4_UNSUPPORTED,
                       "the captured depth function has no Metal equivalent");
        }
        return false;
    }
    descriptor.depthCompareFunction = captured->depth_test
                                          ? depth_compare
                                          : MTLCompareFunctionAlways;
    descriptor.depthWriteEnabled =
        (captured->depth_test && captured->depth_write) ? YES : NO;
    if (with_stencil) {
        MTLStencilDescriptor *face = [[MTLStencilDescriptor alloc] init];
        MTLCompareFunction stencil_compare = MTLCompareFunctionAlways;
        MTLStencilOperation fail = MTLStencilOperationKeep;
        MTLStencilOperation zfail = MTLStencilOperationKeep;
        MTLStencilOperation zpass = MTLStencilOperationKeep;
        if (captured->stencil_test &&
            (!compare_function(captured->stencil_func, &stencil_compare) ||
             !stencil_operation(captured->stencil_fail, &fail) ||
             !stencil_operation(captured->stencil_zfail, &zfail) ||
             !stencil_operation(captured->stencil_zpass, &zpass))) {
            if (reason) {
                set_reason(reason, reason_size, EU4_UNSUPPORTED,
                           "the captured stencil state has no Metal equivalent");
            }
            return false;
        }
        face.stencilCompareFunction = captured->stencil_test
                                          ? stencil_compare
                                          : MTLCompareFunctionAlways;
        face.stencilFailureOperation = fail;
        face.depthFailureOperation = zfail;
        face.depthStencilPassOperation = zpass;
        const bool keep_masks = captured->stencil_test || preserve_disabled_masks;
        face.readMask = keep_masks
                            ? (uint8_t)(captured->stencil_value_mask & 0xFFu) : 0;
        face.writeMask = keep_masks
                             ? (uint8_t)(captured->stencil_write_mask & 0xFFu) : 0;
        descriptor.frontFaceStencil = face;
        descriptor.backFaceStencil = face;
    }
    *out = descriptor;
    return true;
}

extern "C" id<MTLDepthStencilState> metal_new_depth_stencil_state(
    id<MTLDevice> device, const Eu4State *state, bool with_stencil,
    bool preserve_disabled_masks) {
    if (device == nil || state == nullptr) return nil;
    MTLDepthStencilDescriptor *descriptor = nil;
    if (!build_depth_stencil_descriptor(state, with_stencil,
                                        preserve_disabled_masks, &descriptor,
                                        nullptr, 0) ||
        descriptor == nil) {
        return nil;
    }
    return [device newDepthStencilStateWithDescriptor:descriptor];
}

/* Depth/stencil state is independent of render-pipeline equivalence. */
static Eu4Status prepare_depth_stencil(
    Eu4MetalResources *resources, const Eu4DrawOperation *draw,
    __strong id<MTLDepthStencilState> *out, char *reason,
    size_t reason_size) {
    *out = nil;
    const Eu4MetalTargetEntry &target = resources->targets[draw->target];
    if (!target.depth_present && !target.stencil_present) return EU4_OK;
    MTLDepthStencilDescriptor *descriptor = nil;
    if (!build_depth_stencil_descriptor(&draw->state, target.stencil_present,
                                        false, &descriptor, reason,
                                        reason_size)) {
        return EU4_UNSUPPORTED;
    }
    *out = [resources->device newDepthStencilStateWithDescriptor:descriptor];
    if (*out == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the depth/stencil state could not be created");
    }
    return EU4_OK;
}

static Eu4Status prepare_draw(Eu4MetalResources *resources,
                              const Eu4DrawOperation *draw,
                              Eu4MetalDrawRecord *prepared, char *reason,
                              size_t reason_size) {
    Eu4MetalDrawRecord &record = *prepared;
    record = Eu4MetalDrawRecord{};
    record.draw = draw;
    const Eu4MetalProgram *description =
        resources->programs[draw->program].description;
    std::vector<uint32_t> attribute_bindings;
    Eu4Status status = assign_vertex_bindings(
        description, draw, &attribute_bindings, &record.vertex_bindings, reason,
        reason_size);
    if (status != EU4_OK) return status;
    for (size_t j = 0; j < draw->texture_binding_count; j++) {
        const Eu4TextureBinding *binding = &draw->texture_bindings[j];
        const Eu4MetalSampler &sampler = description->samplers[binding->unit];
        if (sampler.flip_v) record.target_sampling_stages |= sampler.stages;
        status = prepare_sampler_slot(
            resources, binding, !resources->programs[draw->program].reconstructed,
            &record.sampled[binding->unit],
            sampler.flip_v ? record.target_sampling[binding->unit] : nullptr,
            reason, reason_size);
        if (status != EU4_OK) return status;
    }
    if (draw->draw.indexed) {
        record.index_type = draw->draw.index_type == 0x1403u
                                ? MTLIndexTypeUInt16 : MTLIndexTypeUInt32;
    }
    status = pack_uniforms(resources, draw, description,
                           resources->programs[draw->program].uniform_extent,
                           &record, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4MetalPipelineKey key;
    draw_pipeline_key(draw, resources, attribute_bindings, &key);
    status = prepare_pipeline(resources, key, &record.pipeline, reason,
                              reason_size);
    if (status != EU4_OK) return status;
    return prepare_depth_stencil(resources, draw, &record.depth_stencil, reason,
                                 reason_size);
}

static Eu4Status prepare_draws(Eu4MetalResources *resources, char *reason,
                               size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = workload->operation_count;
    resources->draw_records.assign(operations, Eu4MetalDrawRecord{});
    for (size_t i = 0; i < operations; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_DRAW) continue;
        Eu4Status status = prepare_draw(resources, &operation->value.draw,
                                        &resources->draw_records[i], reason,
                                        reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static Eu4Status prepare_clear_op(Eu4MetalResources *resources,
                                   const Eu4Clear *clear, bool color_defined,
                                   Eu4MetalClearRecord &record,
                                   char *reason, size_t reason_size) {
    const Eu4Target *target = &current_targets(resources)[clear->target];
    const auto &entry = resources->targets[clear->target];
    const uint32_t channels = entry.color_alpha_absent
        ? MTLColorWriteMaskAll & ~MTLColorWriteMaskAlpha : MTLColorWriteMaskAll;
    const auto mask = (MTLColorWriteMask)(
        eu4_gfx_color_write_mask(clear->state.color_mask) & channels);
    const bool zero_area = clear->state.scissor &&
        (clear->state.scissor_box[2] <= 0 || clear->state.scissor_box[3] <= 0);
    const uint32_t established = eu4_gfx_effective_clear_aspects(target, clear);
    if ((clear->mask & EU4_CLEAR_COLOR) != 0 && mask != MTLColorWriteMaskNone && !zero_area) {
        record.color = (established & EU4_ASPECT_COLOR) != 0
                           ? EU4_METAL_CLEAR_FAST
                           : EU4_METAL_CLEAR_DRAW;
        if (record.color == EU4_METAL_CLEAR_DRAW) {
            if (!color_defined) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "partial clear requires defined colour contents");
            }
            Eu4Status status = ensure_clear_pipeline(
                resources, entry.color_format, mask, target->samples,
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
    return EU4_OK;
}

static Eu4Status prepare_clears(Eu4MetalResources *resources, char *reason,
                                size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    resources->clear_records.resize(workload->operation_count);
    std::vector<uint8_t> defined(workload->target_count, 0);
    for (size_t t = 0; t < workload->target_count; t++) {
        defined[t] = (uint8_t)eu4_gfx_target_initial_aspects(&workload->targets[t]);
    }
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind == EU4_OP_CLEAR) {
            const Eu4Clear *clear = &operation->value.clear;
            Eu4Status status = prepare_clear_op(
                resources, clear, (defined[clear->target] & EU4_ASPECT_COLOR) != 0,
                resources->clear_records[i], reason, reason_size);
            if (status != EU4_OK) return status;
            defined[clear->target] |=
                (uint8_t)eu4_gfx_effective_clear_aspects(
                    &workload->targets[clear->target], clear);
        } else if (operation->kind == EU4_OP_TRANSFER) {
            const Eu4Transfer *transfer = &operation->value.transfer;
            const int32_t dst_target = transfer->dst_is_texture
                ? resources->textures[transfer->destination_texture].owner_target
                : (int32_t)transfer->destination_target;
            if (dst_target >= 0) {
                const Eu4Target *dst = &workload->targets[dst_target];
                if (eu4_gfx_transfer_covers_extent(
                        transfer->dst_rect,
                        transfer->dst_is_texture ? false : transfer->scissor,
                        transfer->scissor_box, dst->width, dst->height)) {
                    defined[dst_target] |=
                        (uint8_t)eu4_gfx_clear_mask_to_aspects(transfer->mask);
                }
            }
        } else if (operation->kind == EU4_OP_FRAME &&
                   i + 1 < workload->operation_count) {
            for (size_t t = 0; t < workload->target_count; t++) {
                if (workload->targets[t].drawable) defined[t] = 0u;
            }
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_update(Eu4MetalResources *resources,
                                const Eu4Workload *workload,
                                const Eu4Operation *operation,
                                Eu4MetalUpdateRecord *prepared, char *reason,
                                size_t reason_size) {
    Eu4MetalUpdateRecord &record = *prepared;
    record = Eu4MetalUpdateRecord{};
    if (operation->kind == EU4_OP_TEXTURE_UPDATE) {
        const Eu4TextureUpdate *texture_update = &operation->value.texture_update;
        Eu4MetalTextureEntry &entry = resources->textures[texture_update->texture];
        const Eu4Texture *texture = &workload->textures[texture_update->texture];
        const Eu4TextureLevel *level =
            eu4_gfx_texture_level(texture, texture_update->level);
        if (entry.texture == nil || level == nullptr) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "a texture update references an unprepared texture");
        }
        const int32_t native_level = texture_update->level - texture->base_level;
        if (native_level < 0 ||
            native_level > resources->texture_depths[texture_update->texture]) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a texture update targets a level without native storage");
        }
        if (level->compressed) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "compressed texture updates are not reconstructed on Metal");
        }
        if (level->row_stride == 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "a texture update level has no staging row stride");
        }
        MTLTextureDescriptor *descriptor = [MTLTextureDescriptor
            texture2DDescriptorWithPixelFormat:entry.format
                                         width:level->width
                                        height:level->height
                                     mipmapped:NO];
        descriptor.usage = MTLTextureUsageShaderRead;
        descriptor.storageMode = MTLStorageModeShared;
        record.texture_source =
            [resources->device newTextureWithDescriptor:descriptor];
        if (record.texture_source == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "a texture-update source could not be created");
        }
        upload_uncompressed_slice(
            record.texture_source, 0, 0, level->width, level->height,
            level->internal_format, level->layout, texture_update->data.data,
            level->row_stride);
        record.texture = texture_update->texture;
        record.level = native_level;
        record.width = level->width;
        record.height = level->height;
        return EU4_OK;
    }
    const Eu4BufferUpdate *update = &operation->value.buffer_update;
    if (update->data.size == 0) return EU4_OK;
    if (resources->buffers[update->buffer] == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a buffer update references an unprepared buffer");
    }
    record.source =
        [resources->device newBufferWithBytes:update->data.data
                                       length:update->data.size
                                      options:MTLResourceStorageModeShared];
    if (record.source == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "a buffer-update source could not be created");
    }
    return EU4_OK;
}

static Eu4Status prepare_updates(Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    const size_t operations = workload->operation_count;
    resources->update_records.assign(operations, Eu4MetalUpdateRecord{});
    for (size_t i = 0; i < operations; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_BUFFER_UPDATE &&
            operation->kind != EU4_OP_TEXTURE_UPDATE) {
            continue;
        }
        Eu4Status status = prepare_update(resources, workload, operation,
                                          &resources->update_records[i], reason,
                                          reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

/* ------------------------------------------------------------------------- */
/* Execution                                                                  */

/* The one command-buffer eligibility rule for execution and readback. */
static Eu4Status check_command_buffer(const Eu4MetalResources *resources,
                                      id<MTLCommandBuffer> command, char *reason,
                                      size_t reason_size) {
    if (resources->incremental && !command.retainedReferences) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "incremental commands must retain resource references");
    }
    if (resources->command != nil && resources->command != command) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a prepared execution is bound to one command buffer");
    }
    /* After an ordered frame completes, only frame transition can bind the successor. */
    if (resources->command == nil && resources->next_operation != 0) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a new command buffer requires the frame transition");
    }
    if (command.status != MTLCommandBufferStatusNotEnqueued) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the command buffer is not encodable");
    }
    return EU4_OK;
}

static Eu4Status bind_command_buffer(Eu4MetalResources *resources,
                                     id<MTLCommandBuffer> command, char *reason,
                                     size_t reason_size) {
    Eu4Status status = check_command_buffer(resources, command, reason, reason_size);
    if (status == EU4_OK && resources->command == nil) resources->command = command;
    return status;
}

Eu4Status metal_complete_submission(Eu4MetalResources *resources,
                                    id<MTLCommandBuffer> command, char *reason,
                                    size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared execution or command buffer was supplied");
    }
    if (resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the incremental context completes through the incremental entry");
    }
    if (resources->command == nil || resources->command != command) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the command buffer is not the one associated with this "
                          "execution");
    }
    if (command.status != MTLCommandBufferStatusCompleted) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the associated submission has not completed");
    }
    const size_t operations = resources->workload->operation_count;
    if (resources->next_operation >= operations ||
        resources->next_operation + 1 >= operations ||
        resources->workload->operations[resources->next_operation].kind !=
            EU4_OP_FRAME) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the operation cursor is not at an admissible interior "
                          "frame boundary");
    }
    resources->command = nil;
    return EU4_OK;
}

Eu4Status metal_frame_transition(Eu4MetalResources *resources, size_t index,
                                 id<MTLCommandBuffer> command, char *reason,
                                 size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a frame transition requires a prepared execution and a "
                          "command buffer");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the execution has failed; no frame transition is admitted");
    }
    if (resources->command != nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the preceding submission is still associated");
    }
    const size_t operations = resources->workload->operation_count;
    if (index >= operations || index != resources->next_operation) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "frame transition %zu is not the next admissible "
                          "operation", index);
    }
    if (index + 1 >= operations) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a frame transition requires a following operation");
    }
    if (resources->workload->operations[index].kind != EU4_OP_FRAME) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu is not a frame boundary", index);
    }
    if (command.status != MTLCommandBufferStatusNotEnqueued) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the successor command buffer is not encodable");
    }
    resources->command = command;
    resources->next_operation++;
    for (size_t t = 0; t < resources->targets.size(); t++) {
        if (current_targets(resources)[t].drawable) {
            resources->targets[t].color_defined = false;
            resources->targets[t].depth_defined = false;
            resources->targets[t].stencil_defined = false;
        }
    }
    return EU4_OK;
}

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
        &current_targets(resources)[target_index];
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
                                  target.color_alpha_absent
                                      ? 1.0
                                      : definition->initial_color_clear[3]);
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

/* Resolve one MSAA colour attachment into its single-sample cache. A resolve
 * pass loads the multisample tile and stores both the multisample contents
 * (for later rendering) and the resolved single-sample texture. */
static Eu4Status resolve_multisample_target(Eu4MetalResources *resources,
                                            uint32_t target_index,
                                            id<MTLCommandBuffer> command,
                                            char *reason, size_t reason_size) {
    if (target_index >= resources->targets.size()) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "multisample resolve references a missing target");
    }
    const Eu4Target *definition = &current_targets(resources)[target_index];
    if (definition->samples <= 1) return EU4_OK;
    Eu4Status status = ensure_target_initialized(resources, target_index,
                                                 command, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4MetalTargetEntry &entry = resources->targets[target_index];
    if (entry.resolve == nil || entry.color == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the multisample target has no resolve attachment");
    }
    if (!entry.color_defined) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "multisample resolve requires defined colour contents");
    }
    MTLRenderPassDescriptor *pass =
        [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = entry.color;
    pass.colorAttachments[0].resolveTexture = entry.resolve;
    pass.colorAttachments[0].loadAction = MTLLoadActionLoad;
    pass.colorAttachments[0].storeAction =
        MTLStoreActionStoreAndMultisampleResolve;
    pass.colorAttachments[0].resolveLevel = 0;
    pass.colorAttachments[0].resolveSlice = 0;
    id<MTLRenderCommandEncoder> encoder =
        [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the multisample resolve encoder could not be created");
    }
    [encoder endEncoding];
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
        const int32_t owner = binding->texture_index < resources->textures.size()
                                  ? resources->textures[binding->texture_index]
                                        .owner_target
                                  : -1;
        if (owner < 0) continue;
        status = ensure_target_initialized(resources, (uint32_t)owner, command,
                                           reason, reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static void apply_attachment(MTLRenderPassAttachmentDescriptor *attachment,
                             id<MTLTexture> texture, bool defined) {
    attachment.texture = texture;
    attachment.loadAction = defined ? MTLLoadActionLoad : MTLLoadActionDontCare;
    attachment.storeAction = defined ? MTLStoreActionStore : MTLStoreActionDontCare;
}

static Eu4Status execute_draw(Eu4MetalResources *resources,
                              const Eu4MetalDrawRecord *prepared,
                              id<MTLCommandBuffer> command, char *reason,
                              size_t reason_size) {
    const Eu4MetalDrawRecord &record = *prepared;
    const Eu4DrawOperation *draw = record.draw;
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
    const Eu4Target *target = &current_targets(resources)[draw->target];
    const Eu4MetalTargetEntry &target_entry = resources->targets[draw->target];
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    apply_attachment(pass.colorAttachments[0], target_entry.color, target_entry.color_defined);
    if (target_entry.depth_present) {
        apply_attachment(pass.depthAttachment, target_entry.depth, target_entry.depth_defined);
    }
    if (target_entry.stencil_present) {
        apply_attachment(pass.stencilAttachment, target_entry.stencil, target_entry.stencil_defined);
    }
    id<MTLRenderCommandEncoder> encoder =
        [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal render encoder could not be created");
    }
    const Eu4MetalPipelineEntry &pipeline = resources->pipelines[record.pipeline];
    const Eu4MetalProgramState &program = resources->programs[draw->program];
    [encoder setRenderPipelineState:pipeline.state];
    if (record.depth_stencil != nil) {
        [encoder setDepthStencilState:record.depth_stencil];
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
        if (binding.constant) {
            [encoder setVertexBytes:binding.constant_value
                             length:sizeof(binding.constant_value)
                            atIndex:binding.binding];
        } else {
            [encoder setVertexBuffer:resources->buffers[binding.buffer_index]
                             offset:0
                            atIndex:binding.binding];
        }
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
    if (record.target_sampling_stages & EU4_STAGE_VERTEX) {
        [encoder setVertexBytes:record.target_sampling length:sizeof(record.target_sampling)
                        atIndex:EU4_METAL_TARGET_SAMPLING_BINDING];
    }
    if (record.target_sampling_stages & EU4_STAGE_FRAGMENT) {
        [encoder setFragmentBytes:record.target_sampling length:sizeof(record.target_sampling)
                          atIndex:EU4_METAL_TARGET_SAMPLING_BINDING];
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const Eu4MetalSamplerSlot &slot = record.sampled[unit];
        if (slot.texture_index == kNoTextureSlot) continue;
        if (slot.texture_index >= resources->textures.size()) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "a sampled texture is outside the table");
        }
        id<MTLTexture> texture =
            resources->textures[slot.texture_index].texture;
        if (texture == nil) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "a sampled texture is no longer live");
        }
        if ((program.description->samplers[unit].stages & EU4_STAGE_VERTEX) != 0) {
            [encoder setVertexTexture:texture atIndex:unit];
            [encoder setVertexSamplerState:slot.sampler atIndex:unit];
        }
        if ((program.description->samplers[unit].stages & EU4_STAGE_FRAGMENT) != 0) {
            [encoder setFragmentTexture:texture atIndex:unit];
            [encoder setFragmentSamplerState:slot.sampler atIndex:unit];
        }
    }
    MTLPrimitiveType primitive = primitive_type(draw->draw.mode);
    if ((int)primitive < 0) {
        [encoder endEncoding];
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "admitted draw mode has no Metal primitive");
    }
    if (draw->draw.indexed) {
        id<MTLBuffer> indexes =
            resources->buffers[draw->draw.index_buffer];
        if (indexes == nil) {
            [encoder endEncoding];
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the prepared index buffer is unavailable");
        }
        [encoder drawIndexedPrimitives:primitive
                            indexCount:draw->draw.count
                             indexType:record.index_type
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

static Eu4Status execute_clear_op(Eu4MetalResources *resources, const Eu4Clear *clear,
                                  const Eu4MetalClearRecord &record,
                                  id<MTLCommandBuffer> command, char *reason,
                                  size_t reason_size) {
    Eu4Status status = ensure_target_initialized(resources, clear->target,
                                                 command, reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Target *target =
        &current_targets(resources)[clear->target];
    Eu4MetalTargetEntry &target_entry = resources->targets[clear->target];
    if ((record.clear_depth || record.clear_stencil) &&
        (target_entry.depth_present || target_entry.stencil_present)) {
        MTLRenderPassDescriptor *pass =
            [MTLRenderPassDescriptor renderPassDescriptor];
        if (target_entry.depth_present) {
            if (record.clear_depth) {
                pass.depthAttachment.texture = target_entry.depth;
                pass.depthAttachment.storeAction = MTLStoreActionStore;
                pass.depthAttachment.loadAction = MTLLoadActionClear;
                pass.depthAttachment.clearDepth = clear->depth;
            } else {
                apply_attachment(pass.depthAttachment, target_entry.depth,
                                 target_entry.depth_defined);
            }
        }
        if (target_entry.stencil_present) {
            if (record.clear_stencil) {
                pass.stencilAttachment.texture = target_entry.stencil;
                pass.stencilAttachment.storeAction = MTLStoreActionStore;
                pass.stencilAttachment.loadAction = MTLLoadActionClear;
                pass.stencilAttachment.clearStencil =
                    (uint32_t)(clear->stencil & 0xFF);
            } else {
                apply_attachment(pass.stencilAttachment, target_entry.stencil,
                                 target_entry.stencil_defined);
            }
        }
        id<MTLRenderCommandEncoder> encoder =
            [command renderCommandEncoderWithDescriptor:pass];
        if (encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the depth/stencil clear encoder could not be created");
        }
        [encoder endEncoding];
        target_entry.depth_defined |= record.clear_depth;
        target_entry.stencil_defined |= record.clear_stencil;
    }
    if (record.color == EU4_METAL_CLEAR_NONE) return EU4_OK;
    if (record.color == EU4_METAL_CLEAR_FAST) {
        MTLRenderPassDescriptor *pass =
            [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = target_entry.color;
        pass.colorAttachments[0].loadAction = MTLLoadActionClear;
        pass.colorAttachments[0].clearColor =
            MTLClearColorMake(clear->color[0], clear->color[1], clear->color[2],
                              target_entry.color_alpha_absent ? 1.0
                                                              : clear->color[3]);
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLRenderCommandEncoder> encoder =
            [command renderCommandEncoderWithDescriptor:pass];
        if (encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the colour clear encoder could not be created");
        }
        [encoder endEncoding];
        target_entry.color_defined = true;
        return EU4_OK;
    }
    if (record.color != EU4_METAL_CLEAR_DRAW) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a recorded clear has no executable colour path");
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    apply_attachment(pass.colorAttachments[0], target_entry.color, target_entry.color_defined);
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
    [encoder setFragmentBytes:clear->color length:sizeof(float) * 4u
                      atIndex:0];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [encoder endEncoding];
    return EU4_OK;
}

static Eu4Status execute_update(Eu4MetalResources *resources,
                                const Eu4Operation *operation,
                                const Eu4MetalUpdateRecord *prepared,
                                id<MTLCommandBuffer> command, char *reason,
                                size_t reason_size) {
    const Eu4MetalUpdateRecord &record = *prepared;
    if (record.texture_source != nil) {
        id<MTLBlitCommandEncoder> texture_encoder = [command blitCommandEncoder];
        if (texture_encoder == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the Metal blit encoder could not be created");
        }
        [texture_encoder
            copyFromTexture:record.texture_source
              sourceSlice:0
              sourceLevel:0
             sourceOrigin:MTLOriginMake(0, 0, 0)
               sourceSize:MTLSizeMake(record.width, record.height, 1)
                toTexture:resources->textures[record.texture].texture
       destinationSlice:0
       destinationLevel:(NSUInteger)record.level
      destinationOrigin:MTLOriginMake(0, 0, 0)];
        [texture_encoder endEncoding];
        return EU4_OK;
    }
    const Eu4BufferUpdate *update = &operation->value.buffer_update;
    if (update->data.size == 0) return EU4_OK;
    id<MTLBlitCommandEncoder> encoder = [command blitCommandEncoder];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal blit encoder could not be created");
    }
    [encoder copyFromBuffer:record.source
               sourceOffset:0
                   toBuffer:resources->buffers[update->buffer]
          destinationOffset:update->offset
                       size:update->data.size];
    [encoder endEncoding];
    return EU4_OK;
}

/* ------------------------------------------------------------------------- */
/* Admission and lifecycle                                                    */

/* Descriptor-based recorded-clear admission, shared with preparation. */
static Eu4Status check_clear_supported(const Eu4Target *target,
                                       const Eu4Clear *clear, char *reason,
                                       size_t reason_size) {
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
                      eu4_gfx_scissor_covers_target(clear->state.scissor_box,
                                                    target->width,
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

static Eu4Status check_sampler_descriptors(Eu4MetalResources *resources,
                                           char *reason, size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation->value.draw;
        const bool captured = !resources->programs[draw->program].reconstructed;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            const Eu4TextureBinding *binding = &draw->texture_bindings[j];
            if (binding->unit > EU4_METAL_MAX_SAMPLER_INDEX) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture unit %u is outside the Metal domain",
                                  binding->unit);
            }
            Eu4MetalSamplerConfig config;
            Eu4Status status = validate_sampler_descriptor(
                resources, binding, captured, &config, reason, reason_size);
            if (status != EU4_OK) return status;
        }
    }
    return EU4_OK;
}

/* One shared single-sample colour texture copy core used by both
 * EU4_OP_TRANSFER and metal_incremental_resolve_texture. */
static Eu4Status encode_color_texture_copy(
    id<MTLCommandBuffer> command, id<MTLTexture> source, uint32_t sx,
    uint32_t sy, uint32_t width, uint32_t height, id<MTLTexture> destination,
    uint32_t dst_level, uint32_t dx, uint32_t dy, char *reason,
    size_t reason_size) {
    id<MTLBlitCommandEncoder> encoder = [command blitCommandEncoder];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the Metal blit encoder could not be created");
    }
    [encoder copyFromTexture:source
                 sourceSlice:0
                 sourceLevel:0
                sourceOrigin:MTLOriginMake(sx, sy, 0)
                  sourceSize:MTLSizeMake(width, height, 1)
                   toTexture:destination
            destinationSlice:0
            destinationLevel:dst_level
           destinationOrigin:MTLOriginMake(dx, dy, 0)];
    [encoder endEncoding];
    return EU4_OK;
}

static bool target_color_copy_compatible(const Eu4Target *src,
                                         const Eu4Target *dst) {
    return (src->samples == 1 || src->samples == 4) &&
           dst->samples == 1 &&
           dst->internal_format == src->internal_format;
}

static Eu4Status check_standalone_transfer(
    const Eu4Target *src, const Eu4Texture *destination,
    const Eu4Transfer *transfer, size_t i, char *reason, size_t reason_size) {
    if (src == nullptr || destination == nullptr || transfer == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "standalone transfer inputs are missing");
    }
    if (src->samples != 1 && src->samples != 4) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu source sample count is not supported on Metal", i);
    }
    if (transfer->mask != EU4_CLEAR_COLOR || transfer->scissor ||
        transfer->framebuffer_srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu depth, stencil, scissored or sRGB transfer is not implemented on Metal", i);
    }
    const Eu4TextureLevel *level = eu4_gfx_texture_level(destination, 0);
    MTLPixelFormat dst_format = MTLPixelFormatInvalid;
    if (destination->target != GL_TEXTURE_2D ||
        destination->base_level != 0 || level == nullptr ||
        level->compressed ||
        level->internal_format != src->internal_format ||
        texture_pixel_format(level, &dst_format, reason, reason_size) != EU4_OK ||
        !renderable_texture_format(dst_format)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu standalone texture transfer "
                          "requires a matching renderable 2D colour level", i);
    }
    const int32_t sw = transfer->src_rect[2] - transfer->src_rect[0];
    const int32_t sh = transfer->src_rect[3] - transfer->src_rect[1];
    const int32_t dw = transfer->dst_rect[2] - transfer->dst_rect[0];
    const int32_t dh = transfer->dst_rect[3] - transfer->dst_rect[1];
    if (sw <= 0 || sh <= 0 || sw != dw || sh != dh) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu scaled or flipped transfer is not implemented on Metal", i);
    }
    if (transfer->src_rect[0] != 0 || transfer->src_rect[1] != 0 ||
        transfer->dst_rect[0] != 0 || transfer->dst_rect[1] != 0 ||
        sh != src->height || dh != level->height ||
        sw > src->width || dw > level->width) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu standalone texture transfer requires "
                          "full source and destination extents for height; only "
                          "full-height left-edge copies are supported", i);
    }
    return EU4_OK;
}

static Eu4Status check_transfer_supported(Eu4MetalResources *resources,
                                          const Eu4Workload *workload,
                                          const Eu4Transfer *transfer, size_t i,
                                          char *reason, size_t reason_size) {
    if (transfer->source_target >= resources->targets.size()) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu transfers from a missing target", i);
    }
    const Eu4Target *src = &current_targets(resources)[transfer->source_target];
    int32_t dst_target_index = -1;
    if (transfer->dst_is_texture) {
        if (transfer->destination_texture >= resources->textures.size()) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu transfers to a missing texture", i);
        }
        if (transfer->destination_level != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "operation %zu nonzero destination mip transfer is not implemented on Metal", i);
        }
        dst_target_index = resources->textures[transfer->destination_texture].owner_target;
        if (dst_target_index < 0) {
            if (transfer->destination_texture >= workload->texture_count) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu transfers to a missing texture", i);
            }
            return check_standalone_transfer(
                src, &workload->textures[transfer->destination_texture],
                transfer, i, reason, reason_size);
        }
    } else {
        if (transfer->destination_target >= resources->targets.size()) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu transfers to a missing target", i);
        }
        dst_target_index = (int32_t)transfer->destination_target;
    }
    if (src->samples != 1 && src->samples != 4) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu source sample count is not supported on Metal", i);
    }
    if (transfer->mask != EU4_CLEAR_COLOR || transfer->scissor ||
        transfer->framebuffer_srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu depth, stencil, scissored or sRGB transfer is not implemented on Metal", i);
    }
    const int32_t sw = transfer->src_rect[2] - transfer->src_rect[0];
    const int32_t sh = transfer->src_rect[3] - transfer->src_rect[1];
    const int32_t dw = transfer->dst_rect[2] - transfer->dst_rect[0];
    const int32_t dh = transfer->dst_rect[3] - transfer->dst_rect[1];
    if (sw <= 0 || sh <= 0 || sw != dw || sh != dh) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu scaled or flipped transfer is not implemented on Metal", i);
    }
    const Eu4Target *dst = &current_targets(resources)[dst_target_index];
    if (!target_color_copy_compatible(src, dst)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "operation %zu transfer target formats or sample counts are incompatible on Metal", i);
    }
    return EU4_OK;
}

/* Shared target-to-target colour copy for ordered EU4_OP_TRANSFER and
 * metal_incremental_resolve_texture. Initializes any pending source and
 * destination attachment state before encoding the blit so deferred clears
 * (including depth/stencil-backed targets) never overwrite transferred pixels. */
static Eu4Status encode_target_color_copy(
    Eu4MetalResources *resources, uint32_t src_index, uint32_t dst_index,
    uint32_t sx, uint32_t sy, uint32_t width, uint32_t height, uint32_t dx,
    uint32_t dy, bool full, id<MTLCommandBuffer> command, char *reason,
    size_t reason_size) {
    Eu4Status status = ensure_target_initialized(resources, src_index, command,
                                                 reason, reason_size);
    if (status != EU4_OK) return status;
    status = ensure_target_initialized(resources, dst_index, command, reason,
                                       reason_size);
    if (status != EU4_OK) return status;
    Eu4MetalTargetEntry &src_entry = resources->targets[src_index];
    Eu4MetalTargetEntry &dst_entry = resources->targets[dst_index];
    if (!src_entry.color_defined || (!full && !dst_entry.color_defined)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "transfer requires defined source and partial destination contents");
    }
    const Eu4Target *src_definition = &current_targets(resources)[src_index];
    id<MTLTexture> source = src_entry.color;
    if (src_definition->samples > 1) {
        status = resolve_multisample_target(resources, src_index, command,
                                            reason, reason_size);
        if (status != EU4_OK) return status;
        source = src_entry.resolve;
    }
    status = encode_color_texture_copy(command, source, sx, sy, width,
                                       height, dst_entry.color, 0, dx, dy,
                                       reason, reason_size);
    if (status != EU4_OK) return status;
    if (full) dst_entry.color_defined = true;
    return EU4_OK;
}

static Eu4Status encode_target_to_standalone(
    Eu4MetalResources *resources, uint32_t src_index, uint32_t dst_texture_index,
    uint32_t width, uint32_t height, bool full, id<MTLCommandBuffer> command,
    char *reason, size_t reason_size) {
    Eu4Status status = ensure_target_initialized(resources, src_index, command,
                                                 reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Target *source_definition = &current_targets(resources)[src_index];
    Eu4MetalTargetEntry &source_entry = resources->targets[src_index];
    if (!source_entry.color_defined) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "transfer requires defined source colour contents");
    }
    id<MTLTexture> source = source_entry.color;
    if (source_definition->samples > 1) {
        status = resolve_multisample_target(resources, src_index, command,
                                            reason, reason_size);
        if (status != EU4_OK) return status;
        source = source_entry.resolve;
    }
    id<MTLTexture> destination = resources->textures[dst_texture_index].texture;
    if (destination == nil || destination.textureType != MTLTextureType2D ||
        destination.sampleCount != 1 || width > destination.width ||
        height > destination.height) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the standalone transfer destination is unavailable");
    }
    uint32_t copy_pipeline = 0;
    status = ensure_copy_pipeline(resources, destination.pixelFormat,
                                  &copy_pipeline, reason, reason_size);
    if (status != EU4_OK) return status;
    status = ensure_copy_sampler(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = destination;
    pass.colorAttachments[0].level = 0;
    pass.colorAttachments[0].slice = 0;
    pass.colorAttachments[0].loadAction = full ? MTLLoadActionDontCare
                                              : MTLLoadActionLoad;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> encoder =
        [command renderCommandEncoderWithDescriptor:pass];
    if (encoder == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the standalone texture copy encoder could not be created");
    }
    [encoder setRenderPipelineState:
        resources->copy_pipelines[copy_pipeline].state];
    [encoder setViewport:(MTLViewport){0, 0, (double)width, (double)height,
                                       0.0, 1.0}];
    [encoder setScissorRect:(MTLScissorRect){0, 0, width, height}];
    [encoder setFragmentTexture:source atIndex:0];
    [encoder setFragmentSamplerState:resources->copy_sampler atIndex:0];
    const float source_rect[4] = {0.0f, 0.0f,
        (float)width / (float)source.width,
        (float)height / (float)source.height};
    [encoder setFragmentBytes:source_rect length:sizeof source_rect atIndex:0];
    [encoder drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0
                vertexCount:3];
    [encoder endEncoding];
    return EU4_OK;
}

static Eu4Status execute_transfer(Eu4MetalResources *resources,
                                  const Eu4Transfer *transfer,
                                  id<MTLCommandBuffer> command, char *reason,
                                  size_t reason_size) {
    if (transfer->dst_is_texture &&
        resources->textures[transfer->destination_texture].owner_target < 0) {
        const uint32_t width = (uint32_t)(transfer->dst_rect[2] -
                                          transfer->dst_rect[0]);
        const uint32_t height = (uint32_t)(transfer->dst_rect[3] -
                                           transfer->dst_rect[1]);
        id<MTLTexture> destination =
            resources->textures[transfer->destination_texture].texture;
        if (destination == nil) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "the standalone transfer destination is unavailable");
        }
        const bool full = eu4_gfx_transfer_covers_extent(
            transfer->dst_rect, false, NULL, destination.width,
            destination.height);
        return encode_target_to_standalone(
            resources, transfer->source_target, transfer->destination_texture,
            width, height, full, command, reason, reason_size);
    }
    const uint32_t dst_index = transfer->dst_is_texture
        ? (uint32_t)resources->textures[transfer->destination_texture].owner_target
        : transfer->destination_target;
    const Eu4Target *src = &current_targets(resources)[transfer->source_target];
    const Eu4Target *dst = &current_targets(resources)[dst_index];
    const bool full = eu4_gfx_transfer_covers_extent(
        transfer->dst_rect, false, NULL, dst->width, dst->height);
    const uint32_t width = (uint32_t)(transfer->src_rect[2] - transfer->src_rect[0]);
    const uint32_t height = (uint32_t)(transfer->src_rect[3] - transfer->src_rect[1]);
    const uint32_t sx = (uint32_t)transfer->src_rect[0];
    const uint32_t sy = src->height - (uint32_t)transfer->src_rect[3];
    const uint32_t dx = (uint32_t)transfer->dst_rect[0];
    const uint32_t dy = dst->height - (uint32_t)transfer->dst_rect[3];
    return encode_target_color_copy(resources, transfer->source_target,
                                    dst_index, sx, sy, width, height, dx, dy,
                                    full, command, reason, reason_size);
}

static Eu4Status check_operation(Eu4MetalResources *resources,
                                 const Eu4Workload *workload,
                                 const Eu4Operation *operation, size_t i,
                                 char *reason, size_t reason_size) {
        if (operation->kind == EU4_OP_DRAW) {
            const Eu4DrawOperation *draw = &operation->value.draw;
            if (draw->target >= resources->targets.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu draws to a missing target", i);
            }
            if (draw->program >= resources->programs.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu draws with a missing program", i);
            }
            const Eu4Target *target = &current_targets(resources)[draw->target];
            const Eu4Program *source = &current_programs(resources)[draw->program];
            const auto &entry = resources->targets[draw->target];
            if ((draw->state.blend && !entry.color_defined) ||
                (draw->state.depth_test && entry.depth_present && !entry.depth_defined) ||
                (draw->state.stencil_test && entry.stencil_present && !entry.stencil_defined)) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "draw requires defined target attachments");
            }
            const Eu4MetalProgramState &program = resources->programs[draw->program];
            Eu4Status status = check_supported_state(draw, target,
                                                     program.reconstructed, reason,
                                                     reason_size);
            if (status != EU4_OK) return status;
            for (size_t j = 0; j < draw->texture_binding_count; j++) {
                const Eu4TextureBinding *binding = &draw->texture_bindings[j];
                const int32_t owner = resources->textures[binding->texture_index].owner_target;
                if (owner >= 0 && !resources->targets[owner].color_defined) {
                    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                      "sampling requires defined target colour contents");
                }
                const Eu4Texture *texture =
                    &workload->textures[binding->texture_index];
                const bool cube =
                    binding->unit <= EU4_METAL_MAX_SAMPLER_INDEX &&
                    program.description->samplers[binding->unit].cube;
                const uint32_t expected = cube ? 0x8513u : 0x0DE1u;
                if (texture->target != expected) {
                    return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                      "texture unit %u binds a target the program "
                                      "does not sample", binding->unit);
                }
            }
            status = check_program_workload(workload, resources, draw, source,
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
        } else if (operation->kind == EU4_OP_CLEAR) {
            const Eu4Clear *clear = &operation->value.clear;
            if (clear->target >= resources->targets.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu clears a missing target", i);
            }
            Eu4Status status = check_clear_supported(
                &current_targets(resources)[clear->target], clear, reason, reason_size);
            if (status != EU4_OK) return status;
        } else if (operation->kind == EU4_OP_FRAME) {
            /* A frame boundary is submitted by the adapter; it carries no
               state of its own. */
        } else if (operation->kind == EU4_OP_TRANSFER) {
            Eu4Status status = check_transfer_supported(
                resources, workload, &operation->value.transfer, i, reason,
                reason_size);
            if (status != EU4_OK) return status;
        } else if (operation->kind == EU4_OP_BUFFER_DESTROY ||
                   operation->kind == EU4_OP_BUFFER_RECREATE) {
            uint32_t buffer = operation->kind == EU4_OP_BUFFER_DESTROY
                ? operation->value.buffer_destroy.buffer
                : operation->value.buffer_recreate.buffer;
            if (buffer >= workload->buffer_count) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu names a missing buffer", i);
            }
        } else if (operation->kind == EU4_OP_TEXTURE_DESTROY ||
                   operation->kind == EU4_OP_TEXTURE_RECREATE) {
            uint32_t texture = operation->kind == EU4_OP_TEXTURE_DESTROY
                ? operation->value.texture_destroy.texture
                : operation->value.texture_recreate.texture;
            if (texture >= workload->texture_count) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu names a missing texture", i);
            }
        } else if (operation->kind == EU4_OP_TEXTURE_UPDATE) {
            const Eu4TextureUpdate *update = &operation->value.texture_update;
            if (update->texture >= resources->textures.size()) {
                return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                                  "operation %zu updates a missing texture", i);
            }
            if (resources->textures[update->texture].owner_target >= 0) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "operation %zu updates a target-backed texture", i);
            }
        } else if (operation->kind == EU4_OP_BUFFER_UPDATE) {
            const Eu4BufferUpdate *update = &operation->value.buffer_update;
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
    return EU4_OK;
}

static Eu4Status check_operations(Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    for (size_t i = 0; i < workload->operation_count; i++) {
        Eu4Status status = check_operation(resources, workload,
                                           &workload->operations[i], i, reason,
                                           reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

Eu4Status metal_prepare_observed(id<MTLDevice> device, const Eu4Workload *workload,
                                const Eu4MetalProgram *const *programs, size_t program_count,
                                const Eu4ObservationSchedule *schedule, Eu4MetalResources **out,
                                char *reason, size_t reason_size) {
    if (device == nil || workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload or Metal device was supplied");
    }
    *out = NULL;
    const size_t expected_programs = workload->program_count;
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
    resources->targets.resize(workload->target_count);
    resources->programs.resize(expected_programs);
    Eu4Status status = prepare_texture_ownership(resources, reason, reason_size);
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }

    /* Admit program identity before any GPU object exists. */
    std::vector<bool> used_programs(expected_programs, false);
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind == EU4_OP_DRAW &&
            operation->value.draw.program < expected_programs) {
            used_programs[operation->value.draw.program] = true;
        }
    }
    for (size_t i = 0; i < expected_programs; i++) {
        if (!used_programs[i]) continue;
        const Eu4MetalProgram *supplied =
            programs != NULL ? programs[i] : NULL;
        const Eu4Program *source = &current_programs(resources)[i];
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
    for (size_t i = 0; status == EU4_OK &&
                       i < resources->targets.size(); i++) {
        status = check_target_supported(
            &current_targets(resources)[i], i, reason, reason_size);
    }
    if (status == EU4_OK) status = check_operations(resources, reason, reason_size);
    if (status == EU4_OK) status = check_texture_capabilities(resources, schedule, reason, reason_size);
    if (status == EU4_OK) status = check_sampler_descriptors(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_buffers(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_targets(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_textures(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_programs(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_draws(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_clears(resources, reason, reason_size);
    if (status == EU4_OK) status = prepare_updates(resources, reason, reason_size);
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }
    resources->supplied_programs.assign(workload->program_count, nullptr);
    for (size_t i = 0; i < workload->program_count; i++) {
        resources->supplied_programs[i] = programs != NULL ? programs[i] : nullptr;
    }
    resources->seed_buffer_count = workload->buffer_count;
    resources->seed_texture_count = workload->texture_count;
    if (workload->buffer_count != 0) {
        resources->buffer_descriptors.assign(workload->buffers,
                                             workload->buffers + workload->buffer_count);
    }
    resources->buffer_alive.assign(workload->buffer_count, 1);
    if (workload->texture_count != 0) {
        resources->texture_descriptors.assign(workload->textures,
                                              workload->textures + workload->texture_count);
    }
    resources->texture_alive.assign(workload->texture_count, 1);
    *out = resources;
    return EU4_OK;
}

Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *const *programs, size_t program_count,
                        Eu4MetalResources **out, char *reason, size_t reason_size) {
    return metal_prepare_observed(device, workload, programs, program_count, nullptr,
                                  out, reason, reason_size);
}

static Eu4Status execute_lifecycle(Eu4MetalResources *resources,
                                     const Eu4Operation *operation,
                                     const Eu4Texture *textures,
                                     size_t texture_count, char *reason,
                                     size_t reason_size) {
    if (operation->kind == EU4_OP_BUFFER_DESTROY) {
        uint32_t buffer = operation->value.buffer_destroy.buffer;
        if (buffer < resources->buffers.size()) resources->buffers[buffer] = nil;
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_RECREATE) {
        const Eu4BufferRecreate *recreate = &operation->value.buffer_recreate;
        if (recreate->buffer >= resources->buffers.size()) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the recreated buffer is outside the table");
        }
        id<MTLBuffer> buffer = make_buffer(resources, recreate->data, reason,
                                           reason_size);
        if (buffer == nil) return EU4_EXECUTION_ERROR;
        resources->buffers[recreate->buffer] = buffer;
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
        uint32_t texture = operation->value.texture_destroy.texture;
        if (texture < resources->textures.size()) {
            resources->textures[texture].texture = nil;
        }
        return EU4_OK;
    }
    if (operation->kind != EU4_OP_TEXTURE_RECREATE) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation kind is not executable");
    }
    const Eu4TextureRecreate *recreate = &operation->value.texture_recreate;
    if (recreate->texture >= resources->textures.size() ||
        recreate->texture >= texture_count) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the recreated texture is outside the table");
    }
    Eu4Texture local = textures[recreate->texture];
    if (local.level_count != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "a texture recreate requires single-level storage");
    }
    Eu4TextureLevel level = local.levels[0];
    level.data = recreate->data;
    local.levels = &level;
    resources->textures[recreate->texture].texture = nil;
    return prepare_texture_resource(resources, recreate->texture, &local, reason,
                                    reason_size);
}

Eu4Status metal_prepare_incremental(id<MTLDevice> device,
                                   const Eu4Workload *workload,
                                   const Eu4MetalProgram *const *programs,
                                   size_t program_count,
                                   Eu4MetalResources **out, char *reason,
                                   size_t reason_size) {
    if (out != NULL) *out = NULL;
    Eu4Status status = eu4_workload_admit_seed(workload, reason, reason_size);
    if (status == EU4_OK) {
        status = metal_prepare(device, workload, programs, program_count, out,
                               reason, reason_size);
    }
    if (status != EU4_OK) return status;
    auto *resources = *out;
    try {
        if (workload->target_count != 0) {
            resources->target_descriptors.assign(
                workload->targets, workload->targets + workload->target_count);
            resources->target_alive.assign(workload->target_count, 1);
        }
        if (workload->program_count != 0) {
            resources->program_descriptors.assign(
                workload->programs, workload->programs + workload->program_count);
        }
    } catch (const std::exception &) {
        metal_release(resources);
        *out = nullptr;
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "could not allocate the incremental descriptor tables");
    }
    resources->incremental = true;
    return EU4_OK;
}

Eu4Status metal_execute_operation(Eu4MetalResources *resources, size_t index,
                                  id<MTLCommandBuffer> command, char *reason,
                                  size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload or command buffer was supplied");
    }
    if (resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "an incremental execution cannot use the ordered entry");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; no later operation is admitted");
    }
    const size_t operations =
        resources->workload->operation_count;
    if (index >= operations || index != resources->next_operation) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu is not the next admissible operation", index);
    }
    const Eu4Operation *operation = &resources->workload->operations[index];
    if (operation->kind == EU4_OP_FRAME && index + 1 != operations) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "an interior frame boundary requires the frame transition");
    }
    Eu4Status status = bind_command_buffer(resources, command, reason,
                                           reason_size);
    if (status != EU4_OK) return status;
    char detail[512] = {0};
    if (operation->kind == EU4_OP_DRAW) {
        status = execute_draw(resources, &resources->draw_records[index], command,
                              detail, sizeof(detail));
    } else if (operation->kind == EU4_OP_CLEAR) {
        status = execute_clear_op(resources, &operation->value.clear,
                                  resources->clear_records[index], command, detail,
                                  sizeof(detail));
    } else if (operation->kind == EU4_OP_BUFFER_UPDATE ||
               operation->kind == EU4_OP_TEXTURE_UPDATE) {
        status = execute_update(resources, operation,
                                &resources->update_records[index], command,
                                detail, sizeof(detail));
    } else if (operation->kind == EU4_OP_BUFFER_DESTROY ||
               operation->kind == EU4_OP_BUFFER_RECREATE ||
               operation->kind == EU4_OP_TEXTURE_DESTROY ||
               operation->kind == EU4_OP_TEXTURE_RECREATE) {
        status = execute_lifecycle(resources, operation,
                                   resources->workload->textures,
                                   resources->workload->texture_count, detail,
                                   sizeof(detail));
    } else if (operation->kind == EU4_OP_FRAME) {
        status = EU4_OK;
    } else if (operation->kind == EU4_OP_TRANSFER) {
        status = execute_transfer(resources, &operation->value.transfer,
                                  command, detail, sizeof(detail));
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

static Eu4Status check_incremental_context(const Eu4MetalResources *resources,
                                          char *reason, size_t reason_size) {
    if (resources == nullptr || !resources->incremental || resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "a usable incremental context is required");
    }
    return EU4_OK;
}

template <typename Table>
static void reserve_slot(Table &table) {
    if (table.size() == table.capacity()) {
        table.reserve(table.size() + std::max<size_t>(1, table.size() / 2));
    }
}

template <typename... Tables>
static bool reserve_incremental_slots(Tables &...tables) {
    try {
        (reserve_slot(tables), ...);
        return true;
    } catch (const std::exception &) {
        return false;
    }
}

static Eu4Status incremental_allocation_failed(char *reason, size_t reason_size) {
    return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                      "could not allocate incremental resource storage");
}

Eu4Status metal_incremental_create_buffer(Eu4MetalResources *resources,
                                          Eu4Bytes payload, bool index_buffer,
                                          uint32_t *index, char *reason,
                                          size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (index == nullptr || (payload.size != 0 && payload.data == nullptr)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the buffer payload or output index is invalid");
    }
    if (resources->buffers.size() >= UINT32_MAX) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the buffer table is full");
    }
    if (!reserve_incremental_slots(resources->buffers, resources->buffer_descriptors,
                                   resources->buffer_alive)) {
        return incremental_allocation_failed(reason, reason_size);
    }
    uint8_t *effective = NULL;
    if (index_buffer && payload.size > 0) {
        effective = (uint8_t *)malloc(payload.size);
        if (effective == NULL) {
            return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                              "out of memory");
        }
        memcpy(effective, payload.data, payload.size);
    }
    id<MTLBuffer> buffer = make_buffer(resources, payload, reason,
                                       reason_size);
    if (buffer == nil && payload.size != 0) {
        free(effective);
        return EU4_EXECUTION_ERROR;
    }
    Eu4Buffer descriptor = {};
    descriptor.bytes.data = effective;
    descriptor.bytes.size = payload.size;
    const size_t next = resources->buffers.size();
    resources->buffers.push_back(buffer);
    resources->buffer_descriptors.push_back(descriptor);
    resources->buffer_alive.push_back(1);
    *index = (uint32_t)next;
    return EU4_OK;
}

Eu4Status metal_incremental_create_texture(Eu4MetalResources *resources,
                                           const Eu4Texture *texture,
                                           uint32_t *index, char *reason,
                                           size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (index == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no texture output index was supplied");
    }
    status = eu4_workload_admit_texture(texture, reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4TextureLevel *base = eu4_gfx_texture_level(texture, 0);
    MTLPixelFormat format = MTLPixelFormatInvalid;
    status = texture_pixel_format(base, &format, reason, reason_size);
    if (status != EU4_OK) return status;
    if (bc_texture_format(format) &&
        resources->device.supportsBCTextureCompression == NO) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal device does not support BC textures");
    }
    if (resources->textures.size() >= UINT32_MAX) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the texture table is full");
    }
    if (!reserve_incremental_slots(resources->textures, resources->texture_depths,
                                   resources->texture_descriptors, resources->texture_alive)) {
        return incremental_allocation_failed(reason, reason_size);
    }
    Eu4Texture copy = *texture;
    copy.levels = (Eu4TextureLevel *)malloc(texture->level_count *
                                            sizeof(Eu4TextureLevel));
    if (copy.levels == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "out of memory");
    }
    memcpy((void *)copy.levels, texture->levels,
           texture->level_count * sizeof(Eu4TextureLevel));
    const size_t next = resources->textures.size();
    Eu4MetalTextureEntry entry;
    entry.format = format;
    entry.owner_target = -1;
    resources->textures.push_back(entry);
    resources->texture_depths.push_back(0);
    status = prepare_texture_resource(resources, next, &copy, reason,
                                      reason_size);
    if (status != EU4_OK) {
        free((void *)copy.levels);
        resources->textures.pop_back();
        resources->texture_depths.pop_back();
        return status;
    }
    /* The native texture owns its contents; only the level extents remain. */
    for (size_t level = 0; level < copy.level_count; level++) {
        ((Eu4TextureLevel *)&copy.levels[level])->data.data = NULL;
    }
    resources->texture_descriptors.push_back(copy);
    resources->texture_alive.push_back(1);
    *index = (uint32_t)next;
    return EU4_OK;
}

Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (index == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no program output index was supplied");
    }
    status = eu4_workload_admit_program(program, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4MetalProgramState state;
    status = resolve_program(program, metal_program, &state.description,
                             &state.reconstructed, reason, reason_size);
    if (status != EU4_OK) return status;
    const size_t next = resources->programs.size();
    if (next >= UINT32_MAX) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED, "the program table is full");
    }
    if (!reserve_incremental_slots(resources->programs, resources->program_descriptors,
                                   resources->owned_programs)) {
        return incremental_allocation_failed(reason, reason_size);
    }
    try {
        auto owned = std::make_unique<Eu4MetalOwnedProgram>();
        Eu4Program descriptor = *program;
        descriptor.vertex = owned->copy(program->vertex);
        descriptor.fragment = owned->copy(program->fragment);
        if (program->constant_count != 0) {
            owned->constants.assign(program->constants,
                                    program->constants + program->constant_count);
            for (auto &constant : owned->constants) constant.data = owned->copy(constant.data);
        }
        descriptor.constants = owned->constants.data();
        if (metal_program != nullptr) {
            owned->metal = *metal_program;
            owned->metal.vertex = owned->copy(metal_program->vertex);
            owned->metal.fragment =
                metal_program->fragment.data == metal_program->vertex.data &&
                metal_program->fragment.size == metal_program->vertex.size
                    ? owned->metal.vertex : owned->copy(metal_program->fragment);
            if (metal_program->uniform_count != 0) {
                owned->uniforms.assign(metal_program->uniforms,
                                       metal_program->uniforms + metal_program->uniform_count);
            }
            owned->metal.uniforms = owned->uniforms.data();
            state.description = &owned->metal;
        }
        resources->owned_programs.push_back(std::move(owned));
        resources->program_descriptors.push_back(descriptor);
        resources->programs.push_back(std::move(state));
    } catch (const std::exception &) {
        return incremental_allocation_failed(reason, reason_size);
    }
    *index = (uint32_t)next;
    return EU4_OK;
}

Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target, bool sampleable,
    uint32_t *target_index, int32_t *color_texture_index, char *reason,
    size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (target_index == nullptr || color_texture_index == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target and colour output indices are required");
    }
    status = eu4_workload_admit_target(target, true, reason, reason_size);
    if (status != EU4_OK) return status;
    const size_t next = resources->targets.size();
    const size_t texture = resources->textures.size();
    if (next >= UINT32_MAX || (sampleable && (next > INT32_MAX || texture > INT32_MAX))) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the target or colour texture table is full");
    }
    Eu4Target descriptor = *target;
    if (sampleable) descriptor.color_texture = (int32_t)texture;
    status = check_target_supported(&descriptor, next, reason, reason_size);
    if (status != EU4_OK) return status;
    if (!reserve_incremental_slots(resources->targets, resources->target_descriptors,
                                   resources->target_alive) ||
        (sampleable && !reserve_incremental_slots(
             resources->textures, resources->texture_depths,
             resources->texture_descriptors, resources->texture_alive))) {
        return incremental_allocation_failed(reason, reason_size);
    }
    Eu4MetalTargetEntry entry;
    status = allocate_target(resources, &descriptor, next, entry, reason, reason_size);
    if (status != EU4_OK) return status;

    descriptor.initial_color = {};  /* a seed image was uploaded synchronously */
    if (sampleable) {
        resources->textures.push_back({entry.color, entry.color_format, (int32_t)next});
        resources->texture_depths.push_back(0);
        resources->texture_descriptors.push_back({.target = GL_TEXTURE_2D});
        resources->texture_alive.push_back(1);
    }
    resources->targets.push_back(std::move(entry));
    resources->target_descriptors.push_back(descriptor);
    resources->target_alive.push_back(1);
    *target_index = (uint32_t)next;
    *color_texture_index = descriptor.color_texture;
    return EU4_OK;
}

static bool target_available(Eu4MetalResources *resources, uint32_t index) {
    if (index >= resources->targets.size()) return false;
    if (!resources->incremental) return true;
    const int32_t texture = current_targets(resources)[index].color_texture;
    return resources->target_alive[index] &&
           (texture < 0 || resources->texture_alive[texture]);
}

Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t target_index, char *reason,
                                           size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (!target_available(resources, target_index)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "cannot destroy a missing or retired target");
    }
    const int32_t texture = current_targets(resources)[target_index].color_texture;
    if (texture >= 0) {
        resources->texture_alive[texture] = 0;
        resources->textures[texture].texture = nil;
    }
    resources->target_alive[target_index] = 0;
    resources->targets[target_index] = {};
    return EU4_OK;
}

Eu4Status metal_incremental_encode_target_readback(
    Eu4MetalResources *resources, uint32_t target_index,
    id<MTLCommandBuffer> command, id<MTLBuffer> *buffer_out,
    NSString **layout, char *reason, size_t reason_size) {
    if (buffer_out == nullptr || layout == nullptr) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target readback outputs are missing");
    }
    *buffer_out = nil;
    *layout = nil;
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target readback is missing a command buffer");
    }
    if (!target_available(resources, target_index)) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target readback references an unavailable target");
    }
    status = check_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    status = bind_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    status = ensure_target_initialized(resources, target_index, command,
                                       reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Target *definition = &current_targets(resources)[target_index];
    Eu4MetalTargetEntry &entry = resources->targets[target_index];
    if (!entry.color_defined) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target readback colour contents are undefined");
    }
    id<MTLTexture> texture = entry.color;
    if (definition->samples > 1) {
        status = resolve_multisample_target(resources, target_index, command,
                                            reason, reason_size);
        if (status != EU4_OK) return status;
        texture = entry.resolve;
    }
    if (texture == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "target readback texture is missing");
    }
    return eu4_metal_encode_readback(command, texture, 0, (uint32_t)texture.width,
                                     (uint32_t)texture.height, buffer_out,
                                     layout, reason, reason_size);
}

Eu4Status metal_incremental_resolve_texture(
    Eu4MetalResources *resources, uint32_t target_index, uint32_t texture_index,
    uint32_t width, uint32_t height, id<MTLCommandBuffer> command, char *reason,
    size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the resolve is missing a command buffer");
    }
    if (!target_available(resources, target_index)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve render target is not available");
    }
    if (texture_index >= resources->textures.size() ||
        texture_index >= resources->texture_alive.size() ||
        !resources->texture_alive[texture_index] ||
        resources->textures[texture_index].texture == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve destination texture is not available");
    }
    const Eu4MetalTargetEntry &target = resources->targets[target_index];
    id<MTLTexture> source = target.color;
    id<MTLTexture> destination = resources->textures[texture_index].texture;
    if (source == nil || destination == nil) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve source or destination storage is missing");
    }
    if (target.color_defined == false || source == destination ||
        resources->textures[texture_index].owner_target == (int32_t)target_index) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve source and destination alias or are undefined");
    }
    const int32_t owner = resources->textures[texture_index].owner_target;
    if (owner < 0) {
        if (texture_index >= resources->texture_descriptors.size()) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "the resolve destination descriptor is missing");
        }
        const Eu4Target *src_def = &current_targets(resources)[target_index];
        const Eu4Operation synthetic =
            metal_resolve_operation(target_index, texture_index, width, height);
        Eu4Status status = check_standalone_transfer(
            src_def, &resources->texture_descriptors[texture_index],
            &synthetic.value.transfer, 0, reason, reason_size);
        if (status != EU4_OK) return status;
        status = check_incremental_context(resources, reason, reason_size);
        if (status != EU4_OK) return status;
        status = check_command_buffer(resources, command, reason, reason_size);
        if (status != EU4_OK) return status;
        status = bind_command_buffer(resources, command, reason, reason_size);
        if (status != EU4_OK) return status;
        return encode_target_to_standalone(
            resources, target_index, texture_index, width, height,
            width == destination.width && height == destination.height,
            command, reason, reason_size);
    }
    if (width == 0 || height == 0 ||
        width > source.width || width > destination.width ||
        height != source.height || height != destination.height) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve copy extent is unsupported");
    }
    if (owner >= (int32_t)resources->targets.size() ||
        (resources->incremental &&
         ((size_t)owner >= resources->target_alive.size() ||
          !resources->target_alive[owner]))) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve destination is not a live render target");
    }
    const Eu4Target *src_def = &current_targets(resources)[target_index];
    const Eu4Target *dst_def = &current_targets(resources)[owner];
    if (!target_color_copy_compatible(src_def, dst_def) ||
        source.sampleCount != src_def->samples ||
        destination.sampleCount != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "resolve target formats or sample counts are incompatible on Metal");
    }
    if (source.pixelFormat != destination.pixelFormat) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the resolve copy formats differ");
    }
    status = check_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    status = bind_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    const bool full = (width == destination.width && height == destination.height);
    return encode_target_color_copy(resources, target_index, (uint32_t)owner,
                                    0, 0, width, height, 0, 0, full, command,
                                    reason, reason_size);
}

Eu4Status metal_incremental_execute(Eu4MetalResources *resources,
                                    const Eu4Operation *operation,
                                    id<MTLCommandBuffer> command, char *reason,
                                    size_t reason_size) {
    Eu4Status status = check_incremental_context(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    if (operation == nullptr || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no incremental operation or command buffer was supplied");
    }
    Eu4Workload synthetic = *resources->workload;
    synthetic.targets = current_targets(resources);
    synthetic.target_count = resources->target_descriptors.size();
    synthetic.programs = current_programs(resources);
    synthetic.program_count = resources->program_descriptors.size();
    synthetic.buffers = resources->buffer_descriptors.data();
    synthetic.buffer_count = resources->buffer_descriptors.size();
    synthetic.textures = resources->texture_descriptors.data();
    synthetic.texture_count = resources->texture_descriptors.size();
    const bool draw_operation = operation->kind == EU4_OP_DRAW;
    const bool update_operation = operation->kind == EU4_OP_BUFFER_UPDATE ||
                                  operation->kind == EU4_OP_TEXTURE_UPDATE;
    Eu4AdmissionState state = {
        resources->buffer_descriptors.data(),
        resources->buffer_alive.data(),
        resources->texture_descriptors.data(),
        resources->texture_alive.data(),
        resources->buffer_descriptors.size(),
        resources->texture_descriptors.size(),
        false, false, nullptr, resources->target_alive.data()};
    status = eu4_workload_admit_operation(&synthetic, &state, operation, 0,
                                          nullptr, 0, reason, reason_size);
    if (status != EU4_OK) return status;
    if (draw_operation) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            if (draw->texture_bindings[j].unit > EU4_METAL_MAX_SAMPLER_INDEX) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "a sampled unit is outside the Metal domain");
            }
        }
        Eu4MetalProgramState &program = resources->programs[draw->program];
        if (program.description == nullptr) {
            const Eu4MetalProgram *supplied =
                draw->program < resources->supplied_programs.size()
                    ? resources->supplied_programs[draw->program] : nullptr;
            const Eu4MetalProgram *resolved = nullptr;
            bool reconstructed = false;
            status = resolve_program(&current_programs(resources)[draw->program],
                                     supplied, &resolved, &reconstructed, reason,
                                     reason_size);
            if (status != EU4_OK) return status;
            program.description = resolved;
            program.reconstructed = reconstructed;
        }
        /* Establish the sampler's required mip depth against the prepared
           allocation and admit the remaining sampler capabilities before any
           submission state changes. */
        const bool captured = !program.reconstructed;
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            const Eu4TextureBinding *binding = &draw->texture_bindings[j];
            int32_t depth = 0;
            status = required_mip_depth(&synthetic.textures[binding->texture_index],
                                        binding->texture_index, &binding->sampler,
                                        &depth, reason, reason_size);
            if (status != EU4_OK) return status;
            if (depth > resources->texture_depths[binding->texture_index]) {
                return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                                  "texture %u requires mip depth %d beyond its "
                                  "incremental allocation",
                                  binding->texture_index, (int)depth);
            }
            Eu4MetalSamplerConfig config;
            status = validate_sampler_descriptor(resources, binding, captured,
                                                 &config, reason, reason_size);
            if (status != EU4_OK) return status;
        }
    }
    /* Complete admission before associating the submission, then prepare the
       native program only once the derived interface is proven compatible. */
    char detail[512] = {0};
    status = check_operation(resources, &synthetic, operation, 0, detail,
                             sizeof(detail));
    if (status != EU4_OK) {
        return set_reason(reason, reason_size, status,
                          "incremental admission: %s", detail);
    }
    status = check_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4MetalClearRecord clear_record;
    if (operation->kind == EU4_OP_CLEAR) {
        const Eu4Clear *clear = &operation->value.clear;
        status = prepare_clear_op(
            resources, clear, resources->targets[clear->target].color_defined,
            clear_record, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    if (draw_operation) {
        Eu4MetalProgramState &program =
            resources->programs[operation->value.draw.program];
        if (program.vertex == nil) {
            status = prepare_program_at(resources,
                                        operation->value.draw.program, detail,
                                        sizeof(detail));
            if (status != EU4_OK) {
                program.description = nullptr;
                resources->execution_failed = true;
                return set_reason(reason, reason_size, status,
                                  "incremental preparation: %s", detail);
            }
        }
    }
    status = bind_command_buffer(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    if (operation->kind == EU4_OP_FRAME) return EU4_OK;
    if (draw_operation || update_operation) {
        if (draw_operation) {
            Eu4MetalDrawRecord record{};
            status = prepare_draw(resources, &operation->value.draw, &record,
                                  detail, sizeof(detail));
            if (status == EU4_OK) {
                status = execute_draw(resources, &record, command, detail,
                                      sizeof(detail));
            }
        } else {
            Eu4MetalUpdateRecord record{};
            status = prepare_update(resources, &synthetic, operation, &record,
                                    detail, sizeof(detail));
            if (status == EU4_OK) {
                status = execute_update(resources, operation, &record, command,
                                        detail, sizeof(detail));
            }
        }
    } else if (operation->kind == EU4_OP_CLEAR) {
        status = execute_clear_op(resources, &operation->value.clear, clear_record,
                                  command, detail, sizeof(detail));
    } else if (operation->kind == EU4_OP_TRANSFER) {
        status = execute_transfer(resources, &operation->value.transfer,
                                  command, detail, sizeof(detail));
    } else {
        status = execute_lifecycle(resources, operation,
                                   resources->texture_descriptors.data(),
                                   resources->texture_descriptors.size(), detail,
                                   sizeof(detail));
    }
    if (status != EU4_OK) {
        resources->execution_failed = true;
        return set_reason(reason, reason_size, status,
                          "incremental operation: %s", detail);
    }
    if (operation->kind == EU4_OP_BUFFER_UPDATE) {
        const Eu4BufferUpdate *update = &operation->value.buffer_update;
        if (update->buffer < resources->buffer_descriptors.size() &&
            resources->buffer_descriptors[update->buffer].bytes.data != NULL) {
            memcpy((uint8_t *)resources->buffer_descriptors[update->buffer]
                       .bytes.data + update->offset,
                   update->data.data, update->data.size);
        }
    } else if (operation->kind == EU4_OP_BUFFER_DESTROY) {
        uint32_t buffer = operation->value.buffer_destroy.buffer;
        resources->buffer_alive[buffer] = 0;
        free((void *)resources->buffer_descriptors[buffer].bytes.data);
        resources->buffer_descriptors[buffer].bytes.data = nullptr;
    } else if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
        resources->texture_alive[operation->value.texture_destroy.texture] = 0;
    }
    return EU4_OK;
}

Eu4Status metal_incremental_complete(Eu4MetalResources *resources,
                                     id<MTLCommandBuffer> command, char *reason,
                                     size_t reason_size) {
    if (resources == NULL || command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no incremental context or command buffer was supplied");
    }
    if (!resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the ordered context completes through the ordered entry");
    }
    if (resources->command == nil || resources->command != command) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the command buffer is not the one associated with this "
                          "execution");
    }
    if (command.status == MTLCommandBufferStatusError) {
        resources->execution_failed = true;
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the associated GPU submission failed");
    }
    if (command.status != MTLCommandBufferStatusCompleted) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the associated submission has not completed");
    }
    resources->command = nil;
    return EU4_OK;
}

id<MTLTexture> metal_target_texture(Eu4MetalResources *resources,
                                    uint32_t target_index) {
    if (resources == nullptr || resources->execution_failed ||
        !target_available(resources, target_index)) return nil;
    const auto &target = resources->targets[target_index];
    if (resources->incremental && (!target.color_defined ||
        (!target.initialized &&
         current_targets(resources)[target_index].initialization != EU4_ATTACHMENT_SEED))) {
        return nil;
    }
    return target.color;
}

extern "C" uint32_t metal_texture_format(Eu4MetalResources *resources,
                                          uint32_t texture_index, bool *target_backed) {
    if (!resources || texture_index >= resources->texture_descriptors.size()) return 0;
    const int32_t owner = resources->textures[texture_index].owner_target;
    *target_backed = owner >= 0;
    if (*target_backed)
        return target_available(resources, (uint32_t)owner)
            ? current_targets(resources)[owner].internal_format : 0;
    const Eu4TextureLevel *level = eu4_gfx_texture_level(&resources->texture_descriptors[texture_index], 0);
    return level ? level->internal_format : 0;
}

bool metal_target_drawable(Eu4MetalResources *resources, uint32_t target_index) {
    if (resources == nullptr || !resources->incremental ||
        target_index >= resources->target_descriptors.size())
        return false;
    return resources->target_descriptors[target_index].drawable;
}


extern "C" id<MTLTexture> metal_texture(Eu4MetalResources *resources,
                                        uint32_t texture_index) {
    if (resources == nullptr || resources->execution_failed ||
        texture_index >= resources->textures.size()) {
        return nil;
    }
    if (texture_index < resources->texture_alive.size() &&
        !resources->texture_alive[texture_index]) {
        return nil;
    }
    return resources->textures[texture_index].texture;
}

Eu4Status metal_prepare_readback(Eu4MetalResources *resources,
                                 uint32_t target_index,
                                 id<MTLCommandBuffer> command,
                                 id<MTLTexture> *texture, char *reason,
                                 size_t reason_size) {
    if (resources == NULL || command == nil || texture == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload, command buffer or readback "
                          "target was supplied");
    }
    *texture = nil;
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; readback is not admitted");
    }
    if (!target_available(resources, target_index) ||
        !resources->targets[target_index].color_defined) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "readback requires a live target with defined colour contents");
    }
    Eu4Status status = bind_command_buffer(resources, command, reason,
                                           reason_size);
    if (status != EU4_OK) return status;
    status = ensure_target_initialized(resources, target_index, command, reason,
                                       reason_size);
    if (status != EU4_OK) {
        resources->execution_failed = true;
        return status;
    }
    const Eu4Target *definition = &current_targets(resources)[target_index];
    if (definition->samples > 1) {
        status = resolve_multisample_target(resources, target_index, command,
                                            reason, reason_size);
        if (status != EU4_OK) {
            resources->execution_failed = true;
            return status;
        }
        *texture = resources->targets[target_index].resolve;
    } else {
        *texture = resources->targets[target_index].color;
    }
    return EU4_OK;
}

void metal_release(Eu4MetalResources *resources) {
    if (resources == NULL) return;
    for (size_t i = resources->seed_buffer_count;
         i < resources->buffer_descriptors.size(); i++) {
        free((void *)resources->buffer_descriptors[i].bytes.data);
    }
    for (size_t i = resources->seed_texture_count;
         i < resources->texture_descriptors.size(); i++) {
        free((void *)resources->texture_descriptors[i].levels);
    }
    delete resources;
}
