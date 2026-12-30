// Native function replay. The ordered workload supplies the surrounding GL
// state. A paired consumer reads the buffer produced by the live G upload.
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <memory>
#include <sys/socket.h>
#include <unistd.h>
#include <vector>

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include "adapter.h"
#include "adapter_io.h"
#include "capture/gl_observation.h"
#include "capture/gl_shadow_upload.h"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "gl/backend.h"
#include "workload_io.h"
#include "workload_write.h"

extern "C" void eu4_gl_live_update_vertex_buffer(
    void **, const void *, const void *, int32_t, uint32_t, int32_t);
extern "C" void eu4_gl_live_draw_indexed(void **, int32_t, uint64_t, int32_t);

namespace {

using namespace eu4::re::gfx;

constexpr uint32_t kMaxBufferBytes = 256 * 1024;
constexpr uint32_t kMaxExtent = 256;
constexpr size_t kMaxMessage = 512 * 1024;

template<class T, size_t N>
T load(const std::array<uint8_t, N> &bytes, size_t offset) {
    T value;
    memcpy(&value, bytes.data() + offset, sizeof value);
    return value;
}

template<class T, size_t N>
void store(std::array<uint8_t, N> &bytes, size_t offset, T value) {
    memcpy(bytes.data() + offset, &value, sizeof value);
}

NSData *decode(id value) {
    if (![value isKindOfClass:NSString.class]) return nil;
    return [[NSData alloc] initWithBase64EncodedString:value options:0];
}

template<size_t N>
bool read_region(id value, std::array<uint8_t, N> &region) {
    NSData *data = decode(value);
    if (data == nil || data.length != region.size()) return false;
    memcpy(region.data(), data.bytes, region.size());
    return true;
}

NSString *encode(const void *bytes, size_t n) {
    return [[NSData dataWithBytes:bytes length:n] base64EncodedStringWithOptions:0];
}

using IndexedDraw = void (*)(GLenum, GLsizei, GLenum, const void *, GLint);

struct GlFunctionState {
    Eu4Workload workload = {};
    void *context = nullptr;
    void *format = nullptr;
    Eu4GlResources *resources = nullptr;
    const Eu4DrawOperation *draw = nullptr;
    GLuint vertex_name = 0;
    GLuint index_name = 0;
    GLuint program_name = 0;
    GLuint target_name = 0;
    IndexedDraw base_draw = nullptr;
    std::array<uint8_t, kGfxDrawMasterMinSize> master = {};
    std::array<uint8_t, kGfxDrawShaderMinSize> shader = {};
    std::array<uint8_t, kGfxVertexBufferHeaderSize> vertex = {};
    std::array<uint8_t, kGfxShaderAttributeStride> layout = {};
    void *handle = master.data();
    char reason[512] = {};
    bool reference;

    explicit GlFunctionState(bool control) : reference(control) {}
    ~GlFunctionState() {
        if (context != nullptr) {
            gl_release(resources);
            eu4_gl_context_close(context, format);
        }
        eu4_workload_release(&workload);
    }

    bool supported() {
        if (workload.operation_count != 1 || workload.operations[0].kind != EU4_OP_DRAW ||
            workload.target_count != 1 || workload.buffer_count != 2 ||
            workload.program_count != 1 || workload.texture_count != 0) return false;
        const auto &target = workload.targets[0];
        draw = &workload.operations[0].value.draw;
        const auto &call = draw->draw;
        if (target.drawable || target.samples != 1 || target.depth_bits || target.stencil_bits ||
            target.initialization != EU4_ATTACHMENT_CLEAR || target.width > kMaxExtent ||
            target.height > kMaxExtent || draw->attribute_count != 1 ||
            draw->uniform_count != 0 || !call.indexed || call.instance_count != 1 ||
            call.index_type != GL_UNSIGNED_SHORT || call.index_offset != 0 ||
            call.mode != GL_TRIANGLES) return false;
        const auto &attribute = draw->attributes[0];
        return attribute.enabled && attribute.gl_type == GL_FLOAT && !attribute.normalized &&
               attribute.offset == 0 && attribute.stride > 0 &&
               attribute.buffer_index != call.index_buffer &&
               !attribute.integer && attribute.divisor == 0 &&
               workload.buffers[attribute.buffer_index].bytes.size <= kMaxBufferBytes &&
               workload.buffers[call.index_buffer].bytes.size <= kMaxBufferBytes;
    }

