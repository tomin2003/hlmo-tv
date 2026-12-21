# SPDX-License-Identifier: GPL-3.0-or-later
"""Report the backing filesystem actually used by the root overlay."""
import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

STATE = Path('/var/lib/hlmo-tv')
PROFILE = STATE / 'data'

def mount(path):
    result = subprocess.run(['findmnt','-J','-T',str(path),'-o','TARGET,SOURCE,FSTYPE,OPTIONS,UUID'],
                            capture_output=True,text=True,timeout=4,check=True)
    return json.loads(result.stdout)['filesystems'][0]

def classify(live, root, upper):
    from native_core import classify as classify_native, encode
    upper = upper or {}
    mode = classify_native(live, encode(root.get('fstype')), encode(root.get('options')),
                           encode(upper.get('source')), encode(upper.get('fstype')),
                           encode(upper.get('options')))
    return ('Read-only', 'Installed', 'Persistent live', 'Stateless live')[mode], mode in (1, 2)

def status():
    args=Path('/proc/cmdline').read_text().split()
    live='boot=live' in args or Path('/run/live/medium').is_mount()
    root=mount('/')
    upper=None
    for option in root['options'].split(','):
        if option.startswith('upperdir='):
            raw=Path(option.split('=',1)[1])
            for path in (raw,Path('/run')/raw.relative_to('/') if raw.is_absolute() else raw):
                if path.is_dir():
                    upper=mount(path)
                    break
    mode,durable=classify(live,root,upper)
    capacity=shutil.disk_usage(STATE if STATE.exists() else '/')
    return dict(mode=mode,persistent=durable,identity=(upper or root).get('uuid'),device=(upper or root)['source'],total=capacity.total,
                used=capacity.used,available=capacity.free,
                warning='Persistence requested but no writable disk-backed root overlay was verified.' if 'persistence' in args and not durable else '')

def prepare_browser(user):
    STATE.mkdir(mode=0o711, parents=True, exist_ok=True)
    STATE.chmod(0o711)
    owner = (user.pw_uid, user.pw_gid)
    marker = STATE / '.browser-owner-v2'
    stamp = f'{owner[0]}:{owner[1]}'
    migrate = not marker.exists() or marker.read_text() != stamp
    for name in ('data', 'cache', 'config'):
        path = STATE / name
        if path.is_symlink():
            raise RuntimeError('Invalid browser profile directory')
        path.mkdir(mode=0o700, exist_ok=True)
        info = path.stat()
        if migrate or (info.st_uid, info.st_gid) != owner:
            # Earlier versions only checked the top directory. A root-owned
            # registry nested in an otherwise usable cache needs repair too.
            for _, dirs, files, parent in os.fwalk(path, follow_symlinks=False):
                for child in dirs + files:
                    info = os.stat(child, dir_fd=parent, follow_symlinks=False)
                    if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
                        continue
                    if (info.st_uid, info.st_gid) != owner:
                        os.chown(child, *owner, dir_fd=parent, follow_symlinks=False)
            os.chown(path, *owner)
        path.chmod(0o700)
    if migrate:
        marker.write_text(stamp)


def prepare():
    from browser_user import account
    prepare_browser(account())
    from update_policy import install
    report=status()
    install(report['mode'])
    print(json.dumps(report),flush=True)

if __name__=='__main__':
    from reset import apply
    apply()
    prepare()
