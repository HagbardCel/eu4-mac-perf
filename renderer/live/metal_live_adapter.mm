// Exclusive live Metal adapter implementation (E.3a initialization only).

#include "metal_live_adapter.h"

#include <algorithm>
#include <array>
#include <climits>
#include <cstdio>
#include <cstring>
#include <new>

extern "C" id<MTLDepthStencilState> metal_new_depth_stencil_state(
    id<MTLDevice> device, const Eu4State *state, bool with_stencil,
    bool preserve_disabled_masks);

namespace {

constexpr uint32_t kGLTexture2D = 0x0de1u;
constexpr uint32_t kGLFormatRGBA8 = 0x8058u;
constexpr uint32_t kGLPixelBGRA = 0x80e1u;
constexpr uint32_t kGLTypeUnsignedByte = 0x1401u;
constexpr uint32_t kFallbackDimension = 4;
constexpr uint32_t kFallbackRowBytes = 16;

constexpr std::array<uint8_t, 64> make_all_ones_pixels() {
    std::array<uint8_t, 64> pixels{};
    pixels.fill(0xffu);
    return pixels;
}
constexpr std::array<uint8_t, 64> kFallbackPixels = make_all_ones_pixels();

struct TextureRecord {
    const void *engine_ptr = nullptr;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
    uint32_t target_index = EU4_NO_TARGET;
};

int g_fault_inject = 0;  // 1=reserve unavailable, 2=native texture create fail

void set_reason(char *reason, size_t size, const char *text) {
    if (reason != nullptr && size > 0) std::snprintf(reason, size, "%s", text);
}

uint32_t load_u32(const void *p, size_t off) {
    uint32_t v = 0;
    std::memcpy(&v, static_cast<const uint8_t *>(p) + off, sizeof v);
    return v;
}

bool valid_fallback_header(const void *h) {
    return h != nullptr && load_u32(h, 0x1c) == kGLFormatRGBA8 &&
           load_u32(h, 0x20) == kGLPixelBGRA &&
           load_u32(h, 0x24) == kGLTypeUnsignedByte &&
           load_u32(h, 0x28) == kFallbackDimension &&
           load_u32(h, 0x2c) == kFallbackDimension && load_u32(h, 0x30) == 0xb &&
           load_u32(h, 0x34) == 4 && load_u32(h, 0x38) == kFallbackDimension &&
           load_u32(h, 0x3c) == kFallbackDimension && load_u32(h, 0x40) == 1;
}

bool is_b1_default_depth(const Eu4State *s) {
    return s != nullptr && s->gl_captured && s->depth_test && s->depth_write &&
           s->depth_func == 0x203u && !s->stencil_test &&
           s->stencil_func == 0x207u && s->stencil_value_mask == 0xffffffffu &&
           s->stencil_write_mask == 0xffffffffu && s->stencil_fail == 0x1e00u &&
           s->stencil_zfail == 0x1e00u && s->stencil_zpass == 0x1e00u;
}

}  // namespace

struct Eu4LiveMetalAdapter {
    Eu4LiveMetalAdapter() = default;
    Eu4LiveMetalAdapter(const Eu4LiveMetalAdapter &) = delete;
    Eu4LiveMetalAdapter &operator=(const Eu4LiveMetalAdapter &) = delete;

    __strong id<MTLDevice> device = nil;
    __strong id<MTLCommandQueue> queue = nil;
    __strong id<MTLDepthStencilState> depth_state = nil;
    Eu4Workload seed = {};
    Eu4MetalResources *resources = nullptr;
    TextureRecord fallback = {};
};

void eu4_live_metal_test_set_fault(int mode) { g_fault_inject = mode; }

Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer, Eu4LiveMetalAdapter **out,
                               char *reason, size_t reason_size) {
    if (out == nullptr) {
        set_reason(reason, reason_size, "no adapter output was supplied");
        return EU4_INVALID_INPUT;
    }
    *out = nullptr;
    if (layer == nil) {
        set_reason(reason, reason_size, "no child-view layer was handed off");
        return EU4_INVALID_INPUT;
    }
    auto *adapter = new (std::nothrow) Eu4LiveMetalAdapter;
    if (adapter == nullptr) {
        set_reason(reason, reason_size, "out of memory");
        return EU4_EXECUTION_ERROR;
    }
    id<MTLDevice> device = layer.device;
    if (device == nil) {
        device = MTLCreateSystemDefaultDevice();
        if (device == nil) {
            delete adapter;
            set_reason(reason, reason_size, "no Metal device is available");
            return EU4_UNSUPPORTED;
        }
        layer.device = device;
    }
    adapter->device = device;
    adapter->queue = [device newCommandQueue];
    if (adapter->queue == nil) {
        delete adapter;
        set_reason(reason, reason_size, "the command queue creation failed");
        return EU4_UNSUPPORTED;
    }
    adapter->seed = {};
    adapter->seed.output_target = EU4_NO_TARGET;
    Eu4Status status = metal_prepare_incremental(device, &adapter->seed, nullptr, 0,
                                                 &adapter->resources, reason, reason_size);
    if (status != EU4_OK) {
        delete adapter;
        return status;
    }
    *out = adapter;
    return EU4_OK;
}

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter **adapter_slot) {
    if (adapter_slot == nullptr || *adapter_slot == nullptr) return;
    Eu4LiveMetalAdapter *adapter = *adapter_slot;
    *adapter_slot = nullptr;
    adapter->fallback = {};
    if (adapter->resources != nullptr) {
        metal_release(adapter->resources);
        adapter->resources = nullptr;
    }
    adapter->depth_state = nil;
    adapter->seed = {};
    delete adapter;
}

