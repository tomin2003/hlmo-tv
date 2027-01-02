# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a transparent native Xcursor; the isolated web overlay paints our cursor."""
import struct
from pathlib import Path

def generate(directory):
    path = Path(directory) / 'default/cursors/left_ptr'
    path.parent.mkdir(parents=True, exist_ok=True)
    # Xcursor file header, TOC, image header, and 32x32 transparent ARGB pixels.
    path.write_bytes(b'Xcur' + struct.pack('<15I', 16, 0x10000, 1,
        0xfffd0002, 32, 28, 36, 0xfffd0002, 32, 1, 32, 32, 0, 0, 0)
        + bytes(32*32*4))

if __name__ == '__main__':
    generate('pointer-runtime/cursor-theme')
