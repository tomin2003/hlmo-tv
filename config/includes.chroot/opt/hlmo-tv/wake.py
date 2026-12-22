# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in wake for one trusted HID-over-GATT device and its controller path."""
from pathlib import Path
import re
import threading
import time

import config_store

BLUEZ = 'org.bluez'
DEVICE = BLUEZ + '.Device1'
HOGP = '00001812-0000-1000-8000-00805f9b34fb'
ACPI = Path('/proc/acpi/wakeup')
SYS = Path('/sys')
guard = threading.Lock()
last_result = ''


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''


def sleep_modes():
    """Read the kernel's runtime suspend choices, including the active mode."""
    states = read(SYS/'power/state').split()
    if 'mem' not in states:
        return dict(modes='s2idle only' if 'freeze' in states else 'Suspend unavailable',
                    sleep_mode=None, sleep_modes=[])
    raw = read(SYS/'power/mem_sleep')
    tokens = raw.split()
    choices = [mode for mode in ('s2idle', 'shallow', 'deep')
               if mode in tokens or f'[{mode}]' in tokens]
    active = next((mode for mode in choices if f'[{mode}]' in tokens), None)
    return dict(modes=raw.replace('deep', 'S3/deep') or 'mem (mode unknown)',
                sleep_mode=active, sleep_modes=choices)


def set_sleep_mode(mode):
    # This changes the next mem suspend target without initiating sleep.
    with guard:
        info = sleep_modes()
        if not info['sleep_mode'] or mode not in info['sleep_modes']:
            raise RuntimeError('Sleep mode unavailable')
        if mode != info['sleep_mode']:
            (SYS/'power/mem_sleep').write_text(mode + '\n')
            if sleep_modes()['sleep_mode'] != mode:
                raise RuntimeError('Could not confirm sleep mode. Refresh wake status.')


def remotes(bus, *, eligible=True):
    import dbus
    manager = dbus.Interface(bus.get_object(BLUEZ, '/'), 'org.freedesktop.DBus.ObjectManager')
    devices = {}
    for path, interfaces in manager.GetManagedObjects(timeout=4).items():
        props = interfaces.get(DEVICE, {})
        if not props or 'WakeAllowed' not in props:
            continue
        if eligible and not (props.get('Trusted') and props.get('Paired') and not props.get('Blocked')
                and HOGP in props.get('UUIDs', ())):
            continue
        if re.fullmatch(r'/org/bluez/hci[0-9]+/dev_[A-Fa-f0-9_]+', path):
            devices[str(path)] = props
    return devices


def controller(path):
    # Only follow the selected HCI device. Never toggle every XHC in the machine.
    node = (SYS/'class/bluetooth'/path.split('/')[3]/'device').resolve()
    switches = []
    firmware = None
    for parent in (node, *node.parents):
        if not parent.is_relative_to(SYS/'devices'):
            break
        switch = parent/'power/wakeup'
        if read(switch) in ('enabled', 'disabled'):
            switches.append(switch)
        if re.fullmatch(r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]', parent.name):
            for line in read(ACPI).splitlines():
                fields = line.split()
                if len(fields) >= 4 and fields[-1] == 'pci:' + parent.name:
                    firmware = (fields[0], fields[2].lstrip('*'))
                    break
            break
    return switches, firmware


def bus_error(operation, exc):
    name = exc.get_dbus_name() or 'D-Bus error'
    detail = ' '.join((exc.get_dbus_message() or '').split())
    # BlueZ sometimes includes a device object path in its error text.
    detail = re.sub(r'/org/bluez/[^ ]+|(?:[0-9a-f]{2}:){5}[0-9a-f]{2}',
                    'remote', detail, flags=re.I)[:120]
    return f'{operation}: {name}' + (f' ({detail})' if detail else '')


