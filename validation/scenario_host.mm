// Offline replay of one recorded shadow scenario against a candidate library.
//
// The recorded addresses are mapped as they were, so the candidate's adapters
// dereference them unchanged. The host stands in for the observer and for the
// original functions; it owns no rendering rule and no comparison.
//
// Exit codes: 0 report written, 2 unusable input, 3 an address is occupied
// (a fresh process may succeed).

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <dlfcn.h>
#include <mach/mach.h>
#include <mach-o/fat.h>
#include <mach-o/loader.h>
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
Values g_prelude;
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
    bool open = false;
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
            open = true;
        } else if (tag == EU4_SCENARIO_VALUE) {
            (open ? call.values : g_prelude)[static_cast<int>(words[0])].push_back(blob);
        } else if (tag == EU4_SCENARIO_PRE) {
            call.pre.push_back({words[0], blob});
        } else if (tag == EU4_SCENARIO_POST) {
            call.post.push_back({words[0], blob});
        } else if (tag == EU4_SCENARIO_RETURN) {
            call.result = words[0];
        } else if (tag == EU4_SCENARIO_END) {
            g_calls.push_back(std::move(call));
            open = false;
        } else {
            refuse(2, "scenario record is unknown");
        }
    }
    if (g_calls.empty()) refuse(2, "scenario has no calls");
}

// Candidate bodies read constants of the engine image that no adapter records.
// Those are fixed by the admitted executable, so its __TEXT goes where it was.
void load_image_text(const char *path) {
    FILE *file = std::fopen(path, "rb");
    if (file == nullptr) refuse(2, "executable is unreadable");
    const auto read_at = [&](uint64_t offset, void *out, std::size_t size) {
        if (std::fseek(file, static_cast<long>(offset), SEEK_SET) != 0 ||
            std::fread(out, 1, size, file) != size)
            refuse(2, "executable is truncated");
    };
    uint64_t slice = 0;
    fat_header fat = {};
    read_at(0, &fat, sizeof fat);
    if (fat.magic == OSSwapHostToBigInt32(FAT_MAGIC))
        for (uint32_t i = 0; i < OSSwapBigToHostInt32(fat.nfat_arch); ++i) {
            fat_arch arch = {};
            read_at(sizeof fat + i * sizeof arch, &arch, sizeof arch);
            if (OSSwapBigToHostInt32(arch.cputype) == CPU_TYPE_X86_64)
                slice = OSSwapBigToHostInt32(arch.offset);
        }
    mach_header_64 header = {};
    read_at(slice, &header, sizeof header);
    if (header.magic != MH_MAGIC_64 || header.cputype != CPU_TYPE_X86_64)
        refuse(2, "executable has no x86-64 image");
    uint64_t at = slice + sizeof header;
    for (uint32_t i = 0; i < header.ncmds; ++i) {
        segment_command_64 segment = {};
        read_at(at, &segment, sizeof(load_command));
        if (segment.cmd == LC_SEGMENT_64) {
            read_at(at, &segment, sizeof segment);
            if (std::strncmp(segment.segname, SEG_TEXT, sizeof segment.segname) == 0) {
                // Below the reserve lies this host's own code.
                const uint64_t low = reinterpret_cast<uint64_t>(g_image_reserve);
                const uint64_t begin = std::max(segment.vmaddr, low);
                const uint64_t end = std::min(segment.vmaddr + segment.filesize,
                                              low + sizeof g_image_reserve);
                if (begin < end)
                    read_at(slice + segment.fileoff + (begin - segment.vmaddr),
                            reinterpret_cast<void *>(begin), end - begin);
            }
        }
        at += segment.cmdsize;
    }
    std::fclose(file);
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
            std::fprintf(stderr, "eu4-scenario-host: reserve 0x%llx-0x%llx, range 0x%llx-0x%llx\n",
                         low, high, pages[0].first, end);
            std::fprintf(stderr, "eu4-scenario-host: 0x%llx-0x%llx\n",
                         static_cast<uint64_t>(begin), end);
            refuse(3, "a recorded address is occupied");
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
    const char *selector, *symbol, *entry;
    uint32_t entry_rva, hook_rva;
    void *original;
    void (*invoke)(void *, const uint64_t *);
};

// Uncertain entries stop a live run before any effect and are never invoked.
const Row kRows[] = {
#define EU4_ROW(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    {#sel, sym, #sfn, entry, hook, reinterpret_cast<void *>(&Thunk<ret (*) params>::original), \
     &Thunk<ret (*) params>::invoke},
    EU4_GL_LIVE_SITES(EU4_ROW)
