# SPDX-License-Identifier: GPL-3.0-or-later
"""Versioned appliance settings. Migrate unversioned v0.14 files on write."""
import json
import os
import tempfile
import threading
from storage import STATE

DEFAULTS={'schema':1,'jellyfin':'','fixed':False,'audio':'auto','display':'auto',
          'mode':'auto','ssh':False,'remote':{},'back_hold_ms':1500,'sleep_minutes':0}
SLEEP_MINUTES = (0, 5, 15, 30, 60)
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
        hold=data.get('back_hold_ms',1500)
        if type(hold)!=int or not 750<=hold<=4000:raise RuntimeError('Invalid Back hold duration')
        sleep=data.get('sleep_minutes',0)
        if type(sleep) is not int or sleep not in SLEEP_MINUTES:
            sleep=0
        return {**DEFAULTS,**data,'schema':1,'sleep_minutes':sleep}

def save(**changes):
    with guard:
        state={**read(),**changes}
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w',dir=STATE,delete=False) as tmp:
            try:
                json.dump(state,tmp,indent=2)
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(tmp.name,STATE/'device.json')
                fd=os.open(STATE,os.O_DIRECTORY)
                try:os.fsync(fd)
                finally:os.close(fd)
            finally:
                if os.path.exists(tmp.name):os.unlink(tmp.name)
        return state
