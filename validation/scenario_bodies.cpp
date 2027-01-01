// Substitute body for the replay control, compiled into a copy of the candidate
// library. EU4_SCENARIO_BODY=wrong draws a smaller rectangle than the recorded
// fake original.

#include <OpenGL/gl.h>

#include <cstdint>
#include <cstdlib>
#include <cstring>

extern "C" __attribute__((visibility("default")))
void eu4_gl_live_draw_2d_lines(void **, std::int32_t, const float *, const float *color,
                               float) {
    const char *body = std::getenv("EU4_SCENARIO_BODY");
    const GLsizei side = body != nullptr && std::strcmp(body, "wrong") == 0 ? 1 : 2;
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, side, side);
    glClearColor(color[0], color[1], color[2], color[3]);
    glClear(GL_COLOR_BUFFER_BIT);
    glDisable(GL_SCISSOR_TEST);
}