#undef EU4_ROW
#define EU4_ROW(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, ...) \
    {#sel, sym, #sfn, entry, hook, reinterpret_cast<void *>(&Thunk<void (*) params>::original), \
     &Thunk<void (*) params>::invoke},
    EU4_GL_OPTIONAL_SITES(EU4_ROW)
#undef EU4_ROW
#define EU4_ROW(sel, id, entry, hook, sym, ...) \
    {#sel, sym, nullptr, entry, hook, reinterpret_cast<void *>(&Thunk<void (*)()>::original), nullptr},
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_ROW)
#undef EU4_ROW
};
static_assert(sizeof kRows / sizeof kRows[0] == SITE_COUNT);

const Blob *next_value(int kind) {
    for (Values *values : {g_call != nullptr ? &g_call->values : nullptr, &g_prelude}) {
        if (values == nullptr) continue;
        auto &queue = (*values)[kind];
        if (queue.empty()) continue;
        const Blob *value = queue.front();
        queue.pop_front();
        return value;
    }
    return nullptr;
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
    const Blob *value = next_value(EU4_VALUE_DRAWABLE);
    if (value == nullptr || value->size != sizeof *out) return 1;
    value->copy_to(reinterpret_cast<uint8_t *>(out));
    return 0;
}
EU4_OBSERVER int eu4_gl_capture_shadow_presented(
    const void *, size_t, uint32_t width, uint32_t height, const char *digest,
    uint64_t, char *o_digest, size_t o_digest_size, uint32_t *o_width,
    uint32_t *o_height) {
    const Blob *value = next_value(EU4_VALUE_PRESENT);
    Eu4ScenarioPresent original = {};
    if (value == nullptr || value->size != sizeof original || digest == nullptr) {
        g_incomplete = "no recorded original presentation";
        return -1;
    }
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

int recall(int kind, const void **data, std::size_t *size) {
    const Blob *value = next_value(kind);
    if (value == nullptr) {
        // These observations exist only where an adapter reads the original.
        if (kind == EU4_VALUE_BUFFER || kind == EU4_VALUE_TEXTURE ||
            kind == EU4_VALUE_TARGET || kind == EU4_VALUE_SCISSOR)
            g_incomplete = "the candidate needs an observation that was not recorded";
        return 0;
    }
    // The caller copies before it asks again; one spare byte keeps data non-null.
    static std::vector<uint8_t> assembled;
    assembled.resize(value->size + 1);
    value->copy_to(assembled.data());
    // Candidates read the extent from the end of a target; empty means unreadable.
    if (kind == EU4_VALUE_TARGET && value->size != 0) {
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

void *required(void *library, const std::string &name) {
    void *symbol = dlsym(library, name.c_str());
    if (symbol == nullptr) refuse(2, ("candidate lacks " + name).c_str());
    return symbol;
}

}  // namespace

int main(int argc, char **argv) {
    if (argc != 3 && argc != 4)
        refuse(2, "usage: eu4-scenario-host SCENARIO LIBRARY [EXECUTABLE]");
    parse(argv[1]);
    map_recorded_memory();
    if (argc == 4) load_image_text(argv[3]);

    void *library = dlopen(argv[2], RTLD_NOW | RTLD_GLOBAL);
    if (library == nullptr) refuse(2, dlerror());

    const Blob *first = nullptr;
    for (Recorded &call : g_calls) {
        auto found = call.values.find(EU4_VALUE_DRAWABLE);
        if (found != call.values.end() && !found->second.empty()) {
            first = found->second.front();
            break;
        }
    }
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
    // The one observer entry without a live counterpart.
    reinterpret_cast<void (*)(int (*)(int, const void **, std::size_t *))>(
        required(library, "eu4_gl_shadow_replay"))(recall);

    uint64_t replayed = 0;
    for (Recorded &call : g_calls) {
        if (call.site < 0 || call.site >= SITE_COUNT || kRows[call.site].invoke == nullptr) {
            g_incomplete = "a recorded call has no replayable entry";
            break;
        }
        void *entry = required(library, kRows[call.site].entry);
        g_call = &call;
        apply(call.pre);
        kRows[call.site].invoke(entry, call.args);
        ++replayed;
        if (g_issue.set || !g_incomplete.empty()) break;
    }

    const char *status = !g_incomplete.empty() ? "incomplete" : g_issue.set ? "issue" : "clean";
    std::printf("{\"status\": \"%s\", \"reason\": %s, \"calls\": %zu, \"replayed\": %llu, "
                "\"matched_presents\": %llu",
                status, quoted(g_incomplete).c_str(), g_calls.size(),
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
    // The candidate's contexts and mappings end with the process.
    std::_Exit(0);
}
