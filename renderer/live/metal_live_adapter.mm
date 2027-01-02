// Exclusive live Metal adapter (E.3a initialization + E.3b boundary).

#include "metal_live_adapter.h"
#include "metal/internal.h"

#include <array>
#include <chrono>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <vector>

#include "adapter_metal_common.h"
#include "../draw_semantics.h"
#include "metal/shader_translate.h"
#include "engine/gfx_draw.hpp"
#include "process_identity.h"
#include "sha256.h"
#include <memory>
#include "workload_io.h"
#include "workload_write.h"
#include "adapter_io.h"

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
#endif

struct TextureRecord {
    const void *engine_ptr = nullptr;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
    bool projected = false;
};

struct BufferRecord {
    const void *engine_ptr = nullptr;
    uint32_t buffer_index = EU4_NO_BUFFER;
    bool index_buffer = false;
};

struct TargetRecord {
    const void *engine_ptr = nullptr;
    uint32_t target_index = EU4_NO_TARGET;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
};

constexpr size_t kPreparedProgramCap = 16;
struct PreparedProgram {
    Eu4MetalProgram program = {};
    char engine_attributes_sha256[65] = "";
};

struct ShaderProgramVariant {
    uint32_t flip_v_mask = 0;
    uint32_t program_index = EU4_NO_PROGRAM;
    const Eu4MetalProgram *program = nullptr;
    Eu4TranslatedProgram *translated = nullptr;
};

struct ShaderRecord {
    void *header = nullptr;
    uint8_t *vertex = nullptr;
    size_t vertex_size = 0;
    char vertex_sha256[65] = "";
    uint8_t *fragment = nullptr;
    size_t fragment_size = 0;
    char fragment_sha256[65] = "";
    uint32_t program_index = EU4_NO_PROGRAM;
    const Eu4MetalProgram *program = nullptr;
    Eu4TranslatedProgram *translated = nullptr;
    std::vector<Eu4ShaderAttributeInput> attributes;
    bool attributes_set = false;
    std::vector<ShaderProgramVariant> variants;
    eu4::re::gfx::GfxRetainedUniforms retained_uniforms = {};
    bool reserved = false;
    bool linked = false;
    bool layout_written = false;
};

void release_shader_stages(ShaderRecord &record) {
    free(record.vertex);
    free(record.fragment);
    record.vertex = nullptr;
    record.fragment = nullptr;
    record.vertex_size = 0;
    record.fragment_size = 0;
    eu4_translated_program_free(record.translated);
    record.translated = nullptr;
    for (ShaderProgramVariant &variant : record.variants) {
        eu4_translated_program_free(variant.translated);
    }
    record.variants.clear();
    record.attributes.clear();
    record.attributes_set = false;
    record.program = nullptr;
}

void set_reason(char *reason, size_t size, const char *text) {
    if (reason != nullptr && size > 0) std::snprintf(reason, size, "%s", text);
}

}  // namespace

struct MetalWorkloadCapture : Eu4CanonicalCapture {
    NSMutableArray *buffer_ids = [NSMutableArray array];
    NSMutableArray *texture_ids = [NSMutableArray array];
    NSMutableArray *observations = [NSMutableArray array];
    NSString *deferred_problem = nil;
};

struct Eu4LiveMetalAdapter;
void eu4_live_metal_clear_prepared(Eu4LiveMetalAdapter *adapter);

struct Eu4LiveMetalAdapter {
    Eu4LiveMetalAdapter() = default;
    Eu4LiveMetalAdapter(const Eu4LiveMetalAdapter &) = delete;
    Eu4LiveMetalAdapter &operator=(const Eu4LiveMetalAdapter &) = delete;

    __strong id<MTLDevice> device = nil;
    __strong id<MTLCommandQueue> queue = nil;
    __strong CAMetalLayer *layer = nil;
    __strong id<MTLDepthStencilState> depth_state = nil;
    __strong id<MTLCommandBuffer> command = nil;
    Eu4Workload seed = {};
    Eu4MetalResources *resources = nullptr;
    std::vector<BufferRecord> buffers;
    std::vector<TextureRecord> textures;
    std::vector<TargetRecord> targets;
    std::array<Eu4LiveMetalTextureBinding, EU4_LIVE_MAX_TEXTURE_UNITS>
        texture_bindings = {};
    std::vector<ShaderRecord> shaders;
    std::vector<PreparedProgram> prepared;
    bool prepared_loaded = false;
    char prepared_association_sha256[65] = "";
    __strong NSMutableArray *prepared_retained = nil;
    uint32_t default_target = EU4_NO_TARGET;
    uint32_t fallback_texture = EU4_NO_TEXTURE_INDEX;
    uint32_t bound_index_buffer = EU4_NO_BUFFER;
    uint32_t backbuffer_samples = 1;
    uint32_t backbuffer_width = 0;
    uint32_t backbuffer_height = 0;
    char checkpoint_dir[1024] = "";
    Eu4LiveMetalConfig capture = {};
    uint64_t captured_bytes = 0;
    uint32_t clear_invocations = 0;
    uint64_t capture_started_ms = 0;
    bool capture_window_started = false;
    uint32_t resolve_count = 0;
    Eu4LiveMetalExperiment experiment = EU4_LIVE_METAL_EXPERIMENT_INVALID;
    bool direct_active = false, direct_completed = false;
    bool direct_transition = false;
    uint32_t direct_window_count = 0, direct_window_start = 0;
    uint64_t direct_window_caller = 0;
    Eu4LiveMetalReport report = {};
    std::unique_ptr<MetalWorkloadCapture> journal;
};

namespace {

Eu4Status remember_reason(Eu4Status status, char *reason, size_t reason_size,
                          const char *text) {
    set_reason(reason, reason_size, text);
    return status;
}

uint32_t canonical_texture_format(id<MTLTexture> texture) {
    if (texture == nil) return 0;
    switch (texture.pixelFormat) {
        case MTLPixelFormatBGRA8Unorm:
        case MTLPixelFormatRGBA8Unorm:
            return 0x8058u;
        case MTLPixelFormatBGRA8Unorm_sRGB:
        case MTLPixelFormatRGBA8Unorm_sRGB:
            return 0x8C43u;
        case MTLPixelFormatR32Float:
            return 0x822Eu;
        default:
            return 0;
    }
}

bool image_digest(id<MTLBuffer> buffer, uint32_t width, uint32_t height,
                  NSString *layout, bool flip_rows, char out[65]) {
    if (buffer == nil || buffer.contents == NULL || layout == nil) return false;
    return eu4_sha256_image(buffer.contents, buffer.length, width, height,
                            [layout isEqual:@"BGRA8"], flip_rows, out);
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

bool direct_single_clear_pending(const Eu4LiveMetalAdapter *a) {
    return a->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
           a->capture.direct_clear &&
           (!a->capture.direct_has_submissions || a->capture.direct_submissions == 1) &&
           !a->direct_active && !a->direct_completed;
}

void capture_problem(Eu4LiveMetalAdapter *a, NSString *problem) {
    // Defer pre-window overflow inside the single journal error owner so a
    // full-color single clear can project its minimal workload; partial,
    // masked, and multi-submission captures still fail closed.
    if (a->journal && direct_single_clear_pending(a) &&
        ([problem isEqual:@"byte_limit"] ||
         [problem isEqual:@"predecessor operation limit"])) {
        auto &j = *a->journal;
        if (!j.deferred_problem) {
            j.deferred_problem = problem;
            [j.payloads removeAllObjects];
            [j.resources removeAllObjects];
            [j.operations removeAllObjects];
            j.bytes = 0;
        }
        j.projection_error = nil;
        return;
    }
    if (a->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        !a->direct_completed) {
        a->report.direct_failed = true;
        a->direct_active = false;
        a->direct_completed = true;
        a->direct_transition = true;
    }
    if (!a->journal) return;
    std::snprintf(a->report.workload_problem, sizeof a->report.workload_problem, "%s",
                  problem.UTF8String);
    a->journal.reset();
}

uint64_t steady_ms() {
    return static_cast<uint64_t>(
        std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now().time_since_epoch()).count());
}

void start_capture_window(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || adapter->capture_window_started) return;
    adapter->capture_started_ms = steady_ms();
    adapter->capture_window_started = true;
}

bool capture_timed_out(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || !adapter->capture_window_started ||
        adapter->capture.duration_ms == 0) return false;
    if (steady_ms() - adapter->capture_started_ms < adapter->capture.duration_ms)
        return false;
    adapter->report.deadline_exceeded = true;
    if (adapter->journal || adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT)
        capture_problem(adapter, @"duration_limit");
    return true;
}

NSString *capture_payload(MetalWorkloadCapture &journal, NSString *id_, Eu4Bytes bytes) {
    return retain_resource(journal.resources, journal.payloads, id_, resource_path(id_), bytes,
                           nil, &journal) ? id_ : nil;
}

void capture_target(Eu4LiveMetalAdapter *a, uint32_t index, Eu4Target target, int32_t texture) {
    if (!a->journal) return;
    auto &j = *a->journal;
    if (index != j.targets.count || (texture >= 0 && (NSUInteger)texture != j.texture_ids.count)) {
        capture_problem(a, @"target allocation identity is not contiguous");
        return;
    }
    NSMutableDictionary *definition = target_description(&target);
    definition[@"id"] = numbered(@"target", index);
    definition[@"initialization"] = @"undefined";
    if (texture >= 0) {
        NSString *name = numbered(@"texture", texture);
        definition[@"color_texture"] = name;
        [j.texture_ids addObject:name];
        [j.textures addObject:@{@"id": name, @"target": @0x0de1, @"base_level": @0,
                               @"max_level": @0, @"levels": @[]}];
    }
    [j.targets addObject:definition];
}

