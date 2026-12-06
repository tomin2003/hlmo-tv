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
    def test_power_changes_only_when_needed(self):
        with patch.object(bluetooth,'bt',return_value='Controller 00:11:22:33:44:55\nPowered: yes') as bt:
            bluetooth.set_power(True)
            bt.assert_called_once_with('show')
            bt.reset_mock()
            bluetooth.set_power(False)
            self.assertEqual(bt.call_args_list,[call('show'),call('power','off')])

    def test_no_overlapping_discovery(self):
        with patch.object(bluetooth,'bt',return_value='Controller 00:11:22:33:44:55\nPowered: yes\nDiscovering: yes') as bt:
            bluetooth.discover()
            bt.assert_called_once_with('show')
        with patch.object(bluetooth,'bt',return_value='Controller 00:11:22:33:44:55\nPowered: no') as bt:
            with self.assertRaises(RuntimeError): bluetooth.discover()
            bt.assert_called_once_with('show')
        with patch.object(bluetooth,'bt',return_value='Controller 00:11:22:33:44:55\nPowered: yes\nDiscovering: no') as bt:
            bluetooth.discover()
            self.assertEqual(bt.call_args_list,[call('show'),call('--timeout','10','scan','on',timeout=15)])

    def test_status_survives_service_failure(self):
        with patch.object(bluetooth,'bt',side_effect=subprocess.TimeoutExpired('bluetoothctl',8)):
            status=bluetooth.bluetooth()
            self.assertFalse(status['available'])
            self.assertTrue(status['error'])
        with patch.object(bluetooth,'bt',side_effect=['Controller 00:11:22:33:44:55\nPowered: yes',RuntimeError('BlueZ restarted')]):
            status=bluetooth.bluetooth()
            self.assertTrue(status['available'])
            self.assertEqual(status['devices'],[])
            self.assertTrue(status['error'])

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

    def test_pairing_state_released_even_when_bluez_cleanup_fails(self):
        dbus=ModuleType('dbus')
        dbus.service=ModuleType('dbus.service')
        dbus.service.Object=object
        dbus.service.method=lambda *args,**kwargs: lambda func: func
        dbus.DBusException=RuntimeError
        dbus.mainloop=ModuleType('dbus.mainloop')
        dbus.mainloop.glib=ModuleType('dbus.mainloop.glib')
        dbus.mainloop.glib.DBusGMainLoop=Mock()
        bus=Mock()
        manager=Mock()
        manager.RegisterAgent.side_effect=RuntimeError('BlueZ restarted')
        manager.UnregisterAgent.side_effect=RuntimeError('Agent disappeared')
        bus.close.side_effect=RuntimeError('Bus disconnected')
        dbus.SystemBus=lambda **kwargs: bus
        dbus.Interface=lambda *args: manager
        gi=ModuleType('gi')
        gi.repository=ModuleType('gi.repository')
        gi.repository.GLib=SimpleNamespace(MainLoop=Mock())
        modules={'dbus':dbus,'dbus.service':dbus.service,'dbus.mainloop':dbus.mainloop,
                 'dbus.mainloop.glib':dbus.mainloop.glib,'gi':gi,'gi.repository':gi.repository}
        spec=importlib.util.spec_from_file_location('pairing_test_module',Path(bluetooth.__file__).with_name('pairing.py'))
        pairing=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(pairing)
            pairing.Agent=Mock()
            pairing.busy=True
            with self.assertLogs('pairing_test_module',level='WARNING'):
                pairing.worker('00:11:22:33:44:55')
            self.assertFalse(pairing.status()['busy'])
            self.assertEqual(pairing.status()['error'],'BlueZ restarted')
