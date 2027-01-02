// Installs the registered G hooks and reports what was committed. Observation
// trust rests on this file, so a candidate may not change it. With the pinned
// executable digest, install a selected entry or the entire registration table.

#include "live/gl_live_runtime.h"
#include "live/gl_shadow_sites.h"
#include "live/live_patch.h"
#include "process_identity.h"

#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>

// Single source of truth for registered G sites and the Mach-O selector index.
// Optional rows are live only when their body is exported.
#define EU4_GL_SITE_NAME(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    #sel " " #fn " " #entry "\n"
#define EU4_GL_OPTIONAL_NAME(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, args, spans) \
    #sel " " #fn " " #entry "\n"
__attribute__((used, section("__TEXT,__eu4_gl_sites")))
static const char eu4_gl_live_site_index[] =
    EU4_GL_LIVE_SITES(EU4_GL_SITE_NAME) EU4_GL_OPTIONAL_SITES(EU4_GL_OPTIONAL_NAME);
#undef EU4_GL_OPTIONAL_NAME
#undef EU4_GL_SITE_NAME

#define EU4_GL_SHADOW_SITE_NAME(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    #sel " " #sfn " " #entry " " #hook " " sym "\n"
#define EU4_GL_SHADOW_OPTIONAL_NAME(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, args, spans) \
    #sel " " #sfn " " #entry " " #hook " " sym "\n"
#define EU4_GL_SHADOW_UNCERTAIN_NAME(sel, id, entry, hook, sym, pro, sfn) \
    #sel " " #sfn " " #entry " " #hook " " sym "\n"
__attribute__((used, section("__TEXT,__eu4_gl_shadow")))
static const char eu4_gl_shadow_site_index[] =
    EU4_GL_LIVE_SITES(EU4_GL_SHADOW_SITE_NAME)
    EU4_GL_OPTIONAL_SITES(EU4_GL_SHADOW_OPTIONAL_NAME)
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_SHADOW_UNCERTAIN_NAME);
#undef EU4_GL_SHADOW_UNCERTAIN_NAME
#undef EU4_GL_SHADOW_OPTIONAL_NAME
#undef EU4_GL_SHADOW_SITE_NAME

struct GlLiveRegistration {
    const char *selector;
    uint32_t entry_rva;
    uint32_t hook_rva;
    const char *symbol;
    uint8_t length;
    uint8_t shadow_length;
    const uint8_t *prefix;
    const uint8_t *shadow_prefix;
    void (*wrapper)(void);
    void (*shadow_wrapper)(void);
    const char *shadow_symbol;
    const char *optional_body;  // resolved at install; null for other rows
};
#define EU4_GL_REGISTRATION_ROW(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    {#sel, entry, hook, sym, static_cast<uint8_t>(sizeof pro), \
     static_cast<uint8_t>(sizeof spro), pro, spro, \
     reinterpret_cast<void (*)(void)>(fn), reinterpret_cast<void (*)(void)>(sfn), #sfn, nullptr},
