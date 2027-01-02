#ifndef EU4_SHADOW_CORE_H
#define EU4_SHADOW_CORE_H

// Backend-neutral reconstructed-shadow orchestration.
//
// Call lifecycle, observer admission, object identity/tombstone tracking,
// the engine master contract and generic missing/uncertain boundary evidence
// live here. GL-specific contexts, drawable, capabilities, state creation and
// resource readback belong to the backend adapter.

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>
#include <type_traits>
#include <vector>

#include "live/readable_range.h"
#include "live/shadow_contract.h"

namespace eu4::shadow {

inline constexpr std::size_t kBoundaryInputLimit = 16u << 20;

struct MappedObject {
    void *object = nullptr;
    void *shadow = nullptr;
    uint32_t kind = 0;
    void *aux = nullptr;
    void (*destroy_aux)(void *) = nullptr;
    std::vector<uint8_t> auxiliary;
    std::vector<uint8_t> last_o;
};

struct ReleasedObject {
    void *object = nullptr;
    uint32_t kind = 0;
    void *shadow = nullptr;
};

struct StaleBinding {
    std::size_t offset = 0;
    uint32_t kind = 0;
    void *o_object = nullptr;
    void *g_shadow = nullptr;
};

enum class ArgumentType : uint8_t {
    None = 0,
    Pointer,
    Signed,
    Unsigned,
    Float,
};

struct Call {
    int site = -1;
    uint64_t invocation = 0;
    uint64_t thread = 0;
    uint64_t caller_rva = 0;
    uint64_t args[6] = {};
    bool nested = false;
    bool dispatched = false;
    bool dispatch_failure = false;
    bool outcome_reported = false;
    uint8_t argument_types[6] = {};
    uint64_t parent = 0;
    uint64_t nested_invocation = 0;
    uint64_t nested_parent = 0;
    std::vector<uint8_t> snapshot[4];
    std::vector<uint8_t> original_target;  // draw target before the original
    bool input_null[4] = {};
    void *shadow_objects[8] = {};
    std::vector<void *> object_array[2];
    void *original_master = nullptr;
    uint64_t return_value = 0;
    bool has_return = false;
    std::size_t original_master_size = 0;
    std::vector<uint8_t> original_master_before;
    uint32_t missing_fields = 0;
    uint32_t required_fields = 0;
    const char *contract = nullptr;
    std::string contract_evidence;
};

struct Site {
    const char *selector = nullptr;
    const char *symbol = nullptr;
    uint32_t entry_rva = 0;
    uint32_t hook_rva = 0;
    void *original = nullptr;
};

struct ObserverApi {
    int (*started)(const char *installed, const char *hooks) = nullptr;
    int (*entered)(int site, uint64_t *invocation, uint64_t thread,
                   uint64_t caller, int nested, uint64_t parent) = nullptr;
    void (*left)(const char *selector, uint64_t invocation) = nullptr;
    void (*outcome)(uint64_t invocation, int outcome) = nullptr;
    void (*issue)(const char *kind, const char *selector, uint32_t entry_rva,
                  uint64_t invocation, uint64_t parent, uint64_t thread,
                  uint64_t caller, const char *reason, const char *detail) = nullptr;
    int (*presented)(const void *g_pixels, size_t g_size, uint32_t width,
                     uint32_t height, const char *digest, uint64_t invocation,
                     char *o_digest, size_t o_digest_size,
                     uint32_t *o_width, uint32_t *o_height) = nullptr;
    void (*context)(void *context) = nullptr;
    void (*incomplete)(const char *reason) = nullptr;
    // Appends one replay scenario record; absent outside a recorded run.
    void (*record)(int tag, const uint64_t *words, size_t count,
                   const void *payload, size_t size) = nullptr;
    // Replay only: the recorded original observation of one kind, in order. A
    // missing one, or one of another than the expected size, ends the replay.
    int (*recall)(int kind, size_t expected, const void **data, size_t *size) = nullptr;
};

// Implemented by the one graphics backend linked with this core.
struct Call;
extern const std::size_t kBackendMasterExtent;
bool backend_begin_scope(void **saved);
bool backend_end_scope(void *saved);
void backend_arm_reconstruction();
void backend_disarm_reconstruction();
const char *backend_reconstruction_reason();
bool backend_owns_object(uint32_t kind);
void backend_on_release(void *object, uint32_t kind, void *shadow);

extern std::vector<Site> g_sites;
extern ObserverApi g_observer;
extern bool g_stopped;
extern uint64_t g_image_base;
extern uint64_t g_sequence;
extern std::atomic<uint64_t> g_owner_thread_id;
extern std::vector<MappedObject> g_objects;
extern std::vector<ReleasedObject> g_released;
extern std::vector<StaleBinding> g_stale_bindings;
extern std::vector<uint8_t> g_master;
extern void *g_shadow_master;

extern thread_local int g_shadow_phase;
extern thread_local uint64_t g_shadow_parent;
extern thread_local int g_shadow_call_depth;
extern thread_local uint64_t g_thread_token;
extern thread_local uint64_t g_current_caller_rva;
extern thread_local Call *g_active_call;
extern thread_local std::string g_issue_expected;
extern thread_local std::string g_issue_actual;
extern thread_local bool g_issue_missing_producer;

void observer_emit_issue(const char *kind, int site, const char *reason);
bool discrepancy_kind(const char *kind);
void stop_shadow(const char *kind, int site, const char *reason);
[[noreturn]] void stop_isolation_failure(const char *kind, int site, const char *reason);
[[noreturn]] void stop_restoration_failure(int site, const char *reason);
// Recording keeps every input range an adapter validates, re-reads them after
// the original ran and keeps whatever else was observed from the original.
void record_begin(const Call &call);
void record_pause();
void record_original_done(const Call &call);
void record_end(const Call &call);
void record_value(int kind, const void *data, std::size_t size);
bool recall_value(int kind, std::vector<uint8_t> &out, std::size_t expected = 0);

uint64_t caller_rva(const void *address);
uint64_t current_thread_id();
bool is_shadow_owner(uint64_t thread);
bool admit_call(int site, uint64_t thread, uint64_t caller, bool nested,
                uint64_t parent, uint64_t *invocation);
void initialize_call(Call &call, int site, uint64_t invocation, uint64_t caller,
                     bool nested, uint64_t thread);
void report_outcome(Call &call, int outcome);
void report_dispatch(Call &call);
void report_preparation(Call &call);
void report_unimplemented(Call &call);
void notify_left(Call &call);

MappedObject *find_mapping(void *object);
MappedObject *add_mapping(void *object, uint32_t kind, void *shadow,
                          std::vector<uint8_t> auxiliary = {});
void remove_mapping(void *object);
void destroy_mapping_object(void *object, bool free_shadow);
void release_mapping(void *object, bool free_shadow);
bool has_released_identity(const void *object, uint32_t kind);
void remember_stale_binding_at(std::size_t offset, uint32_t kind, void *object,
                               void *shadow);

void record_issue_effect(const char *effect, const std::string &expected,
                         const std::string &actual);
void record_issue_effect_bytes(const char *effect, const void *expected,
                               const void *actual, std::size_t size);
void record_first_difference(const char *effect, const void *original,
                             const void *candidate, std::size_t size);
void sync_object_external(MappedObject &mapping, const void *original,
                          std::size_t size, std::size_t begin, std::size_t end);
void commit_object_o(MappedObject &mapping, const void *original, std::size_t size);
void *shadow_allocate(std::size_t size);
uint32_t load_u32(const void *base, std::size_t offset);
void *load_pointer(const void *base, std::size_t offset);
void snapshot_bytes(Call &call, int index, const void *data, std::size_t size);
void snapshot_master_input(Call &call, int index, const void *master);
bool snapshot_boundary_input(Call &call, int index, const void *data,
                             std::size_t bytes, const char *what);
void finish_missing_boundary(Call &call, const char *symbol);
[[noreturn]] void uncertain_boundary(int site, uint64_t caller, const char *reason);

template <typename T>
void record_argument(Call &call, std::size_t index, T value) {
    if (index >= 6) return;
    if constexpr (std::is_pointer_v<T>) {
        call.args[index] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(value));
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Pointer);
    } else if constexpr (std::is_floating_point_v<T>) {
        if constexpr (sizeof(T) == 4) {
            std::uint32_t bits = 0;
            std::memcpy(&bits, &value, sizeof bits);
            call.args[index] = bits;
        } else if constexpr (sizeof(T) == 8) {
            std::uint64_t bits = 0;
            std::memcpy(&bits, &value, sizeof bits);
            call.args[index] = bits;
        }
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Float);
    } else if constexpr (std::is_signed_v<T>) {
        call.args[index] = static_cast<uint64_t>(static_cast<int64_t>(value));
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Signed);
    } else {
        call.args[index] = static_cast<uint64_t>(value);
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Unsigned);
    }
}

