// Pure C++ reconstruction of `_GfxSetShader` (entry RVA 0x15ebbb0, pinned
// image b3d38876...141d); see docs/knowledge/gfx/shaders/_GfxSetShader.md.
// The master store and dirty flags are shared by both live adapters; the GL
// effects are supplied by the reconstructed-OpenGL adapter through callbacks.

#ifndef EU4_RE_RECONSTRUCTION_GFX_SET_SHADER_HPP
#define EU4_RE_RECONSTRUCTION_GFX_SET_SHADER_HPP

#include <cstddef>
#include <cstdint>

#include "gfx_draw.hpp"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxShaderProgramOffset = 0x00;
inline constexpr std::size_t kGfxShaderStageFlag0Offset = 0x04;
inline constexpr std::size_t kGfxShaderStageFlag1Offset = 0x08;
inline constexpr std::size_t kGfxShaderOrdinaryLocationOffset = 0x1c;
inline constexpr std::size_t kGfxShaderOrdinaryLocationCount = 6;
inline constexpr std::size_t kGfxShaderSamplerLocationOffset = 0x34;
inline constexpr std::size_t kGfxShaderSamplerLocationCount = 16;
inline constexpr std::size_t kGfxShaderVertexSamplerLocationOffset = 0x74;
inline constexpr std::size_t kGfxShaderHeaderSize = 0x78;

// The original calls `SShaderOpenGL::SetAll` and disables each old attribute
// array through function pointers in the GL adapter. Supplying callbacks keeps
// the transition order and CPU stores in one owner while leaving backend calls
// to the adapter. A null callback is the backend-neutral CPU-only path.
struct GfxShaderEffects final {
    void *context = nullptr;
    void (*disable_attribute)(void *context, std::uint32_t location) = nullptr;
    void (*set_all)(void *context, const void *shader) = nullptr;
};

// Apply the original `_GfxSetShader` transition semantics:
//   - a null replacement or a replacement equal to the current shader is a no-op;
//   - a differing non-null replacement disables the old shader's attribute arrays
//     in reverse order, calls SetAll for the new shader, stores the new shader at
//     `master + 0x70`, and sets dirty bytes `+0x128` and `+0x170` to 1.
// Preconditions mirror the original: `handle` is readable, `*handle` is a
// readable master through `+0x170`, and any dereferenced old/new shader header
// is readable for the fields the original reads. Live adapters add fault guards
// before calling this owner.
Eu4Status gfx_set_shader(void *const *handle, const void *shader,
                         const GfxShaderEffects *effects,
                         char *reason, std::size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif
