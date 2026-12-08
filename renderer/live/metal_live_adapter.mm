// Exclusive live Metal adapter (E.3a initialization + E.3b boundary).

#include "metal_live_adapter.h"
#include "metal/internal.h"

#include <array>
#include <climits>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <vector>

#include "adapter_metal_common.h"
#include "sha256.h"

namespace {

constexpr uint32_t kGLTexture2D = 0x0de1u;
constexpr uint32_t kGLFormatRGBA8 = 0x8058u;
constexpr uint32_t kFallbackDimension = 4;
constexpr uint32_t kFallbackRowBytes = 16;
constexpr uint32_t kBackbufferDepthBits = 32;
constexpr uint32_t kBackbufferStencilBits = 8;

constexpr std::array<uint8_t, 64> make_all_ones_pixels() {
    std::array<uint8_t, 64> pixels{};
    pixels.fill(0xffu);
    return pixels;
}
constexpr std::array<uint8_t, 64> kFallbackPixels = make_all_ones_pixels();

#ifdef EU4_LIVE_TESTING
size_t g_active_adapters = 0;
int g_test_fault = 0;  // 1: depth state; 2: fallback descriptor; 3: buffer; 4: texture
uint8_t g_last_buffer_bytes[16] = {};
size_t g_last_buffer_size = 0;
#endif

struct TextureRecord {
    const void *engine_ptr = nullptr;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
};

struct BufferRecord {
    const void *engine_ptr = nullptr;
    uint32_t buffer_index = EU4_NO_BUFFER;
};

void set_reason(char *reason, size_t size, const char *text) {
    if (reason != nullptr && size > 0) std::snprintf(reason, size, "%s", text);
}

void set_reasonf(char *reason, size_t size, const char *format, ...) {
    if (reason == nullptr || size == 0) return;
    va_list args;
    va_start(args, format);
    vsnprintf(reason, size, format, args);
    va_end(args);
}

}  // namespace

struct Eu4LiveMetalAdapter {
    Eu4LiveMetalAdapter() = default;
    Eu4LiveMetalAdapter(const Eu4LiveMetalAdapter &) = delete;
    Eu4LiveMetalAdapter &operator=(const Eu4LiveMetalAdapter &) = delete;

    __strong id<MTLDevice> device = nil;
    __strong id<MTLCommandQueue> queue = nil;
    __strong id<MTLDepthStencilState> depth_state = nil;
    __strong id<MTLCommandBuffer> command = nil;
    Eu4Workload seed = {};
    Eu4MetalResources *resources = nullptr;
    std::vector<BufferRecord> buffers;
    std::vector<TextureRecord> textures;
    uint32_t default_target = EU4_NO_TARGET;
    uint32_t backbuffer_width = 0;
    uint32_t backbuffer_height = 0;
    bool checkpoint_enabled = false;
    bool checkpoint_pending = false;
    char checkpoint_dir[1024] = "";
    Eu4LiveMetalReport report = {};
};

namespace {

Eu4Status remember_reason(Eu4Status status, char *reason, size_t reason_size,
                          const char *text) {
    set_reason(reason, reason_size, text);
    return status;
}

template <typename Record>
bool reserve_record(std::vector<Record> &records) noexcept {
    try {
        records.push_back(Record{});
        return true;
    } catch (...) {
        return false;
    }
}

Eu4Status create_default_target_locked(Eu4LiveMetalAdapter *adapter,
                                       char *reason, size_t reason_size) {
    if (adapter->default_target != EU4_NO_TARGET) return EU4_OK;
    if (adapter->backbuffer_width == 0 || adapter->backbuffer_height == 0) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the default back buffer has no positive extent");
    }
    Eu4Target target = {};
    target.color_texture = -1;
    target.width = adapter->backbuffer_width;
    target.height = adapter->backbuffer_height;
    target.internal_format = kGLFormatRGBA8;
    target.samples = 1;
    target.depth_bits = kBackbufferDepthBits;
    target.stencil_bits = kBackbufferStencilBits;
    for (int i = 0; i < 4; i++) target.color_bits[i] = 8;
    target.initialization = EU4_ATTACHMENT_UNDEFINED;
    uint32_t index = EU4_NO_TARGET;
    int32_t alias = -1;
    Eu4Status status = metal_incremental_create_target(
        adapter->resources, &target, false, &index, &alias, reason, reason_size);
    if (status != EU4_OK) return status;
    adapter->default_target = index;
    return EU4_OK;
}

}  // namespace

Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size) {
    if (out == nullptr) {
        set_reason(reason, reason_size, "no adapter output was supplied");
        return EU4_INVALID_INPUT;
    }
    *out = nullptr;
    if (layer == nil) {
        set_reason(reason, reason_size, "no child-view layer was handed off");
        return EU4_INVALID_INPUT;
    }
    if (config != nullptr && config->checkpoint_enabled &&
        (config->checkpoint_out_dir == nullptr ||
         config->checkpoint_out_dir[0] == '\0')) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint has no output directory");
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
    if (config != nullptr) {
        adapter->checkpoint_enabled = config->checkpoint_enabled;
        adapter->checkpoint_pending = config->checkpoint_enabled;
        if (config->checkpoint_out_dir != nullptr) {
            std::snprintf(adapter->checkpoint_dir, sizeof adapter->checkpoint_dir,
                          "%s", config->checkpoint_out_dir);
        }
    }
    adapter->seed.output_target = EU4_NO_TARGET;
    Eu4Status status = metal_prepare_incremental(device, &adapter->seed, nullptr, 0,
                                                 &adapter->resources, reason, reason_size);
    if (status != EU4_OK) {
        delete adapter;
        return status;
    }
    *out = adapter;
#ifdef EU4_LIVE_TESTING
    ++g_active_adapters;
#endif
    return EU4_OK;
}

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter **adapter_slot) {
    if (adapter_slot == nullptr || *adapter_slot == nullptr) return;
    Eu4LiveMetalAdapter *adapter = *adapter_slot;
    *adapter_slot = nullptr;
    adapter->buffers.clear();
    adapter->textures.clear();
    adapter->command = nil;
    if (adapter->resources != nullptr) {
        metal_release(adapter->resources);
        adapter->resources = nullptr;
    }
    adapter->depth_state = nil;
    adapter->seed = {};
    delete adapter;
#ifdef EU4_LIVE_TESTING
    if (g_active_adapters > 0) --g_active_adapters;
#endif
}

Eu4MetalResources *eu4_live_metal_resources(Eu4LiveMetalAdapter *adapter) {
    return adapter != nullptr ? adapter->resources : nullptr;
}

id<MTLDevice> eu4_live_metal_device(const Eu4LiveMetalAdapter *adapter) {
    return adapter->device;
}

id<MTLCommandQueue> eu4_live_metal_queue(const Eu4LiveMetalAdapter *adapter) {
    return adapter->queue;
}

id<MTLDepthStencilState> eu4_live_metal_depth_state(const Eu4LiveMetalAdapter *adapter) {
    return adapter->depth_state;
}

bool eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                       const Eu4State *state) {
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 1) return false;
#endif
    if (adapter == nullptr || adapter->device == nil || state == nullptr ||
        !state->gl_captured) {
        return false;
    }
    id<MTLDepthStencilState> native =
        metal_new_depth_stencil_state(adapter->device, state, true, true);
    if (native == nil) return false;
    adapter->depth_state = native;
    return true;
}

Eu4Status eu4_live_metal_create_texture(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        const Eu4Texture *texture,
                                        uint32_t *out_index, char *reason,
                                        size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr || texture == nullptr ||
        out_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the texture creation inputs are incomplete");
    }
    *out_index = EU4_NO_TEXTURE_INDEX;
    for (const TextureRecord &record : adapter->textures) {
        if (record.engine_ptr == engine_ptr) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the engine texture header is already registered");
        }
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 4) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected texture creation failure");
    }
#endif
    if (!reserve_record(adapter->textures)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the texture registry could not be reserved");
    }
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = metal_incremental_create_texture(
        adapter->resources, texture, &index, reason, reason_size);
    if (status != EU4_OK) {
        adapter->textures.pop_back();
        return status;
    }
    adapter->textures.back().engine_ptr = engine_ptr;
    adapter->textures.back().texture_index = index;
    *out_index = index;
    return EU4_OK;
}

