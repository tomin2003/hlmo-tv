# SPDX-License-Identifier: GPL-3.0-or-later
"""One pairing transaction. Only the BlueZ owner may call the exported agent."""
import json
import socket
import sys
import time
from gi.repository import Gio, GLib
from bluetooth_input import HID, input_present, advertised_input

DEVICE = 'org.bluez.Device1'
MANAGER = 'org.bluez.AgentManager1'
PROPS = 'org.freedesktop.DBus.Properties'
AGENT = '/hlmo/agent'
METHODS = {
    'Release': ('', ''), 'Cancel': ('', ''),
    'RequestPinCode': ('o', 's'), 'RequestPasskey': ('o', 'u'),
    'DisplayPinCode': ('os', ''), 'DisplayPasskey': ('ouq', ''),
    'RequestConfirmation': ('ou', ''), 'RequestAuthorization': ('o', ''),
    'AuthorizeService': ('os', ''),
}


def interface():
    methods = []
    for name, (inputs, outputs) in METHODS.items():
        args = ''.join(f'<arg type="{t}" direction="{direction}"/>'
                       for direction, types in [('in', inputs), ('out', outputs)] for t in types)
        methods.append(f'<method name="{name}">{args}</method>')
    return Gio.DBusNodeInfo.new_for_xml(
        '<node><interface name="org.bluez.Agent1">' + ''.join(methods) + '</interface></node>')


