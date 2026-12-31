// Live OpenGL reconstruction on the original engine's context. With the pinned
// executable digest, install a selected entry or the entire registration table.
// Verified original contracts (pinned 1.37.5): `_GfxCreateDepthStencilState`
// (`0x15e9d61`) fills a 0x4c-byte header and returns it; `_GfxSetVertexBuffers`
// (`0x15ebf41`) stores the master bindings; `_GfxSetShader` (`0x15ebbb0`) performs
// the old-shader attribute disable walk, `SShaderOpenGL::SetAll`, the current-shader
// store and both dirty-byte writes; `_GfxSetTextures` (`0x15ecbf2`) walks the
// pointer arrays and, through `InternalSetTextureAndSamplerState`, binds each
// texture/sampler and updates the texture cache signature. The vertex-binding
// replacement preserves the original semantics, including the current-shader
// attribute-disable walk, through direct GL calls; the shader and texture
// replacements likewise preserve the full transition semantics.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include "engine/gfx_draw.hpp"
#include "engine/gfx_set_depth_state.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "live/live_patch.h"
#include "live/gl_shadow_missing_sites.h"
#include "live/gl_live_runtime.h"
#include "live/readable_range.h"
#include "process_identity.h"

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <new>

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

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_rasterizer_state(void *handle, const void *description) {
    (void)handle;
    return eu4::re::gfx::gfx_create_rasterizer_state(description);
}

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_shader(void *handle) {
    (void)handle;
    auto *header = static_cast<std::uint8_t *>(::operator new(0x78));
    const std::uint64_t zero = 0;
    std::memcpy(header + 4, &zero, sizeof zero);
    const GLuint program = glCreateProgram();
    std::memcpy(header, &program, sizeof program);
    return header;
}

extern "C" [[noreturn]] __attribute__((noinline, visibility("default")))
void eu4_gl_live_refuse_domain(const char *site, const char *reason) {
    if (eu4_gl_live_shadow_trap) {
        eu4_gl_live_record_shadow_failure(reason);
        throw Eu4GlLiveFailure{};
    }
    using Observer = void (*)(const char *, const char *);
    auto observe = reinterpret_cast<Observer>(dlsym(RTLD_DEFAULT, "eu4_gl_capture_refused"));
    if (observe) observe(site, reason);
    std::fprintf(stderr, "eu4_gl_live: %s: %s\n", site, reason);
    std::_Exit(4);
}

namespace {
bool gl_shader_source_readable(const char *source, std::size_t limit) {
    if (source == nullptr) return false;
    std::size_t current = 0;
    while (current < limit) {
        const auto address = reinterpret_cast<std::uintptr_t>(source + current);
        const std::size_t page = 4096u - (address & 0xfffu);
        const std::size_t chunk =
            page < limit - current ? page : limit - current;
        if (!eu4_live_range_readable(source + current, chunk)) return false;
        if (std::memchr(source + current, 0, chunk) != nullptr) return true;
        current += chunk;
    }
    return false;
}
}  // namespace

extern "C" __attribute__((visibility("default"))) int
eu4_gl_live_add_vertex_shader(void *master, void *shader, const char *source) {
    (void)master;
    if (shader == nullptr || !eu4_live_range_readable(shader, 0x0cu)) {
        eu4_gl_live_refuse_domain(
            "add_vertex_shader", "the vertex shader header is null or unreadable");
    }
    if (!gl_shader_source_readable(source, 1u << 20)) {
        eu4_gl_live_refuse_domain(
            "add_vertex_shader", "the vertex shader source is null or unreadable");
    }
    std::uint32_t old_program = 0;
    std::uint32_t old_stage = 0;
    std::memcpy(&old_program, shader, sizeof old_program);
    std::memcpy(&old_stage,
                static_cast<const std::uint8_t *>(shader) + 4,
                sizeof old_stage);
    if (old_stage != 0) {
        glDetachShader(static_cast<GLuint>(old_program),
                       static_cast<GLuint>(old_stage));
        (void)glGetError();
    }
    const GLuint created = glCreateShader(0x8b31u);
    glShaderSource(created, 1, &source, nullptr);
    glCompileShader(created);
    GLint status = 0;
    glGetShaderiv(created, 0x8b81u, &status);
    if (status == 0) {
        char info[1000];
        GLsizei length = 0;
        glGetShaderInfoLog(created, 999, &length, info);
        (void)length;
        return 0;
    }
    if (old_stage != 0) glDeleteShader(static_cast<GLuint>(old_stage));
    const std::uint32_t stage = static_cast<std::uint32_t>(created);
    std::memcpy(static_cast<std::uint8_t *>(shader) + 4, &stage, sizeof stage);
    return 1;
}

extern "C" __attribute__((visibility("default"))) int
eu4_gl_live_add_pixel_shader(void *master, void *shader, const char *source) {
    (void)master;
    if (shader == nullptr || !eu4_live_range_readable(shader, 0x0cu)) {
        eu4_gl_live_refuse_domain(
            "add_pixel_shader", "the pixel shader header is null or unreadable");
    }
    if (!gl_shader_source_readable(source, 1u << 20)) {
        eu4_gl_live_refuse_domain(
            "add_pixel_shader", "the pixel shader source is null or unreadable");
    }
    std::uint32_t old_program = 0;
    std::uint32_t old_stage = 0;
    std::memcpy(&old_program, shader, sizeof old_program);
    std::memcpy(&old_stage,
                static_cast<const std::uint8_t *>(shader) + 8,
                sizeof old_stage);
    if (old_stage != 0) {
        glDetachShader(static_cast<GLuint>(old_program),
                       static_cast<GLuint>(old_stage));
        (void)glGetError();
    }
    const GLuint created = glCreateShader(0x8b30u);
    glShaderSource(created, 1, &source, nullptr);
    glCompileShader(created);
    GLint status = 0;
    glGetShaderiv(created, 0x8b81u, &status);
    if (status == 0) {
        char info[3008];
        GLsizei length = 0;
        glGetShaderInfoLog(created, 3000, &length, info);
        (void)length;
        return 0;
    }
    if (old_stage != 0) glDeleteShader(static_cast<GLuint>(old_stage));
    const std::uint32_t stage = static_cast<std::uint32_t>(created);
    std::memcpy(static_cast<std::uint8_t *>(shader) + 8, &stage, sizeof stage);
    return 1;
}

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_sampler(void *master, const void *description) {
    if (master == nullptr || !eu4_live_range_readable(master, 0xacu)) {
        eu4_gl_live_refuse_domain(
            "create_sampler", "the sampler master is null or unreadable");
    }
    if (description == nullptr ||
        !eu4_live_range_readable(description, 0x28u)) {
        eu4_gl_live_refuse_domain(
            "create_sampler", "the sampler descriptor is null or unreadable");
    }
    void *header =
        eu4::re::gfx::gfx_create_sampler(master, description);
    if (header == nullptr) {
        eu4_gl_live_refuse_domain(
            "create_sampler", "the sampler header allocation failed");
    }
    return header;
}

namespace {

constexpr uint8_t kDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint8_t kSetDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kSetShaderPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kSetTexturesPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kDrawPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kDrawIndexedPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr std::size_t kGfxDrawIndexedCountOffset = 0x68;
constexpr uint8_t kSetVertexBuffersPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kCreateBlendPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint8_t kCreateRasterizerPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint8_t kSetViewPortPrologue[8] = {
    0x55, 0x48, 0x89, 0xe5, 0xf3, 0x0f, 0x6f, 0x06};
constexpr uint8_t kCreateShaderPrologue[5] = {
    0x55, 0x48, 0x89, 0xe5, 0x53};
constexpr uint8_t kAddVertexShaderPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kAddPixelShaderPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kCreateSamplerPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kPresentPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b};
constexpr uint8_t kLinkShaderPrologue[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xf7};
constexpr uint8_t kInitializeTexturePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kCreateVertexBufferPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kOnResetMasterContextPrologue[5] = {
    0x55, 0x48, 0x89, 0xe5, 0x53};
constexpr uint8_t kResetPrologue[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
constexpr uint8_t kShutdownPrologue[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
constexpr uint8_t kDestroyVertexBufferPrologue[5] = {
    0x48, 0x85, 0xff, 0x74, 0x2f};
constexpr uint8_t kUpdateVertexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kCreateIndexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kUpdateIndexBufferPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint8_t kDestroyShaderPrologue[6] = {0x48, 0x85, 0xff, 0x74, 0x1c, 0x55};
constexpr uint8_t kBeginScenePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kSetBlendStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kClearTexturePrologue[9] = {0x48, 0x85, 0xff, 0x0f, 0x84,
                                              0xa2, 0x00, 0x00, 0x00};
constexpr uint8_t kCreateRenderTargetTexturePrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kSetRenderTargetPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kClearPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kSetRasterizerStatePrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kUpdateTexturePrologue[9] = {0x4d, 0x85, 0xc9, 0x0f, 0x84,
                                               0x84, 0x00, 0x00, 0x00};
constexpr uint8_t kSetIndexBufferPrologue[6] = {0x48, 0x85, 0xf6, 0x74, 0x28, 0x55};
constexpr uint8_t kResolvePrologue[5] = {0x48, 0x85, 0xf6, 0x74, 0x4a};
constexpr uint8_t kDestroyShaderShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
constexpr uint8_t kDestroyVertexBufferShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
constexpr uint8_t kClearTextureShadowPrologue[7] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53};
constexpr uint8_t kUpdateTextureShadowPrologue[10] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x57, 0x41, 0x56, 0x41, 0x54};
constexpr uint8_t kSetIndexBufferShadowPrologue[7] = {
    0x55, 0x48, 0x89, 0xe5, 0x41, 0x56, 0x53};
