// Offline replay of one recorded shadow scenario against a candidate library.
//
// The recorded addresses are mapped as they were, so the candidate's adapters
// dereference them unchanged. The host stands in for the observer and for the
// original functions; it owns no rendering rule and no comparison.
//
// With a fourth argument it also writes, as JSON per drawing call, the GL state the
// call left and, in the frame of the last call, a digest of the pixels it changed.
// With a fifth, `original`, the functions that set that state and draw are the
// recorded executable's own instead of the candidate's.
//
// Exit codes: 0 report written, 2 unusable input, 75 an address is occupied (a
// fresh process may succeed). The candidate library exits with its own codes.

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach-o/fat.h>
#include <mach-o/loader.h>
#include <mach-o/nlist.h>
#include <mach/mach_vm.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <string>
#include <utility>
#include <vector>

#include "gl/drawable.h"
#include "live/gl_shadow_sites.h"
#include "live/live_patch.h"
#include "live/shadow_contract.h"

// Covers the engine's fixed image and the allocations just above it. Linked without
// ASLR, this zero-filled region lies where the recorded executable had them.
__attribute__((used)) static char g_image_reserve[0x70000000];

namespace {

struct Blob {
    std::vector<std::pair<const uint8_t *, uint32_t>> chunks;
    std::size_t size = 0;
    void copy_to(uint8_t *out) const {
        for (const auto &chunk : chunks) {
            std::memcpy(out, chunk.first, chunk.second);
            out += chunk.second;
        }
    }
};
struct Write {
    uint64_t address = 0;
    const Blob *bytes = nullptr;
};
using Values = std::map<int, std::deque<const Blob *>>;
struct Recorded {
    uint64_t invocation = 0;
    int site = 0;
    uint64_t args[6] = {};
    std::vector<Write> pre, post;
    Values values;
    uint64_t result = 0;
};

std::vector<uint8_t> g_file;
std::deque<Blob> g_blobs;
std::vector<Recorded> g_calls;
Recorded *g_call;

struct Issue {
    bool set = false;
    std::string kind, selector, reason, detail;
    uint64_t invocation = 0;
} g_issue;
uint64_t g_matched_presents;
std::string g_incomplete;

[[noreturn]] void refuse(int code, const char *reason) {
    std::fprintf(stderr, "eu4-scenario-host: %s\n", reason);
    std::exit(code);
}

void parse(const char *path) {
    FILE *file = std::fopen(path, "rb");
    if (file == nullptr) refuse(2, "scenario is unreadable");
    std::fseek(file, 0, SEEK_END);
    const long size = std::ftell(file);
    std::fseek(file, 0, SEEK_SET);
    g_file.resize(size > 0 ? static_cast<std::size_t>(size) : 0);
    const bool read = std::fread(g_file.data(), 1, g_file.size(), file) == g_file.size();
    std::fclose(file);
    const std::size_t magic = sizeof(EU4_SCENARIO_MAGIC) - 1;
    if (!read || g_file.size() < magic ||
        std::memcmp(g_file.data(), EU4_SCENARIO_MAGIC, magic) != 0)
        refuse(2, "not a replay scenario");

    // tools/scenario.py verifies the stream; this only has to stay in bounds.
    std::size_t at = magic;
    const auto take = [&](std::size_t count) {
        if (count > g_file.size() - at) refuse(2, "scenario is truncated");
        at += count;
        return g_file.data() + at - count;
    };
    std::vector<std::pair<const uint8_t *, uint32_t>> chunks;
    Recorded call;
    while (at < g_file.size()) {
        const uint8_t tag = *take(1);
        if (tag == EU4_SCENARIO_CHUNK) {
            uint32_t length = 0;
            std::memcpy(&length, take(4), 4);
            (void)take(32);
            chunks.emplace_back(take(length), length);
            continue;
        }
        if (tag == EU4_SCENARIO_BLOB) {
            uint32_t length = 0, parts = 0;
            std::memcpy(&length, take(4), 4);
            std::memcpy(&parts, take(4), 4);
            Blob blob;
            for (uint32_t i = 0; i < parts; ++i) {
                uint32_t part = 0;
                std::memcpy(&part, take(4), 4);
                if (part >= chunks.size()) refuse(2, "scenario blob is malformed");
                blob.chunks.push_back(chunks[part]);
                blob.size += chunks[part].second;
            }
            if (blob.size != length) refuse(2, "scenario blob is malformed");
            g_blobs.push_back(std::move(blob));
            continue;
        }
        const uint8_t count = *take(1);
        uint32_t index = 0;
        uint64_t words[10] = {};
        std::memcpy(&index, take(4), 4);
        if (count > 10) refuse(2, "scenario record is malformed");
        std::memcpy(words, take(8u * count), 8u * count);
        static const Blob none;
        const Blob *blob = index < g_blobs.size() ? &g_blobs[index] : &none;
        if (tag == EU4_SCENARIO_CALL) {
            call = Recorded{};
            call.invocation = words[0];
            call.site = static_cast<int>(words[1]);
            std::memcpy(call.args, words + 4, sizeof call.args);
        } else if (tag == EU4_SCENARIO_VALUE) {
            call.values[static_cast<int>(words[0])].push_back(blob);
        } else if (tag == EU4_SCENARIO_PRE) {
            call.pre.push_back({words[0], blob});
        } else if (tag == EU4_SCENARIO_POST) {
            call.post.push_back({words[0], blob});
        } else if (tag == EU4_SCENARIO_RETURN) {
            call.result = words[0];
        } else if (tag == EU4_SCENARIO_END) {
            g_calls.push_back(std::move(call));
        } else {
            refuse(2, "scenario record is unknown");
        }
    }
    if (g_calls.empty()) refuse(2, "scenario has no calls");
}

[[noreturn]] void missing_import() { refuse(2, "the original called an unresolved import"); }

// Candidate bodies read constants of the engine image that no adapter records.
// Those are fixed by the admitted executable, so its __TEXT goes where it was. With
// `runs` the original code can be called too: its data and imports are in place.
void load_image(const char *path, bool runs) {
    std::vector<uint8_t> file;
    FILE *stream = std::fopen(path, "rb");
    if (stream == nullptr) refuse(2, "executable is unreadable");
    std::fseek(stream, 0, SEEK_END);
    file.resize(static_cast<std::size_t>(std::max(std::ftell(stream), 0l)));
    std::fseek(stream, 0, SEEK_SET);
    const bool read = std::fread(file.data(), 1, file.size(), stream) == file.size();
    std::fclose(stream);
    const auto at = [&]<typename T>(uint64_t offset, T, uint64_t count = 1) {
        if (!read || offset > file.size() || count > (file.size() - offset) / sizeof(T))
            refuse(2, "executable is truncated");
        return reinterpret_cast<const T *>(file.data() + offset);
    };
    uint64_t slice = 0;
    const fat_header *fat = at(0, fat_header{});
    if (fat->magic == OSSwapHostToBigInt32(FAT_MAGIC))
        for (uint32_t i = 0; i < OSSwapBigToHostInt32(fat->nfat_arch); ++i) {
            const fat_arch *arch = at(sizeof *fat + i * sizeof(fat_arch), fat_arch{});
            if (OSSwapBigToHostInt32(arch->cputype) == CPU_TYPE_X86_64)
                slice = OSSwapBigToHostInt32(arch->offset);
        }
    const mach_header_64 *header = at(slice, mach_header_64{});
    if (header->magic != MH_MAGIC_64 || header->cputype != CPU_TYPE_X86_64)
        refuse(2, "executable has no x86-64 image");
    // Below the reserve lies this host's own code.
    const uint64_t low = (reinterpret_cast<uint64_t>(g_image_reserve) + vm_page_mask) &
                         ~static_cast<uint64_t>(vm_page_mask);
    const uint64_t high = reinterpret_cast<uint64_t>(g_image_reserve) + sizeof g_image_reserve;
    std::vector<section_64> pointers;
    symtab_command symbols = {};
    dysymtab_command dynamic = {};
    uint64_t next = slice + sizeof *header;
    for (uint32_t i = 0; i < header->ncmds; ++i) {
        const load_command *command = at(next, load_command{});
        if (command->cmd == LC_SYMTAB) symbols = *at(next, symtab_command{});
        if (command->cmd == LC_DYSYMTAB) dynamic = *at(next, dysymtab_command{});
        if (command->cmd == LC_SEGMENT_64) {
            const segment_command_64 *segment = at(next, segment_command_64{});
            const bool text = std::strncmp(segment->segname, SEG_TEXT, 16) == 0;
            const bool data = std::strncmp(segment->segname, SEG_DATA, 16) == 0;
            mach_vm_address_t begin = std::max(segment->vmaddr, low);
            const uint64_t end = std::min(segment->vmaddr + segment->filesize, high);
            if ((text || (data && runs)) && begin < end) {
                if (runs && (mach_vm_allocate(mach_task_self(), &begin, end - begin,
                                              VM_FLAGS_FIXED | VM_FLAGS_OVERWRITE) !=
                                 KERN_SUCCESS ||
                             mach_vm_protect(mach_task_self(), begin, end - begin, false,
                                             VM_PROT_ALL) != KERN_SUCCESS))
                    refuse(2, "the original code cannot be mapped");
                const uint64_t source = slice + segment->fileoff + (begin - segment->vmaddr);
                std::memcpy(reinterpret_cast<void *>(begin), at(source, uint8_t{}, end - begin),
                            end - begin);
            }
            const auto *section = at(next + sizeof *segment, section_64{}, segment->nsects);
            for (uint32_t n = 0; data && n < segment->nsects; ++n)
                if ((section[n].flags & SECTION_TYPE) == S_LAZY_SYMBOL_POINTERS ||
                    (section[n].flags & SECTION_TYPE) == S_NON_LAZY_SYMBOL_POINTERS)
                    pointers.push_back(section[n]);
        }
        next += command->cmdsize;
    }
    if (!runs) return;
    const auto *table = at(slice + symbols.symoff, nlist_64{}, symbols.nsyms);
    const auto *names = at(slice + symbols.stroff, char{}, symbols.strsize);
    const auto *indirect = at(slice + dynamic.indirectsymoff, uint32_t{}, dynamic.nindirectsyms);
    for (const section_64 &section : pointers)
        for (uint64_t n = 0; n < section.size / sizeof(void *); ++n) {
            const uint32_t symbol = indirect[section.reserved1 + n];
            if ((symbol & (INDIRECT_SYMBOL_LOCAL | INDIRECT_SYMBOL_ABS)) != 0 ||
                (table[symbol].n_type & N_TYPE) != N_UNDF)
                continue;
            void *found = dlsym(RTLD_DEFAULT, names + table[symbol].n_un.n_strx + 1);
            reinterpret_cast<void **>(section.addr)[n] =
                found != nullptr ? found : reinterpret_cast<void *>(&missing_import);
        }
    // GLEW's function pointers, which the engine fills at startup.
    for (uint32_t n = 0; n < symbols.nsyms; ++n) {
        const char *name = names + table[n].n_un.n_strx;
        if ((table[n].n_type & N_TYPE) == N_SECT && std::strncmp(name, "___glew", 7) == 0)
            *reinterpret_cast<void **>(table[n].n_value) =
                dlsym(RTLD_DEFAULT, (std::string("gl") + (name + 7)).c_str());
    }
}

// Every recorded byte outside the reserve gets its original page, before any
// library or GL context can take the address.
void map_recorded_memory() {
    const uint64_t page = vm_page_size;
    const uint64_t low = reinterpret_cast<uint64_t>(g_image_reserve);
    const uint64_t high = low + sizeof g_image_reserve;
    std::vector<std::pair<uint64_t, uint64_t>> pages;
    const auto need = [&](uint64_t begin, uint64_t end) {
        if (begin < end)
            pages.emplace_back(begin / page * page, (end + page - 1) / page * page);
    };
    for (const Recorded &call : g_calls)
        for (const auto *writes : {&call.pre, &call.post})
            for (const Write &write : *writes) {
                const uint64_t end = write.address + write.bytes->size;
                need(write.address, std::min(end, low));
                need(std::max(write.address, high), end);
            }
    std::sort(pages.begin(), pages.end());
    for (std::size_t i = 0; i < pages.size();) {
        mach_vm_address_t begin = pages[i].first;
        uint64_t end = pages[i].second;
        for (++i; i < pages.size() && pages[i].first <= end; ++i)
            end = std::max(end, pages[i].second);
        if (mach_vm_allocate(mach_task_self(), &begin, end - begin, VM_FLAGS_FIXED) !=
            KERN_SUCCESS) {
            std::fprintf(stderr, "eu4-scenario-host: 0x%llx-0x%llx\n",
                         static_cast<uint64_t>(begin), end);
            refuse(75, "a recorded address is occupied");
        }
    }
}

void apply(const std::vector<Write> &writes) {
    for (const Write &write : writes)
        write.bytes->copy_to(reinterpret_cast<uint8_t *>(write.address));
}

// The stand-in for one original function: its recorded effects and result.
template <typename R> R original_result() {
    apply(g_call->post);
    if constexpr (std::is_pointer_v<R>)
        return reinterpret_cast<R>(static_cast<uintptr_t>(g_call->result));
    else if constexpr (!std::is_void_v<R>)
        return static_cast<R>(g_call->result);
}

template <typename T> T argument(uint64_t word) {
    if constexpr (std::is_pointer_v<T>) {
        return reinterpret_cast<T>(static_cast<uintptr_t>(word));
    } else if constexpr (std::is_floating_point_v<T>) {
        T value;
        std::memcpy(&value, &word, sizeof value);
        return value;
    } else {
        return static_cast<T>(word);
    }
}

template <typename F> struct Thunk;
template <typename R, typename... A> struct Thunk<R (*)(A...)> {
    static R original(A...) { return original_result<R>(); }
    template <std::size_t... I>
    static void invoke_at(void *entry, const uint64_t *args, std::index_sequence<I...>) {
        (void)reinterpret_cast<R (*)(A...)>(entry)(argument<A>(args[I])...);
    }
    static void invoke(void *entry, const uint64_t *args) {
        invoke_at(entry, args, std::index_sequence_for<A...>{});
    }
};

struct Row {
    const char *selector, *symbol, *entry, *body;
    uint32_t entry_rva, hook_rva;
    void *original;
    void (*invoke)(void *, const uint64_t *);
};

// Uncertain entries stop a live run before any effect and are never invoked.
const Row kRows[] = {
#define EU4_ROW(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    {#sel, sym, #sfn, #fn, entry, hook, \
     reinterpret_cast<void *>(&Thunk<ret (*) params>::original), \
     &Thunk<ret (*) params>::invoke},
    EU4_GL_LIVE_SITES(EU4_ROW)
#undef EU4_ROW
#define EU4_ROW(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, ...) \
    {#sel, sym, #sfn, #fn, entry, hook, \
     reinterpret_cast<void *>(&Thunk<void (*) params>::original), \
     &Thunk<void (*) params>::invoke},
    EU4_GL_OPTIONAL_SITES(EU4_ROW)
#undef EU4_ROW
#define EU4_ROW(sel, id, entry, hook, sym, ...) \
    {#sel, sym, nullptr, nullptr, entry, hook, \
     reinterpret_cast<void *>(&Thunk<void (*)()>::original), nullptr},
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_ROW)
#undef EU4_ROW
};
static_assert(sizeof kRows / sizeof kRows[0] == SITE_COUNT);

