// Authoritative reconstructed-GL registration inventory.
//
// One table owns selectors, entry/hook identities, ABI declarations, hook
// prefixes and the compiled live/shadow site indexes. The live registration
// table, shadow dispatch identifiers, installer rows and observer records are
// all derived from these registrations.

#ifndef EU4_GL_LIVE_SITES_H
#define EU4_GL_LIVE_SITES_H

#include <cstddef>
#include <cstdint>

static constexpr std::uint8_t kDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
static constexpr std::uint8_t kSetDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetShaderPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetTexturesPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kDrawPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kDrawIndexedPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetVertexBuffersPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kCreateBlendPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
static constexpr std::uint8_t kCreateRasterizerPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
static constexpr std::uint8_t kSetViewPortPrologue[8] = {
    0x55, 0x48, 0x89, 0xe5, 0xf3, 0x0f, 0x6f, 0x06};
static constexpr std::uint8_t kCreateShaderPrologue[5] = {
    0x55, 0x48, 0x89, 0xe5, 0x53};
static constexpr std::uint8_t kAddVertexShaderPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kAddPixelShaderPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kCreateSamplerPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kPresentPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b};
static constexpr std::uint8_t kLinkShaderPrologue[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xf7};
static constexpr std::uint8_t kInitializeTexturePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kCreateVertexBufferPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kOnResetMasterContextPrologue[5] = {
    0x55, 0x48, 0x89, 0xe5, 0x53};
static constexpr std::uint8_t kResetPrologue[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
static constexpr std::uint8_t kShutdownPrologue[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
static constexpr std::uint8_t kDestroyVertexBufferPrologue[5] = {
    0x48, 0x85, 0xff, 0x74, 0x2f};
static constexpr std::uint8_t kUpdateVertexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kCreateIndexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kUpdateIndexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
static constexpr std::uint8_t kDestroyShaderPrologue[6] = {0x48, 0x85, 0xff, 0x74, 0x1c, 0x55};
static constexpr std::uint8_t kBeginScenePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetBlendStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kClearTexturePrologue[9] = {0x48, 0x85, 0xff, 0x0f, 0x84,
                                                          0xa2, 0x00, 0x00, 0x00};
static constexpr std::uint8_t kCreateRenderTargetTexturePrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetRenderTargetPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kClearPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kSetRasterizerStatePrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kUpdateTexturePrologue[9] = {0x4d, 0x85, 0xc9, 0x0f, 0x84,
                                                           0x84, 0x00, 0x00, 0x00};
static constexpr std::uint8_t kSetIndexBufferPrologue[6] = {0x48, 0x85, 0xf6, 0x74, 0x28, 0x55};
static constexpr std::uint8_t kResolvePrologue[5] = {0x48, 0x85, 0xf6, 0x74, 0x4a};
static constexpr std::uint8_t kDestroyShaderShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
static constexpr std::uint8_t kDestroyVertexBufferShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
static constexpr std::uint8_t kClearTextureShadowPrologue[7] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53};
static constexpr std::uint8_t kUpdateTextureShadowPrologue[10] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x54};
static constexpr std::uint8_t kSetIndexBufferShadowPrologue[7] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53};
static constexpr std::uint8_t kResolveShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
static constexpr std::uint8_t kPresentShadowPrologue[11] = {
    0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0xbf, 0x78, 0x01, 0x00, 0x00};

