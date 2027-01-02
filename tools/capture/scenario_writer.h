#ifndef EU4_CAPTURE_SCENARIO_WRITER_H
#define EU4_CAPTURE_SCENARIO_WRITER_H

/* Writes the replay scenario stream described in live/shadow_contract.h. Each
 * distinct payload and payload chunk is stored once, so a large object that
 * changes in one place costs little more. The byte count and digest cover the
 * file. */

#include <CommonCrypto/CommonDigest.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <map>
#include <string>
#include <vector>

#include "live/shadow_contract.h"
#include "sha256.h"

class Eu4ScenarioWriter {
public:
    bool open(int directory) {
        const int fd = openat(directory, EU4_SCENARIO_FILE,
                              O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
        file_ = fd < 0 ? nullptr : fdopen(fd, "wb");
        if (file_ == nullptr && fd >= 0) close(fd);
        bytes_ = 0;
        over_limit_ = false;
        blobs_.clear();
        chunks_.clear();
        totals_.clear();
        CC_SHA256_Init(&hash_);
        ok_ = file_ != nullptr;
        put(EU4_SCENARIO_MAGIC, sizeof(EU4_SCENARIO_MAGIC) - 1);
        return ok_;
    }
    bool active() const { return file_ != nullptr; }
    uint64_t bytes() const { return bytes_; }

    /* False when the record failed or would grow the file past `limit`. */
    bool append(int tag, const uint64_t *words, size_t count,
                const void *payload, size_t size, uint64_t limit) {
        if (!ok_ || count > UINT8_MAX || size > UINT32_MAX) return ok_ = false;
        uint32_t blob = UINT32_MAX;
        const uint64_t before = bytes_;
        if (payload != nullptr &&
            !store(static_cast<const uint8_t *>(payload), static_cast<uint32_t>(size),
                   limit, &blob))
            return false;
        const uint8_t head[2] = {static_cast<uint8_t>(tag), static_cast<uint8_t>(count)};
        if (bytes_ + sizeof head + sizeof blob + count * sizeof *words > limit)
            return refuse_limit();
        put(head, sizeof head);
        put(&blob, sizeof blob);
        put(words, count * sizeof *words);
        // Value records name their kind in the first word.
        totals_[{tag, tag == EU4_SCENARIO_VALUE && count != 0 ? words[0] : 0}] +=
            bytes_ - before;
        return ok_;
    }

    bool over_limit() const { return over_limit_; }

    /* Bytes written per record tag and value kind, for sizing a recording. */
    std::string summary() const {
        std::string text = "scenario bytes " + std::to_string(bytes_);
        for (const auto &entry : totals_)
            text += std::string(", ") + static_cast<char>(entry.first.first) +
                std::to_string(entry.first.second) + "=" + std::to_string(entry.second);
        return text;
    }

    /* Closes the stream; false unless every record reached the file. */
    bool finish(char sha256[65]) {
        if (file_ == nullptr) return false;
        if (fclose(file_) != 0) ok_ = false;
        file_ = nullptr;
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256_Final(digest, &hash_);
        eu4_sha256_hex(digest, sha256);
        return ok_;
    }

private:
    using Digest = std::array<uint8_t, CC_SHA256_DIGEST_LENGTH>;

    static Digest digest_of(const uint8_t *data, uint32_t size) {
        Digest key = {};
        CC_SHA256(data, size, key.data());
        return key;
    }

    bool store(const uint8_t *data, uint32_t size, uint64_t limit, uint32_t *blob) {
        const Digest whole = digest_of(data, size);
        const auto found = blobs_.find(whole);
        if (found != blobs_.end()) {
            *blob = found->second;
            return true;
        }
        std::vector<uint32_t> parts;
        for (uint32_t at = 0; at < size; at += EU4_SCENARIO_CHUNK_BYTES) {
            const uint32_t length = std::min<uint32_t>(size - at, EU4_SCENARIO_CHUNK_BYTES);
            const Digest key = digest_of(data + at, length);
            auto part = chunks_.find(key);
            if (part == chunks_.end()) {
                if (bytes_ + length + 64 > limit) return refuse_limit();
                part = chunks_.emplace(key, static_cast<uint32_t>(chunks_.size())).first;
                const uint8_t kind = EU4_SCENARIO_CHUNK;
                put(&kind, 1);
                put(&length, sizeof length);
                put(key.data(), key.size());
                put(data + at, length);
            }
            parts.push_back(part->second);
        }
        const uint32_t count = static_cast<uint32_t>(parts.size());
        if (bytes_ + 9 + 4ull * count > limit) return refuse_limit();
        *blob = static_cast<uint32_t>(blobs_.size());
        blobs_.emplace(whole, *blob);
        const uint8_t kind = EU4_SCENARIO_BLOB;
        put(&kind, 1);
        put(&size, sizeof size);
        put(&count, sizeof count);
        put(parts.data(), 4u * count);
        return ok_;
    }

    bool refuse_limit() {
        over_limit_ = true;
        return ok_ = false;
    }

    void put(const void *data, size_t size) {
        if (!ok_ || size == 0) return;
        if (fwrite(data, 1, size, file_) != size) {
            ok_ = false;
            return;
        }
        CC_SHA256_Update(&hash_, data, static_cast<CC_LONG>(size));
        bytes_ += size;
    }

    FILE *file_ = nullptr;
    bool ok_ = false;
    bool over_limit_ = false;
    uint64_t bytes_ = 0;
    CC_SHA256_CTX hash_ = {};
    std::map<Digest, uint32_t> blobs_, chunks_;
    std::map<std::pair<int, uint64_t>, uint64_t> totals_;
};

#endif
