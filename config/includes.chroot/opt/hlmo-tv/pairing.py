# SPDX-License-Identifier: GPL-3.0-or-later
"""Nonblocking BlueZ pairing agent. All D-Bus calls have deadlines."""
import time
import dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib
import bluetooth as bt


class Rejected(dbus.DBusException):
    _dbus_error_name = 'org.bluez.Error.Rejected'


class Agent(dbus.service.Object):
    def __init__(self, bus, path, stop):
        super().__init__(bus, path)
        self.stop = stop
        self.request = None

    def reject(self):
        request, self.request = self.request, None
        bt.clear_prompt()
        if request:
            request[1](Rejected('Pairing cancelled or timed out'))

    def ask(self, kind, message, ok, fail, convert=lambda _: None):
        self.reject()
        if self.stop.is_set():
            fail(Rejected('Pairing cancelled'))
            return
        bt.offer_prompt(kind, message)
        self.request = (ok, fail, convert, time.monotonic() + 60)

    def poll(self):
        if not self.request:
            return
        ok, fail, convert, deadline = self.request
        answer = bt.take_reply()
        if self.stop.is_set() or time.monotonic() >= deadline:
            self.reject()
        elif answer is not None:
            self.request = None
            bt.clear_prompt()
            try:
                if not answer['accept']:
                    raise Rejected('Pairing rejected')
                value = convert(answer['value'])
            except (ValueError, Rejected) as exc:
                fail(Rejected(str(exc)))
            else:
                if value is None: ok()
                else: ok(value)

    @dbus.service.method('org.bluez.Agent1', in_signature='', out_signature='')
    def Release(self): self.reject()

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='s', async_callbacks=('ok','fail'))
    def RequestPinCode(self, device, ok, fail):
        def convert(v):
            if not v: raise Rejected('Empty PIN')
            return v
        self.ask('pin', 'Enter device PIN', ok, fail, convert)

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='u', async_callbacks=('ok','fail'))
    def RequestPasskey(self, device, ok, fail):
        def convert(v):
            if not v.isascii() or not v.isdecimal() or len(v)>6:
                raise Rejected('Enter a numeric passkey (up to 6 digits)')
            return dbus.UInt32(int(v))
        self.ask('pin', 'Enter numeric passkey', ok, fail, convert)

    @dbus.service.method('org.bluez.Agent1', in_signature='ou', out_signature='', async_callbacks=('ok','fail'))
    def RequestConfirmation(self, device, passkey, ok, fail):
        self.ask('confirm', f'Confirm code {passkey:06d} on both devices', ok, fail)

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='', async_callbacks=('ok','fail'))
    def RequestAuthorization(self, device, ok, fail):
        self.ask('confirm', 'Allow pairing?', ok, fail)

    @dbus.service.method('org.bluez.Agent1', in_signature='os', out_signature='', async_callbacks=('ok','fail'))
    def AuthorizeService(self, device, uuid, ok, fail):
        self.ask('confirm', 'Allow Bluetooth service?', ok, fail)

    @dbus.service.method('org.bluez.Agent1', in_signature='os', out_signature='')
    def DisplayPinCode(self, device, pincode):
        bt.offer_prompt('display', 'Type '+str(pincode)+' on the Bluetooth device')

    @dbus.service.method('org.bluez.Agent1', in_signature='ouq', out_signature='')
    def DisplayPasskey(self, device, passkey, entered):
        bt.offer_prompt('display', f'Type {passkey:06d} on the Bluetooth device, then Enter')

    @dbus.service.method('org.bluez.Agent1', in_signature='', out_signature='')
    def Cancel(self): self.reject()


def pair_device(mac, stop):
    bus = bt.open_bus(dbus.mainloop.glib.DBusGMainLoop())
    agent = manager = timer = watcher = dev = None
    registered = False
    loop = GLib.MainLoop()
    failure = None
    phase = 'pair'
    cancelled_at = None
    deadline = time.monotonic() + 90

    def finish(exc=None):
        nonlocal failure
        failure = exc
        loop.quit()

    def cancel_pair():
        nonlocal cancelled_at
        if cancelled_at is not None:
            return
        cancelled_at = time.monotonic()
        agent.reject()
        if phase == 'pair':
            dev.CancelPairing(reply_handler=lambda: finish('Pairing cancelled'),
                             error_handler=lambda _: finish('Pairing cancelled'), timeout=4)
        else:
            dev.Disconnect(reply_handler=lambda: finish('Connection cancelled'),
                           error_handler=lambda _: finish('Connection cancelled'), timeout=4)

    def tick():
        try:
            agent.poll()
            now = time.monotonic()
            if stop.is_set() or now >= deadline:
                cancel_pair()
            if cancelled_at is not None and now-cancelled_at >= 5:
                finish('Bluetooth operation cancelled or timed out')
        except Exception as exc:
            finish(exc)
        return True

    def paired():
        nonlocal phase, deadline
        try:
            if stop.is_set() or cancelled_at is not None:
                cancel_pair()
                return
            props = bt.iface(bus, target, bt.PROPS)
            if not props.Get(bt.DEVICE, 'Paired', timeout=4):
                finish('Pairing did not complete')
                return
            props.Set(bt.DEVICE, 'Trusted', dbus.Boolean(True), signature='ssv', timeout=4)
            if props.Get(bt.DEVICE, 'Connected', timeout=4):
                finish()
                return
            phase = 'connect'
            deadline = time.monotonic() + 25
            dev.Connect(reply_handler=finish, error_handler=finish, timeout=20)
        except Exception as exc:
            finish(exc)

    try:
        data = bt.objects(bus)
        adapter = bt.controller(data)
        if adapter is None or not data[adapter][bt.ADAPTER].get('Powered'):
            raise RuntimeError('Bluetooth controller unavailable or powered off')
        target = bt.device_path(data, adapter, mac)
        manager = bt.iface(bus, '/org/bluez', 'org.bluez.AgentManager1')
        agent = Agent(bus, '/hlmo/agent', stop)
        manager.RegisterAgent('/hlmo/agent', 'KeyboardDisplay', signature='os', timeout=5)
        registered = True
        dev = bt.iface(bus, target, bt.DEVICE)
        def owner_changed(name, old, new):
            if old and old != new:
                finish('Bluetooth restarted. Select Pair again.')
        watcher = bus.add_signal_receiver(owner_changed, signal_name='NameOwnerChanged',
            dbus_interface='org.freedesktop.DBus', bus_name='org.freedesktop.DBus', arg0='org.bluez')
        if stop.is_set():
            return
        timer = GLib.timeout_add(100, tick)
        dev.Pair(reply_handler=paired, error_handler=finish, timeout=85)
        loop.run()
        if failure is not None:
            raise RuntimeError(str(failure))
    finally:
        for cleanup in (lambda: GLib.source_remove(timer) if timer else None,
                        lambda: agent.reject() if agent else None,
                        lambda: dev.CancelPairing(timeout=3) if dev and phase=='pair' and failure is not None and cancelled_at is None else None,
                        lambda: watcher.remove() if watcher else None,
                        lambda: manager.UnregisterAgent('/hlmo/agent', signature='o', timeout=3) if registered else None,
                        lambda: agent.remove_from_connection() if agent else None,
                        bus.close):
            try: cleanup()
            except Exception as exc: bt.log.debug('Bluetooth agent cleanup: %s', exc)
