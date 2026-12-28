# SPDX-License-Identifier: GPL-3.0-or-later
"""Unprivileged fullscreen WebKitGTK view of the local setup interface."""
import gi
gi.require_version('Gtk','3.0')
gi.require_version('WebKit2','4.1')
from gi.repository import Gtk, WebKit2

HOME = 'http://127.0.0.1:8080/'


def allowed(uri):
    return uri == HOME or uri.startswith(HOME+'#') or uri.startswith(HOME+'?')


def main():
    window = Gtk.Window(title='HLMO TV Setup')
    window.connect('destroy',Gtk.main_quit)
    # Xinit runs without a window manager; size the undecorated window explicitly.
    window.set_decorated(False)
    screen = window.get_screen()
    window.set_default_size(screen.get_width(), screen.get_height())
    window.move(0, 0)
    context = WebKit2.WebContext.new_ephemeral()
    view = WebKit2.WebView.new_with_context(context)
    settings = view.get_settings()
    settings.set_enable_developer_extras(False)
    settings.set_hardware_acceleration_policy(WebKit2.HardwareAccelerationPolicy.NEVER)

    def policy(_view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri()
            if allowed(uri):
                return False
            decision.ignore()
            return True
        if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            decision.ignore()
            return True
        return False

    view.connect('decide-policy',policy)
    view.connect('context-menu',lambda *_:True)
    # Let the display service restart the view after a web process crash.
    view.connect('web-process-terminated', lambda *_:Gtk.main_quit())
    window.add(view)
    window.show_all()
    window.fullscreen()
    view.load_uri(HOME)
    view.grab_focus()
    Gtk.main()


if __name__ == '__main__':
    main()
