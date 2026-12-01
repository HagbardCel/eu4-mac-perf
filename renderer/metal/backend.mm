/* Metal execution of one typed draw.
 *
 * The scientific content is reconstructed from the historical qualified Metal
 * implementation: the captured Sprite Shader source pair selects the Sprite
 * program, the typed vertex layout becomes an MTLVertexDescriptor, the
 * captured blend and colour-write state become the colour attachment's
 * pipeline state, and the captured engine constant block is bound as the
 * program's uniform buffer.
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
#include "../draw_semantics.h"

#include "shaders.metal"

/* The verified original GLSL identities of the reconstructed Sprite program.
 * Admission is by shader source identity, never by case name, caller address
 * or target extent. */
static const char kSpriteVertexGLSL[] =
    "ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f";
static const char kSpriteFragmentGLSL[] =
    "117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53";

struct Eu4MetalResources {
    const Eu4Workload *workload; /* prepared resources belong to this workload */
    void *target;       /* id<MTLTexture> */
    void *texture;      /* id<MTLTexture> */
    void *vertices;     /* id<MTLBuffer> */
    void *constants;    /* id<MTLBuffer> */
    void *pipeline;     /* id<MTLRenderPipelineState> */
    void *sampler;      /* id<MTLSamplerState> */
    void *sampler_descriptor; /* id<MTLSamplerDescriptor>, configured by admission */
    uint32_t vertex_buffer;
    int32_t vertex_stride;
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

/* The captured colour image is a lower-left GL image; Metal's render target
   rows start at the top, so the seed image is uploaded flipped. Sampled
   textures keep their captured row order. */
static BOOL upload_target_image(id<MTLTexture> target, const Eu4Target *definition) {
    NSUInteger width = definition->width;
    NSUInteger rows = definition->height;
    NSUInteger row_bytes = width * 4;
    const uint8_t *source = definition->initial_color.data;
    if (definition->initial_origin == EU4_ORIGIN_TOP_LEFT) {
        [target replaceRegion:MTLRegionMake2D(0, 0, width, rows) mipmapLevel:0
                  withBytes:source bytesPerRow:row_bytes];
        return YES;
    }
    NSMutableData *flipped = [NSMutableData dataWithLength:row_bytes * rows];
    if (flipped == nil || flipped.length != row_bytes * rows) return NO;
    uint8_t *destination = (uint8_t *)flipped.mutableBytes;
    for (NSUInteger row = 0; row < rows; row++) {
        memcpy(destination + row * row_bytes,
               source + (rows - 1 - row) * row_bytes, row_bytes);
    }
    [target replaceRegion:MTLRegionMake2D(0, 0, width, rows) mipmapLevel:0
              withBytes:destination bytesPerRow:row_bytes];
    return YES;
}

/* Ordinary backend admission: the valid operations this Metal implementation
 * can execute faithfully. Common structural validation already ran; these are
 * capability limits only, checked before any Metal object is allocated. */
static Eu4Status check_supported_workload(const Eu4Workload *workload,
                                          Eu4MetalResources *resources,
                                          char *reason, size_t reason_size) {
    const Eu4State *state = &workload->state;
    const Eu4Target *target = &workload->target;
    const Eu4Program *program = &workload->program;
    if (strcmp(program->vertex_identity, kSpriteVertexGLSL) != 0 ||
        strcmp(program->fragment_identity, kSpriteFragmentGLSL) != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "no reconstructed Metal program matches this shader identity pair");
    }
    if (target->initialization != EU4_ATTACHMENT_SEED) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend reconstructs seeded attachments only");
    }
    if (target->samples != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "only single-sample Metal targets are reconstructed");
    }
    if (target->internal_format != 0x8058u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "target internal format 0x%x is not reconstructed",
                          target->internal_format);
    }
    if (target->srgb) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend does not implement sRGB targets");
    }
    for (int i = 0; i < 4; i++) {
        if (target->color_bits[i] != 8) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the Metal backend reconstructs 8-bit colour targets only");
        }
    }
    if (target->initial_layout != EU4_LAYOUT_BGRA8) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend uploads BGRA8 seed images only");
    }
    if (target->depth_bits != 0 || target->stencil_bits != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend reconstructs colour-only targets only");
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
    if (state->gl_captured && (state->polygon_mode_front != 0x1B02u ||
                               state->polygon_mode_back != 0x1B02u)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline renders filled triangles only");
    }
    if (state->polygon_offset_fill) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement polygon offset");
    }
    /* Culling is not implemented. An enabled cull state is refused unless the
       workload carries the recorded diagnostic assumption that its captured
       mode was never observed and that a qualified reference established
       rendering with culling disabled reproduces the captured image exactly.
       That assumption is valid only for the independently qualified workload;
       rendering never selects behaviour by workload identity. The original
       mode remains unknown, and nothing is established for changed geometry or
       state. */
    if (state->cull && state->cull_effect_unobserved == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal pipeline does not implement culling");
    }
    if (state->scissor) {
        const int32_t *box = state->scissor_box;
        if (box[0] < 0 || box[1] < 0 || box[2] <= 0 || box[3] <= 0 ||
            (uint64_t)box[0] + (uint64_t)box[2] > target->width ||
            (uint64_t)box[1] + (uint64_t)box[3] > target->height) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "the captured scissor rectangle is outside the target");
        }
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
    uint32_t first_buffer = EU4_NO_BUFFER;
    int32_t first_stride = -1;
    size_t enabled_count = 0;
    bool has_position = false;
    bool has_texcoord = false;
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        enabled_count++;
        if (item->integer) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "integer vertex attributes are not reconstructed");
        }
        if (item->divisor != 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "instance-rate vertex attributes are not reconstructed");
        }
        if ((int)vertex_format(item->gl_type, item->components) < 0) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute %zu has no Metal vertex format", i);
        }
        if (item->location > 30u) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attribute location %u is outside the Metal attribute domain",
                              item->location);
        }
        if (first_buffer == EU4_NO_BUFFER) {
            first_buffer = item->buffer_index;
            first_stride = item->stride;
        } else if (item->buffer_index != first_buffer ||
                   item->stride != first_stride) {
            return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                              "attributes read multiple vertex streams");
        }
        if (item->location == 0 && item->components == 3 && item->offset == 0) {
            has_position = true;
        } else if (item->location == 1 && item->components == 2 &&
                   item->offset == 12) {
            has_texcoord = true;
        }
    }
    if (enabled_count != 2 || has_position == false || has_texcoord == false ||
        first_stride != 20) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed Sprite shader expects float3 at location 0 "
                          "and float2 at location 1 on one stride-20 stream");
    }
    resources->vertex_buffer = first_buffer;
    resources->vertex_stride = first_stride;
    if (workload->sampler_count != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program consumes exactly one sampler binding");
    }
    if (strcmp(workload->samplers[0].name, "MapSampler") != 0 ||
        workload->samplers[0].unit != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program samples MapSampler on unit 0");
    }
    if (workload->uniform_count != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program consumes no individual uniform bindings");
    }
    if (workload->texture_binding_count != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program requires exactly one sampled texture");
    }
    const Eu4TextureBinding *binding = &workload->texture_bindings[0];
    if (binding->unit != 0) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the Metal backend binds texture unit 0");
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
    if (binding->sampler.gl_sampler_captured &&
        (binding->sampler.compare_mode != 0 || binding->sampler.min_lod != -1000.0f ||
         binding->sampler.max_lod != 1000.0f || binding->sampler.lod_bias != 0.0f ||
         binding->sampler.anisotropy > 1.0f || texture->base_level != 0 ||
         texture->max_level < 0)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampler state has no Metal equivalent");
    }
    MTLSamplerMinMagFilter min_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerMinMagFilter mag_filter = MTLSamplerMinMagFilterNearest;
    MTLSamplerAddressMode wrap_s = MTLSamplerAddressModeClampToEdge;
    MTLSamplerAddressMode wrap_t = MTLSamplerAddressModeClampToEdge;
    if ((minmag_filter(binding->sampler.min_filter, &min_filter) &&
         minmag_filter(binding->sampler.mag_filter, &mag_filter) &&
         address_mode(binding->sampler.wrap_s, &wrap_s) &&
         address_mode(binding->sampler.wrap_t, &wrap_t)) == false) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the captured sampler state has no Metal equivalent");
    }
    MTLSamplerDescriptor *descriptor = [[MTLSamplerDescriptor alloc] init];
    descriptor.minFilter = min_filter;
    descriptor.magFilter = mag_filter;
    descriptor.sAddressMode = wrap_s;
    descriptor.tAddressMode = wrap_t;
    resources->sampler_descriptor = retain_object(descriptor);
    if (workload->program.constant_count != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program reads exactly one constant binding");
    }
    const Eu4ConstantBinding *constants = &workload->program.constants[0];
    if (constants->binding != 1) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program reads its constant block at buffer 1");
    }
    if (constants->stages != 0 &&
        constants->stages != (EU4_STAGE_VERTEX | EU4_STAGE_FRAGMENT)) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program binds its constants to both stages");
    }
    if (constants->consumed_bytes != 96u) {
        return set_reason(reason, reason_size, EU4_UNSUPPORTED,
                          "the reconstructed program consumes exactly 96 constant bytes");
    }
    return EU4_OK;
}

