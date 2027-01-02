# SPDX-License-Identifier: GPL-3.0-or-later
"""Power actions require physical navigation and acknowledgement of the current frame."""
import json
from pathlib import Path
import subprocess
import threading
import time

from commands import execute
import config_store
from appearance import theme_name
from idle import idle
from standby import standby

PATH = Path('/opt/hlmo-tv/extensions/feedback/power.json')
ACTIONS = ('standby', 'reboot', 'poweroff', 'cancel')


def perform(action):
    if action in ('reboot', 'poweroff'):
        execute('systemctl', '--no-block', action, timeout=5)
    else:
        raise ValueError('Unknown power action')


class PowerOverlay:
    def __init__(self):
        self.lock = threading.RLock()
        self.visible = False
        self.revision = self.painted = 0
        self.pending = None
        self.error = ''
        self.deadline = 0
        self.wake_requested = threading.Event()
        self.clear_pointer()

    def close(self):
        with self.lock:
            self.visible = False
            self.pending = None
            self.error = ''
            self.clear_pointer()
            PATH.unlink(missing_ok=True)

    def publish(self):
        self.clear_pointer()
        self.revision += 1
        self.deadline = time.monotonic() + 3
        # The native wait reads the leading revision before sleeping.
        data = dict(revision=self.revision, theme=self.theme, choices=self.choices, index=self.index,
                    confirm=self.confirm, error=self.error, working=bool(self.pending))
        tmp = PATH.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, separators=(',', ':')))
        tmp.chmod(0o644)
        tmp.replace(PATH)
        self.visible = True

    def toggle(self):
        with self.lock:
            if self.visible:
                if not self.pending:
                    self.close()
                return
            self.open()

    def open(self, pending=None):
        self.theme = theme_name(config_store.read())
        self.choices = ACTIONS
        self.index = 0
        self.confirm = None
        self.wake_requested.clear()
        self.pending = pending
        self.publish()

    def acknowledge(self, revision):
        with self.lock:
            if self.visible and self.revision == revision and self.painted != revision:
                self.painted = revision
                self.deadline = time.monotonic() + 45

    def key(self, key):
        with self.lock:
            if not self.visible or self.pending:
                return
            if key == 'back':
                if self.error or self.confirm is None:
                    self.close()
                    return
                self.confirm = None
            elif self.error:
                if key == 'ok':
                    self.close()
                return
            elif key in ('previous', 'next'):
                if self.confirm is None:
                    self.index = (self.index + (1 if key == 'next' else -1)) % len(self.choices)
                else:
                    self.confirm = not self.confirm
            elif key == 'ok' and self.painted == self.revision:
                selected = self.choices[self.index]
                if selected == 'cancel':
                    self.close()
                    return
                if self.confirm is None:
                    self.confirm = False  # Default to Cancel on the confirmation page.
                elif self.confirm:
                    self.wake_requested.clear()
                    self.pending = selected
                else:
                    self.confirm = None
            else:
                return
            self.publish()

    def clear_pointer(self):
        self.mouse_press = self.mouse_release = self.mouse_request = None

    def pointer_button(self, path, value):
        """Observe the real mouse button independently of the web process."""
        with self.lock:
            if not self.visible or self.pending or self.painted != self.revision:
                return
            now = time.monotonic()
            if value == 1:
                self.mouse_press = (path, self.revision, now)
                self.mouse_release = None
                if self.mouse_request and now-self.mouse_request[2] > .4:
                    self.mouse_request = None
            elif value == 0 and self.mouse_press and self.mouse_press[:2] == (path, self.revision):
                if now-self.mouse_press[2] <= 3:
                    self.mouse_release = (self.revision, now)
                    self._match_pointer()
                self.mouse_press = None

    def pointer_hit(self, revision, row):
        """Accept only a painted menu row plus an independently observed click."""
        with self.lock:
            if not self.visible or self.pending or revision != self.revision or revision != self.painted:
                return
            limit = 1 if self.error else len(self.choices) if self.confirm is None else 2
            if not 0 <= row < limit:
                return
            self.mouse_request = (revision, row, time.monotonic())
            self._match_pointer()

    def _match_pointer(self):
        if not self.mouse_release or not self.mouse_request:
            return
        revision, row, requested = self.mouse_request
        released_revision, released = self.mouse_release
        if revision != released_revision or revision != self.revision or abs(requested-released) > .4:
            return
        self.clear_pointer()
        # A click selects the row AND activates it, but a second separately
        # painted confirmation is still required for every power action.
        if self.error:
            self.key('ok')
        elif self.confirm is None:
            self.index = row
            self.key('ok')
        else:
            self.confirm = row == 1
            self.key('ok')

    def consume_standby(self, value):
        if self.pending != 'standby':
            return False
        if value == 1:
            self.wake_requested.set()
        return value != 0

    def poll(self, stop=None, alive=None, browser=None, compositor=None):
        # Called by the launcher thread. The input thread stays free to wake the TV.
        with self.lock:
            if not self.visible:
                if idle.claim_standby():
                    self.open('standby')
                return
            if time.monotonic() >= self.deadline:
                self.close()
                return
            if not self.pending or self.painted != self.revision:
                return
            action = self.pending
        try:
            if action == 'standby':
                if not self.wake_requested.is_set():
                    standby(stop, alive, self.wake_requested, browser, compositor)
                idle.activity()
            else:
                perform(action)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            with self.lock:
                self.pending = None
                self.error = str(exc)[:160]
                self.publish()
        else:
            self.close()


overlay = PowerOverlay()
