import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0,str(APP))
import updates, update_policy, update_runner, volume_state

class Integration(unittest.TestCase):
    def test_live_update_policy(self):
        for mode in ('Read-only',):
            with patch.object(updates.storage,'status',return_value={'mode':mode}),patch.object(updates.subprocess,'run') as command:
                s=updates.status()
                self.assertFalse(s['automatic'])
                self.assertIsNone(s['available'])
                command.assert_not_called()
                with self.assertRaises(RuntimeError):updates.start()
                with self.assertRaises(RuntimeError):updates.schedule('04:00')
        with patch.object(updates.storage,'status',return_value={'mode':'Persistent live'}),patch.object(updates.subprocess,'run',return_value=SimpleNamespace(stdout='inactive',returncode=0)),patch.object(updates,'package_count',return_value=7):
            s=updates.status()
            self.assertTrue(s['enabled'])
            self.assertTrue(s['protected'])
            self.assertEqual(s['available'],7)
    def test_update_mode_pins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(update_policy,'ENABLED',root/'enabled'),patch.object(update_policy,'POLICY',root/'policy'),patch.object(update_policy,'PINS',root/'pins'):
                update_policy.install('Persistent live')
                self.assertIn('linux-*',(root/'pins').read_text())
                self.assertIn('Pin-Priority: -1',(root/'pins').read_text())
                self.assertTrue((root/'enabled').exists())
                update_policy.install('Installed')
                self.assertFalse((root/'pins').exists())
                self.assertTrue((root/'enabled').exists())
                update_policy.install('Stateless live')
                self.assertTrue((root/'pins').exists())
                self.assertTrue((root/'enabled').exists())
                update_policy.install('Read-only')
                self.assertFalse((root/'enabled').exists())
    def test_manual_and_automatic_transactions(self):
        auto=update_runner.commands('automatic')
        manual=update_runner.commands('manual')
        self.assertEqual(auto[0][-1],'update')
        self.assertEqual(auto[1],['/usr/bin/unattended-upgrade'])
        self.assertEqual(manual[0][-1],'update')
        self.assertEqual(manual[1][-1],'upgrade')
        self.assertIn('--no-remove',manual[1])
        self.assertIn('--with-new-pkgs',manual[1])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            with patch.object(update_runner,'LOCK',root/'lock'),patch.object(update_runner.storage,'STATE',root),patch.object(update_runner.storage,'status',return_value={'mode':'Installed'}),patch.object(update_runner.update_policy,'install'),patch.object(update_runner.standby_network,'maintenance',return_value=nullcontext()),patch.object(update_runner,'package_count',side_effect=[7,2]),patch.object(update_runner,'installed_versions',side_effect=[{'old':'1','same':'1'},{'old':'2','same':'1','new':'1'}]),patch.object(update_runner.subprocess,'run') as command:
                update_runner.run('manual')
                self.assertEqual([call.args[0] for call in command.call_args_list],manual)
                import json
                state=json.loads((root/'update-result.json').read_text())
                self.assertEqual(state['phase'],'complete')
                self.assertEqual((state['before'],state['remaining'],state['upgraded'],state['installed']),(7,2,1,1))
                self.assertIn('last_success',state)
    def test_volume_publication(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(volume_state,'PATH',Path(tmp)/'volume.json'),patch.object(volume_state,'previous',None):
            baseline=volume_state.publish(dict(available=True,level=35,muted=False,fixed=False))
            self.assertEqual(baseline['event'],'')
            change=volume_state.publish(dict(available=True,level=40,muted=False,fixed=False),True)
            self.assertNotEqual(change['event'],baseline['event'])
            self.assertEqual(volume_state.read()['level'],40)
            state=dict(available=True,level=40,muted=False,fixed=False)
            themed=volume_state.publish(state,theme='sakura')
            self.assertEqual(themed['event'],change['event'])
            self.assertEqual(volume_state.read()['theme'],'sakura')
            self.assertEqual(volume_state.publish(state,theme='unknown')['theme'],'classic')
            self.assertEqual(volume_state.PATH.stat().st_mode & 0o777,0o644)
            self.assertEqual(volume_state.publish(dict(available=True,level=40,muted=False,fixed=False))['event'],change['event'])
    def test_update_schedule_validation(self):
        with patch.object(updates.storage,'status',return_value={'mode':'Installed'}):
            for value in ('25:00','00:99','04:00\nOnCalendar=*'):
                with self.assertRaises(RuntimeError):updates.schedule(value)
    def test_schedule_exact_minute(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(updates,'SCHEDULE',Path(tmp)/'timer.d'/'schedule.conf'),patch.object(updates,'require_writable'),patch.object(updates,'status',return_value={}),patch.object(updates,'systemctl') as ctl:
            updates.schedule('23:47')
            self.assertEqual(updates.scheduled_time(),'23:47')
            self.assertIn('OnCalendar=*-*-* 23:47:00',updates.SCHEDULE.read_text())
            ctl.assert_any_call('try-restart',updates.TIMER)
    def test_guards(self):
        units=ROOT/'config/includes.chroot/etc/systemd/system'
        self.assertIn('Requires=hlmo-storage.service',(units/'hlmo-tv.service').read_text())
        for unit in ('apt-daily','apt-daily-upgrade'):
            self.assertIn('ConditionKernelCommandLine=!boot=live',(units/(unit+'.service.d')/'hlmo.conf').read_text())
    def test_browser_is_unprivileged(self):
        source=(APP/'lifecycle.py').read_text()
        self.assertIn('cookie-jar=sqlite:',source)
        self.assertIn('**child_ids,env=browser_env, start_new_session=True',source)
    def test_frontend_assets(self):
        import re
        for url in re.findall(r'(?:src|href)="/static/([^"]+)"',(APP/'static/index.html').read_text()):
            self.assertTrue((APP/'static'/url).is_file(),url)

