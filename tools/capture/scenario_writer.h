#ifndef EU4_CAPTURE_SCENARIO_WRITER_H
#define EU4_CAPTURE_SCENARIO_WRITER_H

/* Writes the replay scenario stream described in live/shadow_contract.h. Each
 * distinct payload and payload chunk is stored once, so a large object that
 * changes in one place costs little more. The byte count and digest cover the
 * file.
 *
 * Under Rosetta the digests take longer than the game's own loading. `append`
 * therefore only copies the record. A serial queue takes the copies in batches,
 * computes their digests on all cores and stores them in order; every query
 * waits for it. */

#include <CommonCrypto/CommonDigest.h>
#include <dispatch/dispatch.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <map>
#include <string>
#include <utility>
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
        if (queue_ == nullptr) {
            queue_ = dispatch_queue_create("eu4.scenario", DISPATCH_QUEUE_SERIAL);
            room_ = dispatch_semaphore_create(kQueuedBatches);
        }
        bytes_ = 0;
        over_limit_ = false;
        batch_.clear();
        blobs_.clear();
        chunks_.clear();
        totals_.clear();
        CC_SHA256_Init(&hash_);
        ok_ = file_ != nullptr;
        put(EU4_SCENARIO_MAGIC, sizeof(EU4_SCENARIO_MAGIC) - 1);
        return ok_;
    }
    bool active() const { return file_ != nullptr; }
    uint64_t bytes() { drain(); return bytes_; }

    /* False once a record failed or would have grown the file past `limit`. */
    bool append(int tag, const uint64_t *words, size_t count,
                const void *payload, size_t size, uint64_t limit) {
        if (!ok_ || count > UINT8_MAX || size > UINT32_MAX) return ok_ = false;
        const Record record = {limit, static_cast<uint32_t>(size), static_cast<uint8_t>(tag),
                               static_cast<uint8_t>(count), payload != nullptr};
        copy(&record, sizeof record);
        copy(words, count * sizeof *words);
        if (payload != nullptr) copy(payload, size);
        if (batch_.size() >= kBatchBytes) hand_over();
        return ok_;
    }

    bool over_limit() { drain(); return over_limit_; }

    /* Bytes written per record tag and value kind, for sizing a recording. */
    std::string summary() {
        drain();
        std::string text = "scenario bytes " + std::to_string(bytes_);
        for (const auto &entry : totals_)
            text += std::string(", ") + static_cast<char>(entry.first.first) +
                std::to_string(entry.first.second) + "=" + std::to_string(entry.second);
        return text;
    }

    /* Closes the stream; false unless every record reached the file. */
    bool finish(char sha256[65]) {
        if (file_ == nullptr) return false;
        drain();
        if (fclose(file_) != 0) ok_ = false;
        file_ = nullptr;
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256_Final(digest, &hash_);
        eu4_sha256_hex(digest, sha256);
        return ok_;
    }

