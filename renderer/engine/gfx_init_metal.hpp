// Pure C++ engine initialization seam for the replaced `_GfxInit` /
// `_GfxGetGraphicsSettings` / `_GfxSet*State` / `_GfxReset*` entries
// (docs/knowledge/gfx/metal-init-interface.md). No Objective-C or backend
// headers: every Metal object is reached through `GfxInitMetalServices`
// function pointers supplied by the live adapter (renderer/live/) or by a
// host control. Header allocation and release stay the engine allocator
// (`::operator new` / `::operator delete` unless a control injects one).

#ifndef EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP
#define EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP

#include <cstddef>
#include <cstdint>

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxInitMasterSize = 0x198;
// gMasterContext: the global the retained engine readers dereference.
inline constexpr std::size_t kGfxInitMasterSlotRva = 0x2238570;
// Engine header sizes and description displacements (docs/knowledge/gfx/types.md).
inline constexpr std::size_t kGfxInitBlendHeaderSize = 0x48;   // description at +0x24
inline constexpr std::size_t kGfxInitDepthHeaderSize = 0x4c;   // description at +0x24
inline constexpr std::size_t kGfxInitRasterHeaderSize = 0x2c;  // description at +0x10
inline constexpr std::size_t kGfxInitFallbackHeaderSize = 0x44;
// In-image GetDefault* description writers (E.0d verified RVAs).
inline constexpr std::size_t kGfxInitBlendDescRva = 0x15c6760;
inline constexpr std::size_t kGfxInitDepthDescRva = 0x15c6784;
inline constexpr std::size_t kGfxInitRasterDescRva = 0x15c67bb;
// Master field displacements the contract fixes.
inline constexpr std::size_t kGfxInitPrimitiveOffset = 0x08;
inline constexpr std::size_t kGfxInitBlendSnapshotOffset = 0x0c;
inline constexpr std::size_t kGfxInitDepthSnapshotOffset = 0x30;
inline constexpr std::size_t kGfxInitRasterSnapshotOffset = 0x54;
inline constexpr std::size_t kGfxInitBlendSlotOffset = 0x80;
inline constexpr std::size_t kGfxInitDepthSlotOffset = 0x88;
inline constexpr std::size_t kGfxInitRasterSlotOffset = 0x90;
inline constexpr std::size_t kGfxInitFallbackSlotOffset = 0x98;
inline constexpr std::size_t kGfxInitWindowSizeOffset = 0xa0;
inline constexpr std::size_t kGfxInitSourceOffset = 0xa8;
inline constexpr std::size_t kGfxInitWindowOffset = 0x178;
inline constexpr std::size_t kGfxInitCapsOffset = 0x188;
inline constexpr std::size_t kGfxInitBackendContextOffset = 0x180;
inline constexpr std::size_t kGfxInitFallbackHeaderImageOffset = 0x28;

struct GfxInitMetalServices final {
    // SDL resolution; the live shim supplies dlsym results. A host control may
    // inject deterministic stand-ins.
    void *(*resolve_window)(std::uint32_t window_id) = nullptr;
    void (*query_window_size)(void *window, int *width, int *height) = nullptr;
    // GetDefault* description writers. NULL selects image + the verified RVA.
    void *(*write_blend)(void *description) = nullptr;
    void *(*write_depth)(void *description) = nullptr;
    void *(*write_raster)(void *description) = nullptr;
    // Adapter-owned GPU services. create_depth_state accepts only the B1
    // default description; create_fallback reserves the registry slot before
    // any backend allocation and uploads the 4x4 all-ones substitute image.
    void *(*create_depth_state)(void *device, const std::uint8_t description[0x28]) = nullptr;
    int (*create_fallback)(const void *engine_header, std::uint32_t *texture_index) = nullptr;
    std::uint32_t (*max_texture_dimension)(void *device) = nullptr;
    // Engine allocator; NULL keeps ::operator new / ::operator delete.
    void *(*allocate)(std::size_t bytes) = nullptr;
    void (*deallocate)(void *block) = nullptr;
    void *device = nullptr;   // the adopted MTLDevice, already on the layer
    void *image = nullptr;    // game image base for the in-image writers
};

struct GfxInitMetalState final {
    void *master = nullptr;
    void *blend_header = nullptr;
    void *depth_header = nullptr;
    void *raster_header = nullptr;
    void *fallback_header = nullptr;
    bool succeeded = false;
    const GfxInitMetalServices *services = nullptr;
};

// Fill one zeroed master from the caller-owned handle struct (window id at
// +0, source word at +0x18): primitive, window, size, source word, the three
// default-state headers with forced snapshots at +0xc/+0x30/+0x54, the
// fallback header, and the capability span (+0x188..+0x192). The master slot
// is not stored here; the caller stores it after a successful fill. On any
// failure the state's installed headers are released exactly once and the
// failure reason is written; the caller rolls back any remaining state.
int gfx_init_fill(void *master, const void *handle, const GfxInitMetalServices &services,
                  GfxInitMetalState *state, char *reason, std::size_t reason_size) noexcept;

// Release every header still owned by the state with the engine allocator
// exactly once. Idempotent.
void gfx_init_rollback(GfxInitMetalState *state) noexcept;

// Shutdown release: free the owned headers and the master, and clear the
// master-context slot when it still holds this master. Idempotent.
void gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept;

// Allocate one zeroed master (self-pointer at +0). NULL when the engine
// allocator refuses. The caller stores the master-context slot after a
// successful fill and rolls back with gfx_init_rollback on failure.
void *gfx_init_begin(const GfxInitMetalServices &services) noexcept;

// state.apply force snapshot writers consumed by the replaced entry wrappers.
// `state` is the engine state object (description at +0x24 for blend/depth,
// at +0 for raster); NULL is refused. Force skips the redundant-state check.
int gfx_apply_blend(void *master, const void *state, int force) noexcept;
int gfx_apply_depth(void *master, const void *state, int force) noexcept;
int gfx_apply_raster(void *master, const void *state, int force) noexcept;

// The B1 default depth-stencil description (verified stores of
// GetDefaultDepthStencil), for controls and snapshot expectations.
void gfx_write_default_depth_stencil(std::uint8_t description[0x28]) noexcept;

// The captured default descriptions the in-image GetDefault* writers must
// reproduce, for validation and controls.
void gfx_write_default_blend(std::uint8_t description[0x24]) noexcept;
void gfx_write_default_raster(std::uint8_t description[0x1a]) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP