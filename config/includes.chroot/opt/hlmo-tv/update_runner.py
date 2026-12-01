# SPDX-License-Identifier: GPL-3.0-or-later
"""One transaction at a time; native APT locks still protect administrators."""
import fcntl
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
import storage
import update_policy

LOCK = Path('/run/hlmo-package-update.lock')
APT = ['/usr/bin/apt-get', '-o', 'DPkg::Lock::Timeout=120',
       '-o', 'Acquire::Retries=2']

def commands(kind):
    refresh = APT + ['-o', 'APT::Update::Error-Mode=any', 'update']
    if kind == 'automatic':
        return [refresh, ['/usr/bin/unattended-upgrade']]
    if kind == 'manual':
        return [refresh, APT + ['-o', 'Dpkg::Options::=--force-confdef',
                                '-o', 'Dpkg::Options::=--force-confold',
                                '-y', '--no-remove', '--with-new-pkgs', 'upgrade']]
    raise ValueError('Unknown package update mode')

def run(kind):
    operations = commands(kind)
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another package update is already running.', flush=True)
            return
        mode = storage.status()['mode']
        if mode not in update_policy.WRITABLE:
            raise RuntimeError('Package installation requires a writable root filesystem.')
        update_policy.install(mode)
        path = storage.STATE/'update-result.json'
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            state = {}
        env = dict(os.environ, DEBIAN_FRONTEND='noninteractive', NEEDRESTART_MODE='l')
        try:
            for operation in operations:
                subprocess.run(operation, env=env, check=True)
            state.update(last_success=datetime.now().astimezone().isoformat(timespec='minutes'), error=None)
        except (OSError, subprocess.CalledProcessError) as exc:
            state['error'] = 'Package update failed; see the system journal.'
            raise RuntimeError(state['error']) from exc
        finally:
            update_policy.atomic(path, json.dumps(state))

if __name__ == '__main__':
    run(sys.argv[1])
