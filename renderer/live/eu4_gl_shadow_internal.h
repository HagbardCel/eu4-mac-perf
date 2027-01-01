#ifndef EU4_GL_SHADOW_INTERNAL_H
#define EU4_GL_SHADOW_INTERNAL_H

// Internal GL-shadow declarations shared with the native adapter controls.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <cstddef>
#include <cstdint>

#include "engine/gfx_state.hpp"
#include "gl/context.h"
#include "gl/drawable.h"
#include "live/gl_live_runtime.h"
#include "live/gl_shadow_sites.h"
#include "live/shadow_core.h"

namespace eu4::gl_shadow {

using namespace eu4::shadow;

inline constexpr std::size_t kMasterExtent = eu4::re::gfx::kGfxMasterSize;
inline constexpr std::size_t kShaderExtent = 0x78, kTextureExtent = 0x44,
    kVertexExtent = 0x0c, kIndexExtent = 0x08, kRasterExtent = 0x2c,
    kBlendExtent = 0x48, kDepthExtent = 0x4c;

enum ObjectKind : std::uint32_t {
    State, Shader, Texture, VertexBuffer, IndexBuffer, Target, ConstantBuffer, Sampler};

extern std::int32_t g_vertex_count;
extern std::int32_t g_index_count;
extern std::uint32_t g_index_top;
extern void *g_index_cache[256];
extern Eu4GlLiveIndexState g_index_state;
extern CGLContextObj g_shadow_context;
extern CGLContextObj g_original_context;
extern Eu4GlDrawableSpec g_shadow_drawable_spec;

bool query_shadow_capabilities(uint8_t *caps);
bool compare_texture_level(Call &call, const uint8_t *original_header,
                           const uint8_t *candidate_header, GLenum target,
                           uint32_t level, uint32_t width, uint32_t height,
                           const char *what);
bool ensure_shadow_drawable();
bool require_shadow_drawable(Call &call, bool force);
bool set_current_context(CGLContextObj target);
void install_backend_ops();
extern int (*g_shadow_drawable_observer)(Eu4GlDrawableSpec *drawable);
// Resolves the candidate body of an optional site, or null.
extern void *(*g_optional_body)(const char *name);

bool sync_master(Call &call, void *original, std::uint32_t *missing_fields = nullptr,
                 std::uint32_t *required_bits = nullptr);
bool compare_master(const uint8_t *original, const char *kind_reason);

}  // namespace eu4::gl_shadow

#endif
