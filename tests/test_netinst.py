# SPDX-License-Identifier: GPL-3.0-or-later
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('detect_hardware', ROOT/'config/netinst/detect-hardware.py')
detect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(detect)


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
        required = ('common-packages', 'nvidia-packages', 'detect-hardware.py',
                    'root/usr/share/hlmo-tv/debian.sources', 'root/opt/hlmo-tv/app.py',
                    'root/usr/lib/hlmo-tv/prepare-installed',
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
            for name in required[-2:]:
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
        self.assertIn('in-target /usr/lib/hlmo-tv/image-sources', (config/'installer/finish').read_text())
        self.assertIn('d-i apt-setup/use_mirror boolean true', (config/'netinst/preseed.cfg').read_text())

    def test_guided_install_still_requires_disk_confirmation(self):
        for name in ('includes.installer', 'netinst'):
            preseed = (ROOT/'config'/name/'preseed.cfg').read_text()
            mode = 'net' if name == 'netinst' else 'live'
            for item in ('partman/early_command string /bin/sh /hlmo/choose',
                         f'preseed/late_command string /bin/sh /hlmo/finish {mode}',
                         'netcfg/hostname string hlmo-tv', 'debian-installer/locale string en_US.UTF-8',
                         'apt-setup/cdrom/set-first boolean false', 'pkgsel/run_tasksel boolean false',
                         'popularity-contest/participate boolean false'):
                self.assertIn(item, preseed)
            if mode == 'net':
                self.assertIn('mirror/http/hostname string deb.debian.org', preseed)
            self.assertIn('d-i passwd/user-password-crypted password !', preseed)
            self.assertIn('d-i passwd/root-login boolean false', preseed)
            self.assertIn('d-i partman-auto/method string regular', preseed)
            self.assertIn('d-i partman-auto/choose_recipe select atomic', preseed)
            self.assertNotIn('partman-auto/disk string', preseed)
            for key in ('partman/confirm', 'partman/confirm_nooverwrite', 'partman/confirm_write_new_label'):
                self.assertIn(f'd-i {key} seen false', preseed)
                self.assertNotIn(f'd-i {key} boolean true', preseed)
        self.assertIn('LB_DEBIAN_INSTALLER_GUI="true"', (ROOT/'config/binary').read_text())
        self.assertTrue((ROOT/'config/includes.installer/usr/share/graphics/logo_debian.png').is_file())
        self.assertIn('prepare-installed', (ROOT/'config/installer/finish').read_text())
        self.assertIn('prepare-installed', (ROOT/'config/netinst/install-target').read_text())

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
