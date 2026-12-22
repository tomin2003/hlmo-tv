# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / 'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0, str(APP))
import diagnostics
import storage


class Media(unittest.TestCase):
    def test_partial_probe_and_browser_identity(self):
        env = {'XDG_CACHE_HOME': '/browser/cache', 'GST_PLUGIN_FEATURE_RANK': 'vah264dec:270'}
        credentials = dict(user=12, group=12, extra_groups=[33])
        lines = b'["h264-main","vah264dec"]\n["hevc-main10","bogus:900"]\n["made-up","va"]\n{'
        with patch.object(subprocess, 'run', side_effect=subprocess.TimeoutExpired('probe', 25, output=lines)) as run:
            report = diagnostics.configure(env, credentials)
        self.assertEqual(report['profiles'], {'h264-main': 'vah264dec'})
        self.assertFalse(report['complete'])
        self.assertEqual(run.call_args.kwargs['extra_groups'], [33])
        self.assertEqual(run.call_args.kwargs['user'], 12)
        self.assertTrue(env['GST_PLUGIN_FEATURE_RANK'].endswith('vah264dec:270'))
        self.assertNotIn('GST_DEBUG', env)

    def test_no_hardware_and_private_publication(self):
        with patch.object(subprocess, 'run', side_effect=FileNotFoundError):
            report = diagnostics.probe({}, {})
        self.assertFalse(report['profiles'])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'media.json'
            with patch.object(diagnostics, 'POLICY', path), patch.dict(os.environ, {'HLMO_YOUTUBE_NATIVE_RESOLUTION':'0'}):
                diagnostics.publish(report, 'https://media.example:8443/prefix/web/')
            self.assertEqual(json.loads(path.read_text()), {'jellyfin':'https://media.example:8443', 'profiles':[],
                                                          'youtubeResolutionBoost':True})
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            with patch.object(diagnostics, 'POLICY', path), patch.dict(os.environ, {'HLMO_YOUTUBE_NATIVE_RESOLUTION':'1'}):
                diagnostics.publish(report, '')
            self.assertFalse(json.loads(path.read_text())['youtubeResolutionBoost'])

    def test_nested_cache_ownership_migration(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(storage, 'STATE', Path(tmp)):
            cache = Path(tmp) / 'cache/gstreamer-1.0'
            cache.mkdir(parents=True)
            file = cache / 'registry.bin'
            file.touch()
            symlink = cache / 'external'
            symlink.symlink_to('/outside')
            user = SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
            original = os.stat
            def wrong_owner(name, *args, **kwargs):
                info = original(name, *args, **kwargs)
                if name == 'registry.bin':
                    return SimpleNamespace(st_uid=user.pw_uid+1, st_gid=user.pw_gid,
                                           st_mode=info.st_mode, st_nlink=1)
                return info
            with patch.object(os, 'stat', side_effect=wrong_owner), patch.object(os, 'chown') as change:
                storage.prepare_browser(user)
                self.assertTrue(any(c.args[0]=='registry.bin' and c.kwargs['follow_symlinks'] is False
                                    for c in change.call_args_list))
                change.reset_mock()
                storage.prepare_browser(user)
                change.assert_not_called()
            self.assertTrue(symlink.is_symlink())