    bool initialize(const char *seed, NSDictionary *engine) {
        if (eu4_workload_load(seed, &workload, reason, sizeof reason) != EU4_OK ||
            !supported()) return false;
        if (!read_region(engine[@"master"], master) ||
            !read_region(engine[@"shader"], shader) ||
            !read_region(engine[@"vertex"], vertex) ||
            !read_region(engine[@"attribute"], layout)) return false;
        const auto &attribute = draw->attributes[0];
        // The adapter admits one slot, one attribute and no uniform uploads.
        // Validate every pointer and variable layout operand the live entries
        // can consume before installing relocated pointers in these regions.
        if (load<uint64_t>(master, kGfxDrawShaderOffset) != 1 ||
            load<uint64_t>(master, kGfxDrawVertexBuffer0Offset) != 1 ||
            load<uint64_t>(shader, kGfxShaderAttributeBaseOffset) != 1 ||
            load<uint32_t>(vertex, kGfxVertexBufferIdentityOffset) != 1 ||
            load<uint32_t>(master, kGfxDrawModeOffset) != GL_TRIANGLES ||
            load<int32_t>(master, kGfxDrawVertexStride0Offset) != attribute.stride ||
            load<uint32_t>(master, kGfxDrawVertexOffset0Offset) != 0 ||
            load<uint32_t>(shader, kGfxShaderAttributeCountOffset) != 1 ||
            (load<uint32_t>(shader, kGfxDrawShaderMagic1Offset) != 0 &&
             load<uint32_t>(shader, kGfxDrawShaderMagic2Offset) != 0) ||
            load<uint32_t>(layout, kGfxShaderAttributeLocationOffset) != attribute.location ||
            load<uint32_t>(layout, 0x10) != attribute.components ||
            load<uint32_t>(layout, 0x14) != GL_FLOAT ||
            load<uint32_t>(layout, 0x18) != 0 || load<uint32_t>(layout, 0x1c) != 0 ||
            layout[0x20] != 0 || layout[0x21] != 0 ||
            load<int32_t>(vertex, kGfxVertexBufferStrideOffset) != attribute.stride) {
            snprintf(reason, sizeof reason, "engine bytes disagree with the admitted draw layout");
            return false;
        }
        if (eu4_gl_context_open(&context, &format, reason, sizeof reason) != EU4_OK ||
            CGLSetCurrentContext(static_cast<CGLContextObj>(context)) != kCGLNoError ||
            gl_prepare(&workload, &resources, reason, sizeof reason) != EU4_OK ||
            gl_bind(resources, reason, sizeof reason) != EU4_OK) return false;
        GLint native = 0;
        glGetVertexAttribiv(attribute.location, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &native);
        vertex_name = static_cast<GLuint>(native);
        glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &native);
        index_name = static_cast<GLuint>(native);
        glGetIntegerv(GL_CURRENT_PROGRAM, &native);
        program_name = static_cast<GLuint>(native);
        glGetIntegerv(GL_FRAMEBUFFER_BINDING, &native);
        target_name = static_cast<GLuint>(native);
        base_draw = reinterpret_cast<IndexedDraw>(dlsym(RTLD_DEFAULT, "glDrawElementsBaseVertex"));
        store(master, kGfxDrawShaderOffset, shader.data());
        store(master, kGfxDrawVertexBuffer0Offset, vertex.data());
        store(shader, kGfxShaderAttributeBaseOffset, layout.data());
        store(vertex, kGfxVertexBufferIdentityOffset, vertex_name);
        return vertex_name && index_name && program_name && target_name && glGetError() == GL_NO_ERROR;
    }

