# SPDX-License-Identifier: GPL-3.0-or-later
"""Native APT policy installation and atomic update-result publication."""
from pathlib import Path
from native_core import atomic_write, update_policy

ENABLED = Path('/run/hlmo-package-updates-enabled')
POLICY = Path('/etc/apt/apt.conf.d/99hlmo-operating-mode')
PINS = Path('/etc/apt/preferences.d/99hlmo-live-boot')
WRITABLE = ('Installed', 'Persistent live', 'Stateless live')

def atomic(path, content):
    if path.exists() and path.read_text() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, content.encode('utf-8'))

def install(mode):
    update_policy(mode, ENABLED, POLICY, PINS)