static constexpr std::uint8_t kPrologue6[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
static constexpr std::uint8_t kDestroyIndexBufferPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
static constexpr std::uint8_t kGenerateMipMapsPrologue[7] = {
    0x55, 0x48, 0x89, 0xe5, 0x8b, 0x76, 0x04};
static constexpr std::uint8_t kSetScissorRectanglePrologue[8] = {
    0x55, 0x48, 0x89, 0xe5, 0x0f, 0xbf, 0x56, 0x04};

// Incremental shadow site rows: selector, dispatch id, entry RVA, hook RVA,
// symbol, live prefix, shadow prefix, return type, live wrapper, shadow
// wrapper, typed parameters, argument list.
#define EU4_GL_LIVE_SITES(X)                                                                   \
    X(depth_state, DEPTH_STATE, 0x15e9d61, 0x15e9d61, "_GfxCreateDepthStencilState",           \
      kDepthStatePrologue, kDepthStatePrologue, void *, eu4_gl_live_create_depth_stencil_state, \
      eu4_gl_shadow_create_depth_stencil_state, (void *handle, const void *description),       \
      (handle, description))                                                                   \
    X(vertex_buffers, VERTEX_BUFFERS, 0x15ebf41, 0x15ebf41, "_GfxSetVertexBuffers",            \
      kSetVertexBuffersPrologue, kSetVertexBuffersPrologue, void,                              \
      eu4_gl_live_set_vertex_buffers, eu4_gl_shadow_set_vertex_buffers,                        \
      (void **handle, std::int32_t count, void *const *buffers, std::uint32_t first_slot,     \
       const std::uint32_t *offsets, const std::uint32_t *strides),                            \
      (handle, count, buffers, first_slot, offsets, strides))                                  \
    X(shader, SHADER, 0x15ebbb0, 0x15ebbb0, "_GfxSetShader", kSetShaderPrologue,               \
      kSetShaderPrologue, void, eu4_gl_live_set_shader, eu4_gl_shadow_set_shader,              \
      (void **handle, void *shader), (handle, shader))                                         \
    X(set_textures, SET_TEXTURES, 0x15ecbf2, 0x15ecbf2, "_GfxSetTextures",                     \
      kSetTexturesPrologue, kSetTexturesPrologue, void, eu4_gl_live_set_textures,              \
      eu4_gl_shadow_set_textures,                                                              \
      (void **handle, std::uint32_t count, void *const *textures, std::uint32_t flags,         \
       std::uint32_t base_unit, void *const *samplers),                                        \
      (handle, count, textures, flags, base_unit, samplers))                                   \
    X(draw, DRAW, 0x15ea789, 0x15ea789, "_GfxDraw", kDrawPrologue, kDrawPrologue, void,        \
      eu4_gl_live_draw, eu4_gl_shadow_draw,                                                    \
      (void **handle, std::int32_t count_arg, std::int32_t first_arg),                         \
      (handle, count_arg, first_arg))                                                          \
    X(draw_indexed, DRAW_INDEXED, 0x15eaa77, 0x15eaa77, "_GfxDrawIndexed",                     \
      kDrawIndexedPrologue, kDrawIndexedPrologue, void, eu4_gl_live_draw_indexed,              \
      eu4_gl_shadow_draw_indexed,                                                              \
      (void **handle, std::int32_t count_arg, std::uint64_t ignored, std::int32_t base_vertex),\
      (handle, count_arg, ignored, base_vertex))                                               \
    X(present, PRESENT, 0x15ea6cb, 0x15ea6cb, "_GfxPresent", kPresentPrologue,                 \
      kPresentShadowPrologue, int, eu4_gl_live_present, eu4_gl_shadow_present,                 \
      (void *master), (master))                                                                \
    X(link_shader, LINK_SHADER, 0x15eb884, 0x15eb884, "_GfxLinkShader",                        \
      kLinkShaderPrologue, kLinkShaderPrologue, int, eu4_gl_live_link_shader,                  \
      eu4_gl_shadow_link_shader, (void *master, void *shader), (master, shader))               \
    X(initialize_texture, INITIALIZE_TEXTURE, 0x15ec43b, 0x15ec43b,                            \
      "_GfxInitializeTexture", kInitializeTexturePrologue, kInitializeTexturePrologue, void,   \
      eu4_gl_live_initialize_texture, eu4_gl_shadow_initialize_texture,                        \
      (void *handle, void *header, const void *description, const void *images,                \
       std::uint32_t count), (handle, header, description, images, count))                     \
    X(update_vertex_buffer, UPDATE_VERTEX_BUFFER, 0x15ebd81, 0x15ebd81,                        \
      "_GfxUpdateVertexBuffer", kUpdateVertexBufferPrologue, kUpdateVertexBufferPrologue,      \
      void, eu4_gl_live_update_vertex_buffer, eu4_gl_shadow_update_vertex_buffer,              \
      (void **handle, const void *buffer, const void *data, std::int32_t count_arg,            \
       std::uint32_t offset, std::int32_t mode),                                               \
      (handle, buffer, data, count_arg, offset, mode))                                         \
    X(create_vertex_buffer, CREATE_VERTEX_BUFFER, 0x15ebcb3, 0x15ebcb3,                        \
      "_GfxCreateVertexBuffer", kCreateVertexBufferPrologue, kCreateVertexBufferPrologue,      \
      void *, eu4_gl_live_create_vertex_buffer, eu4_gl_shadow_create_vertex_buffer,            \
      (void *handle, const void *data, std::uint32_t size, std::uint32_t stride,               \
       std::uint32_t usage, const char *name),                                                 \
      (handle, data, size, stride, usage, name))                                               \
    X(destroy_vertex_buffer, DESTROY_VERTEX_BUFFER, 0x15ebd4c, 0x15ebd51,                      \
      "_GfxDestroyVertexBuffer", kDestroyVertexBufferPrologue,                                 \
      kDestroyVertexBufferShadowPrologue, void, eu4_gl_live_destroy_vertex_buffer,             \
      eu4_gl_shadow_destroy_vertex_buffer, (void *header), (header))                           \
    X(create_index_buffer, CREATE_INDEX_BUFFER, 0x15ec154, 0x15ec154,                          \
      "_GfxCreateIndexBuffer", kCreateIndexBufferPrologue, kCreateIndexBufferPrologue, void *, \
      eu4_gl_live_create_index_buffer, eu4_gl_shadow_create_index_buffer,                      \
      (void *handle, const void *data, std::uint32_t count), (handle, data, count))            \
    X(update_index_buffer, UPDATE_INDEX_BUFFER, 0x15ec23c, 0x15ec23c,                          \
      "_GfxUpdateIndexBuffer", kUpdateIndexBufferPrologue, kUpdateIndexBufferPrologue, void,   \
      eu4_gl_live_update_index_buffer, eu4_gl_shadow_update_index_buffer,                      \
      (void *handle, const void *buffer, const void *data, std::int32_t count_arg),            \
      (handle, buffer, data, count_arg))                                                       \
    X(destroy_shader, DESTROY_SHADER, 0x15ebb1c, 0x15ebb21, "_GfxDestroyShader",               \
      kDestroyShaderPrologue, kDestroyShaderShadowPrologue, void, eu4_gl_live_destroy_shader,  \
      eu4_gl_shadow_destroy_shader, (void *shader), (shader))                                  \
    X(begin_scene, BEGIN_SCENE, 0x15ea6df, 0x15ea6df, "_GfxBeginScene",                        \
      kBeginScenePrologue, kBeginScenePrologue, int, eu4_gl_live_begin_scene,                  \
      eu4_gl_shadow_begin_scene, (void *master), (master))                                     \
    X(clear_texture, CLEAR_TEXTURE, 0x15ec836, 0x15ec83f, "_GfxClearTexture",                  \
      kClearTexturePrologue, kClearTextureShadowPrologue, void, eu4_gl_live_clear_texture,     \
      eu4_gl_shadow_clear_texture, (void *header), (header))                                   \
    X(create_render_target_texture, CREATE_RENDER_TARGET_TEXTURE, 0x15ecb7f, 0x15ecb7f,        \
      "_GfxCreateRenderTargetTexture", kCreateRenderTargetTexturePrologue,                      \
      kCreateRenderTargetTexturePrologue, void *, eu4_gl_live_create_render_target_texture,    \
      eu4_gl_shadow_create_render_target_texture,                                              \
      (void *handle, std::uint32_t width, std::uint32_t height, std::uint32_t format,          \
       std::uint32_t depth_flag, std::uint32_t samples),                                      \
      (handle, width, height, format, depth_flag, samples))                                    \
    X(set_render_target, SET_RENDER_TARGET, 0x15ed004, 0x15ed004, "_GfxSetRenderTarget",       \
      kSetRenderTargetPrologue, kSetRenderTargetPrologue, void, eu4_gl_live_set_render_target, \
      eu4_gl_shadow_set_render_target, (void *handle, void *target), (handle, target))         \
    X(clear, CLEAR, 0x15ea552, 0x15ea552, "_GfxClear", kClearPrologue, kClearPrologue, void,   \
      eu4_gl_live_clear, eu4_gl_shadow_clear,                                                  \
      (void *handle, std::uint32_t flags, const float *color), (handle, flags, color))         \
    X(set_rasterizer_state, SET_RASTERIZER_STATE, 0x15ea35a, 0x15ea35a,                        \
      "_GfxSetRasterizerState", kSetRasterizerStatePrologue, kSetRasterizerStatePrologue,      \
      void, eu4_gl_live_set_rasterizer_state, eu4_gl_shadow_set_rasterizer_state,              \
      (void *handle, void *state), (handle, state))                                            \
    X(update_texture, UPDATE_TEXTURE, 0x15ec66f, 0x15ec678, "_GfxUpdateTexture",               \
      kUpdateTexturePrologue, kUpdateTextureShadowPrologue, void,                             \
      eu4_gl_live_update_texture, eu4_gl_shadow_update_texture,                                \
      (void *handle, const void *data, std::int32_t width, std::int32_t height, void *unused,  \
       void *header), (handle, data, width, height, unused, header))                           \
    X(set_index_buffer, SET_INDEX_BUFFER, 0x15ec28e, 0x15ec293, "_GfxSetIndexBuffer",          \
      kSetIndexBufferPrologue, kSetIndexBufferShadowPrologue, void,                            \
      eu4_gl_live_set_index_buffer, eu4_gl_shadow_set_index_buffer,                            \
      (void *handle, void *buffer), (handle, buffer))                                          \
    X(resolve, RESOLVE, 0x15ece13, 0x15ece18, "_GfxResolve", kResolvePrologue,                 \
      kResolveShadowPrologue, void, eu4_gl_live_resolve, eu4_gl_shadow_resolve,                \
      (void *handle, void *header), (handle, header))                                          \
    X(set_blend_state, SET_BLEND_STATE, 0x15ea0bf, 0x15ea0bf, "_GfxSetBlendState",             \
      kSetBlendStatePrologue, kSetBlendStatePrologue, void, eu4_gl_live_set_blend_state,       \
      eu4_gl_shadow_set_blend_state, (void *handle, void *state), (handle, state))             \
    X(set_depth_state, SET_DEPTH_STATE, 0x15ea261, 0x15ea261, "_GfxSetDepthStencilState",      \
      kSetDepthStatePrologue, kSetDepthStatePrologue, void, eu4_gl_live_set_depth_state,       \
      eu4_gl_shadow_set_depth_state, (void **handle, const void *state), (handle, state))      \
    X(blend_state, BLEND_STATE, 0x15e9d11, 0x15e9d11, "_GfxCreateBlendState",                  \
      kCreateBlendPrologue, kCreateBlendPrologue, void *, eu4_gl_live_create_blend_state,      \
      eu4_gl_shadow_create_blend_state, (void *handle, const void *description),               \
      (handle, description))                                                                   \
    X(raster_state, RASTER_STATE, 0x15e9db2, 0x15e9db2, "_GfxCreateRasterizerState",           \
      kCreateRasterizerPrologue, kCreateRasterizerPrologue, void *,                            \
      eu4_gl_live_create_rasterizer_state, eu4_gl_shadow_create_rasterizer_state,              \
      (void *handle, const void *description), (handle, description))                          \
    X(set_viewport, SET_VIEWPORT, 0x15ea4f8, 0x15ea4f8, "_GfxSetViewPort",                     \
      kSetViewPortPrologue, kSetViewPortPrologue, void, eu4_gl_live_set_viewport,              \
      eu4_gl_shadow_set_viewport, (void *master, const void *viewport), (master, viewport))    \
    X(sampler, SAMPLER, 0x15ecf12, 0x15ecf12, "_GfxCreateSampler", kCreateSamplerPrologue,     \
      kCreateSamplerPrologue, void *, eu4_gl_live_create_sampler, eu4_gl_shadow_create_sampler,\
      (void *master, const void *description), (master, description))                          \
    X(create_shader, CREATE_SHADER, 0x15eae97, 0x15eae97, "_GfxCreateShader",                  \
      kCreateShaderPrologue, kCreateShaderPrologue, void *, eu4_gl_live_create_shader,         \
      eu4_gl_shadow_create_shader, (void *handle), (handle))                                   \
    X(on_reset_master_context, ON_RESET_MASTER_CONTEXT, 0x15ea49b, 0x15ea49b,                  \
      "_GfxOnResetMasterContext", kOnResetMasterContextPrologue,                               \
      kOnResetMasterContextPrologue, void, eu4_gl_live_on_reset_master_context,                \
      eu4_gl_shadow_on_reset_master_context, (void *master), (master))                         \
    X(reset, RESET, 0x15ea46b, 0x15ea46b, "_GfxReset", kResetPrologue, kResetPrologue, int,    \
      eu4_gl_live_reset, eu4_gl_shadow_reset, (void *master), (master))                        \
    X(shutdown, SHUTDOWN, 0x15ea42c, 0x15ea42c, "_GfxShutdown", kShutdownPrologue,             \
      kShutdownPrologue, void, eu4_gl_live_shutdown, eu4_gl_shadow_shutdown, (void *master),   \
      (master))                                                                                \
    X(add_vertex_shader, ADD_VERTEX_SHADER, 0x15eafae, 0x15eafae, "_GfxAddVertexShader",       \
      kAddVertexShaderPrologue, kAddVertexShaderPrologue, int, eu4_gl_live_add_vertex_shader,  \
      eu4_gl_shadow_add_vertex_shader, (void *master, void *shader, const char *source),       \
      (master, shader, source))                                                                \
    X(add_pixel_shader, ADD_PIXEL_SHADER, 0x15eb425, 0x15eb425, "_GfxAddPixelShader",          \
      kAddPixelShaderPrologue, kAddPixelShaderPrologue, int, eu4_gl_live_add_pixel_shader,     \
      eu4_gl_shadow_add_pixel_shader, (void *master, void *shader, const char *source),        \
      (master, shader, source))

// Harness-owned shadow boundaries. Established ABIs receive callable missing
// stubs that execute O once and report missing implementation. Uncertain
// dependencies receive fail-closed gates that stop attribution as incomplete.
#define EU4_GL_SHADOW_MISSING_SITES(X)                                                         \
    X(missing_destroy_index_buffer, MISSING_DESTROY_INDEX_BUFFER, 0x15ec1e6, 0x15ec1eb,         \
      "_GfxDestroyIndexBuffer", kDestroyIndexBufferPrologue,                                   \
      eu4_gl_shadow_missing_destroy_index_buffer, (void *header), (header), "header:0:8")      \
    X(missing_generate_mipmaps, MISSING_GENERATE_MIPMAPS, 0x15ec6fd, 0x15ec702,                \
      "_GfxGenerateMipMaps", kGenerateMipMapsPrologue,                                         \
      eu4_gl_shadow_missing_generate_mipmaps, (void *master, void *header),                     \
      (master, header), "header:1:68")                                                         \
    X(missing_set_scissor, MISSING_SET_SCISSOR, 0x15ed0aa, 0x15ed0aa,                          \
      "_GfxSetScissorRectangle", kSetScissorRectanglePrologue,                                 \
      eu4_gl_shadow_missing_set_scissor, (void *master, const void *rectangle),                \
      (master, rectangle), "header:1:8")                                                       \
    X(missing_draw_indexed_instanced, MISSING_DRAW_INDEXED_INSTANCED, 0x15eac9c, 0x15eac9c,    \
      "_GfxDrawIndexedInstanced", kPrologue6, eu4_gl_shadow_missing_draw_indexed_instanced,    \
      (void **handle, std::int32_t count_arg, std::int32_t instance_count),                    \
      (handle, count_arg, instance_count), "header:0:8")                                       \
    X(missing_draw_2d_lines, MISSING_DRAW_2D_LINES, 0x15ead87, 0x15ead87,                      \
      "_GfxDraw2dLines", kPrologue6, eu4_gl_shadow_missing_draw_2d_lines,                      \
      (void **handle, std::int32_t count, const float *vertices, const float *color,           \
       float width), (handle, count, vertices, color, width),                                  \
      "header:3:16;counted:2:1:8;witness:glEnd")                                               \
    X(missing_update_vertex_buffer_multiple, MISSING_UPDATE_VERTEX_BUFFER_MULTIPLE, 0x15ebe5f, \
      0x15ebe5f, "_GfxUpdateVertexBufferMultiple", kPrologue6,                                 \
      eu4_gl_shadow_missing_update_vertex_buffer_multiple,                                     \
      (void **handle, void *buffer, void *const *data, const std::int32_t *counts,             \
       std::int32_t range_count), (handle, buffer, data, counts, range_count),                 \
      "header:1:12")                                                                           \

#define EU4_GL_SHADOW_UNCERTAIN_SITES(X)                                                       \
    X(uncertain_update_texture_rectangle, UNCERTAIN_UPDATE_TEXTURE_RECTANGLE, 0x15ec72f,        \
      0x15ec72f, "_GfxUpdateTextureRectangle", kPrologue6,                                     \
      eu4_gl_shadow_uncertain_update_texture_rectangle, (void), (), "")                        \
    X(uncertain_write_screenshot, UNCERTAIN_WRITE_SCREENSHOT, 0x15ed1b5, 0x15ed1b5,            \
      "_GfxWriteScreenshot", kPrologue6, eu4_gl_shadow_uncertain_write_screenshot,            \
      (void), (), "")                                                                          \
    X(uncertain_write_texture_as_tga, UNCERTAIN_WRITE_TEXTURE_AS_TGA, 0x15ed272, 0x15ed27b,     \
      "_GfxWriteTextureAsTGA", kPrologue6, eu4_gl_shadow_uncertain_write_texture_as_tga,       \
      (void), (), "")                                                                          \
    X(uncertain_get_texture_buffer, UNCERTAIN_GET_TEXTURE_BUFFER, 0x15ed31d, 0x15ed322,         \
      "_GfxGetTextureBuffer", kPrologue6, eu4_gl_shadow_uncertain_get_texture_buffer,          \
      (void), (), "")

#define EU4_GL_SHADOW_BOUNDARY_SITES(X)                                                        \
    EU4_GL_SHADOW_MISSING_SITES(X)                                                             \
    EU4_GL_SHADOW_UNCERTAIN_SITES(X)

#define EU4_GL_LIVE_SITE_COUNT_ROW(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) +1
#define EU4_GL_BOUNDARY_SITE_COUNT_ROW(sel, id, entry, hook, sym, pro, wrapper, params, args, evidence) +1
inline constexpr int kEu4GlShadowSiteCount =
    0 EU4_GL_LIVE_SITES(EU4_GL_LIVE_SITE_COUNT_ROW)
      EU4_GL_SHADOW_BOUNDARY_SITES(EU4_GL_BOUNDARY_SITE_COUNT_ROW);
#undef EU4_GL_BOUNDARY_SITE_COUNT_ROW
#undef EU4_GL_LIVE_SITE_COUNT_ROW

#endif
