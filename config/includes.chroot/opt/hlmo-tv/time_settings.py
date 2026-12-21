# SPDX-License-Identifier: GPL-3.0-or-later
import json
import subprocess
import time
from pathlib import Path
from config_store import read
from commands import execute as run
from native_core import atomic_write

FORMAT = Path('/var/lib/hlmo-tv/time-format')
OSD = Path('/opt/hlmo-tv/extensions/feedback/clock.json')


def clock_format():
    try: return '12' if FORMAT.read_text().strip() == '12' else '24'
    except OSError: return '24'


def clock_text():
    return time.strftime('%H:%M' if clock_format()=='24' else '%I:%M %p')


def zone():
    return read().get('zone') or run('timedatectl','show','-p','Timezone','--value')


def publish_clock():
    try:
        state = dict(enabled=read().get('osd_clock') is True, zone=zone(), format=clock_format())
        atomic_write(OSD, json.dumps(state).encode('utf-8'), mode=0o644, durable=False)
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print(f'<4>Clock feedback: {exc}', flush=True)


def date():
    return dict(zone=zone(), ntp=run('timedatectl','show','-p','NTP','--value')=='yes',
                format=clock_format(), osd_clock=read().get('osd_clock') is True,
                zones=run('timedatectl','list-timezones').splitlines())
