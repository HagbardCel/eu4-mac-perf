#ifndef EU4_WORKLOAD_IO_H
#define EU4_WORKLOAD_IO_H

/* Narrow JSON and byte primitives shared by the serialized-workload loader and
 * the derived-program artifact reader.
 *
 * This is not a serialization framework. It is the one implementation of the
 * policies both readers must apply identically: JSON numbers are never
 * booleans and never truncated, names are bounded NUL-free UTF-8, hashes are
 * lowercase SHA-256, and a referenced file must resolve inside its directory.
 */

#import <Foundation/Foundation.h>

#include <limits>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "sha256.h"
#include "workload.h"

/* One numeric policy for scalars and fixed arrays: JSON numbers only (never
 * booleans), integral values in the represented range, finite floats. */
static inline bool eu4_io_number(id value) {
    return [value isKindOfClass:NSNumber.class] &&
           CFGetTypeID((__bridge CFTypeRef)value) != CFBooleanGetTypeID();
}

template <class T>
static bool eu4_io_integral(id value, T *out) {
    if (!eu4_io_number(value)) return false;
    double raw = [value doubleValue];
    if (raw != floor(raw) ||
        raw < (double)std::numeric_limits<T>::min() ||
        raw > (double)std::numeric_limits<T>::max()) {
        return false;
    }
    *out = (T)raw;
    return true;
}

static inline bool eu4_io_decode(id value, uint32_t *out) {
    return eu4_io_integral(value, out);
}

// Common native presentation selection, bounded before either adapter observes.
static inline bool eu4_io_present_indices(id value, uint32_t *indices, uint32_t *count) {
    if (![value isKindOfClass:NSArray.class]) return false;
    NSArray *rows = value;
    if (!rows.count || rows.count > 16) return false;
    uint32_t previous = 0;
    for (NSUInteger i = 0; i < rows.count; ++i) {
        if (!eu4_io_decode(rows[i], &indices[i]) || indices[i] <= previous || indices[i] > 100000)
            return false;
        previous = indices[i];
    }
    *count = (uint32_t)rows.count;
    return true;
}

static inline bool eu4_io_resolve_selection(NSDictionary *selection, uint32_t *caller,
                                            uint32_t *occurrence) {
    return [selection[@"function"] isEqual:@"_GfxResolve"] &&
           [selection[@"resource"] isEqual:@"destination"] && [selection[@"phase"] isEqual:@"after"] &&
           eu4_io_decode(selection[@"caller_rva"], caller) && *caller &&
           eu4_io_decode(selection[@"occurrence"], occurrence) && *occurrence && *occurrence <= 100000;
}

static inline bool eu4_io_decode(id value, int32_t *out) {
    return eu4_io_integral(value, out);
}

static inline bool eu4_io_decode(id value, float *out) {
    if (!eu4_io_number(value)) return false;
    float converted = [value floatValue];
    if (!isfinite(converted)) return false;
    *out = converted;
    return true;
}

static inline bool eu4_io_decode(id value, bool *out) {
    if (![value isKindOfClass:@YES.class] && ![value isKindOfClass:@NO.class]) {
        return false;
    }
    *out = [value boolValue];
    return true;
}

template <class T>
static bool eu4_io_field(NSDictionary *object, NSString *key, T *out) {
    return eu4_io_decode(object[key], out);
}

static inline NSArray *eu4_io_array(NSDictionary *object, NSString *key) {
    id value = object[key];
    return [value isKindOfClass:NSArray.class] ? (NSArray *)value : nil;
}

template <class T>
static bool eu4_io_array_values(NSDictionary *object, NSString *key, T *out,
                                NSUInteger count) {
    NSArray *values = eu4_io_array(object, key);
    if (values == nil || values.count != count) return false;
    for (NSUInteger i = 0; i < count; i++) {
        if (!eu4_io_decode(values[i], &out[i])) return false;
    }
    return true;
}

static inline NSString *eu4_io_string(NSDictionary *object, NSString *key) {
    id value = object[key];
    return [value isKindOfClass:NSString.class] ? (NSString *)value : nil;
}