    bool update(NSDictionary *input) {
        int32_t count = 0, mode = 0;
        uint32_t offset = 0;
        NSData *bytes = decode(input[@"data"]);
        if (!eu4_io_field(input, @"count", &count) || !eu4_io_field(input, @"mode", &mode) ||
            !eu4_io_field(input, @"offset", &offset) || bytes == nil) return false;
        const auto stride = load<uint32_t>(vertex, kGfxVertexBufferStrideOffset);
        const int32_t effective = count < 1 ? load<int32_t>(vertex, kGfxVertexBufferCountOffset) : count;
        if (effective <= 0 || bytes.length != uint64_t(effective) * stride ||
            bytes.length > kMaxBufferBytes) return false;
        if (mode != 0) {
            GLint previous = 0, extent = 0;
            glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous);
            glBindBuffer(GL_ARRAY_BUFFER, vertex_name);
            glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &extent);
            glBindBuffer(GL_ARRAY_BUFFER, previous);
            if (extent < 0 || offset + uint64_t(bytes.length) > static_cast<uint32_t>(extent))
                return false;
        }
        if (reference) {
            glBindBuffer(GL_ARRAY_BUFFER, vertex_name);
            if (mode == 0) glBufferData(GL_ARRAY_BUFFER, bytes.length, bytes.bytes, GL_STATIC_DRAW);
            else glBufferSubData(GL_ARRAY_BUFFER, offset, bytes.length, bytes.bytes);
            glDisableVertexAttribArray(draw->attributes[0].location);
            master[kGfxDrawVertexDirtyOffset] = 1;
        } else {
            eu4_gl_live_update_vertex_buffer(&handle, vertex.data(), bytes.bytes, count, offset, mode);
        }
        return true;
    }

    bool draw_indexed(NSDictionary *input) {
        int32_t count = 0, base = 0;
        if (!eu4_io_field(input, @"count", &count) || !eu4_io_field(input, @"base_vertex", &base) ||
            (base != 0 && base_draw == nullptr)) return false;
        int32_t effective = count < 1 ? load<int32_t>(master, kGfxDrawIndexCountOffset) : count;
        const auto &index_data = workload.buffers[draw->draw.index_buffer].bytes;
        if (effective <= 0 || uint64_t(effective) * sizeof(uint16_t) > index_data.size) return false;
        GLint previous = 0, extent = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous);
        glBindBuffer(GL_ARRAY_BUFFER, vertex_name);
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &extent);
        glBindBuffer(GL_ARRAY_BUFFER, previous);
        const auto &attribute = draw->attributes[0];
        for (int32_t i = 0; i < effective; ++i) {
            uint16_t index;
            memcpy(&index, index_data.data + i * sizeof index, sizeof index);
            const int64_t vertex_index = int64_t(base) + index;
            if (vertex_index < 0 || vertex_index * attribute.stride +
                int64_t(attribute.components) * int64_t(sizeof(float)) > extent)
                return false;
        }
        if (!reference) {
            eu4_gl_live_draw_indexed(&handle, count, 0, base);
            return true;
        }
        if (master[kGfxDrawVertexDirtyOffset]) {
            glBindBuffer(GL_ARRAY_BUFFER, vertex_name);
            glVertexAttribPointer(attribute.location, attribute.components, GL_FLOAT,
                                  GL_FALSE, attribute.stride, nullptr);
            glVertexAttribDivisorARB(attribute.location, 0);
            glEnableVertexAttribArray(attribute.location);
            master[kGfxDrawVertexDirtyOffset] = 0;
        }
        if (base == 0) glDrawElements(GL_TRIANGLES, effective, GL_UNSIGNED_SHORT, nullptr);
        else base_draw(GL_TRIANGLES, effective, GL_UNSIGNED_SHORT, nullptr, base);
        master[kDirtyOffset] = 0;
        return true;
    }

    NSDictionary *observe() {
        if (handle != master.data() ||
            load<const void *>(master, kGfxDrawShaderOffset) != shader.data() ||
            load<const void *>(master, kGfxDrawVertexBuffer0Offset) != vertex.data() ||
            load<const void *>(shader, kGfxShaderAttributeBaseOffset) != layout.data() ||
            load<GLuint>(vertex, kGfxVertexBufferIdentityOffset) != vertex_name) return nil;
        auto normalized_master = master;
        auto normalized_shader = shader;
        auto normalized_vertex = vertex;
        store(normalized_master, kGfxDrawShaderOffset, uint64_t{1});
        store(normalized_master, kGfxDrawVertexBuffer0Offset, uint64_t{1});
        store(normalized_shader, kGfxShaderAttributeBaseOffset, uint64_t{1});
        store(normalized_vertex, kGfxVertexBufferIdentityOffset, uint32_t{1});
        Eu4State raster = {};
        if (eu4_gl_observe_raster_state(&raster, reason, sizeof reason) != EU4_OK) return nil;
        GLint array = 0, element = 0, program = 0, target = 0, read_target = 0;
        GLint enabled = 0, extent = 0, usage = 0, index_usage = 0, read_buffer = 0;
        GLint attr_buffer = 0, components = 0, stride = 0, type = 0, normalized = 0, divisor = 0;
        void *offset = nullptr;
        const auto location = draw->attributes[0].location;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &array);
        glGetIntegerv(GL_ELEMENT_ARRAY_BUFFER_BINDING, &element);
        glGetIntegerv(GL_CURRENT_PROGRAM, &program);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &target);
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read_target);
        glGetIntegerv(GL_READ_BUFFER, &read_buffer);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &enabled);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &attr_buffer);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_SIZE, &components);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &stride);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_TYPE, &type);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &normalized);
        glGetVertexAttribiv(location, GL_VERTEX_ATTRIB_ARRAY_DIVISOR_ARB, &divisor);
        glGetVertexAttribPointerv(location, GL_VERTEX_ATTRIB_ARRAY_POINTER, &offset);
        if ((array != 0 && static_cast<GLuint>(array) != vertex_name) ||
            (element != 0 && static_cast<GLuint>(element) != index_name) ||
            (program != 0 && static_cast<GLuint>(program) != program_name) ||
            (target != 0 && static_cast<GLuint>(target) != target_name) ||
            target != read_target ||
            (attr_buffer != 0 && static_cast<GLuint>(attr_buffer) != vertex_name)) return nil;
        glBindBuffer(GL_ARRAY_BUFFER, vertex_name);
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &extent);
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_USAGE, &usage);
        if (extent <= 0 || static_cast<uint32_t>(extent) > kMaxBufferBytes) return nil;
        std::vector<uint8_t> vertex_bytes(static_cast<size_t>(extent));
        glGetBufferSubData(GL_ARRAY_BUFFER, 0, extent, vertex_bytes.data());
        glBindBuffer(GL_ARRAY_BUFFER, static_cast<GLuint>(array));
        GLint index_extent = 0;
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, index_name);
        glGetBufferParameteriv(GL_ELEMENT_ARRAY_BUFFER, GL_BUFFER_SIZE, &index_extent);
        glGetBufferParameteriv(GL_ELEMENT_ARRAY_BUFFER, GL_BUFFER_USAGE, &index_usage);
        const auto &indices = workload.buffers[draw->draw.index_buffer].bytes;
        if (index_extent <= 0 || static_cast<size_t>(index_extent) != indices.size) return nil;
        std::vector<uint8_t> index_bytes(static_cast<size_t>(index_extent));
        glGetBufferSubData(GL_ELEMENT_ARRAY_BUFFER, 0, index_extent, index_bytes.data());
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, static_cast<GLuint>(element));
        const auto &definition = workload.targets[draw->target];
        std::vector<uint8_t> pixels(size_t(definition.width) * definition.height * 4);
        if (glGetError() != GL_NO_ERROR ||
            gl_read_target(resources, draw->target, pixels.data(), reason, sizeof reason) != EU4_OK)
            return nil;
        glBindFramebuffer(GL_FRAMEBUFFER, static_cast<GLuint>(target));
        glReadBuffer(static_cast<GLenum>(read_buffer));
        return @{
            @"engine": @{@"master": encode(normalized_master.data(), normalized_master.size()),
                         @"shader": encode(normalized_shader.data(), normalized_shader.size()),
                         @"vertex": encode(normalized_vertex.data(), normalized_vertex.size()),
                         @"attribute": encode(layout.data(), layout.size())},
            @"state": @{@"array_buffer": @(array != 0), @"index_buffer": @(element != 0),
                        @"program": @(program != 0), @"target": @(target != 0),
                        @"attribute_enabled": @(enabled != 0), @"attribute_buffer": @(attr_buffer != 0),
                        @"attribute_components": @(components), @"attribute_stride": @(stride),
                        @"attribute_type": @(type), @"attribute_normalized": @(normalized != 0),
                        @"attribute_divisor": @(divisor),
                        @"attribute_offset": @(reinterpret_cast<uintptr_t>(offset)),
                        @"vertex_usage": @(usage), @"index_usage": @(index_usage),
                        @"raster": raster_state(&raster)},
            @"resources": @{@"vertices": encode(vertex_bytes.data(), vertex_bytes.size()),
                            @"indices": encode(index_bytes.data(), index_bytes.size()),
                            @"color_bgra": encode(pixels.data(), pixels.size())},
        };
    }
};

