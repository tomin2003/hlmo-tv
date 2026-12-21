# SPDX-License-Identifier: GPL-3.0-or-later
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, call

APP = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0,str(APP))
import indicators

T = indicators.TIMEOUT
DEVICES = ('-t','-e','yes','-f','TYPE,STATE','device','status')
APS = ('-t','-e','yes','-f','IN-USE,SIGNAL','device','wifi','list','--rescan','no')
SHOW = 'Controller 12:34:56:78:90:AB (public)\n\tPowered: yes\n\tDiscovering: no\n'


class Indicators(unittest.TestCase):
    def test_connected_signal_uses_only_active_ap_and_preserves_ethernet(self):
        with patch.object(indicators,'nm',side_effect=[
            'wifi:connected\nethernet:connected (externally)\nwifi:disconnected',
            'enabled', ':98\n*:44\n*:67\n*:invalid\n*:101\n*:']) as nm:
            state = indicators.network_status()
        self.assertEqual(state, dict(wifi=True,wifi_available=True,wifi_enabled=True,
                                     wifi_signal=67,ethernet=True))
        self.assertEqual(nm.call_args_list, [call(*DEVICES,timeout=T),
                          call('radio','wifi',timeout=T),call(*APS,timeout=T)])

    def test_disconnected_and_disabled_wifi_never_read_ap_list(self):
        for radio, enabled in [('enabled',True),('disabled',False)]:
            with self.subTest(radio=radio),patch.object(indicators,'nm',side_effect=[
                    'wifi:disconnected\nethernet:disconnected',radio]) as nm:
                state = indicators.network_status()
                self.assertEqual(nm.call_count,2)
                self.assertTrue(state['wifi_available'])
                self.assertFalse(state['wifi'])
                self.assertIs(state['wifi_enabled'],enabled)
                self.assertIsNone(state['wifi_signal'])
        with patch.object(indicators,'nm',return_value='ethernet:connected') as nm:
            state = indicators.network_status()
            self.assertFalse(state['wifi_available'])
            self.assertTrue(state['ethernet'])
            nm.assert_called_once_with(*DEVICES,timeout=T)

    def test_connected_with_unknown_signal_or_radio(self):
        with patch.object(indicators,'nm',side_effect=[
                'wifi:connected',RuntimeError('radio unavailable'),':99\n*:invalid']):
            state = indicators.network_status()
            self.assertTrue(state['wifi'])
            self.assertIsNone(state['wifi_signal'])
            self.assertIsNone(state['wifi_enabled'])

    def test_bluetooth_controller_and_live_link(self):
        for listed, connected in [('Device AA:BB:CC:DD:EE:FF 日本語',True),('',False)]:
            with self.subTest(connected=connected),patch.object(indicators,'bt',side_effect=[
                    SHOW,listed]) as bt:
                state = indicators.bluetooth_status()
                self.assertTrue(state['bt_available'])
                self.assertTrue(state['bluetooth'])
                self.assertEqual(state['bt_connected'],connected)
                self.assertEqual(bt.call_args_list,[call('show',timeout=T),
                                                   call('devices','Connected',timeout=T)])

    def test_bluetooth_off_unavailable_and_discovering(self):
        with patch.object(indicators,'bt',return_value=SHOW.replace('Powered: yes','Powered: no')) as bt:
            state = indicators.bluetooth_status()
            self.assertTrue(state['bt_available'])
            self.assertFalse(state['bluetooth'])
            self.assertFalse(state['bt_connected'])
            bt.assert_called_once_with('show',timeout=T)
        with patch.object(indicators,'bt',return_value='No default controller available'):
            self.assertFalse(indicators.bluetooth_status()['bt_available'])
        with patch.object(indicators,'bt',side_effect=[SHOW.replace('Discovering: no','Discovering: yes'),'']):
            self.assertTrue(indicators.bluetooth_status()['bt_busy'])

    def test_probe_errors_do_not_affect_other_radio(self):
        with patch.object(indicators,'nm',side_effect=subprocess.TimeoutExpired('nmcli',T)),patch.object(
                indicators,'bt',side_effect=[SHOW,'Device AA:BB:CC:DD:EE:FF Remote']):
            state = indicators.status()
            self.assertFalse(state['wifi_available'])
            self.assertTrue(state['bt_connected'])
        with patch.object(indicators,'nm',return_value='ethernet:connected'),patch.object(
                indicators,'bt',side_effect=OSError('BlueZ unavailable')):
            self.assertTrue(indicators.status()['ethernet'])
        with patch.object(indicators,'bt',side_effect=[SHOW,RuntimeError('query failed')]):
            state = indicators.bluetooth_status()
            self.assertTrue(state['bluetooth'])
            self.assertIsNone(state['bt_connected'])
