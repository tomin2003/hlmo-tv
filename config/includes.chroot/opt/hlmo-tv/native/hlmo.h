/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef HLMO_NATIVE_H
#define HLMO_NATIVE_H

#include <stddef.h>
#include <stdint.h>

#define HLMO_NATIVE_ABI 1
#define HLMO_KEY_COUNT 768 /* Linux KEY_MAX + 1 */
#define HLMO_URL_SIZE 1050

int hlmo_native_abi(void);

/* Callbacks are synchronous and borrowed for the duration of a call.
 * The state owns no callback or Python object. All keys are Linux evdev codes. */
typedef struct hlmo_keys hlmo_keys;
typedef void (*hlmo_emit_fn)(int code, int value);
typedef void (*hlmo_home_fn)(void);
hlmo_keys *hlmo_keys_new(int back, const int *repeatable, size_t count);
void hlmo_keys_free(hlmo_keys *keys);
void hlmo_keys_release(hlmo_keys *keys);
size_t hlmo_keys_active(const hlmo_keys *keys, int *out, size_t capacity);
size_t hlmo_keys_reconcile(hlmo_keys *keys, const int *active, size_t count);
void hlmo_keys_event(hlmo_keys *keys, int raw, int code, int value, double now,
                     double hold, hlmo_emit_fn emit, hlmo_home_fn home);
size_t hlmo_keys_tick(hlmo_keys *keys, double now, double hold,
                      hlmo_emit_fn emit, hlmo_home_fn home);

/* Thread-safe bounded transition queue. Names are copied, not borrowed.
 * An in-flight name remains coalesced until finish. Timeout in milliseconds;
 * -1 waits indefinitely. Queue destruction requires no active callers. */
#define HLMO_TRANSITION_NAME 64
#define HLMO_TRANSITION_LIMIT 32
typedef struct hlmo_transitions hlmo_transitions;
hlmo_transitions *hlmo_transitions_new(void);
void hlmo_transitions_free(hlmo_transitions *queue);
int hlmo_transitions_put(hlmo_transitions *queue, const char *name);
int hlmo_transitions_get(hlmo_transitions *queue, char *out, size_t capacity, int timeout_ms);
void hlmo_transitions_finish(hlmo_transitions *queue, const char *name);

/* In-place nmcli field decoder; returns the number of NUL-terminated fields.
 * Buffer contains a NUL-terminated string; trailing unmatched escape is ignored. */
size_t hlmo_split_fields(char *line);

typedef struct {
    const char *ssid;
    const char *folded;
    int active;
    int signal;
} hlmo_network;
/* Writes up to count selected indices, active/strongest first; SIZE_MAX on error. */
size_t hlmo_unique_networks(const hlmo_network *nets, size_t count, size_t *out);

enum hlmo_storage_mode { HLMO_READ_ONLY, HLMO_INSTALLED, HLMO_PERSISTENT_LIVE, HLMO_STATELESS_LIVE };
int hlmo_classify(int live, const char *root_fs, const char *root_options,
                  const char *upper_source, const char *upper_fs, const char *upper_options);

typedef struct {
    const char *type, *fstype, *label, *uuid;
    int read_only, mounted, nested;
} hlmo_partition;
int hlmo_disk_eligible(const hlmo_partition *disk, const hlmo_partition *parts, size_t count);
int hlmo_partition_eligible(const hlmo_partition *part);

/* Return 0 on success; EINVAL for invalid inputs, ENOSPC for too small an output. */
int hlmo_jellyfin_url(const char *input, char *out, size_t capacity);
int hlmo_schedule_valid(const char *time, const char *date);

typedef struct { int available, level, muted, fixed; } hlmo_volume;
/* Whether to emit a new event identifier. NULL previous means initial observation. */
int hlmo_volume_changed(const hlmo_volume *previous, const hlmo_volume *current, int action);

/* Atomic same-directory replacement. Return an errno value, zero on success.
 * No input buffers or paths retained. Parent directories must already exist. */
int hlmo_atomic_write(const char *path, const void *data, size_t length, unsigned mode, int durable);
/* APT policy installation. Directories are created as needed; enable marker is
 * published only after the policy/pins have been installed successfully. */
int hlmo_update_policy(const char *mode, const char *enabled, const char *policy, const char *pins);

/* Bounded, pure functions for untrusted web content. No filesystem/network I/O. */
int hlmo_media_decision(const char *profiles, const char *kind, const char *value);
#endif