#define EU4_GL_OPTIONAL_REGISTRATION_ROW(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, args, spans) \
    {#sel, entry, hook, sym, static_cast<uint8_t>(sizeof pro), \
     static_cast<uint8_t>(sizeof spro), pro, spro, \
     nullptr, reinterpret_cast<void (*)(void)>(sfn), #sfn, #fn},
#define EU4_GL_UNCERTAIN_REGISTRATION_ROW(sel, id, entry, hook, sym, pro, sfn) \
    {#sel, entry, hook, sym, 0, static_cast<uint8_t>(sizeof pro), nullptr, pro, \
     nullptr, reinterpret_cast<void (*)(void)>(sfn), #sfn, nullptr},
static const GlLiveRegistration kRegistrations[] = {
    EU4_GL_LIVE_SITES(EU4_GL_REGISTRATION_ROW)
    EU4_GL_OPTIONAL_SITES(EU4_GL_OPTIONAL_REGISTRATION_ROW)
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_UNCERTAIN_REGISTRATION_ROW)
};
#undef EU4_GL_UNCERTAIN_REGISTRATION_ROW
#undef EU4_GL_OPTIONAL_REGISTRATION_ROW
#undef EU4_GL_REGISTRATION_ROW
constexpr size_t kRegistrationCount = sizeof kRegistrations / sizeof kRegistrations[0];
static_assert(kRegistrationCount == static_cast<size_t>(kEu4GlShadowSiteCount),
              "registration inventory disagrees with the authoritative rows");

extern "C" __attribute__((visibility("default")))
int eu4_gl_live_shadow_site_count(void) {
    return static_cast<int>(kRegistrationCount);
}

extern "C" __attribute__((visibility("default")))
int eu4_gl_live_shadow_describe(int index, const char **selector,
                                const uint8_t **prefix, size_t *length,
                                uint32_t *entry_rva, uint32_t *hook_rva) {
    if (index < 0 || static_cast<size_t>(index) >= kRegistrationCount) return 0;
    const GlLiveRegistration &registration = kRegistrations[index];
    if (selector) *selector = registration.selector;
    if (prefix) *prefix = registration.shadow_prefix;
    if (length) *length = registration.shadow_length;
    if (entry_rva) *entry_rva = registration.entry_rva;
    if (hook_rva) *hook_rva = registration.hook_rva;
    return 1;
}

extern "C" __attribute__((visibility("default")))
bool eu4_gl_live_shadow_prefixes_supported(void) {
    bool ok = true;
    for (const auto &registration : kRegistrations)
        ok = ok && eu4_patch_shadow_prefix_supported(registration.shadow_prefix,
                                                     registration.shadow_length);
    return ok;
}

// Bounded newline-delimited committed slot identities, read by trusted observers.
extern "C" {
__attribute__((visibility("default"))) char eu4_gl_live_installed[8192];
__attribute__((visibility("default"))) char eu4_gl_live_shadow_installed[8192];
}

extern "C" void eu4_gl_shadow_install_complete(const Eu4PatchTx *tx,
                                               const Eu4LiveSite *sites,
                                               int count, uint8_t *image_base);

[[noreturn]] static void refuse(const char *reason) {
    std::fprintf(stderr, "eu4_gl_live: %s\n", reason);
    std::_Exit(3);
}

__attribute__((constructor)) static void eu4_gl_live_install(void) {
    const char *pinned = std::getenv("EU4_GL_LIVE_EXECUTABLE_SHA256");
    if (pinned == nullptr) return;
    Eu4ProcessIdentity identity = {};
    const char *reason = nullptr;
    if (!eu4_collect_process_identity(
            reinterpret_cast<const void *>(&eu4_gl_live_install), &identity,
            &reason) ||
        !identity.image_matched) {
        refuse(reason != nullptr ? reason : "process identity unavailable");
    }
    if (std::strcmp(identity.executable_sha256, pinned) != 0) {
        refuse("executable identity is not the admitted original");
    }
    auto *image_base = reinterpret_cast<std::uint8_t *>(identity.image_base);
    static Eu4GlLiveIndexState g_live_index_state;
    g_live_index_state.count = reinterpret_cast<std::int32_t *>(image_base + kRvaGlIbCount);
    g_live_index_state.top = reinterpret_cast<std::uint32_t *>(image_base + kRvaGlIbCacheTop);
    g_live_index_state.cache = reinterpret_cast<void **>(image_base + kRvaGlIbCache);
    g_live_index_state.capacity = 128;
    eu4_gl_live_index_state = &g_live_index_state;
    eu4_gl_live_vertex_count =
        reinterpret_cast<std::int32_t *>(image_base + kRvaGlVbCount);
    eu4_gl_live_master_slot = reinterpret_cast<void **>(image_base + kRvaGlMasterSlot);
    uint64_t text_lo = 0, text_hi = 0;
    if (!eu4_text_range(identity.image_base, &text_lo, &text_hi, nullptr)) {
        refuse("the admitted executable has no patchable __text extent");
    }
    const char *selection = std::getenv("EU4_GL_LIVE_SITE");
    if (selection == nullptr) selection = "depth_state";
    const bool shadow = std::getenv("EU4_GL_SHADOW") != nullptr;
    const bool all = std::strcmp(selection, "all") == 0;
    if (shadow && !all) refuse("shadow mode requires the complete gl-live site selection");
    constexpr size_t capacity = kRegistrationCount;
    static_assert(capacity <= EU4_PATCH_SLOT_CAP);
    Eu4LiveSite sites[capacity];
    const GlLiveRegistration *selected[capacity] = {};
    int count = 0;
    for (const auto &registration : kRegistrations) {
        void (*replacement)(void) = registration.wrapper;
        if (!shadow && registration.optional_body != nullptr)
            replacement = reinterpret_cast<void (*)(void)>(
                dlsym(RTLD_SELF, registration.optional_body));
        if (!shadow && replacement == nullptr) continue;
        if (!shadow && !all && std::strcmp(selection, registration.selector) != 0) continue;
        if (registration.entry_rva == 0 || registration.hook_rva == 0)
            refuse("invalid GL registration RVA");
        for (int i = 0; i < count; ++i)
            if (std::strcmp(sites[i].selector, registration.selector) == 0)
                refuse("duplicate GL registration selector");
        if (shadow) {
            if (registration.shadow_prefix == nullptr ||
                registration.shadow_length == 0)
                refuse("shadow registration has no complete hook prefix");
            sites[count] = {registration.hook_rva, registration.symbol,
                            registration.shadow_length, registration.shadow_prefix, 0,
                            "shadow", "reconstruction", registration.shadow_wrapper,
                            registration.entry_rva, 0, registration.selector};
        } else {
            sites[count] = {registration.entry_rva, registration.symbol,
                            registration.length, registration.prefix, 0,
                            "replacement", "replacement", replacement,
                            registration.entry_rva, 0, registration.selector};
        }
        selected[count++] = &registration;
    }
    if (!count) refuse("unknown EU4_GL_LIVE_SITE selection");
    static Eu4PatchTx tx;
    int failed = -1;
    auto *base = reinterpret_cast<const uint8_t *>(identity.image_base);
    if (!eu4_patch_install(&tx, base, static_cast<size_t>(text_lo), static_cast<size_t>(text_hi),
                           sites, count, nullptr, nullptr, &failed)) {
        if (failed >= 0 && failed < count) {
            std::fprintf(stderr, "eu4_gl_live: patch refused %s @ 0x%x\n",
                         sites[failed].symbol, sites[failed].rva);
        }
        refuse("GL patch transaction failed");
    }
    char record[sizeof eu4_gl_live_installed];
    size_t used = 0;
    bool committed = tx.count == count;
    for (int i = 0; committed && i < count; ++i) {
        const auto &slot = tx.slots[i];
        const auto &site = sites[i];
        committed = slot.live && slot.address == base + site.rva && slot.length == site.length;
        const uint32_t identity_rva = shadow ? site.entry_rva : site.rva;
        int n = std::snprintf(record + used, sizeof record - used, "%s %08x %s\n",
                              site.selector, identity_rva, site.symbol);
        if (n < 0 || static_cast<size_t>(n) >= sizeof record - used) committed = false;
        else used += static_cast<size_t>(n);
    }
    if (!committed) {
        eu4_patch_restore(&tx);
        refuse("GL committed slots disagree with the selection");
    }
    std::memcpy(eu4_gl_live_installed, record, used + 1);
    if (shadow) {
        char hook_record[sizeof eu4_gl_live_shadow_installed];
        size_t hook_used = 0;
        bool hook_committed = true;
        for (int i = 0; hook_committed && i < count; ++i) {
            const auto &site = sites[i];
            const char *shadow_symbol = selected[i]->shadow_symbol;
            int n = std::snprintf(hook_record + hook_used, sizeof hook_record - hook_used,
                                  "%s %s %08x %08x %s\n", site.selector,
                                  shadow_symbol != nullptr ? shadow_symbol : "",
                                  site.entry_rva, site.rva, site.symbol);
            if (shadow_symbol == nullptr || n < 0 ||
                static_cast<size_t>(n) >= sizeof hook_record - hook_used)
                hook_committed = false;
            else hook_used += static_cast<size_t>(n);
        }
        if (!hook_committed) {
            eu4_patch_restore(&tx);
            refuse("shadow hook record exceeds its bound");
        }
        std::memcpy(eu4_gl_live_shadow_installed, hook_record, hook_used + 1);
        eu4_gl_shadow_install_complete(&tx, sites, count, const_cast<uint8_t *>(base));
    }
}
