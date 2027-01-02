// Backend-neutral reconstructed-shadow implementation.

#include "live/shadow_core.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <pthread.h>

#include "live/readable_range.h"
#include "process_identity.h"

namespace eu4::shadow {

std::vector<Site> g_sites;
ObserverApi g_observer;
bool g_stopped = false;
uint64_t g_image_base = 0;
uint64_t g_sequence = 0;
std::atomic<uint64_t> g_owner_thread_id{0};
std::vector<MappedObject> g_objects;
std::vector<ReleasedObject> g_released;
std::vector<StaleBinding> g_stale_bindings;
std::vector<uint8_t> g_master;
void *g_shadow_master = nullptr;

thread_local int g_shadow_phase = 0;
thread_local uint64_t g_shadow_parent = 0;
thread_local int g_shadow_call_depth = 0;
thread_local uint64_t g_thread_token = 0;
thread_local uint64_t g_current_caller_rva = 0;
thread_local Call *g_active_call = nullptr;
thread_local std::string g_issue_expected;
thread_local std::string g_issue_actual;
thread_local bool g_issue_missing_producer = false;

void observer_emit_issue(const char *kind, int site, const char *reason) {
    if (g_observer.issue == nullptr) return;
    const bool valid = site >= 0 && site < static_cast<int>(g_sites.size());
    const char *selector = valid ? g_sites[site].selector : "shadow";
    const uint32_t entry_rva = valid ? g_sites[site].entry_rva : 0;
    const Call *call = g_active_call;
    uint64_t invocation = call != nullptr ? call->invocation : g_sequence;
    uint64_t parent = call != nullptr ? call->parent : 0;
    uint64_t caller = call != nullptr ? call->caller_rva : g_current_caller_rva;
    std::string detail;
    char piece[256] = {};
    if (call != nullptr) {
        detail += "args=";
        for (int i = 0; i < 6; ++i) {
            std::snprintf(piece, sizeof piece, "%s0x%llx", i ? "," : "",
                          (unsigned long long)call->args[i]);
            detail += piece;
        }
        static const char *const kArgumentTypeNames[] = {
            "none", "ptr", "signed", "unsigned", "float",
        };
        detail += ";arg_types=";
        for (int i = 0; i < 6; ++i) {
            const uint8_t type = call->argument_types[i] <= 4
                ? call->argument_types[i] : 0;
            if (i != 0) detail += ",";
            detail += kArgumentTypeNames[type];
        }
        detail += ";inputs=";
        bool first = true;
        for (int i = 0; i < 4; ++i) {
            if (call->snapshot[i].empty()) continue;
            char digest[65] = {};
            if (!eu4_sha256_bytes(call->snapshot[i].data(), call->snapshot[i].size(), digest))
                break;
            std::snprintf(piece, sizeof piece, "%s%zu:%s", first ? "" : ",",
                          call->snapshot[i].size(), digest);
            detail += piece;
            first = false;
        }
        if (first) detail += "none";
        if (call->has_return) {
            std::snprintf(piece, sizeof piece, ";return=0x%llx",
                          (unsigned long long)call->return_value);
            detail += piece;
        }
        if (call->nested_invocation != 0) {
            std::snprintf(piece, sizeof piece, ";nested_invocation=%llu;nested_parent=%llu",
                          (unsigned long long)call->nested_invocation,
                          (unsigned long long)call->nested_parent);
            detail += piece;
        }
        if (call->contract != nullptr && call->contract[0] != '\0') {
            detail += ";contract=";
            detail += call->contract;
            if (!call->contract_evidence.empty()) {
                detail += ";";
                detail += call->contract_evidence;
            }
        }
    }
    if (!g_issue_expected.empty()) {
        detail += ";expected=";
        detail += g_issue_expected;
    }
    if (!g_issue_actual.empty()) {
        detail += ";actual=";
        detail += g_issue_actual;
    }
    // A cut record could pass for a complete one; the reader rejects an empty one.
    if (detail.size() > 4096) detail.clear();
    g_observer.issue(kind, selector, entry_rva, invocation, parent, g_thread_token,
                     caller, reason != nullptr ? reason : "shadow issue",
                     detail.c_str());
}

bool discrepancy_kind(const char *kind) {
    if (kind == nullptr) return false;
    return std::strcmp(kind, "missing_producer") == 0 ||
           std::strcmp(kind, "missing_implementation") == 0 ||
           std::strcmp(kind, "candidate_refusal") == 0 ||
           std::strcmp(kind, "cpu_divergence") == 0 ||
           std::strcmp(kind, "resource_divergence") == 0 ||
           std::strcmp(kind, "frame_divergence") == 0;
}

void stop_shadow(const char *kind, int site, const char *reason) {
    if (g_stopped) return;
    g_stopped = true;
    g_issue_missing_producer = kind != nullptr &&
        std::strcmp(kind, "missing_producer") == 0;
    if (g_active_call != nullptr && g_active_call->dispatched)
        g_active_call->dispatch_failure = true;
    if (discrepancy_kind(kind)) {
        if (g_issue_expected.empty()) g_issue_expected = "original behavior";
        if (g_issue_actual.empty()) {
            g_issue_actual = std::string(kind != nullptr ? kind : "shadow_issue") + ": " +
                             (reason != nullptr ? reason : "unreported");
        }
    }
    observer_emit_issue(kind, site, reason);
}

void report_outcome(Call &call, int outcome);

[[noreturn]] void stop_isolation_failure(const char *kind, int site,
                                         const char *reason) {
    g_stopped = true;
    if (g_active_call != nullptr && g_active_call->dispatched)
        g_active_call->dispatch_failure = true;
    g_issue_expected = "original execution state preserved";
    g_issue_actual = reason != nullptr ? reason : "isolation failure";
    if (g_active_call != nullptr)
        report_outcome(*g_active_call,
                       g_active_call->dispatched ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue(kind, site, reason);
    std::_Exit(3);
}

[[noreturn]] void stop_restoration_failure(int site, const char *reason) {
    g_stopped = true;
    g_issue_expected = "original context and observer state preserved";
    g_issue_actual = reason != nullptr ? reason : "context restoration failed";
    if (g_active_call != nullptr)
        report_outcome(*g_active_call,
                       g_active_call->dispatched ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue("restoration_failure", site, reason);
    std::_Exit(3);
}
namespace {

thread_local std::vector<std::pair<const void *, std::size_t>> g_recorded_ranges;
thread_local bool g_record_post = false;

void record_words(int tag, std::initializer_list<uint64_t> words,
                  const void *payload = nullptr, std::size_t size = 0) {
    if (g_observer.record != nullptr)
        g_observer.record(tag, words.begin(), words.size(), payload, size);
}

void record_range(const void *address, std::size_t size) {
    if (g_shadow_phase == 2) return;  // the candidate's own objects
    if (!g_record_post) g_recorded_ranges.emplace_back(address, size);
    record_words(g_record_post ? EU4_SCENARIO_POST : EU4_SCENARIO_PRE,
                 {static_cast<uint64_t>(reinterpret_cast<uintptr_t>(address))},
                 address, size);
}

}  // namespace

void record_begin(const Call &call) {
    if (g_observer.record == nullptr) return;
    record_words(EU4_SCENARIO_CALL,
                 {call.invocation, static_cast<uint64_t>(call.site), call.thread,
                  call.caller_rva, call.args[0], call.args[1], call.args[2],
                  call.args[3], call.args[4], call.args[5]});
    g_recorded_ranges.clear();
    g_record_post = false;
    eu4_live_range_recorder = record_range;
}

void record_pause() { eu4_live_range_recorder = nullptr; }

void record_original_done(const Call &call) {
    if (g_observer.record == nullptr) return;
    g_record_post = true;
    eu4_live_range_recorder = record_range;
    for (const auto &range : g_recorded_ranges)
        (void)eu4_live_range_readable(range.first, range.second);
    record_words(EU4_SCENARIO_RETURN, {call.return_value});
}

void record_end(const Call &call) {
    eu4_live_range_recorder = nullptr;
    record_words(EU4_SCENARIO_END, {call.invocation});
}

// Payloads stay unprefixed so that a readback shares the blob of the input it
// equals. An unreadable original records nothing.
void record_value(int kind, const void *data, std::size_t size) {
    record_words(EU4_SCENARIO_VALUE, {static_cast<uint64_t>(kind)},
                 size == 0 ? "" : data, size);
}

bool recall_value(int kind, std::vector<uint8_t> &out, std::size_t expected) {
    const void *data = nullptr;
    std::size_t size = 0;
    out.clear();
    if (g_observer.recall == nullptr || !g_observer.recall(kind, expected, &data, &size))
        return false;
    const auto *bytes = static_cast<const uint8_t *>(data);
    out.assign(bytes, bytes + size);
    return true;
}

uint64_t caller_rva(const void *address) {
    uint64_t rva = 0;
    if (eu4_caller_identity(address, g_image_base, &rva)) return rva;
    return 0;
}

MappedObject *find_mapping(void *object) {
    if (object == nullptr) return nullptr;
    for (auto &entry : g_objects)
        if (entry.object == object) return &entry;
    return nullptr;
}

void destroy_mapping_aux(MappedObject &entry) {
    if (entry.aux != nullptr && entry.destroy_aux != nullptr)
        entry.destroy_aux(entry.aux);
    entry.aux = nullptr;
    entry.destroy_aux = nullptr;
}

MappedObject *add_mapping(void *object, uint32_t kind, void *shadow,
                              std::vector<uint8_t> auxiliary) {
    g_released.erase(std::remove_if(g_released.begin(), g_released.end(),
                                    [&](const ReleasedObject &entry) {
                                        return entry.object == object;
                                    }),
                     g_released.end());
    for (auto &entry : g_objects) {
        if (entry.object == object) {
            if (entry.shadow != nullptr && entry.shadow != shadow &&
                backend_owns_object(entry.kind))
                ::operator delete(entry.shadow);
            destroy_mapping_aux(entry);
            entry.kind = kind;
            entry.shadow = shadow;
            entry.auxiliary = std::move(auxiliary);
            entry.last_o.clear();
            return &entry;
        }
    }
    MappedObject entry;
    entry.object = object;
    entry.kind = kind;
    entry.shadow = shadow;
    entry.auxiliary = std::move(auxiliary);
    g_objects.push_back(std::move(entry));
    return &g_objects.back();
}


void remove_mapping(void *object) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object == object) {
            g_objects.erase(it);
            return;
        }
    }
}

