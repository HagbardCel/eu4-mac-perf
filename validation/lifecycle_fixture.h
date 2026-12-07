#ifndef EU4_VALIDATION_LIFECYCLE_FIXTURE_H
#define EU4_VALIDATION_LIFECYCLE_FIXTURE_H

/* Shared typed lifecycle shader declarations, geometry and descriptor builders
 * used by both Metal incremental qualification and tests/direct_workload.mm. */

#include <stddef.h>
#include <stdint.h>
#include <string.h>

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
)MSL";

typedef struct {
    Eu4Program source;
#ifdef EU4_METAL_BACKEND_H
    Eu4MetalProgram program;
#endif
    Eu4SamplerState nearest;
    Eu4State render_state;
    Eu4Target targets[2];
    uint8_t small[120];
    uint8_t full[120];
    uint8_t degenerate_indices[12];
    uint8_t full_indices[12];
    uint8_t blue_rgba[16];
    uint8_t green_rgba[16];
    uint8_t red_rgba[16];
    Eu4TextureLevel blue_level;
    Eu4Texture blue_texture;
    Eu4TextureLevel green_level;
    Eu4Attribute attributes[3];
    Eu4TextureBinding bindings[2];
    Eu4SamplerBinding samplers[1];
} Eu4LifecycleFixture;

static inline void eu4_lifecycle_fill_opaque_black(uint8_t out[64]) {
    for (size_t i = 0; i < 16; i++) {
        out[i * 4 + 0] = 0;
        out[i * 4 + 1] = 0;
        out[i * 4 + 2] = 0;
        out[i * 4 + 3] = 255;
    }
}

static inline void eu4_lifecycle_fill_centre_vertices(uint8_t out[120]) {
    memset(out, 0, 120);
    const float corners[6][2] = {{-0.5f, -0.5f}, {0.5f, -0.5f}, {-0.5f, 0.5f},
                                 {-0.5f, 0.5f},  {0.5f, -0.5f}, {0.5f, 0.5f}};
    const float tint[3] = {1.0f, 1.0f, 1.0f};
    for (size_t i = 0; i < 6; i++) {
        memcpy(out + i * 20, corners[i], sizeof(corners[i]));
        memcpy(out + i * 20 + 8, tint, sizeof(tint));
    }
}

static inline void eu4_lifecycle_fill_full_vertices(uint8_t out[120]) {
    memset(out, 0, 120);
    const float corners[6][2] = {{-1.0f, -1.0f}, {1.0f, -1.0f}, {1.0f, 1.0f},
                                 {-1.0f, -1.0f}, {1.0f, 1.0f},  {-1.0f, 1.0f}};
    const float tint[3] = {0.0f, 1.0f, 0.0f};
    for (size_t i = 0; i < 6; i++) {
        memcpy(out + i * 20, corners[i], sizeof(corners[i]));
        memcpy(out + i * 20 + 8, tint, sizeof(tint));
    }
}

static inline Eu4State eu4_lifecycle_default_state(int32_t width, int32_t height) {
    Eu4State state = {};
    state.blend_src_rgb = 1;
    state.blend_dst_rgb = 0;
    state.blend_src_alpha = 1;
    state.blend_dst_alpha = 0;
    state.blend_eq_rgb = 0x8006u;
    state.blend_eq_alpha = 0x8006u;
    state.color_mask[0] = 1;
    state.color_mask[1] = 1;
    state.color_mask[2] = 1;
    state.color_mask[3] = 1;
    state.depth_func = 0x0203u;
    state.depth_range[0] = 0.0f;
    state.depth_range[1] = 1.0f;
    state.stencil_func = 0x0207u;
    state.stencil_value_mask = 0xFFFFFFFFu;
    state.stencil_fail = 0x1E00u;
    state.stencil_zfail = 0x1E00u;
    state.stencil_zpass = 0x1E00u;
    state.stencil_write_mask = 0xFFFFFFFFu;
    state.cull_mode = 0x0405u;
    state.front_face = 0x0901u;
    state.polygon_mode_front = 0x1B02u;
    state.polygon_mode_back = 0x1B02u;
    state.alpha_func = 0x0206u;
    state.alpha_ref = 1.0f;
    state.scissor_box[2] = width;
    state.scissor_box[3] = height;
    state.viewport[2] = width;
    state.viewport[3] = height;
    state.gl_captured = true;
    return state;
}