void capture_texture(Eu4LiveMetalAdapter *a, uint32_t index, const Eu4Texture &texture) {
    if (!a->journal) return;
    auto &j = *a->journal;
    const bool cube = texture.target == 0x8513u;
    if (index != j.texture_ids.count ||
        (texture.target != 0x0de1u && !cube)) {
        capture_problem(a, @"texture allocation is outside the canonical capture domain");
        return;
    }
    NSString *name = numbered(@"texture", index);
    [j.texture_ids addObject:name];
    if (j.deferred_problem != nil) return;
    NSMutableArray *levels = [NSMutableArray array];
    for (size_t i = 0; i < texture.level_count; ++i) {
        const auto &level = texture.levels[i];
        NSString *layout = layout_name(level.layout);
        if (!layout) {
            capture_problem(a, @"unsupported native texture payload");
            return;
        }
        NSMutableDictionary *record = [@{
            @"level": @(level.level), @"width": @(level.width),
            @"height": @(level.height), @"internal_format": @(level.internal_format),
            @"layout": layout, @"compressed": @(level.compressed ? YES : NO),
            @"row_stride": @(level.row_stride)} mutableCopy];
        if (cube) {
            NSMutableArray *faces = [NSMutableArray array];
            for (uint32_t face = 0; face < EU4_MAX_CUBE_FACES; ++face) {
                NSString *identity = [NSString stringWithFormat:@"%@-face%u",
                                      numbered(name, i), face];
                NSString *data = capture_payload(j, identity,
                                                 level.faces[face]);
                if (!data) {
                    capture_problem(a, j.projection_error ?: @"unsupported native texture payload");
                    return;
                }
                [faces addObject:@{@"face": @(face), @"data": data}];
            }
            record[@"faces"] = faces;
        } else {
            NSString *data = capture_payload(j, numbered(name, i), level.data);
            if (!data) {
                capture_problem(a, j.projection_error ?: @"unsupported native texture payload");
                return;
            }
            record[@"data"] = data;
        }
        [levels addObject:record];
    }
    [j.textures addObject:@{@"id": name, @"target": @(texture.target),
        @"base_level": @(texture.base_level), @"max_level": @(texture.max_level), @"levels": levels}];
}

void capture_program(Eu4LiveMetalAdapter *a, uint32_t index, const Eu4Program &source,
                     const Eu4MetalProgram *program_meta) {
    if (!a->journal) return;
    auto &j = *a->journal;
    if (index != j.programs.count) {
        capture_problem(a, @"program identity is outside the capture");
        return;
    }
    NSString *program_id = numbered(@"program", index);
    [j.programs addObject:@{@"id": program_id}];
    if (j.deferred_problem != nil) return;
    NSString *vertex = capture_payload(j, numbered(@"vertex", index), source.vertex);
    NSString *fragment = capture_payload(j, numbered(@"fragment", index), source.fragment);
    if (!vertex || !fragment) {
        capture_problem(a, j.projection_error ?: @"program identity is outside the capture");
        return;
    }
    if (program_meta == nullptr) {
        capture_problem(a, @"program translation inputs were not retained");
        return;
    }
    NSMutableArray *attributes = [NSMutableArray array];
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX; location++) {
        const Eu4MetalAttribute &attribute = program_meta->attributes[location];
        if (attribute.components == 0) continue;
        [attributes addObject:@{@"name": text(attribute.name),
                                @"location": @(location),
                                @"components": @(attribute.components)}];
    }
    NSMutableArray *samplers = [NSMutableArray array];
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const Eu4MetalSampler &sampler = program_meta->samplers[unit];
        if (sampler.name[0] == 0) continue;
        [samplers addObject:@{@"name": text(sampler.name), @"unit": @(unit),
                              @"flip_v": @(sampler.flip_v ? YES : NO)}];
    }
    j.programs[(NSUInteger)index] = @{@"id": program_id,
        @"vertex": @{@"source": vertex}, @"fragment": @{@"source": fragment},
        @"translation": @{@"attributes": attributes, @"samplers": samplers}};
}
void capture_operation(Eu4LiveMetalAdapter *a, const Eu4Operation &op,
                       const Eu4MetalProgram *resolved) {
    if (!a->journal) return;
    auto &j = *a->journal;
    if (j.deferred_problem != nil) return;
    const uint32_t operation_limit =
        a->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT
            ? 100000u : a->capture.workload_operations;
    if (j.operations.count >= operation_limit) {
        capture_problem(a, a->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT
                               ? (a->direct_active ? @"selected window operation limit"
                                                   : @"predecessor operation limit")
                               : @"operation limit");
        return;
    }
    NSDictionary *record = nil;
    switch (op.kind) {
    case EU4_OP_DRAW: {
        Eu4DrawOperation d = op.value.draw;
        const Eu4MetalProgram *program = resolved;
        std::vector<Eu4Uniform> normalized;
        if (program != nullptr && d.uniforms != nullptr) {
            normalized.assign(d.uniforms, d.uniforms + d.uniform_count);
            for (Eu4Uniform &uniform : normalized) {
                for (size_t i = 0; i < program->uniform_count; ++i) {
                    const Eu4MetalUniform &member = program->uniforms[i];
                    if (!eu4_uniform_name_matches(uniform.name, member.name,
                                                  member.array_length > 0) ||
                        uniform.rows != member.components || uniform.columns != 1)
                        continue;
                    if (member.array_length == 0) {
                        if (uniform.elements != 1) {
                            capture_problem(a, @"scalar uniform carries extra elements");
                            return;
                        }
                        break;
                    }
                    if (uniform.elements <= member.captured_elements) break;
                    uniform.elements = member.captured_elements;
                    uniform.data.size = (size_t)uniform.elements * uniform.rows *
                                        uniform.columns * sizeof(float);
                    break;
                }
            }
            d.uniforms = normalized.data();
        }
        // The native admission already checked the live descriptors and their indices.
        NSMutableDictionary *draw = [canonical_draw(&d, j.buffer_ids, j.texture_ids,
                                                     j.resources, j.payloads, &j) mutableCopy];
        [draw addEntriesFromDictionary:@{@"kind": @"draw", @"target": numbered(@"target", d.target),
                                         @"program": numbered(@"program", d.program)}];
        record = draw;
        break;
    }
    case EU4_OP_CLEAR:
        record = canonical_clear(op.value.clear, numbered(@"target", op.value.clear.target));
        break;
    case EU4_OP_TRANSFER: {
        const auto &t = op.value.transfer;
        NSMutableDictionary *transfer = canonical_transfer(t, numbered(@"target", t.source_target));
        if (t.dst_is_texture) {
            transfer[@"destination_texture"] = numbered(@"texture", t.destination_texture);
            transfer[@"destination_level"] = @(t.destination_level);
        } else transfer[@"destination_target"] = numbered(@"target", t.destination_target);
        record = transfer;
        break;
    }
    case EU4_OP_BUFFER_UPDATE: {
        const auto &u = op.value.buffer_update;
        NSString *data = capture_payload(j, numbered(@"cpu-write", j.operations.count), u.data);
        if (data) record = @{@"kind": @"buffer_update", @"buffer": numbered(@"buffer", u.buffer),
                             @"offset": @(u.offset), @"data": data};
        break;
    }
    case EU4_OP_TEXTURE_UPDATE: {
        const auto &u = op.value.texture_update;
        NSString *data = capture_payload(j, numbered(@"cpu-write", j.operations.count), u.data);
        if (data) record = @{@"kind": @"texture_update", @"texture": numbered(@"texture", u.texture),
                             @"level": @(u.level), @"data": data};
        break;
    }
    case EU4_OP_BUFFER_DESTROY:
        record = @{@"kind": @"buffer_destroy", @"buffer": numbered(@"buffer", op.value.buffer_destroy.buffer)};
        break;
    case EU4_OP_TEXTURE_DESTROY:
        record = @{@"kind": @"texture_destroy", @"texture": numbered(@"texture", op.value.texture_destroy.texture)};
        break;
    case EU4_OP_FRAME:
        record = @{@"kind": @"frame"};
        break;
    default: break;
    }
    if (!record) capture_problem(a, j.projection_error ?: @"unrepresented native operation");
    else [j.operations addObject:record];
}

void publish_workload(Eu4LiveMetalAdapter *a, uint32_t target) {
    if (!a->journal) return;
    auto &j = *a->journal;
    j.output = numbered(@"target", target);
    NSData *manifest = [NSJSONSerialization dataWithJSONObject:canonical_workload(j)
                                    options:NSJSONWritingSortedKeys error:NULL];
    if (!manifest) {
        capture_problem(a, @"workload serialization");
        return;
    }
    NSData *observations = eu4_observation_manifest(manifest, j.observations);
    if (!observations || !eu4_retained_bytes_fit(
            j.byte_limit, j.bytes, manifest.length + observations.length)) {
        capture_problem(a, @"workload or observation byte limit");
        return;
    }
    NSString *out = @(a->checkpoint_dir);
    NSString *blobs = [out stringByAppendingPathComponent:@"blobs"];
    char reason[128] = {};
    if (![[NSFileManager defaultManager] createDirectoryAtPath:blobs withIntermediateDirectories:NO
                                                    attributes:nil error:NULL]) {
        capture_problem(a, @"cannot create the workload payload directory");
        return;
    }
    for (NSString *path in j.payloads) {
        NSData *bytes = j.payloads[path];
        if (write_named(a->checkpoint_dir, path.UTF8String, bytes.bytes, bytes.length,
                        reason, sizeof reason) != EU4_OK) {
            capture_problem(a, @(reason));
            return;
        }
    }
    if (write_named(a->checkpoint_dir, "workload.json", manifest.bytes, manifest.length,
                    reason, sizeof reason) != EU4_OK ||
        write_named(a->checkpoint_dir, "observations.json", observations.bytes,
                    observations.length, reason, sizeof reason) != EU4_OK ||
        !eu4_sha256_bytes(manifest.bytes, manifest.length, a->report.workload_sha256)) {
        capture_problem(a, @"cannot retain the canonical workload");
        return;
    }
    a->report.workload_operations = (uint32_t)j.operations.count;
    a->journal.reset();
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
    target.samples = (int32_t)adapter->backbuffer_samples;
    target.drawable = true;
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
    capture_target(adapter, index, target, -1);
    return EU4_OK;
}

}  // namespace

