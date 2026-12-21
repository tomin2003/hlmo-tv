# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual verifier up to the SquashFS boundary."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

VERIFY = Path(__file__).resolve().parents[1]/'tools/verify-image'


class VerifyBootFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.live = self.root/'live'
        self.live.mkdir()
        (self.live/'vmlinuz-6.12').write_bytes(b'kernel')
        (self.live/'initrd.img-6.12').write_bytes(b'ramdisk')
        for name, body in [('xorriso', 'cp -a "$FIXTURE/live" "$7"'),
                           ('unsquashfs', 'exit 42')]:
            script = self.root/name
            script.write_text('#!/bin/sh\n' + body + '\n')
            script.chmod(0o755)

    def verify(self, expected):
        result = subprocess.run([str(VERIFY), str(self.root/'fixture.iso')],
                                env=dict(os.environ, PATH=str(self.root)+':'+os.environ['PATH'],
                                         FIXTURE=str(self.root)), capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout+result.stderr)
        return result.stdout+result.stderr

    def test_single_pair_and_boot_aliases_reach_squashfs(self):
        self.verify(42)
        (self.live/'vmlinuz').symlink_to('vmlinuz-6.12')
        (self.live/'initrd.img').symlink_to('initrd.img-6.12')
        self.assertIn('Checking /live/vmlinuz-6.12 and /live/initrd.img-6.12', self.verify(42))
        (self.live/'initrd.copy').write_bytes(b'ramdisk')
        self.verify(42)

    def test_conflicts_and_missing_files(self):
        (self.live/'vmlinuz').write_bytes(b'other kernel')
        self.assertIn('Distinct', self.verify(1))
        (self.live/'vmlinuz').unlink()
        (self.live/'initrd.img-6.12').unlink()
        self.assertIn('Missing /live/initrd', self.verify(1))

    def test_invalid_alias(self):
        for target in ('missing', '../outside', 'initrd.img-6.12'):
            link = self.live/'vmlinuz'
            link.symlink_to(target)
            self.assertIn('Invalid /live', self.verify(1))
            link.unlink()
