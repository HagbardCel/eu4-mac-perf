// Exclusive live Metal adapter implementation. The adapter is the one backend
// owner for a bounded live session: one device, one command queue, the
// persistent empty seed, the incremental backend resources and the unified
// resource registry. ObjC references live in ARC-managed C++ struct members;
// the public surface stays ordinary C functions (T11).

#include "metal_live_adapter.h"

#include <cstdio>
#include <cstring>
#include <vector>
#include <new>
#include "../engine/gfx_init_metal.hpp"

namespace {

// GL_TEXTURE_2D and GL_RGBA8: the fallback substitute is a 2D RGBA8 image
// uploaded as BGRA8 (the backend maps GL_RGBA8 + EU4_LAYOUT_BGRA8 to
// MTLPixelFormatBGRA8Unorm).
constexpr uint32_t kGLTexture2D = 0x0DE1u;
constexpr uint32_t kGLFormatRGBA8 = 0x8058u;
constexpr uint32_t kFallbackDimension = 4;
constexpr uint32_t kFallbackRowBytes = 16;
// The audited fallback pixel bytes: 4x4 all-ones (E.0d startup audit).
constexpr uint8_t kFallbackPixels[64] = {};

struct RegistryRecord {
    const void *engine_ptr;
    uint32_t texture_index;
    uint32_t target_index;
};

}  // namespace

struct Eu4LiveMetalAdapter {
    __strong id<MTLDevice> device = nil;
    __strong id<MTLCommandQueue> queue = nil;
    __strong id<MTLDepthStencilState> depth_state = nil;
    Eu4Workload seed = {};
    Eu4MetalResources *resources = nullptr;
    std::vector<RegistryRecord> registry;
    Eu4LiveMetalReport report = {};
    bool shutdown = false;
};

namespace {

void set_reason(char *reason, size_t reason_size, const char *text) {
    if (reason != nullptr && reason_size > 0) {
        std::snprintf(reason, reason_size, "%s", text);
    }
}

uint32_t load_desc_u32(const uint8_t *desc, size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, desc + offset, sizeof value);
    return value;
}

// Accepts only the stores in GetDefaultDepthStencil (the B1 record). Other
// patterns are refused; the Metal faces stay Always/Keep with all-ones masks,
// which cannot reject a fragment or modify stencil values.
bool accept_default_depth(const uint8_t *desc) {
    if (desc == nullptr) {
        return false;
    }
    if (desc[0] != 1 || load_desc_u32(desc, 4) != 1 || load_desc_u32(desc, 8) != 3 ||
        desc[0xc] != 0) {
        return false;
    }
    if (load_desc_u32(desc, 0x10) != 0xffffffffu || load_desc_u32(desc, 0x14) != 0xffffffffu) {
        return false;
    }
    if (load_desc_u32(desc, 0x18) != 0 || load_desc_u32(desc, 0x1c) != 0 ||
        load_desc_u32(desc, 0x20) != 0 || load_desc_u32(desc, 0x24) != 7) {
        return false;
    }
    return true;
}

void apply_stencil_face(MTLStencilDescriptor *face) {
    face.stencilCompareFunction = MTLCompareFunctionAlways;
    face.stencilFailureOperation = MTLStencilOperationKeep;
    face.depthFailureOperation = MTLStencilOperationKeep;
    face.depthStencilPassOperation = MTLStencilOperationKeep;
    face.readMask = 0xffffffffu;
    face.writeMask = 0xffffffffu;
}

MTLDepthStencilDescriptor *descriptor_for_default_depth(const uint8_t *desc) {
    if (!accept_default_depth(desc)) {
        return nil;
    }
    MTLDepthStencilDescriptor *descriptor = [MTLDepthStencilDescriptor new];
    // Engine compare 3 is GL_LEQUAL (3 + 0x200).
    descriptor.depthCompareFunction = MTLCompareFunctionLessEqual;
    descriptor.depthWriteEnabled = YES;
    descriptor.frontFaceStencil = [MTLStencilDescriptor new];
    descriptor.backFaceStencil = [MTLStencilDescriptor new];
    apply_stencil_face(descriptor.frontFaceStencil);
    apply_stencil_face(descriptor.backFaceStencil);
    return descriptor;
}

const RegistryRecord *find_record(const Eu4LiveMetalAdapter *adapter, const void *engine_ptr) {
    for (const RegistryRecord &record : adapter->registry) {
        if (record.engine_ptr == engine_ptr) {
            return &record;
        }
    }
    return nullptr;
}

}  // namespace

Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer, const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size) {
    if (out == nullptr) {
        set_reason(reason, reason_size, "no adapter output was supplied");
        return EU4_INVALID_INPUT;
    }
    *out = nullptr;
    if (layer == nil) {
        set_reason(reason, reason_size, "the handed-off child-view layer is nil");
        return EU4_INVALID_INPUT;
    }
    if (config != nullptr && config->prepared_program_dir != nullptr) {
        set_reason(reason, reason_size,
                   "shader-dependent runs are admitted in E.3b, not by this adapter scope");
        return EU4_UNSUPPORTED;
    }
    Eu4LiveMetalAdapter *adapter = new (std::nothrow) Eu4LiveMetalAdapter;
    if (adapter == nullptr) {
        set_reason(reason, reason_size, "out of memory");
        return EU4_EXECUTION_ERROR;
    }
    adapter->report.last_presented_time = -1.0;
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
    Eu4Workload seed = {};
    seed.output_target = EU4_NO_TARGET;
    Eu4Status status = eu4_workload_admit_seed(&seed, reason, reason_size);
    if (status != EU4_OK) {
        delete adapter;
        return status;
    }
    status = metal_prepare_incremental(device, &seed, nullptr, 0, &adapter->resources,
                                       reason, reason_size);
    if (status != EU4_OK) {
        delete adapter;
        return status;
    }
    adapter->seed = seed;
    *out = adapter;
    return EU4_OK;
}

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || adapter->shutdown) {
        return;
    }
    adapter->shutdown = true;
    // Retire the registry before the backend resources: a record's indices die
    // with metal_release, and no record may outlive its backend allocation.
    adapter->registry.clear();
    if (adapter->resources != nullptr) {
        metal_release(adapter->resources);
        adapter->resources = nullptr;
    }
    adapter->depth_state = nil;
    // The seed and its borrowed data die with the resources (T08).
    adapter->seed = {};
    delete adapter;
}

void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out) {
    if (out == nullptr) {
        return;
    }
    if (adapter == nullptr) {
        std::memset(out, 0, sizeof *out);
        out->last_presented_time = -1.0;
        return;
    }
    *out = adapter->report;
}

void *eu4_live_metal_device(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || adapter->shutdown) {
        return nullptr;
    }
    return (__bridge void *)adapter->device;
}

void *eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                        const uint8_t description[0x28]) {
    if (adapter == nullptr || adapter->shutdown || description == nullptr) {
        return nullptr;
    }
    MTLDepthStencilDescriptor *descriptor = descriptor_for_default_depth(description);
    if (descriptor == nil) {
        return nullptr;
    }
    id<MTLDepthStencilState> state =
        [adapter->device newDepthStencilStateWithDescriptor:descriptor];
    if (state == nil) {
        return nullptr;
    }
    adapter->depth_state = state;
    return (__bridge void *)state;
}

int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_header, uint32_t *texture_index,
                                   char *reason, size_t reason_size) {
    if (adapter == nullptr || adapter->shutdown || engine_header == nullptr ||
        texture_index == nullptr || adapter->resources == nullptr) {
        set_reason(reason, reason_size, "the fallback creation inputs are incomplete");
        return 1;
    }
    // Reserve before allocate (U07): a duplicate engine pointer fails cleanly
    // before any GPU allocation, and a backend refusal discards the reserved
    // empty slot without a compensating destroy.
    if (find_record(adapter, engine_header) != nullptr) {
        set_reason(reason, reason_size, "the engine pointer is already live");
        return 1;
    }
    adapter->registry.push_back({engine_header, EU4_NO_TEXTURE_INDEX, EU4_NO_TARGET});
    Eu4TextureLevel level = {};
    level.level = 0;
    level.width = kFallbackDimension;
    level.height = kFallbackDimension;
    level.internal_format = kGLFormatRGBA8;
    level.layout = EU4_LAYOUT_BGRA8;
    level.compressed = false;
    level.row_stride = kFallbackRowBytes;
    level.data = {const_cast<uint8_t *>(kFallbackPixels), sizeof kFallbackPixels};
    Eu4Texture texture = {};
    texture.target = kGLTexture2D;
    texture.base_level = 0;
    texture.max_level = 0;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = metal_incremental_create_texture(adapter->resources, &texture, &index,
                                                        reason, reason_size);
    if (status != EU4_OK) {
        adapter->registry.pop_back();
        return 1;
    }
    // Infallible publish of the pre-reserved slot.
    adapter->registry.back().texture_index = index;
    *texture_index = index;
    return 0;
}

uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || adapter->shutdown || adapter->device == nil) {
        return 0;
    }
    // There is no MTLDevice.maxTextureSize: Apple2-only devices advertise
    // 8192; Mac2/Apple3 and later advertise 16384 (metal-init-interface.md).
    BOOL later = [adapter->device supportsFamily:MTLGPUFamilyApple3] ||
                 [adapter->device supportsFamily:MTLGPUFamilyMac2];
    if (!later && [adapter->device supportsFamily:MTLGPUFamilyApple2]) {
        return 8192;
    }
    return 16384;
}

int eu4_live_metal_settings_walk(int count, void *settings) {
    if (settings == nullptr) {
        return 0;
    }
    // A temporary device owned by this probe, released before return. It never
    // reads another object's device property (metal-init-interface.md).
    __strong id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    uint8_t *array = nullptr;
    std::memcpy(&array, static_cast<uint8_t *>(settings) + 8, sizeof array);
    if (array != nullptr && count > 0) {
        uint32_t threshold = 2;
        for (int i = 0; i < count; i++) {
            uint8_t *record = array + static_cast<size_t>(i) * 12;
            uint32_t sample = 0;
            std::memcpy(&sample, record, sizeof sample);
            if (sample > threshold && threshold <= 0x3fffffffu) {
                threshold <<= 1;
            }
            int supported = device != nil && sample == threshold &&
                            [device supportsTextureSampleCount:sample];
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