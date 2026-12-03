# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('detect_hardware', ROOT/'config/netinst/detect-hardware.py')
detect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detect)


class Netinstall(unittest.TestCase):
    def test_offline_installer_coexists_with_netinst(self):
        config = ROOT/'config'
        self.assertIn('LB_DEBIAN_INSTALLER="live"', (config/'binary').read_text())
        preseed = (config/'includes.installer/preseed.cfg').read_text()
        self.assertIn('d-i live-installer/enable boolean true', preseed)
        self.assertIn('d-i apt-setup/use_mirror boolean false', preseed)
        self.assertIn('in-target /usr/lib/hlmo-tv/image-sources', preseed)
        self.assertIn('d-i apt-setup/use_mirror boolean true', (config/'netinst/preseed.cfg').read_text())

    def test_intel_and_vm(self):
        packages, proprietary = detect.select([('0x8086', '0x030000'), ('0x8086', '0x028000')], 'GenuineIntel')
        self.assertIn('intel-media-va-driver', packages)
        self.assertIn('firmware-iwlwifi', packages)
        self.assertFalse(proprietary)
        packages, proprietary = detect.select([('0x15ad', '0x030000')], '')
        self.assertEqual(packages, [])
        self.assertFalse(proprietary)

    def test_mixed_gpu(self):
        packages, proprietary = detect.select([('0x1002', '0x030000'), ('0x10de', '0x030200')], 'AuthenticAMD')
        self.assertIn('mesa-va-drivers', packages)
        self.assertIn('firmware-amd-graphics', packages)
        self.assertIn('amd64-microcode', packages)
        self.assertTrue(proprietary)
        self.assertNotIn('intel-media-va-driver', packages)

    def test_shared_package_partition(self):
        lists = ROOT/'config/package-lists'
        common = set((lists/'hlmo-tv.list.chroot').read_text().split()) | set((lists/'platform.list.chroot').read_text().split())
        hardware = set((lists/'hardware.list.chroot').read_text().split())
        live = set((lists/'live.list.chroot').read_text().split())
        self.assertFalse(common & hardware)
        self.assertFalse(common & live)
        self.assertIn('cog', common)
        self.assertIn('nvidia-kernel-dkms', hardware)
