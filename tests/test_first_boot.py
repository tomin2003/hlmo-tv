# SPDX-License-Identifier: GPL-3.0-or-later
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'config/includes.chroot/opt/hlmo-tv'))
import first_boot


class FirstBoot(unittest.TestCase):
    def test_existing_install_not_prompted_and_completion_persistent(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(first_boot.storage,'STATE',Path(tmp)):
            marker=Path(tmp)/'first-boot-pending'
            self.assertFalse(first_boot.pending())
            marker.touch()
            self.assertTrue(first_boot.pending())
            with patch.object(first_boot.pairing,'busy',True):
                with self.assertRaises(RuntimeError):first_boot.complete()
                self.assertTrue(marker.exists())
            with patch.object(first_boot.pairing,'busy',False):
                self.assertEqual(first_boot.complete(),{'pending':False})
                self.assertFalse(first_boot.pending())
                self.assertEqual(first_boot.complete(),{'pending':False})
