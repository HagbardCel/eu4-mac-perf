// Exclusive live Metal adapter (E.3a initialization + E.3b boundary).

#include "metal_live_adapter.h"
#include "metal/internal.h"

#include <array>
#include <climits>
#include <cstdarg>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <new>
#include <vector>

#include "adapter_io.h"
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
int g_test_fault = 0;  // 1: fail depth creation; 2: reject fallback descriptor after reservation
#endif

struct TextureRecord {
    const void *engine_ptr = nullptr;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
};

/* One 0x44-style engine texture/target header. A sampleable target carries the
 * alias texture index; retirement removes both identities. */
struct BufferRecord {
    const void *engine_ptr = nullptr;
    uint32_t buffer_index = EU4_NO_BUFFER;
};

struct TargetRecord {
    const void *engine_ptr = nullptr;   /* nullptr is the default back buffer */
    uint32_t target_index = EU4_NO_TARGET;
    int32_t texture_index = -1;
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t ops_seen = 0;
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
    TextureRecord fallback = {};
    std::vector<BufferRecord> buffers;
    std::vector<TextureRecord> textures;
    std::vector<TargetRecord> targets;
    uint32_t default_target = EU4_NO_TARGET;
    uint32_t backbuffer_width = 0;
    uint32_t backbuffer_height = 0;
    Eu4LiveCheckpointSelector selector = {};
    char checkpoint_dir[1024] = "";
    uint32_t checkpoint_matches = 0;
    Eu4LiveMetalReport report = {};
};

namespace {

Eu4Status remember_reason(Eu4Status status, char *reason, size_t reason_size,
                          const char *text) {
    set_reason(reason, reason_size, text);
    return status;
}

TargetRecord *find_target(Eu4LiveMetalAdapter *adapter, const void *engine_ptr,
                          bool allow_default) {
    for (TargetRecord &record : adapter->targets) {
        if (record.engine_ptr != engine_ptr) continue;
        if (!allow_default && engine_ptr == nullptr) continue;
        return &record;
    }
    return nullptr;
}

const TargetRecord *find_target(const Eu4LiveMetalAdapter *adapter,
                                const void *engine_ptr) {
    for (const TargetRecord &record : adapter->targets) {
        if (record.engine_ptr == engine_ptr) return &record;
    }
    return nullptr;
}

Eu4Status create_default_target(Eu4LiveMetalAdapter *adapter, char *reason,
                                size_t reason_size) {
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
    TargetRecord record;
    record.engine_ptr = nullptr;
    record.target_index = index;
    record.texture_index = alias;
    record.width = target.width;
    record.height = target.height;
    adapter->targets.push_back(record);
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
    if (config != nullptr && config->checkpoint.enabled &&
        (config->checkpoint_out_dir == nullptr ||
         config->checkpoint_out_dir[0] == '\0')) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint selector has no output directory");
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
        adapter->selector = config->checkpoint;
        if (config->checkpoint_out_dir != nullptr) {
            std::snprintf(adapter->checkpoint_dir, sizeof adapter->checkpoint_dir,
                          "%s", config->checkpoint_out_dir);
        }
    }
    if (adapter->selector.match_ordinal == 0) adapter->selector.match_ordinal = 1;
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
    adapter->targets.clear();
    adapter->fallback = {};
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
    if (adapter->fallback.engine_ptr != nullptr) {
        set_reason(reason, reason_size, "fallback slot unavailable or already reserved");
        return 1;
    }
    adapter->fallback.engine_ptr = engine_ptr;
    adapter->fallback.texture_index = EU4_NO_TEXTURE_INDEX;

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
    // Exercise rollback after canonical texture admission rejects the descriptor.
    if (g_test_fault == 2) texture.level_count = 0;
#endif
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = metal_incremental_create_texture(
        adapter->resources, &texture, &index, reason, reason_size);
    if (status != EU4_OK) {
        adapter->fallback = {};
        return 1;
    }
    adapter->fallback.texture_index = index;
    *texture_index = index;
    return 0;
}

uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_header) {
    if (adapter == nullptr || engine_header == nullptr) return EU4_NO_TEXTURE_INDEX;
    for (const TextureRecord &record : adapter->textures) {
        if (record.engine_ptr == engine_header) return record.texture_index;
    }
    if (adapter->fallback.engine_ptr != engine_header) return EU4_NO_TEXTURE_INDEX;
    return adapter->fallback.texture_index;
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
    if (eu4_live_metal_lookup_texture(adapter, engine_ptr) != EU4_NO_TEXTURE_INDEX) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the engine texture header is already registered");
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 5) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected texture creation failure");
    }
#endif
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    Eu4Status status = metal_incremental_create_texture(
        adapter->resources, texture, &index, reason, reason_size);
    if (status != EU4_OK) return status;
    TextureRecord record;
    record.engine_ptr = engine_ptr;
    record.texture_index = index;
    adapter->textures.push_back(record);
    *out_index = index;
    return EU4_OK;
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
    if (g_test_fault == 4) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected buffer creation failure");
    }
#endif
    uint32_t index = EU4_NO_BUFFER;
    Eu4Status status = metal_incremental_create_buffer(
        adapter->resources, payload, index_buffer, &index, reason, reason_size);
    if (status != EU4_OK) return status;
    BufferRecord record;
    record.engine_ptr = engine_ptr;
    record.buffer_index = index;
    adapter->buffers.push_back(record);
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

Eu4Status eu4_live_metal_resolve_target(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size) {
    if (adapter == nullptr || out_target_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the target lookup inputs are incomplete");
    }
    *out_target_index = EU4_NO_TARGET;
    if (engine_ptr == nullptr) {
        Eu4Status status = create_default_target(adapter, reason, reason_size);
        if (status != EU4_OK) return status;
        *out_target_index = adapter->default_target;
        return EU4_OK;
    }
    const TargetRecord *record = find_target(adapter, engine_ptr);
    if (record == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the engine target header is not registered");
    }
    *out_target_index = record->target_index;
    return EU4_OK;
}

Eu4Status eu4_live_metal_create_target(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr,
                                       const Eu4Target *target, bool sampleable,
                                       uint32_t *out_target_index,
                                       int32_t *out_color_texture_index,
                                       char *reason, size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr || target == nullptr ||
        out_target_index == nullptr || out_color_texture_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the target creation inputs are incomplete");
    }
    *out_target_index = EU4_NO_TARGET;
    *out_color_texture_index = -1;
    if (target->color_texture != -1) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "a created target cannot already carry a texture index");
    }
    if (find_target(adapter, engine_ptr) != nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the engine target header is already registered");
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 3) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected target creation failure");
    }
#endif
    uint32_t index = EU4_NO_TARGET;
    int32_t alias = -1;
    const Eu4Target descriptor = *target;
    Eu4Status status = metal_incremental_create_target(
        adapter->resources, &descriptor, sampleable, &index, &alias, reason,
        reason_size);
    if (status != EU4_OK) return status;
    TargetRecord record;
    record.engine_ptr = engine_ptr;
    record.target_index = index;
    record.texture_index = alias;
    record.width = descriptor.width;
    record.height = descriptor.height;
    adapter->targets.push_back(record);
    *out_target_index = index;
    *out_color_texture_index = alias;
    return EU4_OK;
}

Eu4Status eu4_live_metal_destroy_texture_or_target(Eu4LiveMetalAdapter *adapter,
                                                   const void *engine_ptr,
                                                   char *reason,
                                                   size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the target retirement inputs are incomplete");
    }
    TargetRecord *record = find_target(adapter, engine_ptr, false);
    if (record == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the engine target header is not registered");
    }
    Eu4Status status = metal_incremental_destroy_target(
        adapter->resources, record->target_index, reason, reason_size);
    if (status != EU4_OK) return status;
    const uint32_t retired = record->target_index;
    for (size_t i = 0; i < adapter->targets.size(); i++) {
        if (adapter->targets[i].target_index == retired) {
            adapter->targets.erase(adapter->targets.begin() + (long)i);
            break;
        }
    }
    return EU4_OK;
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
    if (op->kind == EU4_OP_CLEAR || op->kind == EU4_OP_DRAW) {
        const uint32_t target = op->kind == EU4_OP_CLEAR ? op->value.clear.target
                                                         : op->value.draw.target;
        for (TargetRecord &record : adapter->targets) {
            if (record.target_index == target) {
                record.ops_seen++;
                break;
            }
        }
    }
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

