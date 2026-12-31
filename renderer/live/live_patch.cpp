#include "live_patch.h"

#include <libkern/OSCacheControl.h>
#include <mach/mach_vm.h>
#include <sys/mman.h>
#include <unistd.h>

#include <climits>
#include <cstdlib>
#include <cstring>

namespace {

size_t page_bytes() {
    long v = sysconf(_SC_PAGESIZE);
    return v > 0 ? static_cast<size_t>(v) : 4096u;
}

bool rel32_fits(const void *site, const void *dest) {
    int64_t rel = static_cast<int64_t>(reinterpret_cast<intptr_t>(dest)) -
                  (static_cast<int64_t>(reinterpret_cast<intptr_t>(site)) + 5);
    return rel >= INT32_MIN && rel <= INT32_MAX;
}

void *allocate_near(const void *site) {
    static constexpr int64_t kOffsets[] = {0x01000000, -0x01000000, 0x04000000,
                                           -0x04000000, 0x10000000, -0x10000000,
                                           0x40000000, -0x40000000};
    size_t page = page_bytes();
    for (int64_t off : kOffsets) {
        int64_t cand = static_cast<int64_t>(reinterpret_cast<intptr_t>(site)) + off;
        if (cand <= 0) continue;
        void *hint = reinterpret_cast<void *>(cand & ~static_cast<int64_t>(page - 1));
        void *map = mmap(hint, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (map != MAP_FAILED && rel32_fits(site, map)) return map;
        if (map != MAP_FAILED) munmap(map, page);
    }
    return nullptr;
}

bool encode_jump(const void *site, const void *dest, uint8_t opcode, int length, uint8_t *out) {
    if (!rel32_fits(site, dest) || length < 5 || length > 11) return false;
    int32_t rel = static_cast<int32_t>(
        static_cast<int64_t>(reinterpret_cast<intptr_t>(dest)) -
        (static_cast<int64_t>(reinterpret_cast<intptr_t>(site)) + 5));
    out[0] = opcode;
    std::memcpy(out + 1, &rel, sizeof rel);
    for (int i = 5; i < length; i++) out[i] = 0x90;
    return true;
}

#if defined(__x86_64__)
constexpr vm_prot_t kPatchWriteProt =
    VM_PROT_READ | VM_PROT_WRITE | VM_PROT_EXECUTE | VM_PROT_COPY;
#else
constexpr vm_prot_t kPatchWriteProt = VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY;
#endif

bool default_protect(uintptr_t begin, vm_prot_t prot, void *) {
    return mach_vm_protect(mach_task_self(), static_cast<mach_vm_address_t>(begin),
                           static_cast<mach_vm_size_t>(page_bytes()), false, prot) == KERN_SUCCESS;
}

void cleanup_relays(Eu4PatchTx *tx) {
    size_t page = page_bytes();
    for (int i = 0; i < tx->count; i++) {
        if (tx->slots[i].relay != nullptr) {
            munmap(tx->slots[i].relay, page);
            tx->slots[i].relay = nullptr;
        }
        if (tx->slots[i].trampoline != nullptr) {
            munmap(tx->slots[i].trampoline, page);
            tx->slots[i].trampoline = nullptr;
        }
    }
    tx->count = 0;
}

bool shadow_kind(const Eu4LiveSite &site) {
    return site.kind != nullptr && std::strcmp(site.kind, "shadow") == 0;
}

/* Shadow detours relocate the overwritten prologue verbatim. Only complete,
 * position-independent instruction forms reviewed for the pinned entry
 * windows are accepted; branch, call and unsupported operand bytes are not
 * interpreted as opcodes. */
bool shadow_prefix_copyable(const uint8_t *prefix, size_t length) {
    if (prefix == nullptr || length < 1) return false;
    size_t i = 0;
    while (i < length) {
        const size_t left = length - i;
        const uint8_t op = prefix[i];
        if (op == 0x55 || op == 0x53 || op == 0x50 || op == 0x5d) {
            ++i;
            continue;
        }
        if (op == 0x41 && left >= 2 &&
            (prefix[i + 1] == 0x54 || prefix[i + 1] == 0x55 ||
             prefix[i + 1] == 0x56 || prefix[i + 1] == 0x57)) {
            i += 2;
            continue;
        }
        if (op == 0x8b && left >= 3 && prefix[i + 1] == 0x76 &&
            prefix[i + 2] == 0x04) {
            i += 3;
            continue;
        }
        if (op == 0x0f && left >= 4 && prefix[i + 1] == 0xbf &&
            prefix[i + 2] == 0x56 && prefix[i + 3] == 0x04) {
            i += 4;
            continue;
        }
        if (op == 0x48 && left >= 3) {
            if ((prefix[i + 1] == 0x89 && (prefix[i + 2] == 0xe5 ||
                                           prefix[i + 2] == 0xf7)) ||
                (prefix[i + 1] == 0x85 && (prefix[i + 2] == 0xff ||
                                           prefix[i + 2] == 0xf6))) {
                i += 3;
                continue;
            }
            if (prefix[i + 1] == 0x8b && prefix[i + 2] == 0xbf && left >= 7) {
                i += 7;
                continue;
            }
        }
        if (op == 0xf3 && left >= 4 && prefix[i + 1] == 0x0f &&
            prefix[i + 2] == 0x6f && prefix[i + 3] == 0x06) {
            i += 4;
            continue;
        }
        return false;
    }
    return i == length;
}

}  // namespace

void eu4_patch_encode_relay(uint8_t out[14], const void *target) {
    // jmpq *(%rip) — zero GPR, XMM, or RFLAGS clobber (safe for variadic + SysV ABI).
    out[0] = 0xff;
    out[1] = 0x25;
    std::memset(out + 2, 0, 4);
    std::memcpy(out + 6, &target, sizeof target);
}

bool eu4_patch_query_rx(uintptr_t begin, vm_prot_t *out_prot) {
    mach_vm_address_t addr = static_cast<mach_vm_address_t>(begin);
    mach_vm_size_t size = 0;
    vm_region_basic_info_data_64_t info = {};
    mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t obj = MACH_PORT_NULL;
    kern_return_t kr = mach_vm_region(mach_task_self(), &addr, &size, VM_REGION_BASIC_INFO_64,
                                      reinterpret_cast<vm_region_info_t>(&info), &count, &obj);
    if (obj != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), obj);
    if (kr != KERN_SUCCESS || addr > static_cast<mach_vm_address_t>(begin) ||
        addr + size < static_cast<mach_vm_address_t>(begin) + page_bytes()) {
        return false;
    }
    if (out_prot != nullptr) *out_prot = info.protection;
    return (info.protection & (VM_PROT_READ | VM_PROT_EXECUTE)) == (VM_PROT_READ | VM_PROT_EXECUTE);
}

