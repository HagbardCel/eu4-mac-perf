#ifndef EU4_LIVE_PATCH_H
#define EU4_LIVE_PATCH_H

/* Reusable transactional x86-64/Mach-O patch engine (preflight -> prepare ->
 * commit -> restore) decoupled from EU4 initialization and reporting. */

#include <mach/mach.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define EU4_PATCH_SLOT_CAP 64

typedef struct {
    uint32_t rva;
    const char *symbol;
    uint8_t length;
    uint8_t prefix_len;
    const uint8_t *prefix;
    uint32_t callsite_target;
    const char *kind;
    const char *disposition;
    void (*wrapper)(void);
} Eu4LiveSite;

typedef struct {
    const void *address;
    int length;
    uint8_t saved[11];
    uint8_t encoded[11];
    void *relay;
    vm_prot_t saved_prot;
    bool live;
} Eu4PatchSlot;

typedef bool (*Eu4PatchProtectFn)(uintptr_t page_begin, vm_prot_t prot, void *ctx);

typedef struct {
    Eu4PatchSlot slots[EU4_PATCH_SLOT_CAP];
    int count;
} Eu4PatchTx;

void eu4_patch_encode_relay(uint8_t out[14], const void *target);
int eu4_patch_preflight(const uint8_t *base, size_t text_lo, size_t text_hi,
                        const Eu4LiveSite *sites, int count);
void eu4_patch_restore(Eu4PatchTx *tx);
bool eu4_patch_install(Eu4PatchTx *tx, const uint8_t *base,
                       const Eu4LiveSite *sites, int count,
                       Eu4PatchProtectFn protect_override, void *protect_ctx);

#ifdef __cplusplus
}
#endif

#endif
