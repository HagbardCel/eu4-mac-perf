// Pure C++ reconstruction of `_GfxClear`'s CPU translation. The GL effect is
// replaced by a canonical `Eu4Clear`; the owning seam chooses the target.

#ifndef EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP
#define EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP

#include <cstdint>

#include "workload.h"

namespace eu4::re::gfx {

// Translate one `_GfxClear(master, flags, color)` call. `color` may be null,
// in which case the pinned default clear colour (0, 0, 0, 1) is used. A
// non-null colour is refused by the supported domain. The target index is left
// EU4_NO_TARGET for the caller to resolve.
bool gfx_clear_translate(const void *master, uint32_t flags, const float *color,
                         Eu4Clear *out) noexcept;

}  // namespace eu4::re::gfx

#endif
