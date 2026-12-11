// Minimal live reconstructed-OpenGL seam.
//
// Authentic EU4 keeps its original OpenGL renderer; this dylib installs
// reconstructed engine entries through the shared transactional patcher. It
// links no GPU backend or Metal runtime; the only GPU entry it calls is the
// verified original OpenGL effect of the reconstructed function.
//
// Activation is the operator-pinned executable digest in
// `EU4_GL_LIVE_EXECUTABLE_SHA256`. Without it the library is inert, so the same
// source can be linked by the native control host. With it, every failed
// precondition terminates the process instead of leaving the original entry
// running as apparently successful reconstructed execution.
//
// Verified original contracts (pinned 1.37.5):
// - `_GfxCreateDepthStencilState` (`0x15e9d61`): the body overwrites rdi with
//   the 0x4c-byte allocation size without reading it, copies the 0x28-byte
//   descriptor from rsi to header +0x24, calls `SOpenGLDepthStencilState::Init`
//   and returns the header. `_GfxDestroyDepthStencilState` tail-jumps to the
//   same libc++ `operator delete`, so the reconstructed header's lifetime is
//   compatible.
// - `_GfxSetVertexBuffers` (`0x15ebf41`): master-state stores and the
//   backwards `glDisableVertexAttribArrayARB` walk documented in
//   `docs/knowledge/gfx/buffers/_GfxSetVertexBuffers.md`.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/gl.h>

#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "live_patch.h"
#include "process_identity.h"

#include <cstddef>
#include <cstdint>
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
constexpr uint32_t kSetVertexBuffersRva = 0x15ebf41;
constexpr uint8_t kSetVertexBuffersPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};

[[noreturn]] void refuse(const char *reason) {
    std::fprintf(stderr, "eu4_gl_live: %s\n", reason);
    std::_Exit(3);
}

[[nodiscard]] uint32_t load_u32(const void *base, std::size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

[[nodiscard]] const void *load_pointer(const void *base, std::size_t offset) {
    const void *value = nullptr;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

/* The original entry disables every attribute array of the current shader before it
 * stores the bindings (0x15ebf77-0x15ebfac): records at shader +0x10, count at +0x18,
 * record stride 0x28, location at +0x0c, walked backwards. */
void disable_current_shader_arrays(void *const *handle) {
    using namespace eu4::re::gfx;
    const void *master = *handle;
    const void *shader = load_pointer(master, kGfxDrawShaderOffset);
    if (shader == nullptr) return;
    const auto attributes =
        static_cast<std::int32_t>(load_u32(shader, kGfxShaderAttributeCountOffset));
    if (attributes <= 0) return;
    const void *records = load_pointer(shader, kGfxShaderAttributeBaseOffset);
    if (records == nullptr) refuse("the current shader has no attribute-record array");
    for (std::int32_t i = attributes - 1; i >= 0; i--) {
        const std::size_t offset =
            kGfxShaderAttributeLocationOffset + kGfxShaderAttributeStride * static_cast<std::size_t>(i);
        glDisableVertexAttribArray(load_u32(records, offset));
    }
}

}  // namespace

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_set_vertex_buffers(
    void **handle, std::int32_t count, void *const *buffers, std::uint32_t first_slot,
    const std::uint32_t *offsets, const std::uint32_t *strides) {
    using namespace eu4::re::gfx;
    if (handle == nullptr || *handle == nullptr || count < 0 ||
        (count != 0 && buffers == nullptr)) {
        refuse("invalid vertex-buffer binding arguments");
    }
    const auto n = static_cast<std::uint32_t>(count);
    if (static_cast<std::uint64_t>(first_slot) + n > kGfxVertexSlotCount) {
        refuse("vertex slot range outside the four-slot supported domain");
    }
    // The original skips a binding whose header identity (the GL buffer name) is zero.
    // Collapse that case to the shared null-binding path; the slot still advances.
    const void *admitted[kGfxVertexSlotCount] = {};
    for (std::uint32_t i = 0; i < n; i++) {
        const void *buffer = buffers[i];
        if (buffer != nullptr && load_u32(buffer, kGfxVertexBufferIdentityOffset) == 0) {
            buffer = nullptr;
        }
        admitted[i] = buffer;
    }
    char reason[192] = "";
    if (gfx_set_vertex_buffers(static_cast<void *const *>(handle), admitted, n, first_slot,
                               offsets, strides, reason, sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "vertex binding refused");
    }
    disable_current_shader_arrays(handle);
}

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
    const Eu4LiveSite sites[] = {
        {kDepthStateRva, "_GfxCreateDepthStencilState",
         static_cast<uint8_t>(sizeof kDepthStatePrologue), kDepthStatePrologue, 0,
         "replacement", "replacement",
         reinterpret_cast<void (*)(void)>(eu4_gl_live_create_depth_stencil_state)},
        {kSetVertexBuffersRva, "_GfxSetVertexBuffers",
         static_cast<uint8_t>(sizeof kSetVertexBuffersPrologue), kSetVertexBuffersPrologue, 0,
         "replacement", "replacement",
         reinterpret_cast<void (*)(void)>(eu4_gl_live_set_vertex_buffers)},
    };
    static Eu4PatchTx tx;
    int failed = -1;
    if (!eu4_patch_install(&tx,
                           reinterpret_cast<const uint8_t *>(identity.image_base),
                           static_cast<size_t>(text_lo), static_cast<size_t>(text_hi),
                           sites, 2, nullptr, nullptr, &failed)) {
        char message[192];
        std::snprintf(message, sizeof message,
                      "patch transaction refused %s @ 0x%x (restored)",
                      failed >= 0 ? sites[failed].symbol : "site", 
                      failed >= 0 ? sites[failed].rva : 0u);
        refuse(message);
    }
}
