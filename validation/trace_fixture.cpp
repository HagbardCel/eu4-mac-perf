// Inserted fixture for the native LLDB observer control: patches the host's
// stub entry with the maintained transactional patcher and exports the
// replacement the observer resolves.

#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>

#include <dlfcn.h>

#include "live/live_patch.h"

extern "C" {
__attribute__((visibility("default"))) char eu4_gl_live_installed[8192];
}

extern "C" [[noreturn]] __attribute__((noinline, visibility("default")))
void eu4_gl_live_refuse_domain(const char *site, const char *reason) {
    using Observer = void (*)(const char *, const char *);
    auto observe = reinterpret_cast<Observer>(dlsym(RTLD_DEFAULT, "eu4_gl_capture_refused"));
    if (observe) observe(site, reason);
    std::_Exit(4);
}

extern "C" __attribute__((visibility("default"))) void *
eu4_trace_fixture_replacement(void *handle, const void *description) {
    if (const char *refusal = std::getenv("EU4_TRACE_FIXTURE_REFUSE")) {
        if (std::strcmp(refusal, "capture") == 0) std::raise(SIGSTOP);
        eu4_gl_live_refuse_domain("fixture", "native fixture domain");
    }
    (void)handle;
    auto *object = static_cast<std::uint8_t *>(::operator new(0x4C, std::nothrow));
    if (object == nullptr) return nullptr;
    std::memset(object, 0, 0x4C);
    std::memcpy(object + 0x24, description, 0x28);
    return object;
}

namespace {

constexpr uint8_t kStubPrologue[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};

}  // namespace

__attribute__((constructor)) static void eu4_trace_fixture_install(void) {
    const char *active = std::getenv("EU4_TRACE_FIXTURE_ACTIVE");
    if (active == nullptr || std::strcmp(active, "1") != 0) return;
    void *entry = nullptr;
    {
        Dl_info info = {};
        if (dladdr(reinterpret_cast<const void *>(&eu4_trace_fixture_install), &info) == 0) {
            std::_Exit(8);
        }
        entry = dlsym(RTLD_DEFAULT, "eu4_trace_fixture_entry");
    }
    if (entry == nullptr) std::_Exit(5);
    // The patcher addresses sites as base + rva and reserves rva 0, so the
    // stub is described at a fixed offset from an adjusted base.
    constexpr uint32_t kStubRva = 0x1000;
    const auto *base = static_cast<const uint8_t *>(entry) - kStubRva;
    const Eu4LiveSite site = {
        kStubRva, "eu4_trace_fixture_entry",
        static_cast<uint8_t>(sizeof kStubPrologue), kStubPrologue, 0,
        "replacement", "replacement",
        reinterpret_cast<void (*)(void)>(eu4_trace_fixture_replacement)};
    static Eu4PatchTx tx;
    int failed = -1;
    if (!eu4_patch_install(&tx, base, kStubRva, kStubRva + 16, &site, 1,
                           nullptr, nullptr, &failed)) {
        const auto *bytes = static_cast<const uint8_t *>(entry);
        std::fprintf(stderr, "fixture: patch failed site=%d slots=%d entry=%p bytes=",
                     failed, tx.count, entry);
        for (int i = 0; i < 8; ++i) std::fprintf(stderr, "%02x", bytes[i]);
        std::fprintf(stderr, "\n");
        std::_Exit(failed == 0 ? 6 : 7);
    }
    Dl_info executable = {};
    if (!dladdr(entry, &executable)) std::_Exit(8);
    const auto rva = reinterpret_cast<uintptr_t>(entry) -
                     reinterpret_cast<uintptr_t>(executable.dli_fbase);
    std::snprintf(eu4_gl_live_installed, sizeof eu4_gl_live_installed,
                  "fixture %08x _GfxFixture\n", static_cast<unsigned>(rva));
}
