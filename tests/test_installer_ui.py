# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the graphical chooser without an X server or access to disks."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'config/installer'


class InstallerUI(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_preview_navigation(self):
        subprocess.run(['sh', SRC/'build', self.root, 'preview'], cwd=ROOT, check=True)
        ui = self.root/'hlmo'
        disks = self.root/'drives'
        disks.write_text('/dev/sda\t67108864\t2\tVMware Disk\n/dev/nvme0n1\t500118192\t3\tSSD\n')
        png = self.root/'preview.png'

        def preview(keys):
            return subprocess.run([ui/'setup', 'preview', ui/'regions', disks, keys, png],
                                  capture_output=True, text=True)

        self.assertTrue((ui/'wallpaper.png').read_bytes().startswith(b'\x89PNG'))
        self.assertTrue((self.root/'usr/share/graphics/logo_debian.png').read_bytes().startswith(b'\x89PNG'))
        theme = (self.root/'etc/gtk-2.0/gtkrc').read_text()
        self.assertIn('/hlmo/wallpaper.png', theme)
        self.assertIn('GtkProgressBar', theme)
        self.assertIn('Hungary\tEurope/Budapest\tHU', (ui/'regions').read_text())
        (ui/'regions').write_text('Austria\tEurope/Vienna\tAT\nHungary\tEurope/Budapest\tHU\n')
        self.assertEqual(preview('h+>+').stdout, '/dev/nvme0n1 Europe/Budapest HU\n')
        self.assertTrue(png.read_bytes().startswith(b'\x89PNG'))
        self.assertEqual(preview('h+-<++').stdout, '/dev/sda Europe/Vienna AT\n')
        self.assertEqual(preview('+--').returncode, 1)
        self.assertEqual(preview('@h++').stdout, 'Europe/Budapest HU 0\n')
        self.assertEqual(preview('@h+>+').stdout, 'Europe/Budapest HU 1\n')
        (ui/'regions').write_text('Canada\tAmerica/Toronto\tCA\nCanada\tAmerica/Vancouver\tCA\n')
        self.assertEqual(preview('+>++').stdout, '/dev/sda America/Vancouver CA\n')
        self.assertEqual(preview('+>+-<++').stdout, '/dev/sda America/Toronto CA\n')
        disks.write_text('')
        self.assertEqual(preview('++').returncode, 2)

    def bridge(self, action, model=None, vendor=None, expected='Drive'):
        # Substitute a private filesystem for the kernel, disk nodes and d-i.
        root = self.root
        for path in ('sys/block', 'proc/self', 'tmp/.X11-unix', 'dev', 'hlmo'):
            (root/path).mkdir(parents=True)
        for path in ('proc/cmdline', 'proc/swaps', 'tmp/.X11-unix/X0'):
            (root/path).touch()
        (root/'proc/self/mountinfo').write_text('20 10 8:1 / /cdrom ro\n')
        for i, name in enumerate(('sda', 'sdb', 'sdc', 'sdd')):
            (root/'dev'/name).touch()
            disk = root/'sys/block'/name
            (disk/'holders').mkdir(parents=True)
            for attr, value in [('dev', f'8:{i*16}'), ('ro', int(i == 1)), ('size', 60000), ('diskseq', i)]:
                (disk/attr).write_text(str(value))
        attrs = root/'sys/block/sdd/device'
        attrs.mkdir()
        if model is not None:
            (attrs/'model').write_text(model)
        if vendor is not None:
            (attrs/'vendor').write_text(vendor)
        (root/'sys/block/sda/sda1').mkdir()
        (root/'sys/block/sda/sda1/dev').write_text('8:1')
        (root/'sys/block/sdc/holders/dm-0').touch()
        (root/'hlmo/regions').write_text('Hungary\tEurope/Budapest\tHU\n')
        ui = root/'hlmo/setup'
        ui.write_text('#!/bin/sh\n' + action + '\necho /dev/sdd Europe/Budapest HU\n')
        ui.chmod(0o755)
        script = (SRC/'choose').read_text().replace('[ -b "$disk" ]', '[ -f ".$disk" ]')
        for prefix in ('/proc/', '/sys/', '/tmp/', '/hlmo/'):
            script = script.replace(prefix, '.'+prefix)
        script = script.replace('[ -S ', '[ -f ')
        mocks = 'list-devices() { echo /dev/sda /dev/sdb /dev/sdc /dev/sdd; }\ndebconf-set() { echo "$@"; }\n'
        # dash disallows hyphens in shell function names.
        script = (mocks+script).replace('list-devices', 'list_devices').replace('debconf-set', 'debconf_set')
        result = subprocess.run(['sh', '-ec', script], cwd=root, capture_output=True, text=True)
        self.assertEqual((root/'tmp/hlmo-install/disks').read_text().splitlines(), [f'/dev/sdd\t60000\t3\t{expected}'])
        return result

    def test_busy_and_read_only_excluded(self):
        result = self.bridge(':')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ['partman-auto/disk /dev/sdd', 'grub-installer/bootdev /dev/sdd'])

    def test_vmware_model_and_vendor(self):
        result = self.bridge(':', model='Virtual disk    \n', vendor='VMware  \n',
                             expected='VMware Virtual disk')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_model_with_control_characters(self):
        result = self.bridge(':', model='ACME SSD\t(SATA)\n', vendor='ACME',
                             expected='ACME SSD (SATA)')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_disk_replaced(self):
        result = self.bridge('echo 99 > sys/block/sdd/diskseq')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')

    def test_escape(self):
        result = self.bridge('exit 1')
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')

    def test_setup_deferred_until_graphical_frontend(self):
        root = self.root
        for directory in ('hlmo', 'tmp/.X11-unix', 'var/lib/dpkg/info'):
            (root/directory).mkdir(parents=True)
        hook = root/'var/lib/dpkg/info/localechooser.postinst'
        hook.write_text('#!/bin/sh\necho "$@"\nexit 12\n')
        hook.chmod(0o755)
        setup = root/'hlmo/setup'
        setup.write_text('#!/bin/sh\necho "Europe/Budapest HU 0"\n')
        setup.chmod(0o755)
        start = root/'hlmo/start'
        script = (SRC/'start').read_text().replace('[ -S ', '[ -f ').replace('[ ! -S ', '[ ! -f ')
        for prefix in ('/var/', '/tmp/', '/hlmo/'):
            script = script.replace(prefix, '.'+prefix)
        start.write_text(script)
        subprocess.run(['sh', start, 'online'], cwd=root, check=True)
        location = root/'tmp/hlmo-install/location'
        self.assertFalse(location.exists())
        (root/'tmp/.X11-unix/X0').touch()
        result = subprocess.run([hook, 'configure', '1'], cwd=root, capture_output=True, text=True)
        self.assertEqual(result.returncode, 12, result.stderr)
        self.assertEqual(result.stdout, 'configure 1\n')
        self.assertEqual(location.read_text(), 'Europe/Budapest HU 0\n')
