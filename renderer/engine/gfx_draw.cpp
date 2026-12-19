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
    if (reason != nullptr && reason_size > 0) std::snprintf(reason, reason_size, "%s", message);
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
                           const GfxRetainedUniforms *retained, GfxDrawScratch *scratch,
                           GfxDrawPrepared *out, char *reason, std::size_t reason_size) noexcept {
    if (out != nullptr) *out = {};
    if (scratch != nullptr) *scratch = {};
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';
    if (out == nullptr || scratch == nullptr || handle == nullptr || inputs == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "missing required prepare argument");
    }

    const void *master = *handle;
    if (master == nullptr || inputs->master == nullptr || master != inputs->master ||
        inputs->master_size < kGfxDrawMasterMinSize) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null, short or mismatched master view");
    }

    const void *shader = load_at<const void *>(master, kGfxDrawShaderOffset);
    if (shader == nullptr) return EU4_OK;

    if (retained == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "missing retained uniform storage");
    }
    if (inputs->shader == nullptr || shader != inputs->shader ||
        inputs->shader_size < kGfxDrawShaderMinSize) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null, short or mismatched shader view");
    }
    if (inputs->program == nullptr || inputs->program_index == EU4_NO_PROGRAM) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "missing program identity");
    }
    if (inputs->program->constant_count != 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "program constant blocks are unsupported");
    }
    if (load_at<std::uint32_t>(shader, kGfxDrawShaderMagic1Offset) == 0 ||
        load_at<std::uint32_t>(shader, kGfxDrawShaderMagic2Offset) == 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "inactive shader program handle");
    }

    std::int32_t active_loc = -1;
    std::uint32_t active_slot = 0;
    std::size_t active_slots = 0;
    for (std::size_t s = 0; s < kSlotCount; s++) {
        const auto loc = load_at<std::int32_t>(shader, kGfxDrawShaderSlotLocationsOffset + s * 4u);
        if (loc < 0) continue;
        active_slots++;
        active_slot = static_cast<std::uint32_t>(s);
        active_loc = loc;
    }
    if (active_slots == 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "no active uniform slot");
    }
    if (active_slots != 1) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "extra constant-buffer slot active");
    }
    if (inputs->uniform.slot >= kSlotCount || active_slot != inputs->uniform.slot) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "mismatched active uniform slot");
    }
    if (inputs->uniform.location < 0 || active_loc != inputs->uniform.location) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "mismatched active uniform location");
    }

    if (inputs->layout_count > 0 && inputs->layouts == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null vertex layout array");
    }
    if (inputs->layout_count == 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "requires a slot-0 vertex layout");
    }
    if (inputs->layout_count > kGfxDrawMaxAttributes) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "too many vertex layout attributes");
    }
    const void *target = load_at<const void *>(master, kGfxDrawTargetOffset);
    /* A null engine target pointer resolves to the adapter's default back buffer;
       both the master and caller view must agree on that default. */
    if (target != inputs->target || inputs->target_index == EU4_NO_TARGET) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null or mismatched render target binding");
    }
    const void *vb = load_at<const void *>(master, kGfxDrawVertexBuffer0Offset);
    if (inputs->vertex_buffer == nullptr || vb != inputs->vertex_buffer ||
        inputs->vertex_buffer_index == EU4_NO_BUFFER) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null or mismatched slot-0 vertex buffer");
    }

    const auto bound_off = load_at<std::uint32_t>(master, kGfxDrawVertexOffset0Offset);
    const auto stride = load_at<std::uint32_t>(master, kGfxDrawVertexStride0Offset);
    constexpr auto kIntMax = static_cast<std::uint64_t>(std::numeric_limits<std::int32_t>::max());
    if (bound_off > kIntMax || stride == 0 || stride > kIntMax) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "vertex offset or stride out of range");
    }
    std::uint32_t seen_locations = 0;
    for (std::size_t i = 0; i < inputs->layout_count; i++) {
        const GfxVertexLayout &layout = inputs->layouts[i];
        if (layout.slot != 0 || layout.divisor != 0 || layout.integer) {
            return fail(reason, reason_size, EU4_UNSUPPORTED, "unsupported vertex layout mode");
        }
        if (!valid_c_name(layout.name) || layout.components == 0 || layout.components > 4 ||
            eu4_gfx_gl_type_size(layout.gl_type) == 0 || layout.element_offset < 0) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "invalid vertex layout attribute fields");
        }
        if (layout.location >= 32u) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "vertex layout attribute location out of range");
        }
        const std::uint32_t bit = 1u << layout.location;
        if ((seen_locations & bit) != 0) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "duplicate vertex layout attribute location");
        }
        seen_locations |= bit;
        const std::uint64_t total_off = static_cast<std::uint64_t>(bound_off) +
                                        static_cast<std::uint64_t>(layout.element_offset);
        if (total_off > kIntMax) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "vertex attribute offset out of range");
        }
    }

    const std::int32_t master_count = load_at<std::int32_t>(master, kGfxDrawCountOffset);
    const std::int32_t eff_count = count_arg > 0 ? count_arg : master_count;
    if (first_arg < 0 || eff_count < 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "negative effective first or count");
    }

    if (inputs->sampler_count != inputs->texture_binding_count) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "mismatched sampler/texture counts");
    }
    if (inputs->sampler_count > 1) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "multiple texture bindings unsupported");
    }
    if (inputs->sampler_count == 1) {
        if (inputs->samplers == nullptr || inputs->texture_bindings == nullptr ||
            !valid_c_name(inputs->samplers[0].name) ||
            inputs->samplers[0].unit != inputs->texture_bindings[0].unit) {
            return fail(reason, reason_size, EU4_INVALID_INPUT, "invalid or mismatched texture binding");
        }
    }

    const std::uint32_t vec4s = inputs->uniform.vec4_count;
    if (vec4s == 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "uniform extent must be positive");
    }
    if (vec4s > kGfxDrawMaxUniformVec4s) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "uniform exceeds 9 vec4 capacity");
    }
    const std::size_t req_bytes = static_cast<std::size_t>(vec4s) * 16u;
    if (retained->initialized &&
        (retained->shader != shader || retained->program_index != inputs->program_index ||
         retained->byte_count != req_bytes)) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "retained uniform belongs to another program");
    }

    const std::uint8_t cb_dirty = load_at<std::uint8_t>(master, kDirtyOffset);
    const std::uint8_t vb_dirty = load_at<std::uint8_t>(master, kGfxDrawVertexDirtyOffset);
    if (cb_dirty != 0) {
        const std::size_t slot_word_offset = kWordCountBase +
            static_cast<std::size_t>(inputs->uniform.slot) * kSlotStride;
        const std::size_t slot_buffer_offset = kBufferBase +
            static_cast<std::size_t>(inputs->uniform.slot) * kSlotStride;
        const auto slot_vec4s = load_at<std::uint32_t>(master, slot_word_offset);
        const void *slot_cb = load_at<const void *>(master, slot_buffer_offset);
        if (slot_cb == nullptr || inputs->uniform.cb_header == nullptr ||
            slot_cb != inputs->uniform.cb_header ||
            inputs->uniform.cb_header_size < kGfxDrawCbHeaderMinSize) {
            return fail(reason, reason_size, EU4_INVALID_INPUT, "invalid or mismatched CB header");
        }
        if (slot_vec4s != vec4s) {
            return fail(reason, reason_size, EU4_UNSUPPORTED, "partial constant upload");
        }
        const auto dwords = load_at<std::uint32_t>(slot_cb, 0);
        const void *payload = load_at<const void *>(slot_cb, 8);
        if (payload == nullptr || inputs->uniform.cb_payload == nullptr ||
            payload != inputs->uniform.cb_payload ||
            static_cast<std::uint64_t>(dwords) * 4u < req_bytes ||
            inputs->uniform.cb_payload_size < req_bytes) {
            return fail(reason, reason_size, EU4_INVALID_INPUT, "short or mismatched CB payload");
        }
        std::memcpy(scratch->uniform_bytes.data(), payload, req_bytes);
    } else {
        if (!retained->initialized || retained->byte_count != req_bytes) {
            return fail(reason, reason_size, EU4_UNSUPPORTED, "clean draw lacks retained uniform");
        }
        std::memcpy(scratch->uniform_bytes.data(), retained->bytes.data(), req_bytes);
    }
    scratch->uniform_used_bytes = req_bytes;

    for (std::size_t i = 0; i < inputs->layout_count; i++) {
        const GfxVertexLayout &layout = inputs->layouts[i];
        const std::uint64_t total_off = static_cast<std::uint64_t>(bound_off) +
                                        static_cast<std::uint64_t>(layout.element_offset);
        scratch->attributes[i] = {.location = layout.location, .enabled = true,
                                  .normalized = layout.normalized,
                                  .components = layout.components,
                                  .gl_type = layout.gl_type,
                                  .stride = static_cast<std::int32_t>(stride),
                                  .offset = static_cast<std::int32_t>(total_off),
                                  .buffer_index = inputs->vertex_buffer_index};
        std::memcpy(scratch->attributes[i].name, layout.name,
                    sizeof(scratch->attributes[i].name));
    }

    scratch->uniform = {.scalar = EU4_UNIFORM_FLOAT, .rows = 4, .columns = 1,
                        .elements = vec4s,
                        .data = {scratch->uniform_bytes.data(), req_bytes}};
    std::snprintf(scratch->uniform.name, sizeof(scratch->uniform.name),
                  "UNIFORM%u[0]", inputs->uniform.slot);

    Eu4DrawOperation draw_op = {};
    draw_op.target = inputs->target_index;
    draw_op.program = inputs->program_index;
    draw_op.draw = {.mode = load_at<std::uint32_t>(master, kGfxDrawModeOffset),
                    .first = first_arg, .count = static_cast<std::uint32_t>(eff_count),
                    .index_buffer = EU4_NO_BUFFER, .instance_count = 1};
    draw_op.state = inputs->state;
    draw_op.attributes = scratch->attributes.data();
    draw_op.attribute_count = inputs->layout_count;
    draw_op.uniforms = &scratch->uniform;
    draw_op.uniform_count = 1;
    if (inputs->sampler_count == 1) {
        scratch->sampler = inputs->samplers[0];
        scratch->texture_binding = inputs->texture_bindings[0];
        draw_op.samplers = &scratch->sampler;
        draw_op.sampler_count = 1;
        draw_op.texture_bindings = &scratch->texture_binding;
        draw_op.texture_binding_count = 1;
    }

    out->has_operation = true;
    out->operation = {.kind = EU4_OP_DRAW, .value = {.draw = draw_op}};
    out->master = master;
    out->shader = shader;
    out->program_index = inputs->program_index;
    out->clear_cb_dirty = (cb_dirty != 0);
    out->clear_vertex_dirty = (vb_dirty != 0);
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
    if (prepared->commit_uniform) {
        const Eu4DrawOperation &draw = prepared->operation.value.draw;
        if (retained == nullptr || prepared->uniform_byte_count == 0 ||
            prepared->uniform_byte_count > kGfxDrawMaxUniformBytes ||
            draw.uniform_count != 1 || draw.uniforms == nullptr ||
            draw.uniforms[0].data.data == nullptr ||
            draw.uniforms[0].data.size < prepared->uniform_byte_count) {
            return;
        }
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
    auto *master_bytes = static_cast<std::uint8_t *>(*handle);
    if (prepared->clear_cb_dirty) master_bytes[kDirtyOffset] = 0;
    if (prepared->clear_vertex_dirty) master_bytes[kGfxDrawVertexDirtyOffset] = 0;
}

}  // namespace eu4::re::gfx
