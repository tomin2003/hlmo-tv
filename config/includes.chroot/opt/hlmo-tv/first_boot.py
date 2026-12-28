# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded, unattended discovery for the one-shot remote setup."""
import re
import threading
import time
import logging
import storage
import pairing
from bluetooth_input import advertised_input

guard = threading.Lock()
cancel = threading.Event()
thread = None
state = {'phase': 'idle', 'name': '', 'error': ''}
DEVICE = 'org.bluez.Device1'
ADAPTER = 'org.bluez.Adapter1'


def pending():
    return (storage.STATE/'first-boot-pending').is_file()


def status():
    with guard:
        return {'pending': pending(), **state}


def active():
    with guard:
        return thread is not None and thread.is_alive()


def publish(phase, name='', error=''):
    with guard:
        state.update(phase=phase, name=name, error=error)


def candidates(objects, adapter):
    """Only recently advertising input devices, not cached devices or audio accessories."""
    found = {}
    for path, interfaces in objects.items():
        p = interfaces.get(DEVICE, {})
        mac = p.get('Address', '').upper()
        if (p.get('Adapter') == adapter and 'RSSI' in p and
                not p.get('Paired') and not p.get('Blocked') and
                advertised_input(p) and re.fullmatch(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}', mac)):
            found[mac] = str(p.get('Alias') or p.get('Name') or 'Bluetooth remote')[:100]
    return found


def discover(stop):
    # A private bus connection owns its own discovery session, so stopping
    # setup never stops another client's scan. GI is imported only on-device.
    from gi.repository import Gio
    address = Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None)
    bus = Gio.DBusConnection.new_for_address_sync(address,
        Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION,
        None, None)
    adapter = None
    scanning = False
    def call(path, interface, method):
        return bus.call_sync('org.bluez', path, interface, method, None, None,
                             Gio.DBusCallFlags.NONE, 3000, None).unpack()
    def objects():
        return call('/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects')[0]
    try:
        from bluetooth import set_power
        set_power(True)
        if stop.is_set():return None
        baseline = objects()
        adapters = [path for path, i in baseline.items()
                    if i.get(ADAPTER, {}).get('Powered')]
        if len(adapters) != 1:
            raise RuntimeError('No single Bluetooth controller available. Use manual setup.')
        adapter = adapters[0]
        old_rssi = {i[DEVICE].get('Address','').upper(): i[DEVICE]['RSSI']
                    for i in baseline.values() if 'RSSI' in i.get(DEVICE,{})}
        call(adapter, ADAPTER, 'StartDiscovery')
        scanning = True
        deadline = time.monotonic() + 45
        first = None
        seen = {}
        while not stop.is_set() and time.monotonic() < deadline:
            snapshot = objects()
            recent = candidates(snapshot, adapter)
            fresh = {i[DEVICE].get('Address','').upper() for i in snapshot.values()
                     if 'RSSI' in i.get(DEVICE,{}) and old_rssi.get(i[DEVICE].get('Address','').upper()) != i[DEVICE]['RSSI']}
            seen.update({mac:name for mac,name in recent.items() if mac in fresh})
            if len(seen) > 1:
                raise RuntimeError('Multiple Bluetooth input devices found. Use manual setup.')
            if seen:
                first = first or time.monotonic()
                # Allow time for other nearby input devices to appear.
                if time.monotonic() - first >= 4:
                    mac, name = next(iter(seen.items()))
                    if mac in recent:return mac, name
            stop.wait(.5)
        return None
    finally:
        if scanning:
            try: call(adapter, ADAPTER, 'StopDiscovery')
            except Exception: logging.warning('Could not stop first-boot Bluetooth discovery')
        bus.close_sync(None)


def work():
    attempt = None
    try:
        result = discover(cancel)
        if cancel.is_set():
            publish('idle')
            return
        if not result:
            publish('timeout', error='No remote found. Try again or skip setup.')
            return
        mac, name = result
        publish('pairing', name)
        attempt = pairing.pair(mac, automatic=True)
        cancelling = False
        while True:
            d = pairing.status()
            if d['attempt'] != attempt:
                raise RuntimeError('Pairing interrupted.')
            if not d['busy']:
                if cancel.is_set():
                    publish('idle')
                elif d['error']:
                    publish('manual', name, d['error'])
                else:
                    # The automatic agent only succeeds after verifying an input device.
                    (storage.STATE/'first-boot-pending').unlink(missing_ok=True)
                    publish('paired', name)
                return
            if cancel.is_set():
                if not cancelling:
                    pairing.reply({'attempt':attempt, 'cancel':True})
                    cancelling = True
                time.sleep(.25)
            else:
                cancel.wait(.25)
    except Exception as exc:
        logging.warning('First-boot remote setup failed: %s', exc)
        if cancel.is_set():
            publish('idle')
        else:
            publish('manual', error=str(exc) if isinstance(exc, RuntimeError) else
                    'Automatic Bluetooth setup unavailable. Use manual setup.')


def start():
    global thread
    with guard:
        if not pending():
            return {'pending':False, **state}
        if thread is not None and thread.is_alive():
            return {'pending':True, **state}
        if pairing.status()['busy']:
            raise RuntimeError('Finish or cancel Bluetooth pairing first.')
        cancel.clear()
        state.update(phase='scanning', name='', error='')
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        return {'pending':True, **state}


def stop():
    with guard:
        worker = thread
        cancel.set()
    if worker and worker.is_alive():
        worker.join(timeout=8)
        if worker.is_alive():
            raise RuntimeError('Still stopping Bluetooth setup. Try again.')
    publish('idle')
    return status()


def complete():
    stop()
    with pairing.lock:
        if pairing.busy:
            raise RuntimeError('Finish or cancel Bluetooth pairing first.')
        (storage.STATE/'first-boot-pending').unlink(missing_ok=True)
    return {'pending': False}