struct GlUploadReplay {
    eu4::shadow::UploadState view;
    eu4::shadow::Master master = {};
    eu4::shadow::Shader shader = {};
    eu4::shadow::Vertex vertex = {};
    std::vector<uint8_t> attributes;
    void *handle = master.data();
    void *context = nullptr, *format = nullptr;

    ~GlUploadReplay() {
        if (context) eu4_gl_context_close(context, format);
    }

    bool initialize(NSDictionary *input) {
        NSDictionary *engine = input[@"engine"], *state = input[@"state"];
        NSData *data = decode(input[@"resources"][@"vertices"]);
        NSData *header = decode(engine[@"shader"]), *layout = decode(engine[@"attribute"]);
        NSArray *enabled = eu4_io_array(state, @"attribute_enabled");
        uint32_t binding = 0, usage = 0;
        if (!read_region(engine[@"master"], master) || !read_region(engine[@"vertex"], vertex) ||
            !data.length || data.length > eu4::shadow::upload_limit || !header || !layout ||
            (header.length && header.length != shader.size()) ||
            layout.length % kGfxShaderAttributeStride || layout.length > 16 * kGfxShaderAttributeStride ||
            !enabled || enabled.count != layout.length / kGfxShaderAttributeStride ||
            !eu4_io_field(state, @"array_buffer", &binding) || binding > 2 ||
            !eu4_io_field(state, @"vertex_usage", &usage)) return false;
        if (header.length) memcpy(shader.data(), header.bytes, shader.size());
        attributes.resize(layout.length ? layout.length : 1);
        if (layout.length) memcpy(attributes.data(), layout.bytes, layout.length);
        view.handle = &handle;
        view.master = master.data();
        view.vertex = vertex.data();
        view.shader = header.length ? shader.data() : nullptr;
        view.attributes = view.shader && load<uint64_t>(shader, kGfxShaderAttributeBaseOffset)
            ? attributes.data() : nullptr;
        view.count = static_cast<int32_t>(enabled.count);
        if (load<uint64_t>(master, kGfxDrawShaderOffset) != uint64_t(view.shader != nullptr) ||
            (view.count && !view.attributes) ||
            load<int32_t>(shader, kGfxShaderAttributeCountOffset) != view.count ||
            load<uint32_t>(vertex, kGfxVertexBufferIdentityOffset) != 1) return false;
        store(master, kGfxDrawShaderOffset, view.shader);
        store(shader, kGfxShaderAttributeBaseOffset, view.attributes);
        char reason[128];
        if (eu4_gl_context_open(&context, &format, reason, sizeof reason) != EU4_OK ||
            CGLSetCurrentContext(static_cast<CGLContextObj>(context)) != kCGLNoError) return false;
        glGenBuffers(1, &view.buffer);
        glBindBuffer(GL_ARRAY_BUFFER, view.buffer);
        glBufferData(GL_ARRAY_BUFFER, data.length, data.bytes, usage);
        store(vertex, kGfxVertexBufferIdentityOffset, view.buffer);
        if (binding == 2) glGenBuffers(1, &view.other);
        glBindBuffer(GL_ARRAY_BUFFER, binding == 1 ? view.buffer : view.other);
        GLint maximum = 0;
        glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &maximum);
        for (int32_t i = 0; i < view.count; ++i) {
            bool value = false;
            const auto location = eu4::shadow::read<GLuint>(view.attributes,
                i * kGfxShaderAttributeStride + kGfxShaderAttributeLocationOffset);
            if (!eu4_io_decode(enabled[i], &value) || location >= static_cast<uint32_t>(maximum))
                return false;
            if (value) glEnableVertexAttribArray(location);
        }
        return glGetError() == GL_NO_ERROR;
    }

    bool update(NSDictionary *input) {
        int32_t count = 0, mode = 0;
        uint32_t offset = 0;
        NSData *data = decode(input[@"data"]);
        if (!eu4_io_field(input, @"count", &count) || !eu4_io_field(input, @"mode", &mode) ||
            !eu4_io_field(input, @"offset", &offset) || data == nil) return false;
        const int32_t effective = count < 1 ? load<int32_t>(vertex, kGfxVertexBufferCountOffset) : count;
        const int32_t stride = load<int32_t>(vertex, kGfxVertexBufferStrideOffset);
        if (stride <= 0 || effective <= 0 || data.length != uint64_t(effective) * stride ||
            data.length > eu4::shadow::upload_limit) return false;
        if (mode != 0) {
            GLint previous = 0, size = 0;
            glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous);
            glBindBuffer(GL_ARRAY_BUFFER, view.buffer);
            glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &size);
            glBindBuffer(GL_ARRAY_BUFFER, previous);
            if (size < 0 || uint64_t(offset) + data.length > static_cast<uint32_t>(size)) return false;
        }
        eu4_gl_live_update_vertex_buffer(&handle, vertex.data(), data.bytes, count, offset, mode);
        return true;
    }
};

