// Probes that need the recorder's internals. The native live host compiles this
// file in place of the recorder, so the production source does not carry them.
#include "capture/gl_interpose.mm"

static void instanced_original(GLenum, GLsizei, GLenum, const void *, GLsizei) {}

// One instanced draw on the current context through the routed wrapper. Its
// original does nothing, so no program or buffer is needed.
extern "C" void eu4_gl_capture_shadow_probe_instanced(void) {
    g_instanced.store(instanced_original);
    capture_instanced(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, nullptr, 2);
}
