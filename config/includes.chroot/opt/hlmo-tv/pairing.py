# SPDX-License-Identifier: GPL-3.0-or-later
# A dedicated D-Bus agent, with a bounded interactive prompt.
import logging, threading
import dbus, dbus.service, dbus.mainloop.glib
from gi.repository import GLib
lock=threading.Lock(); pending=None; answer=None; event=threading.Event(); busy=False; error=''
class Rejected(dbus.DBusException):
    _dbus_error_name='org.bluez.Error.Rejected'

def ask(kind, message):
    global pending,answer
    with lock: pending={'kind':kind,'message':message}; answer=None; event.clear()
    event.wait(60)
    with lock: result=answer; pending=None
    if result is None or not result.get('accept'): raise Rejected('Pairing rejected or timed out')
    return result.get('value','')

class Agent(dbus.service.Object):
    @dbus.service.method('org.bluez.Agent1',in_signature='',out_signature='')
    def Release(self): pass
    @dbus.service.method('org.bluez.Agent1',in_signature='o',out_signature='s')
    def RequestPinCode(self,device): return ask('pin','Enter device PIN')
    @dbus.service.method('org.bluez.Agent1',in_signature='o',out_signature='u')
    def RequestPasskey(self,device):
        v=ask('pin','Enter numeric passkey')
        if not v.isdigit() or len(v)>6: raise Rejected('Invalid passkey')
        return dbus.UInt32(int(v))
    @dbus.service.method('org.bluez.Agent1',in_signature='ou',out_signature='')
    def RequestConfirmation(self,device,passkey): ask('confirm',f'Confirm code {passkey:06d} on both devices')
    @dbus.service.method('org.bluez.Agent1',in_signature='o',out_signature='')
    def RequestAuthorization(self,device): ask('confirm','Allow pairing?')
    @dbus.service.method('org.bluez.Agent1',in_signature='os',out_signature='')
    def AuthorizeService(self,device,uuid): ask('confirm','Allow Bluetooth service?')
    @dbus.service.method('org.bluez.Agent1',in_signature='os',out_signature='')
    def DisplayPinCode(self,device,pincode): self.display('Type '+str(pincode)+' on the Bluetooth device')
    @dbus.service.method('org.bluez.Agent1',in_signature='ouq',out_signature='')
    def DisplayPasskey(self,device,passkey,entered): self.display(f'Type {passkey:06d} on the Bluetooth device, then Enter')
    def display(self,message):
        global pending
        with lock: pending={'kind':'display','message':message}
    @dbus.service.method('org.bluez.Agent1',in_signature='',out_signature='')
    def Cancel(self): event.set()

def status():
    with lock: return {'busy':busy,'prompt':pending,'error':error}
def reply(data):
    global answer
    with lock:
        if pending and pending['kind']!='display': answer={'accept':data.get('accept') is True,'value':str(data.get('value',''))[:16]}; event.set()

def pair(mac):
    global busy,error
    with lock:
        if busy: raise RuntimeError('Pairing already in progress')
        busy=True; error=''
    threading.Thread(target=worker,args=(mac,),daemon=True).start()

def worker(mac):
    global busy,pending,error
    loop=None; bus=None; manager=None; agent=None; timer=None; watcher=None
    try:
        dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
        bus=dbus.SystemBus(private=True); loop=GLib.MainLoop()
        agent=Agent(bus,'/hlmo/agent')
        manager=dbus.Interface(bus.get_object('org.bluez','/org/bluez'),'org.bluez.AgentManager1')
        manager.RegisterAgent('/hlmo/agent','KeyboardDisplay')
        manager.RequestDefaultAgent("/hlmo/agent")
        objects=dbus.Interface(bus.get_object('org.bluez','/'),'org.freedesktop.DBus.ObjectManager').GetManagedObjects()
        path=next(p for p,i in objects.items() if 'org.bluez.Device1' in i and str(i['org.bluez.Device1']['Address']).upper()==mac.upper())
        obj=bus.get_object('org.bluez',path); dev=dbus.Interface(obj,'org.bluez.Device1')
        def ok(): loop.quit()
        def fail(e):
            global error
            error=str(e); loop.quit()
        def owner_changed(name,old,new):
            if old and old!=new:
                event.set()
                fail('Bluetooth restarted. Select Pair again.')
        watcher=bus.add_signal_receiver(owner_changed,signal_name='NameOwnerChanged',dbus_interface='org.freedesktop.DBus',arg0='org.bluez')
        dev.Pair(reply_handler=ok,error_handler=fail,timeout=90)
        timer=GLib.timeout_source_new_seconds(95)
        timer.set_callback(lambda *_:(fail('Pairing timed out'),False)[1]);timer.attach()
        loop.run()
        if not error:
            props=dbus.Interface(obj,'org.freedesktop.DBus.Properties')
            if props.Get('org.bluez.Device1','Paired'):
                props.Set('org.bluez.Device1','Trusted',dbus.Boolean(True))
            else: error='Pairing did not complete'
    except Exception as e:
        if not error: error=str(e)
    finally:
        # A BlueZ restart may also invalidate the cleanup objects. Always
        # release the UI's busy state so pairing can be attempted again.
        try:
            for cleanup in (lambda: timer.destroy() if timer else None,
                            lambda: watcher.remove() if watcher else None,
                            lambda: manager.UnregisterAgent('/hlmo/agent') if manager else None,
                            lambda: bus.close() if bus else None):
                try: cleanup()
                except Exception: logging.getLogger(__name__).warning('Bluetooth pairing cleanup failed',exc_info=True)
        finally:
            with lock: busy=False; pending=None
