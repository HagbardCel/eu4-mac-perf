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

bool query_rx_prot(uintptr_t begin, vm_prot_t *out_prot) {
    mach_vm_address_t addr = static_cast<mach_vm_address_t>(begin);
    mach_vm_size_t size = 0;
    vm_region_basic_info_data_64_t info = {};
    mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t obj = MACH_PORT_NULL;
    kern_return_t kr = mach_vm_region(mach_task_self(), &addr, &size, VM_REGION_BASIC_INFO_64,
                                      reinterpret_cast<vm_region_info_t>(&info), &count, &obj);
    if (obj != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), obj);
    if (kr != KERN_SUCCESS || addr > static_cast<mach_vm_address_t>(begin) ||
        addr + size < static_cast<mach_vm_address_t>(begin) + page_bytes() ||
        (info.protection & VM_PROT_EXECUTE) == 0) {
        return false;
    }
    *out_prot = info.protection;
    return true;
}

void cleanup_relays(Eu4PatchTx *tx) {
    size_t page = page_bytes();
    for (int i = 0; i < tx->count; i++) {
        if (tx->slots[i].relay != nullptr) {
            munmap(tx->slots[i].relay, page);
            tx->slots[i].relay = nullptr;
        }
    }
    tx->count = 0;
}

}  // namespace

void eu4_patch_encode_relay(uint8_t out[14], const void *target) {
    // jmpq *(%rip) — zero GPR, XMM, or RFLAGS clobber (safe for variadic + SysV ABI).
    out[0] = 0xff;
    out[1] = 0x25;
    std::memset(out + 2, 0, 4);
    std::memcpy(out + 6, &target, sizeof target);
}

int eu4_patch_preflight(const uint8_t *base, size_t text_lo, size_t text_hi,
                        const Eu4LiveSite *sites, int count) {
    size_t page = page_bytes();
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        int len = s.length != 0 ? s.length : 5;
        if (s.length != 0 && (len < 5 || len > 11)) return i;
        if (static_cast<size_t>(s.rva) < text_lo ||
            static_cast<size_t>(s.rva) + static_cast<size_t>(len) > text_hi) {
            return i;
        }
        const uint8_t *addr = base + s.rva;
        if (s.prefix == nullptr || std::memcmp(addr, s.prefix, s.prefix_len) != 0) return i;
        uintptr_t p_end = (reinterpret_cast<uintptr_t>(addr) & ~(page - 1)) + page;
        if (reinterpret_cast<uintptr_t>(addr) + static_cast<size_t>(len) > p_end) return i;
        for (int j = 0; j < i; j++) {
            if (sites[j].rva == 0) continue;
            uintptr_t o_beg = reinterpret_cast<uintptr_t>(base + sites[j].rva);
            uintptr_t o_end = o_beg + (sites[j].length != 0 ? sites[j].length : 5);
            if (reinterpret_cast<uintptr_t>(addr) < o_end &&
                o_beg < reinterpret_cast<uintptr_t>(addr) + static_cast<size_t>(len)) {
                return i;
            }
        }
        if (s.length == 0) {
            int32_t rel = 0;
            std::memcpy(&rel, addr + 1, sizeof rel);
            if (addr[0] != 0xe8 ||
                static_cast<uint32_t>(static_cast<int64_t>(s.rva) + 5 + rel) != s.callsite_target) {
                return i;
            }
        }
    }
    return -1;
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

bool eu4_patch_install(Eu4PatchTx *tx, const uint8_t *base,
                       const Eu4LiveSite *sites, int count,
                       Eu4PatchProtectFn protect_override, void *protect_ctx) {
    if (tx == nullptr || tx->count != 0 || sites == nullptr || count < 1) return false;
    Eu4PatchProtectFn protect = protect_override ? protect_override : default_protect;
    size_t page = page_bytes();
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        if (tx->count >= EU4_PATCH_SLOT_CAP) { cleanup_relays(tx); return false; }
        Eu4PatchSlot &slot = tx->slots[tx->count++];
        slot = {};
        slot.address = base + s.rva;
        slot.length = s.length != 0 ? s.length : 5;
        uintptr_t p_beg = reinterpret_cast<uintptr_t>(slot.address) & ~(page - 1);
        if (!query_rx_prot(p_beg, &slot.saved_prot)) { cleanup_relays(tx); return false; }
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
        if (!encode_jump(slot.address, dest, s.length != 0 ? 0xe9 : 0xe8,
                         slot.length, slot.encoded)) {
            cleanup_relays(tx);
            return false;
        }
    }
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
    return true;
}
