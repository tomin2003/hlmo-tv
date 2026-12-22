# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

APP = Path(__file__).resolve().parents[1] / 'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0, str(APP))
import diagnostics
import media_probe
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
            with patch.object(diagnostics, 'POLICY', path), patch.dict(os.environ, {'HLMO_YOUTUBE_NATIVE_RESOLUTION':'0', 'HLMO_YOUTUBE_HFR_NATIVE':'0'}):
                diagnostics.publish(report, 'https://media.example:8443/prefix/web/')
            self.assertEqual(json.loads(path.read_text()), {'jellyfin':'https://media.example:8443', 'profiles':[],
                                                          'hfr':{}, 'youtubeResolutionBoost':True})
            self.assertEqual(path.stat().st_mode & 0o777, 0o644)
            with patch.object(diagnostics, 'POLICY', path), patch.dict(os.environ, {'HLMO_YOUTUBE_NATIVE_RESOLUTION':'1'}):
                diagnostics.publish(report, '')
            self.assertFalse(json.loads(path.read_text())['youtubeResolutionBoost'])

    def test_hfr_results_require_matching_profile_and_decoder(self):
        lines = [
            ['h264-main', 'vah264dec'], ['h264-high', 'vah264dec'],
            ['hfr', 'h264-main', 'vah264dec'],
            ['hfr', 'h264-high', 'otherdec'],
            ['hfr', 'vp9-0', 'vavp9dec'],
            ['hfr', 'h264-main', 'invalid:99'],
        ]
        result = SimpleNamespace(stdout=b'\n'.join(json.dumps(x).encode() for x in lines), returncode=0)
        with patch.object(subprocess, 'run', return_value=result):
            report = diagnostics.probe({}, {})
        self.assertEqual(report['profiles'], {'h264-main':'vah264dec', 'h264-high':'vah264dec'})
        self.assertEqual(report['hfr'], {'h264-main':media_probe.HFR_CAPS})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'media.json'
            with patch.object(diagnostics, 'POLICY', path):
                for disable in ('0', '1'):
                    with patch.dict(os.environ, {'HLMO_YOUTUBE_HFR_NATIVE':disable}):
                        diagnostics.publish(report, '')
                    published = json.loads(path.read_text())
                    self.assertEqual(published['hfr'], report['hfr'] if disable == '0' else {})
                    self.assertEqual(published['profiles'], ['h264-high','h264-main'])

    def test_hfr_requires_all_frames_at_realtime_speed(self):
        for rendered, dropped, elapsed, eos, expected in [
                (60, 0, .8, True, True), (59, 0, .8, True, False),
                (60, 1, .8, True, False), (60, 0, 1.1, True, False),
                (60, 0, .8, False, False)]:
            with self.subTest(rendered=rendered, dropped=dropped, elapsed=elapsed, eos=eos):
                gst = MagicMock()
                pipe = gst.parse_launch.return_value
                sink = MagicMock()
                stats = MagicMock()
                stats.get_value.side_effect = {'rendered':rendered, 'dropped':dropped}.__getitem__
                sink.get_property.side_effect = {'last-sample':True, 'stats':stats}.__getitem__
                pipe.get_by_name.side_effect = lambda name: sink if name == 'sink' else MagicMock()
                pipe.get_bus.return_value.timed_pop_filtered.return_value = SimpleNamespace(
                    type=gst.MessageType.EOS if eos else gst.MessageType.ERROR)
                with patch.object(media_probe.time, 'monotonic', side_effect=[10, 10+elapsed]):
                    self.assertEqual(media_probe.outputs_frame(gst, 'sample', 'h264parse', 'vah264dec',
                                                               frames=60, seconds=1), expected)
                pipe.set_state.assert_called_with(gst.State.NULL)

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
