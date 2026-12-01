# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from config_store import read
from commands import execute as run
def date():
    fmt=Path('/var/lib/hlmo-tv/time-format')
    return dict(zone=read().get('zone') or run('timedatectl','show','-p','Timezone','--value'),ntp=run('timedatectl','show','-p','NTP','--value')=='yes',format=fmt.read_text().strip() if fmt.exists() else '24',zones=run('timedatectl','list-timezones').splitlines())

