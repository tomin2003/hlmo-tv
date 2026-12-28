# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch, Mock, call

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import standby as sb
from idle import Idle


class Standby(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.radio = Mock(return_value='enabled')
        self.stop = threading.Event()
        self.key = threading.Event()
        for item in (patch.object(sb, 'WIFI', self.root/'wifi'),
                     patch.object(sb.standby_network, 'GUARD', self.root/'guard'),
                     patch.object(sb.standby_network, 'LEASE', self.root/'lease'), patch.object(sb, 'idle', Idle()),
                     patch.object(sb.wake, 'SYS', self.root), patch.object(sb, 'nm', self.radio),
                     patch.object(sb, 'execute')):
            item.start()
            self.addCleanup(item.stop)
        self.panel = self.file('class/backlight/screen/bl_power', '0')
        cpu = 'devices/system/cpu/cpufreq/'
        self.epp = self.file(cpu+'policy0/energy_performance_preference', 'balance_power')
        self.file(cpu+'policy0/energy_performance_available_preferences', 'balance_power power')
        self.gov = self.file(cpu+'policy1/scaling_governor', 'schedutil')
        self.file(cpu+'policy1/scaling_available_governors', 'schedutil powersave')

    def file(self, name, value):
        path = self.root/name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        return path

    def restored(self):
        self.assertFalse(sb.idle.standby)
        self.assertEqual(sb.wake.read(self.panel), '0')
        self.assertEqual(sb.wake.read(self.epp), 'balance_power')
        self.assertEqual(sb.wake.read(self.gov), 'schedutil')
        self.assertFalse(sb.WIFI.exists())

    def test_remote_wake(self):
        def alive():
            self.assertTrue(sb.idle.standby)
            self.assertTrue(sb.idle.blocked(0))
            self.assertEqual(sb.wake.read(self.panel), '4')
            self.assertEqual(sb.wake.read(self.epp), 'power')
            self.assertEqual(sb.wake.read(self.gov), 'powersave')
            self.assertTrue(sb.WIFI.exists())
            self.key.set()
            return True
        sb.standby(self.stop, alive, self.key)
        self.restored()
        self.radio.assert_has_calls([call('radio','wifi','off',timeout=4),
                                     call('radio','wifi','on',timeout=4)])
        sb.execute.assert_not_called()

    def test_boost_restored_even_on_error(self):
        for control, enabled, disabled in [('intel_pstate/no_turbo', '0', '1'),
                                           ('cpufreq/boost', '1', '0')]:
            path = self.file('devices/system/cpu/'+control, enabled)
            def interrupted():
                self.assertEqual(sb.wake.read(path), disabled)
                raise RuntimeError('interrupted')
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                sb.standby(self.stop, interrupted, self.key)
            self.assertEqual(sb.wake.read(path), enabled)
            path.unlink()
            self.restored()

    def test_wifi_off_and_browser_exit(self):
        self.radio.return_value = 'disabled'
        sb.standby(self.stop, lambda: False, self.key)
        self.restored()
        self.radio.assert_called_once_with('radio','wifi',timeout=4)

    def test_failed_radio_change_rolls_back(self):
        self.radio.side_effect = ['enabled', '', RuntimeError('failed'), '']
        with self.assertRaises(RuntimeError):
            sb.standby(self.stop, lambda: True, self.key)
        self.restored()
        self.radio.assert_called_with('radio','wifi','on',timeout=4)

    def test_recover_radio_after_restart(self):
        sb.WIFI.touch()
        sb.restore_wifi()
        sb.restore_wifi()
        self.radio.assert_called_once_with('radio','wifi','on',timeout=4)

    def test_busy(self):
        sb.idle.busy = lambda: True
        with self.assertRaises(RuntimeError):
            sb.standby(self.stop, lambda: True, self.key)
        self.radio.assert_not_called()
        self.restored()

    def test_cec_and_shutdown(self):
        self.file('class/drm/card0-HDMI-A-1/status', 'connected')
        self.radio.return_value = 'disabled'
        self.stop.set()
        glob = Path.glob
        def devices(path, pattern):
            if path == Path('/dev'):
                return iter([Path('/dev/cec0')])
            return glob(path, pattern)
        with patch.object(Path, 'glob', devices):
            sb.standby(self.stop, lambda: True, self.key)
        self.restored()
        self.assertEqual([c.args[-1] for c in sb.execute.call_args_list],
                         ['--standby', '--image-view-on'])