void destroy_mapping_object(void *object, bool free_shadow) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object != object) continue;
        if (free_shadow && it->shadow != nullptr && backend_owns_object(it->kind))
            ::operator delete(it->shadow);
        destroy_mapping_aux(*it);
        g_objects.erase(it);
        return;
    }
}

// A destroyed engine binding remains in the master until the next setter, so
// keep the O/G pointer pair as a tombstone for master comparison without
// exposing it to active producer lookups. Address reuse clears it.
void release_mapping(void *object, bool free_shadow) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object != object) continue;
        backend_on_release(object, it->kind, it->shadow);
        g_released.push_back({object, it->kind, it->shadow});
        if (free_shadow && it->shadow != nullptr && backend_owns_object(it->kind))
            ::operator delete(it->shadow);
        destroy_mapping_aux(*it);
        g_objects.erase(it);
        return;
    }
}

bool has_released_identity(const void *object, uint32_t kind) {
    for (const auto &entry : g_released)
        if (entry.object == object && entry.kind == kind) return true;
    return false;
}

void remember_stale_binding_at(std::size_t offset, uint32_t kind, void *object,
                               void *shadow) {
    for (auto &entry : g_stale_bindings) {
        if (entry.offset == offset) {
            entry.kind = kind;
            entry.o_object = object;
            entry.g_shadow = shadow;
            return;
        }
    }
    g_stale_bindings.push_back({offset, kind, object, shadow});
}

