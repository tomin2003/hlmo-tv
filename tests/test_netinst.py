# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DETECT = ROOT/'config/includes.chroot/opt/hlmo-tv/native/build/detect-hardware'

def select(pci, cpu):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        devices=root/'pci'
        devices.mkdir()
        for i, (vendor, kind) in enumerate(pci):
            path=devices/str(i)
            path.mkdir()
            (path/'vendor').write_text(vendor+'\n')
            (path/'class').write_text(kind+'\n')
        cpuinfo=root/'cpuinfo'
        marker=root/'nvidia-required'
        cpuinfo.write_text(cpu)
        output=subprocess.check_output([DETECT, devices, cpuinfo, marker], text=True)
        return output.split(), marker.exists()


class Netinstall(unittest.TestCase):
    def test_overlay_replaces_dangling_destination_links(self):
        installer = ROOT/'config/netinst/install-target'
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/'source'
            target = Path(tmp)/'target'
            for path in (source, target):
                (path/'etc').mkdir(parents=True)
            (source/'etc/config').write_text('new content')
            (target/'etc/config').symlink_to('not-yet-created')
            (target/'etc/untouched').symlink_to('other-missing-file')
            (source/'etc/source-link').symlink_to('future-file')
            subprocess.run(['/bin/sh', str(installer), '--copy-overlay',
                            str(source), str(target)], check=True)
            self.assertFalse((target/'etc/config').is_symlink())
            self.assertEqual((target/'etc/config').read_text(), 'new content')
            self.assertTrue((target/'etc/untouched').is_symlink())
            self.assertEqual((target/'etc/source-link').readlink(), Path('future-file'))
            self.assertFalse((target/'etc/not-yet-created').exists())

    def test_payload_preflight_rejects_missing_required_hook(self):
        required = ('common-packages', 'nvidia-packages', 'detect-hardware.c',
                    'root/usr/share/hlmo-tv/debian.sources', 'root/opt/hlmo-tv/manager/main.c',
                    'root/opt/hlmo-tv/native/Makefile', 'root/opt/hlmo-tv/native/hlmo.h',
                    'root/opt/hlmo-tv/native/core.c', 'root/opt/hlmo-tv/native/keys.c',
                    'root/opt/hlmo-tv/native/files.c', 'root/opt/hlmo-tv/native/media.c',
                    'root/opt/hlmo-tv/native/transitions.c', 'root/opt/hlmo-tv/native/css_literal.c',
                    'root/opt/hlmo-tv/manager/manager.h',
                    'root/opt/hlmo-tv/manager/audio.c',
                    'root/opt/hlmo-tv/manager/bluetooth.c',
                    'root/opt/hlmo-tv/manager/common.c',
                    'root/opt/hlmo-tv/manager/display.c',
                    'root/opt/hlmo-tv/manager/http.c',
                    'root/opt/hlmo-tv/manager/input.c',
                    'root/opt/hlmo-tv/manager/lifecycle.c',
                    'root/opt/hlmo-tv/manager/media_probe.c',
                    'root/opt/hlmo-tv/manager/network.c',
                    'root/opt/hlmo-tv/manager/storage.c',
                    'root/opt/hlmo-tv/manager/system.c',
                    'root/opt/hlmo-tv/manager/api-smoke.sh',
                    'hooks/0880-keyboard.hook.chroot', 'hooks/0900-hlmo-tv.hook.chroot')
        installer = ROOT/'config/netinst/install-target'
        with tempfile.TemporaryDirectory() as tmp:
            payload = Path(tmp)/'payload with spaces'
            command = ['/bin/sh', str(installer), '--check-payload', str(payload)]
            for name in required:
                path = payload/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture\n')
            subprocess.run(command, check=True, capture_output=True)
            for name in required[-14:]:
                path = payload/name
                path.unlink()
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(name, result.stderr)
                path.write_text('')
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(name, result.stderr)
                path.write_text('fixture\n')

    def test_offline_installer_coexists_with_netinst(self):
        config = ROOT/'config'
        self.assertIn('LB_DEBIAN_INSTALLER="live"', (config/'binary').read_text())
        preseed = (config/'includes.installer/preseed.cfg').read_text()
        self.assertIn('d-i live-installer/enable boolean true', preseed)
        self.assertIn('d-i apt-setup/use_mirror boolean false', preseed)
        self.assertIn('in-target /usr/lib/hlmo-tv/image-sources', preseed)
        self.assertIn('d-i apt-setup/use_mirror boolean true', (config/'netinst/preseed.cfg').read_text())

    def test_intel_and_vm(self):
        packages, proprietary = select([('0x8086', '0x030000'), ('0x8086', '0x028000')], 'GenuineIntel')
        self.assertIn('intel-media-va-driver', packages)
        self.assertIn('firmware-iwlwifi', packages)
        self.assertFalse(proprietary)
        packages, proprietary = select([('0x15ad', '0x030000')], '')
        self.assertEqual(packages, [])
        self.assertFalse(proprietary)

    def test_mixed_gpu(self):
        packages, proprietary = select([('0x1002', '0x030000'), ('0x10de', '0x030200')], 'AuthenticAMD')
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
