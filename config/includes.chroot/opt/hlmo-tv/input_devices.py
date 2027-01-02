# SPDX-License-Identifier: GPL-3.0-or-later
import errno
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

def evdev_query(query):
    # Some python-evdev builds report an unplug during EVIOCG* as a
    # SystemError instead of OSError. Normalize only this C ioctl failure
    # so the callers' usual per-device disconnect path can handle it.
    try:
        return query()
    except SystemError as exc:
        if 'ioctl_EVIOCG' not in str(exc):
            raise
        raise OSError(errno.ENODEV, 'evdev ioctl failed; device unavailable') from exc

def pointer_device(caps):
    rel, absolute, keys = (caps.get(code, ()) for code in
                           (ecodes.EV_REL, ecodes.EV_ABS, ecodes.EV_KEY))
    return ((ecodes.REL_X in rel and ecodes.REL_Y in rel and ecodes.BTN_LEFT in keys)
            or (ecodes.ABS_X in absolute and ecodes.ABS_Y in absolute and
                (ecodes.BTN_LEFT in keys or ecodes.BTN_TOOL_FINGER in keys)))

def pointer_only(caps):
    # Keep D-pad/keyboard devices eligible for remapping, including remotes
    # that expose navigation on one interface and a mouse on a second one.
    return pointer_device(caps) and not any(k in caps.get(ecodes.EV_KEY, ()) for k in (
        ecodes.KEY_UP, ecodes.KEY_DOWN, ecodes.KEY_LEFT, ecodes.KEY_RIGHT,
        ecodes.KEY_ENTER, ecodes.KEY_OK, ecodes.KEY_A))

def mouse_side_action(code):
    # Linux's conventional rear (Back) and front (Forward) thumb buttons,
    # including devices that expose the explicit browser-button codes.
    if code in (ecodes.BTN_SIDE, ecodes.BTN_BACK):
        return 'Back'
    if code in (ecodes.BTN_EXTRA, ecodes.BTN_FORWARD):
        return 'Home'
    return None

def has_pointer():
    for path in list_devices():
        try:
            d=InputDevice(path)
            try:
                if not is_virtual(d) and pointer_device(evdev_query(d.capabilities)):
                    return True
            finally:d.close()
        except OSError:pass
    return False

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
            try:
                caps=evdev_query(d.capabilities)
            except OSError:
                d.close()
                continue
            if not is_virtual(d) and caps.get(ecodes.EV_KEY) and not pointer_only(caps):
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
