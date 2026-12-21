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

    const GfxUniformBinding legacy_uniform = inputs->uniform;
    const GfxUniformBinding *bindings = inputs->uniform_bindings;
    std::size_t binding_count = inputs->uniform_binding_count;
    if (bindings == nullptr) {
        bindings = &legacy_uniform;
        binding_count = 1;
    } else if (binding_count == 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "empty uniform binding array");
    }
    std::array<const GfxUniformBinding *, kGfxDrawMaxUniformSlots> active_bindings = {};
    std::array<std::uint32_t, kGfxDrawMaxUniformSlots> active_slot_ids = {};
    std::size_t active_slots = 0;
    for (std::size_t s = 0; s < kSlotCount; s++) {
        const auto loc = load_at<std::int32_t>(shader, kGfxDrawShaderSlotLocationsOffset + s * 4u);
        if (loc < 0) continue;
        const GfxUniformBinding *found = nullptr;
        for (std::size_t b = 0; b < binding_count; b++) {
            if (bindings[b].slot != s) continue;
            if (found != nullptr) {
                return fail(reason, reason_size, EU4_INVALID_INPUT,
                            "duplicate uniform binding for an active slot");
            }
            found = &bindings[b];
        }
        if (found == nullptr) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "missing uniform binding for an active shader slot");
        }
        if (found->location < 0 || found->location != loc) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "mismatched active uniform location");
        }
        active_bindings[active_slots] = found;
        active_slot_ids[active_slots] = static_cast<std::uint32_t>(s);
        active_slots++;
    }
    if (active_slots == 0) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "no active uniform slot");
    }
    for (std::size_t b = 0; b < binding_count; b++) {
        if (bindings[b].slot >= kSlotCount ||
            load_at<std::int32_t>(shader, kGfxDrawShaderSlotLocationsOffset +
                                               bindings[b].slot * 4u) < 0) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "uniform binding names an inactive shader slot");
        }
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
    GfxVertexStreamBinding legacy_streams[kGfxDrawMaxVertexSlots] = {};
    const GfxVertexStreamBinding *streams = inputs->vertex_streams;
    if (streams == nullptr) {
        legacy_streams[0] = {.buffer = inputs->vertex_buffer,
                             .buffer_index = inputs->vertex_buffer_index};
        streams = legacy_streams;
    }
    constexpr auto kIntMax = static_cast<std::uint64_t>(std::numeric_limits<std::int32_t>::max());
    std::uint32_t seen_locations = 0;
    for (std::size_t i = 0; i < inputs->layout_count; i++) {
        const GfxVertexLayout &layout = inputs->layouts[i];
        if (layout.divisor != 0 || layout.integer) {
            return fail(reason, reason_size, EU4_UNSUPPORTED, "unsupported vertex layout mode");
        }
        if (layout.slot >= kGfxDrawMaxVertexSlots) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "unsupported vertex layout slot");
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
        const GfxVertexStreamBinding &stream = streams[layout.slot];
        const void *vb = load_at<const void *>(
            master, kGfxDrawVertexBuffer0Offset + static_cast<std::size_t>(layout.slot) * 8u);
        if (layout.slot == 0) {
            if (stream.buffer == nullptr || vb != stream.buffer ||
                stream.buffer_index == EU4_NO_BUFFER) {
                return fail(reason, reason_size, EU4_INVALID_INPUT,
                            "null or mismatched slot-0 vertex buffer");
            }
        } else if (stream.buffer == nullptr || vb != stream.buffer ||
                   stream.buffer_index == EU4_NO_BUFFER) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "vertex layout slot has no admitted vertex stream");
        }
        const auto bound_off = load_at<std::uint32_t>(
            master, kGfxDrawVertexOffset0Offset + static_cast<std::size_t>(layout.slot) * 4u);
        const auto stride = load_at<std::uint32_t>(
            master, kGfxDrawVertexStride0Offset + static_cast<std::size_t>(layout.slot) * 4u);
        if (bound_off > kIntMax || stride == 0 || stride > kIntMax) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "vertex offset or stride out of range");
        }
        const std::uint64_t total_off = static_cast<std::uint64_t>(bound_off) +
                                        static_cast<std::uint64_t>(layout.element_offset);
        if (total_off > kIntMax) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "vertex attribute offset out of range");
        }
    }

    if (inputs->indexed) {
        if (inputs->base_vertex != 0) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "indexed draw base vertex is unsupported");
        }
        if (inputs->index_buffer == EU4_NO_BUFFER) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "indexed draw has no index buffer");
        }
    }
    const std::int32_t master_count = load_at<std::int32_t>(
        master, inputs->indexed ? kGfxDrawIndexCountOffset : kGfxDrawCountOffset);
    const std::int32_t eff_count = count_arg > 0 ? count_arg : master_count;
    if (first_arg < 0 || eff_count < 0) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "negative effective first or count");
    }

    if (inputs->sampler_count != inputs->texture_binding_count) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "mismatched sampler/texture counts");
    }
    if (inputs->sampler_count > kGfxDrawMaxSamplers) {
        return fail(reason, reason_size, EU4_UNSUPPORTED, "texture binding capacity exceeded");
    }
    if (inputs->sampler_count != 0 &&
        (inputs->samplers == nullptr || inputs->texture_bindings == nullptr)) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "missing sampler binding array");
    }
    for (std::size_t i = 0; i < inputs->sampler_count; i++) {
        if (!valid_c_name(inputs->samplers[i].name) ||
            inputs->samplers[i].unit != inputs->texture_bindings[i].unit) {
            return fail(reason, reason_size, EU4_INVALID_INPUT, "invalid or mismatched texture binding");
        }
        for (std::size_t j = 0; j < i; j++) {
            if (inputs->samplers[j].unit == inputs->samplers[i].unit) {
                return fail(reason, reason_size, EU4_INVALID_INPUT, "duplicate texture unit binding");
            }
        }
    }

    for (std::size_t i = 0; i < active_slots; i++) {
        const auto vec4s = active_bindings[i]->vec4_count;
        if (vec4s == 0) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "uniform extent must be positive");
        }
        if (vec4s > kGfxDrawMaxUniformVec4s) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "uniform exceeds 64 vec4 capacity");
        }
    }
    if (retained->initialized) {
        if (retained->shader != shader || retained->program_index != inputs->program_index) {
            return fail(reason, reason_size, EU4_UNSUPPORTED,
                        "retained uniform belongs to another program");
        }
        for (std::size_t i = 0; i < active_slots; i++) {
            const std::uint32_t slot = active_slot_ids[i];
            const std::size_t req_bytes =
                static_cast<std::size_t>(active_bindings[i]->vec4_count) * 16u;
            const GfxRetainedUniformSlot *found = nullptr;
            for (const GfxRetainedUniformSlot &item : retained->slots) {
                if (item.present && item.slot == slot) {
                    found = &item;
                    break;
                }
            }
            if (found == nullptr || found->byte_count != req_bytes ||
                retained->slot_count != active_slots) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "retained uniform belongs to another program");
            }
        }
    }

    const std::uint8_t cb_dirty = load_at<std::uint8_t>(master, kDirtyOffset);
    const std::uint8_t vb_dirty = load_at<std::uint8_t>(master, kGfxDrawVertexDirtyOffset);
    std::size_t used_bytes = 0;
    for (std::size_t i = 0; i < active_slots; i++) {
        const std::uint32_t slot = active_slot_ids[i];
        const GfxUniformBinding &binding = *active_bindings[i];
        const auto vec4s = binding.vec4_count;
        const std::size_t req_bytes = static_cast<std::size_t>(vec4s) * 16u;
        if (cb_dirty != 0) {
            const std::size_t slot_word_offset =
                kWordCountBase + static_cast<std::size_t>(slot) * kSlotStride;
            const std::size_t slot_buffer_offset =
                kBufferBase + static_cast<std::size_t>(slot) * kSlotStride;
            const auto slot_vec4s = load_at<std::uint32_t>(master, slot_word_offset);
            const void *slot_cb = load_at<const void *>(master, slot_buffer_offset);
            if (slot_cb == nullptr || binding.cb_header == nullptr ||
                slot_cb != binding.cb_header ||
                binding.cb_header_size < kGfxDrawCbHeaderMinSize) {
                return fail(reason, reason_size, EU4_INVALID_INPUT,
                            "invalid or mismatched CB header");
            }
            if (slot_vec4s != vec4s) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "partial constant upload");
            }
            const auto dwords = load_at<std::uint32_t>(slot_cb, 0);
            const void *payload = load_at<const void *>(slot_cb, 8);
            if (payload == nullptr || binding.cb_payload == nullptr ||
                payload != binding.cb_payload ||
                static_cast<std::uint64_t>(dwords) * 4u < req_bytes ||
                binding.cb_payload_size < req_bytes) {
                return fail(reason, reason_size, EU4_INVALID_INPUT,
                            "short or mismatched CB payload");
            }
            if (used_bytes + req_bytes > kGfxDrawMaxUniformBytes) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "uniform storage capacity exceeded");
            }
            std::memcpy(scratch->uniform_bytes.data() + used_bytes, payload, req_bytes);
        } else {
            if (!retained->initialized) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "clean draw lacks retained uniform");
            }
            const GfxRetainedUniformSlot *found = nullptr;
            for (const GfxRetainedUniformSlot &item : retained->slots) {
                if (item.present && item.slot == slot) {
                    found = &item;
                    break;
                }
            }
            if (found == nullptr || found->byte_count != req_bytes) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "clean draw lacks retained uniform");
            }
            if (used_bytes + req_bytes > kGfxDrawMaxUniformBytes) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "uniform storage capacity exceeded");
            }
            std::memcpy(scratch->uniform_bytes.data() + used_bytes,
                        found->bytes.data(), req_bytes);
        }
        Eu4Uniform &uniform = scratch->uniforms[i];
        uniform = {.scalar = EU4_UNIFORM_FLOAT, .rows = 4, .columns = 1,
                   .elements = vec4s,
                   .data = {scratch->uniform_bytes.data() + used_bytes, req_bytes}};
        std::snprintf(uniform.name, sizeof(uniform.name), "UNIFORM%u[0]", slot);
        out->uniform_slots[i] = slot;
        out->uniform_slot_bytes[i] = req_bytes;
        used_bytes += req_bytes;
    }
    scratch->uniform_used_bytes = used_bytes;

    for (std::size_t i = 0; i < inputs->layout_count; i++) {
        const GfxVertexLayout &layout = inputs->layouts[i];
        const auto bound_off = load_at<std::uint32_t>(
            master, kGfxDrawVertexOffset0Offset + static_cast<std::size_t>(layout.slot) * 4u);
        const auto stride = load_at<std::uint32_t>(
            master, kGfxDrawVertexStride0Offset + static_cast<std::size_t>(layout.slot) * 4u);
        const std::uint64_t total_off = static_cast<std::uint64_t>(bound_off) +
                                        static_cast<std::uint64_t>(layout.element_offset);
        scratch->attributes[i] = {.location = layout.location, .enabled = true,
                                  .normalized = layout.normalized,
                                  .components = layout.components,
                                  .gl_type = layout.gl_type,
                                  .stride = static_cast<std::int32_t>(stride),
                                  .offset = static_cast<std::int32_t>(total_off),
                                  .buffer_index = streams[layout.slot].buffer_index};
        std::memcpy(scratch->attributes[i].name, layout.name,
                    sizeof(scratch->attributes[i].name));
    }

    Eu4DrawOperation draw_op = {};
    draw_op.target = inputs->target_index;
    draw_op.program = inputs->program_index;
    draw_op.draw = {.mode = load_at<std::uint32_t>(master, kGfxDrawModeOffset),
                    .first = inputs->indexed ? 0 : first_arg,
                    .count = static_cast<std::uint32_t>(eff_count),
                    .indexed = inputs->indexed,
                    .index_type = inputs->indexed ? 0x1403u : 0u,
                    .index_buffer = inputs->indexed ? inputs->index_buffer : EU4_NO_BUFFER,
                    .index_offset = 0,
                    .base_vertex = inputs->indexed ? inputs->base_vertex : 0,
                    .instance_count = 1};
    draw_op.state = inputs->state;
    draw_op.attributes = scratch->attributes.data();
    draw_op.attribute_count = inputs->layout_count;
    draw_op.uniforms = scratch->uniforms.data();
    draw_op.uniform_count = active_slots;
    if (inputs->sampler_count != 0) {
        for (std::size_t i = 0; i < inputs->sampler_count; i++) {
            scratch->samplers[i] = inputs->samplers[i];
            scratch->texture_bindings[i] = inputs->texture_bindings[i];
        }
        draw_op.samplers = scratch->samplers.data();
        draw_op.sampler_count = inputs->sampler_count;
        draw_op.texture_bindings = scratch->texture_bindings.data();
        draw_op.texture_binding_count = inputs->sampler_count;
    }

    out->has_operation = true;
    out->operation = {.kind = EU4_OP_DRAW, .value = {.draw = draw_op}};
    out->master = master;
    out->shader = shader;
    out->program_index = inputs->program_index;
    out->clear_cb_dirty = (cb_dirty != 0);
    out->clear_vertex_dirty = (vb_dirty != 0);
    out->commit_uniform = (cb_dirty != 0);
    out->uniform_byte_count = used_bytes;
    out->uniform_count = active_slots;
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
        if (retained == nullptr || prepared->uniform_count == 0 ||
            prepared->uniform_count > kGfxDrawMaxUniformSlots ||
            prepared->uniform_byte_count == 0 ||
            prepared->uniform_byte_count > kGfxDrawMaxUniformBytes ||
            draw.uniform_count != prepared->uniform_count || draw.uniforms == nullptr) {
            return;
        }
        std::size_t total = 0;
        for (std::size_t i = 0; i < prepared->uniform_count; i++) {
            const std::size_t bytes = prepared->uniform_slot_bytes[i];
            if (prepared->uniform_slots[i] >= kGfxDrawMaxUniformSlots || bytes == 0 ||
                bytes > kGfxDrawMaxUniformBindingBytes ||
                draw.uniforms[i].data.data == nullptr ||
                draw.uniforms[i].data.size < bytes) {
                return;
            }
            total += bytes;
            if (total > kGfxDrawMaxUniformBytes) return;
        }
        if (total != prepared->uniform_byte_count) return;
        retained->initialized = true;
        retained->shader = prepared->shader;
        retained->program_index = prepared->program_index;
        retained->slot_count = prepared->uniform_count;
        for (GfxRetainedUniformSlot &slot : retained->slots) slot = {};
        for (std::size_t i = 0; i < prepared->uniform_count; i++) {
            GfxRetainedUniformSlot &slot = retained->slots[i];
            slot.present = true;
            slot.slot = prepared->uniform_slots[i];
            slot.byte_count = prepared->uniform_slot_bytes[i];
            std::memcpy(slot.bytes.data(), draw.uniforms[i].data.data, slot.byte_count);
        }
    }
    auto *master_bytes = static_cast<std::uint8_t *>(*handle);
    if (prepared->clear_cb_dirty) master_bytes[kDirtyOffset] = 0;
    if (prepared->clear_vertex_dirty) master_bytes[kGfxDrawVertexDirtyOffset] = 0;
}

}  // namespace eu4::re::gfx