// Adapters ask for exactly what they compare, so a missing or misshapen
// observation ends the replay. Only an sRGB state may be absent: the original's
// drawable was then queried again.
const Blob *next_value(int kind, std::size_t expected) {
    auto &queue = g_call->values[kind];
    if (queue.empty() && kind == EU4_VALUE_SRGB) return nullptr;
    if (queue.empty() || (expected != 0 && queue.front()->size != expected)) {
        g_incomplete = "a recorded original observation is missing or malformed";
        return nullptr;
    }
    const Blob *value = queue.front();
    queue.pop_front();
    return value;
}

std::string quoted(const std::string &text) {
    std::string out = "\"";
    for (const unsigned char c : text) {
        char escaped[8];
        if (c == '"' || c == '\\') out += '\\', out += static_cast<char>(c);
        else if (c < 0x20) std::snprintf(escaped, sizeof escaped, "\\u%04x", c), out += escaped;
        else out += static_cast<char>(c);
    }
    return out + "\"";
}

}  // namespace

#define EU4_OBSERVER extern "C" __attribute__((visibility("default")))

EU4_OBSERVER int eu4_gl_capture_shadow_entered(int, uint64_t *invocation, uint64_t,
                                               uint64_t, int, uint64_t) {
    *invocation = g_call->invocation;
    return 1;
}
EU4_OBSERVER void eu4_gl_capture_shadow_left(const char *, uint64_t) {}
EU4_OBSERVER void eu4_gl_capture_shadow_outcome(uint64_t, int) {}
EU4_OBSERVER void eu4_gl_capture_shadow_context(void *) {}
EU4_OBSERVER void eu4_gl_capture_shadow_incomplete(const char *reason) {
    if (g_incomplete.empty()) g_incomplete = reason != nullptr ? reason : "incomplete";
}
EU4_OBSERVER void eu4_gl_capture_shadow_issue(const char *kind, const char *selector,
                                              uint32_t, uint64_t invocation, uint64_t,
                                              uint64_t, uint64_t, const char *reason,
                                              const char *detail) {
    if (g_issue.set) return;
    g_issue = {true, kind != nullptr ? kind : "", selector != nullptr ? selector : "",
               reason != nullptr ? reason : "", detail != nullptr ? detail : "",
               invocation};
}
EU4_OBSERVER int eu4_gl_capture_shadow_drawable(Eu4GlDrawableSpec *out) {
    const Blob *value = next_value(EU4_VALUE_DRAWABLE, sizeof *out);
    if (value == nullptr) return 1;
    value->copy_to(reinterpret_cast<uint8_t *>(out));
    return 0;
}
EU4_OBSERVER int eu4_gl_capture_shadow_presented(
    const void *, size_t, uint32_t width, uint32_t height, const char *digest,
    uint64_t, char *o_digest, size_t o_digest_size, uint32_t *o_width,
    uint32_t *o_height) {
    Eu4ScenarioPresent original = {};
    const Blob *value = next_value(EU4_VALUE_PRESENT, sizeof original);
    if (value == nullptr) return -1;
    value->copy_to(reinterpret_cast<uint8_t *>(&original));
    const std::string sha256(original.sha256, sizeof original.sha256);
    if (o_digest != nullptr) std::snprintf(o_digest, o_digest_size, "%s", sha256.c_str());
    if (o_width != nullptr) *o_width = original.width;
    if (o_height != nullptr) *o_height = original.height;
    if (original.width != width || original.height != height || sha256 != digest) return 1;
    ++g_matched_presents;
    return 0;
}

