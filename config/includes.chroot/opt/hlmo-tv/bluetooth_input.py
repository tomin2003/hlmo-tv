# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

HID = {'00001812-0000-1000-8000-00805f9b34fb', '00001124-0000-1000-8000-00805f9b34fb'}


def input_present(addresses, root=Path('/sys/class/input')):
    for node in root.glob('event*/device'):
        try:
            if (int((node/'id/bustype').read_text(), 16) == 5 and
                    (node/'uniq').read_text().strip().upper() in addresses and
                    int((node/'capabilities/ev').read_text().split()[-1], 16) & 2):
                return True
        except (OSError, ValueError, IndexError):
            continue
    return False