constexpr uint8_t kResolveShadowPrologue[6] = {
    0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
constexpr uint8_t kPresentShadowPrologue[11] = {
    0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0xbf, 0x78, 0x01, 0x00, 0x00};
constexpr uint32_t kRvaGlVbCount = 0x223857c;
constexpr uint32_t kRvaGlIbCount = 0x2238584;
constexpr uint32_t kRvaGlIbCacheTop = 0x2238588;
constexpr uint32_t kRvaGlIbCache = 0x2238590;
std::uint8_t *g_live_image_base = nullptr;

[[noreturn]] void refuse(const char *reason) {
    if (eu4_gl_live_shadow_trap) {
        eu4_gl_live_record_shadow_failure(reason);
        throw Eu4GlLiveFailure{};
    }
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

[[nodiscard]] float load_float(const void *base, std::size_t offset) {
    float value = 0.0f;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

void store_i32(void *base, std::size_t offset, std::int32_t value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

void store_u32(void *base, std::size_t offset, std::uint32_t value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

void store_pointer(void *base, std::size_t offset, const void *value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

std::uint32_t texture_bits_per_pixel(std::uint32_t format) {
    static constexpr std::uint32_t kCompressedBits[] = {4, 4, 8, 8, 8, 8};
    static constexpr std::uint32_t kBytesPerPixel[] = {
        2, 2, 3, 3, 4, 4, 4, 4, 1, 1, 2, 4, 8, 4, 8, 12, 16};
    if (format >= 1 && format <= 6) {
        return kCompressedBits[format - 1];
    }
    if (format >= 7 && format <= 23) {
        return kBytesPerPixel[format - 7] * 8u;
    }
    return 0;
}

bool texture_is_block_compressed(std::uint32_t format) {
    return format >= 1 && format <= 6;
}

std::uint32_t texture_cubemap_face(std::uint32_t face) {
    return face < 6 ? face + 0x8515u : 0u;
}

void set_open_gl_texture_format(std::uint32_t format, std::uint32_t *internal,
                                std::uint32_t *pixel_format,
                                std::uint32_t *pixel_type) {
    switch (format) {
    case 1: *internal = 0x83f1u; break;
    case 2: *internal = 0x8c4du; break;
    case 3: *internal = 0x83f2u; break;
    case 4: *internal = 0x8c4eu; break;
    case 5: *internal = 0x83f3u; break;
    case 6: *internal = 0x8c4fu; break;
    case 7:
        *internal = 0x8051u;
        *pixel_format = 0x80e1u;
        *pixel_type = 0x8366u;
        break;
    case 8:
        *internal = 0x8c41u;
        *pixel_format = 0x80e1u;
        *pixel_type = 0x8366u;
        break;
    case 9:
        *internal = 0x8051u;
        *pixel_format = 0x80e0u;
        *pixel_type = 0x1401u;
        break;
    case 10:
        *internal = 0x8c41u;
        *pixel_format = 0x80e0u;
        *pixel_type = 0x1401u;
        break;
    case 11:
    case 13:
        *internal = 0x8058u;
        *pixel_format = 0x80e1u;
        *pixel_type = 0x1401u;
        break;
    case 12:
    case 14:
        *internal = 0x8c43u;
        *pixel_format = 0x80e1u;
        *pixel_type = 0x1401u;
        break;
    case 15:
        *internal = 0x1906u;
        *pixel_format = 0x1906u;
        *pixel_type = 0x1401u;
        break;
    case 16:
        *internal = 0x1909u;
        *pixel_format = 0x1909u;
        *pixel_type = 0x1401u;
        break;
    case 17:
        *internal = 0x822du;
        *pixel_format = 0x1903u;
        *pixel_type = 0x1406u;
        break;
    case 18:
        *internal = 0x822fu;
        *pixel_format = 0x8227u;
        *pixel_type = 0x1406u;
        break;
    case 19:
        *internal = 0x881au;
        *pixel_format = 0x1908u;
        *pixel_type = 0x1406u;
        break;
    case 20:
        *internal = 0x822eu;
        *pixel_format = 0x1903u;
        *pixel_type = 0x1406u;
        break;
    case 21:
        *internal = 0x8230u;
        *pixel_format = 0x8227u;
        *pixel_type = 0x1406u;
        break;
    case 22:
        *internal = 0x8815u;
        *pixel_format = 0x1907u;
        *pixel_type = 0x1406u;
        break;
    case 23:
        *internal = 0x8814u;
        *pixel_format = 0x1908u;
        *pixel_type = 0x1406u;
        break;
    default:
        *internal = 0x80e1u;
        *pixel_format = 0x80e1u;
        break;
    }
}

void gl_set_texture_sampler(void *,
                            const eu4::re::gfx::GfxTextureBindEffect *effect) {
    using namespace eu4::re::gfx;
    const GLenum target = effect->cube ? 0x8513u : 0x0de1u;
    glActiveTexture(static_cast<GLenum>(0x84c0u + effect->unit));
    glBindTexture(target, static_cast<GLuint>(effect->texture_name));
    const void *sampler = effect->sampler;
    if (sampler == nullptr) return;
    glTexEnvf(0x8500u, 0x8501u, load_float(sampler, kGfxSamplerEnvModeOffset));
    if (!effect->cache_miss) return;
    GLint min_filter = 0;
    if (effect->lod_range) {
        glTexParameteri(target, 0x813au,
                        load_i32(sampler, kGfxSamplerMinLodOffset));
        glTexParameteri(target, 0x813bu, effect->max_level);
        glTexParameteri(target, 0x813du, effect->max_level);
        min_filter = load_i32(sampler, kGfxSamplerMipFilterOffset);
    } else {
        min_filter = load_i32(sampler, kGfxSamplerMinFilterOffset);
    }
    glTexParameteri(target, 0x2801u, min_filter);
    glTexParameteri(target, 0x2802u, load_i32(sampler, kGfxSamplerWrapSOffset));
    glTexParameteri(target, 0x2803u, load_i32(sampler, kGfxSamplerWrapTOffset));
    glTexParameteri(target, 0x2800u, load_i32(sampler, kGfxSamplerMagFilterOffset));
    if (effect->anisotropy) {
        glTexParameterf(target, 0x84feu,
                        load_float(sampler, kGfxSamplerAnisotropyOffset));
    }
}

void gl_disable_vertex_attribute(void *, std::uint32_t location) {
    glDisableVertexAttribArray(static_cast<GLuint>(location));
}

void gl_depth_mask(void *, bool enabled) {
    glDepthMask(enabled ? GL_TRUE : GL_FALSE);
}

void gl_depth_enable(void *, bool enabled) {
    if (enabled) glEnable(GL_DEPTH_TEST);
    else glDisable(GL_DEPTH_TEST);
}

void gl_depth_func(void *, std::uint32_t func) {
    glDepthFunc(static_cast<GLenum>(func));
}

void gl_stencil_enable(void *, bool enabled) {
    if (enabled) glEnable(GL_STENCIL_TEST);
    else glDisable(GL_STENCIL_TEST);
}

void gl_stencil_mask(void *, std::uint32_t mask) {
    glStencilMask(static_cast<GLuint>(mask));
}

void gl_stencil_func(void *, std::uint32_t func, std::uint32_t value_mask) {
    glStencilFunc(static_cast<GLenum>(func), 0, static_cast<GLuint>(value_mask));
}

void gl_stencil_op(void *, std::uint32_t fail, std::uint32_t zfail,
                   std::uint32_t zpass) {
    glStencilOp(static_cast<GLenum>(fail), static_cast<GLenum>(zfail),
                static_cast<GLenum>(zpass));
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

void gl_upload_dirty_uniforms(void *master, const void *shader) {
    using namespace eu4::re::gfx;
    auto *bytes = static_cast<std::uint8_t *>(master);
    if (load_u32(shader, kGfxDrawShaderMagic1Offset) == 0 ||
        load_u32(shader, kGfxDrawShaderMagic2Offset) == 0) {
        bytes[kDirtyOffset] = 0;
        return;
    }
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::int32_t location =
            load_i32(shader, kGfxDrawShaderSlotLocationsOffset + slot * 4u);
        if (location < 0) continue;
        const void *cb = load_pointer(bytes, kBufferBase + slot * kSlotStride);
        if (cb == nullptr) continue;
        if (!eu4_live_range_readable(cb, kGfxDrawCbHeaderMinSize)) {
            refuse("the constant-buffer header is unreadable");
        }
        const std::uint32_t vec4_count =
            load_u32(bytes, kWordCountBase + slot * kSlotStride);
        const void *payload = load_pointer(cb, 8);
        const std::uint64_t payload_bytes =
            static_cast<std::uint64_t>(vec4_count) * 16u;
        if (payload_bytes > SIZE_MAX ||
            (payload_bytes != 0 &&
             (payload == nullptr ||
              !eu4_live_range_readable(payload,
                                       static_cast<std::size_t>(payload_bytes))))) {
            refuse("the constant-buffer payload is unreadable");
        }
        glUniform4fv(static_cast<GLint>(location),
                     static_cast<GLsizei>(vec4_count),
                     static_cast<const GLfloat *>(payload));
    }
    bytes[kDirtyOffset] = 0;
}

void gl_disable_current_shader_attributes(void *master) {
    using namespace eu4::re::gfx;
    const void *shader = load_pointer(master, kGfxDrawShaderOffset);
    if (shader == nullptr) return;
    if (!eu4_live_range_readable(
            shader, kGfxShaderAttributeCountOffset + sizeof(std::int32_t))) {
        refuse("the current shader attribute header is unreadable");
    }
    const std::int32_t attribute_count = load_i32(shader, kGfxShaderAttributeCountOffset);
    if (attribute_count <= 0) return;
    const std::uint64_t records_bytes =
        static_cast<std::uint64_t>(attribute_count) * kGfxShaderAttributeStride;
    const void *records = load_pointer(shader, kGfxShaderAttributeBaseOffset);
    if (records == nullptr || records_bytes > SIZE_MAX ||
        !eu4_live_range_readable(records, static_cast<std::size_t>(records_bytes))) {
        refuse("the current shader attribute array is unreadable");
    }
    for (std::int32_t index = attribute_count - 1; index >= 0; --index) {
        const std::uint32_t location = load_u32(
            records, static_cast<std::size_t>(index) * kGfxShaderAttributeStride +
                         kGfxShaderAttributeLocationOffset);
        glDisableVertexAttribArray(static_cast<GLuint>(location));
    }
}

void gl_enable_vertex_attribute_arrays(void *master, const void *shader) {
    using namespace eu4::re::gfx;
    const std::int32_t attribute_count = load_i32(shader, kGfxShaderAttributeCountOffset);
    if (attribute_count <= 0) return;
    const std::uint64_t records_bytes =
        static_cast<std::uint64_t>(attribute_count) * kGfxShaderAttributeStride;
    const void *records = load_pointer(shader, kGfxShaderAttributeBaseOffset);
    if (records == nullptr || records_bytes > SIZE_MAX ||
        !eu4_live_range_readable(records, static_cast<std::size_t>(records_bytes))) {
        refuse("the shader attribute array is unreadable");
    }
    const auto *bytes = static_cast<const std::uint8_t *>(master);
    std::int32_t visited = 0;
    for (std::uint32_t slot = 0; slot < kGfxVertexSlotCount; ++slot) {
        if (attribute_count <= visited) return;
        const void *vb = load_pointer(
            bytes, kGfxDrawVertexBuffer0Offset + static_cast<std::size_t>(slot) * 8u);
        if (vb == nullptr || !eu4_live_range_readable(vb, kGfxVertexBufferHeaderSize)) {
            refuse("the slot vertex buffer header is unreadable");
        }
        glBindBuffer(0x8892u, static_cast<GLuint>(
                                  load_u32(vb, kGfxVertexBufferIdentityOffset)));
        const std::uint32_t bound_offset =
            load_u32(bytes, kGfxDrawVertexOffset0Offset + slot * 4u);
        const std::uint32_t stride =
            load_u32(bytes, kGfxDrawVertexStride0Offset + slot * 4u);
        for (std::int32_t index = attribute_count - 1; index >= 0; --index) {
            const auto *record = static_cast<const std::uint8_t *>(records) +
                                 static_cast<std::size_t>(index) *
                                     kGfxShaderAttributeStride;
            if (slot != load_u32(record, 0x1cu)) continue;
            const auto location = load_u32(record, kGfxShaderAttributeLocationOffset);
            const auto components = static_cast<GLint>(load_i32(record, 0x10u));
            const auto gl_type = static_cast<GLenum>(load_u32(record, 0x14u));
            const std::uint32_t element_offset = load_u32(record, 0x18u);
            const bool normalized = record[0x21u] != 0;
            const std::uint32_t divisor = record[0x20u];
            const std::uint32_t offset = element_offset + bound_offset;
            glVertexAttribPointer(
                static_cast<GLuint>(location), components, gl_type,
                normalized ? GL_TRUE : GL_FALSE, static_cast<GLsizei>(stride),
                reinterpret_cast<const void *>(static_cast<std::uintptr_t>(offset)));
            glVertexAttribDivisorARB(static_cast<GLuint>(location),
                                     static_cast<GLuint>(divisor));
            glEnableVertexAttribArray(static_cast<GLuint>(location));
            ++visited;
        }
    }
}

}  // namespace

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_initialize_texture(void *handle, void *header,
                               const void *description, const void *images,
                               std::uint32_t count) {
    constexpr std::size_t kTextureHeaderSize = 0x44;
    constexpr std::size_t kTextureDescriptionSize = 0x14;
    constexpr std::size_t kTextureImageStride = 0x20;
    (void)handle;
    if (!eu4_live_range_readable(header, kTextureHeaderSize)) {
        refuse("the texture header is null or unreadable");
    }
    if (!eu4_live_range_readable(description, kTextureDescriptionSize)) {
        refuse("the texture description is null or unreadable");
    }
    const std::uint64_t image_bytes =
        static_cast<std::uint64_t>(count) * kTextureImageStride;
    if (count != 0 &&
        (images == nullptr || image_bytes > SIZE_MAX ||
         !eu4_live_range_readable(images, static_cast<std::size_t>(image_bytes)))) {
        refuse("the texture image array is unreadable");
    }
    const std::uint32_t width = load_u32(description, 0);
    const std::uint32_t height = load_u32(description, 4);
    const std::uint32_t third = load_u32(description, 8);
    const std::uint32_t format = load_u32(description, 0xc);
    const std::uint32_t cube = load_u32(description, 0x10);
    auto *bytes = static_cast<std::uint8_t *>(header);
    bytes[0x19] = 0;
    bytes[0x1a] = 0;
    bytes[0x18] = cube == 1 ? 1 : 0;
    store_u32(header, 0x28, width);
    store_u32(header, 0x2c, height);
    store_u32(header, 0x30, format);
    store_u32(header, 0x34, texture_bits_per_pixel(format) >> 3);
    store_u32(header, 0x38, width);
    store_u32(header, 0x3c, height);
    store_u32(header, 0x40, third);
    const bool block_compressed = texture_is_block_compressed(format);
    std::uint32_t internal = load_u32(header, 0x1c);
    std::uint32_t pixel_format = load_u32(header, 0x20);
    std::uint32_t pixel_type = load_u32(header, 0x24);
    set_open_gl_texture_format(format, &internal, &pixel_format, &pixel_type);
    store_u32(header, 0x1c, internal);
    store_u32(header, 0x20, pixel_format);
    store_u32(header, 0x24, pixel_type);
    const GLenum target = cube == 1 ? 0x8513u : 0x0de1u;
    GLuint name = 0;
    glGenTextures(1, &name);
    store_u32(header, 4, static_cast<std::uint32_t>(name));
    glBindTexture(target, name);
    for (std::uint32_t index = 0; index < count; ++index) {
        const auto *image = static_cast<const std::uint8_t *>(images) +
                            static_cast<std::size_t>(index) * kTextureImageStride;
        const std::uint32_t level = load_u32(image, 0);
        const std::uint32_t face = load_u32(image, 4);
        const std::uint32_t image_width = load_u32(image, 8);
        const std::uint32_t image_height = load_u32(image, 0xc);
        const std::uint32_t image_size = load_u32(image, 0x10);
        const void *data = load_pointer(image, 0x18);
        if (block_compressed) {
            const GLenum image_target =
                cube == 1 ? static_cast<GLenum>(texture_cubemap_face(face))
                          : target;
            glCompressedTexImage2D(
                image_target, static_cast<GLint>(level), internal,
                static_cast<GLsizei>(image_width),
                static_cast<GLsizei>(image_height), 0,
                static_cast<GLsizei>(image_size), data);
        } else {
            const GLenum image_target =
                cube == 1 ? static_cast<GLenum>(texture_cubemap_face(face))
                          : static_cast<GLenum>(0x0de1u);
            glPixelStorei(0x0cf5u, 1);
            glTexImage2D(
                image_target, static_cast<GLint>(level),
                static_cast<GLint>(internal),
                static_cast<GLsizei>(image_width),
                static_cast<GLsizei>(image_height), 0,
                static_cast<GLenum>(pixel_format),
                static_cast<GLenum>(pixel_type), data);
            glPixelStorei(0x0cf5u, 4);
        }
    }
}

extern "C" __attribute__((visibility("default"))) int eu4_gl_live_link_shader(
    void *master, void *shader) {
    using namespace eu4::re::gfx;
    (void)master;
    if (shader == nullptr ||
        !eu4_live_range_readable(shader, kGfxShaderHeaderSize)) {
        refuse("the shader header is null or unreadable");
    }
    const GLuint program =
        static_cast<GLuint>(load_u32(shader, kGfxShaderProgramOffset));
    const GLuint vertex_stage =
        static_cast<GLuint>(load_u32(shader, kGfxShaderStageFlag0Offset));
    const GLuint fragment_stage =
        static_cast<GLuint>(load_u32(shader, kGfxShaderStageFlag1Offset));
    if (vertex_stage == 0 || fragment_stage == 0) return 0;
    glAttachShader(program, vertex_stage);
    glAttachShader(program, fragment_stage);
    const std::int32_t attribute_count =
        load_i32(shader, kGfxShaderAttributeCountOffset);
    if (attribute_count > 0) {
        const std::uint64_t records_bytes =
            static_cast<std::uint64_t>(attribute_count) * kGfxShaderAttributeStride;
        const void *records = load_pointer(shader, kGfxShaderAttributeBaseOffset);
        if (records == nullptr || records_bytes > SIZE_MAX ||
            !eu4_live_range_readable(records,
                                     static_cast<std::size_t>(records_bytes))) {
            refuse("the shader attribute array is unreadable");
        }
        for (std::int32_t index = attribute_count - 1; index >= 0; --index) {
            const auto *record = static_cast<const std::uint8_t *>(records) +
                                 static_cast<std::size_t>(index) *
                                     kGfxShaderAttributeStride;
            const char *format = static_cast<const char *>(load_pointer(record, 0x00u));
            if (format == nullptr) refuse("the attribute name format is null");
            std::size_t format_length = 0;
            while (eu4_live_range_readable(format + format_length, 1) &&
                   format[format_length] != '\0') {
                if (format_length == 95) eu4_gl_live_refuse_domain("link_shader", "the attribute name format is too long");
                ++format_length;
            }
            if (!eu4_live_range_readable(format + format_length, 1)) {
                refuse("the attribute name format is unreadable");
            }
            for (std::size_t i = 0; i < format_length; ++i) {
                if (format[i] != '%') continue;
                if (i + 1 >= format_length ||
                    (format[i + 1] != '%' && format[i + 1] != 'd')) {
                    eu4_gl_live_refuse_domain("link_shader", "the attribute name format is unsupported");
                }
                ++i;
            }
            char name[104] = {};
            const int written = std::snprintf(
                name, sizeof name, format,
                static_cast<int>(load_u32(record, 0x08u)));
            if (written < 0 || static_cast<std::size_t>(written) >= sizeof name) {
                eu4_gl_live_refuse_domain("link_shader", "the attribute name is too long");
            }
            glBindAttribLocation(
                program,
                static_cast<GLuint>(load_u32(record, kGfxShaderAttributeLocationOffset)),
                name);
        }
    }
    glLinkProgram(program);
    GLint linked = 0;
    glGetProgramiv(program, 0x8B82u, &linked);
    if (linked == 0) {
        GLsizei log_length = 0;
        GLchar info_log[4096] = {};
        glGetProgramInfoLog(program, 0xFFF, &log_length, info_log);
        return 0;
    }
    static constexpr const char *kUniformNames[] = {
        "UNIFORM0", "UNIFORM1", "UNIFORM2",
        "UNIFORM3", "UNIFORM4", "UNIFORM5"};
    static_assert(sizeof kUniformNames / sizeof kUniformNames[0] == kSlotCount,
                  "uniform names must match the master uniform slots");
    for (std::uint32_t index = 0; index < kSlotCount; ++index) {
        const GLint location = glGetUniformLocation(program, kUniformNames[index]);
        store_i32(shader, kGfxDrawShaderSlotLocationsOffset + index * 4u, location);
    }
    for (std::uint32_t index = 0; index < kGfxShaderSamplerLocationCount; ++index) {
        char name[16] = {};
        std::snprintf(name, sizeof name, "tex%d", static_cast<int>(index));
        const GLint location = glGetUniformLocation(program, name);
        store_i32(shader, kGfxShaderSamplerLocationOffset + index * 4u, location);
    }
    const GLint vertex_location = glGetUniformLocation(program, "vertextex0");
    store_i32(shader, kGfxShaderVertexSamplerLocationOffset, vertex_location);
    return 1;
}

extern "C" __attribute__((visibility("default"))) int eu4_gl_live_present(
    void *master) {
    if (!eu4_live_range_readable(master, 0x178u + sizeof(void *))) {
        refuse("the engine master is unreadable");
    }
    void *window = const_cast<void *>(load_pointer(master, 0x178));
    if (window == nullptr) refuse("the SDL window pointer is null");
    using SwapWindow = void (*)(void *);
    static const SwapWindow swap_window =
        reinterpret_cast<SwapWindow>(dlsym(RTLD_DEFAULT, "SDL_GL_SwapWindow"));
    if (swap_window == nullptr) refuse("SDL_GL_SwapWindow is unavailable");
    swap_window(window);
    return 1;
}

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

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_set_textures(
    void **handle, std::uint32_t count, void *const *textures, std::uint32_t flags,
    std::uint32_t base_unit, void *const *samplers) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr ||
        !eu4_live_range_readable(master, kGfxSetTexturesMasterExtent)) {
        refuse("the engine master is null or unreadable");
    }
    if ((flags & 3u) != 0 && count != 0) {
        if (textures == nullptr) refuse("the texture array is null");
        const std::uint64_t bytes =
            static_cast<std::uint64_t>(count) * sizeof(void *);
        if (bytes > SIZE_MAX ||
            !eu4_live_range_readable(textures, static_cast<std::size_t>(bytes))) {
            refuse("the texture array is unreadable");
        }
        if (samplers != nullptr &&
            !eu4_live_range_readable(samplers, static_cast<std::size_t>(bytes))) {
            refuse("the sampler array is unreadable");
        }
        const void *fallback =
            load_pointer(master, kGfxMasterFallbackTextureOffset);
        for (std::uint32_t i = 0; i < count; ++i) {
            const void *texture = textures[i];
            if (texture == nullptr) texture = fallback;
            if (texture == nullptr ||
                !eu4_live_range_readable(texture, kGfxTextureHeaderSize)) {
                refuse("a texture header is null or unreadable");
            }
            if (samplers != nullptr) {
                const void *sampler = samplers[i];
                if (sampler != nullptr &&
                    !eu4_live_range_readable(sampler, kGfxSamplerHeaderSize)) {
                    refuse("a sampler header is unreadable");
                }
            }
        }
    }
    GfxTextureEffects effects = {nullptr, gl_set_texture_sampler};
    char reason[192] = "";
    if (gfx_set_textures(static_cast<void *const *>(handle), count,
                         textures, flags, base_unit, samplers, &effects, reason,
                         sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "texture binding refused");
    }
}

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_set_depth_state(
    void **handle, const void *state) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr || !eu4_live_range_readable(master, kGfxDepthMasterExtent)) {
        refuse("the engine master is null or unreadable");
    }
    const void *effective = state;
    if (effective == nullptr) {
        effective = load_pointer(master, kGfxDepthCurrentStateOffset);
        if (effective == nullptr ||
            !eu4_live_range_readable(effective, kGfxDepthSnapshotSize)) {
            refuse("the current depth state is null or unreadable");
        }
    } else if (!eu4_live_range_readable(effective, kGfxDepthSnapshotSize)) {
        refuse("the depth state header is unreadable");
    }
    GfxDepthStateEffects effects = {
        nullptr, gl_depth_mask, gl_depth_enable, gl_depth_func,
        gl_stencil_enable, gl_stencil_mask, gl_stencil_func, gl_stencil_op};
    char reason[192] = "";
    if (gfx_set_depth_state(reinterpret_cast<void *const *>(handle), effective,
                            &effects, reason, sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "depth-state replacement refused");
    }
}

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_draw(
    void **handle, std::int32_t count_arg, std::int32_t first_arg) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr ||
        !eu4_live_range_readable(master, kGfxDrawMasterMinSize)) {
        refuse("the engine master is null or unreadable");
    }
    void *shader = const_cast<void *>(load_pointer(master, kGfxDrawShaderOffset));
    if (shader == nullptr) return;
    if (!eu4_live_range_readable(shader, kGfxDrawShaderMinSize)) {
        refuse("the current shader header is unreadable");
    }
    const auto *bytes = static_cast<const std::uint8_t *>(master);
    auto *writable = static_cast<std::uint8_t *>(master);
    const std::int32_t effective_count =
        count_arg < 1 ? load_i32(master, kGfxDrawCountOffset) : count_arg;
    if (bytes[kDirtyOffset] != 0) {
        if (load_u32(shader, kGfxDrawShaderMagic1Offset) == 0 ||
            load_u32(shader, kGfxDrawShaderMagic2Offset) == 0) {
            writable[kDirtyOffset] = 0;
        } else {
            gl_upload_dirty_uniforms(master, shader);
            shader = const_cast<void *>(load_pointer(master, kGfxDrawShaderOffset));
        }
    }
    if (shader != nullptr && bytes[kGfxDrawVertexDirtyOffset] != 0) {
        gl_enable_vertex_attribute_arrays(master, shader);
        writable[kGfxDrawVertexDirtyOffset] = 0;
    }
    glDrawArrays(static_cast<GLenum>(load_u32(master, kGfxDrawModeOffset)),
                 static_cast<GLint>(first_arg),
                 static_cast<GLsizei>(effective_count));
}

