/* Trusted replay host, compiled once per backend.
 *
 * The qualifier builds this file with exactly one of EU4_HOST_GL or
 * EU4_HOST_METAL defined, links the matching adapter and, for OpenGL, the
 * trusted observer. It loads one workload through the validator's own loader,
 * runs the shared native adapter and writes one execution report. Development
 * replay builds the same file, so there is one execution path.
 */
#import <Foundation/Foundation.h>

#include <initializer_list>
#include <memory>
#include <vector>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>

#ifdef EU4_HOST_METAL
#include "metal/backend.h"
#include "lifecycle_fixture.h"
#endif

#include "adapter.h"
#include "sha256.h"
#include "workload.h"

#if defined(EU4_HOST_GL) == defined(EU4_HOST_METAL)
#error "define exactly one of EU4_HOST_GL or EU4_HOST_METAL"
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

#ifdef EU4_HOST_GL
#include "../tools/capture/gl_observation.h"
extern "C" void eu4_observer_configure(const char *output_dir, int omit,
                                       const Eu4Observation *observations,
                                       size_t count);
#else
static NSDictionary *gpu_detail(NSString *mode, Eu4Status status,
                                const char *device_name, uint32_t submissions,
                                uint32_t encoded_draws, bool include_controls) {
    NSMutableDictionary *gpu = [@{
        @"mode": mode, @"prepared": @(status == EU4_OK),
        @"completed": @(status == EU4_OK), @"device": @(device_name ?: ""),
        @"submissions": @(submissions), @"encoded_draws": @(encoded_draws)
    } mutableCopy];
    if (include_controls) gpu[@"controls_passed"] = @(status == EU4_OK);
    return @{@"gpu": gpu};
}

