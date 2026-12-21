/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "hlmo.h"
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    int code;
    double since, next_repeat;
    bool escaped, capped;
} press;

struct hlmo_keys {
    int back;
    bool repeatable[HLMO_KEY_COUNT];
    int raw[HLMO_KEY_COUNT]; /* insertion order, like the original map */
    press presses[HLMO_KEY_COUNT];
    size_t count;
};

static bool valid(int code) { return code >= 0 && code < HLMO_KEY_COUNT; }

hlmo_keys *hlmo_keys_new(int back, const int *repeatable, size_t count)
{
    if (!valid(back) || (!repeatable && count) || count > HLMO_KEY_COUNT)
        return NULL;
    hlmo_keys *keys = calloc(1, sizeof(*keys));
    if (!keys) return NULL;
    keys->back = back;
    for (size_t i = 0; i < count; ++i) {
        if (!valid(repeatable[i])) { free(keys); return NULL; }
        keys->repeatable[repeatable[i]] = true;
    }
    return keys;
}

void hlmo_keys_free(hlmo_keys *keys) { free(keys); }
void hlmo_keys_release(hlmo_keys *keys) { if (keys) keys->count = 0; }

size_t hlmo_keys_active(const hlmo_keys *keys, int *out, size_t capacity)
{
    if (!keys) return 0;
    size_t count = keys->count < capacity ? keys->count : capacity;
    if (out && count) memcpy(out, keys->raw, count * sizeof(*out));
    return keys->count;
}

size_t hlmo_keys_reconcile(hlmo_keys *keys, const int *active, size_t count)
{
    if (!keys || (!active && count)) return 0;
    bool present[HLMO_KEY_COUNT] = {false};
    for (size_t i = 0; i < count; ++i)
        if (valid(active[i])) present[active[i]] = true;
    size_t old = keys->count, kept = 0;
    for (size_t i = 0; i < old; ++i)
        if (present[keys->raw[i]]) keys->raw[kept++] = keys->raw[i];
    keys->count = kept;
    return old - kept;
}

static void pulse(int code, hlmo_emit_fn emit)
{
    if (emit) { emit(code, 1); emit(code, 0); }
}

void hlmo_keys_event(hlmo_keys *keys, int raw, int code, int value, double now,
                     double hold, hlmo_emit_fn emit, hlmo_home_fn home)
{
    if (!keys || !valid(raw) || !valid(code)) return;
    size_t i = 0;
    while (i < keys->count && keys->raw[i] != raw) ++i;
    if (value == 1 && i == keys->count) {
        if (keys->count == HLMO_KEY_COUNT) return;
        bool duplicate = false;
        for (size_t j = 0; j < keys->count; ++j)
            if (keys->presses[keys->raw[j]].code == code) duplicate = true;
        keys->raw[keys->count++] = raw;
        keys->presses[raw] = (press){.code = code, .since = now, .next_repeat = now + .50};
        if (code != keys->back && !duplicate) pulse(code, emit);
    } else if (value == 0 && i < keys->count) {
        press p = keys->presses[raw];
        memmove(keys->raw + i, keys->raw + i + 1, (keys->count-i-1)*sizeof(*keys->raw));
        --keys->count;
        if (p.code == keys->back && !p.escaped) {
            if (now - p.since >= hold) { if (home) home(); }
            else pulse(p.code, emit);
        }
    }
}

size_t hlmo_keys_tick(hlmo_keys *keys, double now, double hold,
                      hlmo_emit_fn emit, hlmo_home_fn home)
{
    if (!keys) return 0;
    bool repeated[HLMO_KEY_COUNT] = {false};
    size_t capped = 0;
    for (size_t i = 0; i < keys->count; ++i) {
        press *p = &keys->presses[keys->raw[i]];
        if (p->code == keys->back && !p->escaped && now-p->since >= hold) {
            p->escaped = true;
            if (home) home();
        } else if (keys->repeatable[p->code] && now-p->since >= 4.0) {
            if (!p->capped) { p->capped = true; ++capped; }
        } else if (keys->repeatable[p->code] && now >= p->next_repeat) {
            p->next_repeat = now + 1.0/6.0;
            if (!repeated[p->code]) {
                repeated[p->code] = true;
                pulse(p->code, emit);
            }
        }
    }
    return capped;
}
