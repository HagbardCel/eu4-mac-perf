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

/* Explicit per-call state supplied by the replacement and shadow wrappers.
 * The original reads and writes engine-image counters and cache slots; shadow
 * routes those to its own storage through this structure. */
struct Eu4GlLiveIndexState final {
    std::int32_t *count = nullptr;
    std::uint32_t *top = nullptr;
    void **cache = nullptr;
    std::size_t capacity = 0;
};

inline thread_local Eu4GlLiveIndexState *eu4_gl_live_index_state = nullptr;
inline thread_local std::int32_t *eu4_gl_live_vertex_count = nullptr;

/* Replacement wrappers bind the native drawable frame 0; shadow supplies the
 * same explicit state with its private drawable. */
inline thread_local std::uint32_t eu4_gl_live_default_fbo = 0;
inline thread_local void **eu4_gl_live_master_slot = nullptr;

#endif
