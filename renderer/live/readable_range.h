// Fault guard for engine-owned pointers; not a memory-safety or ownership proof.

#ifndef EU4_LIVE_READABLE_RANGE_H
#define EU4_LIVE_READABLE_RANGE_H

#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <stddef.h>
#include <stdint.h>

// Set while the shadow records the inputs an adapter reads; see shadow_core.
inline thread_local void (*eu4_live_range_recorder)(const void *, size_t) = nullptr;

static inline bool eu4_live_range_readable(const void *ptr, size_t size) {
    if (ptr == nullptr || size == 0) return false;
    uintptr_t current = reinterpret_cast<uintptr_t>(ptr);
    const uintptr_t end = current + size;
    if (end < current) return false;
    while (current < end) {
        mach_vm_address_t address = current;
        mach_vm_size_t region = 0;
        vm_region_basic_info_data_64_t info = {};
        mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
        mach_port_t object = MACH_PORT_NULL;
        const kern_return_t status =
            mach_vm_region(mach_task_self(), &address, &region, VM_REGION_BASIC_INFO_64,
                           reinterpret_cast<vm_region_info_t>(&info), &count, &object);
        if (object != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), object);
        if (status != KERN_SUCCESS || address > current || region == 0 ||
            (info.protection & VM_PROT_READ) == 0 ||
            region > UINTPTR_MAX - static_cast<uintptr_t>(address)) {
            return false;
        }
        const uintptr_t region_end = static_cast<uintptr_t>(address + region);
        if (region_end <= current) return false;
        current = region_end < end ? region_end : end;
    }
    if (eu4_live_range_recorder != nullptr) eu4_live_range_recorder(ptr, size);
    return true;
}

// Pre-effect validation shared by both live binding adapters.
static inline bool eu4_live_binding_inputs_readable(uint32_t count,
                                                    const void *const *buffers,
                                                    const uint32_t *offsets,
                                                    const uint32_t *strides,
                                                    size_t header_size) {
    if (count == 0) return true;
    if (!eu4_live_range_readable(buffers, count * sizeof(void *))) return false;
    if ((offsets != nullptr &&
         !eu4_live_range_readable(offsets, count * sizeof(uint32_t))) ||
        (strides != nullptr &&
         !eu4_live_range_readable(strides, count * sizeof(uint32_t)))) {
        return false;
    }
    for (uint32_t i = 0; i < count; i++) {
        if (buffers[i] != nullptr && !eu4_live_range_readable(buffers[i], header_size)) {
            return false;
        }
    }
    return true;
}

#endif  // EU4_LIVE_READABLE_RANGE_H
