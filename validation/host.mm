/* Trusted replay host, compiled once per backend.
 *
 * The qualifier builds this file with exactly one of EU4_HOST_GL or
 * EU4_HOST_METAL defined, links the matching adapter and, for OpenGL, the
 * trusted observer. It loads one workload through the validator's own loader,
 * runs the shared native adapter and writes one execution report. Development
 * replay builds the same file, so there is one execution path.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef EU4_HOST_METAL
#include <type_traits>
#include "metal/backend.h"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "adapter_io.h"
#include "lifecycle_fixture.h"
#endif

#include "adapter.h"
#include "sha256.h"
#include "workload.h"

#if defined(EU4_HOST_GL) == defined(EU4_HOST_METAL)
#error "define exactly one of EU4_HOST_GL or EU4_HOST_METAL"
#endif

static NSString *status_name(Eu4Status status);
static int status_code(Eu4Status status);
static int finish(NSString *directory, Eu4Status status, NSDictionary *detail,
                  NSString *reason);

#ifdef EU4_HOST_GL
#include "../tools/capture/gl_observation.h"
extern "C" void eu4_observer_configure(const char *output_dir, int omit,
                                       const Eu4Observation *observations,
                                       size_t count);
#else
static Eu4Status host_create_device_queue(id<MTLDevice> *device_out,
                                          id<MTLCommandQueue> *queue_out,
                                          char *reason, size_t reason_size) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        snprintf(reason, reason_size, "no Metal device is available");
        return EU4_UNSUPPORTED;
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    if (queue == nil) {
        snprintf(reason, reason_size, "no Metal command queue is available");
        return EU4_EXECUTION_ERROR;
    }
    *device_out = device;
    *queue_out = queue;
    return EU4_OK;
}

static Eu4Status host_finish_phase(Eu4MetalResources *resources,
                                   id<MTLCommandBuffer> command,
                                   uint32_t target, uint32_t width,
                                   uint32_t height, const char *out_dir,
                                   const char *filename, uint32_t *submissions,
                                   char *reason, size_t reason_size) {
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(resources, target, command,
                                              &texture, reason, reason_size);
    if (status != EU4_OK) return status;
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted ||
        command.error != nil) {
        snprintf(reason, reason_size, "Metal command buffer failed completion");
        return EU4_EXECUTION_ERROR;
    }
    (*submissions)++;
    status = metal_incremental_complete(resources, command, reason, reason_size);
    if (status != EU4_OK) return status;
    if (texture == nil || texture.storageMode != MTLStorageModeShared ||
        texture.width != width || texture.height != height) {
        snprintf(reason, reason_size, "colour target unavailable for readback");
        return EU4_UNSUPPORTED;
    }
    const size_t bytes = (size_t)width * (size_t)height * 4u;
    uint8_t *pixels = (uint8_t *)calloc(bytes, 1);
    if (pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        return EU4_EXECUTION_ERROR;
    }
    [texture getBytes:pixels
          bytesPerRow:(NSUInteger)width * 4u
           fromRegion:MTLRegionMake2D(0, 0, width, height)
          mipmapLevel:0];
    status = write_named(out_dir, filename, pixels, bytes, reason, reason_size);
    free(pixels);
    return status;
}

static NSDictionary *gpu_detail(NSString *mode, Eu4Status status,
                                const char *device_name, uint32_t submissions,
                                uint32_t encoded_draws, bool include_controls) {
    NSMutableDictionary *gpu = [@{
        @"mode": mode,
        @"prepared": @(status == EU4_OK),
        @"completed": @(status == EU4_OK),
        @"device": @(device_name ?: ""),
        @"submissions": @(submissions),
        @"encoded_draws": @(encoded_draws)
    } mutableCopy];
    if (include_controls) gpu[@"controls_passed"] = @(status == EU4_OK);
    return @{@"gpu": gpu};
}

static int run_lifecycle_mode(NSString *output, NSString *mode,
                              bool omit_update) {
    char reason[512] = {0};
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    Eu4Status status = host_create_device_queue(&device, &queue, reason,
                                                sizeof(reason));
    uint32_t submissions = 0;
    uint32_t encoded_draws = 0;
    Eu4MetalResources *resources = NULL;
    if (status == EU4_OK) {
        uint8_t black_seed[64];
        eu4_lifecycle_fill_opaque_black(black_seed);
        Eu4LifecycleFixture fixture;
        eu4_lifecycle_fixture_init(&fixture, black_seed);
        const Eu4MetalProgram *table[1] = {&fixture.program};
        Eu4Workload seed = {};
        seed.targets = fixture.targets;
        seed.target_count = 2;
        seed.programs = &fixture.source;
        seed.program_count = 1;
        seed.output_target = 0;
        status = metal_prepare_incremental(device, &seed, table, 1, &resources,
                                           reason, sizeof(reason));
        uint32_t vb = EU4_NO_BUFFER;
        uint32_t ib = EU4_NO_BUFFER;
        uint32_t tex = EU4_NO_TEXTURE_INDEX;
        if (status == EU4_OK) {
            status = metal_incremental_create_buffer(
                resources, {fixture.small, sizeof(fixture.small)}, false, &vb,
                reason, sizeof(reason));
        }
        if (status == EU4_OK) {
            status = metal_incremental_create_texture(
                resources, &fixture.blue_texture, &tex, reason, sizeof(reason));
        }
        auto run_checkpoint = [&](uint32_t target, const char *filename,
                                  std::initializer_list<Eu4Operation> ops,
                                  uint32_t draws_in_phase) {
            if (status != EU4_OK) return;
            id<MTLCommandBuffer> cmd = [queue commandBuffer];
            if (cmd == nil) {
                snprintf(reason, sizeof(reason), "missing command buffer");
                status = EU4_EXECUTION_ERROR;
                return;
            }
            for (const Eu4Operation &op : ops) {
                status = metal_incremental_execute(resources, &op, cmd, reason,
                                                   sizeof(reason));
                if (status != EU4_OK) return;
            }
            encoded_draws += draws_in_phase;
            status = host_finish_phase(resources, cmd, target, 4, 4,
                                       output.UTF8String, filename,
                                       &submissions, reason, sizeof(reason));
        };
        run_checkpoint(0, "centre-blue.bgra",
                       {eu4_lifecycle_make_draw(&fixture, 0, vb, tex, false, 0)},
                       1);
        run_checkpoint(0, "full-blue.bgra",
                       {eu4_lifecycle_buffer_update(vb, fixture.full,
                                                    sizeof(fixture.full)),
                        eu4_lifecycle_make_draw(&fixture, 0, vb, tex, false, 0)},
                       1);
        if (omit_update) {
            run_checkpoint(
                0, "texture-updated.bgra",
                {eu4_lifecycle_make_draw(&fixture, 0, vb, tex, false, 0)}, 1);
        } else {
            run_checkpoint(
                0, "texture-updated.bgra",
                {eu4_lifecycle_texture_update(tex, fixture.green_rgba),
                 eu4_lifecycle_make_draw(&fixture, 0, vb, tex, false, 0)},
                1);
        }
        if (status == EU4_OK) {
            status = metal_incremental_create_buffer(
                resources,
                {fixture.degenerate_indices,
                 sizeof(fixture.degenerate_indices)},
                true, &ib, reason, sizeof(reason));
        }
        run_checkpoint(1, "index-before.bgra",
                       {eu4_lifecycle_make_draw(&fixture, 1, vb, tex, true, ib)},
                       1);
        run_checkpoint(
            1, "index-after.bgra",
            {eu4_lifecycle_buffer_update(ib, fixture.full_indices,
                                         sizeof(fixture.full_indices)),
             eu4_lifecycle_make_draw(&fixture, 1, vb, tex, true, ib)},
            1);
        if (status == EU4_OK) {
            id<MTLCommandBuffer> cmd = [queue commandBuffer];
            Eu4Operation destroy_vb = eu4_lifecycle_buffer_destroy(vb);
            Eu4Operation destroy_tex = eu4_lifecycle_texture_destroy(tex);
            status = cmd == nil ? EU4_EXECUTION_ERROR : EU4_OK;
            if (status == EU4_OK) {
                status = metal_incremental_execute(resources, &destroy_vb, cmd,
                                                   reason, sizeof(reason));
            }
            if (status == EU4_OK) {
                status = metal_incremental_execute(resources, &destroy_tex, cmd,
                                                   reason, sizeof(reason));
            }
            uint32_t repl_vb = EU4_NO_BUFFER;
            uint32_t repl_tex = EU4_NO_TEXTURE_INDEX;
            if (status == EU4_OK) {
                status = metal_incremental_create_buffer(
                    resources, {fixture.full, sizeof(fixture.full)}, false,
                    &repl_vb, reason, sizeof(reason));
            }
            Eu4TextureLevel red_level = fixture.blue_level;
            red_level.data = {fixture.red_rgba, sizeof(fixture.red_rgba)};
            Eu4Texture red_texture = fixture.blue_texture;
            red_texture.levels = &red_level;
            if (status == EU4_OK) {
                status = metal_incremental_create_texture(
                    resources, &red_texture, &repl_tex, reason, sizeof(reason));
            }
            if (status == EU4_OK &&
                (repl_vb == vb || repl_vb == ib || repl_tex == tex)) {
                snprintf(reason, sizeof(reason),
                         "replacement resources reused retired indices");
                status = EU4_EXECUTION_ERROR;
            }
            auto make_custom_draw = [&](uint32_t buf_idx, uint32_t tex_idx,
                                        Eu4Attribute *attr_out,
                                        Eu4TextureBinding *bind_out) {
                *attr_out = fixture.attributes[0];
                attr_out->buffer_index = buf_idx;
                *bind_out = fixture.bindings[0];
                bind_out->texture_index = tex_idx;
                Eu4Operation op = eu4_lifecycle_make_draw(&fixture, 0, 0, 0,
                                                          false, 0);
                op.value.draw.attributes = attr_out;
                op.value.draw.texture_bindings = bind_out;
                return op;
            };
            Eu4Attribute test_attr = {};
            Eu4TextureBinding test_bind = {};
            if (status == EU4_OK) {
                Eu4Operation retired_vb_op = make_custom_draw(
                    vb, repl_tex, &test_attr, &test_bind);
                if (metal_incremental_execute(resources, &retired_vb_op, cmd,
                                              reason, sizeof(reason)) !=
                    EU4_INVALID_INPUT) {
                    snprintf(reason, sizeof(reason),
                             "retired vertex buffer was admitted");
                    status = EU4_EXECUTION_ERROR;
                }
            }
            if (status == EU4_OK) {
                Eu4Operation retired_tex_op = make_custom_draw(
                    repl_vb, tex, &test_attr, &test_bind);
                if (metal_incremental_execute(resources, &retired_tex_op, cmd,
                                              reason, sizeof(reason)) !=
                    EU4_INVALID_INPUT) {
                    snprintf(reason, sizeof(reason),
                             "retired sampled texture was admitted");
                    status = EU4_EXECUTION_ERROR;
                }
            }
            if (status == EU4_OK) {
                reason[0] = '\0';
                Eu4Operation final_draw = make_custom_draw(
                    repl_vb, repl_tex, &test_attr, &test_bind);
                status = metal_incremental_execute(resources, &final_draw, cmd,
                                                   reason, sizeof(reason));
                if (status == EU4_OK) {
                    encoded_draws += 1;
                    status = host_finish_phase(
                        resources, cmd, 0, 4, 4, output.UTF8String,
                        "result.bgra", &submissions, reason, sizeof(reason));
                }
            }
        }
        metal_release(resources);
    }
    NSDictionary *detail = gpu_detail(
        mode, status,
        device != nil ? (device.name ?: @"unknown").UTF8String : "",
        submissions, encoded_draws, true);
    return finish(output, status, detail, @(reason));
}

static int run_engine_draw_mode(NSString *program_path, NSString *output) {
    using namespace eu4::re::gfx;
    struct EngineFixtureMaster {
        Context cb;
        uint8_t tail[kGfxDrawMasterMinSize - sizeof(Context)];
    };
    static_assert(std::is_standard_layout_v<EngineFixtureMaster>);
    static_assert(offsetof(EngineFixtureMaster, cb) == 0);
    static_assert(sizeof(EngineFixtureMaster) >= kGfxDrawMasterMinSize);
    struct CbHeader {
        uint32_t dwords;
        uint32_t pad;
        const void *payload;
    };
    static_assert(sizeof(CbHeader) == kGfxDrawCbHeaderMinSize);
    struct CanaryScratch {
        uint64_t head_canary;
        GfxDrawScratch scratch;
        uint64_t tail_canary;
    };

    static const char vglsl[] =
        "#version 120\nattribute vec2 in_POSITION;\n"
        "void main(){ gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    static const char fglsl[] =
        "#version 120\nuniform vec4 UNIFORM1[9];\n"
        "void main(){ gl_FragColor = UNIFORM1[8]; }\n";

    char reason[512] = {0};
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    Eu4Status status = host_create_device_queue(&device, &queue, reason,
                                                sizeof(reason));
    uint32_t submissions = 0;
    uint32_t encoded_draws = 0;
    Eu4Program prog_desc = {};
    prog_desc.vertex = {(const uint8_t *)vglsl, sizeof(vglsl) - 1};
    prog_desc.fragment = {(const uint8_t *)fglsl, sizeof(fglsl) - 1};
    eu4_workload_set_shader_identities(&prog_desc);

    Eu4MetalProgramTable *prog_table = NULL;
    const Eu4MetalProgram *const *programs = NULL;
    size_t program_count = 0;
    if (status == EU4_OK) {
        status = eu4_metal_load_programs(program_path.UTF8String, 1, 1,
                                         &prog_table, &programs, &program_count,
                                         reason, sizeof(reason));
    }

    uint8_t black_seed[64];
    eu4_lifecycle_fill_opaque_black(black_seed);
    Eu4Target target = {.width = 4,
                        .height = 4,
                        .internal_format = 0x8058u,
                        .samples = 1,
                        .color_bits = {8, 8, 8, 8},
                        .color_texture = -1,
                        .initialization = EU4_ATTACHMENT_SEED,
                        .initial_layout = EU4_LAYOUT_BGRA8,
                        .initial_origin = EU4_ORIGIN_LOWER_LEFT,
                        .initial_color = {black_seed, sizeof(black_seed)}};
    Eu4Workload seed = {};
    seed.targets = &target;
    seed.target_count = 1;
    seed.programs = &prog_desc;
    seed.program_count = 1;
    seed.output_target = 0;

    Eu4MetalResources *resources = NULL;
    if (status == EU4_OK) {
        status = metal_prepare_incremental(device, &seed, programs,
                                           program_count, &resources, reason,
                                           sizeof(reason));
    }

    uint8_t vb_bytes[148] = {};
    const float strip[4][2] = {{-1.0f, -1.0f}, {1.0f, -1.0f}, {-1.0f, 1.0f},
                               {1.0f, 1.0f}};
    for (size_t i = 0; i < 4; i++) {
        memcpy(vb_bytes + 20u + i * 32u, strip[i], sizeof(strip[i]));
    }
    uint32_t vb_index = EU4_NO_BUFFER;
    if (status == EU4_OK) {
        status = metal_incremental_create_buffer(
            resources, {vb_bytes, sizeof(vb_bytes)}, false, &vb_index, reason,
            sizeof(reason));
    }

    auto require_ctrl = [&](bool cond, const char *msg) {
        if (status == EU4_OK && !cond) {
            snprintf(reason, sizeof(reason), "%s", msg);
            status = EU4_EXECUTION_ERROR;
        }
        return status == EU4_OK;
    };

    if (status == EU4_OK) {
        uint8_t shader_bytes[kGfxDrawShaderMinSize] = {};
        const uint32_t h1 = 1u, h2 = 2u;
        const int32_t locs[6] = {-1, 7, -1, -1, -1, -1};
        memcpy(shader_bytes + kGfxDrawShaderMagic1Offset, &h1, sizeof(h1));
        memcpy(shader_bytes + kGfxDrawShaderMagic2Offset, &h2, sizeof(h2));
        memcpy(shader_bytes + kGfxDrawShaderSlotLocationsOffset, locs, sizeof(locs));

        uint8_t payload_a[144] = {};
        uint8_t payload_b[144] = {};
        for (size_t i = 0; i < 8; i++) {
            const float va[4] = {0.1f + 0.05f * (float)i, 0.2f, 0.3f, 0.4f};
            const float vb_f[4] = {0.9f - 0.05f * (float)i, 0.7f, 0.5f, 0.1f};
            memcpy(payload_a + i * 16u, va, 16);
            memcpy(payload_b + i * 16u, vb_f, 16);
        }
        const float red[4] = {1.0f, 0.0f, 0.0f, 1.0f};
        const float green[4] = {0.0f, 1.0f, 0.0f, 1.0f};
        memcpy(payload_a + 8u * 16u, red, 16);
        memcpy(payload_b + 8u * 16u, green, 16);

        uint8_t mutable_payload[144] = {};
        memcpy(mutable_payload, payload_a, 144);
        CbHeader cb_header = {36u, 0u, mutable_payload};

        EngineFixtureMaster master = {};
        const uint32_t gl_mode = 5u;
        const int32_t fallback_count = 4;
        const void *shader_ptr = shader_bytes;
        const void *target_ptr = &target;
        const void *vb_ptr = vb_bytes;
        const uint32_t bound_off = 16u;
        const uint32_t stride = 32u;
        auto write_master = [&](size_t off, const void *src, size_t sz) {
            memcpy(reinterpret_cast<uint8_t *>(&master) + off, src, sz);
        };
        auto read_byte = [&](size_t off) -> uint8_t {
            return reinterpret_cast<const uint8_t *>(&master)[off];
        };
        write_master(kGfxDrawModeOffset, &gl_mode, sizeof(gl_mode));
        write_master(kGfxDrawCountOffset, &fallback_count, sizeof(fallback_count));
        write_master(kGfxDrawShaderOffset, &shader_ptr, sizeof(shader_ptr));
        write_master(kGfxDrawTargetOffset, &target_ptr, sizeof(target_ptr));
        write_master(kGfxDrawVertexBuffer0Offset, &vb_ptr, sizeof(vb_ptr));
        write_master(kGfxDrawVertexOffset0Offset, &bound_off, sizeof(bound_off));
        write_master(kGfxDrawVertexStride0Offset, &stride, sizeof(stride));
        reinterpret_cast<uint8_t *>(&master)[kGfxDrawVertexDirtyOffset] = 1u;

        void *cb_handle = &master.cb;
        gfx_set_constant_buffer(&cb_handle, &cb_header, 1u,
                                kSelectorReadFromBuffer);

        GfxVertexLayout layout = {.slot = 0,
                                  .location = 0,
                                  .name = "in_POSITION",
                                  .components = 2,
                                  .gl_type = 0x1406u,
                                  .normalized = false,
                                  .integer = false,
                                  .divisor = 0,
                                  .element_offset = 4};
        GfxDrawInputs inputs = {};
        inputs.master = &master;
        inputs.master_size = sizeof(master);
        inputs.shader = shader_bytes;
        inputs.shader_size = sizeof(shader_bytes);
        inputs.program_index = 0;
        inputs.program = &prog_desc;
        inputs.target = &target;
        inputs.target_index = 0;
        inputs.vertex_buffer = vb_bytes;
        inputs.vertex_buffer_index = vb_index;
        inputs.layouts = &layout;
        inputs.layout_count = 1;
        inputs.uniform = {.location = 7,
                          .name = "UNIFORM1[0]",
                          .vec4_count = 9,
                          .cb_header = &cb_header,
                          .cb_header_size = sizeof(cb_header),
                          .cb_payload = mutable_payload,
                          .cb_payload_size = sizeof(mutable_payload)};
        inputs.state = eu4_lifecycle_default_state(4, 4);

        const uint64_t kCanary = 0xCAFEBABEDEADBEEFull;
        CanaryScratch guarded = {kCanary, {}, kCanary};
        GfxRetainedUniforms retained = {};
        GfxDrawPrepared prepared = {};
        void *master_handle = &master;

        /* Direct non-rendered host controls. */
        GfxDrawInputs over = inputs;
        over.uniform.vec4_count = 10;
        require_ctrl(
            gfx_draw_prepare(&master_handle, 0, 0, &over, &retained,
                             &guarded.scratch, &prepared, reason,
                             sizeof(reason)) == EU4_UNSUPPORTED &&
                !prepared.has_operation && guarded.head_canary == kCanary &&
                guarded.tail_canary == kCanary,
            "10-vec4 uniform check failed");

        require_ctrl(
            gfx_draw_prepare(&master_handle, 3, 0, &inputs, &retained,
                             &guarded.scratch, &prepared, reason,
                             sizeof(reason)) == EU4_OK &&
                prepared.has_operation &&
                prepared.operation.value.draw.draw.count == 3u,
            "explicit positive count override failed");

        EngineFixtureMaster null_master = master;
        memset(reinterpret_cast<uint8_t *>(&null_master) + kGfxDrawShaderOffset,
               0, sizeof(const void *));
        EngineFixtureMaster null_snap = null_master;
        GfxRetainedUniforms ret_snap = retained;
        GfxDrawInputs null_in = inputs;
        null_in.master = &null_master;
        void *null_handle = &null_master;
        require_ctrl(
            gfx_draw_prepare(&null_handle, 0, 0, &null_in, &retained,
                             &guarded.scratch, &prepared, reason,
                             sizeof(reason)) == EU4_OK &&
                !prepared.has_operation &&
                memcmp(&null_master, &null_snap, sizeof(null_master)) == 0 &&
                memcmp(&retained, &ret_snap, sizeof(retained)) == 0,
            "null-shader snapshot control failed");

        Eu4SamplerBinding syn_samp = {.name = "tex0", .unit = 0};
        Eu4TextureBinding syn_tex = {.unit = 0, .texture_index = 0};
        GfxDrawInputs samp_in = inputs;
        samp_in.samplers = &syn_samp;
        samp_in.sampler_count = 1;
        samp_in.texture_bindings = &syn_tex;
        samp_in.texture_binding_count = 1;
        require_ctrl(
            gfx_draw_prepare(&master_handle, 0, 0, &samp_in, &retained,
                             &guarded.scratch, &prepared, reason,
                             sizeof(reason)) == EU4_OK &&
                prepared.operation.value.draw.sampler_count == 1 &&
                prepared.operation.value.draw.texture_binding_count == 1 &&
                prepared.operation.value.draw.samplers[0].unit == 0 &&
                prepared.operation.value.draw.texture_bindings[0].texture_index == 0,
            "synthetic sampler prepare check failed");

        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        require_ctrl(cmd != nil, "missing command buffer");

        auto verify_prepared = [&](const uint8_t *expected_uniform) {
            const Eu4DrawOperation &d = prepared.operation.value.draw;
            return prepared.has_operation && d.draw.mode == 5u &&
                   d.draw.first == 0 && d.draw.count == 4u &&
                   d.attribute_count == 1 && d.attributes[0].offset == 20 &&
                   d.attributes[0].stride == 32 &&
                   d.attributes[0].buffer_index == vb_index &&
                   d.samplers == nullptr && d.sampler_count == 0 &&
                   d.texture_bindings == nullptr &&
                   d.texture_binding_count == 0 && d.uniform_count == 1 &&
                   d.uniforms[0].data.data == guarded.scratch.uniform_bytes.data() &&
                   d.uniforms[0].data.size == 144u &&
                   guarded.scratch.uniform_used_bytes == 144u &&
                   memcmp(d.uniforms[0].data.data, expected_uniform, 144u) == 0;
        };

        auto run_region = [&](int32_t vx, int32_t vy,
                              const uint8_t *expected_prepared,
                              const uint8_t *expected_retained,
                              uint8_t expect_cb_dirty, uint8_t expect_vb_dirty,
                              bool mutate_before_encode) {
            require_ctrl(read_byte(kDirtyOffset) == expect_cb_dirty &&
                             read_byte(kGfxDrawVertexDirtyOffset) == expect_vb_dirty,
                         "unexpected dirty flag state before draw");
            inputs.state.viewport[0] = vx;
            inputs.state.viewport[1] = vy;
            if (status == EU4_OK) {
                status = gfx_draw_prepare(&master_handle, 0, 0, &inputs,
                                          &retained, &guarded.scratch,
                                          &prepared, reason, sizeof(reason));
            }
            require_ctrl(verify_prepared(expected_prepared) &&
                             read_byte(kDirtyOffset) == expect_cb_dirty &&
                             read_byte(kGfxDrawVertexDirtyOffset) == expect_vb_dirty,
                         "prepare verification failed");
            if (mutate_before_encode) {
                memset(mutable_payload, 0, sizeof(mutable_payload));
                require_ctrl(
                    memcmp(guarded.scratch.uniform_bytes.data(),
                           expected_prepared, 144) == 0,
                    "CPU mutation altered prepared bytes");
                memcpy(mutable_payload, expected_prepared,
                       sizeof(mutable_payload));
            }
            if (status == EU4_OK) {
                status = metal_incremental_execute(
                    resources, &prepared.operation, cmd, reason, sizeof(reason));
            }
            if (status == EU4_OK) {
                encoded_draws++;
                gfx_draw_commit_state(&master_handle, &retained, &prepared);
            }
            memset(guarded.scratch.uniform_bytes.data(), 0x5A, 144);
            require_ctrl(retained.initialized && retained.byte_count == 144 &&
                             memcmp(retained.bytes.data(), expected_retained,
                                    144) == 0 &&
                             read_byte(kDirtyOffset) == 0 &&
                             read_byte(kGfxDrawVertexDirtyOffset) == 0,
                         "post-commit state verification failed");
        };

        /* Region 1 (0,2,2,2): Red A with dirty CB and vertex state. */
        inputs.state.viewport[2] = 2;
        inputs.state.viewport[3] = 2;
        run_region(0, 2, payload_a, payload_a, 1, 1, true);

        /* Region 2 (2,2,2,2): CPU mutated to B with dirty=0 -> draws A. */
        memcpy(mutable_payload, payload_b, 144);
        run_region(2, 2, payload_a, payload_a, 0, 0, false);

        /* Refusal check before Region 3: rebind B, refuse bad program=99. */
        gfx_set_constant_buffer(&cb_handle, &cb_header, 1u,
                                kSelectorReadFromBuffer);
        inputs.state.viewport[0] = 0;
        inputs.state.viewport[1] = 0;
        if (status == EU4_OK) {
            status = gfx_draw_prepare(&master_handle, 0, 0, &inputs, &retained,
                                      &guarded.scratch, &prepared, reason,
                                      sizeof(reason));
        }
        require_ctrl(verify_prepared(payload_b) &&
                         read_byte(kDirtyOffset) == 1 &&
                         read_byte(kGfxDrawVertexDirtyOffset) == 0,
                     "pending B prepare mismatch");
        if (status == EU4_OK) {
            EngineFixtureMaster master_snap = master;
            GfxRetainedUniforms retained_snap = retained;
            Eu4Operation bad_op = prepared.operation;
            bad_op.value.draw.program = 99u;
            if (metal_incremental_execute(resources, &bad_op, cmd, reason,
                                          sizeof(reason)) != EU4_INVALID_INPUT) {
                snprintf(reason, sizeof(reason),
                         "out-of-range program was admitted");
                status = EU4_EXECUTION_ERROR;
            } else {
                reason[0] = '\0';
                require_ctrl(
                    memcmp(&master, &master_snap, sizeof(master)) == 0 &&
                        memcmp(&retained, &retained_snap, sizeof(retained)) == 0,
                    "failed execution altered master or retained state");
            }
        }

        /* Region 3 (0,0,2,2): Dirty B succeeds and commits B. */
        run_region(0, 0, payload_b, payload_b, 1, 0, false);

        /* Region 4 (2,0,2,2): Mutate CPU to A cleanly -> draws B. */
        memcpy(mutable_payload, payload_a, 144);
        run_region(2, 0, payload_b, payload_b, 0, 0, false);

        if (status == EU4_OK) {
            status = host_finish_phase(resources, cmd, 0, 4, 4,
                                       output.UTF8String, "result.bgra",
                                       &submissions, reason, sizeof(reason));
        }
    }

    metal_release(resources);
    eu4_metal_release_programs(prog_table);
    NSDictionary *detail = gpu_detail(
        @"engine-draw", status,
        device != nil ? (device.name ?: @"unknown").UTF8String : "",
        submissions, encoded_draws, true);
    return finish(output, status, detail, @(reason));
}
#endif

