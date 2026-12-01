# SPDX-License-Identifier: GPL-3.0-or-later
from commands import execute as run
def nm(*args, **kw): return run('nmcli', *args, **kw)
def split_fields(line):
    out=['']; escaped=False
    for c in line:
        if escaped: out[-1]+=c; escaped=False
        elif c=='\\': escaped=True
        elif c==':': out.append('')
        else: out[-1]+=c
    return out

def rows(*args): return [split_fields(x) for x in nm('-t','-e','yes',*args).splitlines()]

def unique_networks(nets):
    # A single entry per SSID; prefer the connected AP, then the strongest AP.
    def rank(n):
        return n['active']=='*', int(n['signal']) if n['signal'].isdigit() else 0
    best={}
    for n in nets:
        if n['ssid'] not in best or rank(n)>rank(best[n['ssid']]): best[n['ssid']]=n
    return sorted(best.values(),key=lambda n:(-rank(n)[0],-rank(n)[1],n['ssid'].casefold()))

def network():
    devices=[dict(zip(('device','type','state','connection'),r)) for r in rows('-f','DEVICE,TYPE,STATE,CONNECTION','device','status') if len(r)==4]
    wifi=nm('radio','wifi')=='enabled'
    nets=[]
    if wifi and any(d['type']=='wifi' for d in devices):
        for r in rows('-f','IN-USE,SSID,BSSID,SIGNAL,SECURITY','device','wifi','list','--rescan','no'):
            if len(r)==5 and r[1]: nets.append(dict(zip(('active','ssid','bssid','signal','security'),r)))
    saved=[dict(zip(('name','uuid','type'),r)) for r in rows('-f','NAME,UUID,TYPE','connection','show') if len(r)==3 and r[2] in ('wifi','802-11-wireless')]
    return dict(devices=devices,wifi=wifi,networks=unique_networks(nets),saved=saved)

