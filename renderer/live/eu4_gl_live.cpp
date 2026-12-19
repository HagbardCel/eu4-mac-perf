// Minimal live reconstructed-OpenGL seam. This dylib installs exactly one explicitly
// selected replacement through the shared transactional patcher: the qualified
// `_GfxCreateDepthStencilState` by default, `_GfxCreateBlendState` for
// `EU4_GL_LIVE_SITE=blend_state`, the narrowed `_GfxSetVertexBuffers` for
// `EU4_GL_LIVE_SITE=vertex_buffers`, or `_GfxSetShader` for
// `EU4_GL_LIVE_SITE=shader`. Unknown selections are refused.
//
// Activation is the pinned digest in `EU4_GL_LIVE_EXECUTABLE_SHA256`; without it the
// library is inert, and a failed precondition terminates rather than running the original.
//
// Verified original contracts (pinned 1.37.5): `_GfxCreateDepthStencilState`
// (`0x15e9d61`) fills a 0x4c-byte header and returns it; `_GfxSetVertexBuffers`
// (`0x15ebf41`) stores the master bindings; `_GfxSetShader` (`0x15ebbb0`) performs
// the old-shader attribute disable walk, `SShaderOpenGL::SetAll`, the current-shader
// store and both dirty-byte writes. The vertex-binding replacement admits only the
// authentic loading-screen null-shader domain; the shader replacement preserves the
// full transition semantics through direct GL calls.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include "engine/gfx_set_shader.hpp"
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

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_blend_state(void *handle, const void *description) {
    (void)handle;
    return eu4::re::gfx::gfx_create_blend_state(description);
}

namespace {

constexpr uint32_t kDepthStateRva = 0x15e9d61;
constexpr uint8_t kDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint32_t kSetShaderRva = 0x15ebbb0;
constexpr uint8_t kSetShaderPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kSetVertexBuffersRva = 0x15ebf41;
constexpr uint8_t kSetVertexBuffersPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kCreateBlendStateRva = 0x15e9d11;
constexpr uint8_t kCreateBlendPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};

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

[[nodiscard]] std::int32_t load_i32(const void *base, std::size_t offset) {
    std::int32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

void gl_disable_vertex_attribute(void *, std::uint32_t location) {
    glDisableVertexAttribArray(static_cast<GLuint>(location));
}

void gl_set_shader_all(void *, const void *shader) {
    using namespace eu4::re::gfx;
    if (load_u32(shader, kGfxShaderStageFlag0Offset) == 0 ||
        load_u32(shader, kGfxShaderStageFlag1Offset) == 0) {
        return;
    }
    glUseProgram(static_cast<GLuint>(load_u32(shader, kGfxShaderProgramOffset)));
    for (std::uint32_t i = 0; i < kGfxShaderSamplerLocationCount; ++i) {
        glUniform1i(load_i32(shader, kGfxShaderSamplerLocationOffset + 4u * i),
                    static_cast<GLint>(i));
    }
    glUniform1i(load_i32(shader, kGfxShaderVertexSamplerLocationOffset), 15);
}

}  // namespace

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_set_shader(
    void **handle, void *shader) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr ||
        !eu4_live_range_readable(master, kGfxDrawVertexDirtyOffset + 1)) {
        refuse("the engine master is null or unreadable");
    }
    if (shader != nullptr) {
        const void *previous = load_pointer(master, kGfxDrawShaderOffset);
        if (previous != shader) {
            if (previous != nullptr) {
                if (!eu4_live_range_readable(
                        previous, kGfxShaderAttributeCountOffset + sizeof(std::uint32_t))) {
                    refuse("the old shader header is unreadable");
                }
                const std::uint32_t count =
                    load_u32(previous, kGfxShaderAttributeCountOffset);
                if (load_i32(previous, kGfxShaderAttributeCountOffset) > 0) {
                    const void *records =
                        load_pointer(previous, kGfxShaderAttributeBaseOffset);
                    const std::uint64_t bytes =
                        static_cast<std::uint64_t>(count) * kGfxShaderAttributeStride;
                    if (records == nullptr || bytes > SIZE_MAX ||
                        !eu4_live_range_readable(records, static_cast<std::size_t>(bytes))) {
                        refuse("the old shader attribute array is unreadable");
                    }
                }
            }
            if (!eu4_live_range_readable(
                    shader, kGfxShaderStageFlag1Offset + sizeof(std::uint32_t))) {
                refuse("the shader stage flags are unreadable");
            }
            if (load_u32(shader, kGfxShaderStageFlag0Offset) != 0 &&
                load_u32(shader, kGfxShaderStageFlag1Offset) != 0 &&
                !eu4_live_range_readable(shader, kGfxShaderHeaderSize)) {
                refuse("the shader location table is unreadable");
            }
        }
    }
    GfxShaderEffects effects = {nullptr, gl_disable_vertex_attribute, gl_set_shader_all};
    char reason[192] = "";
    if (gfx_set_shader(static_cast<void *const *>(handle), shader, &effects, reason,
                       sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "shader replacement refused");
    }
}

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
    if (load_pointer(master, kGfxDrawShaderOffset) != nullptr) {
        refuse("current shader outside the admitted null-shader domain");
    }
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
    // One explicit intervention per session from the typed registration table.
    // Unknown selections are refused; depth_state remains the default.
    struct GlLiveRegistration {
        const char *selector;
        uint32_t rva;
        const char *symbol;
        uint8_t length;
        const uint8_t *prefix;
        void (*wrapper)(void);
    };
    static const GlLiveRegistration registrations[] = {
        {"depth_state", kDepthStateRva, "_GfxCreateDepthStencilState",
         static_cast<uint8_t>(sizeof kDepthStatePrologue), kDepthStatePrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_create_depth_stencil_state)},
        {"vertex_buffers", kSetVertexBuffersRva, "_GfxSetVertexBuffers",
         static_cast<uint8_t>(sizeof kSetVertexBuffersPrologue), kSetVertexBuffersPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_set_vertex_buffers)},
        {"shader", kSetShaderRva, "_GfxSetShader",
         static_cast<uint8_t>(sizeof kSetShaderPrologue), kSetShaderPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_set_shader)},
        {"blend_state", kCreateBlendStateRva, "_GfxCreateBlendState",
         static_cast<uint8_t>(sizeof kCreateBlendPrologue), kCreateBlendPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_create_blend_state)},
    };
    const char *selection = std::getenv("EU4_GL_LIVE_SITE");
    if (selection == nullptr) selection = "depth_state";
    const GlLiveRegistration *chosen = nullptr;
    for (const GlLiveRegistration &registration : registrations) {
        if (std::strcmp(selection, registration.selector) == 0) {
            chosen = &registration;
            break;
        }
    }
    if (chosen == nullptr) refuse("unknown EU4_GL_LIVE_SITE selection");
    Eu4LiveSite site = {
        chosen->rva, chosen->symbol, chosen->length, chosen->prefix, 0,
        "replacement", "replacement", chosen->wrapper};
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
