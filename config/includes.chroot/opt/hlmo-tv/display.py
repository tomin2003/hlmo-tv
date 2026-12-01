# SPDX-License-Identifier: GPL-3.0-or-later
import re, subprocess
from pathlib import Path
from commands import execute

def mode_rates(data):
    result={}; connector=None
    for line in data.splitlines():
        m=re.match(r'^\s*\d+\s+\d+\s+(?:connected|disconnected|unknown)\s+(\S+)',line)
        if m: connector=m.group(1);continue
        m=re.match(r'^\s*#\d+\s+(\d+x\d+)\s+(\d+(?:\.\d+)?)',line)
        if m and connector:
            # Weston accepts a whole-number refresh rate; collapse 59.94/60.
            result.setdefault(connector,[]).append(m.group(1)+'@'+str(round(float(m.group(2)))))
    return result

def displays():
    outputs=[]
    for p in sorted(Path('/sys/class/drm').glob('card*-*')):
        try:
            if not (p/'status').is_file(): continue
            connected=(p/'status').read_text().strip()=='connected'
            modes=(p/'modes').read_text().splitlines() if connected else []
            outputs.append({'id':p.name,'name':p.name.split('-',1)[1],'connected':connected,
                            'modes':list(dict.fromkeys(m for m in modes if re.fullmatch(r'\d+x\d+',m)))})
        except OSError: continue
    return outputs

def rates_for(output):
    if output=='auto': return []
    found=next((d for d in displays() if d['id']==output and d['connected']),None)
    if not found:return []
    try: data=execute('modetest','-D','/dev/dri/'+output.split('-',1)[0],'-c',timeout=3)
    except (RuntimeError,OSError,subprocess.TimeoutExpired):return []
    return list(dict.fromkeys(mode_rates(data).get(found['name'],[])))

def validate_display(output,mode):
    if output=='auto' and mode=='auto': return
    available=[o for o in displays() if o['connected']]
    selected=available if output=='auto' else [o for o in available if o['id']==output]
    if not selected: raise RuntimeError('Selected display is not connected')
    if mode!='auto' and not (all(mode in o['modes'] for o in selected) or output!='auto' and mode in rates_for(output)):
        raise RuntimeError('Mode not available on selected display')

def preferred_hdmi():
    return next((d['id'] for d in displays() if d['connected'] and d['name'].startswith('HDMI')),None)

