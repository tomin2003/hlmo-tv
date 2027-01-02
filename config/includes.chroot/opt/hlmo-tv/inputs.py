# SPDX-License-Identifier: GPL-3.0-or-later
import queue
import select
import threading
import time
from evdev import InputDevice, ecodes as K, list_devices
import device
import appearance
import remote
from idle import idle
from power_overlay import overlay
from input_devices import group, matches, is_virtual, bluetooth_remote, hint_source, pointer_only, pointer_device, mouse_side_action, evdev_query
from key_state import KeyState
from injection import VirtualRemote

def input_worker(stop, commands, mixer):
    volumes = queue.Queue(maxsize=16)
    def volume_worker():
        while not stop.is_set():
            try: mixer(volumes.get(timeout=.5))
            except queue.Empty: pass
            except Exception: print('Volume adjustment failed',flush=True)
    threading.Thread(target=volume_worker,daemon=True).start()
    volume={K.KEY_VOLUMEUP:'up',K.KEY_VOLUMEDOWN:'down',K.KEY_MUTE:'mute'}
    last_transition={}
    def transition(name):
        now=time.monotonic()
        if now-last_transition.get(name,-1)>=.6:
            last_transition[name]=now
            remote.abort_learning()
            commands.put(name)
    menu_keys = {K.KEY_UP:'previous', K.KEY_LEFT:'previous', K.KEY_DOWN:'next',
                 K.KEY_RIGHT:'next', K.KEY_ESC:'back', K.KEY_ENTER:'ok',
                 K.KEY_KPENTER:'ok', K.KEY_F11:'power'}
    def action(code,value):
        if code in volume:
            if value==1 or (value==2 and code!=K.KEY_MUTE):
                try: volumes.put_nowait(volume[code])
                except queue.Full: pass
        elif overlay.visible and code not in (K.KEY_F12,K.KEY_HOMEPAGE):
            if value == 1:
                key = menu_keys.get(aliases.get(code, code))
                if key == 'power':
                    transition('Power')
                elif key:
                    overlay.key(key)
        elif code in (K.KEY_F12,K.KEY_HOMEPAGE,K.KEY_POWER,K.KEY_SLEEP,K.KEY_F11):
            if value==1:transition('Home' if code in (K.KEY_F12,K.KEY_HOMEPAGE) else 'Power')
        else: return False
        return True
    devices={}
    capabilities={}
    pointers=set()
    pointer_interfaces=set()
    states={}
    blocked={}
    dropped=set()
    native_back={}
    last_pulse={}
    last_grab_warning={}
    last_health_warning={}
    virtual=None
    next_scan=next_config=0
    config=device.read()
    mapping=config['remote']
    repeat={K.KEY_LEFT,K.KEY_RIGHT,K.KEY_UP,K.KEY_DOWN,K.KEY_VOLUMEUP,K.KEY_VOLUMEDOWN}
    aliases={K.KEY_BACK:K.KEY_ESC,K.KEY_OK:K.KEY_ENTER,K.KEY_SELECT:K.KEY_ENTER,
             K.KEY_HOME:K.KEY_HOMEPAGE,K.KEY_F12:K.KEY_HOMEPAGE,
             K.KEY_POWER:K.KEY_F11,K.KEY_SLEEP:K.KEY_F11}
    def emitter(d):
        accepted=set()
        consumed=set()
        def emit(code,value):
            if value==1:
                key=(group(d),code)
                now=time.monotonic()
                old=last_pulse.get(key)
                if old and old[0]!=d.path and now-old[1]<.14:return
                last_pulse[key]=(d.path,now)
                accepted.add(code)
            elif code not in accepted:return
            else:accepted.discard(code)
            if not value and code in consumed:
                consumed.remove(code)
                return
            if action(code,value):
                if value:consumed.add(code)
            else:virtual.emit(code,value)
        return emit
    def remove(path):
        native_back.pop(path,None)
        remote.disconnected(path)
        if path in states:states.pop(path).release()
        blocked.pop(path,None)
        capabilities.pop(path,None)
        pointers.discard(path)
        pointer_interfaces.discard(path)
        dropped.discard(path)
        try:devices.pop(path).close()
        except OSError:pass
    def warn(path,kind):
        now=time.monotonic()
        key=(path,kind)
        if now-last_health_warning.get(key,-10)>=10:
            last_health_warning[key]=now
            print(f'<4>Remote {path}: {kind}',flush=True)
    was_visible=False
    try:
        while not stop.is_set():
            if was_visible != overlay.visible:
                was_visible=overlay.visible
                if was_visible:remote.abort_learning()
                native_back.clear()
                for path,state in states.items():
                    blocked[path].update(state.keys)
                    state.release()
            now=time.monotonic()
            if now>=next_scan:
                next_scan=now+(1 if idle.standby else .25)
                present=set(list_devices())
                for path in set(devices)-present:remove(path)
                for path in present-set(devices):
                    try:
                        d=InputDevice(path)
                        try:
                            caps=evdev_query(d.capabilities)
                        except OSError:
                            d.close()
                            continue
                        keys=caps.get(K.EV_KEY,[])
                        if not is_virtual(d) and keys:
                            devices[path]=d
                            capabilities[path]=keys
                            if pointer_only(caps):pointers.add(path)
                            if pointer_device(caps):
                                pointer_interfaces.add(path)
                                # Create the virtual keyboard during discovery,
                                # before a mouse-only user needs its first Back.
                                if virtual is None and any(mouse_side_action(k)=='Back' for k in keys):
                                    try:virtual=VirtualRemote()
                                    except OSError as exc:warn(path,f'virtual keyboard unavailable: {exc}')
                        else:d.close()
                    except OSError:continue
            if not idle.standby and now>=next_config:
                next_config=now+.1
                previous=mapping
                config=device.read()
                mapping=config['remote']
                selected=mapping.get('device')
                for d in devices.values():
                    if matches(d,selected):
                        mapping={**mapping,'device':group(d)}
                        break
                if previous!=mapping:
                    for path,state in states.items():
                        blocked[path].update(state.keys)
                        state.release()
            auto_groups={group(d) for path,d in devices.items() if path not in pointers and bluetooth_remote(d,capabilities[path])}
            appearance.hint_source=hint_source(devices.values(),mapping,auto_groups)
            for path,d in list(devices.items()):
                wanted=(overlay.visible and (path not in pointers or overlay.pending)) or (path not in pointers and (remote.should_grab(d,mapping) or group(d) in auto_groups or remote.quarantined(d)))
                try:
                    if wanted and path not in states:
                        # Do not take a device away from the compositor mid-press.
                        if evdev_query(d.active_keys):continue
                        if virtual is None:virtual=VirtualRemote()
                        d.grab()
                        blocked[path]=set(evdev_query(d.active_keys))
                        try:list(d.read())
                        except BlockingIOError:pass
                        states[path]=KeyState(K.KEY_ESC,repeat,emitter(d),lambda:transition('EscapeHome'))
                        native_back.pop(path,None)
                    elif not wanted and path in states and not states[path].keys and not blocked[path]:
                        states.pop(path).release()
                        blocked.pop(path,None)
                        d.ungrab()
                except OSError as exc:
                    if now-last_grab_warning.get(path,-10)>=10:
                        last_grab_warning[path]=now
                        print(f'Input device unavailable: {path}: {exc}',flush=True)
                    remove(path)
            ready,_,_=select.select(list(devices.values()),[],[],.5 if idle.standby else .02)
            # Process physical releases before generating repeats.
            for d in ready:
                path=d.path
                try:
                    for e in d.read():
                        state=states.get(path)
                        if e.type==K.EV_SYN and e.code==K.SYN_DROPPED:
                            warn(path,'evdev queue overrun; resynchronizing')
                            dropped.add(path)
                            if state:state.release()
                            native_back.pop(path,None)
                            continue
                        if path in dropped:
                            if e.type==K.EV_SYN and e.code==K.SYN_REPORT:
                                dropped.discard(path)
                                if state:blocked[path].update(evdev_query(d.active_keys))
                            continue
                        if e.type in (K.EV_REL,K.EV_ABS) and path in pointers:
                            if not overlay.consume_standby(1):idle.activity()
                        if e.type!=K.EV_KEY:continue
                        if e.value and (overlay.consume_standby(e.value) or idle.activity()):
                            if state:
                                blocked[path].add(e.code)
                                state.release()
                            continue
                        # Thumb buttons are always appliance navigation, not
                        # browser history. The native Cog bridge filters the
                        # original mouse events; no grab of normal mouse input.
                        side=mouse_side_action(e.code) if path in pointer_interfaces else None
                        if side:
                            if state and e.code in blocked[path]:
                                if e.value==0:blocked[path].discard(e.code)
                                continue
                            if e.value==1:
                                if side=='Home':transition('Home')
                                elif not action(K.KEY_ESC,1):
                                    try:
                                        if virtual is None:virtual=VirtualRemote()
                                        virtual.emit(K.KEY_ESC,1)
                                        virtual.emit(K.KEY_ESC,0)
                                    except OSError as exc:warn(path,f'mouse Back unavailable: {exc}')
                            continue
                        if overlay.visible:
                            if state and e.code in blocked[path]:
                                if e.value==0:blocked[path].discard(e.code)
                                continue
                            # The interactive mouse stays native. Its physical
                            # release authorizes only the isolated overlay hit.
                            if path in pointers and not state and e.code==K.BTN_LEFT:
                                overlay.pointer_button(path,e.value)
                                continue
                            # The root manager handles the menu directly, even
                            # if the HID interface has not been grabbed yet or
                            # a learned mapping is in effect.
                            code=mapping.get('keys',{}).get(str(e.code)) if matches(d,mapping.get('device')) else None
                            if code is None:code=aliases.get(e.code,e.code)
                            if e.value==1:
                                key=(group(d),code)
                                now=time.monotonic()
                                old=last_pulse.get(key)
                                if not (old and old[0]!=path and now-old[1]<.14):
                                    last_pulse[key]=(path,now)
                                    action(code,1)
                            continue
                        if not state:
                            if remote.learning(d):continue
                            if not overlay.visible and e.code in (K.KEY_ESC,K.KEY_BACK):
                                if e.value==1:native_back.setdefault(path,time.monotonic())
                                if e.value==0:native_back.pop(path,None)
                            action(e.code,e.value)
                            continue
                        if remote.learning(d):
                            blocked[path].update(state.keys)
                            state.release()
                        if e.code in blocked[path]:
                            if e.value==0:blocked[path].discard(e.code)
                            continue
                        if remote.capture(d,e,mapping):continue
                        code=mapping.get('keys',{}).get(str(e.code)) if matches(d,mapping.get('device')) else None
                        if code is None:code=aliases.get(e.code,e.code)
                        state.event(e.code,code,e.value,time.monotonic())
                except BlockingIOError:pass
                except OSError as exc:
                    warn(path,f'input device unavailable: {exc}')
                    remove(path)
            now=time.monotonic()
            active={}
            for path,state in list(states.items()):
                d=devices[path]
                try:
                    physical=set(evdev_query(d.active_keys))
                    active[path]=physical
                    blocked[path].intersection_update(physical)
                    remote.reconcile(d,physical)
                    if state.reconcile(physical):warn(path,'reconciled missing key release')
                    state.hold=config.get('back_hold_ms',1500)/1000
                    if remote.learning(d):state.release()
                    elif state.tick(now):warn(path,'repeat limit reached; waiting for physical release')
                except OSError as exc:
                    warn(path,f'input device unavailable: {exc}')
                    remove(path)
            for path,physical in active.items():
                if path not in devices or path in pointers:continue
                d=devices[path]
                siblings=[p for p,other in devices.items() if group(other)==group(d) and (p not in pointers or overlay.visible)]
                if all(p in states and p in active and p not in dropped and not active[p] for p in siblings):
                    remote.grabbed(d)
            for path,started in list(native_back.items()):
                if started is not None and now-started>=config.get('back_hold_ms',1500)/1000:
                    try:
                        if set(evdev_query(devices[path].active_keys)) & {K.KEY_ESC,K.KEY_BACK}:transition('EscapeHome')
                    except OSError as exc:
                        warn(path,f'input device unavailable: {exc}')
                        remove(path)
                        continue
                    native_back[path]=None
    finally:
        appearance.hint_source='keyboard'
        for path in list(devices):remove(path)
        if virtual:virtual.close()
