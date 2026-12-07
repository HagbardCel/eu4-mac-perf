#ifndef EU4_VALIDATION_LIFECYCLE_FIXTURE_H
#define EU4_VALIDATION_LIFECYCLE_FIXTURE_H

/* Shared synthetic lifecycle and engine-seam typed fixtures used by both Metal
 * qualification (validation/host.mm) and development controls (tests/direct_workload.mm). */

#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <type_traits>

#include "engine/gfx_draw.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "metal/backend.h"
#include "workload.h"

static const char eu4_lifecycle_vertex_glsl[] =
    "#version 120\nattribute vec2 in_POSITION;\nvarying vec2 v_uv;\n"
    "void main() { v_uv = (in_POSITION + 1.0) * 0.5; "
    "gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";

static const char eu4_lifecycle_fragment_glsl[] =
    "#version 120\nuniform sampler2D MapSampler;\nvarying vec2 v_uv;\n"
    "void main() { gl_FragColor = texture2D(MapSampler, v_uv); }\n";

static const char eu4_lifecycle_vertex_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct Vin { float2 position [[attribute(0)]]; };
struct VOut { float4 position [[position]]; float2 uv; };
vertex VOut vmain(Vin in [[stage_in]]) {
    VOut out;
    out.position = float4(in.position, 0.0, 1.0);
    out.uv = (in.position + 1.0) * 0.5;
    return out;
}
)MSL";

static const char eu4_lifecycle_fragment_msl[] = R"MSL(
#include <metal_stdlib>
using namespace metal;
struct VOut { float4 position [[position]]; float2 uv; };
fragment float4 fmain(VOut in [[stage_in]],
                      texture2d<float> MapSampler [[texture(0)]],
                      sampler MapSamplerSampler [[sampler(0)]]) {
    return float4(MapSampler.sample(MapSamplerSampler, in.uv).rgb, 1.0);
}
fragment float4 fmain_target(VOut in [[stage_in]],
                             texture2d<float> MapSampler [[texture(0)]],
                             sampler MapSamplerSampler [[sampler(0)]]) {
    const float2 uv = float2(in.uv.x, 1.0 - in.uv.y);
    return float4(MapSampler.sample(MapSamplerSampler, uv).rgb, 1.0);
}
)MSL";

struct Eu4LifecycleFixture {
    Eu4Program source;
    Eu4MetalProgram program;
    Eu4SamplerState nearest;
    Eu4State render_state;
    Eu4Target targets[2];
    uint8_t small[120], full[120], degenerate_indices[12], full_indices[12];
    uint8_t blue_rgba[16], green_rgba[16], red_rgba[16];
    Eu4TextureLevel blue_level, green_level;
    Eu4Texture blue_texture;
    Eu4Attribute attribute;
    Eu4TextureBinding binding;
    Eu4SamplerBinding sampler;

    Eu4LifecycleFixture() = default;
    Eu4LifecycleFixture(const Eu4LifecycleFixture &) = delete;
    Eu4LifecycleFixture &operator=(const Eu4LifecycleFixture &) = delete;
};

static inline void eu4_lifecycle_fill_opaque_black(uint8_t out[64]) {
    for (size_t i = 0; i < 16; i++) memcpy(out + i * 4, "\x00\x00\x00\xff", 4);
}

static inline void eu4_lifecycle_fill_quad(uint8_t out[120], float scale,
                                           const float tint[3]) {
    memset(out, 0, 120);
    const float c[6][2] = {{-scale, -scale}, {scale, -scale}, {scale, scale},
                           {-scale, -scale}, {scale, scale},  {-scale, scale}};
    for (size_t i = 0; i < 6; i++) {
        memcpy(out + i * 20, c[i], 8);
        memcpy(out + i * 20 + 8, tint, 12);
    }
}

static inline Eu4SamplerState eu4_lifecycle_nearest_sampler() {
    return Eu4SamplerState{.min_filter = 0x2600u, .mag_filter = 0x2600u,
                           .wrap_s = 0x812Fu, .wrap_t = 0x812Fu, .wrap_r = 0x812Fu,
                           .min_lod = -1000.0f, .max_lod = 1000.0f,
                           .compare_func = 0x0203u, .anisotropy = 1.0f,
                           .gl_sampler_captured = true};
}