namespace {

int recall(int kind, std::size_t expected, const void **data, std::size_t *size) {
    const Blob *value = next_value(kind, expected);
    if (value == nullptr) return 0;
    // The caller copies before it asks again; one spare byte keeps data non-null.
    static std::vector<uint8_t> assembled;
    assembled.resize(value->size + 1);
    value->copy_to(assembled.data());
    // Candidates read the extent from the end of a target.
    if (kind == EU4_VALUE_TARGET) {
        uint32_t extent[2] = {};
        if (value->size >= sizeof extent)
            std::memcpy(extent, assembled.data() + value->size - sizeof extent, sizeof extent);
        if (extent[0] - 1u >= 8192u || extent[1] - 1u >= 8192u ||
            value->size != std::size_t{extent[0]} * extent[1] * 4u + sizeof extent) {
            g_incomplete = "a recorded draw target is malformed";
            return 0;
        }
    }
    *data = assembled.data();
    *size = value->size;
    return 1;
}

// The GL state a draw used, as far as a body sets it. Enumerations are hexadecimal.
std::string describe_state() {
    const auto integers = [](GLenum name, int count, bool hex = false) {
        GLint values[4] = {};
        glGetIntegerv(name, values);
        std::string out = count > 1 ? "[" : "";
        for (int i = 0; i < count; ++i) {
            char text[24];
            std::snprintf(text, sizeof text, hex ? "\"%#x\"" : "%d", values[i]);
            out += (i ? "," : "") + std::string(text);
        }
        return out + (count > 1 ? "]" : "");
    };
    std::string out = "{\"viewport\":" + integers(GL_VIEWPORT, 4);
    const struct {
        const char *name;
        GLenum value;
        int count;
        bool hex;
    } fields[] = {
        {"scissor", GL_SCISSOR_TEST, 1, false}, {"scissor_box", GL_SCISSOR_BOX, 4, false},
        {"blend", GL_BLEND, 1, false}, {"blend_src_rgb", GL_BLEND_SRC_RGB, 1, true},
        {"blend_dst_rgb", GL_BLEND_DST_RGB, 1, true},
        {"blend_src_alpha", GL_BLEND_SRC_ALPHA, 1, true},
        {"blend_dst_alpha", GL_BLEND_DST_ALPHA, 1, true},
        {"blend_equation_rgb", GL_BLEND_EQUATION_RGB, 1, true},
        {"blend_equation_alpha", GL_BLEND_EQUATION_ALPHA, 1, true},
        {"alpha_test", GL_ALPHA_TEST, 1, false}, {"color_mask", GL_COLOR_WRITEMASK, 4, false},
        {"depth_test", GL_DEPTH_TEST, 1, false}, {"depth_func", GL_DEPTH_FUNC, 1, true},
        {"depth_mask", GL_DEPTH_WRITEMASK, 1, false},
        {"stencil_test", GL_STENCIL_TEST, 1, false}, {"stencil_func", GL_STENCIL_FUNC, 1, true},
        {"stencil_ref", GL_STENCIL_REF, 1, false}, {"cull", GL_CULL_FACE, 1, false},
        {"cull_mode", GL_CULL_FACE_MODE, 1, true}, {"front_face", GL_FRONT_FACE, 1, true},
        {"polygon_mode", GL_POLYGON_MODE, 2, true},
        {"framebuffer_srgb", GL_FRAMEBUFFER_SRGB_EXT, 1, false},
        {"framebuffer", GL_DRAW_FRAMEBUFFER_BINDING_EXT, 1, false},
        {"index_buffer", GL_ELEMENT_ARRAY_BUFFER_BINDING, 1, false}};
    for (const auto &field : fields)
        out += ",\"" + std::string(field.name) + "\":" +
               integers(field.value, field.count, field.hex);
    GLint program = 0, count = 0, active = 0;
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    out += ",\"program\":" + std::to_string(program) + ",\"attributes\":{";
    char name[256], row[512];
    GLint size = 0;
    GLenum type = 0;
    if (program != 0) glGetProgramiv(program, GL_ACTIVE_ATTRIBUTES, &count);
    for (GLint i = 0, rows = 0; i < count; ++i) {
        glGetActiveAttrib(program, i, sizeof name, nullptr, &size, &type, name);
        const GLint location = glGetAttribLocation(program, name);
        if (location < 0) continue;
        GLint values[5] = {};
        const GLenum queries[] = {GL_VERTEX_ATTRIB_ARRAY_SIZE, GL_VERTEX_ATTRIB_ARRAY_TYPE,
                                  GL_VERTEX_ATTRIB_ARRAY_NORMALIZED,
                                  GL_VERTEX_ATTRIB_ARRAY_STRIDE,
                                  GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING};
        for (int q = 0; q < 5; ++q) glGetVertexAttribiv(location, queries[q], &values[q]);
        void *offset = nullptr;
        glGetVertexAttribPointerv(location, GL_VERTEX_ATTRIB_ARRAY_POINTER, &offset);
        std::snprintf(row, sizeof row,
                      "%s\"%s\":{\"location\":%d,\"components\":%d,\"type\":\"%#x\","
                      "\"normalized\":%d,\"stride\":%d,\"offset\":%zu,\"buffer\":%d}",
                      rows++ ? "," : "", name, location, values[0], values[1], values[2],
                      values[3], reinterpret_cast<std::size_t>(offset), values[4]);
        out += row;
    }
    out += "}";
    std::string samplers, uniforms;
    count = 0;
    if (program != 0) glGetProgramiv(program, GL_ACTIVE_UNIFORMS, &count);
    glGetIntegerv(GL_ACTIVE_TEXTURE, &active);
    for (GLint i = 0; i < count; ++i) {
        glGetActiveUniform(program, i, sizeof name, nullptr, &size, &type, name);
        const GLint location = glGetUniformLocation(program, name);
        if (location < 0) continue;
        if (type != GL_SAMPLER_2D && type != GL_SAMPLER_CUBE) {
            GLfloat first[16] = {};
            glGetUniformfv(program, location, first);
            std::snprintf(row, sizeof row, "%s\"%s\":{\"count\":%d,\"first\":\"%g %g %g %g\"}",
                          uniforms.empty() ? "" : ",", name, size, first[0], first[1], first[2],
                          first[3]);
            uniforms += row;
            continue;
        }
        const bool cube = type == GL_SAMPLER_CUBE;
        const GLenum target = cube ? GL_TEXTURE_CUBE_MAP : GL_TEXTURE_2D;
        GLint unit = 0, texture = 0, level[3] = {}, state[6] = {};
        glGetUniformiv(program, location, &unit);
        glActiveTexture(GL_TEXTURE0 + unit);
        glGetIntegerv(cube ? GL_TEXTURE_BINDING_CUBE_MAP : GL_TEXTURE_BINDING_2D, &texture);
        const GLenum face = cube ? GL_TEXTURE_CUBE_MAP_POSITIVE_X : GL_TEXTURE_2D;
        glGetTexLevelParameteriv(face, 0, GL_TEXTURE_WIDTH, &level[0]);
        glGetTexLevelParameteriv(face, 0, GL_TEXTURE_HEIGHT, &level[1]);
        glGetTexLevelParameteriv(face, 0, GL_TEXTURE_INTERNAL_FORMAT, &level[2]);
        const GLenum queries[] = {GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER,
                                  GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, GL_TEXTURE_BASE_LEVEL,
                                  GL_TEXTURE_MAX_LEVEL};
        for (int q = 0; q < 6; ++q) glGetTexParameteriv(target, queries[q], &state[q]);
        GLfloat lod[4] = {};
        glGetTexParameterfv(target, GL_TEXTURE_MIN_LOD, &lod[0]);
        glGetTexParameterfv(target, GL_TEXTURE_MAX_LOD, &lod[1]);
        glGetTexParameterfv(target, GL_TEXTURE_MAX_ANISOTROPY_EXT, &lod[2]);
        glGetTexEnvfv(GL_TEXTURE_FILTER_CONTROL, GL_TEXTURE_LOD_BIAS, &lod[3]);
        std::snprintf(row, sizeof row,
                      "%s\"%s\":{\"unit\":%d,\"texture\":%d,\"format\":\"%#x\",\"size\":[%d,%d],"
                      "\"min_filter\":\"%#x\",\"mag_filter\":\"%#x\",\"wrap\":[\"%#x\",\"%#x\"],"
                      "\"levels\":[%d,%d],\"lod\":[%g,%g],\"anisotropy\":%g,\"lod_bias\":%g}",
                      samplers.empty() ? "" : ",", name, unit, texture, level[2], level[0],
                      level[1], state[0], state[1], state[2], state[3], state[4], state[5],
                      lod[0], lod[1], lod[2], lod[3]);
        samplers += row;
    }
    glActiveTexture(active);
    while (glGetError() != GL_NO_ERROR) {}
    return out + ",\"samplers\":{" + samplers + "},\"uniforms\":{" + uniforms + "}}";
}

// Every target drawn since the last presentation, as its latest drawing call left it.
std::map<uint64_t, std::vector<uint8_t>> g_targets;
uint64_t g_drawn = 0;  // the latest of them
std::string g_draws;

void observe_draw(void *library, uint64_t invocation, bool pixels) {
    static std::string state;
    static const auto read =
        reinterpret_cast<int (*)(uint64_t *, const uint8_t **, std::size_t *, void (*)())>(
            dlsym(library, "eu4_gl_shadow_target"));
    uint64_t identity = 0;
    const uint8_t *data = nullptr;
    std::size_t size = 0;
    if (read == nullptr ||
        !read(&identity, pixels ? &data : nullptr, &size, [] { state = describe_state(); }))
        return;
    g_draws += (g_draws.empty() ? "{\"" : ",\n\"") + std::to_string(invocation) + "\":{";
    if (!state.empty()) g_draws += "\"gl\":" + state;  // a Metal candidate has none
    if (data != nullptr) {
        g_drawn = identity;
        std::vector<uint8_t> &before = g_targets[identity];
        if (before.size() != size) before.assign(size, 0);
        uint64_t changed = 0, digest = 0;
        for (std::size_t i = 0; i + 4 <= size; i += 4) {
            uint32_t pixel;
            std::memcpy(&pixel, data + i, sizeof pixel);
            if (std::memcmp(&before[i], &pixel, sizeof pixel) == 0) continue;
            std::memcpy(&before[i], &pixel, sizeof pixel);
            ++changed;
            digest = (digest ^ (uint64_t{i} << 32 ^ pixel)) * 0x9e3779b97f4a7c15u;
            digest ^= digest >> 29;
        }
        char text[80];
        std::snprintf(text, sizeof text, "%s\"changed\":%llu,\"digest\":\"%016llx\"",
                      state.empty() ? "" : ",", changed, digest);
        g_draws += text;
    }
    g_draws += "}";
}

// Sends one body of the library to the original function it reconstructs.
void redirect(void *library, const Row &row) {
    auto *body = static_cast<uint8_t *>(dlsym(library, row.body));
    if (body == nullptr) return;  // not reconstructed yet
    uint8_t jump[14] = {0xff, 0x25};
    const uint64_t entry = 0x100000000u + row.entry_rva;
    std::memcpy(jump + 6, &entry, sizeof entry);
    const auto at = reinterpret_cast<mach_vm_address_t>(body);
    if (mach_vm_protect(mach_task_self(), at, sizeof jump, false,
                        VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY) != KERN_SUCCESS)
        refuse(2, "a body cannot be redirected to the original");
    std::memcpy(body, jump, sizeof jump);
    if (mach_vm_protect(mach_task_self(), at, sizeof jump, false,
                        VM_PROT_READ | VM_PROT_EXECUTE) != KERN_SUCCESS)
        refuse(2, "a body cannot be redirected to the original");
}

void *required(void *library, const std::string &name) {
    void *symbol = dlsym(library, name.c_str());
    if (symbol == nullptr) refuse(2, ("candidate lacks " + name).c_str());
    return symbol;
}

}  // namespace

