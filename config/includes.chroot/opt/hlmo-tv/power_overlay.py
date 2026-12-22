# SPDX-License-Identifier: GPL-3.0-or-later
"""Only physical key events can confirm an action in the overlay."""
import json
from pathlib import Path
import subprocess
import threading
import time

from commands import execute
import config_store
from appearance import theme_name
from idle import idle, DEFAULTS
from standby import standby

PATH = Path('/opt/hlmo-tv/extensions/feedback/power.json')
ACTIONS = ('standby', 'suspend', 'reboot', 'poweroff', 'cancel')


def perform(action):
    if action == 'suspend':
        idle.suspend()
    elif action in ('reboot', 'poweroff'):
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

    def close(self):
        with self.lock:
            self.visible = False
            self.pending = None
            self.error = ''
            PATH.unlink(missing_ok=True)

    def publish(self):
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
            config = config_store.read()
            self.theme = theme_name(config)
            manual = config.get('manual', DEFAULTS['manual'])
            self.choices = tuple(a for a in ACTIONS if manual or a != 'suspend')
            self.index = 0
            self.confirm = None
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

    def consume_standby(self, value):
        if self.pending != 'standby':
            return False
        if value == 1:
            self.wake_requested.set()
        return value != 0

    def poll(self, stop=None, alive=None):
        # Called by the launcher thread. Never wait for logind in evdev.
        with self.lock:
            if not self.visible:
                return
            if time.monotonic() >= self.deadline:
                self.close()
                return
            if not self.pending or self.painted != self.revision:
                return
            action = self.pending
            # Give the last media heartbeat time to expire after pause.
            if action == 'suspend' and (time.monotonic() < idle.playing_until
                                        or idle.reason == 'Media playing'):
                return
            if action == 'resuming':
                if idle.hdmi_grace > time.monotonic():
                    self.close()
                return
        try:
            if action == 'standby':
                standby(stop, alive, self.wake_requested)
                idle.activity()
            else:
                perform(action)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            with self.lock:
                self.pending = None
                self.error = str(exc)[:160]
                self.publish()
        else:
            if action == 'suspend':
                with self.lock:
                    self.pending = 'resuming'
                    self.deadline = time.monotonic() + 10
            else:
                self.close()


overlay = PowerOverlay()