void *eu4_live_metal_device(Eu4LiveMetalAdapter *adapter) {
    return adapter != nullptr ? (__bridge void *)adapter->device : nullptr;
}

Eu4MetalResources *eu4_live_metal_resources(Eu4LiveMetalAdapter *adapter) {
    return adapter != nullptr ? adapter->resources : nullptr;
}

bool eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                       const Eu4State *state) {
    if (adapter == nullptr || adapter->device == nil || !is_b1_default_depth(state)) {
        return false;
    }
    id<MTLDepthStencilState> native =
        metal_new_depth_stencil_state(adapter->device, state, true, true);
    if (native == nil) return false;
    adapter->depth_state = native;
    return true;
}

int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_header, uint32_t *texture_index,
                                   char *reason, size_t reason_size) {
    if (adapter == nullptr || texture_index == nullptr || adapter->resources == nullptr ||
        !valid_fallback_header(engine_header)) {
        set_reason(reason, reason_size, "the fallback creation inputs are incomplete or invalid");
        return 1;
    }
    // Single fixed E.3a slot: refuse duplicate or busy slot before Metal allocation.
    if (g_fault_inject == 1 || adapter->fallback.engine_ptr != nullptr) {
        if (g_fault_inject == 1) g_fault_inject = 0;
        set_reason(reason, reason_size, "fallback slot unavailable or already reserved");
        return 1;
    }
    adapter->fallback.engine_ptr = engine_header;
    adapter->fallback.texture_index = EU4_NO_TEXTURE_INDEX;
    adapter->fallback.target_index = EU4_NO_TARGET;

    Eu4TextureLevel level = {};
    level.width = kFallbackDimension;
    level.height = kFallbackDimension;
    level.internal_format = kGLFormatRGBA8;
    level.layout = EU4_LAYOUT_BGRA8;
    level.row_stride = kFallbackRowBytes;
    level.data = {const_cast<uint8_t *>(kFallbackPixels.data()), kFallbackPixels.size()};
    Eu4Texture texture = {};
    texture.target = kGLTexture2D;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = EU4_EXECUTION_ERROR;
    if (g_fault_inject == 2) {
        g_fault_inject = 0;
        set_reason(reason, reason_size, "injected native allocation failure");
    } else {
        status = metal_incremental_create_texture(adapter->resources, &texture, &index,
                                                  reason, reason_size);
    }
    if (status != EU4_OK) {
        adapter->fallback = {};
        return 1;
    }
    adapter->fallback.texture_index = index;
    *texture_index = index;
    return 0;
}

int eu4_live_metal_destroy_fallback(Eu4LiveMetalAdapter *adapter,
                                    const void *engine_header, char *reason,
                                    size_t reason_size) {
    if (adapter == nullptr || engine_header == nullptr || adapter->resources == nullptr ||
        adapter->queue == nil || adapter->fallback.engine_ptr != engine_header) {
        set_reason(reason, reason_size, "engine fallback header is not registered");
        return 1;
    }
    Eu4Operation op = {};
    op.kind = EU4_OP_TEXTURE_DESTROY;
    op.value.texture_destroy.texture = adapter->fallback.texture_index;
    id<MTLCommandBuffer> command = [adapter->queue commandBuffer];
    if (command == nil) {
        set_reason(reason, reason_size, "command buffer unavailable for retirement");
        return 1;
    }
    Eu4Status status = metal_incremental_execute(adapter->resources, &op, command,
                                                 reason, reason_size);
    if (status != EU4_OK) return 1;
    [command commit];
    [command waitUntilCompleted];
    status = metal_incremental_complete(adapter->resources, command, reason, reason_size);
    if (status != EU4_OK) return 1;
    adapter->fallback = {};
    return 0;
}

uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_header) {
    if (adapter == nullptr || engine_header == nullptr ||
        adapter->fallback.engine_ptr != engine_header) {
        return EU4_NO_TEXTURE_INDEX;
    }
    return adapter->fallback.texture_index;
}

uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || adapter->device == nil) return 0;
    BOOL later = [adapter->device supportsFamily:MTLGPUFamilyApple3] ||
                 [adapter->device supportsFamily:MTLGPUFamilyMac2];
    if (!later && [adapter->device supportsFamily:MTLGPUFamilyApple2]) return 8192;
    return 16384;
}

int eu4_live_metal_settings_walk(int count, void *settings) {
    if (settings == nullptr) return 0;
    __strong id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    uint8_t *array = nullptr;
    std::memcpy(&array, static_cast<uint8_t *>(settings) + 8, sizeof array);
    if (array != nullptr && count > 0) {
        int32_t threshold = 2;
        for (int i = 0; i < count; i++) {
            uint8_t *record = array + static_cast<size_t>(i) * 12;
            int32_t sample = 0;
            std::memcpy(&sample, record, sizeof sample);
            if (sample > threshold && threshold <= (INT32_MAX >> 1)) {
                threshold <<= 1;
            }
            int supported = device != nil && sample > 0 && sample == threshold &&
                            [device supportsTextureSampleCount:(NSUInteger)sample];
            record[4] = supported ? 1 : 0;
        }
    }
    uint8_t one = 1;
    uint32_t anisotropy = 0;
    uint64_t span = 0x30000000300ULL;
    uint32_t constant = 0x400;
    std::memcpy(static_cast<uint8_t *>(settings) + 0x10, &one, 1);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x14, &anisotropy, sizeof anisotropy);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x18, &span, sizeof span);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x20, &constant, sizeof constant);
    return 0;
}