Eu4LiveMetalExperiment eu4_live_metal_config_experiment(
    const Eu4LiveMetalConfig *config) {
    if (config == nullptr) return EU4_LIVE_METAL_EXPERIMENT_ORDINARY;
    const bool direct = config->direct_clear || config->direct_has_mode ||
                        config->direct_has_first || config->direct_has_count ||
                        config->direct_has_caller || config->direct_has_submissions;
    const bool resolve = config->resolve_occurrence != 0;
    const bool presentation = config->present_count != 0;
    if (static_cast<int>(direct) + static_cast<int>(resolve) +
            static_cast<int>(presentation) > 1)
        return EU4_LIVE_METAL_EXPERIMENT_INVALID;
    if (direct) return EU4_LIVE_METAL_EXPERIMENT_DIRECT;
    if (resolve) return EU4_LIVE_METAL_EXPERIMENT_RESOLVE;
    if (presentation) return EU4_LIVE_METAL_EXPERIMENT_PRESENTATION;
    return EU4_LIVE_METAL_EXPERIMENT_ORDINARY;
}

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
    adapter->layer = layer;
    if (config != nullptr && config->checkpoint_out_dir != nullptr) {
        std::snprintf(adapter->checkpoint_dir, sizeof adapter->checkpoint_dir,
                      "%s", config->checkpoint_out_dir);
    }
    if (config) adapter->capture = *config;
    adapter->experiment = eu4_live_metal_config_experiment(&adapter->capture);
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_INVALID ||
        (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
         ((adapter->capture.direct_clear &&
           (adapter->capture.direct_has_mode || adapter->capture.direct_has_first ||
            adapter->capture.direct_has_count)) ||
          (adapter->capture.direct_has_submissions &&
           (!adapter->capture.direct_submissions ||
            adapter->capture.direct_submissions > 100000))))) {
        delete adapter;
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the Metal capture request mixes or exceeds selectors");
    }
    if (!adapter->capture.duration_ms) adapter->capture.duration_ms = 30000;
    if (adapter->capture.workload_operations &&
        adapter->experiment != EU4_LIVE_METAL_EXPERIMENT_DIRECT)
        start_capture_window(adapter);
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_ORDINARY) {
        adapter->capture.present_indices[0] = 1;
        adapter->capture.present_count = 1;
    }
    if (!adapter->capture.max_bytes) adapter->capture.max_bytes = 256u << 20;
    if (adapter->capture.workload_operations) {
        adapter->journal.reset(new (std::nothrow) MetalWorkloadCapture);
        if (!adapter->journal) {
            delete adapter;
            return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                                   "cannot allocate the workload capture");
        }
        adapter->journal->byte_limit = adapter->capture.max_bytes;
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
    adapter->targets.clear();
    adapter->texture_bindings = {};
    for (ShaderRecord &record : adapter->shaders) release_shader_stages(record);
    adapter->shaders.clear();
    eu4_live_metal_clear_prepared(adapter);
    adapter->fallback_texture = EU4_NO_TEXTURE_INDEX;
    adapter->command = nil;
    adapter->layer = nil;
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

Eu4Status eu4_live_metal_render_target_index(
    const Eu4LiveMetalAdapter *adapter, const void *engine_ptr,
    uint32_t *out_target_index, char *reason, size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr ||
        out_target_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the render target lookup inputs are incomplete");
    }
    *out_target_index = EU4_NO_TARGET;
    for (const TargetRecord &record : adapter->targets) {
        if (record.engine_ptr == engine_ptr) {
            *out_target_index = record.target_index;
            return EU4_OK;
        }
    }
    return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                           "the render target header is not registered");
}

Eu4Status eu4_live_metal_create_texture(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        const Eu4Texture *texture,
                                        bool projected, uint32_t *out_index,
                                        char *reason, size_t reason_size) {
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
    adapter->textures.back().projected = projected;
    capture_texture(adapter, index, *texture);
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
    if (adapter->fallback_texture != EU4_NO_TEXTURE_INDEX ||
        eu4_live_metal_lookup_texture(adapter, engine_ptr) != EU4_NO_TEXTURE_INDEX) {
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
        adapter, engine_ptr, &texture, false, &index, reason, reason_size);
    if (status != EU4_OK) return 1;
    adapter->fallback_texture = index;
    *texture_index = index;
    return 0;
}

Eu4Status eu4_live_metal_destroy_texture(Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr, char *reason,
                                         size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the texture retirement inputs are incomplete");
    }
    for (size_t i = 0; i < adapter->textures.size(); i++) {
        if (adapter->textures[i].engine_ptr != engine_ptr) continue;
        const uint32_t index = adapter->textures[i].texture_index;
        bool target_backed = false;
        for (size_t t = 0; t < adapter->targets.size(); t++) {
            if (adapter->targets[t].engine_ptr != engine_ptr) continue;
            if (adapter->targets[t].texture_index != index) continue;
            const uint32_t target_index = adapter->targets[t].target_index;
            const Eu4Status target_status = metal_incremental_destroy_target(
                adapter->resources, target_index, reason, reason_size);
            if (target_status != EU4_OK) return target_status;
            /* The canonical workload keeps target-backed storage alive for
             * the retained prefix; later operations never reuse its index. */
            adapter->targets.erase(adapter->targets.begin() + (long)t);
            target_backed = true;
            break;
        }
        if (!target_backed) {
            Eu4Operation operation = {};
            operation.kind = EU4_OP_TEXTURE_DESTROY;
            operation.value.texture_destroy.texture = index;
            Eu4Status status = eu4_live_metal_submit_op(adapter, &operation,
                                                        reason, reason_size);
            if (status != EU4_OK) return status;
        }
        adapter->textures.erase(adapter->textures.begin() + (long)i);
        if (adapter->fallback_texture == index) {
            adapter->fallback_texture = EU4_NO_TEXTURE_INDEX;
        }
        for (Eu4LiveMetalTextureBinding &binding : adapter->texture_bindings) {
            if (binding.bound && binding.texture_index == index) {
                binding = {};
            }
        }
        return EU4_OK;
    }
    return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                           "the engine texture header is not registered");
}

Eu4Status eu4_live_metal_create_render_target_texture(
    Eu4LiveMetalAdapter *adapter, const void *engine_ptr, uint32_t width,
    uint32_t height, uint32_t internal_format, uint32_t depth_bits,
    uint32_t *texture_index, uint32_t *target_index, char *reason,
    size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr ||
        texture_index == nullptr || target_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the render-target creation inputs are incomplete");
    }
    *texture_index = EU4_NO_TEXTURE_INDEX;
    *target_index = EU4_NO_TARGET;
    for (const TextureRecord &record : adapter->textures) {
        if (record.engine_ptr == engine_ptr) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the engine texture header is already registered");
        }
    }
    if (!reserve_record(adapter->textures)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the render-target registry could not be reserved");
    }
    if (!reserve_record(adapter->targets)) {
        adapter->textures.pop_back();
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the render-target registry could not be reserved");
    }
    Eu4Target target = {};
    target.color_texture = -1;
    target.width = width;
    target.height = height;
    target.internal_format = internal_format;
    target.samples = 1;
    target.depth_bits = depth_bits;
    if (internal_format == 0x822eu) {
        target.color_bits[0] = 32;
    } else {
        for (int i = 0; i < 4; i++) target.color_bits[i] = 8;
        if (internal_format == 0x8051u) target.color_bits[3] = 0;
    }
    target.initialization = EU4_ATTACHMENT_UNDEFINED;
    uint32_t created_target = EU4_NO_TARGET;
    int32_t created_texture = -1;
    const Eu4Status status = metal_incremental_create_target(
        adapter->resources, &target, true, &created_target, &created_texture,
        reason, reason_size);
    if (status != EU4_OK) {
        adapter->textures.pop_back();
        adapter->targets.pop_back();
        return status;
    }
    adapter->textures.back().engine_ptr = engine_ptr;
    adapter->textures.back().texture_index = static_cast<uint32_t>(created_texture);
    adapter->textures.back().projected = false;
    adapter->targets.back().engine_ptr = engine_ptr;
    adapter->targets.back().target_index = created_target;
    adapter->targets.back().texture_index = static_cast<uint32_t>(created_texture);
    *texture_index = static_cast<uint32_t>(created_texture);
    *target_index = created_target;
    capture_target(adapter, created_target, target, created_texture);
    return EU4_OK;
}

const TextureRecord *find_texture_record(const Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr) {
    if (adapter == nullptr || engine_ptr == nullptr) return nullptr;
    for (const TextureRecord &record : adapter->textures) {
        if (record.engine_ptr == engine_ptr) return &record;
    }
    return nullptr;
}

uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_header) {
    const TextureRecord *record = find_texture_record(adapter, engine_header);
    return record != nullptr ? record->texture_index : EU4_NO_TEXTURE_INDEX;
}

uint32_t eu4_live_metal_lookup_sampleable_texture(
    const Eu4LiveMetalAdapter *adapter, const void *engine_ptr) {
    const TextureRecord *record = find_texture_record(adapter, engine_ptr);
    if (record == nullptr) return EU4_NO_TEXTURE_INDEX;
    return record->texture_index;
}

bool eu4_live_metal_texture_is_projected(const Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr) {
    const TextureRecord *record = find_texture_record(adapter, engine_ptr);
    return record != nullptr && record->projected;
}

bool eu4_live_metal_texture_is_target_backed(const Eu4LiveMetalAdapter *adapter,
                                             uint32_t texture_index) {
    if (adapter == nullptr || texture_index == EU4_NO_TEXTURE_INDEX) return false;
    for (const TargetRecord &record : adapter->targets) {
        if (record.texture_index == texture_index) return true;
    }
    return false;
}

void eu4_live_metal_set_texture_binding(Eu4LiveMetalAdapter *adapter,
                                        uint32_t unit, uint32_t texture_index,
                                        const void *sampler_header,
                                        uint32_t texture_mip_levels) {
    if (adapter == nullptr || unit >= EU4_LIVE_MAX_TEXTURE_UNITS) return;
    Eu4LiveMetalTextureBinding &binding = adapter->texture_bindings[unit];
    binding.bound = true;
    binding.texture_index = texture_index;
    binding.sampler_header = sampler_header;
    binding.texture_mip_levels = texture_mip_levels;
}

