# SPDX-License-Identifier: GPL-3.0-or-later
"""Read hardware state for backlight and CPU power management."""
from pathlib import Path

SYS = Path('/sys')


def read(path):
    try:
        return path.read_text().strip()
    except OSError:
        return ''
