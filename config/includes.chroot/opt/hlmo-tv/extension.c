/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <wpe/webkit-web-process-extension.h>
#include <gmodule.h>
#include "volume_bridge.h"
#include "native/hlmo.h"

static void free_source(gpointer source, GClosure *closure)
{
    (void)closure;
    g_free(source);
}

static void window_created(WebKitScriptWorld *world, WebKitWebPage *page,
                           WebKitFrame *frame, gpointer source)
{
    JSCContext *ctx = webkit_frame_get_js_context_for_script_world(frame, world);
    JSCValue *result = jsc_context_evaluate(ctx, source, -1);
    g_object_unref(result);
    g_object_unref(ctx);
}

/* No access to files, commands or the manager token from untrusted pages. */
static gboolean media_decision(const gchar *profiles, const gchar *kind,
                               const gchar *value, gpointer unused)
{
    (void)unused;
    return hlmo_media_decision(profiles, kind, value) != 0;
}

static void media_window_created(WebKitScriptWorld *world, WebKitWebPage *page,
                                WebKitFrame *frame, gpointer source)
{
    g_autofree gchar *json = NULL;
    if (!g_file_get_contents("/opt/hlmo-tv/extensions/feedback/media.json", &json, NULL, NULL))
        return;
    g_autoptr(JSCContext) ctx = webkit_frame_get_js_context_for_script_world(frame, world);
    g_autoptr(JSCValue) policy = jsc_value_new_from_json(ctx, json);
    g_autoptr(JSCValue) install = jsc_context_evaluate(ctx, source, -1);
    if (policy && jsc_value_is_function(install)) {
        g_autoptr(JSCValue) decision = jsc_value_new_function(ctx, "hlmoMediaDecision",
            G_CALLBACK(media_decision), NULL, NULL, G_TYPE_BOOLEAN, 3,
            G_TYPE_STRING, G_TYPE_STRING, G_TYPE_STRING);
        g_autoptr(JSCValue) result = jsc_value_function_call(install,
            JSC_TYPE_VALUE, policy, JSC_TYPE_VALUE, decision, G_TYPE_NONE);
    }
}

static void volume_window_created(WebKitScriptWorld *world, WebKitWebPage *page,
                                  WebKitFrame *frame, gpointer source)
{
    if (!webkit_frame_is_main_frame(frame))
        return;
    JSCContext *ctx = webkit_frame_get_js_context_for_script_world(frame, world);
    hlmo_volume_bridge(ctx);
    JSCValue *result = jsc_context_evaluate(ctx, source, -1);
    g_object_unref(result);
    g_object_unref(ctx);
}

G_MODULE_EXPORT void webkit_web_process_extension_initialize(WebKitWebProcessExtension *extension)
{
    gchar *source = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/keyboard.bundle", &source, NULL, NULL))
        g_signal_connect_data(webkit_script_world_get_default(), "window-object-cleared",
                              G_CALLBACK(window_created), source, free_source, 0);
    gchar *media = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/media-policy.js", &media, NULL, NULL))
        g_signal_connect_data(webkit_script_world_get_default(), "window-object-cleared",
                              G_CALLBACK(media_window_created), media, free_source, 0);
    gchar *volume = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/volume.bundle", &volume, NULL, NULL)) {
        /* Keep the native read callback and timer out of external page scripts. */
        WebKitScriptWorld *world = webkit_script_world_new_with_name("hlmo-volume");
        g_signal_connect_data(world, "window-object-cleared",
                              G_CALLBACK(volume_window_created), volume, free_source, 0);
        g_object_set_data_full(G_OBJECT(extension), "hlmo-volume-world", world, g_object_unref);
    }
}
