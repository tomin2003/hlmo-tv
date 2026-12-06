# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
from commands import execute
from config_store import read
from display import preferred_hdmi

def pactl(*args):
    return execute('pactl',*args)

def pulse_list(kind):
    try:
        result=json.loads(pactl('--format=json','list',kind))
    except (ValueError,TypeError) as exc:
        raise RuntimeError(f'PulseAudio returned invalid {kind} data') from exc
    if not isinstance(result,list) or any(not isinstance(item,dict) for item in result):
        raise RuntimeError(f'PulseAudio returned invalid {kind} data')
    return result

def audio_outputs():
    outputs=[{'id':'auto','label':'Automatic · headphones, HDMI, then speakers'}]
    for card in pulse_list('cards'):
        profiles=card.get('profiles',{})
        for name,p in profiles.items():
            if (p.get('n_sinks') or p.get('sinks') or name.startswith('output:')) and p.get('available') not in (False,'no'):
                outputs.append({'id':card['name']+'/'+name,'label':card.get('properties',{}).get('device.description',card['name'])+' · '+p.get('description',name)})
        analog=next((n for n in profiles if n.split('+')[0]=='output:analog-stereo'),None)
        ports=card.get('ports',{})
        ports=[dict(v,name=k) for k,v in ports.items()] if isinstance(ports,dict) else ports
        for port in ports:
            port_name=port.get('name','')
            if 'speaker' not in (port_name+' '+port.get('description','')).lower(): continue
            supported=port.get('profiles',[])
            profile=next((n for n in supported if n in profiles and (n==analog or n.startswith('HiFi'))),None) or analog
            if profile:
                outputs.append({'id':card['name']+'/'+profile+'/'+port_name,'label':'Laptop speakers · '+port.get('description','Stereo')})
                break
    for sink in pulse_list('sinks'):
        outputs.append({'id':sink['name'],'label':sink['description']})
    return outputs

def bluetooth_sinks():
    return tuple(s['name'] for s in pulse_list('sinks') if s['name'].startswith(('bluez_sink.','bluez_output.')))

def configure_audio(selected=None):
    selected=read()['audio'] if selected is None else selected
    sinks=pulse_list('sinks')
    cards=pulse_list('cards')
    if selected=='auto':
        selected=next((s['name'] for s in sinks if s['name'].startswith(('bluez_sink.','bluez_output.'))),'')
        if not selected and preferred_hdmi():
            for card in cards:
                ports=card.get('ports',{})
                for port in ([dict(p,name=k) for k,p in ports.items()] if isinstance(ports,dict) else ports):
                    if not isinstance(port,dict): continue
                    if 'hdmi' in port['name'].lower() and port.get('availability') in ('available','yes'):
                        selected=next((card['name']+'/'+p for p in port.get('profiles',[]) if p.startswith('output:') and '+' not in p),'')
                        if selected: break
                if selected: break
            if not selected:
                for card in cards:
                    selected=next((card['name']+'/'+name for name,p in card.get('profiles',{}).items() if name.startswith('output:hdmi') and '+' not in name and p.get('available') not in ('no',False)), '')
                    if selected: break
            if not selected: selected=next((s['name'] for s in sinks if 'hdmi' in s['name'].lower()),'')
    if selected=='':
        selected=next((o['id'] for o in audio_outputs() if o['label'].startswith('Laptop speakers ·')),'')
    port=None
    if '/' in selected:
        card,profile,*ports=selected.split('/')
        port=ports[0] if ports else None
        info=next((c for c in cards if c['name']==card),None)
        if not info: return
        if info['active_profile']!=profile: pactl('set-card-profile',card,profile)
        selected=next((s['name'] for s in pulse_list('sinks') if str(s.get('card',''))==str(info['index']) or s['name'].startswith(card.replace('alsa_card.','alsa_output.').replace('bluez_card.','bluez_sink.')+'.')),'')
        if not selected: raise RuntimeError('The selected audio profile did not expose a playback device')
    elif not any(s['name']==selected for s in sinks): return
    if selected:
        if port: pactl('set-sink-port',selected,port)
        pactl('set-default-sink',selected)
        for stream in pulse_list('sink-inputs'):
            try: pactl('move-sink-input',str(stream['index']),selected)
            except RuntimeError: pass

def chime():
    execute('paplay',str(Path(__file__).parent/'static/sounds/output.wav'))