NSDictionary *observe_draw(const GlUploadReplay &upload, NSDictionary *input,
                           char *reason, size_t capacity) {
    NSString *prefix = input[@"prefix"];
    NSString *output = input[@"output"];
    uint32_t index = 0;
    int32_t attribute = -2;
    bool skip = false;
    if (![prefix isKindOfClass:NSString.class] || !prefix.UTF8String ||
        ![output isKindOfClass:NSString.class] || !output.UTF8String ||
        !eu4_io_field(input, @"operation", &index) ||
        !eu4_io_field(input, @"attribute", &attribute) ||
        !eu4_io_field(input, @"skip", &skip) || attribute < -1) return nil;
    Eu4Workload workload = {};
    if (eu4_workload_load(prefix.UTF8String, &workload, reason, capacity) != EU4_OK)
        return nil;
    auto release = std::unique_ptr<Eu4Workload, decltype(&eu4_workload_release)>(
        &workload, eu4_workload_release);
    if (index >= workload.operation_count || index + 1 != workload.operation_count ||
        workload.operations[index].kind != EU4_OP_DRAW) return nil;
    const Eu4DrawOperation &draw = workload.operations[index].value.draw;
    if (draw.target != workload.output_target) return nil;
    uint32_t buffer = EU4_NO_BUFFER;
    if (attribute == -1 && draw.draw.indexed) buffer = draw.draw.index_buffer;
    for (size_t i = 0; attribute >= 0 && i < draw.attribute_count; ++i) {
        const Eu4Attribute &item = draw.attributes[i];
        if (item.enabled && item.location == static_cast<uint32_t>(attribute)) {
            buffer = item.buffer_index;
            break;
        }
    }
    if (buffer >= workload.buffer_count) return nil;
    for (size_t i = 0; i < index; ++i)
        if (workload.operations[i].kind == EU4_OP_FRAME) return nil;
    // The slice has no swap. An equivalent offscreen attachment retains the
    // captured sample count and storage formats inside the independent CGL context.
    for (size_t i = 0; i < workload.target_count; ++i) workload.targets[i].drawable = false;
    const Eu4Target &target = workload.targets[draw.target];
    std::vector<uint8_t> pixels(size_t(target.height) * target.width * 4);
    GLint max_attributes = 0;
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &max_attributes);
    for (GLint i = 0; i < max_attributes; ++i) glDisableVertexAttribArray(i);
    Eu4GlResources *prepared = nullptr;
    if (gl_prepare_with_buffer(&workload, buffer, upload.view.buffer,
                               &prepared, reason, capacity) != EU4_OK) return nil;
    auto resources = std::unique_ptr<Eu4GlResources, decltype(&gl_release)>(prepared, gl_release);
    for (size_t i = 0; i < index; ++i)
        if (gl_execute_operation(prepared, i, reason, capacity) != EU4_OK) return nil;
    char before[65], after[65];
    if (gl_read_target(prepared, draw.target, pixels.data(), reason, capacity) != EU4_OK ||
        !eu4_sha256_bytes(pixels.data(), pixels.size(), before) ||
        write_named(output.UTF8String, "before.bgra", pixels.data(), pixels.size(),
                    reason, capacity) != EU4_OK) return nil;
    if ((!skip && gl_execute_operation(prepared, index, reason, capacity) != EU4_OK) ||
        gl_read_target(prepared, draw.target, pixels.data(), reason, capacity) != EU4_OK ||
        !eu4_sha256_bytes(pixels.data(), pixels.size(), after) ||
        write_named(output.UTF8String, "after.bgra", pixels.data(), pixels.size(),
                    reason, capacity) != EU4_OK) return nil;
    return @{@"before": @(before), @"after": @(after), @"bytes": @(pixels.size())};
}

