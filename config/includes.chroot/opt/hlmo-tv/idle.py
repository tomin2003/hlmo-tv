# SPDX-License-Identifier: GPL-3.0-or-later
"""One idle clock for display protection, physical input and logind."""
import json
import math
import os
from pathlib import Path
import threading
import time

import config_store
import wake

FEEDBACK = Path('/opt/hlmo-tv/extensions/feedback/idle.json')
PRESETS = {'off': None, 'standard': (120, 240, 360, 900), 'oled': (60, 120, 180, 600)}
OPTIONS = {'protection': tuple(PRESETS), 'blank': (False, True),
           'minutes': (0, 15, 30, 60, 120)}
SLEEP_TIMES = (0, 15, 30, 45, 60, 90, 120)
DEFAULTS = {key: values[0] for key, values in OPTIONS.items()}


def preferences():
    state = config_store.read()
    return {key: state[key] if type(state.get(key)) is type(default) and state[key] in OPTIONS[key]
            else default for key, default in DEFAULTS.items()}


def stage(preset, elapsed):
    limits = PRESETS.get(preset)
    return sum(elapsed >= threshold for threshold in limits) if limits else 0


def login():
    import dbus
    manager = dbus.SystemBus().get_object('org.freedesktop.login1', '/org/freedesktop/login1')
    return dbus.Interface(manager, 'org.freedesktop.login1.Manager')


def sleep_delta():
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


class Idle:
    def __init__(self):
        self.last = time.monotonic()
        self.playing_until = self.guard_until = self.alive_until = 0
        self.delta = sleep_delta()
        self.timer_minutes = self.timer_end = 0
        self.changed = threading.Event()
        self.busy = lambda: False
        self.options = DEFAULTS.copy()
        self.published = None
        self.inhibitor = None
        self.hdmi_grace = 0
        self.panels = set()
        self.standby = False
        self.lock = threading.RLock()

    def heartbeat(self, playing):
        now = time.monotonic()
        with self.lock:
            self.alive_until = now + 7
            if playing:
                self.playing_until = now + 5
                self.last = now
                self.changed.set()

    def resumed(self, now):
        delta = sleep_delta()
        if delta - self.delta > .2:
            self.delta = delta
            self.last = now
            self.guard_until = now + 1.5
            # Give HDMI time to enumerate before hotplug recovery restarts Cog.
            self.hdmi_grace = now + 8
            self.changed.set()

    def activity(self):
        with self.lock:
            now = time.monotonic()
            self.resumed(now)
            # Also suppress duplicate HID interfaces reporting the same press.
            if self.published and self.published['level'] >= 3 and now - self.last > 1:
                self.guard_until = now + .3
            self.last = now
            self.changed.set()
            return now < self.guard_until

    def set_standby(self, active):
        with self.lock:
            self.standby = active
            self.last = time.monotonic()
            self.blank(active)
            if active:
                self.timer_minutes = self.timer_end = 0
            else:
                self.guard_until = self.last + .3
                self.hdmi_grace = self.last + 8
            self.changed.set()

    def blocked(self, now):
        if self.standby:
            return 'Standby active'
        if now < self.playing_until:
            return 'Media playing'
        if self.busy():
            return 'Operation in progress'
        return ''

    def set_timer(self, minutes):
        with self.lock:
            self.timer_minutes = minutes
            self.timer_end = time.monotonic() + minutes * 60 if minutes else 0

    def timer_status(self):
        with self.lock:
            left = max(0, math.ceil((self.timer_end - time.monotonic()) / 60))
            return dict(minutes=self.timer_minutes, remaining=left)

    def claim_standby(self):
        """Called only by the launcher, while the power overlay is closed."""
        with self.lock:
            now = time.monotonic()
            minutes = self.options['minutes']
            timed = self.timer_end and now >= self.timer_end
            inactive = minutes and now - self.last >= minutes * 60 and now >= self.playing_until
            if not (timed or inactive) or self.standby or self.alive_until < now or self.busy():
                return False
            # One-shot sleep deliberately includes playback. Do not retrigger
            # every poll if the browser cannot acknowledge the black frame.
            self.timer_minutes = self.timer_end = 0
            self.last = now
            return True

    def inhibit(self, reason):
        if reason and self.inhibitor is None:
            self.inhibitor = login().Inhibit('sleep', 'HLMO TV', reason, 'block', timeout=3).take()
        elif not reason and self.inhibitor is not None:
            os.close(self.inhibitor)
            self.inhibitor = None

    def blank(self, enabled):
        # bl_power is not exposed by most HDMI displays. Keep black underneath.
        if enabled:
            for node in wake.SYS.glob('class/backlight/*/bl_power'):
                if wake.read(node) == '0':
                    try:
                        node.write_text('4\n')
                        self.panels.add(node)
                    except OSError:
                        continue
        else:
            for node in self.panels.copy():
                try:
                    node.write_text('0\n')
                    self.panels.remove(node)
                except FileNotFoundError:
                    self.panels.remove(node)
                except OSError:
                    continue

    def publish(self, level, preset, guard):
        data = dict(level=level, preset=preset, guard=guard)
        if self.published != data:
            tmp = FEEDBACK.with_suffix('.tmp')
            tmp.write_text(json.dumps(data))
            tmp.chmod(0o644)
            tmp.replace(FEEDBACK)
            self.published = data

    def tick(self):
        with self.lock:
            now = time.monotonic()
            self.resumed(now)
            reason = self.blocked(now)
            if reason or self.alive_until < now:
                self.last = now
            elapsed = now - self.last
            preset = self.options['protection']
            level = stage(preset, elapsed)
            self.publish(level, preset, now < self.guard_until)
            self.blank(self.standby or (level == 4 and self.options['blank']))
        self.inhibit(reason)

    def run(self, stop):
        refresh = 0
        try:
            while not stop.is_set():
                self.changed.clear()
                try:
                    if time.monotonic() >= refresh:
                        self.options = preferences()
                        refresh = time.monotonic() + 2
                    self.tick()
                except Exception as exc:
                    if not getattr(self, 'warned', False):
                        print(f'<4>Power management: {exc}', flush=True)
                        self.warned = True
                self.changed.wait(5 if self.standby else .5)
        finally:
            self.blank(False)
            self.inhibit('')


idle = Idle()
