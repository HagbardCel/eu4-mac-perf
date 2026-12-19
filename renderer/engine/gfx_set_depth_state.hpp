// Shared reconstructed CPU contract for `_GfxSetDepthStencilState`
// (entry RVA 0x15ea261, pinned image b3d38876...141d).

#ifndef EU4_RE_RECONSTRUCTION_GFX_SET_DEPTH_STATE_HPP
#define EU4_RE_RECONSTRUCTION_GFX_SET_DEPTH_STATE_HPP

#include <cstddef>
#include <cstdint>

#include "workload.h"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxDepthSnapshotOffset = 0x30;
inline constexpr std::size_t kGfxDepthSnapshotSize = 0x24;
inline constexpr std::size_t kGfxDepthCurrentStateOffset = 0x88;
/* Master extent covering the copied snapshot and current-state slot. */
inline constexpr std::size_t kGfxDepthMasterExtent = 0x90;

/* The original compares each state field against the master snapshot and
 * calls the corresponding GL effect only when it differs, then copies all
 * 0x24 state bytes to master+0x30 (including padding). The callbacks preserve
 * that exact order and conditional-skip behavior. */
struct GfxDepthStateEffects final {
    void *context = nullptr;
    void (*depth_mask)(void *, bool) = nullptr;
    void (*depth_enable)(void *, bool) = nullptr;
    void (*depth_func)(void *, std::uint32_t) = nullptr;
    void (*stencil_enable)(void *, bool) = nullptr;
    void (*stencil_mask)(void *, std::uint32_t) = nullptr;
    void (*stencil_func)(void *, std::uint32_t, std::uint32_t) = nullptr;
    void (*stencil_op)(void *, std::uint32_t, std::uint32_t, std::uint32_t) = nullptr;
};

/* `state == nullptr` selects the current state pointer at master+0x88.
 * Wrappers own pointer-range validation before calling this CPU contract. */
Eu4Status gfx_set_depth_state(void *const *handle, const void *state,
                              const GfxDepthStateEffects *effects,
                              char *reason, std::size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif
