# SPDX-License-Identifier: GPL-3.0-or-later
"""Test wrapper sequencing and cache-preserving flags without root or live-build."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class BuildWrapperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        (self.root / 'tools').mkdir()
        shutil.copy2(ROOT / 'tools/build', self.root / 'tools/build')
        self.log = self.root / 'calls'
        self.env = {**os.environ, 'PATH': str(self.bin) + ':' + os.environ['PATH'],
                    'CALLS': str(self.log), 'http_proxy': ''}
        # Make all invoked external image tooling inert. Only the call sequence
        # and arguments are asserted; this deliberately does not pretend to
        # install packages or verify an actual ISO.
        self.stub(self.bin / 'lb', '''
printf 'lb %s proxy=%s\n' "$*" "${http_proxy:-}" >> "$CALLS"
if [ "$1" = "${FAIL_STAGE:-}" ]; then exit 7; fi
''')
        self.stub(self.bin / 'chroot', 'printf "chroot %s\\n" "$*" >> "$CALLS"')
        self.stub(self.root / 'tools/verify-image', '''
printf 'verify %s\n' "$*" >> "$CALLS"
exit "${VERIFY_STATUS:-0}"
''')
        for cmd in ('xorriso', 'unsquashfs', 'file', 'lsinitramfs', 'gzip', 'cpio'):
            self.stub(self.bin / cmd, 'exit 0')

    @staticmethod
    def stub(path, body):
        path.write_text('#!/bin/sh\nset -eu\n' + body + '\n')
        path.chmod(0o755)

    def invoke(self, *args, **env):
        return subprocess.run([self.root / 'tools/build', *args], cwd=self.root,
                              env={**self.env, **env}, capture_output=True, text=True)

    def calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def test_first_build_runs_all_stages_and_verification(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [
            'lb config proxy=', 'lb bootstrap proxy=', 'lb chroot proxy=',
            'lb installer proxy=', 'chroot chroot /usr/lib/hlmo-tv/image-sources',
            'lb binary proxy=', 'lb source proxy=', 'verify live-image-amd64.hybrid.iso'])
        self.assertIn('Verify ISO finished', (self.root / 'build.log').read_text())

    def test_repeat_build_preserves_cache(self):
        (self.root / '.build').mkdir()
        cache = self.root / 'cache'
        cache.mkdir()
        (cache / 'cached.deb').write_text('fixture')
        self.assertEqual(self.invoke().returncode, 0)
        self.assertEqual(self.calls()[0], 'lb clean --all proxy=')
        self.assertTrue((cache / 'cached.deb').exists())
        self.assertNotIn('lb clean --purge proxy=', self.calls())

    def test_resume_and_purge(self):
        (self.root / 'chroot').mkdir()
        self.assertEqual(self.invoke('--resume').returncode, 0)
        self.assertEqual(self.calls()[0], 'lb config proxy=')
        self.log.unlink()
        self.assertEqual(self.invoke('--purge').returncode, 0)
        self.assertEqual(self.calls()[0], 'lb clean --purge proxy=')
        self.log.unlink()
        self.assertEqual(self.invoke('--resume', '--purge').returncode, 2)
        self.assertFalse(self.log.exists())

    def test_proxy_is_scoped_to_build(self):
        proxy = 'http://127.0.0.1:3142'
        self.assertEqual(self.invoke('--apt-proxy', proxy).returncode, 0)
        self.assertIn(f'lb bootstrap proxy={proxy}', self.calls())
        self.assertIn(f'lb chroot proxy={proxy}', self.calls())
        self.log.unlink()
        self.assertEqual(self.invoke().returncode, 0)
        self.assertIn('lb bootstrap proxy=', self.calls())
        self.assertEqual(self.invoke('--apt-proxy', 'http://bad;command').returncode, 2)
        self.assertEqual(self.invoke('--apt-proxy').returncode, 2)

    def test_failure_is_not_hidden_by_tee(self):
        result = self.invoke(FAIL_STAGE='chroot')
        self.assertEqual(result.returncode, 7)
        self.assertNotIn('lb binary proxy=', self.calls())
        self.log.unlink()
        self.assertEqual(self.invoke(VERIFY_STATUS='9').returncode, 9)
        self.assertIn('verify live-image-amd64.hybrid.iso', self.calls())


if __name__ == '__main__':
    unittest.main()
