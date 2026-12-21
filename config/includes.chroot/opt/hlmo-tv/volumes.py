# SPDX-License-Identifier: GPL-3.0-or-later
"""Initialize only an empty, pre-labelled ext4 partition on an unused disk."""
import json
import subprocess
import tempfile
import threading
from pathlib import Path
import storage

lock=threading.Lock()

def lsblk():
    raw=subprocess.check_output(['lsblk','--tree','--json','--paths','-o','PATH,TYPE,FSTYPE,LABEL,UUID,MOUNTPOINTS,RO'],timeout=5)
    return json.loads(raw)['blockdevices']

def candidates(disks):
    import ctypes as C
    import native_core as native
    def marshal(p):
        return native.Partition(*(native.encode(p.get(k)) for k in ('type','fstype','label','uuid')),
                                bool(p.get('ro')), any(p.get('mountpoints') or []), bool(p.get('children')))
    result=[]
    for disk in disks:
        parts=disk.get('children',[])
        values=(native.Partition * len(parts))(*(marshal(p) for p in parts))
        if not native.disk_eligible(C.byref(marshal(disk)), values, len(parts)): continue
        for p, value in zip(parts, values):
            if native.partition_eligible(C.byref(value)):
                result.append({'device':p['path'],'uuid':p['uuid']})
    return result

def status():
    state=storage.status()
    state['candidates']=candidates(lsblk()) if state['mode']=='Stateless live' else []
    state['reset_pending']=(storage.STATE/'reset-request').exists()
    return state

def initialize(identity):
    with lock:
        options=[p for p in status()['candidates'] if p['uuid']==identity]
        if len(options)!=1: raise RuntimeError('Storage device is unavailable or ambiguous')
        path=options[0]['device']
        if Path('/dev/disk/by-uuid',identity).resolve()!=Path(path): raise RuntimeError('Device changed')
        temp=tempfile.mkdtemp(dir='/run',prefix='hlmo-volume-')
        subprocess.run(['mount','-t','ext4','-o','nosuid,nodev,noexec',path,temp],timeout=10,check=True)
        try:
            root=Path(temp)
            if set(x.name for x in root.iterdir())-{'lost+found'}: raise RuntimeError('Partition must be empty')
            with (root/'persistence.conf').open('x') as out:
                out.write('/ union\n')
        finally:
            subprocess.run(['umount',temp],timeout=15,check=True)
            Path(temp).rmdir()
    return {**status(),'initialized':identity}

def request_reset(kind,identity):
    state=storage.status()
    if not state['persistent'] or not identity or state['identity']!=identity or kind not in ('browser','settings','factory'):
        raise RuntimeError('Storage identity or operating mode changed')
    marker=storage.STATE/'reset-request'
    with lock:
        with marker.open('x') as out: json.dump([kind,identity],out)
    return status()
