# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0, str(ROOT))
import idle
import wake


class Protection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.clock = 100
        self.delta = 0
        self.manager = Mock()
        self.manager.CanSuspend.return_value = 'yes'
        self.manager.ListInhibitors.return_value = []
        self.manager.Inhibit.return_value.take.return_value = 456
        self.options = dict(idle.DEFAULTS, protection='oled', blank=True)
        for obj, name, value in [
            (idle, 'sleep_delta', lambda: self.delta),
            (idle.time, 'monotonic', lambda: self.clock),
            (idle, 'FEEDBACK', self.root/'idle.json'),
            (idle, 'preferences', lambda: self.options),
            (idle, 'login', lambda: self.manager),
            (wake, 'SYS', self.root)]:
            p = patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.tv = idle.Idle()
        self.tv.options = self.options

    def advance(self, seconds):
        self.clock += seconds
        self.tv.heartbeat(False)
        self.tv.tick()
        return self.tv.published['level']

    def test_presets(self):
        self.assertEqual(idle.DEFAULTS['minutes'], 0)
        self.assertEqual(idle.stage('off', 99999), 0)
        for preset, limits in [('standard', (120,240,360,900)), ('oled', (60,120,180,600))]:
            for n, seconds in enumerate(limits):
                self.assertEqual(idle.stage(preset, seconds-.1), n)
                self.assertEqual(idle.stage(preset, seconds), n+1)

    def test_wake_guard_and_backlight(self):
        panel = self.root/'class/backlight/lcd/bl_power'
        panel.parent.mkdir(parents=True)
        panel.write_text('0')
        self.assertEqual(self.advance(60), 1)
        self.assertFalse(self.tv.activity())
        self.assertEqual(self.advance(600), 4)
        self.assertEqual(wake.read(panel), '4')
        self.assertTrue(self.tv.activity())
        self.assertEqual(self.advance(.1), 0)
        self.assertEqual(wake.read(panel), '0')
        self.assertTrue(self.tv.activity())
        self.advance(.35)
        self.assertFalse(self.tv.activity())

    def test_playback_and_operations(self):
        self.options['minutes'] = 15
        self.clock += 901
        self.tv.heartbeat(True)
        self.assertEqual(self.advance(1), 0)
        self.manager.Inhibit.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, 'Media'):
            self.tv.suspend()
        with patch.object(idle.os, 'close') as close:
            self.advance(6)
            close.assert_called_once_with(456)
        self.assertEqual(self.advance(180), 3)
        self.tv.busy = lambda: True
        self.assertEqual(self.advance(901), 0)
        self.manager.Suspend.assert_not_called()

    def test_manual_automatic_and_resume(self):
        self.options.update(minutes=15, manual=False)
        with self.assertRaisesRegex(RuntimeError, 'disabled'):
            self.tv.suspend()
        self.manager.ListInhibitors.return_value = [('sleep:idle','update','','block',1,2)]
        self.advance(900)
        self.manager.Suspend.assert_not_called()
        self.assertEqual(self.advance(30), 4)
        self.manager.ListInhibitors.return_value = []
        self.advance(30)
        self.manager.Suspend.assert_called_once()
        self.delta += 50
        self.assertTrue(self.tv.activity())
        self.assertTrue(self.tv.resume.is_set())
        self.assertGreater(self.tv.hdmi_grace, self.clock)
        self.assertEqual(self.advance(1), 0)
        self.assertTrue(self.tv.activity())
        self.advance(1)
        self.assertFalse(self.tv.activity())
        self.assertEqual(self.options['minutes'], 15)

    def test_missing_heartbeat_fails_awake(self):
        self.options['minutes'] = 15
        self.clock += 1000
        self.tv.tick()
        self.manager.Suspend.assert_not_called()
        self.assertEqual(self.tv.published['level'], 0)


class BluetoothWake(unittest.TestCase):
    path = '/org/bluez/hci0/dev_AA_BB_CC_DD_EE_FF'

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.pci = root/'devices/pci0000:00/0000:00:14.0'
        self.usb = self.pci/'usb1/1-2'
        for node in [self.pci, self.usb]:
            (node/'power').mkdir(parents=True)
            (node/'power/wakeup').write_text('disabled')
        link = root/'class/bluetooth/hci0/device'
        link.parent.mkdir(parents=True)
        link.symlink_to(self.usb)
        (root/'power').mkdir()
        (root/'power/state').write_text('freeze mem disk')
        (root/'power/mem_sleep').write_text('[s2idle] deep')
        self.props = dict(Paired=True, Trusted=True, UUIDs=[wake.HOGP], WakeAllowed=False)
        self.obj = Mock()
        self.obj.GetManagedObjects.return_value = {self.path:{wake.DEVICE:self.props}}
        bus = Mock()
        bus.get_object.return_value = self.obj
        dbus = SimpleNamespace(DBusException=OSError, Interface=lambda obj, name: obj, Boolean=bool, SystemBus=lambda:bus)
        for p in [patch.dict(sys.modules, dbus=dbus), patch.object(wake,'SYS',root),
                  patch.object(wake,'ACPI',root/'acpi'), patch.object(wake,'last_result',''),
                  patch.object(wake.config_store,'read',return_value={'wake_remote':self.path})]:
            p.start()
            self.addCleanup(p.stop)

    def test_path_and_modes(self):
        self.assertEqual(wake.modes(), '[s2idle] S3/deep')
        wake.ACPI.write_text('BAD S3 *disabled pci:0000:00:15.0\nXHC S3 *disabled pci:0000:00:14.0')
        self.assertTrue(wake.restore(True))
        self.obj.Set.assert_called_once_with(wake.DEVICE,'WakeAllowed',True,timeout=4)
        self.obj.Connect.assert_called_once()
        self.assertEqual(wake.read(wake.ACPI), 'XHC')
        for node in [self.usb, self.pci]:
            self.assertEqual(wake.read(node/'power/wakeup'),'enabled')
        wake.ACPI.write_text('XHC S3 *enabled pci:0000:00:14.0')
        self.props.update(Connected=True, WakeAllowed=True)
        self.assertTrue(wake.restore(True))
        self.assertIn('*enabled',wake.read(wake.ACPI))
        self.obj.Connect.assert_called_once()

    def test_select_and_clear(self):
        with patch.object(wake.config_store, 'save') as save:
            with self.assertRaises(RuntimeError):
                wake.select('/org/bluez/hci0/dev_UNKNOWN')
            save.assert_not_called()
            self.obj.Set.assert_not_called()
            wake.select(self.path)
            save.assert_called_once_with(wake_remote=self.path)
            self.props['WakeAllowed'] = True
            wake.select('')
            self.obj.Set.assert_called_with(wake.DEVICE,'WakeAllowed',False,timeout=4)
            save.assert_called_with(wake_remote='')

    def test_eligibility_and_failure(self):
        for key in ['Trusted','Paired','WakeAllowed','UUIDs']:
            with patch.dict(self.props):
                self.props.pop(key)
                self.assertFalse(wake.restore(True))
        self.obj.Connect.assert_not_called()
        self.obj.Set.assert_not_called()
        self.obj.Connect.side_effect = RuntimeError()
        self.assertFalse(wake.restore(True))
        self.assertIn('failed',wake.last_result)
