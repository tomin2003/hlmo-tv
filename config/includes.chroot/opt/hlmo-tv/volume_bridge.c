/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "volume_bridge.h"
#include <stdio.h>

/* A single fixed, root-written file; no path arguments or write operations. */
static gchar *read_volume(gpointer unused)
{
    (void)unused;
    FILE *file = fopen("/opt/hlmo-tv/extensions/feedback/volume.json", "rb");
    if (!file) return g_strdup("{}");
    gchar content[1025];
    size_t length = fread(content, 1, sizeof(content), file);
    gboolean invalid = ferror(file) || length >= sizeof(content);
    if (fclose(file) != 0) invalid = TRUE;
    return invalid ? g_strdup("{}") : g_strndup(content, length);
}

void hlmo_volume_bridge(JSCContext *ctx)
{
    JSCValue *fn = jsc_value_new_function(ctx, "__hlmoReadVolume",
                                         G_CALLBACK(read_volume), NULL, NULL,
                                         G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadVolume", fn);
    g_object_unref(fn);
}
