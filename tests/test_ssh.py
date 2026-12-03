# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / 'config/includes.chroot/opt/hlmo-tv'
sys.path.insert(0, str(APP))
import ssh


class PasswordLogin(unittest.TestCase):
    def test_missing_account_has_specific_error(self):
        with patch.object(ssh.pwd, 'getpwnam', side_effect=KeyError), patch.object(ssh, 'execute') as execute:
            with self.assertRaisesRegex(RuntimeError, 'account is missing'):
                ssh.password_login(True, 'TestPassword123')
            execute.assert_not_called()

    def test_password_failure_restores_policy_and_redacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = Path(tmp) / 'password.conf'
            original = b'PasswordAuthentication no\n'
            policy.write_bytes(original)
            result = subprocess.CompletedProcess(['chpasswd'], 1, '', 'PAM error: TestPassword123')
            with patch.object(ssh, 'PASSWORD_POLICY', policy), patch.object(ssh.pwd, 'getpwnam'), patch.object(ssh, 'execute'), patch.object(Path, 'mkdir'), patch.object(ssh.subprocess, 'run', return_value=result):
                with self.assertRaisesRegex(RuntimeError, 'PAM error: \\[redacted\\]'):
                    ssh.password_login(True, 'TestPassword123')
            self.assertEqual(policy.read_bytes(), original)

    def test_success_updates_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            policy = Path(tmp) / 'password.conf'
            result = subprocess.CompletedProcess(['chpasswd'], 0, '', '')
            with patch.object(ssh, 'PASSWORD_POLICY', policy), patch.object(ssh.pwd, 'getpwnam'), patch.object(ssh, 'execute') as execute, patch.object(Path, 'mkdir'), patch.object(ssh.subprocess, 'run', return_value=result), patch.object(ssh, 'ssh_status', return_value={'enabled':True}):
                ssh.password_login(True, 'TestPassword123')
                execute.assert_any_call('systemctl', 'reload', 'ssh.service')
            self.assertIn(b'AllowUsers hlmotv', policy.read_bytes())