static inline Eu4State eu4_lifecycle_default_state(int32_t width, int32_t height) {
    return Eu4State{
        .blend_src_rgb = 1, .blend_dst_rgb = 0,
        .blend_src_alpha = 1, .blend_dst_alpha = 0,
        .blend_eq_rgb = 0x8006u, .blend_eq_alpha = 0x8006u,
        .color_mask = {1, 1, 1, 1}, .depth_func = 0x0203u,
        .depth_range = {0.0f, 1.0f}, .stencil_func = 0x0207u,
        .stencil_value_mask = 0xFFFFFFFFu, .stencil_fail = 0x1E00u,
        .stencil_zfail = 0x1E00u, .stencil_zpass = 0x1E00u,
        .stencil_write_mask = 0xFFFFFFFFu, .cull_mode = 0x0405u,
        .front_face = 0x0901u, .polygon_mode_front = 0x1B02u,
        .polygon_mode_back = 0x1B02u, .alpha_func = 0x0206u, .alpha_ref = 1.0f,
        .scissor_box = {0, 0, width, height}, .viewport = {0, 0, width, height},
        .gl_captured = true};
}

static inline void eu4_lifecycle_fixture_init(Eu4LifecycleFixture *f,
                                              const uint8_t *seed_bytes) {
    memset(f, 0, sizeof(*f));
    f->source.vertex = {(const uint8_t *)eu4_lifecycle_vertex_glsl,
                        sizeof(eu4_lifecycle_vertex_glsl) - 1};
    f->source.fragment = {(const uint8_t *)eu4_lifecycle_fragment_glsl,
                          sizeof(eu4_lifecycle_fragment_glsl) - 1};
    eu4_workload_set_shader_identities(&f->source);

    f->program.vertex = {(const uint8_t *)eu4_lifecycle_vertex_msl,
                         sizeof(eu4_lifecycle_vertex_msl) - 1};
    f->program.fragment = {(const uint8_t *)eu4_lifecycle_fragment_msl,
                           sizeof(eu4_lifecycle_fragment_msl) - 1};
    strcpy(f->program.vertex_entry, "vmain");
    strcpy(f->program.fragment_entry, "fmain");
    memcpy(f->program.vertex_identity, f->source.vertex_identity, EU4_HASH_CAP);
    memcpy(f->program.fragment_identity, f->source.fragment_identity, EU4_HASH_CAP);
    strcpy(f->program.attributes[0].name, "in_POSITION");
    f->program.attributes[0].components = 2;
    strcpy(f->program.samplers[0].name, "MapSampler");
    f->program.samplers[0].stages = 0x2u;
    f->program.constants_binding = EU4_METAL_NO_BINDING;
    f->program.uniform_binding = EU4_METAL_NO_BINDING;

    f->nearest = eu4_lifecycle_nearest_sampler();
    f->render_state = eu4_lifecycle_default_state(4, 4);
    Eu4Target t = {.width = 4, .height = 4, .internal_format = 0x8058u, .samples = 1,
                   .color_bits = {8, 8, 8, 8}, .color_texture = -1,
                   .initialization = EU4_ATTACHMENT_SEED,
                   .initial_layout = EU4_LAYOUT_BGRA8,
                   .initial_origin = EU4_ORIGIN_LOWER_LEFT,
                   .initial_color = {seed_bytes, 64}};
    f->targets[0] = f->targets[1] = t;

    const float white[3] = {1.0f, 1.0f, 1.0f}, tint[3] = {0.0f, 1.0f, 0.0f};
    eu4_lifecycle_fill_quad(f->small, 0.5f, white);
    eu4_lifecycle_fill_quad(f->full, 1.0f, tint);
    const uint8_t full_idx[12] = {0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0};
    memcpy(f->full_indices, full_idx, sizeof(full_idx));
    for (size_t i = 0; i < 4; i++) {
        memcpy(f->blue_rgba + i * 4, "\x00\x00\xff\xff", 4);
        memcpy(f->green_rgba + i * 4, "\x00\xff\x00\xff", 4);
        memcpy(f->red_rgba + i * 4, "\xff\x00\x00\xff", 4);
    }
    f->blue_level = {.level = 0, .width = 2, .height = 2,
                     .internal_format = 0x8058u, .layout = EU4_LAYOUT_RGBA8,
                     .row_stride = 8, .data = {f->blue_rgba, 16}};
    f->green_level = f->blue_level;
    f->green_level.data = {f->green_rgba, 16};
    f->blue_texture = {.target = 0x0DE1u, .base_level = 0, .max_level = 0,
                       .levels = &f->blue_level, .level_count = 1};
    f->attribute = {.location = 0, .name = "in_POSITION", .enabled = true,
                    .components = 2, .gl_type = 0x1406u, .stride = 20};
    f->binding = {.unit = 0, .sampler = f->nearest};
    f->sampler = {.name = "MapSampler", .unit = 0};
}

