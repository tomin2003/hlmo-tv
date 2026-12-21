/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _POSIX_C_SOURCE 200809L
#include "hlmo.h"
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

int hlmo_native_abi(void) { return HLMO_NATIVE_ABI; }

size_t hlmo_split_fields(char *line)
{
    if (!line) return 0;
    char *read = line, *write = line;
    size_t count = 1;
    while (*read) {
        if (*read == '\\') {
            if (*++read) *write++ = *read++;
        } else if (*read == ':') {
            *write++ = '\0'; ++read; ++count;
        } else {
            *write++ = *read++;
        }
    }
    *write = '\0';
    return count;
}

static int rank(const hlmo_network *a, const hlmo_network *b)
{
    if (a->active != b->active) return a->active > b->active ? -1 : 1;
    if (a->signal != b->signal) return a->signal > b->signal ? -1 : 1;
    return 0;
}

typedef struct { const hlmo_network *network; size_t index, order; } selected;
static int compare_network(const void *av, const void *bv)
{
    const selected *a = av, *b = bv;
    int difference = rank(a->network, b->network);
    if (!difference) difference = strcmp(a->network->folded, b->network->folded);
    if (!difference && a->order != b->order) difference = a->order < b->order ? -1 : 1;
    return difference;
}

size_t hlmo_unique_networks(const hlmo_network *nets, size_t count, size_t *out)
{
    if (!count) return 0;
    if (!nets || !out || count > SIZE_MAX / sizeof(selected)) return SIZE_MAX;
    selected *best = malloc(count * sizeof(*best));
    if (!best) return SIZE_MAX;
    size_t used = 0;
    for (size_t i = 0; i < count; ++i) {
        if (!nets[i].ssid || !nets[i].folded) { free(best); return SIZE_MAX; }
        size_t j = 0;
        while (j < used && strcmp(best[j].network->ssid, nets[i].ssid)) ++j;
        if (j == used) {
            best[used] = (selected){&nets[i], i, used};
            ++used;
        } else if (rank(&nets[i], best[j].network) < 0) {
            best[j].network = &nets[i];
            best[j].index = i;
        }
    }
    qsort(best, used, sizeof(*best), compare_network);
    for (size_t i = 0; i < used; ++i) out[i] = best[i].index;
    free(best);
    return used;
}

static bool equals(const char *s, const char *v) { return s && strcmp(s, v) == 0; }
static bool has_option(const char *s, const char *value)
{
    if (!s) return false;
    size_t length = strlen(value);
    while (*s) {
        size_t n = strcspn(s, ",");
        if (n == length && !memcmp(s, value, n)) return true;
        s += n;
        if (*s) ++s;
    }
    return false;
}

int hlmo_classify(int live, const char *root_fs, const char *root_options,
                  const char *upper_source, const char *upper_fs, const char *upper_options)
{
    if (!has_option(root_options, "rw")) return HLMO_READ_ONLY;
    if (!live) return HLMO_INSTALLED;
    if (equals(root_fs, "overlay") && upper_source && !strncmp(upper_source, "/dev/", 5)
        && has_option(upper_options, "rw") && upper_fs
        && !equals(upper_fs, "squashfs") && !equals(upper_fs, "iso9660"))
        return HLMO_PERSISTENT_LIVE;
    return HLMO_STATELESS_LIVE;
}

int hlmo_disk_eligible(const hlmo_partition *disk, const hlmo_partition *parts, size_t count)
{
    if (!disk || !equals(disk->type, "disk") || disk->read_only || disk->mounted || (!parts && count))
        return 0;
    for (size_t i = 0; i < count; ++i)
        if (parts[i].nested || parts[i].mounted || equals(parts[i].fstype, "iso9660")
            || equals(parts[i].fstype, "udf") || equals(parts[i].fstype, "swap"))
            return 0;
    return 1;
}

int hlmo_partition_eligible(const hlmo_partition *part)
{
    return part && equals(part->type, "part") && equals(part->fstype, "ext4")
        && equals(part->label, "persistence") && part->uuid && *part->uuid
        && !part->read_only && !part->mounted && !part->nested;
}

static bool ascii_digit(char c) { return c >= '0' && c <= '9'; }
static bool valid_port(const char *port, const char *end)
{
    if (port == end) return false;
    unsigned number = 0;
    for (; port < end; ++port) {
        if (!ascii_digit(*port)) return false;
        number = number*10u + (unsigned)(*port-'0');
        if (number > 65535u) return false;
    }
    return true;
}

