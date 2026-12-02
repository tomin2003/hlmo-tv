# SPDX-License-Identifier: GPL-3.0-or-later
"""APT policy for writable installs and durable live overlays."""
from pathlib import Path

ENABLED = Path('/run/hlmo-package-updates-enabled')
POLICY = Path('/etc/apt/apt.conf.d/99hlmo-operating-mode')
PINS = Path('/etc/apt/preferences.d/99hlmo-live-boot')
WRITABLE = ('Installed', 'Persistent live', 'Stateless live')
PROTECTED = ('linux-*', 'initramfs-tools*', 'grub*', 'shim*',
             'live-boot*', 'live-config*', 'firmware-*', 'systemd-boot*',
             'amd64-microcode', 'intel-microcode', '*nvidia*', 'libcuda1', 'libnvcuvid1')
LIVE_PINS = 'Package: ' + ' '.join(PROTECTED) + '\nPin: version *\nPin-Priority: -1\n'
LIVE_APT = '''APT::Periodic::Enable "0";
Unattended-Upgrade::Package-Blacklist {
 "^linux-"; "^initramfs-tools"; "^grub"; "^shim";
 "^live-(boot|config)"; "^firmware-"; "^systemd-boot";
 "^(amd64|intel)-microcode$"; "nvidia"; "^lib(cuda|nvcuvid)1$";
};
'''
DISABLED_APT = '''APT::Periodic::Enable "0";
#clear Unattended-Upgrade::Allowed-Origins;
#clear Unattended-Upgrade::Origins-Pattern;
'''

def atomic(path, content):
    if path.exists() and path.read_text() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(content)
    temp.replace(path)

def install(mode):
    if mode not in WRITABLE:
        ENABLED.unlink(missing_ok=True)
    if mode == 'Read-only':
        return
    if mode == 'Installed':
        POLICY.unlink(missing_ok=True)
        PINS.unlink(missing_ok=True)
    elif mode in ('Persistent live', 'Stateless live'):
        atomic(POLICY, LIVE_APT)
        atomic(PINS, LIVE_PINS)
    else:
        atomic(POLICY, DISABLED_APT)
        PINS.unlink(missing_ok=True)
    if mode in WRITABLE:
        ENABLED.touch()
