# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only header status; deliberately independent of radio mutations."""
import re
import subprocess

from bluetooth import bt
from network import nm, split_fields

TIMEOUT = 2
PROBE_ERRORS = (RuntimeError, OSError, subprocess.TimeoutExpired, UnicodeError)


def network_status():
    state = dict(wifi=False, wifi_available=False, wifi_enabled=None,
                 wifi_signal=None, ethernet=False)
    try:
        devices = nm('-t', '-e', 'yes', '-f', 'TYPE,STATE', 'device',
                     'status', timeout=TIMEOUT)
    except PROBE_ERRORS:
        return state
    for line in devices.splitlines():
        fields = split_fields(line)
        if len(fields) != 2:
            continue
        kind, status = fields
        connected = status in ('connected', 'connected (externally)')
        if kind == 'wifi':
            state['wifi_available'] = True
            state['wifi'] |= connected
        elif kind == 'ethernet':
            state['ethernet'] |= connected
    if state['wifi_available']:
        try:
            radio = nm('radio', 'wifi', timeout=TIMEOUT)
            state['wifi_enabled'] = {'enabled': True, 'disabled': False}.get(radio)
        except PROBE_ERRORS:
            pass
    if state['wifi']:
        # Cached AP data only: never trigger discovery or alter association.
        try:
            aps = nm('-t', '-e', 'yes', '-f', 'IN-USE,SIGNAL', 'device',
                     'wifi', 'list', '--rescan', 'no', timeout=TIMEOUT)
            strengths = []
            for line in aps.splitlines():
                fields = split_fields(line)
                if len(fields) == 2 and fields[0] == '*' and re.fullmatch(r'[0-9]{1,3}', fields[1]):
                    signal = int(fields[1])
                    if signal <= 100:
                        strengths.append(signal)
            state['wifi_signal'] = max(strengths, default=None)
        except PROBE_ERRORS:
            pass
    return state


def bluetooth_status():
    state = dict(bluetooth=None, bt_available=False, bt_connected=None, bt_busy=False)
    try:
        show = bt('show', timeout=TIMEOUT)
    except PROBE_ERRORS:
        return state
    if not re.search(r'^Controller\s+[0-9a-fA-F:]{17}\b', show, re.MULTILINE):
        return state
    state['bt_available'] = True
    powered = re.search(r'^\s*Powered:\s*(yes|no)\s*$', show, re.MULTILINE)
    if not powered:
        return state
    state['bluetooth'] = powered.group(1) == 'yes'
    if not state['bluetooth']:
        state['bt_connected'] = False
        return state
    state['bt_busy'] = bool(re.search(r'^\s*Discovering:\s*yes\s*$', show, re.MULTILINE))
    try:
        devices = bt('devices', 'Connected', timeout=TIMEOUT)
    except PROBE_ERRORS:
        return state
    # The Connected filter avoids per-device info calls and is read-only.
    state['bt_connected'] = bool(re.search(
        r'^Device (?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}(?:\s|$)', devices, re.MULTILINE))
    return state


def status():
    return dict(network_status(), **bluetooth_status())
