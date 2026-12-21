/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "volume_bridge.h"
#include <stdio.h>

/* Only fixed, root-written files; no path arguments or write operations exposed to JS. */
static gchar *read_feedback(const char *path)
{
    FILE *file = fopen(path, "rb");
    if (!file) return g_strdup("{}");
    gchar content[1025];
    size_t length = fread(content, 1, sizeof(content), file);
    gboolean invalid = ferror(file) || length >= sizeof(content);
    if (fclose(file) != 0) invalid = TRUE;
    return invalid ? g_strdup("{}") : g_strndup(content, length);
}

static gchar *read_volume(gpointer unused)
{
    (void)unused;
    return read_feedback("/opt/hlmo-tv/extensions/feedback/volume.json");
}

static gchar *read_clock(gpointer unused)
{
    (void)unused;
    return read_feedback("/opt/hlmo-tv/extensions/feedback/clock.json");
}

void hlmo_volume_bridge(JSCContext *ctx)
{
    JSCValue *fn = jsc_value_new_function(ctx, "__hlmoReadVolume",
                                         G_CALLBACK(read_volume), NULL, NULL,
                                         G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadVolume", fn);
    g_object_unref(fn);
    fn = jsc_value_new_function(ctx, "__hlmoReadClock", G_CALLBACK(read_clock),
                                NULL, NULL, G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadClock", fn);
    g_object_unref(fn);
}
