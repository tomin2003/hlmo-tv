# SPDX-License-Identifier: GPL-3.0-or-later
"""Run under dbus-run-session with a fake BlueZ owner and the real helper."""
import os
from pathlib import Path
import sys
import time
from gi.repository import Gio, GLib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import pairing
import pair_agent as agent

os.environ['DBUS_SYSTEM_BUS_ADDRESS'] = os.environ['DBUS_SESSION_BUS_ADDRESS']
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
mac = '00:11:22:33:44:55'
path = '/org/bluez/hci0/dev_00_11_22_33_44_55'
props = {'Address': GLib.Variant('s', mac), 'Paired': GLib.Variant('b', True)}
calls = []
nodes = []
automatic_auth = False


def service(conn, sender, obj, iface, method, params, invocation):
    calls.append(method)
    if method == 'GetManagedObjects':
        invocation.return_value(GLib.Variant('(a{oa{sa{sv}}})', ({path: {agent.DEVICE: props}},)))
    elif method == 'Pair':
        def confirm(connection, result):
            try:
                connection.call_finish(result)
                props['Paired'] = GLib.Variant('b', True)
                invocation.return_value(None)
            except GLib.Error:
                invocation.return_dbus_error('org.bluez.Error.AuthenticationCanceled', 'cancelled')
        method = 'RequestAuthorization' if automatic_auth else 'RequestConfirmation'
        parameters = GLib.Variant('(o)', (path,)) if automatic_auth else GLib.Variant('(ou)', (path, 123456))
        conn.call(sender, agent.AGENT, 'org.bluez.Agent1', method,
                  parameters, None, Gio.DBusCallFlags.NONE, 5000, None, confirm)
    elif method == 'GetAll':
        invocation.return_value(GLib.Variant('(a{sv})', (props,)))
    else:
        invocation.return_value(None)


def export(obj, iface, methods):
    xml = f'<node><interface name="{iface}">'
    for name, inputs, outputs in methods:
        xml += f'<method name="{name}">'
        for direction, types in [('in', inputs), ('out', outputs)]:
            xml += ''.join(f'<arg direction="{direction}" type="{t}"/>' for t in types)
        xml += '</method>'
    node = Gio.DBusNodeInfo.new_for_xml(xml+'</interface></node>')
    nodes.append(node)
    bus.register_object(obj, node.interfaces[0], service, None, None)


def wait(condition):
    deadline = time.monotonic() + 6
    while not condition():
        GLib.MainContext.default().iteration(False)
        time.sleep(.005)
        assert time.monotonic() < deadline, (calls, pairing.status())


export('/', 'org.freedesktop.DBus.ObjectManager', [('GetManagedObjects', '', ['a{oa{sa{sv}}}'])])
export('/org/bluez', agent.MANAGER, [('RegisterAgent', 'os', ''), ('UnregisterAgent', 'o', '')])
export(path, agent.DEVICE, [('Pair', '', ''), ('CancelPairing', '', ''), ('Connect', '', '')])
export(path, agent.PROPS, [('GetAll', 's', ['a{sv}']), ('Set', 'ssv', '')])
bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
              'RequestName', GLib.Variant('(su)', ('org.bluez', 0)), None, Gio.DBusCallFlags.NONE, 2000, None)
for mode in ('accept', 'cancel', 'hid', 'auto-auth', 'auto-pin', 'restart'):
    if mode.startswith('auto-'):
        automatic_auth = mode == 'auto-auth'
        props['Paired'] = GLib.Variant('b', False)
        props['UUIDs'] = GLib.Variant('as', list(agent.HID))
        calls.clear()
        attempt = pairing.pair(mac, automatic=True)
        if automatic_auth:
            wait(lambda: 'Connect' in calls or not pairing.status()['busy'])
            assert pairing.status()['busy'] and not pairing.status()['prompt']
            assert 'Set' not in calls, 'Automatic pairing trusted a device without verified input'
            pairing.reply(dict(attempt=attempt,cancel=True))
        wait(lambda: not pairing.status()['busy'])
        assert pairing.status()['error'], pairing.status()
        assert 'Set' not in calls
        assert 'UnregisterAgent' in calls
        if mode=='auto-pin':
            assert 'manual' in pairing.status()['error'].lower()
        automatic_auth=False
        props['Paired']=GLib.Variant('b',True)
        print('PASS private D-Bus pairing',mode)
        continue
    if mode == 'hid':
        props['UUIDs'] = GLib.Variant('as', list(agent.HID))
    calls.clear()
    attempt = pairing.pair(mac)
    wait(lambda: pairing.status()['prompt'] or not pairing.status()['busy'])
    prompt = pairing.status()['prompt']
    assert prompt and '123456' in prompt['message'], (calls, pairing.status())
    pairing.reply(dict(attempt='stale', id=prompt['id'], accept=True))
    assert pairing.status()['prompt'] == prompt
    if mode == 'restart':
        bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus',
                      'ReleaseName', GLib.Variant('(s)', ('org.bluez',)), None, Gio.DBusCallFlags.NONE, 2000, None)
    else:
        pairing.reply(dict(attempt=attempt, id=prompt['id'], accept=True, cancel=mode == 'cancel'))
    if mode == 'hid':
        wait(lambda: calls.count('GetAll') >= 2 or not pairing.status()['busy'])
        assert pairing.status()['busy'], 'HID was accepted without a matching input interface'
        pairing.reply(dict(attempt=attempt, cancel=True))
    wait(lambda: not pairing.status()['busy'])
    error = pairing.status()['error']
    if mode == 'accept':
        assert not error and 'Set' in calls, (error, calls)
    elif mode == 'hid':
        assert 'Input check stopped' in error and 'CancelPairing' not in calls
    elif mode == 'cancel':
        assert 'cancelled' in error and 'CancelPairing' in calls, (error, calls)
    else:
        assert 'restarted' in error, error
    assert 'UnregisterAgent' in calls, calls
    print('PASS private D-Bus pairing', mode)

# A different keyboard or an unrelated interface must not count as this remote.
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    node = root/'event3/device'
    (node/'id').mkdir(parents=True)
    (node/'capabilities').mkdir()
    (node/'id/bustype').write_text('0005')
    (node/'capabilities/ev').write_text('120013')
    (node/'uniq').write_text(mac.lower())
    assert agent.input_present({mac}, root)
    assert not agent.input_present({'FF:FF:FF:FF:FF:FF'}, root)
    (node/'capabilities/ev').write_text('1')
    assert not agent.input_present({mac}, root)
print('PASS Bluetooth evdev identity and key capability')

