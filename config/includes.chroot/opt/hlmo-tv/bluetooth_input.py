# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path

HID = {'00001812-0000-1000-8000-00805f9b34fb', '00001124-0000-1000-8000-00805f9b34fb'}


def advertised_input(props):
    """Bluetooth SIG Remote Control or HID appearance, or HID service UUID."""
    appearance = props.get('Appearance', 0)
    return bool(HID.intersection(u.lower() for u in props.get('UUIDs', [])) or
                isinstance(appearance, int) and
                (0x0180 <= appearance <= 0x01bf or 0x03c0 <= appearance <= 0x03ff))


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