int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_ptr, uint32_t width,
                                   uint32_t height, uint32_t *texture_index,
                                   char *reason, size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr || texture_index == nullptr ||
        adapter->resources == nullptr || width != kFallbackDimension ||
        height != kFallbackDimension) {
        set_reason(reason, reason_size, "the fallback creation inputs are incomplete or invalid");
        return 1;
    }
    if (eu4_live_metal_lookup_texture(adapter, engine_ptr) != EU4_NO_TEXTURE_INDEX) {
        set_reason(reason, reason_size, "fallback slot unavailable or already reserved");
        return 1;
    }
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
#ifdef EU4_LIVE_TESTING
    // Exercise rollback after the backend rejects the descriptor.
    if (g_test_fault == 2) texture.level_count = 0;
#endif
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = eu4_live_metal_create_texture(
        adapter, engine_ptr, &texture, &index, reason, reason_size);
    if (status != EU4_OK) return 1;
    *texture_index = index;
    return 0;
}

uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_header) {
    if (adapter == nullptr || engine_header == nullptr) return EU4_NO_TEXTURE_INDEX;
    for (const TextureRecord &record : adapter->textures) {
        if (record.engine_ptr == engine_header) return record.texture_index;
    }
    return EU4_NO_TEXTURE_INDEX;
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
            if (sample > threshold && threshold <= (INT32_MAX >> 1)) threshold <<= 1;
            int supported = device != nil && sample > 0 && sample == threshold &&
                            [device supportsTextureSampleCount:(NSUInteger)sample];
            record[4] = supported ? 1 : 0;
        }
    }
    uint8_t one = 1;
    uint32_t anisotropy = 0, constant = 0x400;
    uint64_t span = 0x30000000300ULL;
    std::memcpy(static_cast<uint8_t *>(settings) + 0x10, &one, 1);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x14, &anisotropy, sizeof anisotropy);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x18, &span, sizeof span);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x20, &constant, sizeof constant);
    return 0;
}

void eu4_live_metal_set_backbuffer_size(Eu4LiveMetalAdapter *adapter,
                                        uint32_t width, uint32_t height) {
    if (adapter == nullptr) return;
    adapter->backbuffer_width = width;
    adapter->backbuffer_height = height;
}

Eu4Status eu4_live_metal_default_target(Eu4LiveMetalAdapter *adapter,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size) {
    if (adapter == nullptr || out_target_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the default target inputs are incomplete");
    }
    *out_target_index = EU4_NO_TARGET;
    Eu4Status status = create_default_target_locked(adapter, reason, reason_size);
    if (status != EU4_OK) return status;
    *out_target_index = adapter->default_target;
    return EU4_OK;
}

Eu4Status eu4_live_metal_create_buffer(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *out_index,
                                       char *reason, size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr || out_index == nullptr ||
        (payload.size != 0 && payload.data == nullptr)) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the buffer creation inputs are incomplete");
    }
    *out_index = EU4_NO_BUFFER;
    for (const BufferRecord &record : adapter->buffers) {
        if (record.engine_ptr == engine_ptr) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the engine buffer header is already registered");
        }
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 3) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected buffer creation failure");
    }
#endif
#ifdef EU4_LIVE_TESTING
    g_last_buffer_size = payload.size < sizeof g_last_buffer_bytes
                             ? payload.size : sizeof g_last_buffer_bytes;
    if (g_last_buffer_size > 0) {
        std::memcpy(g_last_buffer_bytes, payload.data, g_last_buffer_size);
    }
#endif
    if (!reserve_record(adapter->buffers)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the buffer registry could not be reserved");
    }
    uint32_t index = EU4_NO_BUFFER;
    Eu4Status status = metal_incremental_create_buffer(
        adapter->resources, payload, index_buffer, &index, reason, reason_size);
    if (status != EU4_OK) {
        adapter->buffers.pop_back();
        return status;
    }
    adapter->buffers.back().engine_ptr = engine_ptr;
    adapter->buffers.back().buffer_index = index;
    *out_index = index;
    return EU4_OK;
}