/* Construct a canonical draw operation borrowing caller-owned `attr` and
 * `binding` storage (plus `f->sampler`). Callers needing distinct coexisting
 * draws supply separate descriptor storage rather than aliasing one pair. */
static inline Eu4Operation eu4_lifecycle_make_draw(
    Eu4LifecycleFixture *f, Eu4Attribute *attr, uint32_t vb_index,
    Eu4TextureBinding *binding, uint32_t tex_index, uint32_t target_index,
    bool indexed, uint32_t index_buffer) {
    *attr = f->attribute;
    attr->buffer_index = vb_index;
    *binding = f->binding;
    binding->texture_index = tex_index;
    Eu4DrawOperation draw = {};
    draw.draw = {.mode = 4, .count = 6, .indexed = indexed,
                 .index_type = indexed ? 0x1403u : 0u,
                 .index_buffer = indexed ? index_buffer : EU4_NO_BUFFER,
                 .instance_count = 1};
    draw.state = f->render_state;
    draw.target = target_index;
    draw.attributes = attr;
    draw.attribute_count = 1;
    draw.texture_bindings = binding;
    draw.texture_binding_count = 1;
    draw.samplers = &f->sampler;
    draw.sampler_count = 1;
    return Eu4Operation{.kind = EU4_OP_DRAW, .value = {.draw = draw}};
}

struct Eu4EngineFixture {
    struct Master {
        eu4::re::gfx::Context cb;
        uint8_t tail[eu4::re::gfx::kGfxDrawMasterMinSize -
                     sizeof(eu4::re::gfx::Context)];
    } master;
    struct CbHeader {
        uint32_t dwords, pad;
        const void *payload;
    } cb_hdr;
    uint8_t shader[eu4::re::gfx::kGfxDrawShaderMinSize];
    uint8_t vb[148], black_seed[64], payload_a[144], payload_b[144], mutable_payload[144];
    Eu4Target target;
    Eu4Program prog;
    eu4::re::gfx::GfxVertexLayout layout;
    eu4::re::gfx::GfxDrawInputs inputs;
    eu4::re::gfx::GfxRetainedUniforms retained;
    eu4::re::gfx::GfxDrawPrepared prepared;
    void *master_handle, *cb_handle;

    Eu4EngineFixture() = default;
    Eu4EngineFixture(const Eu4EngineFixture &) = delete;
    Eu4EngineFixture &operator=(const Eu4EngineFixture &) = delete;
};

