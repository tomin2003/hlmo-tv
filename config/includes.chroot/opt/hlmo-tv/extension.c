/* SPDX-License-Identifier: GPL-3.0-or-later */
#include <wpe/webkit-web-process-extension.h>
#include <gmodule.h>
#include "volume_bridge.h"
#include "power_wait.h"

#define POWER_PATH "/opt/hlmo-tv/extensions/feedback/power.json"

static gchar *read_power(gpointer unused)
{
    gchar *content = NULL;
    (void) unused;
    if (!g_file_get_contents(POWER_PATH, &content, NULL, NULL))
        return g_strdup("");
    return content;
}

static gboolean park_page(gpointer data)
{
    guint revision = GPOINTER_TO_UINT(data);
    if (power_current(POWER_PATH, revision)) {
        g_printerr("HLMO:painted:%u\n", revision);
        power_wait(POWER_PATH, revision, 50000);
        /* Standby can outlast the normal menu timeout. Keep checking the
         * launcher-owned revision until wake, shutdown or overlay removal. */
        if (power_current(POWER_PATH, revision))
            return G_SOURCE_CONTINUE;
    }
    return G_SOURCE_REMOVE;
}

/* Return from the frame callback before parking WebKit's main loop. */
static void power_painted(gint revision, gboolean working, gpointer unused)
{
    (void) unused;
    if (revision <= 0 || !power_current(POWER_PATH, (guint) revision))
        return;
    if (working)
        g_timeout_add(20, park_page, GUINT_TO_POINTER((guint) revision));
    else
        g_printerr("HLMO:painted:%u\n", (guint) revision);
}

static void power_pointer(gint revision, gint row, gpointer unused)
{
    (void) unused;
    if (revision > 0 && row >= 0 && row <= 3 && power_current(POWER_PATH, (guint) revision))
        g_printerr("HLMO:power-pointer:%u:%u\n", (guint) revision, (guint) row);
}

/* Only the fixed, validated theme name and power visibility cross into the
 * isolated input world. No launcher API, credentials or input injection. */
static gchar *read_input_theme(gpointer unused)
{
    gchar *content = NULL;
    gsize length = 0;
    (void) unused;
    if (!g_file_get_contents("/opt/hlmo-tv/extensions/feedback/input-theme",
                             &content, &length, NULL))
        return g_strdup("classic");
    if (length > 32) {
        g_free(content);
        return g_strdup("classic");
    }
    return content;
}

static gchar *read_input_sounds(gpointer unused)
{
    gchar *content = NULL;
    (void) unused;
    if (!g_file_get_contents("/opt/hlmo-tv/extensions/feedback/input-sounds",
                             &content, NULL, NULL))
        return g_strdup("off");
    if (g_strcmp0(content, "normal") && g_strcmp0(content, "quiet") &&
        g_strcmp0(content, "off")) {
        g_free(content);
        return g_strdup("off");
    }
    return content;
}

static gboolean input_power_visible(gpointer unused)
{
    (void) unused;
    return g_file_test(POWER_PATH, G_FILE_TEST_EXISTS);
}

static gboolean input_power_interactive(gpointer unused)
{
    g_autofree gchar *content = read_power(unused);
    // The launcher writes the fixed boolean as the final JSON field.
    return g_str_has_suffix(content, "\"working\":false}");
}