bool eu4_live_metal_checkpoint_selected(Eu4LiveMetalAdapter *adapter,
                                        Eu4OperationKind kind,
                                        Eu4LiveTargetRole role, bool *omit) {
    if (omit != nullptr) *omit = false;
    if (adapter == nullptr || !adapter->selector.enabled ||
        adapter->selector.op_kind != kind ||
        (adapter->selector.target_role != EU4_LIVE_TARGET_ANY &&
         adapter->selector.target_role != role)) {
        return false;
    }
    adapter->checkpoint_matches++;
    if (adapter->checkpoint_matches != adapter->selector.match_ordinal) return false;
    if (omit != nullptr) *omit = adapter->selector.omit_selected_op;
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
    TargetRecord *record = nullptr;
    for (TargetRecord &candidate : adapter->targets) {
        if (candidate.target_index == target_index) {
            record = &candidate;
            break;
        }
    }
    if (record == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the checkpoint target is not registered");
    }
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(adapter->resources, target_index,
                                              adapter->command, &texture, reason,
                                              reason_size);
    if (status != EU4_OK) return status;
    [adapter->command commit];
    [adapter->command waitUntilCompleted];
    if (adapter->command.status != MTLCommandBufferStatusCompleted) {
        adapter->report.terminal_failure = true;
        set_reasonf(reason, reason_size, "checkpoint command buffer status %ld",
                    (long)adapter->command.status);
        return EU4_EXECUTION_ERROR;
    }
    if (adapter->command.error != nil) {
        adapter->report.terminal_failure = true;
        set_reasonf(reason, reason_size, "checkpoint command buffer error: %s",
                    adapter->command.error.localizedDescription.UTF8String);
        return EU4_EXECUTION_ERROR;
    }
    status = metal_incremental_complete(adapter->resources, adapter->command,
                                        reason, reason_size);
    adapter->command = nil;
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    if (texture == nil || texture.storageMode != MTLStorageModeShared ||
        texture.width != record->width || texture.height != record->height) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the colour target is not directly readable");
    }
    const size_t bytes = (size_t)record->width * record->height * 4u;
    uint8_t *pixels = (uint8_t *)calloc(bytes, 1);
    if (pixels == nullptr) {
        adapter->report.terminal_failure = true;
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "out of memory for the checkpoint readback");
    }
    [texture getBytes:pixels bytesPerRow:(NSUInteger)record->width * 4u
          fromRegion:MTLRegionMake2D(0, 0, record->width, record->height)
         mipmapLevel:0];
    char name[64];
    std::snprintf(name, sizeof name, "checkpoint-%s.bgra", label);
    char digest[65] = {0};
    if (!eu4_sha256_bytes(pixels, bytes, digest)) {
        free(pixels);
        adapter->report.terminal_failure = true;
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "cannot bind the checkpoint image");
    }
    status = write_named(adapter->checkpoint_dir, name, pixels, bytes, reason,
                         reason_size);
    free(pixels);
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    adapter->report.checkpoint_reached = true;
    adapter->report.checkpoint_width = record->width;
    adapter->report.checkpoint_height = record->height;
    std::snprintf(adapter->report.checkpoint_image,
                  sizeof adapter->report.checkpoint_image, "%s", name);
    std::snprintf(adapter->report.checkpoint_image_sha256,
                  sizeof adapter->report.checkpoint_image_sha256, "%s", digest);
    std::snprintf(adapter->report.checkpoint_kind,
                  sizeof adapter->report.checkpoint_kind, "%s",
                  record->ops_seen <= 1 ? "integration" : "causal");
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
#endif
