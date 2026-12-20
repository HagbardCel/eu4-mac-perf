// Minimal live reconstructed-OpenGL seam. This dylib installs exactly one explicitly
// selected replacement through the shared transactional patcher: the qualified
// `_GfxCreateDepthStencilState` by default, `_GfxCreateBlendState` for
// `EU4_GL_LIVE_SITE=blend_state`, the narrowed `_GfxSetVertexBuffers` for
// `EU4_GL_LIVE_SITE=vertex_buffers`, `_GfxSetShader` for
// `EU4_GL_LIVE_SITE=shader`, `_GfxSetTextures` for
// `EU4_GL_LIVE_SITE=set_textures`, `_GfxSetDepthStencilState` for
// `EU4_GL_LIVE_SITE=set_depth_state`, `_GfxPresent` for
// `EU4_GL_LIVE_SITE=present`, `_GfxLinkShader` for
// `EU4_GL_LIVE_SITE=link_shader`, or `_GfxDraw` for
// `EU4_GL_LIVE_SITE=draw`. Unknown selections are refused.
//
// Activation is the pinned digest in `EU4_GL_LIVE_EXECUTABLE_SHA256`; without it the
// library is inert, and a failed precondition terminates rather than running the original.
//
// Verified original contracts (pinned 1.37.5): `_GfxCreateDepthStencilState`
// (`0x15e9d61`) fills a 0x4c-byte header and returns it; `_GfxSetVertexBuffers`
// (`0x15ebf41`) stores the master bindings; `_GfxSetShader` (`0x15ebbb0`) performs
// the old-shader attribute disable walk, `SShaderOpenGL::SetAll`, the current-shader
// store and both dirty-byte writes; `_GfxSetTextures` (`0x15ecbf2`) walks the
// pointer arrays and, through `InternalSetTextureAndSamplerState`, binds each
// texture/sampler and updates the texture cache signature. The vertex-binding
// replacement admits only the authentic loading-screen null-shader domain; the
// shader and texture replacements preserve the full transition semantics through
// direct GL calls.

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
#include "live/readable_range.h"
#include "process_identity.h"

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>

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
constexpr uint32_t kSetDepthStateRva = 0x15ea261;
constexpr uint8_t kSetDepthStatePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kSetShaderRva = 0x15ebbb0;
constexpr uint8_t kSetShaderPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kSetTexturesRva = 0x15ecbf2;
constexpr uint8_t kSetTexturesPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kDrawRva = 0x15ea789;
constexpr uint8_t kDrawPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kSetVertexBuffersRva = 0x15ebf41;
constexpr uint8_t kSetVertexBuffersPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint32_t kCreateBlendStateRva = 0x15e9d11;
constexpr uint8_t kCreateBlendPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint32_t kPresentRva = 0x15ea6cb;
constexpr uint8_t kPresentPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b};
constexpr uint32_t kLinkShaderRva = 0x15eb884;
constexpr uint8_t kLinkShaderPrologue[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xf7};
constexpr uint32_t kInitializeTextureRva = 0x15ec43b;
constexpr uint8_t kInitializeTexturePrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};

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
                if (format_length == 95) refuse("the attribute name format is too long");
                ++format_length;
            }
            if (!eu4_live_range_readable(format + format_length, 1)) {
                refuse("the attribute name format is unreadable");
            }
            for (std::size_t i = 0; i < format_length; ++i) {
                if (format[i] != '%') continue;
                if (i + 1 >= format_length ||
                    (format[i + 1] != '%' && format[i + 1] != 'd')) {
                    refuse("the attribute name format is unsupported");
                }
                ++i;
            }
            char name[104] = {};
            const int written = std::snprintf(
                name, sizeof name, format,
                static_cast<int>(load_u32(record, 0x08u)));
            if (written < 0 || static_cast<std::size_t>(written) >= sizeof name) {
                refuse("the attribute name is too long");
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
        {"set_textures", kSetTexturesRva, "_GfxSetTextures",
         static_cast<uint8_t>(sizeof kSetTexturesPrologue), kSetTexturesPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_set_textures)},
        {"draw", kDrawRva, "_GfxDraw",
         static_cast<uint8_t>(sizeof kDrawPrologue), kDrawPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_draw)},
        {"present", kPresentRva, "_GfxPresent",
         static_cast<uint8_t>(sizeof kPresentPrologue), kPresentPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_present)},
        {"link_shader", kLinkShaderRva, "_GfxLinkShader",
         static_cast<uint8_t>(sizeof kLinkShaderPrologue), kLinkShaderPrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_link_shader)},
        {"initialize_texture", kInitializeTextureRva, "_GfxInitializeTexture",
         static_cast<uint8_t>(sizeof kInitializeTexturePrologue),
         kInitializeTexturePrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_initialize_texture)},
        {"set_depth_state", kSetDepthStateRva, "_GfxSetDepthStencilState",
         static_cast<uint8_t>(sizeof kSetDepthStatePrologue), kSetDepthStatePrologue,
         reinterpret_cast<void (*)(void)>(eu4_gl_live_set_depth_state)},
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