void record_issue_effect(const char *effect, const std::string &expected,
                         const std::string &actual) {
    g_issue_expected = std::string(effect) + ": " + expected;
    g_issue_actual = actual;
}

void record_issue_effect_bytes(const char *effect, const void *expected,
                               const void *actual, std::size_t size) {
    const auto *o = static_cast<const uint8_t *>(expected);
    const auto *g = static_cast<const uint8_t *>(actual);
    char expected_text[96] = {}, actual_text[96] = {};
    std::snprintf(expected_text, sizeof expected_text,
                  "%s: expected byte 0x%02x (%zu byte(s))", effect,
                  size != 0 ? o[0] : 0, size);
    std::snprintf(actual_text, sizeof actual_text,
                  "candidate byte 0x%02x", size != 0 ? g[0] : 0);
    g_issue_expected = expected_text;
    g_issue_actual = actual_text;
}
void sync_object_external(MappedObject &mapping, const void *o_object,
                          std::size_t size, std::size_t begin, std::size_t end) {
    if (o_object == nullptr || begin > end || end > size || mapping.shadow == nullptr)
        return;
    const auto *o = static_cast<const uint8_t *>(o_object);
    auto *g = static_cast<uint8_t *>(mapping.shadow);
    if (mapping.last_o.size() != size) {
        mapping.last_o.assign(o, o + size);
        if (begin != 0 || end != size)
            std::memcpy(g + begin, o + begin, end - begin);
        return;
    }
    for (std::size_t i = begin; i < end; ++i)
        if (o[i] != mapping.last_o[i]) g[i] = o[i];
}