static Eu4Status run_dynamic_lifecycle(
    id<MTLDevice> device, id<MTLCommandQueue> queue, Eu4LifecycleFixture &fixture,
    NSString *output, bool omit_update, uint32_t &submissions, uint32_t &draws,
    char *reason, size_t reason_size) {
    Eu4Workload empty = {.output_target = UINT32_MAX};
    Eu4MetalResources *prepared = nullptr;
    auto expect = [&](Eu4Status actual, Eu4Status wanted, const char *label) {
        if (actual == wanted) return true;
        const std::string detail(reason);
        snprintf(reason, reason_size, "%s returned %d, expected %d (%s)",
                 label, actual, wanted, detail.c_str());
        return false;
    };
    if (!expect(eu4_workload_validate(&empty, reason, reason_size), EU4_INVALID_INPUT,
                "ordered empty workload")) return EU4_EXECUTION_ERROR;
    Eu4Status status = metal_prepare_incremental(device, &empty, nullptr, 0,
                                                 &prepared, reason, reason_size);
    if (status != EU4_OK) return status;
    const std::unique_ptr<Eu4MetalResources, decltype(&metal_release)>
        resources(prepared, metal_release);
    id<MTLCommandBuffer> cmd = [queue commandBuffer];
    auto execute = [&](const Eu4Operation &op) {
        Eu4Status result = metal_incremental_execute(prepared, &op, cmd, reason, reason_size);
        if (result == EU4_OK && op.kind == EU4_OP_DRAW) draws++;
        return result;
    };
    auto read = [&](uint32_t target) {
        id<MTLTexture> texture = nil;
        return metal_prepare_readback(prepared, target, cmd, &texture, reason, reason_size);
    };
    auto clear = [&](uint32_t target, uint32_t mask) {
        return Eu4Operation{.kind = EU4_OP_CLEAR, .value = {.clear = {
            .target = target, .mask = mask, .color = {0, 0, 0, 1},
            .depth = 1, .stencil = 7, .state = fixture.render_state}}};
    };
    auto create_texture = [&](uint32_t &index) {
        return metal_incremental_create_texture(prepared, &fixture.blue_texture,
                                                &index, reason, reason_size);
    };
    auto create_program = [&](const Eu4Program &source, const Eu4MetalProgram &metal,
                              uint32_t &index) {
        return metal_incremental_create_program(prepared, &source, &metal, &index,
                                                reason, reason_size);
    };
    uint32_t retired = UINT32_MAX;
    const Eu4Operation missing_draw = {.kind = EU4_OP_DRAW};
    if (!expect(execute(missing_draw), EU4_INVALID_INPUT, "empty draw") ||
        !expect(execute(clear(0, EU4_CLEAR_COLOR)), EU4_INVALID_INPUT, "empty clear") ||
        !expect(read(0), EU4_INVALID_INPUT, "empty readback") ||
        !expect(create_texture(retired), EU4_OK, "fallback texture creation"))
        return EU4_EXECUTION_ERROR;
    const Eu4Operation retire = {.kind = EU4_OP_TEXTURE_DESTROY,
                                 .value = {.texture_destroy = {retired}}};
    cmd = [queue commandBufferWithUnretainedReferences];
    if (!expect(execute(retire), EU4_INVALID_INPUT, "unretained command buffer"))
        return EU4_EXECUTION_ERROR;
    cmd = [queue commandBuffer];
    if (!expect(execute(retire), EU4_OK, "fallback texture retirement") ||
        !expect(execute(retire), EU4_INVALID_INPUT, "double fallback retirement"))
        return EU4_EXECUTION_ERROR;
    [cmd commit];
    [cmd waitUntilCompleted];
    status = metal_incremental_complete(prepared, cmd, reason, reason_size);
    if (status != EU4_OK) return status;
    submissions++;

    uint32_t color_depth = UINT32_MAX, destination = UINT32_MAX;
    int32_t alias = -1, private_texture = -2;
    Eu4Target target = fixture.targets[0];
    target.initial_color = {};
    target.initialization = EU4_ATTACHMENT_UNDEFINED;
    target.internal_format = 0x8051u; /* GL_RGB8 */
    target.color_bits[3] = 0;
    target.depth_bits = 32;
    target.stencil_bits = 8;
    auto create_target = [&](const Eu4Target &input, bool sampleable,
                             uint32_t &index, int32_t &texture) {
        return metal_incremental_create_target(prepared, &input, sampleable,
                                                &index, &texture, reason, reason_size);
    };
    Eu4Operation ordered_clear = clear(0, EU4_CLEAR_DEPTH);
    Eu4Workload ordered = {.targets = &target, .target_count = 1,
                           .programs = &fixture.source, .program_count = 1,
                           .operations = &ordered_clear, .operation_count = 1};
    if (!expect(eu4_workload_validate(&ordered, reason, reason_size), EU4_INVALID_INPUT,
                "ordered undefined colour after depth-only clear")) return EU4_EXECUTION_ERROR;
    Eu4Target bad_target = target;
    bad_target.samples = 2;
    if (!expect(create_target(bad_target, true, color_depth, alias),
                EU4_UNSUPPORTED, "multisampled dynamic target")) return EU4_EXECUTION_ERROR;
    bad_target = target;
    bad_target.color_texture = 0;
    if (!expect(create_target(bad_target, true, color_depth, alias), EU4_INVALID_INPUT,
                "preset texture alias") ||
        !expect(create_target(target, true, color_depth, alias), EU4_OK,
                "sampleable target creation") ||
        !expect(create_target(fixture.targets[1], false, destination, private_texture),
                EU4_OK, "seeded private target creation")) return EU4_EXECUTION_ERROR;
    if (color_depth != 0 || destination != 1 || alias != 1 || private_texture != -1) {
        snprintf(reason, reason_size, "dynamic target indices diverged");
        return EU4_EXECUTION_ERROR;
    }

    uint32_t program = UINT32_MAX, next_program = UINT32_MAX, vertex = UINT32_MAX;
    {
        Eu4MetalProgram temporary = fixture.program;
        Eu4Program source = fixture.source;
        std::vector<uint8_t> caller_bytes[4];
        Eu4Bytes *stages[] = {&source.vertex, &source.fragment, &temporary.vertex, &temporary.fragment};
        for (size_t i = 0; i < 4; i++) {
            auto &bytes = *stages[i];
            caller_bytes[i].assign(bytes.data, bytes.data + bytes.size);
            bytes.data = caller_bytes[i].data();
        }
        if (!expect(create_program(source, temporary, program), EU4_OK,
                    "program creation")) return EU4_EXECUTION_ERROR;
        for (auto &bytes : caller_bytes) memset(bytes.data(), 0, bytes.size());
    }
    Eu4MetalProgram alias_program = fixture.program;
    strcpy(alias_program.fragment_entry, "fmain_target");
    alias_program.samplers[0].flip_v = true;
    uint32_t alias_program_index = UINT32_MAX;
    if (!expect(create_program(fixture.source, alias_program, alias_program_index),
                EU4_OK, "target-oriented program creation")) return EU4_EXECUTION_ERROR;
    for (uint32_t i = 2; i <= 8; i++) {
        if (!expect(create_program(fixture.source, fixture.program, next_program), EU4_OK,
                    "program table growth") || next_program != i) return EU4_EXECUTION_ERROR;
    }
    uint32_t sampled = UINT32_MAX;
    auto create_vertex = [&] {
        return metal_incremental_create_buffer(prepared, {fixture.full, sizeof(fixture.full)},
                                               false, &vertex, reason, reason_size);
    };
    if (!expect(create_vertex(), EU4_OK, "vertex creation") ||
        !expect(create_texture(sampled), EU4_OK, "replacement sampled texture"))
        return EU4_EXECUTION_ERROR;
    Eu4Attribute attr[2];
    Eu4TextureBinding binding[2];
    auto draw = eu4_lifecycle_make_draw(&fixture, &attr[0], vertex, &binding[0],
                                       sampled, color_depth, false, 0);
    auto sample = eu4_lifecycle_make_draw(&fixture, &attr[1], vertex, &binding[1],
                                         (uint32_t)alias, destination, false, 0);
    draw.value.draw.program = program;
    sample.value.draw.program = alias_program_index;
    auto color = clear(color_depth, EU4_CLEAR_COLOR);
    auto depth = clear(color_depth, EU4_CLEAR_DEPTH);
    cmd = [queue commandBuffer];
    auto refuse = [&](const Eu4Operation &op, const char *label) {
        return expect(execute(op), EU4_INVALID_INPUT, label);
    };
    auto encode = [&](const Eu4Operation &op, const char *label) {
        return expect(execute(op), EU4_OK, label);
    };
    draw.value.draw.state.blend = true;
    if (!refuse(draw, "blend onto undefined colour")) return EU4_EXECUTION_ERROR;
    draw.value.draw.state.blend = false;
    auto partial = color;
    partial.value.clear.state.color_mask[0] = 0;
    if (!refuse(partial, "masked clear onto undefined colour")) return EU4_EXECUTION_ERROR;
    partial = color;
    partial.value.clear.state.scissor = true;
    partial.value.clear.state.scissor_box[2] = 2;
    if (!refuse(partial, "scissored clear onto undefined colour")) return EU4_EXECUTION_ERROR;
    partial.value.clear.state.scissor_box[2] = 0;
    if (!encode(partial, "zero-area clear") ||
        !encode(draw, "ordinary draw onto undefined colour") ||
        !refuse(sample, "sampling undefined colour") ||
        !expect(read(color_depth), EU4_INVALID_INPUT, "undefined readback") ||
        metal_target_texture(prepared, color_depth) != nil) return EU4_EXECUTION_ERROR;
    draw.value.draw.state.depth_test = true;
    draw.value.draw.state.depth_func = 0x0201u;  /* GL_LESS: 0 < 1 */
    color.value.clear.state.color_mask[3] = 0;
    color.value.clear.color[3] = 0;
    if (!encode(color, "full effective RGB clear") ||
        !expect(read(color_depth), EU4_OK, "readback with only colour defined") ||
        !encode(depth, "depth clear with writes disabled") ||
        !refuse(draw, "undefined depth after ineffective clear")) return EU4_EXECUTION_ERROR;
    depth.value.clear.state.depth_write = true;
    draw.value.draw.state.stencil_test = true;
    draw.value.draw.state.stencil_func = 0x0202u;  /* GL_EQUAL */
    draw.value.draw.state.stencil_ref = 7;
    if (!encode(depth, "effective depth clear") ||
        !refuse(draw, "undefined stencil after depth clear") ||
        !encode(clear(color_depth, EU4_CLEAR_STENCIL), "effective stencil clear"))
        return EU4_EXECUTION_ERROR;
    auto rejected_fragments = draw;
    rejected_fragments.value.draw.state.depth_func = 0x0204u;  /* GL_GREATER: 0 > 1 fails */
    if (!encode(rejected_fragments, "depth-rejected full quad")) return EU4_EXECUTION_ERROR;
    rejected_fragments = draw;
    rejected_fragments.value.draw.state.stencil_ref = 6;
    if (!encode(rejected_fragments, "stencil-rejected full quad")) return EU4_EXECUTION_ERROR;
    draw.value.draw.state.scissor = true;
    draw.value.draw.state.scissor_box[1] = 2;
    draw.value.draw.state.scissor_box[3] = 2;
    auto alpha = clear(color_depth, EU4_CLEAR_COLOR);
    alpha.value.clear.color[0] = 1;
    alpha.value.clear.color[3] = 0;
    memset(alpha.value.clear.state.color_mask, 0, 3);
    if (!encode(draw, "depth/stencil-tested upper half") ||
        !encode(alpha, "RGB8 alpha-only clear")) return EU4_EXECUTION_ERROR;
    status = eu4_metal_submit_and_read(prepared, cmd, color_depth, 4, 4, output.UTF8String,
                                      "dynamic-target.bgra", &submissions, reason, reason_size);
    if (status != EU4_OK) return status;

    cmd = [queue commandBuffer];
    auto masked = clear(destination, EU4_CLEAR_COLOR);
    masked.value.clear.color[0] = 1;
    masked.value.clear.state.color_mask[1] = masked.value.clear.state.color_mask[2] = 0;
    if (!expect(execute({.kind = EU4_OP_TEXTURE_DESTROY,
                         .value = {.texture_destroy = {(uint32_t)alias}}}),
                EU4_UNSUPPORTED, "standalone destruction of the target alias") ||
        !encode(sample, "sampling the target alias") ||
        (!omit_update && !encode(masked, "masked clear over sampling result")) ||
        !expect(metal_incremental_destroy_target(prepared, color_depth, reason, reason_size),
                EU4_OK, "retiring the target behind encoded sampling")) return EU4_EXECUTION_ERROR;
    status = eu4_metal_submit_and_read(prepared, cmd, destination, 4, 4, output.UTF8String,
                                      "dynamic-alias.bgra", &submissions, reason, reason_size);
    if (status != EU4_OK) return status;
    cmd = [queue commandBuffer];
    if (!encode(clear(destination, EU4_CLEAR_COLOR), "fast clear over the defined alias result"))
        return EU4_EXECUTION_ERROR;
    status = eu4_metal_submit_and_read(prepared, cmd, destination, 4, 4, output.UTF8String,
                                      "defined-fast.bgra", &submissions, reason, reason_size);
    if (status != EU4_OK) return status;
    cmd = [queue commandBuffer];
    uint32_t replacement = UINT32_MAX;
    int32_t replacement_alias = -1;
    if (!expect(create_target(target, true, replacement, replacement_alias), EU4_OK,
                "replacement sampleable target") || replacement != 2 || replacement_alias != 3 ||
        !expect(read(replacement), EU4_INVALID_INPUT, "replacement undefined readback") ||
        metal_target_texture(prepared, replacement) != nil ||
        metal_target_texture(prepared, color_depth) != nil ||
        !expect(read(color_depth), EU4_INVALID_INPUT, "retired readback") ||
        !refuse(sample, "retired texture alias") || !refuse(draw, "retired draw target") ||
        !refuse(color, "retired clear target") ||
        !expect(metal_incremental_destroy_target(prepared, color_depth, reason, reason_size),
                EU4_INVALID_INPUT, "double target retirement")) return EU4_EXECUTION_ERROR;
    binding[1].texture_index = (uint32_t)replacement_alias;
    if (!refuse(sample, "replacement alias has undefined colour")) return EU4_EXECUTION_ERROR;

    Eu4MetalProgram bad_program = fixture.program;
    strcpy(bad_program.vertex_entry, "missing");
    if (!expect(create_program(fixture.source, bad_program, next_program), EU4_OK,
                "registration before lazy function resolution")) return EU4_EXECUTION_ERROR;
    draw.value.draw.target = destination;
    draw.value.draw.program = next_program;
    draw.value.draw.state = fixture.render_state;
    cmd = [queue commandBufferWithUnretainedReferences];
    if (!refuse(draw, "bad program with ineligible command") ||
        !expect(create_vertex(), EU4_OK, "context after ineligible command"))
        return EU4_EXECUTION_ERROR;
    cmd = [queue commandBuffer];
    if (!expect(execute(draw), EU4_EXECUTION_ERROR, "missing native entry point") ||
        !expect(create_vertex(), EU4_INVALID_INPUT, "buffer creation after sticky failure") ||
        !expect(create_texture(sampled), EU4_INVALID_INPUT, "texture creation after sticky failure") ||
        !expect(create_program(fixture.source, fixture.program, next_program), EU4_INVALID_INPUT,
                "program creation after sticky failure") ||
        !expect(create_target(target, true, color_depth, alias), EU4_INVALID_INPUT,
                "target creation after sticky failure")) return EU4_EXECUTION_ERROR;
    reason[0] = 0;
    return EU4_OK;
}