extern "C" __attribute__((visibility("default"))) void eu4_gl_live_draw_indexed(
    void **handle, std::int32_t count_arg, std::uint64_t ignored,
    std::int32_t base_vertex) {
    using namespace eu4::re::gfx;
    (void)ignored;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr ||
        !eu4_live_range_readable(master, kGfxDrawMasterMinSize)) {
        refuse("the engine master is null or unreadable");
    }
    void *shader = const_cast<void *>(load_pointer(master, kGfxDrawShaderOffset));
    if (shader == nullptr) return;
    if (!eu4_live_range_readable(shader, kGfxDrawShaderMinSize)) {
        refuse("the current shader header is unreadable");
    }
    const auto *bytes = static_cast<const std::uint8_t *>(master);
    auto *writable = static_cast<std::uint8_t *>(master);
    const std::int32_t effective_count =
        count_arg < 1 ? load_i32(master, kGfxDrawIndexedCountOffset) : count_arg;
    if (bytes[kDirtyOffset] != 0) {
        if (load_u32(shader, kGfxDrawShaderMagic1Offset) == 0 ||
            load_u32(shader, kGfxDrawShaderMagic2Offset) == 0) {
            writable[kDirtyOffset] = 0;
        } else {
            gl_upload_dirty_uniforms(master, shader);
            shader = const_cast<void *>(load_pointer(master, kGfxDrawShaderOffset));
        }
    }
    if (shader != nullptr && bytes[kGfxDrawVertexDirtyOffset] != 0) {
        gl_enable_vertex_attribute_arrays(master, shader);
        writable[kGfxDrawVertexDirtyOffset] = 0;
    }
    const GLenum mode =
        static_cast<GLenum>(load_u32(master, kGfxDrawModeOffset));
    if (base_vertex == 0) {
        glDrawElements(mode, static_cast<GLsizei>(effective_count),
                       GL_UNSIGNED_SHORT, nullptr);
        return;
    }
    using DrawElementsBaseVertexFn =
        void (*)(GLenum, GLsizei, GLenum, const void *, GLint);
    static DrawElementsBaseVertexFn draw_elements_base_vertex = nullptr;
    if (draw_elements_base_vertex == nullptr) {
        draw_elements_base_vertex = reinterpret_cast<DrawElementsBaseVertexFn>(
            dlsym(RTLD_DEFAULT, "glDrawElementsBaseVertex"));
        if (draw_elements_base_vertex == nullptr) {
            refuse("glDrawElementsBaseVertex is unavailable");
        }
    }
    draw_elements_base_vertex(mode, static_cast<GLsizei>(effective_count),
                              GL_UNSIGNED_SHORT, nullptr,
                              static_cast<GLint>(base_vertex));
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
        eu4_gl_live_refuse_domain("vertex_buffers", "vertex binding outside the four-slot supported domain");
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
    // The original disables the current shader's attribute arrays, backwards,
    // before storing any binding and independently of the binding count.
    gl_disable_current_shader_attributes(master);
    char reason[192] = "";
    if (gfx_set_vertex_buffers(static_cast<void *const *>(handle), admitted, n, first_slot,
                               offsets, strides, reason, sizeof reason) != EU4_OK) {
        refuse(reason[0] ? reason : "vertex binding refused");
    }
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_update_vertex_buffer(void **handle, const void *buffer,
                                 const void *data, std::int32_t count_arg,
                                 std::uint32_t offset, std::int32_t mode) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = *handle;
    if (master == nullptr ||
        !eu4_live_range_readable(master, kGfxDrawVertexDirtyOffset + 1)) {
        refuse("the engine master is null or unreadable");
    }
    if (!eu4_live_range_readable(buffer, kGfxVertexBufferHeaderSize)) {
        refuse("the vertex buffer header is unreadable");
    }
    const std::uint32_t name = load_u32(buffer, kGfxVertexBufferIdentityOffset);
    if (name == 0) return;
    const std::int32_t stride = load_i32(buffer, 0);
    const std::int32_t fallback_count = load_i32(buffer, 4);
    const std::int32_t elements = count_arg < 1 ? fallback_count : count_arg;
    if (stride <= 0 || elements <= 0) {
        eu4_gl_live_refuse_domain("update_vertex_buffer", "the vertex buffer upload extent is outside the admitted domain");
    }
    const std::uint64_t bytes =
        static_cast<std::uint64_t>(stride) * static_cast<std::uint64_t>(elements);
    if (bytes > SIZE_MAX ||
        (bytes != 0 &&
         (data == nullptr ||
          !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))))) {
        refuse("the vertex buffer payload is null or unreadable");
    }
    if (mode != 0 &&
        static_cast<std::uint64_t>(offset) > SIZE_MAX - bytes) {
        refuse("the vertex buffer subdata range overflows");
    }
    glBindBuffer(0x8892u, static_cast<GLuint>(name));
    if (mode == 0) {
        glBufferData(0x8892u, static_cast<GLsizeiptr>(bytes), data, 0x88e4u);
    } else {
        glBufferSubData(0x8892u, static_cast<GLintptr>(offset),
                        static_cast<GLsizeiptr>(bytes), data);
    }
    const void *shader = load_pointer(master, kGfxDrawShaderOffset);
    if (shader != nullptr) {
        if (!eu4_live_range_readable(
                shader, kGfxShaderAttributeCountOffset + sizeof(std::int32_t))) {
            refuse("the current shader attribute header is unreadable");
        }
        const std::int32_t attribute_count =
            load_i32(shader, kGfxShaderAttributeCountOffset);
        if (attribute_count > 0) {
            const std::uint64_t records_bytes =
                static_cast<std::uint64_t>(attribute_count) *
                kGfxShaderAttributeStride;
            const void *records =
                load_pointer(shader, kGfxShaderAttributeBaseOffset);
            if (records == nullptr || records_bytes > SIZE_MAX ||
                !eu4_live_range_readable(records,
                                         static_cast<std::size_t>(records_bytes))) {
                refuse("the current shader attribute array is unreadable");
            }
            for (std::int32_t index = attribute_count - 1; index >= 0; --index) {
                const std::uint32_t location = load_u32(
                    records, static_cast<std::size_t>(index) *
                                 kGfxShaderAttributeStride +
                                 kGfxShaderAttributeLocationOffset);
                glDisableVertexAttribArray(static_cast<GLuint>(location));
            }
        }
    }
    static_cast<std::uint8_t *>(master)[kGfxDrawVertexDirtyOffset] = 1;
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_update_index_buffer(void *handle, const void *buffer,
                                const void *data, std::int32_t count_arg) {
    using namespace eu4::re::gfx;
    (void)handle;  // The original function does not consume its first argument.
    if (!eu4_live_range_readable(buffer, 8)) {
        refuse("the index buffer header is unreadable");
    }
    const std::uint32_t name = load_u32(buffer, 4);
    if (name == 0) return;
    const std::int32_t fallback_count = load_i32(buffer, 0);
    const std::int32_t elements = count_arg < 1 ? fallback_count : count_arg;
    if (elements <= 0) {
        eu4_gl_live_refuse_domain("update_index_buffer", "the index buffer upload extent is outside the admitted domain");
    }
    const std::uint64_t bytes =
        static_cast<std::uint64_t>(elements) * 2u;
    if (bytes > SIZE_MAX ||
        (data == nullptr ||
         !eu4_live_range_readable(data, static_cast<std::size_t>(bytes)))) {
        refuse("the index buffer payload is null or unreadable");
    }
    glBindBuffer(0x8893u, static_cast<GLuint>(name));
    glBufferData(0x8893u, static_cast<GLsizeiptr>(bytes), data, 0x88e4u);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_destroy_shader(void *shader) {
    using namespace eu4::re::gfx;
    if (shader == nullptr) return;
    if (!eu4_live_range_readable(shader, kGfxShaderHeaderSize)) {
        refuse("the shader header is unreadable");
    }
    const GLuint program =
        static_cast<GLuint>(load_u32(shader, kGfxShaderProgramOffset));
    const GLuint vertex_stage =
        static_cast<GLuint>(load_u32(shader, kGfxShaderStageFlag0Offset));
    const GLuint fragment_stage =
        static_cast<GLuint>(load_u32(shader, kGfxShaderStageFlag1Offset));
    void *attributes = const_cast<void *>(
        load_pointer(shader, kGfxShaderAttributeBaseOffset));
    if (fragment_stage != 0) glDeleteShader(fragment_stage);
    if (vertex_stage != 0) glDeleteShader(vertex_stage);
    if (program != 0) {
        if (fragment_stage != 0) glDetachShader(program, fragment_stage);
        if (vertex_stage != 0) glDetachShader(program, vertex_stage);
        glDeleteProgram(program);
    }
    if (attributes != nullptr) ::operator delete(attributes);
    store_u32(shader, 0, 0);
    store_u32(shader, 4, 0);
    store_u32(shader, 8, 0);
    store_pointer(shader, kGfxShaderAttributeBaseOffset, nullptr);
    store_u32(shader, kGfxShaderAttributeCountOffset, 0);
    ::operator delete(shader);
}

void gl_apply_blend_state(void *master, const void *blend) {
    if (!eu4_live_range_readable(master, 0x198) ||
        !eu4_live_range_readable(blend, 0x24)) {
        refuse("the blend state or master is unreadable");
    }
    const auto *state = static_cast<const std::uint8_t *>(blend);
    auto *cache = static_cast<std::uint8_t *>(master) + 0x0c;
    if (state[1] != cache[1]) {
        if (state[1] == 0) glDisable(0xbc0u);
        else glEnable(0xbc0u);
    }
    if (state[0] != cache[0]) {
        if (state[0] == 0) glDisable(0xbe2u);
        else glEnable(0xbe2u);
    }
    const std::uint32_t src = load_u32(state, 0x04);
    const std::uint32_t dst = load_u32(state, 0x08);
    const std::uint32_t op = load_u32(state, 0x0c);
    if (state[2] == 0) {
        const bool same =
            cache[2] == 0 && src == load_u32(cache, 0x04) &&
            dst == load_u32(cache, 0x08);
        if (!same) glBlendFunc(src, dst);
        if (!((same || state[2] == cache[2]) &&
              op == load_u32(cache, 0x0c))) {
            glBlendEquation(op);
        }
    } else {
        const std::uint32_t src_alpha = load_u32(state, 0x10);
        const std::uint32_t dst_alpha = load_u32(state, 0x14);
        const std::uint32_t op_alpha = load_u32(state, 0x18);
        const bool same =
            cache[2] != 0 && src == load_u32(cache, 0x04) &&
            dst == load_u32(cache, 0x08) &&
            src_alpha == load_u32(cache, 0x10) &&
            dst_alpha == load_u32(cache, 0x14);
        if (!same) glBlendFuncSeparate(src, dst, src_alpha, dst_alpha);
        if (!((same || state[2] == cache[2]) &&
              op == load_u32(cache, 0x0c) &&
              op_alpha == load_u32(cache, 0x18))) {
            glBlendEquationSeparate(op, op_alpha);
        }
    }
    if (load_u32(state, 0x1c) != load_u32(cache, 0x1c)) {
        glAlphaFunc(static_cast<GLenum>(load_u32(state, 0x1c)), 1.0f);
    }
    if (std::memcmp(state + 0x20, cache + 0x20, 4) != 0) {
        glColorMask(state[0x20] != 0, state[0x21] != 0,
                    state[0x22] != 0, state[0x23] != 0);
    }
    std::memcpy(cache, state, 0x24);
}

extern "C" __attribute__((visibility("default"))) int
eu4_gl_live_begin_scene(void *master) {
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, 0x198)) {
        refuse("the engine master is null or unreadable");
    }
    if (load_pointer(master, kGfxDrawShaderOffset) != nullptr) {
        gl_disable_current_shader_attributes(master);
        store_pointer(master, kGfxDrawShaderOffset, nullptr);
    }
    gl_apply_blend_state(master, load_pointer(master, 0x80));
    return 1;
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_set_blend_state(void *handle, void *state) {
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the engine handle is unreadable");
    }
    void *master = const_cast<void *>(load_pointer(handle, 0));
    if (master == nullptr || !eu4_live_range_readable(master, 0x198)) {
        refuse("the engine master is null or unreadable");
    }
    if (state == nullptr) state = const_cast<void *>(load_pointer(master, 0x80));
    if (state == nullptr || !eu4_live_range_readable(state, 0x24)) {
        refuse("the blend state header is null or unreadable");
    }
    gl_apply_blend_state(master, state);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_set_render_target(void *handle, void *target) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the render-target handle is unreadable");
    }
    void *master = const_cast<void *>(load_pointer(handle, 0));
    if (master == nullptr || !eu4_live_range_readable(master, 0xc4)) {
        refuse("the render-target master is unreadable");
    }
    const std::uint32_t old_b4 = load_u32(master, 0xb4);
    const std::uint32_t old_b8 = load_u32(master, 0xb8);
    std::uint32_t width = 0, height = 0;
    if (target == nullptr) {
        glBindFramebufferEXT(0x8d40, static_cast<GLuint>(eu4_gl_live_shadow_default_fbo));
        width = load_u32(master, 0xa0);
        height = load_u32(master, 0xa4);
    } else {
        if (!eu4_live_range_readable(target, 0x44)) {
            refuse("the render-target header is unreadable");
        }
        glBindFramebufferEXT(0x8d40, load_u32(target, 0x0c));
        width = load_u32(target, 0x28);
        height = load_u32(target, 0x2c);
    }
    store_u32(master, 0xac, height);
    store_u32(master, 0xb0, width);
    store_u32(master, 0xb4, old_b4);
    store_u32(master, 0xb8, old_b8);
    std::uint64_t zero = 0;
    std::memcpy(static_cast<std::uint8_t *>(master) + 0xbc, &zero,
                sizeof zero);
    glViewport(0, 0, static_cast<GLsizei>(width),
               static_cast<GLsizei>(height));
    store_pointer(master, 0x78, target);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_set_viewport(void *master, const void *viewport) {
    if (master == nullptr || !eu4_live_range_readable(master, 0xc4)) {
        refuse("the viewport master is null or unreadable");
    }
    if (viewport == nullptr || !eu4_live_range_readable(viewport, 0x18)) {
        refuse("the viewport rectangle is null or unreadable");
    }
    auto *master_bytes = static_cast<std::uint8_t *>(master);
    const auto *rect = static_cast<const std::uint8_t *>(viewport);
    std::memcpy(master_bytes + 0xac, rect, 0x18);
    glViewport(load_i32(viewport, 0x10), load_i32(viewport, 0x14),
               load_i32(viewport, 0x04), load_i32(viewport, 0x00));
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_clear(void *handle, std::uint32_t flags, const float *color) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the clear handle is unreadable");
    }
    void *master = const_cast<void *>(load_pointer(handle, 0));
    if (master == nullptr || !eu4_live_range_readable(master, 0xc4)) {
        refuse("the clear master is unreadable");
    }
    if (color != nullptr && !eu4_live_range_readable(color, sizeof(float) * 4u)) {
        refuse("the clear colour is unreadable");
    }
    const auto *bytes = static_cast<const std::uint8_t *>(master);
    GLbitfield mask = 0;
    if ((flags & 1u) != 0) mask |= 0x4000u;
    if ((flags & 2u) != 0) {
        mask |= 0x100u;
        if (bytes[0x31] == 0) glDepthMask(GL_TRUE);
    }
    if ((flags & 4u) != 0) {
        mask |= 0x400u;
        if (load_u32(master, 0x40) == 0) glStencilMask(0xffffffu);
    }
    glScissor(static_cast<GLint>(load_i32(master, 0xbc)),
              static_cast<GLint>(load_i32(master, 0xc0)),
              static_cast<GLsizei>(load_i32(master, 0xb0)),
              static_cast<GLsizei>(load_i32(master, 0xac)));
    if (bytes[0x60] == 0) glEnable(0x0c11u);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    const float default_color[4] = {0.0f, 0.0f, 0.0f, 1.0f};
    const float *effective = color != nullptr ? color : default_color;
    glClearColor(effective[0], effective[1], effective[2], effective[3]);
    glClear(mask);
    glColorMask(bytes[0x2c] != 0, bytes[0x2d] != 0, bytes[0x2e] != 0,
                bytes[0x2f] != 0);
    if (bytes[0x60] == 0) glDisable(0x0c11u);
    if ((flags & 2u) != 0 && bytes[0x31] == 0) glDepthMask(GL_FALSE);
    if ((flags & 4u) != 0 && load_u32(master, 0x40) == 0) glStencilMask(0);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_set_rasterizer_state(void *handle, void *state) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        refuse("the rasterizer-state handle is unreadable");
    }
    void *master = const_cast<void *>(load_pointer(handle, 0));
    if (master == nullptr || !eu4_live_range_readable(master, 0x198)) {
        refuse("the rasterizer-state master is unreadable");
    }
    if (state == nullptr) state = const_cast<void *>(load_pointer(master, 0x90));
    if (state == nullptr || !eu4_live_range_readable(state, 0x2c)) {
        refuse("the rasterizer state header is null or unreadable");
    }
    const auto *state_bytes = static_cast<const std::uint8_t *>(state);
    auto *master_bytes = static_cast<std::uint8_t *>(master);
    if (state_bytes[0x0c] != master_bytes[0x60]) {
        if (state_bytes[0x0c] == 0) glDisable(0x0c11u);
        else glEnable(0x0c11u);
    }
    std::uint32_t polygon = load_u32(state, 4);
    const std::uint32_t previous_polygon = load_u32(master, 0x58);
    const bool wireframe = master_bytes[0x194] != 0;
    if (polygon == previous_polygon) {
        if (polygon != 0x1b01u && wireframe) {
            glPolygonMode(static_cast<GLenum>(0x0408u),
                          static_cast<GLenum>(0x1b01u));
        }
    } else {
        if (wireframe) polygon = 0x1b01u;
        glPolygonMode(static_cast<GLenum>(0x0408u),
                      static_cast<GLenum>(polygon));
    }
    if (state_bytes[0x0d] != master_bytes[0x61]) {
        if (state_bytes[0x0d] == 0) glDisable(0x0b44u);
        else glEnable(0x0b44u);
    }
    const std::uint32_t cull_face = load_u32(state, 0);
    if (cull_face != load_u32(master, 0x54)) {
        glCullFace(static_cast<GLenum>(cull_face));
    }
    const std::uint32_t front_face = load_u32(state, 8);
    if (front_face != load_u32(master, 0x5c)) {
        glFrontFace(static_cast<GLenum>(front_face));
    }
    std::memcpy(master_bytes + 0x54, state_bytes, 8);
    std::memcpy(master_bytes + 0x5c, state_bytes + 8, 8);
    if (wireframe) store_u32(master, 0x58, 0x1b01u);
}

