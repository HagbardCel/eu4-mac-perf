#ifndef EU4_GL_SHADOW_MISSING_SITES_H
#define EU4_GL_SHADOW_MISSING_SITES_H

#include <cstdint>

/* Harness-owned shadow hooks for direct GL callers whose reconstructed G
 * implementation is not part of the 36-site candidate inventory. The hook
 * executes O once and reports a missing implementation without claiming G. */
static constexpr uint8_t kShadowMissingDestroyIB[] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
static constexpr uint8_t kShadowMissingGenerateMips[] = {
    0x55, 0x48, 0x89, 0xe5, 0x8b, 0x76, 0x04};
static constexpr uint8_t kShadowMissingSetScissor[] = {
    0x55, 0x48, 0x89, 0xe5, 0x0f, 0xbf, 0x56, 0x04};

#define EU4_GL_SHADOW_MISSING_SITES(X)                                                     \
    X("missing_destroy_index_buffer", 0x15ec1e6, 0x15ec1eb, "_GfxDestroyIndexBuffer",     \
      kShadowMissingDestroyIB, eu4_gl_shadow_missing_destroy_index_buffer)                  \
    X("missing_generate_mipmaps", 0x15ec6fd, 0x15ec702, "_GfxGenerateMipMaps",            \
      kShadowMissingGenerateMips, eu4_gl_shadow_missing_generate_mipmaps)                   \
    X("missing_set_scissor", 0x15ed0aa, 0x15ed0aa, "_GfxSetScissorRectangle",             \
      kShadowMissingSetScissor, eu4_gl_shadow_missing_set_scissor)

#endif
