// Minimal live reconstructed-OpenGL seam.
//
// Authentic EU4 keeps its original OpenGL renderer; this dylib installs one
// reconstructed engine entry (`_GfxCreateDepthStencilState`) through the shared
// transactional patcher. It links no GPU backend, context or Metal runtime.
//
// Activation is the operator-pinned executable digest in
// `EU4_GL_LIVE_EXECUTABLE_SHA256`. Without it the library is inert, so the same
// source can be linked by the native control host. With it, every failed
// precondition terminates the process instead of leaving the original entry
// running as apparently successful reconstructed execution.
//
// Verified original contract (`0x15e9d61`, pinned 1.37.5): the body overwrites
// rdi with the 0x4c-byte allocation size without reading it, copies the 0x28-byte
// descriptor from rsi to header +0x24, calls `SOpenGLDepthStencilState::Init`
// and returns the header. `_GfxDestroyDepthStencilState` tail-jumps to the same
// libc++ `operator delete`, so the reconstructed header's lifetime is compatible.

#include "engine/gfx_state.hpp"
#include "live_patch.h"
#include "process_identity.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_depth_stencil_state(void *handle, const void *description) {
    (void)handle;
    return eu4::re::gfx::gfx_create_depth_state(description);
}

namespace {

constexpr uint32_t kDepthStateRva = 0x15e9d61;
constexpr uint8_t kDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};

[[noreturn]] void refuse(const char *reason) {
    std::fprintf(stderr, "eu4_gl_live: %s\n", reason);
    std::_Exit(3);
}

}  // namespace

__attribute__((constructor)) static void eu4_gl_live_install(void) {
    const char *pinned = std::getenv("EU4_GL_LIVE_EXECUTABLE_SHA256");
    if (pinned == nullptr) return;
    Eu4ProcessIdentity identity = {};
    const char *reason = nullptr;
    if (!eu4_collect_process_identity(
            reinterpret_cast<const void *>(&eu4_gl_live_install), &identity,
            &reason) ||
        !identity.image_matched) {
        refuse(reason != nullptr ? reason : "process identity unavailable");
    }
    if (std::strcmp(identity.executable_sha256, pinned) != 0) {
        refuse("executable identity is not the admitted original");
    }
    uint64_t text_lo = 0, text_hi = 0;
    if (!eu4_text_range(identity.image_base, &text_lo, &text_hi, nullptr)) {
        refuse("the admitted executable has no patchable __text extent");
    }
    const Eu4LiveSite site = {
        kDepthStateRva, "_GfxCreateDepthStencilState",
        static_cast<uint8_t>(sizeof kDepthStatePrologue), kDepthStatePrologue, 0,
        "replacement", "replacement",
        reinterpret_cast<void (*)(void)>(eu4_gl_live_create_depth_stencil_state)};
    static Eu4PatchTx tx;
    int failed = -1;
    if (!eu4_patch_install(&tx,
                           reinterpret_cast<const uint8_t *>(identity.image_base),
                           static_cast<size_t>(text_lo), static_cast<size_t>(text_hi),
                           &site, 1, nullptr, nullptr, &failed)) {
        char message[192];
        std::snprintf(message, sizeof message,
                      "patch transaction refused %s @ 0x%x (restored)", site.symbol,
                      site.rva);
        refuse(message);
    }
}
