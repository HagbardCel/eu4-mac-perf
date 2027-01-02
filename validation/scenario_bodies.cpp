// The replay control's own answer for `draw_2d_lines`, compiled into a copy of
// the candidate library, whether or not the candidate has a body for it.
// EU4_SCENARIO_BODY=absent reports the function as missing and =wrong draws a
// smaller rectangle than the recorded fake original.

#include "live/eu4_gl_shadow_internal.h"

#include <OpenGL/gl.h>
#include <dlfcn.h>

#include <cstdint>
#include <cstdlib>
#include <cstring>

extern "C" __attribute__((visibility("default")))
void substitute_draw_2d_lines(void **, std::int32_t, const float *, const float *color,
                              float) {
    const char *body = std::getenv("EU4_SCENARIO_BODY");
    const GLsizei side = body != nullptr && std::strcmp(body, "wrong") == 0 ? 1 : 2;
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, side, side);
    glClearColor(color[0], color[1], color[2], color[3]);
    glClear(GL_COLOR_BUFFER_BIT);
    glDisable(GL_SCISSOR_TEST);
}
// end of the substitute

namespace {

[[maybe_unused]] const bool substituted = [] {
    eu4::gl_shadow::g_optional_body = [](const char *name) -> void * {
        if (std::strcmp(name, "eu4_gl_live_draw_2d_lines") != 0) return dlsym(RTLD_SELF, name);
        const char *body = std::getenv("EU4_SCENARIO_BODY");
        if (body != nullptr && std::strcmp(body, "absent") == 0) return nullptr;
        return reinterpret_cast<void *>(substitute_draw_2d_lines);
    };
    return true;
}();

}  // namespace
