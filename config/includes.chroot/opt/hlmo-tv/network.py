# SPDX-License-Identifier: GPL-3.0-or-later
from commands import execute as run
def nm(*args, **kw): return run('nmcli', *args, **kw)
from native_core import split_fields
import ctypes as C
import native_core as native

def rows(*args): return [split_fields(x) for x in nm('-t','-e','yes',*args).splitlines()]

def unique_networks(nets):
    # Unicode casefolding stays at the Python string boundary, selection and
    # stable ranking run in C.
    def marshal(n):
        signal = n['signal']
        strength = min(2147483647, int(signal)) if signal.isdecimal() else 0
        return native.Network(native.encode(n['ssid']), native.encode(n['ssid'].casefold()),
                              n['active'] == '*', strength)
    values = (native.Network * len(nets))(*(marshal(n) for n in nets))
    indices = (C.c_size_t * len(nets))()
    count = native.unique_networks(values, len(values), indices)
    if count > len(nets): raise MemoryError('Unable to rank networks')
    return [nets[i] for i in indices[:count]]

def network():
    devices=[dict(zip(('device','type','state','connection'),r)) for r in rows('-f','DEVICE,TYPE,STATE,CONNECTION','device','status') if len(r)==4]
    wifi=nm('radio','wifi')=='enabled'
    nets=[]
    if wifi and any(d['type']=='wifi' for d in devices):
        for r in rows('-f','IN-USE,SSID,BSSID,SIGNAL,SECURITY','device','wifi','list','--rescan','no'):
            if len(r)==5 and r[1]: nets.append(dict(zip(('active','ssid','bssid','signal','security'),r)))
    saved=[dict(zip(('name','uuid','type'),r)) for r in rows('-f','NAME,UUID,TYPE','connection','show') if len(r)==3 and r[2] in ('wifi','802-11-wireless')]
    return dict(devices=devices,wifi=wifi,networks=unique_networks(nets),saved=saved)



def indicators():
    """Never infer connection from radio power or a nearby access point."""
    result = dict(wifi=False, wifi_available=False, wifi_enabled=False, wifi_signal=None,
                  ethernet=False)
    try:
        # --rescan no reads the current AP cache, without triggering a scan.
        ds = rows('-f','TYPE,STATE','device','status')
        result['wifi_available'] = any(r[0]=='wifi' for r in ds if len(r)==2)
        result['wifi'] = any(r[0]=='wifi' and r[1] in ('connected','connected (externally)') for r in ds if len(r)==2)
        result['ethernet'] = any(r[0]=='ethernet' and r[1] in ('connected','connected (externally)') for r in ds if len(r)==2)
        result['wifi_enabled'] = result['wifi_available'] and nm('radio','wifi',timeout=3)=='enabled'
        if result['wifi']:
            strengths = [int(r[1]) for r in rows('-f','IN-USE,SIGNAL','device','wifi','list','--rescan','no')
                         if len(r)==2 and r[0]=='*' and r[1].isascii() and r[1].isdecimal()]
            if strengths: result['wifi_signal'] = max(0,min(100,max(strengths)))
    except Exception:
        # Preserve whichever independent facts we obtained, not stale UI state.
        pass
    return result
