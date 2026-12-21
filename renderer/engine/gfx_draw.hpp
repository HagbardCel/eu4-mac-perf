// Pure C++20 engine draw-preparation and state-commit seam for recovered `_GfxDraw`
// (entry RVA 0x15ea789, docs/knowledge/gfx/e0a-draw-abi.md).
//
// Translates caller-owned engine master/shader/slot-1 CB/slot-0 vertex views into one
// canonical `Eu4Operation` without Objective-C or backend headers.

#ifndef EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
#define EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP

#include <array>
#include <cstddef>
#include <cstdint>

#include "workload.h"
#include "gfx_set_constant_buffer.hpp"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxDrawMasterMinSize = 0x171;
inline constexpr std::size_t kGfxDrawShaderMinSize = 0x34;
inline constexpr std::size_t kGfxDrawCbHeaderMinSize = 0x10;
inline constexpr std::size_t kGfxDrawMaxUniformSlots = kSlotCount;
inline constexpr std::size_t kGfxDrawMaxUniformVec4s = 64;
inline constexpr std::size_t kGfxDrawMaxUniformBindingBytes = kGfxDrawMaxUniformVec4s * 16;
inline constexpr std::size_t kGfxDrawMaxUniformBytes =
    kGfxDrawMaxUniformBindingBytes * kGfxDrawMaxUniformSlots;
inline constexpr std::size_t kGfxDrawMaxAttributes = 16;
inline constexpr std::size_t kGfxDrawMaxVertexSlots = 4;
inline constexpr std::size_t kGfxDrawMaxSamplers = 16;

inline constexpr std::size_t kGfxDrawModeOffset = 0x08;
inline constexpr std::size_t kGfxDrawCountOffset = 0x64;
inline constexpr std::size_t kGfxDrawIndexCountOffset = 0x68;
inline constexpr std::size_t kGfxDrawShaderOffset = 0x70;
inline constexpr std::size_t kGfxDrawTargetOffset = 0x78;
inline constexpr std::size_t kGfxDrawShaderMagic1Offset = 0x04;
inline constexpr std::size_t kGfxDrawShaderMagic2Offset = 0x08;
inline constexpr std::size_t kGfxDrawShaderSlotLocationsOffset = 0x1c;
inline constexpr std::size_t kGfxDrawVertexBuffer0Offset = 0x130;
inline constexpr std::size_t kGfxDrawVertexOffset0Offset = 0x150;
inline constexpr std::size_t kGfxDrawVertexStride0Offset = 0x160;
inline constexpr std::size_t kGfxDrawVertexDirtyOffset = 0x170;
inline constexpr char kGfxDrawSlot1UniformName[] = "UNIFORM1[0]";
inline constexpr char kGfxDrawSlot0UniformName[] = "UNIFORM0[0]";

struct GfxVertexLayout final {
    std::uint32_t slot = 0;
    std::uint32_t location = 0;
    char name[EU4_NAME_CAP] = {};
    std::uint32_t components = 0;
    std::uint32_t gl_type = 0;
    bool normalized = false;
    bool integer = false;
    std::uint32_t divisor = 0;
    std::int32_t element_offset = 0;
};

struct GfxUniformBinding final {
    std::int32_t location = -1;
    std::uint32_t vec4_count = 0;
    const void *cb_header = nullptr;
    std::size_t cb_header_size = 0;
    const void *cb_payload = nullptr;
    std::size_t cb_payload_size = 0;
    /* Active shader uniform slot index 0..5; default 1 preserves the original
       slot-1 seam contract while admitting the loading-screen slot-0 draw. */
    std::uint32_t slot = 1;
};

struct GfxVertexStreamBinding final {
    const void *buffer = nullptr;
    std::uint32_t buffer_index = EU4_NO_BUFFER;
};

struct GfxDrawInputs final {
    const void *master = nullptr;
    std::size_t master_size = 0;

    const void *shader = nullptr;
    std::size_t shader_size = 0;
    std::uint32_t program_index = EU4_NO_PROGRAM;
    const Eu4Program *program = nullptr;

    const void *target = nullptr;
    std::uint32_t target_index = EU4_NO_TARGET;