bool eu4_patch_shadow_prefix_supported(const uint8_t *prefix, size_t length) {
    return shadow_prefix_copyable(prefix, length);
}

void *eu4_patch_original(const Eu4PatchTx *tx, uintptr_t site_address) {
    if (tx == nullptr) return nullptr;
    for (int i = 0; i < tx->count; ++i) {
        if (tx->slots[i].address == reinterpret_cast<const void *>(site_address))
            return tx->slots[i].trampoline;
    }
    return nullptr;
}

void eu4_patch_restore(Eu4PatchTx *tx) {
    if (tx == nullptr) return;
    size_t page = page_bytes();
    for (int i = tx->count - 1; i >= 0; i--) {
        if (!tx->slots[i].live) continue;
        uintptr_t begin = reinterpret_cast<uintptr_t>(tx->slots[i].address) & ~(page - 1);
        if (!default_protect(begin, kPatchWriteProt, nullptr)) std::_Exit(2);
        std::memcpy(const_cast<void *>(tx->slots[i].address), tx->slots[i].saved,
                    static_cast<size_t>(tx->slots[i].length));
        sys_icache_invalidate(const_cast<void *>(tx->slots[i].address),
                              static_cast<size_t>(tx->slots[i].length));
        tx->slots[i].live = false;
        if (!default_protect(begin, tx->slots[i].saved_prot, nullptr)) std::_Exit(2);
    }
    cleanup_relays(tx);
}

