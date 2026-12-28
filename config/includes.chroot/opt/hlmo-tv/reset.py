# SPDX-License-Identifier: GPL-3.0-or-later
"""Execute a confirmed appliance-data reset early on the next boot."""
import json
import shutil
import subprocess
from pathlib import Path
import storage

def remove(path):
    if path.is_symlink() or path.is_file():path.unlink()
    elif path.is_dir():shutil.rmtree(path)

def apply():
    request=storage.STATE/'reset-request'
    if not request.exists():return
    kind,identity=json.loads(request.read_text())
    state=storage.status()
    if not identity or state['identity']!=identity or not state['persistent']:raise RuntimeError('Reset device has changed')
    if kind not in ('browser','settings','factory'):raise RuntimeError('Unknown reset type')
    if kind in ('browser','factory'):
        for sub in ('data','cache','config'):remove(storage.STATE/sub)
    if kind in ('settings','factory'):
        for sub in ('device.json','time-format'):remove(storage.STATE/sub)
    if kind=='factory':
        for directory in ('/var/lib/bluetooth','/var/lib/pulse','/etc/NetworkManager/system-connections'):
            root=Path(directory)
            if root.is_dir():
                for path in root.iterdir():remove(path)
        remove(Path('/etc/ssh/sshd_config.d/00-00-hlmo-password.conf'))
        remove(Path('/etc/ssh/authorized_keys/hlmotv'))
        for key in Path('/etc/ssh').glob('ssh_host_*_key*'):remove(key)
        localtime=Path('/etc/localtime')
        localtime.unlink(missing_ok=True)
        localtime.symlink_to('/usr/share/zoneinfo/Etc/UTC')
    if kind=='factory':
        (storage.STATE/'first-boot-pending').touch(mode=0o600)
    request.unlink()
