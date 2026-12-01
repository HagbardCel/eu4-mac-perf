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
#import <CommonCrypto/CommonDigest.h>

#include <limits>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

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

/* Copy one bounded, NUL-free UTF-8 value into a fixed-size name buffer. */
static inline bool eu4_io_text(NSString *value, char *out, size_t size) {
    if (![value isKindOfClass:NSString.class]) return false;
    NSUInteger length = [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
    const char *text = value.UTF8String;
    if (text == NULL || length == 0 || length >= size ||
        strlen(text) != length) {
        return false;
    }
    memcpy(out, text, length + 1);
    return true;
}

static inline bool eu4_io_name(NSDictionary *object, NSString *key, char *out,
                               size_t size) {
    return eu4_io_text(eu4_io_string(object, key), out, size);
}

static inline void eu4_io_sha256(const uint8_t *data, size_t size, char *out,
                                 size_t capacity) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    static const char hex[] = "0123456789abcdef";
    if (capacity < EU4_HASH_CAP) {
        if (capacity > 0) out[0] = 0;
        return;
    }
    /* CC_SHA256 takes a 32-bit length; never hash a silently truncated view. */
    if (size > UINT32_MAX) {
        out[0] = 0;
        return;
    }
    CC_SHA256(data, (CC_LONG)size, digest);
    for (size_t i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        out[2 * i] = hex[digest[i] >> 4];
        out[2 * i + 1] = hex[digest[i] & 0x0Fu];
    }
    out[CC_SHA256_DIGEST_LENGTH * 2] = 0;
}

/* Resolve a relative reference inside `directory`. Rejects absolute paths,
 * traversal, symlinks and anything that resolves outside the directory. */
static inline bool eu4_io_relative(NSString *relative) {
    if (relative.length == 0 || [relative isAbsolutePath]) return false;
    for (NSString *component in relative.pathComponents) {
        if ([component isEqualToString:@".."]) return false;
    }
    return true;
}

typedef enum {
    EU4_IO_OK = 0,
    EU4_IO_UNCONFINED,
    EU4_IO_MISSING,
    EU4_IO_SIZE,
    EU4_IO_DIGEST
} Eu4IoStatus;

/* Confined path resolution with a discriminator, so readers keep their
 * diagnostic distinctions instead of inventing their own checks. */
static inline Eu4IoStatus eu4_io_path(NSString *directory, NSString *relative,
                                      NSString **path) {
    if (directory.length == 0 || eu4_io_relative(relative) == false) {
        return EU4_IO_UNCONFINED;
    }
    NSString *candidate = [directory stringByAppendingPathComponent:relative];
    NSDictionary *attributes = [NSFileManager.defaultManager
        attributesOfItemAtPath:candidate error:NULL];
    if (attributes == nil) return EU4_IO_MISSING;
    if ([attributes[NSFileType] isEqualToString:NSFileTypeSymbolicLink]) {
        return EU4_IO_UNCONFINED;
    }
    NSString *root = directory.stringByResolvingSymlinksInPath;
    NSString *resolved = candidate.stringByResolvingSymlinksInPath;
    if ([resolved isEqualToString:root] ||
        [resolved hasPrefix:[root stringByAppendingString:@"/"]] == NO) {
        return EU4_IO_UNCONFINED;
    }
    *path = candidate;
    return EU4_IO_OK;
}

static inline NSString *eu4_io_confined(NSString *directory,
                                        NSString *relative) {
    NSString *path = nil;
    return eu4_io_path(directory, relative, &path) == EU4_IO_OK ? path : nil;
}

/* One confined read primitive with optional size and digest verification.
 * `expected_bytes == 0` skips the size check; a nil digest skips it. */
static inline Eu4IoStatus eu4_io_read(NSString *directory, NSString *relative,
                                      NSString *expected_sha256,
                                      uint32_t expected_bytes, NSData **out) {
    if (out != NULL) *out = nil;
    NSString *path = nil;
    Eu4IoStatus status = eu4_io_path(directory, relative, &path);
    if (status != EU4_IO_OK) return status;
    NSData *data = [NSData dataWithContentsOfFile:path];
    if (data == nil || data.length == 0) return EU4_IO_MISSING;
    if (expected_bytes != 0 && data.length != expected_bytes) {
        return EU4_IO_SIZE;
    }
    if (expected_sha256 != nil) {
        if (expected_sha256.length != EU4_HASH_CAP - 1) return EU4_IO_DIGEST;
        char calculated[EU4_HASH_CAP];
        eu4_io_sha256((const uint8_t *)data.bytes, data.length, calculated,
                      sizeof(calculated));
        if ([expected_sha256 caseInsensitiveCompare:
                [NSString stringWithUTF8String:calculated]] != NSOrderedSame) {
            return EU4_IO_DIGEST;
        }
    }
    if (out != NULL) *out = data;
    return EU4_IO_OK;
}

#endif