static inline void eu4_engine_fixture_init(Eu4EngineFixture *f,
                                           uint32_t vb_index) {
    using namespace eu4::re::gfx;
    static_assert(std::is_standard_layout_v<Eu4EngineFixture::Master>);
    static_assert(offsetof(Eu4EngineFixture::Master, cb) == 0);
    static_assert(sizeof(Eu4EngineFixture::Master) >= kGfxDrawMasterMinSize);
    static_assert(sizeof(Eu4EngineFixture::CbHeader) == kGfxDrawCbHeaderMinSize);
    static const char vglsl[] =
        "#version 120\nattribute vec2 in_POSITION;\n"
        "void main(){ gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    static const char fglsl[] =
        "#version 120\nuniform vec4 UNIFORM1[9];\n"
        "void main(){ gl_FragColor = UNIFORM1[8]; }\n";

    memset(f, 0, sizeof(*f));
    f->prog.vertex = {(const uint8_t *)vglsl, sizeof(vglsl) - 1};
    f->prog.fragment = {(const uint8_t *)fglsl, sizeof(fglsl) - 1};
    eu4_workload_set_shader_identities(&f->prog);
    eu4_lifecycle_fill_opaque_black(f->black_seed);
    f->target = {.width = 4, .height = 4, .internal_format = 0x8058u, .samples = 1,
                 .color_bits = {8, 8, 8, 8}, .color_texture = -1,
                 .initialization = EU4_ATTACHMENT_SEED,
                 .initial_layout = EU4_LAYOUT_BGRA8,
                 .initial_origin = EU4_ORIGIN_LOWER_LEFT,
                 .initial_color = {f->black_seed, sizeof(f->black_seed)}};

    const float strip[4][2] = {{-1.0f, -1.0f}, {1.0f, -1.0f}, {-1.0f, 1.0f}, {1.0f, 1.0f}};
    for (size_t i = 0; i < 4; i++) memcpy(f->vb + 20u + i * 32u, strip[i], 8);

    const uint32_t h1 = 1u, h2 = 2u;
    const int32_t locs[6] = {-1, 7, -1, -1, -1, -1};
    memcpy(f->shader + kGfxDrawShaderMagic1Offset, &h1, 4);
    memcpy(f->shader + kGfxDrawShaderMagic2Offset, &h2, 4);
    memcpy(f->shader + kGfxDrawShaderSlotLocationsOffset, locs, sizeof(locs));

    for (size_t i = 0; i < 8; i++) {
        const float va[4] = {0.1f + 0.05f * (float)i, 0.2f, 0.3f, 0.4f};
        const float vbf[4] = {0.9f - 0.05f * (float)i, 0.7f, 0.5f, 0.1f};
        memcpy(f->payload_a + i * 16u, va, 16);
        memcpy(f->payload_b + i * 16u, vbf, 16);
    }
    const float red[4] = {1, 0, 0, 1}, green[4] = {0, 1, 0, 1};
    memcpy(f->payload_a + 128, red, 16);
    memcpy(f->payload_b + 128, green, 16);
    memcpy(f->mutable_payload, f->payload_a, 144);
    f->cb_hdr = {36u, 0u, f->mutable_payload};

    auto put = [&](size_t off, const void *src, size_t n) {
        memcpy(reinterpret_cast<uint8_t *>(&f->master) + off, src, n);
    };
    const uint32_t mode = 5u, bound = 16u, stride = 32u;
    const int32_t fallback = 4;
    const void *sp = f->shader, *tp = &f->target, *vp = f->vb;
    put(kGfxDrawModeOffset, &mode, 4);
    put(kGfxDrawCountOffset, &fallback, 4);
    put(kGfxDrawShaderOffset, &sp, sizeof(sp));
    put(kGfxDrawTargetOffset, &tp, sizeof(tp));
    put(kGfxDrawVertexBuffer0Offset, &vp, sizeof(vp));
    put(kGfxDrawVertexOffset0Offset, &bound, 4);
    put(kGfxDrawVertexStride0Offset, &stride, 4);
    reinterpret_cast<uint8_t *>(&f->master)[kGfxDrawVertexDirtyOffset] = 1u;

    f->master_handle = &f->master;
    f->cb_handle = &f->master.cb;
    gfx_set_constant_buffer(&f->cb_handle, &f->cb_hdr, 1u, kSelectorReadFromBuffer);

    f->layout = {.location = 0, .name = "in_POSITION", .components = 2,
                 .gl_type = 0x1406u, .element_offset = 4};
    f->inputs = {.master = &f->master, .master_size = sizeof(f->master),
                 .shader = f->shader, .shader_size = sizeof(f->shader),
                 .program_index = 0, .program = &f->prog,
                 .target = &f->target, .target_index = 0,
                 .vertex_buffer = f->vb, .vertex_buffer_index = vb_index,
                 .layouts = &f->layout, .layout_count = 1,
                 .uniform = {.location = 7, .vec4_count = 9,
                             .cb_header = &f->cb_hdr, .cb_header_size = sizeof(f->cb_hdr),
                             .cb_payload = f->mutable_payload, .cb_payload_size = 144},
                 .state = eu4_lifecycle_default_state(4, 4)};
}

#endif
