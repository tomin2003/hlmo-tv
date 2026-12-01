# SPDX-License-Identifier: GPL-3.0-or-later
"""Report the backing filesystem actually used by the root overlay."""
import json
import os
import shutil
import subprocess
from pathlib import Path

STATE = Path('/var/lib/hlmo-tv')
PROFILE = STATE / 'data'

def mount(path):
    result = subprocess.run(['findmnt','-J','-T',str(path),'-o','TARGET,SOURCE,FSTYPE,OPTIONS,UUID'],
                            capture_output=True,text=True,timeout=4,check=True)
    return json.loads(result.stdout)['filesystems'][0]

def classify(live, root, upper):
    if 'rw' not in root['options'].split(','):
        return 'Read-only', False
    if not live:
        return 'Installed', True
    if root['fstype']=='overlay' and upper and upper['source'].startswith('/dev/') and 'rw' in upper['options'].split(',') and upper['fstype'] not in ('squashfs','iso9660'):
        return 'Persistent live', True
    return 'Stateless live', False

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

def prepare():
    from browser_user import account
    user=account()
    STATE.mkdir(mode=0o711,parents=True,exist_ok=True)
    STATE.chmod(0o711)
    for path in (PROFILE,STATE/'cache',STATE/'config'):
        if path.is_symlink():raise RuntimeError('Invalid browser profile directory')
        path.mkdir(mode=0o700,exist_ok=True)
        if path.stat().st_uid!=user.pw_uid:
            # One-time migration of profiles created by the original root service.
            for base,dirs,files in os.walk(path,followlinks=False):
                for name in dirs+files:os.chown(Path(base)/name,user.pw_uid,user.pw_gid,follow_symlinks=False)
            os.chown(path,user.pw_uid,user.pw_gid)
        path.chmod(0o700)
    from update_policy import install
    report=status()
    install(report['mode'])
    print(json.dumps(report),flush=True)

if __name__=='__main__':
    from reset import apply
    apply()
    prepare()