    const void *vertex_buffer = nullptr;
    std::uint32_t vertex_buffer_index = EU4_NO_BUFFER;
    /* Optional four-slot stream table; when set it replaces the legacy slot-0
       `vertex_buffer` / `vertex_buffer_index` pair. */
    const GfxVertexStreamBinding *vertex_streams = nullptr;
    bool indexed = false;
    std::uint32_t index_buffer = EU4_NO_BUFFER;
    std::int32_t base_vertex = 0;

    const GfxVertexLayout *layouts = nullptr;
    std::size_t layout_count = 0;

    /* Legacy single-binding view; used when `uniform_bindings` is null. */
    GfxUniformBinding uniform = {};
    const GfxUniformBinding *uniform_bindings = nullptr;
    std::size_t uniform_binding_count = 0;

    const Eu4SamplerBinding *samplers = nullptr;
    std::size_t sampler_count = 0;
    const Eu4TextureBinding *texture_bindings = nullptr;
    std::size_t texture_binding_count = 0;

    Eu4State state = {};
};

struct GfxRetainedUniformSlot final {
    bool present = false;
    std::uint32_t slot = 0;
    std::size_t byte_count = 0;
    std::array<std::uint8_t, kGfxDrawMaxUniformBindingBytes> bytes = {};
};

struct GfxRetainedUniforms final {
    bool initialized = false;
    const void *shader = nullptr;
    std::uint32_t program_index = EU4_NO_PROGRAM;
    std::size_t slot_count = 0;
    std::array<GfxRetainedUniformSlot, kGfxDrawMaxUniformSlots> slots = {};
};

struct GfxDrawScratch final {
    std::array<Eu4Attribute, kGfxDrawMaxAttributes> attributes = {};
    std::array<Eu4Uniform, kGfxDrawMaxUniformSlots> uniforms = {};
    std::array<Eu4SamplerBinding, kGfxDrawMaxSamplers> samplers = {};
    std::array<Eu4TextureBinding, kGfxDrawMaxSamplers> texture_bindings = {};
    std::size_t uniform_used_bytes = 0;
    std::array<std::uint8_t, kGfxDrawMaxUniformBytes> uniform_bytes = {};
};

struct GfxDrawPrepared final {
    bool has_operation = false;
    Eu4Operation operation = {};
    const void *master = nullptr;
    const void *shader = nullptr;
    std::uint32_t program_index = EU4_NO_PROGRAM;
    bool clear_cb_dirty = false;
    bool clear_vertex_dirty = false;
    bool commit_uniform = false;
    std::size_t uniform_byte_count = 0;
    std::size_t uniform_count = 0;
    std::array<std::uint32_t, kGfxDrawMaxUniformSlots> uniform_slots = {};
    std::array<std::size_t, kGfxDrawMaxUniformSlots> uniform_slot_bytes = {};
};

// Prepare one canonical operation from caller-owned engine views without mutating master or
// retained storage. Preconditions: when nonnull, `out` and `scratch` are writable (`out->operation`
// borrows `scratch` until encoding completes and commit runs). On a null shader, returns EU4_OK
// with `out->has_operation == false` without reading `retained`. Failed calls reset `out` and
// `scratch` without touching memory outside those structs.
Eu4Status gfx_draw_prepare(const void *const *handle, std::int32_t count_arg,
                           std::int32_t first_arg, const GfxDrawInputs *inputs,
                           const GfxRetainedUniforms *retained, GfxDrawScratch *scratch,
                           GfxDrawPrepared *out, char *reason, std::size_t reason_size) noexcept;

// Commit post-encoding engine state after successful admission and GPU encoding. Preconditions:
// consume an unmodified `prepared` once before reusing `scratch`, while `*handle == prepared->master`
// remains writable at dirty offsets `+0x128` and `+0x170` and `retained` stays live when
// `commit_uniform` is set. No-op if `prepared` lacks an operation, master differs, or a pending
// uniform snapshot cannot be retained (dirty flags stay untouched on refusal). Caller owns
// asynchronous submission/completion; no rollback is provided on completion failure.
void gfx_draw_commit_state(void *const *handle, GfxRetainedUniforms *retained,
                           const GfxDrawPrepared *prepared) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_DRAW_HPP
