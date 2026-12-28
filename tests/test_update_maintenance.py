# SPDX-License-Identifier: GPL-3.0-or-later
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import standby_network as radio
import update_runner as runner
import updates


class StandbyMaintenance(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.marker=self.root/'wifi'
        self.nm=Mock()
        for p in (patch.object(radio,'GUARD',self.root/'guard'),
                  patch.object(radio,'LEASE',self.root/'lease'),
                  patch.object(radio,'wait_network')):
            p.start()
            self.addCleanup(p.stop)

    def test_scheduled_while_parked(self):
        with radio.guard():
            radio.park(self.marker,self.nm)
        with radio.maintenance(self.marker,self.nm):
            self.assertTrue(radio.leased())
        self.assertTrue(self.marker.exists())
        self.assertEqual(self.nm.call_args_list,[
            call('radio','wifi','off',timeout=4),
            call('radio','wifi','on',timeout=4),
            call('radio','wifi','off',timeout=4)])

    def test_wake_during_update(self):
        self.marker.touch()
        with radio.maintenance(self.marker,self.nm):
            radio.restore(self.marker,self.nm)
        self.assertFalse(self.marker.exists())
        self.assertNotIn(call('radio','wifi','off',timeout=4),self.nm.call_args_list)

    def test_standby_during_update(self):
        with radio.maintenance(self.marker,self.nm):
            with radio.guard():
                radio.park(self.marker,self.nm)
            self.nm.assert_not_called()
        self.nm.assert_called_once_with('radio','wifi','off',timeout=4)

    def test_radio_originally_off_or_awake(self):
        with radio.maintenance(self.marker,self.nm):
            pass
        self.nm.assert_not_called()

    def test_update_failure_and_interrupted_cleanup(self):
        self.marker.touch()
        with self.assertRaises(RuntimeError):
            with radio.maintenance(self.marker,self.nm):
                raise RuntimeError('failed')
        self.assertEqual(self.nm.call_args_list[-1],call('radio','wifi','off',timeout=4))
        with radio.maintenance(self.marker,self.nm):
            before=self.nm.call_count
            radio.settle(self.marker,self.nm)
            self.assertEqual(before,self.nm.call_count)
        radio.settle(self.marker,self.nm)
        self.assertEqual(self.nm.call_args_list[-1],call('radio','wifi','off',timeout=4))


class UpdateResult(unittest.TestCase):
    def test_installed_versions_excludes_uninstalled_packages(self):
        result=Mock(stdout='one:amd64\t1.2\tinstalled\ntwo\t2\tconfig-files\nthree\t3\tinstalled\n')
        with patch.object(runner.subprocess,'run',return_value=result):
            self.assertEqual(runner.installed_versions(),{'one:amd64':'1.2','three':'3'})
        result.stdout=''
        with patch.object(runner.subprocess,'run',return_value=result):
            self.assertIsNone(runner.installed_versions())


    def test_failed_refresh_does_not_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(runner,'LOCK',root/'lock'),patch.object(runner.storage,'STATE',root),patch.object(runner.storage,'status',return_value={'mode':'Installed'}),patch.object(runner.update_policy,'install'),patch.object(runner.standby_network,'maintenance',return_value=nullcontext()),patch.object(runner.subprocess,'run',side_effect=subprocess.CalledProcessError(100, 'apt')) as command:
                with self.assertRaisesRegex(RuntimeError,'Refreshing failed'):
                    runner.run('manual')
                command.assert_called_once()
                state=json.loads((root/'update-result.json').read_text())
                self.assertEqual(state['phase'],'failed')
                self.assertIsNone(state['upgraded'])
                self.assertNotIn('last_refresh',state)

    def test_interrupted_result_is_not_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'update-result.json').write_text(json.dumps({'phase':'upgrading','last_refresh':'now'}))
            with patch.object(updates.storage,'STATE',root),patch.object(updates.storage,'status',return_value={'mode':'Installed'}),patch.object(updates,'running',return_value=False),patch.object(updates,'package_count',return_value=0),patch.object(updates.subprocess,'run',return_value=Mock(returncode=0)):
                status=updates.status()
                self.assertEqual(status['phase'],'failed')
                self.assertIn('interrupted',status['error'])
                self.assertIsNone(status['upgraded'])
