# SPDX-License-Identifier: GPL-3.0-or-later
import re
from commands import execute as run
def bt(*args, **kw): return run('bluetoothctl', *args, **kw)
def bluetooth():
    try: show=bt('show')
    except RuntimeError: show=''
    devices=[]
    if 'Controller ' in show:
        for line in bt('devices').splitlines():
            m=re.match(r'Device ([0-9A-Fa-f:]{17}) (.*)',line)
            if not m: continue
            mac,name=m.groups()
            try: info=bt('info',mac,timeout=4)
            except RuntimeError: continue
            devices.append(dict(mac=mac,name=name,paired='Paired: yes' in info,connected='Connected: yes' in info))
    return dict(available='Controller ' in show,powered='Powered: yes' in show,devices=devices)

