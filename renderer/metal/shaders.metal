/* Canonical Metal Shading Language for the reconstructed Sprite program.
 *
 * This file is included by backend.mm as a C string literal and compiled with
 * newLibraryWithSource at runtime, which is the compilation path the qualified
 * historical implementation used. Keeping the source here means there is one
 * copy of the shader semantics and no build step that could diverge from it.
 *
 * The uniform block layout is the captured engine constant block: seven vec4
 * values (112 bytes), of which the program reads the first six (96 bytes).
 */
static const char kSpriteShaderSource[] = R"MSL(
#include <metal_stdlib>
using namespace metal;

struct VSIn {
    /* Captured live sprite vertex layout: stride 20, float3 position at +0,
       float2 texcoord at +12. No per-vertex colour. */
    float3 position [[attribute(0)]];
    float2 texcoord [[attribute(1)]];
};

struct VSOut {
    float4 position [[position]];
    float2 texcoord;
};

struct Uniforms {
    float4 UNIFORM0[6];
};

vertex VSOut sprite_vs(VSIn in [[stage_in]],
                       constant Uniforms &u [[buffer(1)]]) {
    float4x4 Matrix = float4x4(u.UNIFORM0[0], u.UNIFORM0[1],
                               u.UNIFORM0[2], u.UNIFORM0[3]);
    VSOut out;
    out.position = Matrix * float4(in.position, 1.0);
    out.texcoord = in.texcoord;
    out.texcoord.x += u.UNIFORM0[5].x;
    return out;
}

fragment float4 sprite_fs(VSOut in [[stage_in]],
                          constant Uniforms &u [[buffer(1)]],
                          texture2d<float> MapTexture [[texture(0)]],
                          sampler MapSampler [[sampler(0)]]) {
    return MapTexture.sample(MapSampler, in.texcoord) * u.UNIFORM0[4];
}
)MSL";

/* Minimal recorded-clear program. Metal's clear load action cannot express an
 * arbitrary scissor or colour write mask, so a recorded clear that is not a
 * full-attachment write is drawn as one full-screen triangle. The shader
 * receives only the recorded clear colour; it never reads an image. */
static const char kClearShaderSource[] = R"MSL(
#include <metal_stdlib>
using namespace metal;

struct ClearOut {
    float4 position [[position]];
};

vertex ClearOut eu4_clear_vertex(uint vertex_id [[vertex_id]]) {
    /* One oversized triangle covers the whole attachment. */
    const float2 corners[3] = {float2(-1.0, -1.0), float2(3.0, -1.0),
                               float2(-1.0, 3.0)};
    ClearOut out;
    out.position = float4(corners[vertex_id], 0.0, 1.0);
    return out;
}

fragment float4 eu4_clear_fragment(constant float4 &color [[buffer(0)]]) {
    return color;
}
)MSL";

/* Full-extent colour copy for a standalone texture destination. The source is
 * a resolved render-target texture (Metal top-left rows). The destination is
 * an uploaded texture whose row 0 follows GL texture memory; GL copy semantics
 * write the source image bottom row to destination row 0, so UV is flipped
 * vertically relative to destination rows. Nearest sampling at pixel centres
 * copies each texel exactly and converts BGRA8Unorm source to RGBA8Unorm. */
static const char kCopyShaderSource[] = R"MSL(
#include <metal_stdlib>
using namespace metal;

struct CopyOut {
    float4 position [[position]];
    float2 uv;
};

vertex CopyOut eu4_copy_vertex(uint vertex_id [[vertex_id]]) {
    const float2 position[3] = {float2(-1.0, -1.0), float2(3.0, -1.0),
                                float2(-1.0, 3.0)};
    const float2 uv[3] = {float2(0.0, 0.0), float2(2.0, 0.0),
                          float2(0.0, 2.0)};
    CopyOut out;
    out.position = float4(position[vertex_id], 0.0, 1.0);
    out.uv = uv[vertex_id];
    return out;
}

/* GL averages samples in the shader. The fixed-function resolve rounds otherwise. */
fragment float4 eu4_resolve_fragment(CopyOut in [[stage_in]],
                                     texture2d_ms<float> source [[texture(0)]]) {
    float4 sum = 0.0;
    for (uint i = 0; i < source.get_num_samples(); i++) {
        sum += source.read(uint2(in.position.xy), i);
    }
    return sum / float(source.get_num_samples());
}

fragment float4 eu4_copy_fragment(CopyOut in [[stage_in]],
                                  texture2d<float> source [[texture(0)]],
                                  sampler sourceSampler [[sampler(0)]],
                                  constant float4 &source_rect [[buffer(0)]]) {
    return source.sample(sourceSampler, source_rect.xy + in.uv * source_rect.zw);
}
)MSL";
