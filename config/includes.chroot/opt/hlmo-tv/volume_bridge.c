/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "volume_bridge.h"

/* A single fixed, root-written file; no path arguments or write operations. */
static gchar *read_volume(gpointer unused)
{
    gchar *content = NULL;
    gsize length = 0;
    (void) unused;
    if (!g_file_get_contents("/opt/hlmo-tv/extensions/feedback/volume.json", &content, &length, NULL))
        return g_strdup("{}");
    if (length > 1024) {
        g_free(content);
        return g_strdup("{}");
    }
    return content;
}

void hlmo_volume_bridge(JSCContext *ctx)
{
    JSCValue *fn = jsc_value_new_function(ctx, "__hlmoReadVolume",
                                         G_CALLBACK(read_volume), NULL, NULL,
                                         G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadVolume", fn);
    g_object_unref(fn);
}
