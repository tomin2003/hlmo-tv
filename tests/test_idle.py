# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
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
        self.manager.Inhibit.return_value.take.return_value = 456
        self.options = dict(idle.DEFAULTS, protection='oled', blank=True)
        for obj, name, value in [
            (idle, 'sleep_delta', lambda: self.delta),
            (idle.time, 'monotonic', lambda: self.clock),
            (idle, 'FEEDBACK', self.root/'idle.json'),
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

    def test_legacy_interval_and_invalid_settings(self):
        with patch.object(idle.config_store, 'read', return_value={'manual':False,'minutes':30}):
            self.assertEqual(idle.preferences(), dict(idle.DEFAULTS, minutes=30))
        with patch.object(idle.config_store, 'read', return_value={'minutes':'bad'}):
            self.assertEqual(idle.preferences(), idle.DEFAULTS)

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
        self.assertFalse(self.tv.claim_standby())
        with patch.object(idle.os, 'close') as close:
            self.advance(6)
            close.assert_called_once_with(456)
        self.assertEqual(self.advance(180), 3)
        self.tv.busy = lambda: True
        self.assertEqual(self.advance(901), 0)
        self.assertFalse(self.tv.claim_standby())

    def test_idle_standby_and_resume(self):
        self.options.update(minutes=15)
        self.advance(899)
        self.assertFalse(self.tv.claim_standby())
        self.advance(1)
        self.assertTrue(self.tv.claim_standby())
        self.assertFalse(self.tv.claim_standby())
        self.tv.set_standby(True)
        self.clock += 901
        self.tv.heartbeat(False)
        self.assertFalse(self.tv.claim_standby())
        self.tv.set_standby(False)
        self.assertFalse(self.tv.claim_standby())
        self.delta += 50
        self.assertTrue(self.tv.activity())
        self.assertGreater(self.tv.hdmi_grace, self.clock)
        self.assertEqual(self.advance(1), 0)
        self.assertTrue(self.tv.activity())
        self.advance(1)
        self.assertFalse(self.tv.activity())
        self.assertEqual(self.options['minutes'], 15)

    def test_sleep_timer_includes_playback_and_waits_for_updates(self):
        self.tv.set_timer(30)
        self.clock += 1740
        self.tv.activity()
        self.assertEqual(self.tv.timer_status(), dict(minutes=30, remaining=1))
        self.assertFalse(self.tv.claim_standby())
        self.clock += 60
        self.tv.heartbeat(True)
        self.tv.busy = lambda: True
        self.assertFalse(self.tv.claim_standby())
        self.tv.busy = lambda: False
        self.assertTrue(self.tv.claim_standby())
        self.assertFalse(self.tv.claim_standby())
        self.assertEqual(self.tv.timer_status()['minutes'], 0)
        self.manager.Suspend.assert_not_called()

    def test_cancel_replace_and_manual_standby(self):
        self.tv.set_timer(15)
        self.tv.set_timer(60)
        self.advance(901)
        self.assertFalse(self.tv.claim_standby())
        self.tv.set_timer(0)
        self.advance(3600)
        self.assertFalse(self.tv.claim_standby())
        self.tv.set_timer(30)
        self.tv.set_standby(True)
        self.assertEqual(self.tv.timer_status()['minutes'], 0)

    def test_missing_heartbeat_fails_awake(self):
        self.options['minutes'] = 15
        self.tv.set_timer(15)
        self.clock += 1000
        self.tv.tick()
        self.assertFalse(self.tv.claim_standby())
        self.assertEqual(self.tv.published['level'], 0)
