# SPDX-License-Identifier: GPL-3.0-or-later
"""Software standby. Keep the kernel and Bluetooth input path awake."""
from contextlib import ExitStack
from pathlib import Path
import subprocess
import time

from commands import execute
from idle import idle
from network import nm
from storage import STATE
import display_power
import wake

WIFI = STATE/'standby-restore-wifi'
ERRORS = (OSError, RuntimeError, subprocess.TimeoutExpired)


def restore_wifi():
    # NetworkManager remembers radio changes across service restarts and boots.
    if WIFI.exists():
        nm('radio', 'wifi', 'on', timeout=4)
        WIFI.unlink()


def save_power(stack):
    cpu = wake.SYS/'devices/system/cpu'
    # Intel exposes an inverted control. Only change an enabled boost switch.
    for path, enabled, disabled in ((cpu/'intel_pstate/no_turbo', '0', '1'),
                                    (cpu/'cpufreq/boost', '1', '0')):
        old = wake.read(path)
        if old == enabled:
            try:
                path.write_text(disabled + '\n')
            except OSError:
                continue
            stack.callback(restore_policy, path, old, disabled)
        if old:
            break
    for policy in cpu.glob('cpufreq/policy[0-9]*'):
        # Prefer an energy hint over pinning a generic driver to minimum speed.
        for control, available, target in (
                ('energy_performance_preference', 'energy_performance_available_preferences', 'power'),
                ('scaling_governor', 'scaling_available_governors', 'powersave')):
            path = policy/control
            old = wake.read(path)
            if not old or target not in wake.read(policy/available).split():
                continue
            if old != target:
                try:
                    path.write_text(target + '\n')
                except OSError:
                    continue
                stack.callback(restore_policy, path, old, target)
            break


def restore_policy(path, old, target):
    if wake.read(path) == target:
        path.write_text(old + '\n')


def cec(adapter, command):
    try:
        execute('cec-ctl', '-d', str(adapter), '--playback', '--to', '0', command, timeout=4)
    except ERRORS:
        print('<4>TV power control unavailable', flush=True)


def wifi_connected():
    return 'wifi:connected' in nm('-t', '-f', 'TYPE,STATE', 'device', 'status',
                                  timeout=2).splitlines()


def standby(stop, alive, wake_requested, browser=None, compositor=None):
    if idle.busy():
        raise RuntimeError('Operation in progress')
    with ExitStack() as stack:
        idle.set_standby(True)
        stack.callback(idle.set_standby, False)
        save_power(stack)
        display_power.park(stack, browser, compositor)
        # Avoid sending commands to multiple TVs or other CEC devices.
        adapters = list(Path('/dev').glob('cec[0-9]*'))
        if len(adapters) == 1 and any(wake.read(s) == 'connected'
                                      for s in wake.SYS.glob('class/drm/card*-HDMI-*/status')):
            stack.callback(cec, adapters[0], '--image-view-on')
            cec(adapters[0], '--standby')
        if nm('radio', 'wifi', timeout=4) == 'enabled':
            connected = wifi_connected()
            WIFI.touch(mode=0o600)
            stack.callback(restore_wifi)
            nm('radio', 'wifi', 'off', timeout=4)
        else:
            connected = False
        while not stop.is_set() and alive() and not wake_requested.wait(1):
            pass
    # Give a previously connected streaming app a chance to regain its network.
    if connected and not stop.is_set() and alive():
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline and not stop.wait(.25):
            try:
                if wifi_connected():
                    break
            except ERRORS:
                break