class Pairing:
    def __init__(self, channel, mac, automatic=False):
        self.channel = channel
        self.mac = mac.upper()
        self.automatic = automatic
        self.loop = GLib.MainLoop()
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.owner = self.bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus',
            'org.freedesktop.DBus', 'GetNameOwner', GLib.Variant('(s)', ('org.bluez',)),
            None, Gio.DBusCallFlags.NONE, 3000, None).unpack()[0]
        self.request = None
        self.serial = 0
        self.result = None
        self.pairing = False

    def call(self, path, iface, method, params=None):
        return self.bus.call_sync(self.owner, path, iface, method, params, None,
                                  Gio.DBusCallFlags.NONE, 3000, None).unpack()

    def send(self, **data):
        self.channel.send(json.dumps(data).encode())

    def clear(self):
        if self.request:
            self.request.return_dbus_error('org.bluez.Error.Rejected', 'Request cancelled')
            self.request = None
        self.send(prompt=None)

    def finish(self, result, cancel=False):
        if self.result is not None:
            return False
        self.result = result
        self.clear()
        if cancel and self.pairing:
            try:
                self.call(self.path, DEVICE, 'CancelPairing')
            except GLib.Error:
                pass  # BlueZ may already have completed or removed the device.
        self.loop.quit()
        return False

    def agent(self, bus, sender, path, iface, method, params, invocation):
        args = params.unpack()
        if sender != self.owner or (args and args[0] != self.path):
            invocation.return_dbus_error('org.bluez.Error.Rejected', 'Unexpected device')
            return
        if method in ('Cancel', 'Release'):
            invocation.return_value(None)
            self.clear()
            if method == 'Release':
                self.finish('Bluetooth agent released. Try again.')
            return
        self.clear()
        self.serial += 1
        if self.automatic:
            # Just Works is scoped to the selected, freshly discovered remote.
            # Never auto-confirm numeric comparison, passkeys or unrelated services.
            allowed = method == 'RequestAuthorization' or (
                method == 'AuthorizeService' and args[1].lower() in HID)
            if allowed:
                invocation.return_value(None)
                return
            invocation.return_dbus_error('org.bluez.Error.Rejected', 'Manual confirmation required')
            self.finish('This remote requires manual Bluetooth pairing.', True)
            return
        if method.startswith('Display'):
            code = str(args[1]) if method == 'DisplayPinCode' else f'{args[1]:06d}'
            kind, message = 'display', f'Type {code} on the Bluetooth device, then Enter'
            invocation.return_value(None)
        else:
            self.request = invocation
            self.method = method
            kind = 'pin' if method in ('RequestPinCode', 'RequestPasskey') else 'confirm'
            if method == 'RequestConfirmation':
                message = f'Confirm code {args[1]:06d} on both devices'
            else:
                message = {'RequestPinCode': 'Enter device PIN', 'RequestPasskey': 'Enter numeric passkey',
                           'AuthorizeService': 'Allow Bluetooth service?',
                           'RequestAuthorization': 'Allow pairing?'}[method]
        self.send(prompt=dict(id=self.serial, kind=kind, message=message))

    def receive(self, *_):
        data = json.loads(self.channel.recv(4096))
        if data.get('cancel'):
            if self.pairing:
                return self.finish('Pairing cancelled.', True)
            return self.finish('Paired. Input check stopped.')
        if self.request and data.get('id') == self.serial:
            value = data.get('value', '')
            if not data.get('accept'):
                return self.finish('Pairing rejected.', True)
            response = None
            if self.method == 'RequestPasskey':
                if not value.isascii() or not value.isdigit() or len(value) > 6:
                    return self.finish('Invalid numeric passkey.', True)
                response = GLib.Variant('(u)', (int(value),))
            elif self.method == 'RequestPinCode':
                if not value or '\0' in value or len(value.encode()) > 16:
                    return self.finish('Invalid PIN.', True)
                response = GLib.Variant('(s)', (value,))
            self.request.return_value(response)
            self.request = None
            self.clear()
        return True

    def properties(self):
        return self.call(self.path, PROPS, 'GetAll', GLib.Variant('(s)', (DEVICE,)))[0]

    def ready(self):
        try:
            props = self.properties()
        except GLib.Error:
            return self.finish('Bluetooth device disappeared. Scan again.')
        addresses = {self.mac, props.get('Address', '').upper()}
        if (props.get('Connected') and props.get('ServicesResolved') and
                input_present(addresses)):
            if self.automatic:
                try:
                    self.call(self.path, PROPS, 'Set', GLib.Variant('(ssv)',
                              (DEVICE, 'Trusted', GLib.Variant('b', True))))
                except GLib.Error:
                    return self.finish('Could not trust connected remote.')
            return self.finish('')
        if time.monotonic() >= self.until:
            return self.finish('Paired, but no input detected. Wake the remote and reconnect.')
        return True

    def paired(self, bus, result):
        try:
            bus.call_finish(result)
            self.pairing = False
            self.clear()
            props = self.properties()
            if not props.get('Paired'):
                return self.finish('Pairing did not complete.')
            if not self.automatic:
                self.call(self.path, PROPS, 'Set', GLib.Variant('(ssv)',
                          (DEVICE, 'Trusted', GLib.Variant('b', True))))
            if self.automatic and not props.get('Connected'):
                # Pairing alone is not sufficient. Initiate the connection
                # and let the existing input readiness probe verify it.
                self.bus.call(self.owner, self.path, DEVICE, 'Connect', None, None,
                              Gio.DBusCallFlags.NONE, 15000, None, None)
            if self.automatic or self.hid or HID.intersection(props.get('UUIDs', [])):
                self.until = time.monotonic() + 15
                GLib.timeout_add(500, self.ready)
            else:
                self.finish('')
        except GLib.Error as exc:
            self.finish(exc.message, exc.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT))

    def run(self):
        objects = self.call('/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects')[0]
        matches = [(p, i[DEVICE]) for p, i in objects.items()
                   if i.get(DEVICE, {}).get('Address', '').upper() == self.mac]
        if len(matches) != 1:
            return 'Cannot identify accessory. Scan again.'
        self.path, props = matches[0]
        if self.automatic and (props.get('Paired') or props.get('Blocked') or not advertised_input(props)):
            return 'Remote is no longer eligible for automatic pairing. Use manual setup.'
        self.hid = bool(HID.intersection(props.get('UUIDs', [])))
        node = interface()
        self.bus.register_object(AGENT, node.interfaces[0], self.agent, None, None)
        self.bus.signal_subscribe('org.freedesktop.DBus', 'org.freedesktop.DBus',
            'NameOwnerChanged', '/org/freedesktop/DBus', 'org.bluez', Gio.DBusSignalFlags.NONE,
            lambda *_: self.finish('Bluetooth restarted. Try again.'))
        self.call('/org/bluez', MANAGER, 'RegisterAgent', GLib.Variant('(os)', (AGENT, 'NoInputNoOutput' if self.automatic else 'KeyboardDisplay')))
        try:
            GLib.io_add_watch(self.channel.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, self.receive)
            self.pairing = True
            self.bus.call(self.owner, self.path, DEVICE, 'Pair', None, None,
                          Gio.DBusCallFlags.NONE, 95000, None, self.paired)
            GLib.timeout_add_seconds(90, lambda: self.finish('Pairing timed out.', True) if self.pairing else False)
            self.loop.run()
            return self.result
        finally:
            try:
                self.call('/org/bluez', MANAGER, 'UnregisterAgent', GLib.Variant('(o)', (AGENT,)))
            except GLib.Error:
                pass  # The private helper exits and drops its bus connection.


if __name__ == '__main__':
    with socket.socket(fileno=int(sys.argv[2])) as channel:
        try:
            result = Pairing(channel, sys.argv[1], len(sys.argv)>3 and sys.argv[3]=='automatic').run()
        except GLib.Error as exc:
            result = exc.message
        channel.send(json.dumps({'result': result}).encode())

