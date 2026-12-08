# SPDX-License-Identifier: GPL-3.0-or-later
import logging
import subprocess
import threading
import time
from pathlib import Path

import bluetooth
import device
from commands import execute as run
from config_store import SLEEP_MINUTES

LOGIN = 'org.freedesktop.login1'
STATES = Path('/sys/power/state')
COMMAND_ERRORS = (OSError, RuntimeError, subprocess.TimeoutExpired)
log = logging.getLogger(__name__)


def can_suspend():
    try:
        return run('busctl', '--timeout=3s', 'call', LOGIN, '/org/freedesktop/login1',
                   LOGIN + '.Manager', 'CanSuspend', timeout=4) == 's "yes"'
    except COMMAND_ERRORS:
        return False


def uses_s2idle():
    try:
        if 'freeze' not in STATES.read_text().split():
            return False
        config = run('systemd-analyze', '--no-pager', 'cat-config', 'systemd/sleep.conf', timeout=3)
    except COMMAND_ERRORS:
        return False
    section = state = ''
    for line in config.replace('\\\n', ' ').splitlines():
        line = line.strip()
        if line.startswith('# /'):
            section = ''
        elif line.startswith('['):
            section = line
        key, _, value = line.partition('=')
        if section == '[Sleep]' and key.rstrip() == 'SuspendState':
            state = value.strip()
    return state == 'freeze'


def status():
    supported = can_suspend()
    s2idle = supported and uses_s2idle()
    try:
        inputs = bluetooth.wake_devices()
        error = ''
    except COMMAND_ERRORS as exc:
        inputs = []
        error = str(exc)
    return dict(minutes=device.read()['sleep_minutes'], choices=SLEEP_MINUTES,
                supported=supported, mode='s2idle' if s2idle else 'system',
                inputs=inputs, bluetooth_error=error,
                wake_ready=s2idle and any(item['allowed'] and item['controller_wake'] for item in inputs))


class Sleep:
    def __init__(self):
        self.activity_lock = threading.Lock()
        self.operation = threading.Lock()
        self.last_activity = time.monotonic()
        self.retry_at = 0

    def activity(self):
        with self.activity_lock:
            self.last_activity = time.monotonic()

    def inactive(self, seconds):
        with self.activity_lock:
            return time.monotonic() - self.last_activity >= seconds

    def suspend(self, require_wake, idle_seconds=0):
        if not self.operation.acquire(blocking=False):
            if idle_seconds:
                return
            raise RuntimeError('A sleep request is already in progress.')
        try:
            if require_wake:
                state = status()
                if not state['wake_ready']:
                    if idle_seconds:
                        return
                    raise RuntimeError('Bluetooth wake is no longer available. Open the power menu to try again.')
            elif not can_suspend():
                raise RuntimeError('System suspend is unavailable.')
            # A button press during the hardware check cancels automatic sleep.
            if idle_seconds and not self.inactive(idle_seconds):
                return
            run('systemctl', '--check-inhibitors=yes', '--no-block', 'suspend', timeout=5)
            self.activity()
        finally:
            self.operation.release()

    def check_idle(self, launcher_idle):
        if not launcher_idle:
            self.activity()
            return
        seconds = device.read()['sleep_minutes'] * 60
        now = time.monotonic()
        if not seconds or now < self.retry_at or not self.inactive(seconds):
            return
        self.retry_at = now + 60
        try:
            self.suspend(require_wake=True, idle_seconds=seconds)
        except COMMAND_ERRORS as exc:
            log.warning('Automatic suspend failed: %s', exc)
