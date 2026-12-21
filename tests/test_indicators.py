# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import json
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import network
import time_settings
import config_store

class Indicators(unittest.TestCase):
    def test_radio_without_association_is_not_connected(self):
        with patch.object(network,'rows',return_value=[['wifi','disconnected'],['ethernet','connected']]), patch.object(network,'nm',return_value='enabled'):
            d=network.indicators()
            self.assertFalse(d['wifi'])
            self.assertTrue(d['wifi_enabled'])
            self.assertTrue(d['ethernet'])
            self.assertIsNone(d['wifi_signal'])

    def test_uses_only_active_ap_signal_and_never_rescans(self):
        with patch.object(network,'rows',side_effect=[[['wifi','connected']],[['','90'],['*','44']]]) as rows, patch.object(network,'nm',return_value='enabled'):
            d=network.indicators()
            self.assertTrue(d['wifi'])
            self.assertEqual(d['wifi_signal'],44)
            self.assertEqual(rows.call_args.args[-2:],('--rescan','no'))

    def test_clock_state_is_persisted_and_published_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(config_store,'STATE',root),patch.object(time_settings,'OSD',root/'clock.json'),patch.object(time_settings,'FORMAT',root/'time-format'):
                self.assertFalse(config_store.read()['osd_clock'])
                config_store.save(osd_clock=True,zone='Asia/Tokyo')
                (root/'time-format').write_text('12')
                time_settings.publish_clock()
                self.assertEqual(json.loads((root/'clock.json').read_text()),dict(enabled=True,zone='Asia/Tokyo',format='12'))
                self.assertEqual((root/'clock.json').stat().st_mode & 0o777,0o644)
                config_store.save(osd_clock=False)
                time_settings.publish_clock()
                self.assertFalse(json.loads((root/'clock.json').read_text())['enabled'])
