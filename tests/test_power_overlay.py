# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0,str(ROOT))
import power_overlay as power


class Popup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.menu = power.PowerOverlay()
        for p in (patch.object(power, 'PATH', self.root/'power.json'),
                  patch.object(power.config_store, 'read', return_value={'theme':'sakura'}),
                  patch.object(power, 'perform')):
            p.start()
            self.addCleanup(p.stop)
        self.menu.toggle()

    def frame(self):
        data = json.loads(power.PATH.read_text())
        self.menu.acknowledge(data['revision'])
        return data

    def test_current_theme_on_each_open(self):
        self.assertEqual(self.frame()['theme'], 'sakura')
        self.menu.close()
        power.config_store.read.return_value = {'theme':'showa'}
        self.menu.toggle()
        self.assertEqual(self.frame()['theme'], 'mistral')
        self.menu.key('next')
        self.assertEqual(self.frame()['theme'], 'mistral')

    def test_no_blind_selection_or_stale_ack(self):
        self.menu.key('ok')
        self.assertIsNone(self.menu.confirm)
        frame = self.frame()
        self.menu.key('next')
        self.menu.acknowledge(frame['revision'])
        self.menu.key('ok')
        self.assertIsNone(self.menu.confirm)
        self.menu.deadline = 0
        self.menu.poll()
        self.assertFalse(power.PATH.exists())
        power.perform.assert_not_called()

    def test_confirm_defaults_to_cancel_and_back_preserves_selection(self):
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        self.assertIs(self.frame()['confirm'],False)
        self.menu.key('ok')
        self.assertIsNone(self.frame()['confirm'])
        self.menu.key('ok')
        self.menu.key('back')
        self.assertEqual(self.frame()['index'],1)
        self.menu.key('back')
        self.assertFalse(self.menu.visible)
        power.perform.assert_not_called()

    def test_standby_requires_black_frame_and_new_press(self):
        self.assertEqual(self.frame()['choices'][0], 'standby')
        self.menu.key('ok')
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        with patch.object(power, 'standby') as sleep:
            self.menu.poll()
            sleep.assert_not_called()
            self.assertTrue(self.frame()['working'])
            self.assertTrue(self.menu.consume_standby(2))
            self.assertFalse(self.menu.wake_requested.is_set())
            self.assertTrue(self.menu.consume_standby(1))
            self.assertTrue(self.menu.wake_requested.is_set())
            self.menu.poll()
            sleep.assert_called_once()
        self.assertFalse(self.menu.visible)
        self.assertFalse(self.menu.consume_standby(1))
        power.perform.assert_not_called()

    def test_restart_once_after_confirmed_frame(self):
        self.menu.key('next')
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        self.menu.key('next')
        self.assertTrue(self.frame()['confirm'])
        self.menu.key('ok')
        self.menu.poll()
        power.perform.assert_not_called()
        self.assertTrue(self.frame()['working'])
        self.menu.poll()
        self.menu.poll()
        power.perform.assert_called_once_with('reboot')
        self.assertFalse(power.PATH.exists())

    def test_suspend_waits_for_playback_and_wake(self):
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        self.frame()
        with patch.object(power.idle, 'playing_until', float('inf')):
            self.menu.poll()
            power.perform.assert_not_called()
        self.menu.poll()
        self.menu.poll()
        power.perform.assert_called_once_with('suspend')
        self.assertTrue(self.menu.visible)
        with patch.object(power.idle, 'hdmi_grace', float('inf')):
            self.menu.poll()
        self.assertFalse(self.menu.visible)

    def test_inhibitor_error_does_not_navigate(self):
        self.menu.key('next')
        power.perform.side_effect = RuntimeError('Sleep blocked by update')
        self.frame()
        self.menu.key('ok')
        self.menu.key('next')
        self.frame()
        self.menu.key('ok')
        self.frame()
        self.menu.poll()
        self.assertEqual(self.frame()['error'],'Sleep blocked by update')
        self.menu.key('ok')
        self.assertFalse(self.menu.visible)

    def test_disabled_suspend_and_toggle(self):
        self.menu.toggle()
        self.assertFalse(power.PATH.exists())
        power.config_store.read.return_value = {'manual':False}
        self.menu.toggle()
        self.assertNotIn('suspend',self.frame()['choices'])
        self.menu.key('previous')
        self.assertEqual(self.frame()['index'],3)
        self.menu.key('ok')
        self.assertFalse(self.menu.visible)

    @unittest.skipUnless(shutil.which('cc'), 'requires C compiler')
    def test_native_wait_releases_on_new_frame_close_and_timeout(self):
        binary = self.root/'wait'
        subprocess.run(['cc','-Wall','-Werror','-I',str(ROOT),'-x','c','-','-o',str(binary)],
                       input=r'''
#include "power_wait.h"
#include <stdlib.h>
int main(int argc, char **argv) {
    unsigned rev = atoi(argv[2]);
    if (!power_current(argv[1], rev)) return 1;
    puts("waiting");
    fflush(stdout);
    power_wait(argv[1], rev, atoi(argv[3]));
    return 0;
}''',text=True,check=True)
        for action in ('next', 'back', 'timeout'):
            if not self.menu.visible:
                self.menu.toggle()
            with subprocess.Popen([str(binary),str(power.PATH),str(self.menu.revision),
                                   '100' if action=='timeout' else '3000'],
                                  stdout=subprocess.PIPE,text=True) as child:
                self.assertEqual(child.stdout.readline().strip(),'waiting')
                self.assertIsNone(child.poll())
                self.menu.key(action)
                self.assertEqual(child.wait(timeout=1),0)
