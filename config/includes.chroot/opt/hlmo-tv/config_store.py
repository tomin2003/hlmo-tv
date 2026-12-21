# SPDX-License-Identifier: GPL-3.0-or-later
"""Versioned appliance settings. Migrate unversioned v0.14 files on write."""
import json
import threading
from storage import STATE
from native_core import atomic_write

DEFAULTS={'schema':1,'jellyfin':'','fixed':False,'audio':'auto','display':'auto',
          'mode':'auto','osd_clock':False,'ssh':False,'remote':{},'back_hold_ms':1500}
guard=threading.RLock()

def read():
    with guard:
        try:
            data=json.loads((STATE/'device.json').read_text())
        except FileNotFoundError:
            return {**DEFAULTS,'remote':{}}
        except ValueError as exc:
            raise RuntimeError('Invalid settings JSON. Restore device.json from backup.') from exc
        if not isinstance(data,dict) or data.get('schema',1)!=1:raise RuntimeError('Unsupported settings schema')
        if not isinstance(data.get('remote',{}),dict):raise RuntimeError('Invalid remote settings')
        if type(data.get('osd_clock',False)) is not bool:raise RuntimeError('Invalid OSD clock setting')
        hold=data.get('back_hold_ms',1500)
        if type(hold)!=int or not 750<=hold<=4000:raise RuntimeError('Invalid Back hold duration')
        return {**DEFAULTS,**data,'schema':1}

def save(**changes):
    with guard:
        state={**read(),**changes}
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        atomic_write(STATE/'device.json', json.dumps(state,indent=2).encode('utf-8'))
        return state
