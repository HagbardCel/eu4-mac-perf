#ifndef EU4_PROCESS_IDENTITY_H
#define EU4_PROCESS_IDENTITY_H

/* Shared native process identity, Mach-O executable base resolution, and
 * caller RVA attribution helpers used by both GL capture and exclusive Metal
 * live shims without coupling either shim's runtime semantics. */

#include <CommonCrypto/CommonDigest.h>
#include <dlfcn.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <mach/vm_prot.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sha256.h"

#define EU4_PATH_CAP 4096

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char executable[EU4_PATH_CAP];
    char executable_sha256[65];
    char library[EU4_PATH_CAP];
    char library_sha256[65];
    uint64_t image_base;
    bool image_matched;
} Eu4ProcessIdentity;

static inline int eu4_hash_file(const char *path, char hex[65]) {
    FILE *file = fopen(path, "rb");
    if (file == NULL) return 0;
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    unsigned char buffer[1 << 16];
    size_t read = 0;
    while ((read = fread(buffer, 1, sizeof(buffer), file)) > 0) {
        CC_SHA256_Update(&context, buffer, (CC_LONG)read);
    }
    int ok = !ferror(file);
    fclose(file);
    if (!ok) return 0;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(digest, &context);
    eu4_sha256_hex(digest, hex);
    return 1;
}

static inline int eu4_current_executable(char *path, size_t size) {
    char raw[EU4_PATH_CAP];
    uint32_t length = (uint32_t)sizeof(raw);
    if (_NSGetExecutablePath(raw, &length) != 0) return 0;
    char resolved[EU4_PATH_CAP];
    if (realpath(raw, resolved) == NULL) return 0;
    if (strlen(resolved) >= size) return 0;
    snprintf(path, size, "%s", resolved);
    return 1;
}

/* dyld image zero is not necessarily the main executable. */
static inline int eu4_main_image_base(const char *executable, uint64_t *base) {
    for (uint32_t i = 0; i < _dyld_image_count(); i++) {
        const char *name = _dyld_get_image_name(i);
        if (name == NULL) continue;
        char resolved[EU4_PATH_CAP];
        if (realpath(name, resolved) == NULL) continue;
        if (strcmp(resolved, executable) != 0) continue;
        const struct mach_header *header = _dyld_get_image_header(i);
        if (header == NULL) continue;
        if (header->magic == MH_MAGIC_64) {
            if (((const struct mach_header_64 *)header)->filetype != MH_EXECUTE) {
                continue;
            }
        } else if (header->magic != MH_MAGIC || header->filetype != MH_EXECUTE) {
            continue;
        }
        *base = (uint64_t)(uintptr_t)header;
        return 1;
    }
    return 0;
}

/* The `__TEXT,__text` extent, as RVAs from the loaded image base, and its
 * LC_UUID when requested. One parser owns the executable layout both live
 * shims patch against. */
static inline int eu4_text_range(uint64_t base, uint64_t *lo, uint64_t *hi,
                                 uint8_t uuid[16]) {
    const struct mach_header_64 *header =
        (const struct mach_header_64 *)(uintptr_t)base;
    if (header == NULL || header->magic != MH_MAGIC_64 ||
        header->filetype != MH_EXECUTE || header->cputype != CPU_TYPE_X86_64) {
        return 0;
    }
    int text = 0;
    const uint8_t *cursor = (const uint8_t *)(header + 1);
    const uint8_t *end = cursor + header->sizeofcmds;
    for (uint32_t i = 0; i < header->ncmds &&
                        cursor + sizeof(struct load_command) <= end; i++) {
        const struct load_command *cmd = (const struct load_command *)cursor;
        if (cmd->cmdsize < sizeof(struct load_command) || cursor + cmd->cmdsize > end)
            return 0;
        if (uuid != NULL && cmd->cmd == LC_UUID &&
            cmd->cmdsize >= sizeof(struct uuid_command)) {
            memcpy(uuid, ((const struct uuid_command *)cursor)->uuid, 16);
        } else if (cmd->cmd == LC_SEGMENT_64 &&
                   cmd->cmdsize >= sizeof(struct segment_command_64)) {
            const struct segment_command_64 *seg = (const struct segment_command_64 *)cursor;
            if (strncmp(seg->segname, "__TEXT", sizeof seg->segname) == 0 &&
                seg->fileoff == 0 &&
                (seg->initprot & (VM_PROT_READ | VM_PROT_EXECUTE)) ==
                    (VM_PROT_READ | VM_PROT_EXECUTE) &&
                cmd->cmdsize >= sizeof(*seg) + seg->nsects * sizeof(struct section_64)) {
                const struct section_64 *sects = (const struct section_64 *)(seg + 1);
                for (uint32_t s = 0; s < seg->nsects; s++) {
                    if (strncmp(sects[s].sectname, "__text", sizeof sects[s].sectname) == 0 &&
                        sects[s].addr >= seg->vmaddr &&
                        sects[s].addr + sects[s].size <= seg->vmaddr + seg->vmsize) {
                        *lo = sects[s].addr - seg->vmaddr;
                        *hi = *lo + sects[s].size;
                        text = 1;
                    }
                }
            }
        }
        cursor += cmd->cmdsize;
    }
    return text;
}

static inline bool eu4_caller_identity(const void *caller, uint64_t base, uint64_t *rva) {
    Dl_info info;
    uint64_t address = (uintptr_t)caller;
    if (!base || address < base || !dladdr(caller, &info) || (uintptr_t)info.dli_fbase != base)
        return false;
    *rva = address - base;
    return true;
}

static inline int eu4_collect_process_identity(const void *lib_symbol,
                                               Eu4ProcessIdentity *identity,
                                               const char **reason) {
    memset(identity, 0, sizeof(*identity));
    if (!eu4_current_executable(identity->executable, sizeof(identity->executable)) ||
        !eu4_hash_file(identity->executable, identity->executable_sha256)) {
        if (reason) *reason = "process_identity_unavailable";
        return 0;
    }
    identity->image_matched =
        eu4_main_image_base(identity->executable, &identity->image_base) != 0;
    Dl_info info;
    if (dladdr(lib_symbol, &info) == 0 || info.dli_fname == NULL) {
        if (reason) *reason = "library_identity_unavailable";
        return 0;
    }
    char resolved[EU4_PATH_CAP];
    if (realpath(info.dli_fname, resolved) == NULL ||
        strlen(resolved) >= sizeof(identity->library)) {
        if (reason) *reason = "library_identity_unavailable";
        return 0;
    }
    snprintf(identity->library, sizeof(identity->library), "%s", resolved);
    if (!eu4_hash_file(identity->library, identity->library_sha256)) {
        if (reason) *reason = "library_identity_unavailable";
        return 0;
    }
    return 1;
}

#ifdef __cplusplus
}
#endif

#ifdef __OBJC__
#import <Foundation/Foundation.h>

static inline int eu4_is_sha256_string(id value) {
    if (![value isKindOfClass:NSString.class] || ((NSString *)value).length != 64) return 0;
    NSString *str = (NSString *)value;
    for (NSUInteger i = 0; i < 64; i++) {
        unichar c = [str characterAtIndex:i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}
#endif

#endif
