// Native live GLSL 1.20 -> Metal Shading Language translator.
//
// This mirrors the bounded translator contract established by
// tools/shader_translate.py using static glslang and SPIRV-Cross. The original
// stage sources are never modified; glslang preprocesses and validates them,
// every later scan operates on the preprocessed text, and the derived program
// is accepted only after SPIR-V and MSL checks. Constructs outside the
// established subset are refused with a diagnostic reason.

#include "metal/shader_translate.h"

#include <glslang/Public/ResourceLimits.h>
#include <glslang/Public/ShaderLang.h>
#include <glslang/SPIRV/GlslangToSpv.h>
#include <spirv_cross/spirv_msl.hpp>

#include <algorithm>
#include <array>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <map>
#include <memory>
#include <regex>
#include <set>
#include <string>
#include <vector>

namespace {

constexpr uint32_t kMaxLocation = 30;
constexpr uint32_t kMaxSamplerUnit = 15;
constexpr uint32_t kUniformBinding = 30;
constexpr uint32_t kInactiveUniformBinding = 29;
constexpr uint32_t kInactiveSamplerBinding = 28;
constexpr uint32_t kUniformSlotBytes = 16;
constexpr uint32_t kMaxArrayElements = 512;
constexpr uint32_t kStageVertex = 1;
constexpr uint32_t kStageFragment = 2;

struct TranslationFailure {
    std::string message;
};

[[noreturn]] void fail(const std::string &message) {
    throw TranslationFailure{message};
}

struct StageRecord {
    enum Kind { Attribute, Varying, Sampler, Uniform } kind;
    std::string type;
    std::string name;
    uint32_t array_length = 0;
    size_t line = 0;
};

struct FunctionSpan {
    std::string name;
    uint32_t parameter_count = 0;
    size_t header_start = 0;
    size_t body_start = 0;
    size_t body_end = 0;
    bool has_body = false;
};

struct AttributeBinding {
    std::string name;
    uint32_t location = 0;
    uint32_t components = 1;
    uint32_t declared_components = 1;
    bool unbound = false;
    std::string type;
};

struct SamplerDecl {
    std::string name;
    std::string type;
    uint32_t stages = 0;
    bool mapped = false;
    uint32_t unit = 0;
};

struct UniformDecl {
    std::string name;
    std::string type;
    uint32_t components = 1;
    uint32_t array_length = 0;
    uint32_t stages = 0;
    bool candidate = false;
};

struct UniformMember {
    std::string name;
    uint32_t components = 1;
    uint32_t stages = 0;
    uint32_t offset = 0;
    uint32_t array_length = 0;
    uint32_t captured_elements = 1;
};

uint32_t type_components(const std::string &type) {
    if (type == "float") return 1;
    if (type == "vec2") return 2;
    if (type == "vec3") return 3;
    if (type == "vec4") return 4;
    return 0;
}

std::string type_name(uint32_t components) {
    switch (components) {
        case 1: return "float";
        case 2: return "vec2";
        case 3: return "vec3";
        case 4: return "vec4";
        default: return "";
    }
}

std::string trim(const std::string &text) {
    size_t start = 0, end = text.size();
    while (start < end && std::isspace(static_cast<unsigned char>(text[start]))) start++;
    while (end > start && std::isspace(static_cast<unsigned char>(text[end - 1]))) end--;
    return text.substr(start, end - start);
}

bool decode_utf8(const uint8_t *bytes, size_t size, std::string &out) {
    out.clear();
    out.reserve(size);
    size_t i = 0;
    while (i < size) {
        const uint8_t c = bytes[i++];
        uint32_t code = 0;
        int extra = 0;
        if (c < 0x80) {
            out.push_back(static_cast<char>(c));
            continue;
        } else if ((c & 0xe0) == 0xc0) {
            code = c & 0x1f;
            extra = 1;
            if (code < 2) return false;
        } else if ((c & 0xf0) == 0xe0) {
            code = c & 0x0f;
            extra = 2;
        } else if ((c & 0xf8) == 0xf0) {
            code = c & 0x07;
            extra = 3;
            if (code > 4) return false;
        } else {
            return false;
        }
        if (i + static_cast<size_t>(extra) > size) return false;
        for (int k = 0; k < extra; k++) {
            const uint8_t next = bytes[i++];
            if ((next & 0xc0) != 0x80) return false;
            code = (code << 6) | (next & 0x3f);
        }
        if ((extra == 2 && code < 0x800) ||
            (extra == 3 && code < 0x10000) || code > 0x10ffff ||
            (code >= 0xd800 && code <= 0xdfff)) {
            return false;
        }
        if (code < 0x80) {
            out.push_back(static_cast<char>(code));
        } else if (code < 0x800) {
            out.push_back(static_cast<char>(0xc0 | (code >> 6)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3f)));
        } else if (code < 0x10000) {
            out.push_back(static_cast<char>(0xe0 | (code >> 12)));
            out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3f)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3f)));
        } else {
            out.push_back(static_cast<char>(0xf0 | (code >> 18)));
            out.push_back(static_cast<char>(0x80 | ((code >> 12) & 0x3f)));
            out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3f)));
            out.push_back(static_cast<char>(0x80 | (code & 0x3f)));
        }
    }
    return true;
}

bool match_version(const std::string &line) {
    static const std::regex pattern(R"(^\s*#\s*version\s+120\s*$)");
    return std::regex_match(line, pattern);
}

bool match_extension(const std::string &line) {
    static const std::regex pattern(
        R"(^\s*#\s*extension\s+GL_ARB_shader_texture_lod\s*:\s*(?:require|enable|warn|disable)\s*$)");
    return std::regex_match(line, pattern);
}

std::vector<std::string> split_lines(const std::string &text) {
    std::vector<std::string> lines;
    std::string current;
    for (char c : text) {
        if (c == '\n') {
            lines.push_back(current);
            current.clear();
        } else {
            current.push_back(c);
        }
    }
    if (!current.empty()) lines.push_back(current);
    return lines;
}

void require_version(const std::string &code) {
    for (const std::string &line : split_lines(code)) {
        if (trim(line).empty()) continue;
        if (!match_version(line)) {
            fail("only an exact `#version 120` line is supported for translation");
        }
        return;
    }
    fail("only an exact `#version 120` line is supported for translation");
}

/* Normalize endings, remove comments and splices, and refuse external includes
 * and unadmitted extensions before compilation. */
void admit_directives(const std::string &source, const char *stage,
                      std::string &normalized) {
    std::string text;
    text.reserve(source.size());
    for (size_t i = 0; i < source.size(); i++) {
        if (source[i] == '\r') {
            if (i + 1 < source.size() && source[i + 1] == '\n') i++;
            text.push_back('\n');
        } else {
            text.push_back(source[i]);
        }
    }
    std::string spliced;
    spliced.reserve(text.size());
    for (size_t i = 0; i < text.size(); i++) {
        if (text[i] == '\\' && i + 1 < text.size() && text[i + 1] == '\n') {
            i++;
            continue;
        }
        spliced.push_back(text[i]);
    }
    // Strip comments, preserving newlines for line boundaries.
    std::string stripped;
    stripped.reserve(spliced.size());
    for (size_t i = 0; i < spliced.size();) {
        if (spliced[i] == '/' && i + 1 < spliced.size() && spliced[i + 1] == '/') {
            i += 2;
            while (i < spliced.size() && spliced[i] != '\n') i++;
        } else if (spliced[i] == '/' && i + 1 < spliced.size() &&
                   spliced[i + 1] == '*') {
            i += 2;
            stripped.push_back(' ');
            while (i + 1 < spliced.size() &&
                   !(spliced[i] == '*' && spliced[i + 1] == '/')) {
                if (spliced[i] == '\n') stripped.push_back('\n');
                i++;
            }
            if (i + 1 < spliced.size()) i += 2;
        } else {
            stripped.push_back(spliced[i++]);
        }
    }
    static const std::regex directive(R"(^\s*#\s*([A-Za-z_]\w*)\b)");
    for (const std::string &line : split_lines(stripped)) {
        std::smatch match;
        if (!std::regex_search(line, match, directive)) continue;
        const std::string name = match[1];
        if (name == "include") {
            fail(std::string("the ") + stage + " stage includes an external shader file");
        }
        if (name == "extension" && !match_extension(line)) {
            fail(std::string("the ") + stage +
                 " stage enables an extension outside the supported subset");
        }
    }
    normalized = stripped;
}

class RejectIncluder : public glslang::TShader::Includer {
public:
    IncludeResult *includeSystem(const char *, const char *, size_t) override {
        return nullptr;
    }
    IncludeResult *includeLocal(const char *, const char *, size_t) override {
        return nullptr;
    }
    void releaseInclude(IncludeResult *) override {}
};

void ensure_glslang() {
    static bool initialized = false;
    if (!initialized) {
        glslang::InitializeProcess();
        initialized = true;
    }
}

bool is_identifier_char(char c) {
    return std::isalnum(static_cast<unsigned char>(c)) || c == '_';
}

uint32_t count_parameters(const std::string &text) {
    if (trim(text).empty()) return 0;
    uint32_t count = 1;
    int depth = 0;
    for (const char c : text) {
        if (c == '(') depth++;
        else if (c == ')') depth--;
        else if (c == ',' && depth == 0) count++;
    }
    return count;
}

/* Collect top-level function definitions/declarations with the same header
 * grammar as the offline translator. */
