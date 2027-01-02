// SPDX-License-Identifier: GPL-3.0-or-later
// Cog 0.18.4/Wayland sends Linux BTN_* codes on press and zero on release.
// Correct them before WPE builds its trusted mouse events. Cog >= 0.18.5
// already sends numbered buttons; leave those events unchanged.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <linux/input-event-codes.h>
#include <wpe/wpe.h>

static struct wpe_view_backend *owner;
static uint32_t held;

void wpe_view_backend_dispatch_pointer_event(struct wpe_view_backend *backend,
                                              struct wpe_input_pointer_event *event)
{
    static void (*dispatch)(struct wpe_view_backend *, struct wpe_input_pointer_event *);
    if (!dispatch)
        dispatch = dlsym(RTLD_NEXT, "wpe_view_backend_dispatch_pointer_event");
    if (!dispatch)
        return;

    struct wpe_input_pointer_event fixed = *event;
    if (owner != backend) {
        owner = backend;
        held = 0;
    }
    if (fixed.type == wpe_input_pointer_event_type_button) {
        if (fixed.state)
            held = fixed.button >= BTN_MOUSE && fixed.button < BTN_JOYSTICK
                ? fixed.button - BTN_MOUSE + 1 : 0;
        if (fixed.button >= BTN_MOUSE && fixed.button < BTN_JOYSTICK)
            fixed.button = fixed.button - BTN_MOUSE + 1;
        else if (!fixed.state && !fixed.button && held)
            fixed.button = held;
        if (!fixed.state)
            held = 0;
    } else if (fixed.type == wpe_input_pointer_event_type_motion &&
               fixed.button >= BTN_MOUSE && fixed.button < BTN_JOYSTICK) {
        fixed.button = fixed.button - BTN_MOUSE + 1;
    }
    if (held) {
        switch (held) {
        case 1: fixed.modifiers |= wpe_input_pointer_modifier_button1; break;
        case 2: fixed.modifiers |= wpe_input_pointer_modifier_button2; break;
        case 3: fixed.modifiers |= wpe_input_pointer_modifier_button3; break;
        }
    }
    dispatch(backend, &fixed);
}
