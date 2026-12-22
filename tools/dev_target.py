# SPDX-License-Identifier: GPL-3.0-or-later
"""Target half of tools/dev-deploy. Run from a verified zipapp on the TV."""
import fcntl
import http.client
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import zipfile

APP = Path('/opt/hlmo-tv')
BACKUPS = Path('/var/backups/hlmo-tv-dev')
UNIT = 'hlmo-tv.service'


def service(*args):
    return subprocess.check_output(['systemctl', *args, UNIT], text=True, timeout=40).strip()


def cog_descendant(pid, proc=Path('/proc')):
    # The systemd drop-in runs dbus-run-session -> Python -> Cog. Build a
    # parent map from one scan and ignore browsers outside this service.
    if not pid.isdecimal() or int(pid) == 0:
        return None
    parents = {}
    browsers = set()
    for path in proc.glob('[0-9]*/status'):
        try:
            fields = dict(line.split(b':', 1) for line in path.read_bytes().splitlines()
                          if line.startswith((b'Name:', b'PPid:')))
            child = path.parent.name
            parents[child] = fields[b'PPid'].strip().decode('ascii')
            if fields[b'Name'].strip().lower() == b'cog':
                browsers.add(child)
        except (OSError, KeyError, UnicodeError):
            continue  # Short-lived processes can exit during enumeration.
    for browser in parents:
        current = browser
        seen = set()
        while current in parents and current not in seen:
            seen.add(current)
            current = parents[current]
            if current == pid:
                if browser in browsers:
                    return browser
                # GLib can change the main thread name independently of the executable.
                try:
                    if (proc/browser/'exe').readlink().name == 'cog':
                        return browser
                except OSError:
                    pass
                break
    return None


def ready():
    """Require the same running launcher, its Cog descendant and the loopback API."""
    deadline = time.monotonic() + 30
    stable = None
    reason = 'no startup sample'
    while time.monotonic() < deadline:
        pid = service('show', '-p', 'MainPID', '--value')
        conn = http.client.HTTPConnection('127.0.0.1', 8080, timeout=2)
        try:
            if not pid.isdecimal() or int(pid) == 0:
                raise OSError('systemd has no running MainPID')
            cog = cog_descendant(pid)
            if not cog:
                raise OSError(f'no Cog process under service PID {pid}')
            conn.request('GET', '/api/apps')
            response = conn.getresponse()
            if response.status != 200:
                raise OSError(f'launcher API returned HTTP {response.status}')
            data = json.load(response)
            if not isinstance(data, dict) or not data.get('apps'):
                raise ValueError('launcher API returned no apps')
            reason = f'service PID {pid} and Cog PID {cog} did not stay stable'
            if not stable or stable[:2] != (pid, cog):
                stable = (pid, cog, time.monotonic())
            elif time.monotonic() - stable[2] >= 3:
                return
        except (OSError, ValueError, http.client.HTTPException) as exc:
            reason = str(exc)
            stable = None
        finally:
            conn.close()
        time.sleep(.5)
    raise RuntimeError(f'Launcher readiness timed out after 30 seconds: {reason}')


def stage(archive, work):
    with zipfile.ZipFile(archive) as src:
        src.extractall(work)
    app = work/'app'
    for path in app.rglob('*.py'):
        compile(path.read_bytes(), str(path), 'exec')
    subprocess.run(['sh', str(work/'build.sh')], check=True, timeout=90,
                   env={**os.environ, 'HLMO_BUILD_DIR':str(app), 'PYTHONDONTWRITEBYTECODE':'1'})
    return {str(p.relative_to(app)):p.read_bytes() for p in app.rglob('*') if p.is_file()}


def snapshot(files):
    result = {}
    for name in files:
        dest = APP/name
        if not dest.is_relative_to(APP) or dest.resolve() != dest:
            raise ValueError(f'Unsafe launcher path: {name}')
        result[name] = dest.read_bytes() if dest.exists() else None
    return result


def install(files):
    for name, data in files.items():
        dest = APP/name
        if data is None:
            dest.unlink(missing_ok=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as tmp:
            try:
                tmp.write(data)
                tmp.flush()
                os.fchmod(tmp.fileno(), 0o755 if name == 'extensions/keyboard.so' else 0o644)
                os.replace(tmp.name, dest)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        if dest.suffix == '.py':
            for cached in (dest.parent/'__pycache__').glob(dest.stem+'.*.pyc'):
                cached.unlink()


def save(path, files):
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as out:
        out.writestr('missing.json', json.dumps([k for k,v in files.items() if v is None]))
        for name, data in files.items():
            if data is not None:
                out.writestr('app/'+name, data)


def load(path):
    with zipfile.ZipFile(path) as src:
        files = dict.fromkeys(json.loads(src.read('missing.json')))
        files.update({k[4:]:src.read(k) for k in src.namelist() if k.startswith('app/')})
        return files


def activate(files, check=False):
    old = snapshot(files)
    changes = {k:v for k,v in files.items() if v != old[k]}
    if not changes:
        print('Launcher already up to date.')
        return
    print('Changed files:', *sorted(changes), sep='\n  ', flush=True)
    if check:
        return
    previous = {k:old[k] for k in changes}
    pending = BACKUPS/'pending.zip'
    # Never leave a partial archive as the recovery point.
    staged = BACKUPS/'staged.zip'
    save(staged, previous)
    staged.replace(pending)
    try:
        service('stop')
        install(changes)
        service('start')
        ready()
        pending.replace(BACKUPS/'previous.zip')
    except BaseException:
        service('stop')
        install(previous)
        service('start')
        ready()
        pending.unlink()
        print('Previous launcher restored.', flush=True)
        raise
    print('Launcher and Cog ready. Previous files saved for --rollback.')


def recover(pending, action):
    files = load(pending)
    restored = snapshot(files) == files
    if action != 'rollback' and not restored:
        sys.exit('Interrupted deployment. Run --rollback first.')
    if action == 'rollback':
        service('stop')
        install(files)
        service('start')
    # A previous probe may have failed after the rollback actually finished.
    # Only retire its recovery point after checking both disk and runtime.
    ready()
    if action != 'check':
        pending.unlink()
    print('Previous launcher verified.', flush=True)


def main():
    action = sys.argv[1]
    if not (APP/'app.py').is_file():
        sys.exit('HLMO TV launcher missing')
    with open('/run/hlmo-dev-deploy.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
        pending = BACKUPS/'pending.zip'
        if pending.exists():
            recover(pending, action)
            if action == 'rollback':
                return
        if action == 'rollback':
            previous = BACKUPS/'previous.zip'
            if not previous.exists():
                sys.exit('No previous deployment to restore.')
            activate(load(previous))
        else:
            with tempfile.TemporaryDirectory() as tmp:
                activate(stage(sys.argv[0], Path(tmp)), check=action=='check')


if __name__ == '__main__':
    main()
