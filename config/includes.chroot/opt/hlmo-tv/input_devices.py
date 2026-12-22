# SPDX-License-Identifier: GPL-3.0-or-later
from evdev import InputDevice,list_devices,ecodes

VIRTUAL="HLMO TV Remote"
VIRTUAL_PHYS="hlmo-tv/uinput"
def identity(d):
    return '|'.join(str(x or '') for x in (d.name,d.phys,d.uniq,d.info.vendor,d.info.product))
def group(d):
    if getattr(d.info,'bustype',None)==ecodes.BUS_BLUETOOTH and d.uniq:
        return 'bluetooth:'+d.uniq.lower()
    return identity(d)

def matches(d, ident):
    return ident in (group(d),identity(d))

def is_virtual(d):
    return d.name==VIRTUAL or d.phys==VIRTUAL_PHYS

def bluetooth_remote(d, keys):
    if getattr(d.info,'bustype',None)!=ecodes.BUS_BLUETOOTH:
        return False
    # Keyboard HID interfaces expose an alphabet; media remotes generally don't.
    return ecodes.KEY_A not in keys and (any(k in keys for k in (
        ecodes.KEY_UP,ecodes.KEY_DOWN,ecodes.KEY_LEFT,ecodes.KEY_RIGHT,
        ecodes.KEY_OK,ecodes.KEY_HOMEPAGE,ecodes.KEY_BACK)) or
        'remote' in d.name.lower())

def hint_source(devices, mapping, auto_groups):
    if mapping.get('keys') and any(matches(d, mapping.get('device')) for d in devices):
        return 'mapped'
    # Some remotes also advertise a full keyboard. Recognize their name
    # for hints only, without changing which interfaces evdev grabs.
    if auto_groups or any(getattr(d.info, 'bustype', None) == ecodes.BUS_BLUETOOTH and
                          ('remote' in d.name.lower() or d.name.lower() == 'xiaomi rc')
                          for d in devices):
        return 'remote'
    return 'keyboard'


def discover():
    result=[]
    for path in list_devices():
        try:
            d=InputDevice(path)
            if not is_virtual(d) and d.capabilities().get(ecodes.EV_KEY):
                result.append(d)
            else:d.close()
        except OSError:pass
    return result

def available():
    result={}
    for d in discover():
        try:
            info=result.setdefault(group(d),{'id':group(d),'name':d.name,'aliases':[]})
            info['aliases'].append(identity(d))
        finally:d.close()
    return list(result.values())
