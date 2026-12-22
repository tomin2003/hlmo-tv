# SPDX-License-Identifier: GPL-3.0-or-later
import ctypes as C
from contextlib import ExitStack
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import display_power as dp


class DisplayPower(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.stack.enter_context(patch.object(dp.wake, 'SYS', root))
        for port, ident, enabled in [('card0-HDMI-A-1', 42, 'enabled'),
                                     ('card0-DP-1', 43, 'disabled'),
                                     ('card1-HDMI-A-1', 44, 'enabled')]:
            node = root/'class/drm'/port
            node.mkdir(parents=True)
            (node/'connector_id').write_text(str(ident))
            (node/'enabled').write_text(enabled)
        self.browser = Mock(pid=101)
        self.weston = Mock(pid=102)
        self.browser.poll.return_value = self.weston.poll.return_value = None
        self.master = self.stack.enter_context(patch.object(dp, 'master', return_value=(7, 'card0')))
        self.drm = self.stack.enter_context(patch.object(dp, 'library')).return_value
        self.set_power = self.drm.drmModeConnectorSetProperty
        self.set_power.return_value = 0
        self.properties = dp.Properties(1, (C.c_uint32*1)(9), (C.c_uint64*1)(dp.ON))
        self.drm.drmModeObjectGetProperties.return_value = C.pointer(self.properties)
        self.drm.drmModeGetProperty.return_value = C.pointer(dp.Property(9, 0, b'DPMS'))

    def test_weston_restore_on_interruption(self):
        with patch.object(dp.os, 'killpg') as signals, self.assertRaises(RuntimeError):
            with ExitStack() as stack:
                dp.park(stack, self.browser, self.weston)
                self.master.assert_called_once_with(stack, self.drm, 102)
                self.set_power.assert_called_once_with(7, 42, 9, dp.OFF)
                raise RuntimeError()
        self.assertEqual(self.set_power.call_args_list, [call(7,42,9,dp.OFF), call(7,42,9,dp.ON)])
        self.assertEqual(signals.call_args_list, [call(101,signal.SIGSTOP), call(102,signal.SIGSTOP),
                                                 call(102,signal.SIGCONT), call(101,signal.SIGCONT)])

    @patch.object(dp.os, 'killpg')
    def test_direct_and_already_off(self, signals):
        self.properties.values[0] = dp.OFF
        with ExitStack() as stack:
            dp.park(stack, self.browser, None)
            self.master.assert_called_once_with(stack, self.drm, 101)
        self.set_power.assert_not_called()
        signals.assert_called_with(101, signal.SIGCONT)

    @patch.object(dp.os, 'killpg')
    def test_rejected_off_does_not_force_on(self, signals):
        self.set_power.return_value = -1
        with ExitStack() as stack:
            dp.park(stack, self.browser, None)
        self.set_power.assert_called_once_with(7, 42, 9, dp.OFF)
        self.browser.terminate.assert_not_called()

    @patch.object(dp.os, 'killpg')
    def test_failed_wake_requests_recovery(self, signals):
        self.set_power.side_effect = [0,-1,-1,-1]
        with ExitStack() as stack:
            dp.park(stack, self.browser, None)
        self.browser.terminate.assert_called_once()
        signals.assert_called_with(101, signal.SIGCONT)

    def test_real_child_resumes_without_drm_access(self):
        self.master.side_effect = PermissionError('no master')
        with subprocess.Popen(['sleep', '5'], start_new_session=True) as child:
            try:
                with ExitStack() as stack:
                    dp.park(stack, child, None)
                    for _ in range(50):
                        if Path(f'/proc/{child.pid}/stat').read_text().split()[2] == 'T':
                            break
                        time.sleep(.01)
                    else:
                        self.fail('child did not park')
                child.terminate()
                self.assertEqual(child.wait(timeout=1), -signal.SIGTERM)
            finally:
                child.kill()