/* Copy one bounded, NUL-free UTF-8 name from an Objective-C value. */
static inline bool eu4_io_copy_name(id value, char *out, size_t size) {
    if (![value isKindOfClass:NSString.class]) return false;
    NSUInteger length = [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
    const char *text = ((NSString *)value).UTF8String;
    if (text == NULL || length >= size || strlen(text) != length) {
        return false;
    }
    memcpy(out, text, length + 1);
    return true;
}

static inline bool eu4_io_name(NSDictionary *object, NSString *key, char *out,
                               size_t size) {
    return eu4_io_copy_name(object[key], out, size);
}

/* One file-admission policy for every referenced native input: relative path
 * admission, resolution inside the directory, regular-file and terminal-symlink
 * rejection, declared and actual extent, declared SHA-256 and a 32-bit hashing
 * domain. Intermediate symlinks resolving inside the directory are allowed. */
static inline Eu4Status eu4_io_read_file(NSString *directory, NSString *relative,
                                         NSUInteger expected_size,
                                         NSString *digest, NSData **out,
                                         char *reason, size_t reason_size) {
    if (out != NULL) *out = nil;
    if (directory.length == 0 || relative.length == 0 ||
        [relative isAbsolutePath]) {
        snprintf(reason, reason_size,
                 "a referenced file is unconfined or resolves outside its directory");
        return EU4_INVALID_INPUT;
    }
    for (NSString *component in relative.pathComponents) {
        if ([component isEqualToString:@".."]) {
            snprintf(reason, reason_size,
                     "a referenced file is unconfined or resolves outside its directory");
            return EU4_INVALID_INPUT;
        }
    }
    NSString *path = [directory stringByAppendingPathComponent:relative];
    NSString *root = directory.stringByResolvingSymlinksInPath;
    NSString *resolved = path.stringByResolvingSymlinksInPath;
    if ([resolved isEqualToString:root] ||
        [resolved hasPrefix:[root stringByAppendingString:@"/"]] == NO) {
        snprintf(reason, reason_size,
                 "a referenced file resolves outside its directory");
        return EU4_INVALID_INPUT;
    }
    NSDictionary *attributes =
        [NSFileManager.defaultManager attributesOfItemAtPath:path error:NULL];
    if (attributes == nil ||
        ![attributes[NSFileType] isEqualToString:NSFileTypeRegular]) {
        snprintf(reason, reason_size,
                 "a referenced file is missing, or is not a regular non-symlink file");
        return EU4_INVALID_INPUT;
    }
    unsigned long long file_size =
        [attributes[NSFileSize] unsignedLongLongValue];
    if (file_size > UINT32_MAX ||
        (expected_size != NSNotFound && file_size != expected_size)) {
        snprintf(reason, reason_size,
                 "a referenced file exceeds or disagrees with its declared bytes");
        return EU4_INVALID_INPUT;
    }
    NSData *data = [NSData dataWithContentsOfFile:path];
    if (data == nil) {
        snprintf(reason, reason_size, "a referenced file is unreadable");
        return EU4_INVALID_INPUT;
    }
    if (expected_size != NSNotFound && data.length != expected_size) {
        snprintf(reason, reason_size, "a referenced file is %lu bytes, declared %lu",
                 (unsigned long)data.length, (unsigned long)expected_size);
        return EU4_INVALID_INPUT;
    }
    if (data.length > UINT32_MAX) {
        snprintf(reason, reason_size, "a referenced file exceeds the hashing domain");
        return EU4_INVALID_INPUT;
    }
    if (digest != nil) {
        char calculated[EU4_HASH_CAP];
        if (!eu4_sha256_bytes(data.bytes, data.length, calculated) ||
            [digest caseInsensitiveCompare:
                [NSString stringWithUTF8String:calculated]] != NSOrderedSame) {
            snprintf(reason, reason_size,
                     "a referenced file does not match its declared sha256");
            return EU4_INVALID_INPUT;
        }
    }
    if (out != NULL) *out = data;
    return EU4_OK;
}

#endif
