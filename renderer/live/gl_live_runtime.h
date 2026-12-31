#ifndef EU4_GL_LIVE_RUNTIME_H
#define EU4_GL_LIVE_RUNTIME_H

#include <cstddef>
#include <cstdint>

/* One shared failure transport for reconstructed G bodies. The replacement
 * ABI wrappers convert a failure to their established process exit. The
 * in-process shadow catches it after restoring the original context. */
struct Eu4GlLiveFailure final {
    char reason[192];
};

inline thread_local bool eu4_gl_live_shadow_trap = false;
inline thread_local char eu4_gl_live_shadow_reason[192] = {};

inline void eu4_gl_live_record_shadow_failure(const char *reason) {
    if (reason == nullptr) reason = "reconstructed GL refusal";
    std::size_t used = 0;
    while (used + 1 < sizeof eu4_gl_live_shadow_reason && reason[used] != '\0') {
        eu4_gl_live_shadow_reason[used] = reason[used];
        ++used;
    }
    eu4_gl_live_shadow_reason[used] = '\0';
}

/* G's own index-buffer accounting. The original reads and writes the engine
 * image's shared count/cache; the shadow must never touch those addresses. */
struct Eu4GlShadowIndexState final {
    std::int32_t count = 0;
    std::uint32_t top = 0;
    void **cache = nullptr;
    std::size_t capacity = 0;
};

inline thread_local Eu4GlShadowIndexState *eu4_gl_live_shadow_index_state = nullptr;
inline thread_local std::int32_t *eu4_gl_live_shadow_vertex_count = nullptr;

/* Replacement wrappers bind the drawable frame 0. Shadow routes default
 * presentation state to its offscreen framebuffer through the same body. */
inline thread_local std::uint32_t eu4_gl_live_shadow_default_fbo = 0;

#endif
