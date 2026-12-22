# SPDX-License-Identifier: GPL-3.0-or-later
"""Publish only read-only mixer feedback to the unprivileged WebKit process."""
import json
import os
import tempfile
import time
from pathlib import Path
from appearance import theme_name

PATH = Path('/opt/hlmo-tv/extensions/feedback/volume.json')
previous = None

def publish(state, action=False, *, theme=None):
    global previous
    data = {key: state.get(key) for key in ('available', 'level', 'muted', 'fixed')}
    # A palette refresh alone must never raise the volume meter.
    data['theme'] = theme_name({'theme': theme})
    changed = previous and previous.get('available') and any(previous.get(k)!=data[k] for k in ('level','muted','fixed'))
    event = str(time.monotonic_ns()) if action or changed else (previous or {}).get('event', '')
    data['event'] = event
    if data == previous and PATH.exists():
        return data
    try:
        with tempfile.NamedTemporaryFile(mode='w', dir=PATH.parent, prefix='.hlmo-volume-', delete=False) as tmp:
            try:
                json.dump(data, tmp)
                tmp.flush()
                os.fchmod(tmp.fileno(), 0o644)
                os.replace(tmp.name, PATH)
            finally:
                if os.path.exists(tmp.name):
                    os.unlink(tmp.name)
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