uint32_t load_u32(const void *base, std::size_t offset);
void *load_pointer(const void *base, std::size_t offset);
void *shadow_allocate(std::size_t size);

void record_first_difference(const char *effect, const void *o_data,
                             const void *g_data, std::size_t size) {
    const auto *o = static_cast<const uint8_t *>(o_data);
    const auto *g = static_cast<const uint8_t *>(g_data);
    char expected[192] = {}, actual[192] = {};
    std::size_t first = size, count = 0;
    int largest = 0;
    for (std::size_t i = 0; i < size; ++i) {
        if (o[i] == g[i]) continue;
        if (count++ == 0) first = i;
        largest = std::max(largest, std::abs(o[i] - g[i]));
    }
    if (count != 0) {
        std::snprintf(expected, sizeof expected, "%s first differs at byte %zu: original 0x%02x",
                      effect, first, o[first]);
        std::snprintf(actual, sizeof actual,
                      "candidate 0x%02x (%zu of %zu bytes differ by at most %d)",
                      g[first], count, size, largest);
        g_issue_expected = expected;
        g_issue_actual = actual;
        return;
    }
    std::snprintf(expected, sizeof expected, "%s differs in extent (%zu bytes)", effect, size);
    g_issue_expected = expected;
    g_issue_actual = "candidate extent differs";
}

void commit_object_o(MappedObject &mapping, const void *o_object, std::size_t size) {
    if (o_object == nullptr || !eu4_live_range_readable(o_object, size)) return;
    const auto *o = static_cast<const uint8_t *>(o_object);
    mapping.last_o.assign(o, o + size);
}
void *shadow_allocate(std::size_t size) {
    return ::operator new(size, std::nothrow);
}

;

uint64_t current_thread_id() {
    uint64_t thread_id = 0;
    pthread_threadid_np(nullptr, &thread_id);
    return thread_id;
}

bool is_shadow_owner(uint64_t thread) {
    uint64_t owner = g_owner_thread_id.load(std::memory_order_acquire);
    if (owner == thread) return true;
    if (owner == 0) {
        uint64_t expected = 0;
        if (g_owner_thread_id.compare_exchange_strong(
                expected, thread, std::memory_order_acq_rel,
                std::memory_order_acquire))
            return true;
        return expected == thread;
    }
    return false;
}

bool admit_call(int site, uint64_t thread, uint64_t caller, bool nested,
                uint64_t parent, uint64_t *invocation) {
    if (g_observer.entered == nullptr || invocation == nullptr) return false;
    *invocation = 0;
    return g_observer.entered(site, invocation, thread, caller,
                              nested ? 1 : 0, parent) != 0;
}