bool eu4_live_metal_get_texture_binding(const Eu4LiveMetalAdapter *adapter,
                                        uint32_t unit,
                                        Eu4LiveMetalTextureBinding *out) {
    if (adapter == nullptr || out == nullptr ||
        unit >= EU4_LIVE_MAX_TEXTURE_UNITS) {
        return false;
    }
    *out = adapter->texture_bindings[unit];
    return out->bound;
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
    uint32_t anisotropy = device != nil ? 16u : 0u, constant = 0x400;
    uint64_t span = 0x30000000300ULL;
    std::memcpy(static_cast<uint8_t *>(settings) + 0x10, &one, 1);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x14, &anisotropy, sizeof anisotropy);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x18, &span, sizeof span);
    std::memcpy(static_cast<uint8_t *>(settings) + 0x20, &constant, sizeof constant);
    return 0;
}

void eu4_live_metal_set_backbuffer(Eu4LiveMetalAdapter *adapter, uint32_t width,
                                   uint32_t height, uint32_t samples) {
    if (adapter == nullptr) return;
    adapter->backbuffer_samples = samples;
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

Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter, uint64_t caller_rva, char *reason,
                                size_t reason_size) {
    if (adapter == nullptr || adapter->device == nil || adapter->queue == nil ||
        adapter->layer == nil || adapter->resources == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the Metal presentation inputs are incomplete");
    }
    if (adapter->report.terminal_failure) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "a previous Metal submission failed");
    }
    CAMetalLayer *layer = adapter->layer;
    if (layer.pixelFormat != MTLPixelFormatBGRA8Unorm) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the presentation layer is not BGRA8Unorm");
    }
    if (layer.framebufferOnly) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the presentation layer is framebuffer-only");
    }
    if (layer.device != adapter->device) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the presentation layer uses another Metal device");
    }
    if (adapter->backbuffer_width == 0 || adapter->backbuffer_height == 0) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the default back buffer has no positive extent");
    }
    Eu4Status status = create_default_target_locked(adapter, reason, reason_size);
    if (status != EU4_OK) return status;
    const uint32_t target = adapter->default_target;
    id<MTLTexture> color = metal_target_texture(adapter->resources, target);
    if (color == nil) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the default target colour contents are undefined");
    }
    if (color.pixelFormat != MTLPixelFormatBGRA8Unorm ||
        color.width != adapter->backbuffer_width ||
        color.height != adapter->backbuffer_height) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the default colour texture does not match the drawable");
    }
    bool pending = adapter->command != nil;
    if (!pending) {
        adapter->command = [adapter->queue commandBuffer];
        if (adapter->command == nil) {
            adapter->report.terminal_failure = true;
            return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                                   "no Metal command buffer is available");
        }
    }
    if (adapter->backbuffer_samples > 1) {
        status = metal_prepare_readback(adapter->resources, target, adapter->command, &color,
                                        reason, reason_size);
        if (status != EU4_OK) return status;
        pending = true;
    }
    const uint32_t ordinal = adapter->report.present_count + 1;
    const uint32_t next = adapter->report.frame_count;
    const bool selected_frame = adapter->checkpoint_dir[0] &&
        next < adapter->capture.present_count &&
        ordinal == adapter->capture.present_indices[next];
    if (selected_frame) start_capture_window(adapter);
    const bool expired = capture_timed_out(adapter);
    const bool capture = selected_frame && !expired;
    layer.drawableSize = CGSizeMake(adapter->backbuffer_width,
                                    adapter->backbuffer_height);
    id<CAMetalDrawable> drawable = [layer nextDrawable];
    if (drawable == nil) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the presentation layer supplied no drawable");
    }
    id<MTLTexture> destination = drawable.texture;
    if (destination == nil ||
        destination.pixelFormat != MTLPixelFormatBGRA8Unorm ||
        destination.width != adapter->backbuffer_width ||
        destination.height != adapter->backbuffer_height) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the drawable extent or format does not match the back buffer");
    }
    id<MTLBlitCommandEncoder> blit = [adapter->command blitCommandEncoder];
    if (blit == nil) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the presentation blit encoder could not be created");
    }
    [blit copyFromTexture:color
              sourceSlice:0
              sourceLevel:0
             sourceOrigin:MTLOriginMake(0, 0, 0)
               sourceSize:MTLSizeMake(adapter->backbuffer_width,
                                      adapter->backbuffer_height, 1)
                toTexture:destination
         destinationSlice:0
         destinationLevel:0
        destinationOrigin:MTLOriginMake(0, 0, 0)];
    [blit endEncoding];
    [adapter->command presentDrawable:drawable];
    Eu4LiveMetalFrame frame = {ordinal, adapter->backbuffer_width, adapter->backbuffer_height, caller_rva};
    const uint64_t bytes = uint64_t(frame.width) * frame.height * 4;
    if (capture) {
        if (!eu4_retained_bytes_fit(adapter->capture.max_bytes,
                                    adapter->captured_bytes, bytes))
            return remember_reason(EU4_UNSUPPORTED, reason, reason_size, "presentation byte limit");
        if (ordinal == 1) std::strcpy(frame.file, "checkpoint-present.bgra");
        else std::snprintf(frame.file, sizeof frame.file, "frame-%u-present.bgra", ordinal);
        status = eu4_metal_submit_and_read_digest(
            adapter->resources, adapter->command, target, frame.width, frame.height,
            adapter->checkpoint_dir, frame.file, frame.sha256, nullptr, reason, reason_size);
    } else {
        status = eu4_metal_submit_command(adapter->command, reason, reason_size);
        if (status == EU4_OK && pending) {
            status = metal_incremental_complete(adapter->resources, adapter->command,
                                                reason, reason_size);
        }
    }
    adapter->command = nil;
    if (status != EU4_OK) {
        adapter->report.terminal_failure = true;
        return status;
    }
    bool published_capture = capture;
    if (published_capture && capture_timed_out(adapter)) {
        [[NSFileManager defaultManager] removeItemAtPath:
            [@(adapter->checkpoint_dir) stringByAppendingPathComponent:@(frame.file)]
            error:NULL];
        published_capture = false;
    }
    adapter->report.present_count = ordinal;
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        adapter->direct_active && !adapter->direct_completed)
        capture_problem(adapter, @"presentation_continuity_unestablished");
    Eu4Operation frame_boundary = {};
    frame_boundary.kind = EU4_OP_FRAME;
    capture_operation(adapter, frame_boundary, nullptr);
    if (published_capture) {
        adapter->captured_bytes += bytes;
        adapter->report.frames[adapter->report.frame_count++] = frame;
        if (adapter->journal) {
            auto &j = *adapter->journal;
            if (!eu4_retained_bytes_fit(adapter->capture.max_bytes,
                                        adapter->captured_bytes, j.bytes))
                capture_problem(adapter, @"the workload and frames exceeded the retained byte limit");
            else {
                const NSUInteger last = j.operations.count >= 2
                    ? j.operations.count - 2 : 0;
                [j.observations addObject:@{@"operation": @(last),
                    @"target": @(target), @"width": @(frame.width),
                    @"height": @(frame.height), @"layout": @"BGRA8",
                    @"origin": @"top_left", @"sha256": @(frame.sha256),
                    @"file": @(frame.file)}];
                j.byte_limit = adapter->capture.max_bytes - adapter->captured_bytes;
                if (adapter->report.frame_count == adapter->capture.present_count)
                    publish_workload(adapter, target);
            }
        }
    }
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
    if (!reserve_record(adapter->buffers)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the buffer registry could not be reserved");
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 3) {
        adapter->buffers.pop_back();
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected backend buffer creation failure");
    }
#endif
    uint32_t index = EU4_NO_BUFFER;
    Eu4Status status = metal_incremental_create_buffer(
        adapter->resources, payload, index_buffer, &index, reason, reason_size);
    if (status != EU4_OK) {
        adapter->buffers.pop_back();
        return status;
    }
    adapter->buffers.back().engine_ptr = engine_ptr;
    adapter->buffers.back().buffer_index = index;
    adapter->buffers.back().index_buffer = index_buffer;
    if (adapter->journal) {
        auto &j = *adapter->journal;
        NSString *id_ = numbered(@"buffer", index);
        if (index != j.buffer_ids.count)
            capture_problem(adapter, @"buffer allocation is outside the capture");
        else if (j.deferred_problem == nil && !capture_payload(j, id_, payload))
            capture_problem(adapter, j.projection_error ?: @"buffer allocation is outside the capture");
        if (adapter->journal && index == adapter->journal->buffer_ids.count)
            [adapter->journal->buffer_ids addObject:id_];
    }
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

uint64_t eu4_live_metal_buffer_liveness(const Eu4LiveMetalAdapter *adapter,
                                      const void *engine_ptr, uint32_t index) {
    if (adapter == nullptr) return 0;
    const int live = metal_buffer_liveness(adapter->resources, index);
    if (live < 0 || eu4_live_metal_lookup_buffer(adapter, engine_ptr) !=
                        (live ? index : EU4_NO_BUFFER)) return 0;
    return reinterpret_cast<uintptr_t>(adapter) | static_cast<uint64_t>(live);
}

Eu4Status eu4_live_metal_bind_index_buffer(Eu4LiveMetalAdapter *adapter,
                                           const void *engine_ptr,
                                           char *reason, size_t reason_size) {
    if (adapter == nullptr || engine_ptr == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the index-buffer bind inputs are incomplete");
    }
    for (const BufferRecord &record : adapter->buffers) {
        if (record.engine_ptr != engine_ptr) continue;
        if (!record.index_buffer) {
            return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                                   "the engine buffer is not an index buffer");
        }
        /* Canonical index 0 is valid; EU4_NO_BUFFER is the only absent value. */
        adapter->bound_index_buffer = record.buffer_index;
        return EU4_OK;
    }
    return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                           "the index buffer is not a registered Metal resource");
}

uint32_t eu4_live_metal_bound_index_buffer(const Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr) return EU4_NO_BUFFER;
    return adapter->bound_index_buffer;
}

namespace {

ShaderRecord *find_shader(Eu4LiveMetalAdapter *adapter, const void *header) {
    if (adapter == nullptr || header == nullptr) return nullptr;
    for (ShaderRecord &record : adapter->shaders) {
        if (record.reserved && record.header == header) return &record;
    }
    return nullptr;
}

const ShaderRecord *find_shader(const Eu4LiveMetalAdapter *adapter,
                                const void *header) {
    if (adapter == nullptr || header == nullptr) return nullptr;
    for (const ShaderRecord &record : adapter->shaders) {
        if (record.reserved && record.header == header) return &record;
    }
    return nullptr;
}

}  // namespace