std::vector<FunctionSpan> functions_of(const std::string &code) {
    static const std::set<std::string> keywords = {
        "if", "for", "while", "switch", "return", "else", "do",
        "discard", "break", "continue"};
    std::vector<FunctionSpan> result;
    size_t position = 0;
    while (position < code.size()) {
        // Advance to line start.
        if (position != 0 && code[position - 1] != '\n') {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        size_t p = position;
        while (p < code.size() && (code[p] == ' ' || code[p] == '\t')) p++;
        const size_t line_start = position;
        // First identifier.
        size_t a = p;
        if (a >= code.size() || !(std::isalpha(static_cast<unsigned char>(code[a])) ||
                                  code[a] == '_')) {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        while (p < code.size() && is_identifier_char(code[p])) p++;
        const std::string first = code.substr(a, p - a);
        const size_t first_end = p;
        while (p < code.size() && (code[p] == ' ' || code[p] == '\t')) p++;
        if (p == first_end || p >= code.size() ||
            !(std::isalpha(static_cast<unsigned char>(code[p])) || code[p] == '_') ||
            keywords.count(first)) {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        size_t b = p;
        while (p < code.size() && is_identifier_char(code[p])) p++;
        const std::string name = code.substr(b, p - b);
        while (p < code.size() && (code[p] == ' ' || code[p] == '\t')) p++;
        if (p >= code.size() || code[p] != '(') {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        size_t open = p;
        p++;
        while (p < code.size() && code[p] != ')' && code[p] != '(') p++;
        if (p >= code.size() || code[p] != ')') {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        size_t close = p++;
        while (p < code.size() && std::isspace(static_cast<unsigned char>(code[p]))) p++;
        if (p >= code.size() || (code[p] != '{' && code[p] != ';')) {
            size_t nl = code.find('\n', position);
            if (nl == std::string::npos) break;
            position = nl + 1;
            continue;
        }
        FunctionSpan span;
        span.name = name;
        span.parameter_count = count_parameters(
            code.substr(open + 1, close - open - 1));
        span.header_start = line_start;
        if (code[p] == '{') {
            span.body_start = p;
            int depth = 0;
            size_t q = p;
            for (; q < code.size(); q++) {
                if (code[q] == '{') depth++;
                else if (code[q] == '}') {
                    depth--;
                    if (depth == 0) break;
                }
            }
            if (q >= code.size()) fail("unbalanced function body in the shader");
            span.body_end = q;
            span.has_body = true;
        }
        (void)open;
        (void)close;
        result.push_back(span);
        // Advance past the matched construct to avoid re-scanning its lines.
        size_t next_line = code.find('\n', p);
        position = next_line == std::string::npos ? code.size() : next_line + 1;
        (void)first_end;
    }
    return result;
}

/* Top-level argument count of one call. Braced initializers are outside this
 * scanner and retain every overload conservatively. */
bool call_arity(const std::string &body, size_t open, uint32_t &count) {
    int depth = 0;
    uint32_t commas = 0;
    size_t start = open + 1;
    for (size_t i = open + 1; i < body.size(); i++) {
        const char c = body[i];
        if (c == '{' || c == '}') return false;
        if (c == '(') depth++;
        else if (c == ')') {
            if (depth == 0) {
                const bool current_empty = trim(body.substr(start, i - start)).empty();
                if (current_empty) {
                    if (commas != 0) return false;
                    count = 0;
                } else {
                    count = commas + 1;
                }
                return true;
            }
            depth--;
        } else if (c == ',' && depth == 0) {
            if (trim(body.substr(start, i - start)).empty()) return false;
            commas++;
            start = i + 1;
        }
    }
    return false;
}

/* Definition header positions reachable from `main` by arity-aware overload
 * resolution, mirroring tools/shader_translate.py. Same-arity overloads stay
 * conservative; an unmatched or unbounded call retains every overload. */
std::set<size_t> reachable_functions(const std::string &code) {
    const std::vector<FunctionSpan> functions = functions_of(code);
    std::map<std::string, std::vector<const FunctionSpan *>> definitions;
    for (const FunctionSpan &f : functions) {
        if (f.has_body) definitions[f.name].push_back(&f);
    }
    std::set<size_t> reachable;
    if (!definitions.count("main")) return reachable;
    std::vector<const FunctionSpan *> pending = definitions["main"];
    static const std::regex call_pattern(R"(\b([A-Za-z_]\w*)\s*\()");
    while (!pending.empty()) {
        const FunctionSpan *f = pending.back();
        pending.pop_back();
        if (reachable.count(f->header_start)) continue;
        reachable.insert(f->header_start);
        const std::string body =
            code.substr(f->body_start, f->body_end - f->body_start + 1);
        for (std::sregex_iterator it(body.begin(), body.end(), call_pattern),
                 end; it != end; ++it) {
            const auto found = definitions.find((*it)[1]);
            if (found == definitions.end()) continue;
            std::vector<const FunctionSpan *> chosen = found->second;
            if (chosen.size() > 1) {
                const size_t open =
                    (*it).position(0) + (*it).str(0).size() - 1;
                uint32_t arity = 0;
                if (call_arity(body, open, arity)) {
                    std::vector<const FunctionSpan *> matching;
                    for (const FunctionSpan *candidate : chosen) {
                        if (candidate->parameter_count == arity)
                            matching.push_back(candidate);
                    }
                    if (!matching.empty()) chosen = std::move(matching);
                }
            }
            for (const FunctionSpan *callee : chosen) pending.push_back(callee);
        }
    }
    return reachable;
}

/* Remove unreachable function definitions. Returns the effective text. */
std::string remove_unreachable_functions(const std::string &code) {
    const std::vector<FunctionSpan> functions = functions_of(code);
    const std::set<size_t> reachable = reachable_functions(code);
    if (reachable.empty()) return code;
    std::vector<FunctionSpan> dead;
    for (const FunctionSpan &f : functions) {
        if (f.has_body && !reachable.count(f.header_start)) dead.push_back(f);
    }
    std::sort(dead.begin(), dead.end(),
              [](const FunctionSpan &a, const FunctionSpan &b) {
                  return a.header_start > b.header_start;
              });
    std::string result = code;
    for (const FunctionSpan &f : dead) {
        if (f.body_end + 1 <= result.size() && f.header_start < f.body_end + 1) {
            result.erase(f.header_start, f.body_end + 1 - f.header_start);
        }
    }
    return result;
}

std::vector<StageRecord> scan_stage(const std::string &code, const char *stage,
                                    std::vector<size_t> &declaration_lines) {
    require_version(code);
    static const std::regex specialized(
        R"(\b(?:dFdx|dFdy|fwidth)(?:Fine|Coarse)\b)");
    static const std::regex builtin(R"(\bgl_[A-Za-z_]\w*)");
    static const std::regex sampler_pattern(
        R"(^\s*uniform\s+(sampler2D|samplerCube)\s+([A-Za-z_]\w*)\s*;\s*$)");
    static const std::regex uniform_pattern(
        R"(^\s*uniform\s+(float|vec2|vec3|vec4)\s+([A-Za-z_]\w*)\s*(?:\[\s*([0-9]+)\s*\])?\s*;\s*$)");
    static const std::regex declaration_pattern(
        R"(^\s*(attribute|varying)\s+(float|vec2|vec3|vec4)\s+([A-Za-z_]\w*)\s*;\s*$)");
    static const std::regex directive_name(R"(^\s*#\s*([A-Za-z_]\w*)\b)");
    static const std::regex interface_pattern(
        R"(^\s*(uniform|layout|flat|centroid|smooth|noperspective|sampler\w*|in|out|attribute|varying)\b)");

    std::smatch specialized_match;
    if (std::regex_search(code, specialized_match, specialized)) {
        std::string token = specialized_match[0];
        const size_t paren = token.find('(');
        if (paren != std::string::npos) token = token.substr(0, paren);
        fail(std::string("the ") + stage + " stage uses " + token +
             ", whose semantics are not established");
    }
    for (std::sregex_iterator it(code.begin(), code.end(), builtin), end;
         it != end; ++it) {
        const std::string name = (*it)[0];
        if (name != "gl_Position" && name != "gl_FragColor") {
            fail(std::string("the ") + stage + " stage uses " + name +
                 ", whose translation semantics are not established");
        }
    }
    std::vector<StageRecord> records;
    std::set<std::string> seen;
    const std::vector<std::string> lines = split_lines(code);
    declaration_lines.clear();
    for (size_t number = 0; number < lines.size(); number++) {
        const std::string &line = lines[number];
        std::smatch match;
        StageRecord record;
        bool found = false;
        if (std::regex_match(line, match, sampler_pattern)) {
            record.kind = StageRecord::Sampler;
            record.type = match[1];
            record.name = match[2];
            found = true;
        } else if (std::regex_match(line, match, uniform_pattern)) {
            record.kind = StageRecord::Uniform;
            record.type = match[1];
            record.name = match[2];
            if (match[3].matched) {
                const unsigned long value = std::strtoul(match[3].str().c_str(), nullptr, 10);
                if (value > kMaxArrayElements) {
                    fail("uniform array " + record.name + " exceeds " +
                         std::to_string(kMaxArrayElements) + " elements");
                }
                record.array_length = static_cast<uint32_t>(value);
            }
            found = true;
        } else if (std::regex_match(line, match, declaration_pattern)) {
            const std::string kind = match[1];
            record.type = match[2];
            record.name = match[3];
            record.kind = kind == "attribute" ? StageRecord::Attribute
                                              : StageRecord::Varying;
            if (kind == "attribute" && std::strcmp(stage, "vertex") != 0) {
                fail("the fragment stage declares a vertex attribute");
            }
            found = true;
        }
        if (found) {
            if (seen.count(record.name)) {
                fail(std::string("the ") + stage + " stage declares " + record.name +
                     " more than once");
            }
            seen.insert(record.name);
            record.line = number;
            records.push_back(record);
            declaration_lines.push_back(number);
            continue;
        }
        const std::string stripped = trim(line);
        if (stripped.empty()) continue;
        if (stripped[0] == '#') {
            if (match_version(stripped) || match_extension(stripped) ||
                std::regex_match(stripped, std::regex(R"(#\s*line\b.*)"))) {
                continue;
            }
            std::smatch dir;
            std::string token = stripped;
            if (std::regex_search(stripped, dir, directive_name)) token = "#" + dir[1].str();
            fail("preprocessor directive `" + token + "` is outside the supported subset");
        }
        if (std::regex_search(stripped, interface_pattern)) {
            std::string first = stripped.substr(0, stripped.find_first_of(" \t"));
            fail("`" + first + "` declarations are outside the supported subset");
        }
    }
    return records;
}

bool preprocess(EShLanguage language, const std::string &source,
                std::string &output, std::string &log) {
    ensure_glslang();
    const char *strings[1] = {source.c_str()};
    glslang::TShader shader(language);
    shader.setStrings(strings, 1);
    RejectIncluder includer;
    std::string text;
    if (!shader.preprocess(GetDefaultResources(), 120, ENoProfile, false, false,
                           EShMsgDefault, &text, includer)) {
        log = shader.getInfoLog() ? shader.getInfoLog() : "";
        return false;
    }
    output = std::move(text);
    return true;
}

bool validate_original(EShLanguage language, const std::string &source,
                       std::string &log) {
    ensure_glslang();
    const char *strings[1] = {source.c_str()};
    glslang::TShader shader(language);
    shader.setStrings(strings, 1);
    if (!shader.parse(GetDefaultResources(), 120, false, EShMsgDefault)) {
        log = shader.getInfoLog() ? shader.getInfoLog() : "";
        return false;
    }
    return true;
}

std::string expand_engine_format(const std::string &format, uint32_t index,
                                 char *reason, size_t reason_size) {
    std::string result;
    for (size_t i = 0; i < format.size(); i++) {
        if (format[i] != '%') {
            result.push_back(format[i]);
            continue;
        }
        if (i + 1 >= format.size()) {
            std::snprintf(reason, reason_size, "unsupported engine attribute format");
            return "";
        }
        const char next = format[++i];
        if (next == '%') {
            result.push_back('%');
        } else if (next == 'd') {
            result += std::to_string(index);
        } else {
            std::snprintf(reason, reason_size, "unsupported engine attribute format");
            return "";
        }
        if (result.size() >= 96) {
            std::snprintf(reason, reason_size, "engine attribute name is too long");
            return "";
        }
    }
    if (result.empty() || result.size() >= EU4_NAME_CAP) {
        std::snprintf(reason, reason_size, "engine attribute name is invalid");
        return "";
    }
    return result;
}

/* Replace all whole-word occurrences of `name` with `replacement`. */
std::string replace_word(const std::string &text, const std::string &name,
                         const std::string &replacement) {
    const std::regex pattern("\\b" + name + "\\b");
    return std::regex_replace(text, pattern, replacement);
}

bool contains_word(const std::string &text, const std::string &name) {
    const std::regex pattern("\\b" + name + "\\b");
    return std::regex_search(text, pattern);
}

bool identifier_used_outside_line(const std::string &code,
                                  const std::string &name,
                                  size_t declaration_line) {
    const std::vector<std::string> lines = split_lines(code);
    for (size_t i = 0; i < lines.size(); i++) {
        if (i == declaration_line) continue;
        if (contains_word(lines[i], name)) return true;
    }
    return false;
}

std::string unique_identifier(const std::string &code, const std::string &stem,
                              const std::set<std::string> *extra = nullptr) {
    static const std::regex identifier(R"([A-Za-z_]\w*)");
    std::set<std::string> identifiers;
    for (std::sregex_iterator it(code.begin(), code.end(), identifier), end;
         it != end; ++it) {
        identifiers.insert((*it)[0]);
    }
    if (extra != nullptr) {
        identifiers.insert(extra->begin(), extra->end());
    }
    std::string name = stem;
    while (identifiers.count(name)) name += "_";
    return name;
}

struct CompiledStage {
    std::string effective;
    std::string spirv_bytes;
    std::vector<uint32_t> spirv;
    std::string msl;
};

struct OrientationFunction {
    std::string name;
    std::vector<std::string> sampler_parameters;
    std::vector<std::string> cube_parameters;
    size_t params_start = 0;
    size_t params_end = 0;
    bool has_body = false;
    size_t body_start = 0;
    size_t body_end = 0;
};

struct OrientationSignature {
    size_t arity = 0;
    std::vector<size_t> sampler_positions;
};

struct OrientationScope {
    enum Kind { Constant, Parameter, Cube } kind = Constant;
    std::string parameters = "vec3(0.0)";
};

std::vector<std::pair<size_t, size_t>> top_level_spans(const std::string &text) {
    std::vector<std::pair<size_t, size_t>> spans;
    int depth = 0;
    size_t start = 0;
    for (size_t i = 0; i < text.size(); i++) {
        const char c = text[i];
        if (c == '(') depth++;
        else if (c == ')') depth--;
        else if (c == ',' && depth == 0) {
            spans.emplace_back(start, i);
            start = i + 1;
        }
    }
    bool any = false;
    for (char c : text) {
        if (!std::isspace(static_cast<unsigned char>(c))) { any = true; break; }
    }
    if (any) spans.emplace_back(start, text.size());
    return spans;
}

std::string sampler_parameter_name(const std::string &parameter, const char *kind) {
    static const std::regex sampler2d(R"(\bsampler2D\s+([A-Za-z_]\w*))");
    static const std::regex samplercube(R"(\bsamplerCube\s+([A-Za-z_]\w*))");
    std::smatch match;
    const std::regex &pattern = std::strcmp(kind, "sampler2D") == 0
                                    ? sampler2d : samplercube;
    if (!std::regex_search(parameter, match, pattern)) return "";
    return match[1].str();
}

bool call_argument_spans(const std::string &body, size_t open,
                         std::vector<std::pair<size_t, size_t>> &spans,
                         size_t &close) {
    spans.clear();
    int depth = 0;
    size_t start = open + 1;
    for (size_t i = start; i < body.size(); i++) {
        const char c = body[i];
        if (c == '(') depth++;
        else if (c == ')') {
            if (depth == 0) {
                bool any = false;
                for (size_t k = start; k < i; k++) {
                    if (!std::isspace(static_cast<unsigned char>(body[k]))) {
                        any = true;
                        break;
                    }
                }
                if (any) spans.emplace_back(start, i);
                close = i;
                return true;
            }
            depth--;
        } else if (c == ',' && depth == 0) {
            spans.emplace_back(start, i);
            start = i + 1;
        }
    }
    return false;
}

bool sampler_orientation(const std::string &argument,
                         const std::map<std::string, OrientationScope> &scope,
                         OrientationScope &out, std::string &error) {
    size_t start = 0, end = argument.size();
    while (start < end && std::isspace(static_cast<unsigned char>(argument[start]))) start++;
    while (end > start && std::isspace(static_cast<unsigned char>(argument[end - 1]))) end--;
    const std::string name = argument.substr(start, end - start);
    static const std::regex identifier(R"([A-Za-z_]\w*)");
    if (!std::regex_match(name, identifier)) {
        error = "a target-backed program must pass a sampler by its declared name, not " + name;
        return false;
    }
    auto found = scope.find(name);
    if (found == scope.end()) {
        error = "a target-backed program samples through a sampler that is not declared in the stage interface";
        return false;
    }
    out = found->second;
    return true;
}

std::string rewrite_sampler_orientation(
    const std::string &code, const std::set<std::string> &flipped,
    const std::set<std::string> &declared, const std::string &helper,
    const std::string &sampling_state, const std::map<std::string, uint32_t> &samplers) {
    if (flipped.empty()) return code;
    static const std::regex header(
        R"(^[ \t]*(?!(?:if|for|while|switch|return|else|do|discard|break|continue)\b)([A-Za-z_]\w*)[ \t]+([A-Za-z_]\w*)[ \t]*\(([^()]*)\)\s*([;{]))",
        std::regex_constants::ECMAScript | std::regex_constants::multiline);
    std::map<std::string, std::vector<OrientationSignature>> signatures;
    std::vector<OrientationFunction> functions;
    for (std::sregex_iterator it(code.begin(), code.end(), header), end;
         it != end; ++it) {
        const std::smatch &match = *it;
        const size_t params_start = static_cast<size_t>(match[3].first - code.begin());
        const size_t params_end = static_cast<size_t>(match[3].second - code.begin());
        const std::string params = code.substr(params_start, params_end - params_start);
        const auto pieces = top_level_spans(params);
        OrientationFunction function;
        function.name = match[2].str();
        function.params_start = params_start;
        function.params_end = params_end;
        OrientationSignature signature;
        signature.arity = pieces.size();
        for (size_t i = 0; i < pieces.size(); i++) {
            const std::string piece = params.substr(pieces[i].first,
                                                    pieces[i].second - pieces[i].first);
            const std::string sampler = sampler_parameter_name(piece, "sampler2D");
            function.sampler_parameters.push_back(sampler);
            if (!sampler.empty()) signature.sampler_positions.push_back(i);
            const std::string cube = sampler_parameter_name(piece, "samplerCube");
            if (!cube.empty()) function.cube_parameters.push_back(cube);
        }
        if (!signature.sampler_positions.empty()) {
            auto &known = signatures[function.name];
            bool duplicate = false;
            for (const OrientationSignature &entry : known) {
                if (entry.arity == signature.arity &&
                    entry.sampler_positions == signature.sampler_positions) {
                    duplicate = true;
                    break;
                }
            }
            if (!duplicate) known.push_back(signature);
        }
        const std::string delimiter = match[4].str();
        if (delimiter == "{") {
            const size_t open = static_cast<size_t>(match[4].first - code.begin());
            function.has_body = true;
            function.body_start = open;
            int depth = 0;
            for (size_t i = open; i < code.size(); i++) {
                if (code[i] == '{') depth++;
                else if (code[i] == '}') {
                    depth--;
                    if (depth == 0) {
                        function.body_end = i;
                        break;
                    }
                }
            }
            if (function.body_end == 0) {
                fail("unbalanced function body in the stage");
            }
        }
        functions.push_back(std::move(function));
    }
    std::vector<std::pair<size_t, std::string>> edits;
    static const std::set<std::string> legacy{
        "texture2DProjLod", "texture2DProj", "texture2DLod", "texture2DGrad",
        "textureCubeLod", "textureCube", "texture2D"};
    static const std::regex call_pattern(R"(\b([A-Za-z_]\w*)\s*\()");
    for (const OrientationFunction &function : functions) {
        std::map<std::string, OrientationScope> scope;
        for (const std::string &name : declared) {
            OrientationScope entry;
            entry.kind = OrientationScope::Constant;
            if (flipped.count(name) != 0) {
                entry.parameters = sampling_state + "[" + std::to_string(samplers.at(name)) + "].xyz";
            }
            scope[name] = entry;
        }
        for (const std::string &name : function.cube_parameters) {
            OrientationScope entry;
            entry.kind = OrientationScope::Cube;
            scope[name] = entry;
        }
        std::map<std::string, std::string> parameter_names;
        std::set<std::string> used_names;
        for (const std::string &name : function.sampler_parameters) {
            if (name.empty() || parameter_names.count(name) != 0) continue;
            const std::string parameter_name =
                unique_identifier(code, name + "_sampling", &used_names);
            used_names.insert(parameter_name);
            parameter_names[name] = parameter_name;
            OrientationScope entry;
            entry.kind = OrientationScope::Parameter;
            entry.parameters = parameter_name;
            scope[name] = entry;
        }
        if (function.has_body) {
            const std::string body = code.substr(function.body_start,
                                                 function.body_end - function.body_start);
            std::vector<std::pair<size_t, std::string>> body_edits;
            for (std::sregex_iterator it(body.begin(), body.end(), call_pattern), end;
                 it != end; ++it) {
                const std::smatch &call = *it;
                const std::string name = call[1].str();
                const size_t open = static_cast<size_t>(call[0].first - body.begin()) +
                                    static_cast<size_t>(call.length() - 1);
                std::vector<std::pair<size_t, size_t>> spans;
                size_t close = 0;
                if (!call_argument_spans(body, open, spans, close)) {
                    fail("unbalanced call in the stage");
                }
                std::vector<std::string> arguments;
                for (const auto &span : spans) {
                    arguments.push_back(body.substr(span.first, span.second - span.first));
                }
                auto signature_found = signatures.find(name);
                if (signature_found != signatures.end()) {
                    std::vector<OrientationSignature> candidates;
                    for (const OrientationSignature &entry : signature_found->second) {
                        if (entry.arity == arguments.size()) candidates.push_back(entry);
                    }
                    if (candidates.empty()) continue;
                    struct Match {
                        OrientationSignature signature;
                        std::vector<OrientationScope> flips;
                    };
                    std::vector<Match> matches;
                    for (const OrientationSignature &entry : candidates) {
                        Match match;
                        match.signature = entry;
                        bool ok = true;
                        for (size_t index : entry.sampler_positions) {
                            OrientationScope flip;
                            std::string error;
                            if (index >= arguments.size() ||
                                !sampler_orientation(arguments[index], scope, flip, error) ||
                                flip.kind == OrientationScope::Cube) {
                                ok = false;
                                break;
                            }
                            match.flips.push_back(flip);
                        }
                        if (ok) matches.push_back(std::move(match));
                    }
                    if (matches.size() != 1) {
                        fail("cannot establish the sampler provenance of call " + name);
                    }
                    const Match &match = matches[0];
                    for (size_t i = 0; i < match.signature.sampler_positions.size(); i++) {
                        const OrientationScope &flip = match.flips[i];
                        const size_t position =
                            spans[match.signature.sampler_positions[i]].second;
                        body_edits.emplace_back(position, ", " + flip.parameters);
                    }
                    continue;
                }
                if (legacy.count(name) == 0 || arguments.empty()) continue;
                OrientationScope orientation;
                std::string error;
                if (!sampler_orientation(arguments[0], scope, orientation, error)) {
                    fail(error);
                }
                if (orientation.kind == OrientationScope::Cube) continue;
                if (orientation.kind == OrientationScope::Constant &&
                    orientation.parameters == "vec3(0.0)") {
                    continue;
                }
                const bool first_form = name == "texture2D" &&
                                        (arguments.size() == 2 || arguments.size() == 3);
                const bool lod_form = name == "texture2DLod" && arguments.size() == 3;
                if ((!first_form && !lod_form) || arguments.size() < 2) {
                    fail(name + " is outside the supported target-backed sampling forms");
                }
                size_t coordinate_start = spans[1].first;
                size_t coordinate_end = spans[1].second;
                while (coordinate_start < coordinate_end &&
                       std::isspace(static_cast<unsigned char>(body[coordinate_start]))) {
                    coordinate_start++;
                }
                while (coordinate_end > coordinate_start &&
                       std::isspace(static_cast<unsigned char>(body[coordinate_end - 1]))) {
                    coordinate_end--;
                }
                body_edits.emplace_back(coordinate_start, helper + "(");
                body_edits.emplace_back(coordinate_end, ", " + orientation.parameters + ")");
            }
            for (const auto &edit : body_edits) {
                edits.emplace_back(function.body_start + edit.first, edit.second);
            }
        }
        const std::string params = code.substr(function.params_start,
                                               function.params_end - function.params_start);
        const auto parameter_spans = top_level_spans(params);
        for (size_t i = 0; i < parameter_spans.size() &&
                           i < function.sampler_parameters.size(); i++) {
            const std::string &parameter = function.sampler_parameters[i];
            if (parameter.empty()) continue;
            auto found = parameter_names.find(parameter);
            if (found == parameter_names.end()) continue;
            edits.emplace_back(function.params_start + parameter_spans[i].second,
                               ", vec3 " + found->second);
        }
    }
    std::sort(edits.begin(), edits.end(),
              [](const std::pair<size_t, std::string> &left,
                 const std::pair<size_t, std::string> &right) {
                  if (left.first != right.first) return left.first > right.first;
                  return left.second > right.second;
              });
    std::string result = code;
    for (const auto &edit : edits) {
        if (edit.first > result.size()) fail("orientation rewrite offset is invalid");
        result.insert(result.begin() + static_cast<long>(edit.first),
                      edit.second.begin(), edit.second.end());
    }
    return result;
}

struct RewriteOptions {
    const std::vector<StageRecord> *records = nullptr;
    const std::vector<size_t> *declaration_lines = nullptr;
    const std::map<std::string, uint32_t> *varyings = nullptr;
    const std::map<std::string, AttributeBinding> *attributes = nullptr;
    const std::set<std::string> *unused_attributes = nullptr;
    const std::map<std::string, uint32_t> *samplers = nullptr;
    const std::set<std::string> *inactive_samplers = nullptr;
    const std::map<std::string, uint32_t> *active_sampler_stages = nullptr;
    const std::map<std::string, UniformMember> *uniforms = nullptr;
    const std::set<std::string> *inactive_uniform_names = nullptr;
    const std::set<std::string> *flipped = nullptr;
    std::string uniform_block = "EU4UniformBlock";
    std::string inactive_block = "EU4InactiveUniformBlock";
    std::string fragment_output = "eu4_fragColor";
    const char *stage = "vertex";
};

std::string rewrite_stage(const std::string &code, const RewriteOptions &options) {
    const bool fragment = std::strcmp(options.stage, "fragment") == 0;
    const uint32_t stage_mask = fragment ? kStageFragment : kStageVertex;
    std::vector<std::string> lines;
    lines.push_back("#version 450");
    if (fragment) {
        lines.push_back("layout(location = 0) out vec4 " + options.fragment_output + ";");
    }
    std::string sampling_helpers;
    const bool any_flipped = options.flipped != nullptr && !options.flipped->empty();
    std::string target_uv = "eu4_target_uv";
    std::string sampling_state;
    if (any_flipped) {
        std::string combined = code + "\n#version 450";
        target_uv = unique_identifier(combined, "eu4_target_uv");
        sampling_state = unique_identifier(combined, "eu4_target_sampling");
        const std::string block = unique_identifier(combined, "EU4TargetSamplingBlock");
        // Repeat is invariant under integer translation, so -v preserves the
        // linear footprint without rounding 1-v. Nearest selects the original
        // row first, then samples its physical center after reflection.
        sampling_helpers =
            "layout(std140, binding = " + std::to_string(EU4_METAL_TARGET_SAMPLING_BINDING) +
            ") uniform " + block + " { vec4 " + sampling_state + "[16]; };\n"
            "vec2 " + target_uv + "(vec2 uv, vec3 state) {\n"
            "  float height = state.x, period = state.y;\n"
            "  if (height == 0.0) return uv;\n"
            "  if (state.z == 0.0) return vec2(uv.x, period == 1.0 ? -uv.y : 1.0 - uv.y);\n"
            "  precise float v = period == 0.0 ? clamp(uv.y, 0.0, 1.0)\n"
            "                                  : uv.y - trunc(uv.y / period) * period;\n"
            "  precise float row = floor(v * height);\n"
            "  if (period == 1.0 && row < 0.0) row += height;\n"
            "  if (period == 2.0) {\n"
            "    if (row < 0.0) row = -row - 1.0;\n"
            "    if (row >= height) row = 2.0 * height - 1.0 - row;\n"
            "  }\n"
            "  return vec2(uv.x, (height - 0.5 - clamp(row, 0.0, height - 1.0)) / height);\n"
            "}\n";
    }
    std::vector<std::string> members;
    std::vector<std::tuple<std::string, std::string, uint32_t, bool>> inactive_uniforms;
    std::vector<std::pair<std::string, std::string>> attribute_replacements;
    const std::vector<std::string> source_lines = split_lines(code);
    std::set<size_t> declared_lines;
    for (size_t line : *options.declaration_lines) declared_lines.insert(line);
    for (size_t number = 0; number < source_lines.size(); number++) {
        const std::string &line = source_lines[number];
        const StageRecord *record = nullptr;
        for (size_t r = 0; r < options.records->size(); r++) {
            if ((*options.records)[r].line == number) {
                record = &(*options.records)[r];
                break;
            }
        }
        if (record != nullptr) {
            if (record->kind == StageRecord::Sampler) {
                uint32_t binding = kInactiveSamplerBinding;
                if (!options.inactive_samplers->count(record->name)) {
                    auto found = options.samplers->find(record->name);
                    if (found == options.samplers->end()) {
                        fail("sampler " + record->name + " has no mapped unit");
                    }
                    bool active_here = true;
                    if (options.active_sampler_stages != nullptr) {
                        auto active = options.active_sampler_stages->find(record->name);
                        active_here = active != options.active_sampler_stages->end() &&
                                      (active->second & stage_mask) != 0;
                    }
                    if (active_here) binding = found->second;
                }
                lines.push_back("layout(binding = " + std::to_string(binding) +
                                ") uniform " + record->type + " " + record->name + ";");
            } else if (record->kind == StageRecord::Attribute) {
                auto found = options.attributes->find(record->name);
                if (found == options.attributes->end()) {
                    if (options.unused_attributes != nullptr &&
                        options.unused_attributes->count(record->name))
                        continue;
                    fail("attribute " + record->name + " is not linked");
                }
                const AttributeBinding &binding = found->second;
                const uint32_t declared = binding.declared_components;
                const uint32_t target = binding.components;
                if (target < declared) {
                    const std::string raw = unique_identifier(code, record->name + "_raw");
                    lines.push_back("layout(location = " + std::to_string(binding.location) +
                                    ") in " + type_name(target) + " " + raw + ";");
                    std::string replacement = "(" + record->type + "(" + raw;
                    for (uint32_t c = target; c < declared; c++) {
                        replacement += c == 3 ? ", 1.0" : ", 0.0";
                    }
                    replacement += "))";
                    attribute_replacements.push_back({record->name, replacement});
                } else {
                    lines.push_back("layout(location = " + std::to_string(binding.location) +
                                    ") in " + record->type + " " + record->name + ";");
                }
            } else if (record->kind == StageRecord::Uniform) {
                auto found = options.uniforms->find(record->name);
                if (found != options.uniforms->end()) {
                    if (found->second.stages & stage_mask) members.push_back(record->name);
                } else if (options.inactive_uniform_names->count(record->name)) {
                    inactive_uniforms.emplace_back(record->type, record->name,
                                                   record->array_length,
                                                   record->array_length != 0);
                } else {
                    fail("uniform " + record->name + " has no admitted layout");
                }
            } else {  // Varying
                auto found = options.varyings->find(record->name);
                if (found == options.varyings->end()) {
                    fail("varying " + record->name + " has no linked location");
                }
                const char *qualifier = fragment ? "in" : "out";
                lines.push_back("layout(location = " + std::to_string(found->second) +
                                ") " + qualifier + " " + record->type + " " +
                                record->name + ";");
            }
            continue;
        }
        const std::string stripped = trim(line);
        if (match_version(stripped) || match_extension(stripped) ||
            std::regex_match(stripped, std::regex(R"(#\s*line\b.*)"))) {
            continue;
        }
        lines.push_back(line);
    }
    // Uniform blocks are inserted immediately after the version line.
    std::vector<std::string> blocks;
    std::sort(members.begin(), members.end());
    if (!members.empty()) {
        std::vector<std::string> block_lines;
        block_lines.push_back("layout(std140, binding = " +
                              std::to_string(kUniformBinding) + ") uniform " +
                              options.uniform_block + " {");
        for (const std::string &name : members) {
            const UniformMember &member = options.uniforms->at(name);
            const std::string suffix = member.array_length
                ? "[" + std::to_string(member.array_length) + "]" : "";
            block_lines.push_back("    layout(offset = " +
                                  std::to_string(member.offset) + ") " +
                                  type_name(member.components) + " " + name + suffix + ";");
        }
        block_lines.push_back("};");
        for (auto &entry : block_lines) blocks.push_back(std::move(entry));
    }
    if (!inactive_uniforms.empty()) {
        std::sort(inactive_uniforms.begin(), inactive_uniforms.end());
        std::vector<std::string> block_lines;
        block_lines.push_back("layout(std140, binding = " +
                              std::to_string(kInactiveUniformBinding) + ") uniform " +
                              options.inactive_block + " {");
        for (const auto &entry : inactive_uniforms) {
            const std::string &type = std::get<0>(entry);
            const std::string &name = std::get<1>(entry);
            const uint32_t extent = std::get<2>(entry);
            const bool is_array = std::get<3>(entry);
            block_lines.push_back("    " + type + " " + name +
                                  (is_array ? "[" + std::to_string(extent) + "]" : "") +
                                  ";");
        }
        block_lines.push_back("};");
        for (auto &entry : block_lines) blocks.push_back(std::move(entry));
    }
    std::vector<std::string> output;
    output.push_back(lines[0]);
    for (auto &block : blocks) output.push_back(block);
    for (size_t i = 1; i < lines.size(); i++) output.push_back(lines[i]);
    std::string text;
    for (const std::string &line : output) {
        text += line;
        text.push_back('\n');
    }
    for (const auto &replacement : attribute_replacements) {
        text = replace_word(text, replacement.first, replacement.second);
    }
    if (fragment && contains_word(text, "dFdy")) {
        const std::string helper = unique_identifier(code, "eu4_dFdy");
        text = replace_word(text, "dFdy", helper);
        std::string helpers;
        for (const char *type : {"float", "vec2", "vec3", "vec4"}) {
            helpers += std::string(type) + " " + helper + "(" + type +
                       " x) { return -dFdy(x); }\n";
        }
        const size_t at = text.find("#version 450\n");
        if (at != std::string::npos) {
            text.insert(at + std::strlen("#version 450\n"), helpers);
        }
    }
    if (any_flipped && !sampling_helpers.empty()) {
        const size_t at = text.find("#version 450\n");
        if (at != std::string::npos) {
            text.insert(at + std::strlen("#version 450\n"), sampling_helpers);
        }
    }
    if (any_flipped) {
        std::set<std::string> declared;
        if (options.samplers != nullptr) {
            for (const auto &entry : *options.samplers) declared.insert(entry.first);
        }
        if (options.inactive_samplers != nullptr) {
            declared.insert(options.inactive_samplers->begin(),
                            options.inactive_samplers->end());
        }
        text = rewrite_sampler_orientation(text, *options.flipped, declared,
                                           target_uv, sampling_state, *options.samplers);
    }
    static const std::vector<std::pair<std::string, std::string>> legacy = {
        {"texture2DProjLod", "textureProjLod"},
        {"texture2DProj", "textureProj"},
        {"texture2DLod", "textureLod"},
        {"texture2DGrad", "textureGrad"},
        {"textureCubeLod", "textureLod"},
        {"textureCube", "texture"},
        {"texture2D", "texture"}};
    {
        static const std::regex legacy_call(
            R"(\b(?:texture2DProjLod|texture2DProj|texture2DLod|texture2DGrad|textureCubeLod|textureCube|texture2D)\b)");
        std::string rebuilt;
        size_t cursor = 0;
        while (cursor < text.size()) {
            std::smatch match;
            const std::string rest = text.substr(cursor);
            if (!std::regex_search(rest, match, legacy_call)) {
                rebuilt += rest;
                break;
            }
            rebuilt += text.substr(cursor, static_cast<size_t>(match.position()));
            const std::string token = match[0];
            for (const auto &entry : legacy) {
                if (entry.first == token) {
                    rebuilt += entry.second;
                    break;
                }
            }
            cursor += static_cast<size_t>(match.position() + match.length());
        }
        text = rebuilt;
    }
    if (fragment) {
        text = replace_word(text, "gl_FragColor", options.fragment_output);
    }
    return text;
}

void refuse_active_sampling(const std::vector<uint32_t> &spirv, const char *stage) {
    if (spirv.size() < 5) {
        fail(std::string("the generated ") + stage + " SPIR-V is malformed");
    }
    size_t index = 5;
    while (index < spirv.size()) {
        const uint32_t word = spirv[index];
        const uint32_t opcode = word & 0xffffu;
        const uint32_t count = word >> 16;
        if (count == 0 || index + count > spirv.size()) {
            fail(std::string("the generated ") + stage + " SPIR-V is malformed");
        }
        if (opcode >= 89 && opcode <= 99) {
            fail(std::string("the ") + stage +
                 " stage uses a sampling operation outside the supported subset");
        }
        if (opcode == 87 && count != 5) {
            fail(std::string("the ") + stage +
                 " stage uses implicit sampling with image operands outside the supported subset");
        }
        if (opcode == 88 && (count != 7 || spirv[index + 5] != 0x2u)) {
            fail(std::string("the ") + stage +
                 " stage uses explicit sampling outside the supported LOD-only form");
        }
        index += count;
    }
}

std::vector<uint32_t> compile_stage_spirv(const std::string &source,
                                          EShLanguage language,
                                          const char *stage,
                                          std::string &log) {
    ensure_glslang();
    const char *strings[1] = {source.c_str()};
    glslang::TShader shader(language);
    shader.setStrings(strings, 1);
    shader.setEnvInput(glslang::EShSourceGlsl, language, glslang::EShClientVulkan, 450);
    shader.setEnvClient(glslang::EShClientVulkan, glslang::EShTargetVulkan_1_0);
    shader.setEnvTarget(glslang::EShTargetSpv, glslang::EShTargetSpv_1_0);
    if (!shader.parse(GetDefaultResources(), 450, false, EShMsgDefault)) {
        log = shader.getInfoLog() ? shader.getInfoLog() : "";
        fail(std::string("the ") + stage + " stage did not parse: " + log);
    }
    glslang::TProgram program;
    program.addShader(&shader);
    if (!program.link(EShMsgDefault)) {
        log = program.getInfoLog() ? program.getInfoLog() : "";
        fail(std::string("the ") + stage + " program did not link: " + log);
    }
    std::vector<uint32_t> spirv;
    glslang::SpvOptions options;
    options.generateDebugInfo = false;
    options.stripDebugInfo = true;
    options.disableOptimizer = true;
    options.optimizeSize = false;
    glslang::GlslangToSpv(*program.getIntermediate(language), spirv, &options);
    refuse_active_sampling(spirv, stage);
    return spirv;
}

std::string spirv_to_msl(const std::vector<uint32_t> &spirv, bool vertex,
                         const std::string &entry) {
    spirv_cross::CompilerMSL compiler(spirv);
    auto options = compiler.get_msl_options();
    options.msl_version = spirv_cross::CompilerMSL::Options::make_msl_version(2, 1, 0);
    options.enable_decoration_binding = true;
    options.platform = spirv_cross::CompilerMSL::Options::macOS;
    compiler.set_msl_options(options);
    auto common = compiler.get_common_options();
    common.vertex.fixup_clipspace = vertex;
    compiler.set_common_options(common);
    compiler.rename_entry_point("main", entry,
                                vertex ? spv::ExecutionModelVertex
                                       : spv::ExecutionModelFragment);
    return compiler.compile();
}

bool msl_uses_binding(const std::string &msl, const char *kind, uint32_t binding) {
    return msl.find(std::string("[[") + kind + "(" + std::to_string(binding) + ")]]") !=
           std::string::npos;
}

struct StageSources {
    std::string vertex;
    std::string fragment;
};

struct EffectiveInputs {
    std::string vertex_preprocessed;
    std::string fragment_preprocessed;
    std::vector<StageRecord> vertex_records;
    std::vector<StageRecord> fragment_records;
    std::vector<size_t> vertex_lines;
    std::vector<size_t> fragment_lines;
    std::map<std::string, uint32_t> varyings;
    std::map<std::string, AttributeBinding> attributes;
    std::set<std::string> unused_attributes;
    std::map<std::string, uint32_t> samplers;
    std::set<std::string> inactive_samplers;
    std::map<std::string, SamplerDecl> sampler_decls;
    std::map<std::string, UniformDecl> uniform_decls;
};

UniformMember make_member(const UniformDecl &decl, uint32_t offset,
                          uint32_t stages) {
    UniformMember member;
    member.name = decl.name;
    member.components = decl.components;
    member.stages = stages;
    member.offset = offset;
    member.array_length = decl.array_length;
    member.captured_elements = decl.array_length > 0 ? decl.array_length : 1;
    return member;
}

std::map<std::string, UniformMember> build_layout(
    const std::map<std::string, UniformDecl> &decls,
    const std::set<std::string> &active_names) {
    std::map<std::string, UniformMember> layout;
    uint32_t offset = 0;
    for (const auto &entry : decls) {
        if (!active_names.count(entry.first)) continue;
        const UniformDecl &decl = entry.second;
        layout[entry.first] = make_member(decl, offset, decl.stages);
        offset += kUniformSlotBytes *
                  (decl.array_length > 0 ? decl.array_length : 1u);
    }
    return layout;
}

}  // namespace

struct Eu4TranslatedProgram {
    Eu4MetalProgram program = {};
    std::vector<char> vertex_msl;
    std::vector<char> fragment_msl;
    std::vector<Eu4MetalUniform> uniforms;
    std::set<uint32_t> unbound_attributes;
};

Eu4Status eu4_shader_translate_program(
    const uint8_t *vertex, size_t vertex_size,
    const uint8_t *fragment, size_t fragment_size,
    const Eu4ShaderAttributeInput *attributes, size_t attribute_count,
    const uint8_t *flip_v_units,
    Eu4TranslatedProgram **out, char *reason, size_t reason_size) {
    if (out == nullptr || vertex == nullptr || fragment == nullptr ||
        (attributes == nullptr && attribute_count != 0)) {
        if (reason != nullptr && reason_size > 0) {
            std::snprintf(reason, reason_size, "the shader translation inputs are incomplete");
        }
        return EU4_INVALID_INPUT;
    }
    *out = nullptr;
    try {
        std::string vertex_source, fragment_source;
        if (!decode_utf8(vertex, vertex_size, vertex_source)) {
            fail("the vertex shader is not valid UTF-8");
        }
        if (!decode_utf8(fragment, fragment_size, fragment_source)) {
            fail("the fragment shader is not valid UTF-8");
        }
        std::string vertex_normalized, fragment_normalized;
        admit_directives(vertex_source, "vertex", vertex_normalized);
        admit_directives(fragment_source, "fragment", fragment_normalized);
        require_version(vertex_normalized);
        require_version(fragment_normalized);
        std::string log;
        if (!validate_original(EShLangVertex, vertex_source, log)) {
            fail("the original vertex shader is invalid: " + trim(log));
        }
        if (!validate_original(EShLangFragment, fragment_source, log)) {
            fail("the original fragment shader is invalid: " + trim(log));
        }
        std::string vertex_pre, fragment_pre;
        if (!preprocess(EShLangVertex, vertex_source, vertex_pre, log)) {
            fail("vertex preprocessing failed: " + trim(log));
        }
        if (!preprocess(EShLangFragment, fragment_source, fragment_pre, log)) {
            fail("fragment preprocessing failed: " + trim(log));
        }
        const std::string vertex_code = remove_unreachable_functions(vertex_pre);
        const std::string fragment_code = remove_unreachable_functions(fragment_pre);

        EffectiveInputs info;
        info.vertex_preprocessed = vertex_code;
        info.fragment_preprocessed = fragment_code;
        info.vertex_records = scan_stage(vertex_code, "vertex", info.vertex_lines);
        info.fragment_records = scan_stage(fragment_code, "fragment", info.fragment_lines);

        if (fragment_code.find("gl_FragColor") == std::string::npos &&
            !std::regex_search(fragment_code, std::regex(R"(\bgl_FragColor\b)"))) {
            fail("the fragment stage does not write gl_FragColor");
        }

        // Attributes: map declared names to engine locations.
        auto declarations = [](const std::vector<StageRecord> &records,
                               StageRecord::Kind kind) {
            std::vector<const StageRecord *> out;
            for (const StageRecord &record : records) {
                if (record.kind == kind) out.push_back(&record);
            }
            return out;
        };
        const auto vertex_attributes = declarations(info.vertex_records, StageRecord::Attribute);
        struct EngineRecord {
            std::string expanded;
            uint32_t location = 0;
            uint32_t components = 0;
            bool matched = false;
        };
        std::vector<EngineRecord> engine;
        for (size_t i = 0; i < attribute_count; i++) {
            if (attributes[i].components == 0 || attributes[i].components > 4 ||
                attributes[i].location > kMaxLocation ||
                attributes[i].name[0] == '\0') {
                fail("an engine attribute record is outside the admitted domain");
            }
            char detail[128] = "";
            const std::string expanded = expand_engine_format(
                attributes[i].name, attributes[i].index, detail, sizeof detail);
            if (expanded.empty()) fail(detail[0] ? detail : "invalid engine attribute name");
            engine.push_back({expanded, attributes[i].location,
                              attributes[i].components, false});
        }
        for (const StageRecord *record : vertex_attributes) {
            AttributeBinding binding;
            binding.name = record->name;
            binding.type = record->type;
            binding.declared_components = type_components(record->type);
            int found = -1;
            for (size_t e = 0; e < engine.size(); e++) {
                if (engine[e].matched) continue;
                if (engine[e].expanded == record->name) {
                    if (found >= 0) fail("attribute " + record->name + " matches more than one engine record");
                    found = static_cast<int>(e);
                }
            }
            if (found >= 0) {
                engine[static_cast<size_t>(found)].matched = true;
                binding.location = engine[static_cast<size_t>(found)].location;
                binding.components = std::min(binding.declared_components,
                                              engine[static_cast<size_t>(found)].components);
            }
            info.attributes[record->name] = binding;
        }
        /* Fallback for engine convention names that differ from the source
         * declaration (for example in_COLOR vs in_PDX_COLOR): pair remaining
         * declared attributes with remaining engine records by location order
         * only when the counts agree, preserving the established location ABI. */
        // Find declared attributes that did not match an engine name.
        std::vector<const StageRecord *> still_missing;
        for (const StageRecord *record : vertex_attributes) {
            bool matched = false;
            for (const EngineRecord &entry : engine) {
                if (entry.expanded == record->name) matched = true;
            }
            if (!matched) still_missing.push_back(record);
        }
        if (!still_missing.empty()) {
            std::vector<size_t> free_engine;
            for (size_t e = 0; e < engine.size(); e++) {
                if (!engine[e].matched) free_engine.push_back(e);
            }
            std::vector<const StageRecord *> used_missing;
            std::vector<const StageRecord *> unused_missing;
            for (const StageRecord *record : still_missing) {
                if (identifier_used_outside_line(vertex_code, record->name,
                                                 record->line)) {
                    used_missing.push_back(record);
                } else {
                    unused_missing.push_back(record);
                }
            }
            if (!free_engine.empty() && !used_missing.empty() &&
                free_engine.size() != used_missing.size()) {
                fail("the engine attribute records do not match the shader attributes");
            }
            if (!free_engine.empty() && !used_missing.empty()) {
                std::sort(free_engine.begin(), free_engine.end(),
                          [&](size_t a, size_t b) {
                              return engine[a].location < engine[b].location;
                          });
                for (size_t i = 0; i < used_missing.size(); i++) {
                    const StageRecord *record = used_missing[i];
                    EngineRecord &entry = engine[free_engine[i]];
                    entry.matched = true;
                    AttributeBinding &binding = info.attributes[record->name];
                    binding.location = entry.location;
                    binding.components =
                        std::min(binding.declared_components, entry.components);
                }
            } else if (!used_missing.empty()) {
                /* The engine binds no location for these declared inputs. The
                 * original GL linker leaves their arrays disabled at free
                 * locations, so they read the default generic value. Retain
                 * them as ordinary stage inputs at bounded free locations;
                 * the live draw seam supplies the canonical constant value. */
                std::set<uint32_t> used_locations;
                for (const auto &entry : info.attributes) {
                    if (entry.second.components != 0)
                        used_locations.insert(entry.second.location);
                }
                for (const auto &entry : engine) used_locations.insert(entry.location);
                uint32_t next = 0;
                for (const StageRecord *record : used_missing) {
                    while (next <= kMaxLocation && used_locations.count(next)) ++next;
                    if (next > kMaxLocation) {
                        fail("no free vertex attribute location remains");
                    }
                    AttributeBinding &binding = info.attributes[record->name];
                    binding.location = next;
                    binding.components = binding.declared_components;
                    binding.unbound = true;
                    used_locations.insert(next++);
                }
            }
            for (const StageRecord *record : unused_missing) {
                info.attributes.erase(record->name);
                info.unused_attributes.insert(record->name);
            }
        }
        for (auto &entry : info.attributes) {
            if (entry.second.components == 0) {
                fail("attribute " + entry.first + " has no compatible engine record");
            }
        }
        for (auto a = info.attributes.begin(); a != info.attributes.end(); ++a) {
            for (auto b = std::next(a); b != info.attributes.end(); ++b) {
                if (a->second.location == b->second.location) {
                    fail("two attributes share one location");
                }
            }
        }
        // Varyings.
        const auto vertex_varyings = declarations(info.vertex_records, StageRecord::Varying);
        const auto fragment_varyings = declarations(info.fragment_records, StageRecord::Varying);
        std::map<std::string, std::string> vertex_varying_types;
        std::map<std::string, uint32_t> varying_order;
        for (const StageRecord *record : vertex_varyings) {
            if (vertex_varying_types.count(record->name)) {
                fail("the vertex stage declares varying " + record->name + " more than once");
            }
            vertex_varying_types[record->name] = record->type;
        }
        for (const StageRecord *record : fragment_varyings) {
            auto found = vertex_varying_types.find(record->name);
            if (found == vertex_varying_types.end()) {
                fail("the fragment stage reads varying " + record->name +
                     ", which the vertex stage does not write");
            }
            if (found->second != record->type) {
                fail("varying " + record->name + " is " + found->second +
                     " in the vertex stage and " + record->type + " in the fragment stage");
            }
        }
        {
            std::set<std::string> names;
            for (const auto &entry : vertex_varying_types) names.insert(entry.first);
            if (names.size() > kMaxLocation + 1) {
                fail("more than " + std::to_string(kMaxLocation + 1) +
                     " varyings are declared");
            }
            uint32_t location = 0;
            for (const std::string &name : names) info.varyings[name] = location++;
        }

        // Samplers and their convention-mapped units.
        for (const auto *records : {&info.vertex_records, &info.fragment_records}) {
            const uint32_t mask = records == &info.vertex_records ? kStageVertex : kStageFragment;
            for (const StageRecord &record : *records) {
                if (record.kind != StageRecord::Sampler) continue;
                auto found = info.sampler_decls.find(record.name);
                if (found != info.sampler_decls.end()) {
                    if (found->second.type != record.type) {
                        fail("sampler " + record.name + " is declared with conflicting sampler types");
                    }
                    found->second.stages |= mask;
                } else {
                    SamplerDecl decl;
                    decl.name = record.name;
                    decl.type = record.type;
                    decl.stages = mask;
                    info.sampler_decls[record.name] = decl;
                }
            }
        }
        for (auto &entry : info.sampler_decls) {
            SamplerDecl &decl = entry.second;
            uint32_t unit = 0;
            bool mapped = false;
            static const std::regex tex_name(R"(^tex([0-9]+)$)");
            std::smatch match;
            if (std::regex_match(decl.name, match, tex_name)) {
                const unsigned long value = std::strtoul(match[1].str().c_str(), nullptr, 10);
                if (value <= kMaxSamplerUnit) {
                    unit = static_cast<uint32_t>(value);
                    mapped = true;
                }
            } else if (decl.name == "vertextex0") {
                unit = 15;
                mapped = true;
            }
            if (!mapped) {
                info.inactive_samplers.insert(decl.name);
                continue;
            }
            decl.unit = unit;
            decl.mapped = true;
            info.samplers[decl.name] = unit;
        }

        // Uniform declarations.
        for (const auto *records : {&info.vertex_records, &info.fragment_records}) {
            const uint32_t mask = records == &info.vertex_records ? kStageVertex : kStageFragment;
            for (const StageRecord &record : *records) {
                if (record.kind != StageRecord::Uniform) continue;
                auto found = info.uniform_decls.find(record.name);
                if (found != info.uniform_decls.end()) {
                    if (found->second.type != record.type ||
                        found->second.array_length != record.array_length) {
                        fail("uniform " + record.name +
                             " is declared inconsistently in the vertex and fragment stages");
                    }
                    found->second.stages |= mask;
                } else {
                    UniformDecl decl;
                    decl.name = record.name;
                    decl.type = record.type;
                    decl.components = type_components(record.type);
                    decl.array_length = record.array_length;
                    decl.stages = mask;
                    static const std::regex candidate_name(R"(^UNIFORM[0-5]$)");
                    decl.candidate = std::regex_match(record.name, candidate_name);
                    info.uniform_decls[record.name] = decl;
                }
            }
        }
        std::set<std::string> inactive_uniform_names;
        std::set<std::string> candidate_names;
        for (const auto &entry : info.uniform_decls) {
            if (entry.second.candidate) candidate_names.insert(entry.first);
            else inactive_uniform_names.insert(entry.first);
        }

        // Uniform active-set analysis: a candidate member is active only when
        // the compiled executable accesses it. Compile a probing stage with all
        // candidates in one block and inspect SPIRV-Cross active buffer ranges.
        auto compile_pair = [&](const std::map<std::string, UniformMember> &layout,
                                const std::set<std::string> &inactive_uniforms,
                                const std::set<std::string> &flipped_names,
                                const std::map<std::string, uint32_t> *active_sampler_stages,
                                CompiledStage &vstage, CompiledStage &fstage) {
            RewriteOptions vertex_opts;
            vertex_opts.records = &info.vertex_records;
            vertex_opts.declaration_lines = &info.vertex_lines;
            vertex_opts.varyings = &info.varyings;
            vertex_opts.attributes = &info.attributes;
            vertex_opts.unused_attributes = &info.unused_attributes;
            vertex_opts.samplers = &info.samplers;
            vertex_opts.inactive_samplers = &info.inactive_samplers;
            vertex_opts.active_sampler_stages = active_sampler_stages;
            vertex_opts.uniforms = &layout;
            vertex_opts.inactive_uniform_names = &inactive_uniforms;
            vertex_opts.flipped = &flipped_names;
            vertex_opts.uniform_block = unique_identifier(
                vertex_code + "\n" + fragment_code, "EU4UniformBlock");
            vertex_opts.inactive_block = unique_identifier(
                vertex_code + "\n" + fragment_code + vertex_opts.uniform_block,
                "EU4InactiveUniformBlock");
            vertex_opts.fragment_output = unique_identifier(fragment_code, "eu4_fragColor");
            vertex_opts.stage = "vertex";
            RewriteOptions fragment_opts = vertex_opts;
            fragment_opts.records = &info.fragment_records;
            fragment_opts.declaration_lines = &info.fragment_lines;
            fragment_opts.stage = "fragment";
            vstage.effective = rewrite_stage(vertex_code, vertex_opts);
            fstage.effective = rewrite_stage(fragment_code, fragment_opts);
            std::string log;
            vstage.spirv = compile_stage_spirv(vstage.effective, EShLangVertex,
                                               "vertex", log);
            fstage.spirv = compile_stage_spirv(fstage.effective, EShLangFragment,
                                               "fragment", log);
        };

        // Probe candidate layout with all candidates sorted by name.
        std::map<std::string, UniformMember> probe_layout =
            build_layout(info.uniform_decls, candidate_names);
        CompiledStage probe_vertex, probe_fragment;
        std::set<std::string> no_flips;
        compile_pair(probe_layout, inactive_uniform_names, no_flips, nullptr,
                     probe_vertex, probe_fragment);
        std::set<std::string> active_candidates;
        auto collect_active = [&](const CompiledStage &stage) {
            spirv_cross::CompilerMSL compiler(stage.spirv);
            auto resources = compiler.get_shader_resources();
            for (const auto &ubo : resources.uniform_buffers) {
                const uint32_t binding = compiler.get_decoration(
                    ubo.id, spv::DecorationBinding);
                if (binding != kUniformBinding) continue;
                const auto ranges = compiler.get_active_buffer_ranges(ubo.id);
                const auto &members = compiler.get_type(ubo.base_type_id).member_types;
                for (const auto &range : ranges) {
                    if (range.index < members.size()) {
                        active_candidates.insert(
                            compiler.get_member_name(ubo.base_type_id, range.index));
                    }
                }
            }
        };
        collect_active(probe_vertex);
        collect_active(probe_fragment);
        // Sampler activity comes from the compiled stages: an unused sampler
        // declaration (for example vertextex0 in this shader) has no active
        // GL uniform and must not occupy its convention unit.
        std::map<std::string, uint32_t> active_sampler_stages;
        auto collect_samplers = [&](const std::vector<uint32_t> &spirv,
                                    uint32_t stage) {
            spirv_cross::CompilerMSL compiler(spirv);
            const auto active = compiler.get_active_interface_variables();
            auto resources = compiler.get_shader_resources(active);
            for (const auto &image : resources.sampled_images) {
                const uint32_t binding =
                    compiler.get_decoration(image.id, spv::DecorationBinding);
                if (binding == kInactiveSamplerBinding) {
                    fail("the translated executable samples a declared sampler "
                         "without a mapped unit");
                }
                auto decl = info.sampler_decls.find(image.name);
                if (decl == info.sampler_decls.end() || !decl->second.mapped) {
                    fail("the executable consumes a sampler outside the declared "
                         "interface");
                }
                if (binding != decl->second.unit) {
                    fail("sampler " + decl->first +
                         " was assigned an unexpected binding");
                }
                active_sampler_stages[decl->first] |= stage;
            }
        };
        collect_samplers(probe_vertex.spirv, kStageVertex);
        collect_samplers(probe_fragment.spirv, kStageFragment);
        {
            std::map<uint32_t, std::string> active_unit_owners;
            for (const auto &entry : info.sampler_decls) {
                const SamplerDecl &decl = entry.second;
                if (!decl.mapped) continue;
                auto active = active_sampler_stages.find(decl.name);
                if (active == active_sampler_stages.end() || active->second == 0) {
                    continue;
                }
                auto owner = active_unit_owners.find(decl.unit);
                if (owner != active_unit_owners.end()) {
                    fail("samplers " + owner->second + " and " + decl.name +
                         " share one unit");
                }
                active_unit_owners[decl.unit] = decl.name;
            }
        }
        // Any active candidate must be named UNIFORM0..5 and mapped to its
        // engine slot; more than one active ordinary slot is still reported
        // truthfully as separate members.
        for (const std::string &name : active_candidates) {
            if (!info.uniform_decls.count(name)) {
                fail("the executable consumes a uniform outside the declared interface");
            }
        }
        std::map<std::string, UniformMember> final_layout =
            build_layout(info.uniform_decls, active_candidates);
        std::set<std::string> final_inactive = inactive_uniform_names;
        for (const std::string &name : candidate_names) {
            if (!active_candidates.count(name)) final_inactive.insert(name);
        }
        std::set<std::string> flipped_names;
        if (flip_v_units != nullptr) {
            for (const auto &entry : active_sampler_stages) {
                if (entry.second == 0) continue;
                const uint32_t unit = info.samplers.at(entry.first);
                if (unit <= kMaxSamplerUnit && flip_v_units[unit]) {
                    flipped_names.insert(entry.first);
                }
            }
        }
        bool sampler_rewrite_matches_probe = true;
        for (const auto &entry : info.sampler_decls) {
            if (!entry.second.mapped) continue;
            auto active = active_sampler_stages.find(entry.first);
            const uint32_t stages =
                active == active_sampler_stages.end() ? 0u : active->second;
            if (stages != entry.second.stages) {
                sampler_rewrite_matches_probe = false;
                break;
            }
        }
        CompiledStage final_vertex, final_fragment;
        const bool probing_was_final =
            active_candidates == candidate_names && flipped_names.empty() &&
            sampler_rewrite_matches_probe;
        if (probing_was_final) {
            final_vertex = probe_vertex;
            final_fragment = probe_fragment;
        } else {
            compile_pair(final_layout, final_inactive, flipped_names,
                         &active_sampler_stages, final_vertex, final_fragment);
        }
        const std::string vertex_entry = "vertex_main";
        const std::string fragment_entry = "fragment_main";
        final_vertex.msl = spirv_to_msl(final_vertex.spirv, true, vertex_entry);
        final_fragment.msl = spirv_to_msl(final_fragment.spirv, false, fragment_entry);
        if (msl_uses_binding(final_vertex.msl, "buffer", kInactiveUniformBinding) ||
            msl_uses_binding(final_fragment.msl, "buffer", kInactiveUniformBinding)) {
            fail("the translated executable consumes a declared uniform that was not active");
        }
        if (msl_uses_binding(final_vertex.msl, "texture", kInactiveSamplerBinding) ||
            msl_uses_binding(final_fragment.msl, "texture", kInactiveSamplerBinding)) {
            fail("the translated executable samples a declared sampler without a mapped unit");
        }

        auto translated = std::make_unique<Eu4TranslatedProgram>();
        translated->vertex_msl.assign(final_vertex.msl.begin(), final_vertex.msl.end());
        translated->vertex_msl.push_back('\0');
        translated->fragment_msl.assign(final_fragment.msl.begin(), final_fragment.msl.end());
        translated->fragment_msl.push_back('\0');
        Eu4MetalProgram &program = translated->program;
        program.vertex.data = reinterpret_cast<const uint8_t *>(translated->vertex_msl.data());
        program.vertex.size = translated->vertex_msl.size() - 1;
        program.fragment.data = reinterpret_cast<const uint8_t *>(translated->fragment_msl.data());
        program.fragment.size = translated->fragment_msl.size() - 1;
        std::snprintf(program.vertex_entry, sizeof program.vertex_entry, "%s", vertex_entry.c_str());
        std::snprintf(program.fragment_entry, sizeof program.fragment_entry, "%s", fragment_entry.c_str());
        // Stage identities are the original source digests computed by the caller;
        // fill them with the stage bytes hashed by the adapter's caller below.
        program.constants_binding = EU4_METAL_NO_BINDING;
        program.constants_consumed = 0;
        program.uniform_binding = EU4_METAL_NO_BINDING;
        for (const auto &entry : info.attributes) {
            const AttributeBinding &binding = entry.second;
            Eu4MetalAttribute &target = program.attributes[binding.location];
            std::snprintf(target.name, sizeof target.name, "%s", binding.name.c_str());
            target.components = static_cast<uint8_t>(binding.components);
            if (binding.unbound) translated->unbound_attributes.insert(binding.location);
        }
        for (const auto &entry : active_sampler_stages) {
            if (entry.second == 0) continue;
            const SamplerDecl &decl = info.sampler_decls.at(entry.first);
            if (!decl.mapped || decl.unit > kMaxSamplerUnit) continue;
            Eu4MetalSampler &sampler = program.samplers[decl.unit];
            if (sampler.name[0] != '\0') {
                fail("samplers " + std::string(sampler.name) + " and " + decl.name +
                     " share one unit");
            }
            std::snprintf(sampler.name, sizeof sampler.name, "%s", decl.name.c_str());
            uint32_t stages = 0;
            if (msl_uses_binding(final_vertex.msl, "texture", decl.unit) &&
                msl_uses_binding(final_vertex.msl, "sampler", decl.unit)) {
                stages |= kStageVertex;
            }
            if (msl_uses_binding(final_fragment.msl, "texture", decl.unit) &&
                msl_uses_binding(final_fragment.msl, "sampler", decl.unit)) {
                stages |= kStageFragment;
            }
            if (stages != entry.second) {
                fail("a declared sampler is not consumed by the compiled interface");
            }
            sampler.stages = stages;
            sampler.cube = decl.type == "samplerCube";
            sampler.flip_v = flipped_names.count(decl.name) != 0;
        }
        if (!final_layout.empty()) {
            program.uniform_binding = kUniformBinding;
            for (const auto &entry : final_layout) {
                UniformMember member = entry.second;
                bool vertex_used = msl_uses_binding(final_vertex.msl, "buffer", kUniformBinding);
                bool fragment_used = msl_uses_binding(final_fragment.msl, "buffer", kUniformBinding);
                member.stages = (vertex_used ? kStageVertex : 0u) |
                                (fragment_used ? kStageFragment : 0u);
                if (member.stages == 0) continue;
                Eu4MetalUniform out_member = {};
                std::snprintf(out_member.name, sizeof out_member.name, "%s", member.name.c_str());
                out_member.components = member.components;
                out_member.stages = member.stages;
                out_member.offset = member.offset;
                out_member.array_length = member.array_length;
                out_member.captured_elements = member.captured_elements;
                translated->uniforms.push_back(out_member);
            }
            if (translated->uniforms.empty()) {
                program.uniform_binding = EU4_METAL_NO_BINDING;
                program.uniforms = nullptr;
                program.uniform_count = 0;
            } else {
                program.uniforms = translated->uniforms.data();
                program.uniform_count = translated->uniforms.size();
            }
        }
        *out = translated.release();
        return EU4_OK;
    } catch (const TranslationFailure &error) {
        if (reason != nullptr && reason_size > 0) {
            std::snprintf(reason, reason_size, "%s", error.message.c_str());
        }
        return EU4_UNSUPPORTED;
    } catch (const std::exception &error) {
        if (reason != nullptr && reason_size > 0) {
            std::snprintf(reason, reason_size, "shader translation failed: %s", error.what());
        }
        return EU4_EXECUTION_ERROR;
    }
}

bool eu4_translated_program_attribute_unbound(
    const Eu4TranslatedProgram *program, uint32_t location) {
    return program != nullptr && program->unbound_attributes.count(location) != 0;
}

const Eu4MetalProgram *eu4_translated_program(const Eu4TranslatedProgram *program) {
    return program != nullptr ? &program->program : nullptr;
}

void eu4_translated_program_set_identity(Eu4TranslatedProgram *program,
                                         const char *vertex_identity,
                                         const char *fragment_identity) {
    if (program == nullptr) return;
    std::snprintf(program->program.vertex_identity,
                  sizeof program->program.vertex_identity, "%s",
                  vertex_identity ? vertex_identity : "");
    std::snprintf(program->program.fragment_identity,
                  sizeof program->program.fragment_identity, "%s",
                  fragment_identity ? fragment_identity : "");
}

void eu4_translated_program_free(Eu4TranslatedProgram *program) {
    delete program;
}
