# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the installer against disposable launcher files, never system services."""
import io
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, call
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))
import dev_target as target


class Deploy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.app = self.root/'app'
        self.app.mkdir()
        (self.app/'app.py').write_bytes(b'old')
        self.backup = self.root/'backup'
        self.backup.mkdir()
        for key, path in [('APP', self.app), ('BACKUPS', self.backup)]:
            p = patch.object(target, key, path)
            p.start()
            self.addCleanup(p.stop)
        for key in ('service', 'ready'):
            p = patch.object(target, key)
            setattr(self, key, p.start())
            self.addCleanup(p.stop)
        self.files = {'app.py':b'new', 'static/new.js':b'content'}

    def test_change_and_rollback(self):
        (self.app/'local').write_bytes(b'keep')
        target.activate(self.files)
        self.assertEqual((self.app/'app.py').read_bytes(), b'new')
        self.assertEqual((self.app/'static/new.js').read_bytes(), b'content')
        self.assertEqual(self.service.call_args_list, [call('stop'), call('start')])
        self.ready.assert_called_once()
        target.activate(target.load(self.backup/'previous.zip'))
        self.assertEqual((self.app/'app.py').read_bytes(), b'old')
        self.assertFalse((self.app/'static/new.js').exists())
        self.assertEqual((self.app/'local').read_bytes(), b'keep')

    def test_rejected_launch_restores_files(self):
        self.ready.side_effect = [RuntimeError('Cog failed'), None]
        with self.assertRaisesRegex(RuntimeError,'Cog failed'):
            target.activate(self.files)
        self.assertEqual((self.app/'app.py').read_bytes(), b'old')
        self.assertFalse((self.app/'static/new.js').exists())
        self.assertFalse((self.backup/'pending.zip').exists())
        self.assertEqual(self.service.call_args_list, [call('stop'), call('start')]*2)

    def test_dry_run_no_change_and_unsafe_paths(self):
        target.activate(self.files, check=True)
        target.activate({'app.py':b'old'})
        (self.app/'alias').symlink_to(self.root)
        for bad in ('alias/out','../out','/out'):
            with self.assertRaises(ValueError):
                target.activate({bad:b'bad'})
        self.service.assert_not_called()
        self.assertEqual(list(self.backup.iterdir()), [])

    def test_retry_after_rollback_probe_failed(self):
        pending = self.backup/'pending.zip'
        target.save(pending, {'app.py':b'old','static/new.js':None})
        target.recover(pending,'check')
        self.assertTrue(pending.exists())
        self.ready.side_effect = [RuntimeError('unhealthy'), None]
        with self.assertRaisesRegex(RuntimeError,'unhealthy'):
            target.recover(pending,'deploy')
        self.assertTrue(pending.exists())
        target.recover(pending,'deploy')
        self.assertFalse(pending.exists())
        self.service.assert_not_called()

    def test_partial_install_requires_explicit_rollback(self):
        pending = self.backup/'pending.zip'
        target.save(pending, {'app.py':b'previous'})
        with self.assertRaisesRegex(SystemExit,'--rollback'):
            target.recover(pending,'deploy')
        self.assertTrue(pending.exists())
        self.service.assert_not_called()
        target.recover(pending,'rollback')
        self.assertEqual((self.app/'app.py').read_bytes(), b'previous')
        self.assertFalse(pending.exists())

    def test_package_and_stage(self):
        client = runpy.run_path(str(ROOT/'tools/dev-deploy'))
        payload = client['package'](False)
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            self.assertIn('app/static/palette.css', z.namelist())
            self.assertFalse(any('__pycache__' in name for name in z.namelist()))
        # Run the actual shell bundling steps with the TV-only tools stubbed.
        work = self.root/'stage'
        real_run = subprocess.run
        def build(args, **kwargs):
            script = Path(args[1]).read_text()
            script = '\n'.join(line for line in script.splitlines()
                               if not line.startswith(('cc ', 'cog ', '/usr/bin/python3 ')))
            real_run(['sh','-c',script], **kwargs)
        with patch.object(target.subprocess, 'run', side_effect=build):
            files = target.stage(io.BytesIO(payload), work)
        for name in ('protection.js','volume.bundle','keyboard.bundle'):
            self.assertIn(b'--selected:', files['extensions/'+name])
        self.assertIn(files['static/external-keyboard.js'], files['extensions/keyboard.bundle'])
        self.assertIn(files['static/pointer-cursor.js'], files['extensions/keyboard.bundle'])
        self.assertIn(files['static/sounds.js'], files['extensions/keyboard.bundle'])
        self.assertIn(files['static/external-navigation.js'], files['extensions/keyboard.bundle'])
        self.assertTrue(files['pointer-runtime/cursor-theme/default/cursors/left_ptr'].startswith(b'Xcur'))
        self.assertEqual(files['static/media-policy.js'], files['extensions/media-policy.js'])


