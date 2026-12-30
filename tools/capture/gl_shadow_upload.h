#ifndef EU4_GL_SHADOW_UPLOAD_H
#define EU4_GL_SHADOW_UPLOAD_H

#include "engine/gfx_set_vertex_buffers.hpp"
#include "workload_write.h"

#include <OpenGL/gl.h>
#include <array>
#include <vector>

namespace eu4::shadow {

using namespace eu4::re::gfx;
inline constexpr size_t upload_limit = 512 * 1024;
using Master = std::array<uint8_t, kGfxDrawMasterMinSize>;
using Shader = std::array<uint8_t, kGfxDrawShaderMinSize>;
using Vertex = std::array<uint8_t, kGfxVertexBufferHeaderSize>;

template<class T>
T read(const void *p, size_t offset) {
    T value;
    memcpy(&value, static_cast<const uint8_t *>(p) + offset, sizeof value);
    return value;
}

template<class T>
void write(void *p, size_t offset, T value) {
    memcpy(static_cast<uint8_t *>(p) + offset, &value, sizeof value);
}

inline NSString *bytes(const void *p, size_t size) {
    return [[NSData dataWithBytes:p length:size] base64EncodedStringWithOptions:0];
}

inline NSData *decode(id value) {
    if (![value isKindOfClass:NSString.class]) return nil;
    return [[NSData alloc] initWithBase64EncodedString:value options:0];
}

// The only memory the admitted upload can access besides its input payload.
// The original and reconstructed observers canonicalize the same identities.
struct UploadState {
    void **handle = nullptr;
    void *master = nullptr;
    const void *vertex = nullptr;
    const void *shader = nullptr;
    const void *attributes = nullptr;
    int32_t count = 0;
    GLuint buffer = 0;
    GLuint other = 0;

    NSDictionary *observe() const {
        if (*handle != master || read<const void *>(master, kGfxDrawShaderOffset) != shader ||
            read<GLuint>(vertex, kGfxVertexBufferIdentityOffset) != buffer ||
            (shader && (read<const void *>(shader, kGfxShaderAttributeBaseOffset) != attributes ||
                        read<int32_t>(shader, kGfxShaderAttributeCountOffset) != count))) return nil;
        if (glGetError() != GL_NO_ERROR || !glIsBuffer(buffer)) return nil;
        GLint binding = 0, size = 0, usage = 0, maximum = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &binding);
        glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &maximum);
        const auto name = static_cast<GLuint>(binding);
        if (name != 0 && name != buffer && name != other) return nil;
        glBindBuffer(GL_ARRAY_BUFFER, buffer);
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &size);
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_USAGE, &usage);
        std::vector<uint8_t> data;
        if (size > 0 && static_cast<size_t>(size) <= upload_limit) {
            data.resize(size);
            glGetBufferSubData(GL_ARRAY_BUFFER, 0, size, data.data());
        }
        glBindBuffer(GL_ARRAY_BUFFER, name);
        if (data.empty() || glGetError() != GL_NO_ERROR) return nil;
        NSMutableArray *enabled = [NSMutableArray array];
        for (int32_t i = 0; i < count; ++i) {
            const auto location = read<GLuint>(attributes,
                i * kGfxShaderAttributeStride + kGfxShaderAttributeLocationOffset);
            if (location >= static_cast<uint32_t>(maximum)) return nil;
            GLint value = 0;
            glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &value);
            [enabled addObject:@(value != 0)];
        }
        if (glGetError() != GL_NO_ERROR) return nil;
        Master m;
        Vertex v;
        Shader s = {};
        memcpy(m.data(), master, m.size());
        memcpy(v.data(), vertex, v.size());
        if (shader) {
            memcpy(s.data(), shader, s.size());
            write(s.data(), kGfxShaderAttributeBaseOffset, uint64_t(attributes != nullptr));
        }
        write(m.data(), kGfxDrawShaderOffset, uint64_t(shader != nullptr));
        write(v.data(), kGfxVertexBufferIdentityOffset, uint32_t{1});
        return @{
            @"engine": @{@"master": bytes(m.data(), m.size()), @"vertex": bytes(v.data(), v.size()),
                         @"shader": bytes(s.data(), shader ? s.size() : 0),
                         @"attribute": bytes(attributes, count * kGfxShaderAttributeStride)},
            @"state": @{@"array_buffer": @(name == 0 ? 0 : name == buffer ? 1 : 2),
                        @"attribute_enabled": enabled, @"vertex_usage": @(usage)},
            @"resources": @{@"vertices": bytes(data.data(), data.size())},
        };
    }
};

} // namespace eu4::shadow
#endif