int main(int argc, char **argv) {
    const bool runs = argc == 7;
    if (argc < 5 || argc > 7)
        refuse(2, "usage: eu4-scenario-host SCENARIO LIBRARY EXECUTABLE LAST_CALL "
                  "[DRAWS [original]]");
    parse(argv[1]);
    const uint64_t last = std::strtoull(argv[4], nullptr, 10);
    while (!g_calls.empty() && g_calls.back().invocation != last) g_calls.pop_back();
    if (g_calls.empty()) refuse(2, "the scenario holds no such last call");
    map_recorded_memory();
    load_image(argv[3], runs);

    void *library = dlopen(argv[2], RTLD_NOW | RTLD_GLOBAL);
    if (library == nullptr) refuse(2, dlerror());

    const Blob *first = nullptr;
    for (Recorded &call : g_calls)
        if (first == nullptr && !call.values[EU4_VALUE_DRAWABLE].empty())
            first = call.values[EU4_VALUE_DRAWABLE].front();
    Eu4GlDrawableSpec spec = {};
    if (first == nullptr || first->size != sizeof spec)
        refuse(2, "scenario records no original drawable");
    first->copy_to(reinterpret_cast<uint8_t *>(&spec));
    Eu4GlNativeDrawable *original = nullptr;
    char reason[512] = {};
    if (eu4_gl_native_drawable_open(&spec, &original, reason, sizeof reason) != EU4_OK ||
        !eu4_gl_native_drawable_make_current(original))
        refuse(2, "the recorded original drawable cannot be created");

    std::vector<Eu4LiveSite> sites(SITE_COUNT);
    std::vector<void *> originals(SITE_COUNT);
    for (int i = 0; i < SITE_COUNT; ++i) {
        sites[i].selector = kRows[i].selector;
        sites[i].symbol = kRows[i].symbol;
        sites[i].entry_rva = kRows[i].entry_rva;
        sites[i].rva = kRows[i].hook_rva;
        originals[i] = kRows[i].original;
    }
    reinterpret_cast<void (*)(const Eu4LiveSite *, void *const *, int)>(
        required(library, "eu4_gl_shadow_bind"))(sites.data(), originals.data(), SITE_COUNT);
    // Rename this entry with any change to its callback, so an older library is refused.
    reinterpret_cast<void (*)(decltype(&recall))>(
        required(library, "eu4_gl_shadow_replay"))(recall);

    // Functions whose whole effect is GL state, drawing or the engine master.
    for (const int site :
         {SITE_SHADER, SITE_SET_TEXTURES, SITE_VERTEX_BUFFERS, SITE_SET_INDEX_BUFFER,
          SITE_SET_BLEND_STATE, SITE_SET_DEPTH_STATE, SITE_SET_RASTERIZER_STATE,
          SITE_SET_VIEWPORT, SITE_SET_SCISSOR, SITE_CLEAR, SITE_DRAW, SITE_DRAW_INDEXED,
          SITE_DRAW_INDEXED_INSTANCED, SITE_DRAW_2D_LINES})
        if (runs) redirect(library, kRows[site]);

    // The frame of the last call starts after the presentation before it.
    std::size_t frame = g_calls.size() - 1;
    while (frame > 0 && g_calls[frame - 1].site != SITE_PRESENT) --frame;
    uint64_t replayed = 0;
    std::string unused;
    for (Recorded &call : g_calls) {
        if (call.site < 0 || call.site >= SITE_COUNT || kRows[call.site].invoke == nullptr) {
            g_incomplete = "a recorded call has no replayable entry";
            break;
        }
        void *entry = required(library, kRows[call.site].entry);
        g_call = &call;
        const std::size_t index = static_cast<std::size_t>(&call - g_calls.data());
        const bool draws = call.site == SITE_CLEAR ||
                           std::strncmp(kRows[call.site].selector, "draw", 4) == 0;
        apply(call.pre);
        kRows[call.site].invoke(entry, call.args);
        if (argc >= 6 && draws) observe_draw(library, call.invocation, index >= frame);
        ++replayed;
        if (!g_incomplete.empty()) break;
        for (const auto &values : call.values)
            if (!values.second.empty()) unused = "a recorded observation was left unused";
        if (g_issue.set || !unused.empty()) break;
    }

    const char *status = !g_incomplete.empty() ? "incomplete" : g_issue.set ? "issue"
        : !unused.empty() ? "incomplete" : "clean";
    std::printf("{\"status\": \"%s\", \"reason\": %s, \"replayed\": %llu, "
                "\"matched_presents\": %llu",
                status, quoted(g_incomplete + unused).c_str(),
                static_cast<unsigned long long>(replayed),
                static_cast<unsigned long long>(g_matched_presents));
    if (g_issue.set)
        std::printf(", \"issue\": {\"kind\": %s, \"selector\": %s, \"invocation\": %llu, "
                    "\"reason\": %s, \"detail\": %s}",
                    quoted(g_issue.kind).c_str(), quoted(g_issue.selector).c_str(),
                    static_cast<unsigned long long>(g_issue.invocation),
                    quoted(g_issue.reason).c_str(), quoted(g_issue.detail).c_str());
    std::printf("}\n");
    std::fflush(stdout);
    if (argc >= 6) {
        const std::vector<uint8_t> &target = g_targets[g_drawn];
        const auto write = [](const std::string &path, const void *data, std::size_t size) {
            FILE *file = std::fopen(path.c_str(), "w");
            if (file == nullptr || std::fwrite(data, 1, size, file) != size ||
                std::fclose(file) != 0)
                refuse(2, "the drawing calls cannot be written");
        };
        g_draws += g_draws.empty() ? "{}\n" : "}\n";
        write(argv[5], g_draws.data(), g_draws.size());
        write(std::string(argv[5]) + ".pixels", target.data(), target.size());
    }
    // The candidate's contexts and mappings end with the process.
    std::_Exit(0);
}