static NSString *status_name(Eu4Status status) {
    return status == EU4_OK ? @"completed"
         : status == EU4_UNSUPPORTED ? @"unsupported"
         : status == EU4_INVALID_INPUT ? @"invalid_input" : @"failed";
}

static int status_code(Eu4Status status) {
    return status == EU4_OK ? 0
         : status == EU4_UNSUPPORTED ? 3
         : status == EU4_INVALID_INPUT ? 2 : 4;
}

static int finish(NSString *directory, Eu4Status status, NSDictionary *detail,
                  NSString *reason) {
    NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:detail ?: @{}];
    report[@"execution"] = status_name(status);
    report[@"reason"] = reason ?: @"";
    NSData *body = [NSJSONSerialization dataWithJSONObject:report
                                                   options:NSJSONWritingPrettyPrinted |
                                                           NSJSONWritingSortedKeys
                                                     error:NULL];
    if (body == nil ||
        ![body writeToFile:[directory stringByAppendingPathComponent:@"execution.json"]
                atomically:NO]) {
        fprintf(stderr, "cannot write execution.json\n");
        return 4;
    }
    return status_code(status);
}

static bool parse_observation_identity(const char *text, uint32_t *operation,
                                      uint32_t *target) {
    if (text == NULL || text[0] < '0' || text[0] > '9') return false;
    char *end = NULL;
    errno = 0;
    unsigned long long operation_value = strtoull(text, &end, 10);
    if (errno != 0 || end == text || *end != ':' ||
        operation_value > UINT32_MAX) {
        return false;
    }
    const char *second = end + 1;
    if (second[0] < '0' || second[0] > '9') return false;
    errno = 0;
    unsigned long long target_value = strtoull(second, &end, 10);
    if (errno != 0 || end == second || *end != '\0' ||
        target_value > UINT32_MAX) {
        return false;
    }
    *operation = (uint32_t)operation_value;
    *target = (uint32_t)target_value;
    return true;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *program = nil;
        NSString *mode = @"draw";
        NSMutableArray<NSString *> *observe_arguments = [NSMutableArray array];
        for (int i = 1; i < argc; i += 2) {
            if (i + 1 >= argc) {
                fprintf(stderr, "missing value for argument: %s\n", argv[i]);
                return 2;
            }
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
            else if ([flag isEqualToString:@"--program"]) program = value;
            else if ([flag isEqualToString:@"--mode"]) mode = value;
            else if ([flag isEqualToString:@"--observe"]) {
                [observe_arguments addObject:value];
            } else {
                fprintf(stderr, "unknown argument: %s\n", argv[i]);
                return 2;
            }
        }
        bool is_gl = false;
#ifdef EU4_HOST_GL
        is_gl = true;
#else
        bool is_lifecycle = [mode isEqualToString:@"incremental-lifecycle"];
        bool is_lifecycle_omit =
            [mode isEqualToString:@"incremental-lifecycle-omit-update"];
        bool is_engine = [mode isEqualToString:@"engine-draw"];
        bool is_inc_replay = [mode isEqualToString:@"incremental-draw"] ||
                             [mode isEqualToString:@"incremental-omit"];
        if (!is_lifecycle && !is_lifecycle_omit && !is_engine &&
            !is_inc_replay && ![mode isEqualToString:@"draw"] &&
            ![mode isEqualToString:@"omit"]) {
            fprintf(stderr, "unknown mode\n");
            return 2;
        }
        if ((is_lifecycle || is_lifecycle_omit || is_engine || is_inc_replay) &&
            observe_arguments.count > 0) {
            fprintf(stderr, "this mode does not accept --observe\n");
            return 2;
        }
        bool needs_input = [mode isEqualToString:@"draw"] ||
                           [mode isEqualToString:@"omit"] || is_inc_replay;
        if (output == nil || (needs_input && input == nil) ||
            (!needs_input && input != nil) ||
            ((is_lifecycle || is_lifecycle_omit) && program != nil) ||
            (is_engine && program == nil)) {
            fprintf(stderr,
                    "usage: %s --out <dir> [--input <dir>] [--program <artifact>] "
                    "--mode draw|omit|incremental-draw|incremental-omit|"
                    "incremental-lifecycle|incremental-lifecycle-omit-update|engine-draw "
                    "[--observe <operation>:<target> ...]\n",
                    argv[0]);
            return 2;
        }
#endif
        if (is_gl && (input == nil || output == nil)) {
#ifdef EU4_HOST_GL
            fprintf(stderr, "usage: %s --input <dir> --out <dir> --mode draw|omit|validate-capture "
                    "[--observe <operation>:<target> ...]\n", argv[0]);
#endif
            return 2;
        }
#ifdef EU4_HOST_GL
        if (program != nil) {
            fprintf(stderr, "a derived program artifact applies to the Metal backend only\n");
            return 2;
        }
        int omit = [mode isEqualToString:@"omit"] ? 1 : 0;
        bool capture_admission = [mode isEqualToString:@"validate-capture"];
        if (!capture_admission && omit == 0 && [mode isEqualToString:@"draw"] == NO) {
            fprintf(stderr, "unknown mode\n");
            return 2;
        }
#endif
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
#ifdef EU4_HOST_METAL
        if (is_lifecycle || is_lifecycle_omit) {
            return run_lifecycle_mode(output, mode, is_lifecycle_omit);
        }
        if (is_engine) {
            return run_engine_draw_mode(program, output);
        }
#endif
        char reason[512] = {0};
        Eu4Workload workload;
        Eu4Status status = eu4_workload_load(input.UTF8String, &workload, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            eu4_workload_release(&workload);
            return finish(output, status, nil,
                          [NSString stringWithUTF8String:reason]);
        }
        size_t observation_count = observe_arguments.count;
        Eu4Observation *observations = observation_count > 0
            ? (Eu4Observation *)calloc(observation_count, sizeof(Eu4Observation))
            : NULL;
        if (observation_count > 0 && observations == NULL) {
            eu4_workload_release(&workload);
            return finish(output, EU4_EXECUTION_ERROR, nil,
                          @"out of memory for the observation schedule");
        }
        for (size_t i = 0; i < observation_count; i++) {
            uint32_t operation = 0, target = 0;
            if (!parse_observation_identity(observe_arguments[i].UTF8String,
                                            &operation, &target)) {
                free(observations);
                eu4_workload_release(&workload);
                return finish(output, EU4_INVALID_INPUT, nil,
                              @"an observation argument is not <operation>:<target>");
            }
            observations[i].operation = operation;
            observations[i].target = target;
        }
        Eu4ObservationSchedule schedule = {observations, observation_count};
        NSDictionary *detail = nil;
#ifdef EU4_HOST_GL
        if (capture_admission) {
            status = eu4_gl_capture_domain(&workload, reason, sizeof(reason));
            free(observations);
            eu4_workload_release(&workload);
            return finish(output, status, nil, @(reason));
        }
        eu4_observer_configure(output.UTF8String, omit, observations,
                               observation_count);
        Eu4GlIdentity identity = {};
        status = eu4_replay_gl(&workload, output.UTF8String, &schedule, &identity,
                               reason, sizeof(reason));
        detail = @{@"driver": @{@"vendor": @(identity.vendor),
                                @"renderer": @(identity.renderer),
                                @"version": @(identity.version)}};
#else
        if (is_inc_replay) {
            bool omit = [mode isEqualToString:@"incremental-omit"];
            Eu4MetalIdentity identity = {};
            uint32_t encoded_draws = 0;
            status = eu4_replay_metal_incremental(
                &workload, program != nil ? program.UTF8String : NULL,
                omit ? 0u : UINT32_MAX, output.UTF8String, &identity,
                &encoded_draws, reason, sizeof(reason));
            detail = gpu_detail(mode, status, identity.device,
                                identity.submissions, encoded_draws, false);
        } else {
            bool omit = [mode isEqualToString:@"omit"];
            Eu4MetalIdentity identity = {};
            status = eu4_replay_metal(&workload,
                                      program != nil ? program.UTF8String : NULL,
                                      omit, output.UTF8String, &schedule, &identity,
                                      reason, sizeof(reason));
            detail = @{@"gpu": @{@"mode": omit ? @"omit" : @"draw",
                                 @"prepared": @(status == EU4_OK),
                                 @"completed": @(!omit && status == EU4_OK),
                                 @"device": @(identity.device),
                                 @"submissions": @(identity.submissions)}};
        }
#endif
        /* Bind the retained observation manifest to the workload it describes.
           The comparison can then reject or classify incomparable scopes. */
        NSString *manifest_path = [output stringByAppendingPathComponent:
                                   @"observations.json"];
        NSData *workload_data = [NSData dataWithContentsOfFile:
            [input stringByAppendingPathComponent:@"workload.json"]];
        char digest[65];
        if (workload_data != nil &&
            eu4_sha256_bytes(workload_data.bytes, workload_data.length, digest) &&
            [[NSFileManager defaultManager] fileExistsAtPath:manifest_path]) {
            NSData *manifest_data = [NSData dataWithContentsOfFile:manifest_path];
            NSMutableDictionary *manifest = manifest_data == nil ? nil :
                [NSJSONSerialization JSONObjectWithData:manifest_data
                    options:NSJSONReadingMutableContainers error:NULL];
            if ([manifest isKindOfClass:NSMutableDictionary.class]) {
                manifest[@"input"] = input;
                manifest[@"input_sha256"] = @(digest);
                NSData *updated = [NSJSONSerialization dataWithJSONObject:manifest
                                                                  options:0 error:NULL];
                if (updated != nil) [updated writeToFile:manifest_path atomically:NO];
            }
        }
        free(observations);
        eu4_workload_release(&workload);
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason]);
    }
}