private:
    using Digest = std::array<uint8_t, CC_SHA256_DIGEST_LENGTH>;
    struct Record {
        uint64_t limit;
        uint32_t size;
        uint8_t tag, count;
        bool has_payload;
    };
    // Together they bound the memory held by records not stored yet.
    static constexpr size_t kBatchBytes = 16u << 20;
    static constexpr long kQueuedBatches = 16;
    static constexpr size_t kDigestStride = 16;

    void copy(const void *data, size_t size) {
        const auto *bytes = static_cast<const uint8_t *>(data);
        batch_.insert(batch_.end(), bytes, bytes + size);
    }

    void hand_over() {
        dispatch_semaphore_wait(room_, DISPATCH_TIME_FOREVER);
        auto *batch = new std::vector<uint8_t>(std::move(batch_));
        batch_ = {};
        batch_.reserve(kBatchBytes);
        dispatch_async(queue_, ^{
            digest(*batch);
            for (size_t at = 0; at < batch->size();) at += write(batch->data() + at);
            delete batch;
            dispatch_semaphore_signal(room_);
        });
    }

    void drain() {
        if (queue_ == nullptr) return;
        if (!batch_.empty()) hand_over();
        dispatch_sync(queue_, ^{});
    }

    static size_t taken_by(const Record &record) {
        return sizeof record + record.count * sizeof(uint64_t) +
            (record.has_payload ? record.size : 0);
    }

    /* The digest of every payload chunk of a batch, in the order of `store`. */
    void digest(const std::vector<uint8_t> &batch) {
        std::vector<std::pair<const uint8_t *, uint32_t>> spans;
        for (size_t at = 0; at < batch.size();) {
            Record record;
            memcpy(&record, batch.data() + at, sizeof record);
            at += taken_by(record);
            if (!record.has_payload) continue;
            const uint8_t *data = batch.data() + at - record.size;
            for (uint32_t from = 0; from < record.size; from += EU4_SCENARIO_CHUNK_BYTES)
                spans.emplace_back(data + from, std::min<uint32_t>(
                    record.size - from, EU4_SCENARIO_CHUNK_BYTES));
        }
        digests_.resize(spans.size());
        next_digest_ = 0;
        const auto *from = spans.data();
        Digest *to = digests_.data();
        const size_t count = spans.size();
        dispatch_apply((count + kDigestStride - 1) / kDigestStride, DISPATCH_APPLY_AUTO,
                       ^(size_t group) {
            const size_t end = std::min(count, (group + 1) * kDigestStride);
            for (size_t i = group * kDigestStride; i < end; ++i)
                CC_SHA256(from[i].first, from[i].second, to[i].data());
        });
    }

    /* Stores one copied record; returns the bytes it takes in its batch. */
    size_t write(const uint8_t *copied) {
        Record record;
        memcpy(&record, copied, sizeof record);
        const uint8_t *words = copied + sizeof record;
        const size_t word_bytes = record.count * sizeof(uint64_t);
        const size_t taken = taken_by(record);
        if (!ok_) return taken;
        uint32_t blob = UINT32_MAX;
        const uint64_t before = bytes_;
        if (record.has_payload && !store(words + word_bytes, record.size, record.limit, &blob))
            return taken;
        const uint8_t head[2] = {record.tag, record.count};
        if (bytes_ + sizeof head + sizeof blob + word_bytes > record.limit) {
            refuse_limit();
            return taken;
        }
        put(head, sizeof head);
        put(&blob, sizeof blob);
        put(words, word_bytes);
        // Value records name their kind in the first word.
        uint64_t kind = 0;
        if (record.tag == EU4_SCENARIO_VALUE && record.count != 0)
            memcpy(&kind, words, sizeof kind);
        totals_[{record.tag, kind}] += bytes_ - before;
        return taken;
    }

    bool store(const uint8_t *data, uint32_t size, uint64_t limit, uint32_t *blob) {
        std::vector<uint32_t> parts;
        for (uint32_t at = 0; at < size; at += EU4_SCENARIO_CHUNK_BYTES) {
            const uint32_t length = std::min<uint32_t>(size - at, EU4_SCENARIO_CHUNK_BYTES);
            const Digest &key = digests_[next_digest_++];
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
        // A payload is its list of distinct chunks.
        const auto found = blobs_.find(parts);
        if (found != blobs_.end()) {
            *blob = found->second;
            return true;
        }
        const uint32_t count = static_cast<uint32_t>(parts.size());
        if (bytes_ + 9 + 4ull * count > limit) return refuse_limit();
        *blob = static_cast<uint32_t>(blobs_.size());
        blobs_.emplace(parts, *blob);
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
    dispatch_queue_t queue_ = nullptr;
    dispatch_semaphore_t room_ = nullptr;
    std::vector<uint8_t> batch_;
    std::atomic<bool> ok_{false};
    // The queue owns what follows until drained.
    std::vector<Digest> digests_;
    size_t next_digest_ = 0;
    bool over_limit_ = false;
    uint64_t bytes_ = 0;
    CC_SHA256_CTX hash_ = {};
    std::map<Digest, uint32_t> chunks_;
    std::map<std::vector<uint32_t>, uint32_t> blobs_;
    std::map<std::pair<int, uint64_t>, uint64_t> totals_;
};

#endif