void initialize_call(Call &call, int site, uint64_t invocation, uint64_t caller,
                     bool nested, uint64_t thread) {
    call.site = site;
    call.nested = nested;
    call.invocation = invocation;
    call.parent = nested ? g_shadow_parent : 0;
    call.caller_rva = caller;
    g_thread_token = thread;
    call.thread = thread;
    g_sequence = invocation;
    if (nested && g_active_call != nullptr) {
        g_active_call->nested_invocation = call.invocation;
        g_active_call->nested_parent = call.parent;
    }
}

void report_outcome(Call &call, int outcome) {
    if (call.outcome_reported) return;
    call.outcome_reported = true;
    if (g_observer.outcome != nullptr)
        g_observer.outcome(call.invocation, outcome);
}

void report_dispatch(Call &call) {
    report_outcome(call, call.dispatch_failure ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                               : EU4_SHADOW_OUTCOME_DISPATCHED);
}

void report_preparation(Call &call) {
    report_outcome(call, g_issue_missing_producer
                             ? EU4_SHADOW_OUTCOME_MISSING_PRODUCER
                             : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
}

void report_unimplemented(Call &call) {
    report_outcome(call, EU4_SHADOW_OUTCOME_UNIMPLEMENTED);
}

void notify_left(Call &call) {
    if (g_observer.left != nullptr) {
        Site &entry = g_sites[call.site];
        g_observer.left(entry.selector, call.invocation);
    }
}

uint32_t load_u32(const void *base, std::size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

void *load_pointer(const void *base, std::size_t offset) {
    void *value = nullptr;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}
void snapshot_bytes(Call &call, int index, const void *data, std::size_t size) {
    call.snapshot[index].resize(size);
    if (size != 0 && data != nullptr) std::memcpy(call.snapshot[index].data(), data, size);
}

void snapshot_master_input(Call &call, int index, const void *master) {
    if (master != nullptr && eu4_live_range_readable(master, kBackendMasterExtent))
        snapshot_bytes(call, index, master, kBackendMasterExtent);
}
bool snapshot_boundary_input(Call &call, int index, const void *data,
                             std::size_t bytes, const char *what) {
    if (bytes == 0) {
        snapshot_bytes(call, index, nullptr, 0);
        return true;
    }
    if (data == nullptr || bytes > kBoundaryInputLimit ||
        !eu4_live_range_readable(data, bytes)) {
        stop_shadow("missing_harness_input", call.site, what);
        return false;
    }
    snapshot_bytes(call, index, data, bytes);
    return true;
}

[[noreturn]] void uncertain_boundary(int site, uint64_t caller, const char *reason) {
    const uint64_t thread = current_thread_id();
    if (!is_shadow_owner(thread)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("uncertain boundary entered on a non-owner thread");
        std::_Exit(3);
    }
    uint64_t invocation = 0;
    if (!admit_call(site, thread, caller, false, 0, &invocation)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("uncertain boundary could not be admitted");
        std::_Exit(3);
    }
    Call call;
    initialize_call(call, site, invocation, caller, false, thread);
    g_active_call = &call;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    record_issue_effect("shadow boundary", "callable boundary established",
                        "uncertain dependency blocks attribution");
    report_preparation(call);
    // The run ends here, and its scenario has to hold this call too.
    record_begin(call);
    record_pause();
    record_end(call);
    stop_shadow("unsupported_dependency", site, reason);
    g_active_call = nullptr;
    std::_Exit(3);
}

void finish_missing_boundary(Call &call, const char *symbol) {
    report_unimplemented(call);
    const std::string name = symbol != nullptr ? symbol : "unknown";
    record_issue_effect("implementation", "reconstructed G function",
                        "missing callable boundary for " + name);
    char reason[256] = {};
    std::snprintf(reason, sizeof reason,
                  "missing reconstructed implementation for %s", name.c_str());
    stop_shadow("missing_implementation", call.site, reason);
}

}  // namespace eu4::shadow