class SSHTransport(unittest.TestCase):
    def setUp(self):
        self.client = runpy.run_path(str(ROOT/'tools/dev-deploy'))
        self.deploy = self.client['deploy']
        self.host = 'hlmotv@tv.test'
        self.data = b'trusted deployment'

    def test_channels_share_private_control_socket_and_close(self):
        import hashlib
        import stat
        def upload(args, input):
            self.assertEqual(input, self.data)
            self.assertEqual(args[0], 'ssh')
            socket = Path(args[args.index('-S')+1])
            self.assertEqual(stat.S_IMODE(socket.parent.stat().st_mode), 0o700)
            self.assertIn('ControlMaster=auto', args)
            self.assertIn('ControlPersist=60', args)
            self.assertIn('-T', args)
            return b'/tmp/hlmo.abcdefghijkl\n'
        with patch.object(subprocess,'check_output',side_effect=upload) as sent, \
             patch.object(subprocess,'run') as run:
            self.deploy(self.host, self.data, 'deploy')
        prefix = sent.call_args.args[0][:7]
        interactive, close = run.call_args_list
        self.assertEqual(interactive.args[0][:7], prefix)
        self.assertEqual(interactive.args[0][7:10], ['-t','--',self.host])
        self.assertIn('sudo sh -c', interactive.args[0][-1])
        self.assertIn(hashlib.sha256(self.data).hexdigest(), interactive.args[0][-1])
        self.assertEqual(close.args[0], prefix+['-O','exit','--',self.host])
        self.assertFalse(Path(prefix[2]).parent.exists())

    def test_cleanup_when_upload_or_install_fails(self):
        for invalid in (True, False):
            with self.subTest(invalid_upload=invalid), \
                 patch.object(subprocess,'check_output',return_value=b'bad' if invalid else b'/tmp/hlmo.abcdefghijkl') as sent, \
                 patch.object(subprocess,'run') as run:
                if not invalid:
                    run.side_effect = [subprocess.CalledProcessError(1,'ssh'), None]
                with self.assertRaises(ValueError if invalid else subprocess.CalledProcessError):
                    self.deploy(self.host, self.data, 'check')
                self.assertEqual(run.call_args.args[0][-4:], ['-O','exit','--',self.host])
                self.assertFalse(Path(sent.call_args.args[0][2]).parent.exists())


class Startup(unittest.TestCase):
    def test_cog_under_session_wrapper_and_direct_launch(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            for pid, name, parent in [(5,'cog',1), (10,'dbus-run-sessio',1),
                                      (20,'python3',10), (30,'cog',20)]:
                folder = proc/str(pid)
                folder.mkdir()
                (folder/'status').write_text(f'Name:\t{name}\nPPid:\t{parent}\n')
            self.assertEqual(target.cog_descendant('10',proc),'30')
            self.assertEqual(target.cog_descendant('20',proc),'30')
            self.assertIsNone(target.cog_descendant('0',proc))
            (proc/'30/status').write_text('Name:\tlauncher\nPPid:\t20\n')
            (proc/'30/exe').symlink_to('/usr/bin/cog')
            self.assertEqual(target.cog_descendant('10',proc),'30')
            (proc/'20/status').unlink()
            self.assertIsNone(target.cog_descendant('10',proc))

    def test_api_alone_is_insufficient(self):
        with patch.object(target,'service',return_value='321'), \
             patch.object(target.time,'monotonic',side_effect=[0,1,31]), \
             patch.object(target.time,'sleep'), \
             patch.object(target,'cog_descendant',return_value=None), \
             patch.object(target.http.client,'HTTPConnection') as conn:
            with self.assertRaisesRegex(RuntimeError,'no Cog process under service PID 321'):
                target.ready()
            conn.return_value.request.assert_not_called()

    def test_stable_cog_and_api(self):
        with patch.object(target,'service',return_value='321'), \
             patch.object(target.time,'monotonic',side_effect=[0,1,1,5,5]), \
             patch.object(target.time,'sleep'), \
             patch.object(target,'cog_descendant',return_value='123'), \
             patch.object(target.http.client,'HTTPConnection') as conn:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"apps":["YouTube"]}'
            target.ready()
            self.assertEqual(conn.return_value.request.call_count,2)
