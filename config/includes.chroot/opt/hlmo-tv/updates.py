# SPDX-License-Identifier: GPL-3.0-or-later
"""Settings interface for Debian package transactions and scheduling."""
from datetime import date as calendar_date
import json
import re
import subprocess
import threading
from pathlib import Path
import storage
from update_policy import WRITABLE

SERVICE = 'hlmo-update.service'
MANUAL = 'hlmo-manual-update.service'
TIMER = 'hlmo-update.timer'
SCHEDULE = Path('/etc/systemd/system/hlmo-update.timer.d/schedule.conf')
lock = threading.Lock()

def systemctl(*args):
    p = subprocess.run(['systemctl', *args], capture_output=True, text=True, timeout=10)
    if p.returncode:
        raise RuntimeError(p.stderr.strip() or 'Update service operation failed')

def scheduled_values():
    if SCHEDULE.exists():
        match = re.search(r'^OnCalendar=(\*-\*-\*|\d{4}-\d{2}-\d{2}) (\d\d:\d\d):00$', SCHEDULE.read_text(), re.M)
        if match:
            return match[2], None if match[1]=='*-*-*' else match[1]
    return '04:00', None

def scheduled_time():
    return scheduled_values()[0]

def require_writable():
    if storage.status()['mode'] not in WRITABLE:
        raise RuntimeError('Package updates require a writable root filesystem.')

def schedule(value, date=None):
    require_writable()
    if not isinstance(value, str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', value):
        raise RuntimeError('Enter an update time in HH:MM format')
    if date is not None:
        try:
            if calendar_date.fromisoformat(date).isoformat()!=date:
                raise ValueError()
        except (ValueError,TypeError):
            raise RuntimeError('Choose a valid calendar date') from None
    with lock:
        SCHEDULE.parent.mkdir(parents=True, exist_ok=True)
        previous = SCHEDULE.read_text() if SCHEDULE.exists() else None
        temp = SCHEDULE.with_suffix('.tmp')
        temp.write_text('[Timer]\nOnCalendar=\nOnCalendar='+(date or '*-*-*')+' '+value+':00\n')
        temp.replace(SCHEDULE)
        try:
            systemctl('daemon-reload')
            systemctl('try-restart', TIMER)
        except Exception:
            if previous is None:
                SCHEDULE.unlink(missing_ok=True)
            else:
                SCHEDULE.write_text(previous)
            systemctl('daemon-reload')
            systemctl('try-restart', TIMER)
            raise
    return status()

def running():
    for service in (SERVICE, MANUAL):
        state = subprocess.run(['systemctl','show','-p','ActiveState','--value',service],
                               capture_output=True, text=True, timeout=4)
        if state.stdout.strip() in ('activating','active','deactivating','reloading'):
            return True
    return False

def start():
    require_writable()
    with lock:
        if not running():
            systemctl('start','--no-block',MANUAL)
    return status()

def package_count():
    try:
        import apt
        return sum(pkg.is_upgradable for pkg in apt.Cache())
    except (ImportError, SystemError, OSError):
        return None

def status():
    mode = storage.status()['mode']
    enabled = mode in WRITABLE
    active = enabled and running()
    result = {}
    try:
        result = json.loads((storage.STATE/'update-result.json').read_text())
    except (OSError, ValueError):
        pass
    automatic = enabled and subprocess.run(['systemctl','is-active','--quiet',TIMER],timeout=4).returncode == 0
    return dict(policy='Debian package updates', installed=mode=='Installed', enabled=enabled,
                temporary=mode=='Stateless live', protected=mode!='Installed', automatic=automatic, available=package_count() if enabled and not active else None,
                time=scheduled_time() if enabled else None, date=scheduled_values()[1] if enabled else None, running=active,
                last=result.get('last_success') if enabled else None,
                error=result.get('error') if enabled and not active else None,
                reboot=Path('/run/reboot-required').exists())
