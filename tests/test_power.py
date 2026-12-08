# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / 'config/includes.chroot'
sys.path.insert(0, str(IMAGE / 'opt/hlmo-tv'))
import bluetooth
import config_store
import power


class Power(unittest.TestCase):
    def test_timer_defaults_to_off_and_persists(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config_store, 'STATE', Path(tmp)):
            self.assertEqual(config_store.read()['sleep_minutes'], 0)
            settings = Path(tmp) / 'device.json'
            settings.write_text('{"schema":1,"audio":"auto"}')
            self.assertEqual(config_store.read()['sleep_minutes'], 0)
            config_store.save(sleep_minutes=15)
            self.assertEqual(config_store.read()['sleep_minutes'], 15)
            settings.write_text('{"schema":1,"sleep_minutes":true}')
            self.assertEqual(config_store.read()['sleep_minutes'], 0)

    def test_s2idle_check_requires_kernel_support_and_effective_systemd_setting(self):
        shipped = (IMAGE / 'etc/systemd/sleep.conf.d/60-hlmo-tv.conf').read_text()
        with patch.object(power, 'STATES') as state, patch.object(power, 'run') as command:
            state.read_text.return_value = 'freeze mem disk'
            command.return_value = shipped
            self.assertTrue(power.uses_s2idle())
            command.return_value = shipped + '\n# /etc/systemd/sleep.conf.d/99-local.conf\n[Sleep]\nSuspendState=mem freeze\n'
            self.assertFalse(power.uses_s2idle())
            command.return_value = shipped
            state.read_text.return_value = 'mem disk'
            self.assertFalse(power.uses_s2idle())

    def test_only_paired_le_hid_inputs_with_wake_property_are_candidates(self):
        first = '/org/bluez/hci0'
        second = '/org/bluez/hci1'
        remote = dict(Adapter=first, Paired=True, Bonded=True, Alias='Remote', WakeAllowed=True,
                      UUIDs=[bluetooth.HOG])
        objects = {
            first: {bluetooth.ADAPTER: {'Powered': True}},
            second: {bluetooth.ADAPTER: {'Powered': False}},
            first + '/dev_a': {bluetooth.DEVICE: remote},
            first + '/dev_b': {bluetooth.DEVICE: dict(remote, Paired=False)},
            first + '/dev_c': {bluetooth.DEVICE: dict(remote, UUIDs=[])},
            first + '/dev_d': {bluetooth.DEVICE: dict(remote, Blocked=True)},
            first + '/dev_e': {bluetooth.DEVICE: {k: v for k, v in remote.items() if k != 'WakeAllowed'}},
            second + '/dev_a': {bluetooth.DEVICE: dict(remote, Adapter=second)},
        }
        with patch.object(bluetooth, 'controller_wake_enabled', return_value=True) as enabled:
            self.assertEqual(bluetooth.wake_inputs(objects), [
                {'id': first + '/dev_a', 'name': 'Remote', 'allowed': True, 'controller_wake': True}
            ])
            enabled.assert_called_once_with(first)

    def test_ready_requires_remote_permission_and_its_controller(self):
        with patch.object(power, 'can_suspend', return_value=True), \
                patch.object(power, 'uses_s2idle', return_value=True), \
                patch.object(power.device, 'read', return_value={'sleep_minutes': 5}), \
                patch.object(bluetooth, 'wake_devices') as devices:
            devices.return_value = [
                {'allowed': True, 'controller_wake': False},
                {'allowed': False, 'controller_wake': True},
            ]
            self.assertFalse(power.status()['wake_ready'])
            devices.return_value[1]['allowed'] = True
            self.assertTrue(power.status()['wake_ready'])
            devices.side_effect = RuntimeError('BlueZ restarted')
            self.assertFalse(power.status()['wake_ready'])

    def test_auto_suspend_waits_for_launcher_idle_and_available_wake(self):
        with patch.object(power.time, 'monotonic', return_value=0) as clock, \
                patch.object(power.device, 'read', return_value={'sleep_minutes': 0}) as config, \
                patch.object(power, 'status', return_value={'wake_ready': False}) as status, \
                patch.object(power, 'run') as command:
            sleep = power.Sleep()
            clock.return_value = 301
            sleep.check_idle(True)
            status.assert_not_called()
            config.return_value['sleep_minutes'] = 5
            sleep.check_idle(False)
            clock.return_value = 600
            sleep.check_idle(True)
            status.assert_not_called()
            clock.return_value = 601
            sleep.check_idle(True)
            status.assert_called_once()
            command.assert_not_called()
            status.return_value['wake_ready'] = True
            clock.return_value = 661
            sleep.check_idle(True)
            command.assert_called_once_with('systemctl', '--check-inhibitors=yes', '--no-block', 'suspend', timeout=5)
            clock.return_value = 662
            sleep.check_idle(True)
            command.assert_called_once()

    def test_activity_during_wake_probe_cancels_automatic_sleep(self):
        with patch.object(power.time, 'monotonic', return_value=0) as clock, \
                patch.object(power, 'run') as command:
            sleep = power.Sleep()
            clock.return_value = 300

            def wake_probe():
                sleep.activity()
                return {'wake_ready': True}

            with patch.object(power, 'status', side_effect=wake_probe):
                sleep.suspend(require_wake=True, idle_seconds=300)
            command.assert_not_called()

    def test_manual_suspend_can_use_local_wake(self):
        with patch.object(power, 'status', return_value={'wake_ready': False}), \
                patch.object(power, 'can_suspend', return_value=True), \
                patch.object(power, 'run') as command:
            sleep = power.Sleep()
            with self.assertRaisesRegex(RuntimeError, 'Bluetooth wake'):
                sleep.suspend(require_wake=True)
            command.assert_not_called()
            sleep.suspend(require_wake=False)
            command.assert_called_once()
