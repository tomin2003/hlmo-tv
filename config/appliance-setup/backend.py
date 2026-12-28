# SPDX-License-Identifier: GPL-3.0-or-later
"""Installation worker. Only the dedicated, booted setup image can write disks."""
import contextlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import urllib.request
from collections import deque

import disks

PAYLOAD = Path(__file__).resolve().parent.parent/'payload'
ZONES = Path('/usr/share/zoneinfo')
MIRROR = 'https://deb.debian.org/debian'
PHASES = ['Preparing drive', 'Installing Debian', 'Installing HLMO TV',
          'Setting up your device', 'Installing bootloader', 'Finishing installation']


def zone_exists(zone):
    if not isinstance(zone, str):
        return False
    return any(line.split('\t')[2] == zone for line in (ZONES/'zone.tab').read_text().splitlines()
               if line and not line.startswith('#'))


def check_network():
    # A link alone is not sufficient. Check the actual signed archive endpoint
    # over TLS before touching a disk; APT verifies package signatures later.
    req = urllib.request.Request(MIRROR+'/dists/trixie/InRelease', method='HEAD')
    with urllib.request.urlopen(req, timeout=12) as result:
        if result.status != 200:
            raise RuntimeError('Debian archive is unavailable.')


def require_live():
    if os.geteuid() != 0 or 'hlmo.setup=1' not in Path('/proc/cmdline').read_text().split():
        raise RuntimeError('Installation is only available from HLMO Setup media.')
    if not Path('/run/live/medium').is_mount():
        raise RuntimeError('Cannot verify the live installation medium.')


def require_supported_firmware():
    # This first implementation supports BIOS and ordinary UEFI. Do not start
    # erasing a disk on a firmware configuration we cannot install for.
    for flag in Path('/sys/firmware/efi/efivars').glob('SecureBoot-*'):
        if flag.read_bytes()[4:5] == b'\x01':
            raise RuntimeError('Disable Secure Boot before starting this setup.')


def verify_partition(path, selected, number):
    st = os.stat(path)
    if not stat.S_ISBLK(st.st_mode):
        raise RuntimeError('Expected a block partition.')
    node = (Path('/sys/dev/block') / f'{os.major(st.st_rdev)}:{os.minor(st.st_rdev)}').resolve()
    if (node.parent.name != selected['name']
            or (node.parent/'diskseq').read_text().strip() != selected['sequence']
            or (node/'partition').read_text().strip() != str(number)):
        raise RuntimeError('Partition identity does not match the confirmed disk.')


def is_uefi():
    return Path('/sys/firmware/efi').is_dir()


def copy_network_profiles(target, source=Path('/etc/NetworkManager/system-connections')):
    profiles = target/'etc/NetworkManager/system-connections'
    profiles.mkdir(parents=True,exist_ok=True)
    for profile in source.glob('*.nmconnection'):
        if not profile.is_symlink() and profile.is_file():
            dest = profiles/profile.name
            # Open with private permissions before writing credentials.
            fd = os.open(dest, os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd,'wb') as out, profile.open('rb') as original:
                os.fchmod(out.fileno(),0o600)
                shutil.copyfileobj(original,out)