static void input_window_created(WebKitScriptWorld *world, WebKitWebPage *page,
                                 WebKitFrame *frame, gpointer source)
{
    g_autoptr(JSCContext) ctx = webkit_frame_get_js_context_for_script_world(frame, world);
    g_autoptr(JSCValue) theme = jsc_value_new_function(ctx, "__hlmoReadInputTheme",
        G_CALLBACK(read_input_theme), NULL, NULL, G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadInputTheme", theme);
    g_autoptr(JSCValue) sounds = jsc_value_new_function(ctx, "__hlmoReadInputSounds",
        G_CALLBACK(read_input_sounds), NULL, NULL, G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadInputSounds", sounds);
    g_autoptr(JSCValue) power = jsc_value_new_function(ctx, "__hlmoInputPowerVisible",
        G_CALLBACK(input_power_visible), NULL, NULL, G_TYPE_BOOLEAN, 0);
    jsc_context_set_value(ctx, "__hlmoInputPowerVisible", power);
    g_autoptr(JSCValue) interactive = jsc_value_new_function(ctx, "__hlmoInputPowerInteractive",
        G_CALLBACK(input_power_interactive), NULL, NULL, G_TYPE_BOOLEAN, 0);
    jsc_context_set_value(ctx, "__hlmoInputPowerInteractive", interactive);
    g_autoptr(JSCValue) cursor = jsc_value_new_boolean(ctx,
        g_strcmp0(g_getenv("HLMO_SOFTWARE_CURSOR"), "1") == 0);
    jsc_context_set_value(ctx, "__hlmoSoftwareCursor", cursor);
    g_autoptr(JSCValue) result = jsc_context_evaluate(ctx, source, -1);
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
        g_autoptr(JSCValue) result = jsc_value_function_call(install, JSC_TYPE_VALUE, policy, G_TYPE_NONE);
    }
}

/* Only fixed activity signals leave the isolated script world. The launcher
 * already drains Cog's stderr. No writable files or browser API token needed. */
static void playback(gboolean active, gpointer unused)
{
    (void) unused;
    g_printerr("HLMO:media:%d\n", active ? 1 : 0);
}

static gchar *read_idle(gpointer unused)
{
    gchar *content = NULL;
    (void) unused;
    if (!g_file_get_contents("/opt/hlmo-tv/extensions/feedback/idle.json", &content, NULL, NULL))
        return g_strdup("{}");
    return content;
}

static void protection_created(WebKitScriptWorld *world, WebKitWebPage *page,
                               WebKitFrame *frame, gpointer source)
{
    g_autoptr(JSCContext) ctx = webkit_frame_get_js_context_for_script_world(frame, world);
    g_autoptr(JSCValue) report = jsc_value_new_function(ctx, "__hlmoPlayback",
        G_CALLBACK(playback), NULL, NULL, G_TYPE_NONE, 1, G_TYPE_BOOLEAN);
    jsc_context_set_value(ctx, "__hlmoPlayback", report);
    g_autoptr(JSCValue) power = jsc_value_new_function(ctx, "__hlmoReadPower",
        G_CALLBACK(read_power), NULL, NULL, G_TYPE_STRING, 0);
    jsc_context_set_value(ctx, "__hlmoReadPower", power);
    if (webkit_frame_is_main_frame(frame)) {
        g_autoptr(JSCValue) painted = jsc_value_new_function(ctx, "__hlmoPowerPainted",
            G_CALLBACK(power_painted), NULL, NULL, G_TYPE_NONE, 2, G_TYPE_INT, G_TYPE_BOOLEAN);
        jsc_context_set_value(ctx, "__hlmoPowerPainted", painted);
        g_autoptr(JSCValue) pointer = jsc_value_new_function(ctx, "__hlmoPowerPointer",
            G_CALLBACK(power_pointer), NULL, NULL, G_TYPE_NONE, 2, G_TYPE_INT, G_TYPE_INT);
        jsc_context_set_value(ctx, "__hlmoPowerPointer", pointer);
        g_autoptr(JSCValue) read = jsc_value_new_function(ctx, "__hlmoReadIdle",
            G_CALLBACK(read_idle), NULL, NULL, G_TYPE_STRING, 0);
        jsc_context_set_value(ctx, "__hlmoReadIdle", read);
    }
    g_autoptr(JSCValue) result = jsc_context_evaluate(ctx, source, -1);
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
    if (g_file_get_contents("/opt/hlmo-tv/extensions/keyboard.bundle", &source, NULL, NULL)) {
        WebKitScriptWorld *world = webkit_script_world_new_with_name("hlmo-input");
        g_signal_connect(world, "window-object-cleared",
                         G_CALLBACK(input_window_created), source);
    }
    gchar *media = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/media-policy.js", &media, NULL, NULL))
        g_signal_connect(webkit_script_world_get_default(), "window-object-cleared",
                         G_CALLBACK(media_window_created), media);
    gchar *protection = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/protection.js", &protection, NULL, NULL)) {
        WebKitScriptWorld *world = webkit_script_world_new_with_name("hlmo-protection");
        g_signal_connect(world, "window-object-cleared", G_CALLBACK(protection_created), protection);
    }
    gchar *volume = NULL;
    if (g_file_get_contents("/opt/hlmo-tv/extensions/volume.bundle", &volume, NULL, NULL)) {
        /* Keep the native read callback and timer out of external page scripts. */
        WebKitScriptWorld *world = webkit_script_world_new_with_name("hlmo-volume");
        g_signal_connect(world, "window-object-cleared",
                         G_CALLBACK(volume_window_created), volume);
    }
}
