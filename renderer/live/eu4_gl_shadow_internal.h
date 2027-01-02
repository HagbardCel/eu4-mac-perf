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
#include "gl/readback.h"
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
extern CGLContextObj g_original_context;
extern Eu4GlDrawableSpec g_shadow_drawable_spec;
extern std::uint32_t g_shadow_width;
extern std::uint32_t g_shadow_height;
extern int (*g_shadow_drawable_observer)(Eu4GlDrawableSpec *drawable);

bool ensure_shadow_drawable();
bool require_shadow_drawable(Call &call, bool force = false);
bool build_initial_master(Call &call, const std::uint8_t *original, std::uint32_t *missing,
                          std::uint8_t *&master);

// Contents of one GL object in the current context. A target's extent follows its pixels.
bool read_gl_buffer(GLenum target, GLuint name, std::vector<std::uint8_t> &out);
bool read_gl_texture(GLuint name, GLenum target, std::uint32_t level,
                     Eu4GlTextureLevel &descriptor, std::vector<std::uint8_t> &out, char *why,
                     std::size_t why_size);
bool read_gl_target(std::vector<std::uint8_t> &out);

// The same contents of the original, recorded or recalled.
bool read_original_buffer(GLenum target, GLuint name, std::vector<std::uint8_t> &out);
bool read_original_texture(const std::uint8_t *header, GLenum target, std::uint32_t level,
                           Eu4GlTextureLevel &descriptor, std::vector<std::uint8_t> &out,
                           char *why, std::size_t why_size);
bool read_original_target(std::vector<std::uint8_t> &out);
bool compare_texture_level(Call &call, const uint8_t *original_header,
                           const uint8_t *candidate_header, GLenum target,
                           uint32_t level, uint32_t width, uint32_t height,
                           const char *what);
bool compare_buffer_contents(Call &call, GLenum target, const void *original_header,
                             const void *candidate_header, std::size_t name_offset,
                             bool contents_defined, std::size_t offset, std::size_t length);

// The candidate's half of the transport. A shadow library links one implementation:
// gl_shadow_candidate.cpp for G or metal_shadow_candidate.mm for M. Contents are returned
// as the matching GL read of the original returns them.
bool candidate_open(Eu4GlDrawableSpec &drawable, char *reason, std::size_t reason_size);
bool candidate_opened();
// Makes the candidate's GL context current; for M none, so that a body cannot use GL.
bool candidate_activate();
// Completes a fresh master: capabilities, initial state and backend context.
bool candidate_initialize(std::uint8_t *master);
bool candidate_set_srgb(bool enabled);
// Completes the GPU work of one rendering call.
void candidate_complete();
bool candidate_present(std::vector<std::uint8_t> &frame);
bool candidate_shutdown();
// Storage beyond the original's extent is the Metal candidate's own business.
bool candidate_buffer(const void *header, std::size_t name_offset, GLenum target,
                      std::size_t extent, std::vector<std::uint8_t> &out);
// A level that Metal storage does not have gets an empty descriptor.
bool candidate_texture(const std::uint8_t *header, GLenum target, std::uint32_t level,
                       Eu4GlTextureLevel &descriptor, std::vector<std::uint8_t> &out,
                       char *why, std::size_t why_size);
bool candidate_target(std::vector<std::uint8_t> &out);
// False if the candidate keeps no such device state; later drawing then shows it.
bool candidate_scissor(GLint (&box)[4]);
bool candidate_buffer_exists(std::uint32_t name);
void candidate_delete_index_buffer(void *header);
// Resolves the body of an optional site, or null.
extern void *(*g_optional_body)(const char *name);

// G's candidate only.
extern CGLContextObj g_shadow_context;
bool query_shadow_capabilities(std::uint8_t *caps);

// Per-site rules (gl_shadow_sites.cpp) used by the transport.
bool texture_kind(std::uint32_t kind);
void remember_stale_master_binding(void *object, std::uint32_t kind, void *shadow);

bool sync_master(Call &call, void *original, std::uint32_t *missing_fields = nullptr,
                 std::uint32_t *required_bits = nullptr);
bool compare_master(const uint8_t *original, const char *kind_reason);

}  // namespace eu4::gl_shadow

#endif