static int run_lifecycle_mode(NSString *output, NSString *mode, bool omit_update) {
    char reason[512] = {0};
    Eu4MetalIdentity identity = {};
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    Eu4Status status = eu4_metal_open_queue(&identity, &device, &queue, reason, sizeof(reason));
    uint32_t submissions = 0, encoded_draws = 0;
    Eu4MetalResources *resources = NULL;

    if (status == EU4_OK) {
        uint8_t black_seed[64];
        eu4_lifecycle_fill_opaque_black(black_seed);
        Eu4LifecycleFixture fixture;
        eu4_lifecycle_fixture_init(&fixture, black_seed);
        const Eu4MetalProgram *table[1] = {&fixture.program};
        Eu4Workload seed = {.targets = fixture.targets, .target_count = 2,
                            .programs = &fixture.source, .program_count = 1};
        status = metal_prepare_incremental(device, &seed, table, 1, &resources, reason, sizeof(reason));

        uint32_t vb = EU4_NO_BUFFER, ib = EU4_NO_BUFFER, tex = EU4_NO_TEXTURE_INDEX;
        auto require_index = [&](bool cond, const char *msg) {
            if (status == EU4_OK && !cond) {
                snprintf(reason, sizeof(reason), "%s", msg);
                status = EU4_EXECUTION_ERROR;
            }
        };
        if (status == EU4_OK) {
            status = metal_incremental_create_buffer(resources, {fixture.small, sizeof(fixture.small)},
                                                     false, &vb, reason, sizeof(reason));
            require_index(vb == 0u, "initial vertex buffer index mismatch");
        }
        if (status == EU4_OK) {
            status = metal_incremental_create_texture(resources, &fixture.blue_texture,
                                                      &tex, reason, sizeof(reason));
            require_index(tex == 0u, "initial sampled texture index mismatch");
        }

        auto run_phase = [&](uint32_t target, const char *filename,
                             std::initializer_list<Eu4Operation> ops) {
            if (status != EU4_OK) return;
            id<MTLCommandBuffer> cmd = [queue commandBuffer];
            if (cmd == nil) {
                snprintf(reason, sizeof(reason), "missing command buffer");
                status = EU4_EXECUTION_ERROR;
                return;
            }
            for (const Eu4Operation &op : ops) {
                status = metal_incremental_execute(resources, &op, cmd, reason, sizeof(reason));
                if (status != EU4_OK) return;
                if (op.kind == EU4_OP_DRAW) encoded_draws++;
            }
            status = eu4_metal_submit_and_read(resources, cmd, target, 4, 4,
                                               output.UTF8String, filename,
                                               &submissions, reason, sizeof(reason));
        };

        auto op_buf_up = [](uint32_t b, const uint8_t *p, size_t n) {
            return Eu4Operation{.kind = EU4_OP_BUFFER_UPDATE,
                                .value = {.buffer_update = {b, 0, {p, n}}}};
        };
        auto op_tex_up = [](uint32_t t, const uint8_t *p) {
            return Eu4Operation{.kind = EU4_OP_TEXTURE_UPDATE,
                                .value = {.texture_update = {t, 0, {p, 16}}}};
        };

        Eu4Attribute live_attr = {};
        Eu4TextureBinding live_binding = {};
        auto make_draw = [&](uint32_t target, uint32_t v, uint32_t t, bool idx, uint32_t i) {
            return eu4_lifecycle_make_draw(&fixture, &live_attr, v, &live_binding, t, target, idx, i);
        };

        run_phase(0, "centre-blue.bgra",
                  {make_draw(0, vb, tex, false, 0)});
        run_phase(0, "full-blue.bgra",
                  {op_buf_up(vb, fixture.full, sizeof(fixture.full)),
                   make_draw(0, vb, tex, false, 0)});
        if (omit_update) {
            run_phase(0, "texture-updated.bgra",
                      {make_draw(0, vb, tex, false, 0)});
        } else {
            run_phase(0, "texture-updated.bgra",
                      {op_tex_up(tex, fixture.green_rgba),
                       make_draw(0, vb, tex, false, 0)});
        }
        if (status == EU4_OK) {
            status = metal_incremental_create_buffer(
                resources, {fixture.degenerate_indices, sizeof(fixture.degenerate_indices)},
                true, &ib, reason, sizeof(reason));
            require_index(ib == 1u, "index buffer index mismatch");
        }
        run_phase(1, "index-before.bgra",
                  {make_draw(1, vb, tex, true, ib)});
        run_phase(1, "index-after.bgra",
                  {op_buf_up(ib, fixture.full_indices, sizeof(fixture.full_indices)),
                   make_draw(1, vb, tex, true, ib)});

        if (status == EU4_OK) {
            id<MTLCommandBuffer> cmd = [queue commandBuffer];
            Eu4Operation destroy_vb = {.kind = EU4_OP_BUFFER_DESTROY,
                                       .value = {.buffer_destroy = {vb}}};
            Eu4Operation destroy_tex = {.kind = EU4_OP_TEXTURE_DESTROY,
                                        .value = {.texture_destroy = {tex}}};
            status = cmd == nil ? EU4_EXECUTION_ERROR : EU4_OK;
            if (status == EU4_OK) {
                status = metal_incremental_execute(resources, &destroy_vb, cmd, reason, sizeof(reason));
            }
            if (status == EU4_OK) {
                status = metal_incremental_execute(resources, &destroy_tex, cmd, reason, sizeof(reason));
            }
            uint32_t repl_vb = EU4_NO_BUFFER, repl_tex = EU4_NO_TEXTURE_INDEX;
            if (status == EU4_OK) {
                status = metal_incremental_create_buffer(
                    resources, {fixture.full, sizeof(fixture.full)}, false,
                    &repl_vb, reason, sizeof(reason));
                require_index(repl_vb == 2u, "replacement vertex buffer index mismatch");
            }
            Eu4TextureLevel red_level = fixture.blue_level;
            red_level.data = {fixture.red_rgba, sizeof(fixture.red_rgba)};
            Eu4Texture red_texture = fixture.blue_texture;
            red_texture.levels = &red_level;
            if (status == EU4_OK) {
                status = metal_incremental_create_texture(resources, &red_texture,
                                                          &repl_tex, reason, sizeof(reason));
                require_index(repl_tex == 1u, "replacement sampled texture index mismatch");
            }
            if (status == EU4_OK) {
                Eu4Operation bad_vb = make_draw(0, vb, repl_tex, false, 0);
                require_index(metal_incremental_execute(resources, &bad_vb, cmd, reason, sizeof(reason)) ==
                                  EU4_INVALID_INPUT,
                              "retired vertex buffer was admitted");
            }
            if (status == EU4_OK) {
                Eu4Operation bad_tex = make_draw(0, repl_vb, tex, false, 0);
                require_index(metal_incremental_execute(resources, &bad_tex, cmd, reason, sizeof(reason)) ==
                                  EU4_INVALID_INPUT,
                              "retired sampled texture was admitted");
            }
            if (status == EU4_OK) {
                reason[0] = '\0';
                Eu4Operation final_draw = make_draw(0, repl_vb, repl_tex, false, 0);
                status = metal_incremental_execute(resources, &final_draw, cmd, reason, sizeof(reason));
                if (status == EU4_OK) {
                    if (final_draw.kind == EU4_OP_DRAW) encoded_draws++;
                    status = eu4_metal_submit_and_read(resources, cmd, 0, 4, 4,
                                                       output.UTF8String, "result.bgra",
                                                       &submissions, reason, sizeof(reason));
                }
            }
        }
        metal_release(resources);
        if (status == EU4_OK) {
            status = run_dynamic_lifecycle(device, queue, fixture, output, omit_update,
                                           submissions, encoded_draws, reason, sizeof(reason));
        }
    }
    return finish(output, status,
                  gpu_detail(mode, status, identity.device, submissions, encoded_draws, true),
                  @(reason));
}

