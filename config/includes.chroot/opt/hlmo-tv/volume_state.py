# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish only read-only mixer feedback to the unprivileged WebKit process."""
import json
import ctypes as C
import native_core as native
import time
from pathlib import Path

PATH = Path('/opt/hlmo-tv/extensions/feedback/volume.json')
previous = None

def publish(state, action=False):
    global previous
    data = {key: state.get(key) for key in ('available', 'level', 'muted', 'fixed')}
    def marshal(value):
        return native.Volume(bool(value.get('available')),
                             value['level'] if value.get('level') is not None else -1,
                             -1 if value.get('muted') is None else bool(value['muted']),
                             -1 if value.get('fixed') is None else bool(value['fixed']))
    old = C.byref(marshal(previous)) if previous is not None else None
    changed = native.volume_changed(old, C.byref(marshal(data)), bool(action))
    event = str(time.monotonic_ns()) if changed else (previous or {}).get('event', '')
    data['event'] = event
    if data == previous and PATH.exists():
        return data
    try:
        native.atomic_write(PATH, json.dumps(data).encode('utf-8'), mode=0o644, durable=False)
    except OSError as exc:
        print(f'<4>Volume feedback: {exc}', flush=True)
    else:
        previous = data
    return data

def read():
    try:
        return json.loads(PATH.read_text())
    except (OSError, ValueError):
        return dict(available=False, level=None, muted=False, fixed=False, event='')