template <typename T>
uint64_t result_word(T value) {
    if constexpr (std::is_pointer_v<T>)
        return static_cast<uint64_t>(reinterpret_cast<uintptr_t>(value));
    else if constexpr (std::is_integral_v<T> || std::is_enum_v<T>)
        return static_cast<uint64_t>(value);
    else
        return 0;
}

template <typename Prepare, typename Finish, typename R, typename... Args>
R call_site(int site, uint64_t caller, Prepare prepare, Finish finish,
            R (*original)(Args...), Args... args) {
    const uint64_t thread = current_thread_id();
    if (!is_shadow_owner(thread)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("shadow entry occurred on a non-owner thread");
        if constexpr (std::is_void_v<R>) {
            original(args...);
            return;
        } else {
            return original(args...);
        }
    }
    const bool stopped_top = g_stopped && g_shadow_call_depth == 0;
    const bool nested = !stopped_top &&
        (g_shadow_call_depth != 0 || g_shadow_phase != 0);
    const uint64_t parent = nested ? g_shadow_parent : 0;
    uint64_t invocation = 0;
    if (!admit_call(site, thread, caller, nested, parent, &invocation)) {
        if constexpr (std::is_void_v<R>) {
            original(args...);
            return;
        } else {
            return original(args...);
        }
    }
    if (stopped_top) {
        Call call;
        initialize_call(call, site, invocation, caller, false, thread);
        if constexpr (std::is_void_v<R>) {
            original(args...);
            notify_left(call);
            return;
        } else {
            R result = original(args...);
            notify_left(call);
            return result;
        }
    }
    if (nested) {
        Call call;
        const uint64_t previous_parent = g_shadow_parent;
        initialize_call(call, site, invocation, caller, true, thread);
        g_shadow_parent = call.invocation;
        if constexpr (std::is_void_v<R>) {
            original(args...);
            g_shadow_parent = previous_parent;
            report_outcome(call, EU4_SHADOW_OUTCOME_NESTED);
            notify_left(call);
            return;
        } else {
            R result = original(args...);
            g_shadow_parent = previous_parent;
            report_outcome(call, EU4_SHADOW_OUTCOME_NESTED);
            notify_left(call);
            return result;
        }
    }
    Call call;
    initialize_call(call, site, invocation, caller, false, thread);
    g_current_caller_rva = caller;
    g_shadow_parent = call.invocation;
    g_active_call = &call;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    {
        std::size_t index = 0;
        (record_argument(call, index++, args), ...);
    }
    ++g_shadow_call_depth;
    g_shadow_phase = 1;
    record_begin(call);
    const bool prepared = prepare(call);
    record_pause();
    const bool preparation_failed = !prepared || g_stopped;
    if (preparation_failed) {
        if (!g_stopped)
            stop_shadow("missing_harness_input", site,
                        "reconstructed preparation refused");
        report_preparation(call);
    }
    if constexpr (std::is_void_v<R>) {
        original(args...);
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        record_original_done(call);
        if (!preparation_failed && prepared && !g_stopped) finish(call);
        if (call.dispatched) report_dispatch(call);
        else if (!call.outcome_reported) report_preparation(call);
        record_end(call);
        g_active_call = nullptr;
        notify_left(call);
        return;
    } else {
        R result = original(args...);
        call.return_value = result_word(result);
        call.has_return = true;
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        record_original_done(call);
        if (!preparation_failed && prepared && !g_stopped) finish(call, result);
        if (call.dispatched) report_dispatch(call);
        else if (!call.outcome_reported) report_preparation(call);
        record_end(call);
        g_active_call = nullptr;
        notify_left(call);
        return result;
    }
}

