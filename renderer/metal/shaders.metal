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