Eu4Status eu4_live_metal_reserve_shader(Eu4LiveMetalAdapter *adapter,
                                        uint32_t *slot, char *reason,
                                        size_t reason_size) {
    if (adapter == nullptr || slot == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader reservation inputs are incomplete");
    }
    *slot = UINT32_MAX;
    if (!reserve_record(adapter->shaders)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the shader registry could not be reserved");
    }
    adapter->shaders.back().reserved = true;
    *slot = static_cast<uint32_t>(adapter->shaders.size() - 1);
    return EU4_OK;
}

void eu4_live_metal_cancel_shader(Eu4LiveMetalAdapter *adapter, uint32_t slot) {
    if (adapter == nullptr || slot >= adapter->shaders.size()) return;
    if (slot != adapter->shaders.size() - 1) return;
    if (adapter->shaders.back().header != nullptr) return;  // published records are not cancellable
    release_shader_stages(adapter->shaders.back());
    adapter->shaders.pop_back();
}

Eu4Status eu4_live_metal_publish_shader(Eu4LiveMetalAdapter *adapter,
                                        uint32_t slot, void *header,
                                        char *reason, size_t reason_size) {
    if (adapter == nullptr || header == nullptr || slot >= adapter->shaders.size() ||
        !adapter->shaders[slot].reserved || adapter->shaders[slot].header != nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader reservation cannot be published");
    }
    for (const ShaderRecord &record : adapter->shaders) {
        if (record.reserved && record.header == header) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the engine shader header is already registered");
        }
    }
    adapter->shaders[slot].header = header;
    return EU4_OK;
}

Eu4Status eu4_live_metal_shader_add_stage(Eu4LiveMetalAdapter *adapter,
                                          const void *header, bool vertex,
                                          const uint8_t *source, size_t size,
                                          char *digest, size_t digest_size,
                                          char *reason, size_t reason_size) {
    if (adapter == nullptr || source == nullptr || size == 0 || digest == nullptr ||
        digest_size < 65) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader stage inputs are incomplete");
    }
    ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader stage targets an unregistered header");
    }
    if (record->linked) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader stage was added after link");
    }
    uint8_t **target = vertex ? &record->vertex : &record->fragment;
    size_t *target_size = vertex ? &record->vertex_size : &record->fragment_size;
    char *target_digest = vertex ? record->vertex_sha256 : record->fragment_sha256;
    if (*target != nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader stage was already admitted");
    }
    uint8_t *copy = static_cast<uint8_t *>(malloc(size));
    if (copy == nullptr) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the shader stage could not be retained");
    }
    std::memcpy(copy, source, size);
    if (!eu4_sha256_bytes(copy, size, target_digest)) {
        free(copy);
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the retained shader stage could not be hashed");
    }
    *target = copy;
    *target_size = size;
    std::snprintf(digest, digest_size, "%s", target_digest);
    return EU4_OK;
}

bool eu4_live_metal_shader_ready(const Eu4LiveMetalAdapter *adapter,
                                 const void *header) {
    const ShaderRecord *record = find_shader(adapter, header);
    return record != nullptr && record->vertex != nullptr &&
           record->fragment != nullptr && !record->linked;
}

Eu4Status eu4_live_metal_shader_layout_state(
    const Eu4LiveMetalAdapter *adapter, const void *header,
    bool header_populated, bool *populated, char *reason, size_t reason_size) {
    if (adapter == nullptr || header == nullptr || populated == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader layout inputs are incomplete");
    }
    const ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader layout targets an unregistered header");
    }
    if (record->linked) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader layout was written after link");
    }
    *populated = record->layout_written || header_populated;
    return EU4_OK;
}

void eu4_live_metal_shader_layout_done(Eu4LiveMetalAdapter *adapter,
                                       const void *header) {
    ShaderRecord *record = find_shader(adapter, header);
    if (record != nullptr) record->layout_written = true;
}

Eu4Status eu4_live_metal_destroy_shader(Eu4LiveMetalAdapter *adapter,
                                        const void *header, char *reason,
                                        size_t reason_size) {
    if (adapter == nullptr || header == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader destruction inputs are incomplete");
    }
    for (auto record = adapter->shaders.begin();
         record != adapter->shaders.end(); ++record) {
        if (!record->reserved || record->header != header) continue;
        release_shader_stages(*record);
        adapter->shaders.erase(record);
        return EU4_OK;
    }
    return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                           "the shader header is not registered");
}

#ifdef __OBJC__
void eu4_live_metal_clear_prepared(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr) return;
    adapter->prepared.clear();
    adapter->prepared_loaded = false;
    adapter->prepared_association_sha256[0] = '\0';
    adapter->prepared_retained = nil;
}

Eu4Status eu4_live_metal_prepare_association(Eu4LiveMetalAdapter *adapter,
                                             const char *directory,
                                             const char *association_sha256,
                                             char *reason, size_t reason_size) {
    if (adapter == nullptr || directory == nullptr || association_sha256 == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the prepared association inputs are incomplete");
    }
    if (adapter->prepared_loaded) {
        if (std::strcmp(adapter->prepared_association_sha256,
                        association_sha256) == 0) {
            return EU4_OK;
        }
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the prepared association is immutable");
    }
    @autoreleasepool {
        NSString *root = @(directory);
        NSData *data = [NSData dataWithContentsOfFile:
            [root stringByAppendingPathComponent:@"association.json"]];
        char digest[65] = "";
        if (data == nil ||
            !eu4_sha256_bytes(data.bytes, data.length, digest) ||
            std::strcmp(digest, association_sha256) != 0) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the prepared association is missing or differs");
        }
        id parsed = [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
        uint32_t format = 0;
        bool synthetic = false;
        if (![parsed isKindOfClass:NSDictionary.class] ||
            !eu4_io_decode(parsed[@"synthetic"], &synthetic) || synthetic ||
            !eu4_io_field(parsed, @"format_version", &format) || format != 1u ||
            ![parsed[@"programs"] isKindOfClass:NSArray.class]) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the prepared association is malformed or synthetic");
        }
        NSArray *entries = parsed[@"programs"];
        if (entries.count == 0 || entries.count > kPreparedProgramCap) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "the prepared association is empty or oversized");
        }
        adapter->prepared.clear();
        adapter->prepared_retained = [NSMutableArray array];
        for (id item in entries) {
            if (![item isKindOfClass:NSDictionary.class]) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                       "a prepared association entry is invalid");
            }
            NSDictionary *entry = (NSDictionary *)item;
            NSString *artifact = eu4_io_string(entry, @"artifact");
            char document_sha[65] = "", engine_sha[65] = "";
            char vertex_sha[65] = "", fragment_sha[65] = "";
            uint32_t bound = 0;
            if (artifact == nil || !artifact.length ||
                !eu4_io_name(entry, @"document_sha256", document_sha, sizeof document_sha) ||
                !eu4_is_sha256_string(entry[@"document_sha256"]) ||
                !eu4_io_name(entry, @"engine_attributes_sha256", engine_sha, sizeof engine_sha) ||
                !eu4_is_sha256_string(entry[@"engine_attributes_sha256"]) ||
                !eu4_io_name(entry, @"vertex_sha256", vertex_sha, sizeof vertex_sha) ||
                !eu4_is_sha256_string(entry[@"vertex_sha256"]) ||
                !eu4_io_name(entry, @"fragment_sha256", fragment_sha, sizeof fragment_sha) ||
                !eu4_is_sha256_string(entry[@"fragment_sha256"]) ||
                !eu4_io_field(entry, @"storage_uniform_bound", &bound) || bound > 6) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                       "a prepared association entry is incomplete");
            }
            Eu4MetalProgram program = {};
            char detail[256] = "";
            const Eu4Status status = eu4_metal_load_program_file(
                directory, artifact.UTF8String, document_sha, bound, &program,
                adapter->prepared_retained, detail, sizeof detail);
            if (status != EU4_OK) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(status, reason, reason_size,
                                       detail[0] ? detail : "a prepared program is invalid");
            }
            if (std::strcmp(program.vertex_identity, vertex_sha) != 0 ||
                std::strcmp(program.fragment_identity, fragment_sha) != 0) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                       "a prepared program disagrees with its association");
            }
            if (program.uniform_count != bound) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                       "a prepared storage bound differs from its document");
            }
            for (const PreparedProgram &stored : adapter->prepared) {
                if (std::strcmp(stored.program.vertex_identity, program.vertex_identity) == 0 &&
                    std::strcmp(stored.program.fragment_identity, program.fragment_identity) == 0) {
                    eu4_live_metal_clear_prepared(adapter);
                    return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                           "the prepared association duplicates a stage pair");
                }
            }
            if (!reserve_record(adapter->prepared)) {
                eu4_live_metal_clear_prepared(adapter);
                return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                                       "the prepared program table could not be reserved");
            }
            PreparedProgram &stored = adapter->prepared.back();
            stored.program = program;
            std::snprintf(stored.engine_attributes_sha256,
                          sizeof stored.engine_attributes_sha256, "%s", engine_sha);
        }
        std::snprintf(adapter->prepared_association_sha256,
                      sizeof adapter->prepared_association_sha256, "%s",
                      association_sha256);
        adapter->prepared_loaded = true;
        return EU4_OK;
    }
}

static Eu4Status match_prepared_locked(
    const Eu4LiveMetalAdapter *adapter, const char *vertex_sha256,
    const char *fragment_sha256, const char *engine_attributes_sha256,
    const Eu4MetalProgram **program, char *reason, size_t reason_size) {
    if (program == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the prepared match inputs are incomplete");
    }
    *program = nullptr;
    for (const PreparedProgram &candidate : adapter->prepared) {
        if (std::strcmp(candidate.program.vertex_identity, vertex_sha256) != 0 ||
            std::strcmp(candidate.program.fragment_identity, fragment_sha256) != 0 ||
            std::strcmp(candidate.engine_attributes_sha256, engine_attributes_sha256) != 0) {
            continue;
        }
        if (*program != nullptr) {
            return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                                   "more than one prepared program matches");
        }
        *program = &candidate.program;
    }
    if (*program == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "no prepared program matches the reached interface");
    }
    return EU4_OK;
}