template <typename Body>
bool run_reconstructed(Call &call, const char *kind, Body body, bool graphics = true) {
    if (g_stopped) return false;
    void *saved = nullptr;
    if (graphics && !backend_begin_scope(&saved)) return false;
    call.dispatched = true;
    backend_arm_reconstruction();
    const std::size_t master_size = call.original_master_size != 0
        ? call.original_master_size : kBackendMasterExtent;
    std::vector<uint8_t> original_master_before;
    if (call.original_master != nullptr && master_size != 0 &&
        eu4_live_range_readable(call.original_master, master_size))
        original_master_before.assign(
            static_cast<const uint8_t *>(call.original_master),
            static_cast<const uint8_t *>(call.original_master) + master_size);
    bool ok = false;
    try {
        body(call);
        if (call.original_master != nullptr && master_size != 0 &&
            original_master_before.size() == master_size &&
            (!eu4_live_range_readable(call.original_master, master_size) ||
             std::memcmp(original_master_before.data(), call.original_master,
                         master_size) != 0))
            stop_isolation_failure("isolation_failure", call.site,
                                   "reconstructed execution modified the original master");
        ok = !g_stopped;
    } catch (...) {
        const char *reason = backend_reconstruction_reason();
        stop_shadow(kind, call.site,
                    reason != nullptr && reason[0] != '\0'
                        ? reason : "reconstructed entry refused");
    }
    backend_disarm_reconstruction();
    if (graphics && !backend_end_scope(saved)) {
        call.dispatch_failure = true;
        ok = false;
    }
    if (!ok) call.dispatch_failure = true;
    return ok;
}

}  // namespace eu4::shadow

#endif
