# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import audio
import bluetooth
from audio_recovery import AudioRecovery


class Bluetooth(unittest.TestCase):
    def tearDown(self):
        bluetooth.cancel()
        import time
        for _ in range(100):
            if not bluetooth.status()['busy']: break
            time.sleep(.01)
        with bluetooth.lock:
            bluetooth.error=''
            bluetooth.clear_prompt()

    def test_snapshot_uses_one_object_query_and_actual_connection(self):
        adapter='/org/bluez/hci0'
        data={adapter:{bluetooth.ADAPTER:{'Powered':True,'Discovering':True}},
              adapter+'/dev_a':{bluetooth.DEVICE:{'Adapter':adapter,'Address':'00:11:22:33:44:55','Alias':'Keyboard','Paired':True,'Connected':True}},
              adapter+'/dev_b':{bluetooth.DEVICE:{'Adapter':adapter,'Address':'00:11:22:33:44:66','Paired':True,'Connected':False}},
              '/org/bluez/hci1/dev_a':{bluetooth.DEVICE:{'Adapter':'/org/bluez/hci1','Address':'00:11:22:33:44:77','Connected':True}}}
        bus=Mock()
        with patch.object(bluetooth,'open_bus',return_value=bus), patch.object(bluetooth,'objects',return_value=data) as query:
            status=bluetooth.bluetooth()
            self.assertTrue(status['available'])
            self.assertTrue(status['discovering'])
            self.assertTrue(status['connected'])
            self.assertEqual(len(status['devices']),2)
            query.assert_called_once_with(bus)
            bus.close.assert_called_once()
            data[adapter][bluetooth.ADAPTER]['Powered']=False
            self.assertFalse(bluetooth.bluetooth()['connected'])

    def test_status_survives_service_failure(self):
        bus=Mock()
        with patch.object(bluetooth,'open_bus',return_value=bus), patch.object(bluetooth,'objects',side_effect=RuntimeError('BlueZ restarted')):
            status=bluetooth.bluetooth()
            self.assertFalse(status['available'])
            self.assertTrue(status['error'])
            bus.close.assert_called_once()

    def test_scan_is_async_and_power_off_waits_for_cleanup(self):
        import threading, time
        started=threading.Event()
        sequence=[]
        def perform(kind,value,stop):
            sequence.append(kind+' start')
            if kind=='scan':
                started.set()
                self.assertTrue(stop.wait(2))
                sequence.append('scan cleanup')
            if kind=='radio': self.assertFalse(value)
        with patch.object(bluetooth,'perform',side_effect=perform):
            bluetooth.submit('scan')
            self.assertTrue(started.wait(1))
            self.assertTrue(bluetooth.status()['busy'])
            bluetooth.submit('scan')
            bluetooth.submit('radio',False)
            for _ in range(100):
                if not bluetooth.status()['busy']: break
                time.sleep(.01)
            self.assertEqual(sequence,['scan start','scan cleanup','radio start'])
            self.assertFalse(bluetooth.status()['busy'])

    def test_pending_pair_cancel_then_retry_even_after_failure(self):
        import threading,time
        started=threading.Event()
        def perform(kind,value,stop):
            started.set()
            stop.wait(1)
            raise RuntimeError('BlueZ disappeared')
        with patch.object(bluetooth,'perform',side_effect=perform):
            bluetooth.submit('pair','00:11:22:33:44:55')
            self.assertTrue(started.wait(1))
            bluetooth.offer_prompt('confirm','Confirm code')
            bluetooth.cancel()
            for _ in range(100):
                if not bluetooth.status()['busy']: break
                time.sleep(.01)
            self.assertFalse(bluetooth.status()['busy'])
            self.assertIsNone(bluetooth.status()['prompt'])
        with patch.object(bluetooth,'perform',side_effect=RuntimeError('not connected')):
            with self.assertLogs('bluetooth',level='WARNING'):
                bluetooth.submit('pair','00:11:22:33:44:55')
                for _ in range(100):
                    if not bluetooth.status()['busy']: break
                    time.sleep(.01)
            self.assertEqual(bluetooth.status()['error'],'not connected')

    def test_stale_replies_do_not_answer_a_new_prompt(self):
        bluetooth.offer_prompt('pin','PIN')
        stale=bluetooth.status()['prompt']['id']
        bluetooth.offer_prompt('confirm','Confirm')
        current=bluetooth.status()['prompt']['id']
        bluetooth.reply({'id':stale,'accept':True})
        self.assertIsNone(bluetooth.take_reply())
        bluetooth.reply({'id':current,'accept':True})
        self.assertTrue(bluetooth.take_reply()['accept'])

    def test_invalid_pulse_snapshot_is_not_empty_device_list(self):
        for value in ('','{','{}','[null]'):
            with patch.object(audio,'pactl',return_value=value):
                with self.assertRaises(RuntimeError): audio.pulse_list('sinks')
        with patch.object(audio,'pactl',return_value='[]'):
            self.assertEqual(audio.pulse_list('sinks'),[])

    def test_launcher_audio_retries_after_peripheral_failure(self):
        device=Mock()
        device.read.return_value={'fixed':False}
        device.configure_audio.side_effect=[subprocess.TimeoutExpired('pactl',8),None,ValueError('bad response'),None,None]
        device.bluetooth_sinks.side_effect=[('bluez_sink.test',),('bluez_sink.test',),()]
        recovery=AudioRecovery(device)
        with self.assertLogs('audio_recovery',level='WARNING') as logs:
            self.assertFalse(recovery.startup())
            self.assertFalse(recovery.poll())
            self.assertEqual(recovery.last_headsets,())
            self.assertTrue(recovery.poll())
            self.assertEqual(recovery.last_headsets,('bluez_sink.test',))
            self.assertTrue(recovery.poll())
            self.assertEqual(recovery.last_headsets,())
        self.assertIn('keeping launcher running', '\n'.join(logs.output))
        self.assertEqual(device.configure_audio.call_args_list,
                         [call(),call(),call('bluez_sink.test'),call('bluez_sink.test'),call()])

    def test_audio_probe_error_does_not_advance_last_headsets(self):
        device=Mock()
        device.read.return_value={}
        device.bluetooth_sinks.side_effect=[('bluez_sink.test',),KeyError('name'),()]
        recovery=AudioRecovery(device)
        self.assertTrue(recovery.startup())
        self.assertTrue(recovery.poll())
        with self.assertLogs('audio_recovery',level='WARNING'):
            self.assertFalse(recovery.poll())
        self.assertEqual(recovery.last_headsets,('bluez_sink.test',))
        self.assertTrue(recovery.poll())
        self.assertEqual(recovery.last_headsets,())

    def test_agent_prompt_does_not_block_and_cancel_replies_once(self):
        import threading
        dbus=ModuleType('dbus')
        class Object:
            def __init__(self,*args): pass
        dbus.service=ModuleType('dbus.service')
        dbus.service.Object=Object
        dbus.service.method=lambda *args,**kwargs: lambda func: func
        dbus.DBusException=RuntimeError
        dbus.UInt32=int
        dbus.mainloop=ModuleType('dbus.mainloop')
        dbus.mainloop.glib=ModuleType('dbus.mainloop.glib')
        gi=ModuleType('gi')
        gi.repository=ModuleType('gi.repository')
        gi.repository.GLib=SimpleNamespace()
        modules={'dbus':dbus,'dbus.service':dbus.service,'dbus.mainloop':dbus.mainloop,
                 'dbus.mainloop.glib':dbus.mainloop.glib,'gi':gi,'gi.repository':gi.repository}
        spec=importlib.util.spec_from_file_location('pairing_test_module',Path(bluetooth.__file__).with_name('pairing.py'))
        pairing=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(pairing)
            stop=threading.Event()
            agent=pairing.Agent(Mock(),'/agent',stop)
            ok,fail=Mock(),Mock()
            agent.RequestConfirmation('/dev',123456,ok,fail)
            self.assertEqual(bluetooth.status()['prompt']['kind'],'confirm')
            ok.assert_not_called()
            agent.Cancel()
            agent.poll()
            fail.assert_called_once()
            self.assertIsNone(bluetooth.status()['prompt'])
            agent.RequestPasskey('/dev',ok,fail)
            bluetooth.reply({'id':bluetooth.status()['prompt']['id'],'accept':True,'value':'1234'})
            agent.poll()
            ok.assert_called_once_with(1234)
            self.assertIsNone(bluetooth.status()['prompt'])
            agent.RequestPinCode('/dev',ok,fail)
            stop.set()
            agent.poll()
            self.assertEqual(fail.call_count,2)