Eu4Status eu4_live_metal_match_prepared(
    const Eu4LiveMetalAdapter *adapter, const void *header,
    const char *engine_attributes_sha256, const Eu4MetalProgram **program,
    char *reason, size_t reason_size) {
    const ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr || record->vertex == nullptr ||
        record->fragment == nullptr || record->linked) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "link reached without admitted stages or after link");
    }
    return match_prepared_locked(adapter, record->vertex_sha256,
                                 record->fragment_sha256,
                                 engine_attributes_sha256, program, reason,
                                 reason_size);
}

Eu4Status eu4_live_metal_shader_link(Eu4LiveMetalAdapter *adapter,
                                     const void *header,
                                     const Eu4MetalProgram *program,
                                     uint32_t *program_index, char *reason,
                                     size_t reason_size) {
    if (adapter == nullptr || program == nullptr || program_index == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader link inputs are incomplete");
    }
    *program_index = EU4_NO_PROGRAM;
    ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr || record->vertex == nullptr || record->fragment == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader link requires both registered stages");
    }
    if (record->linked) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader was already linked");
    }
#ifdef EU4_LIVE_TESTING
    if (g_test_fault == 5) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "injected backend program admission failure");
    }
#endif
    Eu4Program source = {};
    source.vertex = Eu4Bytes{record->vertex, record->vertex_size};
    source.fragment = Eu4Bytes{record->fragment, record->fragment_size};
    std::snprintf(source.vertex_identity, sizeof source.vertex_identity, "%s",
                  record->vertex_sha256);
    std::snprintf(source.fragment_identity, sizeof source.fragment_identity, "%s",
                  record->fragment_sha256);
    uint32_t index = EU4_NO_PROGRAM;
    Eu4Status status = metal_incremental_create_program(
        adapter->resources, &source, program, &index, reason, reason_size);
    if (status != EU4_OK) return status;
    capture_program(adapter, index, source, program);
    record->linked = true;
    record->program_index = index;
    record->program = program;
    *program_index = index;
    return EU4_OK;
}

Eu4Status eu4_live_metal_shader_translate_link(
    Eu4LiveMetalAdapter *adapter, const void *header,
    const struct Eu4ShaderAttributeInput *attributes,
    size_t attribute_count, uint32_t *program_index, char *reason,
    size_t reason_size) {
    if (program_index != nullptr) *program_index = EU4_NO_PROGRAM;
    ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr || record->vertex == nullptr || record->fragment == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "translation requires both registered stages");
    }
    if (record->linked || record->translated != nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader was already linked");
    }
    if (attributes == nullptr && attribute_count != 0) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the translation attribute inputs are incomplete");
    }
    if (!record->attributes_set) {
        if (attribute_count != 0) {
            record->attributes.assign(attributes, attributes + attribute_count);
        }
        record->attributes_set = true;
    }
    uint8_t flip_v[16] = {};
    Eu4TranslatedProgram *translated = nullptr;
    Eu4Status status = eu4_shader_translate_program(
        record->vertex, record->vertex_size, record->fragment,
        record->fragment_size, attributes, attribute_count, flip_v,
        &translated, reason, reason_size);
    if (status != EU4_OK) return status;
    eu4_translated_program_set_identity(translated, record->vertex_sha256,
                                        record->fragment_sha256);
    status = eu4_live_metal_shader_link(
        adapter, header, eu4_translated_program(translated), program_index,
        reason, reason_size);
    if (status != EU4_OK) {
        eu4_translated_program_free(translated);
        return status;
    }
    record->translated = translated;
    return EU4_OK;
}

Eu4Status eu4_live_metal_shader_program(const Eu4LiveMetalAdapter *adapter,
                                        const void *header,
                                        uint32_t *program_index,
                                        const Eu4MetalProgram **program,
                                        char *reason, size_t reason_size) {
    if (adapter == nullptr || program_index == nullptr || program == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader program lookup inputs are incomplete");
    }
    *program_index = EU4_NO_PROGRAM;
    *program = nullptr;
    const ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr || !record->linked || record->program == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the shader has no admitted linked Metal program");
    }
    *program_index = record->program_index;
    *program = record->program;
    return EU4_OK;
}

bool eu4_live_metal_attribute_unbound(const Eu4LiveMetalAdapter *adapter,
                                       const void *header, uint32_t program_index,
                                       uint32_t location) {
    const ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr) return false;
    const Eu4TranslatedProgram *translated = nullptr;
    if (record->program_index == program_index) translated = record->translated;
    for (const ShaderProgramVariant &variant : record->variants) {
        if (variant.program_index == program_index) translated = variant.translated;
    }
    return eu4_translated_program_attribute_unbound(translated, location);
}

Eu4Status eu4_live_metal_shader_set_attributes(
    Eu4LiveMetalAdapter *adapter, const void *header,
    const struct Eu4ShaderAttributeInput *attributes, size_t attribute_count,
    char *reason, size_t reason_size) {
    if (adapter == nullptr || header == nullptr ||
        (attributes == nullptr && attribute_count != 0)) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader attribute inputs are incomplete");
    }
    ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader attributes target an unregistered header");
    }
    if (record->linked) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the shader attributes were admitted after link");
    }
    if (attribute_count > 64) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the engine attribute layout exceeds the retained capacity");
    }
    try {
        record->attributes.clear();
        if (attribute_count != 0) {
            record->attributes.assign(attributes, attributes + attribute_count);
        }
    } catch (const std::exception &) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the shader attribute inputs could not be retained");
    }
    record->attributes_set = true;
    return EU4_OK;
}

Eu4Status eu4_live_metal_shader_oriented_program(
    Eu4LiveMetalAdapter *adapter, const void *header, uint32_t flip_v_mask,
    uint32_t *program_index, const Eu4MetalProgram **program, char *reason,
    size_t reason_size) {
    if (adapter == nullptr || header == nullptr || program_index == nullptr ||
        program == nullptr || (flip_v_mask & ~0xffffu) != 0) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the oriented program inputs are incomplete");
    }
    *program_index = EU4_NO_PROGRAM;
    *program = nullptr;
    ShaderRecord *record = find_shader(adapter, header);
    if (record == nullptr || !record->linked || record->program == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the shader has no admitted linked Metal program");
    }
    if (flip_v_mask == 0u) {
        *program_index = record->program_index;
        *program = record->program;
        return EU4_OK;
    }
    for (const ShaderProgramVariant &variant : record->variants) {
        if (variant.flip_v_mask != flip_v_mask) continue;
        *program_index = variant.program_index;
        *program = variant.program;
        return EU4_OK;
    }
    if (!record->attributes_set || record->vertex == nullptr ||
        record->fragment == nullptr) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the shader lacks retained sources or attributes for orientation");
    }
    uint8_t flip_v[16] = {};
    for (uint32_t unit = 0; unit < 16u; unit++) {
        if ((flip_v_mask & (1u << unit)) != 0u) flip_v[unit] = 1u;
    }
    Eu4TranslatedProgram *translated = nullptr;
    Eu4Status status = eu4_shader_translate_program(
        record->vertex, record->vertex_size, record->fragment,
        record->fragment_size, record->attributes.data(),
        record->attributes.size(), flip_v, &translated, reason, reason_size);
    if (status != EU4_OK) return status;
    eu4_translated_program_set_identity(translated, record->vertex_sha256,
                                        record->fragment_sha256);
    Eu4Program source = {};
    source.vertex = Eu4Bytes{record->vertex, record->vertex_size};
    source.fragment = Eu4Bytes{record->fragment, record->fragment_size};
    std::snprintf(source.vertex_identity, sizeof source.vertex_identity, "%s",
                  record->vertex_sha256);
    std::snprintf(source.fragment_identity, sizeof source.fragment_identity, "%s",
                  record->fragment_sha256);
    uint32_t index = EU4_NO_PROGRAM;
    status = metal_incremental_create_program(
        adapter->resources, &source, eu4_translated_program(translated), &index,
        reason, reason_size);
    if (status != EU4_OK) {
        eu4_translated_program_free(translated);
        return status;
    }
    capture_program(adapter, index, source, eu4_translated_program(translated));
    try {
        ShaderProgramVariant variant;
        variant.flip_v_mask = flip_v_mask;
        variant.program_index = index;
        variant.program = eu4_translated_program(translated);
        variant.translated = translated;
        record->variants.push_back(variant);
    } catch (const std::exception &) {
        eu4_translated_program_free(translated);
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "the oriented program record could not be retained");
    }
    *program_index = index;
    *program = eu4_translated_program(translated);
    return EU4_OK;
}
#endif

eu4::re::gfx::GfxRetainedUniforms *
eu4_live_metal_retained_uniforms_for_program(Eu4LiveMetalAdapter *adapter,
                                             const void *shader,
                                             uint32_t program_index) {
    if (adapter == nullptr || shader == nullptr ||
        program_index == EU4_NO_PROGRAM) {
        return nullptr;
    }
    ShaderRecord *record = find_shader(adapter, shader);
    if (record == nullptr || !record->linked) return nullptr;
    bool owns_program = (record->program_index == program_index);
    for (const ShaderProgramVariant &variant : record->variants) {
        if (variant.program_index == program_index) {
            owns_program = true;
            break;
        }
    }
    if (!owns_program) return nullptr;
    record->retained_uniforms.shader = shader;
    record->retained_uniforms.program_index = program_index;
    return &record->retained_uniforms;
}

bool direct_matches_start(const Eu4LiveMetalAdapter *adapter,
                          const Eu4Operation &op, uint64_t caller_rva) {
    const Eu4LiveMetalConfig &capture = adapter->capture;
    if (capture.direct_clear) {
        if (op.kind != EU4_OP_CLEAR) return false;
    } else {
        if (op.kind != EU4_OP_DRAW) return false;
        const Eu4DrawOperation &draw = op.value.draw;
        if (capture.direct_has_mode && draw.draw.mode != capture.direct_mode)
            return false;
        if (capture.direct_has_first &&
            (draw.draw.indexed || draw.draw.first != capture.direct_first))
            return false;
        if (capture.direct_has_count && draw.draw.count != capture.direct_count)
            return false;
    }
    return !capture.direct_has_caller || caller_rva == capture.direct_caller;
}

