// Minimal live reconstructed-OpenGL seam. This dylib installs only the qualified
// `_GfxCreateDepthStencilState` replacement through the shared transactional patcher.
// The reconstructed `_GfxSetVertexBuffers` entry below is candidate functionality and is
// intentionally not installed: broadening the active intervention scope needs the
// approved trace extension, not an incidental deployment change.
//
// Activation is the operator-pinned executable digest in
// `EU4_GL_LIVE_EXECUTABLE_SHA256`; without it the library is inert. With it, a failed
// precondition terminates the process instead of leaving the original entry running as
// apparently successful reconstructed execution.
//
// Verified original contracts (pinned 1.37.5): `_GfxCreateDepthStencilState`
// (`0x15e9d61`) fills a 0x4c-byte header and returns it; `_GfxSetVertexBuffers`
// (`0x15ebf41`) stores the master bindings after a backwards
// `glDisableVertexAttribArrayARB` walk over the current shader's attribute records.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "live/live_patch.h"
#include "live/readable_range.h"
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
 * stores the bindings (0x15ebf77-0x15ebfac). */
void disable_current_shader_arrays(const void *master) {
    using namespace eu4::re::gfx;
    const void *shader = load_pointer(master, kGfxDrawShaderOffset);
    if (shader == nullptr) return;
    if (!eu4_live_range_readable(shader, kGfxShaderAttributeCountOffset + sizeof(uint32_t))) {
        refuse("the current shader header is unreadable");
    }
    const auto attributes =
        static_cast<std::int32_t>(load_u32(shader, kGfxShaderAttributeCountOffset));
    if (attributes <= 0) return;
    const void *records = load_pointer(shader, kGfxShaderAttributeBaseOffset);
    if (!eu4_live_range_readable(records,
                                 kGfxShaderAttributeStride * static_cast<std::size_t>(attributes))) {
        refuse("the current shader attribute records are unreadable");
    }
    if (CGLGetCurrentContext() == nullptr) refuse("no current OpenGL context");
    for (std::int32_t i = attributes - 1; i >= 0; i--) {
        const std::size_t offset = kGfxShaderAttributeLocationOffset +
                                   kGfxShaderAttributeStride * static_cast<std::size_t>(i);
        glDisableVertexAttribArrayARB(load_u32(records, offset));
    }
}

}  // namespace

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_set_vertex_buffers(
    void **handle, std::int32_t count, void *const *buffers, std::uint32_t first_slot,
    const std::uint32_t *offsets, const std::uint32_t *strides) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr || !eu4_live_range_readable(master, kGfxDrawVertexDirtyOffset + 1)) {
        refuse("the engine master is null or unreadable");
    }
    if (count < 0 || !gfx_vertex_binding_admitted(static_cast<std::uint32_t>(count),
                                                  first_slot)) {
        refuse("vertex binding outside the four-slot supported domain");
    }
    const auto n = static_cast<std::uint32_t>(count);
    // The original skips a binding whose header identity (the GL buffer name) is zero.
    // Collapse that case to the shared null-binding path; the slot still advances.
    const void *admitted[kGfxVertexSlotCount] = {};
    if (!eu4_live_binding_inputs_readable(n, buffers, offsets, strides,
                                          kGfxVertexBufferHeaderSize)) {
        refuse("the vertex binding inputs are unreadable");
    }
    for (std::uint32_t i = 0; i < n; i++) {
        if (buffers[i] != nullptr &&
            load_u32(buffers[i], kGfxVertexBufferIdentityOffset) != 0) {
            admitted[i] = buffers[i];
        }
    }
    disable_current_shader_arrays(master);
    char reason[192] = "";
    if (gfx_set_vertex_buffers(static_cast<void *const *>(handle), admitted, n, first_slot,
                               offsets, strides, reason, sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "vertex binding refused");
    }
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