class Job:
    def __init__(self):
        self.lock = threading.Lock()
        self.state = 'ready'
        self.phase = 'Ready'
        self.step = 0
        self.error = ''
        self.activity = ''
        self.log = deque(maxlen=80)
        self.wrote = False

    def snapshot(self):
        with self.lock:
            return dict(state=self.state, phase=self.phase, step=self.step,
                        total=len(PHASES), error=self.error, activity=self.activity, log=list(self.log),
                        wrote=self.wrote)

    def reset(self):
        with self.lock:
            if self.state != 'failed' or self.wrote:
                return False
            self.state = 'ready'
            self.phase = 'Ready'
            self.step = 0
            self.error = ''
            self.activity = ''
            self.log.clear()
            return True

    def update(self, phase):
        with self.lock:
            self.phase = phase
            self.step = PHASES.index(phase) + 1
            self.activity = ''
            self.log.append(phase)

    def message(self, line):
        with self.lock:
            line = line.strip()[:500]
            self.log.append(line)
            if line.startswith('HLMO TV: '):
                self.activity = line.removeprefix('HLMO TV: ')

    def command(self, *args, input_text=None, env=None):
        # Never pass the Wi-Fi password to shell commands or logs.
        self.message('Running ' + Path(args[0]).name)
        with subprocess.Popen(args, stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors='replace', env=env) as process:
            if input_text is not None:
                process.stdin.write(input_text)
                process.stdin.close()
            for line in process.stdout:
                self.message(line)
            if process.wait():
                raise RuntimeError(f'{Path(args[0]).name} failed (exit {process.returncode}).')

    def start(self, selected, zone):
        with self.lock:
            if self.state != 'ready':
                raise RuntimeError('Setup has already started.')
            self.state = 'running'
            self.phase = 'Checking requirements'
        threading.Thread(target=self.worker, args=(selected, zone), daemon=True).start()

    def worker(self, selected, zone):
        try:
            self.install(selected, zone)
        except Exception as exc:
            with self.lock:
                self.state = 'failed'
                self.error = str(exc)
                self.log.append(self.error)
        else:
            with self.lock:
                self.state = 'complete'
                self.phase = 'Installation complete'

    def install(self, selected, zone):
        require_live()
        require_supported_firmware()
        if not zone_exists(zone):
            raise RuntimeError('Choose a valid time zone.')
        check_network()
        # Validate all installation assets before the irreversible operation.
        with tempfile.TemporaryDirectory(prefix='hlmo-payload-check-') as check:
            self.command('tar', '-xf', str(PAYLOAD/'payload.tar'), '-C', check)
            self.command('/bin/sh', str(PAYLOAD/'install-target'), '--check-payload', check)
        needed = ['sfdisk','lsblk','mkfs.ext4','mkfs.fat','mount','umount','debootstrap','blkid','udevadm','chroot']
        if missing := [name for name in needed if shutil.which(name) is None]:
            raise RuntimeError('Missing installation tools: ' + ', '.join(missing))
        uefi = is_uefi()
        self.update(PHASES[0])
        disk = disks.verify(selected)['path']
        # Revalidate the exact disk identity after all preflight work.
        with self.lock:
            self.wrote = True
        self.command('sfdisk', '--wipe', 'always', '--wipe-partitions', 'always', disk,
                     input_text=disks.layout(uefi))
        self.command('udevadm', 'settle')
        boot, root = disks.partition_path(disk, 1), disks.partition_path(disk, 2)
        for number, part in enumerate((boot, root),1):
            for _ in range(50):
                if Path(part).exists():
                    break
                time.sleep(.2)
            else:
                raise RuntimeError('Partition device did not appear.')
            verify_partition(part,selected,number)
        verify_partition(root,selected,2)
        self.command('mkfs.ext4', '-F', '-L', 'HLMO-TV', root)
        if uefi:
            verify_partition(boot,selected,1)
            self.command('mkfs.fat', '-F', '32', '-n', 'HLMOBOOT', boot)

        # Own all mounts and unwind them even after errors. Never bind host /run
        # (which contains the live service manager and network bus).
        target = Path(tempfile.mkdtemp(prefix='hlmo-target-', dir='/run'))
        mounted = []
        def mount(source, destination, *options):
            destination.mkdir(parents=True, exist_ok=True)
            self.command('mount', *options, str(source), str(destination))
            mounted.append(destination)
            if '--rbind' in options:
                self.command('mount', '--make-rslave', str(destination))

        install_env = {**os.environ, 'DEBIAN_FRONTEND':'noninteractive',
                       'SYSTEMD_OFFLINE':'1', 'APT_LISTCHANGES_FRONTEND':'none', 'LC_ALL':'C.UTF-8'}
        def chroot(*args, input_text=None):
            self.command('chroot', str(target), *args, input_text=input_text, env=install_env)
        def uuid(path):
            return subprocess.check_output(['blkid','-s','UUID','-o','value',path],text=True).strip()

        try:
            verify_partition(root,selected,2)
            mount(root, target)
            self.update(PHASES[1])
            self.command('debootstrap','--arch=amd64','--variant=minbase','--force-check-gpg',
                         '--keyring=/usr/share/keyrings/debian-archive-keyring.gpg',
                         '--include=systemd-sysv,ca-certificates,locales,python3,dbus,debian-archive-keyring',
                         'trixie',str(target),MIRROR,env=install_env)
            fstab = f'UUID={uuid(root)} / ext4 defaults 0 1\n'
            if uefi:
                verify_partition(boot,selected,1)
                mount(boot, target/'boot/efi')
                fstab += f'UUID={uuid(boot)} /boot/efi vfat umask=0077 0 2\n'
            (target/'etc/fstab').write_text(fstab)
            for name in ('dev','sys','proc'):
                mount('/'+name, target/name, '--rbind')
            mount('tmpfs', target/'run', '-t','tmpfs')
            # A running target service must never affect the live installer.
            policy = target/'usr/sbin/policy-rc.d'
            policy.write_text('#!/bin/sh\nexit 101\n')
            policy.chmod(0o755)
            resolver = target/'etc/resolv.conf'
            resolver.unlink(missing_ok=True)
            shutil.copyfile('/etc/resolv.conf',resolver)
            (target/'etc/hostname').write_text('hlmo-tv\n')
            (target/'etc/hosts').write_text('127.0.0.1 localhost\n127.0.1.1 hlmo-tv\n::1 localhost ip6-localhost ip6-loopback\n')
            (target/'etc/locale.gen').write_text('en_US.UTF-8 UTF-8\n')
            chroot('locale-gen')
            (target/'etc/default/locale').write_text('LANG=en_US.UTF-8\n')
            self.update(PHASES[2])
            shutil.copyfile(PAYLOAD/'payload.tar', target/'tmp/hlmo-payload.tar')
            shutil.copyfile(PAYLOAD/'install-target',target/'tmp/hlmo-install-target')
            chroot('/bin/sh','/tmp/hlmo-install-target')
            self.update(PHASES[3])
            tz = target/'etc/localtime'
            tz.unlink(missing_ok=True)
            tz.symlink_to('/usr/share/zoneinfo/'+zone)
            (target/'etc/timezone').write_text(zone+'\n')
            chroot('passwd','-l','root')
            chroot('passwd','-l','hlmotv')
            chroot('systemctl','disable','ssh.service')
            if (target/'lib/systemd/system/ssh.socket').exists() or (target/'usr/lib/systemd/system/ssh.socket').exists():
                chroot('systemctl','disable','ssh.socket')
            # Setup media is non-persistent; copy only its root-owned NM
            # keyfiles to the installed system with private permissions.
            copy_network_profiles(target)
            self.update(PHASES[4])
            verify_partition(root,selected,2)
            if uefi:
                verify_partition(boot,selected,1)
                chroot('debconf-set-selections', input_text='grub-efi-amd64 grub2/update_nvram boolean false\n')
                chroot('apt-get','install','-y','--no-install-recommends','grub-efi-amd64','efibootmgr')
                chroot('grub-install','--target=x86_64-efi','--efi-directory=/boot/efi',
                       '--bootloader-id=HLMO-TV','--removable','--no-nvram')
            else:
                # Do not let package installation independently write a disk.
                # Install explicitly after revalidating its identity.
                chroot('debconf-set-selections',input_text='grub-pc grub-pc/install_devices multiselect\ngrub-pc grub-pc/install_devices_empty boolean true\n')
                chroot('apt-get','install','-y','--no-install-recommends','grub-pc')
                verify_partition(root,selected,2)
                chroot('grub-install','--target=i386-pc',disk)
                chroot('debconf-set-selections',input_text=f'grub-pc grub-pc/install_devices multiselect {disk}\ngrub-pc grub-pc/install_devices_empty boolean false\n')
            chroot('update-grub')
            policy.unlink()
            self.update(PHASES[5])
            if not (target/'boot/grub/grub.cfg').stat().st_size:
                raise RuntimeError('Boot configuration was not created.')
            if not (target/'var/lib/hlmo-tv/first-boot-pending').is_file():
                raise RuntimeError('First boot configuration is missing.')
            self.command('sync')
        finally:
            # An unmount failure is an installation failure; do not pretend
            # that an incompletely detached target is ready to reboot.
            cleanup_errors = []
            for destination in reversed(mounted):
                try:
                    self.command('umount','--recursive',str(destination))
                except Exception as exc:
                    cleanup_errors.append(str(exc))
            with contextlib.suppress(OSError):
                target.rmdir()
            if cleanup_errors:
                raise RuntimeError('Could not detach the installation target: '+', '.join(cleanup_errors))