bool direct_submission(const Eu4Operation &op) {
    return op.kind == EU4_OP_CLEAR || op.kind == EU4_OP_DRAW ||
           op.kind == EU4_OP_TRANSFER;
}

Eu4Status capture_direct_observation(Eu4LiveMetalAdapter *adapter,
                                     const Eu4Operation &op, uint64_t caller_rva,
                                     char *reason, size_t reason_size) {
    if (!adapter->journal) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "direct observation has no retained workload journal");
    }
    auto &journal = *adapter->journal;
    if (journal.operations.count == 0 &&
        !(op.kind == EU4_OP_CLEAR && journal.deferred_problem != nil)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "direct observation has no submitted operation");
    }
    id<MTLTexture> readable = nil;
    uint32_t target = EU4_NO_TARGET;
    uint32_t level = 0;
    uint32_t output_target = EU4_NO_TARGET;
    bool top_left = true;
    bool texture_destination = false;
    Eu4Status status = EU4_OK;
    if (op.kind == EU4_OP_CLEAR) {
        target = output_target = op.value.clear.target;
        status = metal_prepare_readback(adapter->resources, target,
                                        adapter->command, &readable,
                                        reason, reason_size);
    } else if (op.kind == EU4_OP_DRAW) {
        target = output_target = op.value.draw.target;
        status = metal_prepare_readback(adapter->resources, target,
                                        adapter->command, &readable,
                                        reason, reason_size);
    } else if (op.kind == EU4_OP_TRANSFER) {
        const Eu4Transfer &transfer = op.value.transfer;
        if (transfer.dst_is_texture) {
            target = transfer.destination_texture;
            output_target = transfer.source_target;
            texture_destination = true;
            level = transfer.destination_level;
            readable = metal_texture(adapter->resources, target);
            bool target_backed = false;
            if (readable == nil ||
                !metal_texture_format(adapter->resources, target,
                                      &target_backed)) {
                return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                                       "direct transfer destination is unavailable");
            }
            top_left = target_backed;
        } else {
            target = output_target = transfer.destination_target;
            status = metal_prepare_readback(adapter->resources, target,
                                            adapter->command, &readable,
                                            reason, reason_size);
        }
    } else {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "direct observation window ends outside a supported submission");
    }
    if (status != EU4_OK) return status;
    if (readable == nil) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "direct observation readback is unavailable");
    }
    const uint32_t width = (uint32_t)(readable.width >> level);
    const uint32_t height = (uint32_t)(readable.height >> level);
    id<MTLBuffer> image = nil;
    NSString *layout = nil;
    status = eu4_metal_encode_readback(
        adapter->command, readable, level, width, height, &image, &layout,
        reason, reason_size);
    if (status != EU4_OK) return status;
    status = eu4_metal_submit_command(adapter->command, reason, reason_size);
    if (status == EU4_OK)
        status = metal_incremental_complete(adapter->resources, adapter->command,
                                            reason, reason_size);
    adapter->command = nil;
    if (status != EU4_OK) return status;
    if (capture_timed_out(adapter)) return EU4_OK;
    const uint64_t bytes = uint64_t(width) * height * 4u;
    if (!width || !height ||
        !eu4_retained_bytes_fit(adapter->capture.max_bytes,
                                adapter->captured_bytes, bytes)) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "direct observation byte limit");
    }
    const bool default_clear = op.kind == EU4_OP_CLEAR &&
        target == adapter->default_target;
    Eu4Target target_definition = {};
    bool target_present = (NSUInteger)target < journal.targets.count;
    if (target_present) {
        NSDictionary *description = journal.targets[(NSUInteger)target];
        target_definition.width = [description[@"width"] unsignedIntValue];
        target_definition.height = [description[@"height"] unsignedIntValue];
        target_definition.depth_bits = [description[@"depth_bits"] unsignedIntValue];
        target_definition.stencil_bits = [description[@"stencil_bits"] unsignedIntValue];
        NSArray *color_bits = description[@"color_bits"];
        for (NSUInteger i = 0; i < 4 && i < color_bits.count; i++)
            target_definition.color_bits[i] = [color_bits[i] unsignedIntValue];
    }
    const bool full_color_clear = op.kind == EU4_OP_CLEAR &&
        adapter->direct_window_count == 1 && op.value.clear.state.gl_captured &&
        target_present &&
        (eu4_gfx_effective_clear_aspects(&target_definition,
                                         &op.value.clear) & EU4_ASPECT_COLOR) != 0;
    if (full_color_clear) {
        NSDictionary *selected = journal.targets[(NSUInteger)target];
        NSMutableDictionary *minimal = [selected mutableCopy];
        minimal[@"id"] = @"target-0";
        NSMutableArray *textures = [NSMutableArray array];
        NSString *color_texture = minimal[@"color_texture"];
        if (color_texture != nil) {
            for (NSDictionary *texture in journal.textures) {
                if (![[texture objectForKey:@"id"] isEqual:color_texture]) continue;
                NSMutableDictionary *remapped = [texture mutableCopy];
                remapped[@"id"] = @"texture-0";
                [textures addObject:remapped];
                minimal[@"color_texture"] = @"texture-0";
                break;
            }
            if (textures.count == 0) {
                capture_problem(adapter, @"retained target colour texture is missing");
                return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                                       "direct observation target colour texture is missing");
            }
        }
        [journal.targets setArray:@[minimal]];
        [journal.textures setArray:textures];
        [journal.programs removeAllObjects];
        [journal.resources removeAllObjects];
        [journal.payloads removeAllObjects];
        [journal.operations setArray:@[canonical_clear(op.value.clear, @"target-0")]];
        journal.bytes = 0;
        journal.deferred_problem = nil;
        adapter->direct_window_start = 0;
        target = output_target = 0;
    }
    if (journal.deferred_problem != nil) {
        NSString *problem = journal.deferred_problem;
        capture_problem(adapter, problem);
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               problem.UTF8String);
    }
    if (!eu4_retained_bytes_fit(adapter->capture.max_bytes,
                                adapter->captured_bytes + bytes, journal.bytes)) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "direct observation byte limit");
    }
    char file[64];
    const uint32_t operation = (uint32_t)(journal.operations.count - 1);
    std::snprintf(file, sizeof file, "observed-%u-post.bgra", operation);
    status = write_named(adapter->checkpoint_dir, file, image.contents, (size_t)bytes,
                         reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4LiveMetalDirectObservation observation = {};
    observation.operation = operation;
    observation.target = target;
    observation.level = level;
    observation.texture_destination = texture_destination;
    observation.clear_invocation = op.kind == EU4_OP_CLEAR
        ? adapter->clear_invocations : 0;
    observation.width = width;
    observation.height = height;
    observation.caller_rva = caller_rva;
    observation.top_left = top_left;
    std::snprintf(observation.layout, sizeof observation.layout, "%s",
                  layout.UTF8String);
    std::snprintf(observation.file, sizeof observation.file, "%s", file);
    if (!eu4_sha256_bytes(image.contents, (size_t)bytes, observation.sha256)) {
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                               "cannot hash the direct observation");
    }
    if (default_clear && !adapter->report.checkpoint_reached &&
        adapter->checkpoint_dir[0] != 0) {
        adapter->report.checkpoint_reached = true;
        adapter->report.checkpoint_width = width;
        adapter->report.checkpoint_height = height;
        std::snprintf(adapter->report.checkpoint_image,
                      sizeof adapter->report.checkpoint_image, "%s", file);
        std::snprintf(adapter->report.checkpoint_image_sha256,
                      sizeof adapter->report.checkpoint_image_sha256,
                      "%s", observation.sha256);
    }
    adapter->captured_bytes += bytes;
    adapter->report.direct = observation;
    adapter->report.direct_observed = true;
    adapter->report.direct_window_start = adapter->direct_window_start;
    adapter->report.direct_window_submissions = adapter->direct_window_count;
    adapter->report.direct_window_caller = adapter->direct_window_caller;
    NSMutableDictionary *observed = [@{
        @"operation": @(operation), @"width": @(width), @"height": @(height),
        @"layout": @(observation.layout),
        @"origin": top_left ? @"top_left" : @"lower_left",
        @"sha256": @(observation.sha256), @"file": @(file)} mutableCopy];
    if (texture_destination) {
        observed[@"texture"] = @(target);
        observed[@"level"] = @(level);
    } else observed[@"target"] = @(target);
    [journal.observations addObject:observed];
    journal.byte_limit = adapter->capture.max_bytes - adapter->captured_bytes;
    publish_workload(adapter, output_target);
    if (!adapter->report.workload_sha256[0]) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               adapter->report.workload_problem[0]
                                   ? adapter->report.workload_problem
                                   : "cannot retain the direct workload");
    }
    return EU4_OK;
}

Eu4Status direct_record_submission(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation &op, uint64_t caller_rva,
                                   bool matched_start, char *reason,
                                   size_t reason_size) {
    if (adapter->experiment != EU4_LIVE_METAL_EXPERIMENT_DIRECT ||
        adapter->direct_completed)
        return EU4_OK;
    const bool submission = direct_submission(op);
    if (!adapter->direct_active) {
        if (!submission || !matched_start) return EU4_OK;
        adapter->direct_active = true;
        adapter->direct_window_count = 1;
        adapter->direct_window_caller = caller_rva;
        adapter->direct_window_start = (adapter->journal && adapter->journal->operations.count > 0)
            ? (uint32_t)(adapter->journal->operations.count - 1) : 0;
    } else if (submission) {
        adapter->direct_window_count++;
    }
    if (!adapter->journal) {
        capture_problem(adapter, @"direct observation has no retained workload journal");
        return EU4_OK;
    }
    if (adapter->journal->operations.count - adapter->direct_window_start >
        adapter->capture.workload_operations) {
        capture_problem(adapter, @"selected window operation limit");
        return EU4_OK;
    }
    if (!submission) return EU4_OK;
    const uint32_t wanted = adapter->capture.direct_has_submissions
        ? adapter->capture.direct_submissions : 1u;
    if (adapter->direct_window_count != wanted) return EU4_OK;
    adapter->direct_active = false;
    adapter->direct_completed = true;
    const Eu4Status status =
        capture_direct_observation(adapter, op, caller_rva, reason, reason_size);
    if (status != EU4_OK) adapter->report.direct_failed = true;
    adapter->direct_transition = true;
    return status;
}