namespace {

void gl_query_rasterizer_state(void *master) {
    auto *m = static_cast<std::uint8_t *>(master);
    GLint int_value = 0;
    GLboolean bool_value = 0;
    glGetIntegerv(0x0b40, &int_value);
    store_u32(master, 0x58, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b45, &int_value);
    store_u32(master, 0x54, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b46, &int_value);
    store_u32(master, 0x5c, static_cast<std::uint32_t>(int_value));
    glGetBooleanv(0x0c11, &bool_value);
    m[0x60] = bool_value == 1 ? 1u : 0u;
    glGetBooleanv(0x0b44, &bool_value);
    m[0x61] = bool_value == 1 ? 1u : 0u;
}

void gl_query_depth_state(void *master) {
    auto *m = static_cast<std::uint8_t *>(master);
    GLint int_value = 0;
    GLboolean bool_value = 0;
    glGetBooleanv(0x0b71, reinterpret_cast<GLboolean *>(m + 0x30));
    glGetBooleanv(0x0b72, reinterpret_cast<GLboolean *>(m + 0x31));
    glGetIntegerv(0x0b74, &int_value);
    store_u32(master, 0x34, static_cast<std::uint32_t>(int_value));
    glGetBooleanv(0x0b90, &bool_value);
    m[0x38] = static_cast<std::uint8_t>(bool_value);
    glGetIntegerv(0x0b98, &int_value);
    store_u32(master, 0x40, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b92, &int_value);
    store_u32(master, 0x44, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b93, &int_value);
    store_u32(master, 0x3c, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b94, &int_value);
    store_u32(master, 0x48, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b95, &int_value);
    store_u32(master, 0x4c, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0b96, &int_value);
    store_u32(master, 0x50, static_cast<std::uint32_t>(int_value));
}

void gl_query_blend_state(void *master) {
    auto *m = static_cast<std::uint8_t *>(master);
    GLint int_value = 0;
    GLboolean bool_value = 0;
    glGetBooleanv(0x0be2, &bool_value);
    m[0x0c] = bool_value == 1 ? 1u : 0u;
    glGetBooleanv(0x0bc0, &bool_value);
    m[0x0d] = bool_value == 1 ? 1u : 0u;
    glGetIntegerv(0x80c9, &int_value);
    store_u32(master, 0x10, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x80c8, &int_value);
    store_u32(master, 0x14, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x80cb, &int_value);
    store_u32(master, 0x1c, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x80ca, &int_value);
    store_u32(master, 0x20, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x8009, &int_value);
    store_u32(master, 0x18, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x883d, &int_value);
    store_u32(master, 0x24, static_cast<std::uint32_t>(int_value));
    glGetIntegerv(0x0bc1, &int_value);
    store_u32(master, 0x28, static_cast<std::uint32_t>(int_value));
    GLboolean mask[4] = {0, 0, 0, 0};
    glGetBooleanv(0x0c23, mask);
    std::memcpy(m + 0x2c, mask, 4);
    const std::uint32_t equation_alpha = load_u32(master, 0x24);
    const std::uint32_t src_alpha = load_u32(master, 0x1c);
    const std::uint32_t dst_alpha = load_u32(master, 0x20);
    std::uint8_t blend_function = 0;
    if (equation_alpha == 0x8006u && dst_alpha == 0u && src_alpha == 1u) {
        blend_function = 0;
    } else {
        blend_function = 1;
        if (src_alpha == load_u32(master, 0x10) &&
            dst_alpha == load_u32(master, 0x14)) {
            blend_function =
                equation_alpha != load_u32(master, 0x18) ? 1u : 0u;
        }
    }
    m[0x0e] = blend_function;
}

}  // namespace

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_on_reset_master_context(void *master) {
    if (master == nullptr || !eu4_live_range_readable(master, 0x198)) {
        eu4_gl_live_refuse_domain("on_reset_master_context",
                                  "the reset master is null or unreadable");
    }
    gl_query_rasterizer_state(master);
    gl_query_depth_state(master);
    gl_query_blend_state(master);
    void *blend = const_cast<void *>(load_pointer(master, 0x80));
    void *depth = const_cast<void *>(load_pointer(master, 0x88));
    void *raster = const_cast<void *>(load_pointer(master, 0x90));
    if (blend == nullptr || depth == nullptr || raster == nullptr) {
        eu4_gl_live_refuse_domain("on_reset_master_context",
                                  "a default graphics state slot is null");
    }
    eu4_gl_live_set_blend_state(master, blend);
    eu4_gl_live_set_depth_state(
        reinterpret_cast<void **>(master), depth);
    eu4_gl_live_set_rasterizer_state(master, raster);
}

