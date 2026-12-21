# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual dbus-python/GLib agent against a private mock BlueZ bus.
Run with dbus-run-session; no access to the build host's system bus or radio.
"""
import os
import subprocess
import sys
import time
from pathlib import Path
import dbus
import dbus.service
import dbus.mainloop.glib
from gi.repository import GLib

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import bluetooth as bt

ADAPTER='/org/bluez/hci0'
DEVICE=ADAPTER+'/dev_00_11_22_33_44_55'
MAC='00:11:22:33:44:55'
AGENT_MANAGER='org.bluez.AgentManager1'

class Cancelled(dbus.DBusException):
    _dbus_error_name='org.bluez.Error.AuthenticationCanceled'

class State:
    powered=True
    discovering=False
    paired=False
    connected=False
    trusted=False
    agent=None
    pair_reply=None

def server():
    dbus.mainloop.glib.DBusGMainLoop(set_as_default=True)
    bus=dbus.SessionBus()
    name=dbus.service.BusName('org.bluez',bus=bus)
    state=State()

    class Objects(dbus.service.Object):
        @dbus.service.method('org.freedesktop.DBus.ObjectManager',in_signature='',out_signature='a{oa{sa{sv}}}')
        def GetManagedObjects(self):
            return {ADAPTER:{bt.ADAPTER:{'Powered':dbus.Boolean(state.powered),'Discovering':dbus.Boolean(state.discovering)}},
                    DEVICE:{bt.DEVICE:{'Adapter':dbus.ObjectPath(ADAPTER),'Address':MAC,'Alias':'Test accessory',
                                       'Paired':dbus.Boolean(state.paired),'Connected':dbus.Boolean(state.connected)}}}

    class Manager(dbus.service.Object):
        @dbus.service.method(AGENT_MANAGER,in_signature='os',out_signature='',sender_keyword='sender')
        def RegisterAgent(self,path,capability,sender=None):
            state.agent=(sender,path)
        @dbus.service.method(AGENT_MANAGER,in_signature='o',out_signature='')
        def UnregisterAgent(self,path):
            state.agent=None

    class Adapter(dbus.service.Object):
        @dbus.service.method(bt.ADAPTER,in_signature='',out_signature='')
        def StartDiscovery(self):
            state.discovering=True
        @dbus.service.method(bt.ADAPTER,in_signature='',out_signature='')
        def StopDiscovery(self):
            state.discovering=False
        @dbus.service.method(bt.PROPS,in_signature='ssv',out_signature='')
        def Set(self,interface,key,value):
            assert key=='Powered' and not state.discovering and state.pair_reply is None
            state.powered=bool(value)
            if not value: state.connected=False

    class Device(dbus.service.Object):
        @dbus.service.method(bt.DEVICE,in_signature='',out_signature='',async_callbacks=('ok','fail'))
        def Pair(self,ok,fail):
            state.pair_reply=(ok,fail)
            sender,path=state.agent
            agent=dbus.Interface(bus.get_object(sender,path,introspect=False),'org.bluez.Agent1')
            def confirmed():
                if state.pair_reply is None: return
                state.pair_reply=None
                state.paired=True
                ok()
            def rejected(exc):
                if state.pair_reply is None: return
                state.pair_reply=None
                fail(Cancelled(str(exc)))
            agent.RequestConfirmation(dbus.ObjectPath(DEVICE),dbus.UInt32(123456),
                                      reply_handler=confirmed,error_handler=rejected,timeout=8)
        @dbus.service.method(bt.DEVICE,in_signature='',out_signature='')
        def CancelPairing(self):
            if state.pair_reply:
                _,fail=state.pair_reply
                state.pair_reply=None
                fail(Cancelled('Cancelled'))
        @dbus.service.method(bt.DEVICE,in_signature='',out_signature='')
        def Connect(self):
            assert state.paired and state.trusted
            state.connected=True
        @dbus.service.method(bt.DEVICE,in_signature='',out_signature='')
        def Disconnect(self): state.connected=False
        @dbus.service.method(bt.PROPS,in_signature='ss',out_signature='v')
        def Get(self,interface,key):
            return dbus.Boolean({'Paired':state.paired,'Connected':state.connected}[key])
        @dbus.service.method(bt.PROPS,in_signature='ssv',out_signature='')
        def Set(self,interface,key,value):
            assert key=='Trusted'
            state.trusted=bool(value)

    exported=[Objects(name,'/'),Manager(name,'/org/bluez'),Adapter(name,ADAPTER),Device(name,DEVICE)]
    print('ready',flush=True)
    GLib.MainLoop().run()
    return exported

def wait_for(predicate,description):
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        if predicate(): return
        time.sleep(.05)
    raise AssertionError(description+': '+repr(bt.status()))

def test():
    bt.initialize()
    os.environ['DBUS_SYSTEM_BUS_ADDRESS']=os.environ['DBUS_SESSION_BUS_ADDRESS']
    child=subprocess.Popen([sys.executable,__file__,'--server'],stdout=subprocess.PIPE,text=True)
    try:
        # Keep the entire fixture on an isolated session bus.
        assert child.stdout.readline().strip()=='ready'
        assert bt.bluetooth()['powered']
        bt.submit('scan')
        wait_for(lambda:bt.bluetooth()['discovering'],'Discovery starts')
        bt.submit('pair',MAC)
        wait_for(lambda:bt.status()['prompt'] is not None,'Pairing prompt')
        assert not bt.bluetooth()['discovering']
        bt.submit('radio',False)
        wait_for(lambda:not bt.status()['busy'],'Cancel pairing then power off')
        assert not bt.bluetooth()['powered'], bt.status()
        assert bt.status()['prompt'] is None
        bt.submit('radio',True)
        wait_for(lambda:not bt.status()['busy'],'Power on')
        bt.submit('pair',MAC)
        wait_for(lambda:bt.status()['prompt'] is not None,'Pair again')
        bt.reply({'id':bt.status()['prompt']['id'],'accept':True})
        wait_for(lambda:not bt.status()['busy'],'Pair and connect')
        assert bt.bluetooth()['connected'], bt.status()
        assert not bt.status()['error']
        print('Private BlueZ D-Bus fixture: discovery, cancellation, radio power, retry, trust and connect passed.')
    finally:
        bt.cancel()
        child.terminate()
        child.wait(timeout=5)

if __name__=='__main__':
    if '--server' in sys.argv: server()
    else: test()