static Eu4Status submit_op_at(Eu4LiveMetalAdapter *adapter,
                              const Eu4Operation *op, uint64_t caller_rva,
                              const Eu4MetalProgram *program,
                              char *reason, size_t reason_size) {
    if (adapter != nullptr) (void)capture_timed_out(adapter);
    if (adapter == nullptr || op == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "no operation was supplied");
    }
    if (op->kind == EU4_OP_DRAW && program == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "a draw submission requires its resolved program");
    }
    bool direct_start = false;
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        !adapter->direct_active && !adapter->direct_completed &&
        direct_submission(*op))
        direct_start = direct_matches_start(adapter, *op, caller_rva);
    if (direct_start) start_capture_window(adapter);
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
    if (op->kind == EU4_OP_CLEAR &&
        adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        (!adapter->capture.direct_has_caller ||
         caller_rva == adapter->capture.direct_caller))
        ++adapter->clear_invocations;
    capture_operation(adapter, *op, program);
    adapter->report.ops_executed++;
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        !adapter->direct_completed && (direct_start || adapter->direct_active))
        status = direct_record_submission(adapter, *op, caller_rva,
                                          direct_start, reason, reason_size);
    return status;
}

Eu4Status eu4_live_metal_submit_op_at_program(Eu4LiveMetalAdapter *adapter,
                                              const Eu4Operation *op,
                                              uint64_t caller_rva,
                                              const Eu4MetalProgram *program,
                                              char *reason, size_t reason_size) {
    return submit_op_at(adapter, op, caller_rva, program, reason, reason_size);
}

Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size) {
    return eu4_live_metal_submit_op_at_program(adapter, op, 0, nullptr, reason,
                                              reason_size);
}

Eu4Status eu4_live_metal_resolve_texture(
    Eu4LiveMetalAdapter *adapter, uint32_t target_index,
    const void *engine_texture_ptr, uint32_t width, uint32_t height,
    char *reason, size_t reason_size, uint64_t caller_rva, bool *observed) {
    if (observed) *observed = false;
    if (adapter == nullptr || engine_texture_ptr == nullptr) {
        return remember_reason(EU4_INVALID_INPUT, reason, reason_size,
                               "the resolve inputs are incomplete");
    }
    const uint32_t texture_index =
        eu4_live_metal_lookup_texture(adapter, engine_texture_ptr);
    if (texture_index == EU4_NO_TEXTURE_INDEX) {
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                               "the resolve texture is not registered");
    }
    const bool matched = adapter->capture.resolve_occurrence != 0 &&
        caller_rva == adapter->capture.resolve_caller;
    const bool selected = matched &&
        adapter->resolve_count + 1 == adapter->capture.resolve_occurrence;
    if (selected) start_capture_window(adapter);
    const bool expired = capture_timed_out(adapter);
    if (adapter->command == nil) {
        adapter->command = [adapter->queue commandBuffer];
        if (adapter->command == nil) {
            adapter->report.terminal_failure = true;
            return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size,
                                   "no Metal command buffer is available");
        }
    }
    id<MTLTexture> source_texture = nil;
    id<MTLTexture> destination_texture = nil;
    id<MTLBuffer> source_before = nil;
    id<MTLBuffer> destination_before = nil;
    NSString *source_layout = nil;
    NSString *destination_layout = nil;
    if (selected && !expired) {
        source_texture = metal_target_texture(adapter->resources, target_index);
        destination_texture = metal_texture(adapter->resources, texture_index);
        if (source_texture != nil) {
            id<MTLTexture> readable = nil;
            if (metal_prepare_readback(
                    adapter->resources, target_index, adapter->command,
                    &readable, reason, reason_size) == EU4_OK &&
                readable != nil)
                (void)eu4_metal_encode_readback(
                    adapter->command, readable, 0,
                    (uint32_t)source_texture.width,
                    (uint32_t)source_texture.height, &source_before,
                    &source_layout, reason, reason_size);
        }
        // Fully overwritten destinations have no consequential previous
        // contents, so avoid a second full readback and GPU synchronization.
        const bool overwritten = destination_texture != nil &&
            width == destination_texture.width && height == destination_texture.height;
        if (!overwritten && destination_texture != nil &&
            destination_texture.sampleCount == 1)
            (void)eu4_metal_encode_readback(adapter->command, destination_texture, 0,
                (uint32_t)destination_texture.width,
                (uint32_t)destination_texture.height, &destination_before,
                &destination_layout, reason, reason_size);
    }
    Eu4Status status = metal_incremental_resolve_texture(
        adapter->resources, target_index, texture_index, width, height,
        adapter->command, reason, reason_size);
    if (status != EU4_OK) {
        if (status == EU4_EXECUTION_ERROR) adapter->report.terminal_failure = true;
        return status;
    }
    const Eu4Operation operation =
        metal_resolve_operation(target_index, texture_index, width, height);
    if (adapter->journal) capture_operation(adapter, operation, nullptr);
    adapter->report.ops_executed++;
    if (adapter->experiment == EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
        !adapter->direct_completed && adapter->direct_active) {
        status = direct_record_submission(adapter, operation, caller_rva, false,
                                          reason, reason_size);
        if (status != EU4_OK) return status;
    }
    if (!matched) return EU4_OK;
    adapter->resolve_count++;
    if (!selected || expired || capture_timed_out(adapter)) return EU4_OK;

    id<MTLTexture> texture = metal_texture(adapter->resources, texture_index);
    bool target_backed = false;
    uint32_t format = metal_texture_format(adapter->resources, texture_index, &target_backed);
    uint64_t size = texture.width * texture.height * 4u;
    if (!format || !size || !eu4_retained_bytes_fit(adapter->capture.max_bytes,
                                                    adapter->captured_bytes, size))
        return remember_reason(EU4_UNSUPPORTED, reason, reason_size, "resolve observation extent is unsupported");
    id<MTLBuffer> image = nil;
    NSString *layout = nil;
    status = eu4_metal_encode_readback(adapter->command, texture, 0,
        (uint32_t)texture.width, (uint32_t)texture.height, &image, &layout, reason, reason_size);
    if (status == EU4_OK) status = eu4_metal_submit_command(adapter->command, reason, reason_size);
    if (status == EU4_OK) {
        status = metal_incremental_complete(adapter->resources, adapter->command, reason, reason_size);
        adapter->command = nil;
    }
    if (status != EU4_OK) return status;
    Eu4LiveMetalDestination destination = {(uint32_t)caller_rva, adapter->resolve_count, texture_index,
        (uint32_t)texture.width, (uint32_t)texture.height, format,
        (uint32_t)texture.sampleCount, [layout isEqual:@"BGRA8"] != NO, target_backed};
    destination.resolve_width = width;
    destination.resolve_height = height;
    if (!eu4_sha256_bytes(image.contents, size, destination.sha256))
        return remember_reason(EU4_EXECUTION_ERROR, reason, reason_size, "cannot hash the resolve destination");
    if (source_texture != nil) {
        destination.source_width = (uint32_t)source_texture.width;
        destination.source_height = (uint32_t)source_texture.height;
        destination.source_format = canonical_texture_format(source_texture);
        destination.source_samples = (uint32_t)source_texture.sampleCount;
        destination.source_drawable = adapter->default_target == target_index ||
            metal_target_drawable(adapter->resources, target_index);
    }
    if (source_before != nil && destination.source_format != 0)
        destination.source_before_valid = image_digest(
            source_before, destination.source_width, destination.source_height,
            source_layout, false, destination.source_before_sha256);
    if (destination_before != nil && format != 0)
        destination.destination_before_valid = image_digest(
            destination_before, destination.width, destination.height,
            destination_layout, !target_backed, destination.destination_before_sha256);
    if (capture_timed_out(adapter)) return EU4_OK;
    status = write_named(adapter->checkpoint_dir, "destination-post.bgra",
                         image.contents, size, reason, reason_size);
    if (status == EU4_OK) {
        adapter->captured_bytes += size;
        adapter->report.destination = destination;
        if (observed) *observed = true;
    }
    return status;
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
        if (adapter->bound_index_buffer == index) {
            adapter->bound_index_buffer = EU4_NO_BUFFER;
        }
        adapter->buffers.erase(adapter->buffers.begin() + (long)i);
        return EU4_OK;
    }
    return remember_reason(EU4_UNSUPPORTED, reason, reason_size,
                           "the engine buffer header is not registered");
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
    char name[64];
    std::snprintf(name, sizeof name, "checkpoint-%s.bgra", label);
    char digest[65] = {0};
    const Eu4Status status = eu4_metal_submit_and_read_digest(
        adapter->resources, adapter->command, target_index,
        adapter->backbuffer_width, adapter->backbuffer_height,
        adapter->checkpoint_dir, name, digest, nullptr, reason,
        reason_size);
    adapter->command = nil;
    if (status != EU4_OK) {
        if (status == EU4_EXECUTION_ERROR) adapter->report.terminal_failure = true;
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

Eu4Status eu4_live_metal_commit_pending(Eu4LiveMetalAdapter *adapter,
                                       char *reason, size_t reason_size) {
    if (adapter == nullptr) return remember_reason(
        EU4_INVALID_INPUT, reason, reason_size, "the Metal adapter is missing");
    if (adapter->command == nil) return EU4_OK;
    id<MTLCommandBuffer> pending = adapter->command;
    Eu4Status status = eu4_metal_submit_command(pending, reason, reason_size);
    if (status == EU4_OK) status = metal_incremental_complete(
        adapter->resources, pending, reason, reason_size);
    if (status != EU4_OK) adapter->report.terminal_failure = true;
    else adapter->command = nil;
    return status;
}

bool eu4_live_metal_checkpoint_due(const Eu4LiveMetalAdapter *adapter) {
    return adapter != nullptr && adapter->checkpoint_dir[0] != '\0' &&
           adapter->experiment != EU4_LIVE_METAL_EXPERIMENT_DIRECT &&
           !adapter->report.checkpoint_reached;
}

bool eu4_live_metal_take_direct_transition(Eu4LiveMetalAdapter *adapter) {
    if (adapter == nullptr || !adapter->direct_transition) return false;
    adapter->direct_transition = false;
    return true;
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