static int run_engine_draw_mode(NSString *program_path, NSString *output) {
    using namespace eu4::re::gfx;
    struct CanaryScratch {
        uint64_t head;
        GfxDrawScratch scratch;
        uint64_t tail;
    };

    char reason[512] = {0};
    Eu4MetalIdentity identity = {};
    id<MTLDevice> device = nil;
    id<MTLCommandQueue> queue = nil;
    Eu4Status status = eu4_metal_open_queue(&identity, &device, &queue, reason, sizeof(reason));
    uint32_t submissions = 0, encoded_draws = 0;

    Eu4EngineFixture f;
    eu4_engine_fixture_init(&f, 0u);

    Eu4MetalProgramTable *prog_table = NULL;
    const Eu4MetalProgram *const *programs = NULL;
    size_t program_count = 0;
    if (status == EU4_OK) {
        status = eu4_metal_load_programs(program_path.UTF8String, 1, 1, &prog_table,
                                         &programs, &program_count, reason, sizeof(reason));
    }

    Eu4MetalResources *resources = NULL;
    Eu4Workload seed = {.output_target = UINT32_MAX};
    if (status == EU4_OK) {
        status = metal_prepare_incremental(device, &seed, nullptr, 0,
                                           &resources, reason, sizeof(reason));
    }
    if (status == EU4_OK) {
        uint32_t target, program;
        int32_t texture;
        status = metal_incremental_create_target(resources, &f.target, false,
                                                 &target, &texture, reason, sizeof(reason));
        if (status == EU4_OK && (programs[0] == nullptr || programs[0]->uniform_count == 0)) {
            snprintf(reason, sizeof(reason), "engine fixture needs a uniform-bearing program");
            status = EU4_INVALID_INPUT;
        }
        if (status == EU4_OK) {
            Eu4MetalProgram temporary = *programs[0];
            std::vector<Eu4MetalUniform> members(temporary.uniforms,
                                                 temporary.uniforms + temporary.uniform_count);
            temporary.uniforms = members.data();
            status = metal_incremental_create_program(resources, &f.prog, &temporary,
                                                       &program, reason, sizeof(reason));
            memset(members.data(), 0, members.size() * sizeof(members[0]));
        }
    }
    eu4_metal_release_programs(prog_table);
    uint32_t vb_index = EU4_NO_BUFFER;
    if (status == EU4_OK) {
        status = metal_incremental_create_buffer(resources, {f.vb, sizeof(f.vb)},
                                                 false, &vb_index, reason, sizeof(reason));
        if (status == EU4_OK && vb_index != 0u) {
            snprintf(reason, sizeof(reason), "unexpected vertex buffer index %u", vb_index);
            status = EU4_EXECUTION_ERROR;
        }
    }

    auto require_ctrl = [&](bool cond, const char *msg) {
        if (status == EU4_OK && !cond) {
            snprintf(reason, sizeof(reason), "%s", msg);
            status = EU4_EXECUTION_ERROR;
        }
    };

    if (status == EU4_OK) {
        const uint64_t kCanary = 0xCAFEBABEDEADBEEFull;
        CanaryScratch guarded = {kCanary, {}, kCanary};
        auto read_byte = [&](size_t off) {
            return reinterpret_cast<const uint8_t *>(&f.master)[off];
        };

        /* Coherent over-capacity control (E1-S01): one vec4 past the per-binding
           capacity with a readable payload; prepare must refuse without touching state. */
        uint8_t m_snap[sizeof(f.master)], r_snap[sizeof(f.retained)];
        auto snap_state = [&]() {
            memcpy(m_snap, &f.master, sizeof(m_snap));
            memcpy(r_snap, &f.retained, sizeof(r_snap));
        };
        auto state_unchanged = [&]() {
            return memcmp(&f.master, m_snap, sizeof(m_snap)) == 0 &&
                   memcmp(&f.retained, r_snap, sizeof(r_snap)) == 0;
        };

        uint8_t over_payload[(kGfxDrawMaxUniformVec4s + 1) * 16] = {};
        Eu4EngineFixture::CbHeader over_hdr = {
            static_cast<std::uint32_t>((kGfxDrawMaxUniformVec4s + 1) * 4), 0u, over_payload};
        gfx_set_constant_buffer(&f.cb_handle, &over_hdr, 1u, kSelectorReadFromBuffer);
        snap_state();
        GfxDrawInputs over = f.inputs;
        over.uniform = {.location = 7,
                        .vec4_count = static_cast<std::uint32_t>(kGfxDrawMaxUniformVec4s + 1),
                        .cb_header = &over_hdr, .cb_header_size = sizeof(over_hdr),
                        .cb_payload = over_payload, .cb_payload_size = sizeof(over_payload)};
        require_ctrl(gfx_draw_prepare(&f.master_handle, 0, 0, &over, &f.retained,
                                      &guarded.scratch, &f.prepared, reason, sizeof(reason)) ==
                             EU4_UNSUPPORTED &&
                         !f.prepared.has_operation && guarded.head == kCanary &&
                         guarded.tail == kCanary && state_unchanged(),
                     "over-capacity canary control failed");
        gfx_set_constant_buffer(&f.cb_handle, &f.cb_hdr, 1u, kSelectorReadFromBuffer);

        if (status == EU4_OK) {
            snap_state();
            require_ctrl(gfx_draw_prepare(&f.master_handle, 3, 0, &f.inputs, &f.retained,
                                          &guarded.scratch, &f.prepared, reason, sizeof(reason)) ==
                                 EU4_OK &&
                             f.prepared.has_operation && f.prepared.operation.value.draw.draw.count == 3u &&
                             state_unchanged(),
                         "explicit count override failed");
        }

        if (status == EU4_OK) {
            Eu4EngineFixture::Master null_m = f.master;
            memset(reinterpret_cast<uint8_t *>(&null_m) + kGfxDrawShaderOffset, 0, sizeof(const void *));
            uint8_t null_snap[sizeof(null_m)];
            memcpy(null_snap, &null_m, sizeof(null_snap));
            memcpy(r_snap, &f.retained, sizeof(r_snap));
            GfxDrawInputs null_in = f.inputs;
            null_in.master = &null_m;
            void *null_h = &null_m;
            require_ctrl(gfx_draw_prepare(&null_h, 0, 0, &null_in, &f.retained, &guarded.scratch,
                                          &f.prepared, reason, sizeof(reason)) == EU4_OK &&
                             !f.prepared.has_operation &&
                             memcmp(&null_m, null_snap, sizeof(null_snap)) == 0 &&
                             memcmp(&f.retained, r_snap, sizeof(r_snap)) == 0,
                         "null-shader snapshot control failed");
        }

        /* Complete sampler preparation-only control (E1-S04), never encoded against engine shader. */
        if (status == EU4_OK) {
            Eu4SamplerBinding syn_s = {.name = "MapSampler", .unit = 0};
            Eu4TextureBinding syn_t = {.unit = 0, .texture_index = 3u,
                                       .sampler = eu4_lifecycle_nearest_sampler()};
            GfxDrawInputs samp_in = f.inputs;
            samp_in.samplers = &syn_s;
            samp_in.sampler_count = 1;
            samp_in.texture_bindings = &syn_t;
            samp_in.texture_binding_count = 1;
            snap_state();
            const Eu4DrawOperation &samp_draw = f.prepared.operation.value.draw;
            require_ctrl(gfx_draw_prepare(&f.master_handle, 0, 0, &samp_in, &f.retained,
                                          &guarded.scratch, &f.prepared, reason, sizeof(reason)) ==
                                 EU4_OK &&
                             samp_draw.sampler_count == 1 && samp_draw.samplers == guarded.scratch.samplers.data() &&
                             samp_draw.texture_binding_count == 1 &&
                             samp_draw.texture_bindings == guarded.scratch.texture_bindings.data() &&
                             strcmp(samp_draw.samplers[0].name, syn_s.name) == 0 &&
                             samp_draw.samplers[0].unit == 0 && samp_draw.texture_bindings[0].unit == 0 &&
                             samp_draw.texture_bindings[0].texture_index == 3u &&
                             memcmp(&samp_draw.texture_bindings[0].sampler, &syn_t.sampler,
                                    sizeof(syn_t.sampler)) == 0 &&
                             state_unchanged(),
                         "synthetic sampler prepare check failed");
        }

        auto verify_prepared = [&](const uint8_t *expected_uniform) {
            const Eu4DrawOperation &d = f.prepared.operation.value.draw;
            return f.prepared.has_operation && d.draw.mode == 5u && d.draw.first == 0 &&
                   d.draw.count == 4u && d.attribute_count == 1 &&
                   d.attributes[0].offset == 20 && d.attributes[0].stride == 32 &&
                   d.attributes[0].buffer_index == vb_index && d.samplers == nullptr &&
                   d.sampler_count == 0 && d.texture_bindings == nullptr &&
                   d.texture_binding_count == 0 && d.uniform_count == 1 &&
                   strcmp(d.uniforms[0].name, "UNIFORM1[0]") == 0 &&
                   d.uniforms[0].data.data == guarded.scratch.uniform_bytes.data() &&
                   d.uniforms[0].data.size == 144u &&
                   guarded.scratch.uniform_used_bytes == 144u &&
                   memcmp(d.uniforms[0].data.data, expected_uniform, 144u) == 0;
        };

        auto run_region = [&](id<MTLCommandBuffer> cmd, int32_t vx, int32_t vy,
                              const uint8_t *exp_prep, const uint8_t *exp_ret,
                              uint8_t exp_cb_dirty, uint8_t exp_vb_dirty, bool mutate_cpu) {
            if (status != EU4_OK) return;
            require_ctrl(read_byte(kDirtyOffset) == exp_cb_dirty &&
                             read_byte(kGfxDrawVertexDirtyOffset) == exp_vb_dirty,
                         "unexpected dirty state before draw");
            f.inputs.state.viewport[0] = vx;
            f.inputs.state.viewport[1] = vy;
            snap_state();
            if (status == EU4_OK) {
                status = gfx_draw_prepare(&f.master_handle, 0, 0, &f.inputs, &f.retained,
                                          &guarded.scratch, &f.prepared, reason, sizeof(reason));
            }
            require_ctrl(verify_prepared(exp_prep) &&
                             read_byte(kDirtyOffset) == exp_cb_dirty &&
                             read_byte(kGfxDrawVertexDirtyOffset) == exp_vb_dirty &&
                             state_unchanged(),
                         "prepare verification failed");
            if (mutate_cpu) {
                memset(f.mutable_payload, 0, 144);
                require_ctrl(memcmp(guarded.scratch.uniform_bytes.data(), exp_prep, 144) == 0,
                             "CPU mutation altered prepared bytes");
                memcpy(f.mutable_payload, exp_prep, 144);
            }
            if (status == EU4_OK) {
                status = metal_incremental_execute(resources, &f.prepared.operation,
                                                   cmd, reason, sizeof(reason));
            }
            if (status == EU4_OK) {
                encoded_draws++;
                gfx_draw_commit_state(&f.master_handle, &f.retained, &f.prepared);
            }
            memset(guarded.scratch.uniform_bytes.data(), 0x5A, 144);
            require_ctrl(f.retained.initialized && f.retained.shader == f.shader &&
                             f.retained.program_index == 0u && f.retained.slot_count == 1 &&
                             f.retained.slots[0].present && f.retained.slots[0].slot == 1 &&
                             f.retained.slots[0].byte_count == 144 &&
                             memcmp(f.retained.slots[0].bytes.data(), exp_ret, 144) == 0 &&
                             read_byte(kDirtyOffset) == 0 &&
                             read_byte(kGfxDrawVertexDirtyOffset) == 0,
                         "post-commit state verification failed");
        };

        id<MTLCommandBuffer> cmd1 = status == EU4_OK ? [queue commandBuffer] : nil;
        require_ctrl(cmd1 != nil, "missing command buffer 1");
        f.inputs.state.viewport[2] = 2;
        f.inputs.state.viewport[3] = 2;

        run_region(cmd1, 0, 2, f.payload_a, f.payload_a, 1, 1, true);
        memcpy(f.mutable_payload, f.payload_b, 144);
        run_region(cmd1, 2, 2, f.payload_a, f.payload_a, 0, 0, false);

        /* Rebind B and verify invalid program is refused without GPU side effect. */
        if (status == EU4_OK) {
            gfx_set_constant_buffer(&f.cb_handle, &f.cb_hdr, 1u, kSelectorReadFromBuffer);
            f.inputs.state.viewport[0] = 0;
            f.inputs.state.viewport[1] = 0;
            snap_state();
            status = gfx_draw_prepare(&f.master_handle, 0, 0, &f.inputs, &f.retained,
                                      &guarded.scratch, &f.prepared, reason, sizeof(reason));
            require_ctrl(verify_prepared(f.payload_b) &&
                             read_byte(kDirtyOffset) == 1 &&
                             read_byte(kGfxDrawVertexDirtyOffset) == 0 &&
                             state_unchanged(),
                         "pending B prepare mismatch");
        }
        if (status == EU4_OK) {
            snap_state();
            Eu4Operation bad_op = f.prepared.operation;
            bad_op.value.draw.program = 99u;
            if (metal_incremental_execute(resources, &bad_op, cmd1, reason, sizeof(reason)) !=
                EU4_INVALID_INPUT) {
                snprintf(reason, sizeof(reason), "out-of-range program was admitted");
                status = EU4_EXECUTION_ERROR;
            } else {
                reason[0] = '\0';
                require_ctrl(state_unchanged(),
                             "failed execution altered master or retained state");
            }
        }
        if (status == EU4_OK) {
            status = eu4_metal_submit_and_read(resources, cmd1, 0, 4, 4, output.UTF8String,
                                               "after-refusal.bgra", &submissions,
                                               reason, sizeof(reason));
        }

        id<MTLCommandBuffer> cmd2 = status == EU4_OK ? [queue commandBuffer] : nil;
        require_ctrl(cmd2 != nil, "missing command buffer 2");
        run_region(cmd2, 0, 0, f.payload_b, f.payload_b, 1, 0, false);
        memcpy(f.mutable_payload, f.payload_a, 144);
        run_region(cmd2, 2, 0, f.payload_b, f.payload_b, 0, 0, false);
        if (status == EU4_OK) {
            status = eu4_metal_submit_and_read(resources, cmd2, 0, 4, 4, output.UTF8String,
                                               "result.bgra", &submissions, reason, sizeof(reason));
        }
    }

    metal_release(resources);
    return finish(output, status,
                  gpu_detail(@"engine-draw", status, identity.device, submissions, encoded_draws, true),
                  @(reason));
}
#endif

