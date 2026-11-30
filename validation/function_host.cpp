// Trusted executor for one declared `_GfxSetConstantBuffer` input.
//
// The comparator owns the corpus, the expected result and the verdict. This host receives one
// scenario as ordinary data - a context pre-state, a slot, a selector and either the buffer's
// first dword or an explicitly unreadable buffer - runs the reconstructed function through its
// six-position ABI adapter, and writes the observed post-state and the role checks as JSON.
// It has no path to the reference and therefore cannot agree with the candidate by construction.
//
// Usage: function_host <scenario.json> <result.json>
//
// The scenario object carries exactly:
//   id                  string, echoed in the result
//   slot                number in [0, 6)
//   selector            hex string, the function's R9D value
//   buffer_first_dword  hex string, or null when the buffer contents are not declared
//   context             0x130-byte context pre-state as hex
//
// Diagnostics go to stderr with a nonzero exit status; no result file is written on refusal.

#include "../renderer/engine/gfx_set_constant_buffer.hpp"

#include <cctype>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <map>
#include <string>

#include <sys/mman.h>
#include <unistd.h>

#ifndef MAP_ANONYMOUS
#define MAP_ANONYMOUS MAP_ANON
#endif

namespace {

using eu4::re::gfx::Context;

constexpr std::size_t kContextSize = sizeof(Context);
constexpr std::uint32_t kSelectorReadFromBuffer = eu4::re::gfx::kSelectorReadFromBuffer;

struct Field final {
    enum class Kind { Null, String, Number } kind = Kind::Null;
    std::string text;
};

bool parse_json_object(const std::string &text, std::map<std::string, Field> &fields) {
    std::size_t p = 0;
    const auto skip_space = [&] {
        while (p < text.size() && std::isspace(static_cast<unsigned char>(text[p]))) ++p;
    };
    skip_space();
    if (p >= text.size() || text[p] != '{') return false;
    ++p;
    skip_space();
    if (p < text.size() && text[p] == '}') {
        ++p;
        skip_space();
        return p == text.size();
    }
    while (true) {
        skip_space();
        if (p >= text.size() || text[p] != '"') return false;
        ++p;
        std::string key;
        while (p < text.size() && text[p] != '"') {
            if (text[p] == '\\') return false;  // keys emitted by the comparator are plain
            key.push_back(text[p++]);
        }
        if (p >= text.size()) return false;
        ++p;
        skip_space();
        if (p >= text.size() || text[p] != ':') return false;
        ++p;
        skip_space();
        if (p >= text.size()) return false;
        Field field;
        if (text[p] == '"') {
            field.kind = Field::Kind::String;
            ++p;
            while (p < text.size() && text[p] != '"') {
                if (text[p] == '\\') return false;  // values are ids and hex strings
                field.text.push_back(text[p++]);
            }
            if (p >= text.size()) return false;
            ++p;
        } else if (text[p] == 'n') {
            if (text.compare(p, 4, "null") != 0) return false;
            field.kind = Field::Kind::Null;
            p += 4;
        } else if (std::isdigit(static_cast<unsigned char>(text[p]))) {
            field.kind = Field::Kind::Number;
            while (p < text.size() && std::isdigit(static_cast<unsigned char>(text[p]))) {
                field.text.push_back(text[p++]);
            }
        } else {
            return false;
        }
        fields[key] = field;
        skip_space();
        if (p < text.size() && text[p] == ',') {
            ++p;
            continue;
        }
        if (p < text.size() && text[p] == '}') {
            ++p;
            skip_space();
            return p == text.size();
        }
        return false;
    }
}

int fail(const std::string &message) {
    std::cerr << "error=" << message << '\n';
    return 2;
}

int hex_digit(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

// Optional 0x prefix, at most `max_digits` hexadecimal digits.
bool parse_hex(const std::string &text, std::size_t max_digits, std::uint64_t &out) {
    std::size_t p = 0;
    if (text.size() >= 2 && text[0] == '0' && (text[1] == 'x' || text[1] == 'X')) p = 2;
    if (p == text.size() || text.size() - p > max_digits) return false;
    out = 0;
    for (; p < text.size(); ++p) {
        const int digit = hex_digit(text[p]);
        if (digit < 0) return false;
        out = (out << 4) | static_cast<std::uint64_t>(digit);
    }
    return true;
}

bool parse_bytes(const std::string &text, std::size_t expected, std::uint8_t *out) {
    if (text.size() != expected * 2) return false;
    for (std::size_t i = 0; i < expected; ++i) {
        const int high = hex_digit(text[i * 2]);
        const int low = hex_digit(text[i * 2 + 1]);
        if (high < 0 || low < 0) return false;
        out[i] = static_cast<std::uint8_t>((high << 4) | low);
    }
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
    std::string id;
    std::uint32_t slot = 0;
    std::uint32_t selector = 0;
    bool buffer_absent = false;
    std::uint32_t first_dword = 0;
    std::uint8_t context[kContextSize] = {};
};

bool read_field(const std::map<std::string, Field> &fields, const char *key, Field::Kind kind,
                const Field **out) {
    const auto found = fields.find(key);
    if (found == fields.end() || found->second.kind != kind) return false;
    *out = &found->second;
    return true;
}

bool load_scenario(const std::string &path, Scenario &scenario) {
    std::ifstream input(path);
    if (!input) return false;
    const std::string text((std::istreambuf_iterator<char>(input)),
                           std::istreambuf_iterator<char>());
    std::map<std::string, Field> fields;
    if (!parse_json_object(text, fields)) return false;

    const Field *id = nullptr;
    const Field *slot = nullptr;
    const Field *selector = nullptr;
    const Field *dword = nullptr;
    const Field *context = nullptr;
    if (!read_field(fields, "id", Field::Kind::String, &id)) return false;
    if (!read_field(fields, "slot", Field::Kind::Number, &slot)) return false;
    if (!read_field(fields, "selector", Field::Kind::String, &selector)) return false;
    if (!read_field(fields, "context", Field::Kind::String, &context)) return false;
    const auto dword_entry = fields.find("buffer_first_dword");
    if (dword_entry == fields.end()) return false;
    if (dword_entry->second.kind == Field::Kind::String) {
        dword = &dword_entry->second;
    } else if (dword_entry->second.kind != Field::Kind::Null) {
        return false;
    }

    if (id->text.empty()) return false;
    for (const char c : id->text) {
        if (c == '"' || c == '\\' || static_cast<unsigned char>(c) < 0x20) return false;
    }
    scenario.id = id->text;

    std::uint64_t slot_value = 0;
    for (const char c : slot->text) {
        if (c < '0' || c > '9') return false;
        slot_value = slot_value * 10 + static_cast<std::uint64_t>(c - '0');
    }
    if (slot_value >= eu4::re::gfx::kSlotCount) return false;
    scenario.slot = static_cast<std::uint32_t>(slot_value);

    std::uint64_t selector_value = 0;
    if (!parse_hex(selector->text, 8, selector_value)) return false;
    scenario.selector = static_cast<std::uint32_t>(selector_value);

    if (dword == nullptr) {
        scenario.buffer_absent = true;
    } else {
        std::uint64_t dword_value = 0;
        if (!parse_hex(dword->text, 8, dword_value)) return false;
        scenario.first_dword = static_cast<std::uint32_t>(dword_value);
    }
    if (scenario.buffer_absent && scenario.selector == kSelectorReadFromBuffer) return false;
    return parse_bytes(context->text, kContextSize, scenario.context);
}

bool write_result(const std::string &path, const Scenario &scenario, const std::uint8_t *pre,
                  const std::uint8_t *post, bool returned_context, bool stored_argument,
                  bool handle_preserved, bool buffer_preserved) {
    std::ofstream out(path);
    if (!out) return false;
    out << "{\n";
    out << "  \"id\": \"" << scenario.id << "\",\n";
    out << "  \"context_size\": " << kContextSize << ",\n";
    out << "  \"pre\": \"" << hex_bytes(pre, kContextSize) << "\",\n";
    out << "  \"post\": \"" << hex_bytes(post, kContextSize) << "\",\n";
    out << "  \"returned_context\": " << (returned_context ? "true" : "false") << ",\n";
    out << "  \"stored_buffer\": \"" << (stored_argument ? "argument" : "foreign") << "\",\n";
    out << "  \"handle_preserved\": " << (handle_preserved ? "true" : "false") << ",\n";
    out << "  \"buffer_absent\": " << (scenario.buffer_absent ? "true" : "false") << ",\n";
    out << "  \"buffer_preserved\": ";
    if (scenario.buffer_absent) {
        out << "null";
    } else {
        out << (buffer_preserved ? "true" : "false");
    }
    out << "\n}\n";
    return true;
}

}  // namespace

int main(int argc, char **argv) {
    if (argc != 3) return fail("usage: function_host <scenario.json> <result.json>");

    Scenario scenario;
    if (!load_scenario(argv[1], scenario)) return fail("bad-scenario");

    std::uint8_t pre[kContextSize];
    std::memcpy(pre, scenario.context, kContextSize);
    Context ctx{};
    std::memcpy(&ctx, pre, kContextSize);

    void *guard = nullptr;
    std::size_t guard_size = 0;
    const void *buffer = nullptr;
    if (scenario.buffer_absent) {
        // `null` means the buffer contents are genuinely undeclared, not a readable zero. The
        // explicit-selector path must never read them; the pointer stays non-null so that the
        // stored-pointer role remains observable.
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

    const bool returned_context = returned == static_cast<void *>(&ctx);
    const bool stored_argument =
        stored_pointer == static_cast<std::uint64_t>(reinterpret_cast<std::uintptr_t>(buffer));

    if (!write_result(argv[2], scenario, pre, post, returned_context, stored_argument,
                      handle_preserved, buffer_preserved)) {
        return fail("result-write-failed");
    }
    return 0;
}
