# SPDX-License-Identifier: GPL-3.0-or-later
"""Learn and remap buttons from a chosen local evdev input device."""
import time, threading
from evdev import InputDevice, list_devices, ecodes
import device

from input_devices import VIRTUAL,identity,available,group,matches
KEYS={'up':ecodes.KEY_UP,'down':ecodes.KEY_DOWN,'left':ecodes.KEY_LEFT,'right':ecodes.KEY_RIGHT,
      'ok':ecodes.KEY_ENTER,'back':ecodes.KEY_ESC,'home':ecodes.KEY_HOMEPAGE,
      'volume_up':ecodes.KEY_VOLUMEUP,'volume_down':ecodes.KEY_VOLUMEDOWN,'mute':ecodes.KEY_MUTE,
      'keyboard':ecodes.KEY_F8,'power':ecodes.KEY_F11}
lock=threading.Lock()
pending=None
armed=threading.Event()
consumed=set()
def status():
    global pending
    config=device.read()
    devices=available()
    mapping=config['remote']
    matched=next((d for d in devices if mapping.get('device') in d['aliases']),None)
    if matched:mapping={**mapping,'device':matched['id']}
    with lock:
        if pending and pending['until']<time.monotonic(): pending=None
        names={}
        for raw,target in mapping.get('keys',{}).items():
            action=next((a for a,k in KEYS.items() if k==target),None)
            if action: names[action]=str(ecodes.KEY.get(int(raw),'Linux key '+raw))
        return {'hold':config.get('back_hold_ms',1500),'devices':devices,'mapping':mapping,'mapped':names,'learning':dict(pending) if pending else None,'actions':list(KEYS)}
def learn(dev,action):
    global pending
    selected=next((d for d in available() if d['id']==dev),None)
    if action not in KEYS or selected is None: raise RuntimeError('Input device or action not available')
    with lock:
        armed.clear()
        pending={'device':dev,'action':action,'until':time.monotonic()+15,'ready':False,'aliases':selected['aliases']}
    if not armed.wait(3):
        cancel()
        raise RuntimeError('Unable to grab selected input device')
    return status()
def clear():
    global pending
    with lock: pending=None;device.save(remote={})
    return status()
def cancel():
    abort_learning()
    return status()

def abort_learning():
    global pending
    with lock:
        pending=None
        armed.set()
def capture(d,e,mapping=None):
    global pending
    with lock:
        key=(d.path,e.code)
        if key in consumed:
            if e.value==0:
                consumed.discard(key)
                if pending and matches(d,pending['device']):
                    pending['quiet_until']=time.monotonic()+.2
            return True
        if not pending or pending['until']<time.monotonic() or not matches(d,pending['device']): return False
        if not pending.get('ready') or ('raw' in pending and not pending.get('released')):
            if e.value==1:consumed.add(key)
            pending['quiet_until']=time.monotonic()+.2
            return True
        if e.type==ecodes.EV_KEY and e.value==1 and 'raw' not in pending:
            consumed.add(key)
            pending['raw']=str(e.code)
            pending['button']=str(ecodes.KEY.get(e.code,'Linux key '+str(e.code)))
            pending['until']=time.monotonic()+30
            pending['quiet_until']=time.monotonic()+.2
            mapping=mapping if mapping is not None else device.read()['remote']
            old=mapping.get('keys',{}).get(str(e.code)) if mapping.get('device') in [pending['device'],*pending.get('aliases',[])] else None
            pending['conflict']=next((name for name,code in KEYS.items() if code==old and name!=pending['action']),None)
            pending['global_capture']=old in (KEYS['home'],KEYS['power']) or e.code in (KEYS['home'],KEYS['power'],ecodes.KEY_HOME,ecodes.KEY_F12,ecodes.KEY_POWER,ecodes.KEY_SLEEP)
            return True
        if pending.get('global_capture') and str(e.code)==pending.get('raw'):
            if e.value==1:consumed.add(key)
            return True
        return 'raw' not in pending

def commit(replace=False):
    global pending
    with lock:
        if not pending or pending['until']<time.monotonic() or not pending.get('released'): raise RuntimeError('Release the captured button first or restart learning')
        if pending['conflict'] and not replace: raise RuntimeError('Button already assigned')
        mapping=device.read()['remote']
        keys=dict(mapping.get('keys',{})) if mapping.get('device') in [pending['device'],*pending.get('aliases',[])] else {}
        target=KEYS[pending['action']]
        keys={k:v for k,v in keys.items() if v!=target}
        keys[pending['raw']]=target
        device.save(remote={'device':pending['device'],'keys':keys})
        pending=None
    return status()

def reset(action):
    with lock:
        mapping=device.read()['remote']
        mapping['keys']={k:v for k,v in mapping.get('keys',{}).items() if v!=KEYS.get(action)}
        device.save(remote=mapping)
    return status()

def should_grab(d,mapping):
    with lock:
        return bool(pending and pending['until']>=time.monotonic() and matches(d,pending['device'])) or matches(d,mapping.get('device'))

def learning(d):
    with lock:
        return bool(pending and pending['until']>=time.monotonic() and matches(d,pending['device']) and not pending.get('released'))

def grabbed(d,active=()):
    with lock:
        if pending and matches(d,pending['device']):
            if not active and not consumed and time.monotonic()>=pending.get('quiet_until',0):
                if 'raw' in pending:pending['released']=True
                else:
                    pending['ready']=True
                    armed.set()

def reconcile(d,active):
    with lock:
        consumed.difference_update({key for key in consumed if key[0]==d.path and key[1] not in active})

def quarantined(d):
    with lock:
        return any(path==d.path for path,_ in consumed)

def disconnected(path):
    with lock:
        consumed.difference_update({key for key in consumed if key[0]==path})