static bool parse_unsigned_index(const char *&cursor, uint32_t &value) {
    if (!cursor || *cursor < '0' || *cursor > '9') return false;
    char *end = nullptr;
    errno = 0;
    unsigned long long parsed = strtoull(cursor, &end, 10);
    if (errno || parsed > UINT32_MAX) return false;
    value = (uint32_t)parsed;
    cursor = end;
    return true;
}

static bool parse_observation_identity(const char *text, Eu4Observation &request) {
    if (!parse_unsigned_index(text, request.operation) || *text++ != ':') return false;
    if (strcmp(text, "destination") == 0) {
        request.kind = EU4_OBSERVE_DESTINATION;
        return true;
    }
    if (strncmp(text, "texture:", 8) != 0)
        return parse_unsigned_index(text, request.target) && *text == '\0';
    request.kind = EU4_OBSERVE_TEXTURE;
    text += 8;
    uint32_t level;
    if (!parse_unsigned_index(text, request.target) || *text++ != ':' ||
        !parse_unsigned_index(text, level) || *text || level > INT32_MAX) return false;
    request.level = (int32_t)level;
    return true;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *program = nil;
        NSString *mode = @"draw";
        NSString *stop_after = nil;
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
            else if ([flag isEqualToString:@"--stop-after"]) stop_after = value;
            else if ([flag isEqualToString:@"--observe"]) {
                [observe_arguments addObject:value];
            } else {
                fprintf(stderr, "unknown argument: %s\n", argv[i]);
                return 2;
            }
        }
        if (stop_after && ![mode isEqualToString:@"draw"]) {
            fprintf(stderr, "--stop-after requires draw mode\n");
            return 2;
        }
