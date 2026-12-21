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

