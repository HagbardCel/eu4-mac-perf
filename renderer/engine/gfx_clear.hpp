// Pure C++ reconstruction of `_GfxClear`'s CPU translation. The GL effect is
// replaced by a canonical `Eu4Clear`; the owning seam chooses the target.

#ifndef EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP
#define EU4_RE_RECONSTRUCTION_GFX_CLEAR_HPP

#include <cstdint>

#include "workload.h"

namespace eu4::re::gfx {

// Translate one `_GfxClear(master, flags, color)` call. `color` may be null,
// in which case the pinned default clear colour (0, 0, 0, 1) is used; a
// non-null colour supplies all four RGBA components. The scissor rectangle is
// read from the master and may match either the default target or a bound
// render target; the caller resolves the target index (left EU4_NO_TARGET).
bool gfx_clear_translate(const void *master, uint32_t flags, const float *color,
                         Eu4Clear *out) noexcept;

}  // namespace eu4::re::gfx

#endif
