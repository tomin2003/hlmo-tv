# SPDX-License-Identifier: GPL-3.0-or-later
"""Test the automatic agent's authorization and trust gates without hardware."""
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
try:
    import pair_agent
    from gi.repository import GLib
except ImportError:
    pair_agent = None


@unittest.skipIf(pair_agent is None, 'Requires Python GI')
class AutoPairAgent(unittest.TestCase):
    def setUp(self):
        agent = self.agent = pair_agent.Pairing.__new__(pair_agent.Pairing)
        agent.automatic = True
        agent.owner = ':1.23'
        agent.path = '/org/bluez/hci0/dev_00_11_22_33_44_55'
        agent.mac = '00:11:22:33:44:55'
        agent.serial = 0
        agent.clear = Mock()
        agent.finish = Mock(return_value=False)
        agent.call = Mock()
        self.invocation = Mock()

    def request(self, method, params, owner=':1.23'):
        self.agent.agent(None,owner,None,None,method,params,self.invocation)

    def test_scoped_just_works(self):
        self.request('RequestAuthorization',GLib.Variant('(o)',(self.agent.path,)))
        self.invocation.return_value.assert_called_once_with(None)
        self.agent.finish.assert_not_called()

    def test_never_auto_accept_numeric_comparison(self):
        self.request('RequestConfirmation',GLib.Variant('(ou)',(self.agent.path,123456)))
        self.invocation.return_dbus_error.assert_called_once()
        self.invocation.return_value.assert_not_called()
        self.agent.finish.assert_called_once_with('This remote requires manual Bluetooth pairing.',True)

    def test_wrong_device_or_service_rejected(self):
        self.request('AuthorizeService',GLib.Variant('(os)',(self.agent.path,'0000110b-0000-1000-8000-00805f9b34fb')))
        self.invocation.return_dbus_error.assert_called_once()
        self.invocation.reset_mock()
        self.request('RequestAuthorization',GLib.Variant('(o)',(self.agent.path,)),owner=':1.99')
        self.invocation.return_dbus_error.assert_called_once()
        self.invocation.return_value.assert_not_called()

    def test_trust_requires_matching_input(self):
        self.agent.properties=Mock(return_value={'Connected':True,'ServicesResolved':True,'Address':self.agent.mac})
        self.agent.until=time.monotonic()+15
        with patch.object(pair_agent,'input_present',return_value=False):
            self.assertTrue(self.agent.ready())
            self.agent.call.assert_not_called()
        with patch.object(pair_agent,'input_present',return_value=True):
            self.assertFalse(self.agent.ready())
            self.agent.call.assert_called_once()
            self.agent.finish.assert_called_once_with('')
