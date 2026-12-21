/* SPDX-License-Identifier: GPL-3.0-or-later */
#define _POSIX_C_SOURCE 200809L
#include "hlmo.h"
#include <stdbool.h>
#include <ctype.h>
#include <string.h>
#include <strings.h>

enum {
    AVC_BASE = 1u<<0, AVC_MAIN = 1u<<1, AVC_HIGH = 1u<<2,
    HEVC_MAIN = 1u<<3, HEVC_10 = 1u<<4, VP8 = 1u<<5, VP9_0 = 1u<<6,
    VP9_2 = 1u<<7, AV1_8 = 1u<<8, AV1_10 = 1u<<9, MPEG2 = 1u<<10
};
#define AVC (AVC_BASE | AVC_MAIN | AVC_HIGH)
#define HEVC (HEVC_MAIN | HEVC_10)
#define VP9 (VP9_0 | VP9_2)
#define AV1 (AV1_8 | AV1_10)

typedef struct { const char *name; unsigned mask; } entry;
static const entry profile_names[] = {
    {"h264-baseline", AVC_BASE}, {"h264-main", AVC_MAIN}, {"h264-high", AVC_HIGH},
    {"hevc-main", HEVC_MAIN}, {"hevc-main10", HEVC_10}, {"vp8", VP8},
    {"vp9-0", VP9_0}, {"vp9-2", VP9_2}, {"av1-8", AV1_8}, {"av1-10", AV1_10}, {"mpeg2-main", MPEG2}
};
static const entry groups[] = {
    {"h264", AVC}, {"hevc", HEVC}, {"vp8", VP8}, {"vp9", VP9}, {"av1", AV1}, {"mpeg2video", MPEG2}
};

static unsigned mask_for(const entry *entries, size_t count, const char *s, size_t length)
{
    for (size_t i = 0; i < count; ++i)
        if (strlen(entries[i].name) == length && !memcmp(entries[i].name, s, length))
            return entries[i].mask;
    return 0;
}

static unsigned profile_mask(const char *s)
{
    unsigned mask = 0;
    while (*s) {
        size_t n = strcspn(s, ",");
        mask |= mask_for(profile_names, sizeof(profile_names)/sizeof(*profile_names), s, n);
        s += n;
        if (*s) ++s;
    }
    return mask;
}

static int decimal(const char *text)
{
    if (!text || !*text) return -1;
    int value = 0;
    for (; *text; ++text) {
        if (*text < '0' || *text > '9' || value > 1000) return -1;
        value = value*10 + *text-'0';
    }
    return value;
}

static bool token_supported(unsigned mask, const char *text, size_t len)
{
    while (len && isspace((unsigned char)*text)) { ++text; --len; }
    while (len && isspace((unsigned char)text[len-1])) --len;
    char token[256];
    if (!len || len >= sizeof(token)) return false;
    for (size_t i = 0; i < len; ++i) token[i] = (char)tolower((unsigned char)text[i]);
    token[len] = '\0';
    char *parts[4] = {token, NULL, NULL, NULL};
    size_t count = 1;
    for (char *p = token; *p; ++p) {
        if (*p == '.') {
            *p = '\0';
            if (count == 4) break;
            parts[count++] = p+1;
        }
    }
    const char *codec = parts[0], *profile = parts[1], *depth = parts[3];
    unsigned required = 0;
    if (!strcmp(codec,"avc1") || !strcmp(codec,"avc3")) {
        if (!profile || !*profile) required = AVC;
        else if (!strncmp(profile,"42",2)) required = AVC_BASE;
        else if (!strncmp(profile,"4d",2)) required = AVC_MAIN;
        else if (!strncmp(profile,"64",2)) required = AVC_HIGH;
    } else if (!strcmp(codec,"hvc1") || !strcmp(codec,"hev1")) {
        if (!profile || !*profile) required = HEVC;
        else if (!strcmp(profile,"1")) required = HEVC_MAIN;
        else if (!strcmp(profile,"2")) required = HEVC_10;
    } else if (!strcmp(codec,"vp09") || !strcmp(codec,"vp9")) {
        if (!profile || (decimal(profile)==0 && (!depth || !*depth || decimal(depth)==8))) required = VP9_0;
        else if (decimal(profile)==2 && (!depth || !*depth || decimal(depth)==10)) required = VP9_2;
    } else if (!strcmp(codec,"av01")) {
        if (!profile || !*profile || decimal(profile)==0) {
            int bits = !depth || !*depth ? 8 : decimal(depth);
            if (bits==8) required=AV1_8;
            else if (bits==10) required=AV1_10;
        }
    } else if (!strcmp(codec,"vp8") || !strcmp(codec,"vp08")) required = VP8;
    else if (!strcmp(codec,"mp2v")) required = MPEG2;
    else {
        static const char *const audio[] = {"mp4a","opus","vorbis","flac","ac-3","ec-3","alac","mp3","aac"};
        for (size_t i=0; i<sizeof(audio)/sizeof(*audio); ++i)
            if (!strcmp(codec,audio[i])) return true;
    }
    return (mask & required) != 0;
}

static bool mime_blocked(unsigned mask, const char *s)
{
    while (isspace((unsigned char)*s)) ++s;
    if (strncasecmp(s,"video/",6)) return false;
    /* Only the codecs parameter constrains playback; leave other MIME
     * semantics to WebKit. Quotes and comma separation mirror the JS fixture. */
    for (const char *p = strchr(s,';'); p; p = strchr(p,';')) {
        ++p;
        while (isspace((unsigned char)*p)) ++p;
        if (strncasecmp(p,"codecs",6)) continue;
        p += 6;
        while (isspace((unsigned char)*p)) ++p;
        if (*p != '=') continue;
        ++p;
        while (isspace((unsigned char)*p)) ++p;
        const char *end;
        if (*p == '"' || *p == '\'') {
            end = strchr(p+1,*p);
            if (!end || end==p+1) return false;
            ++p;
        } else {
            end = p;
            while (*end && *end!=';' && !isspace((unsigned char)*end)) ++end;
            if (end==p) return false;
        }
        for (;;) {
            const char *comma = memchr(p,',',(size_t)(end-p));
            const char *stop = comma ? comma : end;
            if (!token_supported(mask,p,(size_t)(stop-p))) return true;
            if (!comma) return false;
            p = comma+1;
        }
    }
    return false;
}

int hlmo_media_decision(const char *profiles, const char *kind, const char *value)
{
    if (!profiles || !kind || !value || strnlen(profiles,513)>512 || strnlen(kind,9)>8
        || strnlen(value,8193)>8192) return 0;
    unsigned mask = profile_mask(profiles);
    if (!strcmp(kind,"group"))
        return !!(mask & mask_for(groups,sizeof(groups)/sizeof(*groups),value,strlen(value)));
    if (!strcmp(kind,"token")) return token_supported(mask,value,strlen(value));
    if (!strcmp(kind,"blocked")) return mime_blocked(mask,value);
    return 0;
}