def set_wake_allowed(obj, enabled):
    """Only save a selection after BlueZ reports the requested value."""
    import dbus
    props = dbus.Interface(obj, 'org.freedesktop.DBus.Properties')
    value = dbus.Boolean(enabled, variant_level=1)
    pending = None
    for delay in (0, .2, .5):
        if delay:
            time.sleep(delay)
        try:
            props.Set(DEVICE, 'WakeAllowed', value, timeout=4)
            pending = None
        except dbus.DBusException as exc:
            name = exc.get_dbus_name()
            if name not in ('org.bluez.Error.Busy', 'org.bluez.Error.InProgress',
                            'org.freedesktop.DBus.Error.NoReply', 'org.freedesktop.DBus.Error.Timeout'):
                raise RuntimeError(bus_error('Set WakeAllowed', exc)) from exc
            pending = exc
        # A previous change may have completed while Set was pending. Never
        # duplicate a timed-out write, and never retry a permanent rejection.
        try:
            if bool(props.Get(DEVICE, 'WakeAllowed', timeout=2)) == enabled:
                return
        except dbus.DBusException as exc:
            raise RuntimeError(bus_error('Read WakeAllowed', exc)) from exc
        if pending is None:
            raise RuntimeError(f'BlueZ still reports WakeAllowed {"off" if enabled else "on"} after the change')
        if pending.get_dbus_name() not in ('org.bluez.Error.Busy', 'org.bluez.Error.InProgress'):
            break
    raise RuntimeError(bus_error('Set WakeAllowed', pending)) from pending


def configure(bus, path, props, enabled):
    import dbus
    obj = bus.get_object(BLUEZ, path)
    if enabled:
        switches, firmware = controller(path)
        # ACPI uses toggle semantics. Check current state on each pass.
        if firmware and firmware[1] == 'disabled':
            ACPI.write_text(firmware[0] + '\n')
        for switch in reversed(switches):
            if read(switch) == 'disabled':
                switch.write_text('enabled\n')
    if bool(props['WakeAllowed']) != enabled:
        set_wake_allowed(obj, enabled)


def inventory():
    result = dict(**sleep_modes(), remotes=[], wakeStatus=last_result)
    try:
        import dbus
        devices = remotes(dbus.SystemBus())
        for path, props in devices.items():
            switches, firmware = controller(path)
            states = [read(s) for s in switches]
            result['remotes'].append(dict(
                id=path, label=str(props.get('Alias') or props['Address']),
                subtitle=' · '.join([
                    'Connected' if props.get('Connected') else 'Disconnected',
                    'WakeAllowed ' + ('on' if props['WakeAllowed'] else 'off'),
                    f'Wake nodes {states.count("enabled")}/{len(states)}' if states else 'No wake nodes',
                    'ACPI ' + firmware[1] if firmware else 'ACPI unknown'])))
    except Exception:
        result['wakeStatus'] = 'Bluetooth status unavailable'
    return result


def select(path):
    global last_result
    with guard:
        import dbus
        try:
            bus = dbus.SystemBus()
            devices = remotes(bus)
            if path and path not in devices:
                raise RuntimeError('Choose a paired, trusted BLE remote with wake support')
            old = config_store.read().get('wake_remote', '')
            if path:
                configure(bus, path, devices[path], True)
            try:
                if old and old != path:
                    known = remotes(bus, eligible=False)
                    if old in known:
                        configure(bus, old, known[old], False)
                config_store.save(wake_remote=path)
            except Exception:
                if path and not devices[path]['WakeAllowed']:
                    configure(bus, path, {'WakeAllowed': True}, False)
                raise
            last_result = ''
        except dbus.DBusException as exc:
            raise RuntimeError(bus_error('Bluetooth wake setup', exc)) from exc


def restore(reconnect=False):
    global last_result
    with guard:
        path = config_store.read().get('wake_remote')
        if not path:
            last_result = ''
            return True
        try:
            import dbus
            bus = dbus.SystemBus()
            props = remotes(bus).get(path)
            if props is None:
                last_result = 'Selected remote unavailable'
                return False
            configure(bus, path, props, True)
            if reconnect and not props.get('Connected'):
                dbus.Interface(bus.get_object(BLUEZ, path), DEVICE).Connect(timeout=6)
            last_result = 'Wake configured · test with the power button nearby'
            return True
        except RuntimeError as exc:
            last_result = str(exc)
            return False
        except Exception:
            last_result = 'Wake setup or reconnect failed · press a remote key to retry'
            return False
