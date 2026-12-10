// Minimal native host for exercising the maintained LLDB observer without EU4.
//
// The stub is defined in assembly so its entry prologue is exactly the
// maintained six-byte patch window. The inserted fixture patches it in its
// constructor and exports the replacement the observer breaks at.

#include <cstdint>
#include <cstdio>
#include <cstring>

extern "C" void *eu4_trace_fixture_entry(void *handle, const void *description);

asm(R"(
.text
.p2align 4
.globl _eu4_trace_fixture_entry
_eu4_trace_fixture_entry:
.byte 0x55, 0x48, 0x89, 0xe5, 0x41, 0x56
.byte 0x53
leaq _eu4_trace_host_object(%rip), %rax
.byte 0x5b, 0x41, 0x5e, 0x5d, 0xc3
.data
.p2align 4
_eu4_trace_host_object:
.space 0x50, 0
)");

#if defined(EU4_TRACE_HOST_RVA)
#include <mach-o/dyld.h>
#endif

int main(int argc, char **argv) {
    if (argc == 2 && std::strcmp(argv[1], "--print-rva") == 0) {
#if defined(EU4_TRACE_HOST_RVA)
        const auto base = reinterpret_cast<uintptr_t>(_dyld_get_image_header(0));
        const auto entry = reinterpret_cast<uintptr_t>(&eu4_trace_fixture_entry);
        std::printf("%llx\n", static_cast<unsigned long long>(entry - base));
        return 0;
#else
        return 2;
#endif
    }
    std::uint8_t descriptor[0x28] = {};
    descriptor[0x00] = 1;
    descriptor[0x04] = 1;
    descriptor[0x08] = 3;
    descriptor[0x0C] = 1;
    descriptor[0x24] = 5;
    auto *object = static_cast<std::uint8_t *>(
        eu4_trace_fixture_entry(reinterpret_cast<void *>(0x1234), descriptor));
    if (object == nullptr) {
        std::fprintf(stderr, "the fixture entry returned no object\n");
        return 1;
    }
    const bool copied = std::memcmp(object + 0x24, descriptor, sizeof descriptor) == 0;
    std::printf("object=%d\n", copied ? 1 : 0);
    return copied ? 0 : 1;
}
