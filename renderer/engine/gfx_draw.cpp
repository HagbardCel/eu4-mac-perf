// Implementation of the scoped `_GfxDraw` preparation and commit seam.

#include "gfx_draw.hpp"

#include <cstdio>
#include <cstring>
#include <limits>

#include "draw_semantics.h"

namespace eu4::re::gfx {

namespace {

Eu4Status fail(char *reason, std::size_t reason_size, Eu4Status status,
               const char *message) noexcept {
    if (reason != nullptr && reason_size > 0) {
        std::snprintf(reason, reason_size, "%s", message);
    }
    return status;
}

template <typename T>
[[nodiscard]] T load_at(const void *base, std::size_t offset) noexcept {
    T value{};
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof(T));
    return value;
}

[[nodiscard]] bool valid_c_name(const char *name) noexcept {
    if (name == nullptr || name[0] == '\0') return false;
    for (std::size_t i = 0; i < EU4_NAME_CAP; i++) {
        if (name[i] == '\0') return true;
    }
    return false;
}

}  // namespace

Eu4Status gfx_draw_prepare(const void *const *handle, std::int32_t count_arg,
                           std::int32_t first_arg, const GfxDrawInputs *inputs,
                           const GfxRetainedUniforms *retained,
                           GfxDrawScratch *scratch, GfxDrawPrepared *out,
                           char *reason, std::size_t reason_size) noexcept {
    if (out != nullptr) *out = {};
    if (scratch != nullptr) *scratch = {};
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';

    if (out == nullptr || scratch == nullptr || handle == nullptr || inputs == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "missing required gfx_draw_prepare argument");
    }

    const void *master_ptr = *handle;
    if (master_ptr == nullptr || inputs->master == nullptr || master_ptr != inputs->master ||
        inputs->master_size < kGfxDrawMasterMinSize) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "null, short or mismatched engine master view");
    }

    const void *shader_ptr = load_at<const void *>(master_ptr, kGfxDrawShaderOffset);
    if (shader_ptr == nullptr) {
        return EU4_OK;
    }

    if (retained == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "missing retained uniform storage for active shader");
    }
    if (inputs->shader == nullptr || shader_ptr != inputs->shader ||
        inputs->shader_size < kGfxDrawShaderMinSize) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "null, short or mismatched shader view");
    }
    if (inputs->program == nullptr || inputs->program_index == EU4_NO_PROGRAM) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "missing program identity for active shader");
    }
    if (inputs->program->constant_count != 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "program constant blocks are outside the _GfxDraw seam");
    }

    const std::uint32_t shader_h1 = load_at<std::uint32_t>(shader_ptr, kGfxDrawShaderMagic1Offset);
    const std::uint32_t shader_h2 = load_at<std::uint32_t>(shader_ptr, kGfxDrawShaderMagic2Offset);
    if (shader_h1 == 0 || shader_h2 == 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "inactive shader program handle");
    }

    std::int32_t slot_locations[kSlotCount] = {};
    for (std::size_t slot = 0; slot < kSlotCount; slot++) {
        slot_locations[slot] = load_at<std::int32_t>(
            shader_ptr, kGfxDrawShaderSlotLocationsOffset + slot * sizeof(std::int32_t));
        if (slot != 1 && slot_locations[slot] >= 0) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "constant buffer slots outside slot 1 are unsupported");
        }
    }
    if (slot_locations[1] < 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "shader slot 1 uniform location is inactive");
    }
    if (inputs->uniform.location < 0 || slot_locations[1] != inputs->uniform.location) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "mismatched slot 1 uniform location");
    }
    if (!valid_c_name(inputs->uniform.name)) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "invalid uniform binding name");
    }

    if (inputs->layout_count > 0 && inputs->layouts == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "null vertex layout array");
    }
    if (inputs->layout_count != 1) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "only a single slot-0 vertex layout is supported");
    }
    const GfxVertexLayout &layout = inputs->layouts[0];
    if (layout.slot != 0 || layout.divisor != 0 || layout.integer) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "vertex layout outside slot-0 non-instanced float scope");
    }
    if (!valid_c_name(layout.name) || layout.components == 0 || layout.components > 4 ||
        eu4_gfx_gl_type_size(layout.gl_type) == 0 || layout.element_offset < 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "invalid vertex layout attribute fields");
    }

    const void *target_ptr = load_at<const void *>(master_ptr, kGfxDrawTargetOffset);
    if (inputs->target == nullptr || target_ptr != inputs->target ||
        inputs->target_index == EU4_NO_TARGET) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "null or mismatched render target binding");
    }

    const void *vb_ptr = load_at<const void *>(master_ptr, kGfxDrawVertexBuffer0Offset);
    if (inputs->vertex_buffer == nullptr || vb_ptr != inputs->vertex_buffer ||
        inputs->vertex_buffer_index == EU4_NO_BUFFER) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "null or mismatched slot-0 vertex buffer binding");
    }

    const std::uint32_t bound_offset = load_at<std::uint32_t>(master_ptr, kGfxDrawVertexOffset0Offset);
    const std::uint32_t stride = load_at<std::uint32_t>(master_ptr, kGfxDrawVertexStride0Offset);
    constexpr std::uint64_t kInt32Max = static_cast<std::uint64_t>(std::numeric_limits<std::int32_t>::max());
    if (bound_offset > kInt32Max || stride == 0 || stride > kInt32Max) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "vertex buffer offset or stride out of representable range");
    }
    const std::uint64_t total_offset =
        static_cast<std::uint64_t>(bound_offset) + static_cast<std::uint64_t>(layout.element_offset);
    if (total_offset > kInt32Max) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "combined vertex attribute offset overflows int32_t");
    }

    const std::int32_t master_count = load_at<std::int32_t>(master_ptr, kGfxDrawCountOffset);
    const std::int32_t effective_count = count_arg > 0 ? count_arg : master_count;
    if (first_arg < 0 || effective_count < 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "negative effective first or count");
    }

    if (inputs->sampler_count != inputs->texture_binding_count) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "mismatched sampler and texture binding counts");
    }
    if (inputs->sampler_count > 1) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "at most one linked sampler/texture binding is supported");
    }
    if (inputs->sampler_count == 1) {
        if (inputs->samplers == nullptr || inputs->texture_bindings == nullptr) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "null sampler or texture binding pointer");
        }
        if (!valid_c_name(inputs->samplers[0].name) ||
            inputs->samplers[0].unit != inputs->texture_bindings[0].unit) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "invalid or mismatched sampler/texture unit binding");
        }
    }

    // Validate uniform capacity and retained identity before touching scratch.
    const std::uint32_t vec4_count = inputs->uniform.vec4_count;
    if (vec4_count == 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "uniform binding must declare a positive vec4 extent");
    }
    if (vec4_count > kGfxDrawMaxUniformVec4s) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "uniform binding exceeds 9 vec4 capacity");
    }
    const std::size_t req_bytes = static_cast<std::size_t>(vec4_count) * 16u;

    if (retained->initialized &&
        (retained->shader != shader_ptr ||
         retained->program_index != inputs->program_index ||
         retained->byte_count != req_bytes)) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "retained uniform storage belongs to another shader or extent");
    }

    const std::uint8_t cb_dirty = load_at<std::uint8_t>(master_ptr, kDirtyOffset);
    const std::uint8_t vertex_dirty = load_at<std::uint8_t>(master_ptr, kGfxDrawVertexDirtyOffset);

    if (cb_dirty != 0) {
        const std::uint32_t slot_vec4s = load_at<std::uint32_t>(
            master_ptr, kWordCountBase + kSlotStride);
        const void *slot_cb = load_at<const void *>(
            master_ptr, kBufferBase + kSlotStride);
        if (slot_cb == nullptr || inputs->uniform.cb_header == nullptr ||
            slot_cb != inputs->uniform.cb_header ||
            inputs->uniform.cb_header_size < kGfxDrawCbHeaderMinSize) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "null, short or mismatched slot-1 constant buffer header");
        }
        if (slot_vec4s != vec4_count) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "partial or mismatched slot-1 constant buffer upload");
        }
        const std::uint32_t header_dwords = load_at<std::uint32_t>(slot_cb, 0);
        const void *header_payload = load_at<const void *>(slot_cb, 8);
        if (header_payload == nullptr || inputs->uniform.cb_payload == nullptr ||
            header_payload != inputs->uniform.cb_payload ||
            static_cast<std::uint64_t>(header_dwords) * 4u < req_bytes ||
            inputs->uniform.cb_payload_size < req_bytes) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "short or mismatched slot-1 constant buffer payload");
        }
        std::memcpy(scratch->uniform_bytes.data(), header_payload, req_bytes);
    } else {
        if (!retained->initialized || retained->byte_count != req_bytes) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "clean constant buffer draw lacks retained uniform state");
        }
        std::memcpy(scratch->uniform_bytes.data(), retained->bytes.data(), req_bytes);
    }
    scratch->uniform_used_bytes = req_bytes;

    scratch->attribute = {};
    scratch->attribute.location = layout.location;
    std::memcpy(scratch->attribute.name, layout.name, sizeof(scratch->attribute.name));
    scratch->attribute.enabled = true;
    scratch->attribute.normalized = layout.normalized;
    scratch->attribute.integer = false;
    scratch->attribute.components = layout.components;
    scratch->attribute.gl_type = layout.gl_type;
    scratch->attribute.stride = static_cast<std::int32_t>(stride);
    scratch->attribute.offset = static_cast<std::int32_t>(total_offset);
    scratch->attribute.divisor = 0;
    scratch->attribute.buffer_index = inputs->vertex_buffer_index;
    scratch->attribute.constant = false;

    scratch->uniform = {};
    std::memcpy(scratch->uniform.name, inputs->uniform.name, sizeof(scratch->uniform.name));
    scratch->uniform.scalar = EU4_UNIFORM_FLOAT;
    scratch->uniform.rows = 4;
    scratch->uniform.columns = 1;
    scratch->uniform.elements = vec4_count;
    scratch->uniform.data = {scratch->uniform_bytes.data(), req_bytes};

    Eu4DrawOperation draw_op = {};
    draw_op.target = inputs->target_index;
    draw_op.program = inputs->program_index;
    draw_op.draw = {};
    draw_op.draw.mode = load_at<std::uint32_t>(master_ptr, kGfxDrawModeOffset);
    draw_op.draw.first = first_arg;
    draw_op.draw.count = static_cast<std::uint32_t>(effective_count);
    draw_op.draw.indexed = false;
    draw_op.draw.index_type = 0;
    draw_op.draw.index_buffer = EU4_NO_BUFFER;
    draw_op.draw.index_offset = 0;
    draw_op.draw.base_vertex = 0;
    draw_op.draw.instance_count = 1;
    draw_op.state = inputs->state;
    draw_op.attributes = &scratch->attribute;
    draw_op.attribute_count = 1;
    draw_op.uniforms = &scratch->uniform;
    draw_op.uniform_count = 1;
    if (inputs->sampler_count == 1) {
        scratch->sampler = inputs->samplers[0];
        scratch->texture_binding = inputs->texture_bindings[0];
        draw_op.samplers = &scratch->sampler;
        draw_op.sampler_count = 1;
        draw_op.texture_bindings = &scratch->texture_binding;
        draw_op.texture_binding_count = 1;
    } else {
        draw_op.samplers = nullptr;
        draw_op.sampler_count = 0;
        draw_op.texture_bindings = nullptr;
        draw_op.texture_binding_count = 0;
    }

    out->has_operation = true;
    out->operation = {};
    out->operation.kind = EU4_OP_DRAW;
    out->operation.value.draw = draw_op;
    out->master = master_ptr;
    out->shader = shader_ptr;
    out->program_index = inputs->program_index;
    out->clear_cb_dirty = (cb_dirty != 0);
    out->clear_vertex_dirty = (vertex_dirty != 0);
    out->commit_uniform = (cb_dirty != 0);
    out->uniform_byte_count = req_bytes;
    return EU4_OK;
}