using Channel = std::unique_ptr<FILE, decltype(&fclose)>;

bool send(FILE *out, NSDictionary *object) {
    NSData *json = [NSJSONSerialization dataWithJSONObject:object options:0 error:nullptr];
    return json != nil && fwrite(json.bytes, 1, json.length, out) == json.length &&
           fputc('\n', out) != EOF && fflush(out) == 0;
}

} // namespace

int eu4_function_shadow(int channel, const char *seed, bool reference) {
    // Both ends are operator-owned. A closed peer releases this worker rather
    // than interrupting the source process with a signal.
    const int enabled = 1;
    if (setsockopt(channel, SOL_SOCKET, SO_NOSIGPIPE, &enabled, sizeof enabled) != 0) return 4;
    Channel in(fdopen(dup(channel), "r"), fclose);
    Channel out(fdopen(channel, "w"), fclose);
    if (!in || !out) return 4;
    @autoreleasepool {
        GlFunctionState state(reference);
        GlUploadReplay upload;
        const bool upload_only = strcmp(seed, "-") == 0;
        if (upload_only && reference) return 2;
        std::vector<char> row(upload_only ? 1024 * 1024 : kMaxMessage);
        uint32_t sequence = 0;
        while (fgets(row.data(), static_cast<int>(row.size()), in.get())) {
            @autoreleasepool {
                const size_t size = strlen(row.data());
                NSData *json = [NSData dataWithBytes:row.data() length:size];
                id input = (size > 0 && row[size - 1] == '\n')
                    ? [NSJSONSerialization JSONObjectWithData:json options:0 error:nullptr] : nil;
                uint32_t index = 0;
                if (![input isKindOfClass:NSDictionary.class] ||
                    !eu4_io_field(input, @"sequence", &index) || index != sequence)
                    return send(out.get(), @{@"status": @"unsupported", @"reason": @"invalid call order"})
                        ? 3 : 4;
                id call = input[@"call"];
                if (upload_only && sequence == 2 && [call isEqual:@"draw"]) {
                    NSDictionary *observed = observe_draw(upload, input, state.reason, sizeof state.reason);
                    if (!observed)
                        return send(out.get(), @{@"status": @"unsupported",
                            @"reason": state.reason[0] ? @(state.reason) : @"draw outside the shadow domain"})
                            ? 3 : 4;
                    if (!send(out.get(), @{@"status": @"observed", @"sequence": @(sequence),
                                           @"observation": observed})) return 4;
                    ++sequence;
                    continue;
                }
                bool ok = false;
                if (upload_only) {
                    if (sequence == 0)
                        ok = [call isEqual:@"begin"] && [input[@"upload"] isKindOfClass:NSDictionary.class] &&
                             upload.initialize(input[@"upload"]);
                    else
                        ok = [call isEqual:@"_GfxUpdateVertexBuffer"] && upload.update(input);
                } else if (sequence == 0) {
                    ok = [call isEqual:@"begin"] && [input[@"engine"] isKindOfClass:NSDictionary.class] &&
                         state.initialize(seed, input[@"engine"]);
                } else if ([call isEqual:@"_GfxUpdateVertexBuffer"]) {
                    ok = state.update(input);
                } else if ([call isEqual:@"_GfxDrawIndexed"]) {
                    ok = state.draw_indexed(input);
                } else {
                    ok = [call isEqual:@"_GfxPresent"];
                }
                if (!ok) {
                    NSString *reason = state.reason[0] ? @(state.reason) : @"call or seed outside the shadow domain";
                    return send(out.get(), @{@"status": @"unsupported", @"reason": reason}) ? 3 : 4;
                }
                NSDictionary *observed = upload_only ? upload.view.observe() : state.observe();
                if (observed == nil) {
                    NSString *reason = state.reason[0] ? @(state.reason) : @"native state observation failed";
                    return send(out.get(), @{@"status": @"incomparable", @"reason": reason}) ? 3 : 4;
                }
                if (!send(out.get(), @{@"status": @"observed", @"sequence": @(sequence),
                                       @"observation": observed})) return 4;
                ++sequence;
            }
        }
        return feof(in.get()) ? 0 : 4;
    }
}
