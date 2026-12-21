# SPDX-License-Identifier: GPL-3.0-or-later
import re, subprocess
from bluetooth_input import HID, input_present
from commands import execute as run
def bt(*args, **kw): return run('bluetoothctl', *args, **kw)

def adapter():
    show=bt('show')
    if 'Controller ' not in show:
        raise RuntimeError('No Bluetooth controller available')
    return show

def adapter_flag(show,name):
    match=re.search(r'^\s*'+re.escape(name)+r':\s*(yes|no)\s*$',show,re.MULTILINE)
    if not match:
        raise RuntimeError(f'Bluetooth controller did not report {name}')
    return match.group(1)=='yes'

def set_power(on):
    show=adapter()
    if adapter_flag(show,'Powered')!=on:
        bt('power','on' if on else 'off')

def discover():
    show=adapter()
    if not adapter_flag(show,'Powered'):
        raise RuntimeError('Turn Bluetooth on before scanning')
    if not adapter_flag(show,'Discovering'):
        bt('--timeout','10','scan','on',timeout=15)

def bluetooth():
    try: show=bt('show')
    except (RuntimeError,OSError,subprocess.TimeoutExpired):
        return dict(available=False,powered=False,devices=[],error='Bluetooth status unavailable. Try refreshing.')
    devices=[]
    error=''
    if 'Controller ' in show and 'Powered: yes' in show:
        try: lines=bt('devices').splitlines()
        except (RuntimeError,OSError,subprocess.TimeoutExpired):
            lines=[];error='Could not list Bluetooth devices. Try refreshing.'
        for line in lines:
            m=re.match(r'Device ([0-9A-Fa-f:]{17}) (.*)',line)
            if not m: continue
            mac,name=m.groups()
            try: info=bt('info',mac,timeout=4)
            except (RuntimeError,OSError,subprocess.TimeoutExpired): continue
            connected = 'Connected: yes' in info
            hid = any(uuid in info.lower() for uuid in HID)
            devices.append(dict(mac=mac, name=name, paired='Paired: yes' in info,
                                connected=connected,
                                input_ready=input_present({mac.upper()}) if connected and hid else None))
    return dict(available='Controller ' in show,powered='Powered: yes' in show,devices=devices,error=error)

