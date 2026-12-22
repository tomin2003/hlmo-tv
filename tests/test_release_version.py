# SPDX-License-Identifier: GPL-3.0-or-later
import os
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseVersion(unittest.TestCase):
    def test_release(self):
        version = (ROOT/'config/includes.chroot/opt/hlmo-tv/VERSION').read_text().strip()
        self.assertRegex(version, r'^\d+\.\d+\.\d+(-rc\.\d+)?$')
        tag = 'v' + version
        self.assertEqual((ROOT/'CHANGELOG.md').read_text().splitlines()[0].split()[1], tag)
        ref = os.environ.get('GITHUB_REF', '')
        if ref.startswith('refs/tags/v'):
            self.assertEqual(ref, 'refs/tags/' + tag)