static inline void eu4_lifecycle_fixture_init(Eu4LifecycleFixture *f,
                                              const uint8_t *seed_bytes) {
    memset(f, 0, sizeof(*f));
    f->source.vertex = {(const uint8_t *)eu4_lifecycle_vertex_glsl,
                        sizeof(eu4_lifecycle_vertex_glsl) - 1};
    f->source.fragment = {(const uint8_t *)eu4_lifecycle_fragment_glsl,
                          sizeof(eu4_lifecycle_fragment_glsl) - 1};
    eu4_workload_set_shader_identities(&f->source);

#ifdef EU4_METAL_BACKEND_H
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
#endif

    f->nearest = {.min_filter = 0x2600u,
                  .mag_filter = 0x2600u,
                  .wrap_s = 0x812Fu,
                  .wrap_t = 0x812Fu,
                  .wrap_r = 0x812Fu,
                  .min_lod = -1000.0f,
                  .max_lod = 1000.0f,
                  .lod_bias = 0.0f,
                  .compare_mode = 0,
                  .compare_func = 0x0203u,
                  .anisotropy = 1.0f,
                  .gl_sampler_captured = true};
    f->render_state = eu4_lifecycle_default_state(4, 4);

    Eu4Target target = {.width = 4,
                        .height = 4,
                        .internal_format = 0x8058u,
                        .samples = 1,
                        .color_bits = {8, 8, 8, 8},
                        .color_texture = -1,
                        .initialization = EU4_ATTACHMENT_SEED,
                        .initial_layout = EU4_LAYOUT_BGRA8,
                        .initial_origin = EU4_ORIGIN_LOWER_LEFT,
                        .initial_color = {seed_bytes, 64}};
    f->targets[0] = target;
    f->targets[1] = target;

    eu4_lifecycle_fill_centre_vertices(f->small);
    eu4_lifecycle_fill_full_vertices(f->full);

    const uint8_t full_idx[12] = {0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0};
    memcpy(f->full_indices, full_idx, sizeof(full_idx));
    for (size_t i = 0; i < 4; i++) {
        f->blue_rgba[i * 4 + 2] = 255;
        f->blue_rgba[i * 4 + 3] = 255;
        f->green_rgba[i * 4 + 1] = 255;
        f->green_rgba[i * 4 + 3] = 255;
        f->red_rgba[i * 4 + 0] = 255;
        f->red_rgba[i * 4 + 3] = 255;
    }

    f->blue_level = {.level = 0,
                     .width = 2,
                     .height = 2,
                     .internal_format = 0x8058u,
                     .layout = EU4_LAYOUT_RGBA8,
                     .compressed = false,
                     .row_stride = 8,
                     .data = {f->blue_rgba, sizeof(f->blue_rgba)}};
    f->blue_texture = {.target = 0x0DE1u,
                       .base_level = 0,
                       .max_level = 0,
                       .levels = &f->blue_level,
                       .level_count = 1};
    f->green_level = f->blue_level;
    f->green_level.data = {f->green_rgba, sizeof(f->green_rgba)};

    for (uint32_t i = 0; i < 3; i++) {
        Eu4Attribute attr = {.location = 0,
                             .name = "in_POSITION",
                             .enabled = true,
                             .components = 2,
                             .gl_type = 0x1406u,
                             .stride = 20,
                             .buffer_index = i};
        f->attributes[i] = attr;
    }
    for (uint32_t i = 0; i < 2; i++) {
        f->bindings[i] = {.unit = 0, .texture_index = i, .sampler = f->nearest};
    }
    f->samplers[0] = {.name = "MapSampler", .unit = 0};
}

static inline Eu4Operation eu4_lifecycle_buffer_update(uint32_t buffer,
                                                       const uint8_t *data,
                                                       size_t size) {
    Eu4Operation op = {.kind = EU4_OP_BUFFER_UPDATE};
    op.value.buffer_update.buffer = buffer;
    op.value.buffer_update.offset = 0;
    op.value.buffer_update.data = {data, size};
    return op;
}

static inline Eu4Operation eu4_lifecycle_texture_update(uint32_t texture,
                                                        const uint8_t *data) {
    Eu4Operation op = {.kind = EU4_OP_TEXTURE_UPDATE};
    op.value.texture_update.texture = texture;
    op.value.texture_update.level = 0;
    op.value.texture_update.data = {data, 16};
    return op;
}

static inline Eu4Operation eu4_lifecycle_buffer_destroy(uint32_t buffer) {
    Eu4Operation op = {.kind = EU4_OP_BUFFER_DESTROY};
    op.value.buffer_destroy.buffer = buffer;
    return op;
}

static inline Eu4Operation eu4_lifecycle_texture_destroy(uint32_t texture) {
    Eu4Operation op = {.kind = EU4_OP_TEXTURE_DESTROY};
    op.value.texture_destroy.texture = texture;
    return op;
}

static inline Eu4Operation eu4_lifecycle_make_draw(
    const Eu4LifecycleFixture *f, uint32_t target_index, uint32_t buffer,
    uint32_t texture, bool indexed, uint32_t index_buffer) {
    Eu4DrawOperation draw = {};
    draw.draw = (Eu4Draw){.mode = 4,
                          .count = 6,
                          .index_buffer = EU4_NO_BUFFER,
                          .instance_count = 1};
    if (indexed) {
        draw.draw.indexed = true;
        draw.draw.index_type = 0x1403u;
        draw.draw.index_buffer = index_buffer;
    }
    draw.state = f->render_state;
    draw.program = 0;
    draw.target = target_index;
    draw.attributes = (Eu4Attribute *)&f->attributes[buffer];
    draw.attribute_count = 1;
    draw.texture_bindings = (Eu4TextureBinding *)&f->bindings[texture];
    draw.texture_binding_count = 1;
    draw.samplers = (Eu4SamplerBinding *)f->samplers;
    draw.sampler_count = 1;
    Eu4Operation op = {.kind = EU4_OP_DRAW};
    op.value.draw = draw;
    return op;
}

#endif
