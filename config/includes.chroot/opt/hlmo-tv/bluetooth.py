# SPDX-License-Identifier: GPL-3.0-or-later
import re, subprocess
from contextlib import closing, contextmanager
from pathlib import Path
from commands import execute as run

DEVICE = 'org.bluez.Device1'
ADAPTER = 'org.bluez.Adapter1'
HOG = '00001812-0000-1000-8000-00805f9b34fb'
CONTROLLERS = Path('/sys/class/bluetooth')

def bt(*args, **kw): return run('bluetoothctl', *args, **kw)

def adapter():
    show=bt('show')
    if 'Controller ' not in show:
        raise RuntimeError('No Bluetooth controller available')
    return show

def adapter_flag(show,name):
    match=re.search(r'^\s*'+re.escape(name)+r':\s*(yes|no)\s*$',show,re.MULTILINE)
    if not match:
        raise RuntimeError(f'Bluetooth controller did not report {name}')
    return match.group(1)=='yes'

def set_power(on):
    show=adapter()
    if adapter_flag(show,'Powered')!=on:
        bt('power','on' if on else 'off')

def discover():
    show=adapter()
    if not adapter_flag(show,'Powered'):
        raise RuntimeError('Turn Bluetooth on before scanning')
    if not adapter_flag(show,'Discovering'):
        bt('--timeout','10','scan','on',timeout=15)

def bluetooth():
    try: show=bt('show')
    except (RuntimeError,OSError,subprocess.TimeoutExpired):
        return dict(available=False,powered=False,devices=[],error='Bluetooth status unavailable. Try refreshing.')
    devices=[]
    error=''
    if 'Controller ' in show and 'Powered: yes' in show:
        try: lines=bt('devices').splitlines()
        except (RuntimeError,OSError,subprocess.TimeoutExpired):
            lines=[];error='Could not list Bluetooth devices. Try refreshing.'
        for line in lines:
            m=re.match(r'Device ([0-9A-Fa-f:]{17}) (.*)',line)
            if not m: continue
            mac,name=m.groups()
            try: info=bt('info',mac,timeout=4)
            except (RuntimeError,OSError,subprocess.TimeoutExpired): continue
            devices.append(dict(mac=mac,name=name,paired='Paired: yes' in info,connected='Connected: yes' in info))
    return dict(available='Controller ' in show,powered='Powered: yes' in show,devices=devices,error=error)


@contextmanager
def bluez_bus():
    import dbus

    try:
        with closing(dbus.SystemBus(private=True)) as bus:
            yield dbus, bus
    except dbus.DBusException as exc:
        raise RuntimeError('Bluetooth wake settings are unavailable. Check that Bluetooth is on.') from exc


def controller_wake_enabled(adapter_path):
    name = Path(adapter_path).name
    if not re.fullmatch(r'hci[0-9]+', name):
        return False
    try:
        controller = (CONTROLLERS / name / 'device').resolve(strict=True)
        if (controller / 'driver').resolve().name == 'btusb':
            # btusb uses the USB device's wake flag, one level above the interface.
            controller = controller.parent
        return (controller / 'power/wakeup').read_text().strip() == 'enabled'
    except OSError:
        return False


def wake_inputs(objects):
    controllers = {
        path: controller_wake_enabled(path)
        for path, interfaces in objects.items()
        if interfaces.get(ADAPTER, {}).get('Powered')
    }
    inputs = []
    for path, interfaces in objects.items():
        dev = interfaces.get(DEVICE, {})
        adapter = dev.get('Adapter')
        if (adapter in controllers and dev.get('Paired') and dev.get('Bonded', True)
                and not dev.get('Blocked') and 'WakeAllowed' in dev
                and HOG in dev.get('UUIDs', ())):
            inputs.append(dict(id=str(path), name=str(dev.get('Alias') or dev['Address']),
                               allowed=bool(dev['WakeAllowed']), controller_wake=controllers[adapter]))
    return sorted(inputs, key=lambda item: (item['name'].casefold(), item['id']))


def managed_inputs(dbus, bus):
    root = bus.get_object('org.bluez', '/', introspect=False)
    manager = dbus.Interface(root, 'org.freedesktop.DBus.ObjectManager')
    return wake_inputs(manager.GetManagedObjects(timeout=3))


def wake_devices():
    with bluez_bus() as (dbus, bus):
        return managed_inputs(dbus, bus)


def set_wake(path, allowed):
    with bluez_bus() as (dbus, bus):
        if not any(item['id'] == path for item in managed_inputs(dbus, bus)):
            raise RuntimeError('This Bluetooth input device no longer exposes wake settings.')
        obj = bus.get_object('org.bluez', path, introspect=False)
        props = dbus.Interface(obj, 'org.freedesktop.DBus.Properties')
        props.Set(DEVICE, 'WakeAllowed', dbus.Boolean(allowed), timeout=3)
        if bool(props.Get(DEVICE, 'WakeAllowed', timeout=3)) != allowed:
            raise RuntimeError('BlueZ did not apply the wake setting.')