bool eu4_patch_install(Eu4PatchTx *tx, const uint8_t *base, size_t text_lo,
                       size_t text_hi, const Eu4LiveSite *sites, int count,
                       Eu4PatchProtectFn protect_override, void *protect_ctx,
                       int *failed_site_out) {
    if (failed_site_out != nullptr) *failed_site_out = -1;
    if (tx == nullptr || tx->count != 0 || base == nullptr || sites == nullptr || count < 1) {
        return false;
    }
    size_t page = page_bytes();
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        const size_t len = s.length;
        const bool is_call = s.callsite_target != 0;
        const bool is_shadow = shadow_kind(s);
        bool ok = s.wrapper != nullptr && (is_call ? len == 5 : (len >= 5 && len <= 11));
        if (s.kind != nullptr) {
            ok = ok && ((std::strcmp(s.kind, "callsite") == 0) == is_call);
        }
        ok = ok && !(is_shadow && is_call);
        ok = ok && (!is_shadow || shadow_prefix_copyable(s.prefix, len));
        ok = ok && (!is_shadow || s.entry_rva == 0 ||
             (static_cast<size_t>(s.entry_rva) >= text_lo &&
              static_cast<size_t>(s.entry_rva) < text_hi));
        ok = ok && static_cast<size_t>(s.rva) >= text_lo &&
             static_cast<size_t>(s.rva) + len <= text_hi;
        const uint8_t *addr = base + s.rva;
        uintptr_t p_end = (reinterpret_cast<uintptr_t>(addr) & ~(page - 1)) + page;
        ok = ok && (reinterpret_cast<uintptr_t>(addr) + len <= p_end);
        if (ok && is_call) {
            int32_t rel = 0;
            std::memcpy(&rel, addr + 1, sizeof rel);
            ok = addr[0] == 0xe8 &&
                 static_cast<uint32_t>(static_cast<int64_t>(s.rva) + 5 + rel) ==
                     s.callsite_target;
        } else if (ok) {
            ok = s.prefix != nullptr && std::memcmp(addr, s.prefix, len) == 0;
        }
        for (int j = 0; ok && j < i; j++) {
            if (sites[j].rva == 0) continue;
            uintptr_t o_beg = reinterpret_cast<uintptr_t>(base + sites[j].rva);
            uintptr_t o_end = o_beg + sites[j].length;
            ok = !(reinterpret_cast<uintptr_t>(addr) < o_end &&
                   o_beg < reinterpret_cast<uintptr_t>(addr) + len);
        }
        if (!ok) {
            if (failed_site_out != nullptr) *failed_site_out = i;
            return false;
        }
    }
    Eu4PatchProtectFn protect = protect_override ? protect_override : default_protect;
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        if (tx->count >= EU4_PATCH_SLOT_CAP) { cleanup_relays(tx); return false; }
        Eu4PatchSlot &slot = tx->slots[tx->count++];
        slot = {};
        slot.address = base + s.rva;
        slot.length = s.length;
        uintptr_t p_beg = reinterpret_cast<uintptr_t>(slot.address) & ~(page - 1);
        if (!eu4_patch_query_rx(p_beg, &slot.saved_prot)) { cleanup_relays(tx); return false; }
        std::memcpy(slot.saved, slot.address, static_cast<size_t>(slot.length));
        const void *dest = reinterpret_cast<const void *>(s.wrapper);
        if (!rel32_fits(slot.address, dest)) {
            slot.relay = allocate_near(slot.address);
            if (slot.relay == nullptr) { cleanup_relays(tx); return false; }
            eu4_patch_encode_relay(static_cast<uint8_t *>(slot.relay), dest);
            sys_icache_invalidate(slot.relay, 14);
            if (mprotect(slot.relay, page, PROT_READ | PROT_EXEC) != 0) {
                cleanup_relays(tx);
                return false;
            }
            dest = slot.relay;
        }
        if (shadow_kind(s)) {
            slot.trampoline = mmap(nullptr, page, PROT_READ | PROT_WRITE,
                                   MAP_PRIVATE | MAP_ANON, -1, 0);
            if (slot.trampoline == MAP_FAILED) {
                slot.trampoline = nullptr;
                cleanup_relays(tx);
                return false;
            }
            auto *copy = static_cast<uint8_t *>(slot.trampoline);
            std::memcpy(copy, slot.saved, static_cast<size_t>(slot.length));
            uint8_t jump[14];
            eu4_patch_encode_relay(jump, static_cast<const uint8_t *>(slot.address) + slot.length);
            std::memcpy(copy + slot.length, jump, sizeof jump);
            sys_icache_invalidate(copy, sizeof jump + static_cast<size_t>(slot.length));
            if (mprotect(slot.trampoline, page, PROT_READ | PROT_EXEC) != 0) {
                cleanup_relays(tx);
                return false;
            }
        }
        if (!encode_jump(slot.address, dest, s.callsite_target != 0 ? 0xe8 : 0xe9,
                         slot.length, slot.encoded)) {
            cleanup_relays(tx);
            return false;
        }
    }
    if (tx->count == 0) return false;
    for (int i = 0; i < tx->count; i++) {
        uintptr_t beg = reinterpret_cast<uintptr_t>(tx->slots[i].address) & ~(page - 1);
        bool done = false;
        for (int k = 0; k < i; k++) {
            if ((reinterpret_cast<uintptr_t>(tx->slots[k].address) & ~(page - 1)) == beg) {
                done = true;
                break;
            }
        }
        if (done) continue;
        if (!protect(beg, kPatchWriteProt, protect_ctx)) {
            eu4_patch_restore(tx);
            return false;
        }
        for (int j = i; j < tx->count; j++) {
            if ((reinterpret_cast<uintptr_t>(tx->slots[j].address) & ~(page - 1)) != beg) continue;
            std::memcpy(const_cast<void *>(tx->slots[j].address), tx->slots[j].encoded,
                        static_cast<size_t>(tx->slots[j].length));
            sys_icache_invalidate(const_cast<void *>(tx->slots[j].address),
                                  static_cast<size_t>(tx->slots[j].length));
            tx->slots[j].live = true;
        }
        if (!protect(beg, tx->slots[i].saved_prot, protect_ctx)) {
            eu4_patch_restore(tx);
            return false;
        }
    }
    // Compare the fully committed mappings. Readback establishes memory
    // publication, independently of instruction execution under Rosetta.
    for (int i = 0, j = 0; i < count; ++i) {
        if (sites[i].rva == 0) continue;
        const Eu4PatchSlot &slot = tx->slots[j++];
        const uintptr_t begin = reinterpret_cast<uintptr_t>(slot.address) & ~(page - 1);
        vm_prot_t prot = VM_PROT_NONE;
        bool published = eu4_patch_query_rx(begin, &prot) && prot == slot.saved_prot &&
                         std::memcmp(slot.address, slot.encoded, slot.length) == 0;
        if (published && slot.relay != nullptr) {
            uint8_t expected[14];
            eu4_patch_encode_relay(expected, reinterpret_cast<const void *>(sites[i].wrapper));
            published = eu4_patch_query_rx(reinterpret_cast<uintptr_t>(slot.relay), &prot) &&
                        prot == (VM_PROT_READ | VM_PROT_EXECUTE) &&
                        std::memcmp(slot.relay, expected, sizeof expected) == 0;
        }
        if (published && slot.trampoline != nullptr) {
            uint8_t expected[14];
            eu4_patch_encode_relay(expected,
                static_cast<const uint8_t *>(slot.address) + slot.length);
            published = eu4_patch_query_rx(reinterpret_cast<uintptr_t>(slot.trampoline), &prot) &&
                        prot == (VM_PROT_READ | VM_PROT_EXECUTE) &&
                        std::memcmp(slot.trampoline, slot.saved,
                                    static_cast<size_t>(slot.length)) == 0 &&
                        std::memcmp(static_cast<const uint8_t *>(slot.trampoline) + slot.length,
                                    expected, sizeof expected) == 0;
        }
        if (!published) {
            if (failed_site_out != nullptr) *failed_site_out = i;
            eu4_patch_restore(tx);
            return false;
        }
    }
    return true;
}