int hlmo_jellyfin_url(const char *input, char *out, size_t capacity)
{
    if (!input || !out || !capacity) return EINVAL;
    size_t length = strnlen(input, 1025);
    if (!length || length > 1024) return EINVAL; /* wrapper enforces 256 Unicode characters */
    for (const unsigned char *p = (const unsigned char *)input; *p; ++p)
        if (*p <= 32 || *p == 127 || *p == '?' || *p == '#' || *p == '\\') return EINVAL;
    const char *scheme = "http", *host = input;
    const char *sep = strstr(input, "://");
    bool bare = !sep;
    if (sep) {
        size_t n = (size_t)(sep-input);
        if (n == 4 && !strncasecmp(input, "http", n)) scheme = "http";
        else if (n == 5 && !strncasecmp(input, "https", n)) scheme = "https";
        else return EINVAL;
        host = sep+3;
    }
    const char *end = host + strcspn(host, "/");
    if (end == host || memchr(host, '@', (size_t)(end-host))) return EINVAL;
    const char *port = NULL, *hostname_end = end;
    bool ipv6 = *host == '[';
    if (ipv6) {
        const char *close = memchr(host, ']', (size_t)(end-host));
        if (!close || close == host+1) return EINVAL;
        char addr[INET6_ADDRSTRLEN];
        size_t n = (size_t)(close-host-1);
        if (n >= sizeof(addr)) return EINVAL;
        memcpy(addr, host+1, n); addr[n] = '\0';
        struct in6_addr v6;
        if (inet_pton(AF_INET6, addr, &v6) != 1) return EINVAL;
        if (close+1 < end) { if (close[1] != ':') return EINVAL; port=close+2; }
    } else {
        const char *colon = memchr(host, ':', (size_t)(end-host));
        if (colon) { hostname_end = colon; port = colon+1; }
        if (host == hostname_end || memchr(host, '[', (size_t)(hostname_end-host))
            || memchr(host, ']', (size_t)(hostname_end-host))) return EINVAL;
    }
    if (port && !valid_port(port, end)) return EINVAL;
    bool default_port = false;
    if (bare && !ipv6 && !port && (size_t)(end-host) < INET_ADDRSTRLEN) {
        char addr[INET_ADDRSTRLEN]; struct in_addr v4;
        size_t n = (size_t)(end-host);
        memcpy(addr, host, n); addr[n] = '\0';
        default_port = inet_pton(AF_INET, addr, &v4) == 1;
    }
    size_t path_len = strlen(end);
    while (path_len && end[path_len-1] == '/') --path_len;
    bool web = path_len >= 4 && !memcmp(end+path_len-4, "/web", 4);
    int needed = snprintf(out, capacity, "%s://%.*s%s%.*s%s/", scheme, (int)(end-host), host,
                          default_port ? ":8096" : "", (int)path_len, end, web ? "" : "/web");
    return needed < 0 || (size_t)needed >= capacity ? ENOSPC : 0;
}

static int number(const char *p, size_t n)
{
    int result = 0;
    for (size_t i = 0; i < n; ++i) {
        if (!ascii_digit(p[i])) return -1;
        result = result*10 + p[i]-'0';
    }
    return result;
}

int hlmo_schedule_valid(const char *time, const char *date)
{
    if (!time || strlen(time) != 5 || time[2] != ':') return 0;
    int hour = number(time, 2), minute = number(time+3, 2);
    if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return 0;
    if (!date) return 1;
    if (strlen(date) != 10 || date[4] != '-' || date[7] != '-') return 0;
    int y = number(date, 4), m = number(date+5, 2), d = number(date+8, 2);
    static const int days[] = {31,28,31,30,31,30,31,31,30,31,30,31};
    if (y < 1 || m < 1 || m > 12 || d < 1) return 0;
    return d <= days[m-1] + (m == 2 && y%4 == 0 && (y%100 != 0 || y%400 == 0));
}

int hlmo_volume_changed(const hlmo_volume *previous, const hlmo_volume *current, int action)
{
    if (!current) return 0;
    return action || (previous && previous->available &&
        (previous->level != current->level || previous->muted != current->muted || previous->fixed != current->fixed));
}
