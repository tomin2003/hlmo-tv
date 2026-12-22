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


def cog_child(pid):
    if pid.isdecimal() and int(pid) > 0:
        for path in Path('/proc').glob('[0-9]*/status'):
            try:
                status = path.read_bytes().splitlines()
            except OSError:
                continue  # Short-lived processes can exit during enumeration.
            if b'Name:\tcog' in status and b'PPid:\t' + pid.encode() in status:
                return path.parent.name
    return None


def ready():
    """Require the same running launcher, its Cog child and the loopback API."""
    deadline = time.monotonic() + 30
    stable = None
    while time.monotonic() < deadline:
        pid = service('show', '-p', 'MainPID', '--value')
        conn = http.client.HTTPConnection('127.0.0.1', 8080, timeout=2)
        try:
            cog = cog_child(pid)
            if not cog:
                raise OSError('Waiting for Cog')
            conn.request('GET', '/api/apps')
            response = conn.getresponse()
            if response.status == 200 and json.load(response).get('apps'):
                if not stable or stable[:2] != (pid, cog):
                    stable = (pid, cog, time.monotonic())
                elif time.monotonic() - stable[2] >= 3:
                    return
            else:
                stable = None
        except (OSError, ValueError, http.client.HTTPException):
            stable = None
        finally:
            conn.close()
        time.sleep(.5)
    raise RuntimeError('Launcher and Cog did not become ready within 30 seconds')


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
            if action != 'rollback':
                sys.exit('Interrupted deployment. Run --rollback first.')
            files = load(pending)
            snapshot(files)  # Reject paths that have become symlinks.
            service('stop')
            install(files)
            service('start')
            ready()
            pending.unlink()
            print('Interrupted deployment restored.')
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
