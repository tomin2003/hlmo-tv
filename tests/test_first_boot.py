# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import threading

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import first_boot


class FirstBoot(unittest.TestCase):
    def test_existing_install_not_prompted_and_completion_persistent(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(first_boot.storage,'STATE',Path(tmp)):
            marker=Path(tmp)/'first-boot-pending'
            self.assertFalse(first_boot.pending())
            marker.touch()
            self.assertTrue(first_boot.pending())
            with patch.object(first_boot.pairing,'busy',True):
                with self.assertRaises(RuntimeError):first_boot.complete()
                self.assertTrue(marker.exists())
            with patch.object(first_boot.pairing,'busy',False):
                self.assertEqual(first_boot.complete(),{'pending':False})
                self.assertFalse(first_boot.pending())
                self.assertEqual(first_boot.complete(),{'pending':False})


    def test_only_advertising_input_candidates(self):
        adapter='/org/bluez/hci0'
        def dev(mac, **extra):
            return {first_boot.DEVICE:{'Adapter':adapter,'Address':mac,'RSSI':-45,**extra}}
        objects={
            'remote':dev('00:11:22:33:44:55',Appearance=0x0180,Alias='Remote'),
            'hid':dev('00:11:22:33:44:56',UUIDs=['00001812-0000-1000-8000-00805f9b34fb']),
            'headphone':dev('00:11:22:33:44:57',UUIDs=['0000110b-0000-1000-8000-00805f9b34fb']),
            'paired':dev('00:11:22:33:44:58',Appearance=0x0180,Paired=True),
            'blocked':dev('00:11:22:33:44:59',Appearance=0x0180,Blocked=True),
            'other':dev('00:11:22:33:44:60',Appearance=0x0180,Adapter='/org/bluez/hci1'),
            'cached':{first_boot.DEVICE:{'Adapter':adapter,'Address':'00:11:22:33:44:61','Appearance':0x0180}},
        }
        self.assertEqual(set(first_boot.candidates(objects,adapter)),{'00:11:22:33:44:55','00:11:22:33:44:56'})

    def test_automatic_pairing_completes_only_on_success(self):
        for error in ('','Manual confirmation required'):
            with self.subTest(error=error), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(first_boot.storage,'STATE',Path(tmp)), \
                    patch.object(first_boot,'cancel',threading.Event()), \
                    patch.object(first_boot,'discover',return_value=('00:11:22:33:44:55','Remote')), \
                    patch.object(first_boot.pairing,'pair',return_value='attempt') as pair, \
                    patch.object(first_boot.pairing,'status',return_value={'attempt':'attempt','busy':False,'error':error}):
                marker=Path(tmp)/'first-boot-pending'
                marker.touch()
                first_boot.work()
                pair.assert_called_once_with('00:11:22:33:44:55',automatic=True)
                self.assertEqual(marker.exists(),bool(error))
                self.assertEqual(first_boot.status()['phase'],'manual' if error else 'paired')

    def test_cancelled_scan_never_pairs(self):
        with patch.object(first_boot,'cancel',threading.Event()), \
                patch.object(first_boot.pairing,'pair') as pair:
            def cancel_scan(stop):
                stop.set()
                return '00:11:22:33:44:55','Remote'
            with patch.object(first_boot,'discover',side_effect=cancel_scan):
                first_boot.work()
            pair.assert_not_called()
            self.assertEqual(first_boot.status()['phase'],'idle')