#ifdef EU4_HOST_GL
        if (input == nil || output == nil) {
            fprintf(stderr, "usage: %s --input <dir> --out <dir> --mode draw|omit|validate-capture|validate-workload "
                    "[--observe <operation>:<target> ...]\n", argv[0]);
            return 2;
        }
        if (program != nil) {
            fprintf(stderr, "a derived program artifact applies to the Metal backend only\n");
            return 2;
        }
        int omit = [mode isEqualToString:@"omit"] ? 1 : 0;
        bool capture_admission = [mode isEqualToString:@"validate-capture"];
        bool workload_admission = [mode isEqualToString:@"validate-workload"];
        if (!capture_admission && !workload_admission && omit == 0 && [mode isEqualToString:@"draw"] == NO) {
            fprintf(stderr, "unknown mode\n");
            return 2;
        }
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
        bool needs_program = is_engine || is_inc_replay;
        if (output == nil || (needs_input && input == nil) ||
            (!needs_input && input != nil) ||
            ((is_lifecycle || is_lifecycle_omit) && program != nil) ||
            (needs_program && program == nil)) {
            fprintf(stderr,
                    "usage: %s --out <dir> [--input <dir>] [--program <artifact>] "
                    "--mode draw|omit|incremental-draw|incremental-omit|"
                    "incremental-lifecycle|incremental-lifecycle-omit-update|engine-draw "
                    "[--observe <operation>:<target> ...]\n",
                    argv[0]);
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
        Eu4Workload loaded;
        Eu4Status status = eu4_workload_load(input.UTF8String, &loaded, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            eu4_workload_release(&loaded);
            return finish(output, status, nil,
                          [NSString stringWithUTF8String:reason]);
        }
        Eu4Workload workload = loaded;
        uint32_t boundary = 0;
        if (stop_after) {
            const char *cursor = stop_after.UTF8String;
            if (![mode isEqualToString:@"draw"] || !parse_unsigned_index(cursor, boundary) ||
                *cursor || boundary >= workload.operation_count) {
                eu4_workload_release(&loaded);
                return finish(output, EU4_INVALID_INPUT, nil, @"invalid bounded replay stop operation");
            }
            workload.operation_count = (size_t)boundary + 1;
        }
        size_t observation_count = observe_arguments.count;
        Eu4Observation *observations = observation_count > 0
            ? (Eu4Observation *)calloc(observation_count, sizeof(Eu4Observation))
            : NULL;
        if (observation_count > 0 && observations == NULL) {
            eu4_workload_release(&loaded);
            return finish(output, EU4_EXECUTION_ERROR, nil,
                          @"out of memory for the observation schedule");
        }
        for (size_t i = 0; i < observation_count; i++) {
            if (!parse_observation_identity(observe_arguments[i].UTF8String, observations[i])) {
                free(observations);
                eu4_workload_release(&loaded);
                return finish(output, EU4_INVALID_INPUT, nil,
                              @"an observation argument is not <operation>:<target>, <operation>:texture:<index>:<level>, or <operation>:destination");
            }
        }
        Eu4ObservationSchedule schedule = {observations, observation_count, stop_after != nil};
        NSDictionary *detail = nil;
#ifdef EU4_HOST_GL
        if (capture_admission || workload_admission) {
            if (capture_admission) status = eu4_gl_capture_domain(&workload, reason, sizeof(reason));
            free(observations);
            eu4_workload_release(&loaded);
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
                if (stop_after) manifest[@"stop_after"] = @(boundary);
                NSData *updated = [NSJSONSerialization dataWithJSONObject:manifest
                                                                  options:0 error:NULL];
                if (updated != nil) [updated writeToFile:manifest_path atomically:NO];
            }
        }
        free(observations);
        eu4_workload_release(&loaded);
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason]);
    }
}
