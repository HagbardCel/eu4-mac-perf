// Trusted executor for one declared reconstructed engine-function input.
//
// stdin line 1 is the function identity; the remaining lines are that function's declared
// host input. `_GfxSetConstantBuffer`: slot (decimal), selector (hex, optional 0x), buffer
// first dword (hex) or `absent`, the 0x130-byte context pre-state (hex). `_GfxForceWireframe`:
// value (hex), object extent (decimal), the initial object bytes (hex, explicit even when they
// match the historical synthetic pattern). The typed ABI adapter runs the reconstructed
// function; one JSON line reports the observed post-state and role checks. There is no path to
// the reference, so the host cannot agree by construction. Diagnostics go to stderr with a
// nonzero exit status; nothing is printed on refusal.

#include "gfx_force_wireframe.hpp"
#include "gfx_set_constant_buffer.hpp"

#include <charconv>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <istream>
#include <ostream>
#include <string>
#include <string_view>
#include <vector>

#include <sys/mman.h>
#include <unistd.h>

#ifndef MAP_ANONYMOUS
#define MAP_ANONYMOUS MAP_ANON
#endif

namespace {

using eu4::re::gfx::Context;

constexpr std::size_t kContextSize = sizeof(Context);
constexpr std::uint32_t kSelectorReadFromBuffer = eu4::re::gfx::kSelectorReadFromBuffer;

int fail(const char *message) {
    std::cerr << "error=" << message << '\n';
    return 2;
}

bool parse_dec(std::string_view text, std::uint64_t &out) {
    const char *end = text.data() + text.size();
    const auto [ptr, error] = std::from_chars(text.data(), end, out);
    return !text.empty() && error == std::errc() && ptr == end;
}

// Optional 0x prefix, at most `max_digits` hexadecimal digits.
bool parse_hex(std::string_view text, std::size_t max_digits, std::uint64_t &out) {
    if (text.size() >= 2 && text[0] == '0' && (text[1] == 'x' || text[1] == 'X')) {
        text.remove_prefix(2);
    }
    const char *end = text.data() + text.size();
    const auto [ptr, error] = std::from_chars(text.data(), end, out, 16);
    return !text.empty() && text.size() <= max_digits && error == std::errc() && ptr == end;
}

bool parse_bytes(std::string_view text, std::size_t count, std::uint8_t *out) {
    if (text.size() != count * 2) return false;
    for (std::size_t i = 0; i < count; ++i) {
        std::uint64_t byte = 0;
        const char *begin = text.data() + i * 2;
        const auto [ptr, error] = std::from_chars(begin, begin + 2, byte, 16);
        if (error != std::errc() || ptr != begin + 2) return false;
        out[i] = static_cast<std::uint8_t>(byte);
    }
    return true;
}

bool read_trimmed(std::istream &in, std::string &line) {
    if (!std::getline(in, line)) return false;
    const auto first = line.find_first_not_of(" \t\r");
    if (first == std::string::npos) {
        line.clear();
        return true;
    }
    const auto last = line.find_last_not_of(" \t\r");
    line = line.substr(first, last - first + 1);
    return true;
}

std::string hex_bytes(const std::uint8_t *bytes, std::size_t size) {
    static const char kDigits[] = "0123456789abcdef";
    std::string text;
    text.reserve(size * 2);
    for (std::size_t i = 0; i < size; ++i) {
        text.push_back(kDigits[bytes[i] >> 4]);
        text.push_back(kDigits[bytes[i] & 0xF]);
    }
    return text;
}

struct Scenario final {
    std::uint32_t slot = 0;
    std::uint32_t selector = 0;
    bool buffer_absent = false;
    std::uint32_t first_dword = 0;
    std::uint8_t context[kContextSize] = {};
};

bool load_scenario(std::istream &in, Scenario &scenario) {
    std::string line;
    std::uint64_t value = 0;
    if (!read_trimmed(in, line) || !parse_dec(line, value) ||
        value >= eu4::re::gfx::kSlotCount) return false;
    scenario.slot = static_cast<std::uint32_t>(value);
    if (!read_trimmed(in, line) || !parse_hex(line, 8, value)) return false;
    scenario.selector = static_cast<std::uint32_t>(value);
    if (!read_trimmed(in, line)) return false;
    if (line == "absent") {
        scenario.buffer_absent = true;
    } else if (!parse_hex(line, 8, value)) {
        return false;
    } else {
        scenario.first_dword = static_cast<std::uint32_t>(value);
    }
    if (scenario.buffer_absent && scenario.selector == kSelectorReadFromBuffer) return false;
    return read_trimmed(in, line) && parse_bytes(line, kContextSize, scenario.context);
}

void write_result(std::ostream &out, const Scenario &scenario,
                  const std::uint8_t *pre, const std::uint8_t *post,
                  bool returned_context, bool stored_argument,
                  bool handle_preserved, bool buffer_preserved) {
    out << "{\"function\":\"gfx_set_constant_buffer\",\"context_size\":" << kContextSize
              << ",\"pre\":\"" << hex_bytes(pre, kContextSize)
              << "\",\"post\":\"" << hex_bytes(post, kContextSize)
              << "\",\"returned_context\":" << (returned_context ? "true" : "false")
              << ",\"stored_buffer\":\"" << (stored_argument ? "argument" : "foreign")
              << "\",\"handle_preserved\":" << (handle_preserved ? "true" : "false")
              << ",\"buffer_absent\":" << (scenario.buffer_absent ? "true" : "false")
              << ",\"buffer_preserved\":"
              << (scenario.buffer_absent ? "null" : (buffer_preserved ? "true" : "false"))
              << "}\n";
}

int run_force_wireframe(std::istream &in, std::ostream &out) {
    std::string line;
    std::uint64_t value = 0;
    std::uint64_t size = 0;
    if (!read_trimmed(in, line) || !parse_hex(line, 2, value) || value > 0xFF) {
        return fail("bad-force-wireframe-value");
    }
    if (!read_trimmed(in, line) || !parse_dec(line, size) || size < 0x195 ||
        size > 0x100000) {
        return fail("bad-force-wireframe-extent");
    }
    std::vector<std::uint8_t> object(static_cast<std::size_t>(size));
    std::string pre_line;
    if (!read_trimmed(in, pre_line) || pre_line.size() != size * 2 ||
        !parse_bytes(pre_line, size, object.data())) {
        return fail("bad-force-wireframe-pre");
    }
    const std::vector<std::uint8_t> pre = object;
    eu4::re::gfx::gfx_force_wireframe(object.data(),
                                      static_cast<std::uint8_t>(value));
    out << "{\"function\":\"gfx_force_wireframe\",\"object_size\":"
              << size << ",\"value\":" << value << ",\"pre\":\""
              << hex_bytes(pre.data(), pre.size()) << "\",\"post\":\""
              << hex_bytes(object.data(), object.size()) << "\"}\n";
    return 0;
}

int run_set_constant_buffer(std::istream &in, std::ostream &out) {
    Scenario scenario;
    if (!load_scenario(in, scenario)) return fail("bad-scenario");
    std::uint8_t pre[kContextSize];
    std::memcpy(pre, scenario.context, kContextSize);
    Context ctx{};
    std::memcpy(&ctx, pre, kContextSize);

    void *guard = nullptr;
    std::size_t guard_size = 0;
    const void *buffer = nullptr;
    if (scenario.buffer_absent) {
        // Undeclared buffer contents are unreadable, not zero. The explicit-selector path must
        // never dereference them; the non-null pointer keeps the stored-pointer role observable.
        const long page_size = sysconf(_SC_PAGESIZE);
        if (page_size <= 0) return fail("absent-buffer-unavailable");
        guard_size = static_cast<std::size_t>(page_size);
        guard = mmap(nullptr, guard_size, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (guard == MAP_FAILED) return fail("absent-buffer-unavailable");
        buffer = guard;
    } else {
        buffer = &scenario.first_dword;
    }

    void *context_pointer = &ctx;
    void **handle = &context_pointer;
    const std::uint64_t handle_before =
        static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(context_pointer));
    const std::uint32_t buffer_before = scenario.first_dword;

    // Six-position adapter with garbage in the two positions the original never reads.
    void *const returned = eu4::re::gfx::gfx_set_constant_buffer_abi(
        handle, buffer, 0xDEADBEEFDEADBEEFull, scenario.slot, 0xFEEDFACEFEEDFACEull,
        scenario.selector);

    std::uint8_t post[kContextSize];
    std::memcpy(post, &ctx, kContextSize);
    const bool handle_preserved =
        static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(context_pointer)) ==
        handle_before;
    const bool buffer_preserved = buffer_before == scenario.first_dword;
    if (guard != nullptr) (void)munmap(guard, guard_size);

    std::uint64_t stored_pointer = 0;
    std::memcpy(&stored_pointer,
                post + eu4::re::gfx::kBufferBase + scenario.slot * eu4::re::gfx::kSlotStride,
                sizeof stored_pointer);

    write_result(out, scenario, pre, post, returned == static_cast<void *>(&ctx),
                 stored_pointer ==
                     static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(buffer)),
                 handle_preserved, buffer_preserved);
    return 0;
}

}  // namespace

namespace eu4::experiment {

int run(std::istream &in, std::ostream &out) {
    std::string function;
    if (!read_trimmed(in, function)) return fail("missing-function");
    if (function == "gfx_set_constant_buffer") return run_set_constant_buffer(in, out);
    if (function == "gfx_force_wireframe") return run_force_wireframe(in, out);
    return fail("unknown-function");
}

}  // namespace eu4::experiment