extern "C" __attribute__((visibility("default"))) int
eu4_gl_live_reset(void *master) {
    if (master == nullptr || !eu4_live_range_readable(master, 0x198)) {
        eu4_gl_live_refuse_domain("reset",
                                  "the reset master is null or unreadable");
    }
    gl_query_blend_state(master);
    gl_query_rasterizer_state(master);
    gl_query_depth_state(master);
    return 1;
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_shutdown_body(void *master, void (*delete_context)(void *),
                          void (*free_master)(void *), void *master_slot) {
    if (master == nullptr || !eu4_live_range_readable(master, 0x188)) {
        eu4_gl_live_refuse_domain("shutdown",
                                  "the shutdown master is null or unreadable");
    }
    if (delete_context == nullptr || free_master == nullptr || master_slot == nullptr) {
        eu4_gl_live_refuse_domain("shutdown",
                                  "the shutdown ownership callbacks are unavailable");
    }
    void *context = const_cast<void *>(load_pointer(master, 0x180));
    delete_context(context);
    free_master(master);
    std::uint64_t zero = 0;
    std::memcpy(master_slot, &zero, sizeof zero);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_shutdown(void *master) {
    if (g_live_image_base == nullptr) {
        eu4_gl_live_refuse_domain(
            "shutdown", "the reconstructed shutdown path has no admitted image base");
    }
    using DeleteContext = void (*)(void *);
    auto delete_context = reinterpret_cast<DeleteContext>(
        dlsym(RTLD_DEFAULT, "SDL_GL_DeleteContext"));
    if (delete_context == nullptr) {
        eu4_gl_live_refuse_domain("shutdown",
                                  "SDL_GL_DeleteContext is unavailable");
    }
    eu4_gl_live_shutdown_body(
        master, delete_context, [](void *value) { ::operator delete(value); },
        g_live_image_base + 0x2238570u);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_set_index_buffer(void *handle, void *buffer) {
    if (buffer == nullptr) return;
    if (!eu4_live_range_readable(handle, 8)) {
        refuse("the index-buffer handle is null or unreadable");
    }
    const void *master = load_pointer(handle, 0);
    if (master == nullptr || !eu4_live_range_readable(master, 0x6c)) {
        refuse("the index-buffer master is null or unreadable");
    }
    if (!eu4_live_range_readable(buffer, 8)) {
        refuse("the index-buffer header is null or unreadable");
    }
    glBindBuffer(0x8893u, static_cast<GLuint>(load_u32(buffer, 4)));
    store_u32(const_cast<void *>(master), 0x68, load_u32(buffer, 0));
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_resolve(void *handle, void *header) {
    (void)handle;
    if (header == nullptr) return;
    if (!eu4_live_range_readable(header, 0x30)) {
        refuse("the resolve texture header is unreadable");
    }
    const GLuint name = static_cast<GLuint>(load_u32(header, 4));
    const std::uint32_t width = load_u32(header, 0x28);
    const std::uint32_t height = load_u32(header, 0x2c);
    if (width > 0x7fffffffu || height > 0x7fffffffu) {
        eu4_gl_live_refuse_domain("resolve", "the resolve extents are outside the admitted domain");
    }
    glBindTexture(0x0de1u, name);
    glCopyTexSubImage2D(0x0de1u, 0, 0, 0, 0, 0,
                        static_cast<GLsizei>(width),
                        static_cast<GLsizei>(height));
    glBindTexture(0x0de1u, 0);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_update_texture(void *handle, const void *data, std::int32_t width,
                           std::int32_t height, void *unused,
                           void *header) {
    (void)handle;
    (void)unused;
    if (header == nullptr) return;
    if (!eu4_live_range_readable(header, 0x28)) {
        refuse("the update-texture header is unreadable");
    }
    if (width < 0 || height < 0) {
        eu4_gl_live_refuse_domain("update_texture", "the update-texture extents are outside the admitted domain");
    }
    if (width > 0 && height > 0 &&
        (data == nullptr || !eu4_live_range_readable(data, 1))) {
        refuse("the update-texture pixels are null or unreadable");
    }
    const std::uint32_t name = load_u32(header, 4);
    glBindTexture(0x0de1u, static_cast<GLuint>(name));
    glPixelStorei(0x0cf5, 1);
    glTexImage2D(0x0de1u, 0, static_cast<GLint>(load_u32(header, 0x1c)),
                 static_cast<GLsizei>(width), static_cast<GLsizei>(height), 0,
                 static_cast<GLenum>(load_u32(header, 0x20)),
                 static_cast<GLenum>(load_u32(header, 0x24)), data);
    glPixelStorei(0x0cf5, 4);
    glBindTexture(0x0de1u, 0);
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_clear_texture(void *header) {
    if (header == nullptr) return;
    if (!eu4_live_range_readable(header, 0x1c)) {
        refuse("the texture header is unreadable");
    }
    auto *bytes = static_cast<std::uint8_t *>(header);
    if (bytes[0x1a] != 0) {
        GLuint name = load_u32(header, 0x10);
        glDeleteRenderbuffersEXT(1, &name);
        bytes[0x1a] = 0;
        store_u32(header, 0x10, 0);
    }
    if (bytes[0x19] != 0) {
        GLuint name = load_u32(header, 0x08);
        glDeleteFramebuffersEXT(1, &name);
        bytes[0x19] = 0;
        store_u32(header, 0x08, 0);
    }
    if (bytes[0x1b] != 0) {
        GLuint name = load_u32(header, 0x14);
        glDeleteRenderbuffersEXT(1, &name);
        bytes[0x1b] = 0;
        store_u32(header, 0x14, 0);
        GLuint framebuffer = load_u32(header, 0x0c);
        glDeleteFramebuffersEXT(1, &framebuffer);
    }
    store_u32(header, 0x0c, 0);
    GLuint texture = load_u32(header, 0x04);
    glDeleteTextures(1, &texture);
    store_u32(header, 0x04, 0);
}

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_vertex_buffer(void *handle, const void *data,
                                 std::uint32_t size, std::uint32_t stride,
                                 std::uint32_t usage, const char *name) {
    (void)handle;
    (void)name;
    if (g_live_image_base == nullptr && eu4_gl_live_shadow_vertex_count == nullptr) {
        eu4_gl_live_refuse_domain(
            "create_vertex_buffer",
            "the reconstructed vertex buffer path has no admitted image base");
    }
    const std::uint64_t bytes =
        static_cast<std::uint64_t>(size) * static_cast<std::uint64_t>(stride);
    if (bytes != 0 && data != nullptr &&
        !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))) {
        eu4_gl_live_refuse_domain("create_vertex_buffer",
                                  "the vertex buffer payload is unreadable");
    }
    if (eu4_gl_live_shadow_vertex_count != nullptr) {
        ++*eu4_gl_live_shadow_vertex_count;
    } else {
        auto *live_count = reinterpret_cast<std::int32_t *>(
            g_live_image_base + kRvaGlVbCount);
        ++*live_count;
    }
    auto *header = static_cast<std::uint8_t *>(::operator new(12));
    store_u32(header, 0, stride);
    store_u32(header, 4, size);
    GLuint gl_name = 0;
    glGenBuffers(1, &gl_name);
    store_u32(header, 8, gl_name);
    glBindBuffer(0x8892u, gl_name);
    glBufferData(0x8892u, static_cast<GLsizeiptr>(bytes), data,
                 static_cast<GLenum>(usage * 4u + 0x88e4u));
    glBindBuffer(0x8892u, 0);
    return header;
}

extern "C" __attribute__((visibility("default"))) void
eu4_gl_live_destroy_vertex_buffer(void *header) {
    if (header == nullptr) return;
    if (g_live_image_base == nullptr && eu4_gl_live_shadow_vertex_count == nullptr) {
        eu4_gl_live_refuse_domain(
            "destroy_vertex_buffer",
            "the reconstructed vertex buffer path has no admitted image base");
    }
    if (!eu4_live_range_readable(header, 0x0cu)) {
        eu4_gl_live_refuse_domain(
            "destroy_vertex_buffer",
            "the vertex buffer header is unreadable");
    }
    GLuint name = 0;
    std::memcpy(&name,
                static_cast<const std::uint8_t *>(header) + 8,
                sizeof name);
    glDeleteBuffers(1, &name);
    ::operator delete(header);
    if (eu4_gl_live_shadow_vertex_count != nullptr) {
        --*eu4_gl_live_shadow_vertex_count;
    } else {
        auto *live_count = reinterpret_cast<std::int32_t *>(
            g_live_image_base + kRvaGlVbCount);
        --*live_count;
    }
}

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_index_buffer(void *handle, const void *data,
                                std::uint32_t count) {
    (void)handle;
    if (g_live_image_base == nullptr && eu4_gl_live_shadow_index_state == nullptr) {
        refuse("the reconstructed index buffer path has no admitted image base");
    }
    const std::uint64_t bytes = static_cast<std::uint64_t>(count) * 2u;
    if (bytes != 0 && data != nullptr &&
        !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))) {
        refuse("the index buffer payload is unreadable");
    }
    std::uint8_t *header = nullptr;
    if (eu4_gl_live_shadow_index_state != nullptr) {
        auto *state = eu4_gl_live_shadow_index_state;
        ++state->count;
        if (state->top == 0) {
            header = static_cast<std::uint8_t *>(::operator new(8));
        } else {
            --state->top;
            header = static_cast<std::uint8_t *>(state->cache[state->top]);
        }
    } else {
        auto *live_count = reinterpret_cast<std::int32_t *>(
            g_live_image_base + kRvaGlIbCount);
        auto *cache_top = reinterpret_cast<std::uint32_t *>(
            g_live_image_base + kRvaGlIbCacheTop);
        ++*live_count;
        if (*cache_top == 0) {
            header = static_cast<std::uint8_t *>(::operator new(8));
        } else {
            --*cache_top;
            auto **cache = reinterpret_cast<void **>(
                g_live_image_base + kRvaGlIbCache);
            header = static_cast<std::uint8_t *>(cache[*cache_top]);
        }
    }
    store_u32(header, 0, count);
    GLuint name = 0;
    glGenBuffers(1, &name);
    store_u32(header, 4, name);
    glBindBuffer(0x8893u, name);
    glBufferData(0x8893u, static_cast<GLsizeiptr>(bytes), data, 0x88e4u);
    return header;
}

extern "C" __attribute__((visibility("default"))) void *
eu4_gl_live_create_render_target_texture(void *handle, std::uint32_t width,
                                         std::uint32_t height,
                                         std::uint32_t format,
                                         std::uint32_t depth_flag,
                                         std::uint32_t samples) {
    bool multisample = false;
    if (samples >= 2u) {
        if (handle == nullptr || !eu4_live_range_readable(handle, 0x193u)) {
            refuse("the render target master is unreadable");
        }
        multisample = static_cast<const std::uint8_t *>(handle)[0x192] != 0;
    }
    auto *header = static_cast<std::uint8_t *>(::operator new(0x44));
    std::memset(header, 0, 0x1c);
    const bool has_depth = depth_flag != 0;
    std::uint32_t internal = 0, pixel_format = 0, pixel_type = 0;
    set_open_gl_texture_format(format, &internal, &pixel_format, &pixel_type);
    GLuint texture = 0;
    glGenTextures(1, &texture);
    store_u32(header, 4, texture);
    glBindTexture(0xde1, texture);
    glTexImage2D(0xde1, 0, static_cast<GLint>(internal),
                 static_cast<GLsizei>(width), static_cast<GLsizei>(height), 0,
                 static_cast<GLenum>(pixel_format),
                 static_cast<GLenum>(pixel_type), nullptr);
    glBindTexture(0xde1, 0);
    header[0x1a] = has_depth ? 1u : 0u;
    if (has_depth) {
        GLuint renderbuffer = 0;
        glGenRenderbuffersEXT(1, &renderbuffer);
        store_u32(header, 0x10, renderbuffer);
        glBindRenderbufferEXT(0x8d41, renderbuffer);
        if (multisample) {
            glRenderbufferStorageMultisampleEXT(
                0x8d41, static_cast<GLsizei>(samples), 0x1902,
                static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        } else {
            glRenderbufferStorageEXT(0x8d41, 0x1902,
                                     static_cast<GLsizei>(width),
                                     static_cast<GLsizei>(height));
        }
        glBindRenderbufferEXT(0x8d41, 0);
    }
    if (multisample) {
        header[0x1b] = 1;
        GLuint renderbuffer = 0;
        glGenRenderbuffersEXT(1, &renderbuffer);
        store_u32(header, 0x14, renderbuffer);
        glBindRenderbufferEXT(0x8d41, renderbuffer);
        glRenderbufferStorageMultisampleEXT(
            0x8d41, static_cast<GLsizei>(samples), internal,
            static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        GLuint framebuffer = 0;
        glGenFramebuffersEXT(1, &framebuffer);
        store_u32(header, 0x0c, framebuffer);
        glBindFramebufferEXT(0x8d40, framebuffer);
        glFramebufferRenderbufferEXT(0x8d40, 0x8ce0, 0x8d41, renderbuffer);
        glFramebufferRenderbufferEXT(0x8d40, 0x8d00, 0x8d41,
                                     load_u32(header, 0x10));
        glCheckFramebufferStatusEXT(0x8d40);
    }
    header[0x19] = 1;
    GLuint framebuffer = 0;
    glGenFramebuffersEXT(1, &framebuffer);
    store_u32(header, 8, framebuffer);
    glBindFramebufferEXT(0x8d40, framebuffer);
    glFramebufferTexture2DEXT(0x8d40, 0x8ce0, 0xde1, texture, 0);
    if (!multisample) {
        if (has_depth) {
            glFramebufferRenderbufferEXT(0x8d40, 0x8d00, 0x8d41,
                                         load_u32(header, 0x10));
        }
        store_u32(header, 0x0c, load_u32(header, 8));
    }
    glCheckFramebufferStatusEXT(0x8d40);
    glBindFramebufferEXT(0x8d40, static_cast<GLuint>(eu4_gl_live_shadow_default_fbo));
    store_u32(header, 0x30, format);
    store_u32(header, 0x28, width);
    store_u32(header, 0x2c, height);
    store_u32(header, 0x34, texture_bits_per_pixel(format) >> 3);
    store_u32(header, 0x40, 0);
    return header;
}

// Single source of truth for all 36 registered G sites and the Mach-O selector index.
#define EU4_GL_LIVE_SITES(X) \
    X("depth_state", 0x15e9d61, 0x15e9d61, "_GfxCreateDepthStencilState", kDepthStatePrologue, kDepthStatePrologue, eu4_gl_live_create_depth_stencil_state, eu4_gl_shadow_create_depth_stencil_state) \
    X("vertex_buffers", 0x15ebf41, 0x15ebf41, "_GfxSetVertexBuffers", kSetVertexBuffersPrologue, kSetVertexBuffersPrologue, eu4_gl_live_set_vertex_buffers, eu4_gl_shadow_set_vertex_buffers) \
    X("shader", 0x15ebbb0, 0x15ebbb0, "_GfxSetShader", kSetShaderPrologue, kSetShaderPrologue, eu4_gl_live_set_shader, eu4_gl_shadow_set_shader) \
    X("set_textures", 0x15ecbf2, 0x15ecbf2, "_GfxSetTextures", kSetTexturesPrologue, kSetTexturesPrologue, eu4_gl_live_set_textures, eu4_gl_shadow_set_textures) \
    X("draw", 0x15ea789, 0x15ea789, "_GfxDraw", kDrawPrologue, kDrawPrologue, eu4_gl_live_draw, eu4_gl_shadow_draw) \
    X("draw_indexed", 0x15eaa77, 0x15eaa77, "_GfxDrawIndexed", kDrawIndexedPrologue, kDrawIndexedPrologue, eu4_gl_live_draw_indexed, eu4_gl_shadow_draw_indexed) \
    X("present", 0x15ea6cb, 0x15ea6cb, "_GfxPresent", kPresentPrologue, kPresentShadowPrologue, eu4_gl_live_present, eu4_gl_shadow_present) \
    X("link_shader", 0x15eb884, 0x15eb884, "_GfxLinkShader", kLinkShaderPrologue, kLinkShaderPrologue, eu4_gl_live_link_shader, eu4_gl_shadow_link_shader) \
    X("initialize_texture", 0x15ec43b, 0x15ec43b, "_GfxInitializeTexture", kInitializeTexturePrologue, kInitializeTexturePrologue, eu4_gl_live_initialize_texture, eu4_gl_shadow_initialize_texture) \
    X("update_vertex_buffer", 0x15ebd81, 0x15ebd81, "_GfxUpdateVertexBuffer", kUpdateVertexBufferPrologue, kUpdateVertexBufferPrologue, eu4_gl_live_update_vertex_buffer, eu4_gl_shadow_update_vertex_buffer) \
    X("create_vertex_buffer", 0x15ebcb3, 0x15ebcb3, "_GfxCreateVertexBuffer", kCreateVertexBufferPrologue, kCreateVertexBufferPrologue, eu4_gl_live_create_vertex_buffer, eu4_gl_shadow_create_vertex_buffer) \
    X("destroy_vertex_buffer", 0x15ebd4c, 0x15ebd51, "_GfxDestroyVertexBuffer", kDestroyVertexBufferPrologue, kDestroyVertexBufferShadowPrologue, eu4_gl_live_destroy_vertex_buffer, eu4_gl_shadow_destroy_vertex_buffer) \
    X("create_index_buffer", 0x15ec154, 0x15ec154, "_GfxCreateIndexBuffer", kCreateIndexBufferPrologue, kCreateIndexBufferPrologue, eu4_gl_live_create_index_buffer, eu4_gl_shadow_create_index_buffer) \
    X("update_index_buffer", 0x15ec23c, 0x15ec23c, "_GfxUpdateIndexBuffer", kUpdateIndexBufferPrologue, kUpdateIndexBufferPrologue, eu4_gl_live_update_index_buffer, eu4_gl_shadow_update_index_buffer) \
    X("destroy_shader", 0x15ebb1c, 0x15ebb21, "_GfxDestroyShader", kDestroyShaderPrologue, kDestroyShaderShadowPrologue, eu4_gl_live_destroy_shader, eu4_gl_shadow_destroy_shader) \
    X("begin_scene", 0x15ea6df, 0x15ea6df, "_GfxBeginScene", kBeginScenePrologue, kBeginScenePrologue, eu4_gl_live_begin_scene, eu4_gl_shadow_begin_scene) \
    X("clear_texture", 0x15ec836, 0x15ec83f, "_GfxClearTexture", kClearTexturePrologue, kClearTextureShadowPrologue, eu4_gl_live_clear_texture, eu4_gl_shadow_clear_texture) \
    X("create_render_target_texture", 0x15ecb7f, 0x15ecb7f, "_GfxCreateRenderTargetTexture", kCreateRenderTargetTexturePrologue, kCreateRenderTargetTexturePrologue, eu4_gl_live_create_render_target_texture, eu4_gl_shadow_create_render_target_texture) \
    X("set_render_target", 0x15ed004, 0x15ed004, "_GfxSetRenderTarget", kSetRenderTargetPrologue, kSetRenderTargetPrologue, eu4_gl_live_set_render_target, eu4_gl_shadow_set_render_target) \
    X("clear", 0x15ea552, 0x15ea552, "_GfxClear", kClearPrologue, kClearPrologue, eu4_gl_live_clear, eu4_gl_shadow_clear) \
    X("set_rasterizer_state", 0x15ea35a, 0x15ea35a, "_GfxSetRasterizerState", kSetRasterizerStatePrologue, kSetRasterizerStatePrologue, eu4_gl_live_set_rasterizer_state, eu4_gl_shadow_set_rasterizer_state) \
    X("update_texture", 0x15ec66f, 0x15ec678, "_GfxUpdateTexture", kUpdateTexturePrologue, kUpdateTextureShadowPrologue, eu4_gl_live_update_texture, eu4_gl_shadow_update_texture) \
    X("set_index_buffer", 0x15ec28e, 0x15ec293, "_GfxSetIndexBuffer", kSetIndexBufferPrologue, kSetIndexBufferShadowPrologue, eu4_gl_live_set_index_buffer, eu4_gl_shadow_set_index_buffer) \
    X("resolve", 0x15ece13, 0x15ece18, "_GfxResolve", kResolvePrologue, kResolveShadowPrologue, eu4_gl_live_resolve, eu4_gl_shadow_resolve) \
    X("set_blend_state", 0x15ea0bf, 0x15ea0bf, "_GfxSetBlendState", kSetBlendStatePrologue, kSetBlendStatePrologue, eu4_gl_live_set_blend_state, eu4_gl_shadow_set_blend_state) \
    X("set_depth_state", 0x15ea261, 0x15ea261, "_GfxSetDepthStencilState", kSetDepthStatePrologue, kSetDepthStatePrologue, eu4_gl_live_set_depth_state, eu4_gl_shadow_set_depth_state) \
    X("blend_state", 0x15e9d11, 0x15e9d11, "_GfxCreateBlendState", kCreateBlendPrologue, kCreateBlendPrologue, eu4_gl_live_create_blend_state, eu4_gl_shadow_create_blend_state) \
    X("raster_state", 0x15e9db2, 0x15e9db2, "_GfxCreateRasterizerState", kCreateRasterizerPrologue, kCreateRasterizerPrologue, eu4_gl_live_create_rasterizer_state, eu4_gl_shadow_create_rasterizer_state) \
    X("set_viewport", 0x15ea4f8, 0x15ea4f8, "_GfxSetViewPort", kSetViewPortPrologue, kSetViewPortPrologue, eu4_gl_live_set_viewport, eu4_gl_shadow_set_viewport) \
    X("sampler", 0x15ecf12, 0x15ecf12, "_GfxCreateSampler", kCreateSamplerPrologue, kCreateSamplerPrologue, eu4_gl_live_create_sampler, eu4_gl_shadow_create_sampler) \
    X("create_shader", 0x15eae97, 0x15eae97, "_GfxCreateShader", kCreateShaderPrologue, kCreateShaderPrologue, eu4_gl_live_create_shader, eu4_gl_shadow_create_shader) \
    X("on_reset_master_context", 0x15ea49b, 0x15ea49b, "_GfxOnResetMasterContext", kOnResetMasterContextPrologue, kOnResetMasterContextPrologue, eu4_gl_live_on_reset_master_context, eu4_gl_shadow_on_reset_master_context) \
    X("reset", 0x15ea46b, 0x15ea46b, "_GfxReset", kResetPrologue, kResetPrologue, eu4_gl_live_reset, eu4_gl_shadow_reset) \
    X("shutdown", 0x15ea42c, 0x15ea42c, "_GfxShutdown", kShutdownPrologue, kShutdownPrologue, eu4_gl_live_shutdown, eu4_gl_shadow_shutdown) \
    X("add_vertex_shader", 0x15eafae, 0x15eafae, "_GfxAddVertexShader", kAddVertexShaderPrologue, kAddVertexShaderPrologue, eu4_gl_live_add_vertex_shader, eu4_gl_shadow_add_vertex_shader) \
    X("add_pixel_shader", 0x15eb425, 0x15eb425, "_GfxAddPixelShader", kAddPixelShaderPrologue, kAddPixelShaderPrologue, eu4_gl_live_add_pixel_shader, eu4_gl_shadow_add_pixel_shader)
#define EU4_GL_SITE_NAME(sel, entry, hook, sym, pro, spro, fn, sfn) sel " " #fn " " #entry "\n"
__attribute__((used, section("__TEXT,__eu4_gl_sites")))
static const char eu4_gl_live_site_index[] = EU4_GL_LIVE_SITES(EU4_GL_SITE_NAME);
#undef EU4_GL_SITE_NAME

#define EU4_GL_SHADOW_SITE_NAME(sel, entry, hook, sym, pro, spro, fn, sfn) sel " " #sfn " " #entry " " #hook " " sym "\n"
#define EU4_GL_SHADOW_MISSING_SITE_NAME(sel, entry, hook, sym, pre, sfn) sel " " #sfn " " #entry " " #hook " " sym "\n"
__attribute__((used, section("__TEXT,__eu4_gl_shadow")))
static const char eu4_gl_shadow_site_index[] =
    EU4_GL_LIVE_SITES(EU4_GL_SHADOW_SITE_NAME)
    EU4_GL_SHADOW_MISSING_SITES(EU4_GL_SHADOW_MISSING_SITE_NAME);
#undef EU4_GL_SHADOW_MISSING_SITE_NAME
#undef EU4_GL_SHADOW_SITE_NAME

extern "C" __attribute__((visibility("default")))
int eu4_gl_live_shadow_describe(int index, const char **selector,
                                const uint8_t **prefix, size_t *length,
                                uint32_t *entry_rva, uint32_t *hook_rva) {
    int i = 0;
    const int found = [&]() {
#define EU4_GL_DESCRIBE(sel, entry, hook, sym, pro, spro, fn, sfn) \
        if (i++ == index) { \
            if (selector) *selector = sel; \
            if (prefix) *prefix = spro; \
            if (length) *length = sizeof spro; \
            if (entry_rva) *entry_rva = entry; \
            if (hook_rva) *hook_rva = hook; \
            return 1; \
        }
        EU4_GL_LIVE_SITES(EU4_GL_DESCRIBE)
#undef EU4_GL_DESCRIBE
#define EU4_GL_DESCRIBE_MISSING(sel, entry, hook, sym, pre, sfn) \
        if (i++ == index) { \
            if (selector) *selector = sel; \
            if (prefix) *prefix = pre; \
            if (length) *length = sizeof pre; \
            if (entry_rva) *entry_rva = entry; \
            if (hook_rva) *hook_rva = hook; \
            return 1; \
        }
        EU4_GL_SHADOW_MISSING_SITES(EU4_GL_DESCRIBE_MISSING)
#undef EU4_GL_DESCRIBE_MISSING
        return 0;
    }();
    return found;
}

extern "C" __attribute__((visibility("default")))
bool eu4_gl_live_shadow_prefixes_supported(void) {
    bool ok = true;
    int count = 0;
#define EU4_GL_CHECK_SHADOW_PREFIX(sel, entry, hook, sym, pro, spro, fn, sfn) \
    do { ++count; ok = ok && eu4_patch_shadow_prefix_supported(spro, sizeof spro); } while (0);
    EU4_GL_LIVE_SITES(EU4_GL_CHECK_SHADOW_PREFIX)
#define EU4_GL_CHECK_MISSING_PREFIX(sel, entry, hook, sym, pre, sfn) \
    do { ++count; ok = ok && eu4_patch_shadow_prefix_supported(pre, sizeof pre); } while (0);
    EU4_GL_SHADOW_MISSING_SITES(EU4_GL_CHECK_MISSING_PREFIX)
#undef EU4_GL_CHECK_MISSING_PREFIX
#undef EU4_GL_CHECK_SHADOW_PREFIX
    return ok && count == 39;
}

// Bounded newline-delimited committed slot identities, read by trusted observers.
extern "C" {
__attribute__((visibility("default"))) char eu4_gl_live_installed[8192];
__attribute__((visibility("default"))) char eu4_gl_live_shadow_installed[8192];
}


extern "C" {
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_depth_stencil_state(void *handle, const void *description);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_blend_state(void *handle, const void *description);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_rasterizer_state(void *handle, const void *description);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_shader(void *handle);
__attribute__((visibility("default"))) int eu4_gl_shadow_add_vertex_shader(void *master, void *shader, const char *source);
__attribute__((visibility("default"))) int eu4_gl_shadow_add_pixel_shader(void *master, void *shader, const char *source);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_sampler(void *master, const void *description);
__attribute__((visibility("default"))) void eu4_gl_shadow_initialize_texture(void *handle, void *header,
                               const void *description, const void *images,
                               std::uint32_t count);
__attribute__((visibility("default"))) int eu4_gl_shadow_link_shader(
    void *master, void *shader);
__attribute__((visibility("default"))) int eu4_gl_shadow_present(
    void *master);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_shader(
    void **handle, void *shader);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_textures(
    void **handle, std::uint32_t count, void *const *textures, std::uint32_t flags,
    std::uint32_t base_unit, void *const *samplers);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_depth_state(
    void **handle, const void *state);
__attribute__((visibility("default"))) void eu4_gl_shadow_draw(
    void **handle, std::int32_t count_arg, std::int32_t first_arg);
__attribute__((visibility("default"))) void eu4_gl_shadow_draw_indexed(
    void **handle, std::int32_t count_arg, std::uint64_t ignored,
    std::int32_t base_vertex);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_vertex_buffers(
    void **handle, std::int32_t count, void *const *buffers, std::uint32_t first_slot,
    const std::uint32_t *offsets, const std::uint32_t *strides);
__attribute__((visibility("default"))) void eu4_gl_shadow_update_vertex_buffer(void **handle, const void *buffer,
                                 const void *data, std::int32_t count_arg,
                                 std::uint32_t offset, std::int32_t mode);
__attribute__((visibility("default"))) void eu4_gl_shadow_update_index_buffer(void *handle, const void *buffer,
                                const void *data, std::int32_t count_arg);
__attribute__((visibility("default"))) void eu4_gl_shadow_destroy_shader(void *shader);
__attribute__((visibility("default"))) int eu4_gl_shadow_begin_scene(void *master);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_blend_state(void *handle, void *state);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_render_target(void *handle, void *target);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_viewport(void *master, const void *viewport);
__attribute__((visibility("default"))) void eu4_gl_shadow_clear(void *handle, std::uint32_t flags, const float *color);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_rasterizer_state(void *handle, void *state);
__attribute__((visibility("default"))) void eu4_gl_shadow_on_reset_master_context(void *master);
__attribute__((visibility("default"))) int eu4_gl_shadow_reset(void *master);
__attribute__((visibility("default"))) void eu4_gl_shadow_shutdown(void *master);
__attribute__((visibility("default"))) void eu4_gl_shadow_set_index_buffer(void *handle, void *buffer);
__attribute__((visibility("default"))) void eu4_gl_shadow_resolve(void *handle, void *header);
__attribute__((visibility("default"))) void eu4_gl_shadow_update_texture(void *handle, const void *data, std::int32_t width,
                           std::int32_t height, void *unused,
                           void *header);
__attribute__((visibility("default"))) void eu4_gl_shadow_clear_texture(void *header);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_vertex_buffer(void *handle, const void *data,
                                 std::uint32_t size, std::uint32_t stride,
                                 std::uint32_t usage, const char *name);
__attribute__((visibility("default"))) void eu4_gl_shadow_destroy_vertex_buffer(void *header);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_index_buffer(void *handle, const void *data,
                                std::uint32_t count);
__attribute__((visibility("default"))) void * eu4_gl_shadow_create_render_target_texture(void *handle, std::uint32_t width,
                                         std::uint32_t height,
                                         std::uint32_t format,
                                         std::uint32_t depth_flag,
                                         std::uint32_t samples);
}
extern "C" {
void eu4_gl_shadow_missing_destroy_index_buffer(void *header);
void eu4_gl_shadow_missing_generate_mipmaps(void *master, void *header);
void eu4_gl_shadow_missing_set_scissor(void *master, const void *rectangle);
}
extern "C" void eu4_gl_shadow_install_complete(const Eu4PatchTx *tx,
                                               const Eu4LiveSite *sites,
                                               int count, uint8_t *image_base);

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
    g_live_image_base = reinterpret_cast<std::uint8_t *>(identity.image_base);
    uint64_t text_lo = 0, text_hi = 0;
    if (!eu4_text_range(identity.image_base, &text_lo, &text_hi, nullptr)) {
        refuse("the admitted executable has no patchable __text extent");
    }
    struct GlLiveRegistration {
        const char *selector;
        uint32_t entry_rva;
        uint32_t hook_rva;
        const char *symbol;
        uint8_t length;
        uint8_t shadow_length;
        const uint8_t *prefix;
        const uint8_t *shadow_prefix;
        void (*wrapper)(void);
        void (*shadow_wrapper)(void);
        const char *shadow_symbol;
    };
#define EU4_GL_SITE_ROW(sel, entry, hook, sym, pro, spro, fn, sfn) \
    {sel, entry, hook, sym, static_cast<uint8_t>(sizeof pro), \
     static_cast<uint8_t>(sizeof spro), pro, spro, \
     reinterpret_cast<void (*)(void)>(fn), reinterpret_cast<void (*)(void)>(sfn), #sfn},
#define EU4_GL_MISSING_ROW(sel, entry, hook, sym, pre, sfn) \
    {sel, entry, hook, sym, 0, static_cast<uint8_t>(sizeof pre), nullptr, pre, \
     nullptr, reinterpret_cast<void (*)(void)>(sfn), #sfn},
    static const GlLiveRegistration registrations[] = {
        EU4_GL_LIVE_SITES(EU4_GL_SITE_ROW)
        EU4_GL_SHADOW_MISSING_SITES(EU4_GL_MISSING_ROW)
    };
#undef EU4_GL_MISSING_ROW
#undef EU4_GL_SITE_ROW
    const char *selection = std::getenv("EU4_GL_LIVE_SITE");
    if (selection == nullptr) selection = "depth_state";
    const bool shadow = std::getenv("EU4_GL_SHADOW") != nullptr;
    const bool all = std::strcmp(selection, "all") == 0;
    if (shadow && !all) refuse("shadow mode requires the complete gl-live site selection");
    constexpr size_t capacity = sizeof registrations / sizeof registrations[0];
    static_assert(capacity <= EU4_PATCH_SLOT_CAP);
    Eu4LiveSite sites[capacity];
    int count = 0;
    for (const auto &registration : registrations) {
        if (!shadow && registration.wrapper == nullptr) continue;
        if (!shadow && !all && std::strcmp(selection, registration.selector) != 0) continue;
        if (registration.entry_rva == 0 || registration.hook_rva == 0)
            refuse("invalid GL registration RVA");
        for (int i = 0; i < count; ++i)
            if (std::strcmp(sites[i].selector, registration.selector) == 0)
                refuse("duplicate GL registration selector");
        if (shadow) {
            if (registration.shadow_prefix == nullptr ||
                registration.shadow_length == 0)
                refuse("shadow registration has no complete hook prefix");
            sites[count++] = {registration.hook_rva, registration.symbol,
                              registration.shadow_length, registration.shadow_prefix, 0,
                              "shadow", "reconstruction", registration.shadow_wrapper,
                              registration.entry_rva, 0, registration.selector};
        } else {
            sites[count++] = {registration.entry_rva, registration.symbol,
                              registration.length, registration.prefix, 0,
                              "replacement", "replacement", registration.wrapper,
                              registration.entry_rva, 0, registration.selector};
        }
    }
    if (!count) refuse("unknown EU4_GL_LIVE_SITE selection");
    static Eu4PatchTx tx;
    int failed = -1;
    auto *base = reinterpret_cast<const uint8_t *>(identity.image_base);
    if (!eu4_patch_install(&tx, base, static_cast<size_t>(text_lo), static_cast<size_t>(text_hi),
                           sites, count, nullptr, nullptr, &failed)) {
        if (failed >= 0 && failed < count) {
            std::fprintf(stderr, "eu4_gl_live: patch refused %s @ 0x%x\n",
                         sites[failed].symbol, sites[failed].rva);
        }
        refuse("GL patch transaction failed");
    }
    char record[sizeof eu4_gl_live_installed];
    size_t used = 0;
    bool committed = tx.count == count;
    for (int i = 0; committed && i < count; ++i) {
        const auto &slot = tx.slots[i];
        const auto &site = sites[i];
        committed = slot.live && slot.address == base + site.rva && slot.length == site.length;
        const uint32_t identity_rva = shadow ? site.entry_rva : site.rva;
        int n = std::snprintf(record + used, sizeof record - used, "%s %08x %s\n",
                              site.selector, identity_rva, site.symbol);
        if (n < 0 || static_cast<size_t>(n) >= sizeof record - used) committed = false;
        else used += static_cast<size_t>(n);
    }
    if (!committed) {
        eu4_patch_restore(&tx);
        refuse("GL committed slots disagree with the selection");
    }
    std::memcpy(eu4_gl_live_installed, record, used + 1);
    if (shadow) {
        char hook_record[sizeof eu4_gl_live_shadow_installed];
        size_t hook_used = 0;
        bool hook_committed = true;
        for (int i = 0; hook_committed && i < count; ++i) {
            const auto &site = sites[i];
            const char *shadow_symbol = nullptr;
            for (const auto &registration : registrations)
                if (registration.entry_rva == site.entry_rva &&
                    std::strcmp(registration.selector, site.selector) == 0) {
                    shadow_symbol = registration.shadow_symbol;
                    break;
                }
            int n = std::snprintf(hook_record + hook_used, sizeof hook_record - hook_used,
                                  "%s %s %08x %08x %s\n", site.selector,
                                  shadow_symbol != nullptr ? shadow_symbol : "",
                                  site.entry_rva, site.rva, site.symbol);
            if (shadow_symbol == nullptr || n < 0 ||
                static_cast<size_t>(n) >= sizeof hook_record - hook_used)
                hook_committed = false;
            else hook_used += static_cast<size_t>(n);
        }
        if (!hook_committed) {
            eu4_patch_restore(&tx);
            refuse("shadow hook record exceeds its bound");
        }
        std::memcpy(eu4_gl_live_shadow_installed, hook_record, hook_used + 1);
        eu4_gl_shadow_install_complete(&tx, sites, count, const_cast<uint8_t *>(base));
    }
}
