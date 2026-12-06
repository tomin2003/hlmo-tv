# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

APP = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'


class Wifi(unittest.TestCase):
    def test_scanned_and_hidden_ssid_bytes(self):
        service = 'org.freedesktop.NetworkManager'
        ssid = 'テスト用ネットワーク'
        advertised = ssid.encode('utf-8')
        manager = Mock()
        manager.GetDeviceByIpIface.return_value = '/device'
        manager.AddAndActivateConnection.return_value = ('/profile', '/active')
        settings = Mock()
        settings.ListConnections.return_value = []
        wireless = Mock()
        wireless.GetAccessPoints.return_value = ['/ap']
        properties = {
            ('/ap', service+'.AccessPoint', 'HwAddress'): 'AA:BB:CC:DD:EE:FF',
            ('/ap', service+'.AccessPoint', 'Ssid'): advertised,
            ('/device', service+'.Device', 'AvailableConnections'): [],
            ('/active', service+'.Connection.Active', 'State'): 2,
        }
        interfaces = {
            ('/org/freedesktop/NetworkManager', service): manager,
            ('/org/freedesktop/NetworkManager/Settings', service+'.Settings'): settings,
            ('/device', service+'.Device.Wireless'): wireless,
        }
        def interface(path, name):
            if name == 'org.freedesktop.DBus.Properties':
                return SimpleNamespace(Get=lambda iface, key: properties[path, iface, key])
            return interfaces[path, name]

        fake_dbus = SimpleNamespace(
            SystemBus=lambda: SimpleNamespace(get_object=lambda _service, path: path),
            Interface=interface, ByteArray=bytes, Boolean=bool,
            Dictionary=lambda value, **kw: value,
        )
        spec = importlib.util.spec_from_file_location('wifi_test_module', APP/'wifi.py')
        wifi = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'dbus':fake_dbus}):
            spec.loader.exec_module(wifi)
            # A scanned AP's raw SSID must win even if the display was lossy.
            wifi.connect('???????', '', '--', 'wlan0', 'aa:bb:cc:dd:ee:ff')
            profile, _, access = manager.AddAndActivateConnection.call_args.args
            self.assertEqual(access, '/ap')
            self.assertEqual(profile['802-11-wireless']['ssid'], advertised)
            # A hidden network has no advertised SSID; encode the entered name.
            wifi.connect(ssid, '', '--', 'wlan0', hidden=True)
            profile, _, access = manager.AddAndActivateConnection.call_args.args
            self.assertEqual(access, '/')
            self.assertEqual(profile['802-11-wireless']['ssid'], advertised)
            self.assertTrue(profile['802-11-wireless']['hidden'])
