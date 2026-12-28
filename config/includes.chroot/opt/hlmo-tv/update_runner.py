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
import standby_network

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


def now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def package_count():
    try:
        import apt
        return sum(pkg.is_upgradable for pkg in apt.Cache())
    except (ImportError, SystemError, OSError, RuntimeError):
        return None


def installed_versions():
    """Compare actual installed versions; a successful command alone proves no changes."""
    try:
        result = subprocess.run(['/usr/bin/dpkg-query', '-W',
                                 '-f=${binary:Package}\t${Version}\t${db:Status-Status}\n'],
                                capture_output=True, text=True, timeout=30, check=True)
        versions = {name: version for line in result.stdout.splitlines()
                if len(fields := line.split('\t')) == 3
                for name, version, status in [fields] if status == 'installed'}
        return versions or None
    except (OSError, subprocess.SubprocessError):
        return None


def run(kind):
    operations = commands(kind)
    with LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another package update is already running.', flush=True)
            return
        path = storage.STATE/'update-result.json'
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            state = {}
        def publish(**changes):
            state.update(changes)
            update_policy.atomic(path, json.dumps(state))
        publish(kind=kind, started=now(), finished=None, phase='preparing',
                error=None, before=None, remaining=None, upgraded=None, installed=None)
        env = dict(os.environ, DEBIAN_FRONTEND='noninteractive', NEEDRESTART_MODE='l')
        try:
            mode = storage.status()['mode']
            if mode not in update_policy.WRITABLE:
                raise RuntimeError('Package installation requires a writable root filesystem.')
            update_policy.install(mode)
            publish(phase='network')
            with standby_network.maintenance():
                publish(phase='refreshing')
                subprocess.run(operations[0], env=env, check=True)
                publish(last_refresh=now(), before=package_count(), phase='upgrading')
                before = installed_versions()
                try:
                    subprocess.run(operations[1], env=env, check=True)
                finally:
                    after = installed_versions()
                    if before is not None and after is not None:
                        publish(upgraded=sum(before[p] != after[p] for p in before.keys() & after.keys()),
                                installed=len(after.keys() - before.keys()))
                    publish(remaining=package_count())
                publish(last_upgrade=now(), phase='finishing')
            publish(last_success=now(), finished=now(), phase='complete')
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            phase = state['phase']
            detail = f' (exit {exc.returncode})' if isinstance(exc, subprocess.CalledProcessError) else ''
            publish(error=f'{phase.capitalize()} failed{detail}; see update service journal.',
                    finished=now(), phase='failed')
            raise RuntimeError(state['error']) from exc


if __name__ == '__main__':
    run(sys.argv[1])