uint32_t eu4_live_metal_lookup_buffer(const Eu4LiveMetalAdapter *adapter,
                                      const void *engine_ptr) {
    if (adapter == nullptr || engine_ptr == nullptr) return EU4_NO_BUFFER;
    for (const BufferRecord &record : adapter->buffers) {
        if (record.engine_ptr == engine_ptr) return record.buffer_index;
    }
    return EU4_NO_BUFFER;
}

Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size) {
    if (adapter == nullptr || op == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "no operation was supplied");
    }
    if (adapter->command == nil) {
        adapter->command = [adapter->queue commandBuffer];
        if (adapter->command == nil) {
            adapter->report.terminal_failure = true;
            return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                                   "no Metal command buffer is available");
        }
    }
    Eu4Status status = metal_incremental_execute(adapter->resources, op,
                                                 adapter->command, reason,
                                                 reason_size);
    if (status != EU4_OK) {
        if (status == EU4_EXECUTION_ERROR) adapter->report.terminal_failure = true;
        return status;
    }
    adapter->report.ops_executed++;
    return EU4_OK;
}

Eu4Status eu4_live_metal_destroy_buffer(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr, char *reason,
                                        size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the buffer retirement inputs are incomplete");
    }
    for (size_t i = 0; i < adapter->buffers.size(); i++) {
        if (adapter->buffers[i].engine_ptr != engine_ptr) continue;
        const uint32_t index = adapter->buffers[i].buffer_index;
        Eu4Operation operation = {};
        operation.kind = EU4_OP_BUFFER_DESTROY;
        operation.value.buffer_destroy.buffer = index;
        Eu4Status status = eu4_live_metal_submit_op(adapter, &operation, reason,
                                                    reason_size);
        if (status != EU4_OK) return status;
        adapter->buffers.erase(adapter->buffers.begin() + (long)i);
        return EU4_OK;
    }
    return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                           "the engine buffer header is not registered");
}

bool eu4_live_metal_checkpoint_selected(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || !adapter->checkpoint_enabled ||
        !adapter->checkpoint_pending) {
        return false;
    }
    adapter->checkpoint_pending = false;
    return true;
}

Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size) {
    if (adapter == nullptr || label == nullptr || label[0] == '\0') {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint label is missing");
    }
    if (adapter->checkpoint_dir[0] == '\0') {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint output directory is missing");
    }
    if (adapter->command == nil) {
        adapter->report.terminal_failure = true;
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the checkpoint has no associated command buffer");
    }
    if (target_index != adapter->default_target) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint target is not the default target");
    }
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(adapter->resources, target_index,
                                              adapter->command, &texture, reason,
                                              reason_size);
    if (status != EU4_OK) return status;
    status = eu4_metal_submit_command(adapter->command, reason, reason_size);
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    status = metal_incremental_complete(adapter->resources, adapter->command,
                                        reason, reason_size);
    adapter->command = nil;
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    char name[64];
    std::snprintf(name, sizeof name, "checkpoint-%s.bgra", label);
    char digest[65] = {0};
    status = eu4_metal_readback_target(
        texture, adapter->backbuffer_width, adapter->backbuffer_height,
        adapter->checkpoint_dir, name, digest, reason, reason_size);
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    adapter->report.checkpoint_reached = true;
    adapter->report.checkpoint_width = adapter->backbuffer_width;
    adapter->report.checkpoint_height = adapter->backbuffer_height;
    std::snprintf(adapter->report.checkpoint_image,
                  sizeof adapter->report.checkpoint_image, "%s", name);
    std::snprintf(adapter->report.checkpoint_image_sha256,
                  sizeof adapter->report.checkpoint_image_sha256, "%s", digest);
    return EU4_OK;
}

void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out) {
    if (out == nullptr) return;
    if (adapter == nullptr) {
        *out = Eu4LiveMetalReport{};
        return;
    }
    *out = adapter->report;
}

#ifdef EU4_LIVE_TESTING
size_t eu4_live_test_active_adapters(void) { return g_active_adapters; }
void eu4_live_test_set_fault(int stage) { g_test_fault = stage; }
size_t eu4_live_test_last_buffer_bytes(uint8_t *out, size_t capacity) {
    const size_t count = g_last_buffer_size < capacity ? g_last_buffer_size : capacity;
    if (out != nullptr && count > 0) std::memcpy(out, g_last_buffer_bytes, count);
    return count;
}
#endif