static Eu4Status check_owner(const Eu4Workload *workload, Eu4MetalResources *resources,
                             char *reason, size_t reason_size) {
    if (workload == NULL || resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload was supplied");
    }
    if (resources->workload != workload) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the prepared resources belong to a different workload");
    }
    return EU4_OK;
}

static Eu4Status prepare_pipeline(const Eu4Workload *workload, id<MTLDevice> device,
                                  Eu4MetalResources *resources, char *reason,
                                  size_t reason_size) {
    const Eu4State *state = &workload->state;
    NSError *error = nil;
    id<MTLLibrary> library =
        [device newLibraryWithSource:[NSString stringWithUTF8String:kSpriteShaderSource]
                             options:nil
                               error:&error];
    if (library == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the reconstructed Metal shader did not compile: %s",
                          error.localizedDescription.UTF8String);
    }
    id<MTLFunction> vertex = [library newFunctionWithName:@"sprite_vs"];
    id<MTLFunction> fragment = [library newFunctionWithName:@"sprite_fs"];
    if (vertex == nil || fragment == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the reconstructed Metal shader has no program entry points");
    }

    MTLVertexDescriptor *descriptor = [[MTLVertexDescriptor alloc] init];
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        descriptor.attributes[item->location].format =
            vertex_format(item->gl_type, item->components);
        descriptor.attributes[item->location].offset = (NSUInteger)item->offset;
        descriptor.attributes[item->location].bufferIndex = 0;
    }
    descriptor.layouts[0].stride = (NSUInteger)resources->vertex_stride;
    descriptor.layouts[0].stepFunction = MTLVertexStepFunctionPerVertex;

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

