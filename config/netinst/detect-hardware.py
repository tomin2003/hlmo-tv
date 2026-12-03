# SPDX-License-Identifier: GPL-3.0-or-later
"""Determine installer package requirements from the target's visible hardware."""
from pathlib import Path


def select(pci, cpu):
    packages = set()
    nvidia = False
    if 'GenuineIntel' in cpu:
        packages.update(('intel-microcode', 'firmware-sof-signed'))
    elif 'AuthenticAMD' in cpu:
        packages.add('amd64-microcode')
    for vendor, kind in pci:
        if kind.startswith('0x03'):
            if vendor == '0x8086':
                packages.update(('intel-media-va-driver', 'i965-va-driver', 'firmware-intel-graphics'))
            elif vendor == '0x1002':
                packages.update(('mesa-va-drivers', 'firmware-amd-graphics'))
            elif vendor == '0x10de':
                nvidia = True
                packages.update(('firmware-nvidia-graphics', 'firmware-misc-nonfree', 'mesa-va-drivers'))
        if kind.startswith('0x02'):
            firmware = {
                '0x8086': 'firmware-iwlwifi', '0x168c': 'firmware-atheros',
                '0x17cb': 'firmware-atheros', '0x14e4': 'firmware-brcm80211',
                '0x10ec': 'firmware-realtek', '0x14c3': 'firmware-mediatek',
            }.get(vendor)
            if firmware:
                packages.add(firmware)
    return sorted(packages), nvidia


if __name__ == '__main__':
    devices = [(p.joinpath('vendor').read_text().strip(), p.joinpath('class').read_text().strip())
               for p in Path('/sys/bus/pci/devices').iterdir()]
    packages, nvidia = select(devices, Path('/proc/cpuinfo').read_text())
    if nvidia:
        Path('nvidia-required').touch()
    print(' '.join(packages))