void gfx_draw_commit_state(void *const *handle, GfxRetainedUniforms *retained,
                           const GfxDrawPrepared *prepared) noexcept {
    if (prepared == nullptr || !prepared->has_operation || handle == nullptr ||
        *handle == nullptr || *handle != prepared->master) {
        return;
    }
    if (prepared->commit_uniform && retained != nullptr &&
        prepared->uniform_byte_count > 0 &&
        prepared->uniform_byte_count <= kGfxDrawMaxUniformBytes) {
        const Eu4DrawOperation &draw = prepared->operation.value.draw;
        if (draw.uniform_count == 1 && draw.uniforms != nullptr &&
            draw.uniforms[0].data.data != nullptr &&
            draw.uniforms[0].data.size >= prepared->uniform_byte_count) {
            retained->initialized = true;
            retained->shader = prepared->shader;
            retained->program_index = prepared->program_index;
            retained->byte_count = prepared->uniform_byte_count;
            std::memcpy(retained->bytes.data(), draw.uniforms[0].data.data,
                        prepared->uniform_byte_count);
            if (prepared->uniform_byte_count < kGfxDrawMaxUniformBytes) {
                std::memset(retained->bytes.data() + prepared->uniform_byte_count, 0,
                            kGfxDrawMaxUniformBytes - prepared->uniform_byte_count);
            }
        }
    }
    auto *master_bytes = static_cast<std::uint8_t *>(*handle);
    if (prepared->clear_cb_dirty) {
        master_bytes[kDirtyOffset] = 0;
    }
    if (prepared->clear_vertex_dirty) {
        master_bytes[kGfxDrawVertexDirtyOffset] = 0;
    }
}

}  // namespace eu4::re::gfx
