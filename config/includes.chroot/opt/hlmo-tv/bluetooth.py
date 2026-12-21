# SPDX-License-Identifier: GPL-3.0-or-later
"""One serialized Bluetooth operation, with cancellable discovery and pairing."""
import logging
import threading

BLUEZ = 'org.bluez'
ADAPTER = BLUEZ + '.Adapter1'
DEVICE = BLUEZ + '.Device1'
PROPS = 'org.freedesktop.DBus.Properties'
log = logging.getLogger(__name__)
lock = threading.RLock()
operation = None
queued = None
error = ''
prompt = None
reply_value = None
prompt_id = 0


def initialize():
    # dbus-python requires GLib thread initialization before other threads.
    import dbus.mainloop.glib
    dbus.mainloop.glib.threads_init()


def open_bus(mainloop=None):
    import dbus
    return dbus.SystemBus(private=True, **({'mainloop': mainloop} if mainloop is not None else {}))


def iface(bus, path, interface):
    import dbus
    return dbus.Interface(bus.get_object(BLUEZ, path, introspect=False), interface)


def objects(bus):
    return iface(bus, '/', 'org.freedesktop.DBus.ObjectManager').GetManagedObjects(timeout=4)


def controller(data):
    return next(iter(sorted(p for p, i in data.items() if ADAPTER in i)), None)


def status():
    with lock:
        return dict(busy=operation is not None, operation=queued[0] if queued else operation[0] if operation else '',
                    prompt=prompt, error=error)


def bluetooth():
    result = dict(available=False, powered=False, discovering=False, connected=False, devices=[], error='')
    bus = None
    try:
        bus = open_bus()
        data = objects(bus)
        path = controller(data)
        if path is not None:
            adapter = data[path][ADAPTER]
            result.update(available=True, powered=bool(adapter.get('Powered')), discovering=bool(adapter.get('Discovering')))
            if result['powered']:
                for interfaces in data.values():
                    p = interfaces.get(DEVICE)
                    if not p or p.get('Adapter') != path or not p.get('Address'):
                        continue
                    mac = str(p['Address'])
                    result['devices'].append(dict(mac=mac, name=str(p.get('Alias') or p.get('Name') or mac),
                                                  paired=bool(p.get('Paired')), connected=bool(p.get('Connected'))))
                result['devices'].sort(key=lambda d: (not d['connected'], not d['paired'], d['name'].casefold(), d['mac']))
                result['connected'] = any(d['connected'] for d in result['devices'])
    except Exception as exc:
        result['error'] = 'Bluetooth status unavailable. Try refreshing.'
        log.debug('Bluetooth snapshot: %s', exc)
    finally:
        if bus is not None:
            try: bus.close()
            except Exception: pass
    state = status()
    result.update(busy=state['busy'], operation=state['operation'], operation_error=state['error'])
    return result


def offer_prompt(kind, message):
    global prompt, prompt_id, reply_value
    with lock:
        prompt_id += 1
        prompt = dict(id=prompt_id, kind=kind, message=message)
        reply_value = None


def clear_prompt():
    global prompt, reply_value
    with lock:
        prompt = reply_value = None


def reply(data):
    global reply_value
    with lock:
        if prompt and prompt['kind'] != 'display' and data.get('id') == prompt['id']:
            reply_value = dict(accept=data.get('accept') is True, value=str(data.get('value', ''))[:16])


def take_reply():
    global reply_value
    with lock:
        value, reply_value = reply_value, None
        return value


def submit(kind, value=None):
    global operation, queued, error
    with lock:
        if operation:
            if kind == 'scan' and operation[0] == 'scan' and not queued:
                return
            # Power off and switching from discovery to a selected device
            # release the current operation before touching the adapter.
            if (kind == 'radio' and value is False) or (operation[0] == 'scan' and kind in ('pair','connect','radio')):
                queued = (kind, value)
                operation[2].set()
                return
            raise RuntimeError('Bluetooth is busy. Cancel the current operation first.')
        error = ''
        operation = (kind, value, threading.Event())
        try:
            threading.Thread(target=worker, daemon=True, name='hlmo-bluetooth').start()
        except Exception:
            operation = None
            raise


def cancel():
    global queued
    with lock:
        queued = None
        if operation:
            operation[2].set()


def worker():
    global operation, queued, error
    while True:
        with lock:
            kind, value, stop = operation
        failure = ''
        try:
            perform(kind, value, stop)
        except Exception as exc:
            if not stop.is_set():
                failure = str(exc) or 'Bluetooth operation failed'
                log.warning('Bluetooth %s: %s', kind, failure)
        finally:
            clear_prompt()
            with lock:
                error = failure
                if queued:
                    kind, value = queued
                    queued = None
                    operation = (kind, value, threading.Event())
                else:
                    operation = None
                    return


def perform(kind, value, stop):
    if stop.is_set():
        return
    if kind == 'pair':
        from pairing import pair_device
        return pair_device(value, stop)
    import dbus
    bus = open_bus()
    try:
        data = objects(bus)
        path = controller(data)
        if path is None:
            raise RuntimeError('No Bluetooth controller available')
        adapter = iface(bus, path, ADAPTER)
        if kind == 'radio':
            if bool(data[path][ADAPTER].get('Powered')) != value:
                iface(bus, path, PROPS).Set(ADAPTER, 'Powered', dbus.Boolean(value), signature='ssv', timeout=10)
        elif not data[path][ADAPTER].get('Powered'):
            raise RuntimeError('Turn Bluetooth on first')
        elif kind == 'scan':
            # Discovery is owned by this private bus, never by a detached CLI.
            adapter.StartDiscovery(timeout=5)
            try:
                stop.wait(10)
            finally:
                adapter.StopDiscovery(timeout=5)
        else:
            target = device_path(data, path, value)
            if kind == 'remove':
                adapter.RemoveDevice(target, timeout=8)
            else:
                dev = iface(bus, target, DEVICE)
                if kind == 'connect':
                    dev.Connect(timeout=20)
                elif kind == 'disconnect':
                    dev.Disconnect(timeout=8)
                else:
                    raise RuntimeError('Unknown Bluetooth operation')
    finally:
        bus.close()


def device_path(data, adapter, mac):
    for path, interfaces in data.items():
        p = interfaces.get(DEVICE, {})
        if p.get('Adapter') == adapter and str(p.get('Address','')).upper() == mac.upper():
            return path
    raise RuntimeError('Bluetooth device disappeared. Scan again.')