static Eu4Status prepare_texture(const Eu4Workload *workload, id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    /* Admission guarantees exactly one binding on unit 0 with one 8-bit level. */
    const Eu4TextureBinding *binding = &workload->texture_bindings[0];
    const Eu4Texture *texture = &workload->textures[binding->texture_index];
    const Eu4TextureLevel *level = &texture->levels[0];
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
    [prepared_texture replaceRegion:MTLRegionMake2D(0, 0, level->width, level->height)
                        mipmapLevel:0
                          withBytes:level->data.data
                        bytesPerRow:level->row_stride];
    resources->texture = retain_object(prepared_texture);

    id<MTLSamplerState> prepared_sampler =
        [device newSamplerStateWithDescriptor:(__bridge MTLSamplerDescriptor *)
                                                  resources->sampler_descriptor];
    if (prepared_sampler == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the sampler state could not be created");
    }
    resources->sampler = retain_object(prepared_sampler);
    return EU4_OK;
}

static Eu4Status prepare_buffers(const Eu4Workload *workload, id<MTLDevice> device,
                                 Eu4MetalResources *resources, char *reason,
                                 size_t reason_size) {
    /* Admission selected the single interleaved stream. */
    const Eu4Bytes vertices_bytes =
        workload->buffers[resources->vertex_buffer].bytes;
    id<MTLBuffer> vertices = [device newBufferWithBytes:vertices_bytes.data
                                                 length:vertices_bytes.size
                                                options:MTLResourceStorageModeShared];
    if (vertices == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the vertex buffer could not be created");
    }
    resources->vertices = retain_object(vertices);

    const Eu4ConstantBinding *constants = &workload->program.constants[0];
    /* Bind exactly the prefix the program reads; the captured block is 112
       bytes and the program consumes the first 96. */
    id<MTLBuffer> prepared_constants =
        [device newBufferWithBytes:constants->data.data
                            length:constants->consumed_bytes
                           options:MTLResourceStorageModeShared];
    if (prepared_constants == nil) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                          "the constant buffer could not be created");
    }
    resources->constants = retain_object(prepared_constants);
    return EU4_OK;
}

Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        Eu4MetalResources **out, char *reason,
                        size_t reason_size) {
    if (device == nil || workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload or Metal device was supplied");
    }
    *out = NULL;
    Eu4MetalResources *resources = (Eu4MetalResources *)calloc(1, sizeof(Eu4MetalResources));
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_EXECUTION_ERROR, "out of memory");
    }
    resources->workload = workload;
    Eu4Status status = check_supported_workload(workload, resources, reason,
                                                reason_size);
    if (status == EU4_OK) {
        status = prepare_target(workload, device, resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_texture(workload, device, resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_buffers(workload, device, resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_pipeline(workload, device, resources, reason, reason_size);
    }
    if (status != EU4_OK) {
        metal_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

Eu4Status metal_draw(const Eu4Workload *workload, Eu4MetalResources *resources,
                     id<MTLCommandBuffer> command, char *reason,
                     size_t reason_size) {
    Eu4Status owner = check_owner(workload, resources, reason, reason_size);
    if (owner != EU4_OK) return owner;
    if (command == nil) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no command buffer was supplied");
    }
    MTLPrimitiveType primitive = primitive_type(workload->draw.mode);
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
    [encoder setVertexBuffer:object(resources->vertices) offset:0 atIndex:0];
    const uint32_t constants_binding = workload->program.constants[0].binding;
    [encoder setVertexBuffer:object(resources->constants) offset:0
                     atIndex:constants_binding];
    [encoder setFragmentBuffer:object(resources->constants) offset:0
                       atIndex:constants_binding];
    [encoder setFragmentTexture:object(resources->texture) atIndex:0];
    [encoder setFragmentSamplerState:object(resources->sampler) atIndex:0];
    [encoder drawPrimitives:primitive
                vertexStart:(NSUInteger)workload->draw.first
                vertexCount:workload->draw.count];
    [encoder endEncoding];
    return EU4_OK;
}

id<MTLTexture> metal_target_texture(Eu4MetalResources *resources) {
    return resources != NULL ? object(resources->target) : nil;
}

void metal_release(Eu4MetalResources *resources) {
    if (resources == NULL) return;
    release_object(&resources->pipeline);
    release_object(&resources->sampler);
    release_object(&resources->sampler_descriptor);
    release_object(&resources->constants);
    release_object(&resources->vertices);
    release_object(&resources->texture);
    release_object(&resources->target);
    free(resources);
}
